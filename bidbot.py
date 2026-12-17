#!/usr/bin/env python3
"""
나라장터 용역 입찰공고 수집기 (부산 건축사용)

- 공공데이터포털 '조달청_나라장터 입찰공고정보서비스'로 공고 수집
  (한전·코레일·국방 등 자체조달시스템 공고도 나라장터 연계분으로 함께 들어옴)
- 건축설계 / 감리 / 학술연구 용역 중 부산 업체가 참가할 수 있는 공고만 골라
  docs/index.html (휴대폰용 목록 페이지)과 docs/data.json 으로 저장
- '조달청_나라장터 낙찰정보서비스'(선택)로 기관별 실제 사정률을 쌓아 추천 사정률 계산
- 투찰금액 = 기초금액 × 사정률 × 낙찰하한율 (원 미만 절상)
- TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID 가 있으면 신규 공고를 텔레그램으로 알림

실행:  G2B_API_KEY=발급받은키 python bidbot.py
테스트: python bidbot.py --mock
"""
import http.cookiejar
import json
import math
import os
import re
import statistics
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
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
OP_PREPAR = "getOpengResultListInfoServcPreparPcDetail"   # 낙찰정보: 용역 복수예비가격 상세
OP_WIN = "getScsbidListSttusServc"                          # 낙찰정보: 용역 낙찰자(낙찰률)
OP_COMPT = "getOpengResultListInfoOpengCompt"               # 낙찰정보: 개찰순위(전체 투찰자)

SAMPLES = {}   # API 응답 견본(필드명 확인용) → docs/api_sample.json
FMT = "%Y%m%d%H%M"


def first(d, *keys):
    """여러 후보 필드명 중 값이 있는 첫 번째"""
    for k in keys:
        v = d.get(k)
        if v not in (None, ""):
            return v
    return ""


# ───────────────────────── API ─────────────────────────
class Api:
    def __init__(self, key, bases, label, suffixes=("02", "")):
        self.key, self.bases, self.label, self.suffixes = key, bases, label, suffixes
        self.base = None        # 성공한 (주소, 기능명 접미사)
        self.calls = 0

    def _get(self, base, op, params):
        q = {"serviceKey": self.key, "type": "json", **params}
        url = f"{base}/{op}?" + urllib.parse.urlencode(q)
        where = f"{base}/{op}"
        req = urllib.request.Request(url, headers={"User-Agent": "g2b-bidbot/1.0"})
        waits = (5, 15, 30)                     # 조달청 서버가 잠깐 느려질 때: 최대 4번, 점점 길게 기다림
        for attempt in range(len(waits) + 1):
            last = attempt == len(waits)
            try:
                with urllib.request.urlopen(req, timeout=40) as r:
                    raw = r.read().decode("utf-8", "replace")
                self.calls += 1
                break
            except urllib.error.HTTPError as e:  # 서버가 보낸 거절 사유를 그대로 남김
                body = e.read().decode("utf-8", "replace").strip().replace("\n", " ")
                if e.code < 500 or last:
                    raise RuntimeError(f"HTTP {e.code} {e.reason} | {where} | {body[:200] or '(본문 없음)'}")
                print(f"[{self.label}] HTTP {e.code} → {waits[attempt]}초 뒤 다시 시도 ({attempt + 2}/{len(waits) + 1})")
                time.sleep(waits[attempt])
            except Exception as e:  # 일시 장애(시간 초과·연결 끊김)는 다시 시도
                if last:
                    raise RuntimeError(f"{type(e).__name__}: {e} | {where}")
                print(f"[{self.label}] {type(e).__name__} → {waits[attempt]}초 뒤 다시 시도 ({attempt + 2}/{len(waits) + 1})")
                time.sleep(waits[attempt])
        if raw.lstrip().startswith("<"):
            raise RuntimeError(f"API 오류 응답(XML): {raw[:300]} | {where}")
        data = json.loads(raw)
        for k, v in data.items():  # 나라장터식 오류 응답 {"...ResponseError": {"header": {...}}}
            if "Error" in k and isinstance(v, dict):
                h = v.get("header", {})
                raise RuntimeError(f"조달청 오류 {h.get('resultCode')}: {h.get('resultMsg')} | {where}")
        resp = data.get("response", data)
        head = resp.get("header", {})
        if head.get("resultCode") not in (None, "00", "0"):
            raise RuntimeError(f"API 오류 {head.get('resultCode')}: {head.get('resultMsg')} | {where}")
        body = resp.get("body", {}) or {}
        items = body.get("items") or []
        if isinstance(items, dict):
            items = items.get("item") or []
        if isinstance(items, dict):
            items = [items]
        if items and op not in SAMPLES:
            SAMPLES[op] = items[0]
        return items, int(body.get("totalCount") or 0)

    def get(self, op, params):
        """주소 후보 × 기능명(…02 / 예전 이름) 조합을 차례로 시도하고, 성공한 조합을 기억"""
        combos = [self.base] if self.base else [(b, s) for s in self.suffixes for b in self.bases]
        errors = []
        for b, suf in combos:
            try:
                res = self._get(b, op + suf, params)
                if not self.base:
                    print(f"[{self.label}] 연결 성공: {b}/{op + suf}")
                self.base = (b, suf)
                return res
            except Exception as e:
                if "조달청 오류" in str(e) and not self.base:
                    self.base = (b, suf)      # 서비스 주소는 맞음(조건만 거절) → 이 주소로 고정
                    raise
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
        rows = self.d.get(op, self.d["list"] if op == OP_LIST else [])
        no = params.get("bidNtceNo")
        return [x for x in rows if not no or x.get("bidNtceNo") == no]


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
    """건축과 무관한 공고인지: 항상 제외어 → 강한 건축어(건축·설계공모)면 통과 → 제외어 → 건축어 필요"""
    if any(k in name for k in CFG.get("exclude_always", [])):
        return True
    if any(k in name for k in CFG.get("strong_keywords", [])):
        return False
    if any(k in name for k in CFG["exclude_keywords"]):
        return True
    if classify(name) == "연구" and CFG.get("research_keywords"):
        return not any(k in name for k in CFG["research_keywords"])
    arch = CFG.get("architecture_keywords")
    return bool(arch) and not any(k in name for k in arch)


def too_big(item, name):
    cap = CFG.get("max_presmpt")
    p = num(item.get("presmptPrce"))
    return bool(cap) and p and p > cap and "공모" not in name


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
    return "연계" in str(item.get("rgstTyNm", ""))


def lower_limit(item, presmpt, names=()):
    """낙찰하한율: ①공고 값 ②기관별 보정 ③조달청 기준표"""
    r = num(item.get("sucsfbidLwltRate"))
    if r and 50 < r < 100:
        return r, "공고"
    text = " ".join(n for n in names if n)
    for row in CFG.get("agency_lower_limits", []):
        if any(k in text for k in row["keywords"]):
            return row["rate"], "기관기준"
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


def bid_prices(bsis, lower, rng, rec=None):
    """기초금액 × 사정률 × 낙찰하한율 → 투찰금액(원 미만 절상)"""
    if not bsis or not lower:
        return None
    lo, hi = rng
    f = lambda rate: math.ceil(bsis * rate / 100 * lower / 100)
    out = {
        "targets": [{"rate": r, "price": f(r)} for r in CFG["target_rates"]],
        "range_low": {"rate": 100 + lo, "price": f(100 + lo)},
        "range_high": {"rate": 100 + hi, "price": f(100 + hi)},
    }
    if rec:
        out["recommend"] = {**rec, "price": f(rec["rate"])}
    return out


def parse_dt(s):
    s = (s or "").strip()
    if re.fullmatch(r"\d{8}", s):   # 날짜만(YYYYMMDD) → 그날 끝까지 유효
        s = f"{s[:4]}-{s[4:6]}-{s[6:]}"
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y%m%d%H%M", "%Y/%m/%d %H:%M", "%Y%m%d%H%M%S",
                "%Y.%m.%d %H:%M", "%Y.%m.%d %H:%M:%S"):
        try:
            return datetime.strptime(s, fmt).replace(tzinfo=KST)
        except ValueError:
            pass
    for fmt in ("%Y%m%d", "%Y-%m-%d", "%Y.%m.%d", "%Y/%m/%d"):   # 날짜만 있으면 그날 끝까지 유효
        try:
            return datetime.strptime(s[:10], fmt).replace(hour=23, minute=59, tzinfo=KST)
        except ValueError:
            pass
    return None


def windows(now, days, step_days=None):
    """API 조회기간 제한에 맞춰 기간을 나눔(config의 window_days, 기본 3일)"""
    out, end = [], now
    start_all = now - timedelta(days=days)
    step = timedelta(days=float(step_days or CFG.get("window_days", 3)))
    while end > start_all:
        start = max(end - step + timedelta(minutes=1), start_all)
        out.append((start.strftime(FMT), end.strftime(FMT)))
        end = start - timedelta(minutes=1)
    return out


def fetch_range(api, op, params, b, e, rows=100, max_pages=300, depth=0):
    """기간 조회. '입력범위값 초과'면 기간을 반으로 나눠 다시 조회"""
    try:
        return api.get_all(op, {**params, "inqryBgnDt": b, "inqryEndDt": e}, rows=rows, max_pages=max_pages)
    except RuntimeError as ex:
        bd, ed = datetime.strptime(b, FMT), datetime.strptime(e, FMT)
        if "입력범위" in str(ex) and depth < 6 and (ed - bd) > timedelta(hours=2):
            mid = bd + (ed - bd) / 2
            print(f"[{op}] 조회기간이 길다고 거절 → 나눠서 다시 조회 ({b}~{e})")
            return (fetch_range(api, op, params, b, mid.strftime(FMT), rows, max_pages, depth + 1) +
                    fetch_range(api, op, params, (mid + timedelta(minutes=1)).strftime(FMT), e, rows, max_pages, depth + 1))
        raise


def bulk_by_notice(api, op, now, days, nos, key_ord):
    """기간으로 한꺼번에 받아 공고번호별로 묶음. 실패하면 None"""
    rows = []
    try:
        for b, e in windows(now, days):
            rows += fetch_range(api, op, {"inqryDiv": 1}, b, e)
    except Exception as ex:
        print(f"[{op}] 기간 일괄조회 실패 → 공고별 조회로 전환: {str(ex)[:160]}")
        return None
    out = {}
    for r in rows:
        if r.get("bidNtceNo") in nos:
            out.setdefault(r["bidNtceNo"], []).append(r)
    return out


