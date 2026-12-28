#!/usr/bin/env python3
"""Deterministic, idempotent patcher for Create-Suite-26.4.jar (Wave 2 NM-15 Shaders & Icons).

Fixes verified MC 26.4 / Vulkan 1.2 / RenderPearl / FML 13 shader and metadata defects
found during the NM-15 shader & icon audit (excluding the 2 `simulated` shaders already
patched by `patch_nm15_aero_sable_26_4.py`: `end_sea_shadow.vsh` & `end_sea_layers.fsh`):

  1. 7 missing `iconFile` entries in `META-INF/neoforge.mods.toml` (from
     `port/docs/UNIFIED_ADDONS_MANIFEST.md` Pre-Flight Validation Warnings):
     - `aeronautics_joystick` -> `assets/aeronautics_joystick/textures/item/joystick.png`
     - `azimuth`              -> `assets/azimuth/textures/item/ponder_coordinate.png`
     - `analogleverdrag`      -> `assets/analogleverdrag/textures/gui/crank/base.png`
     - `linearbearing`        -> `assets/linearbearing/textures/block/linear_bearing.png`
     - `morepropulsion`       -> `assets/morepropulsion/textures/block/engine_mount_front.png`
     - `shield_generators`    -> `aeronautics.png` (mod ships 0 PNGs under `assets/shield_generators/`)
     - `struts`               -> `assets/bits_n_bobs/textures/block/wooden_girder_strut_attachment.png`
       (mod ships 0 PNGs under `assets/struts/`; library powers `bits_n_bobs` girder struts)
     Every referenced PNG is validated to exist inside `Create-Suite-26.4.jar` with a valid
     PNG signature, and the updated TOML is verified with `tomllib.loads` without altering
     any other `[[mods]]`, `[[mixins]]`, `[[accessTransformers]]`, or `[[dependencies.*]]` entry.

  2. Vulkan 1.2 non-opaque loose uniform error in live `SimRenderTypes.ROPE` vertex shader
     `assets/simulated/shaders/native/rope.vsh`:
     - Declared `uniform float VeilBlockFaceBrightness[6];` outside any UBO block, failing
       Vulkan 1.2 SPIR-V compilation (`non-opaque uniforms outside a block : not allowed when
       using GLSL for Vulkan`) and relying on Veil runtime default UBO rewriting while
       `SimRenderTypes.ROPE` binds `shaderState("simulated:native/rope", false)` with
       `standardUniformLayout()` (`DynamicTransforms`, `Projection`, `Fog`, `Globals`, `Lighting`).
     - Replaces `VeilBlockFaceBrightness[6]` + `block_brightness(Normal)` with
       `#include <minecraft:light.glsl>` and
       `minecraft_mix_light(Light0_Direction, Light1_Direction, Normal, Color)` — matching
       `assets/simulated/shaders/native/spring.vsh` and `assets/simulated/shaders/core/rope/rope.vsh`
       and preserving `Color.a`.

  3. Illegal `#version 330` directive inside `#moj_import` include file
     `assets/aeronautics/shaders/include/util.glsl`:
     - When imported by `assets/aeronautics/shaders/core/burner_flame.fsh`, caused a hard
       GLSL/Vulkan 1.2 compile error (`#version : must occur first in shader`).
     - Removes the leading `#version 330` line (matching `burner_util.glsl` and vanilla includes).

  4. Out-of-bounds array write (`circle_positions[6]` on `vec2[6]`) in
     `assets/aeronautics/shaders/core/burner_flame.fsh` and
     `assets/aeronautics/pinwheel/shaders/program/burner_flame.fsh`:
     - `index = clamp(index, 0, count);` allowed `index == count` (6) at exact wrap phases
       (`normal_y == 0.0`). Tightens to `count - 1` (and matching bound in `cutout_circles`).

Uses `jar_tools.rewrite_jar_atomic` to preserve ZIP entry order, timestamps, attributes,
and `ZIP_STORED` compression on nested JARs, with `testzip() is None` verification.

Usage:
  python -B port/tools/patch_nm15_shaders_icons_26_4.py --check <Create-Suite-26.4.jar | mods_dir>
  python -B port/tools/patch_nm15_shaders_icons_26_4.py --apply <Create-Suite-26.4.jar | mods_dir>

Exit codes: 0 ok/applied, 1 pending changes (--check), 2 error.
"""
from __future__ import annotations

import argparse
import re
import sys
import tomllib
import zipfile
from pathlib import Path

from jar_tools import rewrite_jar_atomic, sha256_file, verify_zip_integrity

JAR_NAME = "Create-Suite-26.4.jar"
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"

