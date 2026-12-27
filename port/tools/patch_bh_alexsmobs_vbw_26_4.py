#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for AlexsMobs-Suite-26.4.jar.

Adds Sodium VertexBufferWriter support to:
  com.github.alexthe666.alexsmobs.client.render.compat.AMSubmitBuffers$Recorder

Root cause (client logs 9923fff2.log:7043, c02d7770.log:5753):
  Sodium's VertexConsumerUtils.convertOrLog logs:
    Class com.github.alexthe666.alexsmobs.client.render.compat.AMSubmitBuffers$Recorder
    does not support optimized vertex writing code paths
  because AMSubmitBuffers$Recorder implements VertexConsumer and
  CustomGeometryRenderer but not net.caffeinemc.mods.sodium.api.vertex.buffer.VertexBufferWriter.

Fix (1 class, matching patch_w6_iaf_bliss_iris_26_4.py conventions):
  - Adds VertexBufferWriter to interfaces.
  - Adds public boolean sodium$canUseIntrinsics() returning true.
  - Adds private static int oalgo$offset(VertexFormat, String).
  - Adds public void sodium$push(MemoryStack, long, int, VertexFormat) writing directly
    to Recorder's primitive arrays (pos, uv, normal, color, overlay, light, count),
    with exact defaults matching addVertex() (color=-1, overlay=OverlayTexture.NO_OVERLAY,
    light=0, uv=(0,0), normal=(0,1,0)) and endian-independent RGBA -> ARGB packing.

Usage:
  python port/tools/patch_bh_alexsmobs_vbw_26_4.py --check <jar_or_dir>
  python port/tools/patch_bh_alexsmobs_vbw_26_4.py --apply <jar_or_dir>
