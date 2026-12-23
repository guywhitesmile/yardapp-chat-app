import { useEffect, useRef, useState } from "react";
import { useClerk } from "@clerk/react";
import { Check, LogOut, Truck, Stethoscope, Users, Hammer, Scissors, HeartPulse, Activity, Plus, X } from "lucide-react";
import { toast } from "sonner";
import { api, useFetch, errMsg, fmtTime, switchViewAs } from "@/lib/api";
import { signOutDevice } from "@/lib/reliability";
import { Spinner, ErrorNote } from "@/components/Shell";
import { DailiesHeader, useDay } from "@/pages/Dailies";
import { OutcomeMenu, OutcomeNote } from "@/components/OutcomeMenu";

const Tick = ({ on, onClick, testid, disabled }) => (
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
  return (
    <div className={`rounded-[14px] bg-white border border-[#e7e8e1] px-3 py-2.5 ${moved ? "opacity-70" : ""}`} data-testid={`${kind}-row-${r.row_id}`}>
      <div className="flex items-center gap-3">
        <Tick on={!!r.done} onClick={() => (r.done ? untick() : complete())} disabled={future || busy || moved || (!r.done && needs) || r.done?.via === "chats"} testid={`${kind}-tick-${r.row_id}`} />
        <div className="flex-1 min-w-0 leading-[1.25]">
          <b className="block text-[16.5px] font-bold text-[#18261e] break-words">{r.horses.filter(Boolean).join(", ") || "—"}</b>
          <span className="block text-[14px] text-[#374151]">{r.title}</span>
          <OutcomeNote r={r} testid={`${tid}-outcome`} />
          {r.last_seen && <span className="block text-[12.5px] text-[#6b746d]" data-testid={`${tid}-last-seen`}>{Object.values(r.last_seen).map(seenTxt).join(" · ")}</span>}
          {r.instructions && <span className="block text-[13px] text-[#56625a] italic" data-testid={`${tid}-instructions`}>{r.instructions}</span>}
          {r.done && <span className="block text-[13px] font-semibold text-[#15803D]" data-testid={`${kind}-done-${r.row_id}`}>Done · {r.done.done_by_name} {fmtTime(r.done.done_at)}{r.done.via === "chats" ? " (in Chats)" : ""}</span>}
          {r.done?.result && <span className="block text-[13px] text-[#18261e]" data-testid={`${tid}-result`}>Result: {r.done.result}</span>}
          {(r.done?.notes || r.pending?.notes) && <span className="block text-[13px] text-[#56625a]" data-testid={`${tid}-notes`}>Notes: {r.done?.notes || r.pending.notes}</span>}
          {!r.done && r.pending && <span className="block text-[13px] font-semibold text-[#B54708]" data-testid={`${tid}-pending`}>Results pending · {r.pending.pending_by_name} {fmtTime(r.pending.pending_at)}</span>}
        </div>
        <OutcomeMenu r={r} date={date} onDone={reload} onPending={J.results && !r.pending && !r.done && !future ? pending : null} testid={tid} />
      </div>
      {!r.done && !future && !moved && (
        <div className="mt-2 space-y-2 pl-14">
          {J.results && <textarea value={result} onChange={(e) => setResult(e.target.value)} rows={2} placeholder={r.result_required ? "Result / findings (required)" : "Findings (optional)"}
            className="w-full rounded-[10px] border border-[#cfd8cc] px-2.5 py-2 text-[15px] focus:outline-none focus:border-[#1f3a2e]" data-ya-draft={`${dk}|result`} data-testid={`${tid}-result-input`} />}
          <input value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="Notes (optional)" className="w-full h-10 rounded-[10px] border border-[#cfd8cc] px-2.5 text-[15px] focus:outline-none focus:border-[#1f3a2e]" data-ya-draft={`${dk}|notes`} data-testid={`${tid}-notes-input`} />
          {J.results && !r.pending && <button type="button" onClick={pending} disabled={busy} className="text-[13.5px] font-semibold text-[#B54708]" data-testid={`${tid}-pending-btn`}>Performed — results pending</button>}
          {needs && <p className="text-[12.5px] text-[#8a948c]">A result is needed before this can be ticked done</p>}
        </div>)}
    </div>
  );
}

