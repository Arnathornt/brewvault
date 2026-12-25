# 0018. Record each catalog load

- Status: accepted
- Date: 2026-12-25
- Decided by: the repository owner

## Context
A price snapshot copies the prices stored in `Card`, and nothing said when they were loaded. A snapshot taken
days after the last load would store old prices as that day's. Scryfall has no past prices, so the mistake
could not be found or repaired later.

## Options considered
| Option | For | Against |
|---|---|---|
| A `CatalogLoad` row per load, checked by the snapshot | Old prices cannot be stored by mistake; works with made-up cards and no network | One more table; loading and snapshot are two commands |
| The snapshot command refreshes the catalog first | One command; no new table | About 56 MB every run; made-up cards are not in the real file, so they would be marked missing |
| Trust the user to refresh first | Least code | A forgotten refresh stores wrong history with no warning |

## Decision
`load_cards` writes a `CatalogLoad` row with the time, in the same transaction as the cards, so a failed load
records nothing. The snapshot refuses if there is no load or the last one is more than 24 hours old.

## Consequences
- Positive: history is guarded; F2 can use the same table to notice that daily loads have stopped.
- Negative: the time says when we loaded the file, not when Scryfall priced the cards, so a price can be
  somewhat older than 24 hours.

## What we learn
Data freshness, and preconditions between the steps of a pipeline.

## Review signal
Prices loaded several times a day, or a second price source.
