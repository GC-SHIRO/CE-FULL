# 修改时间：2026-06-03
# 代码说明：TavilySource 单元测试，用 httpx.MockTransport 隔离网络，验证结果归一化
"""阶段 A 验证：TavilySource.search / fetch 的归一化与边界行为。

不打真实网络：用 httpx.MockTransport 注入假响应。
"""

from __future__ import annotations

import json

import httpx
import pytest

from compoundeye_server.agent.sources import SourceResult, TavilySource
from compoundeye_server.agent.sources.tavily import TavilyConfigError


def _transport(handler):
    return httpx.MockTransport(handler)


async def test_search_normalizes_results():
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["auth"] = request.headers.get("Authorization")
        captured["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "results": [
                    {
                        "title": "湖州乡村旅游案例",
                        "url": "https://example.com/a",
                        "content": "正文摘要 A",
                        "published_date": "2026-05-01",
                    },
                    {
                        "title": "莫干山民宿",
                        "url": "https://example.com/b",
                        "raw_content": "正文 B",
                    },
                ]
            },
        )

    src = TavilySource(api_key="test-key", transport=_transport(handler))
    results = await src.search("湖州 乡村旅游 案例", max_results=2)

    assert captured["url"] == "https://api.tavily.com/search"
    assert captured["auth"] == "Bearer test-key"
    assert captured["body"]["search_depth"] == "advanced"
    assert len(results) == 2
    assert all(isinstance(r, SourceResult) for r in results)
    assert results[0].title == "湖州乡村旅游案例"
    assert results[0].url == "https://example.com/a"
    assert results[0].published_at == "2026-05-01"
    assert results[0].platform == "web"
    assert results[0].metrics is None  # 公开网络无互动数据
    assert results[1].content == "正文 B"  # 回退到 raw_content


async def test_search_passes_optional_filters():
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["body"] = json.loads(request.content)
        return httpx.Response(200, json={"results": []})

    src = TavilySource(api_key="k", transport=_transport(handler))
    await src.search(
        "亲子农场",
        max_results=3,
        include_domains=["gov.cn", "people.com.cn"],
        time_range="year",
    )

    assert captured["body"]["include_domains"] == ["gov.cn", "people.com.cn"]
    assert captured["body"]["time_range"] == "year"
    assert captured["body"]["max_results"] == 3


async def test_search_empty_query_skips_network():
    def handler(request: httpx.Request) -> httpx.Response:  # pragma: no cover
        raise AssertionError("空查询不应发起网络请求")

    src = TavilySource(api_key="k", transport=_transport(handler))
    assert await src.search("   ") == []


async def test_fetch_returns_source_result():
    def handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == "https://api.tavily.com/extract"
        return httpx.Response(
            200,
            json={
                "results": [
                    {
                        "url": "https://example.com/page",
                        "title": "页面标题",
                        "raw_content": "抽取到的正文",
                    }
                ]
            },
        )

    src = TavilySource(api_key="k", transport=_transport(handler))
    result = await src.fetch("https://example.com/page")

    assert isinstance(result, SourceResult)
    assert result.title == "页面标题"
    assert result.content == "抽取到的正文"
    assert result.metrics is None


async def test_fetch_rejects_non_http():
    def handler(request: httpx.Request) -> httpx.Response:  # pragma: no cover
        raise AssertionError("非 http(s) 不应发起网络请求")

    src = TavilySource(api_key="k", transport=_transport(handler))
    assert await src.fetch("ftp://example.com") is None


async def test_missing_key_raises():
    src = TavilySource(api_key="")
    with pytest.raises(TavilyConfigError):
        await src.search("任意查询")
