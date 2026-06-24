# 修改时间：2026-06-03
# 代码说明：流式聊天路由，把 Agent 输出包装为 SSE 并持久化用户与助手消息
"""本文件定义流式聊天路由。

对外边界：把 LangGraph 输出包装为 SSE，并持久化用户消息与助手消息。
修改约定：客户端断开时必须中止上游调用，并保存已经生成的部分内容。
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from ..agent.graph import run_chat_events
from ..config import get_settings
from ..db import SessionLocal
from ..deps import get_current_user, get_db
from ..errors import bad_request, not_found
from ..models import Attachment, Conversation, Message, Project, User
from ..providers.runtime import resolve_runtime_config
from ..schemas import (
    SendMessagePayload,
    conversation_to_schema,
    message_to_schema,
)
from ..sse import SSE_HEADERS, format_event

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/conversations", tags=["chat"])

# 第一条用户消息到达时可自动替换的默认标题。
_DEFAULT_TITLES = {"新对话", "New chat"}
_AUTO_TITLE_LIMIT = 42
_MSG_CONVERSATION_STREAMING = "当前对话已有回复正在生成，请稍后再试。"


def _maybe_rename_title(convo: Conversation, user_content: str) -> bool:
    if convo.title not in _DEFAULT_TITLES:
        return False
    trimmed = (user_content or "").strip()
    if not trimmed:
        return False
    convo.title = trimmed[:_AUTO_TITLE_LIMIT]
    return True


def _owned_or_404(db: Session, user: User, conversation_id: str) -> Conversation:
    convo = db.get(Conversation, conversation_id)
    if convo is None or convo.user_id != user.id:
        raise not_found()
    return convo


def _has_active_assistant_stream(db: Session, conversation_id: str) -> bool:
    return (
        db.query(Message.id)
        .filter(
            Message.conversation_id == conversation_id,
            Message.role == "assistant",
            Message.status == "streaming",
        )
        .first()
        is not None
    )


def _history_for_agent(messages: list[Message], assistant_msg_id: str) -> list[dict[str, str]]:
    history = []
    for msg in messages:
        content = msg.content or ""
        if msg.id == assistant_msg_id:
            continue
        if msg.role == "assistant" and (msg.status == "streaming" or not content.strip()):
            continue
        history.append({"role": msg.role, "content": content})
    return history


def _load_attachments(db: Session, user: User, conversation_id: str, ids: list[str]) -> list[dict]:
    if not ids:
        return []
    rows = (
        db.query(Attachment)
        .filter(
            Attachment.user_id == user.id,
            Attachment.conversation_id == conversation_id,
            Attachment.id.in_(ids),
        )
        .all()
    )
    by_id = {row.id: row for row in rows}
    out: list[dict] = []
    for attachment_id in ids:
        row = by_id.get(attachment_id)
        if row is None or row.status != "ready":
            continue
        meta = row.meta or {}
        out.append({
            "id": row.id,
            "filename": row.filename,
            "chunks": meta.get("chunks", []),
        })
    return out


def _project_context(project: Project | None) -> str | None:
    if project is None:
        return None
    profile = project.profile_json or {}

    def value(key: str) -> str:
        raw = profile.get(key)
        return raw.strip() if isinstance(raw, str) else ""

    lines = [
        "当前对话绑定了一个文旅项目。回答时优先结合项目档案，但不要机械复述档案；当用户问题与项目无关时，可以简短说明并正常回答。",
        f"项目名称：{project.name}",
        f"项目类型：{project.type or '未填写'}",
        f"所在地：{project.location or '未填写'}",
        f"当前阶段：{project.stage or '未填写'}",
        f"项目描述：{project.description or '未填写'}",
        f"运营主体：{value('owner') or '未填写'}",
        f"联系人：{value('contact') or '未填写'}",
        f"资源条件：{value('resources') or '未填写'}",
        f"经营目标：{value('goals') or '未填写'}",
        f"主要限制：{value('limits') or '未填写'}",
    ]
    return "\n".join(lines)


@router.post("/{conversation_id}/messages/stream")
async def stream_message(
    conversation_id: str,
    payload: SendMessagePayload,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    # --- 流式输出前校验与初始化，使用请求作用域 session ----------------------
    convo = _owned_or_404(db, user, conversation_id)
    if _has_active_assistant_stream(db, convo.id):
        raise bad_request(_MSG_CONVERSATION_STREAMING)
    project = db.get(Project, convo.project_id) if convo.project_id else None
    if project is not None and project.user_id != user.id:
        project = None
    context_parts = []
    project_context = _project_context(project)
    if project_context:
        context_parts.append(project_context)
    if payload.web_search_enabled:
        context_parts.append("本轮用户已开启网络搜索。需要判断事实、政策、案例、时效信息或外部资料时，优先使用可用的搜索/网页读取工具，并在回答中自然说明来源依据。")
    prompt_context = "\n\n".join(context_parts) or None
    user_text = (payload.content or "").strip()
    title_changed = _maybe_rename_title(convo, user_text)
    attachment_ids = payload.attachment_ids[:12]
    attachments = _load_attachments(db, user, conversation_id, attachment_ids)

    user_msg = Message(
        conversation_id=convo.id,
        role="user",
        content=user_text,
        status="complete",
    )
    assistant_msg = Message(
        conversation_id=convo.id,
        role="assistant",
        content="",
        status="streaming",
    )
    db.add_all([user_msg, assistant_msg])
    db.commit()
    db.refresh(user_msg)
    db.refresh(assistant_msg)
    db.refresh(convo)

    # 交给流式任务前先快照历史消息；传给 Agent 的是普通 dict，不依赖数据库 session。
    history = _history_for_agent(convo.messages, assistant_msg.id)
    # 在请求作用域内解析用户自定义模型/搜索配置，结果为纯数据，可安全传入流式闭包。
    runtime = resolve_runtime_config(user.settings_json, get_settings())

    initial_events: list[str] = []
    if title_changed:
        initial_events.append(
            format_event("conversation.updated", {
                "conversation": conversation_to_schema(convo).model_dump(by_alias=True),
            })
        )
    initial_events.append(
        format_event("message.created", {
            "userMessage": message_to_schema(user_msg).model_dump(by_alias=True),
            "assistantMessage": message_to_schema(assistant_msg).model_dump(by_alias=True),
        })
    )

    assistant_msg_id = assistant_msg.id
    convo_id = convo.id

    async def event_stream() -> AsyncIterator[str]:
        """SSE 生成器；使用独立 DB session，避免依赖请求作用域 session 的关闭时机。"""
        accumulated = ""
        had_error = False
        was_interrupted = False
        was_cancelled = False
        was_disconnected = False
        error_payload: dict | None = None
        trace: dict = {
            "steps": [],
            "toolCalls": [],
            "sources": [],
            "attachments": [
                {"id": item["id"], "filename": item["filename"]}
                for item in attachments
            ],
        }

        for chunk in initial_events:
            yield chunk

        try:
            async for agent_event in run_chat_events(
                history,
                attachments=attachments,
                project_context=prompt_context,
                runtime=runtime,
            ):
                if await request.is_disconnected():
                    # 客户端已取消：跳出循环，并在 finally 中保存部分内容。
                    logger.info("Client disconnected mid-stream for convo %s", convo_id)
                    was_interrupted = True
                    was_disconnected = True
                    break
                if agent_event.type == "token":
                    token = agent_event.data.get("text", "")
                    accumulated += token
                    yield format_event("token", {"text": token})
                elif agent_event.type == "step":
                    trace["steps"].append(agent_event.data)
                    yield format_event("agent.step", agent_event.data)
                elif agent_event.type == "tool_call":
                    trace["toolCalls"].append({
                        "name": agent_event.data.get("name"),
                        "args": agent_event.data.get("args") or {},
                        "status": "running",
                    })
                    yield format_event("tool.call", agent_event.data)
                elif agent_event.type == "tool_result":
                    for call in reversed(trace["toolCalls"]):
                        if call.get("name") == agent_event.data.get("name") and call.get("status") == "running":
                            call["status"] = "complete"
                            call["result"] = agent_event.data.get("result")
                            break
                    yield format_event("tool.result", agent_event.data)
                elif agent_event.type == "source":
                    trace["sources"].append(agent_event.data)
                    yield format_event("source", agent_event.data)
        except asyncio.CancelledError:
            # 取消请求按断连处理：保留已经拿到的内容。
            logger.info("Stream cancelled for convo %s", convo_id)
            was_interrupted = True
            was_cancelled = True
            raise
        except Exception as exc:  # pragma: no cover — surface upstream errors
            had_error = True
            error_payload = {
                "code": "stream_error",
                "message": str(exc) or "上游模型调用失败。",
            }
            logger.exception("Stream failed for convo %s", convo_id)
        finally:
            # 使用新的 session 保存助手最终状态；依赖注入的 session 可能已经关闭。
            final_status = "error" if had_error or was_interrupted else "complete"
            if was_interrupted:
                trace["cancelled"] = was_cancelled
                trace["disconnected"] = was_disconnected
            with SessionLocal() as final_db:
                msg = final_db.get(Message, assistant_msg_id)
                if msg is not None:
                    msg.content = accumulated
                    msg.status = final_status
                    msg.meta = trace
                    # 更新会话时间，便于列表视图重新排序。
                    parent = final_db.get(Conversation, convo_id)
                    if parent is not None:
                        from ..models import _utcnow
                        parent.updated_at = _utcnow()
                    final_db.commit()
                    final_db.refresh(msg)
                    final_message = message_to_schema(msg).model_dump(by_alias=True)
                else:
                    final_message = None

        if had_error:
            if error_payload is None:
                error_payload = {"code": "stream_error", "message": "未知错误。"}
            # 尽力把助手最终状态同步给客户端。
            if final_message is not None:
                yield format_event("done", {"assistantMessage": final_message})
            yield format_event("error", error_payload)
            return

        if final_message is not None:
            yield format_event("done", {"assistantMessage": final_message})

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers=SSE_HEADERS,
    )
