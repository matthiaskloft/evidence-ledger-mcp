"""Load the evidence ledger schema and validate records against it."""

from __future__ import annotations

import json
import re
from functools import cache
from importlib.resources import files
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator, ValidationError

MAX_EXCERPT_WORDS = 25

SCHEMA_NAME = "evidence-ledger.schema.json"
# A source checkout has no packaged copy; the wheel gets one at build time.
REPO_SCHEMA = Path(__file__).resolve().parents[2] / "schema" / SCHEMA_NAME


@cache
def load_schema() -> dict[str, Any]:
    packaged = files("evidence_ledger_mcp") / SCHEMA_NAME
    text = packaged.read_text("utf-8") if packaged.is_file() else REPO_SCHEMA.read_text("utf-8")
    schema: dict[str, Any] = json.loads(text)
    return schema


LINK_MAP_SCHEMA_NAME = "link-map.schema.json"


@cache
def load_link_map_schema() -> dict[str, Any]:
    """The JSON Schema of the link map, which ships inside the package."""
    schema: dict[str, Any] = json.loads(
        (files("evidence_ledger_mcp") / LINK_MAP_SCHEMA_NAME).read_text("utf-8")
    )
    return schema


def _format_error(error: ValidationError, root: str) -> str:
    """Format one violation; an `anyOf` of plain `required` lists names its alternatives."""
    path = "/".join(map(str, error.absolute_path)) or root
    branches = error.validator_value if error.validator == "anyOf" else None
    if isinstance(branches, list) and all(
        isinstance(b, dict) and list(b) == ["required"] for b in branches
    ):
        names = ", ".join(name for b in branches for name in b["required"])
        return f"{path}: needs one of {names}"
    return f"{path}: {error.message}"


def private_fields() -> tuple[str, ...]:
    """The record fields a `private` marker may name, in the schema's order."""
    return tuple(load_schema()["$defs"]["private_field"]["enum"])


def private_errors(record: dict[str, Any]) -> list[str]:
    """Return a message naming the allowed fields if the record's `private` marker is invalid."""
    if "private" not in record:
        return []
    names, allowed = record["private"], private_fields()
    if (
        isinstance(names, list)
        and names
        and all(isinstance(name, str) and name in allowed for name in names)
        and len(set(names)) == len(names)
    ):
        return []
    return [f"private: must be a non-empty list of unique names from {', '.join(allowed)}"]


def link_map_errors(data: Any) -> list[str]:
    """Return one message per violation of the link map schema, empty if valid."""
    validator = Draft202012Validator(load_link_map_schema())
    return [
        _format_error(error, "<map>")
        for error in sorted(validator.iter_errors(data), key=lambda e: list(e.absolute_path))
    ]


def schema_version() -> str:
    """The schema version, read from its `$id` (legacy or versioned upstream namespace)."""
    match = re.search(r"/(?:schema/|schema-v)(\d+\.\d+\.\d+)/", load_schema()["$id"])
    if match is None:
        raise ValueError("schema $id carries no version")
    return match[1]


def header_errors(header: dict[str, Any]) -> list[str]:
    """Return one message per violation of the ledger header, empty if valid."""
    schema = {"$ref": "#/$defs/header", "$defs": load_schema()["$defs"]}
    validator = Draft202012Validator(schema)
    return [
        _format_error(error, "<header>")
        for error in sorted(validator.iter_errors(header), key=lambda e: list(e.absolute_path))
    ]


def record_errors(record: dict[str, Any]) -> list[str]:
    """Return one message per schema violation, empty if the record is valid."""
    validator = Draft202012Validator(load_schema())
    errors = [
        _format_error(error, "<record>")
        for error in sorted(validator.iter_errors(record), key=lambda e: list(e.absolute_path))
        if list(error.absolute_path)[:1] != ["private"]
    ]
    errors += private_errors(record)

    if isinstance(record.get("quote_focus"), str) and isinstance(record.get("quote"), str):
        try:
            focus_span(record["quote"], record["quote_focus"])
        except ValueError as exc:
            errors.append(f"quote_focus: {exc}")
    return errors


def focus_span(quote: str, focus: str) -> tuple[int, int]:
    """Locate a unique focus covering whole whitespace-separated tokens (as str.split() counts)."""
    start = quote.find(focus)
    if not focus.strip() or start < 0 or quote.find(focus, start + 1) >= 0:
        raise ValueError("must occur exactly once in quote")
    end = start + len(focus)
    if (
        focus[0].isspace()
        or focus[-1].isspace()
        or (start > 0 and not quote[start - 1].isspace())
        or (end < len(quote) and not quote[end].isspace())
    ):
        raise ValueError(
            "must cover whole whitespace-separated tokens of quote; "
            "include adjacent punctuation such as '(' or '.'"
        )
    count = len(focus.split())
    if count > MAX_EXCERPT_WORDS:
        raise ValueError(f"must contain at most {MAX_EXCERPT_WORDS} words")
    first = len(quote[:start].split())
    return first, first + count
