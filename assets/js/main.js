import { esc, safeUrl, debounce, hash32 } from "./util.js";
import { DICT, makeT } from "./i18n.js";
import { loadQueue, saveQueue, loadPrefs, savePrefs, sanitizeQueue, MAX_ITEMS } from "./store.js";
import { bestDraft, hasTemplates, setLink, hasLink, checkDraft, guessLang, goodHeading, LOCAL_LANGS } from "./draft.js";
import { ic, mountIcons } from "./icons.js";
import { buildBookmarklet, withPayload } from "./bookmarklet.js";

const $ = id => document.getElementById(id);
const PAGE = 30, QPAGE = 20, BATCH_MAX = 200;
const prefs = { ui: /^tr/i.test(navigator.language || "") ? "tr" : "en", ...loadPrefs() };
if (!Object.hasOwn(DICT, prefs.ui)) prefs.ui = "en";
const S = { flow: null, rows: [], meta: null, queue: loadQueue(), target: "https://boardblog.net", shown: PAGE, qshown: QPAGE, sel: new Set(), qsel: new Set(), opened: new Set() };
const t = makeT(() => prefs.ui);
const byId = id => S.rows.find(r => r.id === id);
const inQueue = id => S.queue.some(q => q.id === id);
const slug = id => String(id).replace(/[^\w-]/g, "_");
const hostOf = u => { try { return new URL(u).hostname; } catch { return ""; } };

let toastTimer;
const toast = m => { const el = $("toast"); el.textContent = m; clearTimeout(toastTimer); toastTimer = setTimeout(() => (el.textContent = ""), 8000); };
let saveTimer, dirty = false;
const persist = () => { clearTimeout(saveTimer); dirty = false; if (!saveQueue(S.queue)) toast(t("t_store")); };
const persistSoon = () => { dirty = true; clearTimeout(saveTimer); saveTimer = setTimeout(persist, 400); };
document.addEventListener("visibilitychange", () => { if (document.visibilityState === "hidden" && dirty) persist(); });
addEventListener("pagehide", () => { if (dirty) persist(); });

const langName = c => { try { return new Intl.DisplayNames([prefs.ui], { type: "language" }).of(c) || c; } catch { return c; } };
const fmtDate = iso => { try { return new Intl.DateTimeFormat(prefs.ui, { dateStyle: "medium", timeStyle: "short" }).format(new Date(iso)); } catch { return iso; } };

