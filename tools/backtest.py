"""추천 사정률 검증: 부산 교육청 등 과거 개찰 공고의 '전체 투찰자' 분포로 어떤 사정률이 1순위·상위권에 가장 가까웠는지 계산"""
import sys, os, json, datetime, statistics
sys.path.insert(0, ".")
import bidbot
K = os.environ.get("G2B_API_KEY", "")
now = datetime.datetime.now(bidbot.KST)
api = bidbot.Api(K, bidbot.CFG["rate_stats"]["base_urls"], "낙찰정보", suffixes=("", "02"))
stats = json.loads((bidbot.DOCS / "stats.json").read_text(encoding="utf-8"))["records"]
# 1) 최근 90일 낙찰 목록에서 부산 공고 고르기 (수요기관 이름)
picked = {}
for b, e in bidbot.windows(now, 120, 1):
    page = 1
    while True:
        try:
            items, total = api.get(bidbot.OP_WIN, {"inqryDiv": 1, "inqryBgnDt": b, "inqryEndDt": e, "pageNo": page, "numOfRows": 100})
        except Exception as ex:
            print("WIN ERR", str(ex)[:120]); break
        for r in items:
            org = str(bidbot.first(r, "dminsttNm", "ntceInsttNm"))
            no = r.get("bidNtceNo")
            nm = r.get("bidNtceNm", "")
            if "부산" in org and no in stats and abs(stats[no]["rate"] - 100) > 1e-6 and bidbot.classify(nm) and not bidbot.excluded(nm) \
                    and not any(k in nm for k in bidbot.CFG.get("exclude_always", [])):
                picked[no] = {"org": org, "name": r.get("bidNtceNm", ""), "a": stats[no]["rate"],
                              "lw": bidbot.num(r.get("sucsfbidLwltRate")) or None}
        if page * 100 >= total or not items:
            break
        page += 1
for no in ("R26BK01856142", "R26BK01848708"):
    if no in stats:
        picked[no] = {"org": "부산광역시교육청", "name": no, "a": stats[no]["rate"], "lw": None}
    else:
        print("stats에 없음", no)
print("부산 공고", len(picked), "호출", api.calls)
# 2) 공고별 전체 투찰자 → 각자의 '기초대비 사정률' x_i
rows = []
for no, p in list(picked.items())[:100]:
    items, pg = [], 1
    try:
        while True:
            it, total = api.get("getOpengResultListInfoOpengCompt", {"bidNtceNo": no, "pageNo": pg, "numOfRows": 100})
            items += it
            if pg * 100 >= total or not it or pg >= 8:
                break
            pg += 1
    except Exception as ex:
        continue
    amts = [bidbot.num(i.get("bidprcAmt")) for i in items if bidbot.num(i.get("bidprcAmt"))]
    w = [i for i in items if str(i.get("opengRank")).strip() == "1"]
    if not amts or not w:
        continue
    r1 = bidbot.num(w[0]["bidprcrt"])              # 1순위 예가대비 투찰률
    std = [80.495, 84.245, 86.745, 87.745, 88.0, 89.745, 89.995, 90.0]
    lw = max([c for c in std if c <= r1 + 1e-9] or [87.745])   # 1순위는 하한율 바로 위
    # 1순위 금액 = 예정가격 × r1 → 예정가격 → 기초금액 = 예정가격 / a
    plan = bidbot.num(w[0]["bidprcAmt"]) / (r1 / 100)
    bsis = plan / (p["a"] / 100)
    xs = sorted(a / (bsis * lw / 100) * 100 for a in amts)
    if len(rows) < 4 or no in ("R26BK01856142", "R26BK01848708"):
        xw = bidbot.num(w[0]["bidprcAmt"]) / (bsis * lw / 100) * 100
        print("DBG", no, p["name"][:25], "total", total, "got", len(items), "정상", len(amts), "a", round(p["a"], 4), "lw", lw, "r1", r1, "x1", round(xw, 4), "xs[:3]", [round(v, 3) for v in xs[:3]], "xs[-1]", round(xs[-1], 3))
    rows.append({"no": no, "org": p["org"], "a": p["a"], "lw": lw, "xs": xs, "n": len(xs), "edu": "교육" in p["org"]})
print("투찰자 받은 공고", len(rows), "평균 투찰자", round(statistics.mean(r["n"] for r in rows)) if rows else 0)
def evaluate(x, rs):
    win = top10 = valid = 0; ranks = []
    for r in rs:
        if x < r["a"]:
            continue
        valid += 1
        rank = 1 + sum(1 for xi in r["xs"] if r["a"] <= xi < x)
        ranks.append(rank)
        win += rank == 1; top10 += rank <= 10
    return win, top10, valid, (statistics.median(ranks) if ranks else None)
for label, rs in [("부산 전체", rows), ("부산 교육청", [r for r in rows if r["edu"]])]:
    if not rs: continue
    print(f"\n== {label} {len(rs)}건, 예정가격 사정률 중앙값 {statistics.median(r['a'] for r in rs):.3f}")
    res = []
    for i in range(9850, 10151, 2):
        x = i / 100
        res.append((x,) + evaluate(x, rs))
    for x, w, t, v, m in sorted(res, key=lambda t: (-t[2], -t[1]))[:8]:
        print(f"  x={x:.2f}  1순위 {w}  10위내 {t}  유효 {v}/{len(rs)}  중앙순위 {m}")
    for x in (99.84, 100.48):
        print(f"  (비교) x={x}", evaluate(x, rs))
json.dump(rows, open("/tmp/bt_rows.json", "w"))
