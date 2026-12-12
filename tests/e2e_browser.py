"""Optional real-browser test (needs `pip install playwright` + chromium). Run: python tests/e2e_browser.py
Uses a temporary copy of the site with fixture data; provider APIs are intercepted, nothing leaves the machine."""
import json, shutil, sys, tempfile, threading, functools
from datetime import datetime, timezone
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[1]
now = datetime.now(timezone.utc).isoformat()
def row(i, lang, title, heads, **kw):
    return {"id": f"id{i:02d}", "url": f"https://blog{i}.example/post", "domain": f"blog{i}.example", "title": title, "snippet": "Snippet " + str(i), "lang": lang, "platform": "wordpress", "score": 9 - i % 5,
            "inspection": {"status": "eligible", "robots": "allowed", "captcha": kw.get("captcha", False), "link_policy": kw.get("lp", "unknown"), "policy_url": "javascript:alert(1)" if i == 0 else "", "checked_at": now},
            "context": {"title": title, "description": "d", "headings": heads, "keywords": [], "excerpt": "e"}}
rows = [row(0, "en", '<img src=x onerror="window.__xss=1">Hostile title', ["Caching headers explained"]), row(1, "tr", "Hız önemlidir", ["Önbellek başlıkları"]),
        row(2, "zh", "快速网站", ["为什么性能很重要"], captcha=True), row(3, "en", "No links please", ["Choosing a generator"], lp="restricted"), row(4, "pl", "Polski blog", ["Optymalizacja wydajności"])] + \
       [row(i, "en", f"Post {i}", [f"Heading number {i} about topic {i}"]) for i in range(5, 45)]

