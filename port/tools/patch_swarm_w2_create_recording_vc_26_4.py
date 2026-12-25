#!/usr/bin/env python3
"""Idempotent OW2 ASM 9.x patcher for CreateSubmitNodeBufferSource$RecordingVertexConsumer.

Fixes Sodium's WARN:
  Class com.simibubi.create.foundation.render.CreateSubmitNodeBufferSource$RecordingVertexConsumer
  does not support optimized vertex writing code paths, which may cause reduced rendering performance

Root cause:
  Sodium's VertexConsumerUtils.convertOrLog() checks VertexBufferWriter.sodium$tryOf(consumer)
  (consumer instanceof VertexBufferWriter w && w.sodium$canUseIntrinsics()).
  CreateSubmitNodeBufferSource$RecordingVertexConsumer only implemented VertexConsumer, so every
  Create block entity / model rendered through Sodium fell back to slow per-attribute calls and
  logged the warning.

Fix:
  - Adds interface net/caffeinemc/mods/sodium/api/vertex/buffer/VertexBufferWriter to
    com/simibubi/create/foundation/render/CreateSubmitNodeBufferSource$RecordingVertexConsumer.
  - Emits private static oalgo$elemOffset(VertexFormat, String)I.
  - Emits public sodium$canUseIntrinsics()Z returning true.
  - Emits public sodium$push(MemoryStack, long, int, VertexFormat)V reading Position, Color,
    UV0, UV1, UV2, Normal, and LineWidth directly from native memory via LWJGL MemoryUtil into
    RecordingVertexConsumer's existing SoA arrays (preserving replay() semantics and calling
    ensureCapacity(start + count) once per batch).

Uses ClassWriter.COMPUTE_MAXS with explicit F_FULL FrameNodes only (never COMPUTE_FRAMES).
Verified with OW2 ASM CheckClassAdapter + BasicVerifier.
"""
from __future__ import annotations

import argparse
import io
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import (
    find_asm_paths,
    find_java_tools,
    is_signature_entry,
    rewrite_jar_atomic,
    sha256_file,
    verify_zip_integrity,
)

TARGET_JAR_NAME = "Create-Suite-26.4.jar"
TARGET_CLASS = "com/simibubi/create/foundation/render/CreateSubmitNodeBufferSource$RecordingVertexConsumer.class"

