import { useState } from "react";
import { useParams, useSearchParams } from "react-router-dom";
import { ChevronDown, ChevronRight, CalendarClock } from "lucide-react";
import { useFetch, todayDublin, fmtTime } from "@/lib/api";
import { Spinner, ErrorNote } from "@/components/Shell";
import { Sec, Item, OpSheet, STATE_LABEL, shortDate } from "@/components/v3";
import { GROUPS, DailiesHeader, useDay } from "@/pages/Dailies";
import { MedChecklist } from "@/components/MedChecklist";
import { HriResult, vetGroupOf, VET_PALETTE } from "@/pages/Portal";
import { Journey, Changes } from "@/components/JourneyEditor";
import { raceLine } from "@/components/StructuredInput";

// Henry's Veterinary Dailies: the vet portal's cards, one per procedure with its counts; outstanding first, done and moved work greyed in place
function VetCards({ rows, d, ...p }) {
  const groups = [];
  rows.forEach((r) => { const g = vetGroupOf(r); let x = groups.find((y) => y.name.toLowerCase() === g.toLowerCase()); if (!x) groups.push((x = { name: g, rows: [] })); x.rows.push(r); });
  return groups.map((g, i) => {
    const k = g.rows.map((r) => RANK(r.portal_done ? "reported_completed" : d?.past ? r.state_on_day : r.state, r));
    const n = [k.filter((x) => x === 1).length, k.filter((x) => x === 0).length, k.filter((x) => x === 2).length, k.filter((x) => x === 3).length];
    const sub = [n[0] && `${n[0]} to do`, n[1] && `${n[1]} results awaited`, n[2] && `${n[2]} done`, n[3] && `${n[3]} moved/cancelled`].filter(Boolean).join(" · ");
    return <JobCard key={g.name} title={g.name} sub={sub} color={VET_PALETTE[i % VET_PALETTE.length]} rows={g.rows} d={d} testid={`vet-daily-${g.name.toLowerCase().replace(/[^a-z0-9]+/g, "-")}`} {...p} />;
  });
}
// "Changes to arrangements": what a vet / farrier / clipper / physio / chiro (or the office) rescheduled or cancelled, told on the day it was due and the day it was changed
const WORK = { vet: "Vet", farriery: "Farrier", clipping: "Clipping", chiropractor: "Chiropractor", physio: "Physio" };
function ArrangementChanges({ items, date }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="mt-3 rounded-[14px] bg-white border border-[#F0C98A] overflow-hidden" data-testid="arrangement-changes">
      <button type="button" onClick={() => setOpen(!open)} aria-expanded={open} className="w-full flex items-center gap-2.5 px-4 h-11 text-left" data-testid="arrangement-changes-row">
        <CalendarClock className="h-[18px] w-[18px] shrink-0 text-[#B54708]" />
        <span className="flex-1 text-[15px] font-semibold text-[#18261e]">Changes to arrangements</span>
        <span className="h-[22px] min-w-[22px] px-1.5 rounded-full text-[12.5px] font-bold tnum flex items-center justify-center bg-[#B54708] text-white" data-testid="arrangement-changes-count">{items.length}</span>
        <ChevronDown className={`h-[18px] w-[18px] text-[#8a948c] transition-transform ${open ? "rotate-180" : ""}`} />
      </button>
      {open && items.map((c, i) => (
        <div key={`${c.op_id}-${i}`} className="px-4 py-2.5 border-t border-[#f3ede0] leading-tight" data-testid={`arrangement-change-${c.op_id}-${i}`}>
          <b className="block text-[15px] font-semibold text-[#18261e] break-words">{c.horses.filter(Boolean).join(", ")}</b>
          <span className="block text-[13px] text-[#4b5563]">{WORK[c.category] || "Work"} · {c.title}{c.from_date && c.from_date !== date ? ` · due ${shortDate(c.from_date)}` : ""}</span>
          <span className="block mt-0.5 text-[13px] font-semibold text-[#B54708]">{c.action === "reschedule" ? `Rescheduled to ${shortDate(c.to_date)}` : "Cancelled"}
            {` by ${c.by_as || ""}${c.by_as && c.by_name ? " · " : ""}${c.by_name || (c.by_as ? "" : "the office")}`}{c.reason ? ` · ${c.reason}` : ""}{c.at ? ` · ${shortDate(c.at)}` : ""}</span>
        </div>))}
    </div>
  );
}
// "rescheduled by vet · Dr Name" / "cancelled by farrier · Name" (or just the person when office staff did it)
const byWho = (verb, e) => `${verb} by ${e.by_as ? `${e.by_as}${e.by_name ? ` · ${e.by_name}` : ""}` : e.by_name || "the office"}`;
import { useMe } from "@/App";
import { Link } from "react-router-dom";
import { chatLink } from "@/components/horse/records";
import { scoops } from "@/components/StructuredInput";
import { OutcomeMenu, OutcomeNote } from "@/components/OutcomeMenu";

