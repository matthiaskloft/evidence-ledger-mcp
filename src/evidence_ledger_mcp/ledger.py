"""Read and write evidence ledgers stored as JSON Lines: a header line, then one record per line."""

from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import tempfile
import unicodedata
from collections.abc import Iterator
from datetime import date
from pathlib import Path
from typing import Any

from evidence_ledger_mcp.schema import header_errors, record_errors, schema_version

Record = dict[str, Any]
EVIDENCE_FIELDS = ("locator", "quote", "quote_hash", "justification")
# Fields every record of a claim shares.
CLAIM_FIELDS = (
    "claim",
    "importance",
    "claim_type",
    "contestable",
    "contestable_reason",
    "importance_reason",
)
# The fields whose disagreement validate_ledger reports with the field name; claim and
# importance keep their older messages.
_NAMED_FIELDS = CLAIM_FIELDS[2:]
_FIX = "update_record, which copies it to every record of the claim"


def evidence_fields(record: Record) -> tuple[str, ...]:
    kind = record.get("evidence_type", "reference")
    if kind == "inference":
        return ("justification",)
    location = {"analysis_output": "analysis", "source_code": "source_code"}.get(
        str(kind), "locator"
    )
    return (location, "quote", "quote_hash", "justification")


def relocate_artifacts(record: Record, source: str, target: str) -> Record:
    """Keep relative artifact paths pointing at the same files after relocation."""
    relocated = copy.deepcopy(record)
    source_directory = Path(source).resolve().parent
    target_directory = Path(target).resolve().parent
    analysis = relocated.get("analysis")
    artifacts = [relocated.get("source_code")]
    if isinstance(analysis, dict):
        artifacts += [analysis.get("report"), analysis.get("script")]
    for artifact in artifacts:
        if not isinstance(artifact, dict) or not isinstance(artifact.get("path"), str):
            continue
        if not artifact["path"].strip() or re.match(
            r"[A-Za-z][A-Za-z0-9+.-]*://", artifact["path"]
        ):
            continue
        original = Path(artifact["path"])
        if original.is_absolute() or source_directory == target_directory:
            continue
        original = (source_directory / original).resolve()
        try:
            artifact["path"] = os.path.relpath(original, target_directory)
        except ValueError:
            # Windows cannot express a relative path between different drives.
            artifact["path"] = str(original)
    return relocated


def dependency_problems(records: list[Record]) -> list[str]:
    """Check dependency existence and cycles, including withdrawn records."""
    ids = {r["id"] for r in records if isinstance(r.get("id"), str)}
    graph: dict[str, list[str]] = {}
    problems: list[str] = []
    seen: set[str] = set()
    for record in records:
        rid = record.get("id")
        dependencies = record.get("derived_from", [])
        if not isinstance(rid, str):
            continue
        if rid in seen:
            problems.append(f"{rid}: duplicate id in dependency context")
        seen.add(rid)
        if not isinstance(dependencies, list):
            continue
        edges = [d for d in dependencies if isinstance(d, str)]
        graph.setdefault(rid, []).extend(edges)
        for dependency in edges:
            if dependency not in ids:
                problems.append(f"{rid}: derived_from references missing record {dependency}")
    done: set[str] = set()
    active: set[str] = set()
    for root in graph:
        stack = [(root, False)]
        while stack:
            node, leaving = stack.pop()
            if leaving:
                active.discard(node)
                done.add(node)
            elif node in active:
                problems.append(f"{node}: derived_from contains a cycle")
            elif node not in done:
                active.add(node)
                stack.append((node, True))
                stack.extend((child, False) for child in graph.get(node, []))
    return problems


def normalize(text: str, version: str = "n2") -> str:
    """Normalize with n2 (or legacy n1), keeping only letters and digits."""
    if version not in ("n1", "n2"):
        raise ValueError(f"Unsupported quote hash normalization: {version}")
    folded = unicodedata.normalize("NFKC", text).casefold()
    if version == "n2":
        folded = unicodedata.normalize("NFKC", folded)
    return "".join(c for c in folded if unicodedata.category(c)[0] in "LN")


