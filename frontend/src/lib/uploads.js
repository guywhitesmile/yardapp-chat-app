import { useEffect, useState } from "react";
import { toast } from "sonner";
import { api, errMsg, newId, retryable, outbox } from "@/lib/api";
import { rememberMedia, shrinkImage, peekMedia, showLocal } from "@/lib/media";
import { sent } from "@/lib/sounds";

// Photos, videos, files and voice notes appear in the chat the instant you send them and fill a ring while they go up.
// Each one is also kept on the phone (IndexedDB) until the server has it, so closing the app or losing signal never loses it.
let jobs = [];
const subs = new Set();
const emit = () => subs.forEach((f) => f(jobs));
const patch = (cid, p) => { jobs = jobs.map((j) => (j.client_id === cid ? { ...j, ...p } : j)); emit(); };

const idb = () => new Promise((res, rej) => {
  const r = indexedDB.open("ya_uploads", 1);
  r.onupgradeneeded = () => r.result.createObjectStore("jobs", { keyPath: "client_id" });
  r.onsuccess = () => res(r.result); r.onerror = () => rej(r.error);
});
const store = async (mode, fn) => {
  const d = await idb();
  return new Promise((res, rej) => { const t = d.transaction("jobs", mode); const q = fn(t.objectStore("jobs")); t.oncomplete = () => res(q?.result); t.onerror = () => rej(t.error); });
};
const keep = (j) => store("readwrite", (s) => s.put({ client_id: j.client_id, channel_id: j.channel_id, user_id: j.user_id, kind: j.kind, files: j.files, text: j.text,
  reply_to: j.reply_to, items: j.items, created_at: j.created_at, atts: j.atts || [], analyse: j.analyse, refused: j.refused || null })).catch(() => {});
const forget = (cid) => store("readwrite", (s) => s.delete(cid)).catch(() => {});
const unsentBefore = (j) => !j.server_id && !j.refused;
// messages typed after a photo wait for it, so the chat keeps the order things were sent in
outbox.setBlocker((item) => jobs.some((j) => j.channel_id === item.channel_id && unsentBefore(j) && j.created_at < item.created_at));
const turnWaiting = (job) => jobs.some((j) => j.client_id !== job.client_id && j.channel_id === job.channel_id && unsentBefore(j) && j.created_at < job.created_at)
  || outbox.all().some((i) => !i.failed && i.channel_id === job.channel_id && i.created_at < job.created_at);
async function waitTurn(job, tick) {
  while (turnWaiting(job)) { tick(); outbox.flush(); await new Promise((r) => setTimeout(r, 400)); }
  tick();
}
export const dropUpload = (cid) => { jobs = jobs.filter((j) => j.client_id !== cid); stops[cid]?.abort(); clearTimeout(timers[cid]); forget(cid); emit(); outbox.flush(); window.dispatchEvent(new CustomEvent("ya:upload-done")); };
export const unsentUploads = () => jobs.filter((j) => !j.server_id);

export function useUploads(channelId) {
  const [list, setList] = useState(jobs);
  useEffect(() => { subs.add(setList); setList(jobs); return () => { subs.delete(setList); }; }, []);
  return list.filter((j) => j.channel_id === channelId);
}

