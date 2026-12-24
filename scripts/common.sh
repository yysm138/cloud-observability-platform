#!/usr/bin/env bash
# 公共函数：自动识别 docker compose 插件或独立 docker-compose（兼容 Compose v1/v2）
set -euo pipefail

if docker compose version >/dev/null 2>&1; then
  compose() { docker compose "$@"; }
elif command -v docker-compose >/dev/null 2>&1; then
  compose() { docker-compose "$@"; }
else
  echo "未找到 Docker Compose（docker compose 或 docker-compose）" >&2
  exit 1
fi
