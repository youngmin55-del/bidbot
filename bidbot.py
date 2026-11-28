#!/usr/bin/env python3
"""
나라장터 용역 입찰공고 수집기 (부산 건축사용)

- 공공데이터포털 '조달청_나라장터 입찰공고정보서비스' API 사용
- 건축설계 / 감리 / 학술연구 용역 중 부산 업체가 참가할 수 있는 공고만 골라
  docs/index.html (휴대폰용 목록 페이지)과 docs/data.json 으로 저장
- 기초금액이 공개된 공고는 낙찰하한율 기준 투찰금액을 계산
- TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID 가 있으면 신규 공고를 텔레그램으로 알림

실행:  G2B_API_KEY=발급받은키 python bidbot.py
테스트: python bidbot.py --mock
"""
import json
import math
import re
import xml.etree.ElementTree as ET
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

KST = timezone(timedelta(hours=9))
ROOT = Path(__file__).resolve().parent
DOCS = ROOT / "docs"
CFG = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))

OP_LIST = "getBidPblancListInfoServc"
OP_BSIS = "getBidPblancListInfoServcBsisAmount"
OP_RGN = "getBidPblancListInfoPrtcptPsblRgn"
OP_LCNS = "getBidPblancListInfoLicenseLimit"


# ───────────────────────── API ─────────────────────────
class Api:
    def __init__(self, key):
        self.key = key
        self.base = None
        self.calls = 0

    def _get(self, base, op, params):
        q = {"serviceKey": self.key, "type": "json", **params}
        url = f"{base}/{op}?" + urllib.parse.urlencode(q)
        where = f"{base}/{op}"
        req = urllib.request.Request(url, headers={"User-Agent": "g2b-bidbot/1.0"})
        for attempt in range(3):
            try:
                with urllib.request.urlopen(req, timeout=30) as r:
                    raw = r.read().decode("utf-8", "replace")
                self.calls += 1
                break
            except urllib.error.HTTPError as e:  # 서버가 보낸 거절 사유를 그대로 남김
                body = e.read().decode("utf-8", "replace").strip().replace("\n", " ")
                if e.code in (401, 403) or attempt == 2:
                    raise RuntimeError(f"HTTP {e.code} {e.reason} | {where} | {body[:200] or '(본문 없음)'}")
                time.sleep(2 + attempt * 3)
            except Exception as e:  # 일시 장애는 재시도
                if attempt == 2:
                    raise RuntimeError(f"{type(e).__name__}: {e} | {where}")
                time.sleep(2 + attempt * 3)
        if raw.lstrip().startswith("<"):
            raise RuntimeError(f"API 오류 응답(XML): {raw[:300]}")
        data = json.loads(raw)
        for k, v in data.items():  # 나라장터식 오류 응답 {"...ResponseError": {"header": {...}}}
            if "Error" in k and isinstance(v, dict):
                h = v.get("header", {})
                raise RuntimeError(f"조달청 오류 {h.get('resultCode')}: {h.get('resultMsg')} | {where}")
        resp = data.get("response", data)
        head = resp.get("header", {})
        if head.get("resultCode") not in (None, "00", "0"):
            raise RuntimeError(f"API 오류 {head.get('resultCode')}: {head.get('resultMsg')}")
        body = resp.get("body", {}) or {}
        items = body.get("items") or []
        if isinstance(items, dict):
            items = items.get("item") or []
        if isinstance(items, dict):
            items = [items]
        return items, int(body.get("totalCount") or 0)

    def get(self, op, params):
        """주소(…Service / …Service02) × 기능명(…02 / 예전 이름) 조합을 차례로 시도하고, 성공한 조합을 기억"""
        combos = [self.base] if self.base else [
            (b, suf) for suf in ("02", "") for b in CFG["base_urls"]]
        errors = []
        for b, suf in combos:
            try:
                res = self._get(b, op + suf, params)
                if not self.base:
                    print(f"API 연결 성공: {b}/{op + suf}")
                self.base = (b, suf)
                return res
            except Exception as e:
                errors.append(str(e))
        raise RuntimeError(" // ".join(errors))

    def get_all(self, op, params, rows=100, max_pages=60):
        out, page = [], 1
        while page <= max_pages:
            items, total = self.get(op, {**params, "pageNo": page, "numOfRows": rows})
            out.extend(items)
            if page * rows >= total or not items:
                break
            page += 1
        return out


