#!/usr/bin/env python3
"""Deterministic, idempotent Run-5 WARN patcher for OalgoCraft (MC 26.4).

Strictly scoped to `letsdo-meadow-neoforge-26.4-1.4.12.jar`:
  - `data/meadow/villager_trade/hermit/2/watering_can_sell.json`:
    clamp `gives.count` `4 -> 1` (`meadow:watering_can` max stack size is 1).
  - `data/meadow/villager_trade/cheesemaker/5/wooden_warped_milk_bucket_sell.json`:
    clamp `gives.count` `2 -> 1` (`meadow:wooden_warped_milk_bucket` max stack size is 1).

Usage:
    python port/tools/patch_swarm_run5_warns_26_4.py --check [mods_dir] [--asm-dir <dir>]
    python port/tools/patch_swarm_run5_warns_26_4.py --apply [mods_dir] [--asm-dir <dir>]
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import zipfile
from pathlib import Path
from typing import Any

from jar_tools import write_zip_entry

CLIENT_DIR = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local")) / "OalgoCraft" / "_client"
DEFAULT_MODS_DIR = Path(os.environ.get("OALGO_MODS_DIR", str(CLIENT_DIR / "game" / "mods")))
DEFAULT_ASM_DIR = Path(os.environ.get("OALGO_ASM_DIR", str(CLIENT_DIR / "libraries" / "org" / "ow2" / "asm")))

DETERMINISTIC_ZIP_TIME = (2026, 4, 1, 0, 0, 0)

MEADOW_JAR = "letsdo-meadow-neoforge-26.4-1.4.12.jar"
OWNED_JARS = {MEADOW_JAR}

MEADOW_TRADE_CLAMPS = (
    (
        "data/meadow/villager_trade/hermit/2/watering_can_sell.json",
        "meadow:watering_can",
        1,
    ),
    (
        "data/meadow/villager_trade/cheesemaker/5/wooden_warped_milk_bucket_sell.json",
        "meadow:wooden_warped_milk_bucket",
        1,
    ),
)


def rewrite_jar_atomic(jar_path: Path, replacements: dict[str, bytes]) -> None:
    if jar_path.name not in OWNED_JARS:
        raise RuntimeError(f"Refusing to modify unowned jar: {jar_path.name}")
    if not replacements:
        return
    tmp_path = jar_path.with_name(jar_path.name + ".swarm_run5_warns.tmp")
    seen: set[str] = set()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for zi in zin.infolist():
                name = zi.filename
                if name in seen:
                    continue
                seen.add(name)
                if name in replacements:
                    new_zi = zipfile.ZipInfo(name, date_time=DETERMINISTIC_ZIP_TIME)
                    new_zi.compress_type = zi.compress_type
                    new_zi.external_attr = zi.external_attr
                    new_zi.create_system = zi.create_system
                    write_zip_entry(zout, new_zi, replacements[name])
                else:
                    write_zip_entry(zout, zi, zin.read(zi))
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def dump_json_bytes(obj: Any) -> bytes:
    return (json.dumps(obj, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def process_meadow(mods_dir: Path, *, apply: bool) -> tuple[list[str], list[str]]:
    jar_path = mods_dir / MEADOW_JAR
    if not jar_path.is_file():
        raise FileNotFoundError(f"Missing target jar: {jar_path}")
    replacements: dict[str, bytes] = {}
    notes: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        for entry, expected_id, max_count in MEADOW_TRADE_CLAMPS:
            obj = json.loads(zf.read(entry).decode("utf-8"))
            gives = obj.get("gives")
            if not isinstance(gives, dict) or gives.get("id") != expected_id:
                raise ValueError(f"{MEADOW_JAR}:{entry}: expected gives.id={expected_id!r}, got {gives!r}")
            cur = gives.get("count", 1)
            if not isinstance(cur, int) or cur < 1:
                raise ValueError(f"{MEADOW_JAR}:{entry}: unexpected gives.count={cur!r}")
            if cur > max_count:
                gives["count"] = max_count
                replacements[entry] = dump_json_bytes(obj)
                notes.append(f"{MEADOW_JAR}: {entry}: gives.count {cur} -> {max_count}")
    if not notes:
        return [], []
    if apply:
        rewrite_jar_atomic(jar_path, replacements)
        return [], notes
    return notes, []


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="OalgoCraft MC 26.4 Run-5 WARN patcher (Meadow trades).")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", nargs="?", const="", metavar="MODS_DIR", help="Verify all fixes are applied.")
    mode.add_argument("--apply", nargs="?", const="", metavar="MODS_DIR", help="Apply all fixes idempotently.")
    parser.add_argument("--mods-dir", type=Path, default=None, help="Override mods directory.")
    parser.add_argument(
        "--asm-dir",
        type=Path,
        default=DEFAULT_ASM_DIR,
        help="Accepted for CLI compatibility (unused; JSON-only patcher).",
    )
    args = parser.parse_args(argv)

    is_apply = args.apply is not None
    mode_arg = args.apply if is_apply else args.check
    if args.mods_dir is not None:
        mods_dir = args.mods_dir
    elif mode_arg:
        mods_dir = Path(mode_arg)
    else:
        mods_dir = DEFAULT_MODS_DIR

    if not mods_dir.is_dir():
        print(f"ERROR: mods dir not found: {mods_dir}", file=sys.stderr)
        return 2

    needed, patched = process_meadow(mods_dir, apply=is_apply)
    if is_apply:
        if patched:
            for line in patched:
                print(f"[PATCHED] {line}")
            print(f"SUMMARY: applied {len(patched)} change(s) in {mods_dir}")
        else:
            print(f"SUMMARY: 0 changes (already up to date) in {mods_dir}")
        return 0
    if needed:
        for line in needed:
            print(f"[NEEDED] {line}")
        print(f"SUMMARY: {len(needed)} pending change(s) in {mods_dir}")
        return 1
    print(f"SUMMARY: OK (all {len(OWNED_JARS)} Run-5 WARN jar verified clean) in {mods_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
