# CompoundEye 服务器部署指南

## 架构

```
用户浏览器
    │
    ▼
┌─────────────────────────────────┐
│  服务器 :8000                    │
│  ┌───────────────────────────┐  │
│  │  FastAPI (Python)         │  │
│  │  ├── /health              │  │
│  │  ├── /api/auth/*          │  │
│  │  ├── /api/chat/*          │  │
│  │  ├── ...                  │  │
│  │  ├── /static/*  (上传)    │  │
│  │  └── /* → frontend-dist/  │  │  ← 前端静态文件兜底
│  └───────────────────────────┘  │
│  SQLite: dev.db                 │
└─────────────────────────────────┘
```

前端 Web 构建产物由 FastAPI 直接托管，前端 API 请求走同源相对路径，无需跨域。

---

## 方式一：Docker 部署（推荐，服务器只需装 Docker）

### 前提

服务器只需安装 Docker（含 Compose 插件）。无需 Python、Node.js。

### 1. 准备文件

把以下文件传到服务器同一个目录下（比如 `~/compoundeye/`）：

| 文件 | 说明 |
|---|---|
| `Dockerfile` | 多阶段构建（Node 编译前端 + Python 运行后端） |
| `docker-compose.yml` | 一键编排 |
| `server/.env` | 你的配置（含 API Key） |
| `server/dev.db` | 你的本地数据库（含 root 账号和聊天记录） |
| `server/src/` | 后端源码 |
| `server/requirements.txt` | Python 依赖 |
| `server/alembic.ini` + `server/alembic/` | 数据库迁移 |
| `CompoundEye/` | 前端源码（Docker 内会自动安装依赖并构建） |

### 2. 配置 .env

```bash
# server/.env
PORT=8000
APP_ENV=prod                          # 生产模式，关闭 dev 种子账号
DATABASE_URL=sqlite:///./dev.db
SESSION_SECRET=替换为随机长字符串      # ← 生产必须改
DEEPSEEK_API_KEY=sk-xxx
DEEPSEEK_BASE_URL=https://api.deepseek.com/v1
DEEPSEEK_MODEL=deepseek-v4-flash
ALLOW_ALL_CORS=0
TAVILY_API_KEY=tvly-xxx
...
```

### 3. 启动

```bash
# 在项目根目录（docker-compose.yml 所在目录）
docker compose up -d --build
```

访问 `http://你的服务器IP:8000`，默认管理员 `root / 123`。

### 常用命令

```bash
docker compose logs -f        # 查看日志
docker compose restart        # 重启
docker compose down           # 停止
docker compose up -d --build  # 重新构建并启动
```

---

## 方式二：裸机部署（服务器需 Python 3.11+）

### 前提

- Python 3.11+
- pip

### 1. 上传代码

将整个 `server/` 目录传到服务器（或 git clone），确保包含：

- `src/` — 源代码
- `requirements.txt`
- `deploy.sh`
- `.env` — 你的配置（含 API Key）
- `dev.db` — 你的本地数据库（含 root 账号和聊天记录）
- `frontend-dist/` — 前端构建产物（见下方构建步骤）

### 2. 配置 .env

在 Docker 配置基础上加一行：

```bash
FRONTEND_DIR=frontend-dist            # ← 裸机部署必须加这行
```

### 3. 一键部署

```bash
cd server
bash deploy.sh          # 前台运行，Ctrl+C 停止
bash deploy.sh --daemon # 后台运行
```

### 构建前端（本地执行）

每次改完前端代码后：

```bash
bash scripts/build-and-deploy.sh                    # 仅构建
bash scripts/build-and-deploy.sh root@你的服务器IP   # 构建 + rsync 推送
```

### 手动操作

```bash
kill $(cat server/server.pid)       # 停止
tail -f server/server.log           # 日志
kill $(cat server/server.pid) && bash server/deploy.sh --daemon  # 重启
```

---

## 安全提醒

- `.env` 中的 API Key 绝不能提交到 git
- 生产环境 `SESSION_SECRET` 必须改为随机长字符串
- 建议服务器配置防火墙只开放 8000 端口
- 如需 HTTPS，建议在前面套一层 nginx 反向代理