const dm = (d) => (d ? new Date(d + "T12:00:00").toLocaleDateString("en-IE", { day: "numeric", month: "short" }) : "");
const meta = (r) => [fmtTime(r.at), r.by, r.note].filter(Boolean).join(" · ");

// every Dailies card opens with a down chevron; it shows its count when closed
export function DropCard({ title, color, n, head, cols, testid, children, empty = "Nothing in the chats for this day", defaultOpen = false, sub, keep }) {
  const [open, setOpen] = useState(defaultOpen);
  const body = n ? <>
    {head && <div className={`grid ${cols} gap-x-2 px-4 py-2 bg-[#f3efe4] text-[12px] font-semibold text-[#6b746d] uppercase tracking-[0.04em]`}>{head.map((h, i) => <span key={h} className={i ? "text-right" : ""}>{h}</span>)}</div>}
    {children}
  </> : <p className="px-4 py-4 text-[14px] text-[#8a948c]" data-testid={`${testid}-empty`}>{empty}</p>;
  return (
    <section className="mt-4 rounded-[16px] overflow-hidden bg-white border border-[#e7e8e1] shadow-[0_1px_2px_rgba(0,0,0,0.04)]" data-testid={testid}>
      <button type="button" onClick={() => setOpen(!open)} className="w-full px-4 py-3 text-[22px] font-extrabold text-white tracking-[-0.2px] flex items-center gap-2 text-left" style={{ background: color }} aria-expanded={open} data-testid={`${testid}-toggle`}>
        <span className="flex-1 min-w-0">{title}{sub && <small className="block text-[13px] font-semibold text-white/80 tracking-normal">{sub}</small>}</span><span className="text-[15px] font-bold text-white/85 tnum" data-testid={`${testid}-count`}>{n}</span>
        <ChevronDown className={`h-5 w-5 text-white/85 transition-transform duration-200 ${open ? "rotate-180" : ""}`} />
      </button>
      {keep ? <div hidden={!open} data-testid={`${testid}-body`}>{body}</div> : open && body}
    </section>
  );
}

// one horse line inside a card, opening the chat message it came from
function CardRow({ r, cols = "grid-cols-[1fr_auto]", line, sub, right, testid }) {
  const to = chatLink(r);
  const body = <>
    <span className="min-w-0 leading-[1.25]"><b className="block text-[16px] font-bold text-[#18261e] break-words">{r.horse.name}</b>
      {line && <span className="block text-[14px] text-[#374151]">{line}</span>}
      {sub && <small className="block text-[12px] text-[#8a948c] truncate">{sub}</small>}</span>
    <span className="text-right">{right}</span>
  </>;
  const cls = `grid ${cols} gap-x-3 items-center px-4 py-2.5 border-t border-[#eef0ea]`;
  return to ? <Link to={to} className={`${cls} active:bg-[#f4f6f1] transition-colors`} data-testid={testid}>{body}</Link> : <div className={cls} data-testid={testid}>{body}</div>;
}

