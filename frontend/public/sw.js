const CACHE = "yardapp-shell-v20";
const FONTS = "https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700;800&display=swap";
const SHELL = ["/", "/manifest.json", "/icon-192.png", "/apple-touch-icon.png", "/img/hdeb-logo.png",
  "/img/work.jpg", "/img/racing.jpg", "/img/clipping.jpg", "/img/chiro.jpg", "/img/gallops.jpg", "/img/travel.jpg"];

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL.filter((p) => p !== "/"))).then(refreshShell).then(() => self.skipWaiting()));
});
self.addEventListener("activate", (e) => {
  // carry chat photos, fonts and the sign-in script over to the new version so they never re-download after an update
  const keep = (u) => { const p = new URL(u); return p.origin !== self.location.origin || p.pathname.startsWith("/img/") || p.pathname.startsWith("/icon") || p.pathname === "/apple-touch-icon.png"; };
  e.waitUntil(caches.keys().then(async (ks) => {
    const now = await caches.open(CACHE);
    for (const k of ks.filter((x) => x !== CACHE)) {
      const old = await caches.open(k);
      for (const req of await old.keys()) if (keep(req.url) && !(await now.match(req))) { const res = await old.match(req); if (res) await now.put(req, res); }
      await caches.delete(k);
    }
  }).catch(() => {}).then(() => self.clients.claim()));
});
// App shell is served instantly from the phone (like a native app) and refreshed in the background.
// API responses and attachments are never cached by the service worker.
const refresh = (req, key) => fetch(req).then((res) => { if (res.ok || res.type === "opaque") { const cl = res.clone(); caches.open(CACHE).then((c) => c.put(key || req, cl)); } return res; });
// A new version's page is only swapped in once its scripts and styles are already on the phone, so opening never waits on a download.
let shellBusy = null;
const refreshShell = () => shellBusy || (shellBusy = (async () => {
  try {
    const res = await fetch("/", { cache: "no-store" });
    if (!res.ok) return;
    const html = await res.clone().text();
    const c = await caches.open(CACHE);
    const assets = [...new Set(html.match(/\/static\/[^"'\s>]+/g) || [])];
    // every page's code too (from the build's file list), so any screen opens offline and nothing downloads on first use
    try {
      const man = await (await fetch("/asset-manifest.json", { cache: "no-store" })).json();
      Object.values(man.files || {}).forEach((f) => { if (/^\/static\/.+\.(js|css)$/.test(f)) assets.push(f); });
    } catch (_) { /* development server: no file list */ }
    const missing = (await Promise.all([...new Set(assets)].map(async (a) => ((await c.match(a)) ? null : a)))).filter(Boolean);
    await c.addAll(missing);
    await c.put("/", res);
    // the font is on the phone too, so the first screen is drawn in its final type with no swap
    if (!(await c.match(FONTS))) {
      const css = await fetch(FONTS);
      if (css.ok) {
        const files = [...new Set((await css.clone().text()).match(/https:\/\/fonts\.gstatic\.com\/[^)\s]+/g) || [])];
        await Promise.all(files.map((f) => fetch(f, { mode: "cors" }).then((r) => (r.ok ? c.put(f, r) : null)).catch(() => null)));
        await c.put(FONTS, css);
      }
    }
  } catch (_) { /* offline: keep the current version */ } finally { shellBusy = null; }
})());
self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET") return;
  const clerk = /clerk/.test(url.hostname) && url.pathname.includes("/npm/@clerk/");
  if (url.hostname === "fonts.googleapis.com" || url.hostname === "fonts.gstatic.com" || clerk) {
    // fonts and the sign-in script are kept on the phone so opening never waits on them (refreshed quietly)
    e.respondWith(caches.match(e.request).then((hit) => { if (hit && !clerk) return hit; const net = refresh(e.request); if (hit) { net.catch(() => {}); return hit; } return net; }));
    return;
  }
  if (url.pathname.startsWith("/api/") || url.origin !== self.location.origin) return;
  if (e.request.mode === "navigate") {
    e.respondWith(caches.match("/").then((hit) => { if (hit) { e.waitUntil(refreshShell()); return hit; } return fetch(e.request); }).catch(() => fetch(e.request)));
    return;
  }
  if (url.pathname.startsWith("/static/") && !/\.[0-9a-f]{8,}\./.test(url.pathname)) {
    // a file whose name doesn't change with each version (the preview's development build): always the newest, the saved copy only without signal
    e.respondWith(refresh(e.request).catch(() => caches.match(e.request)));
    return;
  }
  if (url.pathname.startsWith("/static/") || url.pathname.startsWith("/img/") || SHELL.includes(url.pathname)) {
    e.respondWith(caches.match(e.request).then((hit) => hit || refresh(e.request)));
    return;
  }
  e.respondWith(fetch(e.request).catch(() => caches.match(e.request)));
});
self.addEventListener("push", (e) => {
  let d = { title: "YardApp", body: "You have a new YardApp update", url: "/" };
  try { d = { ...d, ...e.data.json() }; } catch (_) {}
  const badge = typeof d.badge === "number" && self.navigator.setAppBadge ? (d.badge > 0 ? self.navigator.setAppBadge(d.badge) : self.navigator.clearAppBadge()).catch(() => {}) : Promise.resolve();
  e.waitUntil(Promise.all([badge, self.registration.showNotification(d.title, { body: d.body, icon: "/icon-192.png", badge: "/icon-192.png", tag: d.nid, data: d })]));
});
self.addEventListener("notificationclick", (e) => {
  e.notification.close();
  const d = e.notification.data || {};
  const target = (d.url || "/") + ((d.url || "/").includes("?") ? "&" : "?") + "nid=" + (d.nid || "");
  e.waitUntil(self.clients.matchAll({ type: "window" }).then((cs) => {
    for (const c of cs) { if ("focus" in c) { c.navigate(target); return c.focus(); } }
    return self.clients.openWindow(target);
  }));
});
