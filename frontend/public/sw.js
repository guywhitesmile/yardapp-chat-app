const CACHE = "yardapp-shell-v7";
const SHELL = ["/", "/manifest.json", "/icon-192.png", "/apple-touch-icon.png", "/img/hdeb-logo.png"];

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()));
});
self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys().then((ks) => Promise.all(ks.filter((k) => k !== CACHE).map((k) => caches.delete(k)))).then(() => self.clients.claim()));
});
// App shell is served instantly from the phone (like a native app) and refreshed in the background.
// API responses and attachments are never cached by the service worker.
const refresh = (req, key) => fetch(req).then((res) => { if (res.ok || res.type === "opaque") { const cl = res.clone(); caches.open(CACHE).then((c) => c.put(key || req, cl)); } return res; });
self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET") return;
  if (url.hostname === "fonts.googleapis.com" || url.hostname === "fonts.gstatic.com") {
    e.respondWith(caches.match(e.request).then((hit) => hit || refresh(e.request)));  // fonts kept on the phone so opening never waits on Google
    return;
  }
  if (url.pathname.startsWith("/api/") || url.origin !== self.location.origin) return;
  if (e.request.mode === "navigate") {
    e.respondWith(caches.match("/").then((hit) => { const net = refresh(e.request, "/"); return hit || net; }).catch(() => fetch(e.request)));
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
  e.waitUntil(self.registration.showNotification(d.title, { body: d.body, icon: "/icon-192.png", badge: "/icon-192.png", tag: d.nid, data: d }));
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
