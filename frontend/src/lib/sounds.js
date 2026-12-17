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

export function pop() {
  const c = ac(); if (!c || c.state !== "running") return;
  tone(c, 880, 0, 0.09, 0.12);
}

// the quick rising "whoop" when your own message is sent
export function sent() {
  const c = ac(); if (!c || c.state !== "running") return;
  const o = c.createOscillator(), g = c.createGain(), t = c.currentTime;
  o.type = "sine"; o.frequency.setValueAtTime(520, t); o.frequency.exponentialRampToValueAtTime(1250, t + 0.11);
  g.gain.setValueAtTime(0.0001, t); g.gain.exponentialRampToValueAtTime(0.16, t + 0.015); g.gain.exponentialRampToValueAtTime(0.0001, t + 0.14);
  o.connect(g); g.connect(c.destination); o.start(t); o.stop(t + 0.16);
}
