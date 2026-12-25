# 0011. An `Import` row per file is the origin of its copies

- Status: accepted
- Date: 2026-12-25
- Decided by: the repository owner

## Context
Every copy remembers its origin (ADR 0004), and importing a file that was already imported must raise a
warning. Neither can be rebuilt later if it is not stored.

## Options considered
| Option | For | Against |
|---|---|---|
| An `Import` table | The batch of every copy is known; one extra table | The CSV line of a copy is not known |
| `Import` and `ImportRow` | Full traceability | Thousands of rows that are rarely read; two joins to the batch |
| A text field in `Copy` | Simplest | One import cannot be told from another |

## Decision
An `Import` table with one row per imported file: file name, SHA-256, number of copies and date. `Copy.origin`
points to it and is empty for copies added by hand. The SHA-256 is not unique, because importing a file again
is allowed after confirming.

Besides the identical file, the import warns when at least half of the copies in the file match copies already
owned (card, finish, language and condition, whatever their location). Confirming imports the whole file.

## Consequences
- Positive: a wrong import can be found and repeated files are detected.
- Negative: the overlap warning is a heuristic; it cannot tell a second identical card from one scanned before.

## What we learn
Data lineage, and optional foreign keys.

## Review signal
A second import source with data of its own, a copy that has to be explained line by line, or a need to import
only the new copies of a full export.
