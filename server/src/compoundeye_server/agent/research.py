# 修改时间：2026-06-05
# 代码说明：造卡引擎，幕后跑深度搜索（plan/research/reflect/build），产物是 3-5 张商户卡片
"""案例寻找的造卡引擎。

深度搜索是手段，产物是 3-5 张结构化商户卡片（不是研究报告）。
流程：plan（规划检索）→ research（检索候选）→ reflect（够不够/补搜）→ build（挑卡造卡）。
有 reflect→research 的补搜回路，由 config 的三个闸门约束。

设计取舍：现有 chat 流（graph.py）是"异步生成器 + SSE 事件"的写法，并非编译后的
LangGraph StateGraph。为与现有 SSE 管道一致、便于测试与维护，这里同样用异步生成器把
plan/research/reflect/build 串成带回路的状态机，概念上等价于方案里的状态图。
"""

from __future__ import annotations

import json
import re
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any, Literal, TypedDict

from ..config import Settings, get_settings
from ..providers.deepseek import make_chat_model
from ..providers.runtime import ProviderConfig
from .sources.base import SearchSource, SourceResult

CaseEventType = Literal["step", "source", "cards", "error"]


@dataclass
class CaseEvent:
    """造卡引擎对外事件，由路由层翻译成 SSE。"""

    type: CaseEventType
    data: dict[str, Any]


class ResearchState(TypedDict, total=False):
    goal: str  # 用户的寻找目标
    project_context: str  # 项目档案，带入相似度判断
    plan: list[str]  # plan 阶段产出的检索词/子查询
    candidates: list[dict[str, Any]]  # research 收集的候选商户线索（可能 >5）
    iteration: int  # 当前补搜轮次
    cards: list[dict[str, Any]]  # build 阶段产出的卡片（最终产物）
    overview: str  # 可选：一句话总览，给对话入口消息用


_PLAN_PROMPT = """你是文旅案例研究员。根据"寻找目标"和"项目档案"，规划 3-5 条\
用于公开网络检索的中文查询词，目的是找到「相似商户/相似案例」。

寻找目标：{goal}
项目档案：{context}

只返回 JSON：{{"queries": ["查询词1", "查询词2", ...]}}。查询词要具体、互补，\
覆盖不同角度（业态、地区、玩法、口碑等），不要重复。"""

_REFLECT_PROMPT = """你在为文旅项目挑选相似商户案例。下面是已收集的候选线索摘要。\
判断：是否已有至少 {need} 个「信息足够、彼此不同」的可用候选？

寻找目标：{goal}
已有候选（共 {count} 条）：
{digest}

只返回 JSON：{{"enough": true/false, "missing": ["还需要补搜的角度或查询词", ...]}}。\
若 enough 为 true，missing 可为空数组。"""

_BUILD_PROMPT = """你是文旅案例分析师。从候选线索中挑出与项目最相似的 {count} 个商户，\
为每个生成一张结构化卡片。

寻找目标：{goal}
项目档案：{context}
候选线索（含真实来源链接）：
{digest}

只返回 JSON：{{"overview": "一句话总览", "cards": [卡片, ...]}}。每张卡片字段：
title(商户名/案例标题), platform(来源平台，默认 web), url(必须是候选里给出的真实链接，\
严禁编造), region(地区), summary(摘要),
scores({{similarity,heat,reputation,spread,replicability,fit}} 各 0-100 整数),
similarities(相似点数组), references(可借鉴点数组), risks(风险点数组)。
最多 {count} 张，宁缺毋滥；url 必须来自候选线索。"""


def _extract_json(text: str) -> dict[str, Any]:
    """从 LLM 文本里抠出第一个 JSON 对象，容忍 ```json 代码块与前后噪声。"""
    if not text:
        return {}
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    raw = fenced.group(1) if fenced else None
    if raw is None:
        start, end = text.find("{"), text.rfind("}")
        raw = text[start : end + 1] if start != -1 and end > start else text
    try:
        data = json.loads(raw)
        return data if isinstance(data, dict) else {}
    except (json.JSONDecodeError, ValueError):
        return {}


