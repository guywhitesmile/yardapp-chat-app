import { useState, useEffect } from "react";
import { useSearchParams } from "react-router-dom";
import { Plus, AlertTriangle } from "lucide-react";
import { Sheet, SheetContent, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { toast } from "sonner";
import { api, errMsg, useFetch, fmtDT, dublinLocalToIso, isoToDublinLocal } from "@/lib/api";
import { Badge, Btn, Spinner, ErrorNote, Field, inputCls, Empty } from "@/components/Shell";
import { useMe, can } from "@/App";

const TABS = ["today", "upcoming", "overdue", "blocked", "unscheduled", "completed"];
const PR = { urgent: "red", high: "amber", normal: "grey", low: "grey" };

const PAST = { acknowledge: "acknowledged", start: "started", complete: "completed", block: "marked blocked", cancel: "cancelled", reassign: "reassigned", assign: "assigned", reopen: "reopened", request_reassignment: "— reassignment requested" };

export function TaskCard({ t, onOpen }) {
  return (
    <button onClick={() => onOpen(t.id)} className="w-full text-left rounded-2xl border border-[#e5e7eb] p-3 hover:border-[#1f8a44]/50 transition-colors ya-fade" data-testid={`task-card-${t.id}`}>
      <div className="flex items-center gap-2"><span className="font-semibold flex-1">{t.title}</span><Badge status={t.overdue ? "overdue" : t.status} /></div>
      <div className="text-xs text-[#6b7280] mt-1 flex flex-wrap gap-x-3">
        {t.horses?.length > 0 && <span>{t.horses.map((h) => h.name).join(", ")}</span>}
        <span>{t.due_at ? fmtDT(t.due_at) : "No time"}</span>
        <span>→ {t.assignee_name || "Unassigned (triage)"}</span>
        {t.priority !== "normal" && <Badge tone={PR[t.priority]}>{t.priority}</Badge>}
      </div>
    </button>
  );
}

function TaskSheet({ id, onClose, reload }) {
  const me = useMe();
  const { data: t, reload: r2, error } = useFetch(id ? `/tasks/${id}` : null, [id]);
  const { data: staff } = useFetch("/staff");
  const [reason, setReason] = useState("");
  const [due, setDue] = useState("");
  const [assignee, setAssignee] = useState("");
  useEffect(() => { if (t) setDue(isoToDublinLocal(t.due_at)); }, [t]);
  const act = async (action) => {
    try { await api.post(`/tasks/${id}/transition`, { action, reason, version: t.version, assignee_id: assignee || undefined }); toast.success(`Task ${PAST[action] || action}`); setReason(""); r2(); reload(); }
    catch (e) { toast.error(errMsg(e)); if (e?.response?.status === 409) r2(); }
  };
  const resched = async () => {
    try { await api.patch(`/tasks/${id}`, { due_at: dublinLocalToIso(due), version: t.version }); toast.success("Time changed — old reminders cancelled"); r2(); reload(); } catch (e) { toast.error(errMsg(e)); }
  };
  const mine = t && t.assignee_id === me.user_id;
  const adm = t && t.kind === "administration" && !can(me, "treat.authorise");
  return (
    <Sheet open={!!id} onOpenChange={onClose}>
      <SheetContent side="bottom" className="max-h-[90vh] overflow-y-auto rounded-t-3xl" data-testid="task-sheet">
        <ErrorNote error={error} />
        {!t ? <Spinner /> : <>
          <SheetHeader><SheetTitle className="text-left">{t.title}</SheetTitle></SheetHeader>
          <div className="space-y-3 mt-3 text-sm">
            <div className="flex flex-wrap gap-2"><Badge status={t.overdue ? "overdue" : t.status} testid="task-status" /><Badge tone={PR[t.priority]}>{t.priority}</Badge>{t.kind !== "general" && <Badge tone="blue">{t.kind}</Badge>}</div>
            <p>Due: <b>{fmtDT(t.due_at)}</b> · Requested by {t.requester_name} · Assignee <b>{t.assignee_name || "none — manager triage"}</b></p>
            {t.routing?.reason && <p className="text-xs text-[#6b7280]">Routing: {t.routing.reason}</p>}
            {t.horses?.length > 0 && <p>Horses: {t.horses.map((h) => h.name).join(", ")}</p>}
            {t.instructions && <p className="bg-[#f9fafb] rounded-xl p-2">{t.instructions}</p>}
            {t.blocked_reason && <p className="text-[#991b1b]">Blocked: {t.blocked_reason}</p>}
            {t.kind === "administration" && <p className="text-xs text-[#92400e] flex gap-1"><AlertTriangle className="h-4 w-4" />Record the actual dose, route and time in Treatments.</p>}
            <input className={inputCls} placeholder="Reason / note (required to block, cancel or request reassignment)" value={reason} onChange={(e) => setReason(e.target.value)} data-testid="task-reason-input" />
            <div className="flex flex-wrap gap-2">
              {t.status === "assigned" && mine && <Btn onClick={() => act("acknowledge")} data-testid="task-ack-btn">Acknowledge</Btn>}
              {["assigned", "acknowledged", "blocked"].includes(t.status) && <Btn variant="ghost" onClick={() => act("start")} data-testid="task-start-btn">Start</Btn>}
              {["assigned", "acknowledged", "in_progress"].includes(t.status) && t.kind !== "administration" && <Btn onClick={() => act("complete")} data-testid="task-complete-btn">Complete</Btn>}
              {["assigned", "acknowledged", "in_progress"].includes(t.status) && <Btn variant="danger" onClick={() => act("block")} data-testid="task-block-btn">Blocked</Btn>}
              {["assigned", "acknowledged", "in_progress"].includes(t.status) && mine && <Btn variant="outline" onClick={() => act("request_reassignment")} data-testid="task-request-reassign-btn">Request reassignment</Btn>}
              {!["completed", "cancelled"].includes(t.status) && !adm && <Btn variant="outline" onClick={() => act("cancel")} data-testid="task-cancel-btn">Cancel task</Btn>}
              {["completed", "cancelled"].includes(t.status) && can(me, "tasks.manage_all") && <Btn variant="outline" onClick={() => act("reopen")} data-testid="task-reopen-btn">Reopen</Btn>}
            </div>
            {!["completed", "cancelled"].includes(t.status) && !adm && <>
              <div className="flex gap-2 items-end">
                <Field label="Change time (Dublin)"><input type="datetime-local" className={inputCls} value={due} onChange={(e) => setDue(e.target.value)} data-testid="task-due-input" /></Field>
                <Btn variant="ghost" onClick={resched} data-testid="task-reschedule-btn">Move</Btn>
              </div>
              <div className="flex gap-2 items-end">
                <Field label="Assign / reassign / delegate"><select className={inputCls} value={assignee} onChange={(e) => setAssignee(e.target.value)} data-testid="task-assignee-select">
                  <option value="">Choose person</option>{(staff || []).map((s) => <option key={s.user_id} value={s.user_id}>{s.name}</option>)}</select></Field>
                <Btn variant="ghost" disabled={!assignee} onClick={() => act(t.status === "proposed" ? "assign" : "reassign")} data-testid="task-assign-btn">Assign</Btn>
              </div>
            </>}
            <h3 className="font-bold pt-2">History</h3>
            <ol className="space-y-1 text-xs" data-testid="task-history">{t.history.map((h, i) => <li key={i}>{fmtDT(h.at)} — {h.actor_name}: {h.from || "·"} → {h.to} {h.reason && `(${h.reason})`}</li>)}</ol>
            <h3 className="font-bold pt-2">Reminders & notifications</h3>
            <ul className="text-xs space-y-0.5" data-testid="task-jobs">{t.jobs.map((j, i) => <li key={i}>{j.type.replace("task_", "")} {fmtDT(j.run_at)} — <b>{j.status}</b></li>)}
              {t.notifications.map((n, i) => <li key={`n${i}`}>{n.title} · push: {n.push_status}{n.opened_at ? " · opened" : ""}</li>)}</ul>
          </div>
        </>}
      </SheetContent>
    </Sheet>
  );
}

function NewTask({ open, onClose, reload }) {
  const { data: staff } = useFetch(open ? "/staff" : null, [open]);
  const { data: horses } = useFetch(open ? "/horses" : null, [open]);
  const [f, setF] = useState({ title: "", horse_ids: [], due: "", assignee_id: "", priority: "normal", personal: false, individual_per_horse: false, recur: "", instructions: "" });
  const save = async () => {
    try {
      const body = { ...f, due_at: f.due ? dublinLocalToIso(f.due) : null, assignee_id: f.assignee_id || null };
      if (f.recur && f.due) body.recurrence = { freq: f.recur, start_date: f.due.slice(0, 10), time_local: f.due.slice(11, 16), interval: 1 };
      await api.post("/tasks", body); toast.success("Task created"); onClose(); reload();
    } catch (e) { toast.error(errMsg(e)); }
  };
  return (
    <Sheet open={open} onOpenChange={onClose}>
      <SheetContent side="bottom" className="max-h-[90vh] overflow-y-auto rounded-t-3xl" data-testid="new-task-sheet">
        <SheetHeader><SheetTitle>New task / reminder</SheetTitle></SheetHeader>
        <div className="space-y-3 mt-3">
          <Field label="What"><input className={inputCls} value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} data-testid="new-task-title" /></Field>
          <Field label="Instructions"><input className={inputCls} value={f.instructions} onChange={(e) => setF({ ...f, instructions: e.target.value })} /></Field>
          <Field label="Horses (optional, multi-select)"><select multiple className={`${inputCls} h-28`} value={f.horse_ids} data-testid="new-task-horses"
            onChange={(e) => setF({ ...f, horse_ids: [...e.target.selectedOptions].map((o) => o.value) })}>{(horses || []).map((h) => <option key={h.id} value={h.id}>{h.name}</option>)}</select></Field>
          <label className="text-sm flex gap-2"><input type="checkbox" checked={f.individual_per_horse} onChange={(e) => setF({ ...f, individual_per_horse: e.target.checked })} />One task per horse</label>
          <Field label="Due (Dublin time)"><input type="datetime-local" className={inputCls} value={f.due} onChange={(e) => setF({ ...f, due: e.target.value })} data-testid="new-task-due" /></Field>
          <Field label="Assignee (blank = barn/shift allocation)"><select className={inputCls} value={f.assignee_id} onChange={(e) => setF({ ...f, assignee_id: e.target.value })} data-testid="new-task-assignee">
            <option value="">Auto from allocation</option>{(staff || []).map((s) => <option key={s.user_id} value={s.user_id}>{s.name}</option>)}</select></Field>
          <div className="grid grid-cols-2 gap-2">
            <Field label="Priority"><select className={inputCls} value={f.priority} onChange={(e) => setF({ ...f, priority: e.target.value })}>{["low", "normal", "high", "urgent"].map((p) => <option key={p}>{p}</option>)}</select></Field>
            <Field label="Repeat"><select className={inputCls} value={f.recur} onChange={(e) => setF({ ...f, recur: e.target.value })} data-testid="new-task-recur"><option value="">Never</option><option value="daily">Daily</option><option value="weekly">Weekly</option></select></Field>
          </div>
          <label className="text-sm flex gap-2"><input type="checkbox" checked={f.personal} onChange={(e) => setF({ ...f, personal: e.target.checked })} data-testid="new-task-personal" />Personal reminder (only me, not in shared diary)</label>
          <Btn onClick={save} disabled={!f.title} data-testid="new-task-save">Create</Btn>
        </div>
      </SheetContent>
    </Sheet>
  );
}

