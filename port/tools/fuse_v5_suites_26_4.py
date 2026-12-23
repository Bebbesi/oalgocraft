#!/usr/bin/env python3
"""Deterministic NeoForge 26.4 (FML 13) Addon-to-Parent JAR Fusion Tool (v5).

Fuses all verified standalone addon/companion/family JARs into parent suite JARs
while enforcing strict NeoForge 26.4 safety invariants:

- Strict side preservation: NEVER fuses client-only JARs into shared server JARs;
  separates verified strictly client-only JARs into client-only suites and strips
  verified strictly client-only JARs from the dedicated server modlist.
- Preserves ALL META-INF/neoforge.mods.toml tables ([[mods]], [[mixins]],
  [[accessTransformers]], [[dependencies.*]], [modproperties.*]), normalizes
  implicit modLoader="javafml", enforces strict modLoader equality (never mixes
  kotlinforforge with javafml), and promotes any manifest-only MixinConfigs into
  [[mixins]] while stripping MixinConfigs from META-INF/MANIFEST.MF.
- Preserves ALL AccessTransformers: concatenates/deduplicates default
  META-INF/accesstransformer.cfg AND preserves every non-default AT .cfg file
  declared via [[accessTransformers]] (e.g. lodestone's 5 .cfg files).
- Automatically scopes unscoped @EventBusSubscriber annotations in JVM .class
  files (pure stdlib JVMS classfile editor) so multi-mod JARs never register
  listeners N times.
- Preserves and merges pack.mcmeta overlays, filter, fusion, and format bounds.
- Union-merges colliding tags, atlases, data_maps, META-INF/enumextensions.json,
  META-INF/services/*, and kubejs.plugins.txt.
- Deduplicates META-INF/jarjar/* by coordinate (highest version, ZIP_STORED),
  replaces stale nested Registrate JiJ in Create-Suite & FarmersDelight-Suite
  with the active patched standalone Registrate, drops stale nested flywheel JiJ
  in Create-Suite when fusing patched standalone flywheel, and embeds
  mezz_config's inner GAMELIBRARY jar into JEI-Suite's META-INF/jarjar/.
- Renames colliding root icon/logo/pack/banner PNGs and rewrites [[mods]].logoFile.
- Strips JAR signatures (.SF/.RSA/.DSA/.EC), per-entry manifest digests, and
  Automatic-Module-Name.
- Hard-fails on any non-identical .class collision, split package, duplicate
  modId, duplicate mixin config filename, or unhandled resource collision.

Usage:
  python -B port/tools/fuse_v5_suites_26_4.py --apply \\
      --client-modlist <client-v4-modlist.txt> \\
      --server-modlist <server-v4-modlist.txt> \\
      --out-dir <output_suites_dir> \\
      [--out-client-modlist <path>] [--out-server-modlist <path>] \\
      [--report <manifest.json>]

  python -B port/tools/fuse_v5_suites_26_4.py --check \\
      --client-modlist <out-client-modlist.txt> \\
      --server-modlist <out-server-modlist.txt> \\
      --out-dir <output_suites_dir>

Exit codes: 0 ok, 1 check mismatch / pending, 2 error.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import re
import struct
import sys
import time
import tomllib
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

SIGNATURE_EXTS = (".SF", ".RSA", ".DSA", ".EC")
SKIPPED_META_NAMES = {
    "fabric.mod.json",
    "quilt.mod.json",
    "META-INF/mods.toml",
}
COLLIDABLE_ROOT_MEDIA = {
    "icon.png",
    "logo.png",
    "pack.png",
    "banner.png",
}
EBS_DESC = "Lnet/neoforged/fml/common/EventBusSubscriber;"
ENTRY_TIMESTAMP = (2026, 4, 1, 0, 0, 0)
DEFLATE_LEVEL = 6

# Explicit class-prefix -> modId overrides for known unscoped @EventBusSubscriber
# classes inside pre-existing multi-mod suite inputs.
EXISTING_MULTI_MOD_EBS_MAP: dict[str, str] = {
    "com/serilum/collective/": "collective",
}


@dataclass(frozen=True)
class FusionSpec:
    output: str
    side: str  # "shared" or "client"
    tier: str
    inputs: tuple[str, ...]  # parent first
    drop_jij_coords: tuple[str, ...] = ()
    embed_standalone_jij: tuple[str, ...] = ()
    refresh_jij_from_standalone: tuple[tuple[str, str], ...] = ()  # (coord, standalone_jar_name)
    mod_loader: str = "javafml"
    extra_files: tuple[tuple[str, str], ...] = ()  # (zip_entry_path, utf8_text)


# Complete verified Full Tier 1 + Tier 2 + Tier 3 Fusion Specification
# (29 fused suites + 1 JiJ-refresh on FarmersDelight-Suite)
FUSION_SPECS: tuple[FusionSpec, ...] = (
    # --- Tier 1: Direct Addons / Companions / Redundant-Libs -> Existing Suites ---
    FusionSpec(
        output="Create-Suite-26.4.jar",
        side="shared",
        tier="T1",
        inputs=(
            "Create-Suite-26.4.jar",
            "flywheel-neoforge-1.0.7-mc26.4.jar",
            "ritchiesprojectilelib-neoforge-26.4-2.1.2+mc26.4-neoforge.jar",
        ),
        drop_jij_coords=("dev.engine-room.flywheel:flywheel-neoforge",),
        refresh_jij_from_standalone=(
            ("com.tterrag.registrate:Registrate", "Registrate-MC26.4-1.6.0+nknown.jar"),
        ),
    ),
    FusionSpec(
        output="FarmersDelight-Suite-26.4.jar",
        side="shared",
        tier="T1-JIJ",
        inputs=("FarmersDelight-Suite-26.4.jar",),
        refresh_jij_from_standalone=(
            ("com.tterrag.registrate:Registrate", "Registrate-MC26.4-1.6.0+nknown.jar"),
        ),
    ),
    FusionSpec(
        output="JEI-Suite-26.4.jar",
        side="shared",
        tier="T1",
        inputs=("JEI-Suite-26.4.jar",),
        embed_standalone_jij=("mezz_config-26.4-neoforge-0.7.4-standalone.jar",),
    ),
    FusionSpec(
        output="AE2-Suite-26.4.jar",
        side="shared",
        tier="T1",
        inputs=(
            "AE2-Suite-26.4.jar",
            "guideme-26.4.1-alpha.jar",
        ),
    ),
    FusionSpec(
        output="GlitchCore-Suite-26.4.jar",
        side="shared",
        tier="T1",
        inputs=(
            "GlitchCore-Suite-26.4.jar",
            "TerraBlender-neoforge-26.4-26.3.0.0.10.jar",
        ),
    ),
    FusionSpec(
        output="IronsSpellbooks-Suite-26.4.jar",
        side="shared",
        tier="T1",
        inputs=(
            "IronsSpellbooks-Suite-26.4.jar",
            "player-animation-lib-neoforge-26.4-2.0.2+mc26.4-neoforge.jar",
        ),
    ),
    FusionSpec(
        output="AdAstra-Suite-26.4.jar",
        side="shared",
        tier="T1",
        inputs=(
            "AdAstra-Suite-26.4.jar",
            "athena-4.9.0.jar",
        ),
    ),
    FusionSpec(
        output="Quark-Suite-26.4.jar",
        side="shared",
        tier="T1",
        inputs=(
            "Quark-Suite-26.4.jar",
            "biolith-neoforge-3.8.0-beta.2+26.3.99cccd3.jar",
        ),
    ),
    FusionSpec(
        output="Curios-Suite-26.4.jar",
        side="shared",
        tier="T1",
        inputs=(
            "Curios-Suite-26.4.jar",
            "artifacts-neoforge-15.1.3.jar",
        ),
    ),
    FusionSpec(
        output="Worldgen-Suite-26.4.jar",
        side="shared",
        tier="T1",
        inputs=(
            "Worldgen-Suite-26.4.jar",
            "Hopo-Suite-26.4.jar",
            "Formations-Suite-26.4.jar",
            "crimson_curse-26.4.jar",
            "structure_layout_optimizer-1.1.6+26.4-neoforge.jar",
        ),
    ),
    FusionSpec(
        output="QoL-Bundle-26.4.jar",
        side="shared",
        tier="T1",
        inputs=(
            "QoL-Bundle-26.4.jar",
            "jamlib-neoforge-2.3.3-26.4.x.jar",
            "carryon-neoforge-26.4-2.12.2.jar",
            "comforts-neoforge-16.0.0+26.4.jar",
            "gravestone-neoforge-1.0.42+26.4.jar",
            "guardvillagers-5.0.2-26.4.jar",
            "notreepunchingremastered-26.4.jar",
            "nyfsspiders-neoforge-26.4-3.0.1.jar",
            "polymorph-26.4.jar",
            "simple_flint_tools-26.4-1.1.0.jar",
            "spears_neoforge-26.4-1.7.1.jar",
            "advancednetherite-neoforge-2.4.5-26.4.jar",
            "easy-villagers-neoforge-1.1.49+26.4.jar",
            "easy_mob_farm-neoforge-26.4-11.2.0.jar",
            "ironfurnaces-neoforge-26.4-4.4.2.jar",
            "BuildingWands_3.3.5_release_neoforge_26.4.jar",
            "buildinggadgets2-26.4.0.1.jar",
            "effortlessbuilding-neoforge-26.4-4.3.jar",
        ),
    ),
    FusionSpec(
        output="PerfUtils-Suite-26.4.jar",
        side="shared",
        tier="T1",
        inputs=(
            "PerfUtils-Suite-26.4.jar",
            "noisium-neoforge-26.4-2.8.5+mc26.4-neoforge.jar",
            "Chunky-NeoForge-1.5.120.jar",
            "SimpleBackups-26.4.1-zstd.jar",
        ),
    ),
    # Strictly CLIENT-ONLY ClientQoL-Suite (omitted from dedicated server!)
    FusionSpec(
        output="ClientQoL-Suite-26.4.jar",
        side="client",
        tier="T1-CLIENT",
        inputs=(
            "ClientQoL-Suite-26.4.jar",
            "Controlling-Suite-26.4.jar",
            "ImmediatelyFast-NeoForge-1.18.0+26.4.jar",
            "BadOptimizations-3.0.2-26.1-4.jar",
            "dynamic-fps-3.11.12+minecraft-26.4.0-neoforge.jar",
            "fallingleaves-1.0.0-Snapshot.jar",
            "modelfix-neoforge-26.4-26.4-1.12.jar",
            "BetterF3-NeoForge-26.4-20.0.0+mc26.4.jar",
            "BetterAdvancements-NeoForge-26.4-0.6.0.82.jar",
            "MouseTweaks-neoforge-mc26.4-2.32.jar",
            "chat_heads-1.3.4-neoforge-26.4.jar",
        ),
    ),

    # --- Tier 2: New Parent-Companion / Same-Author Family Suites ---
    FusionSpec(
        output="KubeJS-Suite-26.4.jar",
        side="shared",
        tier="T2",
        inputs=(
            "kubejs-neoforge-26.4-8.0.6.jar",
            "rhino-2101.2.8-local.1797283071.jar",
            "lootjs-26.4.jar",
            "better-advanced-tooltips-2604.1.1-local.1797492811.jar",
        ),
    ),
    FusionSpec(
        output="Malum-Suite-26.4.jar",
        side="shared",
        tier="T2",
        inputs=(
            "malum-26.4-1.8.2.jar",
            "lodestone-26.4-1.8.2.jar",
        ),
    ),
    FusionSpec(
        output="Occultism-Suite-26.4.jar",
        side="shared",
        tier="T2",
        inputs=(
            "occultism-26.4-neoforge-1.272.1.jar",
            "modonomicon-26.4-neoforge-2.28.1.jar",
        ),
    ),
    FusionSpec(
        output="ForbiddenArcanus-Suite-26.4.jar",
        side="shared",
        tier="T2",
        inputs=(
            "forbidden_arcanus-26.4.jar",
            "valhelsia_core-neoforge-26.4-1.1.7.jar",
        ),
    ),
    FusionSpec(
        output="Nourished-Suite-26.4.jar",
        side="shared",
        tier="T2",
        inputs=(
            "nourished-0.2.7-beta.5.jar",
            "marieslib-0.1.2-beta.3.jar",
        ),
    ),
    FusionSpec(
        output="BetterCombat-Suite-26.4.jar",
        side="shared",
        tier="T2",
        inputs=(
            "bettercombat-neoforge-3.2.2+26.4.jar",
            "PlayerAnimationLib-1.3.1+mc.26.x-26.4-neoforge.jar",
        ),
    ),
    FusionSpec(
        output="SkyAesthetics-Suite-26.4.jar",
        side="shared",
        tier="T2",
        inputs=(
            "sky_aesthetics-neoforge-26.4-2.1.4.jar",
            "ExoConfig-26.4-neoforge-0.3.6.jar",
        ),
    ),
    # Strictly CLIENT-ONLY TR7ZW-Suite (deduplicates TRansition & TRender 3x -> 1x!)
    FusionSpec(
        output="TR7ZW-Suite-26.4.jar",
        side="client",
        tier="T2-CLIENT",
        inputs=(
            "entityculling-neoforge-1.12.3-mc26.4.jar",
            "notenoughanimations-neoforge-1.12.8-mc26.4.jar",
            "skinlayers3d-neoforge-1.12.0-mc26.4.jar",
        ),
    ),
    FusionSpec(
        output="VoiceChat-Suite-26.4.jar",
        side="shared",
        tier="T2",
        inputs=(
            "voicechat-neoforge-2.6.28+26.4.jar",
            "sound-physics-remastered-neoforge-1.5.4+26.4.jar",
        ),
    ),
    FusionSpec(
        output="Redirected-Suite-26.4.jar",
        side="shared",
        tier="T2",
        inputs=(
            "redirected-2.0.1+26.4-neoforge.jar",
            "txnilib-2.1.0+26.4-neoforge.jar",
        ),
    ),
    FusionSpec(
        output="NaturesAura-Suite-26.4.jar",
        side="shared",
        tier="T2",
        inputs=(
            "naturesaura-26.4.jar",
            "Patchouli-26.4-94-NEOFORGE.jar",
        ),
    ),
    FusionSpec(
        output="AlmostReliable-Suite-26.4.jar",
        side="shared",
        tier="T2",
        inputs=(
            "almostunified-neoforge-26.4-0.0.0.jar",
            "summoningrituals-neoforge-26.4-3.15.1.jar",
        ),
    ),
    FusionSpec(
        output="GeckoLib-Suite-26.4.jar",
        side="shared",
        tier="T2",
        inputs=(
            "geckolib-neoforge-26.4-5.6-alpha-1.jar",
            "smartbrainlib-neoforge-26.4-2.0.3.jar",
        ),
    ),
    FusionSpec(
        output="Storage-Addons-Suite-26.4.jar",
        side="shared",
        tier="T2",
        inputs=(
            "StorageDrawers-neoforge-26.4.0.2.jar",
            "toms_storage-26.4-2.13.0.jar",
            "pipez-neoforge-1.2.33+26.4.jar",
            "modular-routers-26.4.0.1.jar",
        ),
    ),
    FusionSpec(
        output="KotlinAddons-Suite-26.4.jar",
        side="shared",
        tier="T2-KFF",
        inputs=(
            "sliceanddice-4.3.4+26.4.jar",
            "primity-0.3.0-beta.2+26.4-neoforge.jar",
            "hapi-neoforge-26.4-1.2.1.jar",
        ),
        mod_loader="kotlinforforge",
        # Upstream atmosphere-26.4-neoforge-1.0.18+26.4.jar (JiJ in sliceanddice)
        # registers the atmosphere:weather_condition datapack registry and calls
        # Registry.getOrThrow(WeatherCondition.SUNNY) in LevelMixin.isRainingAt,
        # but shipped with 0 data/ files. Provide the 4 builtin WeatherCondition
        # entries matching WeatherCondition.CODEC (Biome$Precipitation.CODEC).
        extra_files=(
            (
                "data/minecraft/atmosphere/weather_condition/sunny.json",
                '{\n  "precipitation": "none"\n}\n',
            ),
            (
                "data/minecraft/atmosphere/weather_condition/rain.json",
                '{\n  "precipitation": "rain"\n}\n',
            ),
            (
                "data/minecraft/atmosphere/weather_condition/snow.json",
                '{\n  "precipitation": "snow"\n}\n',
            ),
            (
                "data/minecraft/atmosphere/weather_condition/thunder_storm.json",
                '{\n  "precipitation": "rain"\n}\n',
            ),
        ),
    ),

    # --- Tier 3: Shared Libraries & Shared Visuals/HUD Consolidation ---
    FusionSpec(
        output="SharedLibs-Suite-26.4.jar",
        side="shared",
        tier="T3",
        inputs=(
            "architectury-neoforge-23.2.3.jar",
            "cloth-config-neoforge-26.4.173.jar",
            "yet_another_config_lib_v3-3.9.12+26.4-neoforge.jar",
            "Atlas-Lib-26.4-1.1.14.jar",
            "baguettelib-26.4-NeoForge-2.0.8.jar",
            "Platform-neoforge-26.4-1.4.0.2640.1.jar",
            "forgeendertech-26.4.0.0-neoforge-build.0094.jar",
            "potentials-neoforge-26.4-0.11.2.jar",
        ),
    ),
    FusionSpec(
        output="VisualsQoL-Shared-Suite-26.4.jar",
        side="shared",
        tier="T3",
        inputs=(
            "NoChatReports-NEOFORGE-MC26.4-v2.22.0.jar",
            "Ping-Wheel-1.12.1-neoforge-26.4.jar",
            "shulkerboxtooltip-neoforge-5.4.4+26.4.jar",
            "skinrestorer-2.11.1+26.4-neoforge.jar",
            "trimmed-neoforge-26.4-4.0.1+mc26.4-neoforge.jar",
            "visuality-3.0.0.jar",
        ),
    ),
)

# Standalone JARs consumed via JiJ embedding/refresh (removed from modlists)
CONSUMED_VIA_JIJ: frozenset[str] = frozenset({
    "Registrate-MC26.4-1.6.0+nknown.jar",
    "mezz_config-26.4-neoforge-0.7.4-standalone.jar",
})

# Strictly client-only standalone/suite JARs verified by bytecode audit to omit
# from server-v4-modlist.txt (ZERO mandatory server payloads, ZERO data/, ZERO
# synced registries, ZERO server-side hard dependencies).
SERVER_CLIENT_ONLY_EXCLUSIONS: frozenset[str] = frozenset({
    # Previously client-only
    "AmbientSounds-Suite-26.4.jar",
    "ClientQoL-Suite-26.4.jar",
    "Controlling-Suite-26.4.jar",
    "ETF-EMF-Suite-26.4.jar",
    # Newly verified strictly client-only (#2184 / #2195 bytecode-verified)
    "Sodium-Suite-26.4.jar",
    "FancyMenu-Suite-26.4.jar",  # fancymenu & justzoom channels both verified PayloadRegistrar.optional()
    "moreculling-neoforge-26.4-1.10.0-beta.1.jar",
    "InventoryProfilesNext-neoforge-26.4-2.3.9.jar",
    "libIPN-neoforge-26.4-6.10.0.jar",
    "TR7ZW-Suite-26.4.jar",
})


# --- Helpers ---

def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(1 << 20)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def is_signature_file(name: str) -> bool:
    return name.startswith("META-INF/") and name.upper().endswith(SIGNATURE_EXTS)


def is_tag_json(name: str) -> bool:
    parts = name.split("/")
    return len(parts) >= 4 and parts[0] == "data" and parts[2] == "tags" and name.endswith(".json")


def is_atlas_json(name: str) -> bool:
    parts = name.split("/")
    return len(parts) == 4 and parts[0] == "assets" and parts[2] == "atlases" and name.endswith(".json")


def is_datamap_json(name: str) -> bool:
    parts = name.split("/")
    return len(parts) >= 4 and parts[0] == "data" and parts[2] == "data_maps" and name.endswith(".json")


def is_skipped_metadata(name: str) -> bool:
    if name in SKIPPED_META_NAMES or name.startswith(".cache/"):
        return True
    if name.startswith("META-INF/maven/"):
        return True
    base = os.path.basename(name).upper()
    return "/" not in name and (
        base == "LICENSE"
        or base.startswith("LICENSE.")
        or base.startswith("LICENSE-")
        or base in ("README.MD", "NOTICE", "NOTICE.TXT", "CHANGELOG.MD")
    )


def canonical_json_key(value) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def version_sort_key(ver_str: str):
    parts = re.split(r"(\d+)", ver_str or "")
    out = []
    for p in parts:
        if p.isdigit():
            out.append((1, int(p), ""))
        elif p:
            out.append((0, 0, p))
    return tuple(out)


# --- Pure-stdlib JVMS @EventBusSubscriber Scoper ---

def _skip_element_value(data: bytes, pos: int) -> int:
    tag = chr(data[pos])
    pos += 1
    if tag in "BCDFIJSZsc":
        return pos + 2
    if tag == "e":
        return pos + 4
    if tag == "@":
        return _skip_annotation(data, pos)
    if tag == "[":
        num_vals = struct.unpack_from(">H", data, pos)[0]
        pos += 2
        for _ in range(num_vals):
            pos = _skip_element_value(data, pos)
        return pos
    raise ValueError(f"Unknown JVM annotation element_value tag: {tag!r}")


def _skip_annotation(data: bytes, pos: int) -> int:
    num_pairs = struct.unpack_from(">H", data, pos + 2)[0]
    pos += 4
    for _ in range(num_pairs):
        pos += 2
        pos = _skip_element_value(data, pos)
    return pos


def scope_event_bus_subscriber(class_bytes: bytes, mod_id: str) -> tuple[bytes, bool]:
    """If class_bytes has an unscoped @EventBusSubscriber, inject modid=mod_id."""
    if b"EventBusSubscriber" not in class_bytes:
        return class_bytes, False
    if len(class_bytes) < 10 or struct.unpack_from(">I", class_bytes, 0)[0] != 0xCAFEBABE:
        return class_bytes, False

    cp_count = struct.unpack_from(">H", class_bytes, 8)[0]
    pos = 10
    utf8_by_idx: dict[int, str] = {}
    idx_by_utf8: dict[str, int] = {}

    i = 1
    while i < cp_count:
        tag = class_bytes[pos]
        pos += 1
        if tag == 1:
            length = struct.unpack_from(">H", class_bytes, pos)[0]
            pos += 2
            s = class_bytes[pos : pos + length].decode("utf-8", errors="replace")
            utf8_by_idx[i] = s
            idx_by_utf8.setdefault(s, i)
            pos += length
            i += 1
        elif tag in (3, 4):
            pos += 4
            i += 1
        elif tag in (5, 6):
            pos += 8
            i += 2
        elif tag in (7, 8, 16, 19, 20):
            pos += 2
            i += 1
        elif tag in (9, 10, 11, 12, 17, 18):
            pos += 4
            i += 1
        elif tag == 15:
            pos += 3
            i += 1
        else:
            raise ValueError(f"Unsupported constant pool tag {tag} at index {i}")

    cp_end_pos = pos
    if EBS_DESC not in idx_by_utf8:
        return class_bytes, False

    pos += 6
    iface_count = struct.unpack_from(">H", class_bytes, pos)[0]
    pos += 2 + iface_count * 2

    for _section in range(2):
        cnt = struct.unpack_from(">H", class_bytes, pos)[0]
        pos += 2
        for _ in range(cnt):
            pos += 6
            attr_cnt = struct.unpack_from(">H", class_bytes, pos)[0]
            pos += 2
            for _ in range(attr_cnt):
                attr_len = struct.unpack_from(">I", class_bytes, pos + 2)[0]
                pos += 6 + attr_len

    class_attr_count = struct.unpack_from(">H", class_bytes, pos)[0]
    pos += 2

    rva_attr_len_pos = None
    target_ann_pairs_pos = None
    target_ann_end_pos = None
    existing_modid_val_idx_pos = None

    for _ in range(class_attr_count):
        attr_name_idx, attr_len = struct.unpack_from(">HI", class_bytes, pos)
        attr_len_pos = pos + 2
        attr_body_start = pos + 6
        attr_body_end = attr_body_start + attr_len
        if utf8_by_idx.get(attr_name_idx) == "RuntimeVisibleAnnotations":
            num_anns = struct.unpack_from(">H", class_bytes, attr_body_start)[0]
            apos = attr_body_start + 2
            for _ in range(num_anns):
                type_idx, num_pairs = struct.unpack_from(">HH", class_bytes, apos)
                pairs_pos = apos + 2
                apos += 4
                is_ebs = utf8_by_idx.get(type_idx) == EBS_DESC
                has_nonempty_modid = False
                empty_modid_val_pos = None
                for _ in range(num_pairs):
                    en_idx = struct.unpack_from(">H", class_bytes, apos)[0]
                    apos += 2
                    val_start = apos
                    if is_ebs and utf8_by_idx.get(en_idx) == "modid":
                        if chr(class_bytes[val_start]) == "s":
                            cur_val_idx = struct.unpack_from(">H", class_bytes, val_start + 1)[0]
                            if utf8_by_idx.get(cur_val_idx, ""):
                                has_nonempty_modid = True
                            else:
                                empty_modid_val_pos = val_start + 1
                    apos = _skip_element_value(class_bytes, apos)
                if is_ebs and not has_nonempty_modid:
                    rva_attr_len_pos = attr_len_pos
                    target_ann_pairs_pos = pairs_pos
                    target_ann_end_pos = apos
                    existing_modid_val_idx_pos = empty_modid_val_pos
                    break
        if rva_attr_len_pos is not None:
            break
        pos = attr_body_end

    if rva_attr_len_pos is None:
        return class_bytes, False

    new_cp_chunks = bytearray()
    new_cp_count = cp_count

    def ensure_utf8(s: str) -> int:
        nonlocal new_cp_count
        if s in idx_by_utf8:
            return idx_by_utf8[s]
        b = s.encode("utf-8")
        new_cp_chunks.append(1)
        new_cp_chunks.extend(struct.pack(">H", len(b)))
        new_cp_chunks.extend(b)
        idx = new_cp_count
        new_cp_count += 1
        idx_by_utf8[s] = idx
        return idx

    modid_key_idx = ensure_utf8("modid")
    modid_val_idx = ensure_utf8(mod_id)

    cp_delta = len(new_cp_chunks)
    out = bytearray(class_bytes[:8])
    out.extend(struct.pack(">H", new_cp_count))
    out.extend(class_bytes[10:cp_end_pos])
    out.extend(new_cp_chunks)
    out.extend(class_bytes[cp_end_pos:])

    if existing_modid_val_idx_pos is not None:
        struct.pack_into(">H", out, existing_modid_val_idx_pos + cp_delta, modid_val_idx)
    else:
        old_attr_len = struct.unpack_from(">I", out, rva_attr_len_pos + cp_delta)[0]
        struct.pack_into(">I", out, rva_attr_len_pos + cp_delta, old_attr_len + 5)
        old_pairs = struct.unpack_from(">H", out, target_ann_pairs_pos + cp_delta)[0]
        struct.pack_into(">H", out, target_ann_pairs_pos + cp_delta, old_pairs + 1)
        pair_bytes = struct.pack(">HBH", modid_key_idx, ord("s"), modid_val_idx)
        ins_at = target_ann_end_pos + cp_delta
        out[ins_at:ins_at] = pair_bytes

    return bytes(out), True


# --- TOML Serializer (stdlib only) ---

def toml_escape_string(value: str) -> str:
    out = []
    for ch in value:
        if ch == "\\":
            out.append("\\\\")
        elif ch == '"':
            out.append('\\"')
        elif ch == "\b":
            out.append("\\b")
        elif ch == "\t":
            out.append("\\t")
        elif ch == "\n":
            out.append("\\n")
        elif ch == "\f":
            out.append("\\f")
        elif ch == "\r":
            out.append("\\r")
        elif ord(ch) < 0x20:
            out.append(f"\\u{ord(ch):04x}")
        else:
            out.append(ch)
    return '"' + "".join(out) + '"'


def toml_format_key(key: str) -> str:
    if key and all(ch.isalnum() or ch in ("_", "-") for ch in key):
        return key
    return toml_escape_string(key)


def toml_format_value(value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return repr(value)
    if isinstance(value, str):
        if "\n" in value and '"""' not in value and not value.endswith('"'):
            escaped = value.replace("\\", "\\\\")
            return '"""\n' + escaped + '"""'
        return toml_escape_string(value)
    if isinstance(value, list):
        return "[" + ", ".join(toml_format_value(v) for v in value) + "]"
    if isinstance(value, dict):
        pairs = ", ".join(f"{toml_format_key(k)} = {toml_format_value(v)}" for k, v in value.items())
        return "{ " + pairs + " }"
    return toml_escape_string(str(value))


