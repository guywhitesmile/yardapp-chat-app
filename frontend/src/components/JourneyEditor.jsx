import { useEffect, useState } from "react";
import { Truck, Users, X, Pencil, History, ChevronDown } from "lucide-react";
import { toast } from "sonner";
import { api, useFetch, errMsg, fmtTime, outbox, retryable, newId } from "@/lib/api";
import { Tick, Weight, HriResult, PickSearch } from "@/pages/Portal";
import { PersonPick } from "@/components/StructuredInput";

const head = "flex items-center gap-1.5 px-4 pt-3 pb-1 text-[12px] font-bold uppercase tracking-[0.05em] text-[#6b746d]";
const small = "h-9 px-3 rounded-full border border-dashed border-[#9fb3a3] text-[13.5px] font-semibold text-[#1f3a2e] hover:bg-[#eef3ec] transition-colors";
const field = "h-10 rounded-[10px] border border-[#cfd8cc] px-2 text-[15px]";
const chip = () => "h-9 px-3 rounded-full border border-[#cfd8cc] bg-white text-[14px] font-semibold text-[#18261e] hover:bg-[#eef3ec] transition-colors";
const RemoveX = ({ onClick, label, testid }) => (
  <button type="button" onClick={onClick} aria-label={label} className="h-9 w-9 grid place-items-center rounded-full text-[#8a948c] hover:bg-[#f3f4ef] hover:text-[#B42318] transition-colors" data-testid={testid}><X className="h-4 w-4" /></button>
);

// "+ Add" with a type-to-search picker; people or horses already on the journey are not offered again
function AddPick({ url, on, label, tid, add, map }) {
  const [open, setOpen] = useState(false);
  const list = useFetch(open ? url : null, [open]);
  const items = (list.data || []).map(map).filter((x) => !on.has(x.id));
  if (!open) return <button type="button" onClick={() => setOpen(true)} className={`mx-4 mb-2.5 mt-1 ${small}`} data-testid={`${tid}`}>+ {label}</button>;
  return (
    <div className="px-4 pb-3 pt-1">
      <PickSearch items={items} picked={[]} onToggle={(id) => { add(id); setOpen(false); }} placeholder="Type a name" tid={tid.replace("-add-", "-pick-")} chip={chip} />
      <button type="button" onClick={() => setOpen(false)} className="mt-1.5 text-[13px] font-semibold text-[#6b746d]" data-testid={tid.replace("-add-", "-add-cancel-")}>Cancel</button>
    </div>
  );
}

function Reason({ h, ed, save }) {
  const [v, setV] = useState(h.reason || "");
  if (!ed) return h.reason ? <p className="px-4 pb-2 -mt-1 pl-[60px] text-[13px] text-[#B42318]" data-testid={`trip-reason-${h.id}`}>Didn't travel: {h.reason}</p> : null;
  return <input value={v} onChange={(e) => setV(e.target.value)} onBlur={() => v.trim() !== (h.reason || "") && save(v.trim())} onKeyDown={(e) => e.key === "Enter" && e.currentTarget.blur()}
    placeholder="Why didn't it travel? (optional)" className={`mx-4 mb-2 ml-[60px] w-[calc(100%-76px)] ${field} text-[14px]`} data-testid={`trip-reason-input-${h.id}`} />;
}

function Status({ t }) {
  if (t.cancelled) return <p className="px-4 py-2 bg-[#FEE4E2] text-[13.5px] font-semibold text-[#B42318]" data-testid={`trip-cancelled-${t.id}`}>Cancelled · {t.cancelled.reason} · {t.cancelled.by}</p>;
  if (t.completed && t.office) return <p className="px-4 py-2 bg-[#FEF3C7] text-[13px] text-[#92400E]" data-testid={`trip-correcting-${t.id}`}>Completed by {t.completed.by} · you can correct it — every change is logged</p>;
  return null;
}

