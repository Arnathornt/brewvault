import codecs
from uuid import UUID

import pytest

from collection.manabox import MAX_BYTES, ManaBoxError, read_export
from collection.services import ImportRow

HEADER = (
    "Binder Name,Binder Type,Name,Set code,Set name,Collector number,Foil,Rarity,Quantity,"
    "ManaBox ID,Scryfall ID,Purchase price,Misprint,Altered,Condition,Language,"
    "Purchase price currency"
)
SCRYFALL_ID = "00000000-0000-0000-0000-000000000001"


def line(**overrides: str) -> str:
    values = {
        "Binder Name": "Box 1",
        "Binder Type": "binder",
        "Name": "Made-up Griffin",
        "Set code": "TST",
        "Set name": "Test Set",
        "Collector number": "1",
        "Foil": "normal",
        "Rarity": "common",
        "Quantity": "1",
        "ManaBox ID": "1",
        "Scryfall ID": SCRYFALL_ID,
        "Purchase price": "0.0",
        "Misprint": "false",
        "Altered": "false",
        "Condition": "near_mint",
        "Language": "en",
        "Purchase price currency": "EUR",
    }
    values.update({key.replace("_", " "): value for key, value in overrides.items()})
    return ",".join(values[column] for column in HEADER.split(","))


def export(*lines: str, header: str = HEADER) -> bytes:
    return "".join(f"{text}\r\n" for text in (header, *lines)).encode()


def test_reads_a_row() -> None:
    result = read_export(export(line(Quantity="3", Foil="foil")))

    assert result.rows == [
        ImportRow(
            line=2,
            name="Made-up Griffin",
            scryfall_id=UUID(SCRYFALL_ID),
            finish="foil",
            language="en",
            condition="near_mint",
            location="Box 1",
            quantity=3,
        )
    ]
    assert (result.priced_copies, result.marked_copies) == (0, 0)


def test_accepts_a_byte_order_mark_and_quoted_commas() -> None:
    result = read_export(codecs.BOM_UTF8 + export(line(Name='"Griffin, the Made-up"')))

    assert result.rows[0].name == "Griffin, the Made-up"


def test_counts_the_copies_with_data_that_is_not_stored() -> None:
    result = read_export(
        export(
            line(Quantity="2", Purchase_price="1.50"),
            line(Quantity="3", Misprint="true"),
            line(Quantity="4", Altered="true"),
            line(Quantity="5", Purchase_price=""),
        )
    )

    assert (result.priced_copies, result.marked_copies) == (2, 7)


@pytest.mark.parametrize(
    ("content", "message"),
    [
        (b"", "empty"),
        (export(), "no cards"),
        (b"\xff\xfe\x00", "UTF-8"),
        (export(line(), header=HEADER.replace("Scryfall ID", "Other")), "Scryfall ID"),
        (export(line(), "Box 1,binder"), "Line 3"),
        (export(line() + ",extra"), "Line 2"),
        (export(line(Quantity="0")), "Line 2.*Quantity"),
        (export(line(Quantity="-1")), "Line 2.*Quantity"),
        (export(line(Quantity="many")), "Line 2.*Quantity"),
        (export(line(Quantity="9" * 5000)), "Line 2.*Quantity"),
        (export(line(Quantity="100001")), "100000 copies"),
        (export(line(), line(Foil="shiny")), "Line 3.*Foil"),
        (export(line(Scryfall_ID="nope")), "Line 2.*Scryfall ID"),
        (export(line(Binder_Name=" ")), "Line 2.*Binder Name"),
        (export(line(Condition="")), "Line 2.*Condition"),
        (export(line(Language="")), "Line 2.*Language"),
        (export(line(Binder_Type="list")), "Line 2.*list"),
        (export(line(Binder_Name="Box\x001")), "Line 2"),
        (export(line(Binder_Name="x" * 201)), "Line 2.*Binder Name"),
        (export(line(Name='"never closed')), "Line"),
    ],
)
def test_rejects_an_invalid_file(content: bytes, message: str) -> None:
    with pytest.raises(ManaBoxError, match=message):
        read_export(content)


def test_rejects_a_file_that_is_too_large() -> None:
    with pytest.raises(ManaBoxError, match="5 MB"):
        read_export(b"x" * (MAX_BYTES + 1))


def test_the_location_name_is_trimmed() -> None:
    result = read_export(export(line(Binder_Name="  Deck ")))

    assert result.rows[0].location == "Deck"
