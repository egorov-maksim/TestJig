// Copy buttons. navigator.clipboard only works on https/localhost, so fall back
// to execCommand for when the page is opened by IP address over plain http.
async function copyText(text) {
  if (navigator.clipboard && window.isSecureContext) {
    try { await navigator.clipboard.writeText(text); return true; } catch (e) { /* fall through */ }
  }
  const ta = document.createElement("textarea");
  ta.value = text;
  ta.style.position = "fixed";
  ta.style.opacity = "0";
  document.body.appendChild(ta);
  ta.select();
  let ok = false;
  try { ok = document.execCommand("copy"); } catch (e) { ok = false; }
  ta.remove();
  return ok;
}

document.querySelectorAll(".copy-btn").forEach((btn) => {
  btn.addEventListener("click", async () => {
    const src = document.getElementById(btn.dataset.source);
    const label = btn.textContent;
    const ok = await copyText(src.value !== undefined && src.tagName === "TEXTAREA" ? src.value : src.textContent);
    btn.textContent = ok ? "Copied ✓" : "Copy failed – select the text manually";
    setTimeout(() => { btn.textContent = label; }, 2000);
  });
});

// Sortable tables: click a column heading to sort by it, click again to reverse.
// A cell's data-sort attribute, when present, is used instead of its text.
// Empty values always go last. The chosen sort is remembered for this browser tab,
// so it survives the list page reloading itself when a new test arrives.
const isBlank = (v) => v === "" || v === "–";

function cellValue(row, i) {
  const cell = row.cells[i];
  if (!cell) return "";
  return (cell.dataset.sort !== undefined ? cell.dataset.sort : cell.textContent).trim();
}

function compareValues(a, b) {
  const na = Number(a), nb = Number(b);
  if (!Number.isNaN(na) && !Number.isNaN(nb)) return na - nb;
  return a.localeCompare(b, undefined, { numeric: true, sensitivity: "base" });
}

document.querySelectorAll("table.sortable").forEach((table, t) => {
  const headers = table.tHead ? Array.from(table.tHead.rows[0].cells) : [];
  const key = "sort:" + location.pathname + location.search + ":" + t;

  function sortBy(i, dir) {
    headers.forEach((h) => { delete h.dataset.dir; });
    headers[i].dataset.dir = dir;
    const body = table.tBodies[0];
    const rows = Array.from(body.rows);
    rows.sort((ra, rb) => {
      const a = cellValue(ra, i), b = cellValue(rb, i);
      if (isBlank(a) || isBlank(b)) return isBlank(a) - isBlank(b);   // blanks last either way
      const c = compareValues(a, b);
      return dir === "asc" ? c : -c;
    });
    rows.forEach((r) => body.appendChild(r));
  }

  headers.forEach((th, i) => {
    th.classList.add("sort-header");
    th.title = "Click to sort";
    th.addEventListener("click", () => {
      const dir = th.dataset.dir === "asc" ? "desc" : "asc";
      sortBy(i, dir);
      try { sessionStorage.setItem(key, JSON.stringify([i, dir])); } catch (e) { /* storage off */ }
    });
  });

  try {
    const saved = JSON.parse(sessionStorage.getItem(key) || "null");
    if (saved && headers[saved[0]]) sortBy(saved[0], saved[1]);
  } catch (e) { /* ignore a bad saved value */ }
});

// List page: reload when a new test has been imported by the background sync.
(function () {
  const live = document.getElementById("live");
  if (!live) return;
  const seen = live.dataset.latest;
  setInterval(async () => {
    if (document.hidden) return;
    try {
      const r = await fetch(live.dataset.url, { cache: "no-store" });
      if (r.ok && String((await r.json()).id) !== seen) location.reload();
    } catch (e) { /* server restarting: try again next time */ }
  }, 5000);
})();
