import { useEffect, useRef, useState } from "react";
import { Pill, FlaskConical, Wheat, Thermometer, Search, Copy, Check, RotateCcw, Image as ImageIcon } from "lucide-react";
import { toast } from "sonner";
import { api, errMsg, newId } from "@/lib/api";
import { useMe } from "@/App";
import { Page, Big } from "@/components/v3";
import { STYPES, StructuredPanel, emptyStructured, allEntries, draftBlocked } from "@/components/StructuredInput";
import { waText } from "@/lib/waFormat";
import { tableImage } from "@/lib/waImage";

const ICONS = { peptizole: Pill, antepsin: FlaskConical, oats_left: Wheat, temperatures: Thermometer };
const TINT = { peptizole: "#EEF2FF", antepsin: "#ECFDF5", oats_left: "#FEF6E7", temperatures: "#FDECEC" };
const INK = { peptizole: "#3B3FB6", antepsin: "#0B7A55", oats_left: "#9A6200", temperatures: "#B42318" };

function Tiles({ q, onPick }) {
  const n = q.trim().toLowerCase();
  const list = STYPES.filter((t) => !n || t.label.toLowerCase().includes(n));
  if (!list.length) return <p className="mt-6 text-[15px] text-[#6b7280]" data-testid="hdd-no-match">Nothing matches. Try Peptizole, Antepsin, Oats or Temperatures.</p>;
  return (
    <div className="grid grid-cols-2 gap-3 mt-5" data-testid="hdd-tiles">
      {list.map((t) => {
        const Icon = ICONS[t.key] || Pill;
        return (
          <button key={t.key} onClick={() => onPick(t.key)} className="aspect-[1.15] rounded-[22px] p-4 flex flex-col justify-between text-left active:scale-[0.97] transition-transform"
            style={{ background: TINT[t.key] || "#F1F4EE" }} data-testid={`hdd-tile-${t.key}`}>
            <span className="h-11 w-11 rounded-2xl bg-white/80 flex items-center justify-center"><Icon className="h-6 w-6" style={{ color: INK[t.key] || "#1f3a2e" }} strokeWidth={1.9} /></span>
            <span className="text-[16px] font-bold leading-tight text-[#111b21]">{t.label}</span>
          </button>
        );
      })}
    </div>
  );
}

function PictureShare({ done }) {
  const [img, setImg] = useState(null);
  useEffect(() => {
    let url;
    tableImage(done.type, done.rows, { by: done.by, at: done.at }).then((blob) => { if (blob) { url = URL.createObjectURL(blob); setImg({ blob, url }); } });
    return () => { if (url) URL.revokeObjectURL(url); };
  }, [done]);
  const name = `${done.type}-${done.at.slice(0, 10)}.png`;
  const share = async () => {
    const file = new File([img.blob], name, { type: "image/png" });
    if (navigator.canShare?.({ files: [file] })) {
      try { await navigator.share({ files: [file] }); } catch (e) { if (e.name !== "AbortError") toast.error("Couldn't open sharing"); }
      return;
    }
    const a = document.createElement("a"); a.href = img.url; a.download = name; a.click();  // desktop: save the picture to attach in WhatsApp
    toast.success("Picture saved: attach it in WhatsApp");
  };
  return (
    <>
      <button onClick={share} disabled={!img} className="mt-3 w-full h-14 rounded-full border-2 border-[#25D366] text-[#128C4B] text-[17px] font-bold flex items-center justify-center gap-2 disabled:opacity-40 active:opacity-90" data-testid="hdd-share-picture">
        <ImageIcon className="h-5 w-5" />Share as picture
      </button>
      {img && <img src={img.url} alt="Table picture to share" className="mt-4 w-full rounded-2xl border border-[#e5e7eb]" data-testid="hdd-picture-preview" />}
    </>
  );
}

