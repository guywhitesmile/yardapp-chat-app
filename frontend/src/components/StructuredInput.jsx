import { useEffect, useMemo, useRef, useState } from "react";
import { flushSync } from "react-dom";
import { Minus, Plus, X, Search, Pencil, CalendarDays, Pill, Tablets, Syringe, Wheat, Thermometer, UtensilsCrossed, Trophy, Stethoscope, Footprints, Scale, Bandage, ScanSearch, BriefcaseMedical, Scissors, Hammer, ClipboardList } from "lucide-react";

const TYPE_ICON = { peptizole: Pill, antepsin: Tablets, antibiotics: Syringe, other_medication: BriefcaseMedical, oats_left: Wheat, leavers: UtensilsCrossed,
  temperatures: Thermometer, going_racing: Trophy, vet_board: Stethoscope, stomach_scope: ScanSearch, trot_up: Footprints, weights: Scale,
  bandages: Bandage, clipping: Scissors, farrier: Hammer };
import { format, parseISO, addDays } from "date-fns";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { Calendar } from "@/components/ui/calendar";
import { toast } from "sonner";
import { useFetch, api, errMsg, todayDublin } from "@/lib/api";
import { FieldScreen } from "@/components/FieldScreen";

export const STYPES = [
  { key: "peptizole", label: "Peptizole", fields: "dates" },
  { key: "antepsin", label: "Antepsin", fields: "dates" },
  { key: "oats_left", label: "Left their oats behind", fields: "oats" },
  { key: "temperatures", label: "Temperatures", fields: "temperature" },
  { key: "antibiotics", label: "Antibiotics", fields: "dates", aliases: ["antibiotic", "doxivet", "wondercef"] },
  { key: "leavers", label: "Leavers", fields: "leavers", aliases: ["leaver", "left feed", "scoops"] },
  { key: "going_racing", label: "Going Racing", fields: "racing", aliases: ["racing", "runners", "declared", "lorry", "transport"] },
];
export const ANTIBIOTICS = ["Doxivet", "Wondercef", "Baytril"];
const LEFT = ["1/2", "1", "2", "3"];
export const scoops = (a) => `${a} scoop${a === "2" || a === "3" ? "s" : ""}`;
const BLUE = "#2f6b4f";
const todayISO = () => new Date().toLocaleDateString("en-CA", { timeZone: "Europe/Dublin" });
// The chat categories beyond the first four come from the server (fields, search words, this person's most used), kept on the phone.
let REG = (() => { try { return JSON.parse(localStorage.getItem("ya_stypes") || "null"); } catch { return null; } })() || { top: STYPES.map((t) => t.key), forms: {}, products: [] };
const allTypes = () => [...STYPES, ...Object.entries(REG.forms || {}).map(([key, f]) => ({ key, label: f.label, fields: "form", form: f.fields, aliases: f.aliases || [] }))];
export const typeDef = (key) => allTypes().find((t) => t.key === key);
export function useStructuredTypes() {
  const [reg, setReg] = useState(REG);
  useEffect(() => {
    import("@/lib/api").then(({ api }) => api.get("/structured/types")).then((r) => { REG = r.data; try { localStorage.setItem("ya_stypes", JSON.stringify(r.data)); } catch { /* full */ } setReg(r.data); }).catch(() => {});
  }, []);
  return reg;
}
const shown = (f, v) => Object.entries(f.show || {}).every(([k, opts]) => opts.includes(v[k]));
const formDefaults = (t) => Object.fromEntries((t?.form || []).flatMap((f) => (f.kind === "date" && f.req ? [[f.k, todayISO()]] : f.default ? [[f.k, f.default]] : [])));
const fieldName = (f) => f.label || f.options.join(" or ");
function formProblems(t, v) {
  const out = [];
  for (const f of t.form) {
    if (!shown(f, v)) continue;
    const x = v[f.k];
    if (x === undefined || x === null || x === "") { if (f.req) out.push(fieldName(f)); continue; }
    if (f.kind === "number") { const n = parseFloat(String(x).replace(",", ".")); if (!(n >= f.min && n <= f.max)) out.push(`${fieldName(f)} ${f.min}–${f.max}`); }
    if (f.after && v[f.after] && x < v[f.after]) out.push(`${fieldName(f)} after start`);
  }
  return out;
}
export function draftProblems(s) {
  const t = tdef(s), d = s.draft;
  if (!t || !d.horse) return [];
  if (t.fields === "form") return formProblems(t, d.v || {});
  if (t.fields === "dates" && t.key === "peptizole" && d.mode === "race") return [...(!d.race ? ["Race date"] : []), ...(!d.days ? ["Number of days"] : [])];
  const ab = t.key === "antibiotics" && !d.product ? ["Antibiotic"] : [];
  if (t.fields === "dates") return [...ab, ...(!d.start ? ["Start date"] : []), ...(!d.last ? (t.key === "antibiotics" ? [] : ["Last date"]) : d.start && d.last < d.start ? ["Last date after start"] : [])];
  const tempOk = () => { const v = parseFloat(String(d.temp).replace(",", ".")); return v >= 30 && v <= 45; };
  if (t.fields === "leavers") return [...(!d.left ? ["Amount left"] : []), ...(d.temp && !tempOk() ? ["Temperature 30–45 °C"] : [])];
  if (t.fields === "oats") return d.temp && !tempOk() ? ["Temperature 30–45 °C"] : [];  // the amount may be genuinely unknown
  if (t.fields === "racing") return [...(!d.rdate ? ["Race day"] : []), ...(!d.course ? ["Racecourse"] : [])];
  if (t.fields === "temperature") { const v = parseFloat(String(d.temp).replace(",", ".")); return v >= 30 && v <= 45 ? [] : ["Temperature 30–45 °C"]; }
  return [];
}
const formValues = (t, v) => Object.fromEntries(t.form.filter((f) => shown(f, v) && v[f.k] !== undefined && v[f.k] !== "").map((f) => [f.k, f.kind === "number" ? parseFloat(String(v[f.k]).replace(",", ".")) : typeof v[f.k] === "string" ? v[f.k].trim() : v[f.k]]));
export function formSummary(t, v) {
  const open = t.key === "other_medication" && v.start && !v.last;  // a course with no last day runs until stopped
  return (t.form || []).filter((f) => !f.hidden && shown(f, v) && v[f.k] !== undefined && v[f.k] !== "" && !(f.quiet || []).includes(v[f.k])).map((f) => {
    const x = v[f.k];
    if (f.kind === "date") return `${f.k === "last" ? "to " : ""}${x.slice(8, 10)}/${x.slice(5, 7)}${open && f.k === "start" ? " onwards, until stopped" : ""}`;
    if (f.k === "kg") return `${x} kg`;
    if (f.k === "sq" || f.k === "gl") return `${f.k.toUpperCase()} ${x}`;
    if (f.k === "sedation") return `Sedation: ${x}`;
    return String(x);
  }).join(" · ");
}
export const emptyStructured = () => ({ open: false, type: null, q: "", all: false, entries: [], draft: { horse: null, hq: "", start: "", last: "", temp: "", note: "", v: {}, mode: "race" } });
const tdef = (s) => typeDef(s.type);

