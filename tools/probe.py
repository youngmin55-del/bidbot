"""수집기 점검용 — 국방 시설 공고 상세(지역) 확인 (키는 출력하지 않음)"""
import sys, os, json, datetime
sys.path.insert(0, ".")
import bidbot
K = os.environ.get("G2B_API_KEY", "")
now = datetime.datetime.now(bidbot.KST)
B = "https://apis.data.go.kr/1690000/BidPblancInfoService/"
def api(op, **p):
    try:
        return bidbot.http_items(B + op, {"serviceKey": K, "numOfRows": 999, "pageNo": 1, **p})
    except Exception as e:
        return f"ERR {str(e)[:150]}"
rows = api("getFcltyCmpetBidPblancList", anmtDateBegin=(now - datetime.timedelta(days=30)).strftime("%Y%m%d"), anmtDateEnd=now.strftime("%Y%m%d"))
print("list", len(rows) if isinstance(rows, list) else rows)
hit = [r for r in rows if "19386" in json.dumps(r)] if isinstance(rows, list) else []
print("hit", json.dumps(hit, ensure_ascii=False)[:1500])
if hit:
    r = hit[0]
    base = {k: r[k] for k in ["pblancNo", "pblancOdr", "orntCode", "cntrwkNo", "pblancYear"] if k in r}
    for op in ["getFcltyCmpetBidPblancDetail", "getFcltyCmpetBidPblancDtl", "getFcltyCmpetBidPblancInfo", "getFcltyBidPblancDetail"]:
        for extra in [{}, {"demandYear": r.get("pblancYear")}, {"pblancYear": r.get("pblancYear"), "cntrwkNo": r.get("cntrwkNo")}]:
            res = api(op, **base, **extra)
            print(op, list(extra), (json.dumps(res[:1], ensure_ascii=False)[:2500] if isinstance(res, list) else res))
