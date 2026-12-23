import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { toast } from "sonner";
import { api, errMsg, useFetch, fmtDT } from "@/lib/api";
import { PageHeader, Spinner, Section, Btn, Card, inputCls } from "@/components/Shell";
import { useMe, can } from "@/App";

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
  const chans = useFetch("/admin/channels").data || [];
  const focus = useSearchParams()[0].get("user");  // opened from a "waiting for approval" notification
  const [open, setOpen] = useState(focus);
  const [show, setShow] = useState("all");
  const [sel, setSel] = useState([]);
  const [bulk, setBulk] = useState({ role: "yard_staff", add_channels: [] });
  useEffect(() => {
    if (data && focus) document.querySelector(`[data-testid="user-row-${focus}"]`)?.scrollIntoView({ block: "center" });
  }, [data, focus]);
  const set = async (u, body, path = "") => { try { path ? await api.patch(`/users/${u}/role`, body) : await api.patch(`/users/${u}`, body); toast.success("Saved"); reload(); } catch (e) { toast.error(errMsg(e)); } };
  if (!data) return <Spinner />;
  const st = (u) => (u.active === false ? "revoked" : u.role === "pending" ? "pending" : "active");
  const people = data.users.filter((u) => show === "all" || st(u) === show);
  const runBulk = async () => {
    try { const r = (await api.post("/users/bulk", { user_ids: sel, ...bulk })).data; toast.success(`${r.done.length} updated${r.refused.length ? `, ${r.refused.length} refused: ${r.refused[0].reason}` : ""}`); setSel([]); reload(); } catch (e) { toast.error(errMsg(e)); }
  };
  const STATUS = { pending: ["Awaiting approval", "bg-[#FFF7ED] text-[#9A3412]"], active: ["Active", "bg-[#E7F6EC] text-[#166534]"], revoked: ["Revoked", "bg-[#FEF2F2] text-[#B91C1C]"] };
  return (<Section title="Personnel">
    <div className="flex gap-2 flex-wrap mb-2">{[["all", "Everyone"], ["pending", "Awaiting approval"], ["active", "Active"], ["revoked", "Revoked"]].map(([k, l]) => (
      <Btn key={k} variant={show === k ? "primary" : "ghost"} onClick={() => { setShow(k); setSel([]); }} data-testid={`people-filter-${k}`}>{l} ({k === "all" ? data.users.length : data.users.filter((u) => st(u) === k).length})</Btn>))}</div>
    {sel.length > 0 && <Card className="mb-2 space-y-2" data-testid="bulk-bar">
      <b className="text-sm">{sel.length} selected — approve / assign role</b>
      <select className={inputCls} value={bulk.role} onChange={(e) => setBulk({ ...bulk, role: e.target.value })} data-testid="bulk-role">{data.roles.filter((r) => r.key !== "pending").map((r) => <option key={r.key} value={r.key}>{r.label}</option>)}</select>
      <div className="flex flex-wrap gap-x-4 gap-y-1">{chans.map((c) => <label key={c.id} className="text-xs flex gap-1 items-center"><input type="checkbox" checked={bulk.add_channels.includes(c.id)}
        onChange={(e) => setBulk({ ...bulk, add_channels: e.target.checked ? [...bulk.add_channels, c.id] : bulk.add_channels.filter((x) => x !== c.id) })} data-testid={`bulk-group-${c.id}`} />{c.name}</label>)}</div>
      <Btn onClick={runBulk} data-testid="bulk-apply">Apply to {sel.length}</Btn>
    </Card>}
    {people.map((u) => (
    <div key={u.user_id} className={`py-2 border-b text-sm flex flex-wrap items-center gap-2 ${u.user_id === focus ? "bg-[#e8efe9] -mx-2 px-2 rounded-lg ring-2 ring-[#1f3a2e]" : ""}`} data-testid={`user-row-${u.user_id}`}>
      <input type="checkbox" checked={sel.includes(u.user_id)} onChange={(e) => setSel(e.target.checked ? [...sel, u.user_id] : sel.filter((x) => x !== u.user_id))} data-testid={`user-select-${u.user_id}`} />
      <span className="flex-1 min-w-[160px]"><b>{u.name}</b> {u.demo && <span className="text-[10px] text-[#92400e]">DEMO</span>}
        <span className={`ml-1 text-[10.5px] font-semibold px-1.5 py-0.5 rounded-full ${STATUS[st(u)][1]}`} data-testid={`user-status-${u.user_id}`}>{STATUS[st(u)][0]}</span><br />
        <span className="text-xs text-[#6b7280]">{[u.phone, u.email].filter(Boolean).join(" · ") || "no login"}{u.created_at ? ` · registered ${fmtDT(u.created_at)}` : ""}</span></span>
      <select className={`${inputCls} w-44`} value={u.role} onChange={(e) => set(u.user_id, { role: e.target.value }, "role")} data-testid={`user-role-${u.user_id}`}>{data.roles.map((r) => <option key={r.key} value={r.key}>{r.label}</option>)}</select>
      <label className="text-xs flex gap-1"><input type="checkbox" checked={!!u.incident_access} onChange={(e) => set(u.user_id, { incident_access: e.target.checked })} />incidents</label>
      <Btn variant="ghost" onClick={() => setOpen(open === u.user_id ? null : u.user_id)} data-testid={`user-groups-btn-${u.user_id}`}>Groups & roles</Btn>
      <Btn variant={u.active === false ? "primary" : "danger"} onClick={() => set(u.user_id, { active: u.active === false })} data-testid={`user-active-${u.user_id}`}>{u.active === false ? "Restore" : "Revoke"}</Btn>
      {open === u.user_id && <><Groups u={u} />
        <div className="w-full flex flex-wrap gap-x-4 gap-y-1 pl-1 pb-1" data-testid={`user-extra-${u.user_id}`}><span className="text-xs font-semibold">Also:</span>{data.roles.filter((r) => !["pending", u.role].includes(r.key)).map((r) => (
          <label key={r.key} className="text-xs flex gap-1 items-center"><input type="checkbox" checked={(u.extra_roles || []).includes(r.key)}
            onChange={(e) => set(u.user_id, { role: u.role, extra_roles: e.target.checked ? [...(u.extra_roles || []), r.key] : (u.extra_roles || []).filter((x) => x !== r.key) }, "role")} data-testid={`user-extra-${u.user_id}-${r.key}`} />{r.label}</label>))}</div></>}
    </div>))}<p className="text-xs text-[#6b7280] mt-2">New staff register with their mobile number and full name, then wait here as “Awaiting approval” until given a role and chat groups.</p></Section>);
}

