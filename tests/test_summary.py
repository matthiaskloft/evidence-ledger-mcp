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


def add_edited(path: str, **fields: Any) -> None:
    """Add a record, then set fields on it by hand: add_record refuses some values."""
    add(path, key=f"editedStudy{len(Path(path).read_text('utf-8').splitlines())}")
    lines = Path(path).read_text("utf-8").splitlines()
    lines[-1] = json.dumps({**json.loads(lines[-1]), **fields})
    Path(path).write_text("\n".join(lines) + "\n", "utf-8")


def add_with_note(path: str, note: str) -> None:
    add_edited(path, note=note)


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
    add_edited(  # by hand: add_record refuses a record that disagrees on contestable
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


# Markdown summary, read as GitHub's Markdown shows it (markdown-it-py, gfm-like with linkify).

INLINE_TAGS = {"a", "b", "strong", "em", "mark", "code", "s"}
SKIPPED_TAGS = {"style", "script", "title"}
HTML_ONLY = {"contents", "Claims", "↑"}  # the contents list, which the Markdown does not have


class _Text(HTMLParser):
    """Visible text of HTML; block tags separate words, inline tags do not."""

    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self.skip = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.skip += tag in SKIPPED_TAGS
        self.parts.append("" if tag in INLINE_TAGS else " ")

    def handle_endtag(self, tag: str) -> None:
        self.skip -= tag in SKIPPED_TAGS
        self.parts.append("" if tag in INLINE_TAGS else " ")

    def handle_data(self, data: str) -> None:
        if not self.skip:
            self.parts.append(data)


def visible(html: str) -> str:
    parser = _Text()
    parser.feed(html)
    return " ".join("".join(parser.parts).split())


def words(html: str) -> set[str]:
    return {w for w in (w.strip(":;,()") for w in visible(html).split()) if w}


def gfm() -> MarkdownIt:
    return MarkdownIt("gfm-like", {"linkify": True})


def write_md(path: str, **kwargs: Any) -> str:
    out = str(Path(path).parent / "summary.md")
    summary.summarize_ledger(path, out, format="markdown", **kwargs)
    return Path(out).read_text("utf-8")


def collapse(text: str) -> str:
    return " ".join(text.split())


def children(md: str) -> list[Token]:
    return [c for t in gfm().parse(md) for c in t.children or []]


def after_label(md: str, label: str) -> list[Token]:
    """The inline tokens of the paragraph that starts with `**label:**`, after the label."""
    for token in gfm().parse(md):
        if token.type == "inline" and token.content.startswith(f"**{label}:**"):
            return (token.children or [])[3:]
    raise AssertionError(f"no {label} paragraph")


def shown(tokens: list[Token]) -> str:
    return collapse(
        "".join(
            " " if t.type == "softbreak" else t.content for t in tokens if t.type != "html_inline"
        )
    )


def test_ac_1_html_is_unchanged_by_format(path: str) -> None:
    add(path, claim_id="C-0001")
    add(path, claim="Second claim.", claim_id="C-0002", key="otherStudy2026")
    header, records = ledger.read(path)
    expected = summary.render(header, [export.export_record(r, "full") for r in records], "full")
    default = write(path)
    explicit = str(Path(path).parent / "explicit.html")
    result = summary.summarize_ledger(path, explicit, format="html")
    assert default == Path(explicit).read_text("utf-8") == expected
    assert result["format"] == "html"


def test_ac_2_result_keys_and_no_text(path: str) -> None:
    add(path)
    out = str(Path(path).parent / "summary.md")
    result = summary.summarize_ledger(path, out, format="markdown")
    assert set(result) == {"path", "level", "records", "claims", "format"}
    assert (result["format"], result["records"], result["claims"]) == ("markdown", 1, 1)
    assert not any(isinstance(v, str) and "citations" in v for v in result.values())


def test_ac_3_structure(path: str) -> None:
    add(path, claim="Second claim.", claim_id="C-0002")
    add(path, claim="First claim.", claim_id="C-0001")
    add(path, claim="First claim.", claim_id="C-0001", key="otherStudy2026")
    md = write_md(path)
    tokens = gfm().parse(md)
    heads = [
        (t.tag, tokens[i + 1].content) for i, t in enumerate(tokens) if t.type == "heading_open"
    ]
    assert [tag for tag, _ in heads] == ["h1", "h2", "h3", "h3", "h2", "h3"]
    assert heads[0][1] == "Example work: evidence ledger summary"
    assert heads[1][1].startswith("C-0001") and heads[4][1].startswith("C-0002")
    assert [h[1].split()[0] for h in heads if h[0] == "h3"] == ["R-0002", "R-0003", "R-0001"]
    types = [t.type for t in tokens]
    assert types.index("bullet_list_open") < next(i for i, t in enumerate(tokens) if t.tag == "h2")
    assert "<script" not in md and "evidence-ledger-data" not in md
    assert "contents" not in md.lower()


@pytest.mark.parametrize("level", ["full", "masked", "locator"])
def test_ac_4_same_information_as_html(path: str, level: str) -> None:
    add(path, claim="Second claim *two*.", claim_id="C-0002", note="A | b <i>\n- c", key="k_2")
    add(path, claim="First claim.", claim_id="C-0001", quote_focus="unchecked citations")
    # By hand: add_record refuses a record that disagrees on claim_type.
    add_edited(
        path, claim="First claim.", claim_id="C-0001", key="otherStudy2026", claim_type="method"
    )
    add(path, claim="Third claim.", claim_id="C-0003", anchor={"marker": "Intro", "exact": "x y"})
    ledger.withdraw_record(path, "R-0003", "Duplicate <b>")
    kwargs: dict[str, Any] = {"level": level, "include_withdrawn": True}
    from_html = words(write(path, **kwargs)) - HTML_ONLY
    from_md = words(gfm().render(write_md(path, **kwargs))) - HTML_ONLY
    assert from_md == from_html
    for token in (
        "Why",
        "Note",
        "In",
        "Evidence",
        "source",
        "locator",
        "added",
        "k_2",
        "withdrawn",
    ):
        assert token in from_md


HOSTILE = [
    "* star _under_ `code` [a](b) # h | pipe \\ back ~ tilde ~~gone~~ **bold**",
    "<b>bold</b> <!-- comment --> &lt; & <script>x</script> <https://x.example/>",
    "| a | b |\n|---|---|\n| 1 | 2 |",
    "- dash\n+ plus\n= eq\n---\n1. one\n10) ten\n> quote\n#head\n    indent\n```\nfence\n```\n~~~",
    "javascript:alert(1) [x](javascript:alert(1)) @octocat #12 ftp://example.org",
    "Größe 日本語 🙂 العربية ‮rtl",
    "long " + "word " * 600,
    "a\r\nWindows\r\n\r\nline ends\r\n",
]
BLOCKS_FROM_TEXT = {"table_open", "html_block", "ordered_list_open", "code_block", "fence", "hr"}
INLINE_FROM_TEXT = {"em_open", "s_open", "image", "code_inline"}


@pytest.mark.parametrize("value", HOSTILE)
def test_ac_5_hostile_text_is_literal(path: str, value: str) -> None:
    add_with_note(path, value)
    md = write_md(path)
    assert shown(after_label(md, "Note")) == collapse(value)
    tokens = gfm().parse(md)
    assert not BLOCKS_FROM_TEXT & {t.type for t in tokens}
    assert [t.tag for t in tokens if t.type == "heading_open"] == ["h1", "h2", "h3"]
    assert [t.type for t in tokens].count("bullet_list_open") == 3
    inline = [c for c in children(md) if c.type != "html_inline"]
    assert not INLINE_FROM_TEXT & {c.type for c in inline}
    # Only the anchor's own bold is raw HTML.
    assert {c.content for c in children(md) if c.type == "html_inline"} <= {
        "<strong>",
        "</strong>",
    }
    hrefs = [c.attrs["href"] for c in children(md) if c.type == "link_open"]
    assert set(hrefs) <= {"https://doi.org/10.1000/example", "https://x.example/"}


def test_ac_5_empty_value_shows_nothing(path: str) -> None:
    add_with_note(path, "")
    assert "Note" not in write_md(path)


def test_ac_6_multiline_quote_is_one_blockquote(path: str) -> None:
    add(
        path,
        quote="first line\n\n- second\n# third\r\n1. fourth\n  indented\n",
        quote_focus="second",
    )
    tokens = gfm().parse(write_md(path))
    types = [t.type for t in tokens]
    start, end = types.index("blockquote_open"), types.index("blockquote_close")
    assert types.count("blockquote_open") == 1
    assert types[start + 1 : end] == ["paragraph_open", "inline", "paragraph_close"]
    assert (
        shown(tokens[start + 2].children or []) == "first line - second # third 1. fourth indented"
    )


def test_ac_7_links_only_for_http_and_doi(path: str) -> None:
    add(path, url="https://example.org/paper?a=1&b=(2)#frag_(x)")
    add_edited(path, url="javascript:alert(1)")
    add_edited(path, url="ftp://example.org/x", doi="10.1000/a b<c>")
    md = write_md(path)
    hrefs = [str(c.attrs["href"]) for c in children(md) if c.type == "link_open"]
    assert "https://example.org/paper?a=1&b=(2)#frag_(x)" in [
        h.replace("%28", "(").replace("%29", ")") for h in hrefs
    ]
    assert "https://doi.org/10.1000/example" in hrefs
    assert not any(h.startswith(("javascript", "ftp")) for h in hrefs)
    assert all(" " not in h and "<" not in h for h in hrefs)
    text = visible(gfm().render(md))
    assert "javascript:alert(1)" in text and "ftp://example.org/x" in text


def test_ac_8_bare_url_in_prose_is_an_autolink(path: str) -> None:
    add_with_note(path, "see https://example.org/a_b_c*d_ and (https://example.org/x_(y)).")
    tokens = after_label(write_md(path), "Note")
    opens = [i for i, c in enumerate(tokens) if c.type == "link_open"]
    urls = ["https://example.org/a_b_c*d_", "https://example.org/x_(y)"]
    assert len(opens) == 2
    for i, url in zip(opens, urls, strict=True):
        # Parentheses in the destination are percent-encoded; the URL is the same.
        assert str(tokens[i].attrs["href"]).replace("%28", "(").replace("%29", ")") == url
        assert tokens[i + 1].content == url
    assert shown(tokens) == f"see {urls[0]} and ({urls[1]})."


def test_ac_8_percent_escapes_stay_in_the_shown_url(path: str) -> None:
    add_with_note(path, "see https://example.org/%41 now")
    tokens = after_label(write_md(path), "Note")
    i = next(i for i, c in enumerate(tokens) if c.type == "link_open")
    assert tokens[i].attrs["href"] == "https://example.org/%41"
    assert tokens[i + 1].content == "https://example.org/%41"


def test_ac_7_text_without_a_scheme_is_never_a_link(path: str) -> None:
    add_with_note(path, "see www.example.org, name.py and example.org/f; v1.2 stays")
    tokens = after_label(write_md(path), "Note")
    assert not any(c.type == "link_open" for c in tokens)
    assert shown(tokens) == "see www.example.org, name.py and example.org/f; v1.2 stays"


@pytest.mark.parametrize(
    ("prefix", "exact", "suffix"),
    [
        ("prefix", "**exact**", "suffix"),
        ("Before<b>", "line *two*", "after"),
        ("a_", "_b_", "_c"),
        ("", "<x> & </strong>", "tail"),
        ("only prefix ", "exact", ""),
        ("a", "padded", "b"),
    ],
)
def test_ac_9_touching_anchor_stays_bold(path: str, prefix: str, exact: str, suffix: str) -> None:
    add(path, anchor={"prefix": prefix, "exact": exact, "suffix": suffix})
    html = gfm().render(write_md(path))
    block = html.split("<strong>In the work</strong>")[1].split("<p>")[1].split("</p>")[0]
    assert block.count("<strong>") == 1 and block.count("</strong>") == 1
    inner = block.split("<strong>")[1].split("</strong>")[0]
    assert visible(inner) == exact.strip()
    assert visible(block) == collapse(prefix + exact + suffix)


def test_ac_11_markdown_never_overwrites(path: str) -> None:
    add(path)
    out = Path(path).parent / "summary.md"
    out.write_text("keep me", "utf-8")
    with pytest.raises(FileExistsError):
        summary.summarize_ledger(path, str(out), format="markdown")
    assert out.read_text("utf-8") == "keep me"
    with pytest.raises(ValueError, match="out must differ"):
        summary.summarize_ledger(path, path, format="markdown")


def test_invalid_format_is_refused_before_writing(path: str) -> None:
    add(path)
    out = Path(path).parent / "summary.pdf"
    with pytest.raises(ValueError, match=r"format must be one of html, markdown"):
        summary.summarize_ledger(path, str(out), format="pdf")
    assert not out.exists()


FULL_HASH = "1a2b3c4d5e6f" + "0" * 52
HOSTILE_PATH = "dir/*a_b* [x](y) <b>bold</b> & 1. - @octocat www.example.org Übersicht 表 ✓"
HOSTILE_LOCATOR = (
    "line one\n- two\n1. three [a](javascript:x) https://example.org/x " + "long " * 249 + "long"
)
HASH12 = "sha256 1a2b3c4d5e6f"
ANALYSIS = {
    "report": {"path": "results/report.txt", "sha256": FULL_HASH, "locator": "Table 1"},
    "script": {"path": "analysis/run.R", "sha256": FULL_HASH},
}
ANALYSIS_TEXT = f"report: results/report.txt, Table 1, {HASH12}; script: analysis/run.R, {HASH12}"
SOURCE = {"path": "src/tool.py", "sha256": FULL_HASH, "locator": "run, L1-L9"}
SOURCE_TEXT = f"src/tool.py, run, L1-L9, {HASH12}"


def item_tokens(md: str, label: str) -> list[Token]:
    """The inline tokens of the list item `- **label:** ...`, after the label."""
    for token in gfm().parse(md):
        if token.type == "inline" and token.content.startswith(f"**{label}:**"):
            return (token.children or [])[3:]
    raise AssertionError(f"no {label} item")


def meta_row(html: str, label: str) -> str:
    start = html.index(f"<dt>{label}</dt><dd>") + len(f"<dt>{label}</dt><dd>")
    return html[start : html.index("</dd>", start)]


def add_artifact_records(path: str) -> None:
    add(path, key="firstStudy2026")
    add(path, key="secondStudy2026")
    add_edited(
        path,
        evidence_type="analysis_output",
        analysis=ANALYSIS,
        derived_from=["R-0001", "R-0002"],
    )
    add_edited(path, evidence_type="source_code", source_code=SOURCE)


# GH-92 AC-1, AC-3, AC-5
def test_markdown_shows_artifacts_and_derived_from_readably(path: str) -> None:
    add_artifact_records(path)
    md = write_md(path)
    assert shown(item_tokens(md, "analysis")) == ANALYSIS_TEXT
    assert shown(item_tokens(md, "source code")) == SOURCE_TEXT
    assert shown(item_tokens(md, "derived from")) == "R-0001, R-0002"
    assert FULL_HASH not in md and "'path'" not in md and "['" not in md


# GH-92 AC-2, AC-4, AC-6
def test_html_shows_artifacts_like_markdown(path: str) -> None:
    add_artifact_records(path)
    html = write(path)
    md = write_md(path)
    assert visible(meta_row(html, "analysis")) == ANALYSIS_TEXT
    assert visible(meta_row(html, "source code")) == SOURCE_TEXT
    assert visible(meta_row(html, "derived from")) == "R-0001, R-0002"
    for label in ("analysis", "source code", "derived from"):
        assert visible(meta_row(html, label)) == shown(item_tokens(md, label))
    for label in ("analysis", "source code"):
        row = meta_row(html, label)
        assert FULL_HASH not in row and "'path'" not in row and "{" not in row and "}" not in row


# GH-92 AC-7, AC-12
def test_markdown_artifact_hostile_text_is_literal_and_never_linked(path: str) -> None:
    add_edited(
        path,
        evidence_type="source_code",
        source_code={"path": HOSTILE_PATH, "sha256": FULL_HASH, "locator": HOSTILE_LOCATOR},
    )
    md = write_md(path)
    tokens = item_tokens(md, "source code")
    assert shown(tokens) == f"{collapse(HOSTILE_PATH)}, {collapse(HOSTILE_LOCATOR)}, {HASH12}"
    assert not INLINE_FROM_TEXT & {t.type for t in tokens}
    assert not [t for t in tokens if t.type in ("link_open", "html_inline")]
    assert not BLOCKS_FROM_TEXT & {t.type for t in gfm().parse(md)}


# GH-92 AC-7, AC-8
def test_empty_locator_and_short_hash_leave_no_dangling_comma(path: str) -> None:
    add_edited(
        path,
        evidence_type="analysis_output",
        analysis={
            "report": {"path": "r.txt", "sha256": "abc", "locator": ""},
            "script": {"path": "s.R"},
        },
    )
    expected = "report: r.txt, sha256 abc; script: s.R"
    assert shown(item_tokens(write_md(path), "analysis")) == expected
    assert visible(meta_row(write(path), "analysis")) == expected


# GH-92 AC-8, AC-13
def test_html_artifact_hostile_text_is_escaped_and_whole(path: str) -> None:
    add_edited(
        path,
        evidence_type="source_code",
        source_code={"path": HOSTILE_PATH, "sha256": FULL_HASH, "locator": HOSTILE_LOCATOR},
    )
    row = meta_row(write(path), "source code")
    assert "<b>" not in row and "<a" not in row and "&lt;b&gt;bold&lt;/b&gt; &amp;" in row
    assert visible(row) == f"{collapse(HOSTILE_PATH)}, {collapse(HOSTILE_LOCATOR)}, {HASH12}"


# GH-92 AC-12, AC-13
def test_artifact_urls_link_only_for_http_in_both_formats(path: str) -> None:
    add_edited(
        path,
        evidence_type="analysis_output",
        analysis={
            "report": {"url": "https://example.org/r.txt", "sha256": FULL_HASH, "locator": "T"},
            "script": {"url": "javascript:x", "sha256": FULL_HASH},
        },
    )
    md_tokens = item_tokens(write_md(path), "analysis")
    hrefs = [str(t.attrs["href"]) for t in md_tokens if t.type == "link_open"]
    assert hrefs == ["https://example.org/r.txt"]
    assert "javascript:x" in shown(md_tokens)
    row = meta_row(write(path), "analysis")
    assert row.count("<a ") == 1
    assert '<a href="https://example.org/r.txt">https://example.org/r.txt</a>' in row
    assert "javascript:x" in visible(row)


# GH-92 AC-9
def test_unexpected_artifact_shapes_fall_back_to_the_escaped_value(path: str) -> None:
    add_edited(path, evidence_type="analysis_output", analysis="<x>", derived_from="R-0001")
    add_edited(path, evidence_type="source_code", source_code=["a"])
    html = write(path)
    assert "<dd>&lt;x&gt;</dd>" in html and "<dd>R-0001</dd>" in html
    assert "[&#x27;a&#x27;]" in html
    md = write_md(path)
    assert shown(item_tokens(md, "analysis")) == "<x>"
    assert shown(item_tokens(md, "source code")) == "['a']"
    assert shown(item_tokens(md, "derived from")) == "R-0001"


# GH-92 AC-9
def test_empty_analysis_and_artifact_without_parts_fall_back_to_the_escaped_value(
    path: str,
) -> None:
    add_edited(path, evidence_type="analysis_output", analysis={})
    add_edited(path, evidence_type="analysis_output", analysis={"report": {"foo": 1}})
    add_edited(path, evidence_type="source_code", source_code={"foo": 1})
    html = write(path)
    md = write_md(path)
    assert "<dd>{}</dd>" in html
    assert "<dd>report: {&#x27;foo&#x27;: 1}</dd>" not in html
    assert "<dd>{&#x27;report&#x27;: {&#x27;foo&#x27;: 1}}</dd>" in html
    assert "<dd>{&#x27;foo&#x27;: 1}</dd>" in html
    shows = [
        shown(t.children or [])[len("analysis: ") :]
        for t in gfm().parse(md)
        if t.type == "inline" and t.content.startswith("**analysis:**")
    ]
    assert shows == ["{}", "{'report': {'foo': 1}}"]
    assert shown(item_tokens(md, "source code")) == "{'foo': 1}"


# GH-92 AC-9
def test_reference_record_without_artifacts_shows_no_artifact_rows(path: str) -> None:
    add(path)
    md = write_md(path)
    html = write(path)
    for label in ("analysis", "source code", "derived from"):
        assert f"**{label}:**" not in md
        assert f"<dt>{label}</dt>" not in html
