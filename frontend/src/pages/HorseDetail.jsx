import { useState } from "react";
import { useLocation, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { ChevronRight } from "lucide-react";
import { toast } from "sonner";
import { api, errMsg, useFetch, fmtDT } from "@/lib/api";
import { Spinner, ErrorNote, Btn, inputCls } from "@/components/Shell";
import { useMe, can } from "@/App";
import { Page, Back, Sec, OpSheet, shortDate } from "@/components/v3";
import { SECTIONS, SECTION, sectionOf, medGroups, series } from "@/components/horse/records";
import { VIEWS, SectionCard, OpRow, StructRows, HasExtra, structFor } from "@/components/horse/SectionViews";
import { typeDef, formSummary, useStructuredTypes } from "@/components/StructuredInput";

const live = (xs) => (xs || []).filter((x) => !x.withdrawn);
const dm = (d) => (d ? new Date(d.slice(0, 10) + "T12:00:00").toLocaleDateString("en-IE", { day: "numeric", month: "short" }) : "");
const opKey = (o) => o.reported_at || (o.history || []).slice(-1)[0]?.at || o.occurred_at || o.occurred_date || "";

function Summary({ h }) {
  const ms = live(h.measurements), t = series(ms, "temperature").pop(), w = series(ms, "weight").pop();
  const feed = live(h.observations).find((o) => o.category === "feeding" || /oats|feed/i.test(o.text || ""));
  const med = medGroups(live(h.treatments)).current;
  const cards = [
    t && ["temperature", "Temperature", `${t.v.toFixed(1)}°C`, fmtDT(t.at)],
    w && ["weight", "Weight", `${w.v} kg`, fmtDT(w.at)],
    med.length && ["medication", "Medication", med.length === 1 ? med[0].product : `${med.length} running`, med.length === 1 ? (med[0].end_date ? `last day ${dm(med[0].end_date)}` : `from ${dm(med[0].start_date)}`) : med.map((m) => m.product).join(", ")],
    feed && ["feeding", "Feeding", feed.text.replace(/ — .*/, ""), fmtDT(feed.occurred_at)],
  ].filter(Boolean);
  if (!cards.length) return null;
  return (
    <div className="grid grid-cols-2 gap-2.5 mt-4" data-testid="horse-summary">
      {cards.map(([k, label, v, sub]) => (
        <div key={k} className="rounded-2xl bg-[#F7F8F8] px-3.5 py-3 min-w-0" data-testid={`horse-card-${k}`}>
          <span className="text-[12px] font-semibold text-[#6B7280]">{label}</span>
          <b className="block text-[17px] leading-tight mt-0.5 truncate">{v}</b>
          <small className="block text-[12px] text-[#6B7280] truncate mt-0.5">{sub}</small>
        </div>))}
    </div>
  );
}

function sectionData(h, ops) {
  const by = Object.fromEntries(SECTIONS.map((s) => [s.key, []]));
  for (const o of ops) { const k = sectionOf(o); if (k) by[k].push(o); }
  const med = medGroups(live(h.treatments)), temps = series(live(h.measurements), "temperature");
  const latestOp = (k) => {
    const st = structFor(h, k)[0], op = by[k][0];
    if (st && (!op || (st.reported_at || "") >= (op.reported_at || ""))) { const t = typeDef(st.type); return `${st.type === "vet_board" ? st.values?.procedure : st.type_label}${t ? ` · ${formSummary(t, st.values || {})}` : ""}`; }
    return op?.title;
  };
  return {
    by,
    n: {
      medication: live(h.treatments).length + by.medication.filter((o) => !(o.links || []).some((l) => l.collection === "treatment_instructions")).length + structFor(h, "medication").length,
      health: live(h.measurements).length + live(h.observations).length + by.health.filter((o) => !(o.links || []).some((l) => ["measurements", "observations"].includes(l.collection))).length + structFor(h, "health").length,
      veterinary: live(h.vet).length + by.veterinary.length + structFor(h, "veterinary").length, training: by.training.length + structFor(h, "training").length,
      care: live(h.services).length + by.care.filter((o) => !(o.links || []).some((l) => l.collection === "service_requests")).length + structFor(h, "care").length,
      racing: by.racing.length + live(h.movements).length + (h.next_race ? 1 : 0),
    },
    latest: {
      medication: med.current[0] ? `${med.current[0].product}${med.current[0].end_date ? ` · last day ${dm(med.current[0].end_date)}` : ` · from ${dm(med.current[0].start_date)}`}` : med.upcoming[0] ? `Upcoming: ${med.upcoming[0].product} from ${dm(med.upcoming[0].start_date)}` : latestOp("medication"),
      health: temps.length ? `${temps[temps.length - 1].v.toFixed(1)}° · ${fmtDT(temps[temps.length - 1].at)}` : latestOp("health"),
      veterinary: latestOp("veterinary"), training: latestOp("training"), care: latestOp("care"),
      racing: h.next_race ? `Next run ${h.next_race.course || ""} · ${shortDate(h.next_race.date)}` : latestOp("racing"),
    },
  };
}

function Row({ title, onClick, testid }) {
  return <button onClick={onClick} className="w-full flex items-center justify-between py-[14px] border-b border-[#F0F1F3] text-left" data-testid={testid}><b className="text-[15px] font-semibold">{title}</b><ChevronRight className="h-[18px] w-[18px] text-[#C4C8CD]" /></button>;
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
  const { data: h, error, loading, reload } = useFetch(`/horses/${id}`, [id]);
  const { data: rawOps } = useFetch(`/operations?horse_id=${id}`, [id]);
  if (loading && !h) return <Spinner />;
  if (!h) return <ErrorNote error={error} />;
  const ops = live(rawOps).filter((o) => !o.merged_into).sort((a, b) => opKey(b).localeCompare(opKey(a)));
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
      <Page testid={`horse-view-${view}`}>
        <button onClick={() => go(null)} className="text-[15px] font-semibold text-[#1f8a44] mb-1" data-testid="horse-view-back">‹ {h.name}</button>
        <h1 className="text-[26px] font-extrabold tracking-[-0.02em] leading-tight flex items-center gap-2.5">
          {s && <span className="h-9 w-9 rounded-[11px] flex items-center justify-center" style={{ background: s.tint }}><s.icon className="h-[19px] w-[19px]" style={{ color: s.ink }} /></span>}{title}
        </h1>
        {V ? <HasExtra.Provider value={structFor(h, view).length > 0}><StructRows h={h} section={view} /><V h={h} ops={d.by[view]} hid={id} onOpen={setOpen} /></HasExtra.Provider> : view === "history" ? <div className="mt-3"><History h={h} /></div> : <div className="mt-3"><Details h={h} me={me} reload={reload} /></div>}
        {sheet}
      </Page>
    );
  }
  const status = (h.status || "active").replaceAll("_", " ");
  return (
    <Page testid="horse-detail">
      <Back to="/horses" label="Horses" />
      <h1 className="text-[30px] font-extrabold tracking-[-0.03em] leading-tight mt-1" data-testid="horse-name">{h.name}</h1>
      <div className="flex items-center gap-2 mt-1 flex-wrap" data-testid="horse-status">
        <span className={`text-[12.5px] font-semibold px-2.5 py-0.5 rounded-full capitalize ${h.status === "active" ? "bg-[#E7F6EC] text-[#166534]" : "bg-[#F3F4F6] text-[#4B5563]"}`}>{status}</span>
        {h.location?.label && <span className="text-[13.5px] text-[#6B7280]">{h.location.label}</span>}
        {h.barn_id && <span className="text-[13.5px] text-[#6B7280]">· Barn {h.barn_id}</span>}
      </div>
      <Summary h={h} />
      <Sec>Horse record</Sec>
      <div data-testid="horse-sections">{SECTIONS.map((s) => <SectionCard key={s.key} s={s} n={d.n[s.key]} latest={d.latest[s.key]} onOpen={() => go(s.key)} />)}</div>
      <Sec>Recent activity</Sec>
      {ops.length ? <div data-testid="horse-recent">{ops.slice(0, 5).map((o) => <OpRow key={o.id} op={o} hid={id} onOpen={setOpen} />)}</div> : <p className="text-[14px] text-[#6B7280] py-2">Nothing recorded from the chats yet.</p>}
      <div className="mt-3">
        <Row title="Full history" onClick={() => go("history")} testid="horse-full-history" />
        <Row title="Details" onClick={() => go("details")} testid="horse-details" />
      </div>
      {sheet}
    </Page>
  );
}
