"""계좌 장부와 전략(알트 로테이션, 주식 모멘텀). 상태는 dict로 저장/복원."""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

import lab_config as L


class Book:
    """현금 + 보유 종목 장부. 모든 매매를 (사유 포함) trades 리스트에 남긴다."""

    def __init__(self, st: dict, account: str, strategy: str, trades: list):
        self.st, self.account, self.strategy, self.trades = st, account, strategy, trades
        st.setdefault("pos", {})

    @property
    def pos(self) -> dict:
        return self.st["pos"]

    def value(self, prices: dict) -> float:
        return self.st["cash"] + sum(p["qty"] * prices.get(s, p["last"]) for s, p in self.pos.items())

    def buy(self, t, sym, name, px, amount, fee, slip, reason):
        amount = min(amount, self.st["cash"])
        if amount <= 0:
            return
        fill = px * (1 + slip)
        qty = amount * (1 - fee) / fill
        self.st["cash"] -= amount
        p = self.pos.get(sym)
        if p:
            p["cost"] += amount
            p["qty"] += qty
        else:
            self.pos[sym] = {"qty": qty, "cost": amount, "entry": fill, "entry_t": t, "name": name, "last": fill}
        self.trades.append(dict(t=t, account=self.account, strategy=self.strategy, symbol=sym, name=name,
                                side="BUY", qty=qty, price=fill, amount=amount, fee=amount * fee, pnl=None, reason=reason))

    def sell(self, t, sym, px, fee, slip, tax, reason, frac=1.0):
        p = self.pos[sym]
        qty = p["qty"] * frac
        fill = px * (1 - slip)
        gross = qty * fill
        cost_part = p["cost"] * frac
        net = gross * (1 - fee - tax)
        self.st["cash"] += net
        pnl = net - cost_part
        if frac >= 0.999:
            del self.pos[sym]
        else:
            p["qty"] -= qty
            p["cost"] -= cost_part
        self.trades.append(dict(t=t, account=self.account, strategy=self.strategy, symbol=sym, name=p["name"],
                                side="SELL", qty=qty, price=fill, amount=gross, fee=gross * (fee + tax), pnl=pnl,
                                reason=reason))


def risk_mom(close: pd.DataFrame, look: int) -> tuple[pd.DataFrame, pd.DataFrame]:
    ret = np.log(close).diff()
    mom = close / close.shift(look) - 1
    return mom, mom / (ret.rolling(look).std() * math.sqrt(look))


