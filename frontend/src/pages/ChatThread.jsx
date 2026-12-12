import { useEffect, useRef, useState } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router-dom";
import { Plus, Camera, Mic, SendHorizontal, Square, CheckCheck, Check, FileText, Clock, ChevronLeft, ChevronDown, MoreHorizontal, Pin, Archive, Star, Paperclip } from "lucide-react";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { toast } from "sonner";
import { api, errMsg, useFetch, outbox, newId, openAttachment } from "@/lib/api";
import { Spinner, Btn } from "@/components/Shell";
import ProposalCard from "@/components/ProposalCard";
import { useRecorder } from "@/components/AskPanel";
import { StructuredBar, StructuredPanel, emptyStructured, allEntries, draftBlocked } from "@/components/StructuredInput";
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

function Attachment({ a }) {
  const [url, setUrl] = useState(null);
  useEffect(() => { if (a.mime.startsWith("image/") || a.mime.startsWith("audio/") || a.mime.startsWith("video/")) openAttachment(a.id).then(setUrl).catch(() => {}); }, [a.id, a.mime]);
  if (a.mime.startsWith("image/")) return url ? <img src={url} alt={a.filename} className="rounded-[12px] max-h-72 mt-1" data-testid="msg-image" /> : <div className="h-24 w-40 bg-black/5 rounded-[12px] mt-1" />;
  if (a.mime.startsWith("audio/")) return url ? <audio controls src={url} className="mt-1 max-w-full" data-testid="msg-audio" /> : null;
  if (a.mime.startsWith("video/")) return url ? <video controls src={url} className="mt-1 rounded-[12px] max-h-72" /> : null;
  return <button onClick={async () => window.open(await openAttachment(a.id), "_blank")} className="mt-1 flex items-center gap-2 text-sm underline" data-testid="msg-document"><FileText className="h-4 w-4" />{a.filename}</button>;
}

function Transcript({ m, mine, reload }) {
  const [edit, setEdit] = useState(false);
  const [t, setT] = useState(m.transcript || "");
  if (m.transcription_status === "failed" && !m.transcript) return <p className="text-xs text-[#991b1b] mt-1">Transcription unavailable — {mine ? "type the instruction instead" : "listen to audio"}.</p>;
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
  if (m.pending) return <span className="flex items-center gap-0.5" data-testid="msg-pending"><Clock className="h-3 w-3" />not yet sent</span>;
  if (m.read_by >= m.member_count && m.member_count > 0) return <CheckCheck className="h-4 w-4 text-[#53bdeb]" aria-label="Read by all" />;
  return m.read_by > 0 ? <CheckCheck className="h-4 w-4" aria-label={`Read by ${m.read_by}`} /> : <Check className="h-4 w-4" aria-label="Sent" />;
}

const dmy = (d) => (d ? `${d.slice(8, 10)}/${d.slice(5, 7)}` : "");

function StructuredTable({ s }) {
  const dates = s.type === "peptizole" || s.type === "antepsin", temp = s.type === "temperatures";
  const cols = dates ? "grid-cols-[1fr_auto_auto]" : temp ? "grid-cols-[1fr_auto]" : "grid-cols-1";
  return (
    <div className={`grid ${cols} gap-x-5 gap-y-1.5 text-[17px] leading-[22px] text-[#111b21] min-w-[min(270px,72vw)]`} data-testid="msg-structured">
      <p className="font-semibold">{s.label}</p>
      {dates && <><p className="text-[12px] text-[#667781] self-end text-right">Start date</p><p className="text-[12px] font-bold text-[#b42318] self-end text-right">Last date</p></>}
      {temp && <p />}
      {s.entries.map((e) => (
        <div key={e.id} className="contents" data-testid={`msg-structured-row-${e.horse_id}`}>
          <div className="min-w-0"><p>{e.horse_name}</p>{e.values?.note && <p className="text-[13px] leading-4 text-[#667781]">{e.values.note}</p>}</div>
          {dates && <><p className="text-right tabular-nums">{dmy(e.values.start_date)}</p><p className="text-right tabular-nums font-bold text-[#b42318]">{dmy(e.values.last_date)}</p></>}
          {temp && <p className="text-right tabular-nums">{e.values.temperature_c}°</p>}
        </div>
      ))}
    </div>
  );
}

