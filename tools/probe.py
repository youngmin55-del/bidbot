"""세움터 건축설계공모 화면 구조 확인 (개발용)"""
import re, urllib.request, ssl, http.cookiejar
OP = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
ua = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/130 Safari/537.36"}
def get(u, data=None, h=None):
    r = urllib.request.Request(u, data=data, headers={**ua, **(h or {})})
    with OP.open(r, timeout=25) as x:
        return x.status, x.read()
for u in ["https://www.eais.go.kr/moct/awp/aia01/AWPAIA01L01", "https://www.eais.go.kr/"]:
    try:
        st, b = get(u); t = b.decode("utf-8", "ignore")
        print("==", u, st, len(t)); print(t[:3000])
        srcs = re.findall(r'src="([^"]+\.js[^"]*)"', t); print("JS", srcs)
        for s in srcs:
            su = s if s.startswith("http") else "https://www.eais.go.kr" + (s if s.startswith("/") else "/" + s)
            try:
                _, jb = get(su); jt = jb.decode("utf-8", "ignore")
                hits = sorted(set(re.findall(r'["\'](/(?:awp|bci|cba|moct|api)[A-Za-z0-9_/\.\-]{3,80})["\']', jt)))
                print("  ", su, len(jt), [h for h in hits if re.search(r"awp|AWP|AIA|aia", h, re.I)][:80])
                for m in re.finditer(r"AWPAIA01[A-Z0-9]*", jt):
                    print("    ctx", jt[max(0, m.start()-300): m.start()+300].replace("\n", " ")[:600]); break
            except Exception as e:
                print("  JSERR", su, e)
    except Exception as e:
        print("ERR", u, e)
