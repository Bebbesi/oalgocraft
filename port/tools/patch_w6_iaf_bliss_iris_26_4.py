#!/usr/bin/env python3
"""Wave 6 (MC 26.4 / NeoForge 26.4.0.32-beta) IceAndFire Sodium VertexBufferWriter patcher.

Deterministic, idempotent --apply / --check script covering ONLY:
  mods/IceAndFire-Suite-26.4.jar

Root cause:
  com.github.alexthe666.iceandfire.client.render.IafBufferSource$Recorder implements
  com.mojang.blaze3d.vertex.VertexConsumer but does not implement Sodium's public API
  net.caffeinemc.mods.sodium.api.vertex.buffer.VertexBufferWriter. Whenever Sodium's
  CubeMixin or other fast encoders render into IafBufferSource, VertexConsumerUtils.convertOrLog
  returns null, logs:
    Class com.github.alexthe666.iceandfire.client.render.IafBufferSource$Recorder does not
    support optimized vertex writing code paths, which may cause reduced rendering performance
  and falls back to per-vertex VertexConsumer calls.

Fix (1 class: com/github/alexthe666/iceandfire/client/render/IafBufferSource$Recorder.class):
  - Add net/caffeinemc/mods/sodium/api/vertex/buffer/VertexBufferWriter to interfaces.
  - Add public boolean sodium$canUseIntrinsics() returning true.
  - Add private static int oalgo$offset(VertexFormat, String) helper (thread-safe lookup
    on immutable VertexFormat, zero dependency on Sodium internal classes).
  - Add public void sodium$push(MemoryStack, long, int, VertexFormat):
    * Returns immediately if count <= 0.
    * Uses inline constants for DefaultVertexFormat.ENTITY (stride=36, Position=0, Color=12,
      UV0=16, UV1=24, UV2=28, Normal=32) with zero lookup overhead.
    * Falls back to oalgo$offset() for any other VertexFormat.
    * Pre-sizes FloatArrayList/IntArrayList and writes directly to elements() arrays.
    * Preserves exact Recorder encoding (endian-independent RGBA bytes -> ARGB int,
      short-pair UV1/UV2 packing, signed byte Normal / 127.0f, defaults matching addVertex:
      color=-1, normal=(0,1,0), uv0=(0,0), uv1=0, uv2=0).
  - Preserves every ZipEntry's original compress_type and metadata.
  - Verifies patched bytecode with CheckClassAdapter and Analyzer(BasicVerifier).

Usage:
  py port/tools/patch_w6_iaf_bliss_iris_26_4.py --apply <mods_dir_or_jar>... [--asm-dir <path>]
  py port/tools/patch_w6_iaf_bliss_iris_26_4.py --check <mods_dir_or_jar>... [--asm-dir <path>]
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
from pathlib import Path

IAF_JAR = "IceAndFire-Suite-26.4.jar"
TARGET_JARS = (IAF_JAR,)
TARGET_SET = set(TARGET_JARS)

JAVA_PATCHER_SOURCE = r"""
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.PrintWriter;
import java.io.StringWriter;
import java.nio.charset.StandardCharsets;
import java.nio.file.AtomicMoveNotSupportedException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.util.ArrayList;
import java.util.Enumeration;
import java.util.List;
import java.util.Locale;
import java.util.regex.Pattern;
import java.util.zip.CRC32;
import java.util.zip.ZipEntry;
import java.util.zip.ZipFile;
import java.util.zip.ZipOutputStream;

