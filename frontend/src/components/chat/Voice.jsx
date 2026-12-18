import { useEffect, useRef, useState } from "react";
import { Play, Pause } from "lucide-react";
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

export function useHoldRecorder(onSend) {
  const [st, setSt] = useState(null);
  const r = useRef({});
  useEffect(() => () => { clearInterval(r.current.timer); r.current.stream?.getTracks().forEach((t) => t.stop()); }, []);
  const finish = (send) => {
    const x = r.current;
    clearInterval(x.timer);
    if (!x.mr) return;
    x.send = send && (Date.now() - x.t0) > 700;
    x.mr.stop();
    x.mr = null;
    setSt(null);
  };
  const start = async (e) => {
    e.preventDefault();
    r.current.x0 = e.clientX; r.current.y0 = e.clientY;
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const mr = new MediaRecorder(stream), chunks = [];
      mr.ondataavailable = (ev) => chunks.push(ev.data);
      mr.onstop = () => { stream.getTracks().forEach((t) => t.stop()); if (r.current.send) onSend(new Blob(chunks, { type: mr.mimeType || "audio/webm" })); };
      mr.start();
      Object.assign(r.current, { mr, stream, t0: Date.now(), locked: false, timer: setInterval(() => setSt((s) => s && { ...s, secs: (Date.now() - r.current.t0) / 1000 }), 250) });
      setSt({ secs: 0, locked: false, dx: 0 });
      if (r.current.released) finish(false);
    } catch { alert("Microphone permission denied — you can type instead."); }
  };
  const bind = {
    onPointerDown: (e) => { r.current.released = false; e.currentTarget.setPointerCapture?.(e.pointerId); start(e); },
    onPointerMove: (e) => {
      const x = r.current;
      if (!x.mr || x.locked) return;
      const dx = Math.min(0, e.clientX - x.x0), dy = e.clientY - x.y0;
      if (dx < -110) return finish(false);
      if (dy < -70) { x.locked = true; setSt((s) => s && { ...s, locked: true, dx: 0 }); return; }
      setSt((s) => s && { ...s, dx });
    },
    onPointerUp: () => { r.current.released = true; if (!r.current.locked) finish(true); },
    onPointerCancel: () => { r.current.released = true; if (!r.current.locked) finish(false); },
  };
  return { st, bind, send: () => finish(true), cancel: () => finish(false), fmt };
}
