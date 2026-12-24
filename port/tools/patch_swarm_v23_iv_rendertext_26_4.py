#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for Immersive Vehicles RenderText$FontData (#2807).

Eliminates Render-thread CPU/allocation hotspot measured in 60s active JFR (#2799: 12 samples/frame;
#2805: 20 Render-thread samples in `RenderText$FontData.renderText` -> `HashSet.add` + `getObjectFor`):
- `getObjectFor(char, ColorRGB)` performed two HashMap lookups (`createdRenderObjects.computeIfAbsent`
  + `colorMap.get(color)`) on EVERY SINGLE CHARACTER even though consecutive characters in a string
  almost always share the same font page (`c >>> 8`) and `ColorRGB`.
- `renderText(...)` called `this.activeRenderObjects.add(obj)` (`LinkedHashSet.add`) on EVERY SINGLE
  CHARACTER even when `obj` was identical to the previous character's `RenderableData`.
- `getStringWidth(String)` allocated `text.toCharArray()` on every call.

Fix (OW2 ASM 9.x, ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS + explicit FrameNodes):
1. Adds 4 private transient cache fields on `RenderText$FontData`:
   `oalgo$lastPage`, `oalgo$lastColor`, `oalgo$lastObj`, `oalgo$lastActive`.
2. Rewrites `getObjectFor(char, ColorRGB)` with a 1-entry `(page, color)` fast-path cache and direct
   `get`/`put` (no `computeIfAbsent` lambda overhead on miss).
3. Adds `private void oalgo$addActive(RenderableData)` deduplicating consecutive `activeRenderObjects.add`
   calls, resets `oalgo$lastActive = null` right after `activeRenderObjects.clear()`, and rewires both
   `activeRenderObjects.add(...)` call sites in `renderText`.
4. Rewrites `getStringWidth(String)` to iterate `text.charAt(i)` with zero `char[]` allocation.
Preserves prior `v19` `<init>` (`oalgo$loadPixels`/`oalgo$pixelAt`) patches untouched.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\missing-mods-staged\Immersive-Vehicles-26.4-24.0.0.jar")
TARGET_CLASS = "minecrafttransportsimulator/rendering/RenderText$FontData.class"
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

JAVA_HELPER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;

public class PatchIvRenderText {
    private static final String OWNER = "minecrafttransportsimulator/rendering/RenderText$FontData";
    private static final String COLOR_RGB = "minecrafttransportsimulator/baseclasses/ColorRGB";
    private static final String RENDERABLE = "minecrafttransportsimulator/rendering/RenderableData";
    private static final String VERTICES = "minecrafttransportsimulator/rendering/RenderableVertices";

    private static final String F_LAST_PAGE = "oalgo$lastPage";
    private static final String F_LAST_COLOR = "oalgo$lastColor";
    private static final String F_LAST_OBJ = "oalgo$lastObj";
    private static final String F_LAST_ACTIVE = "oalgo$lastActive";
    private static final String M_ADD_ACTIVE = "oalgo$addActive";
    private static final String M_ADD_ACTIVE_DESC = "(L" + RENDERABLE + ";)V";

    private static final String GET_OBJ_NAME = "getObjectFor";
    private static final String GET_OBJ_DESC = "(CL" + COLOR_RGB + ";)L" + RENDERABLE + ";";
    private static final String WIDTH_NAME = "getStringWidth";
    private static final String WIDTH_DESC = "(Ljava/lang/String;)F";
    private static final String RENDER_NAME = "renderText";

    private static boolean hasField(ClassNode cn, String name) {
        if (cn.fields == null) return false;
        for (FieldNode fn : cn.fields) {
            if (name.equals(fn.name)) return true;
        }
        return false;
    }

    private static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) return true;
        }
        return false;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && n.getOpcode() < 0) n = n.getNext();
        return n;
    }

    private static MethodNode buildAddActiveHelper() {
        MethodNode mn = new MethodNode(Opcodes.ACC_PRIVATE, M_ADD_ACTIVE, M_ADD_ACTIVE_DESC, null, null);
        InsnList insns = mn.instructions;
        LabelNode lDone = new LabelNode();
        // if (obj != this.oalgo$lastActive) { this.activeRenderObjects.add(obj); this.oalgo$lastActive = obj; }
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, F_LAST_ACTIVE, "L" + RENDERABLE + ";"));
        insns.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lDone));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "activeRenderObjects", "Ljava/util/Set;"));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "add", "(Ljava/lang/Object;)Z", true));
        insns.add(new InsnNode(Opcodes.POP));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new FieldInsnNode(Opcodes.PUTFIELD, OWNER, F_LAST_ACTIVE, "L" + RENDERABLE + ";"));
        insns.add(lDone);
        insns.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        insns.add(new InsnNode(Opcodes.RETURN));
        return mn;
    }

    private static InsnList buildOptimizedGetObjectFor() {
        InsnList insns = new InsnList();
        LabelNode lPageOk = new LabelNode();
        LabelNode lCacheMiss = new LabelNode();
        LabelNode lHasColorMap = new LabelNode();
        LabelNode lHasObj = new LabelNode();

        // int page = c >>> 8;
        insns.add(new VarInsnNode(Opcodes.ILOAD, 1));
        insns.add(new IntInsnNode(Opcodes.BIPUSH, 8));
        insns.add(new InsnNode(Opcodes.IUSHR));
        insns.add(new VarInsnNode(Opcodes.ISTORE, 3));

        // if (page >= this.fontLocations.length) page = 0;
        insns.add(new VarInsnNode(Opcodes.ILOAD, 3));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "fontLocations", "[Ljava/lang/String;"));
        insns.add(new InsnNode(Opcodes.ARRAYLENGTH));
        insns.add(new JumpInsnNode(Opcodes.IF_ICMPLT, lPageOk));
        insns.add(new InsnNode(Opcodes.ICONST_0));
        insns.add(new VarInsnNode(Opcodes.ISTORE, 3));

        insns.add(lPageOk);
        insns.add(new FrameNode(
            Opcodes.F_FULL,
            4,
            new Object[]{OWNER, Opcodes.INTEGER, COLOR_RGB, Opcodes.INTEGER},
            0,
            new Object[]{}
        ));

        // RenderableData cached = this.oalgo$lastObj;
        // if (cached != null && page == this.oalgo$lastPage && color == this.oalgo$lastColor) return cached;
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, F_LAST_OBJ, "L" + RENDERABLE + ";"));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 4));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 4));
        insns.add(new JumpInsnNode(Opcodes.IFNULL, lCacheMiss));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 3));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, F_LAST_PAGE, "I"));
        insns.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lCacheMiss));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, F_LAST_COLOR, "L" + COLOR_RGB + ";"));
        insns.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lCacheMiss));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 4));
        insns.add(new InsnNode(Opcodes.ARETURN));

        insns.add(lCacheMiss);
        insns.add(new FrameNode(
            Opcodes.F_FULL,
            4,
            new Object[]{OWNER, Opcodes.INTEGER, COLOR_RGB, Opcodes.INTEGER},
            0,
            new Object[]{}
        ));

        // String fontLocation = this.fontLocations[page];
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "fontLocations", "[Ljava/lang/String;"));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 3));
        insns.add(new InsnNode(Opcodes.AALOAD));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 4)); // local 4 = fontLocation

        // Map colorMap = createdRenderObjects.get(fontLocation);
        insns.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, "createdRenderObjects", "Ljava/util/Map;"));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 4));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        insns.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Map"));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 5)); // local 5 = colorMap
        insns.add(new VarInsnNode(Opcodes.ALOAD, 5));
        insns.add(new JumpInsnNode(Opcodes.IFNONNULL, lHasColorMap));

        // colorMap = new HashMap(); createdRenderObjects.put(fontLocation, colorMap);
        insns.add(new TypeInsnNode(Opcodes.NEW, "java/util/HashMap"));
        insns.add(new InsnNode(Opcodes.DUP));
        insns.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/HashMap", "<init>", "()V", false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 5));
        insns.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, "createdRenderObjects", "Ljava/util/Map;"));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 4));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 5));
        insns.add(new MethodInsnNode(
            Opcodes.INVOKEINTERFACE,
            "java/util/Map",
            "put",
            "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;",
            true
        ));
        insns.add(new InsnNode(Opcodes.POP));

        insns.add(lHasColorMap);
        insns.add(new FrameNode(
            Opcodes.F_FULL,
            6,
            new Object[]{OWNER, Opcodes.INTEGER, COLOR_RGB, Opcodes.INTEGER, "java/lang/String", "java/util/Map"},
            0,
            new Object[]{}
        ));

        // RenderableData obj = (RenderableData) colorMap.get(color);
        insns.add(new VarInsnNode(Opcodes.ALOAD, 5));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        insns.add(new TypeInsnNode(Opcodes.CHECKCAST, RENDERABLE));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 6)); // local 6 = obj
        insns.add(new VarInsnNode(Opcodes.ALOAD, 6));
        insns.add(new JumpInsnNode(Opcodes.IFNONNULL, lHasObj));

        // obj = new RenderableData(new RenderableVertices("font_block", FloatBuffer.allocate(48000), false), fontLocation);
        insns.add(new TypeInsnNode(Opcodes.NEW, RENDERABLE));
        insns.add(new InsnNode(Opcodes.DUP));
        insns.add(new TypeInsnNode(Opcodes.NEW, VERTICES));
        insns.add(new InsnNode(Opcodes.DUP));
        insns.add(new LdcInsnNode("font_block"));
        insns.add(new LdcInsnNode(48000));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/nio/FloatBuffer", "allocate", "(I)Ljava/nio/FloatBuffer;", false));
        insns.add(new InsnNode(Opcodes.ICONST_0));
        insns.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, VERTICES, "<init>", "(Ljava/lang/String;Ljava/nio/FloatBuffer;Z)V", false));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 4));
        insns.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, RENDERABLE, "<init>", "(L" + VERTICES + ";Ljava/lang/String;)V", false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 6));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 6));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RENDERABLE, "setColor", "(L" + COLOR_RGB + ";)V", false));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 5));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 6));
        insns.add(new MethodInsnNode(
            Opcodes.INVOKEINTERFACE,
            "java/util/Map",
            "put",
            "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;",
            true
        ));
        insns.add(new InsnNode(Opcodes.POP));

        insns.add(lHasObj);
        insns.add(new FrameNode(
            Opcodes.F_FULL,
            7,
            new Object[]{OWNER, Opcodes.INTEGER, COLOR_RGB, Opcodes.INTEGER, "java/lang/String", "java/util/Map", RENDERABLE},
            0,
            new Object[]{}
        ));

        // Update 1-entry cache
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 3));
        insns.add(new FieldInsnNode(Opcodes.PUTFIELD, OWNER, F_LAST_PAGE, "I"));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new FieldInsnNode(Opcodes.PUTFIELD, OWNER, F_LAST_COLOR, "L" + COLOR_RGB + ";"));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 6));
        insns.add(new FieldInsnNode(Opcodes.PUTFIELD, OWNER, F_LAST_OBJ, "L" + RENDERABLE + ";"));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 6));
        insns.add(new InsnNode(Opcodes.ARETURN));
        return insns;
    }

    private static InsnList buildOptimizedGetStringWidth() {
        InsnList insns = new InsnList();
        LabelNode lLoop = new LabelNode();
        LabelNode lNotFmt = new LabelNode();
        LabelNode lNormalChar = new LabelNode();
        LabelNode lNext = new LabelNode();
        LabelNode lDone = new LabelNode();

        Object[] loopLocals = new Object[]{
            OWNER, "java/lang/String", Opcodes.FLOAT, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER
        };

        // float width = 0.0f; boolean skipNext = false; int len = text.length(); int i = 0;
        insns.add(new InsnNode(Opcodes.FCONST_0));
        insns.add(new VarInsnNode(Opcodes.FSTORE, 2));
        insns.add(new InsnNode(Opcodes.ICONST_0));
        insns.add(new VarInsnNode(Opcodes.ISTORE, 3));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "length", "()I", false));
        insns.add(new VarInsnNode(Opcodes.ISTORE, 4));
        insns.add(new InsnNode(Opcodes.ICONST_0));
        insns.add(new VarInsnNode(Opcodes.ISTORE, 5));

        insns.add(lLoop);
        insns.add(new FrameNode(Opcodes.F_FULL, loopLocals.length, loopLocals, 0, new Object[]{}));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 5));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 4));
        insns.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));

        // char c = text.charAt(i);
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 5));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "charAt", "(I)C", false));
        insns.add(new VarInsnNode(Opcodes.ISTORE, 6));

        // if (c == 167) { skipNext = true; continue; }
        insns.add(new VarInsnNode(Opcodes.ILOAD, 6));
        insns.add(new IntInsnNode(Opcodes.SIPUSH, 167));
        insns.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lNotFmt));
        insns.add(new InsnNode(Opcodes.ICONST_1));
        insns.add(new VarInsnNode(Opcodes.ISTORE, 3));
        insns.add(new JumpInsnNode(Opcodes.GOTO, lNext));

        // if (skipNext) { skipNext = false; continue; }
        insns.add(lNotFmt);
        insns.add(new FrameNode(
            Opcodes.F_FULL,
            7,
            new Object[]{OWNER, "java/lang/String", Opcodes.FLOAT, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER},
            0,
            new Object[]{}
        ));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 3));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, lNormalChar));
        insns.add(new InsnNode(Opcodes.ICONST_0));
        insns.add(new VarInsnNode(Opcodes.ISTORE, 3));
        insns.add(new JumpInsnNode(Opcodes.GOTO, lNext));

        // width += this.charWidths[c] + 2.0f * this.charSpacings[c];
        insns.add(lNormalChar);
        insns.add(new FrameNode(
            Opcodes.F_FULL,
            7,
            new Object[]{OWNER, "java/lang/String", Opcodes.FLOAT, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER},
            0,
            new Object[]{}
        ));
        insns.add(new VarInsnNode(Opcodes.FLOAD, 2));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "charWidths", "[F"));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 6));
        insns.add(new InsnNode(Opcodes.FALOAD));
        insns.add(new InsnNode(Opcodes.FCONST_2));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "charSpacings", "[F"));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 6));
        insns.add(new InsnNode(Opcodes.FALOAD));
        insns.add(new InsnNode(Opcodes.FMUL));
        insns.add(new InsnNode(Opcodes.FADD));
        insns.add(new InsnNode(Opcodes.FADD));
        insns.add(new VarInsnNode(Opcodes.FSTORE, 2));

        insns.add(lNext);
        insns.add(new FrameNode(Opcodes.F_FULL, loopLocals.length, loopLocals, 0, new Object[]{}));
        insns.add(new IincInsnNode(5, 1));
        insns.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        insns.add(lDone);
        insns.add(new FrameNode(Opcodes.F_FULL, loopLocals.length, loopLocals, 0, new Object[]{}));
        insns.add(new VarInsnNode(Opcodes.FLOAD, 2));
        insns.add(new InsnNode(Opcodes.FRETURN));
        return insns;
    }

    private static int patchRenderText(MethodNode renderText) {
        int clearPatched = 0;
        int addPatched = 0;

        for (AbstractInsnNode n = renderText.instructions.getFirst(); n != null; n = n.getNext()) {
            // 1. After `this.activeRenderObjects.clear()`, insert `this.oalgo$lastActive = null;`
            if (n instanceof FieldInsnNode fin
                    && fin.getOpcode() == Opcodes.GETFIELD
                    && OWNER.equals(fin.owner)
                    && "activeRenderObjects".equals(fin.name)) {
                AbstractInsnNode n1 = nextReal(fin.getNext());
                if (n1 instanceof MethodInsnNode min
                        && min.getOpcode() == Opcodes.INVOKEINTERFACE
                        && "java/util/Set".equals(min.owner)
                        && "clear".equals(min.name)
                        && "()V".equals(min.desc)) {
                    InsnList reset = new InsnList();
                    reset.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    reset.add(new InsnNode(Opcodes.ACONST_NULL));
                    reset.add(new FieldInsnNode(Opcodes.PUTFIELD, OWNER, F_LAST_ACTIVE, "L" + RENDERABLE + ";"));
                    renderText.instructions.insert(min, reset);
                    clearPatched++;
                    continue;
                }

                // 2. Replace `getfield activeRenderObjects; aload X; invokeinterface Set.add; pop`
                //    with `aload X; invokevirtual oalgo$addActive`
                if (n1 instanceof VarInsnNode vin && vin.getOpcode() == Opcodes.ALOAD) {
                    AbstractInsnNode n2 = nextReal(vin.getNext());
                    if (n2 instanceof MethodInsnNode min
                            && min.getOpcode() == Opcodes.INVOKEINTERFACE
                            && "java/util/Set".equals(min.owner)
                            && "add".equals(min.name)
                            && "(Ljava/lang/Object;)Z".equals(min.desc)) {
                        AbstractInsnNode n3 = nextReal(min.getNext());
                        if (n3 != null && n3.getOpcode() == Opcodes.POP) {
                            renderText.instructions.set(
                                min,
                                new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OWNER, M_ADD_ACTIVE, M_ADD_ACTIVE_DESC, false)
                            );
                            renderText.instructions.remove(fin);
                            renderText.instructions.remove(n3);
                            addPatched++;
                            n = vin;
                        }
                    }
                }
            }
        }
        return (clearPatched == 1 && addPatched == 2) ? 1 : 0;
    }

    private static void verifyClassBytes(byte[] bytes) throws Exception {
        ClassReader cr = new ClassReader(bytes);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            analyzer.analyze(cn.name, mn);
        }
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inPath = Paths.get(args[1]);
        byte[] raw = Files.readAllBytes(inPath);

        if ("verify".equals(mode)) {
            verifyClassBytes(raw);
            System.out.println("VERIFY_OK");
            System.exit(0);
        }

        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        if (!OWNER.equals(cn.name)) {
            System.err.println("Unexpected class: " + cn.name);
            System.exit(2);
        }

        MethodNode getObj = null;
        MethodNode getWidth = null;
        MethodNode renderText = null;
        for (MethodNode mn : cn.methods) {
            if (GET_OBJ_NAME.equals(mn.name) && GET_OBJ_DESC.equals(mn.desc)) getObj = mn;
            if (WIDTH_NAME.equals(mn.name) && WIDTH_DESC.equals(mn.desc)) getWidth = mn;
            if (RENDER_NAME.equals(mn.name)) renderText = mn;
        }
        if (getObj == null || getWidth == null || renderText == null) {
            System.err.println("Missing target methods in " + OWNER);
            System.exit(2);
        }

        boolean alreadyPatched = hasField(cn, F_LAST_OBJ)
            && hasField(cn, F_LAST_ACTIVE)
            && hasMethod(cn, M_ADD_ACTIVE, M_ADD_ACTIVE_DESC);

        if ("check".equals(mode)) {
            if (alreadyPatched) {
                System.out.println("ALREADY_PATCHED");
                System.exit(0);
            } else {
                System.out.println("NEEDS_PATCH");
                System.exit(1);
            }
        }

        if ("apply".equals(mode)) {
            Path outPath = Paths.get(args[2]);
            if (alreadyPatched) {
                Files.write(outPath, raw);
                System.out.println("ALREADY_PATCHED");
                System.exit(0);
            }

            if (!hasField(cn, F_LAST_PAGE)) {
                cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_TRANSIENT, F_LAST_PAGE, "I", null, null));
            }
            if (!hasField(cn, F_LAST_COLOR)) {
                cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_TRANSIENT, F_LAST_COLOR, "L" + COLOR_RGB + ";", null, null));
            }
            if (!hasField(cn, F_LAST_OBJ)) {
                cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_TRANSIENT, F_LAST_OBJ, "L" + RENDERABLE + ";", null, null));
            }
            if (!hasField(cn, F_LAST_ACTIVE)) {
                cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_TRANSIENT, F_LAST_ACTIVE, "L" + RENDERABLE + ";", null, null));
            }

            if (!hasMethod(cn, M_ADD_ACTIVE, M_ADD_ACTIVE_DESC)) {
                cn.methods.add(buildAddActiveHelper());
            }

            getObj.instructions = buildOptimizedGetObjectFor();
            getObj.tryCatchBlocks = new ArrayList<>();
            getObj.localVariables = null;

            getWidth.instructions = buildOptimizedGetStringWidth();
            getWidth.tryCatchBlocks = new ArrayList<>();
            getWidth.localVariables = null;

            if (patchRenderText(renderText) != 1) {
                System.err.println("Anchor mismatch in renderText");
                System.exit(2);
            }

            ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            cn.accept(cw);
            byte[] outBytes = cw.toByteArray();
            verifyClassBytes(outBytes);
            Files.write(outPath, outBytes);
            System.out.println("PATCHED RenderText$FontData (getObjectFor cache + activeRenderObjects dedup + zero-alloc getStringWidth)");
            System.exit(0);
        }

        System.exit(2);
    }
}
"""


def find_jdk_tool(name: str) -> str:
    for base in (os.environ.get("JAVA_HOME"), r"C:\oalgocraft\_build\jdk25"):
        if base:
            cand = Path(base) / "bin" / f"{name}.exe"
            if cand.is_file():
                return str(cand)
    found = shutil.which(name)
    if found:
        return found
    raise FileNotFoundError(f"Could not locate {name}")


def find_asm_jars() -> list[str]:
    root = Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm"
    jars: list[str] = []
    for artifact in ("asm", "asm-tree", "asm-analysis"):
        adir = root / artifact
        cands = sorted(
            p for p in adir.rglob(f"{artifact}-9.*.jar")
            if not p.name.endswith(("-sources.jar", "-javadoc.jar"))
        )
        if not cands:
            raise FileNotFoundError(f"Missing OW2 ASM 9.x jar for {artifact}")
        jars.append(str(cands[-1]))
    return jars


def rewrite_jar(jar_path: Path, entry_name: str, new_bytes: bytes) -> None:
    tmp_path = jar_path.with_suffix(jar_path.suffix + ".tmp")
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for info in zin.infolist():
                if info.filename == entry_name:
                    ni = zipfile.ZipInfo(info.filename, date_time=FIXED_ZIP_TIME)
                    ni.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(ni, new_bytes)
                else:
                    zout.writestr(info, zin.read(info.filename))
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def compile_helper(td_path: Path, javac: str, cp: str) -> None:
    src_file = td_path / "PatchIvRenderText.java"
    src_file.write_text(JAVA_HELPER, encoding="utf-8")
    c_res = subprocess.run(
        [javac, "-cp", cp, "-d", str(td_path), str(src_file)],
        capture_output=True,
        text=True,
    )
    if c_res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{c_res.stderr}")


def run_mode(jar_path: Path, mode: str, td_path: Path, java: str, cp: str) -> tuple[int, str]:
    try:
        with zipfile.ZipFile(jar_path, "r") as z:
            if TARGET_CLASS not in z.namelist():
                return 2, f"ERROR: missing {TARGET_CLASS}"
            cls_bytes = z.read(TARGET_CLASS)
    except zipfile.BadZipFile as exc:
        return 2, f"ERROR: {exc}"

    in_file = td_path / "in.class"
    out_file = td_path / "out.class"
    in_file.write_bytes(cls_bytes)
    if out_file.exists():
        out_file.unlink()

    cmd = [java, "-cp", f"{td_path}{os.pathsep}{cp}", "PatchIvRenderText", mode, str(in_file)]
    if mode == "apply":
        cmd.append(str(out_file))
    r_res = subprocess.run(cmd, capture_output=True, text=True)
    msg = (r_res.stdout or r_res.stderr).strip()
    if r_res.returncode != 0:
        return r_res.returncode, msg

    if mode == "apply":
        new_bytes = out_file.read_bytes()
        if new_bytes != cls_bytes:
            rewrite_jar(jar_path, TARGET_CLASS, new_bytes)
            msg = f"{msg}\nWROTE {TARGET_CLASS} -> {jar_path}"
    return 0, msg


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def run_self_test(jar_path: Path, td_path: Path, java: str, cp: str) -> int:
    work1 = td_path / "test1.jar"
    work2 = td_path / "test2.jar"
    bad_jar = td_path / "neg.jar"
    shutil.copy2(jar_path, work1)
    shutil.copy2(jar_path, work2)
    with zipfile.ZipFile(bad_jar, "w") as zb:
        zb.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")

    rc_neg, _ = run_mode(bad_jar, "check", td_path, java, cp)
    assert rc_neg == 2, f"NEG expected 2, got {rc_neg}"

    rc_a1, _ = run_mode(work1, "apply", td_path, java, cp)
    assert rc_a1 == 0, f"APPLY1 failed: {rc_a1}"
    h1 = sha256_file(work1)

    rc_chk, msg_chk = run_mode(work1, "check", td_path, java, cp)
    assert rc_chk == 0 and "ALREADY_PATCHED" in msg_chk, f"IDEM check failed: {rc_chk} {msg_chk}"

    rc_a2, _ = run_mode(work1, "apply", td_path, java, cp)
    assert rc_a2 == 0 and sha256_file(work1) == h1, "IDEM second apply changed bytes"

    rc_det, _ = run_mode(work2, "apply", td_path, java, cp)
    assert rc_det == 0 and sha256_file(work2) == h1, "DET mismatch across independent applies"

    with zipfile.ZipFile(work1, "r") as zout:
        assert zout.testzip() is None, "JAR testzip failed"
        patched_cls = zout.read(TARGET_CLASS)

    v_file = td_path / "verify.class"
    v_file.write_bytes(patched_cls)
    v_res = subprocess.run(
        [java, "-cp", f"{td_path}{os.pathsep}{cp}", "PatchIvRenderText", "verify", str(v_file)],
        capture_output=True,
        text=True,
    )
    assert v_res.returncode == 0 and "VERIFY_OK" in v_res.stdout, f"Verify failed: {v_res.stderr}"

    print(f"SELF_TEST PASS: IDEM=OK DET=OK NEG=OK ZIP=OK(testzip=None) VERIFY=OK sha256={h1}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    mx = ap.add_mutually_exclusive_group(required=True)
    mx.add_argument("--check", action="store_true")
    mx.add_argument("--apply", action="store_true")
    mx.add_argument("--self-test", action="store_true")
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    args = ap.parse_args()

    if not args.jar.is_file():
        print(f"ERROR: missing jar {args.jar}", file=sys.stderr)
        return 2

    javac = find_jdk_tool("javac")
    java = find_jdk_tool("java")
    cp = os.pathsep.join(find_asm_jars())

    with tempfile.TemporaryDirectory(prefix="iv_rendertext_") as td:
        td_path = Path(td)
        compile_helper(td_path, javac, cp)
        if args.self_test:
            return run_self_test(args.jar, td_path, java, cp)
        mode = "apply" if args.apply else "check"
        rc, msg = run_mode(args.jar, mode, td_path, java, cp)
        if msg:
            print(msg)
        return rc


if __name__ == "__main__":
    sys.exit(main())