function ask(msg, ok) {
  const d = $("confirm");
  if (typeof d.showModal !== "function") return Promise.resolve(window.confirm(msg));
  if (d.open) d.close();
  $("confirmMsg").textContent = msg; $("confirmOk").textContent = ok || t("ok");
  return new Promise(res => {
    let answer = false;
    d.onclose = () => res(answer);
    $("confirmOk").onclick = () => { answer = true; d.close(); };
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
  const l = S.rows.filter(x => (!q || x._h.includes(q)) && (!lang || x.lang === lang) && (!nc || !x.inspection.captcha));
  const cmp = { score: (a, b) => b.score - a.score, newest: (a, b) => b.inspection.checked_at.localeCompare(a.inspection.checked_at), az: (a, b) => a.title.localeCompare(b.title, prefs.ui) }[sort] || (() => 0);
  return l.sort(cmp);
}
const pill = (c, s, icon, tag = "li") => `<${tag} class="pill ${c}">${icon ? ic(icon) : ""}<span>${esc(s)}</span></${tag}>`;
function card(x) {
  const i = x.inspection, q = inQueue(x.id), sid = slug(x.id), host = x.domain || hostOf(x.url), pol = safeUrl(i.policy_url);
  return `<article class="card" data-cid="${esc(x.id)}"><div class="ctop"><input type="checkbox" data-sel="${esc(x.id)}" ${S.sel.has(x.id) ? "checked" : ""} aria-label="${esc(t("select"))}: ${esc(x.title)}"><h3 id="c-${sid}">${esc(x.title)}</h3><span class="score" title="${esc(t("score_tip"))}">${x.score}/10</span></div>
<a class="url" href="${esc(x.url)}" target="_blank" rel="noopener noreferrer">${esc(host)}${ic("external-link")}</a><p>${esc(x.snippet)}</p>
<ul class="pills">${pill("", langName(x.lang), "globe")}${pill("", x.platform)}${i.captcha ? pill("warn", t("p_captcha"), "triangle-alert") : ""}${i.link_policy === "restricted" ? pill("warn", t("p_nolinks"), "link-2-off") : ""}${x.platform === "blogger" ? pill("warn", t("p_blogger"), "lock") : ""}</ul>
<div class="actions"><button type="button" data-act="draft" data-id="${esc(x.id)}" aria-describedby="c-${sid}" ${q ? "disabled" : ""}>${ic(q ? "circle-check" : "sparkles")}<span>${esc(t(q ? "in_queue" : "draft_btn"))}</span></button><a class="btn" href="${esc(x.url)}" target="_blank" rel="noopener noreferrer" aria-describedby="c-${sid}">${ic("external-link")}<span>${esc(t("open_src"))}</span></a>${pol ? `<a class="btn" href="${esc(pol)}" target="_blank" rel="noopener noreferrer" aria-describedby="c-${sid}">${ic("file-text")}<span>${esc(t("policy"))}</span></a>` : ""}</div></article>`;
}
function renderResults() {
  const l = filtered(), box = $("results"), shown = Math.min(S.shown, l.length);
  box.innerHTML = l.length ? l.slice(0, S.shown).map(card).join("") : `<div class="empty">${ic("inbox")}<p>${esc(t(S.rows.length ? "empty_filter" : "empty_nodata"))}</p></div>`;
  $("resCount").textContent = l.length ? t("n_shown", { shown, total: l.length }) : "";
  $("more").hidden = l.length <= S.shown;
}
function renderLangOptions() {
  const cur = $("lang").value, langs = [...new Set(S.rows.map(r => r.lang))].sort();
  $("lang").innerHTML = `<option value="">${esc(t("all_langs"))}</option>` + langs.map(c => `<option value="${esc(c)}">${esc(langName(c))}</option>`).join("");
  $("lang").value = langs.includes(cur) ? cur : "";
}
function renderNext() {
  const pend = S.queue.filter(q => !q.approved).length, ready = S.queue.filter(q => q.approved && !q.posted).length;
  $("nextStep").textContent = !S.queue.length ? t("next_empty") : ready ? t("next_ready", { n: ready }) : pend ? t("next_pending", { n: pend }) : t("next_done");
}
function renderStats() {
  renderNext();
  $("stFound").textContent = S.rows.length; $("stQueue").textContent = S.queue.length; $("stAppr").textContent = S.queue.filter(q => q.approved).length;
  $("stLast").textContent = S.meta?.generated_at ? fmtDate(S.meta.generated_at) : t("none_yet");
}
function renderScan() {
  const m = S.meta, el = $("scanBody");
  if (!m?.generated_at || !m.stats) { el.innerHTML = `<p>${esc(t("scan_none"))}</p>`; return; }
  const st = m.stats, rej = Object.entries(st.rejected || {}).filter(([, n]) => Number.isFinite(n)).sort((a, b) => b[1] - a[1]);
  const errs = (Array.isArray(m.errors) ? m.errors : []).slice(0, 12);
  el.innerHTML = `<ul class="scanlist"><li>${esc(t("scan_cands"))}: <b>${+st.candidates || 0}</b></li><li>${esc(t("scan_insp"))}: <b>${+st.inspected || 0}</b></li><li>${esc(t("scan_elig"))}: <b>${+st.eligible || 0}</b></li></ul>`
    + (rej.length ? `<h3>${esc(t("scan_rej"))}</h3><ul class="scanlist">${rej.map(([k, n]) => `<li>${esc(t("rej." + k) === "rej." + k ? k : t("rej." + k))}: <b>${n}</b></li>`).join("")}</ul>` : "")
    + (errs.length ? `<h3>${esc(t("scan_err"))}</h3><ul class="scanerr">${errs.map(e => `<li><b>${esc(e?.source ?? "")}</b>${e?.target || e?.query ? " · " + esc(e.target || e.query) : ""} — ${esc(e?.error ?? "")}</li>`).join("")}</ul>` : "");
}

/* ───────── drafting (local templates only) ───────── */
const others = id => S.queue.filter(q => q.id !== id).slice(0, 60).map(q => q.draft);
function makeDraft(row, start = 0, skipId = row.id, avoid = []) {
  const d = bestDraft(row, [...others(skipId), ...avoid], start);
  if (!d.text) throw Object.assign(new Error("no_topic"), { code: "no_topic" });
  return d;
}
function reportError(e) { toast(e.code === "no_topic" ? t("t_notopic") : t("t_err", { m: e.message })); }
function newItem(row, d) {
  const lk = prefs.autoLink && row.inspection.link_policy !== "restricted";
  return { id: row.id, url: row.url, title: row.title, lang: row.lang, topic: d.topic, draft: lk ? setLink(d.text, true, row.lang, S.target) : d.text, approved: false, posted: false, linkPolicy: row.inspection.link_policy, source: row.manual ? "manual" : "local", variant: d.variant + 1, created: new Date().toISOString() };
}
async function draftFor(ids, { confirm }) {
  const rows = ids.map(byId).filter(r => r && !inQueue(r.id)).slice(0, BATCH_MAX);
  if (!rows.length) return toast(t("t_none"));
  if (confirm && !(await ask(t("c_local", { n: rows.length }), t("start")))) return;
  let n = 0, fallback = false;
  for (const row of rows) {
    if (S.queue.length >= MAX_ITEMS) break;
    try { S.queue.unshift(newItem(row, makeDraft(row))); n++; if (!hasTemplates(row.lang)) fallback = true; }
    catch (e) { if (rows.length === 1) reportError(e); }
  }
  if (n) { persist(); renderQueue(); renderResults(); toast(t("t_added", { n }) + (fallback ? " " + t("t_fallback") : "")); }
  else if (rows.length > 1) toast(t("t_notopic"));
}

/* ───────── queue ───────── */
const warnings = q => {
  const w = checkDraft(q.draft, { url: S.target, linkPolicy: q.linkPolicy, others: others(q.id) });
  if (q.source === "local" && !hasTemplates(q.lang)) w.push({ code: "fallback_lang", level: "warn" });
  if (q.source === "manual") w.push({ code: "unverified", level: "warn" });
  return w;
};
const hasError = q => warnings(q).some(w => w.level === "error");
function meta(q) {
  const w = warnings(q), st = q.posted ? "st_posted" : q.approved ? "st_appr" : "st_pending", icon = q.posted ? "check-check" : q.approved ? "circle-check" : "clock";
  return pill(q.approved || q.posted ? "good" : "warn", t(st), icon, "span")
    + (w.length ? `<ul class="warns">${w.map(x => `<li class="${x.level}">${ic(x.level === "error" ? "circle-alert" : "triangle-alert")}<span>${esc(t("w." + x.code))}</span></li>`).join("")}</ul>` : "");
}
const approveBtn = q => `${ic(q.approved ? "undo-2" : "check")}<span>${esc(t(q.approved ? "unapprove" : "approve"))}</span>`;
function qcard(q) {
  const id = esc(q.id), sid = slug(q.id), blocked = q.linkPolicy === "restricted", d = `aria-describedby="q-${sid}"`;
  return `<article class="card qcard" data-qid="${id}"><div class="ctop"><input type="checkbox" data-qsel="${id}" ${S.qsel.has(q.id) ? "checked" : ""} aria-label="${esc(t("select"))}: ${esc(q.title)}"><h3 id="q-${sid}">${esc(q.title)}</h3><span class="qmeta">${meta(q)}</span></div>
<a class="url" href="${esc(q.url)}" target="_blank" rel="noopener noreferrer">${esc(q.url)}${ic("external-link")}</a>
<textarea data-edit="${id}" rows="4" maxlength="2000" lang="${esc(q.lang)}" dir="auto" aria-label="${esc(q.title)}">${esc(q.draft)}</textarea>
<label class="chk"><input type="checkbox" data-link="${id}" ${hasLink(q.draft, S.target) ? "checked" : ""} ${blocked ? "disabled" : ""}> ${ic(blocked ? "link-2-off" : "link")}<span>${esc(t(blocked ? "link_blocked" : "add_link"))}</span></label>
<div class="actions"><button type="button" data-role="approve" data-act="${q.approved ? "unapprove" : "approve"}" data-id="${id}" ${d}>${approveBtn(q)}</button><button type="button" data-act="posted" data-id="${id}" ${d} aria-pressed="${q.posted}" ${q.approved ? "" : "disabled"}>${ic("check-check")}<span>${esc(t("posted"))}</span></button><button type="button" data-act="copy" data-id="${id}" ${d}>${ic("copy")}<span>${esc(t("copy"))}</span></button><button type="button" data-act="regen" data-id="${id}" ${d}>${ic("rotate-ccw")}<span>${esc(t("regen"))}</span></button><a class="btn" href="${esc(q.url)}" target="_blank" rel="noopener noreferrer" ${d}>${ic("external-link")}<span>${esc(t("open_src"))}</span></a><button type="button" class="danger" data-act="del" data-id="${id}" ${d}>${ic("trash-2")}<span>${esc(t("del"))}</span></button></div></article>`;
}
function renderQueue() {
  $("queueList").innerHTML = S.queue.length ? S.queue.slice(0, S.qshown).map(qcard).join("") : `<div class="empty">${ic("inbox")}<p>${esc(t("q_empty"))}</p></div>`;
  $("qMore").hidden = S.queue.length <= S.qshown;
  renderStats();
}
const cardOf = id => document.querySelector(`[data-qid="${CSS.escape(id)}"]`);
/** Updates one card in place (no re-render, so focus and caret are never lost). */
function syncCard(q) {
  const c = cardOf(q.id); if (!c) return renderStats();
  const b = c.querySelector("[data-role=approve]");
  b.dataset.act = q.approved ? "unapprove" : "approve"; b.innerHTML = approveBtn(q);
  const p = c.querySelector("[data-act=posted]"); p.disabled = !q.approved; p.setAttribute("aria-pressed", String(q.posted));
  c.querySelector(".qmeta").innerHTML = meta(q);
  c.querySelector("[data-link]").checked = hasLink(q.draft, S.target);
  renderStats();
}

async function copyText(text) {
  try { await navigator.clipboard.writeText(text); toast(t("t_copied")); } catch { toast(t("t_copy_fail")); }
}
async function approveMany(ids) {
  const qs = S.queue.filter(q => ids.includes(q.id) && !q.approved);
  let ok = qs.filter(q => !hasError(q)); const bad = qs.length - ok.length;
  if (!ok.length) return toast(bad ? t("t_blocked", { n: bad }) : t("t_none"));
  if (!(await ask(t("c_approve", { n: ok.length }), t("approve")))) return;
  const manual = ok.filter(q => q.source === "manual");
  if (manual.length && !(await ask(t("c_manual", { n: manual.length }), t("ok")))) ok = ok.filter(q => !manual.includes(q));
  const linked = ok.filter(q => hasLink(q.draft, S.target));
  if (linked.length && !(await ask(t("c_link", { n: linked.length }), t("ok")))) ok = ok.filter(q => !linked.includes(q));
  ok.forEach(q => (q.approved = true)); persist(); ok.forEach(syncCard);
  toast(ok.length ? t("t_approved", { n: ok.length }) + (bad ? " " + t("t_blocked", { n: bad }) : "") : t("t_none"));
}
async function queueAction(act, id) {
  const q = S.queue.find(x => x.id === id); if (!q) return;
  if (act === "approve") {
    if (hasError(q)) return toast(t("t_blocked", { n: 1 }));
    if (q.source === "manual" && !(await ask(t("c_manual", { n: 1 }), t("ok")))) return;
    if (hasLink(q.draft, S.target) && !(await ask(t("c_link", { n: 1 }), t("ok")))) return;
    q.approved = true;
  } else if (act === "unapprove") { q.approved = false; q.posted = false; }
  else if (act === "posted") q.posted = !q.posted;
  else if (act === "copy") return copyText(q.draft);
  else if (act === "del") {
    if (!(await ask(t("c_del"), t("del")))) return;
    S.queue = S.queue.filter(x => x.id !== id); S.qsel.delete(id); S.opened.delete(id); persist(); renderQueue(); renderResults(); return;
  } else if (act === "regen") {
    const row = byId(id) || (q.topic ? { id, lang: q.lang, context: { headings: [q.topic] }, inspection: { link_policy: q.linkPolicy }, manual: q.source === "manual" } : null);
    if (!row) return toast(t("t_noctx"));
    const wantLink = hasLink(q.draft, S.target);
    try {
      const d = makeDraft(row, q.variant, id, [q.draft]);   // never regenerate the text that is already there
      q.draft = wantLink && q.linkPolicy !== "restricted" ? setLink(d.text, true, q.lang, S.target) : d.text;
      q.variant = d.variant + 1; q.source = "local"; q.approved = q.posted = false;
      const ta = cardOf(id)?.querySelector("textarea"); if (ta) ta.value = q.draft;
    } catch (e) { return reportError(e); }
  }
  persist(); syncCard(q);
}

/* ───────── events ───────── */
$("queueList").addEventListener("input", e => {
  const id = e.target.dataset.edit, q = id && S.queue.find(x => x.id === id); if (!q) return;
  q.draft = e.target.value; q.approved = q.posted = false;          // editing invalidates a previous approval
  syncCard(q); persistSoon();
});
/* one switch for every draft; sites that forbid links are skipped. Changing a draft resets its approval, so you re-check it. */
function setLinkAll(on) {
  let n = 0, skipped = 0;
  for (const q of S.queue) {
    if (q.linkPolicy === "restricted") { if (on) skipped++; continue; }
    if (hasLink(q.draft, S.target) === on) continue;
    q.draft = setLink(q.draft, on, q.lang, S.target); q.approved = q.posted = false; n++;
  }
  persist(); renderQueue();
  toast(t(on ? "t_linked" : "t_unlinked", { n }) + (skipped ? " " + t("t_link_skip", { n: skipped }) : ""));
}
$("linkAll").onchange = e => { prefs.autoLink = e.target.checked; savePrefs(prefs); setLinkAll(e.target.checked); };
$("linkAll").checked = !!prefs.autoLink;
$("queueList").addEventListener("change", e => {
  const d = e.target.dataset;
  if (d.qsel) e.target.checked ? S.qsel.add(d.qsel) : S.qsel.delete(d.qsel);
  if (d.link) {
    const q = S.queue.find(x => x.id === d.link); if (!q) return;
    q.draft = setLink(q.draft, e.target.checked, q.lang, S.target); q.approved = q.posted = false;
    const ta = cardOf(q.id)?.querySelector("textarea"); if (ta) ta.value = q.draft;
    persist(); syncCard(q);
  }
});
document.addEventListener("click", e => {
  const b = e.target.closest("button[data-act]"); if (!b || b.disabled) return;
  const { act, id } = b.dataset;
  if (act === "draft") draftFor([id], { confirm: false }); else queueAction(act, id);
});
$("results").addEventListener("change", e => { const id = e.target.dataset.sel; if (id) e.target.checked ? S.sel.add(id) : S.sel.delete(id); });
const rerender = () => { S.shown = PAGE; renderResults(); };
$("search").addEventListener("input", debounce(rerender, 150));
["lang", "sort", "nocaptcha"].forEach(id => $(id).addEventListener("input", rerender));
$("more").onclick = () => { S.shown += PAGE; renderResults(); };
$("qMore").onclick = () => { S.qshown += QPAGE; renderQueue(); };
$("selAll").onchange = e => { filtered().slice(0, S.shown).forEach(x => (e.target.checked ? S.sel.add(x.id) : S.sel.delete(x.id))); renderResults(); };
$("genSel").onclick = () => draftFor([...S.sel], { confirm: true });
$("genAll").onclick = () => draftFor(filtered().map(x => x.id), { confirm: true });
const todoList = () => S.queue.filter(q => q.approved && !q.posted);
function renderFlow() {
  const q = S.flow && S.queue.find(x => x.id === S.flow);
  $("flowBar").hidden = !q; document.body.classList.toggle("flow", !!q);
  if (q) $("flowText").textContent = t("flow_now", { host: hostOf(q.url), n: todoList().filter(x => !S.opened.has(x.id)).length });
}
function openItem(q) {
  const todo = todoList();
  S.opened.add(q.id); S.flow = q.id;
  // Start the clipboard write inside the click (before the new tab can steal focus), then open exactly one site.
  const copied = navigator.clipboard?.writeText ? navigator.clipboard.writeText(q.draft).then(() => true, () => false) : Promise.resolve(false);
  window.open(withPayload(q.url, q.draft), "_blank", "noopener,noreferrer");   // comment travels in the #fragment: never sent to the server
  const left = todo.filter(x => !S.opened.has(x.id)).length;
  copied.then(ok => toast(ok ? t("t_next", { n: left }) : t("t_copy_fail")));
  renderFlow();
}
$("openNext").onclick = () => {
  const todo = todoList();
  let q = todo.find(x => !S.opened.has(x.id));
  if (!q) { S.opened.clear(); q = todo[0]; }          // everything was opened once already: start over
  if (!q) return toast(t("t_next_none"));
  openItem(q);
};
/* guided queue: after YOU submitted on the site, one click marks it posted and opens the next approved page */
function flowNext(markPosted) {
  const cur = S.flow && S.queue.find(x => x.id === S.flow);
  if (cur && markPosted) { cur.posted = true; persist(); syncCard(cur); }
  const q = todoList().find(x => !S.opened.has(x.id));
  if (!q) { S.flow = null; renderFlow(); return toast(t("t_flow_finished")); }
  openItem(q);
}
$("flowDone").onclick = () => flowNext(true);
$("flowSkip").onclick = () => flowNext(false);
$("flowEnd").onclick = () => { S.flow = null; renderFlow(); };
$("approveAll").onclick = () => approveMany(S.queue.filter(q => !q.approved).map(q => q.id));
$("refresh").onclick = () => load(true);
$("qSelAll").onchange = e => { S.queue.forEach(q => (e.target.checked ? S.qsel.add(q.id) : S.qsel.delete(q.id))); renderQueue(); };
$("approveSel").onclick = () => approveMany([...S.qsel]);
$("copyApproved").onclick = () => { const a = S.queue.filter(q => q.approved && !q.posted); a.length ? copyText(a.map(q => `${q.url}\n${q.draft}`).join("\n\n---\n\n")) : toast(t("t_nothing")); };
$("exportQueue").onclick = () => {
  const a = document.createElement("a"), u = URL.createObjectURL(new Blob([JSON.stringify(S.queue, null, 2)], { type: "application/json" }));
  a.href = u; a.download = "boardblog-comment-queue.json"; document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(u), 1000);
};
$("importQueue").onchange = async e => {
  const f = e.target.files[0]; e.target.value = ""; if (!f) return;
  try {
    if (f.size > 2e6) throw new Error("too big");
    const items = sanitizeQueue(JSON.parse(await f.text())).filter(i => !inQueue(i.id));
    S.queue = [...items, ...S.queue].slice(0, MAX_ITEMS); persist(); renderQueue(); renderResults(); toast(t("t_import", { n: items.length }));
  } catch { toast(t("t_import_bad")); }
};

/* manual links: works without any scan. The page is NOT inspected, so approval requires the user's explicit verification. */
$("addLang").innerHTML = `<option value="">${esc(t("add_auto"))}</option>` + LOCAL_LANGS.slice().sort().map(c => `<option value="${c}">${esc(langName(c))}</option>`).join("");
$("addBtn").onclick = () => {
  let bad = 0, dup = 0, n = 0;
  for (const line of $("addUrls").value.split(/\r?\n/)) {
    if (!line.trim()) continue;
    const i = line.search(/[|\t]/), url = safeUrl((i < 0 ? line : line.slice(0, i)).trim()), head = i < 0 ? "" : line.slice(i + 1).trim();
    if (!url || !goodHeading(head)) { bad++; continue; }
    const id = "m" + hash32(url).toString(16);
    if (inQueue(id) || S.queue.length >= MAX_ITEMS) { dup++; continue; }
    const lang = $("addLang").value || guessLang(head);
    const row = { id, url, title: head, lang, context: { title: head, headings: [head] }, inspection: { link_policy: "unknown" }, manual: true };
    try { S.queue.unshift(newItem(row, makeDraft(row))); n++; } catch { bad++; }
  }
  if (!n && !dup) return toast(t("t_add_none"));
  if (n) { $("addUrls").value = ""; persist(); renderQueue(); }
  toast(t("t_add_done", { n, bad, dup }));
};

/* form-fill helper: name/e-mail live only in this browser (localStorage) and inside the user's own bookmark */
const bmMsgs = () => ({ done: t("bm_done"), nobox: t("bm_nobox"), empty: t("bm_empty"), noclip: t("bm_noclip") });
const bmCode = () => buildBookmarklet($("bmName").value.trim().slice(0, 60), $("bmEmail").validity.valid ? $("bmEmail").value.trim() : "", bmMsgs());
function renderBookmarklet() { $("bmLink").setAttribute("href", bmCode()); }
$("bmName").value = prefs.bmName ?? "BoardBlog"; $("bmEmail").value = prefs.bmEmail ?? "";
["bmName", "bmEmail"].forEach(id => $(id).addEventListener("input", () => { prefs.bmName = $("bmName").value; prefs.bmEmail = $("bmEmail").value; savePrefs(prefs); renderBookmarklet(); }));
$("bmLink").addEventListener("click", e => { e.preventDefault(); toast(t("bm_drag")); });   // the CSP blocks javascript: here on purpose; it works as a bookmark
$("bmCopy").onclick = () => copyText(bmCode()).then(() => toast(t("bm_copied")));
renderBookmarklet();

$("autoDraft").checked = prefs.autoDraft !== false;
$("autoDraft").onchange = e => { prefs.autoDraft = e.target.checked; savePrefs(prefs); if (e.target.checked) autoDraftNew(); };

/* interface language */
$("uiLang").innerHTML = Object.keys(DICT).map(k => `<option value="${k}">${esc(langName(k))}</option>`).join("");
$("uiLang").onchange = e => {
  queueMicrotask(renderBookmarklet);
  $("addLang").options[0].textContent = (DICT[e.target.value] || DICT.en).add_auto; prefs.ui = e.target.value; savePrefs(prefs); applyI18n(); renderLangOptions(); renderResults(); renderQueue(); renderScan(); renderStats(); renderFlow(); };

/* ───────── data ───────── */
const validRow = x => x && typeof x.id === "string" && safeUrl(x.url) && typeof x.title === "string" && typeof x.score === "number" && typeof x.lang === "string"
  && x.inspection && typeof x.inspection === "object" && typeof x.inspection.checked_at === "string";
/** Drafting is local and harmless (nothing leaves the browser), so new pages can be drafted automatically; every draft still waits for approval. */
function autoDraftNew() {
  if (prefs.autoDraft === false) return;
  const done = new Set(prefs.autoDone || []);
  const rows = S.rows.filter(r => !inQueue(r.id) && !done.has(r.id)).slice(0, 100);
  let n = 0;
  for (const row of rows) {
    if (S.queue.length >= MAX_ITEMS) break;
    done.add(row.id);                                   // a draft the user deletes is never recreated
    try { S.queue.unshift(newItem(row, makeDraft(row))); n++; } catch { /* no usable heading: skipped */ }
  }
  prefs.autoDone = [...done].slice(-3000); savePrefs(prefs);
  if (n) { persist(); renderQueue(); renderResults(); toast(t("t_auto", { n })); }
}
async function load(manual = false) {
  try {
    const r = await fetch("data/opportunities.json", { cache: "no-cache" });
    if (!r.ok) throw new Error("HTTP " + r.status);
    const d = await r.json();
    if (d.version !== 6 || !Array.isArray(d.opportunities)) throw new Error("schema");
    S.meta = d;
    S.rows = d.opportunities.filter(validRow).map(x => {
      const row = { ...x, url: safeUrl(x.url), domain: String(x.domain || ""), snippet: String(x.snippet || ""), platform: String(x.platform || "other"), lang: /^[a-z]{2,3}$/.test(x.lang) ? x.lang : "en", context: x.context || {} };
      row.inspection = { captcha: false, link_policy: "unknown", policy_url: "", ...x.inspection };
      row._h = `${row.title} ${row.domain} ${row.snippet}`.toLowerCase();
      return row;
    });
    S.shown = PAGE; renderLangOptions(); renderResults(); renderStats(); renderScan(); autoDraftNew();
    if (manual) toast(t("t_refreshed"));
  } catch { $("results").innerHTML = `<div class="empty">${ic("triangle-alert")}<p>${esc(t("load_err"))}</p></div>`; renderScan(); }
}
async function loadConfig() {
  try { const c = await (await fetch("config.json", { cache: "no-cache" })).json(), u = safeUrl(c.target_url); if (u && u.startsWith("https://")) S.target = u.replace(/\/$/, ""); } catch { /* keep default */ }
}
(async () => {
  mountIcons(); $("uiLang").value = prefs.ui; applyI18n(); renderQueue(); renderScan();
  await loadConfig(); renderQueue(); await load();
})();
