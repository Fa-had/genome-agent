.PHONY: up down ps logs migrate seed test lint

up:
	docker compose up -d --build

down:
	docker compose down

ps:
	docker compose ps

logs:
	docker compose logs -f

migrate:
	docker compose exec api alembic upgrade head

seed:
	docker compose exec api python scripts/seed_demo.py

test:
	uv run pytest --cov

lint:
	uv run ruff check .
