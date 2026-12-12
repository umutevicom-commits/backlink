import json, sys, tempfile, threading, time, unittest
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import discover as D

D.ALLOW_PRIVATE = True
LOREM = {
    "en": "The web has changed how people write and read online. Many bloggers now publish short guides about performance and accessibility. " * 6,
    "tr": "Blog yazarları bu yıl okuyucularla daha fazla etkileşim kurmanın yollarını arıyor ve bu konuda çok şey değişti. Bir yazı için ne kadar emek verildiği okuyucu için de önemli. " * 5,
    "zh": "网络改变了人们写作和阅读的方式。许多博客作者现在发布关于性能和可访问性的简短指南，读者可以从中学到很多有用的东西。" * 8,
}


def page(lang="en", form="wp", extra="", body=None, heads=("Why performance matters", "Leave a Reply", "Measuring real users")):
    hs = "".join(f"<h2>{h}</h2>" for h in heads)
    ps = f"<p>{body or LOREM[lang]}</p><p>{LOREM[lang]}</p>"
    forms = {
        "wp": '<div id="respond"><form action="/wp-comments-post.php" id="commentform"><textarea name="comment"></textarea><input type="hidden" name="comment_post_ID" value="1"></form></div>',
        "blogger": '<div class="comment-form"><iframe id="comment-editor" src="https://www.blogger.com/comment/frame/1"></iframe></div>',
        "none": "", "disqus": '<div id="disqus_thread"></div>',
    }[form]
    return (f'<!doctype html><html lang="{lang}"><head><meta charset="utf-8"><title>Site</title>'
            f'<meta property="og:title" content="Fast sites win"><meta name="description" content="A guide"></head><body>'
            f'<nav><p>{"menu item " * 30}</p></nav><article><h1>Fast sites win</h1>{hs}{ps}</article>{extra}{forms}'
            f'<footer><p>{"footer text " * 30}</p></footer></body></html>')


PAGES = {
    "/wp": page(), "/tr": page("tr"), "/zh": page("zh"), "/blogger": page(form="blogger"),
    "/closed": page(form="none", extra="<p>Comments are closed.</p>"), "/login": page(form="none", extra="<p>You must be logged in to post a comment.</p>"),
    "/widget": page(form="disqus"), "/captcha": page(extra='<script src="https://www.google.com/recaptcha/api.js"></script>'),
    "/nolinks": page(extra="<p>Please note: comments containing links will be removed.</p>"),
    "/thin": '<html lang="en"><body><p>short</p><form action="/wp-comments-post.php"><textarea name="comment"></textarea></form></body></html>',
    "/private/post": page(), "/private/public": page(),
    "/feed/": '<?xml version="1.0"?><rss><channel><item><title>A</title><link>http://127.0.0.1:%PORT%/wp?utm_source=x</link></item></channel></rss>',
}
ROBOTS = "User-agent: *\nDisallow: /private/\nAllow: /private/public\n"


class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        path = self.path.split("?")[0]
        body = ROBOTS if path == "/robots.txt" else PAGES.get(path)
        if body is None:
            self.send_response(404); self.end_headers(); return
        body = body.replace("%PORT%", str(self.server.server_port))
        self.send_response(200)
        self.send_header("Content-Type", "text/plain" if path == "/robots.txt" else "text/html; charset=utf-8")
        self.end_headers(); self.wfile.write(body.encode())


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.srv.server_port}"
    @classmethod
    def tearDownClass(cls): cls.srv.shutdown()
    def insp(self, path):
        return D.inspect_page(self.base + path, D.RobotsCache())


