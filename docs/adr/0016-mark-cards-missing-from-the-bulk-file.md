# 0016. Mark cards that are missing from the bulk file

- Status: accepted
- Date: 2026-12-25
- Decided by: the repository owner

## Context
A card can leave Scryfall's bulk file, or stop existing on paper. Cards are never deleted, so it keeps its last
prices. The daily price snapshot (ADR 0005) would store them as the price of that day, with no end.

## Options considered
| Option | For | Against |
|---|---|---|
| A nullable `missing_since` in `Card` | Keeps the last price and says it is old; writes only on a change of state | Every reader of prices must check it |
| Empty the prices of a missing card | No new column; an old price cannot be read by mistake | The last price is lost; same as a card with no price |
| `last_seen_at` written on every load | Also shows when loads stop running | Rewrites every row each time, against ADR 0010 |

## Decision
`Card.missing_since`, a nullable date and time. A load sets it the first time the card is not in the file, leaves
it while the card stays away, and clears it when the card returns. A returning card counts as changed.

## Consequences
- Positive: old prices can be told apart from current ones; unchanged rows are still not rewritten.
- Negative: the price snapshot must read the mark through the `catalog` interface. The date is when a load first
  noticed, not when Scryfall removed the card. It says nothing about loads that stop running.

## What we learn
Storing a change of state once, with a conditional upsert.

## Review signal
Needing the history of a card leaving and returning, or a second price source.