function Shared({ done, onNew }) {
  const { text, cid } = done;
  const [copied, setCopied] = useState(false);
  const [undone, setUndone] = useState(false);
  const undo = async () => {
    if (!window.confirm("Undo this entry? It will be removed from the horse records.")) return;
    try { await api.post(`/horse-dailies-demo/${cid}/undo`); setUndone(true); toast.success("Removed from the horse records"); } catch (e) { toast.error(errMsg(e)); }
  };
  const copy = async () => { try { await navigator.clipboard.writeText(text); setCopied(true); setTimeout(() => setCopied(false), 1500); } catch { toast.error("Couldn't copy"); } };
  const preview = text.replace(/```\n?/g, "").replace(/^\*(.+)\*$/m, "$1").replace(/^_(.+)_$/m, "$1").split("\n");
  return (
    <div data-testid="hdd-done">
      {undone ? <p className="mt-4 text-[15px] text-[#b42318] font-semibold" data-testid="hdd-undone">Undone: removed from the horse records</p>
        : <p className="mt-4 text-[15px] text-[#0B7A55] font-semibold flex items-center gap-1.5" data-testid="hdd-saved"><Check className="h-4 w-4" /> Saved to the horse records
          <button onClick={undo} className="ml-auto text-[14px] font-medium text-[#6b7280] underline underline-offset-2" data-testid="hdd-undo">Undo</button></p>}
      <div className="mt-3 rounded-[18px] bg-[#efeae2] p-3">
        <div className="ml-auto max-w-[95%] w-fit rounded-[10px] rounded-tr-sm bg-[#d9fdd3] px-2.5 py-2 shadow-sm" data-testid="hdd-preview">
          <b className="block text-[15px]">{preview[0]}</b>
          <pre className="wa-mono mt-1 text-[12.5px] leading-[18px] whitespace-pre overflow-x-auto text-[#111b21]">{preview.slice(1, -1).join("\n")}</pre>
          <i className="block mt-1 text-[12px] text-[#667781]">{preview[preview.length - 1]}</i>
        </div>
      </div>
      <a href={`https://wa.me/?text=${encodeURIComponent(text)}`} target="_blank" rel="noreferrer"
        className="mt-5 h-14 rounded-full bg-[#25D366] text-white text-[17px] font-bold flex items-center justify-center gap-2 active:opacity-90" data-testid="hdd-share-whatsapp">
        <svg viewBox="0 0 24 24" className="h-6 w-6" fill="currentColor"><path d="M17.5 14.4c-.3-.1-1.8-.9-2-1s-.5-.1-.7.1-.8 1-.9 1.2-.3.2-.6.1a8.2 8.2 0 0 1-2.4-1.5 9 9 0 0 1-1.7-2.1c-.2-.3 0-.5.1-.6l.4-.5.3-.5v-.5l-.9-2.2c-.2-.6-.5-.5-.7-.5h-.6a1.1 1.1 0 0 0-.8.4 3.4 3.4 0 0 0-1 2.5 6 6 0 0 0 1.2 3.1 13.4 13.4 0 0 0 5.2 4.6c1.9.8 2.7.9 3.6.7a3 3 0 0 0 2-1.4 2.4 2.4 0 0 0 .2-1.4c-.1-.2-.4-.3-.7-.4zM12 21.8a9.8 9.8 0 0 1-5-1.4l-.4-.2-3.7 1 1-3.6-.2-.4A9.8 9.8 0 1 1 12 21.8zm8.4-18.2A11.8 11.8 0 0 0 1.8 17.8L.1 24l6.4-1.7A11.8 11.8 0 0 0 23.8 12a11.7 11.7 0 0 0-3.4-8.4z" /></svg>
        Share on WhatsApp
      </a>
      <PictureShare done={done} />
      <div className="grid grid-cols-2 gap-3 mt-3">
        <button onClick={copy} className="h-12 rounded-full border border-[#e5e7eb] text-[15px] font-semibold flex items-center justify-center gap-2" data-testid="hdd-copy">
          {copied ? <Check className="h-4 w-4" /> : <Copy className="h-4 w-4" />}{copied ? "Copied" : "Copy text"}
        </button>
        <button onClick={onNew} className="h-12 rounded-full border border-[#e5e7eb] text-[15px] font-semibold flex items-center justify-center gap-2" data-testid="hdd-new">
          <RotateCcw className="h-4 w-4" />New entry
        </button>
      </div>
    </div>
  );
}

