import { useRef, useState } from "react";
import { Link } from "react-router-dom";
import { toast } from "sonner";
import { AlertCircle, ChevronRight, Mic, Square, Send } from "lucide-react";
import { api, errMsg, useFetch, fmtDT } from "@/lib/api";
import { Btn } from "@/components/Shell";
import ProposalCard from "@/components/ProposalCard";
import { useMe, can } from "@/App";

export function useVoice(onText) {
  const rec = useRef(null);
  const [on, setOn] = useState(false);
  const start = async () => {
    try {
      const s = await navigator.mediaDevices.getUserMedia({ audio: true });
      const r = new MediaRecorder(s); const chunks = [];
      r.ondataavailable = (e) => chunks.push(e.data);
      r.onstop = async () => {
        s.getTracks().forEach((t) => t.stop());
        const fd = new FormData(); fd.append("file", new Blob(chunks, { type: r.mimeType }), "reply.webm");
        try { const { data } = await api.post("/transcribe", fd); onText(data.text || ""); } catch (e) { toast.error(errMsg(e)); }
      };
      r.start(); rec.current = r; setOn(true);
    } catch { toast.error("Microphone not available"); }
  };
  const stop = () => { rec.current?.stop(); setOn(false); };
  return { on, start, stop };
}

export function Reply({ x, reload }) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const voice = useVoice((t) => setText((v) => (v ? v + " " : "") + t));
  const it = x.proposal.items[0];
  const send = async () => {
    setBusy(true);
    try {
      const { data } = await api.post(`/attention/${x.proposal.id}/${it.idx}/reply`, { text });
      toast.success(data.status === "auto_captured" ? "Thanks — that's sorted and filed" : `Got it. Still need: ${data.still_needed.join(" ")}`);
      setText(""); reload();
    } catch (e) { toast.error(errMsg(e)); } finally { setBusy(false); }
  };
  return (
    <div className="flex items-end gap-2 mt-2">
      <textarea rows={Math.min(4, Math.max(1, Math.ceil(text.length / 32)))} value={text} onChange={(e) => setText(e.target.value)} placeholder="Just reply as you would in the chat…"
        className="flex-1 min-w-0 resize-none rounded-2xl border border-[#d1d5db] px-3 py-2 text-sm" data-testid={`attention-reply-input-${x.proposal.id}-${it.idx}`} />
      <button type="button" onClick={voice.on ? voice.stop : voice.start} aria-label={voice.on ? "Stop recording" : "Reply by voice"}
        className={`h-9 w-9 shrink-0 grid place-items-center rounded-full ${voice.on ? "bg-[#dc2626] text-white" : "bg-[#f3f4f6] text-[#0a3b1e]"}`}
        data-testid={`attention-voice-${x.proposal.id}-${it.idx}`}>{voice.on ? <Square className="h-4 w-4" /> : <Mic className="h-4 w-4" />}</button>
      <button type="button" disabled={!text.trim() || busy} onClick={send} aria-label="Send reply"
        className="h-9 w-9 shrink-0 grid place-items-center rounded-full bg-[#0a3b1e] text-white disabled:opacity-40" data-testid={`attention-send-${x.proposal.id}-${it.idx}`}>
        <Send className="h-4 w-4" /></button>
    </div>
  );
}

function Entry({ x, reload, staff }) {
  const me = useMe();
  const [open, setOpen] = useState(false);
  const [adv, setAdv] = useState(false);
  const p = x.plain;
  const tid = `${x.proposal.id}-${x.proposal.items[0].idx}`;
  return (
    <div className="rounded-xl border border-[#e5e7eb] bg-white" data-testid={`attention-item-${tid}`}>
      <button type="button" onClick={() => setOpen(!open)} className="w-full flex items-center gap-2 px-3 py-2.5 text-left" data-testid={`attention-toggle-${tid}`}>
        <span className="text-sm font-bold text-[#0a3b1e] shrink-0">{p.horses.join(", ")}</span>
        <span className="text-sm text-[#4b5563] truncate flex-1">{p.still_needed[0] || p.summary}</span>
        <ChevronRight className={`h-4 w-4 text-[#9ca3af] transition-transform ${open ? "rotate-90" : ""}`} />
      </button>
      {open && <div className="px-3 pb-3 text-sm space-y-1.5">
        <p className="text-xs text-[#6b7280]">{p.author || "Someone"} · {fmtDT(p.at)}</p>
        <p className="italic text-[#374151]">“{p.message}”</p>
        {p.summary && <p><span className="font-semibold">Understood:</span> {p.summary}</p>}
        {p.still_needed.length > 0 && <p><span className="font-semibold text-[#92400e]">Still need:</span> {p.still_needed.join(" ")}</p>}
        {p.conversation.map((c, i) => <p key={i} className="text-xs text-[#4b5563]"><b>{c.name}:</b> {c.text}</p>)}
        <Reply x={x} reload={reload} />
        {(can(me, "tasks.manage_all") || can(me, "treat.authorise")) && <button type="button" className="text-[11px] text-[#6b7280] underline mt-1"
          onClick={() => setAdv(!adv)} data-testid={`attention-advanced-${tid}`}>{adv ? "Hide details" : "Edit details (advanced)"}</button>}
        {adv && <ProposalCard proposal={{ ...x.proposal, canManage: true }} staff={staff} onChange={reload} mine={x.proposal.author_id === me.user_id} />}
      </div>}
    </div>
  );
}

function ActivityItem({ a, kind, reason, reload }) {
  const verify = async () => {
    try { await api.post(`/activities/${a.id}/verify`); toast.success("Verified — now an official record"); reload(); } catch (e) { toast.error(errMsg(e)); }
  };
  return (
    <div className="rounded-xl border border-[#e5e7eb] bg-white px-3 py-2.5" data-testid={`attention-activity-${a.id}`}>
      <p className="text-sm"><Link to={`/horses/${a.horse_id}`} className="font-bold text-[#0a3b1e]">{a.horse_names?.join(", ")}</Link> {a.text}</p>
      <p className="text-xs text-[#6b7280] mt-0.5">{reason}{a.reported_by ? ` · ${a.reported_by}` : ""}</p>
      {kind === "verify_activity" && <Btn className="mt-2" onClick={verify} data-testid={`attention-verify-${a.id}`}>Verify</Btn>}
    </div>
  );
}

export function NeedsAttention() {
  const { data, reload } = useFetch("/attention");
  const { data: staff } = useFetch("/staff");
  if (!data?.length) return null;
  return (
    <section className="mx-4 mt-4 rounded-2xl border-2 border-[#d97706] bg-[#fffbeb] p-3" data-testid="needs-attention">
      <h2 className="flex items-center gap-2 text-base font-bold text-[#92400e]"><AlertCircle className="h-5 w-5" />Needs attention ({data.length})</h2>
      <p className="text-xs text-[#92400e] mb-2">Just reply as you would in the chat — the app fills in the rest.</p>
      <div className="flex flex-col gap-2">
        {data.map((x, i) => x.activity ? <ActivityItem key={x.activity.id + x.kind} a={x.activity} kind={x.kind} reason={x.reason} reload={reload} />
          : <Entry key={x.proposal.id + i} x={x} reload={reload} staff={staff} />)}
      </div>
    </section>
  );
}
