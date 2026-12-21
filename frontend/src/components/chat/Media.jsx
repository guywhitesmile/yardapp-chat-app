import { useEffect, useRef, useState } from "react";
import { X, ChevronLeft, ChevronRight, Download, SendHorizontal, Plus, RotateCw, Play } from "lucide-react";
import { getMedia, peekMedia } from "@/lib/media";

export function useAttUrl(id) {
  const [url, setUrl] = useState(() => peekMedia(id));
  useEffect(() => {
    let live = true;
    const hit = peekMedia(id);
    if (hit) setUrl(hit); else getMedia(id).then((u) => live && setUrl(u)).catch(() => {});
    return () => { live = false; };
  }, [id]);
  return url;
}

// WhatsApp-style ring that fills to 100% while a photo, video, file or voice note goes up
export function UploadRing({ up, id, size = 52 }) {
  const r = size / 2 - 4, c = 2 * Math.PI * r, p = Math.max(0.04, up.p || 0);
  const retry = (e) => { e.stopPropagation(); window.dispatchEvent(new CustomEvent("ya:retry-upload", { detail: id })); };
  return (
    <span role="button" tabIndex={0} onClick={up.failed ? retry : (e) => e.stopPropagation()} className="relative shrink-0 rounded-full bg-black/45 flex items-center justify-center cursor-pointer" style={{ height: size, width: size }}
      aria-label={up.failed ? "Tap to retry sending" : `Sending ${Math.round(p * 100)}%`} data-testid={up.failed ? "upload-retry" : "upload-progress"} data-progress={Math.round(p * 100)}>
      {up.failed ? <RotateCw className="h-1/2 w-1/2 text-white" /> : (
        <svg width={size} height={size} className="-rotate-90">
          <circle cx={size / 2} cy={size / 2} r={r} stroke="rgba(255,255,255,0.3)" strokeWidth="3" fill="none" />
          <circle cx={size / 2} cy={size / 2} r={r} stroke="#fff" strokeWidth="3" fill="none" strokeLinecap="round" strokeDasharray={c} strokeDashoffset={c * (1 - p)} style={{ transition: "stroke-dashoffset 0.25s linear" }} />
        </svg>
      )}
    </span>
  );
}

function Thumb({ a, onOpen, extra, cls }) {
  const url = useAttUrl(a.id);
  return (
    <button onClick={onOpen} className={`relative overflow-hidden bg-black/5 ${cls}`} data-testid="msg-image">
      {url && <img src={url} alt={a.filename} decoding="async" className="h-full w-full object-cover" />}
      {extra > 0 && <span className="absolute inset-0 bg-black/45 text-white text-[26px] font-semibold flex items-center justify-center">+{extra}</span>}
    </button>
  );
}

export function VideoAtt({ a }) {
  const url = useAttUrl(a.id);
  return (
    <div className="relative mt-1 w-[260px] max-w-full h-[200px] rounded-[12px] overflow-hidden bg-black/80" data-testid="msg-video">
      {url ? <video controls playsInline preload="metadata" src={url} className="h-full w-full object-cover" />
        : <span className="absolute inset-0 flex items-center justify-center"><Play className="h-10 w-10 text-white/80 fill-current" /></span>}
    </div>
  );
}

export function Album({ images, onOpen }) {
  if (images.length === 1) return <Thumb a={images[0]} onOpen={() => onOpen(0)} cls="block rounded-[12px] mt-1 w-[260px] max-w-full h-[260px]" />;
  const shown = images.slice(0, 4);
  return (
    <div className="grid grid-cols-2 gap-[3px] mt-1 w-[260px] max-w-full rounded-[12px] overflow-hidden" data-testid="msg-album">
      {shown.map((a, i) => <Thumb key={a.id} a={a} onOpen={() => onOpen(i)} cls={`h-[128px] ${images.length === 3 && i === 0 ? "col-span-2" : ""}`} extra={i === 3 ? images.length - 4 : 0} />)}
    </div>
  );
}

function Full({ a }) {
  const url = useAttUrl(a.id);
  return url ? <img src={url} alt={a.filename} className="max-h-full max-w-full object-contain select-none" data-testid="lightbox-image" /> : null;
}

