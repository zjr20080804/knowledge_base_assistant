import logging
import os
import sys


from src.config import root_dir



LOG_DIR = root_dir / "logs"
LOG_DIR.mkdir(exist_ok=True)
LOG_FILE = LOG_DIR / "app.log"



LOG_FORMAT = "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"
DATE_FORMAT = "%Y-%m-%d %H:%M:%S"



def _level_from_env(default: int = logging.INFO) -> int:
    """从 LOG_LEVEL 环境变量取级别，非法值回落到 default。

    支持 DEBUG / INFO / WARNING / ERROR / CRITICAL（大小写不敏感）。
    这样临时排查时不用改代码、不用重建镜像，改 compose 里的环境变量即可。
    """
    raw = os.getenv("LOG_LEVEL", "").strip().upper()
    if not raw:
        return default
    resolved = logging.getLevelName(raw)
    return resolved if isinstance(resolved, int) else default



def setup_logging(level: int | None = None):
    # 显式传 level 优先；没传则读 LOG_LEVEL，最后回落 INFO
    if level is None:
        level = _level_from_env(logging.INFO)

    formatter = logging.Formatter(LOG_FORMAT, datefmt=DATE_FORMAT)

    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setFormatter(formatter)

    file_handler = logging.FileHandler(LOG_FILE, encoding="utf-8")
    file_handler.setFormatter(formatter)

    root_logger = logging.getLogger()
    root_logger.setLevel(level)

    root_logger.handlers.clear()

    root_logger.addHandler(console_handler)
    root_logger.addHandler(file_handler)

    # 保留访问日志，便于排查“请求到底有没有进来”
    logging.getLogger("uvicorn.access").setLevel(logging.INFO)
    logging.getLogger("httpx").setLevel(logging.WARNING)

    logger.info("日志级别: %s", logging.getLevelName(level))



logger = logging.getLogger("kb_assistant")
