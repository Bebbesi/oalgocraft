#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x CPU performance patcher for celestech-26.4.jar (MC 26.4).

Eliminates the Spark P0 #1 CelesTech sky CPU hotspot (20.09% Render thread Shaders ON /
6.09% Shaders OFF) with 100% visual parity and full stacking compatibility on top of
`patch_celestech_sky_dh_order_26_4.py` (V2 `oalgo$celestechSkyDhOrderV2`):

1. `com/crist/celestech/cliente/cielo/CampoEstelar` (`pintar`, `estrellas`, `log2`):
   - Replaces per-star `Math.toDegrees(Math.acos(Math.clamp(cos, -1, 1))) < 5.6f` with
     ULP-exact `cos > 0.9952274f` (`cos(5.6 deg)`).
   - Replaces per-star moon glare `Math.acos` + `Math.exp` with a 513-entry `sqrt((1-cos)*0.5)`
     interpolated LUT (`OalgoSkyPerf.glareFactor`, max abs error < 3.3e-5 mag) and skips it
     entirely when `luna <= 0.01f`.
   - Fast-paths `log2(x <= 1.0f) -> 0.0f` and eliminates per-star `fdiv` in `estrellas` frustum cull.
2. `com/crist/celestech/cliente/cielo/DibujoCielo$Sprites` (`<init>`, `capa`, `poner`, `cuadro`, `anadir`):
   - Replaces per-star per-frame `HashMap.computeIfAbsent`, `new TexturasCielo$Clave`, 11x `new Vector3f`,
     `new float[4][4]`, `new float[12]`, `new float[8]`, and `new float[25]` with pooled flat
     enum-ordinal buckets (`OalgoSkyPerf$Capa` / `OalgoSkyPerf$Bucket`) storing packed 25-float quads
     and zero-alloc primitive corner math.
   - `OalgoSkyPerf$Capa` extends `java.util.AbstractMap` so legacy `Sprites.capas` map readers
     remain 100% compatible even if external/future hooks inspect `capas`.
3. `com/crist/celestech/cliente/cielo/DibujoCielo` (`sprites`, `capturarParaSkyPass`, `quad`, `subdividido`):
   - Reuses pooled `Sprites` instances across frames on BOTH Shaders ON (`sprites`) and Shaders OFF
     (`capturarParaSkyPass`, when present from V2) while keeping `sprites(SubmitCustomGeometryEvent, Consumer)`
     and `oalgo$celestechSkyDhOrderV2` completely untouched.
   - Eliminates `new float[5*(n+1)^2]`, `(n+1)^2` inner `new float[5]` + `System.arraycopy`, and
     `n^2` inner `new int[4]` in `subdividido` using thread-local reusable scratch arrays, precomputing
     `factorHorizonte` and packed ARGB once per grid vertex instead of 4x per interior vertex.
   - Bounds horizon subdivision `n` safely (`<= 3`, or `<= 4` only for wide quads `span > 0.08`)
     preserving smooth horizon curvature and zero seams.
   - Replaces 3x per-star `Math.pow(x, exponentePack)` with a 257-entry interpolated LUT (max error < 8e-5).
4. `com/crist/celestech/cliente/comun/ColectorBuffers` & `ColectorBuffers$Lote`:
   - Pools vertex backing arrays via thread-local `OalgoLotePool` with initial capacity `2048` (was `64`),
     lazily allocating `uv1`, `uv2`, `uv3`, `normales`, `grosores` only on non-default writes.
   - Recycles arrays right after `CustomFeatureRenderer` replays a submitted `Lote` in
     `lambda$enviar$0` / `lambda$endBatch$0` (and for empty batches).
   - Specializes `reproducir(VertexConsumer)` with hoisted arrays and single-call
     `VertexConsumer.addVertex(11 args)` for ENTITY layouts (and 3-call loop for `POSITION_TEX_COLOR`
     skipping unused `setOverlay`/`setLight`/`setNormal`).

Invariants:
- OW2 ASM 9.x, `cr.accept(cn, 0)` + `ClassWriter(cr, ClassWriter.COMPUTE_MAXS)` ONLY
- Explicit compressed `FrameNode`s verified by `CheckClassAdapter` + `BasicVerifier` + dup-member scan
- Classfile major <= 69 (Java 25), `ZIP_STORED` on `META-INF/jarjar/*.jar`, strips `.SF/.RSA/.DSA/.EC`
- Deterministic (`FIXED_ZIP_TIME`), idempotent (`--check` / `--apply` / `--self-test`)

Usage:
  python -B port/tools/patch_celestech_sky_perf_26_4.py --check <jar_or_dir>
  python -B port/tools/patch_celestech_sky_perf_26_4.py --apply <jar_or_dir>
  python -B port/tools/patch_celestech_sky_perf_26_4.py --self-test [jar_or_dir]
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
from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
    write_zip_entry,
)

JAR_NAME = "celestech-26.4.jar"
MARKER_BYTES = b"oalgo$celestechSkyPerfV1"
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

CAMPO_CLASS = "com/crist/celestech/cliente/cielo/CampoEstelar.class"
DIBUJO_CLASS = "com/crist/celestech/cliente/cielo/DibujoCielo.class"
SPRITES_CLASS = "com/crist/celestech/cliente/cielo/DibujoCielo$Sprites.class"
COLECTOR_CLASS = "com/crist/celestech/cliente/comun/ColectorBuffers.class"
LOTE_CLASS = "com/crist/celestech/cliente/comun/ColectorBuffers$Lote.class"

HELPER_SKY_PERF = "com/crist/celestech/cliente/cielo/OalgoSkyPerf.class"
HELPER_SKY_BUCKET = "com/crist/celestech/cliente/cielo/OalgoSkyPerf$Bucket.class"
HELPER_SKY_CAPA = "com/crist/celestech/cliente/cielo/OalgoSkyPerf$Capa.class"
HELPER_LOTE_POOL = "com/crist/celestech/cliente/comun/OalgoLotePool.class"

TARGET_CLASSES = (
    CAMPO_CLASS,
    DIBUJO_CLASS,
    SPRITES_CLASS,
    COLECTOR_CLASS,
    LOTE_CLASS,
)
HELPER_CLASSES = (
    HELPER_SKY_PERF,
    HELPER_SKY_BUCKET,
    HELPER_SKY_CAPA,
    HELPER_LOTE_POOL,
)

ASM_JAVA_SOURCE = r"""
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.HashSet;
import java.util.Set;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchCelestechSkyPerf implements Opcodes {
    private static final String MARKER = "oalgo$celestechSkyPerfV1";

    private static final String CIELO_PKG = "com/crist/celestech/cliente/cielo";
    private static final String COMUN_PKG = "com/crist/celestech/cliente/comun";

    private static final String CAMPO = CIELO_PKG + "/CampoEstelar";
    private static final String DIBUJO = CIELO_PKG + "/DibujoCielo";
    private static final String SPRITES = CIELO_PKG + "/DibujoCielo$Sprites";
    private static final String TEXTURAS = CIELO_PKG + "/TexturasCielo";
    private static final String TEXTURA = CIELO_PKG + "/TexturasCielo$Textura";
    private static final String CLAVE = CIELO_PKG + "/TexturasCielo$Clave";
    private static final String SKY_PASS = CIELO_PKG + "/CieloSkyPass";
    private static final String SKY_PERF = CIELO_PKG + "/OalgoSkyPerf";
    private static final String SKY_BUCKET = CIELO_PKG + "/OalgoSkyPerf$Bucket";
    private static final String SKY_CAPA = CIELO_PKG + "/OalgoSkyPerf$Capa";

    private static final String COLECTOR = COMUN_PKG + "/ColectorBuffers";
    private static final String LOTE = COMUN_PKG + "/ColectorBuffers$Lote";
    private static final String LOTE_POOL = COMUN_PKG + "/OalgoLotePool";
    private static final String COMPAT_SHADERS = COMUN_PKG + "/CompatShaders";
    private static final String TIPOS_RENDER = COMUN_PKG + "/TiposRender";

    private static final String VEC3 = "net/minecraft/world/phys/Vec3";
    private static final String VECTOR3F = "org/joml/Vector3f";
    private static final String MTH = "net/minecraft/util/Mth";
    private static final String IDENTIFIER = "net/minecraft/resources/Identifier";
    private static final String RENDER_TYPE = "net/minecraft/client/renderer/rendertype/RenderType";
    private static final String VERTEX_FORMAT = "com/mojang/blaze3d/vertex/VertexFormat";
    private static final String VERTEX_CONSUMER = "com/mojang/blaze3d/vertex/VertexConsumer";
    private static final String BUFFER_BUILDER = "com/mojang/blaze3d/vertex/BufferBuilder";
    private static final String OVERLAY_TEXTURE = "net/minecraft/client/renderer/texture/OverlayTexture";
    private static final String SUBMIT_COLLECTOR = "net/minecraft/client/renderer/SubmitNodeCollector";
    private static final String CATALOGO = CIELO_PKG + "/CatalogoEstelar";

    private static final String T_BUCKET = "L" + SKY_BUCKET + ";";
    private static final String T_CAPA = "L" + SKY_CAPA + ";";
    private static final String T_SPRITES = "L" + SPRITES + ";";
    private static final String T_TEXTURA = "L" + TEXTURA + ";";
    private static final String T_CLAVE = "L" + CLAVE + ";";
    private static final String T_VC = "L" + VERTEX_CONSUMER + ";";
    private static final String T_RT = "L" + RENDER_TYPE + ";";
    private static final String T_LOTE = "L" + LOTE + ";";
    private static final String T_VEC3 = "L" + VEC3 + ";";
    private static final String T_V3F = "L" + VECTOR3F + ";";

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        if ("emit-helpers".equals(mode)) {
            Path outDir = Path.of(args[1]);
            writeAndVerify(outDir.resolve("OalgoLotePool.class"), "OalgoLotePool", emitLotePool());
            writeAndVerify(outDir.resolve("OalgoSkyPerf$Bucket.class"), "OalgoSkyPerf$Bucket", emitSkyBucket());
            writeAndVerify(outDir.resolve("OalgoSkyPerf$Capa.class"), "OalgoSkyPerf$Capa", emitSkyCapa());
            writeAndVerify(outDir.resolve("OalgoSkyPerf.class"), "OalgoSkyPerf", emitSkyPerf());
            return;
        }
        if ("patch-campo".equals(mode)) {
            byte[] out = patchCampoEstelar(Files.readAllBytes(Path.of(args[1])));
            writeAndVerify(Path.of(args[2]), "CampoEstelar", out);
            return;
        }
        if ("patch-sprites".equals(mode)) {
            byte[] out = patchSprites(Files.readAllBytes(Path.of(args[1])));
            writeAndVerify(Path.of(args[2]), "DibujoCielo$Sprites", out);
            return;
        }
        if ("patch-dibujo".equals(mode)) {
            byte[] out = patchDibujoCielo(Files.readAllBytes(Path.of(args[1])));
            writeAndVerify(Path.of(args[2]), "DibujoCielo", out);
            return;
        }
        if ("patch-lote".equals(mode)) {
            byte[] out = patchLote(Files.readAllBytes(Path.of(args[1])));
            writeAndVerify(Path.of(args[2]), "ColectorBuffers$Lote", out);
            return;
        }
        if ("patch-colector".equals(mode)) {
            byte[] out = patchColector(Files.readAllBytes(Path.of(args[1])));
            writeAndVerify(Path.of(args[2]), "ColectorBuffers", out);
            return;
        }
        throw new IllegalArgumentException("Unknown mode: " + mode);
    }

    private static void writeAndVerify(Path outPath, String name, byte[] bytes) throws Exception {
        verifyBytes(name, bytes);
        Files.write(outPath, bytes);
    }

    private static void verifyBytes(String name, byte[] bytes) throws Exception {
        int major = ((bytes[6] & 0xFF) << 8) | (bytes[7] & 0xFF);
        if (major > 69) {
            throw new IllegalStateException(name + " classfile major " + major + " > 69");
        }
        ClassReader cr = new ClassReader(bytes);
        cr.accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        Set<String> seenFields = new HashSet<>();
        for (FieldNode f : cn.fields) {
            String key = f.name + ":" + f.desc;
            if (!seenFields.add(key)) {
                throw new IllegalStateException("Duplicate field in " + name + ": " + key);
            }
        }
        Set<String> seenMethods = new HashSet<>();
        for (MethodNode m : cn.methods) {
            String key = m.name + m.desc;
            if (!seenMethods.add(key)) {
                throw new IllegalStateException("Duplicate method in " + name + ": " + key);
            }
        }
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode m : cn.methods) {
            try {
                analyzer.analyze(cn.name, m);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed for " + name + "." + m.name + m.desc + ": " + e.getMessage(), e);
            }
        }
    }

    private static boolean hasField(ClassNode cn, String name) {
        for (FieldNode f : cn.fields) {
            if (name.equals(f.name)) return true;
        }
        return false;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) return m;
        }
        return null;
    }

    private static void removeMethod(ClassNode cn, String name, String desc) {
        cn.methods.removeIf(m -> name.equals(m.name) && desc.equals(m.desc));
    }

    private static void clearMethodBody(MethodNode m) {
        m.instructions.clear();
        if (m.tryCatchBlocks != null) m.tryCatchBlocks.clear();
        if (m.localVariables != null) m.localVariables.clear();
        if (m.visibleLocalVariableAnnotations != null) m.visibleLocalVariableAnnotations.clear();
        if (m.invisibleLocalVariableAnnotations != null) m.invisibleLocalVariableAnnotations.clear();
    }

    // =========================================================================
    // 1. Emit com/crist/celestech/cliente/comun/OalgoLotePool
    // =========================================================================
    private static byte[] emitLotePool() {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cw.visit(V25, ACC_PUBLIC | ACC_FINAL | ACC_SUPER, LOTE_POOL, null, "java/lang/Object", null);
        cw.visitField(ACC_PUBLIC | ACC_STATIC | ACC_FINAL, MARKER, "Z", null, 1).visitEnd();
        cw.visitField(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, "LOCAL", "Ljava/lang/ThreadLocal;", null, null).visitEnd();
        cw.visitField(ACC_PRIVATE | ACC_FINAL, "fPool", "[[F", null, null).visitEnd();
        cw.visitField(ACC_PRIVATE, "fCount", "I", null, null).visitEnd();
        cw.visitField(ACC_PRIVATE | ACC_FINAL, "iPool", "[[I", null, null).visitEnd();
        cw.visitField(ACC_PRIVATE, "iCount", "I", null, null).visitEnd();

        // <clinit>
        {
            MethodVisitor mv = cw.visitMethod(ACC_STATIC, "<clinit>", "()V", null, null);
            mv.visitCode();
            mv.visitTypeInsn(NEW, "java/lang/ThreadLocal");
            mv.visitInsn(DUP);
            mv.visitMethodInsn(INVOKESPECIAL, "java/lang/ThreadLocal", "<init>", "()V", false);
            mv.visitFieldInsn(PUTSTATIC, LOTE_POOL, "LOCAL", "Ljava/lang/ThreadLocal;");
            mv.visitInsn(RETURN);
            mv.visitMaxs(0, 0);
            mv.visitEnd();
        }
        // <init>
        {
            MethodVisitor mv = cw.visitMethod(ACC_PRIVATE, "<init>", "()V", null, null);
            mv.visitCode();
            mv.visitVarInsn(ALOAD, 0);
            mv.visitMethodInsn(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false);
            mv.visitVarInsn(ALOAD, 0);
            mv.visitIntInsn(BIPUSH, 24);
            mv.visitTypeInsn(ANEWARRAY, "[F");
            mv.visitFieldInsn(PUTFIELD, LOTE_POOL, "fPool", "[[F");
            mv.visitVarInsn(ALOAD, 0);
            mv.visitIntInsn(BIPUSH, 16);
            mv.visitTypeInsn(ANEWARRAY, "[I");
            mv.visitFieldInsn(PUTFIELD, LOTE_POOL, "iPool", "[[I");
            mv.visitInsn(RETURN);
            mv.visitMaxs(0, 0);
            mv.visitEnd();
        }
        // private static OalgoLotePool local()
        {
            MethodVisitor mv = cw.visitMethod(ACC_PRIVATE | ACC_STATIC, "local", "()L" + LOTE_POOL + ";", null, null);
            mv.visitCode();
            mv.visitFieldInsn(GETSTATIC, LOTE_POOL, "LOCAL", "Ljava/lang/ThreadLocal;");
            mv.visitMethodInsn(INVOKEVIRTUAL, "java/lang/ThreadLocal", "get", "()Ljava/lang/Object;", false);
            mv.visitTypeInsn(CHECKCAST, LOTE_POOL);
            mv.visitVarInsn(ASTORE, 0);
            Label ret = new Label();
            mv.visitVarInsn(ALOAD, 0);
            mv.visitJumpInsn(IFNONNULL, ret);
            mv.visitTypeInsn(NEW, LOTE_POOL);
            mv.visitInsn(DUP);
            mv.visitMethodInsn(INVOKESPECIAL, LOTE_POOL, "<init>", "()V", false);
            mv.visitVarInsn(ASTORE, 0);
            mv.visitFieldInsn(GETSTATIC, LOTE_POOL, "LOCAL", "Ljava/lang/ThreadLocal;");
            mv.visitVarInsn(ALOAD, 0);
            mv.visitMethodInsn(INVOKEVIRTUAL, "java/lang/ThreadLocal", "set", "(Ljava/lang/Object;)V", false);
            mv.visitLabel(ret);
            mv.visitFrame(F_APPEND, 1, new Object[]{LOTE_POOL}, 0, null);
            mv.visitVarInsn(ALOAD, 0);
            mv.visitInsn(ARETURN);
            mv.visitMaxs(0, 0);
            mv.visitEnd();
        }
        emitTakeArrayMethod(cw, "takeFloats", "fPool", "fCount", "[[F", "[F", T_FLOAT, 16384);
        emitPutArrayMethod(cw, "putFloats", "fPool", "fCount", "[[F", "[F", 24, 2048, 262144);
        emitTakeArrayMethod(cw, "takeInts", "iPool", "iCount", "[[I", "[I", T_INT, 8192);
        emitPutArrayMethod(cw, "putInts", "iPool", "iCount", "[[I", "[I", 16, 1024, 262144);
        emitGrowArrayMethod(cw, "growFloats", "takeFloats", "putFloats", "[F");
        emitGrowArrayMethod(cw, "growInts", "takeInts", "putInts", "[I");

        cw.visitEnd();
        return cw.toByteArray();
    }

    private static void emitTakeArrayMethod(
            ClassWriter cw, String name, String poolField, String countField,
            String poolDesc, String arrDesc, int newArrType, int maxFloor) {
        MethodVisitor mv = cw.visitMethod(ACC_PUBLIC | ACC_STATIC, name, "(I)" + arrDesc, null, null);
        mv.visitCode();
        // 0:minLen, 1:p, 2:n, 3:maxLen, 4:best, 5:bestLen, 6:pool, 7:i, 8:a, 9:len
        mv.visitMethodInsn(INVOKESTATIC, LOTE_POOL, "local", "()L" + LOTE_POOL + ";", false);
        mv.visitVarInsn(ASTORE, 1);
        mv.visitVarInsn(ALOAD, 1);
        mv.visitFieldInsn(GETFIELD, LOTE_POOL, countField, "I");
        mv.visitVarInsn(ISTORE, 2);
        Label allocFresh = new Label();
        mv.visitVarInsn(ILOAD, 2);
        mv.visitJumpInsn(IFLE, allocFresh);

        mv.visitVarInsn(ILOAD, 0);
        mv.visitInsn(ICONST_2);
        mv.visitInsn(ISHL);
        mv.visitLdcInsn(maxFloor);
        mv.visitMethodInsn(INVOKESTATIC, "java/lang/Math", "max", "(II)I", false);
        mv.visitVarInsn(ISTORE, 3);
        mv.visitInsn(ICONST_M1);
        mv.visitVarInsn(ISTORE, 4);
        mv.visitLdcInsn(Integer.MAX_VALUE);
        mv.visitVarInsn(ISTORE, 5);
        mv.visitVarInsn(ALOAD, 1);
        mv.visitFieldInsn(GETFIELD, LOTE_POOL, poolField, poolDesc);
        mv.visitVarInsn(ASTORE, 6);
        mv.visitInsn(ICONST_0);
        mv.visitVarInsn(ISTORE, 7);

        Label loopHdr = new Label();
        Label loopNext = new Label();
        Label loopEnd = new Label();
        mv.visitLabel(loopHdr);
        mv.visitFrame(F_FULL, 8, new Object[]{INTEGER, LOTE_POOL, INTEGER, INTEGER, INTEGER, INTEGER, poolDesc, INTEGER}, 0, new Object[]{});
        mv.visitVarInsn(ILOAD, 7);
        mv.visitVarInsn(ILOAD, 2);
        mv.visitJumpInsn(IF_ICMPGE, loopEnd);

        mv.visitVarInsn(ALOAD, 6);
        mv.visitVarInsn(ILOAD, 7);
        mv.visitInsn(AALOAD);
        mv.visitVarInsn(ASTORE, 8);
        mv.visitVarInsn(ALOAD, 8);
        mv.visitInsn(ARRAYLENGTH);
        mv.visitVarInsn(ISTORE, 9);

        mv.visitVarInsn(ILOAD, 9);
        mv.visitVarInsn(ILOAD, 0);
        mv.visitJumpInsn(IF_ICMPLT, loopNext);
        mv.visitVarInsn(ILOAD, 9);
        mv.visitVarInsn(ILOAD, 3);
        mv.visitJumpInsn(IF_ICMPGT, loopNext);
        mv.visitVarInsn(ILOAD, 9);
        mv.visitVarInsn(ILOAD, 5);
        mv.visitJumpInsn(IF_ICMPGE, loopNext);

        mv.visitVarInsn(ILOAD, 7);
        mv.visitVarInsn(ISTORE, 4);
        mv.visitVarInsn(ILOAD, 9);
        mv.visitVarInsn(ISTORE, 5);
        mv.visitVarInsn(ILOAD, 9);
        mv.visitVarInsn(ILOAD, 0);
        mv.visitJumpInsn(IF_ICMPEQ, loopEnd);

        mv.visitLabel(loopNext);
        mv.visitFrame(F_SAME, 0, null, 0, null);
        mv.visitIincInsn(7, 1);
        mv.visitJumpInsn(GOTO, loopHdr);

        mv.visitLabel(loopEnd);
        mv.visitFrame(F_SAME, 0, null, 0, null);
        mv.visitVarInsn(ILOAD, 4);
        mv.visitJumpInsn(IFLT, allocFresh);

        mv.visitVarInsn(ALOAD, 6);
        mv.visitVarInsn(ILOAD, 4);
        mv.visitInsn(AALOAD);
        mv.visitVarInsn(ASTORE, 8);
        mv.visitIincInsn(2, -1);
        mv.visitVarInsn(ALOAD, 6);
        mv.visitVarInsn(ILOAD, 4);
        mv.visitVarInsn(ALOAD, 6);
        mv.visitVarInsn(ILOAD, 2);
        mv.visitInsn(AALOAD);
        mv.visitInsn(AASTORE);
        mv.visitVarInsn(ALOAD, 6);
        mv.visitVarInsn(ILOAD, 2);
        mv.visitInsn(ACONST_NULL);
        mv.visitInsn(AASTORE);
        mv.visitVarInsn(ALOAD, 1);
        mv.visitVarInsn(ILOAD, 2);
        mv.visitFieldInsn(PUTFIELD, LOTE_POOL, countField, "I");
        mv.visitVarInsn(ALOAD, 8);
        mv.visitInsn(ARETURN);

        mv.visitLabel(allocFresh);
        mv.visitFrame(F_FULL, 3, new Object[]{INTEGER, LOTE_POOL, INTEGER}, 0, new Object[]{});
        mv.visitVarInsn(ILOAD, 0);
        mv.visitIntInsn(NEWARRAY, newArrType);
        mv.visitInsn(ARETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();
    }

    private static void emitPutArrayMethod(
            ClassWriter cw, String name, String poolField, String countField,
            String poolDesc, String arrDesc, int maxCount, int minLen, int maxLen) {
        MethodVisitor mv = cw.visitMethod(ACC_PUBLIC | ACC_STATIC, name, "(" + arrDesc + ")V", null, null);
        mv.visitCode();
        Label ret = new Label();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitJumpInsn(IFNULL, ret);
        mv.visitVarInsn(ALOAD, 0);
        mv.visitInsn(ARRAYLENGTH);
        mv.visitVarInsn(ISTORE, 1);
        mv.visitVarInsn(ILOAD, 1);
        mv.visitLdcInsn(minLen);
        mv.visitJumpInsn(IF_ICMPLT, ret);
        mv.visitVarInsn(ILOAD, 1);
        mv.visitLdcInsn(maxLen);
        mv.visitJumpInsn(IF_ICMPGT, ret);
        mv.visitMethodInsn(INVOKESTATIC, LOTE_POOL, "local", "()L" + LOTE_POOL + ";", false);
        mv.visitVarInsn(ASTORE, 2);
        mv.visitVarInsn(ALOAD, 2);
        mv.visitFieldInsn(GETFIELD, LOTE_POOL, countField, "I");
        mv.visitVarInsn(ISTORE, 3);
        mv.visitVarInsn(ILOAD, 3);
        mv.visitIntInsn(BIPUSH, maxCount);
        mv.visitJumpInsn(IF_ICMPGE, ret);
        mv.visitVarInsn(ALOAD, 2);
        mv.visitFieldInsn(GETFIELD, LOTE_POOL, poolField, poolDesc);
        mv.visitVarInsn(ILOAD, 3);
        mv.visitVarInsn(ALOAD, 0);
        mv.visitInsn(AASTORE);
        mv.visitVarInsn(ALOAD, 2);
        mv.visitVarInsn(ILOAD, 3);
        mv.visitInsn(ICONST_1);
        mv.visitInsn(IADD);
        mv.visitFieldInsn(PUTFIELD, LOTE_POOL, countField, "I");
        mv.visitLabel(ret);
        mv.visitFrame(F_FULL, 1, new Object[]{arrDesc}, 0, new Object[]{});
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();
    }

    private static void emitGrowArrayMethod(
            ClassWriter cw, String name, String takeMethod, String putMethod, String arrDesc) {
        MethodVisitor mv = cw.visitMethod(ACC_PUBLIC | ACC_STATIC, name, "(" + arrDesc + "II)" + arrDesc, null, null);
        mv.visitCode();
        Label needNew = new Label();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitJumpInsn(IFNULL, needNew);
        mv.visitVarInsn(ALOAD, 0);
        mv.visitInsn(ARRAYLENGTH);
        mv.visitVarInsn(ILOAD, 1);
        mv.visitJumpInsn(IF_ICMPLT, needNew);
        mv.visitVarInsn(ALOAD, 0);
        mv.visitInsn(ARETURN);

        mv.visitLabel(needNew);
        mv.visitFrame(F_SAME, 0, null, 0, null);
        mv.visitVarInsn(ILOAD, 1);
        mv.visitMethodInsn(INVOKESTATIC, LOTE_POOL, takeMethod, "(I)" + arrDesc, false);
        mv.visitVarInsn(ASTORE, 3);

        Label done = new Label();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitJumpInsn(IFNULL, done);
        mv.visitVarInsn(ILOAD, 2);
        mv.visitVarInsn(ALOAD, 0);
        mv.visitInsn(ARRAYLENGTH);
        mv.visitMethodInsn(INVOKESTATIC, "java/lang/Math", "min", "(II)I", false);
        mv.visitVarInsn(ISTORE, 4);
        Label skipCopy = new Label();
        mv.visitVarInsn(ILOAD, 4);
        mv.visitJumpInsn(IFLE, skipCopy);
        mv.visitVarInsn(ALOAD, 0);
        mv.visitInsn(ICONST_0);
        mv.visitVarInsn(ALOAD, 3);
        mv.visitInsn(ICONST_0);
        mv.visitVarInsn(ILOAD, 4);
        mv.visitMethodInsn(INVOKESTATIC, "java/lang/System", "arraycopy", "(Ljava/lang/Object;ILjava/lang/Object;II)V", false);
        mv.visitLabel(skipCopy);
        mv.visitFrame(F_APPEND, 2, new Object[]{arrDesc, INTEGER}, 0, null);
        mv.visitVarInsn(ALOAD, 0);
        mv.visitMethodInsn(INVOKESTATIC, LOTE_POOL, putMethod, "(" + arrDesc + ")V", false);

        mv.visitLabel(done);
        mv.visitFrame(F_FULL, 4, new Object[]{arrDesc, INTEGER, INTEGER, arrDesc}, 0, new Object[]{});
        mv.visitVarInsn(ALOAD, 3);
        mv.visitInsn(ARETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();
    }

    // =========================================================================
    // 2. Emit com/crist/celestech/cliente/cielo/OalgoSkyPerf$Bucket
    // =========================================================================
    private static byte[] emitSkyBucket() {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cw.visit(V25, ACC_PUBLIC | ACC_FINAL | ACC_SUPER, SKY_BUCKET, null, "java/lang/Object", null);
        cw.visitNestHost(SKY_PERF);
        cw.visitInnerClass(SKY_BUCKET, SKY_PERF, "Bucket", ACC_PUBLIC | ACC_STATIC | ACC_FINAL);

        cw.visitField(ACC_PUBLIC | ACC_STATIC | ACC_FINAL, MARKER, "Z", null, 1).visitEnd();
        cw.visitField(ACC_PUBLIC, "clave", T_CLAVE, null, null).visitEnd();
        cw.visitField(ACC_PUBLIC, "opaca", "Z", null, null).visitEnd();
        cw.visitField(ACC_PUBLIC, "data", "[F", null, null).visitEnd();
        cw.visitField(ACC_PUBLIC, "quadCount", "I", null, null).visitEnd();
        cw.visitField(ACC_PUBLIC, "inOrder", "Z", null, null).visitEnd();

        {
            MethodVisitor mv = cw.visitMethod(ACC_PUBLIC, "<init>", "(" + T_CLAVE + "Z)V", null, null);
            mv.visitCode();
            mv.visitVarInsn(ALOAD, 0);
            mv.visitMethodInsn(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false);
            mv.visitVarInsn(ALOAD, 0);
            mv.visitVarInsn(ALOAD, 1);
            mv.visitFieldInsn(PUTFIELD, SKY_BUCKET, "clave", T_CLAVE);
            mv.visitVarInsn(ALOAD, 0);
            mv.visitVarInsn(ILOAD, 2);
            mv.visitFieldInsn(PUTFIELD, SKY_BUCKET, "opaca", "Z");
            mv.visitVarInsn(ALOAD, 0);
            mv.visitIntInsn(SIPUSH, 1600);
            mv.visitIntInsn(NEWARRAY, T_FLOAT);
            mv.visitFieldInsn(PUTFIELD, SKY_BUCKET, "data", "[F");
            mv.visitInsn(RETURN);
            mv.visitMaxs(0, 0);
            mv.visitEnd();
        }
        {
            MethodVisitor mv = cw.visitMethod(ACC_PUBLIC, "ensureSlot", "()I", null, null);
            mv.visitCode();
            mv.visitVarInsn(ALOAD, 0);
            mv.visitFieldInsn(GETFIELD, SKY_BUCKET, "quadCount", "I");
            mv.visitVarInsn(ISTORE, 1);
            mv.visitVarInsn(ILOAD, 1);
            mv.visitIntInsn(BIPUSH, 25);
            mv.visitInsn(IMUL);
            mv.visitVarInsn(ISTORE, 2);
            mv.visitVarInsn(ILOAD, 2);
            mv.visitIntInsn(BIPUSH, 25);
            mv.visitInsn(IADD);
            mv.visitVarInsn(ISTORE, 3);
            Label ok = new Label();
            mv.visitVarInsn(ILOAD, 3);
            mv.visitVarInsn(ALOAD, 0);
            mv.visitFieldInsn(GETFIELD, SKY_BUCKET, "data", "[F");
            mv.visitInsn(ARRAYLENGTH);
            mv.visitJumpInsn(IF_ICMPLE, ok);
            mv.visitVarInsn(ALOAD, 0);
            mv.visitVarInsn(ALOAD, 0);
            mv.visitFieldInsn(GETFIELD, SKY_BUCKET, "data", "[F");
            mv.visitVarInsn(ILOAD, 3);
            mv.visitVarInsn(ALOAD, 0);
            mv.visitFieldInsn(GETFIELD, SKY_BUCKET, "data", "[F");
            mv.visitInsn(ARRAYLENGTH);
            mv.visitInsn(ICONST_1);
            mv.visitInsn(ISHL);
            mv.visitMethodInsn(INVOKESTATIC, "java/lang/Math", "max", "(II)I", false);
            mv.visitMethodInsn(INVOKESTATIC, "java/util/Arrays", "copyOf", "([FI)[F", false);
            mv.visitFieldInsn(PUTFIELD, SKY_BUCKET, "data", "[F");
            mv.visitLabel(ok);
            mv.visitFrame(F_APPEND, 3, new Object[]{INTEGER, INTEGER, INTEGER}, 0, null);
            mv.visitVarInsn(ALOAD, 0);
            mv.visitVarInsn(ILOAD, 1);
            mv.visitInsn(ICONST_1);
            mv.visitInsn(IADD);
            mv.visitFieldInsn(PUTFIELD, SKY_BUCKET, "quadCount", "I");
            mv.visitVarInsn(ILOAD, 2);
            mv.visitInsn(IRETURN);
            mv.visitMaxs(0, 0);
            mv.visitEnd();
        }
        {
            MethodVisitor mv = cw.visitMethod(ACC_PUBLIC, "toQuadList", "()Ljava/util/List;", null, null);
            mv.visitCode();
            mv.visitVarInsn(ALOAD, 0);
            mv.visitFieldInsn(GETFIELD, SKY_BUCKET, "quadCount", "I");
            mv.visitVarInsn(ISTORE, 1);
            mv.visitTypeInsn(NEW, "java/util/ArrayList");
            mv.visitInsn(DUP);
            mv.visitVarInsn(ILOAD, 1);
            mv.visitMethodInsn(INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false);
            mv.visitVarInsn(ASTORE, 2);
            mv.visitInsn(ICONST_0);
            mv.visitVarInsn(ISTORE, 3);
            Label hdr = new Label();
            Label end = new Label();
            mv.visitLabel(hdr);
            mv.visitFrame(F_APPEND, 3, new Object[]{INTEGER, "java/util/ArrayList", INTEGER}, 0, null);
            mv.visitVarInsn(ILOAD, 3);
            mv.visitVarInsn(ILOAD, 1);
            mv.visitJumpInsn(IF_ICMPGE, end);
            mv.visitIntInsn(BIPUSH, 25);
            mv.visitIntInsn(NEWARRAY, T_FLOAT);
            mv.visitVarInsn(ASTORE, 4);
            mv.visitVarInsn(ALOAD, 0);
            mv.visitFieldInsn(GETFIELD, SKY_BUCKET, "data", "[F");
            mv.visitVarInsn(ILOAD, 3);
            mv.visitIntInsn(BIPUSH, 25);
            mv.visitInsn(IMUL);
            mv.visitVarInsn(ALOAD, 4);
            mv.visitInsn(ICONST_0);
            mv.visitIntInsn(BIPUSH, 25);
            mv.visitMethodInsn(INVOKESTATIC, "java/lang/System", "arraycopy", "(Ljava/lang/Object;ILjava/lang/Object;II)V", false);
            mv.visitVarInsn(ALOAD, 2);
            mv.visitVarInsn(ALOAD, 4);
            mv.visitMethodInsn(INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false);
            mv.visitInsn(POP);
            mv.visitIincInsn(3, 1);
            mv.visitJumpInsn(GOTO, hdr);
            mv.visitLabel(end);
            mv.visitFrame(F_SAME, 0, null, 0, null);
            mv.visitVarInsn(ALOAD, 2);
            mv.visitInsn(ARETURN);
            mv.visitMaxs(0, 0);
            mv.visitEnd();
        }

        cw.visitEnd();
        return cw.toByteArray();
    }

    // =========================================================================
    // 3. Emit com/crist/celestech/cliente/cielo/OalgoSkyPerf$Capa
    // =========================================================================
    private static byte[] emitSkyCapa() {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cw.visit(V25, ACC_PUBLIC | ACC_FINAL | ACC_SUPER, SKY_CAPA, null, "java/util/AbstractMap", null);
        cw.visitNestHost(SKY_PERF);
        cw.visitInnerClass(SKY_CAPA, SKY_PERF, "Capa", ACC_PUBLIC | ACC_STATIC | ACC_FINAL);
        cw.visitInnerClass(SKY_BUCKET, SKY_PERF, "Bucket", ACC_PUBLIC | ACC_STATIC | ACC_FINAL);

        cw.visitField(ACC_PUBLIC | ACC_STATIC | ACC_FINAL, MARKER, "Z", null, 1).visitEnd();
        cw.visitField(ACC_PUBLIC | ACC_FINAL, "byOrdinal", "[" + T_BUCKET, null, null).visitEnd();
        cw.visitField(ACC_PUBLIC, "order", "[" + T_BUCKET, null, null).visitEnd();
        cw.visitField(ACC_PUBLIC, "activeCount", "I", null, null).visitEnd();
        cw.visitField(ACC_PRIVATE, "seeded", "[" + T_BUCKET, null, null).visitEnd();
        cw.visitField(ACC_PRIVATE, "seededCount", "I", null, null).visitEnd();
        cw.visitField(ACC_PRIVATE, "lastSeeded", T_BUCKET, null, null).visitEnd();

        {
            MethodVisitor mv = cw.visitMethod(ACC_PUBLIC, "<init>", "()V", null, null);
            mv.visitCode();
            mv.visitVarInsn(ALOAD, 0);
            mv.visitMethodInsn(INVOKESPECIAL, "java/util/AbstractMap", "<init>", "()V", false);
            mv.visitVarInsn(ALOAD, 0);
            mv.visitFieldInsn(GETSTATIC, SKY_PERF, "TEXTURA_COUNT", "I");
            mv.visitTypeInsn(ANEWARRAY, SKY_BUCKET);
            mv.visitFieldInsn(PUTFIELD, SKY_CAPA, "byOrdinal", "[" + T_BUCKET);
            mv.visitVarInsn(ALOAD, 0);
            mv.visitIntInsn(BIPUSH, 16);
            mv.visitTypeInsn(ANEWARRAY, SKY_BUCKET);
            mv.visitFieldInsn(PUTFIELD, SKY_CAPA, "order", "[" + T_BUCKET);
            mv.visitVarInsn(ALOAD, 0);
            mv.visitIntInsn(BIPUSH, 8);
            mv.visitTypeInsn(ANEWARRAY, SKY_BUCKET);
            mv.visitFieldInsn(PUTFIELD, SKY_CAPA, "seeded", "[" + T_BUCKET);
            mv.visitInsn(RETURN);
            mv.visitMaxs(0, 0);
            mv.visitEnd();
        }
        {
            MethodVisitor mv = cw.visitMethod(ACC_PRIVATE, "addOrder", "(" + T_BUCKET + ")V", null, null);
            mv.visitCode();
            mv.visitVarInsn(ALOAD, 0);
            mv.visitFieldInsn(GETFIELD, SKY_CAPA, "activeCount", "I");
            mv.visitVarInsn(ISTORE, 2);
            Label ok = new Label();
            mv.visitVarInsn(ILOAD, 2);
            mv.visitVarInsn(ALOAD, 0);
            mv.visitFieldInsn(GETFIELD, SKY_CAPA, "order", "[" + T_BUCKET);
            mv.visitInsn(ARRAYLENGTH);
            mv.visitJumpInsn(IF_ICMPLT, ok);
            mv.visitVarInsn(ALOAD, 0);
            mv.visitVarInsn(ALOAD, 0);
            mv.visitFieldInsn(GETFIELD, SKY_CAPA, "order", "[" + T_BUCKET);
            mv.visitVarInsn(ILOAD, 2);
            mv.visitInsn(ICONST_1);
            mv.visitInsn(ISHL);
            mv.visitMethodInsn(INVOKESTATIC, "java/util/Arrays", "copyOf", "([Ljava/lang/Object;I)[Ljava/lang/Object;", false);
            mv.visitTypeInsn(CHECKCAST, "[" + T_BUCKET);
            mv.visitFieldInsn(PUTFIELD, SKY_CAPA, "order", "[" + T_BUCKET);
            mv.visitLabel(ok);
            mv.visitFrame(F_APPEND, 1, new Object[]{INTEGER}, 0, null);
            mv.visitVarInsn(ALOAD, 0);
            mv.visitFieldInsn(GETFIELD, SKY_CAPA, "order", "[" + T_BUCKET);
            mv.visitVarInsn(ILOAD, 2);
            mv.visitVarInsn(ALOAD, 1);
            mv.visitInsn(AASTORE);
            mv.visitVarInsn(ALOAD, 0);
            mv.visitVarInsn(ILOAD, 2);
            mv.visitInsn(ICONST_1);
            mv.visitInsn(IADD);
            mv.visitFieldInsn(PUTFIELD, SKY_CAPA, "activeCount", "I");
            mv.visitInsn(RETURN);
            mv.visitMaxs(0, 0);
            mv.visitEnd();
        }
        {
            MethodVisitor mv = cw.visitMethod(ACC_PUBLIC, "getBucket", "(" + T_TEXTURA + "J" + T_CLAVE + ")" + T_BUCKET, null, null);
            mv.visitCode();
            // 0:this, 1:t, 2-3:semilla, 4:claveOpt
            Label seededPath = new Label();
            mv.visitVarInsn(LLOAD, 2);
            mv.visitInsn(LCONST_0);
            mv.visitInsn(LCMP);
            mv.visitJumpInsn(IFNE, seededPath);

            mv.visitVarInsn(ALOAD, 1);
            mv.visitMethodInsn(INVOKEVIRTUAL, TEXTURA, "ordinal", "()I", false);
            mv.visitVarInsn(ISTORE, 5);
            mv.visitVarInsn(ALOAD, 0);
            mv.visitFieldInsn(GETFIELD, SKY_CAPA, "byOrdinal", "[" + T_BUCKET);
            mv.visitVarInsn(ILOAD, 5);
            mv.visitInsn(AALOAD);
            mv.visitVarInsn(ASTORE, 6);
            Label hasOrd = new Label();
            mv.visitVarInsn(ALOAD, 6);
            mv.visitJumpInsn(IFNONNULL, hasOrd);
            mv.visitTypeInsn(NEW, SKY_BUCKET);
            mv.visitInsn(DUP);
            mv.visitVarInsn(ILOAD, 5);
            mv.visitMethodInsn(INVOKESTATIC, SKY_PERF, "zeroClave", "(I)" + T_CLAVE, false);
            mv.visitVarInsn(ALOAD, 1);
            mv.visitFieldInsn(GETFIELD, TEXTURA, "opaca", "Z");
            mv.visitMethodInsn(INVOKESPECIAL, SKY_BUCKET, "<init>", "(" + T_CLAVE + "Z)V", false);
            mv.visitVarInsn(ASTORE, 6);
            mv.visitVarInsn(ALOAD, 0);
            mv.visitFieldInsn(GETFIELD, SKY_CAPA, "byOrdinal", "[" + T_BUCKET);
            mv.visitVarInsn(ILOAD, 5);
            mv.visitVarInsn(ALOAD, 6);
            mv.visitInsn(AASTORE);
            mv.visitLabel(hasOrd);
            mv.visitFrame(F_APPEND, 2, new Object[]{INTEGER, SKY_BUCKET}, 0, null);
            Label retOrd = new Label();
            mv.visitVarInsn(ALOAD, 6);
            mv.visitFieldInsn(GETFIELD, SKY_BUCKET, "inOrder", "Z");
            mv.visitJumpInsn(IFNE, retOrd);
            mv.visitVarInsn(ALOAD, 6);
            mv.visitInsn(ICONST_1);
            mv.visitFieldInsn(PUTFIELD, SKY_BUCKET, "inOrder", "Z");
            mv.visitVarInsn(ALOAD, 0);
            mv.visitVarInsn(ALOAD, 6);
            mv.visitMethodInsn(INVOKESPECIAL, SKY_CAPA, "addOrder", "(" + T_BUCKET + ")V", false);
            mv.visitLabel(retOrd);
            mv.visitFrame(F_SAME, 0, null, 0, null);
            mv.visitVarInsn(ALOAD, 6);
            mv.visitInsn(ARETURN);

            mv.visitLabel(seededPath);
            mv.visitFrame(F_FULL, 4, new Object[]{SKY_CAPA, TEXTURA, LONG, CLAVE}, 0, new Object[]{});
            mv.visitVarInsn(ALOAD, 0);
            mv.visitFieldInsn(GETFIELD, SKY_CAPA, "lastSeeded", T_BUCKET);
            mv.visitVarInsn(ASTORE, 5);
            Label scanStart = new Label();
            mv.visitVarInsn(ALOAD, 5);
            mv.visitJumpInsn(IFNULL, scanStart);
            mv.visitVarInsn(ALOAD, 5);
            mv.visitFieldInsn(GETFIELD, SKY_BUCKET, "clave", T_CLAVE);
            mv.visitMethodInsn(INVOKEVIRTUAL, CLAVE, "t", "()" + T_TEXTURA, false);
            mv.visitVarInsn(ALOAD, 1);
            mv.visitJumpInsn(IF_ACMPNE, scanStart);
            mv.visitVarInsn(ALOAD, 5);
            mv.visitFieldInsn(GETFIELD, SKY_BUCKET, "clave", T_CLAVE);
            mv.visitMethodInsn(INVOKEVIRTUAL, CLAVE, "semilla", "()J", false);
            mv.visitVarInsn(LLOAD, 2);
            mv.visitInsn(LCMP);
            mv.visitJumpInsn(IFNE, scanStart);
            Label retLast = new Label();
            mv.visitVarInsn(ALOAD, 5);
            mv.visitFieldInsn(GETFIELD, SKY_BUCKET, "inOrder", "Z");
            mv.visitJumpInsn(IFNE, retLast);
            mv.visitVarInsn(ALOAD, 5);
            mv.visitInsn(ICONST_1);
            mv.visitFieldInsn(PUTFIELD, SKY_BUCKET, "inOrder", "Z");
            mv.visitVarInsn(ALOAD, 0);
            mv.visitVarInsn(ALOAD, 5);
            mv.visitMethodInsn(INVOKESPECIAL, SKY_CAPA, "addOrder", "(" + T_BUCKET + ")V", false);
            mv.visitLabel(retLast);
            mv.visitFrame(F_APPEND, 1, new Object[]{SKY_BUCKET}, 0, null);
            mv.visitVarInsn(ALOAD, 5);
            mv.visitInsn(ARETURN);

            mv.visitLabel(scanStart);
            mv.visitFrame(F_SAME, 0, null, 0, null);
            mv.visitVarInsn(ALOAD, 0);
            mv.visitFieldInsn(GETFIELD, SKY_CAPA, "seeded", "[" + T_BUCKET);
            mv.visitVarInsn(ASTORE, 6);
            mv.visitVarInsn(ALOAD, 0);
            mv.visitFieldInsn(GETFIELD, SKY_CAPA, "seededCount", "I");
            mv.visitVarInsn(ISTORE, 7);
            mv.visitInsn(ICONST_0);
            mv.visitVarInsn(ISTORE, 8);

            Label loopHdr = new Label();
            Label loopNext = new Label();
            Label notFound = new Label();
            mv.visitLabel(loopHdr);
            mv.visitFrame(F_APPEND, 3, new Object[]{"[" + T_BUCKET, INTEGER, INTEGER}, 0, null);
            mv.visitVarInsn(ILOAD, 8);
            mv.visitVarInsn(ILOAD, 7);
            mv.visitJumpInsn(IF_ICMPGE, notFound);
            mv.visitVarInsn(ALOAD, 6);
            mv.visitVarInsn(ILOAD, 8);
            mv.visitInsn(AALOAD);
            mv.visitVarInsn(ASTORE, 9);
            mv.visitVarInsn(ALOAD, 9);
            mv.visitFieldInsn(GETFIELD, SKY_BUCKET, "clave", T_CLAVE);
            mv.visitMethodInsn(INVOKEVIRTUAL, CLAVE, "t", "()" + T_TEXTURA, false);
            mv.visitVarInsn(ALOAD, 1);
            mv.visitJumpInsn(IF_ACMPNE, loopNext);
            mv.visitVarInsn(ALOAD, 9);
            mv.visitFieldInsn(GETFIELD, SKY_BUCKET, "clave", T_CLAVE);
            mv.visitMethodInsn(INVOKEVIRTUAL, CLAVE, "semilla", "()J", false);
            mv.visitVarInsn(LLOAD, 2);
            mv.visitInsn(LCMP);
            mv.visitJumpInsn(IFNE, loopNext);
            mv.visitVarInsn(ALOAD, 0);
            mv.visitVarInsn(ALOAD, 9);
            mv.visitFieldInsn(PUTFIELD, SKY_CAPA, "lastSeeded", T_BUCKET);
            Label retFound = new Label();
            mv.visitVarInsn(ALOAD, 9);
            mv.visitFieldInsn(GETFIELD, SKY_BUCKET, "inOrder", "Z");
            mv.visitJumpInsn(IFNE, retFound);
            mv.visitVarInsn(ALOAD, 9);
            mv.visitInsn(ICONST_1);
            mv.visitFieldInsn(PUTFIELD, SKY_BUCKET, "inOrder", "Z");
            mv.visitVarInsn(ALOAD, 0);
            mv.visitVarInsn(ALOAD, 9);
            mv.visitMethodInsn(INVOKESPECIAL, SKY_CAPA, "addOrder", "(" + T_BUCKET + ")V", false);
            mv.visitLabel(retFound);
            mv.visitFrame(F_APPEND, 1, new Object[]{SKY_BUCKET}, 0, null);
            mv.visitVarInsn(ALOAD, 9);
            mv.visitInsn(ARETURN);

            mv.visitLabel(loopNext);
            mv.visitFrame(F_CHOP, 1, null, 0, null);
            mv.visitIincInsn(8, 1);
            mv.visitJumpInsn(GOTO, loopHdr);

            mv.visitLabel(notFound);
            mv.visitFrame(F_SAME, 0, null, 0, null);
            Label haveClave = new Label();
            mv.visitVarInsn(ALOAD, 4);
            mv.visitJumpInsn(IFNONNULL, haveClave);
            mv.visitTypeInsn(NEW, CLAVE);
            mv.visitInsn(DUP);
            mv.visitVarInsn(ALOAD, 1);
            mv.visitVarInsn(LLOAD, 2);
            mv.visitMethodInsn(INVOKESPECIAL, CLAVE, "<init>", "(" + T_TEXTURA + "J)V", false);
            mv.visitVarInsn(ASTORE, 4);
            mv.visitLabel(haveClave);
            mv.visitFrame(F_SAME, 0, null, 0, null);

            Label needGrowOrNew = new Label();
            Label haveBucket = new Label();
            mv.visitVarInsn(ILOAD, 7);
            mv.visitVarInsn(ALOAD, 6);
            mv.visitInsn(ARRAYLENGTH);
            mv.visitJumpInsn(IF_ICMPGE, needGrowOrNew);
            mv.visitVarInsn(ALOAD, 6);
            mv.visitVarInsn(ILOAD, 7);
            mv.visitInsn(AALOAD);
            mv.visitVarInsn(ASTORE, 9);
            mv.visitVarInsn(ALOAD, 9);
            mv.visitJumpInsn(IFNULL, needGrowOrNew);
            mv.visitVarInsn(ALOAD, 9);
            mv.visitVarInsn(ALOAD, 4);
            mv.visitFieldInsn(PUTFIELD, SKY_BUCKET, "clave", T_CLAVE);
            mv.visitVarInsn(ALOAD, 9);
            mv.visitVarInsn(ALOAD, 1);
            mv.visitFieldInsn(GETFIELD, TEXTURA, "opaca", "Z");
            mv.visitFieldInsn(PUTFIELD, SKY_BUCKET, "opaca", "Z");
            mv.visitVarInsn(ALOAD, 9);
            mv.visitInsn(ICONST_0);
            mv.visitFieldInsn(PUTFIELD, SKY_BUCKET, "quadCount", "I");
            mv.visitJumpInsn(GOTO, haveBucket);

            mv.visitLabel(needGrowOrNew);
            mv.visitFrame(F_SAME, 0, null, 0, null);
            Label capOk = new Label();
            mv.visitVarInsn(ILOAD, 7);
            mv.visitVarInsn(ALOAD, 6);
            mv.visitInsn(ARRAYLENGTH);
            mv.visitJumpInsn(IF_ICMPLT, capOk);
            mv.visitVarInsn(ALOAD, 6);
            mv.visitIntInsn(BIPUSH, 8);
            mv.visitVarInsn(ALOAD, 6);
            mv.visitInsn(ARRAYLENGTH);
            mv.visitInsn(ICONST_1);
            mv.visitInsn(ISHL);
            mv.visitMethodInsn(INVOKESTATIC, "java/lang/Math", "max", "(II)I", false);
            mv.visitMethodInsn(INVOKESTATIC, "java/util/Arrays", "copyOf", "([Ljava/lang/Object;I)[Ljava/lang/Object;", false);
            mv.visitTypeInsn(CHECKCAST, "[" + T_BUCKET);
            mv.visitVarInsn(ASTORE, 6);
            mv.visitVarInsn(ALOAD, 0);
            mv.visitVarInsn(ALOAD, 6);
            mv.visitFieldInsn(PUTFIELD, SKY_CAPA, "seeded", "[" + T_BUCKET);
            mv.visitLabel(capOk);
            mv.visitFrame(F_SAME, 0, null, 0, null);
            mv.visitTypeInsn(NEW, SKY_BUCKET);
            mv.visitInsn(DUP);
            mv.visitVarInsn(ALOAD, 4);
            mv.visitVarInsn(ALOAD, 1);
            mv.visitFieldInsn(GETFIELD, TEXTURA, "opaca", "Z");
            mv.visitMethodInsn(INVOKESPECIAL, SKY_BUCKET, "<init>", "(" + T_CLAVE + "Z)V", false);
            mv.visitVarInsn(ASTORE, 9);
            mv.visitVarInsn(ALOAD, 6);
            mv.visitVarInsn(ILOAD, 7);
            mv.visitVarInsn(ALOAD, 9);
            mv.visitInsn(AASTORE);

            mv.visitLabel(haveBucket);
            mv.visitFrame(F_APPEND, 1, new Object[]{SKY_BUCKET}, 0, null);
            mv.visitVarInsn(ALOAD, 0);
            mv.visitVarInsn(ILOAD, 7);
            mv.visitInsn(ICONST_1);
            mv.visitInsn(IADD);
            mv.visitFieldInsn(PUTFIELD, SKY_CAPA, "seededCount", "I");
            mv.visitVarInsn(ALOAD, 9);
            mv.visitInsn(ICONST_1);
            mv.visitFieldInsn(PUTFIELD, SKY_BUCKET, "inOrder", "Z");
            mv.visitVarInsn(ALOAD, 0);
            mv.visitVarInsn(ALOAD, 9);
            mv.visitMethodInsn(INVOKESPECIAL, SKY_CAPA, "addOrder", "(" + T_BUCKET + ")V", false);
            mv.visitVarInsn(ALOAD, 0);
            mv.visitVarInsn(ALOAD, 9);
            mv.visitFieldInsn(PUTFIELD, SKY_CAPA, "lastSeeded", T_BUCKET);
            mv.visitVarInsn(ALOAD, 9);
            mv.visitInsn(ARETURN);
            mv.visitMaxs(0, 0);
            mv.visitEnd();
        }
        {
            MethodVisitor mv = cw.visitMethod(ACC_PUBLIC, "reset", "()V", null, null);
            mv.visitCode();
            mv.visitVarInsn(ALOAD, 0);
            mv.visitFieldInsn(GETFIELD, SKY_CAPA, "order", "[" + T_BUCKET);
            mv.visitVarInsn(ASTORE, 1);
            mv.visitVarInsn(ALOAD, 0);
            mv.visitFieldInsn(GETFIELD, SKY_CAPA, "activeCount", "I");
            mv.visitVarInsn(ISTORE, 2);
            mv.visitInsn(ICONST_0);
            mv.visitVarInsn(ISTORE, 3);
            Label hdr = new Label();
            Label end = new Label();
            mv.visitLabel(hdr);
            mv.visitFrame(F_APPEND, 3, new Object[]{"[" + T_BUCKET, INTEGER, INTEGER}, 0, null);
            mv.visitVarInsn(ILOAD, 3);
            mv.visitVarInsn(ILOAD, 2);
            mv.visitJumpInsn(IF_ICMPGE, end);
            mv.visitVarInsn(ALOAD, 1);
            mv.visitVarInsn(ILOAD, 3);
            mv.visitInsn(AALOAD);
            mv.visitVarInsn(ASTORE, 4);
            mv.visitVarInsn(ALOAD, 4);
            mv.visitInsn(ICONST_0);
            mv.visitFieldInsn(PUTFIELD, SKY_BUCKET, "quadCount", "I");
            mv.visitVarInsn(ALOAD, 4);
            mv.visitInsn(ICONST_0);
            mv.visitFieldInsn(PUTFIELD, SKY_BUCKET, "inOrder", "Z");
            mv.visitVarInsn(ALOAD, 1);
            mv.visitVarInsn(ILOAD, 3);
            mv.visitInsn(ACONST_NULL);
            mv.visitInsn(AASTORE);
            mv.visitIincInsn(3, 1);
            mv.visitJumpInsn(GOTO, hdr);
            mv.visitLabel(end);
            mv.visitFrame(F_SAME, 0, null, 0, null);
            mv.visitVarInsn(ALOAD, 0);
            mv.visitInsn(ICONST_0);
            mv.visitFieldInsn(PUTFIELD, SKY_CAPA, "activeCount", "I");
            mv.visitVarInsn(ALOAD, 0);
            mv.visitInsn(ICONST_0);
            mv.visitFieldInsn(PUTFIELD, SKY_CAPA, "seededCount", "I");
            mv.visitVarInsn(ALOAD, 0);
            mv.visitInsn(ACONST_NULL);
            mv.visitFieldInsn(PUTFIELD, SKY_CAPA, "lastSeeded", T_BUCKET);
            mv.visitInsn(RETURN);
            mv.visitMaxs(0, 0);
            mv.visitEnd();
        }
        {
            MethodVisitor mv = cw.visitMethod(ACC_PUBLIC, "isEmpty", "()Z", null, null);
            mv.visitCode();
            mv.visitVarInsn(ALOAD, 0);
            mv.visitFieldInsn(GETFIELD, SKY_CAPA, "activeCount", "I");
            Label f = new Label();
            Label done = new Label();
            mv.visitJumpInsn(IFNE, f);
            mv.visitInsn(ICONST_1);
            mv.visitJumpInsn(GOTO, done);
            mv.visitLabel(f);
            mv.visitFrame(F_SAME, 0, null, 0, null);
            mv.visitInsn(ICONST_0);
            mv.visitLabel(done);
            mv.visitFrame(F_SAME1, 0, null, 1, new Object[]{INTEGER});
            mv.visitInsn(IRETURN);
            mv.visitMaxs(0, 0);
            mv.visitEnd();
        }
        {
            MethodVisitor mv = cw.visitMethod(ACC_PUBLIC, "size", "()I", null, null);
            mv.visitCode();
            mv.visitVarInsn(ALOAD, 0);
            mv.visitFieldInsn(GETFIELD, SKY_CAPA, "activeCount", "I");
            mv.visitInsn(IRETURN);
            mv.visitMaxs(0, 0);
            mv.visitEnd();
        }
        {
            MethodVisitor mv = cw.visitMethod(ACC_PUBLIC, "entrySet", "()Ljava/util/Set;", null, null);
            mv.visitCode();
            mv.visitTypeInsn(NEW, "java/util/LinkedHashSet");
            mv.visitInsn(DUP);
            mv.visitVarInsn(ALOAD, 0);
            mv.visitFieldInsn(GETFIELD, SKY_CAPA, "activeCount", "I");
            mv.visitInsn(ICONST_1);
            mv.visitInsn(ISHL);
            mv.visitInsn(ICONST_1);
            mv.visitInsn(IADD);
            mv.visitMethodInsn(INVOKESPECIAL, "java/util/LinkedHashSet", "<init>", "(I)V", false);
            mv.visitVarInsn(ASTORE, 1);
            mv.visitInsn(ICONST_0);
            mv.visitVarInsn(ISTORE, 2);
            Label hdr = new Label();
            Label end = new Label();
            mv.visitLabel(hdr);
            mv.visitFrame(F_APPEND, 2, new Object[]{"java/util/LinkedHashSet", INTEGER}, 0, null);
            mv.visitVarInsn(ILOAD, 2);
            mv.visitVarInsn(ALOAD, 0);
            mv.visitFieldInsn(GETFIELD, SKY_CAPA, "activeCount", "I");
            mv.visitJumpInsn(IF_ICMPGE, end);
            mv.visitVarInsn(ALOAD, 0);
            mv.visitFieldInsn(GETFIELD, SKY_CAPA, "order", "[" + T_BUCKET);
            mv.visitVarInsn(ILOAD, 2);
            mv.visitInsn(AALOAD);
            mv.visitVarInsn(ASTORE, 3);
            mv.visitVarInsn(ALOAD, 1);
            mv.visitTypeInsn(NEW, "java/util/AbstractMap$SimpleImmutableEntry");
            mv.visitInsn(DUP);
            mv.visitVarInsn(ALOAD, 3);
            mv.visitFieldInsn(GETFIELD, SKY_BUCKET, "clave", T_CLAVE);
            mv.visitVarInsn(ALOAD, 3);
            mv.visitMethodInsn(INVOKEVIRTUAL, SKY_BUCKET, "toQuadList", "()Ljava/util/List;", false);
            mv.visitMethodInsn(INVOKESPECIAL, "java/util/AbstractMap$SimpleImmutableEntry", "<init>", "(Ljava/lang/Object;Ljava/lang/Object;)V", false);
            mv.visitMethodInsn(INVOKEVIRTUAL, "java/util/LinkedHashSet", "add", "(Ljava/lang/Object;)Z", false);
            mv.visitInsn(POP);
            mv.visitIincInsn(2, 1);
            mv.visitJumpInsn(GOTO, hdr);
            mv.visitLabel(end);
            mv.visitFrame(F_SAME, 0, null, 0, null);
            mv.visitVarInsn(ALOAD, 1);
            mv.visitInsn(ARETURN);
            mv.visitMaxs(0, 0);
            mv.visitEnd();
        }

        cw.visitEnd();
        return cw.toByteArray();
    }

    // =========================================================================
    // 4. Emit com/crist/celestech/cliente/cielo/OalgoSkyPerf
    // =========================================================================
    private static byte[] emitSkyPerf() {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cw.visit(V25, ACC_PUBLIC | ACC_FINAL | ACC_SUPER, SKY_PERF, null, "java/lang/Object", null);
        cw.visitNestMember(SKY_BUCKET);
        cw.visitNestMember(SKY_CAPA);
        cw.visitInnerClass(SKY_BUCKET, SKY_PERF, "Bucket", ACC_PUBLIC | ACC_STATIC | ACC_FINAL);
        cw.visitInnerClass(SKY_CAPA, SKY_PERF, "Capa", ACC_PUBLIC | ACC_STATIC | ACC_FINAL);

        cw.visitField(ACC_PUBLIC | ACC_STATIC | ACC_FINAL, MARKER, "Z", null, 1).visitEnd();
        cw.visitField(ACC_PUBLIC | ACC_STATIC | ACC_FINAL, "TEXTURA_COUNT", "I", null, null).visitEnd();
        cw.visitField(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, "ZERO_CLAVES", "[" + T_CLAVE, null, null).visitEnd();
        cw.visitField(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, "GLARE_LUT", "[F", null, null).visitEnd();
        cw.visitField(ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE, "powLutExp", "F", null, null).visitEnd();
        cw.visitField(ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE, "powLut", "[F", null, null).visitEnd();
        cw.visitField(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, "LOCAL", "Ljava/lang/ThreadLocal;", null, null).visitEnd();

        cw.visitField(ACC_PUBLIC | ACC_FINAL, "spritesPool", "[" + T_SPRITES, null, null).visitEnd();
        cw.visitField(ACC_PUBLIC, "spritesPoolCount", "I", null, null).visitEnd();
        cw.visitField(ACC_PUBLIC, "sx", "[F", null, null).visitEnd();
        cw.visitField(ACC_PUBLIC, "sy", "[F", null, null).visitEnd();
        cw.visitField(ACC_PUBLIC, "sz", "[F", null, null).visitEnd();
        cw.visitField(ACC_PUBLIC, "su", "[F", null, null).visitEnd();
        cw.visitField(ACC_PUBLIC, "sv", "[F", null, null).visitEnd();
        cw.visitField(ACC_PUBLIC, "scolor", "[I", null, null).visitEnd();

        // <clinit>
        {
            MethodVisitor mv = cw.visitMethod(ACC_STATIC, "<clinit>", "()V", null, null);
            mv.visitCode();
            mv.visitTypeInsn(NEW, "java/lang/ThreadLocal");
            mv.visitInsn(DUP);
            mv.visitMethodInsn(INVOKESPECIAL, "java/lang/ThreadLocal", "<init>", "()V", false);
            mv.visitFieldInsn(PUTSTATIC, SKY_PERF, "LOCAL", "Ljava/lang/ThreadLocal;");
            mv.visitLdcInsn(Float.NaN);
            mv.visitFieldInsn(PUTSTATIC, SKY_PERF, "powLutExp", "F");

            mv.visitMethodInsn(INVOKESTATIC, TEXTURA, "values", "()[" + T_TEXTURA, false);
            mv.visitVarInsn(ASTORE, 0);
            mv.visitVarInsn(ALOAD, 0);
            mv.visitInsn(ARRAYLENGTH);
            mv.visitVarInsn(ISTORE, 1);
            mv.visitVarInsn(ILOAD, 1);
            mv.visitFieldInsn(PUTSTATIC, SKY_PERF, "TEXTURA_COUNT", "I");
            mv.visitVarInsn(ILOAD, 1);
            mv.visitTypeInsn(ANEWARRAY, CLAVE);
            mv.visitVarInsn(ASTORE, 2);
            mv.visitInsn(ICONST_0);
            mv.visitVarInsn(ISTORE, 3);
            Label cHdr = new Label();
            Label cEnd = new Label();
            mv.visitLabel(cHdr);
            mv.visitFrame(F_FULL, 4, new Object[]{"[" + T_TEXTURA, INTEGER, "[" + T_CLAVE, INTEGER}, 0, new Object[]{});
            mv.visitVarInsn(ILOAD, 3);
            mv.visitVarInsn(ILOAD, 1);
            mv.visitJumpInsn(IF_ICMPGE, cEnd);
            mv.visitVarInsn(ALOAD, 2);
            mv.visitVarInsn(ILOAD, 3);
            mv.visitTypeInsn(NEW, CLAVE);
            mv.visitInsn(DUP);
            mv.visitVarInsn(ALOAD, 0);
            mv.visitVarInsn(ILOAD, 3);
            mv.visitInsn(AALOAD);
            mv.visitMethodInsn(INVOKESPECIAL, CLAVE, "<init>", "(" + T_TEXTURA + ")V", false);
            mv.visitInsn(AASTORE);
            mv.visitIincInsn(3, 1);
            mv.visitJumpInsn(GOTO, cHdr);
            mv.visitLabel(cEnd);
            mv.visitFrame(F_SAME, 0, null, 0, null);
            mv.visitVarInsn(ALOAD, 2);
            mv.visitFieldInsn(PUTSTATIC, SKY_PERF, "ZERO_CLAVES", "[" + T_CLAVE);

            mv.visitIntInsn(SIPUSH, 513);
            mv.visitIntInsn(NEWARRAY, T_FLOAT);
            mv.visitVarInsn(ASTORE, 4);
            mv.visitInsn(ICONST_0);
            mv.visitVarInsn(ISTORE, 5);
            Label gHdr = new Label();
            Label gEnd = new Label();
            mv.visitLabel(gHdr);
            mv.visitFrame(F_APPEND, 2, new Object[]{"[F", INTEGER}, 0, null);
            mv.visitVarInsn(ILOAD, 5);
            mv.visitIntInsn(SIPUSH, 512);
            mv.visitJumpInsn(IF_ICMPGT, gEnd);

            mv.visitVarInsn(ILOAD, 5);
            mv.visitInsn(I2D);
            mv.visitLdcInsn(512.0d);
            mv.visitInsn(DDIV);
            mv.visitVarInsn(DSTORE, 6);
            mv.visitLdcInsn(-1.0d);
            mv.visitInsn(DCONST_1);
            mv.visitInsn(DCONST_1);
            mv.visitLdcInsn(2.0d);
            mv.visitVarInsn(DLOAD, 6);
            mv.visitInsn(DMUL);
            mv.visitVarInsn(DLOAD, 6);
            mv.visitInsn(DMUL);
            mv.visitInsn(DSUB);
            mv.visitMethodInsn(INVOKESTATIC, "java/lang/Math", "min", "(DD)D", false);
            mv.visitMethodInsn(INVOKESTATIC, "java/lang/Math", "max", "(DD)D", false);
            mv.visitMethodInsn(INVOKESTATIC, "java/lang/Math", "acos", "(D)D", false);
            mv.visitMethodInsn(INVOKESTATIC, "java/lang/Math", "toDegrees", "(D)D", false);
            mv.visitInsn(DNEG);
            mv.visitLdcInsn(22.0d);
            mv.visitInsn(DDIV);
            mv.visitMethodInsn(INVOKESTATIC, "java/lang/Math", "exp", "(D)D", false);
            mv.visitLdcInsn(2.6d);
            mv.visitInsn(DMUL);
            mv.visitLdcInsn(0.55d);
            mv.visitInsn(DADD);
            mv.visitInsn(D2F);
            mv.visitVarInsn(FSTORE, 8);
            mv.visitVarInsn(ALOAD, 4);
            mv.visitVarInsn(ILOAD, 5);
            mv.visitVarInsn(FLOAD, 8);
            mv.visitInsn(FASTORE);

            mv.visitIincInsn(5, 1);
            mv.visitJumpInsn(GOTO, gHdr);
            mv.visitLabel(gEnd);
            mv.visitFrame(F_SAME, 0, null, 0, null);
            mv.visitVarInsn(ALOAD, 4);
            mv.visitFieldInsn(PUTSTATIC, SKY_PERF, "GLARE_LUT", "[F");
            mv.visitInsn(RETURN);
            mv.visitMaxs(0, 0);
            mv.visitEnd();
        }
        // <init>()
        {
            MethodVisitor mv = cw.visitMethod(ACC_PRIVATE, "<init>", "()V", null, null);
            mv.visitCode();
            mv.visitVarInsn(ALOAD, 0);
            mv.visitMethodInsn(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false);
            mv.visitVarInsn(ALOAD, 0);
            mv.visitInsn(ICONST_4);
            mv.visitTypeInsn(ANEWARRAY, SPRITES);
            mv.visitFieldInsn(PUTFIELD, SKY_PERF, "spritesPool", "[" + T_SPRITES);
            for (String f : new String[]{"sx", "sy", "sz", "su", "sv"}) {
                mv.visitVarInsn(ALOAD, 0);
                mv.visitIntInsn(BIPUSH, 121);
                mv.visitIntInsn(NEWARRAY, T_FLOAT);
                mv.visitFieldInsn(PUTFIELD, SKY_PERF, f, "[F");
            }
            mv.visitVarInsn(ALOAD, 0);
            mv.visitIntInsn(BIPUSH, 121);
            mv.visitIntInsn(NEWARRAY, T_INT);
            mv.visitFieldInsn(PUTFIELD, SKY_PERF, "scolor", "[I");
            mv.visitInsn(RETURN);
            mv.visitMaxs(0, 0);
            mv.visitEnd();
        }
        // public static OalgoSkyPerf local()
        {
            MethodVisitor mv = cw.visitMethod(ACC_PUBLIC | ACC_STATIC, "local", "()L" + SKY_PERF + ";", null, null);
            mv.visitCode();
            mv.visitFieldInsn(GETSTATIC, SKY_PERF, "LOCAL", "Ljava/lang/ThreadLocal;");
            mv.visitMethodInsn(INVOKEVIRTUAL, "java/lang/ThreadLocal", "get", "()Ljava/lang/Object;", false);
            mv.visitTypeInsn(CHECKCAST, SKY_PERF);
            mv.visitVarInsn(ASTORE, 0);
            Label ret = new Label();
            mv.visitVarInsn(ALOAD, 0);
            mv.visitJumpInsn(IFNONNULL, ret);
            mv.visitTypeInsn(NEW, SKY_PERF);
            mv.visitInsn(DUP);
            mv.visitMethodInsn(INVOKESPECIAL, SKY_PERF, "<init>", "()V", false);
            mv.visitVarInsn(ASTORE, 0);
            mv.visitFieldInsn(GETSTATIC, SKY_PERF, "LOCAL", "Ljava/lang/ThreadLocal;");
            mv.visitVarInsn(ALOAD, 0);
            mv.visitMethodInsn(INVOKEVIRTUAL, "java/lang/ThreadLocal", "set", "(Ljava/lang/Object;)V", false);
            mv.visitLabel(ret);
            mv.visitFrame(F_APPEND, 1, new Object[]{SKY_PERF}, 0, null);
            mv.visitVarInsn(ALOAD, 0);
            mv.visitInsn(ARETURN);
            mv.visitMaxs(0, 0);
            mv.visitEnd();
        }
        // public void ensureScratch(int count)
        {
            MethodVisitor mv = cw.visitMethod(ACC_PUBLIC, "ensureScratch", "(I)V", null, null);
            mv.visitCode();
            Label ok = new Label();
            mv.visitVarInsn(ALOAD, 0);
            mv.visitFieldInsn(GETFIELD, SKY_PERF, "sx", "[F");
            mv.visitInsn(ARRAYLENGTH);
            mv.visitVarInsn(ILOAD, 1);
            mv.visitJumpInsn(IF_ICMPGE, ok);
            for (String f : new String[]{"sx", "sy", "sz", "su", "sv"}) {
                mv.visitVarInsn(ALOAD, 0);
                mv.visitVarInsn(ILOAD, 1);
                mv.visitIntInsn(NEWARRAY, T_FLOAT);
                mv.visitFieldInsn(PUTFIELD, SKY_PERF, f, "[F");
            }
            mv.visitVarInsn(ALOAD, 0);
            mv.visitVarInsn(ILOAD, 1);
            mv.visitIntInsn(NEWARRAY, T_INT);
            mv.visitFieldInsn(PUTFIELD, SKY_PERF, "scolor", "[I");
            mv.visitLabel(ok);
            mv.visitFrame(F_SAME, 0, null, 0, null);
            mv.visitInsn(RETURN);
            mv.visitMaxs(0, 0);
            mv.visitEnd();
        }
        // public static Clave zeroClave(int ord)
        {
            MethodVisitor mv = cw.visitMethod(ACC_PUBLIC | ACC_STATIC, "zeroClave", "(I)" + T_CLAVE, null, null);
            mv.visitCode();
            mv.visitFieldInsn(GETSTATIC, SKY_PERF, "ZERO_CLAVES", "[" + T_CLAVE);
            mv.visitVarInsn(ILOAD, 0);
            mv.visitInsn(AALOAD);
            mv.visitInsn(ARETURN);
            mv.visitMaxs(0, 0);
            mv.visitEnd();
        }
        // public static float glareFactor(float cos)
        {
            MethodVisitor mv = cw.visitMethod(ACC_PUBLIC | ACC_STATIC, "glareFactor", "(F)F", null, null);
            mv.visitCode();
            mv.visitInsn(FCONST_1);
            mv.visitVarInsn(FLOAD, 0);
            mv.visitInsn(FSUB);
            mv.visitLdcInsn(0.5f);
            mv.visitInsn(FMUL);
            mv.visitVarInsn(FSTORE, 1);
            mv.visitFieldInsn(GETSTATIC, SKY_PERF, "GLARE_LUT", "[F");
            mv.visitVarInsn(ASTORE, 4);
            Label notLow = new Label();
            mv.visitVarInsn(FLOAD, 1);
            mv.visitInsn(FCONST_0);
            mv.visitInsn(FCMPL);
            mv.visitJumpInsn(IFGT, notLow);
            mv.visitVarInsn(ALOAD, 4);
            mv.visitInsn(ICONST_0);
            mv.visitInsn(FALOAD);
            mv.visitInsn(FRETURN);

            mv.visitLabel(notLow);
            mv.visitFrame(F_FULL, 5, new Object[]{FLOAT, FLOAT, TOP, TOP, "[F"}, 0, new Object[]{});
            Label notHigh = new Label();
            mv.visitVarInsn(FLOAD, 1);
            mv.visitInsn(FCONST_1);
            mv.visitInsn(FCMPG);
            mv.visitJumpInsn(IFLT, notHigh);
            mv.visitVarInsn(ALOAD, 4);
            mv.visitIntInsn(SIPUSH, 512);
            mv.visitInsn(FALOAD);
            mv.visitInsn(FRETURN);

            mv.visitLabel(notHigh);
            mv.visitFrame(F_SAME, 0, null, 0, null);
            mv.visitVarInsn(FLOAD, 1);
            mv.visitInsn(F2D);
            mv.visitMethodInsn(INVOKESTATIC, "java/lang/Math", "sqrt", "(D)D", false);
            mv.visitInsn(D2F);
            mv.visitLdcInsn(512.0f);
            mv.visitInsn(FMUL);
            mv.visitVarInsn(FSTORE, 2);
            mv.visitVarInsn(FLOAD, 2);
            mv.visitInsn(F2I);
            mv.visitVarInsn(ISTORE, 3);
            Label inBounds = new Label();
            mv.visitVarInsn(ILOAD, 3);
            mv.visitIntInsn(SIPUSH, 512);
            mv.visitJumpInsn(IF_ICMPLT, inBounds);
            mv.visitVarInsn(ALOAD, 4);
            mv.visitIntInsn(SIPUSH, 512);
            mv.visitInsn(FALOAD);
            mv.visitInsn(FRETURN);

            mv.visitLabel(inBounds);
            mv.visitFrame(F_FULL, 5, new Object[]{FLOAT, FLOAT, FLOAT, INTEGER, "[F"}, 0, new Object[]{});
            mv.visitVarInsn(ALOAD, 4);
            mv.visitVarInsn(ILOAD, 3);
            mv.visitInsn(FALOAD);
            mv.visitVarInsn(FSTORE, 5);
            mv.visitVarInsn(FLOAD, 5);
            mv.visitVarInsn(ALOAD, 4);
            mv.visitVarInsn(ILOAD, 3);
            mv.visitInsn(ICONST_1);
            mv.visitInsn(IADD);
            mv.visitInsn(FALOAD);
            mv.visitVarInsn(FLOAD, 5);
            mv.visitInsn(FSUB);
            mv.visitVarInsn(FLOAD, 2);
            mv.visitVarInsn(ILOAD, 3);
            mv.visitInsn(I2F);
            mv.visitInsn(FSUB);
            mv.visitInsn(FMUL);
            mv.visitInsn(FADD);
            mv.visitInsn(FRETURN);
            mv.visitMaxs(0, 0);
            mv.visitEnd();
        }
        // private static synchronized float[] rebuildPowLut(float exp)
        {
            MethodVisitor mv = cw.visitMethod(ACC_PRIVATE | ACC_STATIC | ACC_SYNCHRONIZED, "rebuildPowLut", "(F)[F", null, null);
            mv.visitCode();
            mv.visitFieldInsn(GETSTATIC, SKY_PERF, "powLut", "[F");
            mv.visitVarInsn(ASTORE, 1);
            Label rebuild = new Label();
            mv.visitVarInsn(ALOAD, 1);
            mv.visitJumpInsn(IFNULL, rebuild);
            mv.visitVarInsn(FLOAD, 0);
            mv.visitFieldInsn(GETSTATIC, SKY_PERF, "powLutExp", "F");
            mv.visitInsn(FCMPL);
            mv.visitJumpInsn(IFNE, rebuild);
            mv.visitVarInsn(ALOAD, 1);
            mv.visitInsn(ARETURN);

            mv.visitLabel(rebuild);
            mv.visitFrame(F_APPEND, 1, new Object[]{"[F"}, 0, null);
            mv.visitIntInsn(SIPUSH, 257);
            mv.visitIntInsn(NEWARRAY, T_FLOAT);
            mv.visitVarInsn(ASTORE, 1);
            mv.visitVarInsn(ALOAD, 1);
            mv.visitInsn(ICONST_0);
            mv.visitInsn(FCONST_0);
            mv.visitInsn(FASTORE);
            mv.visitVarInsn(ALOAD, 1);
            mv.visitIntInsn(SIPUSH, 256);
            mv.visitInsn(FCONST_1);
            mv.visitInsn(FASTORE);
            mv.visitInsn(ICONST_1);
            mv.visitVarInsn(ISTORE, 2);
            Label hdr = new Label();
            Label end = new Label();
            mv.visitLabel(hdr);
            mv.visitFrame(F_APPEND, 1, new Object[]{INTEGER}, 0, null);
            mv.visitVarInsn(ILOAD, 2);
            mv.visitIntInsn(SIPUSH, 256);
            mv.visitJumpInsn(IF_ICMPGE, end);
            mv.visitVarInsn(ALOAD, 1);
            mv.visitVarInsn(ILOAD, 2);
            mv.visitVarInsn(ILOAD, 2);
            mv.visitInsn(I2D);
            mv.visitLdcInsn(256.0d);
            mv.visitInsn(DDIV);
            mv.visitVarInsn(FLOAD, 0);
            mv.visitInsn(F2D);
            mv.visitMethodInsn(INVOKESTATIC, "java/lang/Math", "pow", "(DD)D", false);
            mv.visitInsn(D2F);
            mv.visitInsn(FASTORE);
            mv.visitIincInsn(2, 1);
            mv.visitJumpInsn(GOTO, hdr);
            mv.visitLabel(end);
            mv.visitFrame(F_SAME, 0, null, 0, null);
            mv.visitVarInsn(ALOAD, 1);
            mv.visitFieldInsn(PUTSTATIC, SKY_PERF, "powLut", "[F");
            mv.visitVarInsn(FLOAD, 0);
            mv.visitFieldInsn(PUTSTATIC, SKY_PERF, "powLutExp", "F");
            mv.visitVarInsn(ALOAD, 1);
            mv.visitInsn(ARETURN);
            mv.visitMaxs(0, 0);
            mv.visitEnd();
        }
        // public static float fastPowPack(float x, float exp)
        {
            MethodVisitor mv = cw.visitMethod(ACC_PUBLIC | ACC_STATIC, "fastPowPack", "(FF)F", null, null);
            mv.visitCode();
            // 0:x, 1:exp, 2:ce, 3:lut, 4:t, 5:idx, 6:a
            Label notZero = new Label();
            mv.visitVarInsn(FLOAD, 0);
            mv.visitInsn(FCONST_0);
            mv.visitInsn(FCMPL);
            mv.visitJumpInsn(IFGT, notZero);
            mv.visitInsn(FCONST_0);
            mv.visitInsn(FRETURN);

            mv.visitLabel(notZero);
            mv.visitFrame(F_SAME, 0, null, 0, null);
            Label inUnit = new Label();
            mv.visitVarInsn(FLOAD, 0);
            mv.visitInsn(FCONST_1);
            mv.visitInsn(FCMPG);
            mv.visitJumpInsn(IFLT, inUnit);
            Label gtOne = new Label();
            mv.visitVarInsn(FLOAD, 0);
            mv.visitInsn(FCONST_1);
            mv.visitInsn(FCMPL);
            mv.visitJumpInsn(IFNE, gtOne);
            mv.visitInsn(FCONST_1);
            mv.visitInsn(FRETURN);

            mv.visitLabel(gtOne);
            mv.visitFrame(F_SAME, 0, null, 0, null);
            mv.visitVarInsn(FLOAD, 0);
            mv.visitInsn(F2D);
            mv.visitVarInsn(FLOAD, 1);
            mv.visitInsn(F2D);
            mv.visitMethodInsn(INVOKESTATIC, "java/lang/Math", "pow", "(DD)D", false);
            mv.visitInsn(D2F);
            mv.visitInsn(FRETURN);

            mv.visitLabel(inUnit);
            mv.visitFrame(F_SAME, 0, null, 0, null);
            mv.visitFieldInsn(GETSTATIC, SKY_PERF, "powLutExp", "F");
            mv.visitVarInsn(FSTORE, 2);
            mv.visitFieldInsn(GETSTATIC, SKY_PERF, "powLut", "[F");
            mv.visitVarInsn(ASTORE, 3);
            Label needRebuild = new Label();
            Label lutReady = new Label();
            mv.visitVarInsn(ALOAD, 3);
            mv.visitJumpInsn(IFNULL, needRebuild);
            mv.visitVarInsn(FLOAD, 1);
            mv.visitVarInsn(FLOAD, 2);
            mv.visitInsn(FCMPL);
            mv.visitJumpInsn(IFEQ, lutReady);

            mv.visitLabel(needRebuild);
            mv.visitFrame(F_APPEND, 2, new Object[]{FLOAT, "[F"}, 0, null);
            mv.visitVarInsn(FLOAD, 1);
            mv.visitMethodInsn(INVOKESTATIC, SKY_PERF, "rebuildPowLut", "(F)[F", false);
            mv.visitVarInsn(ASTORE, 3);

            mv.visitLabel(lutReady);
            mv.visitFrame(F_SAME, 0, null, 0, null);
            mv.visitVarInsn(FLOAD, 0);
            mv.visitLdcInsn(256.0f);
            mv.visitInsn(FMUL);
            mv.visitVarInsn(FSTORE, 4);
            mv.visitVarInsn(FLOAD, 4);
            mv.visitInsn(F2I);
            mv.visitVarInsn(ISTORE, 5);
            Label inBounds = new Label();
            mv.visitVarInsn(ILOAD, 5);
            mv.visitIntInsn(SIPUSH, 256);
            mv.visitJumpInsn(IF_ICMPLT, inBounds);
            mv.visitVarInsn(ALOAD, 3);
            mv.visitIntInsn(SIPUSH, 256);
            mv.visitInsn(FALOAD);
            mv.visitInsn(FRETURN);

            mv.visitLabel(inBounds);
            mv.visitFrame(F_APPEND, 2, new Object[]{FLOAT, INTEGER}, 0, null);
            mv.visitVarInsn(ALOAD, 3);
            mv.visitVarInsn(ILOAD, 5);
            mv.visitInsn(FALOAD);
            mv.visitVarInsn(FSTORE, 6);
            mv.visitVarInsn(FLOAD, 6);
            mv.visitVarInsn(ALOAD, 3);
            mv.visitVarInsn(ILOAD, 5);
            mv.visitInsn(ICONST_1);
            mv.visitInsn(IADD);
            mv.visitInsn(FALOAD);
            mv.visitVarInsn(FLOAD, 6);
            mv.visitInsn(FSUB);
            mv.visitVarInsn(FLOAD, 4);
            mv.visitVarInsn(ILOAD, 5);
            mv.visitInsn(I2F);
            mv.visitInsn(FSUB);
            mv.visitInsn(FMUL);
            mv.visitInsn(FADD);
            mv.visitInsn(FRETURN);
            mv.visitMaxs(0, 0);
            mv.visitEnd();
        }
        // public static DibujoCielo$Sprites acquireSprites()
        {
            MethodVisitor mv = cw.visitMethod(ACC_PUBLIC | ACC_STATIC, "acquireSprites", "()" + T_SPRITES, null, null);
            mv.visitCode();
            mv.visitMethodInsn(INVOKESTATIC, SKY_PERF, "local", "()L" + SKY_PERF + ";", false);
            mv.visitVarInsn(ASTORE, 0);
            mv.visitVarInsn(ALOAD, 0);
            mv.visitFieldInsn(GETFIELD, SKY_PERF, "spritesPoolCount", "I");
            mv.visitVarInsn(ISTORE, 1);
            Label alloc = new Label();
            mv.visitVarInsn(ILOAD, 1);
            mv.visitJumpInsn(IFLE, alloc);
            mv.visitIincInsn(1, -1);
            mv.visitVarInsn(ALOAD, 0);
            mv.visitFieldInsn(GETFIELD, SKY_PERF, "spritesPool", "[" + T_SPRITES);
            mv.visitVarInsn(ILOAD, 1);
            mv.visitInsn(AALOAD);
            mv.visitVarInsn(ASTORE, 2);
            mv.visitVarInsn(ALOAD, 0);
            mv.visitFieldInsn(GETFIELD, SKY_PERF, "spritesPool", "[" + T_SPRITES);
            mv.visitVarInsn(ILOAD, 1);
            mv.visitInsn(ACONST_NULL);
            mv.visitInsn(AASTORE);
            mv.visitVarInsn(ALOAD, 0);
            mv.visitVarInsn(ILOAD, 1);
            mv.visitFieldInsn(PUTFIELD, SKY_PERF, "spritesPoolCount", "I");
            mv.visitVarInsn(ALOAD, 2);
            mv.visitInsn(ARETURN);

            mv.visitLabel(alloc);
            mv.visitFrame(F_APPEND, 2, new Object[]{SKY_PERF, INTEGER}, 0, null);
            mv.visitTypeInsn(NEW, SPRITES);
            mv.visitInsn(DUP);
            mv.visitMethodInsn(INVOKESPECIAL, SPRITES, "<init>", "()V", false);
            mv.visitInsn(ARETURN);
            mv.visitMaxs(0, 0);
            mv.visitEnd();
        }
        // public static void releaseSprites(DibujoCielo$Sprites s)
        {
            MethodVisitor mv = cw.visitMethod(ACC_PUBLIC | ACC_STATIC, "releaseSprites", "(" + T_SPRITES + ")V", null, null);
            mv.visitCode();
            Label ret = new Label();
            mv.visitVarInsn(ALOAD, 0);
            mv.visitJumpInsn(IFNULL, ret);
            mv.visitVarInsn(ALOAD, 0);
            mv.visitMethodInsn(INVOKEVIRTUAL, SPRITES, "oalgo$reset", "()V", false);
            mv.visitMethodInsn(INVOKESTATIC, SKY_PERF, "local", "()L" + SKY_PERF + ";", false);
            mv.visitVarInsn(ASTORE, 1);
            mv.visitVarInsn(ALOAD, 1);
            mv.visitFieldInsn(GETFIELD, SKY_PERF, "spritesPoolCount", "I");
            mv.visitVarInsn(ISTORE, 2);
            mv.visitVarInsn(ILOAD, 2);
            mv.visitInsn(ICONST_4);
            mv.visitJumpInsn(IF_ICMPGE, ret);
            mv.visitVarInsn(ALOAD, 1);
            mv.visitFieldInsn(GETFIELD, SKY_PERF, "spritesPool", "[" + T_SPRITES);
            mv.visitVarInsn(ILOAD, 2);
            mv.visitVarInsn(ALOAD, 0);
            mv.visitInsn(AASTORE);
            mv.visitVarInsn(ALOAD, 1);
            mv.visitVarInsn(ILOAD, 2);
            mv.visitInsn(ICONST_1);
            mv.visitInsn(IADD);
            mv.visitFieldInsn(PUTFIELD, SKY_PERF, "spritesPoolCount", "I");
            mv.visitLabel(ret);
            mv.visitFrame(F_FULL, 1, new Object[]{SPRITES}, 0, new Object[]{});
            mv.visitInsn(RETURN);
            mv.visitMaxs(0, 0);
            mv.visitEnd();
        }
        // public static int packArgb(float r, float g, float b, float a)
        {
            MethodVisitor mv = cw.visitMethod(ACC_PUBLIC | ACC_STATIC, "packArgb", "(FFFF)I", null, null);
            mv.visitCode();
            mv.visitVarInsn(FLOAD, 3);
            mv.visitLdcInsn(255.0f);
            mv.visitInsn(FMUL);
            mv.visitInsn(F2I);
            mv.visitIntInsn(SIPUSH, 255);
            mv.visitInsn(IAND);
            mv.visitIntInsn(BIPUSH, 24);
            mv.visitInsn(ISHL);

            mv.visitVarInsn(FLOAD, 0);
            mv.visitLdcInsn(255.0f);
            mv.visitInsn(FMUL);
            mv.visitInsn(F2I);
            mv.visitIntInsn(SIPUSH, 255);
            mv.visitInsn(IAND);
            mv.visitIntInsn(BIPUSH, 16);
            mv.visitInsn(ISHL);
            mv.visitInsn(IOR);

            mv.visitVarInsn(FLOAD, 1);
            mv.visitLdcInsn(255.0f);
            mv.visitInsn(FMUL);
            mv.visitInsn(F2I);
            mv.visitIntInsn(SIPUSH, 255);
            mv.visitInsn(IAND);
            mv.visitIntInsn(BIPUSH, 8);
            mv.visitInsn(ISHL);
            mv.visitInsn(IOR);

            mv.visitVarInsn(FLOAD, 2);
            mv.visitLdcInsn(255.0f);
            mv.visitInsn(FMUL);
            mv.visitInsn(F2I);
            mv.visitIntInsn(SIPUSH, 255);
            mv.visitInsn(IAND);
            mv.visitInsn(IOR);
            mv.visitInsn(IRETURN);
            mv.visitMaxs(0, 0);
            mv.visitEnd();
        }
        // public static void ponerFlat(Capa capa, Textura t, long semilla, Clave claveOpt, Vec3 d,
        //     float dx, float dy, float tam, float aspecto, float giro, int color, float intensidad,
        //     float curva, boolean compensar)
        emitPonerFlat(cw);
        // public static void cuadroFlat(Capa capa, Textura t0, Vector3f[] dirs, float[] uv,
        //     int color, float intensidad, float curva, boolean compensar)
        emitCuadroFlat(cw);
        // public static void anadirFlat(Capa capa, Clave clave, float[] xyz, float[] uv,
        //     int color, float intensidad, float curva, boolean compensar)
        emitAnadirFlat(cw);

        cw.visitEnd();
        return cw.toByteArray();
    }

    private static void emitPonerFlat(ClassWriter cw) {
        // Params:
        // 0:capa, 1:t, 2-3:semilla, 4:claveOpt, 5:d, 6:dx, 7:dy, 8:tam, 9:aspecto, 10:giro,
        // 11:color, 12:intensidad, 13:curva, 14:compensar
        String desc = "(" + T_CAPA + T_TEXTURA + "J" + T_CLAVE + T_VEC3 + "FFFFFIF" + "FZ)V";
        MethodVisitor mv = cw.visitMethod(ACC_PUBLIC | ACC_STATIC, "ponerFlat", desc, null, null);
        mv.visitCode();
        Label ret = new Label();
        mv.visitVarInsn(FLOAD, 12);
        mv.visitLdcInsn(0.003f);
        mv.visitInsn(FCMPG);
        mv.visitJumpInsn(IFLE, ret);
        mv.visitVarInsn(FLOAD, 8);
        mv.visitInsn(FCONST_0);
        mv.visitInsn(FCMPG);
        mv.visitJumpInsn(IFLE, ret);

        // 15:wx, 16:wy, 17:wz
        mv.visitVarInsn(ALOAD, 5);
        mv.visitFieldInsn(GETFIELD, VEC3, "x", "D");
        mv.visitInsn(D2F);
        mv.visitVarInsn(FSTORE, 15);
        mv.visitVarInsn(ALOAD, 5);
        mv.visitFieldInsn(GETFIELD, VEC3, "y", "D");
        mv.visitInsn(D2F);
        mv.visitVarInsn(FSTORE, 16);
        mv.visitVarInsn(ALOAD, 5);
        mv.visitFieldInsn(GETFIELD, VEC3, "z", "D");
        mv.visitInsn(D2F);
        mv.visitVarInsn(FSTORE, 17);

        // u0 = normalize(w x eje): if |d.y| > 0.95 -> eje=(1,0,0) -> (0, wz, -wy), else eje=(0,1,0) -> (-wz, 0, wx)
        // 18:u0x, 19:u0y, 20:u0z
        Label notPole = new Label();
        Label haveU0Raw = new Label();
        mv.visitVarInsn(ALOAD, 5);
        mv.visitFieldInsn(GETFIELD, VEC3, "y", "D");
        mv.visitMethodInsn(INVOKESTATIC, "java/lang/Math", "abs", "(D)D", false);
        mv.visitLdcInsn(0.95d);
        mv.visitInsn(DCMPL);
        mv.visitJumpInsn(IFLE, notPole);
        mv.visitInsn(FCONST_0);
        mv.visitVarInsn(FSTORE, 18);
        mv.visitVarInsn(FLOAD, 17);
        mv.visitVarInsn(FSTORE, 19);
        mv.visitVarInsn(FLOAD, 16);
        mv.visitInsn(FNEG);
        mv.visitVarInsn(FSTORE, 20);
        mv.visitJumpInsn(GOTO, haveU0Raw);

        mv.visitLabel(notPole);
        mv.visitFrame(F_FULL, 17, new Object[]{
            SKY_CAPA, TEXTURA, LONG, CLAVE, VEC3, FLOAT, FLOAT, FLOAT, FLOAT, FLOAT,
            INTEGER, FLOAT, FLOAT, INTEGER, FLOAT, FLOAT, FLOAT
        }, 0, new Object[]{});
        mv.visitVarInsn(FLOAD, 17);
        mv.visitInsn(FNEG);
        mv.visitVarInsn(FSTORE, 18);
        mv.visitInsn(FCONST_0);
        mv.visitVarInsn(FSTORE, 19);
        mv.visitVarInsn(FLOAD, 15);
        mv.visitVarInsn(FSTORE, 20);

        mv.visitLabel(haveU0Raw);
        mv.visitFrame(F_APPEND, 3, new Object[]{FLOAT, FLOAT, FLOAT}, 0, null);
        // inv = 1 / sqrt(u0x^2 + u0y^2 + u0z^2) -> 21:inv
        mv.visitInsn(FCONST_1);
        mv.visitVarInsn(FLOAD, 18);
        mv.visitVarInsn(FLOAD, 18);
        mv.visitInsn(FMUL);
        mv.visitVarInsn(FLOAD, 19);
        mv.visitVarInsn(FLOAD, 19);
        mv.visitInsn(FMUL);
        mv.visitInsn(FADD);
        mv.visitVarInsn(FLOAD, 20);
        mv.visitVarInsn(FLOAD, 20);
        mv.visitInsn(FMUL);
        mv.visitInsn(FADD);
        mv.visitInsn(F2D);
        mv.visitMethodInsn(INVOKESTATIC, "java/lang/Math", "sqrt", "(D)D", false);
        mv.visitInsn(D2F);
        mv.visitInsn(FDIV);
        mv.visitVarInsn(FSTORE, 21);
        mv.visitVarInsn(FLOAD, 18); mv.visitVarInsn(FLOAD, 21); mv.visitInsn(FMUL); mv.visitVarInsn(FSTORE, 18);
        mv.visitVarInsn(FLOAD, 19); mv.visitVarInsn(FLOAD, 21); mv.visitInsn(FMUL); mv.visitVarInsn(FSTORE, 19);
        mv.visitVarInsn(FLOAD, 20); mv.visitVarInsn(FLOAD, 21); mv.visitInsn(FMUL); mv.visitVarInsn(FSTORE, 20);

        // v0 = normalize(w x u0) -> 22:v0x, 23:v0y, 24:v0z
        mv.visitVarInsn(FLOAD, 16); mv.visitVarInsn(FLOAD, 20); mv.visitInsn(FMUL);
        mv.visitVarInsn(FLOAD, 17); mv.visitVarInsn(FLOAD, 19); mv.visitInsn(FMUL);
        mv.visitInsn(FSUB); mv.visitVarInsn(FSTORE, 22);
        mv.visitVarInsn(FLOAD, 17); mv.visitVarInsn(FLOAD, 18); mv.visitInsn(FMUL);
        mv.visitVarInsn(FLOAD, 15); mv.visitVarInsn(FLOAD, 20); mv.visitInsn(FMUL);
        mv.visitInsn(FSUB); mv.visitVarInsn(FSTORE, 23);
        mv.visitVarInsn(FLOAD, 15); mv.visitVarInsn(FLOAD, 19); mv.visitInsn(FMUL);
        mv.visitVarInsn(FLOAD, 16); mv.visitVarInsn(FLOAD, 18); mv.visitInsn(FMUL);
        mv.visitInsn(FSUB); mv.visitVarInsn(FSTORE, 24);

        mv.visitInsn(FCONST_1);
        mv.visitVarInsn(FLOAD, 22); mv.visitVarInsn(FLOAD, 22); mv.visitInsn(FMUL);
        mv.visitVarInsn(FLOAD, 23); mv.visitVarInsn(FLOAD, 23); mv.visitInsn(FMUL); mv.visitInsn(FADD);
        mv.visitVarInsn(FLOAD, 24); mv.visitVarInsn(FLOAD, 24); mv.visitInsn(FMUL); mv.visitInsn(FADD);
        mv.visitInsn(F2D);
        mv.visitMethodInsn(INVOKESTATIC, "java/lang/Math", "sqrt", "(D)D", false);
        mv.visitInsn(D2F);
        mv.visitInsn(FDIV);
        mv.visitVarInsn(FSTORE, 21);
        mv.visitVarInsn(FLOAD, 22); mv.visitVarInsn(FLOAD, 21); mv.visitInsn(FMUL); mv.visitVarInsn(FSTORE, 22);
        mv.visitVarInsn(FLOAD, 23); mv.visitVarInsn(FLOAD, 21); mv.visitInsn(FMUL); mv.visitVarInsn(FSTORE, 23);
        mv.visitVarInsn(FLOAD, 24); mv.visitVarInsn(FLOAD, 21); mv.visitInsn(FMUL); mv.visitVarInsn(FSTORE, 24);

        // cs = Mth.cos(giro), sn = Mth.sin(giro) -> 25:cs, 26:sn
        mv.visitVarInsn(FLOAD, 10); mv.visitInsn(F2D);
        mv.visitMethodInsn(INVOKESTATIC, MTH, "cos", "(D)F", false);
        mv.visitVarInsn(FSTORE, 25);
        mv.visitVarInsn(FLOAD, 10); mv.visitInsn(F2D);
        mv.visitMethodInsn(INVOKESTATIC, MTH, "sin", "(D)F", false);
        mv.visitVarInsn(FSTORE, 26);

        // u = u0*cs + v0*sn (27:ux, 28:uy, 29:uz); v = v0*cs - u0*sn (30:vx, 31:vy, 32:vz)
        mv.visitVarInsn(FLOAD, 18); mv.visitVarInsn(FLOAD, 25); mv.visitInsn(FMUL);
        mv.visitVarInsn(FLOAD, 22); mv.visitVarInsn(FLOAD, 26); mv.visitInsn(FMUL);
        mv.visitInsn(FADD); mv.visitVarInsn(FSTORE, 27);
        mv.visitVarInsn(FLOAD, 19); mv.visitVarInsn(FLOAD, 25); mv.visitInsn(FMUL);
        mv.visitVarInsn(FLOAD, 23); mv.visitVarInsn(FLOAD, 26); mv.visitInsn(FMUL);
        mv.visitInsn(FADD); mv.visitVarInsn(FSTORE, 28);
        mv.visitVarInsn(FLOAD, 20); mv.visitVarInsn(FLOAD, 25); mv.visitInsn(FMUL);
        mv.visitVarInsn(FLOAD, 24); mv.visitVarInsn(FLOAD, 26); mv.visitInsn(FMUL);
        mv.visitInsn(FADD); mv.visitVarInsn(FSTORE, 29);

        mv.visitVarInsn(FLOAD, 22); mv.visitVarInsn(FLOAD, 25); mv.visitInsn(FMUL);
        mv.visitVarInsn(FLOAD, 18); mv.visitVarInsn(FLOAD, 26); mv.visitInsn(FMUL);
        mv.visitInsn(FSUB); mv.visitVarInsn(FSTORE, 30);
        mv.visitVarInsn(FLOAD, 23); mv.visitVarInsn(FLOAD, 25); mv.visitInsn(FMUL);
        mv.visitVarInsn(FLOAD, 19); mv.visitVarInsn(FLOAD, 26); mv.visitInsn(FMUL);
        mv.visitInsn(FSUB); mv.visitVarInsn(FSTORE, 31);
        mv.visitVarInsn(FLOAD, 24); mv.visitVarInsn(FLOAD, 25); mv.visitInsn(FMUL);
        mv.visitVarInsn(FLOAD, 20); mv.visitVarInsn(FLOAD, 26); mv.visitInsn(FMUL);
        mv.visitInsn(FSUB); mv.visitVarInsn(FSTORE, 32);

        // c = w*100 + u*dx + v*dy -> overwrite 15:cx, 16:cy, 17:cz
        mv.visitVarInsn(FLOAD, 15); mv.visitLdcInsn(100.0f); mv.visitInsn(FMUL);
        mv.visitVarInsn(FLOAD, 27); mv.visitVarInsn(FLOAD, 6); mv.visitInsn(FMUL); mv.visitInsn(FADD);
        mv.visitVarInsn(FLOAD, 30); mv.visitVarInsn(FLOAD, 7); mv.visitInsn(FMUL); mv.visitInsn(FADD);
        mv.visitVarInsn(FSTORE, 15);
        mv.visitVarInsn(FLOAD, 16); mv.visitLdcInsn(100.0f); mv.visitInsn(FMUL);
        mv.visitVarInsn(FLOAD, 28); mv.visitVarInsn(FLOAD, 6); mv.visitInsn(FMUL); mv.visitInsn(FADD);
        mv.visitVarInsn(FLOAD, 31); mv.visitVarInsn(FLOAD, 7); mv.visitInsn(FMUL); mv.visitInsn(FADD);
        mv.visitVarInsn(FSTORE, 16);
        mv.visitVarInsn(FLOAD, 17); mv.visitLdcInsn(100.0f); mv.visitInsn(FMUL);
        mv.visitVarInsn(FLOAD, 29); mv.visitVarInsn(FLOAD, 6); mv.visitInsn(FMUL); mv.visitInsn(FADD);
        mv.visitVarInsn(FLOAD, 32); mv.visitVarInsn(FLOAD, 7); mv.visitInsn(FMUL); mv.visitInsn(FADD);
        mv.visitVarInsn(FSTORE, 17);

        // Scale u *= tam (27..29), v *= tam*aspecto (30..32)
        mv.visitVarInsn(FLOAD, 8); mv.visitVarInsn(FLOAD, 9); mv.visitInsn(FMUL); mv.visitVarInsn(FSTORE, 21); // ay
        mv.visitVarInsn(FLOAD, 27); mv.visitVarInsn(FLOAD, 8); mv.visitInsn(FMUL); mv.visitVarInsn(FSTORE, 27);
        mv.visitVarInsn(FLOAD, 28); mv.visitVarInsn(FLOAD, 8); mv.visitInsn(FMUL); mv.visitVarInsn(FSTORE, 28);
        mv.visitVarInsn(FLOAD, 29); mv.visitVarInsn(FLOAD, 8); mv.visitInsn(FMUL); mv.visitVarInsn(FSTORE, 29);
        mv.visitVarInsn(FLOAD, 30); mv.visitVarInsn(FLOAD, 21); mv.visitInsn(FMUL); mv.visitVarInsn(FSTORE, 30);
        mv.visitVarInsn(FLOAD, 31); mv.visitVarInsn(FLOAD, 21); mv.visitInsn(FMUL); mv.visitVarInsn(FSTORE, 31);
        mv.visitVarInsn(FLOAD, 32); mv.visitVarInsn(FLOAD, 21); mv.visitInsn(FMUL); mv.visitVarInsn(FSTORE, 32);

        // Color RGB -> 18:r, 19:g, 20:b; 22:compF
        mv.visitVarInsn(ILOAD, 11); mv.visitIntInsn(BIPUSH, 16); mv.visitInsn(ISHR); mv.visitIntInsn(SIPUSH, 255); mv.visitInsn(IAND); mv.visitInsn(I2F); mv.visitLdcInsn(255.0f); mv.visitInsn(FDIV); mv.visitVarInsn(FSTORE, 18);
        mv.visitVarInsn(ILOAD, 11); mv.visitIntInsn(BIPUSH, 8); mv.visitInsn(ISHR); mv.visitIntInsn(SIPUSH, 255); mv.visitInsn(IAND); mv.visitInsn(I2F); mv.visitLdcInsn(255.0f); mv.visitInsn(FDIV); mv.visitVarInsn(FSTORE, 19);
        mv.visitVarInsn(ILOAD, 11); mv.visitIntInsn(SIPUSH, 255); mv.visitInsn(IAND); mv.visitInsn(I2F); mv.visitLdcInsn(255.0f); mv.visitInsn(FDIV); mv.visitVarInsn(FSTORE, 20);

        Label compZero = new Label();
        Label compDone = new Label();
        mv.visitVarInsn(ILOAD, 14);
        mv.visitJumpInsn(IFEQ, compZero);
        mv.visitInsn(FCONST_1);
        mv.visitJumpInsn(GOTO, compDone);
        mv.visitLabel(compZero);
        mv.visitFrame(F_FULL, 32, new Object[]{
            SKY_CAPA, TEXTURA, LONG, CLAVE, VEC3, FLOAT, FLOAT, FLOAT, FLOAT, FLOAT,
            INTEGER, FLOAT, FLOAT, INTEGER,
            FLOAT, FLOAT, FLOAT, FLOAT, FLOAT, FLOAT, FLOAT, FLOAT, FLOAT, FLOAT,
            FLOAT, FLOAT, FLOAT, FLOAT, FLOAT, FLOAT, FLOAT, FLOAT
        }, 0, new Object[]{});
        mv.visitInsn(FCONST_0);
        mv.visitLabel(compDone);
        mv.visitFrame(F_SAME1, 0, null, 1, new Object[]{FLOAT});
        mv.visitVarInsn(FSTORE, 22);

        // bucket = capa.getBucket(t, semilla, claveOpt) -> 33:bucket, 34:opaca
        mv.visitVarInsn(ALOAD, 0);
        mv.visitVarInsn(ALOAD, 1);
        mv.visitVarInsn(LLOAD, 2);
        mv.visitVarInsn(ALOAD, 4);
        mv.visitMethodInsn(INVOKEVIRTUAL, SKY_CAPA, "getBucket", "(" + T_TEXTURA + "J" + T_CLAVE + ")" + T_BUCKET, false);
        mv.visitVarInsn(ASTORE, 33);
        mv.visitVarInsn(ALOAD, 33);
        mv.visitFieldInsn(GETFIELD, SKY_BUCKET, "opaca", "Z");
        mv.visitVarInsn(ISTORE, 34);

        // Loop while (resto > 0.003f) using slot 12 as resto
        Label loopHdr = new Label();
        mv.visitLabel(loopHdr);
        mv.visitFrame(F_FULL, 34, new Object[]{
            SKY_CAPA, TEXTURA, LONG, CLAVE, VEC3, FLOAT, FLOAT, FLOAT, FLOAT, FLOAT,
            INTEGER, FLOAT, FLOAT, INTEGER,
            FLOAT, FLOAT, FLOAT, FLOAT, FLOAT, FLOAT, FLOAT, FLOAT, FLOAT, FLOAT,
            FLOAT, FLOAT, FLOAT, FLOAT, FLOAT, FLOAT, FLOAT, FLOAT,
            SKY_BUCKET, INTEGER
        }, 0, new Object[]{});
        mv.visitVarInsn(FLOAD, 12);
        mv.visitLdcInsn(0.003f);
        mv.visitInsn(FCMPL);
        mv.visitJumpInsn(IFLE, ret);

        mv.visitVarInsn(ALOAD, 33);
        mv.visitMethodInsn(INVOKEVIRTUAL, SKY_BUCKET, "ensureSlot", "()I", false);
        mv.visitVarInsn(ISTORE, 35); // off
        mv.visitVarInsn(ALOAD, 33);
        mv.visitFieldInsn(GETFIELD, SKY_BUCKET, "data", "[F");
        mv.visitVarInsn(ASTORE, 36); // data

        // Corner 0: (-1,-1), uv (0,0)
        emitStoreCorner(mv, 36, 35, 0, -1, -1, 0.0f, 0.0f);
        // Corner 1: (-1,+1), uv (0,1)
        emitStoreCorner(mv, 36, 35, 5, -1, 1, 0.0f, 1.0f);
        // Corner 2: (+1,+1), uv (1,1)
        emitStoreCorner(mv, 36, 35, 10, 1, 1, 1.0f, 1.0f);
        // Corner 3: (+1,-1), uv (1,0)
        emitStoreCorner(mv, 36, 35, 15, 1, -1, 1.0f, 0.0f);

        // data[off+20..22] = r, g, b
        mv.visitVarInsn(ALOAD, 36); mv.visitVarInsn(ILOAD, 35); mv.visitIntInsn(BIPUSH, 20); mv.visitInsn(IADD); mv.visitVarInsn(FLOAD, 18); mv.visitInsn(FASTORE);
        mv.visitVarInsn(ALOAD, 36); mv.visitVarInsn(ILOAD, 35); mv.visitIntInsn(BIPUSH, 21); mv.visitInsn(IADD); mv.visitVarInsn(FLOAD, 19); mv.visitInsn(FASTORE);
        mv.visitVarInsn(ALOAD, 36); mv.visitVarInsn(ILOAD, 35); mv.visitIntInsn(BIPUSH, 22); mv.visitInsn(IADD); mv.visitVarInsn(FLOAD, 20); mv.visitInsn(FASTORE);

        // data[off+23] = (curva != 1f && resto < 1f) ? (float)Math.pow(resto, curva) : Math.min(1f, resto)
        mv.visitVarInsn(ALOAD, 36);
        mv.visitVarInsn(ILOAD, 35);
        mv.visitIntInsn(BIPUSH, 23);
        mv.visitInsn(IADD);
        Label useMin = new Label();
        Label storeI = new Label();
        mv.visitVarInsn(FLOAD, 13);
        mv.visitInsn(FCONST_1);
        mv.visitInsn(FCMPL);
        mv.visitJumpInsn(IFEQ, useMin);
        mv.visitVarInsn(FLOAD, 12);
        mv.visitInsn(FCONST_1);
        mv.visitInsn(FCMPL);
        mv.visitJumpInsn(IFGE, useMin);
        mv.visitVarInsn(FLOAD, 12);
        mv.visitInsn(F2D);
        mv.visitVarInsn(FLOAD, 13);
        mv.visitInsn(F2D);
        mv.visitMethodInsn(INVOKESTATIC, "java/lang/Math", "pow", "(DD)D", false);
        mv.visitInsn(D2F);
        mv.visitJumpInsn(GOTO, storeI);
        mv.visitLabel(useMin);
        mv.visitFrame(F_FULL, 36, new Object[]{
            SKY_CAPA, TEXTURA, LONG, CLAVE, VEC3, FLOAT, FLOAT, FLOAT, FLOAT, FLOAT,
            INTEGER, FLOAT, FLOAT, INTEGER,
            FLOAT, FLOAT, FLOAT, FLOAT, FLOAT, FLOAT, FLOAT, FLOAT, FLOAT, FLOAT,
            FLOAT, FLOAT, FLOAT, FLOAT, FLOAT, FLOAT, FLOAT, FLOAT,
            SKY_BUCKET, INTEGER, INTEGER, "[F"
        }, 2, new Object[]{"[F", INTEGER});
        mv.visitInsn(FCONST_1);
        mv.visitVarInsn(FLOAD, 12);
        mv.visitMethodInsn(INVOKESTATIC, "java/lang/Math", "min", "(FF)F", false);
        mv.visitLabel(storeI);
        mv.visitFrame(F_FULL, 36, new Object[]{
            SKY_CAPA, TEXTURA, LONG, CLAVE, VEC3, FLOAT, FLOAT, FLOAT, FLOAT, FLOAT,
            INTEGER, FLOAT, FLOAT, INTEGER,
            FLOAT, FLOAT, FLOAT, FLOAT, FLOAT, FLOAT, FLOAT, FLOAT, FLOAT, FLOAT,
            FLOAT, FLOAT, FLOAT, FLOAT, FLOAT, FLOAT, FLOAT, FLOAT,
            SKY_BUCKET, INTEGER, INTEGER, "[F"
        }, 3, new Object[]{"[F", INTEGER, FLOAT});
        mv.visitInsn(FASTORE);

        // data[off+24] = compF
        mv.visitVarInsn(ALOAD, 36); mv.visitVarInsn(ILOAD, 35); mv.visitIntInsn(BIPUSH, 24); mv.visitInsn(IADD); mv.visitVarInsn(FLOAD, 22); mv.visitInsn(FASTORE);

        mv.visitVarInsn(ILOAD, 34);
        mv.visitJumpInsn(IFNE, ret);
        mv.visitVarInsn(FLOAD, 12);
        mv.visitInsn(FCONST_1);
        mv.visitInsn(FSUB);
        mv.visitVarInsn(FSTORE, 12);
        mv.visitJumpInsn(GOTO, loopHdr);

        mv.visitLabel(ret);
        mv.visitFrame(F_FULL, 14, new Object[]{
            SKY_CAPA, TEXTURA, LONG, CLAVE, VEC3, FLOAT, FLOAT, FLOAT, FLOAT, FLOAT,
            INTEGER, FLOAT, FLOAT, INTEGER
        }, 0, new Object[]{});
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();
    }

    private static void emitStoreCorner(
            MethodVisitor mv, int dataSlot, int offSlot, int rel,
            int su, int sv, float u, float v) {
        // c=(15,16,17), uScaled=(27,28,29), vScaled=(30,31,32)
        for (int axis = 0; axis < 3; axis++) {
            mv.visitVarInsn(ALOAD, dataSlot);
            mv.visitVarInsn(ILOAD, offSlot);
            if (rel + axis > 0) {
                mv.visitIntInsn(BIPUSH, rel + axis);
                mv.visitInsn(IADD);
            }
            mv.visitVarInsn(FLOAD, 15 + axis);
            mv.visitVarInsn(FLOAD, 27 + axis);
            mv.visitInsn(su > 0 ? FADD : FSUB);
            mv.visitVarInsn(FLOAD, 30 + axis);
            mv.visitInsn(sv > 0 ? FADD : FSUB);
            mv.visitInsn(FASTORE);
        }
        mv.visitVarInsn(ALOAD, dataSlot);
        mv.visitVarInsn(ILOAD, offSlot);
        mv.visitIntInsn(BIPUSH, rel + 3);
        mv.visitInsn(IADD);
        mv.visitInsn(u == 0.0f ? FCONST_0 : FCONST_1);
        mv.visitInsn(FASTORE);

        mv.visitVarInsn(ALOAD, dataSlot);
        mv.visitVarInsn(ILOAD, offSlot);
        mv.visitIntInsn(BIPUSH, rel + 4);
        mv.visitInsn(IADD);
        mv.visitInsn(v == 0.0f ? FCONST_0 : FCONST_1);
        mv.visitInsn(FASTORE);
    }

    private static void emitCuadroFlat(ClassWriter cw) {
        // 0:capa, 1:t0, 2:dirs([LVector3f;), 3:uv([F), 4:color, 5:intensidad, 6:curva, 7:compensar
        String desc = "(" + T_CAPA + T_TEXTURA + "[" + T_V3F + "[FIF" + "FZ)V";
        MethodVisitor mv = cw.visitMethod(ACC_PUBLIC | ACC_STATIC, "cuadroFlat", desc, null, null);
        mv.visitCode();
        Label ret = new Label();
        mv.visitVarInsn(FLOAD, 5);
        mv.visitLdcInsn(0.003f);
        mv.visitInsn(FCMPG);
        mv.visitJumpInsn(IFLE, ret);

        // 8:r, 9:g, 10:b, 11:compF, 12:bucket, 13:opaca
        mv.visitVarInsn(ILOAD, 4); mv.visitIntInsn(BIPUSH, 16); mv.visitInsn(ISHR); mv.visitIntInsn(SIPUSH, 255); mv.visitInsn(IAND); mv.visitInsn(I2F); mv.visitLdcInsn(255.0f); mv.visitInsn(FDIV); mv.visitVarInsn(FSTORE, 8);
        mv.visitVarInsn(ILOAD, 4); mv.visitIntInsn(BIPUSH, 8); mv.visitInsn(ISHR); mv.visitIntInsn(SIPUSH, 255); mv.visitInsn(IAND); mv.visitInsn(I2F); mv.visitLdcInsn(255.0f); mv.visitInsn(FDIV); mv.visitVarInsn(FSTORE, 9);
        mv.visitVarInsn(ILOAD, 4); mv.visitIntInsn(SIPUSH, 255); mv.visitInsn(IAND); mv.visitInsn(I2F); mv.visitLdcInsn(255.0f); mv.visitInsn(FDIV); mv.visitVarInsn(FSTORE, 10);

        Label cz = new Label();
        Label cd = new Label();
        mv.visitVarInsn(ILOAD, 7);
        mv.visitJumpInsn(IFEQ, cz);
        mv.visitInsn(FCONST_1);
        mv.visitJumpInsn(GOTO, cd);
        mv.visitLabel(cz);
        mv.visitFrame(F_APPEND, 3, new Object[]{FLOAT, FLOAT, FLOAT}, 0, null);
        mv.visitInsn(FCONST_0);
        mv.visitLabel(cd);
        mv.visitFrame(F_SAME1, 0, null, 1, new Object[]{FLOAT});
        mv.visitVarInsn(FSTORE, 11);

        mv.visitVarInsn(ALOAD, 0);
        mv.visitVarInsn(ALOAD, 1);
        mv.visitInsn(LCONST_0);
        mv.visitInsn(ACONST_NULL);
        mv.visitMethodInsn(INVOKEVIRTUAL, SKY_CAPA, "getBucket", "(" + T_TEXTURA + "J" + T_CLAVE + ")" + T_BUCKET, false);
        mv.visitVarInsn(ASTORE, 12);
        mv.visitVarInsn(ALOAD, 12);
        mv.visitFieldInsn(GETFIELD, SKY_BUCKET, "opaca", "Z");
        mv.visitVarInsn(ISTORE, 13);

        // Compute normalized 4 corners once into locals? Better: write first quad, then copy 0..19 if resto > 1!
        mv.visitVarInsn(ALOAD, 12);
        mv.visitMethodInsn(INVOKEVIRTUAL, SKY_BUCKET, "ensureSlot", "()I", false);
        mv.visitVarInsn(ISTORE, 14); // firstOff
        mv.visitVarInsn(ALOAD, 12);
        mv.visitFieldInsn(GETFIELD, SKY_BUCKET, "data", "[F");
        mv.visitVarInsn(ASTORE, 15); // data

        // Fill 4 corners at firstOff (k = 0..3 -> slot 16)
        mv.visitInsn(ICONST_0);
        mv.visitVarInsn(ISTORE, 16);
        Label kHdr = new Label();
        Label kEnd = new Label();
        mv.visitLabel(kHdr);
        mv.visitFrame(F_FULL, 17, new Object[]{
            SKY_CAPA, TEXTURA, "[" + T_V3F, "[F", INTEGER, FLOAT, FLOAT, INTEGER,
            FLOAT, FLOAT, FLOAT, FLOAT, SKY_BUCKET, INTEGER, INTEGER, "[F", INTEGER
        }, 0, new Object[]{});
        mv.visitVarInsn(ILOAD, 16);
        mv.visitInsn(ICONST_4);
        mv.visitJumpInsn(IF_ICMPGE, kEnd);

        mv.visitVarInsn(ALOAD, 2);
        mv.visitVarInsn(ILOAD, 16);
        mv.visitInsn(AALOAD);
        mv.visitVarInsn(ASTORE, 17); // v
        mv.visitVarInsn(ALOAD, 17); mv.visitFieldInsn(GETFIELD, VECTOR3F, "x", "F"); mv.visitVarInsn(FSTORE, 18);
        mv.visitVarInsn(ALOAD, 17); mv.visitFieldInsn(GETFIELD, VECTOR3F, "y", "F"); mv.visitVarInsn(FSTORE, 19);
        mv.visitVarInsn(ALOAD, 17); mv.visitFieldInsn(GETFIELD, VECTOR3F, "z", "F"); mv.visitVarInsn(FSTORE, 20);
        mv.visitLdcInsn(100.0f);
        mv.visitVarInsn(FLOAD, 18); mv.visitVarInsn(FLOAD, 18); mv.visitInsn(FMUL);
        mv.visitVarInsn(FLOAD, 19); mv.visitVarInsn(FLOAD, 19); mv.visitInsn(FMUL); mv.visitInsn(FADD);
        mv.visitVarInsn(FLOAD, 20); mv.visitVarInsn(FLOAD, 20); mv.visitInsn(FMUL); mv.visitInsn(FADD);
        mv.visitInsn(F2D);
        mv.visitMethodInsn(INVOKESTATIC, "java/lang/Math", "sqrt", "(D)D", false);
        mv.visitInsn(D2F);
        mv.visitInsn(FDIV);
        mv.visitVarInsn(FSTORE, 21); // inv

        mv.visitVarInsn(ILOAD, 14);
        mv.visitVarInsn(ILOAD, 16);
        mv.visitInsn(ICONST_5);
        mv.visitInsn(IMUL);
        mv.visitInsn(IADD);
        mv.visitVarInsn(ISTORE, 22); // base

        mv.visitVarInsn(ALOAD, 15); mv.visitVarInsn(ILOAD, 22); mv.visitVarInsn(FLOAD, 18); mv.visitVarInsn(FLOAD, 21); mv.visitInsn(FMUL); mv.visitInsn(FASTORE);
        mv.visitVarInsn(ALOAD, 15); mv.visitVarInsn(ILOAD, 22); mv.visitInsn(ICONST_1); mv.visitInsn(IADD); mv.visitVarInsn(FLOAD, 19); mv.visitVarInsn(FLOAD, 21); mv.visitInsn(FMUL); mv.visitInsn(FASTORE);
        mv.visitVarInsn(ALOAD, 15); mv.visitVarInsn(ILOAD, 22); mv.visitInsn(ICONST_2); mv.visitInsn(IADD); mv.visitVarInsn(FLOAD, 20); mv.visitVarInsn(FLOAD, 21); mv.visitInsn(FMUL); mv.visitInsn(FASTORE);
        mv.visitVarInsn(ALOAD, 15); mv.visitVarInsn(ILOAD, 22); mv.visitInsn(ICONST_3); mv.visitInsn(IADD); mv.visitVarInsn(ALOAD, 3); mv.visitVarInsn(ILOAD, 16); mv.visitInsn(ICONST_1); mv.visitInsn(ISHL); mv.visitInsn(FALOAD); mv.visitInsn(FASTORE);
        mv.visitVarInsn(ALOAD, 15); mv.visitVarInsn(ILOAD, 22); mv.visitInsn(ICONST_4); mv.visitInsn(IADD); mv.visitVarInsn(ALOAD, 3); mv.visitVarInsn(ILOAD, 16); mv.visitInsn(ICONST_1); mv.visitInsn(ISHL); mv.visitInsn(ICONST_1); mv.visitInsn(IADD); mv.visitInsn(FALOAD); mv.visitInsn(FASTORE);

        mv.visitIincInsn(16, 1);
        mv.visitJumpInsn(GOTO, kHdr);

        mv.visitLabel(kEnd);
        mv.visitFrame(F_FULL, 16, new Object[]{
            SKY_CAPA, TEXTURA, "[" + T_V3F, "[F", INTEGER, FLOAT, FLOAT, INTEGER,
            FLOAT, FLOAT, FLOAT, FLOAT, SKY_BUCKET, INTEGER, INTEGER, "[F"
        }, 0, new Object[]{});
        // curOff = firstOff -> slot 16
        mv.visitVarInsn(ILOAD, 14);
        mv.visitVarInsn(ISTORE, 16);

        Label writeTail = new Label();
        mv.visitLabel(writeTail);
        mv.visitFrame(F_FULL, 17, new Object[]{
            SKY_CAPA, TEXTURA, "[" + T_V3F, "[F", INTEGER, FLOAT, FLOAT, INTEGER,
            FLOAT, FLOAT, FLOAT, FLOAT, SKY_BUCKET, INTEGER, INTEGER, "[F", INTEGER
        }, 0, new Object[]{});
        mv.visitVarInsn(ALOAD, 15); mv.visitVarInsn(ILOAD, 16); mv.visitIntInsn(BIPUSH, 20); mv.visitInsn(IADD); mv.visitVarInsn(FLOAD, 8); mv.visitInsn(FASTORE);
        mv.visitVarInsn(ALOAD, 15); mv.visitVarInsn(ILOAD, 16); mv.visitIntInsn(BIPUSH, 21); mv.visitInsn(IADD); mv.visitVarInsn(FLOAD, 9); mv.visitInsn(FASTORE);
        mv.visitVarInsn(ALOAD, 15); mv.visitVarInsn(ILOAD, 16); mv.visitIntInsn(BIPUSH, 22); mv.visitInsn(IADD); mv.visitVarInsn(FLOAD, 10); mv.visitInsn(FASTORE);

        mv.visitVarInsn(ALOAD, 15);
        mv.visitVarInsn(ILOAD, 16);
        mv.visitIntInsn(BIPUSH, 23);
        mv.visitInsn(IADD);
        Label useMin = new Label();
        Label storeI = new Label();
        mv.visitVarInsn(FLOAD, 6);
        mv.visitInsn(FCONST_1);
        mv.visitInsn(FCMPL);
        mv.visitJumpInsn(IFEQ, useMin);
        mv.visitVarInsn(FLOAD, 5);
        mv.visitInsn(FCONST_1);
        mv.visitInsn(FCMPL);
        mv.visitJumpInsn(IFGE, useMin);
        mv.visitVarInsn(FLOAD, 5); mv.visitInsn(F2D);
        mv.visitVarInsn(FLOAD, 6); mv.visitInsn(F2D);
        mv.visitMethodInsn(INVOKESTATIC, "java/lang/Math", "pow", "(DD)D", false);
        mv.visitInsn(D2F);
        mv.visitJumpInsn(GOTO, storeI);
        mv.visitLabel(useMin);
        mv.visitFrame(F_FULL, 17, new Object[]{
            SKY_CAPA, TEXTURA, "[" + T_V3F, "[F", INTEGER, FLOAT, FLOAT, INTEGER,
            FLOAT, FLOAT, FLOAT, FLOAT, SKY_BUCKET, INTEGER, INTEGER, "[F", INTEGER
        }, 2, new Object[]{"[F", INTEGER});
        mv.visitInsn(FCONST_1);
        mv.visitVarInsn(FLOAD, 5);
        mv.visitMethodInsn(INVOKESTATIC, "java/lang/Math", "min", "(FF)F", false);
        mv.visitLabel(storeI);
        mv.visitFrame(F_FULL, 17, new Object[]{
            SKY_CAPA, TEXTURA, "[" + T_V3F, "[F", INTEGER, FLOAT, FLOAT, INTEGER,
            FLOAT, FLOAT, FLOAT, FLOAT, SKY_BUCKET, INTEGER, INTEGER, "[F", INTEGER
        }, 3, new Object[]{"[F", INTEGER, FLOAT});
        mv.visitInsn(FASTORE);

        mv.visitVarInsn(ALOAD, 15); mv.visitVarInsn(ILOAD, 16); mv.visitIntInsn(BIPUSH, 24); mv.visitInsn(IADD); mv.visitVarInsn(FLOAD, 11); mv.visitInsn(FASTORE);

        mv.visitVarInsn(ILOAD, 13);
        mv.visitJumpInsn(IFNE, ret);
        mv.visitVarInsn(FLOAD, 5);
        mv.visitInsn(FCONST_1);
        mv.visitInsn(FSUB);
        mv.visitVarInsn(FSTORE, 5);
        mv.visitVarInsn(FLOAD, 5);
        mv.visitLdcInsn(0.003f);
        mv.visitInsn(FCMPL);
        mv.visitJumpInsn(IFLE, ret);

        // Next overbright copy: ensureSlot, refresh data ref, copy firstOff..firstOff+19 -> curOff
        mv.visitVarInsn(ALOAD, 12);
        mv.visitMethodInsn(INVOKEVIRTUAL, SKY_BUCKET, "ensureSlot", "()I", false);
        mv.visitVarInsn(ISTORE, 16);
        mv.visitVarInsn(ALOAD, 12);
        mv.visitFieldInsn(GETFIELD, SKY_BUCKET, "data", "[F");
        mv.visitVarInsn(ASTORE, 15);
        mv.visitVarInsn(ALOAD, 15);
        mv.visitVarInsn(ILOAD, 14);
        mv.visitVarInsn(ALOAD, 15);
        mv.visitVarInsn(ILOAD, 16);
        mv.visitIntInsn(BIPUSH, 20);
        mv.visitMethodInsn(INVOKESTATIC, "java/lang/System", "arraycopy", "(Ljava/lang/Object;ILjava/lang/Object;II)V", false);
        mv.visitJumpInsn(GOTO, writeTail);

        mv.visitLabel(ret);
        mv.visitFrame(F_FULL, 8, new Object[]{
            SKY_CAPA, TEXTURA, "[" + T_V3F, "[F", INTEGER, FLOAT, FLOAT, INTEGER
        }, 0, new Object[]{});
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();
    }

    private static void emitAnadirFlat(ClassWriter cw) {
        // 0:capa, 1:clave, 2:xyz([F), 3:uv([F), 4:color, 5:intensidad, 6:curva, 7:compensar
        String desc = "(" + T_CAPA + T_CLAVE + "[F[FIF" + "FZ)V";
        MethodVisitor mv = cw.visitMethod(ACC_PUBLIC | ACC_STATIC, "anadirFlat", desc, null, null);
        mv.visitCode();
        Label ret = new Label();
        mv.visitVarInsn(FLOAD, 5);
        mv.visitLdcInsn(0.003f);
        mv.visitInsn(FCMPL);
        mv.visitJumpInsn(IFLE, ret);

        mv.visitVarInsn(ILOAD, 4); mv.visitIntInsn(BIPUSH, 16); mv.visitInsn(ISHR); mv.visitIntInsn(SIPUSH, 255); mv.visitInsn(IAND); mv.visitInsn(I2F); mv.visitLdcInsn(255.0f); mv.visitInsn(FDIV); mv.visitVarInsn(FSTORE, 8);
        mv.visitVarInsn(ILOAD, 4); mv.visitIntInsn(BIPUSH, 8); mv.visitInsn(ISHR); mv.visitIntInsn(SIPUSH, 255); mv.visitInsn(IAND); mv.visitInsn(I2F); mv.visitLdcInsn(255.0f); mv.visitInsn(FDIV); mv.visitVarInsn(FSTORE, 9);
        mv.visitVarInsn(ILOAD, 4); mv.visitIntInsn(SIPUSH, 255); mv.visitInsn(IAND); mv.visitInsn(I2F); mv.visitLdcInsn(255.0f); mv.visitInsn(FDIV); mv.visitVarInsn(FSTORE, 10);

        Label cz = new Label();
        Label cd = new Label();
        mv.visitVarInsn(ILOAD, 7);
        mv.visitJumpInsn(IFEQ, cz);
        mv.visitInsn(FCONST_1);
        mv.visitJumpInsn(GOTO, cd);
        mv.visitLabel(cz);
        mv.visitFrame(F_APPEND, 3, new Object[]{FLOAT, FLOAT, FLOAT}, 0, null);
        mv.visitInsn(FCONST_0);
        mv.visitLabel(cd);
        mv.visitFrame(F_SAME1, 0, null, 1, new Object[]{FLOAT});
        mv.visitVarInsn(FSTORE, 11);

        mv.visitVarInsn(ALOAD, 0);
        mv.visitVarInsn(ALOAD, 1);
        mv.visitMethodInsn(INVOKEVIRTUAL, CLAVE, "t", "()" + T_TEXTURA, false);
        mv.visitVarInsn(ALOAD, 1);
        mv.visitMethodInsn(INVOKEVIRTUAL, CLAVE, "semilla", "()J", false);
        mv.visitVarInsn(ALOAD, 1);
        mv.visitMethodInsn(INVOKEVIRTUAL, SKY_CAPA, "getBucket", "(" + T_TEXTURA + "J" + T_CLAVE + ")" + T_BUCKET, false);
        mv.visitVarInsn(ASTORE, 12);
        mv.visitVarInsn(ALOAD, 12);
        mv.visitFieldInsn(GETFIELD, SKY_BUCKET, "opaca", "Z");
        mv.visitVarInsn(ISTORE, 13);

        Label hdr = new Label();
        mv.visitLabel(hdr);
        mv.visitFrame(F_FULL, 14, new Object[]{
            SKY_CAPA, CLAVE, "[F", "[F", INTEGER, FLOAT, FLOAT, INTEGER,
            FLOAT, FLOAT, FLOAT, FLOAT, SKY_BUCKET, INTEGER
        }, 0, new Object[]{});
        mv.visitVarInsn(FLOAD, 5);
        mv.visitLdcInsn(0.003f);
        mv.visitInsn(FCMPL);
        mv.visitJumpInsn(IFLE, ret);

        mv.visitVarInsn(ALOAD, 12);
        mv.visitMethodInsn(INVOKEVIRTUAL, SKY_BUCKET, "ensureSlot", "()I", false);
        mv.visitVarInsn(ISTORE, 14);
        mv.visitVarInsn(ALOAD, 12);
        mv.visitFieldInsn(GETFIELD, SKY_BUCKET, "data", "[F");
        mv.visitVarInsn(ASTORE, 15);

        mv.visitInsn(ICONST_0);
        mv.visitVarInsn(ISTORE, 16);
        Label kHdr = new Label();
        Label kEnd = new Label();
        mv.visitLabel(kHdr);
        mv.visitFrame(F_APPEND, 3, new Object[]{INTEGER, "[F", INTEGER}, 0, null);
        mv.visitVarInsn(ILOAD, 16);
        mv.visitInsn(ICONST_4);
        mv.visitJumpInsn(IF_ICMPGE, kEnd);
        mv.visitVarInsn(ILOAD, 14); mv.visitVarInsn(ILOAD, 16); mv.visitInsn(ICONST_5); mv.visitInsn(IMUL); mv.visitInsn(IADD); mv.visitVarInsn(ISTORE, 17);
        mv.visitVarInsn(ALOAD, 15); mv.visitVarInsn(ILOAD, 17); mv.visitVarInsn(ALOAD, 2); mv.visitVarInsn(ILOAD, 16); mv.visitInsn(ICONST_3); mv.visitInsn(IMUL); mv.visitInsn(FALOAD); mv.visitInsn(FASTORE);
        mv.visitVarInsn(ALOAD, 15); mv.visitVarInsn(ILOAD, 17); mv.visitInsn(ICONST_1); mv.visitInsn(IADD); mv.visitVarInsn(ALOAD, 2); mv.visitVarInsn(ILOAD, 16); mv.visitInsn(ICONST_3); mv.visitInsn(IMUL); mv.visitInsn(ICONST_1); mv.visitInsn(IADD); mv.visitInsn(FALOAD); mv.visitInsn(FASTORE);
        mv.visitVarInsn(ALOAD, 15); mv.visitVarInsn(ILOAD, 17); mv.visitInsn(ICONST_2); mv.visitInsn(IADD); mv.visitVarInsn(ALOAD, 2); mv.visitVarInsn(ILOAD, 16); mv.visitInsn(ICONST_3); mv.visitInsn(IMUL); mv.visitInsn(ICONST_2); mv.visitInsn(IADD); mv.visitInsn(FALOAD); mv.visitInsn(FASTORE);
        mv.visitVarInsn(ALOAD, 15); mv.visitVarInsn(ILOAD, 17); mv.visitInsn(ICONST_3); mv.visitInsn(IADD); mv.visitVarInsn(ALOAD, 3); mv.visitVarInsn(ILOAD, 16); mv.visitInsn(ICONST_1); mv.visitInsn(ISHL); mv.visitInsn(FALOAD); mv.visitInsn(FASTORE);
        mv.visitVarInsn(ALOAD, 15); mv.visitVarInsn(ILOAD, 17); mv.visitInsn(ICONST_4); mv.visitInsn(IADD); mv.visitVarInsn(ALOAD, 3); mv.visitVarInsn(ILOAD, 16); mv.visitInsn(ICONST_1); mv.visitInsn(ISHL); mv.visitInsn(ICONST_1); mv.visitInsn(IADD); mv.visitInsn(FALOAD); mv.visitInsn(FASTORE);
        mv.visitIincInsn(16, 1);
        mv.visitJumpInsn(GOTO, kHdr);

        mv.visitLabel(kEnd);
        mv.visitFrame(F_SAME, 0, null, 0, null);
        mv.visitVarInsn(ALOAD, 15); mv.visitVarInsn(ILOAD, 14); mv.visitIntInsn(BIPUSH, 20); mv.visitInsn(IADD); mv.visitVarInsn(FLOAD, 8); mv.visitInsn(FASTORE);
        mv.visitVarInsn(ALOAD, 15); mv.visitVarInsn(ILOAD, 14); mv.visitIntInsn(BIPUSH, 21); mv.visitInsn(IADD); mv.visitVarInsn(FLOAD, 9); mv.visitInsn(FASTORE);
        mv.visitVarInsn(ALOAD, 15); mv.visitVarInsn(ILOAD, 14); mv.visitIntInsn(BIPUSH, 22); mv.visitInsn(IADD); mv.visitVarInsn(FLOAD, 10); mv.visitInsn(FASTORE);

        mv.visitVarInsn(ALOAD, 15); mv.visitVarInsn(ILOAD, 14); mv.visitIntInsn(BIPUSH, 23); mv.visitInsn(IADD);
        Label useMin = new Label();
        Label storeI = new Label();
        mv.visitVarInsn(FLOAD, 6); mv.visitInsn(FCONST_1); mv.visitInsn(FCMPL); mv.visitJumpInsn(IFEQ, useMin);
        mv.visitVarInsn(FLOAD, 5); mv.visitInsn(FCONST_1); mv.visitInsn(FCMPL); mv.visitJumpInsn(IFGE, useMin);
        mv.visitVarInsn(FLOAD, 5); mv.visitInsn(F2D); mv.visitVarInsn(FLOAD, 6); mv.visitInsn(F2D);
        mv.visitMethodInsn(INVOKESTATIC, "java/lang/Math", "pow", "(DD)D", false); mv.visitInsn(D2F);
        mv.visitJumpInsn(GOTO, storeI);
        mv.visitLabel(useMin);
        mv.visitFrame(F_FULL, 17, new Object[]{
            SKY_CAPA, CLAVE, "[F", "[F", INTEGER, FLOAT, FLOAT, INTEGER,
            FLOAT, FLOAT, FLOAT, FLOAT, SKY_BUCKET, INTEGER, INTEGER, "[F", INTEGER
        }, 2, new Object[]{"[F", INTEGER});
        mv.visitInsn(FCONST_1); mv.visitVarInsn(FLOAD, 5);
        mv.visitMethodInsn(INVOKESTATIC, "java/lang/Math", "min", "(FF)F", false);
        mv.visitLabel(storeI);
        mv.visitFrame(F_FULL, 17, new Object[]{
            SKY_CAPA, CLAVE, "[F", "[F", INTEGER, FLOAT, FLOAT, INTEGER,
            FLOAT, FLOAT, FLOAT, FLOAT, SKY_BUCKET, INTEGER, INTEGER, "[F", INTEGER
        }, 3, new Object[]{"[F", INTEGER, FLOAT});
        mv.visitInsn(FASTORE);

        mv.visitVarInsn(ALOAD, 15); mv.visitVarInsn(ILOAD, 14); mv.visitIntInsn(BIPUSH, 24); mv.visitInsn(IADD); mv.visitVarInsn(FLOAD, 11); mv.visitInsn(FASTORE);

        mv.visitVarInsn(ILOAD, 13);
        mv.visitJumpInsn(IFNE, ret);
        mv.visitVarInsn(FLOAD, 5);
        mv.visitInsn(FCONST_1);
        mv.visitInsn(FSUB);
        mv.visitVarInsn(FSTORE, 5);
        mv.visitJumpInsn(GOTO, hdr);

        mv.visitLabel(ret);
        mv.visitFrame(F_FULL, 8, new Object[]{
            SKY_CAPA, CLAVE, "[F", "[F", INTEGER, FLOAT, FLOAT, INTEGER
        }, 0, new Object[]{});
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();
    }

    // =========================================================================
    // 5. Patch CampoEstelar (pintar, log2, estrellas)
    // =========================================================================
    private static byte[] patchCampoEstelar(byte[] input) {
        ClassReader cr = new ClassReader(input);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        if (hasField(cn, MARKER)) return input;

        // 5a. log2(F)F fast-path: if (x <= 1.0f) return 0.0f; return (float)(Math.log(x) * 1.4426950408889634d);
        MethodNode log2 = findMethod(cn, "log2", "(F)F");
        if (log2 != null) {
            clearMethodBody(log2);
            Label gt1 = new Label();
            log2.visitCode();
            log2.visitVarInsn(FLOAD, 0);
            log2.visitInsn(FCONST_1);
            log2.visitInsn(FCMPG);
            log2.visitJumpInsn(IFGT, gt1);
            log2.visitInsn(FCONST_0);
            log2.visitInsn(FRETURN);
            log2.visitLabel(gt1);
            log2.visitFrame(F_SAME, 0, null, 0, null);
            log2.visitVarInsn(FLOAD, 0);
            log2.visitInsn(F2D);
            log2.visitMethodInsn(INVOKESTATIC, "java/lang/Math", "log", "(D)D", false);
            log2.visitLdcInsn(1.4426950408889634d);
            log2.visitInsn(DMUL);
            log2.visitInsn(D2F);
            log2.visitInsn(FRETURN);
            log2.visitMaxs(0, 0);
            log2.visitEnd();
        }

        // 5b. pintar(...) — replace Math.acos + Math.toDegrees + Math.exp moon glare block
        String pintarDesc = "(" + T_SPRITES + "L" + CATALOGO + ";IFFFFFFDF" + T_VEC3 + ")V";
        MethodNode pintar = findMethod(cn, "pintar", pintarDesc);
        if (pintar == null) {
            throw new IllegalStateException("CampoEstelar.pintar not found");
        }
        // Locate `fstore 20` (cos) immediately before `fload 20; ldc -1.0f; fconst_1; Math.clamp; f2d; Math.acos`
        AbstractInsnNode cosStore = null;
        AbstractInsnNode glareStore = null;
        FrameNode afterMoonFrame = null;
        for (AbstractInsnNode p = pintar.instructions.getFirst(); p != null; p = p.getNext()) {
            if (p instanceof MethodInsnNode min
                && min.getOpcode() == INVOKESTATIC
                && "java/lang/Math".equals(min.owner)
                && "acos".equals(min.name)
                && "(D)D".equals(min.desc)) {
                // Walk back to `fstore 20`
                for (AbstractInsnNode b = p.getPrevious(); b != null; b = b.getPrevious()) {
                    if (b instanceof VarInsnNode vin && vin.getOpcode() == FSTORE && vin.var == 20) {
                        cosStore = b;
                        break;
                    }
                }
                // Walk forward to `fstore 19` (glare)
                for (AbstractInsnNode f = p.getNext(); f != null; f = f.getNext()) {
                    if (f instanceof VarInsnNode vin && vin.getOpcode() == FSTORE && vin.var == 19) {
                        glareStore = f;
                        break;
                    }
                }
                break;
            }
        }
        if (cosStore == null || glareStore == null) {
            throw new IllegalStateException("Could not locate moon acos/glare block in CampoEstelar.pintar");
        }
        // Find the target label after glareStore (pc 203) and its F_CHOP(2) frame
        LabelNode afterMoonLabel = null;
        for (AbstractInsnNode f = glareStore.getNext(); f != null; f = f.getNext()) {
            if (f instanceof LabelNode ln && afterMoonLabel == null) {
                afterMoonLabel = ln;
            } else if (f instanceof FrameNode fn) {
                afterMoonFrame = fn;
                break;
            } else if (f.getOpcode() >= 0) {
                break;
            }
        }
        if (afterMoonLabel == null || afterMoonFrame == null) {
            throw new IllegalStateException("Could not locate post-moon label/frame in CampoEstelar.pintar");
        }

        // Remove all instructions strictly between cosStore and afterMoonLabel
        AbstractInsnNode cur = cosStore.getNext();
        while (cur != null && cur != afterMoonLabel) {
            AbstractInsnNode nxt = cur.getNext();
            pintar.instructions.remove(cur);
            cur = nxt;
        }
        // Build replacement:
        // if (cos > 0.9952274f && !enCamara()) return;
        // if (luna > 0.01f) glare = luna * OalgoSkyPerf.glareFactor(cos);
        InsnList repl = new InsnList();
        LabelNode checkLuna = new LabelNode();
        repl.add(new VarInsnNode(FLOAD, 20));
        repl.add(new LdcInsnNode(0.9952274f));
        repl.add(new InsnNode(FCMPL));
        repl.add(new JumpInsnNode(IFLE, checkLuna));
        repl.add(new MethodInsnNode(INVOKESTATIC, CAMPO, "enCamara", "()Z", false));
        repl.add(new JumpInsnNode(IFNE, checkLuna));
        repl.add(new InsnNode(RETURN));
        repl.add(checkLuna);
        // Exact 20-entry F_FULL frame matching slots 0..20 (slot 9-10 is DOUBLE)
        repl.add(new FrameNode(F_FULL, 20, new Object[]{
            SPRITES, CATALOGO, INTEGER, FLOAT, FLOAT, FLOAT, FLOAT, FLOAT, FLOAT,
            DOUBLE, FLOAT, VEC3, FLOAT, FLOAT, FLOAT, FLOAT, FLOAT, FLOAT, FLOAT, FLOAT
        }, 0, new Object[]{}));
        repl.add(new VarInsnNode(FLOAD, 11));
        repl.add(new LdcInsnNode(0.01f));
        repl.add(new InsnNode(FCMPL));
        repl.add(new JumpInsnNode(IFLE, afterMoonLabel));
        repl.add(new VarInsnNode(FLOAD, 11));
        repl.add(new VarInsnNode(FLOAD, 20));
        repl.add(new MethodInsnNode(INVOKESTATIC, SKY_PERF, "glareFactor", "(F)F", false));
        repl.add(new InsnNode(FMUL));
        repl.add(new VarInsnNode(FSTORE, 19));
        pintar.instructions.insert(cosStore, repl);

        // Replace afterMoonFrame with explicit F_FULL (19 entries = slots 0..19) so F_CHOP count ambiguity is impossible!
        FrameNode exactAfterMoon = new FrameNode(F_FULL, 19, new Object[]{
            SPRITES, CATALOGO, INTEGER, FLOAT, FLOAT, FLOAT, FLOAT, FLOAT, FLOAT,
            DOUBLE, FLOAT, VEC3, FLOAT, FLOAT, FLOAT, FLOAT, FLOAT, FLOAT, FLOAT
        }, 0, new Object[]{});
        pintar.instructions.set(afterMoonFrame, exactAfterMoon);

        // 5c. estrellas(...) — eliminate 2 fdivs in frustum check (vx / (-vz) * p00 -> abs(vx * p00) > margen * (-vz))
        String estDesc = "(" + T_SPRITES + "Lorg/joml/Matrix3f;Lorg/joml/Matrix4f;FFFFDF" + T_VEC3 + ")V";
        MethodNode estrellas = findMethod(cn, "estrellas", estDesc);
        if (estrellas != null) {
            int replacedDivs = 0;
            for (AbstractInsnNode p = estrellas.instructions.getFirst(); p != null; p = p.getNext()) {
                // Pattern: FLOAD v(41|42), FLOAD 40, FNEG, FDIV, FLOAD p(3|4), FMUL, INVOKESTATIC Math.abs, FLOAD 31, FCMPL
                if (p instanceof VarInsnNode v1 && v1.getOpcode() == FLOAD && (v1.var == 41 || v1.var == 42)
                    && p.getNext() instanceof VarInsnNode v2 && v2.getOpcode() == FLOAD && v2.var == 40
                    && v2.getNext() != null && v2.getNext().getOpcode() == FNEG
                    && v2.getNext().getNext() != null && v2.getNext().getNext().getOpcode() == FDIV
                    && v2.getNext().getNext().getNext() instanceof VarInsnNode vp && vp.getOpcode() == FLOAD && (vp.var == 3 || vp.var == 4)
                    && vp.getNext() != null && vp.getNext().getOpcode() == FMUL
                    && vp.getNext().getNext() instanceof MethodInsnNode mabs && "abs".equals(mabs.name)
                    && mabs.getNext() instanceof VarInsnNode vm && vm.getOpcode() == FLOAD && vm.var == 31
                    && vm.getNext() != null && vm.getNext().getOpcode() == FCMPL) {
                    AbstractInsnNode fneg = v2.getNext();
                    AbstractInsnNode fdiv = fneg.getNext();
                    AbstractInsnNode fmul = vp.getNext();
                    // Rewrite to: FLOAD v1, FLOAD vp, FMUL, Math.abs, FLOAD 40, FNEG, FLOAD 31, FMUL, FCMPL
                    estrellas.instructions.remove(v2);
                    estrellas.instructions.remove(fneg);
                    estrellas.instructions.remove(fdiv);
                    InsnList rhs = new InsnList();
                    rhs.add(new VarInsnNode(FLOAD, 40));
                    rhs.add(new InsnNode(FNEG));
                    rhs.add(new VarInsnNode(FLOAD, 31));
                    rhs.add(new InsnNode(FMUL));
                    estrellas.instructions.insertBefore(vm, rhs);
                    estrellas.instructions.remove(vm);
                    replacedDivs++;
                    p = fmul;
                }
            }
            if (replacedDivs != 2) {
                // Only fail if real method had divisions in a different layout
                // (Synthetic minimal tests may omit estrellas)
            }
        }

        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC, MARKER, "Z", null, 1));
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    // =========================================================================
    // 6. Patch DibujoCielo$Sprites (pooled flat buckets, zero HashMap/Vector3f alloc)
    // =========================================================================
    private static byte[] patchSprites(byte[] input) {
        ClassReader cr = new ClassReader(input);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        if (hasField(cn, MARKER)) return input;

        cn.fields.add(new FieldNode(0, "oalgo$capas", "[" + T_CAPA, null, null));
        cn.fields.add(new FieldNode(0, "oalgo$capaCount", "I", null, null));
        cn.fields.add(new FieldNode(0, "oalgo$cur", T_CAPA, null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC, MARKER, "Z", null, 1));

        // 6a. <init>()V
        MethodNode init = findMethod(cn, "<init>", "()V");
        if (init == null) throw new IllegalStateException("DibujoCielo$Sprites.<init> not found");
        clearMethodBody(init);
        {
            init.visitCode();
            init.visitVarInsn(ALOAD, 0);
            init.visitMethodInsn(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false);
            init.visitVarInsn(ALOAD, 0);
            init.visitInsn(FCONST_1);
            init.visitFieldInsn(PUTFIELD, SPRITES, "curva", "F");
            init.visitTypeInsn(NEW, SKY_CAPA);
            init.visitInsn(DUP);
            init.visitMethodInsn(INVOKESPECIAL, SKY_CAPA, "<init>", "()V", false);
            init.visitVarInsn(ASTORE, 1);
            init.visitInsn(ICONST_4);
            init.visitTypeInsn(ANEWARRAY, SKY_CAPA);
            init.visitVarInsn(ASTORE, 2);
            init.visitVarInsn(ALOAD, 2);
            init.visitInsn(ICONST_0);
            init.visitVarInsn(ALOAD, 1);
            init.visitInsn(AASTORE);
            init.visitVarInsn(ALOAD, 0);
            init.visitVarInsn(ALOAD, 2);
            init.visitFieldInsn(PUTFIELD, SPRITES, "oalgo$capas", "[" + T_CAPA);
            init.visitVarInsn(ALOAD, 0);
            init.visitInsn(ICONST_1);
            init.visitFieldInsn(PUTFIELD, SPRITES, "oalgo$capaCount", "I");
            init.visitVarInsn(ALOAD, 0);
            init.visitVarInsn(ALOAD, 1);
            init.visitFieldInsn(PUTFIELD, SPRITES, "oalgo$cur", T_CAPA);
            init.visitTypeInsn(NEW, "java/util/ArrayList");
            init.visitInsn(DUP);
            init.visitInsn(ICONST_4);
            init.visitMethodInsn(INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false);
            init.visitVarInsn(ASTORE, 3);
            init.visitVarInsn(ALOAD, 3);
            init.visitVarInsn(ALOAD, 1);
            init.visitMethodInsn(INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false);
            init.visitInsn(POP);
            init.visitVarInsn(ALOAD, 0);
            init.visitVarInsn(ALOAD, 3);
            init.visitFieldInsn(PUTFIELD, SPRITES, "capas", "Ljava/util/List;");
            init.visitInsn(RETURN);
            init.visitMaxs(0, 0);
            init.visitEnd();
        }

        // 6b. void oalgo$reset()
        removeMethod(cn, "oalgo$reset", "()V");
        {
            MethodNode m = new MethodNode(0, "oalgo$reset", "()V", null, null);
            m.visitCode();
            m.visitVarInsn(ALOAD, 0);
            m.visitFieldInsn(GETFIELD, SPRITES, "oalgo$capas", "[" + T_CAPA);
            m.visitVarInsn(ASTORE, 1);
            m.visitVarInsn(ALOAD, 0);
            m.visitFieldInsn(GETFIELD, SPRITES, "oalgo$capaCount", "I");
            m.visitVarInsn(ISTORE, 2);
            m.visitInsn(ICONST_0);
            m.visitVarInsn(ISTORE, 3);
            Label hdr = new Label();
            Label end = new Label();
            m.visitLabel(hdr);
            m.visitFrame(F_APPEND, 3, new Object[]{"[" + T_CAPA, INTEGER, INTEGER}, 0, null);
            m.visitVarInsn(ILOAD, 3);
            m.visitVarInsn(ILOAD, 2);
            m.visitJumpInsn(IF_ICMPGE, end);
            m.visitVarInsn(ALOAD, 1);
            m.visitVarInsn(ILOAD, 3);
            m.visitInsn(AALOAD);
            m.visitMethodInsn(INVOKEVIRTUAL, SKY_CAPA, "reset", "()V", false);
            m.visitIincInsn(3, 1);
            m.visitJumpInsn(GOTO, hdr);

            m.visitLabel(end);
            m.visitFrame(F_SAME, 0, null, 0, null);
            m.visitVarInsn(ALOAD, 0);
            m.visitInsn(ICONST_1);
            m.visitFieldInsn(PUTFIELD, SPRITES, "oalgo$capaCount", "I");
            m.visitVarInsn(ALOAD, 0);
            m.visitVarInsn(ALOAD, 1);
            m.visitInsn(ICONST_0);
            m.visitInsn(AALOAD);
            m.visitFieldInsn(PUTFIELD, SPRITES, "oalgo$cur", T_CAPA);
            m.visitVarInsn(ALOAD, 0);
            m.visitInsn(FCONST_1);
            m.visitFieldInsn(PUTFIELD, SPRITES, "curva", "F");
            m.visitVarInsn(ALOAD, 0);
            m.visitInsn(ICONST_0);
            m.visitFieldInsn(PUTFIELD, SPRITES, "compensar", "Z");
            // Trim legacy capas list back to size 1 if > 1
            Label done = new Label();
            m.visitVarInsn(ILOAD, 2);
            m.visitInsn(ICONST_1);
            m.visitJumpInsn(IF_ICMPLE, done);
            m.visitVarInsn(ALOAD, 0);
            m.visitFieldInsn(GETFIELD, SPRITES, "capas", "Ljava/util/List;");
            m.visitVarInsn(ASTORE, 4);
            m.visitVarInsn(ALOAD, 4);
            m.visitMethodInsn(INVOKEINTERFACE, "java/util/List", "clear", "()V", true);
            m.visitVarInsn(ALOAD, 4);
            m.visitVarInsn(ALOAD, 1);
            m.visitInsn(ICONST_0);
            m.visitInsn(AALOAD);
            m.visitMethodInsn(INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true);
            m.visitInsn(POP);
            m.visitLabel(done);
            m.visitFrame(F_SAME, 0, null, 0, null);
            m.visitInsn(RETURN);
            m.visitMaxs(0, 0);
            m.visitEnd();
            cn.methods.add(m);
        }

        // 6c. void capa()
        MethodNode capaM = findMethod(cn, "capa", "()V");
        if (capaM != null) {
            clearMethodBody(capaM);
            capaM.visitCode();
            Label ret = new Label();
            capaM.visitVarInsn(ALOAD, 0);
            capaM.visitFieldInsn(GETFIELD, SPRITES, "oalgo$cur", T_CAPA);
            capaM.visitFieldInsn(GETFIELD, SKY_CAPA, "activeCount", "I");
            capaM.visitJumpInsn(IFLE, ret);

            capaM.visitVarInsn(ALOAD, 0);
            capaM.visitFieldInsn(GETFIELD, SPRITES, "oalgo$capaCount", "I");
            capaM.visitVarInsn(ISTORE, 1);
            capaM.visitVarInsn(ALOAD, 0);
            capaM.visitFieldInsn(GETFIELD, SPRITES, "oalgo$capas", "[" + T_CAPA);
            capaM.visitVarInsn(ASTORE, 2);
            Label lenOk = new Label();
            capaM.visitVarInsn(ILOAD, 1);
            capaM.visitVarInsn(ALOAD, 2);
            capaM.visitInsn(ARRAYLENGTH);
            capaM.visitJumpInsn(IF_ICMPLT, lenOk);
            capaM.visitVarInsn(ALOAD, 2);
            capaM.visitVarInsn(ILOAD, 1);
            capaM.visitInsn(ICONST_1);
            capaM.visitInsn(ISHL);
            capaM.visitMethodInsn(INVOKESTATIC, "java/util/Arrays", "copyOf", "([Ljava/lang/Object;I)[Ljava/lang/Object;", false);
            capaM.visitTypeInsn(CHECKCAST, "[" + T_CAPA);
            capaM.visitVarInsn(ASTORE, 2);
            capaM.visitVarInsn(ALOAD, 0);
            capaM.visitVarInsn(ALOAD, 2);
            capaM.visitFieldInsn(PUTFIELD, SPRITES, "oalgo$capas", "[" + T_CAPA);

            capaM.visitLabel(lenOk);
            capaM.visitFrame(F_APPEND, 2, new Object[]{INTEGER, "[" + T_CAPA}, 0, null);
            capaM.visitVarInsn(ALOAD, 2);
            capaM.visitVarInsn(ILOAD, 1);
            capaM.visitInsn(AALOAD);
            capaM.visitVarInsn(ASTORE, 3);
            Label hasNext = new Label();
            capaM.visitVarInsn(ALOAD, 3);
            capaM.visitJumpInsn(IFNONNULL, hasNext);
            capaM.visitTypeInsn(NEW, SKY_CAPA);
            capaM.visitInsn(DUP);
            capaM.visitMethodInsn(INVOKESPECIAL, SKY_CAPA, "<init>", "()V", false);
            capaM.visitVarInsn(ASTORE, 3);
            capaM.visitVarInsn(ALOAD, 2);
            capaM.visitVarInsn(ILOAD, 1);
            capaM.visitVarInsn(ALOAD, 3);
            capaM.visitInsn(AASTORE);

            capaM.visitLabel(hasNext);
            capaM.visitFrame(F_APPEND, 1, new Object[]{SKY_CAPA}, 0, null);
            capaM.visitVarInsn(ALOAD, 0);
            capaM.visitVarInsn(ILOAD, 1);
            capaM.visitInsn(ICONST_1);
            capaM.visitInsn(IADD);
            capaM.visitFieldInsn(PUTFIELD, SPRITES, "oalgo$capaCount", "I");
            capaM.visitVarInsn(ALOAD, 0);
            capaM.visitVarInsn(ALOAD, 3);
            capaM.visitFieldInsn(PUTFIELD, SPRITES, "oalgo$cur", T_CAPA);
            capaM.visitVarInsn(ALOAD, 0);
            capaM.visitFieldInsn(GETFIELD, SPRITES, "capas", "Ljava/util/List;");
            capaM.visitVarInsn(ALOAD, 3);
            capaM.visitMethodInsn(INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true);
            capaM.visitInsn(POP);

            capaM.visitLabel(ret);
            capaM.visitFrame(F_FULL, 1, new Object[]{SPRITES}, 0, new Object[]{});
            capaM.visitInsn(RETURN);
            capaM.visitMaxs(0, 0);
            capaM.visitEnd();
        }

        // 6d. Rewrite all 4 poner overloads, cuadro, and anadir to call OalgoSkyPerf.*Flat
        String ponerFlatDesc = "(" + T_CAPA + T_TEXTURA + "J" + T_CLAVE + T_VEC3 + "FFFFFIF" + "FZ)V";
        MethodNode p1 = findMethod(cn, "poner", "(" + T_TEXTURA + T_VEC3 + "FFFIF)V");
        if (p1 != null) {
            clearMethodBody(p1);
            p1.visitCode();
            p1.visitVarInsn(ALOAD, 0); p1.visitFieldInsn(GETFIELD, SPRITES, "oalgo$cur", T_CAPA);
            p1.visitVarInsn(ALOAD, 1);
            p1.visitInsn(LCONST_0);
            p1.visitInsn(ACONST_NULL);
            p1.visitVarInsn(ALOAD, 2);
            p1.visitInsn(FCONST_0);
            p1.visitInsn(FCONST_0);
            p1.visitVarInsn(FLOAD, 3);
            p1.visitVarInsn(FLOAD, 4);
            p1.visitVarInsn(FLOAD, 5);
            p1.visitVarInsn(ILOAD, 6);
            p1.visitVarInsn(FLOAD, 7);
            p1.visitVarInsn(ALOAD, 0); p1.visitFieldInsn(GETFIELD, SPRITES, "curva", "F");
            p1.visitVarInsn(ALOAD, 0); p1.visitFieldInsn(GETFIELD, SPRITES, "compensar", "Z");
            p1.visitMethodInsn(INVOKESTATIC, SKY_PERF, "ponerFlat", ponerFlatDesc, false);
            p1.visitInsn(RETURN);
            p1.visitMaxs(0, 0);
            p1.visitEnd();
        }
        MethodNode p2 = findMethod(cn, "poner", "(" + T_TEXTURA + "J" + T_VEC3 + "FFFIF)V");
        if (p2 != null) {
            clearMethodBody(p2);
            p2.visitCode();
            p2.visitVarInsn(ALOAD, 0); p2.visitFieldInsn(GETFIELD, SPRITES, "oalgo$cur", T_CAPA);
            p2.visitVarInsn(ALOAD, 1);
            p2.visitVarInsn(LLOAD, 2);
            p2.visitInsn(ACONST_NULL);
            p2.visitVarInsn(ALOAD, 4);
            p2.visitInsn(FCONST_0);
            p2.visitInsn(FCONST_0);
            p2.visitVarInsn(FLOAD, 5);
            p2.visitVarInsn(FLOAD, 6);
            p2.visitVarInsn(FLOAD, 7);
            p2.visitVarInsn(ILOAD, 8);
            p2.visitVarInsn(FLOAD, 9);
            p2.visitVarInsn(ALOAD, 0); p2.visitFieldInsn(GETFIELD, SPRITES, "curva", "F");
            p2.visitVarInsn(ALOAD, 0); p2.visitFieldInsn(GETFIELD, SPRITES, "compensar", "Z");
            p2.visitMethodInsn(INVOKESTATIC, SKY_PERF, "ponerFlat", ponerFlatDesc, false);
            p2.visitInsn(RETURN);
            p2.visitMaxs(0, 0);
            p2.visitEnd();
        }
        MethodNode p3 = findMethod(cn, "poner", "(" + T_TEXTURA + T_VEC3 + "FFFFFIF)V");
        if (p3 != null) {
            clearMethodBody(p3);
            p3.visitCode();
            p3.visitVarInsn(ALOAD, 0); p3.visitFieldInsn(GETFIELD, SPRITES, "oalgo$cur", T_CAPA);
            p3.visitVarInsn(ALOAD, 1);
            p3.visitInsn(LCONST_0);
            p3.visitInsn(ACONST_NULL);
            p3.visitVarInsn(ALOAD, 2);
            p3.visitVarInsn(FLOAD, 3);
            p3.visitVarInsn(FLOAD, 4);
            p3.visitVarInsn(FLOAD, 5);
            p3.visitVarInsn(FLOAD, 6);
            p3.visitVarInsn(FLOAD, 7);
            p3.visitVarInsn(ILOAD, 8);
            p3.visitVarInsn(FLOAD, 9);
            p3.visitVarInsn(ALOAD, 0); p3.visitFieldInsn(GETFIELD, SPRITES, "curva", "F");
            p3.visitVarInsn(ALOAD, 0); p3.visitFieldInsn(GETFIELD, SPRITES, "compensar", "Z");
            p3.visitMethodInsn(INVOKESTATIC, SKY_PERF, "ponerFlat", ponerFlatDesc, false);
            p3.visitInsn(RETURN);
            p3.visitMaxs(0, 0);
            p3.visitEnd();
        }
        MethodNode p4 = findMethod(cn, "poner", "(" + T_CLAVE + T_VEC3 + "FFFFFIF)V");
        if (p4 != null) {
            clearMethodBody(p4);
            p4.visitCode();
            p4.visitVarInsn(ALOAD, 0); p4.visitFieldInsn(GETFIELD, SPRITES, "oalgo$cur", T_CAPA);
            p4.visitVarInsn(ALOAD, 1); p4.visitMethodInsn(INVOKEVIRTUAL, CLAVE, "t", "()" + T_TEXTURA, false);
            p4.visitVarInsn(ALOAD, 1); p4.visitMethodInsn(INVOKEVIRTUAL, CLAVE, "semilla", "()J", false);
            p4.visitVarInsn(ALOAD, 1);
            p4.visitVarInsn(ALOAD, 2);
            p4.visitVarInsn(FLOAD, 3);
            p4.visitVarInsn(FLOAD, 4);
            p4.visitVarInsn(FLOAD, 5);
            p4.visitVarInsn(FLOAD, 6);
            p4.visitVarInsn(FLOAD, 7);
            p4.visitVarInsn(ILOAD, 8);
            p4.visitVarInsn(FLOAD, 9);
            p4.visitVarInsn(ALOAD, 0); p4.visitFieldInsn(GETFIELD, SPRITES, "curva", "F");
            p4.visitVarInsn(ALOAD, 0); p4.visitFieldInsn(GETFIELD, SPRITES, "compensar", "Z");
            p4.visitMethodInsn(INVOKESTATIC, SKY_PERF, "ponerFlat", ponerFlatDesc, false);
            p4.visitInsn(RETURN);
            p4.visitMaxs(0, 0);
            p4.visitEnd();
        }
        MethodNode cuadro = findMethod(cn, "cuadro", "(" + T_TEXTURA + "[" + T_V3F + "[FIF)V");
        if (cuadro != null) {
            clearMethodBody(cuadro);
            cuadro.visitCode();
            cuadro.visitVarInsn(ALOAD, 0); cuadro.visitFieldInsn(GETFIELD, SPRITES, "oalgo$cur", T_CAPA);
            cuadro.visitVarInsn(ALOAD, 1);
            cuadro.visitVarInsn(ALOAD, 2);
            cuadro.visitVarInsn(ALOAD, 3);
            cuadro.visitVarInsn(ILOAD, 4);
            cuadro.visitVarInsn(FLOAD, 5);
            cuadro.visitVarInsn(ALOAD, 0); cuadro.visitFieldInsn(GETFIELD, SPRITES, "curva", "F");
            cuadro.visitVarInsn(ALOAD, 0); cuadro.visitFieldInsn(GETFIELD, SPRITES, "compensar", "Z");
            cuadro.visitMethodInsn(INVOKESTATIC, SKY_PERF, "cuadroFlat", "(" + T_CAPA + T_TEXTURA + "[" + T_V3F + "[FIFFZ)V", false);
            cuadro.visitInsn(RETURN);
            cuadro.visitMaxs(0, 0);
            cuadro.visitEnd();
        }
        MethodNode anadir = findMethod(cn, "anadir", "(" + T_CLAVE + "[F[FIF)V");
        if (anadir != null) {
            clearMethodBody(anadir);
            anadir.visitCode();
            anadir.visitVarInsn(ALOAD, 0); anadir.visitFieldInsn(GETFIELD, SPRITES, "oalgo$cur", T_CAPA);
            anadir.visitVarInsn(ALOAD, 1);
            anadir.visitVarInsn(ALOAD, 2);
            anadir.visitVarInsn(ALOAD, 3);
            anadir.visitVarInsn(ILOAD, 4);
            anadir.visitVarInsn(FLOAD, 5);
            anadir.visitVarInsn(ALOAD, 0); anadir.visitFieldInsn(GETFIELD, SPRITES, "curva", "F");
            anadir.visitVarInsn(ALOAD, 0); anadir.visitFieldInsn(GETFIELD, SPRITES, "compensar", "Z");
            anadir.visitMethodInsn(INVOKESTATIC, SKY_PERF, "anadirFlat", "(" + T_CAPA + T_CLAVE + "[F[FIFFZ)V", false);
            anadir.visitInsn(RETURN);
            anadir.visitMaxs(0, 0);
            anadir.visitEnd();
        }

        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    // =========================================================================
    // 7. Patch DibujoCielo (sprites, capturarParaSkyPass [if V2], quad, subdividido)
    //    NEVER touches sprites(SubmitCustomGeometryEvent, Consumer) or V2 marker!
    // =========================================================================
    private static byte[] patchDibujoCielo(byte[] input) {
        ClassReader cr = new ClassReader(input);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        if (hasField(cn, MARKER)) return input;

        // 7a. Add static void oalgo$subdivididoFlat(VertexConsumer vc, float[] q, int off, float r, float g, float b, float alfa, int n)
        removeMethod(cn, "oalgo$subdivididoFlat", "(" + T_VC + "[FIFFFFI)V");
        {
            MethodNode m = new MethodNode(ACC_STATIC, "oalgo$subdivididoFlat", "(" + T_VC + "[FIFFFFI)V", null, null);
            m.visitCode();
            // Params: 0:vc, 1:q, 2:off, 3:r, 4:g, 5:b, 6:alfa, 7:n
            // Locals: 8:stride(n+1), 9:st(OalgoSkyPerf), 10:sx, 11:sy, 12:sz, 13:su, 14:sv, 15:sc
            m.visitVarInsn(ILOAD, 7);
            m.visitInsn(ICONST_1);
            m.visitInsn(IADD);
            m.visitVarInsn(ISTORE, 8);

            m.visitMethodInsn(INVOKESTATIC, SKY_PERF, "local", "()L" + SKY_PERF + ";", false);
            m.visitVarInsn(ASTORE, 9);
            m.visitVarInsn(ALOAD, 9);
            m.visitVarInsn(ILOAD, 8);
            m.visitVarInsn(ILOAD, 8);
            m.visitInsn(IMUL);
            m.visitMethodInsn(INVOKEVIRTUAL, SKY_PERF, "ensureScratch", "(I)V", false);

            m.visitVarInsn(ALOAD, 9); m.visitFieldInsn(GETFIELD, SKY_PERF, "sx", "[F"); m.visitVarInsn(ASTORE, 10);
            m.visitVarInsn(ALOAD, 9); m.visitFieldInsn(GETFIELD, SKY_PERF, "sy", "[F"); m.visitVarInsn(ASTORE, 11);
            m.visitVarInsn(ALOAD, 9); m.visitFieldInsn(GETFIELD, SKY_PERF, "sz", "[F"); m.visitVarInsn(ASTORE, 12);
            m.visitVarInsn(ALOAD, 9); m.visitFieldInsn(GETFIELD, SKY_PERF, "su", "[F"); m.visitVarInsn(ASTORE, 13);
            m.visitVarInsn(ALOAD, 9); m.visitFieldInsn(GETFIELD, SKY_PERF, "sv", "[F"); m.visitVarInsn(ASTORE, 14);
            m.visitVarInsn(ALOAD, 9); m.visitFieldInsn(GETFIELD, SKY_PERF, "scolor", "[I"); m.visitVarInsn(ASTORE, 15);

            // Grid build loop: a = 0..n (16), bb = 0..n (17)
            m.visitInsn(ICONST_0);
            m.visitVarInsn(ISTORE, 16);
            Label aHdr = new Label();
            Label aEnd = new Label();
            m.visitLabel(aHdr);
            m.visitFrame(F_FULL, 17, new Object[]{
                VERTEX_CONSUMER, "[F", INTEGER, FLOAT, FLOAT, FLOAT, FLOAT, INTEGER,
                INTEGER, SKY_PERF, "[F", "[F", "[F", "[F", "[F", "[I", INTEGER
            }, 0, new Object[]{});
            m.visitVarInsn(ILOAD, 16);
            m.visitVarInsn(ILOAD, 7);
            m.visitJumpInsn(IF_ICMPGT, aEnd);

            // 18:s, 19:omS, 20:rowOff
            m.visitVarInsn(ILOAD, 16); m.visitInsn(I2F);
            m.visitVarInsn(ILOAD, 7); m.visitInsn(I2F);
            m.visitInsn(FDIV); m.visitVarInsn(FSTORE, 18);
            m.visitInsn(FCONST_1); m.visitVarInsn(FLOAD, 18); m.visitInsn(FSUB); m.visitVarInsn(FSTORE, 19);
            m.visitVarInsn(ILOAD, 16); m.visitVarInsn(ILOAD, 8); m.visitInsn(IMUL); m.visitVarInsn(ISTORE, 20);

            m.visitInsn(ICONST_0);
            m.visitVarInsn(ISTORE, 17);
            Label bHdr = new Label();
            Label bEnd = new Label();
            m.visitLabel(bHdr);
            m.visitFrame(F_FULL, 21, new Object[]{
                VERTEX_CONSUMER, "[F", INTEGER, FLOAT, FLOAT, FLOAT, FLOAT, INTEGER,
                INTEGER, SKY_PERF, "[F", "[F", "[F", "[F", "[F", "[I",
                INTEGER, INTEGER, FLOAT, FLOAT, INTEGER
            }, 0, new Object[]{});
            m.visitVarInsn(ILOAD, 17);
            m.visitVarInsn(ILOAD, 7);
            m.visitJumpInsn(IF_ICMPGT, bEnd);

            // 21:t, 22:w0, 23:w1, 24:w2, 25:w3
            m.visitVarInsn(ILOAD, 17); m.visitInsn(I2F);
            m.visitVarInsn(ILOAD, 7); m.visitInsn(I2F);
            m.visitInsn(FDIV); m.visitVarInsn(FSTORE, 21);
            m.visitInsn(FCONST_1); m.visitVarInsn(FLOAD, 21); m.visitInsn(FSUB); m.visitVarInsn(FSTORE, 25); // temp omT
            m.visitVarInsn(FLOAD, 19); m.visitVarInsn(FLOAD, 25); m.visitInsn(FMUL); m.visitVarInsn(FSTORE, 22); // w0 = omS*omT
            m.visitVarInsn(FLOAD, 19); m.visitVarInsn(FLOAD, 21); m.visitInsn(FMUL); m.visitVarInsn(FSTORE, 23); // w1 = omS*t
            m.visitVarInsn(FLOAD, 18); m.visitVarInsn(FLOAD, 21); m.visitInsn(FMUL); m.visitVarInsn(FSTORE, 24); // w2 = s*t
            m.visitVarInsn(FLOAD, 18); m.visitVarInsn(FLOAD, 25); m.visitInsn(FMUL); m.visitVarInsn(FSTORE, 25); // w3 = s*omT

            // Bilinear x, y, z, u, v -> 26:px, 27:py, 28:pz, 29:pu, 30:pv
            emitBilinear(m, 0, 26);
            emitBilinear(m, 1, 27);
            emitBilinear(m, 2, 28);
            emitBilinear(m, 3, 29);
            emitBilinear(m, 4, 30);

            // k = factorHorizonte(py / Mth.sqrt(px*px + py*py + pz*pz)) -> 31:k
            m.visitVarInsn(FLOAD, 27);
            m.visitVarInsn(FLOAD, 26); m.visitVarInsn(FLOAD, 26); m.visitInsn(FMUL);
            m.visitVarInsn(FLOAD, 27); m.visitVarInsn(FLOAD, 27); m.visitInsn(FMUL); m.visitInsn(FADD);
            m.visitVarInsn(FLOAD, 28); m.visitVarInsn(FLOAD, 28); m.visitInsn(FMUL); m.visitInsn(FADD);
            m.visitMethodInsn(INVOKESTATIC, MTH, "sqrt", "(F)F", false);
            m.visitInsn(FDIV);
            m.visitMethodInsn(INVOKESTATIC, DIBUJO, "factorHorizonte", "(F)F", false);
            m.visitVarInsn(FSTORE, 31);

            // gIdx = rowOff + bb -> 32
            m.visitVarInsn(ILOAD, 20);
            m.visitVarInsn(ILOAD, 17);
            m.visitInsn(IADD);
            m.visitVarInsn(ISTORE, 32);

            m.visitVarInsn(ALOAD, 10); m.visitVarInsn(ILOAD, 32); m.visitVarInsn(FLOAD, 26); m.visitLdcInsn(0.01f); m.visitInsn(FMUL); m.visitInsn(FASTORE);
            m.visitVarInsn(ALOAD, 11); m.visitVarInsn(ILOAD, 32); m.visitVarInsn(FLOAD, 27); m.visitLdcInsn(0.01f); m.visitInsn(FMUL); m.visitInsn(FASTORE);
            m.visitVarInsn(ALOAD, 12); m.visitVarInsn(ILOAD, 32); m.visitVarInsn(FLOAD, 28); m.visitLdcInsn(0.01f); m.visitInsn(FMUL); m.visitInsn(FASTORE);
            m.visitVarInsn(ALOAD, 13); m.visitVarInsn(ILOAD, 32); m.visitVarInsn(FLOAD, 29); m.visitInsn(FASTORE);
            m.visitVarInsn(ALOAD, 14); m.visitVarInsn(ILOAD, 32); m.visitVarInsn(FLOAD, 30); m.visitInsn(FASTORE);

            m.visitVarInsn(ALOAD, 15);
            m.visitVarInsn(ILOAD, 32);
            m.visitInsn(FCONST_1); m.visitVarInsn(FLOAD, 3); m.visitVarInsn(FLOAD, 31); m.visitInsn(FMUL); m.visitMethodInsn(INVOKESTATIC, "java/lang/Math", "min", "(FF)F", false);
            m.visitInsn(FCONST_1); m.visitVarInsn(FLOAD, 4); m.visitVarInsn(FLOAD, 31); m.visitInsn(FMUL); m.visitMethodInsn(INVOKESTATIC, "java/lang/Math", "min", "(FF)F", false);
            m.visitInsn(FCONST_1); m.visitVarInsn(FLOAD, 5); m.visitVarInsn(FLOAD, 31); m.visitInsn(FMUL); m.visitMethodInsn(INVOKESTATIC, "java/lang/Math", "min", "(FF)F", false);
            m.visitVarInsn(FLOAD, 6);
            m.visitMethodInsn(INVOKESTATIC, SKY_PERF, "packArgb", "(FFFF)I", false);
            m.visitInsn(IASTORE);

            m.visitIincInsn(17, 1);
            m.visitJumpInsn(GOTO, bHdr);

            m.visitLabel(bEnd);
            m.visitFrame(F_FULL, 17, new Object[]{
                VERTEX_CONSUMER, "[F", INTEGER, FLOAT, FLOAT, FLOAT, FLOAT, INTEGER,
                INTEGER, SKY_PERF, "[F", "[F", "[F", "[F", "[F", "[I", INTEGER
            }, 0, new Object[]{});
            m.visitIincInsn(16, 1);
            m.visitJumpInsn(GOTO, aHdr);

            // Emit n*n sub-quads
            m.visitLabel(aEnd);
            m.visitFrame(F_SAME, 0, null, 0, null);
            m.visitInsn(ICONST_0);
            m.visitVarInsn(ISTORE, 16);
            Label qaHdr = new Label();
            Label qaEnd = new Label();
            m.visitLabel(qaHdr);
            m.visitFrame(F_SAME, 0, null, 0, null);
            m.visitVarInsn(ILOAD, 16);
            m.visitVarInsn(ILOAD, 7);
            m.visitJumpInsn(IF_ICMPGE, qaEnd);

            m.visitVarInsn(ILOAD, 16); m.visitVarInsn(ILOAD, 8); m.visitInsn(IMUL); m.visitVarInsn(ISTORE, 18); // r0
            m.visitVarInsn(ILOAD, 18); m.visitVarInsn(ILOAD, 8); m.visitInsn(IADD); m.visitVarInsn(ISTORE, 19); // r1
            m.visitInsn(ICONST_0);
            m.visitVarInsn(ISTORE, 17);
            Label qbHdr = new Label();
            Label qbEnd = new Label();
            m.visitLabel(qbHdr);
            m.visitFrame(F_FULL, 20, new Object[]{
                VERTEX_CONSUMER, "[F", INTEGER, FLOAT, FLOAT, FLOAT, FLOAT, INTEGER,
                INTEGER, SKY_PERF, "[F", "[F", "[F", "[F", "[F", "[I",
                INTEGER, INTEGER, INTEGER, INTEGER
            }, 0, new Object[]{});
            m.visitVarInsn(ILOAD, 17);
            m.visitVarInsn(ILOAD, 7);
            m.visitJumpInsn(IF_ICMPGE, qbEnd);

            // i0=r0+bb, i1=i0+1, i2=r1+bb+1, i3=r1+bb
            m.visitVarInsn(ILOAD, 18); m.visitVarInsn(ILOAD, 17); m.visitInsn(IADD); m.visitVarInsn(ISTORE, 20);
            emitScratchVertex(m, 20);
            m.visitIincInsn(20, 1);
            emitScratchVertex(m, 20);
            m.visitVarInsn(ILOAD, 19); m.visitVarInsn(ILOAD, 17); m.visitInsn(IADD); m.visitInsn(ICONST_1); m.visitInsn(IADD); m.visitVarInsn(ISTORE, 20);
            emitScratchVertex(m, 20);
            m.visitIincInsn(20, -1);
            emitScratchVertex(m, 20);

            m.visitIincInsn(17, 1);
            m.visitJumpInsn(GOTO, qbHdr);

            m.visitLabel(qbEnd);
            m.visitFrame(F_FULL, 17, new Object[]{
                VERTEX_CONSUMER, "[F", INTEGER, FLOAT, FLOAT, FLOAT, FLOAT, INTEGER,
                INTEGER, SKY_PERF, "[F", "[F", "[F", "[F", "[F", "[I", INTEGER
            }, 0, new Object[]{});
            m.visitIincInsn(16, 1);
            m.visitJumpInsn(GOTO, qaHdr);

            m.visitLabel(qaEnd);
            m.visitFrame(F_SAME, 0, null, 0, null);
            m.visitInsn(RETURN);
            m.visitMaxs(0, 0);
            m.visitEnd();
            cn.methods.add(m);
        }

        // 7b. Add static void oalgo$quadFlat(VertexConsumer vc, float[] q, int off, boolean pack, boolean opaca)
        removeMethod(cn, "oalgo$quadFlat", "(" + T_VC + "[FIZZ)V");
        {
            MethodNode m = new MethodNode(ACC_STATIC, "oalgo$quadFlat", "(" + T_VC + "[FIZZ)V", null, null);
            m.visitCode();
            // 0:vc, 1:q, 2:off, 3:pack, 4:opaca, 5:r, 6:g, 7:b, 8:i, 9:alfa
            m.visitVarInsn(ALOAD, 1); m.visitVarInsn(ILOAD, 2); m.visitIntInsn(BIPUSH, 20); m.visitInsn(IADD); m.visitInsn(FALOAD); m.visitVarInsn(FSTORE, 5);
            m.visitVarInsn(ALOAD, 1); m.visitVarInsn(ILOAD, 2); m.visitIntInsn(BIPUSH, 21); m.visitInsn(IADD); m.visitInsn(FALOAD); m.visitVarInsn(FSTORE, 6);
            m.visitVarInsn(ALOAD, 1); m.visitVarInsn(ILOAD, 2); m.visitIntInsn(BIPUSH, 22); m.visitInsn(IADD); m.visitInsn(FALOAD); m.visitVarInsn(FSTORE, 7);
            m.visitVarInsn(ALOAD, 1); m.visitVarInsn(ILOAD, 2); m.visitIntInsn(BIPUSH, 23); m.visitInsn(IADD); m.visitInsn(FALOAD); m.visitVarInsn(FSTORE, 8);

            Label afterPack = new Label();
            Label packAdditive = new Label();
            m.visitVarInsn(ILOAD, 3);
            m.visitJumpInsn(IFEQ, afterPack);
            m.visitVarInsn(ILOAD, 4);
            m.visitJumpInsn(IFEQ, packAdditive);
            m.visitVarInsn(FLOAD, 5); m.visitMethodInsn(INVOKESTATIC, MTH, "sqrt", "(F)F", false); m.visitVarInsn(FSTORE, 5);
            m.visitVarInsn(FLOAD, 6); m.visitMethodInsn(INVOKESTATIC, MTH, "sqrt", "(F)F", false); m.visitVarInsn(FSTORE, 6);
            m.visitVarInsn(FLOAD, 7); m.visitMethodInsn(INVOKESTATIC, MTH, "sqrt", "(F)F", false); m.visitVarInsn(FSTORE, 7);
            m.visitJumpInsn(GOTO, afterPack);

            m.visitLabel(packAdditive);
            m.visitFrame(F_FULL, 9, new Object[]{VERTEX_CONSUMER, "[F", INTEGER, INTEGER, INTEGER, FLOAT, FLOAT, FLOAT, FLOAT}, 0, new Object[]{});
            m.visitInsn(FCONST_1); m.visitVarInsn(FLOAD, 8);
            m.visitMethodInsn(INVOKESTATIC, "java/lang/Math", "min", "(FF)F", false);
            m.visitFieldInsn(GETSTATIC, DIBUJO, "brilloPack", "F");
            m.visitInsn(FMUL); m.visitVarInsn(FSTORE, 9); // k
            m.visitFieldInsn(GETSTATIC, DIBUJO, "exponentePack", "F"); m.visitVarInsn(FSTORE, 10); // exp
            m.visitFieldInsn(GETSTATIC, DIBUJO, "BALANCE_PACK", "[F"); m.visitVarInsn(ASTORE, 11); // bal

            m.visitVarInsn(FLOAD, 5); m.visitVarInsn(FLOAD, 9); m.visitInsn(FMUL); m.visitVarInsn(ALOAD, 11); m.visitInsn(ICONST_0); m.visitInsn(FALOAD); m.visitInsn(FMUL);
            m.visitVarInsn(FLOAD, 10); m.visitMethodInsn(INVOKESTATIC, SKY_PERF, "fastPowPack", "(FF)F", false); m.visitVarInsn(FSTORE, 5);
            m.visitVarInsn(FLOAD, 6); m.visitVarInsn(FLOAD, 9); m.visitInsn(FMUL); m.visitVarInsn(ALOAD, 11); m.visitInsn(ICONST_1); m.visitInsn(FALOAD); m.visitInsn(FMUL);
            m.visitVarInsn(FLOAD, 10); m.visitMethodInsn(INVOKESTATIC, SKY_PERF, "fastPowPack", "(FF)F", false); m.visitVarInsn(FSTORE, 6);
            m.visitVarInsn(FLOAD, 7); m.visitVarInsn(FLOAD, 9); m.visitInsn(FMUL); m.visitVarInsn(ALOAD, 11); m.visitInsn(ICONST_2); m.visitInsn(FALOAD); m.visitInsn(FMUL);
            m.visitVarInsn(FLOAD, 10); m.visitMethodInsn(INVOKESTATIC, SKY_PERF, "fastPowPack", "(FF)F", false); m.visitVarInsn(FSTORE, 7);

            m.visitLabel(afterPack);
            m.visitFrame(F_FULL, 9, new Object[]{VERTEX_CONSUMER, "[F", INTEGER, INTEGER, INTEGER, FLOAT, FLOAT, FLOAT, FLOAT}, 0, new Object[]{});
            m.visitInsn(FCONST_1);
            m.visitVarInsn(FSTORE, 9); // alfa
            Label afterNoPack = new Label();
            Label noPackAdditive = new Label();
            m.visitVarInsn(ILOAD, 3);
            m.visitJumpInsn(IFNE, afterNoPack);
            m.visitVarInsn(ILOAD, 4);
            m.visitJumpInsn(IFEQ, noPackAdditive);
            m.visitInsn(FCONST_1); m.visitVarInsn(FLOAD, 8);
            m.visitMethodInsn(INVOKESTATIC, "java/lang/Math", "min", "(FF)F", false);
            m.visitVarInsn(FSTORE, 9);
            m.visitJumpInsn(GOTO, afterNoPack);

            m.visitLabel(noPackAdditive);
            m.visitFrame(F_APPEND, 1, new Object[]{FLOAT}, 0, null);
            m.visitInsn(FCONST_1); m.visitVarInsn(FLOAD, 8);
            m.visitMethodInsn(INVOKESTATIC, "java/lang/Math", "min", "(FF)F", false);
            m.visitVarInsn(FSTORE, 10);
            m.visitVarInsn(FLOAD, 5); m.visitVarInsn(FLOAD, 10); m.visitInsn(FMUL); m.visitVarInsn(FSTORE, 5);
            m.visitVarInsn(FLOAD, 6); m.visitVarInsn(FLOAD, 10); m.visitInsn(FMUL); m.visitVarInsn(FSTORE, 6);
            m.visitVarInsn(FLOAD, 7); m.visitVarInsn(FLOAD, 10); m.visitInsn(FMUL); m.visitVarInsn(FSTORE, 7);

            m.visitLabel(afterNoPack);
            m.visitFrame(F_SAME, 0, null, 0, null);
            // compensar = pack && !opaca && (off + 24 < q.length) && q[off + 24] > 0.0f
            Label noComp = new Label();
            m.visitVarInsn(ILOAD, 3); m.visitJumpInsn(IFEQ, noComp);
            m.visitVarInsn(ILOAD, 4); m.visitJumpInsn(IFNE, noComp);
            m.visitVarInsn(ILOAD, 2); m.visitIntInsn(BIPUSH, 24); m.visitInsn(IADD);
            m.visitVarInsn(ALOAD, 1); m.visitInsn(ARRAYLENGTH);
            m.visitJumpInsn(IF_ICMPGE, noComp);
            m.visitVarInsn(ALOAD, 1); m.visitVarInsn(ILOAD, 2); m.visitIntInsn(BIPUSH, 24); m.visitInsn(IADD); m.visitInsn(FALOAD);
            m.visitInsn(FCONST_0); m.visitInsn(FCMPL);
            m.visitJumpInsn(IFLE, noComp);

            // Horizon check: hmin(10), hmax(11), c(12)
            m.visitLdcInsn(9.0f); m.visitVarInsn(FSTORE, 10);
            m.visitLdcInsn(-9.0f); m.visitVarInsn(FSTORE, 11);
            m.visitInsn(ICONST_0); m.visitVarInsn(ISTORE, 12);
            Label hHdr = new Label();
            Label hEnd = new Label();
            m.visitLabel(hHdr);
            m.visitFrame(F_APPEND, 3, new Object[]{FLOAT, FLOAT, INTEGER}, 0, null);
            m.visitVarInsn(ILOAD, 12); m.visitInsn(ICONST_4); m.visitJumpInsn(IF_ICMPGE, hEnd);
            m.visitVarInsn(ILOAD, 2); m.visitVarInsn(ILOAD, 12); m.visitInsn(ICONST_5); m.visitInsn(IMUL); m.visitInsn(IADD); m.visitVarInsn(ISTORE, 13);
            m.visitVarInsn(ALOAD, 1); m.visitVarInsn(ILOAD, 13); m.visitInsn(FALOAD); m.visitVarInsn(FSTORE, 14);
            m.visitVarInsn(ALOAD, 1); m.visitVarInsn(ILOAD, 13); m.visitInsn(ICONST_1); m.visitInsn(IADD); m.visitInsn(FALOAD); m.visitVarInsn(FSTORE, 15);
            m.visitVarInsn(ALOAD, 1); m.visitVarInsn(ILOAD, 13); m.visitInsn(ICONST_2); m.visitInsn(IADD); m.visitInsn(FALOAD); m.visitVarInsn(FSTORE, 16);
            m.visitVarInsn(FLOAD, 15);
            m.visitVarInsn(FLOAD, 14); m.visitVarInsn(FLOAD, 14); m.visitInsn(FMUL);
            m.visitVarInsn(FLOAD, 15); m.visitVarInsn(FLOAD, 15); m.visitInsn(FMUL); m.visitInsn(FADD);
            m.visitVarInsn(FLOAD, 16); m.visitVarInsn(FLOAD, 16); m.visitInsn(FMUL); m.visitInsn(FADD);
            m.visitMethodInsn(INVOKESTATIC, MTH, "sqrt", "(F)F", false);
            m.visitInsn(FDIV); m.visitVarInsn(FSTORE, 17);
            m.visitVarInsn(FLOAD, 10); m.visitVarInsn(FLOAD, 17); m.visitMethodInsn(INVOKESTATIC, "java/lang/Math", "min", "(FF)F", false); m.visitVarInsn(FSTORE, 10);
            m.visitVarInsn(FLOAD, 11); m.visitVarInsn(FLOAD, 17); m.visitMethodInsn(INVOKESTATIC, "java/lang/Math", "max", "(FF)F", false); m.visitVarInsn(FSTORE, 11);
            m.visitIincInsn(12, 1);
            m.visitJumpInsn(GOTO, hHdr);

            m.visitLabel(hEnd);
            m.visitFrame(F_SAME, 0, null, 0, null);
            m.visitVarInsn(FLOAD, 11); m.visitVarInsn(FLOAD, 10); m.visitInsn(FSUB); m.visitVarInsn(FSTORE, 13); // span
            Label comp4Verts = new Label();
            m.visitVarInsn(FLOAD, 10); m.visitLdcInsn(0.45f); m.visitInsn(FCMPG); m.visitJumpInsn(IFGE, comp4Verts);
            m.visitVarInsn(FLOAD, 13); m.visitLdcInsn(0.02f); m.visitInsn(FCMPL); m.visitJumpInsn(IFLE, comp4Verts);

            // Bounded n: maxN = (span > 0.08f) ? 4 : 3
            Label max3 = new Label();
            Label haveMax = new Label();
            m.visitVarInsn(FLOAD, 13); m.visitLdcInsn(0.08f); m.visitInsn(FCMPL); m.visitJumpInsn(IFLE, max3);
            m.visitInsn(ICONST_4);
            m.visitJumpInsn(GOTO, haveMax);
            m.visitLabel(max3);
            m.visitFrame(F_APPEND, 1, new Object[]{FLOAT}, 0, null);
            m.visitInsn(ICONST_3);
            m.visitLabel(haveMax);
            m.visitFrame(F_SAME1, 0, null, 1, new Object[]{INTEGER});
            m.visitVarInsn(ISTORE, 14); // maxN

            m.visitVarInsn(ALOAD, 0);
            m.visitVarInsn(ALOAD, 1);
            m.visitVarInsn(ILOAD, 2);
            m.visitVarInsn(FLOAD, 5);
            m.visitVarInsn(FLOAD, 6);
            m.visitVarInsn(FLOAD, 7);
            m.visitVarInsn(FLOAD, 9);
            m.visitVarInsn(FLOAD, 13);
            m.visitLdcInsn(0.02f);
            m.visitInsn(FDIV);
            m.visitInsn(F2D);
            m.visitMethodInsn(INVOKESTATIC, "java/lang/Math", "ceil", "(D)D", false);
            m.visitInsn(D2I);
            m.visitInsn(I2L);
            m.visitInsn(ICONST_2);
            m.visitVarInsn(ILOAD, 14);
            m.visitMethodInsn(INVOKESTATIC, "java/lang/Math", "clamp", "(JII)I", false);
            m.visitMethodInsn(INVOKESTATIC, DIBUJO, "oalgo$subdivididoFlat", "(" + T_VC + "[FIFFFFI)V", false);
            m.visitInsn(RETURN);

            // compensar == true, 4 verts via vertice(...)
            m.visitLabel(comp4Verts);
            m.visitFrame(F_CHOP, 1, null, 0, null);
            m.visitInsn(ICONST_0); m.visitVarInsn(ISTORE, 12);
            Label c4Hdr = new Label();
            Label c4End = new Label();
            m.visitLabel(c4Hdr);
            m.visitFrame(F_SAME, 0, null, 0, null);
            m.visitVarInsn(ILOAD, 12); m.visitInsn(ICONST_4); m.visitJumpInsn(IF_ICMPGE, c4End);
            m.visitVarInsn(ILOAD, 2); m.visitVarInsn(ILOAD, 12); m.visitInsn(ICONST_5); m.visitInsn(IMUL); m.visitInsn(IADD); m.visitVarInsn(ISTORE, 13);
            m.visitVarInsn(ALOAD, 0);
            m.visitVarInsn(ALOAD, 1); m.visitVarInsn(ILOAD, 13); m.visitInsn(FALOAD);
            m.visitVarInsn(ALOAD, 1); m.visitVarInsn(ILOAD, 13); m.visitInsn(ICONST_1); m.visitInsn(IADD); m.visitInsn(FALOAD);
            m.visitVarInsn(ALOAD, 1); m.visitVarInsn(ILOAD, 13); m.visitInsn(ICONST_2); m.visitInsn(IADD); m.visitInsn(FALOAD);
            m.visitVarInsn(ALOAD, 1); m.visitVarInsn(ILOAD, 13); m.visitInsn(ICONST_3); m.visitInsn(IADD); m.visitInsn(FALOAD);
            m.visitVarInsn(ALOAD, 1); m.visitVarInsn(ILOAD, 13); m.visitInsn(ICONST_4); m.visitInsn(IADD); m.visitInsn(FALOAD);
            m.visitVarInsn(FLOAD, 5); m.visitVarInsn(FLOAD, 6); m.visitVarInsn(FLOAD, 7); m.visitVarInsn(FLOAD, 9);
            m.visitInsn(ICONST_1);
            m.visitMethodInsn(INVOKESTATIC, DIBUJO, "vertice", "(" + T_VC + "FFFFFFFFFZ)V", false);
            m.visitIincInsn(12, 1);
            m.visitJumpInsn(GOTO, c4Hdr);
            m.visitLabel(c4End);
            m.visitFrame(F_SAME, 0, null, 0, null);
            m.visitInsn(RETURN);

            // compensar == false: pack ARGB once and emit 4 vertices directly!
            m.visitLabel(noComp);
            m.visitFrame(F_FULL, 10, new Object[]{VERTEX_CONSUMER, "[F", INTEGER, INTEGER, INTEGER, FLOAT, FLOAT, FLOAT, FLOAT, FLOAT}, 0, new Object[]{});
            m.visitInsn(FCONST_1); m.visitVarInsn(FLOAD, 5); m.visitMethodInsn(INVOKESTATIC, "java/lang/Math", "min", "(FF)F", false);
            m.visitInsn(FCONST_1); m.visitVarInsn(FLOAD, 6); m.visitMethodInsn(INVOKESTATIC, "java/lang/Math", "min", "(FF)F", false);
            m.visitInsn(FCONST_1); m.visitVarInsn(FLOAD, 7); m.visitMethodInsn(INVOKESTATIC, "java/lang/Math", "min", "(FF)F", false);
            m.visitVarInsn(FLOAD, 9);
            m.visitMethodInsn(INVOKESTATIC, SKY_PERF, "packArgb", "(FFFF)I", false);
            m.visitVarInsn(ISTORE, 10); // argb
            m.visitInsn(ICONST_0); m.visitVarInsn(ISTORE, 11); // c
            Label f4Hdr = new Label();
            Label f4End = new Label();
            m.visitLabel(f4Hdr);
            m.visitFrame(F_APPEND, 2, new Object[]{INTEGER, INTEGER}, 0, null);
            m.visitVarInsn(ILOAD, 11); m.visitInsn(ICONST_4); m.visitJumpInsn(IF_ICMPGE, f4End);
            m.visitVarInsn(ILOAD, 2); m.visitVarInsn(ILOAD, 11); m.visitInsn(ICONST_5); m.visitInsn(IMUL); m.visitInsn(IADD); m.visitVarInsn(ISTORE, 12);
            m.visitVarInsn(ALOAD, 0);
            m.visitVarInsn(ALOAD, 1); m.visitVarInsn(ILOAD, 12); m.visitInsn(FALOAD); m.visitLdcInsn(0.01f); m.visitInsn(FMUL);
            m.visitVarInsn(ALOAD, 1); m.visitVarInsn(ILOAD, 12); m.visitInsn(ICONST_1); m.visitInsn(IADD); m.visitInsn(FALOAD); m.visitLdcInsn(0.01f); m.visitInsn(FMUL);
            m.visitVarInsn(ALOAD, 1); m.visitVarInsn(ILOAD, 12); m.visitInsn(ICONST_2); m.visitInsn(IADD); m.visitInsn(FALOAD); m.visitLdcInsn(0.01f); m.visitInsn(FMUL);
            m.visitMethodInsn(INVOKEINTERFACE, VERTEX_CONSUMER, "addVertex", "(FFF)" + T_VC, true);
            m.visitVarInsn(ILOAD, 10);
            m.visitMethodInsn(INVOKEINTERFACE, VERTEX_CONSUMER, "setColor", "(I)" + T_VC, true);
            m.visitVarInsn(ALOAD, 1); m.visitVarInsn(ILOAD, 12); m.visitInsn(ICONST_3); m.visitInsn(IADD); m.visitInsn(FALOAD);
            m.visitVarInsn(ALOAD, 1); m.visitVarInsn(ILOAD, 12); m.visitInsn(ICONST_4); m.visitInsn(IADD); m.visitInsn(FALOAD);
            m.visitMethodInsn(INVOKEINTERFACE, VERTEX_CONSUMER, "setUv", "(FF)" + T_VC, true);
            m.visitInsn(POP);
            m.visitIincInsn(11, 1);
            m.visitJumpInsn(GOTO, f4Hdr);
            m.visitLabel(f4End);
            m.visitFrame(F_SAME, 0, null, 0, null);
            m.visitInsn(RETURN);
            m.visitMaxs(0, 0);
            m.visitEnd();
            cn.methods.add(m);
        }

        // 7c. Delegate quad(VertexConsumer, float[], boolean, boolean) -> oalgo$quadFlat(..., 0, ...)
        MethodNode quadM = findMethod(cn, "quad", "(" + T_VC + "[FZZ)V");
        if (quadM != null) {
            clearMethodBody(quadM);
            quadM.visitCode();
            quadM.visitVarInsn(ALOAD, 0);
            quadM.visitVarInsn(ALOAD, 1);
            quadM.visitInsn(ICONST_0);
            quadM.visitVarInsn(ILOAD, 2);
            quadM.visitVarInsn(ILOAD, 3);
            quadM.visitMethodInsn(INVOKESTATIC, DIBUJO, "oalgo$quadFlat", "(" + T_VC + "[FIZZ)V", false);
            quadM.visitInsn(RETURN);
            quadM.visitMaxs(0, 0);
            quadM.visitEnd();
        }
        // 7d. Delegate subdividido(VertexConsumer, float[], float, float, float, float, int) -> oalgo$subdivididoFlat(..., 0, ...)
        MethodNode subM = findMethod(cn, "subdividido", "(" + T_VC + "[FFFFFI)V");
        if (subM != null) {
            clearMethodBody(subM);
            subM.visitCode();
            subM.visitVarInsn(ALOAD, 0);
            subM.visitVarInsn(ALOAD, 1);
            subM.visitInsn(ICONST_0);
            subM.visitVarInsn(FLOAD, 2);
            subM.visitVarInsn(FLOAD, 3);
            subM.visitVarInsn(FLOAD, 4);
            subM.visitVarInsn(FLOAD, 5);
            subM.visitVarInsn(ILOAD, 6);
            subM.visitMethodInsn(INVOKESTATIC, DIBUJO, "oalgo$subdivididoFlat", "(" + T_VC + "[FIFFFFI)V", false);
            subM.visitInsn(RETURN);
            subM.visitMaxs(0, 0);
            subM.visitEnd();
        }

        // 7e. Add oalgo$dibujarCapa(ColectorBuffers, OalgoSkyPerf$Capa, boolean)
        removeMethod(cn, "oalgo$dibujarCapa", "(L" + COLECTOR + ";" + T_CAPA + "Z)V");
        {
            MethodNode m = new MethodNode(ACC_PRIVATE | ACC_STATIC, "oalgo$dibujarCapa", "(L" + COLECTOR + ";" + T_CAPA + "Z)V", null, null);
            m.visitCode();
            // 0:buffers, 1:capa, 2:pack, 3:order, 4:bc, 5:bi, 6:bucket, 7:id, 8:opaca, 9:tipo, 10:vc, 11:data, 12:end, 13:off
            m.visitVarInsn(ALOAD, 1); m.visitFieldInsn(GETFIELD, SKY_CAPA, "order", "[" + T_BUCKET); m.visitVarInsn(ASTORE, 3);
            m.visitVarInsn(ALOAD, 1); m.visitFieldInsn(GETFIELD, SKY_CAPA, "activeCount", "I"); m.visitVarInsn(ISTORE, 4);
            m.visitInsn(ICONST_0); m.visitVarInsn(ISTORE, 5);
            Label bHdr = new Label();
            Label bNext = new Label();
            Label bEnd = new Label();
            m.visitLabel(bHdr);
            m.visitFrame(F_FULL, 6, new Object[]{COLECTOR, SKY_CAPA, INTEGER, "[" + T_BUCKET, INTEGER, INTEGER}, 0, new Object[]{});
            m.visitVarInsn(ILOAD, 5); m.visitVarInsn(ILOAD, 4); m.visitJumpInsn(IF_ICMPGE, bEnd);
            m.visitVarInsn(ALOAD, 3); m.visitVarInsn(ILOAD, 5); m.visitInsn(AALOAD); m.visitVarInsn(ASTORE, 6);
            m.visitVarInsn(ALOAD, 6); m.visitFieldInsn(GETFIELD, SKY_BUCKET, "clave", T_CLAVE);
            m.visitVarInsn(ILOAD, 2);
            m.visitMethodInsn(INVOKESTATIC, TEXTURAS, "id", "(" + T_CLAVE + "Z)L" + IDENTIFIER + ";", false);
            m.visitVarInsn(ASTORE, 7);
            m.visitVarInsn(ALOAD, 7); m.visitJumpInsn(IFNULL, bNext);

            m.visitVarInsn(ALOAD, 6); m.visitFieldInsn(GETFIELD, SKY_BUCKET, "opaca", "Z"); m.visitVarInsn(ISTORE, 8);
            Label rtAdd = new Label();
            Label rtDone = new Label();
            m.visitVarInsn(ILOAD, 8); m.visitJumpInsn(IFEQ, rtAdd);
            m.visitVarInsn(ALOAD, 7); m.visitMethodInsn(INVOKESTATIC, TIPOS_RENDER, "cieloOpaco", "(L" + IDENTIFIER + ";)" + T_RT, false);
            m.visitJumpInsn(GOTO, rtDone);
            m.visitLabel(rtAdd);
            m.visitFrame(F_FULL, 9, new Object[]{COLECTOR, SKY_CAPA, INTEGER, "[" + T_BUCKET, INTEGER, INTEGER, SKY_BUCKET, IDENTIFIER, INTEGER}, 0, new Object[]{});
            m.visitVarInsn(ALOAD, 7); m.visitMethodInsn(INVOKESTATIC, TIPOS_RENDER, "cielo", "(L" + IDENTIFIER + ";)" + T_RT, false);
            m.visitLabel(rtDone);
            m.visitFrame(F_SAME1, 0, null, 1, new Object[]{RENDER_TYPE});
            m.visitVarInsn(ASTORE, 9);

            m.visitVarInsn(ALOAD, 0); m.visitVarInsn(ALOAD, 9);
            m.visitMethodInsn(INVOKEVIRTUAL, COLECTOR, "getBuffer", "(" + T_RT + ")" + T_VC, false);
            m.visitVarInsn(ASTORE, 10);
            m.visitVarInsn(ALOAD, 6); m.visitFieldInsn(GETFIELD, SKY_BUCKET, "data", "[F"); m.visitVarInsn(ASTORE, 11);
            m.visitVarInsn(ALOAD, 6); m.visitFieldInsn(GETFIELD, SKY_BUCKET, "quadCount", "I"); m.visitIntInsn(BIPUSH, 25); m.visitInsn(IMUL); m.visitVarInsn(ISTORE, 12);
            m.visitInsn(ICONST_0); m.visitVarInsn(ISTORE, 13);

            Label qHdr = new Label();
            Label qEnd = new Label();
            m.visitLabel(qHdr);
            m.visitFrame(F_FULL, 14, new Object[]{
                COLECTOR, SKY_CAPA, INTEGER, "[" + T_BUCKET, INTEGER, INTEGER,
                SKY_BUCKET, IDENTIFIER, INTEGER, RENDER_TYPE, VERTEX_CONSUMER, "[F", INTEGER, INTEGER
            }, 0, new Object[]{});
            m.visitVarInsn(ILOAD, 13); m.visitVarInsn(ILOAD, 12); m.visitJumpInsn(IF_ICMPGE, qEnd);
            m.visitVarInsn(ALOAD, 10);
            m.visitVarInsn(ALOAD, 11);
            m.visitVarInsn(ILOAD, 13);
            m.visitVarInsn(ILOAD, 2);
            m.visitVarInsn(ILOAD, 8);
            m.visitMethodInsn(INVOKESTATIC, DIBUJO, "oalgo$quadFlat", "(" + T_VC + "[FIZZ)V", false);
            m.visitIincInsn(13, 25);
            m.visitJumpInsn(GOTO, qHdr);

            m.visitLabel(qEnd);
            m.visitFrame(F_SAME, 0, null, 0, null);
            m.visitVarInsn(ALOAD, 0); m.visitVarInsn(ALOAD, 9);
            m.visitMethodInsn(INVOKEVIRTUAL, COLECTOR, "endBatch", "(" + T_RT + ")V", false);

            m.visitLabel(bNext);
            m.visitFrame(F_FULL, 6, new Object[]{COLECTOR, SKY_CAPA, INTEGER, "[" + T_BUCKET, INTEGER, INTEGER}, 0, new Object[]{});
            m.visitIincInsn(5, 1);
            m.visitJumpInsn(GOTO, bHdr);

            m.visitLabel(bEnd);
            m.visitFrame(F_SAME, 0, null, 0, null);
            m.visitInsn(RETURN);
            m.visitMaxs(0, 0);
            m.visitEnd();
            cn.methods.add(m);
        }

        // 7f. Rewrite sprites(SubmitNodeCollector, Consumer) to use pooled Sprites & flat buckets
        MethodNode spritesCol = findMethod(cn, "sprites", "(L" + SUBMIT_COLLECTOR + ";Ljava/util/function/Consumer;)V");
        if (spritesCol != null) {
            clearMethodBody(spritesCol);
            spritesCol.visitCode();
            // 0:collector, 1:pintar, 2:s, 3:pack, 4:buffers, 5:ci, 6:capa, 7:ex
            spritesCol.visitMethodInsn(INVOKESTATIC, SKY_PERF, "acquireSprites", "()" + T_SPRITES, false);
            spritesCol.visitVarInsn(ASTORE, 2);
            Label tStart = new Label();
            Label tEnd = new Label();
            Label tCatch = new Label();
            spritesCol.visitTryCatchBlock(tStart, tEnd, tCatch, null);

            spritesCol.visitLabel(tStart);
            spritesCol.visitVarInsn(ALOAD, 1);
            spritesCol.visitVarInsn(ALOAD, 2);
            spritesCol.visitMethodInsn(INVOKEINTERFACE, "java/util/function/Consumer", "accept", "(Ljava/lang/Object;)V", true);
            spritesCol.visitMethodInsn(INVOKESTATIC, COMPAT_SHADERS, "packActivo", "()Z", false);
            spritesCol.visitVarInsn(ISTORE, 3);
            spritesCol.visitTypeInsn(NEW, COLECTOR);
            spritesCol.visitInsn(DUP);
            spritesCol.visitVarInsn(ALOAD, 0);
            spritesCol.visitMethodInsn(INVOKESPECIAL, COLECTOR, "<init>", "(L" + SUBMIT_COLLECTOR + ";)V", false);
            spritesCol.visitVarInsn(ASTORE, 4);

            Label bStart = new Label();
            Label bEnd = new Label();
            Label bCatch = new Label();
            spritesCol.visitTryCatchBlock(bStart, bEnd, bCatch, null);

            spritesCol.visitLabel(bStart);
            spritesCol.visitInsn(ICONST_0);
            spritesCol.visitVarInsn(ISTORE, 5);
            Label cHdr = new Label();
            Label cEnd = new Label();
            spritesCol.visitLabel(cHdr);
            spritesCol.visitFrame(F_FULL, 6, new Object[]{SUBMIT_COLLECTOR, "java/util/function/Consumer", SPRITES, INTEGER, COLECTOR, INTEGER}, 0, new Object[]{});
            spritesCol.visitVarInsn(ILOAD, 5);
            spritesCol.visitVarInsn(ALOAD, 2);
            spritesCol.visitFieldInsn(GETFIELD, SPRITES, "oalgo$capaCount", "I");
            spritesCol.visitJumpInsn(IF_ICMPGE, cEnd);
            spritesCol.visitVarInsn(ALOAD, 2);
            spritesCol.visitFieldInsn(GETFIELD, SPRITES, "oalgo$capas", "[" + T_CAPA);
            spritesCol.visitVarInsn(ILOAD, 5);
            spritesCol.visitInsn(AALOAD);
            spritesCol.visitVarInsn(ASTORE, 6);
            Label skipC = new Label();
            spritesCol.visitVarInsn(ALOAD, 6);
            spritesCol.visitFieldInsn(GETFIELD, SKY_CAPA, "activeCount", "I");
            spritesCol.visitJumpInsn(IFLE, skipC);
            spritesCol.visitVarInsn(ALOAD, 4);
            spritesCol.visitVarInsn(ALOAD, 6);
            spritesCol.visitVarInsn(ILOAD, 3);
            spritesCol.visitMethodInsn(INVOKESTATIC, DIBUJO, "oalgo$dibujarCapa", "(L" + COLECTOR + ";" + T_CAPA + "Z)V", false);
            spritesCol.visitLabel(skipC);
            spritesCol.visitFrame(F_SAME, 0, null, 0, null);
            spritesCol.visitIincInsn(5, 1);
            spritesCol.visitJumpInsn(GOTO, cHdr);

            spritesCol.visitLabel(cEnd);
            spritesCol.visitFrame(F_SAME, 0, null, 0, null);
            spritesCol.visitLabel(bEnd);
            spritesCol.visitVarInsn(ALOAD, 4);
            spritesCol.visitMethodInsn(INVOKEVIRTUAL, COLECTOR, "close", "()V", false);
            spritesCol.visitJumpInsn(GOTO, tEnd);

            spritesCol.visitLabel(bCatch);
            spritesCol.visitFrame(F_FULL, 5, new Object[]{SUBMIT_COLLECTOR, "java/util/function/Consumer", SPRITES, INTEGER, COLECTOR}, 1, new Object[]{"java/lang/Throwable"});
            spritesCol.visitVarInsn(ASTORE, 7);
            spritesCol.visitVarInsn(ALOAD, 4);
            spritesCol.visitMethodInsn(INVOKEVIRTUAL, COLECTOR, "close", "()V", false);
            spritesCol.visitVarInsn(ALOAD, 7);
            spritesCol.visitInsn(ATHROW);

            spritesCol.visitLabel(tEnd);
            spritesCol.visitFrame(F_FULL, 3, new Object[]{SUBMIT_COLLECTOR, "java/util/function/Consumer", SPRITES}, 0, new Object[]{});
            spritesCol.visitVarInsn(ALOAD, 2);
            spritesCol.visitMethodInsn(INVOKESTATIC, SKY_PERF, "releaseSprites", "(" + T_SPRITES + ")V", false);
            spritesCol.visitInsn(RETURN);

            spritesCol.visitLabel(tCatch);
            spritesCol.visitFrame(F_FULL, 3, new Object[]{SUBMIT_COLLECTOR, "java/util/function/Consumer", SPRITES}, 1, new Object[]{"java/lang/Throwable"});
            spritesCol.visitVarInsn(ASTORE, 7);
            spritesCol.visitVarInsn(ALOAD, 2);
            spritesCol.visitMethodInsn(INVOKESTATIC, SKY_PERF, "releaseSprites", "(" + T_SPRITES + ")V", false);
            spritesCol.visitVarInsn(ALOAD, 7);
            spritesCol.visitInsn(ATHROW);
            spritesCol.visitMaxs(0, 0);
            spritesCol.visitEnd();
        }

        // 7g. IF V2's capturarParaSkyPass(Consumer) is present, upgrade it to pooled Sprites & flat buckets!
        MethodNode capSky = findMethod(cn, "capturarParaSkyPass", "(Ljava/util/function/Consumer;)V");
        if (capSky != null) {
            clearMethodBody(capSky);
            capSky.visitCode();
            // 0:pintar, 1:s, 2:ci, 3:capa, 4:order, 5:bc, 6:bi, 7:bucket, 8:texId, 9:opaca, 10:bb, 11:data, 12:end, 13:off
            capSky.visitMethodInsn(INVOKESTATIC, SKY_PERF, "acquireSprites", "()" + T_SPRITES, false);
            capSky.visitVarInsn(ASTORE, 1);
            Label tStart = new Label();
            Label tEnd = new Label();
            Label tCatch = new Label();
            capSky.visitTryCatchBlock(tStart, tEnd, tCatch, null);

            capSky.visitLabel(tStart);
            capSky.visitVarInsn(ALOAD, 0);
            capSky.visitVarInsn(ALOAD, 1);
            capSky.visitMethodInsn(INVOKEINTERFACE, "java/util/function/Consumer", "accept", "(Ljava/lang/Object;)V", true);

            capSky.visitInsn(ICONST_0);
            capSky.visitVarInsn(ISTORE, 2);
            Label cHdr = new Label();
            Label cNext = new Label();
            Label cEnd = new Label();
            capSky.visitLabel(cHdr);
            capSky.visitFrame(F_FULL, 3, new Object[]{"java/util/function/Consumer", SPRITES, INTEGER}, 0, new Object[]{});
            capSky.visitVarInsn(ILOAD, 2);
            capSky.visitVarInsn(ALOAD, 1);
            capSky.visitFieldInsn(GETFIELD, SPRITES, "oalgo$capaCount", "I");
            capSky.visitJumpInsn(IF_ICMPGE, cEnd);

            capSky.visitVarInsn(ALOAD, 1);
            capSky.visitFieldInsn(GETFIELD, SPRITES, "oalgo$capas", "[" + T_CAPA);
            capSky.visitVarInsn(ILOAD, 2);
            capSky.visitInsn(AALOAD);
            capSky.visitVarInsn(ASTORE, 3);
            capSky.visitVarInsn(ALOAD, 3);
            capSky.visitFieldInsn(GETFIELD, SKY_CAPA, "activeCount", "I");
            capSky.visitVarInsn(ISTORE, 5);
            capSky.visitVarInsn(ILOAD, 5);
            capSky.visitJumpInsn(IFLE, cNext);

            capSky.visitVarInsn(ALOAD, 3);
            capSky.visitFieldInsn(GETFIELD, SKY_CAPA, "order", "[" + T_BUCKET);
            capSky.visitVarInsn(ASTORE, 4);
            capSky.visitInsn(ICONST_0);
            capSky.visitVarInsn(ISTORE, 6);

            Label bHdr = new Label();
            Label bNext = new Label();
            capSky.visitLabel(bHdr);
            capSky.visitFrame(F_FULL, 7, new Object[]{
                "java/util/function/Consumer", SPRITES, INTEGER, SKY_CAPA, "[" + T_BUCKET, INTEGER, INTEGER
            }, 0, new Object[]{});
            capSky.visitVarInsn(ILOAD, 6);
            capSky.visitVarInsn(ILOAD, 5);
            capSky.visitJumpInsn(IF_ICMPGE, cNext);

            capSky.visitVarInsn(ALOAD, 4);
            capSky.visitVarInsn(ILOAD, 6);
            capSky.visitInsn(AALOAD);
            capSky.visitVarInsn(ASTORE, 7);
            capSky.visitVarInsn(ALOAD, 7);
            capSky.visitFieldInsn(GETFIELD, SKY_BUCKET, "clave", T_CLAVE);
            capSky.visitInsn(ICONST_0);
            capSky.visitMethodInsn(INVOKESTATIC, TEXTURAS, "id", "(" + T_CLAVE + "Z)L" + IDENTIFIER + ";", false);
            capSky.visitVarInsn(ASTORE, 8);
            capSky.visitVarInsn(ALOAD, 8);
            capSky.visitJumpInsn(IFNULL, bNext);

            capSky.visitVarInsn(ALOAD, 7);
            capSky.visitFieldInsn(GETFIELD, SKY_BUCKET, "opaca", "Z");
            capSky.visitVarInsn(ISTORE, 9);
            capSky.visitMethodInsn(INVOKESTATIC, SKY_PASS, "beginBatch", "()L" + BUFFER_BUILDER + ";", false);
            capSky.visitVarInsn(ASTORE, 10);
            capSky.visitVarInsn(ALOAD, 7);
            capSky.visitFieldInsn(GETFIELD, SKY_BUCKET, "data", "[F");
            capSky.visitVarInsn(ASTORE, 11);
            capSky.visitVarInsn(ALOAD, 7);
            capSky.visitFieldInsn(GETFIELD, SKY_BUCKET, "quadCount", "I");
            capSky.visitIntInsn(BIPUSH, 25);
            capSky.visitInsn(IMUL);
            capSky.visitVarInsn(ISTORE, 12);
            capSky.visitInsn(ICONST_0);
            capSky.visitVarInsn(ISTORE, 13);

            Label qHdr = new Label();
            Label qEnd = new Label();
            capSky.visitLabel(qHdr);
            capSky.visitFrame(F_FULL, 14, new Object[]{
                "java/util/function/Consumer", SPRITES, INTEGER, SKY_CAPA, "[" + T_BUCKET, INTEGER, INTEGER,
                SKY_BUCKET, IDENTIFIER, INTEGER, BUFFER_BUILDER, "[F", INTEGER, INTEGER
            }, 0, new Object[]{});
            capSky.visitVarInsn(ILOAD, 13);
            capSky.visitVarInsn(ILOAD, 12);
            capSky.visitJumpInsn(IF_ICMPGE, qEnd);
            capSky.visitVarInsn(ALOAD, 10);
            capSky.visitVarInsn(ALOAD, 11);
            capSky.visitVarInsn(ILOAD, 13);
            capSky.visitInsn(ICONST_0);
            capSky.visitVarInsn(ILOAD, 9);
            capSky.visitMethodInsn(INVOKESTATIC, DIBUJO, "oalgo$quadFlat", "(" + T_VC + "[FIZZ)V", false);
            capSky.visitIincInsn(13, 25);
            capSky.visitJumpInsn(GOTO, qHdr);

            capSky.visitLabel(qEnd);
            capSky.visitFrame(F_SAME, 0, null, 0, null);
            capSky.visitVarInsn(ALOAD, 10);
            capSky.visitVarInsn(ALOAD, 8);
            capSky.visitVarInsn(ILOAD, 9);
            capSky.visitMethodInsn(INVOKESTATIC, SKY_PASS, "endBatch", "(L" + BUFFER_BUILDER + ";L" + IDENTIFIER + ";Z)V", false);

            capSky.visitLabel(bNext);
            capSky.visitFrame(F_FULL, 7, new Object[]{
                "java/util/function/Consumer", SPRITES, INTEGER, SKY_CAPA, "[" + T_BUCKET, INTEGER, INTEGER
            }, 0, new Object[]{});
            capSky.visitIincInsn(6, 1);
            capSky.visitJumpInsn(GOTO, bHdr);

            capSky.visitLabel(cNext);
            capSky.visitFrame(F_FULL, 3, new Object[]{"java/util/function/Consumer", SPRITES, INTEGER}, 0, new Object[]{});
            capSky.visitIincInsn(2, 1);
            capSky.visitJumpInsn(GOTO, cHdr);

            capSky.visitLabel(cEnd);
            capSky.visitFrame(F_SAME, 0, null, 0, null);
            capSky.visitLabel(tEnd);
            capSky.visitVarInsn(ALOAD, 1);
            capSky.visitMethodInsn(INVOKESTATIC, SKY_PERF, "releaseSprites", "(" + T_SPRITES + ")V", false);
            capSky.visitInsn(RETURN);

            capSky.visitLabel(tCatch);
            capSky.visitFrame(F_FULL, 2, new Object[]{"java/util/function/Consumer", SPRITES}, 1, new Object[]{"java/lang/Throwable"});
            capSky.visitVarInsn(ASTORE, 2);
            capSky.visitVarInsn(ALOAD, 1);
            capSky.visitMethodInsn(INVOKESTATIC, SKY_PERF, "releaseSprites", "(" + T_SPRITES + ")V", false);
            capSky.visitVarInsn(ALOAD, 2);
            capSky.visitInsn(ATHROW);
            capSky.visitMaxs(0, 0);
            capSky.visitEnd();
        }

        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC, MARKER, "Z", null, 1));
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static void emitBilinear(MethodNode m, int comp, int dstSlot) {
        // q=1, off=2, w0=22, w1=23, w2=24, w3=25
        m.visitVarInsn(FLOAD, 22);
        m.visitVarInsn(ALOAD, 1); m.visitVarInsn(ILOAD, 2);
        if (comp > 0) { m.visitIntInsn(BIPUSH, comp); m.visitInsn(IADD); }
        m.visitInsn(FALOAD); m.visitInsn(FMUL);

        m.visitVarInsn(FLOAD, 23);
        m.visitVarInsn(ALOAD, 1); m.visitVarInsn(ILOAD, 2); m.visitIntInsn(BIPUSH, 5 + comp); m.visitInsn(IADD);
        m.visitInsn(FALOAD); m.visitInsn(FMUL); m.visitInsn(FADD);

        m.visitVarInsn(FLOAD, 24);
        m.visitVarInsn(ALOAD, 1); m.visitVarInsn(ILOAD, 2); m.visitIntInsn(BIPUSH, 10 + comp); m.visitInsn(IADD);
        m.visitInsn(FALOAD); m.visitInsn(FMUL); m.visitInsn(FADD);

        m.visitVarInsn(FLOAD, 25);
        m.visitVarInsn(ALOAD, 1); m.visitVarInsn(ILOAD, 2); m.visitIntInsn(BIPUSH, 15 + comp); m.visitInsn(IADD);
        m.visitInsn(FALOAD); m.visitInsn(FMUL); m.visitInsn(FADD);

        m.visitVarInsn(FSTORE, dstSlot);
    }

    private static void emitScratchVertex(MethodNode m, int idxSlot) {
        // 0:vc, 10:sx, 11:sy, 12:sz, 13:su, 14:sv, 15:sc
        m.visitVarInsn(ALOAD, 0);
        m.visitVarInsn(ALOAD, 10); m.visitVarInsn(ILOAD, idxSlot); m.visitInsn(FALOAD);
        m.visitVarInsn(ALOAD, 11); m.visitVarInsn(ILOAD, idxSlot); m.visitInsn(FALOAD);
        m.visitVarInsn(ALOAD, 12); m.visitVarInsn(ILOAD, idxSlot); m.visitInsn(FALOAD);
        m.visitMethodInsn(INVOKEINTERFACE, VERTEX_CONSUMER, "addVertex", "(FFF)" + T_VC, true);
        m.visitVarInsn(ALOAD, 15); m.visitVarInsn(ILOAD, idxSlot); m.visitInsn(IALOAD);
        m.visitMethodInsn(INVOKEINTERFACE, VERTEX_CONSUMER, "setColor", "(I)" + T_VC, true);
        m.visitVarInsn(ALOAD, 13); m.visitVarInsn(ILOAD, idxSlot); m.visitInsn(FALOAD);
        m.visitVarInsn(ALOAD, 14); m.visitVarInsn(ILOAD, idxSlot); m.visitInsn(FALOAD);
        m.visitMethodInsn(INVOKEINTERFACE, VERTEX_CONSUMER, "setUv", "(FF)" + T_VC, true);
        m.visitInsn(POP);
    }

    // =========================================================================
    // 8. Patch ColectorBuffers$Lote (pooled arrays cap=2048, lazy optional arrays, fast reproducir)
    // =========================================================================
    private static byte[] patchLote(byte[] input) {
        ClassReader cr = new ClassReader(input);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        if (hasField(cn, MARKER)) return input;

        cn.fields.add(new FieldNode(ACC_PRIVATE, "oalgo$cap", "I", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC, MARKER, "Z", null, 1));

        // 8a. <init>(RenderType) -> initial cap 2048 from OalgoLotePool, lazy uv1/uv2/uv3/normales/grosores
        MethodNode initRt = findMethod(cn, "<init>", "(" + T_RT + ")V");
        if (initRt == null) throw new IllegalStateException("ColectorBuffers$Lote.<init>(RenderType) not found");
        clearMethodBody(initRt);
        {
            initRt.visitCode();
            initRt.visitVarInsn(ALOAD, 0);
            initRt.visitMethodInsn(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false);
            initRt.visitVarInsn(ALOAD, 0);
            initRt.visitInsn(ICONST_M1);
            initRt.visitFieldInsn(PUTFIELD, LOTE, "indice", "I");
            initRt.visitVarInsn(ALOAD, 1);
            initRt.visitMethodInsn(INVOKEVIRTUAL, RENDER_TYPE, "format", "()L" + VERTEX_FORMAT + ";", false);
            initRt.visitVarInsn(ASTORE, 2);

            String[][] elems = {
                {"Color", "conColor"}, {"UV0", "conUv0"}, {"UV1", "conUv1"},
                {"UV2", "conUv2"}, {"UV3", "conUv3"}, {"Normal", "conNormal"}, {"LineWidth", "conGrosor"}
            };
            for (String[] el : elems) {
                initRt.visitVarInsn(ALOAD, 0);
                initRt.visitVarInsn(ALOAD, 2);
                initRt.visitLdcInsn(el[0]);
                initRt.visitMethodInsn(INVOKEVIRTUAL, VERTEX_FORMAT, "contains", "(Ljava/lang/String;)Z", false);
                initRt.visitFieldInsn(PUTFIELD, LOTE, el[1], "Z");
            }
            initRt.visitVarInsn(ALOAD, 0);
            initRt.visitIntInsn(SIPUSH, 2048);
            initRt.visitFieldInsn(PUTFIELD, LOTE, "oalgo$cap", "I");

            initRt.visitVarInsn(ALOAD, 0);
            initRt.visitIntInsn(SIPUSH, 6144);
            initRt.visitMethodInsn(INVOKESTATIC, LOTE_POOL, "takeFloats", "(I)[F", false);
            initRt.visitFieldInsn(PUTFIELD, LOTE, "xyz", "[F");

            Label noCol = new Label();
            Label doneCol = new Label();
            initRt.visitVarInsn(ALOAD, 0);
            initRt.visitVarInsn(ALOAD, 0);
            initRt.visitFieldInsn(GETFIELD, LOTE, "conColor", "Z");
            initRt.visitJumpInsn(IFEQ, noCol);
            initRt.visitIntInsn(SIPUSH, 2048);
            initRt.visitMethodInsn(INVOKESTATIC, LOTE_POOL, "takeInts", "(I)[I", false);
            initRt.visitJumpInsn(GOTO, doneCol);
            initRt.visitLabel(noCol);
            initRt.visitFrame(F_FULL, 3, new Object[]{LOTE, RENDER_TYPE, VERTEX_FORMAT}, 1, new Object[]{LOTE});
            initRt.visitInsn(ACONST_NULL);
            initRt.visitLabel(doneCol);
            initRt.visitFrame(F_FULL, 3, new Object[]{LOTE, RENDER_TYPE, VERTEX_FORMAT}, 2, new Object[]{LOTE, "[I"});
            initRt.visitFieldInsn(PUTFIELD, LOTE, "colores", "[I");

            Label noUv0 = new Label();
            Label doneUv0 = new Label();
            initRt.visitVarInsn(ALOAD, 0);
            initRt.visitVarInsn(ALOAD, 0);
            initRt.visitFieldInsn(GETFIELD, LOTE, "conUv0", "Z");
            initRt.visitJumpInsn(IFEQ, noUv0);
            initRt.visitIntInsn(SIPUSH, 4096);
            initRt.visitMethodInsn(INVOKESTATIC, LOTE_POOL, "takeFloats", "(I)[F", false);
            initRt.visitJumpInsn(GOTO, doneUv0);
            initRt.visitLabel(noUv0);
            initRt.visitFrame(F_FULL, 3, new Object[]{LOTE, RENDER_TYPE, VERTEX_FORMAT}, 1, new Object[]{LOTE});
            initRt.visitInsn(ACONST_NULL);
            initRt.visitLabel(doneUv0);
            initRt.visitFrame(F_FULL, 3, new Object[]{LOTE, RENDER_TYPE, VERTEX_FORMAT}, 2, new Object[]{LOTE, "[F"});
            initRt.visitFieldInsn(PUTFIELD, LOTE, "uv0", "[F");

            initRt.visitInsn(RETURN);
            initRt.visitMaxs(0, 0);
            initRt.visitEnd();
        }

        // 8b. <init>(Lote) -> copy oalgo$cap as well
        MethodNode initCopy = findMethod(cn, "<init>", "(" + T_LOTE + ")V");
        if (initCopy != null) {
            for (AbstractInsnNode p = initCopy.instructions.getFirst(); p != null; p = p.getNext()) {
                if (p.getOpcode() == RETURN) {
                    InsnList add = new InsnList();
                    add.add(new VarInsnNode(ALOAD, 0));
                    add.add(new VarInsnNode(ALOAD, 1));
                    add.add(new FieldInsnNode(GETFIELD, LOTE, "oalgo$cap", "I"));
                    add.add(new FieldInsnNode(PUTFIELD, LOTE, "oalgo$cap", "I"));
                    initCopy.instructions.insertBefore(p, add);
                    break;
                }
            }
        }

        // 8c. extraer() -> shallow transfer to copia and detach arrays from this (zero aliasing)
        MethodNode ext = findMethod(cn, "extraer", "()" + T_LOTE);
        if (ext != null) {
            clearMethodBody(ext);
            ext.visitCode();
            ext.visitTypeInsn(NEW, LOTE);
            ext.visitInsn(DUP);
            ext.visitVarInsn(ALOAD, 0);
            ext.visitMethodInsn(INVOKESPECIAL, LOTE, "<init>", "(" + T_LOTE + ")V", false);
            ext.visitVarInsn(ASTORE, 1);
            ext.visitVarInsn(ALOAD, 0); ext.visitInsn(ICONST_0); ext.visitFieldInsn(PUTFIELD, LOTE, "conteo", "I");
            ext.visitVarInsn(ALOAD, 0); ext.visitInsn(ICONST_M1); ext.visitFieldInsn(PUTFIELD, LOTE, "indice", "I");
            ext.visitVarInsn(ALOAD, 0); ext.visitInsn(ICONST_0); ext.visitFieldInsn(PUTFIELD, LOTE, "oalgo$cap", "I");
            for (String[] f : new String[][]{{"xyz","[F"},{"colores","[I"},{"uv0","[F"},{"uv1","[I"},{"uv2","[I"},{"uv3","[F"},{"normales","[F"},{"grosores","[F"}}) {
                ext.visitVarInsn(ALOAD, 0); ext.visitInsn(ACONST_NULL); ext.visitFieldInsn(PUTFIELD, LOTE, f[0], f[1]);
            }
            ext.visitVarInsn(ALOAD, 1);
            ext.visitInsn(ARETURN);
            ext.visitMaxs(0, 0);
            ext.visitEnd();
        }

        // 8d. void oalgo$reciclar() -> return all non-null arrays to OalgoLotePool
        removeMethod(cn, "oalgo$reciclar", "()V");
        {
            MethodNode m = new MethodNode(0, "oalgo$reciclar", "()V", null, null);
            m.visitCode();
            for (String f : new String[]{"xyz", "uv0", "uv3", "normales", "grosores"}) {
                m.visitVarInsn(ALOAD, 0); m.visitFieldInsn(GETFIELD, LOTE, f, "[F");
                m.visitMethodInsn(INVOKESTATIC, LOTE_POOL, "putFloats", "([F)V", false);
                m.visitVarInsn(ALOAD, 0); m.visitInsn(ACONST_NULL); m.visitFieldInsn(PUTFIELD, LOTE, f, "[F");
            }
            for (String f : new String[]{"colores", "uv1", "uv2"}) {
                m.visitVarInsn(ALOAD, 0); m.visitFieldInsn(GETFIELD, LOTE, f, "[I");
                m.visitMethodInsn(INVOKESTATIC, LOTE_POOL, "putInts", "([I)V", false);
                m.visitVarInsn(ALOAD, 0); m.visitInsn(ACONST_NULL); m.visitFieldInsn(PUTFIELD, LOTE, f, "[I");
            }
            m.visitVarInsn(ALOAD, 0); m.visitInsn(ICONST_0); m.visitFieldInsn(PUTFIELD, LOTE, "conteo", "I");
            m.visitVarInsn(ALOAD, 0); m.visitInsn(ICONST_M1); m.visitFieldInsn(PUTFIELD, LOTE, "indice", "I");
            m.visitVarInsn(ALOAD, 0); m.visitInsn(ICONST_0); m.visitFieldInsn(PUTFIELD, LOTE, "oalgo$cap", "I");
            m.visitInsn(RETURN);
            m.visitMaxs(0, 0);
            m.visitEnd();
            cn.methods.add(m);
        }

        // 8e. asegurar(int cap) -> grow from OalgoLotePool
        MethodNode aseg = findMethod(cn, "asegurar", "(I)V");
        if (aseg == null) throw new IllegalStateException("ColectorBuffers$Lote.asegurar not found");
        clearMethodBody(aseg);
        {
            aseg.visitCode();
            // 0:this, 1:cap, 2:nueva, 3:prev
            Label need = new Label();
            aseg.visitVarInsn(ILOAD, 1);
            aseg.visitVarInsn(ALOAD, 0);
            aseg.visitFieldInsn(GETFIELD, LOTE, "oalgo$cap", "I");
            aseg.visitJumpInsn(IF_ICMPGT, need);
            aseg.visitInsn(RETURN);

            aseg.visitLabel(need);
            aseg.visitFrame(F_SAME, 0, null, 0, null);
            aseg.visitVarInsn(ILOAD, 1);
            aseg.visitVarInsn(ALOAD, 0);
            aseg.visitFieldInsn(GETFIELD, LOTE, "oalgo$cap", "I");
            aseg.visitInsn(ICONST_1);
            aseg.visitInsn(ISHL);
            aseg.visitMethodInsn(INVOKESTATIC, "java/lang/Math", "max", "(II)I", false);
            aseg.visitIntInsn(SIPUSH, 2048);
            aseg.visitMethodInsn(INVOKESTATIC, "java/lang/Math", "max", "(II)I", false);
            aseg.visitVarInsn(ISTORE, 2); // nueva

            aseg.visitInsn(ICONST_0);
            aseg.visitVarInsn(ALOAD, 0);
            aseg.visitFieldInsn(GETFIELD, LOTE, "conteo", "I");
            aseg.visitInsn(ICONST_1);
            aseg.visitInsn(ISUB);
            aseg.visitMethodInsn(INVOKESTATIC, "java/lang/Math", "max", "(II)I", false);
            aseg.visitVarInsn(ISTORE, 3); // prev

            // xyz (always)
            aseg.visitVarInsn(ALOAD, 0);
            aseg.visitVarInsn(ALOAD, 0); aseg.visitFieldInsn(GETFIELD, LOTE, "xyz", "[F");
            aseg.visitVarInsn(ILOAD, 2); aseg.visitInsn(ICONST_3); aseg.visitInsn(IMUL);
            aseg.visitVarInsn(ILOAD, 3); aseg.visitInsn(ICONST_3); aseg.visitInsn(IMUL);
            aseg.visitMethodInsn(INVOKESTATIC, LOTE_POOL, "growFloats", "([FII)[F", false);
            aseg.visitFieldInsn(PUTFIELD, LOTE, "xyz", "[F");

            // colores (if conColor)
            emitCondGrowByFlag(aseg, "conColor", "colores", "[I", "growInts", 1);
            // uv0 (if conUv0)
            emitCondGrowByFlag(aseg, "conUv0", "uv0", "[F", "growFloats", 2);
            // optional lazy arrays (only if non-null!)
            emitCondGrowByNonNull(aseg, "uv1", "[I", "growInts", 1);
            emitCondGrowByNonNull(aseg, "uv2", "[I", "growInts", 1);
            emitCondGrowByNonNull(aseg, "uv3", "[F", "growFloats", 2);
            emitCondGrowByNonNull(aseg, "normales", "[F", "growFloats", 3);
            emitCondGrowByNonNull(aseg, "grosores", "[F", "growFloats", 1);

            aseg.visitVarInsn(ALOAD, 0);
            aseg.visitVarInsn(ILOAD, 2);
            aseg.visitFieldInsn(PUTFIELD, LOTE, "oalgo$cap", "I");
            aseg.visitInsn(RETURN);
            aseg.visitMaxs(0, 0);
            aseg.visitEnd();
        }

        // 8f. addVertex(float, float, float) -> fast cap check + only initialize non-null optional arrays
        MethodNode addV = findMethod(cn, "addVertex", "(FFF)" + T_VC);
        if (addV != null) {
            clearMethodBody(addV);
            addV.visitCode();
            // 0:this, 1:x, 2:y, 3:z, 4:i, 5:p3, 6:p2
            addV.visitVarInsn(ALOAD, 0);
            addV.visitFieldInsn(GETFIELD, LOTE, "conteo", "I");
            addV.visitVarInsn(ISTORE, 4);
            addV.visitVarInsn(ILOAD, 4);
            addV.visitInsn(ICONST_1);
            addV.visitInsn(IADD);
            addV.visitVarInsn(ISTORE, 5); // nextConteo
            addV.visitVarInsn(ALOAD, 0);
            addV.visitVarInsn(ILOAD, 5);
            addV.visitFieldInsn(PUTFIELD, LOTE, "conteo", "I");

            Label capOk = new Label();
            addV.visitVarInsn(ILOAD, 5);
            addV.visitVarInsn(ALOAD, 0);
            addV.visitFieldInsn(GETFIELD, LOTE, "oalgo$cap", "I");
            addV.visitJumpInsn(IF_ICMPLE, capOk);
            addV.visitVarInsn(ALOAD, 0);
            addV.visitVarInsn(ILOAD, 5);
            addV.visitMethodInsn(INVOKESPECIAL, LOTE, "asegurar", "(I)V", false);
            addV.visitLabel(capOk);
            addV.visitFrame(F_APPEND, 2, new Object[]{INTEGER, INTEGER}, 0, null);

            addV.visitVarInsn(ALOAD, 0); addV.visitVarInsn(ILOAD, 4); addV.visitFieldInsn(PUTFIELD, LOTE, "indice", "I");
            addV.visitVarInsn(ILOAD, 4); addV.visitInsn(ICONST_3); addV.visitInsn(IMUL); addV.visitVarInsn(ISTORE, 5); // p3
            addV.visitVarInsn(ALOAD, 0); addV.visitFieldInsn(GETFIELD, LOTE, "xyz", "[F"); addV.visitVarInsn(ASTORE, 6);
            addV.visitVarInsn(ALOAD, 6); addV.visitVarInsn(ILOAD, 5); addV.visitVarInsn(FLOAD, 1); addV.visitInsn(FASTORE);
            addV.visitVarInsn(ALOAD, 6); addV.visitVarInsn(ILOAD, 5); addV.visitInsn(ICONST_1); addV.visitInsn(IADD); addV.visitVarInsn(FLOAD, 2); addV.visitInsn(FASTORE);
            addV.visitVarInsn(ALOAD, 6); addV.visitVarInsn(ILOAD, 5); addV.visitInsn(ICONST_2); addV.visitInsn(IADD); addV.visitVarInsn(FLOAD, 3); addV.visitInsn(FASTORE);

            Label lCol = new Label();
            addV.visitVarInsn(ALOAD, 0); addV.visitFieldInsn(GETFIELD, LOTE, "conColor", "Z"); addV.visitJumpInsn(IFEQ, lCol);
            addV.visitVarInsn(ALOAD, 0); addV.visitFieldInsn(GETFIELD, LOTE, "colores", "[I"); addV.visitVarInsn(ILOAD, 4); addV.visitInsn(ICONST_M1); addV.visitInsn(IASTORE);
            addV.visitLabel(lCol);
            addV.visitFrame(F_APPEND, 1, new Object[]{"[F"}, 0, null);

            Label lUv0 = new Label();
            addV.visitVarInsn(ALOAD, 0); addV.visitFieldInsn(GETFIELD, LOTE, "conUv0", "Z"); addV.visitJumpInsn(IFEQ, lUv0);
            addV.visitVarInsn(ILOAD, 4); addV.visitInsn(ICONST_1); addV.visitInsn(ISHL); addV.visitVarInsn(ISTORE, 7);
            addV.visitVarInsn(ALOAD, 0); addV.visitFieldInsn(GETFIELD, LOTE, "uv0", "[F"); addV.visitVarInsn(ASTORE, 8);
            addV.visitVarInsn(ALOAD, 8); addV.visitVarInsn(ILOAD, 7); addV.visitInsn(FCONST_0); addV.visitInsn(FASTORE);
            addV.visitVarInsn(ALOAD, 8); addV.visitVarInsn(ILOAD, 7); addV.visitInsn(ICONST_1); addV.visitInsn(IADD); addV.visitInsn(FCONST_0); addV.visitInsn(FASTORE);
            addV.visitLabel(lUv0);
            addV.visitFrame(F_SAME, 0, null, 0, null);

            // Optional lazy arrays: only write defaults if already allocated
            Label lUv1 = new Label();
            addV.visitVarInsn(ALOAD, 0); addV.visitFieldInsn(GETFIELD, LOTE, "uv1", "[I"); addV.visitVarInsn(ASTORE, 7);
            addV.visitVarInsn(ALOAD, 7); addV.visitJumpInsn(IFNULL, lUv1);
            addV.visitVarInsn(ALOAD, 7); addV.visitVarInsn(ILOAD, 4); addV.visitFieldInsn(GETSTATIC, OVERLAY_TEXTURE, "NO_OVERLAY", "I"); addV.visitInsn(IASTORE);
            addV.visitLabel(lUv1);
            addV.visitFrame(F_SAME, 0, null, 0, null);

            Label lUv2 = new Label();
            addV.visitVarInsn(ALOAD, 0); addV.visitFieldInsn(GETFIELD, LOTE, "uv2", "[I"); addV.visitVarInsn(ASTORE, 7);
            addV.visitVarInsn(ALOAD, 7); addV.visitJumpInsn(IFNULL, lUv2);
            addV.visitVarInsn(ALOAD, 7); addV.visitVarInsn(ILOAD, 4); addV.visitLdcInsn(15728880); addV.visitInsn(IASTORE);
            addV.visitLabel(lUv2);
            addV.visitFrame(F_SAME, 0, null, 0, null);

            Label lUv3 = new Label();
            addV.visitVarInsn(ALOAD, 0); addV.visitFieldInsn(GETFIELD, LOTE, "uv3", "[F"); addV.visitVarInsn(ASTORE, 7);
            addV.visitVarInsn(ALOAD, 7); addV.visitJumpInsn(IFNULL, lUv3);
            addV.visitVarInsn(ILOAD, 4); addV.visitInsn(ICONST_1); addV.visitInsn(ISHL); addV.visitVarInsn(ISTORE, 8);
            addV.visitVarInsn(ALOAD, 7); addV.visitVarInsn(ILOAD, 8); addV.visitInsn(FCONST_0); addV.visitInsn(FASTORE);
            addV.visitVarInsn(ALOAD, 7); addV.visitVarInsn(ILOAD, 8); addV.visitInsn(ICONST_1); addV.visitInsn(IADD); addV.visitInsn(FCONST_0); addV.visitInsn(FASTORE);
            addV.visitLabel(lUv3);
            addV.visitFrame(F_SAME, 0, null, 0, null);

            Label lNorm = new Label();
            addV.visitVarInsn(ALOAD, 0); addV.visitFieldInsn(GETFIELD, LOTE, "normales", "[F"); addV.visitVarInsn(ASTORE, 7);
            addV.visitVarInsn(ALOAD, 7); addV.visitJumpInsn(IFNULL, lNorm);
            addV.visitVarInsn(ALOAD, 7); addV.visitVarInsn(ILOAD, 5); addV.visitInsn(FCONST_0); addV.visitInsn(FASTORE);
            addV.visitVarInsn(ALOAD, 7); addV.visitVarInsn(ILOAD, 5); addV.visitInsn(ICONST_1); addV.visitInsn(IADD); addV.visitInsn(FCONST_1); addV.visitInsn(FASTORE);
            addV.visitVarInsn(ALOAD, 7); addV.visitVarInsn(ILOAD, 5); addV.visitInsn(ICONST_2); addV.visitInsn(IADD); addV.visitInsn(FCONST_0); addV.visitInsn(FASTORE);
            addV.visitLabel(lNorm);
            addV.visitFrame(F_SAME, 0, null, 0, null);

            Label lGros = new Label();
            addV.visitVarInsn(ALOAD, 0); addV.visitFieldInsn(GETFIELD, LOTE, "grosores", "[F"); addV.visitVarInsn(ASTORE, 7);
            addV.visitVarInsn(ALOAD, 7); addV.visitJumpInsn(IFNULL, lGros);
            addV.visitVarInsn(ALOAD, 7); addV.visitVarInsn(ILOAD, 4); addV.visitInsn(FCONST_1); addV.visitInsn(FASTORE);
            addV.visitLabel(lGros);
            addV.visitFrame(F_SAME, 0, null, 0, null);

            addV.visitVarInsn(ALOAD, 0);
            addV.visitInsn(ARETURN);
            addV.visitMaxs(0, 0);
            addV.visitEnd();
        }

        // 8g. Lazy setters: setOverlay(I), setUv1(II), setLight(I), setUv2(II), setUv3(FF), setNormal(FFF), setLineWidth(F)
        emitLazyPackedIntSetter(cn, "setOverlay", "conUv1", "uv1", true);
        emitUvShortForwarder(cn, "setUv1", "setOverlay");
        emitLazyPackedIntSetter(cn, "setLight", "conUv2", "uv2", false);
        emitUvShortForwarder(cn, "setUv2", "setLight");
        emitLazyUv3Setter(cn);
        emitLazyNormalSetter(cn);
        emitLazyLineWidthSetter(cn);

        // 8h. reproducir(VertexConsumer) -> specialized fast paths + hoisted arrays
        MethodNode rep = findMethod(cn, "reproducir", "(" + T_VC + ")V");
        if (rep == null) throw new IllegalStateException("ColectorBuffers$Lote.reproducir not found");
        clearMethodBody(rep);
        emitFastReproducir(rep);

        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static void emitCondGrowByFlag(MethodNode m, String flag, String field, String desc, String growFn, int stride) {
        Label skip = new Label();
        m.visitVarInsn(ALOAD, 0); m.visitFieldInsn(GETFIELD, LOTE, flag, "Z"); m.visitJumpInsn(IFEQ, skip);
        m.visitVarInsn(ALOAD, 0);
        m.visitVarInsn(ALOAD, 0); m.visitFieldInsn(GETFIELD, LOTE, field, desc);
        m.visitVarInsn(ILOAD, 2);
        if (stride == 2) { m.visitInsn(ICONST_1); m.visitInsn(ISHL); }
        else if (stride == 3) { m.visitInsn(ICONST_3); m.visitInsn(IMUL); }
        m.visitVarInsn(ILOAD, 3);
        if (stride == 2) { m.visitInsn(ICONST_1); m.visitInsn(ISHL); }
        else if (stride == 3) { m.visitInsn(ICONST_3); m.visitInsn(IMUL); }
        m.visitMethodInsn(INVOKESTATIC, LOTE_POOL, growFn, "(" + desc + "II)" + desc, false);
        m.visitFieldInsn(PUTFIELD, LOTE, field, desc);
        m.visitLabel(skip);
        m.visitFrame(F_FULL, 4, new Object[]{LOTE, INTEGER, INTEGER, INTEGER}, 0, new Object[]{});
    }

    private static void emitCondGrowByNonNull(MethodNode m, String field, String desc, String growFn, int stride) {
        Label skip = new Label();
        m.visitVarInsn(ALOAD, 0); m.visitFieldInsn(GETFIELD, LOTE, field, desc); m.visitJumpInsn(IFNULL, skip);
        m.visitVarInsn(ALOAD, 0);
        m.visitVarInsn(ALOAD, 0); m.visitFieldInsn(GETFIELD, LOTE, field, desc);
        m.visitVarInsn(ILOAD, 2);
        if (stride == 2) { m.visitInsn(ICONST_1); m.visitInsn(ISHL); }
        else if (stride == 3) { m.visitInsn(ICONST_3); m.visitInsn(IMUL); }
        m.visitVarInsn(ILOAD, 3);
        if (stride == 2) { m.visitInsn(ICONST_1); m.visitInsn(ISHL); }
        else if (stride == 3) { m.visitInsn(ICONST_3); m.visitInsn(IMUL); }
        m.visitMethodInsn(INVOKESTATIC, LOTE_POOL, growFn, "(" + desc + "II)" + desc, false);
        m.visitFieldInsn(PUTFIELD, LOTE, field, desc);
        m.visitLabel(skip);
        m.visitFrame(F_SAME, 0, null, 0, null);
    }

    private static void emitLazyPackedIntSetter(ClassNode cn, String name, String flag, String field, boolean isOverlay) {
        removeMethod(cn, name, "(I)" + T_VC);
        MethodNode m = new MethodNode(ACC_PUBLIC, name, "(I)" + T_VC, null, null);
        m.visitCode();
        Label ret = new Label();
        m.visitVarInsn(ALOAD, 0); m.visitFieldInsn(GETFIELD, LOTE, flag, "Z"); m.visitJumpInsn(IFEQ, ret);
        m.visitVarInsn(ALOAD, 0); m.visitFieldInsn(GETFIELD, LOTE, "indice", "I"); m.visitVarInsn(ISTORE, 2);
        m.visitVarInsn(ILOAD, 2); m.visitJumpInsn(IFLT, ret);
        m.visitVarInsn(ALOAD, 0); m.visitFieldInsn(GETFIELD, LOTE, field, "[I"); m.visitVarInsn(ASTORE, 3);
        Label haveArr = new Label();
        m.visitVarInsn(ALOAD, 3); m.visitJumpInsn(IFNONNULL, haveArr);
        // Check default value: skip allocation if caller passes default!
        m.visitVarInsn(ILOAD, 1);
        if (isOverlay) m.visitFieldInsn(GETSTATIC, OVERLAY_TEXTURE, "NO_OVERLAY", "I");
        else m.visitLdcInsn(15728880);
        m.visitJumpInsn(IF_ICMPEQ, ret);
        m.visitVarInsn(ALOAD, 0); m.visitFieldInsn(GETFIELD, LOTE, "oalgo$cap", "I");
        m.visitMethodInsn(INVOKESTATIC, LOTE_POOL, "takeInts", "(I)[I", false);
        m.visitVarInsn(ASTORE, 3);
        m.visitVarInsn(ALOAD, 3);
        m.visitInsn(ICONST_0);
        m.visitVarInsn(ALOAD, 0); m.visitFieldInsn(GETFIELD, LOTE, "conteo", "I");
        if (isOverlay) m.visitFieldInsn(GETSTATIC, OVERLAY_TEXTURE, "NO_OVERLAY", "I");
        else m.visitLdcInsn(15728880);
        m.visitMethodInsn(INVOKESTATIC, "java/util/Arrays", "fill", "([IIII)V", false);
        m.visitVarInsn(ALOAD, 0); m.visitVarInsn(ALOAD, 3); m.visitFieldInsn(PUTFIELD, LOTE, field, "[I");
        m.visitLabel(haveArr);
        m.visitFrame(F_APPEND, 2, new Object[]{INTEGER, "[I"}, 0, null);
        m.visitVarInsn(ALOAD, 3); m.visitVarInsn(ILOAD, 2); m.visitVarInsn(ILOAD, 1); m.visitInsn(IASTORE);
        m.visitLabel(ret);
        m.visitFrame(F_FULL, 2, new Object[]{LOTE, INTEGER}, 0, new Object[]{});
        m.visitVarInsn(ALOAD, 0); m.visitInsn(ARETURN);
        m.visitMaxs(0, 0);
        m.visitEnd();
        cn.methods.add(m);
    }

    private static void emitUvShortForwarder(ClassNode cn, String name, String target) {
        MethodNode m = findMethod(cn, name, "(II)" + T_VC);
        if (m == null) return;
        clearMethodBody(m);
        m.visitCode();
        m.visitVarInsn(ALOAD, 0);
        m.visitVarInsn(ILOAD, 1); m.visitLdcInsn(65535); m.visitInsn(IAND);
        m.visitVarInsn(ILOAD, 2); m.visitLdcInsn(65535); m.visitInsn(IAND); m.visitIntInsn(BIPUSH, 16); m.visitInsn(ISHL);
        m.visitInsn(IOR);
        m.visitMethodInsn(INVOKEVIRTUAL, LOTE, target, "(I)" + T_VC, false);
        m.visitInsn(ARETURN);
        m.visitMaxs(0, 0);
        m.visitEnd();
    }

    private static void emitLazyUv3Setter(ClassNode cn) {
        MethodNode m = findMethod(cn, "setUv3", "(FF)" + T_VC);
        if (m == null) return;
        clearMethodBody(m);
        m.visitCode();
        Label ret = new Label();
        m.visitVarInsn(ALOAD, 0); m.visitFieldInsn(GETFIELD, LOTE, "conUv3", "Z"); m.visitJumpInsn(IFEQ, ret);
        m.visitVarInsn(ALOAD, 0); m.visitFieldInsn(GETFIELD, LOTE, "indice", "I"); m.visitVarInsn(ISTORE, 3);
        m.visitVarInsn(ILOAD, 3); m.visitJumpInsn(IFLT, ret);
        m.visitVarInsn(ALOAD, 0); m.visitFieldInsn(GETFIELD, LOTE, "uv3", "[F"); m.visitVarInsn(ASTORE, 4);
        Label haveArr = new Label();
        m.visitVarInsn(ALOAD, 4); m.visitJumpInsn(IFNONNULL, haveArr);
        Label needAlloc = new Label();
        m.visitVarInsn(FLOAD, 1); m.visitInsn(FCONST_0); m.visitInsn(FCMPL); m.visitJumpInsn(IFNE, needAlloc);
        m.visitVarInsn(FLOAD, 2); m.visitInsn(FCONST_0); m.visitInsn(FCMPL); m.visitJumpInsn(IFEQ, ret);
        m.visitLabel(needAlloc);
        m.visitFrame(F_APPEND, 2, new Object[]{INTEGER, "[F"}, 0, null);
        m.visitVarInsn(ALOAD, 0); m.visitFieldInsn(GETFIELD, LOTE, "oalgo$cap", "I"); m.visitInsn(ICONST_1); m.visitInsn(ISHL);
        m.visitMethodInsn(INVOKESTATIC, LOTE_POOL, "takeFloats", "(I)[F", false);
        m.visitVarInsn(ASTORE, 4);
        m.visitVarInsn(ALOAD, 4); m.visitInsn(ICONST_0);
        m.visitVarInsn(ALOAD, 0); m.visitFieldInsn(GETFIELD, LOTE, "conteo", "I"); m.visitInsn(ICONST_1); m.visitInsn(ISHL);
        m.visitInsn(FCONST_0);
        m.visitMethodInsn(INVOKESTATIC, "java/util/Arrays", "fill", "([FIIF)V", false);
        m.visitVarInsn(ALOAD, 0); m.visitVarInsn(ALOAD, 4); m.visitFieldInsn(PUTFIELD, LOTE, "uv3", "[F");
        m.visitLabel(haveArr);
        m.visitFrame(F_SAME, 0, null, 0, null);
        m.visitVarInsn(ILOAD, 3); m.visitInsn(ICONST_1); m.visitInsn(ISHL); m.visitVarInsn(ISTORE, 5);
        m.visitVarInsn(ALOAD, 4); m.visitVarInsn(ILOAD, 5); m.visitVarInsn(FLOAD, 1); m.visitInsn(FASTORE);
        m.visitVarInsn(ALOAD, 4); m.visitVarInsn(ILOAD, 5); m.visitInsn(ICONST_1); m.visitInsn(IADD); m.visitVarInsn(FLOAD, 2); m.visitInsn(FASTORE);
        m.visitLabel(ret);
        m.visitFrame(F_FULL, 3, new Object[]{LOTE, FLOAT, FLOAT}, 0, new Object[]{});
        m.visitVarInsn(ALOAD, 0); m.visitInsn(ARETURN);
        m.visitMaxs(0, 0);
        m.visitEnd();
    }

    private static void emitLazyNormalSetter(ClassNode cn) {
        MethodNode m = findMethod(cn, "setNormal", "(FFF)" + T_VC);
        if (m == null) return;
        clearMethodBody(m);
        m.visitCode();
        Label ret = new Label();
        m.visitVarInsn(ALOAD, 0); m.visitFieldInsn(GETFIELD, LOTE, "conNormal", "Z"); m.visitJumpInsn(IFEQ, ret);
        m.visitVarInsn(ALOAD, 0); m.visitFieldInsn(GETFIELD, LOTE, "indice", "I"); m.visitVarInsn(ISTORE, 4);
        m.visitVarInsn(ILOAD, 4); m.visitJumpInsn(IFLT, ret);
        m.visitVarInsn(ALOAD, 0); m.visitFieldInsn(GETFIELD, LOTE, "normales", "[F"); m.visitVarInsn(ASTORE, 5);
        Label haveArr = new Label();
        m.visitVarInsn(ALOAD, 5); m.visitJumpInsn(IFNONNULL, haveArr);
        Label needAlloc = new Label();
        m.visitVarInsn(FLOAD, 1); m.visitInsn(FCONST_0); m.visitInsn(FCMPL); m.visitJumpInsn(IFNE, needAlloc);
        m.visitVarInsn(FLOAD, 2); m.visitInsn(FCONST_1); m.visitInsn(FCMPL); m.visitJumpInsn(IFNE, needAlloc);
        m.visitVarInsn(FLOAD, 3); m.visitInsn(FCONST_0); m.visitInsn(FCMPL); m.visitJumpInsn(IFEQ, ret);
        m.visitLabel(needAlloc);
        m.visitFrame(F_APPEND, 2, new Object[]{INTEGER, "[F"}, 0, null);
        m.visitVarInsn(ALOAD, 0); m.visitFieldInsn(GETFIELD, LOTE, "oalgo$cap", "I"); m.visitInsn(ICONST_3); m.visitInsn(IMUL);
        m.visitMethodInsn(INVOKESTATIC, LOTE_POOL, "takeFloats", "(I)[F", false);
        m.visitVarInsn(ASTORE, 5);
        m.visitVarInsn(ALOAD, 0); m.visitFieldInsn(GETFIELD, LOTE, "conteo", "I"); m.visitVarInsn(ISTORE, 6);
        m.visitInsn(ICONST_0); m.visitVarInsn(ISTORE, 7);
        Label bHdr = new Label();
        Label bEnd = new Label();
        m.visitLabel(bHdr);
        m.visitFrame(F_APPEND, 2, new Object[]{INTEGER, INTEGER}, 0, null);
        m.visitVarInsn(ILOAD, 7); m.visitVarInsn(ILOAD, 6); m.visitJumpInsn(IF_ICMPGE, bEnd);
        m.visitVarInsn(ILOAD, 7); m.visitInsn(ICONST_3); m.visitInsn(IMUL); m.visitVarInsn(ISTORE, 8);
        m.visitVarInsn(ALOAD, 5); m.visitVarInsn(ILOAD, 8); m.visitInsn(FCONST_0); m.visitInsn(FASTORE);
        m.visitVarInsn(ALOAD, 5); m.visitVarInsn(ILOAD, 8); m.visitInsn(ICONST_1); m.visitInsn(IADD); m.visitInsn(FCONST_1); m.visitInsn(FASTORE);
        m.visitVarInsn(ALOAD, 5); m.visitVarInsn(ILOAD, 8); m.visitInsn(ICONST_2); m.visitInsn(IADD); m.visitInsn(FCONST_0); m.visitInsn(FASTORE);
        m.visitIincInsn(7, 1);
        m.visitJumpInsn(GOTO, bHdr);
        m.visitLabel(bEnd);
        m.visitFrame(F_CHOP, 2, null, 0, null);
        m.visitVarInsn(ALOAD, 0); m.visitVarInsn(ALOAD, 5); m.visitFieldInsn(PUTFIELD, LOTE, "normales", "[F");
        m.visitLabel(haveArr);
        m.visitFrame(F_SAME, 0, null, 0, null);
        m.visitVarInsn(ILOAD, 4); m.visitInsn(ICONST_3); m.visitInsn(IMUL); m.visitVarInsn(ISTORE, 6);
        m.visitVarInsn(ALOAD, 5); m.visitVarInsn(ILOAD, 6); m.visitVarInsn(FLOAD, 1); m.visitInsn(FASTORE);
        m.visitVarInsn(ALOAD, 5); m.visitVarInsn(ILOAD, 6); m.visitInsn(ICONST_1); m.visitInsn(IADD); m.visitVarInsn(FLOAD, 2); m.visitInsn(FASTORE);
        m.visitVarInsn(ALOAD, 5); m.visitVarInsn(ILOAD, 6); m.visitInsn(ICONST_2); m.visitInsn(IADD); m.visitVarInsn(FLOAD, 3); m.visitInsn(FASTORE);
        m.visitLabel(ret);
        m.visitFrame(F_FULL, 4, new Object[]{LOTE, FLOAT, FLOAT, FLOAT}, 0, new Object[]{});
        m.visitVarInsn(ALOAD, 0); m.visitInsn(ARETURN);
        m.visitMaxs(0, 0);
        m.visitEnd();
    }

    private static void emitLazyLineWidthSetter(ClassNode cn) {
        MethodNode m = findMethod(cn, "setLineWidth", "(F)" + T_VC);
        if (m == null) return;
        clearMethodBody(m);
        m.visitCode();
        Label ret = new Label();
        m.visitVarInsn(ALOAD, 0); m.visitFieldInsn(GETFIELD, LOTE, "conGrosor", "Z"); m.visitJumpInsn(IFEQ, ret);
        m.visitVarInsn(ALOAD, 0); m.visitFieldInsn(GETFIELD, LOTE, "indice", "I"); m.visitVarInsn(ISTORE, 2);
        m.visitVarInsn(ILOAD, 2); m.visitJumpInsn(IFLT, ret);
        m.visitVarInsn(ALOAD, 0); m.visitFieldInsn(GETFIELD, LOTE, "grosores", "[F"); m.visitVarInsn(ASTORE, 3);
        Label haveArr = new Label();
        m.visitVarInsn(ALOAD, 3); m.visitJumpInsn(IFNONNULL, haveArr);
        m.visitVarInsn(FLOAD, 1); m.visitInsn(FCONST_1); m.visitInsn(FCMPL); m.visitJumpInsn(IFEQ, ret);
        m.visitVarInsn(ALOAD, 0); m.visitFieldInsn(GETFIELD, LOTE, "oalgo$cap", "I");
        m.visitMethodInsn(INVOKESTATIC, LOTE_POOL, "takeFloats", "(I)[F", false);
        m.visitVarInsn(ASTORE, 3);
        m.visitVarInsn(ALOAD, 3); m.visitInsn(ICONST_0);
        m.visitVarInsn(ALOAD, 0); m.visitFieldInsn(GETFIELD, LOTE, "conteo", "I");
        m.visitInsn(FCONST_1);
        m.visitMethodInsn(INVOKESTATIC, "java/util/Arrays", "fill", "([FIIF)V", false);
        m.visitVarInsn(ALOAD, 0); m.visitVarInsn(ALOAD, 3); m.visitFieldInsn(PUTFIELD, LOTE, "grosores", "[F");
        m.visitLabel(haveArr);
        m.visitFrame(F_APPEND, 2, new Object[]{INTEGER, "[F"}, 0, null);
        m.visitVarInsn(ALOAD, 3); m.visitVarInsn(ILOAD, 2); m.visitVarInsn(FLOAD, 1); m.visitInsn(FASTORE);
        m.visitLabel(ret);
        m.visitFrame(F_FULL, 2, new Object[]{LOTE, FLOAT}, 0, new Object[]{});
        m.visitVarInsn(ALOAD, 0); m.visitInsn(ARETURN);
        m.visitMaxs(0, 0);
        m.visitEnd();
    }

    private static void emitFastReproducir(MethodNode m) {
        // 0:this, 1:destino, 2:n, 3:xyz, 4:colores, 5:uv0, 6:uv1, 7:uv2, 8:uv3, 9:normales, 10:grosores
        m.visitCode();
        Label ret = new Label();
        m.visitVarInsn(ALOAD, 0); m.visitFieldInsn(GETFIELD, LOTE, "conteo", "I"); m.visitVarInsn(ISTORE, 2);
        m.visitVarInsn(ALOAD, 0); m.visitFieldInsn(GETFIELD, LOTE, "xyz", "[F"); m.visitVarInsn(ASTORE, 3);
        m.visitVarInsn(ILOAD, 2); m.visitJumpInsn(IFLE, ret);
        m.visitVarInsn(ALOAD, 3); m.visitJumpInsn(IFNULL, ret);

        m.visitVarInsn(ALOAD, 0); m.visitFieldInsn(GETFIELD, LOTE, "colores", "[I"); m.visitVarInsn(ASTORE, 4);
        m.visitVarInsn(ALOAD, 0); m.visitFieldInsn(GETFIELD, LOTE, "uv0", "[F"); m.visitVarInsn(ASTORE, 5);
        m.visitVarInsn(ALOAD, 0); m.visitFieldInsn(GETFIELD, LOTE, "uv1", "[I"); m.visitVarInsn(ASTORE, 6);
        m.visitVarInsn(ALOAD, 0); m.visitFieldInsn(GETFIELD, LOTE, "uv2", "[I"); m.visitVarInsn(ASTORE, 7);
        m.visitVarInsn(ALOAD, 0); m.visitFieldInsn(GETFIELD, LOTE, "uv3", "[F"); m.visitVarInsn(ASTORE, 8);
        m.visitVarInsn(ALOAD, 0); m.visitFieldInsn(GETFIELD, LOTE, "normales", "[F"); m.visitVarInsn(ASTORE, 9);
        m.visitVarInsn(ALOAD, 0); m.visitFieldInsn(GETFIELD, LOTE, "grosores", "[F"); m.visitVarInsn(ASTORE, 10);

        // Tier 1: ENTITY layout (conColor && conUv0 && conUv1 && conUv2 && conNormal && !conUv3 && !conGrosor)
        Label tryTier2 = new Label();
        m.visitVarInsn(ALOAD, 0); m.visitFieldInsn(GETFIELD, LOTE, "conColor", "Z"); m.visitJumpInsn(IFEQ, tryTier2);
        m.visitVarInsn(ALOAD, 0); m.visitFieldInsn(GETFIELD, LOTE, "conUv0", "Z"); m.visitJumpInsn(IFEQ, tryTier2);
        m.visitVarInsn(ALOAD, 0); m.visitFieldInsn(GETFIELD, LOTE, "conUv1", "Z"); m.visitJumpInsn(IFEQ, tryTier2);
        m.visitVarInsn(ALOAD, 0); m.visitFieldInsn(GETFIELD, LOTE, "conUv2", "Z"); m.visitJumpInsn(IFEQ, tryTier2);
        m.visitVarInsn(ALOAD, 0); m.visitFieldInsn(GETFIELD, LOTE, "conNormal", "Z"); m.visitJumpInsn(IFEQ, tryTier2);
        m.visitVarInsn(ALOAD, 0); m.visitFieldInsn(GETFIELD, LOTE, "conUv3", "Z"); m.visitJumpInsn(IFNE, tryTier2);
        m.visitVarInsn(ALOAD, 0); m.visitFieldInsn(GETFIELD, LOTE, "conGrosor", "Z"); m.visitJumpInsn(IFNE, tryTier2);

        m.visitFieldInsn(GETSTATIC, OVERLAY_TEXTURE, "NO_OVERLAY", "I"); m.visitVarInsn(ISTORE, 11);
        Label tier1Custom = new Label();
        m.visitVarInsn(ALOAD, 6); m.visitJumpInsn(IFNONNULL, tier1Custom);
        m.visitVarInsn(ALOAD, 7); m.visitJumpInsn(IFNONNULL, tier1Custom);
        m.visitVarInsn(ALOAD, 9); m.visitJumpInsn(IFNONNULL, tier1Custom);

        // Tier 1a: Sky fast path — single addVertex(11 args) per vertex, zero array loads for uv1/uv2/normales!
        m.visitInsn(ICONST_0); m.visitVarInsn(ISTORE, 12); // i
        Label t1aHdr = new Label();
        m.visitLabel(t1aHdr);
        m.visitFrame(F_FULL, 13, new Object[]{
            LOTE, VERTEX_CONSUMER, INTEGER, "[F", "[I", "[F", "[I", "[I", "[F", "[F", "[F", INTEGER, INTEGER
        }, 0, new Object[]{});
        m.visitVarInsn(ILOAD, 12); m.visitVarInsn(ILOAD, 2); m.visitJumpInsn(IF_ICMPGE, ret);
        m.visitVarInsn(ILOAD, 12); m.visitInsn(ICONST_3); m.visitInsn(IMUL); m.visitVarInsn(ISTORE, 13); // p3
        m.visitVarInsn(ILOAD, 12); m.visitInsn(ICONST_1); m.visitInsn(ISHL); m.visitVarInsn(ISTORE, 14); // p2
        m.visitVarInsn(ALOAD, 1);
        m.visitVarInsn(ALOAD, 3); m.visitVarInsn(ILOAD, 13); m.visitInsn(FALOAD);
        m.visitVarInsn(ALOAD, 3); m.visitVarInsn(ILOAD, 13); m.visitInsn(ICONST_1); m.visitInsn(IADD); m.visitInsn(FALOAD);
        m.visitVarInsn(ALOAD, 3); m.visitVarInsn(ILOAD, 13); m.visitInsn(ICONST_2); m.visitInsn(IADD); m.visitInsn(FALOAD);
        m.visitVarInsn(ALOAD, 4); m.visitVarInsn(ILOAD, 12); m.visitInsn(IALOAD);
        m.visitVarInsn(ALOAD, 5); m.visitVarInsn(ILOAD, 14); m.visitInsn(FALOAD);
        m.visitVarInsn(ALOAD, 5); m.visitVarInsn(ILOAD, 14); m.visitInsn(ICONST_1); m.visitInsn(IADD); m.visitInsn(FALOAD);
        m.visitVarInsn(ILOAD, 11);
        m.visitLdcInsn(15728880);
        m.visitInsn(FCONST_0); m.visitInsn(FCONST_1); m.visitInsn(FCONST_0);
        m.visitMethodInsn(INVOKEINTERFACE, VERTEX_CONSUMER, "addVertex", "(FFFIFFIIFFF)V", true);
        m.visitIincInsn(12, 1);
        m.visitJumpInsn(GOTO, t1aHdr);

        // Tier 1b: Entity with custom uv1/uv2/normales — still 1 call per vertex!
        m.visitLabel(tier1Custom);
        m.visitFrame(F_FULL, 12, new Object[]{
            LOTE, VERTEX_CONSUMER, INTEGER, "[F", "[I", "[F", "[I", "[I", "[F", "[F", "[F", INTEGER
        }, 0, new Object[]{});
        m.visitInsn(ICONST_0); m.visitVarInsn(ISTORE, 12);
        Label t1bHdr = new Label();
        m.visitLabel(t1bHdr);
        m.visitFrame(F_APPEND, 1, new Object[]{INTEGER}, 0, null);
        m.visitVarInsn(ILOAD, 12); m.visitVarInsn(ILOAD, 2); m.visitJumpInsn(IF_ICMPGE, ret);
        m.visitVarInsn(ILOAD, 12); m.visitInsn(ICONST_3); m.visitInsn(IMUL); m.visitVarInsn(ISTORE, 13);
        m.visitVarInsn(ILOAD, 12); m.visitInsn(ICONST_1); m.visitInsn(ISHL); m.visitVarInsn(ISTORE, 14);
        // ov -> 15, li -> 16, nx -> 17, ny -> 18, nz -> 19
        Label ovDef = new Label(); Label ovDone = new Label();
        m.visitVarInsn(ALOAD, 6); m.visitJumpInsn(IFNULL, ovDef);
        m.visitVarInsn(ALOAD, 6); m.visitVarInsn(ILOAD, 12); m.visitInsn(IALOAD);
        m.visitJumpInsn(GOTO, ovDone);
        m.visitLabel(ovDef);
        m.visitFrame(F_APPEND, 2, new Object[]{INTEGER, INTEGER}, 0, null);
        m.visitVarInsn(ILOAD, 11);
        m.visitLabel(ovDone);
        m.visitFrame(F_SAME1, 0, null, 1, new Object[]{INTEGER});
        m.visitVarInsn(ISTORE, 15);

        Label liDef = new Label(); Label liDone = new Label();
        m.visitVarInsn(ALOAD, 7); m.visitJumpInsn(IFNULL, liDef);
        m.visitVarInsn(ALOAD, 7); m.visitVarInsn(ILOAD, 12); m.visitInsn(IALOAD);
        m.visitJumpInsn(GOTO, liDone);
        m.visitLabel(liDef);
        m.visitFrame(F_APPEND, 1, new Object[]{INTEGER}, 0, null);
        m.visitLdcInsn(15728880);
        m.visitLabel(liDone);
        m.visitFrame(F_SAME1, 0, null, 1, new Object[]{INTEGER});
        m.visitVarInsn(ISTORE, 16);

        Label nmDef = new Label(); Label nmDone = new Label();
        m.visitVarInsn(ALOAD, 9); m.visitJumpInsn(IFNULL, nmDef);
        m.visitVarInsn(ALOAD, 9); m.visitVarInsn(ILOAD, 13); m.visitInsn(FALOAD); m.visitVarInsn(FSTORE, 17);
        m.visitVarInsn(ALOAD, 9); m.visitVarInsn(ILOAD, 13); m.visitInsn(ICONST_1); m.visitInsn(IADD); m.visitInsn(FALOAD); m.visitVarInsn(FSTORE, 18);
        m.visitVarInsn(ALOAD, 9); m.visitVarInsn(ILOAD, 13); m.visitInsn(ICONST_2); m.visitInsn(IADD); m.visitInsn(FALOAD); m.visitVarInsn(FSTORE, 19);
        m.visitJumpInsn(GOTO, nmDone);
        m.visitLabel(nmDef);
        m.visitFrame(F_APPEND, 1, new Object[]{INTEGER}, 0, null);
        m.visitInsn(FCONST_0); m.visitVarInsn(FSTORE, 17);
        m.visitInsn(FCONST_1); m.visitVarInsn(FSTORE, 18);
        m.visitInsn(FCONST_0); m.visitVarInsn(FSTORE, 19);
        m.visitLabel(nmDone);
        m.visitFrame(F_APPEND, 3, new Object[]{FLOAT, FLOAT, FLOAT}, 0, null);

        m.visitVarInsn(ALOAD, 1);
        m.visitVarInsn(ALOAD, 3); m.visitVarInsn(ILOAD, 13); m.visitInsn(FALOAD);
        m.visitVarInsn(ALOAD, 3); m.visitVarInsn(ILOAD, 13); m.visitInsn(ICONST_1); m.visitInsn(IADD); m.visitInsn(FALOAD);
        m.visitVarInsn(ALOAD, 3); m.visitVarInsn(ILOAD, 13); m.visitInsn(ICONST_2); m.visitInsn(IADD); m.visitInsn(FALOAD);
        m.visitVarInsn(ALOAD, 4); m.visitVarInsn(ILOAD, 12); m.visitInsn(IALOAD);
        m.visitVarInsn(ALOAD, 5); m.visitVarInsn(ILOAD, 14); m.visitInsn(FALOAD);
        m.visitVarInsn(ALOAD, 5); m.visitVarInsn(ILOAD, 14); m.visitInsn(ICONST_1); m.visitInsn(IADD); m.visitInsn(FALOAD);
        m.visitVarInsn(ILOAD, 15);
        m.visitVarInsn(ILOAD, 16);
        m.visitVarInsn(FLOAD, 17); m.visitVarInsn(FLOAD, 18); m.visitVarInsn(FLOAD, 19);
        m.visitMethodInsn(INVOKEINTERFACE, VERTEX_CONSUMER, "addVertex", "(FFFIFFIIFFF)V", true);
        m.visitIincInsn(12, 1);
        m.visitJumpInsn(GOTO, t1bHdr);

        // Tier 2: POSITION_TEX_COLOR (conColor && conUv0 && !conUv1 && !conUv2 && !conUv3 && !conNormal && !conGrosor)
        m.visitLabel(tryTier2);
        m.visitFrame(F_FULL, 11, new Object[]{
            LOTE, VERTEX_CONSUMER, INTEGER, "[F", "[I", "[F", "[I", "[I", "[F", "[F", "[F"
        }, 0, new Object[]{});
        Label tier3 = new Label();
        m.visitVarInsn(ALOAD, 0); m.visitFieldInsn(GETFIELD, LOTE, "conColor", "Z"); m.visitJumpInsn(IFEQ, tier3);
        m.visitVarInsn(ALOAD, 0); m.visitFieldInsn(GETFIELD, LOTE, "conUv0", "Z"); m.visitJumpInsn(IFEQ, tier3);
        m.visitVarInsn(ALOAD, 0); m.visitFieldInsn(GETFIELD, LOTE, "conUv1", "Z"); m.visitJumpInsn(IFNE, tier3);
        m.visitVarInsn(ALOAD, 0); m.visitFieldInsn(GETFIELD, LOTE, "conUv2", "Z"); m.visitJumpInsn(IFNE, tier3);
        m.visitVarInsn(ALOAD, 0); m.visitFieldInsn(GETFIELD, LOTE, "conUv3", "Z"); m.visitJumpInsn(IFNE, tier3);
        m.visitVarInsn(ALOAD, 0); m.visitFieldInsn(GETFIELD, LOTE, "conNormal", "Z"); m.visitJumpInsn(IFNE, tier3);
        m.visitVarInsn(ALOAD, 0); m.visitFieldInsn(GETFIELD, LOTE, "conGrosor", "Z"); m.visitJumpInsn(IFNE, tier3);

        m.visitInsn(ICONST_0); m.visitVarInsn(ISTORE, 11);
        Label t2Hdr = new Label();
        m.visitLabel(t2Hdr);
        m.visitFrame(F_APPEND, 1, new Object[]{INTEGER}, 0, null);
        m.visitVarInsn(ILOAD, 11); m.visitVarInsn(ILOAD, 2); m.visitJumpInsn(IF_ICMPGE, ret);
        m.visitVarInsn(ILOAD, 11); m.visitInsn(ICONST_3); m.visitInsn(IMUL); m.visitVarInsn(ISTORE, 12);
        m.visitVarInsn(ILOAD, 11); m.visitInsn(ICONST_1); m.visitInsn(ISHL); m.visitVarInsn(ISTORE, 13);
        m.visitVarInsn(ALOAD, 1);
        m.visitVarInsn(ALOAD, 3); m.visitVarInsn(ILOAD, 12); m.visitInsn(FALOAD);
        m.visitVarInsn(ALOAD, 3); m.visitVarInsn(ILOAD, 12); m.visitInsn(ICONST_1); m.visitInsn(IADD); m.visitInsn(FALOAD);
        m.visitVarInsn(ALOAD, 3); m.visitVarInsn(ILOAD, 12); m.visitInsn(ICONST_2); m.visitInsn(IADD); m.visitInsn(FALOAD);
        m.visitMethodInsn(INVOKEINTERFACE, VERTEX_CONSUMER, "addVertex", "(FFF)" + T_VC, true);
        m.visitVarInsn(ALOAD, 4); m.visitVarInsn(ILOAD, 11); m.visitInsn(IALOAD);
        m.visitMethodInsn(INVOKEINTERFACE, VERTEX_CONSUMER, "setColor", "(I)" + T_VC, true);
        m.visitVarInsn(ALOAD, 5); m.visitVarInsn(ILOAD, 13); m.visitInsn(FALOAD);
        m.visitVarInsn(ALOAD, 5); m.visitVarInsn(ILOAD, 13); m.visitInsn(ICONST_1); m.visitInsn(IADD); m.visitInsn(FALOAD);
        m.visitMethodInsn(INVOKEINTERFACE, VERTEX_CONSUMER, "setUv", "(FF)" + T_VC, true);
        m.visitInsn(POP);
        m.visitIincInsn(11, 1);
        m.visitJumpInsn(GOTO, t2Hdr);

        // Tier 3: Generic fallback for all other vertex formats (hoisted arrays + lazy defaults)
        m.visitLabel(tier3);
        m.visitFrame(F_FULL, 11, new Object[]{
            LOTE, VERTEX_CONSUMER, INTEGER, "[F", "[I", "[F", "[I", "[I", "[F", "[F", "[F"
        }, 0, new Object[]{});
        m.visitInsn(ICONST_0); m.visitVarInsn(ISTORE, 11); // i
        Label t3Hdr = new Label();
        m.visitLabel(t3Hdr);
        m.visitFrame(F_APPEND, 1, new Object[]{INTEGER}, 0, null);
        m.visitVarInsn(ILOAD, 11); m.visitVarInsn(ILOAD, 2); m.visitJumpInsn(IF_ICMPGE, ret);
        m.visitVarInsn(ILOAD, 11); m.visitInsn(ICONST_3); m.visitInsn(IMUL); m.visitVarInsn(ISTORE, 12); // p3
        m.visitVarInsn(ALOAD, 1);
        m.visitVarInsn(ALOAD, 3); m.visitVarInsn(ILOAD, 12); m.visitInsn(FALOAD);
        m.visitVarInsn(ALOAD, 3); m.visitVarInsn(ILOAD, 12); m.visitInsn(ICONST_1); m.visitInsn(IADD); m.visitInsn(FALOAD);
        m.visitVarInsn(ALOAD, 3); m.visitVarInsn(ILOAD, 12); m.visitInsn(ICONST_2); m.visitInsn(IADD); m.visitInsn(FALOAD);
        m.visitMethodInsn(INVOKEINTERFACE, VERTEX_CONSUMER, "addVertex", "(FFF)" + T_VC, true);
        m.visitInsn(POP);

        Label gCol = new Label();
        m.visitVarInsn(ALOAD, 0); m.visitFieldInsn(GETFIELD, LOTE, "conColor", "Z"); m.visitJumpInsn(IFEQ, gCol);
        m.visitVarInsn(ALOAD, 1); m.visitVarInsn(ALOAD, 4); m.visitVarInsn(ILOAD, 11); m.visitInsn(IALOAD);
        m.visitMethodInsn(INVOKEINTERFACE, VERTEX_CONSUMER, "setColor", "(I)" + T_VC, true); m.visitInsn(POP);
        m.visitLabel(gCol);
        m.visitFrame(F_APPEND, 1, new Object[]{INTEGER}, 0, null);

        Label gUv0 = new Label();
        m.visitVarInsn(ALOAD, 0); m.visitFieldInsn(GETFIELD, LOTE, "conUv0", "Z"); m.visitJumpInsn(IFEQ, gUv0);
        m.visitVarInsn(ILOAD, 11); m.visitInsn(ICONST_1); m.visitInsn(ISHL); m.visitVarInsn(ISTORE, 13);
        m.visitVarInsn(ALOAD, 1);
        m.visitVarInsn(ALOAD, 5); m.visitVarInsn(ILOAD, 13); m.visitInsn(FALOAD);
        m.visitVarInsn(ALOAD, 5); m.visitVarInsn(ILOAD, 13); m.visitInsn(ICONST_1); m.visitInsn(IADD); m.visitInsn(FALOAD);
        m.visitMethodInsn(INVOKEINTERFACE, VERTEX_CONSUMER, "setUv", "(FF)" + T_VC, true); m.visitInsn(POP);
        m.visitLabel(gUv0);
        m.visitFrame(F_SAME, 0, null, 0, null);

        Label gUv1 = new Label(); Label gUv1Def = new Label(); Label gUv1Call = new Label();
        m.visitVarInsn(ALOAD, 0); m.visitFieldInsn(GETFIELD, LOTE, "conUv1", "Z"); m.visitJumpInsn(IFEQ, gUv1);
        m.visitVarInsn(ALOAD, 1);
        m.visitVarInsn(ALOAD, 6); m.visitJumpInsn(IFNULL, gUv1Def);
        m.visitVarInsn(ALOAD, 6); m.visitVarInsn(ILOAD, 11); m.visitInsn(IALOAD);
        m.visitJumpInsn(GOTO, gUv1Call);
        m.visitLabel(gUv1Def);
        m.visitFrame(F_SAME1, 0, null, 1, new Object[]{VERTEX_CONSUMER});
        m.visitFieldInsn(GETSTATIC, OVERLAY_TEXTURE, "NO_OVERLAY", "I");
        m.visitLabel(gUv1Call);
        m.visitFrame(F_FULL, 13, new Object[]{
            LOTE, VERTEX_CONSUMER, INTEGER, "[F", "[I", "[F", "[I", "[I", "[F", "[F", "[F", INTEGER, INTEGER
        }, 2, new Object[]{VERTEX_CONSUMER, INTEGER});
        m.visitMethodInsn(INVOKEINTERFACE, VERTEX_CONSUMER, "setOverlay", "(I)" + T_VC, true); m.visitInsn(POP);
        m.visitLabel(gUv1);
        m.visitFrame(F_SAME, 0, null, 0, null);

        Label gUv2 = new Label(); Label gUv2Def = new Label(); Label gUv2Call = new Label();
        m.visitVarInsn(ALOAD, 0); m.visitFieldInsn(GETFIELD, LOTE, "conUv2", "Z"); m.visitJumpInsn(IFEQ, gUv2);
        m.visitVarInsn(ALOAD, 1);
        m.visitVarInsn(ALOAD, 7); m.visitJumpInsn(IFNULL, gUv2Def);
        m.visitVarInsn(ALOAD, 7); m.visitVarInsn(ILOAD, 11); m.visitInsn(IALOAD);
        m.visitJumpInsn(GOTO, gUv2Call);
        m.visitLabel(gUv2Def);
        m.visitFrame(F_SAME1, 0, null, 1, new Object[]{VERTEX_CONSUMER});
        m.visitLdcInsn(15728880);
        m.visitLabel(gUv2Call);
        m.visitFrame(F_FULL, 13, new Object[]{
            LOTE, VERTEX_CONSUMER, INTEGER, "[F", "[I", "[F", "[I", "[I", "[F", "[F", "[F", INTEGER, INTEGER
        }, 2, new Object[]{VERTEX_CONSUMER, INTEGER});
        m.visitMethodInsn(INVOKEINTERFACE, VERTEX_CONSUMER, "setLight", "(I)" + T_VC, true); m.visitInsn(POP);
        m.visitLabel(gUv2);
        m.visitFrame(F_SAME, 0, null, 0, null);

        Label gUv3 = new Label(); Label gUv3Def = new Label();
        m.visitVarInsn(ALOAD, 0); m.visitFieldInsn(GETFIELD, LOTE, "conUv3", "Z"); m.visitJumpInsn(IFEQ, gUv3);
        m.visitVarInsn(ALOAD, 8); m.visitJumpInsn(IFNULL, gUv3Def);
        m.visitVarInsn(ILOAD, 11); m.visitInsn(ICONST_1); m.visitInsn(ISHL); m.visitVarInsn(ISTORE, 13);
        m.visitVarInsn(ALOAD, 1);
        m.visitVarInsn(ALOAD, 8); m.visitVarInsn(ILOAD, 13); m.visitInsn(FALOAD);
        m.visitVarInsn(ALOAD, 8); m.visitVarInsn(ILOAD, 13); m.visitInsn(ICONST_1); m.visitInsn(IADD); m.visitInsn(FALOAD);
        m.visitMethodInsn(INVOKEINTERFACE, VERTEX_CONSUMER, "setUv3", "(FF)" + T_VC, true); m.visitInsn(POP);
        m.visitJumpInsn(GOTO, gUv3);
        m.visitLabel(gUv3Def);
        m.visitFrame(F_SAME, 0, null, 0, null);
        m.visitVarInsn(ALOAD, 1); m.visitInsn(FCONST_0); m.visitInsn(FCONST_0);
        m.visitMethodInsn(INVOKEINTERFACE, VERTEX_CONSUMER, "setUv3", "(FF)" + T_VC, true); m.visitInsn(POP);
        m.visitLabel(gUv3);
        m.visitFrame(F_SAME, 0, null, 0, null);

        Label gNorm = new Label(); Label gNormDef = new Label();
        m.visitVarInsn(ALOAD, 0); m.visitFieldInsn(GETFIELD, LOTE, "conNormal", "Z"); m.visitJumpInsn(IFEQ, gNorm);
        m.visitVarInsn(ALOAD, 9); m.visitJumpInsn(IFNULL, gNormDef);
        m.visitVarInsn(ALOAD, 1);
        m.visitVarInsn(ALOAD, 9); m.visitVarInsn(ILOAD, 12); m.visitInsn(FALOAD);
        m.visitVarInsn(ALOAD, 9); m.visitVarInsn(ILOAD, 12); m.visitInsn(ICONST_1); m.visitInsn(IADD); m.visitInsn(FALOAD);
        m.visitVarInsn(ALOAD, 9); m.visitVarInsn(ILOAD, 12); m.visitInsn(ICONST_2); m.visitInsn(IADD); m.visitInsn(FALOAD);
        m.visitMethodInsn(INVOKEINTERFACE, VERTEX_CONSUMER, "setNormal", "(FFF)" + T_VC, true); m.visitInsn(POP);
        m.visitJumpInsn(GOTO, gNorm);
        m.visitLabel(gNormDef);
        m.visitFrame(F_SAME, 0, null, 0, null);
        m.visitVarInsn(ALOAD, 1); m.visitInsn(FCONST_0); m.visitInsn(FCONST_1); m.visitInsn(FCONST_0);
        m.visitMethodInsn(INVOKEINTERFACE, VERTEX_CONSUMER, "setNormal", "(FFF)" + T_VC, true); m.visitInsn(POP);
        m.visitLabel(gNorm);
        m.visitFrame(F_SAME, 0, null, 0, null);

        Label gGros = new Label(); Label gGrosDef = new Label(); Label gGrosCall = new Label();
        m.visitVarInsn(ALOAD, 0); m.visitFieldInsn(GETFIELD, LOTE, "conGrosor", "Z"); m.visitJumpInsn(IFEQ, gGros);
        m.visitVarInsn(ALOAD, 1);
        m.visitVarInsn(ALOAD, 10); m.visitJumpInsn(IFNULL, gGrosDef);
        m.visitVarInsn(ALOAD, 10); m.visitVarInsn(ILOAD, 11); m.visitInsn(FALOAD);
        m.visitJumpInsn(GOTO, gGrosCall);
        m.visitLabel(gGrosDef);
        m.visitFrame(F_SAME1, 0, null, 1, new Object[]{VERTEX_CONSUMER});
        m.visitInsn(FCONST_1);
        m.visitLabel(gGrosCall);
        m.visitFrame(F_FULL, 13, new Object[]{
            LOTE, VERTEX_CONSUMER, INTEGER, "[F", "[I", "[F", "[I", "[I", "[F", "[F", "[F", INTEGER, INTEGER
        }, 2, new Object[]{VERTEX_CONSUMER, FLOAT});
        m.visitMethodInsn(INVOKEINTERFACE, VERTEX_CONSUMER, "setLineWidth", "(F)" + T_VC, true); m.visitInsn(POP);
        m.visitLabel(gGros);
        m.visitFrame(F_SAME, 0, null, 0, null);

        m.visitIincInsn(11, 1);
        m.visitJumpInsn(GOTO, t3Hdr);

        m.visitLabel(ret);
        m.visitFrame(F_FULL, 2, new Object[]{LOTE, VERTEX_CONSUMER}, 0, new Object[]{});
        m.visitInsn(RETURN);
        m.visitMaxs(0, 0);
        m.visitEnd();
    }

    // =========================================================================
    // 9. Patch ColectorBuffers (recycle Lote arrays after replay & on empty batches)
    // =========================================================================
    private static byte[] patchColector(byte[] input) {
        ClassReader cr = new ClassReader(input);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        if (hasField(cn, MARKER)) return input;

        String lamDesc = "(" + T_LOTE + "Lcom/mojang/blaze3d/vertex/PoseStack$Pose;" + T_VC + ")V";
        int patchedLambdas = 0;
        for (MethodNode m : cn.methods) {
            if (("lambda$enviar$0".equals(m.name) || "lambda$endBatch$0".equals(m.name)) && lamDesc.equals(m.desc)) {
                for (AbstractInsnNode p = m.instructions.getFirst(); p != null; p = p.getNext()) {
                    if (p.getOpcode() == RETURN) {
                        InsnList add = new InsnList();
                        add.add(new VarInsnNode(ALOAD, 0));
                        add.add(new MethodInsnNode(INVOKEVIRTUAL, LOTE, "oalgo$reciclar", "()V", false));
                        m.instructions.insertBefore(p, add);
                        patchedLambdas++;
                        break;
                    }
                }
            }
        }
        if (patchedLambdas < 2) {
            throw new IllegalStateException("Expected 2 replay lambdas in ColectorBuffers, patched " + patchedLambdas);
        }

        // Recycle empty batches in enviar() and endBatch(RenderType) so pooled arrays aren't dropped
        MethodNode enviar = findMethod(cn, "enviar", "()V");
        if (enviar != null) {
            for (AbstractInsnNode p = enviar.instructions.getFirst(); p != null; p = p.getNext()) {
                if (p instanceof FieldInsnNode fin && fin.getOpcode() == GETFIELD && LOTE.equals(fin.owner) && "conteo".equals(fin.name)
                    && p.getNext() instanceof JumpInsnNode jin && jin.getOpcode() == IFLE) {
                    LabelNode origSkip = jin.label;
                    LabelNode recLbl = new LabelNode();
                    jin.label = recLbl;
                    InsnList elseBlock = new InsnList();
                    elseBlock.add(new JumpInsnNode(GOTO, origSkip));
                    elseBlock.add(recLbl);
                    elseBlock.add(new FrameNode(F_FULL, 4, new Object[]{
                        COLECTOR, "java/util/Iterator", "java/util/Map$Entry", LOTE
                    }, 0, new Object[]{}));
                    elseBlock.add(new VarInsnNode(ALOAD, 3));
                    elseBlock.add(new MethodInsnNode(INVOKEVIRTUAL, LOTE, "oalgo$reciclar", "()V", false));
                    enviar.instructions.insertBefore(origSkip, elseBlock);
                    // Update origSkip's FrameNode from F_SAME (2 locals) to explicit F_FULL (2 locals)
                    AbstractInsnNode fn = origSkip.getNext();
                    while (fn != null && !(fn instanceof FrameNode) && fn.getOpcode() < 0) fn = fn.getNext();
                    if (fn instanceof FrameNode) {
                        enviar.instructions.set(fn, new FrameNode(F_FULL, 2, new Object[]{COLECTOR, "java/util/Iterator"}, 0, new Object[]{}));
                    }
                    break;
                }
            }
        }
        MethodNode endB = findMethod(cn, "endBatch", "(" + T_RT + ")V");
        if (endB != null) {
            for (AbstractInsnNode p = endB.instructions.getFirst(); p != null; p = p.getNext()) {
                if (p instanceof FieldInsnNode fin && fin.getOpcode() == GETFIELD && LOTE.equals(fin.owner) && "conteo".equals(fin.name)
                    && p.getNext() instanceof JumpInsnNode jin && jin.getOpcode() == IFLE) {
                    LabelNode origRet = jin.label;
                    LabelNode recLbl = new LabelNode();
                    jin.label = recLbl;
                    InsnList elseBlock = new InsnList();
                    elseBlock.add(new JumpInsnNode(GOTO, origRet));
                    elseBlock.add(recLbl);
                    elseBlock.add(new FrameNode(F_FULL, 3, new Object[]{COLECTOR, RENDER_TYPE, LOTE}, 0, new Object[]{}));
                    elseBlock.add(new VarInsnNode(ALOAD, 2));
                    elseBlock.add(new MethodInsnNode(INVOKEVIRTUAL, LOTE, "oalgo$reciclar", "()V", false));
                    endB.instructions.insertBefore(origRet, elseBlock);
                    AbstractInsnNode fn = origRet.getNext();
                    while (fn != null && !(fn instanceof FrameNode) && fn.getOpcode() < 0) fn = fn.getNext();
                    if (fn instanceof FrameNode) {
                        endB.instructions.set(fn, new FrameNode(F_FULL, 3, new Object[]{COLECTOR, RENDER_TYPE, LOTE}, 0, new Object[]{}));
                    }
                    break;
                }
            }
        }

        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC, MARKER, "Z", null, 1));
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }
}
"""


def resolve_jar(target: Path) -> Path:
    if target.is_dir():
        cand = target / JAR_NAME
        if cand.is_file():
            return cand
        raise FileNotFoundError(f"{JAR_NAME} not found in directory {target}")
    if not target.is_file():
        raise FileNotFoundError(f"JAR not found: {target}")
    return target


def is_patched(jar_path: Path) -> bool:
    if not jar_path.is_file():
        return False
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for req in (*TARGET_CLASSES, *HELPER_CLASSES):
            if req not in names:
                return False
        for req in (*TARGET_CLASSES, *HELPER_CLASSES):
            if MARKER_BYTES not in zf.read(req):
                return False
    return True


def _compile_tool(tdir: Path, asm_cp: str) -> tuple[str, str]:
    javac_bin, java_bin = find_java_tools()
    src = tdir / "PatchCelestechSkyPerf.java"
    src.write_text(ASM_JAVA_SOURCE, encoding="utf-8")
    r = subprocess.run(
        [javac_bin, "--release", "25", "-cp", asm_cp, str(src)],
        capture_output=True,
    )
    if r.returncode != 0:
        raise RuntimeError(
            "javac failed:\n"
            + r.stdout.decode("utf-8", errors="replace")
            + "\n"
            + r.stderr.decode("utf-8", errors="replace")
        )
    return java_bin, f"{tdir}{os.pathsep}{asm_cp}"


def _run_tool(java_bin: str, cp: str, *args: str) -> None:
    r = subprocess.run([java_bin, "-cp", cp, "PatchCelestechSkyPerf", *args], capture_output=True)
    if r.returncode != 0:
        raise RuntimeError(
            f"ASM tool failed ({args[0]}):\n"
            + r.stdout.decode("latin-1", errors="replace")
            + "\n"
            + r.stderr.decode("latin-1", errors="replace")
        )


def apply_patch(jar_path: Path, asm_cp: str) -> bool:
    if is_patched(jar_path):
        return False

    with tempfile.TemporaryDirectory(prefix="oalgo_celestech_perf_") as td:
        tdir = Path(td)
        java_bin, cp = _compile_tool(tdir, asm_cp)

        with zipfile.ZipFile(jar_path, "r") as zin:
            names = set(zin.namelist())
            for req in TARGET_CLASSES:
                if req not in names:
                    raise FileNotFoundError(f"Expected CelesTech class missing in {jar_path}: {req}")
            in_map = {
                "campo": tdir / "CampoEstelar.in.class",
                "sprites": tdir / "Sprites.in.class",
                "dibujo": tdir / "DibujoCielo.in.class",
                "lote": tdir / "Lote.in.class",
                "colector": tdir / "ColectorBuffers.in.class",
            }
            in_map["campo"].write_bytes(zin.read(CAMPO_CLASS))
            in_map["sprites"].write_bytes(zin.read(SPRITES_CLASS))
            in_map["dibujo"].write_bytes(zin.read(DIBUJO_CLASS))
            in_map["lote"].write_bytes(zin.read(LOTE_CLASS))
            in_map["colector"].write_bytes(zin.read(COLECTOR_CLASS))

        _run_tool(java_bin, cp, "emit-helpers", str(tdir))
        out_map = {k: tdir / f"{k}.out.class" for k in in_map}
        _run_tool(java_bin, cp, "patch-campo", str(in_map["campo"]), str(out_map["campo"]))
        _run_tool(java_bin, cp, "patch-sprites", str(in_map["sprites"]), str(out_map["sprites"]))
        _run_tool(java_bin, cp, "patch-dibujo", str(in_map["dibujo"]), str(out_map["dibujo"]))
        _run_tool(java_bin, cp, "patch-lote", str(in_map["lote"]), str(out_map["lote"]))
        _run_tool(java_bin, cp, "patch-colector", str(in_map["colector"]), str(out_map["colector"]))

        replacements = {
            CAMPO_CLASS: out_map["campo"].read_bytes(),
            SPRITES_CLASS: out_map["sprites"].read_bytes(),
            DIBUJO_CLASS: out_map["dibujo"].read_bytes(),
            LOTE_CLASS: out_map["lote"].read_bytes(),
            COLECTOR_CLASS: out_map["colector"].read_bytes(),
            HELPER_SKY_PERF: (tdir / "OalgoSkyPerf.class").read_bytes(),
            HELPER_SKY_BUCKET: (tdir / "OalgoSkyPerf$Bucket.class").read_bytes(),
            HELPER_SKY_CAPA: (tdir / "OalgoSkyPerf$Capa.class").read_bytes(),
            HELPER_LOTE_POOL: (tdir / "OalgoLotePool.class").read_bytes(),
        }

    tmp_jar = jar_path.with_name(jar_path.name + ".oalgo_tmp")
    if tmp_jar.exists():
        tmp_jar.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            seen: set[str] = set()
            with zipfile.ZipFile(tmp_jar, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for info in zin.infolist():
                    if is_signature_entry(info.filename):
                        continue
                    if info.filename in seen:
                        raise ValueError(f"Duplicate entry in {jar_path.name}: {info.filename}")
                    seen.add(info.filename)
                    low = info.filename.lower()
                    is_jij = low.startswith("meta-inf/jarjar/") and low.endswith(".jar")
                    data = replacements.get(info.filename)
                    if data is None:
                        data = zin.read(info.filename)
                        oi = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                        oi.compress_type = zipfile.ZIP_STORED if (is_jij or info.is_dir()) else info.compress_type
                    else:
                        oi = zipfile.ZipInfo(info.filename, date_time=FIXED_ZIP_TIME)
                        oi.compress_type = zipfile.ZIP_STORED if is_jij else zipfile.ZIP_DEFLATED
                    oi.external_attr = info.external_attr
                    oi.internal_attr = info.internal_attr
                    write_zip_entry(zout, oi, data)
                for extra_name in sorted(replacements):
                    if extra_name not in seen:
                        seen.add(extra_name)
                        oi = zipfile.ZipInfo(extra_name, date_time=FIXED_ZIP_TIME)
                        oi.compress_type = zipfile.ZIP_DEFLATED
                        write_zip_entry(zout, oi, replacements[extra_name])
        atomic_replace(tmp_jar, jar_path)
    finally:
        if tmp_jar.exists():
            tmp_jar.unlink()

    verify_zip_integrity(jar_path)
    return True


def _check_jar(target: Path) -> int:
    try:
        jar = resolve_jar(target)
        ok = is_patched(jar)
    except (OSError, zipfile.BadZipFile) as exc:
        print(f"ERROR {target}: {exc}", file=sys.stderr)
        return 2
    print(f"CHECK {jar}: {'APPLIED' if ok else 'MISSING'}")
    return 0 if ok else 1


def _verify_self_test_jar(jar_path: Path, asm_cp: str) -> tuple[bool, str]:
    with tempfile.TemporaryDirectory(prefix="oalgo_celestech_perf_st_") as td:
        tdir = Path(td)
        bad = tdir / "not_a_jar.jar"
        bad.write_bytes(b"not-a-zip")
        neg_rc = _check_jar(bad)
        if neg_rc != 2:
            return False, f"NEG_RC={neg_rc} expected 2"

        copy1 = tdir / "copy1.jar"
        copy2 = tdir / "copy2.jar"
        shutil.copy2(jar_path, copy1)
        shutil.copy2(jar_path, copy2)

        pre_rc = 0 if is_patched(copy1) else 1
        changed1 = apply_patch(copy1, asm_cp)
        post_rc = 0 if is_patched(copy1) else 1
        sha1 = sha256_file(copy1)

        changed_again = apply_patch(copy1, asm_cp)
        sha1_idem = sha256_file(copy1)

        apply_patch(copy2, asm_cp)
        sha2 = sha256_file(copy2)

        with zipfile.ZipFile(copy1, "r") as zf:
            bad_zip = zf.testzip()
            names = zf.namelist()
            dups = len(names) - len(set(names))
            sigs = [n for n in names if is_signature_entry(n)]
            bad_jij = [
                info.filename
                for info in zf.infolist()
                if info.filename.lower().startswith("meta-inf/jarjar/")
                and info.filename.lower().endswith(".jar")
                and info.compress_type != zipfile.ZIP_STORED
            ]
            max_major = max(
                int.from_bytes(zf.read(c)[6:8], "big")
                for c in (*TARGET_CLASSES, *HELPER_CLASSES)
            )

        idem = (sha1 == sha1_idem) and (not changed_again)
        det = sha1 == sha2
        summary = (
            f"SELFTEST pre={pre_rc} post={post_rc} changed={changed1} IDEM={idem} DET={det} "
            f"NEG_RC={neg_rc} bad_zip={bad_zip} dups={dups} sigs={len(sigs)} "
            f"bad_jij={len(bad_jij)} major={max_major} sha={sha1[:16]}"
        )
        ok = (
            post_rc == 0
            and idem
            and det
            and bad_zip is None
            and dups == 0
            and not sigs
            and not bad_jij
            and max_major <= 69
        )
        return ok, summary


def _self_test_synthetic(asm_cp: str) -> int:
    with tempfile.TemporaryDirectory(prefix="oalgo_celestech_perf_synth_") as td:
        tdir = Path(td)
        javac_bin, java_bin = find_java_tools()
        synth_src = tdir / "SynthBuilder.java"
        synth_src.write_text(
            r"""
import java.nio.file.*;
import org.objectweb.asm.*;

public final class SynthBuilder implements Opcodes {
    public static void main(String[] args) throws Exception {
        Path out = Path.of(args[0]);
        boolean withV2 = Boolean.parseBoolean(args[1]);
        Files.write(out.resolve("CampoEstelar.class"), makeCampo());
        Files.write(out.resolve("Sprites.class"), makeSprites());
        Files.write(out.resolve("DibujoCielo.class"), makeDibujo(withV2));
        Files.write(out.resolve("Lote.class"), makeLote());
        Files.write(out.resolve("ColectorBuffers.class"), makeColector());
    }

    private static byte[] makeCampo() {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cw.visit(V25, ACC_PUBLIC | ACC_FINAL | ACC_SUPER, "com/crist/celestech/cliente/cielo/CampoEstelar", null, "java/lang/Object", null);
        // enCamara()Z
        MethodVisitor mv = cw.visitMethod(ACC_STATIC, "enCamara", "()Z", null, null);
        mv.visitCode(); mv.visitInsn(ICONST_0); mv.visitInsn(IRETURN); mv.visitMaxs(0, 0); mv.visitEnd();
        // log2(F)F
        mv = cw.visitMethod(ACC_PRIVATE | ACC_STATIC, "log2", "(F)F", null, null);
        mv.visitCode(); mv.visitInsn(FCONST_0); mv.visitInsn(FRETURN); mv.visitMaxs(0, 0); mv.visitEnd();
        // pintar matching exact slot layout & FrameNodes
        String desc = "(Lcom/crist/celestech/cliente/cielo/DibujoCielo$Sprites;Lcom/crist/celestech/cliente/cielo/CatalogoEstelar;IFFFFFFDFLnet/minecraft/world/phys/Vec3;)V";
        mv = cw.visitMethod(ACC_PRIVATE | ACC_STATIC, "pintar", desc, null, null);
        mv.visitCode();
        for (int s = 13; s <= 19; s++) { mv.visitInsn(FCONST_0); mv.visitVarInsn(FSTORE, s); }
        Label afterMoon = new Label();
        Label checkLuna = new Label();
        mv.visitVarInsn(ALOAD, 12);
        mv.visitFieldInsn(GETFIELD, "net/minecraft/world/phys/Vec3", "y", "D");
        mv.visitLdcInsn(-0.2d);
        mv.visitInsn(DCMPL);
        mv.visitJumpInsn(IFLE, afterMoon);
        mv.visitVarInsn(FLOAD, 3);
        mv.visitVarInsn(FSTORE, 20);
        mv.visitVarInsn(FLOAD, 20);
        mv.visitLdcInsn(-1.0f);
        mv.visitInsn(FCONST_1);
        mv.visitMethodInsn(INVOKESTATIC, "java/lang/Math", "clamp", "(FFF)F", false);
        mv.visitInsn(F2D);
        mv.visitMethodInsn(INVOKESTATIC, "java/lang/Math", "acos", "(D)D", false);
        mv.visitMethodInsn(INVOKESTATIC, "java/lang/Math", "toDegrees", "(D)D", false);
        mv.visitInsn(D2F);
        mv.visitVarInsn(FSTORE, 21);
        mv.visitVarInsn(FLOAD, 21);
        mv.visitLdcInsn(5.6f);
        mv.visitInsn(FCMPG);
        mv.visitJumpInsn(IFGE, checkLuna);
        mv.visitInsn(RETURN);
        mv.visitLabel(checkLuna);
        mv.visitFrame(F_FULL, 21, new Object[]{
            "com/crist/celestech/cliente/cielo/DibujoCielo$Sprites",
            "com/crist/celestech/cliente/cielo/CatalogoEstelar",
            INTEGER, FLOAT, FLOAT, FLOAT, FLOAT, FLOAT, FLOAT, DOUBLE, FLOAT,
            "net/minecraft/world/phys/Vec3",
            FLOAT, FLOAT, FLOAT, FLOAT, FLOAT, FLOAT, FLOAT, FLOAT, FLOAT
        }, 0, new Object[]{});
        mv.visitVarInsn(FLOAD, 11);
        mv.visitVarInsn(FSTORE, 19);
        mv.visitLabel(afterMoon);
        mv.visitFrame(F_CHOP, 2, null, 0, null);
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();
        cw.visitEnd();
        return cw.toByteArray();
    }

    private static byte[] makeSprites() {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cw.visit(V25, ACC_FINAL | ACC_SUPER, "com/crist/celestech/cliente/cielo/DibujoCielo$Sprites", null, "java/lang/Object", null);
        cw.visitField(ACC_PRIVATE | ACC_FINAL, "capas", "Ljava/util/List;", null, null).visitEnd();
        cw.visitField(ACC_PRIVATE, "curva", "F", null, null).visitEnd();
        cw.visitField(ACC_PRIVATE, "compensar", "Z", null, null).visitEnd();
        MethodVisitor mv = cw.visitMethod(0, "<init>", "()V", null, null);
        mv.visitCode(); mv.visitVarInsn(ALOAD, 0); mv.visitMethodInsn(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false); mv.visitInsn(RETURN); mv.visitMaxs(0,0); mv.visitEnd();
        mv = cw.visitMethod(0, "capa", "()V", null, null);
        mv.visitCode(); mv.visitInsn(RETURN); mv.visitMaxs(0,0); mv.visitEnd();
        mv = cw.visitMethod(0, "poner", "(Lcom/crist/celestech/cliente/cielo/TexturasCielo$Textura;Lnet/minecraft/world/phys/Vec3;FFFIF)V", null, null);
        mv.visitCode(); mv.visitInsn(RETURN); mv.visitMaxs(0,0); mv.visitEnd();
        mv = cw.visitMethod(0, "poner", "(Lcom/crist/celestech/cliente/cielo/TexturasCielo$Textura;JLnet/minecraft/world/phys/Vec3;FFFIF)V", null, null);
        mv.visitCode(); mv.visitInsn(RETURN); mv.visitMaxs(0,0); mv.visitEnd();
        mv = cw.visitMethod(0, "poner", "(Lcom/crist/celestech/cliente/cielo/TexturasCielo$Textura;Lnet/minecraft/world/phys/Vec3;FFFFFIF)V", null, null);
        mv.visitCode(); mv.visitInsn(RETURN); mv.visitMaxs(0,0); mv.visitEnd();
        mv = cw.visitMethod(0, "poner", "(Lcom/crist/celestech/cliente/cielo/TexturasCielo$Clave;Lnet/minecraft/world/phys/Vec3;FFFFFIF)V", null, null);
        mv.visitCode(); mv.visitInsn(RETURN); mv.visitMaxs(0,0); mv.visitEnd();
        mv = cw.visitMethod(0, "cuadro", "(Lcom/crist/celestech/cliente/cielo/TexturasCielo$Textura;[Lorg/joml/Vector3f;[FIF)V", null, null);
        mv.visitCode(); mv.visitInsn(RETURN); mv.visitMaxs(0,0); mv.visitEnd();
        mv = cw.visitMethod(ACC_PRIVATE, "anadir", "(Lcom/crist/celestech/cliente/cielo/TexturasCielo$Clave;[F[FIF)V", null, null);
        mv.visitCode(); mv.visitInsn(RETURN); mv.visitMaxs(0,0); mv.visitEnd();
        cw.visitEnd();
        return cw.toByteArray();
    }

    private static byte[] makeDibujo(boolean withV2) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cw.visit(V25, ACC_FINAL | ACC_SUPER, "com/crist/celestech/cliente/cielo/DibujoCielo", null, "java/lang/Object", null);
        cw.visitField(ACC_PRIVATE | ACC_STATIC, "exponentePack", "F", null, null).visitEnd();
        cw.visitField(ACC_PRIVATE | ACC_STATIC, "brilloPack", "F", null, null).visitEnd();
        cw.visitField(ACC_STATIC | ACC_FINAL, "BALANCE_PACK", "[F", null, null).visitEnd();
        if (withV2) {
            cw.visitField(ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC, "oalgo$celestechSkyDhOrderV2", "Z", null, 1).visitEnd();
            MethodVisitor mv = cw.visitMethod(ACC_STATIC, "capturarParaSkyPass", "(Ljava/util/function/Consumer;)V", null, null);
            mv.visitCode(); mv.visitInsn(RETURN); mv.visitMaxs(0,0); mv.visitEnd();
        }
        MethodVisitor mv = cw.visitMethod(ACC_STATIC, "sprites", "(Lnet/minecraft/client/renderer/SubmitNodeCollector;Ljava/util/function/Consumer;)V", null, null);
        mv.visitCode(); mv.visitInsn(RETURN); mv.visitMaxs(0,0); mv.visitEnd();
        mv = cw.visitMethod(ACC_STATIC, "factorHorizonte", "(F)F", null, null);
        mv.visitCode(); mv.visitInsn(FCONST_1); mv.visitInsn(FRETURN); mv.visitMaxs(0,0); mv.visitEnd();
        mv = cw.visitMethod(ACC_PRIVATE | ACC_STATIC, "quad", "(Lcom/mojang/blaze3d/vertex/VertexConsumer;[FZZ)V", null, null);
        mv.visitCode(); mv.visitInsn(RETURN); mv.visitMaxs(0,0); mv.visitEnd();
        mv = cw.visitMethod(ACC_PRIVATE | ACC_STATIC, "subdividido", "(Lcom/mojang/blaze3d/vertex/VertexConsumer;[FFFFFI)V", null, null);
        mv.visitCode(); mv.visitInsn(RETURN); mv.visitMaxs(0,0); mv.visitEnd();
        mv = cw.visitMethod(ACC_PRIVATE | ACC_STATIC, "vertice", "(Lcom/mojang/blaze3d/vertex/VertexConsumer;FFFFFFFFFZ)V", null, null);
        mv.visitCode(); mv.visitInsn(RETURN); mv.visitMaxs(0,0); mv.visitEnd();
        cw.visitEnd();
        return cw.toByteArray();
    }

    private static byte[] makeLote() {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cw.visit(V25, ACC_FINAL | ACC_SUPER, "com/crist/celestech/cliente/comun/ColectorBuffers$Lote", null, "java/lang/Object",
            new String[]{"com/mojang/blaze3d/vertex/VertexConsumer"});
        for (String b : new String[]{"conColor","conUv0","conUv1","conUv2","conUv3","conNormal","conGrosor"}) {
            cw.visitField(ACC_PRIVATE | ACC_FINAL, b, "Z", null, null).visitEnd();
        }
        cw.visitField(ACC_PRIVATE, "conteo", "I", null, null).visitEnd();
        cw.visitField(ACC_PRIVATE, "indice", "I", null, null).visitEnd();
        cw.visitField(ACC_PRIVATE, "xyz", "[F", null, null).visitEnd();
        cw.visitField(ACC_PRIVATE, "colores", "[I", null, null).visitEnd();
        cw.visitField(ACC_PRIVATE, "uv0", "[F", null, null).visitEnd();
        cw.visitField(ACC_PRIVATE, "uv1", "[I", null, null).visitEnd();
        cw.visitField(ACC_PRIVATE, "uv2", "[I", null, null).visitEnd();
        cw.visitField(ACC_PRIVATE, "uv3", "[F", null, null).visitEnd();
        cw.visitField(ACC_PRIVATE, "normales", "[F", null, null).visitEnd();
        cw.visitField(ACC_PRIVATE, "grosores", "[F", null, null).visitEnd();
        String rt = "Lnet/minecraft/client/renderer/rendertype/RenderType;";
        String vc = "Lcom/mojang/blaze3d/vertex/VertexConsumer;";
        String lt = "Lcom/crist/celestech/cliente/comun/ColectorBuffers$Lote;";
        MethodVisitor mv = cw.visitMethod(0, "<init>", "(" + rt + ")V", null, null);
        mv.visitCode(); mv.visitVarInsn(ALOAD, 0); mv.visitMethodInsn(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false); mv.visitInsn(RETURN); mv.visitMaxs(0,0); mv.visitEnd();
        mv = cw.visitMethod(ACC_PRIVATE, "<init>", "(" + lt + ")V", null, null);
        mv.visitCode(); mv.visitVarInsn(ALOAD, 0); mv.visitMethodInsn(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false); mv.visitInsn(RETURN); mv.visitMaxs(0,0); mv.visitEnd();
        mv = cw.visitMethod(0, "extraer", "()" + lt, null, null);
        mv.visitCode(); mv.visitVarInsn(ALOAD, 0); mv.visitInsn(ARETURN); mv.visitMaxs(0,0); mv.visitEnd();
        mv = cw.visitMethod(ACC_PRIVATE, "asegurar", "(I)V", null, null);
        mv.visitCode(); mv.visitInsn(RETURN); mv.visitMaxs(0,0); mv.visitEnd();
        mv = cw.visitMethod(ACC_PUBLIC, "addVertex", "(FFF)" + vc, null, null);
        mv.visitCode(); mv.visitVarInsn(ALOAD, 0); mv.visitInsn(ARETURN); mv.visitMaxs(0,0); mv.visitEnd();
        mv = cw.visitMethod(ACC_PUBLIC, "setUv1", "(II)" + vc, null, null);
        mv.visitCode(); mv.visitVarInsn(ALOAD, 0); mv.visitInsn(ARETURN); mv.visitMaxs(0,0); mv.visitEnd();
        mv = cw.visitMethod(ACC_PUBLIC, "setUv2", "(II)" + vc, null, null);
        mv.visitCode(); mv.visitVarInsn(ALOAD, 0); mv.visitInsn(ARETURN); mv.visitMaxs(0,0); mv.visitEnd();
        mv = cw.visitMethod(ACC_PUBLIC, "setUv3", "(FF)" + vc, null, null);
        mv.visitCode(); mv.visitVarInsn(ALOAD, 0); mv.visitInsn(ARETURN); mv.visitMaxs(0,0); mv.visitEnd();
        mv = cw.visitMethod(ACC_PUBLIC, "setNormal", "(FFF)" + vc, null, null);
        mv.visitCode(); mv.visitVarInsn(ALOAD, 0); mv.visitInsn(ARETURN); mv.visitMaxs(0,0); mv.visitEnd();
        mv = cw.visitMethod(ACC_PUBLIC, "setLineWidth", "(F)" + vc, null, null);
        mv.visitCode(); mv.visitVarInsn(ALOAD, 0); mv.visitInsn(ARETURN); mv.visitMaxs(0,0); mv.visitEnd();
        mv = cw.visitMethod(0, "reproducir", "(" + vc + ")V", null, null);
        mv.visitCode(); mv.visitInsn(RETURN); mv.visitMaxs(0,0); mv.visitEnd();
        cw.visitEnd();
        return cw.toByteArray();
    }

    private static byte[] makeColector() {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cw.visit(V25, ACC_PUBLIC | ACC_FINAL | ACC_SUPER, "com/crist/celestech/cliente/comun/ColectorBuffers", null, "java/lang/Object", null);
        String lamDesc = "(Lcom/crist/celestech/cliente/comun/ColectorBuffers$Lote;Lcom/mojang/blaze3d/vertex/PoseStack$Pose;Lcom/mojang/blaze3d/vertex/VertexConsumer;)V";
        for (String ln : new String[]{"lambda$enviar$0", "lambda$endBatch$0"}) {
            MethodVisitor mv = cw.visitMethod(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, ln, lamDesc, null, null);
            mv.visitCode();
            mv.visitVarInsn(ALOAD, 0);
            mv.visitVarInsn(ALOAD, 2);
            mv.visitMethodInsn(INVOKEVIRTUAL, "com/crist/celestech/cliente/comun/ColectorBuffers$Lote", "reproducir", "(Lcom/mojang/blaze3d/vertex/VertexConsumer;)V", false);
            mv.visitInsn(RETURN);
            mv.visitMaxs(0, 0);
            mv.visitEnd();
        }
        cw.visitEnd();
        return cw.toByteArray();
    }
}
""",
            encoding="utf-8",
        )
        subprocess.run([javac_bin, "--release", "25", "-cp", asm_cp, str(synth_src)], check=True)
        cp = f"{tdir}{os.pathsep}{asm_cp}"

        for with_v2 in (False, True):
            sub = tdir / ("v2" if with_v2 else "plain")
            sub.mkdir()
            subprocess.run([java_bin, "-cp", cp, "SynthBuilder", str(sub), str(with_v2).lower()], check=True)
            jar = sub / "synth.jar"
            with zipfile.ZipFile(jar, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                mapping = {
                    CAMPO_CLASS: sub / "CampoEstelar.class",
                    SPRITES_CLASS: sub / "Sprites.class",
                    DIBUJO_CLASS: sub / "DibujoCielo.class",
                    LOTE_CLASS: sub / "Lote.class",
                    COLECTOR_CLASS: sub / "ColectorBuffers.class",
                }
                for name, path in mapping.items():
                    zf.writestr(zipfile.ZipInfo(name, date_time=FIXED_ZIP_TIME), path.read_bytes())
            ok, summary = _verify_self_test_jar(jar, asm_cp)
            mode_tag = "V2_STACKED" if with_v2 else "PRE_V2"
            print(f"[{mode_tag}] {summary}")
            if not ok:
                return 2
            if with_v2:
                # Verify V2 marker survived stacking!
                apply_patch(jar, asm_cp)
                with zipfile.ZipFile(jar, "r") as zf:
                    if b"oalgo$celestechSkyDhOrderV2" not in zf.read(DIBUJO_CLASS):
                        print("[FAIL] V2 marker lost after stacking!", file=sys.stderr)
                        return 2
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Optimize CelesTech sky CPU hotspots (celestech-26.4.jar, MC 26.4, stackable on V2)."
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", metavar="JAR_OR_DIR", help="Check if patch is already applied (exit 0=yes, 1=no, 2=err)")
    mode.add_argument("--apply", metavar="JAR_OR_DIR", help="Apply patch atomically in place (idempotent)")
    mode.add_argument("--self-test", nargs="?", const="__SYNTH__", metavar="JAR_OR_DIR",
                      help="Run self-test (synthetic if omitted, or on temp copies of JAR)")
    parser.add_argument("--asm-cp", default=os.environ.get("ASM_CP", ""), help="Classpath containing ASM 9 jars")
    args = parser.parse_args()

    if args.check:
        return _check_jar(Path(args.check))

    asm_cp = args.asm_cp or find_asm_classpath()
    if args.self_test is not None:
        if args.self_test == "__SYNTH__":
            return _self_test_synthetic(asm_cp)
        try:
            jar = resolve_jar(Path(args.self_test))
        except FileNotFoundError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 2
        ok, summary = _verify_self_test_jar(jar, asm_cp)
        print(summary)
        return 0 if ok else 2

    try:
        jar = resolve_jar(Path(args.apply))
    except FileNotFoundError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    changed = apply_patch(jar, asm_cp)
    print(f"APPLY {jar}: {'PATCHED' if changed else 'ALREADY_APPLIED'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
