from __future__ import annotations

import json
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

import pytest
from markdown_it import MarkdownIt
from markdown_it.token import Token

from evidence_ledger_mcp import export, ledger, summary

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


# --- Markdown format -------------------------------------------------------------------------

MD = MarkdownIt("gfm-like")
HOSTILE = "<afterwards> *x* _y_ `z` ~~w~~ [a](b) | # & \\ \\*"


def edit_last(path: str, **fields: Any) -> None:
    """Set fields on the last record by hand, past the validation add_record applies."""
    lines = Path(path).read_text("utf-8").splitlines()
    lines[-1] = json.dumps({**json.loads(lines[-1]), **fields})
    Path(path).write_text("\n".join(lines) + "\n", "utf-8")


def write_md(path: str, name: str = "summary.md", **kwargs: Any) -> str:
    out = str(Path(path).parent / name)
    summary.summarize_ledger(path, out, format="markdown", **kwargs)
    return Path(out).read_text("utf-8")


def visible(inline: Token) -> str:
    """The text a reader sees in an inline token: literal text, code and link text."""
    parts = []
    for child in inline.children or []:
        if child.type in {"text", "code_inline"}:
            parts.append(child.content)
        elif child.type in {"softbreak", "hardbreak"}:
            parts.append("\n")
    return "".join(parts)


def all_types(text: str) -> set[str]:
    types: set[str] = set()
    for token in MD.parse(text):
        types.add(token.type)
        types.update(child.type for child in token.children or [])
    return types


def headings(text: str) -> list[tuple[str, str]]:
    tokens = MD.parse(text)
    return [
        (t.tag, visible(tokens[i + 1])) for i, t in enumerate(tokens) if t.type == "heading_open"
    ]


def inlines(text: str) -> list[tuple[str, Token]]:
    """Each inline token with the blocks around it, outermost first."""
    out: list[tuple[str, Token]] = []
    stack: list[str] = []
    for token in MD.parse(text):
        if token.type.endswith("_open"):
            stack.append(token.type[:-5])
        elif token.type.endswith("_close"):
            stack.pop()
        elif token.type == "inline":
            out.append((" ".join(stack), token))
    return out


def seen(text: str) -> list[str]:
    return [visible(t) for _, t in inlines(text)]


def count_children(token: Token, kind: str) -> int:
    return sum(1 for c in token.children or [] if c.type == kind)


def test_ac_1_html_is_unchanged_by_the_format_argument(path: str) -> None:
    add(path)
    header, records = ledger.read(path)
    kept = [export.export_record(r, "full") for r in records]
    expected = summary.render(header, kept, "full").encode("utf-8")
    default = Path(path).parent / "default.html"
    explicit = Path(path).parent / "explicit.html"
    summary.summarize_ledger(path, str(default))
    summary.summarize_ledger(path, str(explicit), format="html")
    assert default.read_bytes() == explicit.read_bytes() == expected


def test_ac_2_html_result_keys(path: str) -> None:
    add(path)
    out = str(Path(path).parent / "summary.html")
    result = summary.summarize_ledger(path, out)
    assert result == {"path": out, "level": "full", "format": "html", "records": 1, "claims": 1}


def test_ac_3_markdown_is_written_exclusively(path: str) -> None:
    add(path, claim="Grüße, 数据")
    out = Path(path).parent / "summary.md"
    summary.summarize_ledger(path, str(out), format="markdown")
    assert "Grüße, 数据" in out.read_text("utf-8")
    before = out.read_bytes()
    with pytest.raises(FileExistsError):
        summary.summarize_ledger(path, str(out), format="markdown")
    assert out.read_bytes() == before


def test_ac_4_markdown_result_has_no_ledger_text(path: str) -> None:
    add(path)
    out = str(Path(path).parent / "summary.md")
    result = summary.summarize_ledger(path, out, format="markdown")
    assert result == {
        "path": out,
        "level": "full",
        "format": "markdown",
        "records": 1,
        "claims": 1,
    }


