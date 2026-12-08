"""세움터 건축설계공모 목록 API 확인 (개발용, 건축사님 승인 2026-12-08)"""
import json, urllib.request, urllib.error, http.cookiejar
CJ = http.cookiejar.CookieJar()
OP = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CJ))
ua = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/130 Safari/537.36", "Accept-Language": "ko-KR,ko;q=0.9"}
B = "https://www.eais.go.kr"
def req(path, body=None, h=None):
    data = json.dumps(body).encode() if body is not None else None
    hh = {**ua, "Accept": "application/json, text/plain, */*", "Referer": B + "/moct/awp/aia01/AWPAIA01L01", "Origin": B, **(h or {})}
    if data: hh["Content-Type"] = "application/json;charset=UTF-8"
    try:
        with OP.open(urllib.request.Request(B + path, data=data, headers=hh), timeout=30) as x:
            return x.status, x.read().decode("utf-8", "ignore")
    except urllib.error.HTTPError as e:
        return e.code, f"{dict(e.headers)} | {e.read()[:300]}"
print(req("/moct/awp/aia01/AWPAIA01L01", h={"Accept": "text/html"})[0], [c.name for c in CJ])
print("R01", req("/awp/AWPAIA01R01?code=PB001")[:2][1][:300] if True else "")
import re
for f in ["/_nuxt/a98832c.js", "/_nuxt/01884e8.js", "/_nuxt/2d1694d.js", "/_nuxt/87f4505.js"]:
    st, js = req(f, h={"Accept": "*/*"})
    for m in re.finditer(r"interceptors\.request|headers\.common|X-CSRF|csrf|AJAX|setHeader|\$axios\.defaults|withCredentials", js):
        print("JS", f, m.group(0), js[max(0, m.start()-250): m.start()+350].replace("\n", " ")); 
VO = {"pssrpPblancSidoCd": "", "pssrpPblancMthdCd": "", "pssrpKikTypeCd": "", "pssrpPblancPrposCd": "", "pssrpPblancScale": "", "pssrpDsgnAmt": "", "pssrpBildngTypeCd": "", "pssrpPblancRegYear": "", "pssrpPblancType": "all", "condition": "", "pssrpProgStatNm": "finJudgeRegist", "currentPage": 0, "countPerPage": 3, "searchActiveYn": "", "gubun": ""}
for extra in [{}, {"X-Requested-With": "XMLHttpRequest"}, {"AJAX": "true"}]:
    st, t = req("/awp/AWPAIA01R02", VO, extra); print("R02", extra, st, t[:1500])
    if st == 200: break
print("cookies", [c.name for c in CJ])
try:
    L = json.loads(t)["dataList"]; sq = L[0]["pssrpPblancSeqno"]
    for p in ["/awp/AWPAIA01R03", "/awp/AWPAIA01R04", "/awp/AWPAIA01R05"]:
        s2, t2 = req(p, {"pssrpPblancSeqno": sq}); print(p, s2, t2[:1800])
except Exception as e:
    print("parse", e)
