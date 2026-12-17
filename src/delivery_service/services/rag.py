"""RAG-помощник службы поддержки: ответы на вопросы по базе знаний.

Пайплайн построен на LlamaIndex (п. 31 плана):
вопрос → эмбеддинг (fastembed) → векторный поиск по коллекции Qdrant
→ top-k фрагментов как контекст → генерация ответа LLM (Groq) →
ответ + источники.
"""

from llama_index.core import PromptTemplate, VectorStoreIndex, get_response_synthesizer
from llama_index.core.base.embeddings.base import BaseEmbedding
from llama_index.core.llms.llm import LLM
from llama_index.core.query_engine import RetrieverQueryEngine
from llama_index.vector_stores.qdrant import QdrantVectorStore
from openai import APIError as OpenAIAPIError
from qdrant_client import AsyncQdrantClient
from qdrant_client.http.exceptions import ResponseHandlingException, UnexpectedResponse

from delivery_service.core.config import settings
from delivery_service.core.logging import get_logger
from delivery_service.schemas.support import SupportAnswerResponse, SupportSource

logger = get_logger(__name__)

QA_TEMPLATE = PromptTemplate(
    "Ты — помощник службы поддержки международной доставки «Delivery Service».\n"
    "Отвечай на вопрос пользователя только на основе контекста из базы знаний "
    "ниже. Отвечай кратко и по-русски. Если в контексте нет ответа на вопрос, "
    "честно скажи об этом — не выдумывай факты.\n"
    "---------------------\n"
    "{context_str}\n"
    "---------------------\n"
    "Вопрос: {query_str}\n"
    "Ответ:"
)


class RagNotConfiguredError(Exception):
    """RAG-помощник не настроен: нет ключа LLM или база знаний не проиндексирована."""


class LlmApiError(Exception):
    """Ошибка обращения к API LLM-провайдера."""


class RagService:
    """Ответы на вопросы пользователей по базе знаний (RAG)."""

    def __init__(
        self,
        qdrant: AsyncQdrantClient,
        embed_model: BaseEmbedding | None,
        llm: LLM | None,
    ) -> None:
        self._qdrant = qdrant
        self._embed_model = embed_model
        self._llm = llm

    async def ask(self, question: str) -> SupportAnswerResponse:
        """Ответить на вопрос: поиск контекста в Qdrant + генерация ответа LLM.

        Raises:
            RagNotConfiguredError: LLM не настроен, RAG отключён в процессе
                или коллекция базы знаний не создана (нужно запустить
                scripts/load_knowledge_base.py).
            LlmApiError: ошибка запроса к LLM-провайдеру.
        """
        if self._embed_model is None:
            raise RagNotConfiguredError(
                "RAG-помощник отключён в этом процессе (RAG_SUPPORT_ENABLED=false)"
            )
        if self._llm is None:
            raise RagNotConfiguredError("LLM-провайдер не настроен (не задан LLM_API_KEY)")

        vector_store = QdrantVectorStore(
            aclient=self._qdrant,
            collection_name=settings.qdrant_knowledge_collection,
        )
        index = VectorStoreIndex.from_vector_store(vector_store, embed_model=self._embed_model)
        engine = RetrieverQueryEngine(
            retriever=index.as_retriever(similarity_top_k=settings.rag_top_k),
            response_synthesizer=get_response_synthesizer(
                llm=self._llm, text_qa_template=QA_TEMPLATE
            ),
        )

        try:
            response = await engine.aquery(question)
        except (UnexpectedResponse, ResponseHandlingException) as exc:
            logger.warning("rag_retrieval_failed", error=str(exc))
            raise RagNotConfiguredError(
                "База знаний не проиндексирована: запустите scripts/load_knowledge_base.py"
            ) from exc
        except OpenAIAPIError as exc:
            logger.warning("llm_request_failed", error=str(exc))
            raise LlmApiError(f"Ошибка запроса к LLM-провайдеру: {exc}") from exc

        sources = [
            SupportSource(
                section=node.metadata.get("section", ""),
                text=node.get_content(),
                score=round(node.score or 0.0, 4),
            )
            for node in response.source_nodes
        ]
        logger.info("rag_answered", sources_count=len(sources))
        return SupportAnswerResponse(answer=str(response).strip(), sources=sources)
