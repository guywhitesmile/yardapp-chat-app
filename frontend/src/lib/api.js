import axios from "axios";
import { useCallback, useEffect, useRef, useState } from "react";
import { toast } from "sonner";

export const BACKEND = process.env.REACT_APP_BACKEND_URL;
let tokenGetter = async () => null, lastToken = null;
export const setTokenGetter = (fn) => { tokenGetter = fn; };
// for the last word as the app closes: goes out immediately, survives the page closing
export const sendNow = (path, body) => fetch(`${BACKEND}/api${path}`, { method: "POST", keepalive: true, body: JSON.stringify(body),
  headers: { "Content-Type": "application/json", ...(lastToken ? { Authorization: `Bearer ${lastToken}` } : {}) } }).catch(() => {});

export const api = axios.create({ baseURL: `${BACKEND}/api`, timeout: 90000 });
const viewEnv = () => { const v = sessionStorage.getItem("ya_view_env"); return v === "replay" || v === "fictional" ? v : null; };
export const viewingReplay = () => !!viewEnv();
export const viewingFictional = () => viewEnv() === "fictional";
export const replayTarget = () => (sessionStorage.getItem("ya_replay_target") === "fictional" ? "fictional" : "replay");
export const setReplayTarget = (t) => { if (t === "fictional") sessionStorage.setItem("ya_replay_target", "fictional"); else sessionStorage.removeItem("ya_replay_target"); };
export const replayDate = () => (viewingReplay() && sessionStorage.getItem("ya_replay_date")) || null;
export const setReplayDate = (d) => { if (d) sessionStorage.setItem("ya_replay_date", d); else sessionStorage.removeItem("ya_replay_date"); };
export const setReplayView = (on) => { if (on) sessionStorage.setItem("ya_view_env", replayTarget()); else sessionStorage.removeItem("ya_view_env"); window.location.assign(on ? "/" : "/replay"); };
api.interceptors.request.use(async (cfg) => {
  const t = await tokenGetter();
  lastToken = t || lastToken;
  if (t) cfg.headers.Authorization = `Bearer ${t}`;
  if (viewEnv()) cfg.headers["X-Yard-Env"] = viewEnv();
  else if (replayTarget() === "fictional" && (cfg.url || "").startsWith("/admin/replay")) cfg.headers["X-Yard-Env"] = "fictional";
  return cfg;
});
export async function download(path, name) {
  const r = await api.get(path, { responseType: "blob" });
  const url = URL.createObjectURL(r.data);
  const a = Object.assign(document.createElement("a"), { href: url, download: name });
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
api.interceptors.response.use(undefined, async (e) => {
  const cfg = e.config;
  if (e.response?.status === 401 && cfg && !cfg._retried) {
    cfg._retried = true;
    const t = await tokenGetter({ skipCache: true });
    if (t) { cfg.headers.Authorization = `Bearer ${t}`; return api(cfg); }
  }
  if (e.response?.status === 403 && e.response.data?.detail === "Account revoked") {
    // access removed: nothing saved on this phone for this person is shown again (queued items stay, never sent)
    forgetScreens();
    Object.keys(localStorage).filter((k) => k.startsWith("ya_draft")).forEach((k) => localStorage.removeItem(k));
    window.dispatchEvent(new Event("ya:revoked"));
  }
  if (e.response?.status === 429 && cfg && (cfg._busy || 0) < 3) {
    // busy server: wait as asked (with jitter so a whole yard doesn't retry at once) and try again; sends keep their client id, so a retry never duplicates
    cfg._busy = (cfg._busy || 0) + 1;
    const wait = (Number(e.response.headers?.["retry-after"]) || 3) * 1000 * cfg._busy + Math.random() * 1500;
    await new Promise((r) => setTimeout(r, wait));
    return api(cfg);
  }
  throw e;
});

// saved screens, lists and identity: dropped whenever the person or their role changes, so nothing from before can show
export const forgetScreens = () => Object.keys(localStorage).filter((k) => /^ya_(snap|cache|last|me)/.test(k)).forEach((k) => localStorage.removeItem(k));
export const switchViewAs = (role) => api.post("/preview-role", { role }).then(() => { forgetScreens(); window.location.replace("/"); }).catch((e) => toast.error(errMsg(e)));
export const clearAppData = () => { Object.keys(localStorage).filter((k) => k.startsWith("ya_")).forEach((k) => localStorage.removeItem(k)); window.caches?.delete("ya-media").catch(() => {}); };

export const errMsg = (e) => e?.response?.data?.detail || (e?.message === "Network Error" ? "You're offline — not saved to server yet" : e?.message) || "Something went wrong";

const cacheKey = (path) => `ya_cache:${viewingReplay() ? "r:" : ""}${viewingFictional() ? "f:" : ""}${path}`;
export const readCache = (path) => { try { return JSON.parse(localStorage.getItem(cacheKey(path)) || "null"); } catch { return null; } };
export const writeCache = (path, data) => { try { localStorage.setItem(cacheKey(path), JSON.stringify({ at: Date.now(), data })); window.dispatchEvent(new CustomEvent("ya:cache", { detail: path })); } catch { /* storage full: skip */ } };
export const unreadTotal = () => (readCache("/channels")?.data || []).filter((c) => !c.archived).reduce((a, c) => a + (c.unread || 0), 0);

// Shows the last copy saved on this phone instantly (like WhatsApp), then refreshes quietly from the server.
// one tiny shared "has anything changed?" check for every open shared screen (not one poll per screen)
const watchers = new Set();
let lastV = null, watchT = null;
function onChange(fn) {
  watchers.add(fn);
  if (!watchT) {
    watchT = setInterval(async () => {
      if (document.visibilityState !== "visible" || navigator.onLine === false || !watchers.size) return;
      try {
        const { data } = await api.get("/portal/changes");
        if (lastV !== null && data.v !== lastV) watchers.forEach((w) => w());
        lastV = data.v;
      } catch { /* the regular refresh still runs */ }
    }, 2000);
  }
  return () => { watchers.delete(fn); if (!watchers.size) { clearInterval(watchT); watchT = null; lastV = null; } };
}

export function useFetch(path, deps = [], { every } = {}) {
  const [data, setData] = useState(() => (path ? readCache(path)?.data ?? null : null));
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(true);
  const [syncedAt, setSyncedAt] = useState(null);
  const shown = useRef(path);
  if (shown.current !== path) { shown.current = path; const c = path ? readCache(path)?.data ?? null : null; setData(c); if (!c && path) setLoading(true); }
  const load = useCallback(async () => {
    if (!path) return;
    setLoading(true);
    try {
      const r = await api.get(path);
      const fresh = path === "/channels" ? freshChannels(r.data) : r.data;
      if (path.startsWith("/")) writeCache(path, fresh);
      if (shown.current !== path) return;
      setData(fresh);
      setError(null);
      setSyncedAt(new Date());
    } catch (e) {
      if (shown.current !== path) return;  // an answer for a screen no longer shown (e.g. another day) never paints
      const cached = readCache(path);
      if ([401, 403, 404].includes(e.response?.status)) {  // no longer allowed (or gone): the copy saved on this phone is dropped, never shown again
        try { localStorage.removeItem(cacheKey(path)); } catch { /* none */ }
        setData(null);
      } else if (cached && !e.response) { setData(cached.data); setSyncedAt(new Date(cached.at)); }
      setError(errMsg(e));
    } finally { if (shown.current === path) setLoading(false); }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [path, ...deps]);
  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    // Dailies screens share one saved copy per day: when anything refreshes it, every open screen shows the same numbers at once
    if (!path?.startsWith("/dailies2")) return undefined;
    const on = (e) => { if (e.detail === path && shown.current === path) { const c = readCache(path); if (c) setData(c.data); } };
    window.addEventListener("ya:cache", on);
    return () => window.removeEventListener("ya:cache", on);
  }, [path]);
  useEffect(() => {
    // iPhone pauses the app in the background: refresh the moment it comes back, not on the next timer
    const onShow = () => { if (document.visibilityState === "visible") load(); };
    document.addEventListener("visibilitychange", onShow);
    return () => document.removeEventListener("visibilitychange", onShow);
  }, [load]);
  useEffect(() => {
    // shared screens (Dailies, portals, Accounts, horse history) keep up with other people's changes, and catch up the moment signal returns
    if (!every || !path) return undefined;
    const t = setInterval(() => { if (document.visibilityState === "visible" && navigator.onLine !== false) load(); }, every);
    const off = onChange(load);  // reloads within ~2 s of anyone saving anything, instead of waiting for the timer
    window.addEventListener("online", load);
    return () => { clearInterval(t); off(); window.removeEventListener("online", load); };
  }, [load, every, path]);
  return { data, error, loading, reload: load, setData, syncedAt };
}

