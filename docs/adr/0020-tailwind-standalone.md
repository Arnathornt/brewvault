# 0020. Tailwind CSS, built with its standalone program

- Status: accepted
- Date: 2026-12-25
- Decided by: Claude, after the repository owner delegated the frontend design

## Context
The pages are server-rendered HTML with no stylesheet (ADR 0002). The design slice needs readable tables and
forms, a visual identity, and light and dark following the system.

## Options considered
| Option | For | Against |
|---|---|---|
| Own stylesheet | No dependency | Every focus state, theme and layout by hand |
| Pico CSS | Styles plain tags | No longer maintained |
| Simple.css | Styles plain tags; maintained | A narrow column that wide tables must override |
| Bootstrap | Maintained; many components | Needs overrides for a look of its own, and JavaScript to follow the system theme |
| Tailwind | Full control of the look; `dark:` follows the system | A build step; class lists in templates |

## Decision
Tailwind CSS 4, built with the standalone program, so there is no Node. `scripts/tailwind.py` downloads the
pinned version and checks its SHA-256. The generated `app.css` is not committed: `make` and the Docker image
build it. Elements that repeat on every page (tables, fields, buttons) are styled once in the stylesheet;
layout is written with utility classes in the templates.

## Consequences
- Positive: one place for the theme; no `npm` packages.
- Negative: the first build needs the network; only Linux on x64 and arm64 is listed, other systems build
  through Docker.

## What we learn
Utility-first styling, and pinning a downloaded build tool.

## Review signal
JavaScript tooling arrives for another reason, or templates repeat long class lists.
