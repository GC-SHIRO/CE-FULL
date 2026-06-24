# 修改时间：2026-06-03
# 代码说明：集中维护中文错误文案与 HTTPException 构造辅助函数
"""本文件集中构造带中文错误文案的 HTTPException。

对外边界：错误响应统一为 `{"error": "<中文消息>"}`，由 `main.py` 的异常处理器输出。
"""

from __future__ import annotations

from fastapi import HTTPException


# 集中维护错误文案，确保与前端展示文案完全一致。
MSG_USER_NOT_FOUND = "用户不存在。"
MSG_WRONG_PASSWORD = "密码错误。"
MSG_USERNAME_TAKEN = "该用户名已被占用。"
MSG_USERNAME_INVALID = "用户名需为 2-24 位字母、数字或下划线。"
MSG_PASSWORD_TOO_SHORT = "密码至少需要 3 个字符。"
MSG_MISSING_CREDENTIALS = "请输入用户名和密码。"
MSG_NOT_AUTHENTICATED = "尚未登录。"
MSG_DISPLAY_NAME_TOO_LONG = "昵称最长 24 个字符。"
MSG_NOT_FOUND = "资源不存在。"


def http_error(status: int, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"error": message})


def bad_request(message: str) -> HTTPException:
    return http_error(400, message)


def unauthorized(message: str = MSG_NOT_AUTHENTICATED) -> HTTPException:
    return http_error(401, message)


def not_found(message: str = MSG_NOT_FOUND) -> HTTPException:
    return http_error(404, message)
