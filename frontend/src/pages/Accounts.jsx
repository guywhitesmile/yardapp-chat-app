import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { toast } from "sonner";
import { api, errMsg, useFetch, fmtDT, eur, BACKEND } from "@/lib/api";
import { PageHeader, Badge, Spinner, Section, Btn, Card, Field, inputCls } from "@/components/Shell";
import { ChargeRow } from "@/components/ChargeRow";
import { useMe, can } from "@/App";

function Queue() {
  const me = useMe();
  const [status, setStatus] = useState("cls=outstanding");
  const { data, loading, reload } = useFetch(`/accounts/candidates?${status}`, [status]);
  const rights = useFetch("/accounts/rights");
  const groups = [["cls=outstanding", "Outstanding"], ["cls=approved", "Approved"], ["cls=transferred", "Transferred"], ["status=reconciled", "Reconciled"], ["cls=rejected", "Rejected"], ["status=reversal_required", "Reversal"]];
  const t = data?.totals;
  return (<>
    <div className="flex gap-2 px-4 pt-3 overflow-x-auto ya-scroll">{groups.map(([k, l]) => <Btn key={k} variant={status === k ? "primary" : "ghost"} onClick={() => setStatus(k)} data-testid={`acc-status-${l.toLowerCase()}`}>{l}</Btn>)}</div>
    {t && <p className="px-4 pt-2 text-sm" data-testid="acc-totals">{t.count} items, all dates · known {eur(t.known_value)} ({t.known_count}) · {t.unknown_count} without an amount (not valued)</p>}
    {data?.page?.more && <p className="px-4 text-xs text-[#B45309]" data-testid="acc-page-note">Showing the first {data.page.shown} of {data.page.total}. The totals above cover all {data.page.total}.</p>}
    <p className="px-4 text-xs text-[#991b1b]" data-testid="acc-yardman-note">{data?.yardman}</p>
    <Section title="">{loading && !data ? <Spinner /> : (data?.items || []).map((c) => <ChargeRow key={c.id} c={c} reload={reload} rights={rights.data?.mine || []} canManage={can(me, "accounts.manage")} />)}</Section>
  </>);
}

function BillingRules() {
  const me = useMe();
  const { data, reload } = useFetch("/accounts/billing-rules");
  const set = async (v) => { try { await api.post("/accounts/billing-rules", { race_entry_fees: v }); toast.success("Billing rule updated"); reload(); } catch (e) { toast.error(errMsg(e)); } };
  return (<Section title="Billing rules">
    <Card className="text-sm space-y-1" data-testid="billing-rules">
      <label className="flex items-center gap-2"><input type="checkbox" checked={!!data?.race_entry_fees} disabled={!can(me, "accounts.manage")} onChange={(e) => set(e.target.checked)} data-testid="billing-race-entry-toggle" />
        Flag race entry and declaration fees as potential owner charges</label>
      <p className="text-xs text-[#6b7280]">Off by default: race entries are recorded as racing information only, so fees already charged elsewhere are not duplicated. Flagged charges are never approved or transferred automatically.</p>
    </Card></Section>);
}