const Val = ({ children, warn, testid }) => <span className={`text-[15px] font-bold tnum whitespace-nowrap ${warn ? "text-[#B42318]" : "text-[#18261e]"}`} data-testid={testid}>{children}</span>;

const LV_COLS = "grid-cols-[1fr_76px_56px]";
function MonitoringCards({ c, leavers }) {
  return <>
    <DropCard title="Temperatures" color="#8a3324" n={c.temperatures.length} head={["Horse", "Temp"]} cols="grid-cols-[1fr_auto]" testid="temps-card">
      {c.temperatures.map((r) => <CardRow key={r.id} r={r} sub={meta(r)} right={<Val warn={r.high} testid={`temp-${r.id}`}>{r.value}°</Val>} testid={`temp-row-${r.id}`} />)}
    </DropCard>
    <DropCard title="Leavers" color="#6b4f1d" n={leavers.length} cols={LV_COLS} head={["Horse", "Left", "Temp"]} testid="leavers-card">
      {leavers.map((r) => (
        <Link key={r.id} to={chatLink(r) || "#"} className={`grid ${LV_COLS} gap-x-2 items-center px-4 py-2.5 border-t border-[#eef0ea] active:bg-[#f4f6f1] transition-colors`} data-testid={`leaver-row-${r.id}`}>
          <span className="min-w-0 leading-[1.25]"><b className="block text-[16px] font-bold text-[#18261e] break-words">{r.horse.name}</b>
            <small className="block text-[12px] text-[#8a948c] truncate">{meta({ ...r, at: r.reported_at })}</small></span>
          <span className="text-right text-[15px] font-semibold text-[#18261e] tnum whitespace-nowrap" data-testid={`leaver-left-${r.id}`}>{scoops(r.amount_left)}</span>
          <span className={`text-right text-[15px] font-bold tnum ${r.high ? "text-[#B42318]" : "text-[#18261e]"}`} data-testid={`leaver-temp-${r.id}`}>{r.temperature_c != null ? `${r.temperature_c}°` : "—"}</span>
        </Link>
      ))}
    </DropCard>
    <DropCard title="Left their oats behind" color="#7a5a2b" n={c.oats_left.length} testid="oats-card">
      {c.oats_left.map((r) => <CardRow key={r.id} r={r} sub={meta(r)} testid={`oats-row-${r.id}`}
        line={[r.amount ? `Left ${/^(1\/2|1|2|3)$/.test(r.amount) ? `${r.amount} scoop${["2", "3"].includes(r.amount) ? "s" : ""}` : r.amount}` : "Amount not known", r.temp != null && `${r.temp}°`].filter(Boolean).join(" · ")} />)}
    </DropCard>
    <DropCard title="Weights" color="#2b3d57" n={c.weights.length} head={["Horse", "Weight"]} cols="grid-cols-[1fr_auto]" testid="weights-card">
      {c.weights.map((r) => <CardRow key={r.id} r={r} testid={`weight-row-${r.id}`}
        sub={r.racing ? <span className="text-[#2b3d57] font-semibold" data-testid={`weight-racing-${r.id}`}>Racing weight{r.racecourse ? ` · ${r.racecourse}` : ""}</span> : meta(r)}
        right={r.requested ? <span className="text-[13px] font-semibold text-[#B45309]" data-testid={`weight-requested-${r.id}`}>Requested</span> : <Val testid={`weight-${r.id}`}>{Number(r.value)} kg</Val>} />)}
    </DropCard>
    <DropCard title="Bandages / Poultices" color="#3f5b4b" n={c.bandages.length} testid="bandages-card">
      {c.bandages.map((r) => <CardRow key={r.id} r={r} testid={`bandage-row-${r.id}`} line={[r.type, r.location, r.when, r.frequency].filter(Boolean).join(" · ")}
        sub={[r.status, r.last ? `${dm(r.start)} – ${dm(r.last)}` : dm(r.start), r.note].filter(Boolean).join(" · ")} />)}
    </DropCard>
    <DropCard title="Trot-ups" color="#4a3f6b" n={c.trot_ups.length} testid="trotups-card">
      {c.trot_ups.map((r) => <CardRow key={r.id} r={r} testid={`trotup-row-${r.id}`} sub={meta(r)}
        line={r.mode === "Result" ? `Result: ${r.result}` : `To trot up${r.when && r.when !== "Not specified" ? ` · ${r.when === "Specific time" ? r.time || "" : r.when.toLowerCase()}` : ""}`} />)}
    </DropCard>
  </>;
}

