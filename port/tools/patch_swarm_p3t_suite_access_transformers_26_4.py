#!/usr/bin/env python3
"""p3t fix: Restore MC 26.4-verified AccessTransformer entries dropped during v3 suite merges.

Root cause (v3 client boot run6 on asus-rog 2026-12-22):
  During v3 suite merging, `Worldgen-Suite-26.4.jar` lost its entire `META-INF/accesstransformer.cfg`
  and `[[accessTransformers]]` declaration in `META-INF/neoforge.mods.toml`, causing worldgen worker
  threads to crash immediately when placing any structure piece:
    `java.lang.IllegalAccessError: failed to access class`
    `net.minecraft.world.level.levelgen.structure.structures.NetherFortressPieces$NetherBridgePiece`
    `from class dev.worldgen.lithostitched.api.worldgen.processor.LithostitchedProcessorLists`
  A full audit of all merged-suite JARs against their unmerged source JARs and `minecraft-26.4`
  identified 3 suites with dropped MC 26.4-verified AccessTransformer entries:
    1. `Worldgen-Suite-26.4.jar`: 26 missing lines (`lithostitched` + `repurposed_structures`) +
       missing `[[accessTransformers]]` block in `META-INF/neoforge.mods.toml`
    2. `Create-Suite-26.4.jar`: 29 missing lines (`create` + `create_enchantment_industry` + `garnished`)
    3. `Mekanism-Suite-26.4.jar`: 1 missing line (`mekanism_turrets`: `BaseEntityBlock.createTickerHelper`)

Fix (idempotent, deterministic):
  Ensure every MC 26.4-verified AccessTransformer line for each matched suite is present in
  `META-INF/accesstransformer.cfg` and declared via `[[accessTransformers]]` in
  `META-INF/neoforge.mods.toml`. Validates resulting `neoforge.mods.toml` with `tomllib.loads()`,
  strips JAR signatures, preserves `ZIP_STORED` on `META-INF/jarjar/*.jar` entries, and enforces
  strict target preconditions (exit code 2 on missing/unrecognized target).

Usage:
  python -B patch_swarm_p3t_suite_access_transformers_26_4.py --apply <mods_dir_or_jar>...
  python -B patch_swarm_p3t_suite_access_transformers_26_4.py --check <mods_dir_or_jar>...
Exit code: 0 up to date or applied, 1 pending changes (--check), 2 error.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
import tempfile
import time
import tomllib
import zipfile
import zlib
from pathlib import Path

AT_PATH = "META-INF/accesstransformer.cfg"
TOML_PATH = "META-INF/neoforge.mods.toml"
DEFLATE_LEVEL = 6
ENTRY_TIME = (2026, 4, 1, 0, 0, 0)
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)

WORLDGEN_AT_LINES: tuple[str, ...] = (
    # lithostitched (25 MC 26.4-verified entries)
    "public net.minecraft.resources.RegistryLoadTask$PendingRegistration",
    "public-f net.minecraft.world.attribute.EnvironmentAttributeLayer",
    "public net.minecraft.world.attribute.EnvironmentAttributeSystem$Builder addLayer(Lnet/minecraft/world/attribute/EnvironmentAttribute;Lnet/minecraft/world/attribute/EnvironmentAttributeLayer;)Lnet/minecraft/world/attribute/EnvironmentAttributeSystem$Builder;",
    "public net.minecraft.world.attribute.EnvironmentAttributeSystem$ValueSampler",
    "public net.minecraft.world.level.ChunkPos x",
    "public net.minecraft.world.level.ChunkPos z",
    "public net.minecraft.world.level.biome.Biome$ClimateSettings",
    "public net.minecraft.world.level.biome.Biome$ClimateSettings <init>(ZFLnet/minecraft/world/level/biome/Biome$TemperatureModifier;F)V",
    "public net.minecraft.world.level.biome.Climate$RTree",
    "public-f net.minecraft.world.level.levelgen.NoiseBasedChunkGenerator settings",
    "public net.minecraft.world.level.levelgen.feature.foliageplacers.MegaPineFoliagePlacer crownHeight",
    "public net.minecraft.world.level.levelgen.feature.rootplacers.MangroveRootPlacer simulateRoots(Lnet/minecraft/world/level/LevelSimulatedReader;Lnet/minecraft/util/RandomSource;Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/Direction;Lnet/minecraft/core/BlockPos;Ljava/util/List;I)Z",
    "public net.minecraft.world.level.levelgen.structure.structures.MineshaftPieces$MineShaftPiece",
    "public net.minecraft.world.level.levelgen.structure.structures.NetherFortressPieces$NetherBridgePiece",
    "public net.minecraft.world.level.levelgen.structure.structures.OceanMonumentPieces$OceanMonumentPiece",
    "public net.minecraft.world.level.levelgen.structure.structures.StrongholdPieces$StrongholdPiece",
    "public net.minecraft.world.level.levelgen.structure.structures.WoodlandMansionPieces$FirstFloorRoomCollection",
    "public net.minecraft.world.level.levelgen.structure.structures.WoodlandMansionPieces$FirstFloorRoomCollection <init>()V",
    "public net.minecraft.world.level.levelgen.structure.structures.WoodlandMansionPieces$FloorRoomCollection",
    "public net.minecraft.world.level.levelgen.structure.structures.WoodlandMansionPieces$MansionGrid",
    "public net.minecraft.world.level.levelgen.structure.structures.WoodlandMansionPieces$MansionPiecePlacer",
    "public net.minecraft.world.level.levelgen.structure.structures.WoodlandMansionPieces$SecondFloorRoomCollection",
    "public net.minecraft.world.level.levelgen.structure.structures.WoodlandMansionPieces$SecondFloorRoomCollection <init>()V",
    "public net.minecraft.world.level.levelgen.structure.structures.WoodlandMansionPieces$ThirdFloorRoomCollection",
    "public net.minecraft.world.level.levelgen.structure.structures.WoodlandMansionPieces$ThirdFloorRoomCollection <init>()V",
    # repurposed_structures (1 MC 26.4-verified entry)
    "public net.minecraft.world.level.levelgen.feature.trunkplacers.TrunkPlacerType <init>(Lcom/mojang/serialization/MapCodec;)V",
)

CREATE_AT_LINES: tuple[str, ...] = (
    # create + create_enchantment_industry + garnished (29 MC 26.4-verified entries)
    "public net.minecraft.client.gui.components.CommandSuggestions suggestions",
    "public net.minecraft.client.gui.components.CommandSuggestions$SuggestionsList <init>(Lnet/minecraft/client/gui/components/CommandSuggestions;IIILjava/util/List;Z)V",
    "public net.minecraft.client.model.geom.ModelPart cubes",
    "public net.minecraft.client.model.geom.ModelPart children",
    "public net.minecraft.client.multiplayer.ClientPacketListener serverChunkRadius",
    "protected net.minecraft.client.particle.Particle stoppedByCollision",
    "public-f net.minecraft.network.protocol.game.ClientboundPlayerAbilitiesPacket flyingSpeed",
    "public net.minecraft.server.MinecraftServer storageSource",
    "public net.minecraft.server.network.ServerGamePacketListenerImpl aboveGroundTickCount",
    "public net.minecraft.server.network.ServerGamePacketListenerImpl aboveGroundVehicleTickCount",
    "public net.minecraft.util.datafix.fixes.ItemStackComponentizationFix$ItemStackData",
    "public net.minecraft.world.damagesource.DamageSources *()",
    "public net.minecraft.world.entity.Entity removalReason",
    "public net.minecraft.world.entity.ExperienceOrb count",
    "public net.minecraft.world.entity.ExperienceOrb tryMergeToExisting(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/world/phys/Vec3;I)Z",
    "public net.minecraft.world.entity.ExperienceOrb repairPlayerItems(Lnet/minecraft/server/level/ServerPlayer;I)I",
    "public net.minecraft.world.entity.LivingEntity jumping",
    "protected-f net.minecraft.world.entity.decoration.HangingEntity recalculateBoundingBox()V",
    "public-f net.minecraft.world.item.HoneycombItem WAXABLES",
    "public net.minecraft.world.item.crafting.CraftingInput <init>(IILjava/util/List;)V",
    "public net.minecraft.world.item.crafting.Ingredient values",
    "public net.minecraft.world.item.crafting.RecipeManager recipes",
    "public net.minecraft.world.level.BaseSpawner spawnPotentials",
    "public net.minecraft.world.level.BaseSpawner nextSpawnData",
    "public net.minecraft.world.level.biome.BiomeManager biomeZoomSeed",
    "public net.minecraft.world.level.block.TransparentBlock <init>(Lnet/minecraft/world/level/block/state/BlockBehaviour$Properties;)V",
    "public net.minecraft.world.level.block.entity.BeaconBlockEntity beamSections",
    "public net.minecraft.world.level.chunk.HashMapPalette values",
    "public net.minecraft.world.level.chunk.PaletteResize",
)

MEKANISM_AT_LINES: tuple[str, ...] = (
    # mekanism_turrets (1 MC 26.4-verified entry)
    "public net.minecraft.world.level.block.BaseEntityBlock createTickerHelper(Lnet/minecraft/world/level/block/entity/BlockEntityType;Lnet/minecraft/world/level/block/entity/BlockEntityType;Lnet/minecraft/world/level/block/entity/BlockEntityTicker;)Lnet/minecraft/world/level/block/entity/BlockEntityTicker;",
)

# (suite_name, required_mod_ids, at_lines)
SUITE_SPECS: tuple[tuple[str, frozenset[str], tuple[str, ...]], ...] = (
    ("Worldgen-Suite", frozenset({"lithostitched", "repurposed_structures"}), WORLDGEN_AT_LINES),
    ("Create-Suite", frozenset({"create", "create_enchantment_industry", "garnished"}), CREATE_AT_LINES),
    ("Mekanism-Suite", frozenset({"mekanism", "mekanism_turrets"}), MEKANISM_AT_LINES),
)


def parse_mod_ids_and_at_decls(toml_text: str) -> tuple[set[str], list[str]]:
    data = tomllib.loads(toml_text)
    mod_ids = {m["modId"] for m in data.get("mods", []) if isinstance(m, dict) and "modId" in m}
    at_decls = [a["file"] for a in data.get("accessTransformers", []) if isinstance(a, dict) and "file" in a]
    return mod_ids, at_decls


def match_suite(jar_path: Path) -> tuple[str, tuple[str, ...]] | None:
    try:
        with zipfile.ZipFile(jar_path, "r") as z:
            if TOML_PATH not in z.namelist():
                return None
            mod_ids, _ = parse_mod_ids_and_at_decls(z.read(TOML_PATH).decode("utf-8"))
    except (zipfile.BadZipFile, UnicodeDecodeError, tomllib.TOMLDecodeError):
        return None
    for name, req_ids, lines in SUITE_SPECS:
        if req_ids.issubset(mod_ids):
            return name, lines
    return None


def collect_targets(paths: list[str]) -> list[tuple[Path, str, tuple[str, ...]]]:
    out: list[tuple[Path, str, tuple[str, ...]]] = []
    for raw in paths:
        p = Path(raw)
        cands = [p] if p.is_file() else sorted(p.glob("*.jar")) if p.is_dir() else []
        for c in cands:
            m = match_suite(c)
            if m is not None:
                out.append((c, m[0], m[1]))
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

            for name in sorted(replace):
                if name not in seen:
                    put(name, replace[name], ENTRY_TIME, 0, False)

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


def add_at_toml_block(toml_text: str) -> str:
    idx = toml_text.find("[[mods]]")
    if idx < 0:
        raise RuntimeError(f"cannot find [[mods]] anchor in {TOML_PATH}")
    block = f'[[accessTransformers]]\nfile = "{AT_PATH}"\n\n'
    new_toml = toml_text[:idx] + block + toml_text[idx:]
    # Strictly validate resulting TOML
    _, decls = parse_mod_ids_and_at_decls(new_toml)
    if AT_PATH not in decls:
        raise RuntimeError(f"TOML validation failed: {AT_PATH} missing after insertion")
    return new_toml


def process_suite(jar_path: Path, suite_name: str, req_lines: tuple[str, ...], apply: bool) -> int:
    with zipfile.ZipFile(jar_path, "r") as z:
        names = set(z.namelist())
        if TOML_PATH not in names:
            raise RuntimeError(f"missing {TOML_PATH} in {jar_path}")
        toml_text = z.read(TOML_PATH).decode("utf-8")
        _, at_decls = parse_mod_ids_and_at_decls(toml_text)
        cur_at_text = z.read(AT_PATH).decode("utf-8") if AT_PATH in names else ""

    existing_norm = {
        raw.split("#", 1)[0].strip()
        for raw in cur_at_text.splitlines()
        if raw.split("#", 1)[0].strip()
    }
    missing = [line for line in req_lines if line not in existing_norm]
    need_toml = AT_PATH not in at_decls

    if not missing and not need_toml:
        print(f"ALREADY_PATCHED: {jar_path} ({suite_name})")
        return 0
    if not apply:
        print(f"UNPATCHED: {jar_path} ({suite_name}: missing_at={len(missing)}, need_toml={need_toml})")
        return 1

    replace: dict[str, bytes] = {}
    if missing or AT_PATH not in names:
        base = cur_at_text.replace("\r\n", "\n")
        if base and not base.endswith("\n"):
            base += "\n"
        addition = "# Restored MC 26.4-verified AccessTransformers (p3t)\n" + "\n".join(missing) + "\n"
        replace[AT_PATH] = (base + addition).encode("utf-8")
    if need_toml:
        replace[TOML_PATH] = add_at_toml_block(toml_text).encode("utf-8")

    rewrite_jar(jar_path, replace)
    print(f"PATCHED: {jar_path} ({suite_name}: added_at={len(missing)}, updated_toml={need_toml})")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--check", action="store_true")
    ap.add_argument("targets", nargs="+")
    args = ap.parse_args()
    suites = collect_targets(args.targets)
    if not suites:
        print(f"ERROR: no target suite jar found in {args.targets}", file=sys.stderr)
        return 2
    try:
        rc = 0
        for jar_path, suite_name, req_lines in suites:
            rc = max(rc, process_suite(jar_path, suite_name, req_lines, args.apply))
        return rc
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