function RoleMatrix() {
  const { data, reload } = useFetch("/admin/role-matrix");
  const [grid, setGrid] = useState(null);
  useEffect(() => { if (data) setGrid(data.grid); }, [data]);
  if (!data || !grid) return <Spinner />;
  const locked = (p, r) => data.locked.some(([lp, lr]) => lp === p && lr === r) || (p === "system.admin");
  const flip = (p, r) => setGrid({ ...grid, [p]: grid[p].includes(r) ? grid[p].filter((x) => x !== r) : [...grid[p], r] });
  const save = async () => { try { await api.put("/admin/role-matrix", { grid }); toast.success("Role permissions saved — everyone with these roles is updated"); reload(); } catch (e) { toast.error(errMsg(e)); } };
  return (<Section title="Role permissions">
    <div className="overflow-auto ya-scroll max-h-[70vh] border rounded-lg" data-testid="role-matrix">
      <table className="text-[11.5px] border-collapse"><thead><tr><th className="sticky left-0 top-0 z-20 bg-white p-1.5 text-left">Role</th>
        {data.perms.map((p) => <th key={p.key} className="sticky top-0 z-10 bg-white p-1 font-medium align-bottom"><span className="block w-[74px] leading-tight">{p.label}</span></th>)}</tr></thead>
        <tbody>{data.roles.map((r) => (<tr key={r.key} className="border-t"><th className="sticky left-0 bg-white p-1.5 text-left whitespace-nowrap font-semibold">{r.label}</th>
          {data.perms.map((p) => <td key={p.key} className="text-center p-1"><input type="checkbox" disabled={!data.editable || locked(p.key, r.key)} checked={grid[p.key].includes(r.key)}
            onChange={() => flip(p.key, r.key)} data-testid={`matrix-${r.key}-${p.key}`} /></td>)}</tr>))}</tbody></table>
    </div>
    {data.editable && <div className="flex gap-2 mt-2"><Btn onClick={save} data-testid="matrix-save">Save</Btn><Btn variant="ghost" onClick={() => setGrid(data.grid)} data-testid="matrix-reset">Undo changes</Btn></div>}
    <p className="text-xs text-[#6b7280] mt-2">Changes apply to everyone holding the role. Chat-group membership and confidential chats are controlled separately. System administration and personnel access for the trainer and administrators can't be removed.</p>
  </Section>);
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

// supervised AI review: on/off, spending limits, review times, usage and recent runs (paid processing only within the limits)
function AiReview() {
  const { data, reload } = useFetch("/admin/intelligence");
  const [f, setF] = useState(null);
  useEffect(() => { if (data && !f) setF({ ...data.settings, times: (data.settings.review_times || []).join(", ") }); }, [data, f]);
  if (!data || !f) return <Spinner />;
  const save = async (over = {}) => {
    const body = { ...f, ...over, review_times: (over.times ?? f.times).split(/[,\s]+/).filter(Boolean), daily_cap_usd: Number(f.daily_cap_usd), monthly_cap_usd: Number(f.monthly_cap_usd) };
    delete body.times;
    try { const r = await api.put("/admin/intelligence", body); setF({ ...r.data, times: r.data.review_times.join(", ") }); toast.success("Saved"); reload(); } catch (e) { toast.error(errMsg(e)); }
  };
  const run = async () => { if (!window.confirm("Run a paid AI review of the latest chats now?")) return; try { const r = await api.post("/admin/intelligence/run"); toast.success(`Review: ${r.data.status}`); reload(); } catch (e) { toast.error(errMsg(e)); } };
  const sp = data.spend || {};
  const field = (k, label, extra = {}) => <label className="block text-[13px] text-[#56625a]">{label}<input className={inputCls} value={f[k] ?? ""} onChange={(e) => setF({ ...f, [k]: e.target.value })} data-testid={`ai-${k}`} {...extra} /></label>;
  return (
    <Section title="AI review (secondary safety net)">
      <Card className="space-y-3 p-4" data-testid="ai-review-card">
        <p className="text-[13px] text-[#56625a]">Reads ordinary, non-confidential chats against the records and lists possible gaps in each day's Requires attention. It never confirms, completes, cancels or charges anything.</p>
        <p className="flex items-center justify-between text-[15px]"><span>Paid review ({f.model})</span>
          <Btn variant={f.enabled ? "primary" : "outline"} onClick={() => window.confirm(f.enabled ? "Turn the AI review off? No chats will be reviewed until it is turned back on." : "Turn the paid AI review on? Ordinary chats will be sent to Anthropic within your spending limits.") && save({ enabled: !f.enabled, provider: f.enabled ? f.provider : "anthropic" })} data-testid="ai-enabled-toggle">{f.enabled ? "On" : "Off"}</Btn></p>
        <div className="grid grid-cols-2 gap-3">{field("daily_cap_usd", "Daily limit (USD)", { inputMode: "decimal" })}{field("monthly_cap_usd", "Monthly limit (USD)", { inputMode: "decimal" })}</div>
        {field("times", "Review times, Dublin (e.g. 16:30, 21:30)")}
        <div className="flex gap-2"><Btn variant="outline" onClick={() => save()} data-testid="ai-save">Save</Btn><Btn variant="outline" onClick={run} disabled={!f.enabled} data-testid="ai-run-now">Run review now</Btn></div>
        <p className="text-[13px] text-[#56625a]" data-testid="ai-spend">Spent today ${Number(sp.day_usd || 0).toFixed(2)} of ${Number(data.settings.daily_cap_usd || 0).toFixed(2)} (${Math.max(0, Number(data.settings.daily_cap_usd || 0) - (sp.day_usd || 0)).toFixed(2)} left) · this month ${Number(sp.month_usd || 0).toFixed(2)} of ${Number(data.settings.monthly_cap_usd || 0).toFixed(2)} (${Math.max(0, Number(data.settings.monthly_cap_usd || 0) - (sp.month_usd || 0)).toFixed(2)} left) · key {data.anthropic_key_configured ? "set" : "missing"} · {data.open} open findings · {(data.runs || []).reduce((a, r) => a + (r.messages || 0), 0)} messages read in the last {(data.runs || []).length} reviews</p>
        <div className="text-[13px] space-y-1" data-testid="ai-runs">{(data.runs || []).slice(0, 5).map((r) => <p key={r.id || r.at}>{fmtDT(r.at)} · <b>{r.status}</b>{r.messages != null ? ` · ${r.messages} message${r.messages === 1 ? "" : "s"} read` : ""}{r.kept != null ? ` · ${r.kept} new, ${r.already_recorded || 0} already recorded` : ""}{r.detail ? ` · ${r.detail}` : ""}</p>)}</div>
      </Card>
    </Section>
  );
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
    <p className="flex items-center justify-between gap-3 py-1" data-testid="hri-auto-sync-status"><span>Daily automatic sync at 05:15 (Dublin)</span><span className="font-medium text-[#0D4B1F]">Always on</span></p>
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
  const me = useMe();
  const sys = can(me, "system.admin");
  const [tab, setTab] = useState("users");
  const [confirm, setConfirm] = useState("");
  return (
    <div className="max-w-[900px] mx-auto pb-safe" data-testid="admin-page">
      <PageHeader title="Administration" subtitle="Technical admin rights do not include owner rates or confidential incidents." />
      <div className="flex gap-2 px-4 pt-3 overflow-x-auto ya-scroll">{["users", "roles", ...(sys ? ["hri", "staff", "ai", "health", "config", "audit", "demo"] : [])].map((k) => <Btn key={k} variant={tab === k ? "primary" : "ghost"} onClick={() => setTab(k)} data-testid={`admin-tab-${k}`}>{k}</Btn>)}</div>
      {tab === "users" && <Users />}{tab === "roles" && <RoleMatrix />}{tab === "hri" && <Hri />}{tab === "staff" && <Wiw />}{tab === "ai" && <AiReview />}{tab === "health" && <><Reliability /><Health /><Processing /></>}{tab === "config" && <Config />}{tab === "audit" && <Audit />}
      {tab === "demo" && <Section title="Reset synthetic demo dataset"><Card className="space-y-2"><p className="text-sm">Deletes all operational demo records and recreates the fictional dataset. Your own account is kept.</p>
        <input className={inputCls} placeholder="Type RESET DEMO DATA" value={confirm} onChange={(e) => setConfirm(e.target.value)} data-testid="demo-reset-confirm" />
        <Btn variant="danger" disabled={confirm !== "RESET DEMO DATA"} onClick={async () => { try { await api.post("/admin/demo-reset", { confirm }); toast.success("Demo data reset"); } catch (e) { toast.error(errMsg(e)); } }} data-testid="demo-reset-btn">Reset</Btn></Card></Section>}
    </div>
  );
}
