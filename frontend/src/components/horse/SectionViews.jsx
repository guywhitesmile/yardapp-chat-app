import { createContext, useContext, useState } from "react";
import { Link } from "react-router-dom";
import { ChevronRight, ChevronDown, MessageCircle, FileText } from "lucide-react";
import { ResponsiveContainer, LineChart, Line, XAxis, YAxis, Tooltip, CartesianGrid } from "recharts";
import { fmtDT } from "@/lib/api";
import { shortDate } from "@/components/v3";
import { kindOf, stateOf, chatLink, opChat, medGroups, series, obsSection, lifeLines, pillOf, vetProc, svcName } from "@/components/horse/records";
import { typeDef, formSummary } from "@/components/StructuredInput";

const dm = (d) => (d ? new Date(d.slice(0, 10) + "T12:00:00").toLocaleDateString("en-IE", { day: "numeric", month: "short" }) : "—");
const dmy = (d) => (d ? d.slice(0, 10).split("-").reverse().map(Number).join("/") : "—");
const fmtClock = (iso) => new Date(iso).toLocaleTimeString("en-IE", { hour: "2-digit", minute: "2-digit", timeZone: "Europe/Dublin" });
const live = (xs) => (xs || []).filter((x) => !x.withdrawn);
export const Sub = ({ children }) => <p className="text-[12px] font-bold text-[#6B7280] uppercase tracking-wide mt-5 mb-1.5">{children}</p>;
export const HasExtra = createContext(false);
const Empty = ({ children }) => (useContext(HasExtra) ? null : <p className="text-[14px] text-[#9CA3AF] py-2">{children}</p>);
const Pill = ({ k }) => <span className={`text-[11.5px] font-semibold px-2 py-0.5 rounded-full shrink-0 ${k.cls}`}>{k.label}</span>;
const PALETTE = ["#1f3a2e", "#2b3d57", "#8a3324", "#5b4a3a", "#4a3f6b", "#3d5c55", "#6b4f1d", "#3d4a5c"];  // the Dailies / portal card colours
const slug = (s) => s.toLowerCase().replace(/[^a-z0-9]+/g, "-");

// one dropdown card per procedure, service or medication, like the Dailies: every time it was done, newest first
function RecCard({ g, color, atLabel, top }) {
  const [open, setOpen] = useState(false);
  const day = new Date().toLocaleDateString("en-CA", { timeZone: "Europe/Dublin" });
  const next = g.items.filter((x) => (x.at || "").slice(0, 10) > day).at(-1)?.at;
  const last = g.items.find((x) => x.at && x.at.slice(0, 10) <= day)?.at;
  const n = g.items.length;
  return (
    <section className="mt-3 rounded-[16px] overflow-hidden bg-white border border-[#e7e8e1] shadow-[0_1px_2px_rgba(0,0,0,0.04)]" data-testid={`rec-card-${slug(g.name)}`}>
      <button type="button" onClick={() => setOpen(!open)} aria-expanded={open} className="w-full px-4 py-3 flex items-center gap-2 text-left text-white" style={{ background: color }} data-testid={`rec-card-${slug(g.name)}-toggle`}>
        <span className="flex-1 min-w-0"><b className="block text-[19px] font-extrabold tracking-[-0.2px] leading-tight break-words">{g.name}</b>
          <small className="block text-[13px] font-semibold text-white/80">{[g.flag, `${n} record${n === 1 ? "" : "s"}`, next && `next ${shortDate(next)}`, last && `${atLabel} ${shortDate(last)}`].filter(Boolean).join(" · ")}</small></span>
        <span className="text-[15px] font-bold text-white/85 tnum" data-testid={`rec-card-${slug(g.name)}-count`}>{n}</span>
        <ChevronDown className={`h-5 w-5 text-white/85 transition-transform duration-200 ${open ? "rotate-180" : ""}`} />
      </button>
      {open && <div className="px-4" data-testid={`rec-card-${slug(g.name)}-body`}>{top}{g.items.map((x) => x.el)}</div>}
    </section>
  );
}

function Grouped({ items, empty, rank, atLabel = "last", fixed }) {
  const gs = [];
  items.forEach((x) => { let g = gs.find((y) => y.key === x.group.toLowerCase()); if (!g) gs.push((g = { key: x.group.toLowerCase(), name: x.group, items: [] })); g.items.push(x); });
  gs.forEach((g) => { g.items.sort((a, b) => (b.at || "").localeCompare(a.at || "")); g.flag = rank?.(g)?.[1]; });
  gs.sort((a, b) => (fixed ? (fixed[a.name]?.rank ?? 99) - (fixed[b.name]?.rank ?? 99) : 0) || (rank ? rank(a)[0] - rank(b)[0] : 0) || (b.items[0].at || "").localeCompare(a.items[0].at || ""));
  if (!gs.length) return <Empty>{empty}</Empty>;
  return gs.map((g, i) => <RecCard key={g.key} g={g} color={fixed?.[g.name]?.color || PALETTE[i % PALETTE.length]} atLabel={atLabel} top={fixed?.[g.name]?.top} />);
}
const structTitle = (e) => (e.type === "stomach_scope" ? "Stomach scope" : e.type === "vet_board" ? e.values?.procedure : e.type === "other_medication" ? e.values?.product : e.type_label) || e.type_label || "Record";
const structItems = (h, section, group) => structFor(h, section).map((e) => ({ group: group(e), at: e.values?.date || e.values?.start || e.reported_at, el: <StructRow key={e.id} e={e} /> }));
const opAt = (o) => o.occurred_date || o.reported_at;

