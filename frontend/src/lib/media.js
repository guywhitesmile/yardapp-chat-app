import { openAttachment } from "@/lib/api";

// Photos, videos, voice notes and files never change once sent, so each is fetched once and kept on the phone.
const CACHE = "ya-media";
const mem = new Map();      // attachment id -> object URL ready to show
const inflight = new Map();
const key = (id) => `/media/${id}`;

export const peekMedia = (id) => mem.get(id) || null;

// your own upload: shown from the phone straight away and kept, so it never has to come back down
export function rememberMedia(id, blob, url) {
  url = mem.get(id) || url || URL.createObjectURL(blob);
  mem.set(id, url);
  window.caches?.open(CACHE).then((c) => c.put(key(id), new Response(blob, { headers: { "Content-Type": blob.type || "application/octet-stream" } }))).catch(() => {});
  return url;
}
export const showLocal = (id, blob) => { if (!mem.has(id)) mem.set(id, URL.createObjectURL(blob)); return mem.get(id); };

export function getMedia(id) {
  if (mem.has(id)) return Promise.resolve(mem.get(id));
  if (inflight.has(id)) return inflight.get(id);
  const p = (async () => {
    try {
      const c = await caches.open(CACHE);
      const hit = await c.match(key(id));
      if (hit) { const u = URL.createObjectURL(await hit.blob()); mem.set(id, u); return u; }
    } catch { /* no cache storage: fall through to the network */ }
    const res = await fetch(await openAttachment(id));
    if (!res.ok) throw new Error(`media ${res.status}`);
    return rememberMedia(id, await res.blob());
  })().finally(() => inflight.delete(id));
  inflight.set(id, p);
  return p;
}

export const clearMedia = () => { mem.clear(); window.caches?.delete(CACHE).catch(() => {}); };

// big phone photos are shrunk before sending (like WhatsApp) so they go up in a fraction of the time
export async function shrinkImage(file, max = 1600, q = 0.82) {
  if (!file.type.startsWith("image/") || file.type === "image/gif") return file;
  try {
    const bmp = await createImageBitmap(file, { imageOrientation: "from-image" });
    const s = Math.min(1, max / Math.max(bmp.width, bmp.height));
    if (s === 1 && file.size < 600_000) return file;
    const cv = document.createElement("canvas");
    cv.width = Math.round(bmp.width * s); cv.height = Math.round(bmp.height * s);
    cv.getContext("2d").drawImage(bmp, 0, 0, cv.width, cv.height);
    const blob = await new Promise((r) => cv.toBlob(r, "image/jpeg", q));
    if (!blob || blob.size >= file.size) return file;
    return new File([blob], (file.name || "photo").replace(/\.\w+$/, "") + ".jpg", { type: "image/jpeg" });
  } catch { return file; }
}
