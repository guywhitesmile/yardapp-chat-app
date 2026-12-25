import { useCallback, useState } from "react";
import { ChevronDown, Pill, Stethoscope, Truck, Scissors, HeartPulse, Activity, Receipt } from "lucide-react";
import { toast } from "sonner";
import { api, useFetch, errMsg } from "@/lib/api";
import { Spinner, ErrorNote } from "@/components/Shell";
import { DailiesHeader, useDay } from "@/pages/Dailies";
import { e2, TripRow, TripSheet, JobRow, JobSheet, MedRow, MedSheet } from "@/components/AccountsCards";

const ICON = { treatments: Pill, veterinary: Stethoscope, clipping: Scissors, chiropractor: HeartPulse, physio: Activity, racing_transport: Truck };

function Section({ s, children }) {
  const [open, setOpen] = useState(false);
  const I = ICON[s.key] || Receipt;
  return (
    <section className="rounded-[16px] overflow-hidden bg-white border border-[#e7e8e1]" data-testid={`acct-section-${s.key}`}>
      <button type="button" onClick={() => setOpen(!open)} aria-expanded={open} className={`w-full flex items-center gap-3 px-3.5 py-3 text-left transition-colors ${open ? "bg-[#f4f6f1]" : "active:bg-[#f4f6f1]"}`} data-testid={`acct-toggle-${s.key}`}>
        <span className="h-9 w-9 shrink-0 rounded-[10px] bg-[#eef1ea] flex items-center justify-center"><I className="h-[18px] w-[18px] text-[#1f3a2e]" /></span>
        <span className="flex-1 min-w-0"><b className="block text-[16.5px] font-bold text-[#18261e]">{s.label}</b>
          <small className="block text-[12.5px] text-[#6b746d]" data-testid={`acct-sub-${s.key}`}>{s.count ? `${s.count} chargeable${s.to_price ? ` · ${s.to_price} to price` : ""}` : "Nothing chargeable"}</small></span>
        {s.count > 0 && !(s.total === 0 && s.to_price) && <span className="text-[15.5px] font-extrabold tnum text-[#18261e]" data-testid={`acct-total-${s.key}`}>{e2(s.total)}</span>}
        <ChevronDown className={`h-5 w-5 text-[#8a948c] transition-transform duration-200 ${open ? "rotate-180" : ""}`} />
      </button>
      {open && <div className="border-t border-[#eef0ea]">{s.count ? children : <p className="px-4 py-3.5 text-[14px] text-[#8a948c]">Nothing chargeable on this day</p>}</div>}
    </section>
  );
}

function Treatments({ s, open }) {
  return s.horses.flatMap((h, x) => h.items.map((it, y) => <MedRow key={it.id || `${x}-${y}`} h={h} it={it} x={x} y={y} onOpen={() => open({ type: "med", h, it })} />));
}

function Distances({ courses, reload }) {
  const [open, setOpen] = useState(false);
  const save = async (name, raw) => {
    const km = raw.trim() ? parseFloat(raw.replace(",", ".")) : null;
    try { await api.post("/accounts/racecourses", { name, km }); toast.success(`${name} saved`); reload(); } catch (e) { toast.error(errMsg(e)); }
  };
  return (
    <section className="rounded-[16px] bg-white border border-[#e7e8e1] overflow-hidden" data-testid="acct-distances">
      <button type="button" onClick={() => setOpen(!open)} className="w-full flex items-center gap-3 px-4 py-3.5 text-left" data-testid="acct-distances-toggle">
        <span className="flex-1"><b className="block text-[16px] font-bold">Racecourse distances</b><small className="text-[13px] text-[#6b746d]">Kilometres one way from the yard · set once</small></span>
        <ChevronDown className={`h-5 w-5 text-[#8a948c] transition-transform ${open ? "rotate-180" : ""}`} />
      </button>
      {open && courses.map((c) => (
        <label key={c.name} className="flex items-center gap-3 px-4 py-2 border-t border-[#f1f2ee]">
          <span className="flex-1 text-[15px]">{c.name}</span>
          <input defaultValue={c.km ?? ""} inputMode="decimal" placeholder="km" onBlur={(e) => e.target.value !== String(c.km ?? "") && save(c.name, e.target.value)}
            className="w-[84px] h-9 rounded-[10px] border border-[#cfd8cc] px-2 text-right tnum focus:outline-none focus:border-[#1f3a2e]" data-testid={`acct-miles-${c.name}`} />
        </label>
      ))}
    </section>
  );
}

