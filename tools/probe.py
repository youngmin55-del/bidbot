"""설계공모 공고문 원문 일정 부분 출력 (사람이 대조 검증용)"""
import sys, os, re, json, datetime, urllib.request
sys.path.insert(0, ".")
import bidbot
K = os.environ.get("G2B_API_KEY", "")
api = bidbot.Api(K, bidbot.CFG["base_urls"], "입찰")
now = datetime.datetime.now(bidbot.KST)
d = json.loads((bidbot.DOCS / "data.json").read_text(encoding="utf-8"))
ua = {"User-Agent": "Mozilla/5.0", "Referer": "https://www.g2b.go.kr/"}
for i in [x for x in d["items"] if x.get("method") == "설계공모" and any(w in x["name"] for w in ("에코", "어룡", "거창", "세류", "문성"))]:
    it = bidbot.per_notice(api, bidbot.OP_LIST, {"bidNtceNo": i["no"], "bidNtceOrd": i.get("ord") or "000"}, now)
    it = it[0] if it else {}
    print("=====", i["name"][:34], "| 나라장터 개찰:", it.get("opengDt"), "참가등록마감:", it.get("bidQlfctRgstDt"), "공고일:", it.get("bidNtceDt"))
    files = sorted([(it.get(f"ntceSpecFileNm{k}") or "", it.get(f"ntceSpecDocUrl{k}") or "") for k in range(1, 11)], key=lambda f: 0 if "공고" in f[0] else 1)
    for n, u in files[:6]:
        if not re.search(r"\.(pdf|hwpx?)$", n, re.I):
            continue
        try:
            t = bidbot.doc_text(n, urllib.request.urlopen(urllib.request.Request(u, headers=ua), timeout=20).read())
        except Exception:
            continue
        jl = bidbot.parse_judges(t)
        print("  [" + n[:30] + "]", json.dumps(jl, ensure_ascii=False) if jl else "-")
        t = re.sub(r"\s+", " ", t)
        for m in list(re.finditer(r"심사\s*위원\s*(명단|구성)", t))[:3]:
            print("    >", t[m.start(): m.start() + 1100])
