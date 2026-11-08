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
    echo=True,
    connect_args={"ssl": DB_SSL},
)
AsyncSessionLocal = async_sessionmaker(engine, expire_on_commit=False)