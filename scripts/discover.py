#!/usr/bin/env python3
"""BoardBlog discovery V6.1 (standard library only).

Finds public blog posts, honours robots.txt (RFC 9309) on every request *and every redirect hop*, keeps only
pages that show a native, open, login-free comment form and extracts a short context used to draft comments.
It never submits anything to any site and never touches CAPTCHAs or anti-spam systems.
"""
from __future__ import annotations

import argparse, hashlib, html, http.client, ipaddress, json, os, re, socket, sys, tempfile, time
from collections import Counter
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from typing import NamedTuple
from urllib.error import HTTPError
from urllib.parse import parse_qsl, quote, urlencode, urljoin, urlsplit, urlunsplit
from urllib.request import HTTPHandler, HTTPSHandler, ProxyHandler, HTTPRedirectHandler, Request, build_opener
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
UA_TOKEN = "BoardBlogResearchBot"
UA = f"{UA_TOKEN}/6.1 (+https://boardblog.net; polite research crawler; honours robots.txt)"
MAX_BYTES = 1_500_000
ALLOW_PRIVATE = False  # only the test-suite flips this (local fixture server)
TRACKING = re.compile(r"^(utm_|fbclid$|gclid$|msclkid$|mc_|igshid$|m$|spref$|ref$|share$)", re.I)


# ───────────────────────── network (SSRF-guarded, size-capped, time-capped) ─────────────────────────
class Unsafe(Exception):
    pass


class Blocked(Exception):
    """A redirect target was refused by the caller's guard (robots.txt)."""


class Resp(NamedTuple):
    status: int
    url: str
    text: str
    headers: dict


def _public_infos(host: str, port: int):
    """Resolve once and refuse anything that is not a public address (loopback, RFC 1918, link-local, metadata …)."""
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror as e:
        raise Unsafe("dns") from e
    if not ALLOW_PRIVATE:
        for info in infos:
            ip = ipaddress.ip_address(info[4][0].split("%")[0])
            if ip.version == 6 and ip.ipv4_mapped:
                ip = ip.ipv4_mapped
            if not ip.is_global:
                raise Unsafe("non-public address")
    return infos


