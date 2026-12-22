#!/usr/bin/env python3
"""Prevent Worldgen-Suite root Terralith overworld.json from clobbering Tectonic.

Root cause:
  Worldgen-Suite-26.4.jar bundles both `terralith` (root `data/`) and `tectonic`
  (builtin datapack `mod/tectonic:resourcepacks/tectonic`). Whenever the suite's
  NeoForge synthetic datapack ID (`mod/lithostitched,...,terralith,...`) changes
  across suite merges, Minecraft appends the new pack ID to the END of an
  existing world's `level.dat` `DataPacks.Enabled` list -- AFTER
  `mod/tectonic:resourcepacks/tectonic`.

  Because later datapacks override earlier ones, Worldgen-Suite's root
  `data/minecraft/worldgen/noise_settings/overworld.json` (4,523 B raw Terralith)
  silently overwrites `mod/tectonic:resourcepacks/tectonic`'s
  `data/minecraft/worldgen/noise_settings/overworld.json` (91,186 B Tectonic /
  297,897 B Terratonic), switching newly generated Overworld chunks from Tectonic
  back to raw Terralith and creating 50-76 block vertical chunk-border shear walls.

Fix:
  Remove ONLY `data/minecraft/worldgen/noise_settings/overworld.json` from
  Worldgen-Suite-26.4.jar root while explicitly preserving Terralith's root
  density functions (`extra_terrain_base.json`, `spike/size_spline.json`) so
  `RegistryDataLoader` never encounters unbound `terralith:*` density functions
  even if `overlay.terratonic` does not activate on a fresh world load.
  `vanilla` always provides fallback `overworld.json`, and
  `mod/tectonic:resourcepacks/tectonic` always supplies the active Tectonic
  overworld noise settings regardless of `level.dat` `DataPacks.Enabled` order.

Usage:
  python port/tools/patch_swarm_v21_worldgen_tectonic_order_26_4.py <Worldgen-Suite-26.4.jar> [--check]
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tomllib
import zipfile
from pathlib import Path

COLLIDING_ROOT_FILES: tuple[str, ...] = (
    "data/minecraft/worldgen/noise_settings/overworld.json",
)

REQUIRED_TECTONIC_OVERWORLD_FILES: tuple[str, ...] = (
    "resourcepacks/tectonic/data/minecraft/worldgen/noise_settings/overworld.json",
    "resourcepacks/tectonic/overlay.terratonic/data/minecraft/worldgen/noise_settings/overworld.json",
)

REQUIRED_ROOT_TERRALITH_FILES: tuple[str, ...] = (
    "data/terralith/worldgen/density_function/overworld/extra_terrain_base.json",
    "data/terralith/worldgen/density_function/overworld/spike/size_spline.json",
)

REQUIRED_MOD_IDS: frozenset[str] = frozenset({"tectonic", "terralith"})
MODS_TOML_PATH = "META-INF/neoforge.mods.toml"


def _validate_target_jar(zf: zipfile.ZipFile, jar_path: Path) -> None:
    names = set(zf.namelist())
    if MODS_TOML_PATH not in names:
        raise ValueError(f"{jar_path.name}: missing {MODS_TOML_PATH}")
    try:
        toml_data = tomllib.loads(zf.read(MODS_TOML_PATH).decode("utf-8"))
    except Exception as exc:
        raise ValueError(f"{jar_path.name}: invalid {MODS_TOML_PATH}: {exc}") from exc

    mod_ids = {
        str(entry.get("modId", "")).strip()
        for entry in toml_data.get("mods", [])
        if isinstance(entry, dict)
    }
    missing_mods = sorted(REQUIRED_MOD_IDS - mod_ids)
    if missing_mods:
        raise ValueError(
            f"{jar_path.name}: not a merged Worldgen-Suite JAR (missing modIds: {missing_mods})"
        )

    for req_path in REQUIRED_TECTONIC_OVERWORLD_FILES + REQUIRED_ROOT_TERRALITH_FILES:
        if req_path not in names:
            raise ValueError(
                f"{jar_path.name}: missing required worldgen JSON {req_path}"
            )
        try:
            json.loads(zf.read(req_path).decode("utf-8"))
        except Exception as exc:
            raise ValueError(
                f"{jar_path.name}: invalid JSON in {req_path}: {exc}"
            ) from exc


def _clone_zip_info(src: zipfile.ZipInfo) -> zipfile.ZipInfo:
    dst = zipfile.ZipInfo(filename=src.filename, date_time=src.date_time)
    dst.compress_type = src.compress_type
    dst.comment = src.comment
    dst.extra = src.extra
    dst.create_system = src.create_system
    dst.create_version = src.create_version
    dst.extract_version = src.extract_version
    dst.flag_bits = src.flag_bits
    dst.internal_attr = src.internal_attr
    dst.external_attr = src.external_attr
    return dst


def process_jar(jar_path: Path, check_only: bool) -> int:
    if not jar_path.is_file():
        print(f"ERROR: file not found: {jar_path}", file=sys.stderr)
        return 2

    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            _validate_target_jar(zin, jar_path)
            present = [p for p in COLLIDING_ROOT_FILES if p in set(zin.namelist())]
    except (zipfile.BadZipFile, OSError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    if not present:
        print(
            f"OK {jar_path.name}: 0/{len(COLLIDING_ROOT_FILES)} colliding root overworld.json present "
            f"(Tectonic overworld.json + root Terralith density functions verified)"
        )
        return 0

    if check_only:
        print(
            f"PENDING {jar_path.name}: {len(present)}/{len(COLLIDING_ROOT_FILES)} colliding root "
            f"file still present: {present}"
        )
        return 1

    drop_set = set(present)
    tmp_path = jar_path.with_name(jar_path.name + ".tmp")
    removed = 0
    kept = 0
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            tmp_path, "w"
        ) as zout:
            for info in zin.infolist():
                if info.filename in drop_set:
                    removed += 1
                    continue
                data = zin.read(info.filename)
                out_info = _clone_zip_info(info)
                if info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar"):
                    out_info.compress_type = zipfile.ZIP_STORED
                zout.writestr(out_info, data, compress_type=out_info.compress_type)
                kept += 1
        os.replace(tmp_path, jar_path)
    except Exception:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise

    print(
        f"PATCHED {jar_path.name}: removed {removed} colliding root overworld.json "
        f"(kept {kept} entries bit-identically incl. root Terralith density functions)"
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Remove colliding root data/minecraft/worldgen/noise_settings/overworld.json "
            "from Worldgen-Suite-26.4.jar while preserving Terralith root density functions."
        )
    )
    parser.add_argument("jar", type=Path, help="Path to Worldgen-Suite-26.4.jar")
    parser.add_argument(
        "--check",
        action="store_true",
        help="Check whether patching is needed (0=clean, 1=pending, 2=invalid).",
    )
    args = parser.parse_args(argv)
    return process_jar(args.jar, check_only=args.check)


if __name__ == "__main__":
    sys.exit(main())
