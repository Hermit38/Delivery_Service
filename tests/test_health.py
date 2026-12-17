"""Тесты служебного эндпоинта и сессионного middleware."""

from httpx import AsyncClient

from delivery_service.core.config import settings


async def test_health_ok(client: AsyncClient) -> None:
    """GET /health возвращает 200 и статус ok."""
    response = await client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


async def test_session_cookie_issued_on_first_request(client: AsyncClient) -> None:
    """На первый запрос выдаётся подписанная сессионная cookie."""
    response = await client.get("/health")
    assert settings.session_cookie_name in response.cookies
    cookie = response.cookies[settings.session_cookie_name]
    assert len(cookie) > 40  # подписанное значение UUID, а не пустая строка


async def test_session_cookie_not_reissued(client: AsyncClient) -> None:
    """При повторном запросе с валидной cookie новая не выдаётся."""
    await client.get("/health")  # первая — выдача cookie
    response = await client.get("/health")  # вторая — cookie уже есть
    assert settings.session_cookie_name not in response.cookies


async def test_session_cookie_secure_flag_follows_settings(client: AsyncClient) -> None:
    """Secure-флаг cookie управляется SESSION_COOKIE_SECURE, а не DEBUG.

    На http:// secure-cookie отбрасывается браузером — поэтому флаг включается
    явной настройкой (только за TLS-прокси), а не выключаемым debug-режимом.
    """
    original = settings.session_cookie_secure

    settings.session_cookie_secure = True
    client.cookies.clear()
    try:
        response = await client.get("/health")
        assert "; secure" in response.headers["set-cookie"].lower()
    finally:
        settings.session_cookie_secure = original

    client.cookies.clear()
    response = await client.get("/health")
    assert "; secure" not in response.headers["set-cookie"].lower()
