"""수집기 점검용 — 코레일·국방 누락 원인 확인 (키는 출력하지 않음)"""
import sys, os, json, datetime, urllib.request, urllib.parse
sys.path.insert(0, ".")
import bidbot
now = datetime.datetime.now(bidbot.KST)
K = os.environ.get("G2B_API_KEY", "")
# 코레일 원본 행
import re
for kw in ["설계", "숙소"]:
    body = urllib.parse.urlencode({"p": json.dumps([{"value_string": kw, "name": "I_DESCRIPTION"}], ensure_ascii=False),
                                   "fn": json.dumps({"ZFUNCNM": "ZMME_EBID_MAIN_0002"})}).encode()
    req = urllib.request.Request("https://ebid.korail.com/comnRfc.do", data=body, headers={"Content-Type": "application/x-www-form-urlencoded; charset=UTF-8", "X-Requested-With": "XMLHttpRequest", "User-Agent": "Mozilla/5.0", "Referer": "https://ebid.korail.com/main.do"})
    data = json.loads(json.loads(urllib.request.urlopen(req, timeout=30).read().decode())["data"])
    rows = [it for p in data.get("itab", []) if isinstance(p.get("value"), list) for it in p["value"]]
    print("코레일", kw, len(rows), [(r.get("gubun"), r.get("zzbidtypecode_t"), r.get("description")) for r in rows if "부산" in r.get("description", "")][:10])
# 국방 용역·시설에서 숙영
def api(op, **p):
    q = urllib.parse.urlencode({"serviceKey": K, "numOfRows": 500, "pageNo": 1, "_type": "json", **p}, safe="%")
    try:
        return bidbot.http_items("https://apis.data.go.kr/1690000/BidPblancInfoService/" + op, {"serviceKey": K, "numOfRows": 500, "pageNo": 1, **p})
    except Exception as e:
        print(op, "ERR", str(e)[:150]); return []
b, e = (now - datetime.timedelta(days=10)).strftime("%Y%m%d"), now.strftime("%Y%m%d")
for op in ["getDmstcCmpetBidPblancList", "getFcltyCmpetBidPblancList"]:
    rows = api(op, anmtDateBegin=b, anmtDateEnd=e)
    hit = [r for r in rows if "숙영" in json.dumps(r, ensure_ascii=False)]
    print(op, len(rows), json.dumps(hit[:1], ensure_ascii=False)[:1200])
    for r in hit[:1]:
        for dop in [op.replace("List", "Detail"), op.replace("PblancList", "PblancDetail"), "getDmstcCmpetBidPblancDetail", "getFcltyCmpetBidPblancDetail"]:
            d = api(dop, pblancNo=r.get("pblancNo"), pblancOdr=r.get("pblancOdr"), demandYear=r.get("demandYear", ""), orntCode=r.get("orntCode"), dcsNo=r.get("dcsNo", ""), cntrwkNo=r.get("cntrwkNo", ""), pblancYear=r.get("pblancYear", ""))
            print(" detail", dop, json.dumps(d[:1], ensure_ascii=False)[:1500])
