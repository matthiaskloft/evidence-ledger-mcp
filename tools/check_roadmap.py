"""Check ROADMAP.md against the repository's issues (standards/roadmap.md).

Usage: python tools/check_roadmap.py [--fix] [--repo OWNER/NAME] [--root DIR]

A track is a `## ` section whose heading contains a label in backticks, e.g.
`` ## Search `track:search` ``. Its issues are lines `- #<n> <reason>`; indented lines below an
issue continue its reason. Issue lines outside track sections and inside code fences are free text.

Reads issues from GitHub with GITHUB_TOKEN or GH_TOKEN, falling back to `gh auth token`. Without a
token or network it skips with a warning, except in CI (CI=true), where that is an error.
Standard library only, like check_public.py, so it runs anywhere.
"""

from __future__ import annotations

import argparse
import http.client
import json
import os
import pathlib
import re
import subprocess
import sys
import urllib.error
import urllib.request
from collections.abc import Set as AbstractSet
from dataclasses import dataclass, field

TRACK_HEADING = re.compile(r"^## .*`(track:[^`\s]+)`")
ISSUE_LINE = re.compile(r"^- #(\d+)\b")
LIST_ITEM = re.compile(r"^\s*(?:[-*+]|\d+\.)\s")
ISSUE_REF = re.compile(r"#(\d+)\b")
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
MONTH_HEADING = re.compile(r"^## (\d{4}-\d{2})\s*$")
ARCHIVE_HEADER = (
    "# Roadmap archive\n\nClosed issues moved from `ROADMAP.md`, by month closed. "
    "See the [roadmap](../ROADMAP.md) for open work.\n"
)


@dataclass(frozen=True)
class Issue:
    number: int
    open: bool
    closed_month: str  # "YYYY-MM", empty while open
    tracks: tuple[str, ...]
    reason: str = ""  # why it closed, when not as completed: "not planned", "duplicate"


@dataclass
class Result:
    problems: list[str]
    roadmap: str  # with fixes applied
    archived: dict[str, list[str]]  # month -> archive lines
    fixes: list[str] = field(default_factory=list)  # what --fix would do, one line each


def archive_line(text: str, issue: Issue, track: str) -> str:
    """The item, its continuation lines included, with its track and close reason appended."""
    note = f"{track}, {issue.reason}" if issue.reason else track
    first, _, rest = text.partition("\n")
    return f"{first.rstrip()} ({note})\n{rest}"


