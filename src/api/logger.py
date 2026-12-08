"""日志：统一输出 JSON（一行一条），自动附加 request_id。

信封字段（每条日志都有）：
    ts / level / service / event / request_id / logger / msg
正文字段（按 event 不同，由调用方通过 extra= 传入）：
    method / path / status / latency_ms / code / kind / rows …

用法：
    logger.info("request", extra={"event": "access", "method": "GET", "path": "/ready",
                                  "status": 200, "latency_ms": 3.2})
"""
import json
import logging
import os
import sys
from datetime import datetime
from logging.handlers import RotatingFileHandler

from src.api.context import get_request_id
from src.config import root_dir


LOG_DIR = root_dir / "logs"
LOG_DIR.mkdir(exist_ok=True)
LOG_FILE = LOG_DIR / "app.log"

# 服务名：以后多服务时用来区分日志来源
SERVICE_NAME = os.getenv("SERVICE_NAME", "kb-app")

# LogRecord 自带的属性，不当作“正文字段”输出
_RESERVED = {
    "name", "msg", "args", "levelname", "levelno", "pathname", "filename",
    "module", "exc_info", "exc_text", "stack_info", "lineno", "funcName",
    "created", "msecs", "relativeCreated", "thread", "threadName",
    "processName", "process", "taskName", "message", "asctime", "request_id",
}


class JsonFormatter(logging.Formatter):
    """把一条日志渲染成单行 JSON。"""

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": datetime.fromtimestamp(record.created).astimezone().isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "service": SERVICE_NAME,
            "event": getattr(record, "event", "-"),
            "request_id": getattr(record, "request_id", None) or get_request_id(),
            "logger": record.name,
            "msg": record.getMessage(),
        }

        # 正文：调用方通过 extra= 传进来的字段
        for key, value in record.__dict__.items():
            if key in _RESERVED or key in payload or key.startswith("_"):
                continue
            payload[key] = value

        # 异常：整段堆栈塞进一个字段（json 会把它转义成 \n），保证仍然是一行
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        if record.stack_info:
            payload["stack"] = self.formatStack(record.stack_info)

        return json.dumps(payload, ensure_ascii=False, default=str)


class RequestIdFilter(logging.Filter):
    """给没有显式设置 request_id / event 的记录补上默认值。"""

    # 这些前缀属于框架/第三方库，它们的日志没有业务语义
    _THIRD_PARTY = ("uvicorn", "httpx", "httpcore", "mcp", "anyio", "asyncio", "sqlalchemy")

    def filter(self, record: logging.LogRecord) -> bool:
        if not getattr(record, "request_id", None):
            record.request_id = get_request_id()
        if not getattr(record, "event", None):
            # 我们自己的日志漏传 event 时记为 "app"，框架日志记为 "thirdparty"
            record.event = "thirdparty" if record.name.startswith(self._THIRD_PARTY) else "app"
        return True


def _level_from_env(default: int = logging.INFO) -> int:
    """从 LOG_LEVEL 取级别，非法值回落到 default（DEBUG/INFO/WARNING/ERROR/CRITICAL）。"""
    raw = os.getenv("LOG_LEVEL", "").strip().upper()
    if not raw:
        return default
    resolved = logging.getLevelName(raw)
    return resolved if isinstance(resolved, int) else default


def setup_logging(level: int | None = None) -> None:
    if level is None:
        level = _level_from_env(logging.INFO)

    formatter = JsonFormatter()
    request_filter = RequestIdFilter()

    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setFormatter(formatter)
    console_handler.addFilter(request_filter)

    # 单文件 10MB × (当前 + 2 个备份) = 上限约 30MB，和 docker json-file 的
    # 10m × 3 对齐：两边都不会无限增长，磁盘占用可预估
    file_handler = RotatingFileHandler(
        LOG_FILE,
        maxBytes=10 * 1024 * 1024,
        backupCount=2,
        encoding="utf-8",
    )
    file_handler.setFormatter(formatter)
    file_handler.addFilter(request_filter)

    root_logger = logging.getLogger()
    root_logger.setLevel(level)
    root_logger.handlers.clear()
    root_logger.addHandler(console_handler)
    root_logger.addHandler(file_handler)

    # 接管 uvicorn 的 logger：否则它会用自己的纯文本格式输出，
    # 和 JSON 混在一起，采集端就无法按行解析。
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        lg = logging.getLogger(name)
        lg.handlers.clear()
        lg.propagate = True

    logging.getLogger("uvicorn.error").setLevel(logging.INFO)
    # 访问日志由我们自己的中间件输出（结构化），uvicorn 的那份关掉
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
    # 第三方 HTTP 客户端：每次 LLM 调用都会打一条 INFO，太吵，压到 WARNING
    # 注意日志名可能是 httpx 也可能是 httpx2（取决于客户端实现），两个都压
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpx2").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)

    logger.info(
        "日志已初始化",
        extra={"event": "lifecycle", "stage": "logging", "log_level": logging.getLevelName(level),
               "service": SERVICE_NAME},
    )


logger = logging.getLogger("kb_assistant")
