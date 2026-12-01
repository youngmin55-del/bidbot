"""한전 접속 경로 점검 (해외 서버에서 어떤 주소가 열리는지)"""
import urllib.request, ssl, time
ctx = ssl.create_default_context(); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE
for u in ["https://bigdata.kepco.co.kr/", "https://bigdata.kepco.co.kr/openapi/v1/powerUsage/contractType.do",
          "https://srm.kepco.net/index.do", "http://srm.kepco.net/index.do", "https://home.kepco.co.kr/kepco/main.do",
          "https://www.kepco.co.kr/", "https://cyber.kepco.co.kr/"]:
    t = time.time()
    try:
        r = urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"}), timeout=25, context=ctx)
        b = r.read()[:200]
        print("OK ", r.status, round(time.time() - t, 1), u, b[:120])
    except Exception as e:
        print("ERR", round(time.time() - t, 1), u, type(e).__name__, str(e)[:100])
