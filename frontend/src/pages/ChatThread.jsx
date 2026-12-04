import { useEffect, useRef, useState } from "react";
import { useParams, useSearchParams } from "react-router-dom";
import { Paperclip, Camera, Mic, Send, Square, CheckCheck, Check, Reply, FileText, Clock, ThumbsUp, Pin, Archive, Star } from "lucide-react";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { toast } from "sonner";
import { api, errMsg, useFetch, outbox, newId, openAttachment, fmtDT } from "@/lib/api";
import { PageHeader, Spinner, Btn } from "@/components/Shell";
import ProposalCard from "@/components/ProposalCard";
import { useRecorder } from "@/components/AskPanel";
import { useMe, can } from "@/App";

function Attachment({ a }) {
  const [url, setUrl] = useState(null);
  useEffect(() => { if (a.mime.startsWith("image/") || a.mime.startsWith("audio/") || a.mime.startsWith("video/")) openAttachment(a.id).then(setUrl).catch(() => {}); }, [a.id, a.mime]);
  if (a.mime.startsWith("image/")) return url ? <img src={url} alt={a.filename} className="rounded-xl max-h-72 mt-1" data-testid="msg-image" /> : <div className="h-24 w-40 bg-[#f1f3f4] rounded-xl mt-1" />;
  if (a.mime.startsWith("audio/")) return url ? <audio controls src={url} className="mt-1 max-w-full" data-testid="msg-audio" /> : null;
  if (a.mime.startsWith("video/")) return url ? <video controls src={url} className="mt-1 rounded-xl max-h-72" /> : null;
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
    <p className="text-sm mt-1 italic text-[#374151]" data-testid="msg-transcript">“{m.transcript}” {m.transcript_edited && <span className="text-[10px]">(edited)</span>}
      {mine && <button className="ml-1 text-xs text-[#146c36] underline not-italic" onClick={() => setEdit(true)}>Edit transcript</button>}</p>
  );
}

