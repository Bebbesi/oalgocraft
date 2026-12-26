#!/usr/bin/env python3
"""Logfix Batch C: FTB-Suite-26.4.jar QuestRecipeManagerPlugin / WrappedQuestCache O(1) index (KAY-07 / DRK-12).

Root cause:
  dev.ftb.mods.ftbxmodcompat.ftbquests.jei.QuestRecipeManagerPlugin delegates item focus lookups
  to WrappedQuestCache.findQuestsWithInput / findQuestsWithOutput, which wrap a 1024-entry LRU
  cache around a full linear stream scan of every quest (calling WrappedQuest.hasInput/hasOutput,
  each allocating stream().flatMap().anyMatch()). On JEI async indexing with thousands of items,
  cache misses evict entries and repeatedly scan all quests (11.83-187.8 ms WARN spikes).

Fix (pure OW2 ASM ClassReader.EXPAND_FRAMES + ClassWriter(0), explicit frames, NO COMPUTE_FRAMES,
zero external Minecraft library dependency):
  1. Generate dev/ftb/mods/ftbxmodcompat/ftbquests/recipemod_common/OalgoWrappedQuestIndex.class
     building Object2ObjectOpenCustomHashMap<ItemStack, List<WrappedQuest>> inverted indices
     using ItemStack.hashItemAndComponents / ItemStack.isSameItemSameComponents (exact parity
     with ItemStackToListCache$ItemStackHashingStrategy and WrappedQuest.hasInput/hasOutput).
  2. Patch WrappedQuestCache:
     - Add volatile field oalgo$index.
     - Synchronize getCachedItems() and clear() for safe concurrent JEI-AsyncStart access.
     - Clear oalgo$index in clear().
     - Build oalgo$index at the end of rebuildWrappedQuestCache().
     - Replace findQuestsWithInput / findQuestsWithOutput bodies with O(1) inverted-index lookup
       (lazily calling getCachedItems() if oalgo$index == null or needsRefresh).

Verified with CheckClassAdapter, BasicVerifier, testzip() is None, IDEM=True, DET=True.

Usage:
  python -B patch_logfix_c_ftb_jei_perf_26_4.py --check <jar_or_mods_dir>...
  python -B patch_logfix_c_ftb_jei_perf_26_4.py --apply <jar_or_mods_dir>...
  python -B patch_logfix_c_ftb_jei_perf_26_4.py --self-test <jar>
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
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
    sha256_file,
    verify_zip_integrity,
)

TARGET_JAR = "FTB-Suite-26.4.jar"
CACHE_ENTRY = "dev/ftb/mods/ftbxmodcompat/ftbquests/recipemod_common/WrappedQuestCache.class"
HELPER_ENTRY = "dev/ftb/mods/ftbxmodcompat/ftbquests/recipemod_common/OalgoWrappedQuestIndex.class"
FIXED_TIME = (2026, 1, 1, 0, 0, 0)

JAVA_PATCHER = r"""
import java.nio.file.Files;
import java.nio.file.Path;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Label;
import org.objectweb.asm.MethodVisitor;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FieldNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchFtbQuestCache {
    private static final String PKG = "dev/ftb/mods/ftbxmodcompat/ftbquests/recipemod_common/";
    private static final String OWNER = PKG + "WrappedQuestCache";
    private static final String WQ = PKG + "WrappedQuest";
    private static final String INDEX_TYPE = PKG + "OalgoWrappedQuestIndex";
    private static final String INDEX_DESC = "L" + INDEX_TYPE + ";";
    private static final String INDEX_FIELD = "oalgo$index";
    private static final String FIND_DESC = "(Lnet/minecraft/world/item/ItemStack;)Ljava/util/List;";
    private static final String LIST = "java/util/List";
    private static final String LIST_DESC = "Ljava/util/List;";
    private static final String ARRAYLIST = "java/util/ArrayList";
    private static final String COLLECTIONS = "java/util/Collections";
    private static final String STACK = "net/minecraft/world/item/ItemStack";
    private static final String STACK_DESC = "L" + STACK + ";";
    private static final String MAP = "it/unimi/dsi/fastutil/objects/Object2ObjectOpenCustomHashMap";
    private static final String MAP_DESC = "L" + MAP + ";";
    private static final String STRATEGY = "it/unimi/dsi/fastutil/Hash$Strategy";
    private static final String STRATEGY_DESC = "L" + STRATEGY + ";";
    private static final String FAST_ENTRY_SET = "it/unimi/dsi/fastutil/objects/Object2ObjectMap$FastEntrySet";
    private static final String OBJ_ITER = "it/unimi/dsi/fastutil/objects/ObjectIterator";
    private static final String MAP_ENTRY = "java/util/Map$Entry";

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path clsPath = Path.of(args[1]);
        Path helperPath = Path.of(args[2]);
        boolean hasHelper = "true".equals(args[3]);
        byte[] orig = Files.readAllBytes(clsPath);

        ClassNode cn = new ClassNode();
        new ClassReader(orig).accept(cn, ClassReader.EXPAND_FRAMES);

        boolean already = hasField(cn, INDEX_FIELD);
        if ("check".equals(mode)) {
            if (already && hasHelper) {
                verify(orig);
                System.out.println("ALREADY_PATCHED");
                return;
            }
            System.out.println("UNPATCHED");
            System.exit(1);
        }
        if (already && hasHelper) {
            verify(orig);
            System.out.println("ALREADY_PATCHED");
            return;
        }
        byte[] helperBytes = emitHelperClass(Math.max(cn.version, Opcodes.V21));
        verify(helperBytes);
        Files.write(helperPath, helperBytes);
        if (!already) {
            patch(cn);
            ClassWriter cw = new ClassWriter(0);
            cn.accept(cw);
            byte[] updated = cw.toByteArray();
            verify(updated);
            Files.write(clsPath, updated);
        } else {
            verify(orig);
        }
        System.out.println("PATCHED");
    }

    private static byte[] emitHelperClass(int version) {
        ClassWriter cw = new ClassWriter(0);
        cw.visit(version, Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER,
                INDEX_TYPE, null, "java/lang/Object", new String[] { STRATEGY });
        cw.visitSource("OalgoWrappedQuestIndex.java", null);

        cw.visitField(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
                "STRATEGY", INDEX_DESC, null, null).visitEnd();
        cw.visitField(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL,
                "inputIndex", MAP_DESC, null, null).visitEnd();
        cw.visitField(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL,
                "outputIndex", MAP_DESC, null, null).visitEnd();

        // <clinit>
        {
            MethodVisitor mv = cw.visitMethod(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
            mv.visitCode();
            mv.visitTypeInsn(Opcodes.NEW, INDEX_TYPE);
            mv.visitInsn(Opcodes.DUP);
            mv.visitInsn(Opcodes.ACONST_NULL);
            mv.visitInsn(Opcodes.ACONST_NULL);
            mv.visitMethodInsn(Opcodes.INVOKESPECIAL, INDEX_TYPE, "<init>", "(" + MAP_DESC + MAP_DESC + ")V", false);
            mv.visitFieldInsn(Opcodes.PUTSTATIC, INDEX_TYPE, "STRATEGY", INDEX_DESC);
            mv.visitInsn(Opcodes.RETURN);
            mv.visitMaxs(4, 0);
            mv.visitEnd();
        }

        // <init>(map, map)
        {
            MethodVisitor mv = cw.visitMethod(Opcodes.ACC_PRIVATE, "<init>", "(" + MAP_DESC + MAP_DESC + ")V", null, null);
            mv.visitCode();
            mv.visitVarInsn(Opcodes.ALOAD, 0);
            mv.visitMethodInsn(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false);
            mv.visitVarInsn(Opcodes.ALOAD, 0);
            mv.visitVarInsn(Opcodes.ALOAD, 1);
            mv.visitFieldInsn(Opcodes.PUTFIELD, INDEX_TYPE, "inputIndex", MAP_DESC);
            mv.visitVarInsn(Opcodes.ALOAD, 0);
            mv.visitVarInsn(Opcodes.ALOAD, 2);
            mv.visitFieldInsn(Opcodes.PUTFIELD, INDEX_TYPE, "outputIndex", MAP_DESC);
            mv.visitInsn(Opcodes.RETURN);
            mv.visitMaxs(2, 3);
            mv.visitEnd();
        }

        // public int hashCode(Object)
        {
            MethodVisitor mv = cw.visitMethod(Opcodes.ACC_PUBLIC, "hashCode", "(Ljava/lang/Object;)I", null, null);
            mv.visitCode();
            mv.visitVarInsn(Opcodes.ALOAD, 1);
            mv.visitTypeInsn(Opcodes.CHECKCAST, STACK);
            mv.visitMethodInsn(Opcodes.INVOKESTATIC, STACK, "hashItemAndComponents", "(" + STACK_DESC + ")I", false);
            mv.visitInsn(Opcodes.IRETURN);
            mv.visitMaxs(1, 2);
            mv.visitEnd();
        }

        // public boolean equals(Object, Object)
        {
            MethodVisitor mv = cw.visitMethod(Opcodes.ACC_PUBLIC, "equals", "(Ljava/lang/Object;Ljava/lang/Object;)Z", null, null);
            mv.visitCode();
            Label lFalse = new Label();
            mv.visitVarInsn(Opcodes.ALOAD, 1);
            mv.visitJumpInsn(Opcodes.IFNULL, lFalse);
            mv.visitVarInsn(Opcodes.ALOAD, 2);
            mv.visitJumpInsn(Opcodes.IFNULL, lFalse);
            mv.visitVarInsn(Opcodes.ALOAD, 1);
            mv.visitTypeInsn(Opcodes.CHECKCAST, STACK);
            mv.visitVarInsn(Opcodes.ALOAD, 2);
            mv.visitTypeInsn(Opcodes.CHECKCAST, STACK);
            mv.visitMethodInsn(Opcodes.INVOKESTATIC, STACK, "isSameItemSameComponents", "(" + STACK_DESC + STACK_DESC + ")Z", false);
            mv.visitInsn(Opcodes.IRETURN);
            mv.visitLabel(lFalse);
            mv.visitFrame(Opcodes.F_FULL, 3, new Object[] { INDEX_TYPE, "java/lang/Object", "java/lang/Object" }, 0, new Object[0]);
            mv.visitInsn(Opcodes.ICONST_0);
            mv.visitInsn(Opcodes.IRETURN);
            mv.visitMaxs(2, 3);
            mv.visitEnd();
        }

        // public static OalgoWrappedQuestIndex build(List quests)
        {
            MethodVisitor mv = cw.visitMethod(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "build", "(" + LIST_DESC + ")" + INDEX_DESC, null, null);
            mv.visitCode();
            Label lLoop = new Label();
            Label lNext = new Label();
            Label lDone = new Label();

            mv.visitTypeInsn(Opcodes.NEW, MAP);
            mv.visitInsn(Opcodes.DUP);
            mv.visitFieldInsn(Opcodes.GETSTATIC, INDEX_TYPE, "STRATEGY", INDEX_DESC);
            mv.visitMethodInsn(Opcodes.INVOKESPECIAL, MAP, "<init>", "(" + STRATEGY_DESC + ")V", false);
            mv.visitVarInsn(Opcodes.ASTORE, 1);

            mv.visitTypeInsn(Opcodes.NEW, MAP);
            mv.visitInsn(Opcodes.DUP);
            mv.visitFieldInsn(Opcodes.GETSTATIC, INDEX_TYPE, "STRATEGY", INDEX_DESC);
            mv.visitMethodInsn(Opcodes.INVOKESPECIAL, MAP, "<init>", "(" + STRATEGY_DESC + ")V", false);
            mv.visitVarInsn(Opcodes.ASTORE, 2);

            mv.visitVarInsn(Opcodes.ALOAD, 0);
            mv.visitJumpInsn(Opcodes.IFNULL, lDone);
            mv.visitInsn(Opcodes.ICONST_0);
            mv.visitVarInsn(Opcodes.ISTORE, 3);
            mv.visitVarInsn(Opcodes.ALOAD, 0);
            mv.visitMethodInsn(Opcodes.INVOKEINTERFACE, LIST, "size", "()I", true);
            mv.visitVarInsn(Opcodes.ISTORE, 4);

            mv.visitLabel(lLoop);
            mv.visitFrame(Opcodes.F_FULL, 5, new Object[] { LIST, MAP, MAP, Opcodes.INTEGER, Opcodes.INTEGER }, 0, new Object[0]);
            mv.visitVarInsn(Opcodes.ILOAD, 3);
            mv.visitVarInsn(Opcodes.ILOAD, 4);
            mv.visitJumpInsn(Opcodes.IF_ICMPGE, lDone);

            mv.visitVarInsn(Opcodes.ALOAD, 0);
            mv.visitVarInsn(Opcodes.ILOAD, 3);
            mv.visitMethodInsn(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)Ljava/lang/Object;", true);
            mv.visitTypeInsn(Opcodes.CHECKCAST, WQ);
            mv.visitVarInsn(Opcodes.ASTORE, 5);
            mv.visitVarInsn(Opcodes.ALOAD, 5);
            mv.visitJumpInsn(Opcodes.IFNULL, lNext);

            mv.visitVarInsn(Opcodes.ALOAD, 1);
            mv.visitVarInsn(Opcodes.ALOAD, 5);
            mv.visitFieldInsn(Opcodes.GETFIELD, WQ, "input", LIST_DESC);
            mv.visitVarInsn(Opcodes.ALOAD, 5);
            mv.visitMethodInsn(Opcodes.INVOKESTATIC, INDEX_TYPE, "indexSlots", "(" + MAP_DESC + LIST_DESC + "L" + WQ + ";)V", false);

            mv.visitVarInsn(Opcodes.ALOAD, 2);
            mv.visitVarInsn(Opcodes.ALOAD, 5);
            mv.visitFieldInsn(Opcodes.GETFIELD, WQ, "output", LIST_DESC);
            mv.visitVarInsn(Opcodes.ALOAD, 5);
            mv.visitMethodInsn(Opcodes.INVOKESTATIC, INDEX_TYPE, "indexSlots", "(" + MAP_DESC + LIST_DESC + "L" + WQ + ";)V", false);

            mv.visitLabel(lNext);
            mv.visitFrame(Opcodes.F_FULL, 5, new Object[] { LIST, MAP, MAP, Opcodes.INTEGER, Opcodes.INTEGER }, 0, new Object[0]);
            mv.visitIincInsn(3, 1);
            mv.visitJumpInsn(Opcodes.GOTO, lLoop);

            mv.visitLabel(lDone);
            mv.visitFrame(Opcodes.F_FULL, 3, new Object[] { LIST, MAP, MAP }, 0, new Object[0]);
            mv.visitVarInsn(Opcodes.ALOAD, 1);
            mv.visitMethodInsn(Opcodes.INVOKESTATIC, INDEX_TYPE, "freezeValues", "(" + MAP_DESC + ")V", false);
            mv.visitVarInsn(Opcodes.ALOAD, 2);
            mv.visitMethodInsn(Opcodes.INVOKESTATIC, INDEX_TYPE, "freezeValues", "(" + MAP_DESC + ")V", false);

            mv.visitTypeInsn(Opcodes.NEW, INDEX_TYPE);
            mv.visitInsn(Opcodes.DUP);
            mv.visitVarInsn(Opcodes.ALOAD, 1);
            mv.visitVarInsn(Opcodes.ALOAD, 2);
            mv.visitMethodInsn(Opcodes.INVOKESPECIAL, INDEX_TYPE, "<init>", "(" + MAP_DESC + MAP_DESC + ")V", false);
            mv.visitInsn(Opcodes.ARETURN);
            mv.visitMaxs(4, 6);
            mv.visitEnd();
        }

        // private static void indexSlots(map, slots, wq)
        {
            MethodVisitor mv = cw.visitMethod(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "indexSlots",
                    "(" + MAP_DESC + LIST_DESC + "L" + WQ + ";)V", null, null);
            mv.visitCode();
            Label lRet = new Label();
            Label lOuter = new Label();
            Label lOuterNext = new Label();
            Label lInner = new Label();
            Label lInnerNext = new Label();
            Label lExists = new Label();

            mv.visitVarInsn(Opcodes.ALOAD, 1);
            mv.visitJumpInsn(Opcodes.IFNULL, lRet);
            mv.visitInsn(Opcodes.ICONST_0);
            mv.visitVarInsn(Opcodes.ISTORE, 3);
            mv.visitVarInsn(Opcodes.ALOAD, 1);
            mv.visitMethodInsn(Opcodes.INVOKEINTERFACE, LIST, "size", "()I", true);
            mv.visitVarInsn(Opcodes.ISTORE, 4);

            mv.visitLabel(lOuter);
            mv.visitFrame(Opcodes.F_FULL, 5, new Object[] { MAP, LIST, WQ, Opcodes.INTEGER, Opcodes.INTEGER }, 0, new Object[0]);
            mv.visitVarInsn(Opcodes.ILOAD, 3);
            mv.visitVarInsn(Opcodes.ILOAD, 4);
            mv.visitJumpInsn(Opcodes.IF_ICMPGE, lRet);

            mv.visitVarInsn(Opcodes.ALOAD, 1);
            mv.visitVarInsn(Opcodes.ILOAD, 3);
            mv.visitMethodInsn(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)Ljava/lang/Object;", true);
            mv.visitTypeInsn(Opcodes.CHECKCAST, LIST);
            mv.visitVarInsn(Opcodes.ASTORE, 5);
            mv.visitVarInsn(Opcodes.ALOAD, 5);
            mv.visitJumpInsn(Opcodes.IFNULL, lOuterNext);

            mv.visitInsn(Opcodes.ICONST_0);
            mv.visitVarInsn(Opcodes.ISTORE, 6);
            mv.visitVarInsn(Opcodes.ALOAD, 5);
            mv.visitMethodInsn(Opcodes.INVOKEINTERFACE, LIST, "size", "()I", true);
            mv.visitVarInsn(Opcodes.ISTORE, 7);

            mv.visitLabel(lInner);
            mv.visitFrame(Opcodes.F_FULL, 8, new Object[] { MAP, LIST, WQ, Opcodes.INTEGER, Opcodes.INTEGER, LIST, Opcodes.INTEGER, Opcodes.INTEGER }, 0, new Object[0]);
            mv.visitVarInsn(Opcodes.ILOAD, 6);
            mv.visitVarInsn(Opcodes.ILOAD, 7);
            mv.visitJumpInsn(Opcodes.IF_ICMPGE, lOuterNext);

            mv.visitVarInsn(Opcodes.ALOAD, 5);
            mv.visitVarInsn(Opcodes.ILOAD, 6);
            mv.visitMethodInsn(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)Ljava/lang/Object;", true);
            mv.visitTypeInsn(Opcodes.CHECKCAST, STACK);
            mv.visitVarInsn(Opcodes.ASTORE, 8);
            mv.visitVarInsn(Opcodes.ALOAD, 8);
            mv.visitJumpInsn(Opcodes.IFNULL, lInnerNext);
            mv.visitVarInsn(Opcodes.ALOAD, 8);
            mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, STACK, "isEmpty", "()Z", false);
            mv.visitJumpInsn(Opcodes.IFNE, lInnerNext);

            mv.visitVarInsn(Opcodes.ALOAD, 0);
            mv.visitVarInsn(Opcodes.ALOAD, 8);
            mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, MAP, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false);
            mv.visitTypeInsn(Opcodes.CHECKCAST, LIST);
            mv.visitVarInsn(Opcodes.ASTORE, 9);
            mv.visitVarInsn(Opcodes.ALOAD, 9);
            mv.visitJumpInsn(Opcodes.IFNONNULL, lExists);

            mv.visitTypeInsn(Opcodes.NEW, ARRAYLIST);
            mv.visitInsn(Opcodes.DUP);
            mv.visitInsn(Opcodes.ICONST_2);
            mv.visitMethodInsn(Opcodes.INVOKESPECIAL, ARRAYLIST, "<init>", "(I)V", false);
            mv.visitVarInsn(Opcodes.ASTORE, 9);
            mv.visitVarInsn(Opcodes.ALOAD, 9);
            mv.visitVarInsn(Opcodes.ALOAD, 2);
            mv.visitMethodInsn(Opcodes.INVOKEINTERFACE, LIST, "add", "(Ljava/lang/Object;)Z", true);
            mv.visitInsn(Opcodes.POP);
            mv.visitVarInsn(Opcodes.ALOAD, 0);
            mv.visitVarInsn(Opcodes.ALOAD, 8);
            mv.visitVarInsn(Opcodes.ALOAD, 9);
            mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, MAP, "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false);
            mv.visitInsn(Opcodes.POP);
            mv.visitJumpInsn(Opcodes.GOTO, lInnerNext);

            mv.visitLabel(lExists);
            mv.visitFrame(Opcodes.F_FULL, 10, new Object[] { MAP, LIST, WQ, Opcodes.INTEGER, Opcodes.INTEGER, LIST, Opcodes.INTEGER, Opcodes.INTEGER, STACK, LIST }, 0, new Object[0]);
            mv.visitVarInsn(Opcodes.ALOAD, 9);
            mv.visitVarInsn(Opcodes.ALOAD, 9);
            mv.visitMethodInsn(Opcodes.INVOKEINTERFACE, LIST, "size", "()I", true);
            mv.visitInsn(Opcodes.ICONST_1);
            mv.visitInsn(Opcodes.ISUB);
            mv.visitMethodInsn(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)Ljava/lang/Object;", true);
            mv.visitVarInsn(Opcodes.ALOAD, 2);
            mv.visitJumpInsn(Opcodes.IF_ACMPEQ, lInnerNext);
            mv.visitVarInsn(Opcodes.ALOAD, 9);
            mv.visitVarInsn(Opcodes.ALOAD, 2);
            mv.visitMethodInsn(Opcodes.INVOKEINTERFACE, LIST, "add", "(Ljava/lang/Object;)Z", true);
            mv.visitInsn(Opcodes.POP);

            mv.visitLabel(lInnerNext);
            mv.visitFrame(Opcodes.F_FULL, 8, new Object[] { MAP, LIST, WQ, Opcodes.INTEGER, Opcodes.INTEGER, LIST, Opcodes.INTEGER, Opcodes.INTEGER }, 0, new Object[0]);
            mv.visitIincInsn(6, 1);
            mv.visitJumpInsn(Opcodes.GOTO, lInner);

            mv.visitLabel(lOuterNext);
            mv.visitFrame(Opcodes.F_FULL, 5, new Object[] { MAP, LIST, WQ, Opcodes.INTEGER, Opcodes.INTEGER }, 0, new Object[0]);
            mv.visitIincInsn(3, 1);
            mv.visitJumpInsn(Opcodes.GOTO, lOuter);

            mv.visitLabel(lRet);
            mv.visitFrame(Opcodes.F_FULL, 3, new Object[] { MAP, LIST, WQ }, 0, new Object[0]);
            mv.visitInsn(Opcodes.RETURN);
            mv.visitMaxs(3, 10);
            mv.visitEnd();
        }

        // private static void freezeValues(map)
        {
            MethodVisitor mv = cw.visitMethod(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "freezeValues", "(" + MAP_DESC + ")V", null, null);
            mv.visitCode();
            Label lLoop = new Label();
            Label lUnmod = new Label();
            Label lSet = new Label();
            Label lDone = new Label();

            mv.visitVarInsn(Opcodes.ALOAD, 0);
            mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, MAP, "object2ObjectEntrySet", "()L" + FAST_ENTRY_SET + ";", false);
            mv.visitMethodInsn(Opcodes.INVOKEINTERFACE, FAST_ENTRY_SET, "fastIterator", "()L" + OBJ_ITER + ";", true);
            mv.visitVarInsn(Opcodes.ASTORE, 1);

            mv.visitLabel(lLoop);
            mv.visitFrame(Opcodes.F_FULL, 2, new Object[] { MAP, OBJ_ITER }, 0, new Object[0]);
            mv.visitVarInsn(Opcodes.ALOAD, 1);
            mv.visitMethodInsn(Opcodes.INVOKEINTERFACE, OBJ_ITER, "hasNext", "()Z", true);
            mv.visitJumpInsn(Opcodes.IFEQ, lDone);

            mv.visitVarInsn(Opcodes.ALOAD, 1);
            mv.visitMethodInsn(Opcodes.INVOKEINTERFACE, OBJ_ITER, "next", "()Ljava/lang/Object;", true);
            mv.visitTypeInsn(Opcodes.CHECKCAST, MAP_ENTRY);
            mv.visitVarInsn(Opcodes.ASTORE, 2);
            mv.visitVarInsn(Opcodes.ALOAD, 2);
            mv.visitMethodInsn(Opcodes.INVOKEINTERFACE, MAP_ENTRY, "getValue", "()Ljava/lang/Object;", true);
            mv.visitTypeInsn(Opcodes.CHECKCAST, LIST);
            mv.visitVarInsn(Opcodes.ASTORE, 3);
            mv.visitVarInsn(Opcodes.ALOAD, 2);
            mv.visitVarInsn(Opcodes.ALOAD, 3);
            mv.visitMethodInsn(Opcodes.INVOKEINTERFACE, LIST, "size", "()I", true);
            mv.visitInsn(Opcodes.ICONST_1);
            mv.visitJumpInsn(Opcodes.IF_ICMPNE, lUnmod);
            mv.visitVarInsn(Opcodes.ALOAD, 3);
            mv.visitInsn(Opcodes.ICONST_0);
            mv.visitMethodInsn(Opcodes.INVOKEINTERFACE, LIST, "get", "(I)Ljava/lang/Object;", true);
            mv.visitMethodInsn(Opcodes.INVOKESTATIC, COLLECTIONS, "singletonList", "(Ljava/lang/Object;)" + LIST_DESC, false);
            mv.visitJumpInsn(Opcodes.GOTO, lSet);

            mv.visitLabel(lUnmod);
            mv.visitFrame(Opcodes.F_FULL, 4, new Object[] { MAP, OBJ_ITER, MAP_ENTRY, LIST }, 1, new Object[] { MAP_ENTRY });
            mv.visitVarInsn(Opcodes.ALOAD, 3);
            mv.visitMethodInsn(Opcodes.INVOKESTATIC, COLLECTIONS, "unmodifiableList", "(" + LIST_DESC + ")" + LIST_DESC, false);

            mv.visitLabel(lSet);
            mv.visitFrame(Opcodes.F_FULL, 4, new Object[] { MAP, OBJ_ITER, MAP_ENTRY, LIST }, 2, new Object[] { MAP_ENTRY, LIST });
            mv.visitMethodInsn(Opcodes.INVOKEINTERFACE, MAP_ENTRY, "setValue", "(Ljava/lang/Object;)Ljava/lang/Object;", true);
            mv.visitInsn(Opcodes.POP);
            mv.visitJumpInsn(Opcodes.GOTO, lLoop);

            mv.visitLabel(lDone);
            mv.visitFrame(Opcodes.F_FULL, 2, new Object[] { MAP, OBJ_ITER }, 0, new Object[0]);
            mv.visitInsn(Opcodes.RETURN);
            mv.visitMaxs(3, 4);
            mv.visitEnd();
        }

        emitFindMethod(cw, "findInput", "inputIndex");
        emitFindMethod(cw, "findOutput", "outputIndex");

        cw.visitEnd();
        return cw.toByteArray();
    }

    private static void emitFindMethod(ClassWriter cw, String name, String field) {
        MethodVisitor mv = cw.visitMethod(Opcodes.ACC_PUBLIC, name, FIND_DESC, null, null);
        mv.visitCode();
        Label lEmpty = new Label();
        Label lFound = new Label();

        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitJumpInsn(Opcodes.IFNULL, lEmpty);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, STACK, "isEmpty", "()Z", false);
        mv.visitJumpInsn(Opcodes.IFNE, lEmpty);

        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitFieldInsn(Opcodes.GETFIELD, INDEX_TYPE, field, MAP_DESC);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, MAP, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false);
        mv.visitTypeInsn(Opcodes.CHECKCAST, LIST);
        mv.visitVarInsn(Opcodes.ASTORE, 2);
        mv.visitVarInsn(Opcodes.ALOAD, 2);
        mv.visitJumpInsn(Opcodes.IFNONNULL, lFound);

        mv.visitLabel(lEmpty);
        mv.visitFrame(Opcodes.F_FULL, 2, new Object[] { INDEX_TYPE, STACK }, 0, new Object[0]);
        mv.visitMethodInsn(Opcodes.INVOKESTATIC, LIST, "of", "()" + LIST_DESC, true);
        mv.visitInsn(Opcodes.ARETURN);

        mv.visitLabel(lFound);
        mv.visitFrame(Opcodes.F_FULL, 3, new Object[] { INDEX_TYPE, STACK, LIST }, 0, new Object[0]);
        mv.visitVarInsn(Opcodes.ALOAD, 2);
        mv.visitInsn(Opcodes.ARETURN);
        mv.visitMaxs(2, 3);
        mv.visitEnd();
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
        throw new IllegalStateException("Method not found: " + name + desc);
    }

    private static void patch(ClassNode cn) {
        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_VOLATILE,
            INDEX_FIELD,
            INDEX_DESC,
            null,
            null
        ));

        MethodNode getCached = findMethod(cn, "getCachedItems", "()Ljava/util/List;");
        getCached.access |= Opcodes.ACC_SYNCHRONIZED;

        MethodNode clear = findMethod(cn, "clear", "()V");
        clear.access |= Opcodes.ACC_SYNCHRONIZED;
        AbstractInsnNode clearRet = null;
        for (AbstractInsnNode in = clear.instructions.getFirst(); in != null; in = in.getNext()) {
            if (in.getOpcode() == Opcodes.RETURN) {
                clearRet = in;
                break;
            }
        }
        if (clearRet == null) throw new IllegalStateException("No RETURN in clear()");
        InsnList clearIdx = new InsnList();
        clearIdx.add(new VarInsnNode(Opcodes.ALOAD, 0));
        clearIdx.add(new InsnNode(Opcodes.ACONST_NULL));
        clearIdx.add(new FieldInsnNode(Opcodes.PUTFIELD, OWNER, INDEX_FIELD, INDEX_DESC));
        clear.instructions.insertBefore(clearRet, clearIdx);
        clear.maxStack = Math.max(clear.maxStack, 2);

        MethodNode rebuild = findMethod(cn, "rebuildWrappedQuestCache", "()V");
        AbstractInsnNode ret = null;
        for (AbstractInsnNode in = rebuild.instructions.getLast(); in != null; in = in.getPrevious()) {
            if (in.getOpcode() == Opcodes.RETURN) {
                ret = in;
                break;
            }
        }
        if (ret == null) throw new IllegalStateException("No RETURN in rebuildWrappedQuestCache()");
        InsnList buildIdx = new InsnList();
        buildIdx.add(new VarInsnNode(Opcodes.ALOAD, 0));
        buildIdx.add(new VarInsnNode(Opcodes.ALOAD, 0));
        buildIdx.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "wrappedQuestsCache", LIST_DESC));
        buildIdx.add(new MethodInsnNode(
            Opcodes.INVOKESTATIC, INDEX_TYPE, "build", "(" + LIST_DESC + ")" + INDEX_DESC, false));
        buildIdx.add(new FieldInsnNode(Opcodes.PUTFIELD, OWNER, INDEX_FIELD, INDEX_DESC));
        rebuild.instructions.insertBefore(ret, buildIdx);
        rebuild.maxStack = Math.max(rebuild.maxStack, 2);

        replaceFindMethod(findMethod(cn, "findQuestsWithInput", FIND_DESC), "findInput");
        replaceFindMethod(findMethod(cn, "findQuestsWithOutput", FIND_DESC), "findOutput");
    }

    private static void replaceFindMethod(MethodNode mn, String helperMethod) {
        String sig = mn.signature;
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        mn.visibleLocalVariableAnnotations = null;
        mn.invisibleLocalVariableAnnotations = null;
        mn.signature = sig;

        LabelNode lRebuild = new LabelNode();
        LabelNode lLookup = new LabelNode();
        LabelNode lEmpty = new LabelNode();

        InsnList il = new InsnList();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, INDEX_FIELD, INDEX_DESC));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRebuild));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "needsRefresh", "Z"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lLookup));

        il.add(lRebuild);
        il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[] { OWNER, STACK, INDEX_TYPE }, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OWNER, "getCachedItems", "()" + LIST_DESC, false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, INDEX_FIELD, INDEX_DESC));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));

        il.add(lLookup);
        il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[] { OWNER, STACK, INDEX_TYPE }, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lEmpty));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, INDEX_TYPE, helperMethod, FIND_DESC, false));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lEmpty);
        il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[] { OWNER, STACK, INDEX_TYPE }, 0, new Object[0]));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, LIST, "of", "()" + LIST_DESC, true));
        il.add(new InsnNode(Opcodes.ARETURN));

        mn.instructions.add(il);
        mn.maxStack = 2;
        mn.maxLocals = 3;
    }

    private static void verify(byte[] bytes) throws Exception {
        ClassReader cr = new ClassReader(bytes);
        ClassWriter cw = new ClassWriter(0);
        cr.accept(new CheckClassAdapter(cw, true), 0);

        ClassNode check = new ClassNode();
        new ClassReader(bytes).accept(check, ClassReader.EXPAND_FRAMES);
        for (MethodNode mn : check.methods) {
            if (mn.instructions == null || mn.instructions.size() == 0) continue;
            new Analyzer<>(new BasicVerifier()).analyze(check.name, mn);
        }
    }
}
"""


def strip_manifest_digests(raw: bytes) -> bytes:
    text = raw.decode("utf-8", errors="surrogateescape")
    sections = re.split(r"(?:\r?\n){2,}", text.strip("\r\n"))
    if not sections:
        return raw
    kept: list[str] = [sections[0]]
    for sec in sections[1:]:
        unfolded = re.sub(r"\r?\n ", "", sec)
        lines = [ln for ln in unfolded.splitlines() if ln.strip()]
        has_digest = any(
            re.match(r"^(SHA-256|SHA-384|SHA-512|SHA1|MD5)-Digest:", ln, re.IGNORECASE)
            for ln in lines
        )
        if not has_digest:
            kept.append(sec)
    return ("\r\n\r\n".join(kept) + "\r\n").encode("utf-8", errors="surrogateescape")


def resolve_jars(paths: list[str]) -> list[Path]:
    jars: list[Path] = []
    seen: set[Path] = set()
    for raw in paths:
        p = Path(raw)
        if p.is_file() and p.suffix.lower() == ".jar":
            rp = p.resolve()
            if rp not in seen and has_target(p):
                seen.add(rp)
                jars.append(p)
        elif p.is_dir():
            cand = p / TARGET_JAR
            if cand.is_file():
                rp = cand.resolve()
                if rp not in seen:
                    seen.add(rp)
                    jars.append(cand)
        else:
            raise FileNotFoundError(f"Not found: {p}")
    return jars


def has_target(jar: Path) -> bool:
    try:
        with zipfile.ZipFile(jar, "r") as zf:
            return CACHE_ENTRY in zf.namelist()
    except zipfile.BadZipFile:
        return False


def compile_patcher(td: Path, asm_cp: str) -> Path:
    javac, _ = find_java_tools()
    patcher_src = td / "PatchFtbQuestCache.java"
    patcher_src.write_text(JAVA_PATCHER, encoding="utf-8")
    patcher_out = td / "patcher_out"
    patcher_out.mkdir()
    r = subprocess.run(
        [javac, "-encoding", "UTF-8", "-cp", asm_cp, "-d", str(patcher_out), str(patcher_src)],
        capture_output=True, text=True,
    )
    if r.returncode != 0:
        raise RuntimeError(f"javac patcher failed:\n{r.stdout}\n{r.stderr}")
    return patcher_out


def rewrite_jar(jar: Path, new_cache_cls: bytes, helper_cls: bytes) -> None:
    fd, tmp_name = tempfile.mkstemp(prefix=".logfix_ftb_jei_", suffix=".jar", dir=str(jar.parent))
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        has_helper_entry = False
        with zipfile.ZipFile(jar, "r") as zin, zipfile.ZipFile(
            tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
        ) as zout:
            for info in zin.infolist():
                if is_signature_entry(info.filename):
                    continue
                if info.filename == CACHE_ENTRY:
                    data = new_cache_cls
                elif info.filename == HELPER_ENTRY:
                    data = helper_cls
                    has_helper_entry = True
                elif info.filename.upper() == "META-INF/MANIFEST.MF":
                    data = strip_manifest_digests(zin.read(info.filename))
                else:
                    data = zin.read(info.filename)
                out_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                out_info.external_attr = info.external_attr
                out_info.internal_attr = info.internal_attr
                out_info.create_system = info.create_system
                out_info.comment = info.comment
                out_info.extra = info.extra
                out_info.compress_type = (
                    zipfile.ZIP_STORED
                    if info.is_dir() or info.compress_type == zipfile.ZIP_STORED
                    else zipfile.ZIP_DEFLATED
                )
                zout.writestr(out_info, data)
            if not has_helper_entry:
                out_info = zipfile.ZipInfo(HELPER_ENTRY, date_time=FIXED_TIME)
                out_info.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(out_info, helper_cls)
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar)
    except BaseException:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise


def process_jar(jar: Path, apply: bool, asm_dir: str | None) -> int:
    asm_cp = find_asm_classpath(asm_dir)
    _, java = find_java_tools()
    with tempfile.TemporaryDirectory(prefix="logfix_ftb_jei_") as td_str:
        td = Path(td_str)
        patcher_out = compile_patcher(td, asm_cp)
        with zipfile.ZipFile(jar, "r") as zf:
            has_helper = HELPER_ENTRY in zf.namelist()
            cls_bytes = zf.read(CACHE_ENTRY)
        cls_file = td / "WrappedQuestCache.class"
        helper_file = td / "OalgoWrappedQuestIndex.class"
        cls_file.write_bytes(cls_bytes)
        mode = "apply" if apply else "check"
        r = subprocess.run(
            [java, "-cp", f"{patcher_out}{os.pathsep}{asm_cp}", "PatchFtbQuestCache",
             mode, str(cls_file), str(helper_file), str(has_helper).lower()],
            capture_output=True, text=True,
        )
        out = (r.stdout or "").strip()
        if r.returncode == 1 and not apply:
            print(f"PENDING {jar.name}: {out}")
            return 1
        if r.returncode != 0:
            raise RuntimeError(f"PatchFtbQuestCache failed ({r.returncode}): {out}\n{r.stderr}")
        if out == "ALREADY_PATCHED":
            print(f"OK {jar.name}: ALREADY_PATCHED")
            return 0
        pre = sha256_file(jar)
        rewrite_jar(jar, cls_file.read_bytes(), helper_file.read_bytes())
        post = sha256_file(jar)
        verify_zip_integrity(jar)
        print(f"PATCHED {jar.name}: pre={pre} post={post}")
        return 0


def self_test(jar: Path, asm_dir: str | None) -> int:
    with tempfile.TemporaryDirectory(prefix="selftest_ftb_jei_") as td:
        c1 = Path(td) / "run1.jar"
        c2 = Path(td) / "run2.jar"
        shutil.copy2(jar, c1)
        shutil.copy2(jar, c2)
        assert process_jar(c1, True, asm_dir) == 0
        h1 = sha256_file(c1)
        assert process_jar(c1, True, asm_dir) == 0
        h1_idem = sha256_file(c1)
        assert process_jar(c1, False, asm_dir) == 0
        assert process_jar(c2, True, asm_dir) == 0
        h2 = sha256_file(c2)
        idem = (h1 == h1_idem)
        det = (h1 == h2)
        with zipfile.ZipFile(c1, "r") as zf:
            bad = zf.testzip()
        print(f"SELF_TEST IDEM={idem} DET={det} testzip={bad}")
        return 0 if idem and det and bad is None else 2


def main() -> int:
    ap = argparse.ArgumentParser()
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--self-test", action="store_true")
    ap.add_argument("--asm-dir")
    ap.add_argument("paths", nargs="+")
    args = ap.parse_args()

    jars = resolve_jars(args.paths)
    if not jars:
        print(f"No {TARGET_JAR} found in {args.paths}", file=sys.stderr)
        return 2
    if args.self_test:
        return self_test(jars[0], args.asm_dir)
    rc = 0
    for jar in jars:
        r = process_jar(jar, args.apply, args.asm_dir)
        if r != 0:
            rc = r
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