export async function openAttachment(id) {
  const r = await api.get(`/attachments/${id}/url`);
  return `${BACKEND}${r.data.url}`;
}

// ---- offline outbox for chat messages and structured horse data (local unique ids, kept on the phone and retried until the server has them) ----
const OBX = "ya_outbox";
// worth trying again: no connection, server restarting or busy, or sign-in being refreshed
export const retryable = (e) => !e?.response || [401, 408, 425, 429].includes(e.response.status) || e.response.status >= 500;
const emitOutbox = () => window.dispatchEvent(new CustomEvent("ya:outbox"));
const save = (list) => { localStorage.setItem(OBX, JSON.stringify(list)); emitOutbox(); };
let owner = null, ownerName = null, flushing = null, blocker = () => false;
export const outbox = {
  all: () => { try { return JSON.parse(localStorage.getItem(OBX) || "[]"); } catch { return []; } },
  add: (item) => {
    save([...outbox.all(), { ...item, user_id: owner, attempts: 0 }]);
    const c = readCache("/channels");
    if (c?.data) writeCache("/channels", withPending(c.data));  // the Chats list shows it the moment you press send, like WhatsApp
  },
  remove: (cid) => save(outbox.all().filter((i) => i.client_id !== cid)),
  update: (cid, p) => save(outbox.all().map((i) => (i.client_id === cid ? { ...i, ...p } : i))),
  setOwner: (u, name) => { owner = u; ownerName = name || null; },
  // photos/voice notes waiting in the same chat that were sent earlier: messages queue behind them, like WhatsApp
  setBlocker: (f) => { blocker = f; },
  blocked: (item) => blocker(item),
  // one attempt for one item; returns the saved message, or throws the server's refusal
  async send(item) {
    const by = { headers: { "X-Queued-By": item.user_id || "" }, timeout: 30000 };
    if (item.type === "med") {  // a Dailies medication tick: same queue, kept on the phone until the server has it
      try { await api.post("/meds/confirm", item.payload, by); } catch (e) {
        if (e.response?.status !== 409 || /another person/.test(errMsg(e))) throw e;
        window.dispatchEvent(new CustomEvent("ya:med", { detail: { clash: errMsg(e), item } }));  // someone else already recorded it: theirs stands
      }
      // the day's fresh list is saved before the waiting tick is dropped, so no number ever steps back in between
      const p = `/dailies2?date=${item.payload.date}`;
      try { writeCache(p, (await api.get(p, { timeout: 15000 })).data); } catch { /* the screens refresh on their own */ }
      outbox.remove(item.client_id);
      window.dispatchEvent(new CustomEvent("ya:med", { detail: { item } }));
      return null;
    }
    if (item.type === "transport") {  // a Driver Portal change made without signal: sent once (the server ignores a repeat of the same change)
      await api.post(item.url, { ...item.payload, client_id: item.client_id }, by);
      outbox.remove(item.client_id);
      window.dispatchEvent(new CustomEvent("ya:transport", { detail: { item } }));
      return null;
    }
    const at = { client_created_at: item.created_at };
    const r = item.type === "structured"
      ? await api.post(`/channels/${item.channel_id}/structured`, { client_id: item.client_id, ...item.payload, ...at }, by)
      : await api.post(`/channels/${item.channel_id}/messages`, { text: item.text, client_id: item.client_id, reply_to: item.reply_to, ...at }, by);
    window.dispatchEvent(new CustomEvent("ya:sent", { detail: r.data }));  // the chat shows the saved copy before the waiting one goes, so nothing blinks
    outbox.remove(item.client_id);
    return r.data;
  },
  retry: (cid) => { outbox.update(cid, { failed: null, next_at: 0, sending_at: Date.now() }); outbox.flush(); },
  // signal is back or the app was reopened: everything waiting goes straight away
  wake: () => { if (outbox.all().some((i) => i.next_at)) save(outbox.all().map((i) => ({ ...i, next_at: 0 }))); return outbox.flush(); },
  flush() {
    if (!flushing) flushing = (async () => {
      const held = new Set();  // a chat whose earlier message is still waiting: later ones wait behind it, so the order never changes
      for (const item of outbox.all()) {
        if (item.failed || !owner || item.user_id !== owner || held.has(item.channel_id)) continue;  // only ever sent by the person who saved it
        if ((item.next_at || 0) > Date.now() || blocker(item)) { held.add(item.channel_id); continue; }
        try { await outbox.send(item); } catch (e) {
          if (e.response?.status === 409 && /another person/.test(errMsg(e))) continue;  // signed in as someone else: kept for its owner, never sent as this person
          if (!retryable(e)) { outbox.update(item.client_id, { failed: errMsg(e) }); continue; }  // refused: kept and shown, never dropped silently
          const n = (item.attempts || 0) + 1;
          outbox.update(item.client_id, { attempts: n, next_at: Date.now() + Math.min(30000, 1000 * 2 ** n) });
          held.add(item.channel_id);
          if (!e.response) break;  // no connection: the rest wait for it too
        }
      }
    })().finally(() => { flushing = null; });
    return flushing;
  },
};
export const newId = () => (crypto.randomUUID ? crypto.randomUUID() : `${Date.now()}-${Math.random()}`);

