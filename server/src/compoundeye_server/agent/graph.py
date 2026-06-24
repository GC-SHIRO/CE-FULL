# 修改时间：2026-06-03
# 代码说明：Agent 流式核心，编排 DeepSeek 工具调用（搜索/网页/文档）并产出事件流
"""Agent 流式入口：DeepSeek tool calling + 可解释工具轨迹。"""

from __future__ import annotations

import json
import re
from collections.abc import AsyncIterator, Iterable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import httpx
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage

from ..config import get_settings
from ..providers.deepseek import make_chat_model
from ..providers.runtime import ProviderConfig, RuntimeConfig, resolve_runtime_config
from .documents import search_chunks

AgentEventType = Literal["step", "tool_call", "tool_result", "source", "token"]


@dataclass
class AgentEvent:
    type: AgentEventType
    data: dict[str, Any]


@dataclass
class AgentContext:
    attachments: list[dict[str, Any]] = field(default_factory=list)
    external_calls: int = 0
    # 本次请求生效的模型 + 搜索 Key（按用户自定义配置解析，带环境兜底）。
    provider: ProviderConfig | None = None
    tavily_key: str = ""
    brave_key: str = ""
    serpapi_key: str = ""


SYSTEM_PROMPT_TEMPLATE = """你是 CompoundEye，一个会自主使用工具的研究型助手。

当前时间：{now}

行为规则：
- 默认可以使用搜索、网页读取和文档检索工具来提高答案可靠性。
- 默认使用中文回答；只有当用户明确要求其他语言时才切换。
- 不要展示原始内心推理。对用户只展示简短、自然、可读的工作进度。
- 如果使用了搜索、网页或文档片段，在答案里自然说明来源依据。
- 工具不可用或没有配置时，换用其他可用工具或直接说明限制。
"""

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "tavily_search",
            "description": "用 Tavily 搜索网络，适合需要研究摘要、当前信息或多来源资料的问题。",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "搜索关键词"},
                    "max_results": {"type": "integer", "minimum": 1, "maximum": 5},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "brave_search",
            "description": "用 Brave Search 搜索网页，适合获取常规网页结果列表。",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "搜索关键词"},
                    "count": {"type": "integer", "minimum": 1, "maximum": 5},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "serpapi_search",
            "description": "用 SerpAPI 搜索 Google 结果，适合补充通用网页搜索。",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "搜索关键词"},
                    "num": {"type": "integer", "minimum": 1, "maximum": 5},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "web_fetch",
            "description": "读取用户提供或搜索结果中的网页 URL，并抽取正文摘要。",
            "parameters": {
                "type": "object",
                "properties": {"url": {"type": "string", "description": "网页 URL"}},
                "required": ["url"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "document_search",
            "description": "在当前会话上传的附件中检索相关文本片段。",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "检索问题或关键词"},
                    "limit": {"type": "integer", "minimum": 1, "maximum": 20},
                },
                "required": ["query"],
            },
        },
    },
]


def to_lc_messages(
    messages: Iterable[dict[str, str]],
    project_context: str | None = None,
) -> list[BaseMessage]:
    try:
        now = datetime.now(ZoneInfo("Asia/Shanghai")).strftime("%Y-%m-%d %H:%M:%S %Z")
    except ZoneInfoNotFoundError:
        now = datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S %Z")
    out: list[BaseMessage] = [SystemMessage(content=SYSTEM_PROMPT_TEMPLATE.format(now=now))]
    if project_context:
        out.append(SystemMessage(content=f"项目上下文：\n{project_context}"))
    for m in messages:
        role = m.get("role")
        content = m.get("content", "") or ""
        if role == "user":
            out.append(HumanMessage(content=content))
        elif role == "assistant":
            out.append(AIMessage(content=content))
        elif role == "system":
            out.append(SystemMessage(content=content))
    return out


