import { useEffect } from "react";
import { api, outbox, newId, clearAppData, sendNow } from "@/lib/api";
import { resumeUploads, retryAllUploads, unsentUploads, clearUploads } from "@/lib/uploads";
import { setSnapOwner } from "@/lib/snapshot";

const deviceId = () => {
  let d = localStorage.getItem("ya_device_id");
  if (!d) { d = newId(); localStorage.setItem("ya_device_id", d); }
  return d;
};
const unsent = () => [...outbox.all(), ...unsentUploads()];

// Keeps everything you've sent moving: retries on a timer, the moment signal returns and when the app comes back,
// and tells the server what this phone is still holding so stuck items are noticed.
export function useReliableSending(me) {
  useEffect(() => {
    if (!me?.user_id) return undefined;
    outbox.setOwner(me.user_id, me.name);
    resumeUploads(me.user_id);
    const kick = () => { outbox.wake(); retryAllUploads(); };
    let last = "";
    const report = (force, now) => {
      const u = unsent(), oldest = u.map((x) => x.created_at).filter(Boolean).sort()[0] || null;
      const body = { device_id: deviceId(), unsent: u.length, failed: outbox.all().filter((i) => i.failed).length, oldest_unsent_at: oldest };
      const sig = JSON.stringify(body);
      if (!force && sig === last) return;
      if (now) { sendNow("/reliability/report", body); last = sig; } else api.post("/reliability/report", body).then(() => { last = sig; }).catch(() => {});
    };
    const onShow = () => { if (document.visibilityState === "visible") kick(); else report(true, true); };
    // all sent: say so straight away, so a phone put away or swiped closed doesn't look stuck
    const changed = () => { clearTimeout(soon); if (!unsent().length) report(false, true); else soon = setTimeout(() => report(false), 600); };
    let soon;
    const bye = () => report(true, true);
    kick(); report(true);
    const t1 = setInterval(() => outbox.flush(), 5000), t2 = setInterval(() => report(true), 60000), t3 = setInterval(() => report(false), 8000);
    window.addEventListener("online", kick);
    window.addEventListener("ya:outbox", changed); window.addEventListener("ya:upload-done", changed); window.addEventListener("pagehide", bye);
    document.addEventListener("visibilitychange", onShow);
    return () => {
      clearInterval(t1); clearInterval(t2); clearInterval(t3); clearTimeout(soon); window.removeEventListener("online", kick); document.removeEventListener("visibilitychange", onShow);
      window.removeEventListener("ya:outbox", changed); window.removeEventListener("ya:upload-done", changed); window.removeEventListener("pagehide", bye);
    };
  }, [me?.user_id]); // eslint-disable-line react-hooks/exhaustive-deps
}

export function signOutDevice(signOut, question) {
  const n = unsent().length;
  const warn = n ? `\n\n${n} message${n > 1 ? "s" : ""} or file${n > 1 ? "s" : ""} on this phone have not reached the server yet and will be lost.` : "";
  if (!window.confirm(question + warn)) return;
  setSnapOwner(null);  // nothing more is saved for this person on this phone
  clearUploads(); clearAppData(); signOut();
}