// Keeps the saved Chats list in step with what you've seen in a thread, so the next app open shows the real last message.
// exact: the thread knows its real last message (e.g. the previous last one was just deleted), so use it even if it is older.
// a message still on its way counts as the chat's last one, so a refresh never puts the older one back
function withPending(list) {
  const mine = outbox.all().filter((i) => i.type !== "structured" && i.text && !i.failed && (!i.user_id || !owner || i.user_id === owner));
  if (!mine.length || !Array.isArray(list)) return list;
  return sortChannels(list.map((ch) => {
    const p = mine.filter((i) => i.channel_id === ch.id).pop();
    if (!p || (p.created_at || "") < (ch.last_message?.created_at || "")) return ch;
    return { ...ch, last_message: { id: p.client_id, author_id: owner, text: p.text, author: ownerName || ch.last_message?.author, created_at: p.created_at, kind: "text" } };
  }));
}
// what the open chat last showed: a server answer that left before it was saved can't put an older message back
const seen = {};
export function freshChannels(list) {
  if (!Array.isArray(list)) return list;
  const now = Date.now();
  const merged = list.map((ch) => {
    const s = seen[ch.id];
    if (!s || s.until < now || (s.lm?.created_at || "") <= (ch.last_message?.created_at || "")) return ch;
    return { ...ch, last_message: s.lm, unread: s.read ? 0 : ch.unread };
  });
  return withPending(sortChannels(merged));
}
const sortChannels = (data) => {
  const pinned = (x) => (x.pinned ? 0 : 1), at = (x) => x.last_message?.created_at || "";
  return data.sort((a, b) => pinned(a) - pinned(b) || (at(a) < at(b) ? 1 : at(a) > at(b) ? -1 : 0));
};

