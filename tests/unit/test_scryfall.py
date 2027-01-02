import gzip
import io
import json
from collections.abc import Iterator
from decimal import Decimal
from http.client import HTTPResponse
from pathlib import Path
from socket import socket
from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import patch
from uuid import UUID

import pytest

from catalog.scryfall import (
    ScryfallError,
    download_default_cards,
    download_oracle_tags,
    read_cards,
    read_tags,
)
from catalog.tags import TagData

ORACLE_ID = "00000000-0000-0000-0000-00000000000a"


def raw_card(**overrides: Any) -> dict[str, Any]:
    card: dict[str, Any] = {
        "id": "00000000-0000-0000-0000-000000000001",
        "oracle_id": ORACLE_ID,
        "name": "Made-up Griffin",
        "lang": "en",
        "games": ["paper", "mtgo"],
        "type_line": "Creature — Griffin",
        "colors": ["W"],
        "cmc": 3.0,
        "rarity": "common",
        "set": "tst",
        "set_name": "Test Set",
        "collector_number": "12a",
        "prices": {
            "usd": "0.10",
            "usd_foil": "1.50",
            "usd_etched": None,
            "eur": "0.08",
            "eur_foil": None,
            "tix": "0.03",
        },
    }
    card.update(overrides)
    return card


def write_bulk(path: Path, *cards: dict[str, Any]) -> Path:
    with gzip.open(path, "wt", encoding="utf-8") as file:
        for card in cards:
            file.write(json.dumps(card) + "\n")
    return path


def test_reads_a_card(tmp_path: Path) -> None:
    [card] = read_cards(write_bulk(tmp_path / "bulk.gz", raw_card()))

    assert card.scryfall_id == UUID("00000000-0000-0000-0000-000000000001")
    assert card.oracle_id == UUID(ORACLE_ID)
    assert card.name == "Made-up Griffin"
    assert card.type_line == "Creature — Griffin"
    assert card.colors == ["W"]
    assert card.mana_value == Decimal("3.0")
    assert (card.set_code, card.set_name, card.collector_number) == ("tst", "Test Set", "12a")
    assert card.price_usd == Decimal("0.10")
    assert card.price_usd_foil == Decimal("1.50")
    assert card.price_eur == Decimal("0.08")
    assert card.price_usd_etched is None
    assert card.price_eur_foil is None


def test_takes_colours_and_type_from_the_faces(tmp_path: Path) -> None:
    faces = [{"colors": ["W"]}, {"colors": ["B", "W"]}]
    two_faced = raw_card(layout="transform", card_faces=faces)
    del two_faced["colors"]

    [card] = read_cards(write_bulk(tmp_path / "bulk.gz", two_faced))

    assert card.colors == ["B", "W"]


def test_reads_a_reversible_card_from_its_faces(tmp_path: Path) -> None:
    face = {"oracle_id": ORACLE_ID, "cmc": 2.0, "colors": ["U"], "type_line": "Instant"}
    reversible = raw_card(layout="reversible_card", card_faces=[face, face])
    for field in ("oracle_id", "cmc", "colors", "type_line"):
        del reversible[field]

    [card] = read_cards(write_bulk(tmp_path / "bulk.gz", reversible))

    assert card.oracle_id == UUID(ORACLE_ID)
    assert card.mana_value == Decimal("2.0")
    assert card.colors == ["U"]
    assert card.type_line == "Instant // Instant"


def test_joins_the_types_of_faces_that_differ(tmp_path: Path) -> None:
    faces = [{"type_line": "Creature — Griffin"}, {"type_line": "Sorcery"}]
    card_with_faces = raw_card(card_faces=faces)
    del card_with_faces["type_line"]

    [card] = read_cards(write_bulk(tmp_path / "bulk.gz", card_with_faces))

    assert card.type_line == "Creature — Griffin // Sorcery"


def test_skips_cards_that_do_not_exist_on_paper(tmp_path: Path) -> None:
    digital = raw_card(games=["arena"])

    assert list(read_cards(write_bulk(tmp_path / "bulk.gz", digital))) == []


def test_fails_on_a_truncated_file(tmp_path: Path) -> None:
    path = write_bulk(tmp_path / "bulk.gz", *[raw_card() for _ in range(50)])
    path.write_bytes(path.read_bytes()[:-20])

    with pytest.raises(ScryfallError):
        list(read_cards(path))


def test_fails_on_a_card_with_a_missing_field(tmp_path: Path) -> None:
    broken = raw_card()
    del broken["name"]

    with pytest.raises(ScryfallError, match="line 2"):
        list(read_cards(write_bulk(tmp_path / "bulk.gz", raw_card(), broken)))


def test_fails_on_a_file_that_is_not_utf8(tmp_path: Path) -> None:
    path = tmp_path / "bulk.gz"
    path.write_bytes(gzip.compress(b"\xff\xfe\n"))

    with pytest.raises(ScryfallError):
        list(read_cards(path))


