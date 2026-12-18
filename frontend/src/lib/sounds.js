// Short WhatsApp-like sounds made in the browser (no audio files): a two-note chime for other chats, a soft pop for the open chat.
let ctx;
const ac = () => {
  if (!ctx) { const C = window.AudioContext || window.webkitAudioContext; if (C) ctx = new C(); }
  return ctx;
};
// iPhone only allows sound after the person has touched the screen once.
export function unlockSound() {
  const once = () => { const c = ac(); if (c?.state === "suspended") c.resume(); const b = c?.createBuffer(1, 1, 22050); if (b) { const s = c.createBufferSource(); s.buffer = b; s.connect(c.destination); s.start(0); } };
  ["touchstart", "pointerdown", "keydown"].forEach((e) => window.addEventListener(e, once, { once: true, passive: true }));
}

function tone(c, freq, start, dur, vol) {
  const o = c.createOscillator(), g = c.createGain();
  o.type = "sine"; o.frequency.setValueAtTime(freq, c.currentTime + start);
  g.gain.setValueAtTime(0.0001, c.currentTime + start);
  g.gain.exponentialRampToValueAtTime(vol, c.currentTime + start + 0.012);
  g.gain.exponentialRampToValueAtTime(0.0001, c.currentTime + start + dur);
  o.connect(g); g.connect(c.destination);
  o.start(c.currentTime + start); o.stop(c.currentTime + start + dur + 0.02);
}

export function chime() {
  const c = ac(); if (!c || c.state !== "running") return;
  tone(c, 1318.5, 0, 0.16, 0.22); tone(c, 1760, 0.1, 0.28, 0.18);
}

// a water-drop "plop": a very fast upward pitch flick with a short soft tail, the sound family WhatsApp uses in a chat
function drop(c, at, f0, f1, sweep, vol) {
  const o = c.createOscillator(), g = c.createGain(), lp = c.createBiquadFilter(), t = c.currentTime + at;
  o.type = "sine"; o.frequency.setValueAtTime(f0, t); o.frequency.exponentialRampToValueAtTime(f1, t + sweep);
  lp.type = "lowpass"; lp.frequency.value = 2600;
  g.gain.setValueAtTime(0.0001, t); g.gain.exponentialRampToValueAtTime(vol, t + 0.006); g.gain.exponentialRampToValueAtTime(0.0001, t + sweep + 0.07);
  o.connect(lp); lp.connect(g); g.connect(c.destination); o.start(t); o.stop(t + sweep + 0.09);
}

// a message arriving in the chat you're looking at
export function pop() {
  const c = ac(); if (!c || c.state !== "running") return;
  drop(c, 0, 420, 980, 0.05, 0.22);
}

// your own message going out: a short, crisp pop (quick downward pitch snap plus a tiny click of air)
export function sent() {
  const c = ac(); if (!c || c.state !== "running") return;
  const t = c.currentTime, o = c.createOscillator(), g = c.createGain();
  o.type = "sine"; o.frequency.setValueAtTime(1100, t); o.frequency.exponentialRampToValueAtTime(320, t + 0.03);
  g.gain.setValueAtTime(0.0001, t); g.gain.exponentialRampToValueAtTime(0.26, t + 0.003); g.gain.exponentialRampToValueAtTime(0.0001, t + 0.06);
  o.connect(g); g.connect(c.destination); o.start(t); o.stop(t + 0.07);
  const n = c.createBuffer(1, Math.floor(c.sampleRate * 0.012), c.sampleRate), d = n.getChannelData(0);
  for (let i = 0; i < d.length; i++) d[i] = (Math.random() * 2 - 1) * (1 - i / d.length);
  const s = c.createBufferSource(), bp = c.createBiquadFilter(), ng = c.createGain();
  s.buffer = n; bp.type = "bandpass"; bp.frequency.value = 1800; bp.Q.value = 1.2; ng.gain.value = 0.12;
  s.connect(bp); bp.connect(ng); ng.connect(c.destination); s.start(t);
}
