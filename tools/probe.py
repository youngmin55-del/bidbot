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
for no in ["R26BK01848708", "R26BK01856142"]:
    for seq in range(1, 5):
        u = f"https://www.g2b.go.kr/pn/pnp/pnpe/UntyAtchFile/downloadFile.do?bidPbancNo={no}&bidPbancOrd=000&fileType=&fileSeq={seq}&prcmBsneSeCd=03"
        try:
            r = urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"}), timeout=40)
            data = r.read()
            cd = r.headers.get("Content-Disposition", "")
            fn = urllib.parse.unquote(re.search(r"filename\*?=(?:UTF-8'')?\"?([^\";]+)", cd).group(1)) if "filename" in cd else "?"
            t = text_of(fn, data)
            hits = {w: t.count(w) for w in ["건축사", "부산", "지역제한", "건축사사무소", "참가자격"]}
            print(no, seq, fn, len(data), hits, re.sub(r"\s+", " ", t)[:200])
        except Exception as e:
            print(no, seq, "ERR", str(e)[:150])
