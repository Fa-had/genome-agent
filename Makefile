.PHONY: up down ps logs migrate seed test e2e lint clinvar demo-vcf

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

e2e:
	sh tests/e2e/run.sh

lint:
	uv run ruff check .

clinvar:
	uv run python scripts/load_clinvar.py

demo-vcf:
	uv run python scripts/make_demo_vcf.py
