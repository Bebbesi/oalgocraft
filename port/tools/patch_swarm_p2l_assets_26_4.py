#!/usr/bin/env python3
"""Swarm Phase 2l (#430 / #428) ModelDiscovery quick-win asset patcher (pure stdlib).

Target: MC 26.4 / NeoForge 26.4.0.32-beta.
Deterministic, idempotent --apply / --check / --emit-sources script with zero
third-party dependencies. Archives are written with ZIP_DEFLATED level 6 preserving
existing ZIP_STORED entries (including nested Jar-in-Jar archives), verified with
testzip() and full entry (file_size, CRC32, compress_type) checks plus nested-jar
testzip() before atomic replacement.

Fixes applied (3 jars, 3 JSON entries -> ModelDiscovery 7 -> 4):
  1. upgrade_aquatic-26.4-7.0.4.jar:
     - assets/upgrade_aquatic/models/item/chiseled_elder_coralstone.json:
       Fix word-order typo in parent
       "upgrade_aquatic:block/elder_chiseled_coralstone" ->
       "upgrade_aquatic:block/chiseled_elder_coralstone" (existing block model).
  2. AE2-Suite-26.4.jar:
     - assets/extendedae/models/item/ex_emc_interface_part.json:
       Reparent orphan optional-compat parent
       "appliede:item/cable_emc_interface" (appliede is not installed) ->
       "ae2:item/cable_interface" (matches sibling ex_interface_part.json and
       oversize_interface_part.json 1:1; keeps "front": "extendedae:part/ex_emc_interface").
  3. oalgocraft-core-1.0.0-mc26.4.jar (mirrored by --emit-sources):
     - Add assets/minecraft/models/item/template_bed.json shim (restores the
       vanilla display-transform template removed in MC 26.4, fixing
       aether:item/skyroot_bed and undergarden:item/depthrock_bed).

Intentionally untouched:
  - oalgocraft-core assets/minecraft/atlases/blocks.json (minecraft:entity/chest/normal):
    Required alongside artifacts:entity/mimic (also on blocks atlas) so
    artifacts:item/mimic_spawn_egg does not fail with "Multiple atlases used in model"
    or "Missing textures", and checked by patch_swarm_p2k_textures_and_fixes_26_4.py.
    Silencing the benign AtlasManager duplicate-sprite warning would require
    aliasing the sprite in blocks.json plus patching artifacts' mimic_spawn_egg.json.

Usage:
  python -B port/tools/patch_swarm_p2l_assets_26_4.py --apply <mods_dir_or_jar>...
  python -B port/tools/patch_swarm_p2l_assets_26_4.py --check <mods_dir_or_jar>...
  python -B port/tools/patch_swarm_p2l_assets_26_4.py --emit-sources <core_resources_dir>
Exit code: 0 up to date or applied, 1 pending changes (--check), 2 error.
"""

from __future__ import annotations

import argparse
import io
import json
import os
import re
import sys
import tempfile
import time
import zipfile
import zlib
from pathlib import Path

UA_JAR = "upgrade_aquatic-26.4-7.0.4.jar"
AE2_JAR = "AE2-Suite-26.4.jar"
CORE_JAR = "oalgocraft-core-1.0.0-mc26.4.jar"
TARGET_JARS = (UA_JAR, AE2_JAR, CORE_JAR)
DEFLATE_LEVEL = 6
ENTRY_TIME = (2026, 4, 1, 0, 0, 0)
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)


