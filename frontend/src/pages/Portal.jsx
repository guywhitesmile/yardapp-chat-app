import { useEffect, useRef, useState } from "react";
import { useClerk } from "@clerk/react";
import { Check, LogOut, Truck, Stethoscope, Users, Hammer, Scissors, HeartPulse, Activity, Plus, X } from "lucide-react";
import { toast } from "sonner";
import { api, useFetch, errMsg, fmtTime, switchViewAs } from "@/lib/api";
import { signOutDevice } from "@/lib/reliability";
import { Spinner, ErrorNote } from "@/components/Shell";
import { DailiesHeader, useDay } from "@/pages/Dailies";
import { OutcomeMenu, OutcomeNote } from "@/components/OutcomeMenu";
import { DropCard } from "@/pages/DailyCategory";
import { MedChecklist } from "@/components/MedChecklist";
import { Journey } from "@/components/JourneyEditor";

export const Tick = ({ on, onClick, testid, disabled }) => (
  <button type="button" onClick={onClick} disabled={disabled} aria-pressed={on} data-testid={testid}
    className={`h-11 w-11 shrink-0 grid place-items-center rounded-[12px] border-2 transition-colors active:scale-95 ${on ? "bg-[#15803D] border-[#15803D] text-white" : "bg-white border-[#c9d4c4] text-transparent"} disabled:opacity-50`}>
    <Check className="h-6 w-6" strokeWidth={3} />
  </button>
);

const Empty = ({ children, testid }) => <p className="text-center text-[15px] text-[#8a948c] py-12" data-testid={testid}>{children}</p>;

// shown under the portal for vets and drivers: switch role (preview only) and sign out
function PortalFoot({ me }) {
  const { signOut } = useClerk();
  return (
    <div className="px-4 py-8 space-y-3 text-center">
      {me?.view_as_roles?.length > 0 && <select defaultValue={me.role} className="h-10 rounded-xl border border-[#cfd8cc] px-3 bg-white text-[14px]" data-testid="portal-view-as"
        onChange={(e) => switchViewAs(e.target.value)}>
        {me.view_as_roles.map((r) => <option key={r.role} value={r.role}>View as: {r.label}</option>)}
      </select>}
      <button onClick={() => signOutDevice(signOut, "Sign out of YardApp on this device?")} className="mx-auto flex items-center gap-2 text-[14px] font-semibold text-[#B42318]" data-testid="portal-signout"><LogOut className="h-4 w-4" />Sign out</button>
    </div>
  );
}

const JOB = { vet: { title: "Vet Dailies", empty: "No veterinary work on this day", Icon: Stethoscope, results: true }, farrier: { title: "Farrier Dailies", empty: "No farrier work on this day", Icon: Hammer },
  clipping: { title: "Clipping Dailies", empty: "No clipping on this day", Icon: Scissors },
  chiropractor: { title: "Chiropractor Dailies", empty: "No chiropractor visits on this day", Icon: HeartPulse, results: true },
  physio: { title: "Physio Dailies", empty: "No physio visits on this day", Icon: Activity, results: true } };

const seenTxt = (s) => (s ? `Last seen ${new Date(s.date).toLocaleDateString("en-IE", { day: "numeric", month: "short", year: "numeric" })}${s.source === "imported" ? " (history)" : ""}` : "No recorded history");

// typed results / notes kept on the phone for this person, role, day and activity until they are saved to the server
const draftKey = (me, kind, date, rowId) => `ya_draft:${me?.user_id}:${me?.role}:${kind}:${date}:${rowId}`;
const readDraft = (k) => { try { return JSON.parse(localStorage.getItem(k) || "null") || {}; } catch { return {}; } };
function useDraft(k) {
  const [d, setD] = useState(() => readDraft(k));
  const cur = useRef(k);
  if (cur.current !== k) { cur.current = k; setD(readDraft(k)); }
  const set = (p) => setD((x) => {
    const n = { ...x, ...p };
    try { if (n.result || n.notes) localStorage.setItem(k, JSON.stringify(n)); else localStorage.removeItem(k); } catch { /* storage full: kept on screen only */ }
    return n;
  });
  const clear = () => { localStorage.removeItem(k); setD({}); };
  useEffect(() => {
    // typed on the saved screen before the live one was ready: picked up here
    const on = (e) => { if (e.detail === k) setD(readDraft(k)); };
    window.addEventListener("ya:draft", on);
    return () => window.removeEventListener("ya:draft", on);
  }, [k]);
  return [d, set, clear];
}

