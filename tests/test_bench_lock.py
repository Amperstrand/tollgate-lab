"""BenchLock: the cross-project flock must not lock users out of itself.

2026-12-20: /tmp/amperstrand-bench.lock had been created by a root session
with mode 0644 — the library asks 0o666 and the umask wins at creation — and
every other user got PermissionError on the O_RDWR open, i.e. no lock at
all. These tests pin both halves of the fix: a file created here is world-
writable whatever the umask, and a file this user cannot write is still
locked (flock(2) grants LOCK_EX on a read-only descriptor).
"""

from __future__ import annotations

import os
import stat
import uuid
from pathlib import Path

import pytest

from tollgate_lab.hardware.bench_lock import (
    BenchLockHeldError,
    acquire_bench_lock,
    read_bench_lock,
)


def _name() -> str:
    return f"tollgate-lab-test-{uuid.uuid4().hex[:12]}"


def _path(name: str) -> Path:
    return Path(f"/tmp/{name}.lock")


def test_a_lock_file_created_here_is_writable_by_everyone_whatever_the_umask():
    name = _name()
    old_umask = os.umask(0o077)
    try:
        lock = acquire_bench_lock(name)
    finally:
        os.umask(old_umask)
    try:
        mode = stat.S_IMODE(_path(name).stat().st_mode)
        assert mode == 0o666, oct(mode)
        assert lock.holder["pid"] == str(os.getpid())
    finally:
        lock.release()
        _path(name).unlink()


def test_a_lock_file_this_user_cannot_write_is_still_locked():
    name = _name()
    path = _path(name)
    path.write_text("session: someone-else\npid: 1\n")
    path.chmod(0o444)
    try:
        lock = acquire_bench_lock(name)
        try:
            # The exclusion is the flock; the holder note is whoever wrote it.
            assert lock.holder == {}
            assert read_bench_lock(path)["session"] == "someone-else"
            with pytest.raises(BenchLockHeldError):
                acquire_bench_lock(name)
        finally:
            lock.release()
        # And released: a second take succeeds.
        acquire_bench_lock(name).release()
    finally:
        path.chmod(0o644)
        path.unlink()


def test_the_holder_is_named_for_a_waiter(tmp_path: Path):
    name = _name()
    held = acquire_bench_lock(name, project="the-first", cwd=str(tmp_path))
    try:
        with pytest.raises(BenchLockHeldError) as refused:
            acquire_bench_lock(name, timeout_s=0.2, project="the-second")
        assert "the-first" in str(refused.value)
        assert refused.value.holder["pid"] == str(os.getpid())
    finally:
        held.release()
        _path(name).unlink()
