import { useLayoutEffect } from "react";

// One place decides the top strip and page background for every screen, before it paints,
// so moving between screens never flashes white in between.
const GREEN = "#1f3a2e";
export function themeFor(p) {
  if (p.startsWith("/chat/")) return { c: GREEN, b: `linear-gradient(${GREEN} 50%, #f5f4ef 50%) fixed`, full: true };
  if (p === "/" || p.startsWith("/horses")) return { c: GREEN, b: "#f8f7f2" };
  return { c: "", b: "" };
}

export function applyTheme(p) {
  const t = themeFor(p), r = document.documentElement.style, b = document.body.style;
  if (t.c) r.setProperty("--ya-status", t.c); else r.removeProperty("--ya-status");
  b.background = t.b;
  r.height = b.height = t.full ? "100%" : "";  // the thread's backdrop spans the screen even while iOS moves things for the keyboard
}

export function useRouteTheme(path) {
  useLayoutEffect(() => {
    applyTheme(path);
    return () => { try { sessionStorage.setItem("ya_prev", path); } catch { /* private mode */ } };
  }, [path]);
}