export function draftValid(s) {
  const t = tdef(s), d = s.draft;
  if (!t || !d.horse) return false;
  return draftProblems(s).length === 0;
}
// Peptizole worked back from a race: off Peptizole 4 days before the race, running `days` days up to then (calendar maths, so month ends are always right)
const shiftDay = (iso, n) => format(addDays(parseISO(iso), n), "yyyy-MM-dd");
export const racePlan = (race, days) => { const last = shiftDay(race, -4); return { start: shiftDay(last, -(days - 1)), last }; };
// the corresponding Antepsin: starts 3 days after Peptizole, ends the day before the race (with custom dates the race is taken as 4 days after the last day)
export const antepsinFor = (d) => (d.start && d.last ? { start: shiftDay(d.start, 3), last: d.mode === "race" && d.race ? shiftDay(d.race, -1) : shiftDay(d.last, 3) } : null);
const toEntry = (d, t) => {
  if (t?.fields === "form") return { horse_id: d.horse.id, horse_name: d.horse.name, values: formValues(t, d.v || {}), note: (d.note || "").trim() || undefined };
  const pep = t?.key === "peptizole", race = pep && d.mode === "race" && d.race, ant = pep && d.ant ? antepsinFor(d) : null;
  return { horse_id: d.horse.id, horse_name: d.horse.name, start_date: d.start || undefined, last_date: d.last || undefined,
    temperature: d.temp ? parseFloat(String(d.temp).replace(",", ".")) : undefined, note: (d.note || "").trim() || undefined,
    ...(race ? { race_date: d.race, days: d.days } : {}), ...(ant ? { antepsin_start: ant.start, antepsin_last: ant.last } : {}),
    ...(t?.key === "antibiotics" ? { product: d.product } : {}), ...(t?.fields === "leavers" || (t?.fields === "oats" && d.left) ? { amount_left: d.left === "other" ? (d.leftOther || "").trim() || undefined : d.left } : {}),
    ...(t?.fields === "racing" ? { race_date: d.rdate, racecourse: d.course, staff_ids: d.staff || [], staff_names: d.staffNames || [] } : {}) };
};
export const allEntries = (s) => [...s.entries, ...(draftValid(s) ? [toEntry(s.draft, tdef(s))] : [])];
// a posted message back into the sheet, every horse and answer as it was sent, to change and post again
export function fromMessage(m) {
  const st = m.structured, t = typeDef(st.type);
  const entries = st.entries.map((e) => {
    const v = e.values || {}, base = { horse_id: e.horse_id, horse_name: e.horse_name, note: v.note || undefined };
    if (t?.fields === "form") return { ...base, values: formValues(t, v) };
    if (t?.fields === "racing") return { ...base, race_date: v.race_date, racecourse: v.racecourse, staff_ids: (v.staff || []).map((x) => x.id), staff_names: (v.staff || []).map((x) => x.name),
      driver_id: v.driver?.id, driver_name: v.driver?.name };
    return { ...base, start_date: v.start_date, last_date: v.last_date || undefined, temperature: v.temperature_c ?? undefined, amount_left: v.amount_left,
      ...(v.product ? { product: v.product } : {}), ...(v.race_date ? { race_date: v.race_date, days: v.days } : {}), ...(v.antepsin_start ? { antepsin_start: v.antepsin_start, antepsin_last: v.antepsin_last } : {}) };
  });
  const r = st.type === "going_racing" ? entries[0] : null;
  const draft = { ...emptyStructured().draft, v: formDefaults(t), ...(r ? { rdate: r.race_date, course: r.racecourse, staff: r.staff_ids, staffNames: r.staff_names, driver: r.driver_id || "", driverName: r.driver_name || "", note: r.note || "" } : {}) };
  return { ...emptyStructured(), open: true, type: st.type, entries, draft, editing: m.id };
}
export const draftBlocked = (s) => !!s.draft.horse && !draftValid(s);
const dm = (d) => (d ? `${d.slice(8, 10)}/${d.slice(5, 7)}` : "");
const baseLine = (t, e) => t.fields === "form" ? `${e.horse_name} — ${formSummary(t, e.values || {})}` : t.fields === "racing" ? `${e.horse_name} — ${e.racecourse} ${dm(e.race_date)}` : t.fields === "leavers" ? `${e.horse_name} — left ${scoops(e.amount_left)}${e.temperature != null ? ` · ${e.temperature}°` : ""}` : t.fields === "oats" ? `${e.horse_name} — ${e.amount_left ? `left ${LEFT.includes(e.amount_left) ? scoops(e.amount_left) : e.amount_left}` : "amount not known"}${e.temperature != null ? ` · ${e.temperature}°` : ""}` : t.fields === "dates" ? `${e.horse_name} — ${e.product ? `${e.product} ` : ""}${dm(e.start_date)} ${e.last_date ? `to ${dm(e.last_date)}` : "onwards, until stopped"}${e.antepsin_start ? ` · Antepsin ${dm(e.antepsin_start)} to ${dm(e.antepsin_last)}` : ""}${e.race_date ? ` · race ${dm(e.race_date)}` : ""}` : t.fields === "temperature" ? `${e.horse_name} — ${e.temperature}°` : e.horse_name;
export const entryLine = (t, e) => (e.note ? `${baseLine(t, e)} — ${e.note}` : baseLine(t, e));

export function StructuredBar({ onOpen, open, resume, onDiscard }) {
  if (resume) return (
    <div className="shrink-0 w-full flex items-center bg-[#e4eae0] border-b border-[#d5ddd1]" data-testid="structured-resume">
      <button onClick={onOpen} className="flex-1 min-w-0 flex items-center gap-2 px-4 py-2.5 text-[15px] font-semibold text-[#1f3a2e] text-left active:bg-[#d7e0d2] transition-colors" data-testid="structured-bar">
        <Pencil className="h-4 w-4 shrink-0" /><span className="truncate">Continue {resume.label}{resume.n ? ` · ${resume.n} horse${resume.n > 1 ? "s" : ""}` : ""}</span>
      </button>
      <button onClick={onDiscard} className="h-10 px-3 text-[13.5px] font-semibold text-[#8a3b2e]" data-testid="structured-discard">Discard</button>
    </div>
  );
  return (
    <button onClick={onOpen} className="shrink-0 w-full flex items-center gap-2 px-4 py-2.5 text-[15px] font-semibold bg-[#e4eae0] text-[#1f3a2e] border-b border-[#d5ddd1] active:bg-[#d7e0d2] transition-colors"
      data-testid="structured-bar" aria-expanded={open}>
      <Plus className="h-[18px] w-[18px]" strokeWidth={2.5} />Add instruction or horse data
    </button>
  );
}

function rank(horses, q, skip, all) {
  const n = q.trim().toLowerCase();
  if (!n) return [];
  const out = [];
  for (const h of horses) {
    if (skip.has(h.id)) continue;
    const nm = (h.name || "").toLowerCase();
    const score = nm.startsWith(n) ? 0 : nm.split(/\s+/).some((w) => w.startsWith(n)) ? 1 : nm.includes(n) ? 2 : -1;
    if (score >= 0) out.push([score, h]);
  }
  const sorted = out.sort((a, b) => a[0] - b[0] || a[1].name.localeCompare(b[1].name)).map((x) => x[1]);
  return all ? sorted : sorted.slice(0, 6);
}

const Label = ({ children, right }) => <span data-ya-label className="flex items-center justify-between mt-4 mb-1.5 text-[14px] font-semibold text-[#18261e]">{children}{right}</span>;

// full: the sheet's search mode — every match, in a list that fills the space above the keyboard and scrolls on its own
function HorsePicker({ horses, draft, onPick, onClear, skip, inputRef, seen, full, onCancel }) {
  const list = useMemo(() => rank(horses, draft.hq, skip, full), [horses, draft.hq, skip, full]);
  const last = (h) => seen && <span className="ml-2 text-[12.5px] font-normal text-[#667781]" data-testid={`structured-last-seen-${h.id}`}>{seen[h.id] ? `last seen ${format(parseISO(seen[h.id].date.slice(0, 10)), "dd/MM/yyyy")}` : "No recorded history"}</span>;
  if (draft.horse) return (
    <div className="flex items-center justify-between min-h-[48px] px-3.5 rounded-[12px] border border-[#cfd8cc] bg-white text-[16px]" data-testid="structured-horse-selected">
      <span className="min-w-0 font-semibold break-words">{draft.horse.name}{last(draft.horse)}</span>
      <button onClick={onClear} className="h-10 px-2 text-[13.5px] font-semibold" style={{ color: BLUE }} aria-label="Change horse" data-testid="structured-horse-clear">Change</button>
    </div>
  );
  return (
    <div className={full ? "flex-1 min-h-0 flex flex-col" : "relative"}>
      <div className="flex items-center gap-2 shrink-0">
      <input ref={inputRef} value={draft.hq} onChange={(e) => onPick(null, e.target.value)} placeholder="Search horses" autoComplete="off" autoCapitalize="words" enterKeyHint="done"
        onKeyDown={(e) => { if (e.key === "Enter" && list[0]) { e.preventDefault(); onPick(list[0]); } }}
        className={fieldCls} data-testid="structured-horse-input" />
      {full && <button type="button" onClick={onCancel} className="h-12 px-1 shrink-0 text-[14px] font-semibold" style={{ color: BLUE }} data-testid="structured-horse-cancel">Cancel</button>}
      </div>
      {draft.hq && (
        <div className={`relative z-30 mt-1.5 bg-white rounded-[12px] border border-[#dfe3da] ${full ? "flex-1 min-h-0 overflow-y-auto overscroll-contain" : "shadow-[0_4px_14px_rgba(31,58,46,0.10)] overflow-hidden"}`}
          style={full ? { WebkitOverflowScrolling: "touch" } : undefined} data-testid="structured-horse-options">
          {list.length ? list.map((h) => (
            <button key={h.id} onMouseDown={(e) => e.preventDefault()} onClick={() => onPick(h)} className="block w-full text-left px-3.5 py-2.5 text-[16px] font-semibold text-[#18261e] border-b border-[#eef0ea] last:border-0 active:bg-[#e4eae0] hover:bg-[#f1f4ee]"
              data-testid={`structured-horse-option-${h.id}`}>{h.name}{last(h)}</button>
          )) : <p className="px-3 py-2 text-sm text-[#667781]" data-testid="structured-horse-none">No horse in the register matches</p>}
        </div>
      )}
    </div>
  );
}

