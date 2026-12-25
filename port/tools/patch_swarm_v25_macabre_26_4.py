#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for macabre-26.4.jar (Wave 3 Slice 16).

Fixes proven live warnings, errors, leaks, and item-loss bugs:
  1. Worldgen far-chunk setBlock ERRORs (`dims_latest.log:9548-9580`, 32x `macabre:moldstone_feature`,
     plus historical 253x `macabre:wastedgrass_feature` and unbounded `StructureFeature` templates up
     to 127x186x107):
     - Emits `com/curseforge/macabrefix/OalgoSafeWorldGenV2.class` (leaving Wave 2's
       `OalgoSafeWorldGen.class` byte-for-byte intact so prior patcher `--check` stays rc=0) with
       `safePlaceInWorld(StructureTemplate, WorldGenLevel, BlockPos, BlockPos,
       StructurePlaceSettings, RandomSource, int)Z`, which probes `WorldGenRegion.isWithinWriteZone`
       (zero reflection / ATs), clips/intersects `StructurePlaceSettings.setBoundingBox(...)` to the
       exact write-zone box, and delegates to `StructureTemplate.placeInWorld(...)`.
     - Rewrites all 3 worldgen `StructureTemplate.placeInWorld` callsites:
       * `com/curseforge/macabrefix/MoldBiomeFeature.lambda$placeTemplate$0`
       * `com/curseforge/macabrefix/WasteBiomeFeature.lambda$placeTree$0`
       * `com/curseforge/macabre/world/features/StructureFeature.place`
  2. Live chunk-save warning (`latest_bb3.log`: `Failed to encode value '0 minecraft:air' to field 'item'`):
     - Emits `com/curseforge/macabrefix/OalgoSkipEmptyItemValueOutput.class` implementing `ValueOutput`,
       skipping `store("item", Codec, value)` when `value instanceof ItemStack s && s.isEmpty()`, plus
       `wrap(AbstractArrow, ValueOutput)ValueOutput` (zero allocation when pickup stack is non-empty).
     - Adds `addAdditionalSaveData(ValueOutput)V` override to all 22 `AbstractArrow` projectile classes
       whose `PROJECTILE_ITEM` is `Blocks.AIR` / `Blocks.CAVE_AIR`, keeping `ThrownItemRenderer`
       visuals unchanged and reload lossless (`AbstractArrow.readAdditionalSaveData` falls back to
       `getDefaultPickupItem()` when `"item"` is omitted).
  3. Unbounded memory leak in `com/curseforge/macabrefix/MacabreVibrations`:
     - `onBlockBreak` appends to static `VIBS` on every block break across all dimensions and only
       prunes inside `nearest()`. Adds `OalgoSafeWorldGenV2.pruneVibrations(List, Level)V` called
       before `VIBS.add(...)` to prune expired same-dimension entries when `size >= 64` and cap total
       size at `256` entries.
  4. Snapshot leak in `com/curseforge/macabrefix/MacabrePlayerCorpseSpawn`:
     - Adds `@SubscribeEvent public static void oalgo$onPlayerLogout(PlayerLoggedOutEvent)` to remove
       stale `SNAPSHOTS` entries on logout (e.g. when `keepInventory` skips `LivingDropsEvent`).
  5. Construct UUID collision / item loss in `com/curseforge/macabrefix/MacabreConstructOpen.onDeploy`:
     - Replaces `UUIDUtil.createOfflinePlayerUUID("construct_" + level.getGameTime())` with
       `UUID.randomUUID()` and guards `stack.shrink(1)` on the boolean returned by `addFreshEntity(c)`.

No ClassWriter.COMPUTE_FRAMES is used anywhere: uses ClassReader.EXPAND_FRAMES +
ClassWriter.COMPUTE_MAXS + explicit F_NEW FrameNodes.

Usage:
  python port/tools/patch_swarm_v25_macabre_26_4.py --check [--jar PATH]
  python port/tools/patch_swarm_v25_macabre_26_4.py --apply [--jar PATH]
  python port/tools/patch_swarm_v25_macabre_26_4.py --self-test [--jar PATH]
