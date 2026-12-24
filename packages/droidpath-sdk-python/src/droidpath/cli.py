"""Command line for the Python SDK: ``python -m droidpath`` or ``droidpath-py``.

The npm package owns the ``droidpath`` command and forwards ``export-test``,
``record``, ``compile-recipe`` and ``run-recipe`` here, so installing both packages does not
make them fight over one name.
"""

from __future__ import annotations

import argparse
import json
import os
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Sequence, Tuple

from .client import DroidPathClient
from .errors import DroidPathConfigurationError, DroidPathError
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
from .record import STEP_HELP, NeedsPerson, Recorder, record_steps
from .repair import DEFAULT_BASE_URL, LocalModel, ModelRepair, save_proposal

#: ``run-recipe`` stopped at a gated action or a protected screen.
EXIT_NEEDS_PERSON = 3


def _device_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--serial", help="device from `adb devices`; default: ANDROID_SERIAL")
    parser.add_argument(
        "--daemon-port",
        type=int,
        help="local port, needed with several devices; default: DROIDPATH_DAEMON_PORT or 27189",
    )
    parser.add_argument("--deploy", action="store_true", help="start the on-device daemon first")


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

    record = commands.add_parser(
        "record",
        help="do a task once, step by step, and save it as a checked recipe",
        description="Without --do or --steps it asks for one step at a time. "
        "Exit code: 0 saved, 1 failed, 3 stopped for a person.",
        epilog="steps:\n" + STEP_HELP,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    record.add_argument("out", type=Path, help="recipe file to write, for example battery.json")
    record.add_argument("--goal", required=True, help="what the task does, in one sentence")
    record.add_argument("--name", help="recipe name; default: the file name")
    source = record.add_mutually_exclusive_group()
    source.add_argument(
        "--do", action="append", metavar="STEP", help="one step, for example 'tap Battery'"
    )
    source.add_argument("--steps", type=Path, help="text file with one step per line")
    record.add_argument("--trace-dir", type=Path, help="keep the trace in this directory")
    record.add_argument("--force", action="store_true", help="overwrite an existing file")
    _device_options(record)

    build = commands.add_parser(
        "compile-recipe", help="turn a trace (droidpath-mcp --trace, trace_dir=) into a recipe"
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
    _device_options(run)
    run.add_argument(
        "--on-failure",
        choices=CLEANUP_ACTIONS,
        default="none",
        help="key to press once after a failed run; it does not undo finished steps",
    )
    run.add_argument(
        "--allow-unverified", action="store_true", help="run a recipe that has no postcondition"
    )
    run.add_argument(
        "--repair-with",
        metavar="MODEL",
        help="experimental: when an element is missing, ask this local model (for example "
        "qwen3:8b in Ollama) for another one on the screen; a run that then passes its checks "
        "is saved as <name>.proposed.json for review, the recipe itself is not changed. The "
        "safety gate knows English and Russian words only",
    )
    run.add_argument(
        "--repair-url",
        default=DEFAULT_BASE_URL,
        help="OpenAI-compatible endpoint on this computer; default: %(default)s",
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
    _print_recipe(options.out, recipe)
    if recipe.unverified:
        print("warning: no postcondition found; add one with --check", file=sys.stderr)
    return 0


def _choose_serial(client: Any, requested: Optional[str]) -> str:
    """The device to use. With several attached the caller has to name one."""
    if requested:
        return requested
    result = client.call_tool("android_list_devices", {})
    devices = result.data if isinstance(result.data, list) else []
    serials = [str(d["serial"]) for d in devices if isinstance(d, dict) and d.get("serial")]
    if len(serials) > 1:
        raise DroidPathConfigurationError(
            f"several devices are attached ({', '.join(serials)}); pass --serial to name one, and "
            "a --daemon-port of its own"
        )
    if not serials:
        raise DroidPathConfigurationError(
            "no device is ready; connect a phone or start an emulator, accept the USB debugging "
            "prompt, and check with `npx -y droidpath doctor`"
        )
    return serials[0]


def _check_server(client: Any) -> None:
    """An older server ignores ``format`` and ``include_screen``; nothing would be found."""
    for tool in client.list_tools():
        if tool.name == "android_get_ui_tree":
            if "format" in tool.input_schema.get("properties", {}):
                return
            break
    info = client.server_info
    raise DroidPathConfigurationError(
        f"this droidpath-mcp ({info.version if info else 'unknown version'}) is too old for "
        "recipes. Install a newer release from https://github.com/V0val0x/DroidPath/releases or "
        "set DROIDPATH_MCP_BIN to a newer build"
    )


def _python_command() -> str:
    return "py -m droidpath" if sys.platform == "win32" else "python3 -m droidpath"


def _join(arguments: Sequence[str]) -> str:
    if sys.platform == "win32":
        return subprocess.list2cmdline(arguments)
    return " ".join(shlex.quote(argument) for argument in arguments)


def _record_lines(options: argparse.Namespace) -> Iterator[Tuple[str, str]]:
    if options.do is not None:
        for number, line in enumerate(options.do, start=1):
            yield f"step {number}", line
        return
    if options.steps is not None:
        lines = options.steps.read_text(encoding="utf-8").splitlines()
        for number, line in enumerate(lines, start=1):
            yield f"{options.steps}:{number}", line
        return
    print(f"Do the task one step at a time:\n{STEP_HELP}")
    while True:
        try:
            line = input("step> ")
        except EOFError:
            print()
            return
        yield "prompt", line


def _record(options: argparse.Namespace) -> int:
    if options.out.exists() and not options.force:
        raise ValueError(f"{options.out} already exists; pass --force to overwrite it")
    if options.steps is not None and not options.steps.is_file():
        raise ValueError(f"no steps file at {options.steps}")
    with tempfile.TemporaryDirectory(prefix="droidpath-record-") as scratch:
        traces = Path(options.trace_dir or scratch).resolve()
        before = set(traces.glob("*.jsonl")) if traces.is_dir() else set()
        with DroidPathClient(daemon_port=options.daemon_port, trace_dir=str(traces)) as client:
            device = _device(client, options)
            recorder = Recorder(device)
            prompt = options.do is None and options.steps is None
            if not record_steps(recorder, _record_lines(options), keep_going=prompt):
                print("nothing saved")
                return 0
        written = sorted(set(traces.glob("*.jsonl")) - before)
        if not recorder.steps or not written:
            raise ValueError("no step was recorded; nothing saved")
        recipe = recipe_from_trace(
            written[-1],
            options.name or options.out.stem,
            options.goal,
            recorder.parameters,
            recorder.checks,
            derive=True,
        )
    recipe.save(options.out)
    _print_recipe(options.out, recipe)
    if recipe.verified and not recorder.checks:
        print("these checks were guessed from the last screen; a `check LABEL` step sets your own")
    if options.trace_dir:
        print(f"trace: {written[-1]}")
    command = ["run-recipe", str(options.out), "--serial", device.serial]
    if options.daemon_port is not None:
        command += ["--daemon-port", str(options.daemon_port)]
    for name in recorder.parameters:
        command += ["-p", f"{name}=VALUE"]
    if recipe.unverified:
        print("add a `check LABEL` step so that a run can tell success from failure")
        command.append("--allow-unverified")
    print(f"run it: {_python_command()} {_join(command)}")
    return 0


class _OnDevice:
    """Addresses every call to the one chosen device."""

    def __init__(self, client: Any, serial: str) -> None:
        self._client, self.serial = client, serial

    def call_tool(self, name: str, arguments: Dict[str, Any]) -> Any:
        return self._client.call_tool(name, {**arguments, "device_serial": self.serial})


def _device(client: Any, options: argparse.Namespace) -> _OnDevice:
    """Check the server, choose the device, and only then touch it."""
    _check_server(client)
    serial = _choose_serial(client, options.serial or os.environ.get("ANDROID_SERIAL"))
    if options.deploy:
        client.deploy(serial=serial)
    return _OnDevice(client, serial)


def _print_recipe(path: Path, recipe: Recipe) -> None:
    print(f"wrote {path}: {len(recipe.macro.steps)} steps")
    for check in recipe.postconditions:
        print(f"  check {check.kind}: {check.value}")
        if check.setting:
            print(f"    and stored setting {check.setting.key}: {check.setting.expected}")


def _run(options: argparse.Namespace) -> int:
    recipe = Recipe.load(options.recipe)
    values = _parameters(options.param)
    if options.dry_run:
        for index, step in enumerate(recipe.macro.plan(values)):
            anchor = recipe.anchors.get(index)
            detail = anchor.describe() if anchor else json.dumps(step.arguments, ensure_ascii=False)
            print(f"{index} {step.tool} {detail}")
        return 0
    repair = None
    if options.repair_with:
        repair = ModelRepair(LocalModel(options.repair_with, options.repair_url))
    with DroidPathClient(daemon_port=options.daemon_port) as client:
        result = run_recipe(
            _device(client, options),
            recipe,
            values,
            allow_unverified=options.allow_unverified,
            on_failure=options.on_failure,
            repair=repair,
        )
    proposal = None
    if repair is not None and result.repaired_recipe is not None:
        proposal = save_proposal(options.recipe, result.repaired_recipe, repair)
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
            "notes": list(result.notes),
            "repaired_steps": list(result.repaired_steps),
            "proposal": str(proposal) if proposal else None,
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
    if not options.json:
        for note in result.notes:
            print(f"note: {note}")
    if proposal:
        print(
            f"REVIEW NEEDED: a local model changed step "
            f"{', '.join(map(str, result.repaired_steps))} and the checks passed. The proposal is "
            f"in {proposal}; compare it with {options.recipe} before you use it. "
            f"{options.recipe.name} was not changed.",
            file=sys.stderr if options.json else sys.stdout,
        )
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
        if options.command == "record":
            return _record(options)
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
    except KeyboardInterrupt:
        print("\ninterrupted", file=sys.stderr)
        return 130
    except NeedsPerson as error:
        print(error, file=sys.stderr)
        return EXIT_NEEDS_PERSON
    except FileNotFoundError as error:
        print(f"error: no file at {error.filename}", file=sys.stderr)
        return 1
    except (DroidPathError, ValueError, OSError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
