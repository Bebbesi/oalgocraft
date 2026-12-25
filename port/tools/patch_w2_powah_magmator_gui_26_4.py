#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Powah-26.4.0-alpha.jar.

Fixes vertical/horizontal gauge and Magmator fluid-plane overflow when a tank or
energy buffer holds more than its reported capacity (or capacity <= 0):

1. `owmii/powah/lib/client/util/Draw`:
   - `gaugeV(..., int width, int height, int capacity, int amount, int color)`:
     guards `width <= 0 || height <= 0 || capacity <= 0 || amount <= 0` and
     clamps the filled pixel height to `[0, height]` via `oalgo$clampGaugeHeight`
     (computed in `double` precision) before tiling 16x16 sprites with scissor.
     Previously `filled = (int)((float)amount / (float)capacity * (float)height)`
     had no clamp, so an overfilled tank (e.g. `10200..40000 mB` in a `4000 mB`
     Magmator tank) rendered stacked fluid tiles straight out the top of the screen.
   - `gaugeH(..., int width, int height, int u, int v, long capacity, long stored)`:
     guards `width <= 0 || height <= 0 || capacity <= 0L || stored <= 0L` and
     clamps the filled pixel width to `[0, width]` via `oalgo$clampGaugeWidth`
     before calling `GuiGraphicsExtractor.blit`.

2. `owmii/powah/client/render/tile/MagmatorRenderer`:
   - `extractRenderState(...)`: replaces the unclamped
     `amount * 0.45f / capacity` calculation with `oalgo$computeFill(amount, capacity)`,
     clamping the fluid plane offset to `[0.0f, 0.45f]` and returning `0.0f` when
     `capacity <= 0` or `amount <= 0` (prevents floating lava above the block and
     avoids `Infinity`/`NaN`).

Uses OW2 ASM 9.x (`ClassReader.EXPAND_FRAMES`, explicit `F_NEW` frames,
`ClassWriter.COMPUTE_MAXS` — never `COMPUTE_FRAMES` — plus `CheckClassAdapter`
and `BasicVerifier`). Preserves nested JARs (`ZIP_STORED`), entry ordering, dates,
and attributes.

Usage:
  python port/tools/patch_w2_powah_magmator_gui_26_4.py --check <jar_or_mods_dir>
  python port/tools/patch_w2_powah_magmator_gui_26_4.py --apply <jar_or_mods_dir>
  python port/tools/patch_w2_powah_magmator_gui_26_4.py --self-test <jar>

Exit codes:
  0  patched / already patched / self-test passed
  1  unpatched (--check)
  2  error / missing target / invalid jar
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

from jar_tools import (
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    rewrite_jar_atomic,
    sha256_file,
    verify_zip_integrity,
)

JAR_NAME = "Powah-26.4.0-alpha.jar"
DRAW_CLASS = "owmii/powah/lib/client/util/Draw.class"
MAGMATOR_RENDERER_CLASS = "owmii/powah/client/render/tile/MagmatorRenderer.class"
TARGET_CLASSES = (DRAW_CLASS, MAGMATOR_RENDERER_CLASS)

