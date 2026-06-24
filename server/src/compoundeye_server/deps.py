# 修改时间：2026-06-03
# 代码说明：FastAPI 依赖，提供强制/可选鉴权与请求级数据库会话注入
"""本文件定义认证与数据库会话相关的 FastAPI 依赖。

对外边界：`get_current_user` 强制鉴权，`get_optional_user` 允许匿名，`get_db` 提供请求级 session。
"""

from __future__ import annotations

from typing import Optional

from fastapi import Depends, Header
from sqlalchemy.orm import Session

from .db import get_db
from .errors import unauthorized
from .models import User
from .security import decode_token

__all__ = ["get_db", "get_current_user", "get_optional_user"]


def _extract_bearer(authorization: Optional[str]) -> Optional[str]:
    if not authorization:
        return None
    parts = authorization.split(" ", 1)
    if len(parts) != 2 or parts[0].lower() != "bearer":
        return None
    return parts[1].strip() or None


def get_optional_user(
    authorization: Optional[str] = Header(default=None),
    db: Session = Depends(get_db),
) -> Optional[User]:
    token = _extract_bearer(authorization)
    if not token:
        return None
    payload = decode_token(token)
    if not payload:
        return None
    user_id = payload.get("sub")
    if not user_id:
        return None
    return db.get(User, user_id)


def get_current_user(
    user: Optional[User] = Depends(get_optional_user),
) -> User:
    if user is None:
        raise unauthorized()
    return user
