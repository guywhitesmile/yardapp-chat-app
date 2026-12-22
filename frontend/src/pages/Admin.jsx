import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { toast } from "sonner";
import { api, errMsg, useFetch, fmtDT } from "@/lib/api";
import { PageHeader, Spinner, Section, Btn, Card, inputCls } from "@/components/Shell";

function Groups({ u }) {
  const { data, reload } = useFetch("/admin/channels");
  if (!data) return <Spinner />;
  const toggle = async (c, on) => {
    try { await api.post(`/channels/${c.id}/members`, on ? { add: [u.user_id] } : { remove: [u.user_id] }); toast.success(on ? `Added to ${c.name}` : `Removed from ${c.name}`); reload(); } catch (e) { toast.error(errMsg(e)); }
  };
  return (<div className="w-full flex flex-wrap gap-x-4 gap-y-1 pl-1 pb-1" data-testid={`user-groups-${u.user_id}`}>{data.map((c) => (
    <label key={c.id} className="text-xs flex gap-1 items-center"><input type="checkbox" checked={c.member_ids.includes(u.user_id)} onChange={(e) => toggle(c, e.target.checked)} data-testid={`user-group-${u.user_id}-${c.id}`} />{c.name}</label>))}</div>);
}

function Users() {
  const { data, reload } = useFetch("/users");
  const focus = useSearchParams()[0].get("user");  // opened from a "waiting for approval" notification
  const [open, setOpen] = useState(focus);
  useEffect(() => {
    if (data && focus) document.querySelector(`[data-testid="user-row-${focus}"]`)?.scrollIntoView({ block: "center" });
  }, [data, focus]);
  const set = async (u, body, path = "") => { try { path ? await api.patch(`/users/${u}/role`, body) : await api.patch(`/users/${u}`, body); toast.success("Saved"); reload(); } catch (e) { toast.error(errMsg(e)); } };
  if (!data) return <Spinner />;
  return (<Section title="People & roles">{data.users.map((u) => (
    <div key={u.user_id} className={`py-2 border-b text-sm flex flex-wrap items-center gap-2 ${u.user_id === focus ? "bg-[#e8efe9] -mx-2 px-2 rounded-lg ring-2 ring-[#1f3a2e]" : ""}`} data-testid={`user-row-${u.user_id}`}>
      <span className="flex-1 min-w-[160px]"><b>{u.name}</b> {u.demo && <span className="text-[10px] text-[#92400e]">DEMO</span>}<br /><span className="text-xs text-[#6b7280]">{[u.email, u.phone].filter(Boolean).join(" · ") || "no login"}</span></span>
      <select className={`${inputCls} w-44`} value={u.role} onChange={(e) => set(u.user_id, { role: e.target.value }, "role")} data-testid={`user-role-${u.user_id}`}>{data.roles.map((r) => <option key={r.key} value={r.key}>{r.label}</option>)}</select>
      <label className="text-xs flex gap-1"><input type="checkbox" checked={!!u.incident_access} onChange={(e) => set(u.user_id, { incident_access: e.target.checked })} />incidents</label>
      <Btn variant="ghost" onClick={() => setOpen(open === u.user_id ? null : u.user_id)} data-testid={`user-groups-btn-${u.user_id}`}>Groups</Btn>
      <Btn variant={u.active === false ? "primary" : "danger"} onClick={() => set(u.user_id, { active: u.active === false })} data-testid={`user-active-${u.user_id}`}>{u.active === false ? "Restore" : "Revoke"}</Btn>
      {open === u.user_id && <Groups u={u} />}
    </div>))}<p className="text-xs text-[#6b7280] mt-2">New sign-ups wait as “Awaiting approval” until given a role. Invite people from Manage → Users & Auth.</p></Section>);
}

function Health() {
  const { data, reload } = useFetch("/admin/health");
  if (!data) return <Spinner />;
  return (<Section title="Jobs & health" right={<Btn variant="ghost" onClick={reload}>Refresh</Btn>}><Card className="text-sm space-y-1" data-testid="health-card">
    <p>Jobs: {Object.entries(data.jobs).map(([k, v]) => `${k} ${v}`).join(" · ")}</p><p>Oldest overdue job: {fmtDT(data.oldest_due_job)}</p>
    <p>Outbox: {Object.entries(data.outbox).map(([k, v]) => `${k} ${v}`).join(" · ")}</p>
    <p>Push attempts: {Object.entries(data.notifications).map(([k, v]) => `${k.replace(/_/g, " ")} ${v}`).join(" · ")}</p>
    <p>Devices: {data.push_devices.active} active, {data.push_devices.revoked} revoked</p>
    <p>AI calls {data.ai.calls}, failures {data.ai.failures} ({data.ai.by_kind.map((k) => `${k._id} ${k.n}`).join(", ")}) · failed proposals {data.proposals_failed}</p>
    <p>Dead letters: {data.dead_letters.length}</p><p className="text-xs text-[#6b7280]">{data.backup}</p></Card></Section>);
}

