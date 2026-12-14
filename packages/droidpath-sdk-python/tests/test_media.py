"""push_media / cleanup_media against a fake adb and a fake device file system."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Iterator

import pytest

from droidpath import (
    DroidPathConfigurationError,
    MediaError,
    PushedMedia,
    cleanup_media,
    push_media,
)

FAKE_ADB = r'''#!/usr/bin/env python3
"""Tiny adb double: logs argv and emulates a device file system below FAKE_DEVICE_ROOT."""
import os
import shutil
import sys
from pathlib import Path

args = sys.argv[1:]
log_path = os.environ.get("FAKE_ADB_LOG")
if log_path:
    with open(log_path, "a", encoding="utf-8") as handle:
        handle.write(__import__("json").dumps(args) + "\n")

root = Path(os.environ["FAKE_DEVICE_ROOT"])


def device_path(remote):
    if not remote.startswith("/"):
        raise SystemExit("not an absolute remote path: " + remote)
    return root / remote.lstrip("/")


if "-s" in args:
    index = args.index("-s")
    rest = args[index + 2:]
else:
    rest = args

if not rest:
    print("Android Debug Bridge version 1.0.41")
    raise SystemExit(0)

cmd = rest[0]
if cmd == "push":
    local, remote = rest[1], rest[2]
    target = device_path(remote)
    target.parent.mkdir(parents=True, exist_ok=True)
    if os.environ.get("FAKE_ADB_FAIL_PUSH") == "1":
        target.write_bytes(b"half")
        print("adb: error: failed to copy", file=sys.stderr)
        raise SystemExit(1)
    shutil.copyfile(local, target)
    print("1 file pushed")
    raise SystemExit(0)

if cmd == "shell":
    shell = rest[1:]
    if not shell:
        raise SystemExit(0)
    head = shell[0]
    if head == "mkdir":
        for remote in shell[2:]:
            device_path(remote).mkdir(parents=True, exist_ok=True)
        raise SystemExit(0)
    if head == "mv":
        os.replace(device_path(shell[1]), device_path(shell[2]))
        raise SystemExit(0)
    if head == "rm":
        for remote in shell[2:]:
            try:
                device_path(remote).unlink()
            except FileNotFoundError:
                pass
        raise SystemExit(0)
    if head == "content":
        if "query" in shell:
            name = ""
            if "--where" in shell:
                where = shell[shell.index("--where") + 1]
                if "_display_name='" in where:
                    name = where.split("_display_name='", 1)[1].rsplit("'", 1)[0]
            if name and os.environ.get("FAKE_ADB_INDEXED") == "1":
                print("Row: 0 _display_name=" + name)
            raise SystemExit(0)
        print("Scan completed")
        raise SystemExit(0)
    if head.startswith("if "):
        remote = head.split("-e ", 1)[1].split()[0]
        print("yes" if device_path(remote).exists() else "no")
        raise SystemExit(0)
    if head == "am":
        print("Broadcasting: Intent")
        raise SystemExit(0)
    raise SystemExit(0)

raise SystemExit(0)
'''


@pytest.fixture()
def device(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[SimpleNamespace]:
    root = tmp_path / "device"
    (root / "sdcard").mkdir(parents=True)
    script = tmp_path / "fake_adb.py"
    script.write_text(FAKE_ADB, encoding="utf-8")
    log = tmp_path / "adb.log"
    adb = tmp_path / ("adb.cmd" if sys.platform == "win32" else "adb")
    if sys.platform == "win32":
        adb.write_text(f'@"{sys.executable}" "{script}" %*\r\n', encoding="utf-8")
    else:
        adb.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{script}" "$@"\n', encoding="utf-8")
        adb.chmod(0o755)
    monkeypatch.setenv("FAKE_DEVICE_ROOT", str(root))
    monkeypatch.setenv("FAKE_ADB_LOG", str(log))
    monkeypatch.delenv("FAKE_ADB_INDEXED", raising=False)
    monkeypatch.delenv("FAKE_ADB_FAIL_PUSH", raising=False)
    yield SimpleNamespace(root=root, adb=adb, log=log)


def _local(tmp_path: Path, name: str = "clip.mp4", data: bytes = b"media-bytes") -> Path:
    path = tmp_path / name
    path.write_bytes(data)
    return path


def _logged(device: SimpleNamespace) -> list[list[str]]:
    if not device.log.exists():
        return []
    return [json.loads(line) for line in device.log.read_text(encoding="utf-8").splitlines()]


def test_push_video_and_image_go_to_their_droidpath_folders(
    device: SimpleNamespace, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FAKE_ADB_INDEXED", "1")

    video = _local(tmp_path, "clip.mp4", b"video")
    pushed = push_media(video, adb=str(device.adb), remote_name="clip.mp4")
    assert pushed.remote_path == "/sdcard/Movies/DroidPath/clip.mp4"
    assert pushed.indexed is True
    assert pushed.size_bytes == 5
    assert (device.root / "sdcard/Movies/DroidPath/clip.mp4").read_bytes() == b"video"

    image = _local(tmp_path, "shot.png", b"image")
    pushed = push_media(image, adb=str(device.adb), remote_name="shot.png")
    assert pushed.remote_path == "/sdcard/Pictures/DroidPath/shot.png"
    assert (device.root / "sdcard/Pictures/DroidPath/shot.png").read_bytes() == b"image"


@pytest.mark.parametrize(
    "name",
    ["../escape.png", "sub/dir.png", "bad name.png", "evil;rm.png", ".hidden.png", "-dash.png"],
)
def test_unsafe_remote_names_are_refused(
    device: SimpleNamespace, tmp_path: Path, name: str
) -> None:
    with pytest.raises(MediaError):
        push_media(_local(tmp_path, "shot.png"), adb=str(device.adb), remote_name=name)
    assert not (device.root / "sdcard/Pictures/escape.png").exists()


def test_remote_name_must_keep_the_extension(device: SimpleNamespace, tmp_path: Path) -> None:
    with pytest.raises(MediaError, match="extension"):
        push_media(_local(tmp_path, "clip.mp4"), adb=str(device.adb), remote_name="clip.png")


def test_existing_device_file_is_not_overwritten(device: SimpleNamespace, tmp_path: Path) -> None:
    target = device.root / "sdcard/Pictures/DroidPath/taken.png"
    target.parent.mkdir(parents=True)
    target.write_bytes(b"keep")
    with pytest.raises(MediaError, match="already exists"):
        push_media(_local(tmp_path, "shot.png"), adb=str(device.adb), remote_name="taken.png")
    assert target.read_bytes() == b"keep"
    assert not any(command[:1] == ["push"] for command in _logged(device))


def test_failed_push_removes_the_part_file_and_raises(
    device: SimpleNamespace, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FAKE_ADB_FAIL_PUSH", "1")
    with pytest.raises(MediaError, match="push failed"):
        push_media(_local(tmp_path, "shot.png"), adb=str(device.adb), remote_name="broken.png")
    folder = device.root / "sdcard/Pictures/DroidPath"
    assert not (folder / ".broken.png.part").exists()
    assert not (folder / "broken.png").exists()
    assert any(".broken.png.part" in part for command in _logged(device) for part in command)


def test_index_timeout_returns_not_indexed(device: SimpleNamespace, tmp_path: Path) -> None:
    pushed = push_media(
        _local(tmp_path, "shot.png"),
        adb=str(device.adb),
        remote_name="slow.png",
        index_timeout=0,
    )
    assert pushed.indexed is False
    assert (device.root / "sdcard/Pictures/DroidPath/slow.png").exists()


@pytest.mark.parametrize(
    "remote",
    [
        "/sdcard/Download/clip.mp4",
        "/sdcard/Movies/DroidPath/../secret.mp4",
        "/sdcard/Movies/DroidPath/sub/clip.mp4",
        "/sdcard/Movies/DroidPath/bad name.mp4",
    ],
)
def test_cleanup_refuses_paths_outside_the_droidpath_folders(
    device: SimpleNamespace, remote: str
) -> None:
    with pytest.raises(MediaError):
        cleanup_media(remote, adb=str(device.adb))


def test_cleanup_removes_only_the_pushed_file_and_reports_when_it_is_gone(
    device: SimpleNamespace,
) -> None:
    keep = device.root / "sdcard/Download/keep.mp4"
    keep.parent.mkdir(parents=True)
    keep.write_bytes(b"keep")
    target = device.root / "sdcard/Movies/DroidPath/clip.mp4"
    target.parent.mkdir(parents=True)
    target.write_bytes(b"clip")

    assert cleanup_media("/sdcard/Movies/DroidPath/clip.mp4", adb=str(device.adb)) is True
    assert not target.exists()
    assert keep.read_bytes() == b"keep"
    assert cleanup_media("/sdcard/Movies/DroidPath/clip.mp4", adb=str(device.adb)) is False
    assert keep.exists()


def test_cleanup_uses_the_serial_stored_on_pushed_media(device: SimpleNamespace) -> None:
    target = device.root / "sdcard/Pictures/DroidPath/shot.png"
    target.parent.mkdir(parents=True)
    target.write_bytes(b"shot")
    pushed = PushedMedia(
        remote_path="/sdcard/Pictures/DroidPath/shot.png",
        size_bytes=4,
        indexed=True,
        serial="SER123",
    )
    assert cleanup_media(pushed, adb=str(device.adb)) is True
    assert all(command[:2] == ["-s", "SER123"] for command in _logged(device))


def test_missing_adb_is_a_configuration_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    empty = tmp_path / "empty-bin"
    empty.mkdir()
    monkeypatch.setenv("PATH", str(empty))
    monkeypatch.delenv("DROIDPATH_ADB_PATH", raising=False)
    with pytest.raises(DroidPathConfigurationError):
        push_media(_local(tmp_path, "shot.png"))


def test_invalid_serial_is_refused(device: SimpleNamespace, tmp_path: Path) -> None:
    with pytest.raises(MediaError, match="invalid device serial"):
        push_media(_local(tmp_path, "shot.png"), adb=str(device.adb), serial="bad serial!")
