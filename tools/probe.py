"""세움터 건축설계공모 목록 API 확인 (개발용)"""
import re, json, urllib.request, http.cookiejar
OP = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
ua = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/130 Safari/537.36"}
B = "https://www.eais.go.kr"
def get(u, data=None, h=None):
    r = urllib.request.Request(u, data=data, headers={**ua, **(h or {})})
    with OP.open(r, timeout=30) as x:
        return x.read().decode("utf-8", "ignore")
def post(path, body):
    return json.loads(get(B + path, json.dumps(body).encode(), {"Content-Type": "application/json;charset=UTF-8", "Accept": "application/json", "Referer": B + "/moct/awp/aia01/AWPAIA01L01"}))
get(B + "/moct/awp/aia01/AWPAIA01L01")
js = get(B + "/_nuxt/810296e.js")
m = re.search(r"searchVO:\{[^}]{0,1500}\}", js); print("VO", m.group(0) if m else None)
vo = {"currentPage": 0, "countPerPage": 5}
if m:
    for k, v in re.findall(r'(\w+):("[^"]*"|\d+|null|!0|!1)', m.group(0)[9:]):
        vo[k] = json.loads(v) if v not in ("!0", "!1") else v == "!0"
vo["currentPage"], vo["countPerPage"] = 0, 5
for st in ["progRegist", "progReceipt", "finJudgeUnregist", "finJudgeRegist"]:
    vo["pssrpProgStatNm"] = st
    try:
        d = post("/awp/AWPAIA01R02", vo)
        L = d.get("dataList") or []
        print("==", st, "total", L[0].get("totalCount") if L else 0, "keys", list(d.keys()))
        for r in L[:2]:
            print("  ", json.dumps(r, ensure_ascii=False)[:1500])
        if L:
            sq = L[0]["pssrpPblancSeqno"]
            j = post("/awp/AWPAIA01R04", {"pssrpPblancSeqno": sq}); print("  JUDGE", json.dumps(j, ensure_ascii=False)[:900])
            if st == "finJudgeRegist":
                r5 = post("/awp/AWPAIA01R05", {"pssrpPblancSeqno": sq}); print("  RSLT", json.dumps(r5, ensure_ascii=False)[:1200])
            r3 = post("/awp/AWPAIA01R03", {"pssrpPblancSeqno": sq}); print("  DETL", json.dumps(r3, ensure_ascii=False)[:1500])
    except Exception as e:
        print("ERR", st, e)
vo["pssrpProgStatNm"] = "finJudgeRegist"; vo["condition"] = "부산"; vo["pssrpPblancType"] = "all"
try:
    d = post("/awp/AWPAIA01R02", vo); print("SEARCH 부산", (d.get("dataList") or [{}])[0].get("totalCount"))
except Exception as e: print("ERR search", e)
