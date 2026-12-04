import { useState } from "react";
import { toast } from "sonner";
import { api, errMsg, useFetch, fmtDT } from "@/lib/api";
import { PageHeader, Badge, Spinner, Section, Btn, Card, inputCls } from "@/components/Shell";
import { useMe, can } from "@/App";

export default function Racing() {
  const me = useMe();
  const { data, loading, reload } = useFetch("/racing/races");
  const { data: horses } = useFetch("/horses");
  const [nr, setNr] = useState({ course: "", race_name: "", date: "" });
  const [add, setAdd] = useState({});
  const m = can(me, "racing.manage");
  const act = async (id, a, body = {}) => { try { await api.post(`/racing/entries/${id}/${a}`, body); toast.success("Updated"); reload(); } catch (e) { toast.error(errMsg(e)); } };
  const addRace = async () => { try { await api.post("/racing/races", nr); reload(); } catch (e) { toast.error(errMsg(e)); } };
  return (
    <div className="max-w-[760px] mx-auto pb-safe" data-testid="racing-page">
      <PageHeader title="Racing, gallops & entries" subtitle="Planned ≠ confirmed. No automatic eligibility or external submission." />
      {m && <Section title="Add race"><Card className="grid grid-cols-3 gap-2">
        <input className={inputCls} placeholder="Course" value={nr.course} onChange={(e) => setNr({ ...nr, course: e.target.value })} data-testid="race-course" />
        <input className={inputCls} placeholder="Race" value={nr.race_name} onChange={(e) => setNr({ ...nr, race_name: e.target.value })} data-testid="race-name" />
        <input type="date" className={inputCls} value={nr.date} onChange={(e) => setNr({ ...nr, date: e.target.value })} data-testid="race-date" />
        <Btn className="col-span-3" onClick={addRace} data-testid="race-add-btn">Add to calendar</Btn></Card></Section>}
      <Section title="Calendar">{loading && !data ? <Spinner /> : (data || []).map((r) => (
        <Card key={r.id} className="mb-3 space-y-2" data-testid={`race-${r.id}`}>
          <div className="flex justify-between"><b>{r.course} — {r.race_name}</b><span className="text-sm">{r.date} · {r.jurisdiction}</span></div>
          {r.entries.map((e) => (
            <div key={e.id} className="border-t pt-2 text-sm space-y-1" data-testid={`entry-${e.id}`}>
              <div className="flex items-center gap-2"><b className="flex-1">{e.horse_name}</b><Badge status={e.status} /><Badge tone={e.validated_by_office ? "green" : "amber"}>{e.validated_by_office ? "office validated" : "not validated"}</Badge></div>
              <p className="text-xs text-[#92400e]">Eligibility: {e.eligibility}</p>
              {m && <div className="flex flex-wrap gap-1.5">
                {me.role === "racing_office" && !e.validated_by_office && <Btn variant="ghost" onClick={() => act(e.id, "validate")} data-testid={`entry-validate-${e.id}`}>Validate</Btn>}
                {["enter", "reserve", "declare", "ran"].map((a) => <Btn key={a} variant="outline" onClick={() => act(e.id, a)} data-testid={`entry-${a}-${e.id}`}>{a}</Btn>)}
                <Btn variant="danger" onClick={() => { const reason = prompt("Withdrawal reason?"); if (reason) act(e.id, "withdraw", { reason }); }} data-testid={`entry-withdraw-${e.id}`}>withdraw</Btn>
              </div>}
              {Object.entries(e.checklist || {}).map(([sec, items]) => <div key={sec} className="text-xs"><b>{sec.replace("_", " ")}:</b> {items.map((it, i) => (
                <label key={i} className="mr-3 inline-flex gap-1"><input type="checkbox" checked={it.done} disabled={!m} onChange={() => act(e.id, "checklist", { section: sec, index: i, done: !it.done })} />{it.item}</label>))}</div>)}
              {m && <input className={inputCls} placeholder="Jockey feedback" defaultValue={e.jockey_feedback} onBlur={(ev) => ev.target.value !== e.jockey_feedback && act(e.id, "feedback", { text: ev.target.value })} />}
            </div>))}
          {m && <div className="flex gap-2"><select className={inputCls} value={add[r.id] || ""} onChange={(ev) => setAdd({ ...add, [r.id]: ev.target.value })}><option value="">Suggest a horse…</option>{(horses || []).map((h) => <option key={h.id} value={h.id}>{h.name}</option>)}</select>
            <Btn variant="ghost" disabled={!add[r.id]} onClick={() => api.post("/racing/entries", { race_id: r.id, horse_id: add[r.id] }).then(reload)}>Add</Btn></div>}
          <p className="text-[10px] text-[#6b7280]">Source: {r.source || "manual"} · created {fmtDT(r.created_at)}</p>
        </Card>))}</Section>
    </div>
  );
}