class MockApi:
    """tests/mock.json 의 가짜 데이터로 동작 확인"""
    def __init__(self):
        self.d = json.loads((ROOT / "tests" / "mock.json").read_text(encoding="utf-8"))
        self.calls = 0

    def get_all(self, op, params, **_):
        self.calls += 1
        if op == OP_LIST:
            return self.d["list"]
        no = params.get("bidNtceNo")
        return [x for x in self.d[op] if x.get("bidNtceNo") == no]


# ───────────────────────── 판정 로직 ─────────────────────────
def num(v):
    try:
        return float(str(v).replace(",", "")) if v not in (None, "") else None
    except ValueError:
        return None


def classify(name):
    for cat, kws in CFG["categories"].items():
        if cat == "설계":
            continue
        if any(k in name for k in kws):
            return cat
    if any(k in name for k in CFG["categories"]["설계"]):
        return "설계"
    return None


def excluded(name):
    return any(k in name for k in CFG["exclude_keywords"])


def lower_limit(item, presmpt):
    r = num(item.get("sucsfbidLwltRate"))
    if r and 50 < r < 100:
        return r, "공고"
    p = presmpt or 0
    for row in CFG["lower_limit_table"]:
        if row["max_presmpt"] is None or p < row["max_presmpt"]:
            return row["rate"], "기준표"
    return None, None


def method_of(item):
    txt = " ".join(str(item.get(k, "")) for k in
                   ("cntrctCnclsMthdNm", "sucsfbidMthdNm", "bidMethdNm"))
    if "설계공모" in txt or "공모" in item.get("bidNtceNm", ""):
        return "설계공모", False
    if "협상" in txt:
        return "협상에 의한 계약", False
    if "수의" in txt:
        return "수의(견적)", True
    if "적격" in txt:
        return "적격심사", True
    if "최저" in txt:
        return "최저가", True
    return (txt.strip() or "확인필요"), True


def bid_prices(bsis, lower, rng):
    """기초금액 × 사정률 × 낙찰하한율 → 투찰금액(원 미만 절상)"""
    if not bsis or not lower:
        return None
    lo, hi = rng
    f = lambda rate: math.ceil(bsis * rate / 100 * lower / 100)
    return {
        "targets": [{"rate": r, "price": f(r)} for r in CFG["target_rates"]],
        "range_low": {"rate": 100 + lo, "price": f(100 + lo)},
        "range_high": {"rate": 100 + hi, "price": f(100 + hi)},
    }


def agency_group(*names):
    """수요기관을 먼저 보고, 없으면 공고기관으로 판단"""
    for text in [n for n in names if n]:
        for g in CFG["agency_groups"]:
            if any(k in text for k in g["keywords"]):
                return g["name"]
        if re.search(r"(시|군|구)(\s|$)", text):
            return "지자체·교육청"
    return "기타"


def is_linked(item):
    """자체전자조달시스템(한전·국방·공기업 등)에서 나라장터로 연계된 공고인지"""
    return "연계" in str(item.get("rgstTyNm", "")) or "자체" in str(item.get("rgstTyNm", ""))


def region_ok(api, item):
    """참가가능지역이 없으면 전국, 있으면 부산 포함 여부"""
    names = []
    inline = item.get("prtcptLmtRgnNm") or ""
    if inline:
        names = [s.strip() for s in inline.replace("/", ",").split(",") if s.strip()]
    else:
        rows = api.get_all(OP_RGN, {"inqryDiv": 2, "bidNtceNo": item["bidNtceNo"],
                                    "bidNtceOrd": item.get("bidNtceOrd", "000")}, rows=100, max_pages=1)
        names = [r.get("prtcptPsblRgnNm", "") for r in rows if r.get("prtcptPsblRgnNm")]
    if not names:
        return True, ("확인필요(자체조달)" if is_linked(item) else "전국")
    ok = any(CFG["region"] in n for n in names)
    return ok, ", ".join(sorted(set(names)))


def license_info(api, item):
    rows = api.get_all(OP_LCNS, {"inqryDiv": 2, "bidNtceNo": item["bidNtceNo"],
                                 "bidNtceOrd": item.get("bidNtceOrd", "000")}, rows=100, max_pages=1)
    names = []
    for r in rows:
        for k in ("lcnsLmtNm", "permsnIndstrytyList"):
            if r.get(k):
                names.append(str(r[k]))
    return " / ".join(dict.fromkeys(names))


