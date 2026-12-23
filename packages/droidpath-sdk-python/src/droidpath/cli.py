"""Command line for the Python SDK: ``python -m droidpath`` or ``droidpath-py``.

The npm package owns the ``droidpath`` command and forwards ``export-test``,
``compile-recipe`` and ``run-recipe`` here, so installing both packages does not
make them fight over one name.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

from .client import DroidPathClient
from .errors import DroidPathError
from .export_test import FORMATS, export_test, macro_slug
from .macros import Macro, MacroStore
from .media import cleanup_media, push_media
from .recipes import (
    CHECK_KINDS,
    CLEANUP_ACTIONS,
    Postcondition,
    Recipe,
    recipe_from_trace,
    run_recipe,
)

#: ``run-recipe`` stopped at a gated action or a protected screen.
EXIT_NEEDS_PERSON = 3


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="droidpath-py", description="DroidPath SDK tools")
    commands = parser.add_subparsers(dest="command", required=True)

    export = commands.add_parser(
        "export-test", help="turn a recorded macro into a test that needs no model"
    )
    export.add_argument(
        "macro", help="macro or recipe JSON file, or a macro id or name from the store"
    )
    export.add_argument("--format", choices=FORMATS, default="pytest")
    export.add_argument(
        "-o", "--out", type=Path, help="output file; default: test_<macro>.py, '-' for stdout"
    )
    export.add_argument(
        "-p", "--param", action="append", default=[], metavar="NAME=VALUE", help="macro parameter"
    )
    export.add_argument("--expect-text", help="label that must be on screen at the end")
    export.add_argument("--force", action="store_true", help="overwrite an existing file")

    build = commands.add_parser(
        "compile-recipe", help="turn a recorded trace (droidpath-mcp --trace) into a recipe"
    )
    build.add_argument("trace", type=Path)
    build.add_argument("-o", "--out", type=Path, required=True)
    build.add_argument("--name", required=True)
    build.add_argument("--goal", required=True)
    build.add_argument(
        "-p",
        "--param",
        action="append",
        default=[],
        metavar="NAME=VALUE",
        help="value in the trace that becomes a parameter; '***' for typed text",
    )
    build.add_argument(
        "--check",
        action="append",
        default=[],
        metavar="KIND=VALUE",
        help=f"postcondition; kinds: {', '.join(CHECK_KINDS)}",
    )
    build.add_argument(
        "--no-derive", action="store_true", help="do not add checks read from the last screen"
    )
    build.add_argument(
        "--drop", action="append", type=int, default=[], metavar="SEQ", help="leave out a step"
    )
    build.add_argument("--force", action="store_true", help="overwrite an existing file")

    run = commands.add_parser(
        "run-recipe",
        help="replay a recipe with no model and check the result",
        description="Exit code: 0 passed, 1 failed, 3 stopped for a person.",
    )
    run.add_argument("recipe", type=Path, help="recipe JSON file; a plain macro is unverified")
    run.add_argument("-p", "--param", action="append", default=[], metavar="NAME=VALUE")
    run.add_argument("--serial")
    run.add_argument("--daemon-port", type=int, help="local port, needed with several devices")
    run.add_argument("--deploy", action="store_true", help="start the on-device daemon first")
    run.add_argument(
        "--on-failure",
        choices=CLEANUP_ACTIONS,
        default="none",
        help="key to press once after a failed run; it does not undo finished steps",
    )
    run.add_argument(
        "--allow-unverified", action="store_true", help="run a recipe that has no postcondition"
    )
    run.add_argument("--dry-run", action="store_true", help="print the steps, touch no device")
    run.add_argument("--json", action="store_true", help="print the result as JSON")

    push = commands.add_parser("push-media", help="copy a media file into the device gallery")
    push.add_argument("file", type=Path)
    push.add_argument("--serial")

    cleanup = commands.add_parser("cleanup-media", help="remove a file added by push-media")
    cleanup.add_argument("remote_path")
    cleanup.add_argument("--serial")
    return parser


def _pairs(pairs: Sequence[str], option: str) -> List[Tuple[str, str]]:
    split = []
    for pair in pairs:
        name, separator, value = pair.partition("=")
        if not separator or not name:
            raise ValueError(f"{option} needs NAME=VALUE, got {pair!r}")
        split.append((name, value))
    return split


def _parameters(pairs: Sequence[str]) -> Dict[str, str]:
    return dict(_pairs(pairs, "--param"))


def _compile(options: argparse.Namespace) -> int:
    checks = [Postcondition(kind, value) for kind, value in _pairs(options.check, "--check")]
    recipe = recipe_from_trace(
        options.trace,
        options.name,
        options.goal,
        _parameters(options.param),
        checks,
        derive=not options.no_derive,
        drop=options.drop,
    )
    if options.out.exists() and not options.force:
        raise ValueError(f"{options.out} already exists; pass --force to overwrite it")
    recipe.save(options.out)
    print(f"wrote {options.out}: {len(recipe.macro.steps)} steps")
    for check in recipe.postconditions:
        print(f"  check {check.kind}: {check.value}")
    if recipe.unverified:
        print("warning: no postcondition found; add one with --check", file=sys.stderr)
    return 0


def _run(options: argparse.Namespace) -> int:
    recipe = Recipe.load(options.recipe)
    values = _parameters(options.param)
    if options.dry_run:
        for index, step in enumerate(recipe.macro.plan(values)):
            anchor = recipe.anchors.get(index)
            detail = anchor.describe() if anchor else json.dumps(step.arguments, ensure_ascii=False)
            print(f"{index} {step.tool} {detail}")
        return 0
    with DroidPathClient(
        serial=options.serial, daemon_port=options.daemon_port, deploy=options.deploy
    ) as client:
        result = run_recipe(
            client,
            recipe,
            values,
            allow_unverified=options.allow_unverified,
            on_failure=options.on_failure,
        )
    if options.json:
        payload = {
            "recipe": recipe.name,
            "success": result.success,
            "verified": result.verified,
            "halted": result.halted,
            "failed_step": result.failed_step,
            "stopped_reason": result.stopped_reason,
            "hint": result.hint,
            "cleanup": result.cleanup,
            "steps_run": result.steps_run,
            "tool_calls": result.tool_calls,
            "checks": [{**o.check.to_dict(), "passed": o.passed} for o in result.checks],
            "audit": list(result.audit),
        }
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    elif result.success:
        kind = "verified" if result.verified else "not verified: the recipe has no postcondition"
        print(f"passed ({kind}), {result.tool_calls} tool calls")
    else:
        print(f"{'stopped' if result.halted else 'failed'}: {result.stopped_reason}")
        if result.hint:
            print(f"hint: {result.hint}")
    if result.halted:
        return EXIT_NEEDS_PERSON
    return 0 if result.success else 1


def _load_macro(reference: str) -> Tuple[Macro, Optional[Recipe]]:
    path = Path(reference)
    if path.suffix == ".json" and path.is_file():
        recipe = Recipe.load(path)
        return recipe.macro, recipe if recipe.verified else None
    return MacroStore().load(reference), None


def _export(options: argparse.Namespace) -> int:
    macro, recipe = _load_macro(options.macro)
    source = export_test(
        macro,
        recipe=recipe,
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
        if options.command == "compile-recipe":
            return _compile(options)
        if options.command == "run-recipe":
            return _run(options)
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
