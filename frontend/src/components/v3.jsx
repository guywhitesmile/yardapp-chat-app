import { Link, useNavigate } from "react-router-dom";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { Sheet, SheetContent, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { useFetch, fmtDT } from "@/lib/api";
import { Spinner } from "@/components/Shell";

export const STATE_LABEL = {
  observed: "Noted", instructed: "Asked for", planned: "Planned", rescheduled: "Moved", cancelled: "Cancelled",
  reported_completed: "Done", verified_completed: "Done", confirmed_not_done: "Not done", unconfirmed: "Planned — nobody has reported it done",
  mixed: "Different for each horse", not_yet_reported: "Not reported yet",
};

export const shortDate = (d) => (d ? new Date(d.slice(0, 10) + "T12:00:00").toLocaleDateString("en-IE", { weekday: "short", day: "numeric", month: "short" }) : "");

export const Page = ({ children, testid }) => <div className="max-w-[560px] mx-auto px-5 pb-32 pt-4" data-testid={testid}>{children}</div>;

export const Big = ({ children, small }) => <h1 className={`${small ? "text-[30px]" : "text-[34px]"} font-extrabold tracking-[-0.03em] leading-tight mt-1`}>{children}</h1>;

export function Back({ to, label }) {
  const nav = useNavigate();
  return (
    <button onClick={() => (to ? nav(to) : nav(-1))} className="flex items-center gap-0.5 -ml-1.5 text-[16px] font-medium text-[#0B3D2E]" data-testid="v3-back">
      <ChevronLeft className="h-[22px] w-[22px]" />{label}
    </button>
  );
}

export const Sec = ({ children }) => <p className="text-[13px] font-bold text-[#6B7280] mt-6 mb-0.5 tracking-wide uppercase">{children}</p>;

export function NavRow({ to, icon: Icon, title, sub, n, alert, testid, last }) {
  return (
    <Link to={to} className={`flex items-center gap-3.5 py-[15px] ${last ? "" : "border-b border-[#ECEEF0]"} active:bg-[#F7F8F8] transition-colors`} data-testid={testid}>
      {Icon && <span className="h-[34px] w-[34px] rounded-[10px] grid place-items-center bg-[#F2F6F4] text-[#0B3D2E] shrink-0"><Icon className="h-[18px] w-[18px]" /></span>}
      <span className="flex-1 min-w-0">
        <b className="block text-[16px] font-semibold">{title}</b>
        {sub && <span className="block text-[13px] text-[#6B7280] truncate">{sub}</span>}
        {alert?.map((a, i) => <span key={i} className="block text-[13px] font-semibold text-[#B45309] truncate" data-testid={`${testid}-exception`}>{a}</span>)}
      </span>
      {n !== undefined && <span className="text-[15px] text-[#6B7280] font-medium tnum">{n}</span>}
      <ChevronRight className="h-[18px] w-[18px] text-[#C4C8CD]" />
    </Link>
  );
}

export function Item({ title, line, meta, muted, strike, onClick, testid, tag, warn }) {
  return (
    <button type="button" onClick={onClick} className="w-full text-left py-3.5 border-b border-[#ECEEF0] active:bg-[#F7F8F8]" data-testid={testid}>
      <b className="block text-[16px] font-bold">{title}</b>
      <p className={`text-[15px] mt-0.5 ${muted ? "text-[#6B7280]" : ""} ${strike ? "line-through text-[#9CA3AF]" : ""}`}>{line}</p>
      {warn && <p className="text-[13px] font-semibold text-[#B45309] mt-0.5">{warn}</p>}
      {meta && <small className="block text-[13px] text-[#6B7280] mt-0.5">{meta}{tag && <span className="text-[#1F6B4F] font-semibold"> · {tag}</span>}</small>}
    </button>
  );
}

export const Bubble = ({ who, children }) => (
  <div className="bg-[#F3F4F6] rounded-[18px_18px_18px_6px] px-3.5 py-2.5 text-[15px] leading-snug max-w-[88%] mt-2" data-testid="evidence-bubble">
    <small className="block text-[12px] text-[#6B7280] font-semibold mb-0.5">{who}</small>{children}
  </div>
);

export const KV = ({ k, children, last }) => (
  <div className={`flex justify-between gap-4 py-3 text-[15px] ${last ? "" : "border-b border-[#ECEEF0]"}`}><span className="text-[#6B7280] shrink-0">{k}</span><span className="text-right">{children}</span></div>
);

export function OpSheet({ id, onClose }) {
  const { data: o, loading } = useFetch(id ? `/operations/${id}` : null, [id]);
  return (
    <Sheet open={!!id} onOpenChange={(v) => !v && onClose()}>
      <SheetContent side="bottom" className="rounded-t-[28px] max-h-[85vh] overflow-y-auto" data-testid="op-sheet">
        <SheetHeader><SheetTitle className="text-left text-[20px]">{o?.title || "Record"}</SheetTitle></SheetHeader>
        {loading || !o ? <Spinner /> : <div className="pb-8">
          {o.horses.map((h) => <KV key={h.id} k={h.name || "Horse"}>{STATE_LABEL[h.state] || h.state}</KV>)}
          {o.partial && <p className="text-[12px] text-[#6B7280] py-2">This record also covers horses outside your area; they are not shown.</p>}
          <KV k="When">{o.occurred_precision === "time" ? fmtDT(o.occurred_at) : shortDate(o.occurred_date) || "Not stated"}{o.occurred_precision === "reported" ? " (time of report)" : ""}</KV>
          <KV k="Checked">{o.verification === "verified" ? `Verified${o.verified_by_name ? ` by ${o.verified_by_name}` : ""}` : "Reported by staff — not verified"}</KV>
          {o.conflicts?.length > 0 && <p className="text-[13px] font-semibold text-[#B45309] mt-2" data-testid="op-conflict">Messages disagree about whether this was done — needs checking.</p>}
          <Sec>Messages</Sec>
          {o.evidence.length ? o.evidence.filter((e, i, a) => e.hidden || a.findIndex((x) => x.message_id === e.message_id) === i).map((e, i) => <Bubble key={i} who={e.hidden ? "From a group you're not in" : `${e.who || "Someone"} · ${e.where || ""} · ${fmtDT(e.at)}`}>{e.hidden ? "Message hidden" : e.text}
            {!e.hidden && e.channel_id && e.message_id && <Link to={`/chat/${e.channel_id}?m=${e.message_id}`} className="block mt-1.5 text-[13px] font-semibold text-[#1f8a44]" data-testid="op-open-in-chat">Open in chat ›</Link>}</Bubble>)
            : <p className="text-[14px] text-[#6B7280]">Recorded directly, not from a chat message.</p>}
          {o.charges?.length > 0 && <><Sec>Charges</Sec>{o.charges.map((c) => <Link key={c.id} to={`/dailies/charges/${c.id}`} className="block py-2 text-[15px] border-b border-[#ECEEF0]">{c.description} · {c.amount ? `€${c.amount}` : "amount unknown"} · {(c.status || "").replaceAll("_", " ")}</Link>)}</>}
          <Sec>History</Sec>
          {o.history.map((h, i) => <p key={i} className="text-[13px] text-[#374151] py-1" data-testid="op-history-row">{fmtDT(h.at)} · {h.correction ? "Corrected" : h.merge ? "Combined with a duplicate record" : STATE_LABEL[h.state] || h.state}{h.who ? ` · ${h.who}` : ""}</p>)}
        </div>}
      </SheetContent>
    </Sheet>
  );
}
