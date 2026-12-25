#!/usr/bin/env python3
"""Wave 4 (`w4-log-3`): Fix SimpleModelWrapper rejection on industrialforegoing:block/infinity_backpack_block.

Root cause (verified via MC 26.4 javap on SimpleModelWrapper, CuboidItemModelWrapper, SingleFile):
  - Titanium-Suite-26.4.jar already declares in `assets/minecraft/atlases/blocks.json`:
      {"type": "minecraft:single",
       "resource": "industrialforegoing:item/infinity_backpack",
       "sprite": "industrialforegoing:block/infinity_backpack"}
    which loads `assets/industrialforegoing/textures/item/infinity_backpack.png` into
    `minecraft:textures/atlas/blocks.png` under sprite ID
    `industrialforegoing:block/infinity_backpack`.
  - `patch_swarm_v25_slice31_26_4.py` previously rewrote
    `assets/industrialforegoing/models/block/infinity_backpack_block.json` from
    `"industrialforegoing:block/infinity_backpack"` to
    `"industrialforegoing:item/infinity_backpack"`, which resolves on the `items` atlas
    instead of `blocks`. `SimpleModelWrapper.bake` therefore rejects all 4 `subfacing`
    blockstate variants (`4x` warnings per client boot).
  - Restoring `"industrialforegoing:block/infinity_backpack"` puts all quads of both
    `models/block/infinity_backpack_block.json` and its child
    `models/item/infinity_backpack.json` on `LOCATION_BLOCKS`, satisfying both
    `SimpleModelWrapper.findNonBlockSprites` and `CuboidItemModelWrapper.validateAtlasUsage`.

Deterministic, idempotent, stdlib-only Python 3.12+ patcher (--check / --apply / --self-test).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import zipfile

TARGET_MODEL = "assets/industrialforegoing/models/block/infinity_backpack_block.json"
TARGET_ATLAS = "assets/minecraft/atlases/blocks.json"
SOURCE_TEX = "assets/industrialforegoing/textures/item/infinity_backpack.png"
OLD_SPRITE = "industrialforegoing:item/infinity_backpack"
NEW_SPRITE = "industrialforegoing:block/infinity_backpack"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def check_jar_integrity(jar_path: Path) -> tuple[str | None, int, list[str]]:
    seen: set[str] = set()
    dups = 0
    bad_jij: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as z:
        tz = z.testzip()
        for info in z.infolist():
            if info.filename in seen:
                dups += 1
            seen.add(info.filename)
            if (
                info.filename.startswith("META-INF/jarjar/")
                and info.filename.endswith(".jar")
                and info.compress_type != zipfile.ZIP_STORED
            ):
                bad_jij.append(info.filename)
    return tz, dups, bad_jij


def verify_atlas_alias(zf: zipfile.ZipFile) -> None:
    if SOURCE_TEX not in zf.namelist():
        raise RuntimeError(f"Missing required source texture: {SOURCE_TEX}")
    if TARGET_ATLAS not in zf.namelist():
        raise RuntimeError(f"Missing required atlas definition: {TARGET_ATLAS}")
    atlas = json.loads(zf.read(TARGET_ATLAS).decode("utf-8"))
    for src in atlas.get("sources", []):
        if (
            src.get("type") in ("minecraft:single", "single")
            and src.get("resource") == OLD_SPRITE
            and src.get("sprite") == NEW_SPRITE
        ):
            return
    raise RuntimeError(
        f"{TARGET_ATLAS} does not map {OLD_SPRITE} -> {NEW_SPRITE}"
    )


def compute_model_update(raw: bytes) -> tuple[bytes | None, str]:
    text = raw.decode("utf-8")
    data = json.loads(text)
    textures = data.get("textures")
    if not isinstance(textures, dict) or "0" not in textures:
        raise RuntimeError(f"Unexpected textures object in {TARGET_MODEL}: {textures!r}")
    current = textures["0"]
    if current == NEW_SPRITE:
        return None, "already"
    if current != OLD_SPRITE:
        raise RuntimeError(
            f"Unexpected texture '0' in {TARGET_MODEL}: {current!r} (expected {OLD_SPRITE!r} or {NEW_SPRITE!r})"
        )
    old_pair = f'"{OLD_SPRITE}"'
    new_pair = f'"{NEW_SPRITE}"'
    count = text.count(old_pair)
    if count != 1:
        raise RuntimeError(f"Expected exactly 1 occurrence of {old_pair} in {TARGET_MODEL}, got {count}")
    updated_text = text.replace(old_pair, new_pair, 1)
    updated_data = json.loads(updated_text)
    if updated_data["textures"]["0"] != NEW_SPRITE:
        raise RuntimeError(f"Post-replace JSON verification failed for {TARGET_MODEL}")
    return updated_text.encode("utf-8"), "pending"


def rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_jar = jar_path.with_suffix(jar_path.suffix + ".w4bp.tmp")
    with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_jar, "w") as zout:
        for info in zin.infolist():
            new_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
            new_info.compress_type = (
                zipfile.ZIP_STORED
                if info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar")
                else info.compress_type
            )
            new_info.external_attr = info.external_attr
            new_info.create_system = info.create_system
            payload = replacements.get(info.filename)
            if payload is None:
                payload = zin.read(info.filename)
            zout.writestr(new_info, payload)
    tz, dups, bad_jij = check_jar_integrity(tmp_jar)
    if tz is not None or dups != 0 or bad_jij:
        tmp_jar.unlink(missing_ok=True)
        raise RuntimeError(f"Integrity failure on {tmp_jar}: tz={tz} dups={dups} bad_jij={bad_jij}")
    os.replace(tmp_jar, jar_path)


def run_mode(jar_path: Path, mode: str) -> int:
    with zipfile.ZipFile(jar_path, "r") as zf:
        verify_atlas_alias(zf)
        raw = zf.read(TARGET_MODEL)
    updated, status = compute_model_update(raw)
    if status == "already":
        print(f"OK (already patched): {jar_path.name}:{TARGET_MODEL} -> {NEW_SPRITE}")
        return 0
    if mode == "check":
        print(f"UNPATCHED: {jar_path.name}:{TARGET_MODEL} -> {OLD_SPRITE}")
        return 2
    assert updated is not None
    rewrite_jar(jar_path, {TARGET_MODEL: updated})
    print(
        f"PATCHED {jar_path.name}: {TARGET_MODEL} ({OLD_SPRITE} -> {NEW_SPRITE}) "
        f"size={jar_path.stat().st_size} sha256={sha256_file(jar_path)}"
    )
    return 0


def make_unpatched_copy(src: Path, dst: Path) -> None:
    with zipfile.ZipFile(src, "r") as zf:
        raw = zf.read(TARGET_MODEL)
    text = raw.decode("utf-8")
    data = json.loads(text)
    if data["textures"]["0"] == NEW_SPRITE:
        reverted = text.replace(f'"{NEW_SPRITE}"', f'"{OLD_SPRITE}"', 1).encode("utf-8")
        shutil.copy2(src, dst)
        rewrite_jar(dst, {TARGET_MODEL: reverted})
    else:
        shutil.copy2(src, dst)


def self_test(jar_path: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="w4_ti_bp_") as td:
        t = Path(td)
        unpatched1 = t / "unpatched1.jar"
        unpatched2 = t / "unpatched2.jar"
        make_unpatched_copy(jar_path, unpatched1)
        shutil.copy2(unpatched1, unpatched2)

        neg = run_mode(unpatched1, "check") == 2
        run_mode(unpatched1, "apply")
        h1 = sha256_file(unpatched1)
        chk = run_mode(unpatched1, "check") == 0
        run_mode(unpatched1, "apply")
        h_idem = sha256_file(unpatched1)
        idem = h1 == h_idem

        run_mode(unpatched2, "apply")
        h2 = sha256_file(unpatched2)
        det = h1 == h2

        tz, dups, bad_jij = check_jar_integrity(unpatched1)
        print(
            f"SELF-TEST {jar_path.name}: IDEM={idem} DET={det} NEG={neg} CHECK_OK={chk} "
            f"testzip={tz} dups={dups} bad_jij={bad_jij} sha256={h1[:16]}"
        )
        if not (idem and det and neg and chk and tz is None and dups == 0 and not bad_jij):
            sys.exit(1)


def main() -> None:
    ap = argparse.ArgumentParser(
        description="Restore industrialforegoing:block/infinity_backpack sprite ref in Titanium-Suite-26.4.jar"
    )
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    ap.add_argument("jar_path", help="Path to Titanium-Suite-26.4.jar")
    args = ap.parse_args()

    jar_path = Path(args.jar_path)
    if not jar_path.is_file():
        raise FileNotFoundError(jar_path)

    if args.self_test:
        self_test(jar_path)
        return
    rc = run_mode(jar_path, "check" if args.check else "apply")
    if rc != 0:
        sys.exit(rc)


if __name__ == "__main__":
    main()
