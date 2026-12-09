from langchain_openai import ChatOpenAI
from langchain_core.language_models.fake_chat_models import FakeListChatModel

from sqlalchemy.orm import  Mapped, mapped_column,relationship
from src.database import Base
from datetime import datetime
from sqlalchemy import DateTime, ForeignKey, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB

import src.config as cfg
import os
from pathlib import Path
from functools import lru_cache

def get_llm(streaming=False):
    if os.getenv("MOCK_LLM") == "1":
        return FakeListChatModel(responses=["压测环境测试性能专用"])

    return ChatOpenAI(
        model=cfg.Model,
        api_key=cfg.DeepSeek_API_Key,
        base_url=cfg.DeepSeek_API_URL,
        temperature=0.7,
        streaming=streaming,
        timeout=60,
        max_retries=2,
        extra_body={"thinking":{"type":"disabled"}}
    )




class FastEmbedEmbeddings:
    """用 ONNX Runtime 做 embedding，不加载 torch。

    为什么换：torch 常驻内存 500MB~1GB，2 核 2G 的服务器会被 OOM Kill。
    fastembed 走 onnxruntime，常驻只有 200~400MB；模型和向量维度完全一致
    （BAAI/bge-small-zh-v1.5，512 维），已入库的向量不需要重灌。

    接口与 langchain 的 Embeddings 保持一致：embed_query / embed_documents。
    """

    def __init__(self, model_name: str, cache_dir: str | None = None):
        from fastembed import TextEmbedding

        self._model = TextEmbedding(model_name=model_name, cache_dir=cache_dir)

    def embed_query(self, text: str) -> list[float]:
        return list(next(self._model.embed([text])))

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [list(v) for v in self._model.embed(texts)]

    # 兼容部分调用方直接把 embeddings 当函数用
    def __call__(self, text: str) -> list[float]:
        return self.embed_query(text)


def _fastembed_cache_dir() -> str:
    """缓存目录：容器内用 /app/.fastembed（挂载出来可复用），本地开发用项目下目录。"""
    env_dir = os.getenv("FASTEMBED_CACHE_PATH")
    if env_dir:
        path = Path(env_dir)
    elif Path("/app").exists():
        path = Path("/app/.fastembed")
    else:
        path = cfg.root_dir / ".fastembed"

    # 先判断再创建：镜像里预置的 /opt/fastembed 属于 root 且只读，
    # mkdir(exist_ok=True) 在只读文件系统上抛的是 PermissionError 而不是
    # FileExistsError，会直接把服务启动打挂。
    if not path.exists():
        path.mkdir(parents=True, exist_ok=True)
    return str(path)


@lru_cache(maxsize=1)
def embeddings():
    """Embedding 工厂：模型名可用 EMBEDDING_MODEL 覆盖。

    默认用 HuggingFace 仓库名（构建时已预置到镜像，运行时不联网），
    离线部署时把 EMBEDDING_MODEL 指到本地模型目录即可。

    加了 lru_cache：embedding 模型对象只创建一次并常驻，避免调用方
    每调一次 embeddings() 就多加载一份模型（内存翻倍）。
    """
    model_name = os.getenv("EMBEDDING_MODEL", cfg.embedding_model)
    return FastEmbedEmbeddings(model_name=model_name, cache_dir=_fastembed_cache_dir())

class AiUser(Base):
    __tablename__ = "ai_users"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    api_key: Mapped[str | None] = mapped_column(Text, nullable=True)
    password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(20), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    chat_sessions: Mapped[list["ChatSession"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )


class ChatSession(Base):
    __tablename__ = "chat_sessions"
    __table_args__ = (
        UniqueConstraint("user_id", "session_key", name="uq_chat_sessions_user_session"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    session_key: Mapped[str] = mapped_column(String(64), index=True)
    title: Mapped[str] = mapped_column(String(128), default="新对话")
    user_id: Mapped[int] = mapped_column(
        ForeignKey("ai_users.id", ondelete="CASCADE"), index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    user: Mapped["AiUser"] = relationship(back_populates="chat_sessions")
    messages: Mapped[list["ChatMessage"]] = relationship(
        back_populates="session", cascade="all, delete-orphan", order_by="ChatMessage.id"
    )


class ChatMessage(Base):
    __tablename__ = "chat_messages"

    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[int] = mapped_column(
        ForeignKey("chat_sessions.id", ondelete="CASCADE"), index=True
    )
    role: Mapped[str] = mapped_column(String(16))
    content: Mapped[str] = mapped_column(Text, default="")
    extra: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    session: Mapped["ChatSession"] = relationship(back_populates="messages")