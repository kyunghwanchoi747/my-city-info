"""변동성 돌파 자동매매 (기본값: 모의투자).

백테스트와 같은 규칙으로 실시간 시세를 보며 매매한다.
- 매일 09:00(KST) 직후: 보유분 전량 매도 → 오늘 목표가·필터·비중 계산
- 장중: 현재가 ≥ 목표가이면 1회 매수 (하루 최대 1회)
- 월초 대비 자산이 MONTHLY_STOP 이하로 떨어지면 그달은 매매 중지

실행
  python live.py                 # 모의투자 (가상 잔고, 실제 주문 없음)
  LIVE=1 python live.py          # 실전 주문 (UPBIT_ACCESS / UPBIT_SECRET 필요)

환경변수
  UPBIT_ACCESS, UPBIT_SECRET     업비트 API 키 (출금 권한 없이 발급, IP 제한 설정 권장)
  TELEGRAM_TOKEN, TELEGRAM_CHAT  텔레그램 알림 (선택)
  PAPER_CASH                     모의투자 시작 자금 (기본 1,000,000원)
"""
from __future__ import annotations

import json
import logging
import os
import time
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pyupbit
import requests

# ── 설정 (백테스트에서 검증한 값으로 맞출 것) ────────────────────────────
TICKER = "KRW-BTC"
K = 0.5
MA_WINDOW = 5
USE_MA_FILTER = True
TARGET_VOL = 0.03
MAX_SIZE = 0.99
FEE = 0.0005
PAPER_SLIPPAGE = 0.0005
MONTHLY_STOP = -0.10        # 월초 대비 -10%면 그달 매매 중지
MIN_ORDER_KRW = 5_000       # 업비트 최소 주문 금액
POLL_SEC = 1.0
# ───────────────────────────────────────────────────────────────────

LIVE = os.getenv("LIVE") == "1"
KST = ZoneInfo("Asia/Seoul")
STATE_FILE = Path(__file__).parent / "state" / ("live.json" if LIVE else "paper.json")

logging.basicConfig(
    level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
    handlers=[logging.StreamHandler(),
              logging.FileHandler(Path(__file__).parent / ("live.log" if LIVE else "paper.log"))],
)
log = logging.getLogger("vb")


def notify(msg: str) -> None:
    log.info(msg)
    token, chat = os.getenv("TELEGRAM_TOKEN"), os.getenv("TELEGRAM_CHAT")
    if token and chat:
        try:
            requests.post(f"https://api.telegram.org/bot{token}/sendMessage",
                          data={"chat_id": chat, "text": f"[{'LIVE' if LIVE else 'PAPER'}] {msg}"},
                          timeout=5)
        except requests.RequestException as e:
            log.warning("텔레그램 전송 실패: %s", e)


def trading_day(now: datetime) -> str:
    """업비트 일봉 기준 날짜 (09:00에 하루가 바뀜)."""
    return (now - timedelta(hours=9)).strftime("%Y-%m-%d")


# ── 계좌 (모의/실전 공통 인터페이스) ─────────────────────────────────
class PaperAccount:
    def __init__(self, state: dict):
        self.s = state
        self.s.setdefault("krw", float(os.getenv("PAPER_CASH", 1_000_000)))
        self.s.setdefault("coin", 0.0)

    def krw(self) -> float:
        return self.s["krw"]

    def coin(self) -> float:
        return self.s["coin"]

    def buy(self, krw_amount: float, price: float) -> None:
        fill = price * (1 + PAPER_SLIPPAGE)
        self.s["coin"] += krw_amount * (1 - FEE) / fill
        self.s["krw"] -= krw_amount
        log.info("모의 매수 체결가 %.0f", fill)

    def sell_all(self, price: float) -> None:
        fill = price * (1 - PAPER_SLIPPAGE)
        self.s["krw"] += self.s["coin"] * fill * (1 - FEE)
        self.s["coin"] = 0.0
        log.info("모의 매도 체결가 %.0f", fill)