function Rules() {
  const { data, reload } = useFetch("/accounts/rules");
  const [f, setF] = useState({ code: "", name: "", service_type: "", unit_price: "", vat_rate: "0.23", basis: "per_service", effective_from: "", office_signed_off: false });
  const save = async () => { try { await api.post("/accounts/rules", f); toast.success("New rule version saved"); reload(); } catch (e) { toast.error(errMsg(e)); } };
  return (<Section title="Charge catalogue (versioned)">
    <div className="space-y-1 mb-3">{(data || []).map((r) => <div key={r.id} className="text-sm flex gap-2 py-1 border-b" data-testid={`rule-${r.code}`}>
      <b className="w-24">{r.code}</b><span className="flex-1">{r.name} · v{r.version} · {r.basis} · from {r.effective_from}{r.effective_to ? ` to ${r.effective_to}` : ""}</span>
      <span>{eur(r.unit_price)}</span><Badge tone={r.office_signed_off ? "green" : "amber"}>{r.office_signed_off ? "signed off" : "needs sign-off"}</Badge></div>)}</div>
    <Card className="grid grid-cols-2 gap-2">{[["code", "Code"], ["name", "Name"], ["service_type", "Service type"], ["unit_price", "Unit price €"], ["vat_rate", "VAT rate"], ["effective_from", "Effective from"]].map(([k, l]) =>
      <Field key={k} label={l}><input type={k === "effective_from" ? "date" : "text"} className={inputCls} value={f[k]} onChange={(e) => setF({ ...f, [k]: e.target.value })} data-testid={`rule-${k}`} /></Field>)}
      <Field label="Basis"><select className={inputCls} value={f.basis} onChange={(e) => setF({ ...f, basis: e.target.value })}>{["per_service", "per_administration", "per_course"].map((b) => <option key={b}>{b}</option>)}</select></Field>
      <label className="text-sm flex items-center gap-2"><input type="checkbox" checked={f.office_signed_off} onChange={(e) => setF({ ...f, office_signed_off: e.target.checked })} />Office sign-off given</label>
      <Btn className="col-span-2" onClick={save} data-testid="rule-save">Save rule version</Btn></Card>
  </Section>);
}

function Yardman() {
  const st = useFetch("/yardman/status");
  const ex = useFetch("/accounts/exports");
  const [tx, setTx] = useState({ horse_id: "", service_code: "CLIP", service_date: "", amount: "" });
  const run = async (fn, msg) => { try { const r = await fn(); toast.success(msg(r.data)); st.reload(); ex.reload(); } catch (e) { toast.error(errMsg(e)); } };
  const dl = async (id) => { const r = await api.get(`/accounts/exports/${id}/csv`, { responseType: "blob" }); const u = URL.createObjectURL(r.data); const a = document.createElement("a"); a.href = u; a.download = `export-${id.slice(0, 8)}.csv`; a.click(); };
  const s = st.data;
  return (<>
    <Section title="Yardman adapter">{!s ? <Spinner /> : <Card className="space-y-2 text-sm" data-testid="yardman-status">
      <p className="rounded-lg bg-[#fef2f2] border border-[#fecaca] px-3 py-2 text-xs font-semibold text-[#991b1b]" data-testid="yardman-mock-banner">
        SIMULATED (MOCK) — YardApp is not connected to Yardman. Nothing is posted to Yardman; duplicate checks run only against mock or manually entered transactions.</p>
      <p className="rounded-lg bg-[#f3f4f6] px-3 py-2 text-xs text-[#374151]" data-testid="yardman-manual-note">If you have already entered a charge in Yardman yourself, open it in the Queue and tap “Already in Yardman…”. That records who, when and the reference — it is a manual report, not a verified reconciliation.</p>
      <p className="font-bold text-[#991b1b]">{s.adapter}</p><p>{s.automatic_posting}</p>
      <p>Snapshot: {s.snapshot_source} · last sync {fmtDT(s.last_sync)} {s.stale && <Badge tone="red">stale — export blocked</Badge>} · {s.snapshot_count} transactions</p>
      <div className="flex flex-wrap gap-2">
        <Btn variant="ghost" onClick={() => run(() => api.post("/yardman/mock/sync"), (d) => `Synced ${d.synced} mock transactions`)} data-testid="ym-sync-btn">Sync mock snapshot</Btn>
        <Btn variant="ghost" onClick={() => run(() => api.post("/accounts/reconcile"), (d) => `${d.reconciled} reconciled, ${d.issues.length} issue(s)`)} data-testid="ym-reconcile-btn">Reconcile</Btn>
        <label className="text-xs flex items-center gap-1"><input type="checkbox" checked={s.simulate_timeout} onChange={(e) => run(() => api.post("/yardman/mock/config", { simulate_timeout: e.target.checked }), () => "Mock config updated")} data-testid="ym-timeout-toggle" />Simulate uncertain timeout</label>
      </div>
      <details><summary className="cursor-pointer text-xs">Seed a manually-entered Yardman transaction (MOCK)</summary>
        <div className="grid grid-cols-2 gap-2 mt-2">{Object.keys(tx).map((k) => <input key={k} className={inputCls} placeholder={k} value={tx[k]} onChange={(e) => setTx({ ...tx, [k]: e.target.value })} data-testid={`ym-tx-${k}`} />)}
          <Btn className="col-span-2" onClick={() => run(() => api.post("/yardman/mock/transactions", tx), () => "Mock transaction added — sync to use")}>Add</Btn></div></details>
      <div className="text-xs">{s.mock_transactions.slice(0, 8).map((t) => <p key={t.id}>MOCK {t.external_id} · {t.service_code} {t.service_date} {eur(t.amount)} · {t.entered_by}</p>)}</div>
    </Card>}</Section>
    <Section title="Exports" right={<Btn onClick={() => run(() => api.post("/accounts/exports", {}), (d) => `Batch ${d.id.slice(0, 8)}: ${d.item_ids.length} exported, ${d.blocked.length} blocked`)} data-testid="export-create-btn">Export approved</Btn>}>
      {(ex.data || []).map((b) => <div key={b.id} className="text-sm py-2 border-b flex flex-wrap items-center gap-2" data-testid={`export-${b.id}`}>
        <span className="flex-1 min-w-[220px]">{fmtDT(b.created_at)} · {b.item_ids.length} item{b.item_ids.length === 1 ? "" : "s"} · {eur(b.total)} · sha {b.checksum.slice(0, 8)}</span><Badge status={b.status.includes("reconciled") && !b.status.includes("pending") ? "reconciled" : b.status === "transfer_uncertain" ? "transfer_uncertain" : "exported"}>{b.status.replace(/_/g, " ")}</Badge>
        <Btn variant="ghost" onClick={() => dl(b.id)}>CSV</Btn>
        <Btn variant="outline" onClick={() => run(() => api.post(`/yardman/mock/post/${b.id}`), (d) => d.status === "transfer_uncertain" ? "Timeout — result uncertain, reconcile before retry" : `MOCK posted ${d.posted}`)} data-testid={`export-post-${b.id}`}>Post (mock)</Btn></div>)}
    </Section></>);
}

