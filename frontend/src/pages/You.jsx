import { useState } from "react";
import { Link } from "react-router-dom";
import { useClerk } from "@clerk/react";
import { Pill, Scissors, Trophy, Truck, ShieldAlert, Receipt, FileInput, Settings, Upload, Bell, LogOut, ChevronRight, History, CalendarDays, Stethoscope, Bus } from "lucide-react";
import { toast } from "sonner";
import { api, errMsg, useFetch, fmtDT } from "@/lib/api";
import { signOutDevice } from "@/lib/reliability";
import { Section, Btn, Badge, Card } from "@/components/Shell";
import { useMe, can } from "@/App";

const MODULES = [
  { to: "/treatments", label: "Treatments, monitoring & vet", icon: Pill, perm: null },
  { to: "/services", label: "Clipping, farrier & chiropractor", icon: Scissors, perm: null },
  { to: "/racing", label: "Racing, gallops & entries", icon: Trophy, perm: "racing.read" },
  { to: "/travel", label: "Travel & movements", icon: Truck, perm: null },
  { to: "/incidents", label: "Health & safety incidents", icon: ShieldAlert, perm: "incidents.report" },
  { to: "/accounts/day", label: "Accounts", icon: CalendarDays, perm: "accounts.daily" },
  { to: "/portal/vet", label: "Vet Dailies (vet portal)", icon: Stethoscope, perm: "portal.vet" },
  { to: "/portal/transport", label: "Transport Dailies (drivers)", icon: Bus, perm: "portal.transport" },
  { to: "/accounts", label: "Accounts & billing", icon: Receipt, perm: "accounts.view" },
  { to: "/invoices", label: "Invoice inbox", icon: FileInput, perm: "accounts.view" },
  { to: "/imports", label: "Roster import (CSV)", icon: Upload, perm: "import.roster" },
  { to: "/admin", label: "Administration", icon: Settings, perm: "users.manage" },
  { to: "/replay", label: "Historical replay", icon: History, perm: "users.manage" },
];

const b64 = (s) => { const p = "=".repeat((4 - (s.length % 4)) % 4); const r = atob((s + p).replace(/-/g, "+").replace(/_/g, "/")); return Uint8Array.from([...r].map((c) => c.charCodeAt(0))); };

function Push() {
  const [state, setState] = useState(typeof Notification !== "undefined" ? Notification.permission : "unsupported");
  const devices = useFetch("/push/devices");
  const enable = async () => {
    try {
      if (!("serviceWorker" in navigator) || !("PushManager" in window)) { setState("unsupported"); return toast.error("Push not supported here. On iPhone: Share → Add to Home Screen, then open YardApp from the icon."); }
      const p = await Notification.requestPermission(); setState(p);
      if (p !== "granted") return toast.warning("Notifications blocked — you'll still see the in-app inbox and medication alerts.");
      const reg = await navigator.serviceWorker.ready;
      const key = (await api.get("/push/public-key")).data.key;
      const sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: b64(key) });
      await api.post("/push/subscribe", { subscription: sub.toJSON(), device_label: navigator.userAgent.slice(0, 60) });
      toast.success("This device is subscribed"); devices.reload();
    } catch (e) { toast.error(errMsg(e)); }
  };
  return (
    <Card className="space-y-2" data-testid="push-card">
      <div className="flex items-center gap-2"><Bell className="h-5 w-5" /><b className="flex-1">Push notifications</b><Badge status={state === "granted" ? "confirmed" : state === "denied" ? "blocked" : "pending"}>{state}</Badge></div>
      <p className="text-xs text-[#6b7280]">Lock-screen shows no horse or medical details by default. Delivery is only shown as "provider accepted" — not as read.</p>
      <div className="flex gap-2"><Btn onClick={enable} data-testid="push-enable-btn">Enable on this device</Btn><Btn variant="ghost" onClick={() => api.post("/push/test").then(() => toast.success("Test queued"))} data-testid="push-test-btn">Send test</Btn></div>
      <p className="text-xs">{(devices.data || []).filter((d) => d.status === "active").length} active device(s)</p>
    </Card>
  );
}

export default function You() {
  const me = useMe();
  const { signOut } = useClerk();
  const inbox = useFetch("/notifications");
  return (
    <div className="max-w-[720px] mx-auto pb-safe" data-testid="you-page">
      <div className="px-4 pt-6"><h1 className="text-4xl font-extrabold tracking-tight">You</h1>
        <p className="mt-1 text-sm" data-testid="you-identity"><b>{me.name}</b> · {me.role_label}</p>
        <p className="text-xs text-[#92400e] mt-1">Demonstration environment — all horses, staff, charges and trips are fictional.</p>
        {me.view_as_roles?.length > 0 && <label className="mt-3 flex items-center gap-2 rounded-2xl border-2 border-[#0a3b1e] px-3 py-2" data-testid="view-as">
          <span className="text-sm font-semibold text-[#0a3b1e] whitespace-nowrap">View app as</span>
          <select className="flex-1 min-w-0 bg-transparent text-sm font-medium" value={me.role} data-testid="view-as-select"
            onChange={(e) => api.post("/preview-role", { role: e.target.value }).then(() => window.location.reload())}>
            {me.view_as_roles.map((r) => <option key={r.role} value={r.role}>{r.label}{r.role === "trainer" ? " (Henry)" : ""}</option>)}
          </select></label>}</div>
      <Section title="Modules">
        <div className="rounded-2xl border divide-y">
          {MODULES.filter((m) => !m.perm || can(me, m.perm)).map((m) => { const I = m.icon; return (
            <Link key={m.to} to={m.to} className="flex items-center gap-3 px-4 py-3.5 hover:bg-[#fafafa]" data-testid={`module-link-${m.to.slice(1)}`}>
              <I className="h-5 w-5 text-[#1f8a44]" /><span className="flex-1 font-medium">{m.label}</span><ChevronRight className="h-4 w-4 text-[#9ca3af]" /></Link>); })}
        </div>
      </Section>
      <Section title="Notifications"><Push /></Section>
      <Section title={`Inbox (${inbox.data?.unread || 0} unread)`} right={<button className="text-xs text-[#146c36]" onClick={() => api.post("/notifications/read-all").then(inbox.reload)} data-testid="inbox-mark-all-read">Mark all read</button>}>
        <div data-testid="notification-inbox">{(inbox.data?.items || []).slice(0, 25).map((n) => (
          <Link key={n.id} to={n.link} onClick={() => api.post(`/notifications/${n.id}/opened`)} className={`block py-2 border-b border-[#f1f1f1] ${n.read_at ? "" : "font-semibold"}`}>
            <p className="text-sm">{n.title} — {n.body}</p>
            <p className="text-[11px] text-[#6b7280] font-normal">{fmtDT(n.created_at)} · push {n.push_status}{n.opened_at ? " · opened" : ""}</p></Link>))}
          {!inbox.data?.items?.length && <p className="text-sm text-[#6b7280]">No notifications.</p>}</div>
      </Section>
      <Section title="Install">
        <p className="text-sm text-[#374151]">iPhone: Safari → Share → Add to Home Screen. Android: Chrome menu → Install app. Push on iPhone works only from the installed app.</p>
      </Section>
      <div className="px-4 py-4"><Btn variant="danger" onClick={() => signOutDevice(signOut, "Sign out of YardApp on this device? You'll need your email and password to get back in.")} data-testid="signout-btn"><LogOut className="h-4 w-4" />Sign out & clear this device</Btn></div>
    </div>
  );
}
