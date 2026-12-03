const CACHE = "yardapp-shell-v2";
const SHELL = ["/", "/manifest.json", "/icon-192.png", "/img/work.jpg", "/img/racing.jpg", "/img/clipping.jpg", "/img/chiro.jpg", "/img/gallops.jpg", "/img/travel.jpg"];

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()));
});
self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys().then((ks) => Promise.all(ks.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
    .then(() => self.clients.claim())
    .then(() => self.clients.matchAll({ type: "window" }))
    .then((cs) => cs.forEach((c) => c.navigate(c.url).catch(() => {}))));
});
// Shell only: API responses and attachments are never cached by the service worker.
self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET" || url.pathname.startsWith("/api/") || url.origin !== self.location.origin) return;
  if (e.request.mode === "navigate") {
    e.respondWith(fetch(e.request).catch(() => caches.match("/")));
    return;
  }
  e.respondWith(fetch(e.request).then((res) => {
    if (res.ok && (url.pathname.startsWith("/static/") || url.pathname.startsWith("/img/"))) { const cl = res.clone(); caches.open(CACHE).then((c) => c.put(e.request, cl)); }
    return res;
  }).catch(() => caches.match(e.request)));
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