def per_notice(api, op, it, now=None):
    p = {"inqryDiv": 2, "bidNtceNo": it["bidNtceNo"], "bidNtceOrd": it.get("bidNtceOrd", "000")}
    if now:
        p.update({"inqryBgnDt": (now - timedelta(days=6)).strftime("%Y%m%d0000"),
                  "inqryEndDt": now.strftime("%Y%m%d2359")})
    return api.get_all(op, p, rows=100, max_pages=1)


# ───────────────────────── 낙찰 통계(추천 사정률) ─────────────────────────
def load_stats():
    try:
        return json.loads((DOCS / "stats.json").read_text(encoding="utf-8"))
    except Exception:
        return {"records": {}, "last": None}


def update_stats(key, now, stats):
    """복수예비가격 상세에서 공고별 사정률(예정가격/기초금액)을 쌓음"""
    cfg = CFG.get("rate_stats", {})
    if not cfg.get("enabled", True) or not key:
        return stats, None
    api = Api(key, cfg["base_urls"], "낙찰정보", suffixes=("", "02"))
    budget = int(cfg.get("max_calls_per_run", 500))
    recs = stats.setdefault("records", {})
    days = 3 if len(recs) >= 200 else int(cfg.get("initial_days", 56))
    added, err = 0, None
    try:
        for b, e in windows(now, days, cfg.get("window_days", 1)):
            page = 1
            while api.calls < budget:
                try:
                    items, total = api.get(OP_PREPAR, {"inqryDiv": 1, "inqryBgnDt": b, "inqryEndDt": e,
                                                       "pageNo": page, "numOfRows": 100})
                except RuntimeError as ex:
                    if "입력범위" in str(ex):
                        print(f"[낙찰정보] {b}~{e} 기간 거절 → 건너뜀")
                        break
                    raise
                for r in items:
                    no = r.get("bidNtceNo")
                    if not no or no in recs:
                        continue
                    bsis = num(first(r, "bssamt", "bsisAmt", "bssAmt"))
                    plan = num(first(r, "plnprc", "prearngPrce", "plnPrce"))
                    if not bsis or not plan:
                        continue
                    rate = plan / bsis * 100
                    if 94 < rate < 106:
                        recs[no] = {"rate": round(rate, 4),
                                    "org": first(r, "dminsttNm", "ntceInsttNm", "dmndInsttNm"),
                                    "date": str(first(r, "rlOpengDt", "opengDt"))[:10] or now.strftime("%Y-%m-%d")}
                        added += 1
                if page * 100 >= total or not items:
                    break
                page += 1
            if api.calls >= budget:
                break
    except Exception as ex:
        err = str(ex)[:400]
        print(f"[낙찰정보] 수집 실패: {err}")
    # 낙찰자 투찰률(예정가격 대비 %) → "그 사정률로 썼으면 낙찰됐을까" 분석용
    won_n = 0
    if not err and any("win" not in v or not v.get("org") for v in recs.values()):
        wbudget = api.calls + int(cfg.get("max_win_calls_per_run", 300))
        wdays = 60 if sum(1 for v in recs.values() if not v.get("org")) > 300 else days   # 기관명 없는 옛 기록 한 번 채우기
        try:
            for b, e in windows(now, wdays, cfg.get("window_days", 1)):
                page = 1
                while api.calls < wbudget:
                    try:
                        items, total = api.get(OP_WIN, {"inqryDiv": 1, "inqryBgnDt": b, "inqryEndDt": e,
                                                        "pageNo": page, "numOfRows": 100})
                    except RuntimeError as ex:
                        if "입력범위" in str(ex):
                            break
                        raise
                    for r in items:
                        v = recs.get(r.get("bidNtceNo"))
                        if v is not None:
                            v["org"] = v.get("org") or str(first(r, "dminsttNm", "ntceInsttNm"))[:40]
                            v["name"] = v.get("name") or str(r.get("bidNtceNm", ""))[:60]
                        wr = num(first(r, "sucsfbidRate", "scsbidRate"))
                        if v is None or "win" in v or not wr or not 50 < wr < 120:
                            continue
                        v["win"] = round(wr, 4)
                        v["amt"] = num(first(r, "sucsfbidAmt", "scsbidAmt")) or None
                        v["winner"] = str(first(r, "bidwinnrNm", "sucsfbidCorpNm", "bidwinrNm", "scsbidCorpNm"))[:30]
                        v["cnt"] = int(num(first(r, "prtcptCnum", "prtcptCnt")) or 0) or None
                        lw = num(first(r, "sucsfbidLwltRate"))
                        v["lw"] = lw if lw and 50 < lw < 100 else None
                        won_n += 1
                    if page * 100 >= total or not items:
                        break
                    page += 1
                if api.calls >= wbudget:
                    break
        except Exception as ex:
            print(f"[낙찰정보] 낙찰자 조회 실패: {str(ex)[:300]}")
    print(f"[낙찰정보] 낙찰률 {won_n}건 연결")
    # 부산(내 지역) 건축 설계·감리 공고는 전체 투찰자 금액까지 받아 '경쟁 업체가 어느 사정률에 몰리는지' 기록
    xs_n, xbudget = 0, api.calls + int(cfg.get("max_compt_calls_per_run", 80))
    aliases = CFG.get("region_aliases", [CFG["region"]])
    todo = [(k, v) for k, v in recs.items() if v.get("win") and "xs" not in v and v.get("name")
            and any(a in (v.get("org") or "") for a in aliases) and classify(v["name"])
            and not any(w in v["name"] for w in CFG.get("exclude_always", []))]
    for no, v in sorted(todo, key=lambda kv: kv[1].get("date", ""), reverse=True):
        if api.calls >= xbudget:
            break
        try:
            rows, pg = [], 1
            while True:
                it, total = api.get(OP_COMPT, {"bidNtceNo": no, "pageNo": pg, "numOfRows": 100})
                rows += it
                if pg * 100 >= total or not it or pg >= 8:
                    break
                pg += 1
        except Exception as ex:
            print(f"[낙찰정보] 투찰자 조회 실패: {str(ex)[:150]}")
            break
        top = [r for r in rows if str(r.get("opengRank", "")).strip() == "1"]
        amts = [num(r.get("bidprcAmt")) for r in rows if num(r.get("bidprcAmt"))]
        if not top or not amts:
            v["xs"] = []
            continue
        r1 = num(top[0].get("bidprcrt")) or v["win"]
        lw = v.get("lw") or max([c for c in FLOORS if c <= r1 + 1e-9] or [87.745])
        bsis = num(top[0]["bidprcAmt"]) / (r1 / 100) / (v["rate"] / 100)
        v["lw"] = lw
        v["xs"] = sorted(round(a / (bsis * lw / 100) * 100, 3) for a in amts)   # 업체별 '기초대비 사정률'
        xs_n += 1
    if xs_n:
        print(f"[낙찰정보] 투찰자 분포 {xs_n}건 추가 (누적 {sum(1 for v in recs.values() if v.get('xs'))}건)")
    cut = (now - timedelta(days=int(cfg.get("keep_days", 180)))).strftime("%Y-%m-%d")
    stats["records"] = {k: v for k, v in recs.items() if v.get("date", "9") >= cut}
    stats["last"] = now.strftime("%Y-%m-%d %H:%M")
    print(f"[낙찰정보] 사정률 {added}건 추가, 누적 {len(stats['records'])}건, 호출 {api.calls}회")
    return stats, err


FLOORS = (80.495, 81.995, 84.245, 86.745, 87.495, 87.745, 88.0, 88.745, 89.745, 89.995, 90.0)   # 하한율 후보(2026.5 상향분 포함)


def winner_x(r):
    """낙찰자가 쓴 '기초대비 사정률' = 예정가격 사정률 × 낙찰률 ÷ 하한율"""
    if not r.get("win") or abs(r.get("rate", 100) - 100) < 1e-6:
        return None
    lw = r.get("lw") or max([c for c in FLOORS if c <= r["win"] + 1e-9] or [0])
    return r["rate"] * r["win"] / lw if lw else None


_BEST = {}


def best_rate(rows, need=15):
    """과거 공고마다 '내가 사정률 x로 썼다면 낙찰됐을까'를 계산해 낙찰 횟수가 가장 많은 x를 고름.
    낙찰 조건: 그 공고의 예정가격 사정률 a ≤ x < 실제 낙찰자의 사정률 (하한 이상이면서 낙찰자보다 낮음).
    2026.11~12 전국 용역 2,800건 시간순 백테스트에서 기관→기관그룹 순으로 고르는 이 방식이
    고정 99.84%(17.2%)·기관 최빈 사정률(16.4%)보다 높은 1순위 비율(19.0%)을 보임."""
    pts = [(r["rate"], x) for r in rows for x in [winner_x(r)] if x]
    if len(pts) < need:
        return None
    key = tuple(sorted(pts))
    if key not in _BEST:
        grid = [i / 100 for i in range(9850, 10151)]
        wins = {x: sum(1 for a, xw in pts if a <= x < xw) for x in grid}
        x = max(grid, key=lambda g: (wins[g], -abs(g - 100.3)))   # 동률이면 100.3%에 가까운 쪽
        _BEST[key] = (x, wins[x], len(pts))
    return _BEST[key]


def peak_rate(rates):
    """예정가격 사정률이 가장 자주 나온 자리(0.15% 폭으로 매끄럽게 본 최빈값)"""
    rates = [a for a in rates if abs(a - 100) > 1e-6]      # 단일예가(정확히 100%) 제외
    best = None
    for i in range(9850, 10151):
        x = i / 100
        sc = sum(math.exp(-((x - a) / 0.15) ** 2 / 2) for a in rates)
        if best is None or sc > best[1]:
            best = (x, sc)
    return best[0]


