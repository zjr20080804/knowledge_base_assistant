import asyncio

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text

from src.api.logger import logger
from src.api.schemas import HealthResponse
from src.database import engine

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    """存活探针：只证明进程还能响应请求，不检查任何外部依赖。"""
    return HealthResponse(status="ok")


@router.get("/ready")
async def ready(request: Request) -> JSONResponse:
    """就绪探针：图、Redis、Postgres 都可用才算就绪，否则返回 503。"""
    graph = getattr(request.app.state, "graph", None)
    has_graph = graph is not None

    redis_ok = False
    redis_client = getattr(request.app.state, "redis_client", None)
    if redis_client is not None:
        try:
            # 加超时：Redis 半死（TCP 通但不回包）时不要让就绪检查挂住
            await asyncio.wait_for(redis_client.ping(), timeout=2)
            redis_ok = True
        except Exception:
            # 健康检查每 10 秒一次，失败细节降到 debug，避免刷屏
            logger.debug(
                "health.redis_check_failed",
                extra={"event": "health", "probe": "ready", "dependency": "redis"},
                exc_info=True,
            )

    db_ok = False
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        db_ok = True
    except Exception:
        logger.debug(
            "health.db_check_failed",
            extra={"event": "health", "probe": "ready", "dependency": "postgres"},
            exc_info=True,
        )

    is_ready = has_graph and redis_ok and db_ok

    # 只在“就绪 <-→ 未就绪”切换时打一条，避免每 10 秒刷一条同样的日志
    last_state = getattr(request.app.state, "ready_state", None)
    if is_ready != last_state:
        request.app.state.ready_state = is_ready
        if is_ready:
            logger.info(
                "health.ready",
                extra={"event": "health", "probe": "ready", "status": "up"},
            )
        else:
            logger.warning(
                "health.not_ready",
                extra={
                    "event": "health",
                    "probe": "ready",
                    "status": "down",
                    "graph": has_graph,
                    "redis": redis_ok,
                    "db": db_ok,
                },
            )

    return JSONResponse(
        status_code=200 if is_ready else 503,
        content={
            "status": "ready" if is_ready else "not_ready",
            "graph": has_graph,
            "redis": redis_ok,
            "db": db_ok,
        },
    )
