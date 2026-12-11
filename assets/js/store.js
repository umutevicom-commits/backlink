import { safeUrl } from "./util.js";
const mem = new Map();
const wrap = st => ({
  get(k) { try { return st.getItem(k); } catch { return mem.get(k) ?? null; } },
  set(k, v) { try { st.setItem(k, v); return true; } catch { mem.set(k, v); return false; } },
  del(k) { try { st.removeItem(k); } catch { /* ignore */ } mem.delete(k); },
});
export const local = wrap(typeof localStorage !== "undefined" ? localStorage : { getItem: () => null, setItem() { throw 0; }, removeItem() {} });
export const session = wrap(typeof sessionStorage !== "undefined" ? sessionStorage : { getItem: () => null, setItem() { throw 0; }, removeItem() {} });

export const QUEUE_KEY = "boardblog_v6_queue", PREFS_KEY = "boardblog_v6_prefs";
const MAX_ITEMS = 500;

/** Validates one queue entry (from storage, import or the v5 format). Returns null if unusable. */
export function sanitizeItem(r) {
  if (!r || typeof r !== "object") return null;
  const url = safeUrl(r.url), id = String(r.id ?? "").slice(0, 64);
  if (!url || !id || typeof r.draft !== "string") return null;
  return {
    id, url, title: String(r.title ?? "").slice(0, 300), lang: /^[a-z]{2,3}$/.test(r.lang) ? r.lang : "en",
    draft: r.draft.slice(0, 2000), approved: r.approved === true, posted: r.posted === true,
    linkPolicy: r.linkPolicy === "restricted" ? "restricted" : "unknown", source: String(r.source ?? "local").slice(0, 20),
    variant: Number.isInteger(r.variant) ? r.variant : 0, created: typeof r.created === "string" ? r.created.slice(0, 40) : new Date().toISOString(),
  };
}
export const sanitizeQueue = a => (Array.isArray(a) ? a : []).map(sanitizeItem).filter(Boolean).slice(0, MAX_ITEMS);

export function loadQueue() {
  for (const k of [QUEUE_KEY, "boardblog_v5_queue"]) {   // v5 queues are migrated, not lost
    const raw = local.get(k);
    if (raw) { try { return sanitizeQueue(JSON.parse(raw)); } catch { /* corrupt → try next */ } }
  }
  return [];
}
export const saveQueue = q => local.set(QUEUE_KEY, JSON.stringify(q));
export const loadPrefs = () => { try { return JSON.parse(local.get(PREFS_KEY) || "{}") || {}; } catch { return {}; } };
export const savePrefs = p => local.set(PREFS_KEY, JSON.stringify(p));
