# 修改时间：2026-06-05
# 代码说明：造卡引擎单元测试，用假数据源 + 打桩 LLM，验证流程/闸门/URL 真实性约束
"""阶段 B 验证：run_case_search_events 的流程、闸门与"URL 不可编造"硬约束。

不打真实网络/模型：FakeSource 返回固定候选，_llm_json 用 monkeypatch 打桩。
"""

from __future__ import annotations

from compoundeye_server.agent import research
from compoundeye_server.agent.research import CaseEvent, run_case_search_events
from compoundeye_server.agent.sources.base import SourceResult
from compoundeye_server.config import Settings


class FakeSource:
    """符合 SearchSource 协议的假数据源，记录被调用的查询词。"""

    name = "fake"

    def __init__(self, results_by_call):
        self._calls = results_by_call
        self._i = 0
        self.queries = []

    async def search(self, query, *, max_results=5, include_domains=None, time_range=None):
        self.queries.append(query)
        out = self._calls[self._i] if self._i < len(self._calls) else []
        self._i += 1
        return out[:max_results]

    async def fetch(self, url):  # pragma: no cover - 引擎当前不调 fetch
        return None


def _result(title, url):
    return SourceResult(title=title, url=url, content=f"{title} 的正文", platform="web")


def _settings(**over):
    base = dict(case_search_max_iterations=2, case_search_max_sources=18, case_search_card_count=5)
    base.update(over)
    return Settings(**base)


async def _collect(gen):
    return [e async for e in gen]


async def test_happy_path_produces_cards(monkeypatch):
    source = FakeSource([[
        _result("莫干山民宿A", "https://ex.com/a"),
        _result("德清亲子农场B", "https://ex.com/b"),
        _result("安吉营地C", "https://ex.com/c"),
    ]])

    calls = {"n": 0}

    async def fake_llm(prompt):
        calls["n"] += 1
        if prompt.startswith("你是文旅案例研究员"):  # plan
            return {"queries": ["莫干山 民宿", "德清 亲子农场"]}
        # build（本例闸门 max_iterations 触发前候选已够，reflect 直接判 enough）
        return {
            "overview": "三个相似案例",
            "cards": [
                {"title": "莫干山民宿A", "url": "https://ex.com/a", "region": "湖州",
                 "summary": "高端民宿", "scores": {"similarity": 90},
                 "similarities": ["同业态"], "references": ["选址"], "risks": ["季节性"]},
                {"title": "德清亲子农场B", "url": "https://ex.com/b", "summary": "亲子",
                 "scores": {}, "similarities": [], "references": [], "risks": []},
                {"title": "安吉营地C", "url": "https://ex.com/c", "summary": "营地",
                 "scores": {}, "similarities": [], "references": [], "risks": []},
            ],
        }

    async def fake_reflect(prompt):
        return {"enough": True, "missing": []}

    # reflect 与 plan/build 用同一个 _llm_json；这里按 prompt 区分。
    async def router(prompt, provider=None):
        if prompt.startswith("你在为文旅项目挑选"):  # reflect
            return await fake_reflect(prompt)
        return await fake_llm(prompt)

    monkeypatch.setattr(research, "_llm_json", router)

    events = await _collect(
        run_case_search_events("找湖州周边亲子民宿", source, settings=_settings())
    )
    types = [e.type for e in events]
    assert "cards" in types
    assert "error" not in types
    cards_event = next(e for e in events if e.type == "cards")
    cards = cards_event.data["cards"]
    assert 3 <= len(cards) <= 5
    assert cards_event.data["overview"] == "三个相似案例"
    # 阶段事件覆盖 plan/research/build
    phases = {e.data.get("phase") for e in events if e.type == "step"}
    assert {"plan", "research", "build"} <= phases


async def test_fabricated_url_is_dropped(monkeypatch):
    source = FakeSource([[
        _result("真实A", "https://real.com/a"),
        _result("真实B", "https://real.com/b"),
        _result("真实C", "https://real.com/c"),
    ]])

    async def router(prompt, provider=None):
        if prompt.startswith("你是文旅案例研究员"):
            return {"queries": ["q1"]}
        if prompt.startswith("你在为文旅项目挑选"):
            return {"enough": True, "missing": []}
        # build：混入一个编造链接，应被丢弃
        return {"overview": "", "cards": [
            {"title": "真实A", "url": "https://real.com/a", "summary": "x"},
            {"title": "编造的", "url": "https://fake.com/evil", "summary": "y"},
        ]}

    monkeypatch.setattr(research, "_llm_json", router)
    events = await _collect(
        run_case_search_events("目标", source, settings=_settings())
    )
    cards = next(e for e in events if e.type == "cards").data["cards"]
    urls = {c["url"] for c in cards}
    assert "https://fake.com/evil" not in urls  # 编造链接被拦截
    assert "https://real.com/a" in urls


async def test_reflect_loop_bounded_by_max_iterations(monkeypatch):
    # 每轮只给 1 个候选且 reflect 永远说不够，验证补搜回路不会超过闸门。
    source = FakeSource([
        [_result("A", "https://e.com/a")],
        [_result("B", "https://e.com/b")],
        [_result("C", "https://e.com/c")],
        [_result("D", "https://e.com/d")],
    ])
    research_calls = {"n": 0}

    async def router(prompt, provider=None):
        if prompt.startswith("你是文旅案例研究员"):
            return {"queries": ["q"]}
        if prompt.startswith("你在为文旅项目挑选"):
            return {"enough": False, "missing": ["再找"]}  # 永不满足
        return {"overview": "", "cards": []}

    monkeypatch.setattr(research, "_llm_json", router)
    events = await _collect(
        run_case_search_events("目标", source, settings=_settings(case_search_max_iterations=2))
    )
    research_steps = [e for e in events if e.type == "step" and e.data.get("phase") == "research"]
    # max_iterations=2 → research 至多执行 3 次（首轮 + 2 次补搜）
    assert len(research_steps) <= 3
    assert "cards" in [e.type for e in events]


async def test_source_budget_caps_total_results(monkeypatch):
    # 单轮返回大量结果，验证 max_sources 截断总抓取量。
    big = [_result(f"T{i}", f"https://e.com/{i}") for i in range(50)]
    source = FakeSource([big, big, big])

    async def router(prompt, provider=None):
        if prompt.startswith("你是文旅案例研究员"):
            return {"queries": ["q1", "q2", "q3"]}
        if prompt.startswith("你在为文旅项目挑选"):
            return {"enough": True, "missing": []}
        return {"overview": "", "cards": []}

    monkeypatch.setattr(research, "_llm_json", router)
    events = await _collect(
        run_case_search_events("目标", source, settings=_settings(case_search_max_sources=6))
    )
    source_events = [e for e in events if e.type == "source"]
    assert len(source_events) <= 6  # 不超过 max_sources

