import { Link, useLocation, useNavigate } from "react-router-dom";
import { useEffect, useState } from "react";
import { unreadTotal } from "@/lib/api";
import { MessageCircle, ListChecks, NotebookPen, Search, CircleUserRound, ChevronLeft, Loader2, ClipboardList } from "lucide-react";

export const Logo = ({ small }) => (
  <div className="flex items-center gap-2.5" data-testid="yardapp-logo">
    <div className={`${small ? "h-9 w-9" : "h-12 w-12"} rounded-[14px] bg-[#0a3b1e] flex items-center justify-center shrink-0`}>
      <svg viewBox="0 0 32 32" className={small ? "h-5 w-5" : "h-7 w-7"} fill="none" stroke="white" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round">
        <path d="M8 26c1-6 3-11 7-14 2-1.5 5-2.5 7-2 .6.9.4 1.8-.5 2.4 2 2.5 3.5 5 3.6 7.6-.8.8-1.8 1-2.8.4L18.5 16c-1 3-1.4 6.5-1.5 10" />
      </svg>
    </div>
    <div className="leading-none">
      <div className={`${small ? "text-xl" : "text-[28px]"} font-extrabold tracking-tight text-[#0a3b1e]`}>YardApp</div>
      <div className="hidden min-[360px]:block text-[9px] sm:text-[10px] font-semibold tracking-[0.18em] text-[#0a3b1e] mt-1 whitespace-nowrap">HENRY DE BROMHEAD RACING</div>
    </div>
  </div>
);

const TABS = [
  { to: "/", label: "Chats", icon: MessageCircle, match: (p) => p === "/" || p.startsWith("/chat") },
  { to: "/tasks", label: "Tasks", icon: ListChecks, feature: "tasks" },
  { to: "/dailies", label: "Dailies", icon: NotebookPen, match: (p) => p.startsWith("/dailies") },
  { to: "/horse-dailies-demo", label: "Horse Dailies", sub: "(Demo)", icon: ClipboardList, testid: "nav-horse-dailies-demo" },
  { to: "/horses", label: "Horses", icon: Search },
  { to: "/you", label: "You", icon: CircleUserRound },
];

function useUnread() {
  const [n, setN] = useState(unreadTotal);
  useEffect(() => {
    const f = (e) => { if (!e.detail || e.detail === "/channels") setN(unreadTotal()); };
    window.addEventListener("ya:cache", f);
    return () => window.removeEventListener("ya:cache", f);
  }, []);
  useEffect(() => {
    // number on the home-screen app icon (iPhone 16.4+ installed app, once notifications are allowed)
    if (!navigator.setAppBadge) return;
    (n > 0 ? navigator.setAppBadge(n) : navigator.clearAppBadge()).catch(() => {});
  }, [n]);
  return n;
}

export function BottomNav({ features = {} }) {
  const { pathname } = useLocation();
  const unread = useUnread();
  return (
    <nav className="no-print fixed bottom-0 inset-x-0 z-40 bg-[#f8f7f2]/95 backdrop-blur-xl border-t border-[#e2e4dc] pb-[max(env(safe-area-inset-bottom),6px)]" aria-label="Main" data-testid="bottom-nav">
      <div className="w-full max-w-[560px] mx-auto px-1 pt-1.5 flex justify-between">
        {TABS.filter((t) => !t.feature || features[t.feature]).map((t) => {
          const active = t.match ? t.match(pathname) : pathname.startsWith(t.to);
          const Icon = t.icon;
          return (
            <Link key={t.to} to={t.to} data-testid={t.testid || `nav-${t.label.toLowerCase()}`} aria-current={active ? "page" : undefined}
              className={`flex-1 min-w-0 flex flex-col items-center gap-0.5 pb-1 transition-colors duration-200 ${active ? "text-[#1f3a2e]" : "text-[#56625a]"}`}>
              <span className={`relative h-8 w-14 rounded-full flex items-center justify-center transition-colors duration-200 ${active ? "bg-[#dfe7da]" : ""}`}>
                <Icon className="h-[23px] w-[23px]" strokeWidth={active ? 2.4 : 2} />
                {t.to === "/" && unread > 0 && <span className="absolute -top-1 left-[30px] h-[18px] min-w-[18px] px-1 rounded-full bg-[#e5484d] text-white text-[11px] font-bold leading-none flex items-center justify-center ring-2 ring-[#f8f7f2] tnum" data-testid="nav-unread-badge">{unread > 99 ? "99+" : unread}</span>}
              </span>
              {t.sub ? <span className={`text-[10.5px] leading-[11px] text-center whitespace-nowrap ${active ? "font-bold" : "font-medium"}`}>{t.label}<span className="block text-[9.5px]">{t.sub}</span></span>
                : <span className={`text-[12px] ${active ? "font-bold" : "font-medium"}`}>{t.label}</span>}
            </Link>
          );
        })}
      </div>
    </nav>
  );
}

