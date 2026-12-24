#!/usr/bin/env bash
# CPU 压测：默认 4 个 worker、持续 120 秒，验证 HighCPUUsage 告警触发 -> 恢复
# 用法： bash scripts/run_cpu_stress.sh [workers] [duration_seconds]
set -euo pipefail
cd "$(dirname "$0")/.."
source scripts/common.sh
WORKERS="${1:-4}"
DURATION="${2:-120}"
echo "==> 开始 CPU 压测：workers=$WORKERS duration=${DURATION}s"
compose --profile testing run --rm loadgen cpu --workers "$WORKERS" --duration "$DURATION"
echo "==> CPU 压测结束时间（UTC）：$(date -u +%Y-%m-%dT%H:%M:%SZ)"
