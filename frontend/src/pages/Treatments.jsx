import { useState } from "react";
import { toast } from "sonner";
import { api, errMsg, useFetch, fmtDT, todayDublin } from "@/lib/api";
import { PageHeader, Badge, Spinner, Section, Btn, Card, Field, inputCls } from "@/components/Shell";
import { useMe, can } from "@/App";

function Record({ o, reload }) {
  const [f, setF] = useState({ status: "given", actual_dose: o.planned_dose, unit: o.unit, route: o.route, reason: "" });
  const [open, setOpen] = useState(false);
  const save = async () => {
    try {
      await api.post(`/administrations/${o.id}/record`, { ...f, administered_at: new Date().toISOString(), version: o.version });
      toast.success("Administration recorded"); reload();
    } catch (e) { toast.error(errMsg(e)); }
  };
  if (o.status !== "due") return null;
  return open ? (
    <div className="grid grid-cols-2 gap-2 mt-2" data-testid={`adm-form-${o.id}`}>
      <select className={inputCls} value={f.status} onChange={(e) => setF({ ...f, status: e.target.value })} data-testid="adm-status-select">{["given", "partial", "omitted", "refused", "held"].map((s) => <option key={s}>{s}</option>)}</select>
      <input className={inputCls} value={f.actual_dose} onChange={(e) => setF({ ...f, actual_dose: e.target.value })} placeholder="Actual dose" data-testid="adm-dose-input" />
      <input className={inputCls} value={f.route} onChange={(e) => setF({ ...f, route: e.target.value })} placeholder="Route" />
      <input className={inputCls} value={f.reason} onChange={(e) => setF({ ...f, reason: e.target.value })} placeholder="Reason (if not given)" data-testid="adm-reason-input" />
      <Btn onClick={save} className="col-span-2" data-testid="adm-save-btn">Confirm actual administration (now)</Btn>
    </div>
  ) : <Btn variant="ghost" className="mt-1" onClick={() => setOpen(true)} data-testid={`adm-record-${o.id}`}>Record</Btn>;
}

function Instruction({ t, reload, me }) {
  const [reason, setReason] = useState("");
  const act = async (a) => { try { await api.post(`/treatments/${t.id}/${a}`, a === "stop" ? { reason } : { version: t.version }); toast.success(`Course ${a === "stop" ? "stopped" : "activated"}`); reload(); } catch (e) { toast.error(errMsg(e)); } };
  const now = new Date().toISOString();
  return (
    <Card className="space-y-2" data-testid={`treatment-${t.id}`}>
      <div className="flex items-center gap-2"><b className="flex-1">{t.horse_name}: {t.product || "?"} {t.dose || "?"}{t.unit || ""} {t.route || ""}</b><Badge status={t.status} /></div>
      <p className="text-xs text-[#6b7280]">{t.frequency} at {(t.times_local || []).join(", ") || "—"} · {t.start_date} → {t.end_date || "?"} · prescriber {t.prescriber || "—"}</p>
      {t.missing?.length > 0 && <p className="text-xs text-[#991b1b]" data-testid="treatment-missing">Cannot activate — missing: {t.missing.join(", ")}</p>}
      {t.withdrawal_info && <p className="text-xs text-[#92400e]">Withdrawal: {t.withdrawal_info.source} ({t.withdrawal_info.jurisdiction}) — {t.withdrawal_info.review_status}. No automatic declaration clearance.</p>}
      {t.status === "draft" && can(me, "treat.authorise") && <Btn onClick={() => act("activate")} data-testid="treatment-activate-btn">Authorise & activate</Btn>}
      {t.status === "active" && can(me, "treat.authorise") && <div className="flex gap-2"><input className={inputCls} placeholder="Reason to stop" value={reason} onChange={(e) => setReason(e.target.value)} data-testid="treatment-stop-reason" /><Btn variant="danger" onClick={() => act("stop")} data-testid="treatment-stop-btn">Stop course</Btn></div>}
      <div className="divide-y">{t.occurrences.map((o) => {
        const st = o.status === "due" && o.due_at < now ? "missed_unconfirmed" : o.status;
        return (<div key={o.id} className="py-2 text-sm" data-testid={`occurrence-${o.id}`}>
          <div className="flex justify-between"><span>{fmtDT(o.due_at)}</span><Badge status={st} /></div>
          {o.actual_dose && <p className="text-xs">Given {o.actual_dose}{o.actual_unit} {o.actual_route} at {fmtDT(o.administered_at)}</p>}
          {o.reason && <p className="text-xs">Reason: {o.reason}</p>}
          {can(me, "treat.record") && <Record o={o} reload={reload} />}
        </div>);
      })}</div>
    </Card>
  );
}

