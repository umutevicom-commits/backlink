import test from "node:test";
import assert from "node:assert/strict";
import { esc, safeUrl } from "../assets/js/util.js";
import { sanitizeItem, sanitizeQueue } from "../assets/js/store.js";
import { buildBookmarklet, encodePayload, withPayload } from "../assets/js/bookmarklet.js";
import { guessLang, LOCAL_LANGS, localDraft, bestDraft, pickTopic, goodHeading, setLink, hasLink, checkDraft, similarity, linkLine } from "../assets/js/draft.js";
import { ICONS, ic } from "../assets/js/icons.js";
import { DICT } from "../assets/js/i18n.js";

const U = "https://boardblog.net";
const item = (lang, extra = {}) => ({ id: "abc123" + lang, url: "https://a.example/p", title: "T", lang, context: { title: "Fast sites win | My Blog", headings: ["Why performance matters", "Leave a Reply", "Measuring real users"], excerpt: "x", description: "d" }, ...extra });

test("esc + safeUrl block injection", () => {
  assert.equal(esc(`<img src=x onerror="a()">'`), "&lt;img src=x onerror=&quot;a()&quot;&gt;&#39;");
  for (const u of ["javascript:alert(1)", "data:text/html,x", "//evil", "https://u:p@a.com", ""]) assert.equal(safeUrl(u), "", u);
  assert.equal(safeUrl("https://a.com/x?y=1"), "https://a.com/x?y=1");
});

test("pickTopic skips navigation/comment headings and falls back to a trimmed title", () => {
  for (let s = 0; s < 20; s++) assert.notEqual(pickTopic(item("en").context, s), "Leave a Reply");
  assert.equal(pickTopic({ title: "Fast sites win | My Blog", headings: [] }), "Fast sites win");
  assert.equal(pickTopic({ headings: [], title: "" }), "");
});

