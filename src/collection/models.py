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


class Finish(models.TextChoices):
    NORMAL = "normal"
    FOIL = "foil"
    ETCHED = "etched"


class Copy(models.Model):
    """One physical card that is owned (ADR 0004)."""

    card = models.ForeignKey("catalog.Card", on_delete=models.PROTECT)
    location = models.ForeignKey(Location, on_delete=models.PROTECT)
    finish = models.TextField(choices=Finish.choices)
    language = models.TextField()
    condition = models.TextField()
    # Empty for copies added by hand.
    origin = models.ForeignKey(Import, on_delete=models.PROTECT, null=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(finish__in=Finish.values), name="copy_finish_is_known"
            )
        ]

    def __str__(self) -> str:
        return f"{self.card_id} ({self.finish}) in {self.location_id}"
