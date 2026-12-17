// Saves the screen as last seen so the next open paints it instantly (index.html puts it back before the app's code runs).
const MAX = 1_500_000;

function save() {
  const root = document.getElementById("root");
  if (!root || !localStorage.getItem("ya_me")) return;
  const p = location.pathname;
  const scrolled = [...root.querySelectorAll(".overflow-y-auto, .overflow-auto")].filter((el) => el.scrollTop > 0);
  scrolled.forEach((el) => el.setAttribute("data-snap-top", String(Math.round(el.scrollTop))));
  let html = root.innerHTML;
  scrolled.forEach((el) => el.removeAttribute("data-snap-top"));
  html = html.replace(/src="blob:[^"]*"/g, 'src="data:,"').replace(/<script[\s\S]*?<\/script>/g, "");
  if (html.length > MAX || html.length < 200) return;
  try {
    const order = [p, ...JSON.parse(localStorage.getItem("ya_snap_order") || "[]").filter((x) => x !== p && x !== "/")];
    order.slice(7).forEach((x) => localStorage.removeItem(`ya_snap:${x}`));  // the last few screens you used, plus Chats, are kept
    localStorage.setItem("ya_snap_order", JSON.stringify(order.slice(0, 7)));
    localStorage.setItem(`ya_snap:${p}`, JSON.stringify({ h: html, y: window.scrollY, c: document.documentElement.style.getPropertyValue("--ya-status"), b: document.body.style.background }));
  } catch { /* storage full: next open uses the plain skeleton */ }
}

export function startSnapshots() {
  const onHide = () => { if (document.visibilityState === "hidden") save(); };
  const t = setInterval(() => { if (document.visibilityState === "visible") save(); }, 4000);
  document.addEventListener("visibilitychange", onHide);
  window.addEventListener("pagehide", save);
  return () => { clearInterval(t); document.removeEventListener("visibilitychange", onHide); window.removeEventListener("pagehide", save); };
}
