"""Records with `evidence_type: inference`: claims that rest on the authors' own reasoning."""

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

from evidence_ledger_mcp import checks, embed, export, ledger, links, migrate, summary
from evidence_ledger_mcp.schema import schema_version

INFERENCE: dict[str, Any] = {
    "claim": "Teams should keep ledgers.",
    "claim_type": "background",
    "contestable": True,
    "anchor": {"exact": "should keep ledgers"},
    "evidence_type": "inference",
    "relation": "supports",
    "justification": "Fewer unchecked citations outweigh the effort.",
}


@pytest.fixture
def path(tmp_path: Path) -> str:
    """A ledger with a reference, an inference drawn from it and one without premises."""
    target = str(tmp_path / "ledger.jsonl")
    ledger.create_ledger(target, WORK)
    ledger.add_record(target, RECORD, PROVENANCE)
    ledger.add_record(target, {**INFERENCE, "derived_from": ["R-0001"]}, PROVENANCE)
    ledger.add_record(
        target, {**INFERENCE, "claim": "A position.", "anchor": {"exact": "position"}}, PROVENANCE
    )
    return target


def set_version(path: str, version: str) -> None:
    header, records = ledger.read(path)
    lines = [{"ledger": {**header, "schema_version": version}}, *records]
    Path(path).write_text("".join(json.dumps(x) + "\n" for x in lines), "utf-8")


def version(path: str) -> str:
    return str(ledger.read(path)[0]["schema_version"])


def test_complete_inferences_are_no_gaps(path: str, tmp_path: Path) -> None:
    bib = tmp_path / "works.bib"
    bib.write_text("@article{exampleStudy2026, title={Example}}", "utf-8")
    result = checks.check_ledger(path, bibliography=str(bib), sources={"exampleStudy2026": QUOTE})
    assert result["gaps"] == {
        "missing_evidence": {},
        "claims_without_records": [],
        "withdrawn_premises": {},
        "keys_missing_from_bibliography": {},
    }
    assert result["quotes"] == {"matched": ["R-0001"], "not_found": [], "no_source": []}
    assert ledger.find_records(path, missing_evidence=True) == []
    assert ledger.validate_ledger(path) == []


def test_contestable_inference_needs_a_justification(path: str) -> None:
    bare = {k: v for k, v in INFERENCE.items() if k != "justification"}
    with pytest.raises(ValueError, match="'justification' is a required property"):
        ledger.add_record(path, bare, PROVENANCE)
    header, records = ledger.read(path)
    del records[2]["justification"]
    Path(path).write_text(
        "".join(json.dumps(x) + "\n" for x in [{"ledger": header}, *records]), "utf-8"
    )
    assert [r["id"] for r in ledger.find_records(path, missing_evidence=True)] == ["R-0003"]
    gaps = checks.check_ledger(path)["gaps"]
    assert gaps["missing_evidence"] == {"R-0003": ["justification"]}


@pytest.mark.parametrize("level", export.LEVELS)
def test_every_output_accepts_inferences(path: str, tmp_path: Path, level: str) -> None:
    for fmt in export.FORMATS:
        out = str(tmp_path / f"out.{fmt}")
        export.export_ledger(path, out, level, fmt)
        text = Path(out).read_text("utf-8")
        rows = json.loads(text)["records"] if fmt == "json" else ledger.read(out)[1]
        assert rows[1:] == ledger.read(path)[1][1:]
    assert ledger.validate_ledger(str(tmp_path / "out.jsonl")) == []

    html, md = tmp_path / "s.html", tmp_path / "s.md"
    summary.summarize_ledger(path, str(html), level)
    summary.summarize_ledger(path, str(md), level, format="markdown")
    page, text = html.read_text("utf-8"), md.read_text("utf-8")
    assert page.count('<span class="key">') == 1
    assert page.count("retrieved via") == text.count("retrieved via") == 1
    assert "### R-0002 (supports)" in text
    for shown in (page, text):
        assert shown.count("Evidence (1 source)") == 1
        assert shown.count("Evidence (1 record)") == 2
        assert INFERENCE["justification"] in shown.replace("\\", "")

    work = tmp_path / "work.html"
    work.write_text("<body><p>We cut unchecked citations, so should keep ledgers.</p></body>")
    result = embed.embed_ledger(path, str(work), str(tmp_path / "e.html"), level)
    assert result["located"] == 2
    assert result["not_located"] == ["C-0003"]


def test_links_skip_inferences(path: str) -> None:
    rows = links._rows(ledger.read(path)[1], include_withdrawn=True)
    assert [label for label, _ in rows] == ["R-0001"]


@pytest.mark.parametrize(
    ("premises", "message"),
    [(["R-0099"], "missing record R-0099"), (["R-0002"], "cycle"), (["R-0003"], "cycle")],
)
def test_bad_premises_are_refused(path: str, premises: list[str], message: str) -> None:
    ledger.update_record(path, "R-0003", {"derived_from": ["R-0002"]})
    before = Path(path).read_bytes()
    with pytest.raises(ValueError, match=message):
        ledger.update_record(path, "R-0002", {"derived_from": premises})
    assert Path(path).read_bytes() == before


def test_withdrawn_premise_is_listed_for_review(path: str, tmp_path: Path) -> None:
    ledger.withdraw_record(path, "R-0001", "Invented reason")
    assert checks.check_ledger(path)["gaps"]["withdrawn_premises"] == {"R-0002": ["R-0001"]}
    assert ledger.validate_ledger(path) == []

    out = str(tmp_path / "out.jsonl")
    with pytest.raises(ValueError, match="include_withdrawn=True"):
        export.export_ledger(path, out)
    export.export_ledger(path, out, include_withdrawn=True)
    assert ledger.validate_ledger(out) == []

    ledger.withdraw_record(path, "R-0002", "Invented reason")
    assert checks.check_ledger(path)["gaps"]["withdrawn_premises"] == {}


