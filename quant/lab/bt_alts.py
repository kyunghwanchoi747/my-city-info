"""알트코인 듀얼 모멘텀 로테이션 검증 (업비트 원화마켓, 생존편향 줄이려 '그날 기준' 거래대금 상위로 대상 선정).
- 매일 09:00: 30일 평균 거래대금 상위 20개 알트 중 (14일 수익 > 0, 종가 > 20일 평균) 인 것을 위험조정 모멘텀 순으로 상위 3개 보유
- 시장 필터: BTC 종가 > BTC 20일 평균일 때만 보유, 아니면 전부 현금
- 손절: 매수가 대비 -10% (장중 저가 기준)
"""
import numpy as np, pandas as pd
STABLE = {"USDT", "USDC", "USDS", "DAI", "TUSD", "USDE", "FDUSD", "PYUSD", "USD1"}
d = pd.read_pickle("data/alts_daily.pkl")
O = pd.DataFrame({k: v.open for k, v in d.items()}); H = pd.DataFrame({k: v.high for k, v in d.items()})
L = pd.DataFrame({k: v.low for k, v in d.items()}); C = pd.DataFrame({k: v.close for k, v in d.items()})
V = pd.DataFrame({k: v.value for k, v in d.items()})
C = C.iloc[:-1]; O, H, L, V = O.loc[C.index], H.loc[C.index], L.loc[C.index], V.loc[C.index]  # 진행 중 캔들 제외
alts = [m for m in C.columns if m != "KRW-BTC" and m.split("-")[1] not in STABLE]
LOOK, TOPN, STOP, FEE, SLIP = 14, 3, 0.10, 0.0005, 0.001
ret = np.log(C).diff()
score = (C / C.shift(LOOK) - 1) / (ret.rolling(LOOK).std() * np.sqrt(LOOK))
ok = (C / C.shift(LOOK) - 1 > 0) & (C > C.rolling(20).mean()) & (C.notna().cumsum() > 60)
liq = V.rolling(30).mean()
btc_ok = C["KRW-BTC"] > C["KRW-BTC"].rolling(20).mean()

cash, pos, eq, trades, stops = 1.0, {}, [], 0, 0
days = C.index
for i in range(61, len(days)):
    t, p = days[i], days[i - 1]
    # 09:00 리밸런싱 (전날 종가까지 정보) → 오늘 시가 체결
    univ = liq.loc[p, alts].dropna().sort_values(ascending=False).head(20).index
    sc = score.loc[p, univ][ok.loc[p, univ]].dropna().sort_values(ascending=False)
    tgt = list(sc.head(TOPN).index) if btc_ok.at[p] else []
    val = cash + sum(q * O.at[t, s] for s, (q, _) in pos.items())
    for s in list(pos):
        if s not in tgt:
            cash += pos[s][0] * O.at[t, s] * (1 - SLIP) * (1 - FEE); del pos[s]; trades += 1
    for s in tgt:
        if s not in pos and not np.isnan(O.at[t, s]):
            krw = min(val / TOPN, cash)
            px = O.at[t, s] * (1 + SLIP)
            pos[s] = (krw * (1 - FEE) / px, px); cash -= krw; trades += 1
    # 장중 손절
    for s in list(pos):
        q, e = pos[s]
        if L.at[t, s] <= e * (1 - STOP):
            cash += q * e * (1 - STOP) * (1 - SLIP) * (1 - FEE); del pos[s]; trades += 1; stops += 1
    eq.append((t, cash + sum(q * C.at[t, s] for s, (q, _) in pos.items())))
e = pd.Series(dict(eq)); bt = C["KRW-BTC"].loc[e.index]; bt = bt / bt.iloc[0]
def st(x): return f"{x.iloc[-1]/x.iloc[0]-1:+.1%} (최대낙폭 {(x/x.cummax()-1).min():.1%})"
print(f"■ 알트 로테이션 {e.index[0]:%Y-%m-%d}~{e.index[-1]:%Y-%m-%d}  매매 {trades}회 (손절 {stops}회)")
print(f"  전략 {st(e)}  /  BTC 보유 {st(bt)}")
h = len(e) // 2
print(f"  앞 절반: 전략 {st(e.iloc[:h])} / BTC {st(bt.iloc[:h])}")
print(f"  뒤 절반: 전략 {st(e.iloc[h:])} / BTC {st(bt.iloc[h:])}")
print(f"  최근 3개월: 전략 {st(e.iloc[-90:])} / BTC {st(bt.iloc[-90:])}")
print(f"  현금 보유 비율: {(np.array([1 if v else 0 for v in btc_ok.loc[e.index]])==0).mean():.0%} 의 날은 BTC 필터로 전부 현금")
