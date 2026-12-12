import { useState } from "react";
import { Link } from "react-router-dom";
import { Search, Plus } from "lucide-react";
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
  const { data, error, loading, reload } = useFetch(`/horses?q=${encodeURIComponent(q)}&barn=${barn}&status=${status}`, [q, barn, status]);
  return (
    <div className="max-w-[720px] mx-auto pb-safe" data-testid="horses-page">
      <div className="px-4 pt-6 flex items-center justify-between">
        <h1 className="text-4xl font-extrabold tracking-tight">Horses</h1>
        {can(me, "horses.manage") && <button aria-label="Add horse" onClick={() => setAdd(true)} className="h-11 w-11 rounded-full bg-[#1f8a44] text-white flex items-center justify-center" data-testid="add-horse-btn"><Plus className="h-6 w-6" /></button>}
      </div>
      <div className="px-4 mt-4 relative">
        <Search className="absolute left-8 top-1/2 -translate-y-1/2 h-5 w-5 text-[#6b7280]" />
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Name, alias or stable name" className="w-full h-12 rounded-full bg-[#f1f3f4] pl-12 pr-4" data-testid="horse-search-input" aria-label="Search horses" />
      </div>
      <div className="flex gap-2 px-4 mt-3 overflow-x-auto ya-scroll">
        {["", "A", "B", "C", "D"].map((b) => <button key={b} onClick={() => setBarn(b)} data-testid={`horse-barn-${b || "all"}`} className={`h-9 px-4 shrink-0 whitespace-nowrap rounded-full text-sm ${barn === b ? "bg-[#d9f2e1] text-[#0e5226]" : "border"}`}>{b ? `Barn ${b}` : "All barns"}</button>)}
        <select value={status} onChange={(e) => setStatus(e.target.value)} className="h-9 rounded-full border px-3 text-sm" data-testid="horse-status-filter"><option value="active">Active</option><option value="departed">Departed</option><option value="archived">Archived</option><option value="all">All</option></select>
      </div>
      <p className="px-4 mt-2 text-xs text-[#6b7280]">{data ? `${data.length} horses in your scope` : ""}</p>
      <ErrorNote error={error} />
      {loading && !data ? <Spinner /> : <div className="mt-1">{(data || []).map((h) => (
        <Link key={h.id} to={`/horses/${h.id}`} className="flex items-center gap-3 px-4 py-3 border-b border-[#f1f1f1] hover:bg-[#fafafa]" data-testid={`horse-row-${h.id}`}>
          <div className="h-10 w-10 rounded-full bg-[#e8f5ec] text-[#0a3b1e] font-bold flex items-center justify-center text-sm">{h.barn_id}</div>
          <div className="flex-1 min-w-0"><p className="font-semibold truncate">{h.name}</p><p className="text-xs text-[#6b7280] truncate">{[h.sex, h.aliases?.join(", "), h.location?.label].filter(Boolean).join(" · ")}</p></div>
          {h.on_treatment && <Badge tone="amber">on treatment</Badge>}
          {h.location?.type !== "yard" && <Badge tone="blue">{h.location?.type}</Badge>}
        </Link>))}</div>}
      <AddHorse open={add} onClose={() => setAdd(false)} reload={reload} />
    </div>
  );
}
