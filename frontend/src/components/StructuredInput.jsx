import { useEffect, useMemo, useRef, useState } from "react";
import { Plus, X, Search, Pencil, CalendarDays } from "lucide-react";
import { format, parseISO } from "date-fns";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { Calendar } from "@/components/ui/calendar";
import { toast } from "sonner";

export const STYPES = [
  { key: "peptizole", label: "Peptizole", fields: "dates" },
  { key: "antepsin", label: "Antepsin", fields: "dates" },
  { key: "oats_left", label: "Left their oats behind", fields: "none" },
  { key: "temperatures", label: "Temperatures", fields: "temperature" },
];
const BLUE = "#1a73e8";
export const emptyStructured = () => ({ open: false, type: null, q: "", entries: [], draft: { horse: null, hq: "", start: "", last: "", temp: "", note: "" } });
const tdef = (s) => STYPES.find((t) => t.key === s.type);

export function draftValid(s) {
  const t = tdef(s), d = s.draft;
  if (!t || !d.horse) return false;
  if (t.fields === "dates") return !!d.start && !!d.last && d.last >= d.start;
  if (t.fields === "temperature") { const v = parseFloat(String(d.temp).replace(",", ".")); return v >= 30 && v <= 45; }
  return true;
}
const toEntry = (d) => ({ horse_id: d.horse.id, horse_name: d.horse.name, start_date: d.start || undefined, last_date: d.last || undefined,
  temperature: d.temp ? parseFloat(String(d.temp).replace(",", ".")) : undefined, note: (d.note || "").trim() || undefined });
export const allEntries = (s) => [...s.entries, ...(draftValid(s) ? [toEntry(s.draft)] : [])];
export const draftBlocked = (s) => !!s.draft.horse && !draftValid(s);
const dm = (d) => (d ? `${d.slice(8, 10)}/${d.slice(5, 7)}` : "");
const baseLine = (t, e) => t.fields === "dates" ? `${e.horse_name} — ${dm(e.start_date)} to ${dm(e.last_date)}` : t.fields === "temperature" ? `${e.horse_name} — ${e.temperature}°` : e.horse_name;
export const entryLine = (t, e) => (e.note ? `${baseLine(t, e)} — ${e.note}` : baseLine(t, e));

export function StructuredBar({ onOpen, open }) {
  return (
    <button onClick={onOpen} className="shrink-0 w-full flex items-center gap-1.5 px-4 py-1.5 text-[14px] font-medium bg-white border-b border-black/5 active:bg-[#eef4fe]"
      style={{ color: BLUE }} data-testid="structured-bar" aria-expanded={open}>
      <Plus className="h-4 w-4" strokeWidth={2.5} />Add instruction or horse data
    </button>
  );
}

function rank(horses, q, skip) {
  const n = q.trim().toLowerCase();
  if (!n) return [];
  const out = [];
  for (const h of horses) {
    if (skip.has(h.id)) continue;
    const nm = (h.name || "").toLowerCase();
    const score = nm.startsWith(n) ? 0 : nm.split(/\s+/).some((w) => w.startsWith(n)) ? 1 : nm.includes(n) ? 2 : -1;
    if (score >= 0) out.push([score, h]);
  }
  return out.sort((a, b) => a[0] - b[0] || a[1].name.localeCompare(b[1].name)).slice(0, 6).map((x) => x[1]);
}

function HorsePicker({ horses, draft, onPick, onClear, skip, inputRef }) {
  const list = useMemo(() => rank(horses, draft.hq, skip), [horses, draft.hq, skip]);
  if (draft.horse) return (
    <div className="flex items-center justify-between h-9 px-3 rounded-lg bg-[#eef4fe] text-[15px]" data-testid="structured-horse-selected">
      <span className="font-medium truncate">{draft.horse.name}</span>
      <button onClick={onClear} aria-label="Change horse" data-testid="structured-horse-clear"><X className="h-4 w-4 text-[#667781]" /></button>
    </div>
  );
  return (
    <div className="relative">
      <input ref={inputRef} value={draft.hq} onChange={(e) => onPick(null, e.target.value)} placeholder="Horse" autoComplete="off" autoCapitalize="words"
        onKeyDown={(e) => { if (e.key === "Enter" && list[0]) { e.preventDefault(); onPick(list[0]); } }}
        className="w-full h-9 rounded-lg border border-[#d1d7db] px-3 text-[15px] focus:outline-none focus:border-[#1a73e8]" data-testid="structured-horse-input" />
      {draft.hq && (
        <div className="absolute z-30 left-0 right-0 mt-1 bg-white rounded-lg shadow-lg border border-black/5 overflow-hidden" data-testid="structured-horse-options">
          {list.length ? list.map((h) => (
            <button key={h.id} onMouseDown={(e) => e.preventDefault()} onClick={() => onPick(h)} className="block w-full text-left px-3 py-2 text-[15px] active:bg-[#eef4fe] hover:bg-[#f5f6f6]"
              data-testid={`structured-horse-option-${h.id}`}>{h.name}</button>
          )) : <p className="px-3 py-2 text-sm text-[#667781]" data-testid="structured-horse-none">No horse in the register matches</p>}
        </div>
      )}
    </div>
  );
}

