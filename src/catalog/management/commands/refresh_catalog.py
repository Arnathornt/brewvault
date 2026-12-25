from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from django.core.management.base import BaseCommand, CommandError

from catalog.scryfall import ScryfallError, download_default_cards, read_cards
from catalog.services import load_cards


class Command(BaseCommand):
    help = "Download Scryfall's Default Cards and load them into the catalog."

    def handle(self, *args: Any, **options: Any) -> None:
        with TemporaryDirectory() as directory:
            path = Path(directory) / "default-cards.jsonl.gz"
            try:
                # Downloaded in full first, so no transaction waits for the network.
                download_default_cards(path)
                result = load_cards(read_cards(path))
            except ScryfallError as error:
                raise CommandError(str(error)) from error
        self.stdout.write(
            f"{result.new} new, {result.changed} changed, "
            f"{result.missing} no longer in the file (kept)."
        )
