"""The oracle tag hierarchy, and which tags are left out (ADR 0028). No database, no network."""

from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass
from uuid import UUID

# Trivia rather than what a card does, by ID because names can change. Their children are left
# out too. A tag that turns out to be offensive can be hidden by adding it here.
HIDDEN_TAGS = frozenset(
    UUID(tag_id)
    for tag_id in (
        "1adda1a4-e23d-4212-a4da-58303a20e00c",  # cycle
        "5a0a0531-5462-477d-add9-886148c4413f",  # card names
        "a48e9cf5-08eb-466f-9ace-3a66c4c6c69a",  # type errata
        "405cf235-37d9-4f6a-b857-7c5f4bf1e948",  # fun ruling
        "8a7328cb-d21a-436a-a311-f05dc09c2190",  # staple with set's mechanic
        "7a001139-413c-475a-8f52-dfb8a3e2b7f6",  # potentially black border
        "bc363109-3735-4d44-9b0c-cb2d3ed14e7f",  # un-design
        "32600fa3-0c49-439d-8ff0-900829cbfebc",  # unique type line
    )
)
# Some of the card cycles are not under the `cycle` tag.
_HIDDEN_SLUG_PREFIX = "cycle-"


@dataclass(frozen=True)
class TagData:
    """A tag as its source publishes it, with the cards tagged with it directly."""

    id: UUID
    name: str
    slug: str
    parent_ids: tuple[UUID, ...]
    oracle_ids: tuple[UUID, ...]


@dataclass(frozen=True)
class ResolvedTag:
    """A visible tag with all its cards, by `oracle_id`."""

    id: UUID
    name: str
    direct: set[UUID]
    inherited: set[UUID]  # from the tags below it, without the direct ones


def descendants(tag_id: UUID, children: Mapping[UUID, Collection[UUID]]) -> set[UUID]:
    """The tag and every tag below it. It also ends if the data has a cycle."""
    found = {tag_id}
    pending = [tag_id]
    while pending:
        for child in children.get(pending.pop(), ()):
            if child not in found:
                found.add(child)
                pending.append(child)
    return found


def resolve(tags: Iterable[TagData]) -> list[ResolvedTag]:
    """The visible tags that have cards, each with the cards of the tags below it.

    A hidden tag below a visible one still gives it its cards.
    """
    by_id = {tag.id: tag for tag in tags}
    children: dict[UUID, list[UUID]] = {}
    for tag in by_id.values():
        for parent in tag.parent_ids:
            children.setdefault(parent, []).append(tag.id)

    roots = HIDDEN_TAGS | {
        tag.id for tag in by_id.values() if tag.slug.startswith(_HIDDEN_SLUG_PREFIX)
    }
    hidden = {tag_id for root in roots for tag_id in descendants(root, children)}

    resolved = []
    for tag in by_id.values():
        if tag.id in hidden:
            continue
        direct = set(tag.oracle_ids)
        inherited = {
            oracle_id
            for below in descendants(tag.id, children)
            if below in by_id
            for oracle_id in by_id[below].oracle_ids
        } - direct
        if direct or inherited:
            resolved.append(ResolvedTag(tag.id, tag.name, direct, inherited))
    return resolved
