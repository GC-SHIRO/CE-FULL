# 修改时间：2026-06-03
# 代码说明：数据源子包入口，导出可插拔的检索接口与实现
"""可插拔数据源：今天用 Tavily，明天接新榜/飞瓜，上层引擎不改一行。"""

from .base import SearchSource, SourceResult
from .tavily import TavilySource

__all__ = ["SearchSource", "SourceResult", "TavilySource"]