def test_ac_5_headings_and_no_html(path: str) -> None:
    add(path, claim="Second claim.", claim_id="C-0002")
    add(path, claim="First claim.", claim_id="C-0001", key="otherStudy2026", relation="contrasts")
    text = write_md(path)
    assert headings(text) == [
        ("h1", "Example work: evidence ledger summary"),
        ("h2", "C-0001: First claim."),
        ("h3", "R-0002: otherStudy2026 (contrasts)"),
        ("h2", "C-0002: Second claim."),
        ("h3", "R-0001: exampleStudy2026 (supports)"),
    ]
    assert "html_block" not in all_types(text)
    assert not any(tag in text for tag in ("<script", "<style", "<html"))


def test_ac_5_title_falls_back_and_empty_ledger(tmp_path: Path) -> None:
    target = str(tmp_path / "ledger.jsonl")
    ledger.create_ledger(target, WORK)
    lines = Path(target).read_text("utf-8").splitlines()
    header = json.loads(lines[0])
    del header["ledger"]["work"]["title"]
    Path(target).write_text(json.dumps(header) + "\n", "utf-8")
    text = write_md(target)
    assert headings(text) == [("h1", "Evidence ledger: evidence ledger summary")]
    assert {"claims: 0", "records: 0"} <= set(seen(text))


def test_ac_6_header_claim_and_anchor_sections(path: str) -> None:
    header = json.loads(Path(path).read_text("utf-8").splitlines()[0])
    header["ledger"].update(description="A ledger description.", notes="A header note.")
    header["ledger"]["work"]["location"] = "docs/paper.qmd"
    Path(path).write_text(json.dumps(header) + "\n", "utf-8")
    anchor = {"prefix": "We saw that ", "exact": "ledgers cut", "suffix": " errors."}
    add(path, claim_id="C-0001", importance="critical", importance_reason="Key.", anchor=anchor)
    add(path, claim_id="C-0001", key="same2026", importance="critical", anchor=anchor)
    for key, exact in (("a2026", "A"), ("b2026", "B")):
        add(path, claim_id="C-0002", claim="Other.", key=key, anchor={"exact": exact})
    add(path, claim_id="C-0002", claim="Other.", key="c2026")
    lines = Path(path).read_text("utf-8").splitlines()
    lines[-1] = json.dumps({k: v for k, v in json.loads(lines[-1]).items() if k != "anchor"})
    Path(path).write_text("\n".join(lines) + "\n", "utf-8")
    text = write_md(path)
    items = [visible(t) for b, t in inlines(text) if b.endswith("list_item paragraph")]
    assert items[:4] == [
        "work: manuscript",
        "claims: 2",
        "records: 5",
        "quotes shown: complete",
    ]
    assert items[4].startswith("schema: ") and items[4] != "schema: "
    assert items[5].startswith("created: ") and items[5] != "created: "
    assert items[6] == "location: docs/paper.qmd"
    assert "type: empirical" in items and "importance: critical" in items
    assert items.count("contestable: yes") == 2  # one per claim section
    paragraphs = [(visible(t), t) for b, t in inlines(text) if b == "paragraph"]
    plain = [v for v, _ in paragraphs]
    assert plain[:2] == ["Description: A ledger description.", "Notes: A header note."]
    shared = "In the work: We saw that ledgers cut errors."
    assert plain.count(shared) == 1  # once for the claim, not per record
    assert count_children(next(t for v, t in paragraphs if v == shared), "strong_open") == 2
    assert plain.count("No anchor recorded.") == 1
    assert "In the work: A" in plain and "In the work: B" in plain


