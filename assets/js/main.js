import { esc, safeUrl } from "./util.js";
import { DICT, makeT } from "./i18n.js";
import { loadQueue, saveQueue, loadPrefs, savePrefs, sanitizeQueue } from "./store.js";
import { localDraft, hasTemplates, setLink, hasLink, checkDraft } from "./draft.js";

const $ = id => document.getElementById(id);
const PAGE = 30, BATCH_MAX = 200;
const prefs = { ui: /^tr/i.test(navigator.language) ? "tr" : "en", ...loadPrefs() };
const S = { rows: [], meta: null, queue: loadQueue(), target: "https://boardblog.net", shown: PAGE, sel: new Set(), qsel: new Set() };
if (!DICT[prefs.ui]) prefs.ui = "en";
const t = makeT(() => prefs.ui);
const byId = id => S.rows.find(r => r.id === id);
const inQueue = id => S.queue.some(q => q.id === id);
let toastTimer;
const toast = m => { const el = $("toast"); el.textContent = m; clearTimeout(toastTimer); toastTimer = setTimeout(() => (el.textContent = ""), 7000); };
const persist = () => { if (!saveQueue(S.queue)) toast(t("t_store")); };
const langName = c => { try { return new Intl.DisplayNames([prefs.ui], { type: "language" }).of(c) || c; } catch { return c; } };
const fmtDate = iso => { try { return new Intl.DateTimeFormat(prefs.ui, { dateStyle: "medium", timeStyle: "short" }).format(new Date(iso)); } catch { return iso; } };

function ask(msg, ok) {
  const d = $("confirm");
  if (typeof d.showModal !== "function") return Promise.resolve(window.confirm(msg));
  $("confirmMsg").textContent = msg; $("confirmOk").textContent = ok || t("ok");
  return new Promise(res => {
    d.onclose = () => res(false);
    $("confirmOk").onclick = () => { res(true); d.close(); };
    $("confirmCancel").onclick = () => d.close();
    d.showModal();
  });
}

/* ───────── static i18n ───────── */
function applyI18n() {
  document.documentElement.lang = prefs.ui;
  document.querySelectorAll("[data-i18n]").forEach(e => (e.textContent = t(e.dataset.i18n)));
  document.querySelectorAll("[data-i18n-ph]").forEach(e => (e.placeholder = t(e.dataset.i18nPh)));
  document.querySelectorAll("[data-i18n-aria]").forEach(e => e.setAttribute("aria-label", t(e.dataset.i18nAria)));
}

/* ───────── candidates ───────── */
function filtered() {
  const q = $("search").value.trim().toLowerCase(), lang = $("lang").value, nc = $("nocaptcha").checked, sort = $("sort").value;
  const l = S.rows.filter(x => (!q || `${x.title} ${x.domain} ${x.snippet}`.toLowerCase().includes(q)) && (!lang || x.lang === lang) && (!nc || !x.inspection.captcha));
  const cmp = { score: (a, b) => b.score - a.score, newest: (a, b) => b.inspection.checked_at.localeCompare(a.inspection.checked_at), az: (a, b) => a.title.localeCompare(b.title, prefs.ui) }[sort];
  return l.sort(cmp);
}
function card(x) {
  const i = x.inspection, q = inQueue(x.id), pill = (c, s) => `<li class="pill ${c}">${esc(s)}</li>`;
  return `<article class="card"><div class="ctop"><input type="checkbox" data-sel="${esc(x.id)}" ${S.sel.has(x.id) ? "checked" : ""} aria-label="${esc(t("select"))}: ${esc(x.title)}"><h3>${esc(x.title)}</h3><span class="score" title="${esc(t("score_tip"))}">${x.score}/10</span></div>
<a class="url" href="${esc(x.url)}" target="_blank" rel="noopener noreferrer">${esc(x.domain)}</a><p>${esc(x.snippet)}</p>
<ul class="pills">${pill("", langName(x.lang))}${pill("", x.platform)}${i.captcha ? pill("warn", t("p_captcha")) : ""}${i.link_policy === "restricted" ? pill("warn", t("p_nolinks")) : ""}</ul>
<div class="actions"><button type="button" data-act="draft" data-id="${esc(x.id)}" ${q ? "disabled" : ""}>${esc(t(q ? "in_queue" : "draft_btn"))}</button><a class="btn" href="${esc(x.url)}" target="_blank" rel="noopener noreferrer">${esc(t("open_src"))}</a>${safeUrl(i.policy_url) ? `<a class="btn" href="${esc(safeUrl(i.policy_url))}" target="_blank" rel="noopener noreferrer">${esc(t("policy"))}</a>` : ""}</div></article>`;
}
function renderResults() {
  const l = filtered(), box = $("results");
  box.innerHTML = l.length ? l.slice(0, S.shown).map(card).join("") : `<div class="empty">${esc(t(S.rows.length ? "empty_filter" : "empty_nodata"))}</div>`;
  $("more").hidden = l.length <= S.shown;
}
function renderLangOptions() {
  const cur = $("lang").value, langs = [...new Set(S.rows.map(r => r.lang))].sort();
  $("lang").innerHTML = `<option value="">${esc(t("all_langs"))}</option>` + langs.map(c => `<option value="${esc(c)}">${esc(langName(c))}</option>`).join("");
  $("lang").value = langs.includes(cur) ? cur : "";
}
function renderStats() {
  $("stFound").textContent = S.rows.length; $("stQueue").textContent = S.queue.length; $("stAppr").textContent = S.queue.filter(q => q.approved).length;
  $("stLast").textContent = S.meta?.generated_at ? fmtDate(S.meta.generated_at) : t("none_yet");
}

