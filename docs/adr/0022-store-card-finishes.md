# 0022. Store the finishes of each card

- Status: accepted
- Date: 2026-12-27
- Decided by: the repository owner

## Context
Adding a copy by hand needs a finish. Not every printing exists in normal, foil and etched, and `Card` does not
say which ones do. A finish chosen by mistake gives a copy with the wrong price or none.

## Options considered
| Option | For | Against |
|---|---|---|
| A column in `Card` | Exact and local; filled by the normal catalog load | Migration and a new load |
| Deduce from the prices | No new data | A real finish with no price could not be added |
| Ask Scryfall for each card | Always current | Network and rate limits; slow for a booster box |

## Decision
`Card.finishes`, a list of the finishes of the printing with the values the collection stores (`normal`, `foil`,
`etched`). The Scryfall adapter translates their names. An empty list means "not known yet", and then all three
are offered. The CSV import does not check it.

## Consequences
- Positive: the add form offers only real finishes.
- Negative: cards loaded before have an empty list until the catalog is loaded again (`make refresh-catalog`).

## What we learn
Adding data from an outside source to an existing table, and what an empty value means until it is filled.

## Review signal
Scryfall lists a finish the collection does not have, or the import should check finishes too.
