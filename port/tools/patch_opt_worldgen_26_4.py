#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x + asset/datapack optimizer for Worldgen-Suite-26.4.jar.

Implements opt-jar-c-1 Phase B fixes (MC 26.4 / Java 25):
  1. Tectonic `SerializableChunkDataMixin.tectonic$parse`:
     - Replaces unconditional `(ServerLevel) LevelHeightAccessor` checkcast with
       `instanceof ServerLevel` early return (fixes ClassCastException risk).
     - Fixes `sections` loop checking `instanceof IntTag` (section entries are
       `CompoundTag` with numeric `"Y"`, so bounds previously hardcoded to -4..20).
     - Removes redundant second `BLENDING_KEY != BLENDING_VERSION` check.
  2. Tectonic `IOWorkerMixin.tectonic$needsBlending`:
     - Gates early `true` blending flag to `Level.OVERWORLD` via
       `((IOWorker)(Object)this).storageInfo().dimension()` (matches
       `SerializableChunkDataMixin.tectonic$parse`, stops false positives across
       non-Overworld dimensions).
  3. bloxysstructures `QuantumGuardianOnEntityTickUpdateProcedure.execute`:
     - Queries `Player.class` directly instead of `Entity.class` + dead
       `.stream().sorted(distanceToSqr).toList()`, builds `AABB` directly without
       `Vec3`, and reads `DATA_runicactive` once instead of 3x per tick.
  4. bloxysstructures `OnEntitySpawnDoStuffProcedure`:
     - Replaces unsynchronized static `HashSet<UUID> ARRIVING` in `<clinit>` with
       `ConcurrentHashMap.newKeySet()` and bounds growth at 1024 entries in
       `onTravelToDimension` to eliminate thread corruption and UUID leaks.
  5. tlc `FoundationProcessor.processBlock`:
     - Hoists the 7-element `BlockState[]` into lazy volatile static `oalgo$STATES`.
     - Guards pillar descent with `LevelReader.hasChunk(cx, cz)` and hoists
       `ChunkAccess` lookup out of the downward `while` loop (~100x fewer lookups).
  6. integrated_api `BeardifierMixin` & `EnhancedBeardifierHelper`:
     - Uses `ObjectIterators.EMPTY_ITERATOR` instead of `new ObjectArrayList(0).iterator()`.
     - Adds empty-iterator fast-path in `intapi_calculateDensity`.
     - Moves `new ObjectArrayList(10)` x2 in `forStructuresInChunk` after
       `startsForStructure(...)` and returns `original` immediately when empty.
  7. structure_layout_optimizer `StructureTemplateOptimizer` & `JigsawPlacementPlacerMixin`:
     - Replaces `computeIfAbsent(cls, capturingLambda)` with `get(cls)` fast-path
       (zero lambda allocation on cache hits) and pre-sizes `ArrayList` up to 4096.
     - Replaces `LinkedHashSet.removeFirst()` loop with `new ArrayList<>(set)`.
  8. lithostitched `StructureAttributeHandler.oalgo$xhbhTickImpl`:
     - Defers `registryAccess().createSerializationContext(NbtOps.INSTANCE)` until
       a player transitions into a `DelegatingStructure` with non-empty attributes.
     - Clears stale client attributes when moving from a `DelegatingStructure`
       directly into a non-`DelegatingStructure` (vanilla structure).
  9. Zero-logic dead plural datapack cleanup (506 files, ~1.56 MB comp / 3.05 MB raw):
     - Removes `data/seafaring/structures/`, `data/explorify/structures/`
       (0 unique files vs singular `structure/`), `data/seafaring/loot_tables/`,
       `data/explorify/loot_tables/`, `data/bloxysstructures/tags/items/`,
       `data/bloxysstructures/tags/entity_types/`.
     - Preserves `data/minecraft/tags/blocks/` and
       `data/minecraft/tags/biome/worldgen/structure/` untouched (required by
       `patch_swarm_v25_slice26_worldgen_26_4.py`).
 10. Unreferenced exact-duplicate root PNG removal (5 files, 1.26 MB):
     - Verified byte-identical to retained `logoFile` twins in
       `META-INF/neoforge.mods.toml`.
 11. `assets/bloxysstructures/textures/screens/purplepoisonoverlay.png`:
     - Downscales smooth Gaussian purple vignette `1920x1080` -> `960x540`
       (LANCZOS, lossless PNG compress level 9; -6.22 MB decoded GPU VRAM).

Uses OW2 ASM 9.x `ClassReader.EXPAND_FRAMES` + `ClassWriter(COMPUTE_MAXS)` ONLY
(never `COMPUTE_FRAMES`), explicit `F_NEW` FrameNodes, verified by
`CheckClassAdapter` + `BasicVerifier` under `java -Xverify:all`.

Usage:
  py -3.14 port/tools/patch_opt_worldgen_26_4.py --mods <dir> --check
  py -3.14 port/tools/patch_opt_worldgen_26_4.py --mods <dir> --apply
  py -3.14 port/tools/patch_opt_worldgen_26_4.py --jar <Worldgen-Suite-26.4.jar> --self-test
