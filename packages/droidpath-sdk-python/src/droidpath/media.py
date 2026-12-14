"""Put local media files on a device and take them away again.

``push_media`` copies a file over adb and asks MediaStore to index it, so that
gallery pickers show it at once. ``cleanup_media`` removes it afterwards. Both
only ever touch the ``DroidPath`` folders below.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import time
import uuid
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import List, Optional, Union

from .errors import DroidPathConfigurationError, DroidPathError

VIDEO_DIR = "/sdcard/Movies/DroidPath"
IMAGE_DIR = "/sdcard/Pictures/DroidPath"
_VIDEO_SUFFIXES = frozenset({".mp4", ".m4v", ".mov", ".webm", ".mkv", ".3gp"})
_IMAGE_SUFFIXES = frozenset({".jpg", ".jpeg", ".png", ".webp", ".gif", ".heic"})
# adb joins shell arguments and the device's sh parses them again, so remote
# paths are limited to characters that mean nothing to a shell.
_SAFE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,120}")
_SERIAL = re.compile(r"[A-Za-z0-9._:\-]{1,128}")


class MediaError(DroidPathError):
    """A media file could not be pushed, indexed or removed."""


@dataclass(frozen=True)
class PushedMedia:
    """A file on the device that :func:`cleanup_media` can remove."""

    remote_path: str
    size_bytes: int
    indexed: bool
    serial: Optional[str] = None


def push_media(
    local_path: Union[str, Path],
    *,
    serial: Optional[str] = None,
    remote_name: Optional[str] = None,
    adb: Optional[str] = None,
    index_timeout: float = 10.0,
    timeout: float = 300.0,
) -> PushedMedia:
    """Copy an image or video to the device and wait until MediaStore lists it.

    An existing file of the same name is never overwritten. If indexing does not
    finish within ``index_timeout`` seconds the file stays on the device and
    ``indexed`` is False.
    """
    source = Path(local_path)
    if not source.is_file():
        raise MediaError(f"{source} is not a file")
    size = source.stat().st_size
    if size == 0:
        raise MediaError(f"{source} is empty")
    suffix = source.suffix.lower()
    if suffix in _VIDEO_SUFFIXES:
        directory = VIDEO_DIR
    elif suffix in _IMAGE_SUFFIXES:
        directory = IMAGE_DIR
    else:
        raise MediaError(f"unsupported media type {suffix or '(none)'}")
    name = remote_name if remote_name is not None else _default_name(source, suffix)
    if PurePosixPath(name).suffix.lower() != suffix:
        raise MediaError(f"remote_name must keep the {suffix} extension")
    remote = _checked_remote_path(f"{directory}/{name}")

    device = _Adb(adb, serial)
    device.shell("mkdir", "-p", directory)
    if device.exists(remote):
        raise MediaError(f"{remote} already exists on the device")
    # Pushed under a temporary name first: a gallery must never see half a file.
    partial = f"{directory}/.{name}.part"
    try:
        device.run("push", str(source.resolve()), partial, timeout=timeout)
        device.shell("mv", partial, remote)
    except DroidPathError:
        device.try_shell("rm", "-f", partial)
        raise
    return PushedMedia(
        remote_path=remote,
        size_bytes=size,
        indexed=_index(device, remote, index_timeout),
        serial=serial,
    )


def cleanup_media(
    media: Union[PushedMedia, str],
    *,
    serial: Optional[str] = None,
    adb: Optional[str] = None,
) -> bool:
    """Delete a pushed file and its MediaStore entry. Returns False if it was gone.

    Paths outside the two ``DroidPath`` media folders are refused.
    """
    if isinstance(media, PushedMedia):
        remote = _checked_remote_path(media.remote_path)
        serial = serial or media.serial
    else:
        remote = _checked_remote_path(media)
    device = _Adb(adb, serial)
    existed = device.exists(remote)
    if existed:
        device.shell("rm", "-f", remote)
        if device.exists(remote):
            raise MediaError(f"could not delete {remote}")
    # Rescanning a missing path makes MediaStore drop its row.
    _scan(device, remote)
    return existed


def _default_name(source: Path, suffix: str) -> str:
    stem = re.sub(r"[^A-Za-z0-9_-]+", "_", source.stem).strip("_-")[:60] or "media"
    return f"{stem}_{uuid.uuid4().hex[:8]}{suffix}"


def _checked_remote_path(path: str) -> str:
    pure = PurePosixPath(path)
    if str(pure.parent) not in (VIDEO_DIR, IMAGE_DIR) or not _SAFE_NAME.fullmatch(pure.name):
        raise MediaError(f"{path!r} is not a plain file name inside {VIDEO_DIR} or {IMAGE_DIR}")
    return str(pure)


def _index(device: _Adb, remote: str, timeout: float) -> bool:
    _scan(device, remote)
    deadline = time.monotonic() + timeout
    while True:
        if _is_indexed(device, remote):
            return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.5)


def _scan(device: _Adb, remote: str) -> None:
    # `scan_file` needs Android 10 or later; the broadcast covers older versions.
    if not device.try_shell(
        "content", "call", "--uri", "content://media", "--method", "scan_file", "--arg", remote
    ):
        device.try_shell(
            "am",
            "broadcast",
            "-a",
            "android.intent.action.MEDIA_SCANNER_SCAN_FILE",
            "-d",
            f"file://{remote}",
        )


def _is_indexed(device: _Adb, remote: str) -> bool:
    name = PurePosixPath(remote).name
    try:
        out = device.shell(
            "content",
            "query",
            "--uri",
            "content://media/external/file",
            "--projection",
            "_display_name",
            "--where",
            f"\"_display_name='{name}'\"",
        )
    except DroidPathError:
        return False
    return f"_display_name={name}" in out


class _Adb:
    """The few adb calls this module needs."""

    def __init__(self, binary: Optional[str], serial: Optional[str]) -> None:
        if serial is not None and not _SERIAL.fullmatch(serial):
            raise MediaError(f"invalid device serial {serial!r}")
        found = binary or os.environ.get("DROIDPATH_ADB_PATH") or shutil.which("adb")
        if not found:
            raise DroidPathConfigurationError(
                "adb was not found; install Android platform-tools or set DROIDPATH_ADB_PATH"
            )
        self._prefix: List[str] = [found, *(["-s", serial] if serial else [])]

    def run(self, *args: str, timeout: float = 30.0) -> str:
        try:
            done = subprocess.run(
                [*self._prefix, *args],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                check=False,
            )
        except subprocess.TimeoutExpired as error:
            raise MediaError(f"adb {args[0]} timed out after {timeout:.0f}s") from error
        except OSError as error:
            raise MediaError(f"could not run adb: {error}") from error
        if done.returncode != 0:
            detail = (done.stderr or done.stdout).strip()
            raise MediaError(f"adb {args[0]} failed: {detail}")
        return done.stdout

    def shell(self, *args: str) -> str:
        return self.run("shell", *args)

    def try_shell(self, *args: str) -> bool:
        """True on success. `content` reports some errors with exit code 0."""
        try:
            return "Error" not in self.shell(*args)
        except MediaError:
            return False

    def exists(self, remote: str) -> bool:
        # An explicit answer on both branches: a lost device must raise, not
        # look like a missing file.
        out = self.shell(f"if [ -e {remote} ]; then echo yes; else echo no; fi").strip()
        if out not in ("yes", "no"):
            raise MediaError(f"unexpected answer while checking {remote}: {out!r}")
        return out == "yes"
