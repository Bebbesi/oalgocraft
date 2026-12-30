#!/usr/bin/env python3
"""Deterministic, idempotent MaterialBaker missing-particle patcher (MC 26.4 / Java 25).

Covers all 8 MaterialBaker missing `particle` texture reference cases reported on
pre-v1.0.54 builds across two mod suite JARs, and closes a latent gap missed by
`patch_v54_zero_client_errors_26_4.py`:

  1. ImmersiveEngineering-Suite-26.4.jar
     - Ensures `textures.particle` is set at ALL three model layers (`root`,
       `inner_model` [`immersiveengineering:mirror`], and `inner_model.inner_model`
       [`neoforge:obj`]) on the 3 `immersivecooking` mirrored split multiblock models:
         * `assets/immersivecooking/models/block/multiblock/cookpot_mirrored_split.json`
         * `assets/immersivecooking/models/block/multiblock/food_fermenter_mirrored_split.json`
         * `assets/immersivecooking/models/block/multiblock/slicer_mirrored_split.json`
     - `patch_v54_zero_client_errors_26_4.py` only added top-level `textures.particle`,
       leaving `inner_model` (`MirroredUnbakedModel`, `parent == null`) without
       `textures.particle` unlike all 21 `immersiveengineering` mirrored split models.
       Because `UnbakedSplitModel` resolves `inner_model` via
       `ModelBaker.resolveInlineModel`, `MirroredUnbakedModel.getTopTextureSlots()`
       would otherwise omit `particle`.

  2. TaCZ-Suite-26.4.jar
     - Ensures `"textures": {"particle": "minecraft:block/stone"}` (matching `tacz`'s
       own `builtin/entity` models) on all 5 `builtin/entity` item models:
         * `assets/lrtactical/models/item/consumable.json`
         * `assets/lrtactical/models/item/flash_shield.json`
         * `assets/lrtactical/models/item/throwable.json`
         * `assets/tacz_tactical_breaching/models/item/flashbang_grenade.json`
         * `assets/tacz_tactical_breaching/models/item/frag_grenade.json`
     - Already satisfied on v1.0.72 baseline (0-byte no-op); enforced here so
       re-running from an unpatched/pre-v54 JAR cleanly repairs all 8 refs.

Composable and commutative with `patch_v54_zero_client_errors_26_4.py` (stdlib-only;
no `.class`, `.png`, or `.ogg` edits). Strips `.SF/.RSA/.DSA/.EC` signatures, forces
`ZIP_STORED` on directories and `META-INF/jarjar/*.jar` / `META-INF/jars/*.jar`,
checks zero duplicate ZIP entries + `testzip() is None`, and replaces atomically.

Usage:
  python port/tools/patch_s70_materialbaker_26_4.py --check <jar_or_mods_dir>
  python port/tools/patch_s70_materialbaker_26_4.py --apply <jar_or_mods_dir>
Exit code: 0 up-to-date or patched, 1 pending changes (--check), 2 error.
"""
from __future__ import annotations

import argparse
import json
import sys
import zipfile
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import (
    atomic_replace,
    is_signature_entry,
    verify_zip_integrity,
    write_zip_entry,
)

TARGET_JARS = (
    "ImmersiveEngineering-Suite-26.4.jar",
    "TaCZ-Suite-26.4.jar",
)

IMMERSIVECOOKING_MIRRORED_PARTICLES: dict[str, str] = {
    "assets/immersivecooking/models/block/multiblock/cookpot_mirrored_split.json":
        "immersivecooking:block/multiblock/cookpot",
    "assets/immersivecooking/models/block/multiblock/food_fermenter_mirrored_split.json":
        "immersivecooking:block/multiblock/multiblock_base",
    "assets/immersivecooking/models/block/multiblock/slicer_mirrored_split.json":
        "immersivecooking:block/multiblock/slicer",
}

TACZ_BUILTIN_ENTITY_PARTICLE_MODELS: tuple[str, ...] = (
    "assets/lrtactical/models/item/consumable.json",
    "assets/lrtactical/models/item/flash_shield.json",
    "assets/lrtactical/models/item/throwable.json",
    "assets/tacz_tactical_breaching/models/item/flashbang_grenade.json",
    "assets/tacz_tactical_breaching/models/item/frag_grenade.json",
)

DEFAULT_BUILTIN_PARTICLE = "minecraft:block/stone"


