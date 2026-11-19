FROM python:3.12-slim

WORKDIR /app

# ── 模型层：体积最大（reranker 约 2.2 GB）、几乎不变，放最前面 ──
# 这样改依赖或改代码时，这两层永远命中缓存，不会每次重建。
COPY local_model/ /app/local_model/
COPY local_reranker/ /app/local_reranker/

# ── 依赖层：改 requirements 只重建从这里往后的层 ──
COPY requirements.txt ./

# 先装 CPU 版 torch（不锁版本：锁死的小版本号一升级就装不上）
RUN pip install --no-cache-dir torch --index-url https://download.pytorch.org/whl/cpu

ENV PIP_INDEX_URL=https://mirrors.ustc.edu.cn/pypi/simple
RUN pip install --no-cache-dir -r requirements.txt

# ── 补充依赖：requirements.txt 是带 hash 的锁定文件，新增包单独装 ──
# asyncpg              PostgreSQL 异步驱动
# greenlet             SQLAlchemy asyncio 的必需依赖（属于可选 extra）
# mcp / adapters       MCP 客户端
# alembic              数据库迁移
RUN pip install --no-cache-dir \
    asyncpg==0.32.0 \
    pgvector==0.5.1 \
    greenlet==3.5.6 \
    mcp==1.30.0 \
    langchain-mcp-adapters==0.3.2 \
    alembic==1.20.1

# ── 工具层：MCP 文件服务器 ──
COPY mcp/ ./mcp/

# ── 代码层：最常改，放最后 ──
COPY src/ ./src/

# 注意：ENV 的 key 和 value 之间只能是空格或等号，不能两边都写。
# 写成 "ENV HF_HUB_OFFLINE = 1" 会让值变成字符串 "= 1"，离线模式静默失效。
ENV HF_HUB_OFFLINE=1

CMD ["uvicorn", "src.api.main:app", "--host", "0.0.0.0", "--port", "8000"]