def quote_hash(quote: str, version: str = "n2") -> str:
    """Hash a quote with n2 by default; n1 remains available for verification."""
    return (
        f"sha256-{version}:" + hashlib.sha256(normalize(quote, version).encode("utf-8")).hexdigest()
    )


SOURCE_FIELDS = ("quote", "quote_prefix", "quote_suffix", "quote_focus")
# Fields that quote the work itself, which is public; every other field is exported at all levels.
WORK_FIELDS = ("claim", "anchor")
# Letters and digits a shared run must reach to count as copied source text.
WINDOW = 24


def _strings(value: object, path: str = "") -> Iterator[tuple[str, str]]:
    if isinstance(value, str):
        yield path, value
    elif isinstance(value, dict):
        for name, item in value.items():
            yield from _strings(item, f"{path}.{name}" if path else str(name))
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item, path)


def windows(record: Record) -> set[str]:
    """Every WINDOW-character run of the record's normalized source text."""
    runs: set[str] = set()
    for field in SOURCE_FIELDS:
        if isinstance(text := record.get(field), str):
            norm = normalize(text)
            runs.update(norm[i : i + WINDOW] for i in range(len(norm) - WINDOW + 1))
    return runs


def leaks(value: object, runs: set[str]) -> bool:
    """Whether any string in value shares a WINDOW-character run with the source text."""
    for _, text in _strings(value):
        norm = normalize(text)
        if any(norm[i : i + WINDOW] in runs for i in range(len(norm) - WINDOW + 1)):
            return True
    return False


def source_overlaps(record: Record) -> list[str]:
    """Fields outside the quote fields that repeat a run of the record's own source text."""
    runs = windows(record)
    found = []
    for field, value in record.items():
        if field in SOURCE_FIELDS or field in WORK_FIELDS or field == "quote_hash":
            continue
        for path, text in _strings(value, field):
            norm = normalize(text)
            starts = [i for i in range(len(norm) - WINDOW + 1) if norm[i : i + WINDOW] in runs]
            if starts:
                end = starts[0] + WINDOW
                while end < len(norm) and norm[end - WINDOW + 1 : end + 1] in runs:
                    end += 1
                run = norm[starts[0] : end]
                found.append(f"{path} repeats source text (letters and digits only: '{run}')")
    return found


def _dumps(obj: object) -> str:
    return json.dumps(obj, ensure_ascii=False)


def _lines(path: str) -> list[str]:
    # Split on "\n" only: raw U+2028, U+2029 and U+0085 inside JSON strings are not line breaks.
    return Path(path).read_text("utf-8-sig").removesuffix("\n").split("\n")


def _header(line: str) -> dict[str, Any] | None:
    try:
        header = json.loads(line)["ledger"]
    except (json.JSONDecodeError, KeyError, TypeError):
        return None
    return header if isinstance(header, dict) else None


def read(path: str) -> tuple[dict[str, Any], list[Record]]:
    """Parse a ledger strictly; raises ValueError naming the line that cannot be read."""
    lines = _lines(path)
    header = _header(lines[0]) if lines else None
    if header is None:
        raise ValueError(f"{path}: line 1 is not a ledger header")
    records: list[Record] = []
    for number, line in enumerate(lines[1:], start=2):
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"{path}: line {number} is not valid JSON") from exc
        if not isinstance(record, dict):
            raise ValueError(f"{path}: line {number} is not a record")
        records.append(record)
    return header, records


def _next_number(values: list[str], prefix: str) -> str:
    numbers = [int(m[1]) for v in values if (m := re.fullmatch(rf"{prefix}-(\d+)", v))]
    return f"{prefix}-{max(numbers, default=0) + 1:04d}"


