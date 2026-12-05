import { useState } from "react";
import { toast } from "sonner";
import { api, errMsg, useFetch, fmtDT, download, setReplayView, viewingReplay, replayTarget, setReplayTarget } from "@/lib/api";
import { PageHeader, Spinner, Section, Btn, Card, Badge, inputCls } from "@/components/Shell";

const call = async (fn, ok) => { try { const r = await fn(); if (ok) toast.success(ok); return r.data; } catch (e) { toast.error(errMsg(e)); return null; } };

function ModeSwitch() {
  const t = replayTarget();
  const pick = (v) => { setReplayTarget(v); window.location.reload(); };
  return (
    <div className="flex gap-2 px-4 pt-3" data-testid="replay-mode-switch">
      <Btn variant={t === "replay" ? "primary" : "ghost"} onClick={() => pick("replay")} data-testid="mode-historical-btn">Historical replay (real data)</Btn>
      <Btn variant={t === "fictional" ? "primary" : "ghost"} onClick={() => pick("fictional")} data-testid="mode-fictional-btn">Independent fictional test</Btn>
    </div>
  );
}

function Declaration({ o, reload }) {
  const [f, setF] = useState({ approved_by: "", review_ref: "", fully_fictional: false, no_real_personal_or_confidential_information: false });
  const d = o.declaration;
  const ok = f.approved_by.trim() && f.review_ref.trim() && f.fully_fictional && f.no_real_personal_or_confidential_information;
  return (<Section title="Fictional dataset declaration" right={<Badge status={d ? "ready" : "pending"}>{d ? "recorded" : "required before upload"}</Badge>}>
    <Card className="space-y-2 text-sm" data-testid="fictional-declaration-card">
      <p className="text-xs text-[#991b1b]" data-testid="fictional-label">{o.label}. Real or merely pseudonymised data must NOT be uploaded here; it belongs under Historical replay, behind the full security checkpoint.</p>
      {d && <p data-testid="fictional-declaration-record">Declared by {d.approved_by} · review reference {d.review_ref} · {fmtDT(d.at)}</p>}
      <input className={inputCls} placeholder="Approver's full name" value={f.approved_by} onChange={(e) => setF({ ...f, approved_by: e.target.value })} data-testid="decl-approver-input" />
      <input className={inputCls} placeholder="Independent dataset review reference" value={f.review_ref} onChange={(e) => setF({ ...f, review_ref: e.target.value })} data-testid="decl-review-ref-input" />
      <label className="flex gap-2"><input type="checkbox" checked={f.fully_fictional} onChange={(e) => setF({ ...f, fully_fictional: e.target.checked })} data-testid="decl-fictional-check" />The dataset is fully fictional.</label>
      <label className="flex gap-2"><input type="checkbox" checked={f.no_real_personal_or_confidential_information} onChange={(e) => setF({ ...f, no_real_personal_or_confidential_information: e.target.checked })} data-testid="decl-no-personal-check" />It contains no real personal or confidential information.</label>
      <Btn disabled={!ok} onClick={async () => { await call(() => api.post("/admin/replay/fictional-declaration", f), "Declaration recorded"); reload(); }} data-testid="decl-submit-btn">{d ? "Record a new declaration" : "Record declaration"}</Btn>
    </Card></Section>);
}