function TypeSearch({ s, set }) {
  const reg = useStructuredTypes();
  const frozen = useRef(null);  // the four shown stay put while the list is open; new usage reorders them next time
  if (!frozen.current && reg.top?.length) frozen.current = reg.top;
  const n = s.q.trim().toLowerCase();
  const types = allTypes();
  const choose = (t) => set({ ...s, type: t.key, q: "", draft: { ...emptyStructured().draft, v: formDefaults(t), ...(t.fields === "dates" ? { start: todayISO() } : {}) } });
  const match = (t) => t.label.toLowerCase().includes(n) || (t.aliases || []).some((a) => a.toLowerCase().includes(n));
  // typing searches every category and its yard words; otherwise this person's four most used, then all A–Z on request
  const list = n ? types.filter(match).sort((a, b) => (a.label.toLowerCase().startsWith(n) ? 0 : 1) - (b.label.toLowerCase().startsWith(n) ? 0 : 1) || a.label.localeCompare(b.label))
    : s.all ? [...types].sort((a, b) => a.label.localeCompare(b.label)) : (frozen.current || []).map(typeDef).filter(Boolean);
  return (
    <div>
      <div className="flex items-center gap-2 h-9 rounded-lg bg-[#f0f2f5] px-3">
        <Search className="h-4 w-4 text-[#667781]" />
        <input value={s.q} onChange={(e) => set({ ...s, q: e.target.value })} placeholder="What do you want to add?" autoComplete="off"
          onKeyDown={(e) => { if (e.key === "Enter" && list[0]) choose(list[0]); }}
          className="flex-1 bg-transparent text-[15px] focus:outline-none" data-testid="structured-type-search" />
      </div>
      <div className={`mt-2 grid grid-cols-2 gap-2 ${s.all || n ? "max-h-[42dvh] overflow-y-auto overscroll-contain" : ""}`} data-testid="structured-type-list">
        {list.map((t) => { const I = TYPE_ICON[t.key] || ClipboardList; return (
          <button key={t.key} onClick={() => choose(t)} className="flex items-center gap-2.5 min-h-[52px] px-3 py-2 text-left rounded-[12px] border border-[#dfe3da] bg-white text-[15.5px] font-bold leading-[19px] text-[#18261e] active:scale-[0.98] transition-transform"
            data-testid={`structured-type-${t.key}`}><I className="h-[18px] w-[18px] shrink-0 text-[#1f3a2e]" strokeWidth={2} /><span className="min-w-0">{t.label}</span></button>); })}
        {n && !list.length && <p className="col-span-2 px-2 py-2 text-[14px] text-[#667781]" data-testid="structured-type-none">No category matches</p>}
      </div>
      {!n && <button onClick={() => set({ ...s, all: !s.all })} className="px-2 py-1.5 text-[14px] font-medium" style={{ color: BLUE }} data-testid="structured-view-all">{s.all ? "Show fewer" : "View all categories"}</button>}
    </div>
  );
}

// two or three choices read as a radio row; longer lists fold down to the one picked, with Change to pick again
function Chips({ f, value, onChange }) {
  const radio = f.options.length <= 3;
  const [picking, setPicking] = useState(false);
  const folded = !radio && value && !picking;
  return (
    <div data-testid={`structured-field-${f.k}`}>
      {f.label ? <Label>{f.label}{f.req ? "" : " (optional)"}</Label> : <span className="block h-3" />}
      {folded ? (
        <div className="flex items-center justify-between min-h-[48px] pl-3.5 pr-1 rounded-[12px] bg-[#eef1ea] border border-[#dfe5da]" data-testid={`structured-picked-${f.k}`}>
          <span className="text-[15.5px] font-semibold text-[#18261e] truncate">{value}</span>
          <button type="button" onClick={() => setPicking(true)} className="h-10 px-3 text-[13.5px] font-semibold" style={{ color: BLUE }} data-testid={`structured-change-${f.k}`}>Change</button>
        </div>
      ) : (
      <div className={radio ? "grid gap-2" : "flex flex-wrap gap-2"} style={radio ? { gridTemplateColumns: `repeat(${f.options.length}, minmax(0, 1fr))` } : undefined}>
        {f.options.map((o) => (
          <button key={o} type="button" onClick={() => { onChange(value === o ? "" : o); setPicking(false); }} aria-pressed={value === o}
            className={`min-h-[44px] px-3.5 rounded-[12px] text-[15px] font-semibold border transition-colors active:scale-[0.98] ${radio ? "flex items-center justify-center gap-2" : ""} ${value === o ? "bg-[#e4eae0] border-[#1f3a2e] text-[#18261e]" : "bg-white border-[#d1d7db] text-[#18261e]"}`}
            data-testid={`structured-opt-${f.k}-${o.replace(/\W+/g, "-").toLowerCase()}`}>
            {radio && <span className={`h-4 w-4 rounded-full border-2 shrink-0 ${value === o ? "border-[#1f3a2e] bg-[radial-gradient(circle,#1f3a2e_45%,transparent_50%)]" : "border-[#9aa39c]"}`} />}{o}</button>
        ))}
      </div>)}
    </div>
  );
}

// part "main": every operational field (conditional ones appear when they apply); "extra": only exceptional actions (recording work already done)
// advanced: preset to the normal answer (e.g. Requested) and only changed under More options, for work already done
export const isExtra = (f) => !!(f.advanced && !f.main);
function FormFields({ t, v, setV, products, compact, part }) {
  const vis = t.form.filter((f) => !f.hidden && shown(f, v) && (!part || (part === "extra") === isExtra(f))).sort((a, b) => (b.req ? 1 : 0) - (a.req ? 1 : 0));
  const dates = vis.filter((f) => f.kind === "date");
  return (
    <div className={compact ? "" : "max-h-[38dvh] overflow-y-auto overscroll-contain -mx-1 px-1"} data-testid={part === "extra" ? "structured-form-extra" : "structured-form"}>
      {vis.map((f) => {
        const on = (x) => setV({ ...v, [f.k]: x });
        if (f.kind === "chips") return <Chips key={f.k} f={f} value={v[f.k]} onChange={on} />;
        if (f.kind === "date") return null;
        const common = { value: v[f.k] ?? "", onChange: (e) => on(e.target.value), placeholder: f.placeholder || f.label, className: fieldCls, "data-testid": `structured-field-${f.k}` };
        const wrap = (el) => <div key={f.k}><Label>{f.label}{f.req ? "" : " (optional)"}</Label>{el}</div>;
        if (f.kind === "number") return wrap(<input {...common} type="text" inputMode="decimal" onChange={(e) => on(e.target.value.replace(/[^0-9.,]/g, ""))} />);
        if (f.kind === "product") return wrap(<><input {...common} list="structured-products" autoCapitalize="words" autoComplete="off" /><datalist id="structured-products">{(products || []).map((p) => <option key={p} value={p} />)}</datalist></>);
        return wrap(<input {...common} autoCapitalize="sentences" />);
      })}
      {dates.length > 0 && (
        <div className="grid grid-cols-2 gap-3 mt-1">
          {dates.map((f) => <DateField key={f.k} label={f.k === "last" && !f.req ? "Last day (if known)" : `${f.label}${f.req ? "" : " (optional)"}`} strong={f.k === "last" && (f.req || !!v[f.k])} value={v[f.k] || ""} min={f.after ? v[f.after] : undefined}
            onChange={(x) => setV({ ...v, [f.k]: x, ...(f.k === "start" && v.last && v.last < x ? { last: "" } : {}) })} testid={`structured-date-${f.k}`} />)}
        </div>
      )}
    </div>
  );
}

