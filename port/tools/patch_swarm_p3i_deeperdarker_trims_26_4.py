#!/usr/bin/env python3
"""p3i fix for DeeperDarker Warden Helmet trim atlas palette paths on MC 26.4.

Root cause (board #346 / #364 / #366):
  `deeperdarker-neoforge-26.4-1.4.1.jar` ships a legacy MC 1.21 atlas source in
  `assets/minecraft/atlases/blocks.json`:
    - `palette_key`: `"trims/color_palettes/trim_palette"`
    - `permutations`: `"trims/color_palettes/<material>"`
  In MC 26.4, item armor trim permutations moved from `atlases/blocks.json` to
  `assets/minecraft/atlases/items.json`, and vanilla palette IDs moved to:
    - `palette_key`: `"minecraft:trim_base"`
    - `permutations`: `"minecraft:trim/<material>"`
  This caused 10 client resource-reload errors:
    `Failed to load palette image minecraft:trims/color_palettes/trim_palette`
    for `deeperdarker:trims/items/warden_helmet_trim_*`.

Fix (idempotent, deterministic, content-matched, pure stdlib):
  1. Migrates the `deeperdarker:trims/items/warden_helmet_trim` paletted
     permutations source out of `assets/minecraft/atlases/blocks.json` (deleting
     `blocks.json` if it has no remaining sources) and into
     `assets/minecraft/atlases/items.json`.
  2. Updates `type` -> `"minecraft:paletted_permutations"`, `palette_key` ->
     `"minecraft:trim_base"`, and each `"trims/color_palettes/<mat>"` ->
     `"minecraft:trim/<mat>"`.
  3. Non-overlapping with `patch_swarm_p3h_deeperdarker_fossil_height_26_4.py`
     (which only touches `data/deeperdarker/worldgen/biome/*.json`).

Usage:
  python -B port/tools/patch_swarm_p3i_deeperdarker_trims_26_4.py --apply <mods_dir_or_jar>...
  python -B port/tools/patch_swarm_p3i_deeperdarker_trims_26_4.py --check <mods_dir_or_jar>...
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

MARKER_TEXTURE = "assets/deeperdarker/textures/trims/items/warden_helmet_trim.png"
OLD_ATLAS = "assets/minecraft/atlases/blocks.json"
NEW_ATLAS = "assets/minecraft/atlases/items.json"
TARGET_TEX = "deeperdarker:trims/items/warden_helmet_trim"
OLD_PALETTE_PREFIX = "trims/color_palettes/"
OLD_PALETTE_NS_PREFIX = "minecraft:trims/color_palettes/"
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
            return MARKER_TEXTURE in z.namelist()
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


def is_target_trim_source(src: object) -> bool:
    if not isinstance(src, dict):
        return False
    st = src.get("type")
    if st not in ("paletted_permutations", "minecraft:paletted_permutations"):
        return False
    textures = src.get("textures")
    return isinstance(textures, list) and TARGET_TEX in textures


def migrate_palette_id(val: str) -> str:
    if val in (OLD_PALETTE_PREFIX + "trim_palette", OLD_PALETTE_NS_PREFIX + "trim_palette"):
        return "minecraft:trim_base"
    if val.startswith(OLD_PALETTE_NS_PREFIX):
        return "minecraft:trim/" + val[len(OLD_PALETTE_NS_PREFIX):]
    if val.startswith(OLD_PALETTE_PREFIX):
        return "minecraft:trim/" + val[len(OLD_PALETTE_PREFIX):]
    return val


def migrate_source(src: dict) -> dict:
    migrated = dict(src)
    migrated["type"] = "minecraft:paletted_permutations"
    pk = migrated.get("palette_key")
    if isinstance(pk, str):
        migrated["palette_key"] = migrate_palette_id(pk)
    perms = migrated.get("permutations")
    if isinstance(perms, dict):
        migrated["permutations"] = {
            k: migrate_palette_id(v) if isinstance(v, str) else v
            for k, v in perms.items()
        }
    return migrated


def render_json(data: dict) -> bytes:
    return (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def process_jar(jar_path: Path, apply: bool) -> int:
    with zipfile.ZipFile(jar_path, "r") as z:
        names = set(z.namelist())
        old_blocks = json.loads(z.read(OLD_ATLAS).decode("utf-8")) if OLD_ATLAS in names else None
        cur_items = json.loads(z.read(NEW_ATLAS).decode("utf-8")) if NEW_ATLAS in names else None

    extracted: list[dict] = []
    remaining_blocks_sources: list[object] = []
    blocks_changed = False

    if isinstance(old_blocks, dict) and isinstance(old_blocks.get("sources"), list):
        for s in old_blocks["sources"]:
            if is_target_trim_source(s):
                extracted.append(migrate_source(s))
                blocks_changed = True
            else:
                remaining_blocks_sources.append(s)

    items_changed = False
    new_items_sources: list[object] = []
    if isinstance(cur_items, dict) and isinstance(cur_items.get("sources"), list):
        for s in cur_items["sources"]:
            if is_target_trim_source(s):
                ms = migrate_source(s)
                if ms != s:
                    items_changed = True
                new_items_sources.append(ms)
            else:
                new_items_sources.append(s)

    for ms in extracted:
        if not any(is_target_trim_source(s) for s in new_items_sources):
            new_items_sources.append(ms)
            items_changed = True

    if not blocks_changed and not items_changed:
        # Verify already patched cleanly
        if not any(is_target_trim_source(s) for s in new_items_sources):
            raise RuntimeError(f"Expected {TARGET_TEX} atlas source in {jar_path}")
        print(f"ALREADY_PATCHED: {jar_path}")
        return 0

    if not apply:
        print(
            f"NEEDS_PATCH: {jar_path} (migrate {TARGET_TEX} from {OLD_ATLAS} -> {NEW_ATLAS} "
            f"with minecraft:trim_base / minecraft:trim/*)"
        )
        return 1

    new_items_bytes = render_json({"sources": new_items_sources})
    new_blocks_bytes = (
        render_json({"sources": remaining_blocks_sources})
        if (blocks_changed and remaining_blocks_sources)
        else None
    )

    fd, tmp_name = tempfile.mkstemp(prefix=".p3i_dd_trims_", suffix=".jar", dir=str(jar_path.parent))
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        wrote_items = False
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL
        ) as zout:
            for item in zin.infolist():
                if SIG_RE.match(item.filename):
                    continue
                if item.filename == OLD_ATLAS and blocks_changed:
                    if new_blocks_bytes is not None:
                        zi = zipfile.ZipInfo(OLD_ATLAS, date_time=ENTRY_TIME)
                        zi.compress_type = zipfile.ZIP_DEFLATED
                        zout.writestr(zi, new_blocks_bytes, compress_type=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL)
                    continue
                if item.filename == NEW_ATLAS:
                    zi = zipfile.ZipInfo(NEW_ATLAS, date_time=ENTRY_TIME)
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(zi, new_items_bytes, compress_type=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL)
                    wrote_items = True
                    continue
                data = zin.read(item.filename)
                zi = zipfile.ZipInfo(item.filename, date_time=item.date_time)
                zi.compress_type = item.compress_type
                zi.external_attr = item.external_attr
                zi.comment = item.comment
                zi.extra = item.extra
                if item.compress_type == zipfile.ZIP_STORED:
                    zout.writestr(zi, data, compress_type=zipfile.ZIP_STORED)
                else:
                    zout.writestr(zi, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL)
            if not wrote_items:
                zi = zipfile.ZipInfo(NEW_ATLAS, date_time=ENTRY_TIME)
                zi.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(zi, new_items_bytes, compress_type=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL)

        # Post-write integrity verification
        with zipfile.ZipFile(tmp_path, "r") as zchk:
            bad = zchk.testzip()
            if bad is not None:
                raise RuntimeError(f"Corrupt zip entry after patch: {bad}")
            chk_names = set(zchk.namelist())
            if OLD_ATLAS in chk_names:
                btxt = zchk.read(OLD_ATLAS).decode("utf-8")
                if "trim_palette" in btxt or TARGET_TEX in btxt:
                    raise RuntimeError(f"{OLD_ATLAS} still contains legacy trim palette")
            if NEW_ATLAS not in chk_names:
                raise RuntimeError(f"Missing {NEW_ATLAS} after patch")
            idata = json.loads(zchk.read(NEW_ATLAS).decode("utf-8"))
            if "trim_palette" in json.dumps(idata):
                raise RuntimeError(f"{NEW_ATLAS} still contains legacy trim_palette")
            if not any(
                is_target_trim_source(s) and s.get("palette_key") == "minecraft:trim_base"
                for s in idata.get("sources", [])
            ):
                raise RuntimeError(f"{NEW_ATLAS} missing migrated minecraft:trim_base source")

        atomic_replace(tmp_path, jar_path)
        print(f"PATCHED: {jar_path} (migrated {TARGET_TEX} -> {NEW_ATLAS} minecraft:trim_base)")
        return 0
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


def main() -> int:
    ap = argparse.ArgumentParser(description="Fix DeeperDarker Warden Helmet trim atlas for MC 26.4.")
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", action="store_true", help="Apply patch in place")
    mode.add_argument("--check", action="store_true", help="Check whether patch is needed")
    ap.add_argument("paths", nargs="+", help="Mods directory or jar path(s)")
    args = ap.parse_args()

    targets = collect_targets(args.paths)
    if not targets:
        print("ERROR: No deeperdarker jar found in provided paths.", file=sys.stderr)
        return 2

    rc = 0
    for t in targets:
        try:
            r = process_jar(t, apply=args.apply)
            if r > rc:
                rc = r
        except Exception as exc:
            print(f"ERROR patching {t}: {exc}", file=sys.stderr)
            return 2
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
