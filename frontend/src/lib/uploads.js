import { useEffect, useState } from "react";
import { toast } from "sonner";
import { api, errMsg, newId } from "@/lib/api";
import { rememberMedia, shrinkImage, peekMedia, showLocal } from "@/lib/media";
import { sent } from "@/lib/sounds";

// Photos, videos, files and voice notes appear in the chat the instant you send them and fill a ring while they go up.
// Uploads live outside the screen, so leaving the chat doesn't stop them.
let jobs = [];
const subs = new Set();
const emit = () => subs.forEach((f) => f(jobs));
const patch = (cid, p) => { jobs = jobs.map((j) => (j.client_id === cid ? { ...j, ...p } : j)); emit(); };
export const dropUpload = (cid) => { jobs = jobs.filter((j) => j.client_id !== cid); emit(); };

export function useUploads(channelId) {
  const [list, setList] = useState(jobs);
  useEffect(() => { subs.add(setList); setList(jobs); return () => { subs.delete(setList); }; }, []);
  return list.filter((j) => j.channel_id === channelId);
}

async function run(job) {
  patch(job.client_id, { failed: false, p: 0.03 });
  try {
    const files = await Promise.all(job.files.map((f) => shrinkImage(f)));
    const total = files.reduce((a, f) => a + f.size, 0) || 1, done = files.map(() => 0);
    const prog = (i) => (e) => { done[i] = e.loaded; patch(job.client_id, { p: Math.min(0.96, 0.03 + (done.reduce((a, b) => a + b, 0) / total) * 0.93) }); };
    let r;
    if (job.kind === "voice") {
      const fd = new FormData(); fd.append("file", files[0]); fd.append("client_id", job.client_id);
      r = await api.post(`/channels/${job.channel_id}/voice`, fd, { timeout: 0, onUploadProgress: prog(0) });
      const aid = (r.data.attachment_ids || [])[0];
      if (aid) rememberMedia(aid, files[0], peekMedia(job.items[0].id));
    } else {
      const atts = await Promise.all(files.map((f, i) => {
        const fd = new FormData(); fd.append("file", f); fd.append("channel_id", job.channel_id);
        return api.post("/attachments", fd, { timeout: 0, onUploadProgress: prog(i) }).then((x) => x.data);
      }));
      atts.forEach((a, i) => rememberMedia(a.id, files[i], peekMedia(job.items[i].id)));
      r = await api.post(`/channels/${job.channel_id}/messages`, { text: job.text, client_id: job.client_id, attachment_ids: atts.map((a) => a.id),
        kind: job.kind, analyse: !atts.every((a) => a.duplicate), reply_to: job.reply_to });
    }
    patch(job.client_id, { p: 1, server_id: r.data.id });
    sent();
    window.dispatchEvent(new CustomEvent("ya:upload-done", { detail: job.channel_id }));
  } catch (e) {
    if ([413, 415, 403, 404].includes(e.response?.status)) { toast.error(errMsg(e)); dropUpload(job.client_id); return; }
    patch(job.client_id, { failed: true });  // weak signal: the ring turns into a retry button and nothing is lost
  }
}

export function startUpload({ channel_id, kind, files, text = "", reply_to }) {
  const client_id = newId();
  const items = files.map((f, i) => {
    const id = `local-${client_id}-${i}`;
    showLocal(id, f);
    return { id, mime: f.type || "application/octet-stream", filename: f.name || (kind === "voice" ? "voice.webm" : "file"), size: f.size };
  });
  const job = { client_id, channel_id, kind, files, text, reply_to, items, created_at: new Date().toISOString(), p: 0.03, failed: false };
  jobs = [...jobs, job]; emit();
  run(job);
}

export const retryUpload = (cid) => { const j = jobs.find((x) => x.client_id === cid); if (j && j.failed) run(j); };
