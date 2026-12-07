import os
import re

from langchain_community.retrievers import BM25Retriever

from src.config import (
    ENABLE_RERANK,
    Retrieval_k,
    VECTOR_BACKEND,
    VECTOR_DB_URL,
    VECTOR_TABLE,
    rerank_model_dir,
    vectorstore_dir,
)
from src.embedding import create_vectorstore, load_vectorstore
from src.loader_splitter import load_split
from src.model import embeddings
from src.retrieval.pg_vector import PgVectorRetriever
from src.retrieval.rerank import RerankRetriever
from src.api.logger import logger


def zh_bigram_tokens(text: str) -> list[str]:
    """中文没有空格，用二字组当 token，避免 BM25 把整句当一个词。"""
    text = re.sub(r"\s+", "", text)
    return [text[i:i + 2] for i in range(len(text) - 1)]


def hybrid_retrieve(question, vector_retriever, bm25_retriever, k: int = 6, rrf_k: int = 60):

    scores = {}
    doc_map = {}
    for retriever in (vector_retriever, bm25_retriever):
        for rank, doc in enumerate(retriever.invoke(question)):
            key = doc.page_content
            scores[key] = scores.get(key, 0.0) + 1.0 / (rrf_k + rank + 1)
            doc_map.setdefault(key, doc)

    top_keys = sorted(scores, key=scores.get, reverse=True)[:k]
    return [doc_map[key] for key in top_keys]


class HybridRetriever:

    def __init__(self, vector_retriever, bm25_retriever, k: int = 6, rrf_k: int = 60):
        self.vector_retriever = vector_retriever
        self.bm25_retriever = bm25_retriever
        self.k = k
        self.rrf_k = rrf_k

    def invoke(self, question):
        return hybrid_retrieve(
            question, self.vector_retriever, self.bm25_retriever,
            k=self.k, rrf_k=self.rrf_k,
        )

    def retrieve(self, question, k: int):
        """给重排用：多召回一些候选。"""
        return hybrid_retrieve(
            question, self.vector_retriever, self.bm25_retriever,
            k=k, rrf_k=self.rrf_k,
        )


def build_retriever():
    logger.info(
        "loader.start",
        extra={"event": "lifecycle", "stage": "startup", "component": "loader"},
    )
    chunks = load_split()

    if VECTOR_BACKEND == "pg":
        logger.info(
            "vectorstore.ready",
            extra={
                "event": "lifecycle",
                "component": "vectorstore",
                "backend": "pg",
                "table": VECTOR_TABLE,
            },
        )
        vector_retriever = PgVectorRetriever(
            conninfo=VECTOR_DB_URL,
            embeddings=embeddings(),
            table=VECTOR_TABLE,
            k=Retrieval_k,
        )
    else:
        logger.info(
            "vectorstore.load",
            extra={
                "event": "lifecycle",
                "component": "vectorstore",
                "backend": "chroma",
                "action": "load_or_create",
            },
        )
        if not os.path.exists(vectorstore_dir):
            logger.info(
                "vectorstore.create",
                extra={
                    "event": "lifecycle",
                    "component": "vectorstore",
                    "action": "first_run_create",
                },
            )
            vectorstore = create_vectorstore(chunks)
        else:
            logger.info(
                "vectorstore.load",
                extra={
                    "event": "lifecycle",
                    "component": "vectorstore",
                    "action": "load_existing",
                },
            )
            vectorstore = load_vectorstore()
        vector_retriever = vectorstore.as_retriever(search_kwargs={"k": Retrieval_k})

    bm25_retriever = BM25Retriever.from_documents(chunks, preprocess_func=zh_bigram_tokens)
    bm25_retriever.k = Retrieval_k

    retriever = HybridRetriever(vector_retriever, bm25_retriever, k=Retrieval_k)

    if ENABLE_RERANK:
        # 启动时校验模型是否真的在，避免“启动成功、首个请求才 500”的假健康
        if not os.path.exists(os.path.join(str(rerank_model_dir), "config.json")):
            raise RuntimeError(
                f"ENABLE_RERANK=true 但重排模型不存在: {rerank_model_dir}"
                "（请用 WITH_RERANK=true 构建镜像，或挂载模型目录）"
            )
        logger.info(
            "reranker.enabled",
            extra={"event": "lifecycle", "component": "reranker", "enabled": True},
        )
        retriever = RerankRetriever(
            retriever,
            model_path=str(rerank_model_dir),
            candidates=Retrieval_k * 3,
            k=Retrieval_k,
        )

    logger.info(
        "retriever.ready",
        extra={
            "event": "lifecycle",
            "component": "retriever",
            "chunks": len(chunks),
            "rerank": ENABLE_RERANK,
        },
    )
    return retriever, chunks