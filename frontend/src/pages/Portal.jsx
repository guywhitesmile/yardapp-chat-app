import { useState } from "react";
import { useClerk } from "@clerk/react";
import { Check, LogOut, Truck, Stethoscope, Users, Hammer, Scissors } from "lucide-react";
import { toast } from "sonner";
import { api, useFetch, errMsg, fmtTime } from "@/lib/api";
import { signOutDevice } from "@/lib/reliability";
import { Spinner, ErrorNote } from "@/components/Shell";
import { DailiesHeader, useDay } from "@/pages/Dailies";

const Tick = ({ on, onClick, testid, disabled }) => (
  <button type="button" onClick={onClick} disabled={disabled} aria-pressed={on} data-testid={testid}
    className={`h-11 w-11 shrink-0 grid place-items-center rounded-[12px] border-2 transition-colors active:scale-95 ${on ? "bg-[#15803D] border-[#15803D] text-white" : "bg-white border-[#c9d4c4] text-transparent"} disabled:opacity-50`}>
    <Check className="h-6 w-6" strokeWidth={3} />
  </button>
);

const Empty = ({ children, testid }) => <p className="text-center text-[15px] text-[#8a948c] py-12" data-testid={testid}>{children}</p>;

// shown under the portal for vets and drivers: switch role (preview only) and sign out
function PortalFoot({ me }) {
  const { signOut } = useClerk();
  return (
    <div className="px-4 py-8 space-y-3 text-center">
      {me?.view_as_roles?.length > 0 && <select defaultValue={me.role} className="h-10 rounded-xl border border-[#cfd8cc] px-3 bg-white text-[14px]" data-testid="portal-view-as"
        onChange={(e) => api.post("/preview-role", { role: e.target.value }).then(() => window.location.reload())}>
        {me.view_as_roles.map((r) => <option key={r.role} value={r.role}>View as: {r.label}</option>)}
      </select>}
      <button onClick={() => signOutDevice(signOut, "Sign out of YardApp on this device?")} className="mx-auto flex items-center gap-2 text-[14px] font-semibold text-[#B42318]" data-testid="portal-signout"><LogOut className="h-4 w-4" />Sign out</button>
    </div>
  );
}

const JOB = { vet: { title: "Vet Dailies", empty: "No veterinary work on this day", Icon: Stethoscope }, farrier: { title: "Farrier Dailies", empty: "No farrier work on this day", Icon: Hammer },
  clipping: { title: "Clipping Dailies", empty: "No clipping on this day", Icon: Scissors } };

function JobsPortal({ kind, me, back }) {
  const [date, setDate] = useDay();
  const { data, error, loading, setData } = useFetch(`/portal/${kind}?date=${date}`, [date]);
  const future = data && date > data.today;
  const tick = async (r) => {
    const done = !r.done;
    setData((d) => ({ ...d, rows: d.rows.map((x) => (x.row_id === r.row_id ? { ...x, done: done ? { done_by_name: me?.name, done_at: new Date().toISOString() } : null } : x)) }));
    try { await api.post(`/portal/${kind}/done`, { date, row_id: r.row_id, done }); } catch (e) {
      toast.error(errMsg(e));
      setData((d) => ({ ...d, rows: d.rows.map((x) => (x.row_id === r.row_id ? r : x)) }));
    }
  };
  const rows = data?.rows || [];
  const J = JOB[kind];
  return (
    <div className="max-w-[560px] mx-auto pb-32 bg-[#f8f7f2] min-h-[calc(100dvh-var(--sat))]" data-testid={`${kind}-portal`}>
      <DailiesHeader title={J.title} date={date} setDate={setDate} back={back} backLabel="You" />
      <div className="px-4 pt-4">
        <ErrorNote error={error} />
        {loading && !data ? <Spinner /> : !rows.length ? <Empty testid={`${kind}-empty`}>{J.empty}</Empty> : <>
          <p className="flex items-center gap-2 text-[14px] font-semibold text-[#56625a] mb-2" data-testid={`${kind}-progress`}><J.Icon className="h-4 w-4" />{rows.filter((r) => r.done).length}/{rows.length} done</p>
          <div className="space-y-2">
            {rows.map((r) => (
              <div key={r.row_id} className="flex items-center gap-3 rounded-[14px] bg-white border border-[#e7e8e1] px-3 py-2.5" data-testid={`${kind}-row-${r.row_id}`}>
                <Tick on={!!r.done} onClick={() => tick(r)} disabled={future} testid={`${kind}-tick-${r.row_id}`} />
                <div className="flex-1 min-w-0 leading-[1.25]">
                  <b className="block text-[16.5px] font-bold text-[#18261e]">{r.horses.filter(Boolean).join(", ") || "—"}</b>
                  <span className="block text-[14px] text-[#374151]">{r.title}</span>
                  {r.done && <span className="block text-[13px] font-semibold text-[#15803D]" data-testid={`${kind}-done-${r.row_id}`}>Done · {r.done.done_by_name} {fmtTime(r.done.done_at)}</span>}
                </div>
              </div>
            ))}
          </div>
          {future && <p className="text-[12.5px] text-[#8a948c] mt-3 text-center">Planned work — tick it off on the day</p>}
        </>}
      </div>
      {!back && <PortalFoot me={me} />}
    </div>
  );
}

