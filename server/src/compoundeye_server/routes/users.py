# 修改时间：2026-06-03
# 代码说明：用户资料路由，处理昵称更新与头像上传、删除
"""本文件定义用户资料路由。"""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, File, UploadFile
from sqlalchemy.orm import Session

from ..config import get_settings
from ..deps import get_current_user, get_db
from ..errors import MSG_DISPLAY_NAME_TOO_LONG, bad_request
from ..models import User
from ..schemas import (
    UpdateMePayload,
    UserSettingsModel,
    UserSettingsWrapper,
    UserWrapper,
    user_settings_to_schema,
    user_to_session,
)

router = APIRouter(prefix="/api/users", tags=["users"])

# 头像图片限制：仅常见 Web 友好格式，2MB 上限。
AVATAR_ALLOWED_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".gif"}
AVATAR_MAX_BYTES = 2 * 1024 * 1024


def _normalize_avatar_json(existing: dict | None) -> dict:
    """兼容旧记录的蛇形键，输出统一的 camelCase 结构。"""
    if not existing:
        return {}
    data = dict(existing)
    if "image_url" in data and "imageUrl" not in data:
        data["imageUrl"] = data.pop("image_url")
    return data


def _avatar_dir() -> Path:
    settings = get_settings()
    root = Path(settings.uploads_dir)
    if not root.is_absolute():
        root = Path.cwd() / root
    target = root / "avatars"
    target.mkdir(parents=True, exist_ok=True)
    return target


@router.patch("/me", response_model=UserWrapper, response_model_exclude_none=True)
def update_me(
    payload: UpdateMePayload,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> UserWrapper:
    if payload.display_name is not None:
        display = payload.display_name.strip()
        if len(display) > 24:
            raise bad_request(MSG_DISPLAY_NAME_TOO_LONG)
        # 空字符串表示清空字段，否则保存去除首尾空白后的值。
        user.display_name = display or None
    if payload.avatar is not None:
        # 保留可能由头像上传接口写入的 imageUrl 字段，避免编辑 emoji/color 时丢失图片。
        previous = _normalize_avatar_json(user.avatar_json)
        merged = {
            "emoji": payload.avatar.emoji,
            "color": payload.avatar.color,
        }
        image_url = payload.avatar.image_url if payload.avatar.image_url is not None else previous.get("imageUrl")
        if image_url:
            merged["imageUrl"] = image_url
        user.avatar_json = merged
    db.add(user)
    db.commit()
    db.refresh(user)
    return UserWrapper(user=user_to_session(user))


@router.get("/me/settings", response_model=UserSettingsWrapper)
def get_my_settings(
    user: User = Depends(get_current_user),
) -> UserSettingsWrapper:
    """读取当前用户的自定义模型/搜索配置；从未保存过则返回默认结构。"""
    return UserSettingsWrapper(settings=user_settings_to_schema(user))


@router.put("/me/settings", response_model=UserSettingsWrapper)
def update_my_settings(
    payload: UserSettingsModel,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> UserSettingsWrapper:
    """整体覆盖保存配置：以 camelCase 落库，便于前端与运行时解析器直接读取。"""
    user.settings_json = payload.model_dump(by_alias=True)
    db.add(user)
    db.commit()
    db.refresh(user)
    return UserSettingsWrapper(settings=user_settings_to_schema(user))


@router.post("/me/avatar", response_model=UserWrapper, response_model_exclude_none=True)
async def upload_avatar(
    file: UploadFile = File(...),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> UserWrapper:
    filename = file.filename or "avatar"
    suffix = Path(filename).suffix.lower()
    if suffix not in AVATAR_ALLOWED_SUFFIXES:
        raise bad_request("仅支持 PNG / JPG / WEBP / GIF 格式。")

    data = await file.read()
    if not data:
        raise bad_request("文件内容为空。")
    if len(data) > AVATAR_MAX_BYTES:
        raise bad_request("头像图片不能超过 2MB。")

    target_dir = _avatar_dir()
    # 清理同一用户的旧后缀残留，再写入以 user_id 命名的新文件，便于直接通过静态路径访问。
    for old in target_dir.glob(f"{user.id}.*"):
        try:
            old.unlink()
        except OSError:
            pass
    target_path = target_dir / f"{user.id}{suffix}"
    target_path.write_bytes(data)

    # 用 mtime 作为版本号破除浏览器缓存。
    version = int(target_path.stat().st_mtime)
    image_url = f"/static/avatars/{user.id}{suffix}?v={version}"

    avatar_json = _normalize_avatar_json(user.avatar_json)
    avatar_json["imageUrl"] = image_url
    avatar_json.setdefault("emoji", "🦊")
    avatar_json.setdefault("color", "#fde68a")
    user.avatar_json = avatar_json
    db.add(user)
    db.commit()
    db.refresh(user)
    return UserWrapper(user=user_to_session(user))


@router.delete("/me/avatar", response_model=UserWrapper, response_model_exclude_none=True)
def delete_avatar(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> UserWrapper:
    target_dir = _avatar_dir()
    for old in target_dir.glob(f"{user.id}.*"):
        try:
            old.unlink()
        except OSError:
            pass

    avatar_json = _normalize_avatar_json(user.avatar_json)
    avatar_json.pop("imageUrl", None)
    user.avatar_json = avatar_json or None
    db.add(user)
    db.commit()
    db.refresh(user)
    return UserWrapper(user=user_to_session(user))