"""
from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import atomic_replace, find_asm_paths, find_java_tool, verify_zip_integrity

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\missing-mods-staged\macabre-26.4.jar")
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

HELPER_WG = "com/curseforge/macabrefix/OalgoSafeWorldGenV2.class"
HELPER_VO = "com/curseforge/macabrefix/OalgoSkipEmptyItemValueOutput.class"

TEMPLATE_FEATURE_CLASSES = (
    "com/curseforge/macabrefix/MoldBiomeFeature.class",
    "com/curseforge/macabrefix/WasteBiomeFeature.class",
    "com/curseforge/macabre/world/features/StructureFeature.class",
)

AIR_ARROW_CLASSES = tuple(
    f"com/curseforge/macabre/entity/{name}.class"
    for name in (
        "BaalAttackEntity",
        "BaalWhirlpoolProjEntity",
        "BlasterProjEntity",
        "BloodBlastEntity",
        "BloodslashProjEntity",
        "BubbleProjEntity",
        "DaggerInvProjEntity",
        "FireWaveEntity",
        "GomoriaHandProjEntity",
        "MorphegorBubbleEntity",
        "MorphegorVomitEntity",
        "PutridProjEntity",
        "SmiteProjEntity",
        "SpearProjectileEntity",
        "SpitterProjectileEntity",
        "ValamonBoneWaveEntity",
        "ValamonEyeEntity",
        "ValamonGutsEntity",
        "ValamonWaveEntity",
        "Wave1Entity",
        "WaveProjectileEntity",
        "WhrilpoolProjEntity",
    )
)

VIBRATIONS_CLASS = "com/curseforge/macabrefix/MacabreVibrations.class"
CORPSE_CLASS = "com/curseforge/macabrefix/MacabrePlayerCorpseSpawn.class"
CONSTRUCT_CLASS = "com/curseforge/macabrefix/MacabreConstructOpen.class"

JAVA_PATCHER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;

public class PatchMacabreV25 {
    private static final String HELPER_WG_OWNER = "com/curseforge/macabrefix/OalgoSafeWorldGenV2";
    private static final String HELPER_VO_OWNER = "com/curseforge/macabrefix/OalgoSkipEmptyItemValueOutput";

    private static final String ST = "net/minecraft/world/level/levelgen/structure/templatesystem/StructureTemplate";
    private static final String SPS = "net/minecraft/world/level/levelgen/structure/templatesystem/StructurePlaceSettings";
    private static final String SLA = "net/minecraft/world/level/ServerLevelAccessor";
    private static final String WGL = "net/minecraft/world/level/WorldGenLevel";
    private static final String WGR = "net/minecraft/server/level/WorldGenRegion";
    private static final String CP = "net/minecraft/world/level/ChunkPos";
    private static final String BP = "net/minecraft/core/BlockPos";
    private static final String BB = "net/minecraft/world/level/levelgen/structure/BoundingBox";
    private static final String RS = "net/minecraft/util/RandomSource";
    private static final String LEVEL = "net/minecraft/world/level/Level";
    private static final String VO = "net/minecraft/world/level/storage/ValueOutput";
    private static final String VOL = "net/minecraft/world/level/storage/ValueOutput$ValueOutputList";
    private static final String TOL = "net/minecraft/world/level/storage/ValueOutput$TypedOutputList";
    private static final String CODEC = "com/mojang/serialization/Codec";
    private static final String MAP_CODEC = "com/mojang/serialization/MapCodec";
    private static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";
    private static final String ABSTRACT_ARROW = "net/minecraft/world/entity/projectile/arrow/AbstractArrow";
    private static final String VIB = "com/curseforge/macabrefix/MacabreVibrations$Vib";
    private static final String LOGOUT_EVENT = "net/neoforged/neoforge/event/entity/player/PlayerEvent$PlayerLoggedOutEvent";
    private static final String SUBSCRIBE_EVENT = "Lnet/neoforged/bus/api/SubscribeEvent;";

    private static final String PLACE_DESC = "(L" + SLA + ";L" + BP + ";L" + BP + ";L" + SPS + ";L" + RS + ";I)Z";
    private static final String SAFE_PLACE_DESC = "(L" + ST + ";L" + WGL + ";L" + BP + ";L" + BP + ";L" + SPS + ";L" + RS + ";I)Z";
    private static final String PRUNE_DESC = "(Ljava/util/List;L" + LEVEL + ";)V";

    private static final Set<String> TEMPLATE_CLASSES = Set.of(
        "com/curseforge/macabrefix/MoldBiomeFeature",
        "com/curseforge/macabrefix/WasteBiomeFeature",
        "com/curseforge/macabre/world/features/StructureFeature"
    );

    private static final Set<String> AIR_ARROWS = Set.of(
        "com/curseforge/macabre/entity/BaalAttackEntity",
        "com/curseforge/macabre/entity/BaalWhirlpoolProjEntity",
        "com/curseforge/macabre/entity/BlasterProjEntity",
        "com/curseforge/macabre/entity/BloodBlastEntity",
        "com/curseforge/macabre/entity/BloodslashProjEntity",
        "com/curseforge/macabre/entity/BubbleProjEntity",
        "com/curseforge/macabre/entity/DaggerInvProjEntity",
        "com/curseforge/macabre/entity/FireWaveEntity",
        "com/curseforge/macabre/entity/GomoriaHandProjEntity",
        "com/curseforge/macabre/entity/MorphegorBubbleEntity",
        "com/curseforge/macabre/entity/MorphegorVomitEntity",
        "com/curseforge/macabre/entity/PutridProjEntity",
        "com/curseforge/macabre/entity/SmiteProjEntity",
        "com/curseforge/macabre/entity/SpearProjectileEntity",
        "com/curseforge/macabre/entity/SpitterProjectileEntity",
        "com/curseforge/macabre/entity/ValamonBoneWaveEntity",
        "com/curseforge/macabre/entity/ValamonEyeEntity",
        "com/curseforge/macabre/entity/ValamonGutsEntity",
        "com/curseforge/macabre/entity/ValamonWaveEntity",
        "com/curseforge/macabre/entity/Wave1Entity",
        "com/curseforge/macabre/entity/WaveProjectileEntity",
        "com/curseforge/macabre/entity/WhrilpoolProjEntity"
    );

    private static byte[] buildHelperWG() {
        ClassNode cn = new ClassNode();
        cn.version = Opcodes.V21;
        cn.access = Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER;
        cn.name = HELPER_WG_OWNER;
        cn.superName = "java/lang/Object";

        // private <init>()
        MethodNode init = new MethodNode(Opcodes.ACC_PRIVATE, "<init>", "()V", null, null);
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        init.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        init.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(init);

        // public static boolean safePlaceInWorld(template, level, pos, pivot, settings, rand, flags)
        MethodNode sp = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "safePlaceInWorld", SAFE_PLACE_DESC, null, null);
        InsnList il = sp.instructions;
        LabelNode doPlace = new LabelNode();
        LabelNode probeLoop = new LabelNode();
        LabelNode probeEnd = new LabelNode();
        LabelNode noCur = new LabelNode();

        // if (level instanceof WorldGenRegion)
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, WGR));
        il.add(new JumpInsnNode(Opcodes.IFEQ, doPlace));

        // wgr = (WorldGenRegion) level (slot 7)
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, WGR));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));
        // ChunkPos c = wgr.getCenter(); cx = c.x() (slot 8); cz = c.z() (slot 9)
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, WGR, "getCenter", "()L" + CP + ";", false));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CP, "x", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CP, "z", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 9));
        // int r = 0 (slot 10)
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 10));

        // while (r < 8 && wgr.isWithinWriteZone(new BlockPos((cx + r + 1) << 4, 0, cz << 4))) r++;
        Object[] loopLocals = new Object[] { ST, WGL, BP, BP, SPS, RS, Opcodes.INTEGER, WGR, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER };
        il.add(probeLoop);
        il.add(new FrameNode(Opcodes.F_NEW, loopLocals.length, loopLocals, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 8));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, probeEnd));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new TypeInsnNode(Opcodes.NEW, BP));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new InsnNode(Opcodes.ICONST_4));
        il.add(new InsnNode(Opcodes.ISHL));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new InsnNode(Opcodes.ICONST_4));
        il.add(new InsnNode(Opcodes.ISHL));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, BP, "<init>", "(III)V", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, WGR, "isWithinWriteZone", "(L" + BP + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, probeEnd));
        il.add(new IincInsnNode(10, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, probeLoop));

        il.add(probeEnd);
        il.add(new FrameNode(Opcodes.F_NEW, loopLocals.length, loopLocals, 0, new Object[0]));
        // minX = (cx - r) << 4 (11); maxX = ((cx + r) << 4) + 15 (12)
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new InsnNode(Opcodes.ICONST_4));
        il.add(new InsnNode(Opcodes.ISHL));
        il.add(new VarInsnNode(Opcodes.ISTORE, 11));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new InsnNode(Opcodes.ICONST_4));
        il.add(new InsnNode(Opcodes.ISHL));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 15));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ISTORE, 12));
        // minZ = (cz - r) << 4 (13); maxZ = ((cz + r) << 4) + 15 (14)
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new InsnNode(Opcodes.ICONST_4));
        il.add(new InsnNode(Opcodes.ISHL));
        il.add(new VarInsnNode(Opcodes.ISTORE, 13));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new InsnNode(Opcodes.ICONST_4));
        il.add(new InsnNode(Opcodes.ISHL));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 15));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ISTORE, 14));
        // minY = level.getMinY() (15); maxY = level.getMaxY() - 1 (16)
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, WGL, "getMinY", "()I", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, 15));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, WGL, "getMaxY", "()I", true));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new VarInsnNode(Opcodes.ISTORE, 16));

        // BoundingBox cur = settings.getBoundingBox(); (17)
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SPS, "getBoundingBox", "()L" + BB + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 17));
        il.add(new VarInsnNode(Opcodes.ALOAD, 17));
        il.add(new JumpInsnNode(Opcodes.IFNULL, noCur));
        // Intersect cur with write-zone box
        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new VarInsnNode(Opcodes.ALOAD, 17));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BB, "minX", "()I", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 11));
        il.add(new VarInsnNode(Opcodes.ILOAD, 15));
        il.add(new VarInsnNode(Opcodes.ALOAD, 17));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BB, "minY", "()I", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 15));
        il.add(new VarInsnNode(Opcodes.ILOAD, 13));
        il.add(new VarInsnNode(Opcodes.ALOAD, 17));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BB, "minZ", "()I", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 13));
        il.add(new VarInsnNode(Opcodes.ILOAD, 12));
        il.add(new VarInsnNode(Opcodes.ALOAD, 17));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BB, "maxX", "()I", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 12));
        il.add(new VarInsnNode(Opcodes.ILOAD, 16));
        il.add(new VarInsnNode(Opcodes.ALOAD, 17));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BB, "maxY", "()I", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 16));
        il.add(new VarInsnNode(Opcodes.ILOAD, 14));
        il.add(new VarInsnNode(Opcodes.ALOAD, 17));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BB, "maxZ", "()I", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 14));
        // if (minX > maxX || minY > maxY || minZ > maxZ) return false;
        LabelNode emptyBox = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new VarInsnNode(Opcodes.ILOAD, 12));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, emptyBox));
        il.add(new VarInsnNode(Opcodes.ILOAD, 15));
        il.add(new VarInsnNode(Opcodes.ILOAD, 16));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, emptyBox));
        il.add(new VarInsnNode(Opcodes.ILOAD, 13));
        il.add(new VarInsnNode(Opcodes.ILOAD, 14));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPLE, noCur));
        Object[] fullLocals = new Object[] {
            ST, WGL, BP, BP, SPS, RS, Opcodes.INTEGER, WGR,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, BB
        };
        il.add(emptyBox);
        il.add(new FrameNode(Opcodes.F_NEW, fullLocals.length, fullLocals, 0, new Object[0]));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(noCur);
        il.add(new FrameNode(Opcodes.F_NEW, fullLocals.length, fullLocals, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new TypeInsnNode(Opcodes.NEW, BB));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new VarInsnNode(Opcodes.ILOAD, 15));
        il.add(new VarInsnNode(Opcodes.ILOAD, 13));
        il.add(new VarInsnNode(Opcodes.ILOAD, 12));
        il.add(new VarInsnNode(Opcodes.ILOAD, 16));
        il.add(new VarInsnNode(Opcodes.ILOAD, 14));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, BB, "<init>", "(IIIIII)V", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SPS, "setBoundingBox", "(L" + BB + ";)L" + SPS + ";", false));
        il.add(new InsnNode(Opcodes.POP));

        Object[] entryLocals = new Object[] { ST, WGL, BP, BP, SPS, RS, Opcodes.INTEGER };
        il.add(doPlace);
        il.add(new FrameNode(Opcodes.F_NEW, entryLocals.length, entryLocals, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ST, "placeInWorld", PLACE_DESC, false));
        il.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(sp);

        // public static void pruneVibrations(List vibs, Level level)
        MethodNode pv = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "pruneVibrations", PRUNE_DESC, null, null);
        InsnList pil = pv.instructions;
        LabelNode donePrune = new LabelNode();
        LabelNode iterLoop = new LabelNode();
        LabelNode iterEnd = new LabelNode();
        LabelNode keepItem = new LabelNode();
        LabelNode trimLoop = new LabelNode();

        pil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pil.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        pil.add(new IntInsnNode(Opcodes.BIPUSH, 64));
        pil.add(new JumpInsnNode(Opcodes.IF_ICMPLT, donePrune));

        // long now = level.getGameTime(); (slot 2..3)
        pil.add(new VarInsnNode(Opcodes.ALOAD, 1));
        pil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getGameTime", "()J", false));
        pil.add(new VarInsnNode(Opcodes.LSTORE, 2));
        // Iterator it = vibs.iterator(); (slot 4)
        pil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pil.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true));
        pil.add(new VarInsnNode(Opcodes.ASTORE, 4));

        Object[] pLoop = new Object[] { "java/util/List", LEVEL, Opcodes.LONG, "java/util/Iterator" };
        pil.add(iterLoop);
        pil.add(new FrameNode(Opcodes.F_NEW, pLoop.length, pLoop, 0, new Object[0]));
        pil.add(new VarInsnNode(Opcodes.ALOAD, 4));
        pil.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        pil.add(new JumpInsnNode(Opcodes.IFEQ, iterEnd));
        pil.add(new VarInsnNode(Opcodes.ALOAD, 4));
        pil.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        pil.add(new TypeInsnNode(Opcodes.CHECKCAST, VIB));
        pil.add(new VarInsnNode(Opcodes.ASTORE, 5));
        pil.add(new VarInsnNode(Opcodes.ALOAD, 5));
        pil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VIB, "level", "()L" + LEVEL + ";", false));
        pil.add(new VarInsnNode(Opcodes.ALOAD, 1));
        pil.add(new JumpInsnNode(Opcodes.IF_ACMPNE, keepItem));
        pil.add(new VarInsnNode(Opcodes.ALOAD, 5));
        pil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VIB, "expire", "()J", false));
        pil.add(new VarInsnNode(Opcodes.LLOAD, 2));
        pil.add(new InsnNode(Opcodes.LCMP));
        pil.add(new JumpInsnNode(Opcodes.IFGE, keepItem));
        pil.add(new VarInsnNode(Opcodes.ALOAD, 4));
        pil.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "remove", "()V", true));
        pil.add(keepItem);
        pil.add(new FrameNode(Opcodes.F_NEW, pLoop.length, pLoop, 0, new Object[0]));
        pil.add(new JumpInsnNode(Opcodes.GOTO, iterLoop));

        pil.add(iterEnd);
        pil.add(new FrameNode(Opcodes.F_NEW, pLoop.length, pLoop, 0, new Object[0]));
        // if (vibs.size() > 256) vibs.subList(0, vibs.size() - 256).clear();
        pil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pil.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        pil.add(new IntInsnNode(Opcodes.SIPUSH, 256));
        pil.add(new JumpInsnNode(Opcodes.IF_ICMPLE, donePrune));
        pil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pil.add(new InsnNode(Opcodes.ICONST_0));
        pil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pil.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        pil.add(new IntInsnNode(Opcodes.SIPUSH, 256));
        pil.add(new InsnNode(Opcodes.ISUB));
        pil.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "subList", "(II)Ljava/util/List;", true));
        pil.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "clear", "()V", true));

        pil.add(donePrune);
        pil.add(new FrameNode(Opcodes.F_NEW, 2, new Object[] { "java/util/List", LEVEL }, 0, new Object[0]));
        pil.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(pv);

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static void addForward(ClassNode cn, String name, String desc, int[] argOpcodes, int retOpcode) {
        MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC, name, desc, null, null);
        InsnList il = m.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, HELPER_VO_OWNER, "delegate", "L" + VO + ";"));
        int slot = 1;
        for (int op : argOpcodes) {
            il.add(new VarInsnNode(op, slot));
            slot += (op == Opcodes.LLOAD || op == Opcodes.DLOAD) ? 2 : 1;
        }
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, VO, name, desc, true));
        il.add(new InsnNode(retOpcode));
        cn.methods.add(m);
    }

    private static byte[] buildHelperVO() {
        ClassNode cn = new ClassNode();
        cn.version = Opcodes.V21;
        cn.access = Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER;
        cn.name = HELPER_VO_OWNER;
        cn.superName = "java/lang/Object";
        cn.interfaces.add(VO);

        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL, "delegate", "L" + VO + ";", null, null));

        // private <init>(ValueOutput)
        MethodNode init = new MethodNode(Opcodes.ACC_PRIVATE, "<init>", "(L" + VO + ";)V", null, null);
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        init.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        init.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, HELPER_VO_OWNER, "delegate", "L" + VO + ";"));
        init.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(init);

        // public static ValueOutput wrap(AbstractArrow arrow, ValueOutput out)
        MethodNode wrap = new MethodNode(
            Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
            "wrap",
            "(L" + ABSTRACT_ARROW + ";L" + VO + ";)L" + VO + ";",
            null,
            null
        );
        InsnList wil = wrap.instructions;
        LabelNode retOrig = new LabelNode();
        wil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        wil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ABSTRACT_ARROW, "getPickupItemStackOrigin", "()L" + ITEM_STACK + ";", false));
        wil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
        wil.add(new JumpInsnNode(Opcodes.IFEQ, retOrig));
        wil.add(new TypeInsnNode(Opcodes.NEW, HELPER_VO_OWNER));
        wil.add(new InsnNode(Opcodes.DUP));
        wil.add(new VarInsnNode(Opcodes.ALOAD, 1));
        wil.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, HELPER_VO_OWNER, "<init>", "(L" + VO + ";)V", false));
        wil.add(new InsnNode(Opcodes.ARETURN));
        wil.add(retOrig);
        wil.add(new FrameNode(Opcodes.F_NEW, 2, new Object[] { ABSTRACT_ARROW, VO }, 0, new Object[0]));
        wil.add(new VarInsnNode(Opcodes.ALOAD, 1));
        wil.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(wrap);

        // store(String key, Codec<T> codec, T value) — skip "item" if empty ItemStack
        MethodNode store = new MethodNode(
            Opcodes.ACC_PUBLIC,
            "store",
            "(Ljava/lang/String;L" + CODEC + ";Ljava/lang/Object;)V",
            null,
            null
        );
        InsnList sil = store.instructions;
        LabelNode doStore = new LabelNode();
        sil.add(new LdcInsnNode("item"));
        sil.add(new VarInsnNode(Opcodes.ALOAD, 1));
        sil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
        sil.add(new JumpInsnNode(Opcodes.IFEQ, doStore));
        sil.add(new VarInsnNode(Opcodes.ALOAD, 3));
        sil.add(new TypeInsnNode(Opcodes.INSTANCEOF, ITEM_STACK));
        sil.add(new JumpInsnNode(Opcodes.IFEQ, doStore));
        sil.add(new VarInsnNode(Opcodes.ALOAD, 3));
        sil.add(new TypeInsnNode(Opcodes.CHECKCAST, ITEM_STACK));
        sil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
        sil.add(new JumpInsnNode(Opcodes.IFEQ, doStore));
        sil.add(new InsnNode(Opcodes.RETURN));
        sil.add(doStore);
        sil.add(new FrameNode(Opcodes.F_NEW, 4, new Object[] { HELPER_VO_OWNER, "java/lang/String", CODEC, "java/lang/Object" }, 0, new Object[0]));
        sil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        sil.add(new FieldInsnNode(Opcodes.GETFIELD, HELPER_VO_OWNER, "delegate", "L" + VO + ";"));
        sil.add(new VarInsnNode(Opcodes.ALOAD, 1));
        sil.add(new VarInsnNode(Opcodes.ALOAD, 2));
        sil.add(new VarInsnNode(Opcodes.ALOAD, 3));
        sil.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, VO, "store", "(Ljava/lang/String;L" + CODEC + ";Ljava/lang/Object;)V", true));
        sil.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(store);

        // Forward all remaining ValueOutput interface methods
        addForward(cn, "storeNullable", "(Ljava/lang/String;L" + CODEC + ";Ljava/lang/Object;)V", new int[]{Opcodes.ALOAD, Opcodes.ALOAD, Opcodes.ALOAD}, Opcodes.RETURN);
        addForward(cn, "store", "(L" + MAP_CODEC + ";Ljava/lang/Object;)V", new int[]{Opcodes.ALOAD, Opcodes.ALOAD}, Opcodes.RETURN);
        addForward(cn, "putBoolean", "(Ljava/lang/String;Z)V", new int[]{Opcodes.ALOAD, Opcodes.ILOAD}, Opcodes.RETURN);
        addForward(cn, "putByte", "(Ljava/lang/String;B)V", new int[]{Opcodes.ALOAD, Opcodes.ILOAD}, Opcodes.RETURN);
        addForward(cn, "putShort", "(Ljava/lang/String;S)V", new int[]{Opcodes.ALOAD, Opcodes.ILOAD}, Opcodes.RETURN);
        addForward(cn, "putInt", "(Ljava/lang/String;I)V", new int[]{Opcodes.ALOAD, Opcodes.ILOAD}, Opcodes.RETURN);
        addForward(cn, "putLong", "(Ljava/lang/String;J)V", new int[]{Opcodes.ALOAD, Opcodes.LLOAD}, Opcodes.RETURN);
        addForward(cn, "putFloat", "(Ljava/lang/String;F)V", new int[]{Opcodes.ALOAD, Opcodes.FLOAD}, Opcodes.RETURN);
        addForward(cn, "putDouble", "(Ljava/lang/String;D)V", new int[]{Opcodes.ALOAD, Opcodes.DLOAD}, Opcodes.RETURN);
        addForward(cn, "putString", "(Ljava/lang/String;Ljava/lang/String;)V", new int[]{Opcodes.ALOAD, Opcodes.ALOAD}, Opcodes.RETURN);
        addForward(cn, "putIntArray", "(Ljava/lang/String;[I)V", new int[]{Opcodes.ALOAD, Opcodes.ALOAD}, Opcodes.RETURN);
        addForward(cn, "child", "(Ljava/lang/String;)L" + VO + ";", new int[]{Opcodes.ALOAD}, Opcodes.ARETURN);
        addForward(cn, "childrenList", "(Ljava/lang/String;)L" + VOL + ";", new int[]{Opcodes.ALOAD}, Opcodes.ARETURN);
        addForward(cn, "list", "(Ljava/lang/String;L" + CODEC + ";)L" + TOL + ";", new int[]{Opcodes.ALOAD, Opcodes.ALOAD}, Opcodes.ARETURN);
        addForward(cn, "discard", "(Ljava/lang/String;)V", new int[]{Opcodes.ALOAD}, Opcodes.RETURN);
        addForward(cn, "isEmpty", "()Z", new int[0], Opcodes.IRETURN);

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static ClassNode readClass(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    private static byte[] writeClass(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && (n instanceof LabelNode || n instanceof LineNumberNode || n instanceof FrameNode)) {
            n = n.getNext();
        }
        return n;
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        while (n != null && (n instanceof LabelNode || n instanceof LineNumberNode || n instanceof FrameNode)) {
            n = n.getPrevious();
        }
        return n;
    }

    private static boolean hasAddSaveData(ClassNode cn) {
        for (MethodNode m : cn.methods) {
            if ("addAdditionalSaveData".equals(m.name) && ("(L" + VO + ";)V").equals(m.desc)) return true;
        }
        return false;
    }

    private static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) return true;
        }
        return false;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inDir = Paths.get(args[1]);
        Path outDir = Paths.get(args[2]);
        Path outWG = Paths.get(args[3]);
        Path outVO = Paths.get(args[4]);

        byte[] expectedWG = buildHelperWG();
        byte[] expectedVO = buildHelperVO();

        Path inWG = inDir.resolve("OalgoSafeWorldGenV2.class");
        Path inVO = inDir.resolve("OalgoSkipEmptyItemValueOutput.class");
        boolean wgOk = Files.isRegularFile(inWG) && Arrays.equals(Files.readAllBytes(inWG), expectedWG);
        boolean voOk = Files.isRegularFile(inVO) && Arrays.equals(Files.readAllBytes(inVO), expectedVO);

        int unpatched = 0;
        int patched = 0;
        Map<String, byte[]> outputs = new LinkedHashMap<>();

        // 1. Template features -> OalgoSafeWorldGenV2.safePlaceInWorld
        for (String cls : TEMPLATE_CLASSES) {
            String base = cls.substring(cls.lastIndexOf('/') + 1) + ".class";
            byte[] raw = Files.readAllBytes(inDir.resolve(base));
            ClassNode cn = readClass(raw);
            int localRaw = 0, localSafe = 0;
            for (MethodNode m : cn.methods) {
                for (AbstractInsnNode insn : m.instructions.toArray()) {
                    if (insn instanceof MethodInsnNode mi) {
                        if (mi.getOpcode() == Opcodes.INVOKEVIRTUAL && ST.equals(mi.owner) && "placeInWorld".equals(mi.name) && PLACE_DESC.equals(mi.desc)) {
                            localRaw++;
                            m.instructions.set(mi, new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER_WG_OWNER, "safePlaceInWorld", SAFE_PLACE_DESC, false));
                        } else if (mi.getOpcode() == Opcodes.INVOKESTATIC && HELPER_WG_OWNER.equals(mi.owner) && "safePlaceInWorld".equals(mi.name) && SAFE_PLACE_DESC.equals(mi.desc)) {
                            localSafe++;
                        }
                    }
                }
            }
            if (localRaw == 0 && localSafe == 0) throw new IllegalStateException("No placeInWorld site in " + cls);
            if (localRaw > 0) {
                unpatched += localRaw;
                outputs.put(cls + ".class", writeClass(cn));
            } else {
                patched += localSafe;
            }
        }

        // 2. 22 AIR/CAVE_AIR AbstractArrow classes -> override addAdditionalSaveData
        for (String cls : AIR_ARROWS) {
            String base = cls.substring(cls.lastIndexOf('/') + 1) + ".class";
            byte[] raw = Files.readAllBytes(inDir.resolve(base));
            ClassNode cn = readClass(raw);
            if (hasAddSaveData(cn)) {
                // Verify it calls our wrapper
                boolean callsWrap = false;
                for (MethodNode m : cn.methods) {
                    if ("addAdditionalSaveData".equals(m.name) && ("(L" + VO + ";)V").equals(m.desc)) {
                        for (AbstractInsnNode insn : m.instructions) {
                            if (insn instanceof MethodInsnNode mi && HELPER_VO_OWNER.equals(mi.owner) && "wrap".equals(mi.name)) {
                                callsWrap = true;
                            }
                        }
                    }
                }
                if (!callsWrap) throw new IllegalStateException("Unexpected existing addAdditionalSaveData in " + cls);
                patched++;
            } else {
                MethodNode mn = new MethodNode(Opcodes.ACC_PROTECTED, "addAdditionalSaveData", "(L" + VO + ";)V", null, null);
                InsnList il = mn.instructions;
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER_VO_OWNER, "wrap", "(L" + ABSTRACT_ARROW + ";L" + VO + ";)L" + VO + ";", false));
                il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ABSTRACT_ARROW, "addAdditionalSaveData", "(L" + VO + ";)V", false));
                il.add(new InsnNode(Opcodes.RETURN));
                cn.methods.add(mn);
                unpatched++;
                outputs.put(cls + ".class", writeClass(cn));
            }
        }

        // 3. MacabreVibrations.onBlockBreak -> pruneVibrations(VIBS, level) before VIBS.add(...)
        {
            String cls = "com/curseforge/macabrefix/MacabreVibrations";
            ClassNode cn = readClass(Files.readAllBytes(inDir.resolve("MacabreVibrations.class")));
            MethodNode mn = null;
            for (MethodNode m : cn.methods) {
                if ("onBlockBreak".equals(m.name)) mn = m;
            }
            if (mn == null) throw new IllegalStateException("Missing MacabreVibrations.onBlockBreak");
            boolean already = false;
            FieldInsnNode vibsGet = null;
            for (AbstractInsnNode insn : mn.instructions) {
                if (insn instanceof MethodInsnNode mi && HELPER_WG_OWNER.equals(mi.owner) && "pruneVibrations".equals(mi.name)) {
                    already = true;
                }
                if (insn instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC && cls.equals(fi.owner) && "VIBS".equals(fi.name)) {
                    vibsGet = fi;
                }
            }
            if (already) {
                patched++;
            } else {
                if (vibsGet == null) throw new IllegalStateException("Missing VIBS GETSTATIC in MacabreVibrations.onBlockBreak");
                InsnList add = new InsnList();
                add.add(new FieldInsnNode(Opcodes.GETSTATIC, cls, "VIBS", "Ljava/util/List;"));
                add.add(new VarInsnNode(Opcodes.ALOAD, 1));
                add.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER_WG_OWNER, "pruneVibrations", PRUNE_DESC, false));
                mn.instructions.insertBefore(vibsGet, add);
                unpatched++;
                outputs.put(cls + ".class", writeClass(cn));
            }
        }

        // 4. MacabrePlayerCorpseSpawn -> add @SubscribeEvent oalgo$onPlayerLogout
        {
            String cls = "com/curseforge/macabrefix/MacabrePlayerCorpseSpawn";
            ClassNode cn = readClass(Files.readAllBytes(inDir.resolve("MacabrePlayerCorpseSpawn.class")));
            String desc = "(L" + LOGOUT_EVENT + ";)V";
            if (hasMethod(cn, "oalgo$onPlayerLogout", desc)) {
                patched++;
            } else {
                MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "oalgo$onPlayerLogout", desc, null, null);
                mn.visibleAnnotations = new ArrayList<>();
                mn.visibleAnnotations.add(new AnnotationNode(SUBSCRIBE_EVENT));
                InsnList il = mn.instructions;
                il.add(new FieldInsnNode(Opcodes.GETSTATIC, cls, "SNAPSHOTS", "Ljava/util/Map;"));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LOGOUT_EVENT, "getEntity", "()Lnet/minecraft/server/level/ServerPlayer;", false));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerPlayer", "getUUID", "()Ljava/util/UUID;", false));
                il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "remove", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
                il.add(new InsnNode(Opcodes.POP));
                il.add(new InsnNode(Opcodes.RETURN));
                cn.methods.add(mn);
                unpatched++;
                outputs.put(cls + ".class", writeClass(cn));
            }
        }

        // 5. MacabreConstructOpen.onDeploy -> UUID.randomUUID() + guard stack.shrink(1) on addFreshEntity
        {
            String cls = "com/curseforge/macabrefix/MacabreConstructOpen";
            ClassNode cn = readClass(Files.readAllBytes(inDir.resolve("MacabreConstructOpen.class")));
            MethodNode mn = null;
            for (MethodNode m : cn.methods) {
                if ("onDeploy".equals(m.name)) mn = m;
            }
            if (mn == null) throw new IllegalStateException("Missing MacabreConstructOpen.onDeploy");
            boolean hasRandomUuid = false;
            boolean hasGuardedShrink = false;
            MethodInsnNode offlineCall = null;
            MethodInsnNode addCall = null;
            for (AbstractInsnNode insn : mn.instructions) {
                if (insn instanceof MethodInsnNode mi) {
                    if ("java/util/UUID".equals(mi.owner) && "randomUUID".equals(mi.name)) hasRandomUuid = true;
                    if ("net/minecraft/core/UUIDUtil".equals(mi.owner) && "createOfflinePlayerUUID".equals(mi.name)) offlineCall = mi;
                    if ("net/minecraft/server/level/ServerLevel".equals(mi.owner) && "addFreshEntity".equals(mi.name)) addCall = mi;
                }
            }
            if (addCall != null && nextReal(addCall.getNext()) instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ) {
                hasGuardedShrink = true;
            }
            if (hasRandomUuid && hasGuardedShrink && offlineCall == null) {
                patched += 2;
            } else {
                boolean changed = false;
                if (offlineCall != null) {
                    // Replace: aload 4; invokevirtual getGameTime; invokedynamic makeConcat; invokestatic createOfflinePlayerUUID
                    AbstractInsnNode p1 = prevReal(offlineCall.getPrevious()); // invokedynamic
                    AbstractInsnNode p2 = p1 != null ? prevReal(p1.getPrevious()) : null; // getGameTime
                    AbstractInsnNode p3 = p2 != null ? prevReal(p2.getPrevious()) : null; // aload 4
                    if (!(p1 instanceof InvokeDynamicInsnNode) || !(p2 instanceof MethodInsnNode) || !(p3 instanceof VarInsnNode)) {
                        throw new IllegalStateException("Unexpected UUID sequence in MacabreConstructOpen.onDeploy");
                    }
                    mn.instructions.remove(p3);
                    mn.instructions.remove(p2);
                    mn.instructions.remove(p1);
                    mn.instructions.set(offlineCall, new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/UUID", "randomUUID", "()Ljava/util/UUID;", false));
                    unpatched++;
                    changed = true;
                } else if (hasRandomUuid) {
                    patched++;
                } else {
                    throw new IllegalStateException("Missing offline UUID call in MacabreConstructOpen.onDeploy");
                }
                if (!hasGuardedShrink) {
                    if (addCall == null) throw new IllegalStateException("Missing addFreshEntity in MacabreConstructOpen.onDeploy");
                    AbstractInsnNode pop = nextReal(addCall.getNext());
                    if (pop == null || pop.getOpcode() != Opcodes.POP) {
                        throw new IllegalStateException("Expected POP after addFreshEntity in MacabreConstructOpen.onDeploy");
                    }
                    AbstractInsnNode cur = nextReal(pop.getNext()); // aload_1
                    AbstractInsnNode iconst1 = cur != null ? nextReal(cur.getNext()) : null;
                    AbstractInsnNode shrink = iconst1 != null ? nextReal(iconst1.getNext()) : null;
                    AbstractInsnNode ret = shrink != null ? nextReal(shrink.getNext()) : null;
                    if (!(shrink instanceof MethodInsnNode smi) || !"shrink".equals(smi.name) || !(ret instanceof InsnNode ri) || ri.getOpcode() != Opcodes.RETURN) {
                        throw new IllegalStateException("Unexpected shrink sequence in MacabreConstructOpen.onDeploy");
                    }
                    // Jump directly to existing return LabelNode (preserves its exact existing FrameNode!)
                    LabelNode retLbl = null;
                    for (AbstractInsnNode x = shrink.getNext(); x != null && x != ret; x = x.getNext()) {
                        if (x instanceof LabelNode ln) { retLbl = ln; break; }
                    }
                    if (retLbl == null) {
                        retLbl = new LabelNode();
                        mn.instructions.insertBefore(ret, retLbl);
                        mn.instructions.insertBefore(ret, new FrameNode(Opcodes.F_NEW, 3, new Object[] {
                            "net/neoforged/neoforge/event/entity/player/PlayerInteractEvent$RightClickItem",
                            "net/minecraft/world/item/ItemStack",
                            "net/minecraft/nbt/CompoundTag"
                        }, 0, new Object[0]));
                    }
                    mn.instructions.set(pop, new JumpInsnNode(Opcodes.IFEQ, retLbl));
                    unpatched++;
                    changed = true;
                } else {
                    patched++;
                }
                if (changed) {
                    outputs.put(cls + ".class", writeClass(cn));
                }
            }
        }

        if ("check".equals(mode)) {
            if (wgOk && voOk && unpatched == 0 && patched >= 29) {
                System.out.println("CHECK_OK macabre v25 (patched=" + patched + ")");
                System.exit(0);
            }
            System.out.println("NEEDS_PATCH macabre v25 (unpatched=" + unpatched + ", patched=" + patched + ", wgOk=" + wgOk + ", voOk=" + voOk + ")");
            System.exit(1);
        }

        if ("apply".equals(mode)) {
            if (wgOk && voOk && unpatched == 0 && patched >= 29) {
                System.out.println("NOOP_ALREADY_PATCHED macabre v25 (patched=" + patched + ")");
                System.exit(0);
            }
            Files.write(outWG, expectedWG);
            Files.write(outVO, expectedVO);
            for (Map.Entry<String, byte[]> e : outputs.entrySet()) {
                Path target = outDir.resolve(e.getKey().substring(e.getKey().lastIndexOf('/') + 1));
                Files.write(target, e.getValue());
            }
            System.out.println("PATCHED macabre v25 (modified=" + outputs.size() + ", sites=" + unpatched + ")");
            System.exit(0);
        }

        throw new IllegalArgumentException("Unknown mode: " + mode);
    }
}
"""