export const VetPortal = (p) => <JobsPortal kind="vet" {...p} />;
export const FarrierPortal = (p) => <JobsPortal kind="farrier" {...p} />;
export const ClippingPortal = (p) => <JobsPortal kind="clipping" {...p} />;

// what HRI's results say about a horse that went racing: Ran (with its place) or Did not run
export function HriResult({ r, testid }) {
  if (!r || r.ran == null) return null;
  return <span className={`inline-block text-[11.5px] font-bold px-1.5 py-0.5 rounded-[6px] whitespace-nowrap ${r.ran ? "bg-[#e3f1e6] text-[#15803D]" : "bg-[#FEE4E2] text-[#B42318]"}`} data-testid={testid}>
    {r.ran ? `Ran${r.place ? ` · ${r.place}` : ""}` : "Did not run"}</span>;
}

function Weight({ h, save }) {
  const [v, setV] = useState(h.weight_kg != null ? String(h.weight_kg) : "");
  const commit = () => {
    const n = parseFloat(v.replace(",", "."));
    if (!v.trim() || n === h.weight_kg) return;
    if (!(n >= 250 && n <= 800)) { toast.error("Enter the weight in kg (250–800)"); return; }
    save({ weight_kg: n });
  };
  return (
    <label className="flex items-center gap-1 shrink-0">
      <input value={v} onChange={(e) => setV(e.target.value)} onBlur={commit} onKeyDown={(e) => e.key === "Enter" && e.currentTarget.blur()} inputMode="decimal" placeholder="Weight"
        className="w-[76px] h-10 rounded-[10px] border border-[#cfd8cc] px-2 text-right text-[16px] font-semibold tnum focus:outline-none focus:border-[#1f3a2e]" data-testid={`trip-weight-${h.id}`} />
      <span className="text-[13px] text-[#6b746d]">kg</span>
    </label>
  );
}

