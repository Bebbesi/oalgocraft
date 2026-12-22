#!/usr/bin/env python3
"""p3t fix: The Bumblezone `bumblezone_essence` shader MC 26.4 Vulkan SPIR-V compatibility.

Root cause (v3 client boot run8 on nerv 2026-12-22):
  `the_bumblezone:pipeline/bumblezone_essence` in `the_bumblezone-26.4.jar` failed Vulkan
  SPIR-V GLSL compilation during `ShaderManager.apply`, causing Minecraft to reject all
  resource packs with `Failed to load required shader programs: - the_bumblezone:pipeline/bumblezone_essence`.
  Both `assets/the_bumblezone/shaders/core/rendertype_bumblezone_essence.vsh` and `.fsh`
  still used pre-26.4 OpenGL shader syntax:
    - Legacy `#moj_import <minecraft:...>` directives (duplicate `projection.glsl` in `.vsh`)
      instead of MC 26.4 `#include <minecraft:...>` + `#extension GL_ARB_separate_shader_objects : require`.
    - Missing explicit `layout(location = ...)` qualifiers on vertex inputs, inter-stage
      varyings, and fragment output `fragColor` (required by Vulkan SPIR-V).
    - Reversed vertex input order (`Color` before `Position`) vs `DefaultVertexFormat.POSITION_COLOR`
      (`location = 0` is `Position`, `location = 1` is `Color`), plus an unused unassigned `out vec3 view`.

Fix (idempotent, deterministic):
  Replace `assets/the_bumblezone/shaders/core/rendertype_bumblezone_essence.vsh` and `.fsh`
  with MC 26.4 Vulkan SPIR-V-compatible GLSL 330 + `GL_ARB_separate_shader_objects` shaders
  matching `EssenceBlockShader` (`MATRICES_FOG_SNIPPET`, `SAMPLER0_SAMPLER1`,
  `DefaultVertexFormat.POSITION_COLOR`, `LAYERS=5`).
  Enforces strict preconditions (requires `EssenceBlockShader.class` and exact expected
  pre-patch or post-patch shader SHA-256; exits `2` on mismatch), strips JAR signatures,
  preserves all `META-INF/jarjar/*.jar` entries as `ZIP_STORED`, and verifies archive integrity.

Usage:
  python -B patch_swarm_p3t_bumblezone_essence_shader_26_4.py --apply <mods_dir_or_jar>...
  python -B patch_swarm_p3t_bumblezone_essence_shader_26_4.py --check <mods_dir_or_jar>...
Exit code: 0 up to date or applied, 1 pending changes (--check), 2 error.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import sys
import tempfile
import time
import zipfile
import zlib
from pathlib import Path

PIPELINE_CLASS = "com/telepathicgrunt/the_bumblezone/client/shaders/EssenceBlockShader.class"
VSH_PATH = "assets/the_bumblezone/shaders/core/rendertype_bumblezone_essence.vsh"
FSH_PATH = "assets/the_bumblezone/shaders/core/rendertype_bumblezone_essence.fsh"
MARKERS = {PIPELINE_CLASS, VSH_PATH, FSH_PATH}

PRE_VSH_NORM_SHA256 = "cbe67624cbe4f9fc47189268c321bbe0ff5969e7adfc1ba58f828e5f54c5f4c1"
PRE_FSH_NORM_SHA256 = "a235236c92bff313aa979177ea7ef2f3ee388891e9bddaaa5f020a1980cb3578"

DEFLATE_LEVEL = 6
ENTRY_TIME = (2026, 4, 1, 0, 0, 0)
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)

PATCHED_VSH = """\
#version 330
#extension GL_ARB_separate_shader_objects : require

#include <minecraft:fog.glsl>
#include <minecraft:projection.glsl>
#include <minecraft:dynamictransforms.glsl>

layout(location = 0) in vec3 Position;
layout(location = 1) in vec4 Color;

layout(location = 0) out float sphericalVertexDistance;
layout(location = 1) out float cylindricalVertexDistance;
layout(location = 2) out vec4 vertexColor;
layout(location = 3) out vec4 texProj0;

