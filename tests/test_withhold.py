"""Withholding fields in exports: `withhold` for every record, `private` for single records."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import anyio
import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from test_export import PROVENANCE, QUOTE, RECORD, WORK

from evidence_ledger_mcp import embed, export, ledger, summary
from evidence_ledger_mcp.schema import private_fields, schema_version

ZOTERO = "zotero://select/library/items/ABCD1234"
PERSON = {"by_type": "human", "by": "Invented Person", "manuscript_rev": "abc123"}
FILLED: dict[str, Any] = {
    **RECORD,
    "note": "Working note",
    "importance": "critical",
    "importance_reason": "Main result",
    "found_via": {"route": "memory", "source": "Invented index"},
    "zotero_link": ZOTERO,
}
PUBLIC = ("masked", "locator")


@pytest.fixture
def path(tmp_path: Path) -> str:
    target = str(tmp_path / "ledger.jsonl")
    ledger.create_ledger(target, WORK, "About the ledger", "Working notes")
    return target


def run(path: str, level: str = "masked", **options: Any) -> tuple[dict[str, Any], list[Any]]:
    """Export, check that the file validates, and read it back."""
    out = str(Path(path).parent / f"out{len(list(Path(path).parent.iterdir()))}.jsonl")
    export.export_ledger(path, out, level, **options)
    assert ledger.validate_ledger(out) == []
    return ledger.read(out)


def set_header(path: str, **changes: Any) -> None:
    header, records = ledger.read(path)
    lines = [{"ledger": {**header, **changes}}, *records]
    Path(path).write_text("".join(json.dumps(x) + "\n" for x in lines), "utf-8")


def test_schema_fields_are_the_issues_fixed_set() -> None:
    assert (*private_fields(), *export.HEADER_PRIVATE_FIELDS) == (
        "note",
        "justification",
        "importance_reason",
        "contestable_reason",
        "no_identifier_reason",
        "zotero_link",
        "provenance.by",
        "provenance.manuscript_rev",
        "found_via.source",
        "notes",
        "description",
    )


@pytest.mark.parametrize("level", export.LEVELS)
def test_withhold_changes_only_the_named_fields(path: str, level: str) -> None:
    ledger.add_record(path, FILLED, PERSON)
    ledger.add_record(path, RECORD, PROVENANCE)
    plain_header, plain = run(path, level)
    header, records = run(path, level, withhold=["provenance.by", "note"])

    assert header == {**plain_header, "withheld": ["note", "provenance.by"]}
    expected = json.loads(json.dumps(plain))
    expected[0]["note"] = "withheld"
    for record in expected:
        record["provenance"]["by"] = "withheld"
    assert records == expected
    assert "note" not in records[1]


@pytest.mark.parametrize("level", export.LEVELS)
def test_every_field_can_be_withheld(path: str, level: str) -> None:
    ledger.add_record(path, FILLED, PERSON)
    ledger.add_record(
        path,
        {**RECORD, "contestable": False, "contestable_reason": "Common knowledge"},
        PROVENANCE,
    )
    names = [*private_fields(), *export.HEADER_PRIVATE_FIELDS]
    header, records = run(path, level, withhold=names[::-1])

    assert header["withheld"] == names
    assert header["notes"] == header["description"] == "withheld"
    assert "zotero_link" not in records[0]
    assert records[0]["found_via"] == {"route": "memory", "source": "withheld"}
    assert records[0]["provenance"]["manuscript_rev"] == "withheld"
    assert records[1]["contestable_reason"] == "withheld"
    assert [r["quote_hash"] for r in records] == [ledger.quote_hash(QUOTE)] * 2


def test_private_applies_at_public_levels_only(path: str) -> None:
    ledger.add_record(path, {**FILLED, "private": ["justification", "zotero_link"]}, PERSON)
    ledger.add_record(path, FILLED, PERSON)
    for level in PUBLIC:
        header, (marked, other) = run(path, level)
        assert marked["justification"] == "withheld"
        assert "zotero_link" not in marked
        assert marked["private"] == ["justification", "zotero_link"]
        assert (other["justification"], other["zotero_link"]) == (RECORD["justification"], ZOTERO)
        assert header["withheld"] == ["justification", "zotero_link"]
    header, (marked, _) = run(path, "full")
    assert (marked["justification"], marked["zotero_link"]) == (RECORD["justification"], ZOTERO)
    assert "withheld" not in header


def reports(path: str, level: str, withdrawn: bool = False) -> list[str]:
    """The HTML summary, the Markdown summary and the embedded copy in both layouts."""
    folder = Path(path).parent
    work = folder / "work.html"
    work.write_text(f"<html><body><p>{RECORD['anchor']['exact']}</p></body></html>", "utf-8")
    outs = [folder / f"{level}-{withdrawn}-{name}" for name in ("html", "md", *embed.LAYOUTS)]
    summary.summarize_ledger(path, str(outs[0]), level, withdrawn)
    summary.summarize_ledger(path, str(outs[1]), level, withdrawn, "markdown")
    for layout, out in zip(embed.LAYOUTS, outs[2:], strict=True):
        embed.embed_ledger(path, str(work), str(out), level, layout, withdrawn)
    return [out.read_text("utf-8") for out in outs]


@pytest.mark.parametrize("level", export.LEVELS)
def test_summaries_and_embeds_apply_private(path: str, level: str) -> None:
    # One plain word per field, so that no output format changes how it is written.
    texts = {field: f"Secret{n}" for n, field in enumerate(private_fields())}
    texts["zotero_link"] = ZOTERO
    record = {
        **RECORD,
        **{f: t for f, t in texts.items() if "." not in f},
        "importance": "critical",
        "found_via": {"route": "memory", "source": texts["found_via.source"]},
        "private": list(private_fields()),
    }
    person = {
        "by_type": "human",
        "by": texts["provenance.by"],
        "manuscript_rev": texts["provenance.manuscript_rev"],
    }
    ledger.add_record(path, record, person)
    for text in reports(path, level):
        # Markdown escapes the link's punctuation, so look for its item key.
        shown = {f for f, value in texts.items() if value.rpartition("/")[2] in text}
        assert shown == (set(texts) if level == "full" else set())
        assert text.count("withheld") == (0 if level == "full" else len(texts) - 1)


@pytest.mark.parametrize("level", PUBLIC)
def test_summaries_and_embeds_apply_a_withdrawn_records_marker(path: str, level: str) -> None:
    first = ledger.add_record(path, {**FILLED, "private": ["importance_reason"]}, PERSON)
    ledger.add_record(path, {**FILLED, "claim_id": first["claim_id"]}, PERSON)
    ledger.withdraw_record(path, first["id"], "Invented reason")
    for shown in (False, True):
        for text in reports(path, level, shown):
            assert "Main result" not in text
            assert ("Invented reason" in text) == shown


def test_summaries_and_embeds_refuse_an_invalid_marker(path: str) -> None:
    ledger.add_record(path, FILLED, PERSON)
    header, (record,) = ledger.read(path)
    lines = [{"ledger": header}, {**record, "private": ["nonsense"]}]
    Path(path).write_text("".join(json.dumps(x) + "\n" for x in lines), "utf-8")
    work = Path(path).with_name("work.html")
    work.write_text("<html><body></body></html>", "utf-8")
    out = Path(path).with_name("out.html")
    for level in PUBLIC:
        with pytest.raises(ValueError, match="Invalid private marker"):
            summary.summarize_ledger(path, str(out), level)
        with pytest.raises(ValueError, match="Invalid private marker"):
            embed.embed_ledger(path, str(work), str(out), level)
    assert not out.exists()


@pytest.mark.parametrize("withdrawn", [False, True])
def test_private_claim_level_field_covers_the_whole_claim(path: str, withdrawn: bool) -> None:
    first = ledger.add_record(path, {**FILLED, "private": ["importance_reason"]}, PERSON)
    ledger.add_record(path, {**FILLED, "claim_id": first["claim_id"]}, PERSON)
    ledger.add_record(path, FILLED, PERSON)
    if withdrawn:
        ledger.withdraw_record(path, first["id"], "Invented reason")
    _, records = run(path)
    reasons = [r["importance_reason"] for r in records]
    assert reasons == ["withheld"] * (1 if withdrawn else 2) + ["Main result"]


def test_withheld_field_cannot_fail_the_publication_check(path: str) -> None:
    ledger.add_record(path, RECORD, PROVENANCE)
    other = {**RECORD, "quote": "A different invented sentence", "note": QUOTE}
    added = ledger.add_record(path, other, PROVENANCE)
    with pytest.raises(ValueError, match="Publication check"):
        run(path)
    assert run(path, withhold=["note"])[1][1]["note"] == "withheld"
    ledger.update_record(path, added["id"], {"private": ["note"]})
    assert run(path)[1][1]["note"] == "withheld"


def test_nothing_withheld_leaves_no_header_field(path: str) -> None:
    ledger.add_record(path, {**RECORD, "private": ["note"]}, PROVENANCE)
    header, records = run(path, withhold=["zotero_link"])
    assert "withheld" not in header
    assert "note" not in records[0]


def test_exporting_an_export_keeps_its_withheld_list(path: str) -> None:
    ledger.add_record(path, FILLED, PERSON)
    out = str(Path(path).parent / "first.jsonl")
    export.export_ledger(path, out, "locator", withhold=["zotero_link"])
    assert run(out, "locator", withhold=["note"])[0]["withheld"] == ["note", "zotero_link"]


@pytest.mark.parametrize("name", ["claim", "quote", "private", "provenance", ""])
def test_unknown_withhold_name_is_refused(path: str, name: str) -> None:
    out = Path(path).parent / "out.jsonl"
    with pytest.raises(ValueError, match=r"allowed fields: note, .*found_via\.source, notes"):
        export.export_ledger(path, str(out), withhold=["note", name])
    assert not out.exists()


@pytest.mark.parametrize("marker", [["notes"], ["quote"], [], ["note", "note"], "note", [1], [[]]])
def test_invalid_marker_is_refused(path: str, marker: Any) -> None:
    ledger.add_record(path, FILLED, PERSON)
    before = Path(path).read_bytes()
    allowed = r"private: must be .* note, justification, .*found_via\.source"
    with pytest.raises(ValueError, match=allowed):
        ledger.add_record(path, {**FILLED, "private": marker}, PERSON)
    with pytest.raises(ValueError, match=allowed):
        ledger.update_record(path, "R-0001", {"private": marker})
    with pytest.raises(ValueError, match=allowed):
        ledger.update_records(path, [{"id": "R-0001", "changes": {"private": marker}}])
    assert Path(path).read_bytes() == before

    # A marker mistyped by hand must not let the field through.
    header, records = ledger.read(path)
    lines = [{"ledger": header}, {**records[0], "private": marker}]
    Path(path).write_text("".join(json.dumps(x) + "\n" for x in lines), "utf-8")
    out = Path(path).parent / "out.jsonl"
    for level in PUBLIC:
        with pytest.raises(ValueError, match=allowed):
            export.export_ledger(path, str(out), level)
    assert not out.exists()


def test_marker_can_be_removed(path: str) -> None:
    ledger.add_record(path, {**FILLED, "private": ["note"]}, PERSON)
    assert "private" not in ledger.update_record(path, "R-0001", {"private": None})
    assert run(path)[1][0]["note"] == "Working note"


@pytest.mark.parametrize("version", ["0.5.0", "0.5.1", "0.5.2"])
def test_header_moves_to_the_current_version_only_when_needed(path: str, version: str) -> None:
    ledger.add_record(path, FILLED, PERSON)
    set_header(path, schema_version=version)

    def current() -> str:
        return str(ledger.read(path)[0]["schema_version"])

    assert ledger.validate_ledger(path) == []
    assert run(path)[0]["schema_version"] == version
    assert run(path, withhold=["contestable_reason"])[0]["schema_version"] == version
    assert run(path, withhold=["note"])[0]["schema_version"] == schema_version()
    ledger.add_record(path, FILLED, PERSON)
    ledger.update_record(path, "R-0001", {"note": "Changed"})
    assert current() == version

    ledger.update_record(path, "R-0001", {"private": ["note"]})
    assert current() == schema_version()
    assert ledger.validate_ledger(path) == []
    ledger.update_record(path, "R-0001", {"private": None})
    set_header(path, schema_version=version)
    ledger.add_record(path, {**FILLED, "private": ["note"]}, PERSON)
    assert current() == schema_version()
    assert [r["id"] for r in ledger.read(path)[1]] == ["R-0001", "R-0002", "R-0003"]
    assert ledger.validate_ledger(path) == []


def test_version_that_has_private_fields_is_kept(path: str) -> None:
    set_header(path, schema_version="0.6.0")
    ledger.add_record(path, {**FILLED, "private": ["note"]}, PERSON)
    ledger.update_record(path, "R-0001", {"note": "Changed"})
    assert ledger.read(path)[0]["schema_version"] == "0.6.0"
    assert ledger.validate_ledger(path) == []
    assert run(path)[0]["schema_version"] == "0.6.0"


def test_moving_a_marked_record_updates_the_target_version(path: str, tmp_path: Path) -> None:
    target = str(tmp_path / "target.jsonl")
    ledger.create_ledger(target, WORK)
    set_header(target, schema_version="0.5.2")
    ledger.add_record(path, {**FILLED, "private": ["note"]}, PERSON)
    ledger.move_record(path, "R-0001", target)
    assert ledger.read(target)[0]["schema_version"] == schema_version()
    assert ledger.validate_ledger(target) == []


def test_private_under_an_older_header_is_reported_and_repaired(path: str) -> None:
    ledger.add_record(path, {**FILLED, "private": ["note"]}, PERSON)
    set_header(path, schema_version="0.5.2")
    assert any("does not allow the `private`" in p for p in ledger.validate_ledger(path))
    ledger.add_record(path, RECORD, PROVENANCE)
    assert ledger.validate_ledger(path) == []


@pytest.mark.parametrize("withheld", [["bogus"], "note", None, 5, [[]]])
def test_malformed_header_list_is_refused(path: str, withheld: Any) -> None:
    ledger.add_record(path, FILLED, PERSON)
    set_header(path, withheld=withheld, level="full")
    with pytest.raises(ValueError, match="header: withheld must be a list"):
        export.export_ledger(path, str(Path(path).parent / "out.jsonl"), "masked")


def test_malformed_parent_does_not_leak(path: str) -> None:
    ledger.add_record(path, {**FILLED, "private": ["provenance.by"]}, PERSON)
    header, records = ledger.read(path)
    lines = [{"ledger": header}, {**records[0], "provenance": "Invented Person"}]
    Path(path).write_text("".join(json.dumps(x) + "\n" for x in lines), "utf-8")
    with pytest.raises(ValueError, match=r"R-0001: cannot withhold provenance\.by"):
        export.export_ledger(path, str(Path(path).parent / "out.jsonl"), "masked")


HOSTILE = [
    "<script>alert(1)</script>",
    "first line\nsecond \u2028 line\r\n# heading",
    "SECRET " * 20_000,
    "Geheimnis ÄÖÜ 秘密 \u202e 🔒",
]


async def hostile_round_trip(tmp: Path) -> None:
    params = StdioServerParameters(command=sys.executable, args=["-m", "evidence_ledger_mcp"])
    async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
        await session.initialize()

        async def call(tool: str, **arguments: Any) -> None:
            result = await session.call_tool(tool, arguments)
            assert not result.isError, result.content

        path = str(tmp / "ledger.jsonl")
        await call("create_ledger", path=path, work=WORK, notes=HOSTILE[1])
        for text in HOSTILE:
            await call(
                "add_record",
                path=path,
                record={**RECORD, "justification": text, "note": text, "private": ["note"]},
                provenance={**PROVENANCE, "by": text},
            )
        for level in export.LEVELS:
            out = str(tmp / f"{level}.jsonl")
            fields = ["justification", "provenance.by", "notes"]
            await call("export_ledger", path=path, out=out, level=level, withhold=fields)
            assert ledger.validate_ledger(out) == []
            header, records = ledger.read(out)
            assert header["notes"] == "withheld"
            assert {r["justification"] for r in records} == {"withheld"}
            assert {r["provenance"]["by"] for r in records} == {"withheld"}
            notes = [r["note"] for r in records]
            assert notes == (HOSTILE if level == "full" else ["withheld"] * len(HOSTILE))
        refused = await session.call_tool(
            "export_ledger", {"path": path, "out": str(tmp / "no.jsonl"), "withhold": ["claim"]}
        )
        assert refused.isError and "allowed fields" in str(refused.content)


def test_hostile_text_over_stdio(tmp_path: Path) -> None:
    anyio.run(hostile_round_trip, tmp_path)
