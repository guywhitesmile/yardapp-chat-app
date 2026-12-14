import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Plus, Search, Archive, ShieldCheck, Pin, Star, Users, X, BellOff } from "lucide-react";
import { Sheet } from "@/components/chat/ChatSheets";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { toast } from "sonner";
import { api, useFetch, fmtTime, errMsg, readCache } from "@/lib/api";
import { Spinner, ErrorNote, Btn, inputCls } from "@/components/Shell";
import AskPanel from "@/components/AskPanel";


const Avatar = ({ c }) => c.photo ? (
  <img src={c.photo} alt="" className="h-[52px] w-[52px] rounded-full object-cover shrink-0" />
) : (
  <div className="h-[52px] w-[52px] rounded-full bg-[#f1f3f4] flex items-center justify-center shrink-0">
    {c.icon === "shield" ? <ShieldCheck className="h-6 w-6 text-[#374151]" /> : <span className="font-bold text-[#0a3b1e]">{(c.name || "?").slice(0, 2).toUpperCase()}</span>}
  </div>
);

function ChatRow({ c, onHold }) {
  const unread = c.unread > 0;
  const t = useRef({});
  const hold = () => { t.current.long = true; onHold(c); };
  return (
    <div className="flex items-center pl-4 select-none" style={{ WebkitTouchCallout: "none" }}
      onTouchStart={() => { t.current = { timer: setTimeout(hold, 450) }; }} onTouchMove={() => clearTimeout(t.current.timer)}
      onTouchEnd={(e) => { clearTimeout(t.current.timer); if (t.current.long && e.cancelable) e.preventDefault(); }}
      onContextMenu={(e) => { e.preventDefault(); if (!t.current.long) onHold(c); }}>
      <Link to={`/chat/${c.id}`} onClick={(e) => { if (t.current.long) { e.preventDefault(); t.current.long = false; } }} draggable={false}
        className="flex items-center gap-3 flex-1 min-w-0" data-testid={`chat-row-${c.name.replace(/\W+/g, "-").toLowerCase()}`}>
        <Avatar c={c} />
        <div className="flex-1 min-w-0 py-3 pr-4 border-b border-[#eeeff1]">
          <div className="flex items-baseline justify-between gap-2">
            <span className="font-bold text-[17px] truncate flex items-center gap-1">{c.name}{c.pinned && <Pin className="h-3.5 w-3.5 text-[#9ca3af]" />}</span>
            <span className="flex items-center gap-1 shrink-0">{c.muted && <BellOff className="h-3.5 w-3.5 text-[#9ca3af]" data-testid={`muted-${c.id}`} />}<span className={`text-[13px] tnum ${unread ? "text-[#e5484d] font-semibold" : "text-[#6b7280]"}`}>{fmtTime(c.last_message?.created_at)}</span></span>
          </div>
          <div className="flex items-start justify-between gap-2 mt-0.5">
            <p className="text-[15px] text-[#4b5563] line-clamp-2 leading-snug">
              {c.last_message ? <>{c.last_message.author && c.type === "group" && c.name === "Work" ? `${c.last_message.author.split(" ")[0]}: ` : ""}{c.last_message.text}</> : <span className="italic">No messages yet</span>}
            </p>
            {unread && <span data-testid={`unread-${c.id}`} className="mt-0.5 h-[22px] min-w-[22px] px-1.5 rounded-full bg-[#e5484d] text-white text-[12.5px] font-bold tnum flex items-center justify-center shrink-0">{c.unread > 99 ? "99+" : c.unread}</span>}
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
    <div className="max-w-[560px] mx-auto pb-safe" data-testid="chats-page">
      <div className="px-4 pt-3.5 flex items-center justify-between gap-3" data-testid="brand-bar">
        <div className="flex items-center min-w-0">
          <h1 className="text-[30px] leading-none font-extrabold tracking-tight text-[#111b21]" data-testid="chats-heading">{showArchived ? "Archived" : "Chats"}</h1>
          <span className="mx-2.5 h-8 w-px bg-[#d9dce0] shrink-0" />
          <img src="/img/hdeb-logo.png" alt="" className="h-8 w-auto shrink-0" data-testid="brand-logo" />
          <span className="ml-1.5 min-w-0 leading-tight">
            <span className="block text-[18px] font-bold text-[#20173F] tracking-[-0.3px]">YardApp</span>
            <span className="block text-[10.5px] text-[#20173F]/80 whitespace-nowrap">Henry de Bromhead Racing</span>
          </span>
        </div>
        <button aria-label="New chat" data-testid="chats-new-btn" onClick={() => setNewOpen(true)} className="h-11 w-11 shrink-0 rounded-full bg-[#1f8a44] text-white flex items-center justify-center hover:bg-[#187238]"><Plus className="h-6 w-6" /></button>
      </div>
      <div className="px-4 mt-4">
        <div className="relative">
          <Search className="absolute left-4 top-1/2 -translate-y-1/2 h-5 w-5 text-[#6b7280]" />
          <input value={q} onChange={(e) => { setQ(e.target.value); setAskOpen(!!e.target.value); }} onFocus={() => q && setAskOpen(true)}
            placeholder="Ask YardApp or Search" aria-label="Ask YardApp or Search" data-testid="ask-search-input"
            className="w-full h-12 rounded-full bg-[#f1f3f4] pl-12 pr-10 text-[16px] placeholder:text-[#6b7280] focus:outline-none focus:ring-2 focus:ring-[#1f8a44]/30" />
          {q && <button aria-label="Clear" onClick={() => { setQ(""); setAskOpen(false); }} className="absolute right-3 top-1/2 -translate-y-1/2" data-testid="ask-clear-btn"><X className="h-5 w-5 text-[#6b7280]" /></button>}
        </div>
      </div>
      {askOpen ? <AskPanel q={q} setQ={setQ} /> : (
        <>
          <div className="flex gap-2 px-4 mt-4 overflow-x-auto ya-scroll" role="tablist">
            {chips.map(([k, l]) => (
              <button key={k} role="tab" aria-selected={filter === k} onClick={() => setFilter(k)} data-testid={`chip-${k}`}
                className={`h-9 px-4 rounded-full text-[15px] font-medium whitespace-nowrap transition-colors ${filter === k ? "bg-[#d9f2e1] text-[#0e5226]" : "border border-[#e5e7eb] text-[#111827] hover:bg-[#f7f7f8]"}`}>{l}</button>
            ))}
          </div>
          <button onClick={() => setShowArchived(!showArchived)} data-testid="archived-row" className="w-full flex items-center gap-6 px-7 py-4 border-b border-[#eeeff1] hover:bg-[#fafafa]">
            <Archive className="h-5 w-5 text-[#4b5563]" />
            <span className="text-[17px] font-semibold text-[#6b7280] flex-1 text-left">{showArchived ? "Back to chats" : "Archived"}</span>
            {!showArchived && archived.length > 0 && <span className="text-sm text-[#6b7280]">{archived.length}</span>}
          </button>
          {!data && <ErrorNote error={error} />}
          {loading && !data ? <Spinner /> : shown.map((c) => <ChatRow key={c.id} c={c} onHold={setHeld} />)}
          {held && <RowSheet c={held} onFlag={onFlag} onClose={() => setHeld(null)} />}
          {!loading && !shown.length && <p className="p-8 text-center text-sm text-[#6b7280]">No chats here.</p>}
          <p className="px-4 pt-4 text-[11px] text-[#9ca3af] flex items-center gap-1"><Users className="h-3 w-3" /> Only groups you belong to are shown. <Star className="h-3 w-3 ml-1" /> Hold a chat to pin, favourite, mute or archive.</p>
        </>
      )}
      <NewChat open={newOpen} onClose={() => setNewOpen(false)} />
    </div>
    </>
  );
}
