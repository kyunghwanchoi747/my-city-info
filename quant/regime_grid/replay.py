"""과거 데이터 재생 테스트: 실전 엔진(engine.py)에 과거 1시간봉을 순서대로 흘려 넣는다.

  python replay.py                         # 2024-11-15 ~ 끝 (변동성 기준을 정할 때 쓰지 않은 구간)
  python replay.py --start 2025-12-01 --cap 1.0
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

import config as C
from engine import Engine

DATA = Path(__file__).resolve().parent.parent / "volatility_breakout" / "data"


def load():
    d1 = pd.read_csv(DATA / "KRW-BTC_day_1500.csv", index_col=0, parse_dates=True)
    h1 = pd.read_csv(DATA / "KRW-BTC_h1.csv", index_col=0, parse_dates=True)
    # d일 09:00에 알 수 있는 변동성 = 전날까지 완성된 일봉 종가로 계산
    vol = (np.log(d1.Close).diff().rolling(C.VOL_WINDOW).std() * np.sqrt(365)).shift(1)
    return d1, h1, vol


CATS = [("익절", "익절"), ("손절", "손절"), ("국면 종료 청산", "국면 종료"), ("월 손실", "월 손실")]


def run(start, end, cap, quiet=True):
    C.MACRO_CAP = cap
    d1, h1, vol = load()
    h1 = h1.loc[start:end]
    eng = Engine(log=(lambda *_: None) if quiet else print)
    days = 0
    for ts, row in h1.iterrows():
        if ts.hour == 9:
            day = ts.strftime("%Y-%m-%d")
            v = vol.get(pd.Timestamp(day + " 09:00"), np.nan)
            if not np.isnan(v):
                eng.on_day(ts, day, v, row.Open)
                days += 1
        if eng.s.day:
            eng.on_candle(ts, row.Open, row.High, row.Low, row.Close)
    last = h1.Close.iloc[-1]
    final = eng.equity(last)
    t = pd.DataFrame(eng.trades)
    bh = last / h1.Open.iloc[0] - 1
    bh_curve = h1.Close / h1.Open.iloc[0]
    print(f"\n■ {h1.index[0]:%Y-%m-%d} ~ {h1.index[-1]:%Y-%m-%d} / 거시 다이얼 {cap:.0%} / 시작 {C.START_CASH:,}원")
    print(f"  최종 자산 {final:,.0f}원 ({final / C.START_CASH - 1:+.1%}), 최대낙폭 {eng.s.max_dd:.1%}")
    print(f"  단순보유 {C.START_CASH * (1 + bh):,.0f}원 ({bh:+.1%}), 최대낙폭 {(bh_curve / bh_curve.cummax() - 1).min():.1%}")
    hi_days = int((vol.loc[start:end] > C.VOL_HIGH).sum())
    print(f"  고변동(그리드 가동 대상) {hi_days}일 / 전체 {days}일")
    if len(t):
        sells = t[t.side == "SELL"].copy()
        sells["pnl"] = sells.reason.str.extract(r"손익 ([+-][\d,]+)원")[0].str.replace(",", "").astype(float)
        print(f"  매수 {int((t.side == 'BUY').sum())}회, 매도 {len(sells)}회, 수수료 합계 {t.fee.sum():,.0f}원")
        print("  [왜 벌고 왜 잃었나 — 매도 사유별 손익]")
        for key, name in CATS:
            x = sells[sells.reason.str.contains(key)]
            if len(x):
                print(f"    {name:<8} {len(x):4d}회  합계 {x.pnl.sum():+12,.0f}원  (1회 평균 {x.pnl.mean():+,.0f}원)")
    return eng, t


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--start", default="2024-11-15")
    p.add_argument("--end", default="2099-01-01")
    p.add_argument("--cap", type=float, default=C.MACRO_CAP)
    p.add_argument("--verbose", action="store_true")
    p.add_argument("--save", help="매매 기록 CSV 저장 경로")
    a = p.parse_args()
    eng, t = run(a.start, a.end, a.cap, quiet=not a.verbose)
    if a.save and len(t):
        t.to_csv(a.save, index=False)


if __name__ == "__main__":
    main()
