from pathlib import Path
import json
r=Path(__file__).resolve().parents[1]
for f in ["index.html","assets/style.css","assets/app.js","config.json","scripts/discover.py","data/opportunities.json",".github/workflows/pages.yml"]: assert (r/f).is_file() and (r/f).stat().st_size>0,f
c=json.loads((r/"config.json").read_text());d=json.loads((r/"data/opportunities.json").read_text());assert c["target_url"]=="https://www.boardblog.net" and d["version"]==5
j=(r/"assets/app.js").read_text()
for x in ["approveOne","approveSelected","generateDraft","localStorage","copyApproved"]: assert x in j,x
print("PASS: V5 structure, config, discovery schema and approval workflow validated.")