function Reliability() {
  const { data, reload } = useFetch("/admin/reliability");
  if (!data) return <Spinner />;
  const checkNow = async () => { await api.post("/admin/reliability/check"); reload(); };
  return (<Section title="Reliability monitor" right={<Btn variant="ghost" onClick={checkNow} data-testid="reliability-check-now">Check now</Btn>}><Card className="text-sm space-y-1" data-testid="reliability-card">
    <p className="text-xs text-[#6b7280]">Checked every {data.interval_s}s. Last check: {fmtDT(data.last_check_at)}. Email alerts: {data.alert_email_set ? "on" : "off"}.</p>
    {data.checks.map((c) => <p key={c.key} data-testid={`reliability-check-${c.key}`} className={c.ok ? "" : "text-[#991b1b] font-medium"}>{c.ok ? "OK" : "PROBLEM"} · {c.label}: {c.detail}</p>)}
    <p className="pt-2 font-medium">Phones (last 24h)</p>
    {data.phones.length === 0 && <p className="text-xs text-[#6b7280]">No reports yet</p>}
    {data.phones.map((p) => <p key={p.device_id} className="text-xs" data-testid="reliability-phone">{p.user_name || "Unknown"}: {p.unsent} unsent{p.failed ? `, ${p.failed} refused` : ""} · seen {fmtDT(p.reported_at)}</p>)}
    <p className="pt-2 font-medium">Recent events</p>
    {data.events.map((e) => <p key={e.id} className="text-xs" data-testid="reliability-event">{fmtDT(e.at)} · {e.type} · {e.detail}</p>)}
  </Card></Section>);
}

