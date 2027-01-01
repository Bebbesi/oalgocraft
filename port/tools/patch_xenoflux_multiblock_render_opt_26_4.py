#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x render optimization patcher for TechPower-Suite-26.4.jar.

Targets `com/triptech/xenoflux/client/render/MultiblockCoreModelHelper.class` to
eliminate the two hot spots identified in client Spark profiling:

  1. Iris shadow pass fast-skip:
     - Adds a cached, lock-free MethodHandle probe `oalgo$isIrisShadowPass()` calling
       `net.irisshaders.iris.api.v0.IrisApi.getInstance().isRenderingShadowPass()` with
       safe `false` fallback when Iris is absent (server or non-Iris client).
     - Early-returns during Iris shadow pass in:
         * `submitDualPassModel` (12-arg and 14-arg overloads) — skips both pass 0
           (albedo) and pass 1 (emissive glow) plus `capturePose` / `PoseStack` work.
         * `lambda$submitDualPassModel$0..3` — defensive guard if a collector replays
           during shadow pass.
         * `submitGlassOverlay` (8-arg) and `submitGlassOverlayWithPose` (10-arg).
  2. Main-pass `renderModelPartSodiumSafe` & `capturePose` optimization:
     - Replaces per-frame recursive `ModelPart.visit` + `LinkedHashMap.forEach` +
       String path concatenation + per-cube `HashMap.get(path)` + per-cube ancestor
       chain re-checks + per-cube `ThreadLocal.get()` with a cached flattened DFS
       array (`{ ModelPart[], int[] depths, int[] nextAfterSubtree, ModelPart$Cube[][] }`)
       traversed via a tight iterative loop while preserving 100% identical animations,
       rotations, scales, `visible`/`skipDraw` culling, and `PoseStack` balance.
     - Caches `root.getAllParts().toArray(new ModelPart[0])` in a `WeakHashMap` for
       `capturePose(ModelPart)` to eliminate per-frame recursive `getAllParts()` overhead.
  3. Adds marker field `private static final boolean oalgo$xenoMbRenderOpt26 = true`.

Invariants:
  - `cr.accept(cn, 0)` + `ClassWriter(cr, ClassWriter.COMPUTE_MAXS)` ONLY (never
    `COMPUTE_FRAMES` or `EXPAND_FRAMES`).
  - Explicit `FrameNode` at every new branch/loop/catch target.
  - Verifies with `CheckClassAdapter(..., true)`, `BasicVerifier`, `major <= 69`,
    and zero duplicate `(name, desc)` fields/methods.
  - Preserves `ZIP_STORED` on directories and `META-INF/jarjar/*.jar` /
    `META-INF/jars/*.jar`, strips `.SF/.RSA/.DSA/.EC` signatures, verifies ZIP
    integrity, and replaces atomically.

Usage:
  python port/tools/patch_xenoflux_multiblock_render_opt_26_4.py --check <jar> [--asm-dir <dir>]
  python port/tools/patch_xenoflux_multiblock_render_opt_26_4.py --apply <jar> [--asm-dir <dir>]
  python port/tools/patch_xenoflux_multiblock_render_opt_26_4.py --self-test <jar> [--asm-dir <dir>]
Exit codes: 0 ok/applied, 1 pending (--check), 2 error.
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

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import (  # noqa: E402
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
    write_zip_entry,
)

TARGET_ENTRY = "com/triptech/xenoflux/client/render/MultiblockCoreModelHelper.class"
MARKER_FIELD = "oalgo$xenoMbRenderOpt26"

