# 修改时间：2026-06-03
# 代码说明：数据源抽象接口，定义统一的检索结果结构与可插拔的 SearchSource 协议
"""可插拔数据源的核心抽象。

设计目标：让"今天用 Tavily、明天接新榜/飞瓜"变成换实现而不是改架构。
上层造卡引擎只依赖这里的 `SearchSource` 协议与 `SourceResult` 结构，
不直接绑定任何具体数据源。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, runtime_checkable


@dataclass
class SourceResult:
    """一条规范化的检索结果，所有数据源都归一到这个结构。"""

    title: str
    url: str | None
    content: str  # 正文摘要或片段
    published_at: str | None = None
    platform: str = "web"  # web | xiaohongshu | douyin | wechat ...
    # 互动数据：{likes, reads, comments...}。Tavily 阶段恒为 None，
    # 接第三方数据商后填充，上层与数据库结构无需改动。
    metrics: dict | None = None


@runtime_checkable
class SearchSource(Protocol):
    """可插拔检索接口。任何具备 name/search/fetch 的对象都可当作数据源。"""

    name: str

    async def search(
        self,
        query: str,
        *,
        max_results: int = 5,
        include_domains: list[str] | None = None,
        time_range: str | None = None,
    ) -> list[SourceResult]: ...

    async def fetch(self, url: str) -> SourceResult | None: ...
