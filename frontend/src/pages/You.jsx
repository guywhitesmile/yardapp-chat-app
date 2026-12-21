import { useState } from "react";
import { Link } from "react-router-dom";
import { useClerk } from "@clerk/react";
import { Pill, Scissors, Trophy, Truck, ShieldAlert, Receipt, FileInput, Settings, Upload, Bell, LogOut, ChevronRight, History, CalendarDays, Stethoscope, Bus, Smartphone, Hammer } from "lucide-react";
import { toast } from "sonner";
import { api, errMsg, useFetch, fmtDT } from "@/lib/api";
import { signOutDevice } from "@/lib/reliability";
import { Badge } from "@/components/Shell";
import { useMe, can } from "@/App";

const GROUPS = [
  ["Yard", [
    { to: "/treatments", label: "Treatments, monitoring & vet", icon: Pill, perm: null },
    { to: "/services", label: "Clipping, farrier & chiropractor", icon: Scissors, perm: null },
    { to: "/racing", label: "Racing, gallops & entries", icon: Trophy, perm: "racing.read" },
    { to: "/travel", label: "Travel & movements", icon: Truck, perm: null },
    { to: "/incidents", label: "Health & safety incidents", icon: ShieldAlert, perm: "incidents.report" },
  ]],
  ["Accounts", [
    { to: "/accounts/day", label: "Accounts", icon: CalendarDays, perm: "accounts.daily" },
    { to: "/accounts", label: "Accounts & billing (retired — history only)", icon: Receipt, perm: "accounts.manage" },
    { to: "/invoices", label: "Invoice inbox", icon: FileInput, perm: "accounts.view" },
  ]],
  ["Portals", [
    { to: "/portal/vet", label: "Vet Dailies (vet portal)", icon: Stethoscope, perm: "portal.vet" },
    { to: "/portal/farrier", label: "Farrier Dailies (farrier portal)", icon: Hammer, perm: "portal.farrier" },
    { to: "/portal/clipping", label: "Clipping Dailies (clipper portal)", icon: Scissors, perm: "portal.clipping" },
    { to: "/portal/transport", label: "Transport Dailies (drivers)", icon: Bus, perm: "portal.transport" },
  ]],
  ["Administration", [
    { to: "/imports", label: "Roster import (CSV)", icon: Upload, perm: "import.roster" },
    { to: "/admin", label: "Administration", icon: Settings, perm: "users.manage" },
    { to: "/replay", label: "Historical replay", icon: History, perm: "users.manage" },
  ]],
];

const b64 = (s) => { const p = "=".repeat((4 - (s.length % 4)) % 4); const r = atob((s + p).replace(/-/g, "+").replace(/_/g, "/")); return Uint8Array.from([...r].map((c) => c.charCodeAt(0))); };

const Head = ({ children, right }) => <div className="flex items-center justify-between px-5 mt-6 mb-2"><p className="text-[13px] font-bold text-[#56625a] tracking-[0.06em] uppercase">{children}</p>{right}</div>;
const Card = ({ children, testid, className = "" }) => <div className={`mx-4 rounded-[16px] bg-white border border-[#e7e8e1] overflow-hidden ${className}`} data-testid={testid}>{children}</div>;

function Row({ m, last }) {
  const I = m.icon;
  return (
    <Link to={m.to} className="flex items-center gap-3 pl-4 active:bg-[#eef1ea] transition-colors" data-testid={`module-link-${m.to.slice(1)}`}>
      <span className="h-10 w-10 rounded-full bg-[#e4eae0] text-[#1f3a2e] grid place-items-center shrink-0"><I className="h-5 w-5" /></span>
      <span className={`flex-1 min-w-0 py-[15px] pr-4 flex items-center gap-2 ${last ? "" : "border-b border-[#eef0ea]"}`}>
        <b className="flex-1 font-semibold text-[16px] text-[#18261e] truncate">{m.label}</b><ChevronRight className="h-5 w-5 text-[#8a948c] shrink-0" />
      </span>
    </Link>
  );
}

const pill = "h-10 px-4 rounded-[12px] text-[14px] font-semibold active:scale-[0.97] transition-transform";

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
    <Card testid="push-card" className="px-4 py-3.5 space-y-2.5">
      <div className="flex items-center gap-2"><Bell className="h-5 w-5 text-[#1f3a2e]" /><b className="flex-1 text-[16px]">Push notifications</b><Badge status={state === "granted" ? "confirmed" : state === "denied" ? "blocked" : "pending"}>{state}</Badge></div>
      <p className="text-[13px] text-[#6b746d]">Lock-screen shows no horse or medical details by default. Delivery is only shown as "provider accepted" — not as read.</p>
      <div className="flex gap-2">
        <button onClick={enable} className={`${pill} bg-[#1f3a2e] text-white`} data-testid="push-enable-btn">Enable on this device</button>
        <button onClick={() => api.post("/push/test").then(() => toast.success("Test queued"))} className={`${pill} bg-[#e4eae0] text-[#1f3a2e]`} data-testid="push-test-btn">Send test</button>
      </div>
      <p className="text-[12.5px] text-[#6b746d]">{(devices.data || []).filter((d) => d.status === "active").length} active device(s)</p>
    </Card>
  );
}

