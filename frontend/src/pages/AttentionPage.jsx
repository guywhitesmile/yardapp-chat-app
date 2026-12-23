import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { toast } from "sonner";
import { api, errMsg, useFetch, fmtDT, todayDublin } from "@/lib/api";
import { Spinner } from "@/components/Shell";
import ProposalCard from "@/components/ProposalCard";
import { Reply } from "@/components/NeedsAttention";
import { useMe, can } from "@/App";
import { Page, Back, Bubble } from "@/components/v3";

function Clarify({ x, reload, staff }) {
  const me = useMe();
  const [adv, setAdv] = useState(false);
  const p = x.plain;
  return (<div data-testid={`attention-item-${x.proposal.id}-${x.proposal.items[0].idx}`}>
    <h2 className="text-[20px] font-bold tracking-[-0.01em] leading-snug mt-2.5" data-testid="attention-question">{p.still_needed[0] || "Is this right?"}</h2>
    {p.still_needed.length > 1 && <p className="text-[15px] text-[#374151] mt-1">{p.still_needed.slice(1).join(" ")}</p>}
    <div className="mt-4"><Bubble who={`${p.author || "Someone"} · ${fmtDT(p.at)}`}>{p.message}</Bubble></div>
    {p.conversation.map((c, i) => <div key={i} className="flex justify-end"><div className="bg-[#EEF4F1] rounded-[18px_18px_6px_18px] px-3.5 py-2 text-[15px] mt-2 max-w-[85%]"><small className="block text-[12px] text-[#6B7280] font-semibold">{c.name}</small>{c.text}</div></div>)}
    <div className="mt-4 text-[14px] text-[#374151] leading-relaxed" data-testid="attention-understood">
      {p.medical ? <><b className="font-semibold">{p.label}:</b> {p.reported || p.summary}<br />
        <span className="text-[#B45309] font-semibold" data-testid="attention-stage">{p.stage} — nothing is given from it until a vet or trainer confirms it.</span></>
        : <><b className="font-semibold">Understood:</b> {p.summary}</>}
    </div>
    <div className="mt-4"><Reply x={x} reload={reload} /></div>
    {(can(me, "tasks.manage_all") || can(me, "treat.authorise")) && <button type="button" className="mt-3 text-[13px] text-[#0B3D2E] font-semibold" onClick={() => setAdv(!adv)} data-testid="attention-advanced">{adv ? "Hide details" : "Edit details"}</button>}
    {adv && <ProposalCard proposal={{ ...x.proposal, canManage: true }} staff={staff} onChange={reload} mine={x.proposal.author_id === me.user_id} />}
  </div>);
}

function Activity({ x, reload }) {
  const a = x.activity;
  const verify = async () => { try { await api.post(`/activities/${a.id}/verify`); toast.success("Verified"); reload(); } catch (e) { toast.error(errMsg(e)); } };
  return (<div data-testid={`attention-activity-${a.id}`}>
    <h2 className="text-[20px] font-bold leading-snug mt-2.5">{x.kind === "verify_activity" ? "Was this vet work done as reported?" : "Was this vet work done?"}</h2>
    <p className="text-[15px] mt-3"><Link to={`/horses/${a.horse_id}`} className="font-bold">{a.horse_names?.join(", ")}</Link> — {a.text}</p>
    <p className="text-[13px] text-[#6B7280] mt-1">{x.reason}{a.reported_by ? ` · ${a.reported_by}` : ""}</p>
    {x.kind === "verify_activity" && <button className="mt-4 h-[38px] px-6 rounded-full bg-[#0B3D2E] text-white text-[14px] font-semibold" onClick={verify} data-testid={`attention-verify-${a.id}`}>Verify</button>}
  </div>);
}

const Conflict = ({ x }) => (<div data-testid={`attention-conflict-${x.op.id}`}>
  <h2 className="text-[20px] font-bold leading-snug mt-2.5">{x.reason}</h2>
  <p className="text-[15px] mt-3">{x.op.title} · {x.op.occurred_date || ""}</p>
  <p className="text-[13px] text-[#6B7280] mt-1">Open the horse's record to see both messages. Nothing has been changed automatically.</p>
</div>);

const CONCERN = { completed_unconfirmed: "Done, not confirmed", missing_result: "Result missing", cancellation: "Possible cancellation", reschedule: "Possible reschedule",
  unrecorded_administration: "Medication given, not confirmed", medication_conflict: "Medication conflict", missing_charge: "Possible missing charge",
  possible_duplicate: "Possible duplicate", unrecorded_visit: "Visit not recorded", transport_discrepancy: "Transport difference", other: "To check" };

