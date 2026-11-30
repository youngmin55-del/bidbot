"""수집기 점검용 — 공고 첨부(공고문·과업지시서) 내려받아 글자 추출 시험"""
import sys, os, re, io, zipfile, subprocess, urllib.request, json
sys.path.insert(0, ".")
import bidbot
def text_of(name, data):
    n = name.lower()
    if n.endswith(".pdf"):
        p = subprocess.run(["pdftotext", "-layout", "-", "-"], input=data, capture_output=True)
        return p.stdout.decode("utf-8", "replace")
    if n.endswith(".hwpx"):
        z = zipfile.ZipFile(io.BytesIO(data))
        return " ".join(re.sub(r"<[^>]+>", " ", z.read(f).decode("utf-8", "replace")) for f in z.namelist() if f.startswith("Contents/section"))
    if n.endswith(".hwp"):
        open("/tmp/x.hwp", "wb").write(data)
        p = subprocess.run(["hwp5txt", "/tmp/x.hwp"], capture_output=True)
        return p.stdout.decode("utf-8", "replace") or p.stderr.decode()[:200]
    return ""
import http.cookiejar, datetime
K = os.environ.get("G2B_API_KEY", "")
api = bidbot.Api(K, bidbot.CFG["base_urls"], "입찰")
op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
H = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/130 Safari/537.36", "Referer": "https://www.g2b.go.kr/"}
try:
    op.open(urllib.request.Request("https://www.g2b.go.kr/", headers=H), timeout=30).read()
except Exception as e:
    print("main ERR", e)
for no in ["R26BK01848708", "R26BK01856142"]:
    it = bidbot.per_notice(api, bidbot.OP_LIST, {"bidNtceNo": no, "bidNtceOrd": "000"}, datetime.datetime.now(bidbot.KST))
    it = it[0] if it else {}
    for i in range(1, 6):
        u, fn = it.get(f"ntceSpecDocUrl{i}"), it.get(f"ntceSpecFileNm{i}")
        if not u:
            continue
        for how in ("plain", "cookie"):
            try:
                r = (urllib.request.urlopen if how == "plain" else op.open)(urllib.request.Request(u, headers=H), timeout=40)
                data = r.read()
                t = text_of(fn, data)
                hits = {w: t.count(w) for w in ["건축사", "부산", "지역제한", "참가자격"]}
                print(no, i, how, fn, len(data), hits, re.sub(r"\s+", " ", t)[:160])
                break
            except Exception as e:
                print(no, i, how, "ERR", str(e)[:120])