JAVA_SRC = r"""
import java.io.*;
import java.lang.reflect.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public class PatchPowahMagmatorGui {
    static final String DRAW = "owmii/powah/lib/client/util/Draw";
    static final String MAG_REND = "owmii/powah/client/render/tile/MagmatorRenderer";
    static final String MAG_STATE = "owmii/powah/client/render/tile/MagmatorRendererState";
    static final String TANK = "owmii/powah/lib/logistics/fluid/Tank";
    static final String GUI = "net/minecraft/client/gui/GuiGraphicsExtractor";
    static final String PIPELINE = "net/minecraft/client/gui/GuiPipeline";
    static final String SPRITE = "net/minecraft/client/renderer/texture/TextureAtlasSprite";
    static final String ID = "net/minecraft/resources/Identifier";

    static final String GAUGE_V_DESC =
        "(L" + GUI + ";L" + PIPELINE + ";L" + SPRITE + ";IIIIIII)V";
    static final String GAUGE_H_DESC =
        "(L" + GUI + ";L" + ID + ";IIIIIIJJ)V";
    static final String EXTRACT_DESC =
        "(Lowmii/powah/block/magmator/MagmatorBlockEntity;L" + MAG_STATE
        + ";FLnet/minecraft/world/phys/Vec3;"
        + "Lnet/minecraft/client/renderer/feature/ModelFeatureRenderer$CrumblingOverlay;)V";

    static final String CLAMP_H_NAME = "oalgo$clampGaugeHeight";
    static final String CLAMP_H_DESC = "(III)I";
    static final String CLAMP_W_NAME = "oalgo$clampGaugeWidth";
    static final String CLAMP_W_DESC = "(JJI)I";
    static final String COMPUTE_FILL_NAME = "oalgo$computeFill";
    static final String COMPUTE_FILL_DESC = "(II)F";

    static ClassNode readCn(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        return null;
    }

    static byte[] writeAndVerify(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        ClassNode checkCn = new ClassNode();
        new ClassReader(out).accept(new CheckClassAdapter(checkCn, false), ClassReader.EXPAND_FRAMES);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : checkCn.methods) {
            if (mn.instructions == null || mn.instructions.size() == 0) continue;
            try {
                analyzer.analyze(checkCn.name, mn);
            } catch (AnalyzerException ex) {
                throw new IllegalStateException(
                    "VERIFY_FAIL " + checkCn.name + "#" + mn.name + mn.desc
                    + " maxStack=" + mn.maxStack + " maxLocals=" + mn.maxLocals
                    + " insn=" + mn.instructions.indexOf(ex.node) + "/" + mn.instructions.size()
                    + ": " + ex.getMessage(), ex);
            }
        }
        return out;
    }

    static boolean isDrawPatched(ClassNode cn) {
        return findMethod(cn, CLAMP_H_NAME, CLAMP_H_DESC) != null
            && findMethod(cn, CLAMP_W_NAME, CLAMP_W_DESC) != null;
    }

    static boolean isRendererPatched(ClassNode cn) {
        return findMethod(cn, COMPUTE_FILL_NAME, COMPUTE_FILL_DESC) != null;
    }

    static MethodNode buildClampGaugeHeight() {
        MethodNode mn = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            CLAMP_H_NAME, CLAMP_H_DESC, null, null);
        InsnList il = mn.instructions;
        LabelNode retZero = new LabelNode();
        LabelNode retHeight = new LabelNode();
        LabelNode checkUpper = new LabelNode();
        LabelNode retComputed = new LabelNode();

        // params: 0=amount, 1=capacity, 2=height; local 3=h
        // if (capacity <= 0 || amount <= 0 || height <= 0) return 0;
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFLE, retZero));
        il.add(new VarInsnNode(Opcodes.ILOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFLE, retZero));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFLE, retZero));

        // if (amount >= capacity) return height;
        il.add(new VarInsnNode(Opcodes.ILOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, retHeight));

        // int h = (int) ((double) amount / (double) capacity * (double) height);
        il.add(new VarInsnNode(Opcodes.ILOAD, 0));
        il.add(new InsnNode(Opcodes.I2D));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new InsnNode(Opcodes.I2D));
        il.add(new InsnNode(Opcodes.DDIV));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new InsnNode(Opcodes.I2D));
        il.add(new InsnNode(Opcodes.DMUL));
        il.add(new InsnNode(Opcodes.D2I));
        il.add(new VarInsnNode(Opcodes.ISTORE, 3));

        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFGT, checkUpper));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(checkUpper);
        il.add(new FrameNode(Opcodes.F_NEW, 4,
            new Object[]{Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER},
            0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPLE, retComputed));
        il.add(retHeight);
        il.add(new FrameNode(Opcodes.F_NEW, 3,
            new Object[]{Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER},
            0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(retComputed);
        il.add(new FrameNode(Opcodes.F_NEW, 4,
            new Object[]{Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER},
            0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(retZero);
        il.add(new FrameNode(Opcodes.F_NEW, 3,
            new Object[]{Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER},
            0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        return mn;
    }

    static MethodNode buildClampGaugeWidth() {
        MethodNode mn = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            CLAMP_W_NAME, CLAMP_W_DESC, null, null);
        InsnList il = mn.instructions;
        LabelNode retZero = new LabelNode();
        LabelNode retWidth = new LabelNode();
        LabelNode checkUpper = new LabelNode();
        LabelNode retComputed = new LabelNode();

        // params: 0..1=stored(J), 2..3=capacity(J), 4=width(I); local 5=w(I)
        il.add(new VarInsnNode(Opcodes.LLOAD, 2));
        il.add(new InsnNode(Opcodes.LCONST_0));
        il.add(new InsnNode(Opcodes.LCMP));
        il.add(new JumpInsnNode(Opcodes.IFLE, retZero));
        il.add(new VarInsnNode(Opcodes.LLOAD, 0));
        il.add(new InsnNode(Opcodes.LCONST_0));
        il.add(new InsnNode(Opcodes.LCMP));
        il.add(new JumpInsnNode(Opcodes.IFLE, retZero));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IFLE, retZero));

        // if (stored >= capacity) return width;
        il.add(new VarInsnNode(Opcodes.LLOAD, 0));
        il.add(new VarInsnNode(Opcodes.LLOAD, 2));
        il.add(new InsnNode(Opcodes.LCMP));
        il.add(new JumpInsnNode(Opcodes.IFGE, retWidth));

        // int w = (int) ((double) stored / (double) capacity * (double) width);
        il.add(new VarInsnNode(Opcodes.LLOAD, 0));
        il.add(new InsnNode(Opcodes.L2D));
        il.add(new VarInsnNode(Opcodes.LLOAD, 2));
        il.add(new InsnNode(Opcodes.L2D));
        il.add(new InsnNode(Opcodes.DDIV));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new InsnNode(Opcodes.I2D));
        il.add(new InsnNode(Opcodes.DMUL));
        il.add(new InsnNode(Opcodes.D2I));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5));

        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IFGT, checkUpper));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(checkUpper);
        il.add(new FrameNode(Opcodes.F_NEW, 4,
            new Object[]{Opcodes.LONG, Opcodes.LONG, Opcodes.INTEGER, Opcodes.INTEGER},
            0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPLE, retComputed));
        il.add(retWidth);
        il.add(new FrameNode(Opcodes.F_NEW, 3,
            new Object[]{Opcodes.LONG, Opcodes.LONG, Opcodes.INTEGER},
            0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(retComputed);
        il.add(new FrameNode(Opcodes.F_NEW, 4,
            new Object[]{Opcodes.LONG, Opcodes.LONG, Opcodes.INTEGER, Opcodes.INTEGER},
            0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(retZero);
        il.add(new FrameNode(Opcodes.F_NEW, 3,
            new Object[]{Opcodes.LONG, Opcodes.LONG, Opcodes.INTEGER},
            0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        return mn;
    }

    static MethodNode buildComputeFill() {
        MethodNode mn = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            COMPUTE_FILL_NAME, COMPUTE_FILL_DESC, null, null);
        InsnList il = mn.instructions;
        LabelNode retZero = new LabelNode();
        LabelNode retMax = new LabelNode();
        LabelNode checkHi = new LabelNode();
        LabelNode retVal = new LabelNode();

        // params: 0=amount, 1=capacity; local 2=ratio(F)
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFLE, retZero));
        il.add(new VarInsnNode(Opcodes.ILOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFLE, retZero));
        il.add(new VarInsnNode(Opcodes.ILOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, retMax));

        il.add(new VarInsnNode(Opcodes.ILOAD, 0));
        il.add(new InsnNode(Opcodes.I2D));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new InsnNode(Opcodes.I2D));
        il.add(new InsnNode(Opcodes.DDIV));
        il.add(new InsnNode(Opcodes.D2F));
        il.add(new VarInsnNode(Opcodes.FSTORE, 2));

        il.add(new VarInsnNode(Opcodes.FLOAD, 2));
        il.add(new InsnNode(Opcodes.FCONST_0));
        il.add(new InsnNode(Opcodes.FCMPL));
        il.add(new JumpInsnNode(Opcodes.IFGT, checkHi));
        il.add(new InsnNode(Opcodes.FCONST_0));
        il.add(new InsnNode(Opcodes.FRETURN));

        il.add(checkHi);
        il.add(new FrameNode(Opcodes.F_NEW, 3,
            new Object[]{Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.FLOAT},
            0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.FLOAD, 2));
        il.add(new InsnNode(Opcodes.FCONST_1));
        il.add(new InsnNode(Opcodes.FCMPG));
        il.add(new JumpInsnNode(Opcodes.IFLT, retVal));

        il.add(retMax);
        il.add(new FrameNode(Opcodes.F_NEW, 2,
            new Object[]{Opcodes.INTEGER, Opcodes.INTEGER},
            0, new Object[]{}));
        il.add(new LdcInsnNode(0.45f));
        il.add(new InsnNode(Opcodes.FRETURN));

        il.add(retVal);
        il.add(new FrameNode(Opcodes.F_NEW, 3,
            new Object[]{Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.FLOAT},
            0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.FLOAD, 2));
        il.add(new LdcInsnNode(0.45f));
        il.add(new InsnNode(Opcodes.FMUL));
        il.add(new InsnNode(Opcodes.FRETURN));

        il.add(retZero);
        il.add(new FrameNode(Opcodes.F_NEW, 2,
            new Object[]{Opcodes.INTEGER, Opcodes.INTEGER},
            0, new Object[]{}));
        il.add(new InsnNode(Opcodes.FCONST_0));
        il.add(new InsnNode(Opcodes.FRETURN));
        return mn;
    }

    static boolean patchDraw(ClassNode cn) {
        MethodNode gaugeV = findMethod(cn, "gaugeV", GAUGE_V_DESC);
        MethodNode gaugeH = findMethod(cn, "gaugeH", GAUGE_H_DESC);
        if (gaugeV == null || gaugeH == null) {
            throw new IllegalStateException("Missing Draw.gaugeV or Draw.gaugeH in " + cn.name);
        }
        // Verify referenced GuiGraphicsExtractor / GuiPipeline APIs match original bytecode.
        boolean hasScissor = false, hasBlitSprite = false, hasBlit = false, hasPipelineField = false;
        for (AbstractInsnNode ins = gaugeV.instructions.getFirst(); ins != null; ins = ins.getNext()) {
            if (ins instanceof MethodInsnNode mi && mi.owner.equals(GUI)) {
                if (mi.name.equals("enableScissor") && mi.desc.equals("(IIII)V")) hasScissor = true;
                if (mi.name.equals("blitSprite") && mi.desc.equals("(L" + PIPELINE + ";L" + SPRITE + ";IIIII)V")) {
                    hasBlitSprite = true;
                }
            }
        }
        for (AbstractInsnNode ins = gaugeH.instructions.getFirst(); ins != null; ins = ins.getNext()) {
            if (ins instanceof MethodInsnNode mi && mi.owner.equals(GUI)
                && mi.name.equals("blit")
                && mi.desc.equals("(L" + PIPELINE + ";L" + ID + ";IIFFIIIIIII)V")) {
                hasBlit = true;
            }
            if (ins instanceof FieldInsnNode fi && fi.owner.equals(PIPELINE)
                && fi.name.equals("TEXTURED") && fi.desc.equals("L" + PIPELINE + ";")) {
                hasPipelineField = true;
            }
        }
        if (!hasScissor || !hasBlitSprite || !hasBlit || !hasPipelineField) {
            throw new IllegalStateException(
                "PRECONDITION_FAIL Draw anchors: scissor=" + hasScissor
                + " blitSprite=" + hasBlitSprite + " blit=" + hasBlit
                + " pipeline=" + hasPipelineField);
        }

        // Rewrite gaugeV body with clamped filled height.
        gaugeV.instructions.clear();
        gaugeV.tryCatchBlocks.clear();
        gaugeV.localVariables = null;
        InsnList vl = gaugeV.instructions;
        LabelNode vDone = new LabelNode();
        LabelNode vLoop = new LabelNode();
        LabelNode vFullTile = new LabelNode();
        LabelNode vHaveTile = new LabelNode();
        LabelNode vNext = new LabelNode();

        // params: 0=gui,1=pipeline,2=sprite,3=x,4=y,5=width,6=height,7=capacity,8=amount,9=color
        // locals: 10=filled, 11=fullTiles, 12=rem, 13=i, 14=tileH, 15=tileY, 16=cropTop
        vl.add(new VarInsnNode(Opcodes.ILOAD, 8));
        vl.add(new VarInsnNode(Opcodes.ILOAD, 7));
        vl.add(new VarInsnNode(Opcodes.ILOAD, 6));
        vl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, DRAW, CLAMP_H_NAME, CLAMP_H_DESC, false));
        vl.add(new VarInsnNode(Opcodes.ISTORE, 10));
        vl.add(new VarInsnNode(Opcodes.ILOAD, 10));
        vl.add(new JumpInsnNode(Opcodes.IFLE, vDone));

        vl.add(new VarInsnNode(Opcodes.ILOAD, 10));
        vl.add(new IntInsnNode(Opcodes.BIPUSH, 16));
        vl.add(new InsnNode(Opcodes.IDIV));
        vl.add(new VarInsnNode(Opcodes.ISTORE, 11));
        vl.add(new VarInsnNode(Opcodes.ILOAD, 10));
        vl.add(new VarInsnNode(Opcodes.ILOAD, 11));
        vl.add(new IntInsnNode(Opcodes.BIPUSH, 16));
        vl.add(new InsnNode(Opcodes.IMUL));
        vl.add(new InsnNode(Opcodes.ISUB));
        vl.add(new VarInsnNode(Opcodes.ISTORE, 12));
        vl.add(new InsnNode(Opcodes.ICONST_0));
        vl.add(new VarInsnNode(Opcodes.ISTORE, 13));

        Object[] vLoopFrame = {
            GUI, PIPELINE, SPRITE,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER
        };
        vl.add(vLoop);
        vl.add(new FrameNode(Opcodes.F_NEW, vLoopFrame.length, vLoopFrame, 0, new Object[]{}));
        vl.add(new VarInsnNode(Opcodes.ILOAD, 13));
        vl.add(new VarInsnNode(Opcodes.ILOAD, 11));
        vl.add(new JumpInsnNode(Opcodes.IF_ICMPGT, vDone));

        vl.add(new VarInsnNode(Opcodes.ILOAD, 13));
        vl.add(new VarInsnNode(Opcodes.ILOAD, 11));
        vl.add(new JumpInsnNode(Opcodes.IF_ICMPNE, vFullTile));
        vl.add(new VarInsnNode(Opcodes.ILOAD, 12));
        vl.add(new VarInsnNode(Opcodes.ISTORE, 14));
        vl.add(new JumpInsnNode(Opcodes.GOTO, vHaveTile));
        vl.add(vFullTile);
        vl.add(new FrameNode(Opcodes.F_NEW, vLoopFrame.length, vLoopFrame, 0, new Object[]{}));
        vl.add(new IntInsnNode(Opcodes.BIPUSH, 16));
        vl.add(new VarInsnNode(Opcodes.ISTORE, 14));
        vl.add(vHaveTile);
        Object[] vLoopFrameWithTileH = Arrays.copyOf(vLoopFrame, vLoopFrame.length + 1);
        vLoopFrameWithTileH[vLoopFrame.length] = Opcodes.INTEGER;
        vl.add(new FrameNode(Opcodes.F_NEW, vLoopFrameWithTileH.length, vLoopFrameWithTileH, 0, new Object[]{}));

        // tileY = y - (i + 1) * 16 + height
        vl.add(new VarInsnNode(Opcodes.ILOAD, 4));
        vl.add(new VarInsnNode(Opcodes.ILOAD, 13));
        vl.add(new InsnNode(Opcodes.ICONST_1));
        vl.add(new InsnNode(Opcodes.IADD));
        vl.add(new IntInsnNode(Opcodes.BIPUSH, 16));
        vl.add(new InsnNode(Opcodes.IMUL));
        vl.add(new InsnNode(Opcodes.ISUB));
        vl.add(new VarInsnNode(Opcodes.ILOAD, 6));
        vl.add(new InsnNode(Opcodes.IADD));
        vl.add(new VarInsnNode(Opcodes.ISTORE, 15));

        vl.add(new VarInsnNode(Opcodes.ILOAD, 14));
        vl.add(new JumpInsnNode(Opcodes.IFLE, vNext));

        vl.add(new IntInsnNode(Opcodes.BIPUSH, 16));
        vl.add(new VarInsnNode(Opcodes.ILOAD, 14));
        vl.add(new InsnNode(Opcodes.ISUB));
        vl.add(new VarInsnNode(Opcodes.ISTORE, 16));

        // gui.enableScissor(x, tileY + cropTop, x + width, tileY + 16);
        vl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        vl.add(new VarInsnNode(Opcodes.ILOAD, 3));
        vl.add(new VarInsnNode(Opcodes.ILOAD, 15));
        vl.add(new VarInsnNode(Opcodes.ILOAD, 16));
        vl.add(new InsnNode(Opcodes.IADD));
        vl.add(new VarInsnNode(Opcodes.ILOAD, 3));
        vl.add(new VarInsnNode(Opcodes.ILOAD, 5));
        vl.add(new InsnNode(Opcodes.IADD));
        vl.add(new VarInsnNode(Opcodes.ILOAD, 15));
        vl.add(new IntInsnNode(Opcodes.BIPUSH, 16));
        vl.add(new InsnNode(Opcodes.IADD));
        vl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GUI, "enableScissor", "(IIII)V", false));

        // gui.blitSprite(pipeline, sprite, x, tileY, 16, 16, color);
        vl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        vl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        vl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        vl.add(new VarInsnNode(Opcodes.ILOAD, 3));
        vl.add(new VarInsnNode(Opcodes.ILOAD, 15));
        vl.add(new IntInsnNode(Opcodes.BIPUSH, 16));
        vl.add(new IntInsnNode(Opcodes.BIPUSH, 16));
        vl.add(new VarInsnNode(Opcodes.ILOAD, 9));
        vl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GUI, "blitSprite",
            "(L" + PIPELINE + ";L" + SPRITE + ";IIIII)V", false));

        // gui.disableScissor();
        vl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        vl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GUI, "disableScissor", "()V", false));

        vl.add(vNext);
        vl.add(new FrameNode(Opcodes.F_NEW, vLoopFrame.length, vLoopFrame, 0, new Object[]{}));
        vl.add(new IincInsnNode(13, 1));
        vl.add(new JumpInsnNode(Opcodes.GOTO, vLoop));

        vl.add(vDone);
        vl.add(new FrameNode(Opcodes.F_NEW, 11,
            Arrays.copyOf(vLoopFrame, 11), 0, new Object[]{}));
        vl.add(new InsnNode(Opcodes.RETURN));

        // Rewrite gaugeH body with clamped filled width.
        gaugeH.instructions.clear();
        gaugeH.tryCatchBlocks.clear();
        gaugeH.localVariables = null;
        InsnList hl = gaugeH.instructions;
        LabelNode hDone = new LabelNode();

        // params: 0=gui,1=loc,2=x,3=y,4=width,5=height,6=u,7=v,8..9=capacity(J),10..11=stored(J)
        // local 12=drawW
        hl.add(new VarInsnNode(Opcodes.ILOAD, 5));
        hl.add(new JumpInsnNode(Opcodes.IFLE, hDone));
        hl.add(new VarInsnNode(Opcodes.LLOAD, 10));
        hl.add(new VarInsnNode(Opcodes.LLOAD, 8));
        hl.add(new VarInsnNode(Opcodes.ILOAD, 4));
        hl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, DRAW, CLAMP_W_NAME, CLAMP_W_DESC, false));
        hl.add(new VarInsnNode(Opcodes.ISTORE, 12));
        hl.add(new VarInsnNode(Opcodes.ILOAD, 12));
        hl.add(new JumpInsnNode(Opcodes.IFLE, hDone));

        hl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hl.add(new FieldInsnNode(Opcodes.GETSTATIC, PIPELINE, "TEXTURED", "L" + PIPELINE + ";"));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hl.add(new VarInsnNode(Opcodes.ILOAD, 2));
        hl.add(new VarInsnNode(Opcodes.ILOAD, 3));
        hl.add(new VarInsnNode(Opcodes.ILOAD, 6));
        hl.add(new InsnNode(Opcodes.I2F));
        hl.add(new VarInsnNode(Opcodes.ILOAD, 7));
        hl.add(new InsnNode(Opcodes.I2F));
        hl.add(new VarInsnNode(Opcodes.ILOAD, 12));
        hl.add(new VarInsnNode(Opcodes.ILOAD, 5));
        hl.add(new VarInsnNode(Opcodes.ILOAD, 12));
        hl.add(new VarInsnNode(Opcodes.ILOAD, 5));
        hl.add(new IntInsnNode(Opcodes.SIPUSH, 256));
        hl.add(new IntInsnNode(Opcodes.SIPUSH, 256));
        hl.add(new InsnNode(Opcodes.ICONST_M1));
        hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, GUI, "blit",
            "(L" + PIPELINE + ";L" + ID + ";IIFFIIIIIII)V", false));

        hl.add(hDone);
        hl.add(new FrameNode(Opcodes.F_NEW, 10,
            new Object[]{GUI, ID, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                         Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.LONG, Opcodes.LONG},
            0, new Object[]{}));
        hl.add(new InsnNode(Opcodes.RETURN));

        cn.methods.add(buildClampGaugeHeight());
        cn.methods.add(buildClampGaugeWidth());
        return true;
    }

    static boolean patchMagmatorRenderer(ClassNode cn) {
        MethodNode mn = findMethod(cn, "extractRenderState", EXTRACT_DESC);
        if (mn == null) {
            throw new IllegalStateException("Missing MagmatorRenderer.extractRenderState in " + cn.name);
        }
        // Match exact bytecode window:
        //   I2F
        //   LDC 0.45f
        //   FMUL
        //   ALOAD <tankLocal>
        //   INVOKEVIRTUAL Tank.getCapacity()I
        //   I2F
        //   FDIV
        //   PUTFIELD MagmatorRendererState.fill:F
        AbstractInsnNode[] insns = mn.instructions.toArray();
        int matchIdx = -1;
        for (int i = 0; i <= insns.length - 8; i++) {
            if (insns[i].getOpcode() == Opcodes.I2F
                && insns[i + 1] instanceof LdcInsnNode ldc
                && ldc.cst instanceof Float f && Math.abs(f - 0.45f) < 1e-6f
                && insns[i + 2].getOpcode() == Opcodes.FMUL
                && insns[i + 3] instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD
                && insns[i + 4] instanceof MethodInsnNode mi
                && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                && mi.owner.equals(TANK) && mi.name.equals("getCapacity") && mi.desc.equals("()I")
                && insns[i + 5].getOpcode() == Opcodes.I2F
                && insns[i + 6].getOpcode() == Opcodes.FDIV
                && insns[i + 7] instanceof FieldInsnNode fi
                && fi.getOpcode() == Opcodes.PUTFIELD
                && fi.owner.equals(MAG_STATE) && fi.name.equals("fill") && fi.desc.equals("F")) {
                if (matchIdx != -1) {
                    throw new IllegalStateException("Multiple fill anchors in " + cn.name);
                }
                matchIdx = i;
            }
        }
        if (matchIdx == -1) {
            throw new IllegalStateException("PRECONDITION_FAIL fill anchor missing in " + cn.name);
        }
        int tankLocal = ((VarInsnNode) insns[matchIdx + 3]).var;
        AbstractInsnNode insertBefore = insns[matchIdx];
        InsnList repl = new InsnList();
        repl.add(new VarInsnNode(Opcodes.ALOAD, tankLocal));
        repl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TANK, "getCapacity", "()I", false));
        repl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MAG_REND, COMPUTE_FILL_NAME, COMPUTE_FILL_DESC, false));
        mn.instructions.insertBefore(insertBefore, repl);
        for (int k = 0; k < 7; k++) {
            mn.instructions.remove(insns[matchIdx + k]);
        }
        cn.methods.add(buildComputeFill());
        return true;
    }

    static void runRuntimeClampTest(byte[] drawBytes, byte[] rendBytes) throws Exception {
        // Copy only the three pure static helper methods into a standalone class extending Object
        // so we execute the exact emitted bytecode without requiring Minecraft classes on classpath.
        ClassNode drawCn = readCn(drawBytes);
        ClassNode rendCn = readCn(rendBytes);
        ClassNode stub = new ClassNode();
        stub.visit(Opcodes.V21, Opcodes.ACC_PUBLIC, "PowahClampStub", null, "java/lang/Object", null);
        MethodNode mH = findMethod(drawCn, CLAMP_H_NAME, CLAMP_H_DESC);
        MethodNode mW = findMethod(drawCn, CLAMP_W_NAME, CLAMP_W_DESC);
        MethodNode mF = findMethod(rendCn, COMPUTE_FILL_NAME, COMPUTE_FILL_DESC);
        if (mH == null || mW == null || mF == null) throw new IllegalStateException("Missing helper(s)");
        for (MethodNode m : new MethodNode[]{mH, mW, mF}) {
            MethodNode copy = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, m.name, m.desc, null, null);
            m.accept(copy);
            copy.access = Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC;
            stub.methods.add(copy);
        }
        byte[] stubBytes = writeAndVerify(stub);
        ClassLoader cl = new ClassLoader(PatchPowahMagmatorGui.class.getClassLoader()) {
            Class<?> def() { return defineClass("PowahClampStub", stubBytes, 0, stubBytes.length); }
        };
        Class<?> cls = (Class<?>) cl.getClass().getDeclaredMethod("def").invoke(cl);
        Method ch = cls.getMethod(CLAMP_H_NAME, int.class, int.class, int.class);
        Method cw = cls.getMethod(CLAMP_W_NAME, long.class, long.class, int.class);
        Method cf = cls.getMethod(COMPUTE_FILL_NAME, int.class, int.class);

        // clampGaugeHeight(amount, capacity, height)
        int[][] hCases = {
            {40000, 4000, 65, 65},
            {10200, 4000, 65, 65},
            {4000, 4000, 65, 65},
            {2000, 4000, 65, 32},
            {3999, 4000, 65, 64},
            {0, 4000, 65, 0},
            {-500, 4000, 65, 0},
            {1000, 0, 65, 0},
            {1000, -10, 65, 0},
            {4000, 4000, 0, 0},
            {4000, 4000, -10, 0},
            {Integer.MAX_VALUE, 1, 65, 65},
        };
        for (int[] c : hCases) {
            int got = (int) ch.invoke(null, c[0], c[1], c[2]);
            if (got != c[3]) throw new AssertionError("clampH " + Arrays.toString(c) + " got " + got);
        }

        // clampGaugeWidth(stored, capacity, width)
        long[][] wCases = {
            {50000L, 4000L, 72L, 72L},
            {4000L, 4000L, 72L, 72L},
            {2000L, 4000L, 72L, 36L},
            {0L, 4000L, 72L, 0L},
            {-1L, 4000L, 72L, 0L},
            {100L, 0L, 72L, 0L},
            {100L, 4000L, 0L, 0L},
            {Long.MAX_VALUE, Long.MAX_VALUE - 1L, 72L, 72L},
        };
        for (long[] c : wCases) {
            int got = (int) cw.invoke(null, c[0], c[1], (int) c[2]);
            if (got != (int) c[3]) throw new AssertionError("clampW " + Arrays.toString(c) + " got " + got);
        }

        // computeFill(amount, capacity)
        float[][] fCases = {
            {40000f, 4000f, 0.45f},
            {10200f, 4000f, 0.45f},
            {4000f, 4000f, 0.45f},
            {2000f, 4000f, 0.225f},
            {0f, 4000f, 0.0f},
            {-100f, 4000f, 0.0f},
            {100f, 0f, 0.0f},
            {0f, 0f, 0.0f},
            {100f, -50f, 0.0f},
        };
        for (float[] c : fCases) {
            float got = (float) cf.invoke(null, (int) c[0], (int) c[1]);
            if (Float.isNaN(got) || Float.isInfinite(got) || Math.abs(got - c[2]) > 1e-6f) {
                throw new AssertionError("computeFill " + Arrays.toString(c) + " got " + got);
            }
        }
        System.out.println("RT_CLAMP_TEST=PASS cases=" + (hCases.length + wCases.length + fCases.length));
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        if ("--check".equals(mode)) {
            ClassNode draw = readCn(Files.readAllBytes(Path.of(args[1])));
            ClassNode rend = readCn(Files.readAllBytes(Path.of(args[2])));
            boolean dOk = isDrawPatched(draw);
            boolean rOk = isRendererPatched(rend);
            System.out.println("Draw=" + (dOk ? "PATCHED" : "UNPATCHED")
                + " MagmatorRenderer=" + (rOk ? "PATCHED" : "UNPATCHED"));
            System.exit((dOk && rOk) ? 0 : 1);
        }
        if ("--apply".equals(mode)) {
            Path drawIn = Path.of(args[1]);
            Path rendIn = Path.of(args[2]);
            Path drawOut = Path.of(args[3]);
            Path rendOut = Path.of(args[4]);
            ClassNode draw = readCn(Files.readAllBytes(drawIn));
            ClassNode rend = readCn(Files.readAllBytes(rendIn));
            boolean changed = false;
            if (!isDrawPatched(draw)) {
                patchDraw(draw);
                Files.write(drawOut, writeAndVerify(draw));
                changed = true;
            } else {
                Files.write(drawOut, Files.readAllBytes(drawIn));
            }
            if (!isRendererPatched(rend)) {
                patchMagmatorRenderer(rend);
                Files.write(rendOut, writeAndVerify(rend));
                changed = true;
            } else {
                Files.write(rendOut, Files.readAllBytes(rendIn));
            }
            System.out.println("CHANGED=" + changed);
            return;
        }
        if ("--rt-test".equals(mode)) {
            runRuntimeClampTest(Files.readAllBytes(Path.of(args[1])), Files.readAllBytes(Path.of(args[2])));
            return;
        }
        throw new IllegalArgumentException("Unknown mode: " + mode);
    }
}
"""