"""

from __future__ import annotations

import argparse
import io
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import (
    atomic_replace,
    find_asm_jars,
    find_java_tool,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
)

TARGET_JAR_NAME = "Worldgen-Suite-26.4.jar"
FIXED_DATE = (2026, 4, 1, 0, 0, 0)

ASM_TARGETS = (
    ("tectonic_scd", "dev/worldgen/tectonic/mixin/SerializableChunkDataMixin.class"),
    ("tectonic_io", "dev/worldgen/tectonic/mixin/IOWorkerMixin.class"),
    ("bloxys_qg", "net/mcreator/bloxysstructures/procedures/QuantumGuardianOnEntityTickUpdateProcedure.class"),
    ("bloxys_spawn", "net/mcreator/bloxysstructures/procedures/OnEntitySpawnDoStuffProcedure.class"),
    ("tlc_found", "com/teamremastered/tlc/processors/FoundationProcessor.class"),
    ("ia_beard_mixin", "com/craisinlord/integrated_api/mixins/structures/BeardifierMixin.class"),
    ("ia_beard_helper", "com/craisinlord/integrated_api/world/terrainadaptation/beardifier/EnhancedBeardifierHelper.class"),
    ("slo_opt", "telepathicgrunt/structure_layout_optimizer/utils/StructureTemplateOptimizer.class"),
    ("slo_placer", "telepathicgrunt/structure_layout_optimizer/mixins/JigsawPlacementPlacerMixin.class"),
    ("litho_attr", "dev/worldgen/lithostitched/impl/worldgen/structure/StructureAttributeHandler.class"),
)

DEAD_PLURAL_PREFIXES = (
    "data/seafaring/structures/",
    "data/explorify/structures/",
    "data/seafaring/loot_tables/",
    "data/explorify/loot_tables/",
    "data/bloxysstructures/tags/items/",
    "data/bloxysstructures/tags/entity_types/",
)

# Pairs: (unreferenced duplicate to remove, retained twin referenced by neoforge.mods.toml)
DUP_ROOT_PNGS = (
    ("lukis-crazy-chambers_pack.png", "pack_mr_lukis_crazychambers.png"),
    ("lukis-grand-capitals_pack.png", "pack_mr_lukis_grandcapitals.png"),
    ("lukis-woodland-mansions_pack.png", "pack_mr_lukis_woodlandmansions.png"),
    ("pack_mr_trek.png", "trek_pack.png"),
    ("lukis-strongholds_pack.png", "pack_mr_lukis_strongholds.png"),
)

OVERLAY_PNG_ENTRY = "assets/bloxysstructures/textures/screens/purplepoisonoverlay.png"
OVERLAY_TARGET_SIZE = (960, 540)

PROTECTED_TAG_PREFIXES = (
    "data/minecraft/tags/blocks/",
    "data/minecraft/tags/biome/worldgen/structure/",
)

JAVA_PATCHER_SRC = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public final class PatchOptWorldgen {
    static int pending = 0;
    static int already = 0;

    static void verify(byte[] out) {
        ClassNode vcn = new ClassNode();
        new ClassReader(out).accept(new CheckClassAdapter(vcn, false), ClassReader.EXPAND_FRAMES);
        for (MethodNode m : vcn.methods) {
            if ((m.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0 || m.instructions.size() == 0) {
                continue;
            }
            try {
                new Analyzer<>(new BasicVerifier()).analyze(vcn.name, m);
            } catch (AnalyzerException ex) {
                throw new IllegalStateException(
                    "BasicVerifier failed for " + vcn.name + "." + m.name + m.desc + ": " + ex.getMessage(), ex);
            }
        }
    }

    static MethodNode reqMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) return m;
        }
        throw new IllegalStateException("PRECONDITION_MISMATCH: missing " + cn.name + "." + name + desc);
    }

    static FieldNode findField(ClassNode cn, String name) {
        for (FieldNode f : cn.fields) {
            if (name.equals(f.name)) return f;
        }
        return null;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) return m;
        }
        return null;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && n.getOpcode() < 0) n = n.getNext();
        return n;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        if (n == null) return null;
        n = n.getPrevious();
        while (n != null && n.getOpcode() < 0) n = n.getPrevious();
        return n;
    }

    static boolean hasCall(MethodNode m, String owner, String name, String desc) {
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && owner.equals(mi.owner) && name.equals(mi.name)
                    && (desc == null || desc.equals(mi.desc))) {
                return true;
            }
        }
        return false;
    }

    static boolean hasFieldRef(MethodNode m, String owner, String name) {
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && owner.equals(fi.owner) && name.equals(fi.name)) {
                return true;
            }
        }
        return false;
    }

    @FunctionalInterface
    interface ClassPatch {
        // Returns true if patch is needed/applied, false if already patched.
        boolean apply(ClassNode cn);
    }

    static void runOne(Path work, String key, boolean checkOnly, ClassPatch fn) throws Exception {
        byte[] raw = Files.readAllBytes(work.resolve("in_" + key + ".class"));
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);
        boolean needed = fn.apply(cn);
        if (!needed) {
            already++;
            return;
        }
        pending++;
        if (checkOnly) return;
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verify(out);
        Files.write(work.resolve("out_" + key + ".class"), out);
    }

    // -------------------------------------------------------------------------
    // 1. Tectonic SerializableChunkDataMixin.tectonic$parse
    // -------------------------------------------------------------------------
    static boolean patchTectonicScd(ClassNode cn) {
        MethodNode m = reqMethod(cn, "tectonic$parse",
            "(Lnet/minecraft/world/level/LevelHeightAccessor;Lnet/minecraft/world/level/chunk/PalettedContainerFactory;Lnet/minecraft/nbt/CompoundTag;Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable;)V");

        AbstractInsnNode first = nextReal(m.instructions.getFirst());
        boolean hasInstanceofSl = first instanceof VarInsnNode v0 && v0.getOpcode() == Opcodes.ALOAD && v0.var == 0
            && nextReal(first.getNext()) instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.INSTANCEOF
            && "net/minecraft/server/level/ServerLevel".equals(ti.desc);

        boolean hasIntTag = false;
        int blendingChecks = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && "net/minecraft/nbt/IntTag".equals(ti.desc)) {
                hasIntTag = true;
            }
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                    && "dev/worldgen/tectonic/Tectonic".equals(fi.owner)
                    && "BLENDING_KEY".equals(fi.name)) {
                blendingChecks++;
            }
        }
        if (hasInstanceofSl && !hasIntTag && blendingChecks <= 1) {
            return false;
        }

        // (a) Guard unconditional checkcast ServerLevel at HEAD
        if (!hasInstanceofSl) {
            if (!(first instanceof VarInsnNode v0 && v0.getOpcode() == Opcodes.ALOAD && v0.var == 0
                    && nextReal(first.getNext()) instanceof TypeInsnNode tc
                    && tc.getOpcode() == Opcodes.CHECKCAST
                    && "net/minecraft/server/level/ServerLevel".equals(tc.desc))) {
                throw new IllegalStateException("PRECONDITION_MISMATCH: unexpected HEAD in " + cn.name + ".tectonic$parse");
            }
            LabelNode lIsSl = new LabelNode();
            InsnList guard = new InsnList();
            guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
            guard.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/server/level/ServerLevel"));
            guard.add(new JumpInsnNode(Opcodes.IFNE, lIsSl));
            guard.add(new InsnNode(Opcodes.RETURN));
            guard.add(lIsSl);
            guard.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{
                "net/minecraft/world/level/LevelHeightAccessor",
                "net/minecraft/world/level/chunk/PalettedContainerFactory",
                "net/minecraft/nbt/CompoundTag",
                "org/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable"
            }, 0, new Object[0]));
            m.instructions.insertBefore(first, guard);
        }

        // (b) Fix sections instanceof IntTag -> instanceof CompoundTag + getIntOr("Y", 0)
        if (hasIntTag) {
            int replaced = 0;
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; ) {
                AbstractInsnNode next = n.getNext();
                if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.INSTANCEOF
                        && "net/minecraft/nbt/IntTag".equals(ti.desc)) {
                    ti.desc = "net/minecraft/nbt/CompoundTag";
                    replaced++;
                } else if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST
                        && "net/minecraft/nbt/IntTag".equals(ti.desc)) {
                    ti.desc = "net/minecraft/nbt/CompoundTag";
                    // Replace trailing ASTORE 10; ALOAD 10; INVOKEVIRTUAL IntTag.intValue()I
                    AbstractInsnNode a1 = nextReal(ti.getNext());
                    AbstractInsnNode a2 = a1 == null ? null : nextReal(a1.getNext());
                    AbstractInsnNode a3 = a2 == null ? null : nextReal(a2.getNext());
                    if (!(a1 instanceof VarInsnNode s10 && s10.getOpcode() == Opcodes.ASTORE && s10.var == 10
                            && a2 instanceof VarInsnNode l10 && l10.getOpcode() == Opcodes.ALOAD && l10.var == 10
                            && a3 instanceof MethodInsnNode mi && "net/minecraft/nbt/IntTag".equals(mi.owner)
                            && "intValue".equals(mi.name) && "()I".equals(mi.desc))) {
                        throw new IllegalStateException("PRECONDITION_MISMATCH: unexpected IntTag.intValue sequence");
                    }
                    InsnList repl = new InsnList();
                    repl.add(new LdcInsnNode("Y"));
                    repl.add(new InsnNode(Opcodes.ICONST_0));
                    repl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/nbt/CompoundTag",
                        "getIntOr", "(Ljava/lang/String;I)I", false));
                    m.instructions.insertBefore(a1, repl);
                    m.instructions.remove(a1);
                    m.instructions.remove(a2);
                    next = a3.getNext();
                    m.instructions.remove(a3);
                    replaced++;
                }
                n = next;
            }
            if (replaced != 2) {
                throw new IllegalStateException("PRECONDITION_MISMATCH: expected 2 IntTag fixes, got " + replaced);
            }
        }

        // (c) Remove redundant second BLENDING_KEY != BLENDING_VERSION check
        int seen = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                    && "dev/worldgen/tectonic/Tectonic".equals(fi.owner)
                    && "BLENDING_KEY".equals(fi.name)) {
                seen++;
                if (seen == 2) {
                    AbstractInsnNode p = prevReal(fi);
                    AbstractInsnNode n1 = nextReal(fi.getNext()); // ICONST_0
                    AbstractInsnNode n2 = nextReal(n1.getNext()); // getIntOr
                    AbstractInsnNode n3 = nextReal(n2.getNext()); // GETSTATIC BLENDING_VERSION
                    AbstractInsnNode n4 = nextReal(n3.getNext()); // IF_ICMPEQ
                    if (!(p instanceof VarInsnNode va && va.getOpcode() == Opcodes.ALOAD && va.var == 2
                            && n1.getOpcode() == Opcodes.ICONST_0
                            && n2 instanceof MethodInsnNode mg && "getIntOr".equals(mg.name)
                            && n3 instanceof FieldInsnNode fv && "BLENDING_VERSION".equals(fv.name)
                            && n4 instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IF_ICMPEQ)) {
                        throw new IllegalStateException("PRECONDITION_MISMATCH: unexpected 2nd BLENDING_KEY check");
                    }
                    // Replace with unconditional jump? No: we already returned if == BLENDING_VERSION, so remove all 6.
                    m.instructions.remove(p);
                    m.instructions.remove(fi);
                    m.instructions.remove(n1);
                    m.instructions.remove(n2);
                    m.instructions.remove(n3);
                    m.instructions.remove(n4);
                    break;
                }
            }
        }
        return true;
    }

    // -------------------------------------------------------------------------
    // 2. Tectonic IOWorkerMixin.tectonic$needsBlending: Overworld-only guard
    // -------------------------------------------------------------------------
    static boolean patchTectonicIo(ClassNode cn) {
        MethodNode m = reqMethod(cn, "tectonic$needsBlending",
            "(Lnet/minecraft/nbt/CompoundTag;Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable;)V");
        if (hasCall(m, "net/minecraft/world/level/chunk/storage/IOWorker", "storageInfo",
                "()Lnet/minecraft/world/level/chunk/storage/RegionStorageInfo;")) {
            return false;
        }
        LabelNode lCont = new LabelNode();
        LabelNode lNull = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/level/chunk/storage/IOWorker"));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/chunk/storage/IOWorker",
            "storageInfo", "()Lnet/minecraft/world/level/chunk/storage/RegionStorageInfo;", false));
        guard.add(new InsnNode(Opcodes.DUP));
        guard.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/chunk/storage/RegionStorageInfo",
            "dimension", "()Lnet/minecraft/resources/ResourceKey;", false));
        guard.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/level/Level",
            "OVERWORLD", "Lnet/minecraft/resources/ResourceKey;"));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object",
            "equals", "(Ljava/lang/Object;)Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFNE, lCont));
        guard.add(new InsnNode(Opcodes.RETURN));
        guard.add(lNull);
        guard.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{
            cn.name,
            "net/minecraft/nbt/CompoundTag",
            "org/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable"
        }, 1, new Object[]{"net/minecraft/world/level/chunk/storage/RegionStorageInfo"}));
        guard.add(new InsnNode(Opcodes.POP));
        guard.add(new InsnNode(Opcodes.RETURN));
        guard.add(lCont);
        guard.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{
            cn.name,
            "net/minecraft/nbt/CompoundTag",
            "org/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable"
        }, 0, new Object[0]));
        m.instructions.insert(guard);
        return true;
    }

    // -------------------------------------------------------------------------
    // 3. bloxysstructures QuantumGuardianOnEntityTickUpdateProcedure
    // -------------------------------------------------------------------------
    static boolean patchQuantumGuardian(ClassNode cn) {
        MethodNode m = reqMethod(cn, "execute",
            "(Lnet/minecraft/world/level/LevelAccessor;DDDLnet/minecraft/world/entity/Entity;)V");
        boolean alreadyPatched = false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc && ldc.cst instanceof Type t
                    && "Lnet/minecraft/world/entity/player/Player;".equals(t.getDescriptor())) {
                alreadyPatched = true;
                break;
            }
        }
        if (alreadyPatched) return false;

        // Precondition: verify class uses Entity.class + stream().sorted().toList()
        if (!hasCall(m, "java/util/stream/Stream", "sorted", "(Ljava/util/Comparator;)Ljava/util/stream/Stream;")) {
            throw new IllegalStateException("PRECONDITION_MISMATCH: missing Stream.sorted in " + cn.name + ".execute");
        }

        // Params: 0=level, 1..2=x, 3..4=y, 5..6=z, 7=entity
        // Locals: 8=qg (QuantumGuardianEntity), 9=runic (int), 10=it (Iterator), 11=player (Player)
        m.instructions.clear();
        m.tryCatchBlocks.clear();
        m.localVariables = null;
        InsnList il = m.instructions;

        LabelNode lNotNull = new LabelNode();
        LabelNode lAfterRead = new LabelNode();
        LabelNode lAfterPull = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lLoopNext = new LabelNode();
        LabelNode lAddEffect = new LabelNode();
        LabelNode lAfterReset = new LabelNode();
        LabelNode lDone = new LabelNode();

        // if (entity == null) return;
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lNotNull));
        il.add(new InsnNode(Opcodes.RETURN));

        // Note: FrameNode counts double/long as 1 entry in ASM F_NEW!
        il.add(lNotNull);
        il.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{
            "net/minecraft/world/level/LevelAccessor",
            Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE,
            "net/minecraft/world/entity/Entity"
        }, 0, new Object[0]));

        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 9));

        // if (entity instanceof QuantumGuardianEntity) { qg = (QuantumGuardianEntity) entity; runic = qg.getEntityData().get(DATA_runicactive).intValue(); }
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/mcreator/bloxysstructures/entity/QuantumGuardianEntity"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lAfterRead));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/mcreator/bloxysstructures/entity/QuantumGuardianEntity"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/mcreator/bloxysstructures/entity/QuantumGuardianEntity",
            "getEntityData", "()Lnet/minecraft/network/syncher/SynchedEntityData;", false));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/mcreator/bloxysstructures/entity/QuantumGuardianEntity",
            "DATA_runicactive", "Lnet/minecraft/network/syncher/EntityDataAccessor;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/network/syncher/SynchedEntityData",
            "get", "(Lnet/minecraft/network/syncher/EntityDataAccessor;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Integer"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 9));

        // if (runic > 60) {
        il.add(lAfterRead);
        il.add(new FrameNode(Opcodes.F_NEW, 7, new Object[]{
            "net/minecraft/world/level/LevelAccessor",
            Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE,
            "net/minecraft/world/entity/Entity",
            "net/mcreator/bloxysstructures/entity/QuantumGuardianEntity",
            Opcodes.INTEGER
        }, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 60));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPLE, lAfterPull));

        // Iterator it = level.getEntitiesOfClass(Player.class, new AABB(x-2.5, y-2.5, z-2.5, x+2.5, y+2.5, z+2.5)).iterator();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new LdcInsnNode(Type.getType("Lnet/minecraft/world/entity/player/Player;")));
        il.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/world/phys/AABB"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.DLOAD, 1));
        il.add(new LdcInsnNode(2.5d));
        il.add(new InsnNode(Opcodes.DSUB));
        il.add(new VarInsnNode(Opcodes.DLOAD, 3));
        il.add(new LdcInsnNode(2.5d));
        il.add(new InsnNode(Opcodes.DSUB));
        il.add(new VarInsnNode(Opcodes.DLOAD, 5));
        il.add(new LdcInsnNode(2.5d));
        il.add(new InsnNode(Opcodes.DSUB));
        il.add(new VarInsnNode(Opcodes.DLOAD, 1));
        il.add(new LdcInsnNode(2.5d));
        il.add(new InsnNode(Opcodes.DADD));
        il.add(new VarInsnNode(Opcodes.DLOAD, 3));
        il.add(new LdcInsnNode(2.5d));
        il.add(new InsnNode(Opcodes.DADD));
        il.add(new VarInsnNode(Opcodes.DLOAD, 5));
        il.add(new LdcInsnNode(2.5d));
        il.add(new InsnNode(Opcodes.DADD));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/world/phys/AABB",
            "<init>", "(DDDDDD)V", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/level/LevelAccessor",
            "getEntitiesOfClass", "(Ljava/lang/Class;Lnet/minecraft/world/phys/AABB;)Ljava/util/List;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 10));

        il.add(lLoop);
        il.add(new FrameNode(Opcodes.F_NEW, 8, new Object[]{
            "net/minecraft/world/level/LevelAccessor",
            Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE,
            "net/minecraft/world/entity/Entity",
            "net/mcreator/bloxysstructures/entity/QuantumGuardianEntity",
            Opcodes.INTEGER,
            "java/util/Iterator"
        }, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lAfterPull));

        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/entity/player/Player"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 11));

        // p.setDeltaMovement(new Vec3((e.getX()-p.getX())*0.25, (e.getY()-p.getY())*0.5, (e.getZ()-p.getZ())*0.25));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/world/phys/Vec3"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Entity", "getX", "()D", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Entity", "getX", "()D", false));
        il.add(new InsnNode(Opcodes.DSUB));
        il.add(new LdcInsnNode(0.25d));
        il.add(new InsnNode(Opcodes.DMUL));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Entity", "getY", "()D", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Entity", "getY", "()D", false));
        il.add(new InsnNode(Opcodes.DSUB));
        il.add(new LdcInsnNode(0.5d));
        il.add(new InsnNode(Opcodes.DMUL));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Entity", "getZ", "()D", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Entity", "getZ", "()D", false));
        il.add(new InsnNode(Opcodes.DSUB));
        il.add(new LdcInsnNode(0.25d));
        il.add(new InsnNode(Opcodes.DMUL));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/world/phys/Vec3", "<init>", "(DDD)V", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Entity",
            "setDeltaMovement", "(Lnet/minecraft/world/phys/Vec3;)V", false));

        // if (!p.hasEffect(PURPLE_POISON) && !p.level().isClientSide()) p.addEffect(new MobEffectInstance(PURPLE_POISON, 100, 0, false, true));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/mcreator/bloxysstructures/init/BloxysstructuresModMobEffects",
            "PURPLE_POISON", "Lnet/neoforged/neoforge/registries/DeferredHolder;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/LivingEntity",
            "hasEffect", "(Lnet/minecraft/core/Holder;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lLoopNext));

        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/LivingEntity",
            "level", "()Lnet/minecraft/world/level/Level;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level",
            "isClientSide", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lLoopNext));

        il.add(lAddEffect);
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/world/effect/MobEffectInstance"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/mcreator/bloxysstructures/init/BloxysstructuresModMobEffects",
            "PURPLE_POISON", "Lnet/neoforged/neoforge/registries/DeferredHolder;"));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 100));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/world/effect/MobEffectInstance",
            "<init>", "(Lnet/minecraft/core/Holder;IIZZ)V", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/LivingEntity",
            "addEffect", "(Lnet/minecraft/world/effect/MobEffectInstance;)Z", false));
        il.add(new InsnNode(Opcodes.POP));

        il.add(lLoopNext);
        il.add(new FrameNode(Opcodes.F_NEW, 8, new Object[]{
            "net/minecraft/world/level/LevelAccessor",
            Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE,
            "net/minecraft/world/entity/Entity",
            "net/mcreator/bloxysstructures/entity/QuantumGuardianEntity",
            Opcodes.INTEGER,
            "java/util/Iterator"
        }, 0, new Object[0]));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        // if (runic == 140 && qg != null) { qg.getEntityData().set(DATA_runicactive, 0); runic = 0; }
        il.add(lAfterPull);
        il.add(new FrameNode(Opcodes.F_NEW, 7, new Object[]{
            "net/minecraft/world/level/LevelAccessor",
            Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE,
            "net/minecraft/world/entity/Entity",
            "net/mcreator/bloxysstructures/entity/QuantumGuardianEntity",
            Opcodes.INTEGER
        }, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new IntInsnNode(Opcodes.SIPUSH, 140));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lAfterReset));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lAfterReset));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/mcreator/bloxysstructures/entity/QuantumGuardianEntity",
            "getEntityData", "()Lnet/minecraft/network/syncher/SynchedEntityData;", false));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/mcreator/bloxysstructures/entity/QuantumGuardianEntity",
            "DATA_runicactive", "Lnet/minecraft/network/syncher/EntityDataAccessor;"));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/network/syncher/SynchedEntityData",
            "set", "(Lnet/minecraft/network/syncher/EntityDataAccessor;Ljava/lang/Object;)V", false));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 9));

        // if (qg != null && entity instanceof Mob && ((Mob) entity).getTarget() instanceof Player) qg.getEntityData().set(..., runic + 1);
        il.add(lAfterReset);
        il.add(new FrameNode(Opcodes.F_NEW, 7, new Object[]{
            "net/minecraft/world/level/LevelAccessor",
            Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE,
            "net/minecraft/world/entity/Entity",
            "net/mcreator/bloxysstructures/entity/QuantumGuardianEntity",
            Opcodes.INTEGER
        }, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/world/entity/Mob"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/entity/Mob"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Mob",
            "getTarget", "()Lnet/minecraft/world/entity/LivingEntity;", false));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/world/entity/player/Player"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/mcreator/bloxysstructures/entity/QuantumGuardianEntity",
            "getEntityData", "()Lnet/minecraft/network/syncher/SynchedEntityData;", false));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/mcreator/bloxysstructures/entity/QuantumGuardianEntity",
            "DATA_runicactive", "Lnet/minecraft/network/syncher/EntityDataAccessor;"));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/network/syncher/SynchedEntityData",
            "set", "(Lnet/minecraft/network/syncher/EntityDataAccessor;Ljava/lang/Object;)V", false));

        il.add(lDone);
        il.add(new FrameNode(Opcodes.F_NEW, 7, new Object[]{
            "net/minecraft/world/level/LevelAccessor",
            Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE,
            "net/minecraft/world/entity/Entity",
            "net/mcreator/bloxysstructures/entity/QuantumGuardianEntity",
            Opcodes.INTEGER
        }, 0, new Object[0]));
        il.add(new InsnNode(Opcodes.RETURN));
        return true;
    }

    // -------------------------------------------------------------------------
    // 4. bloxysstructures OnEntitySpawnDoStuffProcedure.ARRIVING
    // -------------------------------------------------------------------------
    static boolean patchBloxysSpawn(ClassNode cn) {
        MethodNode clinit = reqMethod(cn, "<clinit>", "()V");
        MethodNode onTravel = reqMethod(cn, "onTravelToDimension",
            "(Lnet/neoforged/neoforge/event/entity/EntityTravelToDimensionEvent;)V");
        boolean hasConc = hasCall(clinit, "java/util/concurrent/ConcurrentHashMap", "newKeySet",
            "()Ljava/util/concurrent/ConcurrentHashMap$KeySetView;");
        boolean hasCap = hasCall(onTravel, "java/util/Set", "clear", "()V");
        if (hasConc && hasCap) return false;

        if (!hasConc) {
            boolean replaced = false;
            for (AbstractInsnNode n = clinit.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW
                        && "java/util/HashSet".equals(ti.desc)) {
                    AbstractInsnNode n1 = nextReal(ti.getNext());
                    AbstractInsnNode n2 = n1 == null ? null : nextReal(n1.getNext());
                    if (!(n1 != null && n1.getOpcode() == Opcodes.DUP
                            && n2 instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESPECIAL
                            && "java/util/HashSet".equals(mi.owner) && "<init>".equals(mi.name) && "()V".equals(mi.desc))) {
                        throw new IllegalStateException("PRECONDITION_MISMATCH: unexpected HashSet init in " + cn.name + ".<clinit>");
                    }
                    clinit.instructions.insertBefore(ti, new MethodInsnNode(
                        Opcodes.INVOKESTATIC, "java/util/concurrent/ConcurrentHashMap",
                        "newKeySet", "()Ljava/util/concurrent/ConcurrentHashMap$KeySetView;", false));
                    clinit.instructions.remove(ti);
                    clinit.instructions.remove(n1);
                    clinit.instructions.remove(n2);
                    replaced = true;
                    break;
                }
            }
            if (!replaced) {
                throw new IllegalStateException("PRECONDITION_MISMATCH: HashSet not found in " + cn.name + ".<clinit>");
            }
        }

        if (!hasCap) {
            FieldInsnNode arrGet = null;
            for (AbstractInsnNode n = onTravel.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                        && cn.name.equals(fi.owner) && "ARRIVING".equals(fi.name)) {
                    arrGet = fi;
                    break;
                }
            }
            if (arrGet == null) {
                throw new IllegalStateException("PRECONDITION_MISMATCH: ARRIVING getstatic missing in onTravelToDimension");
            }
            LabelNode lOk = new LabelNode();
            InsnList cap = new InsnList();
            cap.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "ARRIVING", "Ljava/util/Set;"));
            cap.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "size", "()I", true));
            cap.add(new IntInsnNode(Opcodes.SIPUSH, 1024));
            cap.add(new JumpInsnNode(Opcodes.IF_ICMPLE, lOk));
            cap.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "ARRIVING", "Ljava/util/Set;"));
            cap.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "clear", "()V", true));
            cap.add(lOk);
            cap.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{
                "net/neoforged/neoforge/event/entity/EntityTravelToDimensionEvent",
                "net/minecraft/world/entity/Entity"
            }, 0, new Object[0]));
            onTravel.instructions.insertBefore(arrGet, cap);
        }
        return true;
    }

    // -------------------------------------------------------------------------
    // 5. tlc FoundationProcessor: hoist BlockState[7] + cache ChunkAccess + hasChunk
    // -------------------------------------------------------------------------
    static boolean patchTlcFoundation(ClassNode cn) {
        if (findField(cn, "oalgo$STATES") != null) return false;
        MethodNode m = reqMethod(cn, "processBlock",
            "(Lnet/minecraft/world/level/LevelReader;Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/levelgen/structure/templatesystem/StructureTemplate$StructureBlockInfo;Lnet/minecraft/world/level/levelgen/structure/templatesystem/StructurePlaceSettings;)Lnet/minecraft/world/level/levelgen/structure/templatesystem/StructureTemplate$StructureBlockInfo;");

        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE,
            "oalgo$STATES",
            "[Lnet/minecraft/world/level/block/state/BlockState;",
            null,
            null
        ));

        // Add private static BlockState[] oalgo$getStates()
        MethodNode getter = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$getStates",
            "()[Lnet/minecraft/world/level/block/state/BlockState;",
            null,
            null
        );
        InsnList gi = getter.instructions;
        LabelNode lRet = new LabelNode();
        gi.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "oalgo$STATES", "[Lnet/minecraft/world/level/block/state/BlockState;"));
        gi.add(new VarInsnNode(Opcodes.ASTORE, 0));
        gi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        gi.add(new JumpInsnNode(Opcodes.IFNONNULL, lRet));
        gi.add(new IntInsnNode(Opcodes.BIPUSH, 7));
        gi.add(new TypeInsnNode(Opcodes.ANEWARRAY, "net/minecraft/world/level/block/state/BlockState"));
        String[] blocks = {
            "STONE", "STONE_BRICKS", "CRACKED_STONE_BRICKS", "CRACKED_STONE_BRICKS",
            "MOSSY_STONE_BRICKS", "POLISHED_ANDESITE", "POLISHED_ANDESITE"
        };
        for (int i = 0; i < blocks.length; i++) {
            gi.add(new InsnNode(Opcodes.DUP));
            gi.add(new IntInsnNode(Opcodes.BIPUSH, i));
            gi.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/level/block/Blocks",
                blocks[i], "Lnet/minecraft/world/level/block/Block;"));
            gi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/Block",
                "defaultBlockState", "()Lnet/minecraft/world/level/block/state/BlockState;", false));
            gi.add(new InsnNode(Opcodes.AASTORE));
        }
        gi.add(new VarInsnNode(Opcodes.ASTORE, 0));
        gi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        gi.add(new FieldInsnNode(Opcodes.PUTSTATIC, cn.name, "oalgo$STATES", "[Lnet/minecraft/world/level/block/state/BlockState;"));
        gi.add(lRet);
        gi.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"[Lnet/minecraft/world/level/block/state/BlockState;"}, 0, new Object[0]));
        gi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        gi.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(getter);

        // Rewrite processBlock:
        // Params: 0=this, 1=level, 2=offset, 3=pos, 4=relPos, 5=info, 6=settings
        // Locals: 7=states (BlockState[]), 8=mpos (MutableBlockPos), 9=cx, 10=cz, 11=chunk (ChunkAccess), 12=bs (BlockState)
        m.instructions.clear();
        m.tryCatchBlocks.clear();
        m.localVariables = null;
        InsnList il = m.instructions;
        LabelNode lContWgr = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lPlace = new LabelNode();
        LabelNode lRetInfo = new LabelNode();

        // if (!info.state().is((Block) Blocks.CONCRETE.yellow())) return info;
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
            "net/minecraft/world/level/levelgen/structure/templatesystem/StructureTemplate$StructureBlockInfo",
            "state", "()Lnet/minecraft/world/level/block/state/BlockState;", false));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/level/block/Blocks",
            "CONCRETE", "Lnet/minecraft/world/level/block/ColorCollection;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/ColorCollection",
            "yellow", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/level/block/Block"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState",
            "is", "(Ljava/lang/Object;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRetInfo));

        // if (level instanceof WorldGenRegion && !((WorldGenRegion)level).getCenter().equals(ChunkPos.containing(info.pos()))) return info;
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/server/level/WorldGenRegion"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lContWgr));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/server/level/WorldGenRegion"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/WorldGenRegion",
            "getCenter", "()Lnet/minecraft/world/level/ChunkPos;", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
            "net/minecraft/world/level/levelgen/structure/templatesystem/StructureTemplate$StructureBlockInfo",
            "pos", "()Lnet/minecraft/core/BlockPos;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/level/ChunkPos",
            "containing", "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/ChunkPos;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/ChunkPos",
            "equals", "(Ljava/lang/Object;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRetInfo));

        il.add(lContWgr);
        il.add(new FrameNode(Opcodes.F_NEW, 7, new Object[]{
            cn.name,
            "net/minecraft/world/level/LevelReader",
            "net/minecraft/core/BlockPos",
            "net/minecraft/core/BlockPos",
            "net/minecraft/core/BlockPos",
            "net/minecraft/world/level/levelgen/structure/templatesystem/StructureTemplate$StructureBlockInfo",
            "net/minecraft/world/level/levelgen/structure/templatesystem/StructurePlaceSettings"
        }, 0, new Object[0]));

        // BlockState[] states = oalgo$getStates();
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$getStates",
            "()[Lnet/minecraft/world/level/block/state/BlockState;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));

        // info = new StructureBlockInfo(info.pos(), this.RandomBlocks(states), info.nbt());
        il.add(new TypeInsnNode(Opcodes.NEW,
            "net/minecraft/world/level/levelgen/structure/templatesystem/StructureTemplate$StructureBlockInfo"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
            "net/minecraft/world/level/levelgen/structure/templatesystem/StructureTemplate$StructureBlockInfo",
            "pos", "()Lnet/minecraft/core/BlockPos;", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "RandomBlocks",
            "([Lnet/minecraft/world/level/block/state/BlockState;)Lnet/minecraft/world/level/block/state/BlockState;", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
            "net/minecraft/world/level/levelgen/structure/templatesystem/StructureTemplate$StructureBlockInfo",
            "nbt", "()Lnet/minecraft/nbt/CompoundTag;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL,
            "net/minecraft/world/level/levelgen/structure/templatesystem/StructureTemplate$StructureBlockInfo",
            "<init>",
            "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/nbt/CompoundTag;)V",
            false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));

        // MutableBlockPos mpos = info.pos().mutable().move(Direction.DOWN);
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
            "net/minecraft/world/level/levelgen/structure/templatesystem/StructureTemplate$StructureBlockInfo",
            "pos", "()Lnet/minecraft/core/BlockPos;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos",
            "mutable", "()Lnet/minecraft/core/BlockPos$MutableBlockPos;", false));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/Direction",
            "DOWN", "Lnet/minecraft/core/Direction;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos$MutableBlockPos",
            "move", "(Lnet/minecraft/core/Direction;)Lnet/minecraft/core/BlockPos$MutableBlockPos;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));

        // int cx = mpos.getX() >> 4; int cz = mpos.getZ() >> 4;
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos$MutableBlockPos", "getX", "()I", false));
        il.add(new InsnNode(Opcodes.ICONST_4));
        il.add(new InsnNode(Opcodes.ISHR));
        il.add(new VarInsnNode(Opcodes.ISTORE, 9));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos$MutableBlockPos", "getZ", "()I", false));
        il.add(new InsnNode(Opcodes.ICONST_4));
        il.add(new InsnNode(Opcodes.ISHR));
        il.add(new VarInsnNode(Opcodes.ISTORE, 10));

        // if (!level.hasChunk(cx, cz)) return info;
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/level/LevelReader",
            "hasChunk", "(II)Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRetInfo));

        // ChunkAccess chunk = level.getChunk(cx, cz); if (chunk == null) return info;
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/level/LevelReader",
            "getChunk", "(II)Lnet/minecraft/world/level/chunk/ChunkAccess;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 11));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRetInfo));

        // while (mpos.getY() > level.getMinY() && mpos.getY() <= level.getMaxY())
        il.add(lLoop);
        il.add(new FrameNode(Opcodes.F_NEW, 12, new Object[]{
            cn.name,
            "net/minecraft/world/level/LevelReader",
            "net/minecraft/core/BlockPos",
            "net/minecraft/core/BlockPos",
            "net/minecraft/core/BlockPos",
            "net/minecraft/world/level/levelgen/structure/templatesystem/StructureTemplate$StructureBlockInfo",
            "net/minecraft/world/level/levelgen/structure/templatesystem/StructurePlaceSettings",
            "[Lnet/minecraft/world/level/block/state/BlockState;",
            "net/minecraft/core/BlockPos$MutableBlockPos",
            Opcodes.INTEGER,
            Opcodes.INTEGER,
            "net/minecraft/world/level/chunk/ChunkAccess"
        }, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos$MutableBlockPos", "getY", "()I", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/level/LevelReader", "getMinY", "()I", true));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPLE, lRetInfo));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos$MutableBlockPos", "getY", "()I", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/level/LevelReader", "getMaxY", "()I", true));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lRetInfo));

        // BlockState bs = chunk.getBlockState(mpos);
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/chunk/ChunkAccess",
            "getBlockState", "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState",
            "isAir", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lPlace));

        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/level/BlockGetter",
            "getFluidState", "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/material/FluidState;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/material/FluidState",
            "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lRetInfo));

        il.add(lPlace);
        il.add(new FrameNode(Opcodes.F_NEW, 12, new Object[]{
            cn.name,
            "net/minecraft/world/level/LevelReader",
            "net/minecraft/core/BlockPos",
            "net/minecraft/core/BlockPos",
            "net/minecraft/core/BlockPos",
            "net/minecraft/world/level/levelgen/structure/templatesystem/StructureTemplate$StructureBlockInfo",
            "net/minecraft/world/level/levelgen/structure/templatesystem/StructurePlaceSettings",
            "[Lnet/minecraft/world/level/block/state/BlockState;",
            "net/minecraft/core/BlockPos$MutableBlockPos",
            Opcodes.INTEGER,
            Opcodes.INTEGER,
            "net/minecraft/world/level/chunk/ChunkAccess"
        }, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "RandomBlocks",
            "([Lnet/minecraft/world/level/block/state/BlockState;)Lnet/minecraft/world/level/block/state/BlockState;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/chunk/ChunkAccess",
            "setBlockState", "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;)Lnet/minecraft/world/level/block/state/BlockState;", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/Direction",
            "DOWN", "Lnet/minecraft/core/Direction;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos$MutableBlockPos",
            "move", "(Lnet/minecraft/core/Direction;)Lnet/minecraft/core/BlockPos$MutableBlockPos;", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        il.add(lRetInfo);
        il.add(new FrameNode(Opcodes.F_NEW, 7, new Object[]{
            cn.name,
            "net/minecraft/world/level/LevelReader",
            "net/minecraft/core/BlockPos",
            "net/minecraft/core/BlockPos",
            "net/minecraft/core/BlockPos",
            "net/minecraft/world/level/levelgen/structure/templatesystem/StructureTemplate$StructureBlockInfo",
            "net/minecraft/world/level/levelgen/structure/templatesystem/StructurePlaceSettings"
        }, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new InsnNode(Opcodes.ARETURN));
        return true;
    }

    // -------------------------------------------------------------------------
    // 6a. integrated_api BeardifierMixin
    // -------------------------------------------------------------------------
    static boolean patchIaBeardMixin(ClassNode cn) {
        String emptyOwner = "it/unimi/dsi/fastutil/objects/ObjectIterators";
        String emptyName = "EMPTY_ITERATOR";
        String emptyDesc = "Lit/unimi/dsi/fastutil/objects/ObjectIterators$EmptyIterator;";
        boolean changed = false;

        for (String mname : new String[]{"<init>", "setEnhancedRigidIterator", "setEnhancedJunctionIterator"}) {
            MethodNode mn = findMethod(cn, mname, mname.equals("<init>") ? "()V" : "(Lit/unimi/dsi/fastutil/objects/ObjectListIterator;)V");
            if (mn == null) throw new IllegalStateException("PRECONDITION_MISMATCH: missing " + cn.name + "." + mname);
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
                AbstractInsnNode nxt = n.getNext();
                if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW
                        && "it/unimi/dsi/fastutil/objects/ObjectArrayList".equals(ti.desc)) {
                    AbstractInsnNode a1 = nextReal(ti.getNext()); // DUP
                    AbstractInsnNode a2 = a1 == null ? null : nextReal(a1.getNext()); // ICONST_0
                    AbstractInsnNode a3 = a2 == null ? null : nextReal(a2.getNext()); // <init>(I)V
                    AbstractInsnNode a4 = a3 == null ? null : nextReal(a3.getNext()); // iterator()
                    if (a1 != null && a1.getOpcode() == Opcodes.DUP
                            && a2 != null && a2.getOpcode() == Opcodes.ICONST_0
                            && a3 instanceof MethodInsnNode m3 && "<init>".equals(m3.name) && "(I)V".equals(m3.desc)
                            && a4 instanceof MethodInsnNode m4 && "iterator".equals(m4.name)) {
                        mn.instructions.insertBefore(ti, new FieldInsnNode(Opcodes.GETSTATIC, emptyOwner, emptyName, emptyDesc));
                        mn.instructions.remove(ti);
                        mn.instructions.remove(a1);
                        mn.instructions.remove(a2);
                        mn.instructions.remove(a3);
                        nxt = a4.getNext();
                        mn.instructions.remove(a4);
                        changed = true;
                    }
                }
                n = nxt;
            }
        }

        MethodNode calc = reqMethod(cn, "intapi_calculateDensity",
            "(Lnet/minecraft/world/level/levelgen/densityfunction/SamplerContext;IIILorg/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable;)V");
        if (!hasFieldRef(calc, emptyOwner, emptyName)) {
            LabelNode lCompute = new LabelNode();
            InsnList guard = new InsnList();
            guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
            guard.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "enhancedRigidIterator", "Lit/unimi/dsi/fastutil/objects/ObjectListIterator;"));
            guard.add(new FieldInsnNode(Opcodes.GETSTATIC, emptyOwner, emptyName, emptyDesc));
            guard.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lCompute));
            guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
            guard.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "enhancedJunctionIterator", "Lit/unimi/dsi/fastutil/objects/ObjectListIterator;"));
            guard.add(new FieldInsnNode(Opcodes.GETSTATIC, emptyOwner, emptyName, emptyDesc));
            guard.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lCompute));
            guard.add(new InsnNode(Opcodes.RETURN));
            guard.add(lCompute);
            guard.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{
                cn.name,
                "net/minecraft/world/level/levelgen/densityfunction/SamplerContext",
                Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                "org/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable"
            }, 0, new Object[0]));
            calc.instructions.insert(guard);
            changed = true;
        }
        return changed;
    }

    // -------------------------------------------------------------------------
    // 6b. integrated_api EnhancedBeardifierHelper.forStructuresInChunk
    // -------------------------------------------------------------------------
    static boolean patchIaBeardHelper(ClassNode cn) {
        MethodNode m = reqMethod(cn, "forStructuresInChunk",
            "(Lnet/minecraft/world/level/StructureManager;Lnet/minecraft/world/level/ChunkPos;Lnet/minecraft/world/level/levelgen/Beardifier;)Lnet/minecraft/world/level/levelgen/Beardifier;");
        if (hasCall(m, "java/util/List", "isEmpty", "()Z")) {
            return false;
        }
        // Locate first two `new ObjectArrayList(10); astore 3/4` and `startsForStructure ... astore 7`
        AbstractInsnNode t0 = nextReal(m.instructions.getFirst());
        AbstractInsnNode store3 = null;
        AbstractInsnNode store4 = null;
        AbstractInsnNode store7 = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (store3 == null && n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 3) {
                store3 = vi;
            } else if (store3 != null && store4 == null && n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 4) {
                store4 = vi;
            } else if (store7 == null && n instanceof MethodInsnNode mi && "startsForStructure".equals(mi.name)) {
                AbstractInsnNode nxt = nextReal(mi.getNext());
                if (nxt instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 7) {
                    store7 = vi;
                    break;
                }
            }
        }
        if (!(t0 instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW
                && "it/unimi/dsi/fastutil/objects/ObjectArrayList".equals(ti.desc))
                || store3 == null || store4 == null || store7 == null) {
            throw new IllegalStateException("PRECONDITION_MISMATCH: unexpected shape in " + cn.name + ".forStructuresInChunk");
        }

        // Remove original allocations [t0..store4]
        InsnList movedAllocs = new InsnList();
        AbstractInsnNode cur = t0;
        while (true) {
            AbstractInsnNode nxt = cur.getNext();
            if (cur.getOpcode() >= 0) {
                m.instructions.remove(cur);
                movedAllocs.add(cur);
            } else {
                m.instructions.remove(cur);
            }
            if (cur == store4) break;
            cur = nxt;
        }

        // After store7: if (starts.isEmpty()) return original; else { alloc list3, list4; }
        LabelNode lHasStarts = new LabelNode();
        InsnList early = new InsnList();
        early.add(new VarInsnNode(Opcodes.ALOAD, 7));
        early.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        early.add(new JumpInsnNode(Opcodes.IFEQ, lHasStarts));
        early.add(new VarInsnNode(Opcodes.ALOAD, 2));
        early.add(new InsnNode(Opcodes.ARETURN));
        early.add(lHasStarts);
        early.add(new FrameNode(Opcodes.F_NEW, 8, new Object[]{
            "net/minecraft/world/level/StructureManager",
            "net/minecraft/world/level/ChunkPos",
            "net/minecraft/world/level/levelgen/Beardifier",
            Opcodes.TOP, Opcodes.TOP,
            Opcodes.INTEGER, Opcodes.INTEGER,
            "java/util/List"
        }, 0, new Object[0]));
        early.add(movedAllocs);
        m.instructions.insert(store7, early);
        return true;
    }

    // -------------------------------------------------------------------------
    // 7a. SLO StructureTemplateOptimizer: zero-lambda cache hit + ArrayList cap
    // -------------------------------------------------------------------------
    static boolean patchSloOpt(ClassNode cn) {
        MethodNode m = reqMethod(cn, "getStructureBlockInfosInBounds",
            "(Lnet/minecraft/world/level/levelgen/structure/templatesystem/StructureTemplate$Palette;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/levelgen/structure/templatesystem/StructurePlaceSettings;)Ljava/util/List;");
        boolean hasGet = hasCall(m, "telepathicgrunt/structure_layout_optimizer/utils/ConcurrentReferenceHashMap",
            "get", "(Ljava/lang/Object;)Ljava/lang/Object;");
        boolean hasSizedList = hasCall(m, "java/util/ArrayList", "<init>", "(I)V");
        if (hasGet && hasSizedList) return false;

        if (!hasGet) {
            // Find:
            //   GETSTATIC FINALIZE_PROCESSING_PROCESSORS
            //   ALOAD 6; invoke getClass()
            //   ALOAD 6; INVOKEDYNAMIC apply(...)
            //   INVOKEVIRTUAL ConcurrentReferenceHashMap.computeIfAbsent
            //   CHECKCAST Boolean
            boolean replaced = false;
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && "computeIfAbsent".equals(mi.name)
                        && "telepathicgrunt/structure_layout_optimizer/utils/ConcurrentReferenceHashMap".equals(mi.owner)) {
                    AbstractInsnNode indy = prevReal(mi);
                    AbstractInsnNode loadProc2 = prevReal(indy);
                    AbstractInsnNode getCls = prevReal(loadProc2);
                    AbstractInsnNode loadProc1 = prevReal(getCls);
                    AbstractInsnNode getMap = prevReal(loadProc1);
                    if (!(indy instanceof InvokeDynamicInsnNode
                            && loadProc2 instanceof VarInsnNode v2 && v2.getOpcode() == Opcodes.ALOAD && v2.var == 6
                            && getCls instanceof MethodInsnNode mgc && "getClass".equals(mgc.name)
                            && loadProc1 instanceof VarInsnNode v1 && v1.getOpcode() == Opcodes.ALOAD && v1.var == 6
                            && getMap instanceof FieldInsnNode fm && "FINALIZE_PROCESSING_PROCESSORS".equals(fm.name))) {
                        throw new IllegalStateException("PRECONDITION_MISMATCH: unexpected computeIfAbsent in " + cn.name);
                    }
                    // Locals at this point: 0=palette, 1=pos, 2=settings, 3=bbox, 4=blocks, 5=iter, 6=proc
                    // Use locals 7=Class, 8=Boolean (safe: original slots 7..11 are only assigned after loop exits at offset 88!)
                    LabelNode lHit = new LabelNode();
                    InsnList repl = new InsnList();
                    repl.add(new VarInsnNode(Opcodes.ALOAD, 6));
                    repl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "getClass", "()Ljava/lang/Class;", false));
                    repl.add(new VarInsnNode(Opcodes.ASTORE, 7));
                    repl.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "FINALIZE_PROCESSING_PROCESSORS",
                        "Ltelepathicgrunt/structure_layout_optimizer/utils/ConcurrentReferenceHashMap;"));
                    repl.add(new VarInsnNode(Opcodes.ALOAD, 7));
                    repl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                        "telepathicgrunt/structure_layout_optimizer/utils/ConcurrentReferenceHashMap",
                        "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
                    repl.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Boolean"));
                    repl.add(new VarInsnNode(Opcodes.ASTORE, 8));
                    repl.add(new VarInsnNode(Opcodes.ALOAD, 8));
                    repl.add(new JumpInsnNode(Opcodes.IFNONNULL, lHit));
                    repl.add(new VarInsnNode(Opcodes.ALOAD, 6));
                    repl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "isFinalizeProcessor",
                        "(Lnet/minecraft/world/level/levelgen/structure/templatesystem/StructureProcessor;)Ljava/lang/Boolean;", false));
                    repl.add(new VarInsnNode(Opcodes.ASTORE, 8));
                    repl.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "FINALIZE_PROCESSING_PROCESSORS",
                        "Ltelepathicgrunt/structure_layout_optimizer/utils/ConcurrentReferenceHashMap;"));
                    repl.add(new VarInsnNode(Opcodes.ALOAD, 7));
                    repl.add(new VarInsnNode(Opcodes.ALOAD, 8));
                    repl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                        "telepathicgrunt/structure_layout_optimizer/utils/ConcurrentReferenceHashMap",
                        "putIfAbsent", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
                    repl.add(new InsnNode(Opcodes.POP));
                    repl.add(lHit);
                    repl.add(new FrameNode(Opcodes.F_NEW, 9, new Object[]{
                        "net/minecraft/world/level/levelgen/structure/templatesystem/StructureTemplate$Palette",
                        "net/minecraft/core/BlockPos",
                        "net/minecraft/world/level/levelgen/structure/templatesystem/StructurePlaceSettings",
                        "net/minecraft/world/level/levelgen/structure/BoundingBox",
                        "java/util/List",
                        "java/util/Iterator",
                        "net/minecraft/world/level/levelgen/structure/templatesystem/StructureProcessor",
                        "java/lang/Class",
                        "java/lang/Boolean"
                    }, 0, new Object[0]));
                    repl.add(new VarInsnNode(Opcodes.ALOAD, 8));
                    AbstractInsnNode checkCastBool = nextReal(mi.getNext());
                    if (!(checkCastBool instanceof TypeInsnNode tcb && "java/lang/Boolean".equals(tcb.desc))) {
                        throw new IllegalStateException("PRECONDITION_MISMATCH: missing CHECKCAST Boolean");
                    }
                    m.instructions.insertBefore(getMap, repl);
                    m.instructions.remove(getMap);
                    m.instructions.remove(loadProc1);
                    m.instructions.remove(getCls);
                    m.instructions.remove(loadProc2);
                    m.instructions.remove(indy);
                    m.instructions.remove(mi);
                    m.instructions.remove(checkCastBool);
                    replaced = true;
                    break;
                }
            }
            if (!replaced) throw new IllegalStateException("PRECONDITION_MISMATCH: computeIfAbsent not found");
        }

        if (!hasSizedList) {
            boolean replaced = false;
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESPECIAL
                        && "java/util/ArrayList".equals(mi.owner) && "<init>".equals(mi.name) && "()V".equals(mi.desc)) {
                    InsnList cap = new InsnList();
                    cap.add(new VarInsnNode(Opcodes.ALOAD, 4));
                    cap.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
                    cap.add(new IntInsnNode(Opcodes.SIPUSH, 4096));
                    cap.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
                    m.instructions.insertBefore(mi, cap);
                    mi.desc = "(I)V";
                    replaced = true;
                    break;
                }
            }
            if (!replaced) throw new IllegalStateException("PRECONDITION_MISMATCH: ArrayList.<init>()V not found");
        }
        return true;
    }

    // -------------------------------------------------------------------------
    // 7b. SLO JigsawPlacementPlacerMixin: new ArrayList<>(linkedHashSet)
    // -------------------------------------------------------------------------
    static boolean patchSloPlacer(ClassNode cn) {
        MethodNode m = reqMethod(cn, "structureLayoutOptimizer$removeDuplicateTemplatePoolElementLists",
            "(Lnet/minecraft/world/level/levelgen/structure/pools/StructureTemplatePool;Lnet/minecraft/util/RandomSource;Lcom/llamalad7/mixinextras/injector/wrapoperation/Operation;)Ljava/util/List;");
        if (!hasCall(m, "java/util/LinkedHashSet", "removeFirst", "()Ljava/lang/Object;")) {
            return false;
        }
        // Locate `ALOAD 4; INVOKEVIRTUAL LinkedHashSet.size()I; ISTORE 5` through `ALOAD 6; ARETURN`
        AbstractInsnNode start = null;
        AbstractInsnNode ret = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (start == null && n instanceof MethodInsnNode mi && "java/util/LinkedHashSet".equals(mi.owner)
                    && "size".equals(mi.name) && "()I".equals(mi.desc)) {
                start = prevReal(mi);
            } else if (start != null && n.getOpcode() == Opcodes.ARETURN) {
                ret = n;
                break;
            }
        }
        if (start == null || ret == null) {
            throw new IllegalStateException("PRECONDITION_MISMATCH: unexpected LinkedHashSet copy loop in " + cn.name);
        }
        InsnList repl = new InsnList();
        repl.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        repl.add(new InsnNode(Opcodes.DUP));
        repl.add(new VarInsnNode(Opcodes.ALOAD, 4));
        repl.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(Ljava/util/Collection;)V", false));
        m.instructions.insertBefore(start, repl);
        AbstractInsnNode cur = start;
        while (cur != ret) {
            AbstractInsnNode nxt = cur.getNext();
            m.instructions.remove(cur);
            cur = nxt;
        }
        return true;
    }

    // -------------------------------------------------------------------------
    // 8. lithostitched StructureAttributeHandler: lazy RegistryOps + clear stale attrs
    // -------------------------------------------------------------------------
    static boolean patchLithoAttr(ClassNode cn) {
        MethodNode m = reqMethod(cn, "oalgo$xhbhTickImpl", "(Lnet/minecraft/server/level/ServerLevel;)V");
        AbstractInsnNode first = nextReal(m.instructions.getFirst());
        // Idempotence marker: starts with ACONST_NULL; ASTORE 1 (deferred RegistryOps)
        if (first != null && first.getOpcode() == Opcodes.ACONST_NULL
                && nextReal(first.getNext()) instanceof VarInsnNode v && v.getOpcode() == Opcodes.ASTORE && v.var == 1) {
            return false;
        }

        // Params: 0=level
        // Locals: 1=ops (RegistryOps, lazy), 2=sm (StructureManager), 3=it (Iterator),
        //         4=player (ServerPlayer), 5=pos (BlockPos), 6=start (StructureStart),
        //         7=struct (Structure), 8=ds (DelegatingStructure), 9=attrs (EnvironmentAttributeMap)
        m.instructions.clear();
        m.tryCatchBlocks.clear();
        m.localVariables = null;
        InsnList il = m.instructions;

        LabelNode lLoop = new LabelNode();
        LabelNode lLoopEnd = new LabelNode();
        LabelNode lNonNullStart = new LabelNode();
        LabelNode lHaveStruct = new LabelNode();
        LabelNode lCheckDeleg = new LabelNode();
        LabelNode lOpsReady = new LabelNode();
        LabelNode lClearStale = new LabelNode();

        // RegistryOps ops = null;
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        // StructureManager sm = level.structureManager();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel",
            "structureManager", "()Lnet/minecraft/world/level/StructureManager;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        // Iterator it = level.players().iterator();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel",
            "players", "()Ljava/util/List;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));

        il.add(lLoop);
        il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{
            "net/minecraft/server/level/ServerLevel",
            "net/minecraft/resources/RegistryOps",
            "net/minecraft/world/level/StructureManager",
            "java/util/Iterator"
        }, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lLoopEnd));

        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/server/level/ServerPlayer"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));

        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerPlayer",
            "blockPosition", "()Lnet/minecraft/core/BlockPos;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel",
            "isLoaded", "(Lnet/minecraft/core/BlockPos;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lLoop));

        // StructureStart start = sm.getStructureWithPieceAt(pos, StructureAttributeHandler::lambda$tick$0);
        Handle bsm = new Handle(Opcodes.H_INVOKESTATIC, "java/lang/invoke/LambdaMetafactory", "metafactory",
            "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;Ljava/lang/invoke/MethodType;)Ljava/lang/invoke/CallSite;",
            false);
        Handle predImpl = new Handle(Opcodes.H_INVOKESTATIC, cn.name, "lambda$tick$0",
            "(Lnet/minecraft/core/Holder;)Z", false);
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new InvokeDynamicInsnNode("test", "()Ljava/util/function/Predicate;", bsm,
            Type.getMethodType("(Ljava/lang/Object;)Z"), predImpl, Type.getMethodType("(Lnet/minecraft/core/Holder;)Z")));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/StructureManager",
            "getStructureWithPieceAt",
            "(Lnet/minecraft/core/BlockPos;Ljava/util/function/Predicate;)Lnet/minecraft/world/level/levelgen/structure/StructureStart;",
            false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));

        // Structure struct = start == null ? null : start.getStructure();
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lNonNullStart));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new JumpInsnNode(Opcodes.GOTO, lHaveStruct));
        il.add(lNonNullStart);
        il.add(new FrameNode(Opcodes.F_NEW, 7, new Object[]{
            "net/minecraft/server/level/ServerLevel",
            "net/minecraft/resources/RegistryOps",
            "net/minecraft/world/level/StructureManager",
            "java/util/Iterator",
            "net/minecraft/server/level/ServerPlayer",
            "net/minecraft/core/BlockPos",
            "net/minecraft/world/level/levelgen/structure/StructureStart"
        }, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/levelgen/structure/StructureStart",
            "getStructure", "()Lnet/minecraft/world/level/levelgen/structure/Structure;", false));

        il.add(lHaveStruct);
        il.add(new FrameNode(Opcodes.F_NEW, 7, new Object[]{
            "net/minecraft/server/level/ServerLevel",
            "net/minecraft/resources/RegistryOps",
            "net/minecraft/world/level/StructureManager",
            "java/util/Iterator",
            "net/minecraft/server/level/ServerPlayer",
            "net/minecraft/core/BlockPos",
            "net/minecraft/world/level/levelgen/structure/StructureStart"
        }, 1, new Object[]{"net/minecraft/world/level/levelgen/structure/Structure"}));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));

        // if (hasStructureNotChanged(player, struct)) continue;
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "hasStructureNotChanged",
            "(Lnet/minecraft/server/level/ServerPlayer;Lnet/minecraft/world/level/levelgen/structure/Structure;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lLoop));

        // if (struct == null) { updateAttributes(player, null, null); continue; }
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lCheckDeleg));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "updateAttributes",
            "(Lnet/minecraft/server/level/ServerPlayer;Lcom/mojang/serialization/DynamicOps;Lnet/minecraft/world/level/levelgen/structure/Structure;)V",
            false));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        // if (struct instanceof DelegatingStructure ds && !ds.config().attributes().keySet().isEmpty()) { lazy ops; updateAttributes; continue; }
        il.add(lCheckDeleg);
        il.add(new FrameNode(Opcodes.F_NEW, 8, new Object[]{
            "net/minecraft/server/level/ServerLevel",
            "net/minecraft/resources/RegistryOps",
            "net/minecraft/world/level/StructureManager",
            "java/util/Iterator",
            "net/minecraft/server/level/ServerPlayer",
            "net/minecraft/core/BlockPos",
            "net/minecraft/world/level/levelgen/structure/StructureStart",
            "net/minecraft/world/level/levelgen/structure/Structure"
        }, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "dev/worldgen/lithostitched/impl/worldgen/structure/DelegatingStructure"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lClearStale));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "dev/worldgen/lithostitched/impl/worldgen/structure/DelegatingStructure"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "dev/worldgen/lithostitched/impl/worldgen/structure/DelegatingStructure",
            "config", "()Ldev/worldgen/lithostitched/impl/worldgen/structure/DelegatingConfig;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "dev/worldgen/lithostitched/impl/worldgen/structure/DelegatingConfig",
            "attributes", "()Lnet/minecraft/world/attribute/EnvironmentAttributeMap;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/attribute/EnvironmentAttributeMap",
            "keySet", "()Ljava/util/Set;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, lClearStale));

        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lOpsReady));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel",
            "registryAccess", "()Lnet/minecraft/core/RegistryAccess;", false));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/nbt/NbtOps", "INSTANCE", "Lnet/minecraft/nbt/NbtOps;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/RegistryAccess",
            "createSerializationContext", "(Lcom/mojang/serialization/DynamicOps;)Lnet/minecraft/resources/RegistryOps;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));

        il.add(lOpsReady);
        il.add(new FrameNode(Opcodes.F_NEW, 8, new Object[]{
            "net/minecraft/server/level/ServerLevel",
            "net/minecraft/resources/RegistryOps",
            "net/minecraft/world/level/StructureManager",
            "java/util/Iterator",
            "net/minecraft/server/level/ServerPlayer",
            "net/minecraft/core/BlockPos",
            "net/minecraft/world/level/levelgen/structure/StructureStart",
            "net/minecraft/world/level/levelgen/structure/Structure"
        }, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "updateAttributes",
            "(Lnet/minecraft/server/level/ServerPlayer;Lcom/mojang/serialization/DynamicOps;Lnet/minecraft/world/level/levelgen/structure/Structure;)V",
            false));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        // Non-DelegatingStructure or empty attributes: clear stale attributes if any were set
        il.add(lClearStale);
        il.add(new FrameNode(Opcodes.F_NEW, 8, new Object[]{
            "net/minecraft/server/level/ServerLevel",
            "net/minecraft/resources/RegistryOps",
            "net/minecraft/world/level/StructureManager",
            "java/util/Iterator",
            "net/minecraft/server/level/ServerPlayer",
            "net/minecraft/core/BlockPos",
            "net/minecraft/world/level/levelgen/structure/StructureStart",
            "net/minecraft/world/level/levelgen/structure/Structure"
        }, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerPlayer",
            "getUUID", "()Ljava/util/UUID;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "getStructure",
            "(Ljava/util/UUID;)Lnet/minecraft/world/level/levelgen/structure/Structure;", false));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lLoop));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "updateAttributes",
            "(Lnet/minecraft/server/level/ServerPlayer;Lcom/mojang/serialization/DynamicOps;Lnet/minecraft/world/level/levelgen/structure/Structure;)V",
            false));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        il.add(lLoopEnd);
        il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{
            "net/minecraft/server/level/ServerLevel",
            "net/minecraft/resources/RegistryOps",
            "net/minecraft/world/level/StructureManager",
            "java/util/Iterator"
        }, 0, new Object[0]));
        il.add(new InsnNode(Opcodes.RETURN));
        return true;
    }

    public static void main(String[] args) throws Exception {
        boolean checkOnly = "check".equals(args[0]);
        Path work = Path.of(args[1]);
        runOne(work, "tectonic_scd", checkOnly, PatchOptWorldgen::patchTectonicScd);
        runOne(work, "tectonic_io", checkOnly, PatchOptWorldgen::patchTectonicIo);
        runOne(work, "bloxys_qg", checkOnly, PatchOptWorldgen::patchQuantumGuardian);
        runOne(work, "bloxys_spawn", checkOnly, PatchOptWorldgen::patchBloxysSpawn);
        runOne(work, "tlc_found", checkOnly, PatchOptWorldgen::patchTlcFoundation);
        runOne(work, "ia_beard_mixin", checkOnly, PatchOptWorldgen::patchIaBeardMixin);
        runOne(work, "ia_beard_helper", checkOnly, PatchOptWorldgen::patchIaBeardHelper);
        runOne(work, "slo_opt", checkOnly, PatchOptWorldgen::patchSloOpt);
        runOne(work, "slo_placer", checkOnly, PatchOptWorldgen::patchSloPlacer);
        runOne(work, "litho_attr", checkOnly, PatchOptWorldgen::patchLithoAttr);
        System.out.println("RESULT pending=" + pending + " already=" + already);
    }
}
"""


