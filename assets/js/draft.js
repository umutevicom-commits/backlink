import { hash32, escRe } from "./util.js";
import { T } from "./templates.js";

export const LOCAL_LANGS = Object.keys(T);
export const hasTemplates = lang => Object.hasOwn(T, lang);

/* ── topic selection: only ever a real heading (or the page title) of the article ── */
const BAD_HEAD_START = /^(comments?|replies|reply|respond|leave|related|share|sharing|subscribe|follow|search|menu|recent|popular|archives?|categories|category|tags?|newsletter|navigation|contact|about|sidebar|cookie|privacy|you may also|read more|more from)\b/i;
const BAD_HEAD_ANY = /yorum|abone|ilgili|评论|回复|相关|关于|搜索|コメント|関連|댓글|commentaire|kommentar|комментар|comentario|comentário|komentar|commento|reactie|تعليق/i;
const GENERIC_HEAD = new Set(("introduction|intro|conclusion|conclusions|summary|overview|faq|faqs|final thoughts|tldr|tl;dr|table of contents|contents|giriş|sonuç|özet|sonuç olarak|içindekiler|sık sorulan sorular|简介|前言|总结|结论|目录|はじめに|まとめ|目次|introducción|conclusión|resumen|einleitung|fazit|zusammenfassung|résumé|introdução|conclusão|введение|заключение|вывод|서론|결론|pendahuluan|kesimpulan|introduzione|conclusione|inleiding|conclusie|مقدمة|خاتمة").split("|"));
const CJK = /[぀-ヿ一-鿿가-힯]/;
const normHead = h => h.toLowerCase().replace(/[\s:：.!?。]+$/u, "").trim();
export const goodHeading = h => {
  const min = CJK.test(h) ? 2 : 4;
  return h.length >= min && h.length <= 70 && !BAD_HEAD_START.test(h) && !BAD_HEAD_ANY.test(h) && !GENERIC_HEAD.has(normHead(h));
};

/** Picks the most specific real heading (falls back to the title). Never invents a topic. */
export function pickTopic(ctx = {}, seed = 0) {
  const heads = (ctx.headings || []).filter(h => typeof h === "string" && goodHeading(h.trim()));
  if (heads.length) return heads[Math.abs(seed) % heads.length].trim();
  const t = String(ctx.title || "").replace(/\s*[|\-–—]\s*[^|\-–—]{2,40}$/, "").trim();   // drop " | Site name"
  return t.length >= (CJK.test(t) ? 2 : 4) ? t.slice(0, 80) : "";
}

/** Best-effort language guess from a short heading (script detection; Latin text → Turkish if it has Turkish letters, else English). */
export function guessLang(text) {
  if (/[\u3040-\u30ff]/.test(text)) return "ja";
  if (/[\uac00-\ud7af]/.test(text)) return "ko";
  if (/[\u4e00-\u9fff]/.test(text)) return "zh";
  if (/[\u0400-\u04ff]/.test(text)) return "ru";
  if (/[\u0600-\u06ff]/.test(text)) return "ar";
  return /[çğıöşüÇĞİÖŞÜ]/.test(text) ? "tr" : "en";
}

export const linkLine = (lang, url) => (T[lang] || T.en).link.replace("{u}", () => url);

/** Deterministic: the same article + variant always gives the same draft; each variant steps through the open/close grid. */
export function localDraft(item, variant = 0) {
  const lang = hasTemplates(item.lang) ? item.lang : "en", tpl = T[lang];
  const h = hash32(item.id), ctx = item.context || {};
  const topic = pickTopic(ctx, h + variant);
  if (!topic) return { text: "", lang, fallback: lang !== item.lang, reason: "no_topic", variant, topic: "" };
  const n = tpl.open.length, m = tpl.close.length;
  const open = tpl.open[(h + variant) % n], close = tpl.close[((h >>> 8) + variant * 5 + Math.floor(variant / n) + 1) % m];
  const q = tpl.q[0] + topic + tpl.q[1];
  return { text: `${open.replace("{t}", () => q)} ${close}`, lang, fallback: lang !== item.lang, variant, topic };
}

