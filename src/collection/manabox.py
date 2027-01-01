"""Adapter for ManaBox CSV exports. Everything specific to their format stays here."""

import csv
import io
from dataclasses import dataclass, replace
from decimal import Decimal, InvalidOperation
from uuid import UUID

from collection.services import ImportRow

MAX_BYTES = 5 * 1024 * 1024
MAX_COPIES = 100_000
# The unique index of the location name rejects values of a few thousand bytes.
MAX_NAME_LENGTH = 200

_COLUMNS = (
    "Binder Name",
    "Binder Type",
    "Name",
    "Foil",
    "Quantity",
    "Scryfall ID",
    "Condition",
    "Language",
)
_FINISHES = {"normal", "foil", "etched"}


class ManaBoxError(Exception):
    """The file is not a ManaBox export that can be imported."""


@dataclass(frozen=True)
class Export:
    rows: list[ImportRow]
    priced_copies: int  # copies with a purchase price, which is not stored (ADR 0012)
    marked_copies: int  # copies marked as misprint or altered, which is not stored either


def read_export(content: bytes) -> Export:
    """Read a whole export, or fail with the first invalid line."""
    if len(content) > MAX_BYTES:
        raise ManaBoxError("The file is larger than 5 MB")
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise ManaBoxError("The file is not UTF-8 text") from error

    reader = csv.DictReader(io.StringIO(text, newline=""), strict=True)
    rows: list[ImportRow] = []
    copies = priced = marked = 0
    try:
        if reader.fieldnames is None:
            raise ManaBoxError("The file is empty")
        missing = [column for column in _COLUMNS if column not in reader.fieldnames]
        if missing:
            raise ManaBoxError(f"Missing columns: {', '.join(missing)}")
        for values in reader:
            row = _to_row(values, reader.line_num)
            price = _has_price(values.get("Purchase price", ""))
            mark = _is_marked(values.get("Misprint", "")) or _is_marked(values.get("Altered", ""))
            rows.append(replace(row, priced=price, marked=mark))
            copies += row.quantity
            if copies > MAX_COPIES:
                raise ManaBoxError(f"The file has more than {MAX_COPIES} copies")
            priced += row.quantity if price else 0
            marked += row.quantity if mark else 0
    except csv.Error as error:
        raise ManaBoxError(f"Line {reader.line_num}: {error}") from error
    if not rows:
        raise ManaBoxError("The file has no cards")
    return Export(rows=rows, priced_copies=priced, marked_copies=marked)


def _to_row(values: dict[str, str], line: int) -> ImportRow:
    def fail(problem: str) -> ManaBoxError:
        return ManaBoxError(f"Line {line}: {problem}")

    # DictReader files extra fields under None, and leaves missing ones as None.
    if None in values or None in values.values():
        raise fail("wrong number of fields")
    for column in _COLUMNS:
        if "\x00" in values[column]:
            raise fail(f"{column} has a NUL character")
    for column in ("Binder Name", "Condition", "Language"):
        if not values[column].strip():
            raise fail(f"{column} is empty")
    if len(values["Binder Name"]) > MAX_NAME_LENGTH:
        raise fail(f"Binder Name is longer than {MAX_NAME_LENGTH} characters")
    # ManaBox lists can hold cards that are not owned.
    if values["Binder Type"] != "binder":
        raise fail(f"Binder Type is {values['Binder Type']!r}; only binders are imported")
    if values["Foil"] not in _FINISHES:
        raise fail(f"Foil is {values['Foil']!r}; expected normal, foil or etched")
    quantity = values["Quantity"]
    # The length is checked first: int() refuses very long numbers.
    if not (quantity.isascii() and quantity.isdigit() and len(quantity) <= 9 and int(quantity)):
        raise fail("Quantity is not a positive number")
    try:
        scryfall_id = UUID(values["Scryfall ID"])
    except ValueError as error:
        raise fail("Scryfall ID is not valid") from error
    return ImportRow(
        line=line,
        name=values["Name"],
        scryfall_id=scryfall_id,
        finish=values["Foil"],
        language=values["Language"],
        condition=values["Condition"],
        location=values["Binder Name"].strip(),
        quantity=int(quantity),
    )


def _has_price(value: str) -> bool:
    if not value.strip():
        return False
    try:
        return Decimal(value) != 0
    except InvalidOperation:
        return True


def _is_marked(value: str) -> bool:
    return value.strip().lower() not in ("", "false")
