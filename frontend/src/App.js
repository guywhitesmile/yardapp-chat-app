import { createContext, lazy, Suspense, useContext, useEffect, useState } from "react";
import "@/App.css";
import { BrowserRouter, Routes, Route, Navigate, useLocation } from "react-router-dom";
import { SignIn, SignUp, useAuth, useClerk } from "@clerk/react";
import { Toaster } from "@/components/ui/sonner";
import ClerkAuthProvider from "@/components/auth/ClerkAuthProvider";
import { api, errMsg, setTokenGetter, viewingReplay, viewingFictional, setReplayView, replayDate, setReplayDate, writeCache, freshChannels, warmDay, forgetScreens } from "@/lib/api";
import { InAppBanner } from "@/components/InAppBanner";
import { unlockSound } from "@/lib/sounds";
import { useReliableSending, signOutDevice } from "@/lib/reliability";

if (viewingReplay()) document.documentElement.classList.add("ya-ro"); // read-only view: write controls hidden (the server refuses writes anyway)

function ReplayBanner() {
  const [d, setD] = useState(replayDate() || "");
  const change = (v) => { setD(v); setReplayDate(v); };
  return (
    <div className="sticky top-[var(--sat)] z-50 bg-[#B45309] text-white text-xs px-4 py-2 flex flex-wrap items-center justify-between gap-2" data-testid="replay-view-banner">
      <span data-testid="replay-view-label">{viewingFictional() ? "FICTIONAL TEST DATA (read-only): independently prepared, declared fully fictional. Not real yard data." : "Viewing historical replay data (read-only). Nothing here is live."}</span>
      <label className="flex items-center gap-1">Historical date for Ask
        <input type="date" value={d} onChange={(e) => change(e.target.value)} className="text-[#111] rounded px-1 py-0.5" data-testid="replay-date-input" />
        {!d && <span className="opacity-80">(the run's last day)</span>}</label>
      <button className="underline font-semibold" onClick={() => setReplayView(false)} data-testid="replay-view-exit">Exit</button>
    </div>
  );
}
import { BottomNav, Logo, Spinner, Btn, inputCls } from "@/components/Shell";
import { PhoneSignIn } from "@/components/PhoneSignIn";
import { toast } from "sonner";
import Chats from "@/pages/Chats";
import ChatThread from "@/pages/ChatThread";
import { startSnapshots, setSnapOwner, revealWhenReady } from "@/lib/snapshot";
import { useRouteTheme } from "@/lib/theme";
// Chats and chat threads are in the first download; everything else loads on first use (and quietly in the background
// right after opening), so the app starts executing far less code
const PAGES = {
  Tasks: () => import("@/pages/Tasks"), Dailies: () => import("@/pages/Dailies"), HorseDailiesDemo: () => import("@/pages/HorseDailiesDemo"),
  DailyCategory: () => import("@/pages/DailyCategory"),
  AttentionPage: () => import("@/pages/AttentionPage"), Horses: () => import("@/pages/Horses"), HorseDetail: () => import("@/pages/HorseDetail"),
  You: () => import("@/pages/You"), Treatments: () => import("@/pages/Treatments"), Services: () => import("@/pages/Services"), Racing: () => import("@/pages/Racing"),
  Travel: () => import("@/pages/Travel"), Incidents: () => import("@/pages/Incidents"),
  Admin: () => import("@/pages/Admin"), Imports: () => import("@/pages/Imports"), Replay: () => import("@/pages/Replay"),
  AccountsDay: () => import("@/pages/AccountsDay"), Portal: () => import("@/pages/Portal"),
};
const [Tasks, Dailies, HorseDailiesDemo, DailyCategory, AttentionPage, Horses, HorseDetail, You, Treatments, Services, Racing, Travel,
  Incidents, Admin, Imports, Replay, AccountsDay, PortalApp] = Object.values(PAGES).map((f) => lazy(f));
const VetPortal = lazy(() => import("@/pages/Portal").then((m) => ({ default: m.VetPortal })));
const TransportPortal = lazy(() => import("@/pages/Portal").then((m) => ({ default: m.TransportPortal })));
const FarrierPortal = lazy(() => import("@/pages/Portal").then((m) => ({ default: m.FarrierPortal })));
const ClippingPortal = lazy(() => import("@/pages/Portal").then((m) => ({ default: m.ClippingPortal })));
const ChiropractorPortal = lazy(() => import("@/pages/Portal").then((m) => ({ default: m.ChiropractorPortal })));
const PhysioPortal = lazy(() => import("@/pages/Portal").then((m) => ({ default: m.PhysioPortal })));
const preloadPages = () => Object.values(PAGES).forEach((f) => f().catch(() => {}));

const MeCtx = createContext(null);
const isPortal = () => { try { return !!JSON.parse(localStorage.getItem("ya_me") || "null")?.portal; } catch { return false; } };
export const useMe = () => useContext(MeCtx);
export const can = (me, perm) => !!me?.perms?.includes(perm);

function AuthPage({ children }) {
  return (
    <div className="min-h-screen flex flex-col items-center justify-center gap-8 p-4 bg-white">
      <Logo />
      {viewingReplay() && <p className="text-sm text-[#B45309] max-w-sm text-center" data-testid="replay-view-signin-note">{viewingFictional() ? "The independent fictional test route needs a genuine administrator sign-in." : "Historical replay data needs a real sign-in."} <button className="underline" onClick={() => setReplayView(false)} data-testid="replay-view-leave-signin">Leave replay view</button></p>}
      {children}
      <p className="text-xs text-[#6b7280] max-w-sm text-center">Invite-only. New accounts wait for administrator approval.{window.location.hostname.includes("preview") ? " Synthetic demonstration environment." : ""}</p>
    </div>
  );
}

function Pending({ me }) {
  const { signOut } = useClerk();
  return (
    <AuthPage>
      <div className="max-w-sm text-center space-y-3" data-testid="pending-approval">
        <h1 className="text-2xl font-bold">Awaiting approval</h1>
        {!(me.first_name && me.last_name) && me.phone ? <NameForm /> : <>
          <p className="text-sm text-[#6b7280]">Signed in as {me.name}{me.email || me.phone ? ` (${me.email || me.phone})` : ""}. An administrator must approve your account and assign your role before you can see yard data.</p>
        </>}
        <Btn variant="ghost" onClick={() => signOutDevice(signOut, "Sign out of YardApp on this device?")} data-testid="pending-signout">Sign out</Btn>
      </div>
    </AuthPage>
  );
}

// a new staff member without a name on record (e.g. registered before names were asked) gives it once
function NameForm() {
  const [f, setF] = useState(""), [l, setL] = useState("");
  const save = async (e) => {
    e.preventDefault();
    try { await api.post("/me/profile", { first_name: f, last_name: l }); window.location.reload(); } catch (er) { toast.error(errMsg(er)); }
  };
  return (
    <form className="space-y-2 text-left" onSubmit={save} data-testid="pending-name-form">
      <p className="text-sm text-[#6b7280]">Please add your name so the office knows who you are.</p>
      <input className={inputCls} placeholder="First name" value={f} onChange={(e) => setF(e.target.value)} data-testid="pending-first-name" />
      <input className={inputCls} placeholder="Last name" value={l} onChange={(e) => setL(e.target.value)} data-testid="pending-last-name" />
      <Btn className="w-full" disabled={!f.trim() || !l.trim()} data-testid="pending-name-save">Save</Btn>
    </form>
  );
}

function PhoneRoute() {
  const { isLoaded, isSignedIn } = useAuth();
  if (isLoaded && isSignedIn) return <Navigate to="/" replace />;
  return <AuthPage><PhoneSignIn /></AuthPage>;
}

function Signed() {
  const clerk = useClerk();
  const [me, setMe] = useState(() => { try { return JSON.parse(localStorage.getItem("ya_me") || "null"); } catch { return null; } });
  const [err, setErr] = useState(null);
  const loc = useLocation();
  useRouteTheme(loc.pathname);
  useEffect(() => {
    // requests wait for sign-in to finish loading instead of failing, so the saved screen can show immediately
    setTokenGetter(async (opts) => { for (let i = 0; i < 200 && !clerk.loaded; i++) await new Promise((r) => setTimeout(r, 50)); return clerk.session ? clerk.session.getToken(opts) : null; });
    let timer;
    const loadMe = () => api.get("/me").then((r) => {
      let prev = null, was = null;
      try { was = JSON.parse(localStorage.getItem("ya_me") || "null"); prev = was?.user_id; } catch { /* none */ }
      if (!prev) Object.keys(localStorage).filter((k) => /^ya_(snap|cache|last|draft)/.test(k)).forEach((k) => localStorage.removeItem(k));  // leftovers from before signing in are never shown
      if (prev && prev !== r.data.user_id) {
        // a different person on this phone: nothing saved for the previous one may ever be shown
        Object.keys(localStorage).filter((k) => /^ya_(snap|cache|last|me|draft)/.test(k)).forEach((k) => localStorage.removeItem(k));
        localStorage.setItem("ya_me", JSON.stringify(r.data));
        window.location.replace("/");
        return;
      }
      const lost = (was?.perms || []).some((p) => !(r.data.perms || []).includes(p)) || JSON.stringify(was?.barn_ids || []) !== JSON.stringify(r.data.barn_ids || []);
      if (was && (lost || was.role !== r.data.role || (was.portal || null) !== (r.data.portal || null))) {
        // same person, new role or fewer permissions: screens and lists saved under the old access are dropped and the app reopens
        forgetScreens();
        localStorage.setItem("ya_me", JSON.stringify(r.data));
        window.location.replace("/");
        return;
      }
      setSnapOwner(r.data.user_id);
      setMe(r.data); setErr(null); try { localStorage.setItem("ya_me", JSON.stringify(r.data)); } catch { /* full */ }
    }).catch((e) => {
      if (!e.response || e.response.status >= 500) timer = setTimeout(loadMe, 4000);
      setErr(e?.response?.data?.detail || "Can't reach YardApp — retrying. You're still signed in.");
    });
    loadMe();
    try { setSnapOwner(JSON.parse(localStorage.getItem("ya_me") || "null")?.user_id); } catch { /* none */ }  // the identity saved on this phone, as at opening
    const onRevoked = () => { setSnapOwner(null); setMe(null); setErr("Your access to YardApp has been removed. Speak to Henry or an administrator."); };
    window.addEventListener("ya:revoked", onRevoked);
    // keep the saved Chats list fresh on every page, so the next open already shows the latest messages
    const syncChats = () => {
      if (isPortal()) return;  // vets and drivers have no chats or yard Dailies
      if (document.visibilityState === "visible") api.get("/channels").then((r) => writeCache("/channels", freshChannels(r.data))).catch(() => {});
      else api.post("/presence", { active: false }).catch(() => {});  // left the app: lock-screen notifications take over
    };
    let lastSync = 0;
    const poll = setInterval(() => {  // every 4 s on the chats list, every 12 s elsewhere (an open chat refreshes its own messages)
      if (document.visibilityState !== "visible") return;
      const onList = ["/", "/chats"].includes(window.location.pathname);
      if (onList || Date.now() - lastSync > 12000) { lastSync = Date.now(); syncChats(); }
    }, 4000);
    // today's Dailies kept ready too, so the Dailies tab opens with every number already there
    const warm = setTimeout(() => {
      if (isPortal()) return;
      warmDay();
      // the horse list for structured input, kept ready on the phone for instant and offline horse choice
      api.get("/horses", { params: { status: "active" } }).then((r) => writeCache("/horses?status=active", r.data.map((h) => ({ id: h.id, name: h.name })))).catch(() => {});
    }, 1500);
    const warmPoll = setInterval(() => { if (document.visibilityState === "visible" && !isPortal()) warmDay(); }, 30000);
    const mePoll = setInterval(() => {  // reduced access applies while the app stays open; a failed check never shows an error
      if (document.visibilityState !== "visible" || navigator.onLine === false) return;
      api.get("/me").then((r) => { let was = null; try { was = JSON.parse(localStorage.getItem("ya_me") || "null"); } catch { /* none */ }
        if (!was || was.user_id !== r.data.user_id || was.role !== r.data.role || JSON.stringify(was.perms || []) !== JSON.stringify(r.data.perms || []) || JSON.stringify(was.barn_ids || []) !== JSON.stringify(r.data.barn_ids || [])) loadMe(); }).catch(() => {});
    }, 60000);
    unlockSound();
    const stopSnap = startSnapshots();
    const onShow = () => { if (document.visibilityState === "visible") loadMe(); };  // role changes and revoked access are picked up on return
    document.addEventListener("visibilitychange", syncChats);
    document.addEventListener("visibilitychange", onShow);
    return () => { stopSnap(); clearTimeout(timer); clearTimeout(warm); clearInterval(warmPoll); clearInterval(mePoll); clearInterval(poll); document.removeEventListener("visibilitychange", syncChats); document.removeEventListener("visibilitychange", onShow); window.removeEventListener("ya:revoked", onRevoked); };
  }, [clerk]);
  useReliableSending(me);
  // waiting for approval: keep checking, so the moment an administrator sets a role the app opens by itself
  useEffect(() => {
    if (me?.role !== "pending") return undefined;
    const check = () => api.get("/me").then((r) => {
      if (r.data.role !== "pending") { try { localStorage.setItem("ya_me", JSON.stringify(r.data)); } catch { /* full */ } setMe(r.data); }
    }).catch(() => {});
    const t = setInterval(check, 4000);
    document.addEventListener("visibilitychange", check);
    return () => { clearInterval(t); document.removeEventListener("visibilitychange", check); };
  }, [me?.role]);
  useEffect(() => {
    const nid = new URLSearchParams(loc.search).get("nid");
    if (nid && me) api.post(`/notifications/${nid}/opened`).catch(() => {});
  }, [loc.search, me]);
  if (err && !me) return <AuthPage><p className="text-sm text-[#991b1b]" role="alert" data-testid="me-error">{err}</p>{viewingReplay() && <Btn variant="ghost" onClick={() => setReplayView(false)} data-testid="replay-view-exit-error">Leave replay view</Btn>}</AuthPage>;
  if (!me) return <Spinner label="Opening YardApp" />;
  if (me.role === "pending") return <Pending me={me} />;
  if (me.portal) return <MeCtx.Provider value={me}><Suspense fallback={<Spinner />}><PortalApp me={me} /></Suspense></MeCtx.Provider>;  // a visiting vet or lorry driver only ever sees their own dailies
  return (
    <MeCtx.Provider value={me}>
      <div className="min-h-[calc(100dvh-var(--sat))] bg-white">
        {viewingReplay() && <ReplayBanner />}
        {!viewingReplay() && <InAppBanner me={me} />}
        <Suspense fallback={<Spinner />}>
        <Routes>
          <Route path="/" element={<Chats />} />
          <Route path="/chat/:id" element={<ChatThread />} />
          <Route path="/tasks" element={me.features?.tasks ? <Tasks /> : <Navigate to="/" replace />} />
          <Route path="/dailies" element={<Dailies />} />
          <Route path="/horse-dailies-demo" element={<HorseDailiesDemo />} />
          <Route path="/dailies/c/:group" element={<DailyCategory />} />
          <Route path="/dailies/c/:group/:sub" element={<DailyCategory />} />
          <Route path="/dailies/attention" element={<AttentionPage />} />
          <Route path="/horses" element={<Horses />} />
          <Route path="/horses/:id" element={<HorseDetail />} />
          <Route path="/you" element={<You />} />
          <Route path="/treatments" element={<Treatments />} />
          <Route path="/services" element={<Services />} />
          <Route path="/racing" element={<Racing />} />
          <Route path="/incidents" element={<Incidents />} />
          <Route path="/accounts/day" element={<AccountsDay />} />
          <Route path="/portal/vet" element={<VetPortal me={me} back="/you" />} />
          <Route path="/portal/transport" element={<TransportPortal me={me} back="/you" />} />
          <Route path="/portal/farrier" element={<FarrierPortal me={me} back="/you" />} />
          <Route path="/portal/clipping" element={<ClippingPortal me={me} back="/you" />} />
          <Route path="/portal/chiropractor" element={<ChiropractorPortal me={me} back="/you" />} />
          <Route path="/portal/physio" element={<PhysioPortal me={me} back="/you" />} />
          <Route path="/admin" element={<Admin />} />
          <Route path="/imports" element={<Imports />} />
          <Route path="/replay" element={<Replay />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
        </Suspense>
        {!loc.pathname.startsWith("/chat/") && <BottomNav features={me.features} />}
      </div>
    </MeCtx.Provider>
  );
}

function Gate() {
  const { isLoaded, isSignedIn } = useAuth();
  if (!isLoaded) return localStorage.getItem("ya_me") ? <Signed /> : <Spinner label="Opening YardApp" />;
  // reopened with no signal: sign-in can't be checked, so the same person keeps their saved copy and their queue (sent once signal returns, under their own identity)
  if (!isSignedIn && navigator.onLine === false && localStorage.getItem("ya_me")) return <Signed />;
  return isSignedIn ? <Signed /> : <Navigate to="/phone" replace />;
}

function App() {
  const [auto, setAuto] = useState(() => { const v = localStorage.getItem("ya_auto"); return v === null ? null : v === "1"; });
  useEffect(() => {
    revealWhenReady();  // the saved screen stays on top until the live one underneath has drawn its content
    const idle = setTimeout(preloadPages, 2500);
    if ("serviceWorker" in navigator) {
      // a new version installs quietly and shows the next time the app opens (no visible reload)
      navigator.serviceWorker.register("/sw.js", { updateViaCache: "none" }).then((r) => r.update()).catch(() => {});
    }
    api.get("/preview-login").then((r) => { setAuto(!!r.data.enabled); localStorage.setItem("ya_auto", r.data.enabled ? "1" : "0"); }).catch(() => setAuto((a) => a ?? false));
    return () => clearTimeout(idle);
  }, []);
  if (auto === null) return <div className="min-h-screen grid place-items-center"><Spinner /></div>;
  return (
    <BrowserRouter>
      <ClerkAuthProvider>
        <Toaster position="top-center" richColors offset={{ top: "calc(var(--sat) + 16px)" }} mobileOffset={{ top: "calc(var(--sat) + 12px)" }} />
        <Routes>
          <Route path="/phone" element={<PhoneRoute />} />
          <Route path="/sign-in/*" element={auto ? <Navigate to="/" replace /> : <AuthPage><SignIn routing="path" path="/sign-in" signUpUrl="/sign-up" withSignUp /></AuthPage>} />
          <Route path="/sign-up/*" element={auto ? <Navigate to="/" replace /> : <AuthPage><SignUp routing="path" path="/sign-up" signInUrl="/sign-in" /></AuthPage>} />
          <Route path="*" element={auto ? <Signed /> : <Gate />} />
        </Routes>
      </ClerkAuthProvider>
    </BrowserRouter>
  );
}

export default App;
