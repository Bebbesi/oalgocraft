#!/usr/bin/env python3
"""Deterministic, idempotent Antique Atlas biome tile patcher for xenoflux:vio_caldera.

Fixes client ERROR observed across multiple v1.0.72 client logs:
  Failed to auto-register a standard texture set for the biome 'xenoflux:vio_caldera'.
  This is most likely caused by errors in the TextureSet configurations, check your
  resource packs first before reporting it as an issue!

Root cause (verified on v1.0.72 R2 baseline `origin/main` 24e51c92):
  - `xenoflux-1.0.0.jar` registers `data/xenoflux/worldgen/biome/vio_caldera.json`
    (its sole biome) with tags `#minecraft:is_overworld`, `#c:is_hot/overworld`,
    `#c:is_dry/overworld`, `#c:is_wasteland`, `#c:is_rare` and no `atlas/tiles/` mapping.
  - `AntiqueAtlas-Suite-26.4.jar` (side = BOTH, client + dedicated server) has zero
    entries for `xenoflux:vio_caldera`, unlike `latexcraft`, `nuclearcraftneohaul`,
    and `oalgocraft` (registered via `patch_v54_zero_client_errors_26_4.py` / #1305).
  - `TileTextureConfig` (client-side reload listener) loads `assets/<ns>/atlas/tiles/*.json`
    across all namespaces; no server class in `AntiqueAtlas-Suite-26.4.jar` reads
    `atlas/tiles/` or invokes `TileTextureMap.autoRegister`.

Fix:
  Adds `assets/xenoflux/atlas/tiles/vio_caldera.json` mapped to `antiqueatlas:basalt_deltas`
  (matching `vio_caldera.json`'s basalt_deltas sounds/music, basalt columns, and lava lakes)
  inside `AntiqueAtlas-Suite-26.4.jar`, and verifies the referenced texture set and all its
  GUI tile PNGs exist in the JAR.

Usage:
  py -3.14 port/tools/patch_s70_xenoflux_vio_caldera_26_4.py --check <jar_or_mods_dir>
  py -3.14 port/tools/patch_s70_xenoflux_vio_caldera_26_4.py --apply <jar_or_mods_dir>
Exit code: 0 up-to-date or patched, 1 pending changes (--check), 2 error.
"""
from __future__ import annotations

import argparse
import json
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import (
    atomic_replace,
    is_signature_entry,
    verify_zip_integrity,
    write_zip_entry,
)

TARGET_JAR = "AntiqueAtlas-Suite-26.4.jar"
BIOME_TILES: dict[str, str] = {
    "xenoflux:vio_caldera": "basalt_deltas",
}
NEW_ENTRY_DATE = (2026, 1, 1, 0, 0, 0)


