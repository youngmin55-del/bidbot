"""수집 없이 화면만 다시 만들기 (템플릿·아이콘 변경 즉시 반영용)"""
import json
from pathlib import Path

ROOT = Path(__file__).parent
DOCS = ROOT / "docs"
data = json.loads((DOCS / "data.json").read_text(encoding="utf-8"))
tpl = (ROOT / "template.html").read_text(encoding="utf-8")
html = tpl.replace("/*__DATA__*/null", json.dumps({"meta": data["meta"], "items": data["items"], "outcomes": data.get("outcomes", [])}, ensure_ascii=False))
(DOCS / "index.html").write_text(html, encoding="utf-8")
print("화면 다시 만들기 완료")