def is_array_of_tables(value) -> bool:
    return isinstance(value, list) and len(value) > 0 and all(isinstance(v, dict) for v in value)


def dump_toml_table(lines: list[str], data: dict, prefix: str | None = None):
    scalars, subtables, array_tables = [], [], []
    for k, v in data.items():
        if isinstance(v, dict):
            subtables.append((k, v))
        elif is_array_of_tables(v):
            array_tables.append((k, v))
        else:
            scalars.append((k, v))

    if prefix is not None:
        lines.append(f"[{prefix}]")
    for k, v in scalars:
        lines.append(f"{toml_format_key(k)} = {toml_format_value(v)}")
    if prefix is not None or scalars:
        lines.append("")

    for k, v in array_tables:
        header = f"{prefix}.{toml_format_key(k)}" if prefix else toml_format_key(k)
        for item in v:
            lines.append(f"[[{header}]]")
            nested_tables, nested_arrays = [], []
            for ik, iv in item.items():
                if isinstance(iv, dict):
                    nested_tables.append((ik, iv))
                elif is_array_of_tables(iv):
                    nested_arrays.append((ik, iv))
                else:
                    lines.append(f"{toml_format_key(ik)} = {toml_format_value(iv)}")
            lines.append("")
            for nk, nv in nested_tables:
                dump_toml_table(lines, nv, f"{header}.{toml_format_key(nk)}")
            for nk, nv in nested_arrays:
                dump_toml_table(lines, {nk: nv}, header)

    for k, v in subtables:
        header = f"{prefix}.{toml_format_key(k)}" if prefix else toml_format_key(k)
        if v and all(is_array_of_tables(sv) for sv in v.values()):
            for sk, sv in v.items():
                sub_header = f"{header}.{toml_format_key(sk)}"
                for item in sv:
                    lines.append(f"[[{sub_header}]]")
                    for ik, iv in item.items():
                        lines.append(f"{toml_format_key(ik)} = {toml_format_value(iv)}")
                    lines.append("")
        else:
            dump_toml_table(lines, v, header)


