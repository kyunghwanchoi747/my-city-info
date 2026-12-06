"""100만 원으로 4주(28일)씩 운용했을 때의 결과 분포.

과거 데이터의 모든 날을 시작일로 삼아 28일씩 운용해 보고(겹치는 구간 포함),
가장 좋았던 경우 / 가장 나빴던 경우 / 중간값과 단순 보유를 비교한다.

  python simulate_4weeks.py [--k 0.5] [--ma 5] [--days 28] [--cash 1000000]
"""
from __future__ import annotations

import argparse
import warnings

import numpy as np
import pandas as pd
from backtesting.lib import FractionalBacktest

from backtest import FEE, SLIPPAGE
from data import fetch_daily
from strategy import VolatilityBreakout

warnings.filterwarnings("ignore")


def run_window(df, s, days, cash, k, ma):
    warm = ma + 1
    w = df.iloc[s - warm: s + days]
    bt = FractionalBacktest(w, VolatilityBreakout, cash=cash, commission=FEE + SLIPPAGE,
                            fractional_unit=1e-8, finalize_trades=True)
    st = bt.run(k=k, ma_window=ma, trade_start=warm)
    eq = st["_equity_curve"]["Equity"].iloc[warm - 1:]
    period = w.iloc[warm:]
    bh = period["Close"].iloc[-1] / w["Close"].iloc[warm - 1] - 1
    bh_curve = period["Close"] / w["Close"].iloc[warm - 1]
    return {
        "start": period.index[0], "end": period.index[-1],
        "final": eq.iloc[-1], "ret": eq.iloc[-1] / cash - 1,
        "mdd": (eq / eq.cummax() - 1).min(),
        "trades": st["# Trades"], "win": st["Win Rate [%]"],
        "bh_ret": bh, "bh_mdd": (bh_curve / bh_curve.cummax() - 1).min(),
        "_trades": st["_trades"],
    }


def won(x):
    return f"{x:+,.0f}원"


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--k", type=float, default=0.5)
    p.add_argument("--ma", type=int, default=5)
    p.add_argument("--days", type=int, default=28)
    p.add_argument("--cash", type=float, default=1_000_000)
    a = p.parse_args()

    df = fetch_daily("KRW-BTC", 1500)
    rows = [run_window(df, s, a.days, a.cash, a.k, a.ma)
            for s in range(a.ma + 1, len(df) - a.days + 1)]
    r = pd.DataFrame(rows)
    pnl = (r["ret"] * a.cash)

    print(f"데이터 {df.index[0]:%Y-%m-%d} ~ {df.index[-1]:%Y-%m-%d}, 4주 운용 시나리오 {len(r)}개")
    print(f"설정 k={a.k}, MA{a.ma}, 비용 편도 {FEE+SLIPPAGE:.2%}, 시작금 {a.cash:,.0f}원\n")

    print("[전체 분포]")
    print(f"  수익으로 끝난 비율     전략 {np.mean(r.ret>0):.0%}   단순보유 {np.mean(r.bh_ret>0):.0%}")
    print(f"  손익 중간값           전략 {won(np.median(pnl))}   단순보유 {won(np.median(r.bh_ret)*a.cash)}")
    print(f"  평균 손익             전략 {won(pnl.mean())}   단순보유 {won(r.bh_ret.mean()*a.cash)}")
    for q, name in ((0.05, "나쁜 쪽 5%"), (0.25, "나쁜 쪽 25%"), (0.75, "좋은 쪽 25%"), (0.95, "좋은 쪽 5%")):
        print(f"  {name:<10}          전략 {won(np.quantile(pnl,q))}   단순보유 {won(np.quantile(r.bh_ret,q)*a.cash)}")
    print(f"  전략이 단순보유보다 나았던 비율 {np.mean(r.ret>r.bh_ret):.0%}")

    def show(title, row):
        print(f"\n[{title}] {row.start:%Y-%m-%d} ~ {row.end:%Y-%m-%d}")
        print(f"  전략     {a.cash:,.0f} → {row.final:,.0f}원 ({row.ret:+.1%}), 최대낙폭 {row.mdd:.1%},"
              f" 매매 {row.trades}회, 승률 {row.win if row.trades else 0:.0f}%")
        print(f"  단순보유 {a.cash:,.0f} → {a.cash*(1+row.bh_ret):,.0f}원 ({row.bh_ret:+.1%}), 최대낙폭 {row.bh_mdd:.1%}")
        t = row._trades
        if len(t):
            for _, x in t.iterrows():
                print(f"    {x.EntryTime:%m/%d} 매수 {x.EntryPrice:>13,.0f} → {x.ExitTime:%m/%d} 매도 {x.ExitPrice:>13,.0f}"
                      f"  {x.ReturnPct:+.2%}  {won(x.PnL)}")

    show("가장 좋았던 4주", r.loc[r.ret.idxmax()])
    show("가장 나빴던 4주", r.loc[r.ret.idxmin()])
    med = r.iloc[(r.ret - r.ret.median()).abs().argsort().iloc[0]]
    show("중간 수준의 4주", med)
    show("최근 4주", r.iloc[-1])

    # 시장 상황별 비교
    print("\n[시장 상황별 (단순보유 수익률 기준)]")
    bins = [-1, -0.10, 0.0, 0.10, 10]
    labels = ["급락장(-10% 이하)", "약세장(-10~0%)", "강세장(0~+10%)", "급등장(+10% 이상)"]
    r["regime"] = pd.cut(r.bh_ret, bins, labels=labels)
    g = r.groupby("regime", observed=True).agg(n=("ret", "size"), s=("ret", "mean"), b=("bh_ret", "mean"),
                                               win=("ret", lambda x: (x > 0).mean()))
    for name, x in g.iterrows():
        print(f"  {name:<14} {int(x.n):>4}개  전략 평균 {won(x.s*a.cash):>10}  단순보유 평균 {won(x.b*a.cash):>11}"
              f"  전략 수익 비율 {x.win:.0%}")


if __name__ == "__main__":
    main()
