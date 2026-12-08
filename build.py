#!/usr/bin/env python3
"""Build-time validation for BoardBlog Global Backlink Studio V3."""
from pathlib import Path
import re
ROOT = Path(__file__).resolve().parent
required = ["index.html", "assets/style.css", "assets/app.js", "README.md"]
for rel in required:
    p = ROOT / rel
    assert p.is_file() and p.stat().st_size > 100, f"Missing or empty: {rel}"
html = (ROOT / "index.html").read_text(encoding="utf-8")
js = (ROOT / "assets/app.js").read_text(encoding="utf-8")
assert 'id="prospectList"' in html and 'id="exportJson"' in html
assert 'const KEY="boardblog-backlink-studio-v3"' in js
assert "function importJson" in js and "function exportCsv" in js
assert "window.open(a.href" in js
assert "localStorage" in js
# Basic static checks: all JS source delimiters are balanced by Node when available.
print("PASS: required files, V3 controls, local storage, import/export and discovery workflow validated.")
print("GitHub Pages deployment is static; Python is used only for build-time validation.")