function Inbox() {
  const inbox = useFetch("/notifications");
  const items = (inbox.data?.items || []).slice(0, 25);
  return (<>
    <Head right={<button className="text-[13px] font-semibold text-[#1f3a2e]" onClick={() => api.post("/notifications/read-all").then(inbox.reload)} data-testid="inbox-mark-all-read">Mark all read</button>}>
      Inbox · {inbox.data?.unread || 0} unread</Head>
    <Card testid="notification-inbox">
      {items.map((n, i) => (
        <Link key={n.id} to={n.link} onClick={() => api.post(`/notifications/${n.id}/opened`)} className={`block px-4 py-2.5 active:bg-[#f4f6f1] ${i ? "border-t border-[#eef0ea]" : ""}`}>
          <p className={`text-[14.5px] text-[#18261e] ${n.read_at ? "" : "font-bold"}`}>{n.title} — {n.body}</p>
          <p className="text-[12px] text-[#8a948c]">{fmtDT(n.created_at)} · push {n.push_status}{n.opened_at ? " · opened" : ""}</p>
        </Link>))}
      {!items.length && <p className="px-4 py-4 text-[14px] text-[#8a948c]">No notifications.</p>}
    </Card>
  </>);
}

export default function You() {
  const me = useMe();
  const { signOut } = useClerk();
  return (
    <div className="max-w-[560px] mx-auto pb-32 bg-[#f8f7f2] min-h-[calc(100dvh-var(--sat))]" data-testid="you-page">
      <div className="sticky top-[var(--sat)] z-30 bg-[#1f3a2e] px-4 pt-3 pb-4 text-white" data-testid="you-header">
        <div className="flex items-center gap-2.5 min-w-0">
          <span className="h-10 w-10 rounded-[10px] bg-white flex items-center justify-center shrink-0"><img src="/img/hdeb-logo.png" alt="" className="h-7 w-auto" /></span>
          <span className="min-w-0 leading-tight"><span className="block text-[18px] font-bold tracking-[-0.3px]">YardApp</span><span className="block text-[11.5px] text-white/75 truncate">Henry de Bromhead Racing</span></span>
        </div>
        <h1 className="mt-3 text-[32px] leading-none font-extrabold tracking-tight">You</h1>
        <p className="mt-2 text-[14.5px] text-white/85" data-testid="you-identity"><b className="text-white">{me.name}</b> · {me.role_label}</p>
        {me.view_as_roles?.length > 0 && <label className="mt-3 flex items-center gap-2 rounded-[12px] bg-white/10 px-3 h-11" data-testid="view-as">
          <span className="text-[13.5px] font-semibold text-white/80 whitespace-nowrap">View app as</span>
          <select className="flex-1 min-w-0 bg-transparent text-[14.5px] font-semibold text-white [&>option]:text-[#18261e]" value={me.role} data-testid="view-as-select"
            onChange={(e) => api.post("/preview-role", { role: e.target.value }).then(() => window.location.reload())}>
            {me.view_as_roles.map((r) => <option key={r.role} value={r.role}>{r.label}{r.role === "trainer" ? " (Henry)" : ""}</option>)}
          </select></label>}
      </div>
      {GROUPS.map(([title, mods]) => {
        const list = mods.filter((m) => !m.perm || can(me, m.perm));
        if (!list.length) return null;
        return (<div key={title} data-testid={`you-group-${title.toLowerCase()}`}>
          <Head>{title}</Head>
          <Card>{list.map((m, i) => <Row key={m.to} m={m} last={i === list.length - 1} />)}</Card>
        </div>);
      })}
      <Head>Notifications</Head>
      <Push />
      <Inbox />
      <Head>Install</Head>
      <Card className="px-4 py-3.5 flex gap-3"><Smartphone className="h-5 w-5 text-[#1f3a2e] shrink-0 mt-0.5" />
        <p className="text-[14px] text-[#374151]">iPhone: Safari → Share → Add to Home Screen. Android: Chrome menu → Install app. Push on iPhone works only from the installed app.</p></Card>
      <p className="text-[12px] text-[#92400e] mt-4 px-5">Demonstration environment — all horses, staff, charges and trips are fictional.</p>
      <div className="px-4 pt-4">
        <button onClick={() => signOutDevice(signOut, "Sign out of YardApp on this device? You'll need your email and password to get back in.")}
          className="w-full h-12 rounded-[14px] bg-white border border-[#f1c7c2] text-[#B42318] text-[15px] font-bold flex items-center justify-center gap-2 active:bg-[#fdf1ef]" data-testid="signout-btn"><LogOut className="h-4 w-4" />Sign out & clear this device</button>
      </div>
    </div>
  );
}