JAVA_SRC = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchCreateRecordingVc {
    private static final String OWNER = "com/simibubi/create/foundation/render/CreateSubmitNodeBufferSource$RecordingVertexConsumer";
    private static final String VBW = "net/caffeinemc/mods/sodium/api/vertex/buffer/VertexBufferWriter";
    private static final String MEM_STACK = "org/lwjgl/system/MemoryStack";
    private static final String MEM_UTIL = "org/lwjgl/system/MemoryUtil";
    private static final String VF = "com/mojang/blaze3d/vertex/VertexFormat";
    private static final String VFE = "com/mojang/blaze3d/vertex/VertexFormatElement";
    private static final String PUSH_DESC = "(L" + MEM_STACK + ";JIL" + VF + ";)V";
    private static final String OFFSET_DESC = "(L" + VF + ";Ljava/lang/String;)I";

    private static void verifyClass(byte[] bytes) {
        ClassReader cr = new ClassReader(bytes);
        ClassNode cn = new ClassNode();
        cr.accept(new CheckClassAdapter(cn, false), ClassReader.EXPAND_FRAMES);
        BasicVerifier verifier = new BasicVerifier();
        for (MethodNode mn : cn.methods) {
            if (mn.instructions == null || mn.instructions.size() == 0) continue;
            try {
                new Analyzer<>(verifier).analyze(cn.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException(
                    "BasicVerifier failed on " + cn.name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
    }

    private static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return true;
        }
        return false;
    }

    private static boolean hasField(ClassNode cn, String name, String desc) {
        for (FieldNode fn : cn.fields) {
            if (fn.name.equals(name) && fn.desc.equals(desc)) return true;
        }
        return false;
    }

    private static MethodNode buildElemOffset() {
        MethodNode mn = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$elemOffset",
            OFFSET_DESC,
            null,
            null
        );
        LabelNode lNull = new LabelNode();
        InsnList il = mn.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VF, "getElement", "(Ljava/lang/String;)L" + VFE + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VFE, "offset", "()I", false));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(lNull);
        il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{VF, "java/lang/String", VFE}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_M1));
        il.add(new InsnNode(Opcodes.IRETURN));
        return mn;
    }

    private static MethodNode buildCanUseIntrinsics() {
        MethodNode mn = new MethodNode(
            Opcodes.ACC_PUBLIC,
            "sodium$canUseIntrinsics",
            "()Z",
            null,
            null
        );
        mn.instructions.add(new InsnNode(Opcodes.ICONST_1));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));
        return mn;
    }

    private static void addFlagBit(InsnList il, int offSlot, int bit, int flagSlot, Object[] locals) {
        LabelNode skip = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ILOAD, offSlot));
        il.add(new JumpInsnNode(Opcodes.IFLT, skip));
        il.add(new VarInsnNode(Opcodes.ILOAD, flagSlot));
        il.add(bit <= 5 ? new InsnNode(Opcodes.ICONST_0 + bit) : new IntInsnNode(Opcodes.BIPUSH, bit));
        il.add(new InsnNode(Opcodes.IOR));
        il.add(new VarInsnNode(Opcodes.ISTORE, flagSlot));
        il.add(skip);
        il.add(new FrameNode(Opcodes.F_NEW, locals.length, locals, 0, new Object[]{}));
    }

    private static MethodNode buildPush() {
        // Local slots (note: long consumes 2 slots in JVM locals, 1 entry in ASM FrameNode):
        //  0: this (OWNER)
        //  1: stack (MemoryStack)
        //  2..3: ptr (long)
        //  4: count (int)
        //  5: format (VertexFormat)
        //  6: stride (int)
        //  7: posOff (int)
        //  8: colOff (int)
        //  9: uv0Off (int)
        // 10: uv1Off (int)
        // 11: uv2Off (int)
        // 12: nrmOff (int)
        // 13: lwOff (int)
        // 14: baseFlag (int)
        // 15: start (int)
        // 16: xyz ([F)
        // 17: rgba ([I)
        // 18: uv ([F)
        // 19: uv1 ([I)
        // 20: uv2 ([I)
        // 21: normal ([F)
        // 22: lineWidth ([F)
        // 23: flags ([I)
        // 24..25: cur (long)
        // 26: i (int)
        // 27: v (int)
        // 28: v2 (int)
        // 29: v3 (int)
        // 30: v4 (int)
        // 31..32: addr (long)
        MethodNode mn = new MethodNode(Opcodes.ACC_PUBLIC, "sodium$push", PUSH_DESC, null, null);
        InsnList il = mn.instructions;

        LabelNode lRet = new LabelNode();
        Object[] entryLocals = {OWNER, MEM_STACK, Opcodes.LONG, Opcodes.INTEGER, VF};

        // if (count <= 0 || ptr == 0L || format == null) return;
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IFLE, lRet));
        il.add(new VarInsnNode(Opcodes.LLOAD, 2));
        il.add(new InsnNode(Opcodes.LCONST_0));
        il.add(new InsnNode(Opcodes.LCMP));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));

        // int stride = format.getVertexSize(); if (stride <= 0) return;
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VF, "getVertexSize", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        LabelNode lBadStride = new LabelNode();
        il.add(new JumpInsnNode(Opcodes.IFLE, lBadStride));

        // int posOff = oalgo$elemOffset(format, "Position"); if (posOff < 0) return;
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new LdcInsnNode("Position"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, "oalgo$elemOffset", OFFSET_DESC, false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 7));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        LabelNode lNoPos = new LabelNode();
        il.add(new JumpInsnNode(Opcodes.IFLT, lNoPos));

        // Read optional attribute offsets
        String[] names = {"Color", "UV0", "UV1", "UV2", "Normal", "LineWidth"};
        for (int idx = 0; idx < names.length; idx++) {
            il.add(new VarInsnNode(Opcodes.ALOAD, 5));
            il.add(new LdcInsnNode(names[idx]));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, "oalgo$elemOffset", OFFSET_DESC, false));
            il.add(new VarInsnNode(Opcodes.ISTORE, 8 + idx));
        }

        // int baseFlag = 0;
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 14));
        Object[] flagLocals = {
            OWNER, MEM_STACK, Opcodes.LONG, Opcodes.INTEGER, VF,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER
        };
        addFlagBit(il, 8, 1, 14, flagLocals);
        addFlagBit(il, 9, 2, 14, flagLocals);
        addFlagBit(il, 10, 4, 14, flagLocals);
        addFlagBit(il, 11, 8, 14, flagLocals);
        addFlagBit(il, 12, 16, 14, flagLocals);
        addFlagBit(il, 13, 32, 14, flagLocals);

        // int start = this.vertexCount;
        // this.ensureCapacity(start + count);
        // this.vertexCount = start + count;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "vertexCount", "I"));
        il.add(new VarInsnNode(Opcodes.ISTORE, 15));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 15));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, OWNER, "ensureCapacity", "(I)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 15));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, OWNER, "vertexCount", "I"));

        // Cache SoA array references
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "xyz", "[F"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 16));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "rgba", "[I"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 17));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "uv", "[F"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 18));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "uv1", "[I"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 19));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "uv2", "[I"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 20));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "normal", "[F"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 21));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "lineWidth", "[F"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 22));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "flags", "[I"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 23));

        // long cur = ptr; int i = 0;
        il.add(new VarInsnNode(Opcodes.LLOAD, 2));
        il.add(new VarInsnNode(Opcodes.LSTORE, 24));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 26));

        Object[] loopHeadLocals = {
            OWNER, MEM_STACK, Opcodes.LONG, Opcodes.INTEGER, VF,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.INTEGER,
            "[F", "[I", "[F", "[I", "[I", "[F", "[F", "[I",
            Opcodes.LONG, Opcodes.INTEGER
        };
        Object[] loopBodyLocals = {
            OWNER, MEM_STACK, Opcodes.LONG, Opcodes.INTEGER, VF,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.INTEGER,
            "[F", "[I", "[F", "[I", "[I", "[F", "[F", "[I",
            Opcodes.LONG, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.LONG
        };

        LabelNode lLoopHead = new LabelNode();
        LabelNode lLoopEnd = new LabelNode();
        il.add(lLoopHead);
        il.add(new FrameNode(Opcodes.F_NEW, loopHeadLocals.length, loopHeadLocals, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 26));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lLoopEnd));

        // int v = start + i; v2 = v << 1; v3 = v * 3; v4 = v << 2;
        il.add(new VarInsnNode(Opcodes.ILOAD, 15));
        il.add(new VarInsnNode(Opcodes.ILOAD, 26));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ISTORE, 27));
        il.add(new VarInsnNode(Opcodes.ILOAD, 27));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.ISHL));
        il.add(new VarInsnNode(Opcodes.ISTORE, 28));
        il.add(new VarInsnNode(Opcodes.ILOAD, 27));
        il.add(new InsnNode(Opcodes.ICONST_3));
        il.add(new InsnNode(Opcodes.IMUL));
        il.add(new VarInsnNode(Opcodes.ISTORE, 29));
        il.add(new VarInsnNode(Opcodes.ILOAD, 27));
        il.add(new InsnNode(Opcodes.ICONST_2));
        il.add(new InsnNode(Opcodes.ISHL));
        il.add(new VarInsnNode(Opcodes.ISTORE, 30));

        // Position (RGB32_FLOAT)
        il.add(new VarInsnNode(Opcodes.LLOAD, 24));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new InsnNode(Opcodes.I2L));
        il.add(new InsnNode(Opcodes.LADD));
        il.add(new VarInsnNode(Opcodes.LSTORE, 31));
        for (int k = 0; k < 3; k++) {
            il.add(new VarInsnNode(Opcodes.ALOAD, 16));
            il.add(new VarInsnNode(Opcodes.ILOAD, 29));
            if (k > 0) {
                il.add(new InsnNode(Opcodes.ICONST_0 + k));
                il.add(new InsnNode(Opcodes.IADD));
            }
            il.add(new VarInsnNode(Opcodes.LLOAD, 31));
            if (k > 0) {
                il.add(new LdcInsnNode((long) (k * 4)));
                il.add(new InsnNode(Opcodes.LADD));
            }
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MEM_UTIL, "memGetFloat", "(J)F", false));
            il.add(new InsnNode(Opcodes.FASTORE));
        }

        // Color (RGBA8_UNORM)
        LabelNode lSkipCol = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new JumpInsnNode(Opcodes.IFLT, lSkipCol));
        il.add(new VarInsnNode(Opcodes.LLOAD, 24));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new InsnNode(Opcodes.I2L));
        il.add(new InsnNode(Opcodes.LADD));
        il.add(new VarInsnNode(Opcodes.LSTORE, 31));
        for (int k = 0; k < 4; k++) {
            il.add(new VarInsnNode(Opcodes.ALOAD, 17));
            il.add(new VarInsnNode(Opcodes.ILOAD, 30));
            if (k > 0) {
                il.add(new InsnNode(Opcodes.ICONST_0 + k));
                il.add(new InsnNode(Opcodes.IADD));
            }
            il.add(new VarInsnNode(Opcodes.LLOAD, 31));
            if (k > 0) {
                il.add(new LdcInsnNode((long) k));
                il.add(new InsnNode(Opcodes.LADD));
            }
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MEM_UTIL, "memGetByte", "(J)B", false));
            il.add(new IntInsnNode(Opcodes.SIPUSH, 255));
            il.add(new InsnNode(Opcodes.IAND));
            il.add(new InsnNode(Opcodes.IASTORE));
        }
        il.add(lSkipCol);
        il.add(new FrameNode(Opcodes.F_NEW, loopBodyLocals.length, loopBodyLocals, 0, new Object[]{}));

        // UV0 (RG32_FLOAT)
        LabelNode lSkipUv0 = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new JumpInsnNode(Opcodes.IFLT, lSkipUv0));
        il.add(new VarInsnNode(Opcodes.LLOAD, 24));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new InsnNode(Opcodes.I2L));
        il.add(new InsnNode(Opcodes.LADD));
        il.add(new VarInsnNode(Opcodes.LSTORE, 31));
        for (int k = 0; k < 2; k++) {
            il.add(new VarInsnNode(Opcodes.ALOAD, 18));
            il.add(new VarInsnNode(Opcodes.ILOAD, 28));
            if (k > 0) {
                il.add(new InsnNode(Opcodes.ICONST_1));
                il.add(new InsnNode(Opcodes.IADD));
            }
            il.add(new VarInsnNode(Opcodes.LLOAD, 31));
            if (k > 0) {
                il.add(new LdcInsnNode(4L));
                il.add(new InsnNode(Opcodes.LADD));
            }
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MEM_UTIL, "memGetFloat", "(J)F", false));
            il.add(new InsnNode(Opcodes.FASTORE));
        }
        il.add(lSkipUv0);
        il.add(new FrameNode(Opcodes.F_NEW, loopBodyLocals.length, loopBodyLocals, 0, new Object[]{}));

        // UV1 (RG16_SINT)
        LabelNode lSkipUv1 = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        il.add(new JumpInsnNode(Opcodes.IFLT, lSkipUv1));
        il.add(new VarInsnNode(Opcodes.LLOAD, 24));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        il.add(new InsnNode(Opcodes.I2L));
        il.add(new InsnNode(Opcodes.LADD));
        il.add(new VarInsnNode(Opcodes.LSTORE, 31));
        for (int k = 0; k < 2; k++) {
            il.add(new VarInsnNode(Opcodes.ALOAD, 19));
            il.add(new VarInsnNode(Opcodes.ILOAD, 28));
            if (k > 0) {
                il.add(new InsnNode(Opcodes.ICONST_1));
                il.add(new InsnNode(Opcodes.IADD));
            }
            il.add(new VarInsnNode(Opcodes.LLOAD, 31));
            if (k > 0) {
                il.add(new LdcInsnNode(2L));
                il.add(new InsnNode(Opcodes.LADD));
            }
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MEM_UTIL, "memGetShort", "(J)S", false));
            il.add(new InsnNode(Opcodes.IASTORE));
        }
        il.add(lSkipUv1);
        il.add(new FrameNode(Opcodes.F_NEW, loopBodyLocals.length, loopBodyLocals, 0, new Object[]{}));

        // UV2 (RG16_SINT)
        LabelNode lSkipUv2 = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new JumpInsnNode(Opcodes.IFLT, lSkipUv2));
        il.add(new VarInsnNode(Opcodes.LLOAD, 24));
        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new InsnNode(Opcodes.I2L));
        il.add(new InsnNode(Opcodes.LADD));
        il.add(new VarInsnNode(Opcodes.LSTORE, 31));
        for (int k = 0; k < 2; k++) {
            il.add(new VarInsnNode(Opcodes.ALOAD, 20));
            il.add(new VarInsnNode(Opcodes.ILOAD, 28));
            if (k > 0) {
                il.add(new InsnNode(Opcodes.ICONST_1));
                il.add(new InsnNode(Opcodes.IADD));
            }
            il.add(new VarInsnNode(Opcodes.LLOAD, 31));
            if (k > 0) {
                il.add(new LdcInsnNode(2L));
                il.add(new InsnNode(Opcodes.LADD));
            }
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MEM_UTIL, "memGetShort", "(J)S", false));
            il.add(new InsnNode(Opcodes.IASTORE));
        }
        il.add(lSkipUv2);
        il.add(new FrameNode(Opcodes.F_NEW, loopBodyLocals.length, loopBodyLocals, 0, new Object[]{}));

        // Normal (RGBA8_SNORM)
        LabelNode lSkipNrm = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ILOAD, 12));
        il.add(new JumpInsnNode(Opcodes.IFLT, lSkipNrm));
        il.add(new VarInsnNode(Opcodes.LLOAD, 24));
        il.add(new VarInsnNode(Opcodes.ILOAD, 12));
        il.add(new InsnNode(Opcodes.I2L));
        il.add(new InsnNode(Opcodes.LADD));
        il.add(new VarInsnNode(Opcodes.LSTORE, 31));
        for (int k = 0; k < 3; k++) {
            il.add(new VarInsnNode(Opcodes.ALOAD, 21));
            il.add(new VarInsnNode(Opcodes.ILOAD, 29));
            if (k > 0) {
                il.add(new InsnNode(Opcodes.ICONST_0 + k));
                il.add(new InsnNode(Opcodes.IADD));
            }
            il.add(new VarInsnNode(Opcodes.LLOAD, 31));
            if (k > 0) {
                il.add(new LdcInsnNode((long) k));
                il.add(new InsnNode(Opcodes.LADD));
            }
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MEM_UTIL, "memGetByte", "(J)B", false));
            il.add(new InsnNode(Opcodes.I2F));
            il.add(new LdcInsnNode(127.0f));
            il.add(new InsnNode(Opcodes.FDIV));
            il.add(new InsnNode(Opcodes.FASTORE));
        }
        il.add(lSkipNrm);
        il.add(new FrameNode(Opcodes.F_NEW, loopBodyLocals.length, loopBodyLocals, 0, new Object[]{}));

        // LineWidth (R32_FLOAT)
        LabelNode lSkipLw = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ILOAD, 13));
        il.add(new JumpInsnNode(Opcodes.IFLT, lSkipLw));
        il.add(new VarInsnNode(Opcodes.ALOAD, 22));
        il.add(new VarInsnNode(Opcodes.ILOAD, 27));
        il.add(new VarInsnNode(Opcodes.LLOAD, 24));
        il.add(new VarInsnNode(Opcodes.ILOAD, 13));
        il.add(new InsnNode(Opcodes.I2L));
        il.add(new InsnNode(Opcodes.LADD));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MEM_UTIL, "memGetFloat", "(J)F", false));
        il.add(new InsnNode(Opcodes.FASTORE));
        il.add(lSkipLw);
        il.add(new FrameNode(Opcodes.F_NEW, loopBodyLocals.length, loopBodyLocals, 0, new Object[]{}));

        // flags[v] = baseFlag; cur += stride; i++; goto loopHead;
        il.add(new VarInsnNode(Opcodes.ALOAD, 23));
        il.add(new VarInsnNode(Opcodes.ILOAD, 27));
        il.add(new VarInsnNode(Opcodes.ILOAD, 14));
        il.add(new InsnNode(Opcodes.IASTORE));
        il.add(new VarInsnNode(Opcodes.LLOAD, 24));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new InsnNode(Opcodes.I2L));
        il.add(new InsnNode(Opcodes.LADD));
        il.add(new VarInsnNode(Opcodes.LSTORE, 24));
        il.add(new IincInsnNode(26, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoopHead));

        il.add(lLoopEnd);
        il.add(new FrameNode(Opcodes.F_NEW, loopHeadLocals.length, loopHeadLocals, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));

        il.add(lBadStride);
        Object[] strideLocals = {OWNER, MEM_STACK, Opcodes.LONG, Opcodes.INTEGER, VF, Opcodes.INTEGER};
        il.add(new FrameNode(Opcodes.F_NEW, strideLocals.length, strideLocals, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));

        il.add(lNoPos);
        Object[] posLocals = {OWNER, MEM_STACK, Opcodes.LONG, Opcodes.INTEGER, VF, Opcodes.INTEGER, Opcodes.INTEGER};
        il.add(new FrameNode(Opcodes.F_NEW, posLocals.length, posLocals, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));

        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_NEW, entryLocals.length, entryLocals, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));
        return mn;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inPath = Path.of(args[1]);
        Path outPath = args.length > 2 ? Path.of(args[2]) : null;
        byte[] orig = Files.readAllBytes(inPath);

        if ("synth".equals(mode)) {
            ClassNode cn = new ClassNode();
            cn.version = Opcodes.V21;
            cn.access = Opcodes.ACC_FINAL | Opcodes.ACC_SUPER;
            cn.name = OWNER;
            cn.superName = "java/lang/Object";
            cn.interfaces.add("com/mojang/blaze3d/vertex/VertexConsumer");
            cn.fields.add(new FieldNode(0, "vertexCount", "I", null, null));
            cn.fields.add(new FieldNode(0, "capacity", "I", null, null));
            cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE, "xyz", "[F", null, null));
            cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE, "rgba", "[I", null, null));
            cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE, "uv", "[F", null, null));
            cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE, "uv1", "[I", null, null));
            cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE, "uv2", "[I", null, null));
            cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE, "normal", "[F", null, null));
            cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE, "lineWidth", "[F", null, null));
            cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE, "flags", "[I", null, null));
            MethodNode init = new MethodNode(0, "<init>", "()V", null, null);
            init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            init.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
            init.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(init);
            MethodNode ec = new MethodNode(Opcodes.ACC_PRIVATE, "ensureCapacity", "(I)V", null, null);
            ec.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(ec);
            ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            cn.accept(cw);
            Files.write(inPath, cw.toByteArray());
            return;
        }

        ClassNode cn = new ClassNode();
        new ClassReader(orig).accept(cn, 0);
        if (!cn.name.equals(OWNER)) {
            throw new IllegalStateException("Unexpected class name: " + cn.name);
        }

        boolean hasIface = cn.interfaces.contains(VBW);
        boolean hasPush = hasMethod(cn, "sodium$push", PUSH_DESC);
        boolean hasCan = hasMethod(cn, "sodium$canUseIntrinsics", "()Z");
        boolean hasOff = hasMethod(cn, "oalgo$elemOffset", OFFSET_DESC);

        if (hasIface && hasPush && hasCan && hasOff) {
            verifyClass(orig);
            System.out.println("ALREADY");
            return;
        }
        if ("check".equals(mode)) {
            System.out.println("PENDING");
            return;
        }

        // Validate expected RecordingVertexConsumer schema before patching
        String[][] reqFields = {
            {"vertexCount", "I"}, {"xyz", "[F"}, {"rgba", "[I"}, {"uv", "[F"},
            {"uv1", "[I"}, {"uv2", "[I"}, {"normal", "[F"}, {"lineWidth", "[F"}, {"flags", "[I"}
        };
        for (String[] rf : reqFields) {
            if (!hasField(cn, rf[0], rf[1])) {
                throw new IllegalStateException("Missing field " + rf[0] + ":" + rf[1] + " in " + OWNER);
            }
        }
        if (!hasMethod(cn, "ensureCapacity", "(I)V")) {
            throw new IllegalStateException("Missing ensureCapacity(I)V in " + OWNER);
        }

        if (!hasIface) cn.interfaces.add(VBW);
        cn.methods.removeIf(m ->
            (m.name.equals("oalgo$elemOffset") && m.desc.equals(OFFSET_DESC))
            || (m.name.equals("sodium$canUseIntrinsics") && m.desc.equals("()Z"))
            || (m.name.equals("sodium$push") && m.desc.equals(PUSH_DESC)));
        cn.methods.add(buildElemOffset());
        cn.methods.add(buildCanUseIntrinsics());
        cn.methods.add(buildPush());

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] patched = cw.toByteArray();
        verifyClass(patched);
        Files.write(outPath, patched);
        System.out.println("PATCHED");
    }
}
"""


def _compile_tool(tmpdir: Path) -> tuple[str, str]:
    javac, java = find_java_tools()
    asm_cp = os.pathsep.join(find_asm_paths())
    src = tmpdir / "PatchCreateRecordingVc.java"
    src.write_text(JAVA_SRC, encoding="utf-8")
    r = subprocess.run([javac, "-cp", asm_cp, "-d", str(tmpdir), str(src)],
                       capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"javac failed:\n{r.stderr}\n{r.stdout}")
    return java, f"{tmpdir}{os.pathsep}{asm_cp}"


def _run_tool(java: str, cp: str, mode: str, in_path: Path, out_path: Path | None = None) -> str:
    cmd = [java, "-cp", cp, "PatchCreateRecordingVc", mode, str(in_path)]
    if out_path is not None:
        cmd.append(str(out_path))
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"PatchCreateRecordingVc {mode} failed:\n{r.stderr}\n{r.stdout}")
    return r.stdout.strip()


def process_jar(jar_path: Path, apply: bool) -> int:
    if not jar_path.is_file():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 2
    with zipfile.ZipFile(jar_path, "r") as zf:
        if TARGET_CLASS not in zf.namelist():
            print(f"ERROR: missing {TARGET_CLASS} in {jar_path.name}", file=sys.stderr)
            return 2
        orig = zf.read(TARGET_CLASS)
        sig_entries = [n for n in zf.namelist() if is_signature_entry(n)]

    with tempfile.TemporaryDirectory(prefix="w2_recvc_") as td:
        tmp = Path(td)
        java, cp = _compile_tool(tmp)
        in_cls = tmp / "in.class"
        out_cls = tmp / "out.class"
        in_cls.write_bytes(orig)

        status = _run_tool(java, cp, "check", in_cls)
        if status == "ALREADY":
            print(f"ALREADY: {jar_path.name} ({TARGET_CLASS})")
            return 0
        if not apply:
            print(f"PENDING: {jar_path.name} ({TARGET_CLASS})")
            return 1

        res = _run_tool(java, cp, "apply", in_cls, out_cls)
        if res != "PATCHED":
            raise RuntimeError(f"Unexpected result: {res}")
        patched = out_cls.read_bytes()

    replacements: dict[str, bytes] = {TARGET_CLASS: patched}
    if sig_entries:
        # Strip signatures cleanly when modifying a signed JAR
        tmp_out = jar_path.with_name(jar_path.name + ".tmp")
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_out, "w") as zout:
            for info in zin.infolist():
                if info.filename in sig_entries:
                    continue
                data = replacements.get(info.filename, zin.read(info.filename))
                oi = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                oi.external_attr = info.external_attr
                oi.internal_attr = info.internal_attr
                oi.create_system = info.create_system
                oi.comment = info.comment
                oi.extra = info.extra
                oi.compress_type = zipfile.ZIP_STORED if (info.is_dir() or info.compress_type == zipfile.ZIP_STORED) else zipfile.ZIP_DEFLATED
                zout.writestr(oi, data)
        os.replace(tmp_out, jar_path)
    else:
        rewrite_jar_atomic(jar_path, replacements)
    verify_zip_integrity(jar_path)
    print(f"PATCHED: {jar_path.name} sha256={sha256_file(jar_path)}")
    return 0


def self_test(source_jar: Path | None) -> int:
    with tempfile.TemporaryDirectory(prefix="w2_recvc_st_") as td:
        tmp = Path(td)
        if source_jar is not None:
            jar_a = tmp / "a.jar"
            jar_b = tmp / "b.jar"
            data = source_jar.read_bytes()
            jar_a.write_bytes(data)
            jar_b.write_bytes(data)
        else:
            java, cp = _compile_tool(tmp)
            cls = tmp / "synth.class"
            cls.write_bytes(b"")
            _run_tool(java, cp, "synth", cls)
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w") as z:
                zi = zipfile.ZipInfo(TARGET_CLASS, date_time=(1980, 1, 1, 0, 0, 0))
                z.writestr(zi, cls.read_bytes())
            jar_a = tmp / "a.jar"
            jar_b = tmp / "b.jar"
            jar_a.write_bytes(buf.getvalue())
            jar_b.write_bytes(buf.getvalue())

        # Negative test: jar missing target class must fail cleanly (rc=2)
        neg_jar = tmp / "neg.jar"
        with zipfile.ZipFile(neg_jar, "w") as z:
            z.writestr("META-INF/MANIFEST.MF", b"Manifest-Version: 1.0\r\n")
        neg_ok = process_jar(neg_jar, apply=False) == 2

        rc_pre = process_jar(jar_a, apply=False)
        rc_app1 = process_jar(jar_a, apply=True)
        h1 = sha256_file(jar_a)
        rc_chk = process_jar(jar_a, apply=False)
        rc_app2 = process_jar(jar_a, apply=True)
        h2 = sha256_file(jar_a)
        process_jar(jar_b, apply=True)
        hb = sha256_file(jar_b)
        verify_zip_integrity(jar_a)

        idem = (rc_app1 == 0 and rc_chk == 0 and rc_app2 == 0 and h1 == h2)
        det = (h1 == hb)
        ok = (rc_pre in (0, 1)) and idem and det and neg_ok
        print(f"SELF_TEST PRE={rc_pre} IDEM={idem} DET={det} NEG={neg_ok} ZIP_OK=True OK={ok} SHA256={h1}")
        return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    ap.add_argument("--jar", type=Path, help=f"Path to {TARGET_JAR_NAME}")
    ap.add_argument("target", nargs="?", type=Path, help="Optional jar path or mods directory")
    args = ap.parse_args()

    jar_path = args.jar or args.target
    if jar_path is not None and jar_path.is_dir():
        jar_path = jar_path / TARGET_JAR_NAME

    if args.self_test:
        return self_test(jar_path)
    if jar_path is None:
        ap.error("--jar or target path is required")
    return process_jar(jar_path, apply=args.apply)


if __name__ == "__main__":
    raise SystemExit(main())
