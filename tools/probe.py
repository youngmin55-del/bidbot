"""수집기 점검용 (GitHub Actions 수동 실행) — 공개 화면만 조회, 키·쿠키는 출력하지 않음"""
import re, json, ssl, urllib.request, http.cookiejar, datetime
ctx = ssl.create_default_context(); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE
def opener():
    return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()), urllib.request.HTTPSHandler(context=ctx))
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/130 Safari/537.36"}
now = datetime.datetime.utcnow() + datetime.timedelta(hours=9)
# 한수원
try:
    o = opener()
    html = o.open(urllib.request.Request("https://ebiz.khnp.co.kr/login.do", headers=UA), timeout=40).read().decode("utf-8", "replace")
    tok = re.search(r'name="_csrf" content="([^"]+)"', html).group(1)
    body = {"to_noti_dt": now.strftime("%Y-%m-%dT15:00:00.000Z"), "from_noti_dt": (now - datetime.timedelta(days=30)).strftime("%Y-%m-%dT15:00:00.000Z"),
            "rfx_nos": [], "rfx_no": "", "oper_org_cd": [], "timezone": "9", "_page": {"manualQuery": False, "page": 1, "size": 500, "start": 1, "end": 500}}
    req = urllib.request.Request("https://ebiz.khnp.co.kr/ui/sp/publicpro/bid/findListBidVdByNSMDI.do", data=json.dumps(body).encode(),
        headers={**UA, "Content-Type": "application/json", "Accept": "application/json", "X-Requested-With": "XMLHttpRequest", "menucode": "TPRO11100", "X-CSRF-TOKEN": tok})
    j = json.loads(o.open(req, timeout=40).read())
    rows = j.get("content", [])
    print("KHNP OK", len(rows), [r["rfx_tit"] for r in rows if r.get("item_typ") == "SV"][:8])
except Exception as e:
    print("KHNP ERR", type(e).__name__, str(e)[:200])
# 한전 SRM
try:
    o = opener()
    o.open(urllib.request.Request("https://srm.kepco.net/index.do", headers=UA), timeout=60).read()
    body = {"action": "smartsuit.ui.etnajs.spt.joinpublicannouncement.sp.JoinPublicAnnounceController", "method": "getPageList",
            "data": [{"searchDateType": "NoticeDateTime", "searchType": "", "toSearchDate": now.strftime("%Y-%m-%dT00:00:00"),
                      "fromSearchDate": (now - datetime.timedelta(days=14)).strftime("%Y-%m-%dT00:00:00"), "totalCount": None, "page": 1, "start": 0, "limit": 500}],
            "type": "rpc", "tid": 1}
    req = urllib.request.Request("https://srm.kepco.net/router", data=json.dumps(body).encode(), headers={**UA, "Content-Type": "application/json", "X-Requested-With": "XMLHttpRequest"})
    t = o.open(req, timeout=60).read().decode("utf-8", "replace")
    j = json.loads(t)
    recs = j["result"]["records"]
    print("KEPCO OK", j["result"]["total"], len(recs), [r["announceName"] for r in recs if r["rfxType"] == "ServiceBid"][:8])
except Exception as e:
    print("KEPCO ERR", type(e).__name__, str(e)[:200])
