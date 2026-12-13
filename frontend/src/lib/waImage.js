import { STYPES } from "@/components/StructuredInput";

const INK = { peptizole: "#3B3FB6", antepsin: "#0B7A55", oats_left: "#9A6200", temperatures: "#B42318" };
const TINT = { peptizole: "#EEF2FF", antepsin: "#ECFDF5", oats_left: "#FEF6E7", temperatures: "#FDECEC" };
const dmy = (d) => (d ? `${d.slice(8, 10)}/${d.slice(5, 7)}` : "");
const FONT = '"Plus Jakarta Sans", -apple-system, "Helvetica Neue", Arial, sans-serif';
const loadImg = (src) => new Promise((ok) => { const i = new Image(); i.onload = () => ok(i); i.onerror = () => ok(null); i.src = src; });

function wrap(ctx, text, max) {
  const words = String(text).split(/\s+/), lines = [];
  let cur = "";
  for (const w of words) {
    const t = cur ? `${cur} ${w}` : w;
    if (ctx.measureText(t).width <= max || !cur) cur = t; else { lines.push(cur); cur = w; }
  }
  if (cur) lines.push(cur);
  return lines;
}

// Draws the entries as a neat table picture (1080px wide, sharp on phones) for sharing to WhatsApp.
export async function tableImage(type, entries, { by, at } = {}) {
  const t = STYPES.find((x) => x.key === type);
  const dates = t.fields === "dates", temp = t.fields === "temperature";
  await document.fonts?.ready;
  const logo = await loadImg("/img/hdeb-logo.png");
  const W = 1080, P = 56, cols = dates ? [["Start", 170], ["Last", 170]] : temp ? [["Temp", 190]] : [];
  const nameW = W - P * 2 - 40 - cols.reduce((a, c) => a + c[1], 0);
  const c = document.createElement("canvas"), ctx = c.getContext("2d");
  ctx.font = `600 40px ${FONT}`;
  const rows = entries.map((e) => {
    const name = wrap(ctx, e.horse_name, nameW);
    ctx.font = `400 32px ${FONT}`;
    const note = e.note ? wrap(ctx, e.note, W - P * 2 - 40) : [];
    ctx.font = `600 40px ${FONT}`;
    return { e, name, note, h: 36 + name.length * 50 + note.length * 42 + 20 };
  });
  const headH = 210, colH = 76, footH = 110;
  c.width = W; c.height = headH + colH + rows.reduce((a, r) => a + r.h, 0) + footH;

  ctx.fillStyle = "#ffffff"; ctx.fillRect(0, 0, W, c.height);
  ctx.fillStyle = TINT[type]; ctx.fillRect(0, 0, W, headH);
  ctx.fillStyle = INK[type]; ctx.fillRect(0, 0, 14, headH);
  ctx.fillStyle = "#111b21"; ctx.font = `800 64px ${FONT}`; ctx.textBaseline = "alphabetic";
  ctx.fillText(t.label, P, 112);
  ctx.fillStyle = "#4b5563"; ctx.font = `500 32px ${FONT}`;
  ctx.fillText(`${entries.length} horse${entries.length > 1 ? "s" : ""}${dates ? " · treatment period" : temp ? " · °C" : ""}`, P, 164);
  if (logo) { const lh = 120, lw = (logo.width / logo.height) * lh; ctx.drawImage(logo, W - P - lw, (headH - lh) / 2, lw, lh); }

  let y = headH;
  ctx.fillStyle = "#f3f4f6"; ctx.fillRect(0, y, W, colH);
  ctx.fillStyle = "#6b7280"; ctx.font = `700 28px ${FONT}`;
  ctx.fillText("HORSE", P + 20, y + 49);
  let x = W - P - 20;
  const colX = cols.map(([, w]) => (x -= w, x)).reverse();
  cols.forEach(([label], i) => ctx.fillText(label.toUpperCase(), colX[i], y + 49));
  y += colH;

  rows.forEach((r, i) => {
    if (i % 2) { ctx.fillStyle = "#fafafa"; ctx.fillRect(0, y, W, r.h); }
    ctx.fillStyle = "#111b21"; ctx.font = `600 40px ${FONT}`;
    r.name.forEach((l, j) => ctx.fillText(l, P + 20, y + 72 + j * 50));
    const vals = dates ? [dmy(r.e.start_date), dmy(r.e.last_date)] : temp ? [`${Number(r.e.temperature).toFixed(1)}°`] : [];
    vals.forEach((v, k) => { ctx.fillStyle = dates && k === 1 ? "#b42318" : "#111b21"; ctx.font = `${dates && k === 1 ? 800 : 600} 40px ${FONT}`; ctx.fillText(v, colX[k], y + 72); });
    ctx.fillStyle = "#4b5563"; ctx.font = `400 32px ${FONT}`;
    r.note.forEach((l, j) => ctx.fillText(l, P + 20, y + 72 + r.name.length * 50 + j * 42 - 6));
    y += r.h;
    ctx.fillStyle = "#e5e7eb"; ctx.fillRect(P, y - 2, W - P * 2, 2);
  });

  const when = at ? new Date(at).toLocaleString("en-IE", { timeZone: "Europe/Dublin", weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "";
  ctx.fillStyle = "#6b7280"; ctx.font = `500 28px ${FONT}`;
  ctx.fillText([by, when].filter(Boolean).join(" · "), P + 20, y + 66);
  ctx.textAlign = "right"; ctx.fillText("HdeB Racing · YardApp", W - P - 20, y + 66);
  return new Promise((ok) => c.toBlob(ok, "image/png"));
}