Exit codes: 0 ok/applied, 1 unpatched (--check), 2 error.
"""
from __future__ import annotations

import argparse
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
    verify_zip_integrity,
)

TARGET_JAR = "AlexsMobs-Suite-26.4.jar"
TARGET_ENTRY = "com/github/alexthe666/alexsmobs/client/render/compat/AMSubmitBuffers$Recorder.class"

JAVA_SRC = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchAlexsMobsVbw {
    static final String REC = "com/github/alexthe666/alexsmobs/client/render/compat/AMSubmitBuffers$Recorder";
    static final String VBW = "net/caffeinemc/mods/sodium/api/vertex/buffer/VertexBufferWriter";
    static final String PUSH_NAME = "sodium$push";
    static final String PUSH_DESC = "(Lorg/lwjgl/system/MemoryStack;JILcom/mojang/blaze3d/vertex/VertexFormat;)V";
    static final String INTRINSICS_NAME = "sodium$canUseIntrinsics";
    static final String INTRINSICS_DESC = "()Z";
    static final String OFFSET_HELPER = "oalgo$offset";
    static final String OFFSET_HELPER_DESC = "(Lcom/mojang/blaze3d/vertex/VertexFormat;Ljava/lang/String;)I";

    static final String VF = "com/mojang/blaze3d/vertex/VertexFormat";
    static final String DVF = "com/mojang/blaze3d/vertex/DefaultVertexFormat";
    static final String VFE = "com/mojang/blaze3d/vertex/VertexFormatElement";
    static final String MEM = "org/lwjgl/system/MemoryUtil";
    static final String OVERLAY = "net/minecraft/client/renderer/texture/OverlayTexture";

    static void verify(byte[] bytes) {
        ClassNode vn = new ClassNode();
        new ClassReader(bytes).accept(new CheckClassAdapter(vn, false), 0);
        for (MethodNode m : vn.methods) {
            if ((m.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0 || m.instructions.size() == 0) continue;
            try {
                new Analyzer<>(new BasicVerifier()).analyze(vn.name, m);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + vn.name + "." + m.name + m.desc + ": " + e.getMessage(), e);
            }
        }
    }

    static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) return true;
        }
        return false;
    }

    static MethodNode buildCanUseIntrinsics() {
        MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC, INTRINSICS_NAME, INTRINSICS_DESC, null, null);
        m.instructions.add(new InsnNode(Opcodes.ICONST_1));
        m.instructions.add(new InsnNode(Opcodes.IRETURN));
        return m;
    }

    static MethodNode buildOffsetHelper() {
        MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, OFFSET_HELPER, OFFSET_HELPER_DESC, null, null);
        InsnList ins = m.instructions;
        LabelNode lNotNull = new LabelNode();
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VF, "getElement", "(Ljava/lang/String;)L" + VFE + ";", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 2));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new JumpInsnNode(Opcodes.IFNONNULL, lNotNull));
        ins.add(new InsnNode(Opcodes.ICONST_M1));
        ins.add(new InsnNode(Opcodes.IRETURN));
        ins.add(lNotNull);
        ins.add(new FrameNode(Opcodes.F_NEW, 3, new Object[] { VF, "java/lang/String", VFE }, 0, new Object[] {}));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VFE, "offset", "()I", false));
        ins.add(new InsnNode(Opcodes.IRETURN));
        return m;
    }

    static void emitOffset(InsnList ins, String name, int slot) {
        ins.add(new VarInsnNode(Opcodes.ALOAD, 5));
        ins.add(new LdcInsnNode(name));
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, REC, OFFSET_HELPER, OFFSET_HELPER_DESC, false));
        ins.add(new VarInsnNode(Opcodes.ISTORE, slot));
    }

    static void emitGrow(InsnList ins, String field, String desc, int elemMul, int newCapSlot) {
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new FieldInsnNode(Opcodes.GETFIELD, REC, field, desc));
        ins.add(new VarInsnNode(Opcodes.ILOAD, newCapSlot));
        if (elemMul == 2) {
            ins.add(new InsnNode(Opcodes.ICONST_2));
            ins.add(new InsnNode(Opcodes.IMUL));
        } else if (elemMul == 3) {
            ins.add(new InsnNode(Opcodes.ICONST_3));
            ins.add(new InsnNode(Opcodes.IMUL));
        }
        String copyDesc = "[F".equals(desc) ? "([FI)[F" : "([II)[I";
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Arrays", "copyOf", copyDesc, false));
        ins.add(new FieldInsnNode(Opcodes.PUTFIELD, REC, field, desc));
    }

    static void emitAddr(InsnList ins, int offsetSlot) {
        ins.add(new VarInsnNode(Opcodes.LLOAD, 23));
        ins.add(new VarInsnNode(Opcodes.ILOAD, offsetSlot));
        ins.add(new InsnNode(Opcodes.I2L));
        ins.add(new InsnNode(Opcodes.LADD));
        ins.add(new VarInsnNode(Opcodes.LSTORE, 27));
    }

    static void emitFloatStore(InsnList ins, int arrSlot, int idxSlot, int deltaIdx, long byteOff) {
        ins.add(new VarInsnNode(Opcodes.ALOAD, arrSlot));
        ins.add(new VarInsnNode(Opcodes.ILOAD, idxSlot));
        if (deltaIdx != 0) {
            ins.add(new IntInsnNode(Opcodes.BIPUSH, deltaIdx));
            ins.add(new InsnNode(Opcodes.IADD));
        }
        ins.add(new VarInsnNode(Opcodes.LLOAD, 27));
        if (byteOff != 0L) {
            ins.add(new LdcInsnNode(byteOff));
            ins.add(new InsnNode(Opcodes.LADD));
        }
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MEM, "memGetFloat", "(J)F", false));
        ins.add(new InsnNode(Opcodes.FASTORE));
    }

    static void emitFloatConst(InsnList ins, int arrSlot, int idxSlot, int deltaIdx, int fconst) {
        ins.add(new VarInsnNode(Opcodes.ALOAD, arrSlot));
        ins.add(new VarInsnNode(Opcodes.ILOAD, idxSlot));
        if (deltaIdx != 0) {
            ins.add(new IntInsnNode(Opcodes.BIPUSH, deltaIdx));
            ins.add(new InsnNode(Opcodes.IADD));
        }
        ins.add(new InsnNode(fconst));
        ins.add(new InsnNode(Opcodes.FASTORE));
    }

    static void emitNormalStore(InsnList ins, int arrSlot, int idxSlot, int deltaIdx, long byteOff) {
        ins.add(new VarInsnNode(Opcodes.ALOAD, arrSlot));
        ins.add(new VarInsnNode(Opcodes.ILOAD, idxSlot));
        if (deltaIdx != 0) {
            ins.add(new IntInsnNode(Opcodes.BIPUSH, deltaIdx));
            ins.add(new InsnNode(Opcodes.IADD));
        }
        ins.add(new VarInsnNode(Opcodes.LLOAD, 27));
        if (byteOff != 0L) {
            ins.add(new LdcInsnNode(byteOff));
            ins.add(new InsnNode(Opcodes.LADD));
        }
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MEM, "memGetByte", "(J)B", false));
        ins.add(new InsnNode(Opcodes.I2F));
        ins.add(new LdcInsnNode(127.0f));
        ins.add(new InsnNode(Opcodes.FDIV));
        ins.add(new InsnNode(Opcodes.FASTORE));
    }

    static void emitShortPair(InsnList ins, int offsetSlot, int arrSlot, int idxSlot, boolean defaultOverlay,
                              LabelNode lElse, LabelNode lEnd, Object[] loopLocals) {
        ins.add(new VarInsnNode(Opcodes.ILOAD, offsetSlot));
        ins.add(new JumpInsnNode(Opcodes.IFLT, lElse));
        emitAddr(ins, offsetSlot);
        // u = memGetShort(p) & 0xFFFF
        ins.add(new VarInsnNode(Opcodes.LLOAD, 27));
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MEM, "memGetShort", "(J)S", false));
        ins.add(new LdcInsnNode(65535));
        ins.add(new InsnNode(Opcodes.IAND));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 29));
        // v = memGetShort(p + 2L) & 0xFFFF
        ins.add(new VarInsnNode(Opcodes.LLOAD, 27));
        ins.add(new LdcInsnNode(2L));
        ins.add(new InsnNode(Opcodes.LADD));
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MEM, "memGetShort", "(J)S", false));
        ins.add(new LdcInsnNode(65535));
        ins.add(new InsnNode(Opcodes.IAND));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 30));
        // arr[idx] = (v << 16) | u
        ins.add(new VarInsnNode(Opcodes.ALOAD, arrSlot));
        ins.add(new VarInsnNode(Opcodes.ILOAD, idxSlot));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 30));
        ins.add(new IntInsnNode(Opcodes.BIPUSH, 16));
        ins.add(new InsnNode(Opcodes.ISHL));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 29));
        ins.add(new InsnNode(Opcodes.IOR));
        ins.add(new InsnNode(Opcodes.IASTORE));
        ins.add(new JumpInsnNode(Opcodes.GOTO, lEnd));
        ins.add(lElse);
        ins.add(new FrameNode(Opcodes.F_NEW, loopLocals.length, loopLocals, 0, new Object[] {}));
        ins.add(new VarInsnNode(Opcodes.ALOAD, arrSlot));
        ins.add(new VarInsnNode(Opcodes.ILOAD, idxSlot));
        if (defaultOverlay) {
            ins.add(new FieldInsnNode(Opcodes.GETSTATIC, OVERLAY, "NO_OVERLAY", "I"));
        } else {
            ins.add(new InsnNode(Opcodes.ICONST_0));
        }
        ins.add(new InsnNode(Opcodes.IASTORE));
        ins.add(lEnd);
        ins.add(new FrameNode(Opcodes.F_NEW, loopLocals.length, loopLocals, 0, new Object[] {}));
    }

    static MethodNode buildSodiumPush() {
        // Slots:
        //  0: this (Recorder)  1: stack  2-3: ptr  4: count  5: format
        //  6: stride  7: posOff  8: colOff  9: uv0Off  10: uv1Off  11: uv2Off  12: nrmOff
        //  13: oldCount  14: newCount  15: newCap / posIdx  16: uvIdx  17: pos[]  18: uv[]
        //  19: normal[]  20: color[]  21: overlay[]  22: light[]
        //  23-24: vptr  25-26: strideL  27-28: p  29: r/u  30: g/v  31: b  32: a  33: vIdx
        // Wait: keep array refs + indices cleanly disjoint!
        //  13: oldCount  14: newCount  15: pos[]  16: uv[]  17: normal[]  18: color[]  19: overlay[]  20: light[]
        //  21: v  22: posIdx(oldCount*3)  23-24: vptr  25-26: strideL  27-28: p  29: r/u  30: g/v  31: b  32: a  33: uvIdx  34: idx
        MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC, PUSH_NAME, PUSH_DESC, null, null);
        InsnList ins = m.instructions;

        LabelNode lStart = new LabelNode();
        LabelNode lNonEntity = new LabelNode();
        LabelNode lAfterOffsets = new LabelNode();
        LabelNode lNoGrow = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lPosElse = new LabelNode(), lPosEnd = new LabelNode();
        LabelNode lUv0Else = new LabelNode(), lUv0End = new LabelNode();
        LabelNode lNrmElse = new LabelNode(), lNrmEnd = new LabelNode();
        LabelNode lColElse = new LabelNode(), lColEnd = new LabelNode();
        LabelNode lUv1Else = new LabelNode(), lUv1End = new LabelNode();
        LabelNode lUv2Else = new LabelNode(), lUv2End = new LabelNode();
        LabelNode lDone = new LabelNode();

        Object[] entryLocals = { REC, "org/lwjgl/system/MemoryStack", Opcodes.LONG, Opcodes.INTEGER, VF };
        Object[] offsetLocals = { REC, "org/lwjgl/system/MemoryStack", Opcodes.LONG, Opcodes.INTEGER, VF,
                Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER };
        Object[] capLocals = { REC, "org/lwjgl/system/MemoryStack", Opcodes.LONG, Opcodes.INTEGER, VF,
                Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                Opcodes.INTEGER, Opcodes.INTEGER };
        Object[] loopLocals = { REC, "org/lwjgl/system/MemoryStack", Opcodes.LONG, Opcodes.INTEGER, VF,
                Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                Opcodes.INTEGER, Opcodes.INTEGER,
                "[F", "[F", "[F", "[I", "[I", "[I",
                Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.LONG, Opcodes.LONG };
        // Wait: slot 33 (uvIdx) and slot 34 (idx) are written before loop reads them - include or re-order!
        // Put uvIdx=33 and idx=34 -> actually put them in slots 21/22/23 before longs so loopLocals has no gaps.
        // Revised clean layout:
        //  0:this 1:stack 2-3:ptr 4:count 5:format
        //  6:stride 7:posOff 8:colOff 9:uv0Off 10:uv1Off 11:uv2Off 12:nrmOff
        //  13:oldCount 14:newCount
        //  15:pos[] 16:uv[] 17:normal[] 18:color[] 19:overlay[] 20:light[]
        //  21:v 22:idx 23:posIdx 24:uvIdx 25-26:vptr 27-28:strideL
        //  29-30:p 31:r/u 32:g/v 33:b 34:a
        Object[] cleanLoopLocals = { REC, "org/lwjgl/system/MemoryStack", Opcodes.LONG, Opcodes.INTEGER, VF,
                Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                Opcodes.INTEGER, Opcodes.INTEGER,
                "[F", "[F", "[F", "[I", "[I", "[I",
                Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.LONG, Opcodes.LONG };

        // if (count <= 0) return;
        ins.add(new VarInsnNode(Opcodes.ILOAD, 4));
        ins.add(new JumpInsnNode(Opcodes.IFGT, lStart));
        ins.add(new InsnNode(Opcodes.RETURN));
        ins.add(lStart);
        ins.add(new FrameNode(Opcodes.F_NEW, entryLocals.length, entryLocals, 0, new Object[] {}));

        // if (format == DefaultVertexFormat.ENTITY) inline constants else lookup
        ins.add(new VarInsnNode(Opcodes.ALOAD, 5));
        ins.add(new FieldInsnNode(Opcodes.GETSTATIC, DVF, "ENTITY", "L" + VF + ";"));
        ins.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lNonEntity));
        ins.add(new IntInsnNode(Opcodes.BIPUSH, 36));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 6));
        ins.add(new InsnNode(Opcodes.ICONST_0));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 7));
        ins.add(new IntInsnNode(Opcodes.BIPUSH, 12));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 8));
        ins.add(new IntInsnNode(Opcodes.BIPUSH, 16));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 9));
        ins.add(new IntInsnNode(Opcodes.BIPUSH, 24));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 10));
        ins.add(new IntInsnNode(Opcodes.BIPUSH, 28));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 11));
        ins.add(new IntInsnNode(Opcodes.BIPUSH, 32));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 12));
        ins.add(new JumpInsnNode(Opcodes.GOTO, lAfterOffsets));

        ins.add(lNonEntity);
        ins.add(new FrameNode(Opcodes.F_NEW, entryLocals.length, entryLocals, 0, new Object[] {}));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 5));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VF, "getVertexSize", "()I", false));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 6));
        emitOffset(ins, "Position", 7);
        emitOffset(ins, "Color", 8);
        emitOffset(ins, "UV0", 9);
        emitOffset(ins, "UV1", 10);
        emitOffset(ins, "UV2", 11);
        emitOffset(ins, "Normal", 12);

        ins.add(lAfterOffsets);
        ins.add(new FrameNode(Opcodes.F_NEW, offsetLocals.length, offsetLocals, 0, new Object[] {}));

        // oldCount = this.count; newCount = oldCount + count;
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new FieldInsnNode(Opcodes.GETFIELD, REC, "count", "I"));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 13));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 13));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 4));
        ins.add(new InsnNode(Opcodes.IADD));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 14));

        // if (newCount > this.color.length) grow all 6 arrays to Math.max(this.color.length * 2, newCount)
        ins.add(new VarInsnNode(Opcodes.ILOAD, 14));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new FieldInsnNode(Opcodes.GETFIELD, REC, "color", "[I"));
        ins.add(new InsnNode(Opcodes.ARRAYLENGTH));
        ins.add(new JumpInsnNode(Opcodes.IF_ICMPLE, lNoGrow));

        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new FieldInsnNode(Opcodes.GETFIELD, REC, "color", "[I"));
        ins.add(new InsnNode(Opcodes.ARRAYLENGTH));
        ins.add(new InsnNode(Opcodes.ICONST_2));
        ins.add(new InsnNode(Opcodes.IMUL));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 14));
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 15));
        emitGrow(ins, "pos", "[F", 3, 15);
        emitGrow(ins, "uv", "[F", 2, 15);
        emitGrow(ins, "normal", "[F", 3, 15);
        emitGrow(ins, "color", "[I", 1, 15);
        emitGrow(ins, "overlay", "[I", 1, 15);
        emitGrow(ins, "light", "[I", 1, 15);

        ins.add(lNoGrow);
        ins.add(new FrameNode(Opcodes.F_NEW, capLocals.length, capLocals, 0, new Object[] {}));

        // this.count = newCount;
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 14));
        ins.add(new FieldInsnNode(Opcodes.PUTFIELD, REC, "count", "I"));

        // Cache array refs into locals 15..20
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new FieldInsnNode(Opcodes.GETFIELD, REC, "pos", "[F"));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 15));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new FieldInsnNode(Opcodes.GETFIELD, REC, "uv", "[F"));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 16));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new FieldInsnNode(Opcodes.GETFIELD, REC, "normal", "[F"));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 17));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new FieldInsnNode(Opcodes.GETFIELD, REC, "color", "[I"));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 18));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new FieldInsnNode(Opcodes.GETFIELD, REC, "overlay", "[I"));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 19));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new FieldInsnNode(Opcodes.GETFIELD, REC, "light", "[I"));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 20));

        // v=0, idx=oldCount, posIdx=oldCount*3, uvIdx=oldCount*2, vptr=ptr, strideL=stride
        ins.add(new InsnNode(Opcodes.ICONST_0));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 21));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 13));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 22));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 13));
        ins.add(new InsnNode(Opcodes.ICONST_3));
        ins.add(new InsnNode(Opcodes.IMUL));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 23));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 13));
        ins.add(new InsnNode(Opcodes.ICONST_2));
        ins.add(new InsnNode(Opcodes.IMUL));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 24));
        ins.add(new VarInsnNode(Opcodes.LLOAD, 2));
        ins.add(new VarInsnNode(Opcodes.LSTORE, 25));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 6));
        ins.add(new InsnNode(Opcodes.I2L));
        ins.add(new VarInsnNode(Opcodes.LSTORE, 27));

        // WAIT: emitAddr/emitFloatStore/emitShortPair expect vptr=23, p=27, r/u=29, g/v=30, b=31, a=32!
        // Re-map helper slots cleanly via local method constants? No, just overwrite emit* to use vptr=25, p=29, u=31, v=32, b=33, a=34!
        // Let's keep them completely consistent below (we patch emit* right inside this script).
        ins.add(lLoop);
        ins.add(new FrameNode(Opcodes.F_NEW, cleanLoopLocals.length, cleanLoopLocals, 0, new Object[] {}));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 21));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 4));
        ins.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));

        // Position -> pos[posIdx..posIdx+2]
        ins.add(new VarInsnNode(Opcodes.ILOAD, 7));
        ins.add(new JumpInsnNode(Opcodes.IFLT, lPosElse));
        emitAddrAt(ins, 25, 7, 29);
        emitFloatAt(ins, 15, 23, 0, 29, 0L);
        emitFloatAt(ins, 15, 23, 1, 29, 4L);
        emitFloatAt(ins, 15, 23, 2, 29, 8L);
        ins.add(new JumpInsnNode(Opcodes.GOTO, lPosEnd));
        ins.add(lPosElse);
        ins.add(new FrameNode(Opcodes.F_NEW, cleanLoopLocals.length, cleanLoopLocals, 0, new Object[] {}));
        emitFloatConst(ins, 15, 23, 0, Opcodes.FCONST_0);
        emitFloatConst(ins, 15, 23, 1, Opcodes.FCONST_0);
        emitFloatConst(ins, 15, 23, 2, Opcodes.FCONST_0);
        ins.add(lPosEnd);
        ins.add(new FrameNode(Opcodes.F_NEW, cleanLoopLocals.length, cleanLoopLocals, 0, new Object[] {}));

        // UV0 -> uv[uvIdx..uvIdx+1]
        ins.add(new VarInsnNode(Opcodes.ILOAD, 9));
        ins.add(new JumpInsnNode(Opcodes.IFLT, lUv0Else));
        emitAddrAt(ins, 25, 9, 29);
        emitFloatAt(ins, 16, 24, 0, 29, 0L);
        emitFloatAt(ins, 16, 24, 1, 29, 4L);
        ins.add(new JumpInsnNode(Opcodes.GOTO, lUv0End));
        ins.add(lUv0Else);
        ins.add(new FrameNode(Opcodes.F_NEW, cleanLoopLocals.length, cleanLoopLocals, 0, new Object[] {}));
        emitFloatConst(ins, 16, 24, 0, Opcodes.FCONST_0);
        emitFloatConst(ins, 16, 24, 1, Opcodes.FCONST_0);
        ins.add(lUv0End);
        ins.add(new FrameNode(Opcodes.F_NEW, cleanLoopLocals.length, cleanLoopLocals, 0, new Object[] {}));

        // Normal -> normal[posIdx..posIdx+2], default (0, 1, 0)
        ins.add(new VarInsnNode(Opcodes.ILOAD, 12));
        ins.add(new JumpInsnNode(Opcodes.IFLT, lNrmElse));
        emitAddrAt(ins, 25, 12, 29);
        emitNormalAt(ins, 17, 23, 0, 29, 0L);
        emitNormalAt(ins, 17, 23, 1, 29, 1L);
        emitNormalAt(ins, 17, 23, 2, 29, 2L);
        ins.add(new JumpInsnNode(Opcodes.GOTO, lNrmEnd));
        ins.add(lNrmElse);
        ins.add(new FrameNode(Opcodes.F_NEW, cleanLoopLocals.length, cleanLoopLocals, 0, new Object[] {}));
        emitFloatConst(ins, 17, 23, 0, Opcodes.FCONST_0);
        emitFloatConst(ins, 17, 23, 1, Opcodes.FCONST_1);
        emitFloatConst(ins, 17, 23, 2, Opcodes.FCONST_0);
        ins.add(lNrmEnd);
        ins.add(new FrameNode(Opcodes.F_NEW, cleanLoopLocals.length, cleanLoopLocals, 0, new Object[] {}));

        // Color -> color[idx]: endian-independent RGBA -> ARGB, default -1
        ins.add(new VarInsnNode(Opcodes.ILOAD, 8));
        ins.add(new JumpInsnNode(Opcodes.IFLT, lColElse));
        emitAddrAt(ins, 25, 8, 29);
        for (int c = 0; c < 4; c++) {
            ins.add(new VarInsnNode(Opcodes.LLOAD, 29));
            if (c == 1) {
                ins.add(new InsnNode(Opcodes.LCONST_1));
                ins.add(new InsnNode(Opcodes.LADD));
            } else if (c > 1) {
                ins.add(new LdcInsnNode((long) c));
                ins.add(new InsnNode(Opcodes.LADD));
            }
            ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MEM, "memGetByte", "(J)B", false));
            ins.add(new IntInsnNode(Opcodes.SIPUSH, 255));
            ins.add(new InsnNode(Opcodes.IAND));
            ins.add(new VarInsnNode(Opcodes.ISTORE, 31 + c));
        }
        ins.add(new VarInsnNode(Opcodes.ALOAD, 18));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 22));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 34));
        ins.add(new IntInsnNode(Opcodes.BIPUSH, 24));
        ins.add(new InsnNode(Opcodes.ISHL));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 31));
        ins.add(new IntInsnNode(Opcodes.BIPUSH, 16));
        ins.add(new InsnNode(Opcodes.ISHL));
        ins.add(new InsnNode(Opcodes.IOR));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 32));
        ins.add(new IntInsnNode(Opcodes.BIPUSH, 8));
        ins.add(new InsnNode(Opcodes.ISHL));
        ins.add(new InsnNode(Opcodes.IOR));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 33));
        ins.add(new InsnNode(Opcodes.IOR));
        ins.add(new InsnNode(Opcodes.IASTORE));
        ins.add(new JumpInsnNode(Opcodes.GOTO, lColEnd));
        ins.add(lColElse);
        ins.add(new FrameNode(Opcodes.F_NEW, cleanLoopLocals.length, cleanLoopLocals, 0, new Object[] {}));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 18));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 22));
        ins.add(new InsnNode(Opcodes.ICONST_M1));
        ins.add(new InsnNode(Opcodes.IASTORE));
        ins.add(lColEnd);
        ins.add(new FrameNode(Opcodes.F_NEW, cleanLoopLocals.length, cleanLoopLocals, 0, new Object[] {}));

        // UV1 -> overlay[idx], default OverlayTexture.NO_OVERLAY
        emitShortPairAt(ins, 10, 19, 22, 25, 29, 31, true, lUv1Else, lUv1End, cleanLoopLocals);
        // UV2 -> light[idx], default 0
        emitShortPairAt(ins, 11, 20, 22, 25, 29, 31, false, lUv2Else, lUv2End, cleanLoopLocals);

        // v++; idx++; posIdx += 3; uvIdx += 2; vptr += strideL;
        ins.add(new IincInsnNode(21, 1));
        ins.add(new IincInsnNode(22, 1));
        ins.add(new IincInsnNode(23, 3));
        ins.add(new IincInsnNode(24, 2));
        ins.add(new VarInsnNode(Opcodes.LLOAD, 25));
        ins.add(new VarInsnNode(Opcodes.LLOAD, 27));
        ins.add(new InsnNode(Opcodes.LADD));
        ins.add(new VarInsnNode(Opcodes.LSTORE, 25));
        ins.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        ins.add(lDone);
        ins.add(new FrameNode(Opcodes.F_NEW, cleanLoopLocals.length, cleanLoopLocals, 0, new Object[] {}));
        ins.add(new InsnNode(Opcodes.RETURN));
        return m;
    }

    static void emitAddrAt(InsnList ins, int vptrSlot, int offsetSlot, int pSlot) {
        ins.add(new VarInsnNode(Opcodes.LLOAD, vptrSlot));
        ins.add(new VarInsnNode(Opcodes.ILOAD, offsetSlot));
        ins.add(new InsnNode(Opcodes.I2L));
        ins.add(new InsnNode(Opcodes.LADD));
        ins.add(new VarInsnNode(Opcodes.LSTORE, pSlot));
    }

    static void emitFloatAt(InsnList ins, int arrSlot, int idxSlot, int deltaIdx, int pSlot, long byteOff) {
        ins.add(new VarInsnNode(Opcodes.ALOAD, arrSlot));
        ins.add(new VarInsnNode(Opcodes.ILOAD, idxSlot));
        if (deltaIdx != 0) {
            ins.add(new IntInsnNode(Opcodes.BIPUSH, deltaIdx));
            ins.add(new InsnNode(Opcodes.IADD));
        }
        ins.add(new VarInsnNode(Opcodes.LLOAD, pSlot));
        if (byteOff != 0L) {
            ins.add(new LdcInsnNode(byteOff));
            ins.add(new InsnNode(Opcodes.LADD));
        }
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MEM, "memGetFloat", "(J)F", false));
        ins.add(new InsnNode(Opcodes.FASTORE));
    }

    static void emitNormalAt(InsnList ins, int arrSlot, int idxSlot, int deltaIdx, int pSlot, long byteOff) {
        ins.add(new VarInsnNode(Opcodes.ALOAD, arrSlot));
        ins.add(new VarInsnNode(Opcodes.ILOAD, idxSlot));
        if (deltaIdx != 0) {
            ins.add(new IntInsnNode(Opcodes.BIPUSH, deltaIdx));
            ins.add(new InsnNode(Opcodes.IADD));
        }
        ins.add(new VarInsnNode(Opcodes.LLOAD, pSlot));
        if (byteOff != 0L) {
            ins.add(new LdcInsnNode(byteOff));
            ins.add(new InsnNode(Opcodes.LADD));
        }
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MEM, "memGetByte", "(J)B", false));
        ins.add(new InsnNode(Opcodes.I2F));
        ins.add(new LdcInsnNode(127.0f));
        ins.add(new InsnNode(Opcodes.FDIV));
        ins.add(new InsnNode(Opcodes.FASTORE));
    }

    static void emitShortPairAt(InsnList ins, int offsetSlot, int arrSlot, int idxSlot, int vptrSlot, int pSlot,
                                int tmpSlot, boolean defaultOverlay, LabelNode lElse, LabelNode lEnd, Object[] loopLocals) {
        ins.add(new VarInsnNode(Opcodes.ILOAD, offsetSlot));
        ins.add(new JumpInsnNode(Opcodes.IFLT, lElse));
        emitAddrAt(ins, vptrSlot, offsetSlot, pSlot);
        ins.add(new VarInsnNode(Opcodes.LLOAD, pSlot));
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MEM, "memGetShort", "(J)S", false));
        ins.add(new LdcInsnNode(65535));
        ins.add(new InsnNode(Opcodes.IAND));
        ins.add(new VarInsnNode(Opcodes.ISTORE, tmpSlot));
        ins.add(new VarInsnNode(Opcodes.LLOAD, pSlot));
        ins.add(new LdcInsnNode(2L));
        ins.add(new InsnNode(Opcodes.LADD));
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MEM, "memGetShort", "(J)S", false));
        ins.add(new LdcInsnNode(65535));
        ins.add(new InsnNode(Opcodes.IAND));
        ins.add(new VarInsnNode(Opcodes.ISTORE, tmpSlot + 1));
        ins.add(new VarInsnNode(Opcodes.ALOAD, arrSlot));
        ins.add(new VarInsnNode(Opcodes.ILOAD, idxSlot));
        ins.add(new VarInsnNode(Opcodes.ILOAD, tmpSlot + 1));
        ins.add(new IntInsnNode(Opcodes.BIPUSH, 16));
        ins.add(new InsnNode(Opcodes.ISHL));
        ins.add(new VarInsnNode(Opcodes.ILOAD, tmpSlot));
        ins.add(new InsnNode(Opcodes.IOR));
        ins.add(new InsnNode(Opcodes.IASTORE));
        ins.add(new JumpInsnNode(Opcodes.GOTO, lEnd));
        ins.add(lElse);
        ins.add(new FrameNode(Opcodes.F_NEW, loopLocals.length, loopLocals, 0, new Object[] {}));
        ins.add(new VarInsnNode(Opcodes.ALOAD, arrSlot));
        ins.add(new VarInsnNode(Opcodes.ILOAD, idxSlot));
        if (defaultOverlay) {
            ins.add(new FieldInsnNode(Opcodes.GETSTATIC, OVERLAY, "NO_OVERLAY", "I"));
        } else {
            ins.add(new InsnNode(Opcodes.ICONST_0));
        }
        ins.add(new InsnNode(Opcodes.IASTORE));
        ins.add(lEnd);
        ins.add(new FrameNode(Opcodes.F_NEW, loopLocals.length, loopLocals, 0, new Object[] {}));
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        byte[] orig = Files.readAllBytes(Path.of(args[1]));
        ClassNode cn = new ClassNode();
        new ClassReader(orig).accept(cn, 0);

        boolean hasIface = cn.interfaces.contains(VBW);
        boolean hasIntr = hasMethod(cn, INTRINSICS_NAME, INTRINSICS_DESC);
        boolean hasOff = hasMethod(cn, OFFSET_HELPER, OFFSET_HELPER_DESC);
        boolean hasPush = hasMethod(cn, PUSH_NAME, PUSH_DESC);
        if (hasIface && hasIntr && hasOff && hasPush) {
            verify(orig);
            System.out.println("ALREADY_PATCHED");
            return;
        }
        if ("check".equals(mode)) {
            System.out.println("UNPATCHED");
            System.exit(1);
        }
        if (!hasIface) cn.interfaces.add(VBW);
        if (!hasIntr) cn.methods.add(buildCanUseIntrinsics());
        if (!hasOff) cn.methods.add(buildOffsetHelper());
        if (!hasPush) cn.methods.add(buildSodiumPush());

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] patched = cw.toByteArray();
        verify(patched);
        Files.write(Path.of(args[2]), patched);
        System.out.println("PATCHED");
    }
}
"""


