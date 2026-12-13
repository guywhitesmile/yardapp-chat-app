import { STYPES } from "@/components/StructuredInput";

const dm = (d) => (d ? `${d.slice(8, 10)}/${d.slice(5, 7)}` : "");
const pad = (s, n) => s + " ".repeat(Math.max(0, n - s.length));

// WhatsApp has no tables: a ``` block is monospace, so padded columns line up exactly on the phone.
export function waText(type, entries, { by, at } = {}) {
  const t = STYPES.find((x) => x.key === type);
  const dates = t.fields === "dates", temp = t.fields === "temperature";
  const W = Math.min(Math.max(5, ...entries.map((e) => e.horse_name.length)), dates ? 17 : 22);
  const head = dates ? `${pad("Horse", W)}  Start  Last` : temp ? `${pad("Horse", W)}  Temp` : "Horse";
  const rows = [head, "-".repeat(dates ? W + 14 : temp ? W + 7 : Math.max(5, ...entries.map((e) => e.horse_name.length)))];
  for (const e of entries) {
    const vals = dates ? `  ${dm(e.start_date)}  ${dm(e.last_date)}` : temp ? `  ${Number(e.temperature).toFixed(1)}°` : "";
    if (!vals) rows.push(e.horse_name);
    else if (e.horse_name.length > W) rows.push(e.horse_name, pad("", W) + vals);  // long names get their own line; values stay in their column
    else rows.push(pad(e.horse_name, W) + vals);
    if (e.note) rows.push(`  > ${e.note}`);
  }
  const when = at ? new Date(at).toLocaleString("en-IE", { timeZone: "Europe/Dublin", weekday: "short", day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" }) : "";
  return [`*${t.label}*`, "```", ...rows, "```", [by, when].filter(Boolean).length ? `_${[by, when].filter(Boolean).join(" · ")}_` : ""].filter(Boolean).join("\n");
}
