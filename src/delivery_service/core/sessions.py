"""Анонимные пользовательские сессии через подписанную cookie.

Авторизации в приложении нет: пользователь идентифицируется session_id (UUID),
который хранится в подписанной cookie. Подпись (itsdangerous + SECRET_KEY)
гарантирует, что cookie нельзя подделать или подставить чужую.
Новая сессия выдаётся при первом запросе без валидной cookie.
"""

import uuid

from fastapi import Request, Response
from itsdangerous import BadSignature, URLSafeSerializer
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint

from delivery_service.core.config import settings
from delivery_service.core.logging import get_logger

logger = get_logger(__name__)

_serializer = URLSafeSerializer(settings.secret_key, salt="delivery-session")


def _sign_session(session_id: uuid.UUID) -> str:
    """Подписать id сессии для хранения в cookie."""
    return _serializer.dumps(str(session_id))


def _verify_session(cookie_value: str) -> uuid.UUID | None:
    """Проверить подпись cookie и извлечь id сессии (None, если невалидна)."""
    try:
        return uuid.UUID(_serializer.loads(cookie_value))
    except (BadSignature, ValueError):
        return None


class SessionMiddleware(BaseHTTPMiddleware):
    """Выдаёт/проверяет сессионную cookie и кладёт session_id в request.state."""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        session_id: uuid.UUID | None = None
        cookie_value = request.cookies.get(settings.session_cookie_name)
        if cookie_value:
            session_id = _verify_session(cookie_value)

        is_new_session = session_id is None
        if session_id is None:
            session_id = uuid.uuid4()
            logger.info("session_created", session_id=str(session_id))

        request.state.session_id = session_id

        response = await call_next(request)

        if is_new_session:
            response.set_cookie(
                key=settings.session_cookie_name,
                value=_sign_session(session_id),
                max_age=settings.session_ttl_seconds,
                httponly=True,
                samesite="lax",
                secure=settings.session_cookie_secure,
            )

        return response
