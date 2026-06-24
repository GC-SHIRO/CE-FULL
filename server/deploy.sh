#!/usr/bin/env bash
# ============================================================================
# CompoundEye 服务器端一键部署脚本
# 用法：在服务器上 clone 代码后，执行 bash deploy.sh
# 前提：服务器已安装 Python 3.11+ 和 pip
# ============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$SCRIPT_DIR"

echo "========================================"
echo " CompoundEye 服务器部署"
echo "========================================"

# --- 1. Python 虚拟环境 ------------------------------------------------
if [ ! -d ".venv" ]; then
    echo "[1/5] 创建 Python 虚拟环境..."
    python3 -m venv .venv
fi

echo "[1/5] 激活虚拟环境..."
source .venv/bin/activate

# --- 2. 安装依赖 -------------------------------------------------------
echo "[2/5] 安装 Python 依赖..."
pip install -r requirements.txt

# --- 3. 环境变量检查 ---------------------------------------------------
if [ ! -f ".env" ]; then
    if [ -f ".env.example" ]; then
        echo "[!] 未找到 .env，已从 .env.example 复制，请编辑填入密钥！"
        cp .env.example .env
    else
        echo "[!] 未找到 .env 文件，请手动创建并填入 DEEPSEEK_API_KEY 等配置。"
    fi
    echo "    编辑 .env 后重新运行此脚本。"
    exit 1
fi

# --- 4. 数据库迁移 -----------------------------------------------------
echo "[3/5] 运行数据库迁移..."
cd src
python -c "from compoundeye_server.main import create_app; create_app()" 2>&1 | head -5
cd ..

# --- 5. 启动服务 -------------------------------------------------------
echo "[4/5] 启动 FastAPI 服务..."
echo ""
echo "========================================"
echo " 服务启动中..."
echo " 访问地址: http://$(hostname -I 2>/dev/null | awk '{print $1}' || echo 'localhost'):8000"
echo " 默认管理员: root / 123"
echo "========================================"
echo ""

# 如果传了 --daemon 参数，后台运行并写 pid
if [ "${1:-}" = "--daemon" ]; then
    PID_FILE="$SCRIPT_DIR/server.pid"
    LOG_FILE="$SCRIPT_DIR/server.log"
    nohup uvicorn compoundeye_server.main:app \
        --host 0.0.0.0 \
        --port 8000 \
        --app-dir src \
        >> "$LOG_FILE" 2>&1 &
    echo $! > "$PID_FILE"
    echo "已后台启动，PID: $(cat $PID_FILE)"
    echo "日志: $LOG_FILE"
    echo "停止: kill $(cat $PID_FILE)"
else
    uvicorn compoundeye_server.main:app \
        --host 0.0.0.0 \
        --port 8000 \
        --app-dir src
fi
