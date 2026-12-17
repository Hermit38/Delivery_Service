# Delivery Service

Микросервис службы международной доставки.

## ✨ Описание

Бэкенд для регистрации и обслуживания посылок:

- **Регистрация посылок** (название, вес, тип, стоимость содержимого в $) — не
  напрямую в БД, а через очередь **RabbitMQ**: фоновый воркер сохраняет посылку
  и сразу рассчитывает стоимость доставки.
- **Стоимость доставки** — по курсу USD/RUB Центробанка, курс кэшируется
  в **Redis** (TTL + резервная копия на случай сбоя ЦБ). Есть периодическая
  задача-фallback (раз в 5 минут) и ручной запуск расчёта.
- **Лог расчётов** в **MongoDB** + дневная статистика по типам посылок
  (aggregation pipeline).
- **RAG-помощник службы поддержки**: вопрос пользователя → векторный поиск по
  базе знаний в **Qdrant** → ответ LLM (**Groq**) со ссылками на правила.
- **Сессии без регистрации**: подписанная cookie (itsdangerous), пользователь
  видит только свои посылки.
- **Привязка посылки к транспортной компании** — атомарно, при гонке побеждает
  первая обратившаяся компания (остальные получают 409).
- **Веб-интерфейс** на `/web/` поверх JSON API + Swagger на `/docs`.

## 🥞 Стек технологий

| Слой | Технологии |
| :--- | :--- |
| Язык, пакеты | Python 3.12+, poetry |
| Web | FastAPI (async), pydantic v2, pydantic-settings, gunicorn + UvicornWorker |
| БД | PostgreSQL 17, SQLAlchemy 2.0 (async) + asyncpg, миграции alembic |
| Брокер | RabbitMQ 4 (aio-pika) |
| Кэш | Redis 7 (курс валют) |
| Документы | MongoDB 8 (motor), деньги — Decimal128 |
| Векторный поиск | Qdrant, эмбеддинги fastembed (ONNX, локально) |
| LLM | Groq (OpenAI-совместимый API), пайплайн LlamaIndex |
| Инфраструктура | Docker, Docker Compose; CI — GitHub Actions |
| Качество | ruff, pre-commit, pytest + pytest-asyncio (интеграционные тесты) |

## 🚀 Быстрый старт (Docker)

Требования: Docker с Docker Compose v2.

```bash
cp .env-example .env
# Открыть .env и вписать секреты — см. раздел «Переменные окружения»
# (минимум: SECRET_KEY и LLM_API_KEY)

docker compose up -d --build
docker compose exec api alembic upgrade head   # миграции БД
```

При старте автоматически: поднимаются PostgreSQL, Redis, RabbitMQ, MongoDB,
Qdrant; сервис `kb-init` индексирует базу знаний в Qdrant; `api` ждёт её
готовности; фоновые задачи живут в отдельном контейнере `worker`.

Проверка:

- http://localhost:8000/health — состояние сервиса
- http://localhost:8000/docs — Swagger UI
- http://localhost:8000/web/ — веб-интерфейс

Порты опубликованы только на `127.0.0.1` — сервис доступен с этой машины.

## ⚙️ Переменные окружения

Конфигурация — через `.env` (pydantic-settings, приоритет: переменные
окружения → `.env` → дефолты в коде). `.env` в `.gitignore`, **не коммитить**;
шаблон — `.env-example`.

### Правила заполнения .env

- Все значения — **обычные строки**, кавычки не нужны: `KEY=value`.
- **Массивов, JSON и списков в конфиге нет вообще** — ни одна переменная не
  принимает перечислений. Если нужно несколько значений — такой настройки нет.
- Числа пишутся как есть: `RAG_TOP_K=4`. Булевы — `true`/`false`.
- Поля **без дефолта обязательны**: без них приложение не стартует
  (pydantic выбросит ValidationError со списком недостающих полей).

### Секреты (заполнить своими значениями)

| Переменная | Формат | Где взять |
| :--- | :--- | :--- |
| `SECRET_KEY` | строка | Ключ подписи сессионных cookie. Сгенерировать: `python -c "import secrets; print(secrets.token_hex(32))"` |
| `POSTGRES_PASSWORD` | строка | Пароль БД, придумать самому. Должен совпадать с паролем внутри `DATABASE_URL` |
| `LLM_API_KEY` | строка | Ключ Groq: https://console.groq.com/keys (бесплатная регистрация). Без ключа всё работает, кроме `/support/ask` (будет 503). Для работы RAG нужны также `LLM_BASE_URL` и `LLM_MODEL` — они уже заполнены в `.env-example` |

### Обязательные подключения (в `.env-example` уже готовы для Docker)

| Переменная | Формат | Пример |
| :--- | :--- | :--- |
| `POSTGRES_USER` | строка | `delivery` |
| `POSTGRES_DB` | строка | `delivery_service` |
| `DATABASE_URL` | DSN | `postgresql+asyncpg://delivery:delivery@localhost:5432/delivery_service` |
| `REDIS_URL` | URL | `redis://localhost:6379/0` |
| `QDRANT_URL` | URL | `http://127.0.0.1:6333` |
| `RABBITMQ_URL` | URL | `amqp://guest:guest@localhost:5672/` |
| `MONGO_URL` | URL | `mongodb://localhost:27017` |
| `MONGO_DB` | строка | `delivery_logs` |

В docker-compose эти URL переопределяются на имена сервисов
(`db`, `redis`, ...) — значения из `.env` используются для локальных запусков
с хоста (тесты, миграции, скрипты).

### Необязательные (есть дефолты, можно не трогать)

