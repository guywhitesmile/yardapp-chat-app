import { useState } from "react";
import { toast } from "sonner";
import { api, errMsg, useFetch, fmtDT, isoToDublinLocal, dublinLocalToIso } from "@/lib/api";
import { PageHeader, Badge, Spinner, Section, Btn, Card, Field, inputCls } from "@/components/Shell";
import { useMe, can } from "@/App";

export default function Incidents() {
  const me = useMe();
  const list = useFetch("/incidents");
  const [sel, setSel] = useState(null);
  const det = useFetch(sel ? `/incidents/${sel}` : null, [sel]);
  const [f, setF] = useState({ occurred: isoToDublinLocal(new Date().toISOString()), location: "", description: "", injured_person: "", witnesses: "" });
  const [ws, setWs] = useState({ witness: "", statement: "" });
  const mgr = can(me, "incidents.manage");
  const report = async () => { try { const r = await api.post("/incidents", { ...f, occurred_at: dublinLocalToIso(f.occurred) }); toast.success(r.data.note); list.reload(); } catch (e) { toast.error(errMsg(e)); } };
  const act = async (a, body) => { try { await api.post(`/incidents/${sel}/${a}`, body); det.reload(); } catch (e) { toast.error(errMsg(e)); } };
  return (
    <div className="max-w-[760px] mx-auto pb-safe" data-testid="incidents-page">
      <PageHeader title="Health & safety" subtitle="Confidential. Never posted to chat groups. No automatic regulatory reports." />
      <Section title="Report an incident"><Card className="grid grid-cols-2 gap-2">
        <Field label="When"><input type="datetime-local" className={inputCls} value={f.occurred} onChange={(e) => setF({ ...f, occurred: e.target.value })} /></Field>
        <Field label="Where"><input className={inputCls} value={f.location} onChange={(e) => setF({ ...f, location: e.target.value })} data-testid="incident-location" /></Field>
        <Field label="Injured person"><input className={inputCls} value={f.injured_person} onChange={(e) => setF({ ...f, injured_person: e.target.value })} /></Field>
        <Field label="Witnesses"><input className={inputCls} value={f.witnesses} onChange={(e) => setF({ ...f, witnesses: e.target.value })} /></Field>
        <textarea className="col-span-2 rounded-xl border p-2 text-sm" rows={3} placeholder="What happened (facts only)" value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} data-testid="incident-description" />
        <Btn className="col-span-2" onClick={report} disabled={!f.location || !f.description} data-testid="incident-submit">Submit confidentially</Btn></Card></Section>
      <Section title={mgr ? "All reports" : "My reports"}>{list.loading && !list.data ? <Spinner /> : (list.data || []).map((i) => (
        <button key={i.id} onClick={() => mgr && setSel(i.id)} className="w-full text-left py-2 border-b text-sm flex justify-between" data-testid={`incident-row-${i.id}`}>
          <span>{fmtDT(i.occurred_at)} · {i.location}</span><Badge status={i.report_status === "open" ? "pending" : "completed"}>{i.report_status}</Badge></button>))}</Section>
      {mgr && det.data && <Section title="Report detail"><Card className="space-y-2 text-sm" data-testid="incident-detail">
        <p>{det.data.description}</p><p>Injured: {det.data.injured_person || "—"} · Formal report: {det.data.formal_report_status}</p>
        {det.data.witness_statements.map((w) => <p key={w.id} className="text-xs">Witness {w.witness}: {w.statement}</p>)}
        <div className="flex gap-2"><input className={inputCls} placeholder="Witness" value={ws.witness} onChange={(e) => setWs({ ...ws, witness: e.target.value })} /><input className={inputCls} placeholder="Statement" value={ws.statement} onChange={(e) => setWs({ ...ws, statement: e.target.value })} />
          <Btn variant="ghost" onClick={() => act("witness", ws)}>Add</Btn></div>
        <div className="flex gap-2">{["open", "under_review", "closed"].map((s) => <Btn key={s} variant="outline" onClick={() => act("status", { report_status: s })}>{s}</Btn>)}</div>
      </Card></Section>}
    </div>
  );
}
