#!/usr/bin/env bash
# Quant Lab AWS 설치 (Ubuntu / Amazon Linux 2023). 저장소 안에서 실행:
#   bash quant/lab/deploy/setup_aws.sh
# 끝나면 http://<서버 공인 IP>:8080 에서 아이디/비밀번호로 접속.
set -euo pipefail
LAB="$(cd "$(dirname "$0")/.." && pwd)"
DATA_DIR="$HOME/quantlab"
WEB_DIR="/var/www/quantlab"
PORT="${QL_PORT:-8080}"
WEB_USER="${QL_USER:-me}"

echo "== 1/6 패키지 설치"
if command -v apt-get >/dev/null; then
  sudo apt-get update -y -q
  sudo apt-get install -y -q python3-venv python3-pip nginx apache2-utils cron
  NGINX_CONF=/etc/nginx/sites-available/quantlab
  sudo systemctl enable --now cron
elif command -v dnf >/dev/null; then
  sudo dnf install -y -q python3 python3-pip nginx httpd-tools cronie
  NGINX_CONF=/etc/nginx/conf.d/quantlab.conf
  sudo systemctl enable --now crond
else
  echo "지원하지 않는 OS입니다 (apt 또는 dnf 필요)"; exit 1
fi
python3 -c 'import sys; assert sys.version_info >= (3, 9), "Python 3.9 이상이 필요합니다"'

echo "== 2/6 파이썬 환경"
python3 -m venv "$LAB/.venv"
"$LAB/.venv/bin/pip" install -q --upgrade pip
"$LAB/.venv/bin/pip" install -q pyupbit yfinance pandas numpy

echo "== 3/6 계좌 상태 (처음이면 마지막 상태에서 이어감)"
mkdir -p "$DATA_DIR"
[ -f "$DATA_DIR/state.json" ] || cp "$LAB/deploy/seed_state.json" "$DATA_DIR/state.json"
sudo mkdir -p "$WEB_DIR"
sudo chown "$USER" "$WEB_DIR"

echo "== 4/6 첫 실행 (밀린 시세를 따라잡느라 1~2분 걸릴 수 있음)"
bash "$LAB/deploy/run_once.sh"

echo "== 5/6 웹페이지 (포트 $PORT, 비밀번호 보호)"
if [ ! -f /etc/nginx/quantlab.htpasswd ]; then
  echo "접속할 때 쓸 비밀번호를 정하세요 (아이디: $WEB_USER)"
  sudo htpasswd -c /etc/nginx/quantlab.htpasswd "$WEB_USER"
fi
sudo tee "$NGINX_CONF" >/dev/null <<NGINX
server {
    listen $PORT;
    server_name _;
    root $WEB_DIR;
    auth_basic "Quant Lab";
    auth_basic_user_file /etc/nginx/quantlab.htpasswd;
    location = /data.json { add_header Cache-Control "no-store"; }
    location / { try_files \$uri \$uri/ /index.html; }
}
NGINX
[ -d /etc/nginx/sites-enabled ] && sudo ln -sf "$NGINX_CONF" /etc/nginx/sites-enabled/quantlab
# 웹서버가 홈 아래가 아닌 /var/www만 읽으므로 권한 문제 없음
sudo nginx -t
sudo systemctl enable --now nginx
sudo systemctl reload nginx

echo "== 6/6 10분마다 자동 실행 등록"
( crontab -l 2>/dev/null | grep -v quantlab_run || true
  echo "*/10 * * * * bash $LAB/deploy/run_once.sh >> $DATA_DIR/run.log 2>&1 # quantlab_run" ) | crontab -

IP=$(curl -s -m 3 http://checkip.amazonaws.com || echo "<서버 공인 IP>")
echo
echo "완료: http://$IP:$PORT  (아이디 $WEB_USER)"
echo "AWS 콘솔 > EC2 > 보안 그룹 > 인바운드 규칙에 TCP $PORT 를 '내 IP'로 추가해야 접속됩니다."