function TypeSearch({ s, set }) {
  const ref = useRef();
  useEffect(() => { ref.current?.focus(); }, []);
  const n = s.q.trim().toLowerCase();
  const list = STYPES.filter((t) => !n || t.label.toLowerCase().includes(n));
  return (
    <div>
      <div className="flex items-center gap-2 h-9 rounded-lg bg-[#f0f2f5] px-3">
        <Search className="h-4 w-4 text-[#667781]" />
        <input ref={ref} value={s.q} onChange={(e) => set({ ...s, q: e.target.value })} placeholder="What do you want to add?"
          onKeyDown={(e) => { if (e.key === "Enter" && list[0]) set({ ...s, type: list[0].key }); }}
          className="flex-1 bg-transparent text-[15px] focus:outline-none" data-testid="structured-type-search" />
      </div>
      <div className="mt-1">
        {list.map((t) => (
          <button key={t.key} onClick={() => set({ ...s, type: t.key })} className="block w-full text-left px-2 py-2 text-[15px] rounded-md active:bg-[#eef4fe] hover:bg-[#f5f6f6]"
            data-testid={`structured-type-${t.key}`}>{t.label}</button>
        ))}
      </div>
    </div>
  );
}

function EntryList({ t, s, set, onEdit }) {
  if (!s.entries.length) return null;
  return (
    <div className="mb-2 rounded-lg bg-[#f7f8fa] px-2 py-1" data-testid="structured-entry-list">
      {s.entries.map((e, i) => (
        <div key={i} className="flex items-center gap-2 py-0.5 text-[14px] leading-5" data-testid={`structured-entry-${i}`}>
          <span className="flex-1 truncate">{entryLine(t, e)}</span>
          <button onClick={() => onEdit(i)} aria-label="Edit entry" data-testid={`structured-entry-edit-${i}`}><Pencil className="h-3.5 w-3.5 text-[#667781]" /></button>
          <button onClick={() => set({ ...s, entries: s.entries.filter((_, j) => j !== i) })} aria-label="Remove entry" data-testid={`structured-entry-remove-${i}`}><X className="h-4 w-4 text-[#667781]" /></button>
        </div>
      ))}
    </div>
  );
}

const fieldCls = "h-9 rounded-lg border border-[#d1d7db] px-2 text-[15px] bg-white focus:outline-none focus:border-[#1a73e8] w-full";

function DateField({ label, value, onChange, min, strong, testid }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="min-w-0">
      <span className={`block text-[12px] ${strong ? "font-bold text-[#b42318]" : "text-[#667781]"}`}>{label}</span>
      <Popover open={open} onOpenChange={setOpen}>
        <PopoverTrigger asChild>
          <button type="button" className={`${fieldCls} flex items-center justify-between text-left ${strong ? "border-[#b42318] border-2 font-semibold" : ""} ${value ? "text-[#111b21]" : "text-[#8696a0]"}`} data-testid={testid}>
            <span className="truncate">{value ? format(parseISO(value), "dd/MM/yyyy") : "Pick date"}</span><CalendarDays className="h-4 w-4 shrink-0 text-[#667781]" />
          </button>
        </PopoverTrigger>
        <PopoverContent className="w-auto p-0 z-[80]" align="start" data-testid={`${testid}-calendar`}>
          <Calendar mode="single" weekStartsOn={1} selected={value ? parseISO(value) : undefined} defaultMonth={value ? parseISO(value) : min ? parseISO(min) : undefined}
            disabled={min ? { before: parseISO(min) } : undefined}
            onSelect={(dt) => { if (dt) onChange(format(dt, "yyyy-MM-dd")); setOpen(false); }} />
        </PopoverContent>
      </Popover>
    </div>
  );
}

