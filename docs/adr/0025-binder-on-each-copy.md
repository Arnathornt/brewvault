# 0025. Each imported copy stores its ManaBox binder

- Status: accepted
- Date: 2027-01-01
- Decided by: the repository owner

## Context
People keep scanning into the same ManaBox binder, so importing it again must add only the new copies. The file
does not identify physical cards, so only counts of identical ones can be compared. Copies may have moved or
left the collection since they were imported.

## Options considered
| Option | For | Against |
|---|---|---|
| The binder name on each copy | One column; moved and removed copies are still recognised | A correction made in only one app adds the card again |
| Store the lines of each import | Exact history; recognises a correction made only here | A large table; a correction made in both apps adds the card again |
| Compare with the copies in the location | No new data | A copy that moved out is added again |

## Decision
`Copy.binder` holds the binder name in the file, and is empty for copies added by hand. It never changes. An
import compares each binder of the file with all the copies that came from it, removed ones included, by card,
finish, language and condition. It adds the difference, or everything if the user asks for it.

The overlap warning of [ADR 0011](0011-import-table-as-copy-origin.md) is now given per binder, and only for a
binder that was never imported. A binder imported before is warned about on its own. The SHA-256 of a file is
still stored, and no longer raises a warning.

## Consequences
- Positive: a box that grew can be imported again.
- Negative: a card moved between binders in ManaBox, or a renamed binder, looks new. A card corrected here and
  not in ManaBox is added again. Copies imported before this change have no binder, and only Local has them.

## What we learn
Data lineage, and reconciling two sources by counts.

## Review signal
Duplicates keep appearing after corrections or after cards move between binders in ManaBox.
