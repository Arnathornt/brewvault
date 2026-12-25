# 0012. Purchase price, misprint and altered are not stored

- Status: accepted
- Date: 2026-12-25
- Decided by: the repository owner

## Context
The ManaBox export has a purchase price with its currency and two flags, `Misprint` and `Altered`, that the
model does not have. The owner does not record them.

## Options considered
| Option | For | Against |
|---|---|---|
| Discard and report them | No unused columns; nothing is lost silently | Filling them later is ambiguous between identical copies |
| Store all four | Nothing is lost | Four columns that no screen shows |
| Store price and currency only | Enough for gains and losses in F2 | An altered card would look normal |

## Decision
Those columns are not stored. The result of an import says how many copies had a purchase price and how many
were marked as misprint or altered.

## Consequences
- Positive: a smaller model.
- Negative: the data exists only in the CSV file, which is not kept by the application.

## What we learn
When "you are not going to need it" is risky: data is harder to recover than code is to write.

## Review signal
The notice reports data that matters, or F2 needs gains and losses.
