import { useEffect, useState } from "react";
import { Check, SmilePlus, X } from "lucide-react";
import { api, errMsg, fmtDT } from "@/lib/api";
import { toast } from "sonner";

export function Sheet({ title, onClose, children, testid }) {
  return (
    <div className="fixed inset-0 z-[70] bg-black/30 flex items-end sm:items-center justify-center ya-fade cursor-pointer" onClick={onClose} data-testid={testid}>
      <div className="cursor-default bg-white w-full sm:max-w-[420px] rounded-t-[18px] sm:rounded-[18px] max-h-[80dvh] overflow-y-auto pb-[max(env(safe-area-inset-bottom),12px)]" onClick={(e) => e.stopPropagation()}>
        <div className="flex items-center justify-between px-4 py-3 border-b border-black/[0.07]">
          <span className="text-[17px] font-semibold">{title}</span>
          <button onClick={onClose} aria-label="Close" data-testid={`${testid}-close`}><X className="h-5 w-5 text-[#54656f]" /></button>
        </div>
        {children}
      </div>
    </div>
  );
}

export function DeleteSheet({ ms, canEveryone, onDone, onClose, onOptimistic }) {
  const del = async (scope) => {
    onOptimistic?.(scope); onClose();  // gone from the chat the instant you tap; the server catches up behind it
    const rs = await Promise.allSettled(ms.map((m) => api.post(`/messages/${m.id}/delete`, { scope })));
    const bad = rs.find((r) => r.status === "rejected");
    if (bad) toast.error(errMsg(bad.reason));
    const n = rs.filter((r) => r.status === "fulfilled").flatMap((r) => Object.entries(r.value.data.withdrawn || {}))
      .filter(([k]) => !["operations", "events", "structured_entries"].includes(k)).reduce((a, [, v]) => a + v, 0);
    if (scope === "everyone" && n) toast.info(`Deleted — ${n} horse record${n > 1 ? "s" : ""} withdrawn`);
    onDone(scope, rs.map((r, i) => (r.status === "rejected" ? ms[i].id : null)).filter(Boolean));
  };
  const many = ms.length > 1;
  return (
    <Sheet title={many ? `Delete ${ms.length} messages?` : "Delete message?"} onClose={onClose} testid="delete-sheet">
      {canEveryone && <button onClick={() => del("everyone")} className="w-full text-left px-4 py-3.5 text-[17px] text-[#e5484d] border-b border-black/[0.07] touch-manipulation active:bg-black/[0.06]" data-testid="delete-everyone">Delete for everyone
        {ms.some((m) => m.kind === "structured" || m.analyse !== false) && <span className="block text-[13px] text-[#667781]">Any horse records YardApp took from {many ? "them" : "it"} are withdrawn too</span>}</button>}
      <button onClick={() => del("me")} className="w-full text-left px-4 py-3.5 text-[17px] text-[#e5484d] touch-manipulation active:bg-black/[0.06]" data-testid="delete-me">Delete for me</button>
    </Sheet>
  );
}

export function ForwardSheet({ m, currentId, onClose }) {
  const [chans, setChans] = useState([]);
  const [sel, setSel] = useState([]);
  useEffect(() => { api.get("/channels").then((r) => setChans(r.data.filter((c) => !c.archived))).catch(() => {}); }, []);
  const send = async () => {
    try { await api.post(`/messages/${m.id}/forward`, { channel_ids: sel }); toast.success(`Forwarded to ${sel.length} chat${sel.length > 1 ? "s" : ""}`); onClose(); }
    catch (e) { toast.error(errMsg(e)); }
  };
  return (
    <Sheet title="Forward to…" onClose={onClose} testid="forward-sheet">
      {chans.map((c) => {
        const on = sel.includes(c.id);
        return (
          <button key={c.id} onClick={() => setSel(on ? sel.filter((x) => x !== c.id) : sel.length < 5 ? [...sel, c.id] : sel)} className="w-full flex items-center gap-3 px-4 py-2.5 active:bg-black/5" data-testid={`forward-chat-${c.id}`}>
            <span className={`h-6 w-6 rounded-full border-2 flex items-center justify-center ${on ? "bg-[#25d366] border-[#25d366]" : "border-[#c4c9cc]"}`}>{on && <Check className="h-4 w-4 text-white" />}</span>
            <span className="text-[16px] flex-1 text-left truncate">{c.name}{c.id === currentId && <span className="text-[#667781]"> (this chat)</span>}</span>
          </button>
        );
      })}
      <div className="px-4 pt-3"><button disabled={!sel.length} onClick={send} className="w-full h-11 rounded-full bg-[#25d366] text-white font-semibold disabled:opacity-40" data-testid="forward-send">Forward{sel.length ? ` (${sel.length})` : ""}</button></div>
    </Sheet>
  );
}

