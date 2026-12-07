"""可选的检索结果重排。"""
from __future__ import annotations

import logging

from langchain_core.documents import Document

logger = logging.getLogger(__name__)


class RerankRetriever:
    """先多召回一些候选，再用 cross-encoder 重排取前 k。"""

    def __init__(self, base_retriever, model_path: str, candidates: int = 20, k: int = 6):
        self.base_retriever = base_retriever
        self.model_path = model_path
        self.candidates = candidates
        self.k = k
        self._model = None

    def _get_model(self):
        if self._model is None:
            from sentence_transformers import CrossEncoder

            logger.info(
                "reranker.load",
                extra={
                    "event": "lifecycle",
                    "component": "reranker",
                    "model_path": str(self.model_path),
                },
            )
            self._model = CrossEncoder(self.model_path, max_length=512)
        return self._model

    def invoke(self, question: str) -> list[Document]:
        if hasattr(self.base_retriever, "retrieve"):
            docs = self.base_retriever.retrieve(question, k=self.candidates)
        else:
            docs = self.base_retriever.invoke(question)

        if not docs:
            return []

        pairs = [(question, doc.page_content) for doc in docs]
        scores = self._get_model().predict(pairs, batch_size=8, show_progress_bar=False)
        order = sorted(range(len(docs)), key=lambda i: -float(scores[i]))
        return [docs[i] for i in order[: self.k]]