def recommend_rate(stats, demand, org, lower=None):
    """과거 낙찰 결과로 '가장 많이 낙찰됐을 사정률'을 고름. 같은 수요기관 → 부산 같은 그룹 → 같은 그룹 → 전체"""
    recs = list(stats.get("records", {}).values())
    fb = float(CFG.get("default_rate", 99.84))
    fallback = {"rate": fb, "n": 0, "basis": "기본값", "q1": fb, "q3": fb}
    if not recs:
        return fallback
    grp = agency_group(demand, org)
    tiers = [
        (f"{demand or org}", lambda r: r.get("org") and r["org"] == (demand or org), 5),
        (f"{grp}", lambda r: agency_group(r.get("org") or "") == grp, 15),
        ("전체 용역", lambda r: True, 30),
    ]
    for label, f, need in tiers:
        rows = [r for r in recs if f(r)]
        res = best_rate(rows)
        if res:
            x, w, n = res
            return {"rate": x, "n": n, "wins": w, "basis": f"{label} 낙찰결과", "q1": x, "q3": x}
    for label, f, need in tiers:     # 낙찰자 정보가 아직 없을 때만: 예정가격 사정률 최빈값
        rows = [r for r in recs if f(r)]
        rates = sorted(r["rate"] for r in rows)
        if len(rates) >= need:
            q = statistics.quantiles(rates, n=4) if len(rates) >= 4 else [rates[0], 0, rates[-1]]
            pk = peak_rate(rates)
            return {"rate": pk, "n": len(rates),
                    "basis": f"{label} 예정가격 사정률 {len(rates)}건 중 가장 자주 나온 값", "q1": round(q[0], 3), "q3": round(q[-1], 3)}
    return fallback


FIELD_PAT = {"전기": r"전기(공사|설비)?(감리|설계|분야)|전기공사업|전력기술", "통신": r"(정보)?통신(공사|설비)?(감리|설계|분야)|정보통신공사업",
             "소방": r"소방(공사|시설)?(감리|설계|분야)|소방시설(설계|공사|감리)업", "기계설비": r"기계설비(공사)?(감리|설계|분야|성능)|기계(설비)?분야",
             "토목": r"토목(분야|설계|감리)|건설기술용역업\(토목", "조경": r"조경(분야|설계|감리)"}


def team_of(lic_rows, it, doc=None):
    """건축사 단독 투찰인지, 전기·통신·소방·기계설비 등과 함께(공동수급) 들어가야 하는지"""
    groups = {}
    for r in lic_rows or []:
        nm = str(first(r, "lcnsLmtNm") or "")
        if nm:
            groups.setdefault(str(r.get("lmtGrpNo", "1")), []).append(nm.split("/")[0])
    need = []
    for g, names in groups.items():          # 같은 제한그룹 안의 여러 업종 = 모두 갖춰야 함(공동수급)
        if any(any(k in n for k in CFG["license_keywords"]) for n in names) and len(names) > 1:
            for n in names:
                if not any(k in n for k in CFG["license_keywords"]) and "학술" not in n and "연구" not in n:
                    f = next((k for k, pat in FIELD_PAT.items() if re.search(pat, n) or k in n), n[:8])
                    if f not in need:
                        need.append(f)
    meth = str(it.get("cmmnSpldmdMethdNm") or "")
    if need:
        return {"type": "공동", "fields": need, "note": "면허 조건상 " + "·".join(need) + " 분야와 함께(공동수급)"}
    if doc and doc.get("fields"):
        return {"type": "공동", "fields": doc["fields"], "note": "공고문에 " + "·".join(doc["fields"]) + " 분야 공동수급 조건"}
    if groups and any(any(k in n for k in CFG["license_keywords"]) for ns in groups.values() for n in ns):
        if "불허" in meth or not meth or "단독" in meth:
            return {"type": "단독", "fields": [], "note": "건축사 단독 투찰 가능" + (f" ({meth})" if meth else "")}
        return {"type": "단독", "fields": [], "note": f"건축사 단독 가능 · 공동수급도 허용({meth})"}
    if doc and doc.get("arch"):
        return {"type": "단독", "fields": [], "note": "공고문 기준 건축사 단독 (다른 분야 공동수급 조건 없음)"}
    return {"type": "확인", "fields": [], "note": "단독·공동 여부 공고문 확인 필요"}


# ───────────────────────── 공고 수집 ─────────────────────────
DOC_CACHE = DOCS / "doccheck.json"
SEEN_ALL = set()


def doc_text(name, data):
    """첨부 파일(pdf·hwp·hwpx) 글자 추출"""
    import io, subprocess, tempfile, zipfile
    n = (name or "").lower()
    try:
        if n.endswith(".pdf"):
            return subprocess.run(["pdftotext", "-layout", "-", "-"], input=data, capture_output=True, timeout=60).stdout.decode("utf-8", "replace")
        if n.endswith(".hwpx"):
            z = zipfile.ZipFile(io.BytesIO(data))
            return " ".join(re.sub(r"<[^>]+>", " ", z.read(f).decode("utf-8", "replace"))
                            for f in z.namelist() if f.startswith("Contents/section"))
        if n.endswith(".hwp"):
            with tempfile.NamedTemporaryFile(suffix=".hwp") as tf:
                tf.write(data); tf.flush()
                return subprocess.run(["hwp5txt", tf.name], capture_output=True, timeout=60).stdout.decode("utf-8", "replace")
    except Exception:
        return ""
    return ""


COMPE_CACHE = DOCS / "compeinfo.json"
_DT = re.compile(r"(?:(20\d\d|[‘’'`]\s?\d{2})\s*[.\-년/]\s*)?(\d{1,2})\s*[.\-월/]\s*(\d{1,2})\s*[.일]?\s*(?:\([월화수목금토일]\))?")


def _dates_after(text, kw_pat, year, span=110, lo="2000-01-01", hi="2100-12-31"):
    """키워드 바로 뒤(40자 안)에 날짜가 오는 첫 자리에서 날짜 1~2개를 읽음 → ['YYYY-MM-DD', ...]
    (본문 설명 속 키워드는 건너뜀, 연도 생략·'26. 형식 처리)"""
    for m in re.finditer(kw_pat, text):
        seg = text[m.end(): m.end() + span]
        nxt = re.search(r"심\s?사|발표|등록|접수|제출|설명회|질의|현장|공고", seg[3:])
        if nxt:
            seg = seg[: nxt.start() + 3]
        out, y = [], year
        for d in _DT.finditer(seg):
            if not out and d.start() > 40:
                break
            yy, mm, dd = d.group(1), int(d.group(2)), int(d.group(3))
            if not (1 <= mm <= 12 and 1 <= dd <= 31):
                continue
            if yy:
                yy = re.sub(r"\D", "", yy)
                y = int(yy) if len(yy) == 4 else 2000 + int(yy)
            out.append(f"{y:04d}-{mm:02d}-{dd:02d}")
            if len(out) == 2:
                break
        if out and all(lo <= d <= hi for d in out) and out == sorted(out):
            return out                                  # 공고일 기준 앞뒤로 말이 되는 날짜일 때만
    return []


def _method_after(text, kw_pat, span=160):
    m = re.search(kw_pat, text)
    if not m:
        return ""
    seg = text[m.start(): m.end() + span]
    for word, label in (("나라장터", "나라장터"), ("전자우편", "이메일"), ("이메일", "이메일"), ("e-mail", "이메일"),
                        ("웹사이트", "웹사이트"), ("홈페이지", "웹사이트"), ("온라인", "웹사이트"), ("방문", "방문"), ("우편", "우편")):
        if word in seg:
            return label
    return ""


COMPE_CAT = [("교육/연구", r"학교|교사|교육|유치원|대학|도서관|연구"), ("행정/업무", r"청사|행정복지|주민센터|119|소방|경찰|파출소|사무"),
             ("도시/교통", r"주차|역세권|터미널|교통|광장|도시재생|가로"), ("문화", r"문화|역사|박물관|미술관|공연|기념관|전시"),
             ("의료/복지", r"복지|병원|의료|보건|요양|돌봄|노인|장애"), ("주거", r"주택|기숙사|숙소|임대|주거"),
             ("관광/여가", r"공원|탐방|관광|체육|수영장|캠핑|휴양|안내소")]
REGION_SHORT = {"서울": "서울", "부산": "부산", "대구": "대구", "인천": "인천", "광주": "광주", "대전": "대전", "울산": "울산", "세종": "세종",
                "경기": "경기", "강원": "강원", "충청북": "충북", "충북": "충북", "충청남": "충남", "충남": "충남", "전북": "전북", "전라북": "전북",
                "전남": "전남", "전라남": "전남", "경상북": "경북", "경북": "경북", "경상남": "경남", "경남": "경남", "제주": "제주"}


_J_ORG = re.compile(r"(대학교|대학|사무소|건축|센터|공사|공단|연구|엔지니어링|그룹|디자인|플랜|아키텍|파트너스|스튜디오|교육청|광역시|㈜|\(주\)|\(유\)|주식회사|^\S{4,}[청부원소처시도군구]$|기술|공간|랩|LAB|lab|[A-Za-z]{3,})")
_J_VOC = re.compile(r"^(학계\d?|심사위원|명단|기술사|구조안전|건축계획\S*|전문분야|건축사|교수|위원|비고|본위원|예비\d?|계획|구조|시공|설비|전기|조경|토목|기계|소방|건축계획|건축설계|설계|도시|실무|공무원|위원장|부교수|조교수|전공|분야|자격|공공|민간|외부|내부|기타|일반|전문가)$")
_J_NAME = re.compile(r"^[가-힣]{2,4}$")


def _j_name_at(tok, i):
    """tok[i]부터 이름이면 (이름, 다음 위치) — '김 훈'처럼 한 글자씩 끊긴 이름도 처리"""
    if i < len(tok) and _J_NAME.match(tok[i]) and not _J_VOC.match(tok[i]) and not _J_ORG.search(tok[i]):
        return tok[i], i + 1
    if i + 1 < len(tok) and re.fullmatch(r"[가-힣]", tok[i]) and re.fullmatch(r"[가-힣]{1,2}", tok[i + 1]) and tok[i] + tok[i + 1] not in ("위원", "예비", "비고", "학계"):
        return tok[i] + tok[i + 1], i + 2
    return None, i


