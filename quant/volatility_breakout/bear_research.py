"""하락장 속 등락 구간에서 어떤 전략이 수익을 냈는지 비교 (업비트 현물, 롱 온리).

과거 모든 날을 시작일로 100만 원 · 4주(28일)씩 운용하고, 같은 기간 단순보유 수익률로
시장 상황을 나눠 전략별 성과를 비교한다.

  python bear_research.py
"""
from __future__ import annotations

import warnings
from datetime import timedelta

import numpy as np
import pandas as pd
from backtesting import Strategy
from backtesting.lib import FractionalBacktest

from backtest import FEE, SLIPPAGE
from data import DATA_DIR, fetch_daily
from strategy import VolatilityBreakout

warnings.filterwarnings("ignore")
COST = FEE + SLIPPAGE
CASH = 1_000_000
DAYS = 28


# ── 지표 ───────────────────────────────────────────────────────────
def sma(x, n):
    return pd.Series(x).rolling(n).mean().to_numpy()


def std(x, n):
    return pd.Series(x).rolling(n).std().to_numpy()


def rsi(x, n):
    d = pd.Series(x).diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    return (100 - 100 / (1 + up / dn)).to_numpy()


# ── 전략들 ──────────────────────────────────────────────────────────
class Base(Strategy):
    trade_start = 0

    def init(self):
        pass

    def can_trade(self):
        return len(self.data) >= self.trade_start


class RSIRebound(Base):
    """과매도 반등: RSI(2) < 10이면 매수, 종가가 5봉 평균 위로 오르거나 5봉 지나면 매도, -7% 손절."""
    entry, hold, stop = 10, 5, 0.07

    def init(self):
        self.r = self.I(rsi, self.data.Close, 2)
        self.ma = self.I(sma, self.data.Close, 5)

    def next(self):
        if self.position:
            held = len(self.data) - 1 - self.trades[-1].entry_bar
            if self.data.Close[-1] > self.ma[-1] or held >= self.hold:
                self.position.close()
        elif self.can_trade() and self.r[-1] < self.entry:
            self.buy(size=0.99, sl=self.data.Close[-1] * (1 - self.stop))


class BollingerRebound(Base):
    """볼린저 하단 반등: 종가가 20봉 평균 −2표준편차 아래면 매수, 평균선 회복 시 매도, -8% 손절."""
    stop = 0.08

    def init(self):
        self.ma = self.I(sma, self.data.Close, 20)
        self.sd = self.I(std, self.data.Close, 20)

    def next(self):
        if self.position:
            if self.data.Close[-1] > self.ma[-1]:
                self.position.close()
        elif self.can_trade() and self.data.Close[-1] < self.ma[-1] - 2 * self.sd[-1]:
            self.buy(size=0.99, sl=self.data.Close[-1] * (1 - self.stop))


class MACross(Base):
    """이동평균 추세추종: 5봉 평균 > 20봉 평균이면 보유, 아니면 현금."""
    def init(self):
        self.f = self.I(sma, self.data.Close, 5)
        self.s = self.I(sma, self.data.Close, 20)

    def next(self):
        up = self.f[-1] > self.s[-1]
        if self.position and not up:
            self.position.close()
        elif not self.position and up and self.can_trade():
            self.buy(size=0.99)


class BuyHold(Base):
    def next(self):
        if not self.position and self.can_trade():
            self.buy(size=0.99)


def run_bt(strategy, data, start, end, warm, **params):
    w_start = data.index.searchsorted(start)
    w = data.iloc[max(0, w_start - warm): data.index.searchsorted(end, side="right")]
    ts = w.index.searchsorted(start)
    bt = FractionalBacktest(w, strategy, cash=CASH, commission=COST,
                            fractional_unit=1e-8, finalize_trades=True)
    st = bt.run(trade_start=ts, **params)
    return st["Equity Final [$]"] / CASH - 1, st["# Trades"]


