# 0028. Resolve the tag hierarchy on load, and hide trivia tags

- Status: accepted
- Date: 2027-01-02
- Decided by: the repository owner

## Context
Tags form a hierarchy and Scryfall's file has only the direct links: `removal` has none of its own, and thousands of
cards through tags such as `spot-removal`. A search for a tag must include the tags below it. Many tags are trivia,
and Scryfall strongly recommends a way to hide single tags, because abuse is possible.

## Options considered
| Option | For | Against |
|---|---|---|
| Store every inherited link when loading | The filter and the list of owned tags are lookups; the walk is a pure function | More rows; a new hierarchy needs a new load |
| Walk the tree in SQL on each search | Stores what Scryfall publishes | Recursive raw SQL, repeated on every search |
| Walk the tree in Python on each search | No repeated links, no raw SQL | Another query per tag; a harder list of owned tags |

## Decision
`load_tags` resolves the hierarchy and replaces every tag and link in one transaction. `CardTag.direct` marks the
links of the file itself, which the card page shows. Tags are identified by Scryfall's ID.

`catalog/tags.py` lists the hidden tags: card cycles, card names, type errata, fun rulings, staples with a set's
mechanic, potentially black border, un-design and unique type lines, each with the tags below it. Tags whose slug
starts with `cycle-` are hidden too, because some are not under `cycle`. The hierarchy is resolved first, so a
visible tag keeps the cards of a hidden tag below it. "Vanilla" tags stay.

`refresh_catalog` loads the cards first and the tags after, each in its own transaction. If the tags fail, the new
prices stay, the old tags stay and the command ends with an error.

## Consequences
- Positive: searching by tag needs no recursion.
- Negative: every refresh deletes and writes about 395,000 rows. Hiding a tag needs a code change and a new load. A
  card tagged only with a hidden tag does not show its visible parent on its page.

## Measured (2027-01-02)
Real catalog and tags on the development machine: 2,767 tags and 394,672 links, 201 MB with indexes. The tag load
takes 13 s, and a whole refresh with both downloads 24 s.

Median time of the whole copy list, with made-up copies:

| Copies | Tags listed | Before | With tags |
|---|---|---|---|
| 3,000 | 1,609 | 144 ms | 215 ms |
| 60,000 of 30,000 cards | 2,372 | 367 ms | 542 ms |

The slower page is accepted for now (issue #39).

## What we learn
Walking a graph, transitive closure, and calculating on write.

## Review signal
The tag load becomes slow, the copy list is too slow with tags (issue #39), or the user gets their own tags.
