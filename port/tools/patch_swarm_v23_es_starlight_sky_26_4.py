#!/usr/bin/env python3
"""Deterministic JSON resource patcher for Eternal Starlight sky & horizon fog (#2770).

Fixes bright solid magenta (#FF00FF) sky & horizon fog in `eternal_starlight:starlight`
(especially `dark_swamp` and `starlight_forest`):

Root cause in `eternalstarlight-26.4.jar`:
1. `ESSkyRenderer.renderSky(...)` is a stub returning `false` in the MC 26.4 port, AND
   `data/eternal_starlight/dimension_type/starlight.json` sets `"skybox": "none"`, so
   vanilla `SkyRenderer` returns immediately without drawing a sky dome or starfield —
   leaving the entire sky as the raw clear color (`fogColor`).
2. `starlight.json` sets `"has_fixed_time": true` with `"timelines": "#minecraft:in_overworld"`,
   freezing the overworld `day.json` timeline at daytime (`ticks=0`, `fog_color` multiply
   `#ffffff` = 1.0x), while `ESDimensionSpecialEffects.getBrightnessDependentFogColor` is
   dead code in MC 26.4.
3. All 23 Eternal Starlight biomes specify un-darkened 1.21 base `fog_color`/`sky_color`
   values (e.g. `dark_swamp` `#501e50`), which never get darkened to night and under
   Night Vision (`1/max(r,g,b)`) blow up into solid bright magenta (`#FF60FF`/`#FF00FF`).

Fix:
- `data/eternal_starlight/dimension_type/starlight.json`:
  * `"skybox": "overworld"` (renders dark midnight sky dome + twinkling starfield)
  * `"timelines": "#minecraft:in_end"` (no overworld daytime `#ffffff` override)
  * nocturnal `EnvironmentAttributes` (`star_brightness: 0.75`, `sun_angle: 180.0`,
    `moon_angle: 0.0`, `sky_color: "#050712"`, `fog_color: "#0b1120"`,
    `sky_light_color: "#7a7aff"`, `sky_light_factor: 0.24`).
- All 23 `data/eternal_starlight/worldgen/biome/*.json`:
  * deterministic nocturnal `minecraft:visual/fog_color` and `minecraft:visual/sky_color`
    preserving each biome's atmospheric tint while keeping `min(r,g,b) >= 0.50 * max(r,g,b)`
    so Night Vision never saturates fog/sky into neon magenta.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import zipfile
from pathlib import Path

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\missing-mods-staged\eternalstarlight-26.4.jar")
DIM_TYPE_PATH = "data/eternal_starlight/dimension_type/starlight.json"
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

TARGET_DIM_ATTRS = {
    "minecraft:visual/ambient_light_color": "#0a0a0a",
    "minecraft:visual/fog_color": "#0b1120",
    "minecraft:visual/sky_color": "#050712",
    "minecraft:visual/sky_light_color": "#7a7aff",
    "minecraft:visual/sky_light_factor": 0.24,
    "minecraft:visual/star_brightness": 0.75,
    "minecraft:visual/sun_angle": 180.0,
    "minecraft:visual/moon_angle": 0.0,
    "neoforge:custom_skybox": "eternal_starlight:special_effect",
}

# Explicit deterministic nocturnal (fog_color, sky_color) for all 23 ES biomes.
BIOME_NOCTURNAL_COLORS: dict[str, tuple[str, str]] = {
    "data/eternal_starlight/worldgen/biome/crystallized_desert.json": ("#181420", "#0a0812"),
    "data/eternal_starlight/worldgen/biome/dark_swamp.json": ("#140f1c", "#080610"),
    "data/eternal_starlight/worldgen/biome/ether_river.json": ("#1a2422", "#0a1214"),
    "data/eternal_starlight/worldgen/biome/glimmer_scrubland.json": ("#101122", "#070916"),
    "data/eternal_starlight/worldgen/biome/grim_shore.json": ("#101122", "#070916"),
    "data/eternal_starlight/worldgen/biome/icy_sea.json": ("#101122", "#070916"),
    "data/eternal_starlight/worldgen/biome/lucent_mycelium_isle.json": ("#101122", "#070916"),
    "data/eternal_starlight/worldgen/biome/lush_shallow_sea.json": ("#101122", "#070916"),
    "data/eternal_starlight/worldgen/biome/permafrost_peaks.json": ("#1b1e2e", "#0c0e1a"),
    "data/eternal_starlight/worldgen/biome/scarlet_forest.json": ("#1c141c", "#0d0810"),
    "data/eternal_starlight/worldgen/biome/shimmer_river.json": ("#101122", "#070916"),
    "data/eternal_starlight/worldgen/biome/solaris_isles.json": ("#101122", "#070916"),
    "data/eternal_starlight/worldgen/biome/spiral_kelp_forest.json": ("#101122", "#070916"),
    "data/eternal_starlight/worldgen/biome/starlight_dense_forest.json": ("#101122", "#070916"),
    "data/eternal_starlight/worldgen/biome/starlight_forest.json": ("#101122", "#070916"),
    "data/eternal_starlight/worldgen/biome/starlight_permafrost_forest.json": ("#1b1e2e", "#0c0e1a"),
    "data/eternal_starlight/worldgen/biome/starlight_taiga.json": ("#101122", "#070916"),
    "data/eternal_starlight/worldgen/biome/starlit_sea.json": ("#101122", "#070916"),
    "data/eternal_starlight/worldgen/biome/starlit_sky.json": ("#101122", "#070916"),
    "data/eternal_starlight/worldgen/biome/the_abyss.json": ("#101122", "#070916"),
    "data/eternal_starlight/worldgen/biome/torreya_forest.json": ("#151226", "#090818"),
    "data/eternal_starlight/worldgen/biome/umbral_plains.json": ("#101122", "#070916"),
    "data/eternal_starlight/worldgen/biome/warm_shore.json": ("#101122", "#070916"),
}


def compute_patched_dim_type(raw: bytes) -> tuple[bool, bytes]:
    data = json.loads(raw.decode("utf-8"))
    attrs = data.get("attributes")
    if not isinstance(attrs, dict):
        attrs = {}
        data["attributes"] = attrs

    changed = False
    if data.get("skybox") != "overworld":
        data["skybox"] = "overworld"
        changed = True
    if data.get("timelines") != "#minecraft:in_end":
        data["timelines"] = "#minecraft:in_end"
        changed = True
    for k, v in TARGET_DIM_ATTRS.items():
        if attrs.get(k) != v:
            attrs[k] = v
            changed = True

    out = (json.dumps(data, indent=2, sort_keys=True) + "\n").encode("utf-8")
    return changed, out


def compute_patched_biome(raw: bytes, fog_hex: str, sky_hex: str) -> tuple[bool, bytes]:
    data = json.loads(raw.decode("utf-8"))
    attrs = data.get("attributes")
    if not isinstance(attrs, dict):
        attrs = {}
        data["attributes"] = attrs

    changed = False
    if attrs.get("minecraft:visual/fog_color") != fog_hex:
        attrs["minecraft:visual/fog_color"] = fog_hex
        changed = True
    if attrs.get("minecraft:visual/sky_color") != sky_hex:
        attrs["minecraft:visual/sky_color"] = sky_hex
        changed = True

    out = (json.dumps(data, indent=2, sort_keys=True) + "\n").encode("utf-8")
    return changed, out


def rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_suffix(jar_path.suffix + ".tmp")
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for info in zin.infolist():
                if info.filename in replacements:
                    ni = zipfile.ZipInfo(info.filename, date_time=FIXED_ZIP_TIME)
                    ni.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(ni, replacements[info.filename])
                else:
                    zout.writestr(info, zin.read(info.filename))
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    mx = ap.add_mutually_exclusive_group(required=True)
    mx.add_argument("--check", action="store_true")
    mx.add_argument("--apply", action="store_true")
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    args = ap.parse_args()

    if not args.jar.is_file():
        print(f"ERROR: missing jar {args.jar}", file=sys.stderr)
        return 2

    with zipfile.ZipFile(args.jar, "r") as z:
        names = set(z.namelist())
        if DIM_TYPE_PATH not in names:
            print(f"ERROR: missing {DIM_TYPE_PATH}", file=sys.stderr)
            return 2
        missing_biomes = [b for b in BIOME_NOCTURNAL_COLORS if b not in names]
        if missing_biomes:
            print(f"ERROR: missing {len(missing_biomes)} biome JSONs (e.g. {missing_biomes[0]})", file=sys.stderr)
            return 2

        replacements: dict[str, bytes] = {}
        dim_changed, dim_out = compute_patched_dim_type(z.read(DIM_TYPE_PATH))
        if dim_changed:
            replacements[DIM_TYPE_PATH] = dim_out

        for bpath, (fog_hex, sky_hex) in BIOME_NOCTURNAL_COLORS.items():
            b_changed, b_out = compute_patched_biome(z.read(bpath), fog_hex, sky_hex)
            if b_changed:
                replacements[bpath] = b_out

    if not replacements:
        print(f"ALREADY_PATCHED starlight.json + {len(BIOME_NOCTURNAL_COLORS)} biomes")
        return 0

    if args.check:
        print(f"NEEDS_PATCH entries={len(replacements)}")
        return 1

    rewrite_jar(args.jar, replacements)
    print(f"PATCHED entries={len(replacements)} -> {args.jar}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
