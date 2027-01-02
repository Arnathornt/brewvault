from decimal import Decimal
from typing import Any
from uuid import UUID

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from catalog.models import Tag
from catalog.services import CardData, load_cards, load_tags
from catalog.tags import TagData

_SETS = {"smp": "Sample Set", "smo": "Sample Set Two"}

# set, number, name, type line, colours, mana value, rarity, price in EUR, mana cost, identity.
# tests/fixtures/sample-manabox.csv lists these cards in the same order.
_CARDS = [
    (
        "smp",
        "1",
        "Sample Sentinel",
        "Creature — Human Soldier",
        "W",
        2,
        "common",
        "0.10",
        "{1}{W}",
        "W",
    ),
    (
        "smp",
        "2",
        "Sample Tidecaller",
        "Creature — Merfolk Wizard",
        "U",
        3,
        "uncommon",
        "0.25",
        "{2}{U}",
        "U",
    ),
    (
        "smp",
        "3",
        "Sample Gravedigger",
        "Creature — Zombie",
        "B",
        4,
        "common",
        "0.05",
        "{3}{B}",
        "B",
    ),
    (
        "smp",
        "4",
        "Sample Firebrand",
        "Creature — Goblin Shaman",
        "R",
        1,
        "rare",
        "1.50",
        "{R}",
        "R",
    ),
    (
        "smp",
        "5",
        "Sample Behemoth",
        "Creature — Beast",
        "G",
        7,
        "mythic",
        "12.00",
        "{5}{G}{G}",
        "G",
    ),
    ("smp", "6", "Sample Bolt", "Instant", "R", 1, "common", "0.80", "{R}", "R"),
    ("smp", "7", "Sample Insight", "Sorcery", "U", 5, "rare", "3.00", "{3}{U}{U}", "U"),
    (
        "smo",
        "1",
        "Sample Guildmage",
        "Creature — Elf Cleric",
        "GW",
        2,
        "uncommon",
        "0.40",
        "{G/W}{G/W}",
        "GW",
    ),
    ("smo", "2", "Sample Relic", "Artifact — Equipment", "", 2, "uncommon", "0.30", "{2}", "U"),
    ("smo", "3", "Sample Wastes", "Basic Land", "", 0, "common", "0.02", "", ""),
    ("smo", "4", "Sample Blessing", "Enchantment — Aura", "W", 3, "rare", "0.90", "{2}{W}", "W"),
    (
        "smo",
        "5",
        "Sample Wanderer",
        "Legendary Planeswalker — Sample",
        "BR",
        4,
        "mythic",
        "8.00",
        "{2}{B}{R}",
        "BR",
    ),
]


# By position in `_CARDS`. The rest come in normal and foil.
_FINISHES = {
    7: ["normal", "foil", "etched"],
    9: ["normal"],
    12: ["foil"],
}


# By position in `_CARDS`. The rest have no rules text.
_TEXTS = {
    1: "Vigilance (Attacking doesn't cause this creature to tap.)",
    2: "When Sample Tidecaller enters, draw a card.",
    5: "Reach (This creature can block creatures with flying.)\nTrample",
    6: "Sample Bolt deals 3 damage to any target.",
    8: "{T}: Add {G} or {W}.",
    12: "Flying\n{2}{B}{R}, {T}: Each player discards a card.",
}


# Number, name, number of the parent tag, and positions in `_CARDS`.
_TAGS = [
    (1, "removal", None, []),
    (2, "spot removal", 1, [6]),
    (3, "draw", None, [2, 7]),
    (4, "ramp", None, [9]),
]


def _oracle_id(index: int) -> UUID:
    return UUID(f"00000000-0000-4000-9000-{index:012d}")


def _sample_tags() -> list[TagData]:
    def tag_id(number: int) -> UUID:
        return UUID(f"00000000-0000-4000-a000-{number:012d}")

    return [
        TagData(
            id=tag_id(number),
            name=name,
            slug=name.replace(" ", "-"),
            parent_ids=(tag_id(parent),) if parent else (),
            oracle_ids=tuple(_oracle_id(card) for card in cards),
        )
        for number, name, parent, cards in _TAGS
    ]


def _sample_cards() -> list[CardData]:
    cards = []
    for index, card in enumerate(_CARDS, start=1):
        set_code, number, name, type_line, colors, mana_value, rarity, eur, mana_cost, identity = (
            card
        )
        price = Decimal(eur)
        cards.append(
            CardData(
                # Fixed and obviously made up, so loading twice changes nothing.
                scryfall_id=UUID(f"00000000-0000-4000-8000-{index:012d}"),
                oracle_id=_oracle_id(index),
                name=name,
                lang="en",
                type_line=type_line,
                colors=sorted(colors),
                mana_value=Decimal(mana_value),
                rarity=rarity,
                set_code=set_code,
                set_name=_SETS[set_code],
                collector_number=number,
                price_usd=price,
                price_usd_foil=price * 2,
                price_usd_etched=price * 3,
                price_eur=price,
                price_eur_foil=price * 2,
                mana_cost=mana_cost,
                color_identity=sorted(identity),
                finishes=_FINISHES.get(index, ["normal", "foil"]),
                oracle_text=_TEXTS.get(index, ""),
            )
        )
    return cards


class Command(BaseCommand):
    help = "Load a few made-up cards, to try the application in Local (ADR 0014)."

    def handle(self, *args: Any, **options: Any) -> None:
        if not settings.DEBUG:
            raise CommandError("Made-up cards are for Local only: DEBUG is off.")
        result = load_cards(_sample_cards())
        tags = _sample_tags()
        # Loading replaces every tag, so the made-up ones would remove the real ones.
        if Tag.objects.exclude(pk__in=[tag.id for tag in tags]).exists():
            self.stdout.write("The loaded oracle tags are kept: no made-up ones were added.")
        else:
            load_tags(tags)
        self.stdout.write(
            f"{result.new} new, {result.changed} changed. "
            "To import copies of them, upload tests/fixtures/sample-manabox.csv."
        )