function Reports() {
  const [g, setG] = useState("status");
  const { data } = useFetch(`/accounts/reports?group=${g}`, [g]);
  return (<Section title="Reports">
    <div className="flex gap-2 mb-2">{["status", "horse", "service", "date"].map((k) => <Btn key={k} variant={g === k ? "primary" : "ghost"} onClick={() => setG(k)}>{k}</Btn>)}</div>
    {(data?.rows || []).map((r) => <p key={r.key} className="text-sm py-1 border-b">{r.key}: {r.count} · known {eur(r.known_total)} · {r.unknown} unknown</p>)}
    {data?.rejected?.length > 0 && <><h3 className="font-bold text-sm mt-3">Rejected reasons</h3>{data.rejected.map((r) => <p key={r.id} className="text-xs">{r.service_date} {r.description}: {r.rejected_reason}</p>)}</>}
  </Section>);
}

export default function Accounts() {
  const me = useMe();
  const [sp, setSp] = useSearchParams();
  const tab = sp.get("tab") || "queue";
  const tabs = [["queue", "Queue"], ...(can(me, "rates.view") ? [["rules", "Catalogue"]] : []), ...(can(me, "accounts.manage") ? [["yardman", "Export"]] : []), ["reports", "Reports"]];
  return (
    <div className="max-w-[900px] mx-auto pb-safe" data-testid="accounts-page">
      <PageHeader title="Accounts & billing" subtitle="Draft charges need approval. No automatic invoicing or payment." />
      <div className="flex gap-2 px-4 pt-3 overflow-x-auto ya-scroll">{tabs.map(([k, l]) => <Btn key={k} variant={tab === k ? "primary" : "ghost"} onClick={() => setSp({ tab: k })} data-testid={`acc-tab-${k}`}>{l}</Btn>)}</div>
      {tab === "queue" && <Queue />}{tab === "rules" && <><BillingRules /><Rules /></>}{tab === "yardman" && <Yardman />}{tab === "reports" && <Reports />}
      <p className="px-4 text-[10px] text-[#9ca3af]">API {BACKEND ? "connected" : ""}</p>
    </div>
  );
}
