from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from evidence_ledger_mcp import ledger, summary

WORK = {"title": "Example work", "type": "manuscript"}
PROVENANCE = {"by_type": "agent", "by": "Claude Code", "model": "claude-opus-5-5"}
QUOTE = "Ledger records reduced unchecked citations from 40 to 3 per manuscript"
RECORD: dict[str, Any] = {
    "claim": "Ledgers cut unchecked citations.",
    "claim_type": "empirical",
    "contestable": True,
    "anchor": {"exact": "cut unchecked citations"},
    "key": "exampleStudy2026",
    "doi": "10.1000/example",
    "locator": {"page": 4, "chunk": {"index": 7, "sha256": "0" * 64}},
    "quote": QUOTE,
    "relation": "supports",
    "justification": "The quoted sentence states both counts.",
    "retrieved_via": "pdf",
}


@pytest.fixture
def path(tmp_path: Path) -> str:
    target = str(tmp_path / "ledger.jsonl")
    ledger.create_ledger(target, WORK)
    return target


def add(path: str, **changes: Any) -> dict[str, Any]:
    return ledger.add_record(path, {**RECORD, **changes}, PROVENANCE)


def add_with_note(path: str, note: str) -> None:
    """Add a record, then put a note on it by hand: add_record refuses such notes."""
    add(path)
    lines = Path(path).read_text("utf-8").splitlines()
    lines[-1] = json.dumps({**json.loads(lines[-1]), "note": note})
    Path(path).write_text("\n".join(lines) + "\n", "utf-8")


def write(path: str, **kwargs: Any) -> str:
    out = str(Path(path).parent / "summary.html")
    summary.summarize_ledger(path, out, **kwargs)
    return Path(out).read_text("utf-8")


def edit_last(path: str, **changes: Any) -> None:
    """Change the last record by hand (None removes a field): add_record refuses such values."""
    lines = Path(path).read_text("utf-8").splitlines()
    record = {**json.loads(lines[-1]), **changes}
    lines[-1] = json.dumps({k: v for k, v in record.items() if v is not None})
    Path(path).write_text("\n".join(lines) + "\n", "utf-8")


def write_md(path: str, **kwargs: Any) -> str:
    out = str(Path(path).parent / "summary.md")
    summary.summarize_ledger(path, out, format="markdown", **kwargs)
    return Path(out).read_text("utf-8")


def test_ac_1_html_result_has_format(path: str) -> None:
    add(path)
    out = str(Path(path).parent / "summary.html")
    result = summary.summarize_ledger(path, out, format="html")
    assert result == {"path": out, "level": "full", "format": "html", "records": 1, "claims": 1}
    other = str(Path(path).parent / "default.html")
    summary.summarize_ledger(path, other)
    assert Path(out).read_text("utf-8") == Path(other).read_text("utf-8")


def test_ac_2_markdown_file_and_result(path: str) -> None:
    add(path)
    out = Path(path).parent / "summary.md"
    result = summary.summarize_ledger(path, str(out), format="markdown")
    assert result == {
        "path": str(out),
        "level": "full",
        "format": "markdown",
        "records": 1,
        "claims": 1,
    }
    text = out.read_text("utf-8")
    assert not any(t in text for t in ("<script", "<style", "<html"))
    with pytest.raises(FileExistsError):
        summary.summarize_ledger(path, str(out), format="markdown")


def test_ac_3_markdown_structure(path: str) -> None:
    add(path, claim="Second claim.", claim_id="C-0002")
    add(
        path,
        claim="First claim.",
        claim_id="C-0001",
        anchor={"prefix": "We ", "exact": "cut", "suffix": " it"},
    )
    text = write_md(path)
    assert text.startswith("# Example work: evidence ledger summary\n")
    assert "- **work:** manuscript" in text and "- **claims:** 2" in text
    assert text.index("## C-0001: First claim.") < text.index("## C-0002: Second claim.")
    assert "- **type:** empirical" in text and "- **contestable:** yes" in text
    assert "**In the work:** We **cut** it" in text
    assert "### R-0001: exampleStudy2026 (supports)" in text


def test_ac_3_markdown_differing_anchors_and_empty(path: str) -> None:
    add(path, claim_id="C-0001")
    add(path, claim_id="C-0001", key="otherStudy2026", anchor={"exact": "other words"})
    add(path, claim_id="C-0001", key="thirdStudy2026")
    edit_last(path, anchor=None)
    text = write_md(path)
    assert text.count("**In the work:**") == 2 and "No anchor recorded." in text


def test_ac_3_markdown_empty_ledger(path: str) -> None:
    text = write_md(path)
    assert "- **claims:** 0" in text and "- **records:** 0" in text and "## " not in text


