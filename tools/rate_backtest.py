"""추천 사정률 방식별 낙찰률 백테스트 (docs/stats.json만 사용, API 호출 없음)
과거 공고마다 a=예정가격 사정률, xw=낙찰자의 기초대비 사정률.  내가 x로 썼다면 a ≤ x < xw 일 때 1순위.
앞 절반 날짜는 학습만, 뒤 절반 날짜는 그 전날까지의 데이터로 고른 x로 평가.
실행: python tools/rate_backtest.py"""
import sys, json, math
sys.path.insert(0, ".")
import bidbot

recs = list(bidbot.load_stats()["records"].values())
rows = sorted([dict(r, xw=bidbot.winner_x(r)) for r in recs if bidbot.winner_x(r)], key=lambda r: r["date"])
dates = sorted({r["date"] for r in rows})
test = [r for r in rows if r["date"] >= dates[len(dates) // 2]]
GRID = [i / 100 for i in range(9850, 10151)]


def peak(rs):
    return max(GRID, key=lambda x: sum(math.exp(-((x - r["rate"]) / 0.15) ** 2 / 2) for r in rs))


def tiered(fn, need):
    def pick(train, r):
        for f in (lambda t: t.get("org") == r.get("org") and r.get("org"),
                  lambda t: bidbot.agency_group(t.get("org") or "") == bidbot.agency_group(r.get("org") or "")):
            sub = [t for t in train if f(t)]
            if len(sub) >= need:
                return fn(sub)
        return fn(train)
    return pick


methods = {
    "고정 99.84%": lambda tr, r: 99.84,
    "고정 100.5%": lambda tr, r: 100.5,
    "기관 최빈 사정률(발주처 낙찰분석식)": tiered(peak, 5),
    "기관→그룹 최다낙찰 사정률(현재 앱)": tiered(lambda s: bidbot.best_rate(s, need=1)[0], 15),
}
print(f"전체 {len(rows)}건, 평가 {len(test)}건 ({test[0]['date']}~{test[-1]['date']})")
for name, pick in methods.items():
    cache, w = {}, 0
    for r in test:
        k = (r["date"], r.get("org"))
        if k not in cache:
            cache[k] = pick([t for t in rows if t["date"] < r["date"]], r)
        w += r["rate"] <= cache[k] < r["xw"]
    print(f"  {name:34s} 1순위 {w}건 ({w / len(test) * 100:.2f}%)")
