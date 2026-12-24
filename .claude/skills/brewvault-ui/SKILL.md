---
name: brewvault-ui
description: Conventions for brewvault's user interface. Use when creating, changing or reviewing Django templates, htmx interactions, forms, CSS, page JavaScript, or anything that shows a card image, and the views that render them.
---

# brewvault UI

The server renders the pages and htmx updates parts of them
([ADR 0002](../../../docs/adr/0002-single-repo-server-rendered-ui.md)). If a screen seems to need heavy client-side
state, stop and tell the user: that is the ADR's review signal, not a reason to add a framework.

## Views and templates
- A view reads the request, calls a service function and renders. Rules and transactions stay in services
  ([ADR 0006](../../../docs/adr/0006-service-layer-hexagonal-simulation.md)).
- UI text uses the words in [GLOSSARY.md](../../../GLOSSARY.md): *copy* and *card* are different things.
- A list may group identical copies as "x3", but a move acts on specific copies
  ([ADR 0004](../../../docs/adr/0004-one-row-per-physical-card.md)).
- Keep Django's autoescaping on. Card and location names come from outside: no `|safe` on them.

## htmx
- Start from a real `<form>` or `<a href>` and add `hx-*` to it. Never put a click handler on a `<div>`.
- `GET` only reads. Anything that changes data is a `POST` with Django's CSRF token: `{% csrf_token %}` in
  forms, or an `X-CSRFToken` header through `hx-headers` for requests without one.
- Every URL pushed with `hx-push-url` must also return a full page when opened directly. Filters belong in
  the URL, so that a filtered list can be reloaded and bookmarked.
- If one URL returns a fragment or a full page depending on `HX-Request`, send `Vary: HX-Request` and set
  `htmx.config.historyRestoreAsHxRequest` to `false`. Otherwise Back can show a bare fragment.
- By default htmx does not swap 4xx responses. To return an invalid form with status 422, allow 422 in
  `htmx.config.responseHandling`.
- Render the fragment and the full page from the same partial template, so they cannot drift apart.

## Accessibility
- Every input has a visible `<label>`. Form errors are text next to the field, linked with `aria-describedby`.
- Everything works with the keyboard and shows focus. Drag and drop is an addition to the move form, never
  the only way to move a copy.
- After a swap, focus must not be lost. Announce results such as "12 copies moved" in an `aria-live="polite"`
  region that is already on the page.
- Colour is never the only signal: finish, rarity and price changes also have text.
- Tables of copies are real `<table>`s with `<th scope>`.

## Card images
Follow Scryfall's [image rules](https://scryfall.com/docs/api):
- Do not cover, crop or clip the artist name or copyright. Do not stretch, skew, blur, sharpen or recolour the
  image, or add a watermark. This includes CSS: no `object-fit: cover` and no filters. Put badges such as "x3"
  or "foil" beside the image, not on it.
- Show the full card image. If `art_crop` is ever used, show the artist and copyright in the same interface.
- Take the URL from the card's image data; do not build it by hand. Pick the smallest
  [size](https://scryfall.com/docs/api/images) that fits.
- Set `width` and `height` in the original proportions, use `loading="lazy"` in lists, and use the card name
  as `alt`. If the name is already next to the image, use `alt=""`.

## Before finishing
Open the page at its URL, use it with the keyboard only, submit an invalid form and press Back. Then run
`make check`.
