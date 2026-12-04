import { useState } from "react";
import { Link } from "react-router-dom";
import { ChevronRight, ChevronLeft, Printer, CheckCircle2, Settings2 } from "lucide-react";
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { toast } from "sonner";
import { api, errMsg, useFetch, todayDublin, eur, fmtDT } from "@/lib/api";
import { Badge, Btn, Spinner, ErrorNote, inputCls } from "@/components/Shell";
import { useMe, can } from "@/App";
import { NeedsAttention } from "@/components/NeedsAttention";

const shift = (d, n) => { const x = new Date(d + "T12:00:00"); x.setDate(x.getDate() + n); return x.toISOString().slice(0, 10); };

function Row({ r }) {
  return (
    <div className={`flex items-start gap-3 py-2.5 border-b border-[#eceef0] ${r.planned ? "opacity-80" : ""}`} data-testid="diary-row">
      <span className="text-xs tnum text-[#6b7280] w-11 pt-0.5">{r.time}</span>
      <div className="flex-1 min-w-0">
        <p className="text-[15px]">{r.horse && <Link to={`/horses/${r.horse.id}`} className="font-bold hover:text-[#1f8a44]">{r.horse.name} </Link>}{r.title}</p>
        {r.detail && <p className="text-xs text-[#6b7280]">{r.detail}</p>}
        {r.verification && <span className={`inline-block mt-0.5 text-[10px] font-semibold rounded-full px-2 py-0.5 ${r.verification === "verified" ? "bg-[#ecfdf5] text-[#065f46]" : "bg-[#f3f4f6] text-[#4b5563]"}`} data-testid="diary-row-verification">{r.verification}</span>}
      </div>
      <div className="flex flex-col items-end gap-1">
        <Badge status={r.status}>{r.status?.replaceAll("_", " ")}</Badge>{r.planned && r.kind !== "activity" && <span className="text-[10px] text-[#2563eb]">planned</span>}
        {r.changed_since_review && <span className="text-[10px] font-bold text-[#d97706]" data-testid="changed-since-review">changed</span>}
      </div>
    </div>
  );
}

function Cat({ c, defaultOpen }) {
  const [open, setOpen] = useState(defaultOpen);
  const flags = c.rows.filter((r) => ["overdue", "missing", "missed_unconfirmed", "refused", "omitted", "flag", "blocked"].includes(r.status)).length;
  return (
    <Collapsible open={open} onOpenChange={setOpen} className={`rounded-2xl border-2 bg-white overflow-hidden transition-colors duration-150 ${open ? "border-[#0a3b1e]" : "border-[#d1d5db]"}`}>
      <CollapsibleTrigger className={`w-full flex items-center gap-3 py-4 px-4 transition-colors duration-150 ${open ? "bg-[#0a3b1e] text-white" : "hover:bg-[#f7f7f8]"}`} data-testid={`diary-cat-${c.key}`}>
        <span className={`text-base sm:text-lg font-semibold flex-1 text-left ${open ? "text-white" : "text-[#0a3b1e]"}`}>{c.label}</span>
        {flags > 0 && <Badge tone="red">{flags} to check</Badge>}
        <span className={`text-sm tnum ${open ? "text-white/80" : "text-[#6b7280]"}`}>{c.rows.length}</span>
        <ChevronRight className={`h-5 w-5 transition-transform ${open ? "rotate-90 text-white" : "text-[#9ca3af]"}`} />
      </CollapsibleTrigger>
      <CollapsibleContent className="px-4 pb-2 pt-1">{c.rows.length ? c.rows.map((r, i) => <Row key={i} r={r} />) : <p className="text-sm text-[#6b7280] py-2">Nothing recorded.</p>}</CollapsibleContent>
    </Collapsible>
  );
}

const DONE = { approve: "approved", decline: "declined", query: "queried", defer: "deferred", amend: "amended", resolve_query: "query resolved", reverse: "reversal created" };
const BY_STATUS = { potential: ["approve", "decline", "query", "defer", "amend"], pending: ["approve", "decline", "query", "defer", "amend"], needs_information: ["approve", "decline", "query", "defer", "amend"],
  deferred: ["approve", "decline", "query", "amend"], queried: ["resolve_query", "decline", "amend"], approved: ["amend", "decline"],
  exported: ["reverse"], posted: ["reverse"], reconciled: ["reverse"], transfer_uncertain: ["reverse"] };

