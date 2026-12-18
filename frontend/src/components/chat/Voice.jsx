import { useEffect, useRef, useState } from "react";
import { Play, Pause, Trash2, SendHorizontal, Mic } from "lucide-react";
import { useAttUrl } from "@/components/chat/Media";

const BARS = 36;
const fmt = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;

async function peaks(url) {
  const buf = await (await fetch(url)).arrayBuffer();
  const Ctx = window.AudioContext || window.webkitAudioContext;
  const ctx = new Ctx();
  const audio = await new Promise((res, rej) => ctx.decodeAudioData(buf, res, rej)?.catch?.(() => {}));
  const ch = audio.getChannelData(0), step = Math.floor(ch.length / BARS), out = [];
  for (let i = 0; i < BARS; i++) { let m = 0; for (let j = i * step; j < (i + 1) * step; j += 64) m = Math.max(m, Math.abs(ch[j] || 0)); out.push(m); }
  ctx.close?.();
  const top = Math.max(...out, 0.01);
  return { bars: out.map((v) => Math.max(0.12, v / top)), duration: audio.duration };
}

export function VoicePlayer({ a, mine }) {
  const url = useAttUrl(a.id);
  const ref = useRef();
  const [wave, setWave] = useState(null);
  const [t, setT] = useState(0);
  const [dur, setDur] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [rate, setRate] = useState(1);
  useEffect(() => { if (url) peaks(url).then((w) => { setWave(w.bars); setDur(w.duration); }).catch(() => setWave(Array(BARS).fill(0.35))); }, [url]);
  const toggle = () => { const el = ref.current; if (!el) return; if (el.paused) { el.playbackRate = rate; el.play(); } else el.pause(); };
  const seek = (e) => { const r = e.currentTarget.getBoundingClientRect(); const el = ref.current; if (el && dur) el.currentTime = ((e.clientX - r.left) / r.width) * dur; };
  const cycle = () => { const n = rate === 1 ? 1.5 : rate === 1.5 ? 2 : 1; setRate(n); if (ref.current) ref.current.playbackRate = n; };
  const done = dur ? t / dur : 0;
  return (
    <div className="flex items-center gap-2 py-1 w-[230px] max-w-full" data-testid="msg-audio">
      {url && <audio ref={ref} src={url} preload="metadata" onTimeUpdate={(e) => setT(e.target.currentTime)} onLoadedMetadata={(e) => isFinite(e.target.duration) && setDur(e.target.duration)}
        onPlay={() => setPlaying(true)} onPause={() => setPlaying(false)} onEnded={() => { setPlaying(false); setT(0); }} />}
      <button onClick={toggle} disabled={!url} className="h-9 w-9 shrink-0 flex items-center justify-center text-[#54656f]" aria-label={playing ? "Pause" : "Play"} data-testid="voice-play">
        {playing ? <Pause className="h-7 w-7 fill-current" /> : <Play className="h-7 w-7 fill-current" />}
      </button>
      <div className="flex-1 min-w-0">
        <div className="h-7 flex items-center gap-[2px] cursor-pointer" onClick={seek} data-testid="voice-wave">
          {(wave || Array(BARS).fill(0.3)).map((v, i) => <span key={i} className="flex-1 rounded-full" style={{ height: `${v * 100}%`, background: i / BARS < done ? (mine ? "#1f8a5a" : "#34b7f1") : "#b6c0c5" }} />)}
        </div>
        <div className="flex justify-between text-[11px] text-[#667781] mt-0.5"><span>{fmt(playing || t ? t : dur)}</span>
          {playing && <button onClick={cycle} className="px-1.5 rounded-full bg-black/10 text-[11px] font-semibold" data-testid="voice-speed">{rate}×</button>}</div>
      </div>
    </div>
  );
}

