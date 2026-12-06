"""업비트 원화마켓 전 종목 일봉(거래대금 포함) 다운로드 → data/alts_daily.pkl"""
import time, json, urllib.request
import pandas as pd, pyupbit
mk = json.load(urllib.request.urlopen("https://api.upbit.com/v1/market/all"))
mk = [m["market"] for m in mk if m["market"].startswith("KRW-")]
out = {}
for i, m in enumerate(mk):
    for _ in range(3):
        df = pyupbit.get_ohlcv(m, interval="day", count=1500, period=0.12)
        if df is not None: break
        time.sleep(1)
    if df is not None and len(df) > 60:
        out[m] = df
    if i % 50 == 0: print(i, m, flush=True)
pd.to_pickle(out, "data/alts_daily.pkl"); print("done", len(out))
