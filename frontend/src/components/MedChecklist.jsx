import { useEffect, useReducer, useState } from "react";
import { Link } from "react-router-dom";
import { Check, X, Clock, AlertTriangle, ChevronRight, ChevronDown } from "lucide-react";
import { toast } from "sonner";
import { Sheet, SheetContent, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { api, errMsg, useFetch, outbox, newId, fmtTime, todayDublin, warmDay } from "@/lib/api";

const shift = (d, n) => { const x = new Date(d + "T12:00:00"); x.setDate(x.getDate() + n); return x.toISOString().slice(0, 10); };
import { Spinner } from "@/components/Shell";
import { chatLink } from "@/components/horse/records";
import { ChatLink } from "@/components/horse/SectionViews";
const fmtD = (d) => (d ? new Date(`${d}T12:00:00`).toLocaleDateString("en-IE", { day: "numeric", month: "short" }) : "");

const dm = (d) => new Date(d + "T12:00:00").toLocaleDateString("en-IE", { day: "numeric", month: "short" });
const waiting = (date) => outbox.all().filter((i) => i.type === "med" && i.payload.date === date);
// one row per course and dose (Other Medication can have several doses a day)
export const medKey = (p) => (p.dose > 1 ? `${p.instruction_id}#${p.dose}` : p.instruction_id);
const tubesTxt = (n) => `${n} tube${n === 1 ? "" : "s"}`;
const givenTxt = (n) => (n ? `Given ${tubesTxt(n)}` : "Given");

// what the tick circle and the status line say for one horse on this day
function look(r, p) {
  if (p?.failed) return { k: "failed", line: `Not saved — ${p.failed}`, cls: "text-[#B42318]" };
  if (p) return { k: p.payload.status === "given" ? "pending" : "pending_ng", line: `${p.payload.status === "given" ? givenTxt(p.payload.tubes) : "Not given"} ${fmtTime(p.payload.administered_at)} · waiting to sync`, cls: "text-[#B45309]" };
  if (r.conflict) return { k: "conflict", line: "Two instructions overlap — check before giving", cls: "text-[#B45309]" };
  const who = r.adm && `${r.adm.by_name || "?"} ${fmtTime(r.adm.administered_at)}`;
  return {
    given: { k: "given", line: `${givenTxt(r.adm?.tubes)} · ${who}`, cls: "text-[#15803D]" }, not_given: { k: "not_given", line: `Not given · ${who}${r.adm?.reason ? ` · ${r.adm.reason}` : ""}`, cls: "text-[#56625a]" },
    due: { k: "due", line: "Due today", cls: "text-[#18261e]" }, not_confirmed: { k: "not_confirmed", line: "Not confirmed", cls: "text-[#B45309]" },
    scheduled: { k: "scheduled", line: "Scheduled", cls: "text-[#8a948c]" },
  }[r.state];
}

function Tick({ k, onTick, disabled, testid }) {
  const base = "h-[26px] w-[26px] rounded-[6px] grid place-items-center shrink-0 transition-transform";
  const v = {
    given: <span className={`${base} bg-[#16a34a] text-white`}><Check className="h-[17px] w-[17px]" strokeWidth={3.4} /></span>,
    pending: <span className={`${base} bg-[#FEF3C7] text-[#B45309] ring-2 ring-[#F59E0B]`}><Clock className="h-[15px] w-[15px]" /></span>,
    pending_ng: <span className={`${base} bg-[#F3F4F6] text-[#6B7280] ring-2 ring-[#D1D5DB]`}><Clock className="h-[15px] w-[15px]" /></span>,
    not_given: <span className={`${base} bg-[#E5E7EB] text-[#4B5563]`}><X className="h-4 w-4" strokeWidth={3} /></span>,
    conflict: <span className={`${base} bg-[#FEF3C7] text-[#B45309]`}><AlertTriangle className="h-[15px] w-[15px]" /></span>,
    failed: <span className={`${base} bg-[#FEE4E2] text-[#B42318]`}><AlertTriangle className="h-[15px] w-[15px]" /></span>,
    scheduled: <span className={`${base} border-2 border-dashed border-[#C9CFC7]`} />,
    not_confirmed: <span className={`${base} border-[2.5px] border-[#D97706] bg-white`} />,
    due: <span className={`${base} border-[2.5px] border-[#1f3a2e] bg-white`} />,
  }[k];
  return <button type="button" onClick={onTick} disabled={disabled} aria-label="Tick as given" className="h-11 w-11 -ml-1.5 grid place-items-center active:scale-90 transition-transform disabled:cursor-default" data-testid={testid}>{v}</button>;
}

// "Due today • Giving 1 tube": tap the number to switch between 1 and 2 tubes before ticking
function Giving({ n, setN, id }) {
  return (<>
    <span className="mx-1.5 text-[#8a948c]">•</span>Giving{" "}
    <button type="button" onClick={(e) => { e.stopPropagation(); setN(n === 1 ? 2 : 1); }} aria-label="Change number of tubes"
      className="inline-flex items-center justify-center h-[22px] min-w-[26px] px-1.5 mx-0.5 rounded-[6px] bg-[#e4eae0] text-[#1f3a2e] font-extrabold tnum border border-[#c9d4c4] active:scale-95 transition-transform" data-testid={`med-tubes-${id}`}>{n}</button>
    {" "}{n === 1 ? "tube" : "tubes"}
  </>);
}

// view-only (visiting vet): no tick box at all, just a small done mark once the yard has recorded it
const SEEN = { given: <Check className="h-[18px] w-[18px] text-[#16a34a]" strokeWidth={3.2} />, not_given: <X className="h-[17px] w-[17px] text-[#6B7280]" strokeWidth={3} /> };

function Row({ r, p, tubes, setTubes, onTick, onOpen, readOnly }) {
  const s = look(r, p);
  const id = r.row_key || r.instruction_id;
  const noTubes = NO_TUBES.has(r.type);
  const giving = (s.k === "due" || s.k === "not_confirmed") && r.can_confirm && !noTubes;
  return (
    <div className="flex items-center gap-0.5 pl-2.5 rounded-[12px] bg-white border border-[#e7e8e1]" data-testid={`med-row-${id}`}>
      {readOnly ? <span className="w-7 shrink-0 grid place-items-center" data-testid={`med-seen-${id}`}>{SEEN[s.k]}</span>
        : <Tick k={s.k} onTick={() => onTick(r, "given", null, noTubes ? null : tubes)} disabled={!r.can_confirm || !!p} testid={`med-tick-${id}`} />}
      <div role="button" tabIndex={0} onClick={() => onOpen(r)} onKeyDown={(e) => e.key === "Enter" && onOpen(r)} className="flex-1 min-w-0 text-left py-2 pr-2.5 flex items-center gap-1.5 rounded-r-[12px] cursor-pointer active:bg-[#f4f6f1]" data-testid={`med-open-${id}`}>
        <span className="flex-1 min-w-0 leading-[1.25]">
          <b className="block text-[16px] font-bold text-[#18261e] break-words" data-testid={`med-horse-${id}`}>{r.horse.name}</b>
          {r.type === "other" && <span className="block text-[14px] font-semibold text-[#374151] truncate" data-testid={`med-product-${id}`}>{r.product}{r.dose_text ? ` · ${r.dose_text}` : ""}{r.doses > 1 ? ` · dose ${r.dose} of ${r.doses}` : ""}</span>}
          <span className={`block text-[13.5px] font-semibold truncate ${s.cls}`} data-testid={`med-status-${id}`}>{s.line}{giving && <Giving n={tubes} setN={setTubes} id={id} />}</span>
          <span className="block text-[12px] text-[#8a948c] truncate" data-testid={`med-progress-${id}`}>{r.single_day ? <b className="text-[#B45309] font-semibold" data-testid={`med-single-${id}`}>Starts & finishes today · </b> : null}Day {r.day_no}{r.open_ended ? "" : `/${r.days || r.total}`} · {dm(r.start_date)} – {r.open_ended ? "ongoing" : dm(r.last_date)} · {r.given + (!r.adm && p && !p.failed && p.payload?.status === "given" ? 1 : 0)}{r.open_ended ? "" : `/${r.total}`} {r.doses > 1 ? "doses " : ""}given · {r.author || "chat"}{r.course_status === "cancelled" ? " · cancelled" : ""}</span>
        </span>
        <ChevronRight className="h-4 w-4 text-[#C4C8CD] shrink-0" />
      </div>
    </div>
  );
}

function Act({ children, onClick, busy, danger, testid }) {
  return <button onClick={onClick} disabled={busy} className={`w-full h-12 rounded-[12px] text-[15.5px] font-semibold mt-2 active:scale-[0.98] transition-transform disabled:opacity-50 ${danger ? "bg-[#FEE4E2] text-[#B42318]" : "bg-[#e4eae0] text-[#1f3a2e]"}`} data-testid={testid}>{children}</button>;
}

function RowSheet({ r, canManage, label, onTick, onClose, reload }) {
  const [why, setWhy] = useState("");
  const [start, setStart] = useState(r.start_date);
  const [last, setLast] = useState(r.last_date || "");
  const [busy, setBusy] = useState(false);
  const run = async (f, ok) => { setBusy(true); try { await f(); toast.success(ok); reload(); onClose(); } catch (e) { toast.error(errMsg(e)); } finally { setBusy(false); } };
  const need = () => { if (!why.trim()) { toast.error("Add a short reason first"); return false; } return true; };
  const live = r.course_status === "scheduled" && !r.outside_schedule;
  return (
    <Sheet open onOpenChange={(o) => !o && onClose()}>
      <SheetContent side="bottom" className="rounded-t-[20px] max-h-[88dvh] overflow-y-auto pb-[max(env(safe-area-inset-bottom),16px)]" data-testid="med-sheet">
        <SheetHeader><SheetTitle className="text-left text-[20px]">{r.horse.name}</SheetTitle></SheetHeader>
        <p className="text-[15px] text-[#18261e] mt-1">{r.type === "other" ? `${r.product}${r.dose_text ? ` · ${r.dose_text}` : ""}${r.frequency ? ` · ${r.frequency}` : ""}${r.doses > 1 ? ` · dose ${r.dose} of ${r.doses}` : ""}` : label} · day {r.day_no}</p>
        <p className="text-[14px] text-[#56625a]">{dm(r.start_date)} – {r.open_ended ? "ongoing until stopped" : dm(r.last_date)} · {r.given}{r.open_ended ? "" : `/${r.total}`} given · instructed by {r.author || "chat"}</p>
        {r.adm && <p className="text-[14px] mt-2" data-testid="med-sheet-adm">{r.adm.status === "given" ? givenTxt(r.adm.tubes) : "Not given"} — confirmed by <b>{r.adm.by_name}</b> at {fmtTime(r.adm.administered_at)}{r.adm.reason ? ` · ${r.adm.reason}` : ""}</p>}
        {r.note && <p className="text-[14px] text-[#56625a] mt-1">Note: {r.note}</p>}
        <div className="mt-2"><ChatLink to={chatLink(r.source)} testid="med-sheet-chat" /></div>
        {(r.can_confirm || r.can_correct || (canManage && live)) && <textarea value={why} onChange={(e) => setWhy(e.target.value)} rows={2} placeholder="Reason (needed to mark not given, correct, change or cancel)"
          className="w-full mt-4 rounded-[12px] border border-[#d5ddd1] p-3 text-[16px] focus:outline-none focus:ring-2 focus:ring-[#a9bfa8]" data-testid="med-reason" />}
        {r.can_confirm && <Act testid="med-not-given" busy={busy} onClick={() => { if (need()) { onTick(r, "not_given", why.trim()); onClose(); } }}>Mark not given today</Act>}
        {r.can_correct && <Act testid="med-correct" busy={busy} danger onClick={() => need() && run(() => api.post(`/meds/administrations/${r.adm.id}/correct`, { reason: why.trim() }), "Confirmation withdrawn — kept in the history")}>Correct this — it was recorded by mistake</Act>}
        {canManage && live && <>
          <div className="grid grid-cols-2 gap-2 mt-5">
            <label className="text-[13px] text-[#56625a]">Start<input type="date" value={start} onChange={(e) => setStart(e.target.value)} className="block w-full h-11 mt-1 rounded-[10px] border border-[#d5ddd1] px-2 text-[16px]" data-testid="med-amend-start" /></label>
            <label className="text-[13px] text-[#56625a]">{r.open_ended ? "Last day (blank if ongoing)" : "Last day"}<input type="date" value={last} min={start} onChange={(e) => setLast(e.target.value)} className="block w-full h-11 mt-1 rounded-[10px] border border-[#d5ddd1] px-2 text-[16px]" data-testid="med-amend-last" /></label>
          </div>
          <Act testid="med-amend-save" busy={busy} onClick={() => run(() => api.post(`/meds/courses/${r.instruction_id}/amend`, { start_date: start, last_date: last || null, reason: why.trim() || null }), "Course dates changed")}>Save new dates</Act>
          <Act testid="med-cancel-course" busy={busy} danger onClick={() => need() && run(() => api.post(`/meds/courses/${r.instruction_id}/cancel`, { reason: why.trim() }), "Course cancelled — days already given stay recorded")}>Cancel this course</Act>
        </>}
      </SheetContent>
    </Sheet>
  );
}

export const MED_LABEL = (key) => { const [t, p] = (key || "").split("_"); return `${MEDS[t] || t} ${PH[p] || p}`; };
const MEDS = { peptizole: "Peptizole", antepsin: "Antepsin", doxivet: "Doxivet", wondercef: "Wondercef", demo3: "Baytril", other: "Other Medication" };
const ANTIBIOTIC = new Set(["doxivet", "wondercef", "demo3"]);
const NO_TUBES = new Set([...ANTIBIOTIC, "other"]);  // only Peptizole and Antepsin are given in tubes
const ONLY_WHEN_USED = NO_TUBES;  // these cards show on days they have horses
const PH = { starters: "Starters", continuing: "Continuers", finishers: "Finishers" };
const PH_SUB = { starters: "First day", continuing: "Course in progress", finishers: "Last day" };
const MED_COLOR = { peptizole: "#1f3a2e", antepsin: "#2b3d57", doxivet: "#7a4b12", wondercef: "#5b2b4f", demo3: "#3d4a5c", other: "#4b5d3a" };
// still to tick on this day, counting a tick that is waiting on the phone as done, so numbers never change once it syncs
const OPEN = ["due", "not_confirmed"];
export const openLeft = (rows, date) => {
  const p = new Set(waiting(date).filter((i) => !i.failed).map((i) => medKey(i.payload)));
  return rows.filter((r) => OPEN.includes(r.state) && !p.has(r.row_key || r.instruction_id)).length;
};

function CountPill({ rs, left, id }) {
  if (rs.length && !left && rs.every((r) => !OPEN.includes(r.state) && r.state !== "scheduled")) return <Check className="h-5 w-5 text-[#16a34a]" strokeWidth={3} data-testid={`med-phase-done-${id}`} />;
  const n = left || (rs.every((r) => r.state === "scheduled") ? rs.length : 0);
  return <span className={`h-7 min-w-[30px] px-2 rounded-[8px] text-[14px] font-bold tnum flex items-center justify-center ${left ? "bg-[#e4eae0] text-[#1f3a2e]" : "bg-[#f1f2ee] text-[#8a948c]"}`} data-testid={`med-phase-count-${id}`}>{n}</span>;
}

// Treatments & Medication landing: a card per medication with its three groups, each opening the horses to tick (an antibiotic's card shows on days it has horses).
// the visiting vet's read-only Treatments & Medication: medication (name, horses) → Starters / Continuers / Finishers (count) → horses, each level closed
// until tapped and opened in place. Mounted throughout, so open states survive the background refresh.
function VetPhase({ t, p, pl, rs, rowsOf }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="border-t border-[#eef0ea] first:border-t-0" data-testid={`vet-treatments-${t}_${p}`}>
      <button type="button" onClick={() => setOpen(!open)} aria-expanded={open} className="w-full min-h-[52px] flex items-center gap-3 px-4 py-2.5 text-left active:bg-[#f4f6f1] transition-colors" data-testid={`med-phase-${t}_${p}`}>
        <span className="flex-1 min-w-0 leading-tight"><b className="block text-[16px] font-bold text-[#18261e]">{pl}</b><small className="block text-[13px] text-[#6b746d]">{PH_SUB[p]}</small></span>
        <span className={`h-7 min-w-[30px] px-2 rounded-[8px] text-[14px] font-bold tnum flex items-center justify-center ${rs.length ? "bg-[#e4eae0] text-[#1f3a2e]" : "bg-[#f1f2ee] text-[#8a948c]"}`} data-testid={`med-phase-count-${t}_${p}`}>{rs.length}</span>
        <ChevronDown className={`h-5 w-5 shrink-0 text-[#8a948c] transition-transform duration-200 ${open ? "rotate-180" : ""}`} />
      </button>
      {open && (rs.length ? <div className="px-2.5 pb-2.5 space-y-1.5" data-testid={`vet-phase-list-${t}_${p}`}>{rowsOf(rs)}</div>
        : <p className="px-4 pb-3 text-[13px] text-[#8a948c]" data-testid={`vet-phase-empty-${t}_${p}`}>No horses</p>)}
    </div>
  );
}

