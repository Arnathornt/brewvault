# 0009. One `Card` table, one row per printing

- Status: accepted
- Date: 2026-12-25
- Decided by: the repository owner

## Context
`Card` is a specific printing and `Copy` will point to it (ADR 0004). In the bulk file of that day there were
111,150 paper printings of 38,532 cards by rules, so name, type and colours repeat between printings.

## Options considered
| Option | For | Against |
|---|---|---|
| One `Card` table | Filters read one table; simple load | About 13 MB of repeated text |
| `OracleCard` and `Card` | No repetition; a home for tags and decks | A join in most filters; ordered load |
| `Card` plus the raw JSON in `jsonb` | New fields without downloading again | About 600 MB uncompressed, rewritten on load |

## Decision
One `Card` table with the Scryfall ID as primary key and `oracle_id` as an indexed column. It stores only the
fields that filters and prices need.

## Consequences
- Positive: no joins to filter; the catalog is a plain copy of the source.
- Negative: repeated text; a new field needs a migration and a new load.

## What we learn
When to denormalise, and indexing a wide table.

## Review signal
Tags (F1b) or decks (F3) need data of their own for the card by rules, or `DISTINCT oracle_id` shows up in
many queries. Splitting is cheap: the catalog can be rebuilt and `Copy` keeps pointing to the same ID.
