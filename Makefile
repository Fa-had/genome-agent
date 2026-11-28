.PHONY: up down ps logs migrate seed test lint clinvar demo-vcf

up:
	sudo docker compose up -d --build

down:
	sudo docker compose down

ps:
	sudo docker compose ps

logs:
	sudo docker compose logs -f

migrate:
	sudo docker compose exec api alembic upgrade head

seed:
	sudo docker compose exec api python scripts/seed_demo.py

test:
	uv run pytest --cov

lint:
	uv run ruff check .

clinvar:
	uv run python scripts/load_clinvar.py

demo-vcf:
	uv run python scripts/make_demo_vcf.py
