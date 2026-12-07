#!/usr/bin/env python3
"""CGV 용산아이파크몰 IMAX '듄: 파트 3' 예매 오픈 텔레그램 알리미.

GitHub Actions에서 5분마다 실행되어 CGV 상영시간표를 확인하고,
새 날짜나 새 회차가 열리면 텔레그램으로 알려 준다.
이미 본 회차는 state.json에 저장해 같은 알림을 두 번 보내지 않는다.

환경 변수
  TELEGRAM_BOT_TOKEN  (필수) 봇 토큰
  TELEGRAM_CHAT_ID    (필수) 알림 받을 chat ID
  SITE_NO             극장 코드, 기본 0013 (CGV 용산아이파크몰)
  MOVIE_KEYWORD       영화명 키워드, 기본 "듄: 파트 3" (공백·기호 무시하고 비교)
  SCREEN_KEYWORD      상영관 키워드, 기본 "IMAX"
  DAYS_AHEAD          날짜 목록 API가 안 될 때 오늘부터 며칠 뒤까지 볼지, 기본 30
"""

from __future__ import annotations

import datetime as dt
import json
import os
import random
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

KST = dt.timezone(dt.timedelta(hours=9))
BASE = "https://cgv.co.kr"
BOOK_URL = "https://cgv.co.kr/cnm/movieBook/cinema"
STATE_FILE = Path(__file__).with_name("state.json")

SITE_NO = os.environ.get("SITE_NO", "0013")
MOVIE_KEYWORD = os.environ.get("MOVIE_KEYWORD", "듄: 파트 3")
SCREEN_KEYWORD = os.environ.get("SCREEN_KEYWORD", "IMAX")
DAYS_AHEAD = int(os.environ.get("DAYS_AHEAD", "30"))
BLOCK_ALERT_AFTER = 3  # 연속 몇 번 막히면 텔레그램으로 알려줄지

CHROME_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
HEADERS = {
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "ko-KR,ko;q=0.9,en-US;q=0.8,en;q=0.7",
    "Referer": BOOK_URL,
    "Origin": BASE,
    "Sec-Fetch-Dest": "empty",
    "Sec-Fetch-Mode": "cors",
    "Sec-Fetch-Site": "same-origin",
}


class Blocked(Exception):
    """CGV가 403/429 등으로 요청을 거절함."""


# ---------------------------------------------------------------- HTTP

try:  # Chrome TLS 지문을 흉내내 Cloudflare 차단을 피한다
    from curl_cffi import requests as cffi_requests

    _session = cffi_requests.Session(impersonate="chrome")
except Exception:  # curl_cffi가 없으면 표준 라이브러리로
    _session = None


def http_get_json(path: str, params: dict) -> object:
    url = f"{BASE}{path}?{urllib.parse.urlencode(params)}"
    if _session is not None:
        r = _session.get(url, headers=HEADERS, timeout=20)
        status, body = r.status_code, r.text
    else:
        req = urllib.request.Request(url, headers={**HEADERS, "User-Agent": CHROME_UA})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                status, body = r.status, r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            status, body = e.code, ""
    if status in (403, 429, 503):
        raise Blocked(f"HTTP {status} {path}")
    if status != 200:
        raise RuntimeError(f"HTTP {status} {path}")
    try:
        return json.loads(body)
    except json.JSONDecodeError:
        # Cloudflare 차단 페이지는 HTML로 온다
        raise Blocked(f"JSON 아님 (차단 페이지일 수 있음) {path}")


# ---------------------------------------------------------------- 파싱

def norm(s: str) -> str:
    """공백·기호를 지우고 대문자로: '듄: 파트 3' -> '듄파트3'."""
    return re.sub(r"[^0-9A-Za-z가-힣]", "", s).upper()


KNOWN_TIME_KEYS = ("scnsrtTm", "scnSrtTm", "scnsStrtTm", "strtTm", "srtTm", "startTime", "playStartTime")
TIME_KEY = re.compile(r"(srt|strt|start|begin).*(tm|time)$", re.I)
END_KEY = re.compile(r"end", re.I)


