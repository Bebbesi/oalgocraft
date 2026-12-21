#!/usr/bin/env python3
"""p3h fix for DeeperDarker Otherside `UniformHeight` empty height-range warning.

Root cause (board #286 P2 #4 / #293 Item #3):
  `deeperdarker-neoforge-26.4-1.4.1.jar` defines `deeperdarker:otherside` with
  `min_y = 0, height = 128` (`data/deeperdarker/dimension_type/otherside.json`),
  yet 3 of its biomes (`deeplands.json`, `echoing_forest.json`, and
  `overcast_columns.json`) bind vanilla `minecraft:fossil_lower` in Step 3
  (`underground_structures`).
  In vanilla MC 26.4 (`data/minecraft/worldgen/placed_feature/fossil_lower.json`),
  `minecraft:fossil_lower` uses `UniformHeight(min_inclusive={above_bottom: 0},
  max_inclusive={absolute: -8})`. In a `min_y = 0` dimension that evaluates to
  `[0 .. -8]` (`min > max`), which can never place a block and logs:
    `[UniformHeight/]: Empty height range: [0 above_bottom--8 absolute]`
  whenever chunk generation enters those biomes (while `minecraft:fossil_upper`
  uses `[0 absolute .. 0 below_top]` = `[0..127]` and works cleanly, and
  Overworld `min_y = -64` keeps `minecraft:fossil_lower` `[-64..-8]` intact).

Fix (idempotent, deterministic, content-matched, pure stdlib):
  Verifies `data/deeperdarker/dimension_type/otherside.json` has `min_y > -8`
  and removes the impossible `minecraft:fossil_lower` binding from every
  `data/deeperdarker/worldgen/biome/*.json` entry (keeping `minecraft:fossil_upper`
  and all other features untouched, and leaving Overworld `minecraft:fossil_lower`
  100% intact).

Usage:
  python -B port/tools/patch_swarm_p3h_deeperdarker_fossil_height_26_4.py --apply <mods_dir_or_jar>...
  python -B port/tools/patch_swarm_p3h_deeperdarker_fossil_height_26_4.py --check <mods_dir_or_jar>...
Exit code: 0 up to date or applied, 1 pending changes (--check), 2 error.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
import time
import zipfile
import zlib
from pathlib import Path

OTHERSIDE_DIM_TYPE = "data/deeperdarker/dimension_type/otherside.json"
BIOME_PREFIX = "data/deeperdarker/worldgen/biome/"
FOSSIL_LOWER = "minecraft:fossil_lower"
FOSSIL_LOWER_MAX_ABS_Y = -8
DEFLATE_LEVEL = 6
ENTRY_TIME = (2026, 4, 1, 0, 0, 0)
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)


def atomic_replace(src: Path, dst: Path) -> None:
    for attempt in range(8):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if attempt == 7:
                raise
            time.sleep(0.5)


def is_deeperdarker_jar(jar_path: Path) -> bool:
    if not jar_path.is_file() or jar_path.suffix.lower() != ".jar":
        return False
    try:
        with zipfile.ZipFile(jar_path, "r") as z:
            names = set(z.namelist())
            return OTHERSIDE_DIM_TYPE in names and any(
                n.startswith(BIOME_PREFIX) and n.endswith(".json") for n in names
            )
    except zipfile.BadZipFile:
        return False


def collect_targets(paths: list[str]) -> list[Path]:
    out: list[Path] = []
    seen: set[Path] = set()
    for raw in paths:
        p = Path(raw)
        cands = [p] if p.is_file() else (sorted(p.glob("*.jar")) if p.is_dir() else [])
        for c in cands:
            rc = c.resolve()
            if rc in seen:
                continue
            if is_deeperdarker_jar(c):
                seen.add(rc)
                out.append(c)
    return out


def render_json(data: dict, orig_text: str) -> bytes:
    if "\n" in orig_text:
        rendered = json.dumps(data, indent=2, ensure_ascii=False)
        if orig_text.endswith("\n"):
            rendered += "\n"
        return rendered.encode("utf-8")
    return json.dumps(data, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def process_jar(jar_path: Path, apply: bool) -> int:
    replacements: dict[str, bytes] = {}
    notes: list[str] = []

    with zipfile.ZipFile(jar_path, "r") as z:
        dim_type = json.loads(z.read(OTHERSIDE_DIM_TYPE).decode("utf-8"))
        min_y = dim_type.get("min_y")
        if not isinstance(min_y, int):
            raise RuntimeError(f"Missing integer min_y in {OTHERSIDE_DIM_TYPE}")
        if min_y <= FOSSIL_LOWER_MAX_ABS_Y:
            print(f"ALREADY_PATCHED: {jar_path} (otherside min_y={min_y} <= {FOSSIL_LOWER_MAX_ABS_Y})")
            return 0

        biome_entries = sorted(
            n for n in z.namelist() if n.startswith(BIOME_PREFIX) and n.endswith(".json")
        )
        for entry in biome_entries:
            orig_text = z.read(entry).decode("utf-8")
            data = json.loads(orig_text)
            feats = data.get("features")
            if not isinstance(feats, list):
                continue
            removed = 0
            for step_idx, step_list in enumerate(feats):
                if isinstance(step_list, list) and FOSSIL_LOWER in step_list:
                    new_list = [f for f in step_list if f != FOSSIL_LOWER]
                    removed += len(step_list) - len(new_list)
                    feats[step_idx] = new_list
            if removed > 0:
                replacements[entry] = render_json(data, orig_text)
                notes.append(f"{Path(entry).stem}:-{removed}")

    if not replacements:
        print(f"ALREADY_PATCHED: {jar_path} (otherside min_y={min_y}, fossil_lower=0)")
        return 0
    if not apply:
        print(f"UNPATCHED: {jar_path} ({', '.join(notes)})")
        return 1

    out_fd, out_name = tempfile.mkstemp(prefix=".p3h_ddfh_", suffix=".jar", dir=str(jar_path.parent))
    os.close(out_fd)
    out_path = Path(out_name)
    try:
        meta_expected: list[tuple[str, int, int, int]] = []
        seen: set[str] = set()
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(out_path, "w") as zout:
            for info in zin.infolist():
                if SIG_RE.match(info.filename) or info.filename in seen:
                    continue
                seen.add(info.filename)
                data = replacements.get(info.filename)
                if data is None:
                    data = zin.read(info.filename)
                zi = zipfile.ZipInfo(info.filename, date_time=info.date_time or ENTRY_TIME)
                zi.external_attr = info.external_attr
                if info.is_dir():
                    zi.compress_type = zipfile.ZIP_STORED
                    zout.writestr(zi, b"")
                    meta_expected.append((zi.filename, 0, 0, zipfile.ZIP_STORED))
                elif info.compress_type == zipfile.ZIP_STORED:
                    zi.compress_type = zipfile.ZIP_STORED
                    zout.writestr(zi, data)
                    meta_expected.append((zi.filename, len(data), zlib.crc32(data) & 0xFFFFFFFF, zipfile.ZIP_STORED))
                else:
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(zi, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL)
                    meta_expected.append((zi.filename, len(data), zlib.crc32(data) & 0xFFFFFFFF, zipfile.ZIP_DEFLATED))

        with zipfile.ZipFile(out_path, "r") as zv:
            bad = zv.testzip()
            if bad is not None:
                raise RuntimeError(f"testzip failed on {bad}")
            actual = [(i.filename, i.file_size, i.CRC & 0xFFFFFFFF, i.compress_type) for i in zv.infolist()]
            if actual != meta_expected:
                raise RuntimeError("Archive entry verification mismatch")
            for entry in sorted(n for n in zv.namelist() if n.startswith(BIOME_PREFIX) and n.endswith(".json")):
                parsed = json.loads(zv.read(entry).decode("utf-8"))
                for step_list in parsed.get("features", []):
                    if isinstance(step_list, list) and FOSSIL_LOWER in step_list:
                        raise RuntimeError(f"Post-write verification failed: {FOSSIL_LOWER} still in {entry}")

        atomic_replace(out_path, jar_path)
        print(f"PATCHED: {jar_path} ({', '.join(notes)}; otherside min_y={min_y}, fossil_lower=0)")
        return 0
    finally:
        if out_path.exists():
            try:
                out_path.unlink()
            except OSError:
                pass


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--check", action="store_true")
    ap.add_argument("targets", nargs="+", help="mods directory or DeeperDarker jar path(s)")
    args = ap.parse_args()

    targets = collect_targets(args.targets)
    if not targets:
        print(f"ERROR: No DeeperDarker jars found in {args.targets}", file=sys.stderr)
        return 2

    try:
        rc = 0
        for jar_path in targets:
            r = process_jar(jar_path, args.apply)
            if r > rc:
                rc = r
        return rc
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
