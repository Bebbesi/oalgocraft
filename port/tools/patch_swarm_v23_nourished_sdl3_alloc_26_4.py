#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for Nourished-Suite-26.4.jar (SDL3 mouse + alloc/reflection fixes).

Fixes:
1. MC 26.4 SDL3 Mouse compatibility (ALL 27 button()/getButton() call sites across 12 classes):
   MC 26.4 delivers SDL3 mouse button codes (1=Left, 2=Middle, 3=Right) from
   `MouseButtonEvent.button()` and `ScreenEvent$MouseButton{Pressed,Released}.getButton()`.
   All Nourished & MariesLib screens/widgets (`EffectBuilderWidget`, `CompatTabbedListEntry`,
   `ModuleToggleListEntry`, `MicroClientEvents`, `NutrientDetailScreen`, `DietScreen`,
   `NutritionalHudScreen`, `NourishedSettingsScreen`, `CommandCenterScreen`,
   `EditOverlayScreen`, `ItemEditorOverlay`, `ItemEditorScreen` and their downstream
   `(DDI)Z` handlers including `ColorPicker`, `HubPanel`, `ScaleConfigPanel`,
   `ItemEditorWindow`, `BuiltInTabState`, `TabBar`, etc.) test legacy GLFW codes
   (`0=Left`, `1=Right`, `2=Middle`). Wraps every button read with
   `OalgoMouseCompat.toLegacyButton(int)` (`1->0, 3->1, 2->2, else -> -1`).
2. Eliminates per-frame `DraggableResizable$Edge.values()` array-clone allocations in
   `DraggableResizable.findEdgeHandle` and `EditOverlayPainter.drawSizeLabel` via
   `OalgoEdgeCache.EDGES`.
3. Eliminates repeated uncached `Class.getDeclaredField` + `setAccessible` traversal in
   `NourishedConfigLeftCardsLayout.{getField,setField}` via leak-free `ClassValue` cache
   in `OalgoFieldCache`.
4. Eliminates per-item regex compilation in `SyntheticRecipeStage.candidateTokens`
   (`replaceAll("[^a-z_]", "_")` and `split("_+")`) via precompiled `Pattern` constants
   in `OalgoStagePatterns`.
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
    atomic_replace,
    find_asm_paths,
    find_java_tool,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
)

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v5\Nourished-Suite-26.4.jar")
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