def _dump_json(obj: object) -> bytes:
    return (json.dumps(obj, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def _should_store(name: str, orig_compress_type: int) -> bool:
    if name.endswith("/"):
        return True
    if name.startswith(("META-INF/jarjar/", "META-INF/jars/")) and name.endswith(".jar"):
        return True
    return orig_compress_type == zipfile.ZIP_STORED


def _resolve_jar(target: Path) -> Path | None:
    if target.is_file():
        return target
    if target.is_dir():
        cand = target / TARGET_JAR
        return cand if cand.is_file() else None
    return None


def _verify_texture_set(zf: zipfile.ZipFile, names: set[str], tset: str) -> None:
    tset_entry = f"assets/antiqueatlas/atlas/texture_sets/{tset}.json"
    if tset_entry not in names:
        raise RuntimeError(f"Missing texture_set definition: {tset_entry}")
    data = json.loads(zf.read(tset_entry).decode("utf-8-sig"))
    textures = data.get("data", {}).get("textures", {})
    if not isinstance(textures, dict) or not textures:
        raise RuntimeError(f"Empty or invalid textures map in {tset_entry}")
    for tex_id in sorted(textures):
        if ":" in tex_id:
            ns, rel = tex_id.split(":", 1)
        else:
            ns, rel = "antiqueatlas", tex_id
        png_entry = f"assets/{ns}/textures/gui/tiles/{rel}.png"
        if png_entry not in names:
            raise RuntimeError(f"Missing tile PNG referenced by {tset_entry}: {png_entry}")


def _rewrite_jar(
    jar_path: Path,
    replacements: dict[str, bytes],
    additions: dict[str, bytes],
) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            seen: set[str] = set()
            with zipfile.ZipFile(
                tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
            ) as zout:
                for zi in zin.infolist():
                    if is_signature_entry(zi.filename):
                        continue
                    if zi.filename in seen:
                        raise RuntimeError(
                            f"Duplicate ZIP entry in source {jar_path.name}: {zi.filename}"
                        )
                    seen.add(zi.filename)
                    data = replacements.get(zi.filename)
                    if data is None:
                        data = zin.read(zi.filename)
                    out_zi = zipfile.ZipInfo(zi.filename, date_time=zi.date_time)
                    out_zi.external_attr = zi.external_attr
                    out_zi.create_system = zi.create_system
                    out_zi.comment = zi.comment
                    out_zi.compress_type = (
                        zipfile.ZIP_STORED
                        if _should_store(zi.filename, zi.compress_type)
                        else zipfile.ZIP_DEFLATED
                    )
                    write_zip_entry(zout, out_zi, data)
                for add_name in sorted(additions):
                    if add_name in seen:
                        raise RuntimeError(f"Addition collides with existing entry: {add_name}")
                    seen.add(add_name)
                    out_zi = zipfile.ZipInfo(add_name, date_time=NEW_ENTRY_DATE)
                    out_zi.external_attr = 0o644 << 16
                    out_zi.compress_type = zipfile.ZIP_DEFLATED
                    write_zip_entry(zout, out_zi, additions[add_name])
        with zipfile.ZipFile(tmp_path, "r") as zchk:
            names = zchk.namelist()
            if len(names) != len(set(names)):
                raise RuntimeError(f"Duplicate entries in rewritten JAR {jar_path.name}")
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def process_jar(jar_path: Path, apply: bool) -> int:
    adds: dict[str, bytes] = {}
    repls: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        if not any(n.startswith("hunternif/mc/impl/atlas/") for n in names):
            raise RuntimeError(f"{jar_path.name} does not contain Antique Atlas classes")
        for biome_id, tset in sorted(BIOME_TILES.items()):
            _verify_texture_set(zf, names, tset)
            ns, bpath = biome_id.split(":", 1)
            entry = f"assets/{ns}/atlas/tiles/{bpath}.json"
            payload = _dump_json({"version": 1, "texture_set": f"antiqueatlas:{tset}"})
            if entry not in names:
                adds[entry] = payload
            elif zf.read(entry) != payload:
                repls[entry] = payload

    if not adds and not repls:
        print(f"[s70-vio-caldera] {jar_path.name}: OK")
        return 0
    if not apply:
        print(
            f"[s70-vio-caldera] {jar_path.name}: PENDING "
            f"(+{len(adds)} added, {len(repls)} updated)"
        )
        return 1
    _rewrite_jar(jar_path, repls, adds)
    print(
        f"[s70-vio-caldera] {jar_path.name}: PATCHED "
        f"(+{len(adds)} added, {len(repls)} updated)"
    )
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Check only (no writes)")
    mode.add_argument("--apply", action="store_true", help="Apply idempotently")
    parser.add_argument("target", type=Path, help=f"Path to {TARGET_JAR} or mods directory")
    args = parser.parse_args()

    jar_path = _resolve_jar(args.target.resolve())
    if jar_path is None:
        print(f"[s70-vio-caldera] ERROR: target not found: {args.target}", file=sys.stderr)
        return 2
    try:
        return process_jar(jar_path, apply=args.apply)
    except Exception as exc:
        print(f"[s70-vio-caldera] ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
