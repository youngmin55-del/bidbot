"""ntfy 푸시 알림 (아이폰 ntfy 앱에서 소리·배너로 받음)"""
import json
import urllib.request

TOPIC = "dls-bid-7e3b18dda5b5"


def push(message, title="디엘에스건축사사무소 입찰시스템", click="", priority=4):
    data = {"topic": TOPIC, "title": title, "message": message[:3500], "priority": priority, "tags": ["office"]}
    if click:
        data["click"] = click
    req = urllib.request.Request("https://ntfy.sh", data=json.dumps(data, ensure_ascii=False).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.status


def notify(results, meta, page_url, parse_dt, now):
    try:
        import kakao
        head = kakao.messages(results, meta, page_url, parse_dt, now)[0]["text"]
        lines = [head.replace("[디엘에스건축사사무소 입찰시스템] ", "")]
        new = [r for r in results if r.get("new") and r.get("method") != "설계공모"]
        for r in new[:8]:
            p = (r.get("prices") or {}).get("recommend")
            won = f" · 추천 {int(p['price']):,}원" if p and p.get("price") else ""
            lines.append(f"• {r['name'][:40]} ({(r.get('demand') or r.get('org') or '')[:14]}){won}")
        if len(new) > 8:
            lines.append(f"외 {len(new) - 8}건")
        day = (now.date().fromordinal(now.date().toordinal() - 1)).isoformat()
        outs = [o for o in meta.get("_outcomes", []) if str(o.get("open") or o.get("date") or "")[:10] >= day]
        if outs:
            lines.append("")
            lines.append(f"[어제·오늘 개찰 결과 {len(outs)}건]")
            for o in outs[:6]:
                lines.append(f"• {o['name'][:30]} 낙찰 {int(o['amt']):,}원(사정률 {o['rate']}%) → {o['verdict']}")
        comp = [r for r in results if r.get("method") == "설계공모"]
        if comp:
            def nxt(r):
                ds = [parse_dt(str(v)) for v in list((r.get("dates") or {}).values()) + [r.get("reg_close"), r.get("close"), r.get("open")] if v]
                ds = [d for d in ds if d and d > now]
                return min(ds) if ds else None
            new_c = [r for r in comp if r.get("new")]
            due = [r for r in comp if nxt(r) and (nxt(r) - now).days < 3]
            lines.append("")
            lines.append(f"[설계공모] 진행 {len(comp)}건 · 신규 {len(new_c)}건 · 3일 내 일정 {len(due)}건")
            for r in (new_c + [d for d in due if d not in new_c])[:6]:
                d = nxt(r)
                lines.append(f"• {r['name'][:34]}" + (f" (다음 일정 {d.month}/{d.day} {d:%H:%M})" if d else ""))
            lines.append("설계공모 화면: " + page_url.rstrip("/") + "/compe.html")
        push("\n".join(lines), click=page_url)
        print("ntfy 알림 전송 완료")
    except Exception as e:
        print(f"::warning::ntfy 알림 실패 - {e}")