| Переменная | Формат | Дефолт | За что отвечает |
| :--- | :--- | :--- | :--- |
| `DEBUG` | bool | `false` | Режим отладки, цветные логи |
| `LOG_LEVEL` | строка | `info` | Уровень логов: `debug`/`info`/`warning`/`error` |
| `LLM_BASE_URL` | URL | — (пусто = LLM не настроен) | OpenAI-совместимый endpoint; в `.env-example` подставлен Groq |
| `LLM_MODEL` | строка | — (пусто = LLM не настроен) | Модель LLM; в `.env-example` — `openai/gpt-oss-120b` |
| `EMBEDDING_MODEL` | строка | `paraphrase-multilingual-MiniLM-L12-v2` | Локальная fastembed-модель эмбеддингов |
| `QDRANT_KNOWLEDGE_COLLECTION` | строка | `knowledge_base` | Коллекция Qdrant с базой знаний |
| `RAG_TOP_K` | число 1–20 | `4` | Сколько фрагментов БЗ уходит в контекст LLM |
| `RAG_SUPPORT_ENABLED` | bool | `true` | Грузить ли RAG-ресурсы в процесс (`false` — для worker) |
| `RABBITMQ_QUEUE` | строка | `parcel_registration` | Очередь регистрации посылок |
| `RABBITMQ_PREFETCH_COUNT` | число ≥ 1 | `10` | Сколько сообщений воркер берёт за раз |
| `PARCEL_WORKER_ENABLED` | bool | `true` | Фоновый воркер регистрации (в compose у api — `false`) |
| `SESSION_COOKIE_NAME` | строка | `delivery_session` | Имя cookie с id сессии |
| `SESSION_TTL_SECONDS` | число ≥ 60 | `604800` | Время жизни сессии (7 дней) |
| `SESSION_COOKIE_SECURE` | bool | `false` | `true` — только когда сервис за TLS-прокси (https) |
| `CBR_URL` | URL | `cbr-xml-daily.ru/daily_json.js` | Источник курса USD/RUB |
| `EXCHANGE_RATE_TTL_SECONDS` | число ≥ 60 | `3600` | TTL кэша курса в Redis |
| `COST_CALCULATION_ENABLED` | bool | `true` | Периодический расчёт (в compose у api — `false`) |
| `COST_CALCULATION_INTERVAL_SECONDS` | число ≥ 10 | `300` | Период расчёта (5 минут) |
| `COST_CALCULATION_BATCH_SIZE` | число 1–10000 | `500` | Посылок за один проход |

## 🔧 Установка (локальная разработка)

```bash
poetry install                     # зависимости (venv в проекте)
docker compose up -d               # инфраструктура + api
docker compose exec api alembic upgrade head   # миграции
# или миграции с хоста (БД опубликована на 127.0.0.1:5432):
poetry run alembic upgrade head
```

Переиндексация базы знаний вручную (обычно не нужна — делает `kb-init`):

```bash
poetry run python scripts/load_knowledge_base.py
```

Те же команды обёрнуты в `Makefile` (`make up`, `make test`, `make lint`,
`make migrate`, ...; справка — `make`). На Windows make ставится отдельно:
`choco install make`.

## 🧪 Тесты

Интеграционные: реальная инфраструктура из docker-стека, но изолированная —
отдельная БД `delivery_service_test` (создаётся и мигрируется автоматически),
Redis db 14, очередь `parcel_registration_test`, MongoDB `delivery_logs_test`,
коллекция Qdrant `knowledge_base_test`. LLM замокана — ключ Groq не нужен.

```bash
docker compose up -d     # нужен поднятый стек
poetry run pytest        # или: make test
```

CI (`.github/workflows/ci.yml`) гоняет ruff + pytest на каждый push и PR —
инфраструктура поднимается тем же docker-compose.

## 🔌 API

Полная документация с примерами — Swagger UI: http://localhost:8000/docs
(веб-интерфейс для ручной проверки: http://localhost:8000/web/).

| Метод и путь | Описание |
| :--- | :--- |
| `POST /parcels` | Зарегистрировать посылку (уходит в RabbitMQ, воркер сохраняет и считает стоимость) |
| `GET /parcels` | Список своих посылок: пагинация, фильтры `type_id`, `has_delivery_cost` |
| `GET /parcels/{id}` | Данные посылки (только из своей сессии) |
| `GET /parcel-types` | Справочник типов посылок |
| `POST /parcels/{id}/bind` | Привязать посылку к транспортной компании (атомарно, гонка → 409) |
| `POST /tasks/calculate-delivery-cost` | Ручной запуск расчёта стоимости (отладка) |
| `GET /stats/delivery-costs?day=YYYY-MM-DD` | Статистика расчётов за день по типам (MongoDB) |
| `POST /support/ask` | RAG-помощник: вопрос → ответ LLM со ссылками на базу знаний |
| `GET /health` | Состояние сервиса |

Формат ошибок всегда единый: `{"error": {"code", "message", "details?"}}`.
Если стоимость доставки ещё не рассчитана, поле содержит строку «Не рассчитано».

## Архитектура (кратко)

```
api (gunicorn, HTTP) ──► PostgreSQL / Redis / Qdrant / RabbitMQ / MongoDB
       │                        ▲                │
       └── публикует задачу ────┘                │
worker (без HTTP) ◄── RabbitMQ ──┘               │
       └── регистрация посылок + расчёт стоимости + лог в MongoDB
kb-init (one-shot) ──► индексация базы знаний в Qdrant
```

Код разделён на слои: `api/` (роуты, только валидация) → `services/`
(бизнес-логика) → `repositories/` (SQL/БД) → `external/` (клиенты Redis,
Qdrant, RabbitMQ, MongoDB, HTTP). Подключения создаются один раз в lifespan
и раздаются через зависимости FastAPI.