// one horse + one piece of work: instructions, results / notes, results pending, completion
function JobRow({ kind, r, date, future, me, setRow, reload }) {
  const J = JOB[kind];
  const dk = draftKey(me, kind, date, r.row_id);
  const [draft, setDraft, clearDraft] = useDraft(dk);
  const result = draft.result || "", notes = draft.notes || "";
  const setResult = (v) => setDraft({ result: v }), setNotes = (v) => setDraft({ notes: v });
  const [busy, setBusy] = useState(false);
  const send = async (body, optimistic) => {
    setBusy(true);
    setRow({ ...r, ...optimistic });
    try { await api.post(`/portal/${kind}/done`, { date, row_id: r.row_id, ...body }); if (body.done) clearDraft(); } catch (e) { toast.error(errMsg(e)); setRow(r); }
    setBusy(false);
  };
  const needs = r.result_required && !result.trim();
  const complete = () => send({ done: true, result: result || null, notes: notes || null }, { done: { done_by_name: me?.name, done_at: new Date().toISOString(), result, notes }, pending: null });
  const untick = () => send({ done: false }, { done: null });
  const pending = () => send({ done: true, stage: "pending", notes: notes || null }, { pending: { pending_by_name: me?.name, pending_at: new Date().toISOString(), notes } });
  const tid = `${kind}-${r.row_id}`;
  const moved = !!r.moved_to;
  const settled = !!r.done || moved || r.state === "cancelled" || r.state === "confirmed_not_done";
  return (
    <div className={`rounded-[14px] bg-white border border-[#e7e8e1] px-3 py-2.5 transition-opacity ${settled ? "opacity-60" : ""}`} data-testid={`${kind}-row-${r.row_id}`} data-stage={stageOf(r)}>
      <div className="flex items-start gap-3">
        <Tick on={!!r.done} onClick={() => (r.done ? untick() : complete())} disabled={future || busy || moved || (!r.done && needs) || r.done?.via === "chats"} testid={`${kind}-tick-${r.row_id}`} />
        <div className="flex-1 min-w-0 leading-[1.25] pt-0.5">
          <b className="block text-[16.5px] font-bold text-[#18261e] break-words">{r.horses.filter(Boolean).join(", ") || "—"}</b>
          {!/^(chiropractor|physio)( visit)?$/i.test(r.title || "") && groupOf(kind, r).toLowerCase() !== (r.title || "").replace(/^clipping\s*[—-]\s*/i, "").toLowerCase() && <span className="block text-[14.5px] font-semibold text-[#374151]">{r.title}</span>}
          <OutcomeNote r={r} testid={`${tid}-outcome`} />
          {r.instructions && <span className="block mt-1 pl-2 border-l-2 border-[#d8ded3] text-[13.5px] text-[#56625a]" data-testid={`${tid}-instructions`}>{r.instructions}</span>}
          {r.last_seen && <span className="block mt-1 text-[12.5px] text-[#6b746d]" data-testid={`${tid}-last-seen`}>{Object.values(r.last_seen).map(seenTxt).join(" · ")}</span>}
          {r.done && <span className="block mt-1 text-[13px] font-semibold text-[#15803D]" data-testid={`${kind}-done-${r.row_id}`}>Done · {r.done.done_by_name} {fmtTime(r.done.done_at)}{r.done.via === "chats" ? " (in Chats)" : ""}</span>}
          {!r.done && r.pending && <span className="block mt-1 text-[13px] font-semibold text-[#B54708]" data-testid={`${tid}-pending`}>Results pending · {r.pending.pending_by_name} {fmtTime(r.pending.pending_at)}</span>}
          {r.done?.result && <span className="block mt-1 text-[13.5px] text-[#18261e]" data-testid={`${tid}-result`}><b className="font-semibold">{J.results ? "Result" : "Findings"}:</b> {r.done.result}</span>}
          {(r.done?.notes || r.pending?.notes) && <span className="block text-[13px] text-[#56625a]" data-testid={`${tid}-notes`}><b className="font-semibold">Notes:</b> {r.done?.notes || r.pending.notes}</span>}
        </div>
        <OutcomeMenu r={r} date={date} onDone={reload} onPending={J.results && !r.pending && !r.done && !future ? pending : null} testid={tid} />
      </div>
      {!r.done && !future && !moved && (
        <div className="mt-2 space-y-1.5 pl-14">
          {J.results && <textarea value={result} onChange={(e) => setResult(e.target.value)} rows={result.includes("\n") || result.length > 40 ? 3 : 1} placeholder={r.result_required ? "Result / findings (required)" : "Findings (optional)"}
            className="block w-full min-h-10 rounded-[10px] border border-[#d8ded3] bg-[#fbfbf8] px-2.5 py-2 text-[15px] leading-5 resize-none focus:outline-none focus:border-[#1f3a2e] focus:bg-white" data-ya-draft={`${dk}|result`} data-testid={`${tid}-result-input`} />}
          <input value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="Notes (optional)" className="block w-full h-10 rounded-[10px] border border-[#d8ded3] bg-[#fbfbf8] px-2.5 text-[15px] focus:outline-none focus:border-[#1f3a2e] focus:bg-white" data-ya-draft={`${dk}|notes`} data-testid={`${tid}-notes-input`} />
          {(J.results && !r.pending) || needs ? <div className="flex items-center justify-between gap-2 min-h-8">
            {needs ? <p className="text-[12.5px] text-[#8a948c]">Add the result to tick it done</p> : <span />}
            {J.results && !r.pending && <button type="button" onClick={pending} disabled={busy} className="shrink-0 h-8 px-2.5 rounded-[8px] text-[13px] font-semibold text-[#B54708] bg-[#fdf3e7] active:scale-[0.98] transition-transform" data-testid={`${tid}-pending-btn`}>Performed — results pending</button>}
          </div> : null}
        </div>)}
    </div>
  );
}