function VetMedCard({ t, name, m, rowsOf }) {
  const [open, setOpen] = useState(false);
  const ph = Object.entries(PH).map(([p, pl]) => [p, pl, m.sections.find((s) => s.key === `${t}_${p}`)?.rows || []]);
  const total = new Set(ph.flatMap(([, , rs]) => rs.map((r) => r.horse?.id || r.horse?.name))).size;
  return (
    <section className="mx-4 mt-3 rounded-[16px] overflow-hidden bg-white border border-[#e7e8e1] shadow-[0_1px_2px_rgba(0,0,0,0.04)]" data-testid={`med-group-${t}`}>
      <button type="button" onClick={() => setOpen(!open)} aria-expanded={open} className="w-full px-4 py-3 text-left text-white" style={{ background: MED_COLOR[t] || "#4b5d3a" }} data-testid={`vet-med-toggle-${t}`}>
        <span className="flex items-center gap-3">
          <b className="flex-1 min-w-0 text-[21px] font-extrabold tracking-[-0.2px] leading-tight">{name}{ANTIBIOTIC.has(t) && <small className="ml-2 text-[12.5px] font-semibold text-white/75">Antibiotic</small>}</b>
          <span className="text-[15px] font-bold text-white/90 tnum whitespace-nowrap" data-testid={`vet-med-total-${t}`}>{total} horse{total === 1 ? "" : "s"}</span>
          <ChevronDown className={`h-5 w-5 shrink-0 text-white/85 transition-transform duration-200 ${open ? "rotate-180" : ""}`} />
        </span>
      </button>
      <div hidden={!open}>
        {ph.map(([p, pl, rs]) => <VetPhase key={p} t={t} p={p} pl={pl} rs={rs} rowsOf={rowsOf} />)}
      </div>
    </section>
  );
}

