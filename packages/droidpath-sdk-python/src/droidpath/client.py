"""Synchronous JSON-RPC client for the ``droidpath-mcp`` stdio server."""

from __future__ import annotations

import atexit
import contextlib
import itertools
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from collections import deque
from concurrent.futures import Future
from concurrent.futures import TimeoutError as FuturesTimeoutError
from pathlib import Path
from typing import Any, Deque, Dict, List, Mapping, Optional, Sequence

from .errors import (
    DroidPathConfigurationError,
    DroidPathConnectionError,
    DroidPathProtocolError,
    DroidPathRpcError,
    DroidPathTimeout,
    DroidPathToolError,
)
from .models import ServerInfo, StoredSetting, ToolInfo, ToolResult

_MAX_RPC_LINE_BYTES = 16 * 1024 * 1024
_DEFAULT_TIMEOUT_SECONDS = 120.0
_STDERR_TAIL_LINES = 80


def _jsonrpc_line(payload: Mapping[str, Any]) -> bytes:
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8") + b"\n"


def _drop_none(arguments: Mapping[str, Any]) -> Dict[str, Any]:
    return {key: value for key, value in arguments.items() if value is not None}


def _require_bool(name: str, value: bool) -> bool:
    if not isinstance(value, bool):
        raise TypeError(f"{name} must be a bool, got {type(value).__name__}")
    return value


def _require_int(name: str, value: int, minimum: int, maximum: Optional[int] = None) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{name} must be an int, got {type(value).__name__}")
    if value < minimum:
        raise ValueError(f"{name} must be >= {minimum}, got {value}")
    if maximum is not None and value > maximum:
        raise ValueError(f"{name} must be <= {maximum}, got {value}")
    return value


def _require_text(name: str, value: str, *, allow_empty: bool = False) -> str:
    if not isinstance(value, str):
        raise TypeError(f"{name} must be a str, got {type(value).__name__}")
    if not allow_empty and not value:
        raise ValueError(f"{name} must not be empty")
    return value


def _flag(name: str, value: bool) -> Optional[bool]:
    """An off-by-default flag: left out when off, so older servers see no change."""
    return _require_bool(name, value) or None


def _port_from_env() -> Optional[int]:
    raw = os.environ.get("DROIDPATH_DAEMON_PORT", "").strip()
    if not raw:
        return None
    if not raw.isdigit() or int(raw) > 65535:
        raise ValueError(f"DROIDPATH_DAEMON_PORT must be a port number, got {raw!r}")
    return int(raw)


def _timing_arguments(natural_timing: bool, timing_seed: Optional[int]) -> Dict[str, Any]:
    """Arguments of the optional QA input variation. Empty when it is off."""
    if not _require_bool("natural_timing", natural_timing):
        if timing_seed is not None:
            raise ValueError("timing_seed needs natural_timing=True")
        return {}
    if timing_seed is not None:
        _require_int("timing_seed", timing_seed, 0)
    return _drop_none({"natural_timing": True, "timing_seed": timing_seed})