def test_ac_7_record_details(path: str) -> None:
    add(path, quote="Before claim holds. After.")
    edit_last(path, note="A note.", no_identifier_reason="No id.", quote_focus="claim holds")
    ledger.withdraw_record(path, "R-0001", "Duplicate")
    text = write_md(path, include_withdrawn=True)
    quote = next(t for b, t in inlines(text) if b == "blockquote paragraph")
    assert visible(quote) == "Before claim holds. After."
    assert count_children(quote, "strong_open") == 1
    flat = seen(text)
    for line in (
        "withdrawn: Duplicate",
        "Why: The quoted sentence states both counts.",
        "Note: A note.",
        "No identifier reason: No id.",
        "locator: page 4",
        "evidence type: reference",
        "retrieved via: pdf",
        "source: doi 10.1000/example",
    ):
        assert line in flat, line
    assert any(v.startswith("added by: agent") for v in flat)


def test_ac_7_focus_without_single_occurrence_is_not_bold(path: str) -> None:
    add(path, quote="aa bb aa")
    edit_last(path, quote_focus="aa")
    add(path, quote="aa bb", key="other2026")
    edit_last(path, quote_focus="zz")
    text = write_md(path)
    assert not any("**" in line for line in text.splitlines() if line.startswith(">"))


def test_ac_8_hostile_text_is_literal(path: str) -> None:
    add(path, claim=f"Claim {HOSTILE}", quote=f"Quote {HOSTILE}", justification=HOSTILE)
    edit_last(path, note=HOSTILE)
    text = write_md(path)
    flat = seen(text)
    assert f"C-0001: Claim {HOSTILE}" in flat
    assert f"Quote {HOSTILE}" in flat
    assert f"Why: {HOSTILE}" in flat and f"Note: {HOSTILE}" in flat
    types = all_types(text)
    assert not types & {"em_open", "s_open", "code_inline", "table_open", "html_inline"}
    assert "html_block" not in types
    hrefs = [
        c.attrGet("href")
        for _, i in inlines(text)
        for c in i.children or []
        if c.type == "link_open"
    ]
    assert hrefs == ["https://doi.org/10.1000/example"]


def test_ac_9_newline_in_claim_text_stays_in_heading(path: str) -> None:
    add(path, claim="First line\nsecond line")
    text = write_md(path)
    assert ("h2", "C-0001: First line second line") in headings(text)
    assert not any(v.startswith("second line") for v in seen(text))


def test_ac_10_line_starts_are_escaped(path: str) -> None:
    add(path)
    edit_last(path, note="- a\n1. b\n+ c\n= d\n--- e\n2) f")
    text = write_md(path)
    for raw in ("\\- a", "1\\. b", "\\+ c", "\\= d", "\\--- e", "2\\) f"):
        assert raw in text, raw
    assert not all_types(text) & {"ordered_list_open", "hr"}
    baseline = Path(path).parent / "baseline.md"
    edit_last(path, note="Plain.")
    summary.summarize_ledger(path, str(baseline), format="markdown")
    bullets = [t for t in MD.parse(text) if t.type == "bullet_list_open"]
    assert len(bullets) == len(
        [t for t in MD.parse(baseline.read_text("utf-8")) if t.type == "bullet_list_open"]
    )
    assert [tag for tag, _ in headings(text)] == ["h1", "h2", "h3"]
    note = next(v for v in seen(text) if v.startswith("Note:"))
    assert note.splitlines() == ["Note: - a", "1. b", "+ c", "= d", "--- e", "2) f"]


def test_ac_11_only_http_urls_and_dois_are_links(path: str) -> None:
    add(path, doi="10.1000/a(b)c")
    edit_last(path, url="https://example.org/a_b?q=1")
    add(path, key="second2026", claim_id="C-0002", claim="Two.")
    edit_last(path, url="javascript:alert(1)")
    text = write_md(path)
    hrefs = {
        c.attrGet("href")
        for _, inl in inlines(text)
        for c in inl.children or []
        if c.type == "link_open"
    }
    assert "https://example.org/a_b?q=1" in hrefs
    assert {"https://doi.org/10.1000/a(b)c", "https://doi.org/10.1000/a%28b%29c"} & hrefs
    assert not any("javascript" in str(h) for h in hrefs)
    assert any(v.endswith("; javascript:alert(1)") for v in seen(text))