export function ChargeRow({ c, reload, rights }) {
  const [reason, setReason] = useState("");
  const [amount, setAmount] = useState("");
  const [open, setOpen] = useState(false);
  const act = async (action) => {
    try { await api.post(`/accounts/candidates/${c.id}/decision`, { action, reason, amount: amount || undefined, version: c.version }); toast.success(`Charge ${DONE[action]}`); setOpen(false); reload(); }
    catch (e) { toast.error(errMsg(e)); }
  };
  return (
    <div className="py-3 border-b border-[#eceef0]" data-testid={`charge-row-${c.id}`}>
      <button className="w-full text-left flex items-start gap-3" onClick={() => setOpen(!open)}>
        <div className="flex-1">
          <p className="text-[15px]"><b>{c.horse_name}</b> — {c.description}</p>
          <p className="text-xs text-[#6b7280]">Service {c.service_date} · {c.account_name}{c.share && c.share !== "1" ? ` (${Number(c.share) * 100}%)` : ""} · rule {c.rule_id === "no_rule" || !c.rule_version ? "none" : `v${c.rule_version}`} · {c.from_chat || c.source?.message_id ? "from chat" : c.source?.invoice_id ? "from invoice" : "from yard record"}</p>
          {c.note && <p className="text-xs text-[#92400e]">{c.note}</p>}
        </div>
        <div className="flex flex-col items-end gap-1">
          <span className="font-bold tnum" data-testid="charge-amount">{"amount" in c ? eur(c.amount) : "—"}</span>
          <Badge status={c.status} tone={c.status === "potential" ? "amber" : undefined}>{c.status === "potential" ? "to check" : undefined}</Badge>{c.dup_status && c.dup_status !== "ready" && <Badge status={c.dup_status} />}
          {c.changed_since_review && <span className="text-[10px] font-bold text-[#d97706]">changed</span>}
        </div>
      </button>
      {open && (
        <div className="mt-2 space-y-2 ya-fade">
          {c.dup_matches?.length > 0 && <div className="text-xs rounded-lg bg-[#fef2f2] p-2">{c.dup_matches.map((m, i) => <div key={i}>{m.kind.replace("_", " ")}: {m.external_id || m.id?.slice(0, 8)} {m.amount ? eur(m.amount) : ""} {m.entered_by || m.status || ""}</div>)}</div>}
          {c.query && <p className="text-xs">Query: {c.query}</p>}
          <input className={inputCls} placeholder="Reason (required to decline, query or defer)" value={reason} onChange={(e) => setReason(e.target.value)} data-testid="charge-reason-input" />
          {rights.includes("amend") && <input className={inputCls} placeholder="Amended amount €" value={amount} onChange={(e) => setAmount(e.target.value)} data-testid="charge-amount-input" />}
          <div className="flex flex-wrap gap-2">
            {(BY_STATUS[c.status] || []).filter((a) => rights.includes(a)).map((a) => (
              <Btn key={a} variant={a === "approve" ? "primary" : a === "decline" ? "danger" : "ghost"} onClick={() => act(a)} data-testid={`charge-${a}-btn`}>{a.replace("_", " ")}</Btn>
            ))}
          </div>
          <p className="text-[11px] text-[#6b7280]">Received {fmtDT(c.received_at)}{c.approved_at ? ` · approved ${fmtDT(c.approved_at)}` : ""}{c.posted_at ? ` · posted ${fmtDT(c.posted_at)}` : ""}. History: {(c.history || []).map((h) => h.action).join(" → ")}</p>
        </div>
      )}
    </div>
  );
}