function Checkpoint() {
  const { data, reload } = useFetch("/admin/security/checkpoint");
  const [busy, setBusy] = useState(false);
  if (!data) return <Spinner />;
  const backup = async () => { setBusy(true); const b = await call(() => api.post("/admin/security/backup", { env: "replay" }), "Backup stored"); if (b) await call(() => api.post("/admin/security/restore-test", { backup_id: b.id }), "Restore test finished"); setBusy(false); reload(); };
  const TYPE = { configuration: "setting present", executed_test: "tested just now", evidence: "recorded run" };
  return (<Section title="Security checkpoint" right={<Badge status={data.valid_now?.passed ? "ready" : "pending"}>{data.valid_now?.passed ? `valid · signed off by ${data.status.signed_by}` : data.status.passed ? "sign-off no longer valid" : "not signed off"}</Badge>}>
    <Card className="space-y-1.5 text-sm" data-testid="checkpoint-card">
      {data.status.passed && !data.valid_now?.passed && <p className="text-xs text-[#B45309]" data-testid="checkpoint-invalid-reason">{data.valid_now?.reason}</p>}
      {data.automated.map((c) => <p key={c.key} data-testid={`check-${c.key}`}><b className={c.ok ? "text-[#166534]" : "text-[#B45309]"}>{c.ok ? "✓" : "•"}</b> <span className="text-[11px] uppercase text-[#6b7280]">{TYPE[c.type] || c.type}</span> {c.detail}</p>)}
      <p className="text-xs text-[#6b7280] pt-1">Manual declarations, to be confirmed by a named person: {Object.values(data.manual).join(" · ")}</p>
      {!data.can_sign_off_here && <p className="text-xs text-[#B45309]" data-testid="checkpoint-preview-note">Sign-off needs a real sign-in. It can't be done through preview auto-login.</p>}
      <Btn variant="ghost" disabled={busy} onClick={backup} data-testid="backup-now-btn">{busy ? "Backing up…" : "Back up replay data and test the restore"}</Btn>
    </Card></Section>);
}

function Setup({ o, reload }) {
  const [group, setGroup] = useState(o.groups[0]);
  const [file, setFile] = useState(null);
  const [ref, setRef] = useState(null);
  const sampleGroup = (n) => o.groups.find((g) => n.replace(/[^a-z]/gi, "").toLowerCase().includes(g.replace(/[^a-z]/gi, "").toLowerCase())) || "Work";
  return (<Section title="1 · Reference data and exports">
    <Card className="space-y-2 text-sm" data-testid="replay-setup-card">
      <p data-testid="replay-reference-status">Reference pack: {o.reference.approved ? `approved by ${o.reference.approved_by}${o.reference.sample ? " (fictional sample)" : ""} · ${o.reference.horses} horses · ${o.reference.staff} staff` : "not loaded"}</p>
      <Btn variant="ghost" onClick={async () => { await call(() => api.post("/admin/replay/reference/sample"), "Fictional reference loaded"); reload(); }} data-testid="load-sample-reference-btn">Load fictional sample reference</Btn>
      <div className="flex flex-wrap gap-2 items-center">
        <Btn variant="ghost" onClick={() => download("/admin/replay/reference/template", "yardapp_reference_template.xlsx").catch((e) => toast.error(errMsg(e)))} data-testid="reference-template-btn">Download reference spreadsheet template</Btn>
        <input type="file" accept=".xlsx,.json" onChange={(e) => setRef(e.target.files[0])} data-testid="reference-file-input" />
        <Btn disabled={!ref} onClick={async () => { const fd = new FormData(); fd.append("file", ref); await call(() => api.post("/admin/replay/reference", fd), "Reference pack loaded"); reload(); }} data-testid="reference-upload-btn">Upload reference pack</Btn>
      </div>
      <p className="text-xs text-[#6b7280] pt-2">Fictional sample exports:</p>
      <div className="flex flex-wrap gap-1.5">{o.samples.map((n) => <Btn key={n} variant="ghost" onClick={async () => { const r = await call(() => api.post("/admin/replay/imports/sample", { name: n, group: sampleGroup(n) })); if (r) toast.success(`${r.group}: ${r.added} added, ${r.duplicates_skipped} already imported`); reload(); }} data-testid={`import-sample-${sampleGroup(n).replace(/\W/g, "")}`}>{sampleGroup(n)}</Btn>)}</div>
      <div className="flex flex-wrap gap-2 items-center pt-2 border-t">
        <select className={`${inputCls} w-48`} value={group} onChange={(e) => setGroup(e.target.value)} data-testid="import-group-select">{o.groups.map((g) => <option key={g}>{g}</option>)}</select>
        <input type="file" accept=".zip,.txt" onChange={(e) => setFile(e.target.files[0])} data-testid="import-file-input" />
        <Btn disabled={!file} onClick={async () => { const fd = new FormData(); fd.append("file", file); fd.append("group", group); await call(() => api.post("/admin/replay/imports", fd), "Export imported"); reload(); }} data-testid="import-upload-btn">Import export</Btn>
      </div>
      <p className="text-xs text-[#6b7280]">Uploaded exports count as real data. They're refused until the security checkpoint is signed off.</p>
      {o.items.length > 0 && <div className="text-xs pt-1" data-testid="replay-items-summary">{o.items.map((i) => <p key={i.group + i.status}>{i.group}: {i.count} {i.status} ({i.first} → {i.last})</p>)}</div>}
    </Card></Section>);
}

function Plan({ o, reload }) {
  const [f, setF] = useState({ start: "", end: "", stage: "day", context_days: 1, groups: o.groups, media: { photos: true, voice: true, documents: true } });
  const [est, setEst] = useState(null);
  const [cost, setCost] = useState("");
  const tog = (g) => setF({ ...f, groups: f.groups.includes(g) ? f.groups.filter((x) => x !== g) : [...f.groups, g] });
  return (<Section title="2 · Choose a period, check the cost, start">
    <Card className="space-y-2 text-sm" data-testid="replay-plan-card">
      <div className="flex flex-wrap gap-2">
        <select className={`${inputCls} w-32`} value={f.stage} onChange={(e) => setF({ ...f, stage: e.target.value })} data-testid="replay-stage-select">{Object.entries(o.stages).map(([k, d]) => <option key={k} value={k}>{k.replace("_", " ")} (≤{d}d)</option>)}</select>
        <input type="date" className={`${inputCls} w-40`} value={f.start} onChange={(e) => setF({ ...f, start: e.target.value })} data-testid="replay-start-input" />
        <input type="date" className={`${inputCls} w-40`} value={f.end} onChange={(e) => setF({ ...f, end: e.target.value })} data-testid="replay-end-input" />
        <label className="text-xs flex items-center gap-1">Context days before
          <select className={`${inputCls} w-16`} value={f.context_days} onChange={(e) => setF({ ...f, context_days: Number(e.target.value) })} data-testid="replay-context-select">{[0, 1, 2, 3, 5, 7].map((n) => <option key={n} value={n}>{n}</option>)}</select></label>
      </div>
      <p className="text-xs text-[#6b7280]">Context days are replayed first so earlier instructions are understood. They're marked as context and kept out of the evaluated results.</p>
      <div className="flex flex-wrap gap-1.5">{o.groups.map((g) => <label key={g} className="text-xs flex gap-1 items-center"><input type="checkbox" checked={f.groups.includes(g)} onChange={() => tog(g)} />{g}</label>)}</div>
      <div className="flex gap-3">{["photos", "voice", "documents"].map((k) => <label key={k} className="text-xs flex gap-1"><input type="checkbox" checked={f.media[k]} onChange={(e) => setF({ ...f, media: { ...f.media, [k]: e.target.checked } })} data-testid={`media-${k}`} />{k}</label>)}</div>
      <Btn variant="ghost" disabled={!f.start || !f.end} onClick={async () => setEst(await call(() => api.post("/admin/replay/estimate", f)))} data-testid="replay-estimate-btn">Estimate</Btn>
      {est && est.pending === 0 && <p className="text-xs text-[#6b7280]" data-testid="replay-estimate-empty">Nothing pending in this range ({est.already_replayed} already replayed). Import exports, or reset to replay again.</p>}
      {est && est.pending > 0 && <div className="text-xs space-y-0.5" data-testid="replay-estimate">
        <p><b>{est.pending}</b> messages to replay from {est.context_start} ({est.excluded_confidential} confidential, never sent to AI) · photos {est.attachments.photo} · voice {est.attachments.voice} · documents {est.attachments.document} · videos kept, not interpreted {est.videos_not_processed} · missing files {est.missing_attachments}</p>
        <p>Estimated cost <b>${est.estimated_cost_usd}</b> ({est.includes}). Basis: {Object.values(est.unit_costs.basis).join("; ")}</p>
        <div className="flex gap-2 items-center"><input className={`${inputCls} w-32`} placeholder="Approve $" value={cost} onChange={(e) => setCost(e.target.value)} data-testid="replay-approve-cost-input" />
          <Btn disabled={!cost} onClick={async () => { const r = await call(() => api.post("/admin/replay/runs", { ...f, approved_cost_usd: Number(cost) }), "Replay started"); if (r) { setEst(null); reload(); } }} data-testid="replay-start-btn">Start replay</Btn></div>
      </div>}
      {o.clock && <p className="text-xs text-[#6b7280]">The replay clock is at {fmtDT(o.clock)}. Only later periods can be replayed without a reset.</p>}
    </Card></Section>);
}

function Run({ id, reload }) {
  const { data, reload: r2 } = useFetch(`/admin/replay/runs/${id}`, [id]);
  if (!data) return <Spinner />;
  const act = async (a, body) => { await call(() => api.post(`/admin/replay/runs/${id}/${a}`, body), "Done"); r2(); reload(); };
  const res = data.results;
  return (<Card className="text-sm space-y-1" data-testid={`replay-run-${id}`}>
    <div className="flex flex-wrap items-center gap-2"><b>{data.start} → {data.end}</b><Badge status={data.status === "completed" ? "ready" : data.status === "running" ? "pending" : "failed"}>{data.status}</Badge>
      <span className="text-xs text-[#6b7280]">{res.messages} of {data.estimate?.pending ?? res.messages} · clock {data.clock ? fmtDT(data.clock) : "—"}</span>
      <Btn variant="ghost" onClick={r2} data-testid="replay-run-refresh">Refresh</Btn>
      {data.status === "running" && <Btn variant="ghost" onClick={() => act("pause")} data-testid="replay-pause-btn">Pause</Btn>}
      {data.status === "paused" && <Btn variant="ghost" onClick={() => { if (!data.paused_reason) return act("resume"); const v = window.prompt(`Spent $${(data.spent_usd || 0).toFixed(2)} of $${data.approved_cost_usd} approved. New total approval ($):`); if (v) act("resume", { approved_cost_usd: Number(v) }); }} data-testid="replay-resume-btn">Resume</Btn>}
      {data.paused_reason && <span className="text-xs text-[#B45309]" data-testid="replay-paused-reason">{data.paused_reason}</span>}
      {res.failed_items.length > 0 && <Btn variant="ghost" onClick={() => act("retry-failed")} data-testid="replay-retry-btn">Retry {res.failed_items.length} failed</Btn>}</div>
    <p className="text-xs" data-testid="replay-run-results">{res.items} items: {Object.entries(res.items_by_handling).map(([k, v]) => `${k.replace(/_/g, " ")} ${v}`).join(" · ")} · operations {res.operations} · treatment instructions {res.treatment_instructions} · potential charges {res.charge_candidates} · invoices {res.invoices} · questions open {res.open_clarifications}</p>
    <p className="text-xs">AI calls {res.ai_calls} ({res.provider_reported_calls} with provider-reported tokens) · calculated cost ${res.calc_cost_usd}{data.approved_cost_usd != null ? ` of $${data.approved_cost_usd} approved` : " (benchmark run)"}</p>
    {res.context?.messages > 0 && <p className="text-xs text-[#6b7280]" data-testid="replay-run-context">Context from {data.context_start} (not evaluated): {res.context.messages} messages · {res.context.items} items · cost ${res.context.calc_cost_usd}. Total ${res.total_calc_cost_usd}.</p>}
    <div className="flex flex-wrap gap-2">
      <Btn variant="ghost" onClick={() => download(`/admin/replay/runs/${id}/export?format=csv`, `replay_${data.start}.csv`).catch((e) => toast.error(errMsg(e)))} data-testid="replay-export-csv">Review sheet (CSV)</Btn>
      <Btn variant="ghost" onClick={() => download(`/admin/replay/runs/${id}/export?format=json`, `replay_${data.start}.json`).catch((e) => toast.error(errMsg(e)))} data-testid="replay-export-json">Full results (JSON)</Btn></div>
    {res.unresolved_horse_mentions.length > 0 && <p className="text-xs text-[#B45309]">Unrecognised horse names (not added to the register): {res.unresolved_horse_mentions.join(", ")}</p>}
    {res.failed_items.map((f) => <p key={f.id} className="text-xs text-[#991b1b]">{fmtDT(f.occurred_at)} {f.group} · {f.who}: {f.error}</p>)}
  </Card>);
}

function Purge({ reload }) {
  const [c, setC] = useState("");
  return (<Section title="Delete all historical data"><Card className="space-y-2" data-testid="replay-purge-card">
    <p className="text-sm">Permanently removes every import, the reference pack and all replay results from the replay database. Stored files become unreachable. Physical removal from file storage must be requested from the platform, and the file list is recorded for that.</p>
    <input className={inputCls} placeholder="Type DELETE HISTORICAL DATA" value={c} onChange={(e) => setC(e.target.value)} data-testid="replay-purge-confirm" />
    <Btn variant="danger" disabled={c !== "DELETE HISTORICAL DATA"} onClick={async () => { const r = await call(() => api.post("/admin/replay/purge", { confirm: c })); if (r) toast.success(`Deleted. ${r.orphaned_storage_files} stored files listed for removal.`); setC(""); reload(); }} data-testid="replay-purge-btn">Delete historical data</Btn>
  </Card></Section>);
}

export default function Replay() {
  const { data: o, error, reload } = useFetch("/admin/replay");
  const [confirm, setConfirm] = useState("");
  const fict = replayTarget() === "fictional";
  if (error) return (<div className="max-w-[900px] mx-auto"><ModeSwitch />
    {fict && <div className="px-6"><Btn onClick={() => setReplayView(true)} data-testid="fictional-real-signin-btn">Sign in with my administrator account</Btn></div>}
    <p className="p-6 text-sm text-[#991b1b]" data-testid="replay-not-allowed">{fict ? "The independent fictional test route needs a genuine administrator sign-in; preview auto-login is not accepted here. Sign out of the preview (You tab) and sign in with your own administrator account." : "Historical replay is only available to administrators."}</p></div>);
  if (!o) return <Spinner />;
  return (
    <div className="max-w-[900px] mx-auto pb-safe" data-testid="replay-page">
      <PageHeader title={fict ? "Independent fictional test" : "Historical replay"} subtitle={`Isolated database ${o.database}. Nothing notifies anyone or reaches external systems. AI routing: ${o.routing}.`} />
      <ModeSwitch />
      {fict ? <Declaration o={o} reload={reload} /> : <Checkpoint />}
      <Section title={fict ? "View the fictional test yard" : "View the replayed yard"}><Card className="space-y-2 text-sm">
        <p>Opens Chats, Dailies, Horses, Accounts and Ask YardApp on this isolated database, read-only. Go to the replayed date in Dailies. Needs a real sign-in.</p>
        <Btn onClick={() => setReplayView(!viewingReplay())} data-testid="replay-view-btn">{viewingReplay() ? "Back to the demo yard" : "View replayed data"}</Btn></Card></Section>
      <Setup o={o} reload={reload} />
      <Plan o={o} reload={reload} />
      <Section title="3 · Runs and results">{o.runs.length ? o.runs.map((r) => <Run key={r.id} id={r.id} reload={reload} />) : <p className="text-sm text-[#6b7280] px-1">No runs yet.</p>}</Section>
      <Section title="Reset the replay"><Card className="space-y-2"><p className="text-sm">Removes every replayed record. Imports and the reference pack are kept, so the same period can be replayed again.</p>
        <input className={inputCls} placeholder="Type RESET REPLAY" value={confirm} onChange={(e) => setConfirm(e.target.value)} data-testid="replay-reset-confirm" />
        <Btn variant="danger" disabled={confirm !== "RESET REPLAY"} onClick={async () => { await call(() => api.post("/admin/replay/reset", { confirm }), "Replay reset"); setConfirm(""); reload(); }} data-testid="replay-reset-btn">Reset replay</Btn></Card></Section>
      <Purge reload={reload} />
    </div>
  );
}