MODS_TOML = "META-INF/neoforge.mods.toml"
ROPE_VSH = "assets/simulated/shaders/native/rope.vsh"
AERO_UTIL_GLSL = "assets/aeronautics/shaders/include/util.glsl"
AERO_CORE_BURNER_FSH = "assets/aeronautics/shaders/core/burner_flame.fsh"
AERO_PINWHEEL_BURNER_FSH = "assets/aeronautics/pinwheel/shaders/program/burner_flame.fsh"

MISSING_ICON_MAP: dict[str, str] = {
    "aeronautics_joystick": "assets/aeronautics_joystick/textures/item/joystick.png",
    "azimuth": "assets/azimuth/textures/item/ponder_coordinate.png",
    "analogleverdrag": "assets/analogleverdrag/textures/gui/crank/base.png",
    "linearbearing": "assets/linearbearing/textures/block/linear_bearing.png",
    "morepropulsion": "assets/morepropulsion/textures/block/engine_mount_front.png",
    "shield_generators": "aeronautics.png",
    "struts": "assets/bits_n_bobs/textures/block/wooden_girder_strut_attachment.png",
}

ROPE_VSH_OLD = (
    "#version 330\r\n"
    "#extension GL_ARB_separate_shader_objects : require\r\n"
    "#include <minecraft:dynamictransforms.glsl>\r\n"
    "#include <minecraft:projection.glsl>\r\n"
    "#include <minecraft:fog.glsl>\r\n"
    "layout(location=0) in vec3 Position;\r\n"
    "layout(location=1) in vec4 Color;\r\n"
    "layout(location=2) in vec2 UV0;\r\n"
    "layout(location=3) in ivec2 UV2;\r\n"
    "uniform sampler2D Sampler2;\r\n"
    "layout(location=4) in vec3 Normal;\r\n"
    "uniform float VeilBlockFaceBrightness[6];\r\n"
    "layout(location=0) out float sphericalDistance;\r\n"
    "layout(location=1) out float cylindricalDistance;\r\n"
    "layout(location=2) out vec2 texCoord;\r\n"
    "layout(location=3) out vec4 vertexColor;\r\n"
    "layout(location=4) out vec4 lightColor;\r\n"
    "float block_brightness(vec3 n) {\r\n"
    "    return pow(clamp(-n.y,0.0,1.0),3.0)*VeilBlockFaceBrightness[0]\r\n"
    "         + pow(clamp( n.y,0.0,1.0),3.0)*VeilBlockFaceBrightness[1]\r\n"
    "         + pow(clamp(-n.z,0.0,1.0),2.0)*VeilBlockFaceBrightness[2]\r\n"
    "         + pow(clamp( n.z,0.0,1.0),2.0)*VeilBlockFaceBrightness[3]\r\n"
    "         + pow(clamp(-n.x,0.0,1.0),2.0)*VeilBlockFaceBrightness[4]\r\n"
    "         + pow(clamp( n.x,0.0,1.0),2.0)*VeilBlockFaceBrightness[5];\r\n"
    "}\r\n"
    "void main() {\r\n"
    "    gl_Position=ProjMat*ModelViewMat*vec4(Position,1);\r\n"
    "    sphericalDistance=fog_spherical_distance(Position); cylindricalDistance=fog_cylindrical_distance(Position);\r\n"
    "    texCoord=UV0; vertexColor=Color*block_brightness(Normal); lightColor=texture(Sampler2,clamp(UV2/256.0,vec2(0.5/16.0),vec2(15.5/16.0)));\r\n"
    "}\r\n"
)

ROPE_VSH_NEW = (
    "#version 330\r\n"
    "#extension GL_ARB_separate_shader_objects : require\r\n"
    "#include <minecraft:dynamictransforms.glsl>\r\n"
    "#include <minecraft:projection.glsl>\r\n"
    "#include <minecraft:fog.glsl>\r\n"
    "#include <minecraft:light.glsl>\r\n"
    "layout(location=0) in vec3 Position;\r\n"
    "layout(location=1) in vec4 Color;\r\n"
    "layout(location=2) in vec2 UV0;\r\n"
    "layout(location=3) in ivec2 UV2;\r\n"
    "uniform sampler2D Sampler2;\r\n"
    "layout(location=4) in vec3 Normal;\r\n"
    "layout(location=0) out float sphericalDistance;\r\n"
    "layout(location=1) out float cylindricalDistance;\r\n"
    "layout(location=2) out vec2 texCoord;\r\n"
    "layout(location=3) out vec4 vertexColor;\r\n"
    "layout(location=4) out vec4 lightColor;\r\n"
    "void main() {\r\n"
    "    gl_Position=ProjMat*ModelViewMat*vec4(Position,1);\r\n"
    "    sphericalDistance=fog_spherical_distance(Position); cylindricalDistance=fog_cylindrical_distance(Position);\r\n"
    "    texCoord=UV0; vertexColor=minecraft_mix_light(Light0_Direction,Light1_Direction,Normal,Color); lightColor=texture(Sampler2,clamp(UV2/256.0,vec2(0.5/16.0),vec2(15.5/16.0)));\r\n"
    "}\r\n"
)