def _json_args(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    if not raw:
        return {}
    try:
        data = json.loads(raw)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _strip_text(text: str, limit: int = 5000) -> str:
    text = re.sub(r"\s+", " ", text or "").strip()
    return text[:limit]


def _source(title: str, url: str | None, kind: str, snippet: str = "") -> dict[str, Any]:
    return {"title": title or url or kind, "url": url, "kind": kind, "snippet": snippet[:420]}


async def _tavily_search(args: dict[str, Any], ctx: AgentContext) -> dict[str, Any]:
    if not ctx.tavily_key:
        return {"error": "Tavily API key 未配置。"}
    ctx.external_calls += 1
    query = str(args.get("query", "")).strip()
    max_results = min(int(args.get("max_results") or 5), 5)
    async with httpx.AsyncClient(timeout=20) as client:
        resp = await client.post(
            "https://api.tavily.com/search",
            headers={"Authorization": f"Bearer {ctx.tavily_key}"},
            json={
                "query": query,
                "search_depth": "advanced",
                "max_results": max_results,
                "include_answer": True,
            },
        )
        resp.raise_for_status()
    data = resp.json()
    results = [
        {
            "title": item.get("title"),
            "url": item.get("url"),
            "content": item.get("content") or item.get("raw_content") or "",
        }
        for item in data.get("results", [])[:max_results]
    ]
    return {"query": query, "answer": data.get("answer"), "results": results}


async def _brave_search(args: dict[str, Any], ctx: AgentContext) -> dict[str, Any]:
    if not ctx.brave_key:
        return {"error": "Brave Search API key 未配置。"}
    ctx.external_calls += 1
    query = str(args.get("query", "")).strip()
    count = min(int(args.get("count") or 5), 5)
    async with httpx.AsyncClient(timeout=20) as client:
        resp = await client.get(
            "https://api.search.brave.com/res/v1/web/search",
            params={"q": query, "count": count},
            headers={
                "Accept": "application/json",
                "X-Subscription-Token": ctx.brave_key,
            },
        )
        resp.raise_for_status()
    data = resp.json()
    values = data.get("web", {}).get("results", [])[:count]
    return {
        "query": query,
        "results": [
            {"title": item.get("title"), "url": item.get("url"), "content": item.get("description", "")}
            for item in values
        ],
    }


async def _serpapi_search(args: dict[str, Any], ctx: AgentContext) -> dict[str, Any]:
    if not ctx.serpapi_key:
        return {"error": "SerpAPI key 未配置。"}
    ctx.external_calls += 1
    query = str(args.get("query", "")).strip()
    num = min(int(args.get("num") or 5), 5)
    async with httpx.AsyncClient(timeout=20) as client:
        resp = await client.get(
            "https://serpapi.com/search",
            params={"engine": "google", "q": query, "num": num, "api_key": ctx.serpapi_key},
        )
        resp.raise_for_status()
    data = resp.json()
    return {
        "query": query,
        "results": [
            {"title": item.get("title"), "url": item.get("link"), "content": item.get("snippet", "")}
            for item in data.get("organic_results", [])[:num]
        ],
    }


async def _web_fetch(args: dict[str, Any], ctx: AgentContext) -> dict[str, Any]:
    from bs4 import BeautifulSoup

    ctx.external_calls += 1
    url = str(args.get("url", "")).strip()
    if not url.startswith(("http://", "https://")):
        return {"error": "只支持 http/https URL。"}
    async with httpx.AsyncClient(timeout=20, follow_redirects=True) as client:
        resp = await client.get(url, headers={"User-Agent": "CompoundEye/0.1"})
        resp.raise_for_status()
    content_type = resp.headers.get("content-type", "")
    if "text/html" in content_type:
        soup = BeautifulSoup(resp.text, "html.parser")
        for node in soup(["script", "style", "noscript"]):
            node.decompose()
        title = soup.title.string.strip() if soup.title and soup.title.string else url
        text = soup.get_text(" ")
    else:
        title = url
        text = resp.text
    return {"url": url, "title": title, "content": _strip_text(text)}


async def _document_search(args: dict[str, Any], ctx: AgentContext) -> dict[str, Any]:
    settings = get_settings()
    limit = min(int(args.get("limit") or 5), settings.agent_max_document_chunks)
    query = str(args.get("query", "")).strip()
    results = search_chunks(ctx.attachments, query, limit)
    return {"query": query, "results": results}


TOOL_HANDLERS = {
    "tavily_search": _tavily_search,
    "brave_search": _brave_search,
    "serpapi_search": _serpapi_search,
    "web_fetch": _web_fetch,
    "document_search": _document_search,
}


def _public_args(name: str, args: dict[str, Any]) -> dict[str, Any]:
    allowed = {
        "tavily_search": ["query", "max_results"],
        "brave_search": ["query", "count"],
        "serpapi_search": ["query", "num"],
        "web_fetch": ["url"],
        "document_search": ["query", "limit"],
    }.get(name, [])
    return {k: args.get(k) for k in allowed if k in args}


def _summarize_tool_result(name: str, result: dict[str, Any]) -> dict[str, Any]:
    if "error" in result:
        return {"error": result["error"]}
    if name == "web_fetch":
        return {"title": result.get("title"), "url": result.get("url"), "chars": len(result.get("content", ""))}
    results = result.get("results", [])
    return {"query": result.get("query"), "count": len(results), "results": results[:3]}


def _friendly_tool_name(name: str | None) -> str:
    return {
        "tavily_search": "查找资料",
        "brave_search": "查找资料",
        "serpapi_search": "查找资料",
        "web_fetch": "阅读网页",
        "document_search": "阅读附件",
    }.get(name or "", "处理资料")


def _friendly_tool_detail(name: str | None, args: dict[str, Any]) -> str:
    value = str(args.get("query") or args.get("url") or "").strip()
    if name == "document_search":
        return "正在从上传内容中提取相关信息"
    if name == "web_fetch":
        return "正在打开并提取网页内容"
    if value:
        return f"关键词：{value[:80]}"
    return "正在获取相关信息"


def _sources_from_result(name: str, result: dict[str, Any]) -> list[dict[str, Any]]:
    if "error" in result:
        return []
    if name == "web_fetch":
        return [_source(result.get("title") or result.get("url"), result.get("url"), "web", result.get("content", ""))]
    if name == "document_search":
        return [
            _source(
                f"{item.get('filename')} · chunk {item.get('chunkIndex')}",
                None,
                "document",
                item.get("text", ""),
            )
            for item in result.get("results", [])[:5]
        ]
    if name in {"tavily_search", "brave_search", "serpapi_search"}:
        return [
            _source(item.get("title"), item.get("url"), "web", item.get("content", ""))
            for item in result.get("results", [])[:5]
        ]
    return []


async def _stream_final_answer(
    lc_messages: list[BaseMessage],
    provider: ProviderConfig | None = None,
) -> AsyncIterator[str]:
    model = make_chat_model(streaming=True, temperature=0.7, provider=provider)
    async for chunk in model.astream(lc_messages):
        text = getattr(chunk, "content", None)
        if isinstance(text, list):
            text = "".join(str(part) for part in text)
        if text:
            yield str(text)


async def run_chat_events(
    messages: list[dict[str, str]],
    attachments: list[dict[str, Any]] | None = None,
    project_context: str | None = None,
    runtime: RuntimeConfig | None = None,
) -> AsyncIterator[AgentEvent]:
    settings = get_settings()
    # runtime 为空（如内部直调）时回退到环境配置，保持历史行为。
    runtime = runtime or resolve_runtime_config(None, settings)
    ctx = AgentContext(
        attachments=attachments or [],
        provider=runtime.provider,
        tavily_key=runtime.tavily_key,
        brave_key=runtime.brave_key,
        serpapi_key=runtime.serpapi_key,
    )
    lc_messages = to_lc_messages(messages, project_context=project_context)
    if ctx.attachments:
        names = ", ".join(a.get("filename", "attachment") for a in ctx.attachments)
        lc_messages.append(SystemMessage(content=f"本轮可检索附件：{names}。需要时使用 document_search。"))

    yield AgentEvent("step", {"label": "理解需求", "detail": "正在梳理问题重点"})

    model = make_chat_model(streaming=False, temperature=0.2, provider=ctx.provider).bind_tools(TOOLS)
    for _round in range(settings.agent_max_tool_rounds):
        response = await model.ainvoke(lc_messages)
        lc_messages.append(response)
        tool_calls = getattr(response, "tool_calls", None) or []
        if not tool_calls:
            lc_messages.pop()
            yield AgentEvent("step", {"label": "整理回答", "detail": "正在生成回复"})
            async for token in _stream_final_answer(lc_messages, provider=ctx.provider):
                yield AgentEvent("token", {"text": token})
            return

        for call in tool_calls:
            name = call.get("name")
            args = _json_args(call.get("args"))
            call_id = call.get("id")
            if ctx.external_calls >= settings.agent_max_external_calls and name != "document_search":
                result = {"error": "本次回答的外部网络调用次数已达到上限。"}
            elif name not in TOOL_HANDLERS:
                result = {"error": f"未知工具：{name}"}
            else:
                yield AgentEvent("step", {
                    "label": _friendly_tool_name(name),
                    "detail": _friendly_tool_detail(name, args),
                })
                yield AgentEvent("tool_call", {"name": name, "args": _public_args(name, args)})
                try:
                    result = await TOOL_HANDLERS[name](args, ctx)
                except Exception as exc:
                    result = {"error": str(exc) or "工具调用失败。"}

            summary = _summarize_tool_result(name or "", result)
            yield AgentEvent("tool_result", {"name": name, "result": summary})
            for src in _sources_from_result(name or "", result):
                yield AgentEvent("source", src)
            lc_messages.append(ToolMessage(content=json.dumps(result, ensure_ascii=False), tool_call_id=call_id))

    fallback = "我已经达到本次工具调用上限，先基于已获得的信息给出阶段性结论。"
    yield AgentEvent("step", {"label": "整理回答", "detail": "正在生成回复"})
    for char in fallback:
        yield AgentEvent("token", {"text": char})


async def run_chat_stream(messages: list[dict[str, str]]) -> AsyncIterator[str]:
    async for event in run_chat_events(messages):
        if event.type == "token":
            yield event.data.get("text", "")