# ── 그리드 매매 (1시간봉으로 장중 경로 근사) ─────────────────────────────
def run_grid(h1, start, end, step=0.02, levels=10, stop_below=None):
    """시작가 아래로 2% 간격 10칸에 자금을 1/10씩 배치. 칸 가격에 닿으면 매수, 한 칸 위에서 매도.
    같은 시간봉 안에서는 매도를 먼저 처리(보수적). 기간 끝에 남은 코인은 종가로 평가.
    stop_below: 맨 아래 칸보다 이 비율만큼 더 떨어지면 전량 손절하고 그 기간은 매매 중단."""
    w = h1.loc[start:end]
    p0 = w["Open"].iloc[0]
    buy_px = p0 * (1 - step) ** np.arange(1, levels + 1)
    sell_px = buy_px * (1 + step)
    slot = CASH / levels
    cash, coins = CASH, np.zeros(levels)
    trades = 0
    stop_px = buy_px[-1] * (1 - stop_below) if stop_below else -1
    for lo, hi in zip(w["Low"].to_numpy(), w["High"].to_numpy()):
        if lo <= stop_px:
            cash += (coins * stop_px * (1 - COST)).sum()
            return cash / CASH - 1, trades + int((coins > 0).sum())
        sell = (coins > 0) & (hi >= sell_px)
        if sell.any():
            cash += (coins[sell] * sell_px[sell] * (1 - COST)).sum()
            coins[sell] = 0
            trades += sell.sum()
        buy = (coins == 0) & (lo <= buy_px) & (cash >= slot * 0.999)
        for i in np.where(buy)[0]:
            if cash < slot * 0.999:
                break
            coins[i] = slot * (1 - COST) / buy_px[i]
            cash -= slot
    final = cash + coins.sum() * w["Close"].iloc[-1] * (1 - COST)
    return final / CASH - 1, trades


def main():
    d1 = fetch_daily("KRW-BTC", 1500)
    h1 = pd.read_csv(DATA_DIR / "KRW-BTC_h1.csv", index_col=0, parse_dates=True)
    h4 = h1.resample("4h", offset="1h").agg(
        {"Open": "first", "High": "max", "Low": "min", "Close": "last", "Volume": "sum"}).dropna()

    starts = d1.index[25:len(d1) - DAYS + 1]
    strategies = {
        "단순보유":            lambda s, e: run_bt(BuyHold, d1, s, e, 1),
        "변동성돌파(일봉)":     lambda s, e: run_bt(VolatilityBreakout, d1, s, e, 7),
        "이평추세(일봉)":       lambda s, e: run_bt(MACross, d1, s, e, 21),
        "RSI반등(일봉)":       lambda s, e: run_bt(RSIRebound, d1, s, e, 10),
        "RSI반등(4시간봉)":     lambda s, e: run_bt(RSIRebound, h4, s, e, 10),
        "볼린저반등(일봉)":     lambda s, e: run_bt(BollingerRebound, d1, s, e, 21),
        "볼린저반등(4시간봉)":   lambda s, e: run_bt(BollingerRebound, h4, s, e, 21),
        "그리드 2%×10칸(1시간)": lambda s, e: run_grid(h1, s, e),
        "그리드+손절(1시간)":     lambda s, e: run_grid(h1, s, e, stop_below=0.03),
    }

    rows = []
    for s in starts:
        e = s + timedelta(days=DAYS) - timedelta(hours=1)
        row = {"start": s}
        for name, fn in strategies.items():
            row[name], row[name + "#"] = fn(s, e)
        rows.append(row)
    r = pd.DataFrame(rows)
    r.to_csv(DATA_DIR / "bear_research_results.csv", index=False)

    bh = r["단순보유"]
    regimes = {
        "급락장 (단순보유 -10% 이하)": bh <= -0.10,
        "하락 속 등락 (단순보유 -10%~0%)": (bh > -0.10) & (bh <= 0),
        "상승장 (단순보유 0% 초과)": bh > 0,
    }
    names = list(strategies)
    print(f"데이터 {d1.index[0]:%Y-%m-%d} ~ {d1.index[-1]:%Y-%m-%d}, 4주 시나리오 {len(r)}개, 비용 편도 {COST:.2%}\n")
    for title, m in regimes.items():
        sub = r[m]
        print(f"■ {title}: {len(sub)}개")
        print(f"  {'전략':<20}{'평균 손익':>12}{'중간값':>12}{'수익 확률':>10}{'최악':>12}{'4주 매매':>9}")
        for n in names:
            x = sub[n] * CASH
            print(f"  {n:<20}{x.mean():>+12,.0f}{x.median():>+12,.0f}{(x > 0).mean():>10.0%}"
                  f"{x.min():>+12,.0f}{sub[n + '#'].mean():>9.1f}")
        print()


if __name__ == "__main__":
    main()