def resolve_jar(target: Path) -> Path:
    if target.is_file():
        return target
    if target.is_dir():
        cand = target / JAR_NAME
        if cand.is_file():
            return cand
        raise FileNotFoundError(f"{JAR_NAME} not found in {target}")
    raise FileNotFoundError(f"Target does not exist: {target}")


def patch_mods_toml(toml_text: str, zf: zipfile.ZipFile) -> tuple[str, list[str]]:
    """Insert missing `iconFile` lines for the 7 target mods without disturbing any other entry."""
    names_set = set(zf.namelist())
    for mod_id, icon_path in MISSING_ICON_MAP.items():
        if icon_path not in names_set:
            raise RuntimeError(f"Icon target for {mod_id} missing from JAR: {icon_path}")
        raw_png = zf.read(icon_path)
        if not raw_png.startswith(PNG_SIGNATURE):
            raise RuntimeError(f"Icon target for {mod_id} is not a valid PNG: {icon_path}")

    parsed_before = tomllib.loads(toml_text)
    mods_before = {m["modId"]: m for m in parsed_before.get("mods", []) if "modId" in m}
    for mod_id in MISSING_ICON_MAP:
        if mod_id not in mods_before:
            raise RuntimeError(f"Expected [[mods]] entry {mod_id!r} missing from {MODS_TOML}")

    # Preserve exact line endings
    eol = "\r\n" if "\r\n" in toml_text else "\n"
    sections = re.split(r"(?m)(?=^\[\[mods\]\]\s*$)", toml_text)
    updated_mods: list[str] = []
    out_sections: list[str] = []

    for sec in sections:
        if not sec.startswith("[[mods]]"):
            out_sections.append(sec)
            continue
        # Only inspect the [[mods]] header itself (up to the next [[...]] or [...] table)
        split_next = re.split(r"(?m)(?=^\[)", sec[len("[[mods]]"):], maxsplit=1)
        mod_body = "[[mods]]" + split_next[0]
        rest = split_next[1] if len(split_next) > 1 else ""

        m_id = re.search(r'(?m)^modId\s*=\s*"([^"]+)"\s*$', mod_body)
        if not m_id or m_id.group(1) not in MISSING_ICON_MAP:
            out_sections.append(sec)
            continue

        mod_id = m_id.group(1)
        icon_path = MISSING_ICON_MAP[mod_id]
        has_icon = re.search(r"(?m)^iconFile\s*=", mod_body) is not None
        has_logo = re.search(r"(?m)^logoFile\s*=", mod_body) is not None
        if has_icon or has_logo:
            out_sections.append(sec)
            continue

        # Insert iconFile right after displayName = ... (or after modId if displayName absent)
        m_anchor = re.search(r'(?m)^displayName\s*=\s*"[^"]*"\s*$', mod_body) or m_id
        insert_pos = m_anchor.end()
        new_body = mod_body[:insert_pos] + f'{eol}iconFile = "{icon_path}"' + mod_body[insert_pos:]
        out_sections.append(new_body + rest)
        updated_mods.append(mod_id)

    new_text = "".join(out_sections)
    # Validate TOML integrity and ensure no unrelated mod entries changed
    parsed_after = tomllib.loads(new_text)
    mods_after = {m["modId"]: m for m in parsed_after.get("mods", []) if "modId" in m}
    if len(parsed_after.get("mods", [])) != len(parsed_before.get("mods", [])):
        raise RuntimeError(f"{MODS_TOML} [[mods]] count changed unexpectedly!")
    for mod_id, orig in mods_before.items():
        after = mods_after.get(mod_id)
        if mod_id in updated_mods:
            expected = dict(orig)
            expected["iconFile"] = MISSING_ICON_MAP[mod_id]
            if after != expected:
                raise RuntimeError(f"Unexpected diff in [[mods]] entry {mod_id}")
        elif after != orig:
            raise RuntimeError(f"Unrelated [[mods]] entry {mod_id} was modified!")
    for key in parsed_before:
        if key != "mods" and parsed_after.get(key) != parsed_before.get(key):
            raise RuntimeError(f"Unrelated top-level TOML section {key!r} was modified!")

    return new_text, updated_mods


def patch_rope_vsh(raw_text: str) -> tuple[str, bool]:
    norm = raw_text.replace("\r\n", "\n")
    old_norm = ROPE_VSH_OLD.replace("\r\n", "\n")
    new_norm = ROPE_VSH_NEW.replace("\r\n", "\n")
    if norm == new_norm:
        return raw_text, False
    if norm == old_norm:
        out = ROPE_VSH_NEW if "\r\n" in raw_text else new_norm
        return out, True
    raise RuntimeError(f"Unexpected contents in {ROPE_VSH}")


