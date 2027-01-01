from django.db import models


class Location(models.Model):
    """A user-defined place where copies are kept."""

    name = models.TextField(unique=True)

    def __str__(self) -> str:
        return self.name


class Import(models.Model):
    """A CSV file that added copies (ADR 0011). Its hash can repeat after a confirmation."""

    file_name = models.TextField()
    sha256 = models.CharField(max_length=64, db_index=True)
    copy_count = models.PositiveIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self) -> str:
        return f"{self.file_name} ({self.copy_count} copies)"


class Addition(models.Model):
    """One action of adding copies by hand (ADR 0023)."""

    # Sent by the form, so that sending it twice adds once.
    key = models.UUIDField(unique=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self) -> str:
        return f"Addition {self.pk}"


class Finish(models.TextChoices):
    NORMAL = "normal"
    FOIL = "foil"
    ETCHED = "etched"


class RemovalReason(models.TextChoices):
    SOLD = "sold"
    TRADED = "traded"
    LOST = "lost"
    MISTAKE = "mistake"


class Removal(models.Model):
    """One action of taking copies out of the collection (ADR 0024)."""

    reason = models.TextField(choices=RemovalReason.choices)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(reason__in=RemovalReason.values),
                name="removal_reason_is_known",
            )
        ]

    def __str__(self) -> str:
        return f"Removal {self.pk} ({self.reason})"


class Copy(models.Model):
    """One physical card (ADR 0004). It is owned unless it has a removal."""

    card = models.ForeignKey("catalog.Card", on_delete=models.PROTECT)
    location = models.ForeignKey(Location, on_delete=models.PROTECT)
    finish = models.TextField(choices=Finish.choices)
    # The binder in the imported file (ADR 0025). It never changes. Empty for copies added by hand.
    binder = models.TextField(default="", blank=True)
    language = models.TextField()
    condition = models.TextField()
    # Empty for copies added by hand.
    origin = models.ForeignKey(Import, on_delete=models.PROTECT, null=True)
    # Empty for imported copies.
    addition = models.ForeignKey(Addition, on_delete=models.PROTECT, null=True)
    # Empty while the copy is owned. The location is then the last one it had.
    removal = models.ForeignKey(Removal, on_delete=models.PROTECT, null=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(finish__in=Finish.values), name="copy_finish_is_known"
            ),
            models.CheckConstraint(
                condition=models.Q(origin__isnull=True) | models.Q(addition__isnull=True),
                name="copy_has_one_source",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.card_id} ({self.finish}) in {self.location_id}"


class Movement(models.Model):
    """One change of location for one or more copies (ADR 0017)."""

    created_at = models.DateTimeField(auto_now_add=True)
    # Set on an undo. One-to-one, so the database refuses a second undo of the same movement.
    undoes = models.OneToOneField(
        "self", on_delete=models.PROTECT, null=True, related_name="undone_by"
    )

    def __str__(self) -> str:
        return f"Movement {self.pk}"


class MovedCopy(models.Model):
    """What a movement did to one copy. Lines are never edited."""

    movement = models.ForeignKey(Movement, on_delete=models.PROTECT)
    copy = models.ForeignKey(Copy, on_delete=models.PROTECT)
    from_location = models.ForeignKey(Location, on_delete=models.PROTECT, related_name="+")
    to_location = models.ForeignKey(Location, on_delete=models.PROTECT, related_name="+")

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["movement", "copy"], name="moved_copy_once_per_movement"
            ),
            models.CheckConstraint(
                condition=~models.Q(from_location=models.F("to_location")),
                name="moved_copy_changes_location",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.copy_id}: {self.from_location_id} -> {self.to_location_id}"


class PriceSnapshot(models.Model):
    """The prices of an owned card on one day (ADR 0005, ADR 0019)."""

    # The unique constraint starts with the card, so its index serves lookups by card too.
    card = models.ForeignKey("catalog.Card", on_delete=models.PROTECT, db_index=False)
    day = models.DateField()
    price_usd = models.DecimalField(max_digits=10, decimal_places=2, null=True)
    price_usd_foil = models.DecimalField(max_digits=10, decimal_places=2, null=True)
    price_usd_etched = models.DecimalField(max_digits=10, decimal_places=2, null=True)
    price_eur = models.DecimalField(max_digits=10, decimal_places=2, null=True)
    price_eur_foil = models.DecimalField(max_digits=10, decimal_places=2, null=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["card", "day"], name="price_snapshot_once_per_day")
        ]

    def __str__(self) -> str:
        return f"{self.card_id} on {self.day}"
