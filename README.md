# evidence-ledger-mcp

[![PyPI](https://img.shields.io/pypi/v/evidence-ledger-mcp)](https://pypi.org/project/evidence-ledger-mcp/)
[![Release](https://img.shields.io/github/v/release/matthiaskloft/evidence-ledger-mcp?filter=v*&label=release)](https://github.com/matthiaskloft/evidence-ledger-mcp/releases)
[![Schema](https://img.shields.io/badge/schema-v0.7.0-blue)](https://github.com/matthiaskloft/evidence-ledger-schema/releases/tag/schema-v0.7.0)

> **Under active development.** Both the schema and the server may change in breaking ways between versions until v1.0. Pin the version you use.

An [MCP](https://modelcontextprotocol.io) server through which agents keep an evidence ledger for the citations in a work: for each claim, the source that backs it, where in the source, a short quote and why the citation is needed. Co-authors, scripts or a second model can then check every citation against its source.

It is built for academics: authors and co-authors who write with LLMs and want every citation to stay checkable. The ledger format is an open schema, so a graduate school could require it for theses, and a journal could adopt it for submissions or build its own standard on it.

**Supported schema: v0.7.0 · [standalone schema repository](https://github.com/matthiaskloft/evidence-ledger-schema)** ([how schema versions are pinned](docs/schema.md)).

The MCP server and its associated documentation use the [MIT licence](LICENSE). The bundled schema uses [CC BY 4.0](schema/LICENSE), with attribution to Matthias Kloft. These licences do not cover ledger contents or third-party source material.

## What is a ledger?

A ledger is a running record, like an accounting book, where each entry is written down once and can be checked later. An evidence ledger is such a record for claims and their evidence: one entry for each claim in a text, saying which source backs it and where. A source can be any document, such as an article, a book, an internal report, a protocol or a dataset description.

## The evidence ledger schema

Every ledger this server writes follows the **[evidence ledger schema](https://github.com/matthiaskloft/evidence-ledger-schema#readme)** (JSON Schema, draft 2020-12), currently **v0.7.0**. The schema is the contract: any tool, script or person can read, validate and check a ledger with it, with or without this server. Its README documents the purpose, the file shapes, every record field, quote hashing, a minimal example and the sources the fields draw on. The server bundles a pinned copy in [`schema/`](schema/) and reports the supported version through `schema_info`.

A ledger is a header (`schema_version`, `work` and optional notes) followed by records. Records can link claims to reference passages, analysis outputs, source code, or the authors' own reasoning (see [supported evidence](docs/schema.md#supported-evidence)). Each record links one claim in the work to its evidence:

| Field | Required | Content |
| --- | --- | --- |
| `id`, `claim_id` | yes | Record and claim IDs; the server assigns them. Records about the same claim share a `claim_id`. |
| `claim`, `claim_type`, `contestable` | yes | The claim, its type (`empirical`, `definition`, `method`, `background`) and whether it needs full evidence; `false` needs a `contestable_reason`. |
| `anchor` | yes | Where the claim sits in the work: its `exact` text (with optional `prefix`/`suffix`) or a `marker`. |
| `key` | except inferences | The evidence's key; references also need `doi`, `isbn` or `url`, or a `no_identifier_reason`. |
| `evidence_type` | | `reference` (default), `analysis_output`, `source_code`, or `inference` (the authors' own reasoning, given in `justification`). |
| `analysis`, `source_code` | by type | Report or implementation artifact: path or HTTPS URL, exact-byte hash and locator; analysis may also identify a generating script. |
| `derived_from` | | The records an analysis depends on or an inference uses as premises, as existing record IDs; cycles are refused. |
| `locator` | references | Where in the source: `page`, `section`, `figure` or `table`. |
| `quote`, `quote_focus` | | A short quote from the source, and the phrase within it that carries the claim; `quote_hash` is computed by the server. |
| `relation`, `justification` | `relation` | How the source bears on the claim (`supports`, `partially_supports`, `background`, `method`, `contrasts`; see [the definitions](https://github.com/matthiaskloft/evidence-ledger-schema/blob/schema-v0.7.0/docs/checking-a-ledger.md#6-support-check)) and why. |
| `retrieved_via`, `provenance` | yes (`retrieved_via` except inferences) | How the passage was found, and who assessed it (person or agent and model), when, and against which revision of the work. |
| `private` | | Names of this record's fields to withhold from `masked` and `locator` exports, summaries and embedded copies, for example `["note"]`. |
| `withdrawn` | | The reason a citation was withdrawn; records are never deleted. |

A minimal record, as passed to `add_record` (the server adds the IDs, hash and date; the `add_record` tool description lists the required fields):

```json
{
  "claim": "Retrieval practice improves long-term retention.",
  "claim_type": "empirical",
  "contestable": true,
  "anchor": {"exact": "testing improves later recall"},
  "key": "example2020",
  "doi": "10.1234/example",
  "locator": {"page": 12},
  "quote": "participants who were tested recalled more after one week",
  "relation": "supports",
  "justification": "Direct experimental evidence for the claim.",
  "retrieved_via": "pdf"
}
```

with `provenance` such as `{"by_type": "agent", "by": "Claude Code", "model": "claude-opus-5-5"}`. Ledgers are stored as JSON Lines; see [docs/schema.md](docs/schema.md).

## What it does

- **Write ledgers safely.** Records are validated against the schema before they are appended. The server assigns record and claim IDs, computes quote hashes and dates the provenance instead of leaving them to the agent.
- **Keep the history.** The server never deletes records; a withdrawn record keeps its reason.
- **Find gaps.** Search by claim, source key or text, and list contestable claims still missing evidence.
- **Share without leaking sources.** Exports and summaries come at three levels: `full` (private), `masked` (short excerpts) and `locator` (no quoted text). A publication check refuses to write a file that carries more source text than its level allows. `export_ledger` can also withhold notes, justifications and names: their text becomes `withheld`, and a Zotero link is removed. Fields a record marks as `private` are also withheld from masked and locator summaries and embedded copies.
- **Read it as a report.** A standalone HTML summary, grouped by claim, prints to PDF from a browser.
- **See the evidence in the work.** The claims are marked in the work's own HTML and linked to their evidence, as end notes or in a side panel.
- **Check it against the work and its sources.** Find anchors that no longer appear in the work, records assessed against another revision, quotes that the source text no longer holds, and citation keys missing from the bibliography. Source text can be passed in, or the server fetches it from public URLs (web pages, plain text and PDFs with a text layer).

## Installation

Requires Python 3.11 or newer. The server speaks MCP over stdio. With [uv](https://docs.astral.sh/uv/), run the released version from PyPI:

```bash
uvx --from evidence-ledger-mcp==0.7.0 evidence-ledger-mcp
```

For example, to add it to Claude Code:

```bash
claude mcp add evidence-ledger -- uvx --from evidence-ledger-mcp==0.7.0 evidence-ledger-mcp
```

Other MCP clients take the same command and arguments. To run a source checkout instead, use `uv sync`, then configure the client to run `uv` with arguments `run`, `--directory`, the absolute path to the checkout, and `evidence-ledger-mcp`.

Pass absolute ledger paths to tools; relative paths resolve against the server's working directory.

## Tools

| Tool | What it does |
| --- | --- |
| `schema_info` | Reports the server version and the supported schema version. |
| `create_ledger` | Creates a JSON Lines ledger with a header; `work` needs `title` and `type`. |
| `import_ledger` | Converts a ledger of any older schema version, or a pre-schema hand-built list (YAML, JSON or JSON Lines), to a new JSON Lines ledger at the current version, keeping ids, provenance dates and quote hashes, and reports all that fails validation and the `contrasts` records to review under schema v0.5.2. |
| `add_record` | Validates and appends a record, refusing one whose `claim`, `importance`, `claim_type`, `contestable`, `contestable_reason` or `importance_reason` differs from another record of the same claim; takes the record and a separate `provenance` object and returns the stored record; its tool description lists the required fields. With `related`, IDs are numbered past those of the other ledgers and the claim must agree with its records there. |
| `update_record` | Changes fields of a record (`changes` is merged in, a null value removes a field) and recomputes the quote hash. `provenance` records the original assessment and is not changed by edits. A change to `claim`, `importance`, `claim_type`, `contestable`, `contestable_reason` or `importance_reason` is copied to every record of the claim, with `related` also in the other ledgers. Runs the checks of `add_record` on every affected ledger; nothing is written when one fails. |
| `update_records` | The batch form of `update_record` (also with `related`): `updates` is a list of `{"id", "changes"}` applied in order (later items see earlier ones). Every affected record is checked, all refusals are listed together with the item index and record id, and the changed ledgers are rewritten together: all files or none (on a write error the files already replaced are restored from their original content). |
| `move_record` | Moves a record, withdrawn ones too, to another ledger of the project, keeping its ID, claim ID and provenance. Refused when the ID already exists in the target or the record fails the checks of the target or the `related` ledgers. |
| `get_record` | Returns one record by its ID. |
| `find_records` | Finds records by `claim_id`, source `key` or claim `text`, or contestable records with `missing_evidence`. Filters combine; withdrawn records are left out unless `include_withdrawn` is set. |
| `validate_record` | Checks one record against the schema without writing it. A "one of these fields" rule is reported by name, for example `anchor: needs one of marker, exact`. |
| `validate_ledger` | Checks a whole ledger and lists the problems found, including records of one claim that disagree on any claim-level field (`claim`, `importance`, `claim_type`, `contestable`, `contestable_reason`, `importance_reason`; one problem per field) and, with `related`, IDs also used in another ledger and claims whose records disagree across the ledgers. |
| `withdraw_record` | Marks a record withdrawn, with a reason, instead of deleting it. |
| `export_ledger` | Writes the ledger as JSON or JSON Lines at a chosen level to a new file, optionally withholding fields such as notes and names (`withhold`, or `private` in a record). |
| `summarize_ledger` | Writes a standalone HTML summary (or, with `format="markdown"`, a Markdown file) grouped by claim to a new file. |
| `embed_ledger` | Marks each claim in the work's rendered HTML and links it to its evidence, as end notes or in a side panel, in a new file. |
| `check_ledger` | Reads the ledger and reports gaps, anchors missing from the work, records from another revision and quotes not found in source text you pass in or the server fetches from public URLs. Writes nothing. |
| `resolve_links` | Matches each source to a PDF in a `sources/` folder of only the cited PDFs (best named `<citation key>.pdf`; else by DOI, ISBN or title from your bibliography) or in a `link_map` from your reference library, finds the quoted passage by its hash and writes a link file named `.private.json` with the file and page. |
| `relink_html` | Turns a summary or embedded HTML you received into a private copy (`.private.html`) whose evidence cards open your own PDFs at the passage or cited page (and, with a link map, in your library). |

### Several ledgers per project

A project may keep more than one ledger, for example one for the schema and one for the server. The schema fixes IDs as `R-0001` and `C-0001`, so per-ledger prefixes would need an upstream schema change; instead the IDs stay unique across the project's ledgers. Pass the other ledgers' paths as `related` to `add_record`, `update_record`, `move_record` and `validate_ledger` every time, and use `move_record` to move a record from one ledger to another. A moved ID is not reused as long as `related` lists every ledger of the project each time. A claim may then span related ledgers (a claim split by a move has records in both) and stays consistent as long as `related` is passed: `add_record` and `move_record` refuse a record whose claim text, importance, claim type, contestable flag or either reason differs from the claim's records in any related ledger, `update_record` copies a claim-level change to all of them, and `validate_ledger` reports a claim whose records disagree across ledgers.

### Typical workflow

1. `create_ledger` once per work, next to the manuscript or code.
   For a ledger kept in an older YAML, JSON or JSON Lines file, `import_ledger` once instead; it never changes the source.
2. `add_record` whenever a source is cited, with the claim, its anchor, the source key, locator, quote, relation and justification. The server fills in IDs, the quote hash and the provenance date. For a claim that rests on your own reasoning, add an `inference` with the reasoning as its justification and any premises in `derived_from`.
3. `update_record`, or `update_records` for many corrections at once (for example fixing anchors), to correct records (a quote, locator or claim wording) instead of withdrawing and re-adding them. Provenance keeps the original assessment.
4. `find_records` with `missing_evidence` and `validate_ledger` before submission, to find claims still lacking evidence.
5. `check_ledger` with the rendered work, its bibliography and the sources (as text or public URLs), to catch anchors, keys and quotes that no longer match.
6. `export_ledger`, `summarize_ledger` or `embed_ledger` at `masked` or `locator` level to share the ledger with co-authors, reviewers or a journal.

The [tool reference](docs/tools.md) covers export levels, masking, embedding and every check in detail.