export default function Tasks() {
  const me = useMe();
  const [sp, setSp] = useSearchParams();
  const [scope, setScope] = useState("mine");
  const [tab, setTab] = useState("today");
  const [open, setOpen] = useState(sp.get("task"));
  const [newOpen, setNewOpen] = useState(false);
  const { data, error, loading, reload, syncedAt } = useFetch(`/tasks?scope=${scope}`, [scope]);
  const wl = useFetch(can(me, "tasks.manage_all") && scope === "team" ? "/tasks/workload" : null, [scope]);
  useEffect(() => { setOpen(sp.get("task")); }, [sp]);
  const scopes = [["mine", "My tasks"], ["issued", "Issued by me"], ...(can(me, "tasks.manage_all") ? [["team", "Team"], ["triage", "Triage"]] : [])];
  const list = scope === "triage" ? Object.values(data || {}).flat() : data?.[tab] || [];
  return (
    <div className="max-w-[720px] mx-auto pb-safe" data-testid="tasks-page">
      <div className="px-4 pt-6 flex items-center justify-between">
        <h1 className="text-4xl font-extrabold tracking-tight">Tasks</h1>
        <button onClick={() => setNewOpen(true)} aria-label="New task" className="h-11 w-11 rounded-full bg-[#1f8a44] text-white flex items-center justify-center" data-testid="new-task-btn"><Plus className="h-6 w-6" /></button>
      </div>
      <p className="px-4 text-[11px] text-[#6b7280]">Last synced {syncedAt ? syncedAt.toLocaleTimeString("en-IE") : "—"}{error ? " · showing cached data" : ""}</p>
      <div className="flex gap-2 px-4 mt-3 overflow-x-auto ya-scroll">{scopes.map(([k, l]) => <button key={k} onClick={() => setScope(k)} data-testid={`task-scope-${k}`}
        className={`h-9 px-4 rounded-full text-sm font-medium whitespace-nowrap ${scope === k ? "bg-[#d9f2e1] text-[#0e5226]" : "border border-[#e5e7eb]"}`}>{l}</button>)}</div>
      {scope !== "triage" && <div className="flex gap-1 px-4 mt-3 overflow-x-auto ya-scroll border-b border-[#f1f1f1]">{TABS.map((k) => <button key={k} onClick={() => setTab(k)} data-testid={`task-tab-${k}`}
        className={`px-3 py-2 text-sm font-semibold capitalize whitespace-nowrap border-b-2 ${tab === k ? "border-[#1f8a44] text-[#111827]" : "border-transparent text-[#6b7280]"}`}>{k} {data?.[k]?.length ? `(${data[k].length})` : ""}</button>)}</div>}
      {wl.data && <div className="px-4 pt-3 grid grid-cols-2 gap-2" data-testid="team-workload">{wl.data.map((w) => <div key={w.user_id || "none"} className="rounded-xl bg-[#f9fafb] p-2 text-sm"><b>{w.name}</b><br />{w.open} open · <span className={w.overdue ? "text-[#dc2626]" : ""}>{w.overdue} overdue</span></div>)}</div>}
      <ErrorNote error={error && (!data || !list.length) ? error : null} />
      <div className="px-4 py-3 space-y-2">{loading && !data ? <Spinner /> : list.length ? list.map((t) => <TaskCard key={t.id} t={t} onOpen={(i) => setSp({ task: i })} />) : <Empty>Nothing here.</Empty>}</div>
      <TaskSheet id={open} onClose={() => setSp({})} reload={reload} />
      <NewTask open={newOpen} onClose={() => setNewOpen(false)} reload={reload} />
    </div>
  );
}