class Robots(unittest.TestCase):
    def test_wildcard_group_and_longest_match(self):
        g = D.parse_robots(ROBOTS)
        self.assertFalse(D.robots_allows(g, "/private/x"))
        self.assertTrue(D.robots_allows(g, "/private/public"))
        self.assertTrue(D.robots_allows(g, "/blog/post"))

    def test_full_block_is_detected(self):  # the old regex never matched this
        self.assertFalse(D.robots_allows(D.parse_robots("User-agent: *\nDisallow: /\n"), "/a"))

    def test_specific_agent_group_wins_and_other_agents_ignored(self):
        g = D.parse_robots("User-agent: Googlebot\nDisallow: /\n\nUser-agent: *\nAllow: /\n")
        self.assertTrue(D.robots_allows(g, "/a"))  # block was for Googlebot only
        g = D.parse_robots("User-agent: BoardBlogResearchBot\nDisallow: /\n")
        self.assertFalse(D.robots_allows(g, "/a"))

    def test_wildcards_and_anchor(self):
        g = D.parse_robots("User-agent: *\nDisallow: /*?replytocom=\nDisallow: /*.pdf$\n")
        self.assertFalse(D.robots_allows(g, "/post?replytocom=3"))
        self.assertFalse(D.robots_allows(g, "/a.pdf"))
        self.assertTrue(D.robots_allows(g, "/a.pdf.html"))

    def test_unavailable_robots_is_disallowed(self):
        rc = D.RobotsCache(lambda *a, **k: D.Resp(503, "", "", {}))
        self.assertEqual(rc.check("https://x.test/a"), (False, "unavailable"))
        rc = D.RobotsCache(lambda *a, **k: D.Resp(404, "", "", {}))
        self.assertTrue(rc.check("https://x.test/a")[0])


class Urls(unittest.TestCase):
    def test_clean_keeps_functional_query_and_drops_tracking(self):
        self.assertEqual(D.clean_url("https://Ex.com/?p=12&utm_source=a&fbclid=z#frag"), "https://ex.com/?p=12")
        self.assertEqual(D.clean_url("https://a.blogspot.com/2024/x.html?m=1"), "https://a.blogspot.com/2024/x.html")
    def test_rejects_bad_schemes_and_credentials(self):
        for u in ("javascript:alert(1)", "ftp://a.com/x", "https://u:p@a.com/", "notaurl"): self.assertEqual(D.clean_url(u), "")
    def test_ssrf_guard(self):
        D.ALLOW_PRIVATE = False
        try:
            with self.assertRaises(D.Unsafe): D.check_url("http://127.0.0.1/")
            with self.assertRaises(D.Unsafe): D.check_url("http://169.254.169.254/latest")
        finally: D.ALLOW_PRIVATE = True
    def test_blocklist(self):
        self.assertTrue(D.host_blocked("en.wikipedia.org", ["wikipedia.org"]))
        self.assertFalse(D.host_blocked("notwikipedia.org", ["wikipedia.org"]))


class Lang(unittest.TestCase):
    def test_detect(self):
        self.assertEqual(D.detect_lang("en-US", D.LOREM_TR if hasattr(D, "LOREM_TR") else LOREM["tr"]), "tr")  # declared en, text Turkish
        self.assertEqual(D.detect_lang("", LOREM["zh"]), "zh")
        self.assertEqual(D.detect_lang("en", LOREM["en"]), "en")
        self.assertEqual(D.detect_lang("", "Привет мир, это тестовая статья о блогах и сайтах " * 3), "ru")
        self.assertEqual(D.detect_lang("", "これはブログの記事です。とても面白い話題について書いています。" * 3), "ja")


class Inspect(Base):
    def test_wordpress_eligible_with_context(self):
        it, why = self.insp("/wp")
        self.assertEqual(why, ""); self.assertEqual(it["platform"], "wordpress"); self.assertEqual(it["lang"], "en")
        c = it["context"]
        self.assertEqual(c["headings"], ["Why performance matters", "Measuring real users"])  # "Leave a Reply" filtered
        self.assertNotIn("menu item", c["excerpt"]); self.assertNotIn("footer text", c["excerpt"])
        self.assertEqual(it["title"], "Fast sites win"); self.assertFalse(it["inspection"]["captcha"])
    def test_languages(self):
        self.assertEqual(self.insp("/tr")[0]["lang"], "tr"); self.assertEqual(self.insp("/zh")[0]["lang"], "zh")
    def test_blogger(self): self.assertEqual(self.insp("/blogger")[0]["platform"], "blogger")
    def test_rejections(self):
        for path, reason in {"/closed": "comments_closed", "/login": "login_required", "/widget": "third_party_widget",
                             "/thin": "thin_content", "/private/post": "robots_disallowed", "/missing": "unreachable"}.items():
            it, why = self.insp(path); self.assertIsNone(it, path); self.assertEqual(why, reason, path)
    def test_captcha_flagged_not_bypassed(self): self.assertTrue(self.insp("/captcha")[0]["inspection"]["captcha"])
    def test_link_restriction_detected(self): self.assertEqual(self.insp("/nolinks")[0]["inspection"]["link_policy"], "restricted")


