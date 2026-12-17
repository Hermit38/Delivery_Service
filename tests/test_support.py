"""Тесты RAG-помощника службы поддержки (Этап 6, пп. 29-31).

Эндпоинт POST /support/ask: вопрос → эмбеддинг → векторный поиск в Qdrant
→ контекст в LLM → ответ. Qdrant и эмбеддинги — реальные (тестовая
коллекция knowledge_base_test, изоляция как у остальных ресурсов),
LLM замокана (CustomLLM с фиксированным ответом) — внешний API Groq
в тестах не вызывается.
"""

import asyncio
from collections.abc import AsyncIterator

import httpx
import pytest
from httpx import AsyncClient
from llama_index.core.llms import CompletionResponse, CustomLLM, LLMMetadata
from llama_index.core.llms.llm import LLM
from llama_index.core.schema import TextNode
from llama_index.vector_stores.qdrant import QdrantVectorStore
from openai import APIError as OpenAIAPIError
from qdrant_client.models import Distance, VectorParams

from delivery_service.core.config import settings

KB_FRAGMENTS = [
    (
        "1. ОБЩИЕ ПРАВИЛА ОТПРАВКИ",
        "1.2. Максимальный вес одной посылки — 20 кг. Посылки тяжелее 20 кг "
        "не принимаются к отправке и должны быть разделены на несколько.",
    ),
    (
        "2. ТАМОЖЕННЫЕ ПРАВИЛА",
        "2.2. Беспошлинный лимит для международных посылок — 200 евро на одну "
        "посылку. При превышении начисляется пошлина 15% от суммы превышения.",
    ),
]


class FakeLLM(CustomLLM):
    """Заглушка LLM: фиксированный ответ, запоминает последний промпт."""

    answer: str = "Заглушка ответа помощника."
    fail: bool = False
    last_prompt: str = ""

    @property
    def metadata(self) -> LLMMetadata:
        return LLMMetadata()

    def complete(self, prompt: str, **kwargs: object) -> CompletionResponse:
        self.last_prompt = prompt
        return CompletionResponse(text=self.answer)

    async def acomplete(self, prompt: str, **kwargs: object) -> CompletionResponse:
        if self.fail:
            raise OpenAIAPIError(
                "provider down",
                request=httpx.Request("POST", "http://llm.local/chat/completions"),
                body=None,
            )
        self.last_prompt = prompt
        return CompletionResponse(text=self.answer)

    def stream_complete(self, prompt: str, **kwargs: object) -> AsyncIterator[CompletionResponse]:  # type: ignore[override]
        yield CompletionResponse(text=self.answer)


def _set_llm(llm: LLM | None) -> LLM | None:
    """Подменить LLM в app.state, вернуть оригинал для восстановления."""
    from delivery_service.main import app

    original = app.state.llm
    app.state.llm = llm
    return original


def _restore_llm(original: LLM | None) -> None:
    from delivery_service.main import app

    app.state.llm = original


@pytest.fixture()
async def knowledge_base(client: AsyncClient) -> AsyncIterator[None]:
    """Проиндексировать тестовые фрагменты в тестовую коллекцию Qdrant.

    Эмбеддинги считаются той же моделью, что использует RAG-поиск
    (из app.state) — векторный поиск идёт по-настоящему.
    После теста коллекция удаляется.
    """
    from delivery_service.main import app

    qdrant = app.state.qdrant
    embed_model = app.state.embedding_model
    collection = settings.qdrant_knowledge_collection

    texts = [text for _, text in KB_FRAGMENTS]
    embeddings = [await asyncio.to_thread(embed_model.get_text_embedding, text) for text in texts]
    await qdrant.create_collection(
        collection_name=collection,
        vectors_config=VectorParams(size=len(embeddings[0]), distance=Distance.COSINE),
    )
    nodes = [
        TextNode(text=text, metadata={"section": section}, embedding=embedding)
        for (section, _), text, embedding in zip(KB_FRAGMENTS, texts, embeddings, strict=True)
    ]
    vector_store = QdrantVectorStore(aclient=qdrant, collection_name=collection)
    await vector_store.async_add(nodes)

    yield

    await qdrant.delete_collection(collection)


async def test_support_ask_success(client: AsyncClient, knowledge_base: None) -> None:
    """Успешный ответ: 200, ответ LLM и источники из векторного поиска."""
    fake = FakeLLM(answer="Максимальный вес посылки — 20 кг.")
    original = _set_llm(fake)
    try:
        response = await client.post(
            "/support/ask", json={"question": "Какой максимальный вес посылки?"}
        )
    finally:
        _restore_llm(original)

    assert response.status_code == 200, response.text
    data = response.json()
    assert data["answer"] == "Максимальный вес посылки — 20 кг."
    assert len(data["sources"]) > 0

    top = data["sources"][0]
    assert top["section"] == "1. ОБЩИЕ ПРАВИЛА ОТПРАВКИ"
    assert "20 кг" in top["text"]
    assert top["score"] > 0


async def test_support_ask_context_passed_to_llm(client: AsyncClient, knowledge_base: None) -> None:
    """Найденные фрагменты базы знаний попадают в промпт LLM."""
    fake = FakeLLM()
    original = _set_llm(fake)
    try:
        response = await client.post(
            "/support/ask", json={"question": "Какой лимит беспошлинного ввоза?"}
        )
    finally:
        _restore_llm(original)

    assert response.status_code == 200, response.text
    # В промпте — найденный релевантный фрагмент и сам вопрос
    assert "200 евро" in fake.last_prompt
    assert "лимит" in fake.last_prompt


async def test_support_ask_llm_not_configured(client: AsyncClient) -> None:
    """LLM не настроен (нет ключа) — 503 в едином формате ошибки."""
    original = _set_llm(None)
    try:
        response = await client.post("/support/ask", json={"question": "Любой вопрос"})
    finally:
        _restore_llm(original)

    assert response.status_code == 503, response.text
    error = response.json()["error"]
    assert error["code"] == "service_unavailable"
    assert "LLM" in error["message"]


async def test_support_ask_llm_provider_error(client: AsyncClient, knowledge_base: None) -> None:
    """Сбой LLM-провайдера — 502 в едином формате ошибки."""
    original = _set_llm(FakeLLM(fail=True))
    try:
        response = await client.post("/support/ask", json={"question": "Любой вопрос"})
    finally:
        _restore_llm(original)

    assert response.status_code == 502, response.text
    assert response.json()["error"]["code"] == "bad_gateway"


async def test_support_ask_knowledge_base_not_indexed(client: AsyncClient) -> None:
    """Коллекция базы знаний не создана — 503 с подсказкой про индексацию."""
    from delivery_service.main import app

    collection = settings.qdrant_knowledge_collection
    if await app.state.qdrant.collection_exists(collection):
        await app.state.qdrant.delete_collection(collection)

    original = _set_llm(FakeLLM())
    try:
        response = await client.post("/support/ask", json={"question": "Любой вопрос"})
    finally:
        _restore_llm(original)

    assert response.status_code == 503, response.text
    error = response.json()["error"]
    assert error["code"] == "service_unavailable"
    assert "load_knowledge_base" in error["message"]


async def test_support_ask_validation_error(client: AsyncClient) -> None:
    """Пустой и слишком длинный вопрос — 422 в едином формате."""
    response = await client.post("/support/ask", json={"question": ""})
    assert response.status_code == 422, response.text
    assert response.json()["error"]["code"] == "validation_error"

    response = await client.post("/support/ask", json={"question": "x" * 2001})
    assert response.status_code == 422, response.text
    assert response.json()["error"]["code"] == "validation_error"
