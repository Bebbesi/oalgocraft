#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Spark P0 #4 + P2 quick wins (MC 26.4 / NeoForge 26.4).

Targets (pass one or more JAR paths and/or a mods directory via positional args or --mods):
  1. Fzzy-Effects-Suite-26.4.jar:
     - `einstein/subtle_effects/particle/BaseWaterfallParticle`:
       * Sets `hasPhysics = false` in `<init>` so `Particle.move` skips 3D VoxelShape
         `BlockCollisions.computeNext` / `CustomBlockCollisionSpliterator` at 20 Hz.
       * Updates `tick()` to check `BlockState state = this.level.getBlockState(this.pos);`
         once every 4 ticks (`(this.age & 3) == 0`) and remove the particle if
         `state.isSolid() || !state.getFluidState().isEmpty()`.
         Preserves `this.removed` short-circuit so `patch_opt_qol_misc_26_4.py --check` passes.
     - `einstein/subtle_effects/ticking/tickers/ChestBlockEntityTicker`:
       * In `trySpawn(Level, BlockPos, BlockState)`, checks `CHEST_TICKERS.containsKey(pos)`
         BEFORE calling `level.getBlockEntity(pos)` (eliminates redundant chunk/BE lookups).
  2. ClientQoL-Suite-26.4.jar:
     - `me/fzzyhmstrs/particle_core/mixins/ParticleBrightnessCacheMixin`:
       * Adds `@Shadow protected int age;` and `@Unique private long oalgo$lastLightPos = Long.MIN_VALUE;`.
       * Throttles `particle_core_tickLightUpdate()` to `(age & 3) == 0` OR block-pos change,
         while keeping `age <= 1` and uninitialized `particle_core_cachedLight == -1` exact
         so newly spawned particles are never black.
       * Checks `cachedLightMap.get(blockPos)` BEFORE calling `particle_core_getCachedState()`
         so cache hits skip `ClientLevel.getBlockState(pos)` and capturing-lambda allocations.
  3. AE2-Suite-26.4.jar:
     - `com/lhy/wcwt/helpers/WcwtToolkitHand`:
       * Caches `ModAttachments.TOOLKIT_STATE.get()` in `private static volatile AttachmentType oalgo$toolkitStateType`
         and calls `player.hasData(AttachmentType)` on the hot path (eliminates `DeferredHolder.value()`).
       * Retains cold null-safe fallback to `player.hasData(ModAttachments.TOOLKIT_STATE)` so
         `patch_swarm_v23_perf_wcwt_bettercombat_26_4.py --check` stays green and idempotent.
  4. Titanium-Suite-26.4.jar:
     - `com/buuz135/functionalstorage/client/DrawerRenderer`:
       * In `renderUpgrades(...)`, scans `storageUpgrades` via `getAmountAsInt(i) > 0` BEFORE
         calling `PoseStack.pushPose()` / `translate(...)` / `getStackInSlot(i)`, early-returning
         with zero allocations when all storage upgrade slots are empty.
       * Lazily caches the constant void-upgrade `Matrix4f` and `ItemStack` in static fields.
       * Preserves `oalgo$renderOptV1` / `oalgo$renderOptV2` so `patch_opt_jdt_titanium_26_4.py --check` passes.

Invariants:
  - `cr.accept(cn, 0)` + `ClassWriter(cr, ClassWriter.COMPUTE_MAXS)` ONLY (NEVER `COMPUTE_FRAMES`/`EXPAND_FRAMES`)
  - Explicit compressed `FrameNode`s matching exact local slots; `CheckClassAdapter` + `BasicVerifier`
  - Classfile major <= 69 (Java 25); zero duplicate `(name, desc)` fields or methods
  - Strips `.SF/.RSA/.DSA/.EC` signatures and preserves `ZIP_STORED` on `META-INF/jarjar/*.jar`
  - Deterministic (`FIXED_ZIP_TIME` on replaced entries) and strictly idempotent (`--check`/`--apply`/`--self-test`)

Usage:
  python port/tools/patch_spark_particles_misc_26_4.py --check <jar_or_dir>...
  python port/tools/patch_spark_particles_misc_26_4.py --apply <jar_or_dir>...
  python port/tools/patch_spark_particles_misc_26_4.py --check --mods <dir>
  python port/tools/patch_spark_particles_misc_26_4.py --self-test
Exit codes: 0 up-to-date/applied/pass, 1 pending (--check), 2 error.
"""
from __future__ import annotations

import argparse
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
    write_zip_entry,
)

FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

# Class entry -> transform tag
TARGETS_BY_JAR: dict[str, tuple[tuple[str, str], ...]] = {
    "Fzzy-Effects-Suite-26.4.jar": (
        ("fzzy_waterfall", "einstein/subtle_effects/particle/BaseWaterfallParticle.class"),
        ("fzzy_chest", "einstein/subtle_effects/ticking/tickers/ChestBlockEntityTicker.class"),
    ),
    "ClientQoL-Suite-26.4.jar": (
        ("pc_light", "me/fzzyhmstrs/particle_core/mixins/ParticleBrightnessCacheMixin.class"),
    ),
    "AE2-Suite-26.4.jar": (
        ("ae2_wcwt", "com/lhy/wcwt/helpers/WcwtToolkitHand.class"),
    ),
    "Titanium-Suite-26.4.jar": (
        ("tit_drawer", "com/buuz135/functionalstorage/client/DrawerRenderer.class"),
    ),
}

ALL_TARGET_CLASSES: tuple[tuple[str, str], ...] = tuple(
    item for entries in TARGETS_BY_JAR.values() for item in entries
)

ASM_JAVA_SRC = r"""
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.HashSet;
import java.util.Set;
import org.objectweb.asm.AnnotationVisitor;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.AnnotationNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FieldNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.IincInsnNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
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

public final class PatchSparkParticlesMisc implements Opcodes {
    private static final int ASM = ASM9;

    // Fzzy / Subtle Effects constants
    private static final String WATERFALL_CLS = "einstein/subtle_effects/particle/BaseWaterfallParticle";
    private static final String WATERFALL_INIT_DESC =
        "(Lnet/minecraft/client/multiplayer/ClientLevel;DDDDDD"
        + "Lnet/minecraft/client/particle/Particle$LifetimeAlpha;"
        + "Lnet/minecraft/client/renderer/texture/TextureAtlasSprite;)V";
    private static final String WATERFALL_MARKER = "oalgo$waterfallNoPhysV1";

    private static final String CHEST_CLS = "einstein/subtle_effects/ticking/tickers/ChestBlockEntityTicker";
    private static final String CHEST_TRYSPAWN_DESC =
        "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;"
        + "Lnet/minecraft/world/level/block/state/BlockState;)V";
    private static final String CHEST_MARKER = "oalgo$chestContainsFirstV1";

    // ClientQoL / ParticleCore constants
    private static final String PC_MIXIN_CLS = "me/fzzyhmstrs/particle_core/mixins/ParticleBrightnessCacheMixin";
    private static final String PC_LAST_POS_FIELD = "oalgo$lastLightPos";

    // AE2 / WCWT constants
    private static final String WCWT_CLS = "com/lhy/wcwt/helpers/WcwtToolkitHand";
    private static final String WCWT_DESC = "(Lnet/minecraft/world/entity/player/Player;)Z";
    private static final String WCWT_CACHE_FIELD = "oalgo$toolkitStateType";
    private static final String ATTACH_TYPE = "net/neoforged/neoforge/attachment/AttachmentType";

