#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x + JSON patcher for JAR-12
(Worldgen-Suite-26.4.jar, Yungs-Suite-26.4.jar, Moogs-Suite-26.4.jar — MC 26.4 / Java 25).

Confirmed bug fixes & Java 25 optimizations:

1. `Worldgen-Suite-26.4.jar` (12 classes + 15 data/tag JSONs + 13 Mixin configs):
   - `dev/worldgen/lithostitched/impl/worldgen/biomeinjector/internal/InjectorBiomeSource`:
     * Fixes O(N^2) per-quart re-sampling bug in `createResolverForChunk` and `createResolver`:
       previously `getDensitiesInChunk(set, vol)` ran inside the per-quart lambda (allocating
       a HashMap and re-sampling full chunk-sized `DensityBuffer`s up to 1,536x per chunk instead
       of once per chunk). Now precomputes chunk densities once per chunk/resolver, skips
       `SamplerContext`/`DensityVolume` when `densityFunctions` is empty, and bypasses the
       wrapper entirely when no runtime biome injectors are registered.
     * Caches an immutable volatile snapshot of runtime injectors (`ForcePlacement[]`,
       `DispatchAlternateLayout[]`, `ReplacePartially[]`, `ReplaceFully[]`, O(1) `HashSet`
       for `replacedBiomes`) invalidated in `applyInjectors`, eliminating 4-6 HashMap lookups,
       `List.of()`, `Iterator` allocations, and linear `ArrayList.contains()` per biome quart,
       and skipping `Climate$Sampler.sample` + `RegionManager.getRegion` when only
       `ReplaceFully` injectors exist.
   - `dev/worldgen/lithostitched/impl/worldgen/biomeinjector/internal/ParameterMap`:
     * Eliminates per-quart `Optional.map` / `Either.map` capturing lambdas and `Boolean`/`Float`
       boxing in `matches(...)`.
   - `dev/worldgen/lithostitched/impl/worldgen/structure/AlternateJigsawGenerator$StructurePoolGenerator`:
     * Guards blank jigsaw pool paths (`key == null || key.identifier().getPath().isEmpty()`)
       in `getTemplatePoolHolder(...)` to prevent `Couldn't find template pool reference: minecraft:` WARNs.
   - `com/craisinlord/integrated_api/misc/structurepiececounter/StructurePieceCountsManager` &
     `com/telepathicgrunt/repurposedstructures/misc/structurepiececounter/StructurePieceCountsManager`:
     * Replaces unsynchronized `HashMap` caches (`cachedRequirePiecesMap`, `cachedMaxCountPiecesMap`)
       mutated during parallel chunk generation with `ConcurrentHashMap`, and clears
       `cachedMaxCountPiecesMap` alongside `cachedRequirePiecesMap` on datapack reload.
   - `com/craisinlord/integrated_api/world/terrainadaptation/beardifier/EnhancedBeardifierHelper`:
     * Replaces `Stream.filter().toList()` in `forStructuresInChunk` with zero-alloc indexed loop.
   - `com/craisinlord/integrated_api/world/condition/{AllOfCondition,AnyOfCondition}`:
     * Replaces `List.stream().allMatch/anyMatch` in `passes(...)` with zero-alloc indexed loops.
   - `net/mcreator/bloxysstructures/procedures/{Igris,PrinceOfDarkness,Bloxy,MushroomKing}OnEntityTickUpdateProcedure`:
     * Hoists 77 constant `Identifier.parse(String)` calls per entity tick into zero-`<clinit>`
       lazy volatile static caches.
   - Fixes 14 reachable template_pool JSONs (typos in `kaisyn` tower_pieces, `philipsruins`
     underground_structures, `crazy_chambers` ominous; `monobank` empty pool elements; pruned
     5 non-existent `philipsruins` `.nbt` refs) and adds registered `bloxysstructures` fence gates
     to `data/minecraft/tags/block/fence_gates.json`.
   - Upgrades 13 `< JAVA_25` Mixin config `compatibilityLevel` entries to `"JAVA_25"`.

2. `Yungs-Suite-26.4.jar` (4 classes + 12 Mixin configs):
   - `com/yungnickyoung/minecraft/yungsapi/world/structure/terrainadaptation/beardifier/EnhancedBeardifierHelper`:
     * Eliminates 1-4 `new BoundingBox(...)` allocations and 3 redundant `getPadding()` calls
       per rigid piece per noise cell in `computeDensity(...)` via primitive `int` bounds math.
   - `com/yungnickyoung/minecraft/betterdeserttemples/util/PharaohUtil`:
     * Replaces `EquipmentSlot.values()` + `Arrays.stream` + `Collection.stream` chains in
       `isPharaoh(Object)` and `isPharoahHead(ItemStack)` with zero-alloc loops checking
       `EquipmentSlot.HEAD` first.
   - `com/yungnickyoung/minecraft/yungsapi/world/structure/condition/{AllOfCondition,AnyOfCondition}`:
     * Replaces `List.stream().allMatch/anyMatch` in `passes(...)` with zero-alloc indexed loops.
   - Upgrades all 12 `JAVA_17` Mixin config `compatibilityLevel` entries to `"JAVA_25"`.

3. `Moogs-Suite-26.4.jar` (2 classes + 4 data JSONs):
   - `com/finndog/moogs_structures/world/structures/terrainadaptation/beardifier/EnhancedBeardifierHelper`:
     * Replaces `Stream.filter().toList()` in `forStructuresInChunk` with zero-alloc indexed loop.
     * Replaces both `ObjectList.iterator()` loops in `computeDensity` with zero-alloc indexed
       `ObjectList.get(i)` loops.
   - `com/finndog/moogs_structures/utils/GeneralUtils`:
     * Replaces per-call `new HeightKey(...)` allocation in `getCachedFreeHeight` with weak-keyed
       `RandomState` -> `AtomicReferenceArray<ConcurrentHashMap<Long, Integer>>` indexed by
       `Heightmap.Types.ordinal()` and packed `(x, z)` `Long` keys.
   - Migrates 4 legacy `data/mns/trial_spawner/{large_arena,warped_citadel}/{normal,ominous}.json`
     configs from removed pre-1.21.5 `ArmorItems`/`HandItems`/`ArmorDropChances`/`HandDropChances`
     and `minecraft:generic.{max_health,attack_damage}` to MC 26.4 `equipment`, `drop_chances`,
     `minecraft:max_health`, and `minecraft:attack_damage`.

Safety invariants:
  - Strictly `ClassWriter(cr, ClassWriter.COMPUTE_MAXS)` (NEVER `COMPUTE_FRAMES`).
  - Explicit `F_FULL` `FrameNode`s on every rewritten/synthesized branch and loop.
  - Verified inside JVM with `CheckClassAdapter` + `Analyzer(new BasicVerifier())`.
  - Strips `.SF/.RSA/.DSA/.EC` signatures and preserves `ZIP_STORED` for `META-INF/jarjar/*.jar`.
  - Exit codes: 0 = up-to-date/applied, 1 = pending (--check), 2 = error.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
    write_zip_entry,
)

WORLDGEN_JAR = "Worldgen-Suite-26.4.jar"
YUNGS_JAR = "Yungs-Suite-26.4.jar"
MOOGS_JAR = "Moogs-Suite-26.4.jar"

JAR_CLASS_SPEC: dict[str, list[tuple[str, str]]] = {
    WORLDGEN_JAR: [
        ("litho_ibs", "dev/worldgen/lithostitched/impl/worldgen/biomeinjector/internal/InjectorBiomeSource.class"),
        ("litho_pmap", "dev/worldgen/lithostitched/impl/worldgen/biomeinjector/internal/ParameterMap.class"),
        ("litho_jigsaw", "dev/worldgen/lithostitched/impl/worldgen/structure/AlternateJigsawGenerator$StructurePoolGenerator.class"),
        ("iapi_counts", "com/craisinlord/integrated_api/misc/structurepiececounter/StructurePieceCountsManager.class"),
        ("rs_counts", "com/telepathicgrunt/repurposedstructures/misc/structurepiececounter/StructurePieceCountsManager.class"),
        ("iapi_beard", "com/craisinlord/integrated_api/world/terrainadaptation/beardifier/EnhancedBeardifierHelper.class"),
        ("iapi_allof", "com/craisinlord/integrated_api/world/condition/AllOfCondition.class"),
        ("iapi_anyof", "com/craisinlord/integrated_api/world/condition/AnyOfCondition.class"),
        ("bloxys_igris", "net/mcreator/bloxysstructures/procedures/IgrisOnEntityTickUpdateProcedure.class"),
        ("bloxys_pod", "net/mcreator/bloxysstructures/procedures/PrinceOfDarknessOnEntityTickUpdateProcedure.class"),
        ("bloxys_bloxy", "net/mcreator/bloxysstructures/procedures/BloxyOnEntityTickUpdateProcedure.class"),
        ("bloxys_mush", "net/mcreator/bloxysstructures/procedures/MushroomKingOnEntityTickUpdateProcedure.class"),
    ],
    YUNGS_JAR: [
        ("yungs_beard", "com/yungnickyoung/minecraft/yungsapi/world/structure/terrainadaptation/beardifier/EnhancedBeardifierHelper.class"),
        ("yungs_pharaoh", "com/yungnickyoung/minecraft/betterdeserttemples/util/PharaohUtil.class"),
        ("yungs_allof", "com/yungnickyoung/minecraft/yungsapi/world/structure/condition/AllOfCondition.class"),
        ("yungs_anyof", "com/yungnickyoung/minecraft/yungsapi/world/structure/condition/AnyOfCondition.class"),
    ],
    MOOGS_JAR: [
        ("moogs_beard", "com/finndog/moogs_structures/world/structures/terrainadaptation/beardifier/EnhancedBeardifierHelper.class"),
        ("moogs_genutil", "com/finndog/moogs_structures/utils/GeneralUtils.class"),
    ],
}

# Exact template_pool JSON fixes in Worldgen-Suite-26.4.jar
WG_POOL_LOC_RENAMES: dict[str, dict[str, str]] = {
    "data/kaisyn/worldgen/template_pool/outpost/camps/savanna_plateau/side/tower_pieces.json": {
        f"kaisyn:outpost/camps/savanna_plateau/side/tower_pieces/savanna_plateau_tower_top_{i}":
        f"kaisyn:village/savanna_plateau_ramshackled/tower_pieces/savanna_plateau_tower_top_{i}"
        for i in range(1, 8)
    },
    "data/philipsruins/worldgen/template_pool/underground_structures.json": {
        f"philipsruins:data_pack/soul{i}": f"philipsruins:data_pack/soul_ruins{i}"
        for i in range(1, 4)
    },
    "data/crazy_chambers/worldgen/template_pool/ominous.json": {
        "crazy_chambers:ominous": "crazy_chambers:continued/small/ominous",
    },
}

WG_POOL_PRUNE_LOCS: dict[str, set[str]] = {
    "data/philipsruins/worldgen/template_pool/ancient_dungeon.json": {"philipsruins:ancient_dungeon_6"},
    "data/philipsruins/worldgen/template_pool/ancient_ruins.json": {"philipsruins:ancient_ruin_17"},
    "data/philipsruins/worldgen/template_pool/level_two_ruins.json": {"philipsruins:ruin_grave", "philipsruins:small_ruin7"},
    "data/philipsruins/worldgen/template_pool/level_two_ruins_pool.json": {"philipsruins:deep_ruin14"},
}

WG_MONOBANK_POOLS: list[str] = [
    f"data/monobank/worldgen/template_pool/village/monobank/{b}.json"
    for b in ("badlands", "beach", "dark_forest", "jungle", "mountain", "mushroom", "swamp")
]

WG_FENCE_GATES_TAG = "data/minecraft/tags/block/fence_gates.json"
WG_FENCE_GATE_IDS = [
    "bloxysstructures:loreo_fence_gate",
    "bloxysstructures:mjin_fence_gate",
    "bloxysstructures:verdant_fence_gate",
    "bloxysstructures:xiza_fence_gate",
]

MNS_TRIAL_SPAWNERS = [
    "data/mns/trial_spawner/large_arena/normal.json",
    "data/mns/trial_spawner/large_arena/ominous.json",
    "data/mns/trial_spawner/warped_citadel/normal.json",
    "data/mns/trial_spawner/warped_citadel/ominous.json",
]

ARMOR_SLOT_NAMES = ("feet", "legs", "chest", "head")
HAND_SLOT_NAMES = ("mainhand", "offhand")

