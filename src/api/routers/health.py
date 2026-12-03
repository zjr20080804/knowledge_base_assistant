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
            await redis_client.ping()
            redis_ok = True
        except Exception:
            logger.warning("[ready] redis ping 失败", exc_info=True)

    db_ok = False
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        db_ok = True
    except Exception:
        logger.warning("[ready] 数据库检查失败", exc_info=True)

    is_ready = has_graph and redis_ok and db_ok
    return JSONResponse(
        status_code=200 if is_ready else 503,
        content={
            "status": "ready" if is_ready else "not_ready",
            "graph": has_graph,
            "redis": redis_ok,
            "db": db_ok,
        },
    )