export default function HorseDailiesDemo() {
  const me = useMe();
  const [s, setS] = useState({ ...emptyStructured(), open: true });
  const [horses, setHorses] = useState([]);
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(null);
  const cid = useRef(newId());
  useEffect(() => { api.get("/horses", { params: { status: "active" } }).then((r) => setHorses(r.data.map((h) => ({ id: h.id, name: h.name })))).catch(() => {}); }, []);
  const entries = s.type ? allEntries(s) : [];
  const reset = () => { setS({ ...emptyStructured(), open: true }); setDone(null); cid.current = newId(); };
  const submit = async () => {
    if (draftBlocked(s)) return toast.warning(`Finish ${s.draft.horse.name}'s details, or remove that horse, first`);
    if (!entries.length) return toast.warning("Add at least one horse");
    setBusy(true);
    try {
      const r = await api.post("/horse-dailies-demo", { client_id: cid.current, type: s.type, entries: entries.map(({ horse_name, ...e }) => e) });
      const failed = (r.data.entries || []).filter((e) => e.status !== "saved").length;
      if (failed) toast.warning(`${failed} horse(s) couldn't be saved to the records`);
      const saved = Object.fromEntries((r.data.entries || []).map((e) => [e.horse_id, e.values || {}]));
      const rows = entries.map((e) => (saved[e.horse_id]?.temperature_c != null ? { ...e, temperature: saved[e.horse_id].temperature_c } : e));  // share exactly what was saved
      setDone({ text: waText(s.type, rows, { by: me?.name, at: r.data.reported_at || new Date().toISOString() }), cid: cid.current, type: s.type, rows, by: me?.name, at: r.data.reported_at || new Date().toISOString() });
    } catch (e) { toast.error(errMsg(e)); } finally { setBusy(false); }
  };
  return (
    <Page testid="horse-dailies-demo">
      <div className="flex items-center gap-2"><Big small>Horse Dailies</Big><span className="mt-1 rounded-full bg-[#FEF3C7] text-[#92400E] text-[12px] font-bold px-2 py-0.5" data-testid="hdd-demo-badge">DEMO</span></div>
      {done ? <Shared done={done} onNew={reset} /> : !s.type ? (
        <>
          <div className="relative mt-4">
            <Search className="h-5 w-5 text-[#6b7280] absolute left-4 top-1/2 -translate-y-1/2" />
            <input value={s.q} onChange={(e) => setS({ ...s, q: e.target.value })} placeholder="What would you like to do?" autoComplete="off"
              onKeyDown={(e) => { const n = s.q.trim().toLowerCase(); const t = STYPES.find((x) => x.label.toLowerCase().includes(n)); if (e.key === "Enter" && n && t) setS({ ...s, type: t.key }); }}
              className="w-full h-12 rounded-full bg-[#f1f3f4] pl-12 pr-4 text-[16px] focus:outline-none focus:ring-2 focus:ring-[#1f8a44]/30" data-testid="hdd-search" />
          </div>
          <Tiles q={s.q} onPick={(k) => setS({ ...s, type: k })} />
        </>
      ) : (
        <>
          <div className="mt-4 rounded-2xl border border-[#e5e7eb] overflow-visible [&>[data-testid=structured-panel]]:rounded-2xl [&>[data-testid=structured-panel]]:border-0 [&>[data-testid=structured-panel]]:shadow-none [&>[data-testid=structured-panel]]:py-3">
            <StructuredPanel s={s} set={setS} horses={horses} />
          </div>
          <button onClick={submit} disabled={busy || !entries.length} className="mt-5 w-full h-14 rounded-full bg-[#1f8a44] text-white text-[17px] font-bold disabled:opacity-40 active:opacity-90" data-testid="hdd-submit">
            {busy ? "Saving…" : `Submit${entries.length ? ` (${entries.length} horse${entries.length > 1 ? "s" : ""})` : ""}`}
          </button>
        </>
      )}
    </Page>
  );
}
