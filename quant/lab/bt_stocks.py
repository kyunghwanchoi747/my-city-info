"""주식 전략 검증: 위험조정 모멘텀 상위 5 + 시장 필터 + 방어자산 + 종목 손절 (주 1회 교체)."""
import numpy as np, pandas as pd, yfinance as yf, warnings
warnings.filterwarnings("ignore")
from universe import *

LOOK, TOPN, STOP, MA = 60, 5, 0.10, 60

def load(tickers):
    d = yf.download(list(tickers), period="5y", progress=False, auto_adjust=True)
    return d["Open"], d["Close"]

def backtest(o, c, stocks, defensive, index, cash0, buy_cost, sell_cost, sell_tax, label):
    o, c = o.ffill(), c.ffill()
    days = c.index
    ret = np.log(c).diff()
    mom = (c / c.shift(LOOK) - 1)
    score = mom / (ret.rolling(LOOK).std() * np.sqrt(LOOK))
    filt = c[index] > c[index].rolling(MA).mean()
    cash, pos, entry = cash0, {}, {}
    eq, pending, trades = [], None, 0
    for i, t in enumerate(days):
        # 장 시작: 예약된 주문 체결 (시가)
        if pending is not None:
            tgt = pending; pending = None
            val = cash + sum(q * o.at[t, s] for s, q in pos.items() if not np.isnan(o.at[t, s]))
            for s in list(pos):
                if s not in tgt:
                    px = o.at[t, s]
                    cash += pos[s] * px * (1 - sell_cost - (sell_tax if s in stocks else 0)); del pos[s]; trades += 1
            for s, w in tgt.items():
                px = o.at[t, s]
                if np.isnan(px): continue
                want = val * w / px
                have = pos.get(s, 0)
                if want > have * 1.2 or have == 0:   # 신규/큰 증액만 (잦은 미세조정 비용 방지)
                    q = want - have
                    cost = q * px * (1 + buy_cost)
                    if cost > cash: q = cash / (px * (1 + buy_cost)); cost = cash
                    if q > 0:
                        cash -= cost; pos[s] = have + q; trades += 1
                        if have == 0: entry[s] = px
        v = cash + sum(q * c.at[t, s] for s, q in pos.items())
        eq.append(v)
        if i < LOOK + 1 or i == len(days) - 1: continue
        # 장 마감: 손절 체크
        stops = [s for s in pos if c.at[t, s] < entry[s] * (1 - STOP)]
        weekend = days[i + 1].isocalendar()[1] != t.isocalendar()[1]
        if weekend or stops:
            if weekend:
                if filt.at[t]:
                    sc = score.loc[t, list(stocks)].dropna()
                    sc = sc[(sc > 0)].sort_values(ascending=False).head(TOPN)
                    tgt = {s: 1 / TOPN for s in sc.index}
                else:
                    sc = score.loc[t, list(defensive)].dropna().sort_values(ascending=False)
                    tgt = {sc.index[0]: 1.0} if len(sc) and sc.iloc[0] > 0 else {}
            else:
                tgt = {s: pos[s] * c.at[t, s] / v for s in pos}  # 유지
            for s in stops: tgt.pop(s, None)
            pending = tgt
    e = pd.Series(eq, index=days)
    bh = c[index] / c[index].iloc[0] * cash0
    def stats(x, name):
        r = x.iloc[-1] / x.iloc[0] - 1; yrs = (x.index[-1] - x.index[0]).days / 365
        mdd = (x / x.cummax() - 1).min()
        print(f"  {name:<10} 총 {r:+7.1%}  연 {(1+r)**(1/yrs)-1:+6.1%}  최대낙폭 {mdd:7.1%}")
    print(f"\n■ {label}  {days[0]:%Y-%m-%d}~{days[-1]:%Y-%m-%d}  매매 {trades}회")
    stats(e, "전략"); stats(bh, "지수보유")
    h = len(e) // 2
    for nm, sl in [("앞 절반", slice(0, h)), ("뒤 절반", slice(h, None))]:
        x, y = e.iloc[sl], bh.iloc[sl]
        print(f"  {nm}: 전략 {x.iloc[-1]/x.iloc[0]-1:+.1%} (낙폭 {(x/x.cummax()-1).min():.1%}) / 지수 {y.iloc[-1]/y.iloc[0]-1:+.1%} (낙폭 {(y/y.cummax()-1).min():.1%})")
    last3 = e.iloc[-63:]; b3 = bh.iloc[-63:]
    print(f"  최근 3개월: 전략 {last3.iloc[-1]/last3.iloc[0]-1:+.1%} / 지수 {b3.iloc[-1]/b3.iloc[0]-1:+.1%}")
    return e

o, c = load({**KR_STOCKS, **KR_DEFENSIVE, KR_INDEX: 0})
backtest(o, c, KR_STOCKS, KR_DEFENSIVE, KR_INDEX, 100_000_000, 0.00065, 0.00065, 0.0020, "국내 주식 (수수료 0.015%+슬리피지 0.05%, 매도세 0.20%)")
o, c = load({**US_STOCKS, **US_DEFENSIVE, US_INDEX: 0})
backtest(o, c, US_STOCKS, US_DEFENSIVE, US_INDEX, 100_000, 0.0015, 0.0015, 0.0, "해외 주식 (수수료 0.1%+슬리피지 0.05%)")
