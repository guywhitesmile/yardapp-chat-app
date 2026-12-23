// Saves the screen as last seen so the next open paints it instantly (index.html shows it before the app's code runs,
// over the app, until the live screen underneath is ready). Saved on every navigation and content change, and on leaving.
const MAX = 1_500_000;
const SKIP = /^\/(phone|sign-in|sign-up)/;
let owner = null, timer = null, last = 0;

export const setSnapOwner = (uid) => { owner = uid; };

function save() {
  clearTimeout(timer); timer = null;
  const root = document.getElementById("root");
  const p = location.pathname;
  if (!root || !owner || SKIP.test(p) || document.getElementById("ya-snap") || root.querySelector('[data-testid="pending-approval"]')) return;
  if (root.querySelector("[data-ya-loading]")) return;  // still loading: keep the previous good copy
  const scrolled = [...root.querySelectorAll(".overflow-y-auto, .overflow-auto")].filter((el) => el.scrollTop > 0);
  scrolled.forEach((el) => {
    el.setAttribute("data-snap-top", String(Math.round(el.scrollTop)));
    if (el.scrollHeight - el.scrollTop - el.clientHeight < 80) el.setAttribute("data-snap-end", "1");
  });
  let html = root.innerHTML;
  scrolled.forEach((el) => { el.removeAttribute("data-snap-top"); el.removeAttribute("data-snap-end"); });
  html = html.replace(/src="blob:[^"]*"/g, 'src="data:,"').replace(/<script[\s\S]*?<\/script>/g, "");
  if (html.length > MAX || html.length < 200) return;
  last = Date.now();
  try {
    const order = [p, ...JSON.parse(localStorage.getItem("ya_snap_order") || "[]").filter((x) => x !== p && x !== "/")];
    order.slice(7).forEach((x) => localStorage.removeItem(`ya_snap:${x}`));  // the last few screens you used, plus Chats, are kept
    localStorage.setItem("ya_snap_order", JSON.stringify(order.slice(0, 7)));
    localStorage.setItem(`ya_snap:${p}`, JSON.stringify({ h: html, y: window.scrollY, u: owner, at: Date.now(), q: location.search,
      d: new Date().toLocaleDateString("en-CA", { timeZone: "Europe/Dublin" }),  // Dailies screens are only reused for the same day
      c: document.documentElement.style.getPropertyValue("--ya-status"), b: document.body.style.background }));
    localStorage.setItem("ya_last", JSON.stringify({ p: p + location.search, u: owner, at: Date.now() }));  // reopening goes back here
  } catch { /* storage full: next open shows the app as soon as it starts */ }
}

// soon after anything changes, but never more than about once a second, and only when the phone is idle
const soon = () => {
  if (timer || document.visibilityState !== "visible") return;
  const wait = Math.max(700, 1200 - (Date.now() - last));
  timer = setTimeout(() => (window.requestIdleCallback ? requestIdleCallback(save, { timeout: 800 }) : save()), wait);
};

export function startSnapshots() {
  const root = document.getElementById("root");
  const mo = new MutationObserver(soon);
  if (root) mo.observe(root, { childList: true, subtree: true, characterData: true });
  const onHide = () => { if (document.visibilityState === "hidden") save(); };
  document.addEventListener("visibilitychange", onHide);
  window.addEventListener("pagehide", save);
  window.addEventListener("scroll", soon, { passive: true, capture: true });
  return () => { mo.disconnect(); clearTimeout(timer); document.removeEventListener("visibilitychange", onHide); window.removeEventListener("pagehide", save); window.removeEventListener("scroll", soon, true); };
}

// text typed into the saved copy before the live screen was ready is moved onto the same activity, never lost or put elsewhere
function keepTyped(snap) {
  snap.querySelectorAll("[data-ya-draft]").forEach((s) => {
    const [key, field] = (s.getAttribute("data-ya-draft") || "").split("|");
    if (!s.value || !field || !owner || !key.startsWith(`ya_draft:${owner}:`)) return;
    try {
      const d = JSON.parse(localStorage.getItem(key) || "null") || {};
      if (d[field]) return;  // the live screen already has its own text for it
      localStorage.setItem(key, JSON.stringify({ ...d, [field]: s.value }));
      window.dispatchEvent(new CustomEvent("ya:draft", { detail: key }));
      if (document.activeElement === s) setTimeout(() => document.querySelector(`#root [data-ya-draft="${CSS.escape(`${key}|${field}`)}"]`)?.focus(), 0);
    } catch { /* storage full */ }
  });
}

// the live screen is ready: put it where the saved copy was scrolled, then lift the copy away in the same frame
let revealed = false;
export function reveal() {
  if (revealed) return;
  revealed = true;
  const snap = document.getElementById("ya-snap");
  const done = () => { try { performance.mark("ya-ready"); } catch { /* old browser */ } };
  if (!snap) { done(); return; }
  if (snap.getAttribute("data-path") === location.pathname) {
    snap.querySelectorAll("[data-snap-top][data-testid]").forEach((s) => {
      const live = document.querySelector(`#root [data-testid="${s.getAttribute("data-testid")}"]`);
      if (live && !s.hasAttribute("data-snap-end")) live.scrollTop = +s.getAttribute("data-snap-top");
    });
    const y = +(snap.getAttribute("data-y") || 0);
    if (y) window.scrollTo(0, y);
    keepTyped(snap);
  }
  requestAnimationFrame(() => {
    snap.remove(); done();
    const tap = window.__yaTap;
    window.__yaTap = null;
    if (tap && Date.now() - tap.at < 3000 && snap.getAttribute("data-path") === location.pathname) {
      document.querySelector(`#root [data-testid="${CSS.escape(tap.id)}"]`)?.click();
    }
  });
}

// ready = the app has drawn the screen with its content (no loading indicator), checked every frame; never waits more than 1.5 s
export function revealWhenReady() {
  const t0 = performance.now();
  const check = () => {
    const root = document.getElementById("root");
    const busy = root?.querySelector("[data-ya-loading]");
    if ((root && !busy && root.textContent.trim().length > 20) || performance.now() - t0 > 1500) reveal();
    else requestAnimationFrame(check);
  };
  requestAnimationFrame(check);
}
