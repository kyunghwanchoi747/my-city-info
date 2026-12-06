# 변동성 국면 그리드 전략 — 모의투자

## 전략 (3층 구조)
| 층 | 규칙 | 근거 |
|---|---|---|
| 1층 거시 다이얼 | 투입 한도 = 자산 × `MACRO_CAP` (현재 30%, 위험회피). FOMC 등 레드존 날은 신규 매수 금지 | 금리 인상·달러 강세·ETF 유출 국면 |
| 2층 국면 판단 | 매일 09:00, 최근 20일 변동성 > 43%면 그리드 가동, 아니면 보유분 청산 후 현금 | 고변동 뒤 4주: 그리드 수익확률 74%(앞 2년) → 87%(처음 보는 뒤 2년) |
| 그리드 | 가동 시점 가격 아래로 2% 간격 10칸, 칸마다 예산의 1/10 지정가 매수, 2% 위에서 지정가 매도 | 공포 국면의 과한 오르내림을 수확 |
| 3층 리스크 | 맨 아래 칸보다 3% 더 떨어지면 전량 손절 / 월 -10%면 그달 중단 | 그리드의 약점(계속 하락) 차단 |

설정은 모두 `config.py`. 주 1회 거시 상황을 보고 `MACRO_CAP`, `BLACKOUT_DAYS`만 사람이 고친다.

## 파일
- `config.py` 설정 · `engine.py` 매매 엔진(모의/백테스트 공용, 매매마다 사유 기록)
- `replay.py` 과거 데이터를 엔진에 그대로 흘려 넣는 검증
- `bot.py` 실시간 모의투자 (업비트 1분봉, **실제 주문 없음**)

## 실행
```bash
pip install pyupbit pandas numpy
python replay.py --cap 0.3          # 과거 검증
python bot.py                       # 실시간 모의투자
```
결과: `state/status.json`(현황), `state/trades.csv`(매매와 사유), `state/bot.log`

## AWS에서 24시간 실행 (systemd)
```ini
# /etc/systemd/system/regime-grid.service
[Unit]
Description=regime grid paper trading
After=network-online.target
[Service]
WorkingDirectory=/home/ubuntu/my-city-info/quant/regime_grid
ExecStart=/usr/bin/python3 bot.py
Restart=always
[Install]
WantedBy=multi-user.target
```
`sudo systemctl enable --now regime-grid` / 로그: `tail -f state/bot.log`

## 체결 가정 (보수적)
- 지정가 매수는 저가가 매수가보다 **낮아야**, 매도는 고가가 매도가보다 **높아야** 체결 (닿기만 하면 미체결)
- 같은 캔들 안에서는 손절 → 매도 → 매수 순
- 수수료 편도 0.05%, 시장가(손절·청산)는 추가로 0.1% 불리하게 체결