def _j_org(tok):
    """소속 글자들과, 같은 칸에 번호 없이 붙어 온 다음 사람 위치"""
    out = []
    for k, w in enumerate(tok):
        if _J_VOC.match(w) or w in ("·", "-", "위", "원", "예", "비") or re.fullmatch(r"\d+", w):
            return " ".join(out).strip(), None
        if out and _J_ORG.search(out[-1]):
            nm, k2 = _j_name_at(tok, k)
            if nm and k2 < len(tok) and _J_ORG.search(tok[k2]):     # 이름 + 소속이 이어질 때만 다음 사람
                return " ".join(out).strip(), k
        out.append(w)
    return " ".join(out).strip(), None


def parse_judges(text):
    """공고문·지침서의 '심사위원 명단' 표에서 (본위원, 예비위원) 목록을 읽음. 못 읽으면 None"""
    t = re.sub(r"\s+", " ", text)
    hdr = re.compile(r"(?:연\s*번\s*)?(?:(?:분\s*야|전문\s*분야|구\s*분)\s*)?((?:성\s*명|이\s*름)\s*(?:분\s*야\s*)?소\s*속|소\s*속\s*(?:직\s*위\s*)?(?:성\s*명|이\s*름))((?:\s*(?:직\s*위|전공\s*분야|분\s*야|자\s*격|비\s*고))*)")
    for m in hdr.finditer(t):
        before = t[max(0, m.start() - 160): m.start()]
        if "심사위원" not in before:
            continue
        gap = before[before.rfind("심사위원"):]
        if re.search(r"서식|신청서|기피|회피|참여자|외부전문가|기술검토|제출자|확인서|동의", gap):
            continue
        name_first = m.group(1).replace(" ", "")[:2] in ("성명", "이름")
        seg = t[m.end(): m.end() + 1200]
        cut = re.search(r"※|【|\[서식|\[별표|<표>|기술\s*검토\s*위원\s*명단|\s\d{1,2}\.\s|\s\d\.\d\s|\s[가-하]\.\s|\s\d\)\s|\s[가-하]\)\s", seg)
        if cut:
            seg = seg[:cut.start()]
        main, rsv = [], []
        rows = re.split(r"(?:^|\s)(?=(?:\d{1,2}|예\s?비\s?(?:심사\s?)?(?:위원)?\s?\d?|-)\s+(?!심사)(?:[가-힣(㈜]))", " " + seg)
        rows = [r.strip() for r in rows if r.strip()]
        fixed = []
        for ri, r in enumerate(rows):                     # '예비위원'이 앞 사람 비고인지, 예비위원 표의 시작인지 구분
            lab = re.fullmatch(r"예\s?비\s?(?:심사\s?)?위원", r)
            mm = re.match(r"(예\s?비\s?(?:심사\s?)?(?:위원)?)\s+(\d{1,2})(\s+\S.*)$", r)
            nxt = re.match(r"(\d{1,2})\s", rows[ri + 1]) if lab and ri + 1 < len(rows) else None
            if fixed and lab and not (nxt and nxt.group(1) == "1"):
                fixed[-1] += " " + r
            elif fixed and mm and mm.group(2) != "1":
                fixed[-1] += " " + mm.group(1)
                fixed.append(mm.group(2) + mm.group(3))
            elif mm:
                fixed += [mm.group(1), mm.group(2) + mm.group(3)]
            else:
                fixed.append(r)
        rows = fixed
        numbered = sum(1 for r in rows if re.match(r"\d{1,2}\s", r)) >= 3
        if numbered:
            reserve_mode, nums = False, []
            for r in rows:
                tok = r.split()
                num = None
                lab = tok[0]
                if re.match(r"예", lab):
                    reserve_mode = True
                    while tok and re.fullmatch(r"예|비|예비\S*|심사|위원|심사위원|\d", tok[0]):
                        tok = tok[1:]
                elif lab == "-":
                    reserve_mode, tok = True, tok[1:]
                elif re.fullmatch(r"\d{1,2}", lab):
                    tok = tok[1:]
                    num = int(lab)
                else:
                    continue
                if "기술검토" in r:
                    continue
                rv = reserve_mode or bool(re.search(r"예\s?비", " ".join(tok[1:])))
                if name_first:
                    k = 0
                    while k < len(tok) and _J_VOC.match(tok[k]):
                        k += 1
                    nm, j = _j_name_at(tok, k)
                    org, nxt = _j_org(tok[j:]) if nm else ("", None)
                    if nm and nxt is not None:          # 번호 없이 붙은 다음 사람(병합된 '예비' 칸 등)은 예비로
                        nm2, j2 = _j_name_at(tok[j:], nxt)
                        org2, _ = _j_org(tok[j:][j2:])
                        if nm2:
                            rsv.append([nm2, org2])
                else:
                    nm, org = None, []
                    for k in range(len(tok)):
                        if _J_ORG.search(tok[k]) and not _J_VOC.match(tok[k]):
                            org.append(tok[k])
                            continue
                        if org:
                            nm, _ = _j_name_at(tok, k)
                            break
                        if _J_VOC.match(tok[k]):
                            continue
                    org = " ".join(org)
                if nm:
                    (rsv if rv else main).append([nm, org])
                    if not rv:
                        nums.append(num)
            if nums != list(range(1, len(nums) + 1)):     # 본위원 번호가 1부터 빠짐없이 이어져야 믿음
                continue
        elif not name_first:                              # 번호 없는 표: 소속 다음에 오는 이름
            parts = re.split(r"□?\s*예비\s*심사\s*위원|예비\s*위원", seg, maxsplit=1)
            for pi, part in enumerate(parts):
                part = re.sub(r"(전문\s*분야|분\s*야)?\s*소\s*속\s*성\s*명(\s*비\s*고)?", " ", part)
                tok, org = part.split(), []
                k = 0
                while k < len(tok):
                    if _J_ORG.search(tok[k]) and not _J_VOC.match(tok[k]):
                        org.append(tok[k]); k += 1; continue
                    if org:
                        nm, k2 = _j_name_at(tok, k)
                        if nm:
                            (main if pi == 0 else rsv).append([nm, " ".join(org)])
                            org, k = [], k2
                            continue
                    org = [] if not _J_VOC.match(tok[k]) else org
                    k += 1
        if len(main) >= 3:
            return {"main": main, "rsv": rsv}
    return None


def compe_info(it, now):
    """설계공모 공고문·지침서를 열어 일정·연면적·방식 등을 뽑음 (공고 차수별 한 번, 결과 보관)"""
    no, ord_ = it.get("bidNtceNo", ""), it.get("bidNtceOrd", "000")
    name = it.get("bidNtceNm", "")
    try:
        cache = json.loads(COMPE_CACHE.read_text(encoding="utf-8"))
    except Exception:
        cache = {}
    key = f"{no}-{ord_}"
    info = cache.get(key)
    if info is None or info.get("v") != 6:
        files = [(it.get(f"ntceSpecFileNm{i}") or "", it.get(f"ntceSpecDocUrl{i}") or "") for i in range(1, 11)]
        files = [(n, u) for n, u in files if u and re.search(r"\.(pdf|hwpx?)$", n, re.I)]
        files.sort(key=lambda f: (0 if "공고" in f[0] else 1 if ("지침" in f[0] or "심사" in f[0]) else 2, 0 if f[0].lower().endswith(".pdf") else 1))
        seen_stem, uniq = set(), []
        for n, u in files:                                # 같은 문서의 hwp/pdf 중복은 하나만
            stem = re.sub(r"\.(pdf|hwpx?)$", "", n, flags=re.I)
            if stem not in seen_stem:
                seen_stem.add(stem); uniq.append((n, u))
        files = uniq
        ua = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/130 Safari/537.36", "Referer": "https://www.g2b.go.kr/"}
        texts = []
        for n, u in files[:4]:
            try:
                with urllib.request.urlopen(urllib.request.Request(u, headers=ua), timeout=20) as r:
                    texts.append(re.sub(r"[ \t\r\f\v]+", " ", doc_text(n, r.read())))
            except Exception:
                pass
        t = "\n".join(texts)
        posted = str(it.get("bidNtceDt") or now.strftime("%Y-%m-%d"))[:10]
        p0 = datetime.strptime(posted, "%Y-%m-%d")
        lo, hi = (p0 - timedelta(days=3)).strftime("%Y-%m-%d"), (p0 + timedelta(days=270)).strftime("%Y-%m-%d")
        y = p0.year
        official_sub = str(it.get("opengDt") or "")[:10]       # 나라장터에 등록된 공식 날짜(작품 제출=개찰)
        K_REG = r"참가\s*(?:등록|신청)\s*(?:\(응모신청서\s*접수\))?\s*(?:기간|일시|접수|마감)?\s*[:：]?"
        K_SUB = r"(?:작품|설계\s*도서|제안서|공모\s*작품)\s*(?:접수|제출)\s*(?:기간|일시|마감|온라인\s*제출)?\s*[:：]?"
        K_JDG = r"(?:본\s*심사|작품\s*심사|심사\s*일시|심사일|심사위원회\s*개최)\s*[:：]?"     # 사전검토·사전심사는 제외
        K_RES = r"(?:당선작|입상작|심사\s*결과)\s*(?:발표|공고|게시)"
        # 날짜는 '검증된 것만' 표시: 그 파일에서 읽은 작품제출일이 나라장터 공식 날짜와 같을 때만 그 파일의 일정을 믿음
        sched = {"reg": [], "judge": None, "result": None, "verified": False}
        for tx in texts:
            sub = _dates_after(tx, K_SUB, y, lo=lo, hi=hi)
            if not official_sub or not sub or official_sub not in sub:
                continue
            reg = _dates_after(tx, K_REG, y, lo=lo, hi=hi)
            jdg = (_dates_after(tx, K_JDG, y, lo=official_sub, hi=hi) or [None])[0]
            res = (_dates_after(tx, K_RES, y, lo=official_sub, hi=hi) or [None])[0]
            if reg and reg[-1] > official_sub:
                reg = []
            if jdg and res and res < jdg:
                res = None
            sched = {"reg": reg, "judge": jdg, "result": res, "verified": True}
            break
        area = re.search(r"연\s*면\s*적[^0-9]{0,20}([\d,]+(?:\.\d+)?)\s*(?:㎡|m2|m²|제곱미터)", t)
        jn = [int(x) for x in re.findall(r"(?<!예비)심사\s*위원\s*(?:명단\s*)?[:：(]?\s*(?:총\s*)?(\d{1,2})\s*(?:인|명)|(?:총\s*)?(\d{1,2})\s*(?:인|명)\s*의\s*심사\s*위원", t) for x in [x[0] or x[1]] if 3 <= int(x) <= 15]
        jn = jn[:1]                                       # 처음 나오는 '심사위원 N인'만
        jlist = None
        for tx in texts:                                  # 심사위원 명단: 인원수와 맞을 때만 표시
            jl = parse_judges(tx)
            if jl:
                jlist = jl
                break
        if jlist:                                         # 번호가 이어진 명단 표가 있으면 인원수는 명단 기준
            jn = [len(jlist["main"])]
        info = {
            "area": float(area.group(1).replace(",", "")) if area else None,
            "reg": sched["reg"], "judge": sched["judge"], "result": sched["result"], "verified": sched["verified"],
            "sub": [official_sub] if official_sub else [],
            "reg_how": _method_after(t, r"참가\s*(?:등록|신청)"),
            "sub_how": _method_after(t, r"(?:작품|설계\s*도서|제안서)\s*(?:접수|제출)"),
            "judges": max(jn) if jn else None, "jlist": jlist,
            "form": "·".join(w for w in ("패널", "설계설명서", "제안서", "모형", "PPT", "영상") if w in t[:20000]),
            "files": len(files), "read": bool(t.strip()), "at": now.strftime("%Y-%m-%d"), "v": 6,
        }
        if info["read"]:
            cache[key] = info
            cut = (now - timedelta(days=120)).strftime("%Y-%m-%d")
            COMPE_CACHE.write_text(json.dumps({k: v for k, v in cache.items() if v.get("at", "") >= cut}, ensure_ascii=False), encoding="utf-8")
    org = it.get("dminsttNm") or it.get("ntceInsttNm") or ""
    out = dict(info)
    if it.get("bidQlfctRgstDt"):                        # 나라장터 공식 참가등록 마감이 있으면 그것이 우선
        out["reg"] = (out.get("reg") or [])[:1] + [str(it["bidQlfctRgstDt"])[:10]] if out.get("reg") and out["reg"][0] <= str(it["bidQlfctRgstDt"])[:10] else [str(it["bidQlfctRgstDt"])[:10]]
    if it.get("opengDt"):
        out["sub"] = [str(it["opengDt"])[:10]]
    out["type"] = "제안" if "제안" in name else "2단계" if "2단계" in name else "제한" if "제한" in name else "일반"
    out["scope"] = next((w for w in ("리모델링", "재구조화", "대수선", "증축", "개축", "신축", "건립") if w in name), "")
    out["scope"] = {"재구조화": "개축", "건립": "신축"}.get(out["scope"], out["scope"])
    out["cats"] = [c for c, pat in COMPE_CAT if re.search(pat, name)][:2]
    out["area_code"] = next((v for k, v in REGION_SHORT.items() if org.startswith(k) or k in org[:6]), "")
    return out


