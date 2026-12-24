# 0004. PostgreSQL, one row per physical card plus movements

- Status: accepted
- Date: 2026-12-24
- Decided by: the repository owner

## Context
Identical-looking cards can differ in language, condition and origin, and moves must be undoable.

## Options considered
| Option | For | Against |
|---|---|---|
| Stacks with a quantity | Few rows; mirrors the CSV | Moving part of a stack means splitting and merging |
| One row per card + movements | Exact moves and undo; each card keeps its own data | More rows; the UI has to group them |
| Movements only (event sourcing) | Complete history by design | Every filter must rebuild the current state |

## Decision
PostgreSQL. Each physical card is one `Copy` row pointing to its `Card` and `Location`, with finish, language,
condition and origin. A `Movement` records which copies moved, from where, to where, when, and which movement
it undoes. The location change and its movement are written in one transaction.

## Consequences
- Positive: three copies in three languages are natural; proxies and decks fit later.
- Negative: lists must `GROUP BY` to show "x3".

## What we learn
Foreign keys, transactions, aggregation and indexing.

## Review signal
Tens of thousands of bulk cards that are never told apart, or grouping is slow after indexing.