import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.IntInsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.LdcInsnNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class W6IafBlissIrisPatcher {
    private static final String IAF_JAR = "IceAndFire-Suite-26.4.jar";

    private static final String RECORDER = "com/github/alexthe666/iceandfire/client/render/IafBufferSource$Recorder";
    private static final String RECORDER_ENTRY = RECORDER + ".class";
    private static final String VBW = "net/caffeinemc/mods/sodium/api/vertex/buffer/VertexBufferWriter";
    private static final String PUSH_NAME = "sodium$push";
    private static final String PUSH_DESC = "(Lorg/lwjgl/system/MemoryStack;JILcom/mojang/blaze3d/vertex/VertexFormat;)V";
    private static final String INTRINSICS_NAME = "sodium$canUseIntrinsics";
    private static final String INTRINSICS_DESC = "()Z";
    private static final String OFFSET_HELPER = "oalgo$offset";
    private static final String OFFSET_HELPER_DESC = "(Lcom/mojang/blaze3d/vertex/VertexFormat;Ljava/lang/String;)I";

    private static final String VERTEX_FORMAT = "com/mojang/blaze3d/vertex/VertexFormat";
    private static final String DEFAULT_VERTEX_FORMAT = "com/mojang/blaze3d/vertex/DefaultVertexFormat";
    private static final String VERTEX_FORMAT_ELEMENT = "com/mojang/blaze3d/vertex/VertexFormatElement";
    private static final String MEMORY_UTIL = "org/lwjgl/system/MemoryUtil";
    private static final String FLOAT_LIST = "it/unimi/dsi/fastutil/floats/FloatArrayList";
    private static final String INT_LIST = "it/unimi/dsi/fastutil/ints/IntArrayList";

    private static final Pattern DIGEST_LINE =
        Pattern.compile("^(SHA-256|SHA-384|SHA-512|SHA1|MD5)-Digest:.*", Pattern.CASE_INSENSITIVE);

    public static void main(String[] args) throws Exception {
        if (args.length < 2) {
            System.err.println("Usage: W6IafBlissIrisPatcher <apply|check> <jar>...");
            System.exit(2);
        }
        String mode = args[0];
        if (!"apply".equals(mode) && !"check".equals(mode)) {
            System.err.println("Invalid mode: " + mode);
            System.exit(2);
        }
        boolean apply = "apply".equals(mode);
        int problems = 0;
        for (int i = 1; i < args.length; i++) {
            Path jarPath = Path.of(args[i]);
            if (IAF_JAR.equals(jarPath.getFileName().toString())) {
                problems += processIaf(jarPath, apply);
            }
        }
        System.exit(problems == 0 ? 0 : 1);
    }

    private static int processIaf(Path jarPath, boolean apply) throws Exception {
        byte[] origBytes;
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            ZipEntry entry = zf.getEntry(RECORDER_ENTRY);
            if (entry == null) {
                System.err.println("MISSING_CLASS: " + RECORDER_ENTRY + " in " + jarPath);
                return 1;
            }
            origBytes = readAll(zf.getInputStream(entry));
        }

        ClassNode cn = new ClassNode();
        new ClassReader(origBytes).accept(cn, 0);

        boolean hasIface = cn.interfaces.contains(VBW);
        boolean hasIntrinsics = hasMethod(cn, INTRINSICS_NAME, INTRINSICS_DESC);
        boolean hasOffset = hasMethod(cn, OFFSET_HELPER, OFFSET_HELPER_DESC);
        boolean hasPush = hasMethod(cn, PUSH_NAME, PUSH_DESC);
        boolean alreadyPatched = hasIface && hasIntrinsics && hasOffset && hasPush;

        if (!apply) {
            if (!alreadyPatched) {
                System.out.println("UNPATCHED: " + IAF_JAR
                    + " (iface=" + hasIface + ", intrinsics=" + hasIntrinsics
                    + ", offset=" + hasOffset + ", push=" + hasPush + ")");
                return 1;
            }
            verifyClassBytes(origBytes, RECORDER);
            System.out.println("PATCHED: " + IAF_JAR + " (VerifyJars OK)");
            return 0;
        }

        if (alreadyPatched) {
            verifyClassBytes(origBytes, RECORDER);
            System.out.println("ALREADY_PATCHED: " + IAF_JAR + " (VerifyJars OK)");
            return 0;
        }

        if (!hasIface) {
            cn.interfaces.add(VBW);
        }
        if (!hasIntrinsics) {
            cn.methods.add(buildCanUseIntrinsics());
        }
        if (!hasOffset) {
            cn.methods.add(buildOffsetHelper());
        }
        if (!hasPush) {
            cn.methods.add(buildSodiumPush());
        }

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] patchedBytes = cw.toByteArray();
        verifyClassBytes(patchedBytes, RECORDER);

        rewriteJar(jarPath, RECORDER_ENTRY, patchedBytes);
        System.out.println("APPLIED: " + IAF_JAR + " -> " + RECORDER_ENTRY + " (" + patchedBytes.length + " bytes, VerifyJars OK)");
        return 0;
    }

    private static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) {
                return true;
            }
        }
        return false;
    }

    private static MethodNode buildCanUseIntrinsics() {
        MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC, INTRINSICS_NAME, INTRINSICS_DESC, null, null);
        m.instructions.add(new InsnNode(Opcodes.ICONST_1));
        m.instructions.add(new InsnNode(Opcodes.IRETURN));
        return m;
    }

    private static MethodNode buildOffsetHelper() {
        // private static int oalgo$offset(VertexFormat format, String name) {
        //     VertexFormatElement el = format.getElement(name);
        //     return el == null ? -1 : el.offset();
        // }
        MethodNode m = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            OFFSET_HELPER,
            OFFSET_HELPER_DESC,
            null,
            null
        );
        InsnList ins = m.instructions;
        LabelNode lNotNull = new LabelNode();
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new MethodInsnNode(
            Opcodes.INVOKEVIRTUAL, VERTEX_FORMAT, "getElement",
            "(Ljava/lang/String;)L" + VERTEX_FORMAT_ELEMENT + ";", false
        ));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 2));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new JumpInsnNode(Opcodes.IFNONNULL, lNotNull));
        ins.add(new InsnNode(Opcodes.ICONST_M1));
        ins.add(new InsnNode(Opcodes.IRETURN));
        ins.add(lNotNull);
        ins.add(new FrameNode(
            Opcodes.F_NEW,
            3, new Object[] { VERTEX_FORMAT, "java/lang/String", VERTEX_FORMAT_ELEMENT },
            0, new Object[] {}
        ));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VERTEX_FORMAT_ELEMENT, "offset", "()I", false));
        ins.add(new InsnNode(Opcodes.IRETURN));
        return m;
    }

    private static MethodNode buildSodiumPush() {
        // public void sodium$push(MemoryStack stack, long ptr, int count, VertexFormat format)
        // Slots:
        //   0: this (Recorder)   1: stack (MemoryStack)   2-3: ptr (long)   4: count (int)   5: format (VertexFormat)
        //   6: stride  7: posOff  8: colOff  9: uv0Off  10: uv1Off  11: uv2Off  12: nrmOff
        //   13: oldCount  14: newCount  15: fa (float[])  16: ia (int[])  17: fo  18: io
        //   19: v  20-21: vptr (long)  22-23: strideL (long)  24-25: p (long)
        //   26: r/u  27: g/v  28: b  29: a
        MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC, PUSH_NAME, PUSH_DESC, null, null);
        InsnList ins = m.instructions;

        LabelNode lStart = new LabelNode();
        LabelNode lNonEntity = new LabelNode();
        LabelNode lAfterOffsets = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lPosElse = new LabelNode();
        LabelNode lPosEnd = new LabelNode();
        LabelNode lUv0Else = new LabelNode();
        LabelNode lUv0End = new LabelNode();
        LabelNode lNrmElse = new LabelNode();
        LabelNode lNrmEnd = new LabelNode();
        LabelNode lColElse = new LabelNode();
        LabelNode lColEnd = new LabelNode();
        LabelNode lUv1Else = new LabelNode();
        LabelNode lUv1End = new LabelNode();
        LabelNode lUv2Else = new LabelNode();
        LabelNode lUv2End = new LabelNode();
        LabelNode lDone = new LabelNode();

        Object[] entryLocals = new Object[] {
            RECORDER, "org/lwjgl/system/MemoryStack", Opcodes.LONG, Opcodes.INTEGER, VERTEX_FORMAT
        };
        Object[] offsetLocals = new Object[] {
            RECORDER, "org/lwjgl/system/MemoryStack", Opcodes.LONG, Opcodes.INTEGER, VERTEX_FORMAT,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER
        };
        Object[] loopLocals = new Object[] {
            RECORDER, "org/lwjgl/system/MemoryStack", Opcodes.LONG, Opcodes.INTEGER, VERTEX_FORMAT,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, "[F", "[I", Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.LONG, Opcodes.LONG
        };

        // if (count <= 0) return;
        ins.add(new VarInsnNode(Opcodes.ILOAD, 4));
        ins.add(new JumpInsnNode(Opcodes.IFGT, lStart));
        ins.add(new InsnNode(Opcodes.RETURN));
        ins.add(lStart);
        ins.add(new FrameNode(Opcodes.F_NEW, entryLocals.length, entryLocals, 0, new Object[] {}));

        // if (format == DefaultVertexFormat.ENTITY) { inline constants } else { format.getElement(...) }
        ins.add(new VarInsnNode(Opcodes.ALOAD, 5));
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, DEFAULT_VERTEX_FORMAT, "ENTITY", "L" + VERTEX_FORMAT + ";"));
        ins.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lNonEntity));

        ins.add(new IntInsnNode(Opcodes.BIPUSH, 36));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 6));  // stride
        ins.add(new InsnNode(Opcodes.ICONST_0));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 7));  // posOff = 0
        ins.add(new IntInsnNode(Opcodes.BIPUSH, 12));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 8));  // colOff = 12
        ins.add(new IntInsnNode(Opcodes.BIPUSH, 16));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 9));  // uv0Off = 16
        ins.add(new IntInsnNode(Opcodes.BIPUSH, 24));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 10)); // uv1Off = 24
        ins.add(new IntInsnNode(Opcodes.BIPUSH, 28));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 11)); // uv2Off = 28
        ins.add(new IntInsnNode(Opcodes.BIPUSH, 32));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 12)); // nrmOff = 32
        ins.add(new JumpInsnNode(Opcodes.GOTO, lAfterOffsets));

        ins.add(lNonEntity);
        ins.add(new FrameNode(Opcodes.F_NEW, entryLocals.length, entryLocals, 0, new Object[] {}));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 5));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VERTEX_FORMAT, "getVertexSize", "()I", false));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 6));
        emitOffsetLookup(ins, "Position", 7);
        emitOffsetLookup(ins, "Color", 8);
        emitOffsetLookup(ins, "UV0", 9);
        emitOffsetLookup(ins, "UV1", 10);
        emitOffsetLookup(ins, "UV2", 11);
        emitOffsetLookup(ins, "Normal", 12);

        ins.add(lAfterOffsets);
        ins.add(new FrameNode(Opcodes.F_NEW, offsetLocals.length, offsetLocals, 0, new Object[] {}));

        // oldCount = this.count; newCount = oldCount + count; this.count = newCount;
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new FieldInsnNode(Opcodes.GETFIELD, RECORDER, "count", "I"));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 13));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 13));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 4));
        ins.add(new InsnNode(Opcodes.IADD));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 14));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 14));
        ins.add(new FieldInsnNode(Opcodes.PUTFIELD, RECORDER, "count", "I"));

        // this.floats.size(newCount * 8); float[] fa = this.floats.elements();
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new FieldInsnNode(Opcodes.GETFIELD, RECORDER, "floats", "L" + FLOAT_LIST + ";"));
        ins.add(new InsnNode(Opcodes.DUP));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 14));
        ins.add(new IntInsnNode(Opcodes.BIPUSH, 8));
        ins.add(new InsnNode(Opcodes.IMUL));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FLOAT_LIST, "size", "(I)V", false));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FLOAT_LIST, "elements", "()[F", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 15));

        // this.ints.size(newCount * 3); int[] ia = this.ints.elements();
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new FieldInsnNode(Opcodes.GETFIELD, RECORDER, "ints", "L" + INT_LIST + ";"));
        ins.add(new InsnNode(Opcodes.DUP));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 14));
        ins.add(new InsnNode(Opcodes.ICONST_3));
        ins.add(new InsnNode(Opcodes.IMUL));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, INT_LIST, "size", "(I)V", false));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, INT_LIST, "elements", "()[I", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 16));

        // fo = oldCount * 8; io = oldCount * 3; v = 0; vptr = ptr; strideL = stride;
        ins.add(new VarInsnNode(Opcodes.ILOAD, 13));
        ins.add(new IntInsnNode(Opcodes.BIPUSH, 8));
        ins.add(new InsnNode(Opcodes.IMUL));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 17));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 13));
        ins.add(new InsnNode(Opcodes.ICONST_3));
        ins.add(new InsnNode(Opcodes.IMUL));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 18));
        ins.add(new InsnNode(Opcodes.ICONST_0));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 19));
        ins.add(new VarInsnNode(Opcodes.LLOAD, 2));
        ins.add(new VarInsnNode(Opcodes.LSTORE, 20));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 6));
        ins.add(new InsnNode(Opcodes.I2L));
        ins.add(new VarInsnNode(Opcodes.LSTORE, 22));

        // for (v = 0; v < count; v++)
        ins.add(lLoop);
        ins.add(new FrameNode(Opcodes.F_NEW, loopLocals.length, loopLocals, 0, new Object[] {}));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 19));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 4));
        ins.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));

        // Position (fa[fo..fo+2])
        ins.add(new VarInsnNode(Opcodes.ILOAD, 7));
        ins.add(new JumpInsnNode(Opcodes.IFLT, lPosElse));
        emitAddr(ins, 7);
        emitFloatRead(ins, 0, 0L);
        emitFloatRead(ins, 1, 4L);
        emitFloatRead(ins, 2, 8L);
        ins.add(new JumpInsnNode(Opcodes.GOTO, lPosEnd));
        ins.add(lPosElse);
        ins.add(new FrameNode(Opcodes.F_NEW, loopLocals.length, loopLocals, 0, new Object[] {}));
        emitFloatConst(ins, 0, Opcodes.FCONST_0);
        emitFloatConst(ins, 1, Opcodes.FCONST_0);
        emitFloatConst(ins, 2, Opcodes.FCONST_0);
        ins.add(lPosEnd);
        ins.add(new FrameNode(Opcodes.F_NEW, loopLocals.length, loopLocals, 0, new Object[] {}));

        // UV0 (fa[fo+3..fo+4])
        ins.add(new VarInsnNode(Opcodes.ILOAD, 9));
        ins.add(new JumpInsnNode(Opcodes.IFLT, lUv0Else));
        emitAddr(ins, 9);
        emitFloatRead(ins, 3, 0L);
        emitFloatRead(ins, 4, 4L);
        ins.add(new JumpInsnNode(Opcodes.GOTO, lUv0End));
        ins.add(lUv0Else);
        ins.add(new FrameNode(Opcodes.F_NEW, loopLocals.length, loopLocals, 0, new Object[] {}));
        emitFloatConst(ins, 3, Opcodes.FCONST_0);
        emitFloatConst(ins, 4, Opcodes.FCONST_0);
        ins.add(lUv0End);
        ins.add(new FrameNode(Opcodes.F_NEW, loopLocals.length, loopLocals, 0, new Object[] {}));

        // Normal (fa[fo+5..fo+7]), default (0, 1, 0) matching Recorder.addVertex
        ins.add(new VarInsnNode(Opcodes.ILOAD, 12));
        ins.add(new JumpInsnNode(Opcodes.IFLT, lNrmElse));
        emitAddr(ins, 12);
        emitNormalRead(ins, 5, 0L);
        emitNormalRead(ins, 6, 1L);
        emitNormalRead(ins, 7, 2L);
        ins.add(new JumpInsnNode(Opcodes.GOTO, lNrmEnd));
        ins.add(lNrmElse);
        ins.add(new FrameNode(Opcodes.F_NEW, loopLocals.length, loopLocals, 0, new Object[] {}));
        emitFloatConst(ins, 5, Opcodes.FCONST_0);
        emitFloatConst(ins, 6, Opcodes.FCONST_1);
        emitFloatConst(ins, 7, Opcodes.FCONST_0);
        ins.add(lNrmEnd);
        ins.add(new FrameNode(Opcodes.F_NEW, loopLocals.length, loopLocals, 0, new Object[] {}));

        // Color (ia[io]): endian-independent RGBA bytes -> ARGB int, default -1
        ins.add(new VarInsnNode(Opcodes.ILOAD, 8));
        ins.add(new JumpInsnNode(Opcodes.IFLT, lColElse));
        emitAddr(ins, 8);
        // r = memGetByte(p) & 255
        ins.add(new VarInsnNode(Opcodes.LLOAD, 24));
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MEMORY_UTIL, "memGetByte", "(J)B", false));
        ins.add(new IntInsnNode(Opcodes.SIPUSH, 255));
        ins.add(new InsnNode(Opcodes.IAND));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 26));
        // g = memGetByte(p + 1L) & 255
        ins.add(new VarInsnNode(Opcodes.LLOAD, 24));
        ins.add(new InsnNode(Opcodes.LCONST_1));
        ins.add(new InsnNode(Opcodes.LADD));
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MEMORY_UTIL, "memGetByte", "(J)B", false));
        ins.add(new IntInsnNode(Opcodes.SIPUSH, 255));
        ins.add(new InsnNode(Opcodes.IAND));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 27));
        // b = memGetByte(p + 2L) & 255
        ins.add(new VarInsnNode(Opcodes.LLOAD, 24));
        ins.add(new LdcInsnNode(2L));
        ins.add(new InsnNode(Opcodes.LADD));
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MEMORY_UTIL, "memGetByte", "(J)B", false));
        ins.add(new IntInsnNode(Opcodes.SIPUSH, 255));
        ins.add(new InsnNode(Opcodes.IAND));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 28));
        // a = memGetByte(p + 3L) & 255
        ins.add(new VarInsnNode(Opcodes.LLOAD, 24));
        ins.add(new LdcInsnNode(3L));
        ins.add(new InsnNode(Opcodes.LADD));
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MEMORY_UTIL, "memGetByte", "(J)B", false));
        ins.add(new IntInsnNode(Opcodes.SIPUSH, 255));
        ins.add(new InsnNode(Opcodes.IAND));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 29));
        // ia[io] = (a << 24) | (r << 16) | (g << 8) | b
        ins.add(new VarInsnNode(Opcodes.ALOAD, 16));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 18));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 29));
        ins.add(new IntInsnNode(Opcodes.BIPUSH, 24));
        ins.add(new InsnNode(Opcodes.ISHL));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 26));
        ins.add(new IntInsnNode(Opcodes.BIPUSH, 16));
        ins.add(new InsnNode(Opcodes.ISHL));
        ins.add(new InsnNode(Opcodes.IOR));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 27));
        ins.add(new IntInsnNode(Opcodes.BIPUSH, 8));
        ins.add(new InsnNode(Opcodes.ISHL));
        ins.add(new InsnNode(Opcodes.IOR));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 28));
        ins.add(new InsnNode(Opcodes.IOR));
        ins.add(new InsnNode(Opcodes.IASTORE));
        ins.add(new JumpInsnNode(Opcodes.GOTO, lColEnd));
        ins.add(lColElse);
        ins.add(new FrameNode(Opcodes.F_NEW, loopLocals.length, loopLocals, 0, new Object[] {}));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 16));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 18));
        ins.add(new InsnNode(Opcodes.ICONST_M1));
        ins.add(new InsnNode(Opcodes.IASTORE));
        ins.add(lColEnd);
        ins.add(new FrameNode(Opcodes.F_NEW, loopLocals.length, loopLocals, 0, new Object[] {}));

        // UV1 (ia[io+1]): ((memGetShort(p+2) & 0xFFFF) << 16) | (memGetShort(p) & 0xFFFF)
        emitShortPairRead(ins, 10, 1, lUv1Else, lUv1End, loopLocals);

        // UV2 (ia[io+2])
        emitShortPairRead(ins, 11, 2, lUv2Else, lUv2End, loopLocals);

        // fo += 8; io += 3; vptr += strideL; v++;
        ins.add(new VarInsnNode(Opcodes.ILOAD, 17));
        ins.add(new IntInsnNode(Opcodes.BIPUSH, 8));
        ins.add(new InsnNode(Opcodes.IADD));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 17));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 18));
        ins.add(new InsnNode(Opcodes.ICONST_3));
        ins.add(new InsnNode(Opcodes.IADD));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 18));
        ins.add(new VarInsnNode(Opcodes.LLOAD, 20));
        ins.add(new VarInsnNode(Opcodes.LLOAD, 22));
        ins.add(new InsnNode(Opcodes.LADD));
        ins.add(new VarInsnNode(Opcodes.LSTORE, 20));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 19));
        ins.add(new InsnNode(Opcodes.ICONST_1));
        ins.add(new InsnNode(Opcodes.IADD));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 19));
        ins.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        ins.add(lDone);
        ins.add(new FrameNode(Opcodes.F_NEW, loopLocals.length, loopLocals, 0, new Object[] {}));
        ins.add(new InsnNode(Opcodes.RETURN));
        return m;
    }

    private static void emitOffsetLookup(InsnList ins, String semantic, int slot) {
        ins.add(new VarInsnNode(Opcodes.ALOAD, 5));
        ins.add(new LdcInsnNode(semantic));
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, RECORDER, OFFSET_HELPER, OFFSET_HELPER_DESC, false));
        ins.add(new VarInsnNode(Opcodes.ISTORE, slot));
    }

    private static void emitAddr(InsnList ins, int offsetSlot) {
        ins.add(new VarInsnNode(Opcodes.LLOAD, 20));
        ins.add(new VarInsnNode(Opcodes.ILOAD, offsetSlot));
        ins.add(new InsnNode(Opcodes.I2L));
        ins.add(new InsnNode(Opcodes.LADD));
        ins.add(new VarInsnNode(Opcodes.LSTORE, 24));
    }

    private static void emitFloatRead(InsnList ins, int fieldIdx, long delta) {
        ins.add(new VarInsnNode(Opcodes.ALOAD, 15));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 17));
        if (fieldIdx != 0) {
            ins.add(new IntInsnNode(Opcodes.BIPUSH, fieldIdx));
            ins.add(new InsnNode(Opcodes.IADD));
        }
        ins.add(new VarInsnNode(Opcodes.LLOAD, 24));
        if (delta != 0L) {
            ins.add(new LdcInsnNode(delta));
            ins.add(new InsnNode(Opcodes.LADD));
        }
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MEMORY_UTIL, "memGetFloat", "(J)F", false));
        ins.add(new InsnNode(Opcodes.FASTORE));
    }

    private static void emitFloatConst(InsnList ins, int fieldIdx, int fconstOpcode) {
        ins.add(new VarInsnNode(Opcodes.ALOAD, 15));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 17));
        if (fieldIdx != 0) {
            ins.add(new IntInsnNode(Opcodes.BIPUSH, fieldIdx));
            ins.add(new InsnNode(Opcodes.IADD));
        }
        ins.add(new InsnNode(fconstOpcode));
        ins.add(new InsnNode(Opcodes.FASTORE));
    }

    private static void emitNormalRead(InsnList ins, int fieldIdx, long delta) {
        ins.add(new VarInsnNode(Opcodes.ALOAD, 15));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 17));
        ins.add(new IntInsnNode(Opcodes.BIPUSH, fieldIdx));
        ins.add(new InsnNode(Opcodes.IADD));
        ins.add(new VarInsnNode(Opcodes.LLOAD, 24));
        if (delta != 0L) {
            ins.add(new LdcInsnNode(delta));
            ins.add(new InsnNode(Opcodes.LADD));
        }
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MEMORY_UTIL, "memGetByte", "(J)B", false));
        ins.add(new InsnNode(Opcodes.I2F));
        ins.add(new LdcInsnNode(127.0f));
        ins.add(new InsnNode(Opcodes.FDIV));
        ins.add(new InsnNode(Opcodes.FASTORE));
    }

    private static void emitShortPairRead(
        InsnList ins, int offsetSlot, int intIdx,
        LabelNode lElse, LabelNode lEnd, Object[] loopLocals
    ) {
        ins.add(new VarInsnNode(Opcodes.ILOAD, offsetSlot));
        ins.add(new JumpInsnNode(Opcodes.IFLT, lElse));
        emitAddr(ins, offsetSlot);
        // u = memGetShort(p) & 65535
        ins.add(new VarInsnNode(Opcodes.LLOAD, 24));
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MEMORY_UTIL, "memGetShort", "(J)S", false));
        ins.add(new LdcInsnNode(65535));
        ins.add(new InsnNode(Opcodes.IAND));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 26));
        // v = memGetShort(p + 2L) & 65535
        ins.add(new VarInsnNode(Opcodes.LLOAD, 24));
        ins.add(new LdcInsnNode(2L));
        ins.add(new InsnNode(Opcodes.LADD));
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MEMORY_UTIL, "memGetShort", "(J)S", false));
        ins.add(new LdcInsnNode(65535));
        ins.add(new InsnNode(Opcodes.IAND));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 27));
        // ia[io + intIdx] = (v << 16) | u
        ins.add(new VarInsnNode(Opcodes.ALOAD, 16));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 18));
        ins.add(new IntInsnNode(Opcodes.BIPUSH, intIdx));
        ins.add(new InsnNode(Opcodes.IADD));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 27));
        ins.add(new IntInsnNode(Opcodes.BIPUSH, 16));
        ins.add(new InsnNode(Opcodes.ISHL));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 26));
        ins.add(new InsnNode(Opcodes.IOR));
        ins.add(new InsnNode(Opcodes.IASTORE));
        ins.add(new JumpInsnNode(Opcodes.GOTO, lEnd));
        ins.add(lElse);
        ins.add(new FrameNode(Opcodes.F_NEW, loopLocals.length, loopLocals, 0, new Object[] {}));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 16));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 18));
        ins.add(new IntInsnNode(Opcodes.BIPUSH, intIdx));
        ins.add(new InsnNode(Opcodes.IADD));
        ins.add(new InsnNode(Opcodes.ICONST_0));
        ins.add(new InsnNode(Opcodes.IASTORE));
        ins.add(lEnd);
        ins.add(new FrameNode(Opcodes.F_NEW, loopLocals.length, loopLocals, 0, new Object[] {}));
    }

    private static void verifyClassBytes(byte[] bytes, String expectedName) throws Exception {
        ClassReader cr = new ClassReader(bytes);
        ClassWriter cw = new ClassWriter(0);
        cr.accept(new CheckClassAdapter(cw, false), 0);

        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        if (!expectedName.equals(cn.name)) {
            throw new IllegalStateException("Unexpected class name: " + cn.name);
        }
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode m : cn.methods) {
            if (m.instructions != null && m.instructions.size() > 0) {
                analyzer.analyze(cn.name, m);
            }
        }
    }

    private static boolean isSignatureFile(String name) {
        if (!name.startsWith("META-INF/")) return false;
        String upper = name.toUpperCase(Locale.ROOT);
        return upper.endsWith(".SF") || upper.endsWith(".RSA") || upper.endsWith(".DSA") || upper.endsWith(".EC");
    }

    private static byte[] stripManifestDigests(byte[] raw) {
        String text = new String(raw, StandardCharsets.UTF_8);
        String[] lines = text.split("\\r?\\n", -1);
        StringBuilder out = new StringBuilder(text.length());
        for (int i = 0; i < lines.length; i++) {
            String line = lines[i];
            if (DIGEST_LINE.matcher(line).matches()) {
                continue;
            }
            if (i > 0) out.append("\r\n");
            out.append(line);
        }
        return out.toString().getBytes(StandardCharsets.UTF_8);
    }

    private static void rewriteJar(Path jarPath, String replaceEntry, byte[] newBytes) throws IOException {
        Path tmp = jarPath.resolveSibling(jarPath.getFileName().toString() + ".w6tmp");
        try {
            try (ZipFile zf = new ZipFile(jarPath.toFile());
                 ZipOutputStream zos = new ZipOutputStream(Files.newOutputStream(tmp))) {
                Enumeration<? extends ZipEntry> en = zf.entries();
                while (en.hasMoreElements()) {
                    ZipEntry in = en.nextElement();
                    String name = in.getName();
                    if (isSignatureFile(name)) {
                        continue;
                    }
                    byte[] data;
                    if (replaceEntry.equals(name)) {
                        data = newBytes;
                    } else if ("META-INF/MANIFEST.MF".equals(name)) {
                        data = stripManifestDigests(readAll(zf.getInputStream(in)));
                    } else {
                        data = readAll(zf.getInputStream(in));
                    }
                    ZipEntry out = new ZipEntry(name);
                    out.setMethod(in.getMethod());
                    if (in.getTime() != -1L) {
                        out.setTime(in.getTime());
                    }
                    if (in.getMethod() == ZipEntry.STORED) {
                        out.setSize(data.length);
                        out.setCompressedSize(data.length);
                        CRC32 crc = new CRC32();
                        crc.update(data);
                        out.setCrc(crc.getValue());
                    }
                    zos.putNextEntry(out);
                    if (data.length > 0) {
                        zos.write(data);
                    }
                    zos.closeEntry();
                }
            }
            try {
                Files.move(tmp, jarPath, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
            } catch (AtomicMoveNotSupportedException ignored) {
                Files.move(tmp, jarPath, StandardCopyOption.REPLACE_EXISTING);
            }
        } catch (Throwable t) {
            Files.deleteIfExists(tmp);
            throw t;
        }
    }

    private static byte[] readAll(InputStream is) throws IOException {
        try (InputStream in = is; ByteArrayOutputStream baos = new ByteArrayOutputStream()) {
            byte[] buf = new byte[8192];
            int r;
            while ((r = in.read(buf)) != -1) {
                baos.write(buf, 0, r);
            }
            return baos.toByteArray();
        }
    }
}
"""


def find_asm_jars(asm_dir: str | None) -> list[str]:
    needed = ("asm-", "asm-analysis-", "asm-commons-", "asm-tree-", "asm-util-")
    candidates: list[Path] = []
    if asm_dir:
        candidates.append(Path(asm_dir))
    home = Path.home()
    candidates.append(home / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm")
    if os.environ.get("LOCALAPPDATA"):
        candidates.append(Path(os.environ["LOCALAPPDATA"]) / "OalgoCraft" / "_client" / "libraries" / "org" / "ow2" / "asm")
    for root in candidates:
        if not root.is_dir():
            continue
        found: dict[str, Path] = {}
        for jar in sorted(root.rglob("*.jar"), reverse=True):
            name = jar.name
            for prefix in needed:
                if name.startswith(prefix) and prefix not in found:
                    rest = name[len(prefix):-4]
                    if rest and rest[0].isdigit():
                        found[prefix] = jar
                        break
        if len(found) == len(needed):
            return [str(found[p]) for p in needed]
    return []


def find_jdk_bin(tool: str) -> str:
    exe = f"{tool}.exe" if os.name == "nt" else tool
    env_home = os.environ.get("JAVA_HOME")
    if env_home:
        cand = Path(env_home) / "bin" / exe
        if cand.is_file():
            return str(cand)
    which = shutil.which(tool)
    if which:
        return which
    if os.name == "nt":
        for base in (Path(r"C:\Program Files\Eclipse Adoptium"), Path(r"C:\Program Files\Java")):
            if base.is_dir():
                for jdk in sorted(base.iterdir(), reverse=True):
                    cand = jdk / "bin" / exe
                    if cand.is_file():
                        return str(cand)
    return tool


def run_asm_tool(mode: str, jars: list[Path], asm_dir: str | None) -> int:
    lib_jars = find_asm_jars(asm_dir)
    if not lib_jars:
        print("ERROR: OW2 ASM 9.x jars not found. Pass --asm-dir.", file=sys.stderr)
        return 2
    javac_bin = find_jdk_bin("javac")
    java_bin = find_jdk_bin("java")
    cp = os.pathsep.join(lib_jars)
    with tempfile.TemporaryDirectory(prefix="w6_iaf_") as tmp:
        src = Path(tmp) / "W6IafBlissIrisPatcher.java"
        src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8", newline="\n")
        res = subprocess.run([javac_bin, "-cp", cp, str(src)], capture_output=True, text=True)
        if res.returncode != 0:
            if res.stdout:
                print(res.stdout, file=sys.stderr)
            if res.stderr:
                print(res.stderr, file=sys.stderr)
            return res.returncode
        run_cp = cp + os.pathsep + tmp
        cmd = [java_bin, "-cp", run_cp, "W6IafBlissIrisPatcher", mode] + [str(j) for j in jars]
        return subprocess.run(cmd).returncode


def check_archives(jars: list[Path]) -> int:
    issues = 0
    for jp in jars:
        with zipfile.ZipFile(jp, "r") as zf:
            bad = zf.testzip()
            if bad is not None:
                print(f"CORRUPT_ZIP_ENTRY: {jp.name} :: {bad}", file=sys.stderr)
                issues += 1
                continue
            nested = 0
            for info in zf.infolist():
                up = info.filename.upper()
                if info.filename.startswith("META-INF/") and up.endswith((".SF", ".RSA", ".DSA", ".EC")):
                    print(f"SIGNATURE_PRESENT: {jp.name} :: {info.filename}", file=sys.stderr)
                    issues += 1
                if info.filename.endswith(".jar"):
                    nested += 1
                    if info.compress_type != zipfile.ZIP_STORED:
                        print(f"NESTED_JAR_NOT_STORED: {jp.name} :: {info.filename}", file=sys.stderr)
                        issues += 1
            print(f"Archive OK: {jp.name} ({nested} nested jar(s))")
    return issues


def collect_target_jars(paths: list[str]) -> list[Path]:
    jars: list[Path] = []
    seen: set[Path] = set()
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            for name in TARGET_JARS:
                cand = p / name
                if cand.is_file():
                    res = cand.resolve()
                    if res not in seen:
                        seen.add(res)
                        jars.append(cand)
        elif p.is_file() and p.suffix.lower() == ".jar" and p.name in TARGET_SET:
            res = p.resolve()
            if res not in seen:
                seen.add(res)
                jars.append(p)
    return jars


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Wave 6 (MC 26.4) IceAndFire IafBufferSource$Recorder VertexBufferWriter patcher."
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--apply", nargs="+", metavar="PATH", help="Target jar(s) or mods/ directory to patch in place.")
    group.add_argument("--check", nargs="+", metavar="PATH", help="Verify target jar(s) or mods/ directory.")
    parser.add_argument("--asm-dir", help="Directory containing OW2 ASM 9.x jars.")
    args = parser.parse_args()

    jars = collect_target_jars(args.apply if args.apply else args.check)
    if not jars:
        print("No target .jar files found.", file=sys.stderr)
        return 1

    if args.apply:
        rc = run_asm_tool("apply", jars, args.asm_dir)
        if rc != 0:
            return rc
        print(f"Wave 6 IAF --apply completed on {len(jars)} jar(s).")
        return 0

    rc_asm = run_asm_tool("check", jars, args.asm_dir)
    rc_zip = check_archives(jars)
    problems = (1 if rc_asm != 0 else 0) + rc_zip
    print(f"Checked {len(jars)} target jar(s): {problems} problem(s).")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
