#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Create-Suite-26.4.jar
Catnip TemplateMesh / Iris extended vertex format stride mismatch.

Fixes create:rope_pulley (and all Create/Catnip BER models built via
SuperBufferFactory / BakedModelBufferer / ShadedBlockSbbBuilder while Iris
shaders are active) rendering invisible under Bliss Vulkan shaders and
exploding into pitch-black spikes toward camera origin (0, 0, 0) once shaders
are toggled off:

Root cause:
  1. MeshEmitter.prepareForGeometry(boolean) and ShadedBlockSbbBuilder.begin()
     construct offscreen CPU-only BufferBuilder instances with
     DefaultVertexFormat.BLOCK (28 bytes/vertex) during LevelRenderer
     rendering (ImmediateState.isRenderingLevel == true).
  2. When an Iris shaderpack (e.g. Bliss) is active and
     ImmediateState.skipExtension is false, Iris's MixinBufferBuilder
     silently substitutes IrisVertexFormats.TERRAIN (52 bytes/vertex:
     Position@0, Color@12, UV0@16, UV2@24, plus 24B Normal/mc_Entity/
     mc_midTexCoord/at_tangent/at_midBlock).
  3. MutableTemplateMesh.copyFrom(int, MeshData) hardcodes stride =
     DefaultVertexFormat.BLOCK.getVertexSize() (28) instead of the actual
     MeshData stride (52), decoding extended Iris attributes (including
     mc_Entity=-1 -> 0xFFFFFFFF NaN and tiny normal/tangent bytes -> ~0.0f)
     as vertex positions and colors, then caching the corrupted TemplateMesh
     permanently inside SuperByteBufferCache across shader toggles.

Fix (ClassWriter.COMPUTE_MAXS + explicit FrameNodes, ZERO COMPUTE_FRAMES):
1. net/createmod/catnip/api/client/render/MutableTemplateMesh:
   - Adds reflection-cached, zero-hard-dependency helper
     oalgo$newBlockBufferBuilder(ByteBufferBuilder) that temporarily sets
     net.irisshaders.iris.vertices.ImmediateState.skipExtension to TRUE
     (restoring the previous ThreadLocal value in finally) while creating a
     DefaultVertexFormat.BLOCK BufferBuilder for CPU-side TemplateMesh baking.
   - Adds oalgo$resolveStride(int vertexCount, ByteBuffer vertexBuffer) and
     wires copyFrom(int, MeshData) through it so even externally constructed
     Iris-extended MeshData buffers are decoded at their true byte stride
     (vertexBuffer.remaining() / vertexCount when >= BLOCK.getVertexSize()).
2. net/createmod/catnip/impl/client/render/model/MeshEmitter:
   - Routes both BufferBuilder constructions in prepareForGeometry(boolean)
     through MutableTemplateMesh.oalgo$newBlockBufferBuilder(byteBufferBuilder).
3. net/createmod/catnip/api/client/render/ShadedBlockSbbBuilder:
   - Routes BufferBuilder construction in begin() through
     MutableTemplateMesh.oalgo$newBlockBufferBuilder(BYTE_BUFFER_BUILDER).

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

TARGET_CLASSES = (
    "net/createmod/catnip/api/client/render/MutableTemplateMesh.class",
    "net/createmod/catnip/impl/client/render/model/MeshEmitter.class",
    "net/createmod/catnip/api/client/render/ShadedBlockSbbBuilder.class",
)

