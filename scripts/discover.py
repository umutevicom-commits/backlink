#!/usr/bin/env python3
"""BoardBlog V4 public blog discovery. Standard library only; never posts comments."""
import json, re, time, hashlib
from pathlib import Path
from urllib.parse import urlencode, urlparse, urlunparse, parse_qsl
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from urllib.robotparser import RobotFileParser
from xml.etree import ElementTree as ET
from html.parser import HTMLParser
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[1]
CFG = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
OUT = ROOT / "data" / "opportunities.json"
UA = "BoardBlogResearchBot/4.0 (+https://www.boardblog.net/; public-page discovery)"
TIMEOUT = int(CFG.get("request_timeout_seconds", 12))
MAX_RESULTS = int(CFG.get("max_results_per_run", 35))
MAX_INSPECT = int(CFG.get("max_pages_to_inspect", 18))
DELAY = float(CFG.get("delay_between_page_checks_seconds", 1.1))

def clean_url(url):
    try:
        p = urlparse(url.strip())
        if p.scheme not in ("http", "https") or not p.netloc: return ""
        q = [(k,v) for k,v in parse_qsl(p.query, keep_blank_values=True) if not k.lower().startswith("utm_") and k.lower() not in {"fbclid","gclid"}]
        return urlunparse((p.scheme.lower(), p.netloc.lower(), p.path or "/", "", urlencode(q), ""))
    except Exception: return ""

def fetch(url, accept="text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"):
    req = Request(url, headers={"User-Agent": UA, "Accept": accept})
    with urlopen(req, timeout=TIMEOUT) as r:
        body = r.read(1_500_000)
        charset = r.headers.get_content_charset() or "utf-8"
        return body.decode(charset, errors="replace"), r.geturl(), r.status

def bing_rss(query):
    url = "https://www.bing.com/search?" + urlencode({"format":"rss", "q":query})
    xml, _, _ = fetch(url, "application/rss+xml,application/xml,text/xml,*/*")
    root = ET.fromstring(xml)
    found = []
    for item in root.findall(".//item"):
        title = (item.findtext("title") or "").strip()
        link = clean_url(item.findtext("link") or "")
        desc = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", item.findtext("description") or "")).strip()
        if title and link: found.append({"title":title,"url":link,"snippet":desc[:420],"query":query})
    return found

class Signals(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True); self.text=[]; self.comment=False; self.wp=False; self.blogger=False; self.disqus=False; self.captcha=False
    def handle_starttag(self, tag, attrs):
        blob = " ".join([tag] + [str(k)+" "+str(v or "") for k,v in attrs]).lower()
        if any(x in blob for x in ["comment-form","commentform","comment-form-url","wp-comments-post","respond"]): self.comment=True
        if any(x in blob for x in ["wp-comments-post.php","commentform","comment-form"]): self.wp=True
        if "blogger" in blob and "comment" in blob: self.blogger=True
        if "disqus" in blob: self.disqus=True
        if any(x in blob for x in ["captcha","recaptcha","hcaptcha","turnstile"]): self.captcha=True
    def handle_data(self, data):
        if data.strip(): self.text.append(data.strip())

