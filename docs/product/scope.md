# Scope

Agreed on 2026-12-24. Terms are defined in [the glossary](../../GLOSSARY.md).

## Problem

The free version of ManaBox limits the number of boxes. The owner wants to say where each card is, with no
limit, see what the collection is worth over time, and later build and evaluate decks. The collection has
more than 3,000 cards and is used once or twice a week.

## Requirements

**brewvault is the source of truth. ManaBox is only the scanner.**

ManaBox is the first import format, not the only one: CSV exports from other apps must be possible later.

- Import only adds copies. It never removes or changes them. The user chooses which binders of a file to
  import. A binder imported before gets only its new copies, unless the user asks for all of them. A binder never
  imported gets a warning when at least half of its copies are already owned. Every copy remembers its origin and
  its binder ([ADR 0025](../adr/0025-binder-on-each-copy.md)).
- Purchase price, misprint and altered are not stored; the import says how many copies had them.
- Unlimited locations. Moving means: filter, select several copies, choose the destination.
- Filters behave like [Scryfall's advanced search](https://scryfall.com/advanced) where both have the filter.
  Colours match *exactly* (default), *including* or *at most* the ticked ones; colourless means no colour.
  Known difference: Scryfall matches each face of a two-faced card on its own, and brewvault merges the
  colours of both faces. Matching it needs colours stored per face.
- Every movement is recorded. One can be undone only while it is the last movement of all its copies. An undo
  is a movement too, so undoing it is a redo.
- Current price for every card. A manual command stores today's snapshot for owned cards; gaps are accepted.
  It refuses if the catalog was loaded more than 24 hours before.
- A card page shows its current prices, the copies owned and a table of its price history. Charts are F2.
- Prices come from the English printing (in a spot check of four cards, other languages had none). USD and
  EUR, normal and foil. Etched prices exist only in USD.
- Runs locally, used from a desktop browser. One user, no login.

### Decks (F3)

A theoretical deck moves nothing. Activating it decides card by card: *owned* (the copy moves), *bought* (a
new copy) or *proxy*. "All real" and "with proxies" are shortcuts. If a copy is in another active deck, the
app warns and asks what to do.

## Phases

| Phase | Contents |
|---|---|
| F1a Organise | Import, locations, bulk move, history and undo, current price and snapshot, card page with price history. Filters: name, colour, type and subtype, rarity, set, mana value, location |
| F1a Frontend | Shared layout and navigation, readable tables and values, a visual identity, light and dark, styled controls. Before F1b |
| F1b Complete | Manual add and edit, price range, commander colour and rules text filters, oracle tags, importing a single box from a CSV, drag and drop |
| F2 Production | Develop and Production environments, real import, daily ingestion, price charts, alerts |
| F3a Decks / F3b Consistency | Theoretical and active decks / Monte Carlo simulation |
| F4 Lab / F5 Scale | Batches of Forge games / Kubernetes jobs |
| Optional | Import from other apps, own card scanner, LLM assistant, Scryfall search syntax |

### F1a Frontend

Done: layout and navigation, readable values, mana symbols and a home page
([ADR 0020](../adr/0020-tailwind-standalone.md)).

Designed with the owner on 2026-12-26:

- A modern tool: neutral greys, one violet accent, system sans-serif, light and dark.
- A slim top bar. On the copy list the filters are at the side and the table takes the rest.
- Identical copies share a row of 7 columns, with the mana cost and, where the cost does not tell it, the
  colour identity ([ADR 0021](../adr/0021-store-mana-cost-and-colour-identity.md)). There is one price, in the
  currency chosen above the table (EUR unless the URL says `currency=usd`). The quantity box and the move bar
  appear when a row is ticked.
  The headers order the list, kept in the URL as `sort=price` or `sort=-price`; Details does not.
- A dropdown is a button that opens a popover of radios, so that it looks the same in Firefox, which does not
  let CSS style the menu of a native `<select>` by default. It opens, chooses and sends without JavaScript,
  although its button then keeps the old text until the page is sent. `collection/static/collection/controls.js`
  updates it and adds focus, closing and a search box for long lists. It is one
  widget (`collection/widgets.py`): go back to `<select>` once browsers can style it.

**Card images** will be shown in a later phase, not chosen yet. The design slice does not include them: the
catalog does not store their addresses.

Each phase must be useful on its own, except that real use starts in F2
([ADR 0014](../adr/0014-local-develop-production.md)). F1a is done when, with made-up data in Local, cards are
imported, moved to a deck location, found again with filters and a movement is undone. The real CSV is
imported in F2.

Filters are modelled as a query object (a list of conditions), so a future Scryfall-syntax parser can produce
the same object.

The commander filter uses `color_identity`, already stored (ADR 0021). The rules text filter uses the text
stored by [ADR 0026](../adr/0026-store-the-rules-text.md).

### F1b Complete

Agreed with the owner on 2026-12-26: one pull request per slice, in this order.

1. Price range and commander colour filters
2. Add copies by hand
3. Edit copies
4. Import a single box from a CSV
5. Rules text filter
6. Oracle tags
7. Drag and drop

The price range is in the currency that the list shows, without conversion. It compares the price of one copy in
its finish, both ends included, and leaves out copies with no price. The commander filter shows the cards whose
colour identity is inside the ticked colours, colourless ones included. It does not check whether a card is
legal in Commander.

**Rules text filter** (designed with the owner on 2027-01-02):

- All the words must appear, in any order. Text inside `"quotes"` must appear exactly. Case is ignored.
- A word also matches inside a longer word: `draw` finds `draws`.
- Reminder text, in brackets, is ignored: `flying` does not find a card that only has reach.
- The card page shows the whole text, with its symbols drawn.
- Known limits: on a two-faced card the words may be on different faces, and a search can match the card's own name
  in its text. Scryfall's `~` shortcut is not supported.

**Add copies by hand** (designed with the owner on 2026-12-27), for a few single cards up to a whole booster
box:

- A printing is found by name, or by set code and collector number, or from its card page. The results are one
  list of printings, with pages.
- Only the finishes of the printing are offered ([ADR 0022](../adr/0022-store-card-finishes.md)).
- Each "Add" saves at once. Location, set, language and condition stay for the next card.
- The page shows the last 10 additions ([ADR 0023](../adr/0023-addition-per-manual-add.md)).

**Edit copies** (designed with the owner on 2026-12-31), mostly to correct the scanner:

- Condition, language, finish and printing can change, on several ticked rows at once. An empty field does not
  change.
- The printing changes only when all the ticked rows have one card name, to another printing of that name.
- An edit keeps only the new value: it has no history and no undo.
- Copies leave the collection as sold, traded, lost or mistake. The date and the reason are stored
  ([ADR 0024](../adr/0024-removal-of-copies.md)). They are listed, mistakes too, and can be brought back to their
  last location.
- Each of the last 10 additions can be undone: its copies leave as a mistake, even if moved or edited since. A
  copy that already left keeps its reason.
- Undoing a movement also updates the last location of copies that left.
- The overlap warning of an import counts only owned copies. A binder imported before also counts the removed
  ones (see below).

**Import chosen boxes** (designed with the owner on 2027-01-01). A box is a binder of the ManaBox file:

- The file is a full export or the export of one binder. Uploading it adds nothing: the page lists its boxes.
- One or several boxes are ticked, and all of them are imported or none. Each one suggests the location with its
  name; another location or a new one can be chosen.
- A box imported before shows when, and adds only the new copies, or all if asked. Copies that moved or were
  removed count as imported. An identical card in another box is another card. Ticking a box with a warning
  confirms it.
- Known limits: a card moved between binders in ManaBox, or a renamed binder, looks new. Corrections must be made
  in both apps, or the card is added again.

## Other import formats (not scheduled)

In a later phase the user selects the format when importing. Before that, we research the export formats of
current apps. No other app has been chosen or its format studied. What we keep in mind until then:

- Each format has its own reader, which turns a file into the same rows (`ImportRow`). The import rules work on
  those rows, so they stay the same once every row has a Scryfall ID. `collection/manabox.py` is the only reader
  today.
- ManaBox gives a Scryfall ID per row. A format without it needs another way to find the card, and a way to
  handle rows that match no card or several. Where that happens is not designed, and may change the import rules
  and page.
- Finish, condition, language and location may be named differently or be missing. Every reader must translate
  to the values already stored, which today are ManaBox's: the overlap warning compares them exactly.
- An import does not record which format it came from. Adding that comes with the second format.

## External data

**Scryfall** ([docs](https://scryfall.com/docs/api))
- Bulk files are published daily and have no rate limit. The API allows 2 requests/s for card search and
  10 requests/s otherwise. `User-Agent` and `Accept` headers are required.
- *Default Cards* (every card in English or its only language) is enough.
- Bulk prices are stale after 24 hours and there is no past history.
- Do not put Scryfall data behind a paywall or merely repackage it. Do not crop or distort card images.

**ManaBox** export columns: `Binder Name, Binder Type, Name, Set code, Set name, Collector number, Foil,
Rarity, Quantity, ManaBox ID, Scryfall ID, Purchase price, Misprint, Altered, Condition, Language, Purchase
price currency`.
- `Scryfall ID` links each row to a card. `Binder Name` is the location.
- A row has a `Quantity`. Do not assume that a Scryfall ID appears in only one row.
