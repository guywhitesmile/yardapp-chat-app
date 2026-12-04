import { useState } from "react";
import { toast } from "sonner";
import { api, errMsg, useFetch, fmtDT, todayDublin } from "@/lib/api";
import { PageHeader, Badge, Spinner, Section, Btn, Card, Field, inputCls } from "@/components/Shell";
import { useMe, can } from "@/App";

export default function Services() {
  const me = useMe();
  const [svc, setSvc] = useState("clipping");
  const reqs = useFetch(`/services/requests?service=${svc}`, [svc]);
  const appts = useFetch("/services/appointments");
  const { data: horses } = useFetch("/horses");
  const [sel, setSel] = useState([]);
  const [f, setF] = useState({ horse_ids: [], detail: "", priority: "normal" });
  const [ap, setAp] = useState({ provider: svc === "chiropractor" ? "Ted" : "", date: todayDublin(), time_local: "09:00" });
  const request = async () => { try { await api.post("/services/requests", { service: svc, ...f }); toast.success("Requested — no charge until completed"); reqs.reload(); } catch (e) { toast.error(errMsg(e)); } };
  const act = async (id, action, body = {}) => { try { await api.post(`/services/requests/${id}/${action}`, body); toast.success(action === "complete" ? "Completed — draft charge only if an approved rule applies" : "Updated"); reqs.reload(); } catch (e) { toast.error(errMsg(e)); } };
  const book = async () => { try { await api.post("/services/appointments", { service: svc, ...ap, request_ids: sel }); toast.success(me.features?.tasks ? "Appointment booked & tasks created" : "Appointment booked"); setSel([]); reqs.reload(); appts.reload(); } catch (e) { toast.error(errMsg(e)); } };
  return (
    <div className="max-w-[760px] mx-auto pb-safe" data-testid="services-page">
      <PageHeader title="Clipping, farrier & chiropractor" subtitle="Sedation is never inferred — it is a separate authorised medication instruction." />
      <div className="flex gap-2 px-4 pt-3">{["clipping", "farrier", "chiropractor"].map((s) => <Btn key={s} variant={svc === s ? "primary" : "ghost"} onClick={() => setSvc(s)} data-testid={`svc-tab-${s}`}>{s}</Btn>)}</div>
      <Section title="New request">
        <Card className="space-y-2">
          <select multiple className={`${inputCls} h-28`} value={f.horse_ids} onChange={(e) => setF({ ...f, horse_ids: [...e.target.selectedOptions].map((o) => o.value) })} data-testid="svc-horses">{(horses || []).map((h) => <option key={h.id} value={h.id}>{h.name}</option>)}</select>
          <input className={inputCls} placeholder="Detail (e.g. full clip, front shoes)" value={f.detail} onChange={(e) => setF({ ...f, detail: e.target.value })} />
          <Btn onClick={request} disabled={!f.horse_ids.length} data-testid="svc-request-btn">Request for {f.horse_ids.length} horse(s)</Btn>
        </Card>
      </Section>
      <Section title="Live list">
        {reqs.loading && !reqs.data ? <Spinner /> : (reqs.data || []).map((r) => (
          <div key={r.id} className="py-2 border-b flex items-center gap-2 text-sm" data-testid={`svc-row-${r.id}`}>
            {r.status === "requested" && can(me, "services.manage") && <input type="checkbox" checked={sel.includes(r.id)} onChange={() => setSel(sel.includes(r.id) ? sel.filter((x) => x !== r.id) : [...sel, r.id])} aria-label="Select for appointment" />}
            <span className="flex-1"><b>{r.horse_name}</b> {r.detail} {r.provider && `· ${r.provider}`} {r.scheduled_for && `· ${fmtDT(r.scheduled_for)}`}</span>
            <Badge status={r.status} />
            {["requested", "scheduled"].includes(r.status) && <><Btn variant="ghost" onClick={() => act(r.id, "complete", { outcome: "done" })} data-testid={`svc-complete-${r.id}`}>Done</Btn>
              <Btn variant="outline" onClick={() => { const reason = prompt("Reason for cancelling?"); if (reason) act(r.id, "cancel", { reason }); }}>Cancel</Btn></>}
          </div>))}
      </Section>
      {can(me, "services.manage") && sel.length > 0 && <Section title={`Book appointment for ${sel.length}`}>
        <Card className="grid grid-cols-3 gap-2">
          <Field label="Provider"><input className={inputCls} value={ap.provider} onChange={(e) => setAp({ ...ap, provider: e.target.value })} data-testid="appt-provider" /></Field>
          <Field label="Date"><input type="date" className={inputCls} value={ap.date} onChange={(e) => setAp({ ...ap, date: e.target.value })} /></Field>
          <Field label="Time"><input type="time" className={inputCls} value={ap.time_local} onChange={(e) => setAp({ ...ap, time_local: e.target.value })} /></Field>
          <Btn className="col-span-3" onClick={book} disabled={!ap.provider} data-testid="appt-book-btn">Book group appointment</Btn>
        </Card></Section>}
      <Section title="Appointments">{(appts.data || []).filter((a) => a.service === svc).map((a) => <p key={a.id} className="text-sm py-1">{a.date} {a.time_local} · {a.provider} · {a.requests.map((r) => r.horse_name).join(", ")}</p>)}</Section>
    </div>
  );
}