JAVA_PATCHER_SRC = r'''
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import java.nio.file.*;
import java.util.*;

public final class V21CreateRopePulleyPatcher {
    static final int RC_OK = 0;
    static final int RC_NEEDS_PATCH = 1;
    static final int RC_PRECOND_FAIL = 2;

    static final String MTM_REL = "net/createmod/catnip/api/client/render/MutableTemplateMesh.class";
    static final String MTM_OWNER = "net/createmod/catnip/api/client/render/MutableTemplateMesh";
    static final String ME_REL = "net/createmod/catnip/impl/client/render/model/MeshEmitter.class";
    static final String ME_OWNER = "net/createmod/catnip/impl/client/render/model/MeshEmitter";
    static final String SBB_REL = "net/createmod/catnip/api/client/render/ShadedBlockSbbBuilder.class";
    static final String SBB_OWNER = "net/createmod/catnip/api/client/render/ShadedBlockSbbBuilder";

    static final String BB_OWNER = "com/mojang/blaze3d/vertex/BufferBuilder";
    static final String BBB_OWNER = "com/mojang/blaze3d/vertex/ByteBufferBuilder";
    static final String TOPO_OWNER = "com/mojang/renderpearl/api/pipeline/PrimitiveTopology";
    static final String DVF_OWNER = "com/mojang/blaze3d/vertex/DefaultVertexFormat";
    static final String VF_OWNER = "com/mojang/blaze3d/vertex/VertexFormat";
    static final String MESHDATA_OWNER = "com/mojang/blaze3d/vertex/MeshData";
    static final String DRAWSTATE_OWNER = "com/mojang/blaze3d/vertex/MeshData$DrawState";
    static final String BB_INIT_DESC = "(L" + BBB_OWNER + ";L" + TOPO_OWNER + ";L" + VF_OWNER + ";)V";

    static final String FIELD_IRIS_RESOLVED = "oalgo$irisResolved";
    static final String FIELD_IRIS_SKIP_TL = "oalgo$irisSkipExtension";
    static final String METHOD_GET_TL = "oalgo$getIrisSkipExtension";
    static final String METHOD_NEW_BB = "oalgo$newBlockBufferBuilder";
    static final String METHOD_NEW_BB_DESC = "(L" + BBB_OWNER + ";)L" + BB_OWNER + ";";
    static final String METHOD_RESOLVE_STRIDE = "oalgo$resolveStride";
    static final String METHOD_RESOLVE_STRIDE_DESC = "(ILjava/nio/ByteBuffer;)I";

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            System.err.println("Usage: V21CreateRopePulleyPatcher <check|apply> <inDir> <outDir>");
            System.exit(RC_PRECOND_FAIL);
        }
        String mode = args[0];
        boolean checkOnly = "check".equals(mode);
        if (!checkOnly && !"apply".equals(mode)) {
            System.err.println("PRECOND_FAIL: invalid mode " + mode);
            System.exit(RC_PRECOND_FAIL);
        }
        Path inDir = Paths.get(args[1]);
        Path outDir = Paths.get(args[2]);

        int sMtm = processMutableTemplateMesh(inDir, outDir, checkOnly);
        if (sMtm == RC_PRECOND_FAIL) System.exit(RC_PRECOND_FAIL);

        int sMe = processMeshEmitter(inDir, outDir, checkOnly);
        if (sMe == RC_PRECOND_FAIL) System.exit(RC_PRECOND_FAIL);

        int sSbb = processShadedBlockSbbBuilder(inDir, outDir, checkOnly);
        if (sSbb == RC_PRECOND_FAIL) System.exit(RC_PRECOND_FAIL);

        if (checkOnly) {
            if (sMtm == RC_OK && sMe == RC_OK && sSbb == RC_OK) {
                System.out.println("CHECK_OK: all 3 Catnip classes already patched");
                System.exit(RC_OK);
            }
            System.out.println("CHECK_NEEDS_PATCH: mtm=" + sMtm + " me=" + sMe + " sbb=" + sSbb);
            System.exit(RC_NEEDS_PATCH);
        }
        System.exit(RC_OK);
    }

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

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n == null ? null : n.getNext();
        while (cur != null && (cur instanceof LineNumberNode || cur instanceof LabelNode || cur instanceof FrameNode)) {
            cur = cur.getNext();
        }
        return cur;
    }

    static boolean isGetStatic(AbstractInsnNode n, String owner, String name, String desc) {
        if (!(n instanceof FieldInsnNode fi)) return false;
        return fi.getOpcode() == Opcodes.GETSTATIC && owner.equals(fi.owner) && name.equals(fi.name) && desc.equals(fi.desc);
    }

    static boolean isGetField(AbstractInsnNode n, String owner, String name, String desc) {
        if (!(n instanceof FieldInsnNode fi)) return false;
        return fi.getOpcode() == Opcodes.GETFIELD && owner.equals(fi.owner) && name.equals(fi.name) && desc.equals(fi.desc);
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

    static int processMutableTemplateMesh(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        byte[] orig = Files.readAllBytes(inDir.resolve(MTM_REL));
        ClassReader cr = new ClassReader(orig);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        MethodNode copyFrom = findMethod(cn, "copyFrom", "(IL" + MESHDATA_OWNER + ";)V");
        if (copyFrom == null) {
            System.err.println("PRECOND_FAIL: MutableTemplateMesh.copyFrom(int, MeshData) missing");
            return RC_PRECOND_FAIL;
        }

        boolean hasF1 = hasField(cn, FIELD_IRIS_RESOLVED, "Z");
        boolean hasF2 = hasField(cn, FIELD_IRIS_SKIP_TL, "Ljava/lang/ThreadLocal;");
        boolean hasGetTl = findMethod(cn, METHOD_GET_TL, "()Ljava/lang/ThreadLocal;") != null;
        boolean hasNewBb = findMethod(cn, METHOD_NEW_BB, METHOD_NEW_BB_DESC) != null;
        boolean hasResolve = findMethod(cn, METHOD_RESOLVE_STRIDE, METHOD_RESOLVE_STRIDE_DESC) != null;

        int patchedCalls = countMethodCalls(copyFrom, Opcodes.INVOKESTATIC, MTM_OWNER, METHOD_RESOLVE_STRIDE, METHOD_RESOLVE_STRIDE_DESC);
        int origGetVertexSize = countMethodCalls(copyFrom, Opcodes.INVOKEVIRTUAL, VF_OWNER, "getVertexSize", "()I");

        if (hasF1 && hasF2 && hasGetTl && hasNewBb && hasResolve && patchedCalls == 1 && origGetVertexSize == 0) {
            return RC_OK;
        }
        if (hasF1 || hasF2 || hasGetTl || hasNewBb || hasResolve || patchedCalls > 0) {
            System.err.println("PRECOND_FAIL: MutableTemplateMesh partial patch state");
            return RC_PRECOND_FAIL;
        }

        // Verify local variable assignments in copyFrom(int, MeshData):
        //   vertexCount -> ISTORE 3, vertexBuffer -> ASTORE 4,
        //   GETSTATIC DefaultVertexFormat.BLOCK + INVOKEVIRTUAL VertexFormat.getVertexSize()I -> ISTORE 5
        int vcStore = -1;
        int vbStore = -1;
        FieldInsnNode blockFieldInsn = null;
        MethodInsnNode getSizeInsn = null;

        for (AbstractInsnNode n = copyFrom.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isMethodCall(n, Opcodes.INVOKEVIRTUAL, DRAWSTATE_OWNER, "vertexCount", "()I")) {
                AbstractInsnNode nxt = nextReal(n);
                if (nxt instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ISTORE) {
                    vcStore = vi.var;
                }
            } else if (isMethodCall(n, Opcodes.INVOKEVIRTUAL, MESHDATA_OWNER, "vertexBuffer", "()Ljava/nio/ByteBuffer;")) {
                AbstractInsnNode nxt = nextReal(n);
                if (nxt instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE) {
                    vbStore = vi.var;
                }
            } else if (isGetStatic(n, DVF_OWNER, "BLOCK", "L" + VF_OWNER + ";")) {
                AbstractInsnNode nxt = nextReal(n);
                if (isMethodCall(nxt, Opcodes.INVOKEVIRTUAL, VF_OWNER, "getVertexSize", "()I")) {
                    if (blockFieldInsn != null) {
                        System.err.println("PRECOND_FAIL: multiple BLOCK.getVertexSize() sites in MutableTemplateMesh.copyFrom");
                        return RC_PRECOND_FAIL;
                    }
                    blockFieldInsn = (FieldInsnNode) n;
                    getSizeInsn = (MethodInsnNode) nxt;
                }
            }
        }

        if (vcStore < 0 || vbStore < 0 || blockFieldInsn == null || getSizeInsn == null || origGetVertexSize != 1) {
            System.err.println("PRECOND_FAIL: unexpected copyFrom(int, MeshData) bytecode (vc=" + vcStore + ", vb=" + vbStore + ", origSizeCalls=" + origGetVertexSize + ")");
            return RC_PRECOND_FAIL;
        }

        if (checkOnly) return RC_NEEDS_PATCH;

        // 1. Replace GETSTATIC BLOCK + INVOKEVIRTUAL getVertexSize()I with ILOAD vcStore, ALOAD vbStore, INVOKESTATIC oalgo$resolveStride
        InsnList repl = new InsnList();
        repl.add(new VarInsnNode(Opcodes.ILOAD, vcStore));
        repl.add(new VarInsnNode(Opcodes.ALOAD, vbStore));
        repl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MTM_OWNER, METHOD_RESOLVE_STRIDE, METHOD_RESOLVE_STRIDE_DESC, false));
        copyFrom.instructions.insertBefore(blockFieldInsn, repl);
        copyFrom.instructions.remove(blockFieldInsn);
        copyFrom.instructions.remove(getSizeInsn);

        // 2. Add static fields
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE, FIELD_IRIS_RESOLVED, "Z", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE, FIELD_IRIS_SKIP_TL, "Ljava/lang/ThreadLocal;", null, null));

        // 3. Add oalgo$resolveStride(int vertexCount, ByteBuffer vertexBuffer) -> int
        cn.methods.add(buildResolveStrideMethod());

        // 4. Add oalgo$getIrisSkipExtension() -> ThreadLocal
        cn.methods.add(buildGetIrisSkipExtensionMethod());

        // 5. Add public static oalgo$newBlockBufferBuilder(ByteBufferBuilder) -> BufferBuilder
        cn.methods.add(buildNewBlockBufferBuilderMethod());

        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Path dst = outDir.resolve(MTM_REL);
        Files.createDirectories(dst.getParent());
        Files.write(dst, cw.toByteArray());
        return RC_OK;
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

        // int defaultStride = DefaultVertexFormat.BLOCK.getVertexSize();
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, DVF_OWNER, "BLOCK", "L" + VF_OWNER + ";"));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VF_OWNER, "getVertexSize", "()I", false));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 2));

        // if (vertexCount <= 0 || vertexBuffer == null) return defaultStride;
        ins.add(new VarInsnNode(Opcodes.ILOAD, 0));
        ins.add(new JumpInsnNode(Opcodes.IFLE, lDefault));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lDefault));

        // int actual = vertexBuffer.remaining() / vertexCount;
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/nio/ByteBuffer", "remaining", "()I", false));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 0));
        ins.add(new InsnNode(Opcodes.IDIV));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 3));

        // if (actual < defaultStride) return defaultStride;
        ins.add(new VarInsnNode(Opcodes.ILOAD, 3));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 2));
        ins.add(new JumpInsnNode(Opcodes.IF_ICMPLT, lDefault));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 3));
        ins.add(new InsnNode(Opcodes.IRETURN));

        // lDefault: return defaultStride;
        ins.add(lDefault);
        ins.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{Opcodes.INTEGER, "java/nio/ByteBuffer", Opcodes.INTEGER}, 0, new Object[]{}));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 2));
        ins.add(new InsnNode(Opcodes.IRETURN));
        return m;
    }

    static MethodNode buildGetIrisSkipExtensionMethod() {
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

        // if (!oalgo$irisResolved) {
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, MTM_OWNER, FIELD_IRIS_RESOLVED, "Z"));
        ins.add(new JumpInsnNode(Opcodes.IFNE, lRet));
        ins.add(new InsnNode(Opcodes.ICONST_1));
        ins.add(new FieldInsnNode(Opcodes.PUTSTATIC, MTM_OWNER, FIELD_IRIS_RESOLVED, "Z"));

        // try {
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
        ins.add(new FieldInsnNode(Opcodes.PUTSTATIC, MTM_OWNER, FIELD_IRIS_SKIP_TL, "Ljava/lang/ThreadLocal;"));
        ins.add(lTryEnd);
        ins.add(new FrameNode(Opcodes.F_FULL, 0, new Object[]{}, 0, new Object[]{}));
        ins.add(new JumpInsnNode(Opcodes.GOTO, lRet));

        // } catch (Throwable ignored) {}
        ins.add(lCatch);
        ins.add(new FrameNode(Opcodes.F_FULL, 0, new Object[]{}, 1, new Object[]{"java/lang/Throwable"}));
        ins.add(new InsnNode(Opcodes.POP));

        // return oalgo$irisSkipExtension;
        ins.add(lRet);
        ins.add(new FrameNode(Opcodes.F_FULL, 0, new Object[]{}, 0, new Object[]{}));
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, MTM_OWNER, FIELD_IRIS_SKIP_TL, "Ljava/lang/ThreadLocal;"));
        ins.add(new InsnNode(Opcodes.ARETURN));
        return m;
    }

    static MethodNode buildNewBlockBufferBuilderMethod() {
        MethodNode m = new MethodNode(
            Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
            METHOD_NEW_BB,
            METHOD_NEW_BB_DESC,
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
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MTM_OWNER, METHOD_GET_TL, "()Ljava/lang/ThreadLocal;", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 1));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new JumpInsnNode(Opcodes.IFNONNULL, lWithTl));

        // return new BufferBuilder(byteBufferBuilder, PrimitiveTopology.QUADS, DefaultVertexFormat.BLOCK);
        ins.add(new TypeInsnNode(Opcodes.NEW, BB_OWNER));
        ins.add(new InsnNode(Opcodes.DUP));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, TOPO_OWNER, "QUADS", "L" + TOPO_OWNER + ";"));
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, DVF_OWNER, "BLOCK", "L" + VF_OWNER + ";"));
        ins.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, BB_OWNER, "<init>", BB_INIT_DESC, false));
        ins.add(new InsnNode(Opcodes.ARETURN));

        // lWithTl:
        ins.add(lWithTl);
        ins.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{BBB_OWNER, "java/lang/ThreadLocal"}, 0, new Object[]{}));
        // Object prev = tl.get();
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "get", "()Ljava/lang/Object;", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 2));
        // tl.set(Boolean.TRUE);
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/lang/Boolean", "TRUE", "Ljava/lang/Boolean;"));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "set", "(Ljava/lang/Object;)V", false));

        // try { BufferBuilder bb = new BufferBuilder(...); }
        ins.add(lTryStart);
        ins.add(new TypeInsnNode(Opcodes.NEW, BB_OWNER));
        ins.add(new InsnNode(Opcodes.DUP));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, TOPO_OWNER, "QUADS", "L" + TOPO_OWNER + ";"));
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, DVF_OWNER, "BLOCK", "L" + VF_OWNER + ";"));
        ins.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, BB_OWNER, "<init>", BB_INIT_DESC, false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 3));
        ins.add(lTryEnd);

        // finally (normal path): tl.set(prev); return bb;
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "set", "(Ljava/lang/Object;)V", false));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ins.add(new InsnNode(Opcodes.ARETURN));

        // finally (exception path): tl.set(prev); throw ex;
        ins.add(lCatch);
        ins.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{BBB_OWNER, "java/lang/ThreadLocal", "java/lang/Object"}, 1, new Object[]{"java/lang/Throwable"}));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 4));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "set", "(Ljava/lang/Object;)V", false));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ins.add(new InsnNode(Opcodes.ATHROW));
        return m;
    }

    static int processMeshEmitter(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        byte[] orig = Files.readAllBytes(inDir.resolve(ME_REL));
        ClassReader cr = new ClassReader(orig);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        MethodNode m = findMethod(cn, "prepareForGeometry", "(Z)V");
        if (m == null) {
            System.err.println("PRECOND_FAIL: MeshEmitter.prepareForGeometry(Z)V missing");
            return RC_PRECOND_FAIL;
        }

        int patched = countMethodCalls(m, Opcodes.INVOKESTATIC, MTM_OWNER, METHOD_NEW_BB, METHOD_NEW_BB_DESC);
        int origInits = countMethodCalls(m, Opcodes.INVOKESPECIAL, BB_OWNER, "<init>", BB_INIT_DESC);

        if (patched == 2 && origInits == 0) return RC_OK;
        if (patched != 0 || origInits != 2) {
            System.err.println("PRECOND_FAIL: MeshEmitter.prepareForGeometry unexpected counts (patched=" + patched + ", origInits=" + origInits + ")");
            return RC_PRECOND_FAIL;
        }

        // Match exact 2 sequences: NEW BB, DUP, ALOAD 0, GETFIELD byteBufferBuilder, GETSTATIC QUADS, GETSTATIC BLOCK, INVOKESPECIAL <init>
        List<AbstractInsnNode[]> sites = new ArrayList<>();
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (!(n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && BB_OWNER.equals(ti.desc))) continue;
            AbstractInsnNode n1 = nextReal(n);
            AbstractInsnNode n2 = nextReal(n1);
            AbstractInsnNode n3 = nextReal(n2);
            AbstractInsnNode n4 = nextReal(n3);
            AbstractInsnNode n5 = nextReal(n4);
            AbstractInsnNode n6 = nextReal(n5);
            if (n1 != null && n1.getOpcode() == Opcodes.DUP
                && n2 instanceof VarInsnNode v2 && v2.getOpcode() == Opcodes.ALOAD && v2.var == 0
                && isGetField(n3, ME_OWNER, "byteBufferBuilder", "L" + BBB_OWNER + ";")
                && isGetStatic(n4, TOPO_OWNER, "QUADS", "L" + TOPO_OWNER + ";")
                && isGetStatic(n5, DVF_OWNER, "BLOCK", "L" + VF_OWNER + ";")
                && isMethodCall(n6, Opcodes.INVOKESPECIAL, BB_OWNER, "<init>", BB_INIT_DESC)) {
                sites.add(new AbstractInsnNode[]{n, n1, n2, n3, n4, n5, n6});
            }
        }
        if (sites.size() != 2) {
            System.err.println("PRECOND_FAIL: MeshEmitter matched " + sites.size() + " sites, expected 2");
            return RC_PRECOND_FAIL;
        }
        if (checkOnly) return RC_NEEDS_PATCH;

        for (AbstractInsnNode[] s : sites) {
            // Keep ALOAD 0 (s[2]) and GETFIELD byteBufferBuilder (s[3]); remove NEW, DUP, QUADS, BLOCK; replace INVOKESPECIAL with INVOKESTATIC
            m.instructions.remove(s[0]);
            m.instructions.remove(s[1]);
            m.instructions.remove(s[4]);
            m.instructions.remove(s[5]);
            m.instructions.set(s[6], new MethodInsnNode(Opcodes.INVOKESTATIC, MTM_OWNER, METHOD_NEW_BB, METHOD_NEW_BB_DESC, false));
        }

        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Path dst = outDir.resolve(ME_REL);
        Files.createDirectories(dst.getParent());
        Files.write(dst, cw.toByteArray());
        return RC_OK;
    }

    static int processShadedBlockSbbBuilder(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        byte[] orig = Files.readAllBytes(inDir.resolve(SBB_REL));
        ClassReader cr = new ClassReader(orig);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        MethodNode m = findMethod(cn, "begin", "()V");
        if (m == null) {
            System.err.println("PRECOND_FAIL: ShadedBlockSbbBuilder.begin()V missing");
            return RC_PRECOND_FAIL;
        }

        int patched = countMethodCalls(m, Opcodes.INVOKESTATIC, MTM_OWNER, METHOD_NEW_BB, METHOD_NEW_BB_DESC);
        int origInits = countMethodCalls(m, Opcodes.INVOKESPECIAL, BB_OWNER, "<init>", BB_INIT_DESC);

        if (patched == 1 && origInits == 0) return RC_OK;
        if (patched != 0 || origInits != 1) {
            System.err.println("PRECOND_FAIL: ShadedBlockSbbBuilder.begin unexpected counts (patched=" + patched + ", origInits=" + origInits + ")");
            return RC_PRECOND_FAIL;
        }

        // Match exact 1 sequence: NEW BB, DUP, GETSTATIC BYTE_BUFFER_BUILDER, GETSTATIC QUADS, GETSTATIC BLOCK, INVOKESPECIAL <init>
        List<AbstractInsnNode[]> sites = new ArrayList<>();
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (!(n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && BB_OWNER.equals(ti.desc))) continue;
            AbstractInsnNode n1 = nextReal(n);
            AbstractInsnNode n2 = nextReal(n1);
            AbstractInsnNode n3 = nextReal(n2);
            AbstractInsnNode n4 = nextReal(n3);
            AbstractInsnNode n5 = nextReal(n4);
            if (n1 != null && n1.getOpcode() == Opcodes.DUP
                && isGetStatic(n2, SBB_OWNER, "BYTE_BUFFER_BUILDER", "L" + BBB_OWNER + ";")
                && isGetStatic(n3, TOPO_OWNER, "QUADS", "L" + TOPO_OWNER + ";")
                && isGetStatic(n4, DVF_OWNER, "BLOCK", "L" + VF_OWNER + ";")
                && isMethodCall(n5, Opcodes.INVOKESPECIAL, BB_OWNER, "<init>", BB_INIT_DESC)) {
                sites.add(new AbstractInsnNode[]{n, n1, n2, n3, n4, n5});
            }
        }
        if (sites.size() != 1) {
            System.err.println("PRECOND_FAIL: ShadedBlockSbbBuilder matched " + sites.size() + " sites, expected 1");
            return RC_PRECOND_FAIL;
        }
        if (checkOnly) return RC_NEEDS_PATCH;

        AbstractInsnNode[] s = sites.get(0);
        // Keep GETSTATIC BYTE_BUFFER_BUILDER (s[2]); remove NEW, DUP, QUADS, BLOCK; replace INVOKESPECIAL with INVOKESTATIC
        m.instructions.remove(s[0]);
        m.instructions.remove(s[1]);
        m.instructions.remove(s[3]);
        m.instructions.remove(s[4]);
        m.instructions.set(s[5], new MethodInsnNode(Opcodes.INVOKESTATIC, MTM_OWNER, METHOD_NEW_BB, METHOD_NEW_BB_DESC, false));

        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Path dst = outDir.resolve(SBB_REL);
        Files.createDirectories(dst.getParent());
        Files.write(dst, cw.toByteArray());
        return RC_OK;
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
    env_dir = os.environ.get("ASM_LIB_DIR")
    if env_dir:
        candidates.append(pathlib.Path(env_dir))
    candidates.extend([
        pathlib.Path.home() / "Documents" / "OalgoCraft Server" / "libraries" / "org" / "ow2" / "asm",
        pathlib.Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm",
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
    raise FileNotFoundError("Could not locate OW2 ASM 9.x JARs (pass --asm-dir or set ASM_LIB_DIR)")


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
    java_src = work_dir / "V21CreateRopePulleyPatcher.java"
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


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(
        description="Patch Create-Suite-26.4.jar Catnip TemplateMesh / Iris extended vertex format stride mismatch."
    )
    ap.add_argument("jar", type=pathlib.Path, help="Path to Create-Suite-26.4.jar")
    ap.add_argument("--check", action="store_true", help="Check only (rc=0 already patched, rc=1 needs patch, rc=2 precondition fail)")
    ap.add_argument("--output", type=pathlib.Path, default=None, help="Output JAR path (defaults to in-place)")
    ap.add_argument("--asm-dir", type=str, default=None, help="Directory containing OW2 ASM 9.x JARs")
    args = ap.parse_args(argv)

    src_jar = args.jar.resolve()
    if not src_jar.is_file():
        sys.stderr.write(f"PRECOND_FAIL: missing JAR {src_jar}\n")
        return 2
    out_jar = args.output.resolve() if args.output else src_jar

    asm_cp = find_asm_classpath(args.asm_dir)
    java_exe = find_java_tool("java")

    with tempfile.TemporaryDirectory(prefix="v21_create_rope_pulley_") as td:
        work = pathlib.Path(td)
        classes_dir = compile_java_patcher(work, asm_cp)
        in_dir = work / "in"
        out_dir = work / "out"
        in_dir.mkdir()
        out_dir.mkdir()

        with zipfile.ZipFile(src_jar, "r") as zf:
            names = set(zf.namelist())
            for rel in TARGET_CLASSES:
                if rel not in names:
                    sys.stderr.write(f"PRECOND_FAIL: missing class {rel}\n")
                    return 2
                dest = in_dir / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(zf.read(rel))

        mode = "check" if args.check else "apply"
        cp = os.pathsep.join([str(classes_dir), asm_cp])
        proc = subprocess.run(
            [java_exe, "-cp", cp, "V21CreateRopePulleyPatcher", mode, str(in_dir), str(out_dir)],
            capture_output=True,
            text=True,
        )
        if proc.stdout:
            sys.stdout.write(proc.stdout)
        if proc.stderr:
            sys.stderr.write(proc.stderr)
        if proc.returncode != 0:
            return proc.returncode

        if args.check:
            return 0

        replacements: dict[str, bytes] = {}
        for p in sorted(out_dir.rglob("*.class")):
            rel = p.relative_to(out_dir).as_posix()
            replacements[rel] = p.read_bytes()

        if replacements:
            rewrite_jar_deterministic(src_jar, out_jar, replacements)
            print(f"PATCHED {len(replacements)} classes -> {out_jar} ({out_jar.stat().st_size} B, sha256={sha256_file(out_jar)})")
        else:
            if out_jar != src_jar:
                shutil.copy2(src_jar, out_jar)
            print(f"ALREADY_PATCHED -> {out_jar} ({out_jar.stat().st_size} B, sha256={sha256_file(out_jar)})")

    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
