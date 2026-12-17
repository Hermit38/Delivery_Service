"""Загрузка базы знаний в Qdrant — индексация для RAG-помощника (этап 6, п. 29).

Чанкинг: файл data/knowledge_base.txt разбит на разделы маркерами `=====`;
каждый раздел режется SentenceSplitter'ом (LlamaIndex) на чанки ~600 символов
с перекрытием 100. Эмбеддинги — локальная fastembed-модель (та же, что и
в RAG-поиске, см. external/embeddings.py). Коллекция Qdrant пересоздаётся
при каждом запуске.

Запуск с хоста (нужен поднятый docker-стек):
    poetry run python scripts/load_knowledge_base.py
"""

import re
from pathlib import Path

from llama_index.core import Document, StorageContext, VectorStoreIndex
from llama_index.core.node_parser import SentenceSplitter
from llama_index.vector_stores.qdrant import QdrantVectorStore
from qdrant_client import QdrantClient
from qdrant_client.models import Distance, VectorParams

from delivery_service.core.config import settings
from delivery_service.core.logging import get_logger, setup_logging
from delivery_service.external.embeddings import FastEmbedEmbedding, create_text_embedding

logger = get_logger(__name__)

KNOWLEDGE_BASE_PATH = Path(__file__).resolve().parent.parent / "data" / "knowledge_base.txt"
CHUNK_SIZE = 600
CHUNK_OVERLAP = 100


def split_sections(text: str) -> list[tuple[str, str]]:
    """Разбить базу знаний на разделы по маркерам `=====`.

    Разметка файла: строка `=====`, заголовок раздела, строка `=====`,
    текст раздела. Возвращает пары (заголовок, текст).
    """
    pieces = [p.strip() for p in re.split(r"^={10,}\s*$", text, flags=re.MULTILINE)]
    pieces = [p for p in pieces if p]
    # pieces[0] — шапка файла (название базы знаний), далее пары (заголовок, текст)
    sections = list(zip(pieces[1::2], pieces[2::2], strict=True))
    logger.info("knowledge_base_sections", count=len(sections))
    return sections


def build_documents(sections: list[tuple[str, str]]) -> list[Document]:
    """Собрать документы LlamaIndex: раздел → документ с метаданными."""
    return [Document(text=body, metadata={"section": title}) for title, body in sections]


def main() -> None:
    setup_logging(settings.log_level, json_format=not settings.debug)

    text = KNOWLEDGE_BASE_PATH.read_text(encoding="utf-8")
    documents = build_documents(split_sections(text))

    splitter = SentenceSplitter(chunk_size=CHUNK_SIZE, chunk_overlap=CHUNK_OVERLAP)
    nodes = splitter.get_nodes_from_documents(documents)
    logger.info("knowledge_base_chunks", count=len(nodes))

    embed_model = FastEmbedEmbedding(create_text_embedding())
    probe = embed_model.get_text_embedding("probe")
    vector_size = len(probe)

    client = QdrantClient(url=settings.qdrant_url, timeout=10)
    collection = settings.qdrant_knowledge_collection
    if client.collection_exists(collection):
        client.delete_collection(collection)
        logger.info("knowledge_base_collection_recreated", collection=collection)
    client.create_collection(
        collection_name=collection,
        vectors_config=VectorParams(size=vector_size, distance=Distance.COSINE),
    )

    vector_store = QdrantVectorStore(client=client, collection_name=collection)
    storage_context = StorageContext.from_defaults(vector_store=vector_store)
    VectorStoreIndex(nodes, storage_context=storage_context, embed_model=embed_model)

    logger.info(
        "knowledge_base_indexed",
        collection=collection,
        chunks=len(nodes),
        vector_size=vector_size,
    )


if __name__ == "__main__":
    main()
