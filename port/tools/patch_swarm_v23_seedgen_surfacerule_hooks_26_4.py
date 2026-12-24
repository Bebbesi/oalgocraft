#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for DistantHorizonsSeedGen ClientWorldgen (#2964/#2965/#2987).

Fixes live multiplayer SeedGen worldgen data fingerprint mismatch (server 6241255f2081b8c9
vs client 98738a539fbfb4b0 / 1590ed3061333867):

Root cause:
- `SeedSharing.computePrint` hashes `Registries.NOISE_SETTINGS` via `NoiseGeneratorSettings.DIRECT_CODEC`,
  which serializes `NoiseGeneratorSettings.materialRule()`.
- On the dedicated server, server-start hooks mutate/wrap `NoiseGeneratorSettings.materialRule()`:
  1. `TerraBlender` (`GlitchCore-Suite-26.4.jar`) + `AeroBlender` (`Aether-Suite-26.4.jar` JiJ):
     `LevelUtils.initializeOnServerStart` calls `MaterialRuleManager.repopulateRules(registryAccess)` and sets
     `IExtendedNoiseGeneratorSettings.setRuleCategory(OVERWORLD/NETHER/END/THE_AETHER)` on each
     `NoiseBasedChunkGenerator` stem, causing `MixinNoiseGeneratorSettings.materialRule()` /
     `AeroBlender NoiseGeneratorSettingsMixin.materialRule()` to return `NamespacedSurfaceRuleSource`.
  2. `Biolith` (`Quark-Suite-26.4.jar`): `MixinMinecraftServer.biolith$prependMaterialRules` prepends any
     registered `SurfaceRuleCollector` rules via `MixinNoiseGeneratorSettings.biolith$setMaterialRule(...)`.
- On a client joining a multiplayer server, `ClientWorldgen.attempt` loads registries standalone without a
  `MinecraftServer`, so none of these hooks ran. Moreover, `data/minecraft/dimension/overworld.json` is skipped
  by `neoforge:conditions` (`not mod_loaded lithostitched`), so `minecraft:overworld` only exists in
  `WorldPresets.getNormalOverworld(loaded)` rather than `ClientWorldgen.stems`.

Fix (OW2 ASM 9.x, ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS + explicit FrameNodes):
- Emits `mobius/seedrenderer/dh/OalgoClientSurfaceRuleHooks.class` which:
  - Collects `WorldPresets.getNormalOverworld(loaded)` plus all `ClientWorldgen.stems`.
  - Reflectively applies TerraBlender + AeroBlender (`repopulateRules` + `setRuleCategory` for `END` and every
    `RegionType` enum including `OVERWORLD`, `NETHER`, `THE_AETHER` via `Enum.valueOf`), without touching `BiomeSource`.
  - Reflectively applies Biolith (`biolith$setMaterialRule`) in exact server-start order.
  - Gracefully ignores `ClassNotFoundException` if any mod is absent and logs unique applied counts.
- Invokes `OalgoClientSurfaceRuleHooks.apply(loaded, ClientWorldgen.stems)` right before the non-null
  `ARETURN` in `ClientWorldgen.attempt(boolean, boolean)` (zero stackmap changes in `attempt`).
