import { useState } from "react";
import { toast } from "sonner";
import { api, errMsg, eur, fmtDT } from "@/lib/api";
import { Badge, Btn, inputCls } from "@/components/Shell";

const DONE = { approve: "approved", decline: "declined", query: "queried", defer: "deferred", amend: "amended", resolve_query: "query resolved", reverse: "reversal created" };
const BY_STATUS = { potential: ["approve", "decline", "query", "defer", "amend"], pending: ["approve", "decline", "query", "defer", "amend"], needs_information: ["approve", "decline", "query", "defer", "amend"],
  deferred: ["approve", "decline", "query", "amend"], queried: ["resolve_query", "decline", "amend"], approved: ["amend", "decline"],
  exported: ["reverse"], posted: ["reverse"], reconciled: ["reverse"], transfer_uncertain: ["reverse"] };
const MARKABLE = ["potential", "pending", "needs_information", "queried", "deferred", "approved"];

export const decideCharge = (c, action, reason = "", amount) => api.post(`/accounts/candidates/${c.id}/decision`, { action, reason, amount: amount || undefined, version: c.version });

export function YardmanManual({ c, reload }) {
  const [ref, setRef] = useState("");
  const [open, setOpen] = useState(false);
  if (c.yardman_manual) {
    return <p className="text-xs text-[#374151]" data-testid="yardman-manual-mark">Entered in Yardman by hand — reported by the office, <b>not independently reconciled</b>
      {c.yardman_manual.reference ? ` · ref ${c.yardman_manual.reference}` : ""} · {c.yardman_manual.by_name || ""} {fmtDT(c.yardman_manual.at)}</p>;
  }
  if (!MARKABLE.includes(c.status)) return null;
  const save = async () => {
    try { await api.post(`/accounts/candidates/${c.id}/already-in-yardman`, { reference: ref, note: "" }); toast.success("Marked as already entered in Yardman (by hand)"); setOpen(false); reload(); }
    catch (e) { toast.error(errMsg(e)); }
  };
  return open ? (
    <div className="flex gap-2 items-center" data-testid="yardman-manual-form">
      <input className={inputCls} placeholder="Yardman reference (if you have it)" value={ref} onChange={(e) => setRef(e.target.value)} data-testid="yardman-manual-ref" />
      <Btn onClick={save} data-testid="yardman-manual-save">Save</Btn>
    </div>
  ) : <button className="text-xs font-semibold text-[#0B3D2E]" onClick={() => setOpen(true)} data-testid="yardman-manual-btn">Already in Yardman…</button>;
}

export function ChargeRow({ c, reload, rights, canManage }) {
  const [reason, setReason] = useState("");
  const [amount, setAmount] = useState("");
  const [open, setOpen] = useState(false);
  const act = async (action) => {
    try { await decideCharge(c, action, reason, amount); toast.success(`Charge ${DONE[action]}`); setOpen(false); reload(); }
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
          <Badge status={c.status} tone={c.status === "potential" ? "amber" : undefined}>{c.status === "potential" ? "to check" : c.status === "recorded_in_yardman_manual" ? "in Yardman (by hand)" : undefined}</Badge>{c.dup_status && c.dup_status !== "ready" && <Badge status={c.dup_status} />}
          {c.changed_since_review && <span className="text-[10px] font-bold text-[#d97706]">changed</span>}
        </div>
      </button>
      {open && (
        <div className="mt-2 space-y-2 ya-fade">
          {c.dup_matches?.length > 0 && <div className="text-xs rounded-lg bg-[#fef2f2] p-2">{c.dup_matches.map((m, i) => <div key={i}>{(m.kind || "").replace("_", " ")}: {m.external_id || m.id?.slice(0, 8)} {m.amount ? eur(m.amount) : ""} {m.entered_by || m.status || ""}</div>)}</div>}
          {c.query && <p className="text-xs">Query: {c.query}</p>}
          <input className={inputCls} placeholder="Reason (required to decline, query or defer)" value={reason} onChange={(e) => setReason(e.target.value)} data-testid="charge-reason-input" />
          {rights.includes("amend") && <input className={inputCls} placeholder="Amended amount €" value={amount} onChange={(e) => setAmount(e.target.value)} data-testid="charge-amount-input" />}
          <div className="flex flex-wrap gap-2">
            {(BY_STATUS[c.status] || []).filter((a) => rights.includes(a) && !(a === "approve" && (c.amount === null || c.amount === undefined || c.ready === false))).map((a) => (
              <Btn key={a} variant={a === "approve" ? "primary" : a === "decline" ? "danger" : "ghost"} onClick={() => act(a)} data-testid={`charge-${a}-btn`}>{a.replace("_", " ")}</Btn>
            ))}
          </div>
          {canManage && <YardmanManual c={c} reload={reload} />}
          <p className="text-[11px] text-[#6b7280]">Received {fmtDT(c.received_at)}{c.approved_at ? ` · approved ${fmtDT(c.approved_at)}` : ""}{c.posted_at ? ` · posted ${fmtDT(c.posted_at)}` : ""}. History: {(c.history || []).map((h) => h.action).join(" → ")}</p>
        </div>
      )}
    </div>
  );
}