/** Tries successive variants and keeps the one least similar to the drafts already in the queue (avoids repeated footprints). */
export function bestDraft(item, others = [], start = 0, tries = 16) {
  let best = null;
  for (let i = 0; i < tries; i++) {
    const d = localDraft(item, start + i);
    if (!d.text) return d;
    const sim = others.reduce((mx, o) => Math.max(mx, similarity(d.text, o)), 0);
    if (!best || sim < best.sim) best = { ...d, sim };
    if (sim < 0.35) break;
  }
  return best;
}

/* ── link handling: the draft text is the single source of truth ── */
const hostOf = url => url.replace(/^https?:\/\//, "");
export const hasLink = (text, url) => !!url && text.includes(hostOf(url));
export function setLink(text, on, lang, url) {
  const host = hostOf(url);
  const base = text.replace(new RegExp("\\n*[^\\n]*" + escRe(host) + "[^\\n]*$"), "").trimEnd();
  return on ? `${base}\n\n${linkLine(lang, url)}` : base;
}
export const stripUrls = s => s.replace(/https?:\/\/\S+|www\.\S+/gi, "").replace(/\s{2,}/g, " ").trim();

/* ── quality gate ── */
const GENERIC = ["great post", "nice post", "good post", "nice article", "great article", "very informative", "keep up the good work", "good job", "thanks for sharing", "harika yazı", "güzel paylaşım", "elinize sağlık", "çok faydalı bir paylaşım", "写得好", "写得很好", "不错的文章", "excelente artículo", "muy interesante", "toller beitrag", "super artikel", "très intéressant", "ótimo post", "отличная статья", "素晴らしい記事", "좋은 글 감사"];
const BARE_DOMAIN = /\b[\p{L}\p{N}-]{2,}\.(?:com|net|org|info|io|co|me|biz|xyz|online|site|blog|app|ru|cn|tr|de|fr|es|br|jp|uk)\b/iu;
export function tokens(text) {
  const t = text.toLowerCase();
  if (CJK.test(t)) { const cs = [...t.replace(/[^぀-ヿ一-鿿가-힯]/g, "")]; return cs.slice(0, -1).map((c, i) => c + cs[i + 1]); }
  return t.match(/[\p{L}\p{N}]+/gu) || [];
}
const gramCache = new Map();
const grams = (text, n = 3) => {
  let g = gramCache.get(text);
  if (g) return g;
  const toks = tokens(text);
  g = new Set(toks.length < n ? [toks.join(" ")] : toks.slice(0, toks.length - n + 1).map((_, i) => toks.slice(i, i + n).join(" ")));
  if (gramCache.size > 3000) gramCache.clear();        // bounded: no memory growth over a long session
  gramCache.set(text, g);
  return g;
};
export function similarity(a, b) {
  const A = grams(a), B = grams(b); let i = 0;
  for (const x of A) if (B.has(x)) i++;
  const u = A.size + B.size - i; return u ? i / u : 0;
}

/** Returns [{code, level:"error"|"warn"}]. Errors block approval. */
export function checkDraft(text, { url = "", linkPolicy = "unknown", others = [] } = {}) {
  const out = [], s = text.trim(), tk = tokens(s), cjk = CJK.test(s), low = s.toLowerCase();
  if (!s) return [{ code: "empty", level: "error" }];
  if (s.length < (cjk ? 12 : 25)) out.push({ code: "short", level: "warn" });
  if (s.length > (cjk ? 300 : 600)) out.push({ code: "long", level: "warn" });
  if (hasLink(s, url) && linkPolicy === "restricted") out.push({ code: "link_restricted", level: "error" });
  const rest = url ? s.split(url).join("").split(hostOf(url)).join("") : s;
  if (/https?:\/\/\S+|www\.\S+/i.test(rest)) out.push({ code: "foreign_url", level: "error" });
  else if (BARE_DOMAIN.test(rest)) out.push({ code: "bare_domain", level: "warn" });
  if (GENERIC.some(g => low.includes(g))) out.push({ code: "generic", level: "warn" });
  if (tk.length >= 8 && new Set(tk).size / tk.length < (cjk ? 0.4 : 0.65)) out.push({ code: "repetitive", level: "warn" });
  const sim = others.reduce((mx, o) => Math.max(mx, similarity(s, o)), 0);
  if (sim >= 0.8) out.push({ code: "duplicate", level: "error" }); else if (sim >= 0.5) out.push({ code: "similar", level: "warn" });
  return out;
}
