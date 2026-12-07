"""Quant Lab 한 번 실행: 지난 실행 이후의 시세를 시간순으로 처리하고 대시보드 데이터를 만든다.

  python run.py --state state.json --out data.json

몇 시간마다 실행해도 1분봉·1시간봉·일봉을 순서대로 재생하므로 실시간으로 돌린 것과 같은 시점·가격에 체결된다.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import time
import urllib.request
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import pyupbit
import yfinance as yf

import grid_config as GC
import lab_config as L
from grid_engine import Engine, State
from sleeves import AltSleeve, StockSleeve
from universe import KR_DEFENSIVE, KR_INDEX, KR_STOCKS, US_DEFENSIVE, US_INDEX, US_STOCKS

KST, ET = ZoneInfo("Asia/Seoul"), ZoneInfo("America/New_York")
FMT = "%Y-%m-%d %H:%M"


def now_kst() -> datetime:
    return datetime.now(KST).replace(tzinfo=None, second=0, microsecond=0)


def tday(t: datetime) -> str:
    return (t - timedelta(hours=9)).strftime("%Y-%m-%d")


def get_json(url):
    for _ in range(3):
        try:
            with urllib.request.urlopen(url, timeout=15) as r:
                return json.load(r)
        except Exception:
            time.sleep(1)
    raise RuntimeError(url)


def ohlcv(m, interval, count):
    for _ in range(3):
        df = pyupbit.get_ohlcv(m, interval=interval, count=count, period=0.12)
        if df is not None:
            return df
        time.sleep(1)
    return None


# ── BTC 변동성 국면 그리드 ──────────────────────────────────────────────────
def run_grid(S, now, trades, events):
    GC.START_CASH = L.COIN_START * L.COIN_GRID_SHARE
    GC.MACRO_CAP, GC.BLACKOUT_DAYS = L.MACRO_CAP["btc"], L.BLACKOUT_DAYS
    g = S.setdefault("grid", {})
    st = State(**g["engine"]) if "engine" in g else State(cash=GC.START_CASH, month_start_equity=GC.START_CASH,
                                                          peak_equity=GC.START_CASH)
    last = datetime.strptime(g.get("last", (now - timedelta(minutes=1)).strftime(FMT)), FMT)
    def glog(msg):
        parts = msg.split(" ", 3)
        if len(parts) < 4 or parts[2] not in ("GRID", "DAY"):
            return
        text = parts[3]
        if parts[2] == "DAY":   # "2026-12-06 변동성 73% → 고변동 | 자산 …" → "일간 점검: 변동성 73% → 고변동"
            text = "일간 점검: 20일 " + text.split(" ", 1)[1].split(" | ")[0]
        else:
            text = "그리드 " + text
        events.append(dict(t=(parts[0] + " " + parts[1])[:16], account="coin", strategy="BTC 변동성 그리드", text=text))
    eng = Engine(st, log=glog)
    n = int((now - last).total_seconds() // 60) + 3
    df = ohlcv("KRW-BTC", "minute1", min(n, 10080))  # 최대 7일 공백까지 재생
    day_df = ohlcv("KRW-BTC", "day", 40)
    df = df[(df.index > last) & (df.index < now)]
    if not eng.s.day:  # 첫 실행: 지금 바로 오늘 국면 판단
        d = tday(now)
        closes = day_df["close"][day_df.index < pd.Timestamp(d + " 09:00")]
        vol = float(np.log(closes).diff().iloc[-GC.VOL_WINDOW:].std() * math.sqrt(365))
        eng.on_day(now.strftime(FMT), d, vol, float(day_df["close"].iloc[-1]))
    for ts, r in df.iterrows():
        d = tday(ts.to_pydatetime())
        if eng.s.day != d:
            closes = day_df["close"][day_df.index < pd.Timestamp(d + " 09:00")]
            vol = float(np.log(closes).diff().iloc[-GC.VOL_WINDOW:].std() * math.sqrt(365))
            eng.on_day(ts.strftime(FMT), d, vol, r.open)
        eng.on_candle(ts.strftime(FMT), r.open, r.high, r.low, r.close)
        last = ts.to_pydatetime()
    for x in eng.trades:
        trades.append(dict(t=x["time"][:16], account="coin", strategy="BTC 변동성 그리드", symbol="KRW-BTC",
                           name="비트코인", side=x["side"], qty=x["qty"], price=x["price"], amount=x["krw"],
                           fee=x["fee"], pnl=x.get("pnl"), reason=x["reason"]))
    g["engine"], g["last"] = eng.state_dict(), last.strftime(FMT)
    return eng


# ── 알트 로테이션 ───────────────────────────────────────────────────────────
def run_alt(S, now, trades, names, tick):
    a = S.setdefault("alt", {})
    sl = AltSleeve(a, trades)
    sl.events = S["events"]
    if not a.get("last_hour"):
        a["last_hour"], a["last_day"] = now.strftime(FMT), tday(now)   # 시작 시점: 다음 09:00부터 매매
        return sl
    last_hour = datetime.strptime(a["last_hour"], FMT)
    today = tday(now)

    def stops_until(end):
        nonlocal last_hour
        for m in list(sl.book.pos):
            n = int((end - last_hour).total_seconds() // 3600) + 3
            h = ohlcv(m, "minute60", min(n, 400))
            if h is None:
                continue
            h = h[(h.index >= last_hour) & (h.index < end) & (h.index + pd.Timedelta(hours=1) <= pd.Timestamp(now))]
            for ts, r in h.iterrows():
                if m in sl.book.pos:
                    sl.check_stops(ts.strftime(FMT), m, r.low)
                    sl.book.pos.get(m, {})["last"] = r.close
        last_hour = end

    if a["last_day"] < today and now >= datetime.strptime(today + " 09:01", "%Y-%m-%d %H:%M"):
        open_t = datetime.strptime(today + " 09:00", "%Y-%m-%d %H:%M")
        stops_until(open_t)
        cands = sorted([m for m in tick if m != "KRW-BTC" and m.split("-")[1] not in L.STABLES],
                       key=lambda m: -tick[m]["acc_trade_price_24h"])[:40]
        daily, opens = {}, {}
        for m in set(cands) | set(sl.book.pos) | {"KRW-BTC"}:
            d = ohlcv(m, "day", 60)
            if d is None or d.index[-1].strftime("%Y-%m-%d") != today:
                continue
            daily[m], opens[m] = d.iloc[:-1], float(d["open"].iloc[-1])
        sl.rebalance(open_t.strftime(FMT), today, daily, opens, names)
        a["last_day"] = today
    stops_until(now - timedelta(minutes=1))
    a["last_hour"] = last_hour.strftime(FMT)
    for m, p in sl.book.pos.items():
        if m in tick:
            p["last"] = tick[m]["trade_price"]
    return sl


# ── 주식 ─────────────────────────────────────────────────────────────────
def yahoo(tickers):
    d = yf.download(list(tickers), period="8mo", interval="1d", auto_adjust=False, progress=False, threads=True)
    return d["Open"], d["Close"]


def run_stock(S, key, now, trades, start, stocks, defensive, index, fee, slip, tax, tz, open_hm, close_hm, idx_name):
    st = S.setdefault(key, {})
    sl = StockSleeve(st, key, start, stocks, defensive, index, fee, slip, tax, key, trades, idx_name)
    sl.events = S["events"]
    st.setdefault("created", now.strftime(FMT))
    o, c = yahoo({**stocks, **defensive, index: 0})
    days = c[index].dropna().index
    local_now = datetime.now(tz).replace(tzinfo=None)
    created_local = datetime.strptime(st["created"], FMT).replace(tzinfo=KST).astimezone(tz).replace(tzinfo=None)
    for i, d in enumerate(days):
        ds = d.strftime("%Y-%m-%d")
        open_dt = datetime.strptime(f"{ds} {open_hm}", "%Y-%m-%d %H:%M")
        close_dt = datetime.strptime(f"{ds} {close_hm}", "%Y-%m-%d %H:%M")
        if open_dt < created_local:
            continue
        if local_now >= open_dt and st["last_open_day"] < ds:
            opens = {s: float(v) for s, v in o.loc[d].items() if pd.notna(v) and v > 0}
            prev = days[i - 1]
            first = not st.get("rebalanced")
            force = first or d.isocalendar()[1] != prev.isocalendar()[1]
            t_kst = open_dt.replace(tzinfo=tz).astimezone(KST).strftime(FMT)
            sl.on_open(t_kst, ds, c.loc[:prev], opens, force)
            if force:
                st["rebalanced"] = True
            st["last_open_day"] = ds
        if local_now >= close_dt + timedelta(minutes=10) and st["last_close_day"] < ds and st["last_open_day"] >= ds:
            sl.on_close(ds, {s: float(v) for s, v in c.loc[d].items() if pd.notna(v)})
    last = c.ffill().iloc[-1]
    for s, p in sl.book.pos.items():
        if pd.notna(last.get(s)):
            p["last"] = float(last[s])
    return sl, c


# ── 대시보드 데이터 ─────────────────────────────────────────────────────────
def positions(book, strategy):
    out = []
    for s, p in book.pos.items():
        val = p["qty"] * p["last"]
        out.append(dict(symbol=s, name=p["name"], qty=p["qty"], avg=p["cost"] / p["qty"], price=p["last"], value=val,
                        pnl=val - p["cost"], pnl_pct=val / p["cost"] - 1, since=p["entry_t"], strategy=strategy))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--state", default="state.json")
    ap.add_argument("--out", default="data.json")
    a = ap.parse_args()
    try:
        S = json.load(open(a.state))
    except FileNotFoundError:
        S = {"created": now_kst().strftime(FMT), "trades": [], "events": [], "history": []}
    now = now_kst()
    trades, events = S["trades"], S["events"]

    mk = get_json("https://api.upbit.com/v1/market/all?isDetails=false")
    names = {m["market"]: m["korean_name"] for m in mk if m["market"].startswith("KRW-")}
    tick = {x["market"]: x for x in get_json("https://api.upbit.com/v1/ticker/all?quote_currencies=KRW")}

    eng = run_grid(S, now, trades, events)
    alt = run_alt(S, now, trades, names, tick)
    kr, kr_c = run_stock(S, "kr", now, trades, L.KR_START, KR_STOCKS, KR_DEFENSIVE, KR_INDEX,
                         L.KR_FEE, L.KR_SLIP, L.KR_TAX, KST, "09:00", "15:30", "코스피")
    us, us_c = run_stock(S, "us", now, trades, L.US_START, US_STOCKS, US_DEFENSIVE, US_INDEX,
                         L.US_FEE, L.US_SLIP, 0.0, ET, "09:30", "16:00", "S&P500(SPY)")
    fx = float(yf.download("KRW=X", period="5d", progress=False)["Close"].dropna().iloc[-1].iloc[0])

    btc_px = float(tick["KRW-BTC"]["trade_price"])
    alt_px = {m: p["last"] for m, p in alt.book.pos.items()}
    coin_eq = eng.equity(btc_px) + alt.book.value(alt_px)
    kr_eq = kr.book.value({s: p["last"] for s, p in kr.book.pos.items()})
    us_eq = us.book.value({s: p["last"] for s, p in us.book.pos.items()})
    S["history"].append(dict(t=now.strftime(FMT), coin=round(coin_eq), kr=round(kr_eq), us=round(us_eq, 2), fx=round(fx, 2)))
    S["trades"].sort(key=lambda x: x["t"])
    S["events"].sort(key=lambda x: x["t"])
    tmp = a.state + ".tmp"   # 중간에 끊겨도 상태 파일이 깨지지 않게: 임시 파일에 쓰고 교체
    json.dump(S, open(tmp, "w"), ensure_ascii=False)
    os.replace(tmp, a.state)

    # BTC 그리드 포지션
    es = eng.s
    slots = eng._slots()
    btc_cost = sum(x.cost for x in slots if x.qty > 0)
    coin_pos = []
    if es.coin > 0 and btc_cost > 0:
        v = es.coin * btc_px
        coin_pos.append(dict(symbol="KRW-BTC", name="비트코인", qty=es.coin, avg=btc_cost / es.coin, price=btc_px,
                             value=v, pnl=v - btc_cost, pnl_pct=v / btc_cost - 1, since="", strategy="BTC 변동성 그리드"))
    coin_pos += positions(alt.book, "알트 듀얼 모멘텀")
    grid_status = dict(vol=es.vol, regime=es.regime, on=es.grid_on, anchor=es.anchor, budget=es.budget,
                       stop=slots[-1].buy_px * (1 - GC.GRID_STOP) if slots else None, halted=es.halted,
                       levels=[dict(buy=x.buy_px, sell=x.sell_px, filled=x.qty > 0) for x in slots],
                       cash=es.cash, equity=eng.equity(btc_px), start=GC.START_CASH)
    out = dict(
        updated=now.strftime(FMT), created=S["created"], fx=fx, macro=L.MACRO_CAP, blackout=L.BLACKOUT_DAYS,
        accounts=[
            dict(id="coin", name="코인", ccy="KRW", start=L.COIN_START, equity=coin_eq,
                 cash=es.cash + alt.book.st["cash"], positions=coin_pos,
                 sleeves=[dict(name="BTC 변동성 그리드", equity=eng.equity(btc_px), start=GC.START_CASH, status=grid_status),
                          dict(name="알트 듀얼 모멘텀", equity=alt.book.value(alt_px),
                               start=L.COIN_START * (1 - L.COIN_GRID_SHARE), status=alt.st.get("signal"))],
                 price=dict(name="비트코인", value=btc_px, chg=tick["KRW-BTC"]["signed_change_rate"])),
            dict(id="kr", name="국내 주식", ccy="KRW", start=L.KR_START, equity=kr_eq, cash=kr.book.st["cash"],
                 positions=positions(kr.book, "위험조정 모멘텀"),
                 sleeves=[dict(name="위험조정 모멘텀", equity=kr_eq, start=L.KR_START, status=kr.st.get("signal"))],
                 price=dict(name="코스피", value=float(kr_c[KR_INDEX].dropna().iloc[-1]),
                            chg=float(kr_c[KR_INDEX].dropna().pct_change().iloc[-1]))),
            dict(id="us", name="해외 주식", ccy="USD", start=L.US_START, equity=us_eq, cash=us.book.st["cash"],
                 positions=positions(us.book, "위험조정 모멘텀"),
                 sleeves=[dict(name="위험조정 모멘텀", equity=us_eq, start=L.US_START, status=us.st.get("signal"))],
                 price=dict(name="S&P500 (SPY)", value=float(us_c[US_INDEX].dropna().iloc[-1]),
                            chg=float(us_c[US_INDEX].dropna().pct_change().iloc[-1]))),
        ],
        history=S["history"], trades=S["trades"], events=S["events"][-400:],
    )
    tmp = a.out + ".tmp"
    json.dump(out, open(tmp, "w"), ensure_ascii=False, default=float)
    os.replace(tmp, a.out)
    print(f"{now:%Y-%m-%d %H:%M} 코인 {coin_eq:,.0f}원 | 국내 {kr_eq:,.0f}원 | 해외 ${us_eq:,.2f} | "
          f"신규 매매 누적 {len(S['trades'])}건")


if __name__ == "__main__":
    main()
