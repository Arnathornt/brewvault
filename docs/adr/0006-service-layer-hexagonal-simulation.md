# 0006. Service layer now, hexagonal simulation later

- Status: accepted
- Date: 2026-12-24
- Decided by: the repository owner

## Context
Rules such as "a movement cannot be undone if its copies have moved again" need a home. The owner wants to
learn hexagonal architecture, but F1 and F2 are mostly storing and filtering.

## Options considered
| Option | For | Against |
|---|---|---|
| Rules in models and views | Fewest files | Rules stick to the screen and are hard to reuse |
| Service functions + adapters for external formats | Reused by web, commands and worker | Needs consistency |
| Full hexagonal | Domain independent of Django; rules tested in memory | Every entity exists twice; little domain to protect |

## Decision
`catalog` and `collection` use service functions (`move_copies`, `undo_movement`) that hold rules and
transactions. No rules in views. Scryfall files and ManaBox CSVs are read by adapters. The `simulation` module
(F3b), which is pure computation with many rules, will be hexagonal from the start.

## Consequences
- Positive: Django is used as intended; both styles can be compared in one repository.
- Negative: hexagonal is learned later; services must be tested against PostgreSQL.

## What we learn
Where an abstraction pays for itself.

## Review signal
Services grow into huge functions, or many rules need testing without a database.
