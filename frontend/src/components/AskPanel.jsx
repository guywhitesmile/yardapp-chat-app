import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { Sparkles, Mic, Square, AlertTriangle, Link2, WifiOff } from "lucide-react";
import { api, errMsg, outbox, fmtDT, replayDate } from "@/lib/api";
import { Btn, Spinner } from "@/components/Shell";

export function useRecorder(onDone) {
  const [rec, setRec] = useState(null);
  const start = async () => {
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const mr = new MediaRecorder(stream);
      const chunks = [];
      mr.ondataavailable = (e) => chunks.push(e.data);
      mr.onstop = () => { stream.getTracks().forEach((t) => t.stop()); onDone(new Blob(chunks, { type: mr.mimeType || "audio/webm" })); };
      mr.start();
      setRec(mr);
    } catch { alert("Microphone permission denied — you can type instead."); }
  };
  const stop = () => { rec?.stop(); setRec(null); };
  return { recording: !!rec, start, stop };
}

export default function AskPanel({ q, setQ }) {
  const [results, setResults] = useState(null);
  const [answer, setAnswer] = useState(null);
  const [asking, setAsking] = useState(false);
  const [ctx, setCtx] = useState([]);
  const [err, setErr] = useState(null);
  const timer = useRef();
  useEffect(() => {
    clearTimeout(timer.current);
    if (q.trim().length < 2) return;
    timer.current = setTimeout(() => api.get(`/search?q=${encodeURIComponent(q)}`).then((r) => setResults(r.data)).catch(() => {}), 300);
  }, [q]);
  const ask = async (question = q) => {
    setAsking(true); setErr(null);
    try {
      const r = await api.post("/ask", { question, context: ctx, as_of: replayDate() || undefined });
      setAnswer(r.data);
      setCtx([...ctx, { q: question, intent: r.data.intent, horse: r.data.horse }].slice(-4));
    } catch (e) { setErr(errMsg(e)); } finally { setAsking(false); }
  };
  const voice = useRecorder(async (blob) => {
    const fd = new FormData(); fd.append("file", blob, "question.webm");
    try { const r = await api.post("/transcribe", fd); setQ(r.data.text); ask(r.data.text); } catch (e) { setErr(errMsg(e)); }
  });
  const pending = outbox.all().length;
  return (
    <div className="px-4 mt-4 space-y-4 ya-fade" data-testid="ask-panel">
      <div className="flex gap-2">
        <Btn onClick={() => ask()} disabled={asking || !q.trim()} data-testid="ask-submit-btn"><Sparkles className="h-4 w-4" />Ask YardApp</Btn>
        <Btn variant="ghost" onClick={voice.recording ? voice.stop : voice.start} data-testid="ask-voice-btn" aria-label="Ask by voice">
          {voice.recording ? <><Square className="h-4 w-4" />Stop</> : <><Mic className="h-4 w-4" />Speak</>}
        </Btn>
      </div>
      {(!navigator.onLine || pending > 0) && (
        <div className="text-xs rounded-xl bg-[#fffbeb] text-[#92400e] px-3 py-2 flex items-center gap-2" data-testid="ask-offline-warning">
          <WifiOff className="h-4 w-4" />{!navigator.onLine ? "You are offline — answers may be stale." : ""} {pending ? `${pending} message(s) not yet synced to the server.` : ""}
        </div>
      )}
      {asking && <Spinner label="Checking records" />}
      {err && <p className="text-sm text-[#991b1b]" role="alert">{err}</p>}
      {answer && !asking && (
        <div className="rounded-2xl border border-[#cfe9d8] bg-[#f6fbf8] p-4 space-y-2" data-testid="ask-answer">
          {answer.lines.map((l, i) => <p key={i} className="text-[15px] leading-relaxed" data-testid={`ask-answer-line-${i}`}>{l}</p>)}
          {answer.choices && (
            <div className="flex flex-wrap gap-2" data-testid="ask-horse-choices">
              {answer.choices.map((c) => <Btn key={c.id} variant="outline" onClick={() => ask(`Regarding ${c.name}: ${q}`)} data-testid={`ask-choice-${c.id}`}>{c.name}</Btn>)}
            </div>
          )}
          {answer.uncertainty?.map((u, i) => <p key={i} className="text-xs text-[#92400e] flex gap-1"><AlertTriangle className="h-3.5 w-3.5 shrink-0" />{u}</p>)}
          {answer.records?.length > 0 && (
            <div className="pt-1 space-y-1">
              {answer.records.map((r, i) => <Link key={i} to={r.link} className="text-sm text-[#146c36] font-medium flex items-center gap-1 hover:underline" data-testid={`ask-record-link-${i}`}><Link2 className="h-3.5 w-3.5" />{r.label}</Link>)}
            </div>
          )}
          <p className="text-[11px] text-[#6b7280]" data-testid="ask-as-of">{answer.historical ? `Historical view · ${answer.date_basis}` : `As of ${fmtDT(answer.as_of)}`} · {answer.parser === "ai" ? "question understood by AI, facts from database" : answer.parser}. {answer.disclaimer}</p>
        </div>
      )}
      {results && (
        <div className="space-y-3" data-testid="search-results">
          {results.horses.length > 0 && <div><h3 className="text-xs font-bold uppercase text-[#6b7280] mb-1">Horses</h3>
            {results.horses.map((h) => <Link key={h.id} to={`/horses/${h.id}`} className="block py-1.5 text-[15px] font-medium hover:text-[#1f8a44]">{h.name} <span className="text-xs text-[#6b7280]">Barn {h.barn_id}</span></Link>)}</div>}
          {results.messages.length > 0 && <div><h3 className="text-xs font-bold uppercase text-[#6b7280] mb-1">Messages</h3>
            {results.messages.map((m) => <Link key={m.id} to={`/chat/${m.channel_id}`} className="block py-2 border-b border-[#f1f1f1]">
              <div className="text-xs text-[#6b7280]">{m.channel_name} · {m.author_name} · {fmtDT(m.created_at)}</div>
              <div className="text-[15px] line-clamp-2">{m.text || m.transcript}</div></Link>)}</div>}
          {results.documents.length > 0 && <div><h3 className="text-xs font-bold uppercase text-[#6b7280] mb-1">Documents</h3>
            {results.documents.map((d) => <div key={d.id} className="py-1 text-sm">{d.filename}</div>)}</div>}
          {!results.horses.length && !results.messages.length && !results.documents.length && <p className="text-sm text-[#6b7280]">No matching messages, horses or documents. Try “Ask YardApp”.</p>}
        </div>
      )}
    </div>
  );
}