// the visiting vet's read-only view: Henry's Treatments & Medication layout (medication → Starters / Continuers / Finishers)
function VetTreatments({ date }) {
  const [only, setOnly] = useState(null);
  useEffect(() => { setOnly(null); }, [date]);
  const src = `/portal/vet/treatments?date=${date}`;
  return (
    <div className="-mx-4" data-testid="vet-treatments">
      {only && <button type="button" onClick={() => setOnly(null)} className="mx-4 mt-1 text-[14px] font-semibold text-[#1f3a2e]" data-testid="vet-treatments-back">‹ All treatments</button>}
      <MedChecklist date={date} only={only} src={src} onPick={setOnly} />
      {!only && <p className="px-4 mt-3 text-[12.5px] text-[#8a948c]">View only — courses are changed and doses confirmed by authorised yard staff</p>}
    </div>
  );
}

const PALETTE = ["#1f3a2e", "#2b3d57", "#8a3324", "#5b4a3a", "#4a3f6b", "#3d5c55", "#6b4f1d", "#3d4a5c"];
const VET_PROCS = ["Stomach scope", "Bloods", "X-ray", "Vaccination", "Antibiotics", "Injection", "Sedation", "Duphalyte", "Tracheal wash", "Xray back", "Treat back",
  "Xray + treat back", "Scope", "Heamo - 1 Litre", "Heamo + Duphalyte", "Duphalyte - 500ml", "Duphalyte - 1 Litre", "Duphalyte 1 Litre + Heamo", "Cartrophen"];  // the Vet Board's own procedures