export function Changes({ t, tid = "trip-history" }) {
  if (!t.history?.length) return null;
  return (
    <details className="px-4 py-2 border-t border-[#e7e8e1] text-[12.5px] text-[#6b746d]" data-testid={`${tid}-${t.id}`}>
      <summary className="cursor-pointer font-semibold flex items-center gap-1.5"><History className="h-3.5 w-3.5" />Changes · {t.history.length}</summary>
      <ul className="mt-1.5 space-y-1">{t.history.map((h, i) => (
        <li key={i} data-testid={`${tid}-${t.id}-${i}`}>{h.correction && <b className="text-[#92400E]">Correction · </b>}{h.detail} <span className="text-[#8a948c]">— {h.by}, {fmtTime(h.at)}</span></li>))}</ul>
    </details>
  );
}

function DestEdit({ t, post }) {
  const [v, setV] = useState(null);
  if (v === null) return <button type="button" onClick={() => setV(t.destination)} aria-label="Change destination" className="ml-2 align-middle text-white/70 hover:text-white" data-testid={`trip-dest-edit-${t.id}`}><Pencil className="h-4 w-4 inline" /></button>;
  return (
    <span className="flex gap-2 mt-1.5">
      <input value={v} onChange={(e) => setV(e.target.value)} className={`flex-1 ${field} text-[#18261e]`} data-testid={`trip-dest-input-${t.id}`} />
      <button type="button" onClick={() => { post("/portal/transport/destination", { text: v }); setV(null); }} className="h-10 px-3 rounded-[10px] bg-white text-[#1f3a2e] text-[13.5px] font-semibold" data-testid={`trip-dest-save-${t.id}`}>Save</button>
    </span>
  );
}

// changes made without signal wait on the phone and go when it returns; a refused one stays visible until dismissed
function Waiting({ t, refresh }) {
  const [items, setItems] = useState(() => outbox.all().filter((i) => i.channel_id === `transport:${t.id}`));
  useEffect(() => {
    const on = () => setItems(outbox.all().filter((i) => i.channel_id === `transport:${t.id}`));
    const sent = (e) => { if (e.detail?.item?.channel_id === `transport:${t.id}`) refresh(); };
    window.addEventListener("ya:outbox", on); window.addEventListener("ya:transport", sent);
    return () => { window.removeEventListener("ya:outbox", on); window.removeEventListener("ya:transport", sent); };
  }, [t.id]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!items.length) return null;
  const failed = items.filter((i) => i.failed);
  return (
    <div className="px-4 py-2 bg-[#FEF3C7] text-[13px] text-[#92400E]" data-testid={`trip-waiting-${t.id}`}>
      {items.length - failed.length > 0 && <p>{items.length - failed.length} change{items.length - failed.length > 1 ? "s" : ""} saved on this phone — sending when signal returns</p>}
      {failed.map((i) => <p key={i.client_id} className="flex items-center gap-2">Not saved: {i.failed}<button type="button" onClick={() => outbox.remove(i.client_id)} className="font-semibold underline" data-testid={`trip-waiting-dismiss-${i.client_id}`}>Dismiss</button></p>)}
    </div>
  );
}

const statusOf = (t) => (t.cancelled ? "Cancelled" : t.completed ? "Completed" : [...t.horses, ...t.staff].some((x) => x.went != null) ? "In progress" : "Not started");
const plural = (n, w) => `${n} ${w}${n === 1 ? "" : "s"}`;

