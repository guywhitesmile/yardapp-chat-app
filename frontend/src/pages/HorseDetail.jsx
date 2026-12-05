import { useState } from "react";
import { useParams } from "react-router-dom";
import { ChevronRight } from "lucide-react";
import { toast } from "sonner";
import { api, errMsg, useFetch, fmtDT } from "@/lib/api";
import { Spinner, ErrorNote, Btn, inputCls } from "@/components/Shell";
import { useMe, can } from "@/App";
import { Page, Back, Sec, OpSheet, STATE_LABEL, shortDate } from "@/components/v3";
import { GROUPS } from "@/pages/Dailies";

const opWhen = (op, hid) => {
  const o = { ...op, ...((op.horse_details || {})[hid] || {}) };
  return o.occurred_precision === "time" && o.occurred_at ? fmtDT(o.occurred_at) : o.occurred_date ? shortDate(o.occurred_date) : "date not stated";
};

function Hero({ h }) {
  const temps = h.measurements.filter((m) => m.type === "temperature");
  const t = temps[temps.length - 1];
  const active = h.treatments.filter((x) => x.status === "active");
  const drafts = h.treatments.filter((x) => x.status === "draft");
  const cards = [];
  if (t) cards.push(["Temperature", `${t.value}°C`, fmtDT(t.occurred_at), Number(t.value) >= 38.5]);
  if (active.length) cards.push(["Treatment", active.length === 1 ? active[0].product : `${active.length} courses`, "verified · running"]);
  else if (h.treatments.length) cards.push(["Treatment", "None active", drafts.length ? `${drafts.length} awaiting verification` : "none recorded as running"]);
  if (h.next_race) cards.push(["Next run", h.next_race.course || "Race", `${h.next_race.date} · ${h.next_race.status}`]);
  if (!cards.length) return null;
  return (<div className="flex gap-2.5 mt-3.5 mb-1.5" data-testid="horse-hero">{cards.map(([k, v, s, bad]) => (
    <div key={k} className="flex-1 min-w-0 bg-[#F7F8F8] rounded-2xl p-3" data-testid={`horse-hero-${k.toLowerCase().replace(" ", "-")}`}>
      <span className="text-[12px] text-[#6B7280] font-semibold">{k}</span><b className={`block text-[17px] mt-0.5 truncate ${bad ? "text-[#B45309]" : ""}`}>{v}</b><small className="text-[12px] text-[#6B7280] block truncate">{s}</small>
    </div>))}</div>);
}

function Fold({ title, children, testid }) {
  const [open, setOpen] = useState(false);
  return (<div className="border-b border-[#ECEEF0]">
    <button className="w-full flex items-center justify-between py-[15px] text-left" onClick={() => setOpen(!open)} data-testid={testid}><b className="text-[15px] font-semibold">{title}</b><ChevronRight className={`h-[18px] w-[18px] text-[#C4C8CD] transition-transform ${open ? "rotate-90" : ""}`} /></button>
    {open && <div className="pb-3 ya-fade">{children}</div>}
  </div>);
}

function OpList({ ops, hid, onOpen, empty }) {
  if (!ops.length) return <p className="text-[14px] text-[#6B7280]">{empty}</p>;
  return ops.map((o) => (
    <button key={o.id} onClick={() => onOpen(o.id)} className="w-full text-left py-2 flex justify-between gap-3" data-testid={`horse-op-${o.id}`}>
      <span className="text-[15px]">{o.title}<small className="block text-[12px] text-[#6B7280]">{opWhen(o, hid)}</small></span>
      <span className="text-[13px] text-[#6B7280] shrink-0">{STATE_LABEL[(o.horse_outcomes || {})[hid] || o.state]}</span>
    </button>));
}

function QuickRecord({ hid, reload }) {
  const [temp, setTemp] = useState("");
  const save = async () => { try { await api.post("/measurements", { horse_id: hid, type: "temperature", value: temp, unit: "C" }); setTemp(""); toast.success("Temperature recorded"); reload(); } catch (e) { toast.error(errMsg(e)); } };
  return <div className="flex gap-2"><input className={inputCls} placeholder="Temperature °C" value={temp} onChange={(e) => setTemp(e.target.value)} inputMode="decimal" data-testid="quick-temp-input" /><Btn onClick={save} disabled={!temp} data-testid="quick-temp-save">Save</Btn></div>;
}

