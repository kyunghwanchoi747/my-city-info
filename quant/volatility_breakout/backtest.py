"""변동성 돌파 전략 백테스트.

사용 예
  python backtest.py                          # KRW-BTC 1500일, k=0.5
  python backtest.py --k 0.6 --no-filter
  python backtest.py --walk-forward           # 앞 70% 구간에서 k/MA 최적화 → 뒤 30% 구간에서 검증
  python backtest.py --plot                   # 차트를 HTML로 저장
  python backtest.py --synthetic              # 네트워크 없이 가상 데이터로 코드 동작만 확인
"""
from __future__ import annotations

import argparse
import warnings

import numpy as np
import pandas as pd
from backtesting.lib import FractionalBacktest

from data import fetch_daily, make_synthetic
from strategy import VolatilityBreakout

warnings.filterwarnings("ignore", category=UserWarning)

FEE = 0.0005        # 업비트 원화마켓 편도 수수료 0.05% (이벤트·등급에 따라 다를 수 있음)
SLIPPAGE = 0.0005   # 편도 슬리피지 가정 0.05%
CASH = 10_000_000

REPORT_KEYS = [
    "Start", "End", "Return [%]", "Buy & Hold Return [%]", "Return (Ann.) [%]",
    "Max. Drawdown [%]", "Sharpe Ratio", "Calmar Ratio", "# Trades", "Win Rate [%]",
    "Avg. Trade [%]", "Exposure Time [%]",
]


def make_bt(df: pd.DataFrame) -> FractionalBacktest:
    return FractionalBacktest(
        df, VolatilityBreakout, cash=CASH, commission=FEE + SLIPPAGE,
        fractional_unit=1e-8, finalize_trades=True,
    )


def buy_hold_mdd(df: pd.DataFrame) -> float:
    c = df["Close"]
    return float((c / c.cummax() - 1).min() * 100)


def report(title: str, df: pd.DataFrame, stats: pd.Series) -> None:
    print(f"\n===== {title} =====")
    s = stats.reindex(REPORT_KEYS)
    s["Buy & Hold MDD [%]"] = buy_hold_mdd(df)
    s["Params"] = stats["_strategy"]
    with pd.option_context("display.float_format", "{:,.2f}".format):
        print(s.to_string())


def score(stats: pd.Series) -> float:
    """최적화 기준: 수익/최대낙폭. 거래가 너무 적으면 우연일 가능성이 커서 제외."""
    if stats["# Trades"] < 20:
        return -np.inf
    mdd = abs(stats["Max. Drawdown [%]"]) or 1e-9
    return stats["Return [%]"] / mdd


def walk_forward(df: pd.DataFrame, split: float) -> None:
    cut = int(len(df) * split)
    warmup = 30  # 검증 구간에서도 MA 계산이 바로 되도록 앞 데이터를 조금 붙임
    train, test = df.iloc[:cut], df.iloc[cut - warmup:]

    stats_train = make_bt(train).optimize(
        k=list(np.round(np.arange(0.2, 1.01, 0.1), 2)),
        ma_window=[3, 5, 10, 20],
        maximize=score,
    )
    best = stats_train["_strategy"]
    report("학습 구간 (최적화 결과, 과대평가됨)", train, stats_train)

    stats_test = make_bt(test).run(k=best.k, ma_window=best.ma_window)
    report("검증 구간 (학습에 쓰지 않은 데이터)", test, stats_test)
    print("\n※ 판단은 '검증 구간' 결과로 하세요. 학습 구간 성과는 최적화로 부풀려진 값입니다.")


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--ticker", default="KRW-BTC")
    p.add_argument("--days", type=int, default=1500)
    p.add_argument("--k", type=float, default=0.5)
    p.add_argument("--ma", type=int, default=5)
    p.add_argument("--target-vol", type=float, default=0.03)
    p.add_argument("--no-filter", action="store_true")
    p.add_argument("--walk-forward", action="store_true")
    p.add_argument("--split", type=float, default=0.7)
    p.add_argument("--plot", action="store_true")
    p.add_argument("--synthetic", action="store_true")
    p.add_argument("--refresh", action="store_true", help="캐시 무시하고 다시 다운로드")
    a = p.parse_args()

    df = make_synthetic(a.days) if a.synthetic else fetch_daily(a.ticker, a.days, not a.refresh)
    print(f"{a.ticker if not a.synthetic else 'SYNTHETIC'}: {df.index[0]:%Y-%m-%d} ~ {df.index[-1]:%Y-%m-%d} ({len(df)}일)")
    print(f"비용 가정: 편도 수수료 {FEE:.2%} + 슬리피지 {SLIPPAGE:.2%}")

    if a.walk_forward:
        walk_forward(df, a.split)
        return

    bt = make_bt(df)
    stats = bt.run(k=a.k, ma_window=a.ma, target_vol=a.target_vol, use_ma_filter=not a.no_filter)
    report("전체 구간", df, stats)
    if a.plot:
        out = f"vb_{a.ticker}_k{a.k}.html"
        bt.plot(filename=out, open_browser=False)
        print(f"차트 저장: {out}")


if __name__ == "__main__":
    main()
