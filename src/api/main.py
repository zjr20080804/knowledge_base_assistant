import os
import sys
import httpx
from contextlib import asynccontextmanager,AsyncExitStack

from fastapi import FastAPI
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
        logger.info("=" * 60)
        logger.info("🚀 正在启动知识库问答服务...")
        logger.info("=" * 60)

        if JWT_SECRET_KEY == "super-secret-key-change-me-in-production":
            logger.warning("[lifespan] JWT_SECRET_KEY 仍是默认值，生产环境必须更换")

        logger.info("[lifespan] 加载文档...")
        retriever,chunks= build_retriever()
        logger.info("[lifespan] retriever 构建完成")

        logger.info("[lifespan] 连接 Redis 并编译图...")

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

        logger.info("[lifespan]  服务启动完成")
        logger.info("=" * 60)

        yield




app = FastAPI(
    title="Knowledge Base Assistant",
    description="基于 LangGraph 的知识库问答服务",
    version="0.1.0",
    lifespan=lifespan,
)



app.include_router(health.router)
app.include_router(chat.router)
app.include_router(auth.router)
app.add_exception_handler(AppError, app_error_handler)
app.add_exception_handler(Exception, unhandled_exception_handler)
