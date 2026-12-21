"""The MCP server: thin tool wrappers around the ledger functions."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from importlib.metadata import version
from typing import Any, Literal

from mcp.server.fastmcp import FastMCP

from evidence_ledger_mcp import checks, embed, export, ledger, links, migrate, summary
from evidence_ledger_mcp.schema import record_errors, schema_version

BUG_REPORT_URL = (
    "https://github.com/matthiaskloft/evidence-ledger-mcp/issues/new?template=bug_report.yml"
)

mcp = FastMCP(
    "evidence-ledger",
    instructions="Pass ledger paths as absolute paths; relative paths resolve against the "
    "server's working directory. Evidence types: omit evidence_type for references, or use "
    "analysis_output with analysis.report and optional analysis.script, or source_code with "
    "source_code. Artifacts require exactly one path or HTTPS url, exact-byte sha256 and a "
    "locator (script locator and hash are optional). Artifact paths resolve relative to the "
    "ledger file. Verify file hashes and excerpts against the actual files; schema validation "
    "does not fetch or execute artifacts. derived_from lists existing record IDs for analysis "
    "dependencies or an inference's premises and must be acyclic. For a claim that rests on the "
    "authors' own reasoning (a conclusion from recorded claims, or a position argued in the "
    "text), use evidence_type inference: justification holds the reasoning and optional "
    "derived_from the premises; it needs no key, retrieved_via, locator or quote. If a source "
    "states the claim, or a result or code shows it, record that instead. Source text goes only "
    "into the quote fields (`quote`, "
    "`quote_prefix`, `quote_suffix`, `quote_focus`). Write every other field (`justification`, "
    "`locator`, `note`, and the header's `description` and `notes`) in your own words, because "
    "they are exported at every level unless withheld; a run of 24 or more letters and digits "
    "from a quote there blocks masked and locator exports, and `add_record`, `update_record` and "
    "`update_records` "
    "refuse it. "
    "When a tool fails or a result looks wrong (a valid record "
    "rejected, an export that fails its own validation, a check that blocks an export without "
    "a clear reason), stop and tell the user; do not work around it or edit the ledger by hand "
    "to hide it. Suggest the user file " + BUG_REPORT_URL + ". You may file it yourself only "
    "after the user has reviewed the full draft (repository, title, body, labels, and any "
    "comment on an existing issue) and approved it; posting publishes to a public repository, "
    "so never file or comment without that approval. Before drafting, search the open and "
    "closed issues and the roadmap, and comment on an existing issue instead of filing a "
    "duplicate. Reproduce the problem with an invented record, "
    "never real quotes, claims, justifications or work titles; leave out absolute paths, "
    "usernames and credentials. Include the server version from schema_info, the tool called, "
    "its arguments in shortened form and the exact error text. A source not found, a quote that "
    "cannot be located or a claim the source does not support is not a server bug: record it "
    "in the work and its ledger, not in an issue. "
    + "Finding the reader's PDFs (`resolve_links`, `relink_html`): put exactly the cited "
    "PDFs in one folder, e.g. `sources/` next to the ledger, named `<citation key>.pdf`, "
    "and pass it as `folder`; never point `folder` at a whole reference library "
    "(thousands of PDFs: slow, and it stops at the time limit with nothing found). Keep "
    "`sources/` out of version control (copyrighted PDFs). With a reference library, pass"
    " `link_map` instead: a file ending `.private.json` (schema `link-map.schema.json`, "
    "shipped in the package) mapping each citation key to its PDF `file` and optionally "
    "an `open` link into the library. For Zotero with Better BibTeX, call JSON-RPC "
    "`item.attachments(citekey)` at http://localhost:23119/better-bibtex/json-rpc, which "
    "returns `{open, path}` per attachment, and write those as `open` and `file`.",
)

# Mapping, not dict: FastMCP returns a dict result as is but wraps other types as {"result": ...},
# which keeps every ledger tool's result shape uniform.
Record = Mapping[str, Any]


@mcp.tool()
def schema_info() -> dict[str, str]:
    """Report the server version and the evidence ledger schema version it supports."""
    return {"server_version": version("evidence-ledger-mcp"), "schema_version": schema_version()}


@mcp.tool()
def validate_record(record: dict[str, Any]) -> list[str]:
    """Validate one ledger record against the schema; returns the violations, empty if valid."""
    return record_errors(record)


@mcp.tool()
def create_ledger(
    path: str, work: dict[str, Any], description: str | None = None, notes: str | None = None
) -> Record:
    """Create a ledger file (JSON Lines) with a header; `work` needs `title` and `type`."""
    return ledger.create_ledger(path, work, description, notes)


@mcp.tool()
def import_ledger(source: str, path: str, work: dict[str, Any] | None = None) -> Record:
    """Import a ledger of any older schema version, or a pre-schema hand-built list, as a new JSON
    Lines ledger at `path`, which must not exist. The source is YAML, JSON (`{"ledger": header,
    "records": [...]}` or a plain list of records) or JSON Lines (header on the first line, one
    record per line). A plain list needs `work` (`title` and `type`); a source with a header must
    not be given `work`. The header's `schema_version` is upgraded step by step to this server's
    (a newer or unknown version is refused); records keep their ids, claim ids, provenance dates
    and quote hashes (an older `sha256-n1` hash stays valid), and the server assigns missing ids
    and claim ids and the hash of a quote lacking one. Records that fail validation are still
    written so that they can be fixed; the result holds `path`, `records`, `from_version` (null
    for a pre-schema list), `steps` (such as "0.2.0→0.3.0"), `review` and `problems` (all found
    at once, as `validate_ledger` reports them, empty if valid). `review` lists records
    whose meaning changed between versions and that were not relabelled: an import from before
    0.5.2 lists each `contrasts` record, because `contrasts` now covers only passages that
    conflict with the claim and one that only qualifies it is `partially_supports`. The list is
    not stored and the new header is already current, so show it to the user and finish the review
    before using the ledger; change a record only after its quote was checked. Withdrawn records
    are listed for information; they cannot be changed."""
    return migrate.import_ledger(source, path, work)


@mcp.tool()
def add_record(
    path: str,
    record: dict[str, Any],
    provenance: dict[str, Any],
    related: list[str] | None = None,
) -> Record:
    """Append a record. The server assigns `id`, `claim_id` (unless given), `quote_hash` and the
    provenance date, validates the result and returns the stored record. `record` needs `claim`,
    `claim_type`, `contestable`, `anchor` (with `marker` or `exact`), `key`, `relation` and
    `retrieved_via`; a reference also needs one of `doi`, `isbn`, `url` or `no_identifier_reason`.
    An inference (`evidence_type: inference`, the authors' own reasoning) needs no `key`,
    `retrieved_via`, locator or quote; its `justification` holds the reasoning and optional
    `derived_from` the ids of its premises, whose quotes the `justification` must not repeat.
    `contestable: true` needs `quote` and `justification` (and a `locator` for a reference), or
    only `justification` for an inference;
    `contestable: false` needs `contestable_reason`. `provenance` needs `by_type` and `by`.
    Never supply `quote_hash` or the provenance date: the server fills them in. Mark the phrase
    carrying the claim (a number, term or short statement) with optional `quote_focus`. `relation`
    is `contrasts` only for a passage that conflicts with the claim; one that only qualifies it
    is `partially_supports`, with a `justification` naming the qualification. Source
    text belongs only in `quote`, `quote_prefix`, `quote_suffix` and `quote_focus`: write
    `justification`, `locator` (including a section heading) and `note` in your own words, since
    they are exported with masked and locator ledgers; a record that repeats 24 or more letters
    and digits of its own quote in another field is refused, naming the field. Optional `private`
    lists fields of this record to withhold from masked and locator exports, summaries and
    embedded copies (the names `export_ledger` takes in `withhold`, except the header's). A
    project with several ledgers keeps ids unique across them: pass the other ledgers' paths as
    `related` every time: the new `id` and `claim_id` are numbered past those
    of all of them. The claim-level
    fields `claim`, `importance`, `claim_type`, `contestable`, `contestable_reason` and
    `importance_reason` must agree with the records of the same claim in them; change them with
    `update_record`, which copies the change to every record of the claim."""
    return ledger.add_record(path, record, provenance, related)


@mcp.tool()
def update_record(
    path: str, id: str, changes: dict[str, Any], related: list[str] | None = None
) -> Record:
    """Change fields of one record and return it. `changes` is merged into the record; a null
    value removes a field. `id`, `withdrawn`, `quote_hash` and `provenance` cannot be changed,
    and a withdrawn record cannot be edited. A new `quote` gets a new `quote_hash`; a removed one
    drops it. `private` replaces the whole marker, and null removes it. The record's
        `provenance` is not touched: it records the original assessment (who, which model, which
    manuscript
        revision, when), not later edits. A change to `claim` or `importance`, `claim_type`,
    `contestable`, `contestable_reason` or `importance_reason` is
    copied to every record with the same `claim_id` (a null removes the field from all of them;
    set `contestable_reason` together with `contestable: false`, and note that `contestable:
    true` needs a quote on every record except inferences); a claim may span related
    ledgers, so pass their paths as `related` (the same list every time) to update its records
    there too. The same checks as `add_record` apply to every affected ledger, and nothing is
    written when one fails."""
    return ledger.update_record(path, id, changes, related)


@mcp.tool()
def update_records(
    path: str, updates: list[dict[str, Any]], related: list[str] | None = None
) -> Sequence[Record]:
    """Change fields of several records in one call and return each item's record in its final
    state (two items on one record return the same, fully updated record).
    `updates` is a list of `{"id": "R-0001", "changes": {...}}`; each `changes` works as in
    `update_record`, and provenance stays as it was. Updates apply in order, so a later one sees
    an earlier one (a duplicate id is allowed), and claim-level changes (`claim`, `importance`,
    `claim_type`, `contestable`, `contestable_reason`, `importance_reason`) are copied to the
    claim's other records, also in the `related` ledgers (pass the same list every time). Every
    affected record is checked against the final state of all ledgers. If any item is refused, the
    error lists all refusals, each prefixed with the item index and record id, and nothing is
    written; otherwise the changed ledgers are rewritten together, related ones first and the
    edited one last: all files or none (on a write error the files already replaced are
    restored)."""
    return ledger.update_records(path, updates, related)


@mcp.tool()
def move_record(path: str, id: str, to: str, related: list[str] | None = None) -> Record:
    """Move a record (withdrawn ones too) from the ledger at `path` to the ledger at `to`,
    keeping its `id`, `claim_id` and provenance, and return it. Refused when both are the same
    file, the id is missing from `path` or already used in `to`, or the record fails the checks
    of `add_record` against `to` and the `related` ledgers (header text, or any of the six
    claim-level fields: `claim`, `importance`, `claim_type`, `contestable`, `contestable_reason`,
    `importance_reason`). The claim may then span both ledgers: pass the project's other
    ledgers as `related` to later calls so it stays consistent. Both files are rewritten
    together, `to` first, all or none (on a write error the one already replaced is restored).
    A `private` marker moves with its record: if it names `importance_reason` or
    `contestable_reason`, mark the claim's records left in `path` too, or their exports show the
    field. The id is not reused as long as `related` lists every ledger of the project each time."""
    return ledger.move_record(path, id, to, related)


@mcp.tool()
def get_record(path: str, id: str) -> Record:
    """Return one record by its id."""
    return ledger.get_record(path, id)


@mcp.tool()
def find_records(
    path: str,
    claim_id: str | None = None,
    key: str | None = None,
    text: str | None = None,
    missing_evidence: bool = False,
    include_withdrawn: bool = False,
) -> list[dict[str, Any]]:
    """Find records by claim_id, source key, text in the claim, or contestable records lacking
    evidence, which for an inference is only its `justification` (all filters combine);
    withdrawn records are left out unless requested."""
    return ledger.find_records(path, claim_id, key, text, missing_evidence, include_withdrawn)


@mcp.tool()
def validate_ledger(path: str, related: list[str] | None = None) -> list[str]:
    """Validate a whole ledger; returns the problems found, empty if valid. Pass the other
    ledgers of the project as `related` (the same list as for `add_record`) to also report ids
    used in more than one of them (`R-0001: id also used in <ledger>`) and claims whose records
    disagree across them. Records of one claim must agree on `claim`, `importance`, `claim_type`,
    `contestable`, `contestable_reason` and `importance_reason`; each disagreement is one problem
    naming the field (`C-0001: records disagree on contestable; set one value with
    update_record, which copies it to every record of the claim`, with `across related ledgers`
    before the semicolon for related ledgers)."""
    return ledger.validate_ledger(path, related)


@mcp.tool()
def withdraw_record(path: str, id: str, reason: str) -> Record:
    """Mark a record withdrawn with a reason instead of deleting it."""
    return ledger.withdraw_record(path, id, reason)


@mcp.tool()
def export_ledger(
    path: str,
    out: str,
    level: Literal["full", "masked", "locator"] = "full",
    format: Literal["json", "jsonl"] = "jsonl",
    include_withdrawn: bool = False,
    max_words: int | None = None,
    withhold: list[str] | None = None,
) -> Record:
    """Export the ledger to a new file. `masked` keeps the first and last words of each quote,
    `locator` no quoted text; a publication check runs before writing, and `out` is never
    overwritten. `max_words` is allowed only for `masked`, from 1 to 25; None keeps the
    default masking. With a budget, `quote_focus` centres the excerpt. A `full` export
    holds whole quotes: keep it private. `withhold` lists fields to withhold in every record, at
    any level: `note`, `justification`, `importance_reason`, `contestable_reason`,
    `no_identifier_reason`, `zotero_link`, `provenance.by`, `provenance.manuscript_rev`,
    `found_via.source`, and the header's `notes` and `description`. Their text becomes
    `withheld`; `zotero_link` is removed. At `masked` and `locator`, the fields a record names in
    `private` are withheld too (`importance_reason` and `contestable_reason` in all records of
    the claim); `full` keeps them. The exported header's `withheld` lists the
    fields affected."""
    return export.export_ledger(path, out, level, format, include_withdrawn, max_words, withhold)


@mcp.tool()
def summarize_ledger(
    path: str,
    out: str,
    level: Literal["full", "masked", "locator"] = "full",
    include_withdrawn: bool = False,
    format: Literal["html", "markdown"] = "html",
) -> Record:
    """Write a summary of the records, grouped by claim, to a new file: a standalone HTML page
    (`format` html, the default) or a GitHub-flavoured Markdown file (`markdown`) for docs such
    as GitHub, Quarto or MkDocs. The Markdown shows ledger text literally, with an H2 per claim
    and an H3 per record, and has no contents list or data block, so `relink_html` does not read
    it; the result carries no text. Levels and the publication check work as in `export_ledger`,
    and `out` is never overwritten. A `full` summary holds whole quotes: keep it private.
    At `masked` and `locator`, fields a record marks as `private` are withheld as in
    `export_ledger`. For a PDF, print the HTML from a browser; its print style shows link targets
    and avoids splitting records where possible."""
    return summary.summarize_ledger(path, out, level, include_withdrawn, format)


@mcp.tool()
def embed_ledger(
    path: str,
    work: str,
    out: str,
    level: Literal["full", "masked", "locator"] = "full",
    layout: Literal["endnotes", "panel"] = "endnotes",
    include_withdrawn: bool = False,
) -> Record:
    """Write a copy of the work's HTML (`work`, rendered by Quarto, Pandoc or any tool) with each
    claim's anchor marked and linked to its evidence, to a new file. Both layouts end with an
    "Evidence" section holding one card per claim; a button switches the reader between that
    section and a side panel that opens the clicked claim's card (a bottom sheet on narrow
    screens), and `layout` picks the view shown first; if no anchor is located, `panel` falls
    back to `endnotes` and the result's `layout` says so.
    Anchors that are only a marker, not found in the text or overlapping another claim's marked
    text are listed under "Not located in the work" and returned in `not_located` (`overlapping`
    maps a claim to the one it overlaps); a record key links to `#ref-<key>` when the work has
    that bibliography entry. Levels and the publication check work as in `summarize_ledger`, and
    `out` is never overwritten and must be in the work's folder. At `masked` and
    `locator`, fields a record marks as `private` are withheld as in `export_ledger`. A `full`
    result holds whole quotes: keep it private."""
    return embed.embed_ledger(path, work, out, level, layout, include_withdrawn)


@mcp.tool()
def check_ledger(
    path: str,
    work: str | None = None,
    revision: str | None = None,
    bibliography: str | None = None,
    sources: dict[str, str] | None = None,
    include_withdrawn: bool = False,
    source_urls: dict[str, str] | None = None,
) -> Record:
    """Check a ledger without changing anything; the result holds record and claim ids, keys and
    counts, never quote or source text. `gaps` is always returned: contestable records lacking a
    locator, quote or justification (an inference needs only the last), claims whose records are
    all withdrawn, inferences with withdrawn premises (`withdrawn_premises`, for review: does the
    claim hold without them?), and, when a
    bibliography is known, record keys missing from it. Optional checks, each returned only when
    its input is given: `work` reports anchors not found in it, or with only a marker, under
    `anchors` (HTML is matched on its visible text; other files on their source text, so markup
    inside an anchor reports not found: prefer the rendered HTML); `revision` lists records assessed
    against another or an unknown `provenance.manuscript_rev`; `sources` maps a record `key` to the
    source's full text and re-checks each quote against it (`matched`, `not_found`, `no_source`);
    `source_urls` maps a record `key` to a public http(s) URL whose text (HTML, plain text or a
    PDF with a text layer, up to 10 MB; hyphenation across PDF lines can make a quote
    `not_found`) the server fetches itself and adds to `sources` (a key in both is an error).
    Hosts that are not public, including via redirects, are refused; fetches that fail are
    listed with a short reason under `quotes.fetch_failed`, and their records count as `no_source`.
    `bibliography` is a .bib or CSL JSON file; for an HTML `work` without one, its `ref-<key>`
    entries serve. Withdrawn records are skipped unless `include_withdrawn`."""
    return checks.check_ledger(
        path, work, revision, bibliography, sources, include_withdrawn, source_urls
    )


@mcp.tool()
def resolve_links(
    path: str,
    link_file: str,
    folder: str | None = None,
    bibliography: str | None = None,
    include_withdrawn: bool = False,
    link_map: str | None = None,
) -> Record:
    """Resolve the ledger's sources against the reader's own PDFs and write the result to
    `link_file`, which must end in `.private.json` (a rerun replaces one this tool wrote, no
    other file): it holds paths on this computer, so do not share it.
    Give `folder`, `link_map` or both. Best layout: a `sources/` folder holding only the cited
    PDFs, each named `<citation key>.pdf`, kept out of version control (copyrighted). A file
    named exactly after the key is tried first; other names work through the matching below.
    Do not pass a whole reference library as `folder`: thousands of PDFs are slow and the call
    stops at the time limit with every source `source_not_found`. For a library, pass
    `link_map` instead: the path of a `.private.json` file (JSON Schema `link-map.schema.json`)
    with `{"link_map_version": "0.1.0", "sources": {"<key>": {"file": "<pdf path>", "open":
    "<optional library link>"}}}`. A mapped key searches only its PDF; a key missing from the
    map is `not_in_map`, unless `folder` is also given, which is then searched for it. With
    Zotero and Better BibTeX, build the map from JSON-RPC `item.attachments(citekey)` at
    http://localhost:23119/better-bibtex/json-rpc, which returns `{open, path}` per attachment.
    `folder` is searched recursively.
    Where no passage is found, the link file still gives the PDF page of the record's
    `locator.page`, read through the PDF's printed page labels or, without labels, taken as the
    PDF page number (`page_from` says which). In a folder a source matches by the first
    of: a file named `<key>.pdf`, its DOI on a PDF's first two pages, its ISBN on the first ten,
    its title on the first two
    (from `bibliography`, a .bib or CSL JSON file, which can also supply DOI and ISBN; titles
    under 20 letters and digits count only with the first author's family name), each only if
    exactly one PDF matches, so that a PDF citing the source does not; last, a file named after
    the first author and year (e.g. `Ioannidis 2005.pdf`).
    Each record is then
    `found` (its passage is in the PDF, at the page given in the link file; this confirms the
    record independently), `passage_not_found`, `source_not_found`, `not_in_map` or
    `not_searchable`: finding a
    passage needs its quote, whole or masked to its first and last words as in `masked` exports;
    a `locator` export holds only the hash. The passage must hash to `quote_hash`, so
    whitespace, punctuation, case and line-end hyphens may differ; a whole quote split by a
    page break (with or without running heads or captions between its parts) is found and
    marked `across_pages` in the link file. PDFs that cannot be read are listed with a short
    reason under `unreadable_files`, and `time_limit` when reading PDFs stopped after 300 seconds.
    The result holds record ids and file paths, never source text."""
    return links.resolve_links(path, folder, link_file, bibliography, include_withdrawn, link_map)


@mcp.tool()
def relink_html(
    html: str,
    folder: str | None = None,
    bibliography: str | None = None,
    link_map: str | None = None,
) -> Record:
    """Give a reader links from a summary or embedded HTML file (from `summarize_ledger` or
    `embed_ledger`, e.g. one a co-author sent) to their own PDFs in `folder` (best: a `sources/`
    folder of only the cited PDFs named `<citation key>.pdf`, kept out of version control;
    never a whole library) or in a `link_map` (a `.private.json` file as for `resolve_links`).
    Records are read
    from the data the file carries, sources matched as in `resolve_links`, and each evidence card
    gets a "Your copy" line with an "Open PDF" button opening the PDF at the passage's page, or else
    at the cited page, and, where the map gives an `open` link, an "Open in library" button
    with the page appended (`?page=N`).
    Writes `<name>.private.html` next to the original (a rerun replaces a copy it wrote, no
    other file) and never changes
    the original. The copy is marked private in its name, title and a banner, and is not indexed:
    tell the user it links to files on this computer and must not be shared or published; they
    share the original instead. Links are relative when the PDFs are inside the copy's folder
    (so a team sharing that folder can open them), absolute file:// links otherwise; they work
    when the copy is opened from disk, not from a website. Returns record ids by status."""
    return links.relink_html(html, folder, bibliography, link_map)


def main() -> None:
    mcp.run()
