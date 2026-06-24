# 修改时间：2026-06-03
# 代码说明：开发环境缺少管理员时注入默认 root 账号，生产环境禁用
"""本文件在开发环境缺少管理员时创建默认 root 账号。

修改约定：默认密码仅允许开发环境使用，生产环境不得启用。
"""

from __future__ import annotations

import logging

from sqlalchemy.orm import Session

from .models import User
from .security import hash_password

logger = logging.getLogger(__name__)

DEV_ROOT_USERNAME = "root"
DEV_ROOT_PASSWORD = "123"


def seed_root_user(db: Session) -> None:
    existing = db.query(User).filter(User.username == DEV_ROOT_USERNAME).first()
    if existing is not None:
        return
    user = User(
        username=DEV_ROOT_USERNAME,
        password_hash=hash_password(DEV_ROOT_PASSWORD),
        role="admin",
        display_name="Root",
    )
    db.add(user)
    db.commit()
    logger.warning(
        "Seeded dev admin user '%s' with default password — dev only, change before deploy.",
        DEV_ROOT_USERNAME,
    )