- Compares `OalgoClientSurfaceRuleHooks.class` byte-for-byte so v1-patched JARs upgrade cleanly in place.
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
    private static final String APPLY_DESC = "(Lnet/minecraft/core/RegistryAccess;Lnet/minecraft/core/Registry;)V";
    private static final String COLLECT_DESC = "(Lnet/minecraft/core/RegistryAccess;Lnet/minecraft/core/Registry;)Ljava/util/List;";
    private static final String SUB_DESC = "(Lnet/minecraft/core/RegistryAccess;Ljava/util/List;)I";

    private static final String REG_ACCESS = "net/minecraft/core/RegistryAccess";
    private static final String HOLDER_PROVIDER = "net/minecraft/core/HolderLookup$Provider";
    private static final String REGISTRY = "net/minecraft/core/Registry";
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

    private static void emitGetMethod(InsnList insns, String name, String... paramInternalTypes) {
        insns.add(new LdcInsnNode(name));
        pushInt(insns, paramInternalTypes.length);
        insns.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Class"));
        for (int i = 0; i < paramInternalTypes.length; i++) {
            insns.add(new InsnNode(Opcodes.DUP));
            pushInt(insns, i);
            insns.add(new LdcInsnNode(Type.getObjectType(paramInternalTypes[i])));
            insns.add(new InsnNode(Opcodes.AASTORE));
        }
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getMethod",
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

    private static MethodNode buildCollectAllStems() {
        MethodNode mn = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "collectAllStems", COLLECT_DESC, null, null);
        LabelNode tryStart = new LabelNode();
        LabelNode tryEnd = new LabelNode();
        LabelNode catchOw = new LabelNode();
        LabelNode afterOw = new LabelNode();
        LabelNode loopStart = new LabelNode();
        LabelNode doneLbl = new LabelNode();

        mn.tryCatchBlocks.add(new TryCatchBlockNode(tryStart, tryEnd, catchOw, "java/lang/Throwable"));

        Object[] baseLocals = new Object[]{REG_ACCESS, REGISTRY, "java/util/ArrayList"};
        Object[] loopLocals = new Object[]{REG_ACCESS, REGISTRY, "java/util/ArrayList", "java/util/Iterator"};

        InsnList insns = mn.instructions;
        // slot 2: ArrayList list = new ArrayList();
        insns.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        insns.add(new InsnNode(Opcodes.DUP));
        insns.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 2));

        // try { LevelStem ow = WorldPresets.getNormalOverworld(loaded); if (ow != null) list.add(ow); } catch (Throwable ignored) {}
        insns.add(tryStart);
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, WORLD_PRESETS, "getNormalOverworld",
                "(L" + HOLDER_PROVIDER + ";)L" + LEVEL_STEM + ";", false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 3));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 3));
        insns.add(new JumpInsnNode(Opcodes.IFNULL, tryEnd));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 3));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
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
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, REGISTRY, "iterator", "()Ljava/util/Iterator;", true));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 3));

        insns.add(loopStart);
        insns.add(new FrameNode(Opcodes.F_FULL, loopLocals.length, loopLocals, 0, new Object[]{}));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 3));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, doneLbl));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 3));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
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

        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER_OWNER, "collectAllStems", COLLECT_DESC, false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 2));

        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER_OWNER, "applyTerraBlender", SUB_DESC, false));
        insns.add(new VarInsnNode(Opcodes.ISTORE, 3));

        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER_OWNER, "applyBiolith", SUB_DESC, false));
        insns.add(new VarInsnNode(Opcodes.ISTORE, 4));

        insns.add(new FieldInsnNode(Opcodes.GETSTATIC, LOGGER_OWNER, "LOGGER", "Lorg/slf4j/Logger;"));
        insns.add(new LdcInsnNode("Seed Renderer applied client surface rule hooks: terrablender={}, biolith={}"));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 3));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 4));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "org/slf4j/Logger", "info",
                "(Ljava/lang/String;Ljava/lang/Object;Ljava/lang/Object;)V", true));

        insns.add(retLbl);
        insns.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        insns.add(new InsnNode(Opcodes.RETURN));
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

        Object[] baseLocals = new Object[]{REG_ACCESS, "java/util/List", Opcodes.INTEGER};
        Object[] loopLocals = new Object[]{
            REG_ACCESS, "java/util/List", Opcodes.INTEGER,
            "java/lang/Class", "java/lang/Class", "java/lang/reflect/Method",
            "java/lang/Object", TAG_KEY, "java/lang/reflect/Method",
            "java/util/IdentityHashMap", "java/util/Iterator"
        };
        Object[] stemLocals = new Object[]{
            REG_ACCESS, "java/util/List", Opcodes.INTEGER,
            "java/lang/Class", "java/lang/Class", "java/lang/reflect/Method",
            "java/lang/Object", TAG_KEY, "java/lang/reflect/Method",
            "java/util/IdentityHashMap", "java/util/Iterator",
            LEVEL_STEM, CHUNK_GEN, NBCG, NGS, "java/lang/Object"
        };

        InsnList insns = mn.instructions;
        // int count = 0; (slot 2)
        insns.add(new InsnNode(Opcodes.ICONST_0));
        insns.add(new VarInsnNode(Opcodes.ISTORE, 2));

        insns.add(tryStart);
        // MaterialRuleManager.repopulateRules(loaded);
        insns.add(new LdcInsnNode("terrablender.api.MaterialRuleManager"));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Class", "forName", "(Ljava/lang/String;)Ljava/lang/Class;", false));
        emitGetMethod(insns, "repopulateRules", REG_ACCESS);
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

        // slot 3: Class extIface
        insns.add(new LdcInsnNode("terrablender.worldgen.IExtendedNoiseGeneratorSettings"));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Class", "forName", "(Ljava/lang/String;)Ljava/lang/Class;", false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 3));

        // slot 4: Class ruleCatCls
        insns.add(new LdcInsnNode("terrablender.api.MaterialRuleManager$RuleCategory"));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Class", "forName", "(Ljava/lang/String;)Ljava/lang/Class;", false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 4));

        // slot 5: Method setRuleCat = extIface.getMethod("setRuleCategory", ruleCatCls)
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

        // slot 6: Object catEnd = Enum.valueOf(ruleCatCls, "END")
        insns.add(new VarInsnNode(Opcodes.ALOAD, 4));
        insns.add(new LdcInsnNode("END"));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Enum", "valueOf",
                "(Ljava/lang/Class;Ljava/lang/String;)Ljava/lang/Enum;", false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 6));

        // slot 7: TagKey endTag
        insns.add(new LdcInsnNode("terrablender.DimensionTypeTags"));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Class", "forName", "(Ljava/lang/String;)Ljava/lang/Class;", false));
        insns.add(new LdcInsnNode("END_REGIONS"));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getField", "(Ljava/lang/String;)Ljava/lang/reflect/Field;", false));
        insns.add(new InsnNode(Opcodes.ACONST_NULL));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Field", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        insns.add(new TypeInsnNode(Opcodes.CHECKCAST, TAG_KEY));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 7));

        // slot 8: Method getRegionType = LevelUtils.getRegionTypeForDimension(Holder)
        insns.add(new LdcInsnNode("terrablender.util.LevelUtils"));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Class", "forName", "(Ljava/lang/String;)Ljava/lang/Class;", false));
        emitGetMethod(insns, "getRegionTypeForDimension", HOLDER);
        insns.add(new VarInsnNode(Opcodes.ASTORE, 8));

        // slot 9: IdentityHashMap seen = new IdentityHashMap();
        insns.add(new TypeInsnNode(Opcodes.NEW, "java/util/IdentityHashMap"));
        insns.add(new InsnNode(Opcodes.DUP));
        insns.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/IdentityHashMap", "<init>", "()V", false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 9));

        // slot 10: Iterator it = stems.iterator();
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 10));

        insns.add(loopStart);
        insns.add(new FrameNode(Opcodes.F_FULL, loopLocals.length, loopLocals, 0, new Object[]{}));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 10));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, tryEnd));

        // slot 11: LevelStem stem
        insns.add(new VarInsnNode(Opcodes.ALOAD, 10));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        insns.add(new TypeInsnNode(Opcodes.CHECKCAST, LEVEL_STEM));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 11));

        // slot 12: ChunkGenerator gen
        insns.add(new VarInsnNode(Opcodes.ALOAD, 11));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL_STEM, "generator", "()L" + CHUNK_GEN + ";", false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 12));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 12));
        insns.add(new TypeInsnNode(Opcodes.INSTANCEOF, NBCG));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, loopStart));

        // slot 13: NoiseBasedChunkGenerator nbcg
        insns.add(new VarInsnNode(Opcodes.ALOAD, 12));
        insns.add(new TypeInsnNode(Opcodes.CHECKCAST, NBCG));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 13));

        // slot 14: NoiseGeneratorSettings ngs
        insns.add(new VarInsnNode(Opcodes.ALOAD, 13));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, NBCG, "generatorSettings", "()L" + HOLDER + ";", false));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, HOLDER, "value", "()Ljava/lang/Object;", true));
        insns.add(new TypeInsnNode(Opcodes.CHECKCAST, NGS));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 14));

        insns.add(new VarInsnNode(Opcodes.ALOAD, 3));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 14));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "isInstance", "(Ljava/lang/Object;)Z", false));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, loopStart));

        // slot 15: Object cat = null;
        insns.add(new InsnNode(Opcodes.ACONST_NULL));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 15));

        // if (stem.type().is(endTag) || nbcg.getBiomeSource() instanceof TheEndBiomeSource) goto useEnd;
        insns.add(new VarInsnNode(Opcodes.ALOAD, 11));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL_STEM, "type", "()L" + HOLDER + ";", false));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 7));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, HOLDER, "is", "(L" + TAG_KEY + ";)Z", true));
        insns.add(new JumpInsnNode(Opcodes.IFNE, useEnd));

        insns.add(new VarInsnNode(Opcodes.ALOAD, 13));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, NBCG, "getBiomeSource", "()Lnet/minecraft/world/level/biome/BiomeSource;", false));
        insns.add(new TypeInsnNode(Opcodes.INSTANCEOF, END_BIOME_SRC));
        insns.add(new JumpInsnNode(Opcodes.IFNE, useEnd));

        // Object rt = getRegionType.invoke(null, stem.type()); (slot 16)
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

        // try { cat = Enum.valueOf(ruleCatCls, ((Enum) rt).name()); } catch (IllegalArgumentException e) { continue; }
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
        // if (seen.put(ngs, cat) != null) continue;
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

        Object[] baseLocals = new Object[]{REG_ACCESS, "java/util/List", Opcodes.INTEGER};
        Object[] loopLocals = new Object[]{
            REG_ACCESS, "java/util/List", Opcodes.INTEGER,
            "java/lang/Class", "java/lang/Class",
            "java/lang/reflect/Method", "java/lang/reflect/Method", "java/lang/reflect/Method",
            "java/lang/Object", "java/lang/Object", "java/lang/Object",
            "java/util/IdentityHashMap", "java/util/Iterator"
        };
        Object[] colLocals = new Object[]{
            REG_ACCESS, "java/util/List", Opcodes.INTEGER,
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
        // slot 3: SurfaceRuleCollector
        insns.add(new LdcInsnNode("com.terraformersmc.biolith.impl.surface.SurfaceRuleCollector"));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Class", "forName", "(Ljava/lang/String;)Ljava/lang/Class;", false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 3));

        // slot 4: MixinNoiseGeneratorSettings
        insns.add(new LdcInsnNode("com.terraformersmc.biolith.impl.mixin.MixinNoiseGeneratorSettings"));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Class", "forName", "(Ljava/lang/String;)Ljava/lang/Class;", false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 4));

        // slot 5: getRuleCount()
        insns.add(new VarInsnNode(Opcodes.ALOAD, 3));
        emitGetMethod(insns, "getRuleCount");
        insns.add(new VarInsnNode(Opcodes.ASTORE, 5));

        // slot 6: getAllBootstrapped(RegistryAccess)
        insns.add(new VarInsnNode(Opcodes.ALOAD, 3));
        emitGetMethod(insns, "getAllBootstrapped", REG_ACCESS);
        insns.add(new VarInsnNode(Opcodes.ASTORE, 6));

        // slot 7: biolith$setMaterialRule(Holder)
        insns.add(new VarInsnNode(Opcodes.ALOAD, 4));
        emitGetMethod(insns, "biolith$setMaterialRule", HOLDER);
        insns.add(new VarInsnNode(Opcodes.ASTORE, 7));

        // slot 8, 9, 10: OVERWORLD, NETHER, END collectors
        String[] fields = new String[]{"OVERWORLD", "NETHER", "END"};
        for (int i = 0; i < 3; i++) {
            insns.add(new VarInsnNode(Opcodes.ALOAD, 3));
            insns.add(new LdcInsnNode(fields[i]));
            insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getField", "(Ljava/lang/String;)Ljava/lang/reflect/Field;", false));
            insns.add(new InsnNode(Opcodes.ACONST_NULL));
            insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Field", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
            insns.add(new VarInsnNode(Opcodes.ASTORE, 8 + i));
        }

        // slot 11: IdentityHashMap seen
        insns.add(new TypeInsnNode(Opcodes.NEW, "java/util/IdentityHashMap"));
        insns.add(new InsnNode(Opcodes.DUP));
        insns.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/IdentityHashMap", "<init>", "()V", false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 11));

        // slot 12: Iterator it = stems.iterator();
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 12));

        insns.add(loopStart);
        insns.add(new FrameNode(Opcodes.F_FULL, loopLocals.length, loopLocals, 0, new Object[]{}));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 12));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, tryEnd));

        // slot 13: stem
        insns.add(new VarInsnNode(Opcodes.ALOAD, 12));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        insns.add(new TypeInsnNode(Opcodes.CHECKCAST, LEVEL_STEM));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 13));

        // slot 14: gen
        insns.add(new VarInsnNode(Opcodes.ALOAD, 13));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL_STEM, "generator", "()L" + CHUNK_GEN + ";", false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 14));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 14));
        insns.add(new TypeInsnNode(Opcodes.INSTANCEOF, NBCG));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, loopStart));

        // slot 15: ngs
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

        // slot 16: Optional keyOpt
        insns.add(new VarInsnNode(Opcodes.ALOAD, 13));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL_STEM, "type", "()L" + HOLDER + ";", false));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, HOLDER, "unwrapKey", "()Ljava/util/Optional;", true));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 16));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 16));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, loopStart));

        // slot 17: Object key
        insns.add(new VarInsnNode(Opcodes.ALOAD, 16));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 17));

        // slot 18: Object col = null
        insns.add(new InsnNode(Opcodes.ACONST_NULL));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 18));

        insns.add(new FieldInsnNode(Opcodes.GETSTATIC, BUILTIN_DIMS, "OVERWORLD", "Lnet/minecraft/resources/ResourceKey;"));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 17));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "equals", "(Ljava/lang/Object;)Z", false));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, checkNether));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 8));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 18));
        insns.add(new JumpInsnNode(Opcodes.GOTO, haveCol));

        insns.add(checkNether);
        insns.add(new FrameNode(Opcodes.F_FULL, colLocals.length, colLocals, 0, new Object[]{}));
        insns.add(new FieldInsnNode(Opcodes.GETSTATIC, BUILTIN_DIMS, "NETHER", "Lnet/minecraft/resources/ResourceKey;"));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 17));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "equals", "(Ljava/lang/Object;)Z", false));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, checkEnd));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 9));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 18));
        insns.add(new JumpInsnNode(Opcodes.GOTO, haveCol));

        insns.add(checkEnd);
        insns.add(new FrameNode(Opcodes.F_FULL, colLocals.length, colLocals, 0, new Object[]{}));
        insns.add(new FieldInsnNode(Opcodes.GETSTATIC, BUILTIN_DIMS, "END", "Lnet/minecraft/resources/ResourceKey;"));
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

        // if (seen.put(ngs, col) != null) continue;
        insns.add(new VarInsnNode(Opcodes.ALOAD, 11));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 15));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 18));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/IdentityHashMap", "put",
                "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        insns.add(new JumpInsnNode(Opcodes.IFNONNULL, loopStart));

        // slot 19: MaterialRule[] rules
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

        // slot 20: MaterialRule[] combined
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
        cn.methods.add(buildCollectAllStems());
        cn.methods.add(buildApply());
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

        boolean callsHelper = false;
        for (AbstractInsnNode insn = target.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && HELPER_OWNER.equals(mi.owner)
                    && APPLY_NAME.equals(mi.name)
                    && APPLY_DESC.equals(mi.desc)) {
                callsHelper = true;
                break;
            }
        }

        boolean alreadyPatched = helperMatches && callsHelper;

        AbstractInsnNode returnNode = null;
        for (AbstractInsnNode insn = target.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn.getOpcode() == Opcodes.ARETURN) {
                AbstractInsnNode prev = insn.getPrevious();
                while (prev != null && prev.getOpcode() < 0) prev = prev.getPrevious();
                if (prev != null && prev.getOpcode() != Opcodes.ACONST_NULL) {
                    returnNode = insn;
                    break;
                }
            }
        }
        if (!alreadyPatched && !callsHelper && returnNode == null) {
            System.err.println("PATTERN_NOT_FOUND non-null ARETURN");
            System.exit(2);
        }

        if ("check".equals(mode)) {
            if (alreadyPatched) {
                System.out.println("ALREADY_PATCHED ClientWorldgen.attempt (TerraBlender+AeroBlender+Biolith v2)");
                System.exit(0);
            }
            System.out.println("NEEDS_PATCH ClientWorldgen.attempt (TerraBlender+AeroBlender+Biolith v2)");
            System.exit(1);
        }

        if ("apply".equals(mode)) {
            if (alreadyPatched) {
                Files.write(outTarget, raw);
                System.out.println("NOOP_ALREADY_PATCHED ClientWorldgen.attempt (TerraBlender+AeroBlender+Biolith v2)");
                System.exit(0);
            }
            if (!callsHelper) {
                InsnList hook = new InsnList();
                hook.add(new InsnNode(Opcodes.DUP));
                hook.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, "stems", "L" + REGISTRY + ";"));
                hook.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER_OWNER, APPLY_NAME, APPLY_DESC, false));
                target.instructions.insertBefore(returnNode, hook);
                ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                cn.accept(cw);
                Files.write(outTarget, cw.toByteArray());
            } else {
                Files.write(outTarget, raw);
            }
            Files.write(outHelper, expectedHelper);
            System.out.println("PATCHED ClientWorldgen.attempt (TerraBlender+AeroBlender+Biolith v2)");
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

    with tempfile.TemporaryDirectory(prefix="sg_surf_v2_") as td:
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
