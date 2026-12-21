#!/usr/bin/env python3
"""p3h fix for YUNG's Better Nether Fortresses starvation alongside Incendium.

Root cause (board #193 / #195 / #197):
  `Incendium_26.3_v5.5.4+26.3.jar` sets `minecraft:nether_complexes` to
  `spacing: 16, separation: 8`. Meanwhile, `Yungs-Suite-26.4.jar` disables
  vanilla Nether Fortresses via `DisableVanillaFortressesMixin` and places
  `betterfortresses:fortress` (`spacing: 30, separation: 20`) with an
  `enhanced_exclusion_zone` of `chunk_count: 10` (`21x21` chunk box) around
  `#betterfortresses:fortress_avoid` (`["minecraft:nether_complexes"]`).
  Because `21 > 16`, the exclusion zones of adjacent `nether_complexes` grid
  cells overlap across virtually 100% of the Nether, causing
  `/locate structure betterfortresses:fortress` to return `NOT_FOUND`.

Fix (idempotent, deterministic, content-matched, pure stdlib, strictly
commutative with `.nbt` patchers):
  Relaxes `placement.enhanced_exclusion_zone.chunk_count` in
  `data/betterfortresses/worldgen/structure_set/fortress.json` from `10` to `4`
  (a `9x9` chunk / >=64-block clearance around Bastions that keeps Fortresses
  and Bastions cleanly separated while leaving >68% of every Incendium cell
  available for Nether Fortresses).

Usage:
  python -B port/tools/patch_swarm_p3h_yungs_fortress_incendium_26_4.py --apply <mods_dir_or_jar>...
  python -B port/tools/patch_swarm_p3h_yungs_fortress_incendium_26_4.py --check <mods_dir_or_jar>...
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

FORTRESS_SET = "data/betterfortresses/worldgen/structure_set/fortress.json"
FORTRESS_AVOID = "data/betterfortresses/tags/worldgen/structure_set/fortress_avoid.json"
TARGET_CHUNK_COUNT = 4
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


def is_yungs_fortress_jar(jar_path: Path) -> bool:
    if not jar_path.is_file() or jar_path.suffix.lower() != ".jar":
        return False
    try:
        with zipfile.ZipFile(jar_path, "r") as z:
            names = set(z.namelist())
            return FORTRESS_SET in names and FORTRESS_AVOID in names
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
            if is_yungs_fortress_jar(c):
                seen.add(rc)
                out.append(c)
    return out


def patch_fortress_set(raw: bytes) -> bytes | None:
    data = json.loads(raw.decode("utf-8"))
    placement = data.get("placement")
    if not isinstance(placement, dict):
        raise ValueError("Missing 'placement' object in betterfortresses fortress.json")
    ez = placement.get("enhanced_exclusion_zone")
    if not isinstance(ez, dict) or "chunk_count" not in ez:
        raise ValueError("Missing 'enhanced_exclusion_zone.chunk_count' in betterfortresses fortress.json")
    cur = ez["chunk_count"]
    if not isinstance(cur, int):
        raise ValueError(f"Expected int chunk_count, got {cur!r}")
    if cur <= TARGET_CHUNK_COUNT:
        return None
    ez["chunk_count"] = TARGET_CHUNK_COUNT
    return (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def process_jar(jar_path: Path, apply: bool) -> int:
    with zipfile.ZipFile(jar_path, "r") as z:
        patched = patch_fortress_set(z.read(FORTRESS_SET))

    if patched is None:
        print(f"ALREADY_PATCHED: {jar_path} (betterfortresses exclusion chunk_count<={TARGET_CHUNK_COUNT})")
        return 0
    if not apply:
        print(f"UNPATCHED: {jar_path} (betterfortresses exclusion chunk_count -> {TARGET_CHUNK_COUNT})")
        return 1

    out_fd, out_name = tempfile.mkstemp(prefix=".p3h_ybf_", suffix=".jar", dir=str(jar_path.parent))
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
                data = patched if info.filename == FORTRESS_SET else zin.read(info.filename)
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
            ver = json.loads(zv.read(FORTRESS_SET).decode("utf-8"))
            if ver["placement"]["enhanced_exclusion_zone"]["chunk_count"] != TARGET_CHUNK_COUNT:
                raise RuntimeError("Post-write chunk_count verification failed")

        atomic_replace(out_path, jar_path)
        print(f"PATCHED: {jar_path} (betterfortresses exclusion chunk_count={TARGET_CHUNK_COUNT})")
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
    ap.add_argument("targets", nargs="+", help="mods directory or Yungs-Suite jar path(s)")
    args = ap.parse_args()

    targets = collect_targets(args.targets)
    if not targets:
        print(f"ERROR: No Yungs-Suite Better Fortresses jars found in {args.targets}", file=sys.stderr)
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
