# 0013. The CSV is imported from a web page

- Status: accepted
- Date: 2026-12-25
- Decided by: the repository owner

## Context
The import rules live in a service (ADR 0006). The application is used from a desktop browser.

## Options considered
| Option | For | Against |
|---|---|---|
| A web page | The real use; gives the base template for later screens | A larger change; without sessions a file must be chosen again after a warning |
| A management command | Smaller change | Needs a terminal |
| Both | Shows the rules do not depend on the screen | Two entry points to test |

## Decision
A web page with an upload form. There is no command.

## Consequences
- Positive: importing needs no terminal.
- Negative: the request lasts as long as the import.

## What we learn
Safe file uploads, CSRF and Django forms.

## Review signal
The request takes too long (a queue arrives in F2), or imports have to be automated.
