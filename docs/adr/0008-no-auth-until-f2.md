# 0008. No auth, admin or sessions until F2

- Status: accepted
- Date: 2026-12-24
- Decided by: the repository owner

## Context
F1 runs locally for one user with no login. Django's user model is expensive to change once its tables exist.

## Options considered
| Option | For | Against |
|---|---|---|
| Leave them out | Login stays an open decision; nothing to migrate later | No admin to browse data during F1 |
| Include them with a custom user model | Admin available now | Decides part of the F2 authentication early |

## Decision
`django.contrib.auth`, `admin` and `sessions` are not installed. CSRF protection stays on, as it uses its own
cookie. Login, including the user model, is decided in F2.

## Consequences
- Positive: no tables to undo when authentication is decided.
- Negative: data is inspected with `psql`; messages that need sessions are not available.

## What we learn
Which Django features depend on each other.

## Review signal
F2 starts, or managing data during F1 without the admin takes real work.