// a journey: what the office planned, what the driver records; the same record from planning to Accounts
// fold: the Driver Portal shows it as a card that opens and closes (its open state survives every save and refresh)
export function Journey({ t, date, setTrip, setDay, future, same, fold, me }) {
  const [open, setOpen] = useState(fold === undefined || fold === "open");
  const ed = t.can_edit;
  const refresh = async () => setDay((await api.get(`/portal/transport?date=${date}`)).data);
  const post = async (url, body) => {
    const item = { type: "transport", client_id: newId(), channel_id: `transport:${t.id}`, url, payload: { date, trip_id: t.id, ...body }, created_at: new Date().toISOString() };
    try {
      const r = (await api.post(url, { ...item.payload, client_id: item.client_id })).data;
      if (r.trips) setDay(r); else if (r.id === t.id) setTrip(r); else await refresh();  // a horse moved to this driver's own journey
    } catch (e) {
      if (retryable(e)) { outbox.add(item); toast("No signal — saved on this phone, it will send when signal returns"); return; }
      toast.error(errMsg(e));
      if ([403, 404, 409].includes(e?.response?.status)) await refresh();  // someone else changed it: show the current journey
    }
  };
  const tick = (kind, id, body) => post("/portal/transport/tick", { racecourse: t.racecourse, kind, id, ...body });
  const a = t.assigned_driver;
  const toggle = fold ? (e) => { if (!e.target.closest("input, [data-no-fold]")) setOpen((o) => !o); } : undefined;
  return (
    <section className={`rounded-[16px] overflow-hidden bg-white border border-[#e7e8e1] ${t.cancelled ? "opacity-80" : ""}`} data-testid={`trip-${t.racecourse}${t.journey > 1 ? `-${t.journey}` : ""}`} data-trip-id={t.id} data-open={open ? "true" : "false"}>
      <div className={`px-4 py-3 text-white ${fold ? "relative pr-14 cursor-pointer select-none" : ""}`} style={{ background: t.cancelled ? "#6b746d" : t.kind === "custom" ? "#4b5d3a" : "#2b3d57" }} onClick={toggle} data-testid={fold ? `trip-header-${t.id}` : undefined}>
        {fold && me && (a?.id === me || t.driver_id === me) && <span className="inline-flex items-center mb-0.5 h-[18px] px-1.5 rounded-full bg-[#FDE68A] text-[#78350F] text-[10.5px] font-bold leading-none" data-testid={`trip-mine-${t.id}`}>Assigned to you</span>}
        <h2 className={`${fold ? "text-[20px] leading-[1.15]" : "text-[22px]"} font-extrabold tracking-[-0.2px]`} data-testid={`trip-title-${t.id}`}>{t.racecourse}{t.kind === "custom" && !fold && <span className="text-white/70 text-[14px] font-semibold"> · custom trip</span>}
          {t.kind === "custom" && ed && open && <span data-no-fold><DestEdit t={t} post={post} /></span>}</h2>
        {(same || t.driver || a || fold) && <p className="text-[13.5px] font-semibold text-white/90" data-testid={`trip-driver-${t.id}`}>Driver: {t.driver || (a ? `${a.name} (assigned)` : "not started yet")}</p>}
        {fold && <p className="text-[13.5px] text-white/85" data-testid={`trip-summary-${t.id}`}>{t.kind === "custom" ? "Custom trip" : "Racing"} · {plural(t.horses.length, "horse")} · {t.staff.length} staff · <b className="whitespace-nowrap" data-testid={`trip-status-${t.id}`}>{statusOf(t)}</b></p>}
        {fold && !open && same && t.horses.length > 0 && <p className="text-[12.5px] text-white/70 break-words" data-testid={`trip-horse-names-${t.id}`}>{t.horses.slice(0, 3).map((h) => h.name).join(", ")}{t.horses.length > 3 ? ` +${t.horses.length - 3}` : ""}</p>}
        {open && <p className="text-[13.5px] text-white/80" data-testid={`trip-miles-${t.racecourse}`}>{t.kind === "custom" ? "Non-racing journey" : t.km_return != null ? `${t.km_return} km there & back (standard)` : "Distance not set yet"}
          {t.driver_km && <span data-testid={`trip-driver-miles-${t.id}`}> · driver: {t.driver_km.value} km total</span>}</p>}
        {fold && <button type="button" aria-expanded={open} aria-label={open ? "Close journey" : "Open journey"} className="absolute right-3 top-3 h-10 w-10 grid place-items-center rounded-full bg-white/10 hover:bg-white/20 transition-colors" data-testid={`trip-toggle-${t.id}`}>
          <ChevronDown className={`h-5 w-5 transition-transform duration-200 ${open ? "rotate-180" : ""}`} /></button>}
      </div>
      {open && <JourneyBody t={t} ed={ed} future={future} post={post} tick={tick} refresh={refresh} />}
    </section>
  );
}

