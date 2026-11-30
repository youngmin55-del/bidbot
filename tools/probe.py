"""수집기 점검용 — 나라장터에서 '숙영' 공고 찾기 (키는 출력하지 않음)"""
import sys, os, json, datetime
sys.path.insert(0, ".")
import bidbot
K = os.environ.get("G2B_API_KEY", "")
now = datetime.datetime.now(bidbot.KST)
base = "https://apis.data.go.kr/1230000/ad/BidPublicInfoService02"
for op in ["getBidPblancListInfoServcPPSSrch", "getBidPblancListInfoServc"]:
    try:
        rows = bidbot.http_items(f"{base}/{op}", {"serviceKey": K, "numOfRows": 100, "pageNo": 1, "inqryDiv": 1, "type": "json",
                                 "inqryBgnDt": (now - datetime.timedelta(days=14)).strftime("%Y%m%d0000"), "inqryEndDt": now.strftime("%Y%m%d2359"), "bidNtceNm": "숙영"})
        for r in rows:
            print(op, json.dumps({k: r.get(k) for k in ["bidNtceNo", "bidNtceNm", "ntceInsttNm", "dminsttNm", "bidClseDt", "prtcptPsblRgnNm", "rgnLmtBidLocplcJdgmBssNm", "cmmnSpldmdAgrmntClseDt"]}, ensure_ascii=False))
        print(op, "rows", len(rows))
    except Exception as e:
        print(op, "ERR", str(e)[:200])
