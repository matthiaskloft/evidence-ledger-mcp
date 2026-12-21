# Changelog

Changes to the MCP server package `evidence-ledger-mcp`. Schema changes are released separately in [evidence-ledger-schema](https://github.com/matthiaskloft/evidence-ledger-schema). Format loosely follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

## [0.7.0] - 2026-12-22

### Changed

- The `quote_focus` boundary error now reads `quote_focus: must cover whole whitespace-separated tokens of quote; include adjacent punctuation such as '(' or '.'` instead of `must start and end at word boundaries`, because punctuation counts as part of a token (`not its source` in `... the error, not its source.` is refused). Which focus values are accepted does not change (#96).

- Schema errors for a "one of these fields" rule name the alternatives, for example `anchor: needs one of marker, exact` and `<record>: needs one of doi, isbn, url, no_identifier_reason`, instead of echoing the instance. The `add_record` description lists the fields the caller must supply.

- Records of one claim must agree on all claim-level fields, not only `claim` and `importance`: also `claim_type`, `contestable`, `contestable_reason` and `importance_reason`. `add_record`, `move_record` and `update_record(s)` refuse a disagreeing record (the error names the fix), `update_record(s)` copy a change of these fields to the claim's other records, and `validate_ledger` reports `C-xxxx: records disagree on <field>` (with `across related ledgers` for related ledgers). Existing ledgers whose records of a claim differ in these fields now fail validation (#72).

- `summarize_ledger` shows `analysis`, `source_code` and `derived_from` readably in the HTML and Markdown summaries: artifacts as `path or url, locator, sha256 <first 12 characters>` and record IDs as a list, instead of Python dicts and lists (#92).

### Added

- Support `evidence_type: inference` for claims that rest on the authors' own reasoning. `justification` holds the reasoning and optional `derived_from` the premises; no key, `retrieved_via`, locator or quote is needed, and a contestable inference is complete with its `justification`. `check_ledger` has the new field `gaps.withdrawn_premises`, which lists inferences to review because a premise was withdrawn. `add_record`, `update_record(s)` and `move_record` refuse a justification that repeats a premise's source text, and `validate_ledger` reports one (#99).

- `export_ledger` can withhold fields other than quotes, such as notes, justifications and names: `withhold` lists fields to withhold in every record at any level, and a record's new `private` field lists its own fields to withhold at `masked` and `locator`. Withheld text becomes `withheld`, `zotero_link` is removed, and the export header's `withheld` lists the fields affected. `summarize_ledger` and `embed_ledger` withhold the `private` fields at `masked` and `locator` too (#89, #107).

- Adopt schema v0.7.0, which adds inferences, and with it v0.6.0, which added `private` and `withheld`. Ledgers with a v0.5.0 to v0.6.0 header stay valid. The header moves to 0.7.0 when a ledger or export first holds something its version does not allow. `import_ledger` has the steps 0.5.2→0.6.0 and 0.6.0→0.7.0 (#89, #99).

- `summarize_ledger` has a `format` argument, `html` (default) or `markdown`, and its result a `format` field. The Markdown file has the HTML summary's structure and information (no contents list or data block), shows every ledger value literally and links only `http(s)` URLs and DOIs; the HTML summary is unchanged (#87).

### Fixed

- A record whose `id` was edited by hand to a list or an object no longer crashes exports, summaries, embedded copies or `validate_ledger` with `related` ledgers. `validate_ledger` reports the invalid `id`.

## [0.6.1] - 2026-11-24

### Fixed

- `embed_ledger`: the area around the text follows the output's light/dark theme when the work sets a background on `html`, as Pandoc's default standalone template does; it stayed light in dark mode (#64).

## [0.6.0] - 2026-11-23

### Added

- The `import_ledger` result has a new field `review`: the `contrasts` records of a ledger older than v0.5.2, which narrows `contrasts` to passages that conflict with the claim. They are listed and never relabelled. The `add_record` description states the distinction from `partially_supports`.

### Changed

- Adopt schema v0.5.2, adding analysis-output and source-code records, dependency existence and cycle checks, evidence-specific completeness checks, artifact metadata in summaries, and import steps from v0.4.0, v0.5.0 and v0.5.1. Ledgers with a v0.5.0 or v0.5.1 header remain valid. Preserve quote masking and leakage checks for all evidence types. Keep artifact targets stable across moves, imports and exports; refuse exports that omit withdrawn dependencies and reject duplicate IDs throughout dependency contexts.
- `validate_ledger` reports a header older than v0.5.0 (a v0.4.0 ledger passed in server 0.5.0) until the ledger is converted with `import_ledger`.

### Fixed

- `embed_ledger` panel and `summarize_ledger`: when the records of a claim have different anchors, every record now has its own "In the work" block directly above it, and the panel no longer overlaps the text on pages without a global `box-sizing: border-box` (#63).

## [0.5.0] - 2026-11-01

### Added

- `import_ledger` converts a ledger of any older schema version, or a pre-schema hand-built list, kept as YAML, JSON or JSON Lines into a new JSON Lines ledger at the current version (the result lists `from_version` and the upgrade `steps`; a newer or unknown version is refused), keeping ids, claim ids, provenance dates and quote hashes, and reports the problems `validate_ledger` finds in it (#49). PyYAML is now a runtime dependency.
- `update_records` applies a list of `{id, changes}` updates in order and rewrites the ledger once: later updates see earlier ones, every affected record is checked, all refusals are listed together (prefixed with item index and record id) and nothing is written if any fails. `update_record` is the single-record form (#48). Both take `related`: claim-level changes also reach the claim's records in the other ledgers (see below).
- `update_record` changes fields of a record in place (#48): `changes` is merged into the record and a null value removes a field. `id`, `withdrawn`, `quote_hash` and `provenance` cannot be changed, and a withdrawn record cannot be edited. A new `quote` gets a new `quote_hash`, a removed one drops it, and an unchanged one keeps its hash. The record's provenance is not changed: it records the original assessment, not later edits. A change to `claim` or `importance` is copied to every record with the same `claim_id`, withdrawn ones included, which keep their provenance. The checks of `add_record` apply and nothing is written when one fails.
- Several ledgers per project (#50): `add_record` takes `related`, a list of other ledger paths, and numbers the new `id` and `claim_id` past those of this ledger and all of them. `add_record` also checks `claim` and `importance` against the records of the same claim in the related ledgers. `validate_ledger` takes `related` too and reports `R-xxxx: id also used in <ledger>` and `C-xxxx: records disagree on claim text across related ledgers` (or `on importance`). `update_record` and `update_records` take `related` and copy a `claim` or `importance` change to the claim's records there; every check runs before any file is written, then the changed ledgers are rewritten together (related ones first, the edited one last): all files or none, and on a write error the files already replaced are restored from their original content. The new `move_record` (also with `related`) moves a record (withdrawn ones too) to another ledger, keeping its `id`, `claim_id` and provenance; it refuses the same file, an unknown id, an id already in the target and a record that fails the checks of the target or the related ledgers, and writes the target first and the source second with the same all-or-none rewrite, so a failed source write leaves no duplicate. Per-ledger id prefixes would need an upstream schema change, so ids are kept unique across related ledgers instead; pass a `related` list with every ledger of the project every time, otherwise an id can be reused.

### Changed

- `add_record` refuses a record whose `claim` differs from another record on the same `claim_id`, as it already did for `importance`, and `validate_ledger` reports `C-xxxx: records disagree on claim text` (#51).
- Server instructions let an agent file a bug report or comment on an existing issue itself, but only after the user has reviewed the full draft and approved it, and after searching the open and closed issues and the roadmap for a duplicate. Before, they said never to file it.

## [0.4.0] - 2026-10-31

### Added

- `resolve_links` and `relink_html` take `link_map`, the path of a `.private.json` file that maps citation keys to PDFs (and optionally to a link that opens the item in the reader's library), as an alternative or addition to `folder` (#57). The map is validated against `link-map.schema.json`, shipped in the package. Keys missing from the map are reported `not_in_map` unless `folder` is also given. Cards in a relinked copy get an "Open in library" button, with the page appended.
- A folder file named `<citation key>.pdf` is now tried before DOI, ISBN and title matching (#57).
- Summaries and embedded endnotes open with a list of the claims, each linked to its card with a dot per record coloured by relation (#57).
- An embedded work can be switched between endnotes and the side panel with a button in its hint line; the reader's choice is remembered and `layout` only sets the view shown first (#57).
- Tool descriptions, server instructions and `docs/tools.md` recommend a `sources/` folder of only the cited PDFs, kept out of version control, warn against pointing `folder` at a whole library, and describe building the map with Zotero and Better BibTeX (#57).

### Changed

- Summary and embedded evidence cards share one calmer style: a 70-character reading width, two text sizes below the headings, the passage in the work styled like the quote with only its focal text underlined (also `quote_focus` in quotes), and the record details, including who added it, in one label/value list. The "Your copy" line of a relinked copy has small matching "Open PDF" and "Open in library" buttons that open in a new tab, with the file and page in their tooltip and a note only when the passage or PDF was not found (#57).

## [0.3.1] - 2026-10-31

### Fixed

- `resolve_links` marks a whole quote `across_pages` when it runs cleanly across a page break, not only when a running head, caption or sidebar sits between its two halves (#43). The `resolve_links` tool description says so too.
- The server instructions no longer repeat the fragment "server's working directory." after the source-text paragraph (#44).

## [0.3.0] - 2026-10-31

### Fixed

- `validate_ledger` reads the header `level`: it accepts the masked and locator exports `export_ledger` writes (a masked quote no longer fails the hash comparison, a locator record needs no `quote`) and reports source text a hand-edited export reintroduces (`quote`, `quote_prefix`, `quote_suffix` or `quote_focus` in a locator export, a masked quote over its word budget or another source field in a masked one). Validation cannot catch source text copied into `claim` or `justification`; the publication check at export time remains the guard.

### Added

- Server instructions tell agents to stop and tell the user when a tool fails or misleads, to suggest, never file, a bug report reproduced with an invented record, and to keep workflow failures in the ledger. A bug report issue template collects the details.
- `schema_info` also reports the server version.

### Changed

- Source text stays in the quote fields: the server instructions and the `add_record` description say that `justification`, `locator`, `note` and the header's `description` and `notes` are written in the agent's own words, and `add_record` now refuses a record whose fields outside the quote fields (and the work's `claim` and `anchor`) repeat 24 or more letters and digits of its own `quote`, `quote_prefix`, `quote_suffix` or `quote_focus`, naming the field; the header's `description` and `notes` are checked against the new record too, and `validate_ledger` reports the same overlaps, header included, for existing records. A section heading in `locator` that repeats the quote is refused as well, consistent with the export. The same rule already blocked masked and locator exports. The vendored schema carries no field descriptions for these; they belong upstream.

## [0.2.0] - 2026-10-31

### Fixed

- Fetching refuses IPv6 addresses that carry a non-public IPv4 address (6to4, local-use NAT64, IPv4-compatible and Teredo forms), as it already did for IPv4-mapped and well-known NAT64 ones.
- Link resolution: reading PDFs stops after 300 seconds per call, reported under `time_limit`, so a very large folder no longer blocks the server for hours; DOIs with a `doi:` or `http://dx.doi.org/` prefix are matched; `relink_html` names the copy of a file without a suffix `<name>.private.html` instead of a hidden `.private.html`; and neither tool replaces an existing file it did not write.
- PDF text extraction no longer hangs inside the running MCP server on Windows: the extraction process now gets its own standard streams instead of inheriting the server's stdin, which the server is blocked reading. This affected `check_ledger` with PDF `source_urls`.

### Added

- Link resolution is tested against three real open-access PDFs, fetched from their publishers and cached locally (never committed) by tests marked `network`, covering two-column layouts, ligatures, running heads, sidebars and captions at page breaks, printed page labels. Whole quotes split by a page break are now found (`across_pages`), and short bibliography titles match together with the first author's family name.
- Private relinked copies (roadmap 0.6): `relink_html` reads the records a summary or embedded HTML file carries and writes `<name>.private.html` next to it, whose evidence cards link to the reader's own PDFs, at the page where the passage was found or else at the cited `locator.page` (through the PDF's printed page labels when it has them). The copy is marked private in its name, title, a banner and a `noindex` tag; links are relative when the PDFs are inside the copy's folder, and absolute `file://` links otherwise. `summarize_ledger` and `embed_ledger` now add a non-executable JSON block with each record's `id`, `key`, identifiers, `locator`, `quote` (at the export's level) and `quote_hash`, and mark each card with `data-record`. `resolve_links` now requires a `.private.json` link file and records the cited page where no passage is found (`page_from`).
- Link resolution, PDF folders (roadmap 0.5): `resolve_links` matches each record's source to a PDF in a folder the reader names (by DOI, ISBN or bibliography title on its first pages, whatever the file is named; as last resorts, a file named after the `key`, or one named after the first author and year, such as `Smith 2020.pdf`), finds the quoted passage by `quote_hash`, from a whole quote or one masked to its first and last words (not a focus window from the middle of a quote, nor a masked quote across a page break), and writes a local link file with the file and page per record. Records are reported as `found`, `passage_not_found`, `source_not_found` or `not_searchable`; unreadable PDFs are listed with a short reason. No source text is returned.
- Embedded rendering, HTML part (roadmap 0.4): `embed_ledger` writes a copy of the work's HTML in which each claim's anchor text is marked and linked to an evidence card, as `endnotes` (an Evidence section at the end) or `panel` (the same end section plus, with JavaScript, a side panel that opens the clicked claim's card: a sidebar with the first claim open on wide screens, a bottom sheet on narrow ones; it falls back to `endnotes`, reported in `layout`, when no anchor is located). The output sets its own page-wide light/dark theme and adds a hint line, claim-ID superscripts and the end section. Anchors are matched after normalising typography and preferring word boundaries; unlocated anchors, including those overlapping another claim (`overlapping`), are listed without work text at the masked and locator levels; record keys link to `#ref-<key>` bibliography entries when the work has them. Levels and the publication check work as in `summarize_ledger`; an existing file is never overwritten.
- Checks (roadmap 0.5): `check_ledger` reads a ledger and reports, as record IDs, claim IDs, keys and counts only, the gaps (contestable records lacking locator, quote or justification, claims with all records withdrawn, record keys missing from the bibliography), anchors not found in the work or with only a marker (HTML, Markdown, Quarto, LaTeX or text), records assessed against another or an unknown manuscript revision, and quotes not found in source text passed in by the agent. The bibliography is a `.bib` or CSL JSON file, or the `ref-<key>` entries of an HTML work. Anchors in non-HTML works are matched against the source text, so markup inside an anchor reports not found; the rendered HTML is the better check. It writes nothing.
- Fetching sources (roadmap 0.5): `check_ledger` takes `source_urls`, mapping a record `key` to a public http(s) URL whose text (HTML or plain text, up to 10 MB) the server fetches itself and re-checks quotes against, alongside `sources`. Hosts resolving to non-public addresses are refused, including on every redirect (at most 5); failures are reported per key under `quotes.fetch_failed` with a short reason, and never end the check. Fetched text is neither returned nor stored. A key in both `sources` and `source_urls` is an error. The tests run offline; one test that fetches a real page is marked `network` and runs in its own non-blocking CI job.
- Fetching PDFs (roadmap 0.5): `source_urls` also accepts a URL that serves a PDF; its text layer is extracted with `pypdf` (new dependency, 6.21.4 or later) in a child process stopped after 15 seconds, up to 2000 pages and 20 million characters. `application/x-pdf` and octet-stream responses with a PDF header count as PDFs. PDFs needing a password, PDFs without text (scans), unreadable, too slow and too long ones are reported under `quotes.fetch_failed` (`encrypted pdf`, `no text in pdf`, `unreadable pdf`, `pdf too slow`, `pdf too long`). A word hyphenated across lines can make its quote `not_found`.

### Changed

- Move canonical schema development and future schema releases to `evidence-ledger-schema`. Keep a pinned vendored schema for offline builds and validation, with its upstream revision and file hashes recorded in `schema/UPSTREAM.json`. Original schema tags remain historical records.

## [0.1.0] - 2026-10-30

### Added

- MCP server with the tools `schema_info` and `validate_record`, linting (ruff), type checking (mypy, strict), tests, and CI and release workflows.
- Core ledger tools (roadmap 0.1): `create_ledger`, `add_record`, `get_record`, `find_records`, `validate_ledger` and `withdraw_record`, storing ledgers as JSON Lines. The server assigns record and claim IDs, computes `quote_hash` and fills in the provenance date.
- Export (roadmap 0.2): `export_ledger` writes the ledger as JSON or JSON Lines at the level `full`, `masked` or `locator`. Every level drops `locator.chunk`. For masked and locator exports, a publication check runs before writing and rejects metadata sharing a run of 24 normalized letters or digits with a quote, prefix, suffix or focus, exempting the claim, anchor and permitted masked quote; an existing file is never overwritten.
- Optional `quote_focus` on records: validated as a unique phrase covering whole whitespace-delimited words, with at most 25 words.
- Optional `max_words` (1–25) for masked exports: keeps a window around `quote_focus`, or the start and end without a focus. Export headers record `level` and `max_words`; masked and locator exports remove `quote_focus`.
- Ledger summary (roadmap 0.3): `summarize_ledger` writes one self-contained HTML page of the records grouped by claim, at the level `full`, `masked` or `locator`, with the same publication check as `export_ledger`. All annotations are visible text, and a print stylesheet makes it printable to PDF from a browser; the server writes no PDF.
- MIT licence for the MCP server and its documentation; the bundled schema is separately licensed under CC BY 4.0.

### Changed

- New records use `sha256-n2` quote hashes (NFKC, casefold, NFKC again, letters and digits only). Validation still checks legacy `sha256-n1` hashes. The server now supports schema v0.4.0.
- The publication and repository privacy checks also inspect `quote_focus` for copied source text.