// the visiting vet's read-only view of the same treatment lists as the main Dailies
function VetTreatments({ date }) {
  const { data, error, loading } = useFetch(`/portal/vet/treatments?date=${date}`, [date], { every: 15000 });
  const secs = data?.meds?.sections || [];
  if (loading && !data) return <Spinner />;
  return (
    <div className="space-y-3" data-testid="vet-treatments">
      <ErrorNote error={error} />
      <p className="text-[12.5px] text-[#8a948c]">View only — courses are changed and doses confirmed by authorised yard staff</p>
      {!secs.length ? <Empty testid="vet-treatments-empty">No treatments on this day</Empty> : secs.map((s) => (
        <section key={s.key} className="rounded-[14px] bg-white border border-[#e7e8e1]" data-testid={`vet-treatments-${s.key}`}>
          <h3 className="px-3 pt-2.5 pb-1 text-[13px] font-bold uppercase tracking-[0.05em] text-[#6b746d]">{s.label} · {s.rows.length}</h3>
          {s.rows.map((m) => (
            <div key={m.row_key} className="flex items-center justify-between gap-2 px-3 py-2 border-t border-[#eef0ea] text-[15px]">
              <span className="min-w-0"><b className="font-bold text-[#18261e]">{m.horse.name}</b> <span className="text-[#56625a]">{m.product}{m.doses > 1 ? ` · dose ${m.dose}/${m.doses}` : ""} · day {m.day_no}/{m.days}</span></span>
              <span className={`text-[12.5px] font-semibold ${m.adm ? "text-[#15803D]" : "text-[#8a948c]"}`}>{m.adm ? `${m.adm.status === "given" ? "Given" : "Not given"} · ${m.adm.by_name || ""}` : m.course_status === "scheduled" ? "Not yet recorded" : m.course_status}</span>
            </div>))}
        </section>))}
    </div>
  );
}

