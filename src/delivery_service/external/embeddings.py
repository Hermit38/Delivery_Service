"""Локальные эмбеддинги fastembed (ONNX, CPU) с адаптером под LlamaIndex.

У Groq нет API эмбеддингов, поэтому векторизация вопросов и базы знаний
выполняется локально, без внешних ключей. Модель мультиязычная (база
знаний на русском), веса скачиваются один раз в кэш (FASTEMBED_CACHE_PATH
или ~/.cache/fastembed).

Модель создаётся один раз в lifespan и переиспользуется — и скриптом
индексации (scripts/load_knowledge_base.py), и RAG-сервисом.
"""

import asyncio

from fastembed import TextEmbedding
from llama_index.core.base.embeddings.base import BaseEmbedding
from llama_index.core.bridge.pydantic import PrivateAttr

from delivery_service.core.config import settings


def create_text_embedding() -> TextEmbedding:
    """Создать fastembed-модель (при первом запуске скачает веса в кэш)."""
    return TextEmbedding(model_name=settings.embedding_model)


class FastEmbedEmbedding(BaseEmbedding):
    """Адаптер fastembed под интерфейс BaseEmbedding LlamaIndex.

    Синхронные вызовы ONNX-модели блокирующие — асинхронный метод
    выносит их в thread pool, чтобы не стопорить event loop.
    """

    _model: TextEmbedding = PrivateAttr()

    def __init__(self, model: TextEmbedding, **kwargs: object) -> None:
        super().__init__(model_name=settings.embedding_model, **kwargs)
        self._model = model

    @classmethod
    def class_name(cls) -> str:
        return "FastEmbedEmbedding"

    def _get_query_embedding(self, query: str) -> list[float]:
        return next(iter(self._model.query_embed(query))).tolist()

    def _get_text_embedding(self, text: str) -> list[float]:
        return next(iter(self._model.embed(text))).tolist()

    async def _aget_query_embedding(self, query: str) -> list[float]:
        return await asyncio.to_thread(self._get_query_embedding, query)