def patch_aero_util_glsl(raw_text: str) -> tuple[str, bool]:
    if not re.match(r"^\s*#version\s+330\b", raw_text):
        if "vec2 posterize(" in raw_text:
            return raw_text, False
        raise RuntimeError(f"Unexpected contents in {AERO_UTIL_GLSL}")
    new_text = re.sub(r"^\s*#version\s+330\s*\r?\n(?:\r?\n)?", "", raw_text, count=1)
    return new_text, True


def patch_burner_fsh(entry: str, raw_text: str) -> tuple[str, bool]:
    changed = False
    new_text = raw_text
    if "index = clamp(index, 0, count);" in new_text:
        new_text = new_text.replace("index = clamp(index, 0, count);", "index = clamp(index, 0, count - 1);", 1)
        changed = True
    if "index = min(max(index, 0), count);" in new_text:
        new_text = new_text.replace("index = min(max(index, 0), count);", "index = min(max(index, 0), count - 1);", 1)
        changed = True
    if not changed:
        if "index = clamp(index, 0, count - 1);" in raw_text:
            return raw_text, False
        raise RuntimeError(f"Unexpected contents in {entry}")
    return new_text, True


def compute_patches(jar_path: Path) -> tuple[dict[str, bytes], list[str]]:
    replacements: dict[str, bytes] = {}
    pending_desc: list[str] = []

    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for req in (MODS_TOML, ROPE_VSH, AERO_UTIL_GLSL, AERO_CORE_BURNER_FSH, AERO_PINWHEEL_BURNER_FSH):
            if req not in names:
                raise RuntimeError(f"Required entry missing from {jar_path.name}: {req}")

        # 1. 7 missing iconFile warnings in META-INF/neoforge.mods.toml
        toml_raw = zf.read(MODS_TOML).decode("utf-8")
        toml_new, updated_mods = patch_mods_toml(toml_raw, zf)
        if updated_mods:
            replacements[MODS_TOML] = toml_new.encode("utf-8")
            pending_desc.append(f"{MODS_TOML} (+{len(updated_mods)} iconFile: {', '.join(updated_mods)})")

        # 2. Vulkan 1.2 loose uniform fix in assets/simulated/shaders/native/rope.vsh
        rope_raw = zf.read(ROPE_VSH).decode("utf-8")
        rope_new, rope_changed = patch_rope_vsh(rope_raw)
        if rope_changed:
            replacements[ROPE_VSH] = rope_new.encode("utf-8")
            pending_desc.append(f"{ROPE_VSH} (replace loose VeilBlockFaceBrightness[6] with minecraft:light.glsl)")

        # 3. Illegal #version 330 in assets/aeronautics/shaders/include/util.glsl
        util_raw = zf.read(AERO_UTIL_GLSL).decode("utf-8")
        util_new, util_changed = patch_aero_util_glsl(util_raw)
        if util_changed:
            replacements[AERO_UTIL_GLSL] = util_new.encode("utf-8")
            pending_desc.append(f"{AERO_UTIL_GLSL} (remove illegal #version 330 in include)")

        # 4. Out-of-bounds circle_positions[count] clamp in burner_flame.fsh (core + pinwheel)
        for entry in (AERO_CORE_BURNER_FSH, AERO_PINWHEEL_BURNER_FSH):
            raw = zf.read(entry).decode("utf-8")
            new, changed = patch_burner_fsh(entry, raw)
            if changed:
                replacements[entry] = new.encode("utf-8")
                pending_desc.append(f"{entry} (clamp circle_positions index to count - 1)")

    return replacements, pending_desc


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Exit 0 if up to date, 1 if patches pending")
    mode.add_argument("--apply", action="store_true", help="Apply patches atomically and verify ZIP integrity")
    ap.add_argument("target", type=Path, help=f"Path to {JAR_NAME} or mods directory containing it")
    args = ap.parse_args()

    try:
        jar_path = resolve_jar(args.target)
        replacements, pending_desc = compute_patches(jar_path)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    if not replacements:
        print(f"OK: {jar_path.name} (all 7 iconFile entries + 4 shader fixes already applied)")
        return 0

    if args.check:
        print(f"PENDING ({len(replacements)} entries) in {jar_path.name}:")
        for d in pending_desc:
            print(f"  - {d}")
        return 1

    try:
        rewrite_jar_atomic(jar_path, replacements)
        verify_zip_integrity(jar_path)
    except Exception as exc:
        print(f"ERROR applying patches to {jar_path.name}: {exc}", file=sys.stderr)
        return 2

    print(f"PATCHED {jar_path.name} ({len(replacements)} entries) sha256={sha256_file(jar_path)}")
    for d in pending_desc:
        print(f"  - {d}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
