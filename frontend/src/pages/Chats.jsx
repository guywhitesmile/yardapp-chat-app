import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Plus, Search, Archive, ShieldCheck, Pin, Star, Users, X, BellOff, ChevronLeft, Sparkles } from "lucide-react";
import { Sheet } from "@/components/chat/ChatSheets";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { toast } from "sonner";
import { api, useFetch, fmtTime, errMsg, readCache } from "@/lib/api";
import { Spinner, ErrorNote, Btn, inputCls } from "@/components/Shell";
import AskPanel from "@/components/AskPanel";
import { slideInto } from "@/lib/slide";


const Avatar = ({ c }) => c.photo ? (
  <img src={c.photo} alt="" className="h-[52px] w-[52px] rounded-full object-cover shrink-0" />
) : (
  <div className="h-[52px] w-[52px] rounded-full bg-[#e9ede5] flex items-center justify-center shrink-0">
    {c.icon === "shield" ? <ShieldCheck className="h-6 w-6 text-[#2f4a3c]" /> : <span className="font-bold text-[#1f3a2e]">{(c.name || "?").slice(0, 2).toUpperCase()}</span>}
  </div>
);

function ChatRow({ c, onHold }) {
  const unread = c.unread > 0;
  const t = useRef({});
  const nav = useNavigate();
  const hold = () => { t.current.long = true; onHold(c); };
  return (
    <div className="flex items-center pl-4 select-none" style={{ WebkitTouchCallout: "none" }}
      onTouchStart={() => { t.current = { timer: setTimeout(hold, 450) }; }} onTouchMove={() => clearTimeout(t.current.timer)}
      onTouchEnd={(e) => { clearTimeout(t.current.timer); if (t.current.long && e.cancelable) e.preventDefault(); }}
      onContextMenu={(e) => { e.preventDefault(); if (!t.current.long) onHold(c); }}>
      <Link to={`/chat/${c.id}`} onClick={(e) => {
        if (t.current.long) { e.preventDefault(); t.current.long = false; return; }
        if (e.metaKey || e.ctrlKey || e.shiftKey) return;
        e.preventDefault(); slideInto(() => nav(`/chat/${c.id}`));
      }} draggable={false}
        className="flex items-center gap-3 flex-1 min-w-0 active:bg-[#eef1ea] transition-colors" data-testid={`chat-row-${c.name.replace(/\W+/g, "-").toLowerCase()}`}>
        <Avatar c={c} />
        <div className="flex-1 min-w-0 py-3 pr-4 border-b border-[#e7e8e1]">
          <div className="flex items-baseline justify-between gap-2">
            <span className="font-bold text-[17px] text-[#18261e] truncate flex items-center gap-1">{c.name}{c.pinned && <Pin className="h-3.5 w-3.5 text-[#8a948c]" />}</span>
            <span className="flex items-center gap-1 shrink-0">{c.muted && <BellOff className="h-3.5 w-3.5 text-[#8a948c]" data-testid={`muted-${c.id}`} />}<span className={`text-[13px] tnum ${unread ? "text-[#1f3a2e] font-semibold" : "text-[#6f7a72]"}`}>{fmtTime(c.last_message?.created_at)}</span></span>
          </div>
          <div className="flex items-start justify-between gap-2 mt-0.5">
            <p className="text-[15px] text-[#56625a] line-clamp-2 leading-5 h-10" data-testid={`chat-preview-${c.id}`}>{/* always two lines tall, so rows never change height */}
              {c.last_message ? <>{c.last_message.author && c.type === "group" && c.name === "Work" ? `${c.last_message.author.split(" ")[0]}: ` : ""}{c.last_message.text}</> : <span className="italic">No messages yet</span>}
            </p>
            {unread && <span data-testid={`unread-${c.id}`} className="mt-0.5 h-[22px] min-w-[22px] px-1.5 rounded-full bg-[#1f3a2e] text-white text-[12.5px] font-bold tnum flex items-center justify-center shrink-0">{c.unread > 99 ? "99+" : c.unread}</span>}
          </div>
        </div>
      </Link>
    </div>
  );
}

function RowSheet({ c, onFlag, onClose }) {
  const item = "w-full text-left px-4 py-3.5 text-[17px] border-b border-black/[0.07] last:border-0";
  const act = (f) => { onClose(); onFlag(c, f); };
  return (
    <Sheet title={c.name} onClose={onClose} testid="chat-row-sheet">
      <button onClick={() => act({ pinned: !c.pinned })} className={item} data-testid="chat-row-pin">{c.pinned ? "Unpin chat" : "Pin chat"}</button>
      <button onClick={() => act({ favorite: !c.favorite })} className={item} data-testid="chat-row-favorite">{c.favorite ? "Remove from favourites" : "Add to favourites"}</button>
      <button onClick={() => act({ muted: !c.muted })} className={item} data-testid="chat-row-mute">{c.muted ? "Unmute notifications" : "Mute notifications"}</button>
      <button onClick={() => act({ archived: !c.archived })} className={item} data-testid="chat-row-archive">{c.archived ? "Unarchive chat" : "Archive chat"}</button>
    </Sheet>
  );
}