void main() {
    gl_Position = ProjMat * ModelViewMat * vec4(Position, 1.0);

    texProj0 = projection_from_position(gl_Position);
    sphericalVertexDistance = fog_spherical_distance(Position);
    cylindricalVertexDistance = fog_cylindrical_distance(Position);
    vertexColor = Color;
}
""".encode("utf-8")

PATCHED_FSH = """\
#version 330
#extension GL_ARB_separate_shader_objects : require

#include <minecraft:fog.glsl>
#include <minecraft:matrix.glsl>
#include <minecraft:globals.glsl>

uniform sampler2D Sampler0;
uniform sampler2D Sampler1;

layout(location = 0) in float sphericalVertexDistance;
layout(location = 1) in float cylindricalVertexDistance;
layout(location = 2) in vec4 vertexColor;
layout(location = 3) in vec4 texProj0;

const vec3[] COLORS = vec3[](
    vec3(0.92, 0.92, 0.92),
    vec3(0.75, 0.1, 0.1),
    vec3(0.65, 0.65, 0.1),
    vec3(0.1, 0.75, 0.1),
    vec3(0.1, 0.1, 0.75),
    vec3(0.7, 0.1, 0.6)
);

const mat4 SCALE_TRANSLATE = mat4(
    0.5, 0.0, 0.0, 0.25,
    0.0, 0.5, 0.0, 0.25,
    0.0, 0.0, 1.0, 0.0,
    0.0, 0.0, 0.0, 1.0
);

vec2 angle2vec2(float radians) {
    return vec2(cos(radians), sin(radians));
}

mat4 base_layer() {
    float time = GameTime * 20.0;
    mat4 translate = mat4(
        1.0, 0.0, 0.0, 0.0,
        0.0, 1.0, 0.0, time,
        0.0, 0.0, 1.0, 0.0,
        0.0, 0.0, 0.0, 1.0
    );

    mat2 rotate = mat2(
        1.0, 0.0,
        0.0, 1.0
    );

    float scaleAmount = 3.0;
    mat2 scale = mat2(
        scaleAmount, 0.0,
        0.0, scaleAmount
    );

    return mat4(scale * rotate) * translate;
}

mat4 bee_layer(float layer) {
    float time = (GameTime * (30.0 + (layer * 8.0)));
    mat4 translate = mat4(
        1.0, 0.0, 0.0, 17.0 / layer,
        0.0, 1.0, 0.0, time,
        0.0, 0.0, 1.0, 0.0,
        0.0, 0.0, 0.0, 1.0
    );

    mat2 rotate = mat2_rotate_z(radians((layer * layer * 4321.0 + layer * 9.0) * 2.0));
    mat2 scale = mat2((4.5 - layer / 4.0) * 2.0);
    return mat4(scale * rotate) * translate * SCALE_TRANSLATE;
}

layout(location = 0) out vec4 fragColor;