class Pipeline(Base):
    def test_end_to_end_merge_and_atomic_output(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d); seeds = d / "seeds.txt"
            seeds.write_text(f"# c\n{self.base}/wp?utm_source=a\n{self.base}/tr\n{self.base}/closed\n{self.base}/private/post\nhttps://en.wikipedia.org/wiki/X\n")
            cfg = {"languages": [], "exclude_domains": ["wikipedia.org"], "max_inspect": 10, "max_per_domain": 9, "request_delay": 0, "use_bing": False}
            out = d / "o.json"
            data = D.run(cfg, out, None, seeds, sleep=lambda s: None)
            self.assertEqual({x["lang"] for x in data["opportunities"]}, {"en", "tr"})
            self.assertEqual(data["stats"]["rejected"]["robots_disallowed"], 1)
            self.assertEqual(json.loads(out.read_text())["version"], 6)
            # second run with only a failing source must keep previous data (old code overwrote with empty)
            data2 = D.run({**cfg}, out, out, None, sleep=lambda s: None)
            self.assertEqual(len(data2["opportunities"]), 2)
    def test_seed_host_expands_via_feed(self):
        rc = D.RobotsCache()
        items = D.expand_seed(self.base + "/", rc)
        self.assertEqual(len(items), 1)

class Feed(unittest.TestCase):
    def test_rejects_xml_entities(self):
        with self.assertRaises(ValueError): D.parse_feed('<!DOCTYPE x [<!ENTITY a "b">]><rss/>')
    def test_rss_and_atom(self):
        self.assertEqual(D.parse_feed("<rss><channel><item><title>T</title><link>http://a/</link><description>&lt;b&gt;x&lt;/b&gt; &amp;</description></item></channel></rss>")[0]["snippet"], "x &")
        self.assertEqual(D.parse_feed('<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>T</title><link rel="alternate" href="http://b/"/></entry></feed>')[0]["url"], "http://b/")


class Hardening(Base):
    def test_robots_checked_on_every_redirect_hop(self):
        hits = []
        orig = H.do_GET
        def do_GET(h):
            hits.append(h.path)
            if h.path.startswith("/hop"):
                h.send_response(302); h.send_header("Location", "/private/post"); h.end_headers(); return
            orig(h)
        H.do_GET = do_GET
        try:
            it, why = self.insp("/hop")
        finally:
            H.do_GET = orig
        self.assertIsNone(it); self.assertEqual(why, "robots_redirect")
        self.assertNotIn("/private/post", hits)          # the disallowed target was never requested

    def test_private_addresses_refused_at_connect_time(self):
        D.ALLOW_PRIVATE = False
        try:
            with self.assertRaises(D.Unsafe): D._guarded_connect(("127.0.0.1", self.srv.server_port))
            with self.assertRaises(D.Unsafe): D._guarded_connect(("::ffff:127.0.0.1", 80))
        finally: D.ALLOW_PRIVATE = True

    def test_slow_response_is_cut_off(self):
        class Slow:
            def read(self, n): time.sleep(0.05); return b"x"
        with self.assertRaises(TimeoutError): D._read_limited(Slow(), 10**6, time.monotonic() + 0.2)
        self.assertEqual(len(D._read_limited(type("R", (), {"read": lambda s, n: b""})(), 10, time.monotonic() + 5)), 0)