const KIND_GROUP = { chiropractor: "Chiropractor visits", physio: "Physio visits" };
// vet: one card per procedure; clipping: per clip type; farrier: per type of work; chiropractor / physio: one card for the day's visits
const groupOf = (kind, r) => {
  if (KIND_GROUP[kind]) return KIND_GROUP[kind];
  const g = (r.procedure || r.title.split(" · ")[0] || "").trim();
  if (kind === "vet") return VET_PROCS.find((p) => p.toLowerCase() === g.toLowerCase()) || (g && g.length <= 24 ? g : "Other veterinary work");
  const c = kind === "clipping" ? g.replace(/^clipping\s*[—-]\s*/i, "") : g;  // "Clipping — full clip" and "Full clip" are the same card
  return c && c.length <= 24 ? c[0].toUpperCase() + c.slice(1) : kind === "farrier" ? "Other farrier work" : "Other clipping";
};
const stageOf = (r) => (r.moved_to || r.state === "cancelled" || r.state === "confirmed_not_done" ? "moved" : r.done ? "done" : r.pending ? "pending" : "todo");
const STAGES = [["pending", "Results awaited"], ["todo", "To do"], ["done", "Done"], ["moved", "Moved or cancelled"]];

// one card per procedure / type of work, its counts in the header; outstanding work first, completed and moved work stays in the list, greyed
// several cards start closed, a lone card starts open; each card's open state survives every save and background refresh (it stays mounted)
function WorkGroups({ kind, rows, ...p }) {
  const groups = [];
  rows.forEach((r) => { const g = groupOf(kind, r); let x = groups.find((y) => y.name.toLowerCase() === g.toLowerCase()); if (!x) groups.push((x = { name: g, rows: [] })); x.rows.push(r); });
  const rank = Object.fromEntries(STAGES.map(([s], i) => [s, i]));
  return groups.map((g, i) => {
    const n = Object.fromEntries(STAGES.map(([s]) => [s, g.rows.filter((r) => stageOf(r) === s).length]));
    const sub = [n.todo && `${n.todo} to do`, n.pending && `${n.pending} results awaited`, n.done && `${n.done} done`, n.moved && `${n.moved} moved/cancelled`].filter(Boolean).join(" · ");
    const slug = g.name.toLowerCase().replace(/[^a-z0-9]+/g, "-");
    return (
      <DropCard key={g.name} keep title={g.name} sub={sub} color={PALETTE[i % PALETTE.length]} n={g.rows.length} defaultOpen={groups.length === 1} testid={`${kind}-group-${slug}`}>
        <div className="px-2.5 py-2.5 space-y-2 bg-[#f8f7f2]">{[...g.rows].sort((a, b) => rank[stageOf(a)] - rank[stageOf(b)]).map((r) => <JobRow key={r.row_id} kind={kind} r={r} {...p} />)}</div>
      </DropCard>
    );
  });
}

const Chip = ({ n, label, tone, testid }) => (
  <span className={`flex-1 rounded-[12px] px-3 py-2 text-center ${tone}`} data-testid={testid}><b className="block text-[20px] font-extrabold tnum leading-none">{n}</b><small className="block text-[12px] font-semibold mt-1">{label}</small></span>
);

