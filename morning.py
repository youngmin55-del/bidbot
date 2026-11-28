"""아침 8시 알림: 새벽에 모아 둔 공고(docs/data.json)로 카톡·ntfy 보내기"""
import json
import os
from datetime import datetime

from bidbot import DOCS, KST, parse_dt

data = json.loads((DOCS / "data.json").read_text(encoding="utf-8"))
meta, results = data["meta"], data["items"]
meta["_outcomes"] = data.get("outcomes", [])
now = datetime.now(KST)
page = os.environ.get("PAGE_URL", "")
if not str(meta.get("updated", "")).startswith(now.strftime("%Y-%m-%d")) and not meta.get("error"):
    meta["error"] = "오늘 아침 수집이 아직 끝나지 않아 어제 목록 기준입니다."
import kakao
import ntfy
kakao.notify(results, meta, page, parse_dt, now)
ntfy.notify(results, meta, page, parse_dt, now)
