# 修改时间：2026-06-05
# 代码说明：案例寻找路由，发起造卡引擎并以 SSE 流式推送进度，落库 run+records，回写对话特殊消息
"""案例寻找路由。

POST /api/projects/:id/case-searches  发起一次案例寻找（SSE 流式）
GET  /api/case-searches/:id           查看某次寻找的卡片组
GET  /api/projects/:id/cases          按 run 分组、时间倒序列出（不去重）

复用现有 SSE 机制（sse.py）；造卡引擎只认 SearchSource 协议，这里注入 TavilySource。
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from ..agent.research import run_case_search_events
from ..agent.sources.tavily import TavilySource
from ..config import get_settings
from ..db import SessionLocal
from ..deps import get_current_user, get_db
from ..errors import not_found
from ..models import CaseRecord, CaseSearchRun, Conversation, Message, Project, User, _utcnow
from ..providers.runtime import resolve_runtime_config
from ..schemas import (
    CaseSearchRunListResponse,
    StartCaseSearchPayload,
    case_search_run_to_schema,
    message_to_schema,
)
from ..sse import SSE_HEADERS, format_event

logger = logging.getLogger(__name__)

router = APIRouter(tags=["case-searches"])


def _owned_project_or_404(db: Session, user: User, project_id: str) -> Project:
    project = db.get(Project, project_id)
    if project is None or project.user_id != user.id:
        raise not_found()
    return project


def _link_message(
    db: Session,
    user: User,
    project: Project,
    conversation_id: str | None,
    message_id: str | None,
) -> tuple[Conversation | None, str | None]:
    """校验对话与消息归属，返回可安全关联到 run 的对象与消息 ID。"""
    if not conversation_id:
        return None, None
    convo = db.get(Conversation, conversation_id)
    if convo is None or convo.user_id != user.id or convo.project_id != project.id:
        raise not_found()
    if not message_id:
        return convo, None
    msg = db.get(Message, message_id)
    if msg is None or msg.conversation_id != convo.id:
        raise not_found()
    return convo, msg.id


@router.post("/api/projects/{project_id}/case-searches")
async def start_case_search(
    project_id: str,
    payload: StartCaseSearchPayload,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    project = _owned_project_or_404(db, user, project_id)
    goal = (payload.goal or "").strip()
    convo, message_id = _link_message(db, user, project, payload.conversation_id, payload.message_id)
    user_msg: Message | None = None
    assistant_msg: Message | None = None
    if convo is not None and message_id is None:
        user_msg = Message(conversation_id=convo.id, role="user", content=goal, status="complete")
        assistant_msg = Message(
            conversation_id=convo.id,
            role="assistant",
            content="",
            status="streaming",
            meta={"caseSearch": {"status": "running", "steps": []}},
        )
        db.add_all([user_msg, assistant_msg])
        db.flush()
        message_id = assistant_msg.id

    # 先建 running 状态的 run，拿到 id 再开始流式造卡。
    run = CaseSearchRun(
        project_id=project.id,
        conversation_id=convo.id if convo is not None else None,
        message_id=message_id,
        query_json={"goal": goal, **(payload.query or {})},
        status="running",
        overview="",
    )
    db.add(run)
    db.commit()
    db.refresh(run)

    run_id = run.id
    project_context = _project_brief(project)
    # 请求作用域内解析用户自定义模型/搜索配置，纯数据，安全传入流式闭包。
    runtime = resolve_runtime_config(user.settings_json, get_settings())
    initial_events: list[str] = []
    if user_msg is not None and assistant_msg is not None:
        initial_events.append(format_event("message.created", {
            "userMessage": message_to_schema(user_msg).model_dump(by_alias=True),
            "assistantMessage": message_to_schema(assistant_msg).model_dump(by_alias=True),
        }))
    initial_events.append(format_event("case_search.created", {"id": run_id, "status": "running"}))

    async def event_stream() -> AsyncIterator[str]:
        for initial in initial_events:
            yield initial
        cards: list[dict] = []
        overview = ""
        had_error = False
        error_msg = ""
        source = TavilySource(api_key=runtime.tavily_key or None)
        try:
            async for ev in run_case_search_events(
                goal, source, project_context=project_context, provider=runtime.provider
            ):
                if await request.is_disconnected():
                    logger.info("Client disconnected during case search %s", run_id)
                    break
                if ev.type == "cards":
                    cards = ev.data.get("cards") or []
                    overview = ev.data.get("overview") or ""
                    yield format_event("case_search.cards", ev.data)
                elif ev.type == "error":
                    had_error = True
                    error_msg = ev.data.get("message") or "案例寻找失败。"
                    yield format_event("error", ev.data)
                else:  # step | source
                    yield format_event(f"case_search.{ev.type}", ev.data)
        except asyncio.CancelledError:
            logger.info("Case search cancelled %s", run_id)
            raise
        except Exception as exc:  # pragma: no cover
            had_error = True
            error_msg = str(exc) or "案例寻找失败。"
            logger.exception("Case search failed %s", run_id)
        finally:
            final = _persist_result(run_id, cards, overview, had_error)

        if final is not None:
            yield format_event("case_search.done", final)
        if had_error:
            yield format_event("error", {"code": "case_search_error", "message": error_msg})

    return StreamingResponse(event_stream(), media_type="text/event-stream", headers=SSE_HEADERS)


def _project_brief(project: Project) -> str:
    """把项目档案压成一段文字，带入相似度判断。"""
    profile = project.profile_json or {}

    def val(key: str) -> str:
        raw = profile.get(key)
        return raw.strip() if isinstance(raw, str) else ""

    lines = [
        f"项目名称：{project.name}",
        f"项目类型：{project.type or '未填写'}",
        f"所在地：{project.location or '未填写'}",
        f"当前阶段：{project.stage or '未填写'}",
        f"项目描述：{project.description or '未填写'}",
        f"资源条件：{val('resources') or '未填写'}",
        f"经营目标：{val('goals') or '未填写'}",
        f"主要限制：{val('limits') or '未填写'}",
    ]
    return "\n".join(lines)


def _persist_result(run_id: str, cards: list[dict], overview: str, had_error: bool) -> dict | None:
    """流式结束后用独立 session 落库：更新 run 状态、写入卡片、回写对话特殊消息。"""
    with SessionLocal() as db:
        run = db.get(CaseSearchRun, run_id)
        if run is None:
            return None
        run.status = "failed" if had_error else "completed"
        run.overview = overview or ""
        run.completed_at = _utcnow()
        saved: list[CaseRecord] = []
        if not had_error:
            for c in cards:
                rec = CaseRecord(
                    project_id=run.project_id,
                    case_search_run_id=run.id,
                    title=c.get("title") or "",
                    type=c.get("type") or "",
                    platform=c.get("platform") or "web",
                    url=c.get("url") or "",
                    region=c.get("region") or "",
                    summary=c.get("summary") or "",
                    scores_json=c.get("scores") or {},
                    similarities_json=c.get("similarities") or [],
                    references_json=c.get("references") or [],
                    risks_json=c.get("risks") or [],
                    metrics_json=c.get("metrics") or None,
                )
                db.add(rec)
                saved.append(rec)
        # 回写对话流里那条"案例寻找"特殊消息（若有）。
        if run.conversation_id and run.message_id:
            msg = db.get(Message, run.message_id)
            if msg is not None and msg.conversation_id == run.conversation_id:
                meta = dict(msg.meta or {})
                meta["caseSearch"] = {
                    "runId": run.id,
                    "status": run.status,
                    "cardCount": len(saved),
                    "overview": run.overview,
                }
                msg.meta = meta
                msg.status = "error" if had_error else "complete"
        db.commit()
        for rec in saved:
            db.refresh(rec)
        db.refresh(run)
        return case_search_run_to_schema(run, saved).model_dump(by_alias=True)


@router.get("/api/case-searches/{run_id}")
def get_case_search(
    run_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    run = db.get(CaseSearchRun, run_id)
    if run is None:
        raise not_found()
    # 通过项目归属校验所有权。
    project = db.get(Project, run.project_id)
    if project is None or project.user_id != user.id:
        raise not_found()
    return {"run": case_search_run_to_schema(run).model_dump(by_alias=True)}


@router.get("/api/projects/{project_id}/cases", response_model=CaseSearchRunListResponse)
def list_project_cases(
    project_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _owned_project_or_404(db, user, project_id)
    # 按 run 分组、时间倒序；不去重、不合并。
    runs = (
        db.query(CaseSearchRun)
        .filter(CaseSearchRun.project_id == project_id)
        .order_by(CaseSearchRun.created_at.desc())
        .all()
    )
    return CaseSearchRunListResponse(items=[case_search_run_to_schema(r) for r in runs])
