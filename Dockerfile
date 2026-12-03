FROM python:3.12-slim

WORKDIR /app

# ── 运行用户：容器默认以 root 运行，这里降到非特权用户 ──
# 必须在所有 pip install 之后才能切换身份（安装需要写系统目录）
RUN useradd -r -u 1000 -m -d /home/appuser appuser

# ── 模型层：体积最大（reranker 约 2.2 GB）、几乎不变，放最前面 ──
# 这样改依赖或改代码时，这些层永远命中缓存，不会每次重建。
COPY local_model/ /app/local_model/

# reranker 是可选的：默认不打包，需要时 --build-arg WITH_RERANK=true
# 用 bind mount 从构建上下文取文件，避免 COPY→rm 那种“垃圾仍留在层里”的写法
ARG WITH_RERANK=false
RUN --mount=type=bind,source=local_reranker,target=/tmp/reranker \
    if [ "$WITH_RERANK" = "true" ]; then \
        cp -r /tmp/reranker /app/local_reranker; \
    else \
        mkdir -p /app/local_reranker; \
    fi

# ── 依赖层：改 requirements 只重建从这里往后的层 ──
COPY requirements.txt ./

# CPU 版 torch：只锁大版本，不锁死小版本（锁死的小版本一升级就装不上）
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install "torch>=2.0,<3" --index-url https://download.pytorch.org/whl/cpu

ENV PIP_INDEX_URL=https://mirrors.ustc.edu.cn/pypi/simple

# requirements.txt（带 hash 锁定）+ 补充依赖，合并成一条以减少层数
# asyncpg              PostgreSQL 异步驱动
# greenlet             SQLAlchemy asyncio 的必需依赖（属于可选 extra）
# mcp / adapters       MCP 客户端
# alembic              数据库迁移
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install -r requirements.txt \
 && pip install \
        asyncpg==0.32.0 \
        pgvector==0.5.1 \
        greenlet==3.5.6 \
        mcp==1.30.0 \
        langchain-mcp-adapters==0.3.2 \
        alembic==1.20.1

# ── 工具层：MCP 文件服务器 ──
COPY --chown=appuser:appuser mcp/ ./mcp/

# ── 代码层：最常改，放最后 ──
COPY --chown=appuser:appuser src/ ./src/

# alembic 配置：不 COPY 进镜像的话，容器内执行迁移会报
# "No config file 'alembic.ini' found"
COPY --chown=appuser:appuser alembic.ini ./

# 注意：ENV 的 key 和 value 之间只能是空格或等号，不能两边都写。
# 写成 "ENV HF_HUB_OFFLINE = 1" 会让值变成字符串 "= 1"，离线模式静默失效。
ENV HF_HUB_OFFLINE=1 \
    HOME=/home/appuser \
    PYTHONUNBUFFERED=1 \
    TZ=Asia/Shanghai

# 运行时要写的目录，属主必须是 appuser（日志、上传文件、本地向量库）
RUN mkdir -p /app/logs /app/data /app/chroma_db \
 && chown -R appuser:appuser /app/logs /app/data /app/chroma_db

# 用数字 UID 而不是用户名：某些平台（如 OpenShift）会忽略镜像里的用户名
USER 1000

CMD ["uvicorn", "src.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
