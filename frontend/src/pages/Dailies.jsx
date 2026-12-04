import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { ChevronLeft, ChevronRight, Calendar, Ellipsis, Stethoscope, Thermometer, Footprints, Scissors, Truck, Circle } from "lucide-react";
import { toast } from "sonner";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { api, errMsg, useFetch, todayDublin, fmtDT } from "@/lib/api";
import { Spinner, ErrorNote } from "@/components/Shell";
import { useMe, can } from "@/App";
import { Page, Big, NavRow } from "@/components/v3";

export const GROUPS = [
  ["vet_treatments", "Veterinary & Treatments", Stethoscope], ["monitoring", "Horse Monitoring", Thermometer], ["exercise_feeding", "Exercise & Feeding", Footprints],
  ["services", "Horse Services", Scissors], ["racing_movements", "Racing & Movements", Truck], ["other", "Other", Circle],
];
export const shift = (d, n) => { const x = new Date(d + "T12:00:00"); x.setDate(x.getDate() + n); return x.toISOString().slice(0, 10); };
export const dayLabel = (d) => new Date(d + "T12:00:00").toLocaleDateString("en-IE", { weekday: "long", day: "numeric", month: "long" });
const e2 = (v) => `€${Number(v || 0).toFixed(2)}`;
const bucketValue = (b) => !b.count ? "€0.00" : b.unknown_count >= b.count ? "amount unknown" : `${e2(b.known_value)}${b.unknown_count ? ` + ${b.unknown_count} unknown` : ""}`;

function AccountsCard({ a, date }) {
  const n = a.combined.count;
  const parts = [
    `Today ${a.today.count} · ${bucketValue(a.today)}`, `Earlier ${a.previous.count} · ${bucketValue(a.previous)}`,
    ...(a.later?.count ? [`Later dates ${a.later.count} · ${bucketValue(a.later)}`] : []),
    ...(a.held.count ? [`Held ${a.held.count} · ${bucketValue(a.held)}`] : []),
  ];
  const allUnknown = n > 0 && a.combined.unknown_count === n;
  return (
    <Link to={`/dailies/accounts?date=${date}`} className="block rounded-[20px] bg-gradient-to-b from-[#F5F9F7] to-white px-4 pt-4 pb-3.5 mb-2.5 active:opacity-90" data-testid="dailies-accounts-card">
      <div className="flex items-center justify-between"><b className="text-[13px] text-[#0B3D2E] font-bold tracking-wide">ACCOUNTS{a.basis === "current" ? " · CURRENT" : ""}</b><ChevronRight className="h-[18px] w-[18px] text-[#C4C8CD]" /></div>
      {n === 0 ? <div className="text-[20px] font-bold mt-1.5" data-testid="dailies-accounts-known">No outstanding charges</div>
        : allUnknown ? <div className="text-[24px] font-extrabold tracking-[-0.02em] mt-1.5 text-[#B45309]" data-testid="dailies-accounts-known">{n} to review<small className="text-[14px] text-[#6B7280] font-medium ml-1.5">amounts not known yet (all dates)</small></div>
        : <div className="text-[28px] font-extrabold tracking-[-0.02em] mt-1.5" data-testid="dailies-accounts-known">{e2(a.combined.known_value)}<small className="text-[14px] text-[#6B7280] font-medium ml-1.5">known, outstanding (all dates)</small></div>}
      {n > 0 && <p className="text-[13px] text-[#6B7280] mt-0.5" data-testid="dailies-accounts-breakdown">{parts.join("  ·  ")}</p>}
      {a.combined.unknown_count > 0 && !allUnknown && <p className="text-[13px] text-[#B45309] font-semibold mt-0.5" data-testid="dailies-accounts-unknown">+ {a.combined.unknown_count} without an amount yet — not in the total</p>}
      {a.basis === "current" && <p className="text-[12px] text-[#9CA3AF] mt-0.5" data-testid="dailies-accounts-basis">{a.label}</p>}
    </Link>
  );
}