def check(
    roadmap: str, issues: dict[int, Issue], archived_numbers: AbstractSet[int] = frozenset()
) -> Result:
    """Compare the roadmap with the issues; return problems and the fixed roadmap."""
    lines = roadmap.splitlines(keepends=True)
    if lines and not lines[-1].endswith("\n"):
        lines[-1] += "\n"
    problems: list[str] = []
    fixes: list[str] = []
    archived: dict[str, list[str]] = {}
    kept: list[str] = []
    track: str | None = None
    fence = ""  # the open fence's delimiter, empty outside a fence
    section_start: dict[str, int] = {}  # index in kept of the line after the heading
    section_end: dict[str, int] = {}  # index in kept after the section's last non-blank line
    item_end: dict[str, int] = {}  # index in kept after the track's last issue item
    seen: set[int] = set()
    removed_last = False
    i = 0
    while i < len(lines):
        line = lines[i]
        i += 1
        opener = FENCE.match(line)
        if opener and not fence:
            fence = opener.group(1)
        elif opener and opener.group(1).startswith(fence) and not opener.group(2).strip():
            fence = ""  # closes only on the same character, at least as long, with no info
        in_fence = bool(fence)
        heading = None if in_fence else TRACK_HEADING.match(line)
        if heading:
            track = heading.group(1)
            if track in section_start:
                problems.append(f"{track} has more than one section")
            kept.append(line)
            section_start[track] = section_end[track] = len(kept)
            continue
        if not in_fence and line.startswith("## "):
            track = None
        match = None if in_fence or track is None else ISSUE_LINE.match(line)
        if not match:
            if track is not None and not in_fence and LIST_ITEM.match(line):
                for ref in ISSUE_REF.findall(line):
                    seen.add(int(ref))
                    problems.append(f"#{ref} in {track}: write it as `- #{ref} <reason>`")
            if line.strip() == "" and kept and kept[-1].strip() == "" and removed_last:
                continue  # the line before was removed; do not leave two blank lines
            kept.append(line)
            removed_last = False
            if track is not None and line.strip():
                section_end[track] = len(kept)
            continue
        assert track is not None  # issue lines are matched only inside a track
        block = line
        while i < len(lines):  # the whole Markdown item: indented lines, blank lines inside it
            if lines[i][:1] in (" ", "\t") and lines[i].strip():
                block += lines[i]
                i += 1
                continue
            j = i
            while j < len(lines) and not lines[j].strip():
                j += 1
            if j == i or j == len(lines) or lines[j][:1] not in (" ", "\t"):
                break
            block += "".join(lines[i:j])
            i = j
        number = int(match.group(1))
        issue = issues.get(number)
        if number in seen:
            problems.append(f"#{number} is listed more than once")
        seen.add(number)
        removed_last = False
        if issue is None:
            problems.append(
                f"#{number} is not an open or closed issue here (a pull request, "
                "transferred or deleted?): remove the line"
            )
        elif not issue.open:
            archived.setdefault(issue.closed_month, []).append(archive_line(block, issue, track))
            problems.append(f"#{number} is closed and belongs in the archive")
            fixes.append(f"archived #{number} under {issue.closed_month}")
            removed_last = True
            continue
        elif issue.tracks != (track,):
            labels = ", ".join(issue.tracks) or "no track label"
            problems.append(f"#{number} is under {track} but has {labels}")
        kept.append(block)
        item_end[track] = section_end[track] = len(kept)
    additions: dict[int, list[str]] = {}
    for issue in sorted(issues.values(), key=lambda i: i.number):
        if not issue.tracks or issue.number in seen:
            continue
        if len(issue.tracks) > 1:
            if issue.open:
                problems.append(f"#{issue.number} has more than one track label")
            continue
        name = issue.tracks[0]
        if not issue.open:
            if issue.number not in archived_numbers:
                archived.setdefault(issue.closed_month, []).append(
                    archive_line(f"- #{issue.number}\n", issue, name)
                )
                problems.append(f"#{issue.number} closed before it was on the roadmap")
                fixes.append(f"archived #{issue.number} under {issue.closed_month}")
            continue
        if name not in section_start:
            problems.append(f"#{issue.number} has {name}, which has no section")
            continue
        problems.append(f"#{issue.number} has {name} but is not on the roadmap")
        fixes.append(f"added #{issue.number} to the end of {name}")
        at = item_end.get(name)
        if at is None:  # no items yet: after the section's text, separated by a blank line
            at = section_end[name]
            additions.setdefault(at, []).append("\n")
            item_end[name] = at
        additions.setdefault(at, []).append(f"- #{issue.number} (unsorted)\n")
    for index in sorted(additions, reverse=True):
        new = additions[index]
        if index < len(kept) and kept[index].strip() and new[0] == "\n":
            new = [*new, "\n"]
        kept[index:index] = new
    return Result(problems, "".join(kept), archived, fixes)


def archive_numbers(archive: str) -> set[int]:
    return {int(m.group(1)) for m in map(ISSUE_LINE.match, archive.splitlines()) if m}


def add_to_archive(archive: str, archived: dict[str, list[str]]) -> str:
    """Add lines at the end of their month's section; new months go in date order."""
    lines = (archive or ARCHIVE_HEADER).splitlines(keepends=True)
    if lines and not lines[-1].endswith("\n"):
        lines[-1] += "\n"
    for month in sorted(archived):
        months = [
            (i, m.group(1))
            for i, m in ((i, MONTH_HEADING.match(line)) for i, line in enumerate(lines))
            if m
        ]
        block = archived[month]
        found = [i for i, name in months if name == month]
        if found:
            later = [i for i, _ in months if i > found[0]]
            end = later[0] if later else len(lines)
            while end > found[0] + 1 and not lines[end - 1].strip():
                end -= 1
            if end == found[0] + 1:
                block = ["\n", *block]
            lines[end:end] = block
            continue
        later = [i for i, name in months if name > month]
        section = [f"## {month}\n", "\n", *block]
        if later:
            lines[later[0] : later[0]] = [*section, "\n"]
            continue
        at = len(lines)
        while at > 0 and not lines[at - 1].strip():
            at -= 1
        lines[at:] = ["\n", *section]
    return "".join(lines)


# --- GitHub -----------------------------------------------------------------------------------


class OfflineError(Exception):
    """GitHub could not be reached or no token is available."""