# ── 알트코인 듀얼 모멘텀 로테이션 ───────────────────────────────────────────
class AltSleeve:
    """매일 09:00(KST) 리밸런싱, 보유 중엔 1시간봉 저가로 -10% 손절."""

    def __init__(self, st: dict, trades: list):
        self.st = st
        st.setdefault("cash", L.COIN_START * (1 - L.COIN_GRID_SHARE))
        st.setdefault("last_day", "")
        st.setdefault("last_hour", "")
        self.book = Book(st, "coin", "알트 듀얼 모멘텀", trades)

    def rebalance(self, t: str, day: str, daily: dict, opens: dict, names: dict):
        """daily: 종목별 일봉(전날까지 완성분), opens: 오늘 시가."""
        cap = L.MACRO_CAP["alt"]
        btc = daily["KRW-BTC"]["close"]
        btc_ok = btc.iloc[-1] > btc.iloc[-20:].mean()
        cands = []
        for m, df in daily.items():
            if m == "KRW-BTC" or m.split("-")[1] in L.STABLES or len(df) < 40 or m not in opens:
                continue
            c = df["close"]
            liq = df["value"].iloc[-30:].mean()
            mom = c.iloc[-1] / c.iloc[-1 - L.ALT_LOOK] - 1
            vol = np.log(c).diff().iloc[-L.ALT_LOOK:].std() * math.sqrt(L.ALT_LOOK)
            cands.append(dict(m=m, liq=liq, mom=mom, score=mom / vol if vol > 0 else -9,
                              above=c.iloc[-1] > c.iloc[-20:].mean()))
        univ = sorted(cands, key=lambda x: -x["liq"])[:L.ALT_UNIVERSE]
        ranked = sorted([x for x in univ if x["mom"] > 0 and x["above"]], key=lambda x: -x["score"])
        blackout = day in L.BLACKOUT_DAYS
        target = [x["m"] for x in ranked[:L.ALT_TOPN]] if btc_ok else []
        info = {x["m"]: x for x in ranked}
        self.st["signal"] = dict(day=day, btc_ok=bool(btc_ok), btc_vs_ma=float(btc.iloc[-1] / btc.iloc[-20:].mean() - 1),
                                 top=[dict(m=x["m"], name=names.get(x["m"], x["m"]), mom=x["mom"], score=x["score"])
                                      for x in ranked[:6]])
        ev = getattr(self, "events", None)
        if cap <= 0:
            for m in list(self.book.pos):
                self.book.sell(t, m, opens[m], L.ALT_FEE, L.ALT_SLIP, 0, "운용 중지에 따른 정리")
            if ev is not None:
                ev.append(dict(t=t, account="coin", strategy=self.book.strategy,
                               text="운용 중지: 과거 4년 검증에서 '최근 급등 알트가 더 오른다'는 가설이 기각됨 "
                                    "(상위 종목이 다음날 평균보다 -0.14%/일) → 현금 보관"))
            return
        if ev is not None:
            if not btc_ok:
                txt = f"일간 점검: BTC가 20일 평균 대비 {btc.iloc[-1] / btc.iloc[-20:].mean() - 1:+.1%} → 알트 신규 매수 중단, 현금 대기"
            elif not target:
                txt = "일간 점검: BTC는 상승추세지만 상승 조건(14일 수익+, 20일 평균 위)을 만족한 알트 없음 → 현금 대기"
            else:
                txt = "일간 점검: 보유 대상 " + ", ".join(f"{names.get(m, m)}({info[m]['mom']:+.1%})" for m in target)
            ev.append(dict(t=t, account="coin", strategy=self.book.strategy, text=txt + (" · 레드존(신규 매수 금지)" if blackout else "")))
        for m in list(self.book.pos):
            if m not in target:
                why = ("시장 필터: BTC가 20일 평균 아래 → 알트 전부 현금화" if not btc_ok else
                       f"순위 이탈: 상위 {L.ALT_TOPN} 밖으로 밀림" + (f" (모멘텀 {info[m]['mom']:+.1%})" if m in info else " (상승 조건 미충족)"))
                self.book.sell(t, m, opens[m], L.ALT_FEE, L.ALT_SLIP, 0, why)
        if blackout:
            return
        equity = self.book.value(opens)
        slot = equity * cap / L.ALT_TOPN
        for rank, m in enumerate(target, 1):
            if m not in self.book.pos:
                x = info[m]
                self.book.buy(t, m, names.get(m, m), opens[m], slot, L.ALT_FEE, L.ALT_SLIP,
                              f"신규 편입: 위험조정 모멘텀 {rank}위 (14일 {x['mom']:+.1%}, 20일 평균 위, BTC 상승추세)")

    def check_stops(self, t: str, m: str, low: float):
        p = self.book.pos.get(m)
        if p and low <= p["entry"] * (1 - L.ALT_STOP):
            self.book.sell(t, m, p["entry"] * (1 - L.ALT_STOP), L.ALT_FEE, L.ALT_SLIP, 0,
                           f"손절: 매수가 대비 -{L.ALT_STOP:.0%} 도달 → 상승 가설이 틀린 것으로 판단")


