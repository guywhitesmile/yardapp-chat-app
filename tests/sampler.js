(() => {
  if (window.__ya_s) return;
  window.__ya_s = true;
  window.__frames = [];
  let last = "";
  const t0 = performance.now();
  const snap = () => {
    const q = (s) => document.querySelector(`[data-testid="${s}"]`);
    const path = location.pathname + location.search;
    const pg = [...document.querySelectorAll('[data-testid$="-page"], [data-testid^="daily-category-"], [data-testid^="chats"]')].map((e) => e.dataset.testid).slice(0, 2).join("+");
    const parts = [path, `pg=${pg || "NONE"}`];
    const list = q("dailies-page");
    if (list) {
      const rows = document.querySelectorAll('[data-testid^="diary-cat-"]:not([data-testid$="-count"])').length;
      const b = q("diary-cat-treatments-count");
      const tr = q("diary-cat-treatments");
      parts.push(`L:rows=${rows},treat=${b ? b.textContent : "NONE"},treatRow=${!!tr},top=${tr ? Math.round(tr.getBoundingClientRect().top) : "-"},att=${!!q("dailies-attention-row")},acc=${!!q("dailies-accounts-card")}`);
    }
    const nb = q("nav-unread-badge");
    parts.push(`unread=${nb ? nb.textContent : "NONE"}`);
    const ov = q("med-overview");
    if (location.pathname.startsWith("/dailies/c/treatments")) {
      const ph = [...document.querySelectorAll('[data-testid^="med-phase-"]')].filter((e) => /^med-phase-[a-z]+_[a-z]+$/.test(e.dataset.testid));
      if (!location.pathname.includes("treatments/")) {
        parts.push(`O:ov=${!!ov},phases=${ph.length},counts=` + ph.map((e) => {
          const k = e.dataset.testid.replace("med-phase-", "");
          const c = q(`med-phase-count-${k}`); const d = q(`med-phase-done-${k}`);
          return c ? c.textContent : d ? "D" : "-";
        }).join(","));
      } else {
        const rows = [...document.querySelectorAll('[data-testid^="med-row-"]')];
        parts.push(`P:rows=${rows.length},names=${[...document.querySelectorAll('[data-testid^="med-horse-"]')].map((e) => e.textContent).join("|")},status=${[...document.querySelectorAll('[data-testid^="med-status-"]')].map((e) => e.textContent).join("|")},empty=${!!q("med-empty")}`);
      }
      parts.push(`date=${q("diary-date-label")?.textContent || "-"}`);
    }
    parts.push(`spin=${!!document.querySelector("[data-ya-loading]")},snap=${!!document.getElementById("ya-snap")},css=${document.styleSheets.length}`);
    const s = parts.join(" ");
    if (s !== last) { last = s; window.__frames.push([Math.round(performance.now() - t0), s]); }
  };
  window.__snap = snap;
  const raf = () => { snap(); requestAnimationFrame(raf); };
  requestAnimationFrame(raf);
  setInterval(snap, 30);
  new MutationObserver(snap).observe(document, { subtree: true, childList: true, characterData: true, attributes: true });
})();
