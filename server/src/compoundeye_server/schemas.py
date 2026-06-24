# 修改时间：2026-06-03
# 代码说明：Pydantic 请求/响应模型及 ORM 行到 camelCase schema 的转换函数
"""本文件定义 Pydantic 请求与响应模型。

对外边界：字段形状与前端 TypeScript 类型保持一致，必要时通过 alias 输出 camelCase。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, model_serializer


# --- 共享辅助 ----------------------------------------------------------------


class CamelModel(BaseModel):
    """默认按字段别名（camelCase）序列化的基础模型。"""

    model_config = ConfigDict(populate_by_name=True)


# --- 认证 --------------------------------------------------------------------


class UserAvatar(CamelModel):
    emoji: str
    color: str
    # 当用户上传图片头像时填充。客户端优先渲染图片，缺省则回退到 emoji + color。
    image_url: Optional[str] = Field(default=None, alias="imageUrl")

    model_config = ConfigDict(populate_by_name=True, serialize_by_alias=True)

    @model_serializer(mode="wrap")
    def _serialize(self, handler):
        data = handler(self)
        if not data.get("imageUrl"):
            data.pop("imageUrl", None)
        return data


class SessionUser(CamelModel):
    username: str
    role: Literal["admin", "user"]
    display_name: Optional[str] = Field(default=None, alias="displayName")
    avatar: Optional[UserAvatar] = None

    model_config = ConfigDict(populate_by_name=True, serialize_by_alias=True)

    @model_serializer(mode="wrap")
    def _serialize(self, handler):
        # 约定：displayName / avatar 为空时省略字段，而不是输出 null。
        data = handler(self)
        if not data.get("displayName"):
            data.pop("displayName", None)
        if data.get("avatar") is None:
            data.pop("avatar", None)
        return data


class AuthCredentials(BaseModel):
    username: str
    password: str


class AuthResponse(BaseModel):
    user: SessionUser
    token: str


class MeResponse(BaseModel):
    user: Optional[SessionUser] = None


class UpdateMePayload(CamelModel):
    display_name: Optional[str] = Field(default=None, alias="displayName")
    avatar: Optional[UserAvatar] = None


class UserWrapper(BaseModel):
    user: SessionUser


# --- 用户自定义模型/搜索配置 ---------------------------------------------------


class CustomProviderConfig(CamelModel):
    """用户自填的 OpenAI 兼容模型配置。"""

    api_key: str = Field(default="", alias="apiKey")
    base_url: str = Field(default="", alias="baseUrl")
    model: str = ""

    model_config = ConfigDict(populate_by_name=True, serialize_by_alias=True)


class SearchKeysConfig(CamelModel):
    """用户自填的搜索服务 Key。"""

    tavily: str = ""
    serpapi: str = ""
    brave: str = ""

    model_config = ConfigDict(populate_by_name=True, serialize_by_alias=True)


class UserSettingsModel(CamelModel):
    """落库到 `users.settings_json` 的完整结构（既是请求体也是响应体）。"""

    provider_mode: Literal["default", "custom"] = Field(default="default", alias="providerMode")
    custom_provider: CustomProviderConfig = Field(
        default_factory=CustomProviderConfig, alias="customProvider"
    )
    search_keys: SearchKeysConfig = Field(default_factory=SearchKeysConfig, alias="searchKeys")

    model_config = ConfigDict(populate_by_name=True, serialize_by_alias=True)


class UserSettingsWrapper(BaseModel):
    settings: UserSettingsModel


def user_settings_to_schema(u) -> UserSettingsModel:
    """从 ORM User.settings_json 还原配置；空记录回退到默认（default 模式 + 空字段）。"""
    data = u.settings_json or {}
    try:
        return UserSettingsModel.model_validate(data)
    except Exception:
        return UserSettingsModel()


# --- 项目 --------------------------------------------------------------------


class ProjectModel(CamelModel):
    id: str
    name: str
    type: str
    location: str
    stage: str
    description: str
    profile: dict[str, Any] = Field(default_factory=dict, alias="profile")
    created_at: str = Field(alias="createdAt")
    updated_at: str = Field(alias="updatedAt")

    model_config = ConfigDict(populate_by_name=True, serialize_by_alias=True)


class ProjectListResponse(BaseModel):
    items: list[ProjectModel]


class ProjectWrapper(BaseModel):
    project: ProjectModel


class CreateProjectPayload(CamelModel):
    name: str
    type: str = ""
    location: str = ""
    stage: str = ""
    description: str = ""
    profile: dict[str, Any] = Field(default_factory=dict)


class PatchProjectPayload(CamelModel):
    name: Optional[str] = None
    type: Optional[str] = None
    location: Optional[str] = None
    stage: Optional[str] = None
    description: Optional[str] = None
    profile: Optional[dict[str, Any]] = None


# --- 对话 / 会话 --------------------------------------------------------------


MessageRole = Literal["user", "assistant", "system"]
MessageStatus = Literal["complete", "streaming", "error"]


class ChatMessageModel(CamelModel):
    id: str
    role: MessageRole
    content: str
    created_at: str = Field(alias="createdAt")
    status: MessageStatus
    meta: Optional[dict[str, Any]] = None

    model_config = ConfigDict(populate_by_name=True, serialize_by_alias=True)


class ConversationModel(CamelModel):
    id: str
    project_id: Optional[str] = Field(default=None, alias="projectId")
    title: str
    messages: list[ChatMessageModel]
    created_at: str = Field(alias="createdAt")
    updated_at: str = Field(alias="updatedAt")

    model_config = ConfigDict(populate_by_name=True, serialize_by_alias=True)


class ConversationListResponse(BaseModel):
    items: list[ConversationModel]


class ConversationWrapper(BaseModel):
    conversation: ConversationModel


class CreateConversationPayload(CamelModel):
    title: Optional[str] = None
    project_id: Optional[str] = Field(default=None, alias="projectId")


class PatchConversationPayload(BaseModel):
    title: Optional[str] = None
    archived: Optional[bool] = None


class SendMessagePayload(BaseModel):
    content: str
    attachment_ids: list[str] = Field(default_factory=list, alias="attachmentIds")
    web_search_enabled: bool = Field(default=False, alias="webSearchEnabled")

    model_config = ConfigDict(populate_by_name=True)


class AttachmentModel(CamelModel):
    id: str
    filename: str
    content_type: str = Field(alias="contentType")
    status: str
    created_at: str = Field(alias="createdAt")

    model_config = ConfigDict(populate_by_name=True, serialize_by_alias=True)


class AttachmentWrapper(BaseModel):
    attachment: AttachmentModel


class OkResponse(BaseModel):
    ok: bool = True


# --- 从 ORM 行构造响应模型 ----------------------------------------------------


def _iso(dt: datetime) -> str:
    # SQLAlchemy 返回无时区 UTC 时间；输出时补上 UTC 标记。
    if dt.tzinfo is None:
        return dt.isoformat() + "Z"
    return dt.isoformat()


def message_to_schema(m) -> ChatMessageModel:
    return ChatMessageModel(
        id=m.id,
        role=m.role,
        content=m.content or "",
        createdAt=_iso(m.created_at),
        status=m.status,
        meta=m.meta or None,
    )


def conversation_to_schema(c) -> ConversationModel:
    return ConversationModel(
        id=c.id,
        projectId=c.project_id,
        title=c.title,
        messages=[message_to_schema(m) for m in c.messages],
        createdAt=_iso(c.created_at),
        updatedAt=_iso(c.updated_at),
    )


def project_to_schema(p) -> ProjectModel:
    return ProjectModel(
        id=p.id,
        name=p.name,
        type=p.type or "",
        location=p.location or "",
        stage=p.stage or "",
        description=p.description or "",
        profile=p.profile_json or {},
        createdAt=_iso(p.created_at),
        updatedAt=_iso(p.updated_at),
    )


def user_to_session(u) -> SessionUser:
    avatar = None
    if u.avatar_json:
        try:
            data = dict(u.avatar_json)
            # 兼容旧记录可能使用的 image_url 蛇形键。
            if "image_url" in data and "imageUrl" not in data:
                data["imageUrl"] = data.pop("image_url")
            avatar = UserAvatar(**data)
        except Exception:
            avatar = None
    return SessionUser(
        username=u.username,
        role=u.role,  # type: ignore[arg-type]
        displayName=u.display_name or None,
        avatar=avatar,
    )


def attachment_to_schema(a) -> AttachmentModel:
    return AttachmentModel(
        id=a.id,
        filename=a.filename,
        contentType=a.content_type,
        status=a.status,
        createdAt=_iso(a.created_at),
    )


# --- 案例库 ------------------------------------------------------------------


class StartCaseSearchPayload(CamelModel):
    """发起一次案例寻找。goal 必填；其余进入 query_json 作为寻找配置。"""

    goal: str
    conversation_id: Optional[str] = Field(default=None, alias="conversationId")
    message_id: Optional[str] = Field(default=None, alias="messageId")
    query: dict[str, Any] = Field(default_factory=dict)

    model_config = ConfigDict(populate_by_name=True)


class CaseRecordModel(CamelModel):
    id: str
    project_id: str = Field(alias="projectId")
    case_search_run_id: str = Field(alias="caseSearchRunId")
    title: str
    type: str
    platform: str
    url: str
    region: str
    summary: str
    scores: dict[str, Any] = Field(default_factory=dict)
    similarities: list[str] = Field(default_factory=list)
    references: list[str] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)
    metrics: Optional[dict[str, Any]] = None
    created_at: str = Field(alias="createdAt")

    model_config = ConfigDict(populate_by_name=True, serialize_by_alias=True)


class CaseSearchRunModel(CamelModel):
    id: str
    project_id: str = Field(alias="projectId")
    conversation_id: Optional[str] = Field(default=None, alias="conversationId")
    message_id: Optional[str] = Field(default=None, alias="messageId")
    query: dict[str, Any] = Field(default_factory=dict)
    status: str
    overview: str
    cards: list[CaseRecordModel] = Field(default_factory=list)
    created_at: str = Field(alias="createdAt")
    completed_at: Optional[str] = Field(default=None, alias="completedAt")

    model_config = ConfigDict(populate_by_name=True, serialize_by_alias=True)


class CaseSearchRunListResponse(BaseModel):
    items: list[CaseSearchRunModel]


def case_record_to_schema(r) -> CaseRecordModel:
    return CaseRecordModel(
        id=r.id,
        projectId=r.project_id,
        caseSearchRunId=r.case_search_run_id,
        title=r.title or "",
        type=r.type or "",
        platform=r.platform or "web",
        url=r.url or "",
        region=r.region or "",
        summary=r.summary or "",
        scores=r.scores_json or {},
        similarities=r.similarities_json or [],
        references=r.references_json or [],
        risks=r.risks_json or [],
        metrics=r.metrics_json or None,
        createdAt=_iso(r.created_at),
    )


def case_search_run_to_schema(run, records=None) -> CaseSearchRunModel:
    rows = records if records is not None else run.records
    return CaseSearchRunModel(
        id=run.id,
        projectId=run.project_id,
        conversationId=run.conversation_id,
        messageId=run.message_id,
        query=run.query_json or {},
        status=run.status,
        overview=run.overview or "",
        cards=[case_record_to_schema(r) for r in rows],
        createdAt=_iso(run.created_at),
        completedAt=_iso(run.completed_at) if run.completed_at else None,
    )
