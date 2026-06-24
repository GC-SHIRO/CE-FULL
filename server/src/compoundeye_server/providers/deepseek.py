# 修改时间：2026-06-03
# 代码说明：DeepSeek 对话模型工厂，返回 OpenAI 兼容的 ChatOpenAI 实例
"""本文件提供 DeepSeek 对话模型工厂。

对外边界：返回 OpenAI 兼容的 `ChatOpenAI` 实例，供 LangGraph 节点按需创建。
修改约定：模型名称、API Key 和 Base URL 均从环境配置读取，保持服务端持有密钥。
"""

from __future__ import annotations

from langchain_openai import ChatOpenAI

from ..config import get_settings
from .runtime import ProviderConfig


def make_chat_model(
    *,
    streaming: bool = True,
    temperature: float = 0.7,
    provider: ProviderConfig | None = None,
) -> ChatOpenAI:
    """构造 OpenAI 兼容对话模型。

    `provider` 为空时使用环境里的 DeepSeek 配置（含 DeepSeek 专属 thinking 关闭参数）；
    传入用户自定义 `provider` 时按其 model/key/base_url 构造，并省略 DeepSeek 专属
    extra_body——任意 OpenAI 兼容服务都未必接受该字段。
    """
    if provider is None:
        settings = get_settings()
        return ChatOpenAI(
            model=settings.deepseek_model,
            api_key=settings.deepseek_api_key or "missing-key",
            base_url=settings.deepseek_base_url,
            streaming=streaming,
            temperature=temperature,
            extra_body={"thinking": {"type": "disabled"}},
        )
    return ChatOpenAI(
        model=provider.model,
        api_key=provider.api_key or "missing-key",
        base_url=provider.base_url,
        streaming=streaming,
        temperature=temperature,
    )
