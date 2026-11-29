"""수집기 점검용 (GitHub Actions에서 수동 실행) — 응답 앞부분만 출력, 키는 출력하지 않음"""
import os, re, json, urllib.request, urllib.parse, ssl, datetime
K = os.environ.get("G2B_API_KEY", "")
now = datetime.datetime.utcnow() + datetime.timedelta(hours=9)
d = lambda n, f="%Y%m%d": (now + datetime.timedelta(days=n)).strftime(f)
ctx = ssl.create_default_context(); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE
def get(url, data=None, headers=None, n=700):
    try:
        req = urllib.request.Request(url, data=data, headers={"User-Agent": "Mozilla/5.0", **(headers or {})})
        with urllib.request.urlopen(req, timeout=25, context=ctx) as r:
            b = r.read().decode("utf-8", "replace")
            return f"{r.status} {r.geturl()[:80]} len={len(b)}\n{re.sub(r'\s+', ' ', b)[:n]}"
    except Exception as e:
        return f"ERR {type(e).__name__}: {str(e)[:200]}"
def api(name, url, **p):
    q = urllib.parse.urlencode({"serviceKey": K, "numOfRows": 5, "pageNo": 1, **p}, safe="%")
    print(f"\n=== {name} {p}\n" + get(url + "?" + q).replace(K, "KEY"))
S = "https://apis.data.go.kr"
api("남부1", S + "/B552520/BidsInfo/getDataService")
api("남부2", S + "/B552520/BidsInfo/getDataService", sDate=d(-30), eDate=d(0))
api("남부3", S + "/B552520/BidsInfo/getDataService", startDate=d(-30), endDate=d(0), type="json")
api("남부4", S + "/B552520/BidsInfo/getDataService", strDate=d(-30), endDate=d(0))
api("중부1", S + "/B552521/cbid/getData", strDateS=d(-30), strDateE=d(0))
api("중부2", S + "/B552521/cbid/getData", strDateS=d(-30, "%Y-%m-%d"), strDateE=d(0, "%Y-%m-%d"))
api("중부3", S + "/B552521/cbid/getData")
api("수자원1", S + "/B500001/ebid/tndr3/servcList")
api("수자원2", S + "/B500001/ebid/tndr3/servcList", searchDt=d(0, "%Y%m"), _type="json")
api("수자원3", S + "/B500001/ebid/tndr3/servcList", searchBgnDe=d(-30), searchEndDe=d(0))
api("가스1", S + "/B551210/bidInfoList2/getBidInfoList2")
api("가스2", S + "/B551210/bidInfoList2/getBidInfoList2", bidGb="용역")
for u in ["https://srm.kepco.net/", "https://srm.kepco.net/index.do", "https://srm.kepco.net/pub/bidNoticeList.do",
          "https://cyber.khnp.co.kr/", "https://www.khnp.co.kr/main/contents.do?key=", "https://ebid.khnp.co.kr/",
          "https://www.khnp.co.kr/board/BRD_000100/boardMain.do?mnCd=FN05030101"]:
    print(f"\n=== {u}\n" + get(u, n=1500))
