# Roadmap

Plans for the evidence ledger MCP server. They describe intentions, not commitments, and may change; there are no dates. Schema changes are planned and released separately in [evidence-ledger-schema](https://github.com/matthiaskloft/evidence-ledger-schema).

The server works on its own: it does not depend on other MCP servers or on a particular reference manager. For the planned source checks, agents will pass in source text, or the server will fetch a public URL itself.

Done work is in the [archive](docs/roadmap-archive.md). Each track below lists its open issues in the order they should be done; issues carry the track's label. To propose work, open an [issue](https://github.com/matthiaskloft/evidence-ledger-mcp/issues).

## Checks `track:checks`

- #99 Support `evidence_type: inference` (schema v0.7.0); #101 builds on it.
- #55 Check evidence ID comments and unsupported markers in the work.
- #98 Check quotes against local source files, so that saved pages need not pass through the conversation.
- #100 Point to the nearest match for anchors that are not found, to repair them after rewording.
- #101 Report citations in the work that have no record; needs #99.
- #56 L1 source verification against Crossref/OpenAlex; it needs the network, so it comes after the offline checks.

Also planned, no issue yet: matching sources in a Zotero library in `resolve_links`, and finding passages known only by their hash (`locator` exports).

## Exports and reports `track:exports`

Also planned, no issue yet: PDF/LaTeX output for `embed_ledger` (filters for Pandoc/Quarto or LaTeX, without bundling the toolchain), and links to Zotero items in `relink_html`.

## Human review `track:review`

- #54 Review log with a derived status and a minimum review per importance.

## Using the server `track:usability`

- #102 Add several records in one call, and a compact result for the add and update tools.
- #76 A command-line interface alongside the MCP server.

## Documentation `track:docs`

- #64 Writing anchors for LaTeX and multi-file works, and rendering the HTML for `embed_ledger`.
- #65 A link-map fallback for citation keys that are not Better BibTeX keys.

## Testing throughout

- A small example work that cites only public sources (web pages, open-access articles, documentation) serves as the test fixture for every feature.
- Tests that fetch these sources run in a separate CI job, so that an unavailable website does not block other changes; the default tests run offline.

## Under consideration

- An HTML editor: click a record, edit its fields in a side panel, save it back into the ledger, with the edit recorded as a human one.
- A review log of who checked which record, and when.
- Several agents writing to the same ledger at the same time.
- Reconsider whether the free-text `note` and `notes` fields should appear in public exports; currently they are retained and checked for copied source text.

Ideas and requests are welcome as [issues](https://github.com/matthiaskloft/evidence-ledger-mcp/issues).