export default function HorseDetail() {
  const { id } = useParams();
  const me = useMe();
  const [open, setOpen] = useState(null);
  const { data: h, error, loading, reload } = useFetch(`/horses/${id}`, [id]);
  const { data: ops } = useFetch(`/operations?horse_id=${id}`, [id]);
  if (loading && !h) return <Spinner />;
  if (!h) return <ErrorNote error={error} />;
  const key = (o) => `${o.occurred_at || o.occurred_date || ""}|${(o.history || []).slice(-1)[0]?.at || o.reported_at || ""}`;
  const all = [...(ops || [])].sort((a, b) => key(b).localeCompare(key(a)));
  return (
    <Page testid="horse-detail">
      <Back label="Horses" />
      <h1 className="text-[32px] font-extrabold tracking-[-0.03em] leading-tight mt-1" data-testid="horse-name">{h.name}</h1>
      <p className="text-[14px] text-[#6B7280]">{[h.barn_id && `Barn ${h.barn_id}`, h.location?.label, h.status?.replaceAll("_", " ")].filter(Boolean).join(" · ")}</p>
      <Hero h={h} />
      <Sec>Latest</Sec>
      {all.length ? <div data-testid="horse-latest">{all.slice(0, 5).map((o, i) => (
        <button key={o.id} onClick={() => setOpen(o.id)} className="w-full text-left flex gap-3 py-3 border-b border-[#ECEEF0]" data-testid={`horse-latest-${i}`}>
          <span className="w-2 flex justify-center pt-2"><i className={`h-[7px] w-[7px] rounded-full ${["planned", "rescheduled", "instructed"].includes(o.state) ? "bg-[#D1D5DB]" : "bg-[#1F6B4F]"}`} /></span>
          <span className="flex-1"><p className="font-semibold text-[15px]">{o.title}</p><small className="text-[13px] text-[#6B7280]">{opWhen(o, id)} · {STATE_LABEL[(o.horse_outcomes || {})[id] || o.state]}{o.verification === "verified" ? " · verified" : ""}</small></span>
        </button>))}</div> : <p className="text-[14px] text-[#6B7280] py-2">Nothing recorded from the chats yet.</p>}
      <div className="mt-2">
        {GROUPS.filter(([k]) => k !== "other").map(([k, label]) => {
          const list = all.filter((o) => o.group === k);
          const extra = k === "vet_treatments" && h.treatments.length ? h.treatments : [];
          if (!list.length && !extra.length && k !== "vet_treatments") return null;
          return (<Fold key={k} title={label} testid={`horse-section-${k}`}>
            {extra.map((t) => <p key={t.id} className="text-[14px] py-1.5"><b>{t.product}</b> {t.dose}{t.unit} {t.route} {t.frequency} — {t.status === "draft" ? "reported in chat, awaiting authorised verification" : t.status === "active" ? "verified, running" : t.status}</p>)}
            <OpList ops={list} hid={id} onOpen={setOpen} empty={k === "vet_treatments" && !extra.length ? "No treatment recorded. That is not the same as confirming there is none." : "Nothing recorded."} />
          </Fold>);
        })}
        <Fold title="Full history" testid="horse-section-history">
          {h.timeline.length ? h.timeline.map((e) => <p key={e.id} className="text-[13px] py-1.5 border-b border-[#F3F4F6]" data-testid="timeline-event">{e.summary}<small className="block text-[#6B7280]">{fmtDT(e.occurred_at)} · recorded by {e.actor_name || "system"}{e.source?.message_id ? " · from chat" : ""}</small></p>) : <p className="text-[14px] text-[#6B7280]">No records.</p>}
        </Fold>
        {h.documents.length > 0 && <Fold title="Documents" testid="horse-section-documents">{h.documents.map((d) => <p key={d.id} className="text-[14px] py-1">{d.filename}</p>)}</Fold>}
        <Fold title="Details" testid="horse-section-details">
          {[["Stable name / aliases", [h.stable_name, ...(h.aliases || [])].filter(Boolean).join(", ")], ["Sex / born", [h.sex, h.date_of_birth].filter(Boolean).join(" · ")],
            ["Yardman ID", h.external_yardman_id ? `${h.external_yardman_id}${h.external_id_verified ? "" : " (unverified)"}` : ""], ["Staff", h.assigned_staff.map((a) => a.name).join(", ")]]
            .filter(([, v]) => v).map(([k, v]) => <p key={k} className="text-[14px] py-1"><span className="text-[#6B7280]">{k}: </span>{v}</p>)}
          {can(me, "monitor.record") && <div className="mt-2"><QuickRecord hid={id} reload={reload} /></div>}
        </Fold>
      </div>
      <OpSheet id={open} onClose={() => setOpen(null)} />
    </Page>
  );
}