JAVA_SRC = r"""
import java.io.PrintWriter;
import java.io.StringWriter;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Handle;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.Type;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FieldNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.IincInsnNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.IntInsnNode;
import org.objectweb.asm.tree.InvokeDynamicInsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.LdcInsnNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchS50Jar12 {

    private static final Handle LMF = new Handle(
            Opcodes.H_INVOKESTATIC,
            "java/lang/invoke/LambdaMetafactory",
            "metafactory",
            "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;"
                    + "Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;Ljava/lang/invoke/MethodType;)"
                    + "Ljava/lang/invoke/CallSite;",
            false
    );

    public static void main(String[] args) throws Exception {
        if (args.length < 3 || (args.length - 1) % 3 != 0) {
            System.err.println("Usage: PatchS50Jar12 <check|apply> <key in out>...");
            System.exit(2);
        }
        boolean apply = "apply".equals(args[0]);
        int pending = 0;
        int already = 0;
        for (int i = 1; i < args.length; i += 3) {
            String key = args[i];
            Path inPath = Path.of(args[i + 1]);
            Path outPath = Path.of(args[i + 2]);
            byte[] raw = Files.readAllBytes(inPath);
            ClassReader cr = new ClassReader(raw);
            ClassNode cn = new ClassNode(Opcodes.ASM9);
            cr.accept(cn, 0);

            boolean changed = transform(key, cn);
            if (!changed) {
                already++;
                continue;
            }
            pending++;
            if (apply) {
                // HARD INVARIANT: COMPUTE_MAXS ONLY — never COMPUTE_FRAMES!
                ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
                cn.accept(cw);
                byte[] outBytes = cw.toByteArray();
                verifyClassBytes(key, outBytes);
                Files.write(outPath, outBytes);
            }
        }
        System.out.println("RESULT pending=" + pending + " already=" + already);
    }

    private static void verifyClassBytes(String key, byte[] bytes) throws Exception {
        ClassReader vcr = new ClassReader(bytes);
        ClassNode vcn = new ClassNode(Opcodes.ASM9);
        vcr.accept(new CheckClassAdapter(vcn, false), 0);
        // BasicVerifier catches stack/type mismatches without needing MC classpath
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : vcn.methods) {
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) {
                continue;
            }
            try {
                analyzer.analyze(vcn.name, mn);
            } catch (Exception ex) {
                StringWriter sw = new StringWriter();
                CheckClassAdapter.verify(new ClassReader(bytes), false, new PrintWriter(sw));
                throw new IllegalStateException(
                        "BasicVerifier failed for " + key + " :: " + vcn.name + "." + mn.name + mn.desc
                                + " -> " + ex.getMessage() + "\n" + sw, ex);
            }
        }
    }

    private static boolean hasField(ClassNode cn, String name) {
        for (FieldNode f : cn.fields) {
            if (name.equals(f.name)) return true;
        }
        return false;
    }

    private static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) return true;
        }
        return false;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && (desc == null || desc.equals(m.desc))) return m;
        }
        throw new IllegalStateException("Method not found: " + cn.name + "." + name + desc);
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n != null ? n.getNext() : null;
        while (cur != null && cur.getOpcode() < 0) cur = cur.getNext();
        return cur;
    }

    private static void addMarker(ClassNode cn, String name) {
        if (!hasField(cn, name)) {
            cn.fields.add(new FieldNode(
                    Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                    name, "Z", null, Integer.valueOf(1)));
        }
    }

    private static boolean transform(String key, ClassNode cn) {
        switch (key) {
            case "litho_ibs": return patchInjectorBiomeSource(cn);
            case "litho_pmap": return patchParameterMap(cn);
            case "litho_jigsaw": return patchLithoJigsawPoolHolder(cn);
            case "iapi_counts": return patchPieceCountsManager(cn, false);
            case "rs_counts": return patchPieceCountsManager(cn, true);
            case "iapi_beard": return patchBeardifierFilter(cn, false);
            case "iapi_allof": return patchConditionLoop(cn, "com/craisinlord/integrated_api/world/structures/context/StructureContext", "com/craisinlord/integrated_api/world/condition/StructureCondition", true);
            case "iapi_anyof": return patchConditionLoop(cn, "com/craisinlord/integrated_api/world/structures/context/StructureContext", "com/craisinlord/integrated_api/world/condition/StructureCondition", false);
            case "bloxys_igris":
            case "bloxys_pod":
            case "bloxys_bloxy":
            case "bloxys_mush": return patchHoistIdentifierParse(cn);
            case "yungs_beard": return patchYungsBeardComputeDensity(cn);
            case "yungs_pharaoh": return patchPharaohUtil(cn);
            case "yungs_allof": return patchConditionLoop(cn, "com/yungnickyoung/minecraft/yungsapi/world/structure/context/StructureContext", "com/yungnickyoung/minecraft/yungsapi/world/structure/condition/StructureCondition", true);
            case "yungs_anyof": return patchConditionLoop(cn, "com/yungnickyoung/minecraft/yungsapi/world/structure/context/StructureContext", "com/yungnickyoung/minecraft/yungsapi/world/structure/condition/StructureCondition", false);
            case "moogs_beard": return patchBeardifierFilter(cn, true);
            case "moogs_genutil": return patchMoogsGeneralUtils(cn);
            default: throw new IllegalArgumentException("Unknown patch key: " + key);
        }
    }

    // -------------------------------------------------------------------------
    // 1. Lithostitched InjectorBiomeSource: O(N^2) density re-sampling fix + flat snapshot
    // -------------------------------------------------------------------------
    private static boolean patchInjectorBiomeSource(ClassNode cn) {
        final String MARKER = "oalgo$s50BiomeOpt";
        if (hasField(cn, MARKER)) return false;

        final String OWNER = "dev/worldgen/lithostitched/impl/worldgen/biomeinjector/internal/InjectorBiomeSource";
        final String FORCE = "dev/worldgen/lithostitched/impl/worldgen/biomeinjector/ForcePlacement";
        final String DAL = "dev/worldgen/lithostitched/impl/worldgen/biomeinjector/DispatchAlternateLayout";
        final String RPART = "dev/worldgen/lithostitched/impl/worldgen/biomeinjector/ReplacePartially";
        final String RFULL = "dev/worldgen/lithostitched/impl/worldgen/biomeinjector/ReplaceFully";
        final String RESOLVER = "net/minecraft/world/level/biome/NoiseBiomeResolver";
        final String SAMPLER = "net/minecraft/world/level/biome/Climate$Sampler";
        final String TPOINT = "net/minecraft/world/level/biome/Climate$TargetPoint";
        final String HOLDER = "net/minecraft/core/Holder";
        final String RKEY = "net/minecraft/resources/ResourceKey";
        final String REGMGR = "dev/worldgen/lithostitched/impl/worldgen/biomeinjector/region/RegionManager";
        final String DVOL = "net/minecraft/world/level/levelgen/densityfunction/DensityVolume";
        final String DSSET = "net/minecraft/world/level/levelgen/densityfunction/DensitySamplerSet";
        final String SCTX = "net/minecraft/world/level/levelgen/densityfunction/SamplerContext";
        final String SCTXB = "net/minecraft/world/level/levelgen/densityfunction/SamplerContext$Builder";

        // Add fields
        addMarker(cn, MARKER);
        if (!hasField(cn, "oalgo$rtSnap")) {
            cn.fields.add(new FieldNode(
                    Opcodes.ACC_PRIVATE | Opcodes.ACC_TRANSIENT | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC,
                    "oalgo$rtSnap", "[Ljava/lang/Object;", null, null));
        }
        if (!hasField(cn, "oalgo$emptySnap")) {
            cn.fields.add(new FieldNode(
                    Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC,
                    "oalgo$emptySnap", "[Ljava/lang/Object;", null, null));
        }

        // Invalidate snapshot on every return of applyInjectors
        MethodNode applyM = findMethod(cn, "applyInjectors",
                "(Ljava/util/Map;Ljava/util/Optional;Ljava/util/Map;Lnet/minecraft/world/level/levelgen/RandomState;)V");
        for (AbstractInsnNode insn = applyM.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn.getOpcode() == Opcodes.RETURN) {
                InsnList inv = new InsnList();
                inv.add(new VarInsnNode(Opcodes.ALOAD, 0));
                inv.add(new InsnNode(Opcodes.ACONST_NULL));
                inv.add(new FieldInsnNode(Opcodes.PUTFIELD, OWNER, "oalgo$rtSnap", "[Ljava/lang/Object;"));
                applyM.instructions.insertBefore(insn, inv);
            }
        }

        // Helper: private static Object[] oalgo$emptySnap()
        if (!hasMethod(cn, "oalgo$emptySnap", "()[Ljava/lang/Object;")) {
            MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                    "oalgo$emptySnap", "()[Ljava/lang/Object;", null, null);
            InsnList il = m.instructions;
            LabelNode lRet = new LabelNode();
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, "oalgo$emptySnap", "[Ljava/lang/Object;"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lRet));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, OWNER, "oalgo$emptySnap", "[Ljava/lang/Object;"));
            il.add(lRet);
            il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{"[Ljava/lang/Object;"}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(m);
        }

        // Helper: private Object[] oalgo$buildSnapshot()
        if (!hasMethod(cn, "oalgo$buildSnapshot", "()[Ljava/lang/Object;")) {
            MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC,
                    "oalgo$buildSnapshot", "()[Ljava/lang/Object;", null, null);
            InsnList il = m.instructions;
            // locals: 0=this, 1=fp, 2=dal, 3=rp, 4=rf, 5=tmpList, 6=snap
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));

            // fp
            LabelNode lDal = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "injectorsByType", "Ljava/util/Map;"));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, FORCE, "CODEC", "Lcom/mojang/serialization/MapCodec;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/List"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lDal));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFNE, lDal));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new TypeInsnNode(Opcodes.ANEWARRAY, FORCE));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "toArray", "([Ljava/lang/Object;)[Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "[L" + FORCE + ";"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));

            // dal
            il.add(lDal);
            il.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{OWNER, "[L" + FORCE + ";", "[L" + DAL + ";", "[L" + RPART + ";", "[L" + RFULL + ";", "java/util/List"}, 0, new Object[]{}));
            LabelNode lRp = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "injectorsByType", "Ljava/util/Map;"));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, DAL, "CODEC", "Lcom/mojang/serialization/MapCodec;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/List"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRp));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFNE, lRp));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new TypeInsnNode(Opcodes.ANEWARRAY, DAL));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "toArray", "([Ljava/lang/Object;)[Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "[L" + DAL + ";"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));

            // rp
            il.add(lRp);
            il.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{OWNER, "[L" + FORCE + ";", "[L" + DAL + ";", "[L" + RPART + ";", "[L" + RFULL + ";", "java/util/List"}, 0, new Object[]{}));
            LabelNode lRf = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "injectorsByType", "Ljava/util/Map;"));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, RPART, "CODEC", "Lcom/mojang/serialization/MapCodec;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/List"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRf));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFNE, lRf));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new TypeInsnNode(Opcodes.ANEWARRAY, RPART));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "toArray", "([Ljava/lang/Object;)[Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "[L" + RPART + ";"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));

            // rf
            il.add(lRf);
            il.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{OWNER, "[L" + FORCE + ";", "[L" + DAL + ";", "[L" + RPART + ";", "[L" + RFULL + ";", "java/util/List"}, 0, new Object[]{}));
            LabelNode lCheckEmpty = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "injectorsByType", "Ljava/util/Map;"));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, RFULL, "CODEC", "Lcom/mojang/serialization/MapCodec;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/List"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lCheckEmpty));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFNE, lCheckEmpty));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new TypeInsnNode(Opcodes.ANEWARRAY, RFULL));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "toArray", "([Ljava/lang/Object;)[Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "[L" + RFULL + ";"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));

            // If all 4 null -> return emptySnap()
            il.add(lCheckEmpty);
            il.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{OWNER, "[L" + FORCE + ";", "[L" + DAL + ";", "[L" + RPART + ";", "[L" + RFULL + ";", "java/util/List"}, 0, new Object[]{}));
            LabelNode lNonEmpty = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lNonEmpty));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lNonEmpty));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lNonEmpty));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lNonEmpty));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, "oalgo$emptySnap", "()[Ljava/lang/Object;", false));
            il.add(new InsnNode(Opcodes.ARETURN));

            il.add(lNonEmpty);
            il.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{OWNER, "[L" + FORCE + ";", "[L" + DAL + ";", "[L" + RPART + ";", "[L" + RFULL + ";", "java/util/List"}, 0, new Object[]{}));
            il.add(new InsnNode(Opcodes.ICONST_5));
            il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new InsnNode(Opcodes.AASTORE));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new InsnNode(Opcodes.AASTORE));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new InsnNode(Opcodes.ICONST_2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new InsnNode(Opcodes.AASTORE));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new InsnNode(Opcodes.ICONST_3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new InsnNode(Opcodes.AASTORE));
            LabelNode lDoneSnap = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lDoneSnap));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new InsnNode(Opcodes.ICONST_4));
            il.add(new TypeInsnNode(Opcodes.NEW, "java/util/HashSet"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "replacedBiomes", "Ljava/util/List;"));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/HashSet", "<init>", "(Ljava/util/Collection;)V", false));
            il.add(new InsnNode(Opcodes.AASTORE));
            il.add(lDoneSnap);
            il.add(new FrameNode(Opcodes.F_FULL, 7, new Object[]{OWNER, "[L" + FORCE + ";", "[L" + DAL + ";", "[L" + RPART + ";", "[L" + RFULL + ";", "java/util/List", "[Ljava/lang/Object;"}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(m);
        }

        // Helper: private Object[] oalgo$getSnapshot()
        if (!hasMethod(cn, "oalgo$getSnapshot", "()[Ljava/lang/Object;")) {
            MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC,
                    "oalgo$getSnapshot", "()[Ljava/lang/Object;", null, null);
            InsnList il = m.instructions;
            LabelNode lRet = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "oalgo$rtSnap", "[Ljava/lang/Object;"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, OWNER, "oalgo$buildSnapshot", "()[Ljava/lang/Object;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, OWNER, "oalgo$rtSnap", "[Ljava/lang/Object;"));
            il.add(lRet);
            il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{OWNER, "[Ljava/lang/Object;"}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(m);
        }

        // Helper lambda target: private Holder oalgo$resolveWithDensities(NoiseBiomeResolver, Climate$Sampler, Map, int, int, int)
        final String LAMBDA_DESC = "(L" + RESOLVER + ";L" + SAMPLER + ";Ljava/util/Map;III)L" + HOLDER + ";";
        if (!hasMethod(cn, "oalgo$resolveWithDensities", LAMBDA_DESC)) {
            MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC,
                    "oalgo$resolveWithDensities", LAMBDA_DESC, null, null);
            InsnList il = m.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OWNER, "getNoiseBiome",
                    "(IIIL" + RESOLVER + ";L" + SAMPLER + ";Ljava/util/Map;)L" + HOLDER + ";", false));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(m);
        }

        Handle resolveHandle = new Handle(Opcodes.H_INVOKESPECIAL, OWNER, "oalgo$resolveWithDensities", LAMBDA_DESC, false);
        Type resolverSam = Type.getMethodType("(III)L" + HOLDER + ";");

        // Rewrite createResolverForChunk(Climate$Sampler, int, int, int, int, int, int)
        MethodNode crfc = findMethod(cn, "createResolverForChunk",
                "(L" + SAMPLER + ";IIIIII)L" + RESOLVER + ";");
        crfc.instructions.clear();
        crfc.tryCatchBlocks.clear();
        crfc.localVariables = null;
        {
            InsnList il = crfc.instructions;
            // locals: 0=this, 1=sampler, 2=x, 3=y, 4=z, 5=sx, 6=sy, 7=sz, 8=delegate, 9=densities
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "directDelegate", "Lnet/minecraft/world/level/biome/BiomeSource;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new VarInsnNode(Opcodes.ILOAD, 7));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/biome/BiomeSource",
                    "createResolverForChunk", "(L" + SAMPLER + ";IIIIII)L" + RESOLVER + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 8));

            LabelNode lHasInj = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, OWNER, "oalgo$getSnapshot", "()[Ljava/lang/Object;", false));
            il.add(new InsnNode(Opcodes.ARRAYLENGTH));
            il.add(new JumpInsnNode(Opcodes.IFNE, lHasInj));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new InsnNode(Opcodes.ARETURN));

            il.add(lHasInj);
            il.add(new FrameNode(Opcodes.F_FULL, 9, new Object[]{OWNER, SAMPLER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, RESOLVER}, 0, new Object[]{}));
            LabelNode lEmptyDens = new LabelNode();
            LabelNode lMakeLambda = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "densityFunctions", "Ljava/util/Set;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFNE, lEmptyDens));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "randomState", "Lnet/minecraft/world/level/levelgen/RandomState;"));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lEmptyDens));

            // Precompute chunk densities ONCE per chunk (fixes 1,536x O(N^2) re-sampling!)
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "randomState", "Lnet/minecraft/world/level/levelgen/RandomState;"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SCTX, "builder", "()L" + SCTXB + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SCTXB, "enableCaches", "()L" + SCTXB + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SCTXB, "build", "()L" + SCTX + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/levelgen/RandomState",
                    "samplersWithContext", "(L" + SCTX + ";)L" + DSSET + ";", false));
            il.add(new TypeInsnNode(Opcodes.NEW, DVOL));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new VarInsnNode(Opcodes.ILOAD, 6));
            il.add(new VarInsnNode(Opcodes.ILOAD, 7));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/core/QuartPos", "toBlock", "(I)I", false));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/core/QuartPos", "toBlock", "(I)I", false));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/core/QuartPos", "toBlock", "(I)I", false));
            il.add(new InsnNode(Opcodes.ICONST_4));
            il.add(new InsnNode(Opcodes.ICONST_4));
            il.add(new InsnNode(Opcodes.ICONST_4));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, DVOL, "<init>", "(IIIIIIIII)V", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OWNER, "getDensitiesInChunk",
                    "(L" + DSSET + ";L" + DVOL + ";)Ljava/util/Map;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 9));
            il.add(new JumpInsnNode(Opcodes.GOTO, lMakeLambda));

            il.add(lEmptyDens);
            il.add(new FrameNode(Opcodes.F_FULL, 9, new Object[]{OWNER, SAMPLER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, RESOLVER}, 0, new Object[]{}));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Collections", "emptyMap", "()Ljava/util/Map;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 9));

            il.add(lMakeLambda);
            il.add(new FrameNode(Opcodes.F_FULL, 10, new Object[]{OWNER, SAMPLER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, RESOLVER, "java/util/Map"}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new InvokeDynamicInsnNode("getNoiseBiome",
                    "(L" + OWNER + ";L" + RESOLVER + ";L" + SAMPLER + ";Ljava/util/Map;)L" + RESOLVER + ";",
                    LMF, resolverSam, resolveHandle, resolverSam));
            il.add(new InsnNode(Opcodes.ARETURN));
        }

        // Rewrite createResolver(Climate$Sampler)
        MethodNode cr = findMethod(cn, "createResolver", "(L" + SAMPLER + ";)L" + RESOLVER + ";");
        cr.instructions.clear();
        cr.tryCatchBlocks.clear();
        cr.localVariables = null;
        {
            InsnList il = cr.instructions;
            // locals: 0=this, 1=sampler, 2=delegate, 3=densities
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "directDelegate", "Lnet/minecraft/world/level/biome/BiomeSource;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/biome/BiomeSource",
                    "createResolver", "(L" + SAMPLER + ";)L" + RESOLVER + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));

            LabelNode lHasInj = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, OWNER, "oalgo$getSnapshot", "()[Ljava/lang/Object;", false));
            il.add(new InsnNode(Opcodes.ARRAYLENGTH));
            il.add(new JumpInsnNode(Opcodes.IFNE, lHasInj));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new InsnNode(Opcodes.ARETURN));

            il.add(lHasInj);
            il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{OWNER, SAMPLER, RESOLVER}, 0, new Object[]{}));
            LabelNode lEmptyDens = new LabelNode();
            LabelNode lMakeLambda = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "densityFunctions", "Ljava/util/Set;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "isEmpty", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFNE, lEmptyDens));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "randomState", "Lnet/minecraft/world/level/levelgen/RandomState;"));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lEmptyDens));

            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "randomState", "Lnet/minecraft/world/level/levelgen/RandomState;"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SCTX, "builder", "()L" + SCTXB + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SCTXB, "enableCaches", "()L" + SCTXB + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SCTXB, "build", "()L" + SCTX + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/levelgen/RandomState",
                    "samplersWithContext", "(L" + SCTX + ";)L" + DSSET + ";", false));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OWNER, "getDensitiesInChunk",
                    "(L" + DSSET + ";L" + DVOL + ";)Ljava/util/Map;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new JumpInsnNode(Opcodes.GOTO, lMakeLambda));

            il.add(lEmptyDens);
            il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{OWNER, SAMPLER, RESOLVER}, 0, new Object[]{}));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Collections", "emptyMap", "()Ljava/util/Map;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));

            il.add(lMakeLambda);
            il.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{OWNER, SAMPLER, RESOLVER, "java/util/Map"}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new InvokeDynamicInsnNode("getNoiseBiome",
                    "(L" + OWNER + ";L" + RESOLVER + ";L" + SAMPLER + ";Ljava/util/Map;)L" + RESOLVER + ";",
                    LMF, resolverSam, resolveHandle, resolverSam));
            il.add(new InsnNode(Opcodes.ARETURN));
        }

        // Rewrite getNoiseBiome(int, int, int, NoiseBiomeResolver, Climate$Sampler, Map)
        MethodNode gnb = findMethod(cn, "getNoiseBiome",
                "(IIIL" + RESOLVER + ";L" + SAMPLER + ";Ljava/util/Map;)L" + HOLDER + ";");
        gnb.instructions.clear();
        gnb.tryCatchBlocks.clear();
        gnb.localVariables = null;
        {
            InsnList il = gnb.instructions;
            // locals:
            // 0=this, 1=qx, 2=qy, 3=qz, 4=resolver, 5=sampler, 6=densities
            // 7=snap(Object[]), 8=biome(Holder), 9=fp, 10=dal, 11=rp
            // 12=bx, 13=by, 14=bz, 15=tp, 16=region, 17=i, 18=len, 19=elem
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, OWNER, "oalgo$getSnapshot", "()[Ljava/lang/Object;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 7));

            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, RESOLVER, "getNoiseBiome", "(III)L" + HOLDER + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 8));

            LabelNode lActive = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new InsnNode(Opcodes.ARRAYLENGTH));
            il.add(new JumpInsnNode(Opcodes.IFNE, lActive));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new InsnNode(Opcodes.ARETURN));

            il.add(lActive);
            il.add(new FrameNode(Opcodes.F_FULL, 9, new Object[]{OWNER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, RESOLVER, SAMPLER, "java/util/Map", "[Ljava/lang/Object;", HOLDER}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.AALOAD));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "[L" + FORCE + ";"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 9));

            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.AALOAD));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "[L" + DAL + ";"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 10));

            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new InsnNode(Opcodes.ICONST_2));
            il.add(new InsnNode(Opcodes.AALOAD));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "[L" + RPART + ";"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 11));

            LabelNode lNeedClimate = new LabelNode();
            LabelNode lReplaceFull = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lNeedClimate));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lNeedClimate));
            il.add(new VarInsnNode(Opcodes.ALOAD, 11));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lReplaceFull));

            // Compute bx, by, bz, tp, region ONCE for fp / dal / rp
            il.add(lNeedClimate);
            il.add(new FrameNode(Opcodes.F_FULL, 12, new Object[]{OWNER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, RESOLVER, SAMPLER, "java/util/Map", "[Ljava/lang/Object;", HOLDER, "[L" + FORCE + ";", "[L" + DAL + ";", "[L" + RPART + ";"}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/core/QuartPos", "toBlock", "(I)I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 12));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/core/QuartPos", "toBlock", "(I)I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 13));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/core/QuartPos", "toBlock", "(I)I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 14));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SAMPLER, "sample", "(III)L" + TPOINT + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 15));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "regionManager", "L" + REGMGR + ";"));
            il.add(new VarInsnNode(Opcodes.ILOAD, 12));
            il.add(new VarInsnNode(Opcodes.ILOAD, 13));
            il.add(new VarInsnNode(Opcodes.ILOAD, 14));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, REGMGR, "getRegion",
                    "(IIILjava/util/Map;L" + HOLDER + ";)L" + RKEY + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 16));

            Object[] climateBase = new Object[]{
                    OWNER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, RESOLVER, SAMPLER, "java/util/Map",
                    "[Ljava/lang/Object;", HOLDER, "[L" + FORCE + ";", "[L" + DAL + ";", "[L" + RPART + ";",
                    Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, TPOINT, RKEY
            };
            Object[] climateLoop = new Object[]{
                    OWNER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, RESOLVER, SAMPLER, "java/util/Map",
                    "[Ljava/lang/Object;", HOLDER, "[L" + FORCE + ";", "[L" + DAL + ";", "[L" + RPART + ";",
                    Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, TPOINT, RKEY,
                    Opcodes.INTEGER, Opcodes.INTEGER
            };

            // Loop 1: ForcePlacement[]
            LabelNode lAfterFp = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lAfterFp));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 17));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new InsnNode(Opcodes.ARRAYLENGTH));
            il.add(new VarInsnNode(Opcodes.ISTORE, 18));
            LabelNode lFpHead = new LabelNode();
            LabelNode lFpNext = new LabelNode();
            il.add(lFpHead);
            il.add(new FrameNode(Opcodes.F_FULL, climateLoop.length, climateLoop, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 17));
            il.add(new VarInsnNode(Opcodes.ILOAD, 18));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lAfterFp));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new VarInsnNode(Opcodes.ILOAD, 17));
            il.add(new InsnNode(Opcodes.AALOAD));
            il.add(new VarInsnNode(Opcodes.ASTORE, 19));
            il.add(new VarInsnNode(Opcodes.ALOAD, 19));
            il.add(new VarInsnNode(Opcodes.ILOAD, 12));
            il.add(new VarInsnNode(Opcodes.ILOAD, 13));
            il.add(new VarInsnNode(Opcodes.ILOAD, 14));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 15));
            il.add(new VarInsnNode(Opcodes.ALOAD, 16));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FORCE, "matches",
                    "(IIILjava/util/Map;L" + TPOINT + ";L" + RKEY + ";)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lFpNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 19));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FORCE, "biome", "()L" + HOLDER + ";", false));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(lFpNext);
            il.add(new FrameNode(Opcodes.F_FULL, climateLoop.length, climateLoop, 0, new Object[]{}));
            il.add(new IincInsnNode(17, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lFpHead));

            // Loop 2: DispatchAlternateLayout[]
            il.add(lAfterFp);
            il.add(new FrameNode(Opcodes.F_FULL, climateBase.length, climateBase, 0, new Object[]{}));
            LabelNode lAfterDal = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lAfterDal));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 17));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new InsnNode(Opcodes.ARRAYLENGTH));
            il.add(new VarInsnNode(Opcodes.ISTORE, 18));
            LabelNode lDalHead = new LabelNode();
            LabelNode lDalNext = new LabelNode();
            il.add(lDalHead);
            il.add(new FrameNode(Opcodes.F_FULL, climateLoop.length, climateLoop, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 17));
            il.add(new VarInsnNode(Opcodes.ILOAD, 18));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lAfterDal));
            il.add(new VarInsnNode(Opcodes.ALOAD, 10));
            il.add(new VarInsnNode(Opcodes.ILOAD, 17));
            il.add(new InsnNode(Opcodes.AALOAD));
            il.add(new VarInsnNode(Opcodes.ASTORE, 19));
            il.add(new VarInsnNode(Opcodes.ALOAD, 19));
            il.add(new VarInsnNode(Opcodes.ILOAD, 12));
            il.add(new VarInsnNode(Opcodes.ILOAD, 13));
            il.add(new VarInsnNode(Opcodes.ILOAD, 14));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 15));
            il.add(new VarInsnNode(Opcodes.ALOAD, 16));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DAL, "matches",
                    "(IIILjava/util/Map;L" + TPOINT + ";L" + RKEY + ";)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lDalNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 19));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DAL, "points",
                    "()Lnet/minecraft/world/level/biome/Climate$ParameterList;", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 15));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/biome/Climate$ParameterList",
                    "findValue", "(L" + TPOINT + ";)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, HOLDER));
            il.add(new VarInsnNode(Opcodes.ASTORE, 8));
            il.add(new JumpInsnNode(Opcodes.GOTO, lAfterDal));
            il.add(lDalNext);
            il.add(new FrameNode(Opcodes.F_FULL, climateLoop.length, climateLoop, 0, new Object[]{}));
            il.add(new IincInsnNode(17, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lDalHead));

            // Loop 3: ReplacePartially[]
            il.add(lAfterDal);
            il.add(new FrameNode(Opcodes.F_FULL, climateBase.length, climateBase, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 11));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lReplaceFull));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 17));
            il.add(new VarInsnNode(Opcodes.ALOAD, 11));
            il.add(new InsnNode(Opcodes.ARRAYLENGTH));
            il.add(new VarInsnNode(Opcodes.ISTORE, 18));
            LabelNode lRpHead = new LabelNode();
            LabelNode lRpNext = new LabelNode();
            il.add(lRpHead);
            il.add(new FrameNode(Opcodes.F_FULL, climateLoop.length, climateLoop, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 17));
            il.add(new VarInsnNode(Opcodes.ILOAD, 18));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lReplaceFull));
            il.add(new VarInsnNode(Opcodes.ALOAD, 11));
            il.add(new VarInsnNode(Opcodes.ILOAD, 17));
            il.add(new InsnNode(Opcodes.AALOAD));
            il.add(new VarInsnNode(Opcodes.ASTORE, 19));
            il.add(new VarInsnNode(Opcodes.ALOAD, 19));
            il.add(new VarInsnNode(Opcodes.ILOAD, 12));
            il.add(new VarInsnNode(Opcodes.ILOAD, 13));
            il.add(new VarInsnNode(Opcodes.ILOAD, 14));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 15));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new VarInsnNode(Opcodes.ALOAD, 16));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RPART, "matches",
                    "(IIILjava/util/Map;L" + TPOINT + ";L" + HOLDER + ";L" + RKEY + ";)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lRpNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 19));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RPART, "replacement", "()L" + HOLDER + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 8));
            il.add(new JumpInsnNode(Opcodes.GOTO, lReplaceFull));
            il.add(lRpNext);
            il.add(new FrameNode(Opcodes.F_FULL, climateLoop.length, climateLoop, 0, new Object[]{}));
            il.add(new IincInsnNode(17, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lRpHead));

            // Loop 4: ReplaceFully[] (O(1) HashSet guard, no climate sampling required!)
            il.add(lReplaceFull);
            il.add(new FrameNode(Opcodes.F_FULL, 9, new Object[]{OWNER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, RESOLVER, SAMPLER, "java/util/Map", "[Ljava/lang/Object;", HOLDER}, 0, new Object[]{}));
            LabelNode lRet = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new InsnNode(Opcodes.ICONST_3));
            il.add(new InsnNode(Opcodes.AALOAD));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "[L" + RFULL + ";"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 9));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 7));
            il.add(new InsnNode(Opcodes.ICONST_4));
            il.add(new InsnNode(Opcodes.AALOAD));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Set"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "contains", "(Ljava/lang/Object;)Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));

            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 10));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new InsnNode(Opcodes.ARRAYLENGTH));
            il.add(new VarInsnNode(Opcodes.ISTORE, 11));
            Object[] rfLoop = new Object[]{
                    OWNER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, RESOLVER, SAMPLER, "java/util/Map",
                    "[Ljava/lang/Object;", HOLDER, "[L" + RFULL + ";", Opcodes.INTEGER, Opcodes.INTEGER
            };
            LabelNode lRfHead = new LabelNode();
            LabelNode lRfNext = new LabelNode();
            il.add(lRfHead);
            il.add(new FrameNode(Opcodes.F_FULL, rfLoop.length, rfLoop, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 10));
            il.add(new VarInsnNode(Opcodes.ILOAD, 11));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 9));
            il.add(new VarInsnNode(Opcodes.ILOAD, 10));
            il.add(new InsnNode(Opcodes.AALOAD));
            il.add(new VarInsnNode(Opcodes.ASTORE, 12));
            il.add(new VarInsnNode(Opcodes.ALOAD, 12));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RFULL, "targets", "()Lnet/minecraft/core/HolderSet;", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/HolderSet", "contains", "(L" + HOLDER + ";)Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lRfNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 12));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RFULL, "replacement", "()L" + HOLDER + ";", false));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(lRfNext);
            il.add(new FrameNode(Opcodes.F_FULL, rfLoop.length, rfLoop, 0, new Object[]{}));
            il.add(new IincInsnNode(10, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lRfHead));

            il.add(lRet);
            il.add(new FrameNode(Opcodes.F_FULL, 9, new Object[]{OWNER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, RESOLVER, SAMPLER, "java/util/Map", "[Ljava/lang/Object;", HOLDER}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new InsnNode(Opcodes.ARETURN));
        }

        return true;
    }

    // -------------------------------------------------------------------------
    // 2. Lithostitched ParameterMap.matches: eliminate Optional/Either lambdas & boxing
    // -------------------------------------------------------------------------
    private static boolean patchParameterMap(ClassNode cn) {
        final String MARKER = "oalgo$s50ParamOpt";
        if (hasField(cn, MARKER)) return false;

        final String OWNER = "dev/worldgen/lithostitched/impl/worldgen/biomeinjector/internal/ParameterMap";
        final String TPOINT = "net/minecraft/world/level/biome/Climate$TargetPoint";
        final String RKEY = "net/minecraft/resources/ResourceKey";
        final String CPARAM = "dev/worldgen/lithostitched/api/worldgen/biomeinjector/BiomeInjector$ClimateParameter";
        final String DGET = "dev/worldgen/lithostitched/impl/worldgen/biomeinjector/internal/InjectorBiomeSource$DensityGetter";
        final String RANGE = "net/minecraft/util/InclusiveRange";

        MethodNode m = findMethod(cn, "matches",
                "(IIILjava/util/Map;L" + TPOINT + ";L" + RKEY + ";)Z");
        m.instructions.clear();
        m.tryCatchBlocks.clear();
        m.localVariables = null;

        InsnList il = m.instructions;
        // locals: 0=this, 1=x, 2=y, 3=z, 4=densities, 5=tp, 6=region
        // 7=it, 8=entry, 9=either, 10=range, 11=leftOpt, 12=val(float)
        LabelNode lStartLoop = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "region", "Ljava/util/Optional;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lStartLoop));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "region", "Ljava/util/Optional;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "equals", "(Ljava/lang/Object;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lStartLoop));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(lStartLoop);
        il.add(new FrameNode(Opcodes.F_FULL, 7, new Object[]{OWNER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "java/util/Map", TPOINT, RKEY}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "parameters", "Ljava/util/Map;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "entrySet", "()Ljava/util/Set;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));

        LabelNode lLoop = new LabelNode();
        LabelNode lRight = new LabelNode();
        LabelNode lCheck = new LabelNode();
        LabelNode lFalse = new LabelNode();
        LabelNode lTrue = new LabelNode();

        il.add(lLoop);
        il.add(new FrameNode(Opcodes.F_FULL, 8, new Object[]{OWNER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "java/util/Map", TPOINT, RKEY, "java/util/Iterator"}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lTrue));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Map$Entry"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getKey", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "com/mojang/datafixers/util/Either"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 9));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getValue", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, RANGE));
        il.add(new VarInsnNode(Opcodes.ASTORE, 10));

        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/mojang/datafixers/util/Either", "left", "()Ljava/util/Optional;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 11));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRight));

        // Left: ClimateParameter
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, CPARAM));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, CPARAM, "getter", "Ljava/util/function/Function;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/Function", "apply", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Long"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Long", "longValue", "()J", false));
        il.add(new InsnNode(Opcodes.L2F));
        il.add(new LdcInsnNode(Float.valueOf(10000.0f)));
        il.add(new InsnNode(Opcodes.FDIV));
        il.add(new VarInsnNode(Opcodes.FSTORE, 12));
        il.add(new JumpInsnNode(Opcodes.GOTO, lCheck));

        // Right: DensityFunction
        il.add(lRight);
        il.add(new FrameNode(Opcodes.F_FULL, 12, new Object[]{OWNER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "java/util/Map", TPOINT, RKEY, "java/util/Iterator", "java/util/Map$Entry", "com/mojang/datafixers/util/Either", RANGE, "java/util/Optional"}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/mojang/datafixers/util/Either", "right", "()Ljava/util/Optional;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, DGET));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, DGET, "get", "(III)F", true));
        il.add(new VarInsnNode(Opcodes.FSTORE, 12));

        // Range check (NaN-safe, zero Float boxing)
        il.add(lCheck);
        il.add(new FrameNode(Opcodes.F_FULL, 13, new Object[]{OWNER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "java/util/Map", TPOINT, RKEY, "java/util/Iterator", "java/util/Map$Entry", "com/mojang/datafixers/util/Either", RANGE, "java/util/Optional", Opcodes.FLOAT}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.FLOAD, 12));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RANGE, "minInclusive", "()Ljava/lang/Comparable;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Float"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Float", "floatValue", "()F", false));
        il.add(new InsnNode(Opcodes.FCMPL));
        il.add(new JumpInsnNode(Opcodes.IFLT, lFalse));

        il.add(new VarInsnNode(Opcodes.FLOAD, 12));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RANGE, "maxInclusive", "()Ljava/lang/Comparable;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Float"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Float", "floatValue", "()F", false));
        il.add(new InsnNode(Opcodes.FCMPG));
        il.add(new JumpInsnNode(Opcodes.IFGT, lFalse));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        il.add(lFalse);
        il.add(new FrameNode(Opcodes.F_FULL, 8, new Object[]{OWNER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "java/util/Map", TPOINT, RKEY, "java/util/Iterator"}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(lTrue);
        il.add(new FrameNode(Opcodes.F_FULL, 8, new Object[]{OWNER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "java/util/Map", TPOINT, RKEY, "java/util/Iterator"}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));

        addMarker(cn, MARKER);
        return true;
    }

    // -------------------------------------------------------------------------
    // 3. Lithostitched AlternateJigsawGenerator$StructurePoolGenerator: blank pool guard (T2-10.2)
    // -------------------------------------------------------------------------
    private static boolean patchLithoJigsawPoolHolder(ClassNode cn) {
        final String MARKER = "oalgo$s50EmptyPoolGuard";
        if (hasField(cn, MARKER)) return false;

        final String OWNER = cn.name;
        final String RKEY = "net/minecraft/resources/ResourceKey";
        final String BPOS = "net/minecraft/core/BlockPos";
        final String HOLDER = "net/minecraft/core/Holder";
        final String POOL = "net/minecraft/world/level/levelgen/structure/pools/StructureTemplatePool";

        MethodNode m = findMethod(cn, "getTemplatePoolHolder",
                "(L" + RKEY + ";L" + BPOS + ";)L" + HOLDER + ";");
        m.instructions.clear();
        m.tryCatchBlocks.clear();
        m.localVariables = null;

        InsnList il = m.instructions;
        LabelNode lLookup = new LabelNode();
        LabelNode lPresent = new LabelNode();
        LabelNode lRetNull = new LabelNode();
        LabelNode lRetHolder = new LabelNode();

        // if (key == null || key.identifier().getPath().isEmpty()) return null;
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRetNull));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RKEY, "identifier", "()Lnet/minecraft/resources/Identifier;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/resources/Identifier", "getPath", "()Ljava/lang/String;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lRetNull));

        il.add(lLookup);
        il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{OWNER, RKEY, BPOS}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "registry", "Lnet/minecraft/core/HolderGetter;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/HolderGetter", "get", "(L" + RKEY + ";)Ljava/util/Optional;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lPresent));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "dev/worldgen/lithostitched/impl/Lithostitched", "LOGGER", "Lorg/slf4j/Logger;"));
        il.add(new LdcInsnNode("Couldn't find template pool reference: {} (Jigsaw block location: {})"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RKEY, "identifier", "()Lnet/minecraft/resources/Identifier;", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BPOS, "toShortString", "()Ljava/lang/String;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "org/slf4j/Logger", "warn", "(Ljava/lang/String;Ljava/lang/Object;Ljava/lang/Object;)V", true));
        il.add(new JumpInsnNode(Opcodes.GOTO, lRetNull));

        il.add(lPresent);
        il.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{OWNER, RKEY, BPOS, "java/util/Optional"}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, HOLDER));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, HOLDER, "value", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, POOL));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, POOL, "size", "()I", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lRetHolder));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/data/worldgen/Pools", "EMPTY", "L" + RKEY + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, HOLDER, "is", "(L" + RKEY + ";)Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, lRetNull));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "dev/worldgen/lithostitched/impl/Lithostitched", "LOGGER", "Lorg/slf4j/Logger;"));
        il.add(new LdcInsnNode("Referenced template pool is empty: {} (Jigsaw block location: {})"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RKEY, "identifier", "()Lnet/minecraft/resources/Identifier;", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BPOS, "toShortString", "()Ljava/lang/String;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "org/slf4j/Logger", "warn", "(Ljava/lang/String;Ljava/lang/Object;Ljava/lang/Object;)V", true));
        il.add(new JumpInsnNode(Opcodes.GOTO, lRetNull));

        il.add(lRetHolder);
        il.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{OWNER, RKEY, BPOS, "java/util/Optional", HOLDER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lRetNull);
        il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{OWNER, RKEY, BPOS}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new InsnNode(Opcodes.ARETURN));

        addMarker(cn, MARKER);
        return true;
    }

    // -------------------------------------------------------------------------
    // 4. StructurePieceCountsManager (IntegratedAPI + RepurposedStructures): ConcurrentHashMap
    // -------------------------------------------------------------------------
    private static boolean patchPieceCountsManager(ClassNode cn, boolean alsoClearMaxInApply) {
        final String MARKER = "oalgo$s50ConcurrentCache";
        if (hasField(cn, MARKER)) return false;

        MethodNode init = findMethod(cn, "<init>", "()V");
        int replaced = 0;
        for (AbstractInsnNode insn = init.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof FieldInsnNode fin && fin.getOpcode() == Opcodes.PUTFIELD
                    && ("cachedRequirePiecesMap".equals(fin.name) || "cachedMaxCountPiecesMap".equals(fin.name))) {
                AbstractInsnNode prev1 = fin.getPrevious();
                AbstractInsnNode prev2 = prev1 != null ? prev1.getPrevious() : null;
                AbstractInsnNode prev3 = prev2 != null ? prev2.getPrevious() : null;
                if (prev1 instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESPECIAL
                        && "java/util/HashMap".equals(mi.owner) && "<init>".equals(mi.name)
                        && prev2 != null && prev2.getOpcode() == Opcodes.DUP
                        && prev3 instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW
                        && "java/util/HashMap".equals(ti.desc)) {
                    ti.desc = "java/util/concurrent/ConcurrentHashMap";
                    mi.owner = "java/util/concurrent/ConcurrentHashMap";
                    replaced++;
                }
            }
        }
        if (replaced != 2) {
            throw new IllegalStateException("Expected 2 HashMap caches in " + cn.name + ".<init>, got " + replaced);
        }

        if (alsoClearMaxInApply) {
            MethodNode apply = findMethod(cn, "apply",
                    "(Ljava/util/Map;Lnet/minecraft/server/packs/resources/ResourceManager;Lnet/minecraft/util/profiling/ProfilerFiller;)V");
            boolean inserted = false;
            for (AbstractInsnNode insn = apply.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                if (insn instanceof FieldInsnNode fin && fin.getOpcode() == Opcodes.GETFIELD
                        && "cachedRequirePiecesMap".equals(fin.name)) {
                    AbstractInsnNode next = fin.getNext();
                    if (next instanceof MethodInsnNode mi && "clear".equals(mi.name)) {
                        InsnList clr = new InsnList();
                        clr.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        clr.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "cachedMaxCountPiecesMap", "Ljava/util/Map;"));
                        clr.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "clear", "()V", true));
                        apply.instructions.insert(next, clr);
                        inserted = true;
                        break;
                    }
                }
            }
            if (!inserted) {
                throw new IllegalStateException("Could not locate cachedRequirePiecesMap.clear() in " + cn.name + ".apply");
            }
        }

        addMarker(cn, MARKER);
        return true;
    }

    // -------------------------------------------------------------------------
    // 5. IntegratedAPI & Moogs EnhancedBeardifierHelper: Stream->loop (+ Moogs computeDensity indexed loop)
    // -------------------------------------------------------------------------
    private static boolean patchBeardifierFilter(ClassNode cn, boolean alsoPatchMoogsComputeDensity) {
        final String MARKER = "oalgo$s50BeardOpt";
        if (hasField(cn, MARKER)) return false;

        MethodNode m = findMethod(cn, "forStructuresInChunk",
                "(Lnet/minecraft/world/level/StructureManager;Lnet/minecraft/world/level/ChunkPos;Lnet/minecraft/world/level/levelgen/Beardifier;)Lnet/minecraft/world/level/levelgen/Beardifier;");
        boolean replaced = false;
        for (AbstractInsnNode n0 = m.instructions.getFirst(); n0 != null; n0 = n0.getNext()) {
            if (n0 instanceof MethodInsnNode m0 && m0.getOpcode() == Opcodes.INVOKEINTERFACE
                    && "java/util/List".equals(m0.owner) && "stream".equals(m0.name)) {
                AbstractInsnNode n1 = nextReal(m0);
                AbstractInsnNode n2 = nextReal(n1);
                AbstractInsnNode n3 = nextReal(n2);
                AbstractInsnNode n4 = nextReal(n3);
                AbstractInsnNode n5 = nextReal(n4);
                if (n1 instanceof VarInsnNode v1 && v1.getOpcode() == Opcodes.ALOAD
                        && n2 instanceof VarInsnNode v2 && v2.getOpcode() == Opcodes.ILOAD
                        && n3 instanceof InvokeDynamicInsnNode indy && "test".equals(indy.name)
                        && n4 instanceof MethodInsnNode m4 && "filter".equals(m4.name)
                        && n5 instanceof MethodInsnNode m5 && "toList".equals(m5.name)) {
                    InsnList rep = new InsnList();
                    rep.add(new VarInsnNode(Opcodes.ALOAD, v1.var));
                    rep.add(new VarInsnNode(Opcodes.ILOAD, v2.var));
                    rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$filterPieces",
                            "(Ljava/util/List;Lnet/minecraft/world/level/ChunkPos;I)Ljava/util/List;", false));
                    m.instructions.insertBefore(n0, rep);
                    m.instructions.remove(n0);
                    m.instructions.remove(n1);
                    m.instructions.remove(n2);
                    m.instructions.remove(n3);
                    m.instructions.remove(n4);
                    m.instructions.remove(n5);
                    replaced = true;
                    break;
                }
            }
        }
        if (!replaced) {
            throw new IllegalStateException("Stream filter pattern not found in " + cn.name + ".forStructuresInChunk");
        }

        // Synthesize oalgo$filterPieces(List, ChunkPos, int) -> List
        if (!hasMethod(cn, "oalgo$filterPieces", "(Ljava/util/List;Lnet/minecraft/world/level/ChunkPos;I)Ljava/util/List;")) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                    "oalgo$filterPieces",
                    "(Ljava/util/List;Lnet/minecraft/world/level/ChunkPos;I)Ljava/util/List;", null, null);
            InsnList il = h.instructions;
            final String CPOS = "net/minecraft/world/level/ChunkPos";
            final String PIECE = "net/minecraft/world/level/levelgen/structure/StructurePiece";
            // locals: 0=pieces, 1=chunkPos, 2=reach, 3=size, 4=out(ArrayList), 5=i, 6=p
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            il.add(new VarInsnNode(Opcodes.ISTORE, 3));
            LabelNode lNonEmpty = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFNE, lNonEmpty));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Collections", "emptyList", "()Ljava/util/List;", false));
            il.add(new InsnNode(Opcodes.ARETURN));

            il.add(lNonEmpty);
            il.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{"java/util/List", CPOS, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
            il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 4));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 5));

            LabelNode lHead = new LabelNode();
            LabelNode lNext = new LabelNode();
            LabelNode lEnd = new LabelNode();
            il.add(lHead);
            il.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{"java/util/List", CPOS, Opcodes.INTEGER, Opcodes.INTEGER, "java/util/ArrayList", Opcodes.INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new VarInsnNode(Opcodes.ILOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lEnd));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, PIECE));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PIECE, "isCloseToChunk", "(L" + CPOS + ";I)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(lNext);
            il.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{"java/util/List", CPOS, Opcodes.INTEGER, Opcodes.INTEGER, "java/util/ArrayList", Opcodes.INTEGER}, 0, new Object[]{}));
            il.add(new IincInsnNode(5, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lHead));
            il.add(lEnd);
            il.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{"java/util/List", CPOS, Opcodes.INTEGER, Opcodes.INTEGER, "java/util/ArrayList", Opcodes.INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(h);
        }

        if (alsoPatchMoogsComputeDensity) {
            final String DATA = "com/finndog/moogs_structures/world/structures/terrainadaptation/beardifier/EnhancedBeardifierData";
            final String RIGID = "com/finndog/moogs_structures/world/structures/terrainadaptation/beardifier/EnhancedBeardifierRigid";
            final String JUNC = "com/finndog/moogs_structures/world/structures/terrainadaptation/beardifier/EnhancedJigsawJunction";
            final String OLIST = "it/unimi/dsi/fastutil/objects/ObjectList";
            MethodNode cd = findMethod(cn, "computeDensity", "(IIIDL" + DATA + ";)D");
            cd.instructions.clear();
            cd.tryCatchBlocks.clear();
            cd.localVariables = null;

            InsnList il = cd.instructions;
            // locals: 0=x, 1=y, 2=z, 3-4=density(double), 5=data, 6-7=delta(double), 8=list(ObjectList), 9=i, 10=n
            il.add(new InsnNode(Opcodes.DCONST_0));
            il.add(new VarInsnNode(Opcodes.DSTORE, 6));

            // Pieces indexed loop (zero iterator allocation!)
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, DATA, "moogs_structures_getEnhancedPieces", "()L" + OLIST + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 8));
            LabelNode lJunc = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lJunc));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 9));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, OLIST, "size", "()I", true));
            il.add(new VarInsnNode(Opcodes.ISTORE, 10));
            LabelNode lPHead = new LabelNode();
            il.add(lPHead);
            il.add(new FrameNode(Opcodes.F_FULL, 9, new Object[]{Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.DOUBLE, DATA, Opcodes.DOUBLE, OLIST, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 9));
            il.add(new VarInsnNode(Opcodes.ILOAD, 10));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lJunc));
            il.add(new VarInsnNode(Opcodes.DLOAD, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new VarInsnNode(Opcodes.ILOAD, 9));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, OLIST, "get", "(I)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, RIGID));
            il.add(new VarInsnNode(Opcodes.ILOAD, 0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "rigidContribution", "(L" + RIGID + ";III)D", false));
            il.add(new InsnNode(Opcodes.DADD));
            il.add(new VarInsnNode(Opcodes.DSTORE, 6));
            il.add(new IincInsnNode(9, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lPHead));

            // Junctions indexed loop (zero iterator allocation!)
            il.add(lJunc);
            il.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.DOUBLE, DATA, Opcodes.DOUBLE}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, DATA, "moogs_structures_getEnhancedJunctions", "()L" + OLIST + ";", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 8));
            LabelNode lRoof = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lRoof));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 9));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, OLIST, "size", "()I", true));
            il.add(new VarInsnNode(Opcodes.ISTORE, 10));
            LabelNode lJHead = new LabelNode();
            il.add(lJHead);
            il.add(new FrameNode(Opcodes.F_FULL, 9, new Object[]{Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.DOUBLE, DATA, Opcodes.DOUBLE, OLIST, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 9));
            il.add(new VarInsnNode(Opcodes.ILOAD, 10));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lRoof));
            il.add(new VarInsnNode(Opcodes.DLOAD, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 8));
            il.add(new VarInsnNode(Opcodes.ILOAD, 9));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, OLIST, "get", "(I)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, JUNC));
            il.add(new VarInsnNode(Opcodes.ILOAD, 0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new VarInsnNode(Opcodes.ILOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "junctionContribution", "(L" + JUNC + ";III)D", false));
            il.add(new InsnNode(Opcodes.DADD));
            il.add(new VarInsnNode(Opcodes.DSTORE, 6));
            il.add(new IincInsnNode(9, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lJHead));

            // Roof floor clamp
            il.add(lRoof);
            il.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.DOUBLE, DATA, Opcodes.DOUBLE}, 0, new Object[]{}));
            LabelNode lRet = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, DATA, "moogs_structures_getRoofFloorY", "()I", true));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPLT, lRet));
            il.add(new VarInsnNode(Opcodes.DLOAD, 6));
            il.add(new InsnNode(Opcodes.DCONST_0));
            il.add(new InsnNode(Opcodes.DCMPG));
            il.add(new JumpInsnNode(Opcodes.IFGE, lRet));
            il.add(new InsnNode(Opcodes.DCONST_0));
            il.add(new VarInsnNode(Opcodes.DSTORE, 6));

            il.add(lRet);
            il.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.DOUBLE, DATA, Opcodes.DOUBLE}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.DLOAD, 3));
            il.add(new VarInsnNode(Opcodes.DLOAD, 6));
            il.add(new InsnNode(Opcodes.DADD));
            il.add(new InsnNode(Opcodes.DRETURN));
        }

        addMarker(cn, MARKER);
        return true;
    }

    // -------------------------------------------------------------------------
    // 6. AllOfCondition & AnyOfCondition (IntegratedAPI + YungsAPI): Stream->indexed loop
    // -------------------------------------------------------------------------
    private static boolean patchConditionLoop(ClassNode cn, String ctxCls, String condCls, boolean isAllOf) {
        final String MARKER = "oalgo$s50CondLoop";
        if (hasField(cn, MARKER)) return false;

        MethodNode m = findMethod(cn, "passes", "(L" + ctxCls + ";)Z");
        m.instructions.clear();
        m.tryCatchBlocks.clear();
        m.localVariables = null;

        InsnList il = m.instructions;
        // locals: 0=this, 1=ctx, 2=list, 3=i, 4=n
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "conditions", "Ljava/util/List;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4));

        LabelNode lHead = new LabelNode();
        LabelNode lNext = new LabelNode();
        LabelNode lEnd = new LabelNode();
        il.add(lHead);
        il.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{cn.name, ctxCls, "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lEnd));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, condCls));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, condCls, "passes", "(L" + ctxCls + ";)Z", false));
        if (isAllOf) {
            il.add(new JumpInsnNode(Opcodes.IFNE, lNext));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
        } else {
            il.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IRETURN));
        }
        il.add(lNext);
        il.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{cn.name, ctxCls, "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new IincInsnNode(3, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lHead));
        il.add(lEnd);
        il.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{cn.name, ctxCls, "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new InsnNode(isAllOf ? Opcodes.ICONST_1 : Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));

        addMarker(cn, MARKER);
        return true;
    }

    // -------------------------------------------------------------------------
    // 7. BloxysStructures tick procedures: hoist constant Identifier.parse(String) (A4-J12)
    // -------------------------------------------------------------------------
    private static boolean patchHoistIdentifierParse(ClassNode cn) {
        final String MARKER = "oalgo$s50IdHoist";
        if (hasField(cn, MARKER)) return false;

        Map<String, Integer> strToIdx = new LinkedHashMap<>();
        int replaced = 0;
        for (MethodNode m : cn.methods) {
            if ("<clinit>".equals(m.name)) continue;
            for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; ) {
                AbstractInsnNode next = nextReal(insn);
                if (insn instanceof LdcInsnNode ldc && ldc.cst instanceof String s
                        && next instanceof MethodInsnNode mi
                        && mi.getOpcode() == Opcodes.INVOKESTATIC
                        && "net/minecraft/resources/Identifier".equals(mi.owner)
                        && "parse".equals(mi.name)
                        && "(Ljava/lang/String;)Lnet/minecraft/resources/Identifier;".equals(mi.desc)) {
                    int idx = strToIdx.computeIfAbsent(s, k -> strToIdx.size());
                    AbstractInsnNode after = mi.getNext();
                    m.instructions.insertBefore(ldc, new MethodInsnNode(
                            Opcodes.INVOKESTATIC, cn.name, "oalgo$id$" + idx,
                            "()Lnet/minecraft/resources/Identifier;", false));
                    m.instructions.remove(ldc);
                    m.instructions.remove(mi);
                    replaced++;
                    insn = after;
                    continue;
                }
                insn = insn.getNext();
            }
        }
        if (replaced == 0) return false;

        final String ID = "net/minecraft/resources/Identifier";
        for (Map.Entry<String, Integer> e : strToIdx.entrySet()) {
            String s = e.getKey();
            int idx = e.getValue();
            String fName = "oalgo$idCache$" + idx;
            String mName = "oalgo$id$" + idx;
            if (!hasField(cn, fName)) {
                cn.fields.add(new FieldNode(
                        Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC,
                        fName, "L" + ID + ";", null, null));
            }
            if (!hasMethod(cn, mName, "()L" + ID + ";")) {
                MethodNode hm = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                        mName, "()L" + ID + ";", null, null);
                InsnList il = hm.instructions;
                LabelNode lRet = new LabelNode();
                il.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, fName, "L" + ID + ";"));
                il.add(new VarInsnNode(Opcodes.ASTORE, 0));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new JumpInsnNode(Opcodes.IFNONNULL, lRet));
                il.add(new LdcInsnNode(s));
                il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ID, "parse", "(Ljava/lang/String;)L" + ID + ";", false));
                il.add(new VarInsnNode(Opcodes.ASTORE, 0));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, fName, "L" + ID + ";"));
                il.add(lRet);
                il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{ID}, 0, new Object[]{}));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new InsnNode(Opcodes.ARETURN));
                cn.methods.add(hm);
            }
        }

        addMarker(cn, MARKER);
        return true;
    }

    // -------------------------------------------------------------------------
    // 8. YUNG's EnhancedBeardifierHelper.computeDensity: zero BoundingBox allocs!
    // -------------------------------------------------------------------------
    private static boolean patchYungsBeardComputeDensity(ClassNode cn) {
        final String MARKER = "oalgo$s50ZeroBox";
        if (hasField(cn, MARKER)) return false;

        final String DATA = "com/yungnickyoung/minecraft/yungsapi/world/structure/terrainadaptation/beardifier/EnhancedBeardifierData";
        final String RIGID = "com/yungnickyoung/minecraft/yungsapi/world/structure/terrainadaptation/beardifier/EnhancedBeardifierRigid";
        final String JUNC = "com/yungnickyoung/minecraft/yungsapi/world/structure/terrainadaptation/beardifier/EnhancedJigsawJunction";
        final String ADAPT = "com/yungnickyoung/minecraft/yungsapi/world/structure/terrainadaptation/adaptations/EnhancedTerrainAdaptation";
        final String PAD = "com/yungnickyoung/minecraft/yungsapi/world/structure/terrainadaptation/adaptations/EnhancedTerrainAdaptation$Padding";
        final String NONE_ADAPT = "com/yungnickyoung/minecraft/yungsapi/world/structure/terrainadaptation/adaptations/NoneAdaptation";
        final String AQ = "com/yungnickyoung/minecraft/yungsapi/world/structure/terrainadaptation/aquiferoverride/AquiferOverride";
        final String NONE_AQ = "com/yungnickyoung/minecraft/yungsapi/world/structure/terrainadaptation/aquiferoverride/NoneAquiferOverride";
        final String BBOX = "net/minecraft/world/level/levelgen/structure/BoundingBox";
        final String ROT = "net/minecraft/world/level/block/Rotation";
        final String DIR = "net/minecraft/core/Direction";
        final String AXIS = "net/minecraft/core/Direction$Axis";
        final String OITER = "it/unimi/dsi/fastutil/objects/ObjectListIterator";
        final String JJ = "net/minecraft/world/level/levelgen/structure/pools/JigsawJunction";

        MethodNode cd = findMethod(cn, "computeDensity", "(IIIDL" + DATA + ";)D");
        cd.instructions.clear();
        cd.tryCatchBlocks.clear();
        cd.localVariables = null;

        InsnList il = cd.instructions;
        // locals:
        // 0=x, 1=y, 2=z, 3-4=density(double), 5=data, 6=aquiferOverride(AquiferOverride), 7=pieceIter(ObjectListIterator)
        // Piece loop temporaries:
        // 8=rigid, 9=bb, 10=adapt, 11=pad, 12=xPad, 13=zPad, 14=yOff
        // 15=minX, 16=maxX, 17=minY, 18=maxY, 19=minZ, 20=maxZ
        // 21=dx, 22=dy, 23=dz, 24=relY, 25-26=contrib(double)
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, NONE_AQ, "INSTANCE", "L" + NONE_AQ + ";"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, DATA, "yungsapi_getEnhancedPieceIterator", "()L" + OITER + ";", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));

        LabelNode lPieceHead = new LabelNode();
        LabelNode lAfterPieces = new LabelNode();
        il.add(lPieceHead);
        il.add(new FrameNode(Opcodes.F_FULL, 7, new Object[]{Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.DOUBLE, DATA, AQ, OITER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lAfterPieces));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, OITER, "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lAfterPieces));

        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, OITER, "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, RIGID));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RIGID, "pieceBoundingBox", "()L" + BBOX + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 9));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RIGID, "pieceTerrainAdaptation", "()L" + ADAPT + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 10));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ADAPT, "getPadding", "()L" + PAD + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 11));

        // axis = rigid.rotation().rotate(Direction.EAST).getAxis();
        LabelNode lAxisZ = new LabelNode();
        LabelNode lPadDone = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RIGID, "rotation", "()L" + ROT + ";", false));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, DIR, "EAST", "L" + DIR + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ROT, "rotate", "(L" + DIR + ";)L" + DIR + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DIR, "getAxis", "()L" + AXIS + ";", false));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, AXIS, "X", "L" + AXIS + ";"));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lAxisZ));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PAD, "x", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 12));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PAD, "z", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 13));
        il.add(new JumpInsnNode(Opcodes.GOTO, lPadDone));

        il.add(lAxisZ);
        il.add(new FrameNode(Opcodes.F_FULL, 11, new Object[]{Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.DOUBLE, DATA, AQ, OITER, RIGID, BBOX, ADAPT, PAD}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PAD, "z", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 12));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PAD, "x", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 13));

        il.add(lPadDone);
        il.add(new FrameNode(Opcodes.F_FULL, 13, new Object[]{Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.DOUBLE, DATA, AQ, OITER, RIGID, BBOX, ADAPT, PAD, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        // yOff = (int) adapt.getBottomOffset();
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ADAPT, "getBottomOffset", "()D", false));
        il.add(new InsnNode(Opcodes.D2I));
        il.add(new VarInsnNode(Opcodes.ISTORE, 14));

        // Primitive bounds (zero BoundingBox allocations, branchless min/max normalization matching BoundingBox.<init>):
        // minX/maxX = sort(bb.minX() - xPad, bb.maxX() + xPad)
        // minY/maxY = sort(bb.minY() + yOff - pad.bottom(), bb.maxY() + yOff + pad.top())
        // minZ/maxZ = sort(bb.minZ() - zPad, bb.maxZ() + zPad)
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BBOX, "minX", "()I", false));
        il.add(new VarInsnNode(Opcodes.ILOAD, 12));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new VarInsnNode(Opcodes.ISTORE, 21));

        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BBOX, "maxX", "()I", false));
        il.add(new VarInsnNode(Opcodes.ILOAD, 12));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ISTORE, 22));

        il.add(new VarInsnNode(Opcodes.ILOAD, 21));
        il.add(new VarInsnNode(Opcodes.ILOAD, 22));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 15));
        il.add(new VarInsnNode(Opcodes.ILOAD, 21));
        il.add(new VarInsnNode(Opcodes.ILOAD, 22));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 16));

        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BBOX, "minY", "()I", false));
        il.add(new VarInsnNode(Opcodes.ILOAD, 14));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PAD, "bottom", "()I", false));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new VarInsnNode(Opcodes.ISTORE, 21));

        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BBOX, "maxY", "()I", false));
        il.add(new VarInsnNode(Opcodes.ILOAD, 14));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PAD, "top", "()I", false));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ISTORE, 22));

        il.add(new VarInsnNode(Opcodes.ILOAD, 21));
        il.add(new VarInsnNode(Opcodes.ILOAD, 22));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 17));
        il.add(new VarInsnNode(Opcodes.ILOAD, 21));
        il.add(new VarInsnNode(Opcodes.ILOAD, 22));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 18));

        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BBOX, "minZ", "()I", false));
        il.add(new VarInsnNode(Opcodes.ILOAD, 13));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new VarInsnNode(Opcodes.ISTORE, 21));

        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BBOX, "maxZ", "()I", false));
        il.add(new VarInsnNode(Opcodes.ILOAD, 13));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ISTORE, 22));

        il.add(new VarInsnNode(Opcodes.ILOAD, 21));
        il.add(new VarInsnNode(Opcodes.ILOAD, 22));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 19));
        il.add(new VarInsnNode(Opcodes.ILOAD, 21));
        il.add(new VarInsnNode(Opcodes.ILOAD, 22));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 20));

        // dx = Math.max(0, Math.max(minX - x, x - maxX))
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 15));
        il.add(new VarInsnNode(Opcodes.ILOAD, 0));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new VarInsnNode(Opcodes.ILOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 16));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 21));

        // dy = Math.max(0, Math.max(minY - y, y - maxY))
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 17));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new VarInsnNode(Opcodes.ILOAD, 18));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 22));

        // dz = Math.max(0, Math.max(minZ - z, z - maxZ))
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 19));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 20));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 23));

        // relY = y - minY
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new VarInsnNode(Opcodes.ILOAD, 17));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new VarInsnNode(Opcodes.ISTORE, 24));

        il.add(new InsnNode(Opcodes.DCONST_0));
        il.add(new VarInsnNode(Opcodes.DSTORE, 25));
        LabelNode lAddP = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, NONE_ADAPT, "INSTANCE", "L" + NONE_ADAPT + ";"));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lAddP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new VarInsnNode(Opcodes.ILOAD, 21));
        il.add(new VarInsnNode(Opcodes.ILOAD, 22));
        il.add(new VarInsnNode(Opcodes.ILOAD, 23));
        il.add(new VarInsnNode(Opcodes.ILOAD, 24));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ADAPT, "computeDensityFactor", "(IIII)D", false));
        il.add(new LdcInsnNode(Double.valueOf(0.8d)));
        il.add(new InsnNode(Opcodes.DMUL));
        il.add(new VarInsnNode(Opcodes.DSTORE, 25));

        il.add(lAddP);
        il.add(new FrameNode(Opcodes.F_FULL, 25, new Object[]{
                Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.DOUBLE, DATA, AQ, OITER,
                RIGID, BBOX, ADAPT, PAD, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.DOUBLE
        }, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.DLOAD, 3));
        il.add(new VarInsnNode(Opcodes.DLOAD, 25));
        il.add(new InsnNode(Opcodes.DADD));
        il.add(new VarInsnNode(Opcodes.DSTORE, 3));
        il.add(new VarInsnNode(Opcodes.DLOAD, 25));
        il.add(new InsnNode(Opcodes.DCONST_0));
        il.add(new InsnNode(Opcodes.DCMPL));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lPieceHead));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ADAPT, "getAquiferOverride", "()L" + AQ + ";", false));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, NONE_AQ, "INSTANCE", "L" + NONE_AQ + ";"));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lPieceHead));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ADAPT, "getAquiferOverride", "()L" + AQ + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new JumpInsnNode(Opcodes.GOTO, lPieceHead));

        // Junctions loop (identical semantics)
        il.add(lAfterPieces);
        il.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.DOUBLE, DATA, AQ}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, DATA, "yungsapi_getEnhancedJunctionIterator", "()L" + OITER + ";", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));

        LabelNode lJuncHead = new LabelNode();
        LabelNode lAfterJunc = new LabelNode();
        il.add(lJuncHead);
        il.add(new FrameNode(Opcodes.F_FULL, 8, new Object[]{Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.DOUBLE, DATA, AQ, Opcodes.TOP, OITER}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lAfterJunc));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, OITER, "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lAfterJunc));

        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, OITER, "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, JUNC));
        il.add(new VarInsnNode(Opcodes.ASTORE, 9));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, JUNC, "jigsawJunction", "()L" + JJ + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 10));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, JUNC, "pieceTerrainAdaptation", "()L" + ADAPT + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 11));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, JJ, "getSourceGroundY", "()I", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ADAPT, "getBottomOffset", "()D", false));
        il.add(new InsnNode(Opcodes.D2I));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ISTORE, 12));
        il.add(new VarInsnNode(Opcodes.ILOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, JJ, "getSourceX", "()I", false));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new VarInsnNode(Opcodes.ISTORE, 13));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new VarInsnNode(Opcodes.ILOAD, 12));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new VarInsnNode(Opcodes.ISTORE, 14));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, JJ, "getSourceZ", "()I", false));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new VarInsnNode(Opcodes.ISTORE, 15));

        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new VarInsnNode(Opcodes.ILOAD, 13));
        il.add(new VarInsnNode(Opcodes.ILOAD, 14));
        il.add(new VarInsnNode(Opcodes.ILOAD, 15));
        il.add(new VarInsnNode(Opcodes.ILOAD, 14));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ADAPT, "computeDensityFactor", "(IIII)D", false));
        il.add(new LdcInsnNode(Double.valueOf(0.4d)));
        il.add(new InsnNode(Opcodes.DMUL));
        il.add(new VarInsnNode(Opcodes.DSTORE, 16));
        il.add(new VarInsnNode(Opcodes.DLOAD, 3));
        il.add(new VarInsnNode(Opcodes.DLOAD, 16));
        il.add(new InsnNode(Opcodes.DADD));
        il.add(new VarInsnNode(Opcodes.DSTORE, 3));
        il.add(new VarInsnNode(Opcodes.DLOAD, 16));
        il.add(new InsnNode(Opcodes.DCONST_0));
        il.add(new InsnNode(Opcodes.DCMPL));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lJuncHead));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ADAPT, "getAquiferOverride", "()L" + AQ + ";", false));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, NONE_AQ, "INSTANCE", "L" + NONE_AQ + ";"));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lJuncHead));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ADAPT, "getAquiferOverride", "()L" + AQ + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new JumpInsnNode(Opcodes.GOTO, lJuncHead));

        il.add(lAfterJunc);
        il.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.DOUBLE, DATA, AQ}, 0, new Object[]{}));
        LabelNode lRet = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, NONE_AQ, "INSTANCE", "L" + NONE_AQ + ";"));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "updateAquiferOverrideMask", "(L" + DATA + ";L" + AQ + ";III)V", false));

        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.DOUBLE, DATA, AQ}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.DLOAD, 3));
        il.add(new InsnNode(Opcodes.DRETURN));

        addMarker(cn, MARKER);
        return true;
    }

    // -------------------------------------------------------------------------
    // 9. BetterDesertTemples PharaohUtil: eliminate EquipmentSlot.values() + 2 Streams
    // -------------------------------------------------------------------------
    private static boolean patchPharaohUtil(ClassNode cn) {
        final String MARKER = "oalgo$s50PharaohLoop";
        if (hasField(cn, MARKER)) return false;

        final String OWNER = cn.name;
        final String HUSK = "net/minecraft/world/entity/monster/zombie/Husk";
        final String SLOT = "net/minecraft/world/entity/EquipmentSlot";
        final String STACK = "net/minecraft/world/item/ItemStack";
        final String PROF = "net/minecraft/world/item/component/ResolvableProfile";
        final String PROP = "com/mojang/authlib/properties/Property";
        final String TEX = "eyJ0ZXh0dXJlcyI6eyJTS0lOIjp7InVybCI6Imh0dHA6Ly90ZXh0dXJlcy5taW5lY3JhZnQubmV0L3RleHR1cmUvMTM1MGMwNDk5YTY4YmNkOWM3NWIyNWMxOTIzMTQzOWIxMDhkMDI3NTlmNDM1ZTMzZTRhZWU5ZWQxZGQyNDFhMiJ9fX0=";

        if (!hasField(cn, "oalgo$slots")) {
            cn.fields.add(new FieldNode(
                    Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC,
                    "oalgo$slots", "[L" + SLOT + ";", null, null));
        }
        if (!hasMethod(cn, "oalgo$getSlots", "()[L" + SLOT + ";")) {
            MethodNode gs = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                    "oalgo$getSlots", "()[L" + SLOT + ";", null, null);
            InsnList il = gs.instructions;
            LabelNode lRet = new LabelNode();
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, "oalgo$slots", "[L" + SLOT + ";"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lRet));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SLOT, "values", "()[L" + SLOT + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, OWNER, "oalgo$slots", "[L" + SLOT + ";"));
            il.add(lRet);
            il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{"[L" + SLOT + ";"}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(gs);
        }

        // Rewrite isPharaoh(Object)
        MethodNode isP = findMethod(cn, "isPharaoh", "(Ljava/lang/Object;)Z");
        isP.instructions.clear();
        isP.tryCatchBlocks.clear();
        isP.localVariables = null;
        {
            InsnList il = isP.instructions;
            // locals: 0=obj, 1=husk, 2=stack, 3=slots, 4=i, 5=len, 6=slot
            LabelNode lIsHusk = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, HUSK));
            il.add(new JumpInsnNode(Opcodes.IFNE, lIsHusk));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));

            il.add(lIsHusk);
            il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{"java/lang/Object"}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, HUSK));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));

            // Fast-path: check EquipmentSlot.HEAD first
            LabelNode lRest = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, SLOT, "HEAD", "L" + SLOT + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, HUSK, "getItemBySlot", "(L" + SLOT + ";)L" + STACK + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/item/Items", "PLAYER_HEAD", "Lnet/minecraft/world/item/Item;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STACK, "is", "(Ljava/lang/Object;)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lRest));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, "isPharoahHead", "(L" + STACK + ";)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lRest));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IRETURN));

            // Remaining slots loop (cached array, zero allocs)
            il.add(lRest);
            il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{"java/lang/Object", HUSK}, 0, new Object[]{}));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, "oalgo$getSlots", "()[L" + SLOT + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new VarInsnNode(Opcodes.ISTORE, 4));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new InsnNode(Opcodes.ARRAYLENGTH));
            il.add(new VarInsnNode(Opcodes.ISTORE, 5));

            LabelNode lHead = new LabelNode();
            LabelNode lNext = new LabelNode();
            LabelNode lFalse = new LabelNode();
            il.add(lHead);
            il.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{"java/lang/Object", HUSK, Opcodes.TOP, "[L" + SLOT + ";", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new VarInsnNode(Opcodes.ILOAD, 5));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lFalse));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ILOAD, 4));
            il.add(new InsnNode(Opcodes.AALOAD));
            il.add(new VarInsnNode(Opcodes.ASTORE, 6));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, SLOT, "HEAD", "L" + SLOT + ";"));
            il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 6));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, HUSK, "getItemBySlot", "(L" + SLOT + ";)L" + STACK + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/item/Items", "PLAYER_HEAD", "Lnet/minecraft/world/item/Item;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STACK, "is", "(Ljava/lang/Object;)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, "isPharoahHead", "(L" + STACK + ";)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IRETURN));

            il.add(lNext);
            il.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{"java/lang/Object", HUSK, Opcodes.TOP, "[L" + SLOT + ";", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
            il.add(new IincInsnNode(4, 1));
            il.add(new JumpInsnNode(Opcodes.GOTO, lHead));

            il.add(lFalse);
            il.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{"java/lang/Object", HUSK, Opcodes.TOP, "[L" + SLOT + ";", Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
        }

        // Rewrite isPharoahHead(ItemStack)
        MethodNode isH = findMethod(cn, "isPharoahHead", "(L" + STACK + ";)Z");
        isH.instructions.clear();
        isH.tryCatchBlocks.clear();
        isH.localVariables = null;
        {
            InsnList il = isH.instructions;
            // locals: 0=stack, 1=profile, 2=it, 3=prop
            LabelNode lFalse = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/component/DataComponents", "PROFILE", "Lnet/minecraft/core/component/DataComponentType;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, STACK, "get", "(Lnet/minecraft/core/component/DataComponentType;)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, PROF));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));

            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PROF, "partialProfile", "()Lcom/mojang/authlib/GameProfile;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/mojang/authlib/GameProfile", "properties", "()Lcom/mojang/authlib/properties/PropertyMap;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/mojang/authlib/properties/PropertyMap", "values", "()Ljava/util/Collection;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));

            LabelNode lLoop = new LabelNode();
            il.add(lLoop);
            il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{STACK, PROF, "java/util/Iterator"}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, PROP));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PROP, "name", "()Ljava/lang/String;", false));
            il.add(new LdcInsnNode("textures"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lLoop));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PROP, "value", "()Ljava/lang/String;", false));
            il.add(new LdcInsnNode(TEX));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "equals", "(Ljava/lang/Object;)Z", false));
            il.add(new JumpInsnNode(Opcodes.IFEQ, lLoop));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IRETURN));

            il.add(lFalse);
            il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{STACK}, 0, new Object[]{}));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
        }

        addMarker(cn, MARKER);
        return true;
    }

    // -------------------------------------------------------------------------
    // 10. Moogs GeneralUtils.getCachedFreeHeight: eliminate HeightKey alloc + lock-free buckets
    // -------------------------------------------------------------------------
    private static boolean patchMoogsGeneralUtils(ClassNode cn) {
        final String MARKER = "oalgo$s50HeightCache";
        if (hasField(cn, MARKER)) return false;

        final String OWNER = cn.name;
        final String CG = "net/minecraft/world/level/chunk/ChunkGenerator";
        final String HM = "net/minecraft/world/level/levelgen/Heightmap$Types";
        final String LHA = "net/minecraft/world/level/LevelHeightAccessor";
        final String RS = "net/minecraft/world/level/levelgen/RandomState";
        final String ARA = "java/util/concurrent/atomic/AtomicReferenceArray";
        final String CHM = "java/util/concurrent/ConcurrentHashMap";

        if (!hasField(cn, "oalgo$heightCache")) {
            cn.fields.add(new FieldNode(
                    Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE | Opcodes.ACC_SYNTHETIC,
                    "oalgo$heightCache", "Ljava/util/concurrent/ConcurrentMap;", null, null));
        }
        if (!hasMethod(cn, "oalgo$initHeightCache", "()Ljava/util/concurrent/ConcurrentMap;")) {
            MethodNode initHc = new MethodNode(
                    Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNCHRONIZED | Opcodes.ACC_SYNTHETIC,
                    "oalgo$initHeightCache", "()Ljava/util/concurrent/ConcurrentMap;", null, null);
            InsnList il = initHc.instructions;
            LabelNode lRet = new LabelNode();
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, "oalgo$heightCache", "Ljava/util/concurrent/ConcurrentMap;"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lRet));
            il.add(new TypeInsnNode(Opcodes.NEW, "com/google/common/collect/MapMaker"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "com/google/common/collect/MapMaker", "<init>", "()V", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/google/common/collect/MapMaker", "weakKeys", "()Lcom/google/common/collect/MapMaker;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/google/common/collect/MapMaker", "makeMap", "()Ljava/util/concurrent/ConcurrentMap;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, OWNER, "oalgo$heightCache", "Ljava/util/concurrent/ConcurrentMap;"));
            il.add(lRet);
            il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{"java/util/concurrent/ConcurrentMap"}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(initHc);
        }
        if (!hasMethod(cn, "oalgo$getHeightCache", "()Ljava/util/concurrent/ConcurrentMap;")) {
            MethodNode hc = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                    "oalgo$getHeightCache", "()Ljava/util/concurrent/ConcurrentMap;", null, null);
            InsnList il = hc.instructions;
            LabelNode lInit = new LabelNode();
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, "oalgo$heightCache", "Ljava/util/concurrent/ConcurrentMap;"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lInit));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(lInit);
            il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{"java/util/concurrent/ConcurrentMap"}, 0, new Object[]{}));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, "oalgo$initHeightCache", "()Ljava/util/concurrent/ConcurrentMap;", false));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(hc);
        }

        MethodNode m = findMethod(cn, "getCachedFreeHeight",
                "(L" + CG + ";IIL" + HM + ";L" + LHA + ";L" + RS + ";)I");
        m.instructions.clear();
        m.tryCatchBlocks.clear();
        m.localVariables = null;

        InsnList il = m.instructions;
        // locals: 0=gen, 1=x, 2=z, 3=type, 4=heightAccessor, 5=randomState
        // 6=outer(ConcurrentMap), 7=arr(AtomicReferenceArray), 8=fresh/prev, 9=ord(int),
        // 10=map(ConcurrentHashMap), 11=freshMap, 12=boxedKey(Long), 13=cached(Integer), 14=val(int)
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, "oalgo$getHeightCache", "()Ljava/util/concurrent/ConcurrentMap;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/concurrent/ConcurrentMap", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, ARA));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));

        LabelNode lHaveArr = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHaveArr));
        il.add(new TypeInsnNode(Opcodes.NEW, ARA));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HM, "values", "()[L" + HM + ";", false));
        il.add(new InsnNode(Opcodes.ARRAYLENGTH));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ARA, "<init>", "(I)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/concurrent/ConcurrentMap", "putIfAbsent", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, ARA));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHaveArr));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));

        il.add(lHaveArr);
        il.add(new FrameNode(Opcodes.F_FULL, 8, new Object[]{CG, Opcodes.INTEGER, Opcodes.INTEGER, HM, LHA, RS, "java/util/concurrent/ConcurrentMap", ARA}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, HM, "ordinal", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 9));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARA, "get", "(I)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, CHM));
        il.add(new VarInsnNode(Opcodes.ASTORE, 10));

        LabelNode lHaveMap = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHaveMap));
        il.add(new TypeInsnNode(Opcodes.NEW, CHM));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new IntInsnNode(Opcodes.SIPUSH, 256));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, CHM, "<init>", "(I)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 11));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARA, "compareAndSet", "(ILjava/lang/Object;Ljava/lang/Object;)Z", false));
        LabelNode lCasMiss = new LabelNode();
        il.add(new JumpInsnNode(Opcodes.IFEQ, lCasMiss));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new VarInsnNode(Opcodes.ASTORE, 10));
        il.add(new JumpInsnNode(Opcodes.GOTO, lHaveMap));

        il.add(lCasMiss);
        il.add(new FrameNode(Opcodes.F_FULL, 12, new Object[]{CG, Opcodes.INTEGER, Opcodes.INTEGER, HM, LHA, RS, "java/util/concurrent/ConcurrentMap", ARA, Opcodes.TOP, Opcodes.INTEGER, CHM, CHM}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARA, "get", "(I)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, CHM));
        il.add(new VarInsnNode(Opcodes.ASTORE, 10));

        il.add(lHaveMap);
        il.add(new FrameNode(Opcodes.F_FULL, 11, new Object[]{CG, Opcodes.INTEGER, Opcodes.INTEGER, HM, LHA, RS, "java/util/concurrent/ConcurrentMap", ARA, Opcodes.TOP, Opcodes.INTEGER, CHM}, 0, new Object[]{}));
        // Long boxedKey = Long.valueOf((((long) x) << 32) | (((long) z) & 0xFFFFFFFFL));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new InsnNode(Opcodes.I2L));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 32));
        il.add(new InsnNode(Opcodes.LSHL));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new InsnNode(Opcodes.I2L));
        il.add(new LdcInsnNode(Long.valueOf(0xFFFFFFFFL)));
        il.add(new InsnNode(Opcodes.LAND));
        il.add(new InsnNode(Opcodes.LOR));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Long", "valueOf", "(J)Ljava/lang/Long;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 12));

        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new VarInsnNode(Opcodes.ALOAD, 12));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHM, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Integer"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 13));

        LabelNode lMiss = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 13));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lMiss));
        il.add(new VarInsnNode(Opcodes.ALOAD, 13));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(lMiss);
        il.add(new FrameNode(Opcodes.F_FULL, 13, new Object[]{CG, Opcodes.INTEGER, Opcodes.INTEGER, HM, LHA, RS, "java/util/concurrent/ConcurrentMap", ARA, Opcodes.TOP, Opcodes.INTEGER, CHM, Opcodes.TOP, "java/lang/Long"}, 0, new Object[]{}));
        LabelNode lCompute = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHM, "size", "()I", false));
        il.add(new IntInsnNode(Opcodes.SIPUSH, 2048));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPLT, lCompute));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHM, "clear", "()V", false));

        il.add(lCompute);
        il.add(new FrameNode(Opcodes.F_FULL, 13, new Object[]{CG, Opcodes.INTEGER, Opcodes.INTEGER, HM, LHA, RS, "java/util/concurrent/ConcurrentMap", ARA, Opcodes.TOP, Opcodes.INTEGER, CHM, Opcodes.TOP, "java/lang/Long"}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CG, "getFirstFreeHeight", "(IIL" + HM + ";L" + LHA + ";L" + RS + ";)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 14));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new VarInsnNode(Opcodes.ALOAD, 12));
        il.add(new VarInsnNode(Opcodes.ILOAD, 14));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CHM, "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new VarInsnNode(Opcodes.ILOAD, 14));
        il.add(new InsnNode(Opcodes.IRETURN));

        addMarker(cn, MARKER);
        return true;
    }
}
"""


