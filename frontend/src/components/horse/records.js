import { Pill, Stethoscope, Thermometer, Footprints, Scissors, Truck } from "lucide-react";

// The six horse record sections. Every operation from the chats (structured or AI-read) lands in one by its category.
// the same names, order and icons as the Dailies groups: Dailies shows a day across horses, the horse record the same records across days
export const SECTIONS = [
  { key: "medication", label: "Treatments & Medication", dailies: "treatments", icon: Pill, ink: "#4F46E5", tint: "#EEF2FF" },
  { key: "veterinary", label: "Veterinary", dailies: "veterinary", icon: Stethoscope, ink: "#0E7490", tint: "#ECFEFF" },
  { key: "health", label: "Horse Monitoring", dailies: "monitoring", icon: Thermometer, ink: "#BE123C", tint: "#FFF1F2" },
  { key: "training", label: "Exercise & Feeding", dailies: "exercise_feeding", icon: Footprints, ink: "#15803D", tint: "#F0FDF4" },
  { key: "care", label: "Horse Services", dailies: "services", icon: Scissors, ink: "#B45309", tint: "#FFFBEB" },
  { key: "racing", label: "Racing / Transport", dailies: "racing_movements", icon: Truck, ink: "#6D28D9", tint: "#F5F3FF" },
];
export const SECTION = Object.fromEntries(SECTIONS.map((s) => [s.key, s]));

const CAT = {
  treatments: "medication", medication: "medication", vet: "veterinary", vaccination: "veterinary",
  monitoring: "health", observation: "health", weight: "health", temperature: "health", trot_up: "health",
  feed: "training", feeding: "training", exercise: "training", training: "training", gallops: "training",
  clipping: "care", farriery: "care", farrier: "care", chiropractor: "care", physio: "care", dressing: "care", care: "care",
  movements: "racing", racing_travel: "racing", racing: "racing", travel: "racing",
};
const GROUP = { vet_treatments: "veterinary", veterinary: "veterinary", treatments: "medication", monitoring: "health", exercise_feeding: "training", services: "care", racing_movements: "racing" };
// a chat category's section comes from the server's one mapping (stamped on each record by its identity); other records by their category
export const sectionOf = (op) => op.section || CAT[op.category] || GROUP[op.group] || null;
// observations: chat categories (oats left, leavers) by their section; other feeding notes stay with Exercise & Feeding, as in Dailies
export const obsSection = (o) => o.section || (o.category === "feeding" ? "training" : "health");

const VET_PROCS = ["Stomach scope", "Bloods", "X-ray", "Vaccination", "Antibiotics", "Injection", "Sedation", "Duphalyte", "Tracheal wash", "Xray back", "Treat back",
  "Xray + treat back", "Scope", "Heamo - 1 Litre", "Heamo + Duphalyte", "Duphalyte - 500ml", "Duphalyte - 1 Litre", "Duphalyte 1 Litre + Heamo", "Cartrophen"];  // the Vet Board's own procedures
// the card a piece of vet work belongs to: one of the Vet Board procedures, a short name of its own, or "Other veterinary work"
export const vetProc = (name) => {
  const g = (name || "").split(" · ")[0].trim();
  return VET_PROCS.find((p) => p.toLowerCase() === g.toLowerCase()) || (g && g.length <= 24 ? g : "Other veterinary work");
};
const SVC_NAME = { farrier: "Farrier", farriery: "Farrier", clipping: "Clipping", chiropractor: "Chiropractor", physio: "Physio", dressing: "Dressing" };
export const svcName = (k, fallback) => SVC_NAME[k] || (fallback && fallback.length <= 24 ? fallback : "Other services");

const INSTR = new Set(["instructed", "planned", "rescheduled", "unconfirmed", "not_yet_reported"]);
const DONE = new Set(["reported_completed", "verified_completed"]);
export const stateOf = (op, hid) => (op.horse_outcomes || {})[hid] || op.state;
const dd = (d) => (d ? new Date(`${d.slice(0, 10)}T12:00:00`).toLocaleDateString("en-IE", { weekday: "short", day: "numeric", month: "short" }) : "");
// one line per lifecycle step for this horse: "Rescheduled Mon 23 Dec → Wed 25 Dec · reason · who", "Cancelled · reason · who"
export const lifeLines = (events, hid) => (events || []).filter((e) => !hid || !e.horse_ids?.length || e.horse_ids.includes(hid)).map((e) => [
  ({ reschedule: `Rescheduled ${dd(e.from_date)} → ${dd(e.to_date)}`, cancel: "Cancelled", postpone: "Postponed", not_done: "Not done", reopen: "Reopened" })[e.action] || e.action,
  e.reason, e.by_name].filter(Boolean).join(" · "));
export function kindOf(state) {
  if (INSTR.has(state)) return { label: "Instruction", cls: "bg-white text-[#4B5563] ring-1 ring-[#D1D5DB]" };
  if (DONE.has(state)) return { label: state === "verified_completed" ? "Done · verified" : "Done", cls: "bg-[#E7F6EC] text-[#166534]" };
  if (state === "observed") return { label: "Noted", cls: "bg-[#F3F4F6] text-[#374151]" };
  if (state === "cancelled") return { label: "Cancelled", cls: "bg-[#FEF2F2] text-[#B91C1C]" };
  if (state === "confirmed_not_done") return { label: "Not done", cls: "bg-[#FEF2F2] text-[#B91C1C]" };
  return { label: "Recorded", cls: "bg-[#F3F4F6] text-[#374151]" };
}
export const linked = (op, coll) => (op.links || []).some((l) => l.collection === coll);
// a cancellation that was really a postponement says so
export const pillOf = (op, st, hid) => {
  const last = (op.outcomes || []).filter((e) => !hid || !e.horse_ids?.length || e.horse_ids.includes(hid)).at(-1);
  return st === "cancelled" && last?.action === "postpone" ? { label: "Postponed", cls: "bg-[#FFF7ED] text-[#9A3412]" } : kindOf(st);
};
export const chatLink = (src) => (src?.channel_id && src?.message_id ? `/chat/${src.channel_id}?m=${src.message_id}` : null);
export const opChat = (op) => chatLink((op.evidence || []).find((e) => e.message_id && e.channel_id));

const today = () => new Date().toLocaleDateString("en-CA", { timeZone: "Europe/Dublin" });
// Reported medication periods: current, upcoming or previous by their dates.
export function medGroups(treatments) {
  const t = today(), g = { current: [], upcoming: [], previous: [], cancelled: [] };
  for (const x of treatments || []) {
    if (["cancelled", "withdrawn"].includes(x.status) || ["cancelled", "duplicate"].includes(x.course_log?.status)) { g.cancelled.push(x); continue; }
    if (x.start_date && x.start_date > t) g.upcoming.push(x);
    else if (x.end_date && x.end_date < t) g.previous.push(x);
    else if (x.status === "completed" || x.status === "stopped") g.previous.push(x);
    else g.current.push(x);
  }
  g.upcoming.sort((a, b) => (a.start_date || "").localeCompare(b.start_date || ""));
  g.previous.sort((a, b) => (b.end_date || b.start_date || "").localeCompare(a.end_date || a.start_date || ""));
  return g;
}
export const series = (ms, type) => (ms || []).filter((m) => m.type === type && !m.withdrawn && m.value !== "" && !Number.isNaN(Number(m.value)))
  .map((m) => ({ ...m, v: Number(m.value), at: m.occurred_at || m.created_at }))
  .sort((a, b) => (a.at || "").localeCompare(b.at || ""));