function Trip({ t, date, setTrip, setDay, future }) {
  const send = async (kind, id, body) => {
    try { setTrip((await api.post("/portal/transport/tick", { date, racecourse: t.racecourse, trip_id: t.id, kind, id, ...body })).data); } catch (e) { toast.error(errMsg(e)); }
  };
  const lorry = async (id, journey) => {
    try { setDay((await api.post("/portal/transport/journey", { date, racecourse: t.racecourse, horse_id: id, journey })).data); } catch (e) { toast.error(errMsg(e)); }
  };
  return (
    <section className="rounded-[16px] overflow-hidden bg-white border border-[#e7e8e1]" data-testid={`trip-${t.racecourse}${t.journey > 1 ? `-${t.journey}` : ""}`}>
      <div className="bg-[#2b3d57] px-4 py-3 text-white">
        <h2 className="text-[22px] font-extrabold tracking-[-0.2px]">{t.racecourse}{t.journey > 1 && <span className="text-white/70"> · lorry {t.journey}</span>}</h2>
        <p className="text-[13.5px] text-white/80" data-testid={`trip-miles-${t.racecourse}`}>{t.miles_return != null ? `${t.miles_return} miles there & back` : "Distance not set yet"}</p>
      </div>
      <p className="flex items-center gap-1.5 px-4 pt-3 pb-1 text-[12px] font-bold uppercase tracking-[0.05em] text-[#6b746d]"><Truck className="h-3.5 w-3.5" />Horses on the lorry · {t.horses.filter((h) => h.went).length}/{t.horses.length}</p>
      {t.horses.map((h) => (
        <div key={h.id} className="flex items-center gap-3 px-4 py-2 border-t border-[#eef0ea]" data-testid={`trip-horse-${h.id}`}>
          <Tick on={!!h.went} onClick={() => send("horse", h.id, { went: !h.went })} disabled={future} testid={`trip-horse-tick-${h.id}`} />
          <b className="flex-1 min-w-0 text-[16px] font-bold text-[#18261e] truncate">{h.name} <HriResult r={h.hri} testid={`trip-hri-${h.id}`} /></b>
          {!future && <Weight h={h} save={(b) => send("horse", h.id, b)} />}
          {!h.went && h.weight_kg == null && (
            <select value={t.journey} onChange={(e) => lorry(h.id, Number(e.target.value))} aria-label="Lorry" className="h-8 rounded-[8px] border border-[#d9ddd3] bg-white text-[12.5px] text-[#56625a] px-1" data-testid={`trip-lorry-${h.id}`}>
              {[1, 2, 3].map((n) => <option key={n} value={n}>Lorry {n}</option>)}
            </select>)}
        </div>
      ))}
      <p className="flex items-center gap-1.5 px-4 pt-3 pb-1 text-[12px] font-bold uppercase tracking-[0.05em] text-[#6b746d] border-t border-[#e7e8e1]"><Users className="h-3.5 w-3.5" />Staff going · {t.staff.filter((s) => s.went).length}/{t.staff.length}</p>
      {!t.staff.length && <p className="px-4 pb-3 text-[14px] text-[#8a948c]">No staff named in the chat</p>}
      {t.staff.map((s) => (
        <div key={s.id} className="flex items-center gap-3 px-4 py-2 border-t border-[#eef0ea]" data-testid={`trip-staff-${s.id}`}>
          <Tick on={!!s.went} onClick={() => send("staff", s.id, { went: !s.went })} disabled={future} testid={`trip-staff-tick-${s.id}`} />
          <span className="flex-1 text-[16px] font-semibold text-[#18261e]">{s.name}</span>
        </div>
      ))}
      {t.notes.length > 0 && <p className="px-4 py-2.5 border-t border-[#e7e8e1] text-[13.5px] text-[#56625a]">{t.notes.join(" · ")}</p>}
    </section>
  );
}

export function TransportPortal({ me, back }) {
  const [date, setDate] = useDay();
  const { data, error, loading, setData } = useFetch(`/portal/transport?date=${date}`, [date]);
  const setTrip = (t) => setData((d) => ({ ...d, trips: d.trips.map((x) => (x.id === t.id ? t : x)) }));
  const setDay = (d) => setData(d);
  const trips = data?.trips || [];
  return (
    <div className="max-w-[560px] mx-auto pb-32 bg-[#f8f7f2] min-h-[calc(100dvh-var(--sat))]" data-testid="transport-portal">
      <DailiesHeader title="Transport Dailies" date={date} setDate={setDate} back={back} backLabel="You" />
      <div className="px-4 pt-4 space-y-4">
        <ErrorNote error={error} />
        {loading && !data ? <Spinner /> : !trips.length ? <Empty testid="transport-empty">No racing trips on this day</Empty>
          : trips.map((t) => <Trip key={t.id} t={t} date={date} setTrip={setTrip} setDay={setDay} future={date > data.today} />)}
        {data && date > data.today && trips.length > 0 && <p className="text-[12.5px] text-[#8a948c] text-center">Planned — tick horses, weights and staff on the day</p>}
      </div>
      {!back && <PortalFoot me={me} />}
    </div>
  );
}

// the whole app for a visiting vet or a lorry driver: just their own dailies
export default function PortalApp({ me }) {
  const K = { vet: VetPortal, farrier: FarrierPortal, clipping: ClippingPortal }[me.portal] || TransportPortal;
  return <K me={me} />;
}
