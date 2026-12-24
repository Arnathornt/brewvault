# 0005. Price history only for owned cards

- Status: accepted
- Date: 2026-12-24
- Decided by: the repository owner

## Context
The daily bulk file has around 100,000 cards and Scryfall offers no past prices: what is not stored is lost.

## Options considered
| Option | For | Against |
|---|---|---|
| Every card, every ingestion | History exists for later purchases | About 36 million rows a year, mostly unused |
| Owned cards only | About 1 million rows a year at most | No history before a card is owned |
| Every card, only on change | Fewer rows, no loss | More complex queries and ingestion |

## Decision
`catalog` keeps only the current price of every card. `collection` stores one snapshot per owned card and day,
reading prices through the `catalog` interface. The key (card, day) is unique, so running the command twice
does not duplicate. No partitioning.

## Consequences
- Positive: small tables; the module dependency stays one way.
- Negative: no price evolution for cards that are only being considered; partitioning is not practised here.

## What we learn
Idempotent ingestion and separating current state from history.

## Review signal
Wanting the price evolution of cards that are not owned.
