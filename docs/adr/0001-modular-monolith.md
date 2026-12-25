# 0001. Modular monolith with two modules

- Status: accepted
- Date: 2026-12-24
- Decided by: the repository owner

## Context
The first version is local and single user, but later phases add daily ingestion, decks and game
simulations. Two people may work on the code, each with a coding agent.

## Options considered
| Option | For | Against |
|---|---|---|
| Plain monolith | Fastest start | Later parts would read any table; splitting gets expensive |
| Modular monolith | One deployment with enforced boundaries | Boundaries need thought; some queries cross them |
| Separate services | Practice with network contracts and partial failure | Much more plumbing; filters would cross the network |

## Decision
A modular monolith with two modules:
- `catalog`: cards, tags and current prices. Comes from Scryfall and can be downloaded again.
- `collection`: copies, locations, imports, movements and price history. Owned data that cannot be recovered.

The dependency goes only from `collection` to `catalog`, through its public interface. Two exceptions, both in
that direction: the card filter may join both, and `Copy` has a foreign key to `Card`. CI checks the imports.
A third exception was added later: the foreign key of `PriceSnapshot` ([ADR 0019](0019-price-snapshot-foreign-key-to-card.md)).
`decks` and `simulation` modules are created when F3 needs them.

## Consequences
- Positive: one process to run; the future worker can reuse the same code.
- Negative: discipline is required, especially because Django makes cross-app links easy.

## What we learn
Drawing boundaries, enforcing them and justifying when to cross one.

## Review signal
A part needs its own resources, release pace or failure isolation (the Forge engine is the candidate), or
most changes touch both modules.