TARGET_ENTRY_MAP: dict[str, str] = {}
for _cls in (*TEMPLATE_FEATURE_CLASSES, *AIR_ARROW_CLASSES, VIBRATIONS_CLASS, CORPSE_CLASS, CONSTRUCT_CLASS):
    TARGET_ENTRY_MAP[Path(_cls).name] = _cls


def rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp = jar_path.with_suffix(jar_path.suffix + ".v25tmp")
    seen: set[str] = set()
    with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED) as zout:
        for zi in zin.infolist():
            name = zi.filename
            if name in seen:
                continue
            seen.add(name)
            if name in replacements:
                nzi = zipfile.ZipInfo(name, date_time=FIXED_ZIP_TIME)
                nzi.compress_type = zipfile.ZIP_DEFLATED
                nzi.external_attr = 0o100644 << 16
                zout.writestr(nzi, replacements[name])
            else:
                zout.writestr(zi, zin.read(name))
        for name in sorted(replacements):
            if name not in seen:
                nzi = zipfile.ZipInfo(name, date_time=FIXED_ZIP_TIME)
                nzi.compress_type = zipfile.ZIP_DEFLATED
                nzi.external_attr = 0o100644 << 16
                zout.writestr(nzi, replacements[name])
    verify_zip_integrity(tmp)
    atomic_replace(tmp, jar_path)


