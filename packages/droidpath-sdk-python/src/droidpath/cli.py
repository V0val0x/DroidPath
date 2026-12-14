"""Command line for the Python SDK: ``python -m droidpath`` or ``droidpath-py``.

The npm package owns the ``droidpath`` command and forwards ``export-test``
here, so installing both packages does not make them fight over one name.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Dict, List, Optional, Sequence

from .errors import DroidPathError
from .export_test import FORMATS, export_test, macro_slug
from .macros import MacroStore
from .media import cleanup_media, push_media


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="droidpath-py", description="DroidPath SDK tools")
    commands = parser.add_subparsers(dest="command", required=True)

    export = commands.add_parser(
        "export-test", help="turn a recorded macro into a test that needs no model"
    )
    export.add_argument("macro", help="macro JSON file, or a macro id or name from the store")
    export.add_argument("--format", choices=FORMATS, default="pytest")
    export.add_argument(
        "-o", "--out", type=Path, help="output file; default: test_<macro>.py, '-' for stdout"
    )
    export.add_argument(
        "-p", "--param", action="append", default=[], metavar="NAME=VALUE", help="macro parameter"
    )
    export.add_argument("--expect-text", help="label that must be on screen at the end")
    export.add_argument("--force", action="store_true", help="overwrite an existing file")

    push = commands.add_parser("push-media", help="copy a media file into the device gallery")
    push.add_argument("file", type=Path)
    push.add_argument("--serial")

    cleanup = commands.add_parser("cleanup-media", help="remove a file added by push-media")
    cleanup.add_argument("remote_path")
    cleanup.add_argument("--serial")
    return parser


def _parameters(pairs: Sequence[str]) -> Dict[str, str]:
    values: Dict[str, str] = {}
    for pair in pairs:
        name, separator, value = pair.partition("=")
        if not separator or not name:
            raise ValueError(f"--param needs NAME=VALUE, got {pair!r}")
        values[name] = value
    return values


def _export(options: argparse.Namespace) -> int:
    macro = MacroStore().load(options.macro)
    source = export_test(
        macro,
        format=options.format,
        parameters=_parameters(options.param),
        expect_text=options.expect_text,
    )
    if options.out is not None and str(options.out) == "-":
        sys.stdout.write(source)
        return 0
    target = options.out or Path(f"test_{macro_slug(macro.name)}.py")
    if target.exists() and not options.force:
        raise ValueError(f"{target} already exists; pass --force to overwrite it")
    target.write_text(source, encoding="utf-8")
    print(f"wrote {target}")
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    options = _parser().parse_args(argv)
    try:
        if options.command == "export-test":
            return _export(options)
        if options.command == "push-media":
            media = push_media(options.file, serial=options.serial)
            print(media.remote_path)
            if not media.indexed:
                print("warning: MediaStore has not listed the file yet", file=sys.stderr)
            return 0
        removed = cleanup_media(options.remote_path, serial=options.serial)
        print("removed" if removed else "already gone")
        return 0
    except (DroidPathError, ValueError, OSError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