// onPick: opened in place (the visiting vet's portal) instead of through the Dailies route
function Overview({ m, date, onPick, rowsOf }) {
  const q = date === todayDublin() ? "" : `?date=${date}`;
  const used = new Set(m.sections.map((s) => s.type));
  const extra = [...used].filter((t) => !MEDS[t]);  // any other treatment type in use gets its own card too
  return [...Object.entries(MEDS), ...extra.map((t) => [t, m.sections.find((s) => s.type === t)?.label?.split(" · ")[0] || t])].filter(([t]) => !(ONLY_WHEN_USED.has(t) || !MEDS[t]) || used.has(t)).map(([t, name]) => onPick ? <VetMedCard key={t} t={t} name={name} m={m} rowsOf={rowsOf} /> : (
    <section key={t} className="mx-4 mt-4 rounded-[16px] overflow-hidden bg-white border border-[#e7e8e1] shadow-[0_1px_2px_rgba(0,0,0,0.04)]" data-testid={`med-group-${t}`}>
      <h2 className="px-4 py-3 text-[22px] font-extrabold text-white tracking-[-0.2px]" style={{ background: MED_COLOR[t] || "#4b5d3a" }}>{name}{ANTIBIOTIC.has(t) && <small className="ml-2 text-[13px] font-semibold text-white/75">Antibiotic</small>}</h2>
      {Object.entries(PH).map(([p, pl]) => {
        const rs = m.sections.find((s) => s.key === `${t}_${p}`)?.rows || [];
        const body = <>
            <span className="flex-1 min-w-0 leading-tight"><b className="block font-bold text-[17px] text-[#18261e]">{pl}</b><small className="block text-[13.5px] text-[#6b746d] mt-0.5">{PH_SUB[p]}{onPick ? ` · ${rs.length} horse${rs.length === 1 ? "" : "s"}` : ""}</small></span>
            <CountPill rs={rs} left={openLeft(rs, date)} id={`${t}_${p}`} />
            <ChevronRight className="h-5 w-5 text-[#8a948c]" /></>;
        const cls = "w-full text-left flex items-center gap-3 px-4 py-3 border-t border-[#eef0ea] first-of-type:border-t-0 active:bg-[#f4f6f1] transition-colors";
        return onPick ? <button key={p} type="button" onClick={() => onPick(`${t}_${p}`)} className={cls} data-testid={`med-phase-${t}_${p}`}>{body}</button>
          : <Link key={p} to={`/dailies/c/treatments/${t}_${p}${q}`} className={cls} data-testid={`med-phase-${t}_${p}`}>{body}</Link>;
      })}
    </section>
  ));
}

