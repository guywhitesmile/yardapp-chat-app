import { useEffect } from "react";
import { ChevronRight, X } from "lucide-react";
import { fmtTime } from "@/lib/api";
import { HriResult } from "@/pages/Portal";

export const e2 = (v) => `€${Number(v || 0).toFixed(2)}`;
const AMBER = "text-[#B45309]";
const dmy = (d) => new Date(`${d}T12:00:00`).toLocaleDateString("en-IE", { day: "numeric", month: "short" });
const dlong = (d) => new Date(`${d}T12:00:00`).toLocaleDateString("en-IE", { weekday: "long", day: "numeric", month: "long" });
const tubes = (n) => `${n} tube${n === 1 ? "" : "s"}`;

// the registered owner under each horse; an amber line only when the owner is unknown, ambiguous or uncertain for that date
export function Owner({ o, testid }) {
  const shares = o?.owners || [];
  const hri = o?.hri_owner;
  const warn = o?.owner_status?.warning;
  const name = shares.length ? shares.map((s) => `${s.name || "Owner"}${s.share != null && Number(s.share) < 1 ? ` ${Math.round(Number(s.share) * 100)}%` : ""}`).join(", ") : hri?.name;
  return (
    <span className="block" data-testid={testid}>
      {name && <small className="block text-[13px] text-[#56625a]">Owner: {name}{!shares.length && hri?.basis === "last_observed_before" && <span className="text-[#8a948c]"> · seen in HRI {dmy(hri.observed_on)}</span>}</small>}
      {warn && <small className={`block text-[12.5px] font-semibold ${AMBER}`} data-testid={`${testid}-warning`}>{warn}</small>}
    </span>
  );
}

// the pricing status: the agreed amount, or a small amber "Price to be set" (never a banner)
export const PriceTag = ({ amount, testid }) => (amount != null
  ? <b className="text-[15px] font-bold tnum text-[#18261e] whitespace-nowrap" data-testid={testid}>{e2(amount)}</b>
  : <small className={`text-[12.5px] font-semibold ${AMBER} whitespace-nowrap`} data-testid={testid}>Price to be set</small>);

// one compact, tappable summary line: bold name, smaller description, figure/price on the right, chevron
export function Row({ title, sub, right, below, flag, warn, onOpen, testid }) {
  return (
    <button type="button" onClick={onOpen} className="w-full flex items-center gap-2.5 px-4 py-3 text-left border-t border-[#eef0ea] first:border-t-0 active:bg-[#f4f6f1] transition-colors" data-testid={testid}>
      <span className="flex-1 min-w-0">
        <b className="block text-[16px] leading-[1.25] font-bold text-[#18261e] break-words">{title}</b>
        <small className="block text-[13px] leading-[1.35] text-[#6b746d] break-words">{sub}</small>
        {flag && <small className="block text-[12px] font-semibold text-[#B42318]">{flag}</small>}
        {warn && <small className={`block text-[12px] font-semibold ${AMBER}`}>{warn}</small>}
      </span>
      <span className="shrink-0 flex flex-col items-end gap-0.5 text-right">{right}{below}</span>
      <ChevronRight className="h-5 w-5 text-[#9aa39b] shrink-0" />
    </button>
  );
}

// the detail bottom sheet, the same pattern as the structured input sheet; the page behind does not scroll
export function AcctSheet({ title, sub, onClose, children, testid }) {
  useEffect(() => {
    const html = document.documentElement, prev = html.style.overflow;
    html.style.overflow = "hidden";
    const esc = (e) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", esc);
    return () => { html.style.overflow = prev; window.removeEventListener("keydown", esc); };
  }, [onClose]);
  return (
    <div className="fixed inset-0 z-[60] flex flex-col justify-end" data-testid={`${testid}-overlay`}>
      <button type="button" aria-label="Close" onClick={onClose} className="absolute inset-0 w-full bg-[#0f1a14]/30 ya-fade-in" data-testid={`${testid}-backdrop`} />
      <div role="dialog" aria-modal="true" aria-label={title} className="relative mx-auto w-full max-w-[560px] max-h-[88dvh] flex flex-col bg-white rounded-t-[24px] shadow-[0_-10px_30px_rgba(15,26,20,0.14)] ya-sheet-up" data-testid={testid}>
        <div className="shrink-0 flex items-start justify-between gap-3 px-5 pt-5 pb-3 border-b border-[#eceee8]">
          <div className="min-w-0">
            <h2 className="text-[26px] leading-[1.15] font-bold text-[#18261e] break-words" data-testid={`${testid}-title`}>{title}</h2>
            {sub && <p className="mt-0.5 text-[14px] text-[#56625a]" data-testid={`${testid}-sub`}>{sub}</p>}
          </div>
          <button type="button" onClick={onClose} aria-label="Close" className="h-11 w-11 shrink-0 rounded-[12px] bg-[#eef1ea] flex items-center justify-center active:scale-95 transition-transform" data-testid={`${testid}-close`}><X className="h-5 w-5 text-[#18261e]" /></button>
        </div>
        <div className="flex-1 min-h-0 overflow-y-auto overscroll-contain px-5 pt-3 pb-[max(env(safe-area-inset-bottom),20px)]">{children}</div>
      </div>
    </div>
  );
}

