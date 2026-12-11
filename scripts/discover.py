#!/usr/bin/env python3
"""BoardBlog discovery V6 (standard library only).

Finds public blog posts, honours robots.txt (RFC 9309), keeps only pages that show a native,
open, login-free comment form and extracts a short context used to draft comments.
It never submits anything to any site and never touches CAPTCHAs or anti-spam systems.
"""
from __future__ import annotations

import argparse, hashlib, html, ipaddress, json, os, re, socket, sys, tempfile, time
from collections import Counter
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from typing import NamedTuple
from urllib.error import HTTPError
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
UA_TOKEN = "BoardBlogResearchBot"
UA = f"{UA_TOKEN}/6.0 (+https://boardblog.net; polite research crawler; honours robots.txt)"
MAX_BYTES = 1_500_000
ALLOW_PRIVATE = False  # only the test-suite flips this (local fixture server)
TRACKING = re.compile(r"^(utm_|fbclid$|gclid$|msclkid$|mc_|igshid$|m$|spref$|ref$|share$)", re.I)


# ───────────────────────── network (SSRF-guarded, size-capped) ─────────────────────────
class Unsafe(Exception):
    pass


class Resp(NamedTuple):
    status: int
    url: str
    text: str
    headers: dict


def check_url(url: str) -> None:
    p = urlsplit(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        raise Unsafe("scheme")
    if ALLOW_PRIVATE:
        return
    try:
        infos = socket.getaddrinfo(p.hostname, p.port or (443 if p.scheme == "https" else 80), proto=socket.IPPROTO_TCP)
    except socket.gaierror as e:
        raise Unsafe("dns") from e
    for info in infos:
        if not ipaddress.ip_address(info[4][0].split("%")[0]).is_global:
            raise Unsafe("non-public address")


class _Redirect(HTTPRedirectHandler):
    max_redirections = 5

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


OPENER = build_opener(_Redirect)


def _decode(raw: bytes, charset: str | None) -> str:
    if not charset:
        m = re.search(rb"<meta[^>]+charset=[\"']?([\w-]+)", raw[:4096], re.I)
        charset = m.group(1).decode("ascii", "ignore") if m else "utf-8"
    try:
        return raw.decode(charset, "replace")
    except LookupError:
        return raw.decode("utf-8", "replace")


def fetch(url: str, accept: str = "*/*", timeout: int = 12, max_bytes: int = MAX_BYTES, headers: dict | None = None) -> Resp:
    check_url(url)
    req = Request(url, headers={"User-Agent": UA, "Accept": accept, **(headers or {})})
    try:
        with OPENER.open(req, timeout=timeout) as r:
            raw = r.read(max_bytes)
            return Resp(r.status, r.geturl(), _decode(raw, r.headers.get_content_charset()), {k.lower(): v for k, v in r.headers.items()})
    except HTTPError as e:
        return Resp(e.code, url, "", {k.lower(): v for k, v in (e.headers or {}).items()})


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
    words = [w for w in re.findall(r"[^\W\d_]{4,}", text.lower()) if w not in ALL_STOP]
    return [w for w, _ in Counter(words).most_common(n)]


BAD_HEAD = re.compile(r"comment|reply|yorum|评论|回复|コメント|related|share|subscribe|menu|search|follow|archive|categor|tags?\b|recent|popular|leave|newsletter|navigation|contact|about|sidebar|abone|ilgili|相关|关于|搜索", re.I)


def good_heading(h: str) -> bool:
    return 4 <= len(h) <= 90 and not BAD_HEAD.search(h)


def squash(s: str, n: int) -> str:
    return re.sub(r"\s+", " ", html.unescape(s or "")).strip()[:n]


# ───────────────────────── inspection ─────────────────────────
def inspect_page(url: str, robots: RobotsCache, fetcher=fetch) -> tuple[dict | None, str]:
    """Return (item, "") for an eligible page or (None, reason)."""
    ok, why = robots.check(url)
    if not ok:
        return None, "robots_" + why
    try:
        r = fetcher(url, "text/html,application/xhtml+xml;q=0.9")
    except Exception:
        return None, "unreachable"
    if r.status != 200 or "html" not in r.headers.get("content-type", "text/html").lower():
        return None, "unreachable"
    final_ok, _ = robots.check(r.url)
    if not final_ok:
        return None, "robots_redirect"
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


def expand_seed(url: str, robots: RobotsCache, fetcher=fetch, limit: int = 5) -> list[dict]:
    """A seed with a path is a post. A bare host is expanded through its public blog feed."""
    p = urlsplit(url)
    if p.path not in ("", "/"):
        return [{"title": "", "url": url, "snippet": ""}]
    feed = f"{p.scheme}://{p.netloc}" + ("/feeds/posts/default?alt=rss&max-results=%d" % limit if "blogspot." in p.netloc else "/feed/")
    if not robots.check(feed)[0]:
        return []
    r = fetcher(feed, "application/rss+xml,application/atom+xml,application/xml;q=0.9")
    return parse_feed(r.text)[:limit] if r.status == 200 else []


def read_seeds(path: Path) -> list[str]:
    if not path.is_file():
        return []
    return [clean_url(l.split("#", 1)[0]) for l in path.read_text(encoding="utf-8").splitlines() if l.split("#", 1)[0].strip()]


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
            if datetime.fromisoformat(x["inspection"]["checked_at"]) >= cut:
                keep[x["id"]] = x
        except (KeyError, ValueError, TypeError):
            continue
    return keep


def run(cfg: dict, out: Path, previous: Path | None = None, seeds: Path | None = None, fetcher=fetch, sleep=time.sleep) -> dict:
    t0, errors, rejected = time.time(), [], Counter()
    robots = RobotsCache(fetcher)
    excluded = [d.lower() for d in cfg.get("exclude_domains", [])]
    delay = float(cfg.get("request_delay", 1.0))
    cands: dict[str, dict] = {}

    def add(items, lang_hint="", query=""):
        for it in items:
            u = clean_url(it.get("url", ""))
            if u and not host_blocked(urlsplit(u).hostname or "", excluded) and u not in cands:
                cands[u] = {**it, "url": u, "query": query, "lang_hint": lang_hint}

    for sd in read_seeds(seeds) if seeds else []:
        try:
            add(expand_seed(sd, robots, fetcher), query="seed")
        except Exception as e:
            errors.append({"source": "seed", "target": sd, "error": str(e)[:160]})
        sleep(delay)

    brave_key = os.environ.get("BRAVE_API_KEY", "")
    bing_ok = False
    if cfg.get("use_bing", True):
        bing_ok, why = robots.check("https://www.bing.com/search?format=rss&q=x")
        if not bing_ok:
            errors.append({"source": "bing", "error": f"skipped: robots.txt check for bing.com returned '{why}'"})
    for block in (cfg.get("languages", []) if (bing_ok or brave_key) else []):
        for q in block.get("queries", []):
            if len(cands) >= cfg.get("max_candidates", 120) or time.time() - t0 > cfg.get("time_budget_s", 600):
                break
            for name, fn in (("bing", lambda: bing_search(q, block["mkt"], fetcher) if bing_ok else []), ("brave", lambda: brave_search(q, block["lang"], brave_key, fetcher) if brave_key else [])):
                try:
                    add(fn(), block["lang"], q)
                except Exception as e:
                    errors.append({"source": name, "query": q, "error": str(e)[:160]})
            sleep(max(delay, 1.5))

    prev = load_previous(previous, cfg.get("retention_days", 21))
    todo = [c for u, c in cands.items() if hashlib.sha256(u.encode()).hexdigest()[:16] not in prev]
    per_domain = Counter(x["domain"] for x in prev.values())
    items, inspected = dict(prev), 0
    for c in todo:
        if inspected >= cfg.get("max_inspect", 40) or time.time() - t0 > cfg.get("time_budget_s", 600):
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
            "stats": {"candidates": len(cands), "inspected": inspected, "eligible": len(ranked), "rejected": dict(rejected)},
            "opportunities": ranked, "errors": errors[:30]}
    out.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=out.parent, suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, out)
    return data


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=str(ROOT / "config.json"))
    ap.add_argument("--out", default=str(ROOT / "data/opportunities.json"))
    ap.add_argument("--previous", default="")
    ap.add_argument("--seeds", default=str(ROOT / "seeds.txt"))
    a = ap.parse_args(argv)
    cfg = json.loads(Path(a.config).read_text(encoding="utf-8"))
    prev = Path(a.previous) if a.previous else Path(a.out)
    data = run(cfg, Path(a.out), prev, Path(a.seeds))
    st = data["stats"]
    print(f"candidates={st['candidates']} inspected={st['inspected']} eligible={st['eligible']} rejected={st['rejected']} errors={len(data['errors'])}")
    for e in data["errors"][:10]:
        print("  warn:", e)
    return 0


if __name__ == "__main__":
    sys.exit(main())
