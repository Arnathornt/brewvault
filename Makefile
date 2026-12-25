# `make check` defines "green", locally and in CI.
.PHONY: check lint types imports migrations migrate refresh-catalog audit test-unit test-integration test-db-down db-up db-down run

check:  ## everything that must pass before a pull request
	$(MAKE) -j4 --output-sync=target lint types imports migrations test-unit
	$(MAKE) test-integration

lint:
	uv run ruff format --check .
	uv run ruff check .

types:
	uv run mypy

imports:  ## module boundaries (ADR 0001)
	uv run lint-imports

migrations:  ## models and migrations agree; the warning about an unreachable database is expected
	uv run python -W ignore::RuntimeWarning manage.py makemigrations --check --dry-run

audit:  ## needs network, so it is not part of check
	uv audit --locked

test-unit:  ## no network, no database
	uv run pytest -q tests/unit

test-integration:  ## against a real PostgreSQL in Docker
	docker compose -f compose.test.yml run --rm tests

test-db-down:
	docker compose -f compose.test.yml down -v

db-up:  ## development database
	docker compose up -d --wait db

db-down:  ## stops it and keeps the data
	docker compose down

migrate:
	uv run python manage.py migrate

refresh-catalog:  ## downloads about 56 MB from Scryfall
	uv run python manage.py refresh_catalog

run:
	uv run python manage.py runserver 127.0.0.1:8000
