# 0027. Oracle tags in their own tables, keyed by `oracle_id`

- Status: accepted
- Date: 2027-01-02
- Decided by: the repository owner

## Context
Scryfall publishes daily the oracle tags that its community writes: what a card does, such as `ramp`. A tag belongs
to a card by rules (`oracle_id`), and `Card` has one row per printing. This was the review signal of ADR 0009: tags
need data of their own for the card by rules.

## Options considered
| Option | For | Against |
|---|---|---|
| `Tag` and `CardTag(tag, oracle_id)`, `Card` unchanged | Card load and filters do not change; each link stored once | No foreign key from a link to a card |
| Split `OracleCard` out of `Card` | Real foreign keys; decks (F3) might use it | Changes the card load and maybe the filters, before decks are designed |
| A list of tags on each `Card` | The simplest filter, no join | Tags repeat on every printing; a tag change rewrites card rows |

## Decision
`Tag` and `CardTag`. `CardTag.oracle_id` is not a foreign key, because `Card.oracle_id` is not unique. ADR 0009
stays as it is.

**Splitting out `OracleCard` is reviewed at the start of F3, before the first deck table.** Until then only data that
can be rebuilt from Scryfall uses `oracle_id`, so moving is cheap. It stops being cheap once the user's decks point
to a card by rules.

## Consequences
- Positive: a small change; the tag tables can be emptied and filled again at any time.
- Negative: the database cannot refuse a link to a card that is not in the catalog. About 1,900 tagged cards have no
  paper printing; their links match no copy.

## What we learn
Many-to-many tables, and when giving up a foreign key is reasonable.

## Review signal
The start of F3, or a second kind of data by `oracle_id`.