def run_mode(jar_path: Path, mode: str) -> int:
    if not jar_path.is_file():
        print(f"ERROR: missing jar {jar_path}", file=sys.stderr)
        return 2
    with zipfile.ZipFile(jar_path, "r") as z:
        names = set(z.namelist())
        entries: dict[str, bytes] = {}
        for cls in TARGET_ENTRY_MAP.values():
            if cls not in names:
                print(f"ERROR: missing {cls} in {jar_path}", file=sys.stderr)
                return 2
            entries[Path(cls).name] = z.read(cls)
        if HELPER_WG in names:
            entries[Path(HELPER_WG).name] = z.read(HELPER_WG)
        if HELPER_VO in names:
            entries[Path(HELPER_VO).name] = z.read(HELPER_VO)

    javac = find_java_tool("javac")
    java = find_java_tool("java")
    cp = os.pathsep.join(find_asm_paths())

    with tempfile.TemporaryDirectory(prefix="macabre_v25_") as td:
        td_path = Path(td)
        in_dir = td_path / "in"
        out_dir = td_path / "out"
        in_dir.mkdir()
        out_dir.mkdir()
        for fname, data in entries.items():
            (in_dir / fname).write_bytes(data)
        out_wg = td_path / "out_wg.class"
        out_vo = td_path / "out_vo.class"
        src = td_path / "PatchMacabreV25.java"
        src.write_text(JAVA_PATCHER, encoding="utf-8")
        c = subprocess.run([javac, "-cp", cp, "-d", str(td_path), str(src)], capture_output=True, text=True)
        if c.returncode != 0:
            print(c.stderr, file=sys.stderr)
            return 2
        r = subprocess.run(
            [java, "-cp", f"{td_path}{os.pathsep}{cp}", "PatchMacabreV25", mode, str(in_dir), str(out_dir), str(out_wg), str(out_vo)],
            capture_output=True, text=True,
        )
        print((r.stdout or r.stderr).strip())
        if r.returncode != 0:
            return r.returncode
        if mode == "apply" and out_wg.is_file():
            replacements: dict[str, bytes] = {
                HELPER_WG: out_wg.read_bytes(),
                HELPER_VO: out_vo.read_bytes(),
            }
            for p in sorted(out_dir.glob("*.class")):
                replacements[TARGET_ENTRY_MAP[p.name]] = p.read_bytes()
            rewrite_jar(jar_path, replacements)
            print(f"WROTE {len(replacements)} entries -> {jar_path}")
        return 0


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def check_zip_hygiene(jar_path: Path) -> tuple[bool, int, list[str]]:
    with zipfile.ZipFile(jar_path, "r") as z:
        tz = z.testzip()
        names = z.namelist()
        dups = len(names) - len(set(names))
        bad_jij = []
        for n in names:
            if n.startswith("META-INF/jarjar/") and n.endswith(".jar"):
                with tempfile.NamedTemporaryFile(suffix=".jar", delete=False) as tf:
                    tf.write(z.read(n))
                    tp = Path(tf.name)
                try:
                    with zipfile.ZipFile(tp, "r") as nz:
                        if nz.testzip() is not None:
                            bad_jij.append(n)
                finally:
                    tp.unlink(missing_ok=True)
        return tz is None, dups, bad_jij


