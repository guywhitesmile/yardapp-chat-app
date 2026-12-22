import { useState } from "react";
import { ChevronDown, Pill, Stethoscope, Truck, Scissors, HeartPulse, Activity, Receipt } from "lucide-react";
import { toast } from "sonner";
import { api, useFetch, errMsg, fmtTime } from "@/lib/api";
import { Spinner, ErrorNote } from "@/components/Shell";
import { DailiesHeader, useDay } from "@/pages/Dailies";
import { HriResult } from "@/pages/Portal";

const e2 = (v) => `€${Number(v || 0).toFixed(2)}`;
const ICON = { treatments: Pill, veterinary: Stethoscope, clipping: Scissors, chiropractor: HeartPulse, physio: Activity, racing_transport: Truck };
const Price = ({ v, rule }) => (v == null ? <span className="text-[13px] font-semibold text-[#B45309] whitespace-nowrap">{rule === "rule_to_agree" ? "rule to be agreed" : "price to be set"}</span> : <span className="text-[15px] font-bold tnum">{e2(v)}</span>);
const ownerTxt = (os) => (os && os.length ? os.map((o) => `${o.name || "account not linked"}${o.share != null && Number(o.share) < 1 ? ` ${Math.round(Number(o.share) * 100)}%` : ""}`).join(", ") : "Owner not established for this date");
const Gap = ({ a, testid }) => (a && a.status !== "complete" ? <small className="block text-[12px] font-semibold text-[#B45309]" data-testid={testid}>Billing allocation unresolved: {a.reason}</small> : null);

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

const Row = ({ title, sub, right, testid }) => (
  <div className="flex items-start gap-3 px-4 py-2.5 border-t border-[#f1f2ee] first:border-t-0" data-testid={testid}>
    <span className="flex-1 min-w-0 leading-[1.3]"><b className="block text-[15.5px] font-bold text-[#18261e]">{title}</b>{sub && <small className="block text-[13px] text-[#56625a]">{sub}</small>}</span>
    <span className="shrink-0 text-right">{right}</span>
  </div>
);

function Treatments({ s }) {
  return s.horses.map((h) => (
    <div key={h.horse.id} className="border-t border-[#f1f2ee] first:border-t-0 px-4 py-2.5" data-testid={`acct-horse-${h.horse.id}`}>
      <b className="block text-[15.5px] font-bold text-[#18261e]">{h.horse.name}</b>
      <small className="block text-[12px] text-[#8a948c]" data-testid={`acct-owner-${h.horse.id}`}>{ownerTxt(h.owners)}</small>
      <Gap a={h.allocation} testid={`acct-alloc-${h.horse.id}`} />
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
            <Section key={k} s={sec(k)}>{sec(k).jobs.map((j, i) => <Row key={i} title={j.horses.filter(Boolean).join(", ")} sub={<>{`${j.title} · done by ${j.by} ${fmtTime(j.at)}`}{j.result && <span className="block">Result: {j.result}</span>}{j.review && <b className="block text-[#B42318] font-semibold" data-testid={`acct-review-${k}-${i}`}>{j.review}</b>}</>} right={<Price v={j.amount} rule={j.chargeability} />} testid={`acct-${k}-${i}`} />)}</Section>))}
          <Section s={sec("racing_transport")}>{sec("racing_transport").trips.map((t, i) => (
            <Row key={i} title={`${t.racecourse}${t.kind === "custom" ? " · own trip" : ""}${t.journey > 1 ? ` · lorry ${t.journey}` : ""} · ${t.kind === "custom" ? "non-racing" : t.miles_set ? `${t.miles_return} miles there & back (standard)` : "distance not set"}${t.driver_miles ? ` · driver: ${t.driver_miles.value} miles total` : ""}`} testid={`acct-trip-${i}`} right={<Price v={t.amount} rule={t.chargeability} />}
              sub={<>{t.horses.map((h, k) => <span key={k} className="block">{h.name}{h.weight_kg ? ` · ${h.weight_kg} kg` : ""} <HriResult r={h.hri} testid={`acct-hri-${i}-${k}`} /><Gap a={h.allocation} testid={`acct-trip-alloc-${i}-${k}`} /></span>)}
                {`Staff: ${t.staff.join(", ") || "—"}`}<br />{`Driver: ${t.driver || "—"}`}{t.review && <b className="block text-[#B42318] font-semibold">{t.review}</b>}</>} />))}</Section>
          <p className="text-[12.5px] text-[#8a948c] text-center px-2">Peptizole {e2(d.prices.peptizole)} and Antepsin {e2(d.prices.antepsin)} per confirmed tube are the only agreed charges. Racing / Transport appears only when the driver confirms at least one horse travelled; its charging formula is to be agreed. Other items are kept as evidence marked "rule to be agreed". Farrier work is not charged to owners.</p>
          <Distances courses={d.racecourses} reload={reload} />
        </>}
      </div>
    </div>
  );
}
