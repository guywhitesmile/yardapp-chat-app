import { useEffect, useReducer, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { ChevronLeft, ChevronRight, Calendar, Ellipsis, Stethoscope, Thermometer, Footprints, Scissors, Truck, Circle, Pill } from "lucide-react";
import { toast } from "sonner";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { api, errMsg, useFetch, todayDublin, fmtDT, warmDay, outbox } from "@/lib/api";
import { Spinner, ErrorNote } from "@/components/Shell";
import { useMe, can } from "@/App";
import { medKey } from "@/components/MedChecklist";

export const GROUPS = [
  ["treatments", "Treatments & Medication", Pill], ["veterinary", "Veterinary", Stethoscope], ["monitoring", "Horse Monitoring", Thermometer],
  ["exercise_feeding", "Exercise & Feeding", Footprints], ["services", "Horse Services", Scissors], ["racing_movements", "Racing / Transport", Truck], ["other", "Other", Circle],
];
const ALWAYS = ["treatments", "veterinary", "monitoring", "exercise_feeding", "services", "racing_movements"];
export const shift = (d, n) => { const x = new Date(d + "T12:00:00"); x.setDate(x.getDate() + n); return x.toISOString().slice(0, 10); };
export const dayLabel = (d) => new Date(d + "T12:00:00").toLocaleDateString("en-IE", { weekday: "long", day: "numeric", month: "long" });
const e2 = (v) => `€${Number(v || 0).toFixed(2)}`;
const bucketValue = (b) => !b.count ? "€0.00" : b.unknown_count >= b.count ? "amount unknown" : `${e2(b.known_value)}${b.unknown_count ? ` + ${b.unknown_count} unknown` : ""}`;

// the racing-green bar used on every Dailies screen, the same as the Chats screen
export function DailiesHeader({ title, date, setDate, back, backLabel = "Dailies", right }) {
  const today = todayDublin();
  const nav = useNavigate();
  const [pick, setPick] = useState(false);
  return (
    <div className="sticky top-[var(--sat)] z-30 bg-[#1f3a2e] px-4 pt-3 pb-3 text-white" data-testid="dailies-bar">
      {back ? <button onClick={() => nav(back)} className="flex items-center gap-0.5 -ml-1.5 text-[15px] font-medium text-white/85 mb-1" data-testid="dailies-back"><ChevronLeft className="h-5 w-5" />{backLabel}</button>
        : <div className="flex items-center gap-2.5 min-w-0 mb-3">
          <span className="h-10 w-10 rounded-[10px] bg-white flex items-center justify-center shrink-0"><img src="/img/hdeb-logo.png" alt="" className="h-7 w-auto" /></span>
          <span className="min-w-0 leading-tight"><span className="block text-[18px] font-bold tracking-[-0.3px]">YardApp</span><span className="block text-[11.5px] text-white/75 truncate">Henry de Bromhead Racing</span></span>
        </div>}
      <div className="flex items-center justify-between gap-3">
        <h1 className={`${back ? "text-[23px]" : "text-[32px]"} leading-tight font-extrabold tracking-tight`} data-testid="dailies-heading">{title}</h1>
        <div className="flex gap-1.5 no-print">
          <button onClick={() => setPick(!pick)} className="h-10 w-10 rounded-[12px] bg-[#e4eae0] text-[#1f3a2e] grid place-items-center active:scale-95 transition-transform" aria-label="Pick a date" data-testid="dailies-calendar-btn"><Calendar className="h-5 w-5" /></button>
          {right}
        </div>
      </div>
      <div className="mt-3 flex items-center justify-between rounded-[12px] bg-white/10 h-12 px-1">
        <button onClick={() => setDate(shift(date, -1))} className="h-10 w-10 grid place-items-center rounded-[10px] active:bg-white/10" aria-label="Previous day" data-testid="diary-prev-day"><ChevronLeft className="h-5 w-5" /></button>
        <div className="text-center leading-tight" data-testid="diary-date-label">
          <span className="block text-[15.5px] font-semibold">{dayLabel(date)}</span>
          <span className="block text-[12px] text-white/70">{date === today ? "Today" : date < today ? "Earlier day" : "Planned"}</span>
        </div>
        <button onClick={() => setDate(shift(date, 1))} className="h-10 w-10 grid place-items-center rounded-[10px] active:bg-white/10" aria-label="Next day" data-testid="diary-next-day"><ChevronRight className="h-5 w-5" /></button>
      </div>
      {pick && <input type="date" value={date} onChange={(e) => { if (e.target.value) setDate(e.target.value); setPick(false); }}
        className="mt-2 w-full h-11 rounded-[12px] bg-white text-[#18261e] px-3 text-[16px]" data-testid="diary-date-input" />}
    </div>
  );
}

export const useDay = () => {
  const [sp, setSp] = useSearchParams();
  const today = todayDublin();
  const date = sp.get("date") || today;
  return [date, (d) => setSp(d === today ? {} : { date: d }, { replace: true })];
};

function AccountsCard({ a, date }) {
  const n = a.combined.count;
  const parts = [
    `Today ${a.today.count} · ${bucketValue(a.today)}`, `Earlier ${a.previous.count} · ${bucketValue(a.previous)}`,
    ...(a.later?.count ? [`Later dates ${a.later.count} · ${bucketValue(a.later)}`] : []),
    ...(a.held.count ? [`Held ${a.held.count} · ${bucketValue(a.held)}`] : []),
  ];
  const allUnknown = n > 0 && a.combined.unknown_count === n;
  return (
    <Link to={`/dailies/accounts?date=${date}`} className="block rounded-[16px] bg-white border border-[#e7e8e1] px-4 pt-3.5 pb-3 mx-4 mt-3 active:bg-[#eef1ea] transition-colors" data-testid="dailies-accounts-card">
      <div className="flex items-center justify-between"><b className="text-[13px] text-[#1f3a2e] font-bold tracking-wide">ACCOUNTS{a.basis === "current" ? " · CURRENT" : ""}</b><ChevronRight className="h-[18px] w-[18px] text-[#8a948c]" /></div>
      {n === 0 ? <div className="text-[19px] font-bold mt-1 text-[#18261e]" data-testid="dailies-accounts-known">No outstanding charges</div>
        : allUnknown ? <div className="text-[22px] font-extrabold tracking-[-0.02em] mt-1 text-[#B45309]" data-testid="dailies-accounts-known">{n} to review<small className="text-[14px] text-[#56625a] font-medium ml-1.5">amounts not known yet (all dates)</small></div>
        : <div className="text-[26px] font-extrabold tracking-[-0.02em] mt-1 text-[#18261e]" data-testid="dailies-accounts-known">{e2(a.combined.known_value)}<small className="text-[14px] text-[#56625a] font-medium ml-1.5">known, outstanding (all dates)</small></div>}
      {n > 0 && <p className="text-[13px] text-[#56625a] mt-0.5" data-testid="dailies-accounts-breakdown">{parts.join("  ·  ")}</p>}
      {a.combined.unknown_count > 0 && !allUnknown && <p className="text-[13px] text-[#B45309] font-semibold mt-0.5" data-testid="dailies-accounts-unknown">+ {a.combined.unknown_count} without an amount yet — not in the total</p>}
      {a.basis === "current" && <p className="text-[12px] text-[#8a948c] mt-0.5" data-testid="dailies-accounts-basis">{a.label}</p>}
    </Link>
  );
}

function Attention() {
  const { data } = useFetch("/attention");
  if (!data?.length) return null;
  const names = [...new Set(data.map((x) => x.plain?.horses?.[0] || x.activity?.horse_names?.[0] || "").filter(Boolean))].slice(0, 2);
  return (
    <Link to="/dailies/attention" className="flex items-center gap-3 mx-4 mt-3 px-4 py-3 rounded-[16px] bg-[#FEF6E7] active:opacity-90" data-testid="dailies-attention-row">
      <span className="h-2 w-2 rounded-full bg-[#D97706] shrink-0" />
      <span className="flex-1 text-[15px] min-w-0 truncate"><b className="font-semibold">{data.length} {data.length === 1 ? "question" : "questions"}</b><span className="text-[#56625a]"> · {names.join(", ")}</span></span>
      <ChevronRight className="h-[18px] w-[18px] text-[#8a948c]" />
    </Link>
  );
}

function Menu({ date }) {
  const review = async () => { try { const r = await api.post("/dailies/review", { date, barn: "" }); toast.success(`Marked reviewed (v${r.data.version})`); } catch (e) { toast.error(errMsg(e)); } };
  return (
    <DropdownMenu>
      <DropdownMenuTrigger className="h-10 w-10 rounded-[12px] border border-white/80 text-white grid place-items-center active:bg-white/10" data-testid="dailies-menu-btn"><Ellipsis className="h-5 w-5" /></DropdownMenuTrigger>
      <DropdownMenuContent align="end">
        <DropdownMenuItem onClick={review} data-testid="dailies-review-btn">Mark day reviewed</DropdownMenuItem>
        <DropdownMenuItem onClick={() => window.print()} data-testid="dailies-print-btn">Print</DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

function GroupRow({ to, Icon, title, n, testid }) {
  return (
    <Link to={to} className="flex items-center gap-3 pl-4 active:bg-[#eef1ea] transition-colors" data-testid={testid}>
      <span className="h-12 w-12 rounded-full bg-[#e4eae0] text-[#1f3a2e] grid place-items-center shrink-0"><Icon className="h-[22px] w-[22px]" /></span>
      <span className="flex-1 min-w-0 py-[18px] pr-4 border-b border-[#e7e8e1] flex items-center gap-2">
        <b className="flex-1 font-bold text-[17px] text-[#18261e] truncate">{title}</b>
        {n > 0 && <span className="h-[22px] min-w-[22px] px-1.5 rounded-full bg-[#1f3a2e] text-white text-[12.5px] font-bold tnum flex items-center justify-center shrink-0" data-testid={`${testid}-count`}>{n}</span>}
        <ChevronRight className="h-5 w-5 text-[#8a948c] shrink-0" />
      </span>
    </Link>
  );
}

export default function Dailies() {
  const me = useMe();
  const today = todayDublin();
  const [date, setDate] = useDay();
  const { data: d, error, loading } = useFetch(`/dailies2?date=${date}`, [date]);
  const [, bump] = useReducer((x) => x + 1, 0);
  useEffect(() => { window.addEventListener("ya:outbox", bump); return () => window.removeEventListener("ya:outbox", bump); }, []);
  useEffect(() => { if (d) { warmDay(shift(date, -1)); warmDay(shift(date, 1)); } }, [d?.date]); // eslint-disable-line react-hooks/exhaustive-deps
  // a tick still waiting on the phone already counts as done (only while the saved list still shows it open), so the number never jumps
  const openIds = new Set((d?.meds?.sections || []).flatMap((s) => s.rows).filter((r) => ["due", "not_confirmed"].includes(r.state)).map((r) => r.row_key || r.instruction_id));
  const waitingTicks = outbox.all().filter((i) => i.type === "med" && i.payload.date === date && !i.failed && openIds.has(medKey(i.payload))).length;
  const count = (k) => Math.max(0, (d?.counts?.[k] || 0) - (k === "treatments" ? waitingTicks : 0));
  const groups = GROUPS.filter(([k]) => count(k) || ALWAYS.includes(k));
  return (
    <div className="max-w-[560px] mx-auto pb-32 bg-[#f8f7f2] min-h-[calc(100dvh-var(--sat))]" data-testid="dailies-page">
      <DailiesHeader title="Dailies" date={date} setDate={setDate} right={<Menu date={date} />} />
      <ErrorNote error={error} />
      {loading && !d ? <Spinner /> : d && <>
        {/* the older Accounts & billing summary card is retired (history stays under You → Accounts & billing); Accounts is You → Accounts */}
        {date === today && <Attention />}
        <div className="mt-2">
          {groups.map(([k, label, Icon]) => (
            <GroupRow key={k} to={`/dailies/c/${k}?date=${date}`} Icon={Icon} title={label} n={count(k)} testid={`diary-cat-${k}`} />
          ))}
        </div>
        {d.past && <p className="text-[12px] text-[#8a948c] mt-4 px-4 text-center" data-testid="dailies-asof-note">Shown as it was known at the end of that day. Later updates appear inside each item.</p>}
        <p className="text-[11px] text-[#8a948c] mt-2 text-center">Updated {fmtDT(new Date().toISOString())}</p>
      </>}
    </div>
  );
}