// Horse Services: Farrier and Clipping each as a card; ticked off in the farrier's / clipper's own Dailies
const RANK = (st, r) => (r.moved_to || ["cancelled", "confirmed_not_done"].includes(st) ? 3 : r.portal_done || ["reported_completed", "verified_completed"].includes(st) ? 2 : r.portal_pending ? 0 : 1);
function JobCard({ title, color, rows, d, onOpen, testid, reload, date, sub }) {
  const stOf = (r) => (r.portal_done ? "reported_completed" : d?.past ? r.state_on_day : r.state);
  return (
    <DropCard title={title} color={color} n={rows.length} testid={testid} sub={sub} keep>
      {[...rows].sort((a, b) => RANK(stOf(a), a) - RANK(stOf(b), b)).map((r) => {
        const done = r.portal_done;
        const st = stOf(r);
        return (
          <div key={r.row_id} className={`flex items-center border-t border-[#eef0ea] pr-1 transition-opacity ${RANK(st, r) >= 2 ? "opacity-60" : ""}`}>
          <button type="button" onClick={() => onOpen(r.op_id)} className="flex-1 min-w-0 flex items-center gap-3 px-4 py-2.5 text-left active:bg-[#f4f6f1]" data-testid={`${testid}-row-${r.row_id}`}>
            <span className="flex-1 min-w-0 leading-[1.25]"><b className="block text-[16px] font-bold text-[#18261e] break-words">{r.horses.filter(Boolean).join(", ") || "—"}</b>
              <span className="block text-[14px] text-[#374151]">{r.title}</span>
              <OutcomeNote r={r} testid={`${testid}-outcome-${r.row_id}`} />
              {!r.moved_to && <small className={`block text-[12.5px] font-semibold ${done ? "text-[#15803D]" : "text-[#8a948c]"}`} data-testid={`${testid}-status-${r.row_id}`}>
                {done ? `Done by ${done.word}${done.by ? ` · ${done.by}` : ""} ${fmtTime(done.at)}` : r.portal_pending ? `Results pending · ${r.portal_pending.word}${r.portal_pending.by ? ` · ${r.portal_pending.by}` : ""}` : STATE_LABEL[st] || st}</small>}
              {done?.result && <small className="block text-[12.5px] text-[#18261e]" data-testid={`${testid}-result-${r.row_id}`}>Result: {done.result}</small>}
              {(done?.notes || r.portal_pending?.notes) && <small className="block text-[12.5px] text-[#56625a]">Notes: {done?.notes || r.portal_pending.notes}</small>}</span>
            <ChevronRight className="h-4 w-4 text-[#C4C8CD] shrink-0" />
          </button>
          <OutcomeMenu r={r} date={date} onDone={reload} testid={`${testid}-${r.row_id}`} />
          </div>
        );
      })}
    </DropCard>
  );
}

const Went = ({ on }) => <span className={`text-[12px] font-bold ${on ? "text-[#15803D]" : on === false ? "text-[#B42318]" : "text-[#8a948c]"}`}>{on ? "Went" : on === false ? "Didn't go" : "Going"}</span>;