def compile_helper(tmp: Path) -> str:
    asm_cp = find_asm_classpath()
    javac, _ = find_java_tools()
    src = tmp / "PatchPowahMagmatorGui.java"
    src.write_text(JAVA_SRC, encoding="utf-8")
    subprocess.run([javac, "-cp", asm_cp, "-d", str(tmp), str(src)], check=True)
    return str(tmp) + os.pathsep + asm_cp


def resolve_jar(target: str) -> Path:
    p = Path(target)
    if p.is_dir():
        return p / JAR_NAME
    return p


def validate_jar_has_targets(jar_path: Path) -> None:
    if not jar_path.is_file():
        raise FileNotFoundError(f"JAR not found: {jar_path}")
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for rel in TARGET_CLASSES:
            if rel not in names:
                raise KeyError(f"Missing target class {rel} in {jar_path.name}")


def verify_nested_jars(jar_path: Path) -> list[str]:
    bad: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        for info in zf.infolist():
            if info.filename.endswith(".jar"):
                if info.compress_type != zipfile.ZIP_STORED:
                    bad.append(f"{info.filename}:not_stored")
                    continue
                data = zf.read(info.filename)
                import io

                try:
                    with zipfile.ZipFile(io.BytesIO(data), "r") as nzf:
                        if nzf.testzip() is not None:
                            bad.append(f"{info.filename}:corrupt")
                except zipfile.BadZipFile:
                    bad.append(f"{info.filename}:bad_zip")
    return bad