export function ChatLink({ to, testid }) {
  if (!to) return null;
  return <Link to={to} onClick={(e) => e.stopPropagation()} className="inline-flex items-center gap-1 text-[12.5px] font-semibold text-[#1f8a44]" data-testid={testid}><MessageCircle className="h-3.5 w-3.5" />Original message</Link>;
}

export function OpRow({ op, hid, onOpen }) {
  const st = stateOf(op, hid);
  const when = op.occurred_precision === "time" && op.occurred_at ? fmtDT(op.occurred_at) : op.occurred_date ? shortDate(op.occurred_date) : `reported ${fmtDT(op.reported_at)}`;
  return (
    <button onClick={() => onOpen(op.id)} className="w-full text-left py-3 border-b border-[#F0F1F3] flex items-start gap-3" data-testid={`rec-op-${op.id}`}>
      <span className="flex-1 min-w-0">
        <span className="block text-[15px] font-medium leading-snug">{op.title}</span>
        {lifeLines(op.outcomes, hid).map((l, i) => <span key={i} className="block text-[13px] text-[#9A3412]" data-testid={`rec-op-${op.id}-life-${i}`}>{l}</span>)}
        <span className="flex items-center gap-3 mt-1"><small className="text-[12.5px] text-[#6B7280]">{when}</small><ChatLink to={opChat(op)} /></span>
      </span>
      <Pill k={pillOf(op, st, hid)} />
    </button>
  );
}

const COURSE_PILL = {
  scheduled: { label: "Treatment scheduled", cls: "bg-[#E7F6EC] text-[#166534]" }, not_scheduled: { label: "Treatment instructed", cls: "bg-white text-[#4B5563] ring-1 ring-[#D1D5DB]" },
  duplicate: { label: "Duplicate — not scheduled", cls: "bg-[#FEF3C7] text-[#92400E]" }, cancelled: { label: "Treatment cancelled", cls: "bg-[#F3F4F6] text-[#6B7280]" },
  frequency_unclear: { label: "Needs clarification", cls: "bg-[#FDF3E7] text-[#7C4A12]" },
};
const DAY = {
  given: ["Administration confirmed", "text-[#15803D]"], not_given: ["Reported not given", "text-[#4B5563]"], not_confirmed: ["Administration not confirmed", "text-[#B45309]"],
  due: ["Due today", "text-[#18261e]"], scheduled: ["Scheduled", "text-[#9CA3AF]"],
};

// one line per day of a Dailies course: an instruction is never shown as a dose given
function CourseLog({ c, id }) {
  return (
    <span className="block mt-2 rounded-[10px] bg-[#F7F8F6] px-2.5 py-1.5" data-testid={`course-log-${id}`}>
      {c.status === "frequency_unclear" ? <small className="block text-[12px] font-semibold text-[#7C4A12]" data-testid={`course-unclear-${id}`}>Not scheduled — needs someone who can amend medication to confirm how often</small>
        : <small className="block text-[12px] text-[#6B7280]">{c.given}{c.open_ended ? "" : `/${c.total}`} confirmed{c.open_ended ? " · ongoing until stopped" : ""} · instructed by {c.issued_by_name || "chat"}{c.amended ? " · dates amended" : ""}</small>}
      {c.history.filter((h) => h.action !== "issued").map((h, i) => (
        <small key={i} className="block text-[12px] text-[#92400E]" data-testid={`course-change-${id}-${i}`}>{h.action === "amended" ? `Amended by ${h.by_name}: ${dm(h.from.start_date)}–${h.from.last_date ? dm(h.from.last_date) : "ongoing"} → ${dm(h.start_date)}–${h.last_date ? dm(h.last_date) : "ongoing"}` : h.action === "clarified" ? `Clarified by ${h.by_name}: ${h.frequency}${h.dose ? ` · ${h.dose}` : ""} (was “${h.from?.frequency || "no frequency"}”)` : `Cancelled by ${h.by_name}: ${h.reason}`}</small>))}
      {c.days.map((d) => {
        const [l, cls] = DAY[d.state] || [d.state, ""];
        return (<span key={`${d.date}-${d.dose}`} className="flex justify-between gap-2 text-[12.5px] py-[1px]" data-testid={`course-day-${id}-${d.date}${c.doses > 1 ? `-${d.dose}` : ""}`}>
          <span className="text-[#4B5563] tnum shrink-0 whitespace-nowrap">{dm(d.date)}{c.doses > 1 ? ` · dose ${d.dose}` : ""}{d.outside_schedule ? " (outside current dates)" : ""}</span>
          <span className={`font-semibold ${cls} text-right`}>{l}{d.adm?.tubes ? ` · ${d.adm.tubes} tube${d.adm.tubes === 1 ? "" : "s"}` : ""}{d.adm ? ` · ${d.adm.by_name} ${d.adm.administered_at ? fmtClock(d.adm.administered_at) : "(time not recorded)"}` : ""}</span>
        </span>);
      })}
    </span>
  );
}