def _start_time(d: dict) -> str | None:
    keys = [k for k in KNOWN_TIME_KEYS if k in d] + list(d)
    for k in keys:
        v = d[k]
        if not isinstance(v, (str, int)) or END_KEY.search(k):
            continue
        if TIME_KEY.search(k):
            s = str(v).replace(":", "")
            if re.fullmatch(r"\d{3,4}", s):
                s = s.zfill(4)
                return f"{s[:2]}:{s[2:]}"
    return None


def _seats(d: dict) -> str | None:
    for k in ("frSeatCnt", "remainSeatCnt", "rmndSeatCnt", "seatRemainCnt"):
        if k in d:
            return str(d[k])
    return None


def extract_sessions(payload: object, movie_kw: str, screen_kw: str) -> list[dict]:
    """응답 JSON을 훑어 영화·상영관 키워드에 맞는 회차를 찾는다.

    CGV 비공식 API의 키 이름이 바뀌어도 버티도록, 특정 키에 기대지 않고
    '시작 시간이 있는 객체'를 회차로 보고, 그 객체와 상위 객체들의 문자열
    값에 영화명·상영관명 키워드가 들어 있는지로 판단한다.
    """
    mk, sk = norm(movie_kw), norm(screen_kw)
    found: list[dict] = []

    def walk(obj, ctx: list[str]):
        if isinstance(obj, dict):
            own = [str(v) for v in obj.values() if isinstance(v, str)]
            here = ctx + own
            t = _start_time(obj)
            if t:
                blob = norm(" ".join(here))
                if mk in blob and sk in blob:
                    screen = next((s for s in own if sk in norm(s)), None) or next(
                        (s for s in ctx if sk in norm(s)), screen_kw
                    )
                    found.append({"time": t, "screen": screen, "seats": _seats(obj)})
            for v in obj.values():
                if isinstance(v, (dict, list)):
                    walk(v, here)
        elif isinstance(obj, list):
            for v in obj:
                walk(v, ctx)

    walk(payload, [])
    # 중복 제거
    uniq = {(f["time"], f["screen"]): f for f in found}
    return sorted(uniq.values(), key=lambda f: f["time"])


def extract_dates(payload: object) -> list[str]:
    dates = set()

    def walk(obj):
        if isinstance(obj, dict):
            obj = list(obj.values())
        if isinstance(obj, list):
            for v in obj:
                walk(v)
        elif isinstance(obj, str) and re.fullmatch(r"20\d{6}", obj):
            dates.add(obj)

    walk(payload)
    return sorted(dates)


# ---------------------------------------------------------------- CGV

def open_dates() -> list[str]:
    today = dt.datetime.now(KST).strftime("%Y%m%d")
    try:
        data = http_get_json(
            "/api/v1/booking/searchSiteScnscYmdListBySite",
            {"coCd": "A420", "siteNo": SITE_NO},
        )
        dates = [d for d in extract_dates(data) if d >= today]
        if dates:
            return dates
    except Blocked:
        raise
    except Exception as e:
        print(f"[info] 날짜 목록 API 실패, 날짜를 직접 훑습니다: {e}")
    start = dt.datetime.now(KST).date()
    return [(start + dt.timedelta(days=i)).strftime("%Y%m%d") for i in range(DAYS_AHEAD)]


def sessions_on(date: str) -> list[dict]:
    data = http_get_json(
        "/api/v1/booking/searchMovScnInfo",
        {"coCd": "A420", "siteNo": SITE_NO, "scnYmd": date, "rtctlScopCd": "08"},
    )
    return extract_sessions(data, MOVIE_KEYWORD, SCREEN_KEYWORD)


# ---------------------------------------------------------------- 텔레그램

def telegram(text: str) -> None:
    token = os.environ["TELEGRAM_BOT_TOKEN"]
    chat_id = os.environ["TELEGRAM_CHAT_ID"]
    body = urllib.parse.urlencode(
        {"chat_id": chat_id, "text": text, "disable_web_page_preview": "true"}
    ).encode()
    req = urllib.request.Request(f"https://api.telegram.org/bot{token}/sendMessage", data=body)
    with urllib.request.urlopen(req, timeout=20) as r:
        if r.status != 200:
            raise RuntimeError(f"텔레그램 전송 실패: HTTP {r.status}")


