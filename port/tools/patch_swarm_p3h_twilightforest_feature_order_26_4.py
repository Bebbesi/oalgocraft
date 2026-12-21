#!/usr/bin/env python3
"""p3h fix for Twilight Forest Step 9 (vegetal_decoration) feature-order cycle.

Root cause (G2.13 blocker, board #142 / #144 / #146):
  In `twilightforest-26.4.0-4.12-universal.jar`, 8 Twilight Forest biomes that
  share the `[patch_tall_grass, patch_grass_badlands, patch_grass_savanna]`
  prefix in Step 9 (`features[9]`, vegetal_decoration) place
  `minecraft:patch_sugar_cane` immediately after
  `twilightforest:patch_grass_savanna` (index 3, before `mayapple` and trees):
    clearing, dense_forest, dense_mushroom_forest, fire_swamp, forest,
    mushroom_forest, oak_savannah, swamp
  (and `enchanted_forest` likewise places it early at index 1).
  However, `firefly_forest.json` (index 20/23) and `spooky_forest.json`
  (index 14/16) place `minecraft:patch_sugar_cane` at the end after
  `twilightforest:mayapple`, trees, and `minecraft:patch_pumpkin`.
  This forms a 46-feature strongly connected component in Step 9 that crashes
  vanilla `FeatureSorter.buildFeaturesPerStep` / `ChunkStatusTasks.generateFeatures`
  with `IllegalStateException: Feature order cycle found` (or triggers Biolith
  cycle-recovery warnings when Biolith is installed).

Fix (idempotent, deterministic, content-matched, pure stdlib):
  1. In every `data/twilightforest/worldgen/biome/*.json` whose Step 9 list
     contains both `twilightforest:patch_grass_savanna` and
     `minecraft:patch_sugar_cane` out of canonical order, moves
     `minecraft:patch_sugar_cane` to immediately after
     `twilightforest:patch_grass_savanna` (preserving the exact multiset of
     features — zero features added or removed).
  2. Verifies via Kahn's topological sort across ALL Twilight Forest biomes and
     ALL generation steps that the resulting feature dependency graph is 100%
     strictly acyclic (0 cycles), both before and after writing the jar.

Usage:
  python -B port/tools/patch_swarm_p3h_twilightforest_feature_order_26_4.py --apply <mods_dir_or_jar>...
  python -B port/tools/patch_swarm_p3h_twilightforest_feature_order_26_4.py --check <mods_dir_or_jar>...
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

BIOME_PREFIX = "data/twilightforest/worldgen/biome/"
MARKER_BIOMES = (
    BIOME_PREFIX + "oak_savannah.json",
    BIOME_PREFIX + "spooky_forest.json",
    BIOME_PREFIX + "firefly_forest.json",
)
STEP_VEGETAL_DECORATION = 9
ANCHOR_FEATURE = "twilightforest:patch_grass_savanna"
MOVED_FEATURE = "minecraft:patch_sugar_cane"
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


def is_twilightforest_jar(jar_path: Path) -> bool:
    if not jar_path.is_file() or jar_path.suffix.lower() != ".jar":
        return False
    try:
        with zipfile.ZipFile(jar_path, "r") as z:
            names = set(z.namelist())
            return all(m in names for m in MARKER_BIOMES)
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
            if is_twilightforest_jar(c):
                seen.add(rc)
                out.append(c)
    return out


def find_feature_cycles(biomes: dict[str, dict]) -> dict[int, list[str]]:
    """Run Kahn's topological sort per generation step across all biome JSONs."""
    max_steps = max((len(d.get("features", [])) for d in biomes.values()), default=0)
    cycles: dict[int, list[str]] = {}
    for step in range(max_steps):
        adj: dict[str, set[str]] = defaultdict(set)
        indeg: dict[str, int] = {}
        for _, data in sorted(biomes.items()):
            feats = data.get("features", [])
            if step >= len(feats):
                continue
            step_list = feats[step]
            if not isinstance(step_list, list):
                continue
            for feat in step_list:
                if isinstance(feat, str):
                    indeg.setdefault(feat, 0)
            for idx in range(len(step_list) - 1):
                u, v = step_list[idx], step_list[idx + 1]
                if isinstance(u, str) and isinstance(v, str):
                    if u == v:
                        adj[u].add(v)
                    elif v not in adj[u]:
                        adj[u].add(v)
                        indeg[v] = indeg.get(v, 0) + 1
        # Include self-loops in indegree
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
            remaining = sorted(n for n, deg in indeg.items() if deg > 0)
            cycles[step] = remaining
    return cycles


