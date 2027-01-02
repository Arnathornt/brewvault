from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from django.core.management.base import BaseCommand, CommandError

from catalog.scryfall import (
    ScryfallError,
    download_default_cards,
    download_oracle_tags,
    read_cards,
    read_tags,
)
from catalog.services import load_cards, load_tags


class Command(BaseCommand):
    help = "Download Scryfall's Default Cards and Oracle Tags and load them into the catalog."

    def handle(self, *args: Any, **options: Any) -> None:
        with TemporaryDirectory() as directory:
            cards = Path(directory) / "default-cards.jsonl.gz"
            tags = Path(directory) / "oracle-tags.jsonl.gz"
            try:
                # Downloaded in full first, so no transaction waits for the network.
                download_default_cards(cards)
                result = load_cards(read_cards(cards))
            except ScryfallError as error:
                raise CommandError(str(error)) from error
            self.stdout.write(
                f"{result.new} new, {result.changed} changed, "
                f"{result.missing} no longer in the file (kept)."
            )
            # On their own, so that prices do not depend on the community's tags (ADR 0028).
            try:
                download_oracle_tags(tags)
                loaded = load_tags(read_tags(tags))
            except ScryfallError as error:
                raise CommandError(
                    f"The cards were loaded, but not the oracle tags: {error}"
                ) from error
        self.stdout.write(f"{loaded.tags} oracle tags, {loaded.links} card links.")
