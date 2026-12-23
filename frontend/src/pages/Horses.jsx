import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { Search, Plus, ChevronRight, ChevronDown } from "lucide-react";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { toast } from "sonner";
import { api, errMsg, useFetch } from "@/lib/api";
import { Badge, Spinner, ErrorNote, Btn, Field, inputCls } from "@/components/Shell";
import { useMe, can } from "@/App";

function AddHorse({ open, onClose, reload }) {
  const [f, setF] = useState({ name: "", unnamed_id: "", barn_id: "A", sex: "", aliases: "", external_yardman_id: "" });
  const save = async () => {
    try { await api.post("/horses", { ...f, aliases: f.aliases.split(";").map((s) => s.trim()).filter(Boolean) }); toast.success("Horse added"); onClose(); reload(); } catch (e) { toast.error(errMsg(e)); }
  };
  return (
    <Dialog open={open} onOpenChange={onClose}><DialogContent data-testid="add-horse-dialog"><DialogHeader><DialogTitle>Add horse (arrival)</DialogTitle></DialogHeader>
      {[["name", "Registered name"], ["unnamed_id", "Unnamed identifier (if unnamed)"], ["aliases", "Aliases (separate with ;)"], ["external_yardman_id", "Yardman ID (YM…) — unverified"], ["sex", "Sex"], ["barn_id", "Barn"]].map(([k, l]) => (
        <Field key={k} label={l}><input className={inputCls} value={f[k]} onChange={(e) => setF({ ...f, [k]: e.target.value })} data-testid={`add-horse-${k}`} /></Field>))}
      <Btn onClick={save} data-testid="add-horse-save">Save</Btn>
    </DialogContent></Dialog>
  );
}

export default function Horses() {
  const me = useMe();
  const [q, setQ] = useState("");
  const [barn, setBarn] = useState("");
  const [status, setStatus] = useState("active");
  const [add, setAdd] = useState(false);
  const { data: all, error, loading, reload } = useFetch(`/horses?barn=${barn}&status=${status}`, [barn, status]);
  // searched on the phone from the saved list: instant, works offline, and the list never empties while typing
  const data = useMemo(() => {
    const t = q.trim().toLowerCase();
    if (!all || !t) return all;
    return all.filter((h) => [h.name, h.stable_name, h.hri_name, ...(h.aliases || [])].some((x) => (x || "").toLowerCase().includes(t)));
  }, [all, q]);
  return (
    <div className="max-w-[560px] mx-auto pb-safe bg-[#f8f7f2] min-h-[calc(100dvh-var(--sat))]" data-testid="horses-page">
      <div className="sticky top-[var(--sat)] z-30 bg-[#1f3a2e] px-4 pt-3 pb-4 text-white" data-testid="horses-header">
        <div className="flex items-center gap-2.5 min-w-0">
          <span className="h-10 w-10 rounded-[10px] bg-white flex items-center justify-center shrink-0"><img src="/img/hdeb-logo.png" alt="" className="h-7 w-auto" /></span>
          <span className="min-w-0 leading-tight"><span className="block text-[18px] font-bold tracking-[-0.3px]">YardApp</span><span className="block text-[11.5px] text-white/75 truncate">Henry de Bromhead Racing</span></span>
        </div>
        <div className="mt-3 flex items-center justify-between gap-3">
          <h1 className="text-[32px] leading-none font-extrabold tracking-tight">Horses</h1>
          {can(me, "horses.manage") && <button aria-label="Add horse" onClick={() => setAdd(true)} className="h-12 w-[140px] max-[360px]:w-[120px] shrink-0 rounded-[12px] bg-[#e4eae0] text-[#1f3a2e] flex items-center justify-center gap-1.5 text-[15px] font-semibold active:scale-[0.97] transition-transform" data-testid="add-horse-btn"><Plus className="h-5 w-5" strokeWidth={2.4} />Add horse</button>}
        </div>
        <div className="relative mt-3.5">
          <Search className="absolute left-3.5 top-1/2 -translate-y-1/2 h-5 w-5 text-[#56625a]" />
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Name, alias or stable name" className="w-full h-12 rounded-[12px] bg-white pl-11 pr-3 text-[16px] text-[#18261e] placeholder:text-[#56625a] focus:outline-none focus:ring-2 focus:ring-[#a9bfa8]" data-testid="horse-search-input" aria-label="Search horses" />
        </div>
      </div>
      <div className="flex gap-2 px-4 pt-3 overflow-x-auto ya-scroll">
        {["", "A", "B", "C", "D"].map((b) => <button key={b} onClick={() => setBarn(b)} data-testid={`horse-barn-${b || "all"}`}
          className={`h-10 px-3.5 shrink-0 whitespace-nowrap rounded-[10px] text-[14px] font-semibold border transition-colors ${barn === b ? "bg-[#e4eae0] border-[#cdd8c8] text-[#1f3a2e]" : "bg-white border-[#e2e4dc] text-[#18261e] active:bg-[#eef1ea]"}`}>{b ? `Barn ${b}` : "All barns"}</button>)}
      </div>
      <div className="flex items-center justify-between gap-3 px-4 mt-2.5">
        <p className="text-[13px] text-[#56625a] min-w-0 truncate" data-testid="horse-count">{data ? `${data.length} horses in your scope` : ""}</p>
        <span className="relative shrink-0">
          <select value={status} onChange={(e) => setStatus(e.target.value)} className="h-10 appearance-none rounded-[10px] border border-[#e2e4dc] bg-white pl-3.5 pr-9 text-[14px] font-semibold text-[#18261e]" data-testid="horse-status-filter"><option value="active">Active</option><option value="departed">Departed</option><option value="archived">Archived</option><option value="all">All</option></select>
          <ChevronDown className="pointer-events-none absolute right-2.5 top-1/2 -translate-y-1/2 h-4 w-4 text-[#56625a]" />
        </span>
      </div>
      <ErrorNote error={error} />
      {loading && !data ? <Spinner /> : <div className="mt-1.5">{(data || []).map((h) => (
        <Link key={h.id} to={`/horses/${h.id}`} className="flex items-center gap-3 pl-4 pr-3 py-3 border-b border-[#e7e8e1] active:bg-[#eef1ea] transition-colors" data-testid={`horse-row-${h.id}`}>
          <div className="flex-1 min-w-0"><p className="text-[17px] font-bold text-[#18261e] leading-snug break-words">{h.name}</p><p className="text-[14px] text-[#56625a] truncate">{[h.barn_id && `Barn ${h.barn_id}`, h.sex, h.aliases?.join(", "), h.location?.label].filter(Boolean).join(" · ")}</p></div>
          {h.on_treatment && <Badge tone="amber">on treatment</Badge>}
          {h.location?.type !== "yard" && <Badge tone="blue">{h.location?.type}</Badge>}
          <ChevronRight className="h-[18px] w-[18px] text-[#9aa39c] shrink-0" />
        </Link>))}</div>}
      <AddHorse open={add} onClose={() => setAdd(false)} reload={reload} />
    </div>
  );
}