# 공고문의 '입찰참가자격' 항목을 그대로 뽑아 앱에서 말풍선으로 보여줌
_QUAL_HEAD = re.compile(r"^\s*(?:(\d{1,2})\s*[.)]|[Ⅰ-Ⅹ]+\s*[.)]?|[□■○◎●▣◆❍]\s*)?\s*(?:(?:전자)?(?:입\s*찰|견\s*적(?:\s*서)?(?:\s*제\s*출)?|제\s*안|용\s*역)\s*)?"
                        r"(?:에?\s*)?참\s*가\s*(?:할\s*수\s*있는\s*)?자\s*격|^\s*(?:(\d{1,2})\s*[.)])?\s*(?:견적\s*(?:서\s*)?제출|입찰)\s*자\s*격")
_QUAL_ITEM = re.compile(r"^\s*(?:\d{1,2}\s*[.)]|[가-하]\s*[.)]|\(\s*[\d가-하]{1,2}\s*\)|[①-⑳㉮-㉻]|[-–·•ㆍ○◎●□■▣◆❍※*▪‣∘])")
_QUAL_KEYS = ("실적", "신용평가", "기술자", "기술인", "상근", "보유", "지정된", "직접생산", "소기업", "소상공인", "중소기업", "여성기업", "장애인기업")


def qualification(text):
    """공고문 글에서 참가자격 항목(full)과 꼭 확인할 조건(key)을 뽑음. 못 찾으면 None"""
    lines = [re.sub(r"[ \t\u3000]+", " ", x).strip() for x in (text or "").splitlines()]
    best = []
    for i, line in enumerate(lines):
        m = _QUAL_HEAD.search(line)
        if not m or len(line) > 45:          # 긴 문장 속의 '참가자격'은 제목이 아님
            continue
        head = m.group(1) or m.group(2)
        out = []
        for x in lines[i + 1:i + 80]:
            if not x or re.fullmatch(r"-?\s*\d{1,3}\s*-?", x):       # 빈 줄·쪽번호
                continue
            n = re.match(r"(\d{1,2})\s*\.\s*(?!\d)", x)
            if n and head and int(n.group(1)) == int(head) + 1:      # 다음 번호 제목
                break
            if not head and re.match(r"[□■▣◆❍]|[Ⅰ-Ⅹ]+\s*\.", x) and out:
                break
            if out and not _QUAL_ITEM.match(x):
                out[-1] += " " + x                                  # 줄바꿈으로 끊긴 문장 잇기
            else:
                out.append(x)
        if len("".join(out)) > len("".join(best)):
            best = out
    if not best:
        return None
    full = "\n".join(best)
    if len(full) > 3000:
        full = full[:3000] + " … (이하 공고문 확인)"
    key = [x for x in best if any(k in x for k in _QUAL_KEYS) and not re.search(r"부정당|조세포탈|청렴", x)]
    key.sort(key=lambda x: 0 if "실적" in x else 1)
    return {"full": full, "key": [_QUAL_ITEM.sub("", x).strip()[:300] for x in key[:4]]}


def clean_cond(cond):
    """뽑아 둔 참가자격에서 서식(붙임)을 잘못 읽은 것과 모든 공고에 있는 안내 문구를 뺌"""
    if not cond:
        return None
    head = cond["full"][:600]
    if re.search(r"확약하|확약합|서약합니다|\(인\)|년\s*월\s*일\s*주\s*소", head) or not re.search(r"업체|자로서|한 자|소지|등록|면허", head):
        return None
    skip = r"신원\s*확인|지문|인증서|예외에\s*해당"
    return {"full": cond["full"], "key": [k for k in cond.get("key", []) if not re.search(skip, k)]}


def doc_check(items, now):
    """공고문·과업지시서를 열어 '건축사' 참가자격과 지역을 확인 (공고별 한 번만, 결과는 저장해 재사용)"""
    try:
        cache = json.loads(DOC_CACHE.read_text(encoding="utf-8"))
    except Exception:
        cache = {}
    limit, done, out = int(CFG.get("doc_check_per_run", 120)), 0, {}
    deadline = time.time() + int(CFG.get("doc_check_seconds", 420))   # 공고문 열기는 최대 7분(아침 알림 늦지 않게)
    ua = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/130 Safari/537.36", "Referer": "https://www.g2b.go.kr/"}
    for it in items:
        no = it["bidNtceNo"]
        key = f"{no}-{it.get('bidNtceOrd', '000')}"
        old = cache.get(key)
        if old and old.get("v") == 3:
            out[no] = old
            continue
        if old and old.get("v") == 2:
            out[no] = old                                # 다시 못 읽어도 이전 판단은 유지
        if done >= limit or time.time() > deadline:
            continue
        files = [(it.get(f"ntceSpecFileNm{i}") or "", it.get(f"ntceSpecDocUrl{i}") or "") for i in range(1, 11)]
        files = [(n, u) for n, u in files if u and re.search(r"\.(pdf|hwpx?|HWPX?|PDF)$", n)]
        files.sort(key=lambda f: (0 if "공고" in f[0] else 1 if "과업" in f[0] or "지시" in f[0] else 2, 0 if f[0].lower().endswith(".pdf") else 1))
        text, opened = "", 0
        for n, u in files[:2]:
            try:
                with urllib.request.urlopen(urllib.request.Request(u, headers=ua), timeout=15) as r:
                    text += "\n" + doc_text(n, r.read())
                opened += 1
            except Exception:
                pass
        done += 1
        if not opened or not text.strip():
            continue                                   # 못 열었으면 판단 보류(캐시도 안 함)
        t = re.sub(r"\s+", "", text)
        fields = []
        for m in re.finditer(r"공동수급|공동도급|분담이행|공동이행|공동계약", t):
            win = t[max(0, m.start() - 150): m.end() + 150]
            for k, pat in FIELD_PAT.items():
                if re.search(pat, win) and k not in fields:
                    fields.append(k)
        res = {"v": 3, "cond": qualification(text), "fields": fields, "arch": bool(re.search(r"건축사(사무소|업무신고|법|자격|면허|등록)", t)) and not re.search(r"건축사.{0,6}(제외|불가)", t),
               "busan": "부산광역시" in t or "부산" in t,
               "files": opened, "at": now.strftime("%Y-%m-%d")}
        cache[key] = out[no] = res
    cut = (now - timedelta(days=60)).strftime("%Y-%m-%d")
    DOC_CACHE.write_text(json.dumps({k: v for k, v in cache.items() if v.get("at", "") >= cut}, ensure_ascii=False), encoding="utf-8")
    print(f"[공고문 확인] 새로 {done}건 열어 봄 (보관 {len(cache)}건)")
    return out


