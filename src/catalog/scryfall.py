"""Adapter for Scryfall's bulk data. Everything specific to their format stays here."""

import gzip
import json
import shutil
import zlib
from collections.abc import Iterator
from decimal import Decimal
from http.client import HTTPException, HTTPMessage, HTTPResponse
from importlib.metadata import version
from pathlib import Path
from typing import IO, Any
from urllib.request import HTTPRedirectHandler, Request, build_opener
from uuid import UUID

from catalog.services import CardData
from catalog.tags import TagData

_CARDS_URL = "https://api.scryfall.com/bulk-data/default-cards"
_TAGS_URL = "https://api.scryfall.com/bulk-data/oracle-tags"
_TIMEOUT_SECONDS = 60
# Their names for the finishes, and ours. Others are left out.
_FINISHES = {"nonfoil": "normal", "foil": "foil", "etched": "etched"}


class ScryfallError(Exception):
    """The bulk file could not be downloaded or read."""


class _HttpsRedirectsOnly(HTTPRedirectHandler):
    """urllib also follows redirects to http and ftp. This refuses them before the request."""

    def redirect_request(
        self,
        req: Request,
        fp: IO[bytes],
        code: int,
        msg: str,
        headers: HTTPMessage,
        newurl: str,
    ) -> Request | None:
        if not newurl.startswith("https://"):
            raise ScryfallError(f"Unexpected redirect address: {newurl}")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


urlopen = build_opener(_HttpsRedirectsOnly).open


def download_default_cards(destination: Path) -> None:
    _download(_CARDS_URL, destination)


def download_oracle_tags(destination: Path) -> None:
    _download(_TAGS_URL, destination)


def _download(bulk_url: str, destination: Path) -> None:
    try:
        with _open(bulk_url, "application/json") as response:
            uri = str(json.load(response)["jsonl_download_uri"])
        # urlopen also reads file:// addresses.
        if not uri.startswith("https://"):
            raise ScryfallError(f"Unexpected download address: {uri}")
        with _open(uri, "*/*") as response, destination.open("wb") as file:
            shutil.copyfileobj(response, file)
    except (OSError, HTTPException, KeyError, ValueError) as error:
        raise ScryfallError(f"Could not download the bulk file: {error!r}") from error


def read_cards(path: Path) -> Iterator[CardData]:
    """Yield the paper cards of a gzipped JSON Lines file, one at a time."""
    for number, raw in _read_lines(path):
        try:
            card = _to_card(raw) if "paper" in raw["games"] else None
        except (KeyError, IndexError, TypeError, ValueError, ArithmeticError) as error:
            raise ScryfallError(f"Invalid card on line {number}: {error!r}") from error
        if card:
            yield card


def read_tags(path: Path) -> Iterator[TagData]:
    """Yield the oracle tags of a gzipped JSON Lines file, one at a time."""
    for number, raw in _read_lines(path):
        try:
            if not (isinstance(raw["label"], str) and isinstance(raw["slug"], str)):
                raise TypeError("the label and the slug must be text")
            tag = TagData(
                id=UUID(raw["id"]),
                name=raw["label"],
                slug=raw["slug"],
                parent_ids=tuple(UUID(parent) for parent in raw["parent_ids"] or []),
                oracle_ids=tuple(UUID(tagging["oracle_id"]) for tagging in raw["taggings"]),
            )
        except (KeyError, TypeError, ValueError, AttributeError) as error:
            raise ScryfallError(f"Invalid tag on line {number}: {error!r}") from error
        yield tag


def _read_lines(path: Path) -> Iterator[tuple[int, Any]]:
    """The JSON value of each line of a gzipped file, with its line number."""
    try:
        with gzip.open(path, "rt", encoding="utf-8") as lines:
            number = 0
            for number, line in enumerate(lines, start=1):
                try:
                    value = json.loads(line, parse_float=Decimal)
                except ValueError as error:
                    raise ScryfallError(f"Invalid JSON on line {number}: {error!r}") from error
                yield number, value
            # An empty file reads without error and would pass for a refresh that changed nothing.
            if number == 0:
                raise ScryfallError("The bulk file is empty")
    except (OSError, EOFError, UnicodeError, zlib.error) as error:
        raise ScryfallError(f"Could not read the bulk file: {error!r}") from error


def _open(url: str, accept: str) -> HTTPResponse:
    headers = {"User-Agent": f"brewvault/{version('brewvault')}", "Accept": accept}
    response: HTTPResponse = urlopen(Request(url, headers=headers), timeout=_TIMEOUT_SECONDS)
    return response


def _to_card(raw: dict[str, Any]) -> CardData:
    # Cards with several faces may carry some fields only on the faces.
    # Reversible cards have no oracle ID or mana value of their own. Both faces share them, so the
    # first face is enough; their types can differ (a few cards), so those are joined.
    gameplay = raw if "oracle_id" in raw else raw["card_faces"][0]
    if "type_line" in raw:
        type_line = raw["type_line"]
    else:
        type_line = " // ".join(face["type_line"] for face in raw["card_faces"])
    if "colors" in raw:
        colors = raw["colors"]
    else:
        colors = sorted({color for face in raw["card_faces"] for color in face.get("colors", [])})
    # A reversible card has the same cost on both faces, so only the first counts.
    if "mana_cost" in gameplay:
        mana_cost = gameplay["mana_cost"]
    else:
        costs = (face.get("mana_cost") for face in raw.get("card_faces", []))
        mana_cost = " // ".join(cost for cost in costs if cost)
    if "oracle_text" in raw:
        oracle_text = raw["oracle_text"]
    else:
        texts = (face.get("oracle_text") for face in raw.get("card_faces", []))
        # Without repeats: both faces of a reversible card say the same.
        oracle_text = "\n//\n".join(dict.fromkeys(text for text in texts if text))
    prices = raw["prices"]

    def price(key: str) -> Decimal | None:
        return None if prices.get(key) is None else Decimal(prices[key])

    return CardData(
        scryfall_id=UUID(raw["id"]),
        oracle_id=UUID(gameplay["oracle_id"]),
        name=raw["name"],
        lang=raw["lang"],
        type_line=type_line,
        colors=colors,
        mana_value=Decimal(gameplay["cmc"]),
        rarity=raw["rarity"],
        set_code=raw["set"],
        set_name=raw["set_name"],
        collector_number=raw["collector_number"],
        price_usd=price("usd"),
        price_usd_foil=price("usd_foil"),
        price_usd_etched=price("usd_etched"),
        price_eur=price("eur"),
        price_eur_foil=price("eur_foil"),
        mana_cost=mana_cost,
        oracle_text=oracle_text,
        color_identity=raw.get("color_identity", []),
        finishes=[_FINISHES[name] for name in raw.get("finishes", []) if name in _FINISHES],
    )