def patch_biome_step9(raw: bytes) -> tuple[bytes | None, dict]:
    """Reorder MOVED_FEATURE immediately after ANCHOR_FEATURE in Step 9 if needed."""
    text = raw.decode("utf-8")
    data = json.loads(text)
    feats = data.get("features")
    if not isinstance(feats, list) or len(feats) <= STEP_VEGETAL_DECORATION:
        return None, data
    step9 = feats[STEP_VEGETAL_DECORATION]
    if not isinstance(step9, list):
        return None, data
    if ANCHOR_FEATURE not in step9 or MOVED_FEATURE not in step9:
        return None, data

    anchor_idx = step9.index(ANCHOR_FEATURE)
    moved_idx = step9.index(MOVED_FEATURE)
    if moved_idx == anchor_idx + 1:
        return None, data

    before_counts = Counter(step9)
    new_step9 = [f for f in step9 if f != MOVED_FEATURE]
    new_anchor_idx = new_step9.index(ANCHOR_FEATURE)
    count = before_counts[MOVED_FEATURE]
    for offset in range(count):
        new_step9.insert(new_anchor_idx + 1 + offset, MOVED_FEATURE)

    if Counter(new_step9) != before_counts or len(new_step9) != len(step9):
        raise RuntimeError("Feature multiset invariant violated during Step 9 reorder")

    feats[STEP_VEGETAL_DECORATION] = new_step9
    is_pretty = "\n" in text
    if is_pretty:
        rendered = json.dumps(data, indent=2, ensure_ascii=False)
        if text.endswith("\n"):
            rendered += "\n"
    else:
        rendered = json.dumps(data, separators=(",", ":"), ensure_ascii=False)
    return rendered.encode("utf-8"), data


def load_biomes_from_zip(zf: zipfile.ZipFile) -> dict[str, dict]:
    biomes: dict[str, dict] = {}
    for name in sorted(zf.namelist()):
        if name.startswith(BIOME_PREFIX) and name.endswith(".json"):
            biomes[name] = json.loads(zf.read(name).decode("utf-8"))
    return biomes


def process_jar(jar_path: Path, apply: bool) -> int:
    replacements: dict[str, bytes] = {}
    post_biomes: dict[str, dict] = {}
    notes: list[str] = []

    with zipfile.ZipFile(jar_path, "r") as z:
        biome_entries = sorted(
            n for n in z.namelist() if n.startswith(BIOME_PREFIX) and n.endswith(".json")
        )
        if not biome_entries:
            raise RuntimeError(f"No Twilight Forest biome JSON entries found in {jar_path}")
        for entry in biome_entries:
            patched_bytes, post_data = patch_biome_step9(z.read(entry))
            post_biomes[entry] = post_data
            if patched_bytes is not None:
                replacements[entry] = patched_bytes
                notes.append(f"step9_order:{Path(entry).stem}")

    post_cycles = find_feature_cycles(post_biomes)
    if post_cycles:
        detail = ", ".join(f"step {s} ({len(nodes)} nodes)" for s, nodes in sorted(post_cycles.items()))
        raise RuntimeError(f"Unresolved Twilight Forest feature-order cycle(s): {detail}")

    if not replacements:
        print(f"ALREADY_PATCHED: {jar_path} (biomes={len(post_biomes)}, cycles=0)")
        return 0
    if not apply:
        print(f"UNPATCHED: {jar_path} ({', '.join(notes)})")
        return 1

    out_fd, out_name = tempfile.mkstemp(prefix=".p3h_tffo_", suffix=".jar", dir=str(jar_path.parent))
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
            written_biomes = load_biomes_from_zip(zv)
            written_cycles = find_feature_cycles(written_biomes)
            if written_cycles:
                raise RuntimeError(f"Post-write verification detected cycles: {written_cycles}")

        atomic_replace(out_path, jar_path)
        print(f"PATCHED: {jar_path} ({', '.join(notes)}; biomes={len(post_biomes)}, cycles=0)")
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
    ap.add_argument("targets", nargs="+", help="mods directory or Twilight Forest jar path(s)")
    args = ap.parse_args()

    targets = collect_targets(args.targets)
    if not targets:
        print(f"ERROR: No Twilight Forest jars found in {args.targets}", file=sys.stderr)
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
