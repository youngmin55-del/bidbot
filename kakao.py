"""
카카오톡 '나에게 보내기' 알림

필요한 GitHub Secrets
  KAKAO_REST_KEY       카카오 개발자 앱의 REST API 키
  KAKAO_CLIENT_SECRET  (선택) 앱에서 Client Secret을 '사용함'으로 둔 경우만

처음 연결:  Actions → 매일 아침 입찰공고 수집 → Run workflow → 'kakao_code' 칸에 인증 코드 입력
  → 토큰을 받아 암호화해서 저장소의 .kakao_token 에 보관하고, 시험 메시지를 보냄
이후: 매일 자동으로 토큰을 갱신(카카오가 새 갱신 토큰을 주면 바꿔 저장)하므로 다시 로그인할 필요 없음
"""
import base64
import hashlib
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent
TOKEN_FILE = ROOT / ".kakao_token"
AUTH = "https://kauth.kakao.com/oauth/token"
SEND = "https://kapi.kakao.com/v2/api/talk/memo/default/send"
WEEK = "월화수목금토일"


def _fernet():
    from cryptography.fernet import Fernet
    seed = (os.environ.get("KAKAO_REST_KEY", "").strip() + os.environ.get("G2B_API_KEY", "").strip()).encode()
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(seed).digest()))


def _post(url, data, token=None):
    req = urllib.request.Request(url, data=urllib.parse.urlencode(data).encode(),
                                 headers={"Content-Type": "application/x-www-form-urlencoded;charset=utf-8",
                                          **({"Authorization": f"Bearer {token}"} if token else {})})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"카카오 오류 {e.code}: {e.read().decode('utf-8', 'replace')[:300]}")


def _client():
    d = {"client_id": os.environ["KAKAO_REST_KEY"].strip()}
    if os.environ.get("KAKAO_CLIENT_SECRET", "").strip():
        d["client_secret"] = os.environ["KAKAO_CLIENT_SECRET"].strip()
    return d


def save_refresh(token):
    TOKEN_FILE.write_text(_fernet().encrypt(token.encode()).decode())


def load_refresh():
    if TOKEN_FILE.exists():
        return _fernet().decrypt(TOKEN_FILE.read_text().strip().encode()).decode()
    return None


def connect(code, redirect_uri):
    """인증 코드 → 토큰 발급 → 갱신 토큰 암호화 저장"""
    res = _post(AUTH, {"grant_type": "authorization_code", **_client(),
                       "redirect_uri": redirect_uri, "code": code.strip()})
    save_refresh(res["refresh_token"])
    return res["access_token"]


def access_token():
    rt = load_refresh()
    if not rt:
        return None
    res = _post(AUTH, {"grant_type": "refresh_token", **_client(), "refresh_token": rt})
    if res.get("refresh_token"):          # 만료가 가까우면 카카오가 새 갱신 토큰을 줌 → 교체 저장
        save_refresh(res["refresh_token"])
    return res["access_token"]


def send(token, template):
    return _post(SEND, {"template_object": json.dumps(template, ensure_ascii=False)}, token)


def _day(dt):
    return f"{dt.month}/{dt.day}({WEEK[dt.weekday()]})"


def _won(v):
    return f"{int(round(v)):,}원" if v else ""


