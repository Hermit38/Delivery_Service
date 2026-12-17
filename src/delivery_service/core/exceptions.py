"""Глобальные обработчики исключений — стандартизация ошибок API.

Единый формат ответа об ошибке:
    {"error": {"code": "...", "message": "...", "details": ...}}

В эндпоинтах try/except не используется: исключения поднимаются и
обрабатываются здесь централизованно.
"""

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError
from starlette.exceptions import HTTPException as StarletteHTTPException

from delivery_service.core.logging import get_logger
from delivery_service.services.rag import LlmApiError, RagNotConfiguredError

logger = get_logger(__name__)

_STATUS_CODES = {
    status.HTTP_400_BAD_REQUEST: "bad_request",
    status.HTTP_401_UNAUTHORIZED: "unauthorized",
    status.HTTP_403_FORBIDDEN: "forbidden",
    status.HTTP_404_NOT_FOUND: "not_found",
    status.HTTP_405_METHOD_NOT_ALLOWED: "method_not_allowed",
    status.HTTP_409_CONFLICT: "conflict",
    status.HTTP_422_UNPROCESSABLE_CONTENT: "validation_error",
}


def _error_response(
    status_code: int,
    code: str,
    message: str,
    details: object = None,
) -> JSONResponse:
    """Собрать ответ об ошибке в едином формате."""
    error: dict[str, object] = {"code": code, "message": message}
    if details is not None:
        error["details"] = details
    return JSONResponse(status_code=status_code, content={"error": error})


async def http_exception_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    """Обработка HTTPException, брошенных в эндпоинтах и сервисах."""
    code = _STATUS_CODES.get(exc.status_code, "http_error")
    if exc.status_code >= 500:
        logger.error("http_error", status=exc.status_code, detail=exc.detail, path=request.url.path)
    else:
        logger.warning(
            "http_error", status=exc.status_code, detail=exc.detail, path=request.url.path
        )
    return _error_response(exc.status_code, code, str(exc.detail))


async def validation_exception_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    """Ошибки валидации входных данных (pydantic) — 422."""
    details = [
        {"field": ".".join(str(loc) for loc in err["loc"]), "message": err["msg"]}
        for err in exc.errors()
    ]
    logger.warning("validation_error", path=request.url.path, errors=details)
    return _error_response(
        status.HTTP_422_UNPROCESSABLE_CONTENT,
        "validation_error",
        "Ошибка валидации входных данных",
        details,
    )


async def rag_not_configured_handler(request: Request, exc: RagNotConfiguredError) -> JSONResponse:
    """RAG-помощник не настроен (нет ключа LLM / не проиндексирована база) — 503."""
    logger.warning("rag_not_configured", path=request.url.path, error=str(exc))
    return _error_response(
        status.HTTP_503_SERVICE_UNAVAILABLE,
        "service_unavailable",
        str(exc),
    )


async def llm_api_error_handler(request: Request, exc: LlmApiError) -> JSONResponse:
    """Ошибка запроса к LLM-провайдеру — 502."""
    logger.error("llm_api_error", path=request.url.path, error=str(exc))
    return _error_response(
        status.HTTP_502_BAD_GATEWAY,
        "bad_gateway",
        "Сервис генерации ответов временно недоступен",
    )


async def sqlalchemy_exception_handler(request: Request, exc: SQLAlchemyError) -> JSONResponse:
    """Ошибки БД — 500, детали наружу не отдаём."""
    logger.exception("database_error", path=request.url.path, error=str(exc))
    return _error_response(
        status.HTTP_500_INTERNAL_SERVER_ERROR,
        "database_error",
        "Ошибка базы данных",
    )


async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """Catch-all для непредвиденных исключений — 500."""
    logger.exception("unhandled_error", path=request.url.path, error=str(exc))
    return _error_response(
        status.HTTP_500_INTERNAL_SERVER_ERROR,
        "internal_error",
        "Внутренняя ошибка сервера",
    )


def register_exception_handlers(app: FastAPI) -> None:
    """Зарегистрировать все обработчики в приложении.

    Хендлер ставится на StarletteHTTPException (базовый класс): Starlette
    ищет хендлер по MRO класса исключения, поэтому он поймает и
    fastapi.HTTPException (наследник), и 404/405 от самого роутера.
    """
    app.add_exception_handler(StarletteHTTPException, http_exception_handler)
    app.add_exception_handler(RequestValidationError, validation_exception_handler)
    app.add_exception_handler(SQLAlchemyError, sqlalchemy_exception_handler)
    app.add_exception_handler(RagNotConfiguredError, rag_not_configured_handler)
    app.add_exception_handler(LlmApiError, llm_api_error_handler)
    app.add_exception_handler(Exception, unhandled_exception_handler)
