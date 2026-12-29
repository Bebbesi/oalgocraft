#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x + JSON patcher for JAR-13 Dimensions slice
(MC 26.4, NeoForge 26.4.0.32-beta, Temurin Java 25 LTS).

Covers exclusively the 6 Dimension JARs:
  1. Aether-Suite-26.4.jar
     - aether.mixins.json: bump compatibilityLevel JAVA_21 -> JAVA_25.
     - AvoidObstaclesGoal.start: guard BlockPos.betweenClosed with Level.isLoaded(pos).
     - CrushGoal.start: guard BlockPos.betweenClosed with ServerLevel.isLoaded(pos).
     - EOTSController.tearDownRoom: guard wide (+/-10 XZ) betweenClosed with Level.isLoaded(pos).
     - GlowstoneRuinedPortalPiece.postProcess: replace BlockPos.betweenClosedStream().forEach()
       with zero-alloc MutableBlockPos loop.
     - META-INF/jarjar/nitrogen_internals-26.4-1.3.5-neoforge.jar :: BossRoomTracker.modifyRoom:
       guard BlockPos.betweenClosed with Level.isLoaded(pos) (repacked strictly ZIP_STORED).

  2. TwilightForest-Suite-26.4.jar
     - twilightforest_portal_fix.mixins.json: bump compatibilityLevel JAVA_21 -> JAVA_25.
     - assets/twilightforest/models/block/spiral_bricks/spiral_quarter.json: fix legacy 1.12
       texture block/stonebrick_carved -> minecraft:block/chiseled_stone_bricks.
     - assets/twilightforest/models/block/pillar/pillar_inventory.json: remove broken unused
       texture reference twilightforest:block/stone_twist/twist_crown.
     - TravellersModifiersManager.isModifierActive: empty-ItemStack fast-path before registry lookup.
     - TravellersGearLogic (live Spark 68ms EntityTickEvent$Post hotspot + attachment NBT bloat):
       * travellersBootsUnrestrained: early-return when stuckSpeedMultiplier == Vec3.ZERO.
       * travellersWingsGradualGlide / travellersVestHaste / travellersWingsHighJump: skip
         isModifierActive registry lookup when component value is null.
       * travellersBootsSlimySolesBounce / travellersGogglesZoom / travellersGearAutoRepair: use
         getExistingDataOrNull to avoid materializing & serializing attachments on every mob;
         avoid Iterator allocation in travellersGearAutoRepair.
       * travellersBootsStraightAhead: avoid Double.valueOf(1.0) and isModifierActive when feet
         lack STRAIGHT_AHEAD_MULTIPLIER while preserving immediate modifier removal on unequip.
     - ThornsBlock.getShape, WroughtIronFenceBlock.getShape, RopeBlock.{getShape,getCollisionShape}:
       cache pure state-driven VoxelShape combinations in bounded arrays (64 / 48 / 8 entries).
     - ClientGameEvents.clientTick:
       * Replace per-tick aurora biome List.stream().anyMatch() with zero-alloc indexed loop.
       * Replace per-tick 3x3 chunk HashSet + 9x ChunkPos + 18x getChunk + 9x Stream.filter().toList()
         beanstalk scan with zero-alloc direct chunk/BE loop.
     - LichAbsorbMinionsGoal.tick: replace Stream.filter().toList().getFirst() with zero-alloc loop.
     - SeekerArrow.updateTarget: replace Stream.filter(Monster).toList() with lazy zero-alloc loop.
     - Lich.{turnNearbyCandles,lightNearbyCandles}: guard betweenClosed loops with Level.isLoaded(pos).
     - CarminiteReactorBlock.affectNeighborsAfterRemoval: guard betweenClosed with ServerLevel.isLoaded(pos).
     - HollowTreeStructure.checkSaplingClearance: guard 7x129x7 clearance scan with ServerLevel.isLoaded(pos).

  3. The_Undergarden-26.4-0.9.9.jar
     - UGClientRegistrationEvents.lambda$registerCustomRenderData$1: null-guard
       entity.getAttribute(Attributes.MOVEMENT_SPEED) before .hasModifier(...) (prevents client render NPE).
     - ForgottenGuardian.customServerAiStep: guard betweenClosed with ServerLevel.isLoaded(pos).
     - Muncher.aiStep: guard betweenClosed with ServerLevel.isLoaded(pos).

  4. deeperdarker-neoforge-26.4-1.4.1.jar
     - AncientVaseBlock.getShape: lazy-cache constant VoxelShape union.
     - BloomingStemBlock.getShape: cache 6-bit VoxelShape[64] combinations (eliminates up to 6x
       Shapes.join per call).
     - SculkSnapper.applyTamingSideEffects: null-guard getAttribute(MAX_HEALTH) before setBaseValue().

  5. eternalstarlight-26.4.jar
     - MobInfoBookComponent + ESClientHandler.clearWorldSpecificVars: fix permanent ClientLevel
       memory leak in static CACHED_ENTITY_SAMPLES (clear on world leave and ClientLevel switch).
     - CaveMossFullBlock.updateShape & ShadegrieveBlock.updateShape: eliminate Arrays.stream().filter().toList()
       + 4 redundant BlockPos/getBlockState lookups with single lookup + short-circuit 4-dir check.
     - ThrownBoomerang.tick: skip entity query & sort completely when homingStrength <= 0; replace
       Stream.sorted().toList() with O(n) single-pass linear scan when homing is active.
     - BoltRenderer.hasBoltsToRender: eliminate per-frame synchronized Stream.anyMatch() with direct loop.
     - Stranghoul$GoToWantedItemGoal.canUse: replace O(n log n) Stream.filter().sorted().toList().getFirst()
       with O(n) single-pass linear scan.
     - RedVelvetumossBlock.randomTick: replace Arrays.stream(DIRECTIONS).noneMatch() with indexed loop.
     - ESBiomes.anyNearbyGoldenGrassBlock: replace 343-pos BlockPos.betweenClosedStream().filter().anyMatch()
       with zero-Stream 63-pos Manhattan-3 diamond MutableBlockPos loop.
     - AbstractDuskLightBlockEntity.tick: guard 30-block raycast block-entity/state access with Level.isLoaded(pos).
     - StarlightGolemSmashPhase.tick: guard 3D shockwave loop with Level.isLoaded(pos).

  6. the_bumblezone-26.4.jar
     - data/the_bumblezone/worldgen/template_pool/beehemoths.json: replace missing
       the_bumblezone:beehemoths/regular NBT reference (used by 4 bumbling_beepartments rooms)
       with minecraft:empty_pool_element.
     - BzWorldSavedData.baseTeleporting: guard null destLevel (prevents server tick NPE if
       queued target dimension is missing/unloaded and removes stale queue entry).
     - HeavyAir.isInHeavyAir: guard betweenClosed with Level.isLoaded(pos).
     - CosmicCrystalEntity.collidingAttackExplosion: guard betweenClosed with Level.isLoaded(pos).
     - SentryWatcherEntity.destroyBlocksInWay: guard betweenClosed with Level.isLoaded(pos).
     - EntityTeleportationHookup.playerTick: replace PoiManager.getInRange(...).toList().isEmpty()
       with Stream.findAny().isEmpty().
     - BeeQueenEntity.tick: replace keySet.stream().skip(...).findFirst().orElse(null) with
       zero-Stream iterator pick.