JAVA_HELPER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public class PatchNourished {
    private static final String MOUSE_HELPER = "dev/marie/framework/ui/OalgoMouseCompat";
    private static final String EDGE_CACHE = "dev/marie/framework/ui/drag/OalgoEdgeCache";
    private static final String EDGE_ENUM = "dev/marie/framework/ui/drag/DraggableResizable$Edge";
    private static final String EDGE_ARR = "[L" + EDGE_ENUM + ";";
    private static final String FIELD_CACHE = "dev/maire/nourished/client/config/OalgoFieldCache";
    private static final String FIELD_CACHE_CV = "dev/maire/nourished/client/config/OalgoFieldCache$1";
    private static final String STAGE_PATTERNS = "dev/maire/nourished/core/nutrition/stages/OalgoStagePatterns";

    private static final String LEFT_CARDS = "dev/maire/nourished/client/config/NourishedConfigLeftCardsLayout";
    private static final String DRAGGABLE = "dev/marie/framework/ui/drag/DraggableResizable";
    private static final String EDIT_PAINTER = "dev/marie/framework/ui/edithost/EditOverlayPainter";
    private static final String SYNTH_STAGE = "dev/maire/nourished/core/nutrition/stages/SyntheticRecipeStage";

    private static boolean isMouseButtonGetter(MethodInsnNode min) {
        if (min.getOpcode() != Opcodes.INVOKEVIRTUAL || !"()I".equals(min.desc)) return false;
        if ("net/minecraft/client/input/MouseButtonEvent".equals(min.owner) && "button".equals(min.name)) return true;
        if ("net/neoforged/neoforge/client/event/ScreenEvent$MouseButtonPressed$Pre".equals(min.owner) && "getButton".equals(min.name)) return true;
        if ("net/neoforged/neoforge/client/event/ScreenEvent$MouseButtonReleased$Pre".equals(min.owner) && "getButton".equals(min.name)) return true;
        if ("net/neoforged/neoforge/client/event/ScreenEvent$MouseButtonPressed".equals(min.owner) && "getButton".equals(min.name)) return true;
        if ("net/neoforged/neoforge/client/event/ScreenEvent$MouseButtonReleased".equals(min.owner) && "getButton".equals(min.name)) return true;
        return false;
    }

    private static void verifyBytes(byte[] bytes) {
        ClassReader cr = new ClassReader(bytes);
        cr.accept(new CheckClassAdapter(new ClassNode(), true), ClassReader.EXPAND_FRAMES);
        ClassNode cn = new ClassNode();
        cr.accept(cn, ClassReader.EXPAND_FRAMES);
        for (MethodNode mn : cn.methods) {
            try {
                new Analyzer<>(new BasicVerifier()).analyze(cn.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + cn.name + "." + mn.name + mn.desc, e);
            }
        }
    }

    private static byte[] buildMouseCompat() {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cw.visit(Opcodes.V21, Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER, MOUSE_HELPER, null, "java/lang/Object", null);

        MethodVisitor init = cw.visitMethod(Opcodes.ACC_PRIVATE, "<init>", "()V", null, null);
        init.visitCode();
        init.visitVarInsn(Opcodes.ALOAD, 0);
        init.visitMethodInsn(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false);
        init.visitInsn(Opcodes.RETURN);
        init.visitMaxs(0, 0);
        init.visitEnd();

        // public static int toLegacyButton(int sdl) {
        //     if (sdl == 1) return 0;
        //     if (sdl == 3) return 1;
        //     if (sdl == 2) return 2;
        //     return -1;
        // }
        MethodVisitor mv = cw.visitMethod(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "toLegacyButton", "(I)I", null, null);
        mv.visitCode();
        Label lNot1 = new Label();
        Label lNot3 = new Label();
        Label lNot2 = new Label();
        mv.visitVarInsn(Opcodes.ILOAD, 0);
        mv.visitInsn(Opcodes.ICONST_1);
        mv.visitJumpInsn(Opcodes.IF_ICMPNE, lNot1);
        mv.visitInsn(Opcodes.ICONST_0);
        mv.visitInsn(Opcodes.IRETURN);

        mv.visitLabel(lNot1);
        mv.visitFrame(Opcodes.F_NEW, 1, new Object[]{Opcodes.INTEGER}, 0, new Object[]{});
        mv.visitVarInsn(Opcodes.ILOAD, 0);
        mv.visitInsn(Opcodes.ICONST_3);
        mv.visitJumpInsn(Opcodes.IF_ICMPNE, lNot3);
        mv.visitInsn(Opcodes.ICONST_1);
        mv.visitInsn(Opcodes.IRETURN);

        mv.visitLabel(lNot3);
        mv.visitFrame(Opcodes.F_NEW, 1, new Object[]{Opcodes.INTEGER}, 0, new Object[]{});
        mv.visitVarInsn(Opcodes.ILOAD, 0);
        mv.visitInsn(Opcodes.ICONST_2);
        mv.visitJumpInsn(Opcodes.IF_ICMPNE, lNot2);
        mv.visitInsn(Opcodes.ICONST_2);
        mv.visitInsn(Opcodes.IRETURN);

        mv.visitLabel(lNot2);
        mv.visitFrame(Opcodes.F_NEW, 1, new Object[]{Opcodes.INTEGER}, 0, new Object[]{});
        mv.visitInsn(Opcodes.ICONST_M1);
        mv.visitInsn(Opcodes.IRETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        cw.visitEnd();
        byte[] out = cw.toByteArray();
        verifyBytes(out);
        return out;
    }

    private static byte[] buildEdgeCache() {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cw.visit(Opcodes.V21, Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER, EDGE_CACHE, null, "java/lang/Object", null);
        cw.visitField(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, "EDGES", EDGE_ARR, null, null).visitEnd();

        MethodVisitor clinit = cw.visitMethod(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
        clinit.visitCode();
        clinit.visitMethodInsn(Opcodes.INVOKESTATIC, EDGE_ENUM, "values", "()" + EDGE_ARR, false);
        clinit.visitFieldInsn(Opcodes.PUTSTATIC, EDGE_CACHE, "EDGES", EDGE_ARR);
        clinit.visitInsn(Opcodes.RETURN);
        clinit.visitMaxs(0, 0);
        clinit.visitEnd();

        MethodVisitor init = cw.visitMethod(Opcodes.ACC_PRIVATE, "<init>", "()V", null, null);
        init.visitCode();
        init.visitVarInsn(Opcodes.ALOAD, 0);
        init.visitMethodInsn(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false);
        init.visitInsn(Opcodes.RETURN);
        init.visitMaxs(0, 0);
        init.visitEnd();

        cw.visitEnd();
        byte[] out = cw.toByteArray();
        verifyBytes(out);
        return out;
    }

    private static byte[] buildFieldCacheClassValue() {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cw.visit(Opcodes.V21, Opcodes.ACC_FINAL | Opcodes.ACC_SUPER, FIELD_CACHE_CV,
            "Ljava/lang/ClassValue<Ljava/util/concurrent/ConcurrentHashMap<Ljava/lang/String;Ljava/util/Optional<Ljava/lang/reflect/Field;>;>;>;",
            "java/lang/ClassValue", null);

        MethodVisitor init = cw.visitMethod(0, "<init>", "()V", null, null);
        init.visitCode();
        init.visitVarInsn(Opcodes.ALOAD, 0);
        init.visitMethodInsn(Opcodes.INVOKESPECIAL, "java/lang/ClassValue", "<init>", "()V", false);
        init.visitInsn(Opcodes.RETURN);
        init.visitMaxs(0, 0);
        init.visitEnd();

        MethodVisitor mv = cw.visitMethod(Opcodes.ACC_PROTECTED, "computeValue", "(Ljava/lang/Class;)Ljava/lang/Object;", null, null);
        mv.visitCode();
        mv.visitTypeInsn(Opcodes.NEW, "java/util/concurrent/ConcurrentHashMap");
        mv.visitInsn(Opcodes.DUP);
        mv.visitMethodInsn(Opcodes.INVOKESPECIAL, "java/util/concurrent/ConcurrentHashMap", "<init>", "()V", false);
        mv.visitInsn(Opcodes.ARETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        cw.visitEnd();
        byte[] out = cw.toByteArray();
        verifyBytes(out);
        return out;
    }

    private static byte[] buildFieldCache() {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cw.visit(Opcodes.V21, Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER, FIELD_CACHE, null, "java/lang/Object", null);
        cw.visitField(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, "CACHE", "Ljava/lang/ClassValue;", null, null).visitEnd();

        MethodVisitor clinit = cw.visitMethod(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
        clinit.visitCode();
        clinit.visitTypeInsn(Opcodes.NEW, FIELD_CACHE_CV);
        clinit.visitInsn(Opcodes.DUP);
        clinit.visitMethodInsn(Opcodes.INVOKESPECIAL, FIELD_CACHE_CV, "<init>", "()V", false);
        clinit.visitFieldInsn(Opcodes.PUTSTATIC, FIELD_CACHE, "CACHE", "Ljava/lang/ClassValue;");
        clinit.visitInsn(Opcodes.RETURN);
        clinit.visitMaxs(0, 0);
        clinit.visitEnd();

        MethodVisitor init = cw.visitMethod(Opcodes.ACC_PRIVATE, "<init>", "()V", null, null);
        init.visitCode();
        init.visitVarInsn(Opcodes.ALOAD, 0);
        init.visitMethodInsn(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false);
        init.visitInsn(Opcodes.RETURN);
        init.visitMaxs(0, 0);
        init.visitEnd();

        // private static Field lookup(Class<?> cls, String name)
        MethodVisitor lu = cw.visitMethod(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "lookup", "(Ljava/lang/Class;Ljava/lang/String;)Ljava/lang/reflect/Field;", null, null);
        lu.visitCode();
        Label lLoop = new Label();
        Label lTryStart = new Label();
        Label lTryEnd = new Label();
        Label lCatch = new Label();
        Label lDone = new Label();
        lu.visitTryCatchBlock(lTryStart, lTryEnd, lCatch, "java/lang/NoSuchFieldException");
        lu.visitVarInsn(Opcodes.ALOAD, 0);
        lu.visitVarInsn(Opcodes.ASTORE, 2);

        lu.visitLabel(lLoop);
        lu.visitFrame(Opcodes.F_NEW, 3, new Object[]{"java/lang/Class", "java/lang/String", "java/lang/Class"}, 0, new Object[]{});
        lu.visitVarInsn(Opcodes.ALOAD, 2);
        lu.visitJumpInsn(Opcodes.IFNULL, lDone);

        lu.visitLabel(lTryStart);
        lu.visitVarInsn(Opcodes.ALOAD, 2);
        lu.visitVarInsn(Opcodes.ALOAD, 1);
        lu.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getDeclaredField", "(Ljava/lang/String;)Ljava/lang/reflect/Field;", false);
        lu.visitVarInsn(Opcodes.ASTORE, 3);
        lu.visitVarInsn(Opcodes.ALOAD, 3);
        lu.visitInsn(Opcodes.ICONST_1);
        lu.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Field", "setAccessible", "(Z)V", false);
        lu.visitVarInsn(Opcodes.ALOAD, 3);
        lu.visitLabel(lTryEnd);
        lu.visitInsn(Opcodes.ARETURN);

        lu.visitLabel(lCatch);
        lu.visitFrame(Opcodes.F_NEW, 3, new Object[]{"java/lang/Class", "java/lang/String", "java/lang/Class"}, 1, new Object[]{"java/lang/NoSuchFieldException"});
        lu.visitInsn(Opcodes.POP);
        lu.visitVarInsn(Opcodes.ALOAD, 2);
        lu.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getSuperclass", "()Ljava/lang/Class;", false);
        lu.visitVarInsn(Opcodes.ASTORE, 2);
        lu.visitJumpInsn(Opcodes.GOTO, lLoop);

        lu.visitLabel(lDone);
        lu.visitFrame(Opcodes.F_NEW, 3, new Object[]{"java/lang/Class", "java/lang/String", "java/lang/Class"}, 0, new Object[]{});
        lu.visitInsn(Opcodes.ACONST_NULL);
        lu.visitInsn(Opcodes.ARETURN);
        lu.visitMaxs(0, 0);
        lu.visitEnd();

        // private static Field find(Class<?> cls, String name)
        MethodVisitor find = cw.visitMethod(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "find", "(Ljava/lang/Class;Ljava/lang/String;)Ljava/lang/reflect/Field;", null, null);
        find.visitCode();
        Label lMiss = new Label();
        find.visitFieldInsn(Opcodes.GETSTATIC, FIELD_CACHE, "CACHE", "Ljava/lang/ClassValue;");
        find.visitVarInsn(Opcodes.ALOAD, 0);
        find.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/lang/ClassValue", "get", "(Ljava/lang/Class;)Ljava/lang/Object;", false);
        find.visitTypeInsn(Opcodes.CHECKCAST, "java/util/concurrent/ConcurrentHashMap");
        find.visitVarInsn(Opcodes.ASTORE, 2);
        find.visitVarInsn(Opcodes.ALOAD, 2);
        find.visitVarInsn(Opcodes.ALOAD, 1);
        find.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false);
        find.visitTypeInsn(Opcodes.CHECKCAST, "java/util/Optional");
        find.visitVarInsn(Opcodes.ASTORE, 3);
        find.visitVarInsn(Opcodes.ALOAD, 3);
        find.visitJumpInsn(Opcodes.IFNULL, lMiss);
        find.visitVarInsn(Opcodes.ALOAD, 3);
        find.visitInsn(Opcodes.ACONST_NULL);
        find.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "orElse", "(Ljava/lang/Object;)Ljava/lang/Object;", false);
        find.visitTypeInsn(Opcodes.CHECKCAST, "java/lang/reflect/Field");
        find.visitInsn(Opcodes.ARETURN);

        find.visitLabel(lMiss);
        find.visitFrame(Opcodes.F_NEW, 4, new Object[]{"java/lang/Class", "java/lang/String", "java/util/concurrent/ConcurrentHashMap", "java/util/Optional"}, 0, new Object[]{});
        find.visitVarInsn(Opcodes.ALOAD, 0);
        find.visitVarInsn(Opcodes.ALOAD, 1);
        find.visitMethodInsn(Opcodes.INVOKESTATIC, FIELD_CACHE, "lookup", "(Ljava/lang/Class;Ljava/lang/String;)Ljava/lang/reflect/Field;", false);
        find.visitVarInsn(Opcodes.ASTORE, 4);
        find.visitVarInsn(Opcodes.ALOAD, 2);
        find.visitVarInsn(Opcodes.ALOAD, 1);
        find.visitVarInsn(Opcodes.ALOAD, 4);
        find.visitMethodInsn(Opcodes.INVOKESTATIC, "java/util/Optional", "ofNullable", "(Ljava/lang/Object;)Ljava/util/Optional;", false);
        find.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap", "putIfAbsent", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false);
        find.visitInsn(Opcodes.POP);
        find.visitVarInsn(Opcodes.ALOAD, 4);
        find.visitInsn(Opcodes.ARETURN);
        find.visitMaxs(0, 0);
        find.visitEnd();

        // public static Object get(Object obj, String name)
        MethodVisitor get = cw.visitMethod(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "get", "(Ljava/lang/Object;Ljava/lang/String;)Ljava/lang/Object;", null, null);
        get.visitCode();
        Label gTs = new Label(), gTe = new Label(), gCat = new Label(), gNull = new Label();
        get.visitTryCatchBlock(gTs, gTe, gCat, "java/lang/ReflectiveOperationException");
        get.visitVarInsn(Opcodes.ALOAD, 0);
        get.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "getClass", "()Ljava/lang/Class;", false);
        get.visitVarInsn(Opcodes.ALOAD, 1);
        get.visitMethodInsn(Opcodes.INVOKESTATIC, FIELD_CACHE, "find", "(Ljava/lang/Class;Ljava/lang/String;)Ljava/lang/reflect/Field;", false);
        get.visitVarInsn(Opcodes.ASTORE, 2);
        get.visitVarInsn(Opcodes.ALOAD, 2);
        get.visitJumpInsn(Opcodes.IFNULL, gNull);
        get.visitLabel(gTs);
        get.visitVarInsn(Opcodes.ALOAD, 2);
        get.visitVarInsn(Opcodes.ALOAD, 0);
        get.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Field", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false);
        get.visitLabel(gTe);
        get.visitInsn(Opcodes.ARETURN);
        get.visitLabel(gCat);
        get.visitFrame(Opcodes.F_NEW, 3, new Object[]{"java/lang/Object", "java/lang/String", "java/lang/reflect/Field"}, 1, new Object[]{"java/lang/ReflectiveOperationException"});
        get.visitInsn(Opcodes.POP);
        get.visitLabel(gNull);
        get.visitFrame(Opcodes.F_NEW, 3, new Object[]{"java/lang/Object", "java/lang/String", "java/lang/reflect/Field"}, 0, new Object[]{});
        get.visitInsn(Opcodes.ACONST_NULL);
        get.visitInsn(Opcodes.ARETURN);
        get.visitMaxs(0, 0);
        get.visitEnd();

        // public static void set(Object obj, String name, Object val)
        MethodVisitor set = cw.visitMethod(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "set", "(Ljava/lang/Object;Ljava/lang/String;Ljava/lang/Object;)V", null, null);
        set.visitCode();
        Label sTs = new Label(), sTe = new Label(), sCat = new Label(), sDone = new Label();
        set.visitTryCatchBlock(sTs, sTe, sCat, "java/lang/ReflectiveOperationException");
        set.visitVarInsn(Opcodes.ALOAD, 0);
        set.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "getClass", "()Ljava/lang/Class;", false);
        set.visitVarInsn(Opcodes.ALOAD, 1);
        set.visitMethodInsn(Opcodes.INVOKESTATIC, FIELD_CACHE, "find", "(Ljava/lang/Class;Ljava/lang/String;)Ljava/lang/reflect/Field;", false);
        set.visitVarInsn(Opcodes.ASTORE, 3);
        set.visitVarInsn(Opcodes.ALOAD, 3);
        set.visitJumpInsn(Opcodes.IFNULL, sDone);
        set.visitLabel(sTs);
        set.visitVarInsn(Opcodes.ALOAD, 3);
        set.visitVarInsn(Opcodes.ALOAD, 0);
        set.visitVarInsn(Opcodes.ALOAD, 2);
        set.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Field", "set", "(Ljava/lang/Object;Ljava/lang/Object;)V", false);
        set.visitLabel(sTe);
        set.visitJumpInsn(Opcodes.GOTO, sDone);
        set.visitLabel(sCat);
        set.visitFrame(Opcodes.F_NEW, 4, new Object[]{"java/lang/Object", "java/lang/String", "java/lang/Object", "java/lang/reflect/Field"}, 1, new Object[]{"java/lang/ReflectiveOperationException"});
        set.visitInsn(Opcodes.POP);
        set.visitLabel(sDone);
        set.visitFrame(Opcodes.F_NEW, 4, new Object[]{"java/lang/Object", "java/lang/String", "java/lang/Object", "java/lang/reflect/Field"}, 0, new Object[]{});
        set.visitInsn(Opcodes.RETURN);
        set.visitMaxs(0, 0);
        set.visitEnd();

        cw.visitEnd();
        byte[] out = cw.toByteArray();
        verifyBytes(out);
        return out;
    }

    private static byte[] buildStagePatterns() {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cw.visit(Opcodes.V21, Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER, STAGE_PATTERNS, null, "java/lang/Object", null);
        cw.visitField(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, "NON_ALPHA_US", "Ljava/util/regex/Pattern;", null, null).visitEnd();
        cw.visitField(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL, "MULTI_US", "Ljava/util/regex/Pattern;", null, null).visitEnd();

        MethodVisitor clinit = cw.visitMethod(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
        clinit.visitCode();
        clinit.visitLdcInsn("[^a-z_]");
        clinit.visitMethodInsn(Opcodes.INVOKESTATIC, "java/util/regex/Pattern", "compile", "(Ljava/lang/String;)Ljava/util/regex/Pattern;", false);
        clinit.visitFieldInsn(Opcodes.PUTSTATIC, STAGE_PATTERNS, "NON_ALPHA_US", "Ljava/util/regex/Pattern;");
        clinit.visitLdcInsn("_+");
        clinit.visitMethodInsn(Opcodes.INVOKESTATIC, "java/util/regex/Pattern", "compile", "(Ljava/lang/String;)Ljava/util/regex/Pattern;", false);
        clinit.visitFieldInsn(Opcodes.PUTSTATIC, STAGE_PATTERNS, "MULTI_US", "Ljava/util/regex/Pattern;");
        clinit.visitInsn(Opcodes.RETURN);
        clinit.visitMaxs(0, 0);
        clinit.visitEnd();

        MethodVisitor init = cw.visitMethod(Opcodes.ACC_PRIVATE, "<init>", "()V", null, null);
        init.visitCode();
        init.visitVarInsn(Opcodes.ALOAD, 0);
        init.visitMethodInsn(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false);
        init.visitInsn(Opcodes.RETURN);
        init.visitMaxs(0, 0);
        init.visitEnd();

        // replaceNonAlpha(String s) -> NON_ALPHA_US.matcher(s).replaceAll("_")
        MethodVisitor rep = cw.visitMethod(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "replaceNonAlpha", "(Ljava/lang/String;)Ljava/lang/String;", null, null);
        rep.visitCode();
        rep.visitFieldInsn(Opcodes.GETSTATIC, STAGE_PATTERNS, "NON_ALPHA_US", "Ljava/util/regex/Pattern;");
        rep.visitVarInsn(Opcodes.ALOAD, 0);
        rep.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/util/regex/Pattern", "matcher", "(Ljava/lang/CharSequence;)Ljava/util/regex/Matcher;", false);
        rep.visitLdcInsn("_");
        rep.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/util/regex/Matcher", "replaceAll", "(Ljava/lang/String;)Ljava/lang/String;", false);
        rep.visitInsn(Opcodes.ARETURN);
        rep.visitMaxs(0, 0);
        rep.visitEnd();

        // splitUnderscores(String s) -> MULTI_US.split(s)
        MethodVisitor spl = cw.visitMethod(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "splitUnderscores", "(Ljava/lang/String;)[Ljava/lang/String;", null, null);
        spl.visitCode();
        spl.visitFieldInsn(Opcodes.GETSTATIC, STAGE_PATTERNS, "MULTI_US", "Ljava/util/regex/Pattern;");
        spl.visitVarInsn(Opcodes.ALOAD, 0);
        spl.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/util/regex/Pattern", "split", "(Ljava/lang/CharSequence;)[Ljava/lang/String;", false);
        spl.visitInsn(Opcodes.ARETURN);
        spl.visitMaxs(0, 0);
        spl.visitEnd();

        cw.visitEnd();
        byte[] out = cw.toByteArray();
        verifyBytes(out);
        return out;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path jarPath = Path.of(args[1]);
        Path outDir = Path.of(args[2]);
        Files.createDirectories(outDir);

        int pendingMouse = 0, alreadyMouse = 0;
        int pendingEdge = 0, alreadyEdge = 0;
        int pendingRefl = 0, alreadyRefl = 0;
        int pendingRegex = 0, alreadyRegex = 0;
        int patchedClasses = 0;

        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            Enumeration<? extends ZipEntry> en = zf.entries();
            while (en.hasMoreElements()) {
                ZipEntry ze = en.nextElement();
                String name = ze.getName();
                if (!name.endsWith(".class") || name.startsWith("META-INF/")) continue;
                if (name.startsWith(MOUSE_HELPER) || name.startsWith(EDGE_CACHE) || name.startsWith(FIELD_CACHE) || name.startsWith(STAGE_PATTERNS)) {
                    continue;
                }
                byte[] bytes;
                try (InputStream is = zf.getInputStream(ze)) {
                    bytes = is.readAllBytes();
                }
                ClassNode cn = new ClassNode();
                new ClassReader(bytes).accept(cn, ClassReader.EXPAND_FRAMES);
                boolean clsChanged = false;

                // 1. SDL3 mouse button() / getButton() wrapping across entire JAR
                for (MethodNode mn : cn.methods) {
                    AbstractInsnNode in = mn.instructions.getFirst();
                    while (in != null) {
                        AbstractInsnNode nxt = in.getNext();
                        if (in instanceof MethodInsnNode min && isMouseButtonGetter(min)) {
                            boolean wrapped = nxt instanceof MethodInsnNode m2
                                && m2.getOpcode() == Opcodes.INVOKESTATIC
                                && MOUSE_HELPER.equals(m2.owner)
                                && "toLegacyButton".equals(m2.name)
                                && "(I)I".equals(m2.desc);
                            if (wrapped) {
                                alreadyMouse++;
                            } else {
                                pendingMouse++;
                                if ("--apply".equals(mode)) {
                                    mn.instructions.insert(in, new MethodInsnNode(Opcodes.INVOKESTATIC, MOUSE_HELPER, "toLegacyButton", "(I)I", false));
                                    clsChanged = true;
                                }
                            }
                        }
                        in = nxt;
                    }
                }

                // 2. DraggableResizable$Edge.values() cache
                if (DRAGGABLE.equals(cn.name) || EDIT_PAINTER.equals(cn.name)) {
                    for (MethodNode mn : cn.methods) {
                        if (!"findEdgeHandle".equals(mn.name) && !"drawSizeLabel".equals(mn.name)) continue;
                        for (AbstractInsnNode in = mn.instructions.getFirst(); in != null; in = in.getNext()) {
                            if (in instanceof MethodInsnNode min && min.getOpcode() == Opcodes.INVOKESTATIC
                                && EDGE_ENUM.equals(min.owner) && "values".equals(min.name)) {
                                pendingEdge++;
                                if ("--apply".equals(mode)) {
                                    mn.instructions.set(min, new FieldInsnNode(Opcodes.GETSTATIC, EDGE_CACHE, "EDGES", EDGE_ARR));
                                    clsChanged = true;
                                }
                            } else if (in instanceof FieldInsnNode fin && EDGE_CACHE.equals(fin.owner) && "EDGES".equals(fin.name)) {
                                alreadyEdge++;
                            }
                        }
                    }
                }

                // 3. NourishedConfigLeftCardsLayout cached reflection
                if (LEFT_CARDS.equals(cn.name)) {
                    for (MethodNode mn : cn.methods) {
                        if ("getField".equals(mn.name) && "(Ljava/lang/Object;Ljava/lang/String;)Ljava/lang/Object;".equals(mn.desc)) {
                            boolean isPatched = mn.instructions.size() <= 10;
                            if (isPatched) {
                                alreadyRefl++;
                            } else {
                                pendingRefl++;
                                if ("--apply".equals(mode)) {
                                    mn.instructions.clear();
                                    mn.tryCatchBlocks.clear();
                                    mn.localVariables = null;
                                    mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                                    mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                                    mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, FIELD_CACHE, "get", "(Ljava/lang/Object;Ljava/lang/String;)Ljava/lang/Object;", false));
                                    mn.instructions.add(new InsnNode(Opcodes.ARETURN));
                                    clsChanged = true;
                                }
                            }
                        } else if ("setField".equals(mn.name) && "(Ljava/lang/Object;Ljava/lang/String;Ljava/lang/Object;)V".equals(mn.desc)) {
                            boolean isPatched = mn.instructions.size() <= 10;
                            if (isPatched) {
                                alreadyRefl++;
                            } else {
                                pendingRefl++;
                                if ("--apply".equals(mode)) {
                                    mn.instructions.clear();
                                    mn.tryCatchBlocks.clear();
                                    mn.localVariables = null;
                                    mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                                    mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
                                    mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
                                    mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, FIELD_CACHE, "set", "(Ljava/lang/Object;Ljava/lang/String;Ljava/lang/Object;)V", false));
                                    mn.instructions.add(new InsnNode(Opcodes.RETURN));
                                    clsChanged = true;
                                }
                            }
                        }
                    }
                }

                // 4. SyntheticRecipeStage precompiled regex patterns
                if (SYNTH_STAGE.equals(cn.name)) {
                    for (MethodNode mn : cn.methods) {
                        if (!"candidateTokens".equals(mn.name)) continue;
                        AbstractInsnNode in = mn.instructions.getFirst();
                        while (in != null) {
                            AbstractInsnNode nxt = in.getNext();
                            if (in instanceof MethodInsnNode min && "java/lang/String".equals(min.owner)) {
                                if ("replaceAll".equals(min.name) && "(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;".equals(min.desc)) {
                                    AbstractInsnNode p1 = min.getPrevious();
                                    AbstractInsnNode p2 = p1 != null ? p1.getPrevious() : null;
                                    if (p1 instanceof LdcInsnNode l1 && "_".equals(l1.cst) && p2 instanceof LdcInsnNode l2 && "[^a-z_]".equals(l2.cst)) {
                                        pendingRegex++;
                                        if ("--apply".equals(mode)) {
                                            mn.instructions.remove(p2);
                                            mn.instructions.remove(p1);
                                            mn.instructions.set(min, new MethodInsnNode(Opcodes.INVOKESTATIC, STAGE_PATTERNS, "replaceNonAlpha", "(Ljava/lang/String;)Ljava/lang/String;", false));
                                            clsChanged = true;
                                        }
                                    }
                                } else if ("split".equals(min.name) && "(Ljava/lang/String;)[Ljava/lang/String;".equals(min.desc)) {
                                    AbstractInsnNode p1 = min.getPrevious();
                                    if (p1 instanceof LdcInsnNode l1 && "_+".equals(l1.cst)) {
                                        pendingRegex++;
                                        if ("--apply".equals(mode)) {
                                            mn.instructions.remove(p1);
                                            mn.instructions.set(min, new MethodInsnNode(Opcodes.INVOKESTATIC, STAGE_PATTERNS, "splitUnderscores", "(Ljava/lang/String;)[Ljava/lang/String;", false));
                                            clsChanged = true;
                                        }
                                    }
                                }
                            } else if (in instanceof MethodInsnNode min && STAGE_PATTERNS.equals(min.owner)) {
                                alreadyRegex++;
                            }
                            in = nxt;
                        }
                    }
                }

                if (clsChanged) {
                    ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                    cn.accept(cw);
                    byte[] out = cw.toByteArray();
                    verifyBytes(out);
                    Path dst = outDir.resolve(name);
                    Files.createDirectories(dst.getParent());
                    Files.write(dst, out);
                    patchedClasses++;
                }
            }
        }

        int pendingTotal = pendingMouse + pendingEdge + pendingRefl + pendingRegex;
        int alreadyTotal = alreadyMouse + alreadyEdge + alreadyRefl + alreadyRegex;
        String summary = "mouse=" + pendingMouse + "/" + alreadyMouse
            + " edge=" + pendingEdge + "/" + alreadyEdge
            + " refl=" + pendingRefl + "/" + alreadyRefl
            + " regex=" + pendingRegex + "/" + alreadyRegex;

        if ("--check".equals(mode)) {
            if (pendingTotal == 0 && alreadyMouse >= 27 && alreadyEdge >= 2 && alreadyRefl >= 2 && alreadyRegex >= 2) {
                System.out.println("PATCHED (" + summary + ")");
                System.exit(0);
            } else if (pendingTotal > 0) {
                System.out.println("UNPATCHED (" + summary + ")");
                System.exit(1);
            } else {
                System.out.println("UNEXPECTED (" + summary + ")");
                System.exit(2);
            }
        }

        if (patchedClasses > 0) {
            writeOut(outDir, MOUSE_HELPER + ".class", buildMouseCompat());
            writeOut(outDir, EDGE_CACHE + ".class", buildEdgeCache());
            writeOut(outDir, FIELD_CACHE_CV + ".class", buildFieldCacheClassValue());
            writeOut(outDir, FIELD_CACHE + ".class", buildFieldCache());
            writeOut(outDir, STAGE_PATTERNS + ".class", buildStagePatterns());
            System.out.println("APPLIED classes=" + patchedClasses + " helpers=5 (" + summary + ")");
        } else if (pendingTotal == 0 && alreadyTotal >= 33) {
            System.out.println("ALREADY_PATCHED (" + summary + ")");
        } else {
            throw new IllegalStateException("Unexpected state: " + summary);
        }
    }

    private static void writeOut(Path outDir, String rel, byte[] bytes) throws IOException {
        Path p = outDir.resolve(rel);
        Files.createDirectories(p.getParent());
        Files.write(p, bytes);
    }
}
"""


def run_helper(jar_path: Path, mode: str) -> tuple[int, str, dict[str, bytes]]:
    asm_jars = find_asm_paths()
    javac = find_java_tool("javac")
    java = find_java_tool("java")
    cp = os.pathsep.join(str(p) for p in asm_jars)
    with tempfile.TemporaryDirectory() as td:
        work = Path(td)
        src = work / "PatchNourished.java"
        src.write_text(JAVA_HELPER, encoding="utf-8")
        out_dir = work / "out"
        out_dir.mkdir()
        subprocess.run([javac, "-cp", cp, "-d", str(work), str(src)], check=True)
        proc = subprocess.run(
            [java, "-cp", f"{work}{os.pathsep}{cp}", "PatchNourished", mode, str(jar_path), str(out_dir)],
            capture_output=True,
            text=True,
        )
        msg = (proc.stdout + proc.stderr).strip()
        repls: dict[str, bytes] = {}
        if proc.returncode == 0 and mode == "--apply":
            for p in sorted(out_dir.rglob("*.class")):
                repls[p.relative_to(out_dir).as_posix()] = p.read_bytes()
        return proc.returncode, msg, repls


def write_jar_with_additions(jar_path: Path, repls: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
        ) as zout:
            seen: set[str] = set()
            for info in zin.infolist():
                if is_signature_entry(info.filename):
                    continue
                if info.filename in seen:
                    raise ValueError(f"Duplicate entry: {info.filename}")
                seen.add(info.filename)
                data = repls.get(info.filename)
                if data is None:
                    data = zin.read(info.filename)
                out_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                out_info.external_attr = info.external_attr
                out_info.internal_attr = info.internal_attr
                out_info.create_system = info.create_system
                out_info.compress_type = info.compress_type
                out_info.comment = info.comment
                out_info.extra = b""
                zout.writestr(out_info, data, compress_type=info.compress_type)
            for name in sorted(repls):
                if name not in seen:
                    out_info = zipfile.ZipInfo(name, date_time=FIXED_ZIP_TIME)
                    out_info.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(out_info, repls[name], compress_type=zipfile.ZIP_DEFLATED)
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def apply_jar(jar_path: Path) -> str:
    rc, msg, repls = run_helper(jar_path, "--apply")
    if rc != 0:
        raise RuntimeError(f"Failed ({rc}): {msg}")
    if repls:
        write_jar_with_additions(jar_path, repls)
    return msg


def self_test(jar_path: Path) -> None:
    with tempfile.TemporaryDirectory() as td:
        work = Path(td)
        c1 = work / "c1.jar"
        c2 = work / "c2.jar"
        shutil.copy2(jar_path, c1)
        shutil.copy2(jar_path, c2)
        m1 = apply_jar(c1)
        h1 = sha256_file(c1)
        rc_chk, m_chk, _ = run_helper(c1, "--check")
        m2 = apply_jar(c1)
        h2 = sha256_file(c1)
        apply_jar(c2)
        h3 = sha256_file(c2)
        with zipfile.ZipFile(c1, "r") as zf:
            tz = zf.testzip()
        # Negative check: original unpatched JAR must fail --check
        rc_neg, _, _ = run_helper(jar_path, "--check")
        neg_ok = rc_neg == 1
        idem = (h1 == h2) and ("ALREADY_PATCHED" in m2)
        det = h1 == h3
        print(f"SELF_TEST r1={m1} chk=({rc_chk},{m_chk}) r2={m2} IDEM={idem} DET={det} NEG={neg_ok} testzip={tz}")
        if not (rc_chk == 0 and idem and det and neg_ok and tz is None):
            sys.exit(1)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("jar", nargs="?", type=Path, default=DEFAULT_JAR)
    args = ap.parse_args()
    if args.self_test:
        self_test(args.jar)
    elif args.apply:
        msg = apply_jar(args.jar)
        print(f"{msg} SHA256={sha256_file(args.jar)} SIZE={args.jar.stat().st_size}")
    else:
        rc, msg, _ = run_helper(args.jar, "--check")
        print(msg)
        sys.exit(rc)


if __name__ == "__main__":
    main()