def bsis_info(api, item, now):
    rows = api.get_all(OP_BSIS, {
        "inqryDiv": 2, "bidNtceNo": item["bidNtceNo"],
        "inqryBgnDt": (now - timedelta(days=6)).strftime("%Y%m%d0000"),
        "inqryEndDt": now.strftime("%Y%m%d2359"),
    }, rows=10, max_pages=1)
    if not rows:
        return None, CFG["default_price_range"]
    r = rows[-1]
    lo, hi = num(r.get("rsrvtnPrceRngBgnRate")), num(r.get("rsrvtnPrceRngEndRate"))
    rng = [lo if lo is not None else CFG["default_price_range"][0],
           hi if hi is not None else CFG["default_price_range"][1]]
    return num(r.get("bsisAmt")), rng


def parse_dt(s):
    s = (s or "").strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y%m%d%H%M", "%Y/%m/%d %H:%M"):
        try:
            return datetime.strptime(s, fmt).replace(tzinfo=KST)
        except ValueError:
            pass
    return None


# ───────────────────────── 메인 ─────────────────────────
def collect(api, now):
    days = min(int(CFG["lookback_days"]), 7)  # API 조회기간 최대 7일
    raw = api.get_all(OP_LIST, {
        "inqryDiv": 1,
        "inqryBgnDt": (now - timedelta(days=days)).strftime("%Y%m%d0000"),
        "inqryEndDt": now.strftime("%Y%m%d%H%M"),
    })
    # 같은 공고번호는 최신 차수만
    latest = {}
    for it in raw:
        no = it.get("bidNtceNo")
        if not no:
            continue
        if no not in latest or str(it.get("bidNtceOrd", "")) > str(latest[no].get("bidNtceOrd", "")):
            latest[no] = it

    results = []
    for it in latest.values():
        name = it.get("bidNtceNm", "")
        if "취소" in str(it.get("ntceKindNm", "")):
            continue
        cat = classify(name)
        if not cat or excluded(name):
            continue
        close = parse_dt(it.get("bidClseDt"))
        if close and close < now:
            continue
        ok, rgn = region_ok(api, it)
        if not ok:
            continue
        lic = license_info(api, it)
        if lic and CFG["require_architect_license_when_listed"] and \
                not any(k in lic for k in CFG["license_keywords"]):
            continue
        presmpt = num(it.get("presmptPrce"))
        budget = num(it.get("asignBdgtAmt"))
        lower, lower_src = lower_limit(it, presmpt)
        method, price_based = method_of(it)
        bsis, rng = bsis_info(api, it, now)
        est = False
        if not bsis and (budget or presmpt):  # 기초금액 미공개 → 추정
            bsis, est = (budget or presmpt * 1.1), True
        linked = is_linked(it)
        results.append({
            "no": it["bidNtceNo"], "ord": it.get("bidNtceOrd", ""),
            "name": name, "cat": cat,
            "group": agency_group(it.get("dminsttNm", ""), it.get("ntceInsttNm", "")),
            "source": "자체조달 연계" if linked else "나라장터",
            "org": it.get("ntceInsttNm", ""), "demand": it.get("dminsttNm", ""),
            "posted": it.get("bidNtceDt", ""), "close": it.get("bidClseDt", ""),
            "open": it.get("opengDt", ""),
            "presmpt": presmpt, "budget": budget, "bsis": bsis, "bsis_est": est,
            "range": rng, "lower": lower, "lower_src": lower_src,
            "method": method, "price_based": price_based,
            "prices": bid_prices(bsis, lower, rng) if price_based else None,
            "region": rgn,
            "license": lic or ("자체조달 공고문 확인" if linked else "제한없음(공고문 확인)"),
            "url": it.get("bidNtceDtlUrl") or it.get("bidNtceUrl") or
                   f"https://www.g2b.go.kr/link/PNPE027_01/single/?bidPbancNo={it['bidNtceNo']}&bidPbancOrd={it.get('bidNtceOrd','000')}",
        })
    results.sort(key=lambda x: x["close"] or "9")
    return results, len(raw)


