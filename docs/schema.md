# Schema versions and storage

The schema and server have independent versions, repositories and releases. This server vendors an exact schema revision in [`schema/`](../schema/); [schema/UPSTREAM.json](../schema/UPSTREAM.json) records the upstream commit and file hashes. Builds and runtime validation do not fetch the schema. Original `schema-v*` releases here remain historical records; future schema releases belong in the schema repository.

To adopt a new schema release, follow [schema/README.md](../schema/README.md).

## Storage format

The server stores ledgers as JSON Lines (`.jsonl`, one record per line), because new records are appended as single lines, concurrent additions rarely conflict, and agents write JSON reliably. It reads JSON Lines and exports JSON or JSON Lines; YAML ledgers written by hand remain valid under the schema.

## Supported evidence

The bundled schema is v0.7.0. `evidence_type` is optional and defaults to `reference`; references keep bibliographic identifiers and a top-level `locator`. `analysis_output` uses `analysis.report` and optionally `analysis.script`; `source_code` uses `source_code`. Primary artifacts require exactly one local `path` or HTTPS `url`, an exact-byte `sha256`, and a textual `locator`. Script hashes and locators are optional. Local artifact paths are relative to the ledger file. Contestable records of these three types require `quote`, `quote_hash` and `justification`.

`inference` is for a claim that rests on the authors' own reasoning: a conclusion drawn from recorded claims, or a position argued in the text. Its `justification` holds the reasoning, and optional `derived_from` lists the records used as premises. It needs no `key`, `retrieved_via`, identifier, locator, quote or quote hash. If a source states the claim, or a result or an implementation shows it, record that instead. For example:

```json
{
  "claim": "Teams should keep an evidence ledger.",
  "claim_type": "background",
  "contestable": true,
  "anchor": {"exact": "should keep an evidence ledger"},
  "evidence_type": "inference",
  "relation": "supports",
  "justification": "The time saved on checking citations outweighs the effort of recording them.",
  "derived_from": ["R-0001"]
}
```

Write the `justification` in your own words: `add_record`, `update_record` and `update_records` refuse one that repeats 24 or more letters and digits of a premise's source text, because it would block a masked or locator export. The server does not judge whether the reasoning holds or whether an inference is the right type; a reader has to. `check_ledger` lists inferences with a withdrawn premise under `gaps.withdrawn_premises`; that is a reason to review the claim, not a validation error.

`validate_record` checks record structure and quote focus. `validate_ledger` additionally checks that the `derived_from` IDs of analyses and inferences exist, IDs are unique throughout the dependency context, dependencies are acyclic, and no inference's `justification` repeats source text of a premise, including records in `related` ledgers. Additions and updates enforce these dependencies too; moves refuse to leave dependencies unreachable from either ledger and its supplied related ledgers. Supply all related ledgers when dependencies cross files. Completeness checks use each evidence type's artifact field instead of a reference locator, and only `justification` for an inference; bibliography checks apply only to references. HTML summaries show artifact metadata. The PDF-specific `resolve_links` and `relink_html` tools skip analysis-output, source-code and inference records. Moves, imports and exports rebase relative artifact paths to keep identifying the same files; absolute paths and URLs stay unchanged. Exports retain artifact metadata and dependencies and apply the same quote masking and leak checks to all types. An export that would omit a withdrawn dependency is refused before writing; use `include_withdrawn=True` to retain it.

Artifact hashes identify exact file bytes, independently of normalized quote hashes. Validation does not read, download or execute artifacts: verify their hashes, locate their excerpts in the actual files, and assess their support separately. Do not put code or results into artifact locators; excerpts belong in the quote fields.

Use `import_ledger` to upgrade older ledgers into a new file. Reserved literature evidence is mapped to reference evidence. Legacy analysis evidence requires manual report metadata and exact file hashes; invalid records are retained and reported for correction. Existing ledgers from v0.5.0 to v0.6.0 remain valid without header changes, because the later versions only add to them. v0.6.0 added two optional fields, `private` in records and `withheld` in export headers (see [Withholding fields](tools.md#withholding-fields)). `export_ledger` withholds the fields a record marks as `private` at `masked` and `locator`, and the fields named in its `withhold` argument at any level: their text becomes `withheld`, and `zotero_link` is removed. `summarize_ledger` and `embed_ledger` withhold the `private` fields at `masked` and `locator` too. v0.7.0 added inferences. When a ledger or export first holds something its header's version does not allow (`private` or `withheld` before 0.6.0, an inference before 0.7.0), the server moves the header to 0.7.0. `validate_ledger` reports a file edited by hand that lacks this change. Importing updates the header and leaves the records as they are. v0.5.2 narrows the meaning of `contrasts`, so review the `contrasts` records before changing a v0.5.0 or v0.5.1 header by hand or adding the first `private` marker or inference to such a ledger. `import_ledger` writes the current header to a new file and lists these records under `review` in its result; review them before using that file (see [Importing older ledgers](tools.md#importing-older-ledgers)). `move_record` does not list them: check a `contrasts` record before moving it into a ledger with a header of 0.5.2 or later.