/* ───────── drafting (local templates only) ───────── */
function makeDraft(row, variant) {
  const d = localDraft(row, variant);
  if (!d.text) throw Object.assign(new Error("no_topic"), { code: "no_topic" });
  return { text: d.text, source: "local" };
}
function reportError(e) { toast(e.code === "no_topic" ? t("t_notopic") : t("t_err", { m: e.message })); }
function newItem(row, d) {
  return { id: row.id, url: row.url, title: row.title, lang: row.lang, draft: d.text, approved: false, posted: false, linkPolicy: row.inspection.link_policy, source: d.source, variant: 0, created: new Date().toISOString() };
}
async function draftFor(ids, { confirm }) {
  const rows = ids.map(byId).filter(r => r && !inQueue(r.id)).slice(0, BATCH_MAX);
  if (!rows.length) return toast(t("t_none"));
  if (confirm && !(await ask(t("c_local", { n: rows.length }), t("start")))) return;
  let n = 0, fallback = false;
  for (const row of rows) {
    try { S.queue.unshift(newItem(row, makeDraft(row, 0))); n++; if (!hasTemplates(row.lang)) fallback = true; }
    catch (e) { if (rows.length === 1) reportError(e); }
  }
  if (n) { persist(); renderQueue(); renderResults(); toast(t("t_added", { n }) + (fallback ? " " + t("t_fallback") : "")); }
  else if (rows.length > 1) toast(t("t_notopic"));
}

/* ───────── queue ───────── */
const others = id => S.queue.filter(q => q.id !== id).slice(0, 60).map(q => q.draft);
const warnings = q => {
  const w = checkDraft(q.draft, { url: S.target, linkPolicy: q.linkPolicy, others: others(q.id) });
  if (q.source === "local" && !hasTemplates(q.lang)) w.push({ code: "fallback_lang", level: "warn" });
  return w;
};
function meta(q) {
  const w = warnings(q), st = q.posted ? "st_posted" : q.approved ? "st_appr" : "st_pending";
  return `<span class="pill ${q.approved || q.posted ? "good" : "warn"}">${esc(t(st))}</span>` + (w.length ? `<ul class="warns">${w.map(x => `<li class="${x.level}">${esc(t("w." + x.code))}</li>`).join("")}</ul>` : "");
}
function qcard(q) {
  const id = esc(q.id), blocked = q.linkPolicy === "restricted";
  return `<article class="card qcard" data-qid="${id}"><div class="ctop"><input type="checkbox" data-qsel="${id}" ${S.qsel.has(q.id) ? "checked" : ""} aria-label="${esc(t("select"))}: ${esc(q.title)}"><h3>${esc(q.title)}</h3><span class="qmeta">${meta(q)}</span></div>
<a class="url" href="${esc(q.url)}" target="_blank" rel="noopener noreferrer">${esc(q.url)}</a>
<textarea data-edit="${id}" rows="4" maxlength="2000" lang="${esc(q.lang)}" aria-label="${esc(q.title)}">${esc(q.draft)}</textarea>
<label class="chk"><input type="checkbox" data-link="${id}" ${hasLink(q.draft, S.target) ? "checked" : ""} ${blocked ? "disabled" : ""}> ${esc(t(blocked ? "link_blocked" : "add_link"))}</label>
<div class="actions"><button type="button" data-act="${q.approved ? "unapprove" : "approve"}" data-id="${id}">${esc(t(q.approved ? "unapprove" : "approve"))}</button><button type="button" data-act="posted" data-id="${id}" ${q.approved ? "" : "disabled"}>${esc(t("posted"))}</button><button type="button" data-act="copy" data-id="${id}">${esc(t("copy"))}</button><button type="button" data-act="regen" data-id="${id}">${esc(t("regen"))}</button><a class="btn" href="${esc(q.url)}" target="_blank" rel="noopener noreferrer">${esc(t("open_src"))}</a><button type="button" class="danger" data-act="del" data-id="${id}">${esc(t("del"))}</button></div></article>`;
}
function renderQueue() {
  $("queueList").innerHTML = S.queue.length ? S.queue.map(qcard).join("") : `<div class="empty">${esc(t("q_empty"))}</div>`;
  renderStats();
}
const patchMeta = id => { const q = S.queue.find(x => x.id === id), el = document.querySelector(`[data-qid="${CSS.escape(id)}"] .qmeta`); if (q && el) el.innerHTML = meta(q); renderStats(); };
const hasError = q => warnings(q).some(w => w.level === "error");