JAVA_PATCHER = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchXenoFluxMultiblockRenderOpt implements Opcodes {
    private static final String HELPER = "com/triptech/xenoflux/client/render/MultiblockCoreModelHelper";
    private static final String POSE_SNAP = HELPER + "$PoseSnapshot";
    private static final String MARKER = "oalgo$xenoMbRenderOpt26";

    private static final String POSE_STACK = "com/mojang/blaze3d/vertex/PoseStack";
    private static final String POSE = POSE_STACK + "$Pose";
    private static final String VERTEX_CONSUMER = "com/mojang/blaze3d/vertex/VertexConsumer";
    private static final String MODEL_PART = "net/minecraft/client/model/geom/ModelPart";
    private static final String MODEL_CUBE = MODEL_PART + "$Cube";
    private static final String MODEL_POLY = MODEL_PART + "$Polygon";
    private static final String MODEL_VERT = MODEL_PART + "$Vertex";
    private static final String MODEL_VISITOR = MODEL_PART + "$Visitor";
    private static final String SUBMIT_COLLECTOR = "net/minecraft/client/renderer/SubmitNodeCollector";
    private static final String IDENTIFIER = "net/minecraft/resources/Identifier";
    private static final String VEC3F = "org/joml/Vector3f";
    private static final String VEC3FC = "org/joml/Vector3fc";
    private static final String MAT4F = "org/joml/Matrix4f";

    private static final String MH = "java/lang/invoke/MethodHandle";
    private static final String MHS = "java/lang/invoke/MethodHandles";
    private static final String MH_LOOKUP = MHS + "$Lookup";
    private static final String MT = "java/lang/invoke/MethodType";

    private static final int ACC_PS = ACC_PRIVATE | ACC_STATIC;
    private static final int ACC_PSS = ACC_PRIVATE | ACC_STATIC | ACC_SYNCHRONIZED;
    private static final int ACC_PSF = ACC_PRIVATE | ACC_STATIC | ACC_FINAL;
    private static final int ACC_PSV = ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE;

    private static boolean hasField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) {
            if (name.equals(fn.name)) return true;
        }
        return false;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) return mn;
        }
        return null;
    }

    private static FrameNode fullFrame(Object[] locals, Object[] stack) {
        return new FrameNode(F_FULL, locals.length, locals, stack.length, stack);
    }

    private static FrameNode fullFrame(Object... locals) {
        return new FrameNode(F_FULL, locals.length, locals, 0, new Object[0]);
    }

    /**
     * Prepends `if (oalgo$isIrisShadowPass()) return;` at bytecode 0 of a void method.
     * Because bytecode 0 has the method's initial parameter frame and an empty stack,
     * `F_SAME` at `lContinue` matches the exact original entry frame.
     */
    private static void prependShadowSkip(MethodNode mn) {
        if (!mn.desc.endsWith(")V")) {
            throw new IllegalStateException("Expected void method for shadow skip: " + mn.name + mn.desc);
        }
        LabelNode lContinue = new LabelNode();
        InsnList pre = new InsnList();
        pre.add(new MethodInsnNode(INVOKESTATIC, HELPER, "oalgo$isIrisShadowPass", "()Z", false));
        pre.add(new JumpInsnNode(IFEQ, lContinue));
        pre.add(new InsnNode(RETURN));
        pre.add(lContinue);
        pre.add(new FrameNode(F_SAME, 0, null, 0, null));
        mn.instructions.insert(pre);
    }

    private static MethodNode buildIsIrisShadowPass() {
        MethodNode mn = new MethodNode(ACC_PS, "oalgo$isIrisShadowPass", "()Z", null, null);
        InsnList il = mn.instructions;
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lNot1 = new LabelNode();
        LabelNode lInit = new LabelNode();

        mn.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, "java/lang/Throwable"));

        // int st = oalgo$irisState;
        il.add(new FieldInsnNode(GETSTATIC, HELPER, "oalgo$irisState", "I"));
        il.add(new VarInsnNode(ISTORE, 0));
        il.add(new VarInsnNode(ILOAD, 0));
        il.add(new InsnNode(ICONST_1));
        il.add(new JumpInsnNode(IF_ICMPNE, lNot1));

        il.add(lTryStart);
        il.add(new FieldInsnNode(GETSTATIC, HELPER, "oalgo$irisShadowMh", "L" + MH + ";"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, MH, "invokeExact", "()Z", false));
        il.add(new InsnNode(IRETURN));
        il.add(lTryEnd);

        il.add(lCatch);
        il.add(fullFrame(new Object[] { INTEGER }, new Object[] { "java/lang/Throwable" }));
        il.add(new InsnNode(POP));
        il.add(new InsnNode(ICONST_M1));
        il.add(new FieldInsnNode(PUTSTATIC, HELPER, "oalgo$irisState", "I"));
        il.add(new InsnNode(ICONST_0));
        il.add(new InsnNode(IRETURN));

        il.add(lNot1);
        il.add(fullFrame(INTEGER));
        il.add(new VarInsnNode(ILOAD, 0));
        il.add(new JumpInsnNode(IFGE, lInit));
        il.add(new InsnNode(ICONST_0));
        il.add(new InsnNode(IRETURN));

        il.add(lInit);
        il.add(fullFrame(INTEGER));
        il.add(new MethodInsnNode(INVOKESTATIC, HELPER, "oalgo$initIrisShadowPass", "()Z", false));
        il.add(new InsnNode(IRETURN));
        return mn;
    }

    private static MethodNode buildInitIrisShadowPass() {
        MethodNode mn = new MethodNode(ACC_PSS, "oalgo$initIrisShadowPass", "()Z", null, null);
        InsnList il = mn.instructions;
        LabelNode lNot1 = new LabelNode();
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lApiNotNull = new LabelNode();

        mn.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, "java/lang/Throwable"));

        // if (oalgo$irisState == 1) return oalgo$isIrisShadowPass();
        il.add(new FieldInsnNode(GETSTATIC, HELPER, "oalgo$irisState", "I"));
        il.add(new InsnNode(ICONST_1));
        il.add(new JumpInsnNode(IF_ICMPNE, lNot1));
        il.add(new MethodInsnNode(INVOKESTATIC, HELPER, "oalgo$isIrisShadowPass", "()Z", false));
        il.add(new InsnNode(IRETURN));

        il.add(lNot1);
        il.add(fullFrame());
        // if (oalgo$irisState < 0) return false;
        il.add(new FieldInsnNode(GETSTATIC, HELPER, "oalgo$irisState", "I"));
        il.add(new JumpInsnNode(IFGE, lTryStart));
        il.add(new InsnNode(ICONST_0));
        il.add(new InsnNode(IRETURN));

        il.add(lTryStart);
        il.add(fullFrame());
        // Class<?> cls = Class.forName("net.irisshaders.iris.api.v0.IrisApi");
        il.add(new LdcInsnNode("net.irisshaders.iris.api.v0.IrisApi"));
        il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Class", "forName", "(Ljava/lang/String;)Ljava/lang/Class;", false));
        il.add(new VarInsnNode(ASTORE, 0));

        // Object api = cls.getMethod("getInstance", new Class[0]).invoke(null, new Object[0]);
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new LdcInsnNode("getInstance"));
        il.add(new InsnNode(ICONST_0));
        il.add(new TypeInsnNode(ANEWARRAY, "java/lang/Class"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Class", "getMethod", "(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;", false));
        il.add(new InsnNode(ACONST_NULL));
        il.add(new InsnNode(ICONST_0));
        il.add(new TypeInsnNode(ANEWARRAY, "java/lang/Object"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/reflect/Method", "invoke", "(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new VarInsnNode(ASTORE, 1));

        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new JumpInsnNode(IFNONNULL, lApiNotNull));
        il.add(new InsnNode(ICONST_M1));
        il.add(new FieldInsnNode(PUTSTATIC, HELPER, "oalgo$irisState", "I"));
        il.add(new InsnNode(ICONST_0));
        il.add(new InsnNode(IRETURN));

        il.add(lApiNotNull);
        il.add(fullFrame("java/lang/Class", "java/lang/Object"));
        // MethodHandle mh = MethodHandles.publicLookup().findVirtual(cls, "isRenderingShadowPass", MethodType.methodType(Boolean.TYPE)).bindTo(api);
        il.add(new MethodInsnNode(INVOKESTATIC, MHS, "publicLookup", "()L" + MH_LOOKUP + ";", false));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new LdcInsnNode("isRenderingShadowPass"));
        il.add(new FieldInsnNode(GETSTATIC, "java/lang/Boolean", "TYPE", "Ljava/lang/Class;"));
        il.add(new MethodInsnNode(INVOKESTATIC, MT, "methodType", "(Ljava/lang/Class;)L" + MT + ";", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, MH_LOOKUP, "findVirtual", "(Ljava/lang/Class;Ljava/lang/String;L" + MT + ";)L" + MH + ";", false));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, MH, "bindTo", "(Ljava/lang/Object;)L" + MH + ";", false));
        il.add(new VarInsnNode(ASTORE, 2));

        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new FieldInsnNode(PUTSTATIC, HELPER, "oalgo$irisShadowMh", "L" + MH + ";"));
        il.add(new InsnNode(ICONST_1));
        il.add(new FieldInsnNode(PUTSTATIC, HELPER, "oalgo$irisState", "I"));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, MH, "invokeExact", "()Z", false));
        il.add(new InsnNode(IRETURN));
        il.add(lTryEnd);

        il.add(lCatch);
        il.add(fullFrame(new Object[0], new Object[] { "java/lang/Throwable" }));
        il.add(new InsnNode(POP));
        il.add(new InsnNode(ICONST_M1));
        il.add(new FieldInsnNode(PUTSTATIC, HELPER, "oalgo$irisState", "I"));
        il.add(new InsnNode(ICONST_0));
        il.add(new InsnNode(IRETURN));
        return mn;
    }

    private static MethodNode buildGetAllPartsCached() {
        String arrDesc = "[L" + MODEL_PART + ";";
        MethodNode mn = new MethodNode(ACC_PSS, "oalgo$getAllPartsCached", "(L" + MODEL_PART + ";)" + arrDesc, null, null);
        InsnList il = mn.instructions;
        LabelNode lMiss = new LabelNode();

        il.add(new FieldInsnNode(GETSTATIC, HELPER, "oalgo$allPartsCache", "Ljava/util/Map;"));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, arrDesc));
        il.add(new VarInsnNode(ASTORE, 1));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new JumpInsnNode(IFNULL, lMiss));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new InsnNode(ARETURN));

        il.add(lMiss);
        il.add(fullFrame(MODEL_PART, arrDesc));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, MODEL_PART, "getAllParts", "()Ljava/util/List;", false));
        il.add(new InsnNode(ICONST_0));
        il.add(new TypeInsnNode(ANEWARRAY, MODEL_PART));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "toArray", "([Ljava/lang/Object;)[Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, arrDesc));
        il.add(new VarInsnNode(ASTORE, 1));
        il.add(new FieldInsnNode(GETSTATIC, HELPER, "oalgo$allPartsCache", "Ljava/util/Map;"));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new InsnNode(POP));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new InsnNode(ARETURN));
        return mn;
    }

    private static void patchCapturePose(ClassNode cn) {
        MethodNode mn = findMethod(cn, "capturePose", "(L" + MODEL_PART + ";)L" + POSE_SNAP + ";");
        if (mn == null) throw new IllegalStateException("Missing capturePose(ModelPart)");

        AbstractInsnNode getAllParts = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == INVOKEVIRTUAL
                    && MODEL_PART.equals(mi.owner)
                    && "getAllParts".equals(mi.name)
                    && "()Ljava/util/List;".equals(mi.desc)) {
                getAllParts = mi;
                break;
            }
        }
        if (getAllParts == null) throw new IllegalStateException("capturePose missing ModelPart.getAllParts()");

        // Find the `astore 2` right after `checkcast [LModelPart;`
        AbstractInsnNode prevAload0 = getAllParts.getPrevious();
        if (!(prevAload0 instanceof VarInsnNode v0 && v0.getOpcode() == ALOAD && v0.var == 0)) {
            throw new IllegalStateException("Unexpected instruction before getAllParts in capturePose");
        }
        AbstractInsnNode endCast = null;
        for (AbstractInsnNode cur = getAllParts.getNext(); cur != null; cur = cur.getNext()) {
            if (cur instanceof TypeInsnNode ti && ti.getOpcode() == CHECKCAST && ("[L" + MODEL_PART + ";").equals(ti.desc)) {
                endCast = cur;
                break;
            }
        }
        if (endCast == null) throw new IllegalStateException("Missing checkcast [LModelPart; in capturePose");

        // Replace [prevAload0 .. endCast] with:
        //   ACONST_NULL; ASTORE 1; ALOAD 0; INVOKESTATIC oalgo$getAllPartsCached
        // Keeping local 1 = null preserves the existing StackMapTable slot 1 (java/util/List).
        InsnList rep = new InsnList();
        rep.add(new InsnNode(ACONST_NULL));
        rep.add(new VarInsnNode(ASTORE, 1));
        rep.add(new VarInsnNode(ALOAD, 0));
        rep.add(new MethodInsnNode(INVOKESTATIC, HELPER, "oalgo$getAllPartsCached", "(L" + MODEL_PART + ";)[L" + MODEL_PART + ";", false));
        mn.instructions.insertBefore(prevAload0, rep);

        AbstractInsnNode cur = prevAload0;
        while (cur != null) {
            AbstractInsnNode next = cur.getNext();
            mn.instructions.remove(cur);
            if (cur == endCast) break;
            cur = next;
        }
    }

    private static MethodNode buildCollectCube() {
        String desc = "(Ljava/util/LinkedHashMap;L" + POSE + ";Ljava/lang/String;IL" + MODEL_CUBE + ";)V";
        MethodNode mn = new MethodNode(ACC_PS, "oalgo$collectCube", desc, null, null);
        InsnList il = mn.instructions;
        LabelNode lHave = new LabelNode();

        // ArrayList list = (ArrayList) map.get(path);
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/LinkedHashMap", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(CHECKCAST, "java/util/ArrayList"));
        il.add(new VarInsnNode(ASTORE, 5));

        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new JumpInsnNode(IFNONNULL, lHave));

        il.add(new TypeInsnNode(NEW, "java/util/ArrayList"));
        il.add(new InsnNode(DUP));
        il.add(new InsnNode(ICONST_4));
        il.add(new MethodInsnNode(INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
        il.add(new VarInsnNode(ASTORE, 5));

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/LinkedHashMap", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new InsnNode(POP));

        il.add(lHave);
        il.add(fullFrame("java/util/LinkedHashMap", POSE, "java/lang/String", INTEGER, MODEL_CUBE, "java/util/ArrayList"));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(POP));
        il.add(new InsnNode(RETURN));
        return mn;
    }

    private static MethodNode buildFlattenDfs() {
        String desc = "(L" + MODEL_PART + ";ILjava/util/IdentityHashMap;Ljava/util/IdentityHashMap;"
                + "Ljava/util/ArrayList;Ljava/util/ArrayList;Ljava/util/ArrayList;Ljava/util/ArrayList;)V";
        MethodNode mn = new MethodNode(ACC_PS, "oalgo$flattenDfs", desc, null, null);
        InsnList il = mn.instructions;
        LabelNode lLoop = new LabelNode();
        LabelNode lAfterKids = new LabelNode();

        // int myIdx = outParts.size(); (local 8)
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "size", "()I", false));
        il.add(new VarInsnNode(ISTORE, 8));

        // outParts.add(node);
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(POP));

        // outDepths.add(Integer.valueOf(depth));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(POP));

        // outNext.add(Integer.valueOf(0));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new InsnNode(ICONST_0));
        il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(POP));

        // outCubes.add(cubesMap.get(node));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/IdentityHashMap", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(POP));

        // ArrayList kids = (ArrayList) childrenMap.get(node); (local 9)
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/IdentityHashMap", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(CHECKCAST, "java/util/ArrayList"));
        il.add(new VarInsnNode(ASTORE, 9));

        il.add(new VarInsnNode(ALOAD, 9));
        il.add(new JumpInsnNode(IFNULL, lAfterKids));

        // int kn = kids.size(); (local 11), int k = 0; (local 10)
        il.add(new VarInsnNode(ALOAD, 9));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "size", "()I", false));
        il.add(new VarInsnNode(ISTORE, 11));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 10));

        il.add(lLoop);
        il.add(fullFrame(
                MODEL_PART, INTEGER, "java/util/IdentityHashMap", "java/util/IdentityHashMap",
                "java/util/ArrayList", "java/util/ArrayList", "java/util/ArrayList", "java/util/ArrayList",
                INTEGER, "java/util/ArrayList", INTEGER, INTEGER));
        il.add(new VarInsnNode(ILOAD, 10));
        il.add(new VarInsnNode(ILOAD, 11));
        il.add(new JumpInsnNode(IF_ICMPGE, lAfterKids));

        il.add(new VarInsnNode(ALOAD, 9));
        il.add(new VarInsnNode(ILOAD, 10));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "get", "(I)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(CHECKCAST, MODEL_PART));
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new InsnNode(ICONST_1));
        il.add(new InsnNode(IADD));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new MethodInsnNode(INVOKESTATIC, HELPER, "oalgo$flattenDfs", desc, false));

        il.add(new IincInsnNode(10, 1));
        il.add(new JumpInsnNode(GOTO, lLoop));

        il.add(lAfterKids);
        il.add(fullFrame(
                MODEL_PART, INTEGER, "java/util/IdentityHashMap", "java/util/IdentityHashMap",
                "java/util/ArrayList", "java/util/ArrayList", "java/util/ArrayList", "java/util/ArrayList",
                INTEGER, "java/util/ArrayList"));
        // outNext.set(myIdx, Integer.valueOf(outParts.size()));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new VarInsnNode(ILOAD, 8));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "size", "()I", false));
        il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "set", "(ILjava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new InsnNode(POP));
        il.add(new InsnNode(RETURN));
        return mn;
    }

    private static MethodNode buildGetOrBuildFlatTree() {
        MethodNode mn = new MethodNode(ACC_PSS, "oalgo$getOrBuildFlatTree", "(L" + MODEL_PART + ";)[Ljava/lang/Object;", null, null);
        InsnList il = mn.instructions;

        LabelNode lMiss = new LabelNode();
        LabelNode lNonEmpty = new LabelNode();
        LabelNode lEntryLoop = new LabelNode();
        LabelNode lEntryEnd = new LabelNode();
        LabelNode lChainLoop = new LabelNode();
        LabelNode lChainEnd = new LabelNode();
        LabelNode lHaveKids = new LabelNode();
        LabelNode lSkipAddKid = new LabelNode();
        LabelNode lCopyLoop = new LabelNode();
        LabelNode lCopyEnd = new LabelNode();

        // Object[] cached = (Object[]) oalgo$flatTreeCache.get(root);
        il.add(new FieldInsnNode(GETSTATIC, HELPER, "oalgo$flatTreeCache", "Ljava/util/Map;"));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, "[Ljava/lang/Object;"));
        il.add(new VarInsnNode(ASTORE, 1));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new JumpInsnNode(IFNULL, lMiss));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new InsnNode(ARETURN));

        il.add(lMiss);
        il.add(fullFrame(MODEL_PART, "[Ljava/lang/Object;"));

        // LinkedHashMap pathCubes = new LinkedHashMap(); (local 2)
        il.add(new TypeInsnNode(NEW, "java/util/LinkedHashMap"));
        il.add(new InsnNode(DUP));
        il.add(new MethodInsnNode(INVOKESPECIAL, "java/util/LinkedHashMap", "<init>", "()V", false));
        il.add(new VarInsnNode(ASTORE, 2));

        // PoseStack ps = new PoseStack(); (local 3)
        il.add(new TypeInsnNode(NEW, POSE_STACK));
        il.add(new InsnNode(DUP));
        il.add(new MethodInsnNode(INVOKESPECIAL, POSE_STACK, "<init>", "()V", false));
        il.add(new VarInsnNode(ASTORE, 3));

        // root.visit(ps, (pose, path, idx, cube) -> oalgo$collectCube(pathCubes, pose, path, idx, cube));
        Handle bsm = new Handle(
                H_INVOKESTATIC,
                "java/lang/invoke/LambdaMetafactory",
                "metafactory",
                "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;"
                        + "Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;Ljava/lang/invoke/MethodType;)"
                        + "Ljava/lang/invoke/CallSite;",
                false);
        Type samType = Type.getMethodType("(L" + POSE + ";Ljava/lang/String;IL" + MODEL_CUBE + ";)V");
        Handle impl = new Handle(
                H_INVOKESTATIC,
                HELPER,
                "oalgo$collectCube",
                "(Ljava/util/LinkedHashMap;L" + POSE + ";Ljava/lang/String;IL" + MODEL_CUBE + ";)V",
                false);
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new InvokeDynamicInsnNode("visit", "(Ljava/util/LinkedHashMap;)L" + MODEL_VISITOR + ";", bsm, samType, impl, samType));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, MODEL_PART, "visit", "(L" + POSE_STACK + ";L" + MODEL_VISITOR + ";)V", false));

        // if (pathCubes.isEmpty()) { cached = new Object[]{ new ModelPart[0], new int[0], new int[0], new Cube[0][] }; put; return; }
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/LinkedHashMap", "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(IFEQ, lNonEmpty));

        il.add(new InsnNode(ICONST_4));
        il.add(new TypeInsnNode(ANEWARRAY, "java/lang/Object"));
        il.add(new InsnNode(DUP));
        il.add(new InsnNode(ICONST_0));
        il.add(new InsnNode(ICONST_0));
        il.add(new TypeInsnNode(ANEWARRAY, MODEL_PART));
        il.add(new InsnNode(AASTORE));
        il.add(new InsnNode(DUP));
        il.add(new InsnNode(ICONST_1));
        il.add(new InsnNode(ICONST_0));
        il.add(new IntInsnNode(NEWARRAY, T_INT));
        il.add(new InsnNode(AASTORE));
        il.add(new InsnNode(DUP));
        il.add(new InsnNode(ICONST_2));
        il.add(new InsnNode(ICONST_0));
        il.add(new IntInsnNode(NEWARRAY, T_INT));
        il.add(new InsnNode(AASTORE));
        il.add(new InsnNode(DUP));
        il.add(new InsnNode(ICONST_3));
        il.add(new InsnNode(ICONST_0));
        il.add(new TypeInsnNode(ANEWARRAY, "[L" + MODEL_CUBE + ";"));
        il.add(new InsnNode(AASTORE));
        il.add(new VarInsnNode(ASTORE, 1));
        il.add(new FieldInsnNode(GETSTATIC, HELPER, "oalgo$flatTreeCache", "Ljava/util/Map;"));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new InsnNode(POP));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new InsnNode(ARETURN));

        il.add(lNonEmpty);
        il.add(fullFrame(MODEL_PART, "[Ljava/lang/Object;", "java/util/LinkedHashMap", POSE_STACK));

        // IdentityHashMap childrenMap = new IdentityHashMap(); (local 4)
        il.add(new TypeInsnNode(NEW, "java/util/IdentityHashMap"));
        il.add(new InsnNode(DUP));
        il.add(new MethodInsnNode(INVOKESPECIAL, "java/util/IdentityHashMap", "<init>", "()V", false));
        il.add(new VarInsnNode(ASTORE, 4));

        // IdentityHashMap cubesMap = new IdentityHashMap(); (local 5)
        il.add(new TypeInsnNode(NEW, "java/util/IdentityHashMap"));
        il.add(new InsnNode(DUP));
        il.add(new MethodInsnNode(INVOKESPECIAL, "java/util/IdentityHashMap", "<init>", "()V", false));
        il.add(new VarInsnNode(ASTORE, 5));

        // Iterator it = pathCubes.entrySet().iterator(); (local 6)
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/LinkedHashMap", "entrySet", "()Ljava/util/Set;", false));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(ASTORE, 6));

        il.add(lEntryLoop);
        il.add(fullFrame(
                MODEL_PART, "[Ljava/lang/Object;", "java/util/LinkedHashMap", POSE_STACK,
                "java/util/IdentityHashMap", "java/util/IdentityHashMap", "java/util/Iterator"));
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(IFEQ, lEntryEnd));

        // Map.Entry entry = (Map.Entry) it.next(); (local 7)
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, "java/util/Map$Entry"));
        il.add(new VarInsnNode(ASTORE, 7));

        // ModelPart[] chain = resolvePathChain(root, (String) entry.getKey()); (local 8)
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map$Entry", "getKey", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, "java/lang/String"));
        il.add(new MethodInsnNode(INVOKESTATIC, HELPER, "resolvePathChain", "(L" + MODEL_PART + ";Ljava/lang/String;)[L" + MODEL_PART + ";", false));
        il.add(new VarInsnNode(ASTORE, 8));

        // int lenMinus1 = chain.length - 1; (local 10)
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new InsnNode(ARRAYLENGTH));
        il.add(new InsnNode(ICONST_1));
        il.add(new InsnNode(ISUB));
        il.add(new VarInsnNode(ISTORE, 10));
        il.add(new VarInsnNode(ILOAD, 10));
        il.add(new JumpInsnNode(IFLT, lEntryLoop));

        // for (int j = 0; j < lenMinus1; j++) (local 9)
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 9));

        il.add(lChainLoop);
        il.add(fullFrame(
                MODEL_PART, "[Ljava/lang/Object;", "java/util/LinkedHashMap", POSE_STACK,
                "java/util/IdentityHashMap", "java/util/IdentityHashMap", "java/util/Iterator",
                "java/util/Map$Entry", "[L" + MODEL_PART + ";", INTEGER, INTEGER));
        il.add(new VarInsnNode(ILOAD, 9));
        il.add(new VarInsnNode(ILOAD, 10));
        il.add(new JumpInsnNode(IF_ICMPGE, lChainEnd));

        // ModelPart parent = chain[j]; ModelPart child = chain[j + 1]; (local 12)
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new VarInsnNode(ILOAD, 9));
        il.add(new InsnNode(ICONST_1));
        il.add(new InsnNode(IADD));
        il.add(new InsnNode(AALOAD));
        il.add(new VarInsnNode(ASTORE, 12));

        // ArrayList kids = (ArrayList) childrenMap.get(chain[j]); (local 11)
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new VarInsnNode(ILOAD, 9));
        il.add(new InsnNode(AALOAD));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/IdentityHashMap", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(CHECKCAST, "java/util/ArrayList"));
        il.add(new VarInsnNode(ASTORE, 11));

        il.add(new VarInsnNode(ALOAD, 11));
        il.add(new JumpInsnNode(IFNONNULL, lHaveKids));

        il.add(new TypeInsnNode(NEW, "java/util/ArrayList"));
        il.add(new InsnNode(DUP));
        il.add(new InsnNode(ICONST_4));
        il.add(new MethodInsnNode(INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
        il.add(new VarInsnNode(ASTORE, 11));

        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new VarInsnNode(ILOAD, 9));
        il.add(new InsnNode(AALOAD));
        il.add(new VarInsnNode(ALOAD, 11));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/IdentityHashMap", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new InsnNode(POP));

        il.add(lHaveKids);
        il.add(fullFrame(
                MODEL_PART, "[Ljava/lang/Object;", "java/util/LinkedHashMap", POSE_STACK,
                "java/util/IdentityHashMap", "java/util/IdentityHashMap", "java/util/Iterator",
                "java/util/Map$Entry", "[L" + MODEL_PART + ";", INTEGER, INTEGER,
                "java/util/ArrayList", MODEL_PART));
        // if (!kids.contains(child)) kids.add(child);
        il.add(new VarInsnNode(ALOAD, 11));
        il.add(new VarInsnNode(ALOAD, 12));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "contains", "(Ljava/lang/Object;)Z", false));
        il.add(new JumpInsnNode(IFNE, lSkipAddKid));
        il.add(new VarInsnNode(ALOAD, 11));
        il.add(new VarInsnNode(ALOAD, 12));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(POP));

        il.add(lSkipAddKid);
        il.add(fullFrame(
                MODEL_PART, "[Ljava/lang/Object;", "java/util/LinkedHashMap", POSE_STACK,
                "java/util/IdentityHashMap", "java/util/IdentityHashMap", "java/util/Iterator",
                "java/util/Map$Entry", "[L" + MODEL_PART + ";", INTEGER, INTEGER,
                "java/util/ArrayList", MODEL_PART));
        il.add(new IincInsnNode(9, 1));
        il.add(new JumpInsnNode(GOTO, lChainLoop));

        il.add(lChainEnd);
        il.add(fullFrame(
                MODEL_PART, "[Ljava/lang/Object;", "java/util/LinkedHashMap", POSE_STACK,
                "java/util/IdentityHashMap", "java/util/IdentityHashMap", "java/util/Iterator",
                "java/util/Map$Entry", "[L" + MODEL_PART + ";", INTEGER, INTEGER));
        // cubesMap.put(chain[lenMinus1], ((ArrayList) entry.getValue()).toArray(new ModelPart$Cube[0]));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new VarInsnNode(ILOAD, 10));
        il.add(new InsnNode(AALOAD));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map$Entry", "getValue", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(CHECKCAST, "java/util/ArrayList"));
        il.add(new InsnNode(ICONST_0));
        il.add(new TypeInsnNode(ANEWARRAY, MODEL_CUBE));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "toArray", "([Ljava/lang/Object;)[Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(CHECKCAST, "[L" + MODEL_CUBE + ";"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/IdentityHashMap", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new InsnNode(POP));
        il.add(new JumpInsnNode(GOTO, lEntryLoop));

        il.add(lEntryEnd);
        il.add(fullFrame(
                MODEL_PART, "[Ljava/lang/Object;", "java/util/LinkedHashMap", POSE_STACK,
                "java/util/IdentityHashMap", "java/util/IdentityHashMap", "java/util/Iterator"));

        // Flatten DFS into 4 ArrayLists (locals 7, 8, 9, 10)
        for (int slot = 7; slot <= 10; slot++) {
            il.add(new TypeInsnNode(NEW, "java/util/ArrayList"));
            il.add(new InsnNode(DUP));
            il.add(new MethodInsnNode(INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
            il.add(new VarInsnNode(ASTORE, slot));
        }
        String flattenDesc = "(L" + MODEL_PART + ";ILjava/util/IdentityHashMap;Ljava/util/IdentityHashMap;"
                + "Ljava/util/ArrayList;Ljava/util/ArrayList;Ljava/util/ArrayList;Ljava/util/ArrayList;)V";
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new VarInsnNode(ALOAD, 5));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new VarInsnNode(ALOAD, 9));
        il.add(new VarInsnNode(ALOAD, 10));
        il.add(new MethodInsnNode(INVOKESTATIC, HELPER, "oalgo$flattenDfs", flattenDesc, false));

        // int n = outParts.size(); (local 11)
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "size", "()I", false));
        il.add(new VarInsnNode(ISTORE, 11));

        // Allocate parallel arrays: partsArr (12), depthsArr (13), nextArr (14), cubesArr (15)
        il.add(new VarInsnNode(ILOAD, 11));
        il.add(new TypeInsnNode(ANEWARRAY, MODEL_PART));
        il.add(new VarInsnNode(ASTORE, 12));
        il.add(new VarInsnNode(ILOAD, 11));
        il.add(new IntInsnNode(NEWARRAY, T_INT));
        il.add(new VarInsnNode(ASTORE, 13));
        il.add(new VarInsnNode(ILOAD, 11));
        il.add(new IntInsnNode(NEWARRAY, T_INT));
        il.add(new VarInsnNode(ASTORE, 14));
        il.add(new VarInsnNode(ILOAD, 11));
        il.add(new TypeInsnNode(ANEWARRAY, "[L" + MODEL_CUBE + ";"));
        il.add(new VarInsnNode(ASTORE, 15));

        // int i = 0; (local 16)
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 16));

        il.add(lCopyLoop);
        il.add(fullFrame(
                MODEL_PART, "[Ljava/lang/Object;", "java/util/LinkedHashMap", POSE_STACK,
                "java/util/IdentityHashMap", "java/util/IdentityHashMap", "java/util/Iterator",
                "java/util/ArrayList", "java/util/ArrayList", "java/util/ArrayList", "java/util/ArrayList",
                INTEGER, "[L" + MODEL_PART + ";", "[I", "[I", "[[L" + MODEL_CUBE + ";", INTEGER));
        il.add(new VarInsnNode(ILOAD, 16));
        il.add(new VarInsnNode(ILOAD, 11));
        il.add(new JumpInsnNode(IF_ICMPGE, lCopyEnd));

        // partsArr[i] = (ModelPart) outParts.get(i);
        il.add(new VarInsnNode(ALOAD, 12));
        il.add(new VarInsnNode(ILOAD, 16));
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new VarInsnNode(ILOAD, 16));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "get", "(I)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(CHECKCAST, MODEL_PART));
        il.add(new InsnNode(AASTORE));

        // depthsArr[i] = ((Integer) outDepths.get(i)).intValue();
        il.add(new VarInsnNode(ALOAD, 13));
        il.add(new VarInsnNode(ILOAD, 16));
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new VarInsnNode(ILOAD, 16));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "get", "(I)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(CHECKCAST, "java/lang/Integer"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
        il.add(new InsnNode(IASTORE));

        // nextArr[i] = ((Integer) outNext.get(i)).intValue();
        il.add(new VarInsnNode(ALOAD, 14));
        il.add(new VarInsnNode(ILOAD, 16));
        il.add(new VarInsnNode(ALOAD, 9));
        il.add(new VarInsnNode(ILOAD, 16));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "get", "(I)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(CHECKCAST, "java/lang/Integer"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
        il.add(new InsnNode(IASTORE));

        // cubesArr[i] = (ModelPart$Cube[]) outCubes.get(i);
        il.add(new VarInsnNode(ALOAD, 15));
        il.add(new VarInsnNode(ILOAD, 16));
        il.add(new VarInsnNode(ALOAD, 10));
        il.add(new VarInsnNode(ILOAD, 16));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "get", "(I)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(CHECKCAST, "[L" + MODEL_CUBE + ";"));
        il.add(new InsnNode(AASTORE));

        il.add(new IincInsnNode(16, 1));
        il.add(new JumpInsnNode(GOTO, lCopyLoop));

        il.add(lCopyEnd);
        il.add(fullFrame(
                MODEL_PART, "[Ljava/lang/Object;", "java/util/LinkedHashMap", POSE_STACK,
                "java/util/IdentityHashMap", "java/util/IdentityHashMap", "java/util/Iterator",
                "java/util/ArrayList", "java/util/ArrayList", "java/util/ArrayList", "java/util/ArrayList",
                INTEGER, "[L" + MODEL_PART + ";", "[I", "[I", "[[L" + MODEL_CUBE + ";", INTEGER));

        il.add(new InsnNode(ICONST_4));
        il.add(new TypeInsnNode(ANEWARRAY, "java/lang/Object"));
        il.add(new InsnNode(DUP));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ALOAD, 12));
        il.add(new InsnNode(AASTORE));
        il.add(new InsnNode(DUP));
        il.add(new InsnNode(ICONST_1));
        il.add(new VarInsnNode(ALOAD, 13));
        il.add(new InsnNode(AASTORE));
        il.add(new InsnNode(DUP));
        il.add(new InsnNode(ICONST_2));
        il.add(new VarInsnNode(ALOAD, 14));
        il.add(new InsnNode(AASTORE));
        il.add(new InsnNode(DUP));
        il.add(new InsnNode(ICONST_3));
        il.add(new VarInsnNode(ALOAD, 15));
        il.add(new InsnNode(AASTORE));
        il.add(new VarInsnNode(ASTORE, 1));

        il.add(new FieldInsnNode(GETSTATIC, HELPER, "oalgo$flatTreeCache", "Ljava/util/Map;"));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new InsnNode(POP));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new InsnNode(ARETURN));
        return mn;
    }

    /**
     * Replaces `renderModelPartSodiumSafe(ModelPart, PoseStack, VertexConsumer, int light, int overlay, int color)`
     * with a flat iterative DFS loop over the cached node arrays.
     */
    private static void patchRenderModelPartSodiumSafe(ClassNode cn) {
        String desc = "(L" + MODEL_PART + ";L" + POSE_STACK + ";L" + VERTEX_CONSUMER + ";III)V";
        MethodNode mn = findMethod(cn, "renderModelPartSodiumSafe", desc);
        if (mn == null) throw new IllegalStateException("Missing renderModelPartSodiumSafe");

        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        InsnList il = mn.instructions;

        // Locals 0..14 (invariant types across entire try block):
        //  0: ModelPart root
        //  1: PoseStack poseStack
        //  2: VertexConsumer consumer
        //  3: int light
        //  4: int overlay
        //  5: int color
        //  6: ModelPart[] parts
        //  7: int[] depths
        //  8: int[] nextAfter
        //  9: ModelPart$Cube[][] cubes
        // 10: Vector3f scratchNormal
        // 11: Vector3f scratchPos
        // 12: int n
        // 13: int stackDepth
        // 14: int i
        Object[] baseLocals = new Object[] {
            MODEL_PART, POSE_STACK, VERTEX_CONSUMER, INTEGER, INTEGER, INTEGER,
            "[L" + MODEL_PART + ";", "[I", "[I", "[[L" + MODEL_CUBE + ";",
            VEC3F, VEC3F, INTEGER, INTEGER, INTEGER
        };

        LabelNode lRetEarly = new LabelNode();
        LabelNode lTryStart = new LabelNode();
        LabelNode lMainLoop = new LabelNode();
        LabelNode lPopLoop = new LabelNode();
        LabelNode lAfterPop = new LabelNode();
        LabelNode lCull = new LabelNode();
        LabelNode lNextNode = new LabelNode();
        LabelNode lCubeLoop = new LabelNode();
        LabelNode lPolyLoop = new LabelNode();
        LabelNode lVertLoop = new LabelNode();
        LabelNode lVertEnd = new LabelNode();
        LabelNode lPolyEnd = new LabelNode();
        LabelNode lMainEnd = new LabelNode();
        LabelNode lFinalPop = new LabelNode();
        LabelNode lFinalDone = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lCatchPop = new LabelNode();
        LabelNode lCatchDone = new LabelNode();

        mn.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, null));

        // Null + root.visible guard
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new JumpInsnNode(IFNULL, lRetEarly));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new JumpInsnNode(IFNULL, lRetEarly));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new JumpInsnNode(IFNULL, lRetEarly));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, MODEL_PART, "visible", "Z"));
        il.add(new JumpInsnNode(IFEQ, lRetEarly));

        // Object[] flat = oalgo$getOrBuildFlatTree(root);
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKESTATIC, HELPER, "oalgo$getOrBuildFlatTree", "(L" + MODEL_PART + ";)[Ljava/lang/Object;", false));
        il.add(new InsnNode(DUP));
        il.add(new InsnNode(ICONST_0));
        il.add(new InsnNode(AALOAD));
        il.add(new TypeInsnNode(CHECKCAST, "[L" + MODEL_PART + ";"));
        il.add(new VarInsnNode(ASTORE, 6));

        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new InsnNode(ARRAYLENGTH));
        il.add(new VarInsnNode(ISTORE, 12));
        il.add(new VarInsnNode(ILOAD, 12));
        il.add(new JumpInsnNode(IFNE, lTryStart));
        il.add(new InsnNode(POP));

        il.add(lRetEarly);
        il.add(fullFrame(MODEL_PART, POSE_STACK, VERTEX_CONSUMER, INTEGER, INTEGER, INTEGER));
        il.add(new InsnNode(RETURN));

        // Unpack remaining arrays before tryStart? No, pop flat right here before tryStart:
        LabelNode lUnpack = lTryStart;
        // Wait: lTryStart has `flat` on stack! Better: separate lUnpack and lTryStart so lTryStart has empty stack!
        LabelNode lActualTryStart = new LabelNode();
        mn.tryCatchBlocks.clear();
        mn.tryCatchBlocks.add(new TryCatchBlockNode(lActualTryStart, lTryEnd, lCatch, null));

        il.add(lUnpack);
        il.add(fullFrame(
                new Object[] { MODEL_PART, POSE_STACK, VERTEX_CONSUMER, INTEGER, INTEGER, INTEGER,
                        "[L" + MODEL_PART + ";", TOP, TOP, TOP, TOP, TOP, INTEGER },
                new Object[] { "[Ljava/lang/Object;" }));
        il.add(new InsnNode(DUP));
        il.add(new InsnNode(ICONST_1));
        il.add(new InsnNode(AALOAD));
        il.add(new TypeInsnNode(CHECKCAST, "[I"));
        il.add(new VarInsnNode(ASTORE, 7));

        il.add(new InsnNode(DUP));
        il.add(new InsnNode(ICONST_2));
        il.add(new InsnNode(AALOAD));
        il.add(new TypeInsnNode(CHECKCAST, "[I"));
        il.add(new VarInsnNode(ASTORE, 8));

        il.add(new InsnNode(ICONST_3));
        il.add(new InsnNode(AALOAD));
        il.add(new TypeInsnNode(CHECKCAST, "[[L" + MODEL_CUBE + ";"));
        il.add(new VarInsnNode(ASTORE, 9));

        // Fetch thread-local scratch vectors ONCE per renderModelPartSodiumSafe call
        il.add(new FieldInsnNode(GETSTATIC, HELPER, "SCRATCH_NORMAL", "Ljava/lang/ThreadLocal;"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/ThreadLocal", "get", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(CHECKCAST, VEC3F));
        il.add(new VarInsnNode(ASTORE, 10));

        il.add(new FieldInsnNode(GETSTATIC, HELPER, "SCRATCH_POS", "Ljava/lang/ThreadLocal;"));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/ThreadLocal", "get", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(CHECKCAST, VEC3F));
        il.add(new VarInsnNode(ASTORE, 11));

        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 13)); // stackDepth = 0
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 14)); // i = 0

        il.add(lActualTryStart);
        il.add(lMainLoop);
        il.add(fullFrame(baseLocals));
        il.add(new VarInsnNode(ILOAD, 14));
        il.add(new VarInsnNode(ILOAD, 12));
        il.add(new JumpInsnNode(IF_ICMPGE, lMainEnd));

        // int d = depths[i]; (local 15)
        il.add(new VarInsnNode(ALOAD, 7));
        il.add(new VarInsnNode(ILOAD, 14));
        il.add(new InsnNode(IALOAD));
        il.add(new VarInsnNode(ISTORE, 15));

        // while (stackDepth > d) { poseStack.popPose(); stackDepth--; }
        il.add(lPopLoop);
        il.add(fullFrame(append(baseLocals, INTEGER)));
        il.add(new VarInsnNode(ILOAD, 13));
        il.add(new VarInsnNode(ILOAD, 15));
        il.add(new JumpInsnNode(IF_ICMPLE, lAfterPop));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, POSE_STACK, "popPose", "()V", false));
        il.add(new IincInsnNode(13, -1));
        il.add(new JumpInsnNode(GOTO, lPopLoop));

        il.add(lAfterPop);
        il.add(fullFrame(append(baseLocals, INTEGER)));
        // ModelPart part = parts[i]; (local 16)
        il.add(new VarInsnNode(ALOAD, 6));
        il.add(new VarInsnNode(ILOAD, 14));
        il.add(new InsnNode(AALOAD));
        il.add(new VarInsnNode(ASTORE, 16));

        // Visibility & non-degenerate scale check
        il.add(new VarInsnNode(ALOAD, 16));
        il.add(new FieldInsnNode(GETFIELD, MODEL_PART, "visible", "Z"));
        il.add(new JumpInsnNode(IFEQ, lCull));

        il.add(new VarInsnNode(ALOAD, 16));
        il.add(new FieldInsnNode(GETFIELD, MODEL_PART, "xScale", "F"));
        il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Math", "abs", "(F)F", false));
        il.add(new LdcInsnNode(1.0e-6f));
        il.add(new InsnNode(FCMPG));
        il.add(new JumpInsnNode(IFLT, lCull));

        il.add(new VarInsnNode(ALOAD, 16));
        il.add(new FieldInsnNode(GETFIELD, MODEL_PART, "yScale", "F"));
        il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Math", "abs", "(F)F", false));
        il.add(new LdcInsnNode(1.0e-6f));
        il.add(new InsnNode(FCMPG));
        il.add(new JumpInsnNode(IFLT, lCull));

        il.add(new VarInsnNode(ALOAD, 16));
        il.add(new FieldInsnNode(GETFIELD, MODEL_PART, "zScale", "F"));
        il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Math", "abs", "(F)F", false));
        il.add(new LdcInsnNode(1.0e-6f));
        il.add(new InsnNode(FCMPG));
        il.add(new JumpInsnNode(IFGE, lCull.getNext() != null ? lCull : lCull)); // replaced below
        // Replace dummy jump properly:
        il.remove(il.getLast());
        LabelNode lVisible = new LabelNode();
        il.add(new JumpInsnNode(IFGE, lVisible));

        il.add(lCull);
        il.add(fullFrame(append(baseLocals, INTEGER, MODEL_PART)));
        il.add(new VarInsnNode(ALOAD, 8));
        il.add(new VarInsnNode(ILOAD, 14));
        il.add(new InsnNode(IALOAD));
        il.add(new VarInsnNode(ISTORE, 14));
        il.add(new JumpInsnNode(GOTO, lMainLoop));

        il.add(lVisible);
        il.add(fullFrame(append(baseLocals, INTEGER, MODEL_PART)));
        // poseStack.pushPose(); stackDepth++; part.translateAndRotate(poseStack);
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, POSE_STACK, "pushPose", "()V", false));
        il.add(new IincInsnNode(13, 1));
        il.add(new VarInsnNode(ALOAD, 16));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, MODEL_PART, "translateAndRotate", "(L" + POSE_STACK + ";)V", false));

        // if (!part.skipDraw) { Cube[] partCubes = cubes[i]; if (partCubes != null) ... }
        il.add(new VarInsnNode(ALOAD, 16));
        il.add(new FieldInsnNode(GETFIELD, MODEL_PART, "skipDraw", "Z"));
        il.add(new JumpInsnNode(IFNE, lNextNode));

        il.add(new VarInsnNode(ALOAD, 9));
        il.add(new VarInsnNode(ILOAD, 14));
        il.add(new InsnNode(AALOAD));
        il.add(new VarInsnNode(ASTORE, 17)); // Cube[] partCubes
        il.add(new VarInsnNode(ALOAD, 17));
        il.add(new JumpInsnNode(IFNULL, lNextNode));

        // PoseStack.Pose pose = poseStack.last(); (18)
        // Matrix4f mat = pose.pose(); (19)
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, POSE_STACK, "last", "()L" + POSE + ";", false));
        il.add(new VarInsnNode(ASTORE, 18));
        il.add(new VarInsnNode(ALOAD, 18));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, POSE, "pose", "()L" + MAT4F + ";", false));
        il.add(new VarInsnNode(ASTORE, 19));

        // int cn = partCubes.length (20), int ci = 0 (21)
        il.add(new VarInsnNode(ALOAD, 17));
        il.add(new InsnNode(ARRAYLENGTH));
        il.add(new VarInsnNode(ISTORE, 20));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 21));

        Object[] cubeLocals = append(baseLocals, INTEGER, MODEL_PART, "[L" + MODEL_CUBE + ";", POSE, MAT4F, INTEGER, INTEGER);
        il.add(lCubeLoop);
        il.add(fullFrame(cubeLocals));
        il.add(new VarInsnNode(ILOAD, 21));
        il.add(new VarInsnNode(ILOAD, 20));
        il.add(new JumpInsnNode(IF_ICMPGE, lNextNode));

        // Polygon[] polys = partCubes[ci].polygons; (22), pn (23), pi (24)
        il.add(new VarInsnNode(ALOAD, 17));
        il.add(new VarInsnNode(ILOAD, 21));
        il.add(new InsnNode(AALOAD));
        il.add(new FieldInsnNode(GETFIELD, MODEL_CUBE, "polygons", "[L" + MODEL_POLY + ";"));
        il.add(new VarInsnNode(ASTORE, 22));
        il.add(new VarInsnNode(ALOAD, 22));
        il.add(new InsnNode(ARRAYLENGTH));
        il.add(new VarInsnNode(ISTORE, 23));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 24));

        Object[] polyLocals = append(cubeLocals, "[L" + MODEL_POLY + ";", INTEGER, INTEGER);
        il.add(lPolyLoop);
        il.add(fullFrame(polyLocals));
        il.add(new VarInsnNode(ILOAD, 24));
        il.add(new VarInsnNode(ILOAD, 23));
        il.add(new JumpInsnNode(IF_ICMPGE, lPolyEnd));

        // Polygon poly = polys[pi]; (25)
        il.add(new VarInsnNode(ALOAD, 22));
        il.add(new VarInsnNode(ILOAD, 24));
        il.add(new InsnNode(AALOAD));
        il.add(new VarInsnNode(ASTORE, 25));

        // Vector3f norm = pose.transformNormal(poly.normal(), scratchNormal);
        il.add(new VarInsnNode(ALOAD, 18));
        il.add(new VarInsnNode(ALOAD, 25));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, MODEL_POLY, "normal", "()L" + VEC3FC + ";", false));
        il.add(new VarInsnNode(ALOAD, 10));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, POSE, "transformNormal", "(L" + VEC3FC + ";L" + VEC3F + ";)L" + VEC3F + ";", false));
        il.add(new VarInsnNode(ASTORE, 26));
        il.add(new VarInsnNode(ALOAD, 26));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, VEC3F, "x", "()F", false));
        il.add(new VarInsnNode(FSTORE, 27));
        il.add(new VarInsnNode(ALOAD, 26));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, VEC3F, "y", "()F", false));
        il.add(new VarInsnNode(FSTORE, 28));
        il.add(new VarInsnNode(ALOAD, 26));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, VEC3F, "z", "()F", false));
        il.add(new VarInsnNode(FSTORE, 29));

        // Vertex[] verts = poly.vertices(); (30), vn (31), vi (32)
        il.add(new VarInsnNode(ALOAD, 25));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, MODEL_POLY, "vertices", "()[L" + MODEL_VERT + ";", false));
        il.add(new VarInsnNode(ASTORE, 30));
        il.add(new VarInsnNode(ALOAD, 30));
        il.add(new InsnNode(ARRAYLENGTH));
        il.add(new VarInsnNode(ISTORE, 31));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ISTORE, 32));

        Object[] vertLocals = append(polyLocals, MODEL_POLY, VEC3F, FLOAT, FLOAT, FLOAT, "[L" + MODEL_VERT + ";", INTEGER, INTEGER);
        il.add(lVertLoop);
        il.add(fullFrame(vertLocals));
        il.add(new VarInsnNode(ILOAD, 32));
        il.add(new VarInsnNode(ILOAD, 31));
        il.add(new JumpInsnNode(IF_ICMPGE, lVertEnd));

        // Vertex v = verts[vi]; (33)
        il.add(new VarInsnNode(ALOAD, 30));
        il.add(new VarInsnNode(ILOAD, 32));
        il.add(new InsnNode(AALOAD));
        il.add(new VarInsnNode(ASTORE, 33));

        // mat.transformPosition(v.worldX(), v.worldY(), v.worldZ(), scratchPos);
        il.add(new VarInsnNode(ALOAD, 19));
        il.add(new VarInsnNode(ALOAD, 33));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, MODEL_VERT, "worldX", "()F", false));
        il.add(new VarInsnNode(ALOAD, 33));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, MODEL_VERT, "worldY", "()F", false));
        il.add(new VarInsnNode(ALOAD, 33));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, MODEL_VERT, "worldZ", "()F", false));
        il.add(new VarInsnNode(ALOAD, 11));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, MAT4F, "transformPosition", "(FFFL" + VEC3F + ";)L" + VEC3F + ";", false));
        il.add(new InsnNode(POP));

        // consumer.addVertex(scratchPos.x(), scratchPos.y(), scratchPos.z(), color, v.u(), v.v(), overlay, light, nx, ny, nz);
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new VarInsnNode(ALOAD, 11));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, VEC3F, "x", "()F", false));
        il.add(new VarInsnNode(ALOAD, 11));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, VEC3F, "y", "()F", false));
        il.add(new VarInsnNode(ALOAD, 11));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, VEC3F, "z", "()F", false));
        il.add(new VarInsnNode(ILOAD, 5)); // color
        il.add(new VarInsnNode(ALOAD, 33));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, MODEL_VERT, "u", "()F", false));
        il.add(new VarInsnNode(ALOAD, 33));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, MODEL_VERT, "v", "()F", false));
        il.add(new VarInsnNode(ILOAD, 4)); // overlay
        il.add(new VarInsnNode(ILOAD, 3)); // light
        il.add(new VarInsnNode(FLOAD, 27));
        il.add(new VarInsnNode(FLOAD, 28));
        il.add(new VarInsnNode(FLOAD, 29));
        il.add(new MethodInsnNode(INVOKEINTERFACE, VERTEX_CONSUMER, "addVertex", "(FFFIFFIIFFF)V", true));

        il.add(new IincInsnNode(32, 1));
        il.add(new JumpInsnNode(GOTO, lVertLoop));

        il.add(lVertEnd);
        il.add(fullFrame(polyLocals));
        il.add(new IincInsnNode(24, 1));
        il.add(new JumpInsnNode(GOTO, lPolyLoop));

        il.add(lPolyEnd);
        il.add(fullFrame(cubeLocals));
        il.add(new IincInsnNode(21, 1));
        il.add(new JumpInsnNode(GOTO, lCubeLoop));

        il.add(lNextNode);
        il.add(fullFrame(append(baseLocals, INTEGER, MODEL_PART)));
        il.add(new IincInsnNode(14, 1));
        il.add(new JumpInsnNode(GOTO, lMainLoop));

        il.add(lMainEnd);
        il.add(lFinalPop);
        il.add(fullFrame(baseLocals));
        il.add(new VarInsnNode(ILOAD, 13));
        il.add(new JumpInsnNode(IFLE, lFinalDone));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, POSE_STACK, "popPose", "()V", false));
        il.add(new IincInsnNode(13, -1));
        il.add(new JumpInsnNode(GOTO, lFinalPop));

        il.add(lFinalDone);
        il.add(fullFrame(baseLocals));
        il.add(new InsnNode(RETURN));
        il.add(lTryEnd);

        // Exception cleanup: pop remaining poses and rethrow
        il.add(lCatch);
        il.add(fullFrame(baseLocals, new Object[] { "java/lang/Throwable" }));
        il.add(new VarInsnNode(ASTORE, 15));
        il.add(lCatchPop);
        il.add(fullFrame(append(baseLocals, "java/lang/Throwable")));
        il.add(new VarInsnNode(ILOAD, 13));
        il.add(new JumpInsnNode(IFLE, lCatchDone));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, POSE_STACK, "popPose", "()V", false));
        il.add(new IincInsnNode(13, -1));
        il.add(new JumpInsnNode(GOTO, lCatchPop));

        il.add(lCatchDone);
        il.add(fullFrame(append(baseLocals, "java/lang/Throwable")));
        il.add(new VarInsnNode(ALOAD, 15));
        il.add(new InsnNode(ATHROW));
    }

    private static Object[] append(Object[] base, Object... extra) {
        Object[] out = new Object[base.length + extra.length];
        System.arraycopy(base, 0, out, 0, base.length);
        System.arraycopy(extra, 0, out, base.length, extra.length);
        return out;
    }

    private static void ensureClinitCaches(ClassNode cn) {
        MethodNode cl = findMethod(cn, "<clinit>", "()V");
        if (cl == null) {
            throw new IllegalStateException("Missing <clinit> in MultiblockCoreModelHelper");
        }
        InsnList init = new InsnList();
        init.add(new TypeInsnNode(NEW, "java/util/WeakHashMap"));
        init.add(new InsnNode(DUP));
        init.add(new MethodInsnNode(INVOKESPECIAL, "java/util/WeakHashMap", "<init>", "()V", false));
        init.add(new FieldInsnNode(PUTSTATIC, HELPER, "oalgo$flatTreeCache", "Ljava/util/Map;"));

        init.add(new TypeInsnNode(NEW, "java/util/WeakHashMap"));
        init.add(new InsnNode(DUP));
        init.add(new MethodInsnNode(INVOKESPECIAL, "java/util/WeakHashMap", "<init>", "()V", false));
        init.add(new FieldInsnNode(PUTSTATIC, HELPER, "oalgo$allPartsCache", "Ljava/util/Map;"));
        cl.instructions.insert(init);
    }

    private static void verifyBytes(byte[] out) throws Exception {
        ClassReader vcr = new ClassReader(out);
        ClassNode vcn = new ClassNode();
        vcr.accept(vcn, 0);
        int major = vcn.version & 0xFFFF;
        if (major > 69) {
            throw new IllegalStateException("Class major version > 69: " + major);
        }
        Set<String> fieldKeys = new HashSet<>();
        for (FieldNode fn : vcn.fields) {
            if (!fieldKeys.add(fn.name + ":" + fn.desc)) {
                throw new IllegalStateException("Duplicate field: " + fn.name + " " + fn.desc);
            }
        }
        Set<String> methodKeys = new HashSet<>();
        for (MethodNode mn : vcn.methods) {
            if (!methodKeys.add(mn.name + mn.desc)) {
                throw new IllegalStateException("Duplicate method: " + mn.name + mn.desc);
            }
        }
        new ClassReader(out).accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
        for (MethodNode mn : vcn.methods) {
            if ((mn.access & (ACC_ABSTRACT | ACC_NATIVE)) != 0 || mn.instructions.size() == 0) continue;
            try {
                new Analyzer<>(new BasicVerifier()).analyze(vcn.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + vcn.name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inPath = Path.of(args[1]);
        Path outPath = Path.of(args[2]);

        byte[] raw = Files.readAllBytes(inPath);
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        if (hasField(cn, MARKER)) {
            System.out.println("STATUS=OK");
            return;
        }
        if ("--check".equals(mode)) {
            System.out.println("STATUS=PENDING");
            return;
        }

        // 1. Add fields
        cn.fields.add(new FieldNode(ACC_PSV, "oalgo$irisState", "I", null, null));
        cn.fields.add(new FieldNode(ACC_PS, "oalgo$irisShadowMh", "L" + MH + ";", null, null));
        cn.fields.add(new FieldNode(ACC_PSF, "oalgo$flatTreeCache", "Ljava/util/Map;", null, null));
        cn.fields.add(new FieldNode(ACC_PSF, "oalgo$allPartsCache", "Ljava/util/Map;", null, null));
        cn.fields.add(new FieldNode(ACC_PSF, MARKER, "Z", null, Integer.valueOf(1)));

        // 2. Init caches in <clinit>
        ensureClinitCaches(cn);

        // 3. Add helper methods
        cn.methods.add(buildIsIrisShadowPass());
        cn.methods.add(buildInitIrisShadowPass());
        cn.methods.add(buildGetAllPartsCached());
        cn.methods.add(buildCollectCube());
        cn.methods.add(buildFlattenDfs());
        cn.methods.add(buildGetOrBuildFlatTree());

        // 4. Prepend Iris shadow pass skip to dual-pass + glass overlay methods & lambdas
        String[][] shadowTargets = new String[][] {
            { "submitDualPassModel", "(L" + POSE_STACK + ";L" + SUBMIT_COLLECTOR + ";L" + MODEL_PART + ";L" + IDENTIFIER + ";L" + IDENTIFIER + ";IIIDFZZ)V" },
            { "submitDualPassModel", "(L" + POSE_STACK + ";L" + SUBMIT_COLLECTOR + ";L" + MODEL_PART + ";Ljava/util/function/Supplier;Ljava/util/function/Consumer;L" + IDENTIFIER + ";L" + IDENTIFIER + ";IIIDFZZ)V" },
            { "lambda$submitDualPassModel$0", "(L" + MODEL_PART + ";L" + POSE_SNAP + ";IIIL" + POSE + ";L" + VERTEX_CONSUMER + ";)V" },
            { "lambda$submitDualPassModel$1", "(L" + MODEL_PART + ";L" + POSE_SNAP + ";IL" + POSE + ";L" + VERTEX_CONSUMER + ";)V" },
            { "lambda$submitDualPassModel$2", "(L" + MODEL_PART + ";Ljava/util/function/Supplier;Ljava/util/function/Consumer;[FIIIL" + POSE + ";L" + VERTEX_CONSUMER + ";)V" },
            { "lambda$submitDualPassModel$3", "(L" + MODEL_PART + ";Ljava/util/function/Supplier;Ljava/util/function/Consumer;[FIL" + POSE + ";L" + VERTEX_CONSUMER + ";)V" },
            { "submitGlassOverlay", "(L" + POSE_STACK + ";L" + SUBMIT_COLLECTOR + ";L" + MODEL_PART + ";L" + IDENTIFIER + ";IIIZ)V" },
            { "submitGlassOverlayWithPose", "(L" + POSE_STACK + ";L" + SUBMIT_COLLECTOR + ";L" + MODEL_PART + ";Ljava/util/function/Supplier;Ljava/util/function/Consumer;L" + IDENTIFIER + ";IIIZ)V" },
        };
        for (String[] t : shadowTargets) {
            MethodNode m = findMethod(cn, t[0], t[1]);
            if (m == null) {
                throw new IllegalStateException("Missing target method: " + t[0] + t[1]);
            }
            prependShadowSkip(m);
        }

        // 5. Cache getAllParts() in capturePose(ModelPart)
        patchCapturePose(cn);

        // 6. Replace renderModelPartSodiumSafe with flattened iterative DFS loop
        patchRenderModelPartSodiumSafe(cn);

        // HARD INVARIANT: COMPUTE_MAXS ONLY (never COMPUTE_FRAMES)
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyBytes(out);
        Files.write(outPath, out);
        System.out.println("STATUS=PATCHED");
    }
}
"""


def rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
        ) as zout:
            for zi in zin.infolist():
                if is_signature_entry(zi.filename):
                    continue
                data = replacements.get(zi.filename)
                if data is None:
                    data = zin.read(zi.filename)
                out_zi = zipfile.ZipInfo(zi.filename, date_time=zi.date_time)
                out_zi.external_attr = zi.external_attr
                out_zi.create_system = zi.create_system
                out_zi.comment = zi.comment
                if (
                    zi.is_dir()
                    or zi.compress_type == zipfile.ZIP_STORED
                    or zi.filename.startswith("META-INF/jarjar/")
                    or zi.filename.startswith("META-INF/jars/")
                ):
                    out_zi.compress_type = zipfile.ZIP_STORED
                else:
                    out_zi.compress_type = zipfile.ZIP_DEFLATED
                write_zip_entry(zout, out_zi, data)
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def run_transform(mode: str, jar_path: Path, asm_cp: str) -> tuple[bool, dict[str, bytes]]:
    javac, java = find_java_tools()
    replacements: dict[str, bytes] = {}
    with tempfile.TemporaryDirectory(prefix="oalgo_xeno_mb_opt_") as td:
        tmp = Path(td)
        src = tmp / "PatchXenoFluxMultiblockRenderOpt.java"
        src.write_text(JAVA_PATCHER, encoding="utf-8")
        comp = subprocess.run([javac, "-cp", asm_cp, "-d", str(tmp), str(src)], capture_output=True, text=True)
        if comp.returncode != 0:
            raise RuntimeError(f"javac failed:\n{comp.stdout}\n{comp.stderr}")

        with zipfile.ZipFile(jar_path, "r") as zf:
            if TARGET_ENTRY not in zf.namelist():
                raise FileNotFoundError(f"Missing {TARGET_ENTRY} in {jar_path.name}")
            in_cls = tmp / "in.class"
            out_cls = tmp / "out.class"
            in_cls.write_bytes(zf.read(TARGET_ENTRY))

        run = subprocess.run(
            [java, "-cp", f"{tmp}{os.pathsep}{asm_cp}", "PatchXenoFluxMultiblockRenderOpt", mode, str(in_cls), str(out_cls)],
            capture_output=True,
            text=True,
        )
        if run.returncode != 0:
            raise RuntimeError(f"java transformer failed:\n{run.stdout}\n{run.stderr}")

        status = ""
        for line in run.stdout.splitlines():
            if line.startswith("STATUS="):
                status = line.split("=", 1)[1].strip()
        if status == "OK":
            return True, {}
        if status == "PENDING":
            return False, {}
        if status == "PATCHED":
            replacements[TARGET_ENTRY] = out_cls.read_bytes()
            return False, replacements
        raise RuntimeError(f"Unexpected transformer status '{status}':\n{run.stdout}")


def run_self_test(jar_path: Path, asm_cp: str) -> int:
    with tempfile.TemporaryDirectory(prefix="oalgo_xeno_mb_selftest_") as td:
        tdir = Path(td)
        copy_a = tdir / ("a_" + jar_path.name)
        copy_b = tdir / ("b_" + jar_path.name)
        shutil.copy2(jar_path, copy_a)
        shutil.copy2(jar_path, copy_b)

        # 1. Check baseline (if already patched on input, still verify idempotency)
        already, _ = run_transform("--check", copy_a, asm_cp)

        # 2. Apply to copy A
        _, rep_a = run_transform("--apply", copy_a, asm_cp)
        if not already:
            if not rep_a:
                print("SELF-TEST FAIL: expected patch output on unpatched baseline", file=sys.stderr)
                return 2
            rewrite_jar(copy_a, rep_a)

        # 3. Check copy A -> must be OK
        ok_a, _ = run_transform("--check", copy_a, asm_cp)
        if not ok_a:
            print("SELF-TEST FAIL: --check returned PENDING after --apply", file=sys.stderr)
            return 2
        sha_a1 = sha256_file(copy_a)

        # 4. Idempotency: second --apply must be a no-op
        ok_a2, rep_a2 = run_transform("--apply", copy_a, asm_cp)
        if not ok_a2 or rep_a2:
            print("SELF-TEST FAIL: second --apply was not a no-op", file=sys.stderr)
            return 2
        sha_a2 = sha256_file(copy_a)
        if sha_a1 != sha_a2:
            print(f"SELF-TEST FAIL: idempotency SHA mismatch {sha_a1} != {sha_a2}", file=sys.stderr)
            return 2

        # 5. Determinism: apply to fresh copy B must yield identical SHA-256
        _, rep_b = run_transform("--apply", copy_b, asm_cp)
        if rep_b:
            rewrite_jar(copy_b, rep_b)
        sha_b = sha256_file(copy_b)
        if sha_a1 != sha_b:
            print(f"SELF-TEST FAIL: non-deterministic output {sha_a1} != {sha_b}", file=sys.stderr)
            return 2

        # 6. Verify ZIP hygiene
        with zipfile.ZipFile(copy_a, "r") as zf:
            names = zf.namelist()
            if len(names) != len(set(names)):
                print("SELF-TEST FAIL: duplicate ZIP entries", file=sys.stderr)
                return 2
            if zf.testzip() is not None:
                print("SELF-TEST FAIL: corrupt ZIP entry", file=sys.stderr)
                return 2
            for zi in zf.infolist():
                if is_signature_entry(zi.filename):
                    print(f"SELF-TEST FAIL: signature entry remained: {zi.filename}", file=sys.stderr)
                    return 2
                if (zi.filename.startswith("META-INF/jarjar/") or zi.filename.startswith("META-INF/jars/")) and zi.filename.endswith(".jar"):
                    if zi.compress_type != zipfile.ZIP_STORED:
                        print(f"SELF-TEST FAIL: JiJ not ZIP_STORED: {zi.filename}", file=sys.stderr)
                        return 2

        print(f"SELF-TEST PASS: deterministic & idempotent sha256={sha_a1}")
        return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", metavar="JAR", help="Check whether patch is applied (0=OK, 1=PENDING)")
    group.add_argument("--apply", metavar="JAR", help="Apply patch idempotently")
    group.add_argument("--self-test", metavar="JAR", help="Run determinism, idempotency, and verifier self-test on copies")
    parser.add_argument("--asm-dir", default=None, help="Optional OW2 ASM 9.x directory")
    args = parser.parse_args()

    jar_path = Path(args.check or args.apply or args.self_test)
    if not jar_path.is_file():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 2

    try:
        asm_cp = find_asm_classpath(args.asm_dir)
        if args.self_test:
            return run_self_test(jar_path, asm_cp)
        mode = "--check" if args.check else "--apply"
        already_ok, replacements = run_transform(mode, jar_path, asm_cp)
        if args.check:
            print("CHECK=OK" if already_ok else "CHECK=PENDING")
            return 0 if already_ok else 1
        if replacements:
            rewrite_jar(jar_path, replacements)
            print(f"APPLIED {len(replacements)} class(es) to {jar_path.name}")
        else:
            print(f"ALREADY_APPLIED {jar_path.name}")
        return 0
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
