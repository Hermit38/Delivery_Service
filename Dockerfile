# syntax=docker/dockerfile:1

# ============================================================================
# Стадия 1: сборка зависимостей в отдельное виртуальное окружение
# ============================================================================
FROM python:3.13-slim-bookworm AS builder

ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

RUN pip install poetry==2.5.1

WORKDIR /build

COPY pyproject.toml poetry.lock ./

ENV VIRTUAL_ENV=/opt/venv
RUN python -m venv $VIRTUAL_ENV
ENV PATH="$VIRTUAL_ENV/bin:$PATH"

RUN poetry config virtualenvs.create false \
    && poetry install --only main --no-root --no-interaction --no-ansi

COPY src ./src
RUN pip install --no-deps .

# ============================================================================
# Стадия 2: минимальный рантайм-образ
# ============================================================================
FROM python:3.13-slim-bookworm AS runtime

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PATH="/opt/venv/bin:$PATH"

RUN groupadd --system app && useradd --system --gid app --no-create-home app

WORKDIR /app

COPY --from=builder /opt/venv /opt/venv

COPY alembic ./alembic
COPY alembic.ini ./

COPY scripts ./scripts
COPY data ./data

ENV FASTEMBED_CACHE_PATH=/opt/fastembed-cache
RUN mkdir -p /opt/fastembed-cache && chown app:app /opt/fastembed-cache

USER app

EXPOSE 8000

# ASGI-сервер: gunicorn с uvicorn-воркерами (без uvicorn.run() в коде).
# Количество воркеров можно переопределить через WEB_CONCURRENCY.
CMD ["sh", "-c", "gunicorn delivery_service.main:app \
    --workers ${WEB_CONCURRENCY:-2} \
    --worker-class uvicorn.workers.UvicornWorker \
    --bind 0.0.0.0:8000 \
    --timeout 120 \
    --access-logfile - \
    --error-logfile -"]