def resolve_jar(arg: Path) -> Path | None:
    if arg.is_file():
        return arg
    if arg.is_dir():
        cand = arg / TARGET_JAR
        return cand if cand.is_file() else None
    return None


def rewrite_jar(jar_path: Path, entry_name: str, new_bytes: bytes) -> None:
    tmp = jar_path.with_name(jar_path.name + ".tmp")
    if tmp.exists():
        tmp.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
            for info in zin.infolist():
                if is_signature_entry(info.filename):
                    continue
                data = new_bytes if info.filename == entry_name else zin.read(info.filename)
                out_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                out_info.external_attr = info.external_attr
                out_info.internal_attr = info.internal_attr
                out_info.create_system = info.create_system
                out_info.comment = info.comment
                out_info.extra = info.extra
                out_info.compress_type = zipfile.ZIP_STORED if (info.is_dir() or info.compress_type == zipfile.ZIP_STORED) else zipfile.ZIP_DEFLATED
                zout.writestr(out_info, data)
        verify_zip_integrity(tmp)
        atomic_replace(tmp, jar_path)
    except BaseException:
        if tmp.exists():
            tmp.unlink()
        raise


def run_patch(jar_path: Path, apply: bool, asm_dir: str | None) -> int:
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath(asm_dir)
    with tempfile.TemporaryDirectory() as td:
        tdp = Path(td)
        src = tdp / "PatchAlexsMobsVbw.java"
        cls_in = tdp / "in.class"
        cls_out = tdp / "out.class"
        src.write_text(JAVA_SRC, encoding="utf-8")
        with zipfile.ZipFile(jar_path, "r") as zf:
            if TARGET_ENTRY not in zf.namelist():
                print(f"ERROR: missing {TARGET_ENTRY} in {jar_path}", file=sys.stderr)
                return 2
            cls_in.write_bytes(zf.read(TARGET_ENTRY))
        c = subprocess.run([javac, "-cp", asm_cp, str(src)], capture_output=True, text=True)
        if c.returncode != 0:
            print(f"ERROR: javac failed:\n{c.stderr}", file=sys.stderr)
            return 2
        mode = "apply" if apply else "check"
        cp = f"{asm_cp};{tdp}" if sys.platform == "win32" else f"{asm_cp}:{tdp}"
        r = subprocess.run([java, "-cp", cp, "PatchAlexsMobsVbw", mode, str(cls_in), str(cls_out)], capture_output=True, text=True)
        out = r.stdout.strip()
        if r.returncode == 0:
            if apply and out == "PATCHED":
                rewrite_jar(jar_path, TARGET_ENTRY, cls_out.read_bytes())
                print(f"APPLIED: {jar_path.name}")
            else:
                print(f"OK: {jar_path.name} ({out})")
            return 0
        if not apply and r.returncode == 1 and out == "UNPATCHED":
            print(f"UNPATCHED: {jar_path.name}")
            return 1
        print(f"ERROR: patcher exit {r.returncode}: {out} {r.stderr.strip()}", file=sys.stderr)
        return 2


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = parser.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    parser.add_argument("target", type=Path)
    parser.add_argument("--asm-dir", default=None)
    args = parser.parse_args()
    jar = resolve_jar(args.target)
    if jar is None:
        print(f"ERROR: target JAR not found: {args.target}", file=sys.stderr)
        return 2
    return run_patch(jar, args.apply, args.asm_dir)


if __name__ == "__main__":
    raise SystemExit(main())
