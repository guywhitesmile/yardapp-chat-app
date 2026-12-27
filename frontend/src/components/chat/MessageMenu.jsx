import { useLayoutEffect, useRef, useState } from "react";

let lastLongPress = 0;
export const noteLongPressEnd = () => { lastLongPress = Date.now(); };
import { Reply, Copy, Forward, Star, Pin, Pencil, Info, Trash2, Plus } from "lucide-react";

export const QUICK = ["👍", "❤️", "😂", "😮", "😢", "🙏"];
const MORE = ["😀", "😁", "😅", "🤣", "😊", "😍", "😘", "😎", "🤔", "🙄", "😴", "😬", "😡", "🤯", "🥳", "😭", "👏", "🙌", "💪", "👌", "✌️", "🤞", "👀", "🔥",
  "💯", "✅", "❌", "⚠️", "🎉", "🏆", "🐎", "🏇", "🥕", "🍎", "🌧️", "☀️", "❄️", "⏰", "📅", "📍", "💊", "🩺", "🚚", "⭐", "💚", "💜", "🤝", "🫡"];

function Row({ icon: I, label, onClick, danger, testid }) {
  return (
    <button onClick={onClick} className={`w-full flex items-center justify-between px-4 py-[11px] text-[17px] active:bg-black/5 ${danger ? "text-[#e5484d]" : "text-[#111b21]"}`} data-testid={testid}>
      {label}<I className="h-5 w-5" strokeWidth={1.8} />
    </button>
  );
}

export function MessageMenu({ m, mine, canEdit, canPin = true, onAction, onClose, children }) {
  const [more, setMore] = useState(false);
  const act = (a, arg) => { onClose(); onAction(a, arg); };
  const away = () => { if (Date.now() - lastLongPress > 400) onClose(); };  // ignore only the finger lifting from the long-press
  const keep = (e) => e.stopPropagation();
  const prev = useRef(null);
  const [cut, setCut] = useState(false);  // a long message is shortened (faded) so the reactions and every action always fit on screen
  useLayoutEffect(() => { const el = prev.current; if (el) setCut(el.scrollHeight > el.clientHeight + 1); }, [more, m.id]);
  return (
    <div className="fixed inset-0 z-[60] bg-black/25 backdrop-blur-[6px] flex flex-col justify-center px-3 pt-[max(env(safe-area-inset-top),12px)] pb-[max(env(safe-area-inset-bottom),12px)] ya-fade cursor-pointer select-none" style={{ WebkitUserSelect: "none", WebkitTouchCallout: "none" }}
      onClick={away} onContextMenu={(e) => e.preventDefault()} data-testid="message-menu">
      <div className={`flex flex-col ${mine ? "items-end" : "items-start"} gap-2 max-w-[760px] w-full mx-auto min-h-0 max-h-full`}>
        {!m.deleted && (
          <div className="shrink-0 bg-white rounded-full shadow-lg px-2 py-1.5 flex items-center gap-1 cursor-default" data-testid="reaction-bar">
            {QUICK.map((e) => <button key={e} onClick={(ev) => { ev.stopPropagation(); act("react", e); }} className="h-10 w-10 text-[26px] rounded-full active:scale-125 transition-transform" data-testid={`react-${e}`}>{e}</button>)}
            <button onClick={(ev) => { ev.stopPropagation(); setMore(!more); }} className="h-9 w-9 rounded-full bg-[#f0f2f5] flex items-center justify-center" aria-label="More reactions" data-testid="react-more"><Plus className="h-5 w-5 text-[#54656f]" /></button>
          </div>
        )}
        {more && (
          <div onClick={keep} className="shrink-0 bg-white rounded-2xl shadow-lg p-2 grid grid-cols-8 gap-1 w-[320px] max-w-full" data-testid="emoji-picker">
            {MORE.map((e) => <button key={e} onClick={() => act("react", e)} className="h-9 text-[24px] rounded-lg active:bg-black/5">{e}</button>)}
          </div>
        )}
        <div ref={prev} className="pointer-events-none max-w-[88%] min-h-[48px] shrink overflow-hidden" style={cut ? { WebkitMaskImage: "linear-gradient(to bottom, #000 75%, transparent)", maskImage: "linear-gradient(to bottom, #000 75%, transparent)" } : undefined} data-testid="message-menu-preview">{children}</div>
        <div onClick={keep} className="shrink-0 cursor-default bg-white/95 rounded-[14px] shadow-lg w-[250px] overflow-hidden divide-y divide-black/[0.07]" data-testid="message-actions">
          {!m.deleted && <Row icon={Reply} label="Reply" onClick={() => act("reply")} testid={`msg-reply-${m.id}`} />}
          {!m.deleted && (m.text || m.transcript) && <Row icon={Copy} label="Copy" onClick={() => act("copy")} testid="msg-copy" />}
          {!m.deleted && <Row icon={Forward} label="Forward" onClick={() => act("forward")} testid="msg-forward" />}
          {!m.deleted && <Row icon={Star} label={m.starred ? "Unstar" : "Star"} onClick={() => act("star")} testid="msg-star" />}
          {!m.deleted && canPin && <Row icon={Pin} label={m.pinned ? "Unpin" : "Pin"} onClick={() => act("pin")} testid="msg-pin" />}
          {canEdit && <Row icon={Pencil} label="Edit" onClick={() => act("edit")} testid="msg-edit" />}
          {mine && !m.deleted && <Row icon={Info} label="Info" onClick={() => act("info")} testid="msg-info" />}
          <Row icon={Trash2} label="Delete" danger onClick={() => act("delete")} testid="msg-delete" />
        </div>
      </div>
    </div>
  );
}