async function copyText(text) {
  try { await navigator.clipboard.writeText(text); toast(t("t_copied")); } catch { toast(t("t_copy_fail")); }
}
async function approveMany(ids) {
  const qs = S.queue.filter(q => ids.includes(q.id) && !q.approved), ok = qs.filter(q => !hasError(q)), bad = qs.length - ok.length;
  if (ok.length && !(await ask(t("c_approve", { n: ok.length }), t("approve")))) return;
  ok.forEach(q => (q.approved = true)); persist(); renderQueue();
  toast(ok.length ? t("t_approved", { n: ok.length }) + (bad ? " " + t("t_blocked", { n: bad }) : "") : bad ? t("t_blocked", { n: bad }) : t("t_none"));
}
async function queueAction(act, id) {
  const q = S.queue.find(x => x.id === id); if (!q) return;
  if (act === "approve") { if (hasError(q)) return toast(t("t_blocked", { n: 1 })); q.approved = true; }
  else if (act === "unapprove") { q.approved = false; q.posted = false; }
  else if (act === "posted") q.posted = !q.posted;
  else if (act === "copy") return copyText(q.draft);
  else if (act === "del") { if (!(await ask(t("c_del"), t("del")))) return; S.queue = S.queue.filter(x => x.id !== id); S.qsel.delete(id); }
  else if (act === "regen") {
    const row = byId(id); if (!row) return toast(t("t_noctx"));
    const wantLink = hasLink(q.draft, S.target); q.variant++;
    try { const d = makeDraft(row, q.variant); q.draft = wantLink && q.linkPolicy !== "restricted" ? setLink(d.text, true, q.lang, S.target) : d.text; q.source = d.source; q.approved = q.posted = false; }
    catch (e) { reportError(e); return; }
  }
  persist(); renderQueue(); renderResults();
}

