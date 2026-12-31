# 0024. A copy that leaves the collection points to a `Removal`

- Status: accepted
- Date: 2026-12-31
- Decided by: the repository owner

## Context
Copies are sold, traded or lost, and some were added by mistake. The first ones must stay visible and be able to
come back. A copy that has moved cannot be deleted: its movement lines point to it, and they are never deleted
(ADR 0017).

## Options considered
| Option | For | Against |
|---|---|---|
| A `Removal` table that the copy points to | One mechanism for exits and mistakes; nothing is deleted | Every query of owned copies must leave removed ones out |
| `Removal` for exits, delete the mistakes | Mistakes leave no trace | Two mechanisms; old movements change; a wrong removal cannot be recovered |
| An exit is a movement to a place such as "Sold" | Reuses move, history and undo | A location is no longer a place; lists, totals and prices still need the exception |

## Decision
A `Removal` table with one row per action: the time and the reason (`sold`, `traded`, `lost` or `mistake`).
`Copy.removal` points to it and is empty while the copy is owned. Bringing a copy back empties it, and its
location is still the last one it had. Every query of owned copies goes through one function.

## Consequences
- Positive: movements stay true, and any removal can be reversed.
- Negative: a query that skips that function counts copies that are not owned; bringing a copy back forgets that
  it left.

## What we learn
Soft delete, and what it costs in every read.

## Review signal
Every past exit of a copy is needed, or an exit needs data of its own, such as a price or a buyer.
