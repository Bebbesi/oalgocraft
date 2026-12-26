#!/usr/bin/env python3
"""Test helper for a remote Windows test PC reached over SSH.

Processes started from an SSH session run outside the logged-on user's desktop, where Minecraft can't open an
OpenGL window and the window helpers can't see it. This runs a command in the interactive desktop session of the SSH
user through a one-shot scheduled task ("run only when the user is logged on"), then deletes the task.

  python scripts/itask.py run NAME -- COMMAND...     start it and return (output: _build/itask/NAME.out)
  python scripts/itask.py wait NAME -- COMMAND...    start it, wait until it exits, print its output and exit code
  python scripts/itask.py clean                      delete every leftover OalgoCraftTest_* task

Tasks are named OalgoCraftTest_NAME and run in the project folder. A `run` task is deleted by `clean`.
"""
import datetime
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
D = os.path.join(ROOT, "_build", "itask")
PREFIX = "OalgoCraftTest_"


def schtasks(*args):
    return subprocess.run(["schtasks", *args], capture_output=True, text=True, errors="replace")


def start(name, cmd):
    os.makedirs(D, exist_ok=True)
    out, rc = os.path.join(D, name + ".out"), os.path.join(D, name + ".rc")
    for f in (out, rc):
        if os.path.exists(f):
            os.remove(f)
    bat = os.path.join(D, name + ".cmd")
    line = subprocess.list2cmdline(cmd)
    with open(bat, "w", encoding="utf-8") as fh:
        # the task deletes itself when the command ends, so a leftover `run` task can never fire again
        fh.write(f'@echo off\r\ncd /d "{ROOT}"\r\n{line} > "{out}" 2>&1\r\necho %errorlevel% > "{rc}"\r\n'
                 f'schtasks /delete /tn "{PREFIX + name}" /f >nul 2>&1\r\n')
    # schtasks needs a trigger; a one-time trigger already in the past never fires (the task is started with /run).
    # A fixed 23:59 used to fire at midnight and start every leftover test client again.
    now = datetime.datetime.now()
    past = (now - datetime.timedelta(minutes=2)).strftime("%H:%M")
    if past > now.strftime("%H:%M"):   # just after midnight: yesterday's time would be tonight
        past = "00:00"
    r = schtasks("/create", "/tn", PREFIX + name, "/tr", f'cmd /c "{bat}"', "/sc", "once", "/st", past,
                 "/it", "/f")
    if r.returncode:
        sys.exit("schtasks /create failed: " + r.stdout + r.stderr)
    r = schtasks("/run", "/tn", PREFIX + name)
    if r.returncode:
        sys.exit("schtasks /run failed: " + r.stdout + r.stderr)
    return out, rc


def main():
    a = sys.argv[1:]
    if not a:
        sys.exit(__doc__)
    if a[0] == "clean":
        r = schtasks("/query", "/fo", "csv", "/nh")
        for row in r.stdout.splitlines():
            tn = row.split(",")[0].strip('"').lstrip("\\")
            if tn.startswith(PREFIX):
                print("deleted", tn, schtasks("/delete", "/tn", tn, "/f").returncode == 0)
        return 0
    mode, name, cmd = a[0], a[1], a[a.index("--") + 1:]
    out, rc = start(name, cmd)
    if mode == "run":
        print("started", PREFIX + name, "->", out)
        return 0
    while not os.path.exists(rc):
        time.sleep(1)
    time.sleep(0.5)
    schtasks("/delete", "/tn", PREFIX + name, "/f")
    with open(out, encoding="utf-8", errors="replace") as fh:
        print(fh.read(), end="")
    with open(rc, encoding="utf-8", errors="replace") as fh:
        return int(fh.read().strip() or 1)


if __name__ == "__main__":
    sys.exit(main())
