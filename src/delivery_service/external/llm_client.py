"""Клиент LLM-провайдера (Groq, OpenAI-совместимый API) для RAG-помощника.

LLM создаётся один раз в lifespan. HTTP-вызовы идут через общий httpx-клиент
приложения (пул соединений из app.state), свой пул не создаётся.

Если LLM_API_KEY не задан, возвращается None — приложение стартует,
а RAG-эндпоинт ответит 503 (см. services/rag.py).
"""

import httpx
from llama_index.llms.openai_like import OpenAILike

from delivery_service.core.config import settings
from delivery_service.core.logging import get_logger

logger = get_logger(__name__)


def create_llm(http_client: httpx.AsyncClient) -> OpenAILike | None:
    """Создать LLM-клиент OpenAI-совместимого провайдера.

    Args:
        http_client: общий httpx-клиент приложения (пул из lifespan).

    Returns:
        None, если LLM_API_KEY не задан (RAG не настроен).
    """
    if not settings.llm_api_key:
        logger.warning("llm_not_configured", reason="LLM_API_KEY не задан")
        return None

    return OpenAILike(
        model=settings.llm_model,
        api_base=settings.llm_base_url,
        api_key=settings.llm_api_key,
        is_chat_model=True,
        temperature=0.2,
        timeout=60,
        max_retries=1,
        async_http_client=http_client,
    )
