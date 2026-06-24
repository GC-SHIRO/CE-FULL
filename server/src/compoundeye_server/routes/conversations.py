# 修改时间：2026-06-03
# 代码说明：会话 CRUD 路由，含归属校验与按项目过滤，流式消息见 chat.py
"""本文件定义会话 CRUD 路由，流式消息处理见 `chat.py`。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from ..deps import get_current_user, get_db
from ..errors import not_found
from ..models import Conversation, Project, User
from ..schemas import (
    ConversationListResponse,
    ConversationWrapper,
    CreateConversationPayload,
    OkResponse,
    PatchConversationPayload,
    conversation_to_schema,
)

router = APIRouter(prefix="/api/conversations", tags=["conversations"])


def _get_owned(db: Session, user: User, conversation_id: str) -> Conversation:
    """按 id 获取会话并确认归属；非本人会话返回 404，避免暴露 ID 是否存在。"""
    convo = db.get(Conversation, conversation_id)
    if convo is None or convo.user_id != user.id:
        raise not_found()
    return convo


def _owned_project_or_404(db: Session, user: User, project_id: str | None) -> Project | None:
    if not project_id:
        return None
    project = db.get(Project, project_id)
    if project is None or project.user_id != user.id:
        raise not_found()
    return project


@router.get("", response_model=ConversationListResponse)
def list_conversations(
    project_id: str | None = Query(default=None, alias="projectId"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ConversationListResponse:
    query = db.query(Conversation).filter(Conversation.user_id == user.id)
    if project_id is not None:
        _owned_project_or_404(db, user, project_id)
        query = query.filter(Conversation.project_id == project_id)
    rows = query.order_by(Conversation.updated_at.desc()).all()
    return ConversationListResponse(items=[conversation_to_schema(c) for c in rows])


@router.post("", response_model=ConversationWrapper)
def create_conversation(
    payload: CreateConversationPayload,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ConversationWrapper:
    title = (payload.title or "").strip() or "新对话"
    project = _owned_project_or_404(db, user, payload.project_id)
    convo = Conversation(user_id=user.id, project_id=project.id if project else None, title=title)
    db.add(convo)
    db.commit()
    db.refresh(convo)
    return ConversationWrapper(conversation=conversation_to_schema(convo))


@router.get("/{conversation_id}", response_model=ConversationWrapper)
def get_conversation(
    conversation_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ConversationWrapper:
    convo = _get_owned(db, user, conversation_id)
    return ConversationWrapper(conversation=conversation_to_schema(convo))


@router.patch("/{conversation_id}", response_model=ConversationWrapper)
def patch_conversation(
    conversation_id: str,
    payload: PatchConversationPayload,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ConversationWrapper:
    convo = _get_owned(db, user, conversation_id)
    if payload.title is not None:
        new_title = payload.title.strip() or "新对话"
        convo.title = new_title
    if payload.archived is not None:
        convo.archived = payload.archived
    db.add(convo)
    db.commit()
    db.refresh(convo)
    return ConversationWrapper(conversation=conversation_to_schema(convo))


@router.delete("/{conversation_id}", response_model=OkResponse)
def delete_conversation(
    conversation_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OkResponse:
    convo = _get_owned(db, user, conversation_id)
    db.delete(convo)
    db.commit()
    return OkResponse(ok=True)


@router.delete("", response_model=OkResponse)
def delete_all(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OkResponse:
    db.query(Conversation).filter(Conversation.user_id == user.id).delete(
        synchronize_session=False
    )
    db.commit()
    return OkResponse(ok=True)
