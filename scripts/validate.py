from pathlib import Path
import json
root=Path(__file__).resolve().parents[1]
for f in ["index.html","assets/style.css","assets/app.js","config.json","scripts/discover.py","data/opportunities.json"]:
    p=root/f; assert p.is_file() and p.stat().st_size>0, f"Missing file: {f}"
cfg=json.loads((root/"config.json").read_text(encoding="utf-8")); data=json.loads((root/"data/opportunities.json").read_text(encoding="utf-8"))
assert cfg["target_url"].startswith("https://") and cfg["search_queries"]
assert data["version"]==4 and isinstance(data["opportunities"],list)
js=(root/"assets/app.js").read_text(encoding="utf-8")
assert 'fetch("data/opportunities.json' in js
assert "def inspect_page" in (root/"scripts/discover.py").read_text(encoding="utf-8")
print("PASS: V4 files, config, discovery script and data schema validated.")