export function patchChannelCache(cid, last, { read, exact } = {}) {
  const c = readCache("/channels");
  if (!c?.data || (!last && !exact)) return;
  const data = c.data.map((ch) => {
    if (ch.id !== cid) return ch;
    const cur = ch.last_message?.created_at || "";
    const lm = !last ? null : exact || last.created_at >= cur ? { id: last.id, author_id: last.author_id, text: last.text || `[${last.kind || "text"}]`, author: last.author_name || last.author || ch.last_message?.author, created_at: last.created_at, kind: last.kind || "text" } : ch.last_message;
    if (lm) seen[cid] = { lm, read, until: Date.now() + 20000 };
    return { ...ch, last_message: lm, unread: read ? 0 : ch.unread };
  });
  writeCache("/channels", withPending(sortChannels(data)));
}

export const fmtTime = (iso) => {
  if (!iso) return "";
  const d = new Date(iso), now = new Date();
  const opts = { timeZone: "Europe/Dublin" };
  const sameDay = d.toLocaleDateString("en-IE", opts) === now.toLocaleDateString("en-IE", opts);
  if (sameDay) return d.toLocaleTimeString("en-IE", { ...opts, hour: "2-digit", minute: "2-digit" });
  const y = new Date(now.getTime() - 864e5);
  if (d.toLocaleDateString("en-IE", opts) === y.toLocaleDateString("en-IE", opts)) return "Yesterday";
  return d.toLocaleDateString("en-IE", { ...opts, day: "2-digit", month: "2-digit" });
};
export const previewText = (c) => `${c.last_message.author && c.type === "group" && c.name === "Work" ? `${c.last_message.author.split(" ")[0]}: ` : ""}${c.last_message.text}`;
// the saved picture of the Chats screen shown while a chat slides away: bring its rows up to date first, so nothing changes once it's live
export function refreshChatsCopy(root) {
  const list = readCache("/channels")?.data || [];
  const rows = [];
  list.forEach((c) => {
    const a = root.querySelector(`a[href="/chat/${c.id}"]`);
    if (!a) return;
    const p = a.querySelector(`[data-testid="chat-preview-${c.id}"]`);
    if (p && c.last_message) p.textContent = previewText(c);
    const tm = a.querySelector("span.tnum:not([data-testid])");
    if (tm) tm.textContent = fmtTime(c.last_message?.created_at);
    if (!c.unread) a.querySelector(`[data-testid="unread-${c.id}"]`)?.remove();
    rows.push(a.parentElement);
  });
  const box = rows[0]?.parentElement;
  // reorder the rows among themselves only: everything else on the screen (tabs, the hint line below) stays exactly where it was
  if (box && rows.every((r) => r.parentElement === box)) {
    const inDom = [...box.children].filter((n) => rows.includes(n));
    const after = inDom[inDom.length - 1].nextSibling;
    rows.forEach((r) => box.insertBefore(r, after));
  }
}

