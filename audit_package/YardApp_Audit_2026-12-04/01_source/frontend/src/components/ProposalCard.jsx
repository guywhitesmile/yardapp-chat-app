import { useState } from "react";
import { Sparkles, AlertTriangle, Check, X, RotateCcw, Loader2 } from "lucide-react";
import { toast } from "sonner";
import { api, errMsg } from "@/lib/api";
import { Badge, Btn, inputCls } from "@/components/Shell";

const LABEL = { task: "Task", task_update: "Change task time", task_cancel: "Cancel task", instruction: "Instruction (for the record)", instruction_update: "Change to instruction",
  instruction_cancel: "Cancel instruction", activity_completed: "Completed work", treatment_instruction: "Treatment instruction", administration: "Administration",
  measurement: "Reading", observation: "Observation", service_request: "Service request", service_completed: "Service completed", movement: "Movement (planned)",
  exercise_plan: "Exercise plan", feed_change: "Feed change", equipment_request: "Equipment request", note: "Note" };
const EDITABLE = { task: ["title", "due_local", "priority"], task_update: ["new_due_local"], instruction: ["title", "due_local"], instruction_update: ["new_due_local"],
  instruction_cancel: [], activity_completed: ["title", "occurred_local"], treatment_instruction: ["product", "dose", "unit", "route", "frequency", "start_date", "end_date"],
  measurement: ["measure_type", "value", "value_unit"], service_request: ["service", "due_local"], service_completed: ["service"], observation: ["title"], note: ["title"],
  exercise_plan: ["title", "due_local"], feed_change: ["title"], equipment_request: ["title"], movement: ["title", "due_local"] };

const OPEN = ["pending", "needs_clarification", "needs_verification"];

function Item({ it, st, set, staff }) {
  const editable = EDITABLE[it.type] ?? ["title"];
  const done = !OPEN.includes(it.status);
  return (
    <div className={`rounded-xl border p-3 space-y-2 ${done ? "opacity-70" : ""} ${it.missing.length || it.flags.length ? "border-[#fcd34d]" : "border-[#e5e7eb]"} bg-white`} data-testid={`proposal-item-${it.idx}`}>
      <div className="flex items-center gap-2">
        {!done && <input type="checkbox" checked={st.accept} onChange={(e) => set({ accept: e.target.checked })} aria-label="Include" data-testid={`proposal-item-accept-${it.idx}`} />}
        <span className="text-xs font-bold uppercase text-[#146c36]">{LABEL[it.type]}</span>
        {done && <Badge status={it.status} testid={`proposal-item-status-${it.idx}`} />}
        <span className="ml-auto text-[11px] text-[#6b7280]">confidence {Math.round((it.confidence || 0) * 100)}%</span>
      </div>
      {it.ref_task && <p className="text-xs text-[#6b7280]">{it.type.startsWith("task") ? "Task" : "Original instruction"}: {it.ref_task.title}{it.ref_task.due ? ` (currently ${it.ref_task.due})` : ""}</p>}
      {it.horses.map((h, i) => (
        <div key={i} className="text-sm">
          {h.status === "resolved" ? <span className="font-semibold">Horse: {h.name}</span> : (
            <select className={inputCls} disabled={done} value={st.horse_ids?.[i] || ""} data-testid={`proposal-horse-select-${it.idx}-${i}`}
              onChange={(e) => { const hs = [...(st.horse_ids || it.horses.map((x) => x.horse_id))]; hs[i] = e.target.value; set({ horse_ids: hs }); }}>
              <option value="">Select horse for “{h.mention}” {h.status === "unknown" ? "(no match)" : ""}</option>
              {h.candidates.map((c) => <option key={c.id} value={c.id}>{c.name} ({Math.round(c.score * 100)}%)</option>)}
            </select>
          )}
        </div>
      ))}
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
        {editable.map((f) => (
          <input key={f} className={`${inputCls} ${it.missing.includes(f) ? "border-[#f59e0b]" : ""} ${f === "title" ? "sm:col-span-2" : ""} min-w-0`} disabled={done}
            type={f.endsWith("_local") ? "datetime-local" : f.endsWith("_date") ? "date" : "text"} placeholder={f.replace(/_/g, " ")} aria-label={f}
            value={st.edits[f] ?? it[f] ?? ""} onChange={(e) => set({ edits: { ...st.edits, [f]: e.target.value } })} data-testid={`proposal-field-${it.idx}-${f}`} />
        ))}
        {it.type === "task" && (
          <select className={`${inputCls} sm:col-span-2`} disabled={done} value={st.edits.assignee_id ?? it.assignee_id ?? ""} data-testid={`proposal-assignee-${it.idx}`}
            onChange={(e) => set({ edits: { ...st.edits, assignee_id: e.target.value || null } })}>
            <option value="">{it.assignee_id ? "Manager triage (no assignee)" : it.routing?.reason ? `Manager triage — ${it.routing.reason}` : "Unassigned → manager triage"}</option>
            {(staff || []).filter((s) => !["accounts", "admin", "pending"].includes(s.role)).map((s) => <option key={s.user_id} value={s.user_id}>{s.name}</option>)}
          </select>
        )}
      </div>
      {it.type === "task" && it.assignee_name && !st.edits.assignee_id && <p className="text-xs text-[#146c36]">→ {it.assignee_name} ({it.routing?.reason})</p>}
      {it.type === "activity_completed" && (
        <label className="flex items-center gap-2 text-xs font-medium text-[#0a3b1e]" data-testid={`proposal-billable-${it.idx}`}>
          <input type="checkbox" className="h-4 w-4 accent-[#0a3b1e]" disabled={done} checked={!!(st.edits.billable ?? it.billable)}
            onChange={(e) => set({ edits: { ...st.edits, billable: e.target.checked } })} />
          Possible charge to owner — send to Dailies › Accounts for checking</label>)}

      {[...it.missing.map((m) => `Missing: ${m === "task_ref" ? "which earlier instruction this refers to" : m}`), ...it.flags, ...(it.missing.length || it.flags.length || (it.type === "task" && !it.assignee_id) ? it.questions || [] : [])].map((f, i) => (
        <p key={i} className="text-xs text-[#92400e] flex gap-1"><AlertTriangle className="h-3.5 w-3.5 shrink-0" />{f}</p>
      ))}
      {it.error && <p className="text-xs text-[#991b1b]">{it.error}</p>}
      {it.type === "treatment_instruction" && <p className="text-[11px] text-[#6b7280]">Saved as draft only. No medication defaults; activation needs an authorised person and every clinical field.</p>}
    </div>
  );
}

