"""Quant Lab 전체 설정."""
# 계좌별 시작 자금
COIN_START = 100_000_000          # 원: BTC 그리드 5천만 + 알트 로테이션 5천만
COIN_GRID_SHARE = 0.5
KR_START = 100_000_000            # 원
US_START = 100_000                # 달러

# 1층 거시 다이얼 (계좌별 최대 투입 비중). 주 1회 사람이 조정
MACRO_CAP = {"btc": 0.30, "alt": 0.0, "kr": 0.60, "us": 0.60}   # alt 0: 과거 검증에서 모멘텀 가설 기각(2026-12-07) → 운용 중지
BLACKOUT_DAYS = ["2026-12-09", "2026-12-10"]   # FOMC 전후: 신규 매수 금지

# 알트 로테이션
ALT_LOOK, ALT_TOPN, ALT_STOP, ALT_UNIVERSE = 14, 3, 0.10, 20
ALT_FEE, ALT_SLIP = 0.0005, 0.001
STABLES = {"USDT", "USDC", "USDS", "DAI", "TUSD", "USDE", "FDUSD", "PYUSD", "USD1"}

# 주식 모멘텀
STK_LOOK, STK_TOPN, STK_STOP, STK_MA = 60, 5, 0.10, 60
KR_FEE, KR_SLIP, KR_TAX = 0.00015, 0.0005, 0.0020     # 매도 시 증권거래세(주식만, ETF 제외)
US_FEE, US_SLIP = 0.0010, 0.0005