export function InfoSheet({ m, onClose }) {
  const [d, setD] = useState(null);
  useEffect(() => { api.get(`/messages/${m.id}/info`).then((r) => setD(r.data)).catch((e) => toast.error(errMsg(e))); }, [m.id]);
  const List = ({ title, rows, read }) => (
    <div className="px-4 py-2"><p className="text-[13px] text-[#667781] uppercase tracking-wide mb-1">{title}</p>
      {rows.length ? rows.map((r) => <div key={r.user_id} className="flex justify-between py-1.5 text-[16px]"><span>{r.name}</span>{read && <span className="text-[13px] text-[#667781]">{fmtDT(r.read_at)}</span>}</div>)
        : <p className="text-[14px] text-[#667781] py-1">Nobody yet</p>}</div>
  );
  return (
    <Sheet title="Message info" onClose={onClose} testid="info-sheet">
      {!d ? <p className="p-4 text-[#667781]">Loading…</p> : <><List title="Read by" rows={d.read} read /><List title="Not read yet" rows={d.not_read} /></>}
    </Sheet>
  );
}

export function ReactionsSheet({ m, meId, nameOf, colour, onRemove, onAdd, onClose }) {
  const groups = Object.entries(m.reactions || {}).filter(([, u]) => u.length);
  const total = groups.reduce((a, [, u]) => a + u.length, 0);
  const [tab, setTab] = useState("all");
  const rows = groups.filter(([e]) => tab === "all" || tab === e).flatMap(([e, us]) => us.map((u) => ({ e, u })))
    .sort((a, b) => (b.u === meId) - (a.u === meId));
  const pill = (on) => `h-9 min-w-[72px] px-4 rounded-full border text-[16px] flex items-center justify-center gap-1.5 shrink-0 ${on ? "bg-[#d9fdd3] border-[#25d366]/60" : "bg-white border-[#d1d7db]"}`;
  return (
    <Sheet title={`${total} Reaction${total === 1 ? "" : "s"}`} onClose={onClose} testid="reactions-sheet">
      <div className="flex gap-2 px-4 pt-3 pb-2 overflow-x-auto">
        <button onClick={onAdd} className={pill(false)} aria-label="Add reaction" data-testid="reactions-add"><SmilePlus className="h-5 w-5 text-[#54656f]" /></button>
        {groups.length > 1 && <button onClick={() => setTab("all")} className={pill(tab === "all")} data-testid="reactions-tab-all"><span className="text-[15px]">All</span><span className="text-[15px] text-[#1f7a3d]">{total}</span></button>}
        {groups.map(([e, u]) => (
          <button key={e} onClick={() => setTab(e)} className={pill(groups.length === 1 || tab === e)} data-testid={`reactions-tab-${e}`}>{e}<span className="text-[15px] text-[#1f7a3d]">{u.length}</span></button>
        ))}
      </div>
      {rows.map(({ e, u }) => {
        const mine = u === meId, name = mine ? "You" : nameOf(u) || "Unknown";
        return (
          <button key={e + u} disabled={!mine} onClick={() => onRemove(e)} className="w-full flex items-center gap-3 px-4 py-2.5 text-left" data-testid={`reaction-row-${mine ? "me" : u}`}>
            <span className="h-11 w-11 rounded-full shrink-0 flex items-center justify-center text-white font-semibold" style={{ background: colour(mine ? nameOf(u) || "You" : name) }}>{(mine ? nameOf(u) || "Y" : name)[0]}</span>
            <span className="flex-1 min-w-0">
              <span className="block text-[17px] truncate">{name}</span>
              {mine && <span className="block text-[14px] text-[#667781]">Tap to remove</span>}
            </span>
            <span className="text-[24px]">{e}</span>
          </button>
        );
      })}
    </Sheet>
  );
}