def test_ac_12_hostile_samples(path: str) -> None:
    long_note = "word " * 1000
    add(path, quote="Line one\nline two\n\nline four")
    edit_last(
        path,
        note="Grüße, 数据 @someone see https://example.org/x_y.\n" + long_note,
        justification="",
        quote_prefix="",
    )
    text = write_md(path)
    inl = inlines(text)
    assert [visible(t) for b, t in inl if b.startswith("blockquote")] == [
        "Line one\nline two",
        "line four",
    ]
    assert sum(1 for t in MD.parse(text) if t.type == "blockquote_open") == 1
    note = next(t for _, t in inl if visible(t).startswith("Note:"))
    assert "Grüße, 数据 @someone see https://example.org/x_y." in visible(note)
    assert visible(note).split("\n", 1)[1].split() == long_note.split()
    link = next(c for c in note.children or [] if c.type == "link_open")
    assert link.attrGet("href") == "https://example.org/x_y"
    assert not any(v.endswith(":") for v in seen(text))
    assert "Why:" not in text and "Quote prefix:" not in text


def test_ac_13_levels_limit_quotes(path: str) -> None:
    add(path)
    masked = write_md(path, level="masked")
    assert "Ledger records" in masked and "per manuscript" in masked
    assert "unchecked citations from 40" not in masked
    locator = write_md(path, "locator.md", level="locator")
    assert "blockquote_open" not in all_types(locator)
    assert "Ledger records" not in locator


def test_ac_14_withdrawn_only_on_request(path: str) -> None:
    add(path)
    add(path, key="second2026")
    ledger.withdraw_record(path, "R-0001", "Duplicate")
    out = str(Path(path).parent / "a.md")
    assert summary.summarize_ledger(path, out, format="markdown")["records"] == 1
    assert "withdrawn" not in Path(out).read_text("utf-8")
    out = str(Path(path).parent / "b.md")
    result = summary.summarize_ledger(path, out, format="markdown", include_withdrawn=True)
    assert result["records"] == 2
    assert "withdrawn: Duplicate" in seen(Path(out).read_text("utf-8"))


def test_ac_15_failed_publication_check_writes_nothing(path: str) -> None:
    add_with_note(path, f"Says: {QUOTE.upper()}!")
    out = Path(path).parent / "summary.md"
    with pytest.raises(ValueError, match="R-0001"):
        summary.summarize_ledger(path, str(out), level="masked", format="markdown")
    assert not out.exists()


def test_ac_16_unknown_format_is_refused(path: str) -> None:
    add(path)
    out = Path(path).parent / "summary.pdf"
    with pytest.raises(ValueError, match=r"^format must be one of html, markdown$"):
        summary.summarize_ledger(path, str(out), format="pdf")
    assert not out.exists()


class HtmlSummary(HTMLParser):
    """Reads claims and per-record visible texts from the HTML summary."""

    def __init__(self) -> None:
        super().__init__()
        self.claims: list[dict[str, Any]] = []
        self.open: tuple[str, str] | None = None
        self.buf: list[str] = []
        self.label: list[str] | None = None
        self.last = ""

    def record(self) -> dict[str, Any] | None:
        records = self.claims[-1]["records"] if self.claims else []
        return records[-1] if records else None

    def start(self, tag: str, kind: str) -> None:
        self.open = (tag, kind)
        self.buf = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        cls = attributes.get("class") or ""
        if tag == "section" and cls == "claim":
            self.claims.append({"records": []})
        elif tag == "article":
            self.claims[-1]["records"].append({"id": attributes["data-record"], "fields": {}})
        elif tag == "p" and cls == "claim-text":
            self.start(tag, "claim")
        elif tag == "span" and cls == "id" and self.open and self.open[1] == "claim":
            self.claim_text = list(self.buf)
            self.start(tag, "claim_id")
        elif tag == "span" and cls == "key":
            self.start(tag, "key")
        elif tag in {"blockquote", "dt", "dd"}:
            self.start(tag, tag)
        elif tag == "p" and cls in {"note", "justification"}:
            self.start(tag, "prose")
        elif tag == "b" and self.open and self.open[1] == "prose":
            self.label = []

    def handle_data(self, data: str) -> None:
        if self.label is not None:
            self.label.append(data)
        elif self.open:
            self.buf.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "b" and self.label is not None:
            self.last = "".join(self.label).rstrip(":")
            self.label = None
            return
        if not self.open or self.open[0] != tag:
            return
        kind, text = self.open[1], " ".join("".join(self.buf).split())
        self.open = None
        if kind == "claim_id":
            self.claims[-1]["id"] = text
            self.start("p", "claim")
            return
        rec = self.record()
        if kind == "claim":
            self.claims[-1]["text"] = text
        elif rec is None:
            return
        elif kind == "key":
            rec["key"] = text
        elif kind == "blockquote":
            rec["quote"] = text
        elif kind == "dt":
            self.last = text
        else:  # prose paragraph or dd: the value of the label read last
            rec["fields"][self.last] = text


