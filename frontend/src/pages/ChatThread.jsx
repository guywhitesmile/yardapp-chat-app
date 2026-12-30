import { createContext, useContext, useEffect, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { useLocation, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { Plus, Camera, Mic, SendHorizontal, Trash2, CheckCheck, Check, FileText, Clock, ChevronLeft, ChevronDown, MoreHorizontal, Pin, Archive, Star, Paperclip, Search, X, Ban, Forward, Pencil } from "lucide-react";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { toast } from "sonner";
import { api, errMsg, useFetch, fmtDT, outbox, newId, openAttachment, patchChannelCache, retryable, readCache, writeCache, refreshChatsCopy } from "@/lib/api";
import { Spinner, Btn } from "@/components/Shell";
import ProposalCard from "@/components/ProposalCard";
import { StructuredBar, StructuredPanel, emptyStructured, allEntries, draftBlocked, typeDef, formSummary, useStructuredTypes, scoops, raceLine, fromMessage } from "@/components/StructuredInput";
import { MessageMenu, noteLongPressEnd } from "@/components/chat/MessageMenu";
import { DeleteSheet, ForwardSheet, InfoSheet, ReactionsSheet, Sheet } from "@/components/chat/ChatSheets";
import { haptic } from "@/lib/haptic";
import { sent, pop } from "@/lib/sounds";
import { Album, Lightbox, PhotoSendPreview, UploadRing, VideoAtt } from "@/components/chat/Media";
import { useUploads, startUpload, retryUpload, dropUpload } from "@/lib/uploads";
import { enterThread } from "@/lib/slide";
import { getMedia } from "@/lib/media";
import { VoicePlayer, useVoiceRecorder, VoiceRecorderBar } from "@/components/chat/Voice";
import { useMe, can } from "@/App";

const NAME_COLOURS = ["#1f7aec", "#2e8b57", "#c2185b", "#e65100", "#6a1b9a", "#00838f", "#b7472a", "#558b2f"];
const colourFor = (s = "") => NAME_COLOURS[[...s].reduce((a, c) => a + c.charCodeAt(0), 0) % NAME_COLOURS.length];
const timeOf = (iso) => new Date(iso).toLocaleTimeString("en-GB", { timeZone: "Europe/Dublin", hour: "2-digit", minute: "2-digit" });
const dayKey = (iso) => new Date(iso).toLocaleDateString("en-CA", { timeZone: "Europe/Dublin" });
const dayLabel = (iso) => {
  const k = dayKey(iso), t = new Date();
  if (k === dayKey(t.toISOString())) return "Today";
  if (k === dayKey(new Date(t - 864e5).toISOString())) return "Yesterday";
  return new Date(iso).toLocaleDateString("en-IE", { timeZone: "Europe/Dublin", weekday: "long", day: "numeric", month: "long" });
};
const ageMs = (m) => Date.now() - new Date(m.created_at).getTime();
const isImg = (a) => a.mime.startsWith("image/");

const fmtSize = (n) =>
  (n >= 1e6 ? `${(n / 1e6).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1e3))} kB`);

// WhatsApp-style exit: the chat slides off to the right over the screen you're going back to
function slideBack(go) {
  const el = document.querySelector('[data-testid="chat-thread"]');
  let prev = "/", snap = null;
  try { prev = sessionStorage.getItem("ya_prev") || "/"; snap = JSON.parse(localStorage.getItem(`ya_snap:${prev}`) || "null"); } catch { /* none saved */ }
  if (!el || window.matchMedia("(prefers-reduced-motion: reduce)").matches) { go(); return; }
  let under = null;
  if (snap?.h) {
    under = document.createElement("div");
    under.setAttribute("aria-hidden", "true");
    under.style.cssText = "position:fixed;inset:0;z-index:40;overflow:hidden;pointer-events:none;background:#f8f7f2;padding-top:var(--sat);transform:translateX(-28%);transition:transform 240ms cubic-bezier(.25,.8,.3,1)";
    under.innerHTML = snap.h;
    refreshChatsCopy(under);
    const y = +(sessionStorage.getItem(`ya_y:${prev}`) || 0);
    [...under.children].forEach((c) => { if (getComputedStyle(c).position !== "fixed") c.style.marginTop = `-${y}px`; });
    document.body.appendChild(under);
    under.querySelectorAll('[class*="sticky"]').forEach((n) => { n.style.top = "0px"; });  // the copy already sits below the status bar
  }
  el.style.zIndex = "41";
  el.style.transition = "transform 240ms cubic-bezier(.25,.8,.3,1), opacity 240ms";
  requestAnimationFrame(() => {
    el.style.transform = "translateX(100%)";
    if (under) under.style.transform = "translateX(0)"; else el.style.opacity = "0";
  });
  setTimeout(() => { go(); if (under) setTimeout(() => under.remove(), 120); }, 240);
}
function FileAtt({ a, up, id }) {
  if (a.mime.startsWith("video/")) return <div className="relative"><VideoAtt a={a} />{up && <span className="absolute inset-0 flex items-center justify-center"><UploadRing up={up} id={id} /></span>}</div>;
  const open = () => {
    if (up) return;
    const w = window.open("about:blank", "_blank");  // opened inside the tap so the phone doesn't block it
    openAttachment(a.id).then((u) => { if (w) w.location.href = u; else window.location.href = u; }).catch(() => w?.close());
  };
  const ext = (a.filename.split(".").pop() || "").toUpperCase().slice(0, 4);
  return (
    <button onClick={open} className="mt-1 w-[250px] max-w-full flex items-center gap-2.5 rounded-[10px] bg-black/[0.05] px-3 py-2.5 text-left" data-testid="msg-document">
      {up ? <UploadRing up={up} id={id} size={36} /> : <FileText className="h-8 w-8 text-[#2f4a3c] shrink-0" strokeWidth={1.5} />}
      <span className="min-w-0"><span className="block text-[15px] truncate">{a.filename}</span><span className="block text-[12px] text-[#667781]">{[ext, a.size && fmtSize(a.size)].filter(Boolean).join(" · ")}</span></span>
    </button>
  );
}

function Transcript({ m, mine, reload }) {
  const [edit, setEdit] = useState(false);
  const [t, setT] = useState(m.transcript || "");
  if (m.transcription_status === "failed" && !m.transcript) return <p className="text-xs text-[#991b1b] mt-1">Transcription unavailable — {mine ? "type the instruction instead" : "listen to audio"}.</p>;
  if (m.transcription_status === "pending" && !m.transcript) return <p className="text-xs text-[#667781] mt-1" data-testid="transcript-pending">Writing out the voice note…</p>;
  if (!m.transcript && !edit) return null;
  return edit ? (
    <div className="mt-1 space-y-1">
      <textarea className="w-full rounded-lg border p-2 text-sm" value={t} onChange={(e) => setT(e.target.value)} data-testid="transcript-edit" />
      <Btn onClick={async () => { await api.patch(`/messages/${m.id}/transcript`, { transcript: t, reanalyse: true }); setEdit(false); reload(); }} data-testid="transcript-save">Save & re-read</Btn>
    </div>
  ) : (
    <p className="text-[14px] mt-1 italic text-[#3b4a54]" data-testid="msg-transcript">“{m.transcript}” {m.transcript_edited && <span className="text-[10px]">(edited)</span>}
      {mine && <button className="ml-1 text-xs text-[#1f7aec] underline not-italic" onClick={() => setEdit(true)}>Edit transcript</button>}</p>
  );
}

function Ticks({ m }) {
  if (m.failed) {
    const retry = () => (m.upload ? retryUpload(m.client_id) : outbox.retry(m.client_id));
    const remove = () => (m.upload ? dropUpload(m.client_id) : outbox.remove(m.client_id));
    return (
      <span className="flex items-center gap-1 text-[#b42318]" data-testid="msg-failed" title={m.failed}>
        Not sent
        <button className="underline" onClick={(e) => { e.stopPropagation(); retry(); }} data-testid="msg-failed-retry">Retry</button>
        <button className="underline" onClick={(e) => { e.stopPropagation(); if (window.confirm(`Remove this unsent message?\n\n${m.failed}`)) remove(); }} data-testid="msg-failed-remove">Remove</button>
      </span>
    );
  }
  if (m.pending) {
    if (Date.now() - (m.sending_at || 0) < 20000) return <Clock className="h-3.5 w-3.5" aria-label="Sending" data-testid="msg-sending" />;  // shown instantly, like WhatsApp's clock
    return <span className="flex items-center gap-0.5" data-testid="msg-pending"><Clock className="h-3 w-3" />not yet sent</span>;
  }
  if (m.read_by >= m.member_count && m.member_count > 0) return <CheckCheck className="h-4 w-4 text-[#53bdeb]" aria-label="Read by all" />;
  return m.read_by > 0 ? <CheckCheck className="h-4 w-4" aria-label={`Read by ${m.read_by}`} /> : <Check className="h-4 w-4" aria-label="Sent" />;
}

const dmy = (d) => (d ? `${d.slice(8, 10)}/${d.slice(5, 7)}` : "");
const dayName = (d) => new Date(`${d}T12:00:00`).toLocaleDateString("en-IE", { weekday: "short", day: "numeric", month: "short" });
const EditsCtx = createContext(null);  // tap "Edited" to see every earlier version
const EditedTag = ({ id }) => {
  const open = useContext(EditsCtx);
  return <button type="button" onPointerDown={(e) => e.stopPropagation()} onClick={(e) => { e.stopPropagation(); open?.(id); }}
    className="ml-auto pl-3 shrink-0 text-[13px] font-semibold text-[#007AFF] active:opacity-60" data-testid="msg-structured-edited">Edited</button>;
};
const EditedText = ({ id }) => {
  const open = useContext(EditsCtx);
  return <button type="button" onPointerDown={(e) => e.stopPropagation()} onClick={(e) => { e.stopPropagation(); open?.(id); }} className="active:opacity-60" data-testid="msg-edited">Edited</button>;
};

function EditsSheet({ id, onClose }) {
  const { data } = useFetch(`/messages/${id}/edits`);
  return (
    <Sheet title="Edit history" onClose={onClose} testid="edits-sheet">
      <div className="px-4 pb-4 max-h-[70dvh] overflow-y-auto">
        {!data ? <p className="py-6 text-center text-[15px] text-[#667781]">Loading…</p> : data.map((v) => (
          <div key={v.n} className="pt-3" data-testid={`edits-version-${v.n}`}>
            <p className="text-[13px] font-semibold text-[#54656f]" data-testid={`edits-version-${v.n}-who`}>
              <span className={v.current ? "text-[#007AFF]" : "text-[#18261e]"}>{v.current ? "Current" : v.original ? "Original" : `Version ${v.n + 1}`}</span>
              {` · ${v.original ? "sent" : "changed"} by ${v.by_name} · ${fmtDT(v.at)}`}</p>
            <div className={`mt-1.5 rounded-[14px] border px-[11px] pt-[6px] pb-[7px] ${v.current ? "border-[#007AFF]/40 bg-white" : "border-[#e0e4db] bg-[#fafaf7]"}`}>
              {v.structured?.entries?.length ? <StructuredTable s={v.structured} /> : <p className="text-[15.5px] whitespace-pre-wrap break-words text-[#18261e]">{v.text}</p>}
            </div>
          </div>))}
      </div>
    </Sheet>
  );
}
// Going Racing: one meeting per message — racecourse and day on top, the horses, then the staff going
function RacingCard({ s, edited }) {
  const v = s.entries[0]?.values || {};
  const notes = [...new Set(s.entries.map((e) => e.values?.note).filter(Boolean))], shared = notes.length === 1 && s.entries.every((e) => e.values?.note === notes[0]);  // one trip note shows once
  return (
    <div className="text-[16px] leading-[21px] text-[#18261e] min-w-[min(250px,66vw)]" data-testid="msg-structured">
      <p className="flex items-center gap-1.5 text-[13.5px] font-bold text-[#2f4a3c]"><FileText className="h-4 w-4" />{s.label}{edited && <EditedTag id={edited} />}</p>
      <p className="mt-0.5 text-[15px] font-bold text-[#1f3a2e]" data-testid="msg-racing-meeting">{v.racecourse} · {v.race_date ? dayName(v.race_date) : ""}</p>
      <div className="mt-1.5 border-t border-[#e3e5e8] pt-1.5 space-y-1">
        {s.entries.map((e) => <div key={e.id} data-testid={`msg-structured-row-${e.horse_id}`}><p className="font-bold">{e.horse_name}</p>{raceLine(e.values) && <p className="text-[13.5px] leading-[18px] text-[#56625a]" data-testid={`msg-racing-race-${e.horse_id}`}>{raceLine(e.values)}</p>}{!shared && e.values?.note && <p className="text-[14px] leading-[19px] text-[#56625a]">{e.values.note}</p>}</div>)}
      </div>
      {v.driver && <p className="mt-2 pt-1.5 border-t border-[#e3e5e8] text-[14px] leading-[19px] text-[#56625a]" data-testid="msg-racing-driver"><b className="text-[#18261e]">Driver:</b> {v.driver.name}</p>}
      {v.staff?.length > 0 && <p className="mt-2 pt-1.5 border-t border-[#e3e5e8] text-[14px] leading-[19px] text-[#56625a]" data-testid="msg-racing-staff"><b className="text-[#18261e]">Staff:</b> {v.staff.map((x) => x.name).join(", ")}</p>}
      {shared && <p className="mt-2 pt-1.5 border-t border-[#e3e5e8] text-[14px] leading-[19px] text-[#56625a]" data-testid="msg-racing-note"><b className="text-[#18261e]">Note:</b> {notes[0]}</p>}
    </div>
  );
}
function StructuredTable({ s, edited }) {
  if (s.type === "going_racing") return <RacingCard s={s} edited={edited} />;
  const ft = typeDef(s.type);
  const generic = !ft && !["peptizole", "antepsin", "oats_left", "temperatures", "antibiotics", "leavers"].includes(s.type);
  const line = (e) => (ft ? formSummary(ft, e.values || {}) : Object.entries(e.values || {}).filter(([k]) => k !== "kind" && k !== "note").map(([, v]) => v).join(" · "));
  const wt = s.type === "weights" && s.entries.every((e) => e.values?.kg != null && e.values.kg !== "");  // recorded weights read like temperatures: name, weight on the right
  if ((ft?.fields === "form" && !wt) || generic) return (
    <div className="text-[16px] leading-[21px] text-[#18261e] min-w-[min(250px,66vw)]" data-testid="msg-structured">
      <p className="flex items-center gap-1.5 text-[13.5px] font-bold text-[#2f4a3c]"><FileText className="h-4 w-4" />{s.label}{edited && <EditedTag id={edited} />}</p>
      {s.entries.map((e, i) => (
        <div key={e.id} className={i ? "mt-[13px] pt-[13px] border-t border-[#e3e5e8]" : "mt-1"} data-testid={`msg-structured-row-${e.horse_id}`}>
          <p className="font-bold">{e.horse_name}</p>
          <p className="text-[14px] leading-[19px] text-[#56625a]">{line(e)}</p>
          {e.values?.note && <p className="text-[14px] leading-[19px] text-[#18261e]">{e.values.note}</p>}
        </div>
      ))}
    </div>
  );
  const dates = ["peptizole", "antepsin", "antibiotics"].includes(s.type), temp = s.type === "temperatures" || wt, lv = s.type === "leavers" || s.type === "oats_left";
  const cols = dates || lv ? "grid-cols-[1fr_auto_auto]" : temp ? "grid-cols-[1fr_auto]" : "grid-cols-1";
  return (
    <div className={`grid ${cols} gap-x-3 gap-y-1.5 text-[16px] leading-[21px] text-[#18261e] min-w-[min(250px,66vw)]`} data-testid="msg-structured">
      <p className={`flex items-center gap-1.5 text-[13.5px] font-bold text-[#2f4a3c] self-end ${edited ? "col-span-full" : ""}`}><FileText className="h-4 w-4 shrink-0" />{s.label}{s.entries.some((e) => e.values?.antepsin_start) ? " + Antepsin" : ""}{edited && <EditedTag id={edited} />}</p>
      {edited && (dates || lv) && <p />}
      {dates && <><p className="text-[12px] text-[#667781] self-end text-right">Start date</p><p className="text-[12px] font-bold text-[#b42318] self-end text-right">Last date</p></>}
      {temp && <p />}
      {lv && <><p className="text-[12px] text-[#667781] self-end text-right">Left</p><p className="text-[12px] text-[#667781] self-end text-right">Temp</p></>}
      {s.entries.map((e, i) => (
        <div key={e.id} className="contents" data-testid={`msg-structured-row-${e.horse_id}`}>
          {i > 0 && <div className="col-span-full border-t border-[#e3e5e8] my-[5px]" />}
          <div className="min-w-0"><p className="font-bold break-words [overflow-wrap:anywhere]">{e.horse_name}</p>
            {e.values?.product && <p className="text-[13.5px] leading-[17px] font-semibold text-[#7a4b12]" data-testid={`msg-antibiotic-${e.horse_id}`}>{e.values.product}</p>}
            {e.values?.race_date && <p className="text-[13px] leading-[17px] text-[#56625a]" data-testid={`msg-race-${e.horse_id}`}>Race {dmy(e.values.race_date)} · {e.values.days} {e.values.days === 1 ? "day" : "days"}</p>}
            {e.values?.note && <p className="text-[14px] leading-[19px] text-[#56625a]">{e.values.note}</p>}</div>
          {dates && <><p className="text-right tabular-nums">{dmy(e.values.start_date)}</p>{e.values.last_date ? <p className="text-right tabular-nums font-bold text-[#b42318]">{dmy(e.values.last_date)}</p> : <p className="text-right font-semibold text-[#374151]">Ongoing</p>}</>}
          {e.values?.antepsin_start && <>
            <p className="text-[13.5px] font-semibold text-[#2b3d57] pl-2.5 border-l-2 border-[#2b3d57]" data-testid={`msg-antepsin-${e.horse_id}`}>Antepsin</p>
            <p className="text-right tabular-nums text-[15px] text-[#2b3d57]">{dmy(e.values.antepsin_start)}</p><p className="text-right tabular-nums text-[15px] font-bold text-[#b42318]">{dmy(e.values.antepsin_last)}</p>
          </>}
          {temp && <p className="text-right tabular-nums whitespace-nowrap" data-testid={`msg-reading-${e.horse_id}`}>{wt ? `${e.values.kg} kg` : `${e.values.temperature_c}°`}</p>}
          {lv && <><p className="text-right tabular-nums whitespace-nowrap" data-testid={`msg-left-${e.horse_id}`}>{e.values?.amount_left ? (["½", "1", "1½", "2", "3"].includes(e.values.amount_left) ? scoops(e.values.amount_left) : e.values.amount_left) : "Not known"}</p><p className="text-right tabular-nums">{e.values.temperature_c != null ? `${e.values.temperature_c}°` : "—"}</p></>}
        </div>
      ))}
    </div>
  );
}

function RichText({ text, names }) {
  const parts = text.split(/(https?:\/\/[^\s]+|@[A-Za-zÀ-ÿ'’-]+)/g);
  return parts.map((p, i) => /^https?:\/\//.test(p) ? <a key={i} href={p} target="_blank" rel="noreferrer" className="text-[#027eb5] underline break-all" onClick={(e) => e.stopPropagation()}>{p}</a>
    : p.startsWith("@") && names.has(p.slice(1).toLowerCase()) ? <span key={i} className="text-[#027eb5] font-medium">{p}</span> : p);
}

function Body({ m, names }) {
  if (m.deleted) return <p className="text-[16px] italic text-[#667781] flex items-center gap-1.5" data-testid="msg-deleted"><Ban className="h-4 w-4" />This message was deleted</p>;
  if (m.kind === "structured" && m.structured?.entries?.length) return <StructuredTable s={m.structured} edited={m.edited ? m.id : null} />;
  return m.text ? <p className="text-[17px] leading-[22px] text-[#111b21] whitespace-pre-wrap break-words"><RichText text={m.text} names={names} /></p> : null;
}

function LinkCard({ p }) {
  return (
    <a href={p.url} target="_blank" rel="noreferrer" className="block rounded-[10px] bg-black/[0.05] px-3 py-2 mb-1 border-l-4 border-[#25d366]" data-testid="msg-link-preview" onClick={(e) => e.stopPropagation()}>
      <span className="block text-[14px] font-semibold text-[#111b21] line-clamp-2">{p.title}</span>
      {p.description && <span className="block text-[13px] text-[#54656f] line-clamp-2">{p.description}</span>}
      <span className="block text-[12px] text-[#667781] mt-0.5">{p.domain}</span>
    </a>
  );
}

const OUT_BG = "#dbe7d5", IN_BG = "#ffffff";
const Tail = ({ mine }) => (
  <svg viewBox="0 0 8 13" width="8" height="13" className={`absolute bottom-0 ${mine ? "-right-[7px]" : "-left-[7px] -scale-x-100"}`} aria-hidden="true">
    <path d="M0 13h8C4 13 1 10 0 4z" fill={mine ? OUT_BG : IN_BG} />
  </svg>
);

function BubbleInner({ m, mine, first, group, reload, me, names, onPhoto, onQuote }) {
  const images = (m.attachments || []).filter(isImg);
  const files = (m.attachments || []).filter((a) => !isImg(a) && !a.mime.startsWith("audio/"));
  const audio = (m.attachments || []).find((a) => a.mime.startsWith("audio/"));
  return (
    <>
      {group && !mine && first && <div className="text-[15px] font-semibold leading-5 mb-0.5 pr-5" style={{ color: colourFor(m.author_name) }} data-testid="msg-author">~ {m.author_name}</div>}
      {m.forwarded && !m.deleted && <p className="text-[13px] italic text-[#667781] flex items-center gap-1 mb-0.5" data-testid="msg-forwarded"><Forward className="h-3.5 w-3.5" />Forwarded</p>}
      {m.reply_preview && !m.deleted && (
        <button onClick={(e) => { e.stopPropagation(); onQuote?.(m.reply_preview.id); }} className="block w-full text-left rounded-[10px] bg-black/[0.05] border-l-4 px-2.5 py-1.5 mb-1.5" style={{ borderColor: colourFor(m.reply_preview.author) }} data-testid="msg-reply-quote">
          <div className="text-[14px] font-semibold" style={{ color: colourFor(m.reply_preview.author) }}>~ {m.reply_preview.author}</div>
          <div className="text-[14px] text-[#54656f] line-clamp-3">{m.reply_preview.text}</div>
        </button>
      )}
      {m.link_preview && !m.deleted && <LinkCard p={m.link_preview} />}
      {images.length > 0 && <div className="relative w-fit max-w-full"><Album images={images} onOpen={(i) => !m.upload && onPhoto?.(images, i, m.text)} />
        {m.upload && <span className="absolute inset-0 top-1 flex items-center justify-center"><UploadRing up={m.upload} id={m.id} /></span>}</div>}
      {audio && <div className="flex items-center gap-1">{m.upload && <UploadRing up={m.upload} id={m.id} size={34} />}<VoicePlayer a={audio} mine={mine} /></div>}
      {files.map((a) => <FileAtt key={a.id} a={a} up={m.upload} id={m.id} />)}
      <div className={images.length ? "pt-1" : ""}><Body m={m} names={names} /></div>
      {m.kind === "voice" && !m.deleted && <Transcript m={m} mine={mine} reload={reload} />}
      {me.features?.tasks && m.acks?.length > 0 && <p className="text-[11px] text-[#2e8b57]">Acknowledged by {m.acks.map((a) => a.name.split(" ")[0]).join(", ")}</p>}
      <div className="float-right ml-3 -mb-1 mt-1 flex items-center gap-1 text-[12px] leading-4 text-[#667781]" data-testid="msg-time">
        {m.starred && <Star className="h-3 w-3 fill-current" data-testid="msg-starred" />}{m.edited && !m.deleted && m.kind !== "structured" && <EditedText id={m.id} />}
        <span>{timeOf(m.created_at)}</span>{mine && !m.deleted && <Ticks m={m} />}
      </div>
      <div className="clear-both" />
    </>
  );
}

function useGestures(onReply, onMenu, disabled) {
  const g = useRef({});
  const [dx, setDx] = useState(0);
  if (disabled) return { dx: 0, handlers: {} };
  const clear = () => { clearTimeout(g.current.timer); };
  return {
    dx,
    handlers: {
      onTouchStart: (e) => { const t = e.touches[0]; g.current = { x: t.clientX, y: t.clientY, moved: false, timer: setTimeout(() => { g.current.long = true; window.getSelection?.()?.removeAllRanges(); onMenu(); }, 450) }; },
      onTouchMove: (e) => {
        const t = e.touches[0], ddx = t.clientX - g.current.x, ddy = t.clientY - g.current.y;
        if (Math.abs(ddx) > 8 || Math.abs(ddy) > 8) { g.current.moved = true; clear(); }
        if (ddx > 0 && Math.abs(ddx) > Math.abs(ddy)) setDx(Math.min(ddx, 80));
      },
      onTouchEnd: (e) => { clear(); if (g.current.long) { noteLongPressEnd(); haptic(); if (e.cancelable) e.preventDefault(); } if (dx > 60) { haptic(); onReply(); } setDx(0); },
      onContextMenu: (e) => { e.preventDefault(); if (!g.current.long) onMenu(); },
    },
  };
}

function Bubble({ m, mine, first, last, group, reload, staff, me, names, onMenu, onReply, onPhoto, onQuote, onReactions, flash }) {
  const reactions = Object.entries(m.reactions || {}).filter(([, u]) => u.length);
  const { dx, handlers } = useGestures(() => onReply(m), () => onMenu(m), m.pending);
  const card = m.kind === "structured" && !m.deleted && m.structured?.entries?.length > 0;
  return (
    <div id={`msg-${m.id}`} className={`relative flex items-end gap-1.5 ${mine ? "justify-end pr-3 pl-12" : "justify-start pl-2 pr-10"} ${first ? "mt-2" : "mt-[3px]"} ${reactions.length ? "mb-3" : ""} ${flash ? "bg-[#25d366]/15 transition-colors" : ""}`} data-testid={`message-${m.id}`}>
      {dx > 10 && <span className="absolute left-3 top-1/2 -translate-y-1/2 h-8 w-8 rounded-full bg-white/80 flex items-center justify-center" style={{ opacity: dx / 70 }}><ChevronLeft className="h-4 w-4 rotate-180" /></span>}
      {group && !mine && (last ? <div className="h-8 w-8 rounded-full shrink-0 flex items-center justify-center text-[13px] font-semibold text-white" style={{ background: colourFor(m.author_name) }} data-testid="msg-avatar">{(m.author_name || "?")[0]}</div> : <div className="w-8 shrink-0" />)}
      <div {...handlers} style={{ transform: dx ? `translateX(${dx}px)` : undefined, WebkitUserSelect: "none", WebkitTouchCallout: "none" }}
        className={`group relative max-w-[88%] min-w-[84px] rounded-[16px] px-[11px] pt-[6px] pb-[7px] select-none sm:select-text ${card ? "bg-white border border-[#e0e4db] rounded-[14px] px-3 pt-2.5 pb-2" : mine ? "bg-[#dbe7d5]" : "bg-white border border-[#e9ebe5]"} ${last && !card ? (mine ? "rounded-br-[4px]" : "rounded-bl-[4px]") : ""} ${m.pending && !card ? "opacity-70" : ""}`}>
        {last && !card && <Tail mine={mine} />}
        {!m.pending && <button onClick={() => onMenu(m)} className="absolute top-1 right-1 h-6 w-6 rounded-full bg-inherit text-[#8696a0] hidden sm:flex items-center justify-center opacity-0 group-hover:opacity-100" aria-label="Message options" data-testid={`msg-menu-${m.id}`}><ChevronDown className="h-4 w-4" /></button>}
        <BubbleInner m={m} mine={mine} first={first} group={group} reload={reload} me={me} names={names} onPhoto={onPhoto} onQuote={onQuote} />
        {reactions.length > 0 && <button type="button" onTouchStart={(e) => e.stopPropagation()} onClick={(e) => { e.stopPropagation(); onReactions(m); }}
          className="absolute -bottom-3 left-3 bg-white rounded-full px-1.5 py-0.5 text-xs wa-bubble active:bg-[#f0f2f5]" aria-label="See who reacted" data-testid="msg-reactions">{reactions.map(([e, u]) => `${e}${u.length > 1 ? " " + u.length : ""}`).join(" ")}</button>}
        {m.proposal && me.features?.tasks && <ProposalCard key={m.proposal.id + m.proposal.status + (m.proposal.items || []).map((i) => i.status).join()} proposal={{ ...m.proposal, canManage: can(me, "tasks.manage_all") }}
          staff={staff} onChange={reload} mine={mine} />}
      </div>
    </div>
  );
}

function Header({ info, flag, onSearch }) {
  const nav = useNavigate();
  const loc = useLocation();
  const names = [...new Set((info?.members || []).map((x) => x.name).filter(Boolean))].join(", ");
  return (
    <header className="shrink-0 z-30 bg-[#1f3a2e] text-white px-2 py-2 flex items-center gap-2">
      <button onClick={() => slideBack(() => (loc.key !== "default" ? nav(-1) : nav("/")))} aria-label="Back" data-testid="page-back-btn" className="h-11 w-9 shrink-0 rounded-full flex items-center justify-center active:bg-white/10"><ChevronLeft className="h-7 w-7" strokeWidth={2.2} /></button>
      {info?.photo ? <img src={info.photo} alt="" className="h-10 w-10 rounded-full object-cover shrink-0" /> : <div className="h-10 w-10 rounded-full bg-[#e4eae0] shrink-0 flex items-center justify-center font-semibold text-[#1f3a2e]">{(info?.name || "?")[0]}</div>}
      <div className="flex-1 min-w-0">
        <h1 className="text-[18px] font-bold leading-[22px] text-white truncate" data-testid="page-title">{info?.name || "…"}</h1>
        <p className="text-[13px] leading-4 text-white/70 truncate" data-testid="thread-members">{info ? (info.type === "group" ? names : "tap here for contact info") : ""}</p>
      </div>
      <DropdownMenu><DropdownMenuTrigger className="h-11 w-11 shrink-0 rounded-full flex items-center justify-center active:bg-white/10" aria-label="Chat options" data-testid="thread-options"><MoreHorizontal className="h-6 w-6" /></DropdownMenuTrigger>
        <DropdownMenuContent align="end">
          <DropdownMenuItem onClick={onSearch} data-testid="thread-search"><Search className="h-4 w-4 mr-2" />Search</DropdownMenuItem>
          <DropdownMenuItem onClick={() => flag({ pinned: true })}><Pin className="h-4 w-4 mr-2" />Pin chat</DropdownMenuItem>
          <DropdownMenuItem onClick={() => flag({ favorite: true })}><Star className="h-4 w-4 mr-2" />Favourite</DropdownMenuItem>
          <DropdownMenuItem onClick={() => flag({ archived: true })} data-testid="thread-archive"><Archive className="h-4 w-4 mr-2" />Archive</DropdownMenuItem>
        </DropdownMenuContent></DropdownMenu>
    </header>
  );
}

function SearchBar({ cid, onPick, onClose }) {
  const [q, setQ] = useState("");
  const [res, setRes] = useState([]);
  useEffect(() => { const t = setTimeout(() => { if (q.trim().length > 1) api.get(`/channels/${cid}/search`, { params: { q } }).then((r) => setRes(r.data)).catch(() => {}); else setRes([]); }, 250); return () => clearTimeout(t); }, [q, cid]);
  return (
    <div className="shrink-0 bg-[#f5f4ef] px-3 py-2 relative z-20 border-b border-[#e2e4dc]" data-testid="chat-search">
      <div className="flex items-center gap-2"><div className="flex-1 h-9 rounded-[10px] bg-white flex items-center gap-2 px-3"><Search className="h-4 w-4 text-[#667781]" />
        <input autoFocus value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search" className="flex-1 bg-transparent text-[16px] focus:outline-none" data-testid="chat-search-input" /></div>
        <button onClick={onClose} className="text-[16px] text-[#027eb5]" data-testid="chat-search-cancel">Cancel</button></div>
      {res.length > 0 && <div className="absolute left-3 right-3 mt-1 bg-white rounded-[12px] shadow-lg max-h-[50dvh] overflow-y-auto" data-testid="chat-search-results">
        {res.map((r) => <button key={r.id} onClick={() => onPick(r.id)} className="block w-full text-left px-3 py-2 border-b border-black/[0.05] active:bg-black/5" data-testid={`chat-search-result-${r.id}`}>
          <span className="flex justify-between text-[13px] text-[#667781]"><span>{r.author_name}</span><span>{new Date(r.created_at).toLocaleDateString("en-IE")}</span></span>
          <span className="block text-[15px] line-clamp-2">{r.text || r.transcript}</span></button>)}</div>}
    </div>
  );
}

function PinnedBar({ pins, onJump, onHold }) {
  const [i, setI] = useState(0);
  const t = useRef({});
  if (!pins?.length) return null;
  const p = pins[i % pins.length];
  const hold = () => { t.current.long = true; onHold(p); };
  return (
    <button onClick={() => { if (t.current.long) { t.current.long = false; return; } onJump(p.id); setI(i + 1); }} onContextMenu={(e) => { e.preventDefault(); if (!t.current.long) onHold(p); }}
      onTouchStart={() => { t.current = { timer: setTimeout(hold, 450) }; }} onTouchMove={() => clearTimeout(t.current.timer)}
      onTouchEnd={(e) => { clearTimeout(t.current.timer); if (t.current.long) { haptic(); if (e.cancelable) e.preventDefault(); } }}
      style={{ WebkitUserSelect: "none", WebkitTouchCallout: "none" }}
      className="shrink-0 w-full flex items-center gap-2 px-4 py-1.5 bg-white border-b border-black/5 text-left select-none" data-testid="pinned-bar">
      <Pin className="h-4 w-4 text-[#667781] shrink-0 rotate-45" /><span className="min-w-0 flex-1"><span className="block text-[12px] text-[#027eb5]">Pinned{pins.length > 1 ? ` ${(i % pins.length) + 1}/${pins.length}` : ""}</span>
        <span className="block text-[14px] truncate">{p.text || `[${p.kind}]`}</span></span>
    </button>
  );
}

function MentionPicker({ members, q, onPick }) {
  const list = members.filter((x) => (x.name || "").toLowerCase().split(/\s+/).some((w) => w.startsWith(q))).slice(0, 6);
  if (!list.length) return null;
  return (
    <div className="mx-1 mb-1.5 bg-white rounded-[12px] border border-[#dfe3da] shadow-[0_4px_14px_rgba(31,58,46,0.10)] overflow-hidden" data-testid="mention-picker">
      {list.map((x) => <button key={x.user_id} onClick={() => onPick(x)} className="flex items-center gap-2 w-full px-3 py-2.5 text-[16px] font-semibold text-[#18261e] border-b border-[#eef0ea] last:border-0 active:bg-[#e4eae0]" data-testid={`mention-${x.user_id}`}>
        <span className="h-7 w-7 rounded-full text-white text-[12px] flex items-center justify-center" style={{ background: colourFor(x.name) }}>{x.name[0]}</span>{x.name}</button>)}
    </div>
  );
}

function useKeyboardViewport() {
  const [kb, setKb] = useState(null);
  useEffect(() => {
    const vv = window.visualViewport;
    if (!vv) return undefined;
    let full = Math.max(vv.height, window.innerHeight, document.documentElement.clientHeight), alive = true;
    const timers = [];
    let raf = 0;
    // the keyboard only counts as open while something you type into has the focus; the full height is re-learnt whenever nothing does
    const typing = () => !!document.activeElement?.matches?.("input:not([type=checkbox]):not([type=radio]):not([type=button]):not([type=submit]), textarea, [contenteditable=true]");
    const isOpen = () => typing() && full - vv.height > 120;
    // iOS slides the page while the keyboard animates; the chat follows it every single frame so nothing gets left behind
    const place = () => {
      const el = document.querySelector('[data-testid="chat-thread"]');
      if (!el) return;
      el.style.top = isOpen() ? `${Math.round(vv.offsetTop)}px` : "";
    };
    const track = () => {
      cancelAnimationFrame(raf);
      const end = performance.now() + 900;
      const step = () => { if (!alive) return; place(); if (performance.now() < end) raf = requestAnimationFrame(step); };
      step();
    };
    const f = () => {
      if (!alive) return;  // a late check must never move the next screen after leaving the chat
      full = typing() ? Math.max(full, document.documentElement.clientHeight) : Math.max(vv.height, window.innerHeight);
      const open = isOpen();  // keyboard (and its accessory bar) is covering the bottom of the screen
      if (!open && (window.scrollY || vv.offsetTop)) window.scrollTo(0, 0);  // iOS leaves the page pushed up after the keyboard closes
      place();
      setKb(open ? { height: vv.height } : null);
    };
    const later = () => { track(); [60, 300, 650].forEach((t) => timers.push(setTimeout(f, t))); };
    const html = document.documentElement, prev = html.style.overflow;
    html.style.overflow = "hidden";
    const onVv = () => { f(); track(); };
    vv.addEventListener("resize", onVv); vv.addEventListener("scroll", onVv);
    window.addEventListener("focusin", later); window.addEventListener("focusout", later);
    return () => {
      alive = false; timers.forEach(clearTimeout); cancelAnimationFrame(raf);
      html.style.overflow = prev;
      vv.removeEventListener("resize", onVv); vv.removeEventListener("scroll", onVv);
      window.removeEventListener("focusin", later); window.removeEventListener("focusout", later);
    };
  }, []);
  return kb;
}

export function ChatThreadInner() {
  const { id } = useParams();
  const [sp] = useSearchParams();
  const me = useMe();
  const info = useFetch(`/channels/${id}`);
  const msgs = useFetch(`/channels/${id}/messages`);
  const { data: staff } = useFetch("/staff");
  const [text, setText] = useState("");
  const [reply, setReply] = useState(null);
  const [editing, setEditing] = useState(null);
  const [busy] = useState(false);
  useLayoutEffect(() => { enterThread(document.querySelector('[data-testid="chat-thread"]')); }, []);  // slide in from the right, like WhatsApp
  const draftKey = `ya_draft_structured:${me.user_id}:${id}`;  // an unsent entry survives closing the sheet, leaving the chat or a reload (this person only)
  const [st, setSt] = useState(() => { try { const x = JSON.parse(localStorage.getItem(draftKey) || "null"); return x?.type ? { ...x, open: true, hidden: true } : emptyStructured(); } catch { return emptyStructured(); } });
  const [horses, setHorses] = useState([]);
  const [menu, setMenu] = useState(null);
  const [sheet, setSheet] = useState(null);
  const [gone, setGone] = useState({});  // deletes you've tapped, held over every refresh until the server agrees
  const [sel, setSel] = useState(null);  // ticked messages while selecting several to delete
  const [photos, setPhotos] = useState([]);
  const [viewer, setViewer] = useState(null);
  const [older, setOlder] = useState([]);
  const [searching, setSearching] = useState(false);
  const [flash, setFlash] = useState(null);
  const [atBottom, setAtBottom] = useState(true);
  const [divider, setDivider] = useState(null);
  const fileRef = useRef(), camRef = useRef(), endRef = useRef(), listRef = useRef(), inputRef = useRef();
  const [pending, setPending] = useState(outbox.all().filter((o) => o.channel_id === id));
  const uploads = useUploads(id);
  const isGroup = info.data?.type === "group";
  const kb = useKeyboardViewport();
  const members = (info.data?.members || []).filter((x) => x.user_id !== me.user_id && x.name);
  const names = new Set((info.data?.members || []).map((x) => (x.name || "").split(" ")[0].toLowerCase()));
  const pinnedIds = new Set((info.data?.pinned || []).map((p) => p.id));
  useEffect(() => {
    const sync = () => setPending(outbox.all().filter((o) => o.channel_id === id));
    const got = (e) => { const r = e.detail; if (r?.channel_id === id) msgs.setData((d) => (d && !d.some((m) => m.id === r.id) ? [...d, r] : d)); };
    window.addEventListener("ya:outbox", sync); window.addEventListener("ya:sent", got); sync();
    const t = setInterval(() => { if (document.visibilityState === "visible") msgs.reload(); sync(); }, 3000);
    const now = (e) => { if (e.detail === id) msgs.reload(); };  // the Chats check saw something new here: fetch it straight away
    window.addEventListener("ya:incoming", now);
    // a request held open by the server returns the moment a new message lands here, so it shows (and pops) straight away
    let alive = true;
    const wait = async () => {
      while (alive) {
        const last = (readCache(`/channels/${id}/messages`)?.data || []).reduce((a, m) => (m.created_at > a ? m.created_at : a), "");
        if (document.visibilityState !== "visible" || !last) { await new Promise((r) => setTimeout(r, 1000)); continue; }
        try {
          const r = await api.get(`/channels/${id}/wait`, { params: { after: last }, timeout: 35000 });
          if (alive && r.data.new) await msgs.reload();
        } catch { await new Promise((r) => setTimeout(r, 2000)); }
      }
    };
    wait();
    return () => { alive = false; clearInterval(t); window.removeEventListener("ya:incoming", now); window.removeEventListener("ya:outbox", sync); window.removeEventListener("ya:sent", got); };
  }, [id]); // eslint-disable-line
  const dividerChecked = useRef(false);
  // the incoming sound plays only once the new message is actually on screen
  const heard = useRef(null);
  useEffect(() => {
    if (!msgs.data) return;
    const ids = new Set(msgs.data.map((m) => m.id));
    if (heard.current && !msgs.loading && !info.data?.muted && msgs.data.some((m) => !heard.current.has(m.id) && m.author_id !== me.user_id && !m.deleted)) pop();
    if (!msgs.loading) heard.current = ids;
  }, [msgs.data, msgs.loading]); // eslint-disable-line
  const [unreadAtOpen, setUnreadAtOpen] = useState(0);  // counted once when the chat opens, like WhatsApp
  // the "unread messages" line is only worked out when you open the chat, never for messages arriving while you're in it
  useEffect(() => { if (!dividerChecked.current && msgs.data && !msgs.loading) { dividerChecked.current = true; const i = msgs.data.findIndex((m) => m.unread_divider); if (i >= 0) { setDivider(msgs.data[i].id); setUnreadAtOpen(msgs.data.slice(i).filter((x) => x.author_id !== me.user_id).length); } } }, [msgs.data, msgs.loading]); // eslint-disable-line
  useLayoutEffect(() => { const l = listRef.current; if (atBottom && !sel && l) l.scrollTop = l.scrollHeight; }, [msgs.data?.length, pending.length, uploads.length, kb?.height, !!reply, !!editing, st.open]); // eslint-disable-line
  // at the bottom, stay at the bottom: anything that grows after a message lands (photos loading, a line appearing) keeps the newest message in full view
  const stick = useRef(true);
  stick.current = atBottom && !sel;
  useEffect(() => {
    const l = listRef.current;
    if (!l) return undefined;
    const pin = () => { if (stick.current) l.scrollTop = l.scrollHeight; };
    const mo = new MutationObserver(pin);
    mo.observe(l, { childList: true, subtree: true });
    const ro = new ResizeObserver(pin);
    ro.observe(l);
    l.addEventListener("load", pin, true);
    return () => { mo.disconnect(); ro.disconnect(); l.removeEventListener("load", pin, true); };
  }, [!!msgs.data]); // eslint-disable-line
  // the message you held stays exactly where it was on screen while selection opens and the keyboard drops
  const anchor = useRef(null);
  const holdAnchor = () => {
    const a = anchor.current, list = listRef.current, el = a && document.getElementById(`msg-${a.id}`);
    if (!el || !list || Date.now() > a.until) return;
    const d = el.getBoundingClientRect().top - list.getBoundingClientRect().top - a.top;
    if (Math.abs(d) > 0.5) list.scrollTop += d;
  };
  useLayoutEffect(holdAnchor, [sel, kb?.height]); // eslint-disable-line
  useEffect(() => {
    // opening a chat clears its lock-screen notifications, like WhatsApp
    navigator.serviceWorker?.ready.then((r) => r.getNotifications()).then((ns) => ns.filter((n) => (n.data?.url || "") === `/chat/${id}`).forEach((n) => n.close())).catch(() => {});
  }, [id, msgs.data?.length]);
  useEffect(() => {
    if (!msgs.data) return;
    const d = msgs.data.filter((m) => !m.deleted && !gone[m.id]);  // deleted ones (even just tapped) never stay as the chat's last message
    patchChannelCache(id, d[d.length - 1] || null, { read: true, exact: true });
  }, [msgs.data, id, gone]);
  useEffect(() => { if (sp.get("camera")) setTimeout(() => camRef.current?.click(), 300); }, [sp]);
  // the horse list for structured input is kept on the phone, so choosing horses works straight away and with no signal
  useEffect(() => {
    if (!isGroup) return;
    const saved = readCache("/horses?status=active")?.data;
    if (saved && !horses.length) setHorses(saved);
    api.get("/horses", { params: { status: "active" } }).then((r) => { const hs = r.data.map((h) => ({ id: h.id, name: h.name })); setHorses(hs); writeCache("/horses?status=active", hs); }).catch(() => {});
  }, [isGroup]); // eslint-disable-line
  useEffect(() => {
    try { if (st.type && (st.entries.length || st.draft.horse)) localStorage.setItem(draftKey, JSON.stringify({ type: st.type, entries: st.entries, draft: st.draft, q: "", all: false })); else localStorage.removeItem(draftKey); } catch { /* full */ }
  }, [st, draftKey]);
  const openBar = () => setSt(st.type && st.hidden ? { ...st, hidden: false } : st.open ? emptyStructured() : { ...emptyStructured(), open: true });
  const discard = () => { if (window.confirm("Discard this unsent entry?")) setSt(emptyStructured()); };
  const dragY = useRef(0);
  const hideKeyboard = () => { const a = document.activeElement; if (a && /^(INPUT|TEXTAREA)$/.test(a.tagName)) a.blur(); };  // tap or drag down on the chat closes the keyboard, like WhatsApp
  const latest = msgs.data || [];
  const base = [...older.filter((o) => !latest.some((m) => m.id === o.id)), ...latest];
  const all = [...base, ...[...pending.filter((p) => !base.some((m) => m.client_id === p.client_id)).map((p) => ({ ...p, id: p.client_id, author_id: me.user_id, pending: true, ...(p.type === "structured" && p.preview ? { kind: "structured", structured: p.preview } : {}) })),
    ...uploads.filter((u) => !base.some((m) => m.client_id === u.client_id)).map((u) => ({ id: u.client_id, client_id: u.client_id, author_id: me.user_id, author_name: me.name, pending: true,
      kind: u.kind, text: u.text, created_at: u.created_at, attachments: u.items, upload: { p: u.p, failed: u.failed },
      // still failing after a few tries: Retry/Remove shown, so one stuck file never holds up the chat for good
      failed: u.refused || (u.tries >= 3 && !u.server_id ? "Still trying to send, the connection keeps dropping" : null) }))]
    .sort((a, b) => (a.created_at < b.created_at ? -1 : 1))]  // unsent items in the order they were entered, as they will arrive
    .map((m) => ({ ...m, pinned: pinnedIds.has(m.id) }))
    .flatMap((m) => (gone[m.id] === "me" ? [] : gone[m.id] === "everyone" && !m.deleted ? [{ ...m, deleted: true, text: "", attachments: [], structured: null, reactions: {} }] : [m]));
  const toggleSel = (mid) => setSel((s) => { const n = new Set(s); if (n.has(mid)) n.delete(mid); else n.add(mid); return n; });
  const selMs = sel ? all.filter((m) => sel.has(m.id)) : [];
  const reloadAll = () => { msgs.reload(); info.reload(); };
  const loadOlder = async () => {
    if (!all.length) return [];
    const r = await api.get(`/channels/${id}/messages`, { params: { before: all[0].created_at } });
    setOlder((o) => [...r.data, ...o]);
    return r.data;
  };
  const jumpTo = async (mid) => {
    setSearching(false);
    let found = all.some((m) => m.id === mid);
    for (let n = 0; !found && n < 15; n++) { const page = await loadOlder(); if (!page.length) break; found = page.some((m) => m.id === mid); }
    setTimeout(() => { document.getElementById(`msg-${mid}`)?.scrollIntoView({ block: "center", behavior: "smooth" }); setFlash(mid); setTimeout(() => setFlash(null), 1600); }, 120);
  };
  const jumped = useRef(null);
  useEffect(() => {
    // opened from a horse record: go straight to the original message
    const mid = sp.get("m");
    if (mid && msgs.data && jumped.current !== mid) { jumped.current = mid; setAtBottom(false); setTimeout(() => jumpTo(mid), 250); }
  }, [sp, msgs.data]); // eslint-disable-line
  const onScroll = (e) => {
    const el = e.currentTarget;
    setAtBottom(el.scrollHeight - el.scrollTop - el.clientHeight < 250);
    if (el.scrollTop < 40 && !busy && all.length >= 60) { const h = el.scrollHeight; loadOlder().then(() => requestAnimationFrame(() => { el.scrollTop = el.scrollHeight - h; })); }
  };
  const sEntries = st.open && st.type ? allEntries(st) : [];
  // every send is kept on the phone first (with one id the server uses to refuse repeats), then sent; no signal just means it waits
  const deliver = async (item, onRefused) => {
    outbox.add(item);
    if (outbox.all().filter((i) => !i.failed).length > 1 || outbox.blocked(item)) { outbox.flush(); return null; }  // earlier ones are still waiting: keep the order
    try {
      const data = await outbox.send(item);
      sent();
      return data;
    } catch (e) {
      if (!retryable(e)) onRefused(e);
      else outbox.update(item.client_id, { attempts: 1, next_at: Date.now() + 2000 });
      return null;
    }
  };
  const send = async () => {
    if (st.editing) {
      if (draftBlocked(st)) { toast.warning(`Finish ${st.draft.horse.name}'s details, or remove that horse, before saving`); return; }
      if (!sEntries.length) return;
      const snap = st;
      setSt(emptyStructured()); setAtBottom(true);
      try {
        const r = (await api.put(`/messages/${snap.editing}/structured`, { client_id: newId(), type: snap.type, entries: sEntries.map(({ horse_name, ...e }) => e) })).data;
        toast.success("Message edited");
        if (r.failed) toast.warning(`Edited, but ${r.failed} entr${r.failed > 1 ? "ies were" : "y was"} not saved to the horse record — please tell the office`);
        msgs.reload();
      } catch (e) { setSt(snap); toast.error(errMsg(e)); }  // refused (e.g. a horse already ticked): the sheet comes back as it was
      return;
    }
    if (sEntries.length) {
      if (draftBlocked(st)) { toast.warning(`Finish ${st.draft.horse.name}'s details, or remove that horse, before sending`); return; }
      const snap = st, label = typeDef(st.type)?.label || "Horse data";
      const item = { type: "structured", channel_id: id, client_id: newId(), payload: { type: st.type, entries: sEntries.map(({ horse_name, ...e }) => e) },
        text: [label, ...sEntries.map((e) => e.horse_name).filter(Boolean)].join("\n"), created_at: new Date().toISOString(), sending_at: Date.now(),
        // shown in the chat exactly as the saved card will look, so nothing changes when the server's copy arrives
        preview: { type: st.type, label, entries: sEntries.map((e, i) => ({ id: `p${i}`, horse_id: e.horse_id, horse_name: e.horse_name,
          values: e.values ? { ...e.values, note: e.note } : { start_date: e.start_date, last_date: e.last_date, temperature_c: e.temperature == null ? undefined : Math.round(e.temperature * 10) / 10, note: e.note,
            ...(e.race_date ? { race_date: e.race_date, days: e.days } : {}), ...(e.antepsin_start ? { antepsin_start: e.antepsin_start, antepsin_last: e.antepsin_last } : {}),
            ...(e.product ? { product: e.product } : {}), ...(e.amount_left ? { amount_left: e.amount_left } : {}),
            ...(e.racecourse ? { race_date: e.race_date, racecourse: e.racecourse, staff: (e.staff_ids || []).map((id, i) => ({ id, name: (e.staff_names || [])[i] })) } : {}) } })) } };
      setSt(emptyStructured()); setAtBottom(true);
      const r = await deliver(item, (e) => { outbox.remove(item.client_id); setSt(snap); toast.error(errMsg(e)); });  // refused (e.g. a horse not allowed): the form comes back as it was
      if (r) {
        const failed = (r.structured?.entries || []).filter((e) => e.status !== "saved").length;
        if (failed) toast.warning(`Sent, but ${failed} entr${failed > 1 ? "ies were" : "y was"} not saved to the horse record — please tell the office`);
        msgs.reload();
      }
      return;
    }
    if (!text.trim()) return;
    if (editing) {
      try { await api.patch(`/messages/${editing.id}`, { text }); setEditing(null); setText(""); msgs.reload(); } catch (e) { toast.error(errMsg(e)); }
      return;
    }
    const item = { channel_id: id, text, client_id: newId(), reply_to: reply?.id, created_at: new Date().toISOString(), sending_at: Date.now() };
    setText(""); setReply(null); setAtBottom(true);
    inputRef.current?.focus({ preventScroll: true });  // keyboard stays up after sending, like WhatsApp
    const r = await deliver(item, (e) => { outbox.update(item.client_id, { failed: errMsg(e) }); toast.error(errMsg(e)); });  // refused: stays in the chat marked "Not sent"
    if (r) { msgs.setData((d) => (d && !d.some((m) => m.id === r.id) ? [...d, r] : d)); msgs.reload(); }
  };
  const sendDocument = (file) => startUpload({ channel_id: id, kind: "document", files: [file], user_id: me.user_id });
  const pickFiles = (list) => {
    const fs = Array.from(list || []);
    if (!fs.length) return;
    const media = fs.filter((f) => f.type.startsWith("image/") || f.type.startsWith("video/"));
    if (media.length) setPhotos((p) => [...p, ...media].slice(0, 10));
    fs.filter((f) => !media.includes(f)).forEach(sendDocument);
    setAtBottom(true);
  };
  const sendPhotos = (caption) => {
    const vids = photos.filter((f) => f.type.startsWith("video/")), imgs = photos.filter((f) => !f.type.startsWith("video/"));
    if (imgs.length) startUpload({ channel_id: id, kind: "photo", files: imgs, text: vids.length ? "" : caption, reply_to: reply?.id, user_id: me.user_id });
    vids.forEach((v, i) => startUpload({ channel_id: id, kind: "video", files: [v], text: !imgs.length && i === 0 ? caption : "", reply_to: reply?.id, user_id: me.user_id }));
    setPhotos([]); setReply(null); setAtBottom(true);
  };
  useEffect(() => {
    const done = (e) => { if (e.detail === id) msgs.reload(); };
    const retry = (e) => retryUpload(e.detail);
    window.addEventListener("ya:upload-done", done); window.addEventListener("ya:retry-upload", retry);
    return () => { window.removeEventListener("ya:upload-done", done); window.removeEventListener("ya:retry-upload", retry); };
  }, [id]); // eslint-disable-line
  // a finished upload hands over to the real message only once it's in the list, so nothing blinks
  useEffect(() => { uploads.filter((u) => u.server_id && base.some((m) => m.client_id === u.client_id)).forEach((u) => dropUpload(u.client_id)); }, [msgs.data, uploads]); // eslint-disable-line
  // photos and voice notes from others are fetched before you reach them, so they're already there when you scroll
  useEffect(() => {
    (msgs.data || []).slice(-30).flatMap((m) => m.attachments || []).filter((a) => /^(image|audio)\//.test(a.mime)).forEach((a) => getMedia(a.id).catch(() => {}));
  }, [msgs.data?.length]); // eslint-disable-line
  const rec = useVoiceRecorder((blob) => {
    startUpload({ channel_id: id, kind: "voice", files: [new File([blob], "voice.webm", { type: blob.type.split(";")[0] })], user_id: me.user_id });
    setAtBottom(true);
  }, () => toast("Swipe up on the mic to record a voice note", { id: "voice-hint" }));
  const flag = (f) => api.post(`/channels/${id}/flags`, f).then(() => toast.success("Updated"));
  const canEdit = (m) => m.author_id === me.user_id && !m.deleted && !m.pending && (m.kind || "text") === "text" && !(m.attachments || []).length && ageMs(m) < 15 * 60e3;
  const canEditSt = (m) => m.kind === "structured" && m.structured?.entries?.length > 0 && !m.deleted && !m.pending && !m.forwarded && (m.author_id === me.user_id || can(me, "chat.edit_structured_any"));
  const canDeleteAll = (m) => !m.deleted && (can(me, "users.manage") || (m.author_id === me.user_id && ageMs(m) < 2 * 864e5));
  const onAction = async (a, arg) => {
    const m = menu;
    try {
      if (a === "react") await api.post(`/messages/${m.id}/react`, { emoji: arg });
      if (a === "reply") { setReply(m); setTimeout(() => inputRef.current?.focus({ preventScroll: true }), 50); return; }
      if (a === "copy") { await navigator.clipboard.writeText(m.text || m.transcript || ""); toast.success("Copied"); return; }
      if (a === "star") await api.post(`/messages/${m.id}/star`);
      if (a === "pin") { await api.post(`/messages/${m.id}/pin`); info.reload(); }
      if (a === "edit" && m.kind === "structured") {
        if ((st.entries.length || st.draft.horse) && !st.editing && !window.confirm("Replace the entry you haven't sent yet with this message?")) return;
        hideKeyboard(); setSt(fromMessage(m)); return;
      }
      if (a === "edit") { setEditing(m); setText(m.text); setReply(null); setTimeout(() => inputRef.current?.focus({ preventScroll: true }), 50); return; }
      if (a === "delete") {
        const el = document.getElementById(`msg-${m.id}`), list = listRef.current;
        if (el && list) anchor.current = { id: m.id, top: el.getBoundingClientRect().top - list.getBoundingClientRect().top, until: Date.now() + 1200 };
        hideKeyboard(); setSel(new Set([m.id]));
        [60, 200, 400, 700, 1000].forEach((ms) => setTimeout(holdAnchor, ms));
        return;
      }
      if (["forward", "info"].includes(a)) { setSheet({ type: a, m }); return; }
      msgs.reload();
    } catch (e) { toast.error(errMsg(e)); }
  };
  const mentionQ = (/(^|\s)@([\wÀ-ÿ'’-]*)$/.exec(text) || [])[2];
  const pickMention = (x) => { setText(text.replace(/@([\wÀ-ÿ'’-]*)$/, `@${x.name.split(" ")[0]} `)); inputRef.current?.focus(); };
  const canSend = sEntries.length > 0 || !!text.trim();
  const newBelow = !atBottom;
  return (
    <EditsCtx.Provider value={(mid) => setSheet({ type: "edits", id: mid })}>
    <div className="wa-thread fixed inset-x-0 top-[var(--sat)] max-w-[760px] mx-auto h-[calc(100dvh-var(--sat))] flex flex-col overflow-hidden bg-[#f5f4ef]" data-testid="chat-thread"
      style={{ boxShadow: "0 -100vh 0 0 #1f3a2e, 0 100vh 0 0 #f8f7f2", ...(kb ? { height: kb.height, borderTop: "var(--sat) solid #1f3a2e" } : {}) }}>
      {sel ? (
        <header className="shrink-0 z-30 bg-[#1f3a2e] text-white px-3 h-[60px] flex items-center justify-between" data-testid="select-bar">
          <button onClick={() => setSel(null)} className="h-11 px-2 text-[16px] font-semibold active:opacity-70" data-testid="select-cancel">Cancel</button>
          <span className="text-[17px] font-bold" data-testid="select-count">{sel.size} selected</span>
          <span className="w-[64px]" />
        </header>
      ) : <Header info={info.data} flag={flag} onSearch={() => setSearching(true)} />}
      {searching && <SearchBar cid={id} onPick={jumpTo} onClose={() => setSearching(false)} />}
      {!(kb && st.open) && <PinnedBar pins={info.data?.pinned} onJump={jumpTo} onHold={(p) => setSheet({ type: "pin", m: p })} />}
      {isGroup && <StructuredBar open={st.open} onOpen={openBar} resume={st.type && st.hidden ? { label: typeDef(st.type)?.label, n: sEntries.length } : null} onDiscard={discard} />}
      {st.open && !st.type && <StructuredPanel s={st} set={setSt} horses={horses} maxH={kb ? Math.max(150, kb.height - 175) : undefined} />}
      <div ref={listRef} onScroll={onScroll} onClick={hideKeyboard} onTouchStart={(e) => { dragY.current = e.touches[0].clientY; }}
        onTouchMove={(e) => { if (kb && e.touches[0].clientY - dragY.current > 40) hideKeyboard(); }}
        className="flex-1 min-h-0 py-2 overflow-y-auto relative" data-testid="thread-messages">
        {msgs.loading && !msgs.data ? <Spinner /> : all.map((m, i) => {
          const prev = all[i - 1], next = all[i + 1];
          const newDay = !prev || dayKey(prev.created_at) !== dayKey(m.created_at);
          const first = newDay || prev.author_id !== m.author_id || m.id === divider;
          const last = !next || next.author_id !== m.author_id || dayKey(next.created_at) !== dayKey(m.created_at) || next.id === divider;
          const unreadCount = m.id === divider ? unreadAtOpen : 0;
          return (
            <div key={m.id} className="relative">
              {newDay && <div className="flex justify-center my-3"><span className="px-2 text-[12.5px] font-medium text-[#6f7a72]" data-testid="thread-day">{dayLabel(m.created_at)}</span></div>}
              {m.id === divider && <div className="my-2 py-1 bg-[#e4eae0] text-center text-[13px] text-[#2f4a3c]" data-testid="unread-divider">{unreadCount} unread message{unreadCount > 1 ? "s" : ""}</div>}
              <div className={`relative transition-[padding] duration-150 ${sel ? "pl-9" : ""} ${sel?.has(m.id) ? "bg-[#1f3a2e]/[0.06]" : ""}`}>
              {sel && !m.pending && <button onClick={(e) => { e.stopPropagation(); toggleSel(m.id); }} className="absolute inset-0 z-10 flex items-center pl-2.5" aria-label={sel.has(m.id) ? "Untick message" : "Tick message"} data-testid={`select-${m.id}`}>
                <span className={`h-[22px] w-[22px] rounded-full border-2 flex items-center justify-center ${sel.has(m.id) ? "bg-[#1f3a2e] border-[#1f3a2e]" : "border-[#9aa39c] bg-white"}`}>{sel.has(m.id) && <Check className="h-3.5 w-3.5 text-white" strokeWidth={3} />}</span>
              </button>}
              <Bubble m={m} mine={m.author_id === me.user_id} first={first} last={last} group={isGroup} reload={msgs.reload} staff={staff} me={me} names={names}
                onMenu={setMenu} onReply={(x) => { setReply(x); inputRef.current?.focus({ preventScroll: true }); }} onPhoto={(imgs, idx, cap) => setViewer({ imgs, idx, cap })} onQuote={jumpTo} onReactions={(x) => setSheet({ type: "reactions", id: x.id })} flash={flash === m.id} />
              </div>
            </div>
          );
        })}
        <div ref={endRef} className="h-1" />
      </div>
      {newBelow && <button onClick={() => { setAtBottom(true); listRef.current?.scrollTo({ top: listRef.current.scrollHeight, behavior: "smooth" }); }}
        className="absolute right-3 bottom-[84px] z-20 h-10 w-10 rounded-full bg-white wa-bubble flex items-center justify-center" style={kb ? { bottom: 64 } : undefined} aria-label="Jump to latest" data-testid="jump-latest"><ChevronDown className="h-6 w-6 text-[#54656f]" /></button>}
      {sel ? (
        <div className="shrink-0 bg-[#f8f7f2] border-t border-[#e2e4dc] px-4 pt-2 pb-[max(env(safe-area-inset-bottom),8px)] flex items-center justify-between" data-testid="select-actions">
          <span className="text-[14px] text-[#56625a]">Tap messages to tick them</span>
          <button disabled={!sel.size} onClick={() => setSheet({ type: "delete", ms: selMs })} className="h-11 px-4 rounded-[12px] bg-[#e5484d] text-white text-[15px] font-semibold flex items-center gap-1.5 disabled:opacity-40 active:scale-95 transition-transform" data-testid="select-delete"><Trash2 className="h-[18px] w-[18px]" />Delete</button>
        </div>
      ) : <div className={`shrink-0 bg-[#f8f7f2] border-t border-[#e2e4dc] px-2 pt-2 ${kb ? "pb-1.5" : "pb-[max(env(safe-area-inset-bottom),8px)]"}`} data-testid="composer-bar">
        {mentionQ !== undefined && members.length > 0 && <MentionPicker members={members} q={mentionQ.toLowerCase()} onPick={pickMention} />}
        {(reply || editing) && <div className="mx-1 mb-1.5 rounded-[10px] bg-white border-l-4 px-2.5 py-1.5 flex justify-between gap-2 text-[13px]" style={{ borderColor: editing ? "#25d366" : colourFor(reply.author_name) }} data-testid={editing ? "composer-editing" : "composer-reply"}>
          <span className="min-w-0">{editing ? <span className="font-semibold block text-[#1f8a5a] flex items-center gap-1"><Pencil className="h-3.5 w-3.5" />Editing message</span>
            : <span className="font-semibold block" style={{ color: colourFor(reply.author_name) }}>~ {reply.author_name}</span>}
            <span className="text-[#54656f] line-clamp-1">{((editing || reply).text || `[${(editing || reply).kind}]`).slice(0, 80)}</span></span>
          <button onClick={() => { setReply(null); if (editing) { setEditing(null); setText(""); } }} aria-label="Cancel" data-testid="composer-cancel-context"><X className="h-4 w-4 text-[#54656f]" /></button></div>}
        <div className="flex items-end gap-2">
          <input ref={fileRef} type="file" hidden multiple onChange={(e) => { pickFiles(e.target.files); e.target.value = ""; }} accept="image/*,video/*,application/pdf,.csv,.xlsx,.docx,.txt" data-testid="composer-file-input" />
          <input ref={camRef} type="file" hidden accept="image/*" capture="environment" onChange={(e) => { pickFiles(e.target.files); e.target.value = ""; }} data-testid="composer-camera-input" />
          {rec.st ? <VoiceRecorderBar rec={rec} /> : <>
            <button aria-label="Attach file" onClick={() => fileRef.current.click()} className="h-10 w-9 shrink-0 flex items-center justify-center text-[#1f3a2e]" data-testid="composer-attach-btn"><Plus className="h-7 w-7" strokeWidth={1.5} /></button>
            {sEntries.length > 0 ? (
              <button type="button" onClick={() => setSt({ ...st, hidden: false })} className="flex-1 min-h-[40px] rounded-[14px] bg-white border-[1.5px] border-[#9fb3a2] px-3.5 flex items-center text-left text-[15px] text-[#2f4a3c]" data-testid="composer-structured-summary">
                <Paperclip className="h-4 w-4 mr-2 shrink-0" />{sEntries.length} horse{sEntries.length > 1 ? "s" : ""} ready to send</button>
            ) : (
              <textarea ref={inputRef} rows={1} value={text} onChange={(e) => setText(e.target.value)} aria-label="Message" data-testid="composer-input"
                onTouchEnd={(e) => { if (document.activeElement !== e.currentTarget) { e.preventDefault(); e.currentTarget.focus({ preventScroll: true }); } }}
                onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && window.matchMedia("(pointer: fine)").matches) { e.preventDefault(); send(); } }}
                className="flex-1 resize-none rounded-[14px] bg-white border-[1.5px] border-[#cfd6cc] focus:border-[#3d6b52] px-3.5 py-[8px] min-h-[40px] text-[17px] leading-[22px] focus:outline-none max-h-32 transition-colors" />
            )}
            {!canSend && <button aria-label="Take photo" onClick={() => camRef.current.click()} className="h-10 w-9 shrink-0 flex items-center justify-center text-[#1f3a2e]" data-testid="composer-camera-btn"><Camera className="h-[26px] w-[26px]" strokeWidth={1.5} /></button>}
          </>}
          {canSend && !rec.st ? (
            <button aria-label={editing ? "Save edit" : "Send"} onMouseDown={(e) => e.preventDefault()} onClick={send} disabled={busy} className="h-10 w-10 rounded-[12px] bg-[#1f3a2e] text-white flex items-center justify-center shrink-0 active:scale-95 transition-transform" data-testid="composer-send-btn">{editing ? <Check className="h-5 w-5" /> : <SendHorizontal className="h-[18px] w-[18px]" />}</button>
          ) : rec.st ? null : (
            <div className="relative shrink-0">
              {rec.lift != null && <div className="absolute bottom-12 left-1/2 -translate-x-1/2 flex flex-col items-center text-[#54656f] pointer-events-none" data-testid="voice-swipe-hint">
                <ChevronDown className="h-5 w-5 rotate-180 animate-bounce" style={{ opacity: rec.lift > 45 ? 0.3 : 1 }} /></div>}
              <button aria-label="Swipe up to record voice note" {...rec.bind} disabled={busy} style={{ touchAction: "none", transform: `translateY(${-(rec.lift || 0)}px)` }}
                className={`h-10 w-10 rounded-[12px] flex items-center justify-center text-white select-none ${rec.lift > 45 ? "bg-[#e5484d]" : "bg-[#1f3a2e]"} transition-colors`} data-testid="composer-voice-btn">
                <Mic className="h-[19px] w-[19px]" />
              </button>
            </div>
          )}
        </div>
      </div>}
      {st.open && st.type && !st.hidden && <StructuredPanel s={st} set={setSt} horses={horses} kb={kb}
        sheet={{ groupName: info.data?.name || "group", onPost: send, onClose: () => { hideKeyboard(); setSt(st.entries.length || st.draft.horse ? { ...st, hidden: true } : emptyStructured()); } }} />}
      {createPortal(<div className="wa-thread">
      {menu && <MessageMenu m={menu} mine={menu.author_id === me.user_id} canEdit={canEdit(menu) || canEditSt(menu)} onAction={onAction} onClose={() => setMenu(null)}>
        <div className={`rounded-[16px] px-[11px] pt-[6px] pb-[7px] ${menu.kind === "structured" && menu.structured?.entries?.length ? "bg-white border border-[#e0e4db]" : menu.author_id === me.user_id ? "bg-[#dbe7d5]" : "bg-white"}`}><Body m={menu} names={names} /></div>
      </MessageMenu>}
      {sheet?.type === "delete" && <DeleteSheet ms={sheet.ms} canEveryone={sheet.ms.every(canDeleteAll)} onClose={() => setSheet(null)}
        onOptimistic={(scope) => { setGone((g) => ({ ...g, ...Object.fromEntries(sheet.ms.map((x) => [x.id, scope])) })); setSel(null); }}
        onDone={(scope, failed) => { if (failed.length) setGone((g) => { const n = { ...g }; failed.forEach((f) => delete n[f]); return n; }); reloadAll(); }} />}
      {sheet?.type === "forward" && <ForwardSheet m={sheet.m} currentId={id} onClose={() => { setSheet(null); msgs.reload(); }} />}
      {sheet?.type === "info" && <InfoSheet m={sheet.m} onClose={() => setSheet(null)} />}
      {sheet?.type === "reactions" && all.find((x) => x.id === sheet.id) && (() => {
        const rm = all.find((x) => x.id === sheet.id);
        const nameOf = (u) => (info.data?.members || []).find((x) => x.user_id === u)?.name || (u === me.user_id ? me.name : null);
        return <ReactionsSheet m={rm} meId={me.user_id} nameOf={nameOf} colour={colourFor} onClose={() => setSheet(null)}
          onAdd={() => { setSheet(null); setMenu(rm); }}
          onRemove={async (e) => { setSheet(null); try { await api.post(`/messages/${rm.id}/react`, { emoji: e }); msgs.reload(); } catch (err) { toast.error(errMsg(err)); } }} />;
      })()}
      {sheet?.type === "pin" && (
        <Sheet title="Pinned message" onClose={() => setSheet(null)} testid="pinned-sheet">
          <p className="px-4 pt-3 text-[15px] text-[#54656f] line-clamp-2">{sheet.m.text || `[${sheet.m.kind}]`}</p>
          <button onClick={() => { const mid = sheet.m.id; setSheet(null); jumpTo(mid); }} className="w-full text-left px-4 py-3.5 text-[17px] border-b border-black/[0.07]" data-testid="pinned-sheet-goto">Go to message</button>
          <button onClick={async () => { const mid = sheet.m.id; setSheet(null); try { await api.post(`/messages/${mid}/pin`); info.reload(); toast.success("Unpinned"); } catch (e) { toast.error(errMsg(e)); } }}
            className="w-full text-left px-4 py-3.5 text-[17px] text-[#e5484d]" data-testid="pinned-sheet-unpin">Unpin</button>
        </Sheet>
      )}
      {sheet?.type === "edits" && <EditsSheet id={sheet.id} onClose={() => setSheet(null)} />}
      {photos.length > 0 && <PhotoSendPreview files={photos} setFiles={setPhotos} onSend={sendPhotos} busy={busy} />}
      {viewer && <Lightbox images={viewer.imgs} index={viewer.idx} caption={viewer.cap} onClose={() => setViewer(null)} />}
      </div>, document.body)}
    </div>
    </EditsCtx.Provider>
  );
}

export default function ChatThread() {
  const { id } = useParams();
  useStructuredTypes();  // category fields for structured bubbles, even if this phone never opened the panel
  return <ChatThreadInner key={id} />;  // a fresh screen per chat, so replies, drafts and photos never carry over
}
