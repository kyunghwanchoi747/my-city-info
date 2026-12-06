"""변동성 국면 그리드 — 실시간 모의투자 봇 (실제 주문 기능 없음).

업비트 1분봉을 받아 engine.py로 가상 체결한다. 재시작해도 상태(state/)를 이어받는다.

  python bot.py

출력
  state/state.json   현재 잔고·그리드·국면 (재시작용)
  state/trades.csv   모든 매매와 '왜' (사유)
  state/status.json  최신 현황 (가격, 자산, 수익률)
  state/bot.log      전체 로그
"""
from __future__ import annotations

import csv
import json
import logging
import math
import time
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pyupbit

import config as C
from engine import Engine, State

KST = ZoneInfo("Asia/Seoul")
DIR = Path(__file__).resolve().parent / "state"
DIR.mkdir(exist_ok=True)
STATE, TRADES, STATUS = DIR / "state.json", DIR / "trades.csv", DIR / "status.json"
POLL_SEC = 20

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s",
                    handlers=[logging.StreamHandler(), logging.FileHandler(DIR / "bot.log")])
logging.Formatter.converter = lambda *a: datetime.now(KST).timetuple()  # 로그 시간을 한국시간으로
log = logging.getLogger("bot").info


def now_kst() -> datetime:
    return datetime.now(KST).replace(tzinfo=None)


def trading_day(t: datetime) -> str:
    return (t - timedelta(hours=9)).strftime("%Y-%m-%d")


def daily_vol(day: str) -> float | None:
    """오늘(day) 09:00 기준, 어제까지 완성된 일봉 종가로 계산한 20일 연환산 변동성."""
    df = pyupbit.get_ohlcv(C.TICKER, interval="day", count=C.VOL_WINDOW + 5)
    if df is None or df.index[-1].strftime("%Y-%m-%d") != day:
        return None  # 오늘 일봉이 아직 생성되지 않음
    closes = df["close"].iloc[:-1]  # 진행 중인 오늘 캔들 제외
    r = np.log(closes).diff().dropna().iloc[-C.VOL_WINDOW:]
    return float(r.std() * math.sqrt(365))


def load() -> tuple[Engine, str | None]:
    if STATE.exists():
        d = json.loads(STATE.read_text())
        last_ts = d.pop("_last_candle", None)
        return Engine(State(**d), log=log), last_ts
    return Engine(log=log), None


def save(eng: Engine, last_ts: str, price: float) -> None:
    d = eng.state_dict()
    d["_last_candle"] = last_ts
    STATE.write_text(json.dumps(d, ensure_ascii=False, indent=1))
    if eng.trades:
        new = not TRADES.exists()
        with TRADES.open("a", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(eng.trades[0].keys()))
            if new:
                w.writeheader()
            w.writerows(eng.trades)
        eng.trades.clear()
    eq = eng.equity(price)
    s = eng.s
    STATUS.write_text(json.dumps({
        "updated": now_kst().strftime("%Y-%m-%d %H:%M:%S"), "price": price,
        "equity": round(eq), "return": f"{eq / C.START_CASH - 1:+.2%}", "max_drawdown": f"{s.max_dd:.2%}",
        "cash": round(s.cash), "coin": s.coin, "vol20": f"{s.vol:.0%}", "regime": s.regime,
        "grid_on": s.grid_on, "grid_filled": sum(1 for sl in eng._slots() if sl.qty > 0) if s.grid_on else 0,
        "halted_month": s.halted, "macro_cap": C.MACRO_CAP,
    }, ensure_ascii=False, indent=1))


def main() -> None:
    eng, last_ts = load()
    log(f"모의투자 시작/재개 | 자산 {eng.equity(pyupbit.get_current_price(C.TICKER) or 0):,.0f}원 "
        f"| 다이얼 {C.MACRO_CAP:.0%} | 고변동 기준 {C.VOL_HIGH:.0%}")
    last_status_hour = None
    while True:
        try:
            t = now_kst()
            day = trading_day(t)
            minute = t.replace(second=0, microsecond=0)
            if last_ts is None:
                last_ts = str(minute - timedelta(minutes=1))

            if eng.s.day != day:
                vol = daily_vol(day)
                px = pyupbit.get_current_price(C.TICKER)
                if vol is None or px is None:
                    time.sleep(10)
                    continue
                eng.on_day(t.strftime("%Y-%m-%d %H:%M:%S"), day, vol, px)

            df = pyupbit.get_ohlcv(C.TICKER, interval="minute1", count=200)
            if df is None:
                time.sleep(POLL_SEC)
                continue
            done = df[(df.index < minute) & (df.index > last_ts)]  # 완성된 새 1분봉만
            for ts, row in done.iterrows():
                if trading_day(ts.to_pydatetime()) != eng.s.day:
                    break  # 날이 바뀌었으면 먼저 on_day 처리
                eng.on_candle(str(ts), row.open, row.high, row.low, row.close)
                last_ts = str(ts)
            price = float(df.close.iloc[-1])
            save(eng, last_ts, price)

            if t.hour != last_status_hour:  # 매시 현황 로그
                last_status_hour = t.hour
                st = json.loads(STATUS.read_text())
                log(f"현황 | 가격 {price:,.0f} | 자산 {st['equity']:,}원 ({st['return']}) | {st['regime']} "
                    f"| 그리드 {'가동 ' + str(st['grid_filled']) + '/10칸 보유' if st['grid_on'] else '대기'}")
        except Exception as e:  # 네트워크 오류 등으로 멈추지 않게
            log(f"오류: {e!r}")
            time.sleep(30)
        time.sleep(POLL_SEC)


if __name__ == "__main__":
    main()
