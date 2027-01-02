# `make check` defines "green", locally and in CI.
.PHONY: check lint types imports migrations migrate refresh-catalog audit snapshot css css-watch test-unit test-integration test-db-down db-up up down sample run

check:  ## everything that must pass before a pull request
	$(MAKE) -j4 --output-sync=target lint types imports migrations css test-unit
	$(MAKE) test-integration

lint:
	uv run ruff format --check .
	uv run ruff check .

types:
	uv run mypy

imports:  ## module boundaries (ADR 0001)
	uv run lint-imports

# No system checks here: with a generated column (ADR 0026) they connect to the database to ask its
# version. `tests/integration/test_system_checks.py` runs them instead.
migrations:  ## models and migrations agree; the warning about an unreachable database is expected
	uv run python -W ignore::RuntimeWarning manage.py makemigrations --check --dry-run --skip-checks

audit:  ## needs network, so it is not part of check
	uv audit --locked

test-unit:  ## no network, no database
	uv run pytest -q tests/unit

test-integration: css  ## against a real PostgreSQL in Docker
	docker compose -f compose.test.yml run --rm tests

test-db-down:
	docker compose -f compose.test.yml down -v

db-up:  ## only the Local database, for `make run`; stops the application and keeps the data
	docker compose stop app
	docker compose up -d --wait db

up:  ## the whole Local stack, with the application built into its image
	docker compose up -d --build --wait

down:  ## stops the Local stack and DELETES its data
	docker compose down -v

sample:  ## made-up cards, to import tests/fixtures/sample-manabox.csv
	uv run python manage.py load_sample_catalog

migrate:
	uv run python manage.py migrate

refresh-catalog:  ## downloads about 56 MB from Scryfall
	uv run python manage.py refresh_catalog

snapshot:  ## stores today's prices of the owned cards; load the catalog first
	uv run python manage.py take_price_snapshot

css:  ## builds the stylesheet; the first time it downloads Tailwind (ADR 0020)
	uv run python scripts/tailwind.py

css-watch:  ## rebuilds it while templates change
	uv run python scripts/tailwind.py --watch

run: css
	uv run python manage.py runserver 127.0.0.1:8000
