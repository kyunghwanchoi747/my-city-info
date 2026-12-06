"""투자 대상 (Yahoo Finance 티커)."""
KR_STOCKS = {
    "005930.KS": "삼성전자", "000660.KS": "SK하이닉스", "373220.KS": "LG에너지솔루션",
    "207940.KS": "삼성바이오로직스", "005380.KS": "현대차", "000270.KS": "기아",
    "068270.KS": "셀트리온", "105560.KS": "KB금융", "055550.KS": "신한지주",
    "035420.KS": "NAVER", "005490.KS": "POSCO홀딩스", "028260.KS": "삼성물산",
    "012330.KS": "현대모비스", "035720.KS": "카카오", "006400.KS": "삼성SDI",
    "051910.KS": "LG화학", "086790.KS": "하나금융지주", "329180.KS": "HD현대중공업",
    "012450.KS": "한화에어로스페이스", "034020.KS": "두산에너빌리티", "032830.KS": "삼성생명",
    "015760.KS": "한국전력", "033780.KS": "KT&G", "003550.KS": "LG", "009540.KS": "HD한국조선해양",
}
KR_DEFENSIVE = {"261240.KS": "KODEX 미국달러선물", "132030.KS": "KODEX 골드선물(H)", "114260.KS": "KODEX 국고채3년"}
KR_INDEX = "^KS11"

US_STOCKS = {
    "AAPL": "Apple", "MSFT": "Microsoft", "NVDA": "NVIDIA", "AMZN": "Amazon", "GOOGL": "Alphabet",
    "META": "Meta", "TSLA": "Tesla", "AVGO": "Broadcom", "JPM": "JPMorgan", "V": "Visa",
    "MA": "Mastercard", "UNH": "UnitedHealth", "LLY": "Eli Lilly", "XOM": "Exxon Mobil",
    "COST": "Costco", "WMT": "Walmart", "HD": "Home Depot", "PG": "P&G", "JNJ": "J&J",
    "BRK-B": "Berkshire B", "NFLX": "Netflix", "AMD": "AMD", "ORCL": "Oracle", "KO": "Coca-Cola",
    "PEP": "PepsiCo",
}
US_DEFENSIVE = {"TLT": "미국 장기국채 ETF", "GLD": "금 ETF", "SHY": "미국 단기국채 ETF"}
US_INDEX = "SPY"