def _resize_overlay_png(raw: bytes) -> tuple[bytes, bool]:
    """Downscale smooth radial vignette overlay 1920x1080 -> 960x540 (lossless PNG)."""
    try:
        from PIL import Image
    except ImportError:
        return raw, False
    with Image.open(io.BytesIO(raw)) as im:
        if im.size[0] <= OVERLAY_TARGET_SIZE[0] and im.size[1] <= OVERLAY_TARGET_SIZE[1]:
            return raw, False
        resized = im.convert("RGBA").resize(OVERLAY_TARGET_SIZE, Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        resized.save(buf, format="PNG", optimize=True, compress_level=9)
        out = buf.getvalue()
        if len(out) >= len(raw):
            return raw, False
        return out, True


def run_asm_changes(jar_path: Path, check_only: bool, asm_dir: Path | None) -> tuple[int, int, dict[str, bytes]]:
    asm_jars = sorted(asm_dir.glob("*.jar")) if asm_dir else find_asm_jars()
    if not asm_jars:
        raise RuntimeError("No OW2 ASM 9.x JARs found.")
    asm_cp = os.pathsep.join(str(p) for p in asm_jars)
    javac = find_java_tool("javac")
    java = find_java_tool("java")
    with tempfile.TemporaryDirectory(prefix="opt_wg_") as td:
        work = Path(td)
        src = work / "PatchOptWorldgen.java"
        src.write_text(JAVA_PATCHER_SRC, encoding="utf-8")
        r = subprocess.run([javac, "-cp", asm_cp, "-d", str(work), str(src)], capture_output=True)
        if r.returncode != 0:
            raise RuntimeError(
                "javac failed:\n"
                + r.stdout.decode("utf-8", errors="replace")
                + "\n"
                + r.stderr.decode("utf-8", errors="replace")
            )
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            for key, entry in ASM_TARGETS:
                if entry not in names:
                    raise RuntimeError(f"PRECONDITION_MISMATCH: missing {entry} in {jar_path.name}")
                (work / f"in_{key}.class").write_bytes(zf.read(entry))
        mode = "check" if check_only else "apply"
        r = subprocess.run(
            [java, "-Xverify:all", "-cp", f"{work}{os.pathsep}{asm_cp}", "PatchOptWorldgen", mode, str(work)],
            capture_output=True,
        )
        stdout = r.stdout.decode("utf-8", errors="replace")
        stderr = r.stderr.decode("utf-8", errors="replace")
        if r.returncode != 0:
            raise RuntimeError(f"PatchOptWorldgen failed:\n{stdout}\n{stderr}")
        line = [ln for ln in stdout.splitlines() if ln.startswith("RESULT ")][-1]
        kv = dict(tok.split("=") for tok in line.split()[1:])
        repl: dict[str, bytes] = {}
        if not check_only:
            for key, entry in ASM_TARGETS:
                out_p = work / f"out_{key}.class"
                if out_p.exists():
                    repl[entry] = out_p.read_bytes()
        return int(kv["pending"]), int(kv["already"]), repl


def compute_asset_changes(jar_path: Path, check_only: bool) -> tuple[int, int, dict[str, bytes], set[str]]:
    pending = 0
    already = 0
    repl: dict[str, bytes] = {}
    removals: set[str] = set()
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for pfx in PROTECTED_TAG_PREFIXES:
            if not any(n.startswith(pfx) for n in names):
                raise RuntimeError(f"PRECONDITION_MISMATCH: protected prefix missing: {pfx}")

        # 1. Dead plural directories
        plural_hits = sorted(n for n in names if n.startswith(DEAD_PLURAL_PREFIXES))
        if plural_hits:
            pending += len(plural_hits)
            removals.update(plural_hits)
        else:
            already += 1

        # 2. Exact-duplicate unreferenced root PNGs (only delete if twin exists & matches SHA-256!)
        for dup_name, keep_name in DUP_ROOT_PNGS:
            if dup_name in names:
                if keep_name not in names:
                    raise RuntimeError(f"PRECONDITION_MISMATCH: missing retained twin {keep_name} for {dup_name}")
                if zf.read(dup_name) != zf.read(keep_name):
                    raise RuntimeError(f"PRECONDITION_MISMATCH: {dup_name} differs from {keep_name}")
                pending += 1
                removals.add(dup_name)
            else:
                already += 1

        # 3. Smooth vignette overlay 1920x1080 -> 960x540
        if OVERLAY_PNG_ENTRY in names:
            raw_png = zf.read(OVERLAY_PNG_ENTRY)
            new_png, resized = _resize_overlay_png(raw_png)
            if resized:
                pending += 1
                if not check_only:
                    repl[OVERLAY_PNG_ENTRY] = new_png
            else:
                already += 1

    return pending, already, repl, removals


def rewrite_jar_with_removals(jar_path: Path, replacements: dict[str, bytes], removals: set[str]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".optwg.tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            seen: set[str] = set()
            with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for info in zin.infolist():
                    name = info.filename
                    if name in removals or is_signature_entry(name):
                        continue
                    if name in seen:
                        raise ValueError(f"Duplicate entry in source jar: {name}")
                    seen.add(name)
                    data = replacements.get(name)
                    if data is None:
                        data = zin.read(name)
                    out_info = zipfile.ZipInfo(name, date_time=info.date_time)
                    out_info.external_attr = info.external_attr
                    out_info.internal_attr = info.internal_attr
                    out_info.create_system = info.create_system
                    out_info.comment = info.comment
                    out_info.extra = b""
                    if info.is_dir() or (name.startswith("META-INF/jarjar/") and name.endswith(".jar")):
                        out_info.compress_type = zipfile.ZIP_STORED
                    elif info.compress_type == zipfile.ZIP_STORED:
                        out_info.compress_type = zipfile.ZIP_STORED
                    else:
                        out_info.compress_type = zipfile.ZIP_DEFLATED
                    if out_info.compress_type == zipfile.ZIP_STORED:
                        out_info.file_size = len(data)
                        out_info.compress_size = len(data)
                        out_info.CRC = zlib.crc32(data) & 0xFFFFFFFF
                        zout.writestr(out_info, data, compress_type=zipfile.ZIP_STORED)
                    else:
                        zout.writestr(out_info, data, compress_type=out_info.compress_type)
        with zipfile.ZipFile(tmp_path, "r") as zchk:
            out_names = zchk.namelist()
            if len(out_names) != len(set(out_names)):
                raise RuntimeError("DUPLICATE_ENTRIES in output jar")
            bad = zchk.testzip()
            if bad is not None:
                raise RuntimeError(f"CORRUPT_ZIP in output jar: {bad}")
            for info in zchk.infolist():
                if info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar"):
                    if info.compress_type != zipfile.ZIP_STORED:
                        raise RuntimeError(f"BAD_JIJ compression: {info.filename}")
        atomic_replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def self_test(jar_path: Path, asm_dir: Path | None) -> int:
    with tempfile.TemporaryDirectory(prefix="opt_wg_st_") as td:
        t1 = Path(td) / "a.jar"
        t2 = Path(td) / "b.jar"
        neg = Path(td) / "neg.jar"
        shutil.copy2(jar_path, t1)
        shutil.copy2(jar_path, t2)
        with zipfile.ZipFile(neg, "w") as zf:
            zf.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")

        p0a, _, _ = run_asm_changes(t1, True, asm_dir)
        p0b, _, _, _ = compute_asset_changes(t1, True)
        r0 = p0a + p0b

        _, _, ra1 = run_asm_changes(t1, False, asm_dir)
        _, _, rb1, rm1 = compute_asset_changes(t1, False)
        repl1 = {**ra1, **rb1}
        if repl1 or rm1:
            rewrite_jar_with_removals(t1, repl1, rm1)
        verify_zip_integrity(t1)
        sha1 = sha256_file(t1)

        p1a, _, _ = run_asm_changes(t1, True, asm_dir)
        p1b, _, _, _ = compute_asset_changes(t1, True)
        chk = p1a + p1b

        _, _, ra2 = run_asm_changes(t1, False, asm_dir)
        _, _, rb2, rm2 = compute_asset_changes(t1, False)
        r2 = len(ra2) + len(rb2) + len(rm2)
        sha_idem = sha256_file(t1)

        _, _, ra_b = run_asm_changes(t2, False, asm_dir)
        _, _, rb_b, rm_b = compute_asset_changes(t2, False)
        repl2 = {**ra_b, **rb_b}
        if repl2 or rm_b:
            rewrite_jar_with_removals(t2, repl2, rm_b)
        sha2 = sha256_file(t2)

        neg_ok = False
        try:
            run_asm_changes(neg, True, asm_dir)
        except Exception:
            neg_ok = True

        idem = (sha1 == sha_idem) and (r2 == 0)
        det = (sha1 == sha2)
        sz0 = jar_path.stat().st_size
        sz1 = t1.stat().st_size
        print(
            f"SELF_TEST r0={r0} asm={len(ra1)} repl={len(repl1)} rm={len(rm1)} "
            f"chk={chk} r2={r2} IDEM={idem} DET={det} NEG={neg_ok} "
            f"size={sz0}->{sz1} delta={sz1 - sz0} sha={sha1}"
        )
        return 0 if (chk == 0 and idem and det and neg_ok) else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--self-test", action="store_true")
    ap.add_argument("--mods", type=Path, help=f"Mods directory containing {TARGET_JAR_NAME}")
    ap.add_argument("--jar", type=Path, help=f"Explicit path to {TARGET_JAR_NAME}")
    ap.add_argument("--asm-dir", type=Path, default=None, help="Optional OW2 ASM 9.x directory")
    ap.add_argument("positional_jar", nargs="?", type=Path, help="Optional positional JAR or mods directory")
    args = ap.parse_args()

    jar_path: Path | None = None
    if args.jar:
        jar_path = args.jar
    elif args.mods:
        jar_path = args.mods / TARGET_JAR_NAME
    elif args.positional_jar:
        jar_path = args.positional_jar / TARGET_JAR_NAME if args.positional_jar.is_dir() else args.positional_jar
    if jar_path is None or not jar_path.is_file():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 2

    if args.self_test:
        return self_test(jar_path, args.asm_dir)

    if args.check:
        pa, aa, _ = run_asm_changes(jar_path, True, args.asm_dir)
        pb, ab, _, _ = compute_asset_changes(jar_path, True)
        tot = pa + pb
        print(f"CHECK {jar_path.name}: pending={tot} (asm={pa}, assets={pb}) already={aa + ab}")
        return 0 if tot == 0 else 1

    before_size = jar_path.stat().st_size
    pa, aa, ra = run_asm_changes(jar_path, False, args.asm_dir)
    pb, ab, rb, rm = compute_asset_changes(jar_path, False)
    repl = {**ra, **rb}
    if repl or rm:
        rewrite_jar_with_removals(jar_path, repl, rm)
    verify_zip_integrity(jar_path)
    after_size = jar_path.stat().st_size
    print(
        f"APPLY {jar_path.name}: asm_updated={len(ra)} asset_updated={len(rb)} removed={len(rm)} "
        f"size={before_size}->{after_size} delta={after_size - before_size} sha256={sha256_file(jar_path)}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
