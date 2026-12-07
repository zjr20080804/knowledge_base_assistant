"""请求上下文：让同一次请求里的所有日志自动带上同一个 request_id。

为什么用 contextvars 而不是全局变量：
    一次服务会并发处理多个请求，全局变量会被别的请求覆盖；
    contextvars 是“任务/协程局部”的，每个请求互不干扰。
"""
from __future__ import annotations

from contextvars import ContextVar

_request_id: ContextVar[str | None] = ContextVar("request_id", default=None)


def set_request_id(value: str | None) -> None:
    """设置当前请求的 request_id（由中间件调用）。"""
    _request_id.set(value)


def get_request_id() -> str | None:
    """读取当前请求的 request_id（由日志 formatter 调用）。"""
    return _request_id.get()
