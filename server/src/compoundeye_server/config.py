# 修改时间：2026-06-03
# 代码说明：从环境变量与 .env 加载的应用配置（服务、存储、认证、模型、工具）
"""本文件定义从环境变量与 `.env` 文件加载的应用配置。"""

from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


DEFAULT_SESSION_SECRET = "change-me-to-a-random-string"


class Settings(BaseSettings):
    # 服务
    port: int = 8000
    # 运行环境：dev | prod。prod 会启用启动期安全校验，并禁止 dev 种子账号。
    app_env: str = "dev"

    # 存储
    database_url: str = "sqlite:///./dev.db"
    # 前端静态文件目录（为空字符串则不托管前端；部署时指向前端 dist 目录）
    frontend_dir: str = ""

    # 认证
    session_secret: str = DEFAULT_SESSION_SECRET
    jwt_algorithm: str = "HS256"
    jwt_expires_days: int = 30

    # DeepSeek（OpenAI 兼容）
    deepseek_api_key: str = ""
    deepseek_base_url: str = "https://api.deepseek.com/v1"
    deepseek_model: str = "deepseek-chat"

    # Agent 工具
    tavily_api_key: str = ""
    brave_search_api_key: str = ""
    serpapi_api_key: str = ""
    agent_max_tool_rounds: int = 8
    agent_max_external_calls: int = 5
    agent_max_document_chunks: int = 20
    uploads_dir: str = "uploads"

    # 案例寻找（造卡引擎）闸门，防止深度搜索失控
    case_search_max_iterations: int = 2  # reflect→research 回路最多转几圈
    case_search_max_sources: int = 18  # 单次寻找最多抓多少来源，控制 Tavily credit
    case_search_card_count: int = 5  # 最终产出几张卡片（下限见引擎内 clamp）

    # 其他
    allow_all_cors: bool = False

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