function JobsPortal({ kind, me, back }) {
  const [date, setDate] = useDay();
  const [tab, setTab] = useState("work");
  const { data, error, loading, setData, reload } = useFetch(`/portal/${kind}?date=${date}`, [date], { every: 10000 });
  const future = data && date > data.today;
  const setRow = (n) => setData((d) => ({ ...d, rows: d.rows.map((x) => (x.row_id === n.row_id ? n : x)) }));
  const rows = data?.rows || [];
  const J = JOB[kind];
  const c = (s) => rows.filter((r) => stageOf(r) === s).length;
  return (
    <div className="max-w-[560px] mx-auto pb-32 bg-[#f8f7f2] min-h-[calc(100dvh-var(--sat))]" data-testid={`${kind}-portal`}>
      <DailiesHeader title={J.title} date={date} setDate={setDate} back={back} backLabel="You" />
      <div className="px-4 pt-4">
        {kind === "vet" && <div className="flex gap-1 p-1 mb-3 rounded-[12px] bg-[#e8ebe4]">{[["work", "Veterinary Work"], ["treatments", "Treatments & Medication"]].map(([k, l]) => (
          <button key={k} type="button" onClick={() => setTab(k)} className={`flex-1 min-h-10 py-1 px-1 leading-tight rounded-[9px] text-[13.5px] font-bold transition-colors ${tab === k ? "bg-[#1f3a2e] text-white shadow-sm" : "text-[#374151]"}`} data-testid={`vet-tab-${k}`}>{l}</button>))}</div>}
        {tab === "treatments" ? <VetTreatments date={date} /> : <>
        <ErrorNote error={error} />
        {loading && !data ? <Spinner /> : !rows.length ? <Empty testid={`${kind}-empty`}>{J.empty}</Empty> : <>
          <div className="flex gap-2" data-testid={`${kind}-progress`}>
            <Chip n={c("todo")} label="To do" tone="bg-white border border-[#e7e8e1] text-[#18261e]" testid={`${kind}-count-todo`} />
            {J.results && <Chip n={c("pending")} label="Results awaited" tone="bg-[#fdf3e7] text-[#B54708]" testid={`${kind}-count-pending`} />}
            <Chip n={c("done")} label="Done" tone="bg-[#e3f1e6] text-[#15803D]" testid={`${kind}-count-done`} />
          </div>
          <WorkGroups kind={kind} rows={rows} date={date} future={future} me={me} setRow={setRow} reload={reload} />
          {future && <p className="text-[12.5px] text-[#8a948c] mt-3 text-center">Planned work — tick it off on the day</p>}
        </>}</>}
      </div>
      {!back && <PortalFoot me={me} />}
    </div>
  );
}

export const VetPortal = (p) => <JobsPortal kind="vet" {...p} />;
export const FarrierPortal = (p) => <JobsPortal kind="farrier" {...p} />;
export const ClippingPortal = (p) => <JobsPortal kind="clipping" {...p} />;
export const ChiropractorPortal = (p) => <JobsPortal kind="chiropractor" {...p} />;
export const PhysioPortal = (p) => <JobsPortal kind="physio" {...p} />;

// what HRI's results say about a horse that went racing: Ran (with its place) or Did not run
export function HriResult({ r, testid }) {
  if (!r || r.ran == null) return null;
  return <span className={`inline-block text-[11.5px] font-bold px-1.5 py-0.5 rounded-[6px] whitespace-nowrap ${r.ran ? "bg-[#e3f1e6] text-[#15803D]" : "bg-[#FEE4E2] text-[#B42318]"}`} data-testid={testid}>
    {r.ran ? `Ran${r.place ? ` · ${r.place}` : ""}` : "Did not run"}</span>;
}

export function Weight({ h, save }) {
  const [v, setV] = useState(h.weight_kg != null ? String(h.weight_kg) : "");
  const commit = () => {
    const n = parseFloat(v.replace(",", "."));
    if (!v.trim()) { if (h.weight_kg != null) save({ weight_kg: null }); return; }  // emptied: the wrong weight is cleared
    if (n === h.weight_kg) return;
    if (!(n >= 250 && n <= 800)) { toast.error("Enter the weight in kg (250–800)"); return; }
    save({ weight_kg: n });
  };
  return (
    <label className="flex items-center gap-1 shrink-0">
      <input value={v} onChange={(e) => setV(e.target.value)} onBlur={commit} onKeyDown={(e) => e.key === "Enter" && e.currentTarget.blur()} inputMode="decimal" placeholder="Weight"
        className="w-[76px] h-10 rounded-[10px] border border-[#cfd8cc] px-2 text-right text-[16px] font-semibold tnum focus:outline-none focus:border-[#1f3a2e]" data-testid={`trip-weight-${h.id}`} />
      <span className="text-[13px] text-[#6b746d]">kg</span>
    </label>
  );
}