void main() {
    vec3 color = textureProj(Sampler0, texProj0 * base_layer()).rgb * COLORS[0];
    for (int i = 0; i < LAYERS; i++) {
        color += textureProj(Sampler1, texProj0 * bee_layer(float(i + 1))).rgb * COLORS[i + 1];
    }
    fragColor = apply_fog(vec4(color * vertexColor.rgb, 1.0), sphericalVertexDistance, cylindricalVertexDistance, FogEnvironmentalStart, FogEnvironmentalEnd, FogRenderDistanceStart, FogRenderDistanceEnd, FogColor);
}
""".encode("utf-8")

PATCHED_VSH_SHA256 = hashlib.sha256(PATCHED_VSH).hexdigest()
PATCHED_FSH_SHA256 = hashlib.sha256(PATCHED_FSH).hexdigest()

SPECS = (
    (VSH_PATH, PRE_VSH_NORM_SHA256, PATCHED_VSH_SHA256, PATCHED_VSH),
    (FSH_PATH, PRE_FSH_NORM_SHA256, PATCHED_FSH_SHA256, PATCHED_FSH),
)


def has_marker(p: Path) -> bool:
    try:
        with zipfile.ZipFile(p) as z:
            return not MARKERS.isdisjoint(z.namelist())
    except zipfile.BadZipFile:
        return False


def collect_targets(paths: list[str]) -> list[Path]:
    out: list[Path] = []
    for raw in paths:
        p = Path(raw)
        cands = [p] if p.is_file() else sorted(p.glob("*.jar")) if p.is_dir() else []
        out += [c for c in cands if has_marker(c)]
    return out


def atomic_replace(src: Path, dst: Path) -> None:
    for attempt in range(8):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if attempt == 7:
                raise
            time.sleep(0.5)


def rewrite_jar(jar_path: Path, replace: dict[str, bytes]) -> None:
    out_fd, out_name = tempfile.mkstemp(prefix=".p3t_", suffix=".jar", dir=str(jar_path.parent))
    os.close(out_fd)
    out_path = Path(out_name)
    try:
        expected: list[tuple[str, int, int]] = []
        seen: set[str] = set()
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(out_path, "w") as zout:
            def put(name: str, data: bytes, date_time: tuple[int, ...], attr: int, stored: bool) -> None:
                zi = zipfile.ZipInfo(name, date_time=date_time)
                zi.external_attr = attr
                if stored:
                    zi.compress_type = zipfile.ZIP_STORED
                    zout.writestr(zi, data, compress_type=zipfile.ZIP_STORED)
                else:
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(zi, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL)
                expected.append((name, len(data), zlib.crc32(data) & 0xFFFFFFFF))
            for info in zin.infolist():
                if SIG_RE.match(info.filename) or info.filename in seen:
                    continue
                seen.add(info.filename)
                data = b"" if info.is_dir() else replace.get(info.filename, zin.read(info.filename))
                stored = info.is_dir() or info.filename.endswith(".jar") or info.compress_type == zipfile.ZIP_STORED
                put(info.filename, data, info.date_time or ENTRY_TIME, info.external_attr, stored)
        with zipfile.ZipFile(out_path, "r") as zv:
            if zv.testzip() is not None:
                raise RuntimeError("testzip failed")
            if [(i.filename, i.file_size, i.CRC & 0xFFFFFFFF) for i in zv.infolist()] != expected:
                raise RuntimeError("Archive entry verification mismatch")
        atomic_replace(out_path, jar_path)
    finally:
        if out_path.exists():
            try:
                out_path.unlink()
            except OSError:
                pass


def plan_jar(jar: Path) -> dict[str, bytes]:
    replace: dict[str, bytes] = {}
    with zipfile.ZipFile(jar, "r") as z:
        names = set(z.namelist())
        if PIPELINE_CLASS not in names:
            raise RuntimeError(f"missing {PIPELINE_CLASS} in {jar}")
        pipeline_bytes = z.read(PIPELINE_CLASS)
        if b"core/rendertype_bumblezone_essence" not in pipeline_bytes:
            raise RuntimeError(f"unexpected {PIPELINE_CLASS} without core/rendertype_bumblezone_essence in {jar}")
        for entry, pre_sha, post_sha, patched_bytes in SPECS:
            if entry not in names:
                raise RuntimeError(f"missing {entry} in {jar}")
            raw = z.read(entry)
            norm = raw.replace(b"\r\n", b"\n")
            norm_sha = hashlib.sha256(norm).hexdigest()
            if raw == patched_bytes:
                continue
            if norm_sha == pre_sha:
                replace[entry] = patched_bytes
            elif norm_sha == post_sha:
                replace[entry] = patched_bytes
            else:
                raise RuntimeError(f"unexpected shader content in {jar}!/{entry} (norm sha256={norm_sha})")
    return replace


def process_jar(jar: Path, apply: bool) -> int:
    replace = plan_jar(jar)
    if not replace:
        print(f"ALREADY_PATCHED: {jar}")
        return 0
    if not apply:
        print(f"UNPATCHED: {jar} ({len(replace)} shader(s))")
        return 1
    rewrite_jar(jar, replace)
    print(f"PATCHED: {jar} ({len(replace)} shader(s))")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--check", action="store_true")
    ap.add_argument("targets", nargs="+")
    args = ap.parse_args()
    jars = collect_targets(args.targets)
    if not jars:
        print(f"ERROR: no Bumblezone essence shader jar found in {args.targets}", file=sys.stderr)
        return 2
    try:
        rc = 0
        for j in jars:
            rc = max(rc, process_jar(j, args.apply))
        return rc
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
