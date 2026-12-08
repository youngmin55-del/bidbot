"""세움터 건축설계공모 목록 API 찾기 (개발용)"""
import re, json, urllib.request, http.cookiejar
OP = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
ua = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/130 Safari/537.36"}
B = "https://www.eais.go.kr"
def get(u, data=None, h=None):
    r = urllib.request.Request(u, data=data, headers={**ua, **(h or {})})
    with OP.open(r, timeout=25) as x:
        return x.read().decode("utf-8", "ignore")
get(B + "/moct/awp/aia01/AWPAIA01L01")
rt = get(B + "/_nuxt/a98832c.js")
# chunk id -> name, and id -> hash
names = dict(re.findall(r'(\d+):"(pages/[^"]*aia01[^"]*)"', rt))
print("names", names)
m = re.search(r'return\s+\w+\.p\+""\+(.{0,400})', rt)
print("path expr", m.group(0)[:500] if m else None)
hashes = {}
for blob in re.findall(r'\{(?:\d+:"[0-9a-f]{7}",?){20,}\}', rt):
    hashes.update(dict(re.findall(r'(\d+):"([0-9a-f]{7})"', blob)))
print("hash count", len(hashes))
for cid, nm in names.items():
    if not re.search(r"L0\d|V0\d", nm): continue
    h = hashes.get(cid)
    if not h: print("nohash", cid, nm); continue
    try:
        js = get(f"{B}/_nuxt/{h}.js")
    except Exception as e:
        print("ERR", nm, e); continue
    eps = sorted(set(re.findall(r'["\'](/(?:awp|moct)[A-Za-z0-9_/\.\-]{3,80})["\']', js)))
    print("==", nm, h, len(js), eps)
    for e in eps:
        if re.search(r"/awp/AWPAI", e):
            i = js.find(e); print("   ctx", js[max(0, i - 700): i + 500].replace("\n", " "))