@pytest.mark.parametrize(
    "response",
    [OSError("no network"), io.BytesIO(b"not json"), io.BytesIO(b"{}")],
)
def test_reports_a_download_that_cannot_start(tmp_path: Path, response: object) -> None:
    with (
        patch("catalog.scryfall.urlopen", side_effect=[response]),
        pytest.raises(ScryfallError),
    ):
        download_default_cards(tmp_path / "bulk.gz")


@pytest.fixture
def scryfall_server() -> Iterator[Any]:
    uri = "https://data.scryfall.io/default-cards/default-cards.jsonl.gz"
    metadata = json.dumps({"jsonl_download_uri": uri}).encode()
    responses = [io.BytesIO(metadata), io.BytesIO(b"file contents")]

    with patch("catalog.scryfall.urlopen", side_effect=responses) as urlopen:
        yield urlopen


def test_downloads_the_file_identifying_itself(tmp_path: Path, scryfall_server: Any) -> None:
    download_default_cards(tmp_path / "bulk.gz")

    assert (tmp_path / "bulk.gz").read_bytes() == b"file contents"
    requests = [call.args[0] for call in scryfall_server.call_args_list]
    assert [request.full_url for request in requests] == [
        "https://api.scryfall.com/bulk-data/default-cards",
        "https://data.scryfall.io/default-cards/default-cards.jsonl.gz",
    ]
    for request in requests:
        assert request.get_header("User-agent").startswith("brewvault/")
        assert request.get_header("Accept")


def test_refuses_a_download_address_that_is_not_https(tmp_path: Path) -> None:
    metadata = json.dumps({"jsonl_download_uri": "file:///etc/hostname"}).encode()

    with (
        patch("catalog.scryfall.urlopen", side_effect=[io.BytesIO(metadata)]),
        pytest.raises(ScryfallError),
    ):
        download_default_cards(tmp_path / "bulk.gz")


def reply(status: str, body: bytes = b"", location: str | None = None) -> Any:
    head = f"HTTP/1.1 {status}\r\nContent-Length: {len(body)}\r\n"
    if location:
        head += f"Location: {location}\r\n"
    raw = head.encode() + b"\r\n" + body
    response = HTTPResponse(cast(socket, SimpleNamespace(makefile=lambda mode: io.BytesIO(raw))))
    response.begin()
    # urllib reads the reason from here.
    response.msg = response.reason  # type: ignore[assignment]
    return response


METADATA = json.dumps({"jsonl_download_uri": "https://data.scryfall.io/cards.gz"}).encode()


# These fake the connection, not urlopen, so urllib's own redirect handling runs.
@pytest.mark.parametrize("scheme", ["http", "ftp"])
@pytest.mark.parametrize("request_redirected", ["list", "file"])
def test_refuses_a_redirect_that_is_not_https(
    tmp_path: Path, scheme: str, request_redirected: str
) -> None:
    before = [] if request_redirected == "list" else [reply("200 OK", METADATA)]
    redirect = reply("302 Found", location=f"{scheme}://data.scryfall.io/elsewhere")

    with (
        patch("urllib.request.HTTPSHandler.https_open", side_effect=[*before, redirect]),
        patch("urllib.request.HTTPHandler.http_open") as http_open,
        patch("urllib.request.FTPHandler.ftp_open") as ftp_open,
        pytest.raises(ScryfallError, match="redirect"),
    ):
        download_default_cards(tmp_path / "bulk.gz")

    http_open.assert_not_called()
    ftp_open.assert_not_called()


def test_follows_a_redirect_to_https(tmp_path: Path) -> None:
    responses = [
        reply("302 Found", location="https://api.scryfall.com/moved"),
        reply("200 OK", METADATA),
        reply("302 Found", location="/cards-today.gz"),
        reply("200 OK", b"file contents"),
    ]

    with patch("urllib.request.HTTPSHandler.https_open", side_effect=responses) as https_open:
        download_default_cards(tmp_path / "bulk.gz")

    assert (tmp_path / "bulk.gz").read_bytes() == b"file contents"
    assert https_open.call_args.args[0].full_url == "https://data.scryfall.io/cards-today.gz"


@pytest.mark.parametrize("contents", [b"", gzip.compress(b"")])
def test_fails_on_an_empty_file(tmp_path: Path, contents: bytes) -> None:
    path = tmp_path / "bulk.gz"
    path.write_bytes(contents)

    with pytest.raises(ScryfallError, match="empty"):
        list(read_cards(path))


def test_the_mana_cost_and_colour_identity_are_read(tmp_path: Path) -> None:
    raw = raw_card(mana_cost="{1}{W}", color_identity=["W"])

    [card] = read_cards(write_bulk(tmp_path / "bulk.gz", raw))

    assert card.mana_cost == "{1}{W}"
    assert card.color_identity == ["W"]


def test_the_costs_of_both_faces_are_joined(tmp_path: Path) -> None:
    faces = [{"mana_cost": "{2}{U}"}, {"mana_cost": ""}, {"mana_cost": "{B}"}]
    raw = raw_card(card_faces=faces)

    [card] = read_cards(write_bulk(tmp_path / "bulk.gz", raw))

    assert card.mana_cost == "{2}{U} // {B}"


