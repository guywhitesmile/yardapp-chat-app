import { useState } from "react";
import { useParams } from "react-router-dom";
import { LineChart, Line, XAxis, YAxis, Tooltip, ResponsiveContainer, ReferenceLine } from "recharts";
import { toast } from "sonner";
import { api, errMsg, useFetch, fmtDT } from "@/lib/api";
import { PageHeader, Badge, Spinner, ErrorNote, Section, Btn, inputCls, Card } from "@/components/Shell";
import { useMe, can } from "@/App";

const TYPES = [["", "All"], ["activity", "Yard activity"], ["administration", "Administrations"], ["treatment", "Treatments"], ["measurement", "Readings"], ["service", "Services"],
  ["movement", "Movements"], ["racing", "Racing"], ["vet", "Veterinary"], ["observations", "Observations"]];

function QuickRecord({ hid, reload }) {
  const me = useMe();
  const [temp, setTemp] = useState("");
  const [obs, setObs] = useState("");
  if (!can(me, "monitor.record")) return null;
  const saveTemp = async () => { try { await api.post("/measurements", { horse_id: hid, type: "temperature", value: temp, unit: "C" }); setTemp(""); toast.success("Temperature recorded"); reload(); } catch (e) { toast.error(errMsg(e)); } };
  const saveObs = async () => { try { await api.post("/records/observations", { horse_id: hid, text: obs, summary: obs }); setObs(""); toast.success("Observation recorded"); reload(); } catch (e) { toast.error(errMsg(e)); } };
  return (
    <Section title="Quick record">
      <div className="flex gap-2"><input className={inputCls} placeholder="Temperature °C" value={temp} onChange={(e) => setTemp(e.target.value)} inputMode="decimal" data-testid="quick-temp-input" /><Btn onClick={saveTemp} disabled={!temp} data-testid="quick-temp-save">Save</Btn></div>
      <div className="flex gap-2 mt-2"><input className={inputCls} placeholder="Observation / injury note" value={obs} onChange={(e) => setObs(e.target.value)} data-testid="quick-obs-input" /><Btn onClick={saveObs} disabled={!obs} data-testid="quick-obs-save">Save</Btn></div>
    </Section>
  );
}

export default function HorseDetail() {
  const { id } = useParams();
  const [type, setType] = useState("");
  const { data: h, error, loading, reload } = useFetch(`/horses/${id}?type=${type}`, [type]);
  if (loading && !h) return <Spinner />;
  if (!h) return <ErrorNote error={error} />;
  const temps = h.measurements.filter((m) => m.type === "temperature").map((m) => ({ t: fmtDT(m.occurred_at).slice(0, 10), v: Number(m.value) }));
  return (
    <div className="max-w-[760px] mx-auto pb-safe" data-testid="horse-detail">
      <PageHeader title={h.name} subtitle={`Barn ${h.barn_id || "—"} · ${h.location?.label || ""} · ${h.status}`} />
      <Section title="Overview">
        <Card className="text-sm grid grid-cols-2 gap-2">
          <span>Internal ID</span><span className="font-mono text-xs truncate">{h.id}</span>
          <span>Yardman ID</span><span>{h.external_yardman_id || "—"} {h.external_yardman_id && <Badge tone={h.external_id_verified ? "green" : "amber"}>{h.external_id_verified ? "verified" : "unverified"}</Badge>}</span>
          <span>Stable name / aliases</span><span>{[h.stable_name, ...(h.aliases || [])].filter(Boolean).join(", ") || "—"}</span>
          <span>Sex / DOB</span><span>{h.sex} {h.date_of_birth}</span>
          <span>Assigned staff</span><span>{h.assigned_staff.map((a) => `${a.name} (${a.shift})`).join(", ") || "—"}</span>
        </Card>
      </Section>
      <QuickRecord hid={id} reload={reload} />
      {h.activities?.length > 0 && <Section title="Yard activity from the chats">{h.activities.slice(0, 15).map((a) => (
        <div key={a.id} className="py-1.5 border-b border-[#f1f1f1]" data-testid={`horse-activity-${a.id}`}>
          <div className="flex justify-between gap-2 text-sm"><span>{a.text}{a.when_label ? <span className="text-[#6b7280]"> · {a.when_label}</span> : ""}</span><Badge status={a.effective_status}>{a.status_label}</Badge></div>
          <p className="text-[11px] text-[#6b7280]"><span className={a.verified_label === "verified" ? "text-[#065f46] font-semibold" : ""}>{a.verified_label}</span>{a.reported_by ? ` · reported by ${a.reported_by}` : ""}{a.source?.text ? ` · “${a.source.text.slice(0, 80)}”` : ""}</p>
        </div>))}</Section>}
      {h.instructions.length > 0 && <Section title="Open tasks">{h.instructions.map((t) => <p key={t.id} className="text-sm py-1">{fmtDT(t.due_at)} — {t.title} <Badge status={t.status} /></p>)}</Section>}
      {h.treatments.length > 0 && <Section title="Treatments">{h.treatments.map((t) => <p key={t.id} className="text-sm py-1"><b>{t.product}</b> {t.dose}{t.unit} {t.route} {t.frequency} <Badge status={t.status} /></p>)}</Section>}
      {temps.length > 0 && <Section title="Temperatures"><div className="h-40"><ResponsiveContainer><LineChart data={temps}><XAxis dataKey="t" fontSize={10} /><YAxis domain={[36.5, 40]} fontSize={10} /><Tooltip /><ReferenceLine y={38.5} stroke="#dc2626" strokeDasharray="4 4" /><Line dataKey="v" stroke="#1f8a44" strokeWidth={2} /></LineChart></ResponsiveContainer></div>
        <p className="text-[11px] text-[#6b7280]">Dashed line: yard-approved threshold (not a diagnosis).</p></Section>}
      <Section title="Timeline">
        <div className="flex gap-1.5 overflow-x-auto ya-scroll mb-2">{TYPES.map(([k, l]) => <button key={k} onClick={() => setType(k)} data-testid={`timeline-filter-${k || "all"}`} className={`h-8 px-3 rounded-full text-xs whitespace-nowrap ${type === k ? "bg-[#d9f2e1] text-[#0e5226]" : "border"}`}>{l}</button>)}</div>
        {h.timeline.length ? h.timeline.map((e) => (
          <div key={e.id} className="py-2 border-b border-[#f1f1f1] text-sm" data-testid="timeline-event">
            <div className="flex justify-between gap-2"><span>{e.summary}</span><Badge status={e.status}>{e.current_status ? `now: ${e.current_status}` : undefined}</Badge></div>
            <p className="text-[11px] text-[#6b7280]">Occurred {fmtDT(e.occurred_at)} · recorded {fmtDT(e.recorded_at)} by {e.actor_name || "system"}{e.source?.message_id ? " · from chat" : ""}{e.verification ? ` · ${e.verification}` : e.source?.proposal_id && !e.source?.auto ? " (AI proposal, human-confirmed)" : ""}</p>
          </div>)) : <p className="text-sm text-[#6b7280]">No records.</p>}
      </Section>
      {h.vet.length > 0 && <Section title="Veterinary">{h.vet.map((v) => <p key={v.id} className="text-sm">{fmtDT(v.occurred_at)} — {v.summary || v.text}</p>)}</Section>}
      {h.documents.length > 0 && <Section title="Documents">{h.documents.map((d) => <p key={d.id} className="text-sm">{d.filename}</p>)}</Section>}
    </div>
  );
}
