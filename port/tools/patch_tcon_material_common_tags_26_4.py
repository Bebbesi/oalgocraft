#!/usr/bin/env python3
"""Deterministic, idempotent patcher for Tinkers' Construct modded material common tags (MC 26.4).

Fixes Tinkers-Suite-26.4.jar (tconstruct MaterialManager skipping 16 modded materials):
  All 16 conditional integration materials in data/tconstruct/tinkering/materials/definition/*.json
  (aluminum, bronze, constantan, electrum, fiery, invar, ironwood, lead, necronium, nicrosil,
  osmium, pewter, plated_slimewood, silver, steeleaf, treated_wood) plus tungsten.json's redirect
  still referenced legacy MC 1.20 "forge:*" tag namespaces in mantle:tag_filled conditions instead
  of NeoForge 26.4's "c:*" common tag convention. Because mods in MC 26.4 populate c:ingots/* and
  c:creosote rather than forge:*, MaterialManager evaluated every condition false and skipped all
  16 materials even though their stats (105), traits (105), textures, and most ingot recipes
  already existed.

  Also migrates the 23 matching material/alloy recipe JSONs under
  data/tconstruct/recipe/tools/materials/** and data/tconstruct/recipe/smeltery/alloys/ that still
  referenced legacy forge:{ingots,nuggets,storage_blocks}/* or forge:treated_wood (while preserving
  Tinkers' self-defined forge:molten_* fluid tags untouched).

Usage:
  python -B port/tools/patch_tcon_material_common_tags_26_4.py --check <jar_or_mods_dir>
  python -B port/tools/patch_tcon_material_common_tags_26_4.py --apply <jar_or_mods_dir>
  python -B port/tools/patch_tcon_material_common_tags_26_4.py --self-test <jar_or_mods_dir>

Exit codes:
  0  ok / patched / already patched
  1  unpatched (--check)
  2  error / missing jar or unexpected format
"""
from __future__ import annotations

import argparse
import json
import re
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
    write_zip_entry,
)

JAR_NAME = "Tinkers-Suite-26.4.jar"

MATERIAL_DEFINITION_TARGETS: tuple[str, ...] = (
    "data/tconstruct/tinkering/materials/definition/aluminum.json",
    "data/tconstruct/tinkering/materials/definition/bronze.json",
    "data/tconstruct/tinkering/materials/definition/constantan.json",
    "data/tconstruct/tinkering/materials/definition/electrum.json",
    "data/tconstruct/tinkering/materials/definition/fiery.json",
    "data/tconstruct/tinkering/materials/definition/invar.json",
    "data/tconstruct/tinkering/materials/definition/ironwood.json",
    "data/tconstruct/tinkering/materials/definition/lead.json",
    "data/tconstruct/tinkering/materials/definition/necronium.json",
    "data/tconstruct/tinkering/materials/definition/nicrosil.json",
    "data/tconstruct/tinkering/materials/definition/osmium.json",
    "data/tconstruct/tinkering/materials/definition/pewter.json",
    "data/tconstruct/tinkering/materials/definition/plated_slimewood.json",
    "data/tconstruct/tinkering/materials/definition/silver.json",
    "data/tconstruct/tinkering/materials/definition/steeleaf.json",
    "data/tconstruct/tinkering/materials/definition/treated_wood.json",
    "data/tconstruct/tinkering/materials/definition/tungsten.json",
)

MATERIAL_RECIPE_TARGETS: tuple[str, ...] = (
    "data/tconstruct/recipe/tools/materials/aluminum/block.json",
    "data/tconstruct/recipe/tools/materials/constantan/block.json",
    "data/tconstruct/recipe/tools/materials/constantan/nugget.json",
    "data/tconstruct/recipe/tools/materials/fiery/nugget.json",
    "data/tconstruct/recipe/tools/materials/invar/block.json",
    "data/tconstruct/recipe/tools/materials/invar/nugget.json",
    "data/tconstruct/recipe/tools/materials/ironwood/nugget.json",
    "data/tconstruct/recipe/tools/materials/nicrosil/block.json",
    "data/tconstruct/recipe/tools/materials/nicrosil/ingot.json",
    "data/tconstruct/recipe/tools/materials/nicrosil/nugget.json",
    "data/tconstruct/recipe/tools/materials/pewter/block.json",
    "data/tconstruct/recipe/tools/materials/pewter/ingot.json",
    "data/tconstruct/recipe/tools/materials/pewter/nugget.json",
    "data/tconstruct/recipe/tools/materials/steeleaf/nugget.json",
    "data/tconstruct/recipe/tools/materials/treated_wood.json",
    "data/tconstruct/recipe/tools/materials/casting/nicrosil.json",
    "data/tconstruct/recipe/tools/materials/casting/pewter.json",
    "data/tconstruct/recipe/tools/materials/melting/nicrosil.json",
    "data/tconstruct/recipe/tools/materials/melting/pewter.json",
    "data/tconstruct/recipe/tools/materials/composite/whitestone_from_cadmium.json",
    "data/tconstruct/recipe/tools/materials/composite/whitestone_from_chromium.json",
    "data/tconstruct/recipe/smeltery/alloys/molten_nicrosil.json",
    "data/tconstruct/recipe/smeltery/alloys/molten_pewter.json",
)

ALL_TARGETS: tuple[str, ...] = MATERIAL_DEFINITION_TARGETS + MATERIAL_RECIPE_TARGETS

# Only migrate external common tags (never touch Tinkers' self-defined forge:molten_* fluid tags).
LEGACY_TAG_RE = re.compile(
    r'"(#?)forge:(ingots/[a-z0-9_]+|nuggets/[a-z0-9_]+|storage_blocks/[a-z0-9_]+|treated_wood|creosote)"'
)