def _dump_json(obj: Any) -> bytes:
    return (json.dumps(obj, indent=2) + "\n").encode("utf-8")


def _compute_mixin_compat_patches(zf: zipfile.ZipFile) -> dict[str, bytes]:
    repl: dict[str, bytes] = {}
    for name in sorted(zf.namelist()):
        if "mixin" in name.lower() and name.endswith(".json") and "/" not in name:
            raw = zf.read(name).decode("utf-8")
            obj = json.loads(raw)
            if isinstance(obj, dict) and obj.get("compatibilityLevel") and obj["compatibilityLevel"] != "JAVA_25":
                obj["compatibilityLevel"] = "JAVA_25"
                repl[name] = _dump_json(obj)
    return repl


def _compute_worldgen_data_patches(zf: zipfile.ZipFile) -> tuple[dict[str, bytes], dict[str, bytes]]:
    repl: dict[str, bytes] = {}
    adds: dict[str, bytes] = {}
    names = set(zf.namelist())

    # 1. Mixin compatibilityLevel -> JAVA_25
    repl.update(_compute_mixin_compat_patches(zf))

    # 2. Exact template_pool path typo renames
    for entry, mapping in WG_POOL_LOC_RENAMES.items():
        if entry not in names:
            continue
        obj = json.loads(zf.read(entry).decode("utf-8"))
        changed = False
        for item in obj.get("elements", []):
            el = item.get("element")
            if isinstance(el, dict) and el.get("location") in mapping:
                el["location"] = mapping[el["location"]]
                changed = True
        if changed:
            repl[entry] = _dump_json(obj)

    # 3. Prune verified non-existent philipsruins .nbt refs
    for entry, bad_locs in WG_POOL_PRUNE_LOCS.items():
        if entry not in names:
            continue
        obj = json.loads(zf.read(entry).decode("utf-8"))
        orig = obj.get("elements", [])
        kept = [
            it for it in orig
            if not (isinstance(it.get("element"), dict) and it["element"].get("location") in bad_locs)
        ]
        if len(kept) != len(orig):
            obj["elements"] = kept
            repl[entry] = _dump_json(obj)

    # 4. Monobank empty pool element fix
    for entry in WG_MONOBANK_POOLS:
        if entry not in names:
            continue
        obj = json.loads(zf.read(entry).decode("utf-8"))
        changed = False
        for item in obj.get("elements", []):
            el = item.get("element")
            if isinstance(el, dict) and el.get("location") == "monobank:village/monobank/empty":
                item["element"] = {"element_type": "minecraft:empty_pool_element"}
                changed = True
        if changed:
            repl[entry] = _dump_json(obj)

    # 5. Registered bloxysstructures fence gates in minecraft:fence_gates block tag
    if WG_FENCE_GATES_TAG in names:
        obj = json.loads(zf.read(WG_FENCE_GATES_TAG).decode("utf-8"))
        vals = list(obj.get("values", []))
        changed = False
        for fg in WG_FENCE_GATE_IDS:
            if fg not in vals:
                vals.append(fg)
                changed = True
        if changed:
            obj["values"] = vals
            repl[WG_FENCE_GATES_TAG] = _dump_json(obj)
    else:
        adds[WG_FENCE_GATES_TAG] = _dump_json({"replace": False, "values": WG_FENCE_GATE_IDS})

    return repl, adds