export const fmtDT = (iso) => iso ? new Date(iso).toLocaleString("en-IE", { timeZone: "Europe/Dublin", weekday: "short", day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" }) : "—";
export const eur = (v) => (v === null || v === undefined ? "Unknown" : `€${Number(v).toFixed(2)}`);
export const todayDublin = () => new Date().toLocaleDateString("en-CA", { timeZone: "Europe/Dublin" });
// fetch a Dailies day into the phone's saved copy ahead of time, so opening it (or stepping to it) shows everything at once
const warming = {};
export const warmDay = (d = todayDublin(), force = false) => {
  const p = `/dailies2?date=${d}`;
  if (!force && warming[p] && Date.now() - warming[p] < 20000) return;
  warming[p] = Date.now();
  api.get(p).then((r) => writeCache(p, r.data)).catch(() => {});
};

// Local "YYYY-MM-DDTHH:MM" (Dublin) -> ISO UTC
export const dublinLocalToIso = (local) => {
  const guess = new Date(local + "Z");
  const offsetStr = guess.toLocaleString("en-US", { timeZone: "Europe/Dublin", timeZoneName: "shortOffset" }).split("GMT")[1] || "+0";
  const offH = parseInt(offsetStr || "0", 10) || 0;
  return new Date(guess.getTime() - offH * 3600e3).toISOString();
};
export const isoToDublinLocal = (iso) => {
  if (!iso) return "";
  const d = new Date(iso);
  const p = Object.fromEntries(new Intl.DateTimeFormat("en-CA", { timeZone: "Europe/Dublin", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hourCycle: "h23" }).formatToParts(d).map((x) => [x.type, x.value]));
  return `${p.year}-${p.month}-${p.day}T${p.hour}:${p.minute}`;
};
