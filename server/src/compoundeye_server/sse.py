# 修改时间：2026-06-03
# 代码说明：SSE 事件格式化辅助与标准响应头，支撑流式推送给前端
"""本文件封装 SSE（Server-Sent Events）响应辅助能力。

对外边界：前端 `EventSource` / fetch+stream 期望消息格式为：

    event: <name>\n
    data: <json>\n
    \n

修改约定：保持轻量实现，不引入额外 SSE 库。
"""

from __future__ import annotations

import json
from typing import Any


def format_event(event: str, data: Any) -> str:
    payload = json.dumps(data, ensure_ascii=False)
    # 重要：SSE 规范要求尾部空行，即 `data: ...` 后保留两个换行。
    return f"event: {event}\ndata: {payload}\n\n"


# SSE 响应的标准头；`X-Accel-Buffering: no` 用于关闭 nginx 等代理缓冲，
# 确保 token 可以实时刷新到客户端。
SSE_HEADERS = {
    "Cache-Control": "no-cache",
    "Connection": "keep-alive",
    "X-Accel-Buffering": "no",
}