const insertAt = (list, e, at) => (at == null ? [...list, e] : [...list.slice(0, at), e, ...list.slice(at)]);

export function StructuredPanel({ s, set, horses }) {
  const horseRef = useRef(), tempRef = useRef(), noteRef = useRef();
  const t = tdef(s);
  const d = s.draft;
  const skip = useMemo(() => new Set(s.entries.map((e) => e.horse_id)), [s.entries]);
  const setD = (p) => set({ ...s, draft: { ...d, ...p } });
  const refocus = () => setTimeout(() => horseRef.current?.focus(), 30);
  const add = (state = s) => {
    if (!draftValid(state)) return;
    const nd = { horse: null, hq: "", start: state.draft.start, last: state.draft.last, temp: "", note: "" };  // dates carry over; change them per horse if needed
    set({ ...state, entries: insertAt(state.entries, toEntry(state.draft), state.draft.at), draft: nd });
    refocus();
  };
  const pick = (h, hq) => {
    if (!h) return setD({ hq });
    const next = { ...s, draft: { ...d, horse: h, hq: "" } };
    set(next);
    setTimeout(() => (t.fields === "temperature" ? tempRef : noteRef).current?.focus(), 30);
  };
  const edit = (i) => {
    if (draftBlocked(s)) { toast.warning(`Finish ${d.horse.name}'s details, or remove that horse, first`); return; }
    let list = s.entries, idx = i;
    if (draftValid(s)) { const at = d.at ?? list.length; list = insertAt(list, toEntry(d), at); if (at <= i) idx += 1; }  // keep the horse already being typed
    const e = list[idx];
    set({ ...s, entries: list.filter((_, j) => j !== idx),
      draft: { horse: { id: e.horse_id, name: e.horse_name }, hq: "", start: e.start_date || "", last: e.last_date || "", temp: e.temperature ?? "", note: e.note || "", at: idx } });
  };
  const changeType = () => {
    if ((s.entries.length || d.horse) && !window.confirm("Change type? The horses you've added will be cleared.")) return;
    set({ ...s, type: null, entries: [], q: "", draft: emptyStructured().draft });
  };
  return (
    <div className="shrink-0 relative z-20 bg-white border-b border-black/5 px-3 py-2 shadow-sm" data-testid="structured-panel">
      {!t ? <TypeSearch s={s} set={set} /> : (
        <div>
          <div className="flex items-center justify-between mb-1.5">
            <span className="text-[15px] font-semibold" data-testid="structured-type-title">{t.label}</span>
            <button onClick={changeType} className="text-[13px]" style={{ color: BLUE }} data-testid="structured-change-type">Change</button>
          </div>
          <EntryList t={t} s={s} set={set} onEdit={edit} />
          <HorsePicker horses={horses} draft={d} onPick={pick} onClear={() => { setD({ horse: null, hq: "" }); refocus(); }} skip={skip} inputRef={horseRef} />
          {t.fields === "dates" && (
            <div className="grid grid-cols-2 gap-3 mt-2">
              <DateField label="Start date" value={d.start} onChange={(v) => setD({ start: v, last: d.last && d.last < v ? "" : d.last })} testid="structured-start-date" />
              <DateField label="Last date" strong value={d.last} min={d.start || undefined} onChange={(v) => setD({ last: v })} testid="structured-last-date" />
            </div>
          )}
          {t.fields === "temperature" && (
            <div className="flex items-center gap-2 mt-2">
              <input ref={tempRef} type="text" inputMode="decimal" pattern="[0-9]*[.,]?[0-9]*" value={d.temp} placeholder="Temperature °C"
                onChange={(e) => setD({ temp: e.target.value.replace(/[^0-9.,]/g, "") })} onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); add(); } }}
                className={fieldCls} data-testid="structured-temperature-input" />
              <span className="text-[15px] text-[#667781]">°C</span>
            </div>
          )}
          <input ref={noteRef} value={d.note} onChange={(e) => setD({ note: e.target.value.slice(0, 200) })} placeholder={t.fields === "dates" ? "Note (optional)" : "Note (optional), e.g. left 2 scoops"} autoCapitalize="sentences"
            onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); add(); } }} className={`${fieldCls} mt-2`} data-testid="structured-note-input" />
          <button onClick={() => add()} disabled={!draftValid(s)} className="mt-2 text-[14px] font-medium disabled:opacity-40" style={{ color: BLUE }} data-testid="structured-add-to-list">+ Add horse to list</button>
        </div>
      )}
    </div>
  );
}
