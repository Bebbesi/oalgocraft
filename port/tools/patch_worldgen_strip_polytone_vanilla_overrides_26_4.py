#!/usr/bin/env python3
"""Deterministic, idempotent patcher for Worldgen-Suite-26.4.jar.

Strips Polytone-only vanilla Minecraft overrides shipped by `mr_crimson_curse`
inside `Worldgen-Suite-26.4.jar` (OalgoCraft does not ship Polytone).

Root cause:
  `mr_crimson_curse` bundles Polytone-dependent vanilla overrides under
  `assets/minecraft/`:
  - 74 `assets/minecraft/models/block/*.json` templates with `"tintindex"`
    (e.g. `grass_block.json` sets `"tintindex": 2` on `#side` and `#bottom`;
    `grass_block_snow.json` sets `"tintindex": 1` on snow; `slime_block.json`
    references grayscale `slime_block_tint.png`; `cube.json`, `cube_column.json`,
    `cross.json`, `stairs.json`, `slab.json`, etc.). Without Polytone, vanilla
    `BlockColors` ignores `tintIndex` on `minecraft:grass_block` and multiplies
    the dirt side/bottom faces by biome grass green (olive-green grass sides,
    green snow on snowy grass, grayscale slime blocks).
  - 42 unused `assets/minecraft/polytone/**` entries.
  - 5 Polytone-bleached vanilla block textures (`grass_block_snow.png`,
    `slime_block_tint.png`, `dirt_disabled.png`, `soul_sand.png`, `soul_soil.png`).
  - 5 Polytone item model workarounds (`dirt`, `slime_block`, `soul_sand`,
    `soul_soil`, `spruce_leaves`) + 4 item texture workarounds (`dirt`,
    `soul_sand`, `soul_soil`, `spruce_leaves`).

Preserves all non-Polytone `mr_crimson_curse` assets (`air.json`, `cave_air.json`,
`void_air.json`, `petrified_oak_slab0..5.json`, `assets/minecraft/textures/item/cc/*`,
`keys/*`, `trims/*`, `assets/minecraft/items/*`).

Usage:
  python port/tools/patch_worldgen_strip_polytone_vanilla_overrides_26_4.py --check <jar>
  python port/tools/patch_worldgen_strip_polytone_vanilla_overrides_26_4.py --apply <jar>
  python port/tools/patch_worldgen_strip_polytone_vanilla_overrides_26_4.py --self-test <jar>
"""
from __future__ import annotations

import argparse
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import (
    atomic_replace,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
)

FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

EXACT_STRIP_ENTRIES = frozenset({
    "assets/minecraft/textures/block/grass_block_snow.png",
    "assets/minecraft/textures/block/slime_block_tint.png",
    "assets/minecraft/textures/block/dirt_disabled.png",
    "assets/minecraft/textures/block/soul_sand.png",
    "assets/minecraft/textures/block/soul_soil.png",
    "assets/minecraft/models/item/dirt.json",
    "assets/minecraft/models/item/slime_block.json",
    "assets/minecraft/models/item/soul_sand.json",
    "assets/minecraft/models/item/soul_soil.json",
    "assets/minecraft/models/item/spruce_leaves.json",
    "assets/minecraft/textures/item/dirt.png",
    "assets/minecraft/textures/item/soul_sand.png",
    "assets/minecraft/textures/item/soul_soil.png",
    "assets/minecraft/textures/item/spruce_leaves.png",
})


def find_entries_to_strip(zf: zipfile.ZipFile) -> set[str]:
    to_strip: set[str] = set()
    for name in zf.namelist():
        if name.startswith("assets/minecraft/polytone/"):
            to_strip.add(name)
        elif name in EXACT_STRIP_ENTRIES:
            to_strip.add(name)
        elif name.startswith("assets/minecraft/models/block/") and name.endswith(".json"):
            raw = zf.read(name)
            if b"tintindex" in raw:
                to_strip.add(name)
    return to_strip


def check_jar(jar_path: Path) -> tuple[bool, str]:
    with zipfile.ZipFile(jar_path, "r") as zf:
        strip = find_entries_to_strip(zf)
    if not strip:
        return True, "CHECK_OK 0 polytone entries"
    return False, f"CHECK_PENDING count={len(strip)}"


def apply_jar(jar_path: Path) -> tuple[str, str]:
    with zipfile.ZipFile(jar_path, "r") as zin:
        strip = find_entries_to_strip(zin)
        if not strip:
            return "ALREADY_PATCHED", "stripped=0"

        with tempfile.NamedTemporaryFile(dir=jar_path.parent, suffix=".tmp.jar", delete=False) as tf:
            tmp_path = Path(tf.name)
        try:
            with zipfile.ZipFile(tmp_path, "w") as zout:
                for zi in zin.infolist():
                    if is_signature_entry(zi.filename) or zi.filename in strip:
                        continue
                    data = zin.read(zi.filename)
                    nio = zipfile.ZipInfo(zi.filename, date_time=FIXED_ZIP_TIME)
                    nio.compress_type = (
                        zipfile.ZIP_STORED if zi.filename.endswith(".jar") else zi.compress_type
                    )
                    nio.external_attr = zi.external_attr
                    zout.writestr(nio, data)
        except Exception:
            if tmp_path.exists():
                tmp_path.unlink(missing_ok=True)
            raise

    try:
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
    return "PATCHED", f"stripped={len(strip)}"


def self_test(jar_path: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="wg_polytone_st_") as td:
        wd = Path(td)
        a = wd / "a.jar"
        b = wd / "b.jar"
        shutil.copy2(jar_path, a)
        shutil.copy2(jar_path, b)
        r1, m1 = apply_jar(a)
        h1 = sha256_file(a)
        r1_idem, _ = apply_jar(a)
        h1_idem = sha256_file(a)
        idem = (r1_idem == "ALREADY_PATCHED") and (h1 == h1_idem)
        apply_jar(b)
        h2 = sha256_file(b)
        det = h1 == h2
        ok, cm = check_jar(a)
        verify_zip_integrity(a)
        with zipfile.ZipFile(a, "r") as zf:
            names = set(zf.namelist())
            dups = len(zf.namelist()) - len(names)
            bad_jij = [
                zi.filename for zi in zf.infolist()
                if zi.filename.endswith(".jar") and zi.compress_type != zipfile.ZIP_STORED
            ]
            preserved = (
                "assets/minecraft/models/block/air.json" in names
                and "assets/minecraft/models/block/petrified_oak_slab0.json" in names
                and any(n.startswith("assets/minecraft/textures/item/cc/") for n in names)
            )
        print(
            f"SELF_TEST r1={r1} ({m1}) check={ok} ({cm}) "
            f"IDEM={idem} DET={det} PRESERVED={preserved} dups={dups} bad_jij={bad_jij} sha256={h1[:12]}"
        )
        if not (idem and det and ok and preserved and dups == 0 and not bad_jij):
            sys.exit(1)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("jar", type=Path, help="Path to Worldgen-Suite-26.4.jar")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if not args.jar.exists():
        print(f"ERROR: JAR not found: {args.jar}", file=sys.stderr)
        return 2
    if args.self_test:
        self_test(args.jar)
        return 0
    if args.check:
        ok, msg = check_jar(args.jar)
        print(f"CHECK {msg}")
        return 0 if ok else 1
    st, msg = apply_jar(args.jar)
    print(f"APPLY {args.jar.name}: {st} ({msg}) sha256={sha256_file(args.jar)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
