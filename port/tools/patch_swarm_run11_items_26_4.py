#!/usr/bin/env python3
"""Swarm Run 11 (#136) item-model & recipe-count patcher for MC 26.4.

Deterministic, idempotent, stdlib-only, Python 3.12-compatible --apply / --check
script covering ONLY these 2 jars:

  1. ArsNouveau-Suite-26.4.jar:
     - Rewrite the 2 builtin/entity item models whose matching textures/item/<stem>.png
       are verified real 16x16 2D icons (NOT GeckoLib 3D UV atlas sheets) and have no
       assets/ars_nouveau/items/<stem>.json override:
         * assets/ars_nouveau/models/item/worn_notebook.json (16x16 2D book icon;
           fixes the magenta/black missing-model cube in hotbar slot 3 on spawn!)
         * assets/ars_nouveau/models/item/rune.json (16x16 2D flat rune icon;
           rune.geo.json is a single flat 16x0x16 quad with full [0,0,16,16] UV)
       Both are rewritten to match ars_nouveau's standard 2D item models (e.g.
       source_gem.json):
         {"parent": "minecraft:item/generated", "textures": {"layer0": "ars_nouveau:item/<stem>"}}
       (Dropping the legacy 3D builtin/entity display transforms and texture_size so
       FallbackItemDefinitionPack renders flat 2D icons upright and centered.)
     - Intentionally skipped (10 other builtin/entity stems with matching PNGs):
       wand, enchanters_{eye,gauntlet,mirror,shield,sword},
       {lingering,splash}_flask_cannon, spell_crossbow, starbuncle_shades — all 10 are
       GeckoLib 3D UV atlas sheets (32x32/64x64 folded boxes, or 16x16 5x2 corner
       patch for starbuncle_shades), NOT 2D icons.

  2. LetsDo-Suite-26.4.jar:
     - Clamp output stack result.count -> 1 in the 2 cooking pot recipes producing
       unstackable vanilla soups/stews (max stack size 1; fixes 2 ItemStackTemplate
       JEI WARNs):
         * data/meadow/recipe/cooking_pot/beetroot_soup.json (count 2 -> 1)
         * data/meadow/recipe/cooking_pot/rabbit_stew_from_cheese.json (count 6 -> 1)

Notes:
  - Preserves ZipEntry STORED + size + CRC32 on nested .jar entries, strips stale
    META-INF/*.{SF,RSA,DSA,EC} signatures only when rewriting a modified jar, and
    performs atomic replacement only when a jar actually changes.
  - --asm-dir is accepted as an optional no-op for CLI parity with sibling patchers.

Usage:
  python port/tools/patch_swarm_run11_items_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
  python port/tools/patch_swarm_run11_items_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
"""

from __future__ import annotations

import argparse
import json
import os
import re
import struct
import sys
import tempfile
import time
import zipfile
import zlib
from pathlib import Path
from typing import Any

ARS_JAR = "ArsNouveau-Suite-26.4.jar"
MEADOW_JAR = "LetsDo-Suite-26.4.jar"

TARGET_JARS = (ARS_JAR, MEADOW_JAR)
TARGET_SET = set(TARGET_JARS)

PNG_SIG = b"\x89PNG\r\n\x1a\n"
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)
SIG_RE = re.compile(r"^META-INF/[^/]+\.(SF|RSA|DSA|EC)$", re.IGNORECASE)

# 1. ars_nouveau: stem -> (parent, expected_png_size)
ARS_ICON_MODELS: dict[str, tuple[str, tuple[int, int]]] = {
    "worn_notebook": ("minecraft:item/generated", (16, 16)),
    "rune": ("minecraft:item/generated", (16, 16)),
}
ARS_OLD_PARENTS = {"builtin/entity", "minecraft:builtin/entity"}

# 2. letsdo-meadow: recipe path -> expected vanilla unstackable result id
MEADOW_CLAMP_RECIPES: dict[str, str] = {
    "data/meadow/recipe/cooking_pot/beetroot_soup.json": "minecraft:beetroot_soup",
    "data/meadow/recipe/cooking_pot/rabbit_stew_from_cheese.json": "minecraft:rabbit_stew",
}
VANILLA_UNSTACKABLE_SOUPS = {
    "minecraft:beetroot_soup",
    "minecraft:mushroom_stew",
    "minecraft:rabbit_stew",
    "minecraft:suspicious_stew",
}


def read_png_size(data: bytes) -> tuple[int, int]:
    if len(data) < 24 or data[:8] != PNG_SIG or data[12:16] != b"IHDR":
        raise ValueError("Invalid PNG header")
    return struct.unpack(">II", data[16:24])


