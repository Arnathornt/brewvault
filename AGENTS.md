# Instructions for coding agents

brewvault is a card collection manager and a learning project. Read `docs/product/scope.md`, `GLOSSARY.md`
and `docs/adr/` before changing anything.

## How we work
- **Explain the why.** The goal is to learn, not only to ship.
- **Ask before any structural decision** (architecture, data model, main libraries, authentication,
  deployment, anything expensive to undo). Present 2-3 options, wait for the answer, then write an ADR.
  Do not reopen an accepted ADR unless there is a concrete problem.
- A new production dependency is a decision: record it.
- Smallest code that solves the problem. No speculative options. Touch only what the task needs.

## Code
- Everything in English: code, commits, docs, issues and UI.
- Python with type hints, checked by `mypy --strict` with `django-stubs`.
- `catalog` never imports `collection`. `collection` uses only the public interface of `catalog`, except for
  the card filter query and the foreign keys to `Card`
  (ADR 0001, ADR 0019).
- Business rules and transactions live in service functions, not in views (ADR 0006).

## Tests
- Acceptance criteria first: write failing tests and commit them before implementing.
- Unit tests have no network or database. Integration tests use the PostgreSQL in `compose.test.yml`; do not
  mock the database.
- `make check` must pass. Do not edit or delete a test just to make it pass.

## Git
- Changes reach `main` only through a pull request with green CI.
- Never commit CSV exports, database dumps or `.env` files. Use only made-up data for development and tests.
- No self-hosted CI runners on this repository.

## Scryfall
Send a real `User-Agent` and an `Accept` header, respect rate limits, and do not crop or distort card images.