function EntryList({ t, s, set, onEdit }) {
  if (!s.entries.length) return null;
  return (
    <div className="mt-3" data-testid="structured-entry-list">
      <span className="block mb-1.5 text-[13px] font-semibold text-[#56625a]">Horses added · {s.entries.length}</span>
      <div className="rounded-[12px] border border-[#e0e4db] bg-[#f7f8f5] divide-y divide-[#e6e9e2]">
        {s.entries.map((e, i) => (
          <div key={i} className="flex items-center gap-1 pl-3 pr-1 py-1 text-[14.5px] leading-5" data-testid={`structured-entry-${i}`}>
            <span className="flex-1 min-w-0 break-words py-1"><b>{e.horse_name}</b>{entryLine(t, e).slice((e.horse_name || "").length)}</span>
            <button onClick={() => onEdit(i)} className="h-10 w-10 flex items-center justify-center" aria-label="Edit entry" data-testid={`structured-entry-edit-${i}`}><Pencil className="h-4 w-4 text-[#56625a]" /></button>
            <button onClick={() => set({ ...s, entries: s.entries.filter((_, j) => j !== i) })} className="h-10 w-10 flex items-center justify-center" aria-label="Remove entry" data-testid={`structured-entry-remove-${i}`}><X className="h-[18px] w-[18px] text-[#56625a]" /></button>
          </div>
        ))}
      </div>
    </div>
  );
}

const fieldCls = "h-12 rounded-[12px] border border-[#cfd8cc] px-3.5 text-[16px] bg-white focus:outline-none focus:border-[#1f3a2e] focus:ring-2 focus:ring-[#1f3a2e]/10 w-full transition-colors";