# ── 주식 위험조정 모멘텀 + 시장 필터 ────────────────────────────────────────
class StockSleeve:
    """주 첫 거래일 시가에 리밸런싱, 매일 종가 기준 -10% 손절(다음 시가 매도)."""

    def __init__(self, st, account, start, stocks, defensive, index, fee, slip, tax, cap_key, trades, idx_name):
        self.st = st
        st.setdefault("cash", start)
        st.setdefault("last_close_day", "")
        st.setdefault("last_open_day", "")
        st.setdefault("pending_stops", [])
        self.stocks, self.defensive, self.index = stocks, defensive, index
        self.fee, self.slip, self.tax, self.cap_key, self.idx_name = fee, slip, tax, cap_key, idx_name
        self.book = Book(st, account, "위험조정 모멘텀", trades)

    def _tax(self, sym):
        return self.tax if sym in self.stocks else 0.0

    def on_open(self, t: str, day: str, close_hist: pd.DataFrame, opens: dict, force: bool):
        """close_hist: 어제 종가까지. force=주 첫 거래일 또는 첫 진입."""
        st = self.st
        # 1) 어제 종가에 걸린 손절 처리
        for s in st["pending_stops"]:
            if s in self.book.pos and s in opens:
                p = self.book.pos[s]
                self.book.sell(t, s, opens[s], self.fee, self.slip, self._tax(s),
                               f"손절: 종가가 매수가 대비 {p['stop_ret']:+.1%} → 하락 추세로 판단, 시가 매도")
        st["pending_stops"] = []
        if not force:
            return
        # 2) 리밸런싱
        cl = close_hist.ffill()
        idx = cl[self.index]
        ma = idx.iloc[-L.STK_MA:].mean()
        filt = idx.iloc[-1] > ma
        mom, score = risk_mom(cl, L.STK_LOOK)
        names = {**self.stocks, **self.defensive}
        blackout = day in L.BLACKOUT_DAYS
        if filt:
            sc = score.iloc[-1][list(self.stocks)].dropna()
            sc = sc[sc > 0].sort_values(ascending=False).head(L.STK_TOPN)
            target = {s: 1 / L.STK_TOPN for s in sc.index}
            mode = "주식"
        else:
            sc = score.iloc[-1][list(self.defensive)].dropna().sort_values(ascending=False)
            target = {sc.index[0]: 1.0} if len(sc) and sc.iloc[0] > 0 else {}
            mode = "방어"
        st["signal"] = dict(day=day, mode=mode, index_vs_ma=float(idx.iloc[-1] / ma - 1),
                            ranking=[dict(s=s, name=names[s], mom=float(mom.iloc[-1][s]), score=float(score.iloc[-1][s]))
                                     for s in score.iloc[-1][list(self.stocks)].dropna().sort_values(ascending=False).index[:8]])
        target = {s: w for s, w in target.items() if s in opens and not np.isnan(opens[s])}
        ev = getattr(self, "events", None)
        if ev is not None:
            head = f"주간 점검: {self.idx_name} 60일 평균 대비 {idx.iloc[-1] / ma - 1:+.1%} → {mode} 모드. "
            if mode == "주식":
                body = "편입 대상: " + ", ".join(names[x] for x in target) if target else "상승 모멘텀 종목 없음 → 현금"
            elif target:
                body = "방어자산 " + ", ".join(names[x] for x in target) + " 보유"
            else:
                d60 = ", ".join(f"{names[x]} {mom.iloc[-1][x]:+.1%}" for x in self.defensive)
                body = f"방어자산도 모두 60일 하락({d60}) → 현금 보유"
            ev.append(dict(t=t, account=self.book.account, strategy=self.book.strategy,
                           text=head + body + (" · 레드존(신규 매수 금지)" if blackout else "")))
        for s in list(self.book.pos):
            if s not in target:
                if not filt and s in self.stocks:
                    why = f"시장 필터: {self.idx_name}가 60일 평균 아래({idx.iloc[-1] / ma - 1:+.1%}) → 주식 비중 0%"
                elif s in self.defensive and filt:
                    why = f"시장 필터 해제: {self.idx_name}가 60일 평균 위로 복귀 → 방어자산 정리"
                else:
                    why = f"주간 교체: 모멘텀 순위 상위 {L.STK_TOPN} 밖으로 밀림 (60일 {mom.iloc[-1][s]:+.1%})"
                self.book.sell(t, s, opens[s], self.fee, self.slip, self._tax(s), why)
        if blackout:
            return
        equity = self.book.value(opens)
        cap = L.MACRO_CAP[self.cap_key]
        ranks = list(target)
        for s, w in target.items():
            if s in self.book.pos:
                continue
            if mode == "주식":
                why = (f"주간 편입: 위험조정 모멘텀 {ranks.index(s) + 1}위 (60일 {mom.iloc[-1][s]:+.1%}), "
                       f"{self.idx_name} 60일 평균 위")
            else:
                why = (f"방어 전환: {self.idx_name}가 60일 평균 아래 → 방어자산 중 모멘텀 1위 "
                       f"(60일 {mom.iloc[-1][s]:+.1%})")
            self.book.buy(t, s, names[s], opens[s], equity * cap * w, self.fee, self.slip, why)

    def on_close(self, day: str, closes: dict):
        for s, p in self.book.pos.items():
            if s in closes and not np.isnan(closes[s]):
                p["last"] = closes[s]
                r = closes[s] / p["entry"] - 1
                if r <= -L.STK_STOP and s not in self.st["pending_stops"]:
                    p["stop_ret"] = r
                    self.st["pending_stops"].append(s)
        self.st["last_close_day"] = day
