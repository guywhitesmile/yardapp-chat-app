import { useEffect, useState } from "react";
import { Check, X } from "lucide-react";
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

export function DeleteSheet({ m, canEveryone, onDone, onClose }) {
  const del = async (scope) => {
    try {
      const r = await api.post(`/messages/${m.id}/delete`, { scope });
      const n = Object.entries(r.data.withdrawn || {}).filter(([k]) => !["operations", "events", "structured_entries"].includes(k)).reduce((a, [, v]) => a + v, 0);
      if (scope === "everyone" && n) toast.info(`Message deleted — ${n} horse record${n > 1 ? "s" : ""} from it withdrawn`);
      onClose(); onDone();
    } catch (e) { toast.error(errMsg(e)); }
  };
  return (
    <Sheet title="Delete message?" onClose={onClose} testid="delete-sheet">
      {canEveryone && <button onClick={() => del("everyone")} className="w-full text-left px-4 py-3.5 text-[17px] text-[#e5484d] border-b border-black/[0.07]" data-testid="delete-everyone">Delete for everyone
        {(m.kind === "structured" || m.analyse !== false) && <span className="block text-[13px] text-[#667781]">Any horse records YardApp took from it are withdrawn too</span>}</button>}
      <button onClick={() => del("me")} className="w-full text-left px-4 py-3.5 text-[17px] text-[#e5484d]" data-testid="delete-me">Delete for me</button>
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