def dump_json(obj: Any) -> bytes:
    return (json.dumps(obj, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def _atomic_replace(src: Path, dst: Path, retries: int = 8) -> None:
    last_err: OSError | None = None
    for attempt in range(retries):
        try:
            os.replace(src, dst)
            return
        except PermissionError as exc:
            last_err = exc
            time.sleep(0.15 * (attempt + 1))
    assert last_err is not None
    raise last_err


def rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    if not replacements:
        return
    fd, tmp_name = tempfile.mkstemp(
        prefix=jar_path.name + ".",
        suffix=".tmp",
        dir=str(jar_path.parent),
    )
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        written: set[str] = set()
        with (
            zipfile.ZipFile(jar_path, "r") as zin,
            zipfile.ZipFile(tmp_path, "w") as zout,
        ):
            for zi in zin.infolist():
                name = zi.filename
                if SIG_RE.match(name):
                    continue
                if name in replacements:
                    payload = replacements[name]
                    written.add(name)
                    zinfo = zipfile.ZipInfo(filename=name, date_time=FIXED_ZIP_TIME)
                    ctype = (
                        zipfile.ZIP_STORED
                        if (name.endswith(".jar") and zi.compress_type == zipfile.ZIP_STORED)
                        else zipfile.ZIP_DEFLATED
                    )
                    zinfo.compress_type = ctype
                    zinfo.external_attr = zi.external_attr
                    if ctype == zipfile.ZIP_STORED:
                        zinfo.file_size = len(payload)
                        zinfo.CRC = zlib.crc32(payload) & 0xFFFFFFFF
                    zout.writestr(zinfo, payload)
                else:
                    payload = zin.read(name)
                    zinfo = zipfile.ZipInfo(filename=name, date_time=zi.date_time)
                    zinfo.compress_type = zi.compress_type
                    zinfo.external_attr = zi.external_attr
                    zinfo.comment = zi.comment
                    zinfo.extra = zi.extra
                    if zi.compress_type == zipfile.ZIP_STORED:
                        zinfo.file_size = len(payload)
                        zinfo.CRC = zlib.crc32(payload) & 0xFFFFFFFF
                    zout.writestr(zinfo, payload)

            for name in sorted(replacements):
                if name in written:
                    continue
                payload = replacements[name]
                zinfo = zipfile.ZipInfo(filename=name, date_time=FIXED_ZIP_TIME)
                zinfo.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(zinfo, payload)

        _atomic_replace(tmp_path, jar_path)
    finally:
        tmp_path.unlink(missing_ok=True)


def _expected_ars_model(stem: str, parent: str) -> dict[str, Any]:
    return {
        "parent": parent,
        "textures": {
            "layer0": f"ars_nouveau:item/{stem}",
        },
    }


def _check_ars(jar_path: Path) -> list[str]:
    issues: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        infos = zf.infolist()
        names = {zi.filename for zi in infos}
        for stem, (parent, expected_size) in sorted(ARS_ICON_MODELS.items()):
            mp = f"assets/ars_nouveau/models/item/{stem}.json"
            tp = f"assets/ars_nouveau/textures/item/{stem}.png"
            ip = f"assets/ars_nouveau/items/{stem}.json"
            if ip in names:
                issues.append(f"{ip}: unexpected explicit item definition override")
            if tp not in names:
                issues.append(f"missing {tp}")
            else:
                sz = read_png_size(zf.read(tp))
                if sz != expected_size:
                    issues.append(f"{tp}: size {sz[0]}x{sz[1]} != {expected_size[0]}x{expected_size[1]}")
            if mp not in names:
                issues.append(f"missing {mp}")
                continue
            md = json.loads(zf.read(mp).decode("utf-8-sig"))
            want = _expected_ars_model(stem, parent)
            if md != want:
                issues.append(f"{mp}: got parent={md.get('parent')!r} keys={sorted(md.keys())}, expected {want}")
        for zi in infos:
            if zi.filename.startswith("META-INF/jarjar/") and zi.filename.endswith(".jar"):
                if zi.compress_type != zipfile.ZIP_STORED:
                    issues.append(f"{zi.filename}: expected STORED (0), got {zi.compress_type}")
    return issues


def _apply_ars(jar_path: Path) -> list[str]:
    replacements: dict[str, bytes] = {}
    notes: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for stem, (parent, expected_size) in sorted(ARS_ICON_MODELS.items()):
            mp = f"assets/ars_nouveau/models/item/{stem}.json"
            tp = f"assets/ars_nouveau/textures/item/{stem}.png"
            ip = f"assets/ars_nouveau/items/{stem}.json"
            if ip in names:
                raise RuntimeError(f"{jar_path.name}: unexpected {ip} override")
            if tp not in names:
                raise RuntimeError(f"{jar_path.name}: missing {tp}")
            sz = read_png_size(zf.read(tp))
            if sz != expected_size:
                raise RuntimeError(f"{jar_path.name}: {tp} size {sz} != {expected_size}")
            if mp not in names:
                raise RuntimeError(f"{jar_path.name}: missing {mp}")
            md = json.loads(zf.read(mp).decode("utf-8-sig"))
            want = _expected_ars_model(stem, parent)
            if md == want:
                continue
            if md.get("parent") not in ARS_OLD_PARENTS:
                raise RuntimeError(f"{jar_path.name}: {mp} unexpected parent {md.get('parent')!r}")
            replacements[mp] = dump_json(want)
            notes.append(f"{stem}.json -> {parent} (layer0=ars_nouveau:item/{stem})")
    if replacements:
        rewrite_jar(jar_path, replacements)
    return notes


def _check_meadow(jar_path: Path) -> list[str]:
    issues: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for rp, expected_id in sorted(MEADOW_CLAMP_RECIPES.items()):
            if rp not in names:
                issues.append(f"missing {rp}")
                continue
            d = json.loads(zf.read(rp).decode("utf-8-sig"))
            res = d.get("result")
            if not isinstance(res, dict) or res.get("id") != expected_id:
                issues.append(f"{rp}: unexpected result {res!r}")
                continue
            cnt = res.get("count", 1)
            if cnt != 1:
                issues.append(f"{rp}: result.count={cnt} != 1 for {expected_id}")
        # Guard against any other meadow recipe outputting vanilla soup/stew with count > 1
        for n in sorted(names):
            if n.startswith("data/meadow/recipe/") and n.endswith(".json") and n not in MEADOW_CLAMP_RECIPES:
                d = json.loads(zf.read(n).decode("utf-8-sig"))
                res = d.get("result")
                if isinstance(res, dict) and res.get("id") in VANILLA_UNSTACKABLE_SOUPS:
                    cnt = res.get("count", 1)
                    if isinstance(cnt, int) and cnt > 1:
                        issues.append(f"{n}: unexpected soup/stew count={cnt} for {res.get('id')}")
    return issues


def _apply_meadow(jar_path: Path) -> list[str]:
    replacements: dict[str, bytes] = {}
    notes: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for rp, expected_id in sorted(MEADOW_CLAMP_RECIPES.items()):
            if rp not in names:
                raise RuntimeError(f"{jar_path.name}: missing {rp}")
            d = json.loads(zf.read(rp).decode("utf-8-sig"))
            res = d.get("result")
            if not isinstance(res, dict) or res.get("id") != expected_id:
                raise RuntimeError(f"{jar_path.name}: {rp} unexpected result {res!r}")
            cnt = res.get("count", 1)
            if cnt == 1:
                continue
            old_cnt = cnt
            res["count"] = 1
            replacements[rp] = dump_json(d)
            notes.append(f"{Path(rp).name}: {expected_id} count {old_cnt} -> 1")
    if replacements:
        rewrite_jar(jar_path, replacements)
    return notes


HANDLERS = {
    ARS_JAR: (_check_ars, _apply_ars),
    MEADOW_JAR: (_check_meadow, _apply_meadow),
}


def discover_targets(raw_targets: list[str]) -> list[Path]:
    found: list[Path] = []
    seen: set[Path] = set()
    for raw in raw_targets:
        p = Path(raw)
        if p.is_dir():
            for name in TARGET_JARS:
                cand = p / name
                if cand.is_file():
                    rc = cand.resolve()
                    if rc not in seen:
                        seen.add(rc)
                        found.append(cand)
        elif p.is_file() and p.name in TARGET_SET:
            rc = p.resolve()
            if rc not in seen:
                seen.add(rc)
                found.append(p)
        elif p.is_file():
            continue
        else:
            raise FileNotFoundError(f"Target not found: {p}")
    return found


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Swarm Run 11 (#136) item-model & recipe-count patcher.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", action="store_true", help="Apply patches idempotently.")
    mode.add_argument("--check", action="store_true", help="Verify patches without modifying jars.")
    parser.add_argument(
        "--asm-dir",
        default=None,
        help="Optional OW2 ASM directory (unused; accepted for CLI parity with sibling patchers).",
    )
    parser.add_argument("targets", nargs="+", help="Mods directory or explicit jar path(s).")
    args = parser.parse_args(argv)

    jars = discover_targets(args.targets)
    if not jars:
        print("No target jars found.", file=sys.stderr)
        return 1

    if args.check:
        total_issues = 0
        for jp in jars:
            check_fn, _ = HANDLERS[jp.name]
            issues = check_fn(jp)
            if issues:
                print(f"[FAIL] {jp.name}:")
                for msg in issues:
                    print(f"  - {msg}")
                total_issues += len(issues)
            else:
                print(f"[OK]   {jp.name}")
        print(f"Checked {len(jars)} jar(s): {total_issues} problem(s).")
        return 0 if total_issues == 0 else 1

    for jp in jars:
        _, apply_fn = HANDLERS[jp.name]
        notes = apply_fn(jp)
        if notes:
            print(f"[PATCH] {jp.name}: " + "; ".join(notes))
        else:
            print(f"[SKIP]  {jp.name}: already patched")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
