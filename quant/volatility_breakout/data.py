"""업비트 일봉 데이터 수집 (pyupbit)."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

DATA_DIR = Path(__file__).parent / "data"

COLUMNS = {"open": "Open", "high": "High", "low": "Low", "close": "Close", "volume": "Volume"}


def fetch_daily(ticker: str = "KRW-BTC", days: int = 1500, use_cache: bool = True) -> pd.DataFrame:
    """업비트 일봉을 가져와 backtesting.py 형식(Open/High/Low/Close/Volume)으로 반환.

    업비트 일봉은 매일 09:00(KST)에 시작한다. 마지막 행은 진행 중인 오늘 캔들이므로 제거한다.
    """
    DATA_DIR.mkdir(exist_ok=True)
    cache = DATA_DIR / f"{ticker}_day_{days}.csv"
    if use_cache and cache.exists():
        return pd.read_csv(cache, index_col=0, parse_dates=True)

    import pyupbit

    df = pyupbit.get_ohlcv(ticker, interval="day", count=days)
    if df is None or df.empty:
        raise RuntimeError(f"{ticker} 데이터를 가져오지 못했습니다. 네트워크/티커를 확인하세요.")
    df = df.rename(columns=COLUMNS)[list(COLUMNS.values())]
    df = df.iloc[:-1]  # 진행 중인 오늘 캔들 제외
    df.to_csv(cache)
    return df


def make_synthetic(days: int = 1500, seed: int = 0) -> pd.DataFrame:
    """코드 동작 확인용 가상 데이터 (실제 시장 데이터 아님)."""
    rng = np.random.default_rng(seed)
    ret = rng.standard_t(df=4, size=days) * 0.025
    close = 50_000_000 * np.exp(np.cumsum(ret))
    open_ = np.r_[close[0], close[:-1]] * (1 + rng.normal(0, 0.001, days))
    wick = np.abs(rng.normal(0, 0.015, (2, days)))
    high = np.maximum(open_, close) * (1 + wick[0])
    low = np.minimum(open_, close) * (1 - wick[1])
    idx = pd.date_range("2022-01-01 09:00", periods=days, freq="D")
    return pd.DataFrame(
        {"Open": open_, "High": high, "Low": low, "Close": close, "Volume": 1.0}, index=idx
    )
