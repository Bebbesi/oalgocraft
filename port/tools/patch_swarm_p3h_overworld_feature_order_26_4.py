#!/usr/bin/env python3
"""p3h fix for Overworld & Ad Astra feature-order cycles (Atmospheric, BloomingNature, Ad Astra).

Root causes (board #161 / #181 / #182 / #195 / #197 — 21 live Biolith Overworld
cycle recoveries, hidden Step 2 `tconstruct:earth_geode` cycle, Atmospheric
`hot_springs` cycle, and Ad Astra Step 7 cross-planet cycle):
  1. `atmospheric-26.4-7.1.1.jar`:
     - `rainforest.json` and `sparse_rainforest.json` place `minecraft:seagrass_swamp`
       at index 1 in Step 9 (`vegetal_decoration`) BEFORE `patch_tall_grass` ..
       `patch_sugar_cane`, contradicting vanilla MC 26.4 (`minecraft:swamp`,
       `minecraft:mangrove_swamp`) and Biomes O' Plenty (`bayou`, `rainforest`,
       `fungal_jungle`).
     - `hot_springs.json` places `brown_mushroom_normal`, `red_mushroom_normal`,
       `patch_pumpkin`, and `patch_sugar_cane` BEFORE `patch_large_fern` ..
       `red_mushroom_old_growth`, contradicting vanilla MC 26.4
       `minecraft:old_growth_spruce_taiga` and `atmospheric:rainforest`.
  2. `letsdo-bloomingnature-neoforge-26.4-1.1.15.jar`:
     - `marshland.json` places `minecraft:seagrass_swamp` at index 1 in Step 9
       BEFORE `patch_dead_bush`, `patch_waterlily`, `patch_sugar_cane_swamp`,
       and `patch_pumpkin`, contradicting vanilla MC 26.4 `minecraft:swamp`.
     - All 16 `data/bloomingnature/worldgen/biome/*.json` biomes embed
       `bloomingnature:*` features in Step 2 (`local_modifications`) and Step 9
       (`vegetal_decoration`) directly inside the base biome JSONs, while
       `data/bloomingnature/neoforge/biome_modifier/additions_*.json` appends
       24 of those exact same `bloomingnature:*` features to vanilla biomes via
       `neoforge:add_features`. Because third-party modifiers (`environmental`,
       `farm_and_charm`, `culturaldelights`, `upgrade_aquatic`, `tconstruct`)
       run between base biome JSONs and BloomingNature's modifiers, every
       shared feature creates cross-mod cycles in Step 2 and Step 9.
  3. `adastra-26.4-1.16.26-neoforge.jar`:
     - `mercury_deltas.json` places `minecraft:basalt_blobs` before
       `minecraft:spring_lava` in Step 7 (`underground_decoration`), reversing
       `infernal_venus_barrens.json` (`spring_lava -> basalt_blobs`).

Fixes (idempotent, deterministic, content-matched, pure stdlib):
  1. In `atmospheric`:
     - Reorders `minecraft:seagrass_swamp` immediately after
       `minecraft:patch_sugar_cane` in `rainforest.json` and
       `sparse_rainforest.json`.
     - Reorders `[brown_mushroom_normal, red_mushroom_normal, patch_pumpkin,
       patch_sugar_cane]` immediately after `minecraft:red_mushroom_old_growth`
       in `hot_springs.json`.
  2. In `letsdo-bloomingnature`:
     - Reorders `minecraft:seagrass_swamp` immediately after
       `minecraft:patch_pumpkin` in `marshland.json`.
     - Moves `bloomingnature:*` features in Step 2 and Step 9 out of the 16
       base biome JSONs into `data/bloomingnature/neoforge/biome_modifier/
       additions_00_bn_<biome>_{local_modifications,vegetal_decoration}.json`
       (`neoforge:add_features`), preserving 100% of each biome's feature set
       and internal relative ordering while placing them in the exact same
       mod modifier pass (before `additions_wild_vines`).
  3. In `adastra` (strictly commutative with Wave 1 `p3f_adastra_recipes_biomes`,
     Wave 2 `p3g_adastra_toml_create_ponder`, and `p3g_adastra_jei_and_fluid_cap`):
     - Reorders `minecraft:basalt_blobs` immediately after
       `minecraft:spring_lava` in `mercury_deltas.json` Step 7.
  4. Built-in Kahn's topological sort and exact multiset invariants verify
     0 cycles and 0 added/dropped features before and after writing every jar.

Usage:
  python -B port/tools/patch_swarm_p3h_overworld_feature_order_26_4.py --apply <mods_dir_or_jar>...
  python -B port/tools/patch_swarm_p3h_overworld_feature_order_26_4.py --check <mods_dir_or_jar>...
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
from collections import Counter, defaultdict, deque
from pathlib import Path

ATMO_PREFIX = "data/atmospheric/worldgen/biome/"
ATMO_MARKERS = (
    ATMO_PREFIX + "rainforest.json",
    ATMO_PREFIX + "sparse_rainforest.json",
    ATMO_PREFIX + "hot_springs.json",
)
ATMO_SEAGRASS_BIOMES = (
    ATMO_PREFIX + "rainforest.json",
    ATMO_PREFIX + "sparse_rainforest.json",
)
ATMO_HOT_SPRINGS = ATMO_PREFIX + "hot_springs.json"
ATMO_HOT_SPRINGS_TAIL = (
    "minecraft:brown_mushroom_normal",
    "minecraft:red_mushroom_normal",
    "minecraft:patch_pumpkin",
    "minecraft:patch_sugar_cane",
)

BN_BIOME_PREFIX = "data/bloomingnature/worldgen/biome/"
BN_BM_PREFIX = "data/bloomingnature/neoforge/biome_modifier/"
BN_MARKERS = (
    BN_BIOME_PREFIX + "marshland.json",
    BN_BM_PREFIX + "additions_plains.json",
)
BN_MARSHLAND = BN_BIOME_PREFIX + "marshland.json"
BN_MOVED_STEPS = (
    (2, "local_modifications"),
    (9, "vegetal_decoration"),
)

AA_BIOME_PREFIX = "data/ad_astra/worldgen/biome/"
AA_MARKERS = (
    AA_BIOME_PREFIX + "mercury_deltas.json",
    AA_BIOME_PREFIX + "infernal_venus_barrens.json",
)
AA_MERCURY_DELTAS = AA_BIOME_PREFIX + "mercury_deltas.json"
STEP_BY_NAME = {
    "raw_generation": 0,
    "lakes": 1,
    "local_modifications": 2,
    "underground_structures": 3,
    "surface_structures": 4,
    "strongholds": 5,
    "underground_ores": 6,
    "underground_decoration": 7,
    "fluid_springs": 8,
    "vegetal_decoration": 9,
    "top_layer_modification": 10,
}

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


def render_json(data: dict, original_text: str | None = None) -> bytes:
    if original_text is None or "\n" in original_text:
        out = json.dumps(data, indent=2, ensure_ascii=False)
        if original_text is None or original_text.endswith("\n"):
            out += "\n"
        return out.encode("utf-8")
    return json.dumps(data, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def find_feature_cycles(biome_features: dict[str, list[list[str]]]) -> dict[int, list[str]]:
    max_steps = max((len(f) for f in biome_features.values()), default=0)
    cycles: dict[int, list[str]] = {}
    for step in range(max_steps):
        adj: dict[str, set[str]] = defaultdict(set)
        indeg: dict[str, int] = {}
        for _, feats in sorted(biome_features.items()):
            if step >= len(feats):
                continue
            lst = feats[step]
            for feat in lst:
                if isinstance(feat, str):
                    indeg.setdefault(feat, 0)
            for idx in range(len(lst) - 1):
                u, v = lst[idx], lst[idx + 1]
                if isinstance(u, str) and isinstance(v, str):
                    if u == v:
                        adj[u].add(v)
                    elif v not in adj[u]:
                        adj[u].add(v)
                        indeg[v] = indeg.get(v, 0) + 1
        for u, nbrs in adj.items():
            if u in nbrs:
                indeg[u] = indeg.get(u, 0) + 1

        q = deque(sorted(n for n, deg in indeg.items() if deg == 0))
        visited = 0
        while q:
            u = q.popleft()
            visited += 1
            for v in sorted(adj.get(u, ())):
                indeg[v] -= 1
                if indeg[v] == 0:
                    q.append(v)
        if visited != len(indeg):
            cycles[step] = sorted(n for n, deg in indeg.items() if deg > 0)
    return cycles


def move_block_after(step_list: list[str], items: tuple[str, ...], anchor: str) -> list[str] | None:
    if anchor not in step_list or not all(it in step_list for it in items):
        return None
    item_set = set(items)
    anchor_idx = step_list.index(anchor)
    # Check if already placed immediately after anchor in exact order
    after_slice = step_list[anchor_idx + 1 : anchor_idx + 1 + len(items)]
    if tuple(after_slice) == items and all(step_list.count(it) == 1 for it in items):
        return None

    before_counts = Counter(step_list)
    new_list = [f for f in step_list if f not in item_set]
    new_anchor_idx = new_list.index(anchor)
    insert_items: list[str] = []
    for it in items:
        insert_items.extend([it] * before_counts[it])
    for offset, it in enumerate(insert_items):
        new_list.insert(new_anchor_idx + 1 + offset, it)

    if Counter(new_list) != before_counts or len(new_list) != len(step_list):
        raise RuntimeError("Feature multiset invariant violated during reorder")
    return new_list


def classify_jar(jar_path: Path) -> str | None:
    if not jar_path.is_file() or jar_path.suffix.lower() != ".jar":
        return None
    try:
        with zipfile.ZipFile(jar_path, "r") as z:
            names = set(z.namelist())
            if all(m in names for m in ATMO_MARKERS):
                return "atmospheric"
            if all(m in names for m in BN_MARKERS):
                return "bloomingnature"
            if all(m in names for m in AA_MARKERS):
                return "adastra"
            return None
    except zipfile.BadZipFile:
        return None


def collect_targets(paths: list[str]) -> list[tuple[Path, str]]:
    out: list[tuple[Path, str]] = []
    seen: set[Path] = set()
    for raw in paths:
        p = Path(raw)
        cands = [p] if p.is_file() else (sorted(p.glob("*.jar")) if p.is_dir() else [])
        for c in cands:
            rc = c.resolve()
            if rc in seen:
                continue
            kind = classify_jar(c)
            if kind is not None:
                seen.add(rc)
                out.append((c, kind))
    return out


def plan_atmospheric(zf: zipfile.ZipFile) -> tuple[dict[str, bytes], dict[str, bytes], list[str], dict[str, list[list[str]]]]:
    replacements: dict[str, bytes] = {}
    additions: dict[str, bytes] = {}
    notes: list[str] = []
    post_feats: dict[str, list[list[str]]] = {}

    for entry in sorted(n for n in zf.namelist() if n.startswith(ATMO_PREFIX) and n.endswith(".json")):
        orig_text = zf.read(entry).decode("utf-8")
        data = json.loads(orig_text)
        feats = data.get("features", [])
        changed = False
        if isinstance(feats, list) and len(feats) > 9 and isinstance(feats[9], list):
            if entry in ATMO_SEAGRASS_BIOMES:
                reordered = move_block_after(feats[9], ("minecraft:seagrass_swamp",), "minecraft:patch_sugar_cane")
                if reordered is not None:
                    feats[9] = reordered
                    changed = True
                    notes.append(f"atmo_seagrass:{Path(entry).stem}")
            elif entry == ATMO_HOT_SPRINGS:
                reordered = move_block_after(feats[9], ATMO_HOT_SPRINGS_TAIL, "minecraft:red_mushroom_old_growth")
                if reordered is not None:
                    feats[9] = reordered
                    changed = True
                    notes.append("atmo_hot_springs_step9")
        if changed:
            replacements[entry] = render_json(data, orig_text)
        post_feats[entry] = [list(s) if isinstance(s, list) else [] for s in feats]

    return replacements, additions, notes, post_feats


def verify_atmospheric_zip(zf: zipfile.ZipFile) -> None:
    biome_feats: dict[str, list[list[str]]] = {}
    for entry in sorted(n for n in zf.namelist() if n.startswith(ATMO_PREFIX) and n.endswith(".json")):
        data = json.loads(zf.read(entry).decode("utf-8"))
        biome_feats[entry] = [list(s) if isinstance(s, list) else [] for s in data.get("features", [])]
    cycles = find_feature_cycles(biome_feats)
    if cycles:
        raise RuntimeError(f"Atmospheric post-write cycle(s): {cycles}")


def plan_bloomingnature(zf: zipfile.ZipFile) -> tuple[dict[str, bytes], dict[str, bytes], list[str], dict[str, list[list[str]]]]:
    replacements: dict[str, bytes] = {}
    additions: dict[str, bytes] = {}
    notes: list[str] = []
    existing_names = set(zf.namelist())
    post_feats: dict[str, list[list[str]]] = {}
    bm_additions_by_biome: dict[str, dict[int, list[str]]] = defaultdict(lambda: defaultdict(list))

    # Load existing biome modifiers in jar first for post-check simulation
    existing_bms: list[tuple[str, dict]] = []
    for entry in sorted(n for n in existing_names if n.startswith(BN_BM_PREFIX) and n.endswith(".json")):
        existing_bms.append((entry, json.loads(zf.read(entry).decode("utf-8"))))

    for entry in sorted(n for n in existing_names if n.startswith(BN_BIOME_PREFIX) and n.endswith(".json")):
        orig_text = zf.read(entry).decode("utf-8")
        data = json.loads(orig_text)
        feats = data.get("features", [])
        biome_stem = Path(entry).stem
        biome_id = f"bloomingnature:{biome_stem}"
        changed = False

        if entry == BN_MARSHLAND and isinstance(feats, list) and len(feats) > 9 and isinstance(feats[9], list):
            reordered = move_block_after(feats[9], ("minecraft:seagrass_swamp",), "minecraft:patch_pumpkin")
            if reordered is not None:
                feats[9] = reordered
                changed = True
                notes.append("bn_marshland_seagrass")

        if isinstance(feats, list):
            for step_idx, step_name in BN_MOVED_STEPS:
                if step_idx >= len(feats) or not isinstance(feats[step_idx], list):
                    continue
                step_list = feats[step_idx]
                bn_only = [f for f in step_list if isinstance(f, str) and f.startswith("bloomingnature:")]
                if not bn_only:
                    continue
                kept = [f for f in step_list if not (isinstance(f, str) and f.startswith("bloomingnature:"))]
                if Counter(kept + bn_only) != Counter(step_list):
                    raise RuntimeError(f"Multiset mismatch splitting {entry} step {step_idx}")
                feats[step_idx] = kept
                changed = True

                bm_entry = f"{BN_BM_PREFIX}additions_00_bn_{biome_stem}_{step_name}.json"
                bm_doc = {
                    "type": "neoforge:add_features",
                    "biomes": biome_id,
                    "features": bn_only,
                    "step": step_name,
                }
                bm_bytes = render_json(bm_doc)
                if bm_entry in existing_names:
                    if zf.read(bm_entry) != bm_bytes:
                        replacements[bm_entry] = bm_bytes
                else:
                    additions[bm_entry] = bm_bytes
                bm_additions_by_biome[biome_id][step_idx].extend(bn_only)
                notes.append(f"bn_bm:{biome_stem}:s{step_idx}")

        if changed:
            replacements[entry] = render_json(data, orig_text)
        post_feats[biome_id] = [list(s) if isinstance(s, list) else [] for s in feats]

    # Simulate combined BloomingNature biome + BloomingNature BM graph
    combined = {bid: [list(s) for s in flist] for bid, flist in post_feats.items()}
    sim_bms: list[tuple[str, dict]] = []
    for entry, doc in existing_bms:
        if entry in replacements:
            sim_bms.append((entry, json.loads(replacements[entry].decode("utf-8"))))
        else:
            sim_bms.append((entry, doc))
    for entry, raw in sorted(additions.items()):
        sim_bms.append((entry, json.loads(raw.decode("utf-8"))))
    sim_bms.sort(key=lambda x: x[0])

    for _, doc in sim_bms:
        if doc.get("type") != "neoforge:add_features":
            continue
        st = STEP_BY_NAME.get(doc.get("step", ""))
        if st is None:
            continue
        b_spec = doc.get("biomes")
        targets = [b_spec] if isinstance(b_spec, str) and not b_spec.startswith("#") else (
            b_spec if isinstance(b_spec, list) else []
        )
        fs = doc.get("features", [])
        if isinstance(fs, str):
            fs = [fs]
        for bid in targets:
            if bid in combined:
                while len(combined[bid]) <= st:
                    combined[bid].append([])
                for f in fs:
                    if f not in combined[bid][st]:
                        combined[bid][st].append(f)

    return replacements, additions, notes, combined


def verify_bloomingnature_zip(zf: zipfile.ZipFile) -> None:
    _, _, _, combined = plan_bloomingnature(zf)
    # After patching, no base biome JSON should still hold bloomingnature:* in Step 2 or Step 9
    for entry in sorted(n for n in zf.namelist() if n.startswith(BN_BIOME_PREFIX) and n.endswith(".json")):
        data = json.loads(zf.read(entry).decode("utf-8"))
        feats = data.get("features", [])
        for step_idx, _ in BN_MOVED_STEPS:
            if step_idx < len(feats) and any(
                isinstance(f, str) and f.startswith("bloomingnature:") for f in feats[step_idx]
            ):
                raise RuntimeError(f"Unmoved bloomingnature feature remained in {entry} step {step_idx}")
    cycles = find_feature_cycles(combined)
    if cycles:
        raise RuntimeError(f"BloomingNature post-write cycle(s): {cycles}")


def plan_adastra(zf: zipfile.ZipFile) -> tuple[dict[str, bytes], dict[str, bytes], list[str], dict[str, list[list[str]]]]:
    replacements: dict[str, bytes] = {}
    additions: dict[str, bytes] = {}
    notes: list[str] = []
    post_feats: dict[str, list[list[str]]] = {}

    for entry in sorted(n for n in zf.namelist() if n.startswith(AA_BIOME_PREFIX) and n.endswith(".json")):
        orig_text = zf.read(entry).decode("utf-8")
        data = json.loads(orig_text)
        feats = data.get("features", [])
        if entry == AA_MERCURY_DELTAS and isinstance(feats, list) and len(feats) > 7 and isinstance(feats[7], list):
            reordered = move_block_after(feats[7], ("minecraft:basalt_blobs",), "minecraft:spring_lava")
            if reordered is not None:
                feats[7] = reordered
                replacements[entry] = render_json(data, orig_text)
                notes.append("adastra_mercury_deltas_step7")
        post_feats[entry] = [list(s) if isinstance(s, list) else [] for s in feats]

    return replacements, additions, notes, post_feats


def verify_adastra_zip(zf: zipfile.ZipFile) -> None:
    biome_feats: dict[str, list[list[str]]] = {}
    for entry in sorted(n for n in zf.namelist() if n.startswith(AA_BIOME_PREFIX) and n.endswith(".json")):
        data = json.loads(zf.read(entry).decode("utf-8"))
        biome_feats[entry] = [list(s) if isinstance(s, list) else [] for s in data.get("features", [])]
    cycles = find_feature_cycles(biome_feats)
    if cycles:
        raise RuntimeError(f"Ad Astra post-write cycle(s): {cycles}")


def process_jar(jar_path: Path, kind: str, apply: bool) -> int:
    with zipfile.ZipFile(jar_path, "r") as z:
        if kind == "atmospheric":
            replacements, additions, notes, sim_feats = plan_atmospheric(z)
        elif kind == "bloomingnature":
            replacements, additions, notes, sim_feats = plan_bloomingnature(z)
        else:
            replacements, additions, notes, sim_feats = plan_adastra(z)

    cycles = find_feature_cycles(sim_feats)
    if cycles:
        detail = ", ".join(f"step {s} ({len(nodes)} nodes)" for s, nodes in sorted(cycles.items()))
        raise RuntimeError(f"Unresolved {kind} feature-order cycle(s): {detail}")

    if not replacements and not additions:
        print(f"ALREADY_PATCHED: {jar_path} (kind={kind}, cycles=0)")
        return 0
    if not apply:
        print(f"UNPATCHED: {jar_path} (kind={kind}, changes={len(replacements)+len(additions)}: {', '.join(notes[:8])}{'...' if len(notes)>8 else ''})")
        return 1

    out_fd, out_name = tempfile.mkstemp(prefix=f".p3h_owfo_{kind[:4]}_", suffix=".jar", dir=str(jar_path.parent))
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

            for new_name, new_data in sorted(additions.items()):
                if new_name in seen:
                    continue
                seen.add(new_name)
                zi = zipfile.ZipInfo(new_name, date_time=ENTRY_TIME)
                zi.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(zi, new_data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL)
                meta_expected.append((zi.filename, len(new_data), zlib.crc32(new_data) & 0xFFFFFFFF, zipfile.ZIP_DEFLATED))

        with zipfile.ZipFile(out_path, "r") as zv:
            bad = zv.testzip()
            if bad is not None:
                raise RuntimeError(f"testzip failed on {bad}")
            actual = [(i.filename, i.file_size, i.CRC & 0xFFFFFFFF, i.compress_type) for i in zv.infolist()]
            if actual != meta_expected:
                raise RuntimeError("Archive entry verification mismatch")
            if kind == "atmospheric":
                verify_atmospheric_zip(zv)
            elif kind == "bloomingnature":
                verify_bloomingnature_zip(zv)
            else:
                verify_adastra_zip(zv)

        atomic_replace(out_path, jar_path)
        print(f"PATCHED: {jar_path} (kind={kind}, modified={len(replacements)}, added={len(additions)}, cycles=0)")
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
    ap.add_argument("targets", nargs="+", help="mods directory or Atmospheric / BloomingNature / Ad Astra jar path(s)")
    args = ap.parse_args()

    targets = collect_targets(args.targets)
    if not targets:
        print(f"ERROR: No Atmospheric, BloomingNature, or Ad Astra jars found in {args.targets}", file=sys.stderr)
        return 2

    try:
        rc = 0
        for jar_path, kind in targets:
            r = process_jar(jar_path, kind, args.apply)
            if r > rc:
                rc = r
        return rc
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
