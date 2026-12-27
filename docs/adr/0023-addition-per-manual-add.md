# 0023. An `Addition` row per manual add

- Status: accepted
- Date: 2026-12-27
- Decided by: the repository owner

## Context
Copies added by hand have no `Import` (ADR 0011), so nothing says when they were added or which ones were added
together. The add page lists the last cards added, and a later slice may undo an addition. Neither can be
rebuilt if it is not stored. A form that is sent twice, for example by pressing Enter twice, must not add twice.

## Options considered
| Option | For | Against |
|---|---|---|
| An `Addition` row per action | Exact group; a unique key from the form stops a repeat | A new table and a column in `Copy` |
| An `added_at` date in `Copy` | One column | The group is a guess from equal times; no protection from a repeat |
| Store nothing new | No migration | Three identical copies from two actions cannot be told apart |

## Decision
An `Addition` table with one row per "Add": the time and a unique key that the form sends. `Copy.addition`
points to it and is empty for imported copies. A copy never has both an import and an addition.
`Copy.origin` keeps its meaning (ADR 0011).

## Consequences
- Positive: an addition can be listed and, later, undone exactly; sending a form twice adds once.
- Negative: imports and additions are two tables for two similar things.

## What we learn
Idempotency keys enforced by a unique constraint, and data lineage.

## Review signal
Imports and additions need the same features, such as one shared undo.
