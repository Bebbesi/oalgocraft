#!/usr/bin/env python3
"""p3k: Fix Garnished floating mid-air End & Nether vegetation on MC 26.4 (data-only).

Root cause (proven against MC 26.4 ``ProjectedRandomPatchySquare.place`` bytecode & live ``DIM1``):
  - ``garnished-2.1.9.2+26.4.jar`` ported 11 plant patches / bonemeal vegetation spreads to
    MC 26.4's ``minecraft:projected_random_patchy_square`` using a bare ``block`` state provider
    (without ``minecraft:rule_based``).
  - ``ProjectedRandomPatchySquare.place`` loops over a 15x15 square (``size: 7``), projects down
    at most ``max_projection_height`` (3) blocks through air, and then UNCONDITIONALLY calls
    ``level.setBlock(pos, state, 2)`` whenever ``block.getOptionalState(...) != null`` — without
    checking air at ``pos`` or ``canSurvive`` / valid ground below.
  - Combined with ``height_range uniform(above_bottom: 0 .. below_top: 0)`` in
    ``aureate_shrub_placed``, ``patch_barren_roots_placed``, and ``patch_chorus_plant_placed``,
    every End chunk spawned huge 15x15 floating mid-air carpets of ``small_chorus_plant``,
    ``barren_roots``, and ``aureate_shrub`` across Y=12..280 (and similar floating / terrain-
    overwriting patches in the Nether).

Fixes (100% pure stdlib, content-matched, idempotent, deterministic):
  1. Wraps ``"block"`` in all 11 ``data/garnished/worldgen/feature/*.json`` using
     ``minecraft:projected_random_patchy_square`` with MC 26.4's native
     ``minecraft:rule_based`` (no ``fallback`` -> returns ``null`` when predicate fails so
     ``ProjectedRandomPatchySquare`` skips ``setBlock``):
     - 4 End features (``aureate_shrub_configured``, ``patch_barren_roots_configured``,
       ``patch_chorus_plant_configured``, ``end_stone_vegetation_spread``):
       requires ``minecraft:air`` at ``[0,0,0]`` AND ``minecraft:end_stone`` at ``[0,-1,0]``
       (matches ``EndPlantBlock.mayPlaceOn``).
     - 3 Soul Sand Valley features (``patch_sepia_fungus_configured``,
       ``patch_soul_roots_configured``, ``soul_sand_vegetation_spread``):
       requires ``minecraft:air`` at ``[0,0,0]`` AND ``#minecraft:soul_fire_base_blocks`` at
       ``[0,-1,0]`` (matches ``SoulPlantBlock`` / ``SepiaFungusBlock.mayPlaceOn``).
     - 4 Crimson/Warped features (``incandescent_lily_configured``,
       ``pansophical_daisy_configured``, ``crimson_vegetation_spread``,
       ``warped_vegetation_spread``):
       requires ``minecraft:air`` at ``[0,0,0]`` AND (``#minecraft:nylium`` OR
       ``minecraft:soul_soil``) at ``[0,-1,0]`` (matches ``NetherFlowerBlock.mayPlaceOn``).
  2. Replaces ``minecraft:height_range`` (0..383 sky scatter) in the 3 End ``placed_feature``s
     (``aureate_shrub_placed``, ``patch_barren_roots_placed``, ``patch_chorus_plant_placed``)
     with ``rarity_filter (chance=4)`` + ``in_square`` + ``heightmap (MOTION_BLOCKING)`` so End
     vegetation generates naturally on End Stone surfaces instead of empty sky.
  3. Ensures ``minecraft:in_square`` precedes ``height_range`` in the 4 Nether ``placed_feature``s
     (``incandescent_lily_placed``, ``pansophical_daisy_placed``, ``patch_sepia_fungus_placed``,
     ``patch_soul_roots_placed``).

Usage:
  python -B patch_swarm_p3k_garnished_end_nether_vegetation_26_4.py --check <mods_dir_or_jar>...
  python -B patch_swarm_p3k_garnished_end_nether_vegetation_26_4.py --apply <mods_dir_or_jar>...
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

DEFLATE_LEVEL = 6
ENTRY_TIME = (2026, 4, 1, 0, 0, 0)
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)

SENTINEL = "data/garnished/worldgen/placed_feature/patch_chorus_plant_placed.json"

END_GROUND = {
    "type": "minecraft:matching_blocks",
    "offset": [0, -1, 0],
    "blocks": "minecraft:end_stone",
}

SOUL_GROUND = {
    "type": "minecraft:matching_block_tag",
    "offset": [0, -1, 0],
    "tag": "minecraft:soul_fire_base_blocks",
}

NYLIUM_GROUND = {
    "type": "minecraft:any_of",
    "predicates": [
        {
            "type": "minecraft:matching_block_tag",
            "offset": [0, -1, 0],
            "tag": "minecraft:nylium",
        },
        {
            "type": "minecraft:matching_blocks",
            "offset": [0, -1, 0],
            "blocks": "minecraft:soul_soil",
        },
    ],
}

FEATURE_GROUND_PREDICATES = {
    "data/garnished/worldgen/feature/aureate_shrub_configured.json": END_GROUND,
    "data/garnished/worldgen/feature/patch_barren_roots_configured.json": END_GROUND,
    "data/garnished/worldgen/feature/patch_chorus_plant_configured.json": END_GROUND,
    "data/garnished/worldgen/feature/end_stone_vegetation_spread.json": END_GROUND,
    "data/garnished/worldgen/feature/patch_sepia_fungus_configured.json": SOUL_GROUND,
    "data/garnished/worldgen/feature/patch_soul_roots_configured.json": SOUL_GROUND,
    "data/garnished/worldgen/feature/soul_sand_vegetation_spread.json": SOUL_GROUND,
    "data/garnished/worldgen/feature/incandescent_lily_configured.json": NYLIUM_GROUND,
    "data/garnished/worldgen/feature/pansophical_daisy_configured.json": NYLIUM_GROUND,
    "data/garnished/worldgen/feature/crimson_vegetation_spread.json": NYLIUM_GROUND,
    "data/garnished/worldgen/feature/warped_vegetation_spread.json": NYLIUM_GROUND,
}

END_PLACED_FEATURES = (
    "data/garnished/worldgen/placed_feature/aureate_shrub_placed.json",
    "data/garnished/worldgen/placed_feature/patch_barren_roots_placed.json",
    "data/garnished/worldgen/placed_feature/patch_chorus_plant_placed.json",
)

NETHER_PLACED_FEATURES = (
    "data/garnished/worldgen/placed_feature/incandescent_lily_placed.json",
    "data/garnished/worldgen/placed_feature/pansophical_daisy_placed.json",
    "data/garnished/worldgen/placed_feature/patch_sepia_fungus_placed.json",
    "data/garnished/worldgen/placed_feature/patch_soul_roots_placed.json",
)


def dump_json(obj) -> bytes:
    return (json.dumps(obj, indent=2) + "\n").encode("utf-8")


def wrap_rule_based(block_provider: dict, ground_predicate: dict) -> dict:
    return {
        "type": "minecraft:rule_based",
        "rules": [
            {
                "if_true": {
                    "type": "minecraft:all_of",
                    "predicates": [
                        {
                            "type": "minecraft:matching_blocks",
                            "blocks": "minecraft:air",
                        },
                        ground_predicate,
                    ],
                },
                "then": block_provider,
            }
        ],
    }


def plan_garnished(z: zipfile.ZipFile) -> dict[str, bytes]:
    names = set(z.namelist())
    changes: dict[str, bytes] = {}

    for fpath, ground in FEATURE_GROUND_PREDICATES.items():
        if fpath not in names:
            raise RuntimeError(f"missing expected Garnished feature: {fpath}")
        obj = json.loads(z.read(fpath).decode("utf-8-sig"))
        if obj.get("type") != "minecraft:projected_random_patchy_square":
            raise RuntimeError(f"unexpected feature type in {fpath}: {obj.get('type')}")
        blk = obj.get("block")
        if not isinstance(blk, dict):
            raise RuntimeError(f"missing block provider in {fpath}")
        if blk.get("type") != "minecraft:rule_based":
            obj["block"] = wrap_rule_based(blk, ground)
            changes[fpath] = dump_json(obj)

    for ppath in END_PLACED_FEATURES:
        if ppath not in names:
            raise RuntimeError(f"missing expected Garnished End placed_feature: {ppath}")
        obj = json.loads(z.read(ppath).decode("utf-8-sig"))
        placement = obj.get("placement")
        if not isinstance(placement, list):
            raise RuntimeError(f"missing placement list in {ppath}")
        has_height_range = any(isinstance(p, dict) and p.get("type") == "minecraft:height_range" for p in placement)
        has_heightmap = any(isinstance(p, dict) and p.get("type") == "minecraft:heightmap" for p in placement)
        if has_height_range or not has_heightmap:
            rest = [
                p
                for p in placement
                if not (
                    isinstance(p, dict)
                    and p.get("type") in ("minecraft:height_range", "minecraft:in_square", "minecraft:heightmap", "minecraft:rarity_filter")
                )
            ]
            obj["placement"] = [
                {"type": "minecraft:rarity_filter", "chance": 4},
                {"type": "minecraft:in_square"},
                {"type": "minecraft:heightmap", "heightmap": "MOTION_BLOCKING"},
                *rest,
            ]
            changes[ppath] = dump_json(obj)

    for ppath in NETHER_PLACED_FEATURES:
        if ppath not in names:
            raise RuntimeError(f"missing expected Garnished Nether placed_feature: {ppath}")
        obj = json.loads(z.read(ppath).decode("utf-8-sig"))
        placement = obj.get("placement")
        if not isinstance(placement, list):
            raise RuntimeError(f"missing placement list in {ppath}")
        if not any(isinstance(p, dict) and p.get("type") == "minecraft:in_square" for p in placement):
            obj["placement"] = [{"type": "minecraft:in_square"}, *placement]
            changes[ppath] = dump_json(obj)

    return changes


def strip_manifest_digests(raw: bytes) -> bytes:
    text = raw.decode("utf-8").replace("\r\n", "\n")
    unfolded = re.sub(r"\n ", "", text).strip("\n")
    sections = [s for s in re.split(r"\n{2,}", unfolded) if s.strip()]
    out_sections: list[str] = []
    for idx, sec in enumerate(sections):
        lines = [l for l in sec.split("\n") if l]
        if idx == 0:
            kept = [l for l in lines if "-Digest" not in l.split(":", 1)[0]]
            out_sections.append("\r\n".join(kept))
        elif not any("-Digest" in l.split(":", 1)[0] for l in lines):
            out_sections.append("\r\n".join(lines))
    return ("\r\n\r\n".join(out_sections) + "\r\n\r\n").encode("utf-8")


def atomic_replace(src: Path, dst: Path) -> None:
    for attempt in range(8):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if attempt == 7:
                raise
            time.sleep(0.5)


def write_jar(jar: Path, changes: dict[str, bytes]) -> None:
    fd, tmp_name = tempfile.mkstemp(prefix=".p3k_garn_", suffix=".jar", dir=str(jar.parent))
    os.close(fd)
    tmp = Path(tmp_name)
    try:
        expected: list[tuple[str, int, int, int]] = []
        seen: set[str] = set()

        def put(zout, zi, data, ctype):
            zi.compress_type = ctype
            if ctype == zipfile.ZIP_DEFLATED:
                zout.writestr(zi, data, compress_type=ctype, compresslevel=DEFLATE_LEVEL)
            else:
                zout.writestr(zi, data)
            expected.append((zi.filename, len(data), zlib.crc32(data) & 0xFFFFFFFF, ctype))

        with zipfile.ZipFile(jar) as zin, zipfile.ZipFile(tmp, "w") as zout:
            infos = zin.infolist()
            had_sig = any(SIG_RE.match(i.filename) for i in infos)
            for info in infos:
                if SIG_RE.match(info.filename) or info.filename in seen:
                    continue
                seen.add(info.filename)
                data = changes.get(info.filename)
                if data is None:
                    data = zin.read(info.filename)
                    if had_sig and info.filename == "META-INF/MANIFEST.MF":
                        data = strip_manifest_digests(data)
                zi = zipfile.ZipInfo(info.filename, date_time=info.date_time or ENTRY_TIME)
                zi.external_attr = info.external_attr
                stored = info.is_dir() or info.compress_type == zipfile.ZIP_STORED
                put(zout, zi, data, zipfile.ZIP_STORED if stored else zipfile.ZIP_DEFLATED)
            for path in sorted(set(changes) - seen):
                zi = zipfile.ZipInfo(path, date_time=ENTRY_TIME)
                zi.external_attr = 0o644 << 16
                put(zout, zi, changes[path], zipfile.ZIP_DEFLATED)

        with zipfile.ZipFile(tmp) as zv:
            bad = zv.testzip()
            if bad is not None:
                raise RuntimeError(f"testzip failed on {bad}")
            actual = [(i.filename, i.file_size, i.CRC & 0xFFFFFFFF, i.compress_type) for i in zv.infolist()]
            if actual != expected:
                raise RuntimeError("archive entry verification mismatch")
        atomic_replace(tmp, jar)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def collect_targets(paths: list[str]) -> list[Path]:
    out: list[Path] = []
    seen: set[Path] = set()
    for raw in paths:
        p = Path(raw)
        cands = [p] if p.is_file() else (sorted(p.glob("*.jar")) if p.is_dir() else [])
        for cand in cands:
            resolved = cand.resolve()
            if resolved in seen:
                continue
            try:
                with zipfile.ZipFile(cand) as z:
                    if SENTINEL in z.namelist():
                        seen.add(resolved)
                        out.append(cand)
            except zipfile.BadZipFile:
                continue
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--check", action="store_true")
    ap.add_argument("targets", nargs="+", help="mods directory or Garnished jar path(s)")
    args = ap.parse_args()

    jars = collect_targets(args.targets)
    if not jars:
        print(f"ERROR: no Garnished jar found in {args.targets}", file=sys.stderr)
        return 2

    rc = 0
    try:
        for jar in jars:
            with zipfile.ZipFile(jar) as z:
                changes = plan_garnished(z)
            for path, data in changes.items():
                if path.endswith(".json"):
                    json.loads(data)
            if not changes:
                print(f"ALREADY_PATCHED: {jar}")
            elif args.check:
                print(f"UNPATCHED: {jar} ({len(changes)} entries pending)")
                rc = max(rc, 1)
            else:
                write_jar(jar, changes)
                print(f"PATCHED: {jar} ({len(changes)} entries)")
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
