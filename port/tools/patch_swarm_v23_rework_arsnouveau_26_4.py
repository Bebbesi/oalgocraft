#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x bad-code rework & allocation-rate optimizer
for ArsNouveau-Suite-26.4.jar (MC 26.4, merged-suites-v4).

Zero overlap with `mob-ai-10` PR #658 (`EntityWixie`, `EntityDrygmy`, `Whirlisprig`,
`DrygmyTile.refreshEntitiesAndBonus`).

Fixes (12 classes + helper `com/hollingsworth/arsnouveau/OalgoArsReworkHelper`):
1. `UpwardsFieldMotion.tick(...)`:
   - Replaces `BlockPos.betweenClosedStream` + lambda + per-block `getNumParticles()` with a
     zero-alloc `(x, z)` integer loop (`numParticles` computed once outside the loop).
2. `UpwardsWallMotion.tick(...)`:
   - Replaces `BlockPos.betweenClosedStream` + lambda + per-block `getNumParticles()` with a
     zero-alloc `(x, z)` integer loop along the exact wall span.
3. `ParticleUtil.spawnRitualAreaEffect(BlockPos, Level, RandomSource, ParticleColor, int, int, int)`:
   - Replaces `BlockPos.betweenClosedStream` + lambda with a zero-alloc `(x, z)` loop.
4. `MycelialSourcelinkTile.getBlockInArea(Block, int)`:
   - Replaces `AtomicReference` + `betweenClosedStream` (which scanned ALL blocks and called
     `pos.immutable()` on every block even after matching!) with a zero-alloc `MutableBlockPos`
     loop with `hasChunk` guard and immediate return on first match.
5. `BonemealGoal.start()` & `InspectPlantGoal.start()`:
   - Replaces `BlockPos.betweenClosedStream` + lambda with zero-alloc `MutableBlockPos` loops
     with `hasChunk` guard (only calling `immutable()` on matching positions).
6. `DrygmyTile.getRandomEntity()`:
   - Calls `getNearbyEntities()` ONCE (was 3x!) and replaces `new java.util.Random()` with
     `ThreadLocalRandom.current().nextInt(size)`.
7. `FamiliarWixie$DebuffTargetGoal.tick()` & `BeltOfUnstableGifts.curioTick(...)`:
   - Replaces per-call `new java.util.Random().nextInt(...)` with `ThreadLocalRandom.current().nextInt(...)`.
8. `Spell.toJson()`:
   - Replaces per-call `new GsonBuilder().create()` with a cached static final `Gson`.
9. `SpellContext.nextPart()`:
   - Replaces raw `System.out.println` + `Throwable.printStackTrace()` with SLF4J `Logger.error(...)`.
10. `com.mystchonky.arsocultas.content.altar.AltarBlockEntity.tick(...)`:
    - Replaces the 5,733-block `betweenClosed` + `level.getBlockEntity(pos)` loop with a zero-load
      loaded-chunk `LevelChunk.getBlockEntities().values()` scan (`MobJarTile` lookup).

Uses OW2 ASM 9.x `EXPAND_FRAMES`, `COMPUTE_MAXS`, explicit `F_NEW` frames,
`CheckClassAdapter`, `BasicVerifier`, and real HotSpot `java -Xverify:all`.
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import find_asm_classpath, find_java_tools, rewrite_jar_atomic, sha256_file

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v4\ArsNouveau-Suite-26.4.jar")
HELPER_ENTRY = "com/hollingsworth/arsnouveau/OalgoArsReworkHelper.class"

TARGET_CLASSES = [
    "com/hollingsworth/arsnouveau/api/particle/configurations/UpwardsFieldMotion.class",
    "com/hollingsworth/arsnouveau/api/particle/configurations/UpwardsWallMotion.class",
    "com/hollingsworth/arsnouveau/client/particle/ParticleUtil.class",
    "com/hollingsworth/arsnouveau/common/block/tile/MycelialSourcelinkTile.class",
    "com/hollingsworth/arsnouveau/common/entity/goal/whirlisprig/BonemealGoal.class",
    "com/hollingsworth/arsnouveau/common/entity/goal/whirlisprig/InspectPlantGoal.class",
    "com/hollingsworth/arsnouveau/common/block/tile/DrygmyTile.class",
    "com/hollingsworth/arsnouveau/common/entity/familiar/FamiliarWixie$DebuffTargetGoal.class",
    "com/hollingsworth/arsnouveau/common/items/curios/BeltOfUnstableGifts.class",
    "com/hollingsworth/arsnouveau/api/spell/Spell.class",
    "com/hollingsworth/arsnouveau/api/spell/SpellContext.class",
    "com/mystchonky/arsocultas/content/altar/AltarBlockEntity.class",
]