// Racing / Transport: one card per racecourse from Going Racing, updated as the driver ticks on the day
function TripCard({ t, date, reload }) {
  const a = t.assigned_driver || t.planned_driver;
  return (
    <DropCard title={t.racecourse} sub={t.cancelled ? "Cancelled" : t.completed ? "Completed" : null} color={t.cancelled ? "#6b746d" : "#2b3d57"} n={t.horses.length} testid={`daily-trip-${t.racecourse}${t.journey > 1 ? `-${t.journey}` : ""}`}>
      <p className="px-4 py-2 text-[13px] text-[#56625a] bg-[#f3efe4]" data-testid={`daily-trip-info-${t.racecourse}`}>{t.kind === "custom" ? "Custom trip" : t.km_return != null ? `${t.km_return} km there & back (standard)` : "Distance not set yet"}{t.driver_km ? ` · driver: ${t.driver_km.value} km total` : ""} · Driver: {t.driver || (a ? `${a.name} (assigned)` : "not recorded yet")}</p>
      {t.cancelled && <p className="px-4 py-2 bg-[#FEE4E2] text-[13.5px] font-semibold text-[#B42318]" data-testid={`daily-trip-cancelled-${t.id}`}>Cancelled · {t.cancelled.reason} · {t.cancelled.by}</p>}
      {t.completed && <p className="px-4 py-2 text-[13px] font-semibold text-[#15803D]" data-testid={`daily-trip-completed-${t.id}`}>Completed by {t.completed.by} · {fmtTime(t.completed.at)}</p>}
      {t.horses.map((h) => (
        <div key={h.id} className="flex items-center gap-3 px-4 py-2.5 border-t border-[#eef0ea]" data-testid={`daily-trip-horse-${h.id}`}>
          <span className="flex-1 min-w-0 leading-[1.25]"><b className="block text-[16px] font-bold text-[#18261e] break-words">{h.name}</b>
            <span className="flex flex-wrap items-center gap-x-2 mt-0.5"><Went on={h.went} />{raceLine(h) && <span className="text-[12px] font-medium text-[#6b746d]" data-testid={`daily-trip-race-time-${h.id}`}>{raceLine(h)}</span>}<HriResult r={h.hri} testid={`daily-trip-hri-${h.id}`} /></span>
            {h.reason && <small className="block text-[12.5px] text-[#B42318]" data-testid={`daily-trip-reason-${h.id}`}>{h.reason}</small>}</span>
          {h.weight_kg != null && <span className="text-right leading-tight"><Val testid={`daily-trip-weight-${h.id}`}>{h.weight_kg} kg</Val><small className="block text-[11.5px] text-[#8a948c]">Racing weight</small></span>}
        </div>
      ))}
      <p className="px-4 pt-3 pb-1 text-[12px] font-bold uppercase tracking-[0.05em] text-[#6b746d] border-t border-[#e7e8e1]">Staff going</p>
      {!t.staff.length && <p className="px-4 pb-3 text-[14px] text-[#8a948c]">No staff named in the chat</p>}
      {t.staff.map((s) => (
        <div key={s.id} className="flex items-center gap-3 px-4 py-2 border-t border-[#eef0ea]" data-testid={`daily-trip-staff-${s.id}`}>
          <span className="flex-1 text-[15.5px] font-semibold text-[#18261e]">{s.name}</span><Went on={s.went} />
        </div>
      ))}
      {t.notes.length > 0 && <p data-testid={`daily-trip-notes-${t.id}`} className="px-4 py-2.5 border-t border-[#e7e8e1] text-[13.5px] text-[#56625a]">{t.notes.join(" · ")}</p>}
      <Changes t={t} tid="daily-trip-history" />
      <ManageJourney t={t} date={date} reload={reload} />
    </DropCard>
  );
}

// Henry / racing office: open the same journey editor the driver uses (reassign, cancel, correct after completion)
function ManageJourney({ t, date, reload }) {
  const me = useMe();
  const [open, setOpen] = useState(false);
  const { data, setData } = useFetch(open ? `/portal/transport?date=${date}` : null, [open, date]);
  if (!me || !OFFICE.has(me.role)) return null;
  const j = data?.trips?.find((x) => x.id === t.id);
  const setDay = (d) => { setData(d); reload(); };
  return (
    <div className="border-t border-[#e7e8e1] bg-[#f8f7f2]">
      <button type="button" onClick={() => setOpen(!open)} className="w-full px-4 py-2.5 text-left text-[13.5px] font-semibold text-[#1f3a2e]" data-testid={`daily-trip-manage-${t.id}`}>{open ? "Close" : t.completed ? "Correct journey" : "Manage journey"}</button>
      {open && j && <div className="p-3 pt-0"><Journey t={j} date={date} setTrip={(x) => setDay({ ...data, trips: data.trips.map((y) => (y.id === x.id ? x : y)) })} setDay={setDay} future={date > data.today} same /></div>}
    </div>
  );
}
const OFFICE = new Set(["admin", "trainer", "racing_office"]);

