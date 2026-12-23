import { useEffect, useMemo, useRef, useState } from "react";
import { Plus, X, Search, Pencil, CalendarDays, Pill, Tablets, Syringe, Wheat, Thermometer, UtensilsCrossed, Trophy, Stethoscope, Footprints, Scale, Bandage, ScanSearch, BriefcaseMedical, Scissors, Hammer, ClipboardList } from "lucide-react";

const TYPE_ICON = { peptizole: Pill, antepsin: Tablets, antibiotics: Syringe, other_medication: BriefcaseMedical, oats_left: Wheat, leavers: UtensilsCrossed,
  temperatures: Thermometer, going_racing: Trophy, vet_board: Stethoscope, stomach_scope: ScanSearch, trot_up: Footprints, weights: Scale,
  bandages: Bandage, clipping: Scissors, farrier: Hammer };
import { format, parseISO, addDays } from "date-fns";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { Calendar } from "@/components/ui/calendar";
import { toast } from "sonner";
import { useFetch, api, errMsg, todayDublin } from "@/lib/api";

export const STYPES = [
  { key: "peptizole", label: "Peptizole", fields: "dates" },
  { key: "antepsin", label: "Antepsin", fields: "dates" },
  { key: "oats_left", label: "Left their oats behind", fields: "none" },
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
const formDefaults = (t) => Object.fromEntries((t?.form || []).filter((f) => f.kind === "date" && f.req).map((f) => [f.k, todayISO()]));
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
  if (t.fields === "dates") return [...ab, ...(!d.start ? ["Start date"] : []), ...(!d.last ? ["Last date"] : d.start && d.last < d.start ? ["Last date after start"] : [])];
  const tempOk = () => { const v = parseFloat(String(d.temp).replace(",", ".")); return v >= 30 && v <= 45; };
  if (t.fields === "leavers") return [...(!d.left ? ["Amount left"] : []), ...(d.temp && !tempOk() ? ["Temperature 30–45 °C"] : [])];
  if (t.fields === "racing") return [...(!d.rdate ? ["Race day"] : []), ...(!d.course ? ["Racecourse"] : [])];
  if (t.fields === "temperature") { const v = parseFloat(String(d.temp).replace(",", ".")); return v >= 30 && v <= 45 ? [] : ["Temperature 30–45 °C"]; }
  return [];
}
const formValues = (t, v) => Object.fromEntries(t.form.filter((f) => shown(f, v) && v[f.k] !== undefined && v[f.k] !== "").map((f) => [f.k, f.kind === "number" ? parseFloat(String(v[f.k]).replace(",", ".")) : typeof v[f.k] === "string" ? v[f.k].trim() : v[f.k]]));
export function formSummary(t, v) {
  return (t.form || []).filter((f) => shown(f, v) && v[f.k] !== undefined && v[f.k] !== "" && !(f.quiet || []).includes(v[f.k])).map((f) => {
    const x = v[f.k];
    if (f.kind === "date") return `${f.k === "last" ? "to " : ""}${x.slice(8, 10)}/${x.slice(5, 7)}`;
    if (f.k === "kg") return `${x} kg`;
    if (f.k === "sq" || f.k === "gl") return `${f.k.toUpperCase()} ${x}`;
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
    ...(t?.key === "antibiotics" ? { product: d.product } : {}), ...(t?.fields === "leavers" ? { amount_left: d.left } : {}),
    ...(t?.fields === "racing" ? { race_date: d.rdate, racecourse: d.course, staff_ids: d.staff || [], staff_names: d.staffNames || [] } : {}) };
};
export const allEntries = (s) => [...s.entries, ...(draftValid(s) ? [toEntry(s.draft, tdef(s))] : [])];
export const draftBlocked = (s) => !!s.draft.horse && !draftValid(s);
const dm = (d) => (d ? `${d.slice(8, 10)}/${d.slice(5, 7)}` : "");
const baseLine = (t, e) => t.fields === "form" ? `${e.horse_name} — ${formSummary(t, e.values || {})}` : t.fields === "racing" ? `${e.horse_name} — ${e.racecourse} ${dm(e.race_date)}` : t.fields === "leavers" ? `${e.horse_name} — left ${scoops(e.amount_left)}${e.temperature != null ? ` · ${e.temperature}°` : ""}` : t.fields === "dates" ? `${e.horse_name} — ${e.product ? `${e.product} ` : ""}${dm(e.start_date)} to ${dm(e.last_date)}${e.antepsin_start ? ` · Antepsin ${dm(e.antepsin_start)} to ${dm(e.antepsin_last)}` : ""}${e.race_date ? ` · race ${dm(e.race_date)}` : ""}` : t.fields === "temperature" ? `${e.horse_name} — ${e.temperature}°` : e.horse_name;
export const entryLine = (t, e) => (e.note ? `${baseLine(t, e)} — ${e.note}` : baseLine(t, e));

export function StructuredBar({ onOpen, open }) {
  return (
    <button onClick={onOpen} className="shrink-0 w-full flex items-center gap-2 px-4 py-2.5 text-[15px] font-semibold bg-[#e4eae0] text-[#1f3a2e] border-b border-[#d5ddd1] active:bg-[#d7e0d2] transition-colors"
      data-testid="structured-bar" aria-expanded={open}>
      <Plus className="h-[18px] w-[18px]" strokeWidth={2.5} />Add instruction or horse data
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

function HorsePicker({ horses, draft, onPick, onClear, skip, inputRef, seen }) {
  const list = useMemo(() => rank(horses, draft.hq, skip), [horses, draft.hq, skip]);
  const last = (h) => seen && <span className="ml-2 text-[12.5px] font-normal text-[#667781]" data-testid={`structured-last-seen-${h.id}`}>{seen[h.id] ? `last seen ${new Date(seen[h.id].date.slice(0, 10) + "T12:00:00").toLocaleDateString("en-IE", { day: "numeric", month: "short", year: "numeric" })}` : "No recorded history"}</span>;
  if (draft.horse) return (
    <div className="flex items-center justify-between h-9 px-3 rounded-lg bg-[#e4eae0] text-[15px]" data-testid="structured-horse-selected">
      <span className="font-medium truncate">{draft.horse.name}{last(draft.horse)}</span>
      <button onClick={onClear} aria-label="Change horse" data-testid="structured-horse-clear"><X className="h-4 w-4 text-[#667781]" /></button>
    </div>
  );
  return (
    <div className="relative">
      <input ref={inputRef} value={draft.hq} onChange={(e) => onPick(null, e.target.value)} placeholder="Horse" autoComplete="off" autoCapitalize="words"
        onKeyDown={(e) => { if (e.key === "Enter" && list[0]) { e.preventDefault(); onPick(list[0]); } }}
        className="w-full h-9 rounded-lg border border-[#d1d7db] px-3 text-[15px] focus:outline-none focus:border-[#3d6b52]" data-testid="structured-horse-input" />
      {draft.hq && (
        <div className="relative z-30 mt-1 bg-white rounded-[12px] border border-[#dfe3da] shadow-[0_4px_14px_rgba(31,58,46,0.10)] overflow-hidden" data-testid="structured-horse-options">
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
  const choose = (t) => set({ ...s, type: t.key, q: "", draft: { ...emptyStructured().draft, v: formDefaults(t) } });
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

function Chips({ f, value, onChange }) {
  return (
    <div className="mt-2" data-testid={`structured-field-${f.k}`}>
      {f.label && <span className="block text-[12px] text-[#667781] mb-1">{f.label}{f.req ? "" : " (optional)"}</span>}
      <div className="flex flex-wrap gap-1.5">
        {f.options.map((o) => (
          <button key={o} type="button" onClick={() => onChange(value === o ? "" : o)} aria-pressed={value === o}
            className={`h-8 px-3 rounded-full text-[14px] border transition-colors ${value === o ? "bg-[#3d6b52] border-[#3d6b52] text-white" : "bg-white border-[#d1d7db] text-[#111b21]"}`}
            data-testid={`structured-opt-${f.k}-${o.replace(/\W+/g, "-").toLowerCase()}`}>{o}</button>
        ))}
      </div>
    </div>
  );
}

function FormFields({ t, v, setV, products, compact }) {
  const vis = t.form.filter((f) => shown(f, v)).sort((a, b) => (b.req ? 1 : 0) - (a.req ? 1 : 0));
  const dates = vis.filter((f) => f.kind === "date");
  return (
    <div className={compact ? "" : "max-h-[38dvh] overflow-y-auto overscroll-contain -mx-1 px-1"} data-testid="structured-form">
      {vis.map((f) => {
        const on = (x) => setV({ ...v, [f.k]: x });
        if (f.kind === "chips") return <Chips key={f.k} f={f} value={v[f.k]} onChange={on} />;
        if (f.kind === "date") return null;
        const common = { value: v[f.k] ?? "", onChange: (e) => on(e.target.value), placeholder: `${f.label}${f.req ? "" : " (optional)"}`, className: `${fieldCls} mt-2`, "data-testid": `structured-field-${f.k}` };
        if (f.kind === "number") return <input key={f.k} {...common} type="text" inputMode="decimal" onChange={(e) => on(e.target.value.replace(/[^0-9.,]/g, ""))} />;
        if (f.kind === "product") return <div key={f.k}><input {...common} list="structured-products" autoCapitalize="words" autoComplete="off" /><datalist id="structured-products">{(products || []).map((p) => <option key={p} value={p} />)}</datalist></div>;
        return <input key={f.k} {...common} autoCapitalize="sentences" />;
      })}
      {dates.length > 0 && (
        <div className="grid grid-cols-2 gap-3 mt-2">
          {dates.map((f) => <DateField key={f.k} label={`${f.label}${f.req ? "" : " (optional)"}`} strong={f.k === "last"} value={v[f.k] || ""} min={f.after ? v[f.after] : undefined}
            onChange={(x) => setV({ ...v, [f.k]: x, ...(f.k === "start" && v.last && v.last < x ? { last: "" } : {}) })} testid={`structured-date-${f.k}`} />)}
        </div>
      )}
    </div>
  );
}

function EntryList({ t, s, set, onEdit }) {
  if (!s.entries.length) return null;
  return (
    <div className="mb-2 rounded-lg bg-[#f7f8fa] px-2 py-1" data-testid="structured-entry-list">
      {s.entries.map((e, i) => (
        <div key={i} className="flex items-center gap-2 py-0.5 text-[14px] leading-5" data-testid={`structured-entry-${i}`}>
          <span className="flex-1 min-w-0 break-words">{entryLine(t, e)}</span>
          <button onClick={() => onEdit(i)} aria-label="Edit entry" data-testid={`structured-entry-edit-${i}`}><Pencil className="h-3.5 w-3.5 text-[#667781]" /></button>
          <button onClick={() => set({ ...s, entries: s.entries.filter((_, j) => j !== i) })} aria-label="Remove entry" data-testid={`structured-entry-remove-${i}`}><X className="h-4 w-4 text-[#667781]" /></button>
        </div>
      ))}
    </div>
  );
}

const fieldCls = "h-9 rounded-lg border border-[#d1d7db] px-2 text-[15px] bg-white focus:outline-none focus:border-[#3d6b52] w-full";

function DateField({ label, value, onChange, min, strong, testid, btnRef }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="min-w-0">
      <span className={`block text-[12px] ${strong ? "font-bold text-[#b42318]" : "text-[#667781]"}`}>{label}</span>
      <Popover open={open} onOpenChange={setOpen}>
        <PopoverTrigger asChild>
          <button ref={btnRef} type="button" className={`${fieldCls} flex items-center justify-between text-left ${strong ? "border-[#b42318] border-2 font-semibold" : ""} ${value ? "text-[#111b21]" : "text-[#8696a0]"}`} data-testid={testid}>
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

// Going Racing: the day, a racecourse with HRI declarations that day, its declared horses, and the staff going
// "Race 3 · 2:20PM" from HRI's race number and off time
export const raceLine = (v) => [v?.race && `Race ${v.race}`, v?.off_time].filter(Boolean).join(" · ");
function RacingTrip({ s, set, dateRef }) {
  const d = s.draft;
  const { data: decl, reload } = useFetch(d.rdate ? `/portal/declarations?date=${d.rdate}` : null, [d.rdate]);
  const { data: staff } = useFetch("/portal/staff");
  const [q, setQ] = useState("");
  useEffect(() => { if (!d.rdate) set({ ...s, draft: { ...d, rdate: format(addDays(parseISO(todayDublin()), 1), "yyyy-MM-dd") } }); });  // tomorrow's racing (Irish date) by default
  const meeting = (decl?.meetings || []).find((m) => m.racecourse === d.course);
  const sel = d.staff || [];
  const names = (ids) => (staff || []).filter((u) => ids.includes(u.user_id)).map((u) => u.name);
  const trip = (draft) => ({ race_date: draft.rdate, racecourse: draft.course, staff_ids: draft.staff || [], staff_names: draft.staffNames || [] });
  // a new day or racecourse starts the horse list again; staff changes apply to every horse on the trip
  const setTrip = (p, keep) => { const draft = { ...d, ...p }; set({ ...s, draft, entries: keep ? s.entries.map((e) => ({ ...e, ...trip(draft) })) : [] }); };
  const toggleHorse = (h) => {
    const on = s.entries.some((e) => e.horse_id === h.horse_id);
    set({ ...s, entries: on ? s.entries.filter((e) => e.horse_id !== h.horse_id) : [...s.entries, { horse_id: h.horse_id, horse_name: h.name, ...trip(d) }] });
  };
  const toggleStaff = (u) => { const ids = sel.includes(u.user_id) ? sel.filter((x) => x !== u.user_id) : [...sel, u.user_id]; setTrip({ staff: ids, staffNames: names(ids) }, true); setQ(""); };
  const pull = () => api.post("/portal/declarations/refresh").then(() => { toast.success("Checking HRI — this takes about a minute"); setTimeout(reload, 60000); }).catch((e) => toast.error(errMsg(e)));
  const matches = q.trim() ? (staff || []).filter((u) => !sel.includes(u.user_id) && u.name.toLowerCase().includes(q.trim().toLowerCase())).slice(0, 8) : [];
  const dupNames = new Set((staff || []).map((u) => u.name).filter((n, i, a) => a.indexOf(n) !== i));
  const who = (u) => `${u.name}${u.role === "driver" ? " (driver)" : dupNames.has(u.name) ? ` (${u.role === "wheniwork" ? (u.positions || [])[0] || "When I Work" : u.role.replace("_", " ")})` : ""}`;
  return (
    <div className="mt-1 space-y-2.5" data-testid="racing-trip">
      <div className="grid grid-cols-2 gap-2">
        <DateField label="Race day" value={d.rdate} onChange={(v) => setTrip({ rdate: v, course: "" })} testid="racing-date" btnRef={dateRef} />
        <div className="min-w-0"><span className="block text-[12px] text-[#667781]">Racecourse</span>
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
              {(raceLine(h) || !h.horse_id) && <span className="block text-[12px] leading-[15px] opacity-75">{[raceLine(h), !h.horse_id && "not in YardApp"].filter(Boolean).join(" · ")}</span>}</button>); })}
        </div></div>}
      {meeting && <div><span className="block text-[12px] text-[#667781] mb-1">Staff going {sel.length > 0 && <b className="text-[#1f3a2e]">· {sel.length}</b>}</span>
        <div className="relative">
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Start typing a name (staff or driver)" autoComplete="off" autoCapitalize="words"
            onKeyDown={(e) => { if (e.key === "Enter" && matches[0]) { e.preventDefault(); toggleStaff(matches[0]); } }}
            className="w-full h-9 rounded-lg border border-[#d1d7db] px-3 text-[15px] focus:outline-none focus:border-[#3d6b52]" data-testid="racing-staff-search" />
          {q.trim() && (
            <div className="relative z-30 mt-1 bg-white rounded-[12px] border border-[#dfe3da] shadow-[0_4px_14px_rgba(31,58,46,0.10)] overflow-hidden" data-testid="racing-staff-options">
              {matches.length ? matches.map((u) => (
                <button key={u.user_id} type="button" onMouseDown={(e) => e.preventDefault()} onClick={() => toggleStaff(u)} className="block w-full text-left px-3.5 py-2.5 text-[16px] font-semibold text-[#18261e] border-b border-[#eef0ea] last:border-0 active:bg-[#e4eae0] hover:bg-[#f1f4ee]"
                  data-testid={`racing-staff-option-${u.user_id}`}>{who(u)}</button>
              )) : <p className="px-3 py-2 text-sm text-[#667781]" data-testid="racing-staff-none">No staff match “{q}”</p>}
            </div>
          )}
        </div>
        {sel.length > 0 && <div className="mt-1.5 rounded-lg bg-[#f7f8fa] px-2 py-1" data-testid="racing-staff">
          {sel.map((id) => { const u = (staff || []).find((x) => x.user_id === id) || { user_id: id, name: (d.staffNames || [])[sel.indexOf(id)] || "?" }; return (
            <div key={id} className="flex items-center gap-2 py-0.5 text-[14px] leading-5" data-testid={`racing-staff-${id}`}>
              <span className="flex-1 min-w-0 truncate">{who(u)}</span>
              <button type="button" onClick={() => toggleStaff(u)} aria-label="Remove staff" data-testid={`racing-staff-remove-${id}`}><X className="h-4 w-4 text-[#667781]" /></button>
            </div>); })}
        </div>}
      </div>}
    </div>
  );
}
const dmy2 = (iso) => (iso ? format(parseISO(iso), "dd/MM/yyyy") : "");
const seg = (on) => `flex-1 h-9 rounded-lg text-[14px] font-semibold border transition-colors ${on ? "bg-[#1f3a2e] text-white border-[#1f3a2e]" : "bg-white text-[#1f3a2e] border-[#cfd8cc] active:bg-[#eef1ea]"}`;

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
// the field being typed in stays visible inside the panel while the keyboard is up
function keepInView(panel, el) {
  if (!panel || !el?.getBoundingClientRect) return;
  const p = panel.getBoundingClientRect(), r = el.getBoundingClientRect();
  if (r.top < p.top + 4) panel.scrollTop -= p.top + 4 - r.top;
  else if (r.bottom > p.bottom - 4) panel.scrollTop += r.bottom - (p.bottom - 4);
}

export function StructuredPanel({ s, set, horses, maxH }) {
  const horseRef = useRef(), tempRef = useRef(), noteRef = useRef(), dateRef = useRef(), leftRef = useRef();
  const t = tdef(s);
  const prof = ["chiropractor", "physio"].includes(t?.key) ? t.key : null;
  const { data: seen } = useFetch(prof ? `/visits/last-seen?profession=${prof}` : null, [prof]);
  const d = s.draft;
  const skip = useMemo(() => new Set(s.entries.map((e) => e.horse_id)), [s.entries]);
  const setD = (p) => set({ ...s, draft: { ...d, ...p } });
  const refocus = () => setTimeout(() => horseRef.current?.focus(), 30);
  const add = (state = s) => {
    if (!draftValid(state)) return;
    const nd = { horse: null, hq: "", start: state.draft.start, last: state.draft.last, temp: "", note: "", v: { ...state.draft.v },
      mode: state.draft.mode, race: state.draft.race, days: state.draft.days, customDays: state.draft.customDays, ant: state.draft.ant, product: state.draft.product,
      rdate: state.draft.rdate, course: state.draft.course, staff: state.draft.staff, staffNames: state.draft.staffNames };  // dates and answers carry over; change them per horse if needed
    set({ ...state, entries: insertAt(state.entries, toEntry(state.draft, t), state.draft.at), draft: nd });
    refocus();
  };
  const pick = (h, hq) => {
    if (!h) return setD({ hq });
    const next = { ...s, draft: { ...d, horse: h, hq: "" } };
    set(next);
    if (t.fields === "dates" || t.fields === "leavers" || t.fields === "racing") setTimeout(() => { document.activeElement?.blur?.(); const b = t.fields === "leavers" ? leftRef.current : dateRef.current; b?.focus(); b?.scrollIntoView({ block: "nearest" }); }, 30);  // the next thing to fill in
    else if (t.fields !== "form") setTimeout(() => (t.fields === "temperature" ? tempRef : noteRef).current?.focus(), 30);
  };
  const edit = (i) => {
    if (draftBlocked(s)) { toast.warning(`Finish ${d.horse.name}'s details, or remove that horse, first`); return; }
    let list = s.entries, idx = i;
    if (draftValid(s)) { const at = d.at ?? list.length; list = insertAt(list, toEntry(d, t), at); if (at <= i) idx += 1; }  // keep the horse already being typed
    const e = list[idx];
    set({ ...s, entries: list.filter((_, j) => j !== idx),
      draft: { horse: { id: e.horse_id, name: e.horse_name }, hq: "", start: e.start_date || "", last: e.last_date || "", temp: e.temperature ?? "", note: e.note || "", v: { ...(e.values || {}) }, at: idx,
        mode: e.race_date ? "race" : "custom", race: e.race_date || "", days: e.days || null, customDays: e.days && ![12, 16].includes(e.days), ant: !!e.antepsin_start, product: e.product, left: e.amount_left,
        ...(e.racecourse ? { rdate: e.race_date, course: e.racecourse, staff: e.staff_ids, staffNames: e.staff_names } : {}) } });
  };
  const changeType = () => {
    if ((s.entries.length || d.horse) && !window.confirm("Change type? The horses you've added will be cleared.")) return;
    set({ ...s, type: null, entries: [], q: "", draft: emptyStructured().draft });
  };
  return (
    <div className={`relative z-20 bg-white border-b border-black/5 px-3 py-2 shadow-sm ${maxH ? "shrink min-h-0 overflow-y-auto overscroll-contain" : "shrink-0"}`}
      onFocusCapture={(e) => { const p = e.currentTarget, el = e.target; [80, 400].forEach((ms) => setTimeout(() => keepInView(p, el), ms)); }}
      style={maxH ? { maxHeight: maxH } : undefined} data-testid="structured-panel">
      {!t ? <TypeSearch s={s} set={set} /> : (
        <div>
          <div className="flex items-center justify-between mb-1.5">
            <span className="text-[15px] font-semibold" data-testid="structured-type-title">{t.label}</span>
            <button onClick={changeType} className="text-[13px]" style={{ color: BLUE }} data-testid="structured-change-type">Change</button>
          </div>
          {t.fields !== "racing" && <EntryList t={t} s={s} set={set} onEdit={edit} />}
          {t.fields !== "racing" && <HorsePicker horses={horses} draft={d} seen={prof ? seen || {} : null} onPick={pick} onClear={() => { setD({ horse: null, hq: "" }); refocus(); }} skip={skip} inputRef={horseRef} />}
          {t.fields === "form" && <FormFields t={t} v={d.v || {}} setV={(v) => setD({ v })} products={REG.products} compact={!!maxH} />}
          {t.fields === "dates" && t.key === "peptizole" && <PeptizolePlan d={d} setD={setD} dateRef={dateRef} />}
          {t.key === "antibiotics" && <div className="flex gap-2 mt-2" data-testid="antibiotic-options">
            {ANTIBIOTICS.map((a) => <button key={a} type="button" onClick={() => setD({ product: a })} className={seg(d.product === a)} data-testid={`antibiotic-${a.replace(/\W+/g, "-").toLowerCase()}`}>{a}</button>)}
          </div>}
          {t.fields === "racing" && <RacingTrip s={s} set={set} dateRef={dateRef} />}
          {t.fields === "leavers" && <>
            <span className="block text-[12px] text-[#667781] mt-2 mb-1">Amount left (scoops)</span>
            <div className="flex gap-2" data-testid="leavers-amount">
              {LEFT.map((a, i) => <button key={a} ref={i === 0 ? leftRef : undefined} type="button" onClick={() => { setD({ left: a }); setTimeout(() => tempRef.current?.focus(), 30); }} className={seg(d.left === a)} data-testid={`leavers-amount-${a.replace("/", "-")}`}>{a}</button>)}
            </div>
          </>}
          {t.fields === "dates" && (t.key !== "peptizole" || d.mode !== "race") && (
            <div className="grid grid-cols-2 gap-3 mt-2">
              <DateField label="Start date" value={d.start} onChange={(v) => setD({ start: v, last: d.last && d.last < v ? "" : d.last })} testid="structured-start-date" btnRef={dateRef} />
              <DateField label="Last date" strong value={d.last} min={d.start || undefined} onChange={(v) => setD({ last: v })} testid="structured-last-date" />
            </div>
          )}
          {t.fields === "dates" && t.key === "peptizole" && <AntepsinToggle d={d} setD={setD} />}
          {(t.fields === "temperature" || t.fields === "leavers") && (
            <div className="flex items-center gap-2 mt-2">
              <input ref={tempRef} type="text" inputMode="decimal" pattern="[0-9]*[.,]?[0-9]*" value={d.temp} placeholder={t.fields === "leavers" ? "Temperature °C (optional)" : "Temperature °C"}
                onChange={(e) => setD({ temp: e.target.value.replace(/[^0-9.,]/g, "") })} onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); add(); } }}
                className={fieldCls} data-testid="structured-temperature-input" />
              <span className="text-[15px] text-[#667781]">°C</span>
            </div>
          )}
          {t.fields !== "racing" && <><input ref={noteRef} value={d.note} onChange={(e) => setD({ note: e.target.value.slice(0, 200) })} placeholder={t.fields === "oats" || t.key === "oats_left" || t.fields === "temperature" ? "Note (optional), e.g. left 2 scoops" : "Note (optional)"} autoCapitalize="sentences"
            onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); add(); } }} className={`${fieldCls} mt-2`} data-testid="structured-note-input" />
          <div className="flex items-center justify-between gap-2">
            <button onClick={() => add()} disabled={!draftValid(s)} className="mt-2 text-[14px] font-medium disabled:opacity-40" style={{ color: BLUE }} data-testid="structured-add-to-list">+ Add horse to list</button>
            {draftProblems(s).length > 0 && (
              <span className="mt-2 text-[12px] text-[#c0392b] truncate" data-testid="structured-missing-hint">Still needed: {draftProblems(s).join(", ")}</span>
            )}
          </div></>}
        </div>
      )}
    </div>
  );
}