function AccountsSection({ acc, reload }) {
  const [open, setOpen] = useState(false);
  const [outOpen, setOutOpen] = useState(false);
  const rights = useFetch("/accounts/rights");
  const out = useFetch(outOpen ? "/accounts/candidates?outstanding=true" : null, [outOpen]);
  const mine = rights.data?.mine || [];
  return (
    <Collapsible open={open} onOpenChange={setOpen} className={`rounded-2xl border-2 bg-white overflow-hidden transition-colors duration-150 ${open ? "border-[#0a3b1e]" : "border-[#d1d5db]"}`}>
      <CollapsibleTrigger className={`w-full flex items-center gap-3 py-4 px-4 transition-colors duration-150 ${open ? "bg-[#0a3b1e] text-white" : "hover:bg-[#f7f7f8]"}`} data-testid="diary-cat-accounts">
        <span className={`text-base sm:text-lg font-semibold flex-1 text-left ${open ? "text-white" : "text-[#0a3b1e]"}`}>Accounts</span>
        <span className="text-xs text-right" data-testid="accounts-summary">{acc.to_check?.count ? `${acc.to_check.count} to check · ` : ""}{acc.pending.count} pending · known {eur(acc.pending.known_total)} · {acc.pending.unknown_count} unknown</span>
        <ChevronRight className={`h-5 w-5 transition-transform ${open ? "rotate-90 text-white" : "text-[#9ca3af]"}`} />
      </CollapsibleTrigger>
      <CollapsibleContent className="px-4 pb-3">
        {acc.from_chats?.length > 0 && <div className="mt-2 mb-3 rounded-xl border-2 border-[#0a3b1e]/20 bg-[#f2f8f4] px-3 pt-2" data-testid="accounts-from-chats">
          <p className="text-sm font-bold text-[#0a3b1e]">Flagged from chats — to check ({acc.from_chats.length})</p>
          <p className="text-[11px] text-[#6b7280]">Completed work reported in the chats that may be chargeable to an owner. Instructions are never billed. Nothing goes to Yardman until it is approved.</p>
          {acc.from_chats.map((c) => <ChargeRow key={c.id} c={c} reload={reload} rights={mine} />)}</div>}
        <p className="text-xs font-bold uppercase text-[#6b7280] mt-2">Charges for this day</p>
        {acc.rows.length ? acc.rows.map((c) => <ChargeRow key={c.id} c={c} reload={reload} rights={mine} />) : <p className="text-sm text-[#6b7280] py-2">No charges with this service date.</p>}
        <button className="mt-3 text-sm font-semibold text-[#146c36]" onClick={() => setOutOpen(!outOpen)} data-testid="outstanding-queue-toggle">
          {outOpen ? "Hide" : "Show"} all outstanding across dates ({acc.all_outstanding_count})</button>
        {outOpen && (out.loading ? <Spinner /> : (out.data?.items || []).map((c) => <ChargeRow key={c.id} c={c} reload={() => { out.reload(); reload(); }} rights={mine} />))}
      </CollapsibleContent>
    </Collapsible>
  );
}

function Prefs({ open, onClose, d, reload }) {
  const [hidden, setHidden] = useState(d?.prefs?.hidden || []);
  const keys = Object.keys(d?.labels || {});
  const [order, setOrder] = useState(d?.prefs?.order || keys);
  const move = (k, n) => { const i = order.indexOf(k), o = [...order]; o.splice(i, 1); o.splice(Math.max(0, i + n), 0, k); setOrder(o); };
  return (
    <Dialog open={open} onOpenChange={onClose}><DialogContent><DialogHeader><DialogTitle>Diary categories</DialogTitle></DialogHeader>
      {order.map((k) => <div key={k} className="flex items-center gap-2 text-sm"><input type="checkbox" checked={!hidden.includes(k)} onChange={() => setHidden(hidden.includes(k) ? hidden.filter((x) => x !== k) : [...hidden, k])} />
        <span className="flex-1">{d.labels[k]}</span><button onClick={() => move(k, -1)}>↑</button><button onClick={() => move(k, 1)}>↓</button></div>)}
      <Btn onClick={async () => { await api.put("/dailies/prefs", { order, hidden }); onClose(); reload(); }} data-testid="diary-prefs-save">Save</Btn>
    </DialogContent></Dialog>
  );
}

