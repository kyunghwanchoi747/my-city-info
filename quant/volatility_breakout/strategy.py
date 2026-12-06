"""변동성 돌파 전략 (backtesting.py).

규칙 (업비트 일봉, 하루 = 09:00 ~ 다음날 09:00 KST)
- 목표가 = 당일 시가 + k × (전일 고가 − 전일 저가)
- 필터  = 전일 종가 > 전일까지의 이동평균(ma_window일)  (하락 추세에서 헛돌파 방지)
- 매수  = 장중 가격이 목표가에 닿으면 목표가에 매수 (시가가 이미 목표가 위면 시가)
- 매도  = 다음날 09:00 시가에 전량 매도 (보유 기간 최대 1일)
- 비중  = min(max_size, target_vol / 전일 변동폭%)  → 변동성이 클수록 적게 매수
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from backtesting import Strategy


def sma(values, n):
    return pd.Series(values).rolling(n).mean().to_numpy()


class VolatilityBreakout(Strategy):
    k = 0.5
    ma_window = 5
    use_ma_filter = True
    target_vol = 0.03   # 전일 변동폭이 3%를 넘으면 비중을 비례해서 줄임
    max_size = 0.99     # 자산 대비 최대 투입 비중
    trade_start = 0     # 이 위치(행 번호)부터 매매 시작 (앞부분은 이동평균 계산용)

    def init(self):
        o = np.asarray(self.data.Open, dtype=float)
        h = np.asarray(self.data.High, dtype=float)
        l = np.asarray(self.data.Low, dtype=float)

        prev_range = np.r_[np.nan, (h - l)[:-1]]
        # 오늘의 목표가: 오늘 시가와 어제 변동폭만 사용하므로 미래 데이터를 쓰지 않음
        target_today = o + self.k * prev_range
        self.target = self.I(lambda: target_today, name=f"target(k={self.k})", overlay=True)
        self.ma = self.I(sma, self.data.Close, self.ma_window, name=f"MA{self.ma_window}")

        # next()는 '오늘 장 마감 후' 호출되고, 거기서 낸 주문은 '내일' 체결된다.
        # 내일의 목표가(내일 시가 + k×오늘 변동폭)를 역지정가로 미리 걸어두기 위해 한 칸 당겨 둔다.
        # 이 값은 내일 장중 체결 가격으로만 쓰이며, 내일 시가는 장 시작과 동시에 알 수 있는 값이다.
        self._next_target = np.r_[target_today[1:], np.nan]

    def next(self):
        i = len(self.data) - 1

        # 체결되지 않은 어제 주문 취소, 보유분은 다음 시가(내일 09:00)에 청산
        for order in list(self.orders):
            order.cancel()
        if self.position:
            self.position.close()

        if i + 1 < self.trade_start:
            return
        stop = self._next_target[i]
        if np.isnan(stop):
            return
        if self.use_ma_filter and not self.data.Close[-1] > self.ma[-1]:
            return

        range_pct = (self.data.High[-1] - self.data.Low[-1]) / self.data.Close[-1]
        size = self.max_size if range_pct <= 0 else min(self.max_size, self.target_vol / range_pct)
        if size <= 0.001:
            return
        self.buy(size=size, stop=stop)
