import { useLayoutEffect } from "react";

// One place decides the top strip and page background for every screen, before it paints,
// so moving between screens never flashes white in between.
const GREEN = "#1f3a2e";
export function themeFor(p) {
  if (p.startsWith("/chat/")) return { c: GREEN, b: "#f5f4ef", h: GREEN };  // behind the chat is green, so any gap iOS opens above the header blends in
  if (p === "/" || p.startsWith("/horses") || p.startsWith("/dailies") || p === "/you" || p === "/accounts/day" || p.startsWith("/portal/")) return { c: GREEN, b: "#f8f7f2" };
  return { c: "", b: "" };
}

export function applyTheme(p) {
  const t = themeFor(p), r = document.documentElement.style, b = document.body.style;
  if (t.c) r.setProperty("--ya-status", t.c); else r.removeProperty("--ya-status");
  b.background = t.b;
  r.background = t.h || "";
  r.height = b.height = t.full ? "100%" : "";  // the thread's backdrop spans the screen even while iOS moves things for the keyboard
}

export function useRouteTheme(path) {
  useLayoutEffect(() => {
    applyTheme(path);
    const y = +(sessionStorage.getItem(`ya_y:${path}`) || 0);
    if (y && !path.startsWith("/chat/")) [0, 30, 120].forEach((ms) => setTimeout(() => { if (window.scrollY < y - 2) window.scrollTo(0, y); }, ms));  // back to a list lands where you left it
    const keep = () => { try { sessionStorage.setItem(`ya_y:${path}`, String(Math.round(window.scrollY))); } catch { /* private mode */ } };
    window.addEventListener("scroll", keep, { passive: true });
    return () => { window.removeEventListener("scroll", keep); try { sessionStorage.setItem("ya_prev", path); } catch { /* private mode */ } };
  }, [path]);
}