export function Suggestions({ data, reload }) {
  const act = async (fp, action) => {
    const note = action === "not_material" ? window.prompt("Why is this not needed?") : "";
    if (note === null || (action === "not_material" && note.trim().length < 3)) { if (note !== null) toast.error("Give a short reason"); return; }
    try { await api.post(`/intelligence/suggestions/${fp}/review`, { action, note }); reload(); } catch (e) { toast.error(errMsg(e)); }
  };
  if (!data?.length) return null;
  return (
    <section className="mt-6" data-testid="intel-suggestions">
      <p className="text-[12px] font-bold uppercase tracking-[0.05em] text-[#6B7280]">From conversations — not yet recorded</p>
      {data.map((s) => (
        <div key={s.fp} className="py-3 border-b border-[#ECEEF0]" data-testid={`intel-suggestion-${s.fp}`}>
          <p className="text-[12px] font-bold uppercase tracking-[0.04em] text-[#B45309]" data-testid={`intel-concern-${s.fp}`}>{CONCERN[s.concern] || CONCERN.other}{s.horse_name && <span className="text-[#18261e]" data-testid={`intel-horse-name-${s.fp}`}> · {s.horse_name}</span>}</p>
          <p className="text-[15px] font-semibold text-[#18261e]">{s.summary}</p>
          <p className="text-[13px] text-[#6B7280]">{s.category}{s.horse_id ? "" : ` · horse not identified (“${s.horse_mention || "?"}”)`} · chat says {s.finding_status} · no matching record yet · {fmtDT(s.created_at)}</p>
          {s.evidence?.map((e, k) => (
            <blockquote key={k} className="mt-1.5 pl-2.5 border-l-2 border-[#E5E7EB] text-[13px] text-[#374151]" data-testid={`intel-evidence-${s.fp}-${k}`}>
              “{e.text}”<span className="text-[#9CA3AF]"> — {e.by || "chat"}, {fmtDT(e.at)}</span>
            </blockquote>))}
          {s.suggested_action && <p className="text-[13.5px] text-[#18261e] mt-1" data-testid={`intel-action-${s.fp}`}>Suggested: {s.suggested_action}</p>}
          {s.horse_id && <Link to={`/horses/${s.horse_id}`} className="text-[13px] font-semibold text-[#1f8a44] mr-4" data-testid={`intel-horse-${s.fp}`}>Horse record ›</Link>}
          {s.channel_ids?.[0] && <Link to={`/chat/${s.channel_ids[0]}?m=${s.message_ids[0]}`} className="text-[13px] font-semibold text-[#1f8a44]" data-testid={`intel-open-${s.fp}`}>Open in chat ›</Link>}
          <div className="flex gap-2 mt-2">
            <button onClick={() => act(s.fp, "recorded_via_form")} className="h-8 px-3 rounded-full bg-[#1f3a2e] text-white text-[13px] font-semibold" data-testid={`intel-recorded-${s.fp}`}>Recorded with the form</button>
            <button onClick={() => act(s.fp, "not_material")} className="h-8 px-3 rounded-full bg-[#F3F4F6] text-[13px] font-semibold" data-testid={`intel-dismiss-${s.fp}`}>Not needed</button>
          </div>
        </div>
      ))}
    </section>
  );
}

export default function AttentionPage() {
  const [qp] = useSearchParams();
  const day = qp.get("date") || todayDublin();
  const live = !day || day === todayDublin();  // the open questions are today's; a past day shows only that day's findings
  const { data, loading, reload } = useFetch(live ? "/attention" : null, [live]);
  const me = useMe();
  const okS = can(me, "meds.manage");
  const { data: sug, reload: reloadS } = useFetch(okS ? `/intelligence/suggestions${day ? `?date=${day}` : ""}` : null, [okS, day]);
  const { data: staff } = useFetch("/staff");
  const [i, setI] = useState(0);
  const items = data || [];
  const x = items[Math.min(i, items.length - 1)];
  const horse = x?.plain?.horses?.join(", ") || x?.activity?.horse_names?.join(", ") || x?.op?.title || "";
  return (
    <Page testid="attention-page">
      <Back to="/dailies" label="Dailies" />
      {!live && <p className="text-[15px] font-semibold text-[#18261e] mt-3" data-testid="attention-date">{new Date(`${day}T12:00:00Z`).toLocaleDateString("en-IE", { weekday: "short", day: "numeric", month: "short", year: "numeric" })}</p>}
      {live && loading && !data ? <Spinner /> : !items.length ? (sug?.length ? null : <p className="text-[17px] font-semibold mt-8" data-testid="attention-empty">Nothing needs you right now.</p>) : <>
        <div className="flex items-center justify-between mt-3.5">
          <p className="text-[14px] text-[#6B7280]" data-testid="attention-position">{horse} · {Math.min(i, items.length - 1) + 1} of {items.length}</p>
          <div className="flex gap-1">
            <button disabled={i === 0} onClick={() => setI(i - 1)} className="h-8 w-8 grid place-items-center rounded-full bg-[#F3F4F6] disabled:opacity-30" aria-label="Previous" data-testid="attention-prev"><ChevronLeft className="h-4 w-4" /></button>
            <button disabled={i >= items.length - 1} onClick={() => setI(i + 1)} className="h-8 w-8 grid place-items-center rounded-full bg-[#F3F4F6] disabled:opacity-30" aria-label="Next" data-testid="attention-next"><ChevronRight className="h-4 w-4" /></button>
          </div>
        </div>
        {x.proposal ? <Clarify key={x.proposal.id + x.proposal.items[0].idx} x={x} reload={reload} staff={staff} /> : x.activity ? <Activity x={x} reload={reload} /> : <Conflict x={x} />}
      </>}
      <Suggestions data={sug} reload={reloadS} />
    </Page>
  );
}