async def _llm_json(prompt: str, provider: ProviderConfig | None = None) -> dict[str, Any]:
    """调一次对话模型（非流式、低温度），把回复解析成 JSON dict。"""
    model = make_chat_model(streaming=False, temperature=0.2, provider=provider)
    resp = await model.ainvoke(prompt)
    text = getattr(resp, "content", "") or ""
    if isinstance(text, list):
        text = "".join(str(part) for part in text)
    return _extract_json(str(text))


def _candidate_digest(candidates: list[dict[str, Any]], limit: int = 1200) -> str:
    """把候选线索压成给 LLM 看的紧凑摘要，带序号与真实链接。"""
    lines = []
    for i, c in enumerate(candidates, 1):
        snippet = (c.get("content") or "")[:200]
        lines.append(f"{i}. [{c.get('title') or '无题'}] {c.get('url') or '无链接'}\n   {snippet}")
    return "\n".join(lines)[:limit] if lines else "（暂无候选）"


async def _plan(state: ResearchState, provider: ProviderConfig | None = None) -> list[str]:
    """规划阶段：产出 3-5 条互补的检索词。"""
    data = await _llm_json(
        _PLAN_PROMPT.format(goal=state["goal"], context=state.get("project_context") or "（无）"),
        provider,
    )
    queries = [str(q).strip() for q in (data.get("queries") or []) if str(q).strip()]
    # LLM 失灵时退化为用目标本身检索，保证 research 阶段有输入。
    return queries[:5] or [state["goal"]]


async def _research(
    source: SearchSource,
    queries: list[str],
    seen_urls: set[str],
    budget: int,
) -> list[dict[str, Any]]:
    """检索阶段：按查询词调 source.search，去重累积候选，受 budget（剩余来源额度）约束。"""
    found: list[dict[str, Any]] = []
    for query in queries:
        if budget <= 0:
            break
        results = await source.search(query, max_results=min(5, budget))
        for r in results:
            if budget <= 0:
                break
            if r.url and r.url in seen_urls:
                continue
            if r.url:
                seen_urls.add(r.url)
            budget -= 1
            found.append(_result_to_candidate(r))
    return found


def _result_to_candidate(r: SourceResult) -> dict[str, Any]:
    return {
        "title": r.title,
        "url": r.url,
        "content": r.content,
        "platform": r.platform,
        "published_at": r.published_at,
        "metrics": r.metrics,
    }


async def _reflect(
    state: ResearchState, need: int, provider: ProviderConfig | None = None
) -> dict[str, Any]:
    """反思阶段：候选够不够 need 个、信息全不全；不够则给出补搜角度。"""
    candidates = state.get("candidates") or []
    if len(candidates) < need:
        # 候选数都不够，无需问 LLM，直接判定继续补搜。
        return {"enough": False, "missing": []}
    data = await _llm_json(
        _REFLECT_PROMPT.format(
            goal=state["goal"],
            need=need,
            count=len(candidates),
            digest=_candidate_digest(candidates),
        ),
        provider,
    )
    return {
        "enough": bool(data.get("enough", True)),
        "missing": [str(m).strip() for m in (data.get("missing") or []) if str(m).strip()],
    }


async def _build(
    state: ResearchState, count: int, provider: ProviderConfig | None = None
) -> dict[str, Any]:
    """造卡阶段：从候选挑 count 个最相似的，构建结构化卡片。"""
    candidates = state.get("candidates") or []
    valid_urls = {c.get("url") for c in candidates if c.get("url")}
    data = await _llm_json(
        _BUILD_PROMPT.format(
            goal=state["goal"],
            context=state.get("project_context") or "（无）",
            count=count,
            digest=_candidate_digest(candidates, limit=2400),
        ),
        provider,
    )
    overview = str(data.get("overview") or "").strip()
    cards: list[dict[str, Any]] = []
    for raw in data.get("cards") or []:
        if not isinstance(raw, dict):
            continue
        url = str(raw.get("url") or "").strip()
        # 硬约束：url 必须是 research 阶段真实抓到的链接，杜绝 LLM 编造。
        if url not in valid_urls:
            continue
        cards.append(_normalize_card(raw, url))
        if len(cards) >= count:
            break
    return {"overview": overview, "cards": cards}


