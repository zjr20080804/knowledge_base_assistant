"""PostgreSQL + pgvector 向量检索器。

同步实现，供上层用 asyncio.to_thread 调用（和原来的 Chroma retriever 接口一致）。
"""
from __future__ import annotations

import logging

import numpy as np
import psycopg
from langchain_core.documents import Document
from pgvector.psycopg import register_vector

logger = logging.getLogger(__name__)


class PgVectorRetriever:
    def __init__(self, conninfo: str, embeddings, table: str, k: int = 6):
        if not table.isidentifier():
            raise ValueError(f"非法表名: {table}")
        self.conninfo = conninfo
        self.embeddings = embeddings
        self.table = table
        self.k = k

    def invoke(self, question: str) -> list[Document]:
        vector = np.asarray(self.embeddings.embed_query(question), dtype=np.float32)

        with psycopg.connect(self.conninfo, connect_timeout=5) as conn:
            register_vector(conn)
            rows = conn.execute(
                f"SELECT content, metadata FROM {self.table} "
                f"ORDER BY embedding <=> %s LIMIT %s",
                (vector, self.k),
            ).fetchall()

        logger.debug("pgvector 检索到 %d 条", len(rows))
        return [
            Document(page_content=content, metadata=metadata or {})
            for content, metadata in rows
        ]