def check_url(url: str) -> None:
    p = urlsplit(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        raise Unsafe("scheme")
    _public_infos(p.hostname, p.port or (443 if p.scheme == "https" else 80))


def _guarded_connect(address, timeout=socket._GLOBAL_DEFAULT_TIMEOUT, source_address=None):
    """Replacement for socket.create_connection: connects to the *validated* address, so a DNS answer
    that changes between the check and the connection (DNS rebinding) can never reach a private host."""
    host, port = address
    err = None
    for fam, typ, proto, _, sa in _public_infos(host, port):
        sock = None
        try:
            sock = socket.socket(fam, typ, proto)
            if timeout is not socket._GLOBAL_DEFAULT_TIMEOUT:
                sock.settimeout(timeout)
            sock.connect(sa)
            return sock
        except OSError as e:
            err = e
            if sock:
                sock.close()
    raise err or Unsafe("no address")


class _GuardedHTTP(http.client.HTTPConnection):
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self._create_connection = _guarded_connect


class _GuardedHTTPS(http.client.HTTPSConnection):
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self._create_connection = _guarded_connect


class _HTTP(HTTPHandler):
    def http_open(self, req):
        return self.do_open(_GuardedHTTP, req)


class _HTTPS(HTTPSHandler):
    def https_open(self, req):
        return self.do_open(_GuardedHTTPS, req, context=self._context)


class _NoRedirect(HTTPRedirectHandler):
    """Redirects are followed by fetch() itself so the caller can check robots.txt on every hop."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


OPENER = build_opener(ProxyHandler({}), _HTTP, _HTTPS, _NoRedirect)   # env proxies ignored on purpose
REDIRECT_CODES = (301, 302, 303, 307, 308)
MAX_REDIRECTS = 5


def _decode(raw: bytes, charset: str | None) -> str:
    if not charset:
        m = re.search(rb"<meta[^>]+charset=[\"']?([\w-]+)", raw[:4096], re.I)
        charset = m.group(1).decode("ascii", "ignore") if m else "utf-8"
    try:
        return raw.decode(charset, "replace")
    except LookupError:
        return raw.decode("utf-8", "replace")


def _read_limited(resp, max_bytes: int, deadline: float) -> bytes:
    buf = bytearray()
    while len(buf) < max_bytes:
        if time.monotonic() > deadline:
            raise TimeoutError("response too slow")          # slow-loris style servers cannot stall the run
        chunk = resp.read(min(16384, max_bytes - len(buf)))
        if not chunk:
            break
        buf += chunk
    return bytes(buf)


def fetch(url: str, accept: str = "*/*", timeout: int = 12, max_bytes: int = MAX_BYTES, headers: dict | None = None, guard=None) -> Resp:
    """GET with SSRF protection, size and total-time caps. `guard(url) -> bool` is consulted before every hop."""
    cur = url
    for _ in range(MAX_REDIRECTS + 1):
        check_url(cur)
        if guard is not None and not guard(cur):
            raise Blocked(cur)
        deadline = time.monotonic() + max(2 * timeout, 15)
        req = Request(cur, headers={"User-Agent": UA, "Accept": accept, **(headers or {})})
        try:
            with OPENER.open(req, timeout=timeout) as r:
                raw = _read_limited(r, max_bytes, deadline)
                return Resp(r.status, cur, _decode(raw, r.headers.get_content_charset()), {k.lower(): v for k, v in r.headers.items()})
        except HTTPError as e:
            hdrs = {k.lower(): v for k, v in (e.headers or {}).items()}
            if e.code in REDIRECT_CODES and hdrs.get("location"):
                cur = urljoin(cur, hdrs["location"])
                continue
            return Resp(e.code, cur, "", hdrs)
    raise Unsafe("too many redirects")


# ───────────────────────── robots.txt (RFC 9309 matching) ─────────────────────────
def parse_robots(text: str) -> list[dict]:
    groups, cur, last_agent = [], None, False
    for line in text[:500_000].splitlines():
        line = line.split("#", 1)[0].strip()
        if ":" not in line:
            continue
        k, v = (x.strip() for x in line.split(":", 1))
        k = k.lower()
        if k == "user-agent":
            if cur is None or not last_agent:
                cur = {"agents": [], "rules": [], "delay": None}
                groups.append(cur)
            cur["agents"].append(v.lower())
            last_agent = True
            continue
        last_agent = False
        if cur is None:
            continue
        if k in ("allow", "disallow") and v:
            cur["rules"].append((k == "allow", v))
        elif k == "crawl-delay":
            try:
                cur["delay"] = float(v)
            except ValueError:
                pass
    return groups


def _rx(pat: str) -> re.Pattern:
    anchored = pat.endswith("$")
    core = pat[:-1] if anchored else pat
    return re.compile("^" + ".*".join(re.escape(x) for x in core.split("*")) + ("$" if anchored else ""))


def _select(groups, token):
    token = token.lower()
    return [g for g in groups if token in g["agents"]] or [g for g in groups if "*" in g["agents"]]


def robots_allows(groups: list[dict], path: str, token: str = UA_TOKEN) -> bool:
    best_len, best_allow = -1, True
    for g in _select(groups, token):
        for allow, pat in g["rules"]:
            if _rx(pat).match(path) and (len(pat) > best_len or (len(pat) == best_len and allow)):
                best_len, best_allow = len(pat), allow
    return best_allow


class RobotsCache:
    def __init__(self, fetcher=fetch):
        self.fetcher, self.cache = fetcher, {}

    def _load(self, origin: str):
        if origin in self.cache:
            return self.cache[origin]
        try:
            r = self.fetcher(origin + "/robots.txt", "text/plain,*/*;q=0.5", 10, 500_000)
            if 200 <= r.status < 300:
                val = ("ok", parse_robots(r.text))
            elif r.status in (401, 403) or r.status >= 500:
                val = ("unavailable", [])  # be conservative: treat as disallowed
            else:
                val = ("none", [])  # 404 etc. → no restrictions
        except Exception:
            val = ("unavailable", [])
        self.cache[origin] = val
        return val

    def check(self, url: str) -> tuple[bool, str]:
        p = urlsplit(url)
        state, groups = self._load(f"{p.scheme}://{p.netloc}")
        if state == "unavailable":
            return False, "unavailable"
        path = (p.path or "/") + (f"?{p.query}" if p.query else "")
        return (True, "allowed" if state == "ok" else "no_robots") if robots_allows(groups, path) else (False, "disallowed")

    def delay(self, url: str) -> float:
        p = urlsplit(url)
        _, groups = self._load(f"{p.scheme}://{p.netloc}")
        ds = [g["delay"] for g in _select(groups, UA_TOKEN) if g["delay"]]
        return max(ds) if ds else 0.0


# ───────────────────────── URL helpers ─────────────────────────
def clean_url(u: str) -> str:
    try:
        p = urlsplit(u.strip())
        if p.scheme not in ("http", "https") or not p.hostname or p.username or p.password or len(u) > 500:
            return ""
        port = f":{p.port}" if p.port and p.port not in (80, 443) else ""
        q = urlencode([(k, v) for k, v in parse_qsl(p.query, keep_blank_values=True) if not TRACKING.match(k)])
        return urlunsplit((p.scheme.lower(), p.hostname.lower().rstrip(".") + port, p.path or "/", q, ""))
    except ValueError:
        return ""


def host_blocked(host: str, excluded: list[str]) -> bool:
    return any(host == d or host.endswith("." + d) for d in excluded)


# ───────────────────────── HTML analysis ─────────────────────────
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}
SKIPT = {"script", "style", "noscript", "template", "svg"}
EXCL_TAGS = {"nav", "footer", "aside", "form", "button"}
BOXES = {"div", "section", "ul", "ol", "aside", "nav", "footer", "form"}
EXCL_CLS = re.compile(r"\b(sidebar|widget|footer|menu|navbar|comments?|respond|related|share|breadcrumbs?|cookie)\b")
COMMENT_FORM = re.compile(r"\b(commentform|comment-form|comments-form|comment_form)\b")
COMMENT_FIELDS = {"comment", "comments", "comment_text", "commentbody", "comment-body"}
CAPTCHA = re.compile(r"recaptcha|hcaptcha|h-captcha|turnstile|captcha", re.I)
WIDGETS = re.compile(r"disqus_thread|disqus\.com|fb-comments|giscus|utterances|commento\.io|graphcomment", re.I)
POLICY_HREF = re.compile(r"comment-?s?-?polic|yorum-?politika|commenting-?guideline|comment-?guideline", re.I)

CLOSED = ["comments are closed", "comments closed", "comments are disabled", "commenting is disabled", "yorumlar kapalı", "yorum yapmaya kapalı",
          "yorumlar kapatıl", "评论已关闭", "评论功能已关闭", "暂不开放评论", "コメントは受け付けておりません", "コメントは受け付けていません",
          "kommentare sind geschlossen", "kommentieren ist nicht möglich", "los comentarios están cerrados", "comentarios cerrados",
          "les commentaires sont fermés", "commentaires fermés", "comentários encerrados", "os comentários estão fechados",
          "комментарии закрыты", "komentar ditutup", "commenti chiusi", "i commenti sono chiusi"]
LOGIN = ["must be logged in", "log in to comment", "login to comment", "sign in to comment", "log in to post a comment", "giriş yapmalısınız",
         "oturum açmalısınız", "yorum yapmak için giriş", "登录后发表评论", "请登录后评论", "登录后才能评论", "ログインしてコメント",
         "inicia sesión para comentar", "debes iniciar sesión", "melden sie sich an, um", "um zu kommentieren", "connectez-vous pour commenter",
         "faça login para comentar", "войдите, чтобы", "masuk untuk berkomentar"]
NOLINKS = ["no links", "links will be removed", "links in comments", "comments containing links", "no self-promotion", "no self promotion",
           "promotional comments", "no advertising", "bağlantı içeren yorumlar", "reklam içeren yorumlar", "kendi sitenizi tanıtan",
           "包含链接的评论", "含链接的评论", "不允许链接", "禁止广告", "リンクを含むコメント", "enlaces en los comentarios", "kommentare mit links",
           "commentaires contenant des liens", "комментарии со ссылками", "tautan di komentar"]


class Scan(HTMLParser):
    def __init__(self, base: str):
        super().__init__(convert_charrefs=True)
        self.base, self.stack = base, []
        self.ex_t = self.ex_c = self.sk = 0
        self.lang, self.meta, self.title, self.h1 = "", {}, "", ""
        self.heads, self.ps, self.ps_loose, self.text, self.textlen = [], [], [], [], 0
        self.f = dict(wp_form=False, blogger=False, textarea=False, form_hint=False, widget=False, captcha=False, wp_hint=False)
        self.policy_url = ""
        self._p = self._h = None
        self._p_cls = False

    # -- structure tracking
    def _push(self, tag, ident):
        k = 1 if tag in EXCL_TAGS else 0
        c = 1 if (tag in BOXES and EXCL_CLS.search(ident)) else 0
        s = 1 if tag in SKIPT else 0
        self.stack.append((tag, k, c, s))
        self.ex_t += k; self.ex_c += c; self.sk += s

    def _pop_to(self, tag):
        if not any(t[0] == tag for t in self.stack):
            return
        while self.stack:
            t, k, c, s = self.stack.pop()
            self.ex_t -= k; self.ex_c -= c; self.sk -= s
            if t == tag:
                break

    def _flush_p(self):
        if self._p is not None:
            txt = re.sub(r"\s+", " ", " ".join(self._p)).strip()
            if len(txt) >= 60:
                if len(self.ps_loose) < 40:
                    self.ps_loose.append(txt)
                if not self._p_cls and len(self.ps) < 40:
                    self.ps.append(txt)
            self._p = None

    # -- parser callbacks
    def handle_starttag(self, tag, attrs):
        a = {k: (v or "") for k, v in attrs}
        ident = (a.get("class", "") + " " + a.get("id", "")).lower()
        self._inspect(tag, a, ident)
        if tag == "p" and not self.sk:
            self._flush_p()
            if not self.ex_t:
                self._p, self._p_cls = [], bool(self.ex_c)
        elif tag in ("h1", "h2", "h3") and not self.sk and not self.ex_t:
            self._h = (tag, [])
        if tag not in VOID:
            self._push(tag, ident)

    def handle_endtag(self, tag):
        if tag == "p":
            self._flush_p()
        elif tag in ("h1", "h2", "h3") and self._h and self._h[0] == tag:
            txt = re.sub(r"\s+", " ", " ".join(self._h[1])).strip()
            if txt:
                if tag == "h1" and not self.h1:
                    self.h1 = txt
                elif tag != "h1" and len(self.heads) < 30 and not self.ex_c:
                    self.heads.append(txt)
            self._h = None
        self._pop_to(tag)

    def handle_data(self, d):
        if self.sk:
            return
        if self.stack and self.stack[-1][0] == "title":
            self.title += d
        if self.textlen < 300_000 and d.strip():
            self.text.append(d.strip()); self.textlen += len(d)
        if self._p is not None:
            self._p.append(d)
        if self._h is not None:
            self._h[1].append(d)

    def _inspect(self, tag, a, ident):
        f = self.f
        if tag == "html":
            self.lang = a.get("lang", "")
        elif tag == "meta":
            k = (a.get("property") or a.get("name") or "").lower()
            if k:
                self.meta.setdefault(k, a.get("content", ""))
        elif tag == "form":
            if "wp-comments-post" in a.get("action", "").lower():
                f["wp_form"] = True
            if COMMENT_FORM.search(ident):
                f["form_hint"] = True
        elif tag == "textarea":
            if a.get("name", "").lower() in COMMENT_FIELDS or a.get("id", "").lower() in COMMENT_FIELDS:
                f["textarea"] = True
        elif tag == "input":
            if a.get("name") == "comment_post_ID":
                f["wp_form"] = True
        elif tag == "iframe":
            src = (a.get("src", "") + " " + a.get("data-src", "")).lower()
            if "blogger.com/comment" in src or a.get("id") == "comment-editor":
                f["blogger"] = True
        elif tag == "a":
            href = a.get("href", "")
            if not self.policy_url and href and POLICY_HREF.search(href):
                self.policy_url = clean_url(urljoin(self.base, href))
        if tag == "script" and CAPTCHA.search(a.get("src", "")):
            f["captcha"] = True
        if tag in ("script", "div", "section", "iframe") and WIDGETS.search(a.get("src", "") + " " + ident):
            f["widget"] = True
        if tag != "script" and re.search(r"g-recaptcha|h-captcha|cf-turnstile", ident):
            f["captcha"] = True
        if not f["wp_hint"] and any("/wp-content/" in v or "/wp-includes/" in v for v in a.values()):
            f["wp_hint"] = True


# ───────────────────────── language & keywords ─────────────────────────
STOP = {
    "en": "the and of to in is that for with on as this are was be by it from at or an you your have not but they their can will".split(),
    "tr": "ve bir bu için ile da de çok daha gibi olarak ancak kadar en olan ne ya mi mı değil var olan her sonra ise bunu".split(),
    "es": "el la de que y en los del las un una para con por se su es al lo como más pero esta".split(),
    "de": "der die und das ist nicht ein eine zu den mit von für auf sich im dem auch es als wir sie bei".split(),
    "fr": "le la les de des et un une du en que est pour dans qui sur pas au avec ce il sont plus nous".split(),
    "pt": "o a os as de do da dos das um uma que em para com não por se mais como é na no você".split(),
    "it": "il lo la gli le di del della che e un una per con non in è sono più come anche si".split(),
    "id": "yang dan di ke dari untuk dengan ini itu pada adalah tidak dalam akan juga atau saya kami".split(),
    "nl": "de het een en van is dat niet op te voor met zijn ook als aan maar om bij".split(),
}
HINT = {"tr": "ğışİ", "de": "äöüß", "es": "ñ¿¡", "pt": "ãõç", "fr": "éèêàùç", "it": "àèìòù", "id": "", "nl": "", "en": ""}
ALL_STOP = {w for ws in STOP.values() for w in ws}


def detect_lang(html_lang: str, text: str) -> str:
    sample = text[:4000]
    cjk = len(re.findall(r"[\u4e00-\u9fff]", sample))
    kana = len(re.findall(r"[\u3040-\u30ff]", sample))
    hangul = len(re.findall(r"[\uac00-\ud7af]", sample))
    cyr = len(re.findall(r"[\u0400-\u04ff]", sample))
    arab = len(re.findall(r"[\u0600-\u06ff]", sample))
    n = max(len(sample), 1)
    if kana / n > 0.05:
        return "ja"
    if hangul / n > 0.1:
        return "ko"
    if cjk / n > 0.1:
        return "zh"
    if cyr / n > 0.2:
        return "ru"
    if arab / n > 0.2:
        return "ar"
    words = re.findall(r"[^\W\d_]+", sample.lower())
    if len(words) < 25:
        return (html_lang or "en").lower().split("-")[0][:3] or "en"
    scores = {}
    for lang, ws in STOP.items():
        sw = set(ws)
        scores[lang] = sum(1 for w in words if w in sw) / len(words) + 0.02 * sum(sample.count(c) for c in HINT[lang]) / n * 10
    best = max(scores, key=scores.get)
    declared = (html_lang or "").lower().split("-")[0]
    if declared in scores and scores[declared] >= 0.75 * scores[best]:
        return declared
    return best


def top_keywords(text: str, n: int = 8) -> list[str]:
    words = [w for w in re.findall(r"[^\W\d_]{4,30}", text.lower()) if w not in ALL_STOP and not CJK_RE.search(w)]
    return [w for w, _ in Counter(words).most_common(n)]


BAD_HEAD_START = re.compile(r"^(comments?|replies|reply|respond|leave|related|share|sharing|subscribe|follow|search|menu|recent|popular|archives?|categories|category|tags?|newsletter|navigation|contact|about|sidebar|cookie|privacy|you may also|read more|more from)\b", re.I)
BAD_HEAD_ANY = re.compile(r"yorum|abone|ilgili|评论|回复|相关|关于|搜索|コメント|関連|댓글|commentaire|kommentar|комментар|comentario|comentário|komentar|commento|reactie|تعليق", re.I)
GENERIC_HEAD = set("introduction|intro|conclusion|conclusions|summary|overview|faq|faqs|final thoughts|tldr|tl;dr|table of contents|contents|giriş|sonuç|özet|sonuç olarak|içindekiler|sık sorulan sorular|简介|前言|总结|结论|目录|はじめに|まとめ|目次|introducción|conclusión|resumen|einleitung|fazit|zusammenfassung|résumé|introdução|conclusão|введение|заключение|вывод|서론|결론|pendahuluan|kesimpulan|introduzione|conclusione|inleiding|conclusie|مقدمة|خاتمة".split("|"))
CJK_RE = re.compile(r"[\u3040-\u30ff\u4e00-\u9fff\uac00-\ud7af]")


def good_heading(h: str) -> bool:
    h = h.strip()
    return (2 if CJK_RE.search(h) else 4) <= len(h) <= 90 and not BAD_HEAD_START.search(h) and not BAD_HEAD_ANY.search(h) and re.sub(r"[\s:：.!?。]+$", "", h.lower()) not in GENERIC_HEAD


def squash(s: str, n: int) -> str:
    return re.sub(r"\s+", " ", html.unescape(s or "")).strip()[:n]


# ───────────────────────── inspection ─────────────────────────
def inspect_page(url: str, robots: RobotsCache, fetcher=fetch) -> tuple[dict | None, str]:
    """Return (item, "") for an eligible page or (None, reason)."""
    ok, why = robots.check(url)
    if not ok:
        return None, "robots_" + why
    try:
        r = fetcher(url, "text/html,application/xhtml+xml;q=0.9", guard=lambda u: robots.check(u)[0])   # robots.txt is checked on every redirect hop
    except Blocked:
        return None, "robots_redirect"
    except Exception:
        return None, "unreachable"
    if r.status != 200 or "html" not in r.headers.get("content-type", "text/html").lower():
        return None, "unreachable"
    s = Scan(r.url)
    try:
        s.feed(r.text); s.close()
    except Exception:
        return None, "parse_error"
    txt = " ".join(s.text).lower()
    f = s.f
    native = f["wp_form"] or f["blogger"] or f["textarea"] or f["form_hint"]
    real_form = f["wp_form"] or f["textarea"] or f["blogger"]
    if not native:
        if any(x in txt for x in CLOSED):
            return None, "comments_closed"
        if any(x in txt for x in LOGIN):
            return None, "login_required"
        return None, "third_party_widget" if f["widget"] else "no_comment_form"
    if any(x in txt for x in CLOSED) and not real_form:
        return None, "comments_closed"
    if any(x in txt for x in LOGIN) and not (f["wp_form"] or f["textarea"]):
        return None, "login_required"
    paras = s.ps or s.ps_loose
    excerpt = squash(" ".join(paras[:3]), 600)
    if len(" ".join(paras)) < 300:
        return None, "thin_content"
    title = squash(s.meta.get("og:title") or s.h1 or s.title, 160)
    desc = squash(s.meta.get("og:description") or s.meta.get("description", ""), 300)
    heads = [squash(h, 90) for h in s.heads if good_heading(squash(h, 200))][:8]
    lang = detect_lang(s.lang or s.meta.get("og:locale", "").replace("_", "-"), " ".join(paras))
    gen = s.meta.get("generator", "").lower()
    platform = "blogger" if (f["blogger"] or "blogger" in gen or "blogspot." in urlsplit(r.url).netloc) else "wordpress" if (f["wp_form"] or f["wp_hint"] or "wordpress" in gen) else "other"
    link_policy = "restricted" if any(x in txt for x in NOLINKS) else "unknown"
    score = 3 + (2 if len(excerpt) >= 200 else 0) + (1 if len(heads) >= 2 else 0) + (1 if platform != "other" else 0) + (1 if not f["captcha"] else 0) + (1 if desc else 0) + (1 if title else 0)
    host = urlsplit(r.url).hostname or ""
    return {
        "id": hashlib.sha256(clean_url(r.url).encode()).hexdigest()[:16],
        "url": clean_url(r.url), "domain": host, "title": title or host, "snippet": desc or excerpt[:300],
        "lang": lang, "platform": platform, "score": min(score, 10),
        "inspection": {"status": "eligible", "robots": why, "captcha": f["captcha"], "link_policy": link_policy, "policy_url": s.policy_url,
                       "checked_at": datetime.now(timezone.utc).isoformat()},
        "context": {"title": title, "description": desc, "headings": heads, "keywords": top_keywords(" ".join(paras)), "excerpt": excerpt},
    }, ""


# ───────────────────────── candidate sources ─────────────────────────
def parse_feed(xml: str) -> list[dict]:
    if re.search(r"<!(DOCTYPE|ENTITY)", xml, re.I):
        raise ValueError("DTD/entities not allowed")
    root = ET.fromstring(xml.lstrip("\ufeff \n\t\r"))
    out = []
    for it in root.iter("item"):
        out.append({"title": squash(it.findtext("title"), 200), "url": (it.findtext("link") or "").strip(), "snippet": squash(re.sub(r"<[^>]+>", " ", html.unescape(it.findtext("description") or "")), 300)})
    ns = "{http://www.w3.org/2005/Atom}"
    for e in root.iter(ns + "entry"):
        href = next((l.get("href") for l in e.findall(ns + "link") if l.get("rel", "alternate") == "alternate"), "")
        out.append({"title": squash(e.findtext(ns + "title"), 200), "url": href or "", "snippet": ""})
    return out


def bing_search(q: str, mkt: str, fetcher=fetch) -> list[dict]:
    r = fetcher("https://www.bing.com/search?" + urlencode({"format": "rss", "q": q, "mkt": mkt, "count": 20}), "application/rss+xml,application/xml;q=0.9")
    if r.status != 200:
        raise RuntimeError(f"bing http {r.status}")
    return parse_feed(r.text)


def brave_search(q: str, lang: str, key: str, fetcher=fetch) -> list[dict]:
    r = fetcher("https://api.search.brave.com/res/v1/web/search?" + urlencode({"q": q, "search_lang": lang, "count": 20}), "application/json", headers={"X-Subscription-Token": key})
    if r.status != 200:
        raise RuntimeError(f"brave http {r.status}")
    return [{"title": squash(x.get("title"), 200), "url": x.get("url", ""), "snippet": squash(re.sub(r"<[^>]+>", " ", x.get("description", "")), 300)} for x in json.loads(r.text).get("web", {}).get("results", [])]


FEED_LINK = re.compile(r"<link\b[^>]*>", re.I)


def discover_feed(home_html: str, base: str) -> str:
    """Finds <link rel="alternate" type="application/rss+xml|atom+xml" href=…> on a blog's home page (custom domains, non-WordPress CMS)."""
    for tag in FEED_LINK.findall(home_html[:200_000]):
        if re.search(r"rel=[\"']?alternate", tag, re.I) and re.search(r"type=[\"']?application/(rss|atom)\+xml", tag, re.I):
            m = re.search(r"href=[\"']([^\"']+)", tag, re.I)
            if m:
                return clean_url(urljoin(base, html.unescape(m.group(1))))
    return ""


def expand_seed(url: str, robots: RobotsCache, fetcher=fetch, limit: int = 5) -> list[dict]:
    """A seed with a path is a post. A bare host is expanded through its public blog feed (Blogger, WordPress, or the feed the home page advertises)."""
    p = urlsplit(url)
    if p.path not in ("", "/"):
        return [{"title": "", "url": url, "snippet": ""}]
    root = f"{p.scheme}://{p.netloc}"
    feed = root + ("/feeds/posts/default?alt=rss&max-results=%d" % limit if "blogspot." in p.netloc else "/feed/")
    accept = "application/rss+xml,application/atom+xml,application/xml;q=0.9"
    if robots.check(feed)[0]:
        r = fetcher(feed, accept)
        if r.status == 200 and "<" in r.text[:2000]:
            return parse_feed(r.text)[:limit]
    if robots.check(root + "/")[0]:                                    # fall back to feed auto-discovery on the home page
        home = fetcher(root + "/", "text/html,application/xhtml+xml;q=0.9")
        alt = discover_feed(home.text, home.url) if home.status == 200 else ""
        if alt and urlsplit(alt).netloc == p.netloc and robots.check(alt)[0]:
            r = fetcher(alt, accept)
            if r.status == 200:
                return parse_feed(r.text)[:limit]
    return []


def read_seeds(path: Path) -> list[str]:
    if not path.is_file():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.split("#", 1)[0].strip()
        u = clean_url(line) if line else ""
        if u and u not in out:                       # invalid lines used to become "" entries and crash the expansion
            out.append(u)
    return out


def ascii_slug(tag: str) -> str:
    import unicodedata
    t = unicodedata.normalize("NFKD", tag.replace("ı", "i").replace("İ", "I").replace("ß", "ss").replace("ø", "o").replace("đ", "d").replace("ł", "l"))
    return "".join(c for c in t if not unicodedata.combining(c)).lower()


def wpcom_tag_posts(tag: str, fetcher=fetch, number: int = 20) -> list[dict]:
    """WordPress.com's public Reader API (no key). It reports `comments_open`, which lets us skip closed posts before fetching them."""
    def get(slug: str):
        return fetcher("https://public-api.wordpress.com/rest/v1.1/read/tags/" + quote(slug, safe="") + "/posts?" + urlencode({"number": number}), "application/json")
    r = get(tag)
    if r.status == 400 and ascii_slug(tag) != tag:      # WordPress.com slugs are accent-free ("web-tasarım" → "web-tasarim"); seen as HTTP 400 in production logs
        r = get(ascii_slug(tag))
    if r.status != 200:
        raise RuntimeError(f"wordpress.com http {r.status}")
    data = json.loads(r.text)
    out = []
    for post in data.get("posts", []) if isinstance(data, dict) else []:
        if isinstance(post, dict) and isinstance(post.get("URL"), str):
            out.append({"title": squash(re.sub(r"<[^>]+>", " ", str(post.get("title", ""))), 200), "url": post["URL"],
                        "snippet": squash(re.sub(r"<[^>]+>", " ", str(post.get("excerpt", ""))), 300), "comments_open": post.get("comments_open")})
    return out


def marginalia_search(q: str, key: str = "public", fetcher=fetch, count: int = 20) -> list[dict]:
    """Marginalia Search (independent small-web index). The shared `public` key is rate limited; free keys are non-commercial (CC BY-NC-SA)."""
    r = fetcher("https://api2.marginalia-search.com/search?" + urlencode({"query": q, "count": count}), "application/json", headers={"API-Key": key})
    if r.status != 200:
        raise RuntimeError(f"marginalia http {r.status}")
    data = json.loads(r.text)
    return [{"title": squash(x.get("title"), 200), "url": x.get("url", ""), "snippet": squash(x.get("description"), 300)}
            for x in (data.get("results", []) if isinstance(data, dict) else []) if isinstance(x, dict)]


# ───────────────────────── orchestration ─────────────────────────
def load_previous(path: Path | None, retention_days: int) -> dict:
    try:
        d = json.loads(path.read_text(encoding="utf-8")) if path and path.is_file() else {}
    except (OSError, ValueError):
        return {}
    if d.get("version") != 6:
        return {}
    cut = datetime.now(timezone.utc) - timedelta(days=retention_days)
    keep = {}
    for x in d.get("opportunities", []):
        try:
            # published data is re-validated, never trusted blindly (id must match the URL it claims to describe)
            u = clean_url(x["url"])
            if u and x["id"] == hashlib.sha256(u.encode()).hexdigest()[:16] and datetime.fromisoformat(x["inspection"]["checked_at"]) >= cut:
                keep[x["id"]] = x
        except (KeyError, ValueError, TypeError, AttributeError):
            continue
    return keep


def run(cfg: dict, out: Path, previous: Path | None = None, seeds: Path | None = None, fetcher=fetch, sleep=time.sleep) -> dict:
    t0, errors, rejected, sources = time.time(), [], Counter(), Counter()
    robots = RobotsCache(fetcher)
    excluded = [d.lower() for d in cfg.get("exclude_domains", [])]
    delay = float(cfg.get("request_delay", 1.0))
    budget = cfg.get("time_budget_s", 600)
    cands: dict[str, dict] = {}

    def out_of_time() -> bool:
        return time.time() - t0 > budget

    def add(items, lang_hint="", query="", source=""):
        for it in items:
            u = clean_url(it.get("url", ""))
            if not u or host_blocked(urlsplit(u).hostname or "", excluded) or u in cands:
                continue
            if it.get("comments_open") is False:             # the source API already says comments are closed
                rejected["api_closed"] += 1
                continue
            cands[u] = {**it, "url": u, "query": query, "lang_hint": lang_hint}
            sources[source or "other"] += 1

    # 1) seeds: blogs the operator chose (most reliable, no third party involved)
    for sd in read_seeds(seeds) if seeds else []:
        try:
            add(expand_seed(sd, robots, fetcher), query="seed", source="seed")
        except Exception as e:
            errors.append({"source": "seed", "target": sd, "error": str(e)[:160]})
        sleep(delay)

    langs = cfg.get("languages", [])
    cap = cfg.get("max_candidates", 120)

    # 2) WordPress.com public Reader API (keyless, official, reports comments_open)
    if cfg.get("use_wpcom", True):
        for block in langs:
            for tag in block.get("wpcom_tags", []):
                if len(cands) >= cap or out_of_time():
                    break
                try:
                    add(wpcom_tag_posts(tag, fetcher, int(cfg.get("wpcom_per_tag", 20))), block["lang"], "wpcom:" + tag, "wpcom")
                except Exception as e:
                    errors.append({"source": "wpcom", "query": tag, "error": str(e)[:160]})
                sleep(max(delay, 1.0))

    # 3) Marginalia (optional, off by default: non-commercial licence, shared key is rate limited)
    if cfg.get("use_marginalia", False):
        mkey = os.environ.get("MARGINALIA_API_KEY", "") or "public"
        for block in langs:
            for q in block.get("queries", [])[: int(cfg.get("marginalia_max_queries", 3))]:
                if len(cands) >= cap or out_of_time():
                    break
                try:
                    add(marginalia_search(q, mkey, fetcher), block["lang"], q, "marginalia")
                except Exception as e:
                    errors.append({"source": "marginalia", "query": q, "error": str(e)[:160]})
                sleep(max(delay, 2.0))

    # 4) Bing RSS (unofficial: only if bing.com/robots.txt allows it) and Brave (needs a paid key since 2026)
    brave_key = os.environ.get("BRAVE_API_KEY", "")
    bing_ok = False
    if cfg.get("use_bing", True):
        bing_ok, why = robots.check("https://www.bing.com/search?format=rss&q=x")
        if not bing_ok:
            errors.append({"source": "bing", "error": f"skipped: robots.txt check for bing.com returned '{why}'"})
    for block in (langs if (bing_ok or brave_key) else []):
        for q in block.get("queries", []):
            if len(cands) >= cap or out_of_time():
                break
            for name, fn in (("bing", lambda: bing_search(q, block["mkt"], fetcher) if bing_ok else []), ("brave", lambda: brave_search(q, block["lang"], brave_key, fetcher) if brave_key else [])):
                try:
                    add(fn(), block["lang"], q, name)
                except Exception as e:
                    errors.append({"source": name, "query": q, "error": str(e)[:160]})
            sleep(max(delay, 1.5))

    if not cands:
        errors.append({"source": "discovery", "error": "no candidate source produced results: add blogs you may comment on to seeds.txt (the most reliable source)"})

    prev = load_previous(previous, cfg.get("retention_days", 21))
    todo = [c for u, c in cands.items() if hashlib.sha256(u.encode()).hexdigest()[:16] not in prev]
    per_domain = Counter(x.get("domain", "") for x in prev.values())
    items, inspected = dict(prev), 0
    for c in todo:
        if inspected >= cfg.get("max_inspect", 40) or out_of_time():
            break
        dom = urlsplit(c["url"]).hostname or ""
        if per_domain[dom] >= cfg.get("max_per_domain", 2):
            rejected["domain_cap"] += 1
            continue
        inspected += 1
        try:
            item, why = inspect_page(c["url"], robots, fetcher)
        except Exception as e:  # never let one bad page kill the run
            item, why = None, "error"
            errors.append({"source": "inspect", "target": c["url"], "error": str(e)[:160]})
        if item:
            item["query"] = c["query"]
            if c.get("title") and not item["title"]:
                item["title"] = c["title"]
            items[item["id"]] = item
            per_domain[item["domain"]] += 1
        else:
            rejected[why] += 1
        sleep(max(delay, min(robots.delay(c["url"]), 10)))

    ranked = sorted(items.values(), key=lambda x: (x["score"], x["inspection"]["checked_at"]), reverse=True)
    ranked = ranked[: cfg.get("max_total", 120)]
    data = {"version": 6, "generated_at": datetime.now(timezone.utc).isoformat(),
            "stats": {"candidates": len(cands), "inspected": inspected, "eligible": len(ranked), "rejected": dict(rejected), "sources": dict(sources)},
            "opportunities": ranked, "errors": errors[:30]}
    out.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=out.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=1)
        os.replace(tmp, out)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    return data


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=str(ROOT / "config.json"))
    ap.add_argument("--out", default=str(ROOT / "data/opportunities.json"))
    ap.add_argument("--previous", default="")
    ap.add_argument("--seeds", default=str(ROOT / "seeds.txt"))
    a = ap.parse_args(argv)
    try:
        cfg = json.loads(Path(a.config).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        print(f"error: cannot read config {a.config}: {e}", file=sys.stderr)
        return 2
    prev = Path(a.previous) if a.previous else Path(a.out)
    data = run(cfg, Path(a.out), prev, Path(a.seeds))
    st = data["stats"]
    print(f"candidates={st['candidates']} inspected={st['inspected']} eligible={st['eligible']} rejected={st['rejected']} errors={len(data['errors'])}")
    for e in data["errors"][:10]:
        print("  warn:", e)
    return 0


if __name__ == "__main__":
    sys.exit(main())
