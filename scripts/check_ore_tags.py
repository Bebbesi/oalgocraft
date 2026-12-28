#!/usr/bin/env python3
"""Validate c:ores_in_ground/* block tags across mod JARs and kubejs/data/ for stone-variant conflicts.

Almost Unified errors during boot and /reload whenever a single ore block belongs to two mutually exclusive
stone variant tags (for example `creatingspace:deepslate_nickel_ore` listed in both
`c:ores_in_ground/stone` and `c:ores_in_ground/deepslate`).

Usage:
  python scripts/check_ore_tags.py [--mods DIR] [--kubejs DIR]
"""
from __future__ import annotations

import argparse
import io
import json
import re
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STONE_VARIANTS = ("stone", "andesite", "deepslate", "diorite", "granite", "netherrack", "end_stone")
TAG_RE = re.compile(
    r"^data/c/tags/blocks?/ores_in_ground/(" + "|".join(STONE_VARIANTS) + r")\.json$"
)
# Obvious naming mismatches even if only one variant file was loaded.
NAME_VARIANT_HINTS = (
    ("deepslate", ("deepslate_", "_deepslate")),
    ("netherrack", ("netherrack_", "nether_")),
    ("end_stone", ("end_stone_", "endstone_")),
)
# Upstream single-block ores intentionally tagged in both stone and deepslate that are not unified by Almost Unified.
KNOWN_UPSTREAM_DUAL_GROUND_ORES = frozenset({
    "forbidden_arcanus:stella_arcanum",
})


def _extract_block_ids(raw_bytes: bytes) -> tuple[bool, set[str]]:
    data = json.loads(raw_bytes.decode("utf-8-sig"))
    if not isinstance(data, dict):
        return False, set()
    replace = bool(data.get("replace", False))
    ids: set[str] = set()
    for entry in data.get("values", []):
        val = entry if isinstance(entry, str) else (entry.get("id", "") if isinstance(entry, dict) else "")
        if not val or val.startswith("#"):
            continue
        ids.add(val)
    return replace, ids


def _scan_zip_tags(
    zf: zipfile.ZipFile,
    label: str,
    by_variant: dict[str, dict[str, set[str]]],
    depth: int = 0,
) -> None:
    names = zf.namelist()
    name_set = set(names)
    for name in names:
        m = TAG_RE.match(name)
        if not m:
            continue
        variant = m.group(1)
        try:
            _replace, ids = _extract_block_ids(zf.read(name))
        except (ValueError, UnicodeDecodeError):
            continue
        for block_id in ids:
            by_variant.setdefault(variant, {}).setdefault(block_id, set()).add(f"{label}!{name}")

    if depth >= 2:
        return
    nested_paths: list[str] = []
    if "META-INF/jarjar/metadata.json" in name_set:
        try:
            jj = json.loads(zf.read("META-INF/jarjar/metadata.json").decode("utf-8", "replace"))
            if isinstance(jj, dict):
                nested_paths = [
                    e["path"] for e in jj.get("jars", [])
                    if isinstance(e, dict) and isinstance(e.get("path"), str) and e["path"] in name_set
                ]
        except (ValueError, UnicodeDecodeError):
            pass
    else:
        nested_paths = [n for n in names if n.startswith("META-INF/jarjar/") and n.endswith(".jar")]

    for nested_name in nested_paths:
        try:
            with zipfile.ZipFile(io.BytesIO(zf.read(nested_name))) as nested:
                _scan_zip_tags(nested, f"{label}!{nested_name}", by_variant, depth + 1)
        except (zipfile.BadZipFile, OSError, KeyError):
            continue


def _scan_dir_tags(
    data_dir: Path,
    by_variant: dict[str, dict[str, set[str]]],
) -> None:
    if not data_dir.is_dir():
        return
    for folder_name in ("block", "blocks"):
        base = data_dir / "c" / "tags" / folder_name / "ores_in_ground"
        if not base.is_dir():
            continue
        for variant in STONE_VARIANTS:
            tag_file = base / f"{variant}.json"
            if not tag_file.is_file():
                continue
            try:
                replace, ids = _extract_block_ids(tag_file.read_bytes())
            except (ValueError, OSError):
                continue
            rel = tag_file.relative_to(data_dir).as_posix()
            if replace:
                by_variant[variant] = {}
            for block_id in ids:
                by_variant.setdefault(variant, {}).setdefault(block_id, set()).add(f"data/{rel}")


def find_conflicts(mods_dir: Path | None = None, kubejs_data_dir: Path | None = None) -> list[str]:
    """Return human-readable conflict errors for c:ores_in_ground/* stone variant tags."""
    by_variant: dict[str, dict[str, set[str]]] = {}

    if mods_dir is not None and mods_dir.is_dir():
        for jar_path in sorted(mods_dir.glob("*.jar")):
            try:
                with zipfile.ZipFile(jar_path) as zf:
                    _scan_zip_tags(zf, jar_path.name, by_variant)
            except (zipfile.BadZipFile, OSError):
                continue

    if kubejs_data_dir is not None:
        _scan_dir_tags(kubejs_data_dir, by_variant)

    block_variants: dict[str, dict[str, set[str]]] = {}
    for variant, blocks in by_variant.items():
        for block_id, sources in blocks.items():
            block_variants.setdefault(block_id, {}).setdefault(variant, set()).update(sources)

    errors: list[str] = []
    for block_id in sorted(block_variants):
        variants = sorted(block_variants[block_id])
        if len(variants) > 1:
            if block_id in KNOWN_UPSTREAM_DUAL_GROUND_ORES:
                continue
            detail = ", ".join(
                f"c:ores_in_ground/{v} ({', '.join(sorted(block_variants[block_id][v]))})"
                for v in variants
            )
            errors.append(f"ores_in_ground conflict: {block_id} is bound to multiple stone variant tags: {detail}")
            continue
        only_variant = variants[0]
        path_part = block_id.split(":", 1)[-1].lower()
        if only_variant == "stone":
            for expected_variant, tokens in NAME_VARIANT_HINTS:
                if any(tok in path_part for tok in tokens):
                    srcs = ", ".join(sorted(block_variants[block_id][only_variant]))
                    errors.append(
                        f"ores_in_ground mismatch: {block_id} looks like {expected_variant} "
                        f"but is listed in c:ores_in_ground/stone ({srcs})"
                    )
                    break
    return errors


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--mods", type=Path, default=None, help="Optional mods directory containing *.jar files to scan")
    ap.add_argument("--kubejs", type=Path, default=ROOT / "kubejs" / "data",
                    help="KubeJS data directory (default: kubejs/data)")
    args = ap.parse_args(argv)

    mods_dir = args.mods
    if mods_dir is not None and not mods_dir.is_absolute():
        mods_dir = (ROOT / mods_dir).resolve()
    kubejs_dir = args.kubejs
    if kubejs_dir is not None and not kubejs_dir.is_absolute():
        kubejs_dir = (ROOT / kubejs_dir).resolve()

    errors = find_conflicts(mods_dir=mods_dir, kubejs_data_dir=kubejs_dir)
    for err in errors:
        print(err)
    print(f"ores_in_ground check: {len(errors)} conflict(s)")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
