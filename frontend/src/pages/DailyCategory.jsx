import { useState } from "react";
import { useParams } from "react-router-dom";
import { useFetch, todayDublin, fmtTime } from "@/lib/api";
import { Spinner, ErrorNote } from "@/components/Shell";
import { Sec, Item, OpSheet, STATE_LABEL, shortDate } from "@/components/v3";
import { GROUPS, DailiesHeader, useDay } from "@/pages/Dailies";
import { MedChecklist } from "@/components/MedChecklist";
import { Link } from "react-router-dom";
import { chatLink } from "@/components/horse/records";
import { scoops } from "@/components/StructuredInput";

// Horse Monitoring: the day's Leavers from the chats, as one list
function LeaversCard({ rows }) {
  return (
    <section className="mt-4 rounded-[16px] overflow-hidden bg-white border border-[#e7e8e1] shadow-[0_1px_2px_rgba(0,0,0,0.04)]" data-testid="leavers-card">
      <h2 className="px-4 py-3 text-[22px] font-extrabold text-white tracking-[-0.2px] bg-[#6b4f1d] flex items-center justify-between">Leavers<span className="text-[15px] font-bold text-white/85 tnum" data-testid="leavers-count">{rows.length}</span></h2>
      <div className="grid grid-cols-[1fr_76px_56px] gap-x-2 px-4 py-2 bg-[#f3efe4] text-[12px] font-semibold text-[#6b746d] uppercase tracking-[0.04em]"><span>Horse</span><span className="text-right">Left</span><span className="text-right">Temp</span></div>
      {rows.map((r) => (
        <Link key={r.id} to={chatLink(r) || "#"} className="grid grid-cols-[1fr_76px_56px] gap-x-2 items-center px-4 py-2.5 border-t border-[#eef0ea] active:bg-[#f4f6f1] transition-colors" data-testid={`leaver-row-${r.id}`}>
          <span className="min-w-0 leading-[1.25]"><b className="block text-[16px] font-bold text-[#18261e] truncate">{r.horse.name}</b>
            <small className="block text-[12px] text-[#8a948c] truncate">{fmtTime(r.reported_at)}{r.by ? ` · ${r.by}` : ""}{r.note ? ` · ${r.note}` : ""}</small></span>
          <span className="text-right text-[15px] font-semibold text-[#18261e] tnum whitespace-nowrap" data-testid={`leaver-left-${r.id}`}>{scoops(r.amount_left)}</span>
          <span className={`text-right text-[15px] font-bold tnum ${r.high ? "text-[#B42318]" : "text-[#18261e]"}`} data-testid={`leaver-temp-${r.id}`}>{r.temperature_c != null ? `${r.temperature_c}°` : "—"}</span>
        </Link>
      ))}
    </section>
  );
}

const SECTIONS = [
  ["Needs checking", (s, r) => r.abnormal || r.needs_review || s === "unconfirmed"], ["Done", (s) => s === "reported_completed" || s === "verified_completed"],
  ["Planned", (s) => ["planned", "rescheduled", "instructed", "mixed"].includes(s)], ["Noted", (s) => s === "observed"],
  ["Cancelled or not done", (s) => s === "cancelled" || s === "confirmed_not_done"], ["Not reported yet", (s) => s === "not_yet_reported"],
];

function when(r, date) {
  if (r.precision === "time" && r.at) return `${r.date === date ? "" : shortDate(r.date) + ", "}${fmtTime(r.at)}`;
  return r.date && r.date !== date ? shortDate(r.date) : r.date === date || r.precision === "reported" ? "Time not stated" : "Date not stated";
}

function OpRows({ rows, d, date, onOpen }) {
  const st = (r) => (d?.past ? r.state_on_day : r.state);
  const used = new Set();
  return SECTIONS.map(([name, test]) => {
    const list = rows.filter((r) => !used.has(r.row_id || r.op_id) && test(st(r), r));
    list.forEach((r) => used.add(r.row_id || r.op_id));
    if (!list.length) return null;
    return (<div key={name} data-testid={`category-section-${name.split(" ")[0].toLowerCase()}`}>
      <Sec>{name}</Sec>
      {list.map((r) => (
        <Item key={r.row_id || r.op_id} testid={`op-row-${r.row_id || r.op_id}`} onClick={() => onOpen(r.op_id)} title={r.horses.filter(Boolean).join(", ") + (r.partial ? " (+ others)" : "") || "—"}
          line={r.title} muted={["planned", "rescheduled", "instructed"].includes(st(r))} strike={st(r) === "cancelled"}
          warn={r.course_note || (r.abnormal ? "Above the yard's temperature threshold" : r.needs_review ? "Messages disagree — check" : st(r) === "unconfirmed" ? STATE_LABEL.unconfirmed : null)}
          meta={`${when(r, date)}${d.past && r.state !== r.state_on_day ? ` · later: ${STATE_LABEL[r.state] || r.state}` : ""}`}
          tag={r.verification === "verified" ? "verified" : ["reported_completed"].includes(st(r)) ? "reported, not verified" : null} />
      ))}
    </div>);
  });
}

export default function DailyCategory() {
  const { group, sub } = useParams();
  const [date, setDate] = useDay();
  const [open, setOpen] = useState(null);
  const meds = group === "treatments";
  const { data: d, error, loading } = useFetch(meds ? null : `/dailies2?date=${date}`, [date]);
  const label = (GROUPS.find(([k]) => k === group) || [])[1] || "Other";
  const rows = d?.groups?.[group] || [];
  const leavers = group === "monitoring" ? d?.leavers || [] : [];
  const q = date === todayDublin() ? "" : `?date=${date}`;
  return (
    <div className="max-w-[560px] mx-auto pb-32 bg-[#f8f7f2] min-h-[calc(100dvh-var(--sat))]" data-testid={`daily-category-${group}${sub ? `-${sub}` : ""}`}>
      <DailiesHeader title={label} date={date} setDate={setDate} back={sub ? `/dailies/c/${group}${q}` : `/dailies${q}`} backLabel={sub ? "Back" : "Dailies"} />
      <div className={meds ? "" : "px-4"}>
        <ErrorNote error={error} />
        {meds ? <MedChecklist date={date} only={sub} />
          : loading && !d ? <Spinner /> : rows.length > 0 || leavers.length > 0 ? <>
          {leavers.length > 0 && <LeaversCard rows={leavers} />}
          <OpRows rows={rows} d={d} date={date} onOpen={setOpen} />
          {rows.length > 0 && <p className="text-[12px] text-[#8a948c] mt-5 text-center">Tap any item for the messages, charges and history</p>}
        </> : <p className="text-[15px] text-[#56625a] mt-6" data-testid="category-empty">Nothing recorded for this day. That doesn't mean nothing happened — only what was mentioned in the chats is here.</p>}
      </div>
      <OpSheet id={open} onClose={() => setOpen(null)} />
    </div>
  );
}
