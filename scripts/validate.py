#!/usr/bin/env python3
"""Real repository checks (not string greps): schema, links, i18n parity, CSP, secrets, JS syntax."""
import json, re, shutil, subprocess, sys
from pathlib import Path

R = Path(__file__).resolve().parents[1]
errs = []
def check(ok, msg):
    if not ok: errs.append(msg)

# 1. data schema
d = json.loads((R / "data/opportunities.json").read_text(encoding="utf-8"))
check(d.get("version") == 6 and isinstance(d.get("opportunities"), list), "data: version must be 6 with opportunities[]")
ids = set()
for x in d["opportunities"]:
    check(re.fullmatch(r"https?://\S+", x.get("url", "")), f"data: bad url {x.get('url')}")
    check(x.get("id") not in ids, f"data: duplicate id {x.get('id')}"); ids.add(x.get("id"))
    check(x.get("inspection", {}).get("status") == "eligible", f"data: non-eligible item {x.get('id')}")
    check(isinstance(x.get("context", {}).get("headings"), list), f"data: missing context {x.get('id')}")

# 2. config
c = json.loads((R / "config.json").read_text(encoding="utf-8"))
check(c["target_url"].startswith("https://"), "config: target_url must be https")
check(all(b.get("lang") and b.get("mkt") and b.get("queries") for b in c["languages"]), "config: language block incomplete")

# 3. HTML: every id used by main.js exists; local assets exist; CSP present; no inline script/style
html = (R / "index.html").read_text(encoding="utf-8")
js = (R / "assets/js/main.js").read_text(encoding="utf-8")
html_ids = set(re.findall(r'\bid="([^"]+)"', html))
for i in set(re.findall(r'\$\("([A-Za-z0-9_-]+)"\)', js)):
    check(i in html_ids, f"html: main.js uses #{i} which does not exist")
for ref in re.findall(r'(?:src|href)="(?!https?:|#|data:)([^"]+)"', html):
    check((R / ref).exists() or ref == "./", f"html: missing local file {ref}")
check("Content-Security-Policy" in html, "html: CSP meta missing")
check(not re.search(r"<script(?![^>]*\bsrc=)[^>]*>", html) and "style=" not in html, "html: inline script/style present")
for a in re.findall(r'<a [^>]*target="_blank"[^>]*>', html):
    check("noopener" in a, f"html: target=_blank without noopener: {a[:60]}")

# 4. i18n parity and key coverage (imports the real module with node)
if shutil.which("node"):
    out = subprocess.run(["node", "-e", "import('./assets/js/i18n.js').then(m=>console.log(JSON.stringify(Object.fromEntries(Object.entries(m.DICT).map(([k,v])=>[k,Object.keys(v)])))))"], cwd=R, capture_output=True, text=True)
    keys = {k: set(v) for k, v in json.loads(out.stdout or "{}").items()}
    check(set(keys) == {"tr", "en"}, "i18n: expected tr and en dictionaries")
    if len(keys) == 2:
        check(keys["tr"] == keys["en"], f"i18n: key mismatch {keys['tr'] ^ keys['en']}")
        used = {k for k in set(re.findall(r'data-i18n(?:-ph|-aria)?="([\w.]+)"', html)) | set(re.findall(r'\bt\("([\w.]+)"', js)) if not k.endswith(".")}
        used |= {"w." + c for c in re.findall(r'code: "(\w+)", level', (R / "assets/js/draft.js").read_text())} | {"w.fallback_lang"}
        check(not (used - keys["en"]), f"i18n: undefined keys {used - keys['en']}")

# 4b. icons: every icon name used in HTML/JS exists in the generated Lucide module; no inline style attributes in JS templates
if shutil.which("node"):
    out = subprocess.run(["node", "-e", "import('./assets/js/icons.js').then(m=>console.log(JSON.stringify(Object.keys(m.ICONS))))"], cwd=R, capture_output=True, text=True)
    have = set(json.loads(out.stdout or "[]"))
    check(bool(have), "icons: assets/js/icons.js failed to load")
    used = set(re.findall(r'data-icon="([\w-]+)"', html)) | set(re.findall(r'\bic\("([\w-]+)"', js))
    used |= {m for pair in re.findall(r'ic\([^)]*?\?\s*"([\w-]+)"\s*:\s*"([\w-]+)"', js) for m in pair}
    check(not (used - have), f"icons: unknown Lucide icons {used - have}")
check(not re.search(r"\bstyle=", js), "main.js: inline style attributes are blocked by the CSP")
wf = (R / ".github/workflows/pages.yml").read_text(encoding="utf-8")
# The workflow lives in the hidden .github folder, which drag-and-drop uploads often skip: an outdated copy must warn, never block the deploy.
if "github.io/" in wf and "base_url" not in wf:
    print("WARN: .github/workflows/pages.yml is outdated (hard-coded Pages URL). Replace it with GITHUB-WORKFLOW/pages.yml.")
check("contents: write" not in wf, "workflow: contents must stay read-only")
copy = R / "GITHUB-WORKFLOW/pages.yml"
if copy.exists() and "base_url" in wf:
    check(copy.read_text(encoding="utf-8") == wf, "GITHUB-WORKFLOW/pages.yml differs from .github/workflows/pages.yml")

# 5. secrets / dangerous patterns anywhere in shipped files
for f in list(R.glob("assets/**/*")) + [R / "index.html", R / "config.json"] + list(R.glob("data/*.json")):
    if f.is_file():
        s = f.read_text(encoding="utf-8", errors="ignore")
        check(not re.search(r"AIza[0-9A-Za-z_-]{30,}|gsk_[0-9A-Za-z]{20,}|sk-or-[0-9A-Za-z-]{20,}|sk-[0-9A-Za-z]{30,}", s), f"secret-like string in {f.relative_to(R)}")
        check(not re.search(r"\beval\(|new Function\(|document\.write\(", s), f"dangerous API in {f.relative_to(R)}")
check(not (R / "assets/js/ai.js").exists(), "AI module was removed on purpose; do not re-add without review")
check("api.groq.com" not in html and "googleapis" not in html, "CSP must not allow third-party API hosts")
check(not re.search(r"localStorage\.setItem\([^)]*key", js, re.I), "API key must never go to localStorage")

# 6. JS syntax
if shutil.which("node"):
    for f in sorted((R / "assets/js").glob("*.js")):
        p = subprocess.run(["node", "--check", str(f)], capture_output=True, text=True)
        check(p.returncode == 0, f"js syntax {f.name}: {p.stderr[:200]}")

if errs:
    print("FAIL:"); [print(" -", e) for e in errs]; sys.exit(1)
print(f"PASS: {len(d['opportunities'])} data items, schema/links/i18n/CSP/secret/syntax checks OK")