const LIVE = 48;
// swipe up on the mic to start; the recording then stays on with bin, pause and send, like WhatsApp
export function useVoiceRecorder(onSend, onHint) {
  const [st, setSt] = useState(null);
  const [lift, setLift] = useState(null);
  const r = useRef({});
  const stopAll = () => {
    const x = r.current;
    clearInterval(x.timer);
    x.stream?.getTracks().forEach((t) => t.stop());
    x.ctx?.close?.().catch(() => {});
  };
  useEffect(() => () => { r.current.send = false; r.current.mr?.state !== "inactive" && r.current.mr?.stop(); stopAll(); }, []); // eslint-disable-line
  const elapsed = () => { const x = r.current; return (x.acc || 0) + (x.paused ? 0 : Date.now() - x.since); };
  const finish = (send) => {
    const x = r.current;
    if (!x.mr) return;
    x.send = send && elapsed() > 500;
    if (x.mr.state !== "inactive") x.mr.stop();
    x.mr = null;
    clearInterval(x.timer);
    setSt(null);
  };
  const start = async () => {
    const Ctx = window.AudioContext || window.webkitAudioContext;
    const ctx = Ctx ? new Ctx() : null;  // made inside the swipe so the phone allows it
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const mr = new MediaRecorder(stream), chunks = [];
      mr.ondataavailable = (ev) => ev.data?.size && chunks.push(ev.data);
      mr.onstop = () => { stopAll(); if (r.current.send) onSend(new Blob(chunks, { type: mr.mimeType || "audio/webm" })); };
      let an = null, buf = null;
      if (ctx) { an = ctx.createAnalyser(); an.fftSize = 512; buf = new Uint8Array(an.fftSize); ctx.createMediaStreamSource(stream).connect(an); ctx.resume?.(); }
      mr.start(1000);
      Object.assign(r.current, { mr, stream, ctx, acc: 0, since: Date.now(), paused: false, send: false });
      r.current.timer = setInterval(() => {
        const x = r.current;
        let lvl = 0;
        if (an && !x.paused) { an.getByteTimeDomainData(buf); let s = 0; for (let i = 0; i < buf.length; i++) { const v = (buf[i] - 128) / 128; s += v * v; } lvl = Math.min(1, Math.sqrt(s / buf.length) * 4.5); }
        setSt((p) => p && { ...p, secs: elapsed() / 1000, bars: x.paused ? p.bars : [...p.bars, Math.max(0.08, lvl)].slice(-LIVE) });
      }, 100);
      setSt({ secs: 0, paused: false, bars: [] });
    } catch { ctx?.close?.(); alert("Microphone permission denied — you can type instead."); }
  };
  const togglePause = () => {
    const x = r.current;
    if (!x.mr) return;
    if (x.paused) { x.mr.resume?.(); x.since = Date.now(); x.paused = false; } else { x.mr.pause?.(); x.acc = elapsed(); x.paused = true; }
    setSt((p) => p && { ...p, paused: x.paused });
  };
  const bind = {
    onPointerDown: (e) => { e.preventDefault(); e.currentTarget.setPointerCapture?.(e.pointerId); r.current.y0 = e.clientY; setLift(0); },
    onPointerMove: (e) => { if (r.current.y0 != null) setLift(Math.max(0, Math.min(80, r.current.y0 - e.clientY))); },
    onPointerUp: (e) => {
      const up = r.current.y0 != null && r.current.y0 - e.clientY;
      r.current.y0 = null; setLift(null);
      if (up > 45) start(); else onHint?.();
    },
    onPointerCancel: () => { r.current.y0 = null; setLift(null); },
  };
  return { st, lift, bind, send: () => finish(true), cancel: () => finish(false), togglePause };
}

export function VoiceRecorderBar({ rec }) {
  const { st } = rec;
  const bars = [...Array(Math.max(0, LIVE - st.bars.length)).fill(0), ...st.bars];
  return (
    <div className="w-full" data-testid="voice-recording">
      <div className="flex items-center gap-3 px-1 h-10">
        <span className={`text-[17px] tabular-nums w-12 shrink-0 ${st.paused ? "text-[#667781]" : "text-[#e5484d]"}`} data-testid="voice-timer">{fmt(st.secs)}</span>
        <div className="flex-1 h-8 flex items-center justify-end gap-[2px] overflow-hidden" data-testid="voice-live-wave">
          {bars.map((v, i) => <span key={i} className="flex-1 max-w-[4px] rounded-full transition-[height] duration-100" style={{ height: `${Math.max(v, 0.08) * 100}%`, background: v ? "#1f3a2e" : "#cfd6cc" }} />)}
        </div>
      </div>
      <div className="flex items-center justify-between px-1 pt-1">
        <button onClick={rec.cancel} aria-label="Delete recording" className="h-11 w-11 flex items-center justify-center text-[#54656f] active:scale-90 transition-transform" data-testid="voice-discard"><Trash2 className="h-6 w-6" /></button>
        <button onClick={rec.togglePause} aria-label={st.paused ? "Carry on recording" : "Pause recording"} className="h-11 w-11 flex items-center justify-center text-[#e5484d] active:scale-90 transition-transform" data-testid="voice-pause">
          {st.paused ? <Mic className="h-7 w-7" /> : <Pause className="h-7 w-7 fill-current" />}
        </button>
        <button onClick={rec.send} aria-label="Send voice note" className="h-11 w-11 rounded-full bg-[#1f3a2e] text-white flex items-center justify-center active:scale-90 transition-transform" data-testid="voice-send"><SendHorizontal className="h-5 w-5" /></button>
      </div>
    </div>
  );
}
