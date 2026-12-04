import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { MoreHorizontal, Camera, Plus, Search, Archive, ShieldCheck, Pin, Star, Users, X } from "lucide-react";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { toast } from "sonner";
import { api, useFetch, fmtTime, errMsg } from "@/lib/api";
import { Logo, Spinner, ErrorNote, Btn, inputCls } from "@/components/Shell";
import AskPanel from "@/components/AskPanel";

const Avatar = ({ c }) => c.photo ? (
  <img src={c.photo} alt="" className="h-[52px] w-[52px] rounded-full object-cover shrink-0" />
) : (
  <div className="h-[52px] w-[52px] rounded-full bg-[#f1f3f4] flex items-center justify-center shrink-0">
    {c.icon === "shield" ? <ShieldCheck className="h-6 w-6 text-[#374151]" /> : <span className="font-bold text-[#0a3b1e]">{(c.name || "?").slice(0, 2).toUpperCase()}</span>}
  </div>
);

function ChatRow({ c, onFlag }) {
  const unread = c.unread > 0;
  return (
    <div className="flex items-center gap-3 pl-4 group ya-fade">
      <Link to={`/chat/${c.id}`} className="flex items-center gap-3 flex-1 min-w-0" data-testid={`chat-row-${c.name.replace(/\W+/g, "-").toLowerCase()}`}>
        <Avatar c={c} />
        <div className="flex-1 min-w-0 py-3 pr-4 border-b border-[#eeeff1]">
          <div className="flex items-baseline justify-between gap-2">
            <span className="font-bold text-[17px] truncate flex items-center gap-1">{c.name}{c.pinned && <Pin className="h-3.5 w-3.5 text-[#9ca3af]" />}</span>
            <span className={`text-[13px] tnum shrink-0 ${unread ? "text-[#1f8a44] font-semibold" : "text-[#6b7280]"}`}>{fmtTime(c.last_message?.created_at)}</span>
          </div>
          <div className="flex items-center justify-between gap-2 mt-0.5">
            <p className="text-[15px] text-[#4b5563] line-clamp-2 leading-snug">
              {c.last_message ? <>{c.last_message.author && c.type === "group" && c.name === "Work" ? `${c.last_message.author.split(" ")[0]}: ` : ""}{c.last_message.text}</> : <span className="italic">No messages yet</span>}
            </p>
            {unread && <span data-testid={`unread-${c.id}`} className="h-6 min-w-6 px-1.5 rounded-full bg-[#1f8a44] text-white text-xs font-bold flex items-center justify-center shrink-0">{c.unread}</span>}
          </div>
        </div>
      </Link>
      <DropdownMenu>
        <DropdownMenuTrigger className="mr-2 h-8 w-6 text-[#9ca3af] opacity-40 group-hover:opacity-100 focus:opacity-100" aria-label={`Options for ${c.name}`} data-testid={`chat-options-${c.id}`}>⋮</DropdownMenuTrigger>
        <DropdownMenuContent>
          <DropdownMenuItem onClick={() => onFlag(c, { pinned: !c.pinned })}>{c.pinned ? "Unpin" : "Pin"}</DropdownMenuItem>
          <DropdownMenuItem onClick={() => onFlag(c, { favorite: !c.favorite })}>{c.favorite ? "Remove favourite" : "Favourite"}</DropdownMenuItem>
          <DropdownMenuItem onClick={() => onFlag(c, { archived: !c.archived })}>{c.archived ? "Unarchive" : "Archive"}</DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>
    </div>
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
    <div className="max-w-[560px] mx-auto pb-safe" data-testid="chats-page">
      <div className="px-4 pt-[max(env(safe-area-inset-top),14px)] flex items-center justify-between">
        <DropdownMenu>
          <DropdownMenuTrigger aria-label="More" data-testid="chats-more-btn" className="h-11 w-11 rounded-full border border-[#e5e7eb] flex items-center justify-center hover:bg-[#f7f7f8]"><MoreHorizontal className="h-5 w-5" /></DropdownMenuTrigger>
          <DropdownMenuContent align="start">
            <DropdownMenuItem onClick={() => setNewOpen(true)}>New group / message</DropdownMenuItem>
            <DropdownMenuItem onClick={() => setShowArchived(true)}>Archived chats</DropdownMenuItem>
            <DropdownMenuItem onClick={() => api.post("/notifications/read-all").then(reload)} data-testid="chats-mark-read-item">Mark notifications read</DropdownMenuItem>
            <DropdownMenuItem onClick={() => nav("/you")}>Modules & settings</DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>
        <Logo small />
        <div className="flex gap-2">
          <button aria-label="Camera — photo of list or whiteboard" data-testid="chats-camera-btn" onClick={() => { const w = chans.find((c) => c.name === "Work"); if (w) nav(`/chat/${w.id}?camera=1`); }}
            className="h-11 w-11 rounded-full border border-[#e5e7eb] flex items-center justify-center hover:bg-[#f7f7f8]"><Camera className="h-5 w-5" /></button>
          <button aria-label="New chat" data-testid="chats-new-btn" onClick={() => setNewOpen(true)} className="h-11 w-11 rounded-full bg-[#1f8a44] text-white flex items-center justify-center hover:bg-[#187238]"><Plus className="h-6 w-6" /></button>
        </div>
      </div>
      <h1 className="px-4 mt-4 text-4xl sm:text-5xl font-extrabold tracking-tight" data-testid="chats-heading">{showArchived ? "Archived" : "Chats"}</h1>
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
          <ErrorNote error={error} />
          {loading && !data ? <Spinner /> : shown.map((c) => <ChatRow key={c.id} c={c} onFlag={onFlag} />)}
          {!loading && !shown.length && <p className="p-8 text-center text-sm text-[#6b7280]">No chats here.</p>}
          <p className="px-4 pt-4 text-[11px] text-[#9ca3af] flex items-center gap-1"><Users className="h-3 w-3" /> Only groups you belong to are shown. <Star className="h-3 w-3 ml-1" /> Long-press options via keyboard menu.</p>
        </>
      )}
      <NewChat open={newOpen} onClose={() => setNewOpen(false)} />
    </div>
  );
}
