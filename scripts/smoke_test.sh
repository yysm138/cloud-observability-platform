#!/usr/bin/env bash
# 部署后的最小冒烟测试：关键 HTTP 接口是否可用、Prometheus 是否抓取成功
set -euo pipefail
cd "$(dirname "$0")/.."
source scripts/common.sh

PASS=0; FAIL=0
check() {
  local name="$1" url="$2" expect="$3"
  local code
  code=$(curl -sS -o /dev/null -w '%{http_code}' --max-time 10 "$url" || true)
  if [ "$code" = "$expect" ]; then echo "[PASS] $name -> HTTP $code"; PASS=$((PASS+1));
  else echo "[FAIL] $name -> HTTP $code (expect $expect) $url"; FAIL=$((FAIL+1)); fi
}

check "Prometheus 健康"   "http://127.0.0.1:9090/-/healthy" 200
check "Alertmanager 健康" "http://127.0.0.1:9093/-/healthy" 200
check "Grafana 健康"     "http://127.0.0.1:3000/api/health" 200
check "Loki 就绪"        "http://127.0.0.1:3100/ready" 200
check "cloud-app 健康"   "http://127.0.0.1:8000/healthz" 200
check "node-exporter"    "http://127.0.0.1:9100/metrics" 200
check "cAdvisor 健康"    "http://127.0.0.1:8080/healthz" 200
check "Grafana 数据源"   "http://127.0.0.1:3000/api/datasources" 200

echo
echo "==> Prometheus targets 摘要"
curl -sS http://127.0.0.1:9090/api/v1/targets | python3 -c 'import json,sys; d=json.load(sys.stdin); [print(t["labels"]["job"], t["health"]) for t in d["data"]["activeTargets"]]' 2>/dev/null || echo "(python3 不可用，可浏览器访问 http://localhost:9090/targets)"

echo
echo "==> docker compose ps"
compose ps

echo
echo "SMOKE RESULT: PASS=$PASS FAIL=$FAIL"
[ "$FAIL" -eq 0 ]
