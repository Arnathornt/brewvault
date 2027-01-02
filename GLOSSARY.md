# Glossary

Use these words in code, tests, issues and UI.

| Term | Meaning |
|---|---|
| **Card** | A specific printing as published by Scryfall, identified by its Scryfall ID. Lives in `catalog`. |
| **Mana cost** | The symbols that must be paid to cast a card, such as `{2}{U}`. Lands have none. |
| **Colour identity** | The colours of a card's mana cost, rules text and colour indicator together. It decides which decks of the Commander format may use it. |
| **Rules text** | What a card says it does, as Scryfall publishes it (`oracle_text`). |
| **Oracle tag** | A word for what a card does, such as `ramp`, written by Scryfall's community. A tag includes the cards of the tags below it. |
| **Reminder text** | The part of the rules text in brackets that explains a rule. The rules text filter ignores it. |
| **Copy** | One physical card that is owned. Three identical cards are three copies. |
| **Finish** | `normal`, `foil` or `etched`. Copies with different finishes are not interchangeable. |
| **Condition** | Physical state of a copy. |
| **Language** | Printed language of a copy. It does not affect the price shown. |
| **Origin** | How a copy entered the collection: an import or added by hand. |
| **Addition** | One action of adding copies of one card by hand. |
| **Binder** | The group of a copy in the file it was imported from. It does not change when the copy moves. |
| **Location** | A user-defined place where copies are kept (a box, a binder, a built deck). |
| **Movement** | A recorded change of location for one or more copies. It can be undone. |
| **Removal** | One action of taking copies out of the collection: sold, traded, lost or added by mistake. It can be reversed. |
| **Import** | Adding the copies listed in a CSV export from another app (ManaBox today). It never removes or edits copies. |
| **Current price** | Latest price of a card. |
| **Price snapshot** | Price of an owned card on a given day. |
| **Catalog load** | One load of cards and current prices into the catalog. |
| **Theoretical deck** | A list of cards that moves nothing (F3). |
| **Active deck** | A deck that has been built physically (F3). |
| **Proxy** | A stand-in card. It is not part of the collection or of its value (F3). |
