const ESC = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
export const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ESC[c]);

/** Returns a normalised http(s) URL or "" – blocks javascript:, data:, credentials, etc. */
export function safeUrl(u) {
  try { const x = new URL(String(u)); return (x.protocol === "http:" || x.protocol === "https:") && !x.username && !x.password ? x.href : ""; }
  catch { return ""; }
}

export const hash32 = s => { let h = 2166136261; for (const c of String(s)) { h ^= c.codePointAt(0); h = Math.imul(h, 16777619); } return h >>> 0; };
export const escRe = s => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
export const debounce = (fn, ms) => { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; };
