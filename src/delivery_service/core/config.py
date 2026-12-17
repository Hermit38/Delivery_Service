"""Конфигурация приложения через pydantic-settings.

Все настройки типизированы, читаются из переменных окружения и файла .env.
Файл .env не коммитится в репозиторий — шаблон с примерами лежит в .env-example.

Приоритет источников (от высшего к низшему):
1. Переменные окружения (продакшен, docker-compose, CI).
2. Файл .env (локальная разработка).
3. Дефолты в коде — только для несекретных настроек приложения.

Поля без дефолтов обязательны: без них приложение не стартует (ValidationError).
"""

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Настройки приложения, загружаемые из переменных окружения / .env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # --- Приложение (несекретные, с дефолтами) ---
    debug: bool = False
    log_level: str = "info"
    secret_key: str 

    # --- PostgreSQL (обязательные) ---
    postgres_user: str
    postgres_password: str
    postgres_db: str
    database_url: str

    # --- Redis (обязательный) ---
    redis_url: str

    # --- Векторная БД Qdrant (обязательная) ---
    qdrant_url: str

    # --- LLM (RAG-помощник) ---
    llm_api_key: str = ""
    llm_base_url: str = ""
    llm_model: str = ""

    # --- RAG: эмбеддинги и векторный поиск (несекретные, с дефолтами) ---
    embedding_model: str = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
    qdrant_knowledge_collection: str = "knowledge_base"
    rag_top_k: int = Field(default=4, ge=1, le=20)
    rag_support_enabled: bool = True

    # --- RabbitMQ (обязательный) ---
    rabbitmq_url: str
    # Воркер регистрации посылок (несекретные, с дефолтами)
    rabbitmq_queue: str = "parcel_registration"
    rabbitmq_prefetch_count: int = Field(default=10, ge=1)
    parcel_worker_enabled: bool = True

    # --- MongoDB (обязательные) ---
    mongo_url: str
    mongo_db: str

    # --- Сессии (несекретные, с дефолтами) ---
    session_cookie_name: str = "delivery_session"
    session_ttl_seconds: int = Field(default=604800, ge=60)  # 7 дней
    session_cookie_secure: bool = False

    # --- Курс ЦБ и расчёт стоимости доставки (несекретные, с дефолтами) ---
    cbr_url: str = "https://www.cbr-xml-daily.ru/daily_json.js"
    exchange_rate_ttl_seconds: int = Field(default=3600, ge=60)
    cost_calculation_enabled: bool = True
    cost_calculation_interval_seconds: int = Field(default=300, ge=10) 
    cost_calculation_batch_size: int = Field(default=500, ge=1, le=10000)


settings = Settings()
