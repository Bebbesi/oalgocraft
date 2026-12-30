#!/usr/bin/env python3
"""Global boot lock shared by full-pack Minecraft runners (boot_lock.py, mc_server_test.py, etc.).

Run any heavy full-pack command (e.g. a full-pack client smoke test) while holding the global boot lock:
   python scripts/boot_lock.py --owner branding -- gradlew.bat runClient
"""
from __future__ import annotations

import atexit
import contextlib
import ctypes
import json
import os
import re
import subprocess
import sys
import time
from typing import Iterator

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOCK = os.path.join(ROOT, "_build", "mcboot.lock")
DEFAULT_STALE_S = 1500.0
DEFAULT_POLL_S = 15.0

_LEGACY_PID_RE = re.compile(r"\bpid=(\d+)\b")


def pid_alive(pid: int | None) -> bool:
    """Return True if pid appears to be a live process (conservative on permission errors)."""
    if not pid or pid <= 0:
        return False
    if os.name == "nt":
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        STILL_ACTIVE = 259
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
        if not handle:
            return ctypes.get_last_error() == 5  # ERROR_ACCESS_DENIED => alive
        try:
            exit_code = ctypes.c_ulong()
            if not kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
                return True
            return exit_code.value == STILL_ACTIVE
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(int(pid), 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False


def parse_lock_holder(raw: str) -> tuple[str, int | None]:
    """Parse JSON or legacy 'owner pid=123 t=...' lock contents."""
    text = raw.strip()
    if text.startswith("{"):
        try:
            data = json.loads(text)
            if isinstance(data, dict):
                pid_val = data.get("pid")
                pid = pid_val if isinstance(pid_val, int) and not isinstance(pid_val, bool) else None
                return str(data.get("owner") or "unknown"), pid
        except ValueError:
            pass
    m = _LEGACY_PID_RE.search(text)
    return text or "unknown", int(m.group(1)) if m else None


def _try_break_stale_lock(lock_path: str) -> None:
    """Atomically move a stale lock aside before unlinking so two waiters never delete a fresh lock."""
    stale_path = f"{lock_path}.stale.{os.getpid()}.{time.monotonic_ns()}"
    try:
        os.replace(lock_path, stale_path)
    except OSError:
        return
    try:
        os.remove(stale_path)
    except OSError:
        pass


@contextlib.contextmanager
def boot_lock(
    owner: str = "anon",
    lock_path: str | os.PathLike[str] = LOCK,
    stale_s: float = DEFAULT_STALE_S,
    poll_s: float = DEFAULT_POLL_S,
) -> Iterator[str]:
    """Acquire the exclusive full-pack boot lock, refusing to steal locks owned by live PIDs."""
    lock = os.fspath(lock_path)
    os.makedirs(os.path.dirname(os.path.abspath(lock)), exist_ok=True)
    token = json.dumps(
        {"owner": owner, "pid": os.getpid(), "started_at": time.time()},
        separators=(",", ":"),
    )
    while True:
        try:
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            try:
                os.write(fd, token.encode("utf-8"))
            finally:
                os.close(fd)
            break
        except FileExistsError:
            try:
                age = time.time() - os.path.getmtime(lock)
                with open(lock, encoding="utf-8", errors="replace") as fh:
                    holder_raw = fh.read()
                _holder_owner, holder_pid = parse_lock_holder(holder_raw)
                if age > stale_s and not pid_alive(holder_pid):
                    _try_break_stale_lock(lock)
                    continue
                if holder_pid is not None and not pid_alive(holder_pid) and age > 5.0:
                    _try_break_stale_lock(lock)
                    continue
                print(f"[lock] waiting, held by: {holder_raw.strip()} ({age:.0f}s)", flush=True)
            except FileNotFoundError:
                continue
            time.sleep(poll_s)

    released = False

    def _release() -> None:
        nonlocal released
        if released:
            return
        released = True
        try:
            with open(lock, encoding="utf-8", errors="replace") as fh:
                matches = fh.read() == token
            if matches:
                os.remove(lock)
        except OSError:
            pass

    atexit.register(_release)
    try:
        yield token
    finally:
        atexit.unregister(_release)
        _release()


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    owner = "anon"
    if args[:1] == ["--owner"]:
        if len(args) < 2:
            sys.exit("usage: python scripts/boot_lock.py [--owner NAME] [--] <command> [args...]")
        owner, args = args[1], args[2:]
    if args[:1] == ["--"]:
        args = args[1:]
    if not args:
        sys.exit("usage: python scripts/boot_lock.py [--owner NAME] [--] <command> [args...]")
    with boot_lock(owner):
        return subprocess.call(args, shell=(os.name == "nt"))


if __name__ == "__main__":
    raise SystemExit(main())
