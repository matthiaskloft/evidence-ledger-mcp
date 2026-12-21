"""Render an invented ledger of hostile text, to see how the summaries display it.

Writes the Markdown summary, that Markdown rendered as HTML (markdown-it-py, `gfm-like` with
linkify, as a reader such as GitHub would show it) and the tool's own HTML summary. The software
factory runs this on each change and shows the files to the reviewer. Everything is invented.

    uv run --extra test python tools/render_sample.py [--out-dir artifacts]

Exit status 2: the installed package cannot write Markdown summaries yet.
"""

from __future__ import annotations

import argparse
import hashlib
import html
import importlib
import inspect
import json
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

from evidence_ledger_mcp import ledger, summary

PROVENANCE = {"by_type": "agent", "by": "example-agent", "model": "example-model"}
BASE: dict[str, Any] = {
    "claim": "Ledgers cut unchecked citations.",
    "claim_type": "empirical",
    "contestable": True,
    "anchor": {"exact": "cut unchecked citations"},
    "key": "exampleStudy2026",
    "doi": "10.1000/example",
    "locator": {"page": 4},
    "quote": "Ledger records reduced unchecked citations from 40 to 3 per manuscript",
    "quote_focus": "unchecked citations",
    "relation": "supports",
    "justification": "The quoted sentence states both counts.",
    "retrieved_via": "pdf",
}
LINE_STARTS = (
    "intro\n- item\n+ plus\n* star\n1. first\n10. tenth\n2) second\n# heading\n> quoted\n---\n===\n"
    "    indented code?\n| a | b |\n|---|---|\n| 1 | 2 |\n```\nfence\n```"
)
LINKS = (
    "<http://example.org/auto>\nhttps://example.org/bare www.example.org/www\n"
    "[text](https://example.org) ![img](https://example.org/x.png)\n"
    "@octocat and @example/team, #123, GH-45, example/repo#6, fixes #7\n"
    "<!-- comment -->\n<script>alert(1)</script> <img src=x onerror=alert(1)>\n"
    "see https://example.org/a_b_c and www.example.org"
)
LONG = " ".join(f"Sentence {n} of a long invented passage." for n in range(1, 8))