function JourneyBody({ t, ed, future, post, tick, refresh }) {
  return (
    <div data-testid={`trip-body-${t.id}`}>
      <Status t={t} />
      <Waiting t={t} refresh={refresh} />
      <p className={head}><Truck className="h-3.5 w-3.5" />Horses travelled · {t.horses.filter((h) => h.went).length}/{t.horses.length}</p>
      {t.horses.map((h) => (
        <div key={h.id} className="border-t border-[#eef0ea]" data-testid={`trip-horse-${h.id}`}>
          <div className="flex items-center gap-3 px-4 py-2">
            <Tick on={!!h.went} onClick={() => tick("horse", h.id, { went: !h.went })} disabled={future || !ed} testid={`trip-horse-tick-${h.id}`} />
            <b className="flex-1 min-w-0 text-[16px] font-bold text-[#18261e] break-words leading-[1.2]">{h.name} <HriResult r={h.hri} testid={`trip-hri-${h.id}`} />
              {h.went === false && <span className="ml-1 text-[12px] font-bold text-[#B42318]" data-testid={`trip-didnt-go-${h.id}`}>Didn't go</span>}</b>
            {!future && (ed ? <Weight h={h} save={(b) => tick("horse", h.id, b)} /> : h.weight_kg != null && <span className="text-[14px] font-semibold tnum" data-testid={`trip-weight-text-${h.id}`}>{h.weight_kg} kg</span>)}
            {t.kind === "custom" && ed && t.horses.length > 1 && <RemoveX onClick={() => post("/portal/transport/horse", { action: "remove", horse_id: h.id })} label={`Remove ${h.name}`} testid={`trip-horse-remove-${h.id}`} />}
          </div>
          {h.went === false && <Reason h={h} ed={ed && !future} save={(reason) => tick("horse", h.id, { went: false, reason })} />}
        </div>
      ))}
      {t.kind === "custom" && ed && <AddPick url="/portal/horses" on={new Set(t.horses.map((h) => h.id))} label="Add horse" tid={`trip-horse-add-${t.id}`} map={(h) => ({ id: h.id, name: h.name })} add={(id) => post("/portal/transport/horse", { action: "add", horse_id: id })} />}
      <p className={`${head} border-t border-[#e7e8e1]`}><Users className="h-3.5 w-3.5" />Staff going · {t.staff.filter((s) => s.went).length}/{t.staff.length}</p>
      {!t.staff.length && <p className="px-4 pb-3 text-[14px] text-[#8a948c]">No staff named yet</p>}
      {t.staff.map((s) => (
        <div key={s.id} className="flex items-center gap-3 px-4 py-2 border-t border-[#eef0ea]" data-testid={`trip-staff-${s.id}`}>
          <Tick on={!!s.went} onClick={() => tick("staff", s.id, { went: !s.went })} disabled={future || !ed} testid={`trip-staff-tick-${s.id}`} />
          <span className="flex-1 text-[16px] font-semibold text-[#18261e]">{s.name}</span>
          {ed && <RemoveX onClick={() => post("/portal/transport/staff", { action: "remove", staff_id: s.id })} label={`Remove ${s.name}`} testid={`trip-staff-remove-${s.id}`} />}
        </div>
      ))}
      {ed && <AddPick url="/portal/staff" on={new Set(t.staff.map((s) => s.id))} label="Add staff" tid={`trip-staff-add-${t.id}`} map={(s) => ({ id: s.user_id, name: s.name })} add={(id) => post("/portal/transport/staff", { action: "add", staff_id: id })} />}
      {t.notes.length > 0 && <p data-testid={`trip-notes-${t.id}`} className="px-4 py-2.5 border-t border-[#e7e8e1] text-[13.5px] text-[#56625a]">{t.notes.join(" · ")}</p>}
      {!future && ed && <TripFoot t={t} post={post} tick={tick} />}
      {t.completed && !t.office && <p className="px-4 py-2.5 border-t border-[#e7e8e1] text-[13px] font-semibold text-[#15803D]" data-testid={`trip-completed-${t.id}`}>Completed · {t.completed.by}</p>}
      {t.office && <OfficeBar t={t} post={post} />}
      <Changes t={t} />
    </div>
  );
}

// actual km, the driver's note, and confirming the journey
function TripFoot({ t, post, tick }) {
  const [km, setKm] = useState("");
  const [note, setNote] = useState(null);
  const [ask, setAsk] = useState(false);
  const left = [...t.horses.filter((h) => h.went == null).map((h) => ({ kind: "horse", ...h })), ...t.staff.filter((s) => s.went == null).map((s) => ({ kind: "staff", ...s }))];
  const finish = async () => {
    for (const x of left) await tick(x.kind, x.id, { went: false });  // the driver said so: these stayed home
    await post("/portal/transport/action", { action: "complete" });
    setAsk(false);
  };
  return (
    <div className="px-4 py-2.5 border-t border-[#e7e8e1] space-y-2">
      <div className="flex flex-wrap items-center gap-2">
        <input value={km} onChange={(e) => setKm(e.target.value)} inputMode="decimal" placeholder="Total trip km" className={`w-[130px] ${field}`} data-testid={`trip-miles-input-${t.id}`} />
        <button type="button" onClick={() => { const n = parseFloat(km); if (n >= 0) { post("/portal/transport/miles", { km: n }); setKm(""); } }} className="h-10 px-3 rounded-[10px] border border-[#cfd8cc] text-[13.5px] font-semibold" data-testid={`trip-miles-save-${t.id}`}>Save km</button>
        {t.driver_km && <button type="button" onClick={() => post("/portal/transport/miles", { clear: true })} className="h-10 px-2 text-[13px] font-semibold text-[#6b746d]" data-testid={`trip-miles-clear-${t.id}`}>Clear km</button>}
        {note === null && <button type="button" onClick={() => setNote(t.driver_note || "")} className="h-10 px-2 text-[13.5px] font-semibold text-[#1f3a2e]" data-testid={`trip-note-edit-${t.id}`}>{t.driver_note ? "Edit note" : "+ Add note"}</button>}
      </div>
      {note !== null && <div className="flex gap-2">
        <input value={note} onChange={(e) => setNote(e.target.value)} placeholder="Note about this journey" className={`flex-1 ${field}`} data-testid={`trip-note-input-${t.id}`} />
        <button type="button" onClick={() => { post("/portal/transport/note", { text: note }); setNote(null); }} className="h-10 px-3 rounded-[10px] border border-[#cfd8cc] text-[13.5px] font-semibold" data-testid={`trip-note-save-${t.id}`}>Save</button></div>}
      {t.completed ? null : ask ? <div className="rounded-[12px] bg-[#FEF3C7] p-3 text-[13.5px] text-[#92400E] space-y-2" data-testid={`trip-complete-check-${t.id}`}>
        <p>Not marked yet: <b>{left.map((x) => x.name).join(", ")}</b>. Did they stay home?</p>
        <div className="flex flex-wrap gap-2">
          <button type="button" onClick={finish} className="h-10 px-3 rounded-[10px] bg-[#15803D] text-white text-[13.5px] font-semibold" data-testid={`trip-complete-rest-didnt-go-${t.id}`}>Yes, didn't go — complete trip</button>
          <button type="button" onClick={() => setAsk(false)} className="h-10 px-3 text-[13.5px] font-semibold text-[#1f3a2e]" data-testid={`trip-complete-back-${t.id}`}>Back</button>
        </div></div> : <div className="flex flex-wrap gap-2">
        <button type="button" onClick={() => (left.length ? setAsk(true) : post("/portal/transport/action", { action: "complete" }))} className="h-10 px-3 rounded-[10px] bg-[#15803D] text-white text-[13.5px] font-semibold" data-testid={`trip-complete-${t.id}`}>Trip completed</button>
        {t.kind === "custom" && !t.office && <button type="button" onClick={() => post("/portal/transport/custom/action", { action: "cancel" })} className="h-10 px-3 text-[13.5px] font-semibold text-[#B42318]" data-testid={`trip-cancel-${t.id}`}>Cancel trip</button>}
      </div>}
    </div>
  );
}

// Henry / racing office: reassign, cancel or reinstate, move a custom trip
function OfficeBar({ t, post }) {
  const [mode, setMode] = useState(null);
  const [v, setV] = useState({ reason: "", driver_id: "", driver_name: "", new_date: "" });
  const staff = useFetch(mode === "reassign" ? "/portal/staff" : null, [mode]);
  const go = (action) => { const { driver_name, ...body } = v; post("/portal/transport/action", { action, ...body }); setMode(null); setV({ reason: "", driver_id: "", driver_name: "", new_date: "" }); };
  const btn = "h-9 px-3 rounded-full border border-[#cfd8cc] text-[13px] font-semibold text-[#1f3a2e] hover:bg-[#eef3ec] transition-colors";
  if (t.cancelled) return <div className="px-4 py-2.5 border-t border-[#e7e8e1]"><button type="button" onClick={() => go("reinstate")} className={btn} data-testid={`trip-reinstate-${t.id}`}>Reinstate journey</button></div>;
  return (
    <div className="px-4 py-2.5 border-t border-[#e7e8e1] bg-[#f8f7f2] space-y-2" data-testid={`trip-office-${t.id}`}>
      <div className="flex flex-wrap gap-2">
        <button type="button" onClick={() => setMode(mode === "reassign" ? null : "reassign")} className={btn} data-testid={`trip-reassign-${t.id}`}>{t.completed ? "Correct driver" : "Reassign driver"}</button>
        {!t.completed && <button type="button" onClick={() => setMode(mode === "cancel" ? null : "cancel")} className={btn} data-testid={`trip-office-cancel-${t.id}`}>Cancel journey</button>}
        {!t.completed && t.kind === "custom" && <button type="button" onClick={() => setMode(mode === "move" ? null : "move")} className={btn} data-testid={`trip-move-${t.id}`}>Move date</button>}
      </div>
      {mode === "reassign" && <div className="flex gap-2 items-start">
        <div className="flex-1 min-w-0"><PersonPick staff={staff.data} label={null} tid={`trip-reassign-pick-${t.id}`} exclude={t.assigned_driver?.id}
          picked={v.driver_id ? { id: v.driver_id, name: v.driver_name } : null} onPick={(u) => setV({ ...v, driver_id: u?.user_id || "", driver_name: u?.name || "" })} /></div>
        <button type="button" disabled={!v.driver_id} onClick={() => go("reassign")} className="h-10 px-3 rounded-[10px] bg-[#1f3a2e] text-white text-[13.5px] font-semibold disabled:opacity-50" data-testid={`trip-reassign-save-${t.id}`}>Save</button></div>}
      {(mode === "cancel" || mode === "move") && <div className="flex flex-wrap gap-2">
        {mode === "move" && <input type="date" value={v.new_date} onChange={(e) => setV({ ...v, new_date: e.target.value })} className={field} data-testid={`trip-move-date-${t.id}`} />}
        <input value={v.reason} onChange={(e) => setV({ ...v, reason: e.target.value })} placeholder="Reason" className={`flex-1 min-w-[140px] ${field}`} data-testid={`trip-office-reason-${t.id}`} />
        <button type="button" disabled={!v.reason.trim() || (mode === "move" && !v.new_date)} onClick={() => go(mode === "move" ? "reschedule" : "cancel")} className="h-10 px-3 rounded-[10px] bg-[#B42318] text-white text-[13.5px] font-semibold disabled:opacity-50" data-testid={`trip-office-confirm-${t.id}`}>{mode === "move" ? "Move" : "Cancel journey"}</button></div>}
    </div>
  );
}
