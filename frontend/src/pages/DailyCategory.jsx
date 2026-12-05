import { useState } from "react";
import { useParams, useSearchParams } from "react-router-dom";
import { useFetch, todayDublin, fmtTime } from "@/lib/api";
import { Spinner, ErrorNote } from "@/components/Shell";
import { Page, Big, Back, Sec, Item, OpSheet, STATE_LABEL, shortDate } from "@/components/v3";
import { GROUPS, dayLabel } from "@/pages/Dailies";

const SECTIONS = [
  ["Needs checking", (s, r) => r.abnormal || r.needs_review || s === "unconfirmed"], ["Done", (s) => s === "reported_completed" || s === "verified_completed"],
  ["Planned", (s) => ["planned", "rescheduled", "instructed", "mixed"].includes(s)], ["Noted", (s) => s === "observed"],
  ["Cancelled or not done", (s) => s === "cancelled" || s === "confirmed_not_done"], ["Not reported yet", (s) => s === "not_yet_reported"],
];

function when(r, date) {
  if (r.precision === "time" && r.at) return `${r.date === date ? "" : shortDate(r.date) + ", "}${fmtTime(r.at)}`;
  return r.date && r.date !== date ? shortDate(r.date) : r.date === date || r.precision === "reported" ? "Time not stated" : "Date not stated";
}

export default function DailyCategory() {
  const { group } = useParams();
  const [sp] = useSearchParams();
  const date = sp.get("date") || todayDublin();
  const [open, setOpen] = useState(null);
  const { data: d, error, loading } = useFetch(`/dailies2?date=${date}`, [date]);
  const label = (GROUPS.find(([k]) => k === group) || [])[1] || "Other";
  const rows = d?.groups?.[group] || [];
  const st = (r) => (d?.past ? r.state_on_day : r.state);
  const used = new Set();
  return (
    <Page testid={`daily-category-${group}`}>
      <Back to={`/dailies${date === todayDublin() ? "" : `?date=${date}`}`} label="Dailies" />
      <Big small>{label}</Big>
      <p className="text-[14px] text-[#6B7280] mb-2">{dayLabel(date)}{d?.past ? " · as it stood that day" : ""}</p>
      <ErrorNote error={error} />
      {loading && !d ? <Spinner /> : !rows.length ? <p className="text-[15px] text-[#6B7280] mt-6" data-testid="category-empty">Nothing recorded for this day. That doesn't mean nothing happened — only what was mentioned in the chats is here.</p>
        : SECTIONS.map(([name, test]) => {
          const list = rows.filter((r) => !used.has(r.row_id || r.op_id) && test(st(r), r));
          list.forEach((r) => used.add(r.row_id || r.op_id));
          if (!list.length) return null;
          return (<div key={name} data-testid={`category-section-${name.split(" ")[0].toLowerCase()}`}>
            <Sec>{name}</Sec>
            {list.map((r) => (
              <Item key={r.row_id || r.op_id} testid={`op-row-${r.row_id || r.op_id}`} onClick={() => setOpen(r.op_id)} title={r.horses.filter(Boolean).join(", ") + (r.partial ? " (+ others)" : "") || "—"}
                line={r.title} muted={["planned", "rescheduled", "instructed"].includes(st(r))} strike={st(r) === "cancelled"}
                warn={r.abnormal ? "Above the yard's temperature threshold" : r.needs_review ? "Messages disagree — check" : st(r) === "unconfirmed" ? STATE_LABEL.unconfirmed : null}
                meta={`${when(r, date)}${d.past && r.state !== r.state_on_day ? ` · later: ${STATE_LABEL[r.state] || r.state}` : ""}`}
                tag={r.verification === "verified" ? "verified" : ["reported_completed"].includes(st(r)) ? "reported, not verified" : null} />
            ))}
          </div>);
        })}
      {rows.length > 0 && <p className="text-[12px] text-[#9CA3AF] mt-5 text-center">Tap any item for the messages, charges and history</p>}
      <OpSheet id={open} onClose={() => setOpen(null)} />
    </Page>
  );
}