def _json_bytes(obj: object) -> bytes:
    return (json.dumps(obj, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


# (entry_path, old_parent, new_parent, required_existing_target_entry)
PARENT_REWRITES: dict[str, tuple[tuple[str, str, str, str], ...]] = {
    UA_JAR: (
        (
            "assets/upgrade_aquatic/models/item/chiseled_elder_coralstone.json",
            "upgrade_aquatic:block/elder_chiseled_coralstone",
            "upgrade_aquatic:block/chiseled_elder_coralstone",
            "assets/upgrade_aquatic/models/block/chiseled_elder_coralstone.json",
        ),
    ),
    AE2_JAR: (
        (
            "assets/extendedae/models/item/ex_emc_interface_part.json",
            "appliede:item/cable_emc_interface",
            "ae2:item/cable_interface",
            "assets/ae2/models/item/cable_interface.json",
        ),
    ),
}

# Standard vanilla template_bed display transforms (with neutral oak_planks particle
# fallback so models without a particle texture, e.g. aether:item/skyroot_bed, avoid
# a MaterialBaker warning while undergarden:item/depthrock_bed overrides it).
CORE_NEW_ASSETS: dict[str, bytes] = {
    "assets/minecraft/models/item/template_bed.json": _json_bytes(
        {
            "gui_light": "front",
            "textures": {
                "particle": "minecraft:block/oak_planks",
            },
            "display": {
                "thirdperson_righthand": {
                    "rotation": [75, -180, 0],
                    "translation": [0, -2, -1],
                    "scale": [0.375, 0.375, 0.375],
                },
                "firstperson_righthand": {
                    "rotation": [0, 0, 0],
                    "translation": [0, 0, 0],
                    "scale": [0.5, 0.5, 0.5],
                },
                "ground": {
                    "rotation": [0, 0, 0],
                    "translation": [0, 3, 0],
                    "scale": [0.25, 0.25, 0.25],
                },
                "gui": {
                    "rotation": [30, 155, 0],
                    "translation": [0, 0, 0],
                    "scale": [0.5325, 0.5325, 0.5325],
                },
                "fixed": {
                    "rotation": [0, 0, 0],
                    "translation": [0, 0, 0],
                    "scale": [0.5, 0.5, 0.5],
                },
            },
        }
    ),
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


def write_and_verify_jar(jar_path: Path, updates: dict[str, bytes]) -> tuple[int, int]:
    orig_size = jar_path.stat().st_size
    fd, tmp_name = tempfile.mkstemp(prefix=jar_path.name + ".", suffix=".tmp", dir=str(jar_path.parent))
    os.close(fd)
    tmp_path = Path(tmp_name)
    expected: dict[str, tuple[int, int, int]] = {}
    nested_jars: list[str] = []
    seen: set[str] = set()
    try:
        with (
            zipfile.ZipFile(jar_path, "r") as zin,
            zipfile.ZipFile(tmp_path, "w", compresslevel=DEFLATE_LEVEL) as zout,
        ):
            for zi in zin.infolist():
                fn = zi.filename
                if SIG_RE.match(fn):
                    raise PatchError(f"Refusing to modify signed jar {jar_path.name} ({fn})")
                seen.add(fn)
                if fn in updates:
                    data = updates[fn]
                    nzi = zipfile.ZipInfo(fn, date_time=ENTRY_TIME)
                    ct = (
                        zi.compress_type
                        if zi.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                        else zipfile.ZIP_DEFLATED
                    )
                    nzi.compress_type = ct
                    nzi.external_attr = zi.external_attr
                    nzi.comment = zi.comment
                    if ct == zipfile.ZIP_STORED:
                        nzi.file_size = len(data)
                        nzi.CRC = zlib.crc32(data) & 0xFFFFFFFF
                        zout.writestr(nzi, data, compress_type=zipfile.ZIP_STORED)
                    else:
                        zout.writestr(
                            nzi, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL
                        )
                    expected[fn] = (len(data), zlib.crc32(data) & 0xFFFFFFFF, ct)
                else:
                    data = zin.read(zi)
                    nzi = zipfile.ZipInfo(fn, date_time=zi.date_time)
                    nzi.compress_type = zi.compress_type
                    nzi.external_attr = zi.external_attr
                    nzi.comment = zi.comment
                    nzi.extra = zi.extra
                    if zi.compress_type == zipfile.ZIP_STORED:
                        nzi.file_size = len(data)
                        nzi.CRC = zlib.crc32(data) & 0xFFFFFFFF
                        zout.writestr(nzi, data, compress_type=zipfile.ZIP_STORED)
                    else:
                        zout.writestr(
                            nzi, data, compress_type=zi.compress_type, compresslevel=DEFLATE_LEVEL
                        )
                    expected[fn] = (len(data), zlib.crc32(data) & 0xFFFFFFFF, zi.compress_type)
                    if fn.endswith(".jar") and not zi.is_dir():
                        nested_jars.append(fn)

            for fn in sorted(k for k in updates if k not in seen):
                data = updates[fn]
                nzi = zipfile.ZipInfo(fn, date_time=ENTRY_TIME)
                nzi.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(nzi, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL)
                expected[fn] = (len(data), zlib.crc32(data) & 0xFFFFFFFF, zipfile.ZIP_DEFLATED)

        with zipfile.ZipFile(tmp_path, "r") as vzf:
            bad = vzf.testzip()
            if bad is not None:
                raise PatchError(f"Corrupt ZIP entry after rewrite: {jar_path.name}::{bad}")
            out_list = vzf.namelist()
            if len(out_list) != len(set(out_list)):
                raise PatchError(f"Duplicate ZIP entry after rewrite in {jar_path.name}")
            if set(out_list) != set(expected):
                raise PatchError(f"Entry set mismatch after rewrite in {jar_path.name}")
            for fn, exp_meta in expected.items():
                vi = vzf.getinfo(fn)
                if (vi.file_size, vi.CRC, vi.compress_type) != exp_meta:
                    raise PatchError(
                        f"Metadata mismatch {jar_path.name}::{fn}: "
                        f"{(vi.file_size, vi.CRC, vi.compress_type)} != {exp_meta}"
                    )
            for nfn in nested_jars:
                with zipfile.ZipFile(io.BytesIO(vzf.read(nfn)), "r") as nzf:
                    if nzf.testzip() is not None:
                        raise PatchError(f"Corrupt nested jar {jar_path.name}!{nfn}")

        new_size = tmp_path.stat().st_size
        atomic_replace(tmp_path, jar_path)
        return orig_size, new_size
    finally:
        tmp_path.unlink(missing_ok=True)


def collect_targets(paths: list[str]) -> list[Path]:
    found: dict[str, Path] = {}
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            for name in TARGET_JARS:
                cand = p / name
                if cand.is_file():
                    found[name] = cand
        elif p.is_file() and p.name in TARGET_JARS:
            found[p.name] = p
    missing = [name for name in TARGET_JARS if name not in found]
    if missing and any(Path(r).is_dir() for r in paths):
        raise PatchError(f"Missing target jar(s): {', '.join(missing)}")
    return [found[name] for name in TARGET_JARS if name in found]


def process_jar(jar_path: Path, apply: bool) -> int:
    updates: dict[str, bytes] = {}
    details: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        sigs = [n for n in names if SIG_RE.match(n)]
        if sigs:
            raise PatchError(f"Signed jar not supported: {jar_path.name} ({sigs[0]})")

        for entry, old_parent, new_parent, req_target in PARENT_REWRITES.get(jar_path.name, ()):
            if entry not in names:
                raise PatchError(f"Missing entry {jar_path.name}::{entry}")
            if req_target not in names:
                raise PatchError(f"Missing target parent entry {jar_path.name}::{req_target}")
            obj = json.loads(zf.read(entry).decode("utf-8"))
            cur = obj.get("parent")
            if cur == new_parent:
                continue
            if cur != old_parent:
                raise PatchError(
                    f"Unexpected parent in {jar_path.name}::{entry}: {cur!r} (expected {old_parent!r})"
                )
            obj["parent"] = new_parent
            updates[entry] = _json_bytes(obj)
            details.append(f"{Path(entry).name}: {old_parent} -> {new_parent}")

        if jar_path.name == CORE_JAR:
            for entry, want in CORE_NEW_ASSETS.items():
                if entry in names:
                    actual = zf.read(entry)
                    if entry.endswith(".json"):
                        same = actual.replace(b"\r\n", b"\n") == want.replace(b"\r\n", b"\n")
                    else:
                        same = actual == want
                    if same:
                        continue
                updates[entry] = want
                details.append(f"{'add' if entry not in names else 'update'} {Path(entry).name}")

    if not updates:
        print(f"[OK] {jar_path.name}: up to date")
        return 0

    tag = "PATCH" if apply else "PENDING"
    if apply:
        before, after = write_and_verify_jar(jar_path, updates)
        print(
            f"[{tag}] {jar_path.name}: {len(updates)} entry(ies) ({'; '.join(details)}), "
            f"{before:,} -> {after:,} B ({after - before:+,d} B)"
        )
    else:
        print(f"[{tag}] {jar_path.name}: {len(updates)} entry(ies) ({'; '.join(details)})")
    return len(updates)


def emit_sources(root: Path) -> int:
    changed = 0
    for name, data in CORE_NEW_ASSETS.items():
        dst = root / name
        if dst.is_file() and dst.read_bytes() == data:
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(data)
        changed += 1
    print(f"P2l-Assets emit-sources: {changed} file(s) written under {root}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Swarm Phase 2l ModelDiscovery quick-win asset patcher."
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--apply", nargs="+", metavar="PATH", help="Mods dir or target jar(s) to patch.")
    group.add_argument("--check", nargs="+", metavar="PATH", help="Mods dir or target jar(s) to check.")
    group.add_argument(
        "--emit-sources",
        metavar="CORE_RESOURCES_DIR",
        help="Mirror oalgocraft-core added assets into port/mods-src resources dir.",
    )
    args = parser.parse_args(argv)

    if args.emit_sources:
        return emit_sources(Path(args.emit_sources))

    try:
        targets = collect_targets(args.apply if args.apply else args.check)
        if not targets:
            raise PatchError("No target jars matched.")
        pending = 0
        for jp in targets:
            pending += bool(process_jar(jp, bool(args.apply)))
    except PatchError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    mode = "apply" if args.apply else "check"
    print(
        f"P2l-Assets {mode}: {len(targets)} jar(s), {pending} {'patched' if args.apply else 'pending'}, 0 failed."
    )
    if not args.apply and pending > 0:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
