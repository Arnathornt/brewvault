# brewvault

A self-hosted manager for a Magic: The Gathering card collection that will grow into a deck lab.
*Vault* is the collection; *brew* is a deck of your own.

**Status:** phase F1a in progress. The card catalog and its current prices can be loaded, and a ManaBox
export can be imported from the browser.

This is also a learning project focused on backend engineering: PostgreSQL first, then background jobs,
observability and Kubernetes. Every structural decision is recorded as an ADR.

## What it will do

Import a [ManaBox](https://manabox.app) collection, keep cards in as many locations as you want, move them
around with an undoable history, filter them, and track what they are worth.

| Phase | When it is done |
|---|---|
| F1a Organise | Import, locations, bulk move, history and undo, prices, filters |
| F1b Complete | Manual add and edit, price range, oracle tags, drag and drop |
| F2 Production | Daily ingestion, price charts, alerts |
| F3 Decks | Theoretical and active decks, then Monte Carlo consistency checks |
| F4 Lab | Compare deck versions with batches of games played by [Forge](https://github.com/Card-Forge/forge) |
| F5 Scale | Run those batches as Kubernetes jobs |

Details: [docs/product/scope.md](docs/product/scope.md). Decisions: [docs/adr/](docs/adr/).

## Stack

Python 3.14, Django with server-rendered templates and htmx (not added yet), PostgreSQL 18 through psycopg.
A modular monolith with two modules, `catalog` and `collection`.

## Running it

You need [uv](https://docs.astral.sh/uv/) and Docker.

```sh
make db-up            # development database on 127.0.0.1:5432
make migrate          # create or update its tables
make refresh-catalog  # download the cards and prices from Scryfall (about 56 MB)
make run              # http://127.0.0.1:8000/imports/new/
make check            # lint, types, module boundaries and tests
```

To import your collection, export it as CSV from ManaBox and upload it at `/imports/new/`. Importing only adds
copies, so later exports should contain only the new cards.

The defaults are for local use only. Do not expose this to a network.

## Card data and licence

The code is under the [MIT licence](LICENSE). The licence does **not** cover card data or card images.

Card data and prices come from [Scryfall](https://scryfall.com/docs/api). This project is not produced or
endorsed by Scryfall or Wizards of the Coast. It is unofficial Fan Content permitted under the
[Fan Content Policy](https://company.wizards.com/en/legal/fancontentpolicy). Portions of the materials used
are property of Wizards of the Coast. ©Wizards of the Coast LLC.