const FREQS = ["Once daily", "Twice daily", "Three times daily", "Every 8 hours", "Four times daily"];
// instructions whose frequency (or dose) isn't clear: always visible, never tickable; people who can amend medication clarify them
function ClarifyRow({ r, reload }) {
  const [f, setF] = useState(""), [dose, setDose] = useState(r.dose_text || ""), [why, setWhy] = useState(""), [busy, setBusy] = useState(false);
  const withdraw = async () => {
    setBusy(true);
    try { await api.post(`/meds/courses/${r.instruction_id}/cancel`, { reason: why.trim() }); toast.success(`${r.product} withdrawn for ${r.horse.name}`); reload(); } catch (e) { toast.error(errMsg(e)); } finally { setBusy(false); }
  };
  const save = async () => {
    setBusy(true);
    try { await api.post(`/meds/courses/${r.instruction_id}/clarify`, { frequency: f, dose }); toast.success(`${r.product} scheduled for ${r.horse.name}`); reload(); } catch (e) { toast.error(errMsg(e)); } finally { setBusy(false); }
  };
  return (
    <div className="px-4 py-3 border-t border-[#eef0ea]" data-testid={`med-clarify-${r.instruction_id}`}>
      <b className="block text-[16px] font-bold text-[#18261e]">{r.horse.name}</b>
      <span className="block text-[14px] text-[#374151]">{[r.product, r.dose_text, r.frequency ? `“${r.frequency}”` : "no frequency given"].filter(Boolean).join(" · ")}</span>
      <small className="block text-[12.5px] text-[#6b746d]">{fmtD(r.start_date)} – {r.last_date ? fmtD(r.last_date) : "ongoing until stopped"}{r.author ? ` · from ${r.author}` : ""}{r.note ? ` · ${r.note}` : ""}</small>
      {r.source?.message_id && <Link to={`/chat/${r.source.channel_id}?m=${r.source.message_id}`} className="text-[13px] font-semibold text-[#1f3a2e] underline" data-testid={`med-clarify-src-${r.instruction_id}`}>Original message</Link>}
      {r.can_clarify ? (
        <div className="mt-2 grid grid-cols-2 gap-2">
          <select value={f} onChange={(e) => setF(e.target.value)} className="h-11 min-w-0 rounded-[10px] border border-[#d9ddd3] bg-white px-2 text-[15px]" data-testid={`med-clarify-freq-${r.instruction_id}`}>
            <option value="">How often?</option>{FREQS.map((x) => <option key={x}>{x}</option>)}</select>
          <input value={dose} onChange={(e) => setDose(e.target.value)} placeholder="Dose (e.g. 10 ml)" className="h-11 min-w-0 rounded-[10px] border border-[#d9ddd3] px-3 text-[15px]" data-testid={`med-clarify-dose-${r.instruction_id}`} />
          <button type="button" disabled={!f || busy} onClick={save} className="col-span-2 h-11 px-4 rounded-[10px] bg-[#1f3a2e] text-white font-semibold disabled:opacity-40" data-testid={`med-clarify-save-${r.instruction_id}`}>Schedule</button>
          <input value={why} onChange={(e) => setWhy(e.target.value)} placeholder="Reason to withdraw" className="h-11 min-w-0 rounded-[10px] border border-[#d9ddd3] px-3 text-[15px]" data-testid={`med-clarify-reason-${r.instruction_id}`} />
          <button type="button" disabled={!why.trim() || busy} onClick={withdraw} className="h-11 px-3 rounded-[10px] border border-[#B42318] text-[#B42318] font-semibold disabled:opacity-40" data-testid={`med-clarify-withdraw-${r.instruction_id}`}>Withdraw</button>
        </div>) : <small className="block mt-1 text-[12.5px] font-semibold text-[#B45309]">Not scheduled — ask Henry or a manager to confirm how often</small>}
    </div>
  );
}

