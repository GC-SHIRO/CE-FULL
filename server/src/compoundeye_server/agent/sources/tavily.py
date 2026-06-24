# 修改时间：2026-06-03
# 代码说明：Tavily 数据源实现，封装公开网络检索与正文抽取，归一化为 SourceResult
"""第一阶段数据源：Tavily（公开网络）。

由 `agent/graph.py` 的 `_tavily_search` 演进而来：补上 `include_domains` /
`time_range` 参数，新增 `fetch`（基于 Tavily extract）。互动数据（点赞/阅读）
公开网络拿不到，因此 `SourceResult.metrics` 恒为 None。
"""

from __future__ import annotations

import httpx

from ...config import get_settings
from .base import SourceResult

_SEARCH_URL = "https://api.tavily.com/search"
_EXTRACT_URL = "https://api.tavily.com/extract"
_TIMEOUT = 20


class TavilyConfigError(RuntimeError):
    """未配置 Tavily API key 时抛出，让上层据此降级或提示。"""


class TavilySource:
    """公开网络检索源。符合 `SearchSource` 协议。"""

    name = "tavily"

    def __init__(
        self,
        api_key: str | None = None,
        *,
        search_depth: str = "advanced",
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        # 显式传入优先；否则回退到全局配置，方便测试注入。
        self._api_key = api_key if api_key is not None else get_settings().tavily_api_key
        self._search_depth = search_depth
        # 测试可注入 httpx.MockTransport，免去真实网络调用。
        self._transport = transport

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(timeout=_TIMEOUT, transport=self._transport)

    def _headers(self) -> dict[str, str]:
        if not self._api_key:
            raise TavilyConfigError("Tavily API key 未配置。")
        return {"Authorization": f"Bearer {self._api_key}"}

    async def search(
        self,
        query: str,
        *,
        max_results: int = 5,
        include_domains: list[str] | None = None,
        time_range: str | None = None,
    ) -> list[SourceResult]:
        query = (query or "").strip()
        if not query:
            return []
        payload: dict[str, object] = {
            "query": query,
            "search_depth": self._search_depth,
            "max_results": max(1, max_results),
            "include_answer": False,
        }
        if include_domains:
            payload["include_domains"] = include_domains
        if time_range:
            payload["time_range"] = time_range
        async with self._client() as client:
            resp = await client.post(_SEARCH_URL, headers=self._headers(), json=payload)
            resp.raise_for_status()
        data = resp.json()
        return [
            self._to_result(item)
            for item in data.get("results", [])[:max_results]
        ]

    async def fetch(self, url: str) -> SourceResult | None:
        url = (url or "").strip()
        if not url.startswith(("http://", "https://")):
            return None
        async with self._client() as client:
            resp = await client.post(
                _EXTRACT_URL, headers=self._headers(), json={"urls": [url]}
            )
            resp.raise_for_status()
        data = resp.json()
        results = data.get("results") or []
        if not results:
            return None
        item = results[0]
        content = item.get("raw_content") or item.get("content") or ""
        return SourceResult(
            title=item.get("title") or url,
            url=item.get("url") or url,
            content=content,
            platform="web",
            metrics=None,
        )

    @staticmethod
    def _to_result(item: dict) -> SourceResult:
        return SourceResult(
            title=item.get("title") or item.get("url") or "",
            url=item.get("url"),
            content=item.get("content") or item.get("raw_content") or "",
            published_at=item.get("published_date"),
            platform="web",
            metrics=None,  # 公开网络无互动数据
        )
