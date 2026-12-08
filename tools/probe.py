"""설계공모 지침서 일정 문구 확인"""
import sys, os, re, json, datetime, urllib.request
sys.path.insert(0, ".")
import bidbot
K = os.environ.get("G2B_API_KEY", "")
api = bidbot.Api(K, bidbot.CFG["base_urls"], "입찰")
now = datetime.datetime.now(bidbot.KST)
d = json.loads((bidbot.DOCS / "data.json").read_text(encoding="utf-8"))
ua = {"User-Agent": "Mozilla/5.0", "Referer": "https://www.g2b.go.kr/"}
for i in [x for x in d["items"] if x.get("method") == "설계공모"][:6]:
    it = bidbot.per_notice(api, bidbot.OP_LIST, {"bidNtceNo": i["no"], "bidNtceOrd": i.get("ord") or "000"}, now)
    it = it[0] if it else {}
    print("=====", i["name"][:30], {k: it.get(k) for k in ("bidQlfctRgstDt", "bidClseDt", "opengDt", "bidBeginDt")})
    files = [(it.get(f"ntceSpecFileNm{k}") or "", it.get(f"ntceSpecDocUrl{k}") or "") for k in range(1, 11)]
    for n, u in files:
        if not re.search(r"\.(pdf|hwpx?)$", n, re.I):
            continue
        try:
            t = bidbot.doc_text(n, urllib.request.urlopen(urllib.request.Request(u, headers=ua), timeout=20).read())
        except Exception as e:
            continue
        t = re.sub(r"[ \t]+", " ", t)
        for kw in ("참가등록", "참가 등록", "작품접수", "작품 접수", "작품제출", "심사", "발표"):
            for m in list(re.finditer(kw, t))[:2]:
                print("  ", n[:20], kw, "→", repr(t[m.start(): m.start() + 120]))
        break