def _temp_file(path: str, data: bytes) -> str:
    """Write `data` to a new temp file next to `path` and return its name."""
    fd, tmp = tempfile.mkstemp(dir=Path(path).parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    return tmp


# Older schema versions whose valid ledgers are all valid under the bundled one; their headers
# stay valid.
SAME_RULES_VERSIONS = ("0.5.0", "0.5.1", "0.5.2", "0.6.0")


def current_header(header: dict[str, Any], records: list[Record]) -> dict[str, Any]:
    """The header, moved to the bundled schema version if a record or the header itself holds
    something that the older version it names does not allow."""
    version = header.get("schema_version")
    if version not in SAME_RULES_VERSIONS:
        return header
    # Inferences came with 0.7.0, `private` and `withheld` with 0.6.0.
    if any(record.get("evidence_type") == "inference" for record in records) or (
        version != "0.6.0"
        and ("withheld" in header or any("private" in record for record in records))
    ):
        return {**header, "schema_version": schema_version()}
    return header


def _rewrite_all(files: list[tuple[str, dict[str, Any], list[Record]]]) -> None:
    """Replace several ledgers, in the order given: all of them or, as far as practical, none.

    Every new content is written to a temp file first. The temp files then replace the ledgers
    one by one; if a replacement fails, the ledgers already replaced are restored from their
    original bytes (again via temp file and replace), leftover temp files are removed and the
    error is raised. Only a failure of the restore itself can leave a ledger changed."""
    originals = {path: Path(path).read_bytes() for path, _, _ in files}
    temps: list[tuple[str, str]] = []
    replaced: list[str] = []
    try:
        for path, header, records in files:
            header = current_header(header, records)
            text = "".join(_dumps(obj) + "\n" for obj in [{"ledger": header}, *records])
            temps.append((path, _temp_file(path, text.encode("utf-8"))))
        for path, tmp in temps:
            os.replace(tmp, path)
            replaced.append(path)
    except BaseException:
        for path in replaced:
            try:
                restore = _temp_file(path, originals[path])
                try:
                    os.replace(restore, path)
                except BaseException:
                    Path(restore).unlink(missing_ok=True)
                    raise
            except OSError:
                pass  # keep restoring the others; the original error is the one to report
        for _, tmp in temps:
            Path(tmp).unlink(missing_ok=True)
        raise


def _rewrite(path: str, header: dict[str, Any], records: list[Record]) -> None:
    """Replace the file atomically: write a temp file in the same directory, then swap it in."""
    _rewrite_all([(path, header, records)])


def create_ledger(
    path: str, work: dict[str, Any], description: str | None = None, notes: str | None = None
) -> dict[str, Any]:
    """Create a new ledger file with a header; refuses to overwrite an existing file."""
    header: dict[str, Any] = {
        "schema_version": schema_version(),
        "work": work,
        "created": date.today().isoformat(),
    }
    if description is not None:
        header["description"] = description
    if notes is not None:
        header["notes"] = notes
    if errors := header_errors(header):
        raise ValueError("Invalid header: " + "; ".join(errors))
    with open(path, "x", encoding="utf-8", newline="\n") as handle:
        handle.write(_dumps({"ledger": header}) + "\n")
    return header


def _repeated_premises(inference: Record, records: list[Record]) -> list[str]:
    """Premises among `records` whose source text the inference's justification repeats. A
    withdrawn inference cannot be changed, so it is left out."""
    premises = inference.get("derived_from")
    if (
        inference.get("evidence_type") != "inference"
        or "withdrawn" in inference
        or not isinstance(premises, list)
    ):
        return []
    return [
        f"justification of {inference.get('id')} repeats source text of its premise "
        f"{premise.get('id')}"
        for premise in records
        if premise.get("id") in premises and leaks(inference.get("justification"), windows(premise))
    ]


def _check(header: dict[str, Any], record: Record, others: list[Record]) -> None:
    """Raise ValueError if the record breaks the schema, repeats its source text outside the
    quote fields, or disagrees with another record of its claim."""
    if errors := record_errors(record):
        raise ValueError("Invalid record: " + "; ".join(errors))
    if errors := dependency_problems([*others, record]):
        raise ValueError("Invalid dependencies: " + "; ".join(errors))
    runs = windows(record)
    overlaps = source_overlaps(record)
    overlaps += [
        f"header.{field} repeats source text"
        for field in ("description", "notes")
        if leaks(header.get(field), runs)
    ]
    overlaps += _repeated_premises(record, others)
    for other in others:
        overlaps += _repeated_premises(other, [record])
    if overlaps:
        raise ValueError(
            "Source text outside the quote fields: "
            + "; ".join(overlaps)
            + ". This is a rule, not a server error: rewrite the field in your own words; "
            f"{WINDOW} or more letters and digits of the quote would block a masked or locator "
            "export."
        )
    for other in others:
        if other.get("claim_id") != record.get("claim_id"):
            continue
        for field in CLAIM_FIELDS:
            if other.get(field) != record.get(field):
                raise ValueError(
                    f"{field} differs from {other.get('id')} on {record['claim_id']}; every "
                    f"record of a claim must agree on it: give this record the value of "
                    f"{other.get('id')}, or change it for the whole claim with {_FIX}"
                )


def _related_paths(path: str, related: list[str] | None) -> Iterator[str]:
    seen = {Path(path).resolve()}
    for other in related or []:
        resolved = Path(other).resolve()
        if resolved not in seen:
            seen.add(resolved)
            yield other


def _others(path: str, related: list[str] | None) -> list[Record]:
    """Records of the related ledgers, leaving out `path` itself."""
    records: list[Record] = []
    for other in _related_paths(path, related):
        records += read(other)[1]
    return records


def _same_file(a: str, b: str) -> bool:
    return Path(a).resolve() == Path(b).resolve()


def _append(path: str, record: Record) -> None:
    # A hand-edited file may lack its final newline; appending would join two lines.
    prefix = "" if Path(path).read_bytes().endswith(b"\n") else "\n"
    with open(path, "a", encoding="utf-8", newline="\n") as handle:
        handle.write(prefix + _dumps(record) + "\n")


def add_record(
    path: str, record: Record, provenance: dict[str, Any], related: list[str] | None = None
) -> Record:
    """Complete a record (id, claim_id, quote_hash, provenance date), validate and append it.
    New ids and claim ids are numbered past those of this ledger and every `related` ledger,
    and the record must agree on claim text and importance with the records of its claim in
    all of them."""
    for field in ("id", "withdrawn"):
        if field in record:
            raise ValueError(f"'{field}' is assigned by the server and cannot be supplied")
    header, existing = read(path)
    taken = existing + _others(path, related)
    new: Record = {"id": _next_number([str(r.get("id", "")) for r in taken], "R"), **record}
    new.setdefault("claim_id", _next_number([str(r.get("claim_id", "")) for r in taken], "C"))
    if "quote" in new:
        new["quote_hash"] = quote_hash(new["quote"])
    elif "quote_hash" in new:
        raise ValueError("'quote_hash' without 'quote' cannot be checked")
    new["provenance"] = {**provenance, "date": date.today().isoformat()}
    _check(header, new, taken)
    if current_header(header, [*existing, new]) is header:
        _append(path, new)
    else:
        _rewrite(path, header, [*existing, new])
    return new


def move_record(path: str, id: str, to: str, related: list[str] | None = None) -> Record:
    """Move a record (withdrawn ones too) to another ledger, keeping its id, claim_id and
    provenance. It must agree on claim text and importance with the records of its claim in `to`
    and in the `related` ledgers. Both ledgers are rewritten together (all or none; on a write
    error the one already replaced is restored): `to` first, then `path`."""
    if _same_file(path, to):
        raise ValueError("Source and target are the same ledger")
    header, records = read(path)
    moved = next((r for r in records if r.get("id") == id), None)
    if moved is None:
        raise ValueError(f"No record {id} in {path}")
    to_header, to_records = read(to)
    if any(r.get("id") == id for r in to_records):
        raise ValueError(f"{id} already exists in {to}")
    remaining = [r for r in records if r is not moved]
    moved = relocate_artifacts(moved, path, to)
    target_context = to_records + _others(
        to, [other for other in related or [] if not _same_file(path, other)]
    )
    if any(_same_file(path, other) for other in related or []):
        target_context += remaining
    _check(to_header, moved, target_context)
    source_context = remaining + _others(path, related)
    if any(_same_file(to, other) for other in related or []):
        source_context.append(moved)
    if errors := dependency_problems(source_context):
        raise ValueError("Invalid dependencies after move: " + "; ".join(errors))
    _rewrite_all(
        [
            (to, to_header, [*to_records, moved]),
            (path, header, remaining),
        ]
    )
    return moved


def update_records(
    path: str, updates: list[dict[str, Any]], related: list[str] | None = None
) -> list[Record]:
    """Apply `updates` (each `{"id": ..., "changes": {...}}`) in order and rewrite the ledger once.

    Each change is merged into the record (None removes a field) and refreshes its quote hash;
    `claim` or `importance` changes are copied to the other records of the claim, also in the
    `related` ledgers. The record's provenance stays as it was: it records the original
    assessment. Later updates see earlier ones, a duplicate id is applied in order, and every
    affected record is checked against the final state of all ledgers. All refusals are collected
    into one ValueError, each prefixed with the item index and record id, and nothing is written
    then. Otherwise the ledgers that changed are rewritten together, the related ones first and
    the edited one last: all of them or none (on a write error the ones already replaced are
    restored). Returns, for each item, its record in the final state (so two items on one record
    return the same, fully updated record)."""
    return _update(path, updates, related, single=False)


def _update(
    path: str, updates: list[dict[str, Any]], related: list[str] | None, single: bool
) -> list[Record]:
    """Core of `update_records`; `single` drops the batch prefixes from the error message."""
    if not updates:
        raise ValueError("No updates given")
    header, records = read(path)
    # (path, header, rows) of the edited ledger (index 0) and of every distinct related ledger.
    ledgers: list[tuple[str, dict[str, Any], list[Record]]] = [(path, header, records)]
    for other_path in related or []:
        if any(_same_file(other_path, known) for known, _, _ in ledgers):
            continue
        other_header, rows = read(other_path)
        ledgers.append((other_path, other_header, rows))
    errors: list[str] = []
    touched: dict[tuple[int, str], list[int]] = {}  # (ledger, record id) -> updates that changed it
    applied: list[str | None] = []
    for index, item in enumerate(updates):
        prefix = "" if single else f"updates[{index}] ({item.get('id')}): "
        applied.append(None)
        id, changes = item.get("id"), item.get("changes")
        if not isinstance(id, str) or not isinstance(changes, dict):
            errors.append(prefix + "needs an 'id' string and a 'changes' object")
            continue
        forbidden = [f for f in ("id", "withdrawn", "quote_hash", "provenance") if f in changes]
        if forbidden:
            errors.append(prefix + f"{', '.join(repr(f) for f in forbidden)} cannot be changed")
            continue
        if not changes:
            errors.append(prefix + "No changes given")
            continue
        position = next((n for n, r in enumerate(records) if r.get("id") == id), None)
        if position is None:
            errors.append(prefix + f"No record {id} in {path}")
            continue
        target = records[position]
        if "withdrawn" in target:
            errors.append(prefix + f"{id} is withdrawn and cannot be changed")
            continue
        updated: Record = {k: v for k, v in target.items() if k not in changes}
        updated.update({k: v for k, v in changes.items() if v is not None})
        if "quote" in changes:
            if "quote" not in updated:
                updated.pop("quote_hash", None)
            elif updated["quote"] != target.get("quote"):
                updated["quote_hash"] = quote_hash(updated["quote"])
        records[position] = updated
        touched.setdefault((0, id), []).append(index)
        applied[index] = id
        if claim_changes := {f: changes[f] for f in CLAIM_FIELDS if f in changes}:
            for ledger_number, (_, _, rows) in enumerate(ledgers):
                for number, other in enumerate(rows):
                    if other is not updated and other.get("claim_id") == updated.get("claim_id"):
                        rows[number] = {
                            k: v for k, v in other.items() if k not in claim_changes
                        } | {k: v for k, v in claim_changes.items() if v is not None}
                        touched.setdefault((ledger_number, str(other.get("id"))), []).append(index)
    everything = [r for _, _, rows in ledgers for r in rows]
    for (ledger_number, id), indexes in touched.items():
        _, ledger_header, rows = ledgers[ledger_number]
        record = next(r for r in rows if r.get("id") == id)
        try:
            _check(ledger_header, record, [r for r in everything if r is not record])
        except ValueError as error:
            names = ", ".join(str(n) for n in dict.fromkeys(indexes))
            errors.append(str(error) if single else f"updates[{names}] ({id}): {error}")
    if errors:
        if single:
            raise ValueError(errors[0])
        raise ValueError(f"{len(errors)} problem(s), nothing written: " + " | ".join(errors))
    changed_ledgers = {ledger_number for ledger_number, _ in touched}
    _rewrite_all([ledgers[n] for n in [*range(1, len(ledgers)), 0] if n in changed_ledgers])
    by_id = {str(r.get("id")): r for r in records}
    return [by_id[str(id)] for id in applied]


def update_record(path: str, id: str, changes: Record, related: list[str] | None = None) -> Record:
    """Merge `changes` into one record and return it; see `update_records`."""
    return _update(path, [{"id": id, "changes": changes}], related, single=True)[0]


def get_record(path: str, id: str) -> Record:
    """Return the record with this id."""
    for record in read(path)[1]:
        if record.get("id") == id:
            return record
    raise ValueError(f"No record {id} in {path}")


def find_records(
    path: str,
    claim_id: str | None = None,
    key: str | None = None,
    text: str | None = None,
    missing_evidence: bool = False,
    include_withdrawn: bool = False,
) -> list[Record]:
    """Records matching all given filters; withdrawn ones only with `include_withdrawn`."""
    found = []
    for record in read(path)[1]:
        if "withdrawn" in record and not include_withdrawn:
            continue
        if claim_id is not None and record.get("claim_id") != claim_id:
            continue
        if key is not None and record.get("key") != key:
            continue
        if text is not None and text.casefold() not in str(record.get("claim", "")).casefold():
            continue
        if missing_evidence and (
            not record.get("contestable", True) or all(f in record for f in evidence_fields(record))
        ):
            continue
        found.append(record)
    return found


def validate_ledger(path: str, related: list[str] | None = None) -> list[str]:
    """Return all problems found in the ledger, empty if it is valid. With `related` ledgers,
    also report ids this ledger shares with them and claims whose records here and there
    disagree on claim text or importance."""
    lines = _lines(path)
    header = _header(lines[0]) if lines else None
    if header is None:
        return ["line 1: not a ledger header"]
    problems = [f"header: {e}" for e in header_errors(header)]
    if header.get("schema_version") not in (*SAME_RULES_VERSIONS, schema_version()):
        problems.append(
            f"header: schema_version {header.get('schema_version')} "
            f"differs from the server's {schema_version()}"
        )
    from evidence_ledger_mcp.export import export_level_problems  # export imports this module

    level = header.get("level")
    dependency_records: list[Record] = []
    seen_ids: set[str] = set()
    importance: dict[str, set[str | None]] = {}
    claims: dict[str, set[str]] = {}
    named: dict[str, dict[str, set[str | bool | None]]] = {f: {} for f in _NAMED_FIELDS}
    for number, line in enumerate(lines[1:], start=2):
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            problems.append(f"line {number}: not valid JSON")
            continue
        if not isinstance(record, dict):
            problems.append(f"line {number}: not a record")
            continue
        dependency_records.append(record)
        label = str(record.get("id", f"line {number}"))
        # A locator export drops `quote`, which the record schema requires for contestable
        # records; a placeholder lets the rest of the schema apply, and the level's own
        # checks report any source text left in the record.
        checked = (
            {**record, "quote": "…"} if level == "locator" and "quote" not in record else record
        )
        problems += [f"{label}: {e}" for e in record_errors(checked)]
        problems += [f"{label}: {e}" for e in source_overlaps(record)]
        runs = windows(record)
        problems += [
            f"{label}: header.{field} repeats source text"
            for field in ("description", "notes")
            if leaks(header.get(field), runs)
        ]
        if level in ("masked", "locator"):
            problems += [
                f"{label}: {e}"
                for e in export_level_problems(record, level, header.get("max_words"))
            ]
        if label in seen_ids:
            problems.append(f"{label}: duplicate id (line {number})")
        seen_ids.add(label)
        quote = record.get("quote")
        if (
            level != "masked"  # a masked quote cannot reproduce the hash of the full quote
            and isinstance(quote, str)
            and "quote_hash" in record
            and (
                not isinstance(record["quote_hash"], str)
                or record["quote_hash"].split(":")[0] not in ("sha256-n1", "sha256-n2")
                or record["quote_hash"]
                != quote_hash(quote, record["quote_hash"].split(":")[0].removeprefix("sha256-"))
            )
        ):
            problems.append(f"{label}: quote_hash does not match quote")
        # A non-string importance is already reported above and cannot go into a set.
        if "claim_id" in record and isinstance(record.get("importance"), str | None):
            importance.setdefault(str(record["claim_id"]), set()).add(record.get("importance"))
        if "claim_id" in record and isinstance(record.get("claim"), str):
            claims.setdefault(str(record["claim_id"]), set()).add(record["claim"])
        if "claim_id" in record:
            for field in _NAMED_FIELDS:
                # Invalid (unhashable) values are already reported by the schema check.
                if isinstance(record.get(field), str | bool | None):
                    named[field].setdefault(str(record["claim_id"]), set()).add(record.get(field))
    problems += [
        f"{claim}: records disagree on importance"
        for claim, levels in importance.items()
        if len(levels) > 1
    ]
    problems += [
        f"{claim}: records disagree on claim text"
        for claim, texts in claims.items()
        if len(texts) > 1
    ]
    problems += [
        f"{claim}: records disagree on {field}; set one value with {_FIX}"
        for field in _NAMED_FIELDS
        for claim, values in named[field].items()
        if len(values) > 1
    ]
    own_named = {f: {k: len(v) for k, v in named[f].items()} for f in _NAMED_FIELDS}
    own_claims = {k: len(v) for k, v in claims.items()}
    own_importance = {k: len(v) for k, v in importance.items()}
    own_records = list(dependency_records)
    shared: set[str] = set()
    for other in _related_paths(path, related):
        rows = read(other)[1]
        dependency_records += rows
        used = {str(r.get("id")) for r in rows}
        problems += [
            f"{label}: id also used in {other}" for label in sorted(seen_ids & used, key=str)
        ]
        for row in rows:
            claim_id = str(row.get("claim_id"))
            if claim_id not in own_claims and claim_id not in own_importance:
                continue
            shared.add(claim_id)
            if isinstance(row.get("claim"), str):
                claims.setdefault(claim_id, set()).add(row["claim"])
            if isinstance(row.get("importance"), str | None):
                importance.setdefault(claim_id, set()).add(row.get("importance"))
            for field in _NAMED_FIELDS:
                if isinstance(row.get(field), str | bool | None):
                    named[field].setdefault(claim_id, set()).add(row.get(field))
    for claim in sorted(shared):
        if len(claims.get(claim, ())) > max(1, own_claims.get(claim, 0)):
            problems.append(f"{claim}: records disagree on claim text across related ledgers")
        if len(importance.get(claim, ())) > max(1, own_importance.get(claim, 0)):
            problems.append(f"{claim}: records disagree on importance across related ledgers")
        problems += [
            f"{claim}: records disagree on {field} across related ledgers; set one value "
            f"with {_FIX}"
            for field in _NAMED_FIELDS
            if len(named[field].get(claim, ())) > max(1, own_named[field].get(claim, 0))
        ]
    for record in own_records:
        problems += _repeated_premises(record, dependency_records)
    if current_header(header, own_records) is not header:
        version = header.get("schema_version")
        newer = "" if version == "0.6.0" else "`private`, `withheld` or "
        problems.append(
            f"header: schema_version {version} does not allow the {newer}inference records in "
            f"this file; set it to {schema_version()}"
        )
    return problems + dependency_problems(dependency_records)


def withdraw_record(path: str, id: str, reason: str) -> Record:
    """Mark a record withdrawn with a reason; the record stays in the file."""
    header, records = read(path)
    for record in records:
        if record.get("id") == id:
            if "withdrawn" in record:
                raise ValueError(f"{id} is already withdrawn")
            if not reason.strip():
                raise ValueError("A withdrawal needs a reason")
            record["withdrawn"] = reason
            _rewrite(path, header, records)
            return record
    raise ValueError(f"No record {id} in {path}")
