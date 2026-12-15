.PHONY: up down test lint typecheck migrate openapi

up:
	docker compose up --build -d

down:
	docker compose down

test:
	uv run --locked pytest

lint:
	uv run --locked ruff check .
	uv run --locked ruff format --check .
	npm --prefix apps/web run lint

typecheck:
	uv run --locked mypy
	npm --prefix apps/web run typecheck

migrate:
	uv run --locked alembic -c apps/api/alembic.ini upgrade head

openapi:
	uv run --locked python -m apps.api.scripts.export_openapi