def test_ac_4_markdown_record_fields(path: str) -> None:
    add(path, quote_focus="unchecked citations", note="A note.", url="https://example.org/a(b)")
    ledger.withdraw_record(path, "R-0001", "Duplicate")
    text = write_md(path, include_withdrawn=True)
    assert "(https://example.org/a%28b%29)" in text
    assert "> Ledger records reduced **unchecked citations** from 40 to 3 per manuscript" in text
    assert "**Why:** The quoted sentence states both counts." in text
    assert "**Note:** A note." in text
    assert "**withdrawn: Duplicate**" in text
    assert "doi [10.1000/example](https://doi.org/10.1000/example)" in text
    assert "- **locator:** page 4" in text and "- **evidence type:** reference" in text
    assert "- **added by:** agent, Claude Code, claude-opus-5-5" in text


def test_ac_4_markdown_focus_not_unique(path: str) -> None:
    add(path)
    edit_last(path, quote="aa bb aa", quote_focus="aa")
    assert "> aa bb aa" in write_md(path)


def test_ac_5_markdown_escapes(path: str) -> None:
    add(
        path,
        claim="Line one\nline *two* <afterwards> [a](b)",
        note="intro\n- item\n1. first\n2) second",
    )
    text = write_md(path)
    assert "## C-0001: Line one line \\*two\\* \\<afterwards\\> \\[a\\](b)" in text
    assert "\\- item" in text and "1\\. first" in text and "2\\) second" in text
    assert "\n- item" not in text


def test_ac_5_markdown_quote_lines_keep_prefix(path: str) -> None:
    add(path)
    edit_last(path, quote="first\n\n- second\n# third")
    text = write_md(path)
    assert "> first\n>\n> \\- second\n> \\# third" in text


@pytest.mark.parametrize("url", ["javascript:alert(1)", "data:text/html,danger"])
def test_ac_5_markdown_unsafe_urls_are_text(path: str, url: str) -> None:
    add(path)
    edit_last(path, url=url)
    text = write_md(path)
    assert f"]({url}" not in text
    assert f"[{url}]" not in text
    assert "; " + url.replace("(", "(").replace("*", "\\*") in text


def test_ac_6_markdown_levels_and_check(path: str) -> None:
    add(path)
    add(path, key="gone2026")
    ledger.withdraw_record(path, "R-0002", "Duplicate")
    masked = write_md(path, level="masked")
    assert "Ledger records" in masked and "unchecked citations from 40" not in masked
    assert "gone2026" not in masked
    Path(path).parent.joinpath("summary.md").unlink()
    assert "> " not in write_md(path, level="locator")
    Path(path).parent.joinpath("summary.md").unlink()
    assert "gone2026" in write_md(path, include_withdrawn=True)


def test_ac_6_markdown_leaky_note_writes_nothing(path: str) -> None:
    add_with_note(path, f"Says: {QUOTE.upper()}!")
    out = Path(path).parent / "summary.md"
    with pytest.raises(ValueError, match="R-0001"):
        summary.summarize_ledger(path, str(out), level="masked", format="markdown")
    assert not out.exists()


def test_ac_7_unknown_format(path: str) -> None:
    with pytest.raises(ValueError, match="format must be one of"):
        summary.summarize_ledger(path, str(Path(path).parent / "x"), format="pdf")


def test_groups_by_claim_in_order(path: str) -> None:
    add(path, claim="Second claim.", claim_id="C-0002")
    add(path, claim="First claim.", claim_id="C-0001")
    add(path, claim="First claim.", claim_id="C-0001", key="otherStudy2026")
    out = str(Path(path).parent / "summary.html")
    result = summary.summarize_ledger(path, out)
    html = Path(out).read_text("utf-8")
    assert (result["records"], result["claims"], result["level"]) == (3, 2, "full")
    assert html.index("First claim.") < html.index("Second claim.")
    assert html.count("<section") == 2
    assert "<title>Example work: evidence ledger summary</title>" in html
    assert 'href="https://doi.org/10.1000/example"' in html
    assert "page 4" in html
    assert QUOTE in html


def test_escapes_values(path: str) -> None:
    add(path, claim="<script>alert(1)</script>")
    html = write(path)
    assert "<script>" not in html
    assert "&lt;script&gt;" in html


def test_withdrawn_only_on_request(path: str) -> None:
    add(path)
    ledger.withdraw_record(path, "R-0001", "Duplicate <b>")
    assert "withdrawn:" not in write(path)
    Path(path).parent.joinpath("summary.html").unlink()
    assert "withdrawn: Duplicate &lt;b&gt;" in write(path, include_withdrawn=True)