def test_a_reversible_card_has_one_cost(tmp_path: Path) -> None:
    face = {"oracle_id": ORACLE_ID, "cmc": 3.0, "type_line": "Instant", "mana_cost": "{2}{U}"}
    reversible = raw_card(layout="reversible_card", card_faces=[face, face])
    for field in ("oracle_id", "cmc", "type_line"):
        del reversible[field]

    [card] = read_cards(write_bulk(tmp_path / "bulk.gz", reversible))

    assert card.mana_cost == "{2}{U}"


def test_reads_the_finishes_with_the_names_the_collection_uses(tmp_path: Path) -> None:
    raw = raw_card(finishes=["nonfoil", "foil", "etched"])

    [card] = read_cards(write_bulk(tmp_path / "bulk.gz", raw))

    assert card.finishes == ["normal", "foil", "etched"]


def test_ignores_a_finish_it_does_not_know(tmp_path: Path) -> None:
    raw = raw_card(finishes=["foil", "glossy"])

    [card] = read_cards(write_bulk(tmp_path / "bulk.gz", raw))

    assert card.finishes == ["foil"]


def test_a_card_without_finishes_has_none(tmp_path: Path) -> None:
    [card] = read_cards(write_bulk(tmp_path / "bulk.gz", raw_card()))

    assert card.finishes == []


def test_reads_the_rules_text_with_its_reminder_text(tmp_path: Path) -> None:
    text = "Reach (This creature can block creatures with flying.)\nDraw a card."

    [card] = read_cards(write_bulk(tmp_path / "bulk.gz", raw_card(oracle_text=text)))

    assert card.oracle_text == text


def test_joins_the_rules_texts_of_the_faces(tmp_path: Path) -> None:
    faces = [{"oracle_text": "Flying"}, {"oracle_text": ""}, {"oracle_text": "Draw a card."}]
    raw = raw_card(card_faces=faces)

    [card] = read_cards(write_bulk(tmp_path / "bulk.gz", raw))

    assert card.oracle_text == "Flying\n//\nDraw a card."


def test_a_reversible_card_has_its_rules_text_once(tmp_path: Path) -> None:
    face = {
        "oracle_id": ORACLE_ID,
        "cmc": 3.0,
        "type_line": "Instant",
        "oracle_text": "Draw a card.",
    }
    reversible = raw_card(layout="reversible_card", card_faces=[face, face])
    for field in ("oracle_id", "cmc", "type_line"):
        del reversible[field]

    [card] = read_cards(write_bulk(tmp_path / "bulk.gz", reversible))

    assert card.oracle_text == "Draw a card."


def test_a_card_without_rules_text_has_an_empty_one(tmp_path: Path) -> None:
    [card] = read_cards(write_bulk(tmp_path / "bulk.gz", raw_card()))

    assert card.oracle_text == ""


def tags_file(tmp_path: Path, *tags: dict[str, Any]) -> Path:
    path = tmp_path / "tags.gz"
    path.write_bytes(gzip.compress("".join(f"{json.dumps(tag)}\n" for tag in tags).encode()))
    return path


RAW_TAG = {
    "object": "tag",
    "id": str(UUID(int=1)),
    "label": "spot removal",
    "slug": "spot-removal",
    "type": "oracle",
    "parent_ids": [str(UUID(int=2))],
    "taggings": [{"oracle_id": ORACLE_ID, "weight": "median"}],
}


def test_reads_an_oracle_tag(tmp_path: Path) -> None:
    assert list(read_tags(tags_file(tmp_path, RAW_TAG))) == [
        TagData(
            id=UUID(int=1),
            name="spot removal",
            slug="spot-removal",
            parent_ids=(UUID(int=2),),
            oracle_ids=(UUID(ORACLE_ID),),
        )
    ]


def test_fails_on_a_tag_with_a_missing_field(tmp_path: Path) -> None:
    broken = {key: value for key, value in RAW_TAG.items() if key != "taggings"}

    with pytest.raises(ScryfallError, match="line 2"):
        list(read_tags(tags_file(tmp_path, RAW_TAG, broken)))


@pytest.mark.parametrize("contents", [b"", gzip.compress(b""), b"not gzip"])
def test_fails_on_an_empty_or_damaged_tags_file(tmp_path: Path, contents: bytes) -> None:
    path = tmp_path / "tags.gz"
    path.write_bytes(contents)

    with pytest.raises(ScryfallError):
        list(read_tags(path))


def test_downloads_the_oracle_tags(tmp_path: Path, scryfall_server: Any) -> None:
    download_oracle_tags(tmp_path / "tags.gz")

    assert (tmp_path / "tags.gz").read_bytes() == b"file contents"
    first = scryfall_server.call_args_list[0].args[0]
    assert first.full_url == "https://api.scryfall.com/bulk-data/oracle-tags"
    assert first.get_header("User-agent").startswith("brewvault/")


@pytest.mark.parametrize("field", ["label", "slug"])
def test_fails_on_a_tag_whose_text_is_missing(tmp_path: Path, field: str) -> None:
    with pytest.raises(ScryfallError, match="line 1"):
        list(read_tags(tags_file(tmp_path, RAW_TAG | {field: None})))
