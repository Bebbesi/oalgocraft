#!/usr/bin/env python3
"""Deterministic, idempotent metadata patcher for EnderIO-Suite-26.4.jar.

Fixes FML dependency loading error when FTB Ultimine 26.4.0.6 is installed:
  EnderIO-Suite-26.4.jar's META-INF/neoforge.mods.toml retains a stale optional
  dependency constraint `versionRange = "[26.1, 26.2)"` for `ftbultimine`, even
  though `com.enderio.enderio.compat.ftb_ultimine.FTBUltimineCompat.init` is a no-op.

This patch widens that optional dependency range to `"[26.1, 27)"`.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
import tempfile
import zipfile
from pathlib import Path

MODS_TOML = "META-INF/neoforge.mods.toml"
OLD_PATTERN = re.compile(
    r'(\[\[dependencies\.enderio\]\]\r?\nmodId\s*=\s*"ftbultimine"\r?\n'
    r'type\s*=\s*"optional"\r?\nversionRange\s*=\s*")\[26\.1,\s*26\.2\)(")'
)
NEW_PATTERN = re.compile(
    r'\[\[dependencies\.enderio\]\]\r?\nmodId\s*=\s*"ftbultimine"\r?\n'
    r'type\s*=\s*"optional"\r?\nversionRange\s*=\s*"\[26\.1,\s*27\)"'
)


def inspect_jar(jar_path: Path) -> str:
    with zipfile.ZipFile(jar_path, "r") as z:
        if MODS_TOML not in z.namelist():
            raise RuntimeError(f"{jar_path}: missing {MODS_TOML}")
        toml = z.read(MODS_TOML).decode("utf-8")
    if NEW_PATTERN.search(toml):
        return "patched"
    if OLD_PATTERN.search(toml):
        return "unpatched"
    raise RuntimeError(f"{jar_path}: unexpected ftbultimine dependency block in {MODS_TOML}")


def patch_jar(jar_path: Path) -> bool:
    state = inspect_jar(jar_path)
    if state == "patched":
        return False

    fd, tmp_name = tempfile.mkstemp(prefix=".eio_ultimine_", suffix=".jar", dir=str(jar_path.parent))
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        replaced = 0
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for info in zin.infolist():
                data = zin.read(info.filename)
                if info.filename == MODS_TOML:
                    text = data.decode("utf-8")
                    new_text, count = OLD_PATTERN.subn(r"\1[26.1, 27)\2", text)
                    if count != 1:
                        raise RuntimeError(f"{jar_path}: expected 1 replacement in {MODS_TOML}, got {count}")
                    replaced = count
                    data = new_text.encode("utf-8")
                zout.writestr(info, data)
        if replaced != 1:
            raise RuntimeError(f"{jar_path}: replacement did not run")
        with zipfile.ZipFile(tmp_path, "r") as zchk:
            bad = zchk.testzip()
            if bad is not None:
                raise RuntimeError(f"{jar_path}: corrupt zip entry after patch: {bad}")
        os.replace(tmp_path, jar_path)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink()
        raise
    return True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Widen EnderIO optional ftbultimine versionRange to [26.1, 27)")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Exit 0 iff all jars are already patched")
    mode.add_argument("--apply", action="store_true", help="Patch jars in place idempotently")
    parser.add_argument("jars", nargs="+", type=Path, help="Path(s) to EnderIO-Suite-26.4.jar")
    args = parser.parse_args(argv)

    if args.check:
        ok = True
        for jar in args.jars:
            state = inspect_jar(jar)
            print(f"[{'OK' if state == 'patched' else 'NEEDS_PATCH'}] {jar}")
            if state != "patched":
                ok = False
        return 0 if ok else 1

    for jar in args.jars:
        changed = patch_jar(jar)
        assert inspect_jar(jar) == "patched"
        print(f"[{'PATCHED' if changed else 'ALREADY_PATCHED'}] {jar}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
