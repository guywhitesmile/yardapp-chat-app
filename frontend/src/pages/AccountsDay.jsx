import { useState } from "react";
import { ChevronDown, Pill, Stethoscope, Truck, Scissors, HeartPulse, Activity, Receipt } from "lucide-react";
import { toast } from "sonner";
import { api, useFetch, errMsg, fmtTime } from "@/lib/api";
import { Spinner, ErrorNote } from "@/components/Shell";
import { DailiesHeader, useDay } from "@/pages/Dailies";
import { e2, Owner, Notice, TripCard, JobCard } from "@/components/AccountsCards";

const ICON = { treatments: Pill, veterinary: Stethoscope, clipping: Scissors, chiropractor: HeartPulse, physio: Activity, racing_transport: Truck };
const Price = ({ v, rule }) => (v == null ? <span className="text-[13px] font-semibold text-[#B45309] whitespace-nowrap">{rule === "rule_to_agree" ? "rule to be agreed" : "price to be set"}</span> : <span className="text-[15px] font-bold tnum">{e2(v)}</span>);

function Section({ s, children }) {
  const [open, setOpen] = useState(false);
  const I = ICON[s.key] || Receipt;
  return (
    <section className="rounded-[16px] overflow-hidden bg-white border border-[#e7e8e1]" data-testid={`acct-section-${s.key}`}>
      <button type="button" onClick={() => setOpen(!open)} aria-expanded={open} className="w-full flex items-center gap-3 px-4 py-3.5 text-left active:bg-[#f4f6f1]" data-testid={`acct-toggle-${s.key}`}>
        <I className="h-5 w-5 text-[#1f3a2e] shrink-0" />
        <span className="flex-1 min-w-0"><b className="block text-[17px] font-bold text-[#18261e]">{s.label}</b>
          <small className="block text-[13px] text-[#6b746d]" data-testid={`acct-sub-${s.key}`}>{s.count ? `${s.count} chargeable${s.to_price ? ` · ${s.to_price} to price` : ""}` : "Nothing chargeable"}</small></span>
        {s.count > 0 && (s.total === 0 && s.to_price ? <span className="text-[13px] font-semibold text-[#B45309] whitespace-nowrap" data-testid={`acct-total-${s.key}`}>price to be set</span>
          : <span className="text-[16px] font-extrabold tnum text-[#18261e]" data-testid={`acct-total-${s.key}`}>{e2(s.total)}</span>)}
        <ChevronDown className={`h-5 w-5 text-[#8a948c] transition-transform duration-200 ${open ? "rotate-180" : ""}`} />
      </button>
      {open && <div className="border-t border-[#eef0ea]">{s.count ? children : <p className="px-4 py-4 text-[14px] text-[#8a948c]">Nothing chargeable on this day</p>}</div>}
    </section>
  );
}

function Treatments({ s }) {
  return s.horses.map((h) => (
    <div key={h.horse.id} className="border-t border-[#f1f2ee] first:border-t-0 px-4 py-2.5" data-testid={`acct-horse-${h.horse.id}`}>
      <b className="block text-[15.5px] font-bold text-[#18261e]">{h.horse.name}</b>
      <Owner o={h} testid={`acct-owner-${h.horse.id}`} />
      <Notice amount={0} owners={[h]} testid={`acct-alloc-${h.horse.id}`} />
      {h.items.map((i, k) => (
        <div key={k} className="flex items-baseline gap-2 text-[14px] text-[#374151] mt-0.5">
          <span className="flex-1 min-w-0">{i.label}{i.qty ? ` · ${i.qty} tube${i.qty === 1 ? "" : "s"}` : ""}{i.unit_price != null && i.qty > 1 ? ` × ${e2(i.unit_price)}` : ""}<small className="text-[#8a948c]"> · {i.by} {fmtTime(i.at)}</small>{i.note && <small className="block text-[12px] font-semibold text-[#B45309]">{i.note}</small>}</span>
          <Price v={i.amount} rule={i.chargeability} />
        </div>
      ))}
    </div>
  ));
}