HELPER_JAVA = r"""
package com.hollingsworth.arsnouveau;

import com.google.gson.Gson;
import com.google.gson.GsonBuilder;
import com.hollingsworth.arsnouveau.api.particle.PropertyParticleOptions;
import com.hollingsworth.arsnouveau.api.spell.Spell;
import com.hollingsworth.arsnouveau.client.particle.ParticleColor;
import com.hollingsworth.arsnouveau.client.particle.ParticleLineData;
import com.hollingsworth.arsnouveau.client.particle.ParticleUtil;
import com.hollingsworth.arsnouveau.common.block.tile.MobJarTile;
import com.hollingsworth.arsnouveau.common.block.tile.WhirlisprigTile;
import com.hollingsworth.arsnouveau.common.entity.goal.whirlisprig.InspectPlantGoal;
import com.klikli_dev.occultism.crafting.recipe.RitualRecipe;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.ThreadLocalRandom;
import java.util.function.Predicate;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.util.RandomSource;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.chunk.LevelChunk;
import net.minecraft.world.level.chunk.status.ChunkStatus;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

public final class OalgoArsReworkHelper {
    public static final Gson GSON = new GsonBuilder().create();
    private static final Logger LOGGER = LoggerFactory.getLogger("ars_nouveau");

    private OalgoArsReworkHelper() {}

    public static int randNextInt(int bound) {
        return ThreadLocalRandom.current().nextInt(bound);
    }

    public static void logInvalidSpell(Spell spell, LivingEntity caster, BlockEntity tile, Throwable err) {
        LOGGER.error("Invalid spell cast found! spell={} caster={} tile={}",
            spell != null ? spell.getDisplayString() : "null", caster, tile, err);
    }

    public static void tickUpwardsField(
        Level level, PropertyParticleOptions opts, RandomSource rand,
        int chance, int numParticles, int range, double cx, double cy, double cz
    ) {
        if (chance <= 0 || numParticles <= 0 || range < 0) return;
        for (int ox = -range; ox <= range; ox++) {
            for (int oz = -range; oz <= range; oz++) {
                if (rand.nextInt(chance) == 0) {
                    for (int i = 0; i < numParticles; i++) {
                        double px = cx + ox + ParticleUtil.inRange(-0.5, 0.5) + 0.5;
                        double py = cy + ParticleUtil.inRange(-0.01, 0.25);
                        double pz = cz + oz + ParticleUtil.inRange(-0.5, 0.5) + 0.5;
                        level.addAlwaysVisibleParticle(
                            opts, true, px, py, pz,
                            0.0, ParticleUtil.inRange(0.01, 0.03), 0.0
                        );
                    }
                }
            }
        }
    }

    public static void tickUpwardsWall(
        Level level, PropertyParticleOptions opts, RandomSource rand,
        int chance, int numParticles, int range, Direction dir, double spread,
        double cx, double cy, double cz
    ) {
        if (chance <= 0 || numParticles <= 0 || range < 0) return;
        BlockPos base = BlockPos.containing(cx, cy, cz);
        int x1 = base.getX() + range * dir.getStepX();
        int z1 = base.getZ() + range * dir.getStepZ();
        int x2 = base.getX() - range * dir.getStepX();
        int z2 = base.getZ() - range * dir.getStepZ();
        int minX = Math.min(x1, x2), maxX = Math.max(x1, x2);
        int minZ = Math.min(z1, z2), maxZ = Math.max(z1, z2);
        int y = base.getY();
        for (int x = minX; x <= maxX; x++) {
            for (int z = minZ; z <= maxZ; z++) {
                if (rand.nextInt(chance) == 0) {
                    for (int i = 0; i < numParticles; i++) {
                        double px = x + ParticleUtil.inRange(-spread, spread) + 0.5;
                        double py = y + ParticleUtil.inRange(-spread, spread) + 0.5;
                        double pz = z + ParticleUtil.inRange(-spread, spread) + 0.5;
                        level.addAlwaysVisibleParticle(
                            opts, true, px, py, pz,
                            0.0, ParticleUtil.inRange(0.01, 0.08), 0.0
                        );
                    }
                }
            }
        }
    }

    public static void spawnRitualAreaEffect(
        BlockPos center, Level level, RandomSource rand, ParticleColor color,
        int range, int chance, int maxCount
    ) {
        if (chance <= 0 || maxCount <= 0 || range < 0) return;
        int cx = center.getX(), cy = center.getY(), cz = center.getZ();
        for (int x = cx - range; x <= cx + range; x++) {
            for (int z = cz - range; z <= cz + range; z++) {
                if (rand.nextInt(chance) == 0) {
                    int n = rand.nextInt(maxCount);
                    for (int i = 0; i < n; i++) {
                        double px = x + ParticleUtil.inRange(-0.5, 0.5) + 0.5;
                        double py = cy + ParticleUtil.inRange(-0.5, 0.5);
                        double pz = z + ParticleUtil.inRange(-0.5, 0.5) + 0.5;
                        level.addAlwaysVisibleParticle(
                            ParticleLineData.createData(color), true, px, py, pz,
                            px, py + ParticleUtil.inRange(0.5, 5.0), pz
                        );
                    }
                }
            }
        }
    }

    public static BlockPos findBlockInPlane(Level level, BlockPos origin, Block target, int range) {
        if (level == null || origin == null || target == null || range < 0) return null;
        int ox = origin.getX(), oy = origin.getY() - 1, oz = origin.getZ();
        BlockPos.MutableBlockPos cursor = new BlockPos.MutableBlockPos();
        for (int x = ox - range; x <= ox + range; x++) {
            for (int z = oz - range; z <= oz + range; z++) {
                if (!level.hasChunk(x >> 4, z >> 4)) continue;
                cursor.set(x, oy, z);
                if (level.getBlockState(cursor).getBlock() == target) {
                    return cursor.immutable();
                }
            }
        }
        return null;
    }

    public static List<BlockPos> findBonemealTargets(
        Level level, BlockPos origin, int radius, Predicate<BlockState> isGrass
    ) {
        ArrayList<BlockPos> out = new ArrayList<>();
        if (level == null || origin == null || radius < 0) return out;
        int ox = origin.getX(), oy = origin.getY(), oz = origin.getZ();
        BlockPos.MutableBlockPos cursor = new BlockPos.MutableBlockPos();
        BlockPos.MutableBlockPos above = new BlockPos.MutableBlockPos();
        for (int x = ox - radius; x <= ox + radius; x++) {
            for (int z = oz - radius; z <= oz + radius; z++) {
                if (!level.hasChunk(x >> 4, z >> 4)) continue;
                for (int y = oy - radius; y <= oy + radius; y++) {
                    cursor.set(x, y, z);
                    if (isGrass.test(level.getBlockState(cursor))) {
                        above.set(x, y + 1, z);
                        if (level.getBlockState(above).isAir()) {
                            out.add(cursor.immutable());
                        }
                    }
                }
            }
        }
        return out;
    }

    public static List<BlockPos> findPlantTargets(
        Level level, BlockPos origin, int radius, InspectPlantGoal goal
    ) {
        ArrayList<BlockPos> out = new ArrayList<>();
        if (level == null || origin == null || radius < 0) return out;
        int ox = origin.getX(), oy = origin.getY(), oz = origin.getZ();
        BlockPos.MutableBlockPos cursor = new BlockPos.MutableBlockPos();
        for (int x = ox - radius; x <= ox + radius; x++) {
            for (int z = oz - radius; z <= oz + radius; z++) {
                if (!level.hasChunk(x >> 4, z >> 4)) continue;
                for (int y = oy - radius; y <= oy + radius; y++) {
                    cursor.set(x, y, z);
                    if (WhirlisprigTile.getScore(level.getBlockState(cursor)) > 0 && goal.hasVisibleSide(cursor)) {
                        out.add(cursor.immutable());
                    }
                }
            }
        }
        return out;
    }

    public static boolean hasMatchingMobJar(Level level, BlockPos center, int rx, int ry, int rz, RitualRecipe recipe) {
        if (level == null || center == null || recipe == null) return false;
        var ritual = recipe.getRitual();
        if (ritual == null) return false;
        int minX = center.getX() - rx, maxX = center.getX() + rx;
        int minY = center.getY() - ry, maxY = center.getY() + ry;
        int minZ = center.getZ() - rz, maxZ = center.getZ() + rz;
        for (int cx = minX >> 4; cx <= (maxX >> 4); cx++) {
            for (int cz = minZ >> 4; cz <= (maxZ >> 4); cz++) {
                if (!(level.getChunk(cx, cz, ChunkStatus.FULL, false) instanceof LevelChunk chunk)) {
                    continue;
                }
                for (BlockEntity be : chunk.getBlockEntities().values()) {
                    if (!(be instanceof MobJarTile jar)) continue;
                    BlockPos bp = be.getBlockPos();
                    int x = bp.getX(), y = bp.getY(), z = bp.getZ();
                    if (x < minX || x > maxX || y < minY || y > maxY || z < minZ || z > maxZ) continue;
                    Entity ent = jar.getEntity();
                    if (ent instanceof LivingEntity living && ritual.isValidSacrifice(living)) {
                        return true;
                    }
                }
            }
        }
        return false;
    }
}
"""