def test_justification_must_not_repeat_a_premise(path: str) -> None:
    copied = {"justification": f"Because {QUOTE.upper()}."}
    before = Path(path).read_bytes()
    message = r"justification of R-000\d repeats source text of its premise R-0001"
    with pytest.raises(ValueError, match=message):
        ledger.add_record(path, {**INFERENCE, **copied, "derived_from": ["R-0001"]}, PROVENANCE)
    with pytest.raises(ValueError, match=message):
        ledger.update_record(path, "R-0002", copied)
    with pytest.raises(ValueError, match=message):
        ledger.update_records(path, [{"id": "R-0002", "changes": copied}])
    # The same overlap can also arise from the premise's side.
    with pytest.raises(ValueError, match=message):
        ledger.update_record(path, "R-0001", {"quote": INFERENCE["justification"]})
    assert Path(path).read_bytes() == before


def test_hand_edited_premise_copy_is_reported(path: str, tmp_path: Path) -> None:
    header, records = ledger.read(path)
    records[1]["justification"] = f"Because {QUOTE}."
    lines = [{"ledger": header}, *records]
    Path(path).write_text("".join(json.dumps(x) + "\n" for x in lines), "utf-8")
    problem = "justification of R-0002 repeats source text of its premise R-0001"
    assert ledger.validate_ledger(path) == [problem]
    assert migrate.import_ledger(path, str(tmp_path / "new.jsonl"))["problems"] == [problem]

    # The premise may also be in a related ledger.
    own, other = str(tmp_path / "own.jsonl"), str(tmp_path / "other.jsonl")
    for target, record in ((own, records[1]), (other, records[0])):
        rows = [{"ledger": header}, record]
        Path(target).write_text("".join(json.dumps(x) + "\n" for x in rows), "utf-8")
    assert ledger.validate_ledger(own, related=[other]) == [problem]

    ledger.update_record(path, "R-0002", {"justification": INFERENCE["justification"]})
    assert ledger.validate_ledger(path) == []


def test_reference_becomes_an_inference(path: str) -> None:
    gone = ["key", "retrieved_via", "no_identifier_reason", "locator", "quote"]
    gone += ["quote_prefix", "quote_suffix"]
    added = ledger.add_record(path, {**RECORD, "claim": "Other.", "note": "Keep"}, PROVENANCE)
    changes = {"evidence_type": "inference", **dict.fromkeys(gone)}
    set_version_with_references_only(path, added["id"])
    changed = ledger.update_record(path, added["id"], changes)
    assert not {*gone, "quote_hash"} & changed.keys()
    assert version(path) == schema_version()
    assert ledger.validate_ledger(path) == []


def set_version_with_references_only(path: str, kept: str) -> None:
    header, records = ledger.read(path)
    lines = [{"ledger": header}, *(r for r in records if r["id"] == kept)]
    Path(path).write_text("".join(json.dumps(x) + "\n" for x in lines), "utf-8")
    set_version(path, "0.6.0")
    assert ledger.validate_ledger(path) == []


@pytest.mark.parametrize("old", ledger.SAME_RULES_VERSIONS)
def test_first_inference_moves_the_header(tmp_path: Path, old: str) -> None:
    target = str(tmp_path / "old.jsonl")
    ledger.create_ledger(target, WORK)
    set_version(target, old)
    ledger.add_record(target, RECORD, PROVENANCE)
    assert version(target) == old
    assert ledger.validate_ledger(target) == []
    imported = str(tmp_path / "imported.jsonl")
    assert migrate.import_ledger(target, imported)["problems"] == []
    assert version(imported) == schema_version() == "0.7.0"

    ledger.add_record(target, INFERENCE, PROVENANCE)
    assert version(target) == "0.7.0"
    assert ledger.validate_ledger(target) == []
    set_version(target, old)
    allowed = "" if old == "0.6.0" else "`private`, `withheld` or "
    assert ledger.validate_ledger(target) == [
        f"header: schema_version {old} does not allow the {allowed}inference records in this "
        "file; set it to 0.7.0"
    ]


async def lifecycle(tmp: Path) -> None:
    params = StdioServerParameters(command=sys.executable, args=["-m", "evidence_ledger_mcp"])
    async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
        await session.initialize()

        async def call(tool: str, **arguments: Any) -> Any:
            result = await session.call_tool(tool, arguments)
            assert not result.isError, result.content
            content = result.structuredContent or {}
            return content.get("result", content)

        path = str(tmp / "ledger.jsonl")
        assert (await call("schema_info"))["schema_version"] == "0.7.0"
        await call("create_ledger", path=path, work=WORK)
        await call("add_record", path=path, record=RECORD, provenance=PROVENANCE)
        added = await call(
            "add_record",
            path=path,
            record={**INFERENCE, "derived_from": ["R-0001"]},
            provenance=PROVENANCE,
        )
        assert await call("validate_record", record=added) == []
        assert await call("get_record", path=path, id="R-0002") == added
        await call("update_record", path=path, id="R-0002", changes={"note": "Reviewed"})
        assert await call("find_records", path=path, missing_evidence=True) == []
        await call("withdraw_record", path=path, id="R-0001", reason="Invented")
        gaps = (await call("check_ledger", path=path))["gaps"]
        assert gaps["withdrawn_premises"] == {"R-0002": ["R-0001"]}
        assert await call("validate_ledger", path=path) == []


def test_inference_over_stdio(tmp_path: Path) -> None:
    anyio.run(lifecycle, tmp_path)
