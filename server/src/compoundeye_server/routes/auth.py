# 修改时间：2026-06-03
# 代码说明：认证路由，处理注册、登录、登出与当前用户查询及凭据校验
"""本文件定义认证路由：注册、登录、登出与当前用户查询。"""

from __future__ import annotations

import re
from typing import Optional

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from ..deps import get_current_user, get_db, get_optional_user
from ..errors import (
    MSG_MISSING_CREDENTIALS,
    MSG_PASSWORD_TOO_SHORT,
    MSG_USERNAME_INVALID,
    MSG_USERNAME_TAKEN,
    MSG_USER_NOT_FOUND,
    MSG_WRONG_PASSWORD,
    bad_request,
)
from ..models import User
from ..schemas import (
    AuthCredentials,
    AuthResponse,
    MeResponse,
    OkResponse,
    user_to_session,
)
from ..security import create_token, hash_password, verify_password

router = APIRouter(prefix="/api/auth", tags=["auth"])

_USERNAME_RE = re.compile(r"^[a-zA-Z0-9_]{2,24}$")


def _validate_credentials(payload: AuthCredentials) -> tuple[str, str]:
    username = (payload.username or "").strip()
    password = payload.password or ""
    if not username or not password:
        raise bad_request(MSG_MISSING_CREDENTIALS)
    if not _USERNAME_RE.match(username):
        raise bad_request(MSG_USERNAME_INVALID)
    if len(password) < 3:
        raise bad_request(MSG_PASSWORD_TOO_SHORT)
    return username, password


@router.post("/register", response_model=AuthResponse, response_model_exclude_none=True)
def register(payload: AuthCredentials, db: Session = Depends(get_db)) -> AuthResponse:
    username, password = _validate_credentials(payload)
    existing = db.query(User).filter(User.username == username).first()
    if existing is not None:
        raise bad_request(MSG_USERNAME_TAKEN)
    user = User(
        username=username,
        password_hash=hash_password(password),
        role="user",
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    token = create_token(user.id, user.username, user.role)
    return AuthResponse(user=user_to_session(user), token=token)


@router.post("/login", response_model=AuthResponse, response_model_exclude_none=True)
def login(payload: AuthCredentials, db: Session = Depends(get_db)) -> AuthResponse:
    username, password = _validate_credentials(payload)
    user = db.query(User).filter(User.username == username).first()
    if user is None:
        raise bad_request(MSG_USER_NOT_FOUND)
    if not verify_password(password, user.password_hash):
        raise bad_request(MSG_WRONG_PASSWORD)
    token = create_token(user.id, user.username, user.role)
    return AuthResponse(user=user_to_session(user), token=token)


@router.post("/logout", response_model=OkResponse)
def logout(_user: User = Depends(get_current_user)) -> OkResponse:
    # JWT 是无状态的；登出由客户端丢弃 token，服务端只确认请求。
    return OkResponse(ok=True)


@router.get("/me")
def me(user: Optional[User] = Depends(get_optional_user)):
    # 始终返回 `user` 键；内部空字段由响应模型剔除。
    if user is None:
        return JSONResponse({"user": None})
    session = user_to_session(user)
    return JSONResponse({"user": session.model_dump(by_alias=True, exclude_none=True)})
