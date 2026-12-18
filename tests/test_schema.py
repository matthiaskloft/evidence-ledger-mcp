import hashlib
import json
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator

from evidence_ledger_mcp.schema import load_schema, record_errors, schema_version
from evidence_ledger_mcp.server import schema_info, validate_record

RECORD: dict[str, Any] = {
    "id": "R-0001",
    "claim_id": "C-0001",
    "claim": "A claim.",
    "claim_type": "empirical",
    "contestable": False,
    "contestable_reason": "Example record",
    "anchor": {"exact": "A claim."},
    "key": "example2026",
    "no_identifier_reason": "Invented source for this test",
    "relation": "background",
    "retrieved_via": "pdf",
    "provenance": {"by_type": "human", "by": "Test", "date": "2026-10-30"},
}


def test_schema_is_valid_2020_12() -> None:
    Draft202012Validator.check_schema(load_schema())


def test_schema_version_is_semver() -> None:
    assert schema_version().count(".") == 2


def test_valid_record_has_no_errors() -> None:
    assert record_errors(RECORD) == []


def test_missing_field_is_reported() -> None:
    record = {k: v for k, v in RECORD.items() if k != "claim"}
    assert any("claim" in error for error in record_errors(record))


def test_ac_1_empty_anchor_names_alternatives() -> None:
    assert record_errors({**RECORD, "anchor": {}}) == ["anchor: needs one of marker, exact"]


def test_ac_2_empty_locator_names_alternatives() -> None:
    record = {
        **RECORD,
        "contestable": True,
        "quote": "Secret quote text",
        "justification": "Because.",
        "locator": {},
    }
    del record["contestable_reason"]
    assert "locator: needs one of page, section, figure, table" in record_errors(record)


def test_ac_3_ac_4_missing_identifier_is_named_without_echoing_record() -> None:
    record = {k: v for k, v in RECORD.items() if k != "no_identifier_reason"}
    record["quote"] = "Secret quote text"
    errors = record_errors(record)
    assert errors == ["<record>: needs one of doi, isbn, url, no_identifier_reason"]
    assert not any("A claim." in e or "Secret quote text" in e for e in errors)
    assert record_errors({**record, "no_identifier_reason": "Invented"}) == []
    assert record_errors({**record, "doi": "10.1000/x"}) == []


def test_ac_7_other_errors_keep_wording_and_non_objects_do_not_crash() -> None:
    record = {k: v for k, v in RECORD.items() if k != "claim"}
    assert "<record>: 'claim' is a required property" in record_errors(record)
    errors = record_errors({**RECORD, "anchor": "x"})
    assert any("is not of type 'object'" in e for e in errors)


def test_ac_6_add_record_description_lists_required_fields() -> None:
    import asyncio

    from evidence_ledger_mcp.server import mcp

    tool = next(t for t in asyncio.run(mcp.list_tools()) if t.name == "add_record")
    description = tool.description or ""
    required = set(load_schema()["required"]) - {"id", "claim_id", "provenance"}
    for name in [*required, "no_identifier_reason", "by_type", "by", "quote_hash"]:
        assert f"`{name}`" in description, name


def test_tools_wrap_the_schema_module() -> None:
    from importlib.metadata import version

    assert schema_info() == {
        "server_version": version("evidence-ledger-mcp"),
        "schema_version": schema_version(),
    }
    assert validate_record(RECORD) == []


def test_focus_requires_quote() -> None:
    assert any("quote" in error for error in record_errors({**RECORD, "quote_focus": "phrase"}))


BOUNDARY_ERROR = (
    "quote_focus: must cover whole whitespace-separated tokens of quote; "
    "include adjacent punctuation such as '(' or '.'"
)


# GH-96 AC-1
def test_focus_boundary_error_names_whole_tokens() -> None:
    record = {
        **RECORD,
        "quote": "The method finds the error, not its source.",
        "quote_focus": "not its source",
    }
    errors = record_errors(record)
    assert [e for e in errors if "quote_focus" in e] == [BOUNDARY_ERROR]
    assert not any("word boundaries" in e for e in errors)


# GH-96 AC-3
@pytest.mark.parametrize(
    ("quote", "focus", "accepted"),
    [
        ("The method finds the error, not its source.", "not its source", False),
        ("The sample grew (8.0% per year).", "8.0%", False),
        ("The method finds the error, not its source.", "not its source.", True),
        ("It is not its source in the data.", "not its source", True),
        ("A focus", "A", True),
        ("A focus", "focus", True),
        ("citations", "cit", False),
    ],
)
def test_focus_acceptance_is_unchanged(quote: str, focus: str, accepted: bool) -> None:
    errors = record_errors({**RECORD, "quote": quote, "quote_focus": focus})
    assert (not any("quote_focus" in e for e in errors)) is accepted


def test_vendored_schema_matches_pin() -> None:
    directory = Path(__file__).resolve().parents[1] / "schema"
    pin = json.loads((directory / "UPSTREAM.json").read_text(encoding="utf-8"))
    assert pin["version"] == schema_version()
    assert pin["tag"] == f"schema-v{pin['version']}"
    assert len(pin["revision"]) == 40
    for name, expected in pin["files"].items():
        assert hashlib.sha256((directory / name).read_bytes()).hexdigest() == expected, name
