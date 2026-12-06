"""변동성 국면 그리드 전략 엔진 (모의투자·백테스트 공용).

캔들을 하나씩 넣으면 규칙대로 가상 체결하고, 모든 매매에 '왜'를 기록한다.
- 지정가(그리드) 체결: 캔들 저가가 매수가보다 '낮아야' 매수, 고가가 매도가보다 '높아야' 매도 (닿기만 하면 미체결로 보수적 처리)
- 같은 캔들 안에서는 손절 → 매도 → 매수 순서로 처리
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field, asdict

import grid_config as C


@dataclass
class Slot:
    buy_px: float
    sell_px: float
    qty: float = 0.0
    cost: float = 0.0       # 매수에 쓴 원화 (수수료 포함)


@dataclass
class State:
    cash: float = C.START_CASH
    coin: float = 0.0
    day: str = ""
    month: str = ""
    month_start_equity: float = C.START_CASH
    halted: bool = False            # 월 손실 한도로 중단
    stopped_today: bool = False     # 오늘 손절 → 내일 09:00까지 재가동 금지
    vol: float = math.nan
    regime: str = ""
    grid_on: bool = False
    anchor: float = 0.0
    budget: float = 0.0
    slots: list = field(default_factory=list)
    peak_equity: float = C.START_CASH
    max_dd: float = 0.0


class Engine:
    def __init__(self, state: State | None = None, log=print):
        self.s = state or State()
        self.trades: list[dict] = []
        self.log = log

    # ── 공통 ──────────────────────────────────────────────────────────
    def equity(self, px: float) -> float:
        return self.s.cash + self.s.coin * px

    def _record(self, ts, side, px, qty, krw, fee, reason, mark_px, pnl=None):
        t = dict(time=str(ts), side=side, price=round(px), qty=qty, krw=round(krw), fee=round(fee),
                 reason=reason, pnl=None if pnl is None else round(pnl), cash=round(self.s.cash), coin=self.s.coin,
                 equity=round(self.equity(mark_px)))
        self.trades.append(t)
        self.log(f"{ts} {side} {px:,.0f} x {qty:.8f} ({krw:,.0f}원) | {reason} | 자산 {t['equity']:,}원")

    def _buy_limit(self, ts, slot: Slot, i):
        krw = self.s.budget / C.GRID_LEVELS
        krw = min(krw, self.s.cash)
        if krw < C.MIN_ORDER_KRW:
            return
        fee = krw * C.FEE
        qty = (krw - fee) / slot.buy_px
        self.s.cash -= krw
        self.s.coin += qty
        slot.qty, slot.cost = qty, krw
        self._record(ts, "BUY", slot.buy_px, qty, krw, fee,
                     f"그리드 {i+1}번칸 매수: 가격이 {slot.buy_px:,.0f}원 아래로 내려옴 (고변동 {self.s.vol:.0%} 국면)",
                     slot.buy_px)

    def _sell_limit(self, ts, slot: Slot, i):
        gross = slot.qty * slot.sell_px
        fee = gross * C.FEE
        self.s.cash += gross - fee
        self.s.coin -= slot.qty
        pnl = gross - fee - slot.cost
        qty = slot.qty
        slot.qty, slot.cost = 0.0, 0.0
        self._record(ts, "SELL", slot.sell_px, qty, gross, fee,
                     f"그리드 {i+1}번칸 익절: {C.GRID_STEP:.0%} 반등해 {slot.sell_px:,.0f}원 도달",
                     slot.sell_px, pnl)

    def _liquidate(self, ts, px, why):
        """보유 코인 전량 시장가 매도 + 그리드 종료."""
        if self.s.coin * px >= C.MIN_ORDER_KRW:
            fill = px * (1 - C.MARKET_SLIPPAGE)
            gross = self.s.coin * fill
            fee = gross * C.FEE
            cost = sum(sl["cost"] if isinstance(sl, dict) else sl.cost for sl in self._slots())
            qty = self.s.coin
            self.s.cash += gross - fee
            self.s.coin = 0.0
            self._record(ts, "SELL", fill, qty, gross, fee, why, fill, gross - fee - cost)
        self.s.grid_on = False
        self.s.slots = []

    def _slots(self) -> list[Slot]:
        # 상태 파일에서 불러오면 dict이므로 Slot으로 맞춘다
        self.s.slots = [sl if isinstance(sl, Slot) else Slot(**sl) for sl in self.s.slots]
        return self.s.slots

    def _start_grid(self, ts, px, why):
        eq = self.equity(px)
        self.s.budget = min(eq * C.MACRO_CAP, self.s.cash)
        self.s.anchor = px
        self.s.slots = [Slot(px * (1 - C.GRID_STEP) ** k, px * (1 - C.GRID_STEP) ** (k - 1))
                        for k in range(1, C.GRID_LEVELS + 1)]
        self.s.grid_on = True
        low = self.s.slots[-1].buy_px
        self.log(f"{ts} GRID {why}: 기준가 {px:,.0f}, 예산 {self.s.budget:,.0f}원 "
                 f"(자산의 {C.MACRO_CAP:.0%}), 매수칸 {self.s.slots[0].buy_px:,.0f} ~ {low:,.0f}, "
                 f"손절선 {low * (1 - C.GRID_STOP):,.0f}")

    # ── 하루 시작 (09:00 KST) ───────────────────────────────────────────
    def on_day(self, ts, day: str, vol: float, px: float):
        s = self.s
        s.day, s.vol, s.stopped_today = day, vol, False
        month = day[:7]
        if s.month != month:
            s.month, s.month_start_equity, s.halted = month, self.equity(px), False
        s.regime = "고변동" if vol > C.VOL_HIGH else "저·중변동"
        blackout = day in C.BLACKOUT_DAYS
        self.log(f"{ts} DAY {day} 변동성 {vol:.0%} → {s.regime}"
                 f"{' / 레드존' if blackout else ''}{' / 월손실 중단 중' if s.halted else ''}"
                 f" | 자산 {self.equity(px):,.0f}원")

        if s.grid_on and s.regime != "고변동":
            self._liquidate(ts, px, f"국면 종료 청산: 변동성이 {vol:.0%}로 내려가 그리드 이점이 사라짐")
        if not s.grid_on and s.regime == "고변동" and not s.halted and not blackout:
            self._start_grid(ts, px, f"가동: 변동성 {vol:.0%} > 기준 {C.VOL_HIGH:.0%}")

    # ── 캔들 처리 ────────────────────────────────────────────────────────
    def on_candle(self, ts, o, h, l, c):
        s = self.s
        if s.grid_on:
            slots = self._slots()
            stop_px = slots[-1].buy_px * (1 - C.GRID_STOP)
            if l <= stop_px:
                self._liquidate(ts, min(o, stop_px),
                                f"손절: 맨 아래 칸보다 {C.GRID_STOP:.0%} 더 하락({stop_px:,.0f}원) → 등락이 아니라 추세 하락으로 판단")
                s.stopped_today = True
            else:
                for i, sl in enumerate(slots):
                    if sl.qty > 0 and h > sl.sell_px:
                        self._sell_limit(ts, sl, i)
                if s.day not in C.BLACKOUT_DAYS:
                    for i, sl in enumerate(slots):
                        if sl.qty == 0 and l < sl.buy_px:
                            self._buy_limit(ts, sl, i)
                # 보유 없이 가격이 한 칸 이상 올라가면 그리드를 현재가 기준으로 다시 깐다
                if s.coin == 0 and c > s.anchor * (1 + C.GRID_STEP):
                    self._start_grid(ts, c, "재설정: 보유 없이 가격이 한 칸 이상 상승해 기준가를 올림")

        eq = self.equity(c)
        s.peak_equity = max(s.peak_equity, eq)
        s.max_dd = min(s.max_dd, eq / s.peak_equity - 1)
        if not s.halted and eq / s.month_start_equity - 1 <= C.MONTHLY_STOP:
            self._liquidate(ts, c, f"월 손실 한도 도달({eq / s.month_start_equity - 1:.1%}) → 이번 달 매매 중단")
            s.halted = True

    def state_dict(self) -> dict:
        d = asdict(self.s)
        d["slots"] = [asdict(sl) if isinstance(sl, Slot) else sl for sl in self.s.slots]
        return d