export function Lightbox({ images, index, caption, onClose }) {
  const [i, setI] = useState(index);
  const sx = useRef(null);
  const go = (d) => setI((v) => Math.min(images.length - 1, Math.max(0, v + d)));
  const url = useAttUrl(images[i].id);
  return (
    <div className="fixed inset-0 z-[80] bg-black flex flex-col" data-testid="lightbox"
      onTouchStart={(e) => { sx.current = e.touches[0].clientX; }} onTouchEnd={(e) => { const d = e.changedTouches[0].clientX - (sx.current ?? 0); if (Math.abs(d) > 50) go(d < 0 ? 1 : -1); }}>
      <div className="flex items-center justify-between px-3 pt-[max(env(safe-area-inset-top),10px)] pb-2 text-white">
        <button onClick={onClose} aria-label="Close" data-testid="lightbox-close"><X className="h-7 w-7" /></button>
        <span className="text-[15px]">{i + 1} of {images.length}</span>
        {url ? <a href={url} download={images[i].filename} aria-label="Save" data-testid="lightbox-save"><Download className="h-6 w-6" /></a> : <span className="w-6" />}
      </div>
      <div className="flex-1 flex items-center justify-center relative min-h-0">
        <Full a={images[i]} key={images[i].id} />
        {i > 0 && <button onClick={() => go(-1)} className="absolute left-2 h-10 w-10 rounded-full bg-white/15 text-white hidden sm:flex items-center justify-center" aria-label="Previous"><ChevronLeft /></button>}
        {i < images.length - 1 && <button onClick={() => go(1)} className="absolute right-2 h-10 w-10 rounded-full bg-white/15 text-white hidden sm:flex items-center justify-center" aria-label="Next"><ChevronRight /></button>}
      </div>
      {caption && <p className="text-white text-[16px] px-4 py-3 pb-[max(env(safe-area-inset-bottom),12px)] text-center">{caption}</p>}
    </div>
  );
}

export function PhotoSendPreview({ files, setFiles, onSend, busy }) {
  const [cap, setCap] = useState("");
  const [i, setI] = useState(0);
  const urls = useRef({});
  const urlOf = (f) => (urls.current[f.name + f.size] ||= URL.createObjectURL(f));
  const addRef = useRef();
  const cur = files[Math.min(i, files.length - 1)];
  return (
    <div className="fixed inset-0 z-[80] bg-black flex flex-col" data-testid="photo-preview">
      <div className="flex items-center justify-between px-3 pt-[max(env(safe-area-inset-top),10px)] pb-2 text-white">
        <button onClick={() => setFiles([])} aria-label="Cancel" data-testid="photo-preview-cancel"><X className="h-7 w-7" /></button>
        <span className="text-[15px]">{files.length} photo{files.length > 1 ? "s" : ""}</span><span className="w-7" />
      </div>
      <div className="flex-1 min-h-0 flex items-center justify-center">{cur && (cur.type.startsWith("video/") ? <video src={urlOf(cur)} controls className="max-h-full max-w-full" /> : <img src={urlOf(cur)} alt="" className="max-h-full max-w-full object-contain" />)}</div>
      <div className="flex gap-2 px-3 py-2 overflow-x-auto">
        {files.map((f, j) => (
          <div key={f.name + f.size + j} className={`relative h-14 w-14 shrink-0 rounded-md overflow-hidden border-2 ${j === i ? "border-[#25d366]" : "border-transparent"}`}>
            <button onClick={() => setI(j)} className="h-full w-full">{f.type.startsWith("image/") ? <img src={urlOf(f)} alt="" className="h-full w-full object-cover" /> : <span className="text-white text-xs">video</span>}</button>
            <button onClick={() => { setFiles(files.filter((_, k) => k !== j)); setI(0); }} className="absolute top-0 right-0 bg-black/60 rounded-bl-md" aria-label="Remove photo" data-testid={`photo-remove-${j}`}><X className="h-3.5 w-3.5 text-white" /></button>
          </div>
        ))}
        {files.length < 10 && <button onClick={() => addRef.current.click()} className="h-14 w-14 shrink-0 rounded-md border border-white/40 flex items-center justify-center" aria-label="Add photo" data-testid="photo-add-more"><Plus className="h-6 w-6 text-white" /></button>}
        <input ref={addRef} type="file" hidden multiple accept="image/*,video/*" onChange={(e) => { setFiles([...files, ...Array.from(e.target.files)].slice(0, 10)); e.target.value = ""; }} />
      </div>
      <div className="flex items-end gap-2 px-3 pt-1 pb-[max(env(safe-area-inset-bottom),10px)]">
        <input value={cap} onChange={(e) => setCap(e.target.value)} placeholder="Add a caption…" className="flex-1 h-10 rounded-full bg-[#1f2c33] text-white px-4 text-[16px] focus:outline-none" data-testid="photo-caption" />
        <button disabled={busy || !files.length} onClick={() => onSend(cap)} className="h-11 w-11 rounded-full bg-[#25d366] flex items-center justify-center disabled:opacity-50" aria-label="Send photos" data-testid="photo-send"><SendHorizontal className="h-5 w-5 text-white" /></button>
      </div>
    </div>
  );
}
