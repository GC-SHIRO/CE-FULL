# 修改时间：2026-06-03
# 代码说明：定义 SQLAlchemy 引擎、会话工厂、声明式基类与请求级会话依赖
"""本文件定义 SQLAlchemy 引擎、会话工厂与声明式基类。"""

from __future__ import annotations

from collections.abc import Generator

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .config import get_settings

_settings = get_settings()

# SQLite 需要 `check_same_thread=False`，因为 FastAPI 可能跨请求线程共享连接。
# Postgres 不需要该参数，因此只在 sqlite URL 下启用。
_connect_args: dict = {}
if _settings.database_url.startswith("sqlite"):
    _connect_args["check_same_thread"] = False

engine = create_engine(
    _settings.database_url,
    connect_args=_connect_args,
    future=True,
)

SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False, future=True)


class Base(DeclarativeBase):
    pass


def get_db() -> Generator[Session, None, None]:
    """FastAPI 依赖：产出一个 Session，并确保请求结束后关闭。"""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
