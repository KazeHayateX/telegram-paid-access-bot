.PHONY: install lint test run-web run-bot run-worker up down logs

install:
	uv pip install -e .[dev]

lint:
	uv run ruff check app tests

test:
	uv run pytest -q

run-web:
	uv run uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

run-bot:
	uv run python -m app.bot.main

run-worker:
	uv run python -m app.workers.run

up:
	docker compose -f deploy/docker-compose.yml up -d

down:
	docker compose -f deploy/docker-compose.yml down

logs:
	docker compose -f deploy/docker-compose.yml logs -f --tail=200
