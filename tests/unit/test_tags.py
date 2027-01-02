"""The oracle tag hierarchy, and which tags are left out (ADR 0028)."""

from uuid import UUID

from catalog.tags import HIDDEN_TAGS, ResolvedTag, TagData, descendants, resolve


def uid(number: int) -> UUID:
    return UUID(int=number)


def tag(number: int, *cards: int, parents: tuple[int, ...] = (), slug: str = "") -> TagData:
    return TagData(
        id=uid(number),
        name=f"tag {number}",
        slug=slug or f"tag-{number}",
        parent_ids=tuple(uid(parent) for parent in parents),
        oracle_ids=tuple(uid(100 + card) for card in cards),
    )


def resolved(tags: list[TagData]) -> dict[int, ResolvedTag]:
    return {found.id.int: found for found in resolve(tags)}


def test_descendants_include_the_tag_and_every_level_below() -> None:
    children = {uid(1): [uid(2), uid(3)], uid(2): [uid(4)], uid(3): [uid(4)]}

    assert descendants(uid(1), children) == {uid(1), uid(2), uid(3), uid(4)}
    assert descendants(uid(4), children) == {uid(4)}


def test_descendants_end_when_the_data_has_a_cycle() -> None:
    children = {uid(1): [uid(2)], uid(2): [uid(1)]}

    assert descendants(uid(1), children) == {uid(1), uid(2)}


def test_a_parent_has_the_cards_of_every_level_below_it() -> None:
    tags = resolved([tag(1), tag(2, 1, parents=(1,)), tag(3, 2, parents=(2,))])

    assert tags[1].direct == set()
    assert tags[1].inherited == {uid(101), uid(102)}
    assert tags[2].direct == {uid(101)}
    assert tags[2].inherited == {uid(102)}


def test_a_card_counts_for_each_parent_of_its_tag() -> None:
    tags = resolved([tag(1), tag(2), tag(3, 1, parents=(1, 2))])

    assert tags[1].inherited == tags[2].inherited == {uid(101)}


def test_a_card_that_is_also_tagged_itself_is_direct_and_not_repeated() -> None:
    tags = resolved([tag(1, 1), tag(2, 1, parents=(1,))])

    assert tags[1].direct == {uid(101)}
    assert tags[1].inherited == set()


def test_a_tag_without_cards_is_left_out() -> None:
    assert resolve([tag(1)]) == []


def test_a_parent_that_is_not_in_the_file_is_ignored() -> None:
    assert resolved([tag(2, 1, parents=(9,))])[2].direct == {uid(101)}


def test_a_hidden_tag_and_its_children_are_left_out() -> None:
    hidden = next(iter(HIDDEN_TAGS))
    root = TagData(id=hidden, name="hidden", slug="hidden", parent_ids=(), oracle_ids=(uid(101),))
    child = TagData(
        id=uid(2), name="child", slug="child", parent_ids=(hidden,), oracle_ids=(uid(102),)
    )

    assert resolve([root, child]) == []


def test_cycle_tags_are_left_out_by_their_slug() -> None:
    assert resolve([tag(1, 1, slug="cycle-made-up")]) == []


def test_the_cards_of_a_hidden_child_still_count_for_its_visible_parent() -> None:
    tags = resolved([tag(1), tag(2, 1, parents=(1,), slug="cycle-made-up")])

    assert set(tags) == {1}
    assert tags[1].inherited == {uid(101)}