function MedRow({ t, onOpen }) {
  const [open, setOpen] = useState(false);  // the day-by-day doses fold away under "Dose <start> to <last>"
  const reported = t.status === "draft";
  const ended = t.course_log?.status === "scheduled" && t.end_date && t.end_date.slice(0, 10) < new Date().toISOString().slice(0, 10);
  const given = t.course_log?.status === "scheduled" && (t.course_log.given || 0) > 0;
  const pill = ["withdrawn", "stopped"].includes(t.status) ? { label: t.status === "stopped" ? "Course stopped" : "Withdrawn · earlier doses kept", cls: "bg-[#F3F4F6] text-[#6B7280]" }
    : t.course_log ? (ended ? { label: "Course finished", cls: "bg-[#F3F4F6] text-[#374151]" } : given ? { label: "Course in progress", cls: "bg-[#E7F6EC] text-[#166534]" } : COURSE_PILL[t.course_log.status]) : null;
  return (
    <button onClick={() => t.op_id && onOpen(t.op_id)} className="w-full text-left py-3 border-b border-[#F0F1F3]" data-testid={`rec-med-${t.id}`}>
      <span className="flex items-center justify-between gap-2"><b className="text-[15.5px]">{t.product}</b><Pill k={pill || (reported ? { label: "Instruction · reported", cls: "bg-white text-[#4B5563] ring-1 ring-[#D1D5DB]" } : { label: (t.status || "").replaceAll("_", " ") || "Recorded", cls: "bg-[#EEF2FF] text-[#3730A3]" })} /></span>
      <span className="grid grid-cols-2 gap-2 mt-1.5 text-[13.5px]">
        <span><small className="block text-[11.5px] text-[#6B7280]">Start</small>{dm(t.start_date)}</span>
        <span><small className="block text-[11.5px] text-[#6B7280]">Last day</small>{t.end_date ? <b className="text-[#B42318]">{dm(t.end_date)}</b> : <b className="text-[#374151]">Ongoing</b>}</span>
      </span>
      {[t.dose && `${t.dose}${t.unit || ""}`, t.route, t.frequency, t.notes].filter(Boolean).length > 0 && <small className="block mt-1 text-[13px] text-[#4B5563]">{[t.dose && `${t.dose}${t.unit || ""}`, t.route, t.frequency, t.notes].filter(Boolean).join(" · ")}</small>}
      <span className="block mt-1"><ChatLink to={chatLink(t.source)} /></span>
      {t.course_log && <span role="button" tabIndex={0} aria-expanded={open} onClick={(e) => { e.stopPropagation(); setOpen(!open); }}
        className="mt-2 flex items-center gap-1.5 text-[14px] font-semibold text-[#1f3a2e]" data-testid={`course-expand-${t.id}`}>
        <span className="tnum">Dose {dmy(t.start_date)} to {t.end_date ? dmy(t.end_date) : "ongoing"}</span>
        <ChevronDown className={`h-4 w-4 shrink-0 transition-transform duration-200 ${open ? "rotate-180" : ""}`} />
        <small className="ml-auto text-[12.5px] font-medium text-[#6B7280] tnum">{t.course_log.given}{t.course_log.open_ended ? "" : `/${t.course_log.total}`} confirmed</small></span>}
      {t.course_log && open && <CourseLog c={t.course_log} id={t.id} />}
    </button>
  );
}

export function Medication({ h, ops, hid, onOpen }) {
  const g = medGroups(live(h.treatments));
  const other = ops.filter((o) => !(o.links || []).some((l) => l.collection === "treatment_instructions"));
  const name = (s) => (s || "").trim() || "Medication";
  const items = [
    ...[["current", g.current], ["upcoming", g.upcoming], ["previous", g.previous], ["cancelled", g.cancelled]].flatMap(([st, xs]) => xs.map((t) => ({
      group: name(t.product), at: t.start_date, st, el: <MedRow key={t.id} t={t} onOpen={onOpen} /> }))),
    ...other.map((o) => ({ group: o.title && o.title.split(/ [·—-] /)[0].length <= 24 ? o.title.split(/ [·—-] /)[0] : "Other medication messages", at: opAt(o), el: <OpRow key={o.id} op={o} hid={hid} onOpen={onOpen} /> })),
    ...structItems(h, "medication", (e) => name(structTitle(e))),
  ];
  const rank = (x) => (x.items.some((i) => i.st === "current") ? [0, "Running"] : x.items.some((i) => i.st === "upcoming") ? [1, "Upcoming"] : [2, null]);
  return (<>
    <Grouped items={items} rank={rank} atLabel="started" empty="Nothing recorded from the chats yet." />
    <p className="text-[12px] text-[#9CA3AF] mt-4">Medication from the chats is a reported instruction or period, not confirmation that a dose was given.</p>
  </>);
}

