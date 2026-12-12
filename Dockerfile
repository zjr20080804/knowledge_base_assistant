FROM python:3.12-slim

WORKDIR /app

# ── 运行用户 + 模型目录 ──
# 容器默认以 root 运行，这里降到非特权用户（pip 安装需要 root，所以放前面）
# 模型不进镜像，由运行时挂载提供（见 docker-compose.yml 的 volumes）
# 这里只建空目录，避免“挂载缺失”时路径不存在的怪异报错；
# 真正的存在性校验由 src/rag_factory.py 在启动时完成（fail fast）
RUN useradd -r -u 1000 -m -d /home/appuser appuser \
 && mkdir -p /app/local_model /app/local_reranker

# ── 依赖层：改 requirements 只重建从这里往后的层 ──
COPY requirements.txt ./

# CPU 版 torch：只锁大版本，不锁死小版本（锁死的小版本一升级就装不上）
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install "torch>=2.0,<3" --index-url https://download.pytorch.org/whl/cpu

ENV PIP_INDEX_URL=https://mirrors.ustc.edu.cn/pypi/simple

# requirements.txt（带 hash 锁定）+ 补充依赖，合并成一条以减少层数
# 注意：requirements.txt 是 hash 锁定的，pyproject 里有但没进锁文件的包必须在这里显式补
# asyncpg              PostgreSQL 异步驱动
# psycopg[binary]      psycopg3 驱动（src/retrieval/pg_vector.py 直接 import）
# greenlet             SQLAlchemy asyncio 的必需依赖（属于可选 extra）
# mcp / adapters       MCP 客户端
# alembic              数据库迁移
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install -r requirements.txt \
 && pip install \
        asyncpg==0.32.0 \
        "psycopg[binary]==3.3.8" \
        pgvector==0.5.1 \
        greenlet==3.5.6 \
        mcp==1.30.0 \
        langchain-mcp-adapters==0.3.2 \
        alembic==1.20.1 \
        aiohttp==3.14.4 \
        pyasn1==0.6.5 \
        soupsieve==4.0.0 \
        certifi==2026.10.18 \
        filelock==4.2.1 \
        nbconvert==7.17.2 \
        oauthlib==4.0.1 \
        fastembed

# 构建期就把 ONNX embedding 模型打进镜像（约 120MB）：
# 运行时不联网、启动更快，2G 内存的机器也不会因为加载 torch 而 OOM
ENV HF_ENDPOINT=https://hf-mirror.com
RUN python -c "from fastembed import TextEmbedding; TextEmbedding(model_name='BAAI/bge-small-zh-v1.5', cache_dir='/opt/fastembed')"
# 上面这步以 root 写入，而容器以 uid 1000 运行：
# 不改属主的话，hf_hub 运行时想更新 trees/*.json 会报
# "Ignoring corrupted tree cache file ... Permission denied"，每次启动一条 WARNING
RUN chown -R 1000:1000 /opt/fastembed
ENV FASTEMBED_CACHE_PATH=/opt/fastembed

# tiktoken 的 BPE 词表同样在“导入时”下载（src/tools.py 顶部就调用了 get_encoding）。
# 不预置的话：容器一启动就要联网，断网/代理异常时整个服务起不来。
# 这里在构建期下载一次，运行期直接读本地缓存。
ENV TIKTOKEN_CACHE_DIR=/opt/tiktoken
RUN python -c "import tiktoken; tiktoken.get_encoding('cl100k_base')" \
 && chown -R 1000:1000 /opt/tiktoken

# ── 工具层：MCP 文件服务器 ──
COPY --chown=appuser:appuser mcp/ ./mcp/

# ── 代码层：最常改，放最后 ──
COPY --chown=appuser:appuser src/ ./src/

# alembic 配置与迁移脚本：不 COPY 进镜像的话，容器内执行迁移会报
# "No config file 'alembic.ini' found" 或 "Path doesn't exist: /app/alembic"
COPY --chown=appuser:appuser alembic.ini ./
COPY --chown=appuser:appuser alembic/ ./alembic/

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

# --no-access-log：访问日志由应用中间件输出（结构化 JSON），
# 关掉 uvicorn 自带的纯文本版本，避免两种格式混在一起
CMD ["uvicorn", "src.api.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
