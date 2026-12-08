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
// Empty values always go last.
function cellValue(row, i) {
  const cell = row.cells[i];
  if (!cell) return "";
  return (cell.dataset.sort !== undefined ? cell.dataset.sort : cell.textContent).trim();
}

function compareValues(a, b) {
  const blankA = a === "" || a === "–", blankB = b === "" || b === "–";
  if (blankA || blankB) return blankA === blankB ? 0 : (blankA ? 1 : -1);
  const na = Number(a), nb = Number(b);
  if (!Number.isNaN(na) && !Number.isNaN(nb)) return na - nb;
  return a.localeCompare(b, undefined, { numeric: true, sensitivity: "base" });
}

document.querySelectorAll("table.sortable").forEach((table) => {
  const headers = table.tHead ? Array.from(table.tHead.rows[0].cells) : [];
  headers.forEach((th, i) => {
    th.classList.add("sort-header");
    th.title = "Click to sort";
    th.addEventListener("click", () => {
      const dir = th.dataset.dir === "asc" ? "desc" : "asc";
      headers.forEach((h) => { delete h.dataset.dir; });
      th.dataset.dir = dir;
      const body = table.tBodies[0];
      const rows = Array.from(body.rows);
      rows.sort((ra, rb) => {
        const a = cellValue(ra, i), b = cellValue(rb, i);
        const blank = (v) => v === "" || v === "–";
        if (blank(a) || blank(b)) return compareValues(a, b);   // blanks last either way
        const c = compareValues(a, b);
        return dir === "asc" ? c : -c;
      });
      rows.forEach((r) => body.appendChild(r));
    });
  });
});