def html_claims(html: str) -> list[dict[str, Any]]:
    page = HtmlSummary()
    page.feed(html)
    return page.claims


def markdown_claims(text: str) -> list[dict[str, Any]]:
    claims: list[dict[str, Any]] = []
    tokens = MD.parse(text)
    stack: list[str] = []
    for i, token in enumerate(tokens):
        if token.type == "heading_open" and token.tag in {"h2", "h3"}:
            heading = " ".join(visible(tokens[i + 1]).split())
            first, _, rest = heading.partition(": ")
            if token.tag == "h2":
                claims.append({"id": first, "text": rest, "records": []})
            else:
                key = rest.rsplit(" (", 1)[0]
                claims[-1]["records"].append({"id": first, "key": key, "fields": {}})
        elif token.type == "inline" and claims and claims[-1]["records"]:
            rec = claims[-1]["records"][-1]
            content = " ".join(visible(token).split())
            if "blockquote_open" in stack:
                rec["quote"] = content
            elif any(c.type == "strong_open" for c in (token.children or [])[:2]):
                label, _, value = content.partition(": ")
                rec["fields"][label] = value
        if token.type.endswith("_open"):
            stack.append(token.type)
        elif token.type.endswith("_close"):
            stack.pop()
    return claims


def test_ac_21_markdown_and_html_show_the_same_texts(path: str) -> None:
    hostile = "Line one <b>&amp;</b> *x* _y_ `z`\nLine two # | Grüße, 数据"
    add(path, claim_id="C-0002", claim=hostile, quote=hostile, justification="Why.")
    edit_last(path, note=hostile, quote_prefix="", url="javascript:alert(1)", key="keyA2026")
    add(path, claim_id="C-0001", claim="Plain claim.", key="keyB2026")
    add(path, claim_id="C-0001", claim="Plain claim.", key="keyC2026", locator={"section": "5.2"})
    html_out = str(Path(path).parent / "summary.html")
    summary.summarize_ledger(path, html_out)
    from_html = html_claims(Path(html_out).read_text("utf-8"))
    from_md = markdown_claims(write_md(path))
    assert [c["id"] for c in from_md] == [c["id"] for c in from_html] == ["C-0001", "C-0002"]
    for md_claim, html_claim in zip(from_md, from_html, strict=True):
        assert md_claim["text"] == html_claim["text"]
        assert [r["id"] for r in md_claim["records"]] == [r["id"] for r in html_claim["records"]]
        for md_rec, html_rec in zip(md_claim["records"], html_claim["records"], strict=True):
            assert md_rec["key"] == html_rec["key"]
            assert md_rec.get("quote") == html_rec.get("quote")
            assert set(md_rec["fields"]) == set(html_rec["fields"])
            for label in ("Note", "locator"):
                assert md_rec["fields"].get(label) == html_rec["fields"].get(label)
    assert from_md[1]["records"][0]["fields"]["Note"] == " ".join(hostile.split())
    assert from_md[0]["records"][1]["fields"]["locator"] == "section 5.2"
