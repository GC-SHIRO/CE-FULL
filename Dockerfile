# ============================================================================
# CompoundEye 演示用 Docker 镜像
# 
# 多阶段构建：
#   阶段1 (node)  → 构建前端 Web 静态文件
#   阶段2 (python) → 安装后端依赖，合并前端产物，启动 FastAPI
#
# 构建：docker build -t compoundeye .
# 运行：见 docker-compose.yml
# ============================================================================

# --- 阶段 1：构建前端 --------------------------------------------------------
FROM node:22-slim AS frontend-builder

WORKDIR /app/frontend

# 安装前端依赖（先拷 package.json 利用 Docker 缓存层）
COPY CompoundEye/package.json CompoundEye/package-lock.json* ./
RUN npm install

# 拷入前端源码并构建
COPY CompoundEye/ ./
ENV EXPO_PUBLIC_API_BASE_URL=""
RUN npx expo export --platform web

# --- 阶段 2：运行后端 --------------------------------------------------------
FROM python:3.12-slim AS runtime

# 系统依赖（SQLite 等）
RUN apt-get update && apt-get install -y --no-install-recommends \
    libsqlite3-0 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Python 依赖
COPY server/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# 后端源码
COPY server/src/ ./src/
COPY server/alembic.ini ./alembic.ini
COPY server/alembic/ ./alembic/

# 从阶段 1 拿前端产物
COPY --from=frontend-builder /app/frontend/dist ./frontend-dist

# 运行时数据（.env 和 dev.db 由 volume 挂载，这里只放默认的空占位）
RUN mkdir -p uploads/avatars

EXPOSE 8000

CMD ["uvicorn", "compoundeye_server.main:app", \
     "--host", "0.0.0.0", \
     "--port", "8000", \
     "--app-dir", "src"]
