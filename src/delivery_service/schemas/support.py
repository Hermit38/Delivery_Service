"""Pydantic-схемы запросов/ответов RAG-помощника службы поддержки."""

from pydantic import BaseModel, Field


class SupportAskRequest(BaseModel):
    """Вопрос пользователя службе поддержки."""

    question: str = Field(
        min_length=1,
        max_length=2000,
        description="Текст вопроса, например «Можно ли отправить ноутбук?»",
        examples=["Какие ограничения на вес посылки?"],
    )


class SupportSource(BaseModel):
    """Фрагмент базы знаний, использованный при ответе."""

    section: str = Field(description="Раздел базы знаний")
    text: str = Field(description="Текст фрагмента")
    score: float = Field(description="Оценка релевантности векторного поиска (cosine)")


class SupportAnswerResponse(BaseModel):
    """Ответ RAG-помощника с источниками."""

    answer: str = Field(description="Сгенерированный LLM ответ на вопрос")
    sources: list[SupportSource] = Field(
        description="Найденные в базе знаний фрагменты, по которым построен ответ"
    )
