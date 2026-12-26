# 0021. Store the mana cost and colour identity of each card

- Status: accepted
- Date: 2026-12-26
- Decided by: the repository owner

## Context
The copy list should show each card's mana cost and colour identity. `Card` stores `colors` and `mana_value`
only. The two are different: identity also counts the mana symbols in the rules text, so a land with no cost
can have one. The commander filter planned for F1b needs the identity too.

## Options considered
| Option | For | Against |
|---|---|---|
| Symbols from the stored `colors` | No data change | No amounts; nothing for lands; not the identity |
| Store `mana_cost` | The real cost | Migration and catalog load; still not the identity |
| Store `mana_cost` and `color_identity` | Both; serves the F1b filter | Two columns and a little more display logic |

## Decision
Two columns in `Card`: `mana_cost`, the text Scryfall publishes such as `{2}{U}{U}`, with the faces of a card
joined by `//`, and `color_identity`, a list of colour letters. The pages draw the symbols by linking
Scryfall's images.

## Consequences
- Positive: one migration and one load cover the list and the F1b filter.
- Negative: cards loaded before have neither until the catalog is loaded again (`make refresh-catalog`).

## What we learn
Adding a column to a table filled from an outside source: the migration adds it empty and a load fills it.

## Review signal
Filtering or sorting by single mana symbols, which plain text does badly.