def check_jar(jar_path: Path, cp: str, java_exe: str, tmp: Path) -> int:
    validate_jar_has_targets(jar_path)
    draw_f = tmp / "chk_draw.class"
    rend_f = tmp / "chk_rend.class"
    with zipfile.ZipFile(jar_path, "r") as zf:
        draw_f.write_bytes(zf.read(DRAW_CLASS))
        rend_f.write_bytes(zf.read(MAGMATOR_RENDERER_CLASS))
    r = subprocess.run([java_exe, "-cp", cp, "PatchPowahMagmatorGui", "--check", str(draw_f), str(rend_f)])
    return r.returncode


def apply_jar(jar_path: Path, cp: str, java_exe: str, tmp: Path) -> bool:
    validate_jar_has_targets(jar_path)
    draw_in = tmp / "in_draw.class"
    rend_in = tmp / "in_rend.class"
    draw_out = tmp / "out_draw.class"
    rend_out = tmp / "out_rend.class"
    with zipfile.ZipFile(jar_path, "r") as zf:
        draw_in.write_bytes(zf.read(DRAW_CLASS))
        rend_in.write_bytes(zf.read(MAGMATOR_RENDERER_CLASS))
    res = subprocess.run(
        [java_exe, "-cp", cp, "PatchPowahMagmatorGui", "--apply",
         str(draw_in), str(rend_in), str(draw_out), str(rend_out)],
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
    )
    print(res.stdout.strip())
    if "CHANGED=false" in res.stdout:
        return False
    replacements = {
        DRAW_CLASS: draw_out.read_bytes(),
        MAGMATOR_RENDERER_CLASS: rend_out.read_bytes(),
    }
    with zipfile.ZipFile(jar_path, "r") as zf:
        sigs = [n for n in zf.namelist() if is_signature_entry(n)]
    if sigs:
        tmp_jar = jar_path.with_name(jar_path.name + ".tmp")
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            tmp_jar, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
        ) as zout:
            for info in zin.infolist():
                if is_signature_entry(info.filename):
                    continue
                data = replacements.get(info.filename, zin.read(info.filename))
                out_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                out_info.external_attr = info.external_attr
                out_info.internal_attr = info.internal_attr
                out_info.create_system = info.create_system
                out_info.comment = info.comment
                out_info.extra = info.extra
                out_info.compress_type = (
                    zipfile.ZIP_STORED if (info.is_dir() or info.compress_type == zipfile.ZIP_STORED)
                    else zipfile.ZIP_DEFLATED
                )
                zout.writestr(out_info, data)
        os.replace(tmp_jar, jar_path)
    else:
        rewrite_jar_atomic(jar_path, replacements)
    verify_zip_integrity(jar_path)
    return True