function NewInstruction({ reload }) {
  const { data: horses } = useFetch("/horses");
  const [f, setF] = useState({ horse_id: "", product: "", dose: "", unit: "", route: "", frequency: "", times: "", start_date: todayDublin(), end_date: "", prescriber: "", reason: "", charge_code: "" });
  const save = async () => { try { await api.post("/treatments", { ...f, times_local: f.times.split(",").map((s) => s.trim()).filter(Boolean) }); toast.success("Draft instruction saved"); reload(); } catch (e) { toast.error(errMsg(e)); } };
  return (
    <Card className="grid grid-cols-2 gap-2" data-testid="new-treatment-form">
      <Field label="Horse"><select className={inputCls} value={f.horse_id} onChange={(e) => setF({ ...f, horse_id: e.target.value })} data-testid="new-treatment-horse"><option value="">Select</option>{(horses || []).map((h) => <option key={h.id} value={h.id}>{h.name}</option>)}</select></Field>
      {[["product", "Product"], ["dose", "Dose"], ["unit", "Unit"], ["route", "Route"], ["frequency", "Frequency"], ["times", "Times (e.g. 07:30, 17:30)"], ["start_date", "Start"], ["end_date", "End"], ["prescriber", "Prescriber/authoriser"], ["reason", "Reason"], ["charge_code", "Charge code (optional)"]].map(([k, l]) => (
        <Field key={k} label={l}><input type={k.endsWith("date") ? "date" : "text"} className={inputCls} value={f[k]} onChange={(e) => setF({ ...f, [k]: e.target.value })} data-testid={`new-treatment-${k}`} /></Field>))}
      <Btn className="col-span-2" onClick={save} data-testid="new-treatment-save">Save draft (no defaults applied)</Btn>
    </Card>
  );
}

function BatchTemps() {
  const missing = useFetch(`/measurements/missing?date=${todayDublin()}`);
  const [vals, setVals] = useState({});
  const save = async () => {
    const rows = Object.entries(vals).filter(([, v]) => v).map(([horse_id, value]) => ({ horse_id, type: "temperature", value, unit: "C", client_id: `${horse_id}:${todayDublin()}:${value}` }));
    try { const r = await api.post("/measurements/batch", { rows }); const bad = r.data.filter((x) => !x.ok); bad.length ? toast.error(`${bad.length} row(s) failed: ${bad[0].error}`) : toast.success(`${rows.length} readings saved`); setVals({}); missing.reload(); } catch (e) { toast.error(errMsg(e)); }
  };
  if (!missing.data) return <Spinner />;
  return (
    <Card data-testid="batch-temps">
      <p className="text-sm mb-2">{missing.data.length} monitored horses have no temperature today.</p>
      {missing.data.map((h) => <div key={h.id} className="flex items-center gap-2 py-1"><span className="flex-1 text-sm">{h.name}</span><input className={`${inputCls} w-24`} inputMode="decimal" placeholder="°C" value={vals[h.id] || ""} onChange={(e) => setVals({ ...vals, [h.id]: e.target.value })} data-testid={`batch-temp-${h.id}`} /></div>)}
      {missing.data.length > 0 && <Btn className="mt-2" onClick={save} data-testid="batch-temps-save">Confirm batch</Btn>}
    </Card>
  );
}

export default function Treatments() {
  const me = useMe();
  const [tab, setTab] = useState("courses");
  const { data, loading, reload } = useFetch("/treatments");
  return (
    <div className="max-w-[760px] mx-auto pb-safe" data-testid="treatments-page">
      <PageHeader title="Treatments & monitoring" subtitle="Instruction ≠ administration. No AI medication defaults." />
      <div className="flex gap-2 px-4 pt-3">{[["courses", "Courses"], ["new", "New instruction"], ["temps", "Batch temperatures"]].map(([k, l]) => <Btn key={k} variant={tab === k ? "primary" : "ghost"} onClick={() => setTab(k)} data-testid={`treat-tab-${k}`}>{l}</Btn>)}</div>
      <Section title="">
        {tab === "courses" && (loading && !data ? <Spinner /> : <div className="space-y-3">{(data || []).map((t) => <Instruction key={t.id} t={t} reload={reload} me={me} />)}</div>)}
        {tab === "new" && <NewInstruction reload={() => { reload(); setTab("courses"); }} />}
        {tab === "temps" && <BatchTemps />}
      </Section>
    </div>
  );
}
