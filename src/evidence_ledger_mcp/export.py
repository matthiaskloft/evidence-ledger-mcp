"""Export a ledger at a level (full, masked, locator) after checking it leaks no extra text."""

from __future__ import annotations

import copy
import json
import re
from pathlib import Path
from typing import Any

from evidence_ledger_mcp import ledger
from evidence_ledger_mcp.ledger import Record
from evidence_ledger_mcp.schema import MAX_EXCERPT_WORDS as MAX_EXCERPT_WORDS
from evidence_ledger_mcp.schema import focus_span, private_errors, private_fields

LEVELS = ("full", "masked", "locator")
FORMATS = ("json", "jsonl")
SOURCE_FIELDS = ledger.SOURCE_FIELDS
WORK_FIELDS = ledger.WORK_FIELDS
HEADER_PRIVATE_FIELDS = ("notes", "description")
PLACEHOLDER = "withheld"
# The schema's pattern for this field rules out a placeholder, and the field is optional.
REMOVED_FIELDS = ("zotero_link",)


def mask_quote(quote: str, max_words: int | None = None, focus: str | None = None) -> str:
    """Keep a budgeted focus window or the start and end; default to half at most."""
    words = quote.split()
    if max_words is not None:
        if focus is not None:
            start, end = focus_span(quote, focus)
            if end - start > max_words:
                raise ValueError("quote_focus is longer than max_words")
            spare = max_words - (end - start)
            left = min(start, spare // 2)
            right = min(len(words) - end, spare - left)
            left = min(start, spare - right)
            first, last = start - left, end + right
            return " ".join(
                [
                    *(["…"] if first else []),
                    *words[first:last],
                    *(["…"] if last < len(words) else []),
                ]
            )
        if len(words) <= max_words:
            return " ".join(words)
        start = (max_words + 1) // 2
        end = max_words // 2
        return " ".join([*words[:start], "…", *(words[-end:] if end else [])])
    k = min(3, len(words) // 4)
    if k == 0:
        return "…"
    return " ".join(words[:k]) + " … " + " ".join(words[-k:])


def export_record(record: Record, level: str, max_words: int | None = None) -> Record:
    """Copy a record reduced to the level; `quote_hash` stays at every level."""
    out = copy.deepcopy(record)
    if isinstance(out.get("locator"), dict):
        out["locator"].pop("chunk", None)
    if level == "full":
        return out
    if level == "masked" and isinstance(out.get("quote"), str):
        out["quote"] = (
            mask_quote(out["quote"], max_words, out["quote_focus"])
            if "quote_focus" in out and max_words is not None
            else mask_quote(out["quote"], max_words)
        )
        out.pop("quote_prefix", None)
        out.pop("quote_suffix", None)
        out.pop("quote_focus", None)
    else:
        for field in SOURCE_FIELDS:
            out.pop(field, None)
    return out


def _withhold(item: dict[str, Any], fields: set[str]) -> set[str]:
    """Replace or remove the named fields in place; returns those the item had."""
    done = set()
    for field in fields:
        parent, _, name = field.rpartition(".")
        target = item.get(parent, {}) if parent else item
        if not isinstance(target, dict):
            raise ValueError(
                f"{item.get('id')}: cannot withhold {field}: {parent} is not an object"
            )
        if name not in target:
            continue
        if field in REMOVED_FIELDS:
            del target[name]
        else:
            target[name] = PLACEHOLDER
        done.add(field)
    return done


def withhold_private(
    exported: list[Record], originals: list[Record], level: str, everywhere: set[str]
) -> set[str]:
    """Withhold the `everywhere` fields in all exported records and, at `masked` and `locator`,
    each record's `private` fields. Changes the records in place; returns the fields withheld."""
    shared: dict[str, set[str]] = {}
    if level != "full":
        if problems := [f"{r.get('id')}: {e}" for r in originals for e in private_errors(r)]:
            raise ValueError("Invalid private marker: " + "; ".join(problems))
        for record in originals:
            # Every record of a claim repeats its claim-level fields, so one marker covers all.
            shared.setdefault(str(record.get("claim_id")), set()).update(
                set(record.get("private", [])) & set(ledger.CLAIM_FIELDS)
            )
    done: set[str] = set()
    for record in exported:
        own = set(record.get("private", [])) if level != "full" else set()
        done |= _withhold(record, everywhere | own | shared.get(str(record.get("claim_id")), set()))
    return done


def withhold_fields(
    header: dict[str, Any],
    exported: list[Record],
    originals: list[Record],
    level: str,
    withhold: list[str],
) -> dict[str, Any]:
    """Withhold the `withhold` fields everywhere and, at `masked` and `locator`, each record's
    `private` fields. Changes the exported records in place and returns the new header, which
    lists what was withheld, including by an earlier export this one starts from."""
    order = (*private_fields(), *HEADER_PRIVATE_FIELDS)
    earlier = header.get("withheld", [])
    if not isinstance(earlier, list) or any(name not in order for name in earlier):
        raise ValueError(f"header: withheld must be a list of names from {', '.join(order)}")
    header = {name: value for name, value in header.items() if name != "withheld"}
    done = set(earlier) | _withhold(header, set(withhold) & set(HEADER_PRIVATE_FIELDS))
    done |= withhold_private(exported, originals, level, set(withhold) - set(HEADER_PRIVATE_FIELDS))
    if done:
        header["withheld"] = [field for field in order if field in done]
    return ledger.current_header(header, exported)


def export_level_problems(record: Record, level: str, max_words: object = None) -> list[str]:
    """Source text a record of an export at this level must not carry, for validation."""
    present = [field for field in SOURCE_FIELDS if field in record]
    if level == "locator":
        return [f"locator export contains {field}" for field in present]
    problems = [f"masked export contains {field}" for field in present if field != "quote"]
    quote = record.get("quote")
    if isinstance(quote, str):
        shown = [word for word in quote.split() if word != "…"]
        # Without a valid max_words, mask_quote's default keeps at most 3 + 3 words.
        budget = 6
        if isinstance(max_words, int) and not isinstance(max_words, bool):
            if 1 <= max_words <= MAX_EXCERPT_WORDS:
                budget = max_words
            else:
                problems.append(f"max_words must be an integer from 1 to {MAX_EXCERPT_WORDS}")
        if len(shown) > budget:
            problems.append(f"masked quote exceeds its budget of {budget} words")
    return problems


def publication_problems(
    header: dict[str, Any],
    exported: list[Record],
    originals: list[Record],
    level: str,
    max_words: int | None = None,
) -> list[str]:
    """Where an export at this level still contains a run of source text from any record."""
    if level == "full":
        return []
    sources = [(str(r.get("id")), ledger.windows(r)) for r in originals]
    problems = []
    if level == "masked":
        # A hand-edited id may be of any type.
        by_id = {str(r.get("id")): r for r in originals}
        for record in exported:
            if "quote" not in record:
                continue
            original = by_id.get(str(record.get("id")), {}).get("quote")
            masked = record["quote"]
            if not isinstance(original, str) or not isinstance(masked, str):
                problems.append(f"{record.get('id')}: invalid masked quote")
                continue
            budget = max_words if max_words is not None else 2 * min(3, len(original.split()) // 4)
            parts = [part.split() for part in re.split(r"(?<!\S)…(?!\S)", masked) if part.split()]
            source = original.split()
            position = 0
            valid = sum(len(part) for part in parts) <= budget
            for part in parts:
                for index in range(position, len(source) - len(part) + 1):
                    if source[index : index + len(part)] == part:
                        position = index + len(part)
                        break
                else:
                    valid = False
            if not valid:
                problems.append(f"{record.get('id')}: masked quote exceeds budget or source order")
    for label, item in [("header", header), *((str(r.get("id")), r) for r in exported)]:
        # The work's own text is public, and the masked quote is the level's allowance.
        skip = {*WORK_FIELDS, *(["quote"] if level == "masked" and label != "header" else [])}
        checked = {k: v for k, v in item.items() if k not in skip}
        problems += [
            f"{label}: contains source text from {source}"
            for source, windows in sources
            if ledger.leaks(checked, windows)
        ]
    return problems


def export_ledger(
    path: str,
    out: str,
    level: str = "full",
    format: str = "jsonl",
    include_withdrawn: bool = False,
    max_words: int | None = None,
    withhold: list[str] | None = None,
) -> dict[str, Any]:
    """Write the ledger to a new file at the level, without the fields to withhold; refuses if
    the export leaks source text."""
    if level not in LEVELS:
        raise ValueError(f"level must be one of {', '.join(LEVELS)}")
    if format not in FORMATS:
        raise ValueError(f"format must be one of {', '.join(FORMATS)}")
    if max_words is not None:
        if level != "masked":
            raise ValueError("max_words is only allowed with level='masked'")
        if type(max_words) is not int or not 1 <= max_words <= MAX_EXCERPT_WORDS:
            raise ValueError(f"max_words must be an integer from 1 to {MAX_EXCERPT_WORDS}")
    allowed = (*private_fields(), *HEADER_PRIVATE_FIELDS)
    if unknown := [field for field in withhold or [] if field not in allowed]:
        raise ValueError(
            f"withhold: unknown field {', '.join(map(repr, unknown))}; "
            f"allowed fields: {', '.join(allowed)}"
        )
    if Path(out).resolve() == Path(path).resolve():
        raise ValueError("out must differ from the ledger file")
    header, records = ledger.read(path)
    header = {**header, "level": level, "max_words": max_words}
    kept = [
        ledger.relocate_artifacts(export_record(r, level, max_words), path, out)
        for r in records
        if include_withdrawn or "withdrawn" not in r
    ]
    omitted = {str(r.get("id")) for r in records if "withdrawn" in r and not include_withdrawn}
    for record in kept:
        dependencies = record.get("derived_from", [])
        if isinstance(dependencies, list) and any(
            isinstance(dependency, str) and dependency in omitted for dependency in dependencies
        ):
            raise ValueError(
                f"{record.get('id')}: export omits a dependency; use include_withdrawn=True"
            )
    header = withhold_fields(header, kept, records, level, withhold or [])
    if problems := publication_problems(header, kept, records, level, max_words):
        raise ValueError("Publication check failed: " + "; ".join(problems))
    with open(out, "x", encoding="utf-8", newline="\n") as handle:
        if format == "json":
            doc = {"ledger": header, "records": kept}
            handle.write(json.dumps(doc, ensure_ascii=False, indent=2) + "\n")
        else:
            for obj in [{"ledger": header}, *kept]:
                handle.write(json.dumps(obj, ensure_ascii=False) + "\n")
    return {"path": out, "level": level, "format": format, "records": len(kept)}
