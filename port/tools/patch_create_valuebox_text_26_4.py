#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Create-Suite-26.4.jar (MC 26.4).

Fixes overlapping / garbled / smeared Create ValueBox text (Brass Funnel filter slot
count numbers, Speed Controller RPM, Brass Diode scroll values, and all other
ValueBox / CreateFontHelper world text) under MC 26.4 Vulkan + Reverse-Z + OIT:

Root cause in `com/simibubi/create/foundation/render/CreateFontHelper`:
1. `drawInBatch8xOutline` rendered BOTH the 8x outline (`Font.prepare8xTextOutline`)
   and the foreground glyph (`Font.prepareText`) using `CreateFontHelper$3`, which
   hardcoded `Font.DisplayMode.NORMAL` for both passes at the exact same Z = 0 plane.
   In vanilla MC 26.4 (`TextFeatureRenderer.renderText`), the 8x outline uses
   `Font.DisplayMode.NORMAL` (`DepthStencilState.DEFAULT`) while the foreground text
   uses `Font.DisplayMode.POLYGON_OFFSET` (`DepthStencilState(GEQ, true, 1.0f, 10.0f)`)
   so positive depth bias pulls the foreground glyph cleanly in front of the 8x outline
   in Vulkan reverse-Z. Without `POLYGON_OFFSET`, the 8 dark-gray (`0xFF333333`) outline
   quads depth-fight with and occlude the white (`0xFFEDEDED`) foreground glyph.
2. All `CreateFontHelper` methods emitted glyph vertices directly into
   `MultiBufferSource.getBuffer(RenderTypes.textGrayscale(...))`, routing through
   `DefaultSuperRenderTypeBuffer` -> `CreateSubmitNodeBufferSource` ->
   `SubmitNodeCollection.submitCustomGeometry(...)`. Because `RenderTypes.text*` has
   `hasBlending() == true` and `supportsOit() == true`, `submitCustomGeometry` puts it
   into `oitTranslucent` whenever Improved Transparency (Vulkan OIT) is enabled. In MC
   26.4 `RenderPipelines.lambda$text$0`, OIT stages skip `lambda$text$1` (dropping
   polygon offset completely) and accumulate all 8 dark-gray outline quads + 1 white
   foreground quad coplanarly into the OIT depth bins, averaging them into a smeared
   gray blob. By contrast, vanilla `SubmitNodeCollector.submitText(...)` routes opaque
   world text (`alpha == 255 && bgAlpha == 0 && RenderSystem.isRenderingLevel`) into the
   non-OIT `solid` phase and executes `TextFeatureRenderer.renderText` with `NORMAL` +
   `POLYGON_OFFSET` (matching vanilla glowing signs).
3. `drawInBatch` overloads did not normalize legacy 24-bit RGB colors (`0x00RRGGBB` ->
   `0xFFRRGGBB`), causing `TextValueBox` override colors such as `BrassDiodeScrollSlot`
   (`0x00592424`) and `DyeHelper` colors to have `alpha == 0` and be discarded by
   `text.fsh` (`if (color.a < 0.1) discard;`).

Fix:
- In `CreateFontHelper`:
  - Add `oalgo$normalizeColor(int)` (`(c & 0xFF000000) == 0 ? (c | 0xFF000000) : c`).
  - Add `oalgo$trySubmitText(...)` which delegates to `buffer.getCollector().submitText(...)`
    using a `PoseStack` initialized from `pose` whenever a `SubmitNodeCollector` is active.
  - Update `drawInBatch8xOutline` to normalize foreground & non-zero outline alpha,
    delegate to `oalgo$trySubmitText(...)` when a collector is active, and in the
    direct-buffer fallback path use `CreateFontHelper$1` with `Font.DisplayMode.NORMAL`
    for `prepare8xTextOutline` and `Font.DisplayMode.POLYGON_OFFSET` for foreground text.
  - Update `drawInBatch(Font, FormattedCharSequence, ...)` and
    `drawInBatch(Font, String, ...)` to normalize 24-bit RGB color alpha and delegate to
    `oalgo$trySubmitText(...)` when `font == Minecraft.getInstance().font` (and for
    `String`, when non-bidirectional without legacy `§` codes) with safe fallback to
    `Font.prepareText(...)`.
