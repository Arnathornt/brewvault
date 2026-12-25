# `make check` defines "green", locally and in CI.
.PHONY: check lint types imports audit test-unit test-integration test-db-down db-up db-down run

check:  ## everything that must pass before a pull request
	$(MAKE) -j4 --output-sync=target lint types imports test-unit
	$(MAKE) test-integration

lint:
	uv run ruff format --check .
	uv run ruff check .

types:
	uv run mypy

imports:  ## module boundaries (ADR 0001)
	uv run lint-imports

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

run:
	uv run python manage.py runserver 127.0.0.1:8000