// type to find a horse or person instead of scrolling the whole yard; picked ones stay listed with a cross to remove
export function PickSearch({ items, picked, onToggle, placeholder, tid, chip }) {
  const [q, setQ] = useState("");
  const n = q.trim().toLowerCase();
  const hits = n ? items.filter((x) => x.name.toLowerCase().split(/\s+/).some((w) => w.startsWith(n)) || x.name.toLowerCase().includes(n)) : [];
  const byId = Object.fromEntries(items.map((x) => [x.id, x]));
  return (
    <div className="space-y-1.5">
      {picked.length > 0 && <div className="flex flex-wrap gap-1.5">{picked.map((id) => (
        <button key={id} type="button" onClick={() => onToggle(id)} className={`${chip(true)} inline-flex items-center gap-1`} data-testid={`${tid}-selected-${id}`}>{byId[id]?.name || "…"}<X className="h-3.5 w-3.5" /></button>))}</div>}
      <input value={q} onChange={(e) => setQ(e.target.value)} placeholder={placeholder} autoComplete="off" className="w-full h-11 rounded-[10px] border border-[#cfd8cc] px-2.5 text-[16px]" data-testid={`${tid}-search`} />
      {n && <div className="flex flex-wrap gap-1.5 max-h-48 overflow-y-auto overscroll-contain">{hits.length ? hits.map((x) => (
        <button key={x.id} type="button" onClick={() => { onToggle(x.id); setQ(""); }} className={chip(picked.includes(x.id))} data-testid={`${tid}-${x.id}`}>{x.name}</button>))
        : <span className="text-[13px] text-[#6b746d]">No match</span>}</div>}
    </div>
  );
}

// a driver's own non-racing journey (e.g. horses to the veterinary hospital): the same trip record and ticks as racing
function NewTrip({ date, setDay }) {
  const [open, setOpen] = useState(false);
  const [f, setF] = useState({ destination: "", horse_ids: [], staff_ids: [], notes: "", total_km: "" });
  const [tripDate, setTripDate] = useState(date);
  useEffect(() => { setTripDate(date); }, [date]);
  const horses = useFetch(open ? "/portal/horses" : null, [open]);
  const staff = useFetch(open ? "/portal/staff" : null, [open]);
  const toggle = (k, id) => setF((x) => ({ ...x, [k]: x[k].includes(id) ? x[k].filter((y) => y !== id) : [...x[k], id] }));
  const cid = useRef(`trip-${crypto.randomUUID()}`);  // the same trip if saving is retried after losing signal
  const save = async () => {
    try {
      const res = (await api.post("/portal/transport/custom", { ...f, date: tripDate, client_id: cid.current, total_km: f.total_km ? parseFloat(f.total_km) : null })).data;
      cid.current = `trip-${crypto.randomUUID()}`;
      if (tripDate === date) setDay(res); else toast.success(`Trip added for ${tripDate}`);
      setTripDate(date);  // the next trip starts on the day being viewed again
      setOpen(false); setF({ destination: "", horse_ids: [], staff_ids: [], notes: "", total_km: "" });
    } catch (e) { toast.error(errMsg(e)); }
  };
  if (!open) return <button type="button" onClick={() => setOpen(true)} className="w-full h-11 rounded-[12px] border-2 border-dashed border-[#c9d4c4] text-[14.5px] font-semibold text-[#374151] flex items-center justify-center gap-2" data-testid="trip-new"><Plus className="h-4 w-4" />Add a non-racing trip</button>;
  const chip = (on) => `px-2.5 py-1.5 rounded-[9px] border text-[13.5px] ${on ? "bg-[#1f3a2e] text-white border-[#1f3a2e]" : "bg-white border-[#d9ddd3]"}`;
  return (
    <section className="rounded-[16px] bg-white border border-[#e7e8e1] p-3 space-y-2.5" data-testid="trip-new-form">
      <input type="date" value={tripDate} onChange={(e) => setTripDate(e.target.value)} className="w-full h-11 rounded-[10px] border border-[#cfd8cc] px-2.5 text-[15px]" data-testid="trip-new-date" />
      <input value={f.destination} onChange={(e) => setF({ ...f, destination: e.target.value })} placeholder="Destination (e.g. Fethard)" className="w-full h-11 rounded-[10px] border border-[#cfd8cc] px-2.5 text-[15px]" data-testid="trip-new-destination" />
      <p className="text-[12px] font-bold uppercase text-[#6b746d]">Horses</p>
      <PickSearch items={(horses.data || []).map((h) => ({ id: h.id, name: h.name }))} picked={f.horse_ids} onToggle={(id) => toggle("horse_ids", id)} placeholder="Search horses" tid="trip-new-horse" chip={chip} />
      <p className="text-[12px] font-bold uppercase text-[#6b746d]">Staff (optional)</p>
      <PickSearch items={(staff.data || []).map((s) => ({ id: s.user_id, name: s.name }))} picked={f.staff_ids} onToggle={(id) => toggle("staff_ids", id)} placeholder="Search staff" tid="trip-new-staff" chip={chip} />
      <input value={f.total_km} onChange={(e) => setF({ ...f, total_km: e.target.value })} inputMode="decimal" placeholder="Total trip km (optional)" className="w-full h-10 rounded-[10px] border border-[#cfd8cc] px-2.5 text-[15px]" data-testid="trip-new-miles" />
      <input value={f.notes} onChange={(e) => setF({ ...f, notes: e.target.value })} placeholder="Notes (optional)" className="w-full h-10 rounded-[10px] border border-[#cfd8cc] px-2.5 text-[15px]" data-testid="trip-new-notes" />
      <div className="flex gap-2"><button type="button" onClick={save} disabled={!f.destination.trim() || !f.horse_ids.length} className="flex-1 h-11 rounded-[12px] bg-[#1f3a2e] text-white font-semibold disabled:opacity-50" data-testid="trip-new-save">Add trip</button>
        <button type="button" onClick={() => setOpen(false)} className="h-11 px-4 text-[14px] font-semibold text-[#56625a]">Close</button></div>
    </section>
  );
}

