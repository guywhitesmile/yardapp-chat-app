import { useState } from "react";
import { toast } from "sonner";
import { api, errMsg } from "@/lib/api";
import { Section, Btn, Card, Badge } from "@/components/Shell";

const FIELDS = [["horse", "Horse (required)"], ["date", "Visit date (required)"], ["profession", "Profession column"], ["findings", "Findings"], ["professional", "Professional"], ["notes", "Notes"]];

// historical Chiropractor / Physio visits: upload, map columns, confirm ambiguous horses, import once (history and last-seen only)
export function VisitImport() {
  const [b, setB] = useState(null);
  const [map, setMap] = useState({});
  const [prof, setProf] = useState("");
  const [conf, setConf] = useState({});
  const [rows, setRows] = useState(null);
  const body = () => ({ mapping: map, profession: prof || null, confirmations: conf });
  const upload = async (file) => {
    if (!file) return;
    const fd = new FormData(); fd.append("file", file);
    try { const r = (await api.post("/imports/visits/preview", fd)).data; setB(r); setMap(Object.fromEntries(Object.entries(r.suggested_mapping).filter(([, v]) => v))); setRows(null); setConf({}); } catch (e) { toast.error(errMsg(e)); }
  };
  const check = async () => { try { setRows((await api.post(`/imports/visits/${b.id}/match`, body())).data); } catch (e) { toast.error(errMsg(e)); } };
  const commit = async () => {
    try { const r = (await api.post(`/imports/visits/${b.id}/commit`, body())).data; toast.success(`${r.created} visit(s) imported · ${r.duplicates} already there · ${r.skipped.length} need attention`); check(); } catch (e) { toast.error(errMsg(e)); }
  };
  return (
    <div data-testid="visit-import">
      <Section title="Chiropractor / Physio visit history"><Card>
        <p className="text-sm mb-2 text-[#56625a]">CSV or Excel. Imported visits go into each horse's history and its last-seen date only: no appointments and no charges.</p>
        <input type="file" accept=".csv,.xlsx" onChange={(e) => upload(e.target.files[0])} data-testid="visit-import-file" />
      </Card></Section>
      {b && <Section title={`Map the columns · ${b.rows} row(s)`} right={<Btn onClick={check} data-testid="visit-import-check">Check rows</Btn>}><Card>
        <div className="grid sm:grid-cols-2 gap-2">
          {FIELDS.map(([k, l]) => <label key={k} className="text-sm">{l}
            <select value={map[k] || ""} onChange={(e) => setMap({ ...map, [k]: e.target.value || undefined })} className="block w-full h-9 border rounded px-2" data-testid={`visit-map-${k}`}>
              <option value="">—</option>{b.headers.map((h) => <option key={h} value={h}>{h}</option>)}</select></label>)}
          <label className="text-sm">Profession for the whole file (if no column)
            <select value={prof} onChange={(e) => setProf(e.target.value)} className="block w-full h-9 border rounded px-2" data-testid="visit-map-profession-default">
              <option value="">—</option><option value="chiropractor">Chiropractor</option><option value="physio">Physio</option></select></label>
        </div>
      </Card></Section>}
      {rows && <Section title={`${rows.ready} ready · ${rows.needs_attention} need attention`} right={<Btn onClick={commit} disabled={!rows.ready} data-testid="visit-import-commit">Import {rows.ready}</Btn>}>
        {rows.rows.map((r) => (
          <div key={r.row} className="text-sm py-1 border-b flex items-center gap-2" data-testid={`visit-row-${r.row}`}>
            <span className="w-10">#{r.row}</span><span className="flex-1">{r.horse_text} · {r.date || "?"} · {r.profession || "?"}{r.findings ? ` · ${r.findings}` : ""}</span>
            {r.status === "ambiguous" && <select value={conf[r.row] || ""} onChange={(e) => setConf({ ...conf, [r.row]: e.target.value })} className="h-8 border rounded" data-testid={`visit-confirm-${r.row}`}>
              <option value="">Which horse?</option>{r.candidates.map((c) => <option key={c.id} value={c.id}>{c.name}{c.status && c.status !== "active" ? ` (${c.status})` : ""}</option>)}</select>}
            <Badge status={r.status === "ok" ? (r.duplicate ? "pending" : "ready") : "failed"}>{r.status === "ok" && r.duplicate ? "already imported" : r.status.replace("_", " ")}</Badge>
          </div>))}
      </Section>}
    </div>
  );
}
