# 0002. Single repository, UI rendered by the backend

- Status: accepted
- Date: 2026-12-24
- Decided by: the repository owner

## Context
The focus is backend. There is one client (this web app) and the first screens are tables, filters and forms.

## Options considered
| Option | For | Against |
|---|---|---|
| One repo, server-rendered HTML | One language and test suite; time goes to the database | Weak when a screen holds a lot of state |
| Monorepo with a separate SPA | Practice with API contracts and frontend | Every feature costs more |
| Several repositories | Independent permissions and versions | One change needs several pull requests |

## Decision
One repository with a single application that renders its own pages, using htmx for partial updates. Drag and
drop can be added with a little JavaScript on top of the same move operation.

## Consequences
- Positive: cheaper features; atomic changes.
- Negative: moving to a SPA later means rewriting the screens (not the logic or the database).

## What we learn
Backend depth and internal boundaries, instead of frontend tooling.

## Review signal
The deck builder (F3) needs heavy client-side state, or a second client appears.
