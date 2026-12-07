import os

from fastapi import Request
from fastapi.responses import JSONResponse

from src.api.exceptions import AppError
from src.api.logger import logger


IS_DEBUG = os.getenv("DEBUG", "false").lower() == "true"



async def app_error_handler(request: Request, exc: AppError) -> JSONResponse:

    # 结构化：event=error，正文带上定位问题需要的字段（level 仍是 WARNING）
    logger.warning(
        "业务异常",
        extra={
            "event": "error",
            "kind": "app_error",
            "code": exc.code,
            "status": exc.status_code,
            "method": request.method,
            "path": request.url.path,
            "detail": exc.detail,
        },
    )

    headers = {}
    if exc.status_code == 401:
        headers["WWW-Authenticate"] = "Bearer"
    elif exc.status_code == 429:
        headers["Retry-After"] = "60"

    return JSONResponse(
        status_code=exc.status_code,
        headers=headers,
        content={
            "error": {
                "code": exc.code,
                "message": exc.message,
                "detail": exc.detail,
            }
        },
    )


async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:

    # logger.exception 会自动带堆栈；formatter 把它塞进 exception 字段（单行转义）
    logger.exception(
        "未预期异常",
        extra={
            "event": "error",
            "kind": "unhandled",
            "status": 500,
            "method": request.method,
            "path": request.url.path,
        },
    )

    content = {
        "error": {
            "code": "INTERNAL_ERROR",
            "message": "服务器内部错误",
        }
    }

    if IS_DEBUG:
        content["error"]["detail"] = str(exc)

    return JSONResponse(status_code=500, content=content)