function DateField({ label, value, onChange, min, strong, testid, btnRef }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="min-w-0">
      <span className={`block mt-4 mb-1.5 text-[14px] font-semibold ${strong ? "text-[#b42318]" : "text-[#18261e]"}`}>{label}</span>
      <Popover open={open} onOpenChange={setOpen}>
        <PopoverTrigger asChild>
          <button ref={btnRef} type="button" className={`${fieldCls} flex items-center justify-between text-left ${strong ? "border-[#b42318] border-2 font-semibold" : ""} ${value ? "text-[#111b21]" : "text-[#8696a0]"}`} data-testid={testid}>
            <span className="truncate">{value ? format(parseISO(value), "dd/MM/yyyy") : "dd/mm/yyyy"}</span><CalendarDays className="h-4 w-4 shrink-0 text-[#667781]" />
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

// Going Racing: the day, a racecourse with HRI declarations that day, its declared horses, and the staff going
// under a horse: only HRI's scheduled off-time ("Race Time: 2.20pm") and, for a reserve, its reserve number; nothing when HRI has no verified time
export const raceLine = (v) => [raceTime(v), v?.reserve && `Reserve ${v.reserve} · TBC`].filter(Boolean).join(" · ");

// "Name (driver)", or the role / When I Work position when two people share a name: the same labels in the staff and driver searches
const labeller = (staff) => {
  const dup = new Set((staff || []).map((u) => u.name).filter((n, i, a) => a.indexOf(n) !== i));
  return (u) => `${u.name}${u.is_driver ? " (driver)" : dup.has(u.name) ? ` (${u.role === "wheniwork" ? (u.positions || [])[0] || "When I Work" : u.role.replace("_", " ")})` : ""}`;
};

// names whose first name or surname starts with what's typed; first-name matches first
const fold = (x) => x.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
const nameHits = (list, q) => {
  const n = fold(q.trim());
  if (!n) return [];
  const rank = (u) => { const nm = fold(u.name); return nm.startsWith(n) ? 0 : nm.split(/[\s\-'’]+/).some((w) => w.startsWith(n)) || nm.includes(` ${n}`) ? 1 : -1; };
  return list.map((u) => [rank(u), u]).filter(([r]) => r >= 0).sort((a, b) => a[0] - b[0]).map(([, u]) => u);
};

// one person, searched from the same staff list as the Staff field (YardApp users and When I Work staff); change or remove it any time
export function PersonPick({ staff, picked, onPick, label = "Driver (optional)", tid = "racing-driver", exclude }) {
  const [q, setQ] = useState("");
  const people = (staff || []).filter((u) => u.user_id !== exclude);
  const who = labeller(staff);
  const n = q.trim().toLowerCase();
  const hits = nameHits(people, q).slice(0, 8);
  const optRef = useShowOptions(n, hits.length);
  const pick = (u) => { onPick(u); setQ(""); };
  return (
    <div data-testid={tid}>{label && <span className="block text-[12px] text-[#667781] mb-1">{label}</span>}
      {picked ? <div className="flex items-center gap-2 rounded-lg bg-[#f7f8fa] px-2 py-1.5 text-[14px] leading-5" data-testid={`${tid}-selected`}>
        <span className="flex-1 min-w-0 truncate font-semibold text-[#18261e]">{picked.name}</span>
        <button type="button" onClick={() => pick(null)} aria-label="Remove driver" data-testid={`${tid}-remove`}><X className="h-4 w-4 text-[#667781]" /></button>
      </div> : <div className="relative">
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Start typing a name" autoComplete="off" autoCapitalize="words"
          onKeyDown={(e) => { if (e.key === "Enter" && hits[0]) { e.preventDefault(); pick(hits[0]); } }}
          className="w-full h-9 rounded-lg border border-[#d1d7db] bg-white px-3 text-[15px] focus:outline-none focus:border-[#3d6b52]" data-testid={`${tid}-search`} />
        {n && <div ref={optRef} data-ya-options className="relative z-30 mt-1 scroll-mb-4 bg-white rounded-[12px] border border-[#dfe3da] shadow-[0_4px_14px_rgba(31,58,46,0.10)] overflow-hidden" data-testid={`${tid}-options`}>
          {hits.length ? hits.map((u) => (
            <button key={u.user_id} type="button" onMouseDown={(e) => e.preventDefault()} onClick={() => pick(u)} className="block w-full text-left px-3.5 py-2.5 text-[16px] font-semibold text-[#18261e] border-b border-[#eef0ea] last:border-0 active:bg-[#e4eae0] hover:bg-[#f1f4ee]"
              data-testid={`${tid}-option-${u.user_id}`}>{who(u)}</button>)) : <p className="px-3 py-2 text-sm text-[#667781]" data-testid={`${tid}-none`}>No one matches “{q}”</p>}
        </div>}
      </div>}
    </div>
  );
}
// the name suggestions scroll up into view as you type, so they never sit hidden behind the Post button or the keyboard
// the name suggestions sit straight under their box, both fully above the keyboard and the sheet's buttons: the box is lifted
// only as far as needed (never out of view), and if the screen is too short the list itself scrolls
function showOptions(list) {
  const panel = list?.closest("[data-testid='structured-panel']"), box = list?.parentElement;
  if (!panel || !box) return;
  const vv = window.visualViewport, p = panel.getBoundingClientRect();
  const top = Math.max(p.top, vv ? vv.offsetTop : 0) + 8, bottom = Math.min(p.bottom, vv ? vv.offsetTop + vv.height : Infinity) - 8;
  list.style.maxHeight = "";
  const b = box.getBoundingClientRect(), end = b.top + box.scrollHeight;
  if (end > bottom || b.top < top) panel.scrollTop += b.top - top;  // the box goes to the top of what's visible: the most room for its names
  const room = Math.floor(bottom - list.getBoundingClientRect().top);
  if (room < list.scrollHeight) { list.style.maxHeight = `${Math.max(room, 96)}px`; list.style.overflowY = "auto"; }
}
function useShowOptions(q, n) {
  const ref = useRef(null);
  useEffect(() => {
    if (!q) return undefined;
    const show = () => requestAnimationFrame(() => showOptions(ref.current)), vv = window.visualViewport;
    show(); const ts = [250, 500, 900].map((ms) => setTimeout(show, ms));  // also after the keyboard has finished sliding up
    vv?.addEventListener("resize", show); vv?.addEventListener("scroll", show);
    return () => { ts.forEach(clearTimeout); vv?.removeEventListener("resize", show); vv?.removeEventListener("scroll", show); };
  }, [q, n]);
  return ref;
}
// Going Racing: Driver and Staff are typed on their own screen (box at the top, names under it); picking the driver moves straight on to Staff
function PeopleScreen({ mode, setMode, staff, d, setTrip, toggleStaff, inputRef }) {
  const [q, setQ] = useState("");
  const who = labeller(staff), sel = d.staff || [], driver = mode === "driver", tid = `racing-${mode}`;
  const pool = (staff || []).filter((u) => driver || !sel.includes(u.user_id));
  const hits = q.trim() ? nameHits(pool, q) : [...pool].sort((a, b) => a.name.localeCompare(b.name));
  const pick = (u) => {
    setQ("");
    if (driver) { setTrip({ driver: u.user_id, driverName: u.name }, true); setMode("staff"); } else toggleStaff(u);
  };
  const chip = (key, name, onRemove, rtid) => (
    <span key={key} className="inline-flex items-center gap-1.5 rounded-full bg-[#eef1ea] pl-3 pr-1.5 h-8 text-[14px] font-semibold text-[#18261e]" data-testid={rtid.replace("-remove", "")}>
      {name}<button type="button" onMouseDown={(e) => e.preventDefault()} onClick={onRemove} aria-label={`Remove ${name}`} className="h-6 w-6 flex items-center justify-center" data-testid={rtid}><X className="h-4 w-4 text-[#667781]" /></button></span>);
  return (
    <FieldScreen title={driver ? "Driver" : "Staff going"} onDone={() => setMode(null)} testid="racing-people-screen">
      <div className="shrink-0 px-5 pt-3 pb-2 space-y-2">
        <input ref={inputRef} value={q} onChange={(e) => setQ(e.target.value)} placeholder={driver ? "Start typing the driver's name" : "Start typing a name (staff or driver)"} autoComplete="off" autoCapitalize="words" enterKeyHint="done"
          onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); if (q.trim() && hits[0]) pick(hits[0]); else setMode(null); } }}
          className={fieldCls} data-testid={`${tid}-search`} />
        {driver && d.driver && <div className="flex flex-wrap gap-1.5">{chip("d", d.driverName, () => setTrip({ driver: "", driverName: "" }, true), "racing-driver-remove")}</div>}
        {!driver && sel.length > 0 && <div className="flex flex-wrap gap-1.5">
          {sel.map((id, i) => { const u = (staff || []).find((x) => x.user_id === id) || { user_id: id, name: (d.staffNames || [])[i] || "?", role: "" }; return chip(id, who(u), () => toggleStaff(u), `racing-staff-remove-${id}`); })}</div>}
      </div>
      <div className="flex-1 min-h-0 overflow-y-auto overscroll-contain px-5 pb-4" data-testid={`${tid}-options`}>
        {hits.length ? hits.map((u) => (
          <button key={u.user_id} type="button" onMouseDown={(e) => e.preventDefault()} onClick={() => pick(u)} className="block w-full text-left px-1 py-3 text-[16px] font-semibold text-[#18261e] border-b border-[#eef0ea] active:bg-[#e4eae0]"
            data-testid={`${tid}-option-${u.user_id}`}>{who(u)}</button>)) : <p className="py-3 text-sm text-[#667781]" data-testid={`${tid}-none`}>No one matches “{q}”</p>}
      </div>
    </FieldScreen>
  );
}
const rowCls = "w-full min-h-11 rounded-lg border border-[#d1d7db] bg-white px-3 py-2 text-left text-[15px] active:bg-[#f4f6f2]";
// the scheduled off-time from the HRI declaration, e.g. "1:40PM", "13:40" or "2026-12-26T13:40:00" → "Race Time: 1.40pm"
const offTime = (s) => {
  const m = /T(\d{2}):(\d{2})/.exec(s) || /^(\d{1,2})[:.](\d{2})\s*([AP]M)?$/i.exec(s.trim());
  if (!m) return null;
  const h = Number(m[1]);
  return m[3] ? `${h}.${m[2]}${m[3].toLowerCase()}` : `${h % 12 || 12}.${m[2]}${h < 12 ? "am" : "pm"}`;
};
function raceTime(v) { const t = v?.off_time && offTime(String(v.off_time)); return t ? `Race Time: ${t}` : null; }
function RacingTrip({ s, set, dateRef }) {
  const d = s.draft;
  const { data: decl, reload } = useFetch(d.rdate ? `/portal/declarations?date=${d.rdate}` : null, [d.rdate]);
  const { data: staff } = useFetch("/portal/staff");
  const [screen, setScreen] = useState(null);
  const inputRef = useRef(null), noteRef = useRef(null);
  useEffect(() => { if (!d.rdate) set({ ...s, draft: { ...d, rdate: format(addDays(parseISO(todayDublin()), 1), "yyyy-MM-dd") } }); });  // tomorrow's racing (Irish date) by default
  const meeting = (decl?.meetings || []).find((m) => m.racecourse === d.course);
  const sel = d.staff || [];
  const names = (ids) => (staff || []).filter((u) => ids.includes(u.user_id)).map((u) => u.name);
  const trip = (draft) => ({ race_date: draft.rdate, racecourse: draft.course, staff_ids: draft.staff || [], staff_names: draft.staffNames || [], driver_id: draft.driver || undefined, driver_name: draft.driverName || undefined, note: (draft.note || "").trim() || undefined });
  // a new day or racecourse starts the horse list again; staff changes apply to every horse on the trip
  const setTrip = (p, keep) => { const draft = { ...d, ...p }; set({ ...s, draft, entries: keep ? s.entries.map((e) => ({ ...e, ...trip(draft) })) : [] }); };
  const toggleHorse = (h) => {
    const on = s.entries.some((e) => e.horse_id === h.horse_id);
    set({ ...s, entries: on ? s.entries.filter((e) => e.horse_id !== h.horse_id) : [...s.entries, { horse_id: h.horse_id, horse_name: h.name, ...trip(d) }] });
  };
  const toggleStaff = (u) => { const ids = sel.includes(u.user_id) ? sel.filter((x) => x !== u.user_id) : [...sel, u.user_id]; setTrip({ staff: ids, staffNames: names(ids) }, true); };
  const setNote = (x) => set({ ...s, draft: { ...d, note: x }, entries: s.entries.map((e) => ({ ...e, note: x.trim() || undefined })) });
  const open = (m) => { flushSync(() => setScreen(m)); (m === "note" ? noteRef : inputRef).current?.focus({ preventScroll: true }); };  // inside the tap, so the phone opens the keyboard
  const pull = () => api.post("/portal/declarations/refresh").then(() => { toast.success("Checking HRI — this takes about a minute"); setTimeout(reload, 60000); }).catch((e) => toast.error(errMsg(e)));
  const who = labeller(staff);
  return (
    <div className="mt-1 space-y-2.5" data-testid="racing-trip">
      <div className="grid grid-cols-2 gap-2">
        <DateField label="Race day" value={d.rdate} onChange={(v) => setTrip({ rdate: v, course: "" })} testid="racing-date" btnRef={dateRef} />
        <div className="min-w-0"><span className="block mt-4 mb-1.5 text-[14px] font-semibold text-[#18261e]">Racecourse</span>
          <select value={d.course || ""} onChange={(e) => setTrip({ course: e.target.value })} disabled={!decl?.meetings?.length} className={`${fieldCls} ${d.course ? "text-[#111b21]" : "text-[#8696a0]"}`} data-testid="racing-course">
            <option value="">{decl?.meetings?.length ? "Choose…" : "None declared"}</option>
            {(decl?.meetings || []).map((m) => <option key={m.racecourse} value={m.racecourse}>{m.racecourse} ({m.horses.length})</option>)}
          </select></div>
      </div>
      {decl && !decl.meetings.length && <p className="text-[13px] text-[#8a948c]" data-testid="racing-no-declarations">No HRI declarations for this day{decl.last_success_at ? ` (checked ${format(parseISO(decl.last_success_at), "dd/MM HH:mm")})` : ""}. <button type="button" onClick={pull} className="font-semibold underline" style={{ color: BLUE }} data-testid="racing-refresh">Check HRI now</button></p>}
      {meeting && <div><span className="block text-[12px] text-[#667781] mb-1">Declared at {meeting.racecourse} — tap who's running {s.entries.length > 0 && <b className="text-[#1f3a2e]">· {s.entries.length}</b>}</span>
        <div className="flex flex-wrap gap-1.5" data-testid="racing-declared">
          {meeting.horses.map((h) => { const on = s.entries.some((e) => e.horse_id === h.horse_id); return (
            <button key={h.name} type="button" disabled={!h.horse_id} onClick={() => toggleHorse(h)} className={`min-h-9 px-3 py-1 rounded-[14px] text-left border transition-colors ${on ? "bg-[#1f3a2e] text-white border-[#1f3a2e]" : "bg-white text-[#1f3a2e] border-[#cfd8cc] active:bg-[#eef1ea]"} disabled:opacity-40`}
              data-testid={`racing-horse-${h.horse_id || h.name}`}><span className="block text-[14px] font-semibold leading-[18px]">{h.name}</span>
              {(() => { const sub = [raceLine(h), !h.horse_id && "not in YardApp"].filter(Boolean).join(" · "); return sub && <span className="block text-[12px] leading-[15px] opacity-75" data-testid={`racing-horse-time-${h.horse_id || h.name}`}>{sub}</span>; })()}</button>); })}
        </div></div>}
      {meeting && <div><span className="block text-[12px] text-[#667781] mb-1">Driver (optional)</span>
        <button type="button" onClick={() => open("driver")} className={rowCls} data-testid="racing-driver-field">
          {d.driver ? <span className="font-semibold text-[#18261e]" data-testid="racing-driver-selected">{d.driverName}</span> : <span className="text-[#8696a0]">Tap to choose the driver</span>}</button></div>}
      {meeting && <div><span className="block text-[12px] text-[#667781] mb-1">Staff going {sel.length > 0 && <b className="text-[#1f3a2e]">· {sel.length}</b>}</span>
        <button type="button" onClick={() => open("staff")} className={rowCls} data-testid="racing-staff-field">
          {sel.length ? <span className="font-semibold text-[#18261e]" data-testid="racing-staff">{sel.map((id, i) => who((staff || []).find((x) => x.user_id === id) || { user_id: id, name: (d.staffNames || [])[i] || "?", role: "" })).join(", ")}</span>
            : <span className="text-[#8696a0]">Tap to add staff</span>}</button></div>}
      {meeting && (d.note ? <div><span className="block text-[12px] text-[#667781] mb-1">Note for this trip (optional)</span>
        <button type="button" onClick={() => open("note")} className={rowCls} data-testid="racing-note-field"><span className="text-[#18261e] break-words">{d.note}</span></button></div>
        : <button type="button" onClick={() => open("note")} className="h-10 flex items-center gap-2 text-[15px] font-semibold text-[#18261e] active:opacity-70" data-testid="structured-add-note"><Plus className="h-[18px] w-[18px]" strokeWidth={2.5} />Add note</button>)}
      {(screen === "driver" || screen === "staff") && <PeopleScreen mode={screen} setMode={setScreen} staff={staff} d={d} setTrip={setTrip} toggleStaff={toggleStaff} inputRef={inputRef} />}
      {screen === "note" && <FieldScreen title="Note for this trip" onDone={() => setScreen(null)} testid="racing-note-screen">
        <div className="px-5 pt-3"><textarea ref={noteRef} value={d.note || ""} onChange={(e) => setNote(e.target.value.slice(0, 200))} rows={4} placeholder="e.g. leave by 9, bring spare rug" autoCapitalize="sentences"
          className="w-full rounded-lg border border-[#d1d7db] bg-white px-3 py-2 text-[16px] focus:outline-none focus:border-[#3d6b52] resize-none" data-testid="structured-note-input" /></div>
      </FieldScreen>}
    </div>
  );
}
const dmy2 = (iso) => (iso ? format(parseISO(iso), "dd/MM/yyyy") : "");
const seg = (on) => `flex-1 h-11 rounded-[12px] text-[15px] font-semibold border transition-colors ${on ? "bg-[#1f3a2e] text-white border-[#1f3a2e]" : "bg-white text-[#1f3a2e] border-[#cfd8cc] active:bg-[#eef1ea]"}`;

