from typing import Any

from django.core.management.base import BaseCommand, CommandError

from collection.services import SnapshotError, take_price_snapshot


class Command(BaseCommand):
    help = "Store today's prices of the owned cards."

    def handle(self, *args: Any, **options: Any) -> None:
        try:
            result = take_price_snapshot()
        except SnapshotError as error:
            raise CommandError(
                f"{error} Load the catalog first with refresh_catalog. Use load_sample_catalog "
                "only if every card in the database is made up."
            ) from error
        cards = "card" if result.cards == 1 else "cards"
        self.stdout.write(
            f"{result.day.isoformat()}: prices of {result.cards} {cards} stored, "
            f"{result.missing} skipped (no longer in the catalog file)."
        )
