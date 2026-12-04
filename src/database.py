from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase

from src.config import DATABASE_URL, DB_SSL

# 1. 全局唯一的 Base
class Base(DeclarativeBase):
    pass

# 2. 连接串来自 .env（由 src/config.py 读取）
# 3. 全局唯一的 Engine 和 Session 工厂
# Windows 下用户目录含中文时，asyncpg 默认尝试加载证书会报 OSError；本地库直连即可

engine = create_async_engine(
    DATABASE_URL,
    # 关闭 SQL 回显：/ready 每 10 秒一次 SELECT 1，开着会刷屏（一天两万多行）
    # 需要排查 SQL 时临时改成 True，或单独给 sqlalchemy.engine 调日志级别
    echo=False,
    # 取连接前先探活：数据库重启后池里的死连接会被自动丢弃重建
    pool_pre_ping=True,
    connect_args={"ssl": DB_SSL},
)
AsyncSessionLocal = async_sessionmaker(engine, expire_on_commit=False)