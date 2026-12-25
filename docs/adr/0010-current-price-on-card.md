# 0010. Current prices as columns of `Card`

- Status: accepted
- Date: 2026-12-25
- Decided by: the repository owner

## Context
`catalog` keeps only the current price (ADR 0005). Scryfall gives five prices per card: USD normal, foil and
etched, and EUR normal and foil. They arrive in the same file as the cards.

## Options considered
| Option | For | Against |
|---|---|---|
| Five nullable columns in `Card` | One read and one write; sort by price without a join | A price change rewrites the row |
| A one to one `CardPrice` table | Daily changes touch small rows | A join to show or filter prices; two writes |
| One row per price | Joins directly with the finish of a copy; no nulls | About 300,000 rows; grouping to show a card |

## Decision
Five nullable columns in `Card`. The load skips rows that did not change, so PostgreSQL does not write a new
version of every row each time.

## Consequences
- Positive: simple load and queries.
- Negative: valuing a copy needs a `CASE` on its finish; a new currency is a new column.

## What we learn
How PostgreSQL updates rows (MVCC) and conditional upserts.

## Review signal
A second price source, another currency, or prices loaded several times a day.