Invariants enforced:
  - Strictly ClassWriter(cr, ClassWriter.COMPUTE_MAXS) (NEVER COMPUTE_FRAMES or EXPAND_FRAMES).
  - Explicit F_FULL / F_SAME / F_SAME1 frames on every new branch/helper; class major <= 69.
  - CheckClassAdapter + BasicVerifier run on every modified class.
  - Signatures (.SF/.RSA/.DSA/.EC) stripped; ZIP_STORED preserved on META-INF/jarjar/*.jar & dirs.
  - Strict --check (read-only, exit 0 if applied, 1 if pending) and idempotent --apply.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import (
    find_asm_classpath,
    find_java_tools,
    verify_zip_integrity,
)

SLICE_JARS = (
    "Aether-Suite-26.4.jar",
    "TwilightForest-Suite-26.4.jar",
    "The_Undergarden-26.4-0.9.9.jar",
    "deeperdarker-neoforge-26.4-1.4.1.jar",
    "eternalstarlight-26.4.jar",
    "the_bumblezone-26.4.jar",
)

JAVA_PATCHER = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;

public final class PatchS50Jar13 implements Opcodes {
    static int pendingItems = 0;
    static int patchedItems = 0;
    static final List<String> log = new ArrayList<>();

    public static void main(String[] args) {
        try {
            runMain(args);
        } catch (Throwable t) {
            t.printStackTrace(System.err);
            System.exit(2);
        }
    }

    static void runMain(String[] args) throws Exception {
        if (args.length < 2) {
            System.err.println("Usage: PatchS50Jar13 <check|apply> <jar...>");
            System.exit(2);
        }
        boolean apply = "apply".equals(args[0]);
        if (!apply && !"check".equals(args[0])) {
            System.err.println("Invalid mode: " + args[0]);
            System.exit(2);
        }
        boolean anyPending = false;
        for (int i = 1; i < args.length; i++) {
            Path jarPath = Path.of(args[i]);
            if (!Files.isRegularFile(jarPath)) {
                System.err.println("MISSING_JAR: " + jarPath);
                System.exit(2);
            }
            int before = pendingItems;
            boolean changed = processJar(jarPath, apply);
            if (changed) anyPending = true;
            System.out.printf("S50_JAR13 JAR=%s mode=%s changed=%s delta=%d%n",
                    jarPath.getFileName(), args[0], changed, (pendingItems - before));
        }
        for (String line : log) {
            System.out.println("  " + line);
        }
        System.out.printf("S50_JAR13_SUMMARY pending=%d patched=%d%n", pendingItems, patchedItems);
        if (!apply && anyPending) {
            System.exit(1);
        }
    }

    static boolean isSignature(String name) {
        if (!name.startsWith("META-INF/")) return false;
        String u = name.toUpperCase(Locale.ROOT);
        return u.endsWith(".SF") || u.endsWith(".RSA") || u.endsWith(".DSA") || u.endsWith(".EC");
    }

    static boolean processJar(Path jarPath, boolean apply) throws Exception {
        String jn = jarPath.getFileName().toString();
        byte[] raw = Files.readAllBytes(jarPath);
        byte[] out = transformJarBytes(jn, raw, apply);
        if (out == null) return false;
        if (!apply) return true;

        Path tmp = jarPath.resolveSibling(jarPath.getFileName().toString() + ".s50tmp");
        Files.write(tmp, out);
        try (ZipFile zf = new ZipFile(tmp.toFile())) {
            Enumeration<? extends ZipEntry> en = zf.entries();
            while (en.hasMoreElements()) {
                ZipEntry e = en.nextElement();
                try (InputStream is = zf.getInputStream(e)) {
                    is.readAllBytes();
                }
            }
        }
        IOException last = null;
        for (int a = 0; a < 8; a++) {
            try {
                Files.move(tmp, jarPath, StandardCopyOption.REPLACE_EXISTING);
                last = null;
                break;
            } catch (IOException ex) {
                last = ex;
                Thread.sleep(400);
            }
        }
        if (last != null) {
            Files.deleteIfExists(tmp);
            throw last;
        }
        return true;
    }

    static byte[] transformJarBytes(String jn, byte[] jarBytes, boolean apply) throws Exception {
        List<ZipEntry> entries = new ArrayList<>();
        Map<String, byte[]> entryData = new LinkedHashMap<>();
        try (ZipInputStream zis = new ZipInputStream(new ByteArrayInputStream(jarBytes))) {
            ZipEntry ze;
            while ((ze = zis.getNextEntry()) != null) {
                String name = ze.getName();
                if (entryData.containsKey(name)) continue;
                entries.add(ze);
                entryData.put(name, zis.readAllBytes());
            }
        }

        Map<String, byte[]> replacements = new LinkedHashMap<>();
        boolean changed = false;

        for (ZipEntry ze : entries) {
            String name = ze.getName();
            byte[] data = entryData.get(name);
            byte[] updated = null;

            if (name.endsWith(".class") && !name.startsWith("META-INF/versions/")) {
                updated = dispatchClass(jn, name, data);
            } else if ("Aether-Suite-26.4.jar".equals(jn) && "aether.mixins.json".equals(name)) {
                updated = patchMixinCompatLevel(data, "aether.mixins.json");
            } else if ("TwilightForest-Suite-26.4.jar".equals(jn) && "twilightforest_portal_fix.mixins.json".equals(name)) {
                updated = patchMixinCompatLevel(data, "twilightforest_portal_fix.mixins.json");
            } else if ("TwilightForest-Suite-26.4.jar".equals(jn) && "assets/twilightforest/models/block/spiral_bricks/spiral_quarter.json".equals(name)) {
                updated = patchTfSpiralQuarterModel(data);
            } else if ("TwilightForest-Suite-26.4.jar".equals(jn) && "assets/twilightforest/models/block/pillar/pillar_inventory.json".equals(name)) {
                updated = patchTfPillarInventoryModel(data);
            } else if ("the_bumblezone-26.4.jar".equals(jn) && "data/the_bumblezone/worldgen/template_pool/beehemoths.json".equals(name)) {
                updated = patchBumblezoneBeehemothsPool(data);
            } else if ("Aether-Suite-26.4.jar".equals(jn) && "META-INF/jarjar/nitrogen_internals-26.4-1.3.5-neoforge.jar".equals(name)) {
                updated = transformJarBytes("nitrogen_internals-26.4-1.3.5-neoforge.jar", data, apply);
            }

            if (updated != null) {
                changed = true;
                if (!name.endsWith(".jar")) {
                    pendingItems++;
                    log.add(jn + " :: " + name);
                    if (apply) patchedItems++;
                }
                if (apply) {
                    replacements.put(name, updated);
                }
            }
        }

        if (!changed) return null;
        if (!apply) return new byte[0];

        ByteArrayOutputStream baos = new ByteArrayOutputStream(jarBytes.length + 65536);
        try (ZipOutputStream zos = new ZipOutputStream(baos)) {
            zos.setLevel(6);
            for (ZipEntry orig : entries) {
                String name = orig.getName();
                if (isSignature(name)) continue;
                byte[] data = replacements.getOrDefault(name, entryData.get(name));
                ZipEntry out = new ZipEntry(name);
                if (orig.getLastModifiedTime() != null) out.setLastModifiedTime(orig.getLastModifiedTime());
                int method = (orig.isDirectory() || orig.getMethod() == ZipEntry.STORED || name.startsWith("META-INF/jarjar/"))
                        ? ZipEntry.STORED : ZipEntry.DEFLATED;
                out.setMethod(method);
                if (method == ZipEntry.STORED) {
                    out.setSize(data.length);
                    out.setCompressedSize(data.length);
                    CRC32 crc = new CRC32();
                    crc.update(data);
                    out.setCrc(crc.getValue());
                }
                zos.putNextEntry(out);
                if (!orig.isDirectory()) zos.write(data);
                zos.closeEntry();
            }
        }
        return baos.toByteArray();
    }

    static byte[] patchMixinCompatLevel(byte[] data, String label) {
        String txt = new String(data, StandardCharsets.UTF_8);
        if (!txt.contains("\"JAVA_21\"")) return null;
        String out = txt.replace("\"JAVA_21\"", "\"JAVA_25\"");
        if (out.equals(txt)) return null;
        return out.getBytes(StandardCharsets.UTF_8);
    }

    static byte[] patchTfSpiralQuarterModel(byte[] data) {
        String txt = new String(data, StandardCharsets.UTF_8);
        if (!txt.contains("\"block/stonebrick_carved\"")) return null;
        String out = txt.replace("\"block/stonebrick_carved\"", "\"minecraft:block/chiseled_stone_bricks\"");
        if (out.equals(txt)) return null;
        return out.getBytes(StandardCharsets.UTF_8);
    }

    static byte[] patchTfPillarInventoryModel(byte[] data) {
        String txt = new String(data, StandardCharsets.UTF_8);
        String needle = "\"crown\":\"twilightforest:block/stone_twist/twist_crown\",";
        if (!txt.contains(needle)) return null;
        String out = txt.replace(needle, "");
        if (out.equals(txt)) return null;
        return out.getBytes(StandardCharsets.UTF_8);
    }

    static byte[] patchBumblezoneBeehemothsPool(byte[] data) {
        String txt = new String(data, StandardCharsets.UTF_8);
        if (!txt.contains("the_bumblezone:beehemoths/regular")) return null;
        String fixed = "{\n"
                + "  \"fallback\": \"minecraft:empty\",\n"
                + "  \"elements\": [\n"
                + "    {\n"
                + "      \"weight\": 1,\n"
                + "      \"element\": {\n"
                + "        \"element_type\": \"minecraft:empty_pool_element\"\n"
                + "      }\n"
                + "    }\n"
                + "  ]\n"
                + "}\n";
        return fixed.getBytes(StandardCharsets.UTF_8);
    }

    static byte[] dispatchClass(String jn, String name, byte[] data) {
        if ("Aether-Suite-26.4.jar".equals(jn)) {
            if ("com/aetherteam/aether/entity/monster/dungeon/boss/goal/AvoidObstaclesGoal.class".equals(name)) {
                return runPatch(name, data, cn -> patchLoopIsLoadedViaFieldLevel(
                        cn, "start", "()V",
                        "slider", "Lcom/aetherteam/aether/entity/monster/dungeon/boss/Slider;",
                        "com/aetherteam/aether/entity/monster/dungeon/boss/Slider", 8));
            }
            if ("com/aetherteam/aether/entity/monster/dungeon/boss/goal/CrushGoal.class".equals(name)) {
                return runPatch(name, data, cn -> patchLoopIsLoadedLocal(
                        cn, "start", "()V", 2, 5, "net/minecraft/server/level/ServerLevel"));
            }
            if ("io/github/razordevs/deep_aether/entity/living/boss/eots/EOTSController.class".equals(name)) {
                return runPatch(name, data, cn -> patchLoopIsLoadedThisLevel(
                        cn, "tearDownRoom", "()V", 3));
            }
            if ("com/aetherteam/aether/world/structurepiece/GlowstoneRuinedPortalPiece.class".equals(name)) {
                return runPatch(name, data, PatchS50Jar13::patchAetherRuinedPortalLoop);
            }
        } else if ("nitrogen_internals-26.4-1.3.5-neoforge.jar".equals(jn)) {
            if ("com/aetherteam/nitrogen/entity/BossRoomTracker.class".equals(name)) {
                return runPatch(name, data, cn -> patchLoopIsLoadedLocal(
                        cn, "modifyRoom",
                        "(Lnet/minecraft/world/entity/Mob;Lcom/aetherteam/nitrogen/entity/BossRoomTracker$ModifyPosition;)V",
                        4, 6, "net/minecraft/world/level/Level"));
            }
        } else if ("TwilightForest-Suite-26.4.jar".equals(jn)) {
            if ("twilightforest/init/custom/TravellersModifiersManager.class".equals(name)) {
                return runPatch(name, data, PatchS50Jar13::patchTfTravellersModifiersFastPath);
            }
            if ("twilightforest/item/travellers_gear/TravellersGearLogic.class".equals(name)) {
                return runPatch(name, data, PatchS50Jar13::patchTfTravellersGearLogic);
            }
            if ("twilightforest/block/ThornsBlock.class".equals(name)) {
                return runPatch(name, data, PatchS50Jar13::patchTfThornsShapeCache);
            }
            if ("twilightforest/block/WroughtIronFenceBlock.class".equals(name)) {
                return runPatch(name, data, PatchS50Jar13::patchTfWroughtIronFenceShapeCache);
            }
            if ("twilightforest/block/RopeBlock.class".equals(name)) {
                return runPatch(name, data, PatchS50Jar13::patchTfRopeShapeCache);
            }
            if ("twilightforest/client/event/ClientGameEvents.class".equals(name)) {
                return runPatch(name, data, PatchS50Jar13::patchTfClientGameEvents);
            }
            if ("twilightforest/entity/ai/goal/LichAbsorbMinionsGoal.class".equals(name)) {
                return runPatch(name, data, PatchS50Jar13::patchTfLichAbsorbMinions);
            }
            if ("twilightforest/entity/projectile/SeekerArrow.class".equals(name)) {
                return runPatch(name, data, PatchS50Jar13::patchTfSeekerArrow);
            }
            if ("twilightforest/entity/boss/Lich.class".equals(name)) {
                return runPatch(name, data, cn -> {
                    boolean a = patchLoopIsLoadedThisLevel(cn, "turnNearbyCandles", "(IZ)V", 6);
                    boolean b = patchLoopIsLoadedThisLevel(cn, "lightNearbyCandles", "()V", 2);
                    return a || b;
                });
            }
            if ("twilightforest/block/CarminiteReactorBlock.class".equals(name)) {
                return runPatch(name, data, cn -> patchLoopIsLoadedLocal(
                        cn, "affectNeighborsAfterRemoval",
                        "(Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/core/BlockPos;Z)V",
                        2, 6, "net/minecraft/server/level/ServerLevel"));
            }
            if ("twilightforest/world/components/structures/type/HollowTreeStructure.class".equals(name)) {
                return runPatch(name, data, PatchS50Jar13::patchTfHollowTreeClearance);
            }
        } else if ("The_Undergarden-26.4-0.9.9.jar".equals(jn)) {
            if ("quek/undergarden/client/event/UGClientRegistrationEvents.class".equals(name)) {
                return runPatch(name, data, PatchS50Jar13::patchUgChillyRenderAttrGuard);
            }
            if ("quek/undergarden/entity/monster/boss/ForgottenGuardian.class".equals(name)) {
                return runPatch(name, data, cn -> patchLoopIsLoadedLocal(
                        cn, "customServerAiStep", "(Lnet/minecraft/server/level/ServerLevel;)V",
                        1, 4, "net/minecraft/server/level/ServerLevel"));
            }
            if ("quek/undergarden/entity/monster/cavern/Muncher.class".equals(name)) {
                return runPatch(name, data, cn -> patchLoopIsLoadedLocal(
                        cn, "aiStep", "()V", 1, 4, "net/minecraft/server/level/ServerLevel"));
            }
        } else if ("deeperdarker-neoforge-26.4-1.4.1.jar".equals(jn)) {
            if ("com/kyanite/deeperdarker/content/blocks/AncientVaseBlock.class".equals(name)) {
                return runPatch(name, data, PatchS50Jar13::patchDdAncientVaseShape);
            }
            if ("com/kyanite/deeperdarker/content/blocks/BloomingStemBlock.class".equals(name)) {
                return runPatch(name, data, PatchS50Jar13::patchDdBloomingStemShapeCache);
            }
            if ("com/kyanite/deeperdarker/content/entities/SculkSnapper.class".equals(name)) {
                return runPatch(name, data, PatchS50Jar13::patchDdSculkSnapperAttrGuard);
            }
        } else if ("eternalstarlight-26.4.jar".equals(jn)) {
            if ("cn/leolezury/eternalstarlight/common/client/book/component/MobInfoBookComponent.class".equals(name)) {
                return runPatch(name, data, PatchS50Jar13::patchEsMobInfoBookCache);
            }
            if ("cn/leolezury/eternalstarlight/common/client/handler/ESClientHandler.class".equals(name)) {
                return runPatch(name, data, PatchS50Jar13::patchEsClientHandlerClearBook);
            }
            if ("cn/leolezury/eternalstarlight/common/block/CaveMossFullBlock.class".equals(name)) {
                return runPatch(name, data, cn -> patchEsMossUpdateShape(cn, "below", "BOTTOM"));
            }
            if ("cn/leolezury/eternalstarlight/common/block/ShadegrieveBlock.class".equals(name)) {
                return runPatch(name, data, cn -> patchEsMossUpdateShape(cn, "above", "TOP"));
            }
            if ("cn/leolezury/eternalstarlight/common/entity/projectile/ThrownBoomerang.class".equals(name)) {
                return runPatch(name, data, PatchS50Jar13::patchEsThrownBoomerang);
            }
            if ("cn/leolezury/eternalstarlight/common/client/renderer/effect/BoltRenderer.class".equals(name)) {
                return runPatch(name, data, PatchS50Jar13::patchEsBoltRenderer);
            }
            if ("cn/leolezury/eternalstarlight/common/entity/living/monster/Stranghoul$GoToWantedItemGoal.class".equals(name)) {
                return runPatch(name, data, PatchS50Jar13::patchEsStranghoulGoal);
            }
            if ("cn/leolezury/eternalstarlight/common/block/RedVelvetumossBlock.class".equals(name)) {
                return runPatch(name, data, PatchS50Jar13::patchEsRedVelvetumoss);
            }
            if ("cn/leolezury/eternalstarlight/common/data/ESBiomes.class".equals(name)) {
                return runPatch(name, data, PatchS50Jar13::patchEsBiomesGoldenGrass);
            }
            if ("cn/leolezury/eternalstarlight/common/block/entity/AbstractDuskLightBlockEntity.class".equals(name)) {
                return runPatch(name, data, PatchS50Jar13::patchEsDuskLightIsLoaded);
            }
            if ("cn/leolezury/eternalstarlight/common/entity/living/boss/golem/StarlightGolemSmashPhase.class".equals(name)) {
                return runPatch(name, data, PatchS50Jar13::patchEsStarlightGolemSmashIsLoaded);
            }
        } else if ("the_bumblezone-26.4.jar".equals(jn)) {
            if ("com/telepathicgrunt/the_bumblezone/entities/teleportation/BzWorldSavedData.class".equals(name)) {
                return runPatch(name, data, PatchS50Jar13::patchBzBaseTeleportingNullGuard);
            }
            if ("com/telepathicgrunt/the_bumblezone/blocks/HeavyAir.class".equals(name)) {
                return runPatch(name, data, cn -> patchLoopIsLoadedLocal(
                        cn, "isInHeavyAir", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/world/phys/AABB;)Z",
                        0, 3, "net/minecraft/world/level/Level"));
            }
            if ("com/telepathicgrunt/the_bumblezone/entities/living/CosmicCrystalEntity.class".equals(name)) {
                return runPatch(name, data, cn -> patchLoopIsLoadedThisLevel(
                        cn, "collidingAttackExplosion", "()V", 2));
            }
            if ("com/telepathicgrunt/the_bumblezone/entities/nonliving/SentryWatcherEntity.class".equals(name)) {
                return runPatch(name, data, cn -> patchLoopIsLoadedThisLevel(
                        cn, "destroyBlocksInWay", "()V", 15));
            }
            if ("com/telepathicgrunt/the_bumblezone/entities/teleportation/EntityTeleportationHookup.class".equals(name)) {
                return runPatch(name, data, PatchS50Jar13::patchBzPlayerTickPoiFindAny);
            }
            if ("com/telepathicgrunt/the_bumblezone/entities/mobs/BeeQueenEntity.class".equals(name)) {
                return runPatch(name, data, PatchS50Jar13::patchBzBeeQueenRandomKey);
            }
        }
        return null;
    }

    @FunctionalInterface
    interface ClassPatch { boolean apply(ClassNode cn); }

    static byte[] runPatch(String label, byte[] data, ClassPatch patch) {
        ClassReader cr = new ClassReader(data);
        ClassNode cn = new ClassNode(ASM9);
        cr.accept(cn, 0);
        if ((cn.version & 0xFFFF) > 69) {
            throw new IllegalStateException("Class major > 69: " + label);
        }
        if (!patch.apply(cn)) return null;
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClass(label, out);
        return out;
    }

    static void verifyClass(String label, byte[] bytes) {
        ClassReader cr = new ClassReader(bytes);
        ClassNode vn = new ClassNode(ASM9);
        cr.accept(new CheckClassAdapter(vn, false), 0);
        Set<String> seenFields = new HashSet<>();
        for (FieldNode fn : vn.fields) {
            if (!seenFields.add(fn.name + ":" + fn.desc)) {
                throw new IllegalStateException("Duplicate field in " + label + ": " + fn.name + ":" + fn.desc);
            }
        }
        Set<String> seenMethods = new HashSet<>();
        for (MethodNode mn : vn.methods) {
            if (!seenMethods.add(mn.name + mn.desc)) {
                throw new IllegalStateException("Duplicate method in " + label + ": " + mn.name + mn.desc);
            }
        }
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : vn.methods) {
            if ((mn.access & (ACC_ABSTRACT | ACC_NATIVE)) != 0 || mn.instructions == null || mn.instructions.size() == 0) continue;
            try {
                analyzer.analyze(vn.name, mn);
            } catch (AnalyzerException ex) {
                throw new IllegalStateException("BasicVerifier failed on " + label + "#" + mn.name + mn.desc + ": " + ex.getMessage(), ex);
            }
        }
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        return null;
    }

    static boolean hasField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) {
            if (fn.name.equals(name)) return true;
        }
        return false;
    }

    static void addMarker(ClassNode cn, String name) {
        if (!hasField(cn, name)) {
            cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC, name, "Z", null, Boolean.TRUE));
        }
    }

    static boolean hasMethodCallName(MethodNode mn, String name) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals(name)) return true;
        }
        return false;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        AbstractInsnNode p = n == null ? null : n.getPrevious();
        while (p != null && (p instanceof LabelNode || p instanceof LineNumberNode || p instanceof FrameNode)) {
            p = p.getPrevious();
        }
        return p;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode x = n == null ? null : n.getNext();
        while (x != null && (x instanceof LabelNode || x instanceof LineNumberNode || x instanceof FrameNode)) {
            x = x.getNext();
        }
        return x;
    }

    static void removeRange(InsnList list, AbstractInsnNode start, AbstractInsnNode end) {
        AbstractInsnNode cur = start;
        while (true) {
            AbstractInsnNode next = cur.getNext();
            list.remove(cur);
            if (cur == end) break;
            cur = next;
        }
    }

    static LabelNode findIteratorLoopHeader(AbstractInsnNode afterNext) {
        AbstractInsnNode cur = afterNext;
        while (cur != null) {
            if (cur instanceof LabelNode ln) {
                AbstractInsnNode a = nextReal(ln);
                AbstractInsnNode b = nextReal(a);
                if (a instanceof VarInsnNode va && va.getOpcode() == ALOAD
                        && b instanceof MethodInsnNode mb
                        && "java/util/Iterator".equals(mb.owner)
                        && "hasNext".equals(mb.name)
                        && "()Z".equals(mb.desc)) {
                    return ln;
                }
            }
            cur = cur.getPrevious();
        }
        return null;
    }

    static VarInsnNode findBlockPosLoopStore(MethodNode mn, int posLocal) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode vi && vi.getOpcode() == ASTORE && vi.var == posLocal) {
                AbstractInsnNode p1 = prevReal(vi);
                AbstractInsnNode p0 = prevReal(p1);
                if (p1 instanceof TypeInsnNode ti && ti.getOpcode() == CHECKCAST
                        && "net/minecraft/core/BlockPos".equals(ti.desc)
                        && p0 instanceof MethodInsnNode mi
                        && "java/util/Iterator".equals(mi.owner)
                        && "next".equals(mi.name)) {
                    return vi;
                }
            }
        }
        return null;
    }

    // Generic betweenClosed isLoaded guard using a local Level/ServerLevel slot (zero new frames!)
    static boolean patchLoopIsLoadedLocal(ClassNode cn, String methodName, String desc,
                                          int levelLocal, int posLocal, String levelOwner) {
        MethodNode mn = findMethod(cn, methodName, desc);
        if (mn == null) throw new IllegalStateException("Missing " + cn.name + "#" + methodName + desc);
        if (hasMethodCallName(mn, "isLoaded")) return false;
        VarInsnNode store = findBlockPosLoopStore(mn, posLocal);
        if (store == null) throw new IllegalStateException("Missing BlockPos ASTORE " + posLocal + " in " + cn.name + "#" + methodName);
        LabelNode header = findIteratorLoopHeader(store);
        if (header == null) throw new IllegalStateException("Missing loop header in " + cn.name + "#" + methodName);

        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(ALOAD, levelLocal));
        guard.add(new VarInsnNode(ALOAD, posLocal));
        guard.add(new MethodInsnNode(INVOKEVIRTUAL, levelOwner, "isLoaded", "(Lnet/minecraft/core/BlockPos;)Z", false));
        guard.add(new JumpInsnNode(IFEQ, header));
        mn.instructions.insert(store, guard);
        return true;
    }

    // Generic betweenClosed isLoaded guard using this.level() (zero new frames!)
    static boolean patchLoopIsLoadedThisLevel(ClassNode cn, String methodName, String desc, int posLocal) {
        MethodNode mn = findMethod(cn, methodName, desc);
        if (mn == null) throw new IllegalStateException("Missing " + cn.name + "#" + methodName + desc);
        if (hasMethodCallName(mn, "isLoaded")) return false;
        VarInsnNode store = findBlockPosLoopStore(mn, posLocal);
        if (store == null) throw new IllegalStateException("Missing BlockPos ASTORE " + posLocal + " in " + cn.name + "#" + methodName);
        LabelNode header = findIteratorLoopHeader(store);
        if (header == null) throw new IllegalStateException("Missing loop header in " + cn.name + "#" + methodName);

        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(ALOAD, 0));
        guard.add(new MethodInsnNode(INVOKEVIRTUAL, cn.name, "level", "()Lnet/minecraft/world/level/Level;", false));
        guard.add(new VarInsnNode(ALOAD, posLocal));
        guard.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/level/Level", "isLoaded", "(Lnet/minecraft/core/BlockPos;)Z", false));
        guard.add(new JumpInsnNode(IFEQ, header));
        mn.instructions.insert(store, guard);
        return true;
    }

    // Generic betweenClosed isLoaded guard using this.<field>.level() (zero new frames!)
    static boolean patchLoopIsLoadedViaFieldLevel(ClassNode cn, String methodName, String desc,
                                                  String fieldName, String fieldDesc, String fieldOwner, int posLocal) {
        MethodNode mn = findMethod(cn, methodName, desc);
        if (mn == null) throw new IllegalStateException("Missing " + cn.name + "#" + methodName + desc);
        if (hasMethodCallName(mn, "isLoaded")) return false;
        VarInsnNode store = findBlockPosLoopStore(mn, posLocal);
        if (store == null) throw new IllegalStateException("Missing BlockPos ASTORE " + posLocal + " in " + cn.name + "#" + methodName);
        LabelNode header = findIteratorLoopHeader(store);
        if (header == null) throw new IllegalStateException("Missing loop header in " + cn.name + "#" + methodName);

        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(ALOAD, 0));
        guard.add(new FieldInsnNode(GETFIELD, cn.name, fieldName, fieldDesc));
        guard.add(new MethodInsnNode(INVOKEVIRTUAL, fieldOwner, "level", "()Lnet/minecraft/world/level/Level;", false));
        guard.add(new VarInsnNode(ALOAD, posLocal));
        guard.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/level/Level", "isLoaded", "(Lnet/minecraft/core/BlockPos;)Z", false));
        guard.add(new JumpInsnNode(IFEQ, header));
        mn.instructions.insert(store, guard);
        return true;
    }

    // -------------------------------------------------------------------------
    // TwilightForest: ClientGameEvents.clientTick (aurora stream + 3x3 chunk beanstalk scan)
    // -------------------------------------------------------------------------
    static boolean patchTfClientGameEvents(ClassNode cn) {
        if (hasField(cn, "oalgo$s50ClientTickOpt")) return false;
        MethodNode mn = findMethod(cn, "clientTick", "(Lnet/neoforged/neoforge/client/event/ClientTickEvent$Post;)V");
        if (mn == null) throw new IllegalStateException("Missing ClientGameEvents.clientTick");

        // Part A: Replace List.stream() .. Stream.anyMatch() for aurora biomes
        boolean patchedAurora = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode am && "java/util/stream/Stream".equals(am.owner) && "anyMatch".equals(am.name)) {
                AbstractInsnNode indy = prevReal(am);
                AbstractInsnNode aload4 = prevReal(indy);
                AbstractInsnNode aload0 = prevReal(aload4);
                AbstractInsnNode stream = prevReal(aload0);
                if (stream instanceof MethodInsnNode sm && "java/util/List".equals(sm.owner) && "stream".equals(sm.name)) {
                    InsnList repl = new InsnList();
                    repl.add(new VarInsnNode(ALOAD, 0));
                    repl.add(new VarInsnNode(ALOAD, 4));
                    repl.add(new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$anyAuroraMatch",
                            "(Ljava/util/List;L" + cn.name + ";Lnet/minecraft/core/Holder;)Z", false));
                    mn.instructions.insertBefore(stream, repl);
                    removeRange(mn.instructions, stream, am);
                    patchedAurora = true;
                    break;
                }
            }
        }
        if (!patchedAurora) throw new IllegalStateException("Could not locate aurora Stream.anyMatch in ClientGameEvents.clientTick");

        // Part B: Replace HashSet + 9x ChunkPos + 9x Stream.filter().toList() beanstalk scan
        AbstractInsnNode newHashSet = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == NEW && "java/util/HashSet".equals(ti.desc)) {
                newHashSet = ti;
                break;
            }
        }
        if (newHashSet == null) throw new IllegalStateException("Could not locate new HashSet in ClientGameEvents.clientTick");

        // Find trailing RETURN and its preceding LabelNode / FrameNode
        AbstractInsnNode lastRet = mn.instructions.getLast();
        while (lastRet != null && lastRet.getOpcode() != RETURN) {
            lastRet = lastRet.getPrevious();
        }
        if (lastRet == null) throw new IllegalStateException("Missing trailing RETURN in ClientGameEvents.clientTick");

        LabelNode retLabel = null;
        FrameNode retFrame = null;
        for (AbstractInsnNode p = lastRet.getPrevious(); p != null && p.getOpcode() == -1; p = p.getPrevious()) {
            if (p instanceof FrameNode fn && retFrame == null) retFrame = fn;
            if (p instanceof LabelNode ln && retLabel == null) retLabel = ln;
        }
        if (retLabel == null || retFrame == null) {
            throw new IllegalStateException("Missing trailing return label/frame in ClientGameEvents.clientTick");
        }

        AbstractInsnNode removeEnd = retLabel.getPrevious();
        while (removeEnd != null && removeEnd instanceof LineNumberNode) {
            removeEnd = removeEnd.getPrevious();
        }
        if (removeEnd == null) throw new IllegalStateException("Missing end of beanstalk block");

        InsnList callShake = new InsnList();
        callShake.add(new VarInsnNode(ALOAD, 0));
        callShake.add(new VarInsnNode(ALOAD, 2));
        callShake.add(new MethodInsnNode(INVOKESPECIAL, cn.name, "oalgo$tickBeanstalkShake", "(Lnet/minecraft/client/Minecraft;)V", false));
        mn.instructions.insertBefore(newHashSet, callShake);
        removeRange(mn.instructions, newHashSet, removeEnd);

        // Update trailing return frame from F_CHOP(1) to exact F_FULL([this, event, mc])
        mn.instructions.set(retFrame, new FrameNode(F_FULL, 3, new Object[]{
                cn.name,
                "net/neoforged/neoforge/client/event/ClientTickEvent$Post",
                "net/minecraft/client/Minecraft"
        }, 0, new Object[]{}));
        mn.localVariables = null;

        // Add helper 1: oalgo$anyAuroraMatch(List, ClientGameEvents, Holder)Z
        MethodNode h1 = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                "oalgo$anyAuroraMatch",
                "(Ljava/util/List;L" + cn.name + ";Lnet/minecraft/core/Holder;)Z", null, null);
        InsnList il1 = h1.instructions;
        LabelNode l1Loop = new LabelNode();
        LabelNode l1Next = new LabelNode();
        LabelNode l1False = new LabelNode();
        il1.add(new InsnNode(ICONST_0));
        il1.add(new VarInsnNode(ISTORE, 3));
        il1.add(new VarInsnNode(ALOAD, 0));
        il1.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il1.add(new VarInsnNode(ISTORE, 4));
        il1.add(l1Loop);
        il1.add(new FrameNode(F_FULL, 5, new Object[]{
                "java/util/List", cn.name, "net/minecraft/core/Holder", INTEGER, INTEGER
        }, 0, new Object[]{}));
        il1.add(new VarInsnNode(ILOAD, 3));
        il1.add(new VarInsnNode(ILOAD, 4));
        il1.add(new JumpInsnNode(IF_ICMPGE, l1False));
        il1.add(new VarInsnNode(ALOAD, 1));
        il1.add(new VarInsnNode(ALOAD, 2));
        il1.add(new VarInsnNode(ALOAD, 0));
        il1.add(new VarInsnNode(ILOAD, 3));
        il1.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il1.add(new TypeInsnNode(CHECKCAST, "net/minecraft/core/Holder"));
        il1.add(new MethodInsnNode(INVOKESPECIAL, cn.name, "lambda$clientTick$0",
                "(Lnet/minecraft/core/Holder;Lnet/minecraft/core/Holder;)Z", false));
        il1.add(new JumpInsnNode(IFEQ, l1Next));
        il1.add(new InsnNode(ICONST_1));
        il1.add(new InsnNode(IRETURN));
        il1.add(l1Next);
        il1.add(new FrameNode(F_FULL, 5, new Object[]{
                "java/util/List", cn.name, "net/minecraft/core/Holder", INTEGER, INTEGER
        }, 0, new Object[]{}));
        il1.add(new IincInsnNode(3, 1));
        il1.add(new JumpInsnNode(GOTO, l1Loop));
        il1.add(l1False);
        il1.add(new FrameNode(F_FULL, 5, new Object[]{
                "java/util/List", cn.name, "net/minecraft/core/Holder", INTEGER, INTEGER
        }, 0, new Object[]{}));
        il1.add(new InsnNode(ICONST_0));
        il1.add(new InsnNode(IRETURN));
        cn.methods.add(h1);

        // Add helper 2: private void oalgo$tickBeanstalkShake(Minecraft mc)
        // Locals:
        // 0=this, 1=mc, 2=level(ClientLevel), 3=player(LocalPlayer),
        // 4=dx, 5=prevCx, 6=cx, 7=dz, 8=prevCz, 9=cz, 10=chunk(ChunkAccess),
        // 11=iter(Iterator), 12=be(BlockEntity)
        MethodNode h2 = new MethodNode(ACC_PRIVATE | ACC_SYNTHETIC,
                "oalgo$tickBeanstalkShake", "(Lnet/minecraft/client/Minecraft;)V", null, null);
        InsnList il2 = h2.instructions;
        LabelNode lDxLoop = new LabelNode();
        LabelNode lDxNext = new LabelNode();
        LabelNode lDxDone = new LabelNode();
        LabelNode lDzLoop = new LabelNode();
        LabelNode lDzNext = new LabelNode();
        LabelNode lDzDone = new LabelNode();
        LabelNode lBeLoop = new LabelNode();
        LabelNode lBeNext = new LabelNode();
        LabelNode lNoShake = new LabelNode();

        il2.add(new VarInsnNode(ALOAD, 1));
        il2.add(new FieldInsnNode(GETFIELD, "net/minecraft/client/Minecraft", "level", "Lnet/minecraft/client/multiplayer/ClientLevel;"));
        il2.add(new VarInsnNode(ASTORE, 2));
        il2.add(new VarInsnNode(ALOAD, 1));
        il2.add(new FieldInsnNode(GETFIELD, "net/minecraft/client/Minecraft", "player", "Lnet/minecraft/client/player/LocalPlayer;"));
        il2.add(new VarInsnNode(ASTORE, 3));

        il2.add(new LdcInsnNode(Integer.MIN_VALUE));
        il2.add(new VarInsnNode(ISTORE, 5)); // prevCx = MIN_VALUE
        il2.add(new IntInsnNode(BIPUSH, -16));
        il2.add(new VarInsnNode(ISTORE, 4)); // dx = -16

        il2.add(lDxLoop);
        il2.add(new FrameNode(F_FULL, 6, new Object[]{
                cn.name, "net/minecraft/client/Minecraft",
                "net/minecraft/client/multiplayer/ClientLevel",
                "net/minecraft/client/player/LocalPlayer",
                INTEGER, INTEGER
        }, 0, new Object[]{}));
        il2.add(new VarInsnNode(ILOAD, 4));
        il2.add(new IntInsnNode(BIPUSH, 16));
        il2.add(new JumpInsnNode(IF_ICMPGT, lDxDone));

        // cx = ((int)(player.getX() + dx)) >> 4
        il2.add(new VarInsnNode(ALOAD, 3));
        il2.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/client/player/LocalPlayer", "getX", "()D", false));
        il2.add(new VarInsnNode(ILOAD, 4));
        il2.add(new InsnNode(I2D));
        il2.add(new InsnNode(DADD));
        il2.add(new InsnNode(D2I));
        il2.add(new InsnNode(ICONST_4));
        il2.add(new InsnNode(ISHR));
        il2.add(new VarInsnNode(ISTORE, 6));
        il2.add(new VarInsnNode(ILOAD, 6));
        il2.add(new VarInsnNode(ILOAD, 5));
        il2.add(new JumpInsnNode(IF_ICMPEQ, lDxNext));
        il2.add(new VarInsnNode(ILOAD, 6));
        il2.add(new VarInsnNode(ISTORE, 5));

        il2.add(new LdcInsnNode(Integer.MIN_VALUE));
        il2.add(new VarInsnNode(ISTORE, 8)); // prevCz = MIN_VALUE
        il2.add(new IntInsnNode(BIPUSH, -16));
        il2.add(new VarInsnNode(ISTORE, 7)); // dz = -16

        il2.add(lDzLoop);
        il2.add(new FrameNode(F_FULL, 9, new Object[]{
                cn.name, "net/minecraft/client/Minecraft",
                "net/minecraft/client/multiplayer/ClientLevel",
                "net/minecraft/client/player/LocalPlayer",
                INTEGER, INTEGER, INTEGER, INTEGER, INTEGER
        }, 0, new Object[]{}));
        il2.add(new VarInsnNode(ILOAD, 7));
        il2.add(new IntInsnNode(BIPUSH, 16));
        il2.add(new JumpInsnNode(IF_ICMPGT, lDxNext));

        // cz = ((int)(player.getZ() + dz)) >> 4
        il2.add(new VarInsnNode(ALOAD, 3));
        il2.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/client/player/LocalPlayer", "getZ", "()D", false));
        il2.add(new VarInsnNode(ILOAD, 7));
        il2.add(new InsnNode(I2D));
        il2.add(new InsnNode(DADD));
        il2.add(new InsnNode(D2I));
        il2.add(new InsnNode(ICONST_4));
        il2.add(new InsnNode(ISHR));
        il2.add(new VarInsnNode(ISTORE, 9));
        il2.add(new VarInsnNode(ILOAD, 9));
        il2.add(new VarInsnNode(ILOAD, 8));
        il2.add(new JumpInsnNode(IF_ICMPEQ, lDzNext));
        il2.add(new VarInsnNode(ILOAD, 9));
        il2.add(new VarInsnNode(ISTORE, 8));

        // ChunkAccess ca = level.getChunk(cx, cz, ChunkStatus.FULL, false);
        il2.add(new VarInsnNode(ALOAD, 2));
        il2.add(new VarInsnNode(ILOAD, 6));
        il2.add(new VarInsnNode(ILOAD, 9));
        il2.add(new FieldInsnNode(GETSTATIC, "net/minecraft/world/level/chunk/status/ChunkStatus", "FULL", "Lnet/minecraft/world/level/chunk/status/ChunkStatus;"));
        il2.add(new InsnNode(ICONST_0));
        il2.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/client/multiplayer/ClientLevel", "getChunk",
                "(IILnet/minecraft/world/level/chunk/status/ChunkStatus;Z)Lnet/minecraft/world/level/chunk/ChunkAccess;", false));
        il2.add(new VarInsnNode(ASTORE, 10));
        il2.add(new VarInsnNode(ALOAD, 10));
        il2.add(new TypeInsnNode(INSTANCEOF, "net/minecraft/world/level/chunk/LevelChunk"));
        il2.add(new JumpInsnNode(IFEQ, lDzNext));

        // Map bes = ((LevelChunk) ca).getBlockEntities(); if (bes.isEmpty()) continue;
        il2.add(new VarInsnNode(ALOAD, 10));
        il2.add(new TypeInsnNode(CHECKCAST, "net/minecraft/world/level/chunk/LevelChunk"));
        il2.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/level/chunk/LevelChunk", "getBlockEntities", "()Ljava/util/Map;", false));
        il2.add(new InsnNode(DUP));
        il2.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
        il2.add(new JumpInsnNode(IFEQ, lNoShake));
        il2.add(new InsnNode(POP));
        il2.add(new JumpInsnNode(GOTO, lDzNext));

        il2.add(lNoShake);
        il2.add(new FrameNode(F_FULL, 11, new Object[]{
                cn.name, "net/minecraft/client/Minecraft",
                "net/minecraft/client/multiplayer/ClientLevel",
                "net/minecraft/client/player/LocalPlayer",
                INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER,
                "net/minecraft/world/level/chunk/ChunkAccess"
        }, 1, new Object[]{"java/util/Map"}));
        il2.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "values", "()Ljava/util/Collection;", true));
        il2.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
        il2.add(new VarInsnNode(ASTORE, 11));

        il2.add(lBeLoop);
        il2.add(new FrameNode(F_FULL, 12, new Object[]{
                cn.name, "net/minecraft/client/Minecraft",
                "net/minecraft/client/multiplayer/ClientLevel",
                "net/minecraft/client/player/LocalPlayer",
                INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER,
                "net/minecraft/world/level/chunk/ChunkAccess",
                "java/util/Iterator"
        }, 0, new Object[]{}));
        il2.add(new VarInsnNode(ALOAD, 11));
        il2.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il2.add(new JumpInsnNode(IFEQ, lDzNext));
        il2.add(new VarInsnNode(ALOAD, 11));
        il2.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il2.add(new TypeInsnNode(CHECKCAST, "net/minecraft/world/level/block/entity/BlockEntity"));
        il2.add(new VarInsnNode(ASTORE, 12));
        il2.add(new VarInsnNode(ALOAD, 12));
        il2.add(new MethodInsnNode(INVOKESTATIC, cn.name, "lambda$clientTick$1", "(Lnet/minecraft/world/level/block/entity/BlockEntity;)Z", false));
        il2.add(new JumpInsnNode(IFEQ, lBeNext));

        // First matching rumbling beanstalk in this chunk!
        // this.shakeIntensity = (float)(1.0D - player.distanceToSqr(Vec3.atCenterOf(be.getBlockPos())) / 256.0D);
        il2.add(new VarInsnNode(ALOAD, 0));
        il2.add(new InsnNode(DCONST_1));
        il2.add(new VarInsnNode(ALOAD, 3));
        il2.add(new VarInsnNode(ALOAD, 12));
        il2.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/level/block/entity/BlockEntity", "getBlockPos", "()Lnet/minecraft/core/BlockPos;", false));
        il2.add(new MethodInsnNode(INVOKESTATIC, "net/minecraft/world/phys/Vec3", "atCenterOf", "(Lnet/minecraft/core/Vec3i;)Lnet/minecraft/world/phys/Vec3;", false));
        il2.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/client/player/LocalPlayer", "distanceToSqr", "(Lnet/minecraft/world/phys/Vec3;)D", false));
        il2.add(new LdcInsnNode(256.0D));
        il2.add(new InsnNode(DDIV));
        il2.add(new InsnNode(DSUB));
        il2.add(new InsnNode(D2F));
        il2.add(new FieldInsnNode(PUTFIELD, cn.name, "shakeIntensity", "F"));

        il2.add(new VarInsnNode(ALOAD, 0));
        il2.add(new FieldInsnNode(GETFIELD, cn.name, "shakeIntensity", "F"));
        il2.add(new InsnNode(FCONST_0));
        il2.add(new InsnNode(FCMPL));
        il2.add(new JumpInsnNode(IFLE, lDzNext));

        // player.snapTo(x, y, z, yRot + (rand - 0.5f) * shake, xRot + (rand * 2.5f - 1.25f) * shake);
        il2.add(new VarInsnNode(ALOAD, 3));
        il2.add(new VarInsnNode(ALOAD, 3));
        il2.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player", "getX", "()D", false));
        il2.add(new VarInsnNode(ALOAD, 3));
        il2.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player", "getY", "()D", false));
        il2.add(new VarInsnNode(ALOAD, 3));
        il2.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player", "getZ", "()D", false));
        il2.add(new VarInsnNode(ALOAD, 3));
        il2.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player", "getYRot", "()F", false));
        il2.add(new VarInsnNode(ALOAD, 3));
        il2.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player", "getRandom", "()Lnet/minecraft/util/RandomSource;", false));
        il2.add(new MethodInsnNode(INVOKEINTERFACE, "net/minecraft/util/RandomSource", "nextFloat", "()F", true));
        il2.add(new LdcInsnNode(0.5F));
        il2.add(new InsnNode(FSUB));
        il2.add(new VarInsnNode(ALOAD, 0));
        il2.add(new FieldInsnNode(GETFIELD, cn.name, "shakeIntensity", "F"));
        il2.add(new InsnNode(FMUL));
        il2.add(new InsnNode(FADD));
        il2.add(new VarInsnNode(ALOAD, 3));
        il2.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player", "getXRot", "()F", false));
        il2.add(new VarInsnNode(ALOAD, 3));
        il2.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player", "getRandom", "()Lnet/minecraft/util/RandomSource;", false));
        il2.add(new MethodInsnNode(INVOKEINTERFACE, "net/minecraft/util/RandomSource", "nextFloat", "()F", true));
        il2.add(new LdcInsnNode(2.5F));
        il2.add(new InsnNode(FMUL));
        il2.add(new LdcInsnNode(1.25F));
        il2.add(new InsnNode(FSUB));
        il2.add(new VarInsnNode(ALOAD, 0));
        il2.add(new FieldInsnNode(GETFIELD, cn.name, "shakeIntensity", "F"));
        il2.add(new InsnNode(FMUL));
        il2.add(new InsnNode(FADD));
        il2.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player", "snapTo", "(DDDFF)V", false));
        il2.add(new VarInsnNode(ALOAD, 0));
        il2.add(new InsnNode(FCONST_0));
        il2.add(new FieldInsnNode(PUTFIELD, cn.name, "shakeIntensity", "F"));
        il2.add(new InsnNode(RETURN));

        il2.add(lBeNext);
        il2.add(new FrameNode(F_FULL, 12, new Object[]{
                cn.name, "net/minecraft/client/Minecraft",
                "net/minecraft/client/multiplayer/ClientLevel",
                "net/minecraft/client/player/LocalPlayer",
                INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER,
                "net/minecraft/world/level/chunk/ChunkAccess",
                "java/util/Iterator"
        }, 0, new Object[]{}));
        il2.add(new JumpInsnNode(GOTO, lBeLoop));

        il2.add(lDzNext);
        il2.add(new FrameNode(F_FULL, 9, new Object[]{
                cn.name, "net/minecraft/client/Minecraft",
                "net/minecraft/client/multiplayer/ClientLevel",
                "net/minecraft/client/player/LocalPlayer",
                INTEGER, INTEGER, INTEGER, INTEGER, INTEGER
        }, 0, new Object[]{}));
        il2.add(new IincInsnNode(7, 16));
        il2.add(new JumpInsnNode(GOTO, lDzLoop));

        il2.add(lDxNext);
        il2.add(new FrameNode(F_FULL, 6, new Object[]{
                cn.name, "net/minecraft/client/Minecraft",
                "net/minecraft/client/multiplayer/ClientLevel",
                "net/minecraft/client/player/LocalPlayer",
                INTEGER, INTEGER
        }, 0, new Object[]{}));
        il2.add(new IincInsnNode(4, 16));
        il2.add(new JumpInsnNode(GOTO, lDxLoop));

        il2.add(lDxDone);
        il2.add(new FrameNode(F_FULL, 6, new Object[]{
                cn.name, "net/minecraft/client/Minecraft",
                "net/minecraft/client/multiplayer/ClientLevel",
                "net/minecraft/client/player/LocalPlayer",
                INTEGER, INTEGER
        }, 0, new Object[]{}));
        il2.add(new InsnNode(RETURN));
        cn.methods.add(h2);

        addMarker(cn, "oalgo$s50ClientTickOpt");
        return true;
    }

    // -------------------------------------------------------------------------
    // TwilightForest: LichAbsorbMinionsGoal.tick Stream.filter().toList() -> loop
    // -------------------------------------------------------------------------
    static boolean patchTfLichAbsorbMinions(ClassNode cn) {
        if (hasField(cn, "oalgo$s50AbsorbOpt")) return false;
        MethodNode mn = findMethod(cn, "tick", "()V");
        if (mn == null) throw new IllegalStateException("Missing LichAbsorbMinionsGoal.tick");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode tl && "java/util/stream/Stream".equals(tl.owner) && "toList".equals(tl.name)) {
                AbstractInsnNode filt = prevReal(tl);
                AbstractInsnNode indy = prevReal(filt);
                AbstractInsnNode aload0 = prevReal(indy);
                AbstractInsnNode stream = prevReal(aload0);
                if (stream instanceof MethodInsnNode sm && "java/util/List".equals(sm.owner) && "stream".equals(sm.name)) {
                    InsnList repl = new InsnList();
                    repl.add(new VarInsnNode(ALOAD, 0));
                    repl.add(new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$firstOwnedMinionList",
                            "(Ljava/util/List;L" + cn.name + ";)Ljava/util/List;", false));
                    mn.instructions.insertBefore(stream, repl);
                    removeRange(mn.instructions, stream, tl);

                    MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                            "oalgo$firstOwnedMinionList",
                            "(Ljava/util/List;L" + cn.name + ";)Ljava/util/List;", null, null);
                    InsnList hi = h.instructions;
                    LabelNode lLoop = new LabelNode();
                    LabelNode lNext = new LabelNode();
                    LabelNode lEmpty = new LabelNode();
                    hi.add(new InsnNode(ICONST_0));
                    hi.add(new VarInsnNode(ISTORE, 2));
                    hi.add(new VarInsnNode(ALOAD, 0));
                    hi.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
                    hi.add(new VarInsnNode(ISTORE, 3));
                    hi.add(lLoop);
                    hi.add(new FrameNode(F_FULL, 4, new Object[]{"java/util/List", cn.name, INTEGER, INTEGER}, 0, new Object[]{}));
                    hi.add(new VarInsnNode(ILOAD, 2));
                    hi.add(new VarInsnNode(ILOAD, 3));
                    hi.add(new JumpInsnNode(IF_ICMPGE, lEmpty));
                    hi.add(new VarInsnNode(ALOAD, 0));
                    hi.add(new VarInsnNode(ILOAD, 2));
                    hi.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
                    hi.add(new TypeInsnNode(CHECKCAST, "twilightforest/entity/monster/LichMinion"));
                    hi.add(new VarInsnNode(ASTORE, 4));
                    hi.add(new VarInsnNode(ALOAD, 1));
                    hi.add(new VarInsnNode(ALOAD, 4));
                    hi.add(new MethodInsnNode(INVOKESPECIAL, cn.name, "lambda$tick$0", "(Ltwilightforest/entity/monster/LichMinion;)Z", false));
                    hi.add(new JumpInsnNode(IFEQ, lNext));
                    hi.add(new VarInsnNode(ALOAD, 4));
                    hi.add(new MethodInsnNode(INVOKESTATIC, "java/util/List", "of", "(Ljava/lang/Object;)Ljava/util/List;", true));
                    hi.add(new InsnNode(ARETURN));
                    hi.add(lNext);
                    hi.add(new FrameNode(F_FULL, 4, new Object[]{"java/util/List", cn.name, INTEGER, INTEGER}, 0, new Object[]{}));
                    hi.add(new IincInsnNode(2, 1));
                    hi.add(new JumpInsnNode(GOTO, lLoop));
                    hi.add(lEmpty);
                    hi.add(new FrameNode(F_FULL, 4, new Object[]{"java/util/List", cn.name, INTEGER, INTEGER}, 0, new Object[]{}));
                    hi.add(new MethodInsnNode(INVOKESTATIC, "java/util/Collections", "emptyList", "()Ljava/util/List;", false));
                    hi.add(new InsnNode(ARETURN));
                    cn.methods.add(h);
                    addMarker(cn, "oalgo$s50AbsorbOpt");
                    return true;
                }
            }
        }
        throw new IllegalStateException("Could not locate Stream.toList in LichAbsorbMinionsGoal.tick");
    }

    // -------------------------------------------------------------------------
    // TwilightForest: SeekerArrow.updateTarget Stream.filter(Monster).toList() -> lazy loop
    // -------------------------------------------------------------------------
    static boolean patchTfSeekerArrow(ClassNode cn) {
        if (hasField(cn, "oalgo$s50SeekerOpt")) return false;
        MethodNode mn = findMethod(cn, "updateTarget", "()V");
        if (mn == null) throw new IllegalStateException("Missing SeekerArrow.updateTarget");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode tl && "java/util/stream/Stream".equals(tl.owner) && "toList".equals(tl.name)) {
                AbstractInsnNode filt = prevReal(tl);
                AbstractInsnNode indy = prevReal(filt);
                AbstractInsnNode stream = prevReal(indy);
                if (stream instanceof MethodInsnNode sm && "java/util/List".equals(sm.owner) && "stream".equals(sm.name)) {
                    mn.instructions.insertBefore(stream, new MethodInsnNode(INVOKESTATIC, cn.name,
                            "oalgo$filterMonsters", "(Ljava/util/List;)Ljava/util/List;", false));
                    removeRange(mn.instructions, stream, tl);

                    MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                            "oalgo$filterMonsters", "(Ljava/util/List;)Ljava/util/List;", null, null);
                    InsnList hi = h.instructions;
                    LabelNode lLoop = new LabelNode();
                    LabelNode lHasList = new LabelNode();
                    LabelNode lNext = new LabelNode();
                    LabelNode lDone = new LabelNode();
                    LabelNode lNonNull = new LabelNode();
                    hi.add(new InsnNode(ACONST_NULL));
                    hi.add(new VarInsnNode(ASTORE, 1));
                    hi.add(new InsnNode(ICONST_0));
                    hi.add(new VarInsnNode(ISTORE, 2));
                    hi.add(new VarInsnNode(ALOAD, 0));
                    hi.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
                    hi.add(new VarInsnNode(ISTORE, 3));
                    hi.add(lLoop);
                    hi.add(new FrameNode(F_FULL, 4, new Object[]{"java/util/List", "java/util/ArrayList", INTEGER, INTEGER}, 0, new Object[]{}));
                    hi.add(new VarInsnNode(ILOAD, 2));
                    hi.add(new VarInsnNode(ILOAD, 3));
                    hi.add(new JumpInsnNode(IF_ICMPGE, lDone));
                    hi.add(new VarInsnNode(ALOAD, 0));
                    hi.add(new VarInsnNode(ILOAD, 2));
                    hi.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
                    hi.add(new VarInsnNode(ASTORE, 4));
                    hi.add(new VarInsnNode(ALOAD, 4));
                    hi.add(new TypeInsnNode(INSTANCEOF, "net/minecraft/world/entity/monster/Monster"));
                    hi.add(new JumpInsnNode(IFEQ, lNext));
                    hi.add(new VarInsnNode(ALOAD, 1));
                    hi.add(new JumpInsnNode(IFNONNULL, lHasList));
                    hi.add(new TypeInsnNode(NEW, "java/util/ArrayList"));
                    hi.add(new InsnNode(DUP));
                    hi.add(new InsnNode(ICONST_4));
                    hi.add(new MethodInsnNode(INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
                    hi.add(new VarInsnNode(ASTORE, 1));
                    hi.add(lHasList);
                    hi.add(new FrameNode(F_FULL, 5, new Object[]{"java/util/List", "java/util/ArrayList", INTEGER, INTEGER, "java/lang/Object"}, 0, new Object[]{}));
                    hi.add(new VarInsnNode(ALOAD, 1));
                    hi.add(new VarInsnNode(ALOAD, 4));
                    hi.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
                    hi.add(new InsnNode(POP));
                    hi.add(lNext);
                    hi.add(new FrameNode(F_FULL, 4, new Object[]{"java/util/List", "java/util/ArrayList", INTEGER, INTEGER}, 0, new Object[]{}));
                    hi.add(new IincInsnNode(2, 1));
                    hi.add(new JumpInsnNode(GOTO, lLoop));
                    hi.add(lDone);
                    hi.add(new FrameNode(F_FULL, 4, new Object[]{"java/util/List", "java/util/ArrayList", INTEGER, INTEGER}, 0, new Object[]{}));
                    hi.add(new VarInsnNode(ALOAD, 1));
                    hi.add(new JumpInsnNode(IFNONNULL, lNonNull));
                    hi.add(new MethodInsnNode(INVOKESTATIC, "java/util/Collections", "emptyList", "()Ljava/util/List;", false));
                    hi.add(new InsnNode(ARETURN));
                    hi.add(lNonNull);
                    hi.add(new FrameNode(F_FULL, 4, new Object[]{"java/util/List", "java/util/ArrayList", INTEGER, INTEGER}, 0, new Object[]{}));
                    hi.add(new VarInsnNode(ALOAD, 1));
                    hi.add(new InsnNode(ARETURN));
                    cn.methods.add(h);
                    addMarker(cn, "oalgo$s50SeekerOpt");
                    return true;
                }
            }
        }
        throw new IllegalStateException("Could not locate Stream.toList in SeekerArrow.updateTarget");
    }

    // -------------------------------------------------------------------------
    // TwilightForest: HollowTreeStructure.checkSaplingClearance isLoaded guard
    // -------------------------------------------------------------------------
    static boolean patchTfHollowTreeClearance(ClassNode cn) {
        if (findMethod(cn, "oalgo$isLoadedAndReplaceable", "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/core/BlockPos;)Z") != null) {
            return false;
        }
        MethodNode mn = findMethod(cn, "checkSaplingClearance", "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/core/BlockPos;)Z");
        if (mn == null) throw new IllegalStateException("Missing HollowTreeStructure.checkSaplingClearance");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode gbs && "net/minecraft/server/level/ServerLevel".equals(gbs.owner)
                    && "getBlockState".equals(gbs.name)) {
                AbstractInsnNode nxt = nextReal(gbs);
                if (nxt instanceof MethodInsnNode tr && "twilightforest/util/features/FeatureLogic".equals(tr.owner)
                        && "treesReplaceable".equals(tr.name)) {
                    mn.instructions.insertBefore(gbs, new MethodInsnNode(INVOKESTATIC, cn.name,
                            "oalgo$isLoadedAndReplaceable",
                            "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/core/BlockPos;)Z", false));
                    removeRange(mn.instructions, gbs, tr);

                    MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                            "oalgo$isLoadedAndReplaceable",
                            "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/core/BlockPos;)Z", null, null);
                    InsnList hi = h.instructions;
                    LabelNode lUnloaded = new LabelNode();
                    hi.add(new VarInsnNode(ALOAD, 0));
                    hi.add(new VarInsnNode(ALOAD, 1));
                    hi.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "isLoaded", "(Lnet/minecraft/core/BlockPos;)Z", false));
                    hi.add(new JumpInsnNode(IFEQ, lUnloaded));
                    hi.add(new VarInsnNode(ALOAD, 0));
                    hi.add(new VarInsnNode(ALOAD, 1));
                    hi.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel", "getBlockState",
                            "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;", false));
                    hi.add(new MethodInsnNode(INVOKESTATIC, "twilightforest/util/features/FeatureLogic", "treesReplaceable",
                            "(Lnet/minecraft/world/level/block/state/BlockState;)Z", false));
                    hi.add(new InsnNode(IRETURN));
                    hi.add(lUnloaded);
                    hi.add(new FrameNode(F_FULL, 2, new Object[]{"net/minecraft/server/level/ServerLevel", "net/minecraft/core/BlockPos"}, 0, new Object[]{}));
                    hi.add(new InsnNode(ICONST_0));
                    hi.add(new InsnNode(IRETURN));
                    cn.methods.add(h);
                    return true;
                }
            }
        }
        throw new IllegalStateException("Could not locate getBlockState+treesReplaceable in HollowTreeStructure.checkSaplingClearance");
    }

    // -------------------------------------------------------------------------
    // The Undergarden: UGClientRegistrationEvents null AttributeInstance guard
    // -------------------------------------------------------------------------
    static boolean patchUgChillyRenderAttrGuard(ClassNode cn) {
        if (findMethod(cn, "oalgo$hasModifierSafe",
                "(Lnet/minecraft/world/entity/ai/attributes/AttributeInstance;Lnet/minecraft/resources/Identifier;)Z") != null) {
            return false;
        }
        MethodNode mn = findMethod(cn, "lambda$registerCustomRenderData$1",
                "(Lnet/minecraft/world/entity/LivingEntity;Lnet/minecraft/client/renderer/entity/state/LivingEntityRenderState;)V");
        if (mn == null) throw new IllegalStateException("Missing UGClientRegistrationEvents.lambda$registerCustomRenderData$1");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode hm && "net/minecraft/world/entity/ai/attributes/AttributeInstance".equals(hm.owner)
                    && "hasModifier".equals(hm.name) && "(Lnet/minecraft/resources/Identifier;)Z".equals(hm.desc)) {
                mn.instructions.set(hm, new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$hasModifierSafe",
                        "(Lnet/minecraft/world/entity/ai/attributes/AttributeInstance;Lnet/minecraft/resources/Identifier;)Z", false));

                MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                        "oalgo$hasModifierSafe",
                        "(Lnet/minecraft/world/entity/ai/attributes/AttributeInstance;Lnet/minecraft/resources/Identifier;)Z", null, null);
                LabelNode lNull = new LabelNode();
                h.instructions.add(new VarInsnNode(ALOAD, 0));
                h.instructions.add(new JumpInsnNode(IFNULL, lNull));
                h.instructions.add(new VarInsnNode(ALOAD, 0));
                h.instructions.add(new VarInsnNode(ALOAD, 1));
                h.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/entity/ai/attributes/AttributeInstance",
                        "hasModifier", "(Lnet/minecraft/resources/Identifier;)Z", false));
                h.instructions.add(new InsnNode(IRETURN));
                h.instructions.add(lNull);
                h.instructions.add(new FrameNode(F_FULL, 2, new Object[]{
                        "net/minecraft/world/entity/ai/attributes/AttributeInstance",
                        "net/minecraft/resources/Identifier"
                }, 0, new Object[]{}));
                h.instructions.add(new InsnNode(ICONST_0));
                h.instructions.add(new InsnNode(IRETURN));
                cn.methods.add(h);
                return true;
            }
        }
        throw new IllegalStateException("Could not locate AttributeInstance.hasModifier in UGClientRegistrationEvents");
    }

    // -------------------------------------------------------------------------
    // Deeper and Darker: AncientVaseBlock.getShape cached VoxelShape
    // -------------------------------------------------------------------------
    static boolean patchDdAncientVaseShape(ClassNode cn) {
        if (hasField(cn, "oalgo$cachedShape")) return false;
        MethodNode mn = findMethod(cn, "getShape",
                "(Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/world/level/BlockGetter;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/phys/shapes/CollisionContext;)Lnet/minecraft/world/phys/shapes/VoxelShape;");
        if (mn == null) throw new IllegalStateException("Missing AncientVaseBlock.getShape");

        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE | ACC_SYNTHETIC,
                "oalgo$cachedShape", "Lnet/minecraft/world/phys/shapes/VoxelShape;", null, null));

        InsnList il = new InsnList();
        LabelNode lRet = new LabelNode();
        il.add(new FieldInsnNode(GETSTATIC, cn.name, "oalgo$cachedShape", "Lnet/minecraft/world/phys/shapes/VoxelShape;"));
        il.add(new InsnNode(DUP));
        il.add(new JumpInsnNode(IFNONNULL, lRet));
        il.add(new InsnNode(POP));
        il.add(new FieldInsnNode(GETSTATIC, cn.name, "BASE", "Lnet/minecraft/world/phys/shapes/VoxelShape;"));
        il.add(new FieldInsnNode(GETSTATIC, cn.name, "OUTLINE", "Lnet/minecraft/world/phys/shapes/VoxelShape;"));
        il.add(new FieldInsnNode(GETSTATIC, "net/minecraft/world/phys/shapes/BooleanOp", "OR", "Lnet/minecraft/world/phys/shapes/BooleanOp;"));
        il.add(new MethodInsnNode(INVOKESTATIC, "net/minecraft/world/phys/shapes/Shapes", "join",
                "(Lnet/minecraft/world/phys/shapes/VoxelShape;Lnet/minecraft/world/phys/shapes/VoxelShape;Lnet/minecraft/world/phys/shapes/BooleanOp;)Lnet/minecraft/world/phys/shapes/VoxelShape;", false));
        il.add(new FieldInsnNode(GETSTATIC, cn.name, "RIM", "Lnet/minecraft/world/phys/shapes/VoxelShape;"));
        il.add(new FieldInsnNode(GETSTATIC, "net/minecraft/world/phys/shapes/BooleanOp", "OR", "Lnet/minecraft/world/phys/shapes/BooleanOp;"));
        il.add(new MethodInsnNode(INVOKESTATIC, "net/minecraft/world/phys/shapes/Shapes", "join",
                "(Lnet/minecraft/world/phys/shapes/VoxelShape;Lnet/minecraft/world/phys/shapes/VoxelShape;Lnet/minecraft/world/phys/shapes/BooleanOp;)Lnet/minecraft/world/phys/shapes/VoxelShape;", false));
        il.add(new InsnNode(DUP));
        il.add(new FieldInsnNode(PUTSTATIC, cn.name, "oalgo$cachedShape", "Lnet/minecraft/world/phys/shapes/VoxelShape;"));
        il.add(lRet);
        il.add(new FrameNode(F_SAME1, 0, null, 1, new Object[]{"net/minecraft/world/phys/shapes/VoxelShape"}));
        il.add(new InsnNode(ARETURN));

        mn.instructions = il;
        mn.tryCatchBlocks = new ArrayList<>();
        mn.localVariables = null;
        return true;
    }

    // -------------------------------------------------------------------------
    // Deeper and Darker: SculkSnapper.applyTamingSideEffects null attribute guard
    // -------------------------------------------------------------------------
    static boolean patchDdSculkSnapperAttrGuard(ClassNode cn) {
        if (findMethod(cn, "oalgo$setBaseValueSafe", "(Lnet/minecraft/world/entity/ai/attributes/AttributeInstance;D)V") != null) {
            return false;
        }
        MethodNode mn = findMethod(cn, "applyTamingSideEffects", "()V");
        if (mn == null) throw new IllegalStateException("Missing SculkSnapper.applyTamingSideEffects");
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode sbv && "net/minecraft/world/entity/ai/attributes/AttributeInstance".equals(sbv.owner)
                    && "setBaseValue".equals(sbv.name) && "(D)V".equals(sbv.desc)) {
                mn.instructions.set(sbv, new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$setBaseValueSafe",
                        "(Lnet/minecraft/world/entity/ai/attributes/AttributeInstance;D)V", false));

                MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                        "oalgo$setBaseValueSafe",
                        "(Lnet/minecraft/world/entity/ai/attributes/AttributeInstance;D)V", null, null);
                LabelNode lRet = new LabelNode();
                h.instructions.add(new VarInsnNode(ALOAD, 0));
                h.instructions.add(new JumpInsnNode(IFNULL, lRet));
                h.instructions.add(new VarInsnNode(ALOAD, 0));
                h.instructions.add(new VarInsnNode(DLOAD, 1));
                h.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/entity/ai/attributes/AttributeInstance",
                        "setBaseValue", "(D)V", false));
                h.instructions.add(lRet);
                h.instructions.add(new FrameNode(F_FULL, 2, new Object[]{
                        "net/minecraft/world/entity/ai/attributes/AttributeInstance", DOUBLE
                }, 0, new Object[]{}));
                h.instructions.add(new InsnNode(RETURN));
                cn.methods.add(h);
                return true;
            }
        }
        throw new IllegalStateException("Could not locate setBaseValue in SculkSnapper.applyTamingSideEffects");
    }

    // -------------------------------------------------------------------------
    // Eternal Starlight: MobInfoBookComponent ClientLevel leak fix
    // -------------------------------------------------------------------------
    static boolean patchEsMobInfoBookCache(ClassNode cn) {
        if (findMethod(cn, "oalgo$clearCache", "()V") != null) return false;
        MethodNode mn = findMethod(cn, "renderDelayed",
                "(Lcn/leolezury/eternalstarlight/common/client/book/component/MobInfoBookComponent$Config;Lcn/leolezury/eternalstarlight/common/client/book/BookContext;Lnet/minecraft/client/gui/GuiGraphicsExtractor;II)V");
        if (mn == null) throw new IllegalStateException("Missing MobInfoBookComponent.renderDelayed");

        boolean replaced = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "java/util/Map".equals(mi.owner)
                    && "computeIfAbsent".equals(mi.name)
                    && "(Ljava/lang/Object;Ljava/util/function/Function;)Ljava/lang/Object;".equals(mi.desc)) {
                mn.instructions.set(mi, new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$getCachedSample",
                        "(Ljava/util/Map;Ljava/lang/Object;Ljava/util/function/Function;)Ljava/lang/Object;", false));
                replaced = true;
                break;
            }
        }
        if (!replaced) throw new IllegalStateException("Missing Map.computeIfAbsent in MobInfoBookComponent.renderDelayed");

        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE | ACC_SYNTHETIC,
                "oalgo$cachedLevel", "Lnet/minecraft/client/multiplayer/ClientLevel;", null, null));

        // public static void oalgo$clearCache() { CACHED_ENTITY_SAMPLES.clear(); oalgo$cachedLevel = null; }
        MethodNode clr = new MethodNode(ACC_PUBLIC | ACC_STATIC | ACC_SYNTHETIC, "oalgo$clearCache", "()V", null, null);
        clr.instructions.add(new FieldInsnNode(GETSTATIC, cn.name, "CACHED_ENTITY_SAMPLES", "Ljava/util/Map;"));
        clr.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "clear", "()V", true));
        clr.instructions.add(new InsnNode(ACONST_NULL));
        clr.instructions.add(new FieldInsnNode(PUTSTATIC, cn.name, "oalgo$cachedLevel", "Lnet/minecraft/client/multiplayer/ClientLevel;"));
        clr.instructions.add(new InsnNode(RETURN));
        cn.methods.add(clr);

        // private static Object oalgo$getCachedSample(Map map, Object key, Function fn)
        MethodNode get = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                "oalgo$getCachedSample",
                "(Ljava/util/Map;Ljava/lang/Object;Ljava/util/function/Function;)Ljava/lang/Object;", null, null);
        LabelNode lSame = new LabelNode();
        get.instructions.add(new MethodInsnNode(INVOKESTATIC, "net/minecraft/client/Minecraft", "getInstance", "()Lnet/minecraft/client/Minecraft;", false));
        get.instructions.add(new FieldInsnNode(GETFIELD, "net/minecraft/client/Minecraft", "level", "Lnet/minecraft/client/multiplayer/ClientLevel;"));
        get.instructions.add(new VarInsnNode(ASTORE, 3));
        get.instructions.add(new VarInsnNode(ALOAD, 3));
        get.instructions.add(new FieldInsnNode(GETSTATIC, cn.name, "oalgo$cachedLevel", "Lnet/minecraft/client/multiplayer/ClientLevel;"));
        get.instructions.add(new JumpInsnNode(IF_ACMPEQ, lSame));
        get.instructions.add(new VarInsnNode(ALOAD, 0));
        get.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "clear", "()V", true));
        get.instructions.add(new VarInsnNode(ALOAD, 3));
        get.instructions.add(new FieldInsnNode(PUTSTATIC, cn.name, "oalgo$cachedLevel", "Lnet/minecraft/client/multiplayer/ClientLevel;"));
        get.instructions.add(lSame);
        get.instructions.add(new FrameNode(F_FULL, 4, new Object[]{
                "java/util/Map", "java/lang/Object", "java/util/function/Function",
                "net/minecraft/client/multiplayer/ClientLevel"
        }, 0, new Object[]{}));
        get.instructions.add(new VarInsnNode(ALOAD, 0));
        get.instructions.add(new VarInsnNode(ALOAD, 1));
        get.instructions.add(new VarInsnNode(ALOAD, 2));
        get.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "computeIfAbsent",
                "(Ljava/lang/Object;Ljava/util/function/Function;)Ljava/lang/Object;", true));
        get.instructions.add(new InsnNode(ARETURN));
        cn.methods.add(get);
        return true;
    }

    static boolean patchEsClientHandlerClearBook(ClassNode cn) {
        MethodNode mn = findMethod(cn, "clearWorldSpecificVars", "()V");
        if (mn == null) throw new IllegalStateException("Missing ESClientHandler.clearWorldSpecificVars");
        if (hasMethodCallName(mn, "oalgo$clearCache")) return false;
        mn.instructions.insert(new MethodInsnNode(INVOKESTATIC,
                "cn/leolezury/eternalstarlight/common/client/book/component/MobInfoBookComponent",
                "oalgo$clearCache", "()V", false));
        return true;
    }

    // -------------------------------------------------------------------------
    // Eternal Starlight: CaveMossFullBlock / ShadegrieveBlock updateShape
    // -------------------------------------------------------------------------
    static boolean patchEsMossUpdateShape(ClassNode cn, String dirMethod, String propField) {
        if (hasField(cn, "oalgo$s50MossOpt")) return false;
        String desc = "(Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/world/level/LevelReader;Lnet/minecraft/world/level/ScheduledTickAccess;Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/Direction;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/util/RandomSource;)Lnet/minecraft/world/level/block/state/BlockState;";
        MethodNode mn = findMethod(cn, "updateShape", desc);
        if (mn == null) throw new IllegalStateException("Missing updateShape in " + cn.name);

        // Locals: 0=this, 1=state, 2=level, 3=sched, 4=pos, 5=dir, 6=npos, 7=nstate, 8=rand, 9=adjPos, 10=adjState
        InsnList il = new InsnList();
        LabelNode lFalse = new LabelNode();
        LabelNode lSet = new LabelNode();

        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/core/BlockPos", dirMethod, "()Lnet/minecraft/core/BlockPos;", false));
        il.add(new VarInsnNode(ASTORE, 9));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new VarInsnNode(ALOAD, 9));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "net/minecraft/world/level/LevelReader", "getBlockState",
                "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;", true));
        il.add(new VarInsnNode(ASTORE, 10));

        // if (adjState.is(this)) -> false
        il.add(new VarInsnNode(ALOAD, 10));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState", "is", "(Ljava/lang/Object;)Z", false));
        il.add(new JumpInsnNode(IFNE, lFalse));

        String[] dirs = {"NORTH", "SOUTH", "WEST", "EAST"};
        for (String d : dirs) {
            il.add(new VarInsnNode(ALOAD, 10));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ALOAD, 9));
            il.add(new FieldInsnNode(GETSTATIC, "net/minecraft/core/Direction", d, "Lnet/minecraft/core/Direction;"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState", "isFaceSturdy",
                    "(Lnet/minecraft/world/level/BlockGetter;Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/Direction;)Z", false));
            il.add(new JumpInsnNode(IFEQ, lFalse));
        }

        il.add(new InsnNode(ICONST_1));
        il.add(new JumpInsnNode(GOTO, lSet));

        il.add(lFalse);
        il.add(new FrameNode(F_FULL, 11, new Object[]{
                cn.name,
                "net/minecraft/world/level/block/state/BlockState",
                "net/minecraft/world/level/LevelReader",
                "net/minecraft/world/level/ScheduledTickAccess",
                "net/minecraft/core/BlockPos",
                "net/minecraft/core/Direction",
                "net/minecraft/core/BlockPos",
                "net/minecraft/world/level/block/state/BlockState",
                "net/minecraft/util/RandomSource",
                "net/minecraft/core/BlockPos",
                "net/minecraft/world/level/block/state/BlockState"
        }, 0, new Object[]{}));
        il.add(new InsnNode(ICONST_0));

        il.add(lSet);
        il.add(new FrameNode(F_FULL, 11, new Object[]{
                cn.name,
                "net/minecraft/world/level/block/state/BlockState",
                "net/minecraft/world/level/LevelReader",
                "net/minecraft/world/level/ScheduledTickAccess",
                "net/minecraft/core/BlockPos",
                "net/minecraft/core/Direction",
                "net/minecraft/core/BlockPos",
                "net/minecraft/world/level/block/state/BlockState",
                "net/minecraft/util/RandomSource",
                "net/minecraft/core/BlockPos",
                "net/minecraft/world/level/block/state/BlockState"
        }, 1, new Object[]{INTEGER}));
        il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Boolean", "valueOf", "(Z)Ljava/lang/Boolean;", false));
        il.add(new VarInsnNode(ASTORE, 11));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new FieldInsnNode(GETSTATIC, cn.name, propField, "Lnet/minecraft/world/level/block/state/properties/BooleanProperty;"));
        il.add(new VarInsnNode(ALOAD, 11));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState", "setValue",
                "(Lnet/minecraft/world/level/block/state/properties/Property;Ljava/lang/Comparable;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(CHECKCAST, "net/minecraft/world/level/block/state/BlockState"));
        il.add(new InsnNode(ARETURN));

        mn.instructions = il;
        mn.tryCatchBlocks = new ArrayList<>();
        mn.localVariables = null;
        addMarker(cn, "oalgo$s50MossOpt");
        return true;
    }

    // -------------------------------------------------------------------------
    // Eternal Starlight: ThrownBoomerang.tick skip scan when homing<=0 + O(n) loop
    // -------------------------------------------------------------------------
    static boolean patchEsThrownBoomerang(ClassNode cn) {
        if (hasField(cn, "oalgo$s50BoomerangOpt")) return false;
        MethodNode mn = findMethod(cn, "tick", "()V");
        if (mn == null) throw new IllegalStateException("Missing ThrownBoomerang.tick");

        // Locate `Math.clamp(FFF)F; FSTORE 2` -> `ACONST_NULL; ASTORE 3` .. up to `ALOAD 3; IFNULL`
        AbstractInsnNode startDel = null;
        AbstractInsnNode endDel = null;
        FrameNode afterLoopFrame = null;

        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode clamp && "java/lang/Math".equals(clamp.owner)
                    && "clamp".equals(clamp.name) && "(FFF)F".equals(clamp.desc)) {
                AbstractInsnNode fstore2 = nextReal(clamp);
                AbstractInsnNode aconstNull = nextReal(fstore2);
                AbstractInsnNode astore3 = nextReal(aconstNull);
                if (fstore2 instanceof VarInsnNode v2 && v2.getOpcode() == FSTORE && v2.var == 2
                        && aconstNull != null && aconstNull.getOpcode() == ACONST_NULL
                        && astore3 instanceof VarInsnNode v3 && v3.getOpcode() == ASTORE && v3.var == 3) {
                    startDel = aconstNull;
                    break;
                }
            }
        }
        if (startDel == null) throw new IllegalStateException("Missing clamp anchor in ThrownBoomerang.tick");

        // Find the `ALOAD 3; IFNULL` right after the homing loop
        for (AbstractInsnNode n = startDel; n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode v && v.getOpcode() == ALOAD && v.var == 3) {
                AbstractInsnNode nxt = nextReal(v);
                if (nxt instanceof JumpInsnNode j && j.getOpcode() == IFNULL) {
                    // Walk back to the LabelNode & FrameNode just before `aload_3`
                    LabelNode lAfter = null;
                    for (AbstractInsnNode p = v.getPrevious(); p != null && p.getOpcode() == -1; p = p.getPrevious()) {
                        if (p instanceof FrameNode fn && afterLoopFrame == null) afterLoopFrame = fn;
                        if (p instanceof LabelNode ln && lAfter == null) lAfter = ln;
                    }
                    if (lAfter != null && afterLoopFrame != null) {
                        endDel = lAfter.getPrevious();
                        while (endDel != null && endDel instanceof LineNumberNode) endDel = endDel.getPrevious();
                        break;
                    }
                }
            }
        }
        if (endDel == null || afterLoopFrame == null) {
            throw new IllegalStateException("Missing post-loop aload_3/frame anchor in ThrownBoomerang.tick");
        }

        InsnList call = new InsnList();
        call.add(new VarInsnNode(ALOAD, 0));
        call.add(new VarInsnNode(ALOAD, 1));
        call.add(new VarInsnNode(FLOAD, 2));
        call.add(new MethodInsnNode(INVOKESPECIAL, cn.name, "oalgo$findHomingTarget",
                "(Lnet/minecraft/world/entity/Entity;F)Lnet/minecraft/world/phys/Vec3;", false));
        call.add(new VarInsnNode(ASTORE, 3));
        mn.instructions.insertBefore(startDel, call);
        removeRange(mn.instructions, startDel, endDel);

        // Replace post-loop F_CHOP(1) with exact F_FULL([this, owner, homingStrength, targetPos])
        mn.instructions.set(afterLoopFrame, new FrameNode(F_FULL, 4, new Object[]{
                cn.name,
                "net/minecraft/world/entity/Entity",
                FLOAT,
                "net/minecraft/world/phys/Vec3"
        }, 0, new Object[]{}));
        mn.localVariables = null;

        // Add helper: private Vec3 oalgo$findHomingTarget(Entity owner, float homingStrength)
        // Locals: 0=this, 1=owner, 2=homingStrength, 3=list, 4=best(LivingEntity), 5-6=bestDist, 7=i, 8=n, 9=cur, 10-11=d
        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_SYNTHETIC,
                "oalgo$findHomingTarget",
                "(Lnet/minecraft/world/entity/Entity;F)Lnet/minecraft/world/phys/Vec3;", null, null);
        InsnList hi = h.instructions;
        LabelNode lActive = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lNext = new LabelNode();
        LabelNode lDone = new LabelNode();
        LabelNode lHasBest = new LabelNode();

        hi.add(new VarInsnNode(FLOAD, 2));
        hi.add(new InsnNode(FCONST_0));
        hi.add(new InsnNode(FCMPL));
        hi.add(new JumpInsnNode(IFGT, lActive));
        hi.add(new InsnNode(ACONST_NULL));
        hi.add(new InsnNode(ARETURN));

        hi.add(lActive);
        hi.add(new FrameNode(F_FULL, 3, new Object[]{cn.name, "net/minecraft/world/entity/Entity", FLOAT}, 0, new Object[]{}));
        hi.add(new VarInsnNode(ALOAD, 0));
        hi.add(new MethodInsnNode(INVOKEVIRTUAL, cn.name, "level", "()Lnet/minecraft/world/level/Level;", false));
        hi.add(new LdcInsnNode(Type.getObjectType("net/minecraft/world/entity/LivingEntity")));
        hi.add(new VarInsnNode(ALOAD, 0));
        hi.add(new MethodInsnNode(INVOKEVIRTUAL, cn.name, "getBoundingBox", "()Lnet/minecraft/world/phys/AABB;", false));
        hi.add(new LdcInsnNode(3.0D));
        hi.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/phys/AABB", "inflate", "(D)Lnet/minecraft/world/phys/AABB;", false));
        hi.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getEntitiesOfClass",
                "(Ljava/lang/Class;Lnet/minecraft/world/phys/AABB;)Ljava/util/List;", false));
        hi.add(new VarInsnNode(ASTORE, 3));

        hi.add(new InsnNode(ACONST_NULL));
        hi.add(new VarInsnNode(ASTORE, 4));
        hi.add(new LdcInsnNode(Double.POSITIVE_INFINITY));
        hi.add(new VarInsnNode(DSTORE, 5));
        hi.add(new InsnNode(ICONST_0));
        hi.add(new VarInsnNode(ISTORE, 7));
        hi.add(new VarInsnNode(ALOAD, 3));
        hi.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        hi.add(new VarInsnNode(ISTORE, 8));

        hi.add(lLoop);
        hi.add(new FrameNode(F_FULL, 8, new Object[]{
                cn.name, "net/minecraft/world/entity/Entity", FLOAT,
                "java/util/List", "net/minecraft/world/entity/LivingEntity",
                DOUBLE, INTEGER, INTEGER
        }, 0, new Object[]{}));
        hi.add(new VarInsnNode(ILOAD, 7));
        hi.add(new VarInsnNode(ILOAD, 8));
        hi.add(new JumpInsnNode(IF_ICMPGE, lDone));
        hi.add(new VarInsnNode(ALOAD, 3));
        hi.add(new VarInsnNode(ILOAD, 7));
        hi.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        hi.add(new TypeInsnNode(CHECKCAST, "net/minecraft/world/entity/LivingEntity"));
        hi.add(new VarInsnNode(ASTORE, 9));
        hi.add(new VarInsnNode(ALOAD, 1));
        hi.add(new VarInsnNode(ALOAD, 9));
        hi.add(new MethodInsnNode(INVOKESTATIC, "cn/leolezury/eternalstarlight/common/util/ESEntityUtil",
                "shouldHarm", "(Lnet/minecraft/world/entity/Entity;Lnet/minecraft/world/entity/Entity;)Z", false));
        hi.add(new JumpInsnNode(IFEQ, lNext));
        hi.add(new VarInsnNode(ALOAD, 9));
        hi.add(new VarInsnNode(ALOAD, 0));
        hi.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/entity/LivingEntity", "distanceToSqr", "(Lnet/minecraft/world/entity/Entity;)D", false));
        hi.add(new VarInsnNode(DSTORE, 10));
        hi.add(new VarInsnNode(DLOAD, 10));
        hi.add(new VarInsnNode(DLOAD, 5));
        hi.add(new InsnNode(DCMPG));
        hi.add(new JumpInsnNode(IFGE, lNext));
        hi.add(new VarInsnNode(DLOAD, 10));
        hi.add(new VarInsnNode(DSTORE, 5));
        hi.add(new VarInsnNode(ALOAD, 9));
        hi.add(new VarInsnNode(ASTORE, 4));

        hi.add(lNext);
        hi.add(new FrameNode(F_FULL, 8, new Object[]{
                cn.name, "net/minecraft/world/entity/Entity", FLOAT,
                "java/util/List", "net/minecraft/world/entity/LivingEntity",
                DOUBLE, INTEGER, INTEGER
        }, 0, new Object[]{}));
        hi.add(new IincInsnNode(7, 1));
        hi.add(new JumpInsnNode(GOTO, lLoop));

        hi.add(lDone);
        hi.add(new FrameNode(F_FULL, 8, new Object[]{
                cn.name, "net/minecraft/world/entity/Entity", FLOAT,
                "java/util/List", "net/minecraft/world/entity/LivingEntity",
                DOUBLE, INTEGER, INTEGER
        }, 0, new Object[]{}));
        hi.add(new VarInsnNode(ALOAD, 4));
        hi.add(new JumpInsnNode(IFNONNULL, lHasBest));
        hi.add(new InsnNode(ACONST_NULL));
        hi.add(new InsnNode(ARETURN));

        hi.add(lHasBest);
        hi.add(new FrameNode(F_FULL, 8, new Object[]{
                cn.name, "net/minecraft/world/entity/Entity", FLOAT,
                "java/util/List", "net/minecraft/world/entity/LivingEntity",
                DOUBLE, INTEGER, INTEGER
        }, 0, new Object[]{}));
        hi.add(new VarInsnNode(ALOAD, 4));
        hi.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/entity/LivingEntity", "position", "()Lnet/minecraft/world/phys/Vec3;", false));
        hi.add(new InsnNode(DCONST_0));
        hi.add(new VarInsnNode(ALOAD, 4));
        hi.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/entity/LivingEntity", "getBbHeight", "()F", false));
        hi.add(new InsnNode(FCONST_2));
        hi.add(new InsnNode(FDIV));
        hi.add(new InsnNode(F2D));
        hi.add(new InsnNode(DCONST_0));
        hi.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/phys/Vec3", "add", "(DDD)Lnet/minecraft/world/phys/Vec3;", false));
        hi.add(new InsnNode(ARETURN));

        cn.methods.add(h);
        addMarker(cn, "oalgo$s50BoomerangOpt");
        return true;
    }

    // -------------------------------------------------------------------------
    // Eternal Starlight: BoltRenderer.hasBoltsToRender Stream.anyMatch -> loop
    // -------------------------------------------------------------------------
    static boolean patchEsBoltRenderer(ClassNode cn) {
        if (findMethod(cn, "oalgo$anyActiveBolt", "(Ljava/util/Map;)Z") != null) return false;
        MethodNode mn = findMethod(cn, "hasBoltsToRender", "()Z");
        if (mn == null) throw new IllegalStateException("Missing BoltRenderer.hasBoltsToRender");

        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode am && "java/util/stream/Stream".equals(am.owner) && "anyMatch".equals(am.name)) {
                AbstractInsnNode indy = prevReal(am);
                AbstractInsnNode stream = prevReal(indy);
                AbstractInsnNode values = prevReal(stream);
                if (values instanceof MethodInsnNode vm && "java/util/Map".equals(vm.owner) && "values".equals(vm.name)) {
                    mn.instructions.insertBefore(values, new MethodInsnNode(INVOKESTATIC, cn.name,
                            "oalgo$anyActiveBolt", "(Ljava/util/Map;)Z", false));
                    removeRange(mn.instructions, values, am);

                    MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                            "oalgo$anyActiveBolt", "(Ljava/util/Map;)Z", null, null);
                    InsnList hi = h.instructions;
                    LabelNode lEmpty = new LabelNode();
                    LabelNode lLoop = new LabelNode();
                    hi.add(new VarInsnNode(ALOAD, 0));
                    hi.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
                    hi.add(new JumpInsnNode(IFNE, lEmpty));
                    hi.add(new VarInsnNode(ALOAD, 0));
                    hi.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "values", "()Ljava/util/Collection;", true));
                    hi.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
                    hi.add(new VarInsnNode(ASTORE, 1));
                    hi.add(lLoop);
                    hi.add(new FrameNode(F_FULL, 2, new Object[]{"java/util/Map", "java/util/Iterator"}, 0, new Object[]{}));
                    hi.add(new VarInsnNode(ALOAD, 1));
                    hi.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
                    hi.add(new JumpInsnNode(IFEQ, lEmpty));
                    hi.add(new VarInsnNode(ALOAD, 1));
                    hi.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
                    hi.add(new TypeInsnNode(CHECKCAST, "cn/leolezury/eternalstarlight/common/client/renderer/effect/BoltRenderer$BoltOwnerData"));
                    hi.add(new FieldInsnNode(GETFIELD, "cn/leolezury/eternalstarlight/common/client/renderer/effect/BoltRenderer$BoltOwnerData", "bolts", "Ljava/util/Set;"));
                    hi.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Set", "isEmpty", "()Z", true));
                    hi.add(new JumpInsnNode(IFNE, lLoop));
                    hi.add(new InsnNode(ICONST_1));
                    hi.add(new InsnNode(IRETURN));
                    hi.add(lEmpty);
                    hi.add(new FrameNode(F_FULL, 1, new Object[]{"java/util/Map"}, 0, new Object[]{}));
                    hi.add(new InsnNode(ICONST_0));
                    hi.add(new InsnNode(IRETURN));
                    cn.methods.add(h);
                    return true;
                }
            }
        }
        throw new IllegalStateException("Missing values().stream().anyMatch() in BoltRenderer.hasBoltsToRender");
    }

    // -------------------------------------------------------------------------
    // Eternal Starlight: Stranghoul$GoToWantedItemGoal.canUse O(n log n) -> O(n)
    // -------------------------------------------------------------------------
    static boolean patchEsStranghoulGoal(ClassNode cn) {
        if (hasField(cn, "oalgo$s50WantedItemOpt")) return false;
        MethodNode mn = findMethod(cn, "canUse", "()Z");
        if (mn == null) throw new IllegalStateException("Missing Stranghoul$GoToWantedItemGoal.canUse");

        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode tl && "java/util/stream/Stream".equals(tl.owner) && "toList".equals(tl.name)) {
                AbstractInsnNode p = tl;
                AbstractInsnNode streamCall = null;
                for (int k = 0; k < 12 && p != null; k++) {
                    if (p instanceof MethodInsnNode sm && "java/util/List".equals(sm.owner) && "stream".equals(sm.name)) {
                        streamCall = sm;
                        break;
                    }
                    p = prevReal(p);
                }
                if (streamCall == null) continue;

                InsnList repl = new InsnList();
                repl.add(new VarInsnNode(ALOAD, 0));
                repl.add(new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$nearestWantedItemList",
                        "(Ljava/util/List;L" + cn.name + ";)Ljava/util/List;", false));
                mn.instructions.insertBefore(streamCall, repl);
                removeRange(mn.instructions, streamCall, tl);

                // Locals: 0=list, 1=goal, 2=owner(Stranghoul), 3=best(ItemEntity), 4-5=bestDist, 6=i, 7=n, 8=cur, 9-10=d
                MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                        "oalgo$nearestWantedItemList",
                        "(Ljava/util/List;L" + cn.name + ";)Ljava/util/List;", null, null);
                InsnList hi = h.instructions;
                LabelNode lLoop = new LabelNode();
                LabelNode lNext = new LabelNode();
                LabelNode lDone = new LabelNode();
                LabelNode lHasBest = new LabelNode();

                hi.add(new VarInsnNode(ALOAD, 1));
                hi.add(new FieldInsnNode(GETFIELD, cn.name, "this$0", "Lcn/leolezury/eternalstarlight/common/entity/living/monster/Stranghoul;"));
                hi.add(new VarInsnNode(ASTORE, 2));
                hi.add(new InsnNode(ACONST_NULL));
                hi.add(new VarInsnNode(ASTORE, 3));
                hi.add(new LdcInsnNode(Double.POSITIVE_INFINITY));
                hi.add(new VarInsnNode(DSTORE, 4));
                hi.add(new InsnNode(ICONST_0));
                hi.add(new VarInsnNode(ISTORE, 6));
                hi.add(new VarInsnNode(ALOAD, 0));
                hi.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
                hi.add(new VarInsnNode(ISTORE, 7));

                hi.add(lLoop);
                hi.add(new FrameNode(F_FULL, 7, new Object[]{
                        "java/util/List", cn.name,
                        "cn/leolezury/eternalstarlight/common/entity/living/monster/Stranghoul",
                        "net/minecraft/world/entity/item/ItemEntity",
                        DOUBLE, INTEGER, INTEGER
                }, 0, new Object[]{}));
                hi.add(new VarInsnNode(ILOAD, 6));
                hi.add(new VarInsnNode(ILOAD, 7));
                hi.add(new JumpInsnNode(IF_ICMPGE, lDone));
                hi.add(new VarInsnNode(ALOAD, 0));
                hi.add(new VarInsnNode(ILOAD, 6));
                hi.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
                hi.add(new TypeInsnNode(CHECKCAST, "net/minecraft/world/entity/item/ItemEntity"));
                hi.add(new VarInsnNode(ASTORE, 8));
                hi.add(new VarInsnNode(ALOAD, 1));
                hi.add(new VarInsnNode(ALOAD, 8));
                hi.add(new MethodInsnNode(INVOKESPECIAL, cn.name, "lambda$canUse$0", "(Lnet/minecraft/world/entity/item/ItemEntity;)Z", false));
                hi.add(new JumpInsnNode(IFEQ, lNext));
                hi.add(new VarInsnNode(ALOAD, 8));
                hi.add(new VarInsnNode(ALOAD, 2));
                hi.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/entity/item/ItemEntity", "distanceToSqr", "(Lnet/minecraft/world/entity/Entity;)D", false));
                hi.add(new VarInsnNode(DSTORE, 9));
                hi.add(new VarInsnNode(DLOAD, 9));
                hi.add(new VarInsnNode(DLOAD, 4));
                hi.add(new InsnNode(DCMPG));
                hi.add(new JumpInsnNode(IFGE, lNext));
                hi.add(new VarInsnNode(DLOAD, 9));
                hi.add(new VarInsnNode(DSTORE, 4));
                hi.add(new VarInsnNode(ALOAD, 8));
                hi.add(new VarInsnNode(ASTORE, 3));

                hi.add(lNext);
                hi.add(new FrameNode(F_FULL, 7, new Object[]{
                        "java/util/List", cn.name,
                        "cn/leolezury/eternalstarlight/common/entity/living/monster/Stranghoul",
                        "net/minecraft/world/entity/item/ItemEntity",
                        DOUBLE, INTEGER, INTEGER
                }, 0, new Object[]{}));
                hi.add(new IincInsnNode(6, 1));
                hi.add(new JumpInsnNode(GOTO, lLoop));

                hi.add(lDone);
                hi.add(new FrameNode(F_FULL, 7, new Object[]{
                        "java/util/List", cn.name,
                        "cn/leolezury/eternalstarlight/common/entity/living/monster/Stranghoul",
                        "net/minecraft/world/entity/item/ItemEntity",
                        DOUBLE, INTEGER, INTEGER
                }, 0, new Object[]{}));
                hi.add(new VarInsnNode(ALOAD, 3));
                hi.add(new JumpInsnNode(IFNONNULL, lHasBest));
                hi.add(new MethodInsnNode(INVOKESTATIC, "java/util/Collections", "emptyList", "()Ljava/util/List;", false));
                hi.add(new InsnNode(ARETURN));
                hi.add(lHasBest);
                hi.add(new FrameNode(F_FULL, 7, new Object[]{
                        "java/util/List", cn.name,
                        "cn/leolezury/eternalstarlight/common/entity/living/monster/Stranghoul",
                        "net/minecraft/world/entity/item/ItemEntity",
                        DOUBLE, INTEGER, INTEGER
                }, 0, new Object[]{}));
                hi.add(new VarInsnNode(ALOAD, 3));
                hi.add(new MethodInsnNode(INVOKESTATIC, "java/util/List", "of", "(Ljava/lang/Object;)Ljava/util/List;", true));
                hi.add(new InsnNode(ARETURN));

                cn.methods.add(h);
                addMarker(cn, "oalgo$s50WantedItemOpt");
                return true;
            }
        }
        throw new IllegalStateException("Missing Stream.toList in Stranghoul$GoToWantedItemGoal.canUse");
    }

    // -------------------------------------------------------------------------
    // Eternal Starlight: RedVelvetumossBlock.randomTick Arrays.stream().noneMatch -> loop
    // -------------------------------------------------------------------------
    static boolean patchEsRedVelvetumoss(ClassNode cn) {
        if (findMethod(cn, "oalgo$noAdjacentFlower", "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/core/BlockPos;)Z") != null) {
            return false;
        }
        MethodNode mn = findMethod(cn, "randomTick",
                "(Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/core/BlockPos;Lnet/minecraft/util/RandomSource;)V");
        if (mn == null) throw new IllegalStateException("Missing RedVelvetumossBlock.randomTick");

        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode nm && "java/util/stream/Stream".equals(nm.owner) && "noneMatch".equals(nm.name)) {
                AbstractInsnNode indy = prevReal(nm);
                AbstractInsnNode aload3 = prevReal(indy);
                AbstractInsnNode aload2 = prevReal(aload3);
                AbstractInsnNode arrStr = prevReal(aload2);
                AbstractInsnNode getDirs = prevReal(arrStr);
                if (arrStr instanceof MethodInsnNode am && "java/util/Arrays".equals(am.owner) && "stream".equals(am.name)
                        && getDirs instanceof FieldInsnNode gf && "DIRECTIONS".equals(gf.name)) {
                    InsnList repl = new InsnList();
                    repl.add(new VarInsnNode(ALOAD, 2));
                    repl.add(new VarInsnNode(ALOAD, 3));
                    repl.add(new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$noAdjacentFlower",
                            "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/core/BlockPos;)Z", false));
                    mn.instructions.insertBefore(getDirs, repl);
                    removeRange(mn.instructions, getDirs, nm);

                    MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                            "oalgo$noAdjacentFlower",
                            "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/core/BlockPos;)Z", null, null);
                    InsnList hi = h.instructions;
                    LabelNode lLoop = new LabelNode();
                    LabelNode lNext = new LabelNode();
                    LabelNode lTrue = new LabelNode();
                    hi.add(new FieldInsnNode(GETSTATIC, gf.owner, gf.name, gf.desc));
                    hi.add(new VarInsnNode(ASTORE, 2));
                    hi.add(new InsnNode(ICONST_0));
                    hi.add(new VarInsnNode(ISTORE, 3));
                    hi.add(new VarInsnNode(ALOAD, 2));
                    hi.add(new InsnNode(ARRAYLENGTH));
                    hi.add(new VarInsnNode(ISTORE, 4));
                    hi.add(lLoop);
                    hi.add(new FrameNode(F_FULL, 5, new Object[]{
                            "net/minecraft/server/level/ServerLevel",
                            "net/minecraft/core/BlockPos",
                            "[Lnet/minecraft/core/Direction;", INTEGER, INTEGER
                    }, 0, new Object[]{}));
                    hi.add(new VarInsnNode(ILOAD, 3));
                    hi.add(new VarInsnNode(ILOAD, 4));
                    hi.add(new JumpInsnNode(IF_ICMPGE, lTrue));
                    hi.add(new VarInsnNode(ALOAD, 0));
                    hi.add(new VarInsnNode(ALOAD, 1));
                    hi.add(new VarInsnNode(ALOAD, 2));
                    hi.add(new VarInsnNode(ILOAD, 3));
                    hi.add(new InsnNode(AALOAD));
                    hi.add(new MethodInsnNode(INVOKESTATIC, cn.name, "lambda$randomTick$0",
                            "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/Direction;)Z", false));
                    hi.add(new JumpInsnNode(IFEQ, lNext));
                    hi.add(new InsnNode(ICONST_0));
                    hi.add(new InsnNode(IRETURN));
                    hi.add(lNext);
                    hi.add(new FrameNode(F_FULL, 5, new Object[]{
                            "net/minecraft/server/level/ServerLevel",
                            "net/minecraft/core/BlockPos",
                            "[Lnet/minecraft/core/Direction;", INTEGER, INTEGER
                    }, 0, new Object[]{}));
                    hi.add(new IincInsnNode(3, 1));
                    hi.add(new JumpInsnNode(GOTO, lLoop));
                    hi.add(lTrue);
                    hi.add(new FrameNode(F_FULL, 5, new Object[]{
                            "net/minecraft/server/level/ServerLevel",
                            "net/minecraft/core/BlockPos",
                            "[Lnet/minecraft/core/Direction;", INTEGER, INTEGER
                    }, 0, new Object[]{}));
                    hi.add(new InsnNode(ICONST_1));
                    hi.add(new InsnNode(IRETURN));
                    cn.methods.add(h);
                    return true;
                }
            }
        }
        throw new IllegalStateException("Missing Arrays.stream().noneMatch() in RedVelvetumossBlock.randomTick");
    }

    // -------------------------------------------------------------------------
    // The Bumblezone: BzWorldSavedData.baseTeleporting null destLevel guard
    // -------------------------------------------------------------------------
    static boolean patchBzBaseTeleportingNullGuard(ClassNode cn) {
        if (hasField(cn, "oalgo$s50NullDestGuard")) return false;
        MethodNode mn = findMethod(cn, "baseTeleporting",
                "(Lnet/minecraft/world/entity/Entity;Lnet/minecraft/world/phys/Vec3;Lnet/minecraft/server/level/ServerLevel;Ljava/util/Set;Lnet/minecraft/world/entity/Entity;)V");
        if (mn == null) throw new IllegalStateException("Missing BzWorldSavedData.baseTeleporting");

        LabelNode lOk = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(ALOAD, 2));
        guard.add(new JumpInsnNode(IFNONNULL, lOk));
        guard.add(new VarInsnNode(ALOAD, 3));
        guard.add(new VarInsnNode(ALOAD, 0));
        guard.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Set", "add", "(Ljava/lang/Object;)Z", true));
        guard.add(new InsnNode(POP));
        guard.add(new InsnNode(RETURN));
        guard.add(lOk);
        guard.add(new FrameNode(F_FULL, 5, new Object[]{
                "net/minecraft/world/entity/Entity",
                "net/minecraft/world/phys/Vec3",
                "net/minecraft/server/level/ServerLevel",
                "java/util/Set",
                "net/minecraft/world/entity/Entity"
        }, 0, new Object[]{}));

        mn.instructions.insert(guard);
        addMarker(cn, "oalgo$s50NullDestGuard");
        return true;
    }

    // -------------------------------------------------------------------------
    // The Bumblezone: EntityTeleportationHookup.playerTick Stream.toList().isEmpty() -> findAny().isEmpty()
    // -------------------------------------------------------------------------
    static boolean patchBzPlayerTickPoiFindAny(ClassNode cn) {
        if (hasField(cn, "oalgo$s50PoiFindAny")) return false;
        MethodNode mn = findMethod(cn, "playerTick", "(Lnet/minecraft/world/entity/player/Player;)V");
        if (mn == null) throw new IllegalStateException("Missing EntityTeleportationHookup.playerTick");

        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode tl && "java/util/stream/Stream".equals(tl.owner) && "toList".equals(tl.name)) {
                AbstractInsnNode astore5 = nextReal(tl);
                AbstractInsnNode aload5 = nextReal(astore5);
                AbstractInsnNode isEmpty = nextReal(aload5);
                if (astore5 instanceof VarInsnNode s5 && s5.getOpcode() == ASTORE && s5.var == 5
                        && aload5 instanceof VarInsnNode l5 && l5.getOpcode() == ALOAD && l5.var == 5
                        && isEmpty instanceof MethodInsnNode em && "java/util/List".equals(em.owner) && "isEmpty".equals(em.name)) {
                    InsnList repl = new InsnList();
                    repl.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/stream/Stream", "findAny", "()Ljava/util/Optional;", true));
                    repl.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/Optional", "isEmpty", "()Z", false));
                    mn.instructions.insertBefore(tl, repl);
                    removeRange(mn.instructions, tl, isEmpty);
                    if (mn.localVariables != null) {
                        mn.localVariables.removeIf(lv -> lv.index == 5);
                    }
                    addMarker(cn, "oalgo$s50PoiFindAny");
                    return true;
                }
            }
        }
        throw new IllegalStateException("Missing Stream.toList().isEmpty() in EntityTeleportationHookup.playerTick");
    }

    // -------------------------------------------------------------------------
    // Aether: GlowstoneRuinedPortalPiece.postProcess betweenClosedStream -> MutableBlockPos loop
    // -------------------------------------------------------------------------
    static boolean patchAetherRuinedPortalLoop(ClassNode cn) {
        if (findMethod(cn, "oalgo$decoratePortal",
                "(Lnet/minecraft/util/RandomSource;Lnet/minecraft/world/level/WorldGenLevel;)V") != null) {
            return false;
        }
        String postDesc = "(Lnet/minecraft/world/level/WorldGenLevel;Lnet/minecraft/world/level/StructureManager;Lnet/minecraft/world/level/chunk/ChunkGenerator;Lnet/minecraft/util/RandomSource;Lnet/minecraft/world/level/levelgen/structure/BoundingBox;Lnet/minecraft/world/level/ChunkPos;Lnet/minecraft/core/BlockPos;)V";
        MethodNode mn = findMethod(cn, "postProcess", postDesc);
        if (mn == null) throw new IllegalStateException("Missing GlowstoneRuinedPortalPiece.postProcess");

        boolean patched = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode bcs && "net/minecraft/core/BlockPos".equals(bcs.owner)
                    && "betweenClosedStream".equals(bcs.name)) {
                AbstractInsnNode getBox = prevReal(bcs);
                AbstractInsnNode aload0 = prevReal(getBox);
                AbstractInsnNode f = nextReal(bcs);
                MethodInsnNode forEach = null;
                for (int k = 0; k < 8 && f != null; k++) {
                    if (f instanceof MethodInsnNode fe && "java/util/stream/Stream".equals(fe.owner) && "forEach".equals(fe.name)) {
                        forEach = fe;
                        break;
                    }
                    f = nextReal(f);
                }
                if (aload0 instanceof VarInsnNode v0 && v0.getOpcode() == ALOAD && v0.var == 0 && forEach != null) {
                    InsnList repl = new InsnList();
                    repl.add(new VarInsnNode(ALOAD, 0));
                    repl.add(new VarInsnNode(ALOAD, 4));
                    repl.add(new VarInsnNode(ALOAD, 1));
                    repl.add(new MethodInsnNode(INVOKESPECIAL, cn.name, "oalgo$decoratePortal",
                            "(Lnet/minecraft/util/RandomSource;Lnet/minecraft/world/level/WorldGenLevel;)V", false));
                    mn.instructions.insertBefore(aload0, repl);
                    removeRange(mn.instructions, aload0, forEach);
                    patched = true;
                    break;
                }
            }
        }
        if (!patched) throw new IllegalStateException("Missing betweenClosedStream().forEach() in GlowstoneRuinedPortalPiece.postProcess");

        // Locals: 0=this, 1=rand, 2=level, 3=box, 4=vines(Z), 5=overgrown(Z), 6=cursor, 7=x, 8=maxX, 9=y, 10=maxY, 11=z, 12=maxZ
        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_SYNTHETIC, "oalgo$decoratePortal",
                "(Lnet/minecraft/util/RandomSource;Lnet/minecraft/world/level/WorldGenLevel;)V", null, null);
        InsnList hi = h.instructions;
        LabelNode lX = new LabelNode();
        LabelNode lY = new LabelNode();
        LabelNode lZ = new LabelNode();
        LabelNode lCheckOver = new LabelNode();
        LabelNode lNextZ = new LabelNode();
        LabelNode lNextY = new LabelNode();
        LabelNode lNextX = new LabelNode();
        LabelNode lDone = new LabelNode();

        hi.add(new VarInsnNode(ALOAD, 0));
        hi.add(new MethodInsnNode(INVOKEVIRTUAL, cn.name, "getBoundingBox",
                "()Lnet/minecraft/world/level/levelgen/structure/BoundingBox;", false));
        hi.add(new VarInsnNode(ASTORE, 3));
        hi.add(new VarInsnNode(ALOAD, 0));
        hi.add(new FieldInsnNode(GETFIELD, cn.name, "properties",
                "Lcom/aetherteam/aether/world/structurepiece/GlowstoneRuinedPortalPiece$Properties;"));
        hi.add(new FieldInsnNode(GETFIELD,
                "com/aetherteam/aether/world/structurepiece/GlowstoneRuinedPortalPiece$Properties", "vines", "Z"));
        hi.add(new VarInsnNode(ISTORE, 4));
        hi.add(new VarInsnNode(ALOAD, 0));
        hi.add(new FieldInsnNode(GETFIELD, cn.name, "properties",
                "Lcom/aetherteam/aether/world/structurepiece/GlowstoneRuinedPortalPiece$Properties;"));
        hi.add(new FieldInsnNode(GETFIELD,
                "com/aetherteam/aether/world/structurepiece/GlowstoneRuinedPortalPiece$Properties", "overgrown", "Z"));
        hi.add(new VarInsnNode(ISTORE, 5));
        hi.add(new TypeInsnNode(NEW, "net/minecraft/core/BlockPos$MutableBlockPos"));
        hi.add(new InsnNode(DUP));
        hi.add(new MethodInsnNode(INVOKESPECIAL, "net/minecraft/core/BlockPos$MutableBlockPos", "<init>", "()V", false));
        hi.add(new VarInsnNode(ASTORE, 6));

        hi.add(new VarInsnNode(ALOAD, 3));
        hi.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/level/levelgen/structure/BoundingBox", "maxX", "()I", false));
        hi.add(new VarInsnNode(ISTORE, 8));
        hi.add(new VarInsnNode(ALOAD, 3));
        hi.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/level/levelgen/structure/BoundingBox", "maxY", "()I", false));
        hi.add(new VarInsnNode(ISTORE, 10));
        hi.add(new VarInsnNode(ALOAD, 3));
        hi.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/level/levelgen/structure/BoundingBox", "maxZ", "()I", false));
        hi.add(new VarInsnNode(ISTORE, 12));

        hi.add(new VarInsnNode(ALOAD, 3));
        hi.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/level/levelgen/structure/BoundingBox", "minX", "()I", false));
        hi.add(new VarInsnNode(ISTORE, 7));

        Object[] fX = {
                cn.name, "net/minecraft/util/RandomSource", "net/minecraft/world/level/WorldGenLevel",
                "net/minecraft/world/level/levelgen/structure/BoundingBox",
                INTEGER, INTEGER, "net/minecraft/core/BlockPos$MutableBlockPos",
                INTEGER, INTEGER, TOP, INTEGER, TOP, INTEGER
        };
        Object[] fY = {
                cn.name, "net/minecraft/util/RandomSource", "net/minecraft/world/level/WorldGenLevel",
                "net/minecraft/world/level/levelgen/structure/BoundingBox",
                INTEGER, INTEGER, "net/minecraft/core/BlockPos$MutableBlockPos",
                INTEGER, INTEGER, INTEGER, INTEGER, TOP, INTEGER
        };
        Object[] fZ = {
                cn.name, "net/minecraft/util/RandomSource", "net/minecraft/world/level/WorldGenLevel",
                "net/minecraft/world/level/levelgen/structure/BoundingBox",
                INTEGER, INTEGER, "net/minecraft/core/BlockPos$MutableBlockPos",
                INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER
        };

        hi.add(lX);
        hi.add(new FrameNode(F_FULL, fX.length, fX, 0, new Object[]{}));
        hi.add(new VarInsnNode(ILOAD, 7));
        hi.add(new VarInsnNode(ILOAD, 8));
        hi.add(new JumpInsnNode(IF_ICMPGT, lDone));

        hi.add(new VarInsnNode(ALOAD, 3));
        hi.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/level/levelgen/structure/BoundingBox", "minY", "()I", false));
        hi.add(new VarInsnNode(ISTORE, 9));

        hi.add(lY);
        hi.add(new FrameNode(F_FULL, fY.length, fY, 0, new Object[]{}));
        hi.add(new VarInsnNode(ILOAD, 9));
        hi.add(new VarInsnNode(ILOAD, 10));
        hi.add(new JumpInsnNode(IF_ICMPGT, lNextX));

        hi.add(new VarInsnNode(ALOAD, 3));
        hi.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/level/levelgen/structure/BoundingBox", "minZ", "()I", false));
        hi.add(new VarInsnNode(ISTORE, 11));

        hi.add(lZ);
        hi.add(new FrameNode(F_FULL, fZ.length, fZ, 0, new Object[]{}));
        hi.add(new VarInsnNode(ILOAD, 11));
        hi.add(new VarInsnNode(ILOAD, 12));
        hi.add(new JumpInsnNode(IF_ICMPGT, lNextY));

        hi.add(new VarInsnNode(ALOAD, 6));
        hi.add(new VarInsnNode(ILOAD, 7));
        hi.add(new VarInsnNode(ILOAD, 9));
        hi.add(new VarInsnNode(ILOAD, 11));
        hi.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/core/BlockPos$MutableBlockPos", "set",
                "(III)Lnet/minecraft/core/BlockPos$MutableBlockPos;", false));
        hi.add(new InsnNode(POP));

        hi.add(new VarInsnNode(ILOAD, 4));
        hi.add(new JumpInsnNode(IFEQ, lCheckOver));
        hi.add(new VarInsnNode(ALOAD, 0));
        hi.add(new VarInsnNode(ALOAD, 1));
        hi.add(new VarInsnNode(ALOAD, 2));
        hi.add(new VarInsnNode(ALOAD, 6));
        hi.add(new MethodInsnNode(INVOKESPECIAL, cn.name, "maybeAddVines",
                "(Lnet/minecraft/util/RandomSource;Lnet/minecraft/world/level/LevelAccessor;Lnet/minecraft/core/BlockPos;)V", false));

        hi.add(lCheckOver);
        hi.add(new FrameNode(F_FULL, fZ.length, fZ, 0, new Object[]{}));
        hi.add(new VarInsnNode(ILOAD, 5));
        hi.add(new JumpInsnNode(IFEQ, lNextZ));
        hi.add(new VarInsnNode(ALOAD, 0));
        hi.add(new VarInsnNode(ALOAD, 1));
        hi.add(new VarInsnNode(ALOAD, 2));
        hi.add(new VarInsnNode(ALOAD, 6));
        hi.add(new MethodInsnNode(INVOKESPECIAL, cn.name, "maybeAddLeavesAbove",
                "(Lnet/minecraft/util/RandomSource;Lnet/minecraft/world/level/LevelAccessor;Lnet/minecraft/core/BlockPos;)V", false));

        hi.add(lNextZ);
        hi.add(new FrameNode(F_FULL, fZ.length, fZ, 0, new Object[]{}));
        hi.add(new IincInsnNode(11, 1));
        hi.add(new JumpInsnNode(GOTO, lZ));

        hi.add(lNextY);
        hi.add(new FrameNode(F_FULL, fY.length, fY, 0, new Object[]{}));
        hi.add(new IincInsnNode(9, 1));
        hi.add(new JumpInsnNode(GOTO, lY));

        hi.add(lNextX);
        hi.add(new FrameNode(F_FULL, fX.length, fX, 0, new Object[]{}));
        hi.add(new IincInsnNode(7, 1));
        hi.add(new JumpInsnNode(GOTO, lX));

        hi.add(lDone);
        hi.add(new FrameNode(F_FULL, fX.length, fX, 0, new Object[]{}));
        hi.add(new InsnNode(RETURN));

        cn.methods.add(h);
        return true;
    }

    // -------------------------------------------------------------------------
    // TwilightForest: TravellersModifiersManager empty-stack fast-path
    // -------------------------------------------------------------------------
    static boolean patchTfTravellersModifiersFastPath(ClassNode cn) {
        if (hasField(cn, "oalgo$s50EmptyStackFastPath")) return false;
        MethodNode m1 = findMethod(cn, "isModifierActive",
                "(Lnet/minecraft/world/entity/Entity;Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/resources/ResourceKey;)Z");
        MethodNode m2 = findMethod(cn, "isModifierActive",
                "(Lnet/minecraft/core/HolderLookup$Provider;Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/resources/ResourceKey;Z)Z");
        if (m1 == null || m2 == null) throw new IllegalStateException("Missing TravellersModifiersManager.isModifierActive");

        LabelNode l1 = new LabelNode();
        InsnList g1 = new InsnList();
        g1.add(new VarInsnNode(ALOAD, 1));
        g1.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "isEmpty", "()Z", false));
        g1.add(new JumpInsnNode(IFEQ, l1));
        g1.add(new InsnNode(ICONST_0));
        g1.add(new InsnNode(IRETURN));
        g1.add(l1);
        g1.add(new FrameNode(F_FULL, 3, new Object[]{
                "net/minecraft/world/entity/Entity",
                "net/minecraft/world/item/ItemStack",
                "net/minecraft/resources/ResourceKey"
        }, 0, new Object[]{}));
        m1.instructions.insert(g1);

        LabelNode l2 = new LabelNode();
        InsnList g2 = new InsnList();
        g2.add(new VarInsnNode(ALOAD, 1));
        g2.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "isEmpty", "()Z", false));
        g2.add(new JumpInsnNode(IFEQ, l2));
        g2.add(new InsnNode(ICONST_0));
        g2.add(new InsnNode(IRETURN));
        g2.add(l2);
        g2.add(new FrameNode(F_FULL, 4, new Object[]{
                "net/minecraft/core/HolderLookup$Provider",
                "net/minecraft/world/item/ItemStack",
                "net/minecraft/resources/ResourceKey",
                INTEGER
        }, 0, new Object[]{}));
        m2.instructions.insert(g2);

        addMarker(cn, "oalgo$s50EmptyStackFastPath");
        return true;
    }

    // -------------------------------------------------------------------------
    // TwilightForest: TravellersGearLogic (live Spark 68ms EntityTickEvent$Post hotspot)
    // -------------------------------------------------------------------------
    static boolean patchTfTravellersGearLogic(ClassNode cn) {
        if (hasField(cn, "oalgo$s50TravellersHotspotOpt")) return false;

        // 1. travellersBootsUnrestrained: early return if stuckSpeedMultiplier == Vec3.ZERO
        {
            MethodNode mn = findMethod(cn, "travellersBootsUnrestrained", "(Lnet/minecraft/world/entity/LivingEntity;)V");
            if (mn == null) throw new IllegalStateException("Missing travellersBootsUnrestrained");
            LabelNode lRet = null;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof JumpInsnNode j && j.getOpcode() == IFEQ) {
                    lRet = j.label;
                    break;
                }
            }
            if (lRet == null) throw new IllegalStateException("Missing IFEQ in travellersBootsUnrestrained");
            InsnList g = new InsnList();
            g.add(new VarInsnNode(ALOAD, 0));
            g.add(new FieldInsnNode(GETFIELD, "net/minecraft/world/entity/LivingEntity",
                    "stuckSpeedMultiplier", "Lnet/minecraft/world/phys/Vec3;"));
            g.add(new FieldInsnNode(GETSTATIC, "net/minecraft/world/phys/Vec3", "ZERO", "Lnet/minecraft/world/phys/Vec3;"));
            g.add(new JumpInsnNode(IF_ACMPEQ, lRet));
            mn.instructions.insert(g);
        }

        // 2. travellersWingsGradualGlide: check mult == null right after astore_3 (before isModifierActive)
        {
            MethodNode mn = findMethod(cn, "travellersWingsGradualGlide", "(Lnet/minecraft/world/entity/LivingEntity;)V");
            if (mn == null) throw new IllegalStateException("Missing travellersWingsGradualGlide");
            VarInsnNode astore3 = null;
            LabelNode lRet = null;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (astore3 == null && n instanceof VarInsnNode v && v.getOpcode() == ASTORE && v.var == 3) {
                    astore3 = v;
                }
                if (n instanceof MethodInsnNode mi && "isModifierActive".equals(mi.name)) {
                    AbstractInsnNode nxt = nextReal(mi);
                    if (nxt instanceof JumpInsnNode j && j.getOpcode() == IFEQ) {
                        lRet = j.label;
                        break;
                    }
                }
            }
            if (astore3 == null || lRet == null) throw new IllegalStateException("Missing anchors in travellersWingsGradualGlide");
            InsnList g = new InsnList();
            g.add(new VarInsnNode(ALOAD, 2));
            g.add(new JumpInsnNode(IFNULL, lRet));
            mn.instructions.insert(astore3, g);
        }

        // 3. travellersBootsSlimySolesBounce: getData -> getExistingDataOrNull + null check
        {
            MethodNode mn = findMethod(cn, "travellersBootsSlimySolesBounce", "(Lnet/minecraft/world/entity/LivingEntity;)V");
            if (mn == null) throw new IllegalStateException("Missing travellersBootsSlimySolesBounce");
            MethodInsnNode getData = null;
            VarInsnNode astore1 = null;
            LabelNode lRet = null;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (getData == null && n instanceof MethodInsnNode mi && "getData".equals(mi.name)) {
                    getData = mi;
                } else if (getData != null && astore1 == null && n instanceof VarInsnNode v && v.getOpcode() == ASTORE && v.var == 1) {
                    astore1 = v;
                } else if (astore1 != null && lRet == null && n instanceof JumpInsnNode j && j.getOpcode() == IFEQ) {
                    lRet = j.label;
                    break;
                }
            }
            if (getData == null || astore1 == null || lRet == null) {
                throw new IllegalStateException("Missing anchors in travellersBootsSlimySolesBounce");
            }
            getData.name = "getExistingDataOrNull";
            InsnList g = new InsnList();
            g.add(new VarInsnNode(ALOAD, 1));
            g.add(new JumpInsnNode(IFNULL, lRet));
            mn.instructions.insert(astore1, g);
        }

        // 4 & 5. travellersVestHaste & travellersWingsHighJump: check amp == null before isModifierActive
        for (String mname : new String[]{"travellersVestHaste", "travellersWingsHighJump"}) {
            MethodNode mn = findMethod(cn, mname, "(Lnet/minecraft/world/entity/LivingEntity;)V");
            if (mn == null) throw new IllegalStateException("Missing " + mname);
            VarInsnNode astore2 = null;
            LabelNode lRet = null;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (astore2 == null && n instanceof VarInsnNode v && v.getOpcode() == ASTORE && v.var == 2) {
                    astore2 = v;
                }
                if (n instanceof MethodInsnNode mi && "isModifierActive".equals(mi.name)) {
                    AbstractInsnNode nxt = nextReal(mi);
                    if (nxt instanceof JumpInsnNode j && j.getOpcode() == IFEQ) {
                        lRet = j.label;
                        break;
                    }
                }
            }
            if (astore2 == null || lRet == null) throw new IllegalStateException("Missing anchors in " + mname);
            InsnList g = new InsnList();
            g.add(new VarInsnNode(ALOAD, 2));
            g.add(new JumpInsnNode(IFNULL, lRet));
            mn.instructions.insert(astore2, g);
        }

        // 6. travellersGogglesZoom: getExistingDataOrNull helper instead of getData
        {
            MethodNode mn = findMethod(cn, "travellersGogglesZoom", "(Lnet/minecraft/world/entity/LivingEntity;)V");
            if (mn == null) throw new IllegalStateException("Missing travellersGogglesZoom");
            boolean ok = false;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && "getData".equals(mi.name)) {
                    AbstractInsnNode getAtt = prevReal(mi);
                    AbstractInsnNode cast = nextReal(mi);
                    AbstractInsnNode unbox = nextReal(cast);
                    if (getAtt instanceof FieldInsnNode && cast instanceof TypeInsnNode
                            && unbox instanceof MethodInsnNode ub && "booleanValue".equals(ub.name)) {
                        mn.instructions.insertBefore(getAtt, new MethodInsnNode(INVOKESTATIC, cn.name,
                                "oalgo$isUsingGogglesZoom", "(Lnet/minecraft/world/entity/LivingEntity;)Z", false));
                        removeRange(mn.instructions, getAtt, unbox);
                        ok = true;
                        break;
                    }
                }
            }
            if (!ok) throw new IllegalStateException("Missing getData anchor in travellersGogglesZoom");

            MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                    "oalgo$isUsingGogglesZoom", "(Lnet/minecraft/world/entity/LivingEntity;)Z", null, null);
            LabelNode lFalse = new LabelNode();
            h.instructions.add(new VarInsnNode(ALOAD, 0));
            h.instructions.add(new FieldInsnNode(GETSTATIC, "twilightforest/init/TFDataAttachments",
                    "IS_USING_GOGGLES_ZOOM_MODIFIER", "Lnet/neoforged/neoforge/registries/DeferredHolder;"));
            h.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/entity/LivingEntity",
                    "getExistingDataOrNull", "(Ljava/util/function/Supplier;)Ljava/lang/Object;", false));
            h.instructions.add(new TypeInsnNode(CHECKCAST, "java/lang/Boolean"));
            h.instructions.add(new VarInsnNode(ASTORE, 1));
            h.instructions.add(new VarInsnNode(ALOAD, 1));
            h.instructions.add(new JumpInsnNode(IFNULL, lFalse));
            h.instructions.add(new VarInsnNode(ALOAD, 1));
            h.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
            h.instructions.add(new InsnNode(IRETURN));
            h.instructions.add(lFalse);
            h.instructions.add(new FrameNode(F_FULL, 2, new Object[]{
                    "net/minecraft/world/entity/LivingEntity", "java/lang/Boolean"
            }, 0, new Object[]{}));
            h.instructions.add(new InsnNode(ICONST_0));
            h.instructions.add(new InsnNode(IRETURN));
            cn.methods.add(h);
        }

        // 7. travellersGearAutoRepair: indexed armor loop + lazy getExistingDataOrNull(LAST_DAMAGE_ARMOR_TIME)
        {
            MethodNode mn = findMethod(cn, "travellersGearAutoRepair", "(Lnet/minecraft/world/entity/LivingEntity;)V");
            if (mn == null) throw new IllegalStateException("Missing travellersGearAutoRepair");
            // Locals: 0=entity, 1=slots(List), 2=checkedCooldown(Z), 3=i, 4=n, 5=stack, 6=prob(Float), 7=lvl, 8-9=chance, 10=lastObj(Long)
            InsnList il = new InsnList();
            LabelNode lLoop = new LabelNode();
            LabelNode lChecked = new LabelNode();
            LabelNode lLastZero = new LabelNode();
            LabelNode lHaveLast = new LabelNode();
            LabelNode lNext = new LabelNode();
            LabelNode lDone = new LabelNode();

            il.add(new FieldInsnNode(GETSTATIC, "net/minecraft/world/entity/EquipmentSlotGroup",
                    "ARMOR", "Lnet/minecraft/world/entity/EquipmentSlotGroup;"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/entity/EquipmentSlotGroup",
                    "slots", "()Ljava/util/List;", false));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 2));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 3));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            il.add(new VarInsnNode(ISTORE, 4));

            Object[] fLoop = {
                    "net/minecraft/world/entity/LivingEntity", "java/util/List", INTEGER, INTEGER, INTEGER
            };
            Object[] fItem = {
                    "net/minecraft/world/entity/LivingEntity", "java/util/List", INTEGER, INTEGER, INTEGER,
                    "net/minecraft/world/item/ItemStack", "java/lang/Float"
            };
            Object[] fLast = {
                    "net/minecraft/world/entity/LivingEntity", "java/util/List", INTEGER, INTEGER, INTEGER,
                    "net/minecraft/world/item/ItemStack", "java/lang/Float", TOP, TOP, TOP, "java/lang/Long"
            };

            il.add(lLoop);
            il.add(new FrameNode(F_FULL, fLoop.length, fLoop, 0, new Object[]{}));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new JumpInsnNode(IF_ICMPGE, lDone));

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, "net/minecraft/world/entity/EquipmentSlot"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/entity/LivingEntity",
                    "getItemBySlot", "(Lnet/minecraft/world/entity/EquipmentSlot;)Lnet/minecraft/world/item/ItemStack;", false));
            il.add(new VarInsnNode(ASTORE, 5));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(IFNE, lNext));

            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new FieldInsnNode(GETSTATIC, "twilightforest/init/TFDataComponents",
                    "AUTO_REPAIR_PROBABILITY", "Lnet/neoforged/neoforge/registries/DeferredHolder;"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack",
                    "get", "(Ljava/util/function/Supplier;)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, "java/lang/Float"));
            il.add(new VarInsnNode(ASTORE, 6));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new JumpInsnNode(IFNULL, lNext));

            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new JumpInsnNode(IFNE, lChecked));
            il.add(new InsnNode(ICONST_1));
            il.add(new VarInsnNode(ISTORE, 2));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETSTATIC, "twilightforest/init/TFDataAttachments",
                    "LAST_DAMAGE_ARMOR_TIME", "Lnet/neoforged/neoforge/registries/DeferredHolder;"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/entity/LivingEntity",
                    "getExistingDataOrNull", "(Ljava/util/function/Supplier;)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, "java/lang/Long"));
            il.add(new VarInsnNode(ASTORE, 10));
            il.add(new VarInsnNode(ALOAD, 10));
            il.add(new JumpInsnNode(IFNULL, lLastZero));
            il.add(new VarInsnNode(ALOAD, 10));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Long", "longValue", "()J", false));
            il.add(new JumpInsnNode(GOTO, lHaveLast));

            il.add(lLastZero);
            il.add(new FrameNode(F_FULL, fLast.length, fLast, 0, new Object[]{}));
            il.add(new InsnNode(LCONST_0));

            il.add(lHaveLast);
            il.add(new FrameNode(F_FULL, fLast.length, fLast, 1, new Object[]{LONG}));
            il.add(new VarInsnNode(LSTORE, 8));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/entity/LivingEntity",
                    "level", "()Lnet/minecraft/world/level/Level;", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getGameTime", "()J", false));
            il.add(new VarInsnNode(LLOAD, 8));
            il.add(new InsnNode(LSUB));
            il.add(new LdcInsnNode(200L));
            il.add(new InsnNode(LCMP));
            il.add(new JumpInsnNode(IFGT, lChecked));
            il.add(new InsnNode(RETURN));

            il.add(lChecked);
            il.add(new FrameNode(F_FULL, fItem.length, fItem, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new FieldInsnNode(GETSTATIC, "twilightforest/init/custom/TravellersModifiersManager",
                    "AUTO_REPAIR_MODIFIER", "Lnet/minecraft/resources/ResourceKey;"));
            il.add(new MethodInsnNode(INVOKESTATIC, "twilightforest/init/custom/TravellersModifiersManager",
                    "isModifierActive", "(Lnet/minecraft/world/entity/Entity;Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/resources/ResourceKey;)Z", false));
            il.add(new JumpInsnNode(IFEQ, lNext));

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/entity/LivingEntity",
                    "level", "()Lnet/minecraft/world/level/Level;", false));
            il.add(new VarInsnNode(ASTORE, 7));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Float", "floatValue", "()F", false));
            il.add(new InsnNode(F2D));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/entity/LivingEntity",
                    "blockPosition", "()Lnet/minecraft/core/BlockPos;", false));
            il.add(new MethodInsnNode(INVOKESTATIC, cn.name, "getAutoRepairChance",
                    "(DLnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)D", false));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/level/Level",
                    "getRandom", "()Lnet/minecraft/util/RandomSource;", false));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "net/minecraft/util/RandomSource", "nextFloat", "()F", true));
            il.add(new InsnNode(F2D));
            il.add(new InsnNode(DCMPL));
            il.add(new JumpInsnNode(IFLE, lNext));

            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "getDamageValue", "()I", false));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(ISUB));
            il.add(new InsnNode(ICONST_0));
            il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "setDamageValue", "(I)V", false));

            il.add(lNext);
            il.add(new FrameNode(F_FULL, fLoop.length, fLoop, 0, new Object[]{}));
            il.add(new IincInsnNode(3, 1));
            il.add(new JumpInsnNode(GOTO, lLoop));

            il.add(lDone);
            il.add(new FrameNode(F_FULL, fLoop.length, fLoop, 0, new Object[]{}));
            il.add(new InsnNode(RETURN));

            mn.instructions = il;
            mn.tryCatchBlocks = new ArrayList<>();
            mn.localVariables = null;
        }

        // 8. travellersBootsStraightAhead: skip Double.valueOf(1.0) & isModifierActive when mult == null
        {
            MethodNode mn = findMethod(cn, "travellersBootsStraightAhead", "(Lnet/minecraft/world/entity/LivingEntity;)V");
            if (mn == null) throw new IllegalStateException("Missing travellersBootsStraightAhead");
            // Locals: 0=entity, 1=feet, 2=mult(Double), 3=attr(AttributeInstance), 4=active(Z)
            InsnList il = new InsnList();
            LabelNode lHasAttr = new LabelNode();
            LabelNode lHasMult = new LabelNode();
            LabelNode lNotActive = new LabelNode();
            LabelNode lSetActive = new LabelNode();
            LabelNode lRemove = new LabelNode();
            LabelNode lDone = new LabelNode();

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETSTATIC, "net/minecraft/world/entity/EquipmentSlot", "FEET", "Lnet/minecraft/world/entity/EquipmentSlot;"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/entity/LivingEntity",
                    "getItemBySlot", "(Lnet/minecraft/world/entity/EquipmentSlot;)Lnet/minecraft/world/item/ItemStack;", false));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new FieldInsnNode(GETSTATIC, "twilightforest/init/TFDataComponents",
                    "STRAIGHT_AHEAD_MULTIPLIER", "Lnet/neoforged/neoforge/registries/DeferredHolder;"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack",
                    "get", "(Ljava/util/function/Supplier;)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, "java/lang/Double"));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/entity/LivingEntity",
                    "getAttributes", "()Lnet/minecraft/world/entity/ai/attributes/AttributeMap;", false));
            il.add(new FieldInsnNode(GETSTATIC, "net/minecraft/world/entity/ai/attributes/Attributes",
                    "MOVEMENT_SPEED", "Lnet/minecraft/core/Holder;"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/entity/ai/attributes/AttributeMap",
                    "getInstance", "(Lnet/minecraft/core/Holder;)Lnet/minecraft/world/entity/ai/attributes/AttributeInstance;", false));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new JumpInsnNode(IFNONNULL, lHasAttr));
            il.add(new InsnNode(RETURN));

            Object[] fAttr = {
                    "net/minecraft/world/entity/LivingEntity",
                    "net/minecraft/world/item/ItemStack",
                    "java/lang/Double",
                    "net/minecraft/world/entity/ai/attributes/AttributeInstance"
            };
            Object[] fActive = {
                    "net/minecraft/world/entity/LivingEntity",
                    "net/minecraft/world/item/ItemStack",
                    "java/lang/Double",
                    "net/minecraft/world/entity/ai/attributes/AttributeInstance",
                    INTEGER
            };

            il.add(lHasAttr);
            il.add(new FrameNode(F_FULL, fAttr.length, fAttr, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new JumpInsnNode(IFNONNULL, lHasMult));
            // mult == null -> fast cleanup only if modifier is still attached
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new FieldInsnNode(GETSTATIC, "twilightforest/init/TFAttributeModifiers",
                    "STRAIGHT_AHEAD_ATTRIBUTE_MODIFIER_LOCATION", "Lnet/minecraft/resources/Identifier;"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/entity/ai/attributes/AttributeInstance",
                    "hasModifier", "(Lnet/minecraft/resources/Identifier;)Z", false));
            il.add(new JumpInsnNode(IFEQ, lDone));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new FieldInsnNode(GETSTATIC, "twilightforest/init/TFAttributeModifiers",
                    "STRAIGHT_AHEAD_ATTRIBUTE_MODIFIER_LOCATION", "Lnet/minecraft/resources/Identifier;"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/entity/ai/attributes/AttributeInstance",
                    "removeModifier", "(Lnet/minecraft/resources/Identifier;)Z", false));
            il.add(new InsnNode(POP));
            il.add(new InsnNode(RETURN));

            il.add(lHasMult);
            il.add(new FrameNode(F_FULL, fAttr.length, fAttr, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Double", "doubleValue", "()D", false));
            il.add(new InsnNode(DCONST_1));
            il.add(new InsnNode(DCMPL));
            il.add(new JumpInsnNode(IFEQ, lNotActive));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new FieldInsnNode(GETSTATIC, "twilightforest/init/custom/TravellersModifiersManager",
                    "STRAIGHT_AHEAD_MODIFIER", "Lnet/minecraft/resources/ResourceKey;"));
            il.add(new MethodInsnNode(INVOKESTATIC, "twilightforest/init/custom/TravellersModifiersManager",
                    "isModifierActive", "(Lnet/minecraft/world/entity/Entity;Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/resources/ResourceKey;)Z", false));
            il.add(new JumpInsnNode(IFEQ, lNotActive));
            il.add(new InsnNode(ICONST_1));
            il.add(new JumpInsnNode(GOTO, lSetActive));

            il.add(lNotActive);
            il.add(new FrameNode(F_FULL, fAttr.length, fAttr, 0, new Object[]{}));
            il.add(new InsnNode(ICONST_0));

            il.add(lSetActive);
            il.add(new FrameNode(F_FULL, fAttr.length, fAttr, 1, new Object[]{INTEGER}));
            il.add(new VarInsnNode(ISTORE, 4));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new FieldInsnNode(GETSTATIC, "twilightforest/init/TFAttributeModifiers",
                    "STRAIGHT_AHEAD_ATTRIBUTE_MODIFIER_LOCATION", "Lnet/minecraft/resources/Identifier;"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/entity/ai/attributes/AttributeInstance",
                    "hasModifier", "(Lnet/minecraft/resources/Identifier;)Z", false));
            il.add(new JumpInsnNode(IF_ICMPEQ, lDone));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new JumpInsnNode(IFEQ, lRemove));

            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new TypeInsnNode(NEW, "net/minecraft/world/entity/ai/attributes/AttributeModifier"));
            il.add(new InsnNode(DUP));
            il.add(new FieldInsnNode(GETSTATIC, "twilightforest/init/TFAttributeModifiers",
                    "STRAIGHT_AHEAD_ATTRIBUTE_MODIFIER_LOCATION", "Lnet/minecraft/resources/Identifier;"));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Double", "doubleValue", "()D", false));
            il.add(new InsnNode(DCONST_1));
            il.add(new InsnNode(DSUB));
            il.add(new FieldInsnNode(GETSTATIC, "net/minecraft/world/entity/ai/attributes/AttributeModifier$Operation",
                    "ADD_MULTIPLIED_TOTAL", "Lnet/minecraft/world/entity/ai/attributes/AttributeModifier$Operation;"));
            il.add(new MethodInsnNode(INVOKESPECIAL, "net/minecraft/world/entity/ai/attributes/AttributeModifier",
                    "<init>", "(Lnet/minecraft/resources/Identifier;DLnet/minecraft/world/entity/ai/attributes/AttributeModifier$Operation;)V", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/entity/ai/attributes/AttributeInstance",
                    "addOrUpdateTransientModifier", "(Lnet/minecraft/world/entity/ai/attributes/AttributeModifier;)V", false));
            il.add(new InsnNode(RETURN));

            il.add(lRemove);
            il.add(new FrameNode(F_FULL, fActive.length, fActive, 0, new Object[]{}));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new FieldInsnNode(GETSTATIC, "twilightforest/init/TFAttributeModifiers",
                    "STRAIGHT_AHEAD_ATTRIBUTE_MODIFIER_LOCATION", "Lnet/minecraft/resources/Identifier;"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/entity/ai/attributes/AttributeInstance",
                    "removeModifier", "(Lnet/minecraft/resources/Identifier;)Z", false));
            il.add(new InsnNode(POP));

            il.add(lDone);
            il.add(new FrameNode(F_FULL, fAttr.length, fAttr, 0, new Object[]{}));
            il.add(new InsnNode(RETURN));

            mn.instructions = il;
            mn.tryCatchBlocks = new ArrayList<>();
            mn.localVariables = null;
        }

        addMarker(cn, "oalgo$s50TravellersHotspotOpt");
        return true;
    }

    // -------------------------------------------------------------------------
    // Shared helper: emit boolean-property bitmask accumulation for getShape caches
    // -------------------------------------------------------------------------
    static void emitBoolPropBit(InsnList il, String owner, String propField, int bitMask, int maskLocal, Object[] frameLocals) {
        LabelNode lSkip = new LabelNode();
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new FieldInsnNode(GETSTATIC, owner, propField, "Lnet/minecraft/world/level/block/state/properties/BooleanProperty;"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState",
                "getValue", "(Lnet/minecraft/world/level/block/state/properties/Property;)Ljava/lang/Comparable;", false));
        il.add(new TypeInsnNode(CHECKCAST, "java/lang/Boolean"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
        il.add(new JumpInsnNode(IFEQ, lSkip));
        il.add(new VarInsnNode(ILOAD, maskLocal));
        il.add(new IntInsnNode(BIPUSH, bitMask));
        il.add(new InsnNode(IOR));
        il.add(new VarInsnNode(ISTORE, maskLocal));
        il.add(lSkip);
        il.add(new FrameNode(F_FULL, frameLocals.length, frameLocals, 0, new Object[]{}));
    }

    // -------------------------------------------------------------------------
    // TwilightForest: ThornsBlock.getShape 6-bit VoxelShape[64] cache
    // -------------------------------------------------------------------------
    static boolean patchTfThornsShapeCache(ClassNode cn) {
        if (hasField(cn, "oalgo$SHAPE_CACHE")) return false;
        String desc = "(Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/world/level/BlockGetter;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/phys/shapes/CollisionContext;)Lnet/minecraft/world/phys/shapes/VoxelShape;";
        MethodNode mn = findMethod(cn, "getShape", desc);
        if (mn == null) throw new IllegalStateException("Missing ThornsBlock.getShape");

        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE | ACC_SYNTHETIC,
                "oalgo$SHAPE_CACHE", "[Lnet/minecraft/world/phys/shapes/VoxelShape;", null, null));

        InsnList il = new InsnList();
        Object[] fl = {
                cn.name, "net/minecraft/world/level/block/state/BlockState",
                "net/minecraft/world/level/BlockGetter", "net/minecraft/core/BlockPos",
                "net/minecraft/world/phys/shapes/CollisionContext", INTEGER
        };
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 5));
        emitBoolPropBit(il, cn.name, "DOWN", 1, 5, fl);
        emitBoolPropBit(il, cn.name, "UP", 2, 5, fl);
        emitBoolPropBit(il, cn.name, "NORTH", 4, 5, fl);
        emitBoolPropBit(il, cn.name, "SOUTH", 8, 5, fl);
        emitBoolPropBit(il, cn.name, "WEST", 16, 5, fl);
        emitBoolPropBit(il, cn.name, "EAST", 32, 5, fl);
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$getCachedShape",
                "(I)Lnet/minecraft/world/phys/shapes/VoxelShape;", false));
        il.add(new InsnNode(ARETURN));
        mn.instructions = il;
        mn.tryCatchBlocks = new ArrayList<>();
        mn.localVariables = null;

        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                "oalgo$getCachedShape", "(I)Lnet/minecraft/world/phys/shapes/VoxelShape;", null, null);
        InsnList hi = h.instructions;
        LabelNode lHasCache = new LabelNode();
        LabelNode lCompute = new LabelNode();
        Object[] fh1 = {INTEGER, "[Lnet/minecraft/world/phys/shapes/VoxelShape;"};
        Object[] fh2 = {INTEGER, "[Lnet/minecraft/world/phys/shapes/VoxelShape;", "net/minecraft/world/phys/shapes/VoxelShape"};

        hi.add(new FieldInsnNode(GETSTATIC, cn.name, "oalgo$SHAPE_CACHE", "[Lnet/minecraft/world/phys/shapes/VoxelShape;"));
        hi.add(new VarInsnNode(ASTORE, 1));
        hi.add(new VarInsnNode(ALOAD, 1));
        hi.add(new JumpInsnNode(IFNONNULL, lHasCache));
        hi.add(new IntInsnNode(BIPUSH, 64));
        hi.add(new TypeInsnNode(ANEWARRAY, "net/minecraft/world/phys/shapes/VoxelShape"));
        hi.add(new InsnNode(DUP));
        hi.add(new FieldInsnNode(PUTSTATIC, cn.name, "oalgo$SHAPE_CACHE", "[Lnet/minecraft/world/phys/shapes/VoxelShape;"));
        hi.add(new VarInsnNode(ASTORE, 1));

        hi.add(lHasCache);
        hi.add(new FrameNode(F_FULL, fh1.length, fh1, 0, new Object[]{}));
        hi.add(new VarInsnNode(ALOAD, 1));
        hi.add(new VarInsnNode(ILOAD, 0));
        hi.add(new InsnNode(AALOAD));
        hi.add(new VarInsnNode(ASTORE, 2));
        hi.add(new VarInsnNode(ALOAD, 2));
        hi.add(new JumpInsnNode(IFNULL, lCompute));
        hi.add(new VarInsnNode(ALOAD, 2));
        hi.add(new InsnNode(ARETURN));

        hi.add(lCompute);
        hi.add(new FrameNode(F_FULL, fh2.length, fh2, 0, new Object[]{}));
        hi.add(new FieldInsnNode(GETSTATIC, cn.name, "BASE_SHAPE", "Lnet/minecraft/world/phys/shapes/VoxelShape;"));
        hi.add(new VarInsnNode(ASTORE, 2));
        String[] shapeFields = {"DOWN_SHAPE", "UP_SHAPE", "NORTH_SHAPE", "SOUTH_SHAPE", "WEST_SHAPE", "EAST_SHAPE"};
        int[] bits = {1, 2, 4, 8, 16, 32};
        for (int i = 0; i < shapeFields.length; i++) {
            LabelNode lSkip = new LabelNode();
            hi.add(new VarInsnNode(ILOAD, 0));
            hi.add(new IntInsnNode(BIPUSH, bits[i]));
            hi.add(new InsnNode(IAND));
            hi.add(new JumpInsnNode(IFEQ, lSkip));
            hi.add(new VarInsnNode(ALOAD, 2));
            hi.add(new FieldInsnNode(GETSTATIC, cn.name, shapeFields[i], "Lnet/minecraft/world/phys/shapes/VoxelShape;"));
            hi.add(new MethodInsnNode(INVOKESTATIC, "net/minecraft/world/phys/shapes/Shapes", "or",
                    "(Lnet/minecraft/world/phys/shapes/VoxelShape;Lnet/minecraft/world/phys/shapes/VoxelShape;)Lnet/minecraft/world/phys/shapes/VoxelShape;", false));
            hi.add(new VarInsnNode(ASTORE, 2));
            hi.add(lSkip);
            hi.add(new FrameNode(F_FULL, fh2.length, fh2, 0, new Object[]{}));
        }
        hi.add(new VarInsnNode(ALOAD, 1));
        hi.add(new VarInsnNode(ILOAD, 0));
        hi.add(new VarInsnNode(ALOAD, 2));
        hi.add(new InsnNode(AASTORE));
        hi.add(new VarInsnNode(ALOAD, 2));
        hi.add(new InsnNode(ARETURN));
        cn.methods.add(h);
        return true;
    }

    // -------------------------------------------------------------------------
    // TwilightForest: WroughtIronFenceBlock.getShape 48-entry VoxelShape cache
    // -------------------------------------------------------------------------
    static boolean patchTfWroughtIronFenceShapeCache(ClassNode cn) {
        if (hasField(cn, "oalgo$SHAPE_CACHE")) return false;
        String desc = "(Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/world/level/BlockGetter;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/phys/shapes/CollisionContext;)Lnet/minecraft/world/phys/shapes/VoxelShape;";
        MethodNode mn = findMethod(cn, "getShape", desc);
        if (mn == null) throw new IllegalStateException("Missing WroughtIronFenceBlock.getShape");

        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE | ACC_SYNTHETIC,
                "oalgo$SHAPE_CACHE", "[Lnet/minecraft/world/phys/shapes/VoxelShape;", null, null));

        // Locals: 0..4 params, 5=idx, 6=post
        InsnList il = new InsnList();
        Object[] fl = {
                cn.name, "net/minecraft/world/level/block/state/BlockState",
                "net/minecraft/world/level/BlockGetter", "net/minecraft/core/BlockPos",
                "net/minecraft/world/phys/shapes/CollisionContext", INTEGER, "java/lang/Comparable"
        };
        LabelNode lPostDone = new LabelNode();
        LabelNode lPostNotCapped = new LabelNode();

        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 5));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new FieldInsnNode(GETSTATIC, cn.name, "POST", "Lnet/minecraft/world/level/block/state/properties/EnumProperty;"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState",
                "getValue", "(Lnet/minecraft/world/level/block/state/properties/Property;)Ljava/lang/Comparable;", false));
        il.add(new VarInsnNode(ASTORE, 6));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new FieldInsnNode(GETSTATIC, "twilightforest/block/WroughtIronFenceBlock$PostState",
                "NONE", "Ltwilightforest/block/WroughtIronFenceBlock$PostState;"));
        il.add(new JumpInsnNode(IF_ACMPEQ, lPostDone));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new FieldInsnNode(GETSTATIC, "twilightforest/block/WroughtIronFenceBlock$PostState",
                "CAPPED", "Ltwilightforest/block/WroughtIronFenceBlock$PostState;"));
        il.add(new JumpInsnNode(IF_ACMPNE, lPostNotCapped));
        il.add(new IntInsnNode(BIPUSH, 32));
        il.add(new VarInsnNode(ISTORE, 5));
        il.add(new JumpInsnNode(GOTO, lPostDone));

        il.add(lPostNotCapped);
        il.add(new FrameNode(F_FULL, fl.length, fl, 0, new Object[]{}));
        il.add(new IntInsnNode(BIPUSH, 16));
        il.add(new VarInsnNode(ISTORE, 5));

        il.add(lPostDone);
        il.add(new FrameNode(F_FULL, fl.length, fl, 0, new Object[]{}));

        String[] fenceProps = {"NORTH_FENCE", "SOUTH_FENCE", "WEST_FENCE", "EAST_FENCE"};
        int[] bits = {1, 2, 4, 8};
        for (int i = 0; i < fenceProps.length; i++) {
            LabelNode lSkip = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new FieldInsnNode(GETSTATIC, cn.name, fenceProps[i], "Lnet/minecraft/world/level/block/state/properties/EnumProperty;"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState",
                    "getValue", "(Lnet/minecraft/world/level/block/state/properties/Property;)Ljava/lang/Comparable;", false));
            il.add(new FieldInsnNode(GETSTATIC, "twilightforest/block/WroughtIronFenceBlock$FenceSide",
                    "NONE", "Ltwilightforest/block/WroughtIronFenceBlock$FenceSide;"));
            il.add(new JumpInsnNode(IF_ACMPEQ, lSkip));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new IntInsnNode(BIPUSH, bits[i]));
            il.add(new InsnNode(IOR));
            il.add(new VarInsnNode(ISTORE, 5));
            il.add(lSkip);
            il.add(new FrameNode(F_FULL, fl.length, fl, 0, new Object[]{}));
        }
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$getCachedShape",
                "(I)Lnet/minecraft/world/phys/shapes/VoxelShape;", false));
        il.add(new InsnNode(ARETURN));
        mn.instructions = il;
        mn.tryCatchBlocks = new ArrayList<>();
        mn.localVariables = null;

        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                "oalgo$getCachedShape", "(I)Lnet/minecraft/world/phys/shapes/VoxelShape;", null, null);
        InsnList hi = h.instructions;
        LabelNode lHasCache = new LabelNode();
        LabelNode lCompute = new LabelNode();
        LabelNode lNoPost = new LabelNode();
        LabelNode lNotEmpty = new LabelNode();
        Object[] fh1 = {INTEGER, "[Lnet/minecraft/world/phys/shapes/VoxelShape;"};
        Object[] fh2 = {INTEGER, "[Lnet/minecraft/world/phys/shapes/VoxelShape;", "net/minecraft/world/phys/shapes/VoxelShape"};

        hi.add(new FieldInsnNode(GETSTATIC, cn.name, "oalgo$SHAPE_CACHE", "[Lnet/minecraft/world/phys/shapes/VoxelShape;"));
        hi.add(new VarInsnNode(ASTORE, 1));
        hi.add(new VarInsnNode(ALOAD, 1));
        hi.add(new JumpInsnNode(IFNONNULL, lHasCache));
        hi.add(new IntInsnNode(BIPUSH, 48));
        hi.add(new TypeInsnNode(ANEWARRAY, "net/minecraft/world/phys/shapes/VoxelShape"));
        hi.add(new InsnNode(DUP));
        hi.add(new FieldInsnNode(PUTSTATIC, cn.name, "oalgo$SHAPE_CACHE", "[Lnet/minecraft/world/phys/shapes/VoxelShape;"));
        hi.add(new VarInsnNode(ASTORE, 1));

        hi.add(lHasCache);
        hi.add(new FrameNode(F_FULL, fh1.length, fh1, 0, new Object[]{}));
        hi.add(new VarInsnNode(ALOAD, 1));
        hi.add(new VarInsnNode(ILOAD, 0));
        hi.add(new InsnNode(AALOAD));
        hi.add(new VarInsnNode(ASTORE, 2));
        hi.add(new VarInsnNode(ALOAD, 2));
        hi.add(new JumpInsnNode(IFNULL, lCompute));
        hi.add(new VarInsnNode(ALOAD, 2));
        hi.add(new InsnNode(ARETURN));

        hi.add(lCompute);
        hi.add(new FrameNode(F_FULL, fh2.length, fh2, 0, new Object[]{}));
        hi.add(new MethodInsnNode(INVOKESTATIC, "net/minecraft/world/phys/shapes/Shapes", "empty",
                "()Lnet/minecraft/world/phys/shapes/VoxelShape;", false));
        hi.add(new VarInsnNode(ASTORE, 2));

        // postIdx = idx >> 4 (0=NONE, 1=POST, 2=CAPPED)
        hi.add(new VarInsnNode(ILOAD, 0));
        hi.add(new InsnNode(ICONST_4));
        hi.add(new InsnNode(ISHR));
        hi.add(new JumpInsnNode(IFEQ, lNoPost));
        hi.add(new FieldInsnNode(GETSTATIC, cn.name, "POST_SHAPE", "Lnet/minecraft/world/phys/shapes/VoxelShape;"));
        hi.add(new VarInsnNode(ASTORE, 2));
        hi.add(new VarInsnNode(ILOAD, 0));
        hi.add(new InsnNode(ICONST_4));
        hi.add(new InsnNode(ISHR));
        hi.add(new InsnNode(ICONST_2));
        hi.add(new JumpInsnNode(IF_ICMPNE, lNoPost));
        hi.add(new VarInsnNode(ALOAD, 2));
        hi.add(new FieldInsnNode(GETSTATIC, cn.name, "FINIAL_SHAPE", "Lnet/minecraft/world/phys/shapes/VoxelShape;"));
        hi.add(new MethodInsnNode(INVOKESTATIC, "net/minecraft/world/phys/shapes/Shapes", "or",
                "(Lnet/minecraft/world/phys/shapes/VoxelShape;Lnet/minecraft/world/phys/shapes/VoxelShape;)Lnet/minecraft/world/phys/shapes/VoxelShape;", false));
        hi.add(new VarInsnNode(ASTORE, 2));

        hi.add(lNoPost);
        hi.add(new FrameNode(F_FULL, fh2.length, fh2, 0, new Object[]{}));
        String[] sideShapes = {"NORTH_SHAPE", "SOUTH_SHAPE", "WEST_SHAPE", "EAST_SHAPE"};
        for (int i = 0; i < sideShapes.length; i++) {
            LabelNode lSkip = new LabelNode();
            hi.add(new VarInsnNode(ILOAD, 0));
            hi.add(new IntInsnNode(BIPUSH, bits[i]));
            hi.add(new InsnNode(IAND));
            hi.add(new JumpInsnNode(IFEQ, lSkip));
            hi.add(new VarInsnNode(ALOAD, 2));
            hi.add(new FieldInsnNode(GETSTATIC, cn.name, sideShapes[i], "Lnet/minecraft/world/phys/shapes/VoxelShape;"));
            hi.add(new MethodInsnNode(INVOKESTATIC, "net/minecraft/world/phys/shapes/Shapes", "or",
                    "(Lnet/minecraft/world/phys/shapes/VoxelShape;Lnet/minecraft/world/phys/shapes/VoxelShape;)Lnet/minecraft/world/phys/shapes/VoxelShape;", false));
            hi.add(new VarInsnNode(ASTORE, 2));
            hi.add(lSkip);
            hi.add(new FrameNode(F_FULL, fh2.length, fh2, 0, new Object[]{}));
        }
        hi.add(new VarInsnNode(ALOAD, 2));
        hi.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/phys/shapes/VoxelShape", "isEmpty", "()Z", false));
        hi.add(new JumpInsnNode(IFEQ, lNotEmpty));
        hi.add(new MethodInsnNode(INVOKESTATIC, "net/minecraft/world/phys/shapes/Shapes", "block",
                "()Lnet/minecraft/world/phys/shapes/VoxelShape;", false));
        hi.add(new VarInsnNode(ASTORE, 2));

        hi.add(lNotEmpty);
        hi.add(new FrameNode(F_FULL, fh2.length, fh2, 0, new Object[]{}));
        hi.add(new VarInsnNode(ALOAD, 1));
        hi.add(new VarInsnNode(ILOAD, 0));
        hi.add(new VarInsnNode(ALOAD, 2));
        hi.add(new InsnNode(AASTORE));
        hi.add(new VarInsnNode(ALOAD, 2));
        hi.add(new InsnNode(ARETURN));
        cn.methods.add(h);
        return true;
    }

    // -------------------------------------------------------------------------
    // TwilightForest: RopeBlock.{getShape,getCollisionShape} 8-entry VoxelShape cache
    // -------------------------------------------------------------------------
    static boolean patchTfRopeShapeCache(ClassNode cn) {
        if (hasField(cn, "oalgo$SHAPE_CACHE")) return false;
        String desc = "(Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/world/level/BlockGetter;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/phys/shapes/CollisionContext;)Lnet/minecraft/world/phys/shapes/VoxelShape;";
        MethodNode mnShape = findMethod(cn, "getShape", desc);
        MethodNode mnCol = findMethod(cn, "getCollisionShape", desc);
        if (mnShape == null || mnCol == null) throw new IllegalStateException("Missing RopeBlock.getShape/getCollisionShape");

        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE | ACC_SYNTHETIC,
                "oalgo$SHAPE_CACHE", "[Lnet/minecraft/world/phys/shapes/VoxelShape;", null, null));

        Object[] fl = {
                cn.name, "net/minecraft/world/level/block/state/BlockState",
                "net/minecraft/world/level/BlockGetter", "net/minecraft/core/BlockPos",
                "net/minecraft/world/phys/shapes/CollisionContext", INTEGER
        };

        // getShape
        InsnList il = new InsnList();
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 5));
        emitBoolPropBit(il, cn.name, "X", 1, 5, fl);
        emitBoolPropBit(il, cn.name, "Y", 2, 5, fl);
        emitBoolPropBit(il, cn.name, "Z", 4, 5, fl);
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$getCachedShape",
                "(I)Lnet/minecraft/world/phys/shapes/VoxelShape;", false));
        il.add(new InsnNode(ARETURN));
        mnShape.instructions = il;
        mnShape.tryCatchBlocks = new ArrayList<>();
        mnShape.localVariables = null;

        // getCollisionShape (reuses slots 0, 1, 4, 5 of the exact same VoxelShape[8] cache)
        InsnList ic = new InsnList();
        LabelNode lSkipX = new LabelNode();
        LabelNode lSkipZ = new LabelNode();
        ic.add(new InsnNode(ICONST_0));
        ic.add(new VarInsnNode(ISTORE, 5));

        ic.add(new VarInsnNode(ALOAD, 1));
        ic.add(new FieldInsnNode(GETSTATIC, cn.name, "X", "Lnet/minecraft/world/level/block/state/properties/BooleanProperty;"));
        ic.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState",
                "getValue", "(Lnet/minecraft/world/level/block/state/properties/Property;)Ljava/lang/Comparable;", false));
        ic.add(new TypeInsnNode(CHECKCAST, "java/lang/Boolean"));
        ic.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
        ic.add(new JumpInsnNode(IFEQ, lSkipX));
        ic.add(new VarInsnNode(ALOAD, 4));
        ic.add(new FieldInsnNode(GETSTATIC, cn.name, "X_SHAPE", "Lnet/minecraft/world/phys/shapes/VoxelShape;"));
        ic.add(new VarInsnNode(ALOAD, 3));
        ic.add(new InsnNode(ICONST_0));
        ic.add(new MethodInsnNode(INVOKEINTERFACE, "net/minecraft/world/phys/shapes/CollisionContext",
                "isAbove", "(Lnet/minecraft/world/phys/shapes/VoxelShape;Lnet/minecraft/core/BlockPos;Z)Z", true));
        ic.add(new JumpInsnNode(IFEQ, lSkipX));
        ic.add(new VarInsnNode(ALOAD, 4));
        ic.add(new MethodInsnNode(INVOKEINTERFACE, "net/minecraft/world/phys/shapes/CollisionContext",
                "isDescending", "()Z", true));
        ic.add(new JumpInsnNode(IFNE, lSkipX));
        ic.add(new InsnNode(ICONST_1));
        ic.add(new VarInsnNode(ISTORE, 5));

        ic.add(lSkipX);
        ic.add(new FrameNode(F_FULL, fl.length, fl, 0, new Object[]{}));
        ic.add(new VarInsnNode(ALOAD, 1));
        ic.add(new FieldInsnNode(GETSTATIC, cn.name, "Z", "Lnet/minecraft/world/level/block/state/properties/BooleanProperty;"));
        ic.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState",
                "getValue", "(Lnet/minecraft/world/level/block/state/properties/Property;)Ljava/lang/Comparable;", false));
        ic.add(new TypeInsnNode(CHECKCAST, "java/lang/Boolean"));
        ic.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
        ic.add(new JumpInsnNode(IFEQ, lSkipZ));
        ic.add(new VarInsnNode(ALOAD, 4));
        ic.add(new FieldInsnNode(GETSTATIC, cn.name, "Z_SHAPE", "Lnet/minecraft/world/phys/shapes/VoxelShape;"));
        ic.add(new VarInsnNode(ALOAD, 3));
        ic.add(new InsnNode(ICONST_0));
        ic.add(new MethodInsnNode(INVOKEINTERFACE, "net/minecraft/world/phys/shapes/CollisionContext",
                "isAbove", "(Lnet/minecraft/world/phys/shapes/VoxelShape;Lnet/minecraft/core/BlockPos;Z)Z", true));
        ic.add(new JumpInsnNode(IFEQ, lSkipZ));
        ic.add(new VarInsnNode(ALOAD, 4));
        ic.add(new MethodInsnNode(INVOKEINTERFACE, "net/minecraft/world/phys/shapes/CollisionContext",
                "isDescending", "()Z", true));
        ic.add(new JumpInsnNode(IFNE, lSkipZ));
        ic.add(new VarInsnNode(ILOAD, 5));
        ic.add(new InsnNode(ICONST_4));
        ic.add(new InsnNode(IOR));
        ic.add(new VarInsnNode(ISTORE, 5));

        ic.add(lSkipZ);
        ic.add(new FrameNode(F_FULL, fl.length, fl, 0, new Object[]{}));
        ic.add(new VarInsnNode(ILOAD, 5));
        ic.add(new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$getCachedShape",
                "(I)Lnet/minecraft/world/phys/shapes/VoxelShape;", false));
        ic.add(new InsnNode(ARETURN));
        mnCol.instructions = ic;
        mnCol.tryCatchBlocks = new ArrayList<>();
        mnCol.localVariables = null;

        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                "oalgo$getCachedShape", "(I)Lnet/minecraft/world/phys/shapes/VoxelShape;", null, null);
        InsnList hi = h.instructions;
        LabelNode lHasCache = new LabelNode();
        LabelNode lCompute = new LabelNode();
        Object[] fh1 = {INTEGER, "[Lnet/minecraft/world/phys/shapes/VoxelShape;"};
        Object[] fh2 = {INTEGER, "[Lnet/minecraft/world/phys/shapes/VoxelShape;", "net/minecraft/world/phys/shapes/VoxelShape"};

        hi.add(new FieldInsnNode(GETSTATIC, cn.name, "oalgo$SHAPE_CACHE", "[Lnet/minecraft/world/phys/shapes/VoxelShape;"));
        hi.add(new VarInsnNode(ASTORE, 1));
        hi.add(new VarInsnNode(ALOAD, 1));
        hi.add(new JumpInsnNode(IFNONNULL, lHasCache));
        hi.add(new IntInsnNode(BIPUSH, 8));
        hi.add(new TypeInsnNode(ANEWARRAY, "net/minecraft/world/phys/shapes/VoxelShape"));
        hi.add(new InsnNode(DUP));
        hi.add(new FieldInsnNode(PUTSTATIC, cn.name, "oalgo$SHAPE_CACHE", "[Lnet/minecraft/world/phys/shapes/VoxelShape;"));
        hi.add(new VarInsnNode(ASTORE, 1));

        hi.add(lHasCache);
        hi.add(new FrameNode(F_FULL, fh1.length, fh1, 0, new Object[]{}));
        hi.add(new VarInsnNode(ALOAD, 1));
        hi.add(new VarInsnNode(ILOAD, 0));
        hi.add(new InsnNode(AALOAD));
        hi.add(new VarInsnNode(ASTORE, 2));
        hi.add(new VarInsnNode(ALOAD, 2));
        hi.add(new JumpInsnNode(IFNULL, lCompute));
        hi.add(new VarInsnNode(ALOAD, 2));
        hi.add(new InsnNode(ARETURN));

        hi.add(lCompute);
        hi.add(new FrameNode(F_FULL, fh2.length, fh2, 0, new Object[]{}));
        hi.add(new MethodInsnNode(INVOKESTATIC, "net/minecraft/world/phys/shapes/Shapes", "empty",
                "()Lnet/minecraft/world/phys/shapes/VoxelShape;", false));
        hi.add(new VarInsnNode(ASTORE, 2));
        String[] axisShapes = {"X_SHAPE", "Y_SHAPE", "Z_SHAPE"};
        int[] bits = {1, 2, 4};
        for (int i = 0; i < axisShapes.length; i++) {
            LabelNode lSkip = new LabelNode();
            hi.add(new VarInsnNode(ILOAD, 0));
            hi.add(new IntInsnNode(BIPUSH, bits[i]));
            hi.add(new InsnNode(IAND));
            hi.add(new JumpInsnNode(IFEQ, lSkip));
            hi.add(new VarInsnNode(ALOAD, 2));
            hi.add(new FieldInsnNode(GETSTATIC, cn.name, axisShapes[i], "Lnet/minecraft/world/phys/shapes/VoxelShape;"));
            hi.add(new MethodInsnNode(INVOKESTATIC, "net/minecraft/world/phys/shapes/Shapes", "or",
                    "(Lnet/minecraft/world/phys/shapes/VoxelShape;Lnet/minecraft/world/phys/shapes/VoxelShape;)Lnet/minecraft/world/phys/shapes/VoxelShape;", false));
            hi.add(new VarInsnNode(ASTORE, 2));
            hi.add(lSkip);
            hi.add(new FrameNode(F_FULL, fh2.length, fh2, 0, new Object[]{}));
        }
        hi.add(new VarInsnNode(ALOAD, 1));
        hi.add(new VarInsnNode(ILOAD, 0));
        hi.add(new VarInsnNode(ALOAD, 2));
        hi.add(new InsnNode(AASTORE));
        hi.add(new VarInsnNode(ALOAD, 2));
        hi.add(new InsnNode(ARETURN));
        cn.methods.add(h);
        return true;
    }

    // -------------------------------------------------------------------------
    // Deeper and Darker: BloomingStemBlock.getShape 6-bit VoxelShape[64] cache
    // -------------------------------------------------------------------------
    static boolean patchDdBloomingStemShapeCache(ClassNode cn) {
        if (hasField(cn, "oalgo$SHAPE_CACHE")) return false;
        String desc = "(Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/world/level/BlockGetter;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/phys/shapes/CollisionContext;)Lnet/minecraft/world/phys/shapes/VoxelShape;";
        MethodNode mn = findMethod(cn, "getShape", desc);
        if (mn == null) throw new IllegalStateException("Missing BloomingStemBlock.getShape");

        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE | ACC_SYNTHETIC,
                "oalgo$SHAPE_CACHE", "[Lnet/minecraft/world/phys/shapes/VoxelShape;", null, null));

        InsnList il = new InsnList();
        Object[] fl = {
                cn.name, "net/minecraft/world/level/block/state/BlockState",
                "net/minecraft/world/level/BlockGetter", "net/minecraft/core/BlockPos",
                "net/minecraft/world/phys/shapes/CollisionContext", INTEGER
        };
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 5));
        emitBoolPropBit(il, cn.name, "UP", 1, 5, fl);
        emitBoolPropBit(il, cn.name, "DOWN", 2, 5, fl);
        emitBoolPropBit(il, cn.name, "NORTH", 4, 5, fl);
        emitBoolPropBit(il, cn.name, "EAST", 8, 5, fl);
        emitBoolPropBit(il, cn.name, "SOUTH", 16, 5, fl);
        emitBoolPropBit(il, cn.name, "WEST", 32, 5, fl);
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$getCachedShape",
                "(I)Lnet/minecraft/world/phys/shapes/VoxelShape;", false));
        il.add(new InsnNode(ARETURN));
        mn.instructions = il;
        mn.tryCatchBlocks = new ArrayList<>();
        mn.localVariables = null;

        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC,
                "oalgo$getCachedShape", "(I)Lnet/minecraft/world/phys/shapes/VoxelShape;", null, null);
        InsnList hi = h.instructions;
        LabelNode lHasCache = new LabelNode();
        LabelNode lCompute = new LabelNode();
        Object[] fh1 = {INTEGER, "[Lnet/minecraft/world/phys/shapes/VoxelShape;"};
        Object[] fh2 = {INTEGER, "[Lnet/minecraft/world/phys/shapes/VoxelShape;", "net/minecraft/world/phys/shapes/VoxelShape"};

        hi.add(new FieldInsnNode(GETSTATIC, cn.name, "oalgo$SHAPE_CACHE", "[Lnet/minecraft/world/phys/shapes/VoxelShape;"));
        hi.add(new VarInsnNode(ASTORE, 1));
        hi.add(new VarInsnNode(ALOAD, 1));
        hi.add(new JumpInsnNode(IFNONNULL, lHasCache));
        hi.add(new IntInsnNode(BIPUSH, 64));
        hi.add(new TypeInsnNode(ANEWARRAY, "net/minecraft/world/phys/shapes/VoxelShape"));
        hi.add(new InsnNode(DUP));
        hi.add(new FieldInsnNode(PUTSTATIC, cn.name, "oalgo$SHAPE_CACHE", "[Lnet/minecraft/world/phys/shapes/VoxelShape;"));
        hi.add(new VarInsnNode(ASTORE, 1));

        hi.add(lHasCache);
        hi.add(new FrameNode(F_FULL, fh1.length, fh1, 0, new Object[]{}));
        hi.add(new VarInsnNode(ALOAD, 1));
        hi.add(new VarInsnNode(ILOAD, 0));
        hi.add(new InsnNode(AALOAD));
        hi.add(new VarInsnNode(ASTORE, 2));
        hi.add(new VarInsnNode(ALOAD, 2));
        hi.add(new JumpInsnNode(IFNULL, lCompute));
        hi.add(new VarInsnNode(ALOAD, 2));
        hi.add(new InsnNode(ARETURN));

        hi.add(lCompute);
        hi.add(new FrameNode(F_FULL, fh2.length, fh2, 0, new Object[]{}));
        hi.add(new FieldInsnNode(GETSTATIC, cn.name, "SHAPES", "[Lnet/minecraft/world/phys/shapes/VoxelShape;"));
        hi.add(new InsnNode(ICONST_0));
        hi.add(new InsnNode(AALOAD));
        hi.add(new VarInsnNode(ASTORE, 2));
        int[] bits = {1, 2, 4, 8, 16, 32};
        for (int i = 0; i < 6; i++) {
            LabelNode lSkip = new LabelNode();
            hi.add(new VarInsnNode(ILOAD, 0));
            hi.add(new IntInsnNode(BIPUSH, bits[i]));
            hi.add(new InsnNode(IAND));
            hi.add(new JumpInsnNode(IFEQ, lSkip));
            hi.add(new VarInsnNode(ALOAD, 2));
            hi.add(new FieldInsnNode(GETSTATIC, cn.name, "SHAPES", "[Lnet/minecraft/world/phys/shapes/VoxelShape;"));
            hi.add(new IntInsnNode(BIPUSH, i + 1));
            hi.add(new InsnNode(AALOAD));
            hi.add(new FieldInsnNode(GETSTATIC, "net/minecraft/world/phys/shapes/BooleanOp", "OR", "Lnet/minecraft/world/phys/shapes/BooleanOp;"));
            hi.add(new MethodInsnNode(INVOKESTATIC, "net/minecraft/world/phys/shapes/Shapes", "join",
                    "(Lnet/minecraft/world/phys/shapes/VoxelShape;Lnet/minecraft/world/phys/shapes/VoxelShape;Lnet/minecraft/world/phys/shapes/BooleanOp;)Lnet/minecraft/world/phys/shapes/VoxelShape;", false));
            hi.add(new VarInsnNode(ASTORE, 2));
            hi.add(lSkip);
            hi.add(new FrameNode(F_FULL, fh2.length, fh2, 0, new Object[]{}));
        }
        hi.add(new VarInsnNode(ALOAD, 1));
        hi.add(new VarInsnNode(ILOAD, 0));
        hi.add(new VarInsnNode(ALOAD, 2));
        hi.add(new InsnNode(AASTORE));
        hi.add(new VarInsnNode(ALOAD, 2));
        hi.add(new InsnNode(ARETURN));
        cn.methods.add(h);
        return true;
    }

    // -------------------------------------------------------------------------
    // Eternal Starlight: ESBiomes.anyNearbyGoldenGrassBlock 63-pos Manhattan-3 loop
    // -------------------------------------------------------------------------
    static boolean patchEsBiomesGoldenGrass(ClassNode cn) {
        if (hasField(cn, "oalgo$s50GoldenGrassLoop")) return false;
        MethodNode mn = findMethod(cn, "anyNearbyGoldenGrassBlock",
                "(Lnet/minecraft/world/level/LevelAccessor;Lnet/minecraft/core/BlockPos;)Z");
        if (mn == null) throw new IllegalStateException("Missing ESBiomes.anyNearbyGoldenGrassBlock");

        // Locals: 0=level, 1=pos, 2=target(Block), 3=cursor(MutableBlockPos),
        //         4=cx, 5=cy, 6=cz, 7=dx, 8=remY, 9=dy, 10=remZ, 11=dz
        InsnList il = new InsnList();
        LabelNode lDx = new LabelNode();
        LabelNode lDy = new LabelNode();
        LabelNode lDz = new LabelNode();
        LabelNode lNextDy = new LabelNode();
        LabelNode lNextDx = new LabelNode();
        LabelNode lFalse = new LabelNode();

        il.add(new FieldInsnNode(GETSTATIC, "cn/leolezury/eternalstarlight/common/registry/ESBlocks",
                "GOLDEN_GRASS_BLOCK", "Lcn/leolezury/eternalstarlight/common/platform/registry/RegistryObject;"));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "cn/leolezury/eternalstarlight/common/platform/registry/RegistryObject",
                "get", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, "net/minecraft/world/level/block/Block"));
        il.add(new VarInsnNode(ASTORE, 2));

        il.add(new TypeInsnNode(NEW, "net/minecraft/core/BlockPos$MutableBlockPos"));
        il.add(new InsnNode(DUP));
        il.add(new MethodInsnNode(INVOKESPECIAL, "net/minecraft/core/BlockPos$MutableBlockPos", "<init>", "()V", false));
        il.add(new VarInsnNode(ASTORE, 3));

        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getX", "()I", false));
        il.add(new VarInsnNode(ISTORE, 4));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getY", "()I", false));
        il.add(new VarInsnNode(ISTORE, 5));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getZ", "()I", false));
        il.add(new VarInsnNode(ISTORE, 6));

        il.add(new IntInsnNode(BIPUSH, -3));
        il.add(new VarInsnNode(ISTORE, 7));

        Object[] fDx = {
                "net/minecraft/world/level/LevelAccessor", "net/minecraft/core/BlockPos",
                "net/minecraft/world/level/block/Block", "net/minecraft/core/BlockPos$MutableBlockPos",
                INTEGER, INTEGER, INTEGER, INTEGER
        };
        Object[] fDy = {
                "net/minecraft/world/level/LevelAccessor", "net/minecraft/core/BlockPos",
                "net/minecraft/world/level/block/Block", "net/minecraft/core/BlockPos$MutableBlockPos",
                INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER
        };
        Object[] fDz = {
                "net/minecraft/world/level/LevelAccessor", "net/minecraft/core/BlockPos",
                "net/minecraft/world/level/block/Block", "net/minecraft/core/BlockPos$MutableBlockPos",
                INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER, INTEGER
        };

        il.add(lDx);
        il.add(new FrameNode(F_FULL, fDx.length, fDx, 0, new Object[]{}));
        il.add(new VarInsnNode(ILOAD, 7));
        il.add(new InsnNode(ICONST_3));
        il.add(new JumpInsnNode(IF_ICMPGT, lFalse));

        il.add(new InsnNode(ICONST_3));
        il.add(new VarInsnNode(ILOAD, 7));
        il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Math", "abs", "(I)I", false));
        il.add(new InsnNode(ISUB));
        il.add(new VarInsnNode(ISTORE, 8));
        il.add(new VarInsnNode(ILOAD, 8));
        il.add(new InsnNode(INEG));
        il.add(new VarInsnNode(ISTORE, 9));

        il.add(lDy);
        il.add(new FrameNode(F_FULL, fDy.length, fDy, 0, new Object[]{}));
        il.add(new VarInsnNode(ILOAD, 9));
        il.add(new VarInsnNode(ILOAD, 8));
        il.add(new JumpInsnNode(IF_ICMPGT, lNextDx));

        il.add(new VarInsnNode(ILOAD, 8));
        il.add(new VarInsnNode(ILOAD, 9));
        il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Math", "abs", "(I)I", false));
        il.add(new InsnNode(ISUB));
        il.add(new VarInsnNode(ISTORE, 10));
        il.add(new VarInsnNode(ILOAD, 10));
        il.add(new InsnNode(INEG));
        il.add(new VarInsnNode(ISTORE, 11));

        il.add(lDz);
        il.add(new FrameNode(F_FULL, fDz.length, fDz, 0, new Object[]{}));
        il.add(new VarInsnNode(ILOAD, 11));
        il.add(new VarInsnNode(ILOAD, 10));
        il.add(new JumpInsnNode(IF_ICMPGT, lNextDy));

        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new VarInsnNode(ILOAD, 4));
        il.add(new VarInsnNode(ILOAD, 7));
        il.add(new InsnNode(IADD));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new VarInsnNode(ILOAD, 9));
        il.add(new InsnNode(IADD));
        il.add(new VarInsnNode(ILOAD, 6));
        il.add(new VarInsnNode(ILOAD, 11));
        il.add(new InsnNode(IADD));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/core/BlockPos$MutableBlockPos", "set",
                "(III)Lnet/minecraft/core/BlockPos$MutableBlockPos;", false));
        il.add(new InsnNode(POP));

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "net/minecraft/world/level/LevelAccessor", "getBlockState",
                "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;", true));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState", "is",
                "(Ljava/lang/Object;)Z", false));
        LabelNode lKeep = new LabelNode();
        il.add(new JumpInsnNode(IFEQ, lKeep));
        il.add(new InsnNode(ICONST_1));
        il.add(new InsnNode(IRETURN));

        il.add(lKeep);
        il.add(new FrameNode(F_FULL, fDz.length, fDz, 0, new Object[]{}));
        il.add(new IincInsnNode(11, 1));
        il.add(new JumpInsnNode(GOTO, lDz));

        il.add(lNextDy);
        il.add(new FrameNode(F_FULL, fDy.length, fDy, 0, new Object[]{}));
        il.add(new IincInsnNode(9, 1));
        il.add(new JumpInsnNode(GOTO, lDy));

        il.add(lNextDx);
        il.add(new FrameNode(F_FULL, fDx.length, fDx, 0, new Object[]{}));
        il.add(new IincInsnNode(7, 1));
        il.add(new JumpInsnNode(GOTO, lDx));

        il.add(lFalse);
        il.add(new FrameNode(F_FULL, fDx.length, fDx, 0, new Object[]{}));
        il.add(new InsnNode(ICONST_0));
        il.add(new InsnNode(IRETURN));

        mn.instructions = il;
        mn.tryCatchBlocks = new ArrayList<>();
        mn.localVariables = null;
        addMarker(cn, "oalgo$s50GoldenGrassLoop");
        return true;
    }

    // -------------------------------------------------------------------------
    // Eternal Starlight: AbstractDuskLightBlockEntity.tick isLoaded guard on 30-block hit
    // -------------------------------------------------------------------------
    static boolean patchEsDuskLightIsLoaded(ClassNode cn) {
        MethodNode mn = findMethod(cn, "tick",
                "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;Lcn/leolezury/eternalstarlight/common/block/entity/AbstractDuskLightBlockEntity;)V");
        if (mn == null) throw new IllegalStateException("Missing AbstractDuskLightBlockEntity.tick");
        if (hasMethodCallName(mn, "isLoaded")) return false;

        AbstractInsnNode insertBefore = null;
        LabelNode lAfterHit = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (insertBefore == null && n instanceof MethodInsnNode gbe
                    && "net/minecraft/world/level/Level".equals(gbe.owner) && "getBlockEntity".equals(gbe.name)) {
                AbstractInsnNode getPos = prevReal(gbe);
                AbstractInsnNode aload12 = prevReal(getPos);
                AbstractInsnNode aload0 = prevReal(aload12);
                if (aload0 instanceof VarInsnNode v0 && v0.getOpcode() == ALOAD && v0.var == 0) {
                    insertBefore = aload0;
                }
            } else if (insertBefore != null && n instanceof MethodInsnNode db
                    && "net/minecraft/world/level/Level".equals(db.owner) && "destroyBlock".equals(db.name)) {
                AbstractInsnNode pop = nextReal(db);
                AbstractInsnNode gt = nextReal(pop);
                if (gt instanceof JumpInsnNode j && j.getOpcode() == GOTO) {
                    lAfterHit = j.label;
                    break;
                }
            }
        }
        if (insertBefore == null || lAfterHit == null) {
            throw new IllegalStateException("Missing anchors in AbstractDuskLightBlockEntity.tick");
        }
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(ALOAD, 0));
        guard.add(new VarInsnNode(ALOAD, 12));
        guard.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/phys/BlockHitResult",
                "getBlockPos", "()Lnet/minecraft/core/BlockPos;", false));
        guard.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/level/Level",
                "isLoaded", "(Lnet/minecraft/core/BlockPos;)Z", false));
        guard.add(new JumpInsnNode(IFEQ, lAfterHit));
        mn.instructions.insertBefore(insertBefore, guard);
        return true;
    }

    // -------------------------------------------------------------------------
    // Eternal Starlight: StarlightGolemSmashPhase.tick isLoaded guard on 3D shockwave loop
    // -------------------------------------------------------------------------
    static boolean patchEsStarlightGolemSmashIsLoaded(ClassNode cn) {
        MethodNode mn = findMethod(cn, "tick",
                "(Lcn/leolezury/eternalstarlight/common/entity/living/boss/golem/StarlightGolem;)V");
        if (mn == null) throw new IllegalStateException("Missing StarlightGolemSmashPhase.tick");
        if (hasMethodCallName(mn, "isLoaded")) return false;

        VarInsnNode astore7 = null;
        LabelNode lNextDy = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (astore7 == null && n instanceof MethodInsnNode off
                    && "net/minecraft/core/BlockPos".equals(off.owner) && "offset".equals(off.name)) {
                AbstractInsnNode nxt = nextReal(off);
                if (nxt instanceof VarInsnNode v && v.getOpcode() == ASTORE && v.var == 7) {
                    astore7 = v;
                }
            } else if (astore7 != null && n instanceof IincInsnNode ii && ii.var == 6 && ii.incr == 1) {
                for (AbstractInsnNode p = ii.getPrevious(); p != null && p.getOpcode() == -1; p = p.getPrevious()) {
                    if (p instanceof LabelNode ln) {
                        lNextDy = ln;
                        break;
                    }
                }
                if (lNextDy != null) break;
            }
        }
        if (astore7 == null || lNextDy == null) {
            throw new IllegalStateException("Missing anchors in StarlightGolemSmashPhase.tick");
        }
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(ALOAD, 1));
        guard.add(new MethodInsnNode(INVOKEVIRTUAL,
                "cn/leolezury/eternalstarlight/common/entity/living/boss/golem/StarlightGolem",
                "level", "()Lnet/minecraft/world/level/Level;", false));
        guard.add(new VarInsnNode(ALOAD, 7));
        guard.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/level/Level",
                "isLoaded", "(Lnet/minecraft/core/BlockPos;)Z", false));
        guard.add(new JumpInsnNode(IFEQ, lNextDy));
        mn.instructions.insert(astore7, guard);
        return true;
    }

    // -------------------------------------------------------------------------
    // The Bumblezone: BeeQueenEntity.tick zero-Stream random key picker
    // -------------------------------------------------------------------------
    static boolean patchBzBeeQueenRandomKey(ClassNode cn) {
        if (findMethod(cn, "oalgo$randomKey",
                "(Lit/unimi/dsi/fastutil/objects/ObjectSet;Lnet/minecraft/util/RandomSource;)Lnet/minecraft/world/item/Item;") != null) {
            return false;
        }
        MethodNode mn = findMethod(cn, "tick", "()V");
        if (mn == null) throw new IllegalStateException("Missing BeeQueenEntity.tick");

        boolean patched = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode sk && "java/util/stream/Stream".equals(sk.owner) && "skip".equals(sk.name)) {
                // Walk back to `aload 8; invokeinterface ObjectSet.stream()`
                AbstractInsnNode p = prevReal(sk);
                AbstractInsnNode streamCall = null;
                for (int k = 0; k < 12 && p != null; k++) {
                    if (p instanceof MethodInsnNode sm && "it/unimi/dsi/fastutil/objects/ObjectSet".equals(sm.owner)
                            && "stream".equals(sm.name)) {
                        streamCall = sm;
                        break;
                    }
                    p = prevReal(p);
                }
                AbstractInsnNode findFirst = nextReal(sk);
                AbstractInsnNode aconstNull = nextReal(findFirst);
                AbstractInsnNode orElse = nextReal(aconstNull);
                AbstractInsnNode cast = nextReal(orElse);
                if (streamCall != null && cast instanceof TypeInsnNode ti && ti.getOpcode() == CHECKCAST
                        && "net/minecraft/world/item/Item".equals(ti.desc)) {
                    InsnList repl = new InsnList();
                    repl.add(new VarInsnNode(ALOAD, 0));
                    repl.add(new FieldInsnNode(GETFIELD, cn.name, "random", "Lnet/minecraft/util/RandomSource;"));
                    repl.add(new MethodInsnNode(INVOKESTATIC, cn.name, "oalgo$randomKey",
                            "(Lit/unimi/dsi/fastutil/objects/ObjectSet;Lnet/minecraft/util/RandomSource;)Lnet/minecraft/world/item/Item;", false));
                    mn.instructions.insertBefore(streamCall, repl);
                    removeRange(mn.instructions, streamCall, cast);
                    patched = true;
                    break;
                }
            }
        }
        if (!patched) throw new IllegalStateException("Missing ObjectSet.stream().skip() in BeeQueenEntity.tick");

        MethodNode h = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$randomKey",
                "(Lit/unimi/dsi/fastutil/objects/ObjectSet;Lnet/minecraft/util/RandomSource;)Lnet/minecraft/world/item/Item;", null, null);
        InsnList hi = h.instructions;
        LabelNode lEmpty = new LabelNode();
        LabelNode lLoop = new LabelNode();

        hi.add(new VarInsnNode(ALOAD, 0));
        hi.add(new MethodInsnNode(INVOKEINTERFACE, "it/unimi/dsi/fastutil/objects/ObjectSet", "size", "()I", true));
        hi.add(new VarInsnNode(ISTORE, 2));
        hi.add(new VarInsnNode(ILOAD, 2));
        hi.add(new JumpInsnNode(IFLE, lEmpty));
        hi.add(new VarInsnNode(ALOAD, 1));
        hi.add(new VarInsnNode(ILOAD, 2));
        hi.add(new MethodInsnNode(INVOKEINTERFACE, "net/minecraft/util/RandomSource", "nextInt", "(I)I", true));
        hi.add(new VarInsnNode(ISTORE, 3));
        hi.add(new VarInsnNode(ALOAD, 0));
        hi.add(new MethodInsnNode(INVOKEINTERFACE, "it/unimi/dsi/fastutil/objects/ObjectSet",
                "iterator", "()Lit/unimi/dsi/fastutil/objects/ObjectIterator;", true));
        hi.add(new VarInsnNode(ASTORE, 4));

        hi.add(lLoop);
        hi.add(new FrameNode(F_FULL, 5, new Object[]{
                "it/unimi/dsi/fastutil/objects/ObjectSet", "net/minecraft/util/RandomSource",
                INTEGER, INTEGER, "java/util/Iterator"
        }, 0, new Object[]{}));
        hi.add(new VarInsnNode(ALOAD, 4));
        hi.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        hi.add(new JumpInsnNode(IFEQ, lEmpty));
        hi.add(new VarInsnNode(ALOAD, 4));
        hi.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        hi.add(new VarInsnNode(ASTORE, 5));
        hi.add(new VarInsnNode(ILOAD, 3));
        hi.add(new IincInsnNode(3, -1));
        hi.add(new JumpInsnNode(IFNE, lLoop));
        hi.add(new VarInsnNode(ALOAD, 5));
        hi.add(new TypeInsnNode(CHECKCAST, "net/minecraft/world/item/Item"));
        hi.add(new InsnNode(ARETURN));

        hi.add(lEmpty);
        hi.add(new FrameNode(F_FULL, 3, new Object[]{
                "it/unimi/dsi/fastutil/objects/ObjectSet", "net/minecraft/util/RandomSource", INTEGER
        }, 0, new Object[]{}));
        hi.add(new InsnNode(ACONST_NULL));
        hi.add(new InsnNode(ARETURN));
        cn.methods.add(h);
        return true;
    }
}
"""


def resolve_targets(raw_targets: list[Path]) -> list[Path]:
    jars: list[Path] = []
    seen: set[Path] = set()
    for t in raw_targets:
        if t.is_dir():
            for name in SLICE_JARS:
                cand = (t / name).resolve()
                if cand.is_file() and cand not in seen:
                    seen.add(cand)
                    jars.append(cand)
        elif t.is_file():
            r = t.resolve()
            if r not in seen:
                seen.add(r)
                jars.append(r)
        else:
            sys.stderr.write(f"ERROR: target not found: {t}\n")
            raise SystemExit(2)
    if not jars:
        sys.stderr.write("ERROR: no JAR-13 slice JARs found in targets\n")
        raise SystemExit(2)
    return jars


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="S50 JAR-13 (Dimensions) bytecode & data patcher.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true", help="Check if all patches are applied (exit 0=ok, 1=pending)")
    group.add_argument("--apply", action="store_true", help="Apply patches idempotently in place")
    parser.add_argument("--asm-dir", default=None, help="Optional directory containing OW2 ASM 9 jars")
    parser.add_argument("targets", nargs="+", type=Path, help="Target JAR file(s) or mods directory")
    args = parser.parse_args(argv)

    jars = resolve_targets(args.targets)
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath(args.asm_dir)
    mode = "apply" if args.apply else "check"

    with tempfile.TemporaryDirectory(prefix="oalgo_s50_jar13_") as tmpdir:
        src = Path(tmpdir) / "PatchS50Jar13.java"
        src.write_text(JAVA_PATCHER, encoding="utf-8", newline="\n")
        comp = subprocess.run(
            [javac, "--release", "21", "-cp", asm_cp, str(src)],
            cwd=tmpdir,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if comp.returncode != 0:
            sys.stderr.write(comp.stdout)
            return 2

        cmd = [
            java,
            "-cp",
            f"{tmpdir}{os.pathsep}{asm_cp}",
            "PatchS50Jar13",
            mode,
            *[str(j) for j in jars],
        ]
        run = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        sys.stdout.write(run.stdout)
        if run.returncode == 0 and args.apply:
            for j in jars:
                verify_zip_integrity(j)
        return run.returncode


if __name__ == "__main__":
    raise SystemExit(main())
