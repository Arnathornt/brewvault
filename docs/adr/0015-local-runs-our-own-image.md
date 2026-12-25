# 0015. Local runs the application from its own image

- Status: accepted
- Date: 2026-12-25
- Decided by: the repository owner

## Context
[ADR 0014](0014-local-develop-production.md) says Local may run the database alone or with the application, and
that its data is not kept. Manual testing, and later end-to-end tests, need the whole application. A version
will be promoted from Local to Develop and then to Production.

## Options considered
| Option | For | Against |
|---|---|---|
| Public uv image with the source mounted | Nothing to maintain; code changes reload | Not packaged like anything that will be deployed |
| Our own image, with the development server | What is tested is packaged; F2 can start from it | Rebuild after a change; part of F2 is guessed |
| Production-like image (real web server, `DEBUG` off) | Finds differences earliest | New dependency, static files and secrets to settle now |

## Decision
- `make up` builds the image from `Dockerfile` and starts it with PostgreSQL. It runs Django's development
  server, on `127.0.0.1` only.
- While writing code, `make db-up` and `make run` run the application outside Docker.
- Data survives a restart and is deleted by `make down`.
- A made-up catalog and CSV provide test data. The command that loads it refuses to run when `DEBUG` is off.

## Consequences
- Positive: CI can check that the image builds and starts; a mistake in Local costs nothing.
- Negative: two ways to run Local. This image is not yet fit for a server.

## What we learn
Image layers, the build cache, Compose health checks and environment parity.

## Review signal
F2 starts: the web server, publishing the image and promotion between environments are decided there.
