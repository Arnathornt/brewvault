# 0003. Python and Django, checked with mypy

- Status: accepted
- Date: 2026-12-24
- Decided by: the repository owner

## Context
The application is mostly data management and forms, with PostgreSQL as the main thing to learn.

## Options considered
| Option | For | Against |
|---|---|---|
| FastAPI + Jinja + htmx | Explicit, close to SQL | CSRF, forms and login have to be assembled |
| Django + htmx | CSRF, sessions, forms, migrations and admin included | The ORM can hide SQL; apps couple easily |
| Go + templates + htmx | Small, fast binary | A new language and a new database depth at once |

## Decision
Django with its templates, ORM and migrations, plus htmx. Raw SQL where the ORM falls short.
Type checking is `mypy --strict` with `django-stubs`, which understands Django better than pyright does.

Security baseline for F1a: listen only on `127.0.0.1`, keep secrets out of the repository, validate uploaded
CSV files and audit dependencies in CI. For F2: `DEBUG` off, `check --deploy`, Django login, an
unprivileged database user and tested backups.

## Consequences
- Positive: less security plumbing to write; management screens come sooner.
- Negative: the generated SQL has to be checked on purpose; module boundaries need a CI check.

## What we learn
Django, and PostgreSQL features through and beyond its ORM.

## Review signal
Most queries bypass the ORM, or a JSON API becomes the main interface.
