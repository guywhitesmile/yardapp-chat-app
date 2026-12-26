import { useState } from "react";
import { MoreHorizontal } from "lucide-react";
import { toast } from "sonner";
import { api, errMsg, todayDublin } from "@/lib/api";
import { shortDate } from "@/components/v3";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";

const LABEL = { reschedule: "Reschedule", cancel: "Cancel request", not_done: "Record not completed", reopen: "Correct the completion", results_pending: "Results pending" };
const ASK = { reschedule: "Why is it moving?", cancel: "Why is it cancelled?", not_done: "Why wasn't it done?", reopen: "What was wrong with the completion?" };

// one line saying what happened to this work: moved here / moved away / cancelled / not done, by whom and why
export function OutcomeNote({ r, testid }) {
  const end = r.last_outcome && ["cancel", "not_done"].includes(r.last_outcome.action) && ["cancelled", "confirmed_not_done"].includes(r.state);
  // the latest final outcome comes first on the day it applies to; the earlier move stays visible underneath
  const by = (e) => (e.by_as ? ` by ${e.by_as}` : "");
  const t = end ? `${r.last_outcome.action === "cancel" ? "Cancelled" : "Not done"}${by(r.last_outcome)} · ${r.last_outcome.reason} · ${r.last_outcome.by_name || ""}`
    : r.moved_to ? `Rescheduled${by(r.moved_to)} to ${shortDate(r.moved_to.to_date)} · ${r.moved_to.reason} · ${r.moved_to.by_name || ""}`
    : r.moved_from ? `Moved from ${shortDate(r.moved_from.from_date)}${by(r.moved_from)} · ${r.moved_from.reason}` : null;
  const sub = end && r.moved_from ? `Moved from ${shortDate(r.moved_from.from_date)} · ${r.moved_from.reason}` : null;
  return t ? <>
    <span className={`block text-[12.5px] font-semibold ${end ? "text-[#B42318]" : r.moved_to ? "text-[#1d4ed8]" : "text-[#56625a]"}`} data-testid={testid}>{t}</span>
    {sub && <span className="block text-[12px] text-[#8a948c]" data-testid={`${testid}-history`}>{sub}</span>}
  </> : null;
}

function Form({ act, r, date, onDone, onClose }) {
  const [reason, setReason] = useState("");
  const [day, setDay] = useState("");
  const [horses, setHorses] = useState(r.horse_ids || []);
  const [busy, setBusy] = useState(false);
  const multi = (r.horse_ids || []).length > 1;
  const go = async () => {
    setBusy(true);
    try {
      await api.post(`/portal/outcome/${r.op_id}`, { action: act, reason, new_date: act === "reschedule" ? day : null, horse_ids: horses, expected_version: r.version ?? null });
      toast.success(LABEL[act] + " saved");
      onDone(); onClose();
    } catch (e) { toast.error(errMsg(e)); }
    setBusy(false);
  };
  return (
    <div className="space-y-3">
      {act === "reschedule" && <label className="block text-[14px] font-semibold">New date
        <input type="date" min={todayDublin()} value={day} onChange={(e) => setDay(e.target.value)} className="mt-1 w-full h-11 rounded-[10px] border border-[#cfd8cc] px-2.5 text-[16px]" data-testid="outcome-date" /></label>}
      {multi && <div data-testid="outcome-horses"><p className="text-[14px] font-semibold mb-1">Which horses?</p>
        {r.horse_ids.map((h, i) => (
          <label key={h} className="flex items-center gap-2 py-1 text-[15px]"><input type="checkbox" checked={horses.includes(h)} onChange={(e) => setHorses(e.target.checked ? [...horses, h] : horses.filter((x) => x !== h))} data-testid={`outcome-horse-${h}`} />{r.horses?.[i] || h}</label>))}</div>}
      <label className="block text-[14px] font-semibold">{ASK[act]}
        <textarea value={reason} onChange={(e) => setReason(e.target.value)} rows={2} className="mt-1 w-full rounded-[10px] border border-[#cfd8cc] px-2.5 py-2 text-[16px]" data-testid="outcome-reason" /></label>
      <button type="button" onClick={go} disabled={busy || reason.trim().length < 3 || !horses.length || (act === "reschedule" && !day)}
        className="w-full h-11 rounded-full bg-[#1f3a2e] text-white font-semibold disabled:opacity-40" data-testid="outcome-save">Save</button>
      {date < todayDublin() && <p className="text-[12px] text-[#8a948c]">Recorded now, against the work's own day ({shortDate(date)})</p>}
    </div>
  );
}

// small three-dot menu beside a piece of work; the normal one-tap completion stays where it is
export function OutcomeMenu({ r, date, onDone, onPending, testid }) {
  const [act, setAct] = useState(null);
  const opts = (r.options || []).filter((o) => o !== "results_pending" || onPending);
  if (!opts.length) return null;
  return (
    <>
      <DropdownMenu>
        <DropdownMenuTrigger onClick={(e) => e.stopPropagation()} className="h-9 w-9 rounded-full grid place-items-center text-[#6b746d] active:bg-[#eef1ea] shrink-0" aria-label="More options" data-testid={`${testid}-menu`}>
          <MoreHorizontal className="h-5 w-5" /></DropdownMenuTrigger>
        <DropdownMenuContent align="end">
          {opts.map((o) => <DropdownMenuItem key={o} onClick={(e) => { e.stopPropagation(); o === "results_pending" ? onPending() : setAct(o); }} data-testid={`${testid}-opt-${o}`}>{o === "reopen" && ["cancelled", "confirmed_not_done"].includes(r.state) ? "Undo cancel / reopen" : LABEL[o]}</DropdownMenuItem>)}
        </DropdownMenuContent>
      </DropdownMenu>
      <Dialog open={!!act} onOpenChange={(v) => !v && setAct(null)}>
        <DialogContent className="max-w-[420px]" onClick={(e) => e.stopPropagation()} data-testid="outcome-dialog">
          <DialogHeader><DialogTitle>{LABEL[act]} · {(r.horses || []).filter(Boolean).join(", ")}</DialogTitle></DialogHeader>
          {act && <Form act={act} r={r} date={date} onDone={onDone} onClose={() => setAct(null)} />}
        </DialogContent>
      </Dialog>
    </>
  );
}
