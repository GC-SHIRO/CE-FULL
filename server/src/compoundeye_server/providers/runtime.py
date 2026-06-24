# 修改时间：2026-06-24
# 代码说明：把"用户自定义提供商配置"解析为本次请求生效的模型与搜索 Key（带环境兜底）
"""按用户配置解析本次请求生效的运行时配置。

用户在设置里切到"自定义提供商模式"后，可填写 OpenAI 兼容的 API（key/base_url/model）
以及 Tavily / SerpAPI / Brave 搜索 Key。本模块把存在 `users.settings_json` 里的配置
解析成 `RuntimeConfig`，逐字段回退到环境配置——任一自定义字段留空就用 .env 里的默认值。

`providerMode != "custom"` 时整体使用环境配置，等价于历史行为。
"""

from __future__ import annotations

from dataclasses import dataclass

from ..config import Settings, get_settings


@dataclass
class ProviderConfig:
    """OpenAI 兼容对话模型的三要素。"""

    model: str
    api_key: str
    base_url: str


@dataclass
class RuntimeConfig:
    """本次请求生效的模型 + 搜索 Key 集合。"""

    provider: ProviderConfig
    tavily_key: str
    brave_key: str
    serpapi_key: str


def _env_runtime(settings: Settings) -> RuntimeConfig:
    return RuntimeConfig(
        provider=ProviderConfig(
            model=settings.deepseek_model,
            api_key=settings.deepseek_api_key,
            base_url=settings.deepseek_base_url,
        ),
        tavily_key=settings.tavily_api_key,
        brave_key=settings.brave_search_api_key,
        serpapi_key=settings.serpapi_api_key,
    )


def resolve_runtime_config(
    settings_json: dict | None,
    settings: Settings | None = None,
) -> RuntimeConfig:
    """把 `users.settings_json` 解析成生效配置；非 custom 模式或空配置回退到环境。"""
    settings = settings or get_settings()
    default = _env_runtime(settings)
    data = settings_json or {}
    if (data.get("providerMode") or "default") != "custom":
        return default

    cp = data.get("customProvider") or {}
    sk = data.get("searchKeys") or {}

    def pick(value: object, fallback: str) -> str:
        text = str(value or "").strip()
        return text or fallback

    return RuntimeConfig(
        provider=ProviderConfig(
            model=pick(cp.get("model"), default.provider.model),
            api_key=pick(cp.get("apiKey"), default.provider.api_key),
            base_url=pick(cp.get("baseUrl"), default.provider.base_url),
        ),
        tavily_key=pick(sk.get("tavily"), default.tavily_key),
        brave_key=pick(sk.get("brave"), default.brave_key),
        serpapi_key=pick(sk.get("serpapi"), default.serpapi_key),
    )