export function PageHeader({ title, back = true, right, subtitle }) {
  const nav = useNavigate();
  return (
    <header className="no-print sticky top-[var(--sat)] z-30 bg-white border-b border-[#f1f1f1] px-4 pb-3 pt-3 flex items-center gap-2">
      {back && (
        <button onClick={() => nav(-1)} aria-label="Back" data-testid="page-back-btn" className="h-9 w-9 -ml-1 rounded-full flex items-center justify-center hover:bg-[#f1f3f4]">
          <ChevronLeft className="h-6 w-6" />
        </button>
      )}
      <div className="flex-1 min-w-0">
        <h1 className="text-lg font-bold truncate" data-testid="page-title">{title}</h1>
        {subtitle && <p className="text-xs text-[#6b7280] truncate">{subtitle}</p>}
      </div>
      {right}
    </header>
  );
}

const TONES = {
  green: "bg-[#ecfdf5] text-[#065f46]", amber: "bg-[#fffbeb] text-[#92400e]", red: "bg-[#fef2f2] text-[#991b1b]",
  blue: "bg-[#eff6ff] text-[#1e40af]", grey: "bg-[#f3f4f6] text-[#374151]",
};
const STATUS_TONE = {
  reported_completed: "green", verified_completed: "green", rescheduled: "blue", completion_unconfirmed: "amber", auto_captured: "green",
  completed: "green", given: "green", approved: "green", reconciled: "green", recorded: "green", confirmed: "green", resolved: "green", ready: "green", committed: "green", returned: "green", declared: "green", ran: "green",
  pending: "amber", due: "amber", assigned: "amber", acknowledged: "blue", in_progress: "blue", planned: "blue", proposed: "amber", needs_information: "amber", queried: "amber", deferred: "grey", draft: "amber", scheduled: "blue", requested: "amber", exported: "blue", transfer_pending: "blue", departed: "blue", suggested: "grey", entered: "blue",
  overdue: "red", blocked: "red", refused: "red", omitted: "red", held: "red", missed_unconfirmed: "red", missing: "red", rejected: "grey", cancelled: "grey", flag: "red", possible_duplicate: "red", already_in_yardman: "red", transfer_uncertain: "red", failed: "red", withdrawn: "grey", ambiguous: "amber", unknown: "red",
};
export const Badge = ({ status, children, tone, testid }) => (
  <span data-testid={testid} className={`inline-flex items-center rounded-full px-2 py-0.5 text-[11px] font-semibold whitespace-nowrap ${TONES[tone || STATUS_TONE[status] || "grey"]}`}>
    {children || String(status || "").replace(/_/g, " ")}
  </span>
);

export const Spinner = ({ label = "Loading" }) => (
  <div className="flex items-center gap-2 text-sm text-[#6b7280] p-6" role="status" data-ya-loading=""><Loader2 className="h-4 w-4 animate-spin" />{label}…</div>
);

export const Empty = ({ children }) => <div className="text-sm text-[#6b7280] p-6 text-center">{children}</div>;

export const ErrorNote = ({ error }) => error ? <div role="alert" data-testid="error-note" className="m-4 rounded-xl bg-[#fef2f2] text-[#991b1b] text-sm px-3 py-2">{error}</div> : null;

export const Section = ({ title, children, right }) => (
  <section className="px-4 py-3">
    <div className="flex items-center justify-between mb-2"><h2 className="text-sm font-bold uppercase tracking-wide text-[#6b7280]">{title}</h2>{right}</div>
    {children}
  </section>
);

export const Btn = ({ children, variant = "primary", className = "", ...p }) => {
  const v = { primary: "bg-[#1f8a44] text-white hover:bg-[#187238]", ghost: "bg-[#f1f3f4] text-[#111827] hover:bg-[#e7e9eb]",
    outline: "border border-[#e5e7eb] bg-white hover:bg-[#f7f7f8]", danger: "bg-[#fef2f2] text-[#991b1b] hover:bg-[#fde3e3]" }[variant];
  return <button {...p} className={`inline-flex items-center justify-center gap-1.5 rounded-full px-4 h-9 text-sm font-semibold transition-colors duration-150 disabled:opacity-50 ${v} ${className}`}>{children}</button>;
};

export const Card = ({ children, className = "", ...p }) => <div {...p} className={`rounded-2xl border border-[#e5e7eb] bg-white p-4 ${className}`}>{children}</div>;

export const Field = ({ label, children }) => (
  <label className="block space-y-1"><span className="text-xs font-semibold text-[#6b7280]">{label}</span>{children}</label>
);
export const inputCls = "w-full h-10 rounded-xl border border-[#e5e7eb] bg-white px-3 text-sm focus:outline-none focus:ring-2 focus:ring-[#1f8a44]/40";