def _migrate_entity_nbt(entity: dict[str, Any]) -> bool:
    changed = False
    equipment: dict[str, Any] = dict(entity.get("equipment", {})) if isinstance(entity.get("equipment"), dict) else {}
    drop_chances: dict[str, float] = dict(entity.get("drop_chances", {})) if isinstance(entity.get("drop_chances"), dict) else {}

    if "ArmorItems" in entity:
        armor = entity.pop("ArmorItems")
        if isinstance(armor, list):
            for idx, slot in enumerate(ARMOR_SLOT_NAMES):
                if idx < len(armor) and isinstance(armor[idx], dict) and armor[idx].get("id"):
                    equipment[slot] = armor[idx]
        changed = True

    if "HandItems" in entity:
        hands = entity.pop("HandItems")
        if isinstance(hands, list):
            for idx, slot in enumerate(HAND_SLOT_NAMES):
                if idx < len(hands) and isinstance(hands[idx], dict) and hands[idx].get("id"):
                    equipment[slot] = hands[idx]
        changed = True

    if "ArmorDropChances" in entity:
        chances = entity.pop("ArmorDropChances")
        if isinstance(chances, list):
            for idx, slot in enumerate(ARMOR_SLOT_NAMES):
                if idx < len(chances) and slot in equipment:
                    drop_chances[slot] = float(chances[idx])
        changed = True

    if "HandDropChances" in entity:
        chances = entity.pop("HandDropChances")
        if isinstance(chances, list):
            for idx, slot in enumerate(HAND_SLOT_NAMES):
                if idx < len(chances) and slot in equipment:
                    drop_chances[slot] = float(chances[idx])
        changed = True

    if equipment and changed:
        entity["equipment"] = equipment
    if drop_chances and changed:
        entity["drop_chances"] = drop_chances

    attrs = entity.get("attributes")
    if isinstance(attrs, list):
        for attr in attrs:
            if isinstance(attr, dict) and isinstance(attr.get("id"), str) and attr["id"].startswith("minecraft:generic."):
                attr["id"] = "minecraft:" + attr["id"][len("minecraft:generic."):]
                changed = True

    return changed