def digest(text: str) -> str:
    """The sha256 of invented artifact content, as the schema wants it (64 hex digits)."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def build(path: str) -> None:
    """Write the invented ledger: every rendering case once, merged into few records."""
    ledger.create_ledger(path, {"title": "Example *work* <draft> & more", "type": "manuscript"})
    ids: list[str] = []

    def add(**changes: Any) -> None:
        """Add a record (a `None` field is dropped, as the checks refuse it) and keep its id."""
        fields = {**BASE, **changes}
        record = ledger.add_record(
            path, {k: v for k, v in fields.items() if v is not None}, PROVENANCE
        )
        ids.append(record["id"])

    def edit_last(**changes: Any) -> None:
        """Set fields the checks would refuse (an unused `None` drops one)."""
        rows = Path(path).read_text("utf-8").splitlines()
        edited = {**json.loads(rows[-1]), **changes}
        rows[-1] = json.dumps({k: v for k, v in edited.items() if v is not None})
        Path(path).write_text("\n".join(rows) + "\n", "utf-8")

    add()  # plain
    # A claim text that differs within one claim (same claim_id); line starts in a note.
    add(key="otherStudy2025", relation="partially_supports", note=LINE_STARTS)
    edit_last(claim_id="C-0001", claim="Ledgers cut unchecked citations a lot.")
    # Markup characters and multi-line text; the odd URL; withdrawn with markup in the reason.
    add(
        claim="Line one\nline *two* <afterwards> [a](b) & &lt; ~~gone~~ `code` _x_ a|b \\ end",
        key="markupStudy_2024",
        anchor={"exact": "line *two*"},
        quote="first line\n\n- second\n# third\n  indented quote line",
        quote_focus="second",
        relation="contrasts",
        url="https://example.org/paper?a=1&b=(2)#frag_(x)",
    )
    ledger.withdraw_record(path, ids[-1], "Duplicate of *R-0001* <x> & [y](z)")
    # One claim, two records whose anchors touch their prefix and suffix, with and without markup.
    touching = "Before<b>line *two*after is the claim, and prefix**exact**suffix _too_"
    add(
        claim=touching,
        key="touchingStudy2024",
        anchor={"exact": "line *two*", "prefix": "Before<b>", "suffix": "after"},
    )
    add(
        claim=touching,
        claim_id="C-0003",
        key="touchingStudy2023",
        anchor={"exact": "**exact**", "prefix": "prefix", "suffix": "suffix"},
    )
    # HTML, comments, URLs, mentions and issue references in a note; the bare and scheme-less URL.
    add(
        key="linkStudy2021",
        claim="A third claim.",
        anchor={"exact": "third claim"},
        note=LINKS,
    )
    edit_last(url="example.org/no-scheme")
    # Non-ASCII, a claim that needs no full evidence, relation "background".
    add(
        key="unicodeStudy2019",
        claim=(
            "Größe, naïve café, 日本語, العربية, emoji 🙂, "
            "\u202ertl override\u202c, zero\u200bwidth"
        ),
        claim_type="background",
        contestable=False,
        contestable_reason="Plain background text.",
        relation="background",
        anchor={"exact": "日本語"},
        quote="Größe naïve café 日本語 العربية 🙂",
        quote_focus="日本語",
    )
    edit_last(url="javascript:alert(1)")  # the schema allows only http(s) URLs
    add(key="emptyStudy2018", claim="A fourth claim.", anchor={"exact": "fourth claim"})
    edit_last(doi=None, locator=None, quote_focus=None, justification=None, note="")
    add(
        key="longStudy2017",
        claim=LONG,
        claim_type="definition",
        relation="method",
        anchor={"exact": "Sentence 3 of"},
        quote=LONG,
        quote_focus="Sentence 3 of",
    )
    # Artifact evidence: an analysis output with its script, built on a record; a source file.
    report = {
        "path": "results/report.txt",
        "sha256": digest("invented report"),
        "locator": "Table 1",
    }
    script = {"path": "analysis/run.R", "sha256": digest("invented script")}
    add(
        key="analysisStudy2026",
        claim="A fifth claim.",
        claim_type="method",
        anchor={"exact": "fifth claim"},
        evidence_type="analysis_output",
        analysis={"report": report, "script": script},
        derived_from=[ids[0]],
        locator=None,
    )
    add(
        key="sourceStudy2026",
        claim="A sixth claim.",
        anchor={"exact": "sixth claim"},
        evidence_type="source_code",
        source_code={
            "path": "src/tool.py",
            "sha256": digest("invented source"),
            "locator": "def main",
        },
        locator=None,
    )
    # The authors' own reasoning: no source, only a justification and premises.
    add(
        claim="A seventh claim.",
        anchor={"exact": "seventh claim"},
        evidence_type="inference",
        derived_from=[ids[0], ids[-1]],
        justification="Follows from the *first* and sixth <claims>.",
        **dict.fromkeys(("key", "doi", "locator", "quote", "quote_focus", "retrieved_via")),
    )


PAGE = """<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<title>Markdown summary, rendered</title>
<style>
body {{ font-family: system-ui, sans-serif; margin: 0 }}
header {{ padding: 12px 20px; background: #f4f4f4 }}
.cols {{ display: grid; grid-template-columns: 1fr 1fr }}
.cols > div {{ padding: 12px 20px; overflow: auto; border-top: 1px solid #ddd }}
pre {{ white-space: pre-wrap; font-size: 12px }}
blockquote {{ border-left: 4px solid #ccc; margin-left: 0; padding-left: 12px }}
</style></head><body>
<header><b>Invented ledger: Markdown summary rendered with markdown-it-py (gfm-like, linkify),
Markdown source on the right</b></header>
<div class="cols"><div><h3>Rendered</h3>{rendered}</div>
<div><h3>Markdown source</h3><pre>{source}</pre></div></div></body></html>
"""


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--out-dir", default="artifacts", help="output folder (default: artifacts)")
    out_dir = Path(parser.parse_args().out_dir)
    summarize: Callable[..., dict[str, Any]] = summary.summarize_ledger
    if "format" not in inspect.signature(summarize).parameters:
        print("render_sample: summarize_ledger has no `format` argument yet", file=sys.stderr)
        return 2
    out_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        path = str(Path(tmp) / "ledger.jsonl")
        build(path)
        targets = {"markdown": "render-sample.md", "html": "render-sample-summary.html"}
        for fmt, name in targets.items():
            target = out_dir / name
            target.unlink(missing_ok=True)
            summarize(path, str(target), include_withdrawn=True, format=fmt)
    source = (out_dir / "render-sample.md").read_text("utf-8")
    try:
        markdown_it = importlib.import_module("markdown_it")
    except ImportError:
        print("render_sample: markdown-it-py is missing; wrote only the summaries", file=sys.stderr)
        return 0
    rendered = markdown_it.MarkdownIt("gfm-like", {"linkify": True}).render(source)
    page = PAGE.format(rendered=rendered, source=html.escape(source))
    (out_dir / "render-sample.html").write_text(page, "utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
