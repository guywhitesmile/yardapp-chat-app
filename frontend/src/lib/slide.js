// WhatsApp-style entry: the chat slides in from the right over the Chats screen, which drifts a little left and dims underneath
const MS = 300, EASE = "cubic-bezier(.25,.8,.3,1)";
const still = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;
let under = null;

export function slideInto(go) {
  const root = document.getElementById("root");
  if (!root || still()) { go(); return; }
  under?.remove();
  under = document.createElement("div");
  under.setAttribute("aria-hidden", "true");
  under.style.cssText = "position:fixed;inset:0;z-index:40;overflow:hidden;pointer-events:none;background:#f8f7f2;transform:translateX(0)";
  const copy = root.cloneNode(true);
  copy.removeAttribute("id");
  copy.querySelectorAll("[data-testid]").forEach((n) => n.removeAttribute("data-testid"));
  copy.querySelectorAll("[id]").forEach((n) => n.removeAttribute("id"));
  under.appendChild(copy);
  document.body.appendChild(under);
  const y = window.scrollY;
  if (y) [...copy.children].forEach((c) => { c.style.marginTop = `-${y}px`; });
  const mine = under;
  setTimeout(() => { if (under === mine) { mine.remove(); under = null; } }, 1500);  // the chat never opened: never leave a copy behind
  go();
}

export function enterThread(el) {
  const u = under;
  under = null;
  if (!u) return;
  if (!el) { u.remove(); return; }
  el.style.zIndex = "41";
  el.style.boxShadow = "-8px 0 24px rgba(0,0,0,.12)";
  el.animate([{ transform: "translateX(100%)" }, { transform: "translateX(0)" }], { duration: MS, easing: EASE });
  const a = u.animate([{ transform: "translateX(0)", filter: "brightness(1)" }, { transform: "translateX(-28%)", filter: "brightness(.9)" }], { duration: MS, easing: EASE, fill: "forwards" });
  a.onfinish = () => { u.remove(); el.style.zIndex = ""; el.style.boxShadow = ""; };
}