export default function Dailies() {
  const me = useMe();
  const [date, setDate] = useState(todayDublin());
  const [barn, setBarn] = useState("");
  const [prefs, setPrefs] = useState(false);
  const { data: d, error, loading, reload } = useFetch(`/dailies?date=${date}&barn=${barn}`, [date, barn]);
  const { data: barns } = useFetch("/barns");
  const review = async () => { try { const r = await api.post("/dailies/review", { date, barn }); toast.success(`Reviewed (snapshot v${r.data.version})`); reload(); } catch (e) { toast.error(errMsg(e)); } };
  const label = new Date(date + "T12:00:00").toLocaleDateString("en-IE", { weekday: "long", day: "numeric", month: "long", year: "numeric" });
  return (
    <div className="max-w-[760px] mx-auto pb-safe print-open" data-testid="dailies-page">
      <div className="px-4 pt-6 flex items-center justify-between no-print">
        <h1 className="text-4xl font-extrabold tracking-tight">Dailies</h1>
        <div className="flex gap-2">
          <button aria-label="Categories" onClick={() => setPrefs(true)} className="h-10 w-10 rounded-full border flex items-center justify-center" data-testid="diary-prefs-btn"><Settings2 className="h-5 w-5" /></button>
          <button aria-label="Print or export PDF" onClick={() => window.print()} className="h-10 w-10 rounded-full border flex items-center justify-center" data-testid="diary-print-btn"><Printer className="h-5 w-5" /></button>
        </div>
      </div>
      <div className="px-4 mt-4 flex items-center gap-2">
        <button aria-label="Previous day" onClick={() => setDate(shift(date, -1))} className="h-10 w-10 rounded-full bg-[#f1f3f4] flex items-center justify-center no-print" data-testid="diary-prev-day"><ChevronLeft className="h-5 w-5" /></button>
        <div className="flex-1 text-center">
          <p className="text-xl sm:text-2xl font-bold text-[#0a3b1e]" data-testid="diary-date-label">{label}</p>
          <input type="date" value={date} onChange={(e) => setDate(e.target.value)} className="text-xs text-[#6b7280] bg-transparent no-print" data-testid="diary-date-input" />
        </div>
        <button aria-label="Next day" onClick={() => setDate(shift(date, 1))} className="h-10 w-10 rounded-full bg-[#f1f3f4] flex items-center justify-center no-print" data-testid="diary-next-day"><ChevronRight className="h-5 w-5" /></button>
      </div>
      <div className="px-4 mt-3 flex items-center gap-2 no-print">
        <select value={barn} onChange={(e) => setBarn(e.target.value)} className={`${inputCls} w-40`} data-testid="diary-barn-filter"><option value="">All barns</option>{(barns || []).map((b) => <option key={b.id} value={b.id}>{b.id} · {b.name}</option>)}</select>
        <Btn variant="ghost" className="whitespace-nowrap shrink-0" onClick={review} data-testid="diary-review-btn"><CheckCircle2 className="h-4 w-4" />Mark reviewed</Btn>
      </div>
      {d && <p className="px-4 mt-2 text-[11px] text-[#6b7280]" data-testid="diary-last-review">{d.last_review ? `You last reviewed ${fmtDT(d.last_review)} — changes since are flagged.` : "Not yet reviewed."} {d.reviews.length > 0 && `${d.reviews.length} snapshot(s) for this date.`} Planned items are labelled; missing readings are never assumed normal.</p>}
      <ErrorNote error={error} />
      {loading && !d ? <Spinner /> : d && <div className="mt-4 px-4 pb-4 flex flex-col gap-4">
        {date === todayDublin() && <NeedsAttention />}
        {d.categories.map((c) => <Cat key={c.key + date} c={c} defaultOpen={false} />)}
        {d.accounts && can(me, "accounts.view") && <AccountsSection acc={d.accounts} reload={reload} />}
      </div>}
      {d?.personal?.length > 0 && <div className="px-4 py-3 no-print"><h2 className="text-xs font-bold uppercase text-[#6b7280]">My personal reminders (not in shared diary)</h2>{d.personal.map((t) => <p key={t.id} className="text-sm py-1">{fmtDT(t.due_at)} — {t.title}</p>)}</div>}
      {d && <Prefs open={prefs} onClose={() => setPrefs(false)} d={d} reload={reload} />}
    </div>
  );
}
