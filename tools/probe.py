"""수집기 점검용 (GitHub Actions 수동 실행) — 한수원 수집기 실제 동작 확인, 키는 출력하지 않음"""
import sys, datetime
sys.path.insert(0, ".")
import bidbot
now = datetime.datetime.now(bidbot.KST)
saved = dict(bidbot.CFG.get("khnp", {}))
out = bidbot.collect_khnp(now, set(), {})
for o in out:
    print(" -", o["name"], "|", o["demand"], "| 마감", o["close"])
bidbot.CFG["khnp"]["local_words"] = ["고리", "기장", "새울", "한빛", "한울", "월성", "본사", "중앙", "경주"]   # 참고: 지역 제한을 풀면 몇 건인지
print("(참고) 지역 무관 건축 관련:", [o["name"] for o in bidbot.collect_khnp(now, set(), {})][:15])
