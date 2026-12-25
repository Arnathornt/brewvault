# 0019. A price snapshot has a foreign key to `Card`

- Status: accepted
- Date: 2026-12-25
- Decided by: the repository owner

## Context
Price snapshots belong to `collection` and each one is about a card of `catalog`. ADR 0001 allows two
crossings: the card filter query and the foreign key of `Copy`.

## Options considered
| Option | For | Against |
|---|---|---|
| A foreign key to `Card` | PostgreSQL guarantees the card exists; same as `Copy` | A third exception to ADR 0001 |
| A plain Scryfall ID | The boundary stays as written | Nothing stops an ID that matches no card |

## Decision
`PriceSnapshot.card` is a foreign key to `Card`, with `PROTECT`. It is a third exception to ADR 0001, in the
same direction as the others. Prices are still read through the `catalog` interface.

## Consequences
- Positive: history cannot point to a card that does not exist.
- Negative: `catalog` cannot be rebuilt by deleting its rows while history exists.

## What we learn
Referential integrity across module boundaries.

## Review signal
`catalog` moves to its own database or service.
