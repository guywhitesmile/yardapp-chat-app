import { useState } from "react";
import { useLocation, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { toast } from "sonner";
import { api, errMsg, useFetch, fmtDT } from "@/lib/api";
import { Spinner, ErrorNote, Btn, inputCls } from "@/components/Shell";
import { useMe, can } from "@/App";
import { OpSheet, shortDate } from "@/components/v3";
import { SECTIONS, SECTION, sectionOf, obsSection, medGroups, series } from "@/components/horse/records";
import { VIEWS, GROUPED, SectionCard, OpRow, StructRows, StructRow, HasExtra, structFor } from "@/components/horse/SectionViews";
import { typeDef, formSummary, useStructuredTypes } from "@/components/StructuredInput";

const live = (xs) => (xs || []).filter((x) => !x.withdrawn);
const dm = (d) => (d ? new Date(d.slice(0, 10) + "T12:00:00").toLocaleDateString("en-IE", { day: "numeric", month: "short" }) : "");
const opKey = (o) => o.reported_at || (o.history || []).slice(-1)[0]?.at || o.occurred_at || o.occurred_date || "";

function Summary({ h }) {
  const ms = live(h.measurements), t = series(ms, "temperature").pop(), w = series(ms, "weight").pop();
  const feed = live(h.observations).find((o) => ["oats_left", "leavers"].includes(o.structured_type) || o.category === "feeding");
  const med = medGroups(live(h.treatments)).current;
  const given = (h.administrations || []).filter((a) => a.status === "given").sort((a, b) => (b.administered_on || b.local_date || "").localeCompare(a.administered_on || a.local_date || ""))[0];
  const cards = [
    t && ["temperature", "Temperature", `${t.v.toFixed(1)}°C`, fmtDT(t.at)],
    w && ["weight", "Weight", `${w.v} kg`, fmtDT(w.at)],
    med.length && ["medication", "Medication", med.length === 1 ? med[0].product : `${med.length} running`, med.length === 1 ? (med[0].end_date ? `last day ${dm(med[0].end_date)}` : `from ${dm(med[0].start_date)}`) : med.map((m) => m.product).join(", ")],
    given && ["last-dose", "Last dose given", given.product, `${dm(given.administered_on || given.local_date)} · ${given.confirmed_by_name || ""}`],
    feed && ["feeding", "Feeding", feed.text.replace(/ — .*/, ""), fmtDT(feed.occurred_at)],
  ].filter(Boolean);
  if (!cards.length) return null;
  return (
    <div className="grid grid-cols-2 gap-2.5" data-testid="horse-summary">
      {cards.map(([k, label, v, sub]) => (
        <div key={k} className="rounded-[14px] bg-[#eef1ea] border border-[#e2e7de] px-3.5 py-3 min-w-0" data-testid={`horse-card-${k}`}>
          <span className="text-[12.5px] font-medium text-[#56625a]">{label}</span>
          <b className="block text-[19px] leading-[1.2] font-bold text-[#18261e] mt-0.5 break-words hyphens-auto">{v}</b>
          <small className="block text-[12.5px] text-[#56625a] mt-0.5 break-words">{sub}</small>
        </div>))}
    </div>
  );
}

function sectionData(h, ops) {
  const by = Object.fromEntries(SECTIONS.map((s) => [s.key, []]));
  const shown = new Set((h.work || []).map((w) => w.op_id).filter(Boolean));  // already shown as a professional-work card
  for (const o of ops) { const k = sectionOf(o); if (k && !shown.has(o.id)) by[k].push(o); }
  const med = medGroups(live(h.treatments)), temps = series(live(h.measurements), "temperature");
  const latestOp = (k) => {
    const st = structFor(h, k)[0], op = by[k][0];
    if (st && (!op || (st.reported_at || "") >= (op.reported_at || ""))) { const t = typeDef(st.type); return `${st.type === "vet_board" ? st.values?.procedure : st.type_label}${t ? ` · ${formSummary(t, st.values || {})}` : ""}`; }
    return op?.title;
  };
  const work = (k) => (h.work || []).filter((x) => x.section === k);
  const wl = (k) => { const x = work(k)[0]; return x ? `${x.title || ""} · ${({ done: "done", results_pending: "results pending", travelled: "travelled", requested: "requested" })[x.status] || x.status.replaceAll("_", " ")} ${dm(x.date)}` : null; };
  const obs = live(h.observations), obsIn = (k) => obs.filter((o) => obsSection(o) === k).length;
  return {
    by,
    n: {
      medication: live(h.treatments).length + by.medication.filter((o) => !(o.links || []).some((l) => l.collection === "treatment_instructions")).length + structFor(h, "medication").length,
      health: live(h.measurements).length + obsIn("health") + by.health.filter((o) => !(o.links || []).some((l) => ["measurements", "observations"].includes(l.collection))).length + structFor(h, "health").length,
      veterinary: live(h.vet).length + by.veterinary.length + structFor(h, "veterinary").length + work("veterinary").length,
      training: obsIn("training") + by.training.filter((o) => !(o.links || []).some((l) => l.collection === "observations")).length + structFor(h, "training").length,
      care: live(h.services).length + by.care.filter((o) => !(o.links || []).some((l) => l.collection === "service_requests")).length + structFor(h, "care").length + work("care").length,
      racing: by.racing.length + live(h.movements).length + (h.next_race ? 1 : 0) + work("racing").length,
    },
    latest: {
      medication: med.current[0] ? `${med.current[0].product}${med.current[0].end_date ? ` · last day ${dm(med.current[0].end_date)}` : ` · from ${dm(med.current[0].start_date)}`}` : med.upcoming[0] ? `Upcoming: ${med.upcoming[0].product} from ${dm(med.upcoming[0].start_date)}` : latestOp("medication"),
      health: temps.length ? `${temps[temps.length - 1].v.toFixed(1)}° · ${fmtDT(temps[temps.length - 1].at)}` : latestOp("health"),
      veterinary: wl("veterinary") || latestOp("veterinary"), training: latestOp("training"), care: wl("care") || latestOp("care"),
      racing: h.next_race ? `Next run ${h.next_race.course || ""} · ${shortDate(h.next_race.date)}` : wl("racing") || latestOp("racing"),
    },
  };
}

// the latest five from the chats: operations plus entries kept only as the chat entry (bandages, trot-ups), newest first
function Recent({ h, ops, hid, onOpen }) {
  const st = SECTIONS.flatMap((s) => structFor(h, s.key)).map((e) => ({ at: e.reported_at || "", e }));
  const items = [...ops.map((o) => ({ at: opKey(o), o })), ...st].sort((a, b) => (b.at > a.at ? 1 : -1)).slice(0, 5);
  if (!items.length) return <p className="text-[14px] text-[#56625a] py-2" data-testid="horse-recent-empty">Nothing recorded from the chats yet.</p>;
  return <div data-testid="horse-recent">{items.map((x) => (x.o ? <OpRow key={x.o.id} op={x.o} hid={hid} onOpen={onOpen} /> : <StructRow key={x.e.id} e={x.e} />))}</div>;
}


function Row({ title, onClick, testid }) {
  return <button onClick={onClick} className="w-full flex items-center justify-between py-[14px] border-b border-[#e7e8e1] text-left active:bg-[#eef1ea]" data-testid={testid}><b className="text-[16px] font-bold text-[#18261e]">{title}</b><ChevronRight className="h-[18px] w-[18px] text-[#9aa39c]" /></button>;
}

const Sec = ({ children }) => <p className="text-[15px] font-bold text-[#18261e] mt-6 first:mt-1 mb-0.5">{children}</p>;

function Shell({ testid, back, children, head }) {
  return (
    <div className="max-w-[560px] mx-auto pb-32 bg-[#f8f7f2] min-h-[calc(100dvh-var(--sat))]" data-testid={testid}>
      <div className="sticky top-[var(--sat)] z-30 bg-[#1f3a2e] text-white px-4 pt-2 pb-5">{/* the green bar stays put; only the page below scrolls */}
        <button onClick={back.onClick} className="h-10 -ml-1.5 pr-2 flex items-center gap-0.5 text-[16px] font-semibold active:opacity-70" data-testid={back.testid}><ChevronLeft className="h-[22px] w-[22px]" strokeWidth={2.4} />{back.label}</button>
        {head}
      </div>
      <div className="px-4 pt-4">{children}</div>
    </div>
  );
}

function QuickRecord({ hid, reload }) {
  const [temp, setTemp] = useState("");
  const save = async () => { try { await api.post("/measurements", { horse_id: hid, type: "temperature", value: temp, unit: "C" }); setTemp(""); toast.success("Temperature recorded"); reload(); } catch (e) { toast.error(errMsg(e)); } };
  return <div className="flex gap-2"><input className={inputCls} placeholder="Temperature °C" value={temp} onChange={(e) => setTemp(e.target.value)} inputMode="decimal" data-testid="quick-temp-input" /><Btn onClick={save} disabled={!temp} data-testid="quick-temp-save">Save</Btn></div>;
}

function History({ h }) {
  return h.timeline.length ? h.timeline.map((e) => <p key={e.id} className="text-[13.5px] py-2 border-b border-[#F3F4F6]" data-testid="timeline-event">{e.summary}<small className="block text-[#6B7280]">{fmtDT(e.occurred_at)} · recorded by {e.actor_name || "system"}{e.source?.message_id ? " · from chat" : ""}</small></p>) : <p className="text-[14px] text-[#6B7280]">No records.</p>;
}

function Details({ h, me, reload }) {
  const rows = [["Barn", h.barn_id], ["Location", h.location?.label], ["Stable name / aliases", [h.stable_name, ...(h.aliases || [])].filter(Boolean).join(", ")], ["Sex / born", [h.sex, h.date_of_birth].filter(Boolean).join(" · ")],
    ["Yardman ID", h.external_yardman_id ? `${h.external_yardman_id}${h.external_id_verified ? "" : " (unverified)"}` : ""], ["Staff", h.assigned_staff.map((a) => a.name).join(", ")]];
  return (<>
    {rows.filter(([, v]) => v).map(([k, v]) => <p key={k} className="text-[14.5px] py-2 border-b border-[#F3F4F6] flex justify-between gap-4"><span className="text-[#6B7280]">{k}</span><span className="text-right">{v}</span></p>)}
    {can(me, "monitor.record") && <div className="mt-4"><QuickRecord hid={h.id} reload={reload} /></div>}
  </>);
}

export default function HorseDetail() {
  const { id } = useParams();
  const me = useMe();
  useStructuredTypes();  // category fields for the record summaries, even if this phone never opened the chat panel
  const [sp, setSp] = useSearchParams();
  const loc = useLocation();
  const navigate = useNavigate();
  const [open, setOpen] = useState(null);
  const { data: h, error, loading, reload } = useFetch(`/horses/${id}`, [id], { every: 15000 });
  const { data: rawOps } = useFetch(`/operations?horse_id=${id}`, [id], { every: 15000 });
  const [older, setOlder] = useState({ id: null, rows: [], more: true, busy: false, cursor: null });  // earlier pages of a long history, loaded on request
  const all = [...(rawOps || []), ...(older.id === id ? older.rows : [])];
  const canMore = (rawOps || []).length >= 200 && (older.id !== id || older.more);
  const loadOlder = async () => {
    const last = (older.id === id && older.cursor) || (() => { const o = (rawOps || [])[(rawOps || []).length - 1]; return o ? `${o.occurred_date}|${o.id}` : null; })();
    setOlder((o) => ({ ...o, busy: true }));
    try {  // stable date|id cursor: each record arrives once, even when hundreds share a day
      const r = (await api.get("/operations", { params: { horse_id: id, cursor: last } })).data;
      const known = new Set(all.map((o) => o.id));
      const fresh = r.filter((o) => !known.has(o.id));
      const end = r[r.length - 1];
      setOlder((o) => ({ id, rows: [...(o.id === id ? o.rows : []), ...fresh], more: r.length >= 200, busy: false, cursor: end ? `${end.occurred_date}|${end.id}` : last }));
    } catch { setOlder((o) => ({ ...o, busy: false })); }
  };
  if (loading && !h) return <Spinner />;
  if (!h) return <ErrorNote error={error} />;
  const seenIds = new Set();
  const ops = live(all).filter((o) => !o.merged_into && !seenIds.has(o.id) && seenIds.add(o.id)).sort((a, b) => opKey(b).localeCompare(opKey(a)));
  // a chat entry that already became an activity is shown once, as that activity (with its live status)
  h._opKeys = new Set(ops.filter((o) => o.structured_type).flatMap((o) => (o.evidence || []).map((x) => `${o.structured_type}|${x?.message_id}`)));  // the same activity, by its category and message
  const d = sectionData(h, ops);
  const view = sp.get("s");
  const go = (s) => {
    // a section opened from the profile goes back the same way, so "‹ Horses" then returns to the list
    if (s) setSp({ s }, { state: { fromProfile: true } });
    else if (loc.state?.fromProfile) navigate(-1);
    else setSp({}, { replace: true });
    window.scrollTo(0, 0);
  };
  const sheet = <OpSheet id={open} onClose={() => setOpen(null)} />;
  if (view) {
    const s = SECTION[view], V = VIEWS[view];
    const title = s ? s.label : view === "history" ? "Full history" : "Details";
    return (
      <Shell testid={`horse-view-${view}`} back={{ onClick: () => go(null), label: h.name, testid: "horse-view-back" }}
        head={<h1 className="text-[26px] font-extrabold tracking-[-0.02em] leading-tight flex items-center gap-2.5 mt-1 break-words">
          {s && <span className="h-9 w-9 rounded-[11px] flex items-center justify-center bg-[#e4eae0] shrink-0"><s.icon className="h-[19px] w-[19px] text-[#1f3a2e]" /></span>}{title}
        </h1>}>
        {V ? <HasExtra.Provider value={!GROUPED.has(view) && structFor(h, view).length > 0}>{!GROUPED.has(view) && <StructRows h={h} section={view} />}<V h={h} ops={d.by[view]} hid={id} onOpen={setOpen} /></HasExtra.Provider> : view === "history" ? <History h={h} /> : <Details h={h} me={me} reload={reload} />}
        {V && canMore && (d.by[view] || []).length > 0 && <button type="button" onClick={loadOlder} disabled={older.busy} className="mt-5 w-full h-11 rounded-[12px] border border-[#cfd8cc] bg-white text-[14.5px] font-semibold text-[#18261e] disabled:opacity-50" data-testid="horse-load-earlier">{older.busy ? "Loading…" : "Show earlier records"}</button>}
        {sheet}
      </Shell>
    );
  }
  const status = (h.status || "active").replaceAll("_", " ");
  return (
    <Shell testid="horse-detail" back={{ onClick: () => navigate("/horses"), label: "Horses", testid: "v3-back" }}
      head={<>
        <h1 className="text-[30px] font-extrabold tracking-[-0.03em] leading-[1.1] mt-1 break-words" data-testid="horse-name">{h.name}</h1>
        <div className="flex items-center gap-2 mt-2 flex-wrap" data-testid="horse-status">
          <span className={`text-[13px] font-bold px-2.5 py-0.5 rounded-full capitalize ${h.status === "active" ? "bg-[#e4eae0] text-[#1f3a2e]" : "bg-white/15 text-white"}`}>{status}</span>
          {h.location?.label && <span className="text-[14px] text-white/80">{h.location.label}</span>}
          {h.barn_id && <span className="text-[14px] text-white/80">· Barn {h.barn_id}</span>}
        </div>
      </>}>
      <Summary h={h} />
      <Sec>Horse record</Sec>
      <div data-testid="horse-sections">{SECTIONS.map((s) => <SectionCard key={s.key} s={s} n={d.n[s.key]} latest={d.latest[s.key]} onOpen={() => go(s.key)} />)}</div>
      <Sec>Recent activity</Sec>
      <Recent h={h} ops={ops} hid={id} onOpen={setOpen} />
      <div className="mt-3">
        <Row title="Full history" onClick={() => go("history")} testid="horse-full-history" />
        <Row title="Details" onClick={() => go("details")} testid="horse-details" />
      </div>
      {sheet}
    </Shell>
  );
}