function Notes({ prices }) {
  const [open, setOpen] = useState(false);
  return (
    <div data-testid="acct-notes">
      <button type="button" onClick={() => setOpen(!open)} aria-expanded={open} className="flex items-center gap-1.5 px-1 py-2 text-[14px] text-[#56625a]" data-testid="acct-notes-toggle">
        <ChevronDown className={`h-4 w-4 transition-transform ${open ? "rotate-180" : ""}`} />Accounts charging notes
      </button>
      {open && <p className="px-1 pb-2 text-[13px] leading-[1.45] text-[#6b746d]" data-testid="acct-notes-body">Peptizole {e2(prices.peptizole)} and Antepsin {e2(prices.antepsin)} per confirmed tube are the only agreed charges. Racing / Transport appears only when the driver confirms at least one horse travelled; its charging formula is to be agreed. Other items are kept as evidence marked "rule to be agreed". Farrier work is not charged to owners. Each horse shows its registered owner from HRI (or recorded ownership shares, where entered).</p>}
    </div>
  );
}

const LABEL = { veterinary: "Veterinary", clipping: "Clipping", chiropractor: "Chiropractor", physio: "Physio" };

// the open detail sheet; the sections, their open state, the date and the scroll position stay as they were underneath
function Detail({ sel, date, close }) {
  if (sel.type === "trip") return <TripSheet t={sel.t} i={sel.i} nth={sel.nth} onClose={close} />;
  if (sel.type === "job") return <JobSheet j={sel.j} k={sel.k} i={sel.i} label={LABEL[sel.k]} date={date} onClose={close} />;
  return <MedSheet h={sel.h} it={sel.it} date={date} onClose={close} />;
}

export default function AccountsDay() {
  const [date, setDate] = useDay();
  const [sel, setSel] = useState(null);
  const close = useCallback(() => setSel(null), []);
  const { data: d, error, loading, reload } = useFetch(`/accounts/day?date=${date}`, [date], { every: 15000 });
  const sec = (k) => d.sections.find((s) => s.key === k);
  const trips = d?.sections.find((s) => s.key === "racing_transport")?.trips || [];
  // same destination twice the same day: name the driver when the drivers differ, otherwise number them (each trip stays distinct, never merged)
  const nth = (t, i) => {
    const same = trips.filter((x) => x.racecourse === t.racecourse);
    if (same.length < 2) return null;
    const ds = same.map((x) => x.driver || "");
    return t.driver && new Set(ds).size === ds.length ? `Driver ${t.driver}` : `${trips.slice(0, i + 1).filter((x) => x.racecourse === t.racecourse).length} of ${same.length}`;
  };
  return (
    <div className="max-w-[560px] mx-auto pb-32 bg-[#f8f7f2] min-h-[calc(100dvh-var(--sat))]" data-testid="accounts-day">
      <DailiesHeader title="Accounts" date={date} setDate={(x) => { setSel(null); setDate(x); }} back="/you" backLabel="You" />
      <div className="px-4 pt-4 space-y-2.5">
        <ErrorNote error={error} />
        {loading && !d ? <Spinner /> : d && <>
          <div className="rounded-[16px] bg-white border border-[#e7e8e1] px-4 py-3 flex items-center justify-between gap-3" data-testid="acct-day-total">
            <span className="min-w-0"><small className="block text-[12px] font-semibold text-[#6b746d]">Potential charges this day</small>
              {d.sections.some((s) => s.to_price) && <small className="block text-[12.5px] text-[#B45309]">+ {d.sections.reduce((n, s) => n + s.to_price, 0)} still to price — not in the total</small>}</span>
            <b className="text-[24px] font-extrabold tnum text-[#1f3a2e]">{e2(d.total)}</b>
          </div>
          <Section s={sec("treatments")}><Treatments s={sec("treatments")} open={setSel} /></Section>
          {["veterinary", "clipping", "chiropractor", "physio"].filter((k) => sec(k)).map((k) => (
            <Section key={k} s={sec(k)}>{sec(k).jobs.map((j, i) => <JobRow key={j.id || i} j={j} k={k} i={i} onOpen={() => setSel({ type: "job", j, k, i })} />)}</Section>))}
          <Section s={sec("racing_transport")}>{trips.map((t, i) => <TripRow key={t.id || i} t={t} i={i} nth={nth(t, i)} onOpen={() => setSel({ type: "trip", t, i, nth: nth(t, i) })} />)}</Section>
          <Notes prices={d.prices} />
          <Distances courses={d.racecourses} reload={reload} />
        </>}
      </div>
      {sel && <Detail sel={sel} date={date} close={close} />}
    </div>
  );
}