def messages(results, meta, page_url, parse_dt, now):
    link = {"web_url": page_url, "mobile_web_url": page_url}
    if meta.get("error"):
        return [{"object_type": "text", "link": link, "button_title": "앱 열기",
                 "text": f"[디엘에스건축사사무소 입찰시스템] {_day(now)}\n오늘 공고 수집에 실패했습니다.\n{meta['error'][:120]}"}]
    lines = [f"[디엘에스건축사사무소 입찰시스템] {_day(now)}"]
    for i in range(3):
        d = (now + timedelta(days=i)).date()
        reg = sum(1 for r in results if parse_dt(str(r.get("reg_close") or "")) and parse_dt(str(r["reg_close"])).date() == d)
        bid = sum(1 for r in results if parse_dt(r.get("close")) and parse_dt(r["close"]).date() == d)
        lines.append(f"{'오늘' if i == 0 else _day(now + timedelta(days=i))} 등록 {reg} · 투찰 {bid}")
    new = [r for r in results if r.get("new")]
    lines.append(f"신규 {len(new)}건 / 진행 {len(results)}건")
    out = [{"object_type": "text", "text": "\n".join(lines)[:200], "link": link, "button_title": "공고 보기"}]

    def desc(r):
        p = r.get("prices") or {}
        t = p.get("recommend") or (p["targets"][len(p["targets"]) // 2] if p.get("targets") else {})
        when = str(r.get("reg_close") or r.get("close") or "")[5:16].replace("-", "/")
        head = f"{'등록' if r.get('reg_close') else '마감'} {when}"
        return (head + (f" · {_won(t.get('price'))}" if t and t.get("price") else ""))[:60]

    if len(new) >= 2:
        icon = page_url.rstrip("/") + "/icon-512.png"
        out.append({
            "object_type": "list",
            "header_title": f"신규 공고 {len(new)}건" + (" (앞 3건)" if len(new) > 3 else ""),
            "header_link": link,
            "contents": [{"title": r["name"][:40], "description": desc(r), "image_url": icon,
                          "image_width": 120, "image_height": 120, "link": link} for r in new[:3]],
            "buttons": [{"title": "전체 보기", "link": link}],
        })
    elif len(new) == 1:
        r = new[0]
        out.append({"object_type": "text", "link": link, "button_title": "공고 보기",
                    "text": f"[신규] {r['name']}\n{r.get('demand') or r.get('org')}\n{desc(r)}"[:200]})
    return out


def notify(results, meta, page_url, parse_dt, now):
    """매일 알림. 설정이 없으면 조용히 건너뜀"""
    if not os.environ.get("KAKAO_REST_KEY"):
        return
    try:
        code = os.environ.get("KAKAO_CODE", "").strip()
        if code:
            token = connect(code, page_url.rstrip("/") + "/kakao.html")
            send(token, {"object_type": "text", "link": {"web_url": page_url, "mobile_web_url": page_url},
                         "button_title": "앱 열기",
                         "text": "[디엘에스건축사사무소 입찰시스템] 카카오톡 연결 완료!\n내일부터 매일 아침 공고 요약을 보내드립니다."})
        else:
            token = access_token()
            if not token:
                print("카카오: 아직 연결 전입니다(.kakao_token 없음).")
                return
        for m in messages(results, meta, page_url, parse_dt, now):
            send(token, m)
        print("카카오톡 알림 전송 완료")
    except Exception as e:
        print(f"::warning::카카오톡 알림 실패 - {e}")


def early_connect():
    """처음 연결할 때만: 인증 코드(10분 유효)를 수집 전에 바로 토큰으로 바꿔 저장하고 시험 메시지 발송"""
    code = os.environ.get("KAKAO_CODE", "").strip()
    page = os.environ.get("PAGE_URL", "")
    if not code:
        return
    k = os.environ.get("KAKAO_REST_KEY", "")
    print(f"점검: REST 키 {len(k.strip())}자(정상 32자), 앞뒤 공백 {'있음' if k != k.strip() else '없음'}, "
          f"영문숫자만 {'예' if k.strip().isalnum() else '아니오'}, 인증코드 {len(code)}자")
    token = connect(code, page.rstrip("/") + "/kakao.html")
    send(token, {"object_type": "text", "link": {"web_url": page, "mobile_web_url": page},
                 "button_title": "앱 열기",
                 "text": "[디엘에스건축사사무소 입찰시스템] 카카오톡 연결 완료!\n10분쯤 뒤 오늘 공고 요약이 이어서 옵니다.\n내일부터는 매일 아침 7시 전후로 보내드립니다."})
    print("카카오톡 연결 완료, 시험 메시지 발송")


if __name__ == "__main__":
    early_connect()