def http_items(url, params):
    """공공데이터포털 API 공통: JSON/XML 둘 다 받아 item 목록으로"""
    q = urllib.parse.urlencode(params)
    with urllib.request.urlopen(f"{url}{'&' if '?' in url else '?'}{q}", timeout=30) as r:
        raw = r.read().decode("utf-8", "replace")
    if raw.lstrip().startswith("<"):
        root = ET.fromstring(raw)
        code = root.findtext(".//resultCode")
        if code not in (None, "00", "0", "200"):
            raise RuntimeError(f"{code}: {root.findtext('.//resultMsg') or root.findtext('.//returnAuthMsg')}")
        return [{c.tag: (c.text or "").strip() for c in it} for it in root.iter("item")]
    data = json.loads(raw)
    body = data.get("response", data).get("body", {}) or {}
    items = body.get("items") or []
    if isinstance(items, dict):
        items = items.get("item") or []
    return [items] if isinstance(items, dict) else items


def collect_extra(key, now, seen_nos):
    out = []
    for src in CFG.get("extra_sources", []):
        if not src.get("enabled") or not src.get("url"):
            continue
        f = src["fields"]
        params = {"serviceKey": key, **src.get("params", {})}
        dp = src.get("date_params", {})
        fmt = dp.get("format", "%Y%m%d")
        if dp.get("start"):
            params[dp["start"]] = (now - timedelta(days=min(int(CFG["lookback_days"]), 7))).strftime(fmt)
        if dp.get("end"):
            params[dp["end"]] = now.strftime(fmt)
        try:
            rows = http_items(src["url"], params)
        except Exception as e:
            print(f"[{src['name']}] 수집 실패: {e}")
            continue
        g = lambda r, k: str(r.get(f.get(k) or "", "") or "").strip()
        n = 0
        for r in rows:
            no, name = g(r, "no"), g(r, "name")
            if not no or not name or no in seen_nos:
                continue
            cat = classify(name)
            if not cat or excluded(name):
                continue
            close = parse_dt(g(r, "close"))
            if close and close < now:
                continue
            rgn = g(r, "region")
            if rgn and CFG["region"] not in rgn and "전국" not in rgn:
                continue
            presmpt, bsis = num(g(r, "presmpt")), num(g(r, "bsis"))
            est = False
            if not bsis and presmpt:
                bsis, est = presmpt * 1.1, True
            lower, lower_src = lower_limit({}, presmpt)
            method, price_based = method_of({"cntrctCnclsMthdNm": g(r, "method"), "bidNtceNm": name})
            rng = CFG["default_price_range"]
            out.append({
                "no": no, "ord": "", "name": name, "cat": cat,
                "group": src.get("group") or agency_group(g(r, "org")), "source": src["name"],
                "org": g(r, "org"), "demand": "", "posted": g(r, "posted"),
                "close": g(r, "close"), "open": g(r, "open"),
                "presmpt": presmpt, "budget": None, "bsis": bsis, "bsis_est": est,
                "range": rng, "lower": lower, "lower_src": lower_src,
                "method": method, "price_based": price_based,
                "prices": bid_prices(bsis, lower, rng) if price_based else None,
                "region": rgn or "확인필요", "license": "공고문 확인",
                "url": g(r, "url") or src.get("detail_url", ""),
            })
            seen_nos.add(no)
            n += 1
        print(f"[{src['name']}] {len(rows)}건 중 {n}건 추가")
    return out


def probe(url):
    key = os.environ.get("G2B_API_KEY", "")
    rows = http_items(url, {"serviceKey": key, "numOfRows": 3, "pageNo": 1})
    print(f"{len(rows)}건 수신. 첫 항목의 필드:")
    for k, v in (rows[0] if rows else {}).items():
        print(f"  {k:28s} {str(v)[:60]}")


def merge_history(results, today):
    path = DOCS / "data.json"
    seen = {}
    if path.exists():
        try:
            seen = json.loads(path.read_text(encoding="utf-8")).get("seen", {})
        except Exception:
            seen = {}
    for r in results:
        r["first_seen"] = seen.get(r["no"], today)
        r["new"] = r["first_seen"] == today
        seen[r["no"]] = r["first_seen"]
    # 60일 지난 기록 정리
    cut = (datetime.strptime(today, "%Y-%m-%d") - timedelta(days=60)).strftime("%Y-%m-%d")
    return {k: v for k, v in seen.items() if v >= cut}


def won(v):
    return f"{int(round(v)):,}원" if v else "-"


