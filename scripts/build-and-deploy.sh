#!/usr/bin/env bash
# ============================================================================
# 本地构建前端 + 推送到服务器的脚本
# 用法：bash scripts/build-and-deploy.sh [user@host] [--local]
#
#   bash scripts/build-and-deploy.sh                    # 仅构建前端到 server/frontend-dist
#   bash scripts/build-and-deploy.sh root@1.2.3.4       # 构建 + rsync 到服务器
#   bash scripts/build-and-deploy.sh --local            # 构建 + 本地启动验证
# ============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
FRONTEND_DIR="$PROJECT_DIR/CompoundEye"
SERVER_DIR="$PROJECT_DIR/server"
DIST_DIR="$SERVER_DIR/frontend-dist"

echo "========================================"
echo " CompoundEye 构建 & 部署"
echo "========================================"

# --- 1. 构建前端 -------------------------------------------------------
echo "[1/3] 构建前端 Web 静态文件..."

cd "$FRONTEND_DIR"

# 设置环境变量：同源部署，API 路径用相对路径
export EXPO_PUBLIC_API_BASE_URL=""

# 检查 node_modules
if [ ! -d "node_modules" ]; then
    echo "      安装前端依赖..."
    npm install
fi

echo "      导出 Web 静态文件..."
npx expo export --platform web 2>&1

# --- 2. 复制到 server 目录 ---------------------------------------------
echo "[2/3] 复制前端产物到 server/frontend-dist..."
rm -rf "$DIST_DIR"
cp -r dist "$DIST_DIR"
echo "      已复制到: $DIST_DIR"

# --- 3. 推送到服务器 / 本地启动 -----------------------------------------
REMOTE="${1:-}"

if [ "$REMOTE" = "--local" ]; then
    echo "[3/3] 本地启动验证模式..."
    echo ""
    echo "  前端已构建到 $DIST_DIR"
    echo "  确保 server/.env 中有: FRONTEND_DIR=frontend-dist"
    echo "  然后运行: cd server && bash deploy.sh"
    echo ""
elif [ -n "$REMOTE" ]; then
    echo "[3/3] 推送到服务器: $REMOTE ..."
    # 同步 server 目录（排除 .venv、__pycache__、.env 避免覆盖服务器配置）
    rsync -avz --progress \
        --exclude '.venv' \
        --exclude '__pycache__' \
        --exclude '*.pyc' \
        --exclude 'dev.db' \
        "$SERVER_DIR/" "$REMOTE:~/compoundeye/server/"

    echo ""
    echo "========================================"
    echo " 推送完成！在服务器上执行："
    echo "   cd ~/compoundeye/server"
    echo "   bash deploy.sh --daemon"
    echo "========================================"
else
    echo "[3/3] 仅本地构建完成。"
    echo ""
    echo "  前端已构建到: $DIST_DIR"
    echo ""
    echo "  部署到服务器："
    echo "    bash scripts/build-and-deploy.sh root@你的服务器IP"
    echo ""
    echo "  本地验证（需在 server/.env 加 FRONTEND_DIR=frontend-dist）："
    echo "    cd server && bash deploy.sh"
fi
