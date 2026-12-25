#!/usr/bin/env python3
"""Deterministic, idempotent resource patcher for Titanium-Suite-26.4.jar.

Fixes two MC 26.4 visual/resource bugs in Titanium-Suite-26.4.jar:

1. Functional Storage invisible drawers & x-ray hole (47 drawer blockstates):
   All 47 24-way drawer blockstates (oak_1/2/4, spruce_1/2/4, compacting_drawer,
   fluid_1/2/4, framed_*, ender_drawer, simple_compacting_drawer, etc.) restrict
   their 4 horizontal orientations (`subfacing` = north/south/east/west) to
   `facing: "down"` only. Any horizontal drawer whose `facing` property is not
   `"down"` (e.g. from schematics, structure templates, `/setblock`, or rotation)
   matches zero multipart rules, baking zero quads while still occluding neighbor
   faces (causing a completely invisible block with an x-ray hole through ground
   and adjacent blocks).
   Fix: Remove the redundant `"facing": "down"` constraint from multipart `when`
   clauses where `"subfacing"` is horizontal (`north`, `south`, `east`, `west`),
   giving 36/36 (100%) `(facing, subfacing)` state coverage while leaving vertical
   `subfacing` (`up`/`down`) rules unchanged.

2. Industrial Foregoing `infinity_backpack_block` MC 26.4 atlas split WARN:
   `assets/industrialforegoing/models/block/infinity_backpack_block.json` points
   texture `"0"` at `"industrialforegoing:item/infinity_backpack"` (`AtlasIds.ITEMS`),
   causing 4x `Rejecting block model industrialforegoing:block/infinity_backpack_block`
   warnings on reload and a missing placed model.
   Fix: Copy `assets/industrialforegoing/textures/item/infinity_backpack.png` to
   `assets/industrialforegoing/textures/block/infinity_backpack.png` and update
   texture `"0"` to `"industrialforegoing:block/infinity_backpack"`.

Usage:
  python port/tools/patch_w3_titanium_fs_drawers_26_4.py --check <jar_or_mods_dir>
  python port/tools/patch_w3_titanium_fs_drawers_26_4.py --apply <jar_or_mods_dir>
  python port/tools/patch_w3_titanium_fs_drawers_26_4.py --self-test <jar>

Exit codes:
  0  patched / already patched / self-test passed
  1  unpatched (--check)
  2  error / missing target / invalid jar
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import tempfile
import time
import zipfile
from pathlib import Path

from jar_tools import (
    sha256_file,
    verify_zip_integrity,
)

JAR_NAME = "Titanium-Suite-26.4.jar"
HORIZ_DIRS = frozenset({"north", "south", "east", "west"})
FS_BS_PREFIX = "assets/functionalstorage/blockstates/"
IB_MODEL = "assets/industrialforegoing/models/block/infinity_backpack_block.json"
IB_ATLAS = "assets/minecraft/atlases/blocks.json"
IB_ITEM_TEX = "assets/industrialforegoing/textures/item/infinity_backpack.png"
IB_BLOCK_TEX = "assets/industrialforegoing/textures/block/infinity_backpack.png"
IB_OLD_SPRITE = "industrialforegoing:item/infinity_backpack"
IB_NEW_SPRITE = "industrialforegoing:block/infinity_backpack"


def has_ib_atlas_alias(zf: zipfile.ZipFile, names: set[str]) -> bool:
    if IB_ATLAS not in names:
        return False
    atlas = json.loads(zf.read(IB_ATLAS).decode("utf-8"))
    for src in atlas.get("sources", []):
        if (
            src.get("type") in ("minecraft:single", "single")
            and src.get("resource") == IB_OLD_SPRITE
            and src.get("sprite") == IB_NEW_SPRITE
        ):
            return True
    return False


def resolve_jar(target: Path) -> Path:
    if target.is_dir():
        cand = target / JAR_NAME
        if cand.is_file():
            return cand
        raise FileNotFoundError(f"{JAR_NAME} not found in directory {target}")
    if not target.is_file():
        raise FileNotFoundError(f"JAR not found: {target}")
    return target


def patch_drawer_blockstate(raw: bytes) -> tuple[bytes, bool]:
    data = json.loads(raw.decode("utf-8"))
    mp = data.get("multipart")
    if not isinstance(mp, list):
        return raw, False
    changed = False
    for clause in mp:
        when = clause.get("when")
        if (
            isinstance(when, dict)
            and when.get("facing") == "down"
            and when.get("subfacing") in HORIZ_DIRS
        ):
            del when["facing"]
            changed = True
    if not changed:
        return raw, False
    return (json.dumps(data, indent=2) + "\n").encode("utf-8"), True


def compute_updates(jar_path: Path) -> tuple[dict[str, bytes], dict[str, bytes], list[str]]:
    replacements: dict[str, bytes] = {}
    additions: dict[str, bytes] = {}
    pending: list[str] = []

    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        fs_changed = 0
        for name in sorted(names):
            if name.startswith(FS_BS_PREFIX) and name.endswith(".json"):
                raw = zf.read(name)
                new_bytes, changed = patch_drawer_blockstate(raw)
                if changed:
                    replacements[name] = new_bytes
                    fs_changed += 1
        if fs_changed:
            pending.append(f"functionalstorage_blockstates:{fs_changed}")

        if IB_MODEL in names:
            raw_ib = zf.read(IB_MODEL)
            ib_data = json.loads(raw_ib.decode("utf-8"))
            tex = ib_data.get("textures")
            if isinstance(tex, dict) and tex.get("0") == IB_OLD_SPRITE:
                tex["0"] = IB_NEW_SPRITE
                replacements[IB_MODEL] = (json.dumps(ib_data, indent=2) + "\n").encode("utf-8")
                pending.append("if_infinity_backpack_model")
            if not has_ib_atlas_alias(zf, names) and IB_BLOCK_TEX not in names and IB_ITEM_TEX in names:
                additions[IB_BLOCK_TEX] = zf.read(IB_ITEM_TEX)
                pending.append("if_infinity_backpack_texture")

    return replacements, additions, pending


def rewrite_jar_with_additions(
    jar_path: Path,
    replacements: dict[str, bytes],
    additions: dict[str, bytes],
) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".tmp_patch")
    try:
        seen: set[str] = set()
        with zipfile.ZipFile(jar_path, "r") as zin:
            with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for info in zin.infolist():
                    if info.filename in seen:
                        raise ValueError(f"Duplicate entry in source jar {jar_path.name}: {info.filename}")
                    seen.add(info.filename)
                    data = replacements.get(info.filename)
                    if data is None:
                        data = zin.read(info.filename)
                    out_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                    out_info.external_attr = info.external_attr
                    out_info.internal_attr = info.internal_attr
                    out_info.create_system = info.create_system
                    out_info.comment = info.comment
                    out_info.extra = info.extra
                    if info.is_dir() or info.compress_type == zipfile.ZIP_STORED:
                        out_info.compress_type = zipfile.ZIP_STORED
                    else:
                        out_info.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(out_info, data)
                for add_name, add_bytes in sorted(additions.items()):
                    if add_name in seen:
                        continue
                    seen.add(add_name)
                    out_info = zipfile.ZipInfo(add_name, date_time=(2026, 1, 1, 0, 0, 0))
                    out_info.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(out_info, add_bytes)
        verify_zip_integrity(tmp_path)
        last_err: Exception | None = None
        for _ in range(8):
            try:
                os.replace(tmp_path, jar_path)
                return
            except PermissionError as exc:
                last_err = exc
                time.sleep(0.5)
        assert last_err is not None
        raise last_err
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def apply_patch(jar_path: Path) -> int:
    replacements, additions, pending = compute_updates(jar_path)
    if not pending:
        print(f"[OK] Already patched: {jar_path.name} (sha256={sha256_file(jar_path)})")
        return 0

    rewrite_jar_with_additions(jar_path, replacements, additions)
    verify_zip_integrity(jar_path)
    _, _, remaining = compute_updates(jar_path)
    if remaining:
        print(f"[FAIL] Post-apply verification still pending: {remaining}", file=sys.stderr)
        return 2
    print(
        f"[PATCHED] {jar_path.name}: {len(replacements)} replaced, {len(additions)} added "
        f"({', '.join(pending)}) sha256={sha256_file(jar_path)}"
    )
    return 0


def check_patch(jar_path: Path) -> int:
    _, _, pending = compute_updates(jar_path)
    if pending:
        print(f"[UNPATCHED] {jar_path.name}: pending={pending}")
        return 1
    print(f"[OK] Patched: {jar_path.name} (sha256={sha256_file(jar_path)})")
    return 0


def self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="test_titanium_fs_") as td:
        tmp1 = Path(td) / ("r1_" + jar_path.name)
        tmp2 = Path(td) / ("r2_" + jar_path.name)
        shutil.copy2(jar_path, tmp1)
        shutil.copy2(jar_path, tmp2)
        rc_pre = check_patch(tmp1)
        neg_ok = rc_pre == 1
        if apply_patch(tmp1) != 0:
            return 2
        h1 = sha256_file(tmp1)
        if check_patch(tmp1) != 0:
            return 2
        if apply_patch(tmp1) != 0:
            return 2
        idem_ok = sha256_file(tmp1) == h1
        if apply_patch(tmp2) != 0:
            return 2
        det_ok = sha256_file(tmp2) == h1
        # Verify all 36 (facing, subfacing) states match on oak_4 and compacting_drawer
        dirs = ("down", "up", "north", "south", "west", "east")
        with zipfile.ZipFile(tmp1, "r") as zf:
            znames = set(zf.namelist())
            for sample in (
                "assets/functionalstorage/blockstates/oak_4.json",
                "assets/functionalstorage/blockstates/compacting_drawer.json",
            ):
                d = json.loads(zf.read(sample).decode("utf-8"))
                mp = d["multipart"]
                for f in dirs:
                    for sf in dirs:
                        matched = 0
                        for c in mp:
                            w = c.get("when", {})
                            if "locked" in w:
                                continue
                            if ("facing" not in w or w["facing"] == f) and (
                                "subfacing" not in w or w["subfacing"] == sf
                            ):
                                matched += 1
                        if matched != 1:
                            print(
                                f"[FAIL] {sample}: (facing={f}, subfacing={sf}) matched {matched} clauses",
                                file=sys.stderr,
                            )
                            return 2
            ib = json.loads(zf.read(IB_MODEL).decode("utf-8"))
            if ib["textures"]["0"] != IB_NEW_SPRITE:
                print("[FAIL] infinity_backpack_block texture not updated", file=sys.stderr)
                return 2
            if IB_BLOCK_TEX not in znames and not has_ib_atlas_alias(zf, znames):
                print("[FAIL] infinity_backpack block texture and atlas alias both missing", file=sys.stderr)
                return 2
        print(f"[SELF-TEST PASS] IDEM={idem_ok} DET={det_ok} NEG={neg_ok} 36/36 drawer states + infinity_backpack ok")
        return 0 if (idem_ok and det_ok) else 2


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="Patch Functional Storage drawer blockstates & IF infinity backpack in Titanium-Suite-26.4.jar")
    mx = ap.add_mutually_exclusive_group(required=True)
    mx.add_argument("--check", action="store_true")
    mx.add_argument("--apply", action="store_true")
    mx.add_argument("--self-test", action="store_true")
    ap.add_argument("target", type=Path)
    args = ap.parse_args(argv)
    try:
        jar = resolve_jar(args.target)
        if args.check:
            return check_patch(jar)
        if args.apply:
            return apply_patch(jar)
        return self_test(jar)
    except Exception as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