def collect(api, now, stats):
    days = min(int(CFG["lookback_days"]), 7)
    raw, failed = [], []
    for b, e in windows(now, days):
        try:
            raw += fetch_range(api, OP_LIST, {"inqryDiv": 1}, b, e)
        except Exception as ex:          # 일부 기간만 실패하면 나머지는 살림(그 기간 공고는 어제 목록에서 이어받음)
            if "조달청 오류" in str(ex) or "API 오류" in str(ex):
                raise
            failed.append(str(ex))
            print(f"::warning::[입찰공고] {b}~{e} 조회 실패, 나머지 기간은 계속: {str(ex)[:160]}")
    if failed and not raw:
        raise RuntimeError(failed[0])
    # 같은 공고번호는 최신 차수만
    latest = {}
    for it in raw:
        no = it.get("bidNtceNo")
        if not no:
            continue
        if no not in latest or str(it.get("bidNtceOrd", "")) > str(latest[no].get("bidNtceOrd", "")):
            latest[no] = it
    SEEN_ALL.update(latest)              # 오늘 나라장터에서 확인한 공고번호(이어받기 판단용)

    # 1차: 기간 전체의 면허·참가지역을 먼저 받음 (제목이 아니라 공고 조건으로 판단하기 위해)
    mock = isinstance(api, MockApi)
    open_nos = set()
    for no, it in latest.items():
        close = parse_dt(it.get("bidClseDt"))
        if "취소" in str(it.get("ntceKindNm", "")) or (close and close < now):
            continue
        open_nos.add(no)
    lcn = None if mock else bulk_by_notice(api, OP_LCNS, now, days, open_nos, True)
    rgn = None if mock else bulk_by_notice(api, OP_RGN, now, days, open_nos, True)
    lic_of = lambda no: " / ".join(dict.fromkeys(str(first(r, "lcnsLmtNm", "permsnIndstrytyList"))
                                                 for r in (lcn or {}).get(no, []) if first(r, "lcnsLmtNm", "permsnIndstrytyList")))
    arch_lic = lambda t: any(k in t for k in CFG["license_keywords"])
    always_out = lambda n: any(k in n for k in CFG.get("exclude_always", []))
    design_word = re.compile(CFG.get("doc_check_title_regex", r"설계|감리|기본구상|기본계획|타당성|건축|리모델링|증축|신축|개축|연구"))

    # 2차: 후보 고르기
    #  ① 면허 조건에 '건축사'가 있으면 제목과 상관없이 후보
    #  ② 면허가 '학술연구'면 건축 관련 연구만
    #  ③ 면허 조건이 없는 공고는 제목으로 1차 판단 → 공고문·과업지시서를 열어 '건축사' 참가자격 확인
    cands, docq = [], []
    for no in open_nos:
        it = latest[no]
        name = it.get("bidNtceNm", "")
        if always_out(name) or too_big(it, name):
            continue
        lt = lic_of(no)
        if lt and arch_lic(lt):
            it["_why"] = "면허"
            cands.append(it)
        elif lt and "학술" in lt:
            # 학술연구 면허만 요구하는 공고는 제목이 건축 관련일 때만 (입지·산업 연구 등 제외)
            if classify(name) and not excluded(name) and any(k in name for k in CFG.get("research_keywords", [])):
                it["_why"] = "학술연구"
                cands.append(it)
        elif lt:
            continue                                   # 건축사와 무관한 면허만 요구
        elif classify(name) and not excluded(name):
            it["_why"] = "제목"
            docq.append(it)                            # 공고문으로 건축사 자격 확인
        elif design_word.search(name):
            it["_why"] = "공고문"
            docq.append(it)
    checked = doc_check(docq, now)
    for it in docq:
        res = checked.get(it["bidNtceNo"])
        if res is None:                                # 공고문을 못 열었으면 제목 기준만 통과
            if it["_why"] == "제목":
                cands.append(it)
        elif res.get("arch"):
            it["_doc"] = res
            cands.append(it)
    more = doc_check([c for c in cands if c["bidNtceNo"] not in checked], now)   # 단독·공동 판별용
    checked.update(more)
    for c in cands:
        c["_doc"] = c.get("_doc") or checked.get(c["bidNtceNo"])
    nos = {c["bidNtceNo"] for c in cands}
    print(f"용역 공고 {len(latest)}건(진행 중 {len(open_nos)}건) → 면허로 {sum(c['_why'] == '면허' for c in cands)}건, "
          f"공고문 확인 {len(docq)}건 중 {sum(1 for c in cands if c.get('_doc'))}건 → 후보 {len(cands)}건")

    # 3차: 기초금액
    bss = None if mock else bulk_by_notice(api, OP_BSIS, now, days, nos, False)
    cap = int(CFG.get("max_detail_lookups", 150))

    results = []
    for i, it in enumerate(sorted(cands, key=lambda x: x.get("bidClseDt") or "9")):
        name, no = it.get("bidNtceNm", ""), it["bidNtceNo"]
        linked = is_linked(it)
        detail_ok = i < cap
        # 참가지역
        inline = it.get("prtcptLmtRgnNm") or ""
        region_known = bool(inline)
        if inline:
            rnames = [s.strip() for s in inline.replace("/", ",").split(",") if s.strip()]
        else:
            rows = rgn.get(no, []) if rgn is not None else []
            region_known = bool(rows)
            if not rows and detail_ok:
                try:
                    rows = per_notice(api, OP_RGN, it)
                    region_known = True
                except Exception:
                    rows = []
            rnames = [r.get("prtcptPsblRgnNm", "") for r in rows if r.get("prtcptPsblRgnNm")]
        local_txt = " ".join([name, it.get("dminsttNm", ""), it.get("ntceInsttNm", "")])
        is_local = any(a in local_txt for a in CFG.get("region_aliases", [CFG["region"]]))
        if not region_known and not is_local:
            continue          # 참가지역을 확인 못 한 공고는 부산 기관이 아니면 빼기(엉뚱한 지역 방지)
        if rnames and not any(CFG["region"] in n for n in rnames):
            continue
        if not rnames and not CFG.get("include_nationwide", False):
            local = " ".join([name, it.get("dminsttNm", ""), it.get("ntceInsttNm", "")])
            if not any(a in local for a in CFG.get("region_aliases", [CFG["region"]])) and "공모" not in name:
                continue          # 지역제한 없는 타지역 공고는 제외
        region = ", ".join(sorted(set(rnames))) if rnames else ("확인필요(자체조달)" if linked else "전국")
        # 면허
        lic_known = lcn is not None
        if lcn is not None:
            rows = lcn.get(no, [])
        elif detail_ok:
            try:
                rows, lic_known = per_notice(api, OP_LCNS, it), True
            except Exception:
                rows = []
        else:
            rows = []
        if not lic_known:
            continue          # 면허 조건을 확인 못 한 공고는 빼기
        rows_lic = rows
        lic = " / ".join(dict.fromkeys(str(first(r, "lcnsLmtNm", "permsnIndstrytyList")) for r in rows
                                       if first(r, "lcnsLmtNm", "permsnIndstrytyList")))
        if lic and CFG["require_architect_license_when_listed"] and \
                not any(k in lic for k in CFG["license_keywords"]) and it.get("_why") != "학술연구":
            continue
        # 기초금액·예가범위
        rows = bss.get(no, []) if bss is not None else (per_notice(api, OP_BSIS, it, now) if detail_ok else [])
        bsis, rng = None, list(CFG["default_price_range"])
        if rows:
            r = rows[-1]
            bsis = num(first(r, "bssamt", "bsisAmt"))
            lo, hi = num(r.get("rsrvtnPrceRngBgnRate")), num(r.get("rsrvtnPrceRngEndRate"))
            rng = [lo if lo is not None else rng[0], hi if hi is not None else rng[1]]

        presmpt = num(it.get("presmptPrce"))
        budget = num(it.get("asignBdgtAmt"))
        demand, org = it.get("dminsttNm", ""), it.get("ntceInsttNm", "")
        lower, lower_src = lower_limit(it, presmpt, (demand, org))
        method, price_based = method_of(it)
        est = False
        if not bsis and (budget or presmpt):  # 기초금액 미공개 → 추정
            bsis, est = (budget or presmpt * 1.1), True
        rec = recommend_rate(stats, demand, org, lower) if price_based else None
        results.append({
            "no": no, "ord": it.get("bidNtceOrd", ""),
            "name": name, "cat": classify(name) or ("감리" if "감리" in name else "연구" if "연구" in name else "설계"),
            "group": agency_group(demand, org),
            "source": "자체조달 연계" if linked else "나라장터",
            "org": org, "demand": demand,
            "posted": it.get("bidNtceDt", ""), "close": it.get("bidClseDt", ""),
            "open": it.get("opengDt", ""),
            "dates": {k: it[k] for k in ("pqApplDocRcptDt", "bidQlfctRgstDt", "tpEvalApplClseDt", "arsltReqstdocRcptDt",
                                          "bidClseDt", "dcmtgOprtnDt", "opengDt") if it.get(k)},
            "reg_close": first(it, "bidQlfctRgstDt", "bidPrtcptRgstClseDt", "prtcptRgstClseDt"),
            "presmpt": presmpt, "budget": budget, "bsis": bsis, "bsis_est": est,
            "team": team_of(lcn.get(no, []) if lcn is not None else rows_lic, it, it.get("_doc")),
            "compe": compe_info(it, now) if method == "설계공모" else None,
            "cond": clean_cond((it.get("_doc") or {}).get("cond")),
            "range": rng, "lower": lower, "lower_src": lower_src,
            "method": method, "price_based": price_based,
            "prices": bid_prices(bsis, lower, rng, rec) if price_based else None,
            "region": region,
            "local": any(a in " ".join([region, name, demand, org]) for a in CFG.get("region_aliases", [CFG["region"]])),
            "license": lic or ("자체조달 공고문 확인" if linked else "제한없음(공고문 확인)"),
            "url": it.get("bidNtceDtlUrl") or it.get("bidNtceUrl") or
                   f"https://www.g2b.go.kr/link/PNPE027_01/single/?bidPbancNo={no}&bidPbancOrd={it.get('bidNtceOrd','000')}",
        })
    results.sort(key=lambda x: x["close"] or "9")
    return results, len(raw)


# ───────────────────────── 기관 API 직접 추가(선택) ─────────────────────────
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


def ymdhm(v):
    """202612031000 → 2026-12-03 10:00 (기관마다 다른 날짜 형식 통일)"""
    v = str(v or "").strip()
    if re.fullmatch(r"\d{12}", v):
        return f"{v[:4]}-{v[4:6]}-{v[6:8]} {v[8:10]}:{v[10:12]}"
    if re.fullmatch(r"\d{8}", v):
        return f"{v[:4]}-{v[4:6]}-{v[6:8]}"
    return v


