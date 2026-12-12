import { safeUrl } from "./util.js";

/* Browser storage can be missing, blocked or full (private mode, blocked cookies, sandboxed iframes).
   Even *reading* the `localStorage` property can throw, so every access is guarded and falls back to memory. */
const mem = new Map();
const noStore = { getItem: () => null, setItem() { throw new Error("storage unavailable"); }, removeItem() {} };
const pick = name => { try { return globalThis[name] ?? noStore; } catch { return noStore; } };
const wrap = name => ({
  get(k) { try { return pick(name).getItem(k); } catch { return mem.get(k) ?? null; } },
  set(k, v) { try { pick(name).setItem(k, v); mem.delete(k); return true; } catch { mem.set(k, v); return false; } },
  del(k) { try { pick(name).removeItem(k); } catch { /* ignore */ } mem.delete(k); },
});
export const local = wrap("localStorage");

export const QUEUE_KEY = "boardblog_v6_queue", PREFS_KEY = "boardblog_v6_prefs";
export const MAX_ITEMS = 500;

/** Validates one queue entry (from storage, import or the v5 format). Returns null if unusable. */
export function sanitizeItem(r) {
  if (!r || typeof r !== "object") return null;
  const url = safeUrl(r.url), id = String(r.id ?? "").slice(0, 64);
  if (!url || !id || typeof r.draft !== "string") return null;
  return {
    id, url, title: String(r.title ?? "").slice(0, 300), lang: /^[a-z]{2,3}$/.test(r.lang) ? r.lang : "en",
    topic: String(r.topic ?? "").slice(0, 90), draft: r.draft.slice(0, 2000), approved: r.approved === true, posted: r.posted === true && r.approved === true,
    linkPolicy: r.linkPolicy === "restricted" ? "restricted" : "unknown", source: r.source === "manual" ? "manual" : "local",
    variant: Number.isInteger(r.variant) && r.variant >= 0 && r.variant < 1e6 ? r.variant : 0,
    created: typeof r.created === "string" && !Number.isNaN(Date.parse(r.created)) ? r.created.slice(0, 40) : new Date().toISOString(),
  };
}
export const sanitizeQueue = a => {
  const seen = new Set(), out = [];
  for (const r of Array.isArray(a) ? a : []) {
    const it = sanitizeItem(r);
    if (it && !seen.has(it.id)) { seen.add(it.id); out.push(it); }
    if (out.length >= MAX_ITEMS) break;
  }
  return out;
};

export function loadQueue() {
  for (const k of [QUEUE_KEY, "boardblog_v5_queue"]) {   // v5 queues are migrated, not lost
    const raw = local.get(k);
    if (raw) { try { return sanitizeQueue(JSON.parse(raw)); } catch { /* corrupt → try next */ } }
  }
  return [];
}
export const saveQueue = q => local.set(QUEUE_KEY, JSON.stringify(q));
export const loadPrefs = () => { try { const p = JSON.parse(local.get(PREFS_KEY) || "{}"); return p && typeof p === "object" && !Array.isArray(p) ? p : {}; } catch { return {}; } };
export const savePrefs = p => local.set(PREFS_KEY, JSON.stringify(p));