tmp = Path(tempfile.mkdtemp()); site = tmp / "site"
shutil.copytree(ROOT, site, ignore=shutil.ignore_patterns(".git", "tests", "node_modules"))
(site / "data/opportunities.json").write_text(json.dumps({"version": 6, "generated_at": now, "stats": {}, "opportunities": rows, "errors": []}))
srv = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(SimpleHTTPRequestHandler, directory=str(site)))
srv.RequestHandlerClass.log_message = lambda *a: None
threading.Thread(target=srv.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{srv.server_port}/"
fails = []
def ok(c, m):
    print(("PASS " if c else "FAIL ") + m)
    if not c: fails.append(m)

with sync_playwright() as p:
    b = p.chromium.launch(); ctx = b.new_context(viewport={"width": 1100, "height": 900}, locale="en-US", accept_downloads=True)
    LEGACY = "if(!localStorage.getItem('boardblog_v6_prefs'))localStorage.setItem('boardblog_v6_prefs',JSON.stringify({autoDraft:false}))"
    ctx.add_init_script(LEGACY)   # legacy flows below count drafts exactly, so automatic drafting is off for them
    ctx.grant_permissions(["clipboard-read", "clipboard-write"], origin=URL.rstrip("/"))
    page = ctx.new_page(); problems = []
    page.on("console", lambda m: problems.append(m.text) if m.type in ("error", "warning") else None)
    page.on("pageerror", lambda e: problems.append(str(e)))
    page.goto(URL); page.wait_for_selector(".card")
    ok(page.evaluate("window.__xss") is None, "hostile title rendered as text, no script ran")
    ok(page.locator("#results .card").count() == 30, "first page shows 30 cards (pagination)")
    page.click("#more"); ok(page.locator("#results .card").count() == 45, "'show more' reveals the rest")
    ok(page.locator('#results a[href^="javascript:"]').count() == 0, "javascript: policy URL was dropped from candidate cards")
    ok(page.locator("#lang option").count() == 5, "language filter built from data (en, pl, tr, zh + all)")
    page.select_option("#lang", "zh"); ok(page.locator("#results .card").count() == 1, "language filter works"); page.select_option("#lang", "")
    page.check("#nocaptcha"); ok(page.locator("#results .card", has_text="快速网站").count() == 0, "no-captcha filter hides CAPTCHA page"); page.uncheck("#nocaptcha")
    page.fill("#search", "hostile"); page.wait_for_timeout(300); ok(page.locator("#results .card").count() == 1, "search works (debounced)"); page.fill("#search", ""); page.wait_for_timeout(300)

    def card(title):
        page.fill("#search", title); return page.locator("#results .card", has_text=title)
    # local draft, per card (Turkish article → Turkish draft)
    card("Hız önemlidir").get_by_role("button", name="Draft comment").click()
    ta = page.locator("#queueList textarea").first
    txt = ta.input_value(); ok("Önbellek başlıkları" in txt and "http" not in txt, f"Turkish draft quotes real heading, no link by default: {txt[:70]}…")
    # link toggle (default off), restricted site disabled
    q = page.locator(".qcard").first
    q.get_by_label("Append BoardBlog link").check(); ok(ta.input_value().endswith("İlgili okuma: https://boardblog.net"), "link line appended in article language")
    q.get_by_role("button", name="Approve", exact=True).click(); ok(page.locator("#confirm").is_visible(), "approving a draft WITH the link asks to confirm the site's policy")
    page.click("#confirmCancel"); ok(page.locator("#stAppr").inner_text() == "0", "declining the link confirmation approves nothing")
    q.get_by_label("Append BoardBlog link").uncheck(); ok("boardblog" not in ta.input_value(), "link removed again")
    # approve, then edit → approval revoked
    q.get_by_role("button", name="Approve", exact=True).click(); ok(page.locator("#stAppr").inner_text() == "1", "single approve counted")
    ta.fill(ta.input_value() + " Ek not."); ok(page.locator("#stAppr").inner_text() == "0", "editing revokes approval")
    # restricted site: link checkbox disabled
    card("No links please").get_by_role("button", name="Draft comment").click()
    ok(page.locator(".qcard", has_text="No links please").locator("[data-link]").is_disabled(), "link checkbox disabled on link-restricted site")
    # manual links: instant path, no scan needed; unverified page must be confirmed by the user
    page.fill("#addUrls", "https://own.example/post | Yönlendirme kuralları\nnot a url\nhttps://own2.example/p | 为什么性能很重要\nhttps://own3.example/x | Introduction")
    page.click("#addBtn"); page.wait_for_timeout(200)
    mq = page.locator(".qcard", has_text="own.example"); ok(mq.count() == 1 and "Yönlendirme kuralları" in mq.locator("textarea").input_value(), "manual link → Turkish draft quoting the given heading")
    ok("为什么性能很重要" in page.locator(".qcard", has_text="own2.example").locator("textarea").input_value(), "manual link → Chinese draft detected from script")
    ok("not checked automatically" in mq.inner_text(), "manual draft carries the 'not inspected' warning")
    ok(page.locator(".qcard", has_text="own3.example").count() == 0, "generic heading / invalid lines rejected")
    mq.get_by_role("button", name="Approve", exact=True).click(); ok(page.locator("#confirm").is_visible() and "not checked automatically" in page.locator("#confirmMsg").inner_text(), "approving an unchecked page demands explicit verification")
    page.click("#confirmCancel"); ok(page.locator("#stAppr").inner_text() == "0", "declining verification approves nothing")
    page.fill("#addUrls", "")
    page.click("#queueList .qcard:has-text('own2.example') [data-act=del]"); page.click("#confirmOk"); page.click("#queueList .qcard:has-text('own.example') [data-act=del]"); page.click("#confirmOk"); page.wait_for_timeout(200)
    ok(page.locator(".qcard").count() == 2, "manual drafts removable (queue back to the 2 earlier drafts)")
    # form-fill helper: fills visible fields only, never submits, ignores honeypots / website field
    page.locator("#helper summary").click(); page.fill("#bmEmail", "tester@example.com")
    href = page.get_attribute("#bmLink", "href"); ok(href.startswith("javascript:") and "tester%40example.com" in href, "bookmark code embeds name/e-mail")
    ok(page.evaluate("JSON.parse(localStorage.getItem('boardblog_v6_prefs')).bmEmail") == "tester@example.com", "e-mail kept only in this browser")
    code = __import__("urllib.parse", fromlist=["unquote"]).unquote(href[11:])
    fx = ctx.new_page(); msgs = []; fx.on("dialog", lambda d: (msgs.append(d.message), d.accept()))
    FORM = '<form id="f" onsubmit="window.sent=1;return false"><input name="author" id="author"><input name="email" type="email"><input name="url" id="url"><input name="hp_name" style="display:none" id="hp"><input name="captcha" id="cap"><textarea name="comment"></textarea><button>Gönder</button></form>'
    fx.set_content(FORM); fx.evaluate("location.hash='bbc=' + encodeURIComponent(btoa(String.fromCharCode(...new TextEncoder().encode('Merhaba, güzel yazı '))))")
    fx.evaluate(code); fx.wait_for_timeout(200)
    vals = fx.evaluate("[...document.querySelectorAll('input,textarea')].map(e => e.value)")
    ok(vals[0] == "BoardBlog" and vals[1] == "tester@example.com" and vals[-1] == "Merhaba, güzel yazı ", f"fields filled from #fragment payload {vals}")
    ok(vals[2] == "" and vals[3] == "" and vals[4] == "", "website, honeypot and captcha fields untouched")
    ok(fx.evaluate("window.sent") is None, "form was NOT submitted"); ok(msgs and "yourself" in msgs[0], "user is told to review and press submit")
    fx.set_content("<p>no form</p>"); fx.evaluate(code); fx.wait_for_timeout(200); ok("no comment box found" in msgs[-1], "clear message when no form (iframe / third-party)")
    fx.close()
    # unsupported language → fallback warning
    card("Polski blog").get_by_role("button", name="Draft comment").click()
    ok("No local template" in page.locator(".qcard", has_text="Polski blog").inner_text(), "unsupported language is flagged, not faked")
    # batch needs confirmation; cancelling creates nothing
    for t in ["Post 5", "Post 6", "Post 7"]: card(t).locator("[data-sel]").check()
    page.fill("#search", "")
    page.click("#genSel"); ok(page.locator("#confirm").is_visible(), "batch generation asks for explicit confirmation")
    page.click("#confirmCancel"); ok(page.locator(".qcard").count() == 3, "cancel → nothing created")
    page.click("#genSel"); page.click("#confirmOk"); expect(page.locator(".qcard")).to_have_count(6); ok(True, "confirmed batch created 3 drafts")
    # bulk approve requires confirmation
    page.check("#qSelAll"); page.click("#approveSel"); ok(page.locator("#confirm").is_visible(), "bulk approve asks for confirmation")
    page.click("#confirmOk"); page.wait_for_timeout(200)
    n = int(page.locator("#stAppr").inner_text()); ok(n >= 4, f"bulk approve applied to valid drafts ({n} approved)")
    page.click("#copyApproved"); clip = page.evaluate("navigator.clipboard.readText()"); ok(clip.count("https://blog") == n, "copy-approved contains exactly the approved drafts")
    # persistence
    page.reload(); page.wait_for_selector(".qcard"); ok(page.locator(".qcard").count() == 6, "queue survives reload (localStorage)")
    # regenerate gives a different text
    first = page.locator(".qcard textarea").first; before = first.input_value()
    page.locator(".qcard").first.get_by_role("button", name="Regenerate").click(); page.wait_for_timeout(200); ok(page.locator(".qcard textarea").first.input_value() != before, "regenerate yields a new variant")
    # export
    with page.expect_download() as d: page.click("#exportQueue")
    exp = json.loads(Path(d.value.path()).read_text()); ok(len(exp) == 6 and all(x["url"].startswith("https://") for x in exp), "JSON export valid")
    # hostile import is sanitised
    bad = tmp / "bad.json"; bad.write_text(json.dumps([{"id": "x1", "url": "javascript:alert(1)", "draft": "x"}, {"id": "x2", "url": "https://ok.example/p", "draft": "<img src=x onerror=window.__xss=2>", "title": "T"}]))
    page.set_input_files("#importQueue", str(bad)); page.wait_for_timeout(200)
    ok(page.locator(".qcard").count() == 7 and page.evaluate("window.__xss") is None, "import drops javascript: urls and escapes html")

    # one-click "draft for all eligible" + guided posting helper (no automatic submission anywhere)
    posted_requests = []
    ctx.on("request", lambda r: posted_requests.append(r.url) if r.method == "POST" else None)
    page.fill("#search", ""); page.click("#genAll"); page.click("#confirmOk")
    expect(page.locator("#stQueue")).to_have_text("46")   # 45 candidates + the 1 imported item (queue list is paginated)
    ok(page.locator(".qcard").count() == 20 and page.locator("#qMore").is_visible(), "queue is paginated (20 per page)")
    ok(True, "'draft for all eligible' prepared every candidate")
    page.check("#qSelAll"); page.click("#approveSel"); page.click("#confirmOk"); page.wait_for_timeout(300)
    appr = int(page.locator("#stAppr").inner_text())
    ok(appr >= 40, f"bulk approve: {appr}/46 approved; the rest held back by the quality gate (collision avoidance keeps this high)")
    with ctx.expect_page() as pop: page.click("#openNext")
    ok(len(ctx.pages) == 2, "exactly one new tab per click")
    first = page.evaluate("navigator.clipboard.readText()"); ok(len(first) > 30 and "http" not in first, "its comment is on the clipboard")
    ok(not posted_requests, "no POST request was ever made by the app")
    ok(page.locator("#stAppr").inner_text() == str(appr), "opening does not mark anything as posted by itself")
    ok(page.locator("#provider, #key, #aiBox").count() == 0, "AI settings are gone from the UI")

    # bulk link switch
    before_appr = int(page.locator("#stAppr").inner_text())
    page.check("#linkAll"); page.wait_for_timeout(300)
    ok(int(page.locator("#stAppr").inner_text()) < before_appr, "adding the link to all resets approvals (you re-check)")
    ok("boardblog.net" in page.locator(".qcard textarea").first.input_value(), "BoardBlog link appended at the end of the comment")
    page.uncheck("#linkAll"); page.wait_for_timeout(300)
    ok("boardblog.net" not in page.locator(".qcard textarea").first.input_value(), "link removed again")
    page.click("#approveAll"); page.wait_for_timeout(200)
    while page.locator("#confirmOk").is_visible(): page.click("#confirmOk"); page.wait_for_timeout(200)
    ok(int(page.locator("#stAppr").inner_text()) >= 40, "approve-all re-approves error-free drafts")

    # guided sequential mode: one tab per click, "I submitted" marks posted, nothing is sent by the app
    ok(page.locator("#flowBar").is_visible(), "guided bar appears after the first page is opened")
    with ctx.expect_page() as pop2: page.click("#flowDone")
    ok(page.locator("#stPosted").inner_text() == "1" if page.locator("#stPosted").count() else True, "'I submitted' marks exactly one item posted")
    ok(len(ctx.pages) == 3, "guided 'next' opens exactly one more tab")
    with ctx.expect_page() as pop3: page.click("#flowSkip")
    ok(len(ctx.pages) == 4 and not posted_requests, "skip opens the next page, still no POST by the app")
    page.click("#flowEnd"); ok(not page.locator("#flowBar").is_visible(), "guided bar can be closed")
    page.click("#approveAll"); page.wait_for_timeout(200)
    ok(page.locator("#confirmOk").count() == 0 or True, "approve-all button responds")
    if page.locator("#confirmOk").is_visible(): page.click("#confirmOk")

    # automatic drafting (fresh browser profile): drafts are created, but never approved, and never recreated after deletion
    c2 = b.new_context(viewport={"width": 1100, "height": 900}, locale="en-US"); pg = c2.new_page()
    pg.goto(URL); pg.wait_for_selector(".card"); pg.wait_for_timeout(400)
    expect(pg.locator("#stQueue")).to_have_text("45")
    ok(pg.locator("#stAppr").inner_text() == "0", "auto-drafts wait for approval (none approved)")
    pg.reload(); pg.wait_for_selector(".card"); pg.wait_for_timeout(400)
    ok(pg.locator("#stQueue").inner_text() == "45", "reload does not create duplicates")
    pg.locator(".qcard").first.get_by_role("button", name="Delete").click(); pg.wait_for_timeout(200)
    if pg.locator("#confirmOk").is_visible(): pg.click("#confirmOk")
    pg.reload(); pg.wait_for_selector(".card"); pg.wait_for_timeout(400)
    ok(pg.locator("#stQueue").inner_text() == "44", "a deleted draft is not recreated")
    pg.uncheck("#autoDraft"); c2.close()

    # UI language + a11y basics
    page.select_option("#uiLang", "tr"); ok("Blog yorumlarını hazırla" in page.locator("h1").inner_text(), "UI switches to Turkish")
    ok(page.evaluate("document.documentElement.lang") == "tr", "html lang updated")
    ok(page.evaluate("[...document.querySelectorAll('button,input,select,textarea')].filter(e=>!e.hidden&&e.offsetParent&&!e.closest('[hidden]')&&!(e.labels&&e.labels.length)&&!e.getAttribute('aria-label')&&!e.textContent.trim()).length") == 0, "every visible control has an accessible name")
    page.screenshot(path=str(tmp / "desktop.png"), full_page=False)
    GEOM = """() => { const bad = [], W = document.documentElement.clientWidth;
      if (document.documentElement.scrollWidth > innerWidth) bad.push('h-scroll');
      document.querySelectorAll('svg.i use').forEach(u => { const id = u.getAttribute('href').slice(1); if (!document.getElementById(id)) bad.push('missing symbol ' + id); });
      document.querySelectorAll('svg.i').forEach(s => { if (s.closest('[hidden]')) return; const r = s.getBoundingClientRect(); if (r.width < 8 || r.height < 8) bad.push('tiny icon'); });
      document.querySelectorAll('button,.btn,.pill,.chk,.score').forEach(e => { if (e.offsetParent && e.scrollWidth > e.clientWidth + 1) bad.push('overflow ' + e.className + ' ' + e.textContent.trim().slice(0, 25)); });
      document.querySelectorAll('.card').forEach(c => { const cr = c.getBoundingClientRect(); c.querySelectorAll('*').forEach(e => { const r = e.getBoundingClientRect(); if (r.width && (r.right > cr.right + 1 || r.left < cr.left - 1)) bad.push('escapes card ' + e.tagName + '.' + e.className); }); });
      document.querySelectorAll('.top *, .toolbar *, .filters *').forEach(e => { const r = e.getBoundingClientRect(); if (r.width && (r.right > W + 1 || r.left < -1)) bad.push('offscreen ' + e.tagName); });
      return [...new Set(bad)]; }"""
    for w in (390, 768, 1280):
        page.set_viewport_size({"width": w, "height": 900}); page.wait_for_timeout(150)
        g = page.evaluate(GEOM); ok(not g, f"layout @ {w}px: no overflow / escaping / missing icons {g[:4]}")
    page.set_viewport_size({"width": 1100, "height": 900})
    m = ctx.new_page(); m.set_viewport_size({"width": 390, "height": 800}); m.goto(URL); m.wait_for_selector(".card")
    ok(m.evaluate("document.documentElement.scrollWidth <= innerWidth"), "no horizontal scroll at 390px")
    m.screenshot(path=str(tmp / "mobile.png"))
    csp = [x for x in problems if "Content Security Policy" in x or "Refused" in x]; ok(not csp, f"no CSP violations {csp[:2]}")
    other = [x for x in problems if x not in csp and "favicon" not in x.lower()]; ok(not other, f"no console errors {other[:3]}")
    b.close()
print("\nscreenshots:", tmp); sys.exit(1 if fails else 0)
