import { useEffect, useReducer, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { ChevronLeft, ChevronRight, ChevronDown, AlertCircle, Calendar, CalendarClock, Ellipsis, Stethoscope, Thermometer, Footprints, Scissors, Truck, Circle, Pill } from "lucide-react";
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

// the racing-green bar used on every Dailies screen, the same as the Chats screen
export function DailiesHeader({ title, date, setDate, back, backLabel = "Dailies", right }) {
  const today = todayDublin();
  const nav = useNavigate();
  return (
    <div className="sticky top-[var(--sat)] z-30 bg-[#1f3a2e] px-4 pt-3 pb-3 text-white" data-testid="dailies-bar">
      {back ? <button onClick={() => nav(back)} className="flex items-center gap-0.5 -ml-1.5 text-[15px] font-medium text-white/85 mb-1" data-testid="dailies-back"><ChevronLeft className="h-5 w-5" />{backLabel}</button>
        : <div className="flex items-center gap-2.5 min-w-0 mb-3">
          <span className="h-10 w-10 rounded-[10px] bg-white flex items-center justify-center shrink-0"><img src="/img/hdeb-logo.png" alt="" className="h-7 w-auto" /></span>
          <span className="min-w-0 leading-tight"><span className="block text-[18px] font-bold tracking-[-0.3px]">YardApp</span><span className="block text-[11.5px] text-white/75 truncate">Henry de Bromhead Racing</span></span>
        </div>}
      <div className="flex items-center justify-between gap-3">
        <h1 className={`${back ? "text-[23px]" : "text-[32px]"} leading-tight font-extrabold tracking-tight`} data-testid="dailies-heading">{title}</h1>
        <div className="flex items-center gap-1.5 no-print">
          {date !== today && <button onClick={() => setDate(today)} className="h-10 px-3.5 rounded-[12px] bg-white text-[#1f3a2e] text-[15px] font-bold active:scale-95 transition-transform" data-testid="dailies-today-btn">Today</button>}
          {/* the native date picker opens straight from the calendar icon */}
          <label className="relative overflow-hidden h-10 w-10 rounded-[12px] bg-[#e4eae0] text-[#1f3a2e] grid place-items-center active:scale-95 transition-transform cursor-pointer" aria-label="Pick a date" data-testid="dailies-calendar-btn">
            <Calendar className="h-5 w-5" />
            <input type="date" value={date} onChange={(e) => { if (e.target.value) setDate(e.target.value); }} onClick={(e) => { try { e.currentTarget.showPicker(); } catch { /* older browsers open it on tap */ } }}
              className="absolute inset-0 w-full h-full min-w-0 max-w-full opacity-0 cursor-pointer appearance-none" data-testid="diary-date-input" />
          </label>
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
    </div>
  );
}

export const useDay = () => {
  const [sp, setSp] = useSearchParams();
  const today = todayDublin();
  const date = sp.get("date") || today;
  return [date, (d) => setSp(d === today ? {} : { date: d }, { replace: true })];
};


function AttnCat({ c }) {
  const [open, setOpen] = useState(false);
  const dot = c.tone === "red" ? "bg-[#B42318]" : c.tone === "ai" ? "bg-[#7c6f9c]" : "bg-[#B8A47A]";
  return (
    <div className="border-t border-[#f1e4e2]" data-testid={`attention-cat-${c.key}`}>
      <button type="button" onClick={() => setOpen(!open)} className="w-full flex items-center gap-2.5 px-4 py-2.5 text-left" data-testid={`attention-cat-${c.key}-toggle`}>
        <span className={`h-2 w-2 rounded-full shrink-0 ${dot}`} />
        <span className="flex-1 text-[14.5px] font-semibold text-[#18261e]">{c.label}</span>
        <span className="text-[13px] font-bold tnum text-[#56625a]">{c.items.length}</span>
        <ChevronDown className={`h-4 w-4 text-[#8a948c] transition-transform ${open ? "rotate-180" : ""}`} />
      </button>
      {open && c.items.map((it) => (
        <Link key={it.id} to={c.link + (it.op_id ? `&op=${it.op_id}` : "")} className="flex items-baseline gap-2 pl-[34px] pr-4 py-2 border-t border-[#f6efee] active:bg-[#fbf6f5]" data-testid={`attention-item-${c.key}-${it.id}`}>
          <b className="text-[14.5px] font-bold text-[#18261e] break-words">{it.title}</b>
          <span className="flex-1 min-w-0 text-[13px] text-[#56625a] truncate">{it.line}</span>
          <ChevronRight className="h-4 w-4 text-[#C4C8CD] shrink-0 self-center" />
        </Link>))}
    </div>
  );
}

// slim, collapsed Requires Attention row for the selected day only; hidden when nothing is outstanding
function Attention({ date }) {
  const [open, setOpen] = useState(false);
  const { data } = useFetch(`/dailies/attention?date=${date}`, [date], { every: 15000 });
  if (!data || (!data.count && !data.pending)) return null;
  const n = data.count;
  return (
    <div className={`mx-4 mt-3 rounded-[14px] bg-white border ${n ? "border-[#F0B8B1]" : "border-[#e7e1cf]"} overflow-hidden`} data-testid="dailies-attention">
      <button type="button" onClick={() => setOpen(!open)} className="w-full flex items-center gap-2.5 px-4 h-11 text-left" data-testid="dailies-attention-row">
        <AlertCircle className={`h-[18px] w-[18px] shrink-0 ${n ? "text-[#B42318]" : "text-[#9a8a5c]"}`} />
        <span className="flex-1 text-[15px] font-semibold text-[#18261e]">{n ? "Requires attention" : "Results pending"}</span>
        <span className={`h-[22px] min-w-[22px] px-1.5 rounded-full text-[12.5px] font-bold tnum flex items-center justify-center ${n ? "bg-[#B42318] text-white" : "bg-[#efe9d8] text-[#6b5d33]"}`} data-testid="dailies-attention-count">{n || data.pending}</span>
        <ChevronDown className={`h-[18px] w-[18px] text-[#8a948c] transition-transform ${open ? "rotate-180" : ""}`} />
      </button>
      {open && data.categories.map((c) => <AttnCat key={c.key} c={c} />)}
    </div>
  );
}

// slim, collapsed count of supplier reschedules/cancellations for the day; each section links to its full banner
function Changes({ date, changes }) {
  const [open, setOpen] = useState(false);
  const secs = GROUPS.filter(([k]) => changes?.[k]?.length);
  const n = secs.reduce((a, [k]) => a + changes[k].length, 0);
  if (!n) return null;
  return (
    <div className="mx-4 mt-3 rounded-[14px] bg-white border border-[#E8C98A] overflow-hidden" data-testid="dailies-changes">
      <button type="button" onClick={() => setOpen(!open)} className="w-full flex items-center gap-2.5 px-4 h-11 text-left" data-testid="dailies-changes-row">
        <CalendarClock className="h-[18px] w-[18px] shrink-0 text-[#A4661A]" />
        <span className="flex-1 text-[15px] font-semibold text-[#18261e]">Changes to arrangements</span>
        <span className="h-[22px] min-w-[22px] px-1.5 rounded-full text-[12.5px] font-bold tnum flex items-center justify-center bg-[#A4661A] text-white" data-testid="dailies-changes-count">{n}</span>
        <ChevronDown className={`h-[18px] w-[18px] text-[#8a948c] transition-transform ${open ? "rotate-180" : ""}`} />
      </button>
      {open && secs.map(([k, label]) => (
        <Link key={k} to={`/dailies/c/${k}?date=${date}`} className="flex items-center gap-2.5 px-4 py-2.5 border-t border-[#f3e9d6] active:bg-[#fbf7ef]" data-testid={`dailies-changes-cat-${k}`}>
          <span className="h-2 w-2 rounded-full shrink-0 bg-[#A4661A]" />
          <span className="flex-1 text-[14.5px] font-semibold text-[#18261e]">{label}</span>
          <span className="text-[13px] font-bold tnum text-[#56625a]">{changes[k].length}</span>
          <ChevronRight className="h-4 w-4 text-[#C4C8CD] shrink-0" />
        </Link>))}
    </div>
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
  const { data: d, error, loading } = useFetch(`/dailies2?date=${date}`, [date], { every: 10000 });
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
        <Attention date={date} />
        <Changes date={date} changes={d.changes} />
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