const SECTIONS = [
  ["Needs checking", (s, r) => !r.moved_to && (r.abnormal || r.needs_review || s === "unconfirmed")], ["Done", (s) => s === "reported_completed" || s === "verified_completed"],
  ["Rescheduled", (s, r) => !!r.moved_to],
  ["Planned", (s) => ["planned", "rescheduled", "instructed", "mixed"].includes(s)], ["Noted", (s) => s === "observed"],
  ["Cancelled or not done", (s) => s === "cancelled" || s === "confirmed_not_done"], ["Not reported yet", (s) => s === "not_yet_reported"],
];

function when(r, date) {
  if (r.precision === "time" && r.at) return `${r.date === date ? "" : shortDate(r.date) + ", "}${fmtTime(r.at)}`;
  return r.date && r.date !== date ? shortDate(r.date) : r.date === date || r.precision === "reported" ? "Time not stated" : "Date not stated";
}

function OpRows({ rows, d, date, onOpen, reload }) {
  const st = (r) => (r.portal_done ? "reported_completed" : d?.past ? r.state_on_day : r.state);  // ticked off by the vet in their portal counts as done
  const used = new Set();
  return SECTIONS.map(([name, test]) => {
    const list = rows.filter((r) => !used.has(r.row_id || r.op_id) && test(st(r), r));
    list.forEach((r) => used.add(r.row_id || r.op_id));
    if (!list.length) return null;
    return (<div key={name} data-testid={`category-section-${name.split(" ")[0].toLowerCase()}`}>
      <Sec>{name}</Sec>
      {list.map((r) => (
        <div key={r.row_id || r.op_id} className="flex items-center">
        <div className="flex-1 min-w-0">
        <Item testid={`op-row-${r.row_id || r.op_id}`} onClick={() => onOpen(r.op_id)} title={r.horses.filter(Boolean).join(", ") + (r.partial ? " (+ others)" : "") || "—"}
          line={r.title + (r.portal_done?.result ? ` — result: ${r.portal_done.result}` : "") + (r.portal_done?.notes || r.portal_pending?.notes ? ` — notes: ${r.portal_done?.notes || r.portal_pending.notes}` : "")} muted={["planned", "rescheduled", "instructed"].includes(st(r))} strike={st(r) === "cancelled"}
          warn={r.course_note || (r.moved_to ? `Rescheduled to ${shortDate(r.moved_to.to_date)} · ${r.moved_to.reason}` : r.abnormal ? "Above the yard's temperature threshold" : r.needs_review ? "Messages disagree — check" : st(r) === "unconfirmed" ? STATE_LABEL.unconfirmed : null)}
          meta={`${when(r, date)}${r.moved_from ? ` · moved from ${shortDate(r.moved_from.from_date)}` : ""}${r.last_outcome && ["cancel", "not_done"].includes(r.last_outcome.action) ? ` · ${r.last_outcome.reason}` : ""}${d.past && r.state !== r.state_on_day ? ` · later: ${STATE_LABEL[r.state] || r.state}` : ""}`}
          tag={r.portal_done ? `done by ${r.portal_done.word}${r.portal_done.by ? ` · ${r.portal_done.by}` : ""}` : r.moved_to ? byWho("rescheduled", r.moved_to) : r.last_outcome?.action === "cancel" && st(r) === "cancelled" ? byWho("cancelled", r.last_outcome) : r.portal_pending ? "results pending" : r.verification === "verified" ? "verified" : ["reported_completed"].includes(st(r)) ? "reported, not verified" : null} />
        </div>
        <OutcomeMenu r={r} date={date} onDone={reload} testid={`op-${r.row_id || r.op_id}`} />
        </div>
      ))}
    </div>);
  });
}

