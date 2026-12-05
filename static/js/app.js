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
