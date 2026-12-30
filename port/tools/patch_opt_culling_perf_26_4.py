#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x + asset patcher for Slice 5 culling/perf mods (MC 26.4 / NeoForge 26.4).

Targets (all three JARs live in the --mods directory):
  moreculling-neoforge-26.4-1.10.0-beta.1.jar
    - ca/fxco/moreculling/mixin/renderers/PaintingRenderer_faceCullingMixin:
      * moreculling$getPaintingPos (void @Inject): early-return when !MoreCulling.CONFIG.paintingCulling
        so BlockPos[][] is not allocated every frame while paintingCulling=false.
      * moreculling$getPaintingPos (BlockPos @WrapOperation): skip getBlockPoses() write when
        !MoreCulling.CONFIG.paintingCulling or when the array is null.
    - ca/fxco/moreculling/utils/CullingUtils:
      * Cache Optional.of(Boolean.TRUE) / Optional.of(Boolean.FALSE) in static final fields
        OALGO_OPT_TRUE / OALGO_OPT_FALSE across shouldDrawFaceCheck/Gap/Depth/Random.
      * Reuse ThreadLocal<BlockPos.MutableBlockPos> via oalgo$mutPos() instead of BlockPos.relative(...)
        in shouldDrawFaceCheck, shouldDrawFaceGap, shouldDrawFaceDepth, shouldCullBack (also replacing
        Math.floor with Mth.floor), and shouldCullPaintingBack.
      * isSignTextEmpty: indexed loop + CommonComponents.EMPTY / PlainTextContents.EMPTY fast-path
        before calling Component.getString().
      * cullItemQuads: pre-sized ArrayList<>(quads.size()) + 7-bit Direction mask (bit 6 preserves null).
    - ca/fxco/moreculling/mixin/WeatherEffectRenderer_rainMixin:
      * Replace ClientLevel.getHeight() with LevelHeightAccessor.getMaxY() + 1 (fixes +64 Overworld overestimate).
      * Lazy MethodHandle lookup for Frustum.cubeInFrustum(DDDDDD)I to avoid per-column AABB allocation,
        with safe fallback to Frustum.isVisible(new AABB(...)) if unavailable or throwing.
    - ca/fxco/moreculling/mixin/entities/ItemFrameRenderer_cullMixin:
      * Wrap Operation.call(...) in moreculling$cullItem with try/finally resetting
        ItemRendererStates.ITEM_FRAME = null and ItemRendererStates.CAMERA = null.

  ClientQoL-Suite-26.4.jar
    - net/raphimc/immediatelyfast/injection/mixins/batch_animated_item_updates/MixinGuiRenderer:
      * Lazy-initialize and reuse per-instance ObjectOpenHashSet (oalgo$animatedSet) and Consumer
        (oalgo$collectAnimated, reusing the existing InvokeDynamic #0 bootstrap handle) in
        prepareAnimatedItemAtlas instead of allocating both every frame. Verified
        AnimatedItemAtlas.tryPrepareFor / DynamicAtlasAllocator do not retain the passed Set.
    - me/fzzyhmstrs/particle_core/SynchronizedIdentityHashMap:
      * Fast-path forEach(BiConsumer) directly on backing IdentityHashMap m without acquiring
        synchronized(this.mutex) when !PcConfig.INSTANCE.getImpl().getAsynchronousTicking().get()
        (matches vanilla single-threaded Render-thread semantics; preserves lock when async is ON).
    - me/fzzyhmstrs/particle_core/mixins/ParticleEngineAsyncMixin:
      * Publish asynchronousTicking into volatile flags (oalgo$asyncChecked / oalgo$asyncEnabled)
        inside particle_core_asyncParticleTicking, and skip static global lock acquisition in
        particle_core_synchronizeParticleAdds when async ticking is confirmed disabled (still
        routes through Operation.call for MixinExtras compatibility).
    - me/fzzyhmstrs/particle_core/CustomBlockCollisionSpliterator:
      * Strip ACC_FINAL on boxShape and compute Shapes.create(this.box) lazily via
        oalgo$getBoxShape() only when encountering a non-empty, non-full-cube collision shape.
      * Skip Shapes.empty() before full-cube check and skip shape.isEmpty() before VoxelShape.move.
    - me/fzzyhmstrs/particle_core/mixins/ParticleMoveAdjustMixin:
      * Replace ImmutableList.Builder + getBlockCollisions Iterable lambda with direct
        CustomBlockCollisionSpliterator iteration and lazily allocated ArrayList<>(4),
        returning movement immediately with zero list allocation when no shapes collide.

  PerfUtils-Suite-26.4.jar
    - alternate/current/wire/WireHandler:
      * Inline lambda$getOrAddNode$0 inside getOrAddNode(BlockPos, BlockState) using direct
        Long2ObjectMap.get/put instead of compute(long, BiFunction), eliminating capturing
        BiFunction allocation and Long boxing on every redstone node lookup.
    - alternate/current/mixin/RedstoneWireBlockMixin:
      * Guard (IServerLevel) casts in alternate_current$onPlace and alternate_current$onNeighborChanged
        with instanceof IServerLevel.
    - Assets (deterministic PIL LANCZOS resize):
      * simplebackups_icon.png: 2000x2000 RGB -> 256x256 RGB (-93.9 KB).
      * simplebackups_logo.png: 2001x401 RGBA -> 512x103 RGBA (-30.5 KB).
    - Preserves META-INF/jarjar/zstd-jni-1.5.7-29.jar and xz-1.12.jar untouched and ZIP_STORED.
    - Note: io/github/steveplays28/noisium/mixin/ChainedBlockSourceMixin.class is an orphaned dead class
      (referenced only by name switch in NoisiumMixinPlugin, absent from noisium-common.mixins.json,
      bytecode identical to MC 26.4 SequenceRule.compile) and is intentionally left untouched.
    - Note: Does NOT modify Sable's disabled Lithium mixins or config files.

Uses ClassReader.EXPAND_FRAMES + ClassWriter.COMPUTE_MAXS + explicit F_NEW FrameNodes only
(NO ClassWriter.COMPUTE_FRAMES), verified with CheckClassAdapter + BasicVerifier.
"""

from __future__ import annotations

import argparse
import io
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import (
    find_asm_classpath,
    find_java_tools,
    rewrite_jar_atomic,
    sha256_file,
    verify_zip_integrity,
)

MORECULLING_JAR = "moreculling-neoforge-26.4-1.10.0-beta.1.jar"
CLIENTQOL_JAR = "ClientQoL-Suite-26.4.jar"
PERFUTILS_JAR = "PerfUtils-Suite-26.4.jar"
ALL_JARS = (MORECULLING_JAR, CLIENTQOL_JAR, PERFUTILS_JAR)

PNG_TARGETS: dict[str, tuple[int, int]] = {
    "simplebackups_icon.png": (256, 256),
    "simplebackups_logo.png": (512, 103),
}

JAVA_SOURCE = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public final class PatchOptCullingPerf {
    private static int pending = 0;
    private static int already = 0;

    private static ClassNode read(byte[] data) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    private static byte[] writeAndVerify(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        ClassNode check = new ClassNode();
        new ClassReader(out).accept(new CheckClassAdapter(check, false), ClassReader.EXPAND_FRAMES);
        for (MethodNode m : check.methods) {
            if ((m.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            try {
                new Analyzer<>(new BasicVerifier()).analyze(check.name, m);
            } catch (Exception e) {
                throw new IllegalStateException(
                    "BasicVerifier failed on " + check.name + "." + m.name + m.desc + ": " + e.getMessage(), e);
            }
        }
        return out;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && (desc == null || desc.equals(m.desc))) return m;
        }
        throw new IllegalStateException(
            "PRECONDITION_MISMATCH: missing " + cn.name + "." + name + (desc == null ? "" : desc));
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

    private static AbstractInsnNode firstReal(MethodNode m) {
        AbstractInsnNode n = m.instructions.getFirst();
        while (n != null && n.getOpcode() < 0) n = n.getNext();
        return n;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        if (n == null) return null;
        n = n.getNext();
        while (n != null && n.getOpcode() < 0) n = n.getNext();
        return n;
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        if (n == null) return null;
        n = n.getPrevious();
        while (n != null && n.getOpcode() < 0) n = n.getPrevious();
        return n;
    }

    private static boolean hasFieldRef(MethodNode m, String owner, String name) {
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && owner.equals(fi.owner) && name.equals(fi.name)) return true;
        }
        return false;
    }

    private static boolean hasCall(MethodNode m, String owner, String name, String desc) {
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && owner.equals(mi.owner)
                    && name.equals(mi.name)
                    && (desc == null || desc.equals(mi.desc))) {
                return true;
            }
        }
        return false;
    }

    private static void resetMethod(MethodNode m) {
        m.instructions.clear();
        m.tryCatchBlocks.clear();
        if (m.localVariables != null) m.localVariables.clear();
        if (m.visibleLocalVariableAnnotations != null) m.visibleLocalVariableAnnotations.clear();
        if (m.invisibleLocalVariableAnnotations != null) m.invisibleLocalVariableAnnotations.clear();
    }

    // ==================== 1A. PaintingRenderer_faceCullingMixin ====================
    private static byte[] patchPaintingRenderer(byte[] data, boolean checkOnly) {
        ClassNode cn = read(data);
        boolean changed = false;

        final String m1Desc =
            "(Lnet/minecraft/world/entity/decoration/painting/Painting;"
            + "Lnet/minecraft/client/renderer/entity/state/PaintingRenderState;"
            + "FLorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;II)V";
        MethodNode m1 = findMethod(cn, "moreculling$getPaintingPos", m1Desc);
        if (hasFieldRef(m1, "ca/fxco/moreculling/config/MoreCullingConfig", "paintingCulling")) {
            already++;
        } else {
            pending++;
            if (!checkOnly) {
                LabelNode lGo = new LabelNode();
                InsnList guard = new InsnList();
                guard.add(new FieldInsnNode(Opcodes.GETSTATIC, "ca/fxco/moreculling/MoreCulling",
                    "CONFIG", "Lca/fxco/moreculling/config/MoreCullingConfig;"));
                guard.add(new FieldInsnNode(Opcodes.GETFIELD, "ca/fxco/moreculling/config/MoreCullingConfig",
                    "paintingCulling", "Z"));
                guard.add(new JumpInsnNode(Opcodes.IFNE, lGo));
                guard.add(new InsnNode(Opcodes.RETURN));
                guard.add(lGo);
                guard.add(new FrameNode(Opcodes.F_NEW, 7, new Object[]{
                    cn.name,
                    "net/minecraft/world/entity/decoration/painting/Painting",
                    "net/minecraft/client/renderer/entity/state/PaintingRenderState",
                    Opcodes.FLOAT,
                    "org/spongepowered/asm/mixin/injection/callback/CallbackInfo",
                    Opcodes.INTEGER,
                    Opcodes.INTEGER
                }, 0, new Object[0]));
                m1.instructions.insert(guard);
                changed = true;
            }
        }

        final String m2Desc =
            "(IIILcom/llamalad7/mixinextras/injector/wrapoperation/Operation;"
            + "IILnet/minecraft/client/renderer/entity/state/PaintingRenderState;)"
            + "Lnet/minecraft/core/BlockPos;";
        MethodNode m2 = findMethod(cn, "moreculling$getPaintingPos", m2Desc);
        if (hasFieldRef(m2, "ca/fxco/moreculling/config/MoreCullingConfig", "paintingCulling")) {
            already++;
        } else {
            pending++;
            if (!checkOnly) {
                AbstractInsnNode anchor = null;
                for (AbstractInsnNode n = m2.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 7) {
                        AbstractInsnNode n1 = nextReal(v);
                        if (n1 instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST
                                && "ca/fxco/moreculling/api/renderers/ExtendedPaintingRenderState".equals(ti.desc)) {
                            anchor = v;
                            break;
                        }
                    }
                }
                if (anchor == null) {
                    throw new IllegalStateException("PRECONDITION_MISMATCH: PaintingRenderer.moreculling$getPaintingPos#2 store block not found");
                }
                // Remove from anchor up to (not including) final ALOAD 8; ARETURN
                AbstractInsnNode cur = anchor;
                AbstractInsnNode retAnchor = null;
                while (cur != null) {
                    if (cur instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 8) {
                        AbstractInsnNode n1 = nextReal(v);
                        if (n1 != null && n1.getOpcode() == Opcodes.ARETURN) {
                            retAnchor = v;
                            break;
                        }
                    }
                    cur = cur.getNext();
                }
                if (retAnchor == null) {
                    throw new IllegalStateException("PRECONDITION_MISMATCH: PaintingRenderer.moreculling$getPaintingPos#2 return not found");
                }
                cur = anchor;
                while (cur != retAnchor) {
                    AbstractInsnNode nxt = cur.getNext();
                    m2.instructions.remove(cur);
                    cur = nxt;
                }
                LabelNode lRet = new LabelNode();
                InsnList body = new InsnList();
                body.add(new FieldInsnNode(Opcodes.GETSTATIC, "ca/fxco/moreculling/MoreCulling",
                    "CONFIG", "Lca/fxco/moreculling/config/MoreCullingConfig;"));
                body.add(new FieldInsnNode(Opcodes.GETFIELD, "ca/fxco/moreculling/config/MoreCullingConfig",
                    "paintingCulling", "Z"));
                body.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
                body.add(new VarInsnNode(Opcodes.ALOAD, 7));
                body.add(new TypeInsnNode(Opcodes.CHECKCAST,
                    "ca/fxco/moreculling/api/renderers/ExtendedPaintingRenderState"));
                body.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
                    "ca/fxco/moreculling/api/renderers/ExtendedPaintingRenderState",
                    "moreculling$getBlockPoses", "()[[Lnet/minecraft/core/BlockPos;", true));
                body.add(new VarInsnNode(Opcodes.ASTORE, 9));
                body.add(new VarInsnNode(Opcodes.ALOAD, 9));
                body.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
                body.add(new VarInsnNode(Opcodes.ALOAD, 9));
                body.add(new VarInsnNode(Opcodes.ILOAD, 5));
                body.add(new InsnNode(Opcodes.AALOAD));
                body.add(new VarInsnNode(Opcodes.ILOAD, 6));
                body.add(new VarInsnNode(Opcodes.ALOAD, 8));
                body.add(new InsnNode(Opcodes.AASTORE));
                body.add(lRet);
                body.add(new FrameNode(Opcodes.F_NEW, 9, new Object[]{
                    cn.name,
                    Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                    "com/llamalad7/mixinextras/injector/wrapoperation/Operation",
                    Opcodes.INTEGER, Opcodes.INTEGER,
                    "net/minecraft/client/renderer/entity/state/PaintingRenderState",
                    "net/minecraft/core/BlockPos"
                }, 0, new Object[0]));
                m2.instructions.insertBefore(retAnchor, body);
                changed = true;
            }
        }

        return changed ? writeAndVerify(cn) : null;
    }

    // ==================== 1B. CullingUtils ====================
    private static int replaceOptionalOfBoolean(MethodNode m, String owner) {
        int count = 0;
        List<AbstractInsnNode> hits = new ArrayList<>();
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && "java/util/Optional".equals(mi.owner)
                    && "of".equals(mi.name)
                    && "(Ljava/lang/Object;)Ljava/util/Optional;".equals(mi.desc)) {
                AbstractInsnNode p1 = prevReal(mi);
                AbstractInsnNode p2 = prevReal(p1);
                if (p1 instanceof MethodInsnNode bv
                        && bv.getOpcode() == Opcodes.INVOKESTATIC
                        && "java/lang/Boolean".equals(bv.owner)
                        && "valueOf".equals(bv.name)
                        && "(Z)Ljava/lang/Boolean;".equals(bv.desc)
                        && p2 != null
                        && (p2.getOpcode() == Opcodes.ICONST_0 || p2.getOpcode() == Opcodes.ICONST_1)) {
                    hits.add(mi);
                }
            }
        }
        for (AbstractInsnNode mi : hits) {
            AbstractInsnNode p1 = prevReal(mi);
            AbstractInsnNode p2 = prevReal(p1);
            boolean val = p2.getOpcode() == Opcodes.ICONST_1;
            m.instructions.set(mi, new FieldInsnNode(
                Opcodes.GETSTATIC, owner, val ? "OALGO_OPT_TRUE" : "OALGO_OPT_FALSE", "Ljava/util/Optional;"));
            m.instructions.remove(p1);
            m.instructions.remove(p2);
            count++;
        }
        return count;
    }

    private static byte[] patchCullingUtils(byte[] data, boolean checkOnly) {
        ClassNode cn = read(data);
        final String owner = "ca/fxco/moreculling/utils/CullingUtils";
        final String mutDesc = "Lnet/minecraft/core/BlockPos$MutableBlockPos;";
        final String mutOwner = "net/minecraft/core/BlockPos$MutableBlockPos";
        boolean changed = false;

        boolean hasFields = hasField(cn, "OALGO_OPT_TRUE")
            && hasField(cn, "OALGO_OPT_FALSE")
            && hasField(cn, "OALGO_MUT_POS");
        boolean hasMutHelper = hasMethod(cn, "oalgo$mutPos", "()" + mutDesc);

        if (hasFields && hasMutHelper) {
            already++;
        } else {
            pending++;
            if (!checkOnly) {
                if (!hasField(cn, "OALGO_OPT_TRUE")) {
                    cn.fields.add(new FieldNode(
                        Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
                        "OALGO_OPT_TRUE", "Ljava/util/Optional;", "Ljava/util/Optional<Ljava/lang/Boolean;>;", null));
                }
                if (!hasField(cn, "OALGO_OPT_FALSE")) {
                    cn.fields.add(new FieldNode(
                        Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
                        "OALGO_OPT_FALSE", "Ljava/util/Optional;", "Ljava/util/Optional<Ljava/lang/Boolean;>;", null));
                }
                if (!hasField(cn, "OALGO_MUT_POS")) {
                    cn.fields.add(new FieldNode(
                        Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
                        "OALGO_MUT_POS", "Ljava/lang/ThreadLocal;",
                        "Ljava/lang/ThreadLocal<" + mutDesc + ">;", null));
                }
                MethodNode clinit = findMethod(cn, "<clinit>", "()V");
                if (!hasFieldRef(clinit, owner, "OALGO_OPT_TRUE")) {
                    InsnList init = new InsnList();
                    init.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/lang/Boolean", "TRUE", "Ljava/lang/Boolean;"));
                    init.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Optional", "of",
                        "(Ljava/lang/Object;)Ljava/util/Optional;", false));
                    init.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "OALGO_OPT_TRUE", "Ljava/util/Optional;"));
                    init.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/lang/Boolean", "FALSE", "Ljava/lang/Boolean;"));
                    init.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Optional", "of",
                        "(Ljava/lang/Object;)Ljava/util/Optional;", false));
                    init.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "OALGO_OPT_FALSE", "Ljava/util/Optional;"));
                    init.add(new TypeInsnNode(Opcodes.NEW, "java/lang/ThreadLocal"));
                    init.add(new InsnNode(Opcodes.DUP));
                    init.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/ThreadLocal", "<init>", "()V", false));
                    init.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "OALGO_MUT_POS", "Ljava/lang/ThreadLocal;"));
                    clinit.instructions.insert(init);
                }
                if (!hasMutHelper) {
                    MethodNode hm = new MethodNode(
                        Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                        "oalgo$mutPos", "()" + mutDesc, null, null);
                    LabelNode lRet = new LabelNode();
                    hm.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "OALGO_MUT_POS", "Ljava/lang/ThreadLocal;"));
                    hm.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "get", "()Ljava/lang/Object;", false));
                    hm.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, mutOwner));
                    hm.instructions.add(new VarInsnNode(Opcodes.ASTORE, 0));
                    hm.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    hm.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lRet));
                    hm.instructions.add(new TypeInsnNode(Opcodes.NEW, mutOwner));
                    hm.instructions.add(new InsnNode(Opcodes.DUP));
                    hm.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, mutOwner, "<init>", "()V", false));
                    hm.instructions.add(new VarInsnNode(Opcodes.ASTORE, 0));
                    hm.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "OALGO_MUT_POS", "Ljava/lang/ThreadLocal;"));
                    hm.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    hm.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "set", "(Ljava/lang/Object;)V", false));
                    hm.instructions.add(lRet);
                    hm.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{ mutOwner }, 0, new Object[0]));
                    hm.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    hm.instructions.add(new InsnNode(Opcodes.ARETURN));
                    cn.methods.add(hm);
                }
                changed = true;
            }
        }

        // Helper calls replacing BlockPos.relative(...) with oalgo$mutPos().setWithOffset(...)
        MethodNode mCheck = findMethod(cn, "shouldDrawFaceCheck",
            "(Lnet/minecraft/world/level/BlockGetter;Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/Direction;)Ljava/util/Optional;");
        if (hasFieldRef(mCheck, owner, "OALGO_OPT_TRUE") && hasCall(mCheck, owner, "oalgo$rel", null)) {
            already++;
        } else {
            pending++;
            if (!checkOnly) {
                if (replaceOptionalOfBoolean(mCheck, owner) == 0 && !hasFieldRef(mCheck, owner, "OALGO_OPT_TRUE")) {
                    throw new IllegalStateException("PRECONDITION_MISMATCH: shouldDrawFaceCheck Optional.of missing");
                }
                int rel = 0;
                for (AbstractInsnNode n = mCheck.instructions.getFirst(); n != null; ) {
                    AbstractInsnNode nxt = n.getNext();
                    if (n instanceof MethodInsnNode mi
                            && "net/minecraft/core/BlockPos".equals(mi.owner)
                            && "relative".equals(mi.name)
                            && "(Lnet/minecraft/core/Direction;)Lnet/minecraft/core/BlockPos;".equals(mi.desc)) {
                        mCheck.instructions.set(mi, new MethodInsnNode(
                            Opcodes.INVOKESTATIC, owner, "oalgo$rel",
                            "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/Direction;)" + mutDesc, false));
                        rel++;
                    }
                    n = nxt;
                }
                if (rel != 1) {
                    throw new IllegalStateException("PRECONDITION_MISMATCH: shouldDrawFaceCheck relative count=" + rel);
                }
                changed = true;
            }
        }

        // Ensure tiny static helpers oalgo$rel and oalgo$relScaled
        boolean hasRel = hasMethod(cn, "oalgo$rel",
            "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/Direction;)" + mutDesc);
        boolean hasRelScaled = hasMethod(cn, "oalgo$relScaled",
            "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/Direction;I)" + mutDesc);
        if (hasRel && hasRelScaled) {
            already++;
        } else {
            pending++;
            if (!checkOnly) {
                if (!hasRel) {
                    MethodNode hr = new MethodNode(
                        Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                        "oalgo$rel", "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/Direction;)" + mutDesc, null, null);
                    hr.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$mutPos", "()" + mutDesc, false));
                    hr.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    hr.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    hr.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, mutOwner, "setWithOffset",
                        "(Lnet/minecraft/core/Vec3i;Lnet/minecraft/core/Direction;)" + mutDesc, false));
                    hr.instructions.add(new InsnNode(Opcodes.ARETURN));
                    cn.methods.add(hr);
                }
                if (!hasRelScaled) {
                    MethodNode hs = new MethodNode(
                        Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                        "oalgo$relScaled", "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/Direction;I)" + mutDesc, null, null);
                    hs.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$mutPos", "()" + mutDesc, false));
                    hs.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    hs.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    hs.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/Direction", "getStepX", "()I", false));
                    hs.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
                    hs.instructions.add(new InsnNode(Opcodes.IMUL));
                    hs.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    hs.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/Direction", "getStepY", "()I", false));
                    hs.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
                    hs.instructions.add(new InsnNode(Opcodes.IMUL));
                    hs.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    hs.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/Direction", "getStepZ", "()I", false));
                    hs.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
                    hs.instructions.add(new InsnNode(Opcodes.IMUL));
                    hs.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, mutOwner, "setWithOffset",
                        "(Lnet/minecraft/core/Vec3i;III)" + mutDesc, false));
                    hs.instructions.add(new InsnNode(Opcodes.ARETURN));
                    cn.methods.add(hs);
                }
                changed = true;
            }
        }

        // shouldDrawFaceGap
        MethodNode mGap = findMethod(cn, "shouldDrawFaceGap",
            "(Lnet/minecraft/world/level/BlockGetter;Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/Direction;)Ljava/util/Optional;");
        if (hasFieldRef(mGap, owner, "OALGO_OPT_TRUE") && hasCall(mGap, owner, "oalgo$relScaled", null)) {
            already++;
        } else {
            pending++;
            if (!checkOnly) {
                replaceOptionalOfBoolean(mGap, owner);
                int rel = 0;
                for (AbstractInsnNode n = mGap.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode mi
                            && "net/minecraft/core/BlockPos".equals(mi.owner)
                            && "relative".equals(mi.name)
                            && "(Lnet/minecraft/core/Direction;I)Lnet/minecraft/core/BlockPos;".equals(mi.desc)) {
                        mGap.instructions.set(mi, new MethodInsnNode(
                            Opcodes.INVOKESTATIC, owner, "oalgo$relScaled",
                            "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/Direction;I)" + mutDesc, false));
                        rel++;
                    }
                }
                if (rel != 1) {
                    throw new IllegalStateException("PRECONDITION_MISMATCH: shouldDrawFaceGap relative count=" + rel);
                }
                changed = true;
            }
        }

        // shouldDrawFaceDepth
        MethodNode mDepth = findMethod(cn, "shouldDrawFaceDepth",
            "(Lnet/minecraft/world/level/BlockGetter;Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/Direction;)Ljava/util/Optional;");
        if (hasFieldRef(mDepth, owner, "OALGO_OPT_TRUE") && hasCall(mDepth, owner, "oalgo$relScaled", null)) {
            already++;
        } else {
            pending++;
            if (!checkOnly) {
                replaceOptionalOfBoolean(mDepth, owner);
                int rel = 0;
                for (AbstractInsnNode n = mDepth.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode mi
                            && "net/minecraft/core/BlockPos".equals(mi.owner)
                            && "relative".equals(mi.name)
                            && "(Lnet/minecraft/core/Direction;I)Lnet/minecraft/core/BlockPos;".equals(mi.desc)) {
                        mDepth.instructions.set(mi, new MethodInsnNode(
                            Opcodes.INVOKESTATIC, owner, "oalgo$relScaled",
                            "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/Direction;I)" + mutDesc, false));
                        rel++;
                    }
                }
                if (rel != 1) {
                    throw new IllegalStateException("PRECONDITION_MISMATCH: shouldDrawFaceDepth relative count=" + rel);
                }
                changed = true;
            }
        }

        // shouldDrawFaceRandom
        MethodNode mRand = findMethod(cn, "shouldDrawFaceRandom",
            "(Lnet/minecraft/world/level/BlockGetter;Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/Direction;)Ljava/util/Optional;");
        if (hasFieldRef(mRand, owner, "OALGO_OPT_TRUE")) {
            already++;
        } else {
            pending++;
            if (!checkOnly) {
                if (replaceOptionalOfBoolean(mRand, owner) != 2) {
                    throw new IllegalStateException("PRECONDITION_MISMATCH: shouldDrawFaceRandom Optional.of count != 2");
                }
                changed = true;
            }
        }

        // shouldCullBack (0 allocs instead of new BlockPos + relative)
        MethodNode mBack = findMethod(cn, "shouldCullBack",
            "(Lnet/minecraft/client/renderer/entity/state/ItemFrameRenderState;)Z");
        if (hasCall(mBack, owner, "oalgo$mutPos", null)) {
            already++;
        } else {
            pending++;
            if (!checkOnly) {
                resetMethod(mBack);
                InsnList il = mBack.instructions;
                LabelNode lFalse = new LabelNode();
                // Direction dir = state.direction;
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD,
                    "net/minecraft/client/renderer/entity/state/ItemFrameRenderState",
                    "direction", "Lnet/minecraft/core/Direction;"));
                il.add(new VarInsnNode(Opcodes.ASTORE, 1));
                // BlockPos.MutableBlockPos pos = oalgo$mutPos().set(Mth.floor(state.x) - dir.getStepX(), ...);
                il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$mutPos", "()" + mutDesc, false));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD,
                    "net/minecraft/client/renderer/entity/state/ItemFrameRenderState", "x", "D"));
                il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/util/Mth", "floor", "(D)I", false));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/Direction", "getStepX", "()I", false));
                il.add(new InsnNode(Opcodes.ISUB));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD,
                    "net/minecraft/client/renderer/entity/state/ItemFrameRenderState", "y", "D"));
                il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/util/Mth", "floor", "(D)I", false));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/Direction", "getStepY", "()I", false));
                il.add(new InsnNode(Opcodes.ISUB));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new FieldInsnNode(Opcodes.GETFIELD,
                    "net/minecraft/client/renderer/entity/state/ItemFrameRenderState", "z", "D"));
                il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/util/Mth", "floor", "(D)I", false));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/Direction", "getStepZ", "()I", false));
                il.add(new InsnNode(Opcodes.ISUB));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, mutOwner, "set", "(III)" + mutDesc, false));
                il.add(new VarInsnNode(Opcodes.ASTORE, 2));
                // BlockState bs = oalgo$getBlockStateOrNull(Minecraft.getInstance().level, pos);
                il.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
                    "net/minecraft/client/Minecraft", "getInstance", "()Lnet/minecraft/client/Minecraft;", false));
                il.add(new FieldInsnNode(Opcodes.GETFIELD,
                    "net/minecraft/client/Minecraft", "level", "Lnet/minecraft/client/multiplayer/ClientLevel;"));
                il.add(new VarInsnNode(Opcodes.ALOAD, 2));
                il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$getBlockStateOrNull",
                    "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;", false));
                il.add(new VarInsnNode(Opcodes.ASTORE, 3));
                il.add(new VarInsnNode(Opcodes.ALOAD, 3));
                il.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
                il.add(new VarInsnNode(Opcodes.ALOAD, 3));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                    "net/minecraft/world/level/block/state/BlockState", "canOcclude", "()Z", false));
                il.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
                il.add(new VarInsnNode(Opcodes.ALOAD, 3));
                il.add(new TypeInsnNode(Opcodes.CHECKCAST,
                    "ca/fxco/moreculling/api/blockstate/StateCullingShapeCache"));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
                    "ca/fxco/moreculling/api/blockstate/StateCullingShapeCache",
                    "moreculling$getFaceCullingShape",
                    "(Lnet/minecraft/core/Direction;)Lnet/minecraft/world/phys/shapes/VoxelShape;", true));
                il.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
                    "net/minecraft/world/phys/shapes/Shapes", "block",
                    "()Lnet/minecraft/world/phys/shapes/VoxelShape;", false));
                il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lFalse));
                il.add(new InsnNode(Opcodes.ICONST_1));
                il.add(new InsnNode(Opcodes.IRETURN));
                il.add(lFalse);
                il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{
                    "net/minecraft/client/renderer/entity/state/ItemFrameRenderState",
                    "net/minecraft/core/Direction",
                    mutOwner,
                    "net/minecraft/world/level/block/state/BlockState"
                }, 0, new Object[0]));
                il.add(new InsnNode(Opcodes.ICONST_0));
                il.add(new InsnNode(Opcodes.IRETURN));
                changed = true;
            }
        }

        // shouldCullPaintingBack (reuse oalgo$rel)
        MethodNode mPaint = findMethod(cn, "shouldCullPaintingBack",
            "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/Direction;Lnet/minecraft/core/Direction;)Z");
        if (hasCall(mPaint, owner, "oalgo$rel", null)) {
            already++;
        } else {
            pending++;
            if (!checkOnly) {
                AbstractInsnNode call = null;
                AbstractInsnNode iconst1 = null;
                for (AbstractInsnNode n = mPaint.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode mi
                            && "net/minecraft/core/BlockPos".equals(mi.owner)
                            && "relative".equals(mi.name)
                            && "(Lnet/minecraft/core/Direction;I)Lnet/minecraft/core/BlockPos;".equals(mi.desc)) {
                        AbstractInsnNode p = prevReal(mi);
                        if (p != null && p.getOpcode() == Opcodes.ICONST_1) {
                            call = mi;
                            iconst1 = p;
                            break;
                        }
                    }
                }
                if (call == null) {
                    throw new IllegalStateException("PRECONDITION_MISMATCH: shouldCullPaintingBack relative(dir, 1) not found");
                }
                mPaint.instructions.remove(iconst1);
                mPaint.instructions.set(call, new MethodInsnNode(
                    Opcodes.INVOKESTATIC, owner, "oalgo$rel",
                    "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/Direction;)" + mutDesc, false));
                changed = true;
            }
        }

        // isSignTextEmpty (indexed loop + CommonComponents.EMPTY / PlainTextContents.EMPTY fast-path)
        MethodNode mSign = findMethod(cn, "isSignTextEmpty",
            "(Lnet/minecraft/world/level/block/entity/SignText;)Z");
        if (hasFieldRef(mSign, "net/minecraft/network/chat/contents/PlainTextContents", "EMPTY")) {
            already++;
        } else {
            pending++;
            if (!checkOnly) {
                resetMethod(mSign);
                InsnList il = mSign.instructions;
                LabelNode lNotNull = new LabelNode();
                LabelNode lLoop = new LabelNode();
                LabelNode lNext = new LabelNode();
                LabelNode lRetTrue = new LabelNode();
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new JumpInsnNode(Opcodes.IFNONNULL, lNotNull));
                il.add(new InsnNode(Opcodes.ICONST_1));
                il.add(new InsnNode(Opcodes.IRETURN));
                il.add(lNotNull);
                il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{
                    "net/minecraft/world/level/block/entity/SignText"
                }, 0, new Object[0]));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new InsnNode(Opcodes.ICONST_0));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                    "net/minecraft/world/level/block/entity/SignText", "getMessages", "(Z)Ljava/util/List;", false));
                il.add(new VarInsnNode(Opcodes.ASTORE, 1));
                il.add(new InsnNode(Opcodes.ICONST_0));
                il.add(new VarInsnNode(Opcodes.ISTORE, 2));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
                il.add(new VarInsnNode(Opcodes.ISTORE, 3));
                il.add(lLoop);
                il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{
                    "net/minecraft/world/level/block/entity/SignText",
                    "java/util/List",
                    Opcodes.INTEGER,
                    Opcodes.INTEGER
                }, 0, new Object[0]));
                il.add(new VarInsnNode(Opcodes.ILOAD, 2));
                il.add(new VarInsnNode(Opcodes.ILOAD, 3));
                il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lRetTrue));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new VarInsnNode(Opcodes.ILOAD, 2));
                il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
                il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/network/chat/Component"));
                il.add(new VarInsnNode(Opcodes.ASTORE, 4));
                il.add(new VarInsnNode(Opcodes.ALOAD, 4));
                il.add(new JumpInsnNode(Opcodes.IFNULL, lNext));
                il.add(new VarInsnNode(Opcodes.ALOAD, 4));
                il.add(new FieldInsnNode(Opcodes.GETSTATIC,
                    "net/minecraft/network/chat/CommonComponents", "EMPTY", "Lnet/minecraft/network/chat/Component;"));
                il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lNext));
                LabelNode lFallback = new LabelNode();
                il.add(new VarInsnNode(Opcodes.ALOAD, 4));
                il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
                    "net/minecraft/network/chat/Component", "getContents",
                    "()Lnet/minecraft/network/chat/ComponentContents;", true));
                il.add(new FieldInsnNode(Opcodes.GETSTATIC,
                    "net/minecraft/network/chat/contents/PlainTextContents", "EMPTY",
                    "Lnet/minecraft/network/chat/contents/PlainTextContents;"));
                il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lFallback));
                il.add(new VarInsnNode(Opcodes.ALOAD, 4));
                il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
                    "net/minecraft/network/chat/Component", "getSiblings", "()Ljava/util/List;", true));
                il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
                il.add(new JumpInsnNode(Opcodes.IFNE, lNext));
                il.add(lFallback);
                il.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{
                    "net/minecraft/world/level/block/entity/SignText",
                    "java/util/List",
                    Opcodes.INTEGER,
                    Opcodes.INTEGER,
                    "net/minecraft/network/chat/Component"
                }, 0, new Object[0]));
                il.add(new VarInsnNode(Opcodes.ALOAD, 4));
                il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
                    "net/minecraft/network/chat/Component", "getString", "()Ljava/lang/String;", true));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "isEmpty", "()Z", false));
                il.add(new JumpInsnNode(Opcodes.IFNE, lNext));
                il.add(new InsnNode(Opcodes.ICONST_0));
                il.add(new InsnNode(Opcodes.IRETURN));
                il.add(lNext);
                il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{
                    "net/minecraft/world/level/block/entity/SignText",
                    "java/util/List",
                    Opcodes.INTEGER,
                    Opcodes.INTEGER
                }, 0, new Object[0]));
                il.add(new IincInsnNode(2, 1));
                il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
                il.add(lRetTrue);
                il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{
                    "net/minecraft/world/level/block/entity/SignText",
                    "java/util/List",
                    Opcodes.INTEGER,
                    Opcodes.INTEGER
                }, 0, new Object[0]));
                il.add(new InsnNode(Opcodes.ICONST_1));
                il.add(new InsnNode(Opcodes.IRETURN));
                changed = true;
            }
        }

        // cullItemQuads (pre-sized ArrayList + 7-bit Direction mask, bit 6 preserves null)
        MethodNode mQuads = findMethod(cn, "cullItemQuads", "(Ljava/util/List;)Ljava/util/List;");
        if (hasCall(mQuads, "net/minecraft/core/Direction", "get3DDataValue", "()I")) {
            already++;
        } else {
            pending++;
            if (!checkOnly) {
                resetMethod(mQuads);
                InsnList il = mQuads.instructions;
                LabelNode lNonEmpty = new LabelNode();
                LabelNode lMaskLoop = new LabelNode();
                LabelNode lMaskNull = new LabelNode();
                LabelNode lMaskNext = new LabelNode();
                LabelNode lMaskDone = new LabelNode();
                LabelNode lQuadLoop = new LabelNode();
                LabelNode lQuadNonNull = new LabelNode();
                LabelNode lQuadTest = new LabelNode();
                LabelNode lQuadNext = new LabelNode();
                LabelNode lQuadDone = new LabelNode();
                // int size = quads.size();
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
                il.add(new VarInsnNode(Opcodes.ISTORE, 1));
                il.add(new VarInsnNode(Opcodes.ILOAD, 1));
                il.add(new JumpInsnNode(Opcodes.IFNE, lNonEmpty));
                il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
                il.add(new InsnNode(Opcodes.DUP));
                il.add(new InsnNode(Opcodes.ICONST_0));
                il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
                il.add(new InsnNode(Opcodes.ARETURN));
                il.add(lNonEmpty);
                il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{ "java/util/List", Opcodes.INTEGER }, 0, new Object[0]));
                // Direction[] dirs = ItemRendererStates.DIRECTIONS;
                il.add(new FieldInsnNode(Opcodes.GETSTATIC,
                    "ca/fxco/moreculling/states/ItemRendererStates", "DIRECTIONS",
                    "[Lnet/minecraft/core/Direction;"));
                il.add(new VarInsnNode(Opcodes.ASTORE, 2));
                // int mask = 0; int i = 0; int n = dirs.length;
                il.add(new InsnNode(Opcodes.ICONST_0));
                il.add(new VarInsnNode(Opcodes.ISTORE, 3));
                il.add(new InsnNode(Opcodes.ICONST_0));
                il.add(new VarInsnNode(Opcodes.ISTORE, 4));
                il.add(new VarInsnNode(Opcodes.ALOAD, 2));
                il.add(new InsnNode(Opcodes.ARRAYLENGTH));
                il.add(new VarInsnNode(Opcodes.ISTORE, 5));
                il.add(lMaskLoop);
                il.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{
                    "java/util/List", Opcodes.INTEGER, "[Lnet/minecraft/core/Direction;",
                    Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER
                }, 0, new Object[0]));
                il.add(new VarInsnNode(Opcodes.ILOAD, 4));
                il.add(new VarInsnNode(Opcodes.ILOAD, 5));
                il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lMaskDone));
                il.add(new VarInsnNode(Opcodes.ALOAD, 2));
                il.add(new VarInsnNode(Opcodes.ILOAD, 4));
                il.add(new InsnNode(Opcodes.AALOAD));
                il.add(new VarInsnNode(Opcodes.ASTORE, 6));
                il.add(new VarInsnNode(Opcodes.ALOAD, 6));
                il.add(new JumpInsnNode(Opcodes.IFNULL, lMaskNull));
                il.add(new VarInsnNode(Opcodes.ILOAD, 3));
                il.add(new InsnNode(Opcodes.ICONST_1));
                il.add(new VarInsnNode(Opcodes.ALOAD, 6));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/Direction", "get3DDataValue", "()I", false));
                il.add(new InsnNode(Opcodes.ISHL));
                il.add(new InsnNode(Opcodes.IOR));
                il.add(new VarInsnNode(Opcodes.ISTORE, 3));
                il.add(new JumpInsnNode(Opcodes.GOTO, lMaskNext));
                il.add(lMaskNull);
                il.add(new FrameNode(Opcodes.F_NEW, 7, new Object[]{
                    "java/util/List", Opcodes.INTEGER, "[Lnet/minecraft/core/Direction;",
                    Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, "net/minecraft/core/Direction"
                }, 0, new Object[0]));
                il.add(new VarInsnNode(Opcodes.ILOAD, 3));
                il.add(new IntInsnNode(Opcodes.BIPUSH, 64));
                il.add(new InsnNode(Opcodes.IOR));
                il.add(new VarInsnNode(Opcodes.ISTORE, 3));
                il.add(lMaskNext);
                il.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{
                    "java/util/List", Opcodes.INTEGER, "[Lnet/minecraft/core/Direction;",
                    Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER
                }, 0, new Object[0]));
                il.add(new IincInsnNode(4, 1));
                il.add(new JumpInsnNode(Opcodes.GOTO, lMaskLoop));
                il.add(lMaskDone);
                il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{
                    "java/util/List", Opcodes.INTEGER, "[Lnet/minecraft/core/Direction;", Opcodes.INTEGER
                }, 0, new Object[0]));
                // List out = new ArrayList(size);
                il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
                il.add(new InsnNode(Opcodes.DUP));
                il.add(new VarInsnNode(Opcodes.ILOAD, 1));
                il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
                il.add(new VarInsnNode(Opcodes.ASTORE, 4));
                il.add(new InsnNode(Opcodes.ICONST_0));
                il.add(new VarInsnNode(Opcodes.ISTORE, 5));
                il.add(lQuadLoop);
                il.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{
                    "java/util/List", Opcodes.INTEGER, "[Lnet/minecraft/core/Direction;",
                    Opcodes.INTEGER, "java/util/ArrayList", Opcodes.INTEGER
                }, 0, new Object[0]));
                il.add(new VarInsnNode(Opcodes.ILOAD, 5));
                il.add(new VarInsnNode(Opcodes.ILOAD, 1));
                il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lQuadDone));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new VarInsnNode(Opcodes.ILOAD, 5));
                il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
                il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/client/resources/model/geometry/BakedQuad"));
                il.add(new VarInsnNode(Opcodes.ASTORE, 6));
                il.add(new VarInsnNode(Opcodes.ALOAD, 6));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                    "net/minecraft/client/resources/model/geometry/BakedQuad",
                    "direction", "()Lnet/minecraft/core/Direction;", false));
                il.add(new VarInsnNode(Opcodes.ASTORE, 7));
                il.add(new VarInsnNode(Opcodes.ALOAD, 7));
                il.add(new JumpInsnNode(Opcodes.IFNONNULL, lQuadNonNull));
                il.add(new IntInsnNode(Opcodes.BIPUSH, 64));
                il.add(new JumpInsnNode(Opcodes.GOTO, lQuadTest));
                il.add(lQuadNonNull);
                il.add(new FrameNode(Opcodes.F_NEW, 8, new Object[]{
                    "java/util/List", Opcodes.INTEGER, "[Lnet/minecraft/core/Direction;",
                    Opcodes.INTEGER, "java/util/ArrayList", Opcodes.INTEGER,
                    "net/minecraft/client/resources/model/geometry/BakedQuad",
                    "net/minecraft/core/Direction"
                }, 0, new Object[0]));
                il.add(new InsnNode(Opcodes.ICONST_1));
                il.add(new VarInsnNode(Opcodes.ALOAD, 7));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/Direction", "get3DDataValue", "()I", false));
                il.add(new InsnNode(Opcodes.ISHL));
                il.add(lQuadTest);
                il.add(new FrameNode(Opcodes.F_NEW, 8, new Object[]{
                    "java/util/List", Opcodes.INTEGER, "[Lnet/minecraft/core/Direction;",
                    Opcodes.INTEGER, "java/util/ArrayList", Opcodes.INTEGER,
                    "net/minecraft/client/resources/model/geometry/BakedQuad",
                    "net/minecraft/core/Direction"
                }, 1, new Object[]{ Opcodes.INTEGER }));
                il.add(new VarInsnNode(Opcodes.ILOAD, 3));
                il.add(new InsnNode(Opcodes.IAND));
                il.add(new JumpInsnNode(Opcodes.IFEQ, lQuadNext));
                il.add(new VarInsnNode(Opcodes.ALOAD, 4));
                il.add(new VarInsnNode(Opcodes.ALOAD, 6));
                il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
                il.add(new InsnNode(Opcodes.POP));
                il.add(lQuadNext);
                il.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{
                    "java/util/List", Opcodes.INTEGER, "[Lnet/minecraft/core/Direction;",
                    Opcodes.INTEGER, "java/util/ArrayList", Opcodes.INTEGER
                }, 0, new Object[0]));
                il.add(new IincInsnNode(5, 1));
                il.add(new JumpInsnNode(Opcodes.GOTO, lQuadLoop));
                il.add(lQuadDone);
                il.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{
                    "java/util/List", Opcodes.INTEGER, "[Lnet/minecraft/core/Direction;",
                    Opcodes.INTEGER, "java/util/ArrayList"
                }, 0, new Object[0]));
                il.add(new VarInsnNode(Opcodes.ALOAD, 4));
                il.add(new InsnNode(Opcodes.ARETURN));
                changed = true;
            }
        }

        return changed ? writeAndVerify(cn) : null;
    }

    // ==================== 1C. WeatherEffectRenderer_rainMixin ====================
    private static byte[] patchWeatherRainMixin(byte[] data, boolean checkOnly) {
        ClassNode cn = read(data);
        final String owner = cn.name;
        final String mDesc =
            "(Lnet/minecraft/client/multiplayer/ClientLevel;"
            + "Lnet/minecraft/core/BlockPos;"
            + "Lcom/llamalad7/mixinextras/injector/wrapoperation/Operation;)"
            + "Lnet/minecraft/world/level/biome/Biome$Precipitation;";
        MethodNode m = findMethod(cn, "moreculling$checkRainFrustum", mDesc);
        if (hasMethod(cn, "oalgo$isColumnVisible", "(Lnet/minecraft/client/renderer/culling/Frustum;DDDDDD)Z")
                && hasCall(m, owner, "oalgo$isColumnVisible", null)) {
            already++;
            return null;
        }
        pending++;
        if (checkOnly) return null;

        if (!hasField(cn, "oalgo$cubeInFrustum")) {
            cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                "oalgo$cubeInFrustum", "Ljava/lang/invoke/MethodHandle;", null, null));
        }
        if (!hasField(cn, "oalgo$cubeChecked")) {
            cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                "oalgo$cubeChecked", "Z", null, null));
        }
        if (!hasMethod(cn, "oalgo$isColumnVisible", "(Lnet/minecraft/client/renderer/culling/Frustum;DDDDDD)Z")) {
            MethodNode hv = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$isColumnVisible",
                "(Lnet/minecraft/client/renderer/culling/Frustum;DDDDDD)Z",
                null, null);
            InsnList il = hv.instructions;
            LabelNode lTryInitStart = new LabelNode();
            LabelNode lTryInitEnd = new LabelNode();
            LabelNode lCatchInit = new LabelNode();
            LabelNode lAfterInit = new LabelNode();
            LabelNode lTryInvokeStart = new LabelNode();
            LabelNode lTryInvokeEnd = new LabelNode();
            LabelNode lCatchInvoke = new LabelNode();
            LabelNode lFallback = new LabelNode();
            LabelNode lRetTrue = new LabelNode();
            LabelNode lRetFalse = new LabelNode();
            // locals: 0=frustum, 1..2=x0, 3..4=y0, 5..6=z0, 7..8=x1, 9..10=y1, 11..12=z1, 13=mh/tmp
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$cubeChecked", "Z"));
            il.add(new JumpInsnNode(Opcodes.IFNE, lAfterInit));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "oalgo$cubeChecked", "Z"));
            il.add(lTryInitStart);
            il.add(new LdcInsnNode(Type.getType("Lnet/minecraft/client/renderer/culling/Frustum;")));
            il.add(new LdcInsnNode("cubeInFrustum"));
            il.add(new IntInsnNode(Opcodes.BIPUSH, 6));
            il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Class"));
            for (int i = 0; i < 6; i++) {
                il.add(new InsnNode(Opcodes.DUP));
                il.add(new IntInsnNode(Opcodes.BIPUSH, i));
                il.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/lang/Double", "TYPE", "Ljava/lang/Class;"));
                il.add(new InsnNode(Opcodes.AASTORE));
            }
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getDeclaredMethod",
                "(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 13));
            il.add(new VarInsnNode(Opcodes.ALOAD, 13));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Method", "setAccessible", "(Z)V", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/invoke/MethodHandles", "lookup",
                "()Ljava/lang/invoke/MethodHandles$Lookup;", false));
            il.add(new VarInsnNode(Opcodes.ALOAD, 13));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/invoke/MethodHandles$Lookup", "unreflect",
                "(Ljava/lang/reflect/Method;)Ljava/lang/invoke/MethodHandle;", false));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "oalgo$cubeInFrustum", "Ljava/lang/invoke/MethodHandle;"));
            il.add(lTryInitEnd);
            il.add(new JumpInsnNode(Opcodes.GOTO, lAfterInit));
            il.add(lCatchInit);
            il.add(new FrameNode(Opcodes.F_NEW, 7, new Object[]{
                "net/minecraft/client/renderer/culling/Frustum",
                Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE,
                Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE
            }, 1, new Object[]{ "java/lang/Throwable" }));
            il.add(new InsnNode(Opcodes.POP));
            il.add(lAfterInit);
            il.add(new FrameNode(Opcodes.F_NEW, 7, new Object[]{
                "net/minecraft/client/renderer/culling/Frustum",
                Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE,
                Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE
            }, 0, new Object[0]));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$cubeInFrustum", "Ljava/lang/invoke/MethodHandle;"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 13));
            il.add(new VarInsnNode(Opcodes.ALOAD, 13));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lFallback));
            il.add(lTryInvokeStart);
            il.add(new VarInsnNode(Opcodes.ALOAD, 13));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.DLOAD, 1));
            il.add(new VarInsnNode(Opcodes.DLOAD, 3));
            il.add(new VarInsnNode(Opcodes.DLOAD, 9));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(DD)D", false));
            il.add(new VarInsnNode(Opcodes.DLOAD, 5));
            il.add(new VarInsnNode(Opcodes.DLOAD, 7));
            il.add(new VarInsnNode(Opcodes.DLOAD, 3));
            il.add(new VarInsnNode(Opcodes.DLOAD, 9));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(DD)D", false));
            il.add(new VarInsnNode(Opcodes.DLOAD, 11));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/invoke/MethodHandle", "invokeExact",
                "(Lnet/minecraft/client/renderer/culling/Frustum;DDDDDD)I", false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 14));
            il.add(new VarInsnNode(Opcodes.ILOAD, 14));
            il.add(new IntInsnNode(Opcodes.BIPUSH, -2));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPEQ, lRetTrue));
            il.add(new VarInsnNode(Opcodes.ILOAD, 14));
            il.add(new InsnNode(Opcodes.ICONST_M1));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPEQ, lRetTrue));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(lTryInvokeEnd);
            il.add(lRetTrue);
            il.add(new FrameNode(Opcodes.F_NEW, 7, new Object[]{
                "net/minecraft/client/renderer/culling/Frustum",
                Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE,
                Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE
            }, 0, new Object[0]));
            il.add(new InsnNode(Opcodes.ICONST_1));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(lCatchInvoke);
            il.add(new FrameNode(Opcodes.F_NEW, 7, new Object[]{
                "net/minecraft/client/renderer/culling/Frustum",
                Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE,
                Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE
            }, 1, new Object[]{ "java/lang/Throwable" }));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "oalgo$cubeInFrustum", "Ljava/lang/invoke/MethodHandle;"));
            il.add(lFallback);
            il.add(new FrameNode(Opcodes.F_NEW, 7, new Object[]{
                "net/minecraft/client/renderer/culling/Frustum",
                Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE,
                Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE
            }, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/world/phys/AABB"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.DLOAD, 1));
            il.add(new VarInsnNode(Opcodes.DLOAD, 3));
            il.add(new VarInsnNode(Opcodes.DLOAD, 5));
            il.add(new VarInsnNode(Opcodes.DLOAD, 7));
            il.add(new VarInsnNode(Opcodes.DLOAD, 9));
            il.add(new VarInsnNode(Opcodes.DLOAD, 11));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/world/phys/AABB", "<init>", "(DDDDDD)V", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/renderer/culling/Frustum",
                "isVisible", "(Lnet/minecraft/world/phys/AABB;)Z", false));
            il.add(new InsnNode(Opcodes.IRETURN));
            hv.tryCatchBlocks.add(new TryCatchBlockNode(lTryInitStart, lTryInitEnd, lCatchInit, "java/lang/Throwable"));
            hv.tryCatchBlocks.add(new TryCatchBlockNode(lTryInvokeStart, lTryInvokeEnd, lCatchInvoke, "java/lang/Throwable"));
            cn.methods.add(hv);
        }

        // Rewrite moreculling$checkRainFrustum cleanly
        resetMethod(m);
        InsnList il = m.instructions;
        LabelNode lEnabled = new LabelNode();
        LabelNode lCallOrig = new LabelNode();
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "ca/fxco/moreculling/MoreCulling",
            "CONFIG", "Lca/fxco/moreculling/config/MoreCullingConfig;"));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, "ca/fxco/moreculling/config/MoreCullingConfig",
            "rainCulling", "Z"));
        il.add(new JumpInsnNode(Opcodes.IFNE, lEnabled));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new InsnNode(Opcodes.ICONST_2));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new InsnNode(Opcodes.AASTORE));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.AASTORE));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
            "com/llamalad7/mixinextras/injector/wrapoperation/Operation",
            "call", "([Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/level/biome/Biome$Precipitation"));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lEnabled);
        il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{
            owner,
            "net/minecraft/client/multiplayer/ClientLevel",
            "net/minecraft/core/BlockPos",
            "com/llamalad7/mixinextras/injector/wrapoperation/Operation"
        }, 0, new Object[0]));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/client/Minecraft",
            "getInstance", "()Lnet/minecraft/client/Minecraft;", false));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/Minecraft",
            "levelExtractor", "Lnet/minecraft/client/renderer/extract/LevelExtractor;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "ca/fxco/moreculling/api/renderers/ExtendedLevelExtractor"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lCallOrig));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "ca/fxco/moreculling/api/renderers/ExtendedLevelExtractor"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
            "ca/fxco/moreculling/api/renderers/ExtendedLevelExtractor",
            "moreculling$getFrustum", "()Lnet/minecraft/client/renderer/culling/Frustum;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lCallOrig));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getX", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getZ", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new InsnNode(Opcodes.I2D));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC,
            "net/minecraft/world/level/levelgen/Heightmap$Types",
            "MOTION_BLOCKING", "Lnet/minecraft/world/level/levelgen/Heightmap$Types;"));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/multiplayer/ClientLevel",
            "getHeight", "(Lnet/minecraft/world/level/levelgen/Heightmap$Types;II)I", false));
        il.add(new InsnNode(Opcodes.I2D));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new InsnNode(Opcodes.I2D));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new InsnNode(Opcodes.I2D));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/level/LevelHeightAccessor",
            "getMaxY", "()I", true));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new InsnNode(Opcodes.I2D));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new InsnNode(Opcodes.I2D));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$isColumnVisible",
            "(Lnet/minecraft/client/renderer/culling/Frustum;DDDDDD)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lCallOrig));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/world/level/biome/Biome$Precipitation",
            "NONE", "Lnet/minecraft/world/level/biome/Biome$Precipitation;"));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lCallOrig);
        il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{
            owner,
            "net/minecraft/client/multiplayer/ClientLevel",
            "net/minecraft/core/BlockPos",
            "com/llamalad7/mixinextras/injector/wrapoperation/Operation"
        }, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new InsnNode(Opcodes.ICONST_2));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new InsnNode(Opcodes.AASTORE));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.AASTORE));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
            "com/llamalad7/mixinextras/injector/wrapoperation/Operation",
            "call", "([Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/level/biome/Biome$Precipitation"));
        il.add(new InsnNode(Opcodes.ARETURN));
        return writeAndVerify(cn);
    }

    // ==================== 1D. ItemFrameRenderer_cullMixin ====================
    private static byte[] patchItemFrameRenderer(byte[] data, boolean checkOnly) {
        ClassNode cn = read(data);
        final String mDesc =
            "(Lnet/minecraft/client/renderer/item/ItemStackRenderState;"
            + "Lcom/mojang/blaze3d/vertex/PoseStack;"
            + "Lnet/minecraft/client/renderer/SubmitNodeCollector;"
            + "III"
            + "Lcom/llamalad7/mixinextras/injector/wrapoperation/Operation;"
            + "Lnet/minecraft/client/renderer/entity/state/ItemFrameRenderState;)V";
        MethodNode m = findMethod(cn, "moreculling$cullItem", mDesc);
        if (!m.tryCatchBlocks.isEmpty()) {
            already++;
            return null;
        }
        pending++;
        if (checkOnly) return null;

        AbstractInsnNode tryStartAnchor = null;
        AbstractInsnNode tryEndAnchor = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (tryStartAnchor == null
                    && n instanceof FieldInsnNode fi
                    && fi.getOpcode() == Opcodes.PUTSTATIC
                    && "ca/fxco/moreculling/states/ItemRendererStates".equals(fi.owner)
                    && "ITEM_FRAME".equals(fi.name)) {
                tryStartAnchor = n;
            }
            if (tryStartAnchor != null
                    && n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEINTERFACE
                    && "com/llamalad7/mixinextras/injector/wrapoperation/Operation".equals(mi.owner)
                    && "call".equals(mi.name)) {
                AbstractInsnNode pop = nextReal(mi);
                if (pop != null && pop.getOpcode() == Opcodes.POP) {
                    tryEndAnchor = pop.getNext();
                    break;
                }
            }
        }
        if (tryStartAnchor == null || tryEndAnchor == null) {
            throw new IllegalStateException("PRECONDITION_MISMATCH: ItemFrameRenderer_cullMixin try anchors not found");
        }
        LabelNode lStart = new LabelNode();
        LabelNode lEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        m.instructions.insert(tryStartAnchor, lStart);
        m.instructions.insertBefore(tryEndAnchor, lEnd);

        InsnList handler = new InsnList();
        handler.add(lCatch);
        handler.add(new FrameNode(Opcodes.F_NEW, 9, new Object[]{
            cn.name,
            "net/minecraft/client/renderer/item/ItemStackRenderState",
            "com/mojang/blaze3d/vertex/PoseStack",
            "net/minecraft/client/renderer/SubmitNodeCollector",
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            "com/llamalad7/mixinextras/injector/wrapoperation/Operation",
            "net/minecraft/client/renderer/entity/state/ItemFrameRenderState"
        }, 1, new Object[]{ "java/lang/Throwable" }));
        handler.add(new VarInsnNode(Opcodes.ASTORE, 9));
        handler.add(new InsnNode(Opcodes.ACONST_NULL));
        handler.add(new FieldInsnNode(Opcodes.PUTSTATIC,
            "ca/fxco/moreculling/states/ItemRendererStates", "ITEM_FRAME",
            "Lnet/minecraft/client/renderer/entity/state/ItemFrameRenderState;"));
        handler.add(new InsnNode(Opcodes.ACONST_NULL));
        handler.add(new FieldInsnNode(Opcodes.PUTSTATIC,
            "ca/fxco/moreculling/states/ItemRendererStates", "CAMERA",
            "Lnet/minecraft/client/Camera;"));
        handler.add(new VarInsnNode(Opcodes.ALOAD, 9));
        handler.add(new InsnNode(Opcodes.ATHROW));
        m.instructions.add(handler);
        m.tryCatchBlocks.add(new TryCatchBlockNode(lStart, lEnd, lCatch, null));
        return writeAndVerify(cn);
    }

    // ==================== 2A. ImmediatelyFast MixinGuiRenderer ====================
    private static byte[] patchMixinGuiRenderer(byte[] data, boolean checkOnly) {
        ClassNode cn = read(data);
        final String owner = cn.name;
        MethodNode m = findMethod(cn, "prepareAnimatedItemAtlas",
            "(Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V");
        if (hasField(cn, "oalgo$animatedSet") && hasField(cn, "oalgo$collectAnimated")) {
            already++;
            return null;
        }
        pending++;
        if (checkOnly) return null;

        // Capture existing InvokeDynamic bootstrap handle so we emit zero synthetic BootstrapMethods.
        InvokeDynamicInsnNode origIndy = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof InvokeDynamicInsnNode indy && "accept".equals(indy.name)) {
                origIndy = indy;
                break;
            }
        }
        if (origIndy == null) {
            throw new IllegalStateException("PRECONDITION_MISMATCH: MixinGuiRenderer InvokeDynamic accept not found");
        }
        InvokeDynamicInsnNode clonedIndy = new InvokeDynamicInsnNode(
            origIndy.name, origIndy.desc, origIndy.bsm, origIndy.bsmArgs);

        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE, "oalgo$animatedSet",
            "Lit/unimi/dsi/fastutil/objects/ObjectOpenHashSet;",
            "Lit/unimi/dsi/fastutil/objects/ObjectOpenHashSet<Ljava/lang/Object;>;", null));
        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE, "oalgo$collectAnimated",
            "Ljava/util/function/Consumer;",
            "Ljava/util/function/Consumer<Lnet/minecraft/client/renderer/state/gui/GuiItemRenderState;>;", null));

        resetMethod(m);
        InsnList il = m.instructions;
        LabelNode lHaveSet = new LabelNode();
        LabelNode lReady = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "oalgo$animatedSet",
            "Lit/unimi/dsi/fastutil/objects/ObjectOpenHashSet;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHaveSet));
        il.add(new TypeInsnNode(Opcodes.NEW, "it/unimi/dsi/fastutil/objects/ObjectOpenHashSet"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL,
            "it/unimi/dsi/fastutil/objects/ObjectOpenHashSet", "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, owner, "oalgo$animatedSet",
            "Lit/unimi/dsi/fastutil/objects/ObjectOpenHashSet;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(clonedIndy);
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, owner, "oalgo$collectAnimated",
            "Ljava/util/function/Consumer;"));
        il.add(new JumpInsnNode(Opcodes.GOTO, lReady));
        il.add(lHaveSet);
        il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{
            owner,
            "org/spongepowered/asm/mixin/injection/callback/CallbackInfo",
            "it/unimi/dsi/fastutil/objects/ObjectOpenHashSet"
        }, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
            "it/unimi/dsi/fastutil/objects/ObjectOpenHashSet", "clear", "()V", false));
        il.add(lReady);
        il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{
            owner,
            "org/spongepowered/asm/mixin/injection/callback/CallbackInfo",
            "it/unimi/dsi/fastutil/objects/ObjectOpenHashSet"
        }, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "renderState",
            "Lnet/minecraft/client/renderer/state/gui/GuiRenderState;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "oalgo$collectAnimated",
            "Ljava/util/function/Consumer;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
            "net/minecraft/client/renderer/state/gui/GuiRenderState",
            "forEachItem", "(Ljava/util/function/Consumer;)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 16));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "cachedGuiScale", "I"));
        il.add(new InsnNode(Opcodes.IMUL));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, owner,
            "immediatelyFast$prepareAnimatedItemAtlas", "(Ljava/util/Set;I)Z", false));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, owner,
            "immediatelyFast$useAnimatedItemAtlas", "Z"));
        il.add(new InsnNode(Opcodes.RETURN));
        return writeAndVerify(cn);
    }

    // ==================== 2B. ParticleCore SynchronizedIdentityHashMap ====================
    private static byte[] patchSyncIdentityMap(byte[] data, boolean checkOnly) {
        ClassNode cn = read(data);
        final String owner = cn.name;
        MethodNode mForEach = findMethod(cn, "forEach", "(Ljava/util/function/BiConsumer;)V");
        if (hasMethod(cn, "oalgo$isAsync", "()Z") && hasCall(mForEach, owner, "oalgo$isAsync", "()Z")) {
            already++;
            return null;
        }
        pending++;
        if (checkOnly) return null;

        if (!hasMethod(cn, "oalgo$isAsync", "()Z")) {
            MethodNode h = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                "oalgo$isAsync", "()Z", null, null);
            InsnList il = h.instructions;
            LabelNode lFalse = new LabelNode();
            // PcConfigImpl impl = PcConfig.INSTANCE.getImpl();
            il.add(new FieldInsnNode(Opcodes.GETSTATIC,
                "me/fzzyhmstrs/particle_core/PcConfig", "INSTANCE",
                "Lme/fzzyhmstrs/particle_core/PcConfig;"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                "me/fzzyhmstrs/particle_core/PcConfig", "getImpl",
                "()Lme/fzzyhmstrs/particle_core/PcConfigImpl;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
            // ValidatedBoolean vb = impl.getAsynchronousTicking();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                "me/fzzyhmstrs/particle_core/PcConfigImpl", "getAsynchronousTicking",
                "()Lme/fzzyhmstrs/fzzy_config/validation/misc/ValidatedBoolean;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
            // return Boolean.TRUE.equals(vb.get());
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/lang/Boolean", "TRUE", "Ljava/lang/Boolean;"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                "me/fzzyhmstrs/fzzy_config/validation/misc/ValidatedBoolean", "get",
                "()Ljava/lang/Object;", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                "java/lang/Boolean", "equals", "(Ljava/lang/Object;)Z", false));
            il.add(new InsnNode(Opcodes.IRETURN));
            il.add(lFalse);
            il.add(new FrameNode(Opcodes.F_NEW, 0, new Object[0], 0, new Object[0]));
            il.add(new InsnNode(Opcodes.ICONST_0));
            il.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(h);
        }

        LabelNode lSync = new LabelNode();
        InsnList fast = new InsnList();
        fast.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$isAsync", "()Z", false));
        fast.add(new JumpInsnNode(Opcodes.IFNE, lSync));
        fast.add(new VarInsnNode(Opcodes.ALOAD, 0));
        fast.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "m", "Ljava/util/IdentityHashMap;"));
        fast.add(new VarInsnNode(Opcodes.ALOAD, 1));
        fast.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
            "java/util/IdentityHashMap", "forEach", "(Ljava/util/function/BiConsumer;)V", false));
        fast.add(new InsnNode(Opcodes.RETURN));
        fast.add(lSync);
        fast.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{
            owner, "java/util/function/BiConsumer"
        }, 0, new Object[0]));
        mForEach.instructions.insert(fast);
        return writeAndVerify(cn);
    }

    // ==================== 2C. ParticleCore ParticleEngineAsyncMixin ====================
    private static byte[] patchParticleEngineAsyncMixin(byte[] data, boolean checkOnly) {
        ClassNode cn = read(data);
        final String owner = cn.name;
        MethodNode mAdd = findMethod(cn, "particle_core_synchronizeParticleAdds",
            "(Ljava/util/Queue;Ljava/lang/Object;Lcom/llamalad7/mixinextras/injector/wrapoperation/Operation;)Z");
        MethodNode mTick = findMethod(cn, "particle_core_asyncParticleTicking",
            "(Ljava/util/Map;Ljava/util/function/BiConsumer;Lcom/llamalad7/mixinextras/injector/wrapoperation/Operation;)V");
        if (hasField(cn, "oalgo$asyncChecked")
                && hasField(cn, "oalgo$asyncEnabled")
                && hasFieldRef(mAdd, owner, "oalgo$asyncChecked")
                && hasFieldRef(mTick, owner, "oalgo$asyncChecked")) {
            already++;
            return null;
        }
        pending++;
        if (checkOnly) return null;

        if (!hasField(cn, "oalgo$asyncChecked")) {
            cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE,
                "oalgo$asyncChecked", "Z", null, null));
        }
        if (!hasField(cn, "oalgo$asyncEnabled")) {
            cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE,
                "oalgo$asyncEnabled", "Z", null, null));
        }

        if (!hasFieldRef(mTick, owner, "oalgo$asyncChecked")) {
            MethodInsnNode boolVal = null;
            for (AbstractInsnNode n = mTick.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi
                        && "java/lang/Boolean".equals(mi.owner)
                        && "booleanValue".equals(mi.name)
                        && "()Z".equals(mi.desc)) {
                    AbstractInsnNode nxt = nextReal(mi);
                    if (nxt instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNE) {
                        boolVal = mi;
                        break;
                    }
                }
            }
            if (boolVal == null) {
                throw new IllegalStateException("PRECONDITION_MISMATCH: particle_core_asyncParticleTicking async flag check not found");
            }
            InsnList pub = new InsnList();
            pub.add(new InsnNode(Opcodes.DUP));
            pub.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "oalgo$asyncEnabled", "Z"));
            pub.add(new InsnNode(Opcodes.ICONST_1));
            pub.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, "oalgo$asyncChecked", "Z"));
            mTick.instructions.insert(boolVal, pub);
        }

        if (!hasFieldRef(mAdd, owner, "oalgo$asyncChecked")) {
            LabelNode lLocked = new LabelNode();
            InsnList fast = new InsnList();
            fast.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$asyncChecked", "Z"));
            fast.add(new JumpInsnNode(Opcodes.IFEQ, lLocked));
            fast.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "oalgo$asyncEnabled", "Z"));
            fast.add(new JumpInsnNode(Opcodes.IFNE, lLocked));
            fast.add(new VarInsnNode(Opcodes.ALOAD, 3));
            fast.add(new InsnNode(Opcodes.ICONST_2));
            fast.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
            fast.add(new InsnNode(Opcodes.DUP));
            fast.add(new InsnNode(Opcodes.ICONST_0));
            fast.add(new VarInsnNode(Opcodes.ALOAD, 1));
            fast.add(new InsnNode(Opcodes.AASTORE));
            fast.add(new InsnNode(Opcodes.DUP));
            fast.add(new InsnNode(Opcodes.ICONST_1));
            fast.add(new VarInsnNode(Opcodes.ALOAD, 2));
            fast.add(new InsnNode(Opcodes.AASTORE));
            fast.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
                "com/llamalad7/mixinextras/injector/wrapoperation/Operation",
                "call", "([Ljava/lang/Object;)Ljava/lang/Object;", true));
            fast.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Boolean"));
            fast.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
            fast.add(new InsnNode(Opcodes.IRETURN));
            fast.add(lLocked);
            fast.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{
                owner, "java/util/Queue", "java/lang/Object",
                "com/llamalad7/mixinextras/injector/wrapoperation/Operation"
            }, 0, new Object[0]));
            mAdd.instructions.insert(fast);
        }

        return writeAndVerify(cn);
    }

    // ==================== 2D. ParticleCore CustomBlockCollisionSpliterator ====================
    private static byte[] patchCustomBlockCollisionSpliterator(byte[] data, boolean checkOnly) {
        ClassNode cn = read(data);
        final String owner = cn.name;
        MethodNode mInit = findMethod(cn, "<init>",
            "(Lnet/minecraft/world/level/CollisionGetter;Lnet/minecraft/world/entity/Entity;Lnet/minecraft/world/phys/AABB;ZZZ)V");
        MethodNode mNext = findMethod(cn, "computeNext", "()Lnet/minecraft/world/phys/shapes/VoxelShape;");
        boolean done = hasMethod(cn, "oalgo$getBoxShape", "()Lnet/minecraft/world/phys/shapes/VoxelShape;")
            && hasCall(mNext, owner, "oalgo$getBoxShape", "()Lnet/minecraft/world/phys/shapes/VoxelShape;")
            && hasCall(mNext, "net/minecraft/world/phys/shapes/Shapes", "empty", "()Lnet/minecraft/world/phys/shapes/VoxelShape;");
        if (done) {
            already++;
            return null;
        }
        pending++;
        if (checkOnly) return null;

        // 1. Drop ACC_FINAL on boxShape so lazy init outside <init> is valid.
        FieldNode fBoxShape = null;
        for (FieldNode f : cn.fields) {
            if ("boxShape".equals(f.name) && "Lnet/minecraft/world/phys/shapes/VoxelShape;".equals(f.desc)) {
                fBoxShape = f;
                break;
            }
        }
        if (fBoxShape == null) {
            throw new IllegalStateException("PRECONDITION_MISMATCH: CustomBlockCollisionSpliterator.boxShape missing");
        }
        fBoxShape.access &= ~Opcodes.ACC_FINAL;

        // 2. Stop eager Shapes.create(box) inside <init>.
        MethodInsnNode createCall = null;
        for (AbstractInsnNode n = mInit.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && "net/minecraft/world/phys/shapes/Shapes".equals(mi.owner)
                    && "create".equals(mi.name)
                    && "(Lnet/minecraft/world/phys/AABB;)Lnet/minecraft/world/phys/shapes/VoxelShape;".equals(mi.desc)) {
                createCall = mi;
                break;
            }
        }
        if (createCall == null) {
            throw new IllegalStateException("PRECONDITION_MISMATCH: CustomBlockCollisionSpliterator Shapes.create missing in <init>");
        }
        AbstractInsnNode loadBox = prevReal(createCall);
        if (!(loadBox instanceof VarInsnNode vb && vb.getOpcode() == Opcodes.ALOAD && vb.var == 3)) {
            throw new IllegalStateException("PRECONDITION_MISMATCH: expected ALOAD 3 before Shapes.create");
        }
        mInit.instructions.set(loadBox, new InsnNode(Opcodes.ACONST_NULL));
        mInit.instructions.remove(createCall);

        // 3. Add private VoxelShape oalgo$getBoxShape() helper.
        if (!hasMethod(cn, "oalgo$getBoxShape", "()Lnet/minecraft/world/phys/shapes/VoxelShape;")) {
            MethodNode h = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC,
                "oalgo$getBoxShape", "()Lnet/minecraft/world/phys/shapes/VoxelShape;", null, null);
            InsnList il = h.instructions;
            LabelNode lRet = new LabelNode();
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "boxShape", "Lnet/minecraft/world/phys/shapes/VoxelShape;"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, lRet));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "box", "Lnet/minecraft/world/phys/AABB;"));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
                "net/minecraft/world/phys/shapes/Shapes", "create",
                "(Lnet/minecraft/world/phys/AABB;)Lnet/minecraft/world/phys/shapes/VoxelShape;", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, owner, "boxShape", "Lnet/minecraft/world/phys/shapes/VoxelShape;"));
            il.add(lRet);
            il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{
                owner, "net/minecraft/world/phys/shapes/VoxelShape"
            }, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(h);
        }

        // 4. Find loop head label (right before first ALOAD 0 in computeNext).
        LabelNode lLoop = null;
        for (AbstractInsnNode n = mNext.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LabelNode ln) {
                lLoop = ln;
            } else if (n.getOpcode() >= 0) {
                break;
            }
        }
        if (lLoop == null) {
            lLoop = new LabelNode();
            mNext.instructions.insert(lLoop);
        }

        // 5. Fast-skip Shapes.empty() immediately after getCollisionShape -> ASTORE 7.
        AbstractInsnNode shapeStore = null;
        for (AbstractInsnNode n = mNext.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && "net/minecraft/world/level/block/state/BlockState".equals(mi.owner)
                    && "getCollisionShape".equals(mi.name)) {
                AbstractInsnNode st = nextReal(mi);
                if (st instanceof VarInsnNode vs && vs.getOpcode() == Opcodes.ASTORE && vs.var == 7) {
                    shapeStore = st;
                    break;
                }
            }
        }
        if (shapeStore == null) {
            throw new IllegalStateException("PRECONDITION_MISMATCH: CustomBlockCollisionSpliterator ASTORE 7 not found");
        }
        InsnList skipEmptyRef = new InsnList();
        skipEmptyRef.add(new VarInsnNode(Opcodes.ALOAD, 7));
        skipEmptyRef.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
            "net/minecraft/world/phys/shapes/Shapes", "empty",
            "()Lnet/minecraft/world/phys/shapes/VoxelShape;", false));
        skipEmptyRef.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lLoop));
        mNext.instructions.insert(shapeStore, skipEmptyRef);

        // 6. Fast-skip shape.isEmpty() BEFORE second VoxelShape.move(DDD) (non-full-cube path).
        int moveCount = 0;
        AbstractInsnNode secondMoveStart = null;
        for (AbstractInsnNode n = mNext.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && "net/minecraft/world/phys/shapes/VoxelShape".equals(mi.owner)
                    && "move".equals(mi.name)
                    && "(DDD)Lnet/minecraft/world/phys/shapes/VoxelShape;".equals(mi.desc)) {
                moveCount++;
                if (moveCount == 2) {
                    // Walk back to ALOAD 7 before move arguments (preserving preceding FrameNode!).
                    AbstractInsnNode cur = prevReal(mi);
                    for (int k = 0; k < 6 && cur != null; k++) cur = prevReal(cur);
                    if (cur instanceof VarInsnNode va && va.getOpcode() == Opcodes.ALOAD && va.var == 7) {
                        secondMoveStart = va;
                    }
                    break;
                }
            }
        }
        if (secondMoveStart == null) {
            throw new IllegalStateException("PRECONDITION_MISMATCH: CustomBlockCollisionSpliterator second VoxelShape.move not found");
        }
        InsnList skipEmpty = new InsnList();
        skipEmpty.add(new VarInsnNode(Opcodes.ALOAD, 7));
        skipEmpty.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
            "net/minecraft/world/phys/shapes/VoxelShape", "isEmpty", "()Z", false));
        skipEmpty.add(new JumpInsnNode(Opcodes.IFNE, lLoop));
        mNext.instructions.insertBefore(secondMoveStart, skipEmpty);

        // 7. Replace GETFIELD boxShape with INVOKEVIRTUAL oalgo$getBoxShape().
        int boxGet = 0;
        for (AbstractInsnNode n = mNext.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi
                    && fi.getOpcode() == Opcodes.GETFIELD
                    && owner.equals(fi.owner)
                    && "boxShape".equals(fi.name)) {
                mNext.instructions.set(fi, new MethodInsnNode(
                    Opcodes.INVOKEVIRTUAL, owner, "oalgo$getBoxShape",
                    "()Lnet/minecraft/world/phys/shapes/VoxelShape;", false));
                boxGet++;
            }
        }
        if (boxGet != 1) {
            throw new IllegalStateException("PRECONDITION_MISMATCH: CustomBlockCollisionSpliterator boxShape GETFIELD count=" + boxGet);
        }

        return writeAndVerify(cn);
    }

    // ==================== 2E. ParticleCore ParticleMoveAdjustMixin ====================
    private static byte[] patchParticleMoveAdjustMixin(byte[] data, boolean checkOnly) {
        ClassNode cn = read(data);
        final String desc =
            "(Lnet/minecraft/world/phys/Vec3;Lnet/minecraft/world/phys/AABB;"
            + "Lnet/minecraft/world/level/Level;ZZZ)Lnet/minecraft/world/phys/Vec3;";
        MethodNode m = findMethod(cn, "adjustMovementForCollisions", desc);
        if (!hasCall(m, "com/google/common/collect/ImmutableList", "builderWithExpectedSize", null)) {
            already++;
            return null;
        }
        pending++;
        if (checkOnly) return null;

        resetMethod(m);
        InsnList il = m.instructions;
        LabelNode lLoop = new LabelNode();
        LabelNode lHaveList = new LabelNode();
        LabelNode lDone = new LabelNode();
        // CustomBlockCollisionSpliterator it = new CustomBlockCollisionSpliterator(
        //     level, null, box.expandTowards(movement), checkX, checkY, checkZ);
        il.add(new TypeInsnNode(Opcodes.NEW, "me/fzzyhmstrs/particle_core/CustomBlockCollisionSpliterator"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/phys/AABB",
            "expandTowards", "(Lnet/minecraft/world/phys/Vec3;)Lnet/minecraft/world/phys/AABB;", false));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL,
            "me/fzzyhmstrs/particle_core/CustomBlockCollisionSpliterator", "<init>",
            "(Lnet/minecraft/world/level/CollisionGetter;Lnet/minecraft/world/entity/Entity;Lnet/minecraft/world/phys/AABB;ZZZ)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));
        il.add(lLoop);
        il.add(new FrameNode(Opcodes.F_NEW, 8, new Object[]{
            "net/minecraft/world/phys/Vec3",
            "net/minecraft/world/phys/AABB",
            "net/minecraft/world/level/Level",
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            "me/fzzyhmstrs/particle_core/CustomBlockCollisionSpliterator",
            "java/util/ArrayList"
        }, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
            "com/google/common/collect/AbstractIterator", "hasNext", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
            "com/google/common/collect/AbstractIterator", "next", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/phys/shapes/VoxelShape"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHaveList));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new InsnNode(Opcodes.ICONST_4));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));
        il.add(lHaveList);
        il.add(new FrameNode(Opcodes.F_NEW, 9, new Object[]{
            "net/minecraft/world/phys/Vec3",
            "net/minecraft/world/phys/AABB",
            "net/minecraft/world/level/Level",
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            "me/fzzyhmstrs/particle_core/CustomBlockCollisionSpliterator",
            "java/util/ArrayList",
            "net/minecraft/world/phys/shapes/VoxelShape"
        }, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        il.add(lDone);
        il.add(new FrameNode(Opcodes.F_NEW, 8, new Object[]{
            "net/minecraft/world/phys/Vec3",
            "net/minecraft/world/phys/AABB",
            "net/minecraft/world/level/Level",
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            "me/fzzyhmstrs/particle_core/CustomBlockCollisionSpliterator",
            "java/util/ArrayList"
        }, 0, new Object[0]));
        LabelNode lCall = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lCall));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lCall);
        il.add(new FrameNode(Opcodes.F_NEW, 8, new Object[]{
            "net/minecraft/world/phys/Vec3",
            "net/minecraft/world/phys/AABB",
            "net/minecraft/world/level/Level",
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            "me/fzzyhmstrs/particle_core/CustomBlockCollisionSpliterator",
            "java/util/ArrayList"
        }, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "adjustMovementForCollisions",
            "(Lnet/minecraft/world/phys/Vec3;Lnet/minecraft/world/phys/AABB;Ljava/util/List;ZZZ)Lnet/minecraft/world/phys/Vec3;", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        return writeAndVerify(cn);
    }

    // ==================== 3A. Alternate Current WireHandler ====================
    private static byte[] patchWireHandler(byte[] data, boolean checkOnly) {
        ClassNode cn = read(data);
        final String owner = "alternate/current/wire/WireHandler";
        MethodNode m = findMethod(cn, "getOrAddNode",
            "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;)Lalternate/current/wire/Node;");
        if (!hasCall(m, "it/unimi/dsi/fastutil/longs/Long2ObjectMap", "compute", null)) {
            already++;
            return null;
        }
        pending++;
        if (checkOnly) return null;

        resetMethod(m);
        InsnList il = m.instructions;
        LabelNode lHaveState = new LabelNode();
        LabelNode lCreate = new LabelNode();
        LabelNode lNotNull = new LabelNode();
        LabelNode lRetNode = new LabelNode();
        // long key = pos.asLong(); (slots 3..4)
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "asLong", "()J", false));
        il.add(new VarInsnNode(Opcodes.LSTORE, 3));
        // Node node = this.nodes.get(key); (slot 5)
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "nodes", "Lit/unimi/dsi/fastutil/longs/Long2ObjectMap;"));
        il.add(new VarInsnNode(Opcodes.LLOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
            "it/unimi/dsi/fastutil/longs/Long2ObjectMap", "get", "(J)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "alternate/current/wire/Node"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lNotNull));
        // BlockState effective = state != null ? state : level.getBlockState(pos);
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHaveState));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "level", "Lnet/minecraft/server/level/ServerLevel;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerLevel",
            "getBlockState", "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;", false));
        il.add(new JumpInsnNode(Opcodes.GOTO, lCreate));
        il.add(lHaveState);
        il.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{
            owner,
            "net/minecraft/core/BlockPos",
            "net/minecraft/world/level/block/state/BlockState",
            Opcodes.LONG,
            "alternate/current/wire/Node"
        }, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(lCreate);
        il.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{
            owner,
            "net/minecraft/core/BlockPos",
            "net/minecraft/world/level/block/state/BlockState",
            Opcodes.LONG,
            "alternate/current/wire/Node"
        }, 1, new Object[]{ "net/minecraft/world/level/block/state/BlockState" }));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, owner, "getNextNode",
            "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;)Lalternate/current/wire/Node;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "nodes", "Lit/unimi/dsi/fastutil/longs/Long2ObjectMap;"));
        il.add(new VarInsnNode(Opcodes.LLOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
            "it/unimi/dsi/fastutil/longs/Long2ObjectMap", "put", "(JLjava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lNotNull);
        il.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{
            owner,
            "net/minecraft/core/BlockPos",
            "net/minecraft/world/level/block/state/BlockState",
            Opcodes.LONG,
            "alternate/current/wire/Node"
        }, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, "alternate/current/wire/Node", "invalid", "Z"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRetNode));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, owner, "revalidateNode",
            "(Lalternate/current/wire/Node;)Lalternate/current/wire/Node;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        LabelNode lRetReval = new LabelNode();
        il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lRetReval));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "nodes", "Lit/unimi/dsi/fastutil/longs/Long2ObjectMap;"));
        il.add(new VarInsnNode(Opcodes.LLOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
            "it/unimi/dsi/fastutil/longs/Long2ObjectMap", "put", "(JLjava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(lRetReval);
        il.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{
            owner,
            "net/minecraft/core/BlockPos",
            "net/minecraft/world/level/block/state/BlockState",
            Opcodes.LONG,
            "alternate/current/wire/Node",
            "alternate/current/wire/Node"
        }, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lRetNode);
        il.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{
            owner,
            "net/minecraft/core/BlockPos",
            "net/minecraft/world/level/block/state/BlockState",
            Opcodes.LONG,
            "alternate/current/wire/Node"
        }, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new InsnNode(Opcodes.ARETURN));
        return writeAndVerify(cn);
    }

    // ==================== 3B. Alternate Current RedstoneWireBlockMixin ====================
    private static boolean hasInstanceofIServerLevel(MethodNode m) {
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti
                    && ti.getOpcode() == Opcodes.INSTANCEOF
                    && "alternate/current/interfaces/mixin/IServerLevel".equals(ti.desc)) {
                return true;
            }
        }
        return false;
    }

    private static byte[] patchRedstoneWireBlockMixin(byte[] data, boolean checkOnly) {
        ClassNode cn = read(data);
        boolean changed = false;
        String[][] specs = {
            {
                "alternate_current$onPlace",
                "(Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;ZLorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V",
                "place"
            },
            {
                "alternate_current$onNeighborChanged",
                "(Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/Block;Lnet/minecraft/world/level/redstone/Orientation;ZLorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V",
                "neighbor"
            }
        };
        for (String[] sp : specs) {
            MethodNode m = findMethod(cn, sp[0], sp[1]);
            if (hasInstanceofIServerLevel(m)) {
                already++;
                continue;
            }
            pending++;
            if (checkOnly) continue;
            LabelNode lOk = new LabelNode();
            InsnList guard = new InsnList();
            guard.add(new VarInsnNode(Opcodes.ALOAD, 2));
            guard.add(new TypeInsnNode(Opcodes.INSTANCEOF, "alternate/current/interfaces/mixin/IServerLevel"));
            guard.add(new JumpInsnNode(Opcodes.IFNE, lOk));
            guard.add(new InsnNode(Opcodes.RETURN));
            guard.add(lOk);
            if ("place".equals(sp[2])) {
                guard.add(new FrameNode(Opcodes.F_NEW, 7, new Object[]{
                    cn.name,
                    "net/minecraft/world/level/block/state/BlockState",
                    "net/minecraft/world/level/Level",
                    "net/minecraft/core/BlockPos",
                    "net/minecraft/world/level/block/state/BlockState",
                    Opcodes.INTEGER,
                    "org/spongepowered/asm/mixin/injection/callback/CallbackInfo"
                }, 0, new Object[0]));
            } else {
                guard.add(new FrameNode(Opcodes.F_NEW, 8, new Object[]{
                    cn.name,
                    "net/minecraft/world/level/block/state/BlockState",
                    "net/minecraft/world/level/Level",
                    "net/minecraft/core/BlockPos",
                    "net/minecraft/world/level/block/Block",
                    "net/minecraft/world/level/redstone/Orientation",
                    Opcodes.INTEGER,
                    "org/spongepowered/asm/mixin/injection/callback/CallbackInfo"
                }, 0, new Object[0]));
            }
            m.instructions.insert(guard);
            changed = true;
        }
        return changed ? writeAndVerify(cn) : null;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        String kind = args[1];
        Path inPath = Paths.get(args[2]);
        Path outPath = args.length > 3 ? Paths.get(args[3]) : null;
        boolean checkOnly = "check".equals(mode);
        byte[] raw = Files.readAllBytes(inPath);
        byte[] out;
        switch (kind) {
            case "painting" -> out = patchPaintingRenderer(raw, checkOnly);
            case "culling_utils" -> out = patchCullingUtils(raw, checkOnly);
            case "weather_rain" -> out = patchWeatherRainMixin(raw, checkOnly);
            case "item_frame" -> out = patchItemFrameRenderer(raw, checkOnly);
            case "gui_renderer" -> out = patchMixinGuiRenderer(raw, checkOnly);
            case "sync_id_map" -> out = patchSyncIdentityMap(raw, checkOnly);
            case "particle_async" -> out = patchParticleEngineAsyncMixin(raw, checkOnly);
            case "particle_collision" -> out = patchCustomBlockCollisionSpliterator(raw, checkOnly);
            case "particle_move" -> out = patchParticleMoveAdjustMixin(raw, checkOnly);
            case "wire_handler" -> out = patchWireHandler(raw, checkOnly);
            case "redstone_mixin" -> out = patchRedstoneWireBlockMixin(raw, checkOnly);
            default -> throw new IllegalArgumentException("Unknown kind: " + kind);
        }
        if (!checkOnly && out != null) {
            Files.write(outPath, out);
        }
        System.out.println("COUNTS pending=" + pending + " already=" + already + " wrote=" + (out != null));
    }
}
"""

CLASS_SPECS: dict[str, list[tuple[str, str]]] = {
    MORECULLING_JAR: [
        ("painting", "ca/fxco/moreculling/mixin/renderers/PaintingRenderer_faceCullingMixin.class"),
        ("culling_utils", "ca/fxco/moreculling/utils/CullingUtils.class"),
        ("weather_rain", "ca/fxco/moreculling/mixin/WeatherEffectRenderer_rainMixin.class"),
        ("item_frame", "ca/fxco/moreculling/mixin/entities/ItemFrameRenderer_cullMixin.class"),
    ],
    CLIENTQOL_JAR: [
        ("gui_renderer", "net/raphimc/immediatelyfast/injection/mixins/batch_animated_item_updates/MixinGuiRenderer.class"),
        ("sync_id_map", "me/fzzyhmstrs/particle_core/SynchronizedIdentityHashMap.class"),
        ("particle_async", "me/fzzyhmstrs/particle_core/mixins/ParticleEngineAsyncMixin.class"),
        ("particle_collision", "me/fzzyhmstrs/particle_core/CustomBlockCollisionSpliterator.class"),
        ("particle_move", "me/fzzyhmstrs/particle_core/mixins/ParticleMoveAdjustMixin.class"),
    ],
    PERFUTILS_JAR: [
        ("wire_handler", "alternate/current/wire/WireHandler.class"),
        ("redstone_mixin", "alternate/current/mixin/RedstoneWireBlockMixin.class"),
    ],
}


def check_bad_jij(jar_path: Path) -> list[str]:
    bad: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        for info in zf.infolist():
            if info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar"):
                if info.compress_type != zipfile.ZIP_STORED:
                    bad.append(f"not_stored:{info.filename}")
    return bad


def process_png_assets(jar_path: Path, check_only: bool) -> tuple[int, int, dict[str, bytes]]:
    from PIL import Image

    pending = 0
    already = 0
    repl: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for entry, (target_w, target_h) in PNG_TARGETS.items():
            if entry not in names:
                raise RuntimeError(f"PRECONDITION_MISMATCH: missing {entry} in {jar_path.name}")
            raw = zf.read(entry)
            with Image.open(io.BytesIO(raw)) as im:
                w, h = im.size
                if w <= target_w and h <= target_h:
                    already += 1
                    continue
                pending += 1
                if check_only:
                    continue
                resized = im.resize((target_w, target_h), Image.Resampling.LANCZOS)
                buf = io.BytesIO()
                resized.save(buf, format="PNG", optimize=True)
                data = buf.getvalue()
                if len(data) < len(raw):
                    repl[entry] = data
                else:
                    # Should never happen for 2000px -> 256/512px, fail safe if it does.
                    already += 1
                    pending -= 1
    return pending, already, repl


def compile_helper(tmp_dir: Path) -> tuple[Path, str, str]:
    javac_exe, java_exe = find_java_tools()
    asm_cp = find_asm_classpath()
    src = tmp_dir / "PatchOptCullingPerf.java"
    src.write_text(JAVA_SOURCE, encoding="utf-8")
    proc = subprocess.run(
        [javac_exe, "-cp", asm_cp, "-d", str(tmp_dir), str(src)],
        capture_output=True,
        text=True,
        errors="replace",
    )
    if proc.returncode != 0:
        raise RuntimeError(f"javac failed:\n{proc.stdout}\n{proc.stderr}")
    return tmp_dir, asm_cp, java_exe


def run_on_jar(
    jar_path: Path,
    jar_name: str,
    mode: str,
    cls_dir: Path,
    asm_cp: str,
    java_exe: str,
    work_dir: Path,
) -> tuple[int, int]:
    check_only = mode == "check"
    total_pending = 0
    total_already = 0
    repl: dict[str, bytes] = {}
    cp = f"{cls_dir}{';' if sys.platform == 'win32' else ':'}{asm_cp}"

    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for kind, entry in CLASS_SPECS[jar_name]:
            if entry not in names:
                raise RuntimeError(f"PRECONDITION_MISMATCH: missing {entry} in {jar_path.name}")
            in_file = work_dir / f"{kind}.in.class"
            out_file = work_dir / f"{kind}.out.class"
            in_file.write_bytes(zf.read(entry))
            if out_file.exists():
                out_file.unlink()
            cmd = [java_exe, "-cp", cp, "PatchOptCullingPerf", mode, kind, str(in_file)]
            if not check_only:
                cmd.append(str(out_file))
            proc = subprocess.run(cmd, capture_output=True, text=True, errors="replace")
            if proc.returncode != 0:
                raise RuntimeError(
                    f"ASM helper failed on {jar_name}!{entry} ({kind}):\n{proc.stdout}\n{proc.stderr}"
                )
            p_cnt = 0
            a_cnt = 0
            wrote = False
            for line in proc.stdout.splitlines():
                if line.startswith("COUNTS "):
                    for tok in line.split()[1:]:
                        k, v = tok.split("=", 1)
                        if k == "pending":
                            p_cnt = int(v)
                        elif k == "already":
                            a_cnt = int(v)
                        elif k == "wrote":
                            wrote = v == "true"
            total_pending += p_cnt
            total_already += a_cnt
            if not check_only and wrote and out_file.is_file():
                repl[entry] = out_file.read_bytes()

    if jar_name == PERFUTILS_JAR:
        pp, pa, png_repl = process_png_assets(jar_path, check_only)
        total_pending += pp
        total_already += pa
        repl.update(png_repl)

    if check_only:
        status = "PATCHED" if total_pending == 0 else "UNPATCHED"
        print(f"{status} {jar_name} (pending={total_pending} already={total_already})")
        return total_pending, total_already

    bad_before = check_bad_jij(jar_path)
    if bad_before:
        raise RuntimeError(f"bad_jij before rewrite in {jar_name}: {bad_before}")
    if not repl:
        print(f"ALREADY_PATCHED {jar_name} (already={total_already})")
        return 0, total_already
    rewrite_jar_atomic(jar_path, repl)
    verify_zip_integrity(jar_path)
    bad_after = check_bad_jij(jar_path)
    if bad_after:
        raise RuntimeError(f"bad_jij after rewrite in {jar_name}: {bad_after}")
    print(
        f"APPLIED {jar_name} (pending={total_pending} already={total_already} "
        f"entries={len(repl)} sha256={sha256_file(jar_path)})"
    )
    return total_pending, total_already


def self_test(mods_dir: Path, cls_dir: Path, asm_cp: str, java_exe: str) -> int:
    all_ok = True
    with tempfile.TemporaryDirectory(prefix="opt_cull_st_") as td:
        troot = Path(td)
        for jar_name in ALL_JARS:
            src = mods_dir / jar_name
            dir_a = troot / "a" / jar_name
            dir_b = troot / "b" / jar_name
            dir_n = troot / "neg" / jar_name
            for d in (dir_a, dir_b, dir_n):
                d.mkdir(parents=True, exist_ok=True)
            a, b, neg = dir_a / jar_name, dir_b / jar_name, dir_n / jar_name
            shutil.copy2(src, a)
            shutil.copy2(src, b)
            with zipfile.ZipFile(neg, "w") as zout:
                zout.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")

            w = troot / f"work_{jar_name}"
            w.mkdir()
            run_on_jar(a, jar_name, "apply", cls_dir, asm_cp, java_exe, w)
            chk_p, _ = run_on_jar(a, jar_name, "check", cls_dir, asm_cp, java_exe, w)
            h1 = sha256_file(a)
            run_on_jar(a, jar_name, "apply", cls_dir, asm_cp, java_exe, w)
            h2 = sha256_file(a)
            run_on_jar(b, jar_name, "apply", cls_dir, asm_cp, java_exe, w)
            hb = sha256_file(b)

            neg_ok = False
            try:
                run_on_jar(neg, jar_name, "check", cls_dir, asm_cp, java_exe, w)
            except RuntimeError as exc:
                neg_ok = "PRECONDITION_MISMATCH" in str(exc)

            with zipfile.ZipFile(a, "r") as zf:
                tz = zf.testzip()
                names = zf.namelist()
                dups = len(names) - len(set(names))
            bad_jij = check_bad_jij(a)
            idem = (chk_p == 0 and h1 == h2)
            det = (h1 == hb)
            ok = idem and det and neg_ok and tz is None and dups == 0 and not bad_jij
            print(
                f"SELF_TEST[{jar_name}] IDEM={idem} DET={det} NEG={neg_ok} "
                f"testzip={tz} dups={dups} bad_jij={bad_jij} sha256={h1}"
            )
            all_ok &= ok
    return 0 if all_ok else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true", help="Exit 0 if all patched, 1 if any unpatched")
    g.add_argument("--apply", action="store_true", help="Apply patches atomically")
    g.add_argument("--self-test", action="store_true", help="Verify idempotency, determinism, negative check")
    ap.add_argument("mods_dir", nargs="?", help="Directory containing target mod JARs")
    ap.add_argument("--mods", dest="mods_opt", help="Directory containing target mod JARs")
    args = ap.parse_args()

    mods = args.mods_opt or args.mods_dir
    if not mods:
        ap.error("--mods <dir> (or positional mods_dir) is required")
    mods_dir = Path(mods)
    for jar_name in ALL_JARS:
        if not (mods_dir / jar_name).is_file():
            raise FileNotFoundError(mods_dir / jar_name)

    with tempfile.TemporaryDirectory(prefix="opt_cull_asm_") as td:
        tdir = Path(td)
        cls_dir, asm_cp, java_exe = compile_helper(tdir)
        if args.self_test:
            return self_test(mods_dir, cls_dir, asm_cp, java_exe)
        mode = "check" if args.check else "apply"
        pending_total = 0
        for jar_name in ALL_JARS:
            w = tdir / f"w_{jar_name}"
            w.mkdir()
            p_cnt, _ = run_on_jar(mods_dir / jar_name, jar_name, mode, cls_dir, asm_cp, java_exe, w)
            pending_total += p_cnt
        if args.check and pending_total > 0:
            return 1
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
