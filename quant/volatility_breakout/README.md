# 변동성 돌파 전략 (업비트 · pyupbit · backtesting.py)

## 규칙
| 항목 | 내용 |
|---|---|
| 기준 캔들 | 업비트 일봉 (09:00 ~ 다음날 09:00 KST) |
| 목표가 | 당일 시가 + k × (전일 고가 − 전일 저가), 기본 k = 0.5 |
| 필터 | 전일 종가 > 전일까지 5일 이동평균 (하락 추세 헛돌파 방지) |
| 매수 | 장중 목표가 도달 시 1회 |
| 매도 | 다음날 09:00 시가 전량 매도 |
| 비중 | min(99%, 3% ÷ 전일 변동폭%) → 변동성이 클수록 적게 매수 |
| 비용 | 편도 수수료 0.05% + 슬리피지 0.05% |

## 설치
```bash
cd quant/volatility_breakout
pip install -r requirements.txt
```

## 1) 백테스트
```bash
python backtest.py                    # KRW-BTC 최근 1500일, k=0.5
python backtest.py --k 0.6 --ma 10    # 파라미터 변경
python backtest.py --no-filter        # 이동평균 필터 끄기
python backtest.py --walk-forward     # 앞 70% 최적화 → 뒤 30% 검증 (가장 중요)
python backtest.py --plot             # 차트 HTML 저장
python backtest.py --ticker KRW-ETH   # 다른 코인
```
- 데이터는 `data/`에 캐시됩니다. 새로 받으려면 `--refresh`.
- **판단은 `--walk-forward`의 검증 구간 결과로** 하세요. 그리고 `Buy & Hold Return`, `Buy & Hold MDD`와 비교하세요.

## 2) 모의투자 (실제 주문 없음)
```bash
python live.py
```
가상 잔고(기본 100만 원)로 실시간 시세에 맞춰 매매하고 `paper.log`, `state/paper.json`에 기록합니다.

## 3) 실전 (소액, 모의투자 검증 후)
```bash
export UPBIT_ACCESS=...  UPBIT_SECRET=...
export TELEGRAM_TOKEN=... TELEGRAM_CHAT=...   # 선택
LIVE=1 python live.py
```
- API 키는 **출금 권한 없이**, **IP 제한**을 걸어 발급하세요.
- 월초 대비 -10%가 되면 그달 매매를 자동 중지합니다.
- `live.py` 상단의 `K`, `MA_WINDOW` 등은 백테스트에서 검증한 값과 같게 맞추세요.
- AWS에서 24시간 돌릴 때는 `tmux`나 `systemd`로 실행하세요.

## 알아둘 한계
- 백테스트는 장중 가격 경로를 모르므로 "고가 ≥ 목표가이면 목표가에 체결"로 가정합니다. 급등 시 실제 체결가는 더 나쁠 수 있습니다.
- 봇을 장중에 처음 켜면, 이미 목표가를 넘은 상태에서 더 비싼 가격에 매수될 수 있습니다. 09:00 전에 켜두는 것이 좋습니다.
- 실전 매수는 시장가 주문이라, 체결가는 업비트 응답 로그(`live.log`)로 확인해야 합니다.
- 투자 자문이 아니며, 과거 성과가 미래 수익을 보장하지 않습니다.
