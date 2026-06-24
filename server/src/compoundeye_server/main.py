# 修改时间：2026-06-03
# 代码说明：组装 FastAPI 应用，挂载路由、CORS、异常处理、迁移与启动钩子
"""本文件组装 FastAPI 应用、路由、中间件、异常处理器与启动钩子。"""

from __future__ import annotations

import logging

from dotenv import load_dotenv
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

# 在 settings 被缓存前加载 `.env`。
load_dotenv()

from .config import DEFAULT_SESSION_SECRET, get_settings  # noqa: E402
from .db import SessionLocal  # noqa: E402
from .errors import MSG_NOT_AUTHENTICATED  # noqa: E402
from .routes import attachments as attachment_routes  # noqa: E402
from .routes import auth as auth_routes  # noqa: E402
from .routes import case_searches as case_search_routes  # noqa: E402
from .routes import chat as chat_routes  # noqa: E402
from .routes import conversations as conversation_routes  # noqa: E402
from .routes import projects as project_routes  # noqa: E402
from .routes import users as user_routes  # noqa: E402
from .seed import seed_root_user  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger(__name__)


def _run_migrations() -> None:
    """启动时将数据库升级到最新迁移版本（替代 create_all 与手写 ALTER）。"""
    from alembic import command
    from alembic.config import Config

    ini_path = Path(__file__).resolve().parents[2] / "alembic.ini"
    cfg = Config(str(ini_path))
    command.upgrade(cfg, "head")


def _validate_production_security(settings) -> None:
    """生产环境启动前的安全校验：密钥不得为默认值或过短。"""
    if settings.app_env == "dev":
        return
    problems = []
    if settings.session_secret == DEFAULT_SESSION_SECRET:
        problems.append("SESSION_SECRET 仍为默认值")
    if len(settings.session_secret) < 32:
        problems.append("SESSION_SECRET 长度不足 32 字符")
    if settings.allow_all_cors:
        problems.append("ALLOW_ALL_CORS 不应在生产环境开启")
    if problems:
        raise RuntimeError(
            "生产环境启动被拒绝（APP_ENV=" + settings.app_env + "）："
            + "；".join(problems)
            + "。请在 .env 中修正后重启。"
        )


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title="CompoundEye Server", version="0.1.0")

    # --- CORS --------------------------------------------------------------
    # 由于该项目通过 HTTP Header (Authorization: Bearer) 使用 JWT 作为认证，
    # 前端不需要附带跨域 Cookie (credentials: "include")，
    # 因此直接放行所有 Origin 即可，大大简化配置，避免不同 IP 访问时失败。
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # --- 路由 ----------------------------------------------------------------
    @app.get("/health")
    def health():
        return {"status": "ok"}

    app.include_router(auth_routes.router)
    app.include_router(user_routes.router)
    app.include_router(project_routes.router)
    app.include_router(conversation_routes.router)
    app.include_router(attachment_routes.router)
    app.include_router(chat_routes.router)
    app.include_router(case_search_routes.router)

    # --- 静态文件：用于头像等用户上传资源 ----------------------------------------
    uploads_root = Path(settings.uploads_dir)
    if not uploads_root.is_absolute():
        uploads_root = Path.cwd() / uploads_root
    (uploads_root / "avatars").mkdir(parents=True, exist_ok=True)
    app.mount("/static", StaticFiles(directory=str(uploads_root)), name="static")

    # --- 前端静态文件托管（仅部署模式）------------------------------------------
    # 若配置了 frontend_dir 且目录存在，则将前端构建产物挂载为根路径。
    # 利用 catch-all 路由兜底，已注册的 API 路由优先匹配。
    _frontend_dir = settings.frontend_dir
    if _frontend_dir:
        _fpath = Path(_frontend_dir)
        if not _fpath.is_absolute():
            _fpath = Path.cwd() / _fpath
        if _fpath.is_dir():
            import mimetypes

            mimetypes.init()
            _index = _fpath / "index.html"

            @app.get("/{full_path:path}")
            async def _serve_frontend(full_path: str):
                fp = _fpath / full_path
                if fp.is_file():
                    mt, _ = mimetypes.guess_type(str(fp))
                    return FileResponse(fp, media_type=mt or "application/octet-stream")
                return FileResponse(_index)

            logger.info("Frontend static files served from %s", str(_fpath))

    # --- 异常处理 ------------------------------------------------------------
    # 将 HTTPException(detail={"error": "..."}) 转成 {"error": "..."} 响应体。
    @app.exception_handler(StarletteHTTPException)
    async def http_exc_handler(_req: Request, exc: StarletteHTTPException):
        detail = exc.detail
        if isinstance(detail, dict) and "error" in detail:
            return JSONResponse(status_code=exc.status_code, content=detail)
        if exc.status_code == 401 and isinstance(detail, str):
            return JSONResponse(status_code=401, content={"error": MSG_NOT_AUTHENTICATED})
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": detail if isinstance(detail, str) else "请求失败。"},
        )

    @app.exception_handler(RequestValidationError)
    async def validation_exc_handler(_req: Request, exc: RequestValidationError):
        # 返回通用消息；前端当前不展示字段级校验错误。
        return JSONResponse(status_code=400, content={"error": "请求格式不正确。"})

    # --- 启动 ----------------------------------------------------------------
    @app.on_event("startup")
    def on_startup():
        _validate_production_security(settings)
        _run_migrations()
        # dev 环境才注入默认 root 账号；生产环境绝不自动创建管理员。
        if settings.app_env == "dev":
            with SessionLocal() as db:
                seed_root_user(db)
        logger.info(
            "CompoundEye server ready on port %s (env=%s)", settings.port, settings.app_env
        )

    return app


app = create_app()