export function Graph({ data, unit, testid }) {
  if (data.length < 2) return null;
  const day = (d) => new Date(d.at).toLocaleDateString("en-IE", { timeZone: "Europe/Dublin", day: "numeric", month: "short" });
  const sameDay = new Set(data.map(day)).size < data.length;
  const pts = data.map((d) => ({ x: sameDay ? `${day(d)} ${new Date(d.at).toLocaleTimeString("en-IE", { timeZone: "Europe/Dublin", hour: "2-digit", minute: "2-digit" })}` : day(d), v: d.v }));
  const vs = data.map((d) => d.v), step = unit === "°" ? 0.5 : 5;
  const lo = Math.floor((Math.min(...vs) - step / 2) / step) * step, hi = Math.ceil((Math.max(...vs) + step / 2) / step) * step;
  const ticks = []; for (let t = lo; t <= hi + 1e-9; t += step) ticks.push(Number(t.toFixed(2)));
  return (
    <div className="h-[150px] -ml-3 mt-1" data-testid={testid}>
      <ResponsiveContainer width="100%" height="100%" initialDimension={{ width: 340, height: 150 }}>
        <LineChart data={pts} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
          <CartesianGrid stroke="#F0F1F3" vertical={false} />
          <XAxis dataKey="x" tick={{ fontSize: 11, fill: "#9CA3AF" }} tickLine={false} axisLine={false} minTickGap={18} />
          <YAxis domain={[lo, hi]} ticks={ticks} tick={{ fontSize: 11, fill: "#9CA3AF" }} tickLine={false} axisLine={false} width={40} tickFormatter={(v) => (step < 1 ? Number(v).toFixed(1) : v)} />
          <Tooltip formatter={(v) => [`${v}${unit}`, ""]} separator="" contentStyle={{ borderRadius: 12, fontSize: 12 }} />
          <Line type="monotone" dataKey="v" stroke="#BE123C" strokeWidth={2.2} dot={{ r: 3 }} isAnimationActive={false} />
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}

// a Horse Monitoring line laid out like the Dailies: when on the left, the reading or detail on the far right
const MonRow = ({ at, sub, value, link, op, onOpen, testid, pill }) => (
  <button onClick={() => op && onOpen?.(op)} className="w-full text-left py-2.5 border-b border-[#F0F1F3] last:border-0 flex items-start gap-3" data-testid={testid}>
    <span className="min-w-0 shrink-0 max-w-[48%]"><span className="block text-[14.5px] text-[#18261e] tnum">{fmtDT(at)}</span>
      {sub && <small className="block text-[12px] text-[#6B7280]">{sub}</small>}<span className="block mt-0.5"><ChatLink to={link} /></span></span>
    <span className="flex-1 min-w-0 text-right"><b className="block text-[15.5px] font-bold text-[#18261e] break-words tnum" data-testid={`${testid}-value`}>{value}</b>{pill && <span className="inline-block mt-1"><Pill k={pill} /></span>}</span>
  </button>);
const ReadingRow = ({ m, unit, onOpen, testid }) => <MonRow at={m.at} sub={m.notes} value={`${m.v.toFixed(1)}${unit}`} link={chatLink(m.source)} op={m.op_id} onOpen={onOpen} testid={`${testid}-${m.id}`} />;
const ObsMonRow = ({ o, onOpen }) => <MonRow at={o.occurred_at} value={(o.text || "").replace(/^(Leavers?|Left their oats behind)\s*[·:-]\s*/i, "")} link={chatLink(o.source)} op={o.op_id} onOpen={onOpen} testid={`rec-obs-${o.id}`} />;
const StructMonRow = ({ e }) => {
  const t = typeDef(e.type), v = e.values || {};
  const k = v.kind === "update" ? { label: "Update", cls: "bg-[#FFF7ED] text-[#9A3412]" } : kindOf(KIND_STATE[v.kind] || "observed");
  return <MonRow at={e.reported_at} sub={[e.sender_name, v.note].filter(Boolean).join(" · ")} value={t ? formSummary(t, v) : e.type_label} link={chatLink(e)} pill={k} testid={`rec-struct-${e.id}`} />;
};

const isFeed = (o) => obsSection(o) === "training";
const ObsRow = ({ o, onOpen }) => (
  <button onClick={() => o.op_id && onOpen(o.op_id)} className="w-full text-left py-2.5 border-b border-[#F0F1F3]" data-testid={`rec-obs-${o.id}`}>
    <span className="block text-[15px]">{o.text}</span>
    <span className="flex items-center gap-3 mt-0.5"><small className="text-[12.5px] text-[#6B7280]">{fmtDT(o.occurred_at)}</small><ChatLink to={chatLink(o.source)} /></span>
  </button>);

// one card per monitoring type, in the same order and colours as Henry's Dailies Horse Monitoring
const MON = [["Temperatures", "#8a3324"], ["Leavers", "#6b4f1d"], ["Left their oats behind", "#7a5a2b"], ["Weights", "#2b3d57"], ["Bandages / Poultices", "#3f5b4b"],
  ["Trot-ups", "#4a3f6b"], ["Other observations", "#3d5c55"], ["Other monitoring", "#5b4a3a"]];
const MON_STRUCT = { weights: "Weights", bandages: "Bandages / Poultices", trot_up: "Trot-ups", leavers: "Leavers", oats_left: "Left their oats behind", temperatures: "Temperatures" };
const obsGroup = (o) => { const t = o.source?.structured_type; return t === "leavers" || /^Leaver/i.test(o.text || "") ? "Leavers" : t === "oats_left" || /^Left their oats behind/.test(o.text || "") ? "Left their oats behind" : "Other observations"; };

export function Health({ h, ops, hid, onOpen }) {
  const otherObs = live(h.observations).filter((o) => !isFeed(o));  // incl. Left their oats behind and Leavers, as in Dailies' Horse Monitoring
  const rest = ops.filter((o) => !(o.links || []).some((l) => ["measurements", "observations"].includes(l.collection)));
  const temps = series(live(h.measurements), "temperature"), weights = series(live(h.measurements), "weight");
  const items = [
    ...temps.map((m) => ({ group: "Temperatures", at: m.at, el: <ReadingRow key={m.id} m={m} unit="°" onOpen={onOpen} testid="rec-temp" /> })),
    ...weights.map((m) => ({ group: "Weights", at: m.at, el: <ReadingRow key={m.id} m={m} unit=" kg" onOpen={onOpen} testid="rec-weight" /> })),
    ...otherObs.map((o) => ({ group: obsGroup(o), at: o.occurred_at, el: <ObsMonRow key={o.id} o={o} onOpen={onOpen} /> })),
    ...structFor(h, "health").filter((e) => e.record?.collection !== "observations")
      .map((e) => ({ group: MON_STRUCT[e.type] || "Other monitoring", at: e.values?.date || e.values?.start || e.reported_at, el: <StructMonRow key={e.id} e={e} /> })),
    ...rest.map((o) => ({ group: "Other monitoring", at: opAt(o), el: <OpRow key={o.id} op={o} hid={hid} onOpen={onOpen} /> })),
  ];
  const graphs = { Temperatures: temps.length > 0 && <Graph data={temps} unit="°" testid="rec-temp-graph" />, Weights: weights.length > 0 && <Graph data={weights} unit=" kg" testid="rec-weight-graph" /> };
  const fixed = Object.fromEntries(MON.map(([n, color], rank) => [n, { rank, color, top: graphs[n] || null }]));
  return <Grouped items={items} fixed={fixed} empty="Nothing recorded from the chats yet." />;
}

export function Veterinary({ h, ops, hid, onOpen }) {
  const vet = live(h.vet), vac = live(h.vaccinations), docs = h.documents || [];
  const items = [
    ...workFor(h, "veterinary").map((w, i) => ({ group: vetProc(w.title), at: w.date, el: <WorkCard key={`w-${w.date}-${w.title}-${i}`} w={w} h={h} /> })),
    ...vet.map((v) => ({ group: vetProc(v.procedure || v.reason || v.title || "Vet visit"), at: v.occurred_at, el: (
      <div key={v.id} className="py-2.5 border-b border-[#F0F1F3] last:border-0" data-testid={`rec-vet-${v.id}`}>
        <b className="text-[15px]">{v.procedure || v.reason || v.title || "Vet visit"}</b>
        {[v.findings, v.results, v.diagnosis].filter(Boolean).map((x, i) => <p key={i} className="text-[14px] text-[#374151]">{x}</p>)}
        <span className="flex items-center gap-3 mt-0.5"><small className="text-[12.5px] text-[#6B7280]">{fmtDT(v.occurred_at)}{v.vet_name ? ` · ${v.vet_name}` : ""}</small><ChatLink to={chatLink(v.source)} /></span>
      </div>) })),
    ...ops.map((o) => ({ group: vetProc(o.title), at: opAt(o), el: <OpRow key={o.id} op={o} hid={hid} onOpen={onOpen} /> })),
    ...structItems(h, "veterinary", (e) => vetProc(structTitle(e))),
    ...vac.map((v) => ({ group: "Vaccination", at: v.occurred_at, el: <p key={v.id} className="py-2.5 border-b border-[#F0F1F3] last:border-0 text-[14.5px]" data-testid={`rec-vac-${v.id}`}>{v.vaccine || v.product} <small className="text-[#6B7280]">· {shortDate(v.occurred_at)}</small></p> })),
  ];
  return (<>
    <Grouped items={items} empty="Nothing recorded from the chats yet." />
    {docs.length > 0 && <><Sub>Attachments</Sub>{docs.map((d) => <p key={d.id} className="py-2 border-b border-[#F0F1F3] text-[14.5px] flex items-center gap-2"><FileText className="h-4 w-4 text-[#6B7280]" />{d.filename}</p>)}</>}
  </>);
}

function YearGroup({ year, list, open: initial, hid, onOpen }) {
  const [open, setOpen] = useState(initial);
  const months = list.length > 30;
  let last = null;
  return (
    <div data-testid={`history-year-${year}`}>
      <button type="button" onClick={() => setOpen(!open)} className="w-full flex items-center gap-2 pt-4 pb-1.5 text-left" data-testid={`history-year-${year}-toggle`}>
        <b className="text-[17px] font-bold text-[#1f3a2e] tnum">{year}</b>
        <span className="text-[13px] text-[#8a948c]">{list.length} record{list.length === 1 ? "" : "s"}</span>
        <ChevronDown className={`ml-auto h-4 w-4 text-[#8a948c] transition-transform ${open ? "rotate-180" : ""}`} />
      </button>
      {open && list.map((o) => {
        const m = (o.occurred_date || "").slice(0, 7);
        const head = months && m !== last ? (last = m) : null;
        return <div key={o.id}>{head && <p className="pt-2 pb-0.5 text-[12px] font-bold uppercase tracking-[0.05em] text-[#8a948c]">{new Date(`${m}-15T12:00:00Z`).toLocaleDateString("en-IE", { month: "long" })}</p>}<OpRow op={o} hid={hid} onOpen={onOpen} /></div>;
      })}
    </div>
  );
}

// a long history reads by year (with month labels in a busy year), each year foldable, instead of one endless list
export function OpList({ ops, hid, onOpen }) {
  const years = {};
  ops.forEach((o) => { (years[(o.occurred_date || "").slice(0, 4) || "Undated"] ||= []).push(o); });
  const keys = Object.keys(years).sort().reverse();
  if (keys.length === 1 && ops.length <= 30) return ops.map((o) => <OpRow key={o.id} op={o} hid={hid} onOpen={onOpen} />);
  return keys.map((y) => <YearGroup key={y} year={y} list={years[y]} open hid={hid} onOpen={onOpen} />);
}

export function Care({ h, ops, hid, onOpen }) {
  const svc = live(h.services);
  const rest = ops.filter((o) => !(o.links || []).some((l) => l.collection === "service_requests"));
  const SVC = { clipping: "Clipping", farrier: "Farrier", chiropractor: "Chiropractor", dressing: "Dressing" };
  const items = [
    ...workFor(h, "care").map((w, i) => ({ group: svcName(w.kind, w.title), at: w.date, el: <WorkCard key={`w-${w.date}-${w.title}-${i}`} w={w} h={h} /> })),
    ...svc.map((s) => {
      const done = ["completed", "done"].includes(s.status);
      return { group: svcName(s.service, s.service), at: s.occurred_date || s.completed_at || s.requested_for || s.created_at, el: (
        <button key={s.id} onClick={() => s.op_id && onOpen(s.op_id)} className="w-full text-left py-3 border-b border-[#F0F1F3] flex items-start gap-3" data-testid={`rec-svc-${s.id}`}>
          <span className="flex-1 min-w-0"><b className="text-[15px]">{SVC[s.service] || s.service}</b>{s.detail || s.notes ? <span className="block text-[14px] text-[#374151]">{s.detail || s.notes}</span> : null}
            <span className="flex items-center gap-3 mt-0.5"><small className="text-[12.5px] text-[#6B7280]">{done ? `done ${shortDate(s.occurred_date || s.completed_at)}` : s.requested_for ? `for ${shortDate(s.requested_for)}` : `asked ${shortDate(s.created_at)}`}</small><ChatLink to={chatLink(s.source)} /></span></span>
          <Pill k={kindOf(done ? "reported_completed" : "instructed")} />
        </button>) };
    }),
    ...rest.map((o) => ({ group: svcName(o.category, o.title?.split(" · ")[0]), at: opAt(o), el: <OpRow key={o.id} op={o} hid={hid} onOpen={onOpen} /> })),
    ...structItems(h, "care", (e) => svcName(e.type, e.type_label)),
  ];
  return <Grouped items={items} empty="Nothing recorded from the chats yet." />;
}

export function Training({ h, ops: all, hid, onOpen }) {
  const feed = live(h.observations).filter(isFeed);
  const ops = all.filter((o) => !(o.links || []).some((l) => l.collection === "observations"));  // a feeding note shows once, as its observation
  return (<>
    {feed.length > 0 && <><Sub>Feeding</Sub>{feed.map((o) => <ObsRow key={o.id} o={o} onOpen={onOpen} />)}</>}
    {ops.length > 0 && <><Sub>Exercise</Sub><OpList ops={ops} hid={hid} onOpen={onOpen} /></>}
    {!feed.length && !ops.length && <Empty>No feeding, gallops or exercise recorded from the chats yet.</Empty>}
  </>);
}

export function Racing({ h, ops, hid, onOpen }) {
  const mv = live(h.movements);
  return (<>
    {h.next_race && <div className="rounded-2xl bg-[#F5F3FF] p-3.5 mt-3" data-testid="rec-next-race"><small className="text-[12px] font-semibold text-[#6D28D9]">Next run</small><b className="block text-[16px]">{h.next_race.course || "Race"}</b><small className="text-[13px] text-[#4B5563]">{shortDate(h.next_race.date)} · {h.next_race.status}</small></div>}
    <WorkCards h={h} section="racing" />
    {mv.length > 0 && <><Sub>Travel</Sub>{mv.map((m) => <p key={m.id} className="py-2.5 border-b border-[#F0F1F3] text-[14.5px]">{m.to_label || m.destination || "Movement"} <small className="text-[#6B7280]">· {fmtDT(m.actual_at || m.planned_at)}</small></p>)}</>}
    {ops.length > 0 && <><Sub>From the chats</Sub><OpList ops={ops} hid={hid} onOpen={onOpen} /></>}
    {!h.next_race && !mv.length && !ops.length && !workFor(h, "racing").length && <Empty>Nothing recorded from the chats yet.</Empty>}
  </>);
}

export const VIEWS = { medication: Medication, veterinary: Veterinary, health: Health, training: Training, care: Care, racing: Racing };
export const GROUPED = new Set(["medication", "veterinary", "care", "health"]);  // these list their chat entries inside the cards

// Chat categories kept as their own record (vet board, trot-ups, clipping...), in the section the server's mapping gives them (e.section).
// Weights and other medication show in the graph / medication lists instead, so never twice.
const KIND_STATE = { instruction: "instructed", reported_completed: "reported_completed", observation: "observed" };
// chat entries whose work is followed in a portal are shown once, inside that work's card (with its outcome), never as a second "Requested" row
const worked = (h) => new Set((h.work || []).map((w) => w.message_id).filter(Boolean));
export const structFor = (h, key) => (h.structured || []).filter((e) => e.section === key && !e.withdrawn && !worked(h).has(e.message_id) && !h._opKeys?.has(`${e.type}|${e.message_id}`)
  && !(["measurements", "treatment_instructions"].includes(e.record?.collection)));

export const workFor = (h, section) => (h.work || []).filter((w) => w.section === section);
const WORK_LABEL = { vet: "Veterinary work", farrier: "Farrier", clipping: "Clipping", chiropractor: "Chiropractor", physio: "Physio", racing_trip: "Race meetings & journeys", custom_trip: "Other journeys", race_result: "Race results" };
const WORK_PILL = {
  done: { label: "Done", cls: "bg-[#E7F6EC] text-[#166534]" }, results_pending: { label: "Results pending", cls: "bg-[#FFF7ED] text-[#9A3412]" },
  requested: { label: "Requested", cls: "bg-white text-[#4B5563] ring-1 ring-[#D1D5DB]" }, unticked: { label: "Un-ticked", cls: "bg-[#F3F4F6] text-[#374151]" },
  travelled: { label: "Travelled", cls: "bg-[#E7F6EC] text-[#166534]" }, did_not_travel: { label: "Did not travel", cls: "bg-[#FEF2F2] text-[#B91C1C]" },
  planned: { label: "Planned", cls: "bg-white text-[#4B5563] ring-1 ring-[#D1D5DB]" }, result: { label: "Ran", cls: "bg-[#F5F3FF] text-[#6D28D9]" },
  cancelled: { label: "Cancelled", cls: "bg-[#FEF2F2] text-[#B91C1C]" }, postponed: { label: "Postponed", cls: "bg-[#FFF7ED] text-[#9A3412]" }, not_done: { label: "Not done", cls: "bg-[#FEF2F2] text-[#B91C1C]" },
  removed: { label: "Taken off trip", cls: "bg-[#F3F4F6] text-[#374151]" },
};

function WorkCard({ w, h }) {
  const [open, setOpen] = useState(false);
  const st = (h.structured || []).find((e) => e.message_id && e.message_id === w.message_id);
  const t = st && typeDef(st.type);
  const instr = st ? [t ? formSummary(t, st.values || {}) : "", st.values?.note].filter(Boolean).join(" · ") : "";
  const extra = [w.weight_kg != null && `Racing weight ${w.weight_kg} kg`, w.standard_km && `Standard ${w.standard_km} km each way`, w.km && `Driver recorded ${w.km} km`].filter(Boolean);
  return (
    <button onClick={() => setOpen((o) => !o)} className="w-full text-left py-3 border-b border-[#F0F1F3] flex items-start gap-3" data-testid={`rec-work-${w.kind}-${w.date}`}>
      <span className="flex-1 min-w-0">
        <b className="block text-[15px] leading-snug">{w.title || WORK_LABEL[w.kind]}</b>
        {w.result && <span className="block text-[14px] text-[#18261e]" data-testid="rec-work-result">{w.kind.endsWith("trip") || w.kind === "race_result" ? `Result: ${w.result}` : `Findings: ${w.result}`}</span>}
        {w.notes && <span className="block text-[13.5px] text-[#374151]">Notes: {w.notes}</span>}
        {w.reason && <span className="block text-[13px] text-[#B91C1C]" data-testid="rec-work-reason">Didn't travel: {w.reason}</span>}
        {w.cancelled && <span className="block text-[13px] text-[#B91C1C]" data-testid="rec-work-cancelled">Journey cancelled: {w.cancelled.reason} — {w.cancelled.by}</span>}
        {lifeLines(w.lifecycle).map((l, i) => <span key={i} className="block text-[13px] text-[#9A3412]" data-testid={`rec-work-life-${i}`}>{l}</span>)}
        {w.instruction_withdrawn && <span className="block text-[12.5px] text-[#9A3412]">Recorded after the instruction was withdrawn</span>}
        <small className="block text-[12.5px] text-[#6B7280] mt-0.5">{shortDate(w.date)}{w.by ? ` · ${w.by}` : ""}{w.at ? ` · ${fmtDT(w.at)}` : ""}</small>
        {open && <span className="block mt-1.5 text-[13px] text-[#4B5563] space-y-0.5" data-testid="rec-work-detail">
          {instr && <span className="block">Instruction: {instr}{st.sender_name ? ` — ${st.sender_name}` : ""}</span>}
          {extra.map((x) => <span key={x} className="block">{x}</span>)}
          {w.completed && <span className="block">Trip completed — {w.completed.by}</span>}
          {(w.changes || []).map((x, i) => <span key={i} className="block text-[#6B7280]" data-testid={`rec-work-change-${i}`}>{x}</span>)}
          {st && <ChatLink to={chatLink(st)} />}
        </span>}
      </span>
      <Pill k={WORK_PILL[w.status] || WORK_PILL.requested} />
    </button>);
}

// one card per visit / procedure / journey, newest first; earlier ones fold away
function WorkCards({ h, section }) {
  const [all, setAll] = useState({});
  const items = workFor(h, section);
  if (!items.length) return null;
  const kinds = [...new Set(items.map((w) => w.kind))];
  return kinds.map((k) => {
    const xs = items.filter((w) => w.kind === k), seen = xs.find((w) => w.status === "done");
    const shown = all[k] ? xs : xs.slice(0, 3);
    return (
      <div key={k} data-testid={`rec-work-group-${k}`}>
        <Sub>{WORK_LABEL[k]}{["chiropractor", "physio"].includes(k) && seen ? ` · last seen ${shortDate(seen.date)}` : ""}</Sub>
        {shown.map((w, i) => <WorkCard key={`${w.date}-${w.title}-${i}`} w={w} h={h} />)}
        {xs.length > 3 && <button onClick={() => setAll((a) => ({ ...a, [k]: !a[k] }))} className="text-[13px] font-semibold text-[#1f3a2e] py-2" data-testid={`rec-work-more-${k}`}>
          {all[k] ? "Show fewer" : `Show ${xs.length - 3} earlier`}</button>}
      </div>);
  });
}

export function StructRow({ e }) {
  const t = typeDef(e.type), v = e.values || {};
  const title = e.type === "stomach_scope" ? "Stomach scope" : e.type === "vet_board" ? v.procedure : e.type_label;
  const k = v.kind === "update" ? { label: "Update", cls: "bg-[#FFF7ED] text-[#9A3412]" } : kindOf(KIND_STATE[v.kind] || "observed");
  return (
    <div className="py-3 border-b border-[#F0F1F3] flex items-start gap-3" data-testid={`rec-struct-${e.id}`}>
      <span className="flex-1 min-w-0">
        <b className="block text-[15px] font-medium leading-snug">{title}</b>
        <span className="block text-[14px] text-[#374151]">{t ? formSummary(t, v) : ""}</span>
        {v.note && <span className="block text-[13px] text-[#6B7280]">{v.note}</span>}
        <span className="flex items-center gap-3 mt-1"><small className="text-[12.5px] text-[#6B7280]">{fmtDT(e.reported_at)} · {e.sender_name || ""}</small><ChatLink to={chatLink(e)} /></span>
      </span>
      <Pill k={k} />
    </div>);
}

export function StructRows({ h, section }) {
  const rows = structFor(h, section);
  if (!rows.length) return null;
  return (<>
    <Sub>From the chats</Sub>
    {rows.map((e) => <StructRow key={e.id} e={e} />)}
  </>);
}

export function SectionCard({ s, n, latest, onOpen }) {
  const Icon = s.icon;
  return (
    <button onClick={onOpen} className="w-full flex items-center gap-3 py-3 border-b border-[#e7e8e1] text-left active:bg-[#eef1ea] transition-colors" data-testid={`horse-section-${s.key}`}>
      <span className="h-10 w-10 rounded-[12px] flex items-center justify-center shrink-0 bg-[#e9ede5]"><Icon className="h-[20px] w-[20px] text-[#1f3a2e]" strokeWidth={2} /></span>
      <span className="flex-1 min-w-0"><b className="block text-[16px] font-bold text-[#18261e]">{s.label}</b><small className="block text-[13.5px] text-[#56625a] truncate">{latest || "Nothing recorded yet"}</small></span>
      {n > 0 && <span className="text-[13.5px] text-[#56625a] tnum">{n}</span>}
      <ChevronRight className="h-[18px] w-[18px] text-[#9aa39c] shrink-0" />
    </button>
  );
}