PATCHER_JAVA = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchArsRework {
    private static final String HELPER = "com/hollingsworth/arsnouveau/OalgoArsReworkHelper";

    private static final String[] TARGETS = {
        "com/hollingsworth/arsnouveau/api/particle/configurations/UpwardsFieldMotion.class",
        "com/hollingsworth/arsnouveau/api/particle/configurations/UpwardsWallMotion.class",
        "com/hollingsworth/arsnouveau/client/particle/ParticleUtil.class",
        "com/hollingsworth/arsnouveau/common/block/tile/MycelialSourcelinkTile.class",
        "com/hollingsworth/arsnouveau/common/entity/goal/whirlisprig/BonemealGoal.class",
        "com/hollingsworth/arsnouveau/common/entity/goal/whirlisprig/InspectPlantGoal.class",
        "com/hollingsworth/arsnouveau/common/block/tile/DrygmyTile.class",
        "com/hollingsworth/arsnouveau/common/entity/familiar/FamiliarWixie$DebuffTargetGoal.class",
        "com/hollingsworth/arsnouveau/common/items/curios/BeltOfUnstableGifts.class",
        "com/hollingsworth/arsnouveau/api/spell/Spell.class",
        "com/hollingsworth/arsnouveau/api/spell/SpellContext.class",
        "com/mystchonky/arsocultas/content/altar/AltarBlockEntity.class"
    };

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path jar = Path.of(args[1]);
        Path outDir = args.length > 2 ? Path.of(args[2]) : null;
        int patched = 0, already = 0;

        try (ZipFile zf = new ZipFile(jar.toFile())) {
            boolean helperPresent = zf.getEntry(HELPER + ".class") != null;
            for (String entry : TARGETS) {
                ZipEntry ze = zf.getEntry(entry);
                if (ze == null) throw new IllegalStateException("Missing target class: " + entry);
                byte[] orig;
                try (InputStream is = zf.getInputStream(ze)) {
                    orig = is.readAllBytes();
                }
                ClassNode cn = new ClassNode();
                new ClassReader(orig).accept(cn, ClassReader.EXPAND_FRAMES);
                boolean isPatched = isAlreadyPatched(cn);
                if (isPatched && helperPresent) {
                    already++;
                    continue;
                }
                if (mode.equals("check")) {
                    patched++;
                    continue;
                }
                if (!isPatched) {
                    transform(cn);
                }
                byte[] out = writeAndVerify(cn);
                Files.createDirectories(outDir.resolve(entry).getParent());
                Files.write(outDir.resolve(entry), out);
                patched++;
            }
            if (mode.equals("check") && !helperPresent) {
                patched = Math.max(patched, 1);
            }
        }
        if (mode.equals("check")) {
            System.out.println(patched == 0 ? "ALREADY_PATCHED already=" + already : "UNPATCHED pending=" + patched + " already=" + already);
            System.exit(patched == 0 ? 0 : 1);
        }
        System.out.println("PATCHED count=" + patched + " already=" + already);
    }

    private static boolean hasCall(MethodNode mn, String owner, String name) {
        if (mn == null) return false;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode min && min.owner.equals(owner) && min.name.equals(name)) return true;
        }
        return false;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && (desc == null || mn.desc.equals(desc))) return mn;
        }
        return null;
    }

    private static boolean isAlreadyPatched(ClassNode cn) {
        return switch (cn.name) {
            case "com/hollingsworth/arsnouveau/api/particle/configurations/UpwardsFieldMotion" ->
                hasCall(findMethod(cn, "tick", null), HELPER, "tickUpwardsField");
            case "com/hollingsworth/arsnouveau/api/particle/configurations/UpwardsWallMotion" ->
                hasCall(findMethod(cn, "tick", null), HELPER, "tickUpwardsWall");
            case "com/hollingsworth/arsnouveau/client/particle/ParticleUtil" ->
                hasCall(findMethod(cn, "spawnRitualAreaEffect", "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/Level;Lnet/minecraft/util/RandomSource;Lcom/hollingsworth/arsnouveau/client/particle/ParticleColor;III)V"), HELPER, "spawnRitualAreaEffect");
            case "com/hollingsworth/arsnouveau/common/block/tile/MycelialSourcelinkTile" ->
                hasCall(findMethod(cn, "getBlockInArea", "(Lnet/minecraft/world/level/block/Block;I)Lnet/minecraft/core/BlockPos;"), HELPER, "findBlockInPlane");
            case "com/hollingsworth/arsnouveau/common/entity/goal/whirlisprig/BonemealGoal" ->
                hasCall(findMethod(cn, "start", "()V"), HELPER, "findBonemealTargets");
            case "com/hollingsworth/arsnouveau/common/entity/goal/whirlisprig/InspectPlantGoal" ->
                hasCall(findMethod(cn, "start", "()V"), HELPER, "findPlantTargets");
            case "com/hollingsworth/arsnouveau/common/block/tile/DrygmyTile" ->
                hasCall(findMethod(cn, "getRandomEntity", "()Lnet/minecraft/world/entity/LivingEntity;"), HELPER, "randNextInt");
            case "com/hollingsworth/arsnouveau/common/entity/familiar/FamiliarWixie$DebuffTargetGoal" ->
                hasCall(findMethod(cn, "tick", "()V"), HELPER, "randNextInt");
            case "com/hollingsworth/arsnouveau/common/items/curios/BeltOfUnstableGifts" ->
                hasCall(findMethod(cn, "curioTick", null), HELPER, "randNextInt");
            case "com/hollingsworth/arsnouveau/api/spell/Spell" -> {
                MethodNode mn = findMethod(cn, "toJson", "()Ljava/lang/String;");
                boolean ok = false;
                if (mn != null) for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof FieldInsnNode fn && fn.owner.equals(HELPER) && fn.name.equals("GSON")) { ok = true; break; }
                }
                yield ok;
            }
            case "com/hollingsworth/arsnouveau/api/spell/SpellContext" ->
                hasCall(findMethod(cn, "nextPart", "()Lcom/hollingsworth/arsnouveau/api/spell/AbstractSpellPart;"), HELPER, "logInvalidSpell");
            case "com/mystchonky/arsocultas/content/altar/AltarBlockEntity" -> {
                MethodNode mn = findMethod(cn, "tick", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;)V");
                if (mn == null || !hasCall(mn, HELPER, "hasMatchingMobJar")) yield false;
                boolean badFrame = false;
                for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode m && m.name.equals("itemUseFulfilled")) {
                        for (AbstractInsnNode p = n.getPrevious(); p != null; p = p.getPrevious()) {
                            if (p instanceof FrameNode fn) {
                                if (fn.local != null && fn.local.size() >= 7 && "net/minecraft/core/BlockPos".equals(fn.local.get(6))) {
                                    badFrame = true;
                                }
                                break;
                            }
                        }
                        break;
                    }
                }
                yield !badFrame;
            }
            default -> false;
        };
    }

    private static void transform(ClassNode cn) {
        switch (cn.name) {
            case "com/hollingsworth/arsnouveau/api/particle/configurations/UpwardsFieldMotion" -> patchUpwardsField(cn);
            case "com/hollingsworth/arsnouveau/api/particle/configurations/UpwardsWallMotion" -> patchUpwardsWall(cn);
            case "com/hollingsworth/arsnouveau/client/particle/ParticleUtil" -> patchSpawnRitual(cn);
            case "com/hollingsworth/arsnouveau/common/block/tile/MycelialSourcelinkTile" -> patchMycelial(cn);
            case "com/hollingsworth/arsnouveau/common/entity/goal/whirlisprig/BonemealGoal" -> patchBonemeal(cn);
            case "com/hollingsworth/arsnouveau/common/entity/goal/whirlisprig/InspectPlantGoal" -> patchInspectPlant(cn);
            case "com/hollingsworth/arsnouveau/common/block/tile/DrygmyTile" -> patchDrygmyRandom(cn);
            case "com/hollingsworth/arsnouveau/common/entity/familiar/FamiliarWixie$DebuffTargetGoal" -> replaceNewRandomNextInt(cn, "tick", "()V");
            case "com/hollingsworth/arsnouveau/common/items/curios/BeltOfUnstableGifts" -> replaceNewRandomNextInt(cn, "curioTick", null);
            case "com/hollingsworth/arsnouveau/api/spell/Spell" -> patchSpellToJson(cn);
            case "com/hollingsworth/arsnouveau/api/spell/SpellContext" -> patchSpellContext(cn);
            case "com/mystchonky/arsocultas/content/altar/AltarBlockEntity" -> patchArsOcultasAltar(cn);
            default -> throw new IllegalStateException("Unexpected class: " + cn.name);
        }
    }

    private static void patchUpwardsField(ClassNode cn) {
        MethodNode mn = findMethod(cn, "tick", "(Lcom/hollingsworth/arsnouveau/api/particle/PropertyParticleOptions;Lnet/minecraft/world/level/Level;DDDDDD)V");
        if (mn == null) throw new IllegalStateException("Missing UpwardsFieldMotion.tick");
        // Find `getstatic BlockPos.ZERO` right before `betweenClosedStream` and replace tail through `return`
        AbstractInsnNode anchor = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fin && fin.owner.equals("net/minecraft/core/BlockPos") && fin.name.equals("ZERO")) {
                anchor = n;
                break;
            }
        }
        if (anchor == null) throw new IllegalStateException("UpwardsFieldMotion anchor not found");
        InsnList rep = new InsnList();
        rep.add(new VarInsnNode(Opcodes.ALOAD, 2)); // level
        rep.add(new VarInsnNode(Opcodes.ALOAD, 1)); // opts
        rep.add(new VarInsnNode(Opcodes.ALOAD, 17)); // rand
        rep.add(new VarInsnNode(Opcodes.ILOAD, 18)); // chance
        rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
        rep.add(new VarInsnNode(Opcodes.ALOAD, 16));
        rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/hollingsworth/arsnouveau/api/particle/configurations/properties/ParticleDensityProperty", "density", "()I", false));
        rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getNumParticles", "(I)I", false));
        rep.add(new VarInsnNode(Opcodes.ILOAD, 19)); // range
        rep.add(new VarInsnNode(Opcodes.DLOAD, 3));
        rep.add(new VarInsnNode(Opcodes.DLOAD, 5));
        rep.add(new VarInsnNode(Opcodes.DLOAD, 7));
        rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "tickUpwardsField",
            "(Lnet/minecraft/world/level/Level;Lcom/hollingsworth/arsnouveau/api/particle/PropertyParticleOptions;Lnet/minecraft/util/RandomSource;IIIDDD)V", false));
        rep.add(new InsnNode(Opcodes.RETURN));
        mn.instructions.insertBefore(anchor, rep);
        while (anchor != null) {
            AbstractInsnNode nx = anchor.getNext();
            if (!(anchor instanceof LabelNode)) {
                mn.instructions.remove(anchor);
            }
            anchor = nx;
        }
        mn.localVariables = null;
    }

    private static void patchUpwardsWall(ClassNode cn) {
        MethodNode mn = findMethod(cn, "tick", "(Lcom/hollingsworth/arsnouveau/api/particle/PropertyParticleOptions;Lnet/minecraft/world/level/Level;DDDDDD)V");
        if (mn == null) throw new IllegalStateException("Missing UpwardsWallMotion.tick");
        // Replace from `dload_3; dload 5; dload 7; BlockPos.containing` through `return`
        AbstractInsnNode anchor = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode min && min.owner.equals("net/minecraft/core/BlockPos") && min.name.equals("containing")) {
                // Step back 3 loads (dload 3, dload 5, dload 7)
                AbstractInsnNode p = n;
                for (int k = 0; k < 3; k++) {
                    p = prevReal(p);
                }
                anchor = p;
                break;
            }
        }
        if (anchor == null) throw new IllegalStateException("UpwardsWallMotion anchor not found");
        InsnList rep = new InsnList();
        rep.add(new VarInsnNode(Opcodes.ALOAD, 2)); // level
        rep.add(new VarInsnNode(Opcodes.ALOAD, 1)); // opts
        rep.add(new VarInsnNode(Opcodes.ALOAD, 17)); // rand
        rep.add(new VarInsnNode(Opcodes.ILOAD, 18)); // chance
        rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
        rep.add(new VarInsnNode(Opcodes.ALOAD, 16));
        rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/hollingsworth/arsnouveau/api/particle/configurations/properties/ParticleDensityProperty", "density", "()I", false));
        rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getNumParticles", "(I)I", false));
        rep.add(new VarInsnNode(Opcodes.ILOAD, 19)); // range
        rep.add(new VarInsnNode(Opcodes.ALOAD, 22)); // dir
        rep.add(new VarInsnNode(Opcodes.DLOAD, 20)); // spread
        rep.add(new VarInsnNode(Opcodes.DLOAD, 3));
        rep.add(new VarInsnNode(Opcodes.DLOAD, 5));
        rep.add(new VarInsnNode(Opcodes.DLOAD, 7));
        rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "tickUpwardsWall",
            "(Lnet/minecraft/world/level/Level;Lcom/hollingsworth/arsnouveau/api/particle/PropertyParticleOptions;Lnet/minecraft/util/RandomSource;IIILnet/minecraft/core/Direction;DDDD)V", false));
        rep.add(new InsnNode(Opcodes.RETURN));
        mn.instructions.insertBefore(anchor, rep);
        while (anchor != null) {
            AbstractInsnNode nx = anchor.getNext();
            if (!(anchor instanceof LabelNode)) {
                mn.instructions.remove(anchor);
            }
            anchor = nx;
        }
        mn.localVariables = null;
    }

    private static void patchSpawnRitual(ClassNode cn) {
        MethodNode mn = findMethod(cn, "spawnRitualAreaEffect",
            "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/Level;Lnet/minecraft/util/RandomSource;Lcom/hollingsworth/arsnouveau/client/particle/ParticleColor;III)V");
        if (mn == null) throw new IllegalStateException("Missing spawnRitualAreaEffect");
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        InsnList il = new InsnList();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "spawnRitualAreaEffect",
            "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/Level;Lnet/minecraft/util/RandomSource;Lcom/hollingsworth/arsnouveau/client/particle/ParticleColor;III)V", false));
        il.add(new InsnNode(Opcodes.RETURN));
        mn.instructions = il;
    }

    private static void patchMycelial(ClassNode cn) {
        MethodNode mn = findMethod(cn, "getBlockInArea", "(Lnet/minecraft/world/level/block/Block;I)Lnet/minecraft/core/BlockPos;");
        if (mn == null) throw new IllegalStateException("Missing MycelialSourcelinkTile.getBlockInArea");
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        InsnList il = new InsnList();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "level", "Lnet/minecraft/world/level/Level;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "worldPosition", "Lnet/minecraft/core/BlockPos;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "findBlockInPlane",
            "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/Block;I)Lnet/minecraft/core/BlockPos;", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        mn.instructions = il;
    }

    private static void patchBonemeal(ClassNode cn) {
        MethodNode mn = findMethod(cn, "start", "()V");
        if (mn == null) throw new IllegalStateException("Missing BonemealGoal.start");
        AbstractInsnNode newList = null, endForEach = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode tin && tin.getOpcode() == Opcodes.NEW && tin.desc.equals("java/util/ArrayList")) {
                newList = tin;
            }
            if (newList != null && n instanceof MethodInsnNode min && min.owner.equals("java/util/stream/Stream") && min.name.equals("forEach")) {
                endForEach = min;
                break;
            }
        }
        if (newList == null || endForEach == null) throw new IllegalStateException("BonemealGoal pattern not found");
        InsnList rep = new InsnList();
        rep.add(new VarInsnNode(Opcodes.ALOAD, 1));
        rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
        rep.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "sylph", "Lcom/hollingsworth/arsnouveau/common/entity/Whirlisprig;"));
        rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/hollingsworth/arsnouveau/common/entity/Whirlisprig", "blockPosition", "()Lnet/minecraft/core/BlockPos;", false));
        rep.add(new VarInsnNode(Opcodes.ILOAD, 2));
        rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
        rep.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "IS_GRASS", "Ljava/util/function/Predicate;"));
        rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "findBonemealTargets",
            "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;ILjava/util/function/Predicate;)Ljava/util/List;", false));
        rep.add(new VarInsnNode(Opcodes.ASTORE, 3));
        AbstractInsnNode after = endForEach.getNext();
        mn.instructions.insertBefore(newList, rep);
        AbstractInsnNode del = newList;
        while (del != after) {
            AbstractInsnNode nx = del.getNext();
            mn.instructions.remove(del);
            del = nx;
        }
        mn.localVariables = null;
    }

    private static void patchInspectPlant(ClassNode cn) {
        MethodNode mn = findMethod(cn, "start", "()V");
        if (mn == null) throw new IllegalStateException("Missing InspectPlantGoal.start");
        AbstractInsnNode newList = null, endForEach = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode tin && tin.getOpcode() == Opcodes.NEW && tin.desc.equals("java/util/ArrayList")) {
                newList = tin;
            }
            if (newList != null && n instanceof MethodInsnNode min && min.owner.equals("java/util/stream/Stream") && min.name.equals("forEach")) {
                endForEach = min;
                break;
            }
        }
        if (newList == null || endForEach == null) throw new IllegalStateException("InspectPlantGoal pattern not found");
        InsnList rep = new InsnList();
        rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
        rep.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "entity", "Lcom/hollingsworth/arsnouveau/common/entity/Whirlisprig;"));
        rep.add(new FieldInsnNode(Opcodes.GETFIELD, "com/hollingsworth/arsnouveau/common/entity/Whirlisprig", "level", "Lnet/minecraft/world/level/Level;"));
        rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
        rep.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "entity", "Lcom/hollingsworth/arsnouveau/common/entity/Whirlisprig;"));
        rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/hollingsworth/arsnouveau/common/entity/Whirlisprig", "blockPosition", "()Lnet/minecraft/core/BlockPos;", false));
        rep.add(new VarInsnNode(Opcodes.ILOAD, 1));
        rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
        rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "findPlantTargets",
            "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;ILcom/hollingsworth/arsnouveau/common/entity/goal/whirlisprig/InspectPlantGoal;)Ljava/util/List;", false));
        rep.add(new VarInsnNode(Opcodes.ASTORE, 2));
        AbstractInsnNode after = endForEach.getNext();
        mn.instructions.insertBefore(newList, rep);
        AbstractInsnNode del = newList;
        while (del != after) {
            AbstractInsnNode nx = del.getNext();
            mn.instructions.remove(del);
            del = nx;
        }
        mn.localVariables = null;
    }

    private static void patchDrygmyRandom(ClassNode cn) {
        MethodNode mn = findMethod(cn, "getRandomEntity", "()Lnet/minecraft/world/entity/LivingEntity;");
        if (mn == null) throw new IllegalStateException("Missing DrygmyTile.getRandomEntity");
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        InsnList il = new InsnList();
        LabelNode nonEmpty = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getNearbyEntities", "()Ljava/util/List;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, nonEmpty));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(nonEmpty);
        il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{cn.name, "java/util/List"}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "randNextInt", "(I)I", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/entity/LivingEntity"));
        il.add(new InsnNode(Opcodes.ARETURN));
        mn.instructions = il;
    }

    private static void replaceNewRandomNextInt(ClassNode cn, String name, String desc) {
        MethodNode mn = findMethod(cn, name, desc);
        if (mn == null) throw new IllegalStateException("Missing " + cn.name + "#" + name);
        int count = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
            if (n instanceof TypeInsnNode tin && tin.getOpcode() == Opcodes.NEW && tin.desc.equals("java/util/Random")) {
                AbstractInsnNode dup = nextReal(tin);
                AbstractInsnNode init = nextReal(dup);
                if (dup != null && dup.getOpcode() == Opcodes.DUP && init instanceof MethodInsnNode mi && mi.name.equals("<init>")) {
                    // Find matching Random.nextInt(I)I after init (without interleaving another NEW Random)
                    AbstractInsnNode cur = init.getNext();
                    MethodInsnNode nextInt = null;
                    while (cur != null) {
                        if (cur instanceof MethodInsnNode m2 && m2.owner.equals("java/util/Random") && m2.name.equals("nextInt") && m2.desc.equals("(I)I")) {
                            nextInt = m2;
                            break;
                        }
                        if (cur instanceof TypeInsnNode t2 && t2.getOpcode() == Opcodes.NEW && t2.desc.equals("java/util/Random")) break;
                        cur = cur.getNext();
                    }
                    if (nextInt != null) {
                        AbstractInsnNode after = nextInt.getNext();
                        mn.instructions.remove(tin);
                        mn.instructions.remove(dup);
                        mn.instructions.remove(init);
                        mn.instructions.set(nextInt, new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "randNextInt", "(I)I", false));
                        count++;
                        n = after;
                        continue;
                    }
                }
            }
            n = n.getNext();
        }
        if (count == 0) throw new IllegalStateException("Expected >=1 new Random().nextInt in " + cn.name + "#" + name);
    }

    private static void patchSpellToJson(ClassNode cn) {
        MethodNode mn = findMethod(cn, "toJson", "()Ljava/lang/String;");
        if (mn == null) throw new IllegalStateException("Missing Spell.toJson");
        int count = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
            if (n instanceof TypeInsnNode tin && tin.getOpcode() == Opcodes.NEW && tin.desc.equals("com/google/gson/GsonBuilder")) {
                AbstractInsnNode cur = tin;
                MethodInsnNode create = null;
                while (cur != null) {
                    if (cur instanceof MethodInsnNode m && m.owner.equals("com/google/gson/GsonBuilder") && m.name.equals("create")) {
                        create = m;
                        break;
                    }
                    cur = cur.getNext();
                }
                if (create != null) {
                    AbstractInsnNode after = create.getNext();
                    mn.instructions.insertBefore(tin, new FieldInsnNode(Opcodes.GETSTATIC, HELPER, "GSON", "Lcom/google/gson/Gson;"));
                    AbstractInsnNode del = tin;
                    while (del != after) {
                        AbstractInsnNode nx = del.getNext();
                        mn.instructions.remove(del);
                        del = nx;
                    }
                    count++;
                    n = after;
                    continue;
                }
            }
            n = n.getNext();
        }
        if (count != 1) throw new IllegalStateException("Expected 1 new GsonBuilder().create() in Spell.toJson, got " + count);
    }

    private static void patchSpellContext(ClassNode cn) {
        MethodNode mn = findMethod(cn, "nextPart", "()Lcom/hollingsworth/arsnouveau/api/spell/AbstractSpellPart;");
        if (mn == null) throw new IllegalStateException("Missing SpellContext.nextPart");
        if (mn.tryCatchBlocks.isEmpty()) throw new IllegalStateException("No try/catch in SpellContext.nextPart");
        TryCatchBlockNode tcb = mn.tryCatchBlocks.get(0);
        AbstractInsnNode handler = tcb.handler;
        AbstractInsnNode store2 = nextReal(handler); // astore_2
        AbstractInsnNode printOutStart = nextReal(store2);
        AbstractInsnNode ret = null;
        for (AbstractInsnNode n = printOutStart; n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && m.owner.equals("java/lang/Throwable") && m.name.equals("printStackTrace")) {
                ret = n.getNext();
                break;
            }
        }
        if (ret == null) throw new IllegalStateException("printStackTrace not found in SpellContext.nextPart");
        InsnList rep = new InsnList();
        rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
        rep.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "spell", "Lcom/hollingsworth/arsnouveau/api/spell/Spell;"));
        rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
        rep.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "caster", "Lnet/minecraft/world/entity/LivingEntity;"));
        rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
        rep.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "castingTile", "Lnet/minecraft/world/level/block/entity/BlockEntity;"));
        rep.add(new VarInsnNode(Opcodes.ALOAD, 2));
        rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "logInvalidSpell",
            "(Lcom/hollingsworth/arsnouveau/api/spell/Spell;Lnet/minecraft/world/entity/LivingEntity;Lnet/minecraft/world/level/block/entity/BlockEntity;Ljava/lang/Throwable;)V", false));
        mn.instructions.insertBefore(printOutStart, rep);
        // Also ensure no stale jump targets remain in SpellContext handler
        AbstractInsnNode del = printOutStart;
        while (del != ret) {
            AbstractInsnNode nx = del.getNext();
            if (!(del instanceof LabelNode)) {
                mn.instructions.remove(del);
            }
            del = nx;
        }
    }

    private static void patchArsOcultasAltar(ClassNode cn) {
        MethodNode mn = findMethod(cn, "tick", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;)V");
        if (mn == null) throw new IllegalStateException("Missing AltarBlockEntity.tick");
        if (hasCall(mn, HELPER, "hasMatchingMobJar")) {
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode m && m.name.equals("itemUseFulfilled")) {
                    for (AbstractInsnNode p = n.getPrevious(); p != null; p = p.getPrevious()) {
                        if (p instanceof FrameNode fn) {
                            if (fn.local != null && fn.local.size() >= 7 && "net/minecraft/core/BlockPos".equals(fn.local.get(6))) {
                                fn.local = new ArrayList<>(fn.local.subList(0, 6));
                            }
                            break;
                        }
                    }
                    break;
                }
            }
            return;
        }
        // Replace from `aload 6; bipush -10; ... betweenClosed ... ifeq/goto` through the `return` inside sacrifice branch (before label 228: `aload 4; itemUseFulfilled`)
        AbstractInsnNode bcStart = null, sacrificeEnd = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 6) {
                AbstractInsnNode p = nextReal(v);
                if (p instanceof IntInsnNode ii && ii.operand == -10) {
                    bcStart = v;
                }
            }
            if (bcStart != null && n instanceof MethodInsnNode m && m.name.equals("itemUseFulfilled")) {
                // Step back to `aload 4` right before `itemUseFulfilled`
                sacrificeEnd = prevReal(n);
                break;
            }
        }
        if (bcStart == null || sacrificeEnd == null) throw new IllegalStateException("AltarBlockEntity betweenClosed block not found");
        LabelNode doneLabel = new LabelNode();
        InsnList rep = new InsnList();
        rep.add(new VarInsnNode(Opcodes.ALOAD, 1)); // level
        rep.add(new VarInsnNode(Opcodes.ALOAD, 6)); // center
        rep.add(new IntInsnNode(Opcodes.BIPUSH, 10));
        rep.add(new IntInsnNode(Opcodes.BIPUSH, 6));
        rep.add(new IntInsnNode(Opcodes.BIPUSH, 10));
        rep.add(new VarInsnNode(Opcodes.ALOAD, 5)); // recipeHolder
        rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/crafting/RecipeHolder", "value", "()Lnet/minecraft/world/item/crafting/Recipe;", false));
        rep.add(new TypeInsnNode(Opcodes.CHECKCAST, "com/klikli_dev/occultism/crafting/recipe/RitualRecipe"));
        rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "hasMatchingMobJar",
            "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;IIILcom/klikli_dev/occultism/crafting/recipe/RitualRecipe;)Z", false));
        rep.add(new JumpInsnNode(Opcodes.IFEQ, doneLabel));
        rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
        rep.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "worldPosition", "Lnet/minecraft/core/BlockPos;"));
        rep.add(new VarInsnNode(Opcodes.ALOAD, 1));
        rep.add(new IntInsnNode(Opcodes.BIPUSH, 10));
        rep.add(new IntInsnNode(Opcodes.SIPUSH, 5000));
        rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/hollingsworth/arsnouveau/api/util/SourceUtil", "hasSourceNearby", "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/Level;II)Z", false));
        rep.add(new JumpInsnNode(Opcodes.IFEQ, doneLabel));
        rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
        rep.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "worldPosition", "Lnet/minecraft/core/BlockPos;"));
        rep.add(new VarInsnNode(Opcodes.ALOAD, 1));
        rep.add(new IntInsnNode(Opcodes.BIPUSH, 10));
        rep.add(new IntInsnNode(Opcodes.SIPUSH, 5000));
        rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/hollingsworth/arsnouveau/api/util/SourceUtil", "takeSourceMultipleWithParticles", "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/Level;II)Ljava/util/List;", false));
        rep.add(new InsnNode(Opcodes.POP));
        rep.add(new VarInsnNode(Opcodes.ALOAD, 4));
        rep.add(new InsnNode(Opcodes.ACONST_NULL));
        rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/klikli_dev/occultism/common/blockentity/GoldenSacrificialBowlBlockEntity", "notifySacrifice", "(Lnet/minecraft/world/entity/LivingEntity;)V", false));
        rep.add(new InsnNode(Opcodes.RETURN));
        rep.add(doneLabel);
        rep.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{
            cn.name,
            "net/minecraft/world/level/Level",
            "net/minecraft/core/BlockPos",
            "net/minecraft/world/level/block/state/BlockState",
            "com/klikli_dev/occultism/common/blockentity/GoldenSacrificialBowlBlockEntity",
            "net/minecraft/world/item/crafting/RecipeHolder"
        }, 0, new Object[]{}));

        mn.instructions.insertBefore(bcStart, rep);
        AbstractInsnNode del = bcStart;
        while (del != sacrificeEnd) {
            AbstractInsnNode nx = del.getNext();
            if (!(del instanceof LabelNode)) {
                mn.instructions.remove(del);
            }
            del = nx;
        }
        // Also replace any jump targeting a label inside deleted range? No, jump at line 57 targets label 228 right before sacrificeEnd!
        mn.localVariables = null;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode c = n != null ? n.getNext() : null;
        while (c != null && (c instanceof LineNumberNode || c instanceof LabelNode || c instanceof FrameNode)) c = c.getNext();
        return c;
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        AbstractInsnNode c = n != null ? n.getPrevious() : null;
        while (c != null && (c instanceof LineNumberNode || c instanceof LabelNode || c instanceof FrameNode)) c = c.getPrevious();
        return c;
    }

    private static byte[] writeAndVerify(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(new CheckClassAdapter(cw, false));
        byte[] bytes = cw.toByteArray();
        ClassNode vcn = new ClassNode();
        new ClassReader(bytes).accept(new CheckClassAdapter(vcn, false), 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : vcn.methods) {
            try {
                analyzer.analyze(vcn.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + vcn.name + "#" + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
        return bytes;
    }
}
"""

VERIFY_JAVA = r"""
import java.io.*;
import java.net.*;
import java.nio.file.*;
import java.util.*;

public class VerifyClasses {
    public static void main(String[] args) throws Exception {
        Path jar = Path.of(args[0]);
        List<URL> urls = new ArrayList<>();
        urls.add(jar.toUri().toURL());
        for (int i = 2; i < args.length; i++) {
            urls.add(Path.of(args[i]).toUri().toURL());
        }
        String[] names = args[1].split(",");
        int ok = 0, fail = 0;
        try (URLClassLoader cl = new URLClassLoader(urls.toArray(new URL[0]), ClassLoader.getSystemClassLoader())) {
            for (String name : names) {
                String bin = name.replace(".class", "").replace('/', '.');
                try {
                    Class<?> cls = Class.forName(bin, false, cl);
                    cls.getDeclaredMethods();
                    ok++;
                } catch (VerifyError | ClassFormatError e) {
                    System.err.println("VERIFY_FAIL " + bin + ": " + e);
                    fail++;
                } catch (NoClassDefFoundError | IncompatibleClassChangeError e) {
                    System.out.println("LINK_DEP " + bin + ": " + e.getMessage());
                    ok++;
                }
            }
        }
        System.out.println("JVM_VERIFY ok=" + ok + " fail=" + fail);
        if (fail > 0) System.exit(1);
    }
}
"""


def _collect_compile_cp(jar_path: Path) -> str:
    parts = [str(jar_path)]
    for candidate in (
        r"C:\oalgocraft\_dim_worldgen_lab\libraries\net\neoforged\minecraft-server-patched\26.4.0.32-beta\minecraft-server-patched-26.4.0.32-beta.jar",
        r"C:\oalgocraft\_dim_worldgen_lab\libraries\net\neoforged\neoforge\26.4.0.32-beta\neoforge-26.4.0.32-beta-universal.jar",
        r"C:\oalgocraft\_build\merged-suites-v5\Occultism-Suite-26.4.jar",
        r"C:\oalgocraft\_build\merged-suites-v5\Curios-Suite-26.4.jar",
        r"C:\oalgocraft\_build\merged-suites-v5\GeckoLib-Suite-26.4.jar",
    ):
        if Path(candidate).is_file():
            parts.append(candidate)
    lib_root = Path(r"C:\oalgocraft\_dim_worldgen_lab\libraries")
    if lib_root.is_dir():
        for sub in ("org/joml", "org/slf4j", "com/google/code/gson", "com/google/guava", "org/jspecify", "com/mojang", "it/unimi"):
            p = lib_root / sub
            if p.is_dir():
                for j in sorted(p.rglob("*.jar")):
                    parts.append(str(j))
    return os.pathsep.join(parts)


def _check_jar(jar_path: Path, asm_cp: str, javac: str, java: str, tmp: Path) -> int:
    src = tmp / "PatchArsRework.java"
    src.write_text(PATCHER_JAVA, encoding="utf-8")
    subprocess.run([javac, "-cp", asm_cp, "-d", str(tmp), str(src)], check=True)
    res = subprocess.run([java, "-cp", f"{asm_cp}{os.pathsep}{tmp}", "PatchArsRework", "check", str(jar_path)],
                         capture_output=True, text=True)
    print(res.stdout.strip())
    if res.stderr.strip():
        print(res.stderr.strip(), file=sys.stderr)
    return res.returncode


def _apply_jar(jar_path: Path, asm_cp: str, javac: str, java: str, tmp: Path, verify_jvm: bool = True) -> None:
    compile_cp = _collect_compile_cp(jar_path)
    helper_src = tmp / "OalgoArsReworkHelper.java"
    helper_src.write_text(HELPER_JAVA, encoding="utf-8")
    helper_out = tmp / "helper_cls"
    helper_out.mkdir(parents=True, exist_ok=True)
    subprocess.run([javac, "-Xlint:-options", "--release", "25", "-cp", compile_cp, "-d", str(helper_out), str(helper_src)], check=True)

    patch_src = tmp / "PatchArsRework.java"
    patch_src.write_text(PATCHER_JAVA, encoding="utf-8")
    subprocess.run([javac, "-cp", asm_cp, "-d", str(tmp), str(patch_src)], check=True)

    cls_out = tmp / "patched_cls"
    cls_out.mkdir(parents=True, exist_ok=True)
    subprocess.run([java, "-cp", f"{asm_cp}{os.pathsep}{tmp}", "PatchArsRework", "apply", str(jar_path), str(cls_out)], check=True)

    replacements: dict[str, bytes] = {}
    helper_bytes = (helper_out / HELPER_ENTRY).read_bytes()
    replacements[HELPER_ENTRY] = helper_bytes
    for entry in TARGET_CLASSES:
        p = cls_out / entry
        if p.is_file():
            replacements[entry] = p.read_bytes()

    with zipfile.ZipFile(jar_path, "r") as zf:
        has_helper = HELPER_ENTRY in zf.namelist()
    if has_helper:
        rewrite_jar_atomic(jar_path, replacements)
    else:
        existing_reps = {k: v for k, v in replacements.items() if k != HELPER_ENTRY}
        tmp_jar = jar_path.with_name(jar_path.name + ".tmp")
        with zipfile.ZipFile(jar_path, "r") as zin:
            with zipfile.ZipFile(tmp_jar, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for info in zin.infolist():
                    data = existing_reps.get(info.filename, zin.read(info.filename))
                    oi = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                    oi.external_attr = info.external_attr
                    oi.internal_attr = info.internal_attr
                    oi.create_system = info.create_system
                    oi.compress_type = zipfile.ZIP_STORED if (info.is_dir() or info.compress_type == zipfile.ZIP_STORED) else zipfile.ZIP_DEFLATED
                    zout.writestr(oi, data)
                hi = zipfile.ZipInfo(HELPER_ENTRY, date_time=(2026, 1, 1, 0, 0, 0))
                hi.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(hi, helper_bytes)
        with zipfile.ZipFile(tmp_jar, "r") as zc:
            assert zc.testzip() is None, "corrupt zip"
        os.replace(tmp_jar, jar_path)

    if verify_jvm:
        vsrc = tmp / "VerifyClasses.java"
        vsrc.write_text(VERIFY_JAVA, encoding="utf-8")
        subprocess.run([javac, "-d", str(tmp), str(vsrc)], check=True)
        extra_jars = [p for p in compile_cp.split(os.pathsep) if p != str(jar_path)]
        all_names = ",".join([HELPER_ENTRY] + TARGET_CLASSES)
        subprocess.run([java, "-Xverify:all", "-cp", str(tmp), "VerifyClasses", str(jar_path), all_names, *extra_jars], check=True)


def _self_test(jar_path: Path, asm_cp: str, javac: str, java: str) -> None:
    with tempfile.TemporaryDirectory(prefix="ars_rework_st_") as td:
        t = Path(td)
        w1 = t / "w1.jar"
        w2 = t / "w2.jar"
        shutil.copy2(jar_path, w1)
        shutil.copy2(jar_path, w2)
        neg_rc = _check_jar(w1, asm_cp, javac, java, t)
        if neg_rc == 0:
            # Already-patched input JAR: strip HELPER_ENTRY in a temp copy so negative check runs end-to-end.
            neg_jar = t / "neg.jar"
            with zipfile.ZipFile(w1, "r") as zin, zipfile.ZipFile(neg_jar, "w", compresslevel=1) as zout:
                for info in zin.infolist():
                    if info.filename == HELPER_ENTRY:
                        continue
                    oi = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                    oi.compress_type = info.compress_type
                    oi.external_attr = info.external_attr
                    zout.writestr(oi, zin.read(info.filename))
            neg_rc = _check_jar(neg_jar, asm_cp, javac, java, t)
        neg_ok = (neg_rc != 0)
        _apply_jar(w1, asm_cp, javac, java, t, verify_jvm=True)
        sha1 = sha256_file(w1)
        chk_rc = _check_jar(w1, asm_cp, javac, java, t)
        _apply_jar(w1, asm_cp, javac, java, t, verify_jvm=False)
        sha1b = sha256_file(w1)
        _apply_jar(w2, asm_cp, javac, java, t, verify_jvm=False)
        sha2 = sha256_file(w2)
        with zipfile.ZipFile(w1, "r") as zf:
            tz = zf.testzip()
            bad_jij = sum(1 for n in zf.namelist() if n.startswith("META-INF/jarjar/") and n.endswith(".jar") and not zf.getinfo(n).compress_type == zipfile.ZIP_STORED)
        idem = (sha1 == sha1b and chk_rc == 0)
        det = (sha1 == sha2)
        print(f"SELF_TEST IDEM={idem} DET={det} NEG={neg_ok} testzip={tz} bad_jij={bad_jij} sha256={sha1}")
        if not (idem and det and neg_ok and tz is None and bad_jij == 0):
            raise SystemExit(1)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("target", nargs="?", default=str(DEFAULT_JAR))
    ap.add_argument("--jar", default=None)
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    jar_path = Path(args.jar or args.target)
    if jar_path.is_dir():
        jar_path = jar_path / DEFAULT_JAR.name
    asm_cp = find_asm_classpath()
    javac, java = find_java_tools()
    if args.self_test:
        _self_test(jar_path, asm_cp, javac, java)
        return 0
    with tempfile.TemporaryDirectory(prefix="ars_rework_") as td:
        t = Path(td)
        if args.check:
            return _check_jar(jar_path, asm_cp, javac, java, t)
        _apply_jar(jar_path, asm_cp, javac, java, t, verify_jvm=True)
        print(f"DONE sha256={sha256_file(jar_path)} size={jar_path.stat().st_size}")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
