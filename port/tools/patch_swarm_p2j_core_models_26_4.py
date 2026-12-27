#!/usr/bin/env python3
"""Swarm Phase 2j-2 oalgocraft-core fallback models for parents removed in MC 26.4.

Target: MC 26.4 / NeoForge 26.4.0.32-beta, oalgocraft-core-1.0.0-mc26.4.jar.
Deterministic, idempotent, stdlib-only --apply / --check script.

Root cause (Run B9a latest.log, ModelDiscovery WARN "Missing block model: <id>"):
  MC 26.4 removed several vanilla model parents that ported mods still reference, so
  every model inheriting from them cannot be resolved and renders as the missing
  (purple/black) model:
    minecraft:item/template_spawn_egg  -> 283 mod spawn-egg models (goety 186,
                                          cataclysm 40, aether, irons_spellbooks, ars_nouveau,
                                          deep_aether, tconstruct, ...)
    minecraft:block/chain              -> 83 suppsquared candle_holders + 4 ars_additions
                                          (renamed block/iron_chain in 26.4)
    minecraft:block/cube_top           -> 22 (mowziesmobs, amendments jukebox, ...)
    minecraft:block/template_farmland  -> 6 (aether, supplementaries)
    minecraft:item/compass, item/clock -> deep_aether bronze/gold/silver compass + sun_clock
  Vanilla 26.4 still ships the leaf assets these templates used (iron_chain,
  template_cube_bottom_top_indented, compass_16, clock_00), so thin compatibility models
  restore the old parent contract without touching any other mod jar.

Fix (1 jar, +8 new entries, no existing entry modified):
    assets/minecraft/models/item/template_spawn_egg.json (generated, layer0/1 = spawn_egg[_overlay])
    assets/minecraft/textures/item/spawn_egg.png + spawn_egg_overlay.png
        (neutral, untinted 16x16 egg and spots; 26.4 vanilla no longer ships the
         tintable template textures, and mod items/*.json carry no tints)
    assets/minecraft/models/item/compass.json / clock.json (generated, compass_16 / clock_00)
    assets/minecraft/models/block/chain.json        -> parent minecraft:block/iron_chain
    assets/minecraft/models/block/cube_top.json     -> cube, top/side textures (down=#side, like 1.21.x;
        children such as mowziesmobs/alexsmobs/neapolitan only define side+top)
    assets/minecraft/models/block/template_farmland.json -> template_cube_bottom_top_indented
  The same files are mirrored under port/mods-src/oalgocraft-core/src/main/resources/ so
  a gradle rebuild of the core mod produces an equivalent jar.

Not fixed here (mod-specific or needs BEWLR/special renderer): minecraft:builtin/entity,
minecraft:item/template_bed, alexscaves:item/spawn_egg_, irons_spellbooks template_open_spell_book_model,
cataclysm_spellbooks affinity_ring_sand, upgrade_aquatic elder_chiseled_coralstone, appliede cable_emc_interface.

Usage:
  python -B port/tools/patch_swarm_p2j_core_models_26_4.py --apply <mods_dir_or_jar>...
  python -B port/tools/patch_swarm_p2j_core_models_26_4.py --check <mods_dir_or_jar>...
  python -B port/tools/patch_swarm_p2j_core_models_26_4.py --emit-sources <resources_dir>
Exit code: 0 up to date or applied, 1 pending changes (--check), 2 error.
"""

from __future__ import annotations

import argparse
import io
import json
import os
import struct
import sys
import tempfile
import time
import zipfile
import zlib
from pathlib import Path

CORE_JAR = "oalgocraft-core-1.0.0-mc26.4.jar"
DEFLATE_LEVEL = 6
ENTRY_TIME = (2026, 4, 1, 0, 0, 0)


def _png(rows: list[str], palette: dict[str, tuple[int, int, int, int]]) -> bytes:
    """Encode a tiny RGBA PNG deterministically from an ASCII bitmap."""
    h = len(rows)
    w = len(rows[0])
    raw = bytearray()
    for row in rows:
        raw.append(0)  # filter type 0
        for ch in row:
            raw.extend(palette[ch])

    def chunk(tag: bytes, data: bytes) -> bytes:
        body = tag + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
        + chunk(b"IEND", b"")
    )