def _normalize_card(raw: dict[str, Any], url: str) -> dict[str, Any]:
    def _str_list(key: str) -> list[str]:
        return [str(x).strip() for x in (raw.get(key) or []) if str(x).strip()]

    scores = raw.get("scores") if isinstance(raw.get("scores"), dict) else {}
    return {
        "title": str(raw.get("title") or "").strip() or url,
        "platform": str(raw.get("platform") or "web").strip() or "web",
        "url": url,
        "region": str(raw.get("region") or "").strip(),
        "summary": str(raw.get("summary") or "").strip(),
        "scores": {k: scores.get(k) for k in
                   ("similarity", "heat", "reputation", "spread", "replicability", "fit")},
        "similarities": _str_list("similarities"),
        "references": _str_list("references"),
        "risks": _str_list("risks"),
        "metrics": None,  # 互动数据留给 D 阶段第三方数据商填充
    }


def _clamp_card_count(settings: Settings) -> tuple[int, int]:
    """返回 (目标卡片数, 可用候选下限)。卡片数下限 3、上限 5。"""
    count = max(3, min(int(settings.case_search_card_count), 5))
    return count, 3


async def run_case_search_events(
    goal: str,
    source: SearchSource,
    *,
    project_context: str | None = None,
    settings: Settings | None = None,
    provider: ProviderConfig | None = None,
) -> AsyncIterator[CaseEvent]:
    """造卡引擎主循环：plan→research→(reflect→research)*→build，产出 3-5 张卡片。

    通过 `source`（SearchSource 协议）取数，不绑定具体数据源。
    `provider` 为用户自定义模型配置（带环境兜底），决定 plan/reflect/build 走哪个模型。
    进度以 CaseEvent 形式产出，由路由层翻译成 SSE。
    """
    settings = settings or get_settings()
    card_count, _ = _clamp_card_count(settings)
    max_iterations = max(1, int(settings.case_search_max_iterations))
    source_budget = max(card_count, int(settings.case_search_max_sources))

    state: ResearchState = {
        "goal": goal,
        "project_context": project_context or "",
        "candidates": [],
        "iteration": 0,
    }
    seen_urls: set[str] = set()

    try:
        yield CaseEvent("step", {"phase": "plan", "label": "规划检索", "detail": "正在拆解寻找目标"})
        queries = await _plan(state, provider)
        state["plan"] = queries

        for iteration in range(max_iterations + 1):
            state["iteration"] = iteration
            label = "检索候选" if iteration == 0 else "补充检索"
            yield CaseEvent("step", {"phase": "research", "label": label,
                                     "detail": "、".join(queries[:3])})
            remaining = source_budget - len(seen_urls)
            new_candidates = await _research(source, queries, seen_urls, remaining)
            state["candidates"] = (state.get("candidates") or []) + new_candidates
            for c in new_candidates:
                yield CaseEvent("source", {"title": c.get("title"), "url": c.get("url"),
                                           "platform": c.get("platform"),
                                           "snippet": (c.get("content") or "")[:200]})

            if iteration >= max_iterations or len(seen_urls) >= source_budget:
                break
            yield CaseEvent("step", {"phase": "reflect", "label": "评估候选",
                                     "detail": "判断是否需要补搜"})
            verdict = await _reflect(state, card_count, provider)
            if verdict["enough"]:
                break
            queries = verdict["missing"][:3] or queries  # 没给补搜方向就复用原查询

        yield CaseEvent("step", {"phase": "build", "label": "生成卡片",
                                 "detail": f"从 {len(state.get('candidates') or [])} 条候选中挑选"})
        built = await _build(state, card_count, provider)
        state["cards"] = built["cards"]
        state["overview"] = built["overview"]
        yield CaseEvent("cards", {"overview": built["overview"], "cards": built["cards"]})
    except Exception as exc:  # noqa: BLE001 — 兜底为前端可展示的错误事件
        yield CaseEvent("error", {"code": "case_search_error",
                                  "message": str(exc) or "案例寻找失败。"})

