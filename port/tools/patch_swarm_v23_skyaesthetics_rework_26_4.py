#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for SkyAesthetics-Suite-26.4.jar (Slice 8 rework).

Fixes and optimizations (preserves p3c & p3l markers and SkyRendererMixin untouched):
1. Emits concrete fr/tathan/sky_aesthetics/Compat264$NonClosingRenderPass implementing
   com/mojang/renderpearl/api/commands/RenderPass (no-op close(), direct interface
   delegation for all other 25 methods) and rewires Compat264.wrapNonClosing(RenderPass)
   to instantiate it directly — completely eliminating Proxy.newProxyInstance +
   reflection Method.invoke on every RenderPass call every sky frame.
2. Replaces Compat264.writeTransformCopy's 4 per-draw JOML allocations (new Matrix4f,
   new Vector4f, new Vector3f, new Matrix4f) with a ThreadLocal 2-slot ping-pong
   scratch buffer (Compat264$TransformScratch) that checks equality against the
   previously submitted slot so DynamicGpuDataStorageMapped.lastData is NEVER mutated
   while retained (0 allocations/frame, mathematically exact equals/cache behavior).
3. Replaces FogSettings.writeFogBuffer's per-frame ByteBuffer.allocateDirect(FOG_UBO_SIZE)
   with a reusable ThreadLocal direct native-order ByteBuffer (resized only if needed).
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import atomic_replace, find_asm_classpath, find_java_tools, sha256_file, verify_zip_integrity

FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)