const timers = {}, stops = {};
const STALL_MS = 60000;  // no progress for a minute on a weak signal: stop that try and start a fresh one
async function run(job) {
  if (job.running) return;
  clearTimeout(timers[job.client_id]);
  patch(job.client_id, { failed: false, running: true, p: Math.max(0.03, job.p || 0) });
  const ctl = new AbortController();
  stops[job.client_id] = ctl;
  let moved = Date.now();
  const dog = setInterval(() => { if (Date.now() - moved > STALL_MS) ctl.abort(); }, 5000);
  const gone = () => !jobs.some((j) => j.client_id === job.client_id);
  const alive = () => { moved = Date.now(); };
  try {
    const files = await Promise.all(job.files.map((f) => shrinkImage(f)));
    const total = files.reduce((a, f) => a + f.size, 0) || 1, done = files.map((_, i) => (job.atts?.[i] ? files[i].size : 0));
    const prog = (i) => (e) => { moved = Date.now(); done[i] = e.loaded; patch(job.client_id, { p: Math.min(0.96, 0.03 + (done.reduce((a, b) => a + b, 0) / total) * 0.93) }); };
    const opts = (i) => ({ timeout: 0, onUploadProgress: prog(i), signal: ctl.signal, headers: { "X-Queued-By": job.user_id || "" } });
    let r;
    if (job.kind === "voice") {
      await waitTurn(job, alive);
      if (gone()) return;
      moved = Date.now();
      const fd = new FormData(); fd.append("file", files[0]); fd.append("client_id", job.client_id); fd.append("client_created_at", job.created_at);
      r = await api.post(`/channels/${job.channel_id}/voice`, fd, opts(0));  // the server keeps one voice note per client_id
      const aid = (r.data.attachment_ids || [])[0];
      if (aid) rememberMedia(aid, files[0], peekMedia(job.items[0].id));
    } else {
      const atts = [...(job.atts || [])];
      await Promise.all(files.map(async (f, i) => {
        if (atts[i]) return;  // already on the server from an earlier try
        const fd = new FormData(); fd.append("file", f); fd.append("channel_id", job.channel_id);
        atts[i] = (await api.post("/attachments", fd, opts(i))).data;
        if (gone()) return;
        rememberMedia(atts[i].id, f, peekMedia(job.items[i].id));
        const cur = jobs.find((j) => j.client_id === job.client_id) || job;
        const analyse = cur.analyse ?? null;
        patch(job.client_id, { atts: [...atts], analyse: analyse === null ? !atts[i].duplicate : analyse || !atts[i].duplicate });
        keep(jobs.find((j) => j.client_id === job.client_id));
      }));
      const cur = jobs.find((j) => j.client_id === job.client_id) || job;
      await waitTurn(job, alive);
      if (gone()) return;  // removed by the person while it was going up: never posted
      r = await api.post(`/channels/${job.channel_id}/messages`, { text: job.text, client_id: job.client_id, attachment_ids: atts.map((a) => a.id),
        kind: job.kind, analyse: cur.analyse ?? true, reply_to: job.reply_to, client_created_at: job.created_at }, { timeout: 30000, headers: { "X-Queued-By": job.user_id || "" } });
    }
    patch(job.client_id, { p: 1, server_id: r.data.id, running: false });
    forget(job.client_id);
    outbox.flush();  // anything typed after it can go now
    sent();
    window.dispatchEvent(new CustomEvent("ya:upload-done", { detail: job.channel_id }));
  } catch (e) {
    if (gone()) return;
    // refused (too big, wrong type, no longer in the chat): stays in the chat as "Not sent" with Retry and Remove, kept on the phone
    if (!retryable(e)) { toast.error(`Not sent: ${errMsg(e)}`); patch(job.client_id, { failed: true, refused: errMsg(e), running: false }); keep(jobs.find((j) => j.client_id === job.client_id)); outbox.flush(); return; }
    // weak signal or server restarting: nothing is lost, it tries again by itself (and the ring doubles as a retry button)
    const cur = jobs.find((j) => j.client_id === job.client_id);
    if (!cur) return;
    const n = (cur.tries || 0) + 1;
    patch(job.client_id, { failed: true, running: false, tries: n });
    timers[job.client_id] = setTimeout(() => retryUpload(job.client_id), Math.min(30000, 2000 * 2 ** n));
  } finally {
    clearInterval(dog);
    if (stops[job.client_id] === ctl) delete stops[job.client_id];
  }
}

export function startUpload({ channel_id, kind, files, text = "", reply_to, user_id }) {
  const client_id = newId();
  const items = files.map((f, i) => {
    const id = `local-${client_id}-${i}`;
    showLocal(id, f);
    return { id, mime: f.type || "application/octet-stream", filename: f.name || (kind === "voice" ? "voice.webm" : "file"), size: f.size };
  });
  const job = { client_id, channel_id, user_id, kind, files, text, reply_to, items, created_at: new Date().toISOString(), p: 0.03, failed: false, atts: [] };
  jobs = [...jobs, job]; emit();
  keep(job).then(() => run(jobs.find((j) => j.client_id === client_id) || job));
}

export const retryUpload = (cid) => { const j = jobs.find((x) => x.client_id === cid); if (j && !j.server_id && !j.running) { patch(cid, { refused: null }); run({ ...j, refused: null }); } };
export const retryAllUploads = () => jobs.filter((j) => j.failed && !j.refused).forEach((j) => retryUpload(j.client_id));

// after the app was closed: everything still on the phone goes back into its chat and carries on sending
let resumed = false;
export async function resumeUploads(user_id) {
  if (resumed) return;
  resumed = true;
  const saved = await store("readonly", (s) => s.getAll()).catch(() => []);
  const fresh = (saved || []).filter((s) => !jobs.some((j) => j.client_id === s.client_id) && !!user_id && s.user_id === user_id);  // only the person who saved them on this phone
  fresh.forEach((s) => s.items.forEach((it, i) => showLocal(it.id, s.files[i])));
  jobs = [...jobs, ...fresh.map((s) => ({ ...s, p: 0.03, failed: !!s.refused }))]; emit();
  fresh.filter((s) => !s.refused).forEach((s) => run(jobs.find((j) => j.client_id === s.client_id)));
}
export const clearUploads = () => store("readwrite", (s) => s.clear()).catch(() => {});