def test_masked_hides_middle_of_quote(path: str) -> None:
    add(path)
    html = write(path, level="masked")
    assert "Ledger records" in html
    assert "unchecked citations from 40" not in html


def test_locator_has_no_quote(path: str) -> None:
    add(path)
    assert "<blockquote" not in write(path, level="locator")


def test_leaky_note_writes_nothing(path: str) -> None:
    add_with_note(path, f"Says: {QUOTE.upper()}!")
    out = Path(path).parent / "summary.html"
    with pytest.raises(ValueError, match="R-0001"):
        summary.summarize_ledger(path, str(out), level="masked")
    assert not out.exists()


def test_refuses_to_overwrite_and_bad_arguments(path: str) -> None:
    add(path)
    out = Path(path).parent / "summary.html"
    out.write_text("keep", "utf-8")
    with pytest.raises(FileExistsError):
        summary.summarize_ledger(path, str(out))
    assert out.read_text("utf-8") == "keep"
    with pytest.raises(ValueError, match="differ"):
        summary.summarize_ledger(path, path)
    with pytest.raises(ValueError, match="level"):
        summary.summarize_ledger(path, str(out), level="all")


def test_everything_is_visible_text(path: str) -> None:
    add(path, note="A note.")
    html = write(path)
    assert "title=" not in html.replace("<title>", "")
    assert "<details" not in html
    assert "A note." in html
    assert "@media print" in html and "attr(href)" in html


@pytest.mark.parametrize(
    "url", ["javascript:alert(1)", "data:text/html,danger", "\tJavaScript:alert(1)"]
)
def test_unvalidated_urls_are_not_links(path: str, url: str) -> None:
    add(path)
    lines = Path(path).read_text("utf-8").splitlines()
    record = json.loads(lines[1])
    record["url"] = url
    lines[1] = json.dumps(record)
    Path(path).write_text("\n".join(lines) + "\n", "utf-8")
    html = write(path)
    assert f'href="{url}"' not in html
    assert url in html


def test_annotations_and_header_notes_are_visible(path: str) -> None:
    header = json.loads(Path(path).read_text("utf-8").splitlines()[0])
    header["ledger"].update(description="A ledger description.", notes="A header note.")
    Path(path).write_text(json.dumps(header) + "\n", "utf-8")
    add(
        path,
        importance="critical",
        importance_reason="The result depends on this claim.",
        quote_prefix="Before the passage.",
        quote_suffix="After the passage.",
        found_via={"route": "web_search", "source": "ledger comparison"},
    )
    html = write(path)
    assert "The result depends on this claim." in html
    assert "Before the passage." in html
    assert "After the passage." in html
    assert ledger.quote_hash(QUOTE) in html
    assert "ledger comparison" in html
    assert "A ledger description." in html
    assert "A header note." in html
    Path(path).parent.joinpath("summary.html").unlink()
    masked = write(path, level="masked")
    assert "Before the passage." not in masked
    assert "After the passage." not in masked


def test_grouping_preserves_different_anchors_and_reasons(path: str) -> None:
    add(path, claim_id="C-0001")
    add(
        path,
        claim_id="C-0001",
        anchor={"exact": "Another occurrence in the work."},
        contestable=False,
        contestable_reason="Established background.",
    )
    html = write(path)
    assert "Another occurrence in the work." in html
    assert "Established background." in html
    assert "<b>Contestable:</b> no" in html


@pytest.mark.parametrize("level", ["full", "masked", "locator"])
@pytest.mark.parametrize("exact", [None, "Another claim occurrence."])
def test_grouping_preserves_different_markers(path: str, level: str, exact: str | None) -> None:
    add(path, claim_id="C-0001", anchor={"marker": "Introduction [1]"})
    anchor = {"marker": "Discussion <2>"}
    if exact is not None:
        anchor["exact"] = exact
    add(path, claim_id="C-0001", anchor=anchor)
    html = write(path, level=level)
    assert "<b>Marker:</b> Introduction [1]" in html
    assert "<b>Marker:</b> Discussion &lt;2&gt;" in html
    if exact is not None:
        assert f"<mark>{exact}</mark>" in html


def test_contents_list_claims_only_when_several(path: str) -> None:
    add(path, claim_id="C-0001")
    assert 'class="toc"' not in summary.render(*ledger.read(path), "full")
    add(path, claim="Second claim.", claim_id="C-0002", relation="contrasts")
    html = summary.render(*ledger.read(path), "full")
    assert html.index('class="toc"') < html.index('<section class="claim"')
    assert '<a href="#claim-C-0002">' in html and 'id="claim-C-0002"' in html
    assert 'class="dot rel-contrasts"' in html and 'href="#contents"' in html