def inspect_page(url):
    result={"comment_signal":"Kontrol edilemedi","comment_system":[],"login_signal":False,"captcha_signal":False,"anonymous_status":"Belirsiz — manuel kontrol gerekli","robots_status":"Kontrol edilmedi","http_status":None,"checked_at":datetime.now(timezone.utc).isoformat()}
    p=urlparse(url); robots_url=f"{p.scheme}://{p.netloc}/robots.txt"
    try:
        rp=RobotFileParser(); rp.set_url(robots_url)
        try: rp.read(); allowed=rp.can_fetch(UA,url); result["robots_status"]="İzin veriliyor" if allowed else "Tarama engelli"
        except Exception: allowed=True; result["robots_status"]="Robots.txt okunamadı"
        if not allowed: result["comment_signal"]="Robots.txt taramaya izin vermiyor"; return result
        html, final_url, status=fetch(url); result["http_status"]=status; result["checked_url"]=final_url
        parser=Signals(); parser.feed(html); text=" ".join(parser.text).lower()
        phrase=any(x in text for x in ["leave a reply","leave a comment","post a comment","add a comment","yorum yap","yorum bırak","yorum ekle","write a comment"])
        login=any(x in text for x in ["you must be logged in","must be logged in","log in to comment","login to comment","sign in to comment","giriş yapmalısınız","oturum aç"])
        captcha=parser.captcha or any(x in text for x in ["recaptcha","hcaptcha","captcha"])
        systems=[]
        if parser.wp: systems.append("WordPress yorum formu işareti")
        if parser.blogger: systems.append("Blogger yorum bileşeni işareti")
        if parser.disqus: systems.append("Disqus bileşeni işareti")
        if parser.comment: systems.append("Genel yorum formu işareti")
        if phrase: systems.append("Yorum çağrısı metni")
        result.update({"comment_system":systems,"login_signal":login,"captcha_signal":captcha})
        result["comment_signal"]="Giriş gereksinimi işareti bulundu" if login else ("Yorum sistemi işareti bulundu" if systems else ("Yorum çağrısı bulundu" if phrase else "Yorum işareti tespit edilmedi"))
    except HTTPError as e: result["http_status"]=e.code; result["comment_signal"]=f"HTTP erişim hatası ({e.code})"
    except Exception as e: result["comment_signal"]="Sayfa okunamadı"; result["inspection_error"]=str(e)[:180]
    return result

def score(item):
    blob=(item.get("title","")+" "+item.get("snippet","")+" "+item.get("url","")).lower(); n=0
    if any(x in blob for x in ["blog","article","tutorial","guide","technology","seo","wordpress","blogger"]): n+=2
    if any(x in blob for x in ["comment","reply","discussion","write for us","guest post"]): n+=3
    ins=item.get("inspection",{})
    if ins.get("comment_system"): n+=4
    if ins.get("login_signal"): n-=3
    if ins.get("captcha_signal"): n-=1
    return max(0,min(10,n))

def main():
    errors=[]; candidates=[]; seen=set(); old={}
    if OUT.exists():
        try: old={x.get("url"):x for x in json.loads(OUT.read_text(encoding="utf-8")).get("opportunities",[])}
        except Exception: pass
    for q in CFG.get("search_queries",[]):
        try:
            for item in bing_rss(q):
                if item["url"] not in seen: seen.add(item["url"]); candidates.append(item)
                if len(candidates)>=MAX_RESULTS: break
        except Exception as e: errors.append({"query":q,"error":str(e)[:220]})
        if len(candidates)>=MAX_RESULTS: break
    candidates=candidates[:MAX_RESULTS]
    for item in candidates[:MAX_INSPECT]:
        item["inspection"]=inspect_page(item["url"]); item["score"]=score(item); item["review_status"]="Manuel inceleme bekliyor"
        item["id"]=hashlib.sha256(item["url"].encode()).hexdigest()[:16]
        if item["url"] in old:
            item["review_status"]=old[item["url"]].get("review_status",item["review_status"]); item["user_notes"]=old[item["url"]].get("user_notes","")
        time.sleep(DELAY)
    for item in candidates[MAX_INSPECT:]:
        item["inspection"]={"comment_signal":"Henüz incelenmedi","comment_system":[],"login_signal":False,"captcha_signal":False,"anonymous_status":"Belirsiz — manuel kontrol gerekli","robots_status":"Kontrol edilmedi","http_status":None}
        item["score"]=score(item); item["review_status"]=old.get(item["url"],{}).get("review_status","Manuel inceleme bekliyor")
        item["id"]=hashlib.sha256(item["url"].encode()).hexdigest()[:16]; item["user_notes"]=old.get(item["url"],{}).get("user_notes","")
    data={"version":4,"generated_at":datetime.now(timezone.utc).isoformat(),"run_status":"Tamamlandı" if candidates else "Sonuç bulunamadı veya arama kaynağına erişilemedi","search_engine":"Bing RSS","total":len(candidates),"inspected":min(len(candidates),MAX_INSPECT),"target_url":CFG.get("target_url"),"opportunities":candidates,"errors":errors}
    OUT.parent.mkdir(parents=True,exist_ok=True); OUT.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf-8")
    print(f"Discovery complete: {len(candidates)} candidates; inspected {min(len(candidates),MAX_INSPECT)}; search errors {len(errors)}.")
    if errors: print("Some search queries failed; results may be incomplete.")
if __name__=="__main__": main()