def collect_extra(key, now, seen_nos, stats):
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
            if dp.get("end") and fmt == "%Y%m":      # 월 단위 조회(수자원공사 등): 지난달 공고도 함께
                prev = (now.replace(day=1) - timedelta(days=1)).strftime(fmt)
                rows = rows + http_items(src["url"], {**params, dp["end"]: prev})
        except Exception as e:
            print(f"[{src['name']}] 수집 실패: {e}")
            continue
        SAMPLES[src["name"]] = rows[:2]
        g = lambda r, k: str(r.get(f.get(k) or "", "") or "").strip()
        n = 0
        for r in rows:
            no, name = g(r, "no"), g(r, "name")
            if not no or not name or no in seen_nos or (g(r, "g2b") and g(r, "g2b") in seen_nos):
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
            near = any(u in g(r, "org") for u in src.get("local_orgs", []))   # 부산·영남 담당 부대 등
            if not rgn and not near and not any(a in " ".join([name, g(r, "org"), src.get("org_fixed", "")])
                                                for a in CFG.get("region_aliases", [CFG["region"]])):
                continue      # 참가지역 정보가 없는 기관 공고는 부산 관련만
            presmpt, bsis = num(g(r, "presmpt")), num(g(r, "bsis"))
            est = False
            if not bsis and presmpt:
                bsis, est = presmpt * 1.1, True
            lower, lower_src = lower_limit({}, presmpt, (g(r, "org"),))
            method, price_based = method_of({"cntrctCnclsMthdNm": g(r, "method"), "bidNtceNm": name})
            rng = CFG["default_price_range"]
            rec = recommend_rate(stats, g(r, "org"), "", lower) if price_based else None
            out.append({
                "no": no, "ord": "", "name": name, "cat": cat,
                "group": src.get("group") or agency_group(g(r, "org")), "source": src["name"],
                "org": src.get("org_fixed") or (src.get("org_prefix", "") + g(r, "org")).strip(), "demand": "", "posted": g(r, "posted"),
                "close": ymdhm(g(r, "close")), "open": ymdhm(g(r, "open")), "reg_close": ymdhm(g(r, "reg_close")),
                "presmpt": presmpt, "budget": None, "bsis": bsis, "bsis_est": est,
                "range": rng, "lower": lower, "lower_src": lower_src,
                "method": method, "price_based": price_based,
                "prices": bid_prices(bsis, lower, rng, rec) if price_based else None,
                "region": rgn or ("공고문 확인(영남권 발주)" if near else "확인필요"), "license": "공고문 확인",
                "local": any(a in " ".join([rgn, name, g(r, "org")]) for a in CFG.get("region_aliases", [CFG["region"]])),
                "url": g(r, "url") or src.get("detail_url", ""),
            })
            seen_nos.add(no)
            n += 1
        print(f"[{src['name']}] {len(rows)}건 중 {n}건 추가")
    return out


def collect_korail(now, seen_nos, stats):
    """코레일 전자조달 첫 화면의 공개 검색(로그인 불필요)으로 진행 중인 용역 공고"""
    cfg = CFG.get("korail", {})
    if not cfg.get("enabled"):
        return []
    rows = {}
    for kw in cfg.get("keywords", ["설계", "감리", "건설사업관리", "건축"]):
        body = urllib.parse.urlencode({
            "p": json.dumps([{"value_string": kw, "name": "I_DESCRIPTION"}], ensure_ascii=False),
            "fn": json.dumps({"ZFUNCNM": "ZMME_EBID_MAIN_0002"})}).encode()
        try:
            req = urllib.request.Request("https://ebid.korail.com/comnRfc.do", data=body, headers={
                "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
                "X-Requested-With": "XMLHttpRequest", "User-Agent": "Mozilla/5.0",
                "Referer": "https://ebid.korail.com/main.do"})
            with urllib.request.urlopen(req, timeout=30) as r:
                data = json.loads(json.loads(r.read().decode("utf-8", "replace"))["data"])
        except Exception as e:
            print(f"[코레일] '{kw}' 조회 실패: {str(e)[:200]}")
            continue
        for part in data.get("itab", []):
            if isinstance(part.get("value"), list):
                for it in part["value"]:
                    # "입찰" 묶음 = 투찰 진행 중, "개찰" 묶음 = 개찰 결과(지난 공고)라 제외
                    if it.get("gubun") == "입찰" and it.get("zzbidtypecode_t") == "용역":
                        rows[it.get("zzbidinv")] = it
    SAMPLES["코레일"] = list(rows.values())[:2]
    out = []
    lower, lower_src = lower_limit({}, None, ("한국철도공사",))
    for no, it in rows.items():
        name = re.sub(r"\s+", " ", it.get("description", "")).strip()
        if not no or no in seen_nos or "취소공고" in name:
            continue
        cat = classify(name)
        if not cat or excluded(name):
            continue
        if not any(a in name for a in CFG.get("region_aliases", [CFG["region"]])):
            continue      # 코레일은 참가지역을 알 수 없어 부산 관련 공고만
        d, t = it.get("zzbid_edat", ""), it.get("zzbid_etim", "")
        close = f"{d[:4]}-{d[4:6]}-{d[6:8]} {t[:5]}" if len(d) == 8 and d != "00000000" else ""
        if close and parse_dt(close) and parse_dt(close) < now:
            continue
        o, ot = it.get("zzopen_dat", ""), it.get("zzopen_tim", "")
        opn = f"{o[:4]}-{o[4:6]}-{o[6:8]} {ot[:5]}" if len(o) == 8 and o != "00000000" else ""
        out.append({
            "no": no, "ord": it.get("zzstnum", ""), "name": name, "cat": cat,
            "group": "철도", "source": "코레일 전자조달", "org": "한국철도공사", "demand": "",
            "posted": "", "close": close, "open": opn, "reg_close": "",
            "presmpt": None, "budget": None, "bsis": None, "bsis_est": False,
            "range": CFG["default_price_range"], "lower": lower, "lower_src": lower_src,
            "method": it.get("batxt", "") or "확인필요",
            "price_based": False, "prices": None,
            "region": "공고문 확인", "license": "공고문 확인",
            "local": any(a in name for a in CFG.get("region_aliases", [CFG["region"]])),
            "url": "https://ebid.korail.com",
        })
        seen_nos.add(no)
    print(f"[코레일] 용역 {len(rows)}건 중 {len(out)}건 추가")
    return out


def collect_khnp(now, seen_nos, stats):
    """한수원 전자조달(K-Pro) 공개 입찰공고 목록(로그인 불필요, 세션·CSRF 토큰만 받아서 조회)"""
    cfg = CFG.get("khnp", {})
    if not cfg.get("enabled"):
        return []
    ua = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/130 Safari/537.36"}
    try:
        op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        html = op.open(urllib.request.Request("https://ebiz.khnp.co.kr/login.do", headers=ua), timeout=40).read().decode("utf-8", "replace")
        tok = re.search(r'name="_csrf" content="([^"]+)"', html).group(1)
        body = {"to_noti_dt": now.strftime("%Y-%m-%dT15:00:00.000Z"),
                "from_noti_dt": (now - timedelta(days=int(cfg.get("days", 45)))).strftime("%Y-%m-%dT15:00:00.000Z"),
                "rfx_nos": [], "rfx_no": "", "oper_org_cd": [], "timezone": "9",
                "_page": {"manualQuery": False, "page": 1, "size": 1000, "start": 1, "end": 1000}}
        req = urllib.request.Request("https://ebiz.khnp.co.kr/ui/sp/publicpro/bid/findListBidVdByNSMDI.do",
                                     data=json.dumps(body).encode(), headers={
                                         **ua, "Content-Type": "application/json", "Accept": "application/json",
                                         "X-Requested-With": "XMLHttpRequest", "menucode": "TPRO11100", "X-CSRF-TOKEN": tok})
        rows = json.loads(op.open(req, timeout=60).read()).get("content", [])
    except Exception as e:
        print(f"[한수원] 수집 실패: {str(e)[:200]}")
        return []
    SAMPLES["한수원"] = rows[:2]
    ymd = lambda v: (f"20{v[:2]}-{v[3:5]}-{v[6:8]} {v[9:14]}" if v and len(v) >= 14 and v[2] == "/" else "")
    aliases = CFG.get("region_aliases", [CFG["region"]]) + cfg.get("local_words", ["고리", "기장"])
    lower, lower_src = lower_limit({}, None, ("한국수력원자력",))
    out, svc = [], 0
    for it in rows:
        if it.get("item_typ") != "SV":           # 용역만
            continue
        svc += 1
        no = it.get("rfx_no", "")
        name = re.sub(r"\s+", " ", it.get("rfx_tit", "")).strip()
        dept = it.get("bid_chr_dept_nm", "") or ""
        if not no or no in seen_nos or "취소" in name:
            continue
        cat = classify(name)
        if not cat or excluded(name):
            continue
        local = any(a in name or a in dept for a in aliases)
        if not local:
            continue      # 한수원은 참가지역을 목록에서 알 수 없어 부산(고리본부 등) 관련 공고만
        close = ymd(it.get("rfx_close_dt", ""))
        if close and parse_dt(close) and parse_dt(close) < now:
            continue
        out.append({
            "no": no, "ord": str(it.get("rfx_rev", "")), "name": name, "cat": cat,
            "group": "전력·원자력", "source": "한수원 전자조달", "org": "한국수력원자력", "demand": dept,
            "posted": ymd(it.get("noti_dt", "")), "close": close, "open": "", "reg_close": ymd(it.get("bid_part_req_close_dt") or ""),
            "presmpt": None, "budget": None, "bsis": None, "bsis_est": False,
            "range": CFG["default_price_range"], "lower": lower, "lower_src": lower_src,
            "method": it.get("prc_stl_typ_view", "") or "확인필요",
            "price_based": False, "prices": None,
            "region": "공고문 확인", "license": "공고문 확인", "local": True,
            "url": "https://ebiz.khnp.co.kr",
        })
        seen_nos.add(no)
    print(f"[한수원] 공고 {len(rows)}건 중 용역 {svc}건, {len(out)}건 추가")
    return out


