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
if not str(meta.get("updated", "")).startswith(now.strftime("%Y-%m-%d")):
    # 새벽 정기 수집이 빠졌으면 지금 수집을 돌림 → 수집이 끝나면 그 실행이 알림을 보냄
    print("오늘 수집이 없어 '매일 아침 입찰공고 수집'을 지금 실행합니다")
    with open(os.environ.get("GITHUB_OUTPUT", os.devnull), "a") as f:
        f.write("stale=1\n")
    raise SystemExit(0)
import kakao
import ntfy
for fn in (kakao.notify, ntfy.notify):
    try:
        fn(results, meta, page, parse_dt, now)
    except Exception as e:
        print(f"::warning::알림 실패 - {e}")
