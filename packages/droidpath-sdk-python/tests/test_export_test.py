"""export_test: generated pytest files, hostile macro text, CLI, and macro stops."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Tuple

import pytest

from droidpath import (
    Macro,
    MacroParameter,
    MacroStep,
    MacroValidationError,
    ToolResult,
    export_test,
    run_macro,
)
from droidpath.cli import main
from droidpath.export_test import macro_slug

FAKE_SERVER = Path(__file__).parent / "fake_mcp_server.py"
SDK_SRC = Path(__file__).resolve().parents[1] / "src"


def sample_macro(**kwargs: Any) -> Macro:
    defaults: Dict[str, Any] = {
        "name": "Settings tour",
        "steps": (
            MacroStep("android_graph_stats", {}),
            MacroStep("android_get_ui_tree", {}),
        ),
    }
    defaults.update(kwargs)
    return Macro(**defaults)


def _mcp_wrapper(tmp_path: Path) -> Path:
    if sys.platform == "win32":  # pragma: no cover - Windows wrapper
        wrapper = tmp_path / "fake_mcp.cmd"
        wrapper.write_text(f'@"{sys.executable}" "{FAKE_SERVER}" %*\r\n', encoding="utf-8")
        return wrapper
    wrapper = tmp_path / "fake_mcp"
    wrapper.write_text(
        f'#!/bin/sh\nexec "{sys.executable}" "{FAKE_SERVER}" "$@"\n',
        encoding="utf-8",
    )
    wrapper.chmod(0o755)
    return wrapper


def _run_generated(tmp_path: Path, source: str) -> subprocess.CompletedProcess[str]:
    test_file = tmp_path / "test_generated.py"
    test_file.write_text(source, encoding="utf-8")
    env = os.environ.copy()
    env["DROIDPATH_MCP_BIN"] = str(_mcp_wrapper(tmp_path))
    env["PYTHONPATH"] = os.pathsep.join(
        part for part in (str(SDK_SRC), env.get("PYTHONPATH", "")) if part
    )
    env.pop("ANDROID_SERIAL", None)
    return subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", str(test_file)],
        capture_output=True,
        text=True,
        timeout=120,
        cwd=tmp_path,
        env=env,
        check=False,
    )


def test_generated_source_compiles_and_passes_against_the_fake_server(tmp_path: Path) -> None:
    source = export_test(sample_macro())
    compile(source, "test_generated.py", "exec")
    done = _run_generated(tmp_path, source)
    assert done.returncode == 0, done.stdout + done.stderr
    assert "1 passed" in done.stdout


def test_confirmed_step_is_refused() -> None:
    macro = sample_macro(
        steps=(
            MacroStep("android_launch_app", {"package": "com.android.settings", "confirmed": True}),
        )
    )
    with pytest.raises(MacroValidationError, match="confirmed"):
        export_test(macro)


def test_unknown_parameter_is_refused() -> None:
    macro = sample_macro(parameters=(MacroParameter("target"),))
    with pytest.raises(MacroValidationError, match="unknown macro parameters"):
        export_test(macro, parameters={"other": "x"})


def test_missing_required_parameter_fails_the_generated_test_with_its_name(
    tmp_path: Path,
) -> None:
    macro = sample_macro(
        parameters=(MacroParameter("target"),),
        steps=(MacroStep("android_navigate_to_node", {"target": "${target}"}),),
    )
    source = export_test(macro)
    compile(source, "test_generated.py", "exec")
    done = _run_generated(tmp_path, source)
    assert done.returncode != 0
    assert "DROIDPATH_PARAM_TARGET" in done.stdout + done.stderr


def test_hostile_names_and_texts_compile_without_executing_code(tmp_path: Path) -> None:
    marker = tmp_path / "pwned"
    hostile = (
        "'); __import__('os').system('touch " + str(marker) + "'); ('"
        '""" triple \\ backslash {braces}\n日本語'
    )
    macro = Macro(
        name='evil \'""" \\\\ {x}\n日本語',
        steps=(MacroStep("android_type_text", {"text": hostile, "note": hostile}),),
    )
    source = export_test(macro)
    compile(source, "test_generated.py", "exec")
    assert not marker.exists()

    done = _run_generated(tmp_path, source)
    assert done.returncode == 0, done.stdout + done.stderr
    assert not marker.exists(), "macro text was executed as code"


def test_expect_text_appends_a_final_wait_for_step(tmp_path: Path) -> None:
    macro = sample_macro(steps=(MacroStep("android_graph_stats", {}),))
    source = export_test(macro, expect_text="Ready")
    compile(source, "test_generated.py", "exec")
    assert "android_wait_for" in source
    assert source.index("android_wait_for") > source.index("android_graph_stats")
    assert "Ready" in source
    assert "timeout_ms" in source

    done = _run_generated(tmp_path, source)
    assert done.returncode == 0, done.stdout + done.stderr

    with pytest.raises(ValueError, match="expect_text"):
        export_test(macro, expect_text="   ")


def test_cli_writes_refuses_overwrite_and_prints_to_stdout(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    macro = sample_macro()
    macro_path = tmp_path / "macro.json"
    macro.save(macro_path)
    expected = export_test(Macro.load(macro_path))
    out = tmp_path / "exported.py"

    assert main(["export-test", str(macro_path), "-o", str(out)]) == 0
    assert out.read_text(encoding="utf-8") == expected

    assert main(["export-test", str(macro_path), "-o", str(out)]) == 1
    assert "already exists" in capsys.readouterr().err

    assert main(["export-test", str(macro_path), "-o", str(out), "--force"]) == 0
    assert out.read_text(encoding="utf-8") == expected
    capsys.readouterr()

    assert main(["export-test", str(macro_path), "-o", "-"]) == 0
    assert capsys.readouterr().out == expected

    monkeypatch.chdir(tmp_path)
    assert main(["export-test", str(macro_path)]) == 0
    assert (tmp_path / f"test_{macro_slug(macro.name)}.py").is_file()


class TimeoutClient:
    def __init__(self) -> None:
        self.calls: List[Tuple[str, Dict[str, Any]]] = []

    def call_tool(self, name: str, arguments: Dict[str, Any]) -> ToolResult:
        self.calls.append((name, dict(arguments)))
        text = '{"status": "timeout", "has_ui_tree": false}'
        return ToolResult(
            tool_name=name,
            text=text,
            blocks=({"type": "text", "text": text},),
            is_error=False,
            elapsed_ms=0.0,
        )


def test_run_macro_stops_when_a_step_times_out() -> None:
    client = TimeoutClient()
    macro = Macro(
        name="wait",
        steps=(
            MacroStep("android_wait_for", {"text": "Ready"}),
            MacroStep("android_graph_stats", {}),
        ),
    )
    run = run_macro(client, macro)
    assert run.success is False
    assert run.stopped_reason is not None and "timeout" in run.stopped_reason
    assert len(run.outcomes) == 1
    assert client.calls == [("android_wait_for", {"text": "Ready"})]
