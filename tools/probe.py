"""수집기 점검용 — 개찰순위(전체 투찰자) API 확인 (키는 출력하지 않음)"""
import sys, os, json
sys.path.insert(0, ".")
import bidbot
K = os.environ.get("G2B_API_KEY", "")
api = bidbot.Api(K, bidbot.CFG["rate_stats"]["base_urls"], "낙찰정보", suffixes=("", "02"))
for op in ["getOpengResultListInfoOpengCompt", "getOpengResultListInfoServcOpengCompt"]:
    for p in [{"bidNtceNo": "R26BK01856142"}, {"bidNtceNo": "R26BK01856142", "bidNtceOrd": "000"}, {"inqryDiv": 4, "bidNtceNo": "R26BK01856142"}, {"inqryDiv": 2, "bidNtceNo": "R26BK01856142"}]:
        try:
            items, total = api.get(op, {**p, "pageNo": 1, "numOfRows": 5})
            print(op, p, "total", total, json.dumps(items[:2], ensure_ascii=False)[:1200])
            break
        except Exception as e:
            print(op, p, "ERR", str(e)[:200])
print("base", bidbot.CFG["rate_stats"]["base_urls"])
