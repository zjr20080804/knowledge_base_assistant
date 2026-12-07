import os
import sys
import time
import uuid
import httpx
from contextlib import asynccontextmanager,AsyncExitStack

from fastapi import FastAPI, Request
from langgraph.checkpoint.redis import AsyncRedisSaver
from redis import asyncio as aioredis
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from langchain_mcp_adapters.tools import load_mcp_tools


from src.rag_factory import build_retriever
from src.rag_graph import build_rag_graph
from src.tools import create_http_client, create_weather_tool
from src.api.routers import chat, health,auth
from src.config import JWT_SECRET_KEY,REDIS_TTL,REDIS_URL,root_dir
from src.api.logger import setup_logging,logger
from src.api.context import set_request_id
from src.api.exceptions import AppError
from src.api.error_handlers import app_error_handler,unhandled_exception_handler

# MCP 文件服务器：默认取仓库内的 mcp/files_server.py，可用环境变量覆盖。
# 不再写死 E:\python\PythonProject1\练习\... 这种只在本机存在的绝对路径。
MCP_FILES_SERVER = os.getenv("MCP_FILES_SERVER", str(root_dir / "mcp" / "files_server.py"))
MCP_FILES_ROOT = os.getenv("MCP_FILES_ROOT", str(root_dir))

setup_logging()
@asynccontextmanager
async def lifespan(app: FastAPI):
    async with AsyncExitStack() as stack:
        logger.info(
            "lifespan.start",
            extra={"event": "lifecycle", "stage": "startup", "component": "app"},
        )

        if JWT_SECRET_KEY == "super-secret-key-change-me-in-production":
            logger.warning(
                "config.jwt_default",
                extra={
                    "event": "lifecycle",
                    "stage": "config_check",
                    "component": "config",
                    "key": "JWT_SECRET_KEY",
                    "ok": False,
                },
            )

        retriever,chunks= build_retriever()

        logger.info(
            "redis.connect",
            extra={"event": "lifecycle", "stage": "startup", "component": "redis"},
        )

        redis_client = aioredis.from_url(REDIS_URL,decode_responses = True)
        app.state.redis_client = redis_client
        stack.push_async_callback(redis_client.aclose)

        memory = await stack.enter_async_context(AsyncRedisSaver.from_conn_string(REDIS_URL,
        ttl={"default_ttl": 1800, "refresh_on_read": True}))


        http_client = await stack.enter_async_context(create_http_client())

        if not os.path.exists(MCP_FILES_SERVER):
            # 启动就失败，比跑到一半才报错好一百倍
            raise RuntimeError(
                f"找不到 MCP 文件服务器：{MCP_FILES_SERVER}\n"
                f"可以用环境变量 MCP_FILES_SERVER 指定路径，沙箱根用 MCP_FILES_ROOT 指定。"
            )

        server_params = StdioServerParameters(
            command=sys.executable,
            args=[MCP_FILES_SERVER],
            # 把沙箱根传给子进程，否则它不知道允许访问哪里
            env={**os.environ, "MCP_FILES_ROOT": MCP_FILES_ROOT},
        )
        read, write = await stack.enter_async_context(stdio_client(server_params))
        session = await stack.enter_async_context(ClientSession(read, write))
        await session.initialize()
        mcp_tools = await load_mcp_tools(session)

        graph = build_rag_graph(
            retriever,
            extra_tools=mcp_tools,
            weather_tool=create_weather_tool(http_client),
        ).compile(checkpointer=memory)

        app.state.graph = graph
        app.state.retriever = retriever

        logger.info(
            "lifespan.ready",
            extra={"event": "lifecycle", "stage": "startup", "component": "app", "ok": True},
        )

        yield




app = FastAPI(
    title="Knowledge Base Assistant",
    description="基于 LangGraph 的知识库问答服务",
    version="0.1.0",
    lifespan=lifespan,
)


@app.middleware("http")
async def request_context(request: Request, call_next):
    """为每个请求生成/透传 request_id，并输出一条结构化的 access 日志。

    - 上游（网关、前端）带了 X-Request-ID 就沿用，保证全链路同一个 ID
    - 没有就生成 uuid4
    - 响应头回写，用户报错时能把这个 ID 发给我们，直接查到这次请求的所有日志
    """
    rid = request.headers.get("X-Request-ID") or uuid.uuid4().hex
    set_request_id(rid)

    started = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception:
        # 未捕获异常：异常处理器会记一条 event=error，这里再记一条 access（status=500）
        logger.exception(
            "请求异常中断",
            extra={
                "event": "access",
                "method": request.method,
                "path": request.url.path,
                "status": 500,
                "latency_ms": round((time.perf_counter() - started) * 1000, 1),
                "client_ip": request.client.host if request.client else None,
            },
        )
        set_request_id(None)
        raise

    latency_ms = round((time.perf_counter() - started) * 1000, 1)
    response.headers["X-Request-ID"] = rid

    # 健康检查每 10 秒一次，降到 DEBUG，避免把真正的业务日志刷没
    log_access = logger.debug if request.url.path in ("/health", "/ready") else logger.info
    log_access(
        "request",
        extra={
            "event": "access",
            "method": request.method,
            "path": request.url.path,
            "status": response.status_code,
            "latency_ms": latency_ms,
            "client_ip": request.client.host if request.client else None,
        },
    )
    set_request_id(None)
    return response


app.include_router(health.router)
app.include_router(chat.router)
app.include_router(auth.router)
app.add_exception_handler(AppError, app_error_handler)
app.add_exception_handler(Exception, unhandled_exception_handler)