class CheckFailedError(Exception):
    """An error that is not about being offline; the message says what to do."""


def token() -> str:
    found = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if found:
        return found
    try:
        proc = subprocess.run(["gh", "auth", "token"], capture_output=True, text=True, check=False)
    except OSError as exc:
        raise OfflineError(
            "no token: set GITHUB_TOKEN or install gh and run `gh auth login`"
        ) from exc
    if proc.returncode or not proc.stdout.strip():
        raise OfflineError("no token: set GITHUB_TOKEN or run `gh auth login`")
    return proc.stdout.strip()


def repo_name(root: pathlib.Path) -> str:
    if os.environ.get("GITHUB_REPOSITORY"):
        return os.environ["GITHUB_REPOSITORY"]
    proc = subprocess.run(
        ["git", "remote", "get-url", "origin"],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )
    match = re.search(r"github\.com[:/]([^/]+/[^/]+?)(?:\.git)?/?$", proc.stdout.strip())
    if proc.returncode or not match:
        raise CheckFailedError(
            "cannot tell the GitHub repository from the origin remote; pass --repo"
        )
    return match.group(1)


def fetch_issues(repo: str) -> dict[int, Issue]:
    auth = token()
    issues: dict[int, Issue] = {}
    page = 1
    while True:
        request = urllib.request.Request(
            f"https://api.github.com/repos/{repo}/issues?state=all&per_page=100&page={page}",
            headers={"Authorization": f"Bearer {auth}", "Accept": "application/vnd.github+json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                batch = json.load(response)
        except urllib.error.HTTPError as exc:
            raise CheckFailedError(
                f"GitHub answered {exc.code} for {repo}: check the token's access to "
                "its issues and the repository name"
            ) from exc
        except (OSError, http.client.HTTPException) as exc:  # URLError is an OSError
            raise OfflineError(f"GitHub unreachable ({exc})") from exc
        for item in batch:
            if "pull_request" in item:
                continue
            tracks = tuple(
                sorted(
                    label["name"] for label in item["labels"] if label["name"].startswith("track:")
                )
            )
            reason = (item.get("state_reason") or "").replace("_", " ")
            issues[item["number"]] = Issue(
                item["number"],
                item["state"] == "open",
                (item["closed_at"] or "")[:7],
                tracks,
                "" if reason in ("completed", "reopened") else reason,
            )
        if len(batch) < 100:
            return issues
        page += 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--fix", action="store_true", help="archive closed issues and add missing labelled ones"
    )
    parser.add_argument("--repo", help="OWNER/NAME; default from the origin remote")
    parser.add_argument("--root", default=".", help="repository root")
    args = parser.parse_args(argv)
    root = pathlib.Path(args.root)
    roadmap_path = root / "ROADMAP.md"
    archive_path = root / "docs" / "roadmap-archive.md"
    if not roadmap_path.exists():
        print(f"roadmap check failed: no ROADMAP.md in {root}", file=sys.stderr)
        return 1
    try:
        issues = fetch_issues(args.repo or repo_name(root))
    except CheckFailedError as exc:
        print(f"roadmap check failed: {exc}", file=sys.stderr)
        return 1
    except OfflineError as exc:
        if os.environ.get("CI") == "true":
            print(f"roadmap check failed in CI: {exc}", file=sys.stderr)
            return 1
        print(f"roadmap check skipped: {exc}", file=sys.stderr)
        return 0
    archive = archive_path.read_text(encoding="utf-8") if archive_path.exists() else ""
    result = check(roadmap_path.read_text(encoding="utf-8"), issues, archive_numbers(archive))
    problems = result.problems
    if args.fix:
        if result.archived:  # archive first: a failure before the roadmap write loses nothing
            archive_path.parent.mkdir(exist_ok=True)
            archive_path.write_text(
                add_to_archive(archive, result.archived), encoding="utf-8", newline="\n"
            )
        roadmap_path.write_text(result.roadmap, encoding="utf-8", newline="\n")
        for fix in result.fixes:
            print(f"ROADMAP.md: {fix}")
        archive = archive_path.read_text(encoding="utf-8") if archive_path.exists() else ""
        problems = check(result.roadmap, issues, archive_numbers(archive)).problems
    for problem in problems:
        print(f"ROADMAP.md: {problem}", file=sys.stderr)
    if problems and not args.fix and result.fixes:
        print(
            "Run with --fix to archive and add issues; order and labels are fixed by hand.",
            file=sys.stderr,
        )
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
