# 0017. A movement is a header and one line per copy

- Status: accepted
- Date: 2026-12-25
- Decided by: the repository owner

## Context
[ADR 0004](0004-one-row-per-physical-card.md) says a `Movement` records which copies moved, from where, to
where, when, and which movement it undoes. One bulk move can take copies from several locations, so undoing it
sends them back to several destinations: an undo does not have the same shape as the move.

## Options considered
| Option | For | Against |
|---|---|---|
| Header and lines: each line has copy, origin and destination | One action is one movement; a move and its undo have the same shape | The destination repeats on every line, and the database does not force it to be the same |
| Destination in the header, undo as an `undone_at` mark | Nothing repeats; one destination is guaranteed | An undo is not a movement, against ADR 0004; history combines two kinds of event |
| One movement per origin and destination | Each one reads as "3 copies, Box A → Deck" | One click creates several movements; undoing it needs a batch to group them |

## Decision
`Movement` holds what is true for the whole action: when it happened and, once undo exists, which movement it
undoes. `MovedCopy` holds one line per copy: the copy, where it was and where it went. `Copy.location` stays as
the current state and is written in the same transaction. Past movements are never edited or deleted.

## Consequences
- Positive: an undo is just another movement; history is append-only.
- Negative: one repeated column; a location with history cannot be deleted without deciding what its lines mean.

## What we learn
Header and line modelling, and compensating actions.

## Review signal
A kind of movement needs data of its own (activating a deck in F3), or the lines make the history slow.