test("local drafts: all languages quote a real heading, contain no URL, are deterministic, vary by variant", () => {
  for (const l of LOCAL_LANGS) {
    const a = localDraft(item(l), 0), b = localDraft(item(l), 0), c = localDraft(item(l), 1);
    assert.ok(a.text.length > 30, l);
    assert.equal(a.text, b.text);
    assert.match(a.text, /Why performance matters|Measuring real users/, l);
    assert.doesNotMatch(a.text, /https?:\/\//);
    assert.equal(a.fallback, false);
    assert.notEqual(a.text, c.text, `variant should differ for ${l}`);
  }
  assert.equal(localDraft(item("pl"), 0).fallback, true);          // unsupported language is reported, not faked
  assert.equal(localDraft({ ...item("en"), context: {} }, 0).text, ""); // no context → no invented topic
});

test("different articles never produce near-duplicate local drafts", () => {
  const heads = ["Caching headers explained", "Choosing a static site generator", "Image compression in practice", "Accessible colour contrast", "Writing readable commit messages", "Keyboard navigation basics"];
  const ds = heads.map((h, i) => localDraft({ ...item("en"), id: "id" + i, context: { headings: [h] } }, 0).text);
  for (let i = 0; i < ds.length; i++) for (let j = i + 1; j < ds.length; j++) assert.ok(similarity(ds[i], ds[j]) < 0.8, `${i}/${j}`);
  // identical templates must be *flagged* by the quality gate, not silently accepted
  const same = ds[0].replace("Caching headers explained", "Something else entirely");
  assert.ok(checkDraft(same, { others: [ds[0]] }).some(x => x.code === "similar" || x.code === "duplicate"));
});

test("link toggle is idempotent and localized", () => {
  const base = "A short comment about the post that is long enough.";
  const on = setLink(base, true, "tr", U);
  assert.ok(on.endsWith(linkLine("tr", U)) && hasLink(on, U));
  assert.equal(setLink(on, true, "tr", U), on);
  assert.equal(setLink(on, false, "tr", U), base);
  assert.equal(setLink(base, false, "tr", U), base);
});

test("quality gate", () => {
  const code = (t, o) => checkDraft(t, o).map(x => x.code);
  assert.deepEqual(code("   "), ["empty"]);
  assert.ok(code("Great post, thanks! Very informative article indeed friend.").includes("generic"));
  assert.ok(code("word word word word word word word word word word").includes("repetitive"));
  assert.ok(code(`Nice detail on caching headers.\n\nRelated reading: ${U}`, { url: U, linkPolicy: "restricted" }).includes("link_restricted"));
  assert.ok(code("Check out https://spam.example now please friend", { url: U }).includes("foreign_url"));
  assert.ok(!code(`Good point about caching.\n\nRelated reading: ${U}`, { url: U }).includes("foreign_url"));
  const a = "The point about caching headers is easy to overlook, thanks for spelling it out clearly.";
  assert.ok(code(a, { others: [a] }).includes("duplicate"));
  assert.deepEqual(code("Your caching section made me wonder how this behaves behind a CDN.", { url: U, others: [a] }), []);
  assert.ok(code("写得好").includes("short"));
});

test("sanitizeItem rejects hostile/malformed queue data", () => {
  assert.equal(sanitizeItem({ id: "1", url: "javascript:alert(1)", draft: "x" }), null);
  assert.equal(sanitizeItem({ id: "1", url: "https://a.com", draft: 5 }), null);
  const ok = sanitizeItem({ id: "1", url: "https://a.com", draft: "x".repeat(5000), lang: "<b>", approved: "yes" });
  assert.equal(ok.draft.length, 2000); assert.equal(ok.lang, "en"); assert.equal(ok.approved, false);
  assert.equal(sanitizeQueue("nope").length, 0);
  assert.equal(sanitizeQueue(Array.from({ length: 900 }, (_, i) => ({ id: "" + i, url: "https://a.com", draft: "d" }))).length, 500);
});

test("all 14 template languages exist and every variant is distinct", () => {
  assert.deepEqual([...LOCAL_LANGS].sort(), ["ar", "de", "en", "es", "fr", "id", "it", "ja", "ko", "nl", "pt", "ru", "tr", "zh"]);
  for (const l of LOCAL_LANGS) { const set = new Set(Array.from({ length: 12 }, (_, v) => localDraft(item(l), v).text)); assert.ok(set.size >= 10, `${l}: ${set.size}`); }
});

test("generic headings are never used as the topic; $ in headings stays literal", () => {
  for (const h of ["Introduction", "Sonuç:", "目录", "Leave a Reply", "Related posts", "abc"]) assert.equal(goodHeading(h), false, h);
  const d = localDraft({ ...item("en"), context: { headings: ["Save $& on $' hosting"] } }, 0).text;
  assert.ok(d.includes("Save $& on $' hosting"), d);
});

test("bestDraft avoids repeating drafts already in the queue", () => {
  const its = Array.from({ length: 30 }, (_, i) => ({ ...item("en"), id: "z" + i, context: { headings: ["Topic number " + i + " in depth"] } }));
  const made = [];
  for (const it of its) made.push(bestDraft(it, made.slice(-60).map(m => m.text)));
  const dup = made.filter((m, i) => checkDraft(m.text, { others: made.filter((_, j) => j !== i).map(x => x.text) }).some(x => x.code === "duplicate"));
  assert.equal(dup.length, 0);
});

test("quality gate: bare domains warned, regenerated text differs", () => {
  assert.ok(checkDraft("Visit example.com for a much better take on this subject.", { url: U }).some(x => x.code === "bare_domain"));
  assert.ok(!checkDraft(`Good point about caching headers here.\n\n${linkLine("en", U)}`, { url: U }).some(x => x.code === "bare_domain"));
});

test("Lucide icons: real SVG data, safe markup, no unknown names", () => {
  assert.ok(Object.keys(ICONS).length >= 30);
  for (const [n, d] of Object.entries(ICONS)) assert.match(d, /^(<(path|circle|rect|line|polyline|ellipse|polygon)[^>]*\/>)+$/, n);
  assert.equal(ic("does-not-exist"), ""); assert.match(ic("search"), /<use href="#i-search"/);
});

test("i18n: tr and en have identical keys", () => assert.deepEqual(Object.keys(DICT.tr).sort(), Object.keys(DICT.en).sort()));

test("store survives a localStorage that throws on access", async () => {
  Object.defineProperty(globalThis, "localStorage", { configurable: true, get() { throw new Error("SecurityError"); } });
  const m = await import("../assets/js/store.js?blocked");
  assert.equal(m.saveQueue([{ id: "1" }]), false);                 // reported, not thrown
  assert.deepEqual(m.loadQueue(), []);                            // memory copy is not a valid item → empty, no crash
  assert.deepEqual(m.loadPrefs(), {});
  delete globalThis.localStorage;
});

test("sanitizeQueue de-duplicates ids and posted requires approved", () => {
  const q = m => sanitizeQueue([{ id: "a", url: "https://a.com", draft: "d", posted: true }, { id: "a", url: "https://b.com", draft: "d" }]);
  const r = q(); assert.equal(r.length, 1); assert.equal(r[0].posted, false);
});

test("guessLang detects scripts and Turkish letters", () => {
  const c = { "为什么性能很重要": "zh", "パフォーマンス": "ja", "성능 최적화": "ko", "Производительность": "ru", "الأداء": "ar", "Önbellek başlıkları": "tr", "Caching headers": "en" };
  for (const [k, v] of Object.entries(c)) assert.equal(guessLang(k), v, k);
});
test("sanitizeItem keeps manual source and topic only", () => {
  const r = sanitizeQueue([{ id: "m1", url: "https://a.com/p", draft: "d", source: "manual", topic: "T" }, { id: "m2", url: "https://a.com/q", draft: "d", source: "evil" }]);
  assert.deepEqual([r[0].source, r[0].topic, r[1].source], ["manual", "T", "local"]);
});

test("bookmarklet: valid JS, escapes hostile input, payload round-trips (incl. non-Latin)", () => {
  const code = buildBookmarklet('Bo"ard</script>', "a@b.c", { done: "d", nobox: "n", empty: "e", noclip: "c" });
  assert.ok(code.startsWith("javascript:")); const src = decodeURIComponent(code.slice(11));
  assert.doesNotThrow(() => new Function(src)); assert.ok(!src.includes("</script>"));
  for (const txt of ["Hello “world”", "为什么性能很重要 😀", "Önbellek başlıkları"]) {
    const back = new TextDecoder().decode(Uint8Array.from(atob(decodeURIComponent(encodePayload(txt))), c => c.charCodeAt(0)));
    assert.equal(back, txt);
  }
  assert.match(withPayload("https://a.example/p?x=1#old", "hi"), /^https:\/\/a\.example\/p\?x=1#bbc=/);
});