def resolve_jar(target: Path) -> Path:
    return target / JAR_NAME if target.is_dir() else target


def transform_json_bytes(entry_name: str, raw: bytes) -> tuple[bytes, int]:
    text = raw.decode("utf-8")
    new_text, count = LEGACY_TAG_RE.subn(r'"\1c:\2"', text)
    if count == 0:
        return raw, 0
    # Validate JSON structure before accepting replacement.
    json.loads(new_text)
    return new_text.encode("utf-8"), count


def collect_pending(jar_path: Path) -> tuple[dict[str, bytes], int, int]:
    replacements: dict[str, bytes] = {}
    total_tag_rewrites = 0
    present_targets = 0
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for entry in ALL_TARGETS:
            if entry not in names:
                continue
            present_targets += 1
            raw = zf.read(entry)
            updated, count = transform_json_bytes(entry, raw)
            if count > 0:
                replacements[entry] = updated
                total_tag_rewrites += count
    if present_targets == 0:
        raise RuntimeError(
            f"PRECONDITION_MISMATCH: none of the {len(ALL_TARGETS)} Tinkers material entries found in {jar_path.name}"
        )
    return replacements, total_tag_rewrites, present_targets


def rewrite_jar_strip_sigs(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".oalgo_tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            seen: set[str] = set()
            with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for info in zin.infolist():
                    if is_signature_entry(info.filename):
                        continue
                    if info.filename in seen:
                        raise ValueError(f"Duplicate entry in source jar {jar_path.name}: {info.filename}")
                    seen.add(info.filename)
                    data = replacements.get(info.filename)
                    if data is None:
                        data = zin.read(info.filename)
                    fn_low = info.filename.lower()
                    if fn_low.startswith("meta-inf/jarjar/") and fn_low.endswith(".jar"):
                        info_copy = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                        info_copy.compress_type = zipfile.ZIP_STORED
                        info_copy.external_attr = info.external_attr
                        info_copy.create_system = info.create_system
                        info_copy.comment = info.comment
                        write_zip_entry(zout, info_copy, data)
                    else:
                        write_zip_entry(zout, info, data)
        verify_zip_integrity(tmp_path)
        with zipfile.ZipFile(tmp_path, "r") as zchk:
            names = zchk.namelist()
            if len(names) != len(set(names)):
                raise ValueError(f"Duplicate entries in output jar {jar_path.name}")
        atomic_replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)


def apply_jar(jar_path: Path) -> tuple[bool, int, int]:
    replacements, tag_count, present = collect_pending(jar_path)
    if not replacements:
        return False, 0, present
    rewrite_jar_strip_sigs(jar_path, replacements)
    return True, len(replacements), tag_count


def self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="tcon_mat_tags_test_") as td:
        wd = Path(td)
        c1 = wd / "c1.jar"
        c2 = wd / "c2.jar"
        shutil.copy2(jar_path, c1)
        shutil.copy2(jar_path, c2)

        pending_before, tags_before, present = collect_pending(c1)
        changed1, files1, tags1 = apply_jar(c1)
        h1 = sha256_file(c1)
        pending_after, _, _ = collect_pending(c1)
        changed2, _, _ = apply_jar(c1)
        idem = (not changed2) and (not pending_after) and (sha256_file(c1) == h1)
        apply_jar(c2)
        det = sha256_file(c2) == h1

        # Verify forge:molten_* tags remain intact in casting/melting/alloy recipes.
        molten_preserved = False
        with zipfile.ZipFile(c1, "r") as zf:
            bronze_cast = zf.read("data/tconstruct/recipe/tools/materials/casting/nicrosil.json").decode("utf-8")
            molten_preserved = '"forge:molten_nicrosil"' in bronze_cast and '"c:ingots/chromium"' in bronze_cast

        print(
            f"SELF_TEST present={present}/{len(ALL_TARGETS)} pending_before={len(pending_before)} "
            f"tags_before={tags_before} changed1={changed1} files1={files1} tags1={tags1} "
            f"IDEM={idem} DET={det} molten_preserved={molten_preserved} sha256={h1}"
        )
        return 0 if (idem and det and molten_preserved) else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Exit 0 iff already patched; never modifies files")
    mode.add_argument("--apply", action="store_true", help="Apply patch in place (idempotent)")
    mode.add_argument("--self-test", action="store_true", help="Run idempotency and determinism self-test on copies")
    parser.add_argument("target", nargs="?", type=Path, help=f"Path to {JAR_NAME} or mods directory")
    parser.add_argument("--jar", type=Path, dest="jar_opt", help="Optional --jar path alias")
    args = parser.parse_args()

    raw_target = args.jar_opt or args.target
    if raw_target is None:
        print(f"ERROR: Missing path to {JAR_NAME} or mods directory.", file=sys.stderr)
        return 2
    jar_path = resolve_jar(raw_target)
    if not jar_path.is_file():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 2

    try:
        if args.self_test:
            return self_test(jar_path)
        if args.check:
            pending, tag_count, present = collect_pending(jar_path)
            if pending:
                print(
                    f"CHECK {jar_path.name}: UNPATCHED "
                    f"(pending_files={len(pending)}/{present}, pending_tags={tag_count})"
                )
                return 1
            print(f"CHECK {jar_path.name}: PATCHED (checked={present}/{len(ALL_TARGETS)})")
            return 0
        changed, file_count, tag_count = apply_jar(jar_path)
        status = f"PATCHED(files={file_count}, tags={tag_count})" if changed else "ALREADY_PATCHED"
        print(f"APPLY {jar_path.name}: {status} sha256={sha256_file(jar_path)}")
        return 0
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
