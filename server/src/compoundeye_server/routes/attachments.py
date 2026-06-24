# 修改时间：2026-06-03
# 代码说明：会话附件上传路由，校验格式与大小、落盘后抽取文本并分块
"""附件上传路由。"""

from __future__ import annotations

import os
from pathlib import Path

from fastapi import APIRouter, Depends, File, UploadFile
from sqlalchemy.orm import Session

from ..agent.documents import chunk_text, extract_text
from ..config import get_settings
from ..deps import get_current_user, get_db
from ..errors import bad_request, not_found
from ..models import Attachment, Conversation, User
from ..schemas import AttachmentWrapper, attachment_to_schema

router = APIRouter(prefix="/api/conversations", tags=["attachments"])

ALLOWED_SUFFIXES = {".pdf", ".docx", ".txt", ".md", ".markdown", ".html", ".htm", ".csv", ".xlsx", ".xlsm"}
MAX_UPLOAD_BYTES = 30 * 1024 * 1024


def _owned_conversation(db: Session, user: User, conversation_id: str) -> Conversation:
    convo = db.get(Conversation, conversation_id)
    if convo is None or convo.user_id != user.id:
        raise not_found()
    return convo


def _safe_filename(name: str) -> str:
    base = Path(name or "attachment").name
    clean = "".join(ch if ch.isalnum() or ch in "._- ()[]" else "_" for ch in base)
    return clean[:180] or "attachment"


@router.post("/{conversation_id}/attachments", response_model=AttachmentWrapper)
async def upload_attachment(
    conversation_id: str,
    file: UploadFile = File(...),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AttachmentWrapper:
    _owned_conversation(db, user, conversation_id)
    filename = _safe_filename(file.filename or "attachment")
    suffix = Path(filename).suffix.lower()
    if suffix not in ALLOWED_SUFFIXES:
        raise bad_request("暂不支持该文件格式。")

    data = await file.read()
    if len(data) > MAX_UPLOAD_BYTES:
        raise bad_request("文件不能超过 30MB。")

    settings = get_settings()
    upload_root = Path(settings.uploads_dir)
    if not upload_root.is_absolute():
        upload_root = Path.cwd() / upload_root
    target_dir = upload_root / user.id / conversation_id
    target_dir.mkdir(parents=True, exist_ok=True)

    attachment = Attachment(
        user_id=user.id,
        conversation_id=conversation_id,
        filename=filename,
        content_type=file.content_type or "",
        path="",
        status="processing",
        meta={},
    )
    db.add(attachment)
    db.commit()
    db.refresh(attachment)

    target_path = target_dir / f"{attachment.id}{suffix}"
    target_path.write_bytes(data)
    attachment.path = os.fspath(target_path)

    try:
        text = extract_text(target_path, filename)
        chunks = chunk_text(text)
        attachment.status = "ready"
        attachment.meta = {
            "textLength": len(text),
            "chunkCount": len(chunks),
            "chunks": chunks,
        }
    except Exception as exc:
        attachment.status = "error"
        attachment.meta = {"error": str(exc) or "文档解析失败。"}

    db.add(attachment)
    db.commit()
    db.refresh(attachment)
    return AttachmentWrapper(attachment=attachment_to_schema(attachment))