def _compute_moogs_data_patches(zf: zipfile.ZipFile) -> dict[str, bytes]:
    repl: dict[str, bytes] = {}
    names = set(zf.namelist())
    for entry in MNS_TRIAL_SPAWNERS:
        if entry not in names:
            continue
        obj = json.loads(zf.read(entry).decode("utf-8"))
        changed = False
        for sp in obj.get("spawn_potentials", []):
            ent = sp.get("data", {}).get("entity")
            if isinstance(ent, dict) and _migrate_entity_nbt(ent):
                changed = True
        if changed:
            repl[entry] = _dump_json(obj)
    return repl


def rewrite_jar_with_additions(jar_path: Path, replacements: dict[str, bytes], additions: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".s50_tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            seen: set[str] = set()
            with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for info in zin.infolist():
                    fn = info.filename
                    if is_signature_entry(fn):
                        continue
                    if fn in seen:
                        raise ValueError(f"Duplicate entry in {jar_path.name}: {fn}")
                    seen.add(fn)
                    data = replacements.get(fn)
                    if data is None:
                        data = zin.read(fn)
                    # Enforce ZIP_STORED on META-INF/jarjar/*.jar and dirs
                    fn_low = fn.lower()
                    if info.is_dir() or (fn_low.startswith("meta-inf/jarjar/") and fn_low.endswith(".jar")):
                        zi = zipfile.ZipInfo(fn, date_time=info.date_time)
                        zi.compress_type = zipfile.ZIP_STORED
                        zi.external_attr = info.external_attr
                        zi.create_system = info.create_system
                        zi.comment = info.comment
                        write_zip_entry(zout, zi, data)
                    else:
                        write_zip_entry(zout, info, data)

                for fn in sorted(additions):
                    if fn in seen:
                        continue
                    seen.add(fn)
                    zi = zipfile.ZipInfo(fn, date_time=(2026, 1, 1, 0, 0, 0))
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(zi, additions[fn], compress_type=zipfile.ZIP_DEFLATED)

        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def compile_asm_helper(tmp_dir: Path, asm_cp: str) -> tuple[str, str]:
    javac, java = find_java_tools()
    src = tmp_dir / "PatchS50Jar12.java"
    src.write_text(JAVA_SRC, encoding="utf-8")
    res = subprocess.run([javac, "-cp", asm_cp, str(src)], capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stdout}\n{res.stderr}")
    return java, f"{tmp_dir}{os.pathsep}{asm_cp}"


def resolve_targets(paths: list[Path]) -> list[Path]:
    found: list[Path] = []
    seen: set[Path] = set()
    wanted = (WORLDGEN_JAR, YUNGS_JAR, MOOGS_JAR)
    for raw in paths:
        if raw.is_dir():
            for name in wanted:
                cand = raw / name
                if cand.is_file() and cand.resolve() not in seen:
                    seen.add(cand.resolve())
                    found.append(cand)
        elif raw.is_file():
            if raw.name in wanted and raw.resolve() not in seen:
                seen.add(raw.resolve())
                found.append(raw)
        else:
            raise FileNotFoundError(f"Target path not found: {raw}")
    return found


def process_jar(jar_path: Path, apply_mode: bool, java_exe: str, classpath: str, tmp_dir: Path) -> tuple[int, int]:
    name = jar_path.name
    class_spec = JAR_CLASS_SPEC[name]
    sub = tmp_dir / name.replace(".jar", "")
    sub.mkdir(parents=True, exist_ok=True)

    replacements: dict[str, bytes] = {}
    additions: dict[str, bytes] = {}

    with zipfile.ZipFile(jar_path, "r") as zf:
        # 1. Data / Mixin JSON patches
        if name == WORLDGEN_JAR:
            r, a = _compute_worldgen_data_patches(zf)
            replacements.update(r)
            additions.update(a)
        elif name == YUNGS_JAR:
            replacements.update(_compute_mixin_compat_patches(zf))
        elif name == MOOGS_JAR:
            replacements.update(_compute_moogs_data_patches(zf))

        # 2. Extract target classes for ASM helper
        cmd = [java_exe, "-Xverify:all", "-cp", classpath, "PatchS50Jar12", "apply" if apply_mode else "check"]
        out_map: list[tuple[str, Path]] = []
        for idx, (key, entry) in enumerate(class_spec):
            in_file = sub / f"in_{idx}_{key}.class"
            out_file = sub / f"out_{idx}_{key}.class"
            in_file.write_bytes(zf.read(entry))
            cmd.extend([key, str(in_file), str(out_file)])
            out_map.append((entry, out_file))

    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"ASM patcher failed on {name}:\n{res.stdout}\n{res.stderr}")

    asm_pending = 0
    asm_already = 0
    for line in res.stdout.splitlines():
        if line.startswith("RESULT "):
            for tok in line.split()[1:]:
                k, v = tok.split("=", 1)
                if k == "pending":
                    asm_pending = int(v)
                elif k == "already":
                    asm_already = int(v)

    data_pending = len(replacements) + len(additions)
    total_pending = asm_pending + data_pending

    if apply_mode and total_pending > 0:
        for entry, out_file in out_map:
            if out_file.exists():
                replacements[entry] = out_file.read_bytes()
        before = sha256_file(jar_path)
        rewrite_jar_with_additions(jar_path, replacements, additions)
        after = sha256_file(jar_path)
        print(
            f"[APPLIED] {name}: asm={asm_pending} data={data_pending} "
            f"({before[:12]} -> {after[:12]})"
        )
    elif not apply_mode:
        state = "ALREADY_PATCHED" if total_pending == 0 else "NEEDS_PATCH"
        print(f"[CHECK] {name}: {state} (asm_pending={asm_pending}, data_pending={data_pending}, asm_already={asm_already})")
    else:
        print(f"[NOOP] {name}: already patched (asm_already={asm_already})")

    return total_pending, asm_already