function NewChat({ open, onClose }) {
  const nav = useNavigate();
  const { data: staff } = useFetch(open ? "/staff" : null, [open]);
  const [mode, setMode] = useState("direct");
  const [sel, setSel] = useState([]);
  const [name, setName] = useState("");
  const create = async () => {
    try {
      const r = await api.post("/channels", { type: mode, name, member_ids: sel });
      onClose();
      nav(`/chat/${r.data.id}`);
    } catch (e) { toast.error(errMsg(e)); }
  };
  return (
    <Dialog open={open} onOpenChange={onClose}>
      <DialogContent className="max-w-md" data-testid="new-chat-dialog">
        <DialogHeader><DialogTitle>New chat</DialogTitle></DialogHeader>
        <div className="flex gap-2">
          {["direct", "group"].map((m) => <Btn key={m} variant={mode === m ? "primary" : "ghost"} onClick={() => { setMode(m); setSel([]); }} data-testid={`new-chat-mode-${m}`}>{m === "direct" ? "Direct message" : "New group"}</Btn>)}
        </div>
        {mode === "group" && <input className={inputCls} placeholder="Group name" value={name} onChange={(e) => setName(e.target.value)} data-testid="new-group-name" />}
        <div className="max-h-72 overflow-auto divide-y">
          {(staff || []).map((s) => (
            <label key={s.user_id} className="flex items-center gap-3 py-2 text-sm cursor-pointer">
              <input type={mode === "direct" ? "radio" : "checkbox"} name="m" checked={sel.includes(s.user_id)} data-testid={`new-chat-person-${s.user_id}`}
                onChange={() => setSel(mode === "direct" ? [s.user_id] : sel.includes(s.user_id) ? sel.filter((x) => x !== s.user_id) : [...sel, s.user_id])} />
              <span className="font-medium">{s.name}</span><span className="text-[#6b7280] text-xs">{s.role.replace("_", " ")}</span>
            </label>
          ))}
        </div>
        <Btn onClick={create} disabled={!sel.length} data-testid="new-chat-create">Start chat</Btn>
      </DialogContent>
    </Dialog>
  );
}

