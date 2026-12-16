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
    Object.keys(localStorage).filter((k) => k.startsWith("ya_snap:") && k !== "ya_snap:/" && k !== `ya_snap:${p}`).forEach((k) => localStorage.removeItem(k));
    localStorage.setItem(`ya_snap:${p}`, JSON.stringify({ h: html, y: window.scrollY }));
  } catch { /* storage full: next open uses the plain skeleton */ }
}

export function startSnapshots() {
  const onHide = () => { if (document.visibilityState === "hidden") save(); };
  const t = setInterval(() => { if (document.visibilityState === "visible") save(); }, 4000);
  document.addEventListener("visibilitychange", onHide);
  window.addEventListener("pagehide", save);
  return () => { clearInterval(t); document.removeEventListener("visibilitychange", onHide); window.removeEventListener("pagehide", save); };
}
