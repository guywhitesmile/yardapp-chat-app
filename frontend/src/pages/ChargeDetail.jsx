import { useState } from "react";
import { useParams, useNavigate } from "react-router-dom";
import { toast } from "sonner";
import { errMsg, useFetch, fmtDT } from "@/lib/api";
import { Spinner, ErrorNote } from "@/components/Shell";
import { useMe, can } from "@/App";
import { Page, Big, Back, Bubble, KV } from "@/components/v3";
import { decideCharge, YardmanManual } from "@/components/ChargeRow";
import { blocker } from "@/pages/AccountsDaily";

const STATUS = { potential: "To check", pending: "To approve", needs_information: "Needs information", queried: "Queried", deferred: "Deferred", approved: "Approved",
  rejected: "Declined", recorded_in_yardman_manual: "Entered in Yardman by hand", exported: "Exported" };

function Actions({ c, rights, reload, me }) {
  const [mode, setMode] = useState(null);
  const [text, setText] = useState("");
  const act = async (a) => { try { await decideCharge(c, a, text, a === "amend" ? text : undefined); toast.success("Saved"); setMode(null); setText(""); reload(); } catch (e) { toast.error(errMsg(e)); } };
  const open = ["potential", "pending", "needs_information", "deferred", "queried"].includes(c.status);
  const b = blocker(c);
  return (<div className="mt-4">
    {open && <div className="flex gap-2 items-center">
      <button className="h-[38px] px-4 rounded-full border border-[#E5E7EB] text-[14px] font-semibold" onClick={() => setMode(mode === "more" ? null : "more")} data-testid="charge-more-btn">More</button>
      {rights.includes("query") && c.status !== "queried" && <button className="h-[38px] px-4 rounded-full border border-[#E5E7EB] text-[14px] font-semibold" onClick={() => setMode("query")} data-testid="charge-detail-query-btn">Query</button>}
      {rights.includes("approve") && c.status !== "queried" && <button disabled={!!b} className="ml-auto h-[38px] px-7 rounded-full bg-[#0B3D2E] text-white text-[14px] font-semibold disabled:opacity-35" onClick={() => act("approve")} data-testid="charge-detail-approve-btn">Approve</button>}
    </div>}
    {b && open && <p className="text-[13px] text-[#B45309] font-semibold mt-2" data-testid="charge-detail-blocker">{b[1]}</p>}
    {mode === "more" && <div className="flex flex-wrap gap-2 mt-3" data-testid="charge-more-menu">
      {[["decline", "Decline"], ["defer", "Defer"], ["amend", "Amend amount"], ...(c.status === "queried" ? [["resolve_query", "Resolve query"]] : [])].filter(([a]) => rights.includes(a)).map(([a, l]) =>
        <button key={a} className="h-[34px] px-4 rounded-full bg-[#F3F4F6] text-[14px] font-semibold" onClick={() => setMode(a)} data-testid={`charge-more-${a}`}>{l}</button>)}
    </div>}
    {mode && mode !== "more" && <div className="flex gap-2 mt-3">
      <input autoFocus className="flex-1 h-10 rounded-full bg-[#F3F4F6] px-4 text-[14px]" placeholder={mode === "amend" ? "Confirmed amount €" : "Reason"} value={text} onChange={(e) => setText(e.target.value)} data-testid="charge-detail-input" />
      <button disabled={!text.trim()} className="h-10 px-4 rounded-full bg-[#0B3D2E] text-white text-[14px] font-semibold disabled:opacity-40" onClick={() => act(mode)} data-testid="charge-detail-send">Save</button>
    </div>}
    {can(me, "accounts.manage") && <div className="mt-4"><YardmanManual c={c} reload={reload} /></div>}
  </div>);
}

export default function ChargeDetail() {
  const { id } = useParams();
  const nav = useNavigate();
  const me = useMe();
  const { data: c, error, loading, reload } = useFetch(`/accounts/candidates/${id}`, [id]);
  const { data: op } = useFetch(c?.op_id ? `/operations/${c.op_id}` : null, [c?.op_id]);
  const rights = useFetch("/accounts/rights").data?.mine || [];
  if (loading && !c) return <Spinner />;
  if (!c) return <ErrorNote error={error} />;
  const il = c.invoice_line || c.invoice_matches?.[0];
  return (
    <Page testid="charge-detail-page">
      <Back label="Accounts" />
      <p className="mt-2.5 text-[14px] text-[#6B7280]">{c.horse_name}</p>
      <Big small>{c.description}</Big>
      <div className={`text-[34px] font-extrabold tracking-[-0.02em] mt-1.5 mb-3 ${c.amount == null ? "text-[#9CA3AF]" : ""}`} data-testid="charge-detail-amount">{c.amount == null ? "No amount yet" : `€${Number(c.amount).toFixed(2)}`}</div>
      {(op?.evidence || []).filter((e, i, a) => e.hidden || a.findIndex((x) => x.message_id === e.message_id) === i).map((e, i) => <Bubble key={i} who={e.hidden ? "From a group you're not in" : `${e.who || "Someone"} · ${e.where || ""} · ${fmtDT(e.at)}`}>{e.hidden ? "Message hidden" : e.text}</Bubble>)}
      {!op?.evidence?.length && c.source_message && <Bubble who={fmtDT(c.source_message.created_at)}>{c.source_message.text}</Bubble>}
      <div className="mt-3">
        <KV k="Service date">{c.service_date}</KV>
        <KV k="Invoice">{il ? `${il.supplier_name || il.supplier_norm || "Supplier"} · ${il.description || ""} ${il.amount ? `€${il.amount}` : ""}` : "None matched yet"}</KV>
        {c.rule && <KV k="Rate">{c.rule.name} ({c.rule.office_signed_off ? "signed off" : "needs sign-off"})</KV>}
        <KV k="Owner">{c.account_name || "Not allocated"}{c.share && c.share !== "1" ? ` · ${Number(c.share) * 100}%` : " · 100%"}</KV>
        <KV k="Activity">{op ? (op.verification === "verified" ? "Verified" : "Staff-reported · not verified") : "—"}</KV>
        <KV k="Status">{STATUS[c.status] || c.status}</KV>
        <KV k="Yardman">{c.yardman_manual ? "Entered by hand (reported, not reconciled)" : "Not checked — not connected"}</KV>
        <KV k="History" last>{(c.history || []).slice(-3).map((h) => `${h.action.replaceAll("_", " ")} ${fmtDT(h.at)}`).join(" · ") || "—"}</KV>
      </div>
      {c.dup_matches?.length > 0 && <p className="text-[13px] text-[#B45309] font-semibold mt-2" data-testid="charge-detail-dups">Possible duplicate of {c.dup_matches.length} other record{c.dup_matches.length > 1 ? "s" : ""}: {c.dup_matches.map((m) => m.external_id || m.description || (m.id || "").slice(0, 8)).join(", ")}</p>}
      <Actions c={c} rights={rights} reload={reload} me={me} />
      {op && <button className="mt-6 text-[14px] font-semibold text-[#0B3D2E]" onClick={() => nav(`/horses/${op.horse_ids?.[0]}`)} data-testid="charge-detail-horse-link">Open {c.horse_name}</button>}
    </Page>
  );
}