def serialize_toml(data: dict) -> str:
    lines: list[str] = []
    dump_toml_table(lines, data)
    return "\n".join(lines).rstrip() + "\n"


# --- Special File Mergers ---

def parse_manifest_headers(raw: bytes) -> dict[str, str]:
    text = raw.decode("utf-8-sig", errors="replace")
    main = text.replace("\r\n", "\n").split("\n\n", 1)[0]
    unfolded: list[str] = []
    for line in main.splitlines():
        if line.startswith(" ") and unfolded:
            unfolded[-1] += line[1:]
        else:
            unfolded.append(line)
    headers: dict[str, str] = {}
    for line in unfolded:
        if ":" in line:
            k, v = line.split(":", 1)
            k = k.strip()
            if k:
                headers[k] = v.strip()
    return headers


def merge_manifest(manifests: list[tuple[str, bytes]], bundle_name: str) -> bytes:
    header_order: list[str] = []
    headers: dict[str, str] = {}
    skip_keys = {
        "SHA-256-Digest",
        "SHA-1-Digest",
        "MD5-Digest",
        "Name",
        "Automatic-Module-Name",
        "MixinConfigs",
        "FMLModType",
    }
    for _jar_name, raw in manifests:
        for key, val in parse_manifest_headers(raw).items():
            if key in skip_keys:
                continue
            if key not in headers:
                headers[key] = val
                header_order.append(key)

    if "Manifest-Version" not in headers:
        headers["Manifest-Version"] = "1.0"
        header_order.insert(0, "Manifest-Version")
    headers["X-Merged-By"] = "fuse_v5_suites_26_4.py"
    if "X-Merged-By" not in header_order:
        header_order.append("X-Merged-By")
    headers["Implementation-Title"] = bundle_name
    if "Implementation-Title" not in header_order:
        header_order.append("Implementation-Title")

    out_lines = [f"{k}: {headers[k]}" for k in header_order]
    return ("\r\n".join(out_lines) + "\r\n").encode("utf-8")


