#!/usr/bin/env bash
# 部署脚本：一条命令完成「拉镜像 → 启动 → 等待健康 → 失败打印现场」
# 用法：./deploy.sh
set -euo pipefail

cd "$(dirname "$0")"

echo "[1/3] 拉取镜像"
docker compose pull

echo "[2/3] 启动并等待健康检查通过"
if ! docker compose up -d --wait --wait-timeout 180; then
    echo "[3/3] 启动失败，打印现场"
    docker compose ps -a
    docker compose logs --tail 100
    exit 1
fi

echo "[3/3] 部署成功"
docker compose ps
