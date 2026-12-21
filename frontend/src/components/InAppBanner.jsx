import { useEffect, useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { readCache } from "@/lib/api";
import { chime } from "@/lib/sounds";

const KIND = { photo: "📷 Photo", voice: "🎤 Voice message", document: "📄 Document", video: "🎥 Video" };
const preview = (lm) => (lm.kind === "structured" ? lm.text.split("\n").slice(0, 2).join(" — ") : KIND[lm.kind] ? `${KIND[lm.kind]}${lm.text && !lm.text.startsWith("[") ? `: ${lm.text}` : ""}` : lm.text);

// WhatsApp in-app alert: a banner drops down with a chime when a message lands in another chat; a soft pop for the chat you're in.
export function InAppBanner({ me }) {
  const nav = useNavigate();
  const { pathname } = useLocation();
  const seen = useRef(null);
  const where = useRef(pathname);
  const [b, setB] = useState(null);
  const drag = useRef(0);
  where.current = pathname;
  useEffect(() => {
    const snap = (list) => Object.fromEntries((list || []).map((c) => [c.id, c.last_message?.id || c.last_message?.created_at || ""]));
    let armed = false;  // the first refresh after opening or returning only catches up quietly (the lock screen already told you)
    const rest = () => { if (document.visibilityState !== "visible") armed = false; };
    document.addEventListener("visibilitychange", rest);
    const onCache = (e) => {
      if (e.detail !== "/channels") return;
      const list = readCache("/channels")?.data || [];
      const prev = seen.current || {};
      seen.current = snap(list);
      if (!armed) { armed = true; return; }
      const fresh = list.filter((c) => c.last_message && prev[c.id] !== undefined && prev[c.id] !== (c.last_message.id || c.last_message.created_at)
        && c.last_message.author_id && c.last_message.author_id !== me.user_id && !c.muted);
      if (!fresh.length) return;
      const here = fresh.find((c) => where.current === `/chat/${c.id}`);
      const other = fresh.filter((c) => where.current !== `/chat/${c.id}`);
      if (other.length) {
        const c = other[0], lm = c.last_message, group = c.type === "group";
        setB({ id: c.id, photo: c.photo, title: group ? c.name : lm.author || c.name, body: `${group ? `${(lm.author || "").split(" ")[0]}: ` : ""}${preview(lm)}`, key: Date.now() });
        chime();
      } else if (here) window.dispatchEvent(new CustomEvent("ya:incoming", { detail: here.id }));  // the open chat fetches it now and pops as it appears
    };
    window.addEventListener("ya:cache", onCache);
    return () => { window.removeEventListener("ya:cache", onCache); document.removeEventListener("visibilitychange", rest); };
  }, [me.user_id]);
  useEffect(() => { if (b) { const t = setTimeout(() => setB(null), 4500); return () => clearTimeout(t); } }, [b]);
  if (!b) return null;
  return (
    <div key={b.key} className="fixed inset-x-0 top-[calc(var(--sat)+4px)] z-[90] px-2 flex justify-center ya-drop" data-testid="inapp-banner"
      onTouchStart={(e) => { drag.current = e.touches[0].clientY; }} onTouchMove={(e) => { if (drag.current - e.touches[0].clientY > 25) setB(null); }}>
      <button onClick={() => { setB(null); nav(`/chat/${b.id}`); }}
        className="w-full max-w-[520px] flex items-center gap-3 rounded-[22px] bg-white/95 backdrop-blur-2xl backdrop-saturate-150 shadow-[0_10px_34px_rgba(0,0,0,0.18)] border border-black/[0.05] px-3.5 py-3 text-left" data-testid="inapp-banner-open">
        {b.photo ? <img src={b.photo} alt="" className="h-10 w-10 rounded-full object-cover shrink-0" /> : <span className="h-10 w-10 rounded-full bg-[#dfe5e7] shrink-0" />}
        <span className="min-w-0 flex-1">
          <span className="flex items-center justify-between gap-2"><b className="text-[15px] truncate text-[#111b21]" data-testid="inapp-banner-title">{b.title}</b><span className="text-[12px] text-[#667781] shrink-0">now</span></span>
          <span className="block text-[14.5px] leading-snug text-[#3b4a54] line-clamp-2" data-testid="inapp-banner-body">{b.body}</span>
        </span>
      </button>
    </div>
  );
}
