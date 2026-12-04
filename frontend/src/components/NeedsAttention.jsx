import { Link } from "react-router-dom";
import { toast } from "sonner";
import { AlertCircle } from "lucide-react";
import { api, errMsg, useFetch } from "@/lib/api";
import { Btn } from "@/components/Shell";
import ProposalCard from "@/components/ProposalCard";
import { useMe, can } from "@/App";

function ActivityItem({ a, kind, reason, reload }) {
  const verify = async () => {
    try { await api.post(`/activities/${a.id}/verify`); toast.success("Verified — now an official record"); reload(); } catch (e) { toast.error(errMsg(e)); }
  };
  return (
    <div className="rounded-xl border border-[#e5e7eb] bg-white p-3" data-testid={`attention-activity-${a.id}`}>
      <p className="text-sm"><Link to={`/horses/${a.horse_id}`} className="font-bold">{a.horse_names?.join(", ")}</Link> {a.text}</p>
      <p className="text-xs text-[#6b7280] mt-0.5">{reason} · {a.reported_by ? `reported by ${a.reported_by}` : "from chat"}{a.when_label ? ` · ${a.when_label}` : ""}</p>
      {kind === "verify_activity" && <Btn className="mt-2" onClick={verify} data-testid={`attention-verify-${a.id}`}>Verify</Btn>}
    </div>
  );
}

export function NeedsAttention() {
  const me = useMe();
  const { data, reload } = useFetch("/attention");
  const { data: staff } = useFetch("/staff");
  if (!data?.length) return null;
  return (
    <section className="mx-4 mt-4 rounded-2xl border-2 border-[#d97706] bg-[#fffbeb] p-3" data-testid="needs-attention">
      <h2 className="flex items-center gap-2 text-base font-bold text-[#92400e]"><AlertCircle className="h-5 w-5" />Needs attention ({data.length})</h2>
      <p className="text-xs text-[#92400e] mb-2">Only things the app couldn't safely record on its own. Everything else from the chats is already filed.</p>
      <div className="flex flex-col gap-2">
        {data.map((x, i) => x.activity ? <ActivityItem key={x.activity.id + x.kind} a={x.activity} kind={x.kind} reason={x.reason} reload={reload} /> : (
          <div key={x.proposal.id + i} data-testid={`attention-item-${x.proposal.id}-${x.proposal.items[0].idx}`}>
            <p className="text-xs font-semibold text-[#92400e]">{x.reason}</p>
            <p className="text-xs text-[#6b7280] italic mb-1">“{x.proposal.source_text?.slice(0, 160)}”</p>
            <ProposalCard proposal={{ ...x.proposal, canManage: can(me, "tasks.manage_all") || x.kind === "verify_proposal" }} staff={staff} onChange={reload}
              mine={x.proposal.author_id === me.user_id} />
          </div>))}
      </div>
    </section>
  );
}