export default function ProposalCard({ proposal, staff, onChange, mine }) {
  const [state, setState] = useState(() => Object.fromEntries((proposal.items || []).map((i) => [i.idx, { accept: true, edits: {}, horse_ids: null }])));
  const [busy, setBusy] = useState(false);
  if (proposal.status === "no_action") return null;
  if (proposal.status === "processing") return <div className="mt-1 text-xs text-[#6b7280] flex items-center gap-1" data-testid="proposal-processing"><Loader2 className="h-3 w-3 animate-spin" />YardApp is reading this…</div>;
  if (proposal.status === "failed") return (
    <div className="mt-2 rounded-xl bg-[#fef2f2] text-[#991b1b] text-xs p-2 flex items-center gap-2" data-testid="proposal-failed">
      <AlertTriangle className="h-4 w-4" />{proposal.error}
      {mine && <button className="underline" onClick={() => api.post(`/proposals/${proposal.id}/retry`).then(onChange)}><RotateCcw className="inline h-3 w-3" /> Retry</button>}
    </div>
  );
  const pendingItems = proposal.items.filter((i) => OPEN.includes(i.status));
  const submit = async (accept) => {
    setBusy(true);
    try {
      const items = pendingItems.map((i) => {
        const s = state[i.idx] || { accept: true, edits: {} };
        const hs = s.horse_ids ? i.horses.map((h, k) => s.horse_ids[k] || h.horse_id) : null;
        return { idx: i.idx, accept: accept && s.accept, edits: s.edits, horse_ids: hs };
      });
      const r = await api.post(`/proposals/${proposal.id}/confirm`, { items });
      const fails = r.data.results.filter((x) => !x.ok);
      fails.length ? toast.error(fails.map((f) => f.error).join(" · ")) : toast.success(accept ? "Confirmed and saved" : "Dismissed");
      onChange();
    } catch (e) { toast.error(errMsg(e)); } finally { setBusy(false); }
  };
  return (
    <div className="mt-2 rounded-2xl border-l-4 border-[#1f8a44] bg-[#f9fafb] p-3 space-y-2" data-testid="proposal-card">
      <div className="flex items-center gap-2 text-xs font-semibold text-[#146c36]"><Sparkles className="h-4 w-4" />YardApp proposal · {proposal.classification}<Badge status={proposal.status} /></div>
      {proposal.items.map((it) => <Item key={it.idx} it={it} st={state[it.idx] || { accept: true, edits: {} }} staff={staff}
        set={(p) => setState({ ...state, [it.idx]: { ...(state[it.idx] || { accept: true, edits: {} }), ...p } })} />)}
      {pendingItems.length > 0 && (mine || proposal.canManage) && (
        <div className="flex flex-wrap gap-2 pt-1">
          <Btn onClick={() => submit(true)} disabled={busy} data-testid="proposal-confirm-btn"><Check className="h-4 w-4" />Confirm selected</Btn>
          <Btn variant="ghost" onClick={() => submit(false)} disabled={busy} data-testid="proposal-reject-btn"><X className="h-4 w-4" />Not now</Btn>
        </div>
      )}
      <p className="text-[10px] text-[#9ca3af]">Model {proposal.model} · prompt {proposal.prompt_version}. Nothing is saved until confirmed.</p>
    </div>
  );
}