function Body({ m }) {
  if (m.kind === "structured" && m.structured?.entries?.length) return <StructuredTable s={m.structured} />;
  if (m.kind === "structured" && m.text) {
    const [head, ...rows] = m.text.split("\n");
    return <div className="text-[17px] leading-[22px] text-[#111b21]" data-testid="msg-structured"><p className="font-semibold">{head}</p>{rows.map((r, i) => <p key={i}>{r}</p>)}</div>;
  }
  return m.text ? <p className="text-[17px] leading-[22px] text-[#111b21] whitespace-pre-wrap break-words">{m.text}</p> : null;
}

function Actions({ m, mine, me, reload, onReply, open, setOpen }) {
  return (
    <DropdownMenu open={open} onOpenChange={setOpen}>
      <DropdownMenuTrigger className={`absolute top-1 right-1 h-6 w-6 rounded-full flex items-center justify-center bg-inherit text-[#8696a0] transition-opacity ${open ? "opacity-100" : "opacity-0 group-hover:opacity-100"}`}
        aria-label="Message options" data-testid={`msg-menu-${m.id}`}><ChevronDown className="h-4 w-4" /></DropdownMenuTrigger>
      <DropdownMenuContent align="end">
        <DropdownMenuItem onClick={() => onReply(m)} data-testid={`msg-reply-${m.id}`}>Reply</DropdownMenuItem>
        <DropdownMenuItem onClick={() => api.post(`/messages/${m.id}/react`, { emoji: "👍" }).then(reload)} data-testid={`msg-react-${m.id}`}>React 👍</DropdownMenuItem>
        {!mine && me.features?.tasks && <DropdownMenuItem onClick={() => api.post(`/messages/${m.id}/ack`).then(reload)} data-testid={`msg-ack-${m.id}`}>Acknowledge</DropdownMenuItem>}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

const Tail = ({ mine }) => (
  <svg viewBox="0 0 8 13" width="8" height="13" className={`absolute bottom-0 ${mine ? "-right-[7px]" : "-left-[7px] -scale-x-100"}`} aria-hidden="true">
    <path d="M0 13h8C4 13 1 10 0 4z" fill={mine ? "#d9fdd3" : "#ffffff"} />
  </svg>
);

function Bubble({ m, mine, first, last, group, reload, onReply, staff, me }) {
  const [open, setOpen] = useState(false);
  const reactions = Object.entries(m.reactions || {}).filter(([, u]) => u.length);
  const tap = (e) => { if (!m.pending && e.currentTarget.contains(e.target) && !e.target.closest("button,a,audio,video,img,textarea,input,[role=menuitem]")) setOpen(true); };
  return (
    <div className={`flex items-end gap-1.5 ${mine ? "justify-end pr-3 pl-12" : "justify-start pl-2 pr-10"} ${first ? "mt-2" : "mt-[3px]"} ${reactions.length ? "mb-3" : ""} ya-fade`} data-testid={`message-${m.id}`}>
      {group && !mine && (last ? <div className="h-8 w-8 rounded-full shrink-0 flex items-center justify-center text-[13px] font-semibold text-white" style={{ background: colourFor(m.author_name) }} data-testid="msg-avatar">{(m.author_name || "?")[0]}</div> : <div className="w-8 shrink-0" />)}
      <div onClick={tap} className={`group relative max-w-[88%] min-w-[84px] rounded-[18px] px-[11px] pt-[6px] pb-[7px] wa-bubble ${mine ? "bg-[#d9fdd3]" : "bg-white"} ${last ? (mine ? "rounded-br-[4px]" : "rounded-bl-[4px]") : ""} ${m.pending ? "opacity-70" : ""}`}>
        {last && <Tail mine={mine} />}
        {!m.pending && <Actions m={m} mine={mine} me={me} reload={reload} onReply={onReply} open={open} setOpen={setOpen} />}
        {group && !mine && first && <div className="text-[15px] font-semibold leading-5 mb-0.5 pr-5" style={{ color: colourFor(m.author_name) }} data-testid="msg-author">~ {m.author_name}</div>}
        {m.reply_preview && (
          <div className="rounded-[10px] bg-black/[0.05] border-l-4 px-2.5 py-1.5 mb-1.5" style={{ borderColor: colourFor(m.reply_preview.author) }} data-testid="msg-reply-quote">
            <div className="text-[14px] font-semibold" style={{ color: colourFor(m.reply_preview.author) }}>~ {m.reply_preview.author}</div>
            <div className="text-[14px] text-[#54656f] line-clamp-3">{m.reply_preview.text}</div>
          </div>
        )}
        <Body m={m} />
        {(m.attachments || []).map((a) => <Attachment key={a.id} a={a} />)}
        {m.kind === "voice" && <Transcript m={m} mine={mine} reload={reload} />}
        {me.features?.tasks && m.acks?.length > 0 && <p className="text-[11px] text-[#2e8b57]">Acknowledged by {m.acks.map((a) => a.name.split(" ")[0]).join(", ")}</p>}
        <div className="float-right ml-3 -mb-1 mt-1 flex items-center gap-1 text-[12px] leading-4 text-[#667781]" data-testid="msg-time">
          <span>{timeOf(m.created_at)}</span>{mine && <Ticks m={m} />}
        </div>
        <div className="clear-both" />
        {reactions.length > 0 && <div className="absolute -bottom-3 left-3 bg-white rounded-full px-1.5 py-0.5 text-xs wa-bubble" data-testid="msg-reactions">{reactions.map(([e, u]) => `${e}${u.length > 1 ? " " + u.length : ""}`).join(" ")}</div>}
        {m.proposal && me.features?.tasks && <ProposalCard key={m.proposal.id + m.proposal.status + (m.proposal.items || []).map((i) => i.status).join()} proposal={{ ...m.proposal, canManage: can(me, "tasks.manage_all") }}
          staff={staff} onChange={reload} mine={mine} />}
      </div>
    </div>
  );
}

function Header({ info, flag }) {
  const nav = useNavigate();
  const names = [...new Set((info?.members || []).map((x) => x.name).filter(Boolean))].join(", ");
  return (
    <header className="sticky top-0 z-30 bg-[#f4f2ee] px-3 pb-2 pt-[max(env(safe-area-inset-top),8px)] flex items-center gap-2.5">
      <button onClick={() => (window.history.length > 1 ? nav(-1) : nav("/"))} aria-label="Back" data-testid="page-back-btn" className="h-11 w-11 shrink-0 rounded-full bg-white border border-black/[0.06] shadow-[0_1px_3px_rgba(0,0,0,0.08)] flex items-center justify-center"><ChevronLeft className="h-6 w-6" strokeWidth={2.2} /></button>
      {info?.photo ? <img src={info.photo} alt="" className="h-10 w-10 rounded-full object-cover shrink-0" /> : <div className="h-10 w-10 rounded-full bg-[#dfe5e7] shrink-0 flex items-center justify-center font-semibold text-[#54656f]">{(info?.name || "?")[0]}</div>}
      <div className="flex-1 min-w-0">
        <h1 className="text-[17px] font-semibold leading-[22px] text-black truncate" data-testid="page-title">{info?.name || "…"}</h1>
        <p className="text-[13px] leading-4 text-[#667781] truncate" data-testid="thread-members">{info ? (info.type === "group" ? names : "tap here for contact info") : ""}</p>
      </div>
      <DropdownMenu><DropdownMenuTrigger className="h-11 px-4 rounded-full bg-white border border-black/[0.06] shadow-[0_1px_3px_rgba(0,0,0,0.08)] flex items-center" aria-label="Chat options" data-testid="thread-options"><MoreHorizontal className="h-5 w-5" /></DropdownMenuTrigger>
        <DropdownMenuContent align="end">
          <DropdownMenuItem onClick={() => flag({ pinned: true })}><Pin className="h-4 w-4 mr-2" />Pin</DropdownMenuItem>
          <DropdownMenuItem onClick={() => flag({ favorite: true })}><Star className="h-4 w-4 mr-2" />Favourite</DropdownMenuItem>
          <DropdownMenuItem onClick={() => flag({ archived: true })} data-testid="thread-archive"><Archive className="h-4 w-4 mr-2" />Archive</DropdownMenuItem>
        </DropdownMenuContent></DropdownMenu>
    </header>
  );
}

export default function ChatThread() {
  const { id } = useParams();
  const [sp] = useSearchParams();
  const me = useMe();
  const info = useFetch(`/channels/${id}`);
  const msgs = useFetch(`/channels/${id}/messages`);
  const { data: staff } = useFetch("/staff");
  const [text, setText] = useState("");
  const [reply, setReply] = useState(null);
  const [busy, setBusy] = useState(false);
  const [st, setSt] = useState(emptyStructured());
  const [horses, setHorses] = useState([]);
  const fileRef = useRef(), camRef = useRef(), endRef = useRef();
  const [pending, setPending] = useState(outbox.all().filter((o) => o.channel_id === id));
  const isGroup = info.data?.type === "group";
  useEffect(() => { const t = setInterval(() => { msgs.reload(); setPending(outbox.all().filter((o) => o.channel_id === id)); }, 5000); return () => clearInterval(t); }, [id]); // eslint-disable-line
  useEffect(() => { endRef.current?.scrollIntoView({ block: "end" }); }, [msgs.data?.length, pending.length]);
  useEffect(() => { if (sp.get("camera")) setTimeout(() => camRef.current?.click(), 300); }, [sp]);
  useEffect(() => { if (st.open && !horses.length) { api.get("/horses", { params: { status: "active" } }).then((r) => setHorses(r.data.map((h) => ({ id: h.id, name: h.name })))).catch(() => {}); } }, [st.open]); // eslint-disable-line
  const sEntries = st.open && st.type ? allEntries(st) : [];
  const send = async () => {
    if (sEntries.length) {
      if (draftBlocked(st)) { toast.warning(`Finish ${st.draft.horse.name}'s details, or remove that horse, before sending`); return; }
      setBusy(true);
      try {
        const r = await api.post(`/channels/${id}/structured`, { client_id: newId(), type: st.type, entries: sEntries.map(({ horse_name, ...e }) => e) });
        const failed = (r.data.structured?.entries || []).filter((e) => e.status !== "saved").length;
        if (failed) toast.warning(`Sent, but ${failed} entr${failed > 1 ? "ies were" : "y was"} not saved to the horse record — please tell the office`);
        setSt(emptyStructured()); msgs.reload();
      } catch (e) { toast.error(errMsg(e)); } finally { setBusy(false); }
      return;
    }
    if (!text.trim()) return;
    const item = { channel_id: id, text, client_id: newId(), reply_to: reply?.id, created_at: new Date().toISOString() };
    setText(""); setReply(null);
    try { await api.post(`/channels/${id}/messages`, item); msgs.reload(); }
    catch (e) { if (!e.response) { outbox.add(item); setPending(outbox.all().filter((o) => o.channel_id === id)); toast.warning("Offline — message queued, not yet on server"); } else toast.error(errMsg(e)); }
  };
  const upload = async (file) => {
    if (!file) return;
    setBusy(true);
    try {
      const fd = new FormData(); fd.append("file", file); fd.append("channel_id", id);
      const a = (await api.post("/attachments", fd)).data;
      if (a.duplicate) toast.info("This file was already shared here — not processed twice");
      const kind = file.type.startsWith("image/") ? "photo" : file.type.startsWith("video/") ? "video" : "document";
      await api.post(`/channels/${id}/messages`, { text, client_id: newId(), attachment_ids: [a.id], kind, analyse: !a.duplicate });
      setText(""); msgs.reload();
    } catch (e) { toast.error(errMsg(e)); } finally { setBusy(false); }
  };
  const voice = useRecorder(async (blob) => {
    setBusy(true);
    const fd = new FormData(); fd.append("file", new File([blob], "voice.webm", { type: blob.type.split(";")[0] })); fd.append("client_id", newId());
    try { const r = await api.post(`/channels/${id}/voice`, fd); if (r.data.transcription_status === "failed") toast.warning("Transcription failed — voice note saved, please type the instruction"); msgs.reload(); }
    catch (e) { toast.error(errMsg(e)); } finally { setBusy(false); }
  });
  const flag = (f) => api.post(`/channels/${id}/flags`, f).then(() => toast.success("Updated"));
  const all = [...(msgs.data || []), ...pending.filter((p) => !(msgs.data || []).some((m) => m.client_id === p.client_id)).map((p) => ({ ...p, id: p.client_id, author_id: me.user_id, pending: true }))];
  const canSend = sEntries.length > 0 || !!text.trim();
  return (
    <div className="wa-thread max-w-[760px] mx-auto h-[100dvh] flex flex-col wa-wallpaper" data-testid="chat-thread">
      <Header info={info.data} flag={flag} />
      {isGroup && <StructuredBar open={st.open} onOpen={() => setSt(st.open ? emptyStructured() : { ...emptyStructured(), open: true })} />}
      {st.open && <StructuredPanel s={st} set={setSt} horses={horses} />}
      <div className="flex-1 py-2 overflow-y-auto" data-testid="thread-messages">
        {msgs.loading && !msgs.data ? <Spinner /> : all.map((m, i) => {
          const prev = all[i - 1], next = all[i + 1];
          const newDay = !prev || dayKey(prev.created_at) !== dayKey(m.created_at);
          const first = newDay || prev.author_id !== m.author_id;
          const last = !next || next.author_id !== m.author_id || dayKey(next.created_at) !== dayKey(m.created_at);
          return (
            <div key={m.id}>
              {newDay && <div className="flex justify-center my-2"><span className="px-3 py-1 rounded-lg bg-white/90 text-[12.5px] text-[#54656f] wa-bubble" data-testid="thread-day">{dayLabel(m.created_at)}</span></div>}
              <Bubble m={m} mine={m.author_id === me.user_id} first={first} last={last} group={isGroup} reload={msgs.reload} onReply={setReply} staff={staff} me={me} />
            </div>
          );
        })}
        <div ref={endRef} className="h-1" />
      </div>
      <div className="bg-[#f6f6f6] px-2 pt-2 pb-[max(env(safe-area-inset-bottom),8px)]">
        {reply && <div className="mx-1 mb-1.5 rounded-[10px] bg-white border-l-4 px-2.5 py-1.5 flex justify-between text-[13px]" style={{ borderColor: colourFor(reply.author_name) }} data-testid="composer-reply">
          <span className="min-w-0"><span className="font-semibold block" style={{ color: colourFor(reply.author_name) }}>~ {reply.author_name}</span><span className="text-[#54656f] line-clamp-1">{(reply.text || "").slice(0, 80)}</span></span>
          <button onClick={() => setReply(null)} aria-label="Cancel reply">✕</button></div>}
        <div className="flex items-end gap-2">
          <input ref={fileRef} type="file" hidden onChange={(e) => upload(e.target.files[0])} accept="image/*,video/*,application/pdf,.csv,.xlsx,.docx,.txt" data-testid="composer-file-input" />
          <input ref={camRef} type="file" hidden accept="image/*" capture="environment" onChange={(e) => upload(e.target.files[0])} data-testid="composer-camera-input" />
          <button aria-label="Attach file" onClick={() => fileRef.current.click()} className="h-9 w-9 shrink-0 flex items-center justify-center text-[#111b21]" data-testid="composer-attach-btn"><Plus className="h-7 w-7" strokeWidth={1.5} /></button>
          {sEntries.length > 0 ? (
            <div className="flex-1 min-h-[36px] rounded-full bg-white border border-black/[0.12] px-3.5 flex items-center text-[15px] text-[#54656f]" data-testid="composer-structured-summary">
              <Paperclip className="h-4 w-4 mr-2 shrink-0" />{sEntries.length} horse{sEntries.length > 1 ? "s" : ""} ready to send</div>
          ) : (
            <textarea rows={1} value={text} onChange={(e) => setText(e.target.value)} aria-label="Message" data-testid="composer-input"
              onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); } }}
              className="flex-1 resize-none rounded-[18px] bg-white border border-black/[0.12] px-3.5 py-[6px] min-h-[36px] text-[17px] leading-[22px] focus:outline-none max-h-32" />
          )}
          {!canSend && <button aria-label="Take photo" onClick={() => camRef.current.click()} className="h-9 w-9 shrink-0 flex items-center justify-center text-[#111b21]" data-testid="composer-camera-btn"><Camera className="h-[26px] w-[26px]" strokeWidth={1.5} /></button>}
          {canSend ? (
            <button aria-label="Send" onClick={send} disabled={busy} className="h-9 w-9 rounded-full bg-[#5fb760] text-white flex items-center justify-center shrink-0" data-testid="composer-send-btn"><SendHorizontal className="h-[18px] w-[18px]" /></button>
          ) : (
            <button aria-label={voice.recording ? "Stop recording" : "Record voice"} onClick={voice.recording ? voice.stop : voice.start} disabled={busy}
              className={`h-9 w-9 rounded-full flex items-center justify-center shrink-0 text-white ${voice.recording ? "bg-[#dc2626] animate-pulse" : "bg-[#5fb760]"}`} data-testid="composer-voice-btn">
              {voice.recording ? <Square className="h-4 w-4" /> : <Mic className="h-[19px] w-[19px]" />}
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
