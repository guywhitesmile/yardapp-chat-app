import { toast } from "sonner";
import { api, errMsg, useFetch, fmtDT } from "@/lib/api";
import { PageHeader, Badge, Spinner, Section, Btn, Card } from "@/components/Shell";
import { useMe, can } from "@/App";

export default function Travel() {
  const me = useMe();
  const { data, loading, reload } = useFetch("/trips");
  const m = can(me, "travel.manage");
  const act = async (t, a, body = {}) => { try { await api.post(`/trips/${t.id}/${a}`, body); toast.success(a === "change" ? "Change confirmed — assigned staff notified" : `Trip ${a} confirmed`); reload(); } catch (e) { toast.error(errMsg(e)); } };
  return (
    <div className="max-w-[760px] mx-auto pb-safe" data-testid="travel-page">
      <PageHeader title="Travel & movements" subtitle="Location changes only on confirmed actual departure/arrival. No external bookings made." />
      <Section title="Trips">{loading && !data ? <Spinner /> : (data || []).map((t) => (
        <Card key={t.id} className="mb-3 space-y-2" data-testid={`trip-${t.id}`}>
          <div className="flex items-center gap-2"><b className="flex-1">{t.name}</b><Badge status={t.status} /><Badge tone="grey">{t.movement_kind}</Badge></div>
          <p className="text-sm">Depart {fmtDT(t.depart_at)} · return {fmtDT(t.return_at)} · {t.vehicle} · coordinator {t.coordinator_name}</p>
          <p className="text-sm">{t.itinerary}</p>
          <p className="text-sm">Horses: {t.horses.map((h) => h.name).join(", ")} · Staff: {t.staff.map((s) => s.name).join(", ")}</p>
          <div className="text-sm" data-testid="trip-bookings">{(Array.isArray(t.bookings) ? t.bookings : []).map((b, i) => <p key={i}>{b.type}: {b.restricted ? <i className="text-[#6b7280]">restricted</i> : `${b.ref} — ${b.details}`}</p>)}</div>
          <div className="text-xs">{(Array.isArray(t.checklist) ? t.checklist : []).map((c, i) => <label key={i} className="mr-3 inline-flex gap-1"><input type="checkbox" checked={c.done} disabled={!m} onChange={() => act(t, "checklist", { index: i, done: !c.done })} />{c.item}</label>)}</div>
          {m && <div className="flex flex-wrap gap-2">
            {t.status === "planned" && <Btn onClick={() => act(t, "depart")} data-testid={`trip-depart-${t.id}`}>Confirm departure</Btn>}
            {t.status === "departed" && <Btn onClick={() => act(t, "arrive")} data-testid={`trip-arrive-${t.id}`}>Confirm arrival</Btn>}
            {t.status === "arrived" && <Btn onClick={() => act(t, "return")} data-testid={`trip-return-${t.id}`}>Confirm return home</Btn>}
            <Btn variant="ghost" onClick={() => { const v = prompt("New itinerary / change details?", t.itinerary); if (v) act(t, "change", { itinerary: v, version: t.version }); }} data-testid={`trip-change-${t.id}`}>Change itinerary</Btn>
          </div>}
          {t.changes?.length > 0 && <p className="text-[11px] text-[#6b7280]">{t.changes.length} confirmed change(s)</p>}
        </Card>))}</Section>
    </div>
  );
}
