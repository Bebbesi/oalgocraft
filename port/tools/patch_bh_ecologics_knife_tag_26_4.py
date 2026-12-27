#!/usr/bin/env python3
"""Deterministic, idempotent JSON patcher for Ecologics-NeoFab-26.4-2.8.1.jar.

Fixes un-namespaced block ID in `data/c/tags/block/mineable/knife.json`:
  {"id": "maple_pancakes", "required": false}
resolves to nonexistent `minecraft:maple_pancakes` instead of Ecologics' actual
block `ecologics:maple_pancakes`.

Usage:
  python port/tools/patch_bh_ecologics_knife_tag_26_4.py --check <jar_or_dir>
  python port/tools/patch_bh_ecologics_knife_tag_26_4.py --apply <jar_or_dir>
Exit codes: 0 ok/applied, 1 unpatched (--check), 2 error.
"""
from __future__ import annotations

import argparse
import json
import sys
import zipfile
from pathlib import Path

from jar_tools import atomic_replace, is_signature_entry, verify_zip_integrity

TARGET_JAR = "Ecologics-NeoFab-26.4-2.8.1.jar"
TARGET_ENTRY = "data/c/tags/block/mineable/knife.json"


def resolve_jar(arg: Path) -> Path | None:
    if arg.is_file():
        return arg
    if arg.is_dir():
        cand = arg / TARGET_JAR
        return cand if cand.is_file() else None
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = parser.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    parser.add_argument("target", type=Path)
    args = parser.parse_args()

    jar = resolve_jar(args.target)
    if jar is None:
        print(f"ERROR: target JAR not found: {args.target}", file=sys.stderr)
        return 2

    with zipfile.ZipFile(jar, "r") as zf:
        if TARGET_ENTRY not in zf.namelist():
            print(f"ERROR: missing {TARGET_ENTRY} in {jar}", file=sys.stderr)
            return 2
        data = json.loads(zf.read(TARGET_ENTRY).decode("utf-8"))

    vals = data.get("values")
    if not isinstance(vals, list):
        print(f"ERROR: invalid values in {TARGET_ENTRY}", file=sys.stderr)
        return 2

    changed = False
    found_fixed = False
    for i, v in enumerate(vals):
        if isinstance(v, dict) and v.get("id") == "maple_pancakes":
            v["id"] = "ecologics:maple_pancakes"
            changed = True
            found_fixed = True
        elif isinstance(v, dict) and v.get("id") == "ecologics:maple_pancakes":
            found_fixed = True

    if not found_fixed:
        print(f"ERROR: expected maple_pancakes entry not found in {TARGET_ENTRY}", file=sys.stderr)
        return 2
    if not changed:
        print(f"OK: {jar.name} (ALREADY_PATCHED)")
        return 0
    if args.check:
        print(f"UNPATCHED: {jar.name}")
        return 1

    payload = (json.dumps(data, indent=2) + "\n").encode("utf-8")
    tmp = jar.with_name(jar.name + ".tmp")
    if tmp.exists():
        tmp.unlink()
    try:
        with zipfile.ZipFile(jar, "r") as zin, zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
            for info in zin.infolist():
                if is_signature_entry(info.filename):
                    continue
                out_data = payload if info.filename == TARGET_ENTRY else zin.read(info.filename)
                out_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                out_info.external_attr = info.external_attr
                out_info.internal_attr = info.internal_attr
                out_info.create_system = info.create_system
                out_info.comment = info.comment
                out_info.extra = info.extra
                out_info.compress_type = zipfile.ZIP_STORED if (info.is_dir() or info.compress_type == zipfile.ZIP_STORED) else zipfile.ZIP_DEFLATED
                zout.writestr(out_info, out_data)
        verify_zip_integrity(tmp)
        atomic_replace(tmp, jar)
    except BaseException:
        if tmp.exists():
            tmp.unlink()
        raise

    print(f"APPLIED: {jar.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