function JobsPortal({ kind, me, back }) {
  const [date, setDate] = useDay();
  const [tab, setTab] = useState("work");
  const { data, error, loading, setData, reload } = useFetch(`/portal/${kind}?date=${date}`, [date], { every: 10000 });
  const future = data && date > data.today;
  const setRow = (n) => setData((d) => ({ ...d, rows: d.rows.map((x) => (x.row_id === n.row_id ? n : x)) }));
  const rows = data?.rows || [];
  const J = JOB[kind];
  return (
    <div className="max-w-[560px] mx-auto pb-32 bg-[#f8f7f2] min-h-[calc(100dvh-var(--sat))]" data-testid={`${kind}-portal`}>
      <DailiesHeader title={J.title} date={date} setDate={setDate} back={back} backLabel="You" />
      <div className="px-4 pt-4">
        {kind === "vet" && <div className="flex gap-2 mb-3">{[["work", "Today's Veterinary Work"], ["treatments", "Treatments & Medications"]].map(([k, l]) => (
          <button key={k} type="button" onClick={() => setTab(k)} className={`flex-1 h-10 rounded-[10px] text-[13.5px] font-semibold border ${tab === k ? "bg-[#1f3a2e] text-white border-[#1f3a2e]" : "bg-white text-[#374151] border-[#d9ddd3]"}`} data-testid={`vet-tab-${k}`}>{l}</button>))}</div>}
        {tab === "treatments" ? <VetTreatments date={date} /> : <>
        <ErrorNote error={error} />
        {loading && !data ? <Spinner /> : !rows.length ? <Empty testid={`${kind}-empty`}>{J.empty}</Empty> : <>
          <p className="flex items-center gap-2 text-[14px] font-semibold text-[#56625a] mb-2" data-testid={`${kind}-progress`}><J.Icon className="h-4 w-4" />{rows.filter((r) => r.done).length}/{rows.length} done{data.pending ? ` · ${data.pending} results pending` : ""}</p>
          <div className="space-y-2">
            {rows.map((r) => <JobRow key={r.row_id} kind={kind} r={r} date={date} future={future} me={me} setRow={setRow} reload={reload} />)}
          </div>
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

function Weight({ h, save }) {
  const [v, setV] = useState(h.weight_kg != null ? String(h.weight_kg) : "");
  const commit = () => {
    const n = parseFloat(v.replace(",", "."));
    if (!v.trim() || n === h.weight_kg) return;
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

function Trip({ t, date, setTrip, setDay, future }) {
  const send = async (kind, id, body) => {
    try { setTrip((await api.post("/portal/transport/tick", { date, racecourse: t.racecourse, trip_id: t.id, kind, id, ...body })).data); } catch (e) { toast.error(errMsg(e)); }
  };
  const lorry = async (id, journey) => {
    try { setDay((await api.post("/portal/transport/journey", { date, racecourse: t.racecourse, horse_id: id, journey })).data); } catch (e) { toast.error(errMsg(e)); }
  };
  return (
    <section className="rounded-[16px] overflow-hidden bg-white border border-[#e7e8e1]" data-testid={`trip-${t.racecourse}${t.journey > 1 ? `-${t.journey}` : ""}`}>
      <div className="bg-[#2b3d57] px-4 py-3 text-white">
        <h2 className="text-[22px] font-extrabold tracking-[-0.2px]">{t.racecourse}{t.journey > 1 && <span className="text-white/70"> · lorry {t.journey}</span>}{t.kind === "custom" && <span className="text-white/70 text-[14px] font-semibold"> · own trip</span>}</h2>
        <p className="text-[13.5px] text-white/80" data-testid={`trip-miles-${t.racecourse}`}>{t.kind === "custom" ? "Non-racing journey" : t.miles_return != null ? `${t.miles_return} miles there & back (standard)` : "Distance not set yet"}
          {t.driver_miles && <span data-testid={`trip-driver-miles-${t.id}`}> · driver: {t.driver_miles.value} miles total</span>}</p>
      </div>
      <p className="flex items-center gap-1.5 px-4 pt-3 pb-1 text-[12px] font-bold uppercase tracking-[0.05em] text-[#6b746d]"><Truck className="h-3.5 w-3.5" />Horses on the lorry · {t.horses.filter((h) => h.went).length}/{t.horses.length}</p>
      {t.horses.map((h) => (
        <div key={h.id} className="flex items-center gap-3 px-4 py-2 border-t border-[#eef0ea]" data-testid={`trip-horse-${h.id}`}>
          <Tick on={!!h.went} onClick={() => send("horse", h.id, { went: !h.went })} disabled={future} testid={`trip-horse-tick-${h.id}`} />
          <b className="flex-1 min-w-0 text-[16px] font-bold text-[#18261e] truncate">{h.name} <HriResult r={h.hri} testid={`trip-hri-${h.id}`} /></b>
          {!future && <Weight h={h} save={(b) => send("horse", h.id, b)} />}
          {!h.went && h.weight_kg == null && (
            <select value={t.journey} onChange={(e) => lorry(h.id, Number(e.target.value))} aria-label="Lorry" className="h-8 rounded-[8px] border border-[#d9ddd3] bg-white text-[12.5px] text-[#56625a] px-1" data-testid={`trip-lorry-${h.id}`}>
              {[1, 2, 3].map((n) => <option key={n} value={n}>Lorry {n}</option>)}
            </select>)}
        </div>
      ))}
      <p className="flex items-center gap-1.5 px-4 pt-3 pb-1 text-[12px] font-bold uppercase tracking-[0.05em] text-[#6b746d] border-t border-[#e7e8e1]"><Users className="h-3.5 w-3.5" />Staff going · {t.staff.filter((s) => s.went).length}/{t.staff.length}</p>
      {!t.staff.length && <p className="px-4 pb-3 text-[14px] text-[#8a948c]">No staff named in the chat</p>}
      {t.staff.map((s) => (
        <div key={s.id} className="flex items-center gap-3 px-4 py-2 border-t border-[#eef0ea]" data-testid={`trip-staff-${s.id}`}>
          <Tick on={!!s.went} onClick={() => send("staff", s.id, { went: !s.went })} disabled={future} testid={`trip-staff-tick-${s.id}`} />
          <span className="flex-1 text-[16px] font-semibold text-[#18261e]">{s.name}</span>
        </div>
      ))}
      {t.notes.length > 0 && <p className="px-4 py-2.5 border-t border-[#e7e8e1] text-[13.5px] text-[#56625a]">{t.notes.join(" · ")}</p>}
      {!future && <TripFoot t={t} date={date} setDay={setDay} />}
    </section>
  );
}

// actual total trip mileage (kept beside the standard distance), and completion of a driver's own trip
function TripFoot({ t, date, setDay }) {
  const [miles, setMiles] = useState("");
  const post = async (url, body) => { try { setDay((await api.post(url, { date, trip_id: t.id, ...body })).data); } catch (e) { toast.error(errMsg(e)); } };
  return (
    <div className="flex flex-wrap items-center gap-2 px-4 py-2.5 border-t border-[#e7e8e1]">
      <input value={miles} onChange={(e) => setMiles(e.target.value)} inputMode="decimal" placeholder="Total trip miles" className="w-[130px] h-10 rounded-[10px] border border-[#cfd8cc] px-2 text-[15px]" data-testid={`trip-miles-input-${t.id}`} />
      <button type="button" onClick={() => { const n = parseFloat(miles); if (n >= 0) post("/portal/transport/miles", { miles: n }); }} className="h-10 px-3 rounded-[10px] border border-[#cfd8cc] text-[13.5px] font-semibold" data-testid={`trip-miles-save-${t.id}`}>Save miles</button>
      {t.kind === "custom" && (t.completed ? <span className="text-[13px] font-semibold text-[#15803D]" data-testid={`trip-completed-${t.id}`}>Completed · {t.completed.by}</span> : <>
        <button type="button" onClick={() => post("/portal/transport/custom/action", { action: "complete" })} className="h-10 px-3 rounded-[10px] bg-[#15803D] text-white text-[13.5px] font-semibold" data-testid={`trip-complete-${t.id}`}>Trip completed</button>
        <button type="button" onClick={() => post("/portal/transport/custom/action", { action: "cancel" })} className="h-10 px-3 text-[13.5px] font-semibold text-[#B42318]" data-testid={`trip-cancel-${t.id}`}>Cancel trip</button></>)}
    </div>
  );
}

// type to find a horse or person instead of scrolling the whole yard; picked ones stay listed with a cross to remove
function PickSearch({ items, picked, onToggle, placeholder, tid, chip }) {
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
  const [f, setF] = useState({ destination: "", horse_ids: [], staff_ids: [], notes: "", total_miles: "" });
  const [tripDate, setTripDate] = useState(date);
  useEffect(() => { setTripDate(date); }, [date]);
  const horses = useFetch(open ? "/portal/horses" : null, [open]);
  const staff = useFetch(open ? "/portal/staff" : null, [open]);
  const toggle = (k, id) => setF((x) => ({ ...x, [k]: x[k].includes(id) ? x[k].filter((y) => y !== id) : [...x[k], id] }));
  const cid = useRef(`trip-${crypto.randomUUID()}`);  // the same trip if saving is retried after losing signal
  const save = async () => {
    try {
      const res = (await api.post("/portal/transport/custom", { ...f, date: tripDate, client_id: cid.current, total_miles: f.total_miles ? parseFloat(f.total_miles) : null })).data;
      cid.current = `trip-${crypto.randomUUID()}`;
      if (tripDate === date) setDay(res); else toast.success(`Trip added for ${tripDate}`);
      setTripDate(date);  // the next trip starts on the day being viewed again
      setOpen(false); setF({ destination: "", horse_ids: [], staff_ids: [], notes: "", total_miles: "" });
    } catch (e) { toast.error(errMsg(e)); }
  };
  if (!open) return <button type="button" onClick={() => setOpen(true)} className="w-full h-11 rounded-[12px] border-2 border-dashed border-[#c9d4c4] text-[14.5px] font-semibold text-[#374151] flex items-center justify-center gap-2" data-testid="trip-new"><Plus className="h-4 w-4" />Add a non-racing trip</button>;
  const chip = (on) => `px-2.5 py-1.5 rounded-[9px] border text-[13.5px] ${on ? "bg-[#1f3a2e] text-white border-[#1f3a2e]" : "bg-white border-[#d9ddd3]"}`;
  return (
    <section className="rounded-[16px] bg-white border border-[#e7e8e1] p-3 space-y-2.5" data-testid="trip-new-form">
      <input type="date" value={tripDate} onChange={(e) => setTripDate(e.target.value)} className="w-full h-11 rounded-[10px] border border-[#cfd8cc] px-2.5 text-[15px]" data-testid="trip-new-date" />
      <input value={f.destination} onChange={(e) => setF({ ...f, destination: e.target.value })} placeholder="Destination (e.g. Fethard Veterinary Hospital)" className="w-full h-11 rounded-[10px] border border-[#cfd8cc] px-2.5 text-[15px]" data-testid="trip-new-destination" />
      <p className="text-[12px] font-bold uppercase text-[#6b746d]">Horses</p>
      <PickSearch items={(horses.data || []).map((h) => ({ id: h.id, name: h.name }))} picked={f.horse_ids} onToggle={(id) => toggle("horse_ids", id)} placeholder="Search horses" tid="trip-new-horse" chip={chip} />
      <p className="text-[12px] font-bold uppercase text-[#6b746d]">Staff (optional)</p>
      <PickSearch items={(staff.data || []).map((s) => ({ id: s.user_id, name: s.name }))} picked={f.staff_ids} onToggle={(id) => toggle("staff_ids", id)} placeholder="Search staff" tid="trip-new-staff" chip={chip} />
      <input value={f.total_miles} onChange={(e) => setF({ ...f, total_miles: e.target.value })} inputMode="decimal" placeholder="Total trip miles (optional)" className="w-full h-10 rounded-[10px] border border-[#cfd8cc] px-2.5 text-[15px]" data-testid="trip-new-miles" />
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
        {data && <NewTrip date={date} setDay={setDay} />}
        {loading && !data ? <Spinner /> : !trips.length ? <Empty testid="transport-empty">No trips on this day</Empty>
          : trips.map((t) => <Trip key={t.id} t={t} date={date} setTrip={setTrip} setDay={setDay} future={date > data.today} />)}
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