class Sources(unittest.TestCase):
    def test_read_seeds_ignores_garbage(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "s.txt"; f.write_text("# c\n\nnot a url\nhttps://a.example/ # x\nhttps://a.example/\njavascript:alert(1)\n")
            self.assertEqual(D.read_seeds(f), ["https://a.example/"])
    def test_discover_feed(self):
        h = '<head><link rel="alternate" type="application/rss+xml" href="/rss.xml"></head>'
        self.assertEqual(D.discover_feed(h, "https://b.example/"), "https://b.example/rss.xml")
        self.assertEqual(D.discover_feed("<head></head>", "https://b.example/"), "")
    def test_wpcom_parse_and_closed_posts_skipped(self):
        body = json.dumps({"posts": [{"URL": "http://127.0.0.1:1/a", "title": "<b>A</b>", "excerpt": "<p>x</p>", "comments_open": True}, {"URL": "http://127.0.0.1:1/b", "comments_open": False}, "junk"]})
        fake = lambda url, *a, **k: D.Resp(200, url, body, {})
        got = D.wpcom_tag_posts("web-tasarım", fake)
        self.assertEqual([g["title"] for g in got], ["A", ""])
        with tempfile.TemporaryDirectory() as d:
            cfg = {"languages": [{"lang": "tr", "mkt": "tr-TR", "wpcom_tags": ["x"], "queries": []}], "use_bing": False, "request_delay": 0, "max_inspect": 0}
            data = D.run(cfg, Path(d) / "o.json", None, None, fetcher=fake, sleep=lambda s: None)
            self.assertEqual(data["stats"]["candidates"], 1); self.assertEqual(data["stats"]["rejected"]["api_closed"], 1)
            self.assertEqual(data["stats"]["sources"], {"wpcom": 1})
    def test_wpcom_400_retries_with_ascii_slug(self):
        calls = []
        def fake(url, *a, **k):
            calls.append(url); return D.Resp(400 if "tasar%C4%B1m" in url else 200, url, json.dumps({"posts": []}), {})
        D.wpcom_tag_posts("web-tasarım", fake)
        self.assertEqual(len(calls), 2); self.assertIn("web-tasarim", calls[1])
        self.assertEqual(D.ascii_slug("diseño-web"), "diseno-web")
    def test_marginalia_parse(self):
        seen = {}
        def fake(url, accept="", timeout=0, max_bytes=0, headers=None, **k):
            seen.update(headers or {}); return D.Resp(200, url, json.dumps({"results": [{"url": "https://s.example/p", "title": "T", "description": "d"}, 5]}), {})
        self.assertEqual(D.marginalia_search("q", "public", fake)[0]["url"], "https://s.example/p"); self.assertEqual(seen["API-Key"], "public")
    def test_failing_sources_report_why_and_keep_previous(self):
        def boom(*a, **k): raise OSError("net down")
        with tempfile.TemporaryDirectory() as d:
            d = Path(d); cfg = {"languages": [{"lang": "en", "mkt": "en-US", "wpcom_tags": ["x"], "queries": []}], "use_bing": False, "request_delay": 0}
            data = D.run(cfg, d / "o.json", None, None, fetcher=boom, sleep=lambda s: None)
            self.assertTrue(any(e["source"] == "wpcom" for e in data["errors"])); self.assertTrue(any(e["source"] == "discovery" for e in data["errors"]))
    def test_previous_data_is_revalidated(self):
        good = "https://a.example/p"; gid = __import__("hashlib").sha256(good.encode()).hexdigest()[:16]
        now = datetime.now(timezone.utc).isoformat()
        mk = lambda i, u: {"id": i, "url": u, "domain": "a.example", "inspection": {"checked_at": now}}
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "p.json"; f.write_text(json.dumps({"version": 6, "opportunities": [mk(gid, good), mk("deadbeef", good), mk(gid, "javascript:x"), {"id": 1}]}))
            self.assertEqual(list(D.load_previous(f, 21)), [gid])
    def test_heading_filter(self):
        for bad in ("Leave a Reply", "Introduction", "Sonuç:", "目录", "Related posts"): self.assertFalse(D.good_heading(bad), bad)
        for ok in ("Why performance matters", "为什么性能很重要"): self.assertTrue(D.good_heading(ok), ok)


if __name__ == "__main__":
    unittest.main(verbosity=1)