const Panel = ({ label, value, testid }) => (
  <div className="flex-1 min-w-0 rounded-[10px] bg-[#f4f5f0] px-3 py-2" data-testid={testid}>
    <small className="block text-[11.5px] text-[#6b746d]">{label}</small>
    <b className="block text-[14.5px] font-bold text-[#18261e] break-words leading-[1.25]">{value || "—"}</b>
  </div>
);
const Head = ({ children }) => <p className="mt-4 mb-1 text-[14px] font-bold text-[#1f3a2e]">{children}</p>;
// a labelled line in a sheet; long text (notes, results) sits under its label; nothing is shown when there is no value
const Field = ({ label, children, stack, testid }) => (children == null || children === "" ? null
  : stack ? <div className="py-2.5 border-b border-[#f1f2ee]" data-testid={testid}>
    <small className="block text-[13px] text-[#6b746d]">{label}</small>
    <p className="mt-0.5 text-[14.5px] leading-[1.4] text-[#18261e] break-words whitespace-pre-line">{children}</p>
  </div>
  : <div className="flex items-baseline justify-between gap-4 py-2.5 border-b border-[#f1f2ee]" data-testid={testid}>
    <small className="shrink-0 text-[13px] text-[#6b746d]">{label}</small>
    <span className="min-w-0 text-right text-[14.5px] text-[#18261e] break-words">{children}</span>
  </div>);
const Review = ({ text, testid }) => (text ? <p className="mt-3 text-[13px] font-semibold text-[#B42318]" data-testid={testid}>{text}</p> : null);
const charge = (amount, rule) => (amount != null ? e2(amount) : <span className={AMBER}><b className="block font-semibold">Price to be set</b>{rule === "rule_to_agree" && <small className="block text-[12.5px]">Charging rule to be agreed</small>}</span>);

// ---- Racing / Transport ----
const tripKind = (t) => (t.kind === "custom" ? "Custom Trip" : "Racing");
const tripDist = (t) => (t.driver_km ? { v: t.driver_km.value, s: "Driver-reported total" } : t.kind !== "custom" && t.km_set ? { v: t.km_return, s: "There & back (standard)" } : null);

export function TripRow({ t, i, nth, onOpen }) {
  const d = tripDist(t), n = t.horses.length;
  const sub = [tripKind(t), `${n} horse${n === 1 ? "" : "s"}`, t.journey > 1 && `Lorry ${t.journey}`, nth && !(t.journey > 1) && nth].filter(Boolean).join(" · ");
  return <Row title={t.racecourse} sub={sub} onOpen={onOpen} testid={`acct-trip-${i}`} flag={t.review ? "Check before charging" : null}
    warn={t.horses.some((h) => h.owner_status?.warning) ? "Owner to check" : null}
    right={d ? <b className="text-[15.5px] font-bold tnum text-[#18261e]" data-testid={`acct-trip-miles-${i}`}>{d.v} km</b> : <small className={`text-[12.5px] font-semibold ${AMBER}`} data-testid={`acct-trip-miles-${i}`}>Distance not set</small>}
    below={<PriceTag amount={t.amount} testid={`acct-trip-price-${i}`} />} />;
}

export function TripSheet({ t, i, nth, onClose }) {
  const d = tripDist(t);
  return (
    <AcctSheet title={t.racecourse} sub={`${tripKind(t)}${t.kind === "custom" ? " · Non-racing" : ""}${t.journey > 1 ? ` · Lorry ${t.journey}` : nth ? ` · ${nth}` : ""}`} onClose={onClose} testid="acct-trip-sheet">
      <div className="flex items-center justify-between gap-3 rounded-[12px] bg-[#f4f5f0] px-3.5 py-3" data-testid={`acct-trip-sheet-km-${i}`}>
        <small className="text-[13px] text-[#56625a]">{d ? d.s : "Distance"}</small>
        {d ? <b className="text-[20px] font-extrabold tnum text-[#18261e]">{d.v} km</b> : <b className={`text-[13.5px] font-semibold text-right ${AMBER}`}>Not set — add under Racecourse distances</b>}
      </div>
      <Head>Horses travelled · {t.horses.length}</Head>
      {t.horses.map((h, k) => (
        <div key={h.id || k} className="flex items-start gap-3 py-2.5 border-b border-[#eef0ea] last:border-b-0" data-testid={`acct-trip-horse-${i}-${k}`}>
          <div className="flex-1 min-w-0"><b className="block text-[15.5px] font-bold text-[#18261e] break-words">{h.name}</b>
            <Owner o={h} testid={`acct-trip-owner-${i}-${k}`} /><HriResult r={h.hri} testid={`acct-hri-${i}-${k}`} /></div>
          <span className="shrink-0 text-[14px] tnum text-[#56625a]">{h.weight_kg ? `${h.weight_kg} kg` : "—"}</span>
        </div>
      ))}
      <div className="flex gap-2 mt-3"><Panel label="Driver" value={t.driver} testid={`acct-trip-driver-${i}`} /><Panel label="Staff" value={t.staff.join(", ")} testid={`acct-trip-staff-${i}`} /></div>
      {t.notes?.length > 0 && <Field label="Notes" stack testid={`acct-trip-notes-${i}`}>{t.notes.join("\n")}</Field>}
      <Review text={t.review} testid={`acct-trip-review-${i}`} />
    </AcctSheet>
  );
}