def telegram(results, page_url, error=None):
    tok, chat = os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
    if not tok or not chat:
        return
    new = [r for r in results if r["new"]]
    lines = [f"📋 오늘의 부산 건축 용역 공고: 신규 {len(new)}건 / 진행중 {len(results)}건"]
    if error:
        lines = [f"⚠️ 오늘 공고 수집 실패: {error[:300]}"]
    for r in new[:15]:
        p = ""
        if r["prices"]:
            mid = r["prices"]["targets"][len(r["prices"]["targets"]) // 2]
            p = f"\n   투찰 {won(mid['price'])}" + (" (추정)" if r["bsis_est"] else "")
        lines.append(f"• [{r['cat']}·{r['group']}] {r['name']}\n   {r['demand'] or r['org']} · 마감 {r['close'][:16]}{p}")
    if page_url:
        lines.append(f"\n전체 보기: {page_url}")
    data = urllib.parse.urlencode({"chat_id": chat, "text": "\n".join(lines)[:4000]}).encode()
    try:
        urllib.request.urlopen(f"https://api.telegram.org/bot{tok}/sendMessage", data=data, timeout=20)
    except Exception as e:
        print("텔레그램 전송 실패:", e)


def explain(msg):
    """API 오류를 사람이 읽을 수 있는 안내로"""
    hints = []
    if "SERVICE_KEY_IS_NOT_REGISTERED" in msg or "등록되지 않은" in msg or "NOT_REGISTERED" in msg:
        hints.append("인증키가 아직 활성화되지 않았거나 이 API(입찰공고정보서비스)에 활용신청이 안 된 키입니다. 1~2시간 뒤 다시 실행하세요.")
    elif "SERVICE_ACCESS_DENIED" in msg or "PERMISSION_DENIED" in msg:
        hints.append("이 API에 대한 활용신청 승인 상태를 공공데이터포털 마이페이지에서 확인하세요.")
    elif "403" in msg and "(본문 없음)" in msg:
        hints.append("조달청 서버가 해외(GitHub) 접속을 막았을 가능성이 큽니다. 윈도우 PC에서 실행하는 방식으로 바꿔야 할 수 있습니다.")
    elif "401" in msg or "403" in msg:
        hints.append("인증키 값을 확인하세요. Secrets에는 '일반 인증키(Decoding)'를 넣어야 합니다.")
    return (" ".join(hints) + " [원문] " + msg)[:900]


def previous_items(now):
    """수집 실패 시 직전 목록을 유지(마감 지난 공고 제외)"""
    try:
        old = json.loads((DOCS / "data.json").read_text(encoding="utf-8")).get("items", [])
    except Exception:
        return []
    return [r for r in old if not parse_dt(r.get("close")) or parse_dt(r.get("close")) >= now]


def main():
    if "--probe" in sys.argv:
        return probe(sys.argv[sys.argv.index("--probe") + 1])
    mock = "--mock" in sys.argv
    now = datetime.now(KST)
    today = now.strftime("%Y-%m-%d")
    if mock:
        api = MockApi()
    else:
        key = os.environ.get("G2B_API_KEY")
        if not key:
            sys.exit("G2B_API_KEY 환경변수(공공데이터포털 인증키)가 필요합니다.")
        api = Api(key)

    error = None
    try:
        results, scanned = collect(api, now)
        if not mock:
            results += collect_extra(api.key, now, {r["no"] for r in results})
            results.sort(key=lambda x: x["close"] or "9")
    except Exception as e:
        error = explain(str(e))
        print("::error::수집 실패 - " + error)
        results, scanned = previous_items(now), 0
    seen = merge_history(results, today)
    meta = {"updated": now.strftime("%Y-%m-%d %H:%M"), "scanned": scanned,
            "count": len(results), "new": sum(r["new"] for r in results),
            "region": CFG["region"], "calls": api.calls, "error": error,
            "groups": {g: sum(1 for r in results if r["group"] == g)
                       for g in [x["name"] for x in CFG["agency_groups"]] + ["기타"]}}
    DOCS.mkdir(exist_ok=True)
    (DOCS / "data.json").write_text(json.dumps({"meta": meta, "items": results, "seen": seen},
                                               ensure_ascii=False, indent=1), encoding="utf-8")
    tpl = (ROOT / "template.html").read_text(encoding="utf-8")
    html = tpl.replace("/*__DATA__*/null", json.dumps({"meta": meta, "items": results}, ensure_ascii=False))
    (DOCS / "index.html").write_text(html, encoding="utf-8")
    print(f"전체 {scanned}건 중 대상 {len(results)}건 (신규 {meta['new']}건), API 호출 {api.calls}회")
    if not mock:
        telegram(results, os.environ.get("PAGE_URL", ""), error)


if __name__ == "__main__":
    main()
