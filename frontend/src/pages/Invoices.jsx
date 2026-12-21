import { useState } from "react";
import { toast } from "sonner";
import { api, errMsg, useFetch, fmtDT, eur } from "@/lib/api";
import { PageHeader, Badge, Spinner, Section, Btn, Card, inputCls } from "@/components/Shell";
import { useMe, can } from "@/App";

function Line({ l, inv, reload, horses }) {
  const [hid, setHid] = useState("");
  const act = async (action, body = {}) => { try { await api.post(`/invoices/${inv}/lines/${l.id}`, { action, ...body }); toast.success("Line updated"); reload(); } catch (e) { toast.error(errMsg(e)); } };
  return (
    <div className="py-2 border-b text-sm space-y-1" data-testid={`inv-line-${l.idx}`}>
      <div className="flex gap-2"><span className="flex-1"><b>{l.description}</b> · {l.horse_name || l.horse_reference || "no horse"} · {l.service_date || "no date"}</span><span>{l.quantity}×{eur(l.unit_price)} = {eur(l.net)} + VAT {eur(l.vat)}</span></div>
      <div className="flex flex-wrap gap-1"><Badge tone="blue">{l.classification.replace(/_/g, " ")}</Badge><Badge status={l.status === "matched_candidate" ? "confirmed" : "pending"}>{l.status.replace(/_/g, " ")}</Badge></div>
      {l.flags.map((f, i) => <p key={i} className="text-xs text-[#92400e]">{f}</p>)}
      {l.suggested_split && <p className="text-xs">Ownership split on service date: {l.suggested_split.map((s) => `${Number(s.share) * 100}%`).join(" / ")}</p>}
      <div className="flex flex-wrap gap-2">
        {!l.horse_id && <><select className={`${inputCls} w-48`} value={hid} onChange={(e) => setHid(e.target.value)}><option value="">Resolve horse…</option>{(horses || []).map((h) => <option key={h.id} value={h.id}>{h.name}</option>)}</select>
          <Btn variant="ghost" disabled={!hid} onClick={() => act("set_horse", { horse_id: hid })}>Set</Btn></>}
        <Btn variant="outline" onClick={() => act("classify", { classification: "yard_overhead" })}>Yard overhead</Btn>
        {l.status !== "matched_candidate" && l.horse_id && <Btn variant="outline" onClick={() => act("create_candidate")} data-testid={`inv-line-candidate-${l.idx}`}>Create draft charge (rule applies)</Btn>}
      </div>
    </div>
  );
}

export default function Invoices() {
  const me = useMe();
  const list = useFetch("/invoices");
  const [sel, setSel] = useState(null);
  const det = useFetch(sel ? `/invoices/${sel}` : null, [sel]);
  const { data: horses } = useFetch("/horses");
  const [busy, setBusy] = useState(false);
  const upload = async (file) => {
    if (!file) return; setBusy(true);
    try { const fd = new FormData(); fd.append("file", file); const r = await api.post("/invoices/upload", fd); r.data.duplicate_file ? toast.warning("Same file already received — not processed twice") : toast.success(`Invoice ${r.data.status.replace("_", " ")}`); list.reload(); setSel(r.data.id); }
    catch (e) { toast.error(errMsg(e)); } finally { setBusy(false); }
  };
  const status = async (s) => { const note = prompt("Note"); await api.post(`/invoices/${sel}/status`, { status: s, note }); det.reload(); list.reload(); };
  const i = det.data;
  return (
    <div className="max-w-[900px] mx-auto pb-safe" data-testid="invoices-page">
      <PageHeader title="Invoice inbox" subtitle="An invoice is a supplier claim, not proof a service or medication happened." />
      {can(me, "accounts.manage") && <Section title="Add invoice"><Card className="space-y-2 text-sm">
        <input type="file" accept=".pdf,.csv,.xlsx,image/*" disabled={busy} onChange={(e) => upload(e.target.files[0])} data-testid="invoice-upload-input" />
        {busy && <Spinner label="Reading invoice" />}
        <p className="text-xs text-[#6b7280]">Also accepted: invoices shared in internal chats, and a forwarding-address webhook (<code>/api/invoices/inbound</code>) once a mail provider is configured — email mailbox connector not yet authorised.</p>
      </Card></Section>}
      <Section title="Received">{list.loading && !list.data ? <Spinner /> : (list.data || []).map((x) => (
        <button key={x.id} onClick={() => setSel(x.id)} className="w-full text-left py-2 border-b text-sm flex flex-wrap items-center gap-2" data-testid={`invoice-row-${x.id}`}>
          <span className="flex-1">{x.supplier || x.filename} · #{x.invoice_number || "?"} · {x.invoice_date || "?"} · {x.provenance?.source}</span>
          <span>{eur(x.gross)}</span>{x.doc_type === "credit_note" && <Badge tone="blue">credit</Badge>}{x.flags?.length > 0 && <Badge tone="red">{x.flags.length} flag(s)</Badge>}<Badge status={x.status === "reviewed" ? "confirmed" : x.status === "extraction_failed" ? "failed" : "pending"}>{x.status.replace("_", " ")}</Badge></button>))}</Section>
      {i && <Section title="Review"><Card className="space-y-2" data-testid="invoice-detail">
        <p className="text-sm"><b>{i.supplier}</b> #{i.invoice_number} · {i.invoice_date} · net {eur(i.net)} · VAT {eur(i.vat)} · gross {eur(i.gross)} · via {i.extraction_method} · received {fmtDT(i.received_at)}</p>
        {i.flags.map((f, k) => <p key={k} className="text-xs text-[#991b1b]" data-testid="invoice-flag">{f}</p>)}
        {i.error && <p className="text-xs text-[#991b1b]">{i.error} — enter lines manually from the original.</p>}
        <Btn variant="ghost" onClick={async () => { const r = await api.get(`/invoices/${i.id}/file`, { responseType: "blob" }); window.open(URL.createObjectURL(r.data), "_blank"); }}>View original</Btn>
        {i.lines.map((l) => <Line key={l.id} l={l} inv={i.id} reload={det.reload} horses={horses} />)}
        {can(me, "accounts.manage") && <div className="flex gap-2"><Btn onClick={() => status("reviewed")} data-testid="invoice-reviewed-btn">Mark reviewed</Btn><Btn variant="danger" onClick={() => status("disputed")}>Dispute</Btn></div>}
      </Card></Section>}
    </div>
  );
}
