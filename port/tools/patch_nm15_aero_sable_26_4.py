#!/usr/bin/env python3
"""Deterministic, idempotent patcher for Create-Suite-26.4.jar (Create Simulated 1.3.3).

Fixes three verified MC 26.4 / RenderPearl / Flywheel resource & shader bugs found during
the NM-15 Aeronautics / Offroad / Simulated / Sable / Veil / Aero-addons deep ABI audit:

  1. Vertex attribute location swap in `assets/simulated/shaders/native/end_sea_shadow.vsh`:
     - `EndSeaShadowPass` binds `DefaultVertexFormat.POSITION_TEX_COLOR`
       (location 0 = Position RGB32_FLOAT, location 1 = UV0 RG32_FLOAT,
       location 2 = Color RGBA8_UNORM) and `EndSeaShadowRenderer` emits vertices in
       `POSITION_TEX_COLOR` order (`addVertex().setUv().setColor()`).
     - `end_sea_shadow.vsh` declared `location = 1` as `vec4 Color` and `location = 2`
       as `vec2 UV0` (swapped), causing vertex format mismatch / corrupted shadow alpha cutout.
     - Swaps locations 1 and 2 to match `DefaultVertexFormat.POSITION_TEX_COLOR`.

  2. Cross-stage UBO block interface mismatch in `assets/simulated/shaders/native/end_sea_layers.fsh`:
     - `NativeEndSeaLayers.LAYOUT` and `assets/simulated/shaders/native/end_sea_layers.vsh`
       declare `layout(std140) uniform EndSeaLayerParams` with 5 float fields
       (`CameraY`, `ShadowVolumeSize`, `StartY`, `OriginOffsetX`, `OriginOffsetZ`).
     - `end_sea_layers.fsh` omitted the trailing `OriginOffsetX` and `OriginOffsetZ` fields,
       violating GLSL 3.30+ / Vulkan SPIR-V named UBO block interface matching across stages.
     - Adds the two missing float fields to `EndSeaLayerParams` in `end_sea_layers.fsh`.

  3. Live missing-texture references in 9 `SimPartialModels` item sub-models:
     - `assets/simulated/models/item/creative_physics_staff/{core,core_glow,inner_cube,outer_cube,ring,sigma}.json`
       (loaded by `SimPartialModels.PHYSICS_STAFF_*`) referenced non-existent
       `"simulated:block/zapper_staff"` instead of `"simulated:item/zapper_staff"`
       (`assets/simulated/textures/item/zapper_staff.png`, already used by `item.json`).
     - `assets/simulated/models/item/plunger_launcher/{plunger_tether,spool_joint,tether_spool}.json`
       (loaded by `SimPartialModels.LAUNCHED_PLUNGER_*`) referenced non-existent
       `"simulated:block/plungerlauncher"` instead of `"simulated:item/plungerlauncher"`
       (`assets/simulated/textures/item/plungerlauncher.png`, already used by `item.json`).

Uses `jar_tools.rewrite_jar_atomic` to preserve ZIP entry order, timestamps, attributes,
and `ZIP_STORED` compression on nested JARs, with `testzip() is None` verification.

Usage:
  python -B port/tools/patch_nm15_aero_sable_26_4.py --check <Create-Suite-26.4.jar | mods_dir>
  python -B port/tools/patch_nm15_aero_sable_26_4.py --apply <Create-Suite-26.4.jar | mods_dir>
"""
from __future__ import annotations

import argparse
import json
import sys
import zipfile
from pathlib import Path

from jar_tools import rewrite_jar_atomic, sha256_file, verify_zip_integrity

JAR_NAME = "Create-Suite-26.4.jar"

END_SEA_SHADOW_VSH = "assets/simulated/shaders/native/end_sea_shadow.vsh"
END_SEA_LAYERS_FSH = "assets/simulated/shaders/native/end_sea_layers.fsh"