function Distances({ courses, reload }) {
  const [open, setOpen] = useState(false);
  const save = async (name, raw) => {
    const miles = raw.trim() ? parseFloat(raw.replace(",", ".")) : null;
    try { await api.post("/accounts/racecourses", { name, miles }); toast.success(`${name} saved`); reload(); } catch (e) { toast.error(errMsg(e)); }
  };
  return (
    <section className="rounded-[16px] bg-white border border-[#e7e8e1] overflow-hidden" data-testid="acct-distances">
      <button type="button" onClick={() => setOpen(!open)} className="w-full flex items-center gap-3 px-4 py-3.5 text-left" data-testid="acct-distances-toggle">
        <span className="flex-1"><b className="block text-[16px] font-bold">Racecourse distances</b><small className="text-[13px] text-[#6b746d]">Miles one way from the yard · set once</small></span>
        <ChevronDown className={`h-5 w-5 text-[#8a948c] transition-transform ${open ? "rotate-180" : ""}`} />
      </button>
      {open && courses.map((c) => (
        <label key={c.name} className="flex items-center gap-3 px-4 py-2 border-t border-[#f1f2ee]">
          <span className="flex-1 text-[15px]">{c.name}</span>
          <input defaultValue={c.miles ?? ""} inputMode="decimal" placeholder="miles" onBlur={(e) => e.target.value !== String(c.miles ?? "") && save(c.name, e.target.value)}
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
      {open && <p className="px-1 pb-2 text-[13px] leading-[1.45] text-[#6b746d]" data-testid="acct-notes-body">Peptizole {e2(prices.peptizole)} and Antepsin {e2(prices.antepsin)} per confirmed tube are the only agreed charges. Racing / Transport appears only when the driver confirms at least one horse travelled; its charging formula is to be agreed. Other items are kept as evidence marked "rule to be agreed". Farrier work is not charged to owners. Owners come from verified dated shares when recorded, otherwise from HRI; HRI gives no shares or Yardman account, so those stay marked as required.</p>}
    </div>
  );
}

export default function AccountsDay() {
  const [date, setDate] = useDay();
  const { data: d, error, loading, reload } = useFetch(`/accounts/day?date=${date}`, [date], { every: 15000 });
  const sec = (k) => d.sections.find((s) => s.key === k);
  return (
    <div className="max-w-[560px] mx-auto pb-32 bg-[#f8f7f2] min-h-[calc(100dvh-var(--sat))]" data-testid="accounts-day">
      <DailiesHeader title="Accounts" date={date} setDate={setDate} back="/you" backLabel="You" />
      <div className="px-4 pt-4 space-y-3">
        <ErrorNote error={error} />
        {loading && !d ? <Spinner /> : d && <>
          <div className="rounded-[16px] bg-[#1f3a2e] text-white px-4 py-3.5" data-testid="acct-day-total">
            <small className="block text-[12px] font-bold tracking-[0.06em] text-white/70">POTENTIAL CHARGES THIS DAY</small>
            <b className="text-[28px] font-extrabold tnum">{e2(d.total)}</b>
            {d.sections.some((s) => s.to_price) && <small className="block text-[13px] text-[#f5d99a]">+ {d.sections.reduce((n, s) => n + s.to_price, 0)} items still to price — not in the total</small>}
          </div>
          <Section s={sec("treatments")}><Treatments s={sec("treatments")} /></Section>
          {["veterinary", "clipping", "chiropractor", "physio"].filter((k) => sec(k)).map((k) => (
            <Section key={k} s={sec(k)}>{sec(k).jobs.map((j, i) => <JobCard key={i} j={j} k={k} i={i} />)}</Section>))}
          <Section s={sec("racing_transport")}>{sec("racing_transport").trips.map((t, i) => <TripCard key={t.id || i} t={t} i={i} />)}</Section>
          <Notes prices={d.prices} />
          <Distances courses={d.racecourses} reload={reload} />
        </>}
      </div>
    </div>
  );
}
