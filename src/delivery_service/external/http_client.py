"""HTTP-клиент для внешних API (курс ЦБ, LLM и т.д.).

Создаётся один раз при старте приложения (lifespan) и переиспользуется:
httpx.AsyncClient держит собственный пул keep-alive соединений.
"""

import httpx


def create_http_client() -> httpx.AsyncClient:
    """Создать async HTTP-клиент с таймаутами и пулом соединений."""
    return httpx.AsyncClient(
        timeout=httpx.Timeout(10.0, connect=5.0),
        limits=httpx.Limits(max_connections=50, max_keepalive_connections=20),
        follow_redirects=True,
    )