def probe(url):
    key = os.environ.get("G2B_API_KEY", "")
    rows = http_items(url, {"serviceKey": key, "numOfRows": 3, "pageNo": 1})
    print(f"{len(rows)}건 수신. 첫 항목의 필드:")
    for k, v in (rows[0] if rows else {}).items():
        print(f"  {k:28s} {str(v)[:60]}")


# ───────────────────────── 저장·알림 ─────────────────────────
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
    cut = (datetime.strptime(today, "%Y-%m-%d") - timedelta(days=60)).strftime("%Y-%m-%d")
    return {k: v for k, v in seen.items() if v >= cut}


def won(v):
    return f"{int(round(v)):,}원" if v else "-"


def track_outcomes(results, stats, now):
    """앱에 띄웠던 공고를 기억해 두었다가, 개찰 뒤 실제 낙찰금액과 추천 투찰금액을 비교"""
    path = DOCS / "tracked.json"
    try:
        tracked = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        tracked = {}
    for r in results:
        rec = (r.get("prices") or {}).get("recommend") or {}
        t = {"name": r["name"], "org": r.get("demand") or r.get("org") or "", "open": r.get("open") or "",
             "url": r.get("url", ""), "ord": r.get("ord") or "000", "source": r.get("source") or "나라장터",
             "presmpt": r.get("presmpt"), "rec_price": rec.get("price"), "rec_rate": rec.get("rate")}
        if r.get("bsis") and r.get("lower") and rec and not r.get("bsis_est"):
            t.update(bsis=r["bsis"], lower=r["lower"])
        tracked[r["no"]] = {**tracked.get(r["no"], {}), **{k: v for k, v in t.items() if v not in (None, "")}}
    recs = stats.get("records", {})
    cut = (now - timedelta(days=30)).strftime("%Y-%m-%d")
    tracked = {k: v for k, v in tracked.items() if (v.get("open") or "9") >= cut}
    path.write_text(json.dumps(tracked, ensure_ascii=False, indent=1), encoding="utf-8")
    out, allres = [], {}
    for no, t in tracked.items():
        rr = recs.get(no)
        allres[no] = dict(t)
        if not rr or not rr.get("win"):
            continue
        a, w = rr["rate"], rr["win"]
        res = {"rate": round(a, 3), "win_rate": w, "winner": rr.get("winner", ""), "cnt": rr.get("cnt"),
               "date": rr.get("date", "")}
        if t.get("bsis") and t.get("lower") and t.get("rec_price"):
            plan = t["bsis"] * a / 100                     # 예정가격
            floor = plan * t["lower"] / 100                # 하한 금액
            amt = rr.get("amt") or plan * w / 100          # 낙찰금액
            if t["rec_price"] < floor:
                verdict = "하한 미달"
            elif t["rec_price"] < amt:
                verdict = "추천가였으면 낙찰"
            else:
                verdict = "낙찰가보다 높음"
            res.update(amt=round(amt), verdict=verdict, plan=round(plan))
            out.append({**t, "no": no, **res})
        elif rr.get("amt"):
            res["amt"] = round(rr["amt"])
        allres[no]["result"] = res
    (DOCS / "results.json").write_text(json.dumps(allres, ensure_ascii=False), encoding="utf-8")
    out.sort(key=lambda x: x.get("open") or x.get("date") or "", reverse=True)
    week = (now - timedelta(days=7)).strftime("%Y-%m-%d")
    return [o for o in out if (o.get("open") or o.get("date") or "9") >= week][:20]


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
            t = r["prices"].get("recommend") or r["prices"]["targets"][len(r["prices"]["targets"]) // 2]
            p = f"\n   투찰 {won(t['price'])} (사정률 {t['rate']}%)" + (" · 추정" if r["bsis_est"] else "")
        reg = f" · 등록마감 {str(r['reg_close'])[:16]}" if r.get("reg_close") else ""
        lines.append(f"• [{r['cat']}·{r['group']}] {r['name']}\n   {r['demand'] or r['org']} · 마감 {r['close'][:16]}{reg}{p}")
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
    if "NOT_REGISTERED" in msg or "등록되지 않은" in msg:
        hints.append("인증키가 아직 활성화되지 않았거나 이 API에 활용신청이 안 된 키입니다. 1~2시간 뒤 다시 실행하세요.")
    elif "SERVICE_ACCESS_DENIED" in msg or "PERMISSION_DENIED" in msg:
        hints.append("이 API에 대한 활용신청 승인 상태를 공공데이터포털 마이페이지에서 확인하세요.")
    elif "조달청 오류" in msg:
        hints.append("조달청 서버가 요청 조건을 거절했습니다. 캡처해서 알려주세요.")
    elif "403" in msg and "(본문 없음)" in msg:
        hints.append("조달청 서버가 해외(GitHub) 접속을 막았을 가능성이 있습니다.")
    elif "401" in msg or "403" in msg:
        hints.append("인증키 값을 확인하세요.")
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
    if os.environ.get("GITHUB_EVENT_NAME") == "schedule":     # 예비 예약(07:17): 오늘 이미 수집했으면 건너뜀
        try:
            if json.loads((DOCS / "data.json").read_text(encoding="utf-8"))["meta"]["updated"].startswith(today):
                print("오늘 수집은 이미 끝났습니다")
                return
        except Exception:
            pass
    key = os.environ.get("G2B_API_KEY")
    if mock:
        api = MockApi()
    else:
        if not key:
            sys.exit("G2B_API_KEY 환경변수(공공데이터포털 인증키)가 필요합니다.")
        api = Api(key, CFG["base_urls"], "입찰공고")

    # 1) 낙찰 통계(추천 사정률) — 실패해도 공고 수집은 계속
    stats = load_stats()
    stats_err = None
    if mock:
        stats = json.loads((ROOT / "tests" / "mock.json").read_text(encoding="utf-8")).get("stats", stats)
    else:
        stats, stats_err = update_stats(key, now, stats)

    # 2) 공고 수집
    error = None
    try:
        results, scanned = collect(api, now, stats)
        if not mock:
            seen_nos = {r["no"] for r in results}
            results += collect_extra(key, now, seen_nos, stats)
            results += collect_korail(now, seen_nos, stats)
            results += collect_khnp(now, seen_nos, stats)
            # 수집 기간(최근 7일 공고)이 지나도 마감 전이면 계속 보이게: 어제 목록에서 이어받기
            try:
                prev = json.loads((DOCS / "data.json").read_text(encoding="utf-8")).get("items", [])
            except Exception:
                prev = []
            have = {r["no"] for r in results}
            # 오늘 목록에서 다시 확인한 공고(기준에 안 맞아 빠진 것)는 이어받지 않음 — 수집 기간이 지난 공고만 유지
            kept = [p for p in prev if p.get("no") not in have and p.get("no") not in SEEN_ALL and not excluded(p.get("name", ""))
                    and parse_dt(p.get("close") or "") and parse_dt(p["close"]) >= now]
            if kept:
                print(f"[이어받기] 어제 목록에서 마감 전 공고 {len(kept)}건 유지")
            results += kept
            # 안전장치: 마감 또는 개찰이 이미 지난 공고는 어떤 수집기에서 왔든 빼기
            def _past(r):
                for k in ("close", "open"):
                    d = parse_dt(r.get(k) or "")
                    if d and d < now:
                        return True
                return False
            gone = [r["name"] for r in results if _past(r)]
            if gone:
                print(f"[안전장치] 지난 공고 {len(gone)}건 제외: {gone[:3]}")
            results = [r for r in results if not _past(r)]
            # 같은 공고가 두 목록(예: 국방 시설·용역)에서 겹치면 하나만
            uniq = {}
            for r in results:
                uniq.setdefault((re.sub(r"\s+", "", r["name"]), r.get("org", "")), r)
            results = list(uniq.values())
            results.sort(key=lambda x: x["close"] or "9")
    except Exception as e:
        error = explain(str(e))
        print("::error::수집 실패 - " + error)
        results, scanned = previous_items(now), 0
    seen = merge_history(results, today)
    outcomes = track_outcomes(results, stats, now) if not mock else []
    meta = {"updated": now.strftime("%Y-%m-%d %H:%M"), "scanned": scanned,
            "count": len(results), "new": sum(r["new"] for r in results),
            "region": CFG["region"], "calls": api.calls, "error": error,
            "stats_n": len(stats.get("records", {})),
            "stats_error": explain(stats_err) if stats_err else None,
            "groups": {g: sum(1 for r in results if r["group"] == g)
                       for g in [x["name"] for x in CFG["agency_groups"]] + ["기타"]}}
    DOCS.mkdir(exist_ok=True)
    (DOCS / "data.json").write_text(json.dumps({"meta": meta, "items": results, "seen": seen, "outcomes": outcomes},
                                               ensure_ascii=False, indent=1), encoding="utf-8")
    if not mock:
        (DOCS / "stats.json").write_text(json.dumps(stats, ensure_ascii=False), encoding="utf-8")
        (DOCS / "api_sample.json").write_text(json.dumps(SAMPLES, ensure_ascii=False, indent=1), encoding="utf-8")
    tpl = (ROOT / "template.html").read_text(encoding="utf-8")
    html = tpl.replace("/*__DATA__*/null", json.dumps({"meta": meta, "items": results, "outcomes": outcomes},
                                                      ensure_ascii=False))
    (DOCS / "index.html").write_text(html, encoding="utf-8")
    print(f"전체 {scanned}건 중 대상 {len(results)}건 (신규 {meta['new']}건), "
          f"API 호출 {api.calls}회, 사정률 통계 {meta['stats_n']}건")
    if not mock and not os.environ.get("SKIP_NOTIFY"):
        page = os.environ.get("PAGE_URL", "")
        telegram(results, page, error)
        try:
            import kakao
            kakao.notify(results, meta, page, parse_dt, now)
        except ImportError as e:
            print("카카오 모듈 없음:", e)
        try:
            import ntfy
            ntfy.notify(results, meta, page, parse_dt, now)
        except ImportError as e:
            print("ntfy 모듈 없음:", e)


if __name__ == "__main__":
    main()
