#!/usr/bin/env python3
"""Deterministic patcher for Create-Suite createlazytick.mixins.json (#3066 Track E).

Fixes startup Mixin WARN on both server & client:
  [main/WARN] [mixin/]: Error loading class: com/yision/phantom/logistics/courier/AirCourierBeltHooks
  (java.lang.ClassNotFoundException: com.yision.phantom.logistics.courier.AirCourierBeltHooks)

Root cause:
- `createlazytick.mixins.json` inside `Create-Suite-26.4.jar` unconditionally lists optional compat mixin
  `compat.createphantom.AirCourierBeltHooksInvoker` without a MixinConfigPlugin guard, even when
  `createphantom` is not installed.

Fix:
- Deterministically removes `"compat.createphantom.AirCourierBeltHooksInvoker"` from
  `createlazytick.mixins.json` while preserving all other entries and `ZIP_STORED` on JiJ entries.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import zipfile
from pathlib import Path

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v5\Create-Suite-26.4.jar")
TARGET_ENTRY = "createlazytick.mixins.json"
REMOVE_MIXIN = "compat.createphantom.AirCourierBeltHooksInvoker"
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)


def rewrite_jar(jar_path: Path, entry_name: str, new_bytes: bytes) -> None:
    tmp_path = jar_path.with_suffix(jar_path.suffix + ".tmp")
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for info in zin.infolist():
                if info.filename == entry_name:
                    ni = zipfile.ZipInfo(info.filename, date_time=FIXED_ZIP_TIME)
                    ni.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(ni, new_bytes)
                else:
                    zout.writestr(info, zin.read(info.filename))
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    mx = ap.add_mutually_exclusive_group(required=True)
    mx.add_argument("--check", action="store_true")
    mx.add_argument("--apply", action="store_true")
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    args = ap.parse_args()

    if not args.jar.is_file():
        print(f"ERROR: missing jar {args.jar}", file=sys.stderr)
        return 2

    with zipfile.ZipFile(args.jar, "r") as z:
        if TARGET_ENTRY not in z.namelist():
            print(f"ERROR: missing {TARGET_ENTRY}", file=sys.stderr)
            return 2
        raw = z.read(TARGET_ENTRY)

    data = json.loads(raw.decode("utf-8"))
    mixins = data.get("mixins")
    if not isinstance(mixins, list):
        print(f"ERROR: unexpected mixins structure in {TARGET_ENTRY}", file=sys.stderr)
        return 2

    present = REMOVE_MIXIN in mixins
    if args.check:
        if not present:
            print(f"ALREADY_PATCHED {TARGET_ENTRY} (removed {REMOVE_MIXIN})")
            return 0
        print(f"NEEDS_PATCH {TARGET_ENTRY} (contains {REMOVE_MIXIN})")
        return 1

    if not present:
        print(f"NOOP_ALREADY_PATCHED {TARGET_ENTRY}")
        return 0

    data["mixins"] = [m for m in mixins if m != REMOVE_MIXIN]
    new_bytes = (json.dumps(data, indent=2) + "\n").encode("utf-8")
    rewrite_jar(args.jar, TARGET_ENTRY, new_bytes)
    print(f"PATCHED {TARGET_ENTRY} (removed {REMOVE_MIXIN}) -> {args.jar}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