/* ───────── events ───────── */
let saveTimer;
$("queueList").addEventListener("input", e => {
  const id = e.target.dataset.edit, q = id && S.queue.find(x => x.id === id); if (!q) return;
  q.draft = e.target.value; q.approved = q.posted = false;          // editing invalidates a previous approval
  const card = e.target.closest(".qcard");
  card.querySelector("[data-link]").checked = hasLink(q.draft, S.target);
  card.querySelector("[data-act=unapprove]")?.setAttribute("data-act", "approve");
  const b = card.querySelector("[data-act=approve]"); if (b) b.textContent = t("approve");
  card.querySelector("[data-act=posted]").disabled = true;
  patchMeta(id); clearTimeout(saveTimer); saveTimer = setTimeout(persist, 400);
});
$("queueList").addEventListener("change", e => {
  const d = e.target.dataset;
  if (d.qsel) e.target.checked ? S.qsel.add(d.qsel) : S.qsel.delete(d.qsel);
  if (d.link) {
    const q = S.queue.find(x => x.id === d.link); if (!q) return;
    q.draft = setLink(q.draft, e.target.checked, q.lang, S.target); q.approved = q.posted = false; persist(); renderQueue();
  }
});
document.addEventListener("click", e => {
  const b = e.target.closest("button[data-act]"); if (!b) return;
  const { act, id } = b.dataset;
  if (act === "draft") draftFor([id], { confirm: false }); else queueAction(act, id);
});
$("results").addEventListener("change", e => { const id = e.target.dataset.sel; if (id) e.target.checked ? S.sel.add(id) : S.sel.delete(id); });
["search", "lang", "sort", "nocaptcha"].forEach(id => $(id).addEventListener("input", () => { S.shown = PAGE; renderResults(); }));
$("more").onclick = () => { S.shown += PAGE; renderResults(); };
$("selAll").onchange = e => { filtered().slice(0, S.shown).forEach(x => (e.target.checked ? S.sel.add(x.id) : S.sel.delete(x.id))); renderResults(); };
$("genSel").onclick = () => draftFor([...S.sel], { confirm: true });
$("genAll").onclick = () => draftFor(filtered().map(x => x.id), { confirm: true });
$("openNext").onclick = async () => {
  const todo = S.queue.filter(q => q.approved && !q.posted), q = todo[0];
  if (!q) return toast(t("t_next_none"));
  window.open(q.url, "_blank", "noopener,noreferrer");          // one site per click, opened by you
  try { await navigator.clipboard.writeText(q.draft); toast(t("t_next", { n: todo.length - 1 })); } catch { toast(t("t_copy_fail")); }
};
$("refresh").onclick = load;
$("qSelAll").onchange = e => { S.queue.forEach(q => (e.target.checked ? S.qsel.add(q.id) : S.qsel.delete(q.id))); renderQueue(); };
$("approveSel").onclick = () => approveMany([...S.qsel]);
$("copyApproved").onclick = () => { const a = S.queue.filter(q => q.approved && !q.posted); a.length ? copyText(a.map(q => `${q.url}\n${q.draft}`).join("\n\n---\n\n")) : toast(t("t_nothing")); };
$("exportQueue").onclick = () => {
  const a = document.createElement("a"), u = URL.createObjectURL(new Blob([JSON.stringify(S.queue, null, 2)], { type: "application/json" }));
  a.href = u; a.download = "boardblog-comment-queue.json"; a.click(); setTimeout(() => URL.revokeObjectURL(u), 1000);
};
$("importQueue").onchange = async e => {
  const f = e.target.files[0]; e.target.value = ""; if (!f) return;
  try {
    if (f.size > 2e6) throw 0;
    const items = sanitizeQueue(JSON.parse(await f.text())).filter(i => !inQueue(i.id));
    S.queue = [...items, ...S.queue].slice(0, 500); persist(); renderQueue(); renderResults(); toast(t("t_import", { n: items.length }));
  } catch { toast(t("t_import_bad")); }
};

/* interface language */
$("uiLang").innerHTML = Object.keys(DICT).map(k => `<option value="${k}">${esc(langName(k))}</option>`).join("");
$("uiLang").onchange = e => { prefs.ui = e.target.value; savePrefs(prefs); applyI18n(); renderLangOptions(); renderResults(); renderQueue(); };

/* ───────── data ───────── */
const validRow = x => x && typeof x.id === "string" && safeUrl(x.url) && typeof x.title === "string" && x.inspection && typeof x.score === "number" && typeof x.lang === "string";
async function load() {
  try {
    const r = await fetch("data/opportunities.json", { cache: "no-cache" });
    if (!r.ok) throw new Error("HTTP " + r.status);
    const d = await r.json();
    if (d.version !== 6 || !Array.isArray(d.opportunities)) throw new Error("schema");
    S.meta = d; S.rows = d.opportunities.filter(validRow).map(x => ({ ...x, url: safeUrl(x.url), domain: String(x.domain || ""), snippet: String(x.snippet || ""), context: x.context || {} }));
    renderLangOptions(); renderResults(); renderStats();
  } catch { $("results").innerHTML = `<div class="empty">${esc(t("load_err"))}</div>`; }
}
async function loadConfig() {
  try { const c = await (await fetch("config.json", { cache: "no-cache" })).json(), u = safeUrl(c.target_url); if (u && u.startsWith("https://")) S.target = u.replace(/\/$/, ""); } catch { /* keep default */ }
}
(async () => {
  $("uiLang").value = prefs.ui; applyI18n(); renderQueue();
  await loadConfig(); renderQueue(); await load();
})();
