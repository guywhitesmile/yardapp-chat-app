import { AlertTriangle } from "lucide-react";
import { fmtTime } from "@/lib/api";
import { HriResult } from "@/pages/Portal";

export const e2 = (v) => `€${Number(v || 0).toFixed(2)}`;
const AMBER = "text-[#B45309]";
const dmy = (d) => new Date(`${d}T12:00:00`).toLocaleDateString("en-IE", { day: "numeric", month: "short" });

// the registered owner under each horse; an amber line only when the owner is unknown, ambiguous or uncertain for that date
export function Owner({ o, testid }) {
  const shares = o?.owners || [];
  const hri = o?.hri_owner;
  const warn = o?.owner_status?.warning;
  const name = shares.length ? shares.map((s) => `${s.name || "Owner"}${s.share != null && Number(s.share) < 1 ? ` ${Math.round(Number(s.share) * 100)}%` : ""}`).join(", ") : hri?.name;
  return (
    <span className="block" data-testid={testid}>
      {name && <small className="block text-[13px] text-[#56625a]">Owner: <b className="font-semibold text-[#18261e]">{name}</b>{!shares.length && hri?.basis === "last_observed_before" && <span className="text-[#8a948c]"> · seen in HRI {dmy(hri.observed_on)}</span>}</small>}
      {warn && <small className={`block text-[12.5px] font-semibold ${AMBER}`} data-testid={`${testid}-warning`}>{warn}</small>}
    </span>
  );
}

// one compact amber notice per card, only when the price or charging rule is not set
export function Notice({ amount, rule, testid }) {
  if (amount != null) return null;
  return (
    <div className="mt-3 rounded-[12px] border border-[#f3d2a8] bg-[#fdf3e7] px-3 py-2.5 flex gap-2.5" data-testid={testid}>
      <AlertTriangle className={`h-4 w-4 mt-0.5 shrink-0 ${AMBER}`} />
      <div className="text-[13px] leading-[1.35] text-[#7c4a12]">
        <b className={`block text-[14px] ${AMBER}`}>Price to be set</b><span className="block">{rule === "rule_to_agree" ? "Charging rule to be agreed." : "No agreed price yet."}</span>
      </div>
    </div>
  );
}

const Box = ({ label, value, testid }) => (
  <div className="flex-1 min-w-0 rounded-[10px] bg-[#f4f5f0] px-3 py-2" data-testid={testid}>
    <small className="block text-[11.5px] text-[#6b746d]">{label}</small>
    <b className="block text-[14.5px] font-bold text-[#18261e] break-words leading-[1.25]">{value || "—"}</b>
  </div>
);

export function TripCard({ t, i }) {
  const custom = t.kind === "custom";
  const dist = t.driver_km ? { v: t.driver_km.value, s: "Driver-reported total" } : !custom && t.km_set ? { v: t.km_return, s: "There & back (standard)" } : null;
  return (
    <article className="px-4 py-4 border-t border-[#eef0ea] first:border-t-0" data-testid={`acct-trip-${i}`}>
      <div className="flex items-start gap-3">
        <div className="flex-1 min-w-0">
          <h3 className="text-[24px] leading-[1.1] font-extrabold text-[#18261e] break-words" data-testid={`acct-trip-dest-${i}`}>{t.racecourse}</h3>
          <small className="block text-[13.5px] text-[#56625a] mt-0.5">{custom ? "Own trip · Non-racing" : "Racing"}{t.journey > 1 ? ` · Lorry ${t.journey}` : ""}</small>
        </div>
        <div className="shrink-0 rounded-[10px] bg-[#f4f5f0] px-3 py-1.5 text-right" data-testid={`acct-trip-miles-${i}`}>
          {dist ? <><b className="block text-[17px] font-extrabold tnum text-[#18261e]">{dist.v} km</b><small className="block text-[11.5px] text-[#6b746d]">{dist.s}</small></>
            : <><b className={`block text-[14px] font-bold ${AMBER}`}>Distance not set</b><small className="block text-[11.5px] text-[#6b746d]">Set below</small></>}
        </div>
      </div>
      {t.amount != null && <p className="mt-2 text-[16px] font-extrabold tnum" data-testid={`acct-trip-amount-${i}`}>{e2(t.amount)}</p>}
      <Notice amount={t.amount} rule={t.chargeability} testid={`acct-trip-notice-${i}`} />
      <p className="mt-3 text-[14px] font-bold text-[#18261e]">Horses travelled · {t.horses.length}</p>
      {t.horses.map((h, k) => (
        <div key={k} className="flex items-start gap-3 py-2.5 border-b border-[#f1f2ee] last:border-b-0" data-testid={`acct-trip-horse-${i}-${k}`}>
          <div className="flex-1 min-w-0"><b className="block text-[15.5px] font-bold text-[#18261e] break-words">{h.name}</b>
            <Owner o={h} testid={`acct-trip-owner-${i}-${k}`} /><HriResult r={h.hri} testid={`acct-hri-${i}-${k}`} /></div>
          <span className="shrink-0 text-[14px] tnum text-[#56625a]">{h.weight_kg ? `${h.weight_kg} kg` : "—"}</span>
        </div>
      ))}
      <div className="flex gap-2 mt-3"><Box label="Driver" value={t.driver} testid={`acct-trip-driver-${i}`} /><Box label="Staff" value={t.staff.join(", ")} testid={`acct-trip-staff-${i}`} /></div>
      {t.review && <b className="block mt-2 text-[13px] text-[#B42318] font-semibold" data-testid={`acct-trip-review-${i}`}>{t.review}</b>}
    </article>
  );
}

export function JobCard({ j, k, i }) {
  const ids = j.horse_ids?.length ? j.horse_ids : j.horses.map((_, x) => x);
  const per = ids.map((h) => ({ owners: j.owners?.[h], hri_owner: j.hri_owners?.[h], owner_status: j.owner_status?.[h] }));
  return (
    <article className="px-4 py-3.5 border-t border-[#eef0ea] first:border-t-0" data-testid={`acct-${k}-${i}`}>
      <div className="flex items-start gap-3">
        <div className="flex-1 min-w-0"><h3 className="text-[16.5px] font-bold text-[#18261e] break-words">{j.title}</h3>
          <small className="block text-[12.5px] text-[#6b746d]">Done by {j.by || "—"} {fmtTime(j.at)}</small></div>
        {j.amount != null && <b className="shrink-0 text-[15px] font-bold tnum">{e2(j.amount)}</b>}
      </div>
      {j.result && <p className="mt-1.5 text-[13.5px] text-[#374151]"><b>Result:</b> {j.result}</p>}
      <Notice amount={j.amount} rule={j.chargeability} testid={`acct-notice-${k}-${i}`} />
      {j.horses.map((n, x) => (
        <div key={x} className="py-2 border-b border-[#f1f2ee] last:border-b-0"><b className="block text-[15px] font-bold text-[#18261e]">{n}</b><Owner o={per[x]} testid={`acct-owner-${k}-${i}-${x}`} /></div>
      ))}
      {j.review && <b className="block mt-1.5 text-[13px] text-[#B42318] font-semibold" data-testid={`acct-review-${k}-${i}`}>{j.review}</b>}
    </article>
  );
}