PARTIAL_MODEL_TEXTURE_FIXES: dict[str, tuple[str, str]] = {
    "assets/simulated/models/item/creative_physics_staff/core.json": (
        "simulated:block/zapper_staff",
        "simulated:item/zapper_staff",
    ),
    "assets/simulated/models/item/creative_physics_staff/core_glow.json": (
        "simulated:block/zapper_staff",
        "simulated:item/zapper_staff",
    ),
    "assets/simulated/models/item/creative_physics_staff/inner_cube.json": (
        "simulated:block/zapper_staff",
        "simulated:item/zapper_staff",
    ),
    "assets/simulated/models/item/creative_physics_staff/outer_cube.json": (
        "simulated:block/zapper_staff",
        "simulated:item/zapper_staff",
    ),
    "assets/simulated/models/item/creative_physics_staff/ring.json": (
        "simulated:block/zapper_staff",
        "simulated:item/zapper_staff",
    ),
    "assets/simulated/models/item/creative_physics_staff/sigma.json": (
        "simulated:block/zapper_staff",
        "simulated:item/zapper_staff",
    ),
    "assets/simulated/models/item/plunger_launcher/plunger_tether.json": (
        "simulated:block/plungerlauncher",
        "simulated:item/plungerlauncher",
    ),
    "assets/simulated/models/item/plunger_launcher/spool_joint.json": (
        "simulated:block/plungerlauncher",
        "simulated:item/plungerlauncher",
    ),
    "assets/simulated/models/item/plunger_launcher/tether_spool.json": (
        "simulated:block/plungerlauncher",
        "simulated:item/plungerlauncher",
    ),
}


def resolve_jar(target: Path) -> Path:
    if target.is_dir():
        jar = target / JAR_NAME
        if not jar.is_file():
            raise FileNotFoundError(f"Could not find {JAR_NAME} inside {target}")
        return jar
    if not target.is_file():
        raise FileNotFoundError(f"Target JAR not found: {target}")
    return target


def patch_end_sea_shadow_vsh(raw: bytes) -> tuple[bytes, str]:
    """Fix swapped Color/UV0 attribute locations to match DefaultVertexFormat.POSITION_TEX_COLOR."""
    text = raw.decode("utf-8")
    nl = "\r\n" if "\r\n" in text else "\n"
    old_block = (
        f"layout(location = 0) in vec3 Position;{nl}"
        f"layout(location = 1) in vec4 Color;{nl}"
        f"layout(location = 2) in vec2 UV0;"
    )
    new_block = (
        f"layout(location = 0) in vec3 Position;{nl}"
        f"layout(location = 1) in vec2 UV0;{nl}"
        f"layout(location = 2) in vec4 Color;"
    )
    if new_block in text:
        return raw, "ok"
    if old_block not in text:
        raise ValueError(f"Unexpected vertex layout in {END_SEA_SHADOW_VSH}")
    patched = text.replace(old_block, new_block, 1)
    return patched.encode("utf-8"), "pending"


def patch_end_sea_layers_fsh(raw: bytes) -> tuple[bytes, str]:
    """Match EndSeaLayerParams std140 UBO block declaration across vertex and fragment stages."""
    text = raw.decode("utf-8")
    nl = "\r\n" if "\r\n" in text else "\n"
    old_block = (
        f"layout(std140) uniform EndSeaLayerParams {{{nl}"
        f"    float CameraY;{nl}"
        f"    float ShadowVolumeSize;{nl}"
        f"    float StartY;{nl}"
        f"}};"
    )
    new_block = (
        f"layout(std140) uniform EndSeaLayerParams {{{nl}"
        f"    float CameraY;{nl}"
        f"    float ShadowVolumeSize;{nl}"
        f"    float StartY;{nl}"
        f"    float OriginOffsetX;{nl}"
        f"    float OriginOffsetZ;{nl}"
        f"}};"
    )
    if new_block in text:
        return raw, "ok"
    if old_block not in text:
        raise ValueError(f"Unexpected EndSeaLayerParams UBO block in {END_SEA_LAYERS_FSH}")
    patched = text.replace(old_block, new_block, 1)
    return patched.encode("utf-8"), "pending"


def patch_model_texture(entry: str, raw: bytes, old_tex: str, new_tex: str) -> tuple[bytes, str]:
    """Rewrite missing block/* texture reference to existing item/* texture in a model JSON."""
    text = raw.decode("utf-8")
    # Validate source JSON
    data = json.loads(text)
    textures = data.get("textures")
    if not isinstance(textures, dict):
        raise ValueError(f"No textures dict in {entry}")
    has_old = any(v == old_tex for v in textures.values())
    has_new = any(v == new_tex for v in textures.values())
    if not has_old and has_new:
        return raw, "ok"
    if not has_old:
        raise ValueError(f"Expected {old_tex!r} or {new_tex!r} in {entry}, got {textures!r}")
    patched_text = text.replace(f'"{old_tex}"', f'"{new_tex}"')
    # Verify patched JSON is valid and clean
    patched_data = json.loads(patched_text)
    if any(v == old_tex for v in patched_data.get("textures", {}).values()):
        raise ValueError(f"Failed to replace all {old_tex!r} references in {entry}")
    return patched_text.encode("utf-8"), "pending"