def main() -> int:
    parser = argparse.ArgumentParser(description="OalgoCraft MC 26.4 / Java 25 JAR-12 Worldgen & Structures patcher.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Read-only check; exit 0 iff already patched.")
    mode.add_argument("--apply", action="store_true", help="Apply patches atomically and idempotently.")
    parser.add_argument("targets", nargs="+", type=Path, help="Mods directory or one or more JAR-12 suite JARs.")
    parser.add_argument("--asm-cp", default=None, help="Optional explicit OW2 ASM 9.x classpath.")
    args = parser.parse_args()

    jars = resolve_targets(args.targets)
    if not jars:
        print("ERROR: No JAR-12 suite JARs found in targets.", file=sys.stderr)
        return 2

    asm_cp = args.asm_cp or find_asm_classpath()
    with tempfile.TemporaryDirectory(prefix="s50_jar12_") as td:
        tmp_dir = Path(td)
        java_exe, classpath = compile_asm_helper(tmp_dir, asm_cp)
        total_pending = 0
        total_already = 0
        for jar in jars:
            p, a = process_jar(jar, args.apply, java_exe, classpath, tmp_dir)
            total_pending += p
            total_already += a

    print(f"SUMMARY jars={len(jars)} pending={total_pending} asm_already={total_already}")
    if args.check:
        return 0 if total_pending == 0 else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