def self_test(src_jar: Path) -> int:
    if not src_jar.is_file():
        print(f"ERROR: JAR not found: {src_jar}", file=sys.stderr)
        return 2
    _, java_exe = find_java_tools()
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        cp = compile_helper(tmp)

        copy1 = tmp / "copy1.jar"
        copy2 = tmp / "copy2.jar"
        neg = tmp / "neg.jar"
        shutil.copy2(src_jar, copy1)
        shutil.copy2(src_jar, copy2)
        with zipfile.ZipFile(neg, "w") as zf:
            zf.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")

        rc_pre = check_jar(copy1, cp, java_exe, tmp)
        if rc_pre not in (0, 1):
            print(f"FAIL: unexpected pre-check rc={rc_pre}", file=sys.stderr)
            return 2

        apply_jar(copy1, cp, java_exe, tmp)
        sha1 = sha256_file(copy1)
        rc_post = check_jar(copy1, cp, java_exe, tmp)
        if rc_post != 0:
            print(f"FAIL: post-check rc={rc_post}", file=sys.stderr)
            return 2

        # Idempotency check
        changed_again = apply_jar(copy1, cp, java_exe, tmp)
        sha_idem = sha256_file(copy1)
        idem = (not changed_again) and (sha1 == sha_idem)

        # Determinism check
        apply_jar(copy2, cp, java_exe, tmp)
        sha2 = sha256_file(copy2)
        det = (sha1 == sha2)

        # Negative test (jar missing target classes must exit 2)
        neg_rc = subprocess.run(
            [sys.executable, str(Path(__file__).resolve()), "--check", str(neg)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        ).returncode

        # ZIP & nested JAR integrity check
        verify_zip_integrity(copy1)
        bad_jij = verify_nested_jars(copy1)

        # Execute emitted clamp helper bytecode on JVM
        draw_p = tmp / "rt_draw.class"
        rend_p = tmp / "rt_rend.class"
        with zipfile.ZipFile(copy1, "r") as zf:
            draw_p.write_bytes(zf.read(DRAW_CLASS))
            rend_p.write_bytes(zf.read(MAGMATOR_RENDERER_CLASS))
        rt = subprocess.run(
            [java_exe, "-cp", cp, "PatchPowahMagmatorGui", "--rt-test", str(draw_p), str(rend_p)],
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
        )
        print(rt.stdout.strip())
        print(f"SELF_TEST pre={rc_pre} post={rc_post} IDEM={idem} DET={det} NEG_RC={neg_rc} BAD_JIJ={bad_jij} SHA={sha1}")
        if not (idem and det and neg_rc == 2 and not bad_jij):
            return 2
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    ap.add_argument("target", help="Path to Powah-26.4.0-alpha.jar or mods directory")
    args = ap.parse_args()

    jar_path = resolve_jar(args.target)
    try:
        if args.self_test:
            return self_test(jar_path)
        validate_jar_has_targets(jar_path)
        _, java_exe = find_java_tools()
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            cp = compile_helper(tmp)
            if args.check:
                return check_jar(jar_path, cp, java_exe, tmp)
            apply_jar(jar_path, cp, java_exe, tmp)
            return 0
    except (FileNotFoundError, KeyError, zipfile.BadZipFile) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    except subprocess.CalledProcessError as exc:
        print(f"ERROR: Java tool failed: {exc}", file=sys.stderr)
        if exc.stdout:
            print(exc.stdout, file=sys.stderr)
        if exc.stderr:
            print(exc.stderr, file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