def _rewrite_jar_atomic(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            seen: set[str] = set()
            with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for info in zin.infolist():
                    if info.filename in seen:
                        raise ValueError(f"Duplicate entry in {jar_path.name}: {info.filename}")
                    seen.add(info.filename)
                    data = replacements.get(info.filename)
                    if data is None:
                        data = zin.read(info.filename)
                    oi = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                    oi.external_attr = info.external_attr
                    oi.internal_attr = info.internal_attr
                    oi.create_system = info.create_system
                    oi.comment = info.comment
                    oi.extra = info.extra
                    oi.compress_type = zipfile.ZIP_STORED if (info.is_dir() or info.compress_type == zipfile.ZIP_STORED) else zipfile.ZIP_DEFLATED
                    zout.writestr(oi, data)
                for name in sorted(replacements):
                    if name not in seen:
                        oi = zipfile.ZipInfo(name, date_time=FIXED_ZIP_TIME)
                        oi.compress_type = zipfile.ZIP_DEFLATED
                        zout.writestr(oi, replacements[name])
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    except BaseException:
        if tmp_path.exists():
            tmp_path.unlink()
        raise

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v5\SkyAesthetics-Suite-26.4.jar")
MARKER_ENTRY = "META-INF/oalgo-v23-skyaesthetics-rework-26.4.marker"
MARKER_VALUE = b"v23-skyaesthetics-rework-1\n"

COMPAT_CLS = "fr/tathan/sky_aesthetics/Compat264.class"
WRAPPER_CLS = "fr/tathan/sky_aesthetics/Compat264$NonClosingRenderPass.class"
SCRATCH_CLS = "fr/tathan/sky_aesthetics/Compat264$TransformScratch.class"
FOG_CLS = "fr/tathan/sky_aesthetics/client/settings/FogSettings.class"

JAVA_HELPER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchSkyAestheticsRework {
    static final String COMPAT = "fr/tathan/sky_aesthetics/Compat264";
    static final String WRAPPER = "fr/tathan/sky_aesthetics/Compat264$NonClosingRenderPass";
    static final String SCRATCH = "fr/tathan/sky_aesthetics/Compat264$TransformScratch";
    static final String FOG = "fr/tathan/sky_aesthetics/client/settings/FogSettings";
    static final String RP = "com/mojang/renderpearl/api/commands/RenderPass";
    static final String DGD = "net/minecraft/client/renderer/DynamicGpuData";
    static final String GBS = "com/mojang/renderpearl/api/buffers/GpuBufferSlice";
    static final String M4 = "org/joml/Matrix4f";
    static final String M4C = "org/joml/Matrix4fc";
    static final String V4 = "org/joml/Vector4f";
    static final String V4C = "org/joml/Vector4fc";
    static final String V3 = "org/joml/Vector3f";
    static final String V3C = "org/joml/Vector3fc";
    static final String BB = "java/nio/ByteBuffer";
    static final String BO = "java/nio/ByteOrder";
    static final String TL = "java/lang/ThreadLocal";

    static void verifyClass(byte[] bytes, String name) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, ClassReader.EXPAND_FRAMES);
        new ClassReader(bytes).accept(new CheckClassAdapter(new ClassWriter(0), true), ClassReader.EXPAND_FRAMES);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            try {
                analyzer.analyze(cn.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed for " + name + "." + mn.name + mn.desc, e);
            }
        }
    }

    static byte[] emitNonClosingRenderPass() {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cw.visit(Opcodes.V21, Opcodes.ACC_FINAL | Opcodes.ACC_SUPER, WRAPPER, null, "java/lang/Object", new String[]{RP});
        cw.visitField(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL, "delegate", "L" + RP + ";", null, null).visitEnd();

        // <init>(RenderPass)
        MethodVisitor ctor = cw.visitMethod(Opcodes.ACC_PUBLIC, "<init>", "(L" + RP + ";)V", null, null);
        ctor.visitCode();
        ctor.visitVarInsn(Opcodes.ALOAD, 0);
        ctor.visitMethodInsn(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false);
        ctor.visitVarInsn(Opcodes.ALOAD, 0);
        ctor.visitVarInsn(Opcodes.ALOAD, 1);
        ctor.visitFieldInsn(Opcodes.PUTFIELD, WRAPPER, "delegate", "L" + RP + ";");
        ctor.visitInsn(Opcodes.RETURN);
        ctor.visitMaxs(0, 0);
        ctor.visitEnd();

        // close() -> no-op
        MethodVisitor cl = cw.visitMethod(Opcodes.ACC_PUBLIC, "close", "()V", null, null);
        cl.visitCode();
        cl.visitInsn(Opcodes.RETURN);
        cl.visitMaxs(0, 0);
        cl.visitEnd();

        String[][] methods = {
            {"layout", "()Lcom/mojang/renderpearl/api/pipeline/RenderPassLayout;"},
            {"activeSubpass", "()Lcom/mojang/renderpearl/api/pipeline/RenderPassLayout$Subpass;"},
            {"nextSubpass", "()V"},
            {"pushDebugGroup", "(Ljava/util/function/Supplier;)V"},
            {"popDebugGroup", "()V"},
            {"writeTimestamp", "(Lcom/mojang/renderpearl/api/commands/GpuQueryPool;I)V"},
            {"setPipeline", "(Lcom/mojang/renderpearl/api/pipeline/CompiledRenderPipeline;)V"},
            {"setUniform", "(Ljava/lang/String;Lcom/mojang/renderpearl/api/textures/GpuTextureView;)V"},
            {"setUniform", "(Ljava/lang/String;Lcom/mojang/renderpearl/api/textures/GpuTextureView;Lcom/mojang/renderpearl/api/textures/GpuSampler;)V"},
            {"setUniform", "(Ljava/lang/String;Lcom/mojang/renderpearl/api/buffers/GpuBuffer;)V"},
            {"setUniform", "(Ljava/lang/String;Lcom/mojang/renderpearl/api/buffers/GpuBufferSlice;)V"},
            {"pushConstants", "(Ljava/nio/ByteBuffer;)V"},
            {"setViewport", "(IIII)V"},
            {"enableScissor", "(IIII)V"},
            {"disableScissor", "()V"},
            {"setVertexBuffer", "(ILcom/mojang/renderpearl/api/buffers/GpuBufferSlice;)V"},
            {"setIndexBuffer", "(Lcom/mojang/renderpearl/api/buffers/GpuBuffer;Lcom/mojang/renderpearl/api/pipeline/IndexType;)V"},
            {"drawIndexed", "(IIIII)V"},
            {"multiDrawIndexed", "(Ljava/nio/IntBuffer;III)V"},
            {"multiDrawIndexed", "(Lorg/lwjgl/PointerBuffer;Ljava/nio/IntBuffer;Ljava/nio/IntBuffer;I)V"},
            {"drawIndexedIndirect", "(Lcom/mojang/renderpearl/api/buffers/GpuBufferSlice;I)V"},
            {"drawMultipleIndexed", "(Ljava/util/Collection;Ljava/util/Collection;Ljava/lang/Object;)V"},
            {"draw", "(IIII)V"},
            {"multiDraw", "(Ljava/nio/IntBuffer;III)V"},
            {"multiDraw", "(Ljava/nio/IntBuffer;Ljava/nio/IntBuffer;I)V"},
            {"drawIndirect", "(Lcom/mojang/renderpearl/api/buffers/GpuBufferSlice;I)V"}
        };
        for (String[] m : methods) {
            Type mt = Type.getMethodType(m[1]);
            MethodVisitor mv = cw.visitMethod(Opcodes.ACC_PUBLIC, m[0], m[1], null, null);
            mv.visitCode();
            mv.visitVarInsn(Opcodes.ALOAD, 0);
            mv.visitFieldInsn(Opcodes.GETFIELD, WRAPPER, "delegate", "L" + RP + ";");
            int idx = 1;
            for (Type arg : mt.getArgumentTypes()) {
                mv.visitVarInsn(arg.getOpcode(Opcodes.ILOAD), idx);
                idx += arg.getSize();
            }
            mv.visitMethodInsn(Opcodes.INVOKEINTERFACE, RP, m[0], m[1], true);
            mv.visitInsn(mt.getReturnType().getOpcode(Opcodes.IRETURN));
            mv.visitMaxs(0, 0);
            mv.visitEnd();
        }
        cw.visitEnd();
        byte[] bytes = cw.toByteArray();
        verifyClass(bytes, WRAPPER);
        return bytes;
    }

    static byte[] emitTransformScratch() {
        // Two-slot ping-pong scratch so DynamicGpuDataStorageMapped.lastData is never mutated in place.
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cw.visit(Opcodes.V21, Opcodes.ACC_FINAL | Opcodes.ACC_SUPER, SCRATCH, null, "java/lang/Object", null);
        cw.visitField(Opcodes.ACC_FINAL, "mv", "[L" + M4 + ";", null, null).visitEnd();
        cw.visitField(Opcodes.ACC_FINAL, "col", "[L" + V4 + ";", null, null).visitEnd();
        cw.visitField(Opcodes.ACC_FINAL, "off", "[L" + V3 + ";", null, null).visitEnd();
        cw.visitField(Opcodes.ACC_FINAL, "tex", "[L" + M4 + ";", null, null).visitEnd();
        cw.visitField(0, "slot", "I", null, null).visitEnd();
        cw.visitField(Opcodes.ACC_PRIVATE, "init", "Z", null, null).visitEnd();

        // <init>()
        MethodVisitor ctor = cw.visitMethod(Opcodes.ACC_PUBLIC, "<init>", "()V", null, null);
        ctor.visitCode();
        ctor.visitVarInsn(Opcodes.ALOAD, 0);
        ctor.visitMethodInsn(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false);
        ctor.visitVarInsn(Opcodes.ALOAD, 0);
        ctor.visitInsn(Opcodes.ICONST_2);
        ctor.visitTypeInsn(Opcodes.ANEWARRAY, M4);
        ctor.visitInsn(Opcodes.DUP); ctor.visitInsn(Opcodes.ICONST_0); ctor.visitTypeInsn(Opcodes.NEW, M4); ctor.visitInsn(Opcodes.DUP); ctor.visitMethodInsn(Opcodes.INVOKESPECIAL, M4, "<init>", "()V", false); ctor.visitInsn(Opcodes.AASTORE);
        ctor.visitInsn(Opcodes.DUP); ctor.visitInsn(Opcodes.ICONST_1); ctor.visitTypeInsn(Opcodes.NEW, M4); ctor.visitInsn(Opcodes.DUP); ctor.visitMethodInsn(Opcodes.INVOKESPECIAL, M4, "<init>", "()V", false); ctor.visitInsn(Opcodes.AASTORE);
        ctor.visitFieldInsn(Opcodes.PUTFIELD, SCRATCH, "mv", "[L" + M4 + ";");

        ctor.visitVarInsn(Opcodes.ALOAD, 0);
        ctor.visitInsn(Opcodes.ICONST_2);
        ctor.visitTypeInsn(Opcodes.ANEWARRAY, V4);
        ctor.visitInsn(Opcodes.DUP); ctor.visitInsn(Opcodes.ICONST_0); ctor.visitTypeInsn(Opcodes.NEW, V4); ctor.visitInsn(Opcodes.DUP); ctor.visitMethodInsn(Opcodes.INVOKESPECIAL, V4, "<init>", "()V", false); ctor.visitInsn(Opcodes.AASTORE);
        ctor.visitInsn(Opcodes.DUP); ctor.visitInsn(Opcodes.ICONST_1); ctor.visitTypeInsn(Opcodes.NEW, V4); ctor.visitInsn(Opcodes.DUP); ctor.visitMethodInsn(Opcodes.INVOKESPECIAL, V4, "<init>", "()V", false); ctor.visitInsn(Opcodes.AASTORE);
        ctor.visitFieldInsn(Opcodes.PUTFIELD, SCRATCH, "col", "[L" + V4 + ";");

        ctor.visitVarInsn(Opcodes.ALOAD, 0);
        ctor.visitInsn(Opcodes.ICONST_2);
        ctor.visitTypeInsn(Opcodes.ANEWARRAY, V3);
        ctor.visitInsn(Opcodes.DUP); ctor.visitInsn(Opcodes.ICONST_0); ctor.visitTypeInsn(Opcodes.NEW, V3); ctor.visitInsn(Opcodes.DUP); ctor.visitMethodInsn(Opcodes.INVOKESPECIAL, V3, "<init>", "()V", false); ctor.visitInsn(Opcodes.AASTORE);
        ctor.visitInsn(Opcodes.DUP); ctor.visitInsn(Opcodes.ICONST_1); ctor.visitTypeInsn(Opcodes.NEW, V3); ctor.visitInsn(Opcodes.DUP); ctor.visitMethodInsn(Opcodes.INVOKESPECIAL, V3, "<init>", "()V", false); ctor.visitInsn(Opcodes.AASTORE);
        ctor.visitFieldInsn(Opcodes.PUTFIELD, SCRATCH, "off", "[L" + V3 + ";");

        ctor.visitVarInsn(Opcodes.ALOAD, 0);
        ctor.visitInsn(Opcodes.ICONST_2);
        ctor.visitTypeInsn(Opcodes.ANEWARRAY, M4);
        ctor.visitInsn(Opcodes.DUP); ctor.visitInsn(Opcodes.ICONST_0); ctor.visitTypeInsn(Opcodes.NEW, M4); ctor.visitInsn(Opcodes.DUP); ctor.visitMethodInsn(Opcodes.INVOKESPECIAL, M4, "<init>", "()V", false); ctor.visitInsn(Opcodes.AASTORE);
        ctor.visitInsn(Opcodes.DUP); ctor.visitInsn(Opcodes.ICONST_1); ctor.visitTypeInsn(Opcodes.NEW, M4); ctor.visitInsn(Opcodes.DUP); ctor.visitMethodInsn(Opcodes.INVOKESPECIAL, M4, "<init>", "()V", false); ctor.visitInsn(Opcodes.AASTORE);
        ctor.visitFieldInsn(Opcodes.PUTFIELD, SCRATCH, "tex", "[L" + M4 + ";");
        ctor.visitInsn(Opcodes.RETURN);
        ctor.visitMaxs(0, 0);
        ctor.visitEnd();

        // write(DynamicGpuData, Matrix4f, Vector4f, Vector3f, Matrix4f) -> GpuBufferSlice
        String wDesc = "(L" + DGD + ";L" + M4 + ";L" + V4 + ";L" + V3 + ";L" + M4 + ";)L" + GBS + ";";
        MethodVisitor mv = cw.visitMethod(Opcodes.ACC_STATIC, "write", "(L" + SCRATCH + ";L" + DGD + ";L" + M4 + ";L" + V4 + ";L" + V3 + ";L" + M4 + ";)L" + GBS + ";", null, null);
        // locals: 0=s, 1=data, 2=m, 3=c, 4=o, 5=t, 6=idx
        mv.visitCode();
        Label mutate = new Label();
        Label submit = new Label();
        Object[] f6 = new Object[]{SCRATCH, DGD, M4, V4, V3, M4};
        Object[] f7 = new Object[]{SCRATCH, DGD, M4, V4, V3, M4, Opcodes.INTEGER};

        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitFieldInsn(Opcodes.GETFIELD, SCRATCH, "slot", "I");
        mv.visitVarInsn(Opcodes.ISTORE, 6);

        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitFieldInsn(Opcodes.GETFIELD, SCRATCH, "init", "Z");
        mv.visitJumpInsn(Opcodes.IFEQ, mutate);

        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitFieldInsn(Opcodes.GETFIELD, SCRATCH, "mv", "[L" + M4 + ";");
        mv.visitVarInsn(Opcodes.ILOAD, 6);
        mv.visitInsn(Opcodes.AALOAD);
        mv.visitVarInsn(Opcodes.ALOAD, 2);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, M4, "equals", "(Ljava/lang/Object;)Z", false);
        mv.visitJumpInsn(Opcodes.IFEQ, mutate);

        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitFieldInsn(Opcodes.GETFIELD, SCRATCH, "col", "[L" + V4 + ";");
        mv.visitVarInsn(Opcodes.ILOAD, 6);
        mv.visitInsn(Opcodes.AALOAD);
        mv.visitVarInsn(Opcodes.ALOAD, 3);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, V4, "equals", "(Ljava/lang/Object;)Z", false);
        mv.visitJumpInsn(Opcodes.IFEQ, mutate);

        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitFieldInsn(Opcodes.GETFIELD, SCRATCH, "off", "[L" + V3 + ";");
        mv.visitVarInsn(Opcodes.ILOAD, 6);
        mv.visitInsn(Opcodes.AALOAD);
        mv.visitVarInsn(Opcodes.ALOAD, 4);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, V3, "equals", "(Ljava/lang/Object;)Z", false);
        mv.visitJumpInsn(Opcodes.IFEQ, mutate);

        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitFieldInsn(Opcodes.GETFIELD, SCRATCH, "tex", "[L" + M4 + ";");
        mv.visitVarInsn(Opcodes.ILOAD, 6);
        mv.visitInsn(Opcodes.AALOAD);
        mv.visitVarInsn(Opcodes.ALOAD, 5);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, M4, "equals", "(Ljava/lang/Object;)Z", false);
        mv.visitJumpInsn(Opcodes.IFNE, submit);

        mv.visitLabel(mutate);
        mv.visitFrame(Opcodes.F_NEW, f7.length, f7, 0, new Object[]{});
        mv.visitVarInsn(Opcodes.ILOAD, 6);
        mv.visitInsn(Opcodes.ICONST_1);
        mv.visitInsn(Opcodes.IXOR);
        mv.visitVarInsn(Opcodes.ISTORE, 6);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitVarInsn(Opcodes.ILOAD, 6);
        mv.visitFieldInsn(Opcodes.PUTFIELD, SCRATCH, "slot", "I");
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitInsn(Opcodes.ICONST_1);
        mv.visitFieldInsn(Opcodes.PUTFIELD, SCRATCH, "init", "Z");

        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitFieldInsn(Opcodes.GETFIELD, SCRATCH, "mv", "[L" + M4 + ";");
        mv.visitVarInsn(Opcodes.ILOAD, 6);
        mv.visitInsn(Opcodes.AALOAD);
        mv.visitVarInsn(Opcodes.ALOAD, 2);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, M4, "set", "(L" + M4C + ";)L" + M4 + ";", false);
        mv.visitInsn(Opcodes.POP);

        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitFieldInsn(Opcodes.GETFIELD, SCRATCH, "col", "[L" + V4 + ";");
        mv.visitVarInsn(Opcodes.ILOAD, 6);
        mv.visitInsn(Opcodes.AALOAD);
        mv.visitVarInsn(Opcodes.ALOAD, 3);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, V4, "set", "(L" + V4C + ";)L" + V4 + ";", false);
        mv.visitInsn(Opcodes.POP);

        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitFieldInsn(Opcodes.GETFIELD, SCRATCH, "off", "[L" + V3 + ";");
        mv.visitVarInsn(Opcodes.ILOAD, 6);
        mv.visitInsn(Opcodes.AALOAD);
        mv.visitVarInsn(Opcodes.ALOAD, 4);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, V3, "set", "(L" + V3C + ";)L" + V3 + ";", false);
        mv.visitInsn(Opcodes.POP);

        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitFieldInsn(Opcodes.GETFIELD, SCRATCH, "tex", "[L" + M4 + ";");
        mv.visitVarInsn(Opcodes.ILOAD, 6);
        mv.visitInsn(Opcodes.AALOAD);
        mv.visitVarInsn(Opcodes.ALOAD, 5);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, M4, "set", "(L" + M4C + ";)L" + M4 + ";", false);
        mv.visitInsn(Opcodes.POP);

        mv.visitLabel(submit);
        mv.visitFrame(Opcodes.F_NEW, f7.length, f7, 0, new Object[]{});
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitFieldInsn(Opcodes.GETFIELD, SCRATCH, "mv", "[L" + M4 + ";");
        mv.visitVarInsn(Opcodes.ILOAD, 6);
        mv.visitInsn(Opcodes.AALOAD);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitFieldInsn(Opcodes.GETFIELD, SCRATCH, "col", "[L" + V4 + ";");
        mv.visitVarInsn(Opcodes.ILOAD, 6);
        mv.visitInsn(Opcodes.AALOAD);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitFieldInsn(Opcodes.GETFIELD, SCRATCH, "off", "[L" + V3 + ";");
        mv.visitVarInsn(Opcodes.ILOAD, 6);
        mv.visitInsn(Opcodes.AALOAD);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitFieldInsn(Opcodes.GETFIELD, SCRATCH, "tex", "[L" + M4 + ";");
        mv.visitVarInsn(Opcodes.ILOAD, 6);
        mv.visitInsn(Opcodes.AALOAD);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, DGD, "writeTransform", "(L" + M4 + ";L" + V4 + ";L" + V3 + ";L" + M4 + ";)L" + GBS + ";", false);
        mv.visitInsn(Opcodes.ARETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        cw.visitEnd();
        byte[] bytes = cw.toByteArray();
        verifyClass(bytes, SCRATCH);
        return bytes;
    }

    static boolean hasField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) {
            if (fn.name.equals(name)) return true;
        }
        return false;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    static boolean patchCompat264(ClassNode cn) {
        boolean changed = false;

        // 1. Replace wrapNonClosing(RenderPass) Proxy with concrete NonClosingRenderPass
        MethodNode wrap = findMethod(cn, "wrapNonClosing", "(L" + RP + ";)L" + RP + ";");
        boolean usesProxy = false;
        for (AbstractInsnNode n = wrap.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode && ((MethodInsnNode) n).owner.equals("java/lang/reflect/Proxy")) {
                usesProxy = true;
                break;
            }
        }
        if (usesProxy) {
            InsnList il = new InsnList();
            il.add(new TypeInsnNode(Opcodes.NEW, WRAPPER));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, WRAPPER, "<init>", "(L" + RP + ";)V", false));
            il.add(new InsnNode(Opcodes.ARETURN));
            wrap.instructions = il;
            wrap.tryCatchBlocks.clear();
            wrap.localVariables = null;
            changed = true;
        }

        // 2. Add ThreadLocal<TransformScratch> field (lazily initialized on first call)
        if (!hasField(cn, "OALGO_SCRATCH")) {
            cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, "OALGO_SCRATCH", "L" + TL + ";", null, null));
            MethodNode clinit = findMethod(cn, "<clinit>", "()V");
            AbstractInsnNode ret = clinit.instructions.getLast();
            while (ret != null && ret.getOpcode() != Opcodes.RETURN) ret = ret.getPrevious();
            if (ret == null) throw new IllegalStateException("Compat264 <clinit> missing RETURN");
            InsnList init = new InsnList();
            init.add(new TypeInsnNode(Opcodes.NEW, TL));
            init.add(new InsnNode(Opcodes.DUP));
            init.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, TL, "<init>", "()V", false));
            init.add(new FieldInsnNode(Opcodes.PUTSTATIC, COMPAT, "OALGO_SCRATCH", "L" + TL + ";"));
            clinit.instructions.insertBefore(ret, init);
            changed = true;
        }

        // 3. Rewrite writeTransformCopy to use TransformScratch.write
        MethodNode wtc = findMethod(cn, "writeTransformCopy", "(L" + DGD + ";L" + M4 + ";L" + V4 + ";L" + V3 + ";L" + M4 + ";)L" + GBS + ";");
        boolean allocates = false;
        for (AbstractInsnNode n = wtc.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode && n.getOpcode() == Opcodes.NEW && ((TypeInsnNode) n).desc.equals(M4)) {
                allocates = true;
                break;
            }
        }
        if (allocates) {
            InsnList il = new InsnList();
            LabelNode have = new LabelNode();
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, COMPAT, "OALGO_SCRATCH", "L" + TL + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TL, "get", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, SCRATCH));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new JumpInsnNode(Opcodes.IFNONNULL, have));
            il.add(new TypeInsnNode(Opcodes.NEW, SCRATCH));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, SCRATCH, "<init>", "()V", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 5));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, COMPAT, "OALGO_SCRATCH", "L" + TL + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TL, "set", "(Ljava/lang/Object;)V", false));
            il.add(have);
            il.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{DGD, M4, V4, V3, M4, SCRATCH}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 4));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SCRATCH, "write", "(L" + SCRATCH + ";L" + DGD + ";L" + M4 + ";L" + V4 + ";L" + V3 + ";L" + M4 + ";)L" + GBS + ";", false));
            il.add(new InsnNode(Opcodes.ARETURN));
            wtc.instructions = il;
            wtc.tryCatchBlocks.clear();
            wtc.localVariables = null;
            changed = true;
        }
        return changed;
    }

    static boolean patchFogSettings(ClassNode cn) {
        boolean changed = false;
        if (!hasField(cn, "OALGO_FOG_BUF")) {
            cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, "OALGO_FOG_BUF", "L" + TL + ";", null, null));
            MethodNode clinit = findMethod(cn, "<clinit>", "()V");
            AbstractInsnNode ret = clinit.instructions.getLast();
            while (ret != null && ret.getOpcode() != Opcodes.RETURN) ret = ret.getPrevious();
            if (ret == null) throw new IllegalStateException("FogSettings <clinit> missing RETURN");
            InsnList init = new InsnList();
            init.add(new TypeInsnNode(Opcodes.NEW, TL));
            init.add(new InsnNode(Opcodes.DUP));
            init.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, TL, "<init>", "()V", false));
            init.add(new FieldInsnNode(Opcodes.PUTSTATIC, FOG, "OALGO_FOG_BUF", "L" + TL + ";"));
            clinit.instructions.insertBefore(ret, init);
            changed = true;
        }
        // Add oalgo$fogBuffer(int)ByteBuffer
        boolean hasHelper = false;
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals("oalgo$fogBuffer")) hasHelper = true;
        }
        if (!hasHelper) {
            MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$fogBuffer", "(I)L" + BB + ";", null, null);
            InsnList il = new InsnList();
            LabelNode alloc = new LabelNode();
            LabelNode ready = new LabelNode();
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, FOG, "OALGO_FOG_BUF", "L" + TL + ";"));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TL, "get", "()Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, BB));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFNULL, alloc));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BB, "capacity", "()I", false));
            il.add(new VarInsnNode(Opcodes.ILOAD, 0));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPLT, alloc));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BB, "clear", "()L" + BB + ";", false));
            il.add(new InsnNode(Opcodes.POP));
            il.add(new JumpInsnNode(Opcodes.GOTO, ready));
            il.add(alloc);
            il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{Opcodes.INTEGER, BB}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ILOAD, 0));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, BB, "allocateDirect", "(I)L" + BB + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, BO, "nativeOrder", "()L" + BO + ";", false));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BB, "order", "(L" + BO + ";)L" + BB + ";", false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 1));
            il.add(new FieldInsnNode(Opcodes.GETSTATIC, FOG, "OALGO_FOG_BUF", "L" + TL + ";"));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TL, "set", "(Ljava/lang/Object;)V", false));
            il.add(ready);
            il.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{Opcodes.INTEGER, BB}, 0, new Object[]{}));
            il.add(new VarInsnNode(Opcodes.ALOAD, 1));
            il.add(new InsnNode(Opcodes.ARETURN));
            h.instructions = il;
            cn.methods.add(h);
            changed = true;
        }
        MethodNode wfb = findMethod(cn, "writeFogBuffer", "(FFFFFFLjava/util/function/Supplier;)Lcom/mojang/renderpearl/api/buffers/GpuBuffer;");
        for (AbstractInsnNode n = wfb.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode && ((MethodInsnNode) n).owner.equals(BB) && ((MethodInsnNode) n).name.equals("allocateDirect")) {
                AbstractInsnNode n1 = n.getNext();
                AbstractInsnNode n2 = (n1 != null) ? n1.getNext() : null;
                if (n1 instanceof MethodInsnNode && ((MethodInsnNode) n1).name.equals("nativeOrder")
                    && n2 instanceof MethodInsnNode && ((MethodInsnNode) n2).name.equals("order")) {
                    wfb.instructions.insertBefore(n, new MethodInsnNode(Opcodes.INVOKESTATIC, FOG, "oalgo$fogBuffer", "(I)L" + BB + ";", false));
                    wfb.instructions.remove(n);
                    wfb.instructions.remove(n1);
                    wfb.instructions.remove(n2);
                    changed = true;
                    break;
                }
            }
        }
        return changed;
    }

    public static void main(String[] args) throws Exception {
        boolean apply = args[0].equals("--apply");
        Path dir = Paths.get(args[1]);
        boolean anyChanged = false;

        Path wPath = dir.resolve(WRAPPER + ".class");
        if (!Files.exists(wPath)) {
            anyChanged = true;
            if (apply) {
                Files.createDirectories(wPath.getParent());
                Files.write(wPath, emitNonClosingRenderPass());
            } else {
                emitNonClosingRenderPass();
            }
        }
        Path sPath = dir.resolve(SCRATCH + ".class");
        if (!Files.exists(sPath)) {
            anyChanged = true;
            if (apply) {
                Files.createDirectories(sPath.getParent());
                Files.write(sPath, emitTransformScratch());
            } else {
                emitTransformScratch();
            }
        }

        for (String rel : new String[]{COMPAT + ".class", FOG + ".class"}) {
            Path p = dir.resolve(rel);
            ClassNode cn = new ClassNode();
            new ClassReader(Files.readAllBytes(p)).accept(cn, ClassReader.EXPAND_FRAMES);
            boolean ch = rel.startsWith(COMPAT) ? patchCompat264(cn) : patchFogSettings(cn);
            if (ch) {
                anyChanged = true;
                ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                cn.accept(cw);
                byte[] out = cw.toByteArray();
                verifyClass(out, cn.name);
                if (apply) Files.write(p, out);
            }
        }
        System.out.println(anyChanged ? "CHANGED" : "CLEAN");
        if (!apply && anyChanged) System.exit(1);
    }
}
"""


def _run_asm(jar_path: Path, apply: bool) -> bool:
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath()
    with tempfile.TemporaryDirectory(prefix="oalgo_sky_rework_") as td:
        tdir = Path(td)
        src = tdir / "PatchSkyAestheticsRework.java"
        src.write_text(JAVA_HELPER, encoding="utf-8")
        subprocess.run([javac, "-cp", asm_cp, str(src)], check=True)
        classes_dir = tdir / "cls"
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            for rel in (COMPAT_CLS, FOG_CLS):
                if rel not in names:
                    raise RuntimeError(f"Missing {rel} in {jar_path}")
                out = classes_dir / rel
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_bytes(zf.read(rel))
            for opt in (WRAPPER_CLS, SCRATCH_CLS):
                if opt in names:
                    out = classes_dir / opt
                    out.parent.mkdir(parents=True, exist_ok=True)
                    out.write_bytes(zf.read(opt))
        cp = f"{tdir};{asm_cp}" if sys.platform == "win32" else f"{tdir}:{asm_cp}"
        mode = "--apply" if apply else "--check"
        proc = subprocess.run([java, "-cp", cp, "PatchSkyAestheticsRework", mode, str(classes_dir)], capture_output=True, text=True)
        if apply:
            if proc.returncode != 0:
                raise RuntimeError(f"ASM helper apply failed (rc={proc.returncode}):\n{proc.stdout}\n{proc.stderr}")
        elif proc.returncode not in (0, 1) or proc.stdout.strip() not in ("CLEAN", "CHANGED"):
            raise RuntimeError(f"ASM helper check failed (rc={proc.returncode}):\n{proc.stdout}\n{proc.stderr}")
        changed = proc.stdout.strip() == "CHANGED"
        if apply and changed:
            repl = {
                COMPAT_CLS: (classes_dir / COMPAT_CLS).read_bytes(),
                FOG_CLS: (classes_dir / FOG_CLS).read_bytes(),
                WRAPPER_CLS: (classes_dir / WRAPPER_CLS).read_bytes(),
                SCRATCH_CLS: (classes_dir / SCRATCH_CLS).read_bytes(),
                MARKER_ENTRY: MARKER_VALUE,
            }
            _rewrite_jar_atomic(jar_path, repl)
        return changed


def self_test(jar_path: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="oalgo_sky_st_") as td:
        tdir = Path(td)
        a = tdir / "a.jar"
        b = tdir / "b.jar"
        shutil.copy2(jar_path, a)
        shutil.copy2(jar_path, b)
        _run_asm(a, True)
        h1 = sha256_file(a)
        _run_asm(a, True)
        h2 = sha256_file(a)
        _run_asm(b, True)
        h3 = sha256_file(b)
        idem = h1 == h2
        det = h1 == h3
        neg = not _run_asm(a, False)
        with zipfile.ZipFile(a, "r") as zf:
            tz = zf.testzip()
            bad_jij = 0
            for n in zf.namelist():
                if n.startswith("META-INF/jarjar/") and n.endswith(".jar"):
                    if zf.getinfo(n).compress_type != zipfile.ZIP_STORED:
                        bad_jij += 1
        print(f"SELF_TEST IDEM={idem} DET={det} NEG={neg} testzip={tz} bad_jij={bad_jij}")
        if not (idem and det and neg and tz is None and bad_jij == 0):
            raise SystemExit(2)


def main() -> int:
    ap = argparse.ArgumentParser()
    mx = ap.add_mutually_exclusive_group(required=True)
    mx.add_argument("--check", action="store_true")
    mx.add_argument("--apply", action="store_true")
    mx.add_argument("--self-test", action="store_true")
    ap.add_argument("target", nargs="?", default=str(DEFAULT_JAR))
    args = ap.parse_args()
    jar = Path(args.target)
    if args.self_test:
        self_test(jar)
        return 0
    changed = _run_asm(jar, apply=args.apply)
    if args.check:
        print("PENDING" if changed else "PATCHED")
        return 1 if changed else 0
    print(f"{'APPLIED' if changed else 'UP_TO_DATE'} {jar.name} SHA256={sha256_file(jar)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