class DroidPathClient:
    """Manage a ``droidpath-mcp --stdio`` process and call its sixteen MCP tools.

    The client speaks newline-delimited JSON-RPC 2.0 over the subprocess pipes,
    supports concurrent callers, and exposes typed wrappers for every DroidPath
    tool. Tool-level failures (``isError: true``) are returned as
    :class:`~droidpath.models.ToolResult` objects; call
    :meth:`ToolResult.require_ok` to turn them into exceptions.

    Example::

        with DroidPathClient() as client:
            client.deploy()
            result = client.navigate_to_node("Night Light", auto_explore=True)
            print(result.status, result.data)

    ``trace_dir`` records every call to a JSONL file in that directory, the input
    of ``compile-recipe``. Without ``daemon_port`` the ``DROIDPATH_DAEMON_PORT``
    variable is used, then the default port of the server.
    """

    def __init__(
        self,
        binary: Optional[str] = None,
        *,
        args: Optional[Sequence[str]] = None,
        daemon_port: Optional[int] = None,
        graph_path: Optional[str] = None,
        daemon_jar: Optional[str] = None,
        trace_dir: Optional[str] = None,
        serial: Optional[str] = None,
        relay_url: Optional[str] = None,
        relay_token: Optional[str] = None,
        relay_device_id: Optional[str] = None,
        env: Optional[Mapping[str, str]] = None,
        cwd: Optional[str] = None,
        timeout: float = _DEFAULT_TIMEOUT_SECONDS,
        start_timeout: float = 30.0,
        auto_start: bool = True,
        deploy: bool = False,
        deploy_timeout: float = 120.0,
    ) -> None:
        if timeout <= 0:
            raise ValueError("timeout must be > 0")
        if start_timeout <= 0:
            raise ValueError("start_timeout must be > 0")
        if daemon_port is None:
            daemon_port = _port_from_env()
        if daemon_port is not None:
            _require_int("daemon_port", daemon_port, 0, 65535)
        if relay_url is not None:
            _require_text("relay_url", relay_url)
            if not (relay_url.startswith("ws://") or relay_url.startswith("wss://")):
                raise ValueError("relay_url must start with ws:// or wss://")
            if not relay_token:
                raise ValueError("relay_token is required when relay_url is set")
            if not relay_device_id:
                raise ValueError("relay_device_id is required when relay_url is set")

        self._binary = binary
        self._explicit_args = list(args) if args is not None else None
        self._daemon_port = daemon_port
        self._graph_path = graph_path
        self._daemon_jar = daemon_jar
        self._trace_dir = trace_dir
        self._serial = serial
        self._relay_url = relay_url
        self._relay_token = relay_token
        self._relay_device_id = relay_device_id
        self._env_overrides = dict(env or {})
        self._cwd = cwd
        self._timeout = timeout
        self._start_timeout = start_timeout
        self._auto_start = auto_start
        self._deploy_on_start = deploy
        self._deploy_timeout = deploy_timeout
        self._deployed = False

        self._state_lock = threading.RLock()
        self._write_lock = threading.Lock()
        self._id_lock = threading.Lock()
        self._ids = itertools.count(1)
        self._pending: Dict[int, Future[Dict[str, Any]]] = {}
        self._pending_lock = threading.Lock()

        self._proc: Optional[subprocess.Popen[bytes]] = None
        self._reader: Optional[threading.Thread] = None
        self._stderr_reader: Optional[threading.Thread] = None
        self._closed = threading.Event()
        self._closed_by_user = False
        self._started = False
        self._stderr_tail: Deque[str] = deque(maxlen=_STDERR_TAIL_LINES)
        self._protocol_warnings: Deque[str] = deque(maxlen=20)
        self._server_info: Optional[ServerInfo] = None
        self._macro_recorder: Optional[Any] = None

        if auto_start:
            self.start()
            if deploy:
                self.deploy(timeout=deploy_timeout)
                self._deployed = True

    # ------------------------------------------------------------------ lifecycle

    @property
    def started(self) -> bool:
        """True while the subprocess is running and the client is open."""
        return self._started and not self._closed.is_set()

    @property
    def server_info(self) -> Optional[ServerInfo]:
        """Metadata from the MCP ``initialize`` handshake, when available."""
        return self._server_info

    @property
    def stderr_tail(self) -> List[str]:
        """Last stderr lines emitted by ``droidpath-mcp`` (useful in bug reports)."""
        with self._pending_lock:
            return list(self._stderr_tail)

    @property
    def protocol_warnings(self) -> List[str]:
        """Malformed stdout lines skipped by the reader thread."""
        with self._pending_lock:
            return list(self._protocol_warnings)

    def start(self) -> DroidPathClient:
        """Spawn ``droidpath-mcp --stdio`` if it is not running yet."""
        with self._state_lock:
            if self._started and not self._closed.is_set():
                return self
            if self._closed.is_set():
                self._closed.clear()
            self._closed_by_user = False
            if self._proc is not None and self._proc.poll() is None:
                self._started = True
                return self

            command = self._build_command()
            env = os.environ.copy()
            env.update(self._env_overrides)
            try:
                proc = subprocess.Popen(
                    command,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    env=env,
                    cwd=self._cwd,
                    bufsize=0,
                )
            except FileNotFoundError as exc:
                raise DroidPathConfigurationError(
                    f"Could not start {command[0]!r}. Install DroidPath or set "
                    "DROIDPATH_MCP_BIN / pass binary=... ."
                ) from exc
            except OSError as exc:
                raise DroidPathConfigurationError(f"Could not start {command[0]!r}: {exc}") from exc

            self._proc = proc
            self._started = True
            self._reader = threading.Thread(
                target=self._read_stdout_loop,
                name="droidpath-sdk-reader",
                daemon=True,
            )
            self._stderr_reader = threading.Thread(
                target=self._read_stderr_loop,
                name="droidpath-sdk-stderr",
                daemon=True,
            )
            self._reader.start()
            self._stderr_reader.start()

        try:
            self._initialize()
        except Exception:
            self.close()
            raise
        return self

    def close(self) -> None:
        """Terminate the subprocess and fail all outstanding requests."""
        with self._state_lock:
            self._closed_by_user = True
            if not self._started and self._proc is None:
                self._closed.set()
                return
            self._started = False
            self._closed.set()
            proc = self._proc
            self._proc = None

        self._fail_pending(DroidPathConnectionError("DroidPathClient was closed"))
        if proc is None:
            return
        try:
            if proc.stdin is not None:
                proc.stdin.close()
        except OSError:
            pass
        try:
            proc.wait(timeout=2.0)
        except subprocess.TimeoutExpired:
            proc.terminate()
            try:
                proc.wait(timeout=2.0)
            except subprocess.TimeoutExpired:
                proc.kill()
                with contextlib.suppress(subprocess.TimeoutExpired):
                    proc.wait(timeout=2.0)
        for thread, stream in (
            (self._reader, proc.stdout),
            (self._stderr_reader, proc.stderr),
        ):
            if thread is not None and thread.is_alive():
                thread.join(timeout=2.0)
            # A reader still blocked in readline holds the buffer lock, so
            # closing its stream here could hang. Leave that one to the process exit.
            if stream is not None and (thread is None or not thread.is_alive()):
                with contextlib.suppress(OSError, ValueError):
                    stream.close()

    def __enter__(self) -> DroidPathClient:
        if not self.started:
            self.start()
        if self._deploy_on_start and not self._deployed:
            self.deploy(timeout=self._deploy_timeout)
            self._deployed = True
        return self

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        self.close()

    def __del__(self) -> None:
        with contextlib.suppress(Exception):  # pragma: no cover - interpreter shutdown
            self.close()

    # ------------------------------------------------------------------ deployment

    def deploy(
        self, *, serial: Optional[str] = None, timeout: Optional[float] = None
    ) -> Dict[str, Any]:
        """Run ``droidpath-mcp deploy`` to push and launch the Android daemon."""
        command = [self._resolve_binary(), "deploy"]
        target_serial = serial or self._serial
        if target_serial:
            command.extend(["--serial", target_serial])
        if self._daemon_port is not None:
            command.extend(["--daemon-port", str(self._daemon_port)])
        if self._daemon_jar:
            command.extend(["--daemon-jar", self._daemon_jar])
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=timeout or self._deploy_timeout,
            env={**os.environ, **self._env_overrides},
            cwd=self._cwd,
        )
        if completed.returncode != 0:
            detail = (completed.stderr or completed.stdout or "deploy failed").strip()
            if "android-daemon.jar not found" in detail:
                detail += (
                    "\nRun `npx -y droidpath start` once: it carries the helper file and copies "
                    "it to the phone. Or pass daemon_jar=/path/to/android-daemon.jar."
                )
            raise DroidPathToolError("deploy", detail)
        try:
            parsed = json.loads(completed.stdout)
        except ValueError:
            return {"stdout": completed.stdout.strip()}
        return parsed if isinstance(parsed, dict) else {"result": parsed}

    # ------------------------------------------------------------------ macros

    def recording(
        self,
        name: str,
        *,
        description: str = "",
        parameters: Sequence[Any] = (),
        tags: Sequence[str] = (),
        include_device_serial: bool = False,
    ) -> Any:
        """Record subsequent tool calls into a portable macro.

        Example::

            with client.recording("open_night_light") as recording:
                client.navigate_to_node("Night Light", auto_explore=True)
            macro = recording.finish()
        """
        from .macros import MacroRecorder

        return MacroRecorder(
            self,
            name,
            description=description,
            parameters=parameters,
            tags=tags,
            include_device_serial=include_device_serial,
        )

    def run_macro(
        self,
        macro: Any,
        parameters: Optional[Mapping[str, Any]] = None,
        *,
        dry_run: bool = False,
        stop_on_error: bool = True,
    ) -> Any:
        """Replay a macro through this client; blocked statuses always stop it."""
        from .macros import run_macro

        return run_macro(
            self,
            macro,
            parameters,
            dry_run=dry_run,
            stop_on_error=stop_on_error,
        )

    # ------------------------------------------------------------------ MCP surface

    def list_tools(self, *, timeout: Optional[float] = None) -> List[ToolInfo]:
        """Return the sixteen tools advertised by the server."""
        payload = self.request("tools/list", {}, timeout=timeout or self._timeout)
        if not isinstance(payload, dict) or not isinstance(payload.get("tools"), list):
            raise DroidPathProtocolError("tools/list response is missing a tools array")
        return [ToolInfo.from_mcp(entry) for entry in payload["tools"] if isinstance(entry, dict)]

    def call_tool(
        self,
        name: str,
        arguments: Optional[Mapping[str, Any]] = None,
        *,
        timeout: Optional[float] = None,
    ) -> ToolResult:
        """Call any MCP tool by name and normalize its content blocks."""
        _require_text("name", name)
        started = time.perf_counter()
        effective = dict(arguments or {})
        # A client bound to a serial must address that device on every call.
        # Without this the server falls back to its default device when more
        # than one is connected, which silently reads the wrong phone.
        if self._serial and "device_serial" not in effective:
            effective["device_serial"] = self._serial
        result = self.request(
            "tools/call",
            {"name": name, "arguments": effective},
            timeout=timeout or self._timeout,
        )
        if not isinstance(result, dict):
            raise DroidPathProtocolError(f"tools/call for {name!r} returned a non-object result")
        content = result.get("content")
        if not isinstance(content, list):
            raise DroidPathProtocolError(f"tools/call for {name!r} is missing a content array")
        blocks = [block for block in content if isinstance(block, dict)]
        text = "\n".join(
            block["text"]
            for block in blocks
            if block.get("type") == "text" and isinstance(block.get("text"), str)
        )
        tool_result = ToolResult(
            tool_name=name,
            text=text,
            blocks=tuple(blocks),
            is_error=bool(result.get("isError", False)),
            elapsed_ms=(time.perf_counter() - started) * 1000.0,
        )
        recorder = self._macro_recorder
        if recorder is not None:
            recorder._record(name, effective, tool_result)
        return tool_result

    def request(
        self,
        method: str,
        params: Optional[Mapping[str, Any]] = None,
        *,
        timeout: Optional[float] = None,
    ) -> Any:
        """Send one JSON-RPC request and return its ``result`` value."""
        if not self.started:
            if self._closed_by_user:
                raise DroidPathConnectionError(
                    "client is closed; call start() to open a new droidpath-mcp process"
                )
            if self._auto_start:
                self.start()
            else:
                raise DroidPathConnectionError("client is not started")
        proc = self._proc
        if proc is None or proc.poll() is not None:
            raise DroidPathConnectionError(
                "droidpath-mcp exited unexpectedly" + self._stderr_hint()
            )

        with self._id_lock:
            request_id = next(self._ids)
        payload: Dict[str, Any] = {"jsonrpc": "2.0", "id": request_id, "method": method}
        if params is not None:
            payload["params"] = dict(params)
        future: Future[Dict[str, Any]] = Future()
        with self._pending_lock:
            self._pending[request_id] = future

        try:
            self._write(payload)
        except Exception:
            with self._pending_lock:
                self._pending.pop(request_id, None)
            raise

        wait_seconds = timeout if timeout is not None else self._timeout
        try:
            response = future.result(timeout=wait_seconds)
        except FuturesTimeoutError:
            with self._pending_lock:
                self._pending.pop(request_id, None)
            raise DroidPathTimeout(
                f"no response to {method!r} within {wait_seconds:.1f}s" + self._stderr_hint()
            ) from None

        error = response.get("error")
        if isinstance(error, dict):
            code = error.get("code", -32603)
            message = error.get("message", "unknown JSON-RPC error")
            raise DroidPathRpcError(
                int(code) if isinstance(code, (int, float)) else -32603,
                str(message),
                error.get("data"),
            )
        return response.get("result")

    # ------------------------------------------------------------------ typed tools

    def navigate_to_node(
        self,
        target: Optional[str] = None,
        *,
        target_hash: Optional[str] = None,
        max_steps: int = 12,
        step_timeout_ms: int = 2000,
        confirmed: bool = False,
        auto_explore: bool = False,
        device_serial: Optional[str] = None,
        timeout: Optional[float] = None,
    ) -> ToolResult:
        """Compute and execute an A* route across the persisted screen graph."""
        if target is not None:
            _require_text("target", target)
        if target_hash is not None:
            _require_text("target_hash", target_hash)
        if target is None and target_hash is None:
            raise ValueError("provide target or target_hash")
        _require_int("max_steps", max_steps, 1, 30)
        _require_int("step_timeout_ms", step_timeout_ms, 250, 10_000)
        _require_bool("confirmed", confirmed)
        _require_bool("auto_explore", auto_explore)
        return self.call_tool(
            "android_navigate_to_node",
            _drop_none(
                {
                    "target": target,
                    "target_hash": target_hash,
                    "max_steps": max_steps,
                    "step_timeout_ms": step_timeout_ms,
                    "confirmed": confirmed,
                    "auto_explore": auto_explore,
                    "device_serial": device_serial,
                }
            ),
            timeout=timeout,
        )

    def explore_and_click(
        self,
        target: str,
        *,
        max_scrolls: int = 8,
        step_timeout_ms: int = 2000,
        confirmed: bool = False,
        prefer_graph_route: bool = True,
        auto_vision_fallback: bool = False,
        device_serial: Optional[str] = None,
        timeout: Optional[float] = None,
    ) -> ToolResult:
        """Find and tap a UI element with bounded scrolling and graph fallback."""
        _require_text("target", target)
        _require_int("max_scrolls", max_scrolls, 0, 10)
        _require_int("step_timeout_ms", step_timeout_ms, 250, 10_000)
        _require_bool("confirmed", confirmed)
        _require_bool("prefer_graph_route", prefer_graph_route)
        return self.call_tool(
            "android_explore_and_click",
            _drop_none(
                {
                    "target": target,
                    "max_scrolls": max_scrolls,
                    "step_timeout_ms": step_timeout_ms,
                    "confirmed": confirmed,
                    "prefer_graph_route": prefer_graph_route,
                    "auto_vision_fallback": _flag("auto_vision_fallback", auto_vision_fallback),
                    "device_serial": device_serial,
                }
            ),
            timeout=timeout,
        )

    def get_ui_tree(
        self,
        *,
        include_vision: bool = False,
        vision_max_width: int = 540,
        vision_quality: int = 50,
        auto_vision_fallback: bool = False,
        device_serial: Optional[str] = None,
        timeout: Optional[float] = None,
    ) -> ToolResult:
        """Read the live accessibility tree, optionally with a compressed JPEG.

        With ``auto_vision_fallback`` a JPEG with numbered boxes is attached only
        when the tree has few labels or the last two element lookups missed.
        """
        _require_bool("include_vision", include_vision)
        _require_int("vision_max_width", vision_max_width, 160, 1080)
        _require_int("vision_quality", vision_quality, 10, 85)
        return self.call_tool(
            "android_get_ui_tree",
            _drop_none(
                {
                    "include_vision": include_vision,
                    "vision_max_width": vision_max_width,
                    "vision_quality": vision_quality,
                    "auto_vision_fallback": _flag("auto_vision_fallback", auto_vision_fallback),
                    "device_serial": device_serial,
                }
            ),
            timeout=timeout,
        )

    def graph_stats(self, *, timeout: Optional[float] = None) -> ToolResult:
        """Read persisted Spatial Graph telemetry without touching a device."""
        return self.call_tool("android_graph_stats", {}, timeout=timeout)

    def list_devices(self, *, timeout: Optional[float] = None) -> ToolResult:
        """List connected ADB devices and connection type."""
        return self.call_tool("android_list_devices", {}, timeout=timeout)

    def tap_element(
        self,
        *,
        x: Optional[int] = None,
        y: Optional[int] = None,
        text: Optional[str] = None,
        resource_id: Optional[str] = None,
        content_desc: Optional[str] = None,
        natural_timing: bool = False,
        timing_seed: Optional[int] = None,
        auto_vision_fallback: bool = False,
        confirmed: bool = False,
        device_serial: Optional[str] = None,
        timeout: Optional[float] = None,
    ) -> ToolResult:
        """Tap exact coordinates or the first visible element matching a selector.

        ``natural_timing`` varies the touch point inside the element's bounds and
        the touch duration, to exercise touch targets in QA runs. It is off by
        default; the result names the seed, and ``timing_seed`` repeats a run.
        A hazardous target stops with ``requires_confirmation`` unless
        ``confirmed`` is true; set it only after the user approved that tap.
        """
        _require_bool("confirmed", confirmed)
        if (x is None) != (y is None):
            raise ValueError("x and y must be provided together")
        if x is not None:
            _require_int("x", x, 0)
            _require_int("y", y if y is not None else -1, 0)
        if x is None and text is None and resource_id is None and content_desc is None:
            raise ValueError("provide x/y or at least one of text/resource_id/content_desc")
        for name, value in (
            ("text", text),
            ("resource_id", resource_id),
            ("content_desc", content_desc),
        ):
            if value is not None:
                _require_text(name, value)
        return self.call_tool(
            "android_tap_element",
            _drop_none(
                {
                    "x": x,
                    "y": y,
                    "text": text,
                    "resource_id": resource_id,
                    "content_desc": content_desc,
                    **_timing_arguments(natural_timing, timing_seed),
                    "auto_vision_fallback": _flag("auto_vision_fallback", auto_vision_fallback),
                    "confirmed": True if confirmed else None,
                    "device_serial": device_serial,
                }
            ),
            timeout=timeout,
        )

    def swipe(
        self,
        x1: int,
        y1: int,
        x2: int,
        y2: int,
        *,
        duration_ms: Optional[int] = None,
        natural_timing: bool = False,
        timing_seed: Optional[int] = None,
        device_serial: Optional[str] = None,
        timeout: Optional[float] = None,
        confirmed: bool = False,
    ) -> ToolResult:
        """Perform a touch swipe between two screen-space points.

        ``natural_timing`` varies the duration and bends the path slightly.
        A sideways swipe that starts on a hazardous label (slide to pay) stops
        with ``requires_confirmation`` unless ``confirmed`` is true; set it only
        after the user approved that slide.
        """
        _require_int("x1", x1, 0)
        _require_int("y1", y1, 0)
        _require_int("x2", x2, 0)
        _require_int("y2", y2, 0)
        if duration_ms is not None:
            _require_int("duration_ms", duration_ms, 50, 5000)
        _require_bool("confirmed", confirmed)
        return self.call_tool(
            "android_swipe",
            _drop_none(
                {
                    "x1": x1,
                    "y1": y1,
                    "x2": x2,
                    "y2": y2,
                    "duration_ms": duration_ms,
                    **_timing_arguments(natural_timing, timing_seed),
                    "confirmed": True if confirmed else None,
                    "device_serial": device_serial,
                }
            ),
            timeout=timeout,
        )

    def type_text(
        self,
        text: str,
        *,
        press_enter: bool = False,
        append: bool = False,
        natural_timing: bool = False,
        timing_seed: Optional[int] = None,
        device_serial: Optional[str] = None,
        timeout: Optional[float] = None,
        confirmed: bool = False,
    ) -> ToolResult:
        """Type ASCII or Unicode text into the focused input field.

        The text replaces what the field holds; ``append`` keeps it and adds to
        its end. An empty text clears the field.
        ``natural_timing`` inserts the text character by character with pauses,
        so that text watchers run between keystrokes. With ``press_enter`` a
        hazardous button (Send, Pay) on screen stops it with
        ``requires_confirmation`` unless ``confirmed`` is true; nothing is typed
        then. Set it only after the user approved that submit.
        """
        _require_text("text", text, allow_empty=not append)
        _require_bool("press_enter", press_enter)
        _require_bool("append", append)
        _require_bool("confirmed", confirmed)
        return self.call_tool(
            "android_type_text",
            _drop_none(
                {
                    "text": text,
                    "press_enter": press_enter,
                    "append": True if append else None,
                    **_timing_arguments(natural_timing, timing_seed),
                    "confirmed": True if confirmed else None,
                    "device_serial": device_serial,
                }
            ),
            timeout=timeout,
        )

    def keyevent(
        self,
        keycode: str,
        *,
        device_serial: Optional[str] = None,
        timeout: Optional[float] = None,
        confirmed: bool = False,
    ) -> ToolResult:
        """Send a named or numeric Android keyevent.

        ENTER, SPACE and DPAD_CENTER stop with ``requires_confirmation`` while a
        hazardous button (Send, Pay) is on screen, unless ``confirmed`` is true.
        """
        _require_text("keycode", keycode)
        _require_bool("confirmed", confirmed)
        return self.call_tool(
            "android_keyevent",
            _drop_none(
                {
                    "keycode": keycode,
                    "confirmed": True if confirmed else None,
                    "device_serial": device_serial,
                }
            ),
            timeout=timeout,
        )

    def long_press(
        self,
        label: Optional[str] = None,
        *,
        x: Optional[int] = None,
        y: Optional[int] = None,
        duration_ms: int = 600,
        device_serial: Optional[str] = None,
        confirmed: bool = False,
        timeout: Optional[float] = None,
    ) -> ToolResult:
        """Long-press a node found by ``label``, or raw ``x``/``y``, for ``duration_ms``."""
        if (x is None) != (y is None):
            raise ValueError("x and y must be provided together")
        if label is None and x is None:
            raise ValueError("provide label or both x and y")
        if label is not None:
            _require_text("label", label)
        if x is not None:
            _require_int("x", x, 0)
            _require_int("y", y if y is not None else -1, 0)
        _require_int("duration_ms", duration_ms, 300, 5000)
        _require_bool("confirmed", confirmed)
        return self.call_tool(
            "android_long_press",
            _drop_none(
                {
                    "label": label,
                    "x": x,
                    "y": y,
                    "duration_ms": duration_ms,
                    "confirmed": True if confirmed else None,
                    "device_serial": device_serial,
                }
            ),
            timeout=timeout,
        )

    def open_url(
        self,
        url: str,
        *,
        device_serial: Optional[str] = None,
        confirmed: bool = False,
        timeout: Optional[float] = None,
    ) -> ToolResult:
        """Open ``url`` (web link or deep link) on the device through a VIEW intent.

        The server validates the URL (no ``file:``/``content:``/``javascript:``
        schemes, no shell metacharacters) and gates hazardous URLs behind
        ``requires_confirmation`` unless ``confirmed`` is true.
        """
        _require_text("url", url)
        _require_bool("confirmed", confirmed)
        return self.call_tool(
            "android_open_url",
            _drop_none(
                {
                    "url": url,
                    "confirmed": True if confirmed else None,
                    "device_serial": device_serial,
                }
            ),
            timeout=timeout,
        )

    def screen_info(
        self,
        *,
        device_serial: Optional[str] = None,
        timeout: Optional[float] = None,
    ) -> ToolResult:
        """Return the device screen size, density, rotation and orientation.

        Read-only; the server queries ``wm size``, ``wm density`` and
        ``dumpsys input`` over adb.
        """
        return self.call_tool(
            "android_get_screen_info",
            _drop_none({"device_serial": device_serial}),
            timeout=timeout,
        )

    def get_setting(
        self,
        key: str,
        *,
        device_serial: Optional[str] = None,
        timeout: Optional[float] = None,
    ) -> StoredSetting:
        """Read one stored Android setting. Nothing is changed.

        ``key`` is ``bluetooth_on``, ``wifi_on``, ``airplane_mode_on`` or
        ``screen_brightness``; the server refuses every other key. Raises
        :class:`DroidPathToolError` when the setting cannot be read, for example
        in relay mode, on an older server, or for a key that is not allowed.
        """
        _require_text("key", key)
        result = self.call_tool(
            "android_get_setting",
            _drop_none({"key": key, "device_serial": device_serial}),
            timeout=timeout,
        )
        return StoredSetting.from_result(result)

    def launch_app(
        self,
        package: str,
        *,
        first_page: bool = False,
        confirmed: bool = False,
        device_serial: Optional[str] = None,
        timeout: Optional[float] = None,
    ) -> ToolResult:
        """Open an installed app by package name and wait for the window change.

        An app that is already open shows the page it was left on. ``first_page``
        closes its open pages first; unsaved input there is lost.
        """
        _require_text("package", package)
        _require_bool("confirmed", confirmed)
        return self.call_tool(
            "android_launch_app",
            _drop_none(
                {
                    "package": package,
                    "first_page": _flag("first_page", first_page),
                    "confirmed": confirmed,
                    "device_serial": device_serial,
                }
            ),
            timeout=timeout,
        )

    def wait_for(
        self,
        text: Optional[str] = None,
        *,
        content_desc: Optional[str] = None,
        state: str = "appeared",
        timeout_ms: int = 3000,
        device_serial: Optional[str] = None,
        timeout: Optional[float] = None,
    ) -> ToolResult:
        """Wait until a label appears or disappears on the live screen."""
        if text is None and content_desc is None:
            raise ValueError("provide text or content_desc")
        _require_int("timeout_ms", timeout_ms, 100, 15_000)
        return self.call_tool(
            "android_wait_for",
            _drop_none(
                {
                    "text": text,
                    "content_desc": content_desc,
                    "state": state,
                    "timeout_ms": timeout_ms,
                    "device_serial": device_serial,
                }
            ),
            timeout=timeout,
        )

    def set_slider(
        self,
        *,
        fraction: float,
        text: Optional[str] = None,
        resource_id: Optional[str] = None,
        content_desc: Optional[str] = None,
        confirmed: bool = False,
        device_serial: Optional[str] = None,
        timeout: Optional[float] = None,
    ) -> ToolResult:
        """Set a slider to an exact fraction (0.0-1.0) of its range."""
        _require_bool("confirmed", confirmed)
        if not 0.0 <= fraction <= 1.0:
            raise ValueError("fraction must be between 0.0 and 1.0")
        if text is None and resource_id is None and content_desc is None:
            raise ValueError("provide text, resource_id or content_desc")
        return self.call_tool(
            "android_set_slider",
            _drop_none(
                {
                    "fraction": fraction,
                    "text": text,
                    "resource_id": resource_id,
                    "content_desc": content_desc,
                    "confirmed": True if confirmed else None,
                    "device_serial": device_serial,
                }
            ),
            timeout=timeout,
        )

    # ------------------------------------------------------------------ internals

    def _build_command(self) -> List[str]:
        if self._explicit_args is not None:
            if self._binary:
                return [self._resolve_binary(), *self._explicit_args]
            return list(self._explicit_args)
        command = [self._resolve_binary(), "--stdio"]
        if self._relay_url:
            command.extend(
                [
                    "--relay",
                    self._relay_url,
                    "--relay-token",
                    self._relay_token or "",
                    "--device-id",
                    self._relay_device_id or "",
                ]
            )
        if self._daemon_port is not None:
            command.extend(["--daemon-port", str(self._daemon_port)])
        if self._graph_path is not None:
            command.extend(["--graph-path", self._graph_path])
        if self._daemon_jar is not None:
            command.extend(["--daemon-jar", self._daemon_jar])
        if self._trace_dir is not None:
            command.extend(["--trace", self._trace_dir])
        return command

    def _resolve_binary(self) -> str:
        if self._binary:
            return self._resolve_explicit_binary(self._binary)
        candidates: List[str] = []
        env_binary = os.environ.get("DROIDPATH_MCP_BIN")
        if env_binary:
            candidates.append(env_binary)
        found = shutil.which("droidpath-mcp")
        if found:
            candidates.append(found)
        executable = "droidpath-mcp.exe" if sys.platform == "win32" else "droidpath-mcp"
        parents = Path(__file__).resolve().parents
        if len(parents) > 4:
            for profile in ("release", "debug"):
                candidates.append(str(parents[4] / "target" / profile / executable))
        # Where the install scripts and the npm command put it, without a PATH entry.
        home = os.environ.get("DROIDPATH_HOME")
        if home:
            candidates.append(str(Path(home) / "bin" / executable))
        candidates.append(str(Path.home() / ".droidpath" / "bin" / executable))
        for candidate in candidates:
            if os.path.sep in candidate or (os.path.altsep and os.path.altsep in candidate):
                if Path(candidate).is_file():
                    return candidate
            elif shutil.which(candidate):
                return candidate
        raise DroidPathConfigurationError(
            "droidpath-mcp binary not found. `pip install droidpath` does not contain it. "
            "Run `npx -y droidpath quickstart` (needs Node.js 18+) to download and check it, or "
            "get it from https://github.com/V0val0x/DroidPath/releases and set "
            "DROIDPATH_MCP_BIN=/path/to/droidpath-mcp."
        )

    @staticmethod
    def _resolve_explicit_binary(binary: str) -> str:
        if os.path.sep in binary or (os.path.altsep and os.path.altsep in binary):
            if Path(binary).is_file():
                return binary
            raise DroidPathConfigurationError(f"droidpath-mcp binary not found at {binary!r}")
        found = shutil.which(binary)
        if found:
            return found
        raise DroidPathConfigurationError(
            f"droidpath-mcp binary {binary!r} is not on PATH; pass an absolute path instead"
        )

    def _initialize(self) -> None:
        try:
            result = self.request(
                "initialize",
                {
                    "protocolVersion": "2025-03-26",
                    "capabilities": {},
                    "clientInfo": {"name": "droidpath-python-sdk", "version": "2.4.0"},
                },
                timeout=self._start_timeout,
            )
        except DroidPathRpcError as exc:
            if exc.code == -32601:
                return
            raise
        if isinstance(result, dict):
            server_info = result.get("serverInfo")
            capabilities = result.get("capabilities")
            self._server_info = ServerInfo(
                name=str(server_info.get("name", "droidpath-mcp"))
                if isinstance(server_info, dict)
                else "droidpath-mcp",
                version=str(server_info.get("version", "unknown"))
                if isinstance(server_info, dict)
                else "unknown",
                protocol_version=str(result.get("protocolVersion", "unknown")),
                capabilities=capabilities if isinstance(capabilities, dict) else {},
            )
        with contextlib.suppress(DroidPathConnectionError):
            self._notify("notifications/initialized", {})

    def _notify(self, method: str, params: Mapping[str, Any]) -> None:
        self._write({"jsonrpc": "2.0", "method": method, "params": dict(params)})

    def _write(self, payload: Mapping[str, Any]) -> None:
        proc = self._proc
        if proc is None or proc.stdin is None:
            raise DroidPathConnectionError("droidpath-mcp stdin is unavailable")
        line = _jsonrpc_line(payload)
        if len(line) > _MAX_RPC_LINE_BYTES:
            raise DroidPathProtocolError("request exceeds the 16 MiB JSON-RPC line limit")
        with self._write_lock:
            try:
                proc.stdin.write(line)
                proc.stdin.flush()
            except (BrokenPipeError, OSError) as exc:
                raise DroidPathConnectionError(
                    f"failed to write to droidpath-mcp: {exc}" + self._stderr_hint()
                ) from exc

    def _read_stdout_loop(self) -> None:
        proc = self._proc
        if proc is None or proc.stdout is None:
            return
        stdout = proc.stdout
        while not self._closed.is_set():
            try:
                line = stdout.readline(_MAX_RPC_LINE_BYTES)
            except (OSError, ValueError):
                break
            if not line:
                break
            if len(line) >= _MAX_RPC_LINE_BYTES and not line.endswith(b"\n"):
                self._drain_line(stdout)
                with self._pending_lock:
                    self._protocol_warnings.append("dropped an over-sized JSON-RPC line")
                continue
            stripped = line.strip()
            if not stripped:
                continue
            try:
                message = json.loads(stripped.decode("utf-8"))
            except (UnicodeDecodeError, ValueError) as exc:
                with self._pending_lock:
                    self._protocol_warnings.append(f"malformed JSON-RPC line: {exc}")
                continue
            if not isinstance(message, dict):
                with self._pending_lock:
                    self._protocol_warnings.append("ignored non-object JSON-RPC message")
                continue
            message_id = message.get("id")
            if not isinstance(message_id, int):
                continue
            with self._pending_lock:
                future = self._pending.pop(message_id, None)
            if future is not None and not future.done():
                future.set_result(message)

        reason = "droidpath-mcp closed stdout"
        exit_code = proc.poll()
        if exit_code is not None:
            reason += f" (exit code {exit_code})"
        with self._state_lock:
            if self._proc is proc:
                self._started = False
        self._fail_pending(DroidPathConnectionError(reason + self._stderr_hint()))

    @staticmethod
    def _drain_line(stdout: Any) -> None:
        while True:
            chunk = stdout.readline(_MAX_RPC_LINE_BYTES)
            if not chunk or chunk.endswith(b"\n"):
                return

    def _read_stderr_loop(self) -> None:
        proc = self._proc
        if proc is None or proc.stderr is None:
            return
        for raw in iter(proc.stderr.readline, b""):
            try:
                text = raw.decode("utf-8", errors="replace").rstrip()
            except Exception:  # pragma: no cover - decode is already forgiving
                continue
            if not text:
                continue
            with self._pending_lock:
                self._stderr_tail.append(text)

    def _fail_pending(self, error: Exception) -> None:
        with self._pending_lock:
            pending = list(self._pending.values())
            self._pending.clear()
        for future in pending:
            if not future.done():
                future.set_exception(error)

    def _stderr_hint(self) -> str:
        with self._pending_lock:
            tail = list(self._stderr_tail)[-5:]
        if not tail:
            return ""
        return "; stderr: " + " | ".join(tail)


def make_client(**kwargs: Any) -> DroidPathClient:
    """Small factory used by examples and tests."""
    client = DroidPathClient(**kwargs)
    atexit.register(client.close)
    return client