function Bubble({ m, mine, reload, onReply, staff, me }) {
  return (
    <div className={`flex ${mine ? "justify-end" : "justify-start"} px-3 ya-fade`} data-testid={`message-${m.id}`}>
      <div className={`max-w-[85%] rounded-2xl px-3 py-2 ${mine ? "bg-[#dcf5e3]" : "bg-white border border-[#eceef0]"} ${m.pending ? "opacity-70" : ""}`}>
        {!mine && <div className="text-xs font-bold text-[#146c36]">{m.author_name}</div>}
        {m.reply_preview && <div className="text-xs border-l-2 border-[#1f8a44] pl-2 mb-1 text-[#6b7280]">{m.reply_preview.author}: {m.reply_preview.text}</div>}
        {m.text && <p className="text-[15px] whitespace-pre-wrap break-words">{m.text}</p>}
        {(m.attachments || []).map((a) => <Attachment key={a.id} a={a} />)}
        {m.kind === "voice" && <Transcript m={m} mine={mine} reload={reload} />}
        {Object.entries(m.reactions || {}).filter(([, u]) => u.length).map(([e, u]) => <span key={e} className="text-xs mr-1">{e} {u.length}</span>)}
        {me.features?.tasks && m.acks?.length > 0 && <p className="text-[11px] text-[#146c36]">Acknowledged by {m.acks.map((a) => a.name.split(" ")[0]).join(", ")}</p>}
        <div className="flex items-center justify-end gap-2 mt-0.5 text-[11px] text-[#6b7280]">
          {!m.pending && <>
            <button onClick={() => onReply(m)} aria-label="Reply" data-testid={`msg-reply-${m.id}`}><Reply className="h-3.5 w-3.5" /></button>
            <button onClick={() => api.post(`/messages/${m.id}/react`, { emoji: "👍" }).then(reload)} aria-label="Thumbs up" data-testid={`msg-react-${m.id}`}><ThumbsUp className="h-3.5 w-3.5" /></button>
            {!mine && me.features?.tasks && <button onClick={() => api.post(`/messages/${m.id}/ack`).then(reload)} className="underline" data-testid={`msg-ack-${m.id}`}>Ack</button>}
          </>}
          <span>{fmtDT(m.created_at).split(", ").pop()}</span>
          {mine && (m.pending ? <span className="flex items-center gap-0.5" data-testid="msg-pending"><Clock className="h-3 w-3" />not yet sent</span>
            : m.read_by >= m.member_count && m.member_count > 0 ? <CheckCheck className="h-4 w-4 text-[#1f8a44]" aria-label="Read by all" /> : m.read_by > 0 ? <CheckCheck className="h-4 w-4" aria-label={`Read by ${m.read_by}`} /> : <Check className="h-4 w-4" aria-label="Sent" />)}
        </div>
        {m.proposal && me.features?.tasks && <ProposalCard key={m.proposal.id + m.proposal.status + (m.proposal.items || []).map((i) => i.status).join()} proposal={{ ...m.proposal, canManage: can(me, "tasks.manage_all") }}
          staff={staff} onChange={reload} mine={mine} />}
      </div>
    </div>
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
  const fileRef = useRef(), camRef = useRef(), endRef = useRef();
  const [pending, setPending] = useState(outbox.all().filter((o) => o.channel_id === id));
  useEffect(() => { const t = setInterval(() => { msgs.reload(); setPending(outbox.all().filter((o) => o.channel_id === id)); }, 5000); return () => clearInterval(t); }, [id]); // eslint-disable-line
  useEffect(() => { endRef.current?.scrollIntoView({ block: "end" }); }, [msgs.data?.length, pending.length]);
  useEffect(() => { if (sp.get("camera")) setTimeout(() => camRef.current?.click(), 300); }, [sp]);
  const send = async () => {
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
  return (
    <div className="max-w-[760px] mx-auto min-h-screen flex flex-col bg-[#f7f8f7]" data-testid="chat-thread">
      <PageHeader title={info.data?.name || "…"} subtitle={info.data ? `${info.data.members.length} members${info.data.type === "group" ? "" : ""}` : ""}
        right={<DropdownMenu><DropdownMenuTrigger className="text-sm px-2" aria-label="Chat options" data-testid="thread-options">•••</DropdownMenuTrigger>
          <DropdownMenuContent align="end">
            <DropdownMenuItem onClick={() => flag({ pinned: true })}><Pin className="h-4 w-4 mr-2" />Pin</DropdownMenuItem>
            <DropdownMenuItem onClick={() => flag({ favorite: true })}><Star className="h-4 w-4 mr-2" />Favourite</DropdownMenuItem>
            <DropdownMenuItem onClick={() => flag({ archived: true })} data-testid="thread-archive"><Archive className="h-4 w-4 mr-2" />Archive</DropdownMenuItem>
          </DropdownMenuContent></DropdownMenu>} />
      <div className="flex-1 py-3 space-y-2 overflow-y-auto">
        {msgs.loading && !msgs.data ? <Spinner /> : all.map((m) => <Bubble key={m.id} m={m} mine={m.author_id === me.user_id} reload={msgs.reload} onReply={setReply} staff={staff} me={me} />)}
        <div ref={endRef} />
      </div>
      <div className="sticky bottom-0 bg-white border-t border-[#eceef0] p-2 pb-[max(env(safe-area-inset-bottom),8px)]">
        {reply && <div className="text-xs px-3 py-1 flex justify-between text-[#6b7280]">Replying to {reply.author_name}: {(reply.text || "").slice(0, 60)}<button onClick={() => setReply(null)}>✕</button></div>}
        <div className="flex items-end gap-1.5">
          <input ref={fileRef} type="file" hidden onChange={(e) => upload(e.target.files[0])} accept="image/*,video/*,application/pdf,.csv,.xlsx,.docx,.txt" data-testid="composer-file-input" />
          <input ref={camRef} type="file" hidden accept="image/*" capture="environment" onChange={(e) => upload(e.target.files[0])} data-testid="composer-camera-input" />
          <button aria-label="Attach file" onClick={() => fileRef.current.click()} className="h-10 w-10 flex items-center justify-center rounded-full hover:bg-[#f1f3f4]" data-testid="composer-attach-btn"><Paperclip className="h-5 w-5" /></button>
          <button aria-label="Take photo" onClick={() => camRef.current.click()} className="h-10 w-10 flex items-center justify-center rounded-full hover:bg-[#f1f3f4]" data-testid="composer-camera-btn"><Camera className="h-5 w-5" /></button>
          <textarea rows={1} value={text} onChange={(e) => setText(e.target.value)} placeholder="Message" aria-label="Message" data-testid="composer-input"
            onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); } }}
            className="flex-1 resize-none rounded-2xl bg-[#f1f3f4] px-4 py-2.5 text-[15px] focus:outline-none max-h-32" />
          {text.trim() ? (
            <button aria-label="Send" onClick={send} disabled={busy} className="h-10 w-10 rounded-full bg-[#1f8a44] text-white flex items-center justify-center" data-testid="composer-send-btn"><Send className="h-5 w-5" /></button>
          ) : (
            <button aria-label={voice.recording ? "Stop recording" : "Record voice"} onClick={voice.recording ? voice.stop : voice.start} disabled={busy}
              className={`h-10 w-10 rounded-full flex items-center justify-center ${voice.recording ? "bg-[#dc2626] text-white animate-pulse" : "bg-[#1f8a44] text-white"}`} data-testid="composer-voice-btn">
              {voice.recording ? <Square className="h-4 w-4" /> : <Mic className="h-5 w-5" />}
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
