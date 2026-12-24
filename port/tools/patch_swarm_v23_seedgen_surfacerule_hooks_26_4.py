#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for DistantHorizonsSeedGen ClientWorldgen (#2964/#2965/#2987/#3013).

Fixes live multiplayer SeedGen worldgen data fingerprint mismatch (server 6241255f2081b8c9
vs client 98738a539fbfb4b0 -> 1590ed3061333867 -> f0b8607c3871ff19):

Root cause:
- `SeedSharing.computePrint` hashes `Registries.NOISE_SETTINGS` via `NoiseGeneratorSettings.DIRECT_CODEC`,
  which serializes `NoiseGeneratorSettings.materialRule()`.
- On the dedicated server, three server-start hooks mutate/wrap `NoiseGeneratorSettings.materialRule()` in order:
  1. `Blueprint` (`Abnormals-Suite-26.4.jar`): `ChunkGeneratorModificationManager` loads
     `data/*/modifiers/dimension/chunk_generator/*.json` (`atmospheric_surface_rule.json`,
     `environmental_surface_rule.json`) and runs `SurfaceRuleModifier.modify(ChunkGenerator)`, wrapping
     `NoiseGeneratorSettings.materialRule` in `blueprint:transient_merged` (`TransientMergedRuleSource`).
  2. `TerraBlender` (`GlitchCore-Suite-26.4.jar`) + `AeroBlender` (`Aether-Suite-26.4.jar` JiJ):
     `LevelUtils.initializeOnServerStart` calls `MaterialRuleManager.repopulateRules(registryAccess)` and sets
     `IExtendedNoiseGeneratorSettings.setRuleCategory(OVERWORLD/NETHER/END/THE_AETHER)` on each
     `NoiseBasedChunkGenerator` stem, wrapping `materialRule` (including Blueprint's `transient_merged`) in
     `NamespacedSurfaceRuleSource`.
  3. `Biolith` (`Quark-Suite-26.4.jar`): `MixinMinecraftServer.biolith$prependMaterialRules` prepends any
     registered `SurfaceRuleCollector` rules via `MixinNoiseGeneratorSettings.biolith$setMaterialRule(...)`.
- On a client joining a multiplayer server, `ClientWorldgen.attempt` loads registries standalone without a
  `MinecraftServer`, so none of these hooks ran. Moreover, `data/minecraft/dimension/overworld.json` is skipped
  by `neoforge:conditions` (`not mod_loaded lithostitched`), so `minecraft:overworld` only exists in
  `WorldPresets.getNormalOverworld(loaded)` rather than `ClientWorldgen.stems`.

Fix (OW2 ASM 9.x, ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS + explicit FrameNodes):
- Emits `mobius/seedrenderer/dh/OalgoClientSurfaceRuleHooks.class` which:
  - Builds a `LinkedHashMap<Identifier, LevelStem>` containing `minecraft:overworld` from
    `WorldPresets.getNormalOverworld(loaded)` plus all `ClientWorldgen.stems`.
  - Runs Blueprint `ChunkGeneratorModificationManager` (prepare + apply + prioritized modifier groups) while
    `ResourceManager` is still open.
  - Runs TerraBlender + AeroBlender (`repopulateRules` + `setRuleCategory` for `END` and every `RegionType`
    enum including `OVERWORLD`, `NETHER`, `THE_AETHER` via `Enum.valueOf`), without touching `BiomeSource`.
  - Runs Biolith (`biolith$setMaterialRule`) in exact server-start order.
  - Gracefully ignores `ClassNotFoundException` if any mod is absent and logs applied counts.
- Invokes `OalgoClientSurfaceRuleHooks.apply(loaded, ClientWorldgen.stems, rm)` right before
  `CloseableResourceManager.close()` in `ClientWorldgen.attempt` (zero stackmap changes in `attempt`).
- Automatically upgrades v1/v2-patched JARs cleanly in place.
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

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\missing-mods-staged\DistantHorizonsSeedGen-0.9.1-neoforge-26.4.jar")
TARGET_CLASS = "mobius/seedrenderer/dh/ClientWorldgen.class"
HELPER_CLASS = "mobius/seedrenderer/dh/OalgoClientSurfaceRuleHooks.class"
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

JAVA_HELPER = r"""
import java.nio.file.*;
import java.util.Arrays;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;

public class PatchSeedGenSurfaceRuleHooks {
    private static final String OWNER = "mobius/seedrenderer/dh/ClientWorldgen";
    private static final String HELPER_OWNER = "mobius/seedrenderer/dh/OalgoClientSurfaceRuleHooks";
    private static final String TARGET_NAME = "attempt";
    private static final String TARGET_DESC = "(ZZ)Lnet/minecraft/core/RegistryAccess$Frozen;";
    private static final String APPLY_NAME = "apply";
    private static final String OLD_APPLY_DESC = "(Lnet/minecraft/core/RegistryAccess;Lnet/minecraft/core/Registry;)V";
    private static final String APPLY_DESC = "(Lnet/minecraft/core/RegistryAccess;Lnet/minecraft/core/Registry;Lnet/minecraft/server/packs/resources/ResourceManager;)V";
    private static final String COLLECT_DESC = "(Lnet/minecraft/core/RegistryAccess;Lnet/minecraft/core/Registry;)Ljava/util/Map;";
    private static final String BP_DESC = "(Lnet/minecraft/core/RegistryAccess;Ljava/util/Map;Lnet/minecraft/server/packs/resources/ResourceManager;)I";
    private static final String SUB_DESC = "(Lnet/minecraft/core/RegistryAccess;Ljava/util/Collection;)I";

    private static final String REG_ACCESS = "net/minecraft/core/RegistryAccess";
    private static final String HOLDER_PROVIDER = "net/minecraft/core/HolderLookup$Provider";
    private static final String REGISTRY = "net/minecraft/core/Registry";
    private static final String RES_KEY = "net/minecraft/resources/ResourceKey";
    private static final String IDENTIFIER = "net/minecraft/resources/Identifier";
    private static final String RES_MGR = "net/minecraft/server/packs/resources/ResourceManager";
    private static final String CLOSEABLE_RM = "net/minecraft/server/packs/resources/CloseableResourceManager";
    private static final String PROFILER = "net/minecraft/util/profiling/ProfilerFiller";
    private static final String INACTIVE_PROF = "net/minecraft/util/profiling/InactiveProfiler";
    private static final String DYN_OPS = "com/mojang/serialization/DynamicOps";
    private static final String JSON_OPS = "com/mojang/serialization/JsonOps";
    private static final String REG_OPS = "net/minecraft/resources/RegistryOps";
    private static final String EITHER = "com/mojang/datafixers/util/Either";
    private static final String HOLDER = "net/minecraft/core/Holder";
    private static final String TAG_KEY = "net/minecraft/tags/TagKey";
    private static final String LEVEL_STEM = "net/minecraft/world/level/dimension/LevelStem";
    private static final String WORLD_PRESETS = "net/minecraft/world/level/levelgen/presets/WorldPresets";
    private static final String CHUNK_GEN = "net/minecraft/world/level/chunk/ChunkGenerator";
    private static final String NBCG = "net/minecraft/world/level/levelgen/NoiseBasedChunkGenerator";
    private static final String NGS = "net/minecraft/world/level/levelgen/NoiseGeneratorSettings";
    private static final String END_BIOME_SRC = "net/minecraft/world/level/biome/TheEndBiomeSource";
    private static final String BUILTIN_DIMS = "net/minecraft/world/level/dimension/BuiltinDimensionTypes";
    private static final String MAT_RULE = "net/minecraft/world/level/levelgen/material/rule/MaterialRule";
    private static final String MAT_RULES = "net/minecraft/world/level/levelgen/material/MaterialRules";
    private static final String LOGGER_OWNER = "mobius/seedrenderer/SeedRenderer";

    private static void emitGetMethod(InsnList insns, String methodLookup, String name, String... paramInternalTypes) {
        insns.add(new LdcInsnNode(name));
        pushInt(insns, paramInternalTypes.length);
        insns.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Class"));
        for (int i = 0; i < paramInternalTypes.length; i++) {
            insns.add(new InsnNode(Opcodes.DUP));
            pushInt(insns, i);
            insns.add(new LdcInsnNode(Type.getObjectType(paramInternalTypes[i])));
            insns.add(new InsnNode(Opcodes.AASTORE));
        }
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", methodLookup,
                "(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;", false));
    }

    private static void pushInt(InsnList insns, int v) {
        if (v >= -1 && v <= 5) {
            insns.add(new InsnNode(Opcodes.ICONST_0 + v));
        } else {
            insns.add(new IntInsnNode(Opcodes.BIPUSH, v));
        }
    }

    private static MethodNode buildInit() {
        MethodNode mn = new MethodNode(Opcodes.ACC_PRIVATE, "<init>", "()V", null, null);
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        mn.instructions.add(new InsnNode(Opcodes.RETURN));
        return mn;
    }

    private static MethodNode buildCollectStemMap() {
        MethodNode mn = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "collectStemMap", COLLECT_DESC, null, null);
        LabelNode tryStart = new LabelNode();
        LabelNode tryEnd = new LabelNode();
        LabelNode catchOw = new LabelNode();
        LabelNode afterOw = new LabelNode();
        LabelNode loopStart = new LabelNode();
        LabelNode doneLbl = new LabelNode();

        mn.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, catchOw, "java/lang/Throwable"));

        Object[] baseLocals = new Object[]{REG_ACCESS, REGISTRY, "java/util/LinkedHashMap"};
        Object[] loopLocals = new Object[]{REG_ACCESS, REGISTRY, "java/util/LinkedHashMap", "java/util/Iterator"};

        InsnList insns = mn.instructions;
        // slot 2: LinkedHashMap map = new LinkedHashMap();
        insns.add(new TypeInsnNode(Opcodes.NEW, "java/util/LinkedHashMap"));
        insns.add(new InsnNode(Opcodes.DUP));
        insns.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/LinkedHashMap", "<init>", "()V", false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 2));

        // try { LevelStem ow = WorldPresets.getNormalOverworld(loaded); if (ow != null) map.put(LevelStem.OVERWORLD.identifier(), ow); } catch (Throwable ignored) {}
        insns.add(tryStart);
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, WORLD_PRESETS, "getNormalOverworld",
                "(L" + HOLDER_PROVIDER + ";)L" + LEVEL_STEM + ";", false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 3));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 3));
        insns.add(new JumpInsnNode(Opcodes.IFNULL, tryEnd));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new FieldInsnNode(Opcodes.GETSTATIC, LEVEL_STEM, "OVERWORLD", "L" + RES_KEY + ";"));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RES_KEY, "identifier", "()L" + IDENTIFIER + ";", false));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 3));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/LinkedHashMap", "put",
                "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        insns.add(new InsnNode(Opcodes.POP));
        insns.add(tryEnd);
        insns.add(new FrameNode(Opcodes.F_FULL, baseLocals.length, baseLocals, 0, new Object[]{}));
        insns.add(new JumpInsnNode(Opcodes.GOTO, afterOw));

        insns.add(catchOw);
        insns.add(new FrameNode(Opcodes.F_FULL, baseLocals.length, baseLocals, 1, new Object[]{"java/lang/Throwable"}));
        insns.add(new InsnNode(Opcodes.POP));

        insns.add(afterOw);
        insns.add(new FrameNode(Opcodes.F_FULL, baseLocals.length, baseLocals, 0, new Object[]{}));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new JumpInsnNode(Opcodes.IFNULL, doneLbl));

        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, REGISTRY, "entrySet", "()Ljava/util/Set;", true));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 3));

        insns.add(loopStart);
        insns.add(new FrameNode(Opcodes.F_FULL, loopLocals.length, loopLocals, 0, new Object[]{}));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 3));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, doneLbl));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 3));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        insns.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Map$Entry"));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 4));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 4));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getKey", "()Ljava/lang/Object;", true));
        insns.add(new TypeInsnNode(Opcodes.CHECKCAST, RES_KEY));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RES_KEY, "identifier", "()L" + IDENTIFIER + ";", false));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 4));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getValue", "()Ljava/lang/Object;", true));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/LinkedHashMap", "put",
                "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        insns.add(new InsnNode(Opcodes.POP));
        insns.add(new JumpInsnNode(Opcodes.GOTO, loopStart));

        insns.add(doneLbl);
        insns.add(new FrameNode(Opcodes.F_FULL, baseLocals.length, baseLocals, 0, new Object[]{}));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new InsnNode(Opcodes.ARETURN));
        return mn;
    }

    private static MethodNode buildApply() {
        MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, APPLY_NAME, APPLY_DESC, null, null);
        LabelNode retLbl = new LabelNode();
        InsnList insns = mn.instructions;

        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new JumpInsnNode(Opcodes.IFNULL, retLbl));

        // slot 3: Map stemMap = collectStemMap(loaded, stems);
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER_OWNER, "collectStemMap", COLLECT_DESC, false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 3));

        // 1. Blueprint BEFORE TerraBlender (exact server order: blueprint:transient_merged wraps base before TerraBlender wraps in NamespacedSurfaceRuleSource)
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 3));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER_OWNER, "applyBlueprint", BP_DESC, false));
        insns.add(new VarInsnNode(Opcodes.ISTORE, 4));

        // 2. TerraBlender + AeroBlender
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 3));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "values", "()Ljava/util/Collection;", true));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER_OWNER, "applyTerraBlender", SUB_DESC, false));
        insns.add(new VarInsnNode(Opcodes.ISTORE, 5));

        // 3. Biolith
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 3));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "values", "()Ljava/util/Collection;", true));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER_OWNER, "applyBiolith", SUB_DESC, false));
        insns.add(new VarInsnNode(Opcodes.ISTORE, 6));

        insns.add(new FieldInsnNode(Opcodes.GETSTATIC, LOGGER_OWNER, "LOGGER", "Lorg/slf4j/Logger;"));
        insns.add(new LdcInsnNode("Seed Renderer applied client surface rule hooks: blueprint={}, terrablender={}, biolith={}"));
        insns.add(new InsnNode(Opcodes.ICONST_3));
        insns.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
        insns.add(new InsnNode(Opcodes.DUP));
        insns.add(new InsnNode(Opcodes.ICONST_0));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 4));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
        insns.add(new InsnNode(Opcodes.AASTORE));
        insns.add(new InsnNode(Opcodes.DUP));
        insns.add(new InsnNode(Opcodes.ICONST_1));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 5));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
        insns.add(new InsnNode(Opcodes.AASTORE));
        insns.add(new InsnNode(Opcodes.DUP));
        insns.add(new InsnNode(Opcodes.ICONST_2));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 6));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
        insns.add(new InsnNode(Opcodes.AASTORE));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "org/slf4j/Logger", "info",
                "(Ljava/lang/String;[Ljava/lang/Object;)V", true));

        insns.add(retLbl);
        insns.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        insns.add(new InsnNode(Opcodes.RETURN));
        return mn;
    }

    private static MethodNode buildApplyBlueprint() {
        MethodNode mn = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "applyBlueprint", BP_DESC, null, null);
        LabelNode tryStart = new LabelNode();
        LabelNode tryEnd = new LabelNode();
        LabelNode prioLoop = new LabelNode();
        LabelNode prioNext = new LabelNode();
        LabelNode grpLoop = new LabelNode();
        LabelNode stemLoop = new LabelNode();
        LabelNode checkRight = new LabelNode();
        LabelNode matchedLbl = new LabelNode();
        LabelNode modLoop = new LabelNode();
        LabelNode catchCnf = new LabelNode();
        LabelNode catchAny = new LabelNode();
        LabelNode retLbl = new LabelNode();

        mn.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, catchCnf, "java/lang/ClassNotFoundException"));
        mn.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, catchAny, "java/lang/Throwable"));

        Object[] baseLocals = new Object[]{REG_ACCESS, "java/util/Map", RES_MGR, Opcodes.INTEGER};
        Object[] prioLocals = new Object[]{
            REG_ACCESS, "java/util/Map", RES_MGR, Opcodes.INTEGER,
            "java/util/EnumMap", "java/lang/reflect/Method", "java/lang/reflect/Method",
            "java/lang/reflect/Method", "java/lang/reflect/Method",
            "[Ljava/lang/Object;", Opcodes.INTEGER
        };
        Object[] grpLocals = new Object[]{
            REG_ACCESS, "java/util/Map", RES_MGR, Opcodes.INTEGER,
            "java/util/EnumMap", "java/lang/reflect/Method", "java/lang/reflect/Method",
            "java/lang/reflect/Method", "java/lang/reflect/Method",
            "[Ljava/lang/Object;", Opcodes.INTEGER, "java/util/Iterator"
        };
        Object[] stemLocals = new Object[]{
            REG_ACCESS, "java/util/Map", RES_MGR, Opcodes.INTEGER,
            "java/util/EnumMap", "java/lang/reflect/Method", "java/lang/reflect/Method",
            "java/lang/reflect/Method", "java/lang/reflect/Method",
            "[Ljava/lang/Object;", Opcodes.INTEGER, "java/util/Iterator",
            "java/util/List", EITHER, "java/util/Iterator"
        };
        Object[] stemEntryLocals = new Object[]{
            REG_ACCESS, "java/util/Map", RES_MGR, Opcodes.INTEGER,
            "java/util/EnumMap", "java/lang/reflect/Method", "java/lang/reflect/Method",
            "java/lang/reflect/Method", "java/lang/reflect/Method",
            "[Ljava/lang/Object;", Opcodes.INTEGER, "java/util/Iterator",
            "java/util/List", EITHER, "java/util/Iterator",
            "java/util/Map$Entry", IDENTIFIER, LEVEL_STEM
        };
        Object[] modLocals = new Object[]{
            REG_ACCESS, "java/util/Map", RES_MGR, Opcodes.INTEGER,
            "java/util/EnumMap", "java/lang/reflect/Method", "java/lang/reflect/Method",
            "java/lang/reflect/Method", "java/lang/reflect/Method",
            "[Ljava/lang/Object;", Opcodes.INTEGER, "java/util/Iterator",
            "java/util/List", EITHER, "java/util/Iterator",
            "java/util/Map$Entry", IDENTIFIER, LEVEL_STEM,
            "java/util/Iterator"
        };

        InsnList insns = mn.instructions;
        // slot 3: int count = 0
        insns.add(new InsnNode(Opcodes.ICONST_0));
        insns.add(new VarInsnNode(Opcodes.ISTORE, 3));

        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new JumpInsnNode(Opcodes.IFNULL, retLbl));

        insns.add(tryStart);
        // Class<?> mgrCls = Class.forName("com.teamabnormals.blueprint.common.world.modification.chunk.ChunkGeneratorModificationManager");
        insns.add(new LdcInsnNode("com.teamabnormals.blueprint.common.world.modification.chunk.ChunkGeneratorModificationManager"));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Class", "forName", "(Ljava/lang/String;)Ljava/lang/Class;", false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 4)); // temp mgrCls

        // Object mgr = mgrCls.getConstructor(RegistryOps.class).newInstance(loaded.createSerializationContext(JsonOps.INSTANCE));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 4));
        insns.add(new InsnNode(Opcodes.ICONST_1));
        insns.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Class"));
        insns.add(new InsnNode(Opcodes.DUP));
        insns.add(new InsnNode(Opcodes.ICONST_0));
        insns.add(new LdcInsnNode(Type.getObjectType(REG_OPS)));
        insns.add(new InsnNode(Opcodes.AASTORE));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getConstructor",
                "([Ljava/lang/Class;)Ljava/lang/reflect/Constructor;", false));
        insns.add(new InsnNode(Opcodes.ICONST_1));
        insns.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
        insns.add(new InsnNode(Opcodes.DUP));
        insns.add(new InsnNode(Opcodes.ICONST_0));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new FieldInsnNode(Opcodes.GETSTATIC, JSON_OPS, "INSTANCE", "L" + JSON_OPS + ";"));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, HOLDER_PROVIDER, "createSerializationContext",
                "(L" + DYN_OPS + ";)L" + REG_OPS + ";", true));
        insns.add(new InsnNode(Opcodes.AASTORE));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Constructor", "newInstance",
                "([Ljava/lang/Object;)Ljava/lang/Object;", false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 5)); // temp mgr

        // Method prepM = SimpleJsonResourceReloadListener.class.getDeclaredMethod("prepare", ResourceManager.class, ProfilerFiller.class);
        insns.add(new LdcInsnNode(Type.getObjectType("net/minecraft/server/packs/resources/SimpleJsonResourceReloadListener")));
        emitGetMethod(insns, "getDeclaredMethod", "prepare", RES_MGR, PROFILER);
        insns.add(new InsnNode(Opcodes.DUP));
        insns.add(new InsnNode(Opcodes.ICONST_1));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Method", "setAccessible", "(Z)V", false));
        // Object prepared = prepM.invoke(mgr, rm, InactiveProfiler.INSTANCE);
        insns.add(new VarInsnNode(Opcodes.ALOAD, 5));
        insns.add(new InsnNode(Opcodes.ICONST_2));
        insns.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
        insns.add(new InsnNode(Opcodes.DUP));
        insns.add(new InsnNode(Opcodes.ICONST_0));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new InsnNode(Opcodes.AASTORE));
        insns.add(new InsnNode(Opcodes.DUP));
        insns.add(new InsnNode(Opcodes.ICONST_1));
        insns.add(new FieldInsnNode(Opcodes.GETSTATIC, INACTIVE_PROF, "INSTANCE", "L" + INACTIVE_PROF + ";"));
        insns.add(new InsnNode(Opcodes.AASTORE));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Method", "invoke",
                "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;", false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 6)); // temp prepared

        // Method applyM = mgrCls.getDeclaredMethod("apply", Map.class, ResourceManager.class, ProfilerFiller.class);
        insns.add(new VarInsnNode(Opcodes.ALOAD, 4));
        emitGetMethod(insns, "getDeclaredMethod", "apply", "java/util/Map", RES_MGR, PROFILER);
        insns.add(new InsnNode(Opcodes.DUP));
        insns.add(new InsnNode(Opcodes.ICONST_1));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Method", "setAccessible", "(Z)V", false));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 5));
        insns.add(new InsnNode(Opcodes.ICONST_3));
        insns.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
        insns.add(new InsnNode(Opcodes.DUP));
        insns.add(new InsnNode(Opcodes.ICONST_0));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 6));
        insns.add(new InsnNode(Opcodes.AASTORE));
        insns.add(new InsnNode(Opcodes.DUP));
        insns.add(new InsnNode(Opcodes.ICONST_1));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new InsnNode(Opcodes.AASTORE));
        insns.add(new InsnNode(Opcodes.DUP));
        insns.add(new InsnNode(Opcodes.ICONST_2));
        insns.add(new FieldInsnNode(Opcodes.GETSTATIC, INACTIVE_PROF, "INSTANCE", "L" + INACTIVE_PROF + ";"));
        insns.add(new InsnNode(Opcodes.AASTORE));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Method", "invoke",
                "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;", false));
        insns.add(new InsnNode(Opcodes.POP));

        // Field f = mgrCls.getDeclaredField("prioritizedModifiers"); f.setAccessible(true); EnumMap pm = (EnumMap) f.get(mgr);
        insns.add(new VarInsnNode(Opcodes.ALOAD, 4));
        insns.add(new LdcInsnNode("prioritizedModifiers"));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getDeclaredField",
                "(Ljava/lang/String;)Ljava/lang/reflect/Field;", false));
        insns.add(new InsnNode(Opcodes.DUP));
        insns.add(new InsnNode(Opcodes.ICONST_1));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Field", "setAccessible", "(Z)V", false));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 5));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Field", "get",
                "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        insns.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/EnumMap"));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 4)); // slot 4: EnumMap pm

        // slot 5: Method groupSelector = ObjectModifierGroup.selector()
        insns.add(new LdcInsnNode("com.teamabnormals.blueprint.core.util.modification.ObjectModifierGroup"));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Class", "forName", "(Ljava/lang/String;)Ljava/lang/Class;", false));
        insns.add(new InsnNode(Opcodes.DUP));
        emitGetMethod(insns, "getMethod", "selector");
        insns.add(new VarInsnNode(Opcodes.ASTORE, 5));
        // slot 6: Method groupModifiers = ObjectModifierGroup.modifiers()
        emitGetMethod(insns, "getMethod", "modifiers");
        insns.add(new VarInsnNode(Opcodes.ASTORE, 6));

        // slot 7: Method selSelect = ConditionedResourceSelector.select()
        insns.add(new LdcInsnNode("com.teamabnormals.blueprint.core.util.modification.selection.ConditionedResourceSelector"));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Class", "forName", "(Ljava/lang/String;)Ljava/lang/Class;", false));
        emitGetMethod(insns, "getMethod", "select");
        insns.add(new VarInsnNode(Opcodes.ASTORE, 7));

        // slot 8: Method modModify = ObjectModifier.modify(Object)
        insns.add(new LdcInsnNode("com.teamabnormals.blueprint.core.util.modification.ObjectModifier"));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Class", "forName", "(Ljava/lang/String;)Ljava/lang/Class;", false));
        emitGetMethod(insns, "getMethod", "modify", "java/lang/Object");
        insns.add(new VarInsnNode(Opcodes.ASTORE, 8));

        // slot 9: Object[] prios = EventPriority.values()
        insns.add(new LdcInsnNode("net.neoforged.bus.api.EventPriority"));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Class", "forName", "(Ljava/lang/String;)Ljava/lang/Class;", false));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getEnumConstants", "()[Ljava/lang/Object;", false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 9));

        // slot 10: int pi = 0
        insns.add(new InsnNode(Opcodes.ICONST_0));
        insns.add(new VarInsnNode(Opcodes.ISTORE, 10));

        insns.add(prioLoop);
        insns.add(new FrameNode(Opcodes.F_FULL, prioLocals.length, prioLocals, 0, new Object[]{}));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 10));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 9));
        insns.add(new InsnNode(Opcodes.ARRAYLENGTH));
        insns.add(new JumpInsnNode(Opcodes.IF_ICMPGE, tryEnd));

        // List groups = (List) pm.get(prios[pi]);
        insns.add(new VarInsnNode(Opcodes.ALOAD, 4));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 9));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 10));
        insns.add(new InsnNode(Opcodes.AALOAD));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/EnumMap", "get",
                "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        insns.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/List"));
        insns.add(new InsnNode(Opcodes.DUP));
        insns.add(new JumpInsnNode(Opcodes.IFNONNULL, new LabelNode())); // handled cleanly below
        // Actually avoid extra frame by storing into slot 11!
        insns.remove(insns.getLast()); // remove dummy JumpInsn
        insns.remove(insns.getLast()); // remove DUP
        insns.add(new VarInsnNode(Opcodes.ASTORE, 11));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 11));
        insns.add(new JumpInsnNode(Opcodes.IFNULL, prioNext));

        // slot 11: Iterator gIt = groups.iterator();
        insns.add(new VarInsnNode(Opcodes.ALOAD, 11));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 11));

        insns.add(grpLoop);
        insns.add(new FrameNode(Opcodes.F_FULL, grpLocals.length, grpLocals, 0, new Object[]{}));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 11));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, prioNext));

        insns.add(new VarInsnNode(Opcodes.ALOAD, 11));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 12)); // temp grp

        // slot 13: Either either = (Either) selSelect.invoke(groupSelector.invoke(grp));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 7));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 5));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 12));
        insns.add(new InsnNode(Opcodes.ICONST_0));
        insns.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Method", "invoke",
                "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;", false));
        insns.add(new InsnNode(Opcodes.ICONST_0));
        insns.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Method", "invoke",
                "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;", false));
        insns.add(new TypeInsnNode(Opcodes.CHECKCAST, EITHER));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 13));

        // slot 12: List mods = (List) groupModifiers.invoke(grp);
        insns.add(new VarInsnNode(Opcodes.ALOAD, 6));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 12));
        insns.add(new InsnNode(Opcodes.ICONST_0));
        insns.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Method", "invoke",
                "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;", false));
        insns.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/List"));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 12));

        // slot 14: Iterator sIt = stemMap.entrySet().iterator();
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "entrySet", "()Ljava/util/Set;", true));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 14));

        insns.add(stemLoop);
        insns.add(new FrameNode(Opcodes.F_FULL, stemLocals.length, stemLocals, 0, new Object[]{}));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 14));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, grpLoop));

        // slot 15: Map.Entry e, slot 16: Identifier id, slot 17: LevelStem stem
        insns.add(new VarInsnNode(Opcodes.ALOAD, 14));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        insns.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Map$Entry"));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 15));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 15));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getKey", "()Ljava/lang/Object;", true));
        insns.add(new TypeInsnNode(Opcodes.CHECKCAST, IDENTIFIER));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 16));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 15));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getValue", "()Ljava/lang/Object;", true));
        insns.add(new TypeInsnNode(Opcodes.CHECKCAST, LEVEL_STEM));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 17));

        // if (either.left().isPresent()) { if (((Set) either.left().get()).contains(id)) goto matchedLbl; else goto stemLoop; }
        insns.add(new VarInsnNode(Opcodes.ALOAD, 13));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, EITHER, "left", "()Ljava/util/Optional;", false));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, checkRight));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 13));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, EITHER, "left", "()Ljava/util/Optional;", false));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
        insns.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Set"));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 16));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "contains", "(Ljava/lang/Object;)Z", true));
        insns.add(new JumpInsnNode(Opcodes.IFNE, matchedLbl));
        insns.add(new JumpInsnNode(Opcodes.GOTO, stemLoop));

        insns.add(checkRight);
        insns.add(new FrameNode(Opcodes.F_FULL, stemEntryLocals.length, stemEntryLocals, 0, new Object[]{}));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 13));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, EITHER, "right", "()Ljava/util/Optional;", false));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, stemLoop));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 13));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, EITHER, "right", "()Ljava/util/Optional;", false));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
        insns.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/function/Predicate"));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 16));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/Predicate", "test", "(Ljava/lang/Object;)Z", true));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, stemLoop));

        insns.add(matchedLbl);
        insns.add(new FrameNode(Opcodes.F_FULL, stemEntryLocals.length, stemEntryLocals, 0, new Object[]{}));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 12));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 18));

        insns.add(modLoop);
        insns.add(new FrameNode(Opcodes.F_FULL, modLocals.length, modLocals, 0, new Object[]{}));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 18));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, stemLoop));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 8));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 18));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        insns.add(new InsnNode(Opcodes.ICONST_1));
        insns.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
        insns.add(new InsnNode(Opcodes.DUP));
        insns.add(new InsnNode(Opcodes.ICONST_0));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 17));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL_STEM, "generator", "()L" + CHUNK_GEN + ";", false));
        insns.add(new InsnNode(Opcodes.AASTORE));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Method", "invoke",
                "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;", false));
        insns.add(new InsnNode(Opcodes.POP));
        insns.add(new IincInsnNode(3, 1));
        insns.add(new JumpInsnNode(Opcodes.GOTO, modLoop));

        insns.add(prioNext);
        insns.add(new FrameNode(Opcodes.F_FULL, prioLocals.length, prioLocals, 0, new Object[]{}));
        insns.add(new IincInsnNode(10, 1));
        insns.add(new JumpInsnNode(Opcodes.GOTO, prioLoop));

        insns.add(tryEnd);
        insns.add(new FrameNode(Opcodes.F_FULL, baseLocals.length, baseLocals, 0, new Object[]{}));
        insns.add(new JumpInsnNode(Opcodes.GOTO, retLbl));

        insns.add(catchCnf);
        insns.add(new FrameNode(Opcodes.F_FULL, baseLocals.length, baseLocals, 1, new Object[]{"java/lang/ClassNotFoundException"}));
        insns.add(new InsnNode(Opcodes.POP));
        insns.add(new JumpInsnNode(Opcodes.GOTO, retLbl));

        insns.add(catchAny);
        insns.add(new FrameNode(Opcodes.F_FULL, baseLocals.length, baseLocals, 1, new Object[]{"java/lang/Throwable"}));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 4));
        insns.add(new FieldInsnNode(Opcodes.GETSTATIC, LOGGER_OWNER, "LOGGER", "Lorg/slf4j/Logger;"));
        insns.add(new LdcInsnNode("Seed Renderer could not apply Blueprint surface rule hooks: {}"));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 4));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Throwable", "toString", "()Ljava/lang/String;", false));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "org/slf4j/Logger", "warn", "(Ljava/lang/String;Ljava/lang/Object;)V", true));

        insns.add(retLbl);
        insns.add(new FrameNode(Opcodes.F_FULL, baseLocals.length, baseLocals, 0, new Object[]{}));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 3));
        insns.add(new InsnNode(Opcodes.IRETURN));
        return mn;
    }

    private static MethodNode buildApplyTerraBlender() {
        MethodNode mn = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "applyTerraBlender", SUB_DESC, null, null);
        LabelNode tryStart = new LabelNode();
        LabelNode tryEnd = new LabelNode();
        LabelNode loopStart = new LabelNode();
        LabelNode enumTryStart = new LabelNode();
        LabelNode enumTryEnd = new LabelNode();
        LabelNode enumCatch = new LabelNode();
        LabelNode useEnd = new LabelNode();
        LabelNode applyCat = new LabelNode();
        LabelNode catchCnf = new LabelNode();
        LabelNode catchAny = new LabelNode();
        LabelNode retLbl = new LabelNode();

        mn.tryCatchBlocks.add(new TryCatchBlockNode(enumTryStart, enumTryEnd, enumCatch, "java/lang/IllegalArgumentException"));
        mn.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, catchCnf, "java/lang/ClassNotFoundException"));
        mn.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, catchAny, "java/lang/Throwable"));

        Object[] baseLocals = new Object[]{REG_ACCESS, "java/util/Collection", Opcodes.INTEGER};
        Object[] loopLocals = new Object[]{
            REG_ACCESS, "java/util/Collection", Opcodes.INTEGER,
            "java/lang/Class", "java/lang/Class", "java/lang/reflect/Method",
            "java/lang/Object", TAG_KEY, "java/lang/reflect/Method",
            "java/util/IdentityHashMap", "java/util/Iterator"
        };
        Object[] stemLocals = new Object[]{
            REG_ACCESS, "java/util/Collection", Opcodes.INTEGER,
            "java/lang/Class", "java/lang/Class", "java/lang/reflect/Method",
            "java/lang/Object", TAG_KEY, "java/lang/reflect/Method",
            "java/util/IdentityHashMap", "java/util/Iterator",
            LEVEL_STEM, CHUNK_GEN, NBCG, NGS, "java/lang/Object"
        };

        InsnList insns = mn.instructions;
        insns.add(new InsnNode(Opcodes.ICONST_0));
        insns.add(new VarInsnNode(Opcodes.ISTORE, 2));

        insns.add(tryStart);
        insns.add(new LdcInsnNode("terrablender.api.MaterialRuleManager"));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Class", "forName", "(Ljava/lang/String;)Ljava/lang/Class;", false));
        emitGetMethod(insns, "getMethod", "repopulateRules", REG_ACCESS);
        insns.add(new InsnNode(Opcodes.ACONST_NULL));
        insns.add(new InsnNode(Opcodes.ICONST_1));
        insns.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
        insns.add(new InsnNode(Opcodes.DUP));
        insns.add(new InsnNode(Opcodes.ICONST_0));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new InsnNode(Opcodes.AASTORE));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Method", "invoke",
                "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;", false));
        insns.add(new InsnNode(Opcodes.POP));

        insns.add(new LdcInsnNode("terrablender.worldgen.IExtendedNoiseGeneratorSettings"));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Class", "forName", "(Ljava/lang/String;)Ljava/lang/Class;", false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 3));

        insns.add(new LdcInsnNode("terrablender.api.MaterialRuleManager$RuleCategory"));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Class", "forName", "(Ljava/lang/String;)Ljava/lang/Class;", false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 4));

        insns.add(new VarInsnNode(Opcodes.ALOAD, 3));
        insns.add(new LdcInsnNode("setRuleCategory"));
        insns.add(new InsnNode(Opcodes.ICONST_1));
        insns.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Class"));
        insns.add(new InsnNode(Opcodes.DUP));
        insns.add(new InsnNode(Opcodes.ICONST_0));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 4));
        insns.add(new InsnNode(Opcodes.AASTORE));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getMethod",
                "(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;", false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 5));

        insns.add(new VarInsnNode(Opcodes.ALOAD, 4));
        insns.add(new LdcInsnNode("END"));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Enum", "valueOf",
                "(Ljava/lang/Class;Ljava/lang/String;)Ljava/lang/Enum;", false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 6));

        insns.add(new LdcInsnNode("terrablender.DimensionTypeTags"));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Class", "forName", "(Ljava/lang/String;)Ljava/lang/Class;", false));
        insns.add(new LdcInsnNode("END_REGIONS"));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getField", "(Ljava/lang/String;)Ljava/lang/reflect/Field;", false));
        insns.add(new InsnNode(Opcodes.ACONST_NULL));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Field", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        insns.add(new TypeInsnNode(Opcodes.CHECKCAST, TAG_KEY));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 7));

        insns.add(new LdcInsnNode("terrablender.util.LevelUtils"));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Class", "forName", "(Ljava/lang/String;)Ljava/lang/Class;", false));
        emitGetMethod(insns, "getMethod", "getRegionTypeForDimension", HOLDER);
        insns.add(new VarInsnNode(Opcodes.ASTORE, 8));

        insns.add(new TypeInsnNode(Opcodes.NEW, "java/util/IdentityHashMap"));
        insns.add(new InsnNode(Opcodes.DUP));
        insns.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/IdentityHashMap", "<init>", "()V", false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 9));

        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 10));

        insns.add(loopStart);
        insns.add(new FrameNode(Opcodes.F_FULL, loopLocals.length, loopLocals, 0, new Object[]{}));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 10));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, tryEnd));

        insns.add(new VarInsnNode(Opcodes.ALOAD, 10));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        insns.add(new TypeInsnNode(Opcodes.CHECKCAST, LEVEL_STEM));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 11));

        insns.add(new VarInsnNode(Opcodes.ALOAD, 11));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL_STEM, "generator", "()L" + CHUNK_GEN + ";", false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 12));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 12));
        insns.add(new TypeInsnNode(Opcodes.INSTANCEOF, NBCG));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, loopStart));

        insns.add(new VarInsnNode(Opcodes.ALOAD, 12));
        insns.add(new TypeInsnNode(Opcodes.CHECKCAST, NBCG));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 13));

        insns.add(new VarInsnNode(Opcodes.ALOAD, 13));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, NBCG, "generatorSettings", "()L" + HOLDER + ";", false));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, HOLDER, "value", "()Ljava/lang/Object;", true));
        insns.add(new TypeInsnNode(Opcodes.CHECKCAST, NGS));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 14));

        insns.add(new VarInsnNode(Opcodes.ALOAD, 3));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 14));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "isInstance", "(Ljava/lang/Object;)Z", false));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, loopStart));

        insns.add(new InsnNode(Opcodes.ACONST_NULL));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 15));

        insns.add(new VarInsnNode(Opcodes.ALOAD, 11));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL_STEM, "type", "()L" + HOLDER + ";", false));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 7));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, HOLDER, "is", "(L" + TAG_KEY + ";)Z", true));
        insns.add(new JumpInsnNode(Opcodes.IFNE, useEnd));

        insns.add(new VarInsnNode(Opcodes.ALOAD, 13));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, NBCG, "getBiomeSource", "()Lnet/minecraft/world/level/biome/BiomeSource;", false));
        insns.add(new TypeInsnNode(Opcodes.INSTANCEOF, END_BIOME_SRC));
        insns.add(new JumpInsnNode(Opcodes.IFNE, useEnd));

        insns.add(new VarInsnNode(Opcodes.ALOAD, 8));
        insns.add(new InsnNode(Opcodes.ACONST_NULL));
        insns.add(new InsnNode(Opcodes.ICONST_1));
        insns.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
        insns.add(new InsnNode(Opcodes.DUP));
        insns.add(new InsnNode(Opcodes.ICONST_0));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 11));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL_STEM, "type", "()L" + HOLDER + ";", false));
        insns.add(new InsnNode(Opcodes.AASTORE));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Method", "invoke",
                "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;", false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 16));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 16));
        insns.add(new JumpInsnNode(Opcodes.IFNULL, loopStart));

        insns.add(enumTryStart);
        insns.add(new VarInsnNode(Opcodes.ALOAD, 4));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 16));
        insns.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Enum"));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Enum", "name", "()Ljava/lang/String;", false));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Enum", "valueOf",
                "(Ljava/lang/Class;Ljava/lang/String;)Ljava/lang/Enum;", false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 15));
        insns.add(enumTryEnd);
        insns.add(new JumpInsnNode(Opcodes.GOTO, applyCat));

        insns.add(enumCatch);
        insns.add(new FrameNode(Opcodes.F_FULL, stemLocals.length, stemLocals, 1, new Object[]{"java/lang/IllegalArgumentException"}));
        insns.add(new InsnNode(Opcodes.POP));
        insns.add(new JumpInsnNode(Opcodes.GOTO, loopStart));

        insns.add(useEnd);
        insns.add(new FrameNode(Opcodes.F_FULL, stemLocals.length, stemLocals, 0, new Object[]{}));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 6));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 15));

        insns.add(applyCat);
        insns.add(new FrameNode(Opcodes.F_FULL, stemLocals.length, stemLocals, 0, new Object[]{}));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 9));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 14));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 15));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/IdentityHashMap", "put",
                "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        insns.add(new JumpInsnNode(Opcodes.IFNONNULL, loopStart));

        insns.add(new VarInsnNode(Opcodes.ALOAD, 5));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 14));
        insns.add(new InsnNode(Opcodes.ICONST_1));
        insns.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
        insns.add(new InsnNode(Opcodes.DUP));
        insns.add(new InsnNode(Opcodes.ICONST_0));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 15));
        insns.add(new InsnNode(Opcodes.AASTORE));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Method", "invoke",
                "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;", false));
        insns.add(new InsnNode(Opcodes.POP));
        insns.add(new IincInsnNode(2, 1));
        insns.add(new JumpInsnNode(Opcodes.GOTO, loopStart));

        insns.add(tryEnd);
        insns.add(new FrameNode(Opcodes.F_FULL, baseLocals.length, baseLocals, 0, new Object[]{}));
        insns.add(new JumpInsnNode(Opcodes.GOTO, retLbl));

        insns.add(catchCnf);
        insns.add(new FrameNode(Opcodes.F_FULL, baseLocals.length, baseLocals, 1, new Object[]{"java/lang/ClassNotFoundException"}));
        insns.add(new InsnNode(Opcodes.POP));
        insns.add(new JumpInsnNode(Opcodes.GOTO, retLbl));

        insns.add(catchAny);
        insns.add(new FrameNode(Opcodes.F_FULL, baseLocals.length, baseLocals, 1, new Object[]{"java/lang/Throwable"}));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 3));
        insns.add(new FieldInsnNode(Opcodes.GETSTATIC, LOGGER_OWNER, "LOGGER", "Lorg/slf4j/Logger;"));
        insns.add(new LdcInsnNode("Seed Renderer could not apply TerraBlender surface rule hooks: {}"));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 3));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Throwable", "toString", "()Ljava/lang/String;", false));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "org/slf4j/Logger", "warn", "(Ljava/lang/String;Ljava/lang/Object;)V", true));

        insns.add(retLbl);
        insns.add(new FrameNode(Opcodes.F_FULL, baseLocals.length, baseLocals, 0, new Object[]{}));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 2));
        insns.add(new InsnNode(Opcodes.IRETURN));
        return mn;
    }

    private static MethodNode buildApplyBiolith() {
        MethodNode mn = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "applyBiolith", SUB_DESC, null, null);
        LabelNode tryStart = new LabelNode();
        LabelNode tryEnd = new LabelNode();
        LabelNode loopStart = new LabelNode();
        LabelNode checkNether = new LabelNode();
        LabelNode checkEnd = new LabelNode();
        LabelNode haveCol = new LabelNode();
        LabelNode catchCnf = new LabelNode();
        LabelNode catchAny = new LabelNode();
        LabelNode retLbl = new LabelNode();

        mn.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, catchCnf, "java/lang/ClassNotFoundException"));
        mn.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, catchAny, "java/lang/Throwable"));

        Object[] baseLocals = new Object[]{REG_ACCESS, "java/util/Collection", Opcodes.INTEGER};
        Object[] loopLocals = new Object[]{
            REG_ACCESS, "java/util/Collection", Opcodes.INTEGER,
            "java/lang/Class", "java/lang/Class",
            "java/lang/reflect/Method", "java/lang/reflect/Method", "java/lang/reflect/Method",
            "java/lang/Object", "java/lang/Object", "java/lang/Object",
            "java/util/IdentityHashMap", "java/util/Iterator"
        };
        Object[] colLocals = new Object[]{
            REG_ACCESS, "java/util/Collection", Opcodes.INTEGER,
            "java/lang/Class", "java/lang/Class",
            "java/lang/reflect/Method", "java/lang/reflect/Method", "java/lang/reflect/Method",
            "java/lang/Object", "java/lang/Object", "java/lang/Object",
            "java/util/IdentityHashMap", "java/util/Iterator",
            LEVEL_STEM, CHUNK_GEN, NGS, "java/util/Optional", "java/lang/Object", "java/lang/Object"
        };

        InsnList insns = mn.instructions;
        insns.add(new InsnNode(Opcodes.ICONST_0));
        insns.add(new VarInsnNode(Opcodes.ISTORE, 2));

        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new JumpInsnNode(Opcodes.IFNULL, retLbl));

        insns.add(tryStart);
        insns.add(new LdcInsnNode("com.terraformersmc.biolith.impl.surface.SurfaceRuleCollector"));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Class", "forName", "(Ljava/lang/String;)Ljava/lang/Class;", false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 3));

        insns.add(new LdcInsnNode("com.terraformersmc.biolith.impl.mixin.MixinNoiseGeneratorSettings"));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Class", "forName", "(Ljava/lang/String;)Ljava/lang/Class;", false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 4));

        insns.add(new VarInsnNode(Opcodes.ALOAD, 3));
        emitGetMethod(insns, "getMethod", "getRuleCount");
        insns.add(new VarInsnNode(Opcodes.ASTORE, 5));

        insns.add(new VarInsnNode(Opcodes.ALOAD, 3));
        emitGetMethod(insns, "getMethod", "getAllBootstrapped", REG_ACCESS);
        insns.add(new VarInsnNode(Opcodes.ASTORE, 6));

        insns.add(new VarInsnNode(Opcodes.ALOAD, 4));
        emitGetMethod(insns, "getMethod", "biolith$setMaterialRule", HOLDER);
        insns.add(new VarInsnNode(Opcodes.ASTORE, 7));

        String[] fields = new String[]{"OVERWORLD", "NETHER", "END"};
        for (int i = 0; i < 3; i++) {
            insns.add(new VarInsnNode(Opcodes.ALOAD, 3));
            insns.add(new LdcInsnNode(fields[i]));
            insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getField", "(Ljava/lang/String;)Ljava/lang/reflect/Field;", false));
            insns.add(new InsnNode(Opcodes.ACONST_NULL));
            insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Field", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            insns.add(new VarInsnNode(Opcodes.ASTORE, 8 + i));
        }

        insns.add(new TypeInsnNode(Opcodes.NEW, "java/util/IdentityHashMap"));
        insns.add(new InsnNode(Opcodes.DUP));
        insns.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/IdentityHashMap", "<init>", "()V", false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 11));

        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 12));

        insns.add(loopStart);
        insns.add(new FrameNode(Opcodes.F_FULL, loopLocals.length, loopLocals, 0, new Object[]{}));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 12));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, tryEnd));

        insns.add(new VarInsnNode(Opcodes.ALOAD, 12));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        insns.add(new TypeInsnNode(Opcodes.CHECKCAST, LEVEL_STEM));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 13));

        insns.add(new VarInsnNode(Opcodes.ALOAD, 13));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL_STEM, "generator", "()L" + CHUNK_GEN + ";", false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 14));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 14));
        insns.add(new TypeInsnNode(Opcodes.INSTANCEOF, NBCG));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, loopStart));

        insns.add(new VarInsnNode(Opcodes.ALOAD, 14));
        insns.add(new TypeInsnNode(Opcodes.CHECKCAST, NBCG));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, NBCG, "generatorSettings", "()L" + HOLDER + ";", false));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, HOLDER, "value", "()Ljava/lang/Object;", true));
        insns.add(new TypeInsnNode(Opcodes.CHECKCAST, NGS));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 15));

        insns.add(new VarInsnNode(Opcodes.ALOAD, 4));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 15));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "isInstance", "(Ljava/lang/Object;)Z", false));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, loopStart));

        insns.add(new VarInsnNode(Opcodes.ALOAD, 13));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL_STEM, "type", "()L" + HOLDER + ";", false));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, HOLDER, "unwrapKey", "()Ljava/util/Optional;", true));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 16));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 16));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, loopStart));

        insns.add(new VarInsnNode(Opcodes.ALOAD, 16));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 17));

        insns.add(new InsnNode(Opcodes.ACONST_NULL));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 18));

        insns.add(new FieldInsnNode(Opcodes.GETSTATIC, BUILTIN_DIMS, "OVERWORLD", "L" + RES_KEY + ";"));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 17));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "equals", "(Ljava/lang/Object;)Z", false));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, checkNether));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 8));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 18));
        insns.add(new JumpInsnNode(Opcodes.GOTO, haveCol));

        insns.add(checkNether);
        insns.add(new FrameNode(Opcodes.F_FULL, colLocals.length, colLocals, 0, new Object[]{}));
        insns.add(new FieldInsnNode(Opcodes.GETSTATIC, BUILTIN_DIMS, "NETHER", "L" + RES_KEY + ";"));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 17));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "equals", "(Ljava/lang/Object;)Z", false));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, checkEnd));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 9));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 18));
        insns.add(new JumpInsnNode(Opcodes.GOTO, haveCol));

        insns.add(checkEnd);
        insns.add(new FrameNode(Opcodes.F_FULL, colLocals.length, colLocals, 0, new Object[]{}));
        insns.add(new FieldInsnNode(Opcodes.GETSTATIC, BUILTIN_DIMS, "END", "L" + RES_KEY + ";"));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 17));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "equals", "(Ljava/lang/Object;)Z", false));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, loopStart));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 10));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 18));

        insns.add(haveCol);
        insns.add(new FrameNode(Opcodes.F_FULL, colLocals.length, colLocals, 0, new Object[]{}));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 18));
        insns.add(new JumpInsnNode(Opcodes.IFNULL, loopStart));

        insns.add(new VarInsnNode(Opcodes.ALOAD, 5));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 18));
        insns.add(new InsnNode(Opcodes.ICONST_0));
        insns.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Method", "invoke",
                "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;", false));
        insns.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Integer"));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
        insns.add(new JumpInsnNode(Opcodes.IFLE, loopStart));

        insns.add(new VarInsnNode(Opcodes.ALOAD, 11));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 15));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 18));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/IdentityHashMap", "put",
                "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        insns.add(new JumpInsnNode(Opcodes.IFNONNULL, loopStart));

        insns.add(new VarInsnNode(Opcodes.ALOAD, 6));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 18));
        insns.add(new InsnNode(Opcodes.ICONST_1));
        insns.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
        insns.add(new InsnNode(Opcodes.DUP));
        insns.add(new InsnNode(Opcodes.ICONST_0));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new InsnNode(Opcodes.AASTORE));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Method", "invoke",
                "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;", false));
        insns.add(new TypeInsnNode(Opcodes.CHECKCAST, "[L" + MAT_RULE + ";"));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 19));

        insns.add(new VarInsnNode(Opcodes.ALOAD, 19));
        insns.add(new InsnNode(Opcodes.ARRAYLENGTH));
        insns.add(new InsnNode(Opcodes.ICONST_1));
        insns.add(new InsnNode(Opcodes.IADD));
        insns.add(new TypeInsnNode(Opcodes.ANEWARRAY, MAT_RULE));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 20));

        insns.add(new VarInsnNode(Opcodes.ALOAD, 19));
        insns.add(new InsnNode(Opcodes.ICONST_0));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 20));
        insns.add(new InsnNode(Opcodes.ICONST_0));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 19));
        insns.add(new InsnNode(Opcodes.ARRAYLENGTH));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/System", "arraycopy",
                "(Ljava/lang/Object;ILjava/lang/Object;II)V", false));

        insns.add(new VarInsnNode(Opcodes.ALOAD, 20));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 19));
        insns.add(new InsnNode(Opcodes.ARRAYLENGTH));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 15));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, NGS, "materialRule", "()L" + HOLDER + ";", false));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, HOLDER, "value", "()Ljava/lang/Object;", true));
        insns.add(new TypeInsnNode(Opcodes.CHECKCAST, MAT_RULE));
        insns.add(new InsnNode(Opcodes.AASTORE));

        insns.add(new VarInsnNode(Opcodes.ALOAD, 7));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 15));
        insns.add(new InsnNode(Opcodes.ICONST_1));
        insns.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
        insns.add(new InsnNode(Opcodes.DUP));
        insns.add(new InsnNode(Opcodes.ICONST_0));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 20));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MAT_RULES, "sequence",
                "([L" + MAT_RULE + ";)L" + MAT_RULE + ";", false));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HOLDER, "direct",
                "(Ljava/lang/Object;)L" + HOLDER + ";", true));
        insns.add(new InsnNode(Opcodes.AASTORE));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Method", "invoke",
                "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;", false));
        insns.add(new InsnNode(Opcodes.POP));
        insns.add(new IincInsnNode(2, 1));
        insns.add(new JumpInsnNode(Opcodes.GOTO, loopStart));

        insns.add(tryEnd);
        insns.add(new FrameNode(Opcodes.F_FULL, baseLocals.length, baseLocals, 0, new Object[]{}));
        insns.add(new JumpInsnNode(Opcodes.GOTO, retLbl));

        insns.add(catchCnf);
        insns.add(new FrameNode(Opcodes.F_FULL, baseLocals.length, baseLocals, 1, new Object[]{"java/lang/ClassNotFoundException"}));
        insns.add(new InsnNode(Opcodes.POP));
        insns.add(new JumpInsnNode(Opcodes.GOTO, retLbl));

        insns.add(catchAny);
        insns.add(new FrameNode(Opcodes.F_FULL, baseLocals.length, baseLocals, 1, new Object[]{"java/lang/Throwable"}));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 3));
        insns.add(new FieldInsnNode(Opcodes.GETSTATIC, LOGGER_OWNER, "LOGGER", "Lorg/slf4j/Logger;"));
        insns.add(new LdcInsnNode("Seed Renderer could not apply Biolith surface rule hooks: {}"));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 3));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Throwable", "toString", "()Ljava/lang/String;", false));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "org/slf4j/Logger", "warn", "(Ljava/lang/String;Ljava/lang/Object;)V", true));

        insns.add(retLbl);
        insns.add(new FrameNode(Opcodes.F_FULL, baseLocals.length, baseLocals, 0, new Object[]{}));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 2));
        insns.add(new InsnNode(Opcodes.IRETURN));
        return mn;
    }

    private static byte[] buildHelperClass() {
        ClassNode cn = new ClassNode();
        cn.version = Opcodes.V21;
        cn.access = Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER;
        cn.name = HELPER_OWNER;
        cn.superName = "java/lang/Object";
        cn.methods.add(buildInit());
        cn.methods.add(buildCollectStemMap());
        cn.methods.add(buildApply());
        cn.methods.add(buildApplyBlueprint());
        cn.methods.add(buildApplyTerraBlender());
        cn.methods.add(buildApplyBiolith());
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inPath = Paths.get(args[1]);
        Path inHelperPath = Paths.get(args[2]);
        Path outTarget = args.length > 3 ? Paths.get(args[3]) : null;
        Path outHelper = args.length > 4 ? Paths.get(args[4]) : null;

        byte[] raw = Files.readAllBytes(inPath);
        byte[] expectedHelper = buildHelperClass();
        boolean helperMatches = Files.isRegularFile(inHelperPath)
                && Arrays.equals(Files.readAllBytes(inHelperPath), expectedHelper);

        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);

        MethodNode target = null;
        for (MethodNode mn : cn.methods) {
            if (TARGET_NAME.equals(mn.name) && TARGET_DESC.equals(mn.desc)) {
                target = mn;
                break;
            }
        }
        if (target == null) {
            System.err.println("MISSING_METHOD " + TARGET_NAME + TARGET_DESC);
            System.exit(2);
        }

        boolean callsNewHelper = false;
        MethodInsnNode oldCall = null;
        AbstractInsnNode rmCloseLoad = null;
        int rmSlot = -1;
        int loadedSlot = -1;

        for (AbstractInsnNode insn = target.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC && HELPER_OWNER.equals(mi.owner) && APPLY_NAME.equals(mi.name)) {
                if (APPLY_DESC.equals(mi.desc)) {
                    callsNewHelper = true;
                } else if (OLD_APPLY_DESC.equals(mi.desc)) {
                    oldCall = mi;
                }
            }
            // Locate the first CloseableResourceManager.close()V (end of happy path):
            //   aload 14 (loaded)
            //   astore 17
            //   aload 9  (rm)
            //   invokeinterface CloseableResourceManager.close()V
            if (rmCloseLoad == null && insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEINTERFACE
                    && CLOSEABLE_RM.equals(mi.owner)
                    && "close".equals(mi.name)
                    && "()V".equals(mi.desc)) {
                AbstractInsnNode p1 = mi.getPrevious();
                while (p1 != null && p1.getOpcode() < 0) p1 = p1.getPrevious();
                if (p1 instanceof VarInsnNode vRm && vRm.getOpcode() == Opcodes.ALOAD) {
                    AbstractInsnNode p2 = p1.getPrevious();
                    while (p2 != null && p2.getOpcode() < 0) p2 = p2.getPrevious();
                    AbstractInsnNode p3 = p2 != null ? p2.getPrevious() : null;
                    while (p3 != null && p3.getOpcode() < 0) p3 = p3.getPrevious();
                    if (p2 instanceof VarInsnNode vStore && vStore.getOpcode() == Opcodes.ASTORE
                            && p3 instanceof VarInsnNode vLoaded && vLoaded.getOpcode() == Opcodes.ALOAD) {
                        rmCloseLoad = p3;
                        rmSlot = vRm.var;
                        loadedSlot = vLoaded.var;
                    }
                }
            }
        }

        boolean alreadyPatched = helperMatches && callsNewHelper && oldCall == null;

        if (!alreadyPatched && !callsNewHelper && rmCloseLoad == null) {
            System.err.println("PATTERN_NOT_FOUND CloseableResourceManager.close()");
            System.exit(2);
        }

        if ("check".equals(mode)) {
            if (alreadyPatched) {
                System.out.println("ALREADY_PATCHED ClientWorldgen.attempt (Blueprint+TerraBlender+AeroBlender+Biolith v3)");
                System.exit(0);
            }
            System.out.println("NEEDS_PATCH ClientWorldgen.attempt (Blueprint+TerraBlender+AeroBlender+Biolith v3)");
            System.exit(1);
        }

        if ("apply".equals(mode)) {
            if (alreadyPatched) {
                Files.write(outTarget, raw);
                System.out.println("NOOP_ALREADY_PATCHED ClientWorldgen.attempt (Blueprint+TerraBlender+AeroBlender+Biolith v3)");
                System.exit(0);
            }
            boolean modifiedTarget = false;
            if (oldCall != null) {
                // Remove old v1/v2 3-insn sequence: DUP; GETSTATIC stems; INVOKESTATIC apply(RegistryAccess, Registry)V
                AbstractInsnNode gs = oldCall.getPrevious();
                AbstractInsnNode dup = gs != null ? gs.getPrevious() : null;
                if (gs instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC && "stems".equals(fi.name)
                        && dup != null && dup.getOpcode() == Opcodes.DUP) {
                    target.instructions.remove(dup);
                    target.instructions.remove(gs);
                    target.instructions.remove(oldCall);
                    modifiedTarget = true;
                } else {
                    System.err.println("UNEXPECTED_OLD_HOOK_PATTERN");
                    System.exit(2);
                }
            }
            if (!callsNewHelper) {
                InsnList hook = new InsnList();
                hook.add(new VarInsnNode(Opcodes.ALOAD, loadedSlot));
                hook.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, "stems", "L" + REGISTRY + ";"));
                hook.add(new VarInsnNode(Opcodes.ALOAD, rmSlot));
                hook.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER_OWNER, APPLY_NAME, APPLY_DESC, false));
                target.instructions.insertBefore(rmCloseLoad, hook);
                modifiedTarget = true;
            }
            if (modifiedTarget) {
                ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                cn.accept(cw);
                Files.write(outTarget, cw.toByteArray());
            } else {
                Files.write(outTarget, raw);
            }
            Files.write(outHelper, expectedHelper);
            System.out.println("PATCHED ClientWorldgen.attempt (Blueprint+TerraBlender+AeroBlender+Biolith v3)");
            System.exit(0);
        }
        System.exit(2);
    }
}
"""


def find_jdk_tool(name: str) -> str:
    for base in (os.environ.get("JAVA_HOME"), r"C:\oalgocraft\_build\jdk25"):
        if base:
            cand = Path(base) / "bin" / f"{name}.exe"
            if cand.is_file():
                return str(cand)
    found = shutil.which(name)
    if found:
        return found
    raise FileNotFoundError(f"Could not locate {name}")


def find_asm_jars() -> list[str]:
    root = Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm"
    jars: list[str] = []
    for artifact in ("asm", "asm-tree"):
        adir = root / artifact
        cands = sorted(
            p for p in adir.rglob(f"{artifact}-9.*.jar")
            if not p.name.endswith(("-sources.jar", "-javadoc.jar"))
        )
        if not cands:
            raise FileNotFoundError(f"Missing OW2 ASM 9.x jar for {artifact}")
        jars.append(str(cands[-1]))
    return jars


def rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_suffix(jar_path.suffix + ".tmp")
    written: set[str] = set()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for info in zin.infolist():
                if info.filename in replacements:
                    ni = zipfile.ZipInfo(info.filename, date_time=FIXED_ZIP_TIME)
                    ni.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(ni, replacements[info.filename])
                    written.add(info.filename)
                else:
                    zout.writestr(info, zin.read(info.filename))
            for name in sorted(replacements):
                if name not in written:
                    ni = zipfile.ZipInfo(name, date_time=FIXED_ZIP_TIME)
                    ni.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(ni, replacements[name])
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
        if TARGET_CLASS not in names:
            print(f"ERROR: missing {TARGET_CLASS}", file=sys.stderr)
            return 2
        cls_bytes = z.read(TARGET_CLASS)
        helper_bytes = z.read(HELPER_CLASS) if HELPER_CLASS in names else None

    javac = find_jdk_tool("javac")
    java = find_jdk_tool("java")
    cp = os.pathsep.join(find_asm_jars())

    with tempfile.TemporaryDirectory(prefix="sg_surf_v3_") as td:
        td_path = Path(td)
        src_file = td_path / "PatchSeedGenSurfaceRuleHooks.java"
        in_file = td_path / "in.class"
        in_helper = td_path / "in_helper.class"
        out_target = td_path / "out_target.class"
        out_helper = td_path / "out_helper.class"
        src_file.write_text(JAVA_HELPER, encoding="utf-8")
        in_file.write_bytes(cls_bytes)
        if helper_bytes is not None:
            in_helper.write_bytes(helper_bytes)

        c_res = subprocess.run([javac, "-cp", cp, "-d", str(td_path), str(src_file)], capture_output=True, text=True)
        if c_res.returncode != 0:
            print(c_res.stderr, file=sys.stderr)
            return 2

        mode = "apply" if args.apply else "check"
        cmd = [
            java, "-cp", f"{td_path}{os.pathsep}{cp}",
            "PatchSeedGenSurfaceRuleHooks", mode, str(in_file), str(in_helper),
        ]
        if args.apply:
            cmd.extend([str(out_target), str(out_helper)])
        r_res = subprocess.run(cmd, capture_output=True, text=True)
        print((r_res.stdout or r_res.stderr).strip())
        if r_res.returncode != 0:
            return r_res.returncode

        if args.apply and out_helper.is_file():
            new_target = out_target.read_bytes()
            new_helper = out_helper.read_bytes()
            rewrite_jar(args.jar, {TARGET_CLASS: new_target, HELPER_CLASS: new_helper})
            print(f"WROTE {TARGET_CLASS} + {HELPER_CLASS} -> {args.jar}")
        return 0


if __name__ == "__main__":
    sys.exit(main())