    // Titanium / FunctionalStorage constants
    private static final String DRAWER_CLS = "com/buuz135/functionalstorage/client/DrawerRenderer";
    private static final String DRAWER_UPGRADES_DESC =
        "(Lcom/mojang/blaze3d/vertex/PoseStack;Lnet/minecraft/client/renderer/SubmitNodeCollector;"
        + "ILcom/buuz135/functionalstorage/block/tile/ControllableDrawerTile;)V";
    private static final String DRAWER_VOID_MAT_FIELD = "oalgo$voidUpgradeMatrix";
    private static final String DRAWER_VOID_STACK_FIELD = "oalgo$voidUpgradeStack";

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) return m;
        }
        return null;
    }

    private static boolean hasField(ClassNode cn, String name) {
        for (FieldNode f : cn.fields) {
            if (name.equals(f.name)) return true;
        }
        return false;
    }

    private static void addMarkerField(ClassNode cn, String name) {
        if (!hasField(cn, name)) {
            cn.fields.add(new FieldNode(
                ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC,
                name, "Z", null, Integer.valueOf(1)));
        }
    }

    private static void resetMethod(MethodNode m) {
        m.instructions.clear();
        if (m.tryCatchBlocks != null) m.tryCatchBlocks.clear();
        if (m.localVariables != null) m.localVariables.clear();
        if (m.visibleLocalVariableAnnotations != null) m.visibleLocalVariableAnnotations.clear();
        if (m.invisibleLocalVariableAnnotations != null) m.invisibleLocalVariableAnnotations.clear();
    }

    private static boolean hasCall(MethodNode m, String owner, String name, String desc) {
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && (owner == null || owner.equals(mi.owner))
                    && name.equals(mi.name)
                    && (desc == null || desc.equals(mi.desc))) {
                return true;
            }
        }
        return false;
    }

    private static boolean hasFieldRef(MethodNode m, String name) {
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && name.equals(fi.name)) {
                return true;
            }
        }
        return false;
    }

    private static byte[] writeAndVerify(ClassReader cr, ClassNode cn) throws Exception {
        Set<String> fieldKeys = new HashSet<>();
        for (FieldNode f : cn.fields) {
            String k = f.name + ":" + f.desc;
            if (!fieldKeys.add(k)) {
                throw new IllegalStateException("Duplicate field in " + cn.name + ": " + k);
            }
        }
        Set<String> methodKeys = new HashSet<>();
        for (MethodNode m : cn.methods) {
            String k = m.name + m.desc;
            if (!methodKeys.add(k)) {
                throw new IllegalStateException("Duplicate method in " + cn.name + ": " + k);
            }
        }
        if ((cn.version & 0xFFFF) > V25) {
            throw new IllegalStateException("Class major > 69 in " + cn.name + ": " + (cn.version & 0xFFFF));
        }

        // HARD INVARIANT: ClassWriter(cr, COMPUTE_MAXS) ONLY — NEVER COMPUTE_FRAMES!
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();

        // Strict CheckClassAdapter on compressed frames (flags=0)
        new ClassReader(out).accept(new CheckClassAdapter(new ClassWriter(0), true), 0);

        // BasicVerifier over all concrete methods
        ClassNode verifyNode = new ClassNode(ASM);
        new ClassReader(out).accept(verifyNode, 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode m : verifyNode.methods) {
            if ((m.access & (ACC_ABSTRACT | ACC_NATIVE)) != 0 || m.instructions.size() == 0) continue;
            analyzer.analyze(verifyNode.name, m);
        }
        return out;
    }

    // =========================================================================
    // 1A. Fzzy-Effects-Suite: BaseWaterfallParticle (hasPhysics=false + 4-tick isSolid|fluid)
    // =========================================================================
    private static int handleWaterfall(String mode, byte[] raw, Path outPath) throws Exception {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode(ASM);
        cr.accept(cn, 0);

        MethodNode ctor = findMethod(cn, "<init>", WATERFALL_INIT_DESC);
        MethodNode tick = findMethod(cn, "tick", "()V");
        if (ctor == null || tick == null) {
            System.err.println("ERROR fzzy_waterfall: missing <init> or tick()V");
            return 2;
        }
        if (!hasField(cn, "pos")) {
            System.err.println("ERROR fzzy_waterfall: missing pos field");
            return 2;
        }

        MethodInsnNode superCall = null;
        for (AbstractInsnNode n = ctor.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == INVOKESPECIAL
                    && "net/minecraft/client/particle/SingleQuadParticle".equals(mi.owner)
                    && "<init>".equals(mi.name)) {
                superCall = mi;
                break;
            }
        }
        if (superCall == null) {
            System.err.println("ERROR fzzy_waterfall: missing SingleQuadParticle.<init> super call");
            return 2;
        }

        boolean already = hasField(cn, WATERFALL_MARKER)
            && hasFieldRef(ctor, "hasPhysics")
            && hasCall(tick, "net/minecraft/world/level/block/state/BlockState", "isSolid", "()Z");

        if ("check".equals(mode)) {
            System.out.println((already ? "APPLIED" : "PENDING") + " fzzy_waterfall " + cn.name);
            return already ? 0 : 1;
        }
        if (already) {
            Files.write(outPath, raw);
            System.out.println("ALREADY_APPLIED fzzy_waterfall " + cn.name);
            return 0;
        }

        // 1. Insert `this.hasPhysics = false;` right after SingleQuadParticle.<init>(...)
        if (!hasFieldRef(ctor, "hasPhysics")) {
            InsnList ci = new InsnList();
            ci.add(new VarInsnNode(ALOAD, 0));
            ci.add(new InsnNode(ICONST_0));
            ci.add(new FieldInsnNode(PUTFIELD, cn.name, "hasPhysics", "Z"));
            ctor.instructions.insert(superCall, ci);
        }

        // 2. Rewrite tick()V (harmonized with patch_opt_qol_misc_26_4.py: keeps `removed` & `onGround`)
        resetMethod(tick);
        InsnList il = tick.instructions;
        LabelNode lNotGround = new LabelNode();
        LabelNode lPopRemove = new LabelNode();
        LabelNode lRet = new LabelNode();

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKESPECIAL, "net/minecraft/client/particle/SingleQuadParticle", "tick", "()V", false));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, cn.name, "removed", "Z"));
        il.add(new JumpInsnNode(IFNE, lRet));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, cn.name, "onGround", "Z"));
        il.add(new JumpInsnNode(IFEQ, lNotGround));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, cn.name, "remove", "()V", false));
        il.add(new InsnNode(RETURN));

        il.add(lNotGround);
        il.add(new FrameNode(F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, cn.name, "age", "I"));
        il.add(new InsnNode(ICONST_3));
        il.add(new InsnNode(IAND));
        il.add(new JumpInsnNode(IFNE, lRet));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, cn.name, "pos", "Lnet/minecraft/core/BlockPos$MutableBlockPos;"));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, cn.name, "x", "D"));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, cn.name, "y", "D"));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, cn.name, "z", "D"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/core/BlockPos$MutableBlockPos",
            "set", "(DDD)Lnet/minecraft/core/BlockPos$MutableBlockPos;", false));
        il.add(new InsnNode(POP));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, cn.name, "level", "Lnet/minecraft/client/multiplayer/ClientLevel;"));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, cn.name, "pos", "Lnet/minecraft/core/BlockPos$MutableBlockPos;"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/client/multiplayer/ClientLevel",
            "getBlockState", "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;", false));
        il.add(new InsnNode(DUP));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState",
            "isSolid", "()Z", false));
        il.add(new JumpInsnNode(IFNE, lPopRemove));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState",
            "getFluidState", "()Lnet/minecraft/world/level/material/FluidState;", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/level/material/FluidState",
            "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(IFNE, lRet));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, cn.name, "remove", "()V", false));
        il.add(new JumpInsnNode(GOTO, lRet));

        il.add(lPopRemove);
        il.add(new FrameNode(F_SAME1, 0, null, 1, new Object[]{"net/minecraft/world/level/block/state/BlockState"}));
        il.add(new InsnNode(POP));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, cn.name, "remove", "()V", false));

        il.add(lRet);
        il.add(new FrameNode(F_SAME, 0, null, 0, null));
        il.add(new InsnNode(RETURN));

        addMarkerField(cn, WATERFALL_MARKER);
        byte[] out = writeAndVerify(cr, cn);
        Files.write(outPath, out);
        System.out.println("PATCHED fzzy_waterfall " + cn.name + " (" + out.length + " B)");
        return 0;
    }

    // =========================================================================
    // 1B. Fzzy-Effects-Suite: ChestBlockEntityTicker.trySpawn (containsKey before getBlockEntity)
    // =========================================================================
    private static int handleChest(String mode, byte[] raw, Path outPath) throws Exception {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode(ASM);
        cr.accept(cn, 0);

        MethodNode m = findMethod(cn, "trySpawn", CHEST_TRYSPAWN_DESC);
        if (m == null) {
            System.err.println("ERROR fzzy_chest: missing trySpawn");
            return 2;
        }
        if (!hasField(cn, "CHEST_TICKERS")
                || !hasCall(m, "net/minecraft/world/level/Level", "getBlockEntity",
                    "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/entity/BlockEntity;")
                || !hasCall(m, "java/util/Map", "containsKey", "(Ljava/lang/Object;)Z")) {
            System.err.println("ERROR fzzy_chest: unexpected trySpawn structure");
            return 2;
        }

        boolean already = hasField(cn, CHEST_MARKER);
        if ("check".equals(mode)) {
            System.out.println((already ? "APPLIED" : "PENDING") + " fzzy_chest " + cn.name);
            return already ? 0 : 1;
        }
        if (already) {
            Files.write(outPath, raw);
            System.out.println("ALREADY_APPLIED fzzy_chest " + cn.name);
            return 0;
        }

        resetMethod(m);
        InsnList il = m.instructions;
        LabelNode lCheckType = new LabelNode();
        LabelNode lCheckMap = new LabelNode();
        LabelNode lRet = new LabelNode();

        // Config gate
        il.add(new FieldInsnNode(GETSTATIC, "einstein/subtle_effects/init/ModConfigs",
            "BLOCKS", "Leinstein/subtle_effects/configs/ModBlockConfigs;"));
        il.add(new FieldInsnNode(GETFIELD, "einstein/subtle_effects/configs/ModBlockConfigs",
            "chestsOpenRandomlyUnderwaterFrequency", "Lme/fzzyhmstrs/fzzy_config/validation/number/ValidatedInt;"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "me/fzzyhmstrs/fzzy_config/validation/number/ValidatedInt",
            "get", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(CHECKCAST, "java/lang/Integer"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
        il.add(new JumpInsnNode(IFGT, lCheckType));
        il.add(new FieldInsnNode(GETSTATIC, "einstein/subtle_effects/init/ModConfigs",
            "BLOCKS", "Leinstein/subtle_effects/configs/ModBlockConfigs;"));
        il.add(new FieldInsnNode(GETFIELD, "einstein/subtle_effects/configs/ModBlockConfigs",
            "openingChestsSpawnsBubbles", "Z"));
        il.add(new JumpInsnNode(IFEQ, lRet));

        // Skip LEFT half of double chest
        il.add(lCheckType);
        il.add(new FrameNode(F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new FieldInsnNode(GETSTATIC, "net/minecraft/world/level/block/ChestBlock",
            "TYPE", "Lnet/minecraft/world/level/block/state/properties/EnumProperty;"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState",
            "hasProperty", "(Lnet/minecraft/world/level/block/state/properties/Property;)Z", false));
        il.add(new JumpInsnNode(IFEQ, lCheckMap));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new FieldInsnNode(GETSTATIC, "net/minecraft/world/level/block/ChestBlock",
            "TYPE", "Lnet/minecraft/world/level/block/state/properties/EnumProperty;"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState",
            "getValue", "(Lnet/minecraft/world/level/block/state/properties/Property;)Ljava/lang/Comparable;", false));
        il.add(new FieldInsnNode(GETSTATIC, "net/minecraft/world/level/block/state/properties/ChestType",
            "LEFT", "Lnet/minecraft/world/level/block/state/properties/ChestType;"));
        il.add(new JumpInsnNode(IF_ACMPEQ, lRet));

        // Check CHEST_TICKERS.containsKey(pos) BEFORE level.getBlockEntity(pos)!
        il.add(lCheckMap);
        il.add(new FrameNode(F_SAME, 0, null, 0, null));
        il.add(new FieldInsnNode(GETSTATIC, CHEST_CLS, "CHEST_TICKERS", "Ljava/util/Map;"));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "containsKey", "(Ljava/lang/Object;)Z", true));
        il.add(new JumpInsnNode(IFNE, lRet));

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/level/Level",
            "getBlockEntity", "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/entity/BlockEntity;", false));
        il.add(new VarInsnNode(ASTORE, 3));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new TypeInsnNode(INSTANCEOF, "einstein/subtle_effects/util/accesssors/ChestAccessor"));
        il.add(new JumpInsnNode(IFEQ, lRet));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new TypeInsnNode(CHECKCAST, "einstein/subtle_effects/util/accesssors/ChestAccessor"));
        il.add(new VarInsnNode(ASTORE, 4));
        il.add(new TypeInsnNode(NEW, CHEST_CLS));
        il.add(new InsnNode(DUP));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "einstein/subtle_effects/util/accesssors/ChestAccessor",
            "subtleEffects$getLidController", "()Lnet/minecraft/world/level/block/entity/ChestLidController;", true));
        il.add(new MethodInsnNode(INVOKESPECIAL, CHEST_CLS, "<init>",
            "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/entity/ChestLidController;)V",
            false));
        il.add(new VarInsnNode(ASTORE, 5));
        il.add(new FieldInsnNode(GETSTATIC, CHEST_CLS, "CHEST_TICKERS", "Ljava/util/Map;"));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "put",
            "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new InsnNode(POP));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new MethodInsnNode(INVOKESTATIC, "einstein/subtle_effects/ticking/tickers/TickerManager",
            "add", "(Leinstein/subtle_effects/ticking/tickers/Ticker;)V", false));

        il.add(lRet);
        il.add(new FrameNode(F_SAME, 0, null, 0, null));
        il.add(new InsnNode(RETURN));

        addMarkerField(cn, CHEST_MARKER);
        byte[] out = writeAndVerify(cr, cn);
        Files.write(outPath, out);
        System.out.println("PATCHED fzzy_chest " + cn.name + " (" + out.length + " B)");
        return 0;
    }

    // =========================================================================
    // 2. ClientQoL-Suite: ParticleBrightnessCacheMixin (throttle light update)
    // =========================================================================
    private static int handleParticleCoreLight(String mode, byte[] raw, Path outPath) throws Exception {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode(ASM);
        cr.accept(cn, 0);

        MethodNode ctor = findMethod(cn, "<init>", "()V");
        MethodNode tick = findMethod(cn, "particle_core_tickLightUpdate", "()V");
        MethodNode getLm = findMethod(cn, "getLightmap",
            "(Lnet/minecraft/world/level/BlockAndLightGetter;Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/core/BlockPos;)I");
        if (ctor == null || tick == null || getLm == null) {
            System.err.println("ERROR pc_light: missing <init>, particle_core_tickLightUpdate, or getLightmap");
            return 2;
        }
        if (!hasField(cn, "particle_core_cachedLight") || !hasField(cn, "level")) {
            System.err.println("ERROR pc_light: missing particle_core_cachedLight or level field");
            return 2;
        }

        boolean already = hasField(cn, PC_LAST_POS_FIELD);
        if ("check".equals(mode)) {
            System.out.println((already ? "APPLIED" : "PENDING") + " pc_light " + cn.name);
            return already ? 0 : 1;
        }
        if (already) {
            Files.write(outPath, raw);
            System.out.println("ALREADY_APPLIED pc_light " + cn.name);
            return 0;
        }

        // Add @Shadow protected int age;
        if (!hasField(cn, "age")) {
            FieldNode fAge = new FieldNode(ACC_PROTECTED, "age", "I", null, null);
            AnnotationVisitor av = fAge.visitAnnotation("Lorg/spongepowered/asm/mixin/Shadow;", true);
            av.visitEnd();
            cn.fields.add(fAge);
        }
        // Add @Unique private long oalgo$lastLightPos;
        FieldNode fLast = new FieldNode(ACC_PRIVATE, PC_LAST_POS_FIELD, "J", null, null);
        AnnotationVisitor uav = fLast.visitAnnotation("Lorg/spongepowered/asm/mixin/Unique;", true);
        uav.visitEnd();
        cn.fields.add(fLast);

        // Initialize oalgo$lastLightPos = Long.MIN_VALUE before RETURN in <init>()V
        AbstractInsnNode retInsn = null;
        for (AbstractInsnNode n = ctor.instructions.getLast(); n != null; n = n.getPrevious()) {
            if (n.getOpcode() == RETURN) {
                retInsn = n;
                break;
            }
        }
        if (retInsn == null) {
            System.err.println("ERROR pc_light: missing RETURN in <init>");
            return 2;
        }
        InsnList initPatch = new InsnList();
        initPatch.add(new VarInsnNode(ALOAD, 0));
        initPatch.add(new LdcInsnNode(Long.MIN_VALUE));
        initPatch.add(new FieldInsnNode(PUTFIELD, cn.name, PC_LAST_POS_FIELD, "J"));
        ctor.instructions.insertBefore(retInsn, initPatch);

        // Rewrite particle_core_tickLightUpdate()V
        resetMethod(tick);
        InsnList il = tick.instructions;
        LabelNode lHasPos = new LabelNode();
        LabelNode lDoUpdate = new LabelNode();
        LabelNode lCacheMiss = new LabelNode();

        // BlockPos blockPos = ((BlockPosStorer) this).particle_core_getCachedPos();
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new TypeInsnNode(CHECKCAST, "me/fzzyhmstrs/particle_core/interfaces/BlockPosStorer"));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "me/fzzyhmstrs/particle_core/interfaces/BlockPosStorer",
            "particle_core_getCachedPos", "()Lnet/minecraft/core/BlockPos;", true));
        il.add(new VarInsnNode(ASTORE, 1));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new JumpInsnNode(IFNONNULL, lHasPos));
        il.add(new InsnNode(RETURN));

        il.add(lHasPos);
        il.add(new FrameNode(F_APPEND, 1, new Object[]{"net/minecraft/core/BlockPos"}, 0, null));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "asLong", "()J", false));
        il.add(new VarInsnNode(LSTORE, 2));

        // Always update if cachedLight == -1 OR age <= 1 OR (age & 3) == 0 OR pos changed
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, cn.name, "particle_core_cachedLight", "I"));
        il.add(new InsnNode(ICONST_M1));
        il.add(new JumpInsnNode(IF_ICMPEQ, lDoUpdate));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, cn.name, "age", "I"));
        il.add(new InsnNode(ICONST_1));
        il.add(new JumpInsnNode(IF_ICMPLE, lDoUpdate));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, cn.name, "age", "I"));
        il.add(new InsnNode(ICONST_3));
        il.add(new InsnNode(IAND));
        il.add(new JumpInsnNode(IFEQ, lDoUpdate));
        il.add(new VarInsnNode(LLOAD, 2));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, cn.name, PC_LAST_POS_FIELD, "J"));
        il.add(new InsnNode(LCMP));
        il.add(new JumpInsnNode(IFNE, lDoUpdate));
        il.add(new InsnNode(RETURN));

        il.add(lDoUpdate);
        il.add(new FrameNode(F_APPEND, 1, new Object[]{LONG}, 0, null));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(LLOAD, 2));
        il.add(new FieldInsnNode(PUTFIELD, cn.name, PC_LAST_POS_FIELD, "J"));

        // Check cachedLightMap BEFORE calling particle_core_getCachedState() (skips getBlockState on hit!)
        il.add(new MethodInsnNode(INVOKESTATIC, "net/minecraft/client/Minecraft",
            "getInstance", "()Lnet/minecraft/client/Minecraft;", false));
        il.add(new FieldInsnNode(GETFIELD, "net/minecraft/client/Minecraft",
            "particleEngine", "Lnet/minecraft/client/particle/ParticleEngine;"));
        il.add(new TypeInsnNode(CHECKCAST, "me/fzzyhmstrs/particle_core/interfaces/CachedLightProvider"));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "me/fzzyhmstrs/particle_core/interfaces/CachedLightProvider",
            "particle_core_getCache", "()Ljava/util/concurrent/ConcurrentHashMap;", true));
        il.add(new VarInsnNode(ASTORE, 4));

        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap",
            "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(CHECKCAST, "java/lang/Integer"));
        il.add(new VarInsnNode(ASTORE, 5));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new JumpInsnNode(IFNULL, lCacheMiss));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
        il.add(new FieldInsnNode(PUTFIELD, cn.name, "particle_core_cachedLight", "I"));
        il.add(new InsnNode(RETURN));

        il.add(lCacheMiss);
        il.add(new FrameNode(F_APPEND, 2,
            new Object[]{"java/util/concurrent/ConcurrentHashMap", "java/lang/Integer"}, 0, null));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new TypeInsnNode(CHECKCAST, "me/fzzyhmstrs/particle_core/interfaces/BlockPosStorer"));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "me/fzzyhmstrs/particle_core/interfaces/BlockPosStorer",
            "particle_core_getCachedState", "()Lnet/minecraft/world/level/block/state/BlockState;", true));
        il.add(new VarInsnNode(ASTORE, 6));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, cn.name, "level", "Lnet/minecraft/client/multiplayer/ClientLevel;"));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, cn.name, "getLightmap",
            "(Lnet/minecraft/world/level/BlockAndLightGetter;Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/core/BlockPos;)I",
            false));
        il.add(new VarInsnNode(ISTORE, 7));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ILOAD, 7));
        il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap",
            "putIfAbsent", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new InsnNode(POP));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ILOAD, 7));
        il.add(new FieldInsnNode(PUTFIELD, cn.name, "particle_core_cachedLight", "I"));
        il.add(new InsnNode(RETURN));

        byte[] out = writeAndVerify(cr, cn);
        Files.write(outPath, out);
        System.out.println("PATCHED pc_light " + cn.name + " (" + out.length + " B)");
        return 0;
    }

    // =========================================================================
    // 3. AE2-Suite: WcwtToolkitHand.isOverrideActive (cached AttachmentType)
    // =========================================================================
    private static int handleWcwt(String mode, byte[] raw, Path outPath) throws Exception {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode(ASM);
        cr.accept(cn, 0);

        MethodNode m = findMethod(cn, "isOverrideActive", WCWT_DESC);
        if (m == null) {
            System.err.println("ERROR ae2_wcwt: missing isOverrideActive");
            return 2;
        }
        if (!hasCall(m, WCWT_CLS, "isUnreadyOrSpectator", WCWT_DESC)
                || !hasCall(m, "com/lhy/wcwt/helpers/WcwtToolkitHotbarState", "isToolkitSelected", WCWT_DESC)) {
            System.err.println("ERROR ae2_wcwt: unexpected isOverrideActive structure");
            return 2;
        }

        boolean already = hasField(cn, WCWT_CACHE_FIELD)
            && hasCall(m, "net/minecraft/world/entity/player/Player", "hasData", "(L" + ATTACH_TYPE + ";)Z");

        if ("check".equals(mode)) {
            System.out.println((already ? "APPLIED" : "PENDING") + " ae2_wcwt " + cn.name);
            return already ? 0 : 1;
        }
        if (already) {
            Files.write(outPath, raw);
            System.out.println("ALREADY_APPLIED ae2_wcwt " + cn.name);
            return 0;
        }

        if (!hasField(cn, WCWT_CACHE_FIELD)) {
            cn.fields.add(new FieldNode(
                ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE,
                WCWT_CACHE_FIELD, "L" + ATTACH_TYPE + ";", null, null));
        }

        resetMethod(m);
        InsnList il = m.instructions;
        LabelNode lHasType = new LabelNode();
        LabelNode lFallbackSupplier = new LabelNode();
        LabelNode lCheckSelected = new LabelNode();
        LabelNode lFalse = new LabelNode();

        // if (player == null) return false;
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new JumpInsnNode(IFNULL, lFalse));

        // AttachmentType<?> type = oalgo$toolkitStateType;
        il.add(new FieldInsnNode(GETSTATIC, cn.name, WCWT_CACHE_FIELD, "L" + ATTACH_TYPE + ";"));
        il.add(new VarInsnNode(ASTORE, 1));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new JumpInsnNode(IFNONNULL, lHasType));

        // Cold path (runs once): resolve ModAttachments.TOOLKIT_STATE.get() and cache
        il.add(new FieldInsnNode(GETSTATIC, "com/lhy/wcwt/init/ModAttachments",
            "TOOLKIT_STATE", "Ljava/util/function/Supplier;"));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/function/Supplier",
            "get", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, ATTACH_TYPE));
        il.add(new VarInsnNode(ASTORE, 1));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new JumpInsnNode(IFNULL, lFallbackSupplier));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new FieldInsnNode(PUTSTATIC, cn.name, WCWT_CACHE_FIELD, "L" + ATTACH_TYPE + ";"));

        // Hot path: player.hasData(AttachmentType)
        il.add(lHasType);
        il.add(new FrameNode(F_APPEND, 1, new Object[]{ATTACH_TYPE}, 0, null));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player",
            "hasData", "(L" + ATTACH_TYPE + ";)Z", false));
        il.add(new JumpInsnNode(IFEQ, lFalse));
        il.add(new JumpInsnNode(GOTO, lCheckSelected));

        // Cold null-safe fallback (also keeps patch_swarm_v23_perf_wcwt_bettercombat_26_4.py --check PASS)
        il.add(lFallbackSupplier);
        il.add(new FrameNode(F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETSTATIC, "com/lhy/wcwt/init/ModAttachments",
            "TOOLKIT_STATE", "Ljava/util/function/Supplier;"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player",
            "hasData", "(Ljava/util/function/Supplier;)Z", false));
        il.add(new JumpInsnNode(IFEQ, lFalse));

        il.add(lCheckSelected);
        il.add(new FrameNode(F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKESTATIC, "com/lhy/wcwt/helpers/WcwtToolkitHotbarState",
            "isToolkitSelected", WCWT_DESC, false));
        il.add(new JumpInsnNode(IFEQ, lFalse));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, "net/minecraft/world/entity/player/Player",
            "containerMenu", "Lnet/minecraft/world/inventory/AbstractContainerMenu;"));
        il.add(new JumpInsnNode(IFNULL, lFalse));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, "net/minecraft/world/entity/player/Player",
            "containerMenu", "Lnet/minecraft/world/inventory/AbstractContainerMenu;"));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, "net/minecraft/world/entity/player/Player",
            "inventoryMenu", "Lnet/minecraft/world/inventory/InventoryMenu;"));
        il.add(new JumpInsnNode(IF_ACMPNE, lFalse));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKESTATIC, WCWT_CLS, "isUnreadyOrSpectator", WCWT_DESC, false));
        il.add(new JumpInsnNode(IFNE, lFalse));
        il.add(new InsnNode(ICONST_1));
        il.add(new InsnNode(IRETURN));

        il.add(lFalse);
        il.add(new FrameNode(F_CHOP, 1, null, 0, null));
        il.add(new InsnNode(ICONST_0));
        il.add(new InsnNode(IRETURN));

        byte[] out = writeAndVerify(cr, cn);
        Files.write(outPath, out);
        System.out.println("PATCHED ae2_wcwt " + cn.name + " (" + out.length + " B)");
        return 0;
    }

    // =========================================================================
    // 4. Titanium-Suite: DrawerRenderer.renderUpgrades (skip pushPose when empty)
    // =========================================================================
    private static int handleDrawerUpgrades(String mode, byte[] raw, Path outPath) throws Exception {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode(ASM);
        cr.accept(cn, 0);

        MethodNode m = findMethod(cn, "renderUpgrades", DRAWER_UPGRADES_DESC);
        if (m == null) {
            System.err.println("ERROR tit_drawer: missing renderUpgrades");
            return 2;
        }
        if (!hasCall(m, "com/buuz135/functionalstorage/block/tile/ControllableDrawerTile",
                "getStorageUpgrades", "()Lcom/hrznstudio/titanium/component/inventory/InventoryComponent;")
                || !hasCall(m, "com/buuz135/functionalstorage/block/tile/ControllableDrawerTile", "isVoid", "()Z")) {
            System.err.println("ERROR tit_drawer: unexpected renderUpgrades structure");
            return 2;
        }

        boolean already = hasField(cn, DRAWER_VOID_MAT_FIELD) && hasField(cn, DRAWER_VOID_STACK_FIELD);
        if ("check".equals(mode)) {
            System.out.println((already ? "APPLIED" : "PENDING") + " tit_drawer " + cn.name);
            return already ? 0 : 1;
        }
        if (already) {
            Files.write(outPath, raw);
            System.out.println("ALREADY_APPLIED tit_drawer " + cn.name);
            return 0;
        }

        if (!hasField(cn, DRAWER_VOID_MAT_FIELD)) {
            cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC,
                DRAWER_VOID_MAT_FIELD, "Lorg/joml/Matrix4f;", null, null));
        }
        if (!hasField(cn, DRAWER_VOID_STACK_FIELD)) {
            cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC,
                DRAWER_VOID_STACK_FIELD, "Lnet/minecraft/world/item/ItemStack;", null, null));
        }

        final String POSE_STACK = "com/mojang/blaze3d/vertex/PoseStack";
        final String COLLECTOR = "net/minecraft/client/renderer/SubmitNodeCollector";
        final String TILE = "com/buuz135/functionalstorage/block/tile/ControllableDrawerTile";
        final String OPTIONS = TILE + "$DrawerOptions";
        final String ACTION = "com/buuz135/functionalstorage/item/ConfigurationToolItem$ConfigurationAction";
        final String INV = "com/hrznstudio/titanium/component/inventory/InventoryComponent";
        final String ITEM_STACK = "net/minecraft/world/item/ItemStack";
        final String ITEM_STATE = "net/minecraft/client/renderer/item/ItemStackRenderState";
        final String RESOLVER = "net/minecraft/client/renderer/item/ItemModelResolver";
        final String MINECRAFT = "net/minecraft/client/Minecraft";

        Object[] baseLocals = new Object[]{POSE_STACK, COLLECTOR, INTEGER, TILE};

        resetMethod(m);
        InsnList il = m.instructions;
        LabelNode lScanLoop = new LabelNode();
        LabelNode lFoundUpgrade = new LabelNode();
        LabelNode lRenderLoop = new LabelNode();
        LabelNode lNextUpgrade = new LabelNode();
        LabelNode lEndUpgrades = new LabelNode();
        LabelNode lCheckVoid = new LabelNode();
        LabelNode lHasVoidMat = new LabelNode();
        LabelNode lHasVoidStack = new LabelNode();
        LabelNode lRet = new LabelNode();

        // if (tile.getDrawerOptions().isActive(TOGGLE_UPGRADES))
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, TILE, "getDrawerOptions", "()L" + OPTIONS + ";", false));
        il.add(new FieldInsnNode(GETSTATIC, ACTION, "TOGGLE_UPGRADES", "L" + ACTION + ";"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, OPTIONS, "isActive", "(L" + ACTION + ";)Z", false));
        il.add(new JumpInsnNode(IFEQ, lCheckVoid));

        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, TILE, "getStorageUpgrades", "()L" + INV + ";", false));
        il.add(new VarInsnNode(ASTORE, 4));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new JumpInsnNode(IFNULL, lCheckVoid));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, INV, "getSlots", "()I", false));
        il.add(new VarInsnNode(ISTORE, 5));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new JumpInsnNode(IFLE, lCheckVoid));

        // Scan for first non-empty upgrade slot BEFORE PoseStack.pushPose()!
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 6));

        il.add(lScanLoop);
        il.add(new FrameNode(F_APPEND, 3, new Object[]{INV, INTEGER, INTEGER}, 0, null));
        il.add(new VarInsnNode(ILOAD, 6));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new JumpInsnNode(IF_ICMPGE, lCheckVoid));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new VarInsnNode(ILOAD, 6));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, INV, "getAmountAsInt", "(I)I", false));
        il.add(new JumpInsnNode(IFGT, lFoundUpgrade));
        il.add(new IincInsnNode(6, 1));
        il.add(new JumpInsnNode(GOTO, lScanLoop));

        il.add(lFoundUpgrade);
        il.add(new FrameNode(F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, POSE_STACK, "pushPose", "()V", false));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new LdcInsnNode(0.031d));
        il.add(new LdcInsnNode(0.03099999949336052d));
        il.add(new LdcInsnNode(0.0295d));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, POSE_STACK, "translate", "(DDD)V", false));
        il.add(new MethodInsnNode(INVOKESTATIC, MINECRAFT, "getInstance", "()L" + MINECRAFT + ";", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, MINECRAFT, "getItemModelResolver", "()L" + RESOLVER + ";", false));
        il.add(new VarInsnNode(ASTORE, 7));

        il.add(lRenderLoop);
        il.add(new FrameNode(F_APPEND, 1, new Object[]{RESOLVER}, 0, null));
        il.add(new VarInsnNode(ILOAD, 6));
        il.add(new VarInsnNode(ILOAD, 5));
        il.add(new JumpInsnNode(IF_ICMPGE, lEndUpgrades));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new VarInsnNode(ILOAD, 6));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, INV, "getAmountAsInt", "(I)I", false));
        il.add(new JumpInsnNode(IFLE, lNextUpgrade));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new VarInsnNode(ILOAD, 6));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, INV, "getStackInSlot", "(I)L" + ITEM_STACK + ";", false));
        il.add(new VarInsnNode(ASTORE, 8));
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(IFNE, lNextUpgrade));

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, POSE_STACK, "pushPose", "()V", false));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new LdcInsnNode(0.0625f));
        il.add(new LdcInsnNode(0.0625f));
        il.add(new LdcInsnNode(0.0625f));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, POSE_STACK, "scale", "(FFF)V", false));
        il.add(new TypeInsnNode(NEW, ITEM_STATE));
        il.add(new InsnNode(DUP));
        il.add(new MethodInsnNode(INVOKESPECIAL, ITEM_STATE, "<init>", "()V", false));
        il.add(new VarInsnNode(ASTORE, 9));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new VarInsnNode(ALOAD, 9));
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new FieldInsnNode(GETSTATIC, "net/minecraft/world/item/ItemDisplayContext",
            "NONE", "Lnet/minecraft/world/item/ItemDisplayContext;"));
        il.add(new InsnNode(ACONST_NULL));
        il.add(new InsnNode(ACONST_NULL));
        il.add(new InsnNode(ICONST_0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, RESOLVER, "updateForTopItem",
            "(L" + ITEM_STATE + ";L" + ITEM_STACK + ";Lnet/minecraft/world/item/ItemDisplayContext;"
            + "Lnet/minecraft/world/level/Level;Lnet/minecraft/world/entity/ItemOwner;I)V", false));
        il.add(new VarInsnNode(ALOAD, 9));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ILOAD, 2));
        il.add(new FieldInsnNode(GETSTATIC, "net/minecraft/client/renderer/texture/OverlayTexture", "NO_OVERLAY", "I"));
        il.add(new InsnNode(ICONST_0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ITEM_STATE, "submit",
            "(L" + POSE_STACK + ";L" + COLLECTOR + ";III)V", false));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, POSE_STACK, "popPose", "()V", false));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new LdcInsnNode(0.0625f));
        il.add(new InsnNode(FCONST_0));
        il.add(new InsnNode(FCONST_0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, POSE_STACK, "translate", "(FFF)V", false));

        il.add(lNextUpgrade);
        il.add(new FrameNode(F_SAME, 0, null, 0, null));
        il.add(new IincInsnNode(6, 1));
        il.add(new JumpInsnNode(GOTO, lRenderLoop));

        il.add(lEndUpgrades);
        il.add(new FrameNode(F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, POSE_STACK, "popPose", "()V", false));

        // Void upgrade icon (cached Matrix4f + ItemStack)
        il.add(lCheckVoid);
        il.add(new FrameNode(F_FULL, baseLocals.length, baseLocals, 0, new Object[0]));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, TILE, "isVoid", "()Z", false));
        il.add(new JumpInsnNode(IFEQ, lRet));

        il.add(new FieldInsnNode(GETSTATIC, cn.name, DRAWER_VOID_MAT_FIELD, "Lorg/joml/Matrix4f;"));
        il.add(new VarInsnNode(ASTORE, 4));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new JumpInsnNode(IFNONNULL, lHasVoidMat));
        il.add(new TypeInsnNode(NEW, "org/joml/Vector3f"));
        il.add(new InsnNode(DUP));
        il.add(new LdcInsnNode(0.969f));
        il.add(new LdcInsnNode(0.031f));
        il.add(new LdcInsnNode(0.0293125f));
        il.add(new MethodInsnNode(INVOKESPECIAL, "org/joml/Vector3f", "<init>", "(FFF)V", false));
        il.add(new TypeInsnNode(NEW, "org/joml/Vector3f"));
        il.add(new InsnNode(DUP));
        il.add(new InsnNode(FCONST_0));
        il.add(new MethodInsnNode(INVOKESPECIAL, "org/joml/Vector3f", "<init>", "(F)V", false));
        il.add(new LdcInsnNode(0.0625f));
        il.add(new MethodInsnNode(INVOKESTATIC, "com/buuz135/functionalstorage/util/MathUtils",
            "createTransformMatrix", "(Lorg/joml/Vector3f;Lorg/joml/Vector3f;F)Lorg/joml/Matrix4f;", false));
        il.add(new VarInsnNode(ASTORE, 4));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new FieldInsnNode(PUTSTATIC, cn.name, DRAWER_VOID_MAT_FIELD, "Lorg/joml/Matrix4f;"));

        il.add(lHasVoidMat);
        il.add(new FrameNode(F_APPEND, 1, new Object[]{"org/joml/Matrix4f"}, 0, null));
        il.add(new FieldInsnNode(GETSTATIC, cn.name, DRAWER_VOID_STACK_FIELD, "L" + ITEM_STACK + ";"));
        il.add(new VarInsnNode(ASTORE, 5));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new JumpInsnNode(IFNONNULL, lHasVoidStack));
        il.add(new TypeInsnNode(NEW, ITEM_STACK));
        il.add(new InsnNode(DUP));
        il.add(new FieldInsnNode(GETSTATIC, "com/buuz135/functionalstorage/FunctionalStorage",
            "VOID_UPGRADE", "Lnet/neoforged/neoforge/registries/DeferredHolder;"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "net/neoforged/neoforge/registries/DeferredHolder",
            "get", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(CHECKCAST, "net/minecraft/world/level/ItemLike"));
        il.add(new MethodInsnNode(INVOKESPECIAL, ITEM_STACK, "<init>", "(Lnet/minecraft/world/level/ItemLike;)V", false));
        il.add(new VarInsnNode(ASTORE, 5));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new FieldInsnNode(PUTSTATIC, cn.name, DRAWER_VOID_STACK_FIELD, "L" + ITEM_STACK + ";"));

        il.add(lHasVoidStack);
        il.add(new FrameNode(F_APPEND, 1, new Object[]{ITEM_STACK}, 0, null));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, POSE_STACK, "pushPose", "()V", false));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, POSE_STACK, "mulPose", "(Lorg/joml/Matrix4fc;)V", false));
        il.add(new TypeInsnNode(NEW, ITEM_STATE));
        il.add(new InsnNode(DUP));
        il.add(new MethodInsnNode(INVOKESPECIAL, ITEM_STATE, "<init>", "()V", false));
        il.add(new VarInsnNode(ASTORE, 6));
        il.add(new MethodInsnNode(INVOKESTATIC, MINECRAFT, "getInstance", "()L" + MINECRAFT + ";", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, MINECRAFT, "getItemModelResolver", "()L" + RESOLVER + ";", false));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new FieldInsnNode(GETSTATIC, "net/minecraft/world/item/ItemDisplayContext",
            "NONE", "Lnet/minecraft/world/item/ItemDisplayContext;"));
        il.add(new InsnNode(ACONST_NULL));
        il.add(new InsnNode(ACONST_NULL));
        il.add(new InsnNode(ICONST_0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, RESOLVER, "updateForTopItem",
            "(L" + ITEM_STATE + ";L" + ITEM_STACK + ";Lnet/minecraft/world/item/ItemDisplayContext;"
            + "Lnet/minecraft/world/level/Level;Lnet/minecraft/world/entity/ItemOwner;I)V", false));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ILOAD, 2));
        il.add(new FieldInsnNode(GETSTATIC, "net/minecraft/client/renderer/texture/OverlayTexture", "NO_OVERLAY", "I"));
        il.add(new InsnNode(ICONST_0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, ITEM_STATE, "submit",
            "(L" + POSE_STACK + ";L" + COLLECTOR + ";III)V", false));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, POSE_STACK, "popPose", "()V", false));

        il.add(lRet);
        il.add(new FrameNode(F_FULL, baseLocals.length, baseLocals, 0, new Object[0]));
        il.add(new InsnNode(RETURN));

        byte[] out = writeAndVerify(cr, cn);
        Files.write(outPath, out);
        System.out.println("PATCHED tit_drawer " + cn.name + " (" + out.length + " B)");
        return 0;
    }

    // =========================================================================
    // Synthetic class generator for standalone --self-test (zero external JARs)
    // =========================================================================
    private static void generateFixtures(Path dir, boolean negativeBroken) throws Exception {
        // 1A. BaseWaterfallParticle
        {
            ClassNode cn = new ClassNode(ASM);
            cn.version = V21;
            cn.access = ACC_PUBLIC | ACC_ABSTRACT | ACC_SUPER;
            cn.name = WATERFALL_CLS;
            cn.superName = "net/minecraft/client/particle/SingleQuadParticle";
            cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_FINAL, "pos",
                "Lnet/minecraft/core/BlockPos$MutableBlockPos;", null, null));
            MethodNode ctor = new MethodNode(ACC_PROTECTED, "<init>", WATERFALL_INIT_DESC, null, null);
            ctor.instructions.add(new VarInsnNode(ALOAD, 0));
            ctor.instructions.add(new VarInsnNode(ALOAD, 1));
            ctor.instructions.add(new VarInsnNode(DLOAD, 2));
            ctor.instructions.add(new VarInsnNode(DLOAD, 4));
            ctor.instructions.add(new VarInsnNode(DLOAD, 6));
            ctor.instructions.add(new VarInsnNode(DLOAD, 8));
            ctor.instructions.add(new VarInsnNode(DLOAD, 10));
            ctor.instructions.add(new VarInsnNode(DLOAD, 12));
            ctor.instructions.add(new VarInsnNode(ALOAD, 15));
            ctor.instructions.add(new MethodInsnNode(INVOKESPECIAL,
                "net/minecraft/client/particle/SingleQuadParticle", "<init>",
                "(Lnet/minecraft/client/multiplayer/ClientLevel;DDDDDDLnet/minecraft/client/renderer/texture/TextureAtlasSprite;)V",
                false));
            ctor.instructions.add(new InsnNode(RETURN));
            cn.methods.add(ctor);
            if (!negativeBroken) {
                MethodNode tick = new MethodNode(ACC_PUBLIC, "tick", "()V", null, null);
                tick.instructions.add(new VarInsnNode(ALOAD, 0));
                tick.instructions.add(new MethodInsnNode(INVOKESPECIAL,
                    "net/minecraft/client/particle/SingleQuadParticle", "tick", "()V", false));
                tick.instructions.add(new InsnNode(RETURN));
                cn.methods.add(tick);
            }
            ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            cn.accept(cw);
            Files.write(dir.resolve("fzzy_waterfall.class"), cw.toByteArray());
        }
        // 1B. ChestBlockEntityTicker
        {
            ClassNode cn = new ClassNode(ASM);
            cn.version = V21;
            cn.access = ACC_PUBLIC | ACC_SUPER;
            cn.name = CHEST_CLS;
            cn.superName = "einstein/subtle_effects/ticking/tickers/BlockPosTicker";
            cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, "CHEST_TICKERS",
                "Ljava/util/Map;", null, null));
            MethodNode m = new MethodNode(ACC_PUBLIC | ACC_STATIC, "trySpawn", CHEST_TRYSPAWN_DESC, null, null);
            m.instructions.add(new VarInsnNode(ALOAD, 0));
            m.instructions.add(new VarInsnNode(ALOAD, 1));
            m.instructions.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/level/Level",
                "getBlockEntity", "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/entity/BlockEntity;", false));
            m.instructions.add(new InsnNode(POP));
            m.instructions.add(new FieldInsnNode(GETSTATIC, CHEST_CLS, "CHEST_TICKERS", "Ljava/util/Map;"));
            m.instructions.add(new VarInsnNode(ALOAD, 1));
            m.instructions.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "containsKey", "(Ljava/lang/Object;)Z", true));
            m.instructions.add(new InsnNode(POP));
            m.instructions.add(new InsnNode(RETURN));
            cn.methods.add(m);
            ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            cn.accept(cw);
            Files.write(dir.resolve("fzzy_chest.class"), cw.toByteArray());
        }
        // 2. ParticleBrightnessCacheMixin
        {
            ClassNode cn = new ClassNode(ASM);
            cn.version = V25;
            cn.access = ACC_PUBLIC | ACC_SUPER;
            cn.name = PC_MIXIN_CLS;
            cn.superName = "java/lang/Object";
            cn.fields.add(new FieldNode(ACC_PROTECTED, "level",
                "Lnet/minecraft/client/multiplayer/ClientLevel;", null, null));
            cn.fields.add(new FieldNode(ACC_PRIVATE, "particle_core_cachedLight", "I", null, null));
            MethodNode ctor = new MethodNode(ACC_PUBLIC, "<init>", "()V", null, null);
            ctor.instructions.add(new VarInsnNode(ALOAD, 0));
            ctor.instructions.add(new MethodInsnNode(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
            ctor.instructions.add(new VarInsnNode(ALOAD, 0));
            ctor.instructions.add(new InsnNode(ICONST_M1));
            ctor.instructions.add(new FieldInsnNode(PUTFIELD, PC_MIXIN_CLS, "particle_core_cachedLight", "I"));
            ctor.instructions.add(new InsnNode(RETURN));
            cn.methods.add(ctor);
            MethodNode tick = new MethodNode(ACC_PUBLIC, "particle_core_tickLightUpdate", "()V", null, null);
            tick.instructions.add(new InsnNode(RETURN));
            cn.methods.add(tick);
            MethodNode lm = new MethodNode(ACC_PRIVATE, "getLightmap",
                "(Lnet/minecraft/world/level/BlockAndLightGetter;Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/core/BlockPos;)I",
                null, null);
            lm.instructions.add(new InsnNode(ICONST_0));
            lm.instructions.add(new InsnNode(IRETURN));
            cn.methods.add(lm);
            ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            cn.accept(cw);
            Files.write(dir.resolve("pc_light.class"), cw.toByteArray());
        }
        // 3. WcwtToolkitHand
        {
            ClassNode cn = new ClassNode(ASM);
            cn.version = V21;
            cn.access = ACC_PUBLIC | ACC_FINAL | ACC_SUPER;
            cn.name = WCWT_CLS;
            cn.superName = "java/lang/Object";
            MethodNode m = new MethodNode(ACC_PUBLIC | ACC_STATIC, "isOverrideActive", WCWT_DESC, null, null);
            m.instructions.add(new VarInsnNode(ALOAD, 0));
            m.instructions.add(new MethodInsnNode(INVOKESTATIC, "com/lhy/wcwt/helpers/WcwtToolkitHotbarState",
                "isToolkitSelected", WCWT_DESC, false));
            m.instructions.add(new InsnNode(POP));
            m.instructions.add(new VarInsnNode(ALOAD, 0));
            m.instructions.add(new MethodInsnNode(INVOKESTATIC, WCWT_CLS, "isUnreadyOrSpectator", WCWT_DESC, false));
            m.instructions.add(new InsnNode(IRETURN));
            cn.methods.add(m);
            ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            cn.accept(cw);
            Files.write(dir.resolve("ae2_wcwt.class"), cw.toByteArray());
        }
        // 4. DrawerRenderer
        {
            ClassNode cn = new ClassNode(ASM);
            cn.version = V21;
            cn.access = ACC_PUBLIC | ACC_SUPER;
            cn.name = DRAWER_CLS;
            cn.superName = "com/buuz135/functionalstorage/client/BaseDrawerRenderer";
            MethodNode m = new MethodNode(ACC_PUBLIC | ACC_STATIC, "renderUpgrades", DRAWER_UPGRADES_DESC, null, null);
            m.instructions.add(new VarInsnNode(ALOAD, 3));
            m.instructions.add(new MethodInsnNode(INVOKEVIRTUAL,
                "com/buuz135/functionalstorage/block/tile/ControllableDrawerTile",
                "getStorageUpgrades", "()Lcom/hrznstudio/titanium/component/inventory/InventoryComponent;", false));
            m.instructions.add(new InsnNode(POP));
            m.instructions.add(new VarInsnNode(ALOAD, 3));
            m.instructions.add(new MethodInsnNode(INVOKEVIRTUAL,
                "com/buuz135/functionalstorage/block/tile/ControllableDrawerTile", "isVoid", "()Z", false));
            m.instructions.add(new InsnNode(POP));
            m.instructions.add(new InsnNode(RETURN));
            cn.methods.add(m);
            ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            cn.accept(cw);
            Files.write(dir.resolve("tit_drawer.class"), cw.toByteArray());
        }
    }

    public static void main(String[] args) throws Exception {
        if (args.length >= 2 && "gen-fixtures".equals(args[0])) {
            boolean broken = args.length >= 3 && "broken".equals(args[2]);
            generateFixtures(Path.of(args[1]), broken);
            System.exit(0);
        }
        if (args.length < 3) {
            System.err.println("Usage: <tag> <check|apply> <in.class> [out.class]");
            System.exit(2);
        }
        String tag = args[0];
        String mode = args[1];
        byte[] raw = Files.readAllBytes(Path.of(args[2]));
        Path outPath = args.length > 3 ? Path.of(args[3]) : null;
        int rc = switch (tag) {
            case "fzzy_waterfall" -> handleWaterfall(mode, raw, outPath);
            case "fzzy_chest" -> handleChest(mode, raw, outPath);
            case "pc_light" -> handleParticleCoreLight(mode, raw, outPath);
            case "ae2_wcwt" -> handleWcwt(mode, raw, outPath);
            case "tit_drawer" -> handleDrawerUpgrades(mode, raw, outPath);
            default -> {
                System.err.println("Unknown tag: " + tag);
                yield 2;
            }
        };
        System.exit(rc);
    }
}
"""


def compile_helper(tmp_dir: Path, asm_cp: str, javac: str) -> str:
    src = tmp_dir / "PatchSparkParticlesMisc.java"
    src.write_text(ASM_JAVA_SRC, encoding="utf-8")
    res = subprocess.run(
        [javac, "-cp", asm_cp, "-d", str(tmp_dir), str(src)],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stderr}")
    return f"{tmp_dir}{os.pathsep}{asm_cp}"


def run_transform(
    java: str, cp: str, tmp_dir: Path, tag: str, mode: str, raw: bytes
) -> tuple[int, bytes]:
    in_file = tmp_dir / f"{tag}_in.class"
    out_file = tmp_dir / f"{tag}_out.class"
    in_file.write_bytes(raw)
    if out_file.exists():
        out_file.unlink()
    cmd = [java, "-cp", cp, "PatchSparkParticlesMisc", tag, mode, str(in_file)]
    if mode == "apply":
        cmd.append(str(out_file))
    res = subprocess.run(cmd, capture_output=True, text=True)
    for stream in (res.stdout, res.stderr):
        text = (stream or "").strip()
        if text:
            print(text, file=sys.stderr if stream is res.stderr else sys.stdout)
    if res.returncode != 0:
        return res.returncode, raw
    return 0, out_file.read_bytes() if mode == "apply" else raw


def rewrite_jar_safe(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_jar = jar_path.with_name(jar_path.name + ".spark_tmp")
    if tmp_jar.exists():
        tmp_jar.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_jar, "w") as zout:
            seen: set[str] = set()
            for info in zin.infolist():
                if is_signature_entry(info.filename):
                    continue
                if info.filename in seen:
                    raise RuntimeError(f"Duplicate ZIP entry in {jar_path.name}: {info.filename}")
                seen.add(info.filename)
                fn_low = info.filename.lower()
                if info.filename in replacements:
                    ni = zipfile.ZipInfo(info.filename, date_time=FIXED_ZIP_TIME)
                    ni.compress_type = zipfile.ZIP_DEFLATED
                    ni.external_attr = info.external_attr
                    zout.writestr(ni, replacements[info.filename], compress_type=zipfile.ZIP_DEFLATED, compresslevel=6)
                else:
                    data = zin.read(info.filename)
                    out_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                    out_info.external_attr = info.external_attr
                    out_info.create_system = info.create_system
                    out_info.comment = info.comment
                    if info.is_dir() or (fn_low.startswith("meta-inf/jarjar/") and fn_low.endswith(".jar")):
                        out_info.compress_type = zipfile.ZIP_STORED
                    else:
                        out_info.compress_type = info.compress_type
                    write_zip_entry(zout, out_info, data)
        verify_zip_integrity(tmp_jar)
        atomic_replace(tmp_jar, jar_path)
    finally:
        if tmp_jar.exists():
            try:
                tmp_jar.unlink()
            except OSError:
                pass


def detect_targets_for_jar(jar_path: Path, names: set[str]) -> list[tuple[str, str]]:
    if jar_path.name in TARGETS_BY_JAR:
        return list(TARGETS_BY_JAR[jar_path.name])
    # Fallback by class presence (supports renamed copies in tests)
    return [(tag, cls) for tag, cls in ALL_TARGET_CLASSES if cls in names]


def collect_jars(paths: list[str], mods_dir: str | None) -> list[Path]:
    raw_paths: list[Path] = []
    if mods_dir:
        raw_paths.append(Path(mods_dir))
    raw_paths.extend(Path(p) for p in paths)

    found: list[Path] = []
    seen: set[Path] = set()
    for p in raw_paths:
        if p.is_file():
            rp = p.resolve()
            if rp not in seen:
                seen.add(rp)
                found.append(rp)
        elif p.is_dir():
            for jar_name in sorted(TARGETS_BY_JAR):
                cand = p / jar_name
                if cand.is_file():
                    rp = cand.resolve()
                    if rp not in seen:
                        seen.add(rp)
                        found.append(rp)
        else:
            raise FileNotFoundError(f"Path not found: {p}")
    return found


def process_jar(jar_path: Path, mode: str, java: str, cp: str, tmp_dir: Path) -> int:
    if not jar_path.is_file():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 2
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        targets = detect_targets_for_jar(jar_path, names)
        if not targets:
            print(f"ERROR: No known target classes found in {jar_path}", file=sys.stderr)
            return 2
        missing = [cls for _, cls in targets if cls not in names]
        if missing:
            print(f"ERROR: Missing target classes in {jar_path.name}: {missing}", file=sys.stderr)
            return 2
        raw_map = {cls: zf.read(cls) for _, cls in targets}

    overall_rc = 0
    replacements: dict[str, bytes] = {}
    for tag, cls in targets:
        rc, out_bytes = run_transform(java, cp, tmp_dir, tag, mode, raw_map[cls])
        if rc == 2:
            return 2
        if rc > overall_rc:
            overall_rc = rc
        if mode == "apply" and rc == 0 and out_bytes != raw_map[cls]:
            replacements[cls] = out_bytes

    if mode == "apply" and overall_rc == 0 and replacements:
        rewrite_jar_safe(jar_path, replacements)
        print(f"WROTE {len(replacements)} class(es) -> {jar_path.name}")
    return overall_rc


def inspect_jar_invariants(jar_path: Path) -> tuple[str | None, int, int, int, int]:
    with zipfile.ZipFile(jar_path, "r") as zf:
        bad = zf.testzip()
        infos = zf.infolist()
        dups = len(infos) - len({i.filename for i in infos})
        sigs = sum(1 for i in infos if is_signature_entry(i.filename))
        bad_jij = sum(
            1
            for i in infos
            if i.filename.lower().startswith("meta-inf/jarjar/")
            and i.filename.lower().endswith(".jar")
            and i.compress_type != zipfile.ZIP_STORED
        )
        max_major = 0
        for i in infos:
            if i.filename.endswith(".class"):
                data = zf.read(i.filename)
                if len(data) >= 8 and data[:4] == b"\xca\xfe\xba\xbe":
                    major = struct.unpack(">H", data[6:8])[0]
                    if major > max_major:
                        max_major = major
    return bad, dups, sigs, bad_jij, max_major


def run_self_test(asm_cp: str, javac: str, java: str) -> int:
    with tempfile.TemporaryDirectory(prefix="spark_particles_selftest_") as td:
        tdir = Path(td)
        cp = compile_helper(tdir, asm_cp, javac)
        fix_dir = tdir / "fixtures"
        fix_dir.mkdir()
        res = subprocess.run(
            [java, "-cp", cp, "PatchSparkParticlesMisc", "gen-fixtures", str(fix_dir)],
            capture_output=True,
            text=True,
            check=True,
        )

        # Build 4 synthetic JARs (include JiJ ZIP_STORED entry & stale .SF signature on first jar)
        jar_dir = tdir / "mods"
        jar_dir.mkdir()
        jar_dir_b = tdir / "mods_b"
        jar_dir_b.mkdir()
        for jar_name, entries in TARGETS_BY_JAR.items():
            for dst_root in (jar_dir, jar_dir_b):
                jp = dst_root / jar_name
                with zipfile.ZipFile(jp, "w") as zf:
                    for tag, cls in entries:
                        zf.writestr(cls, (fix_dir / f"{tag}.class").read_bytes(), compress_type=zipfile.ZIP_DEFLATED)
                    jij = zipfile.ZipInfo("META-INF/jarjar/dummy-jij.jar", date_time=FIXED_ZIP_TIME)
                    jij.compress_type = zipfile.ZIP_STORED
                    zf.writestr(jij, b"PK\x05\x06" + b"\x00" * 18)
                    zf.writestr("META-INF/TEST.SF", b"Signature-Version: 1.0\n")

        # Pre-check must return 1 for all 4 jars
        pre_rcs = [process_jar(jar_dir / j, "check", java, cp, tdir) for j in sorted(TARGETS_BY_JAR)]
        if any(rc != 1 for rc in pre_rcs):
            print(f"SELFTEST FAIL: expected all pre-check=1, got {pre_rcs}", file=sys.stderr)
            return 2

        # Apply #1 on mods and mods_b (determinism check)
        for j in sorted(TARGETS_BY_JAR):
            if process_jar(jar_dir / j, "apply", java, cp, tdir) != 0:
                print(f"SELFTEST FAIL: apply #1 failed on {j}", file=sys.stderr)
                return 2
            if process_jar(jar_dir_b / j, "apply", java, cp, tdir) != 0:
                print(f"SELFTEST FAIL: apply #1 (det copy) failed on {j}", file=sys.stderr)
                return 2

        sha_after_1 = {j: sha256_file(jar_dir / j) for j in sorted(TARGETS_BY_JAR)}
        sha_det = {j: sha256_file(jar_dir_b / j) for j in sorted(TARGETS_BY_JAR)}
        det_ok = sha_after_1 == sha_det

        # Post-check must return 0 for all 4 jars
        post_rcs = [process_jar(jar_dir / j, "check", java, cp, tdir) for j in sorted(TARGETS_BY_JAR)]
        if any(rc != 0 for rc in post_rcs):
            print(f"SELFTEST FAIL: expected all post-check=0, got {post_rcs}", file=sys.stderr)
            return 2

        # Apply #2 (idempotency check)
        for j in sorted(TARGETS_BY_JAR):
            if process_jar(jar_dir / j, "apply", java, cp, tdir) != 0:
                print(f"SELFTEST FAIL: apply #2 failed on {j}", file=sys.stderr)
                return 2
        sha_after_2 = {j: sha256_file(jar_dir / j) for j in sorted(TARGETS_BY_JAR)}
        idem_ok = sha_after_1 == sha_after_2

        # Negative control: broken fixture missing BaseWaterfallParticle.tick -> rc == 2
        neg_dir = tdir / "neg_fix"
        neg_dir.mkdir()
        subprocess.run(
            [java, "-cp", cp, "PatchSparkParticlesMisc", "gen-fixtures", str(neg_dir), "broken"],
            capture_output=True,
            text=True,
            check=True,
        )
        neg_jar = tdir / "Fzzy-Effects-Suite-26.4.jar"
        with zipfile.ZipFile(neg_jar, "w") as zf:
            for tag, cls in TARGETS_BY_JAR["Fzzy-Effects-Suite-26.4.jar"]:
                zf.writestr(cls, (neg_dir / f"{tag}.class").read_bytes())
        neg_rc = process_jar(neg_jar, "check", java, cp, tdir)

        # Inspect ZIP & classfile invariants on all 4 patched synthetic jars
        max_major = 0
        total_dups = total_sigs = total_bad_jij = 0
        bad_zip = None
        for j in sorted(TARGETS_BY_JAR):
            bad, dups, sigs, bad_jij, major = inspect_jar_invariants(jar_dir / j)
            if bad is not None:
                bad_zip = f"{j}:{bad}"
            total_dups += dups
            total_sigs += sigs
            total_bad_jij += bad_jij
            max_major = max(max_major, major)

        ok = (
            det_ok
            and idem_ok
            and neg_rc == 2
            and bad_zip is None
            and total_dups == 0
            and total_sigs == 0
            and total_bad_jij == 0
            and max_major <= 69
        )
        print(
            f"SELFTEST {'PASS' if ok else 'FAIL'} pre={pre_rcs} post={post_rcs} "
            f"IDEM={idem_ok} DET={det_ok} NEG_RC={neg_rc} bad_zip={bad_zip} "
            f"dups={total_dups} sigs={total_sigs} bad_jij={total_bad_jij} major={max_major}"
        )
        return 0 if ok else 2


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Check if patches are present (read-only; exit 0=ok, 1=pending)")
    mode.add_argument("--apply", action="store_true", help="Apply patches in place (idempotent)")
    mode.add_argument("--self-test", action="store_true", help="Run standalone synthetic self-test")
    ap.add_argument("--mods", default=None, help="Directory containing target suite JARs")
    ap.add_argument("--asm-dir", default=None, help="Optional folder containing OW2 ASM 9 JARs")
    ap.add_argument("targets", nargs="*", help="One or more JAR paths or mods directories")
    args = ap.parse_args()

    try:
        asm_cp = find_asm_classpath(args.asm_dir)
        javac, java = find_java_tools()
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    if args.self_test:
        return run_self_test(asm_cp, javac, java)

    if not args.targets and not args.mods:
        ap.error("Provide at least one JAR path, directory, or --mods <dir>")

    try:
        jars = collect_jars(args.targets, args.mods)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    if not jars:
        print("ERROR: No target suite JARs found in the given path(s)", file=sys.stderr)
        return 2

    try:
        with tempfile.TemporaryDirectory(prefix="spark_particles_") as td:
            tdir = Path(td)
            cp = compile_helper(tdir, asm_cp, javac)
            action = "apply" if args.apply else "check"
            rc = 0
            for jar_path in jars:
                r = process_jar(jar_path, action, java, cp, tdir)
                if r == 2:
                    return 2
                if r > rc:
                    rc = r
            return rc
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
