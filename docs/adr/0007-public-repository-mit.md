# 0007. Public repository under MIT, in English

- Status: accepted
- Date: 2026-12-24
- Decided by: the repository owner

## Context
Showing how decisions are made is part of the project's value.

## Options considered
| Option | For | Against |
|---|---|---|
| Public from the first commit | The whole process is visible; free CI and branch rules | Anything committed by mistake is exposed |
| Private until F1a works | A tidier first impression | The history must be reviewed before opening it |
| Private | Nothing to protect from outsiders | Nobody can see it |

Licences considered: MIT (simple), AGPL-3.0 (forces services to publish changes), none (unclear rights).

## Decision
Public from the first commit, MIT, everything in English. **No self-hosted CI runners**: anyone can open a pull
request against a public repository, so deployment (F2) will be pull-based, with the host downloading a
published image.

## Consequences
- Positive: visible history; safe deployment model by design.
- Negative: care is needed with data and secrets. The licence covers code, not card data or images. Forge is
  GPL-3.0 and must be reviewed before distributing an image that includes it (F4).

## What we learn
Working in the open and deploying without exposing the host.

## Review signal
Charging for the app (also restricted by Scryfall's terms), or data that must not be seen.
