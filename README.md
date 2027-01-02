# brewvault

A self-hosted manager for a Magic: The Gathering card collection that will grow into a deck lab.
*Vault* is the collection; *brew* is a deck of your own.

**Status:** phase F1a in progress. The card catalog and its current prices can be loaded, a ManaBox export
can be imported from the browser, and the copies can be listed, filtered and moved between locations. Moves are
recorded and can be undone. Price snapshots can be taken by hand, and each card has a page with its price
history.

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

Python 3.14, Django with server-rendered templates and htmx (not added yet), Tailwind CSS built with its
standalone program, PostgreSQL 18 through psycopg.
A modular monolith with two modules, `catalog` and `collection`.

## Running it

You need [uv](https://docs.astral.sh/uv/) and Docker.

The whole application, from its own image:

```sh
make up               # database and application, http://127.0.0.1:8000/imports/new/
make sample           # made-up cards; upload tests/fixtures/sample-manabox.csv, then open /copies/
make down             # stop, and DELETE the data
```

While changing templates, run `make css-watch` in another terminal.

While writing code, run only the database in Docker, so changes reload at once:

```sh
make db-up            # database on 127.0.0.1:5432
make migrate          # create or update its tables
make run              # builds the stylesheet, then http://127.0.0.1:8000/imports/new/
make check            # lint, types, module boundaries and tests
```

Both use port 8000, so run one at a time. The data of this Local environment is not kept
([ADR 0014](docs/adr/0014-local-develop-production.md)). For real cards and prices instead of the made-up
ones, run `make refresh-catalog` (about 56 MB from Scryfall).

To keep a price history, run `make snapshot`. It stores today's prices of the cards you own, and running it
again the same day replaces them. It refuses if the catalog was loaded more than 24 hours before, so load it
first (`make refresh-catalog`, or `make sample` with made-up cards). Follow a card name at `/copies/` to see
its history.

To import your collection, export it as CSV from ManaBox and upload it at `/imports/new/`. The page shows the
boxes (ManaBox binders) of the file: tick the ones to import and choose where they go. Importing only adds
copies. A box that was imported before adds only its new cards, so keep ManaBox and BrewVault equal.

To add cards by hand, open `/copies/add/`. Find a printing by part of its name, or by set code and collector
number, and choose the finish and the location. Location, set, language and condition stay for the next card.
A copy added by mistake cannot be removed yet.

To move cards, filter the list at `/copies/`, tick the rows, choose how many of each and the destination.
Locations are created and renamed at `/locations/`. An import finds them by name, so a file that still uses an
old name creates that location again.

Every move is listed at `/history/`. A movement can be undone while none of its copies has moved again, and
undoing an undo moves them back.

The defaults are for local use only. Do not expose this to a network.

## Card data and licence

The code is under the [MIT licence](LICENSE). The licence does **not** cover card data or card images.

Card data, prices and mana symbols come from [Scryfall](https://scryfall.com/docs/api). This project is not produced or
endorsed by Scryfall or Wizards of the Coast. It is unofficial Fan Content permitted under the
[Fan Content Policy](https://company.wizards.com/en/legal/fancontentpolicy). Portions of the materials used
are property of Wizards of the Coast. ©Wizards of the Coast LLC.
