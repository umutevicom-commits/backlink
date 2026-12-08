import json,re,time,hashlib
from pathlib import Path
from datetime import datetime,timezone
from urllib.request import Request,urlopen
from urllib.parse import urlencode,urlparse,urlunparse
from urllib.error import URLError,HTTPError
from xml.etree import ElementTree as ET
from html.parser import HTMLParser
ROOT=Path(__file__).resolve().parents[1]; C=json.loads((ROOT/"config.json").read_text()); UA="BoardBlogPublicResearch/5.0 (+https://www.boardblog.net)"
def get(url,accept="*/*"):
 q=Request(url,headers={"User-Agent":UA,"Accept":accept})
 with urlopen(q,timeout=12) as x:return x.read(1200000).decode(x.headers.get_content_charset() or "utf-8","replace"),x.geturl(),x.status
def clean(u):
 from urllib.parse import urlsplit
 try:
  p=urlsplit(u.strip())
  if p.scheme not in ("http","https") or not p.netloc:return ""
  return urlunparse((p.scheme,p.netloc,p.path or "/", "", "", ""))
 except:return ""
class Scan(HTMLParser):
 def __init__(self):super().__init__();self.parts=[];self.flags=set();self.captcha=False
 def handle_starttag(self,t,a):
  z=" ".join([t]+[str(k)+" "+str(v or "") for k,v in a]).lower()
  for key in ["comment-form","commentform","wp-comments-post","respond","blogger","disqus"]:
   if key in z:self.flags.add(key)
  if any(x in z for x in ["captcha","recaptcha","hcaptcha","turnstile"]):self.captcha=True
 def handle_data(self,d):
  if d.strip():self.parts.append(d.strip())
def inspect(u):
 out={"comment_signal":"Kontrol edilemedi","comment_system":[],"login_signal":False,"captcha_signal":False,"anonymous_status":"Belirsiz — manuel kontrol gerekli","robots_status":"Kontrol edilmedi"}
 try:
  p=urlparse(u); robots,_,_=get(p.scheme+"://"+p.netloc+"/robots.txt")
  # Respect explicit Disallow: / for wildcard user agents. Detailed RFC matching is outside this lightweight checker.
  if re.search(r"(?im)^Disallow:\\s*/\\s*$",robots):
   out["robots_status"]="Robots.txt tüm taramayı engelliyor";out["comment_signal"]="Tarama atlandı";return out
  out["robots_status"]="Robots.txt okundu"
 except:out["robots_status"]="Robots.txt okunamadı"
 try:
  html,final,status=get(u);out["http_status"]=status;out["checked_url"]=final
  s=Scan();s.feed(html);txt=" ".join(s.parts).lower()
  for k in s.flags:out["comment_system"].append({"comment-form":"Genel yorum formu","commentform":"WordPress yorum formu","wp-comments-post":"WordPress yorum gönderim işareti","respond":"Yorum alanı işareti","blogger":"Blogger bileşeni işareti","disqus":"Disqus bileşeni işareti"}.get(k,k))
  phrase=any(x in txt for x in ["leave a reply","leave a comment","post a comment","add a comment","yorum yap","yorum bırak"])
  login=any(x in txt for x in ["must be logged in","log in to comment","login to comment","sign in to comment","giriş yapmalısınız","oturum aç"])
  out["login_signal"]=login;out["captcha_signal"]=s.captcha or "captcha" in txt
  if phrase:out["comment_system"].append("Yorum çağrısı metni")
  out["comment_signal"]="Giriş gereksinimi işareti" if login else ("Yorum sistemi işareti bulundu" if out["comment_system"] else "Yorum işareti tespit edilmedi")
 except Exception as e:out["comment_signal"]="Sayfa okunamadı";out["error"]=str(e)[:150]
 out["anonymous_status"]="Belirsiz — formu tarayıcıda manuel kontrol et";out["checked_at"]=datetime.now(timezone.utc).isoformat()
 return out
def main():
 found=[];seen=set();errors=[]
 for q in C["queries"]:
  try:
   xml,_,_=get("https://www.bing.com/search?"+urlencode({"format":"rss","q":q}),"application/rss+xml,application/xml")
   for it in ET.fromstring(xml).findall(".//item"):
    title=(it.findtext("title") or "").strip();u=clean(it.findtext("link") or "")
    if u and title and u not in seen:
     seen.add(u);found.append({"id":hashlib.sha256(u.encode()).hexdigest()[:16],"title":title,"url":u,"snippet":re.sub(r"\s+"," ",re.sub(r"<[^>]+>"," ",it.findtext("description") or "")).strip()[:400],"query":q})
    if len(found)>=C["max_results"]:break
  except Exception as e:errors.append({"query":q,"error":str(e)[:160]})
  if len(found)>=C["max_results"]:break
 for x in found[:C["max_inspect"]]:
  x["inspection"]=inspect(x["url"]);x["score"]=min(10,2+3*bool(x["inspection"]["comment_system"])+2*("blog" in x["title"].lower()));x["review_status"]="Manuel inceleme bekliyor";time.sleep(1.0)
 for x in found[C["max_inspect"]:]:
  x["inspection"]={"comment_signal":"Henüz incelenmedi","comment_system":[],"anonymous_status":"Belirsiz — manuel kontrol gerekli","robots_status":"Kontrol edilmedi"};x["score"]=1;x["review_status"]="Manuel inceleme bekliyor"
 (ROOT/"data/opportunities.json").write_text(json.dumps({"version":5,"generated_at":datetime.now(timezone.utc).isoformat(),"total":len(found),"inspected":min(len(found),C["max_inspect"]),"opportunities":found,"errors":errors},ensure_ascii=False,indent=2))
 print("Discovered",len(found),"public pages; inspected",min(len(found),C["max_inspect"]),"pages; errors",len(errors))
if __name__=="__main__":main()