export default function Chats() {
  const { data, error, loading, reload, setData } = useFetch("/channels");
  const [held, setHeld] = useState(null);
  useEffect(() => {
    // the app refreshes the list every few seconds on any page: show it here straight away
    const f = (e) => { if (e.detail === "/channels") { const c = readCache("/channels"); if (c?.data) setData(c.data); } };
    window.addEventListener("ya:cache", f);
    return () => window.removeEventListener("ya:cache", f);
  }, [setData]);
  const [filter, setFilter] = useState("all");
  const [showArchived, setShowArchived] = useState(false);
  const [q, setQ] = useState("");
  const [askOpen, setAskOpen] = useState(false);
  const searchRef = useRef();
  const [newOpen, setNewOpen] = useState(false);
  const nav = useNavigate();
  useEffect(() => { const t = setInterval(reload, 15000); return () => clearInterval(t); }, [reload]);
  const chans = data || [];
  const unreadTotal = chans.filter((c) => !c.archived).reduce((a, c) => a + c.unread, 0);
  const archived = chans.filter((c) => c.archived);
  const shown = useMemo(() => chans.filter((c) => (showArchived ? c.archived : !c.archived)).filter((c) =>
    filter === "unread" ? c.unread > 0 : filter === "favorites" ? c.favorite : filter === "groups" ? c.type === "group" : true), [chans, filter, showArchived]);
  const onFlag = async (c, f) => {
    try { await api.post(`/channels/${c.id}/flags`, f); setData(chans.map((x) => (x.id === c.id ? { ...x, ...f } : x))); } catch (e) { toast.error(errMsg(e)); }
  };
  const chips = [["all", "All"], ["unread", `Unread${unreadTotal ? " " + unreadTotal : ""}`], ["favorites", "Favorites"], ["groups", "Groups"]];
  return (
    <>
    <div className="max-w-[560px] mx-auto pb-safe bg-[#f8f7f2] min-h-[calc(100dvh-var(--sat))]" data-testid="chats-page">
      <div className="bg-[#1f3a2e] px-4 pt-3 pb-4 text-white" data-testid="brand-bar">
        <div className="flex items-center gap-2.5 min-w-0">
          <span className="h-10 w-10 rounded-[10px] bg-white flex items-center justify-center shrink-0"><img src="/img/hdeb-logo.png" alt="" className="h-7 w-auto" data-testid="brand-logo" /></span>
          <span className="min-w-0 leading-tight">
            <span className="block text-[18px] font-bold tracking-[-0.3px]">YardApp</span>
            <span className="block text-[11.5px] text-white/75 truncate">Henry de Bromhead Racing</span>
          </span>
        </div>
        <div className="mt-3 flex items-center justify-between gap-3">
          <h1 className="text-[32px] leading-none font-extrabold tracking-tight" data-testid="chats-heading">{showArchived ? "Archived" : "Chats"}</h1>
          <button aria-label="New chat" data-testid="chats-new-btn" onClick={() => setNewOpen(true)} className="h-12 w-[140px] max-[360px]:w-[112px] shrink-0 rounded-[12px] border border-[#e4eae0] bg-[#e4eae0] text-[#1f3a2e] flex items-center justify-center gap-1.5 text-[15px] max-[360px]:text-[14px] font-semibold active:scale-[0.97] transition-transform"><Plus className="h-5 w-5" strokeWidth={2.4} />New chat</button>
        </div>
        <div className="mt-3.5 flex items-center gap-2.5">
          <div className="relative flex-1 min-w-0">
            <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-5 w-5 text-[#6f7a72]" />
            <input ref={searchRef} value={q} onChange={(e) => { setQ(e.target.value); setAskOpen(!!e.target.value); }} onFocus={() => q && setAskOpen(true)}
              placeholder="Search chats" aria-label="Search chats" data-testid="ask-search-input"
              className={`w-full h-12 rounded-[12px] bg-white pl-10 ${q || askOpen ? "pr-10" : "pr-2"} text-[16px] text-[#18261e] placeholder:text-[#6f7a72] focus:outline-none focus:ring-2 focus:ring-[#a9bfa8]`} />
            {(q || askOpen) && <button aria-label="Clear" onClick={() => { setQ(""); setAskOpen(false); }} className="absolute right-1 top-1/2 -translate-y-1/2 h-10 w-10 flex items-center justify-center" data-testid="ask-clear-btn"><X className="h-5 w-5 text-[#6f7a72]" /></button>}
          </div>
          <button onClick={() => { setAskOpen(true); searchRef.current?.focus(); }} data-testid="ask-yardapp-btn"
            className="h-12 w-[140px] max-[360px]:w-[112px] shrink-0 rounded-[12px] border border-white/80 text-white flex items-center justify-center gap-1.5 text-[15px] max-[360px]:text-[14px] font-semibold active:bg-white/10 transition-colors"><Sparkles className="h-[18px] w-[18px] max-[360px]:hidden" />Ask YardApp</button>
        </div>
      </div>
      {askOpen ? <AskPanel q={q} setQ={setQ} /> : (
        <>
          <div className="flex items-center gap-1 pl-3 pr-2 pt-3 pb-2 border-b border-[#e7e8e1]">
            <div className="flex gap-1 flex-1 min-w-0 overflow-x-auto ya-scroll" role="tablist">
              {chips.map(([k, l]) => (
                <button key={k} role="tab" aria-selected={filter === k} onClick={() => setFilter(k)} data-testid={`chip-${k}`}
                  className={`h-10 px-3 max-[360px]:px-2 rounded-[10px] text-[14.5px] max-[360px]:text-[13.5px] font-semibold whitespace-nowrap transition-colors ${filter === k ? "bg-[#e4eae0] text-[#1f3a2e]" : "text-[#56625a] active:bg-[#eef1ea]"}`}>{l}</button>
              ))}
            </div>
            <button onClick={() => setShowArchived(!showArchived)} data-testid="archived-row" aria-label={showArchived ? "Back to chats" : "Archived"}
              className={`h-10 shrink-0 rounded-[10px] flex items-center gap-1.5 px-2.5 text-[14px] font-semibold transition-colors ${showArchived ? "bg-[#e4eae0] text-[#1f3a2e]" : "text-[#56625a] active:bg-[#eef1ea]"}`}>
              {showArchived ? <><ChevronLeft className="h-4 w-4" />Back to chats</> : <><Archive className="h-5 w-5" />{archived.length > 0 && <span className="tnum">{archived.length}</span>}</>}
            </button>
          </div>
          {!data && <ErrorNote error={error} />}
          {loading && !data ? <Spinner /> : shown.map((c) => <ChatRow key={c.id} c={c} onHold={setHeld} />)}
          {held && <RowSheet c={held} onFlag={onFlag} onClose={() => setHeld(null)} />}
          {!loading && !shown.length && <p className="p-8 text-center text-sm text-[#6b7280]">No chats here.</p>}
          <p className="px-4 pt-4 text-[11px] text-[#8a948c] flex items-center gap-1"><Users className="h-3 w-3" /> Only groups you belong to are shown. <Star className="h-3 w-3 ml-1" /> Hold a chat to pin, favourite, mute or archive.</p>
        </>
      )}
      <NewChat open={newOpen} onClose={() => setNewOpen(false)} />
    </div>
    </>
  );
}
