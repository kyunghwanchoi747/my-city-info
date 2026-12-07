#!/usr/bin/env bash
# Quant Lab 1회 실행 (cron이 10분마다 호출). 동시에 두 번 돌지 않도록 잠금.
set -euo pipefail
LAB="$(cd "$(dirname "$0")/.." && pwd)"
DATA_DIR="${QL_HOME:-$HOME/quantlab}"
WEB_DIR="${QL_WEB:-/var/www/quantlab}"
mkdir -p "$DATA_DIR"
exec 9>"$DATA_DIR/.lock"
flock -n 9 || exit 0
cd "$LAB"
cp "$DATA_DIR/state.json" "$DATA_DIR/state.prev.json" 2>/dev/null || true
"$LAB/.venv/bin/python" run.py --state "$DATA_DIR/state.json" --out "$WEB_DIR/data.json"
cp "$LAB/site/index.html" "$WEB_DIR/index.html"