class LiveAccount:
    def __init__(self):
        access, secret = os.getenv("UPBIT_ACCESS"), os.getenv("UPBIT_SECRET")
        if not access or not secret:
            raise SystemExit("UPBIT_ACCESS / UPBIT_SECRET 환경변수가 필요합니다.")
        self.u = pyupbit.Upbit(access, secret)
        self.currency = TICKER.split("-")[1]

    def krw(self) -> float:
        return float(self.u.get_balance("KRW") or 0)

    def coin(self) -> float:
        return float(self.u.get_balance(self.currency) or 0)

    def buy(self, krw_amount: float, price: float) -> None:
        r = self.u.buy_market_order(TICKER, krw_amount)
        log.info("실전 매수 응답: %s", r)
        if not r or "error" in r:
            raise RuntimeError(f"매수 실패: {r}")

    def sell_all(self, price: float) -> None:
        vol = self.coin()
        if vol * price < MIN_ORDER_KRW:
            return
        r = self.u.sell_market_order(TICKER, vol)
        log.info("실전 매도 응답: %s", r)
        if not r or "error" in r:
            raise RuntimeError(f"매도 실패: {r}")


# ── 상태 저장 ──────────────────────────────────────────────────────
def load_state() -> dict:
    if STATE_FILE.exists():
        return json.loads(STATE_FILE.read_text())
    return {}


def save_state(s: dict) -> None:
    STATE_FILE.parent.mkdir(exist_ok=True)
    STATE_FILE.write_text(json.dumps(s, ensure_ascii=False, indent=2))


# ── 전략 계산 ──────────────────────────────────────────────────────
def plan_today(day: str) -> dict | None:
    """오늘 목표가·필터·비중 계산. 오늘 캔들이 아직 안 만들어졌으면 None."""
    df = pyupbit.get_ohlcv(TICKER, interval="day", count=MA_WINDOW + 3)
    if df is None or len(df) < MA_WINDOW + 2:
        return None
    if df.index[-1].strftime("%Y-%m-%d") != day:
        return None  # 09:00 직후 아직 새 캔들이 없을 수 있음
    today, yday = df.iloc[-1], df.iloc[-2]
    ma = df["close"].iloc[-1 - MA_WINDOW:-1].mean()   # 어제까지 MA_WINDOW일 종가 평균
    rng = yday["high"] - yday["low"]
    range_pct = rng / yday["close"]
    return {
        "target": float(today["open"] + K * rng),
        "filter_ok": bool(yday["close"] > ma) or not USE_MA_FILTER,
        "size": float(MAX_SIZE if range_pct <= 0 else min(MAX_SIZE, TARGET_VOL / range_pct)),
        "open": float(today["open"]), "ma": float(ma), "yday_close": float(yday["close"]),
    }


def main() -> None:
    state = load_state()
    acct = LiveAccount() if LIVE else PaperAccount(state)
    notify(f"시작: {TICKER} k={K} MA{MA_WINDOW} {'실전' if LIVE else '모의'}")

    while True:
        try:
            now = datetime.now(KST)
            day, month = trading_day(now), trading_day(now)[:7]
            price = pyupbit.get_current_price(TICKER)
            if price is None:
                time.sleep(POLL_SEC)
                continue
            equity = acct.krw() + acct.coin() * price

            # 새 달: 월초 자산 기록
            if state.get("month") != month:
                state.update(month=month, month_start_equity=equity, halted=False)
                save_state(state)

            # 새 날: 보유분 청산 → 오늘 계획 수립
            if state.get("day") != day:
                if acct.coin() * price >= MIN_ORDER_KRW:
                    acct.sell_all(price)
                    equity = acct.krw()
                    notify(f"청산 완료. 자산 {equity:,.0f}원")
                plan = plan_today(day)
                if plan is None:
                    time.sleep(5)
                    continue
                state.update(day=day, plan=plan, bought=False)
                save_state(state)
                notify(f"{day} 목표가 {plan['target']:,.0f} / 필터 {'통과' if plan['filter_ok'] else '미통과'}"
                       f" / 비중 {plan['size']:.0%}")

            # 월간 손실 한도
            pnl = equity / state["month_start_equity"] - 1
            if not state.get("halted") and pnl <= MONTHLY_STOP:
                state["halted"] = True
                save_state(state)
                notify(f"월간 손실 {pnl:.1%} → 이번 달 매매 중지")

            plan = state["plan"]
            if (not state["bought"] and not state.get("halted") and plan["filter_ok"]
                    and price >= plan["target"]):
                amount = acct.krw() * plan["size"] * (1 - FEE)
                if amount >= MIN_ORDER_KRW:
                    acct.buy(amount, price)
                    notify(f"매수 {amount:,.0f}원 @ {price:,.0f} (목표가 {plan['target']:,.0f})")
                state["bought"] = True
                save_state(state)

        except Exception as e:  # 네트워크/거래소 오류로 봇이 죽지 않도록
            notify(f"오류: {e!r}")
            time.sleep(10)
        time.sleep(POLL_SEC)


if __name__ == "__main__":
    main()
