import { useEffect, useRef } from "react";
import { createPortal } from "react-dom";

// One typing field on its own screen: the box sits at the top and nothing else scrolls, so the keyboard can never cover it
export function FieldScreen({ title, onDone, children, testid }) {
  const ref = useRef(null);
  useEffect(() => {
    const vv = window.visualViewport, el = ref.current;
    if (!vv || !el) return undefined;
    const fit = () => { el.style.top = `${Math.round(vv.offsetTop)}px`; el.style.height = `${Math.round(vv.height)}px`; };  // exactly the part of the screen above the keyboard
    fit(); vv.addEventListener("resize", fit); vv.addEventListener("scroll", fit);
    return () => { vv.removeEventListener("resize", fit); vv.removeEventListener("scroll", fit); };
  }, []);
  return createPortal(
    <div ref={ref} role="dialog" aria-modal="true" aria-label={title} className="fixed inset-x-0 top-0 h-[100dvh] z-[90] flex flex-col bg-white" data-testid={testid}>
      <div className="shrink-0 flex items-center justify-between gap-3 px-5 pb-3 border-b border-[#eceee8]" style={{ paddingTop: "calc(env(safe-area-inset-top) + 12px)" }}>
        <h2 className="text-[22px] leading-7 font-bold text-[#18261e] truncate" data-testid={`${testid}-title`}>{title}</h2>
        <button type="button" onMouseDown={(e) => e.preventDefault()} onClick={onDone}
          className="h-11 px-5 shrink-0 rounded-[12px] bg-[#1f3a2e] text-white text-[15px] font-semibold active:scale-95 transition-transform" data-testid={`${testid}-done`}>Done</button>
      </div>
      {children}
    </div>,
    document.body,
  );
}
