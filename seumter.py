"""세움터 건축설계공모(지난 공모 포함) 수집 → docs/compe/archive.json
- 목록: /awp/AWPAIA01R02 (진행 상태별), 심사위원: R04, 당선·입상작: R05
- 처음 한 번은 오래 걸리므로 시간 제한(SEUMTER_MINUTES) 안에서 이어받기로 채움
"""
import json, os, re, sys, time, http.cookiejar, urllib.request, urllib.error
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

B = "https://www.eais.go.kr"
OUT = Path(__file__).parent / "docs" / "compe" / "archive.json"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/130 Safari/537.36", "Accept-Language": "ko-KR,ko;q=0.9",
      "Accept": "application/json, text/plain, */*", "Referer": B + "/moct/awp/aia01/AWPAIA01L01", "Origin": B, "UntClsfCd": "1000"}
SIDO = {"11": "서울", "26": "부산", "27": "대구", "28": "인천", "29": "광주", "30": "대전", "31": "울산", "36": "세종", "41": "경기",
        "42": "강원", "51": "강원", "43": "충북", "44": "충남", "45": "전북", "52": "전북", "46": "전남", "47": "경북", "48": "경남", "50": "제주"}
STATES = {"progRegist": "참가등록중", "progReceipt": "작품접수중", "finJudgeUnregist": "심사완료(결과 미등록)", "finJudgeRegist": "심사완료"}
DEADLINE = time.time() + float(os.environ.get("SEUMTER_MINUTES", "40")) * 60

CJ = http.cookiejar.CookieJar()
OP = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CJ))


def call(path, body=None, tries=3):
    for k in range(tries):
        try:
            data = json.dumps(body).encode() if body is not None else None
            h = dict(UA)
            if data:
                h["Content-Type"] = "application/json;charset=UTF-8"
            with OP.open(urllib.request.Request(B + path, data=data, headers=h), timeout=40) as r:
                return json.loads(r.read().decode("utf-8", "ignore"))
        except Exception as e:
            if k == tries - 1:
                print("  실패", path, e)
            time.sleep(2 + 3 * k)
    return None


def d8(s):
    s = re.sub(r"\D", "", str(s or ""))
    return f"{s[:4]}-{s[4:6]}-{s[6:8]}" if len(s) >= 8 else ""


def won(s):
    try:
        return int(re.sub(r"\D", "", str(s))) or None
    except ValueError:
        return None


def main():
    OP.open(urllib.request.Request(B + "/moct/awp/aia01/AWPAIA01L01", headers={**UA, "Accept": "text/html"}), timeout=30).read()
    codes = call("/awp/AWPAIA01R01?code=PB001") or {}
    mthd = {c["sgrpCd"]: c["cdDesc"] for c in codes.get("codeList", [])}
    old = {}
    if OUT.exists():
        try:
            old = {r["id"]: r for r in json.loads(OUT.read_text(encoding="utf-8"))["items"]}
        except Exception:
            old = {}
    rows = {}
    vo = {"pssrpPblancSidoCd": "", "pssrpPblancMthdCd": "", "pssrpKikTypeCd": "", "pssrpPblancPrposCd": "", "pssrpPblancScale": "",
          "pssrpDsgnAmt": "", "pssrpBildngTypeCd": "", "pssrpPblancRegYear": "", "pssrpPblancType": "all", "condition": "",
          "currentPage": 0, "countPerPage": 200, "searchActiveYn": "", "gubun": ""}
    for st, stnm in STATES.items():
        page, total = 0, None
        while True:
            vo.update({"pssrpProgStatNm": st, "currentPage": page})
            d = call("/awp/AWPAIA01R02", vo)
            L = (d or {}).get("dataList") or []
            if not L:
                break
            total = int(L[0].get("totalCount") or 0)
            for r in L:
                sid = r["pssrpPblancSeqno"]
                sg = str(r.get("pssrpSigunguCd") or "")
                rows[sid] = {
                    "id": sid, "name": (r.get("pssrpPblancNm") or "").strip(), "org": (r.get("pssrpKikNm") or "").strip(),
                    "sido": SIDO.get(sg[:2], ""), "addr": (r.get("pssrpDetlAddr") or "").strip(),
                    "posted": d8(r.get("pssrpPblancDt")), "reg": [d8(r.get("regStrtDt")), d8(r.get("regClosDt"))],
                    "sub": d8(r.get("pssrpSubmtClosDate")), "judge": d8(r.get("pssrpJdgmnStrtDate")), "result": d8(r.get("winPrdctPresnatnDate")),
                    "fee": won(r.get("pssrpDsgnAmt")), "method": mthd.get(str(r.get("pssrpPblancMthdCd") or ""), ""), "state": stnm,
                }
            page += 1
            if page * vo["countPerPage"] >= total or time.time() > DEADLINE:
                break
        print(f"{stnm}: {total}건")
    if not rows:
        print("세움터 목록을 받지 못함 — 기존 자료 유지"); return
    # 심사위원·당선작은 처음 보거나 상태가 바뀐 공모만 다시 받음
    todo = []
    for sid, r in rows.items():
        o = old.get(sid)
        if o and o.get("state") == r["state"] and "judges" in o:
            r["judges"], r["wins"] = o.get("judges"), o.get("wins")
        else:
            todo.append(r)
    todo.sort(key=lambda r: r["posted"], reverse=True)       # 최근 공모부터
    print(f"상세 받을 공모 {len(todo)}건")

    def detail(r):
        if time.time() > DEADLINE:
            return
        j = call("/awp/AWPAIA01R04", {"pssrpPblancSeqno": r["id"]})
        if j is None:
            return
        jl = [[(x.get("pssrpJudgeNm") or "").strip(), (x.get("pssrpJudgeBelngNm") or "").strip(), (x.get("pssrpJudgeGbNm") or "").strip()]
              for x in (j.get("dataList") or []) if x.get("pssrpJudgeNm")]
        w = []
        if r["state"] == "심사완료":
            res = call("/awp/AWPAIA01R05", {"pssrpPblancSeqno": r["id"]})
            if res is None:
                return
            for x in ((res.get("dataMap") or {}).get("pssrpPartcptnList") or []):
                w.append([(x.get("pssrpPartinWnpzNm") or "").strip(), (x.get("pssrpPartinOfficeNm") or x.get("pssrpPartinEntprNm") or "").strip()])
        r["judges"], r["wins"] = jl, w

    with ThreadPoolExecutor(3) as ex:
        list(ex.map(detail, todo))
    for sid, o in old.items():                                 # 세움터 목록에서 빠진 옛 자료는 그대로 둠
        rows.setdefault(sid, o)
    items = sorted(rows.values(), key=lambda r: r["posted"], reverse=True)
    done = sum(1 for r in items if "judges" in r)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({"updated": time.strftime("%Y-%m-%d %H:%M", time.gmtime(time.time() + 9 * 3600)), "items": items},
                              ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"저장 {len(items)}건 (심사위원·당선작까지 받은 것 {done}건), {OUT.stat().st_size // 1024}KB")


if __name__ == "__main__":
    main()