export default function DailyCategory() {
  const { group, sub } = useParams();
  const [date, setDate] = useDay();
  const [qp] = useSearchParams();
  const [open, setOpen] = useState(qp.get("op"));  // opened from Requires Attention: straight to that exact piece of work
  const meds = group === "treatments";
  const { data: d, error, loading, reload } = useFetch(meds ? null : `/dailies2?date=${date}`, [date], { every: 10000 });
  const label = (GROUPS.find(([k]) => k === group) || [])[1] || "Other";
  const all = d?.groups?.[group] || [];
  const svc = group === "services";
  const farrier = svc ? all.filter((r) => r.category === "farriery") : [];
  const clipping = svc ? all.filter((r) => r.category === "clipping") : [];
  const chiro = svc ? all.filter((r) => r.category === "chiropractor") : [];
  const physio = svc ? all.filter((r) => r.category === "physio") : [];
  const vet = group === "veterinary" ? all.filter((r) => r.category === "vet" && r.row_id) : [];
  const rows = svc ? all.filter((r) => !["farriery", "clipping", "chiropractor", "physio"].includes(r.category)) : all.filter((r) => !vet.includes(r));
  const trips = group === "racing_movements" ? d?.trips || [] : [];
  const cards = group === "monitoring" && d?.cards;
  const q = date === todayDublin() ? "" : `?date=${date}`;
  return (
    <div className="max-w-[560px] mx-auto pb-32 bg-[#f8f7f2] min-h-[calc(100dvh-var(--sat))]" data-testid={`daily-category-${group}${sub ? `-${sub}` : ""}`}>
      <DailiesHeader title={label} date={date} setDate={setDate} back={sub ? `/dailies/c/${group}${q}` : `/dailies${q}`} backLabel={sub ? "Back" : "Dailies"} />
      <div className={meds ? "" : "px-4"}>
        <ErrorNote error={error} />
        {meds ? <MedChecklist date={date} only={sub} /> : loading && !d ? <Spinner /> : d && <>
          {cards && <MonitoringCards c={cards} leavers={d.leavers || []} />}
          {(d.changes?.[group] || []).length > 0 && <ArrangementChanges items={d.changes[group]} date={date} />}
          {svc && <JobCard title="Farrier" color="#5b4a3a" rows={farrier} d={d} onOpen={setOpen} testid="farrier-card" reload={reload} date={date} />}
          {svc && <JobCard title="Clipping" color="#3d4a5c" rows={clipping} d={d} onOpen={setOpen} testid="clipping-card" reload={reload} date={date} />}
          {svc && <JobCard title="Chiropractor" color="#4a3d5c" rows={chiro} d={d} onOpen={setOpen} testid="chiropractor-card" reload={reload} date={date} />}
          {svc && <JobCard title="Physio" color="#3d5c55" rows={physio} d={d} onOpen={setOpen} testid="physio-card" reload={reload} date={date} />}
          {vet.length > 0 && <VetCards rows={vet} d={d} onOpen={setOpen} reload={reload} date={date} />}
          {trips.map((t) => <TripCard key={t.id || t.racecourse} t={t} date={date} reload={reload} />)}
          <OpRows rows={rows} d={d} date={date} onOpen={setOpen} reload={reload} />
          {rows.length > 0 && <p className="text-[12px] text-[#8a948c] mt-5 text-center">Tap any item for the messages, charges and history</p>}
          {!rows.length && !vet.length && !cards && !svc && !trips.length && <p className="text-[15px] text-[#56625a] mt-6" data-testid="category-empty">{(d.changes?.[group] || []).length ? "No other work recorded for this day. " : "Nothing recorded for this day. "}That doesn't mean nothing happened — only what was mentioned in the chats is here.</p>}
        </>}
      </div>
      <OpSheet id={open} onClose={() => setOpen(null)} />
    </div>
  );
}
