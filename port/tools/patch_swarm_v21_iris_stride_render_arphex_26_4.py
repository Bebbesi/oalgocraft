#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for PR #312:
Iris CPU BufferBuilder stride safety, MC 26.4 OIT RenderLevelStageEvent migration,
and ArPhEx Creative section-header hardening.

Targets:
  1. --target mcjty (McJty-Suite-26.4.jar):
     - mcjty/rftoolsbuilder/shapes/ScanMesh + ScanMesh$Builder:
       Wrap BufferBuilder construction with Iris ImmediateState.skipExtension=TRUE
       (reflection-cached, no-op when Iris absent) and derive actual byte stride in
       ScanMesh.capture via oalgo$resolveStride(defaultStride, meshData, vertexBuffer)
       so cached scanner meshes never corrupt under Iris 52B/56B extended formats.
  2. --target lodestone (lodestone-26.4-1.8.2.jar, preserves #300 ShaderUniformHandler):
     - LodestoneBufferSource, BedrockGeometryModel, IndexedModel,
       LodestoneScreenParticleRenderType$1:
       Wrap direct custom-pipeline BufferBuilder instantiations with
       LodestoneBufferSource.oalgo$newBufferBuilder (Iris skipExtension guard).
  3. --target arphex (arphex-26.4.jar, preserves #304 ExtraCreativeSectionsMixin showTab):
     - AnimatedWorldMesh, StaticWorldMesh$Capture, WorldRendererSupport$Geometry,
       ProceduralSky:
       Wrap custom GPU-upload BufferBuilder instantiations with
       AnimatedWorldMesh.oalgo$newBufferBuilder (Iris skipExtension guard).
     - net/arphex/mixin/ExtraCreativeSectionsMixin:
       Add @Shadow selectedTab, sync extraTriggersTab before applying sections,
       guard extraTriggersDrawHeaders against tab mismatch or active search text,
       and draw a clean vanilla-panel backdrop + 1px divider behind section header
       rows so labels render cleanly over empty padding slots.
  4. --target arsnouveau (ArsNouveau-Suite-26.4.jar, preserves #302):
     - ClientEvents.renderWorldLastEvent: migrate AfterTranslucentBlocks ->
       AfterOpaqueFeatures so LightManager.updateAll runs under MC 26.4 OIT
       (executeOit skips executeClassicTransparency's AfterTranslucentBlocks).
     - ScryEvents.{onRenderHighlights, renderScry}: migrate AfterWeather ->
       AfterOpaqueFeatures so scrying/ritual GlowParticleData highlights render
       under MC 26.4 OIT (executeOit skips AfterWeather).

Note: FramedBlocks-12.0.0.jar GhostBlockRenderConfig.setupSamplers was audited and
confirmed provably safe (only fetches preloaded ClientUtils.BLOCK_ATLAS and
GameRenderer.overlayTexture; zero mid-RenderPass writeToTexture hazard).

Uses ClassWriter.COMPUTE_MAXS + explicit FrameNodes ONLY (ZERO COMPUTE_FRAMES).
Strict bytecode precondition guards return exit code 2 on mismatch.
Deterministic ZIP timestamps (1980-01-01 00:00:00) and sorted entries.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import zipfile

ZIP_DT = (1980, 1, 1, 0, 0, 0)

TARGET_CLASSES: dict[str, tuple[str, ...]] = {
    "mcjty": (
        "mcjty/rftoolsbuilder/shapes/ScanMesh.class",
        "mcjty/rftoolsbuilder/shapes/ScanMesh$Builder.class",
    ),
    "lodestone": (
        "team/lodestar/lodestone/systems/rendering/buffer/LodestoneBufferSource.class",
        "team/lodestar/lodestone/systems/model/geo/BedrockGeometryModel.class",
        "team/lodestar/lodestone/systems/model/obj/IndexedModel.class",
        "team/lodestar/lodestone/systems/particle/render_types/LodestoneScreenParticleRenderType$1.class",
    ),
    "arphex": (
        "net/arphex/client/renderer/AnimatedWorldMesh.class",
        "net/arphex/client/renderer/StaticWorldMesh$Capture.class",
        "net/arphex/client/renderer/WorldRendererSupport$Geometry.class",
        "net/arphex/client/renderer/ProceduralSky.class",
        "net/arphex/mixin/ExtraCreativeSectionsMixin.class",
    ),
    "arsnouveau": (
        "com/hollingsworth/arsnouveau/client/events/ClientEvents.class",
        "com/hollingsworth/arsnouveau/common/event/ScryEvents.class",
    ),
}

JAVA_PATCHER_SRC = r'''
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import java.nio.file.*;
import java.util.*;

public final class V21IrisStrideRenderArphexPatcher {
    static final int RC_OK = 0;
    static final int RC_NEEDS_PATCH = 1;
    static final int RC_PRECOND_FAIL = 2;

    static final String BB_OWNER = "com/mojang/blaze3d/vertex/BufferBuilder";
    static final String BBB_OWNER = "com/mojang/blaze3d/vertex/ByteBufferBuilder";
    static final String TOPO_OWNER = "com/mojang/renderpearl/api/pipeline/PrimitiveTopology";
    static final String VF_OWNER = "com/mojang/blaze3d/vertex/VertexFormat";
    static final String MESHDATA_OWNER = "com/mojang/blaze3d/vertex/MeshData";
    static final String DRAWSTATE_OWNER = "com/mojang/blaze3d/vertex/MeshData$DrawState";
    static final String BB_INIT_DESC = "(L" + BBB_OWNER + ";L" + TOPO_OWNER + ";L" + VF_OWNER + ";)V";
    static final String NEW_BB_DESC = "(L" + BBB_OWNER + ";L" + TOPO_OWNER + ";L" + VF_OWNER + ";)L" + BB_OWNER + ";";

    static final String FIELD_IRIS_RESOLVED = "oalgo$irisResolved";
    static final String FIELD_IRIS_SKIP_TL = "oalgo$irisSkipExtension";
    static final String METHOD_GET_TL = "oalgo$getIrisSkipExtension";
    static final String METHOD_NEW_BB = "oalgo$newBufferBuilder";
    static final String METHOD_RESOLVE_STRIDE = "oalgo$resolveStride";
    static final String METHOD_RESOLVE_STRIDE_DESC = "(IL" + MESHDATA_OWNER + ";Ljava/nio/ByteBuffer;)I";

    static final String RLSE_BASE = "net/neoforged/neoforge/client/event/RenderLevelStageEvent";
    static final String RLSE_AFTER_TRANS = RLSE_BASE + "$AfterTranslucentBlocks";
    static final String RLSE_AFTER_WEATHER = RLSE_BASE + "$AfterWeather";
    static final String RLSE_AFTER_OPAQUE = RLSE_BASE + "$AfterOpaqueFeatures";

    public static void main(String[] args) throws Exception {
        if (args.length != 4) {
            System.err.println("Usage: V21IrisStrideRenderArphexPatcher <target> <check|apply> <inDir> <outDir>");
            System.exit(RC_PRECOND_FAIL);
        }
        String target = args[0];
        String mode = args[1];
        boolean checkOnly = "check".equals(mode);
        if (!checkOnly && !"apply".equals(mode)) {
            System.err.println("PRECOND_FAIL: invalid mode " + mode);
            System.exit(RC_PRECOND_FAIL);
        }
        Path inDir = Paths.get(args[2]);
        Path outDir = Paths.get(args[3]);

        int rc;
        switch (target) {
            case "mcjty" -> rc = runMcJty(inDir, outDir, checkOnly);
            case "lodestone" -> rc = runLodestone(inDir, outDir, checkOnly);
            case "arphex" -> rc = runArphex(inDir, outDir, checkOnly);
            case "arsnouveau" -> rc = runArsNouveau(inDir, outDir, checkOnly);
            default -> {
                System.err.println("PRECOND_FAIL: unknown target " + target);
                rc = RC_PRECOND_FAIL;
            }
        }
        System.exit(rc);
    }

    // ==================== Shared Helpers ====================

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) return m;
        }
        return null;
    }

    static boolean hasField(ClassNode cn, String name, String desc) {
        for (FieldNode f : cn.fields) {
            if (name.equals(f.name) && desc.equals(f.desc)) return true;
        }
        return false;
    }

    static boolean isMethodCall(AbstractInsnNode n, int op, String owner, String name, String desc) {
        if (!(n instanceof MethodInsnNode mi)) return false;
        return mi.getOpcode() == op && owner.equals(mi.owner) && name.equals(mi.name) && desc.equals(mi.desc);
    }

    static int countMethodCalls(MethodNode m, int op, String owner, String name, String desc) {
        int c = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isMethodCall(n, op, owner, name, desc)) c++;
        }
        return c;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n == null ? null : n.getNext();
        while (cur != null && (cur instanceof LineNumberNode || cur instanceof LabelNode || cur instanceof FrameNode)) {
            cur = cur.getNext();
        }
        return cur;
    }

    static void writeClass(ClassReader cr, ClassNode cn, Path outDir, String rel) throws Exception {
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Path dst = outDir.resolve(rel);
        Files.createDirectories(dst.getParent());
        Files.write(dst, cw.toByteArray());
    }

    static boolean hasIrisHelpers(ClassNode cn) {
        return hasField(cn, FIELD_IRIS_RESOLVED, "Z")
            && hasField(cn, FIELD_IRIS_SKIP_TL, "Ljava/lang/ThreadLocal;")
            && findMethod(cn, METHOD_GET_TL, "()Ljava/lang/ThreadLocal;") != null
            && findMethod(cn, METHOD_NEW_BB, NEW_BB_DESC) != null;
    }

    static boolean hasAnyIrisHelper(ClassNode cn) {
        return hasField(cn, FIELD_IRIS_RESOLVED, "Z")
            || hasField(cn, FIELD_IRIS_SKIP_TL, "Ljava/lang/ThreadLocal;")
            || findMethod(cn, METHOD_GET_TL, "()Ljava/lang/ThreadLocal;") != null
            || findMethod(cn, METHOD_NEW_BB, NEW_BB_DESC) != null;
    }

    static void addIrisHelpers(ClassNode cn, String owner) {
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE, FIELD_IRIS_RESOLVED, "Z", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE, FIELD_IRIS_SKIP_TL, "Ljava/lang/ThreadLocal;", null, null));
        cn.methods.add(buildGetIrisSkipExtensionMethod(owner));
        cn.methods.add(buildNewBufferBuilderMethod(owner));
    }

    static MethodNode buildGetIrisSkipExtensionMethod(String owner) {
        MethodNode m = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            METHOD_GET_TL,
            "()Ljava/lang/ThreadLocal;",
            null,
            null
        );
        InsnList ins = m.instructions;
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lRet = new LabelNode();

        m.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, "java/lang/Throwable"));

        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, FIELD_IRIS_RESOLVED, "Z"));
        ins.add(new JumpInsnNode(Opcodes.IFNE, lRet));
        ins.add(new InsnNode(Opcodes.ICONST_1));
        ins.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, FIELD_IRIS_RESOLVED, "Z"));

        ins.add(lTryStart);
        ins.add(new LdcInsnNode("net.irisshaders.iris.vertices.ImmediateState"));
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Class", "forName", "(Ljava/lang/String;)Ljava/lang/Class;", false));
        ins.add(new LdcInsnNode("skipExtension"));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getField", "(Ljava/lang/String;)Ljava/lang/reflect/Field;", false));
        ins.add(new InsnNode(Opcodes.ACONST_NULL));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Field", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 0));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new TypeInsnNode(Opcodes.INSTANCEOF, "java/lang/ThreadLocal"));
        ins.add(new JumpInsnNode(Opcodes.IFEQ, lTryEnd));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/ThreadLocal"));
        ins.add(new FieldInsnNode(Opcodes.PUTSTATIC, owner, FIELD_IRIS_SKIP_TL, "Ljava/lang/ThreadLocal;"));
        ins.add(lTryEnd);
        ins.add(new FrameNode(Opcodes.F_FULL, 0, new Object[]{}, 0, new Object[]{}));
        ins.add(new JumpInsnNode(Opcodes.GOTO, lRet));

        ins.add(lCatch);
        ins.add(new FrameNode(Opcodes.F_FULL, 0, new Object[]{}, 1, new Object[]{"java/lang/Throwable"}));
        ins.add(new InsnNode(Opcodes.POP));

        ins.add(lRet);
        ins.add(new FrameNode(Opcodes.F_FULL, 0, new Object[]{}, 0, new Object[]{}));
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, FIELD_IRIS_SKIP_TL, "Ljava/lang/ThreadLocal;"));
        ins.add(new InsnNode(Opcodes.ARETURN));
        return m;
    }

    static MethodNode buildNewBufferBuilderMethod(String owner) {
        MethodNode m = new MethodNode(
            Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
            METHOD_NEW_BB,
            NEW_BB_DESC,
            null,
            null
        );
        InsnList ins = m.instructions;
        LabelNode lWithTl = new LabelNode();
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();

        m.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, null));

        // ThreadLocal tl = oalgo$getIrisSkipExtension();
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, METHOD_GET_TL, "()Ljava/lang/ThreadLocal;", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 3));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ins.add(new JumpInsnNode(Opcodes.IFNONNULL, lWithTl));

        // Fast path when Iris absent
        ins.add(new TypeInsnNode(Opcodes.NEW, BB_OWNER));
        ins.add(new InsnNode(Opcodes.DUP));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, BB_OWNER, "<init>", BB_INIT_DESC, false));
        ins.add(new InsnNode(Opcodes.ARETURN));

        // lWithTl:
        ins.add(lWithTl);
        ins.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{BBB_OWNER, TOPO_OWNER, VF_OWNER, "java/lang/ThreadLocal"}, 0, new Object[]{}));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "get", "()Ljava/lang/Object;", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 4));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/lang/Boolean", "TRUE", "Ljava/lang/Boolean;"));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "set", "(Ljava/lang/Object;)V", false));

        ins.add(lTryStart);
        ins.add(new TypeInsnNode(Opcodes.NEW, BB_OWNER));
        ins.add(new InsnNode(Opcodes.DUP));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, BB_OWNER, "<init>", BB_INIT_DESC, false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 5));
        ins.add(lTryEnd);

        ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "set", "(Ljava/lang/Object;)V", false));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 5));
        ins.add(new InsnNode(Opcodes.ARETURN));

        ins.add(lCatch);
        ins.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{BBB_OWNER, TOPO_OWNER, VF_OWNER, "java/lang/ThreadLocal", "java/lang/Object"}, 1, new Object[]{"java/lang/Throwable"}));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 6));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "set", "(Ljava/lang/Object;)V", false));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 6));
        ins.add(new InsnNode(Opcodes.ATHROW));
        return m;
    }

    /**
     * Replaces every clean NEW BufferBuilder / DUP / <args> / INVOKESPECIAL BufferBuilder.<init>
     * sequence in method m with INVOKESTATIC helperOwner.oalgo$newBufferBuilder(...).
     * Returns RC_OK if already patched (0 orig, expectedCount patched),
     * RC_NEEDS_PATCH if unpatched (expectedCount orig, 0 patched; applies if !checkOnly),
     * or RC_PRECOND_FAIL on mismatch.
     */
    static int patchBufferBuilderSites(MethodNode m, String helperOwner, int expectedCount, boolean checkOnly, String label) {
        int origCalls = countMethodCalls(m, Opcodes.INVOKESPECIAL, BB_OWNER, "<init>", BB_INIT_DESC);
        int patchedCalls = countMethodCalls(m, Opcodes.INVOKESTATIC, helperOwner, METHOD_NEW_BB, NEW_BB_DESC);
        if (origCalls == 0 && patchedCalls == expectedCount) {
            return RC_OK;
        }
        if (origCalls != expectedCount || patchedCalls != 0) {
            System.err.println("PRECOND_FAIL: " + label + " orig=" + origCalls + " patched=" + patchedCalls + " expected=" + expectedCount);
            return RC_PRECOND_FAIL;
        }

        // Locate matching (NEW, DUP, INVOKESPECIAL) triples with zero control-flow jumps between them
        List<AbstractInsnNode[]> triples = new ArrayList<>();
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isMethodCall(n, Opcodes.INVOKESPECIAL, BB_OWNER, "<init>", BB_INIT_DESC)) {
                // Walk backwards to matching NEW BufferBuilder + DUP (no JumpInsn/FrameNode in between)
                AbstractInsnNode cur = n.getPrevious();
                TypeInsnNode foundNew = null;
                AbstractInsnNode foundDup = null;
                while (cur != null) {
                    if (cur instanceof JumpInsnNode || cur instanceof FrameNode || cur instanceof TableSwitchInsnNode || cur instanceof LookupSwitchInsnNode) {
                        break;
                    }
                    if (cur instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && BB_OWNER.equals(ti.desc)) {
                        AbstractInsnNode dup = nextReal(ti);
                        if (dup != null && dup.getOpcode() == Opcodes.DUP) {
                            foundNew = ti;
                            foundDup = dup;
                        }
                        break;
                    }
                    cur = cur.getPrevious();
                }
                if (foundNew == null || foundDup == null) {
                    System.err.println("PRECOND_FAIL: " + label + " could not pair NEW+DUP for BufferBuilder.<init>");
                    return RC_PRECOND_FAIL;
                }
                triples.add(new AbstractInsnNode[]{foundNew, foundDup, n});
            }
        }
        if (triples.size() != expectedCount) {
            System.err.println("PRECOND_FAIL: " + label + " matched triples=" + triples.size() + " expected=" + expectedCount);
            return RC_PRECOND_FAIL;
        }
        if (checkOnly) return RC_NEEDS_PATCH;

        for (AbstractInsnNode[] t : triples) {
            m.instructions.remove(t[0]);
            m.instructions.remove(t[1]);
            m.instructions.set(t[2], new MethodInsnNode(Opcodes.INVOKESTATIC, helperOwner, METHOD_NEW_BB, NEW_BB_DESC, false));
        }
        return RC_NEEDS_PATCH;
    }

    static int combineStates(boolean checkOnly, String tag, int... states) {
        boolean needsPatch = false;
        for (int s : states) {
            if (s == RC_PRECOND_FAIL) return RC_PRECOND_FAIL;
            if (s == RC_NEEDS_PATCH) needsPatch = true;
        }
        if (checkOnly) {
            if (!needsPatch) {
                System.out.println("CHECK_OK: " + tag + " already patched");
                return RC_OK;
            }
            System.out.println("CHECK_NEEDS_PATCH: " + tag);
            return RC_NEEDS_PATCH;
        }
        return RC_OK;
    }

    // ==================== Target 1: McJty-Suite ====================

    static int runMcJty(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        String smRel = "mcjty/rftoolsbuilder/shapes/ScanMesh.class";
        String smOwner = "mcjty/rftoolsbuilder/shapes/ScanMesh";
        String smbRel = "mcjty/rftoolsbuilder/shapes/ScanMesh$Builder.class";

        int s1 = processMcJtyScanMesh(inDir, outDir, smRel, smOwner, checkOnly);
        if (s1 == RC_PRECOND_FAIL) return RC_PRECOND_FAIL;
        int s2 = processMcJtyScanMeshBuilder(inDir, outDir, smbRel, smOwner, checkOnly);
        return combineStates(checkOnly, "mcjty", s1, s2);
    }

    static int processMcJtyScanMesh(Path inDir, Path outDir, String rel, String owner, boolean checkOnly) throws Exception {
        Path src = inDir.resolve(rel);
        if (!Files.isRegularFile(src)) {
            System.err.println("PRECOND_FAIL: missing " + rel);
            return RC_PRECOND_FAIL;
        }
        byte[] orig = Files.readAllBytes(src);
        ClassReader cr = new ClassReader(orig);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        MethodNode cap = findMethod(cn, "capture", "(L" + BB_OWNER + ";Lnet/minecraft/client/renderer/rendertype/RenderType;Ljava/util/List;Z)V");
        if (cap == null) {
            System.err.println("PRECOND_FAIL: ScanMesh.capture missing");
            return RC_PRECOND_FAIL;
        }

        boolean helpers = hasIrisHelpers(cn) && findMethod(cn, METHOD_RESOLVE_STRIDE, METHOD_RESOLVE_STRIDE_DESC) != null;
        boolean anyHelper = hasAnyIrisHelper(cn) || findMethod(cn, METHOD_RESOLVE_STRIDE, METHOD_RESOLVE_STRIDE_DESC) != null;
        int resolveCalls = countMethodCalls(cap, Opcodes.INVOKESTATIC, owner, METHOD_RESOLVE_STRIDE, METHOD_RESOLVE_STRIDE_DESC);
        int getSizeCalls = countMethodCalls(cap, Opcodes.INVOKEVIRTUAL, VF_OWNER, "getVertexSize", "()I");

        if (helpers && resolveCalls == 1 && getSizeCalls == 1) {
            return RC_OK;
        }
        if (anyHelper || resolveCalls > 0 || getSizeCalls != 1) {
            System.err.println("PRECOND_FAIL: ScanMesh unexpected state helpers=" + helpers + " any=" + anyHelper + " resolve=" + resolveCalls + " getSize=" + getSizeCalls);
            return RC_PRECOND_FAIL;
        }

        // Verify local slots in capture: MeshData stored in local 4, ByteBuffer stored in local 5, getVertexSize followed by ISTORE 6
        int meshDataVar = -1;
        int bufVar = -1;
        MethodInsnNode getSizeNode = null;
        for (AbstractInsnNode n = cap.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isMethodCall(n, Opcodes.INVOKEVIRTUAL, BB_OWNER, "build", "()L" + MESHDATA_OWNER + ";")) {
                AbstractInsnNode nxt = nextReal(n);
                if (nxt instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE) meshDataVar = vi.var;
            } else if (isMethodCall(n, Opcodes.INVOKEVIRTUAL, MESHDATA_OWNER, "vertexBuffer", "()Ljava/nio/ByteBuffer;")) {
                AbstractInsnNode nxt = nextReal(n);
                if (nxt instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE) bufVar = vi.var;
            } else if (isMethodCall(n, Opcodes.INVOKEVIRTUAL, VF_OWNER, "getVertexSize", "()I")) {
                getSizeNode = (MethodInsnNode) n;
            }
        }
        if (meshDataVar < 0 || bufVar < 0 || getSizeNode == null) {
            System.err.println("PRECOND_FAIL: ScanMesh.capture locals mismatch md=" + meshDataVar + " buf=" + bufVar);
            return RC_PRECOND_FAIL;
        }
        if (checkOnly) return RC_NEEDS_PATCH;

        InsnList add = new InsnList();
        add.add(new VarInsnNode(Opcodes.ALOAD, meshDataVar));
        add.add(new VarInsnNode(Opcodes.ALOAD, bufVar));
        add.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, METHOD_RESOLVE_STRIDE, METHOD_RESOLVE_STRIDE_DESC, false));
        cap.instructions.insert(getSizeNode, add);

        addIrisHelpers(cn, owner);
        cn.methods.add(buildResolveStrideMethod());
        writeClass(cr, cn, outDir, rel);
        return RC_NEEDS_PATCH;
    }

    static MethodNode buildResolveStrideMethod() {
        MethodNode m = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            METHOD_RESOLVE_STRIDE,
            METHOD_RESOLVE_STRIDE_DESC,
            null,
            null
        );
        InsnList ins = m.instructions;
        LabelNode lDefault = new LabelNode();

        // if (meshData == null || buf == null) return defaultStride;
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lDefault));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lDefault));

        // int vc = meshData.drawState().vertexCount();
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MESHDATA_OWNER, "drawState", "()L" + DRAWSTATE_OWNER + ";", false));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DRAWSTATE_OWNER, "vertexCount", "()I", false));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 3));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 3));
        ins.add(new JumpInsnNode(Opcodes.IFLE, lDefault));

        // int rem = buf.remaining();
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/nio/ByteBuffer", "remaining", "()I", false));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 4));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 4));
        ins.add(new JumpInsnNode(Opcodes.IFLE, lDefault));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 4));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 3));
        ins.add(new InsnNode(Opcodes.IREM));
        ins.add(new JumpInsnNode(Opcodes.IFNE, lDefault));

        // int actual = rem / vc;
        ins.add(new VarInsnNode(Opcodes.ILOAD, 4));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 3));
        ins.add(new InsnNode(Opcodes.IDIV));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 5));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 5));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 0));
        ins.add(new JumpInsnNode(Opcodes.IF_ICMPLT, lDefault));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 5));
        ins.add(new InsnNode(Opcodes.IRETURN));

        ins.add(lDefault);
        ins.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{Opcodes.INTEGER, MESHDATA_OWNER, "java/nio/ByteBuffer"}, 0, new Object[]{}));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 0));
        ins.add(new InsnNode(Opcodes.IRETURN));
        return m;
    }

    static int processMcJtyScanMeshBuilder(Path inDir, Path outDir, String rel, String helperOwner, boolean checkOnly) throws Exception {
        Path src = inDir.resolve(rel);
        if (!Files.isRegularFile(src)) {
            System.err.println("PRECOND_FAIL: missing " + rel);
            return RC_PRECOND_FAIL;
        }
        byte[] orig = Files.readAllBytes(src);
        ClassReader cr = new ClassReader(orig);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        MethodNode init = findMethod(cn, "<init>", "(Lnet/minecraft/client/renderer/rendertype/RenderType;Z)V");
        MethodNode flush = findMethod(cn, "flush", "()V");
        if (init == null || flush == null) {
            System.err.println("PRECOND_FAIL: ScanMesh$Builder missing <init> or flush");
            return RC_PRECOND_FAIL;
        }
        int r1 = patchBufferBuilderSites(init, helperOwner, 1, checkOnly, "ScanMesh$Builder.<init>");
        if (r1 == RC_PRECOND_FAIL) return RC_PRECOND_FAIL;
        int r2 = patchBufferBuilderSites(flush, helperOwner, 1, checkOnly, "ScanMesh$Builder.flush");
        if (r2 == RC_PRECOND_FAIL) return RC_PRECOND_FAIL;

        if (r1 == RC_OK && r2 == RC_OK) return RC_OK;
        if (!checkOnly) writeClass(cr, cn, outDir, rel);
        return RC_NEEDS_PATCH;
    }

    // ==================== Target 2: Lodestone ====================

    static int runLodestone(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        String lbsOwner = "team/lodestar/lodestone/systems/rendering/buffer/LodestoneBufferSource";
        int s1 = processBufferBuilderHost(
            inDir, outDir,
            lbsOwner + ".class", lbsOwner,
            "lambda$getBuffer$1", "(L" + BBB_OWNER + ";Lnet/minecraft/client/renderer/rendertype/RenderType;)L" + BB_OWNER + ";",
            1, checkOnly
        );
        if (s1 == RC_PRECOND_FAIL) return RC_PRECOND_FAIL;

        int s2 = processSingleBufferBuilderClient(
            inDir, outDir,
            "team/lodestar/lodestone/systems/model/geo/BedrockGeometryModel.class",
            lbsOwner,
            "createMesh", "(Lcom/mojang/blaze3d/vertex/PoseStack;L" + VF_OWNER + ";L" + TOPO_OWNER + ";)L" + MESHDATA_OWNER + ";",
            1, checkOnly
        );
        if (s2 == RC_PRECOND_FAIL) return RC_PRECOND_FAIL;

        int s3 = processSingleBufferBuilderClient(
            inDir, outDir,
            "team/lodestar/lodestone/systems/model/obj/IndexedModel.class",
            lbsOwner,
            "createMesh", "(Lcom/mojang/blaze3d/vertex/PoseStack;L" + VF_OWNER + ";L" + TOPO_OWNER + ";)L" + MESHDATA_OWNER + ";",
            1, checkOnly
        );
        if (s3 == RC_PRECOND_FAIL) return RC_PRECOND_FAIL;

        int s4 = processSingleBufferBuilderClient(
            inDir, outDir,
            "team/lodestar/lodestone/systems/particle/render_types/LodestoneScreenParticleRenderType$1.class",
            lbsOwner,
            "begin", "(Lnet/minecraft/client/renderer/texture/TextureManager;)L" + BB_OWNER + ";",
            1, checkOnly
        );
        return combineStates(checkOnly, "lodestone", s1, s2, s3, s4);
    }

    static int processBufferBuilderHost(Path inDir, Path outDir, String rel, String owner, String methodName, String methodDesc, int expectedCount, boolean checkOnly) throws Exception {
        Path src = inDir.resolve(rel);
        if (!Files.isRegularFile(src)) {
            System.err.println("PRECOND_FAIL: missing " + rel);
            return RC_PRECOND_FAIL;
        }
        byte[] orig = Files.readAllBytes(src);
        ClassReader cr = new ClassReader(orig);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        MethodNode m = findMethod(cn, methodName, methodDesc);
        if (m == null) {
            System.err.println("PRECOND_FAIL: missing " + owner + "." + methodName + methodDesc);
            return RC_PRECOND_FAIL;
        }
        boolean hasH = hasIrisHelpers(cn);
        boolean anyH = hasAnyIrisHelper(cn);
        int mr = patchBufferBuilderSites(m, owner, expectedCount, checkOnly, owner + "." + methodName);
        if (mr == RC_PRECOND_FAIL) return RC_PRECOND_FAIL;

        if (hasH && mr == RC_OK) return RC_OK;
        if (anyH || mr == RC_OK) {
            System.err.println("PRECOND_FAIL: partial patch state in " + owner + " hasH=" + hasH + " anyH=" + anyH + " mr=" + mr);
            return RC_PRECOND_FAIL;
        }
        if (checkOnly) return RC_NEEDS_PATCH;

        addIrisHelpers(cn, owner);
        writeClass(cr, cn, outDir, rel);
        return RC_NEEDS_PATCH;
    }

    static int processSingleBufferBuilderClient(Path inDir, Path outDir, String rel, String helperOwner, String methodName, String methodDesc, int expectedCount, boolean checkOnly) throws Exception {
        Path src = inDir.resolve(rel);
        if (!Files.isRegularFile(src)) {
            System.err.println("PRECOND_FAIL: missing " + rel);
            return RC_PRECOND_FAIL;
        }
        byte[] orig = Files.readAllBytes(src);
        ClassReader cr = new ClassReader(orig);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        MethodNode m = findMethod(cn, methodName, methodDesc);
        if (m == null) {
            System.err.println("PRECOND_FAIL: missing " + rel + " :: " + methodName + methodDesc);
            return RC_PRECOND_FAIL;
        }
        int mr = patchBufferBuilderSites(m, helperOwner, expectedCount, checkOnly, rel + "::" + methodName);
        if (mr == RC_PRECOND_FAIL || mr == RC_OK) return mr;
        if (!checkOnly) writeClass(cr, cn, outDir, rel);
        return RC_NEEDS_PATCH;
    }

    // ==================== Target 3: ArPhEx ====================

    static int runArphex(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        String awmOwner = "net/arphex/client/renderer/AnimatedWorldMesh";

        int s1 = processArphexAnimatedWorldMesh(inDir, outDir, awmOwner, checkOnly);
        if (s1 == RC_PRECOND_FAIL) return RC_PRECOND_FAIL;

        int s2 = processArphexAnyMethodBufferBuilder(inDir, outDir, "net/arphex/client/renderer/StaticWorldMesh$Capture.class", awmOwner, 1, checkOnly);
        if (s2 == RC_PRECOND_FAIL) return RC_PRECOND_FAIL;

        int s3 = processArphexAnyMethodBufferBuilder(inDir, outDir, "net/arphex/client/renderer/WorldRendererSupport$Geometry.class", awmOwner, 1, checkOnly);
        if (s3 == RC_PRECOND_FAIL) return RC_PRECOND_FAIL;

        int s4 = processArphexAnyMethodBufferBuilder(inDir, outDir, "net/arphex/client/renderer/ProceduralSky.class", awmOwner, 2, checkOnly);
        if (s4 == RC_PRECOND_FAIL) return RC_PRECOND_FAIL;

        int s5 = processArphexCreativeSections(inDir, outDir, checkOnly);
        return combineStates(checkOnly, "arphex", s1, s2, s3, s4, s5);
    }

    static int processArphexAnimatedWorldMesh(Path inDir, Path outDir, String owner, boolean checkOnly) throws Exception {
        String rel = owner + ".class";
        Path src = inDir.resolve(rel);
        if (!Files.isRegularFile(src)) {
            System.err.println("PRECOND_FAIL: missing " + rel);
            return RC_PRECOND_FAIL;
        }
        byte[] orig = Files.readAllBytes(src);
        ClassReader cr = new ClassReader(orig);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        boolean hasH = hasIrisHelpers(cn);
        boolean anyH = hasAnyIrisHelper(cn);
        int origTotal = 0;
        int patchedTotal = 0;
        List<MethodNode> targetMethods = new ArrayList<>();
        for (MethodNode m : cn.methods) {
            if (METHOD_NEW_BB.equals(m.name)) continue;
            int o = countMethodCalls(m, Opcodes.INVOKESPECIAL, BB_OWNER, "<init>", BB_INIT_DESC);
            int p = countMethodCalls(m, Opcodes.INVOKESTATIC, owner, METHOD_NEW_BB, NEW_BB_DESC);
            origTotal += o;
            patchedTotal += p;
            if (o > 0) targetMethods.add(m);
        }
        if (hasH && origTotal == 0 && patchedTotal == 1) return RC_OK;
        if (anyH || origTotal != 1 || patchedTotal != 0) {
            System.err.println("PRECOND_FAIL: AnimatedWorldMesh state hasH=" + hasH + " orig=" + origTotal + " patched=" + patchedTotal);
            return RC_PRECOND_FAIL;
        }
        for (MethodNode m : targetMethods) {
            int o = countMethodCalls(m, Opcodes.INVOKESPECIAL, BB_OWNER, "<init>", BB_INIT_DESC);
            int r = patchBufferBuilderSites(m, owner, o, checkOnly, owner + "." + m.name);
            if (r == RC_PRECOND_FAIL) return RC_PRECOND_FAIL;
        }
        if (checkOnly) return RC_NEEDS_PATCH;
        addIrisHelpers(cn, owner);
        writeClass(cr, cn, outDir, rel);
        return RC_NEEDS_PATCH;
    }

    static int processArphexAnyMethodBufferBuilder(Path inDir, Path outDir, String rel, String helperOwner, int expectedTotal, boolean checkOnly) throws Exception {
        Path src = inDir.resolve(rel);
        if (!Files.isRegularFile(src)) {
            System.err.println("PRECOND_FAIL: missing " + rel);
            return RC_PRECOND_FAIL;
        }
        byte[] orig = Files.readAllBytes(src);
        ClassReader cr = new ClassReader(orig);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        int origTotal = 0;
        int patchedTotal = 0;
        List<MethodNode> toPatch = new ArrayList<>();
        for (MethodNode m : cn.methods) {
            int o = countMethodCalls(m, Opcodes.INVOKESPECIAL, BB_OWNER, "<init>", BB_INIT_DESC);
            int p = countMethodCalls(m, Opcodes.INVOKESTATIC, helperOwner, METHOD_NEW_BB, NEW_BB_DESC);
            origTotal += o;
            patchedTotal += p;
            if (o > 0) toPatch.add(m);
        }
        if (origTotal == 0 && patchedTotal == expectedTotal) return RC_OK;
        if (origTotal != expectedTotal || patchedTotal != 0) {
            System.err.println("PRECOND_FAIL: " + rel + " orig=" + origTotal + " patched=" + patchedTotal + " expected=" + expectedTotal);
            return RC_PRECOND_FAIL;
        }
        for (MethodNode m : toPatch) {
            int o = countMethodCalls(m, Opcodes.INVOKESPECIAL, BB_OWNER, "<init>", BB_INIT_DESC);
            int r = patchBufferBuilderSites(m, helperOwner, o, checkOnly, rel + "::" + m.name);
            if (r == RC_PRECOND_FAIL) return RC_PRECOND_FAIL;
        }
        if (checkOnly) return RC_NEEDS_PATCH;
        writeClass(cr, cn, outDir, rel);
        return RC_NEEDS_PATCH;
    }

    static int processArphexCreativeSections(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        String rel = "net/arphex/mixin/ExtraCreativeSectionsMixin.class";
        String owner = "net/arphex/mixin/ExtraCreativeSectionsMixin";
        String tabDesc = "Lnet/minecraft/world/item/CreativeModeTab;";
        String ggeOwner = "net/minecraft/client/gui/GuiGraphicsExtractor";
        String ciDesc = "Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;";
        String shadowAnn = "Lorg/spongepowered/asm/mixin/Shadow;";
        String uniqueAnn = "Lorg/spongepowered/asm/mixin/Unique;";
        String injectAnn = "Lorg/spongepowered/asm/mixin/injection/Inject;";

        Path src = inDir.resolve(rel);
        if (!Files.isRegularFile(src)) {
            System.err.println("PRECOND_FAIL: missing " + rel);
            return RC_PRECOND_FAIL;
        }
        byte[] orig = Files.readAllBytes(src);
        ClassReader cr = new ClassReader(orig);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        // Verify #304 showTab patch is intact on extraTriggersSelectTab & extraTriggersApplySelectedTab
        MethodNode mSelect = findMethod(cn, "extraTriggersSelectTab", "(" + tabDesc + ciDesc + ")V");
        MethodNode mApplyTab = findMethod(cn, "extraTriggersApplySelectedTab", "(" + tabDesc + ciDesc + ")V");
        MethodNode mApply = findMethod(cn, "extraTriggersApplySections", "()V");
        MethodNode mDraw = findMethod(cn, "extraTriggersDrawHeaders", "(L" + ggeOwner + ";" + ciDesc + ")V");
        if (mSelect == null || mApplyTab == null || mApply == null || mDraw == null) {
            System.err.println("PRECOND_FAIL: ExtraCreativeSectionsMixin missing expected methods");
            return RC_PRECOND_FAIL;
        }
        if (!hasInjectTarget(mSelect, injectAnn, "showTab") || !hasInjectTarget(mApplyTab, injectAnn, "showTab")) {
            System.err.println("PRECOND_FAIL: ExtraCreativeSectionsMixin missing #304 showTab @Inject target");
            return RC_PRECOND_FAIL;
        }

        boolean hasShadow = hasField(cn, "selectedTab", tabDesc);
        boolean hasSync = findMethod(cn, "oalgo$syncSelectedTab", "()V") != null;
        boolean hasShould = findMethod(cn, "oalgo$shouldDrawHeaders", "()Z") != null;
        boolean hasBackdrop = findMethod(cn, "oalgo$drawSectionBackdrop", "(L" + ggeOwner + ";I)V") != null;
        int syncCalls = countMethodCalls(mApply, Opcodes.INVOKEVIRTUAL, owner, "oalgo$syncSelectedTab", "()V");
        int shouldCalls = countMethodCalls(mDraw, Opcodes.INVOKEVIRTUAL, owner, "oalgo$shouldDrawHeaders", "()Z");
        int backdropCalls = countMethodCalls(mDraw, Opcodes.INVOKEVIRTUAL, owner, "oalgo$drawSectionBackdrop", "(L" + ggeOwner + ";I)V");

        if (hasShadow && hasSync && hasShould && hasBackdrop && syncCalls == 1 && shouldCalls == 1 && backdropCalls == 1) {
            return RC_OK;
        }
        if (hasShadow || hasSync || hasShould || hasBackdrop || syncCalls > 0 || shouldCalls > 0 || backdropCalls > 0) {
            System.err.println("PRECOND_FAIL: ExtraCreativeSectionsMixin partial patch state");
            return RC_PRECOND_FAIL;
        }

        // Verify HEAD of extraTriggersDrawHeaders: ALOAD 0, GETFIELD extraTriggersHeaders, INVOKEINTERFACE isEmpty, IFNE <exit>
        AbstractInsnNode n0 = nextReal(mDraw.instructions.getFirst());
        if (mDraw.instructions.getFirst() instanceof VarInsnNode) n0 = mDraw.instructions.getFirst();
        AbstractInsnNode n1 = nextReal(n0);
        AbstractInsnNode n2 = nextReal(n1);
        AbstractInsnNode n3 = nextReal(n2);
        if (!(n0 instanceof VarInsnNode vi0 && vi0.getOpcode() == Opcodes.ALOAD && vi0.var == 0)
            || !(n1 instanceof FieldInsnNode fi1 && fi1.getOpcode() == Opcodes.GETFIELD && "extraTriggersHeaders".equals(fi1.name))
            || !(n2 instanceof MethodInsnNode mi2 && mi2.getOpcode() == Opcodes.INVOKEINTERFACE && "isEmpty".equals(mi2.name))
            || !(n3 instanceof JumpInsnNode ji3 && ji3.getOpcode() == Opcodes.IFNE)) {
            System.err.println("PRECOND_FAIL: ExtraCreativeSectionsMixin.extraTriggersDrawHeaders head mismatch");
            return RC_PRECOND_FAIL;
        }

        // Find the graphics.text(Font, String, int, int, int, boolean) call in extraTriggersDrawHeaders
        MethodInsnNode textCall = null;
        int textCount = 0;
        for (AbstractInsnNode n = mDraw.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isMethodCall(n, Opcodes.INVOKEVIRTUAL, ggeOwner, "text", "(Lnet/minecraft/client/gui/Font;Ljava/lang/String;IIIZ)V")) {
                textCall = (MethodInsnNode) n;
                textCount++;
            }
        }
        if (textCount != 1 || textCall == null) {
            System.err.println("PRECOND_FAIL: ExtraCreativeSectionsMixin.extraTriggersDrawHeaders textCall count=" + textCount);
            return RC_PRECOND_FAIL;
        }
        // Walk backwards from textCall to locate ALOAD 1 (start of graphics.text(...) statement)
        AbstractInsnNode textStart = textCall.getPrevious();
        while (textStart != null && !(textStart instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 1)) {
            textStart = textStart.getPrevious();
        }
        if (textStart == null) {
            System.err.println("PRECOND_FAIL: could not locate ALOAD 1 before graphics.text");
            return RC_PRECOND_FAIL;
        }
        if (checkOnly) return RC_NEEDS_PATCH;

        // 1. Add @Shadow private static CreativeModeTab selectedTab;
        FieldNode fSelected = new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "selectedTab", tabDesc, null, null);
        fSelected.visibleAnnotations = new ArrayList<>();
        fSelected.visibleAnnotations.add(new AnnotationNode(shadowAnn));
        cn.fields.add(fSelected);

        // 2. Call this.oalgo$syncSelectedTab() at HEAD of extraTriggersApplySections()
        InsnList syncCall = new InsnList();
        syncCall.add(new VarInsnNode(Opcodes.ALOAD, 0));
        syncCall.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, owner, "oalgo$syncSelectedTab", "()V", false));
        mApply.instructions.insert(syncCall);

        // 3. Replace extraTriggersHeaders.isEmpty() check at HEAD of extraTriggersDrawHeaders with !oalgo$shouldDrawHeaders()
        LabelNode exitLabel = ji3.label;
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, owner, "oalgo$shouldDrawHeaders", "()Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, exitLabel));
        mDraw.instructions.insertBefore(n0, guard);
        mDraw.instructions.remove(n0);
        mDraw.instructions.remove(n1);
        mDraw.instructions.remove(n2);
        mDraw.instructions.remove(n3);

        // 4. Insert this.oalgo$drawSectionBackdrop(graphics, visibleRow) right before graphics.text(...)
        InsnList bdCall = new InsnList();
        bdCall.add(new VarInsnNode(Opcodes.ALOAD, 0));
        bdCall.add(new VarInsnNode(Opcodes.ALOAD, 1));
        bdCall.add(new VarInsnNode(Opcodes.ILOAD, 9));
        bdCall.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, owner, "oalgo$drawSectionBackdrop", "(L" + ggeOwner + ";I)V", false));
        mDraw.instructions.insertBefore(textStart, bdCall);

        // 5. Add @Unique helper methods
        cn.methods.add(buildSyncSelectedTabMethod(owner, tabDesc, uniqueAnn));
        cn.methods.add(buildShouldDrawHeadersMethod(owner, tabDesc, uniqueAnn));
        cn.methods.add(buildDrawSectionBackdropMethod(ggeOwner, uniqueAnn));

        writeClass(cr, cn, outDir, rel);
        return RC_NEEDS_PATCH;
    }

    static boolean hasInjectTarget(MethodNode m, String injectAnn, String expectedMethod) {
        List<AnnotationNode> anns = new ArrayList<>();
        if (m.visibleAnnotations != null) anns.addAll(m.visibleAnnotations);
        if (m.invisibleAnnotations != null) anns.addAll(m.invisibleAnnotations);
        for (AnnotationNode ann : anns) {
            if (!injectAnn.equals(ann.desc) || ann.values == null) continue;
            for (int i = 0; i + 1 < ann.values.size(); i += 2) {
                if (!"method".equals(ann.values.get(i))) continue;
                Object val = ann.values.get(i + 1);
                if (val instanceof List<?> raw && raw.size() == 1 && expectedMethod.equals(raw.get(0))) {
                    return true;
                }
            }
        }
        return false;
    }

    static MethodNode buildSyncSelectedTabMethod(String owner, String tabDesc, String uniqueAnn) {
        MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE, "oalgo$syncSelectedTab", "()V", null, null);
        m.visibleAnnotations = new ArrayList<>();
        m.visibleAnnotations.add(new AnnotationNode(uniqueAnn));
        InsnList ins = m.instructions;
        LabelNode lRet = new LabelNode();
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "selectedTab", tabDesc));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "selectedTab", tabDesc));
        ins.add(new FieldInsnNode(Opcodes.PUTFIELD, owner, "extraTriggersTab", tabDesc));
        ins.add(lRet);
        ins.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{owner}, 0, new Object[]{}));
        ins.add(new InsnNode(Opcodes.RETURN));
        return m;
    }

    static MethodNode buildShouldDrawHeadersMethod(String owner, String tabDesc, String uniqueAnn) {
        MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE, "oalgo$shouldDrawHeaders", "()Z", null, null);
        m.visibleAnnotations = new ArrayList<>();
        m.visibleAnnotations.add(new AnnotationNode(uniqueAnn));
        InsnList ins = m.instructions;
        LabelNode lFalse = new LabelNode();
        LabelNode lClearFalse = new LabelNode();
        LabelNode lCheckSearch = new LabelNode();
        LabelNode lTrue = new LabelNode();

        // if (this.extraTriggersHeaders.isEmpty()) return false;
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "extraTriggersHeaders", "Ljava/util/Map;"));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "isEmpty", "()Z", true));
        ins.add(new JumpInsnNode(Opcodes.IFNE, lFalse));

        // if (selectedTab == null || selectedTab != this.extraTriggersTab) { clear; return false; }
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "selectedTab", tabDesc));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lClearFalse));
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, owner, "selectedTab", tabDesc));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "extraTriggersTab", tabDesc));
        ins.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lClearFalse));

        // if (this.searchBox != null && this.searchBox.isVisible() && !this.searchBox.getValue().isEmpty()) { clear; return false; }
        ins.add(lCheckSearch);
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "searchBox", "Lnet/minecraft/client/gui/components/EditBox;"));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lTrue));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "searchBox", "Lnet/minecraft/client/gui/components/EditBox;"));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/gui/components/EditBox", "isVisible", "()Z", false));
        ins.add(new JumpInsnNode(Opcodes.IFEQ, lTrue));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "searchBox", "Lnet/minecraft/client/gui/components/EditBox;"));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/gui/components/EditBox", "getValue", "()Ljava/lang/String;", false));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "isEmpty", "()Z", false));
        ins.add(new JumpInsnNode(Opcodes.IFEQ, lClearFalse));

        ins.add(lTrue);
        ins.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{owner}, 0, new Object[]{}));
        ins.add(new InsnNode(Opcodes.ICONST_1));
        ins.add(new InsnNode(Opcodes.IRETURN));

        ins.add(lClearFalse);
        ins.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{owner}, 0, new Object[]{}));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "extraTriggersHeaders", "Ljava/util/Map;"));
        ins.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "clear", "()V", true));

        ins.add(lFalse);
        ins.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{owner}, 0, new Object[]{}));
        ins.add(new InsnNode(Opcodes.ICONST_0));
        ins.add(new InsnNode(Opcodes.IRETURN));
        return m;
    }

    static MethodNode buildDrawSectionBackdropMethod(String ggeOwner, String uniqueAnn) {
        MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE, "oalgo$drawSectionBackdrop", "(L" + ggeOwner + ";I)V", null, null);
        m.visibleAnnotations = new ArrayList<>();
        m.visibleAnnotations.add(new AnnotationNode(uniqueAnn));
        InsnList ins = m.instructions;
        // int y0 = 18 + visibleRow * 18;
        ins.add(new IntInsnNode(Opcodes.BIPUSH, 18));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 2));
        ins.add(new IntInsnNode(Opcodes.BIPUSH, 18));
        ins.add(new InsnNode(Opcodes.IMUL));
        ins.add(new InsnNode(Opcodes.IADD));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 3));

        // graphics.fill(9, y0, 171, y0 + 18, 0xFFC6C6C6);
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new IntInsnNode(Opcodes.BIPUSH, 9));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 3));
        ins.add(new IntInsnNode(Opcodes.SIPUSH, 171));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 3));
        ins.add(new IntInsnNode(Opcodes.BIPUSH, 18));
        ins.add(new InsnNode(Opcodes.IADD));
        ins.add(new LdcInsnNode(Integer.valueOf(0xFFC6C6C6)));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ggeOwner, "fill", "(IIIII)V", false));

        // graphics.fill(9, y0 + 16, 171, y0 + 17, 0xFF8B8B8B);
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new IntInsnNode(Opcodes.BIPUSH, 9));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 3));
        ins.add(new IntInsnNode(Opcodes.BIPUSH, 16));
        ins.add(new InsnNode(Opcodes.IADD));
        ins.add(new IntInsnNode(Opcodes.SIPUSH, 171));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 3));
        ins.add(new IntInsnNode(Opcodes.BIPUSH, 17));
        ins.add(new InsnNode(Opcodes.IADD));
        ins.add(new LdcInsnNode(Integer.valueOf(0xFF8B8B8B)));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ggeOwner, "fill", "(IIIII)V", false));

        ins.add(new InsnNode(Opcodes.RETURN));
        return m;
    }

    // ==================== Target 4: ArsNouveau-Suite ====================

    static int runArsNouveau(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        int s1 = migrateRlseClass(
            inDir, outDir,
            "com/hollingsworth/arsnouveau/client/events/ClientEvents.class",
            List.of("renderWorldLastEvent"),
            RLSE_AFTER_TRANS, RLSE_AFTER_OPAQUE,
            checkOnly
        );
        if (s1 == RC_PRECOND_FAIL) return RC_PRECOND_FAIL;

        int s2 = migrateRlseClass(
            inDir, outDir,
            "com/hollingsworth/arsnouveau/common/event/ScryEvents.class",
            List.of("onRenderHighlights", "renderScry"),
            RLSE_AFTER_WEATHER, RLSE_AFTER_OPAQUE,
            checkOnly
        );
        return combineStates(checkOnly, "arsnouveau", s1, s2);
    }

    static int migrateRlseClass(Path inDir, Path outDir, String rel, List<String> methodNames, String oldEvt, String newEvt, boolean checkOnly) throws Exception {
        Path src = inDir.resolve(rel);
        if (!Files.isRegularFile(src)) {
            System.err.println("PRECOND_FAIL: missing " + rel);
            return RC_PRECOND_FAIL;
        }
        byte[] orig = Files.readAllBytes(src);
        ClassReader cr = new ClassReader(orig);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        String oldDesc = "(L" + oldEvt + ";)V";
        String newDesc = "(L" + newEvt + ";)V";
        String oldTypeDesc = "L" + oldEvt + ";";
        String newTypeDesc = "L" + newEvt + ";";

        int foundOld = 0;
        int foundNew = 0;
        List<MethodNode> toMigrate = new ArrayList<>();
        for (String name : methodNames) {
            MethodNode mOld = findMethod(cn, name, oldDesc);
            MethodNode mNew = findMethod(cn, name, newDesc);
            if (mOld != null && mNew == null) {
                foundOld++;
                toMigrate.add(mOld);
            } else if (mNew != null && mOld == null) {
                foundNew++;
            } else {
                System.err.println("PRECOND_FAIL: " + rel + "::" + name + " mOld=" + (mOld != null) + " mNew=" + (mNew != null));
                return RC_PRECOND_FAIL;
            }
        }
        if (foundNew == methodNames.size() && foundOld == 0) return RC_OK;
        if (foundOld != methodNames.size()) {
            System.err.println("PRECOND_FAIL: " + rel + " partial RLSE migration old=" + foundOld + " new=" + foundNew);
            return RC_PRECOND_FAIL;
        }
        if (checkOnly) return RC_NEEDS_PATCH;

        for (MethodNode m : toMigrate) {
            m.desc = newDesc;
            if (m.signature != null) m.signature = m.signature.replace(oldTypeDesc, newTypeDesc);
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && oldEvt.equals(mi.owner)) {
                    mi.owner = newEvt;
                } else if (n instanceof TypeInsnNode ti && oldEvt.equals(ti.desc)) {
                    ti.desc = newEvt;
                } else if (n instanceof FrameNode fn) {
                    replaceFrameList(fn.local, oldEvt, newEvt);
                    replaceFrameList(fn.stack, oldEvt, newEvt);
                }
            }
            if (m.localVariables != null) {
                for (LocalVariableNode lv : m.localVariables) {
                    if (oldTypeDesc.equals(lv.desc)) lv.desc = newTypeDesc;
                }
            }
        }

        // Update InnerClasses attribute if present
        if (cn.innerClasses != null) {
            boolean hasNewInner = false;
            for (InnerClassNode ic : cn.innerClasses) {
                if (newEvt.equals(ic.name)) hasNewInner = true;
            }
            for (InnerClassNode ic : cn.innerClasses) {
                if (oldEvt.equals(ic.name) && !hasNewInner) {
                    ic.name = newEvt;
                    ic.innerName = newEvt.substring(newEvt.indexOf('$') + 1);
                    hasNewInner = true;
                }
            }
        }

        writeClass(cr, cn, outDir, rel);
        return RC_NEEDS_PATCH;
    }

    static void replaceFrameList(List<Object> items, String oldName, String newName) {
        if (items == null) return;
        for (int i = 0; i < items.size(); i++) {
            if (oldName.equals(items.get(i))) {
                items.set(i, newName);
            }
        }
    }
}
'''


def find_java_tool(tool: str) -> str:
    ext = ".exe" if os.name == "nt" else ""
    jh = os.environ.get("JAVA_HOME")
    if jh:
        cand = pathlib.Path(jh) / "bin" / f"{tool}{ext}"
        if cand.is_file():
            return str(cand)
    found = shutil.which(tool)
    if found:
        return found
    raise FileNotFoundError(f"Could not locate {tool} (set JAVA_HOME or PATH)")


def find_asm_classpath(asm_dir: str | None) -> str:
    candidates: list[pathlib.Path] = []
    if asm_dir:
        candidates.append(pathlib.Path(asm_dir))
    for env_var in ("OALGO_ASM_DIR", "ASM_LIB_DIR"):
        env_dir = os.environ.get(env_var)
        if env_dir:
            candidates.append(pathlib.Path(env_dir))
    candidates.extend([
        pathlib.Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm",
        pathlib.Path.home() / ".m2" / "repository" / "org" / "ow2" / "asm",
        pathlib.Path.home() / "Documents" / "OalgoCraft Server" / "libraries" / "org" / "ow2" / "asm",
    ])
    for root in candidates:
        if not root.is_dir():
            continue
        jars: list[str] = []
        for art in ("asm", "asm-tree", "asm-commons", "asm-util"):
            found = sorted(
                p for p in root.rglob(f"{art}-9.*.jar")
                if not p.name.endswith(("-sources.jar", "-javadoc.jar"))
            )
            if found:
                jars.append(str(found[-1]))
        if len(jars) >= 2:
            return os.pathsep.join(jars)
    raise FileNotFoundError("Could not locate OW2 ASM 9.x JARs (pass --asm-dir or set OALGO_ASM_DIR / ASM_LIB_DIR)")


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def rewrite_jar_deterministic(src_jar: pathlib.Path, out_jar: pathlib.Path, replacements: dict[str, bytes]) -> None:
    entries: dict[str, tuple[bytes, int]] = {}
    with zipfile.ZipFile(src_jar, "r") as zin:
        for info in zin.infolist():
            if info.is_dir():
                continue
            name = info.filename
            upper = name.upper()
            if upper.startswith("META-INF/") and upper.endswith((".SF", ".RSA", ".DSA", ".EC")):
                continue
            if name in replacements:
                data = replacements[name]
                compress_type = zipfile.ZIP_DEFLATED
            else:
                data = zin.read(name)
                if name.startswith("META-INF/jarjar/") and name.endswith(".jar"):
                    compress_type = zipfile.ZIP_STORED
                else:
                    compress_type = info.compress_type
            entries[name] = (data, compress_type)

    out_jar.parent.mkdir(parents=True, exist_ok=True)
    tmp_jar = out_jar.with_suffix(out_jar.suffix + ".tmp")
    with zipfile.ZipFile(tmp_jar, "w") as zout:
        for name in sorted(entries.keys()):
            data, compress_type = entries[name]
            zi = zipfile.ZipInfo(filename=name, date_time=ZIP_DT)
            zi.compress_type = compress_type
            zi.external_attr = 0o644 << 16
            zout.writestr(zi, data, compress_type=compress_type)
    os.replace(tmp_jar, out_jar)


def compile_java_patcher(work_dir: pathlib.Path, asm_cp: str) -> pathlib.Path:
    java_src = work_dir / "V21IrisStrideRenderArphexPatcher.java"
    java_src.write_text(JAVA_PATCHER_SRC, encoding="utf-8", newline="\n")
    classes_dir = work_dir / "classes"
    classes_dir.mkdir(parents=True, exist_ok=True)
    javac = find_java_tool("javac")
    proc = subprocess.run(
        [javac, "-cp", asm_cp, "-d", str(classes_dir), str(java_src)],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        sys.stderr.write(proc.stdout)
        sys.stderr.write(proc.stderr)
        raise RuntimeError(f"javac failed with rc={proc.returncode}")
    return classes_dir


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Patch McJty-Suite, Lodestone, ArPhEx, and ArsNouveau-Suite for PR #312 (Iris stride, OIT RLSE, ArPhEx Creative sections)."
    )
    parser.add_argument("--target", required=True, choices=sorted(TARGET_CLASSES.keys()), help="Target mod JAR profile")
    parser.add_argument("--jar", required=True, help="Path to target JAR")
    parser.add_argument("--out", default=None, help="Output JAR path (defaults to in-place --jar)")
    parser.add_argument("--check", action="store_true", help="Check only (0=patched, 1=needs patch, 2=precondition failed)")
    parser.add_argument("--asm-dir", default=None, help="Directory containing OW2 ASM 9.x JARs")
    args = parser.parse_args()

    src_jar = pathlib.Path(args.jar).resolve()
    out_jar = pathlib.Path(args.out).resolve() if args.out else src_jar
    if not src_jar.is_file():
        print(f"PRECOND_FAIL: JAR not found: {src_jar}", file=sys.stderr)
        return 2

    target_classes = TARGET_CLASSES[args.target]
    asm_cp = find_asm_classpath(args.asm_dir)
    java = find_java_tool("java")

    with tempfile.TemporaryDirectory(prefix="v21_pr312_patch_") as td:
        work_dir = pathlib.Path(td)
        in_dir = work_dir / "in"
        out_dir = work_dir / "out"
        in_dir.mkdir()
        out_dir.mkdir()

        with zipfile.ZipFile(src_jar, "r") as zin:
            names = set(zin.namelist())
            for rel in target_classes:
                if rel not in names:
                    print(f"PRECOND_FAIL: missing {rel} in {src_jar}", file=sys.stderr)
                    return 2
                dst = in_dir / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(zin.read(rel))

        classes_dir = compile_java_patcher(work_dir, asm_cp)
        run_cp = f"{classes_dir}{os.pathsep}{asm_cp}"
        mode = "check" if args.check else "apply"
        proc = subprocess.run(
            [java, "-cp", run_cp, "V21IrisStrideRenderArphexPatcher", args.target, mode, str(in_dir), str(out_dir)],
            capture_output=True,
            text=True,
        )
        if proc.stdout:
            sys.stdout.write(proc.stdout)
        if proc.stderr:
            sys.stderr.write(proc.stderr)
        if args.check:
            return proc.returncode
        if proc.returncode != 0:
            return proc.returncode

        replacements: dict[str, bytes] = {}
        for rel in target_classes:
            patched = out_dir / rel
            if patched.is_file():
                replacements[rel] = patched.read_bytes()

        if replacements:
            rewrite_jar_deterministic(src_jar, out_jar, replacements)
        elif out_jar != src_jar:
            shutil.copy2(src_jar, out_jar)

        print(f"PATCH_OK: target={args.target} jar={out_jar} size={out_jar.stat().st_size} sha256={sha256_file(out_jar)}")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
