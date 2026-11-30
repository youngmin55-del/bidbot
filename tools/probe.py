"""수집기 점검용 — 코레일 '개찰' 묶음 원본 필드 확인"""
import json, urllib.request, urllib.parse
body = urllib.parse.urlencode({"p": json.dumps([{"value_string": "부산", "name": "I_DESCRIPTION"}], ensure_ascii=False),
                               "fn": json.dumps({"ZFUNCNM": "ZMME_EBID_MAIN_0002"})}).encode()
req = urllib.request.Request("https://ebid.korail.com/comnRfc.do", data=body, headers={"Content-Type": "application/x-www-form-urlencoded; charset=UTF-8", "X-Requested-With": "XMLHttpRequest", "User-Agent": "Mozilla/5.0", "Referer": "https://ebid.korail.com/main.do"})
data = json.loads(json.loads(urllib.request.urlopen(req, timeout=30).read().decode())["data"])
for p in data.get("itab", []):
    print("PART", p.get("name"), type(p.get("value")).__name__, len(p.get("value") or []))
    if isinstance(p.get("value"), list):
        for it in p["value"]:
            if any(w in it.get("description", "") for w in ["신항 기관사", "체력단련장", "어린이집 실외"]):
                print(json.dumps(it, ensure_ascii=False))
