"""Роуты RAG-помощника службы поддержки."""

from fastapi import APIRouter

from delivery_service.api.deps import RagServiceDep
from delivery_service.schemas import SupportAnswerResponse, SupportAskRequest

router = APIRouter(prefix="/support", tags=["support"])


@router.post(
    "/ask",
    response_model=SupportAnswerResponse,
    summary="Задать вопрос помощнику службы поддержки (RAG)",
)
async def ask_support(payload: SupportAskRequest, service: RagServiceDep) -> SupportAnswerResponse:
    """Ответ на вопрос пользователя по базе знаний.

    Вопрос векторизуется, по нему ищутся релевантные фрагменты базы знаний
    (правила таможни и доставки) в Qdrant, найденный контекст передаётся
    в LLM для генерации ответа. В ответе — текст ответа и использованные
    фрагменты базы знаний.
    """
    return await service.ask(payload.question)