- Uses OW2 ASM 9.x with `ClassReader.accept(cn, 0)` + `ClassWriter(cr, COMPUTE_MAXS)`
  ONLY, explicit compressed `FrameNode`s, `CheckClassAdapter` + `BasicVerifier` +
  duplicate member verification, deterministic ZIP timestamps `(1980, 1, 1, 0, 0, 0)`,
  `ZIP_STORED` on `META-INF/jarjar/*.jar`, and strips `.SF/.RSA/.DSA/.EC`.

Usage:
  python -B port/tools/patch_create_valuebox_text_26_4.py --check <jar_or_dir>
  python -B port/tools/patch_create_valuebox_text_26_4.py --apply <jar_or_dir>
  python -B port/tools/patch_create_valuebox_text_26_4.py --self-test <jar_or_dir>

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
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import (
    atomic_replace,
    find_asm_paths,
    find_java_tool,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
)

JAR_NAME = "Create-Suite-26.4.jar"
TARGET_CLASS = "com/simibubi/create/foundation/render/CreateFontHelper.class"
FIXED_ZIP_TIME = (1980, 1, 1, 0, 0, 0)

JAVA_PATCHER = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public final class PatchCreateValueBoxText {
    private static final String HELPER = "com/simibubi/create/foundation/render/CreateFontHelper";
    private static final String HELPER_V1 = "com/simibubi/create/foundation/render/CreateFontHelper$1";
    private static final String HELPER_V2 = "com/simibubi/create/foundation/render/CreateFontHelper$2";
    private static final String MBS = "com/simibubi/create/foundation/render/MultiBufferSource";
    private static final String MINECRAFT = "net/minecraft/client/Minecraft";
    private static final String FONT = "net/minecraft/client/gui/Font";
    private static final String DISPLAY_MODE = "net/minecraft/client/gui/Font$DisplayMode";
    private static final String PREPARED_TEXT = "net/minecraft/client/gui/Font$PreparedText";
    private static final String GLYPH_VISITOR = "net/minecraft/client/gui/Font$GlyphVisitor";
    private static final String FCS = "net/minecraft/util/FormattedCharSequence";
    private static final String STYLE = "net/minecraft/network/chat/Style";
    private static final String MATRIX4F = "org/joml/Matrix4f";
    private static final String MATRIX4FC = "org/joml/Matrix4fc";
    private static final String POSE_STACK = "com/mojang/blaze3d/vertex/PoseStack";
    private static final String POSE = "com/mojang/blaze3d/vertex/PoseStack$Pose";
    private static final String COLLECTOR = "net/minecraft/client/renderer/SubmitNodeCollector";

    private static final String MARKER_FIELD = "oalgo$valueboxTextFix";
    private static final String NORM_NAME = "oalgo$normalizeColor";
    private static final String NORM_DESC = "(I)I";
    private static final String TRY_SUBMIT_NAME = "oalgo$trySubmitText";
    private static final String TRY_SUBMIT_DESC =
            "(L" + MBS + ";L" + MATRIX4F + ";FFL" + FCS + ";ZL" + DISPLAY_MODE + ";IIII)Z";

    private static final String DRAW_FCS_DESC =
            "(L" + FONT + ";L" + FCS + ";FFIZL" + MATRIX4F + ";L" + MBS + ";L" + DISPLAY_MODE + ";II)I";
    private static final String DRAW_STR_DESC =
            "(L" + FONT + ";Ljava/lang/String;FFIZL" + MATRIX4F + ";L" + MBS + ";L" + DISPLAY_MODE + ";II)I";
    private static final String DRAW_8X_DESC =
            "(L" + FCS + ";FFIIL" + MATRIX4F + ";L" + MBS + ";I)V";
    private static final String VISITOR_INIT_DESC =
            "(L" + MBS + ";L" + DISPLAY_MODE + ";L" + MATRIX4F + ";I)V";
    private static final String SUBMIT_TEXT_DESC =
            "(L" + POSE_STACK + ";FFL" + FCS + ";ZL" + DISPLAY_MODE + ";IIII)V";

    private static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) {
                return true;
            }
        }
        return false;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) {
                return mn;
            }
        }
        throw new IllegalStateException("Missing method " + name + desc + " in " + cn.name);
    }

    private static boolean hasField(ClassNode cn, String name, String desc) {
        for (FieldNode fn : cn.fields) {
            if (fn.name.equals(name) && fn.desc.equals(desc)) {
                return true;
            }
        }
        return false;
    }

    private static boolean callsMethod(MethodNode mn, int opcode, String owner, String name, String desc) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m
                    && m.getOpcode() == opcode
                    && m.owner.equals(owner)
                    && m.name.equals(name)
                    && m.desc.equals(desc)) {
                return true;
            }
        }
        return false;
    }

    private static boolean usesField(MethodNode mn, int opcode, String owner, String name, String desc) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode f
                    && f.getOpcode() == opcode
                    && f.owner.equals(owner)
                    && f.name.equals(name)
                    && f.desc.equals(desc)) {
                return true;
            }
        }
        return false;
    }

    private static boolean isAlreadyPatched(ClassNode cn) {
        if (!hasField(cn, MARKER_FIELD, "Z")) {
            return false;
        }
        if (!hasMethod(cn, NORM_NAME, NORM_DESC) || !hasMethod(cn, TRY_SUBMIT_NAME, TRY_SUBMIT_DESC)) {
            return false;
        }
        MethodNode m8x = findMethod(cn, "drawInBatch8xOutline", DRAW_8X_DESC);
        MethodNode mFcs = findMethod(cn, "drawInBatch", DRAW_FCS_DESC);
        MethodNode mStr = findMethod(cn, "drawInBatch", DRAW_STR_DESC);
        return callsMethod(m8x, Opcodes.INVOKESTATIC, HELPER, TRY_SUBMIT_NAME, TRY_SUBMIT_DESC)
                && usesField(m8x, Opcodes.GETSTATIC, DISPLAY_MODE, "POLYGON_OFFSET", "L" + DISPLAY_MODE + ";")
                && callsMethod(mFcs, Opcodes.INVOKESTATIC, HELPER, TRY_SUBMIT_NAME, TRY_SUBMIT_DESC)
                && callsMethod(mStr, Opcodes.INVOKESTATIC, HELPER, TRY_SUBMIT_NAME, TRY_SUBMIT_DESC);
    }

    private static MethodNode buildNormalizeColor() {
        MethodNode mn = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                NORM_NAME, NORM_DESC, null, null);
        InsnList il = mn.instructions;
        // return color | (((color >>> 24) - 1) >> 31 << 24);
        il.add(new VarInsnNode(Opcodes.ILOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 0));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 24));
        il.add(new InsnNode(Opcodes.IUSHR));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 31));
        il.add(new InsnNode(Opcodes.ISHR));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 24));
        il.add(new InsnNode(Opcodes.ISHL));
        il.add(new InsnNode(Opcodes.IOR));
        il.add(new InsnNode(Opcodes.IRETURN));
        return mn;
    }

    private static MethodNode buildTrySubmitText() {
        MethodNode mn = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                TRY_SUBMIT_NAME, TRY_SUBMIT_DESC, null, null);
        InsnList il = mn.instructions;
        LabelNode lFalse = new LabelNode();

        // if (buffer == null || pose == null) return false;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));

        // SubmitNodeCollector collector = buffer.getCollector();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MBS, "getCollector", "()L" + COLLECTOR + ";", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 11));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));

        // PoseStack ps = new PoseStack();
        il.add(new TypeInsnNode(Opcodes.NEW, POSE_STACK));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, POSE_STACK, "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 12));

        // ps.last().pose().set(pose);
        il.add(new VarInsnNode(Opcodes.ALOAD, 12));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, POSE_STACK, "last", "()L" + POSE + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, POSE, "pose", "()L" + MATRIX4F + ";", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MATRIX4F, "set", "(L" + MATRIX4FC + ";)L" + MATRIX4F + ";", false));
        il.add(new InsnNode(Opcodes.POP));

        // collector.submitText(ps, x, y, text, dropShadow, displayMode, packedLight, color, backgroundColor, outlineColor);
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new VarInsnNode(Opcodes.ALOAD, 12));
        il.add(new VarInsnNode(Opcodes.FLOAD, 2));
        il.add(new VarInsnNode(Opcodes.FLOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, COLLECTOR, "submitText", SUBMIT_TEXT_DESC, true));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));

        // lFalse: (exact initial frame: locals 0..10, empty stack)
        il.add(lFalse);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        return mn;
    }

    private static void rewriteDrawInBatch8xOutline(MethodNode mn) {
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) {
            mn.localVariables.clear();
        }
        InsnList il = mn.instructions;
        LabelNode lOlDone = new LabelNode();
        LabelNode lRetEarly = new LabelNode();
        LabelNode lFallbackNoOl = new LabelNode();

        // if (text == null || pose == null) return;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRetEarly));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRetEarly));

        // color = oalgo$normalizeColor(color);
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, NORM_NAME, NORM_DESC, false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 3));

        // if (outlineColor != 0) outlineColor = oalgo$normalizeColor(outlineColor);
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lOlDone));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, NORM_NAME, NORM_DESC, false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4));

        il.add(lOlDone);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));

        // if (oalgo$trySubmitText(buffer, pose, x, y, text, false, DisplayMode.NORMAL, packedLight, color, 0, outlineColor)) return;
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.FLOAD, 1));
        il.add(new VarInsnNode(Opcodes.FLOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, DISPLAY_MODE, "NORMAL", "L" + DISPLAY_MODE + ";"));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, TRY_SUBMIT_NAME, TRY_SUBMIT_DESC, false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lRetEarly));

        // if (buffer == null) return;
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRetEarly));

        // Font font = Minecraft.getInstance().font;
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MINECRAFT, "getInstance", "()L" + MINECRAFT + ";", false));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, MINECRAFT, "font", "L" + FONT + ";"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));

        // if (outlineColor != 0) {
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lFallbackNoOl));

        // font.prepare8xTextOutline(text, x, y, outlineColor).visit(new CreateFontHelper$1(buffer, DisplayMode.NORMAL, pose, packedLight));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.FLOAD, 1));
        il.add(new VarInsnNode(Opcodes.FLOAD, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FONT, "prepare8xTextOutline", "(L" + FCS + ";FFI)L" + PREPARED_TEXT + ";", false));
        il.add(new TypeInsnNode(Opcodes.NEW, HELPER_V1));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, DISPLAY_MODE, "NORMAL", "L" + DISPLAY_MODE + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, HELPER_V1, "<init>", VISITOR_INIT_DESC, false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, PREPARED_TEXT, "visit", "(L" + GLYPH_VISITOR + ";)V", true));

        // font.prepareText(text, x, y, color, false, false, 0).visit(new CreateFontHelper$1(buffer, DisplayMode.POLYGON_OFFSET, pose, packedLight));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.FLOAD, 1));
        il.add(new VarInsnNode(Opcodes.FLOAD, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FONT, "prepareText", "(L" + FCS + ";FFIZZI)L" + PREPARED_TEXT + ";", false));
        il.add(new TypeInsnNode(Opcodes.NEW, HELPER_V1));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, DISPLAY_MODE, "POLYGON_OFFSET", "L" + DISPLAY_MODE + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, HELPER_V1, "<init>", VISITOR_INIT_DESC, false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, PREPARED_TEXT, "visit", "(L" + GLYPH_VISITOR + ";)V", true));
        il.add(new InsnNode(Opcodes.RETURN));

        // } else { font.prepareText(...).visit(new CreateFontHelper$1(buffer, DisplayMode.NORMAL, pose, packedLight)); }
        il.add(lFallbackNoOl);
        il.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[] { FONT }, 0, null));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.FLOAD, 1));
        il.add(new VarInsnNode(Opcodes.FLOAD, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FONT, "prepareText", "(L" + FCS + ";FFIZZI)L" + PREPARED_TEXT + ";", false));
        il.add(new TypeInsnNode(Opcodes.NEW, HELPER_V1));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, DISPLAY_MODE, "NORMAL", "L" + DISPLAY_MODE + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, HELPER_V1, "<init>", VISITOR_INIT_DESC, false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, PREPARED_TEXT, "visit", "(L" + GLYPH_VISITOR + ";)V", true));
        il.add(new InsnNode(Opcodes.RETURN));

        // lRetEarly: chop Font added at lFallbackNoOl -> back to locals 0..7
        il.add(lRetEarly);
        il.add(new FrameNode(Opcodes.F_CHOP, 1, null, 0, null));
        il.add(new InsnNode(Opcodes.RETURN));
    }

    private static void rewriteDrawInBatchFcs(MethodNode mn) {
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) {
            mn.localVariables.clear();
        }
        InsnList il = mn.instructions;
        LabelNode lFallback = new LabelNode();
        LabelNode lRet = new LabelNode();

        // color = oalgo$normalizeColor(color);
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, NORM_NAME, NORM_DESC, false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4));

        // if (font == Minecraft.getInstance().font && oalgo$trySubmitText(...)) goto lRet;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MINECRAFT, "getInstance", "()L" + MINECRAFT + ";", false));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, MINECRAFT, "font", "L" + FONT + ";"));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lFallback));

        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.FLOAD, 2));
        il.add(new VarInsnNode(Opcodes.FLOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, TRY_SUBMIT_NAME, TRY_SUBMIT_DESC, false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lRet));

        il.add(lFallback);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));

        // font.prepareText(text, x, y, color, dropShadow, false, backgroundColor).visit(new CreateFontHelper$1(buffer, displayMode, pose, packedLight));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.FLOAD, 2));
        il.add(new VarInsnNode(Opcodes.FLOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FONT, "prepareText", "(L" + FCS + ";FFIZZI)L" + PREPARED_TEXT + ";", false));
        il.add(new TypeInsnNode(Opcodes.NEW, HELPER_V1));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, HELPER_V1, "<init>", VISITOR_INIT_DESC, false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, PREPARED_TEXT, "visit", "(L" + GLYPH_VISITOR + ";)V", true));

        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        // return (int) (x + (float) font.width(text));
        il.add(new VarInsnNode(Opcodes.FLOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FONT, "width", "(L" + FCS + ";)I", false));
        il.add(new InsnNode(Opcodes.I2F));
        il.add(new InsnNode(Opcodes.FADD));
        il.add(new InsnNode(Opcodes.F2I));
        il.add(new InsnNode(Opcodes.IRETURN));
    }

    private static void rewriteDrawInBatchStr(MethodNode mn) {
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) {
            mn.localVariables.clear();
        }
        InsnList il = mn.instructions;
        LabelNode lFallback = new LabelNode();
        LabelNode lRet = new LabelNode();

        // color = oalgo$normalizeColor(color);
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, NORM_NAME, NORM_DESC, false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4));

        // if (text != null && font == Minecraft.getInstance().font && !font.isBidirectional() && text.indexOf(167) < 0 && oalgo$trySubmitText(...)) goto lRet;
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lFallback));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MINECRAFT, "getInstance", "()L" + MINECRAFT + ";", false));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, MINECRAFT, "font", "L" + FONT + ";"));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lFallback));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FONT, "isBidirectional", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lFallback));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new IntInsnNode(Opcodes.SIPUSH, 167));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "indexOf", "(I)I", false));
        il.add(new JumpInsnNode(Opcodes.IFGE, lFallback));

        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.FLOAD, 2));
        il.add(new VarInsnNode(Opcodes.FLOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, STYLE, "EMPTY", "L" + STYLE + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, FCS, "forward", "(Ljava/lang/String;L" + STYLE + ";)L" + FCS + ";", true));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, TRY_SUBMIT_NAME, TRY_SUBMIT_DESC, false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lRet));

        il.add(lFallback);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));

        // font.prepareText(text, x, y, color, dropShadow, backgroundColor).visit(new CreateFontHelper$2(buffer, displayMode, pose, packedLight));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.FLOAD, 2));
        il.add(new VarInsnNode(Opcodes.FLOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FONT, "prepareText", "(Ljava/lang/String;FFIZI)L" + PREPARED_TEXT + ";", false));
        il.add(new TypeInsnNode(Opcodes.NEW, HELPER_V2));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, HELPER_V2, "<init>", VISITOR_INIT_DESC, false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, PREPARED_TEXT, "visit", "(L" + GLYPH_VISITOR + ";)V", true));

        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        // return (int) (x + (float) font.width(text));
        il.add(new VarInsnNode(Opcodes.FLOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FONT, "width", "(Ljava/lang/String;)I", false));
        il.add(new InsnNode(Opcodes.I2F));
        il.add(new InsnNode(Opcodes.FADD));
        il.add(new InsnNode(Opcodes.F2I));
        il.add(new InsnNode(Opcodes.IRETURN));
    }

    private static void verifyOutput(byte[] bytes) throws Exception {
        int major = ((bytes[6] & 0xFF) << 8) | (bytes[7] & 0xFF);
        if (major > 69) {
            throw new IllegalStateException("Classfile major version > 69: " + major);
        }
        ClassReader cr = new ClassReader(bytes);
        CheckClassAdapter cca = new CheckClassAdapter(new ClassWriter(0), true);
        cr.accept(cca, 0);

        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        Set<String> fieldKeys = new HashSet<>();
        for (FieldNode fn : cn.fields) {
            String k = fn.name + ":" + fn.desc;
            if (!fieldKeys.add(k)) {
                throw new IllegalStateException("Duplicate field: " + k);
            }
        }
        Set<String> methodKeys = new HashSet<>();
        for (MethodNode mn : cn.methods) {
            String k = mn.name + mn.desc;
            if (!methodKeys.add(k)) {
                throw new IllegalStateException("Duplicate method: " + k);
            }
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            try {
                analyzer.analyze(cn.name, mn);
            } catch (AnalyzerException e) {
                throw new RuntimeException(
                        "BasicVerifier failed on " + cn.name + "." + k + ": " + e.getMessage(), e);
            }
        }
        if (!isAlreadyPatched(cn)) {
            throw new IllegalStateException("Post-patch verification failed on " + cn.name);
        }
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inFile = Paths.get(args[1]);
        Path outFile = Paths.get(args[2]);

        byte[] raw = Files.readAllBytes(inFile);
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        // HARD INVARIANT: cr.accept(cn, 0) + ClassWriter(cr, COMPUTE_MAXS) ONLY
        cr.accept(cn, 0);

        if (!HELPER.equals(cn.name)) {
            throw new IllegalStateException("Unexpected class: " + cn.name);
        }

        if (isAlreadyPatched(cn)) {
            if ("check".equals(mode)) {
                System.out.println("CHECK_STATUS=PATCHED");
                System.exit(0);
            }
            Files.write(outFile, raw);
            System.out.println("APPLY_STATUS=ALREADY_PATCHED");
            return;
        }

        if ("check".equals(mode)) {
            System.out.println("CHECK_STATUS=UNPATCHED");
            System.exit(1);
        }

        MethodNode m8x = findMethod(cn, "drawInBatch8xOutline", DRAW_8X_DESC);
        MethodNode mFcs = findMethod(cn, "drawInBatch", DRAW_FCS_DESC);
        MethodNode mStr = findMethod(cn, "drawInBatch", DRAW_STR_DESC);

        if (!hasField(cn, MARKER_FIELD, "Z")) {
            cn.fields.add(new FieldNode(
                    Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                    MARKER_FIELD, "Z", null, 1));
        }
        if (!hasMethod(cn, NORM_NAME, NORM_DESC)) {
            cn.methods.add(buildNormalizeColor());
        }
        if (!hasMethod(cn, TRY_SUBMIT_NAME, TRY_SUBMIT_DESC)) {
            cn.methods.add(buildTrySubmitText());
        }

        rewriteDrawInBatch8xOutline(m8x);
        rewriteDrawInBatchFcs(mFcs);
        rewriteDrawInBatchStr(mStr);

        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyOutput(out);
        Files.write(outFile, out);
        System.out.println("APPLY_STATUS=PATCHED");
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


def _compile_patcher(work: Path) -> str:
    asm_jars = find_asm_paths()
    cp = os.pathsep.join(str(p) for p in asm_jars)
    src = work / "PatchCreateValueBoxText.java"
    src.write_text(JAVA_PATCHER, encoding="utf-8")
    javac = find_java_tool("javac")
    proc = subprocess.run(
        [javac, "--release", "21", "-cp", cp, "-d", str(work), str(src)],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"javac failed:\n{proc.stdout}\n{proc.stderr}")
    return f"{work}{os.pathsep}{cp}"


def _read_target_class(jar: Path) -> bytes:
    with zipfile.ZipFile(jar, "r") as zf:
        if TARGET_CLASS not in zf.namelist():
            raise KeyError(f"{jar.name} missing required entry {TARGET_CLASS}")
        return zf.read(TARGET_CLASS)


def _rewrite_jar_deterministic(jar: Path, replacements: dict[str, bytes], work: Path) -> None:
    tmp_jar = work / (jar.name + ".oalgo_tmp")
    seen: set[str] = set()
    with zipfile.ZipFile(jar, "r") as zin, zipfile.ZipFile(
        tmp_jar, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
    ) as zout:
        for info in zin.infolist():
            name = info.filename
            if is_signature_entry(name) or name in seen:
                continue
            seen.add(name)
            low = name.lower()
            is_jij = low.startswith("meta-inf/jarjar/") and low.endswith(".jar")
            if name in replacements:
                data = replacements[name]
                zi = zipfile.ZipInfo(name, date_time=FIXED_ZIP_TIME)
                zi.compress_type = zipfile.ZIP_STORED if is_jij else zipfile.ZIP_DEFLATED
                zout.writestr(zi, data, compress_type=zi.compress_type)
            else:
                data = zin.read(name)
                zi = zipfile.ZipInfo(name, date_time=info.date_time)
                zi.external_attr = info.external_attr
                zi.internal_attr = info.internal_attr
                zi.create_system = info.create_system
                zi.comment = info.comment
                zi.extra = b""
                if info.is_dir() or is_jij or info.compress_type == zipfile.ZIP_STORED:
                    zi.compress_type = zipfile.ZIP_STORED
                    zi.file_size = len(data)
                    zi.compress_size = len(data)
                    zi.CRC = zlib.crc32(data) & 0xFFFFFFFF
                    zout.writestr(zi, data, compress_type=zipfile.ZIP_STORED)
                else:
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(zi, data, compress_type=zipfile.ZIP_DEFLATED)

    verify_zip_integrity(tmp_jar)
    atomic_replace(tmp_jar, jar)


def _check_jar(target: Path) -> int:
    try:
        jar = resolve_jar(target)
        raw = _read_target_class(jar)
    except (OSError, KeyError, zipfile.BadZipFile) as exc:
        print(f"[ERROR] {target}: {exc}", file=sys.stderr)
        return 2

    with tempfile.TemporaryDirectory(prefix="create_vbtext_chk_") as td:
        work = Path(td)
        in_cls = work / "in.class"
        out_cls = work / "out.class"
        in_cls.write_bytes(raw)
        try:
            cp = _compile_patcher(work)
        except Exception as exc:
            print(f"[ERROR] {exc}", file=sys.stderr)
            return 2
        java = find_java_tool("java")
        proc = subprocess.run(
            [java, "-cp", cp, "PatchCreateValueBoxText", "check", str(in_cls), str(out_cls)],
            capture_output=True,
            text=True,
        )
        if proc.stdout:
            print(proc.stdout.strip())
        if proc.stderr:
            print(proc.stderr.strip(), file=sys.stderr)
        return proc.returncode


def _apply_jar(target: Path) -> int:
    try:
        jar = resolve_jar(target)
    except FileNotFoundError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 2

    chk = _check_jar(jar)
    if chk == 0:
        print(f"[OK] Already patched: {jar}")
        return 0
    if chk == 2:
        return 2

    with tempfile.TemporaryDirectory(prefix="create_vbtext_app_") as td:
        work = Path(td)
        in_cls = work / "in.class"
        out_cls = work / "out.class"
        try:
            in_cls.write_bytes(_read_target_class(jar))
            cp = _compile_patcher(work)
            java = find_java_tool("java")
            proc = subprocess.run(
                [java, "-cp", cp, "PatchCreateValueBoxText", "apply", str(in_cls), str(out_cls)],
                capture_output=True,
                text=True,
            )
            if proc.stdout:
                print(proc.stdout.strip())
            if proc.returncode != 0:
                print(proc.stderr.strip(), file=sys.stderr)
                return 2

            patched_bytes = out_cls.read_bytes()
            _rewrite_jar_deterministic(jar, {TARGET_CLASS: patched_bytes}, work)
            print(f"[PATCHED] {jar} sha256={sha256_file(jar)}")
            return 0
        except Exception as exc:
            print(f"[ERROR] {exc}", file=sys.stderr)
            return 2


def _self_test(target: Path) -> int:
    try:
        jar = resolve_jar(target)
    except FileNotFoundError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 2

    with tempfile.TemporaryDirectory(prefix="create_vbtext_st_") as td:
        work = Path(td)
        bad = work / "not_a_jar.jar"
        bad.write_bytes(b"invalid")
        neg_rc = _check_jar(bad)
        if neg_rc != 2:
            print(f"[FAIL] NEG_RC={neg_rc} (expected 2)", file=sys.stderr)
            return 2

        copy1 = work / "copy1.jar"
        copy2 = work / "copy2.jar"
        shutil.copy2(jar, copy1)
        shutil.copy2(jar, copy2)

        pre_rc = _check_jar(copy1)
        if pre_rc not in (0, 1):
            print(f"[FAIL] pre_rc={pre_rc}", file=sys.stderr)
            return 2

        if _apply_jar(copy1) != 0:
            return 2
        post_rc = _check_jar(copy1)
        sha1 = sha256_file(copy1)

        if _apply_jar(copy1) != 0:
            return 2
        sha1_idem = sha256_file(copy1)

        if _apply_jar(copy2) != 0:
            return 2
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
            major = int.from_bytes(zf.read(TARGET_CLASS)[6:8], "big")

        idem = sha1 == sha1_idem
        det = sha1 == sha2
        print(
            f"SELFTEST pre={pre_rc} post={post_rc} IDEM={idem} DET={det} "
            f"NEG_RC={neg_rc} bad_zip={bad_zip} dups={dups} sigs={len(sigs)} "
            f"bad_jij={len(bad_jij)} major={major} sha={sha1[:16]}"
        )
        if (
            post_rc != 0
            or not idem
            or not det
            or bad_zip is not None
            or dups != 0
            or sigs
            or bad_jij
            or major > 69
        ):
            return 2
        return 0


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Fix Create ValueBox 8x outline & world text rendering in Create-Suite-26.4.jar (MC 26.4)"
    )
    grp = ap.add_mutually_exclusive_group(required=True)
    grp.add_argument("--check", type=Path, help="Check if jar is patched (0=yes, 1=no, 2=err)")
    grp.add_argument("--apply", type=Path, help="Apply patch atomically to jar")
    grp.add_argument("--self-test", type=Path, help="Run idempotency/determinism/negative self-test on temp copies")
    args = ap.parse_args()
    if args.check:
        return _check_jar(args.check)
    if args.apply:
        return _apply_jar(args.apply)
    return _self_test(args.self_test)


if __name__ == "__main__":
    raise SystemExit(main())