def self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="macabre_v25_st_") as td:
        a = Path(td) / "a.jar"
        b = Path(td) / "b.jar"
        shutil.copy2(jar_path, a)
        shutil.copy2(jar_path, b)
        # Apply on a, apply again (idempotence), apply on b (determinism)
        rc_neg = run_mode(a, "check")
        neg = (rc_neg == 1)
        rc_a1 = run_mode(a, "apply")
        if rc_a1 != 0:
            print("FAIL apply a1")
            return 1
        h_a1 = sha256(a)
        rc_chk = run_mode(a, "check")
        if rc_chk != 0:
            print("FAIL check after apply")
            return 1
        rc_a2 = run_mode(a, "apply")
        h_a2 = sha256(a)
        rc_b = run_mode(b, "apply")
        h_b = sha256(b)
        idem = (rc_a2 == 0 and h_a1 == h_a2)
        det = (rc_b == 0 and h_a1 == h_b)
        tz_ok, dups, bad_jij = check_zip_hygiene(a)
        print(f"SELF_TEST IDEM={idem} DET={det} NEG={neg} testzip={'None' if tz_ok else 'BAD'} dups={dups} bad_jij={bad_jij}")
        return 0 if (idem and det and tz_ok and dups == 0 and not bad_jij) else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    mx = ap.add_mutually_exclusive_group(required=True)
    mx.add_argument("--check", action="store_true")
    mx.add_argument("--apply", action="store_true")
    mx.add_argument("--self-test", action="store_true")
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    args = ap.parse_args()
    if args.self_test:
        return self_test(args.jar)
    return run_mode(args.jar, "apply" if args.apply else "check")


if __name__ == "__main__":
    sys.exit(main())
