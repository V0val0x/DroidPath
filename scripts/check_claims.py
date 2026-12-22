#!/usr/bin/env python3
"""Claims check for the storefront docs.

Rules:
1. Forbidden phrases (``sub-millisecond``, ``<1 ms``, ``7,575``, ``7 575``,
   ``0.32 ms``) may not appear anywhere. ``0.32 ms`` is tolerated only in
   ``docs/compatibility.md``, where it is labelled as a historical figure.
2. In README.md, README_RU.md and docs/index.html every number with a ``ms`` /
   ``мс`` unit must be accompanied, in the same table row, list item or
   paragraph, by a reference to a file under ``benchmarks/`` or to
   ``docs/benchmarks.md``.

Usage: python scripts/check_claims.py README.md README_RU.md docs/*.md docs/index.html
Add --json to print a JSON list of {path, line, message} objects instead of text.
With several files the output is one combined list; entries are told apart by `path`.
Exit code 1 if any violation is found. Standard library only.
"""
import html
import json
import re
import sys
from typing import List, NamedTuple


class Violation(NamedTuple):
    path: str
    line: int
    message: str


UNIT = r"(?:ms|мс|milliseconds?|миллисекунд\w*)"
FORBIDDEN = [
    ("sub-millisecond", re.compile(r"sub[\s-]?millisecond")),
    ("<1 ms", re.compile(r"<\s?1\s?" + UNIT + r"(?!\w)")),
    ("7,575", re.compile(r"7,575")),
    ("7 575", re.compile(r"7[ \u00a0\u202f]575")),
    ("0.32 ms", re.compile(r"0\.32\s?" + UNIT + r"(?!\w)")),
]
ALLOWED_IN = {"0.32 ms": ("docs/compatibility.md",)}

LATENCY_FILES = ("README.md", "README_RU.md", "docs/index.html")
LATENCY = re.compile(r"(?<![\w.])\d+(?:[.,]\d+)?\s?" + UNIT + r"(?!\w)")
LOG_REF = re.compile(r"benchmarks/[\w.\-]|benchmarks\.md", re.I)
LIST_ITEM = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s")


_SPACES = dict.fromkeys(map(ord, "\u00a0\u202f\u2007\u2009\u200a\u2002\u2003"), " ")
_DASHES = dict.fromkeys([*range(0x2010, 0x2016), 0x2212], "-")


def _normalise(line: str) -> str:
    """Per-line normalisation (never changes the number of lines)."""
    out = html.unescape(line).translate(_SPACES).translate(_DASHES)
    return out.replace("\r", " ").replace("\n", " ").lower()


def _norm(path: str) -> str:
    return path.replace("\\", "/")


def _matches(path: str, names) -> bool:
    p = _norm(path)
    return any(p == n or p.endswith("/" + n) for n in names)


def _units(lines: List[str]):
    """Yield (first_line_index, last_line_index) scopes: table row, list item or paragraph."""
    i, n = 0, len(lines)
    while i < n:
        if not lines[i].strip():
            i += 1
            continue
        if lines[i].lstrip().startswith("|"):
            yield i, i
            i += 1
            continue
        start = i
        i += 1
        while i < n and lines[i].strip():
            nxt = lines[i]
            if nxt.lstrip().startswith("|"):
                break
            if LIST_ITEM.match(nxt):
                break
            i += 1
        yield start, i - 1


def find_violations(text: str, path: str) -> List[Violation]:
    out: List[Violation] = []
    raw = text.splitlines()
    lines = [_normalise(x) for x in raw]
    for idx, line in enumerate(lines, 1):
        for name, rx in FORBIDDEN:
            if rx.search(line) and not _matches(path, ALLOWED_IN.get(name, ())):
                out.append(Violation(path, idx, f"forbidden phrase '{name}'"))
    if _matches(path, LATENCY_FILES):
        for a, b in _units(lines):
            scope = "\n".join(lines[a : b + 1])
            if LOG_REF.search(scope):
                continue
            for k in range(a, b + 1):
                m = LATENCY.search(lines[k])
                if m:
                    out.append(
                        Violation(
                            path,
                            k + 1,
                            f"latency number '{m.group(0)}' without a link to benchmarks/ "
                            "or docs/benchmarks.md in the same row/item/paragraph",
                        )
                    )
    out.sort(key=lambda v: (v.line, v.message))
    return out


def main(argv: List[str]) -> int:
    as_json = "--json" in argv
    paths = [a for a in argv if a != "--json"]
    if not paths:
        print("usage: check_claims.py [--json] FILE...", file=sys.stderr)
        return 2
    found: List[Violation] = []
    for p in paths:
        with open(p, encoding="utf-8") as fh:
            text = fh.read()
        found.extend(find_violations(text, p))
    if as_json:
        print(json.dumps([v._asdict() for v in found], ensure_ascii=False, indent=2))
    else:
        for v in found:
            print(f"{v.path}:{v.line}: {v.message}")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
