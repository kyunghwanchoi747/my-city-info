# Quant Lab — AWS 설치

AWS 서버에서 10분마다 엔진이 돌고, 결과 페이지를 비밀번호로 보호해 `http://<서버IP>:8080` 에서 봅니다.
Claude 사용량은 들지 않습니다. 시작 상태는 `seed_state.json`(2026-12-07 09:22 기준 계좌)이며,
첫 실행 때 그 이후 시세를 시간순으로 다시 처리해 따라잡습니다 (BTC 1분봉은 최대 7일).

## 설치 (EC2에 SSH 접속 후)
```bash
git clone -b claude/adaptive-quant-trading-rfeffk https://github.com/kyunghwanchoi747/my-city-info.git
bash my-city-info/quant/lab/deploy/setup_aws.sh
```
- 비공개 저장소라 clone 때 GitHub 로그인(아이디 + Personal Access Token)이 필요할 수 있습니다.
- 중간에 접속 비밀번호를 정하라는 입력창이 나옵니다 (아이디는 `me`).
- Ubuntu, Amazon Linux 2023 지원. Python 3.9 이상.

## 접속 열기
AWS 콘솔 → EC2 → 인스턴스의 보안 그룹 → 인바운드 규칙 편집 → **사용자 지정 TCP 8080** 추가.
- 휴대폰 등 어디서나 보려면 소스 `0.0.0.0/0` (비밀번호로 보호됨)
- 집/회사에서만 보려면 소스 `내 IP` (더 안전)

HTTP라 비밀번호가 암호화되지 않고 전송되니 다른 곳에 쓰지 않는 비밀번호를 쓰세요.

## 운영
| 하고 싶은 것 | 명령 |
|---|---|
| 실행 기록 보기 | `tail -f ~/quantlab/run.log` |
| 지금 바로 한 번 실행 | `bash ~/my-city-info/quant/lab/deploy/run_once.sh` |
| 코드 업데이트 | `cd ~/my-city-info && git pull` (다음 실행부터 적용) |
| 거시 다이얼·레드존 변경 | `quant/lab/lab_config.py` 의 `MACRO_CAP`, `BLACKOUT_DAYS` 수정 |
| 자동 실행 멈추기 | `crontab -l \| grep -v quantlab_run \| crontab -` |
| 비밀번호 바꾸기 | `sudo htpasswd /etc/nginx/quantlab.htpasswd me` |

상태 파일: `~/quantlab/state.json` (직전 상태는 `state.prev.json`에 자동 백업)