def merge_services(chunks: list[tuple[str, bytes]]) -> bytes:
    lines: list[str] = []
    seen: set[str] = set()
    for _jar_name, raw in chunks:
        for line in raw.decode("utf-8-sig").splitlines():
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            if s not in seen:
                seen.add(s)
                lines.append(s)
    return ("\n".join(lines) + "\n").encode("utf-8")


def merge_line_list(chunks: list[tuple[str, bytes]]) -> bytes:
    lines: list[str] = []
    seen: set[str] = set()
    for _jar_name, raw in chunks:
        for line in raw.decode("utf-8-sig").splitlines():
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            if s not in seen:
                seen.add(s)
                lines.append(s)
    return ("\n".join(lines) + "\n").encode("utf-8")


def merge_accesstransformers(chunks: list[tuple[str, bytes]]) -> tuple[bytes, int]:
    lines: list[str] = []
    seen: set[str] = set()
    for jar_name, raw in chunks:
        jar_lines = []
        for line in raw.decode("utf-8-sig").splitlines():
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            if s not in seen:
                seen.add(s)
                jar_lines.append(s)
        if jar_lines:
            lines.append(f"# From {jar_name}")
            lines.extend(jar_lines)
    return ("\n".join(lines) + "\n").encode("utf-8"), len(seen)


