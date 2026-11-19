r"""把 data/knowledge 的文档切块、向量化，写入 PostgreSQL + pgvector。

运行（项目 venv，cwd 为项目根目录）：
    .venv\Scripts\python.exe -m src.scripts.ingest_pgvector
"""
from __future__ import annotations

import sys

import psycopg
from psycopg.types.json import Jsonb

from src.config import VECTOR_DB_URL, VECTOR_TABLE
from src.loader_splitter import load_split
from src.model import embeddings

BATCH = 50


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")

    print("[ingest] 切分文档...")
    chunks = load_split()
    if not chunks:
        raise SystemExit("没有可入库的文档")

    print(f"[ingest] 共 {len(chunks)} 块，计算向量...")
    model = embeddings()
    vectors = model.embed_documents([c.page_content for c in chunks])
    dim = len(vectors[0])
    print(f"[ingest] 向量维度: {dim}")

    with psycopg.connect(VECTOR_DB_URL, connect_timeout=5) as conn:
        conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
        conn.execute(f"""
            CREATE TABLE IF NOT EXISTS {VECTOR_TABLE} (
                id        BIGSERIAL PRIMARY KEY,
                source    TEXT,
                chunk_idx INTEGER NOT NULL,
                content   TEXT NOT NULL,
                metadata  JSONB,
                embedding VECTOR({dim}) NOT NULL
            )
        """)
        conn.execute(f"TRUNCATE {VECTOR_TABLE} RESTART IDENTITY")

        with conn.cursor() as cur:
            for start in range(0, len(chunks), BATCH):
                batch_chunks = chunks[start:start + BATCH]
                batch_vectors = vectors[start:start + BATCH]
                cur.executemany(
                    f"INSERT INTO {VECTOR_TABLE} (source, chunk_idx, content, metadata, embedding) "
                    f"VALUES (%s, %s, %s, %s, %s)",
                    [
                        (
                            (chunk.metadata or {}).get("source"),
                            start + i,
                            chunk.page_content,
                            Jsonb(chunk.metadata or {}),
                            vec,
                        )
                        for i, (chunk, vec) in enumerate(zip(batch_chunks, batch_vectors))
                    ],
                )
        conn.commit()

        conn.execute(
            f"CREATE INDEX IF NOT EXISTS idx_{VECTOR_TABLE}_hnsw "
            f"ON {VECTOR_TABLE} USING hnsw (embedding vector_cosine_ops) "
            f"WITH (m = 16, ef_construction = 64)"
        )
        conn.commit()

        total = conn.execute(f"SELECT count(*) FROM {VECTOR_TABLE}").fetchone()[0]
        print(f"[ingest] 完成：{VECTOR_TABLE} 共 {total} 行")


if __name__ == "__main__":
    main()