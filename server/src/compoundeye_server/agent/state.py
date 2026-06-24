# 修改时间：2026-06-03
# 代码说明：定义 LangGraph 对话状态 TypedDict，累积消息并接入标准 reducer
"""本文件定义 LangGraph 对话状态结构。"""

from __future__ import annotations

from typing import Annotated, TypedDict

from langchain_core.messages import BaseMessage
from langgraph.graph.message import add_messages


class ChatState(TypedDict):
    """累积对话消息，并使用 LangGraph 标准消息 reducer。"""

    messages: Annotated[list[BaseMessage], add_messages]
