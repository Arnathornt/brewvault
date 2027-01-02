from django.contrib.postgres.fields import ArrayField
from django.db import models
from django.db.models import F, Func, Value


class Card(models.Model):
    """A printing as published by Scryfall, with its current prices (ADR 0009, ADR 0010)."""

    scryfall_id = models.UUIDField(primary_key=True)
    oracle_id = models.UUIDField(db_index=True)
    name = models.TextField()
    lang = models.TextField()
    type_line = models.TextField()
    colors = ArrayField(models.TextField())
    # As Scryfall writes it, such as "{2}{U}"; faces are joined by "//" (ADR 0021).
    mana_cost = models.TextField(blank=True, default="")
    color_identity = ArrayField(models.TextField(), default=list)
    # `normal`, `foil` or `etched`. Empty means not known yet (ADR 0022).
    finishes = ArrayField(models.TextField(), default=list)
    # The rules text as Scryfall publishes it; the faces are joined by a "//" line (ADR 0026).
    oracle_text = models.TextField(blank=True, default="")
    # PostgreSQL writes it: `oracle_text` without its reminder text, the part in brackets.
    rules_text = models.GeneratedField(
        expression=Func(
            F("oracle_text"),
            # The space before the bracket goes too, so that a phrase around it stays whole.
            Value(r" *\([^)]*\)"),
            Value(""),
            Value("g"),
            function="regexp_replace",
        ),
        output_field=models.TextField(),
        db_persist=True,
    )
    mana_value = models.DecimalField(max_digits=9, decimal_places=1)
    rarity = models.TextField()
    set_code = models.TextField()
    set_name = models.TextField()
    collector_number = models.TextField()
    price_usd = models.DecimalField(max_digits=10, decimal_places=2, null=True)
    price_usd_foil = models.DecimalField(max_digits=10, decimal_places=2, null=True)
    price_usd_etched = models.DecimalField(max_digits=10, decimal_places=2, null=True)
    price_eur = models.DecimalField(max_digits=10, decimal_places=2, null=True)
    price_eur_foil = models.DecimalField(max_digits=10, decimal_places=2, null=True)
    # When a load first did not find the card. Its prices are old while this is set (ADR 0016).
    missing_since = models.DateTimeField(null=True)

    def __str__(self) -> str:
        return f"{self.name} ({self.set_code} {self.collector_number})"


class Tag(models.Model):
    """An oracle tag: what a card does, as Scryfall's community describes it (ADR 0027)."""

    # Scryfall's ID. Names can change.
    id = models.UUIDField(primary_key=True)
    name = models.TextField()

    def __str__(self) -> str:
        return self.name


class CardTag(models.Model):
    """A tag of a card by rules. Replaced as a whole on every tag load (ADR 0028)."""

    tag = models.ForeignKey(Tag, on_delete=models.CASCADE, db_index=False)
    # Not a foreign key: every printing of the card has the same one in `Card` (ADR 0027).
    oracle_id = models.UUIDField(db_index=True)
    # False when the card has the tag only through a tag below it.
    direct = models.BooleanField()

    class Meta:
        constraints = [
            # Its index also serves the searches by tag.
            models.UniqueConstraint(fields=["tag", "oracle_id"], name="card_tag_once"),
        ]

    def __str__(self) -> str:
        return f"{self.tag_id} {self.oracle_id}"


class CatalogLoad(models.Model):
    """One load of cards and prices that finished (ADR 0018)."""

    loaded_at = models.DateTimeField(auto_now_add=True)

    def __str__(self) -> str:
        return f"Catalog load of {self.loaded_at}"
