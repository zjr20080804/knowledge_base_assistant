r"""初始化数据库表（新库首次使用）。

用 create_all 建出当前模型对应的表，然后由 alembic stamp head 标记版本。
运行：
    .venv\Scripts\python.exe -m src.scripts.init_db
"""
import asyncio

import src.model  # noqa: F401  注册模型
from src.database import Base, engine


async def main() -> None:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    print("表已创建")
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