// Peptizole: "Race Date" works the course back from the race; "Custom Dates" is the normal start/last picker
function PeptizolePlan({ d, setD, dateRef }) {
  const mode = d.mode || "race";
  const pickDays = (n, custom = false) => setD({ days: n, customDays: custom, ...(d.race ? racePlan(d.race, n) : {}) });
  return (
    <div className="mt-2" data-testid="pep-plan">
      <div className="flex gap-2">
        <button type="button" onClick={() => setD({ mode: "race", start: "", last: "", ...(d.race && d.days ? racePlan(d.race, d.days) : {}) })} className={seg(mode === "race")} data-testid="pep-mode-race">Race Date</button>
        <button type="button" onClick={() => setD({ mode: "custom" })} className={seg(mode === "custom")} data-testid="pep-mode-custom">Custom Dates</button>
      </div>
      {mode === "race" && <>
        <div className="mt-2"><DateField label="Race date" value={d.race || ""} onChange={(v) => setD({ race: v, ...(d.days ? racePlan(v, d.days) : { start: "", last: "" }) })} testid="pep-race-date" btnRef={dateRef} /></div>
        {d.race && <div className="flex gap-2 mt-2">
          <button type="button" onClick={() => pickDays(12)} className={seg(d.days === 12 && !d.customDays)} data-testid="pep-days-12">12 day</button>
          <button type="button" onClick={() => pickDays(16)} className={seg(d.days === 16 && !d.customDays)} data-testid="pep-days-16">16 day</button>
          <select value={d.customDays ? d.days : ""} onChange={(e) => e.target.value && pickDays(Number(e.target.value), true)}
            className={`${seg(!!d.customDays)} px-2 text-center appearance-none`} data-testid="pep-days-custom">
            <option value="">Custom days</option>
            {Array.from({ length: 16 }, (_, i) => i + 1).map((n) => <option key={n} value={n}>{n} {n === 1 ? "day" : "days"}</option>)}
          </select>
        </div>}
        {d.race && d.days && d.start && <p className="mt-2 text-[14px] text-[#18261e] rounded-lg bg-[#f1f5ef] px-2.5 py-1.5" data-testid="pep-race-summary">
          Peptizole <b>{dmy2(d.start)}</b> to <b className="text-[#b42318]">{dmy2(d.last)}</b> · {d.days} {d.days === 1 ? "day" : "days"}, off 4 days before the race on {dmy2(d.race)}</p>}
      </>}
    </div>
  );
}

function AntepsinToggle({ d, setD }) {
  const a = antepsinFor(d);
  return (
    <div className="mt-2" data-testid="pep-antepsin">
      <button type="button" onClick={() => setD({ ant: !d.ant })} className={`w-full h-9 rounded-lg text-[14px] font-semibold border flex items-center justify-center gap-1.5 ${d.ant ? "bg-[#2b3d57] text-white border-[#2b3d57]" : "bg-white text-[#2b3d57] border-[#c9d2de]"}`} data-testid="pep-antepsin-toggle">
        {d.ant ? <X className="h-4 w-4" /> : <Plus className="h-4 w-4" />}{d.ant ? "Remove corresponding Antepsin" : "Add corresponding course of Antepsin"}
      </button>
      {d.ant && a && <p className="mt-1.5 text-[14px] text-[#18261e] rounded-lg bg-[#eef2f7] px-2.5 py-1.5" data-testid="pep-antepsin-summary">
        Antepsin <b>{dmy2(a.start)}</b> to <b className="text-[#b42318]">{dmy2(a.last)}</b> {d.mode === "race" ? " · starts 3 days after Peptizole, ends the day before the race" : " - starts 3 days after Peptizole, ends 3 days after Peptizole."}</p>}
    </div>
  );
}
// The field being typed in (with its label) goes to the top of the sheet's scrolling content, straight under the fixed heading,
// so the keyboard can never cover it. Only the content scrolls, never the page.
const fieldTop = (panel, el) => {
  const r = el.getBoundingClientRect();
  const label = [...panel.querySelectorAll("[data-ya-label], label")].filter((l) => { const t = l.getBoundingClientRect().top; return t <= r.top && r.top - t < 90; }).pop();
  return label ? label.getBoundingClientRect().top : r.top;
};
function placeAtTop(panel, el) {
  if (!panel || !el?.isConnected) return;
  const spacer = panel.querySelector("[data-ya-spacer]");
  if (spacer) spacer.style.height = `${panel.clientHeight}px`;  // room below, so even the last field can come up to the top
  const d = fieldTop(panel, el) - (panel.getBoundingClientRect().top + 8);
  if (Math.abs(d) > 6) panel.scrollTop += d;  // already there: leave it still
}

// placed when the field gets the focus, then again only when the keyboard finishes opening or changes size
function followFocus(panel, el) {
  clearTimeout(panel._yaShrink);
  requestAnimationFrame(() => placeAtTop(panel, el));
  if (el._yaFollow) return;
  const vv = window.visualViewport;
  let t = 0;
  const resized = () => { clearTimeout(t); t = setTimeout(() => placeAtTop(panel, el), 120); };  // once the keyboard has settled
  vv?.addEventListener("resize", resized);
  el._yaFollow = () => {
    clearTimeout(t); vv?.removeEventListener("resize", resized); el.removeEventListener("blur", el._yaFollow); el._yaFollow = null;
    panel._yaShrink = setTimeout(() => { const sp = panel.querySelector("[data-ya-spacer]"); if (sp && !panel.contains(document.activeElement)) sp.style.height = "0px"; }, 250);
  };
  el.addEventListener("blur", el._yaFollow);
}

export function StructuredPanel({ s, set, horses, maxH, sheet }) {
  const horseRef = useRef(), tempRef = useRef(), noteRef = useRef(), dateRef = useRef(), leftRef = useRef(), bodyRef = useRef();
  const [more, setMore] = useState(false);
  const t = tdef(s);
  const prof = ["chiropractor", "physio"].includes(t?.key) ? t.key : null;
  const { data: seen } = useFetch(prof ? `/visits/last-seen?profession=${prof}` : null, [prof]);
  const d = s.draft;
  const skip = useMemo(() => new Set(s.entries.map((e) => e.horse_id)), [s.entries]);
  const setD = (p) => set({ ...s, draft: { ...d, ...p } });
  const refocus = () => setTimeout(() => horseRef.current?.focus(), 30);
  const add = (state = s) => {
    if (!draftValid(state)) return;
    const perHorse = new Set((t.form || []).filter((f) => f.kind === "number" || f.kind === "text").map((f) => f.k));  // measurements and findings belong to one horse only
    const nd = { horse: null, hq: "", start: state.draft.start, last: state.draft.last, temp: "", note: "", v: Object.fromEntries(Object.entries(state.draft.v || {}).filter(([k]) => !perHorse.has(k))),
      mode: state.draft.mode, race: state.draft.race, days: state.draft.days, customDays: state.draft.customDays, ant: state.draft.ant, product: state.draft.product,
      rdate: state.draft.rdate, course: state.draft.course, staff: state.draft.staff, staffNames: state.draft.staffNames };  // dates and answers carry over; change them per horse if needed
    set({ ...state, entries: insertAt(state.entries, toEntry(state.draft, t), state.draft.at), draft: nd });
    refocus();
  };
  const pick = (h, hq) => {
    if (!h) return setD({ hq });
    const next = { ...s, draft: { ...d, horse: h, hq: "" } };
    const quick = t.fields === "temperature" ? () => tempRef.current : t.key === "weights" ? () => document.querySelector('[data-testid="structured-field-kg"]') : null;
    if (quick) {  // straight into the number box, focused inside the same tap so the phone keeps the number keyboard open
      flushSync(() => set(next));
      const el = quick();
      if (el) { el.focus(); return; }  // the sheet's own keep-in-view places it above the keyboard (scrollIntoView doesn't know about the keyboard)
    } else set(next);
    if (sheet) { horseRef.current?.blur(); setTimeout(() => { document.activeElement?.blur?.(); bodyRef.current?.scrollTo({ top: 0 }); }, 0); return; }  // the keyboard goes away and the bar returns
    if (t.fields === "dates" || t.fields === "leavers" || t.fields === "racing") setTimeout(() => { document.activeElement?.blur?.(); const b = t.fields === "leavers" ? leftRef.current : dateRef.current; b?.focus(); }, 30);  // the next thing to fill in
    else if (t.fields !== "form") setTimeout(() => noteRef.current?.focus(), 30);
  };
  const edit = (i) => {
    if (draftBlocked(s)) { toast.warning(`Finish ${d.horse.name}'s details, or remove that horse, first`); return; }
    let list = s.entries, idx = i;
    if (draftValid(s)) { const at = d.at ?? list.length; list = insertAt(list, toEntry(d, t), at); if (at <= i) idx += 1; }  // keep the horse already being typed
    const e = list[idx];
    set({ ...s, entries: list.filter((_, j) => j !== idx),
      draft: { horse: { id: e.horse_id, name: e.horse_name }, hq: "", start: e.start_date || "", last: e.last_date || "", temp: e.temperature ?? "", note: e.note || "", v: { ...(e.values || {}) }, at: idx,
        mode: e.race_date ? "race" : "custom", race: e.race_date || "", days: e.days || null, customDays: e.days && ![12, 16].includes(e.days), ant: !!e.antepsin_start, product: e.product,
        ...(t?.fields === "oats" && e.amount_left && !LEFT.includes(e.amount_left) ? { left: "other", leftOther: e.amount_left } : { left: e.amount_left }),  // a custom amount reopens as Other with its text
        ...(e.racecourse ? { rdate: e.race_date, course: e.racecourse, staff: e.staff_ids, staffNames: e.staff_names } : {}) } });
  };
  const changeType = () => {
    if ((s.entries.length || d.horse) && !window.confirm("Change type? The horses you've added will be cleared.")) return;
    set({ ...s, type: null, entries: [], q: "", draft: emptyStructured().draft });
  };
  const follow = (e) => { if (e.currentTarget.contains(e.target) && e.target.matches?.("input:not([type=checkbox]):not([type=radio]), textarea")) followFocus(e.currentTarget, e.target); };
  if (!t) return (
    <div className={`relative z-20 bg-white border-b border-black/5 px-3 py-2 shadow-sm ${maxH ? "shrink min-h-0 overflow-y-auto overscroll-contain" : "shrink-0"}`} onFocusCapture={follow} onClickCapture={follow}
      style={maxH ? { maxHeight: maxH } : undefined} data-testid="structured-panel"><TypeSearch s={s} set={set} /></div>
  );
  const v = d.v || {};
  const hasExtra = t.fields === "form" && t.form.some((f) => !f.hidden && isExtra(f) && shown(f, v));
  const extraFilled = t.fields === "form" && t.form.some((f) => !f.hidden && isExtra(f) && shown(f, v) && v[f.k] && v[f.k] !== f.default);
  const open = !sheet || more || extraFilled;  // only exceptional options start folded away in the sheet
  const [noteOpen, setNoteOpen] = [!!d.note || !!d.noteOpen, (x) => setD({ noteOpen: x })];
  // racing: one note for the whole trip, carried on every horse already ticked (like staff)
  const setNote = (x) => (t.fields === "racing" ? set({ ...s, draft: { ...d, note: x }, entries: s.entries.map((e) => ({ ...e, note: x.trim() || undefined })) }) : setD({ note: x }));
  const pickLeft = (a) => {
    const val = d.left === a && t.fields === "oats" ? "" : a;
    flushSync(() => setD({ left: val }));
    if (!val || a === "other") return;
    const el = tempRef.current;
    el?.focus({ preventScroll: true });  // inside the tap, so the phone opens the number keyboard; the sheet then brings it to the top
  };
  const tempInput = (
    <div className="flex items-center gap-2">
      <input ref={tempRef} type="text" inputMode="decimal" pattern="[0-9]*[.,]?[0-9]*" value={d.temp} placeholder="e.g. 38.2" enterKeyHint="done"
        onChange={(e) => setD({ temp: e.target.value.replace(/[^0-9.,]/g, "") })} onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); add(); } }}
        className={fieldCls} data-testid="structured-temperature-input" />
      <span className="text-[15px] text-[#667781]">°C</span>
    </div>
  );
  const searching = !!sheet && t.fields !== "racing" && !d.horse && !!(d.hq || "").trim();  // typing a horse name in the sheet: the list gets all the room, the action bar steps aside
  const body = (
    <>
      {t.fields !== "racing" && !searching && <EntryList t={t} s={s} set={set} onEdit={edit} />}
      {t.fields !== "racing" && <><Label>{s.entries.length ? (searching ? `Next horse · ${s.entries.length} added` : "Next horse") : "Horse"}</Label>
        <HorsePicker full={searching} horses={horses} draft={d} seen={prof ? seen || {} : null} onPick={pick} onClear={() => { setD({ horse: null, hq: "" }); refocus(); }} skip={skip} inputRef={horseRef}
          onCancel={() => { setD({ hq: "" }); horseRef.current?.blur(); }} /></>}
      {!searching && <>
      {t.fields === "form" && <FormFields t={t} v={v} setV={(nv) => setD({ v: nv })} products={REG.products} compact={!!maxH || !!sheet} part={sheet ? "main" : undefined} />}
      {t.fields === "dates" && t.key === "peptizole" && <PeptizolePlan d={d} setD={setD} dateRef={dateRef} />}
      {t.key === "antibiotics" && <><Label>Antibiotic</Label><div className="flex gap-2" data-testid="antibiotic-options">
        {ANTIBIOTICS.map((a) => <button key={a} type="button" onClick={() => setD({ product: a })} className={seg(d.product === a)} data-testid={`antibiotic-${a.replace(/\W+/g, "-").toLowerCase()}`}>{a}</button>)}
      </div></>}
      {t.fields === "racing" && <RacingTrip s={s} set={set} dateRef={dateRef} />}
      {(t.fields === "leavers" || t.fields === "oats") && <>
        <Label>{t.fields === "oats" ? "Amount left (scoops, if known)" : "Amount left (scoops)"}</Label>
        <div className="flex gap-2" data-testid="leavers-amount">
          {[...LEFT, ...(t.fields === "oats" ? ["other"] : [])].map((a, i) => <button key={a} ref={i === 0 ? leftRef : undefined} type="button" onClick={() => pickLeft(a)} className={seg(d.left === a)} data-testid={`leavers-amount-${a.replace("/", "-")}`}>{a === "1/2" ? "½" : a === "other" ? "Other" : a}</button>)}
        </div>
        {d.left === "other" && <input value={d.leftOther || ""} onChange={(e) => setD({ leftOther: e.target.value.slice(0, 20) })} placeholder="e.g. 1½ scoops" className={`${fieldCls} mt-2`} data-testid="oats-amount-other" />}
        <div data-testid="temperature-block"><Label>Temperature (optional)</Label>{tempInput}</div>
      </>}
      {t.fields === "dates" && (t.key !== "peptizole" || d.mode !== "race") && (
        <div className="grid grid-cols-2 gap-3">
          <DateField label="Start date" value={d.start} onChange={(x) => setD({ start: x, last: d.last && d.last < x ? "" : d.last })} testid="structured-start-date" btnRef={dateRef} />
          <DateField label={t.key === "antibiotics" ? "Last date (if known)" : "Last date"} strong={t.key !== "antibiotics" || !!d.last} value={d.last} min={d.start || undefined} onChange={(x) => setD({ last: x })} testid="structured-last-date" />
        </div>
      )}
      {t.fields === "dates" && t.key === "peptizole" && <AntepsinToggle d={d} setD={setD} />}
      {t.fields === "temperature" && <><Label>Temperature</Label>{tempInput}</>}
      {t.fields !== "racing" && t.fields === "form" && sheet && hasExtra && (open ? <div data-testid="structured-details">
        <FormFields t={t} v={v} setV={(nv) => setD({ v: nv })} products={REG.products} compact part="extra" />
      </div> : <button type="button" onClick={() => setMore(true)}
        className="mt-3 h-10 flex items-center gap-2 text-[14px] font-medium text-[#56625a] active:opacity-70" data-testid="structured-add-details"><Plus className="h-4 w-4" />More options (work already done)</button>)}
      {t.fields !== "racing" && (noteOpen ? <div data-testid="structured-note"><Label>{t.fields === "racing" ? "Note for this trip (optional)" : "Note (optional)"}</Label>
        <input ref={noteRef} value={d.note || ""} onChange={(e) => setNote(e.target.value.slice(0, 200))} placeholder={t.key === "oats_left" ? "e.g. picked at evening feed" : t.fields === "racing" ? "e.g. leave by 9, bring spare rug" : "Anything else to note"} autoCapitalize="sentences" enterKeyHint="done"
          onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); if (t.fields !== "racing") add(); } }} className={fieldCls} data-testid="structured-note-input" />
      </div> : <button type="button" onClick={() => { flushSync(() => setNoteOpen(true)); noteRef.current?.focus({ preventScroll: true }); }}
        className="mt-3 h-10 flex items-center gap-2 text-[15px] font-semibold text-[#18261e] active:opacity-70" data-testid="structured-add-note"><Plus className="h-[18px] w-[18px]" strokeWidth={2.5} />Add note</button>)}
      {sheet && open && more && !extraFilled && <button type="button" onClick={() => setMore(false)} className="mt-2 h-10 flex items-center gap-2 text-[14px] font-medium text-[#56625a]" data-testid="structured-hide-details"><Minus className="h-4 w-4" />Hide details</button>}
      {draftProblems(s).length > 0 && <p className="mt-3 text-[13px] text-[#b42318]" data-testid="structured-missing-hint">Still needed: {draftProblems(s).join(", ")}</p>}
      {!sheet && t.fields !== "racing" && <button onClick={() => add()} disabled={!draftValid(s)} className="mt-2 text-[14px] font-medium disabled:opacity-40" style={{ color: BLUE }} data-testid="structured-add-to-list">+ Add horse to list</button>}
      </>}
    </>
  );
  if (!sheet) return (
    <div className={`relative z-20 bg-white border-b border-black/5 px-3 py-2 shadow-sm ${maxH ? "shrink min-h-0 overflow-y-auto overscroll-contain" : "shrink-0"}`} onFocusCapture={follow} onClickCapture={follow}
      style={maxH ? { maxHeight: maxH } : undefined} data-testid="structured-panel">
      <div className="flex items-center justify-between">
        <span className="text-[15px] font-semibold" data-testid="structured-type-title">{t.label}</span>
        <button onClick={changeType} className="text-[13px]" style={{ color: BLUE }} data-testid="structured-change-type">Change</button>
      </div>
      {body}
    </div>
  );
  const ready = allEntries(s).length > 0;
  return (
    <div className="absolute inset-0 z-[45] flex flex-col justify-end" data-testid="structured-sheet-overlay">
      <button type="button" aria-label="Close" onClick={sheet.onClose} className="absolute inset-0 w-full bg-[#0f1a14]/30 ya-fade-in" data-testid="structured-sheet-backdrop" />
      <div role="dialog" aria-modal="true" aria-label={t.label} className={`relative flex flex-col ${searching ? "h-[calc(100%-8px)]" : "max-h-[92%]"} bg-white rounded-t-[24px] shadow-[0_-10px_30px_rgba(15,26,20,0.14)] ya-sheet-up`} data-testid="structured-sheet">
        <div className="shrink-0 flex items-start justify-between gap-3 px-5 pt-5 pb-3 border-b border-[#eceee8]" data-testid="structured-sheet-header">
          <div className="min-w-0">
            <h2 className="text-[24px] leading-[29px] font-bold text-[#18261e] truncate" data-testid="structured-type-title">{t.label}</h2>
            {s.editing ? <p className="mt-0.5 text-[13.5px] font-semibold" style={{ color: BLUE }} data-testid="structured-editing-note">Editing your message</p>
              : <button onClick={changeType} className="mt-0.5 text-[13.5px] font-semibold active:opacity-70" style={{ color: BLUE }} data-testid="structured-change-type">Change category</button>}
          </div>
          <button onClick={sheet.onClose} aria-label="Close" className="h-11 w-11 shrink-0 rounded-[12px] bg-[#eef1ea] flex items-center justify-center active:scale-95 transition-transform" data-testid="structured-sheet-close"><X className="h-5 w-5 text-[#18261e]" /></button>
        </div>
        <div ref={bodyRef} onFocusCapture={searching ? undefined : follow} onClickCapture={searching ? undefined : follow} className={`flex-1 min-h-0 px-5 ${searching ? "flex flex-col pb-3 overflow-hidden" : "overflow-y-auto overscroll-contain pb-6"}`} data-testid="structured-panel">{body}{!searching && <div data-ya-spacer aria-hidden="true" style={{ height: 0 }} />}</div>
        {!searching && <div className="shrink-0 border-t border-[#eceee8] bg-white px-4 pt-3 pb-[max(env(safe-area-inset-bottom),12px)] flex gap-2.5" data-testid="structured-sheet-actions">
          {t.fields !== "racing" && <button onMouseDown={(e) => e.preventDefault()} onClick={() => add()} disabled={!draftValid(s)}
            className="flex-1 min-w-0 h-12 rounded-[12px] border border-[#cfd8cc] bg-white text-[15px] font-semibold text-[#18261e] flex items-center justify-center gap-1.5 disabled:opacity-40 active:scale-[0.98] transition-transform" data-testid="structured-add-another">
            <Plus className="h-[18px] w-[18px] shrink-0" strokeWidth={2.5} /><span className="truncate">Add another horse</span></button>}
          <button onMouseDown={(e) => e.preventDefault()} onClick={sheet.onPost} disabled={!ready}
            className="flex-1 min-w-0 h-12 rounded-[12px] bg-[#1f3a2e] text-white text-[15px] font-semibold px-3 disabled:opacity-40 active:scale-[0.98] transition-transform" data-testid="structured-post">
            <span className="block truncate">{s.editing ? "Save changes" : `Post to ${sheet.groupName}`}</span></button>
        </div>}
      </div>
    </div>
  );
}