export function TransportPortal({ me, back }) {
  const [date, setDate] = useDay();
  const { data, error, loading, setData } = useFetch(`/portal/transport?date=${date}`, [date], { every: 10000 });
  const setTrip = (t) => setData((d) => ({ ...d, trips: d.trips.map((x) => (x.id === t.id ? t : x)) }));
  const setDay = (d) => setData(d);
  const trips = data?.trips || [];
  return (
    <div className="max-w-[560px] mx-auto pb-32 bg-[#f8f7f2] min-h-[calc(100dvh-var(--sat))]" data-testid="transport-portal">
      <DailiesHeader title="Transport Dailies" date={date} setDate={setDate} back={back} backLabel="You" />
      <div className="px-4 pt-4 space-y-4">
        <ErrorNote error={error} />
        {data && !me?.transport_assigned && <NewTrip date={date} setDay={setDay} />}
        {loading && !data ? <Spinner /> : !trips.length ? <Empty testid="transport-empty">No trips on this day</Empty>
          : [["racing", "Racing trips"], ["custom", "Custom trips"]].map(([k, l]) => {
            const ts = trips.filter((t) => (t.kind === "custom" ? "custom" : "racing") === k);
            if (!ts.length) return null;
            const went = ts.reduce((n, t) => n + t.horses.filter((h) => h.went).length, 0), all = ts.reduce((n, t) => n + t.horses.length, 0);
            return (<div key={k} className="space-y-3" data-testid={`transport-section-${k}`}>
              <p className="flex items-baseline justify-between px-1 text-[13px] font-bold uppercase tracking-[0.05em] text-[#6b746d]"><span>{l} · {ts.length}</span><span className="normal-case tracking-normal font-semibold tnum" data-testid={`transport-section-${k}-count`}>{went}/{all} horses ticked</span></p>
              {ts.map((t) => <Journey key={t.id} t={t} date={date} setTrip={setTrip} setDay={setDay} future={date > data.today} same={ts.filter((x) => x.racecourse === t.racecourse).length > 1} fold={trips.length > 1 ? "closed" : "open"} me={me?.user_id} />)}
            </div>);
          })}
        {data && date > data.today && trips.length > 0 && <p className="text-[12.5px] text-[#8a948c] text-center">Planned — tick horses, weights and staff on the day</p>}
      </div>
      {!back && <PortalFoot me={me} />}
    </div>
  );
}

// the whole app for a visiting vet or a lorry driver: just their own dailies
export default function PortalApp({ me }) {
  const K = { vet: VetPortal, farrier: FarrierPortal, clipping: ClippingPortal, chiropractor: ChiropractorPortal, physio: PhysioPortal }[me.portal] || TransportPortal;
  return <K me={me} />;
}