def inspect_and_plan(jar_path: Path) -> tuple[dict[str, bytes], list[str], list[str]]:
    """Inspect jar and return (replacements, ok_items, pending_items)."""
    replacements: dict[str, bytes] = {}
    ok_items: list[str] = []
    pending_items: list[str] = []

    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        required_entries = [END_SEA_SHADOW_VSH, END_SEA_LAYERS_FSH, *PARTIAL_MODEL_TEXTURE_FIXES.keys()]
        missing = [e for e in required_entries if e not in names]
        if missing:
            raise ValueError(f"Missing expected entries in {jar_path.name}: {missing}")

        # Verify target textures actually exist in the JAR
        for req_tex in (
            "assets/simulated/textures/item/zapper_staff.png",
            "assets/simulated/textures/item/plungerlauncher.png",
        ):
            if req_tex not in names:
                raise ValueError(f"Expected target texture missing from {jar_path.name}: {req_tex}")

        # 1. end_sea_shadow.vsh
        patched, status = patch_end_sea_shadow_vsh(zf.read(END_SEA_SHADOW_VSH))
        if status == "ok":
            ok_items.append(END_SEA_SHADOW_VSH)
        else:
            replacements[END_SEA_SHADOW_VSH] = patched
            pending_items.append(END_SEA_SHADOW_VSH)

        # 2. end_sea_layers.fsh
        patched, status = patch_end_sea_layers_fsh(zf.read(END_SEA_LAYERS_FSH))
        if status == "ok":
            ok_items.append(END_SEA_LAYERS_FSH)
        else:
            replacements[END_SEA_LAYERS_FSH] = patched
            pending_items.append(END_SEA_LAYERS_FSH)

        # 3. 9 live SimPartialModels item models
        for entry, (old_tex, new_tex) in sorted(PARTIAL_MODEL_TEXTURE_FIXES.items()):
            patched, status = patch_model_texture(entry, zf.read(entry), old_tex, new_tex)
            if status == "ok":
                ok_items.append(entry)
            else:
                replacements[entry] = patched
                pending_items.append(entry)

    return replacements, ok_items, pending_items


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Verify patch state without modifying the JAR")
    mode.add_argument("--apply", action="store_true", help="Apply patch idempotently in place")
    parser.add_argument("target", type=Path, help="Path to Create-Suite-26.4.jar or mods directory")
    args = parser.parse_args(argv)

    try:
        jar_path = resolve_jar(args.target)
    except FileNotFoundError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    try:
        replacements, ok_items, pending_items = inspect_and_plan(jar_path)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    total = len(ok_items) + len(pending_items)
    if args.check:
        if pending_items:
            print(f"PENDING ({len(pending_items)}/{total}) in {jar_path.name}:")
            for item in pending_items:
                print(f"  - {item}")
            return 1
        verify_zip_integrity(jar_path)
        print(f"OK ({len(ok_items)}/{total} entries patched, ZIP integrity verified) in {jar_path.name}")
        return 0

    # --apply
    if not replacements:
        verify_zip_integrity(jar_path)
        print(f"ALREADY APPLIED ({len(ok_items)}/{total} entries) in {jar_path.name} (sha256={sha256_file(jar_path)[:16]})")
        return 0

    before_sha = sha256_file(jar_path)
    rewrite_jar_atomic(jar_path, replacements)
    after_sha = sha256_file(jar_path)

    # Self-verify immediately after apply
    post_repl, post_ok, post_pending = inspect_and_plan(jar_path)
    if post_repl or post_pending:
        print(f"ERROR: post-apply verification failed, still pending: {post_pending}", file=sys.stderr)
        return 2
    verify_zip_integrity(jar_path)
    print(
        f"APPLIED ({len(replacements)}/{total} entries updated) to {jar_path.name} "
        f"[sha256 {before_sha[:16]} -> {after_sha[:16]}]"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