def _dump_json(obj: Any) -> bytes:
    return (json.dumps(obj, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def _should_store(name: str, orig_compress_type: int) -> bool:
    if name.endswith("/"):
        return True
    low = name.lower()
    if low.startswith(("meta-inf/jarjar/", "meta-inf/jars/")) and low.endswith(".jar"):
        return True
    return orig_compress_type == zipfile.ZIP_STORED


def _rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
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


def _ensure_particle(node: Any, particle_tex: str) -> bool:
    """Ensure dict `node` has `textures.particle == particle_tex`. Return True if changed."""
    if not isinstance(node, dict):
        return False
    texs = node.get("textures")
    if isinstance(texs, dict) and texs.get("particle") == particle_tex:
        return False
    if not isinstance(texs, dict):
        texs = {}
        node["textures"] = texs
    texs["particle"] = particle_tex
    return True


def _ensure_any_particle(node: dict[str, Any], default_tex: str) -> bool:
    """Ensure dict `node` has a non-empty string `textures.particle`. Return True if changed."""
    texs = node.get("textures")
    if isinstance(texs, dict):
        existing = texs.get("particle")
        if isinstance(existing, str) and existing.strip():
            return False
    else:
        texs = {}
        node["textures"] = texs
    texs["particle"] = default_tex
    return True


def patch_immersiveengineering_suite(jar_path: Path, apply: bool) -> bool:
    repls: dict[str, bytes] = {}
    layers_updated: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for entry, particle_tex in sorted(IMMERSIVECOOKING_MIRRORED_PARTICLES.items()):
            if entry not in names:
                raise RuntimeError(f"{jar_path.name}: missing {entry}")
            ns, rel = particle_tex.split(":", 1)
            tex_png = f"assets/{ns}/textures/{rel}.png"
            if tex_png not in names:
                raise RuntimeError(f"{jar_path.name}: missing particle texture {tex_png}")
            obj = json.loads(zf.read(entry).decode("utf-8-sig"))
            changed_layers: list[str] = []
            if _ensure_particle(obj, particle_tex):
                changed_layers.append("top")
            inner = obj.get("inner_model")
            if not isinstance(inner, dict):
                raise RuntimeError(f"{jar_path.name}: {entry} missing inner_model object")
            if _ensure_particle(inner, particle_tex):
                changed_layers.append("inner_mirror")
            inner_obj = inner.get("inner_model")
            if isinstance(inner_obj, dict) and _ensure_particle(inner_obj, particle_tex):
                changed_layers.append("inner_obj")
            if changed_layers:
                repls[entry] = _dump_json(obj)
                layers_updated.append(f"{Path(entry).name}[{','.join(changed_layers)}]")
    if not repls:
        print(f"[s70-materialbaker] {jar_path.name}: OK")
        return False
    if apply:
        _rewrite_jar(jar_path, repls)
    print(
        f"[s70-materialbaker] {jar_path.name}: {'PATCHED' if apply else 'PENDING'} "
        f"({len(repls)} models: {'; '.join(layers_updated)})"
    )
    return True


def patch_tacz_suite(jar_path: Path, apply: bool) -> bool:
    repls: dict[str, bytes] = {}
    models_updated: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for entry in TACZ_BUILTIN_ENTITY_PARTICLE_MODELS:
            if entry not in names:
                raise RuntimeError(f"{jar_path.name}: missing {entry}")
            obj = json.loads(zf.read(entry).decode("utf-8-sig"))
            if _ensure_any_particle(obj, DEFAULT_BUILTIN_PARTICLE):
                repls[entry] = _dump_json(obj)
                models_updated.append(entry.split("/")[1] + ":" + Path(entry).stem)
    if not repls:
        print(f"[s70-materialbaker] {jar_path.name}: OK")
        return False
    if apply:
        _rewrite_jar(jar_path, repls)
    print(
        f"[s70-materialbaker] {jar_path.name}: {'PATCHED' if apply else 'PENDING'} "
        f"({len(repls)} builtin/entity models: {', '.join(models_updated)})"
    )
    return True


def _detect_jars(target: Path) -> list[tuple[Path, str]]:
    if target.is_file():
        with zipfile.ZipFile(target, "r") as zf:
            names = set(zf.namelist())
        if any(p in names for p in IMMERSIVECOOKING_MIRRORED_PARTICLES):
            return [(target, "ie")]
        if any(p in names for p in TACZ_BUILTIN_ENTITY_PARTICLE_MODELS):
            return [(target, "tacz")]
        raise RuntimeError(f"Unsupported JAR for s70 MaterialBaker patcher: {target.name}")
    if target.is_dir():
        found: list[tuple[Path, str]] = []
        for jp in sorted(target.glob("*.jar")):
            if jp.name == "ImmersiveEngineering-Suite-26.4.jar":
                found.append((jp, "ie"))
            elif jp.name == "TaCZ-Suite-26.4.jar":
                found.append((jp, "tacz"))
        if not found:
            raise RuntimeError(f"None of {TARGET_JARS} found in {target}")
        return found
    raise RuntimeError(f"Target not found: {target}")


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--check", action="store_true", help="Check if patches are already applied (no writes)"
    )
    mode.add_argument("--apply", action="store_true", help="Apply patches idempotently")
    parser.add_argument(
        "target", type=Path, help="Single target JAR or mods directory containing target JARs"
    )
    args = parser.parse_args()

    try:
        targets = _detect_jars(args.target.resolve())
        any_pending = False
        for jp, kind in targets:
            if kind == "ie":
                if patch_immersiveengineering_suite(jp, apply=args.apply):
                    any_pending = True
            else:
                if patch_tacz_suite(jp, apply=args.apply):
                    any_pending = True
    except Exception as exc:
        print(f"[s70-materialbaker] ERROR: {exc}", file=sys.stderr)
        return 2

    if args.check:
        return 1 if any_pending else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
