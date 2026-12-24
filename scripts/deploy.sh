#!/usr/bin/env bash
# 一键部署：构建 cloud-app 与 loadgen 镜像并启动核心监控栈
set -euo pipefail
cd "$(dirname "$0")/.."
source scripts/common.sh

echo "==> docker compose version"
if docker compose version >/dev/null 2>&1; then docker compose version; else docker-compose version; fi

echo "==> 构建本地镜像（cloud-app / loadgen）"
compose --profile testing build

echo "==> 启动核心监控栈"
compose up -d

echo "==> 容器状态"
compose ps