function Clarify({ rows, reload }) {
  if (!rows.length) return null;
  return (
    <section className="mx-4 mt-3 rounded-[16px] bg-white border border-[#f3d2a8] overflow-hidden" data-testid="med-clarify">
      <h2 className="px-4 py-3 text-[18px] font-extrabold text-[#7c4a12] bg-[#fdf3e7]">Needs clarification · {rows.length}</h2>
      {rows.map((r) => <ClarifyRow key={r.instruction_id} r={r} reload={reload} />)}
    </section>
  );
}

export function MedChecklist({ date, only, src, onPick }) {
  const { data: dd, loading, reload, error } = useFetch(src || `/dailies2?date=${date}`, [date, src], { every: 15000 });  // follows doses recorded by others (shared change check)
  const m = dd?.meds;
  const [, bump] = useReducer((x) => x + 1, 0);
  const [open, setOpen] = useState(null);
  const [tubes, setTubes] = useState({});  // tubes chosen per horse before ticking (else the amount given last time, or 1)
  const [sent, setSent] = useState({});  // just reached the server: keep showing it until the refreshed list arrives, so nothing blinks
  useEffect(() => { setSent({}); }, [m]);
  useEffect(() => {
    const t = setInterval(() => { if (document.visibilityState === "visible") reload(); }, 10000);  // everyone looking at the same day sees each other's ticks
    const onMed = (e) => {
      if (e.detail?.clash) toast.error(e.detail.clash);
      else if (e.detail?.item) { setSent((s) => ({ ...s, [medKey(e.detail.item.payload)]: e.detail.item })); warmDay(shift(date, 1), true); warmDay(shift(date, -1), true); }  // the days either side know the new tubes default
      reload();
    };
    window.addEventListener("ya:med", onMed);
    window.addEventListener("ya:outbox", bump);
    return () => { clearInterval(t); window.removeEventListener("ya:med", onMed); window.removeEventListener("ya:outbox", bump); };
  }, [reload, date]);
  useEffect(() => { warmDay(shift(date, -1)); warmDay(shift(date, 1)); }, [date]);  // stepping a day either way is instant
  const pend = waiting(date);
  const tick = (r, status = "given", reason = null, n = 1) => {
    if (pend.some((i) => medKey(i.payload) === (r.row_key || r.instruction_id))) return;
    const cid = newId();
    outbox.add({ type: "med", channel_id: "med", client_id: cid, created_at: new Date().toISOString(),
      payload: { client_id: cid, instruction_id: r.instruction_id, ...(r.dose > 1 ? { dose: r.dose } : {}), date, status, reason, ...(n ? { tubes: n } : {}), administered_at: new Date().toISOString() } });
    outbox.flush();
  };
  if (!m) return loading ? <Spinner /> : error ? (
    <div className="mx-4 mt-5 rounded-[14px] bg-white border border-[#e7e8e1] p-4" data-testid="med-offline">
      <p className="text-[15px] text-[#18261e]">This day isn't saved on this phone yet, and YardApp can't reach the server right now.</p>
      <button onClick={reload} className="mt-3 h-11 px-4 rounded-[10px] bg-[#e4eae0] text-[#1f3a2e] font-semibold" data-testid="med-offline-retry">Try again</button>
    </div>) : null;
  const pOf = (r) => { const k = r.row_key || r.instruction_id; return pend.find((i) => medKey(i.payload) === k) || (!r.adm && sent[k]) || null; };
  const rowsOf = (rs) => rs.map((r) => <Row key={r.row_key || r.instruction_id} r={r} p={pOf(r)} tubes={tubes[r.instruction_id] ?? r.tubes_default ?? 1} setTubes={(n) => setTubes((x) => ({ ...x, [r.instruction_id]: n }))} onTick={tick} onOpen={setOpen} readOnly={dd.read_only} />);
  const sheet = open && <RowSheet r={open} canManage={m.can_manage} label={m.sections.find((s) => s.rows.some((x) => (x.row_key || x.instruction_id) === (open.row_key || open.instruction_id)))?.label} onTick={tick} onClose={() => setOpen(null)} reload={reload} />;
  if (!only) return <div data-testid="med-overview"><Clarify rows={m.clarify || []} reload={reload} /><Overview m={m} date={date} onPick={onPick} rowsOf={rowsOf} />{sheet}</div>;
  const shown = m.sections.filter((s) => s.key === only);
  const [t, ph] = only.split("_");
  return (
    <div className="px-4" data-testid="med-checklist">
      <section className="mt-4 rounded-[16px] overflow-hidden bg-white border border-[#e7e8e1]" data-testid={`med-section-${only}`}>
        <h2 className="px-4 py-3 text-[22px] font-extrabold text-white tracking-[-0.2px]" style={{ background: MED_COLOR[t] || "#4b5d3a" }}>{MEDS[t] || shown[0]?.label?.split(" · ")[0] || t}</h2>
        <div className="px-4 py-2.5 bg-[#e8efe6] flex items-center justify-between">
          <b className="text-[16px] font-bold text-[#18261e]">{PH[ph]} · {PH_SUB[ph]}</b>
          {shown[0] && <span className="text-[13px] text-[#56625a] tnum" data-testid={`med-section-count-${only}`}>{shown[0].rows.filter((r) => r.state === "given" || pOf(r)?.payload?.status === "given").length}/{shown[0].rows.length} given</span>}
        </div>
      </section>
      {!shown.length && <p className="text-[15px] text-[#56625a] mt-4 px-1" data-testid="med-empty">No horses in {MED_LABEL(only)} on this day.</p>}
      <div className="mt-2.5 space-y-1.5">
        {rowsOf(shown.flatMap((s) => s.rows))}
      </div>
      {pend.some((i) => i.failed) && <button onClick={() => { pend.filter((i) => i.failed).forEach((i) => outbox.retry(i.client_id)); }} className="mt-3 text-[14px] font-semibold text-[#B42318]" data-testid="med-retry-failed">Try the unsaved ticks again</button>}
      {shown.length > 0 && <p className="text-[12px] text-[#8a948c] mt-3 px-1">{dd.read_only ? "View only — doses are confirmed and courses changed by authorised yard staff." : "Tick a horse only once it has actually been given. Ticks made without signal are kept on this phone and sent automatically."}</p>}
      {sheet}
    </div>
  );
}
