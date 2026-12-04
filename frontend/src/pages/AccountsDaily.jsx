import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { ChevronRight, CircleHelp, Copy, PauseCircle } from "lucide-react";
import { toast } from "sonner";
import { errMsg, useFetch, todayDublin } from "@/lib/api";
import { Spinner, ErrorNote } from "@/components/Shell";
import { Page, Big, Back, Sec } from "@/components/v3";
import { decideCharge } from "@/components/ChargeRow";

const e2 = (v) => `€${Number(v || 0).toFixed(2)}`;
export function blocker(c) {
  if (c.amount === null || c.amount === undefined) return [CircleHelp, "Needs an amount before approval"];
  if (["possible_duplicate", "duplicate_after_merge", "already_in_yardman"].includes(c.dup_status)) return [Copy, "Possible duplicate — check first"];
  if (c.ready === false) return [PauseCircle, (c.ready_problems || []).length ? `Held: ${c.ready_problems.join(", ")}` : "Still being linked to its activity"];
  if (c.status === "queried") return [CircleHelp, `Queried: ${c.query || ""}`];
  if (c.changed_after_approval) return [CircleHelp, "Activity changed after approval"];
  return null;
}

function Charge({ c, rights, reload }) {
  const [asking, setAsking] = useState(false);
  const [reason, setReason] = useState("");
  const b = blocker(c);
  const act = async (a, r = "") => { try { await decideCharge(c, a, r); toast.success(a === "approve" ? "Approved" : "Queried"); setAsking(false); reload(); } catch (e) { toast.error(errMsg(e)); } };
  return (
    <div className="py-3.5 border-b border-[#ECEEF0]" data-testid={`acc-charge-${c.id}`}>
      <div className="flex gap-3 items-start">
        <Link to={`/dailies/charges/${c.id}`} className="flex-1 min-w-0" data-testid={`acc-charge-open-${c.id}`}>
          <b className="text-[16px] font-bold block">{c.horse_name || "—"}</b>
          <p className="text-[14px] text-[#374151]">{c.description}{c.service_date ? <span className="text-[#9CA3AF]"> · {c.service_date}</span> : null}</p>
          {b && <p className="text-[13px] text-[#B45309] font-semibold mt-1 flex items-center gap-1.5" data-testid="acc-charge-warning">{(() => { const I = b[0]; return <I className="h-[15px] w-[15px]" />; })()}{b[1]}</p>}
        </Link>
        <div className={`text-[17px] font-bold text-right tnum ${c.amount == null ? "text-[#9CA3AF]" : ""}`} data-testid="acc-charge-amount">{c.amount == null ? "—" : e2(c.amount)}</div>
      </div>
      {["potential", "pending", "needs_information", "deferred"].includes(c.status) && <div className="flex gap-2 mt-2.5">
        {rights.includes("query") && <button className="h-[34px] px-4 rounded-full border border-[#E5E7EB] text-[14px] font-semibold" onClick={() => setAsking(!asking)} data-testid={`acc-query-${c.id}`}>Query</button>}
        {rights.includes("approve") && !b && <button className="h-[34px] px-4 rounded-full bg-[#0B3D2E] text-white text-[14px] font-semibold" onClick={() => act("approve")} data-testid={`acc-approve-${c.id}`}>Approve</button>}
      </div>}
      {asking && <div className="flex gap-2 mt-2"><input autoFocus className="flex-1 h-10 rounded-full bg-[#F3F4F6] px-4 text-[14px]" placeholder="What's the question?" value={reason} onChange={(e) => setReason(e.target.value)} data-testid={`acc-query-input-${c.id}`} />
        <button disabled={!reason.trim()} className="h-10 px-4 rounded-full bg-[#0B3D2E] text-white text-[14px] font-semibold disabled:opacity-40" onClick={() => act("query", reason)} data-testid={`acc-query-send-${c.id}`}>Send</button></div>}
    </div>
  );
}

function Group({ title, rows, rights, reload, testid, empty, collapsed }) {
  const [open, setOpen] = useState(!collapsed);
  const known = rows.filter((r) => r.amount != null);
  if (!rows.length && !empty) return null;
  return (<div data-testid={testid}>
    <button className="w-full flex items-center justify-between mt-6 mb-0.5" onClick={() => setOpen(!open)} data-testid={`${testid}-toggle`}>
      <span className="text-[13px] font-bold text-[#6B7280] tracking-wide uppercase">{title}</span>
      <span className="text-[13px] text-[#6B7280] flex items-center gap-1">{rows.length} · {e2(known.reduce((s, r) => s + Number(r.amount), 0))}{rows.length - known.length ? ` + ${rows.length - known.length} unknown` : ""}<ChevronRight className={`h-4 w-4 transition-transform ${open ? "rotate-90" : ""}`} /></span>
    </button>
    {open && (rows.length ? rows.map((c) => <Charge key={c.id} c={c} rights={rights} reload={reload} />) : <p className="text-[14px] text-[#6B7280] py-2">{empty}</p>)}
  </div>);
}

export default function AccountsDaily() {
  const [sp] = useSearchParams();
  const date = sp.get("date") || todayDublin();
  const { data: d, error, loading, reload } = useFetch(`/accounts/daily?date=${date}`, [date]);
  const rights = useFetch("/accounts/rights").data?.mine || [];
  const s = d?.summary;
  return (
    <Page testid="accounts-daily-page">
      <Back to={`/dailies${date === todayDublin() ? "" : `?date=${date}`}`} label="Dailies" />
      <Big small>Accounts</Big>
      <ErrorNote error={error} />
      {loading && !d ? <Spinner /> : d && <>
        <p className="text-[14px] text-[#6B7280]" data-testid="accounts-daily-summary">{e2(s.combined.known_value)} known outstanding, all dates · {s.combined.unknown_count} without an amount (not valued) · Yardman not connected</p>
        <p className="text-[12px] text-[#9CA3AF] mt-0.5" data-testid="accounts-daily-breakdown">Service date {date}: {e2(s.today.known_value)} + earlier {e2(s.previous.known_value)}{s.later.count ? ` + later dates ${e2(s.later.known_value)}` : ""}{s.held.count ? ` + held ${e2(s.held.known_value)}` : ""} = {e2(s.combined.known_value)}</p>
        <Group title="Today" rows={d.today} rights={rights} reload={reload} testid="acc-group-today" empty="Nothing new today." />
        <Group title="Previous outstanding" rows={d.previous} rights={rights} reload={reload} testid="acc-group-previous" collapsed />
        {d.later?.length > 0 && <Group title="Later service dates" rows={d.later} rights={rights} reload={reload} testid="acc-group-later" collapsed />}
        <Group title="Held for investigation" rows={d.held} rights={rights} reload={reload} testid="acc-group-held" />
        <Group title="Reviewed (last 7 days)" rows={d.reviewed} rights={[]} reload={reload} testid="acc-group-reviewed" collapsed />
        <Sec>&nbsp;</Sec>
        <Link to="/accounts" className="text-[14px] font-semibold text-[#0B3D2E]" data-testid="accounts-full-module-link">Open the full Accounts module</Link>
      </>}
    </Page>
  );
}