EGG_ROWS = [
    "................",
    "................",
    "......OOOO......",
    ".....OgggbO.....",
    "....OgggggbO....",
    "....OgggggbO....",
    "...OggggggbbO...",
    "...OggggggbbO...",
    "...OggggggbbO...",
    "...OgggggbbbO...",
    "...OgggggbbbO...",
    "....OgbbbbbbO...",
    "....OgbbbbbbO...",
    ".....ObbbbbO....",
    "......OOOOO.....",
    "................",
]
EGG_PALETTE = {
    ".": (0, 0, 0, 0),
    "O": (92, 92, 92, 255),
    "g": (226, 226, 226, 255),
    "b": (176, 176, 176, 255),
}
SPOT_ROWS = [
    "................",
    "................",
    "................",
    "................",
    ".....ss.........",
    ".....ss...s.....",
    "..........ss....",
    "....s.....ss....",
    "...ss...........",
    "...ss....ss.....",
    ".........ss.....",
    "......s.........",
    ".....ss..s......",
    "......s.ss......",
    "................",
    "................",
]
SPOT_PALETTE = {".": (0, 0, 0, 0), "s": (255, 255, 255, 255)}


def _json(obj: dict) -> bytes:
    return (json.dumps(obj, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


ASSETS: dict[str, bytes] = {
    "assets/minecraft/models/item/template_spawn_egg.json": _json(
        {
            "parent": "minecraft:item/generated",
            "textures": {
                "layer0": "minecraft:item/spawn_egg",
                "layer1": "minecraft:item/spawn_egg_overlay",
            },
        }
    ),
    "assets/minecraft/models/item/compass.json": _json(
        {"parent": "minecraft:item/generated", "textures": {"layer0": "minecraft:item/compass_16"}}
    ),
    "assets/minecraft/models/item/clock.json": _json(
        {"parent": "minecraft:item/generated", "textures": {"layer0": "minecraft:item/clock_00"}}
    ),
    "assets/minecraft/models/block/chain.json": _json({"parent": "minecraft:block/iron_chain"}),
    "assets/minecraft/models/block/cube_top.json": _json(
        {
            "parent": "minecraft:block/cube",
            "textures": {
                "particle": "#side",
                "down": "#side",
                "up": "#top",
                "north": "#side",
                "east": "#side",
                "south": "#side",
                "west": "#side",
            },
        }
    ),
    "assets/minecraft/models/block/template_farmland.json": _json(
        {
            "parent": "minecraft:block/template_cube_bottom_top_indented",
            "textures": {"bottom": "#dirt", "side": "#dirt", "top": "#top"},
        }
    ),
    "assets/minecraft/textures/item/spawn_egg.png": _png(EGG_ROWS, EGG_PALETTE),
    "assets/minecraft/textures/item/spawn_egg_overlay.png": _png(SPOT_ROWS, SPOT_PALETTE),
}


class PatchError(Exception):
    pass


def atomic_replace(tmp_path: Path, dst_path: Path, retries: int = 10, delay: float = 1.0) -> None:
    last_exc: Exception | None = None
    for attempt in range(retries):
        try:
            os.replace(tmp_path, dst_path)
            return
        except (PermissionError, OSError) as exc:
            last_exc = exc
            if attempt + 1 < retries:
                time.sleep(delay)
    raise PatchError(f"Failed to replace {dst_path.name} after {retries} attempts: {last_exc}") from last_exc


def _matches_entry(name: str, actual: bytes, expected: bytes) -> bool:
    if name.endswith(".json"):
        return actual.replace(b"\r\n", b"\n") == expected.replace(b"\r\n", b"\n")
    return actual == expected


def pending_entries(jar_path: Path) -> list[str]:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        out = []
        for name, data in ASSETS.items():
            if name not in names or not _matches_entry(name, zf.read(name), data):
                out.append(name)
        return out


def write_and_verify_jar(jar_path: Path, todo: list[str]) -> tuple[int, int]:
    orig_size = jar_path.stat().st_size
    fd, tmp_name = tempfile.mkstemp(prefix=jar_path.name + ".", suffix=".tmp", dir=str(jar_path.parent))
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        expected: dict[str, tuple[int, int, int]] = {}
        with zipfile.ZipFile(jar_path, "r") as src, zipfile.ZipFile(
            tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL
        ) as dst:
            todo_set = set(todo)
            for zi in src.infolist():
                if zi.filename in todo_set:
                    continue  # replaced below
                data = src.read(zi.filename)
                ni = zipfile.ZipInfo(zi.filename, date_time=zi.date_time)
                ni.compress_type = zi.compress_type
                ni.external_attr = zi.external_attr
                ni.create_system = zi.create_system
                ni.comment = zi.comment
                ni.extra = zi.extra
                dst.writestr(ni, data, compress_type=zi.compress_type,
                             compresslevel=DEFLATE_LEVEL if zi.compress_type == zipfile.ZIP_DEFLATED else None)
                expected[zi.filename] = (len(data), zlib.crc32(data) & 0xFFFFFFFF, zi.compress_type)
            for name in sorted(todo):
                data = ASSETS[name]
                ni = zipfile.ZipInfo(name, date_time=ENTRY_TIME)
                ni.compress_type = zipfile.ZIP_DEFLATED
                ni.external_attr = 0o644 << 16
                dst.writestr(ni, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL)
                expected[name] = (len(data), zlib.crc32(data) & 0xFFFFFFFF, zipfile.ZIP_DEFLATED)

        with zipfile.ZipFile(tmp_path, "r") as vzf:
            bad = vzf.testzip()
            if bad is not None:
                raise PatchError(f"Corrupt ZIP entry after rewrite: {jar_path.name}::{bad}")
            infos = vzf.infolist()
            if len(infos) != len({i.filename for i in infos}):
                raise PatchError(f"Duplicate entries after rewrite in {jar_path.name}")
            if {i.filename for i in infos} != set(expected):
                raise PatchError(f"Entry set mismatch after rewrite in {jar_path.name}")
            for fn, exp in expected.items():
                vi = vzf.getinfo(fn)
                if (vi.file_size, vi.CRC, vi.compress_type) != exp:
                    raise PatchError(f"Metadata mismatch {jar_path.name}::{fn}")
        new_size = tmp_path.stat().st_size
        atomic_replace(tmp_path, jar_path)
        return orig_size, new_size
    finally:
        tmp_path.unlink(missing_ok=True)


def collect_targets(paths: list[str]) -> list[Path]:
    found: list[Path] = []
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            cand = p / CORE_JAR
            if cand.is_file():
                found.append(cand)
            else:
                raise PatchError(f"Missing target jar: {cand}")
        elif p.is_file() and p.name == CORE_JAR:
            found.append(p)
    return found


def process_jar(jar_path: Path, apply: bool) -> int:
    todo = pending_entries(jar_path)
    if not todo:
        print(f"[OK] {jar_path.name}: up to date ({len(ASSETS)} fallback entries present)")
        return 0
    if apply:
        before, after = write_and_verify_jar(jar_path, todo)
        print(f"[PATCH] {jar_path.name}: {len(todo)} entr(y/ies) written, {before:,} -> {after:,} B ({after - before:+,d} B)")
    else:
        print(f"[PENDING] {jar_path.name}: {len(todo)} entr(y/ies) missing or different")
    return len(todo)


def emit_sources(root: Path) -> int:
    changed = 0
    for name, data in ASSETS.items():
        dst = root / name
        if dst.is_file() and dst.read_bytes() == data:
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(data)
        changed += 1
    print(f"emit-sources: {changed} file(s) written under {root}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Swarm Phase 2j oalgocraft-core fallback model patcher.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--apply", nargs="+", metavar="PATH", help="Mods dir or core jar to patch.")
    group.add_argument("--check", nargs="+", metavar="PATH", help="Mods dir or core jar to check.")
    group.add_argument("--emit-sources", metavar="RESOURCES_DIR", help="Write the same files into a source resources dir.")
    args = parser.parse_args(argv)
    if args.emit_sources:
        return emit_sources(Path(args.emit_sources))
    try:
        targets = collect_targets(args.apply if args.apply else args.check)
        if not targets:
            raise PatchError("No target jars matched.")
        pending = sum(bool(process_jar(jp, bool(args.apply))) for jp in targets)
    except PatchError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    mode = "apply" if args.apply else "check"
    print(f"P2j-CoreModels {mode}: {len(targets)} jar(s), {pending} {'patched' if args.apply else 'pending'}, 0 failed.")
    if not args.apply and pending > 0:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