def merge_tag_json(chunks: list[tuple[str, bytes]], warnings: list[str], path: str) -> bytes:
    merged_values = []
    seen: set[str] = set()
    replace = False
    for jar_name, raw in chunks:
        obj = json.loads(raw.decode("utf-8-sig"))
        if obj.get("replace"):
            replace = True
            warnings.append(f"tag {path} has replace=true in {jar_name}")
        for v in obj.get("values", []):
            key = canonical_json_key(v)
            if key not in seen:
                seen.add(key)
                merged_values.append(v)
    result: dict = {}
    if replace:
        result["replace"] = True
    result["values"] = merged_values
    return (json.dumps(result, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def merge_atlas_json(chunks: list[tuple[str, bytes]]) -> bytes:
    merged_sources = []
    seen: set[str] = set()
    for _jar_name, raw in chunks:
        obj = json.loads(raw.decode("utf-8-sig"))
        for src in obj.get("sources", []):
            key = canonical_json_key(src)
            if key not in seen:
                seen.add(key)
                merged_sources.append(src)
    return (json.dumps({"sources": merged_sources}, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def merge_datamap_value(existing, incoming, warnings: list[str], path: str, key: str):
    if existing == incoming:
        return existing
    if isinstance(existing, list) and isinstance(incoming, list):
        out = list(existing)
        seen = {canonical_json_key(v) for v in out}
        for v in incoming:
            ck = canonical_json_key(v)
            if ck not in seen:
                seen.add(ck)
                out.append(v)
        return out
    if isinstance(existing, dict) and isinstance(incoming, dict):
        out = dict(existing)
        for sk, sv in incoming.items():
            if sk in out:
                out[sk] = merge_datamap_value(out[sk], sv, warnings, path, f"{key}.{sk}")
            else:
                out[sk] = sv
        return out
    warnings.append(f"data_map {path} conflict on key '{key}' (kept first)")
    return existing


def merge_datamap_json(chunks: list[tuple[str, bytes]], warnings: list[str], path: str) -> bytes:
    merged_values: dict = {}
    replace = False
    for jar_name, raw in chunks:
        obj = json.loads(raw.decode("utf-8-sig"))
        if obj.get("replace"):
            replace = True
            warnings.append(f"data_map {path} has replace=true in {jar_name}")
        for k, v in obj.get("values", {}).items():
            if k in merged_values:
                merged_values[k] = merge_datamap_value(merged_values[k], v, warnings, path, k)
            else:
                merged_values[k] = v
    result: dict = {}
    if replace:
        result["replace"] = True
    result["values"] = merged_values
    return (json.dumps(result, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def merge_enum_extensions(chunks: list[tuple[str, bytes]]) -> bytes:
    entries = []
    seen: set[str] = set()
    for _jar_name, raw in chunks:
        obj = json.loads(raw.decode("utf-8-sig"))
        for entry in obj.get("entries", []):
            key = canonical_json_key(entry)
            if key not in seen:
                seen.add(key)
                entries.append(entry)
    return (json.dumps({"entries": entries}, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def merge_pack_mcmeta(chunks: list[tuple[str, bytes]], suite_name: str) -> bytes | None:
    if not chunks:
        return None
    base_pack: dict = {}
    overlays_entries: list = []
    seen_overlays: set[str] = set()
    filter_blocks: list = []
    seen_filters: set[str] = set()
    extra_top: dict = {}
    max_pf = 0

    for idx, (_jn, raw) in enumerate(chunks):
        try:
            obj = json.loads(raw.decode("utf-8-sig"))
        except Exception:
            continue
        pack = obj.get("pack")
        if isinstance(pack, dict):
            if idx == 0 or not base_pack:
                base_pack = dict(pack)
            pf = pack.get("pack_format")
            if isinstance(pf, int) and pf > max_pf:
                max_pf = pf
        ov = obj.get("overlays")
        if isinstance(ov, dict) and isinstance(ov.get("entries"), list):
            for e in ov["entries"]:
                ck = canonical_json_key(e)
                if ck not in seen_overlays:
                    seen_overlays.add(ck)
                    overlays_entries.append(e)
        flt = obj.get("filter")
        if isinstance(flt, dict) and isinstance(flt.get("block"), list):
            for b in flt["block"]:
                ck = canonical_json_key(b)
                if ck not in seen_filters:
                    seen_filters.add(ck)
                    filter_blocks.append(b)
        for k, v in obj.items():
            if k not in ("pack", "overlays", "filter"):
                if k not in extra_top:
                    extra_top[k] = v
                elif isinstance(extra_top[k], dict) and isinstance(v, dict):
                    merged_sub = dict(extra_top[k])
                    merged_sub.update(v)
                    extra_top[k] = merged_sub

    if not base_pack:
        base_pack = {"description": f"{suite_name} resources", "pack_format": max_pf or 64}
    elif max_pf and "min_format" not in base_pack and "supported_formats" not in base_pack:
        base_pack["pack_format"] = max(int(base_pack.get("pack_format", 0)), max_pf)

    # MC 26.4 PackFormat.validateNewFormat() rejects pack_format > 64 (client)
    # or > 81 (server) unless both min_format and max_format are present. When
    # min_format <= 81, supported_formats is required; when min_format > 81
    # (e.g. 104), supported_formats is forbidden and min_format <= pack_format <= max_format.
    pf_final = base_pack.get("pack_format")
    if isinstance(pf_final, int) and pf_final > 64:
        if "min_format" not in base_pack:
            base_pack["min_format"] = 104 if pf_final >= 104 else 82
        if "max_format" not in base_pack:
            base_pack["max_format"] = max(129, pf_final)
        min_raw = base_pack["min_format"]
        max_raw = base_pack["max_format"]
        min_major = int(min_raw[0]) if isinstance(min_raw, list) else int(min_raw)
        max_major = int(max_raw[0]) if isinstance(max_raw, list) else int(max_raw)
        if pf_final < min_major:
            base_pack["pack_format"] = min_major
        elif pf_final > max_major:
            base_pack["max_format"] = pf_final
        if min_major > 81:
            base_pack.pop("supported_formats", None)

    result: dict = {"pack": base_pack}
    if overlays_entries:
        result["overlays"] = {"entries": overlays_entries}
    if filter_blocks:
        result["filter"] = {"block": filter_blocks}
    for k, v in extra_top.items():
        result[k] = v
    return (json.dumps(result, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def merge_neoforge_toml(
    toml_docs: list[tuple[str, bytes]],
    expected_loader: str,
    has_default_at: bool,
    extra_manifest_mixins: list[str],
    logo_renames: dict[tuple[str, str], str],
    all_entry_names: set[str],
) -> tuple[bytes, list[str], list[str], list[str]]:
    merged: dict = {}
    mods: list[dict] = []
    seen_mod_ids: set[str] = set()
    mixins: list[dict] = []
    seen_mixins: set[str] = set()
    access_transformers: list[dict] = []
    seen_ats: set[str] = set()
    dependencies: dict[str, list[dict]] = {}
    extra_tables: dict = {}

    scalar_keys_order = [
        "modLoader",
        "loaderVersion",
        "license",
        "licenseURL",
        "issueTrackerURL",
        "showAsResourcePack",
        "showAsDataPack",
        "clientSideOnly",
    ]
    all_scalars: dict = {}

    for jar_name, raw in toml_docs:
        doc = tomllib.loads(raw.decode("utf-8-sig"))
        ml = doc.get("modLoader") or "javafml"
        if ml != expected_loader:
            raise ValueError(f"modLoader mismatch in {jar_name}: got {ml!r}, expected {expected_loader!r}")
        for k, v in doc.items():
            if k == "mods" and isinstance(v, list):
                for entry in v:
                    entry = dict(entry)
                    mod_id = entry.get("modId")
                    if not mod_id:
                        raise ValueError(f"Missing modId in {jar_name}")
                    if mod_id in seen_mod_ids:
                        raise ValueError(f"Duplicate modId {mod_id!r} in {jar_name}")
                    seen_mod_ids.add(mod_id)
                    lf = entry.get("logoFile")
                    if isinstance(lf, str) and (jar_name, lf) in logo_renames:
                        entry["logoFile"] = logo_renames[(jar_name, lf)]
                    mods.append(entry)
            elif k == "mixins" and isinstance(v, list):
                for entry in v:
                    cfg = entry.get("config")
                    if cfg and cfg not in seen_mixins:
                        seen_mixins.add(cfg)
                        mixins.append(dict(entry))
            elif k == "accessTransformers" and isinstance(v, list):
                for entry in v:
                    f = entry.get("file")
                    if f and f not in seen_ats:
                        seen_ats.add(f)
                        access_transformers.append(dict(entry))
            elif k == "dependencies" and isinstance(v, dict):
                for mod_id, dep_list in v.items():
                    target = dependencies.setdefault(mod_id, [])
                    for dep in dep_list:
                        if dep not in target:
                            target.append(dict(dep))
            elif isinstance(v, (dict, list)):
                if k not in extra_tables:
                    extra_tables[k] = v
                elif isinstance(v, list) and isinstance(extra_tables[k], list):
                    for item in v:
                        if item not in extra_tables[k]:
                            extra_tables[k].append(item)
                elif isinstance(v, dict) and isinstance(extra_tables[k], dict):
                    for sk, sv in v.items():
                        extra_tables[k].setdefault(sk, sv)
            else:
                if k not in all_scalars:
                    all_scalars[k] = v

    # Ensure modLoader & loaderVersion are explicit
    all_scalars["modLoader"] = expected_loader
    if "loaderVersion" not in all_scalars:
        all_scalars["loaderVersion"] = "[5,)" if expected_loader == "kotlinforforge" else "[4,)"

    for cfg in extra_manifest_mixins:
        if cfg not in seen_mixins and cfg in all_entry_names:
            seen_mixins.add(cfg)
            mixins.append({"config": cfg})

    if has_default_at and "META-INF/accesstransformer.cfg" not in seen_ats:
        seen_ats.add("META-INF/accesstransformer.cfg")
        access_transformers.append({"file": "META-INF/accesstransformer.cfg"})

    for k in scalar_keys_order:
        if k in all_scalars:
            merged[k] = all_scalars.pop(k)
    for k, v in all_scalars.items():
        merged[k] = v

    if access_transformers:
        merged["accessTransformers"] = access_transformers
    if mixins:
        merged["mixins"] = mixins
    if mods:
        merged["mods"] = mods
    if dependencies:
        merged["dependencies"] = dependencies
    for k, v in extra_tables.items():
        merged[k] = v

    text = serialize_toml(merged)
    tomllib.loads(text)
    return (
        text.encode("utf-8"),
        sorted(seen_mod_ids),
        sorted(seen_mixins),
        sorted(seen_ats),
    )


def fuse_one_suite(
    spec: FusionSpec,
    jar_lookup: dict[str, Path],
    out_dir: Path,
) -> dict:
    t0 = time.perf_counter()
    warnings: list[str] = []

    input_paths: list[Path] = []
    for fn in spec.inputs:
        if fn not in jar_lookup or not jar_lookup[fn].is_file():
            raise FileNotFoundError(f"{spec.output}: input jar not found in modlist: {fn}")
        input_paths.append(jar_lookup[fn])

    pkg_owner: dict[str, str] = {}
    split_packages: set[tuple[str, str, str]] = set()
    entries: dict[str, tuple[str, bytes]] = {}
    toml_docs: list[tuple[str, bytes]] = []
    manifests: list[tuple[str, bytes]] = []
    at_chunks: list[tuple[str, bytes]] = []
    services: dict[str, list[tuple[str, bytes]]] = {}
    kubejs_plugins_chunks: list[tuple[str, bytes]] = []
    enum_ext_chunks: list[tuple[str, bytes]] = []
    pack_mcmeta_chunks: list[tuple[str, bytes]] = []
    json_collisions: dict[str, list[tuple[str, bytes]]] = {}
    extra_manifest_mixins: list[str] = []
    logo_renames: dict[tuple[str, str], str] = {}

    # JiJ state: coord -> (version, entry_dict, jar_bytes, source_jar_name)
    jij_by_coord: dict[str, tuple[str, dict, bytes, str]] = {}
    drop_coords = set(spec.drop_jij_coords)

    class_collisions: list[tuple[str, str, str]] = []
    resource_collisions: list[tuple[str, str, str]] = []
    ebs_scoped_count = 0
    dedup_identical = 0
    stripped_signatures = 0
    class_count = 0

    for jar_path in input_paths:
        jar_name = jar_path.name
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = zf.namelist()
            jar_mod_ids: list[str] = []
            if "META-INF/neoforge.mods.toml" in names:
                raw_toml = zf.read("META-INF/neoforge.mods.toml")
                doc = tomllib.loads(raw_toml.decode("utf-8-sig"))
                jar_mod_ids = [m["modId"] for m in doc.get("mods", []) if m.get("modId")]
                toml_docs.append((jar_name, raw_toml))
            else:
                raise ValueError(f"{spec.output}: input {jar_name} lacks META-INF/neoforge.mods.toml")

            primary_mod_id = jar_mod_ids[0] if len(jar_mod_ids) == 1 else None

            if "META-INF/MANIFEST.MF" in names:
                raw_mf = zf.read("META-INF/MANIFEST.MF")
                manifests.append((jar_name, raw_mf))
                mh = parse_manifest_headers(raw_mf)
                mf_mx = mh.get("MixinConfigs")
                if mf_mx:
                    for item in mf_mx.split(","):
                        c = item.strip()
                        if c and c not in extra_manifest_mixins:
                            extra_manifest_mixins.append(c)

            jij_paths_in_jar: set[str] = set()
            if "META-INF/jarjar/metadata.json" in names:
                jj = json.loads(zf.read("META-INF/jarjar/metadata.json").decode("utf-8-sig"))
                for je in jj.get("jars", []):
                    jpath = je.get("path", "")
                    if jpath:
                        jij_paths_in_jar.add(jpath)
                    ident = je.get("identifier", {})
                    coord = f"{ident.get('group', '')}:{ident.get('artifact', '')}"
                    if coord in drop_coords:
                        continue
                    if jpath not in names:
                        raise ValueError(f"{spec.output}: missing nested JiJ {jpath} in {jar_name}")
                    ver = je.get("version", {}).get("artifactVersion", "")
                    jbytes = zf.read(jpath)
                    if coord in jij_by_coord:
                        prev_ver, _pe, _pb, _pj = jij_by_coord[coord]
                        if version_sort_key(ver) > version_sort_key(prev_ver):
                            jij_by_coord[coord] = (ver, dict(je), jbytes, jar_name)
                    else:
                        jij_by_coord[coord] = (ver, dict(je), jbytes, jar_name)

            for info in zf.infolist():
                name = info.filename
                if name.endswith("/"):
                    continue
                if is_signature_file(name):
                    stripped_signatures += 1
                    continue
                if (
                    name in (
                        "META-INF/neoforge.mods.toml",
                        "META-INF/MANIFEST.MF",
                        "META-INF/jarjar/metadata.json",
                    )
                    or name.startswith("META-INF/jarjar/")
                    or name in jij_paths_in_jar
                ):
                    continue

                data = zf.read(name)

                if name == "META-INF/accesstransformer.cfg":
                    at_chunks.append((jar_name, data))
                    continue
                if name.startswith("META-INF/services/"):
                    services.setdefault(name, []).append((jar_name, data))
                    continue
                if name == "kubejs.plugins.txt":
                    kubejs_plugins_chunks.append((jar_name, data))
                    continue
                if name == "META-INF/enumextensions.json":
                    enum_ext_chunks.append((jar_name, data))
                    continue
                if name == "pack.mcmeta":
                    pack_mcmeta_chunks.append((jar_name, data))
                    continue

                if name.endswith(".class"):
                    # Scope unscoped @EventBusSubscriber annotations
                    scope_mid = primary_mod_id
                    if scope_mid is None:
                        for pref, mid in EXISTING_MULTI_MOD_EBS_MAP.items():
                            if name.startswith(pref):
                                scope_mid = mid
                                break
                    if scope_mid is not None:
                        data, changed = scope_event_bus_subscriber(data, scope_mid)
                        if changed:
                            ebs_scoped_count += 1

                    pkg = name.rsplit("/", 1)[0] if "/" in name else ""
                    if pkg in pkg_owner and pkg_owner[pkg] != jar_name:
                        split_packages.add((pkg, pkg_owner[pkg], jar_name))
                    else:
                        pkg_owner.setdefault(pkg, jar_name)

                if name in entries:
                    prev_jar, prev_data = entries[name]
                    if prev_data == data:
                        dedup_identical += 1
                        continue
                    if is_skipped_metadata(name):
                        continue
                    if name in COLLIDABLE_ROOT_MEDIA:
                        prefix_id = (jar_mod_ids[0] if jar_mod_ids else Path(jar_name).stem).replace("-", "_")
                        renamed = f"{prefix_id}_{name}"
                        logo_renames[(jar_name, name)] = renamed
                        entries[renamed] = (jar_name, data)
                        continue
                    if is_tag_json(name) or is_atlas_json(name) or is_datamap_json(name):
                        json_collisions.setdefault(name, [(prev_jar, prev_data)]).append((jar_name, data))
                        continue
                    if name.endswith(".class"):
                        class_collisions.append((name, prev_jar, jar_name))
                        continue
                    resource_collisions.append((name, prev_jar, jar_name))
                    continue

                entries[name] = (jar_name, data)

    # Embed standalone GAMELIBRARY JiJs (e.g. mezz_config -> JEI-Suite)
    for emb_name in spec.embed_standalone_jij:
        if emb_name not in jar_lookup or not jar_lookup[emb_name].is_file():
            raise FileNotFoundError(f"{spec.output}: embed_standalone_jij not found: {emb_name}")
        with zipfile.ZipFile(jar_lookup[emb_name], "r") as ezf:
            ejj = json.loads(ezf.read("META-INF/jarjar/metadata.json").decode("utf-8-sig"))
            for je in ejj.get("jars", []):
                ident = je.get("identifier", {})
                coord = f"{ident.get('group', '')}:{ident.get('artifact', '')}"
                ver = je.get("version", {}).get("artifactVersion", "")
                jpath = je["path"]
                jbytes = ezf.read(jpath)
                jij_by_coord[coord] = (ver, dict(je), jbytes, emb_name)

    # Refresh existing JiJ entries from newer patched standalone JARs (e.g. Registrate)
    for coord, standalone_name in spec.refresh_jij_from_standalone:
        if standalone_name not in jar_lookup or not jar_lookup[standalone_name].is_file():
            raise FileNotFoundError(f"{spec.output}: refresh_jij standalone not found: {standalone_name}")
        if coord not in jij_by_coord:
            raise ValueError(f"{spec.output}: refresh_jij coord {coord} not present in suite")
        prev_ver, prev_entry, _prev_bytes, _prev_src = jij_by_coord[coord]
        new_bytes = jar_lookup[standalone_name].read_bytes()
        jij_by_coord[coord] = (prev_ver, dict(prev_entry), new_bytes, standalone_name)

    if split_packages:
        sample = ", ".join(f"{p} ({a} vs {b})" for p, a, b in sorted(split_packages)[:5])
        raise ValueError(f"{spec.output}: {len(split_packages)} split package(s): {sample}")
    if class_collisions:
        sample = ", ".join(f"{n} ({a} vs {b})" for n, a, b in class_collisions[:5])
        raise ValueError(f"{spec.output}: {len(class_collisions)} class collision(s): {sample}")
    if resource_collisions:
        sample = ", ".join(f"{n} ({a} vs {b})" for n, a, b in resource_collisions[:5])
        raise ValueError(f"{spec.output}: {len(resource_collisions)} unhandled resource collision(s): {sample}")

    # Apply JSON merges
    merged_json_count = 0
    for path, chunks in json_collisions.items():
        if is_tag_json(path):
            mb = merge_tag_json(chunks, warnings, path)
        elif is_atlas_json(path):
            mb = merge_atlas_json(chunks)
        else:
            mb = merge_datamap_json(chunks, warnings, path)
        entries[path] = ("<merged>", mb)
        merged_json_count += 1

    at_bytes = None
    at_rule_count = 0
    if at_chunks:
        at_bytes, at_rule_count = merge_accesstransformers(at_chunks)

    bundle_name = Path(spec.output).stem
    toml_bytes, mod_ids, mixin_cfgs, at_files = merge_neoforge_toml(
        toml_docs=toml_docs,
        expected_loader=spec.mod_loader,
        has_default_at=bool(at_bytes),
        extra_manifest_mixins=extra_manifest_mixins,
        logo_renames=logo_renames,
        all_entry_names=set(entries.keys()),
    )
    manifest_bytes = merge_manifest(manifests, bundle_name)
    pack_mcmeta_bytes = merge_pack_mcmeta(pack_mcmeta_chunks, bundle_name)

    # Verify every declared mixin config and non-default AT file exists in output
    all_out_names = set(entries.keys())
    if at_bytes is not None:
        all_out_names.add("META-INF/accesstransformer.cfg")
    for mcfg in mixin_cfgs:
        if mcfg not in all_out_names:
            raise ValueError(f"{spec.output}: declared mixin config missing from jar: {mcfg}")
    for atf in at_files:
        if atf not in all_out_names:
            raise ValueError(f"{spec.output}: declared accessTransformer missing from jar: {atf}")

    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / spec.output
    tmp_path = out_dir / (spec.output + ".tmp")

    def write_entry(zf: zipfile.ZipFile, name: str, data: bytes):
        zi = zipfile.ZipInfo(name, date_time=ENTRY_TIMESTAMP)
        if name.endswith(".jar"):
            zi.compress_type = zipfile.ZIP_STORED
            zf.writestr(zi, data)
        else:
            zi.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(zi, data, compresslevel=DEFLATE_LEVEL)

    # Prepare deterministic output map
    out_entries: dict[str, bytes] = {
        "META-INF/MANIFEST.MF": manifest_bytes,
        "META-INF/neoforge.mods.toml": toml_bytes,
    }
    if at_bytes is not None:
        out_entries["META-INF/accesstransformer.cfg"] = at_bytes
    for svc_path, chunks in services.items():
        out_entries[svc_path] = merge_services(chunks)
    if kubejs_plugins_chunks:
        out_entries["kubejs.plugins.txt"] = merge_line_list(kubejs_plugins_chunks)
    if enum_ext_chunks:
        out_entries["META-INF/enumextensions.json"] = merge_enum_extensions(enum_ext_chunks)
    if pack_mcmeta_bytes is not None:
        out_entries["pack.mcmeta"] = pack_mcmeta_bytes

    if jij_by_coord:
        jij_list = []
        used_paths: set[str] = set()
        for coord in sorted(jij_by_coord):
            _ver, je, jbytes, _src = jij_by_coord[coord]
            jpath = je["path"]
            if jpath in used_paths:
                raise ValueError(f"{spec.output}: duplicate JiJ path {jpath}")
            used_paths.add(jpath)
            jij_list.append(je)
            out_entries[jpath] = jbytes
        out_entries["META-INF/jarjar/metadata.json"] = (
            json.dumps({"jars": jij_list}, indent=2, ensure_ascii=False) + "\n"
        ).encode("utf-8")

    for name, (_src, data) in entries.items():
        if name in out_entries:
            raise ValueError(f"{spec.output}: internal entry collision on {name}")
        out_entries[name] = data

    for extra_path, extra_text in spec.extra_files:
        if extra_path not in out_entries:
            out_entries[extra_path] = extra_text.encode("utf-8")

    with zipfile.ZipFile(tmp_path, "w") as out_zf:
        for name in sorted(out_entries):
            if name.endswith(".class"):
                class_count += 1
            write_entry(out_zf, name, out_entries[name])

    os.replace(tmp_path, out_path)

    # Self-verify written archive
    verify_jar_integrity(
        out_path,
        expected_mod_ids=mod_ids,
        expected_extra_files=spec.extra_files,
    )

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
    return {
        "output": spec.output,
        "path": str(out_path),
        "side": spec.side,
        "tier": spec.tier,
        "mod_loader": spec.mod_loader,
        "inputs": list(spec.inputs),
        "embed_standalone_jij": list(spec.embed_standalone_jij),
        "refresh_jij_from_standalone": [list(x) for x in spec.refresh_jij_from_standalone],
        "mod_ids": mod_ids,
        "mod_count": len(mod_ids),
        "class_count": class_count,
        "mixin_count": len(mixin_cfgs),
        "at_files": at_files,
        "at_rules": at_rule_count,
        "jij_count": len(jij_by_coord),
        "services_count": len(services),
        "ebs_scoped": ebs_scoped_count,
        "json_merged": merged_json_count,
        "logo_renames": len(logo_renames),
        "dedup_identical": dedup_identical,
        "stripped_signatures": stripped_signatures,
        "warnings": warnings,
        "size": out_path.stat().st_size,
        "sha256": sha256_file(out_path),
        "elapsed_ms": elapsed_ms,
    }


def verify_jar_integrity(
    jar_path: Path,
    expected_mod_ids: list[str] | None = None,
    expected_extra_files: tuple[tuple[str, str], ...] = (),
) -> dict:
    with zipfile.ZipFile(jar_path, "r") as zf:
        bad = zf.testzip()
        if bad is not None:
            raise ValueError(f"{jar_path.name}: corrupt ZIP entry {bad}")
        infos = zf.infolist()
        names = [i.filename for i in infos]
        if len(names) != len(set(names)):
            raise ValueError(f"{jar_path.name}: duplicate ZIP entries detected")
        name_set = set(names)
        sigs = [n for n in names if is_signature_file(n)]
        if sigs:
            raise ValueError(f"{jar_path.name}: unstripped signature files: {sigs[:5]}")
        bad_jij = [
            i.filename
            for i in infos
            if i.filename.startswith("META-INF/jarjar/")
            and i.filename.endswith(".jar")
            and i.compress_type != zipfile.ZIP_STORED
        ]
        if bad_jij:
            raise ValueError(f"{jar_path.name}: JiJ entries not ZIP_STORED: {bad_jij}")

        if "META-INF/neoforge.mods.toml" not in name_set:
            raise ValueError(f"{jar_path.name}: missing META-INF/neoforge.mods.toml")
        doc = tomllib.loads(zf.read("META-INF/neoforge.mods.toml").decode("utf-8-sig"))
        actual_ids = sorted(m.get("modId", "") for m in doc.get("mods", []))
        if expected_mod_ids is not None and actual_ids != sorted(expected_mod_ids):
            raise ValueError(f"{jar_path.name}: modIds mismatch {actual_ids} != {sorted(expected_mod_ids)}")
        for mx in doc.get("mixins", []):
            cfg = mx.get("config")
            if cfg and cfg not in name_set:
                raise ValueError(f"{jar_path.name}: declared mixin config missing: {cfg}")
        for at in doc.get("accessTransformers", []):
            f = at.get("file")
            if f and f not in name_set:
                raise ValueError(f"{jar_path.name}: declared AT file missing: {f}")
        if "META-INF/jarjar/metadata.json" in name_set:
            info_by_name = {i.filename: i for i in infos}
            jj = json.loads(zf.read("META-INF/jarjar/metadata.json").decode("utf-8-sig"))
            for je in jj.get("jars", []):
                jp = je.get("path", "")
                if jp not in name_set:
                    raise ValueError(f"{jar_path.name}: declared JiJ jar missing: {jp}")
                if info_by_name[jp].compress_type != zipfile.ZIP_STORED:
                    raise ValueError(f"{jar_path.name}: declared JiJ jar not ZIP_STORED: {jp}")
        if "pack.mcmeta" in name_set:
            pm = json.loads(zf.read("pack.mcmeta").decode("utf-8-sig"))
            pk = pm.get("pack")
            if isinstance(pk, dict):
                pf = pk.get("pack_format")
                has_min = "min_format" in pk
                has_max = "max_format" in pk
                if has_min != has_max:
                    raise ValueError(f"{jar_path.name}: pack.mcmeta must declare both min_format and max_format")
                if isinstance(pf, int) and pf > 64 and not (has_min and has_max):
                    raise ValueError(
                        f"{jar_path.name}: pack.mcmeta has pack_format={pf} > 64 without mandatory min_format/max_format"
                    )
                if has_min and has_max:
                    min_raw, max_raw = pk["min_format"], pk["max_format"]
                    min_major = int(min_raw[0]) if isinstance(min_raw, list) else int(min_raw)
                    max_major = int(max_raw[0]) if isinstance(max_raw, list) else int(max_raw)
                    if min_major > max_major:
                        raise ValueError(
                            f"{jar_path.name}: pack.mcmeta min_format ({min_major}) > max_format ({max_major})"
                        )
                    if min_major <= 81 and "supported_formats" not in pk:
                        raise ValueError(
                            f"{jar_path.name}: pack.mcmeta min_format={min_major} <= 81 requires supported_formats"
                        )
                    if min_major > 81 and "supported_formats" in pk:
                        raise ValueError(
                            f"{jar_path.name}: pack.mcmeta min_format={min_major} > 81 forbids supported_formats"
                        )
                    if isinstance(pf, int) and (pf < min_major or pf > max_major):
                        raise ValueError(
                            f"{jar_path.name}: pack.mcmeta pack_format={pf} outside [{min_major}, {max_major}]"
                        )
        for extra_path, extra_text in expected_extra_files:
            if extra_path not in name_set:
                raise ValueError(f"{jar_path.name}: missing required extra_file {extra_path}")
            if zf.read(extra_path) != extra_text.encode("utf-8"):
                raise ValueError(f"{jar_path.name}: extra_file content mismatch for {extra_path}")
    return {"mod_ids": actual_ids, "entries": len(names)}


def load_modlist(path: Path) -> list[Path]:
    if not path.is_file():
        raise FileNotFoundError(f"Modlist not found: {path}")
    return [Path(line.strip()) for line in path.read_text(encoding="utf-8-sig").splitlines() if line.strip()]


def build_new_modlists(
    orig_client: list[Path],
    orig_server: list[Path],
    out_dir: Path,
) -> tuple[list[Path], list[Path]]:
    consumed_inputs: set[str] = set(CONSUMED_VIA_JIJ)
    output_by_name: dict[str, FusionSpec] = {}
    for spec in FUSION_SPECS:
        output_by_name[spec.output] = spec
        for inp in spec.inputs:
            consumed_inputs.add(inp)

    # Client modlist: replace consumed inputs with fused outputs (both shared and client)
    new_client_map: dict[str, Path] = {}
    for p in orig_client:
        if p.name in consumed_inputs:
            continue
        new_client_map[p.name] = p
    for spec in FUSION_SPECS:
        new_client_map[spec.output] = out_dir / spec.output

    # Server modlist: start from client-resolved shared set, excluding all verified client-only JARs
    orig_server_names = {p.name for p in orig_server}
    new_server_map: dict[str, Path] = {}
    for p in orig_server:
        if p.name in consumed_inputs or p.name in SERVER_CLIENT_ONLY_EXCLUSIONS:
            continue
        new_server_map[p.name] = p
    for spec in FUSION_SPECS:
        if spec.side == "shared" and spec.output not in SERVER_CLIENT_ONLY_EXCLUSIONS:
            # Verify primary input was on server
            if spec.inputs[0] in orig_server_names:
                new_server_map[spec.output] = out_dir / spec.output

    new_client = [new_client_map[k] for k in sorted(new_client_map, key=lambda s: s.lower())]
    new_server = [new_server_map[k] for k in sorted(new_server_map, key=lambda s: s.lower())]
    return new_client, new_server


def verify_modlists(client_list: list[Path], server_list: list[Path]) -> None:
    for label, lst in (("client", client_list), ("server", server_list)):
        names = [p.name for p in lst]
        if len(names) != len(set(names)):
            raise ValueError(f"{label} modlist has duplicate basenames")
        missing = [str(p) for p in lst if not p.is_file()]
        if missing:
            raise ValueError(f"{label} modlist has {len(missing)} missing JAR(s): {missing[:5]}")
    server_names = {p.name for p in server_list}
    leaked_client = sorted(server_names & SERVER_CLIENT_ONLY_EXCLUSIONS)
    if leaked_client:
        raise ValueError(f"server modlist still contains client-only JARs: {leaked_client}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Deterministic OalgoCraft 26.4 Addon-to-Parent JAR Fusion (v5).")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", action="store_true", help="Build all fused suites into --out-dir")
    mode.add_argument("--check", action="store_true", help="Verify fused suites and modlists")
    parser.add_argument("--client-modlist", required=True, type=Path, help="Input (or check target) client modlist path")
    parser.add_argument("--server-modlist", required=True, type=Path, help="Input (or check target) server modlist path")
    parser.add_argument("--out-dir", required=True, type=Path, help="Directory for fused suite JARs")
    parser.add_argument("--out-client-modlist", type=Path, help="Optional path to write updated client modlist")
    parser.add_argument("--out-server-modlist", type=Path, help="Optional path to write updated server modlist")
    parser.add_argument("--report", type=Path, help="Optional JSON report path")
    args = parser.parse_args()

    try:
        orig_client = load_modlist(args.client_modlist)
        orig_server = load_modlist(args.server_modlist)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    if args.check:
        try:
            verify_modlists(orig_client, orig_server)
            checked = 0
            for spec in FUSION_SPECS:
                jp = args.out_dir / spec.output
                if not jp.is_file():
                    print(f"PENDING: missing fused suite {jp}")
                    return 1
                verify_jar_integrity(jp, expected_extra_files=spec.extra_files)
                checked += 1
            # Verify betteradvancedtooltips resides in shared KubeJS-Suite (not client-only ClientQoL-Suite)
            kjs_jar = args.out_dir / "KubeJS-Suite-26.4.jar"
            cqol_jar = args.out_dir / "ClientQoL-Suite-26.4.jar"
            kjs_ids = verify_jar_integrity(kjs_jar)["mod_ids"]
            cqol_ids = verify_jar_integrity(cqol_jar)["mod_ids"]
            if "betteradvancedtooltips" not in kjs_ids:
                raise ValueError("KubeJS-Suite-26.4.jar missing required shared modId 'betteradvancedtooltips'")
            if "betteradvancedtooltips" in cqol_ids:
                raise ValueError("ClientQoL-Suite-26.4.jar still contains 'betteradvancedtooltips'")
            print(
                f"OK: verified {checked}/{len(FUSION_SPECS)} fused suites, "
                f"client={len(orig_client)} (missing=0, dups=0), "
                f"server={len(orig_server)} (missing=0, dups=0, client_only_leaks=0)"
            )
            return 0
        except Exception as exc:
            print(f"CHECK FAILED: {exc}", file=sys.stderr)
            return 1

    # --apply mode
    jar_lookup: dict[str, Path] = {}
    for p in orig_client + orig_server:
        jar_lookup.setdefault(p.name, p)

    t_all = time.perf_counter()
    results = []
    try:
        for spec in FUSION_SPECS:
            res = fuse_one_suite(spec, jar_lookup, args.out_dir)
            results.append(res)
            print(
                f"  [{res['tier']:9s}|{res['side']:6s}] {res['output']:35s} "
                f"in={len(res['inputs']):2d} mods={res['mod_count']:2d} cls={res['class_count']:5d} "
                f"mx={res['mixin_count']:2d} at={len(res['at_files'])} jij={res['jij_count']:2d} "
                f"ebs={res['ebs_scoped']:2d} {res['size'] // 1024:6d}KB ({res['elapsed_ms']}ms)"
            )

        new_client, new_server = build_new_modlists(orig_client, orig_server, args.out_dir)
        verify_modlists(new_client, new_server)

        if args.out_client_modlist:
            args.out_client_modlist.parent.mkdir(parents=True, exist_ok=True)
            args.out_client_modlist.write_text(
                "\n".join(str(p) for p in new_client) + "\n", encoding="utf-8", newline="\n"
            )
        if args.out_server_modlist:
            args.out_server_modlist.parent.mkdir(parents=True, exist_ok=True)
            args.out_server_modlist.write_text(
                "\n".join(str(p) for p in new_server) + "\n", encoding="utf-8", newline="\n"
            )

        summary = {
            "suites_built": len(results),
            "orig_client_count": len(orig_client),
            "new_client_count": len(new_client),
            "client_reduction": len(orig_client) - len(new_client),
            "orig_server_count": len(orig_server),
            "new_server_count": len(new_server),
            "server_reduction": len(orig_server) - len(new_server),
            "total_ebs_scoped": sum(r["ebs_scoped"] for r in results),
            "total_elapsed_s": round(time.perf_counter() - t_all, 2),
            "suites": results,
        }
        if args.report:
            args.report.parent.mkdir(parents=True, exist_ok=True)
            args.report.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")

        print(
            f"\nSUMMARY: {len(results)} suites built in {summary['total_elapsed_s']}s | "
            f"client modlist: {len(orig_client)} -> {len(new_client)} (-{summary['client_reduction']}) | "
            f"server modlist: {len(orig_server)} -> {len(new_server)} (-{summary['server_reduction']}) | "
            f"unscoped EBS fixed: {summary['total_ebs_scoped']}"
        )
        return 0
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