// ---- Veterinary, Clipping, Chiropractor, Physio ----
const jobHorses = (j) => (j.horse_ids?.length ? j.horse_ids : j.horses.map((_, x) => x)).map((h, x) => ({ name: j.horses[x], owners: j.owners?.[h], hri_owner: j.hri_owners?.[h], owner_status: j.owner_status?.[h] }));
const names = (ns) => (ns.length > 2 ? `${ns.slice(0, 2).join(", ")} +${ns.length - 2}` : ns.join(", "));

export function JobRow({ j, k, i, onOpen }) {
  const hs = jobHorses(j);
  return <Row title={names(j.horses.filter(Boolean)) || "Horse not named"} sub={j.title} onOpen={onOpen} testid={`acct-${k}-${i}`}
    flag={j.review ? "Check before charging" : null} warn={hs.some((h) => h.owner_status?.warning) ? "Owner to check" : null}
    right={<PriceTag amount={j.amount} testid={`acct-price-${k}-${i}`} />} />;
}

export function JobSheet({ j, k, i, label, date, onClose }) {
  const hs = jobHorses(j), one = hs.length === 1;
  const via = j.source?.via === "chats" ? "Reported done in Chats" : `Ticked done on the ${label} portal`;
  return (
    <AcctSheet title={one ? hs[0].name : names(j.horses)} sub={`${label} · ${j.title}`} onClose={onClose} testid="acct-job-sheet">
      {one && <div className="pb-2"><Owner o={hs[0]} testid={`acct-owner-${k}-${i}-0`} /></div>}
      <Field label="Completed" testid={`acct-job-what-${k}-${i}`}>{j.title}</Field>
      <Field label="Date">{dlong(date)}{j.at ? ` · ${fmtTime(j.at)}` : ""}</Field>
      <Field label="Done by">{j.by}</Field>
      <Field label="Result" stack testid={`acct-job-result-${k}-${i}`}>{j.result}</Field>
      <Field label="Notes" stack testid={`acct-job-notes-${k}-${i}`}>{j.notes}</Field>
      <Field label="Record">{via}</Field>
      <Field label="Charge" testid={`acct-job-charge-${k}-${i}`}>{charge(j.amount, j.chargeability)}</Field>
      {!one && <><Head>Horses · {hs.length}</Head>{hs.map((h, x) => (
        <div key={x} className="py-2.5 border-b border-[#eef0ea] last:border-b-0"><b className="block text-[15.5px] font-bold text-[#18261e]">{h.name}</b><Owner o={h} testid={`acct-owner-${k}-${i}-${x}`} /></div>))}</>}
      <Review text={j.review} testid={`acct-review-${k}-${i}`} />
    </AcctSheet>
  );
}

// ---- Treatments & Medication: one row per confirmed administration ----
export function MedRow({ h, it, x, y, onOpen }) {
  return <Row title={h.horse.name} sub={`${it.label}${it.qty ? ` · ${tubes(it.qty)}` : ""}`} onOpen={onOpen} testid={`acct-med-${x}-${y}`}
    warn={it.note || (h.owner_status?.warning ? "Owner to check" : null)} right={<PriceTag amount={it.amount} testid={`acct-med-price-${x}-${y}`} />} />;
}

export function MedSheet({ h, it, date, onClose }) {
  return (
    <AcctSheet title={h.horse.name} sub={`Treatments & Medication · ${it.label}`} onClose={onClose} testid="acct-med-sheet">
      <div className="pb-2"><Owner o={h} testid={`acct-owner-${h.horse.id}`} /></div>
      <Field label="Medication">{it.label}</Field>
      <Field label="Quantity">{it.qty ? `${tubes(it.qty)}${it.unit_price != null ? ` × ${e2(it.unit_price)}` : ""}` : null}</Field>
      <Field label="Date">{dlong(date)}{it.at ? ` · ${fmtTime(it.at)}` : ""}</Field>
      <Field label="Confirmed by">{it.by}</Field>
      <Field label="Record">Confirmed dose</Field>
      <Field label="Charge" testid="acct-med-charge">{charge(it.amount, it.chargeability)}</Field>
      {it.note && <p className={`mt-3 text-[13px] font-semibold ${AMBER}`} data-testid="acct-med-note">{it.note}</p>}
    </AcctSheet>
  );
}