WEEKDAY = "월화수목금토일"


def fmt_date(ymd: str) -> str:
    d = dt.datetime.strptime(ymd, "%Y%m%d")
    return f"{d.month}/{d.day}({WEEKDAY[d.weekday()]})"


def fmt_sessions(sessions: list[dict]) -> str:
    parts = []
    for s in sessions:
        seat = f" 잔여 {s['seats']}" if s.get("seats") not in (None, "") else ""
        parts.append(f"{s['time']}{seat}")
    return ", ".join(parts)


# ---------------------------------------------------------------- 메인

def load_state() -> dict:
    if STATE_FILE.exists():
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    return {"initialized": False, "seen": {}, "block_streak": 0, "block_alerted": False}


def save_state(state: dict) -> None:
    STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                          encoding="utf-8")


def main() -> int:
    state = load_state()
    today = dt.datetime.now(KST).strftime("%Y%m%d")

    try:
        current: dict[str, list[dict]] = {}
        for date in open_dates():
            ss = sessions_on(date)
            if ss:
                current[date] = ss
            time.sleep(0.6 + random.random() * 0.6)
    except Blocked as e:
        state["block_streak"] = state.get("block_streak", 0) + 1
        print(f"[warn] CGV가 요청을 막았습니다 ({state['block_streak']}회 연속): {e}")
        if state["block_streak"] >= BLOCK_ALERT_AFTER and not state.get("block_alerted"):
            telegram(
                "⚠️ CGV가 GitHub 서버의 접속을 막고 있어요 "
                f"({state['block_streak']}회 연속). 알림이 멈춘 상태입니다.\n"
                "README의 '접속이 막힐 때' 항목을 확인해 주세요."
            )
            state["block_alerted"] = True
        save_state(state)
        return 0

    if state.get("block_alerted"):
        telegram("✅ CGV 접속이 다시 정상이에요. 감시를 이어갑니다.")
    state["block_streak"], state["block_alerted"] = 0, False

    seen: dict[str, list[str]] = state.get("seen", {})
    new_dates, new_times = {}, {}
    for date, ss in current.items():
        known = set(seen.get(date, []))
        fresh = [s for s in ss if f"{s['time']}|{s['screen']}" not in known]
        if not fresh:
            continue
        (new_times if date in seen else new_dates)[date] = fresh
        seen[date] = sorted(known | {f"{s['time']}|{s['screen']}" for s in ss})

    # 지난 날짜는 정리
    state["seen"] = {d: v for d, v in seen.items() if d >= today}

    if not state.get("initialized"):
        dates = sorted(current)
        summary = (
            f"{fmt_date(dates[0])} ~ {fmt_date(dates[-1])} ({len(dates)}일) 열려 있음"
            if dates else "아직 열린 회차 없음"
        )
        telegram(
            f"🎬 감시를 시작했어요: CGV 용산아이파크몰 {SCREEN_KEYWORD} · {MOVIE_KEYWORD}\n"
            f"현재: {summary}\n이제부터 새 날짜·새 회차가 열리면 알려드릴게요."
        )
        state["initialized"] = True
    elif new_dates or new_times:
        lines = []
        if new_dates:
            lines.append(f"🚨 용아맥 '{MOVIE_KEYWORD}' 새 날짜 예매 오픈!")
            for d in sorted(new_dates):
                lines.append(f"• {fmt_date(d)}: {fmt_sessions(new_dates[d])}")
        if new_times:
            lines.append(("\n" if lines else "") + "➕ 기존 날짜에 회차 추가")
            for d in sorted(new_times):
                lines.append(f"• {fmt_date(d)}: {fmt_sessions(new_times[d])}")
        lines.append(f"\n예매: {BOOK_URL}")
        telegram("\n".join(lines))
        print("\n".join(lines))
    else:
        print(f"[ok] 변화 없음 (열린 날짜 {len(current)}일)")

    save_state(state)
    return 0


if __name__ == "__main__":
    sys.exit(main())
