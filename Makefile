# Управление проектом: make <команда> (справка — просто `make`).
# Windows: make не входит в Git Bash — поставить, например, `choco install make`,
# либо выполнять команды из целей напрямую.

.DEFAULT_GOAL := help
.PHONY: help up down build ps logs migrate test lint format pre-commit

help: ## Показать эту справку
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  %-12s %s\n", $$1, $$2}'

up: ## Поднять весь стек (со сборкой образов)
	docker compose up -d --build

down: ## Остановить и удалить контейнеры стека
	docker compose down

build: ## Пересобрать образы
	docker compose build

ps: ## Статус контейнеров
	docker compose ps

logs: ## Логи api (Ctrl+C — выход)
	docker compose logs -f api

migrate: ## Применить миграции БД (внутри контейнера api)
	docker compose exec api alembic upgrade head

test: ## Прогнать тесты (нужен поднятый стек: make up)
	poetry run pytest

lint: ## Линтер: ruff check + проверка форматирования
	poetry run ruff check src/ tests/
	poetry run ruff format --check src/ tests/

format: ## Автоформатирование кода
	poetry run ruff format src/ tests/

pre-commit: ## Прогнать все хуки pre-commit
	poetry run pre-commit run --all-files
