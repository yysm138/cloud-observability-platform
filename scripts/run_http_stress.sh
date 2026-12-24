#!/usr/bin/env bash
# HTTP 压测：默认 8 并发、持续 60 秒，对 cloud-app 的慢接口施加真实业务请求，
# 用于验证 app_requests_total、响应延迟直方图、容器 CPU 曲线与日志采集。
# 用法： bash scripts/run_http_stress.sh [concurrency] [duration_seconds] [ms]
set -euo pipefail
cd "$(dirname "$0")/.."
source scripts/common.sh
CONC="${1:-8}"
DURATION="${2:-60}"
MS="${3:-50}"
URL="http://cloud-app:8000/api/slow?ms=${MS}"
echo "==> 开始 HTTP 压测：url=$URL concurrency=$CONC duration=${DURATION}s"
compose --profile testing run --rm loadgen http --url "$URL" --concurrency "$CONC" --duration "$DURATION"
