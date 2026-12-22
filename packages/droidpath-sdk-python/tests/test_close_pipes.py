"""DroidPathClient.close() pipe handling with a fake process."""

from __future__ import annotations

from typing import Optional

from droidpath import DroidPathClient


class FakePipe:
    def __init__(self) -> None:
        self.closed = False

    def close(self) -> None:
        self.closed = True


class FakeProc:
    def __init__(self) -> None:
        self.stdin = FakePipe()
        self.stdout = FakePipe()
        self.stderr = FakePipe()

    def wait(self, timeout: Optional[float] = None) -> int:
        return 0

    def terminate(self) -> None:
        pass

    def kill(self) -> None:
        pass


class FakeThread:
    def __init__(self, alive: bool) -> None:
        self.alive = alive

    def is_alive(self) -> bool:
        return self.alive

    def join(self, timeout: Optional[float] = None) -> None:
        pass  # a stuck reader stays alive after join


def make_client(proc: FakeProc, reader: FakeThread, stderr_reader: FakeThread) -> DroidPathClient:
    client = DroidPathClient(auto_start=False)
    client._proc = proc  # type: ignore[assignment]
    client._started = True
    client._reader = reader  # type: ignore[assignment]
    client._stderr_reader = stderr_reader  # type: ignore[assignment]
    return client


def test_close_closes_pipes_after_readers_stopped() -> None:
    proc = FakeProc()
    make_client(proc, FakeThread(False), FakeThread(False)).close()
    assert proc.stdin.closed
    assert proc.stdout.closed
    assert proc.stderr.closed


def test_close_leaves_pipe_of_live_reader_open() -> None:
    proc = FakeProc()
    make_client(proc, FakeThread(True), FakeThread(False)).close()
    assert not proc.stdout.closed
    assert proc.stderr.closed

    proc = FakeProc()
    make_client(proc, FakeThread(False), FakeThread(True)).close()
    assert proc.stdout.closed
    assert not proc.stderr.closed
