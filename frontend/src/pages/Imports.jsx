import { useState } from "react";
import { toast } from "sonner";
import { api, errMsg, useFetch, fmtDT } from "@/lib/api";
import { PageHeader, Badge, Section, Btn, Card } from "@/components/Shell";
import { VisitImport } from "@/components/VisitImport";

export default function Imports() {
  const [batch, setBatch] = useState(null);
  const hist = useFetch("/imports");
  const dry = async (file) => { if (!file) return; const fd = new FormData(); fd.append("file", file); try { setBatch((await api.post("/imports/roster/dry-run", fd)).data); } catch (e) { toast.error(errMsg(e)); } };
  const commit = async () => { try { const r = await api.post(`/imports/roster/${batch.id}/commit`); toast.success(`${r.data.created} horses created`); setBatch(null); hist.reload(); } catch (e) { toast.error(errMsg(e)); } };
  return (
    <div className="max-w-[900px] mx-auto pb-safe" data-testid="imports-page">
      <PageHeader title="Roster import" subtitle="CSV columns: name, stable_name, aliases (;), external_yardman_id, sex, date_of_birth, barn_id, unnamed_id" />
      <Section title="1 · Dry run"><Card><input type="file" accept=".csv" onChange={(e) => dry(e.target.files[0])} data-testid="roster-file-input" /></Card></Section>
      {batch && <Section title="2 · Preview" right={<Btn onClick={commit} disabled={!batch.summary.create} data-testid="roster-commit-btn">Import {batch.summary.create} valid row(s)</Btn>}>
        <p className="text-sm mb-2" data-testid="roster-summary">Create {batch.summary.create} · skip existing {batch.summary.skip_existing} · errors {batch.summary.error} · checksum {batch.checksum.slice(0, 10)}</p>
        {batch.report.map((r) => <div key={r.row} className="text-sm py-1 border-b flex gap-2" data-testid={`roster-row-${r.row}`}><span className="w-10">#{r.row}</span><span className="flex-1">{r.data.name || r.data.unnamed_id} {r.errors.concat(r.warnings).map((e, i) => <span key={i} className="block text-xs text-[#991b1b]">{e}</span>)}</span><Badge status={r.action === "create" ? "ready" : r.action === "error" ? "failed" : "pending"}>{r.action}</Badge></div>)}
      </Section>}
      <Section title="History">{(hist.data || []).map((b) => <p key={b.id} className="text-sm">{fmtDT(b.created_at)} · {b.filename} · {b.status} {b.created != null && `(${b.created} created)`}</p>)}</Section>
      <VisitImport />
    </div>
  );
}