function Attention() {
  const { data } = useFetch("/attention");
  if (!data?.length) return null;
  const names = [...new Set(data.map((x) => x.plain?.horses?.[0] || x.activity?.horse_names?.[0] || "").filter(Boolean))].slice(0, 2);
  return (
    <Link to="/dailies/attention" className="flex items-center gap-3 py-[13px] border-b border-[#ECEEF0]" data-testid="dailies-attention-row">
      <span className="h-2 w-2 rounded-full bg-[#D97706] shrink-0" />
      <span className="flex-1 text-[15px] min-w-0 truncate"><b className="font-semibold">{data.length} {data.length === 1 ? "question" : "questions"}</b><span className="text-[#6B7280]"> · {names.join(", ")}</span></span>
      <ChevronRight className="h-[18px] w-[18px] text-[#C4C8CD]" />
    </Link>
  );
}

function Menu({ date }) {
  const review = async () => { try { const r = await api.post("/dailies/review", { date, barn: "" }); toast.success(`Marked reviewed (v${r.data.version})`); } catch (e) { toast.error(errMsg(e)); } };
  return (
    <DropdownMenu>
      <DropdownMenuTrigger className="h-9 w-9 rounded-full bg-[#F3F4F6] grid place-items-center" data-testid="dailies-menu-btn"><Ellipsis className="h-[18px] w-[18px]" /></DropdownMenuTrigger>
      <DropdownMenuContent align="end">
        <DropdownMenuItem onClick={review} data-testid="dailies-review-btn">Mark day reviewed</DropdownMenuItem>
        <DropdownMenuItem onClick={() => window.print()} data-testid="dailies-print-btn">Print</DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

export default function Dailies() {
  const me = useMe();
  const [sp, setSp] = useSearchParams();
  const today = todayDublin();
  const date = sp.get("date") || today;
  const setDate = (d) => setSp(d === today ? {} : { date: d });
  const [pick, setPick] = useState(false);
  const { data: d, error, loading } = useFetch(`/dailies2?date=${date}`, [date]);
  const groups = GROUPS.filter(([k]) => d?.counts?.[k] || ["vet_treatments", "monitoring", "exercise_feeding", "services", "racing_movements"].includes(k));
  return (
    <Page testid="dailies-page">
      <div className="flex items-center justify-between"><Big>Dailies</Big>
        <div className="flex gap-1 no-print">
          <button onClick={() => setPick(!pick)} className="h-9 w-9 rounded-full bg-[#F3F4F6] grid place-items-center" aria-label="Pick a date" data-testid="dailies-calendar-btn"><Calendar className="h-[18px] w-[18px]" /></button>
          <Menu date={date} />
        </div>
      </div>
      <div className="flex items-center justify-between mt-1 mb-4">
        <button onClick={() => setDate(shift(date, -1))} className="h-9 w-9 grid place-items-center" aria-label="Previous day" data-testid="diary-prev-day"><ChevronLeft className="h-5 w-5" /></button>
        <div className="text-[15px] font-semibold text-center" data-testid="diary-date-label">{dayLabel(date)}<small className="block text-[12px] text-[#6B7280] font-medium">{date === today ? "Today" : date < today ? "As it stood at the end of that day" : "Planned"}</small>
          {pick && <input type="date" value={date} onChange={(e) => { setDate(e.target.value); setPick(false); }} className="block mx-auto text-xs text-[#6B7280] bg-transparent mt-1" data-testid="diary-date-input" />}</div>
        <button onClick={() => setDate(shift(date, 1))} className="h-9 w-9 grid place-items-center" aria-label="Next day" data-testid="diary-next-day"><ChevronRight className={`h-5 w-5 ${date >= today ? "text-[#D1D5DB]" : ""}`} /></button>
      </div>
      <ErrorNote error={error} />
      {loading && !d ? <Spinner /> : d && <>
        {d.accounts && can(me, "accounts.view") && <AccountsCard a={d.accounts} date={date} />}
        {date === today && <Attention />}
        {groups.map(([k, label, Icon], i) => (
          <NavRow key={k} to={`/dailies/c/${k}?date=${date}`} icon={Icon} title={label} n={d.counts[k] || 0} last={i === groups.length - 1}
            sub={d.summaries[k] || "Nothing recorded"} alert={d.exceptions[k]} testid={`diary-cat-${k}`} />
        ))}
        {d.past && <p className="text-[12px] text-[#9CA3AF] mt-4 text-center" data-testid="dailies-asof-note">Shown as it was known at the end of that day. Later updates appear inside each item.</p>}
        <p className="text-[11px] text-[#9CA3AF] mt-2 text-center">Updated {fmtDT(new Date().toISOString())}</p>
      </>}
    </Page>
  );
}