function Processing() {
  const { data, reload } = useFetch("/admin/processing");
  if (!data) return <Spinner />;
  const last = data.recovery_runs[0];
  return (<Section title="Message processing" right={<Btn variant="ghost" onClick={reload}>Refresh</Btn>}><Card className="text-sm space-y-1" data-testid="processing-card">
    <p>{Object.entries(data.counts).map(([k, v]) => `${k.replace(/_/g, " ")} ${v}`).join(" · ")} · {data.workers} workers</p>
    <p className="flex items-center gap-2" data-testid="ai-switch-row">AI reading of normal messages: <b data-testid="ai-switch-state">{data.ai_enabled ? "On" : "Off (messages stay queued)"}</b>
      <button type="button" className="underline" data-testid="ai-switch-btn" onClick={async () => { await api.post("/admin/processing/switch", { enabled: !data.ai_enabled }); reload(); }}>{data.ai_enabled ? "Turn off" : "Turn on"}</button></p>
    <p data-testid="processing-recovery">Missing-job scan every {Math.round(data.recovery_interval_s / 60)} min, any age. Last: {last ? `${fmtDT(last.finished_at)} — ${last.created} created, ${last.remaining} remaining` : "not yet"}</p>
    {data.identity_fallback_jobs > 0 && <p className="text-[#B45309]">{data.identity_fallback_jobs} job(s) processed with the author's current role (original not recorded)</p>}
    {data.failed.map((j) => <p key={j.id} className="text-xs text-[#991b1b]" data-testid={`failed-job-${j.id}`}>{fmtDT(j.finished_at)} · {j.error} <button className="underline" onClick={async () => { await api.post(`/admin/processing/${j.id}/retry`); reload(); }}>retry</button></p>)}
  </Card></Section>);
}

function Config() {
  const { data, reload } = useFetch("/admin/config");
  const [edit, setEdit] = useState({});
  if (!data) return <Spinner />;
  return (<Section title="Configuration">{Object.entries(data).map(([k, v]) => (
    <div key={k} className="mb-3"><p className="text-xs font-bold">{k}</p>
      <textarea className="w-full rounded-xl border p-2 font-mono text-xs" rows={4} defaultValue={JSON.stringify(v, null, 1)} onChange={(e) => setEdit({ ...edit, [k]: e.target.value })} data-testid={`config-${k}`} />
      {edit[k] && <Btn variant="ghost" onClick={async () => { try { await api.put(`/admin/config/${k}`, JSON.parse(edit[k])); toast.success("Saved"); reload(); } catch (e) { toast.error(errMsg(e)); } }}>Save {k}</Btn>}</div>))}</Section>);
}

function Audit() {
  const { data } = useFetch("/admin/audit");
  return (<Section title="Audit log (latest 300)"><div className="text-xs space-y-0.5 max-h-96 overflow-auto">{(data || []).map((a) => <p key={a.id}>{fmtDT(a.at)} · {a.actor.slice(0, 14)} · {a.action} · {a.entity} {a.entity_id.slice(0, 8)}</p>)}</div></Section>);
}

function Hri() {
  const { data, reload } = useFetch("/admin/hri");
  if (!data) return <Spinner />;
  const s = data.settings || {};
  const set = async (k, v) => { try { await api.post("/admin/hri/settings", { [k]: v }); reload(); } catch (e) { toast.error(errMsg(e)); } };
  const sync = async () => { try { await api.post("/admin/hri/sync"); toast.success("HRI sync started (read-only)"); setTimeout(reload, 4000); } catch (e) { toast.error(errMsg(e)); } };
  const Toggle = ({ k, label }) => (
    <label className="flex items-center justify-between gap-3 py-1"><span>{label}</span>
      <input type="checkbox" checked={!!s[k]} onChange={(e) => set(k, e.target.checked)} className="h-5 w-5 accent-[#0D4B1F]" data-testid={`hri-toggle-${k}`} /></label>
  );
  return (<Section title="HRI horses in care (read-only)" right={<Btn variant="ghost" onClick={reload}>Refresh</Btn>}><Card className="text-sm space-y-2" data-testid="hri-card">
    <p>Login details: {data.credentials ? "saved securely" : "not set"} · Connection: {s.hri_connection || "never connected"} · Last success: {s.last_success_at ? fmtDT(s.last_success_at) : "never"}</p>
    {s.last_status === "failed" && <p className="text-[#991b1b]" data-testid="hri-last-error">Last sync failed: {s.last_error}</p>}
    <Toggle k="hri_authorised" label="HRI access authorised" />
    <Toggle k="auto_sync_enabled" label="Daily automatic sync at 05:15 (Dublin)" />
    <Btn onClick={sync} disabled={data.running || !s.hri_authorised} data-testid="hri-sync-now">{data.running ? "Sync running…" : "Sync with HRI now"}</Btn>
    <div className="text-xs text-[#696774] space-y-0.5">{data.runs.map((r) => <p key={r.id}>{fmtDT(r.started_at)} · {r.trigger} · {r.status}{r.summary ? ` · ${r.summary.total} horses (${r.summary.active} racing active, ${r.summary.added_to_register} added, ${r.summary.marked_departed} departed)` : r.message ? ` · ${r.message}` : ""}</p>)}</div>
  </Card></Section>);
}

function Wiw() {
  const { data, reload } = useFetch("/admin/wheniwork");
  const [busy, setBusy] = useState(false);
  const sync = async () => { setBusy(true); try { const r = (await api.post("/admin/wheniwork/sync")).data; r.error ? toast.error(r.error) : toast.success(`${r.count} active staff synced`); reload(); } catch (e) { toast.error(errMsg(e)); } setBusy(false); };
  if (!data) return <Spinner />;
  return (<Section title="When I Work staff (read-only)"><Card className="text-sm space-y-2" data-testid="wiw-card">
    <p>Active staff are pulled from When I Work every morning at 05:30 so they can be picked in Going Racing, even without a YardApp login. Staff with a YardApp login (same email or phone) are matched to it.</p>
    <p data-testid="wiw-status">{data.last_success_at ? `Last sync ${fmtDT(data.last_success_at)} · ${data.count} active · ${data.linked} with a YardApp login` : "Not synced yet"}</p>
    {data.error && <p className="text-[#B42318]" data-testid="wiw-error">Last attempt failed: {data.error}</p>}
    <Btn onClick={sync} disabled={busy || !data.configured} data-testid="wiw-sync-now">{busy ? "Syncing…" : "Sync staff now"}</Btn>
  </Card></Section>);
}

export default function Admin() {
  const [tab, setTab] = useState("users");
  const [confirm, setConfirm] = useState("");
  return (
    <div className="max-w-[900px] mx-auto pb-safe" data-testid="admin-page">
      <PageHeader title="Administration" subtitle="Technical admin rights do not include owner rates or confidential incidents." />
      <div className="flex gap-2 px-4 pt-3 overflow-x-auto ya-scroll">{["users", "hri", "staff", "health", "config", "audit", "demo"].map((k) => <Btn key={k} variant={tab === k ? "primary" : "ghost"} onClick={() => setTab(k)} data-testid={`admin-tab-${k}`}>{k}</Btn>)}</div>
      {tab === "users" && <Users />}{tab === "hri" && <Hri />}{tab === "staff" && <Wiw />}{tab === "health" && <><Reliability /><Health /><Processing /></>}{tab === "config" && <Config />}{tab === "audit" && <Audit />}
      {tab === "demo" && <Section title="Reset synthetic demo dataset"><Card className="space-y-2"><p className="text-sm">Deletes all operational demo records and recreates the fictional dataset. Your own account is kept.</p>
        <input className={inputCls} placeholder="Type RESET DEMO DATA" value={confirm} onChange={(e) => setConfirm(e.target.value)} data-testid="demo-reset-confirm" />
        <Btn variant="danger" disabled={confirm !== "RESET DEMO DATA"} onClick={async () => { try { await api.post("/admin/demo-reset", { confirm }); toast.success("Demo data reset"); } catch (e) { toast.error(errMsg(e)); } }} data-testid="demo-reset-btn">Reset</Btn></Card></Section>}
    </div>
  );
}
