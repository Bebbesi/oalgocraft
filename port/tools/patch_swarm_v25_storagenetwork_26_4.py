#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for StorageNetwork-Suite-26.4.jar (Wave 3 Slice 24 audit).

Real, proven bugs fixed (storagenetwork 1.13.2+26.4 + flib 0.2.11+26.4):
  1. AbstractNetworkScreen.keyPressed:
     - Checks SDL3 scancodes KEY_ESCAPE (41) and KEY_BACKSPACE (42) instead of legacy GLFW 256/259.
  2. TextboxInteger.keyPressed:
     - Checks SDL3 scancodes KEY_BACKSPACE (42) and KEY_DELETE (76) instead of legacy GLFW 259/261,
       and invokes saveValue() AFTER super.keyPressed(event) so the server receives the edited value.
  3. DefaultNetworkWidget.mouseClicked:
     - Clears search box on SDL3 right-click (3) instead of left-click (1).
     - Maps SDL3 button codes (1=Left -> 0, 3=Right -> 1; ignores other buttons) before sending
       RequestMessage / InsertMessage so left-click extracts/inserts full stacks and right-click works.
  4. All 5 filter screens (ScreenCableExportFilter, ScreenCableImportFilter, ScreenCableFilter,
     ScreenCableProcess, ScreenCollectionFilter):
     - Checks SDL3 right-click (3) instead of left-click (1) in ghost-slot count increment logic.
     - Export/Import filter screens guard operationItemSlot clicks with isOperationMode() and null check.
     - ScreenCableProcess.cycleFace guards null Direction input (returns Direction.UP).
  5. InsertMessage.lambda$handle$0:
     - Guards root == null (prevents server NPE when containerMenu is not ContainerNetwork or unbound).
     - Fixes last-item deletion bug when mouseButton == 1, stack count == 1, and insertStack fails:
       computes remainder from stack1 instead of emptied stack.copyWithCount(rest).
  6. CableDataMessage.lambda$handle$0:
     - Replaces unsafe (ContainerCableFilter) cast with instanceof (prevents server CCE).
     - Bounds-checks message.id and message.value (SAVE_FITLER), breaks IMPORT_FILTER when full.
  7. CableIOMessage.handleInternal:
     - Bounds-checks message.id and message.value (SAVE_FITLER), guards link/tile == null (prevents NPE),
       breaks IMPORT_FILTER when full.
  8. CableProcessMessage.handleInternal:
     - Bounds-checks message.id, filter slot index (SAVE_FILTER_IN/OUT), and direction ordinal (SET_*_FACE).
  9. SettingsSyncMessage:
     - Bounds-checks EnumSortType ordinal in read() (defaults to NAME).
     - Guards player.level().hasChunkAt(message.pos) before getBlockEntity() (prevents remote chunk load).
     - Adds missing ContainerNetworkExpandedRemote branch so expanded remote settings persist.
 10. DimPos:
     - stringDimensionLookup(Identifier, MinecraftServer) guards s == null || serv == null (prevents NPE).
     - equals(Level, BlockPos) compares world as well as pos (prevents cross-dimension TileMain collision).
     - equals(Object) uses Objects.equal for nullable dimension field.
 11. RemoteHelpers.openRemote:
     - Returns false immediately when serverTargetWorld == null (prevents NPE on isAreaLoaded).
 12. NetworkModuleDefault.addConnectables:
     - Replaces unbounded recursive DFS with iterative ArrayDeque BFS (prevents StackOverflowError).
 13. UtilInventory:
     - Null-guards inv == null in countHowMany (returns 0) and containsAtLeastHowManyNeeded (returns min).
     - Prevents simulate-mode infinite/dupe loop in extractItem (does not decrement loop index when simulate).
 14. CapabilityImportExportDefault:
     - runExport guards this.inventoryFace == null before DimPos.offset().
     - runImport re-inserts (or drops) leftover items when !voidEnabled && leftover > 0 after execute.
 15. com.lothrazar.library.util.CapabilityUtil.isFluid:
     - Fixes copy-paste bug calling item(...) instead of fluid(...).

OW2 ASM 9.x (ClassReader.EXPAND_FRAMES + ClassWriter.COMPUTE_MAXS + explicit F_NEW frames +
CheckClassAdapter + BasicVerifier; explicit F_NEW frames only). Preserves ZIP_STORED on any nested JARs.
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

from jar_tools import (
    find_asm_classpath,
    find_java_tool,
    is_signature_entry,
    rewrite_jar_atomic,
    sha256_file,
    verify_zip_integrity,
)

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v4\StorageNetwork-Suite-26.4.jar")

TARGET_CLASSES = (
    "com/lothrazar/storagenetwork/block/AbstractNetworkScreen.class",
    "com/lothrazar/storagenetwork/gui/components/TextboxInteger.class",
    "com/lothrazar/storagenetwork/gui/DefaultNetworkWidget.class",
    "com/lothrazar/storagenetwork/block/cable/export/ScreenCableExportFilter.class",
    "com/lothrazar/storagenetwork/block/cable/inputfilter/ScreenCableImportFilter.class",
    "com/lothrazar/storagenetwork/block/cable/linkfilter/ScreenCableFilter.class",
    "com/lothrazar/storagenetwork/block/cable/processing/ScreenCableProcess.class",
    "com/lothrazar/storagenetwork/block/collection/ScreenCollectionFilter.class",
    "com/lothrazar/storagenetwork/network/InsertMessage.class",
    "com/lothrazar/storagenetwork/network/CableDataMessage.class",
    "com/lothrazar/storagenetwork/network/CableIOMessage.class",
    "com/lothrazar/storagenetwork/network/CableProcessMessage.class",
    "com/lothrazar/storagenetwork/network/SettingsSyncMessage.class",
    "com/lothrazar/storagenetwork/api/DimPos.class",
    "com/lothrazar/storagenetwork/item/remote/RemoteHelpers.class",
    "com/lothrazar/storagenetwork/block/main/NetworkModuleDefault.class",
    "com/lothrazar/storagenetwork/api/util/UtilInventory.class",
    "com/lothrazar/storagenetwork/api/capabilities/CapabilityImportExportDefault.class",
    "com/lothrazar/library/util/CapabilityUtil.class",
)

JAVA_PATCHER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public class PatchSsnV25 {
    static final String MARKER = "oalgo$ssnV25Audit264";
    static final String HELPER = "com/lothrazar/storagenetwork/OalgoSsnV25Helper";
    static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";
    static final String DIM_POS = "com/lothrazar/storagenetwork/api/DimPos";
    static final String DIRECTION = "net/minecraft/core/Direction";
    static final String DIR_CACHE = "com/lothrazar/storagenetwork/OalgoDirCache";
    static final String LEVEL = "net/minecraft/world/level/Level";
    static final String BLOCK_POS = "net/minecraft/core/BlockPos";
    static final String CHUNK_ACCESS = "net/minecraft/world/level/chunk/ChunkAccess";
    static final String BLOCK_ENTITY = "net/minecraft/world/level/block/entity/BlockEntity";
    static final String TILE_MAIN = "com/lothrazar/storagenetwork/block/main/TileMain";
    static final String CONN_NODE = "com/lothrazar/storagenetwork/api/network/ConnectableNode";
    static final String SSN_CAPS = "com/lothrazar/storagenetwork/registry/StorageNetworkCapabilities";
    static final String UTIL_INV = "com/lothrazar/storagenetwork/api/util/UtilInventory";
    static final String IITEM_HANDLER = "com/lothrazar/library/cap/compat/IItemHandler";
    static final String ITEM_HANDLER_HELPER = "com/lothrazar/library/cap/compat/ItemHandlerHelper";
    static final String SERVER_PLAYER = "net/minecraft/server/level/ServerPlayer";
    static final String SORT_TYPE = "com/lothrazar/storagenetwork/api/EnumSortType";
    static final String FILTER_HANDLER = "com/lothrazar/storagenetwork/api/capabilities/FilterItemStackHandler";
    static final String CAP_IO = "com/lothrazar/storagenetwork/api/capabilities/CapabilityImportExportDefault";
    static final String CONN_NODE_DEF = "com/lothrazar/storagenetwork/api/network/ConnectableNodeDefault";
    static final String CAP_LINK = "com/lothrazar/storagenetwork/api/capabilities/CapabilityConnectableDefault";
    static final String EXP_REMOTE = "com/lothrazar/storagenetwork/item/remote/ContainerNetworkExpandedRemote";
    static final String ITEM_REMOTE = "com/lothrazar/storagenetwork/item/remote/ItemRemote";
    static final String OBJECTS_GUAVA = "com/google/common/base/Objects";
    static final String TILE_SYNC = "com/lothrazar/storagenetwork/api/network/TileNetworkSync";
    static final String CONTAINER_FILTER = "com/lothrazar/storagenetwork/block/cable/linkfilter/ContainerCableFilter";
    static final String ABSTRACT_MENU = "net/minecraft/world/inventory/AbstractContainerMenu";

    static boolean hasMarker(ClassNode cn) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(MARKER) && mn.desc.equals("()V")) return true;
        }
        return false;
    }

    static void addMarker(ClassNode cn) {
        if (hasMarker(cn)) return;
        MethodNode mn = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                MARKER, "()V", null, null);
        mn.instructions.add(new InsnNode(Opcodes.RETURN));
        mn.maxStack = 0;
        mn.maxLocals = 0;
        cn.methods.add(mn);
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode c = n.getNext();
        while (c != null && (c instanceof LineNumberNode || c instanceof LabelNode || c instanceof FrameNode)) {
            c = c.getNext();
        }
        return c;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        throw new IllegalStateException("Missing method " + cn.name + "#" + name + desc);
    }

    static void verify(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] bytes = cw.toByteArray();
        ClassNode check = new ClassNode();
        new ClassReader(bytes).accept(check, ClassReader.EXPAND_FRAMES);
        CheckClassAdapter.verify(new ClassReader(bytes), false, new PrintWriter(new StringWriter()));
        for (MethodNode mn : check.methods) {
            Analyzer<BasicValue> a = new Analyzer<>(new BasicVerifier());
            try {
                a.analyze(check.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + check.name + "#" + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
    }

    static byte[] toBytes(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        CheckClassAdapter.verify(new ClassReader(out), false, new PrintWriter(new StringWriter()));
        ClassNode v = new ClassNode();
        new ClassReader(out).accept(v, ClassReader.EXPAND_FRAMES);
        for (MethodNode mn : v.methods) {
            Analyzer<BasicValue> a = new Analyzer<>(new BasicVerifier());
            try {
                a.analyze(v.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + v.name + "#" + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
        return out;
    }

    static byte[] buildHelperClean() {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cw.visit(Opcodes.V21, Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER,
                HELPER, null, "java/lang/Object", null);

        // private OalgoSsnV25Helper() {}
        {
            MethodVisitor mv = cw.visitMethod(Opcodes.ACC_PRIVATE, "<init>", "()V", null, null);
            mv.visitCode();
            mv.visitVarInsn(Opcodes.ALOAD, 0);
            mv.visitMethodInsn(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false);
            mv.visitInsn(Opcodes.RETURN);
            mv.visitMaxs(1, 1);
            mv.visitEnd();
        }

        // public static ItemStack safeInsertRemainder(ItemStack stack, ItemStack single, int rest)
        {
            MethodVisitor mv = cw.visitMethod(
                    Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
                    "safeInsertRemainder",
                    "(L" + ITEM_STACK + ";L" + ITEM_STACK + ";I)L" + ITEM_STACK + ";",
                    null, null);
            mv.visitCode();
            Label lEmpty = new Label();
            Label lUseSingle = new Label();
            Label lUseStack = new Label();
            mv.visitVarInsn(Opcodes.ILOAD, 2);
            mv.visitJumpInsn(Opcodes.IFLE, lEmpty);
            mv.visitVarInsn(Opcodes.ALOAD, 0);
            mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false);
            mv.visitJumpInsn(Opcodes.IFNE, lUseSingle);
            mv.visitVarInsn(Opcodes.ALOAD, 0);
            mv.visitJumpInsn(Opcodes.GOTO, lUseStack);
            mv.visitLabel(lUseSingle);
            mv.visitFrame(Opcodes.F_NEW, 3, new Object[]{ITEM_STACK, ITEM_STACK, Opcodes.INTEGER}, 0, new Object[]{});
            mv.visitVarInsn(Opcodes.ALOAD, 1);
            mv.visitLabel(lUseStack);
            mv.visitFrame(Opcodes.F_NEW, 3, new Object[]{ITEM_STACK, ITEM_STACK, Opcodes.INTEGER}, 1, new Object[]{ITEM_STACK});
            mv.visitVarInsn(Opcodes.ILOAD, 2);
            mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "copyWithCount", "(I)L" + ITEM_STACK + ";", false);
            mv.visitInsn(Opcodes.ARETURN);
            mv.visitLabel(lEmpty);
            mv.visitFrame(Opcodes.F_NEW, 3, new Object[]{ITEM_STACK, ITEM_STACK, Opcodes.INTEGER}, 0, new Object[]{});
            mv.visitFieldInsn(Opcodes.GETSTATIC, ITEM_STACK, "EMPTY", "L" + ITEM_STACK + ";");
            mv.visitInsn(Opcodes.ARETURN);
            mv.visitMaxs(2, 3);
            mv.visitEnd();
        }

        // public static boolean isValidSlot(FilterItemStackHandler handler, int slot)
        {
            MethodVisitor mv = cw.visitMethod(
                    Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
                    "isValidSlot",
                    "(L" + FILTER_HANDLER + ";I)Z",
                    null, null);
            mv.visitCode();
            Label lBad = new Label();
            mv.visitVarInsn(Opcodes.ALOAD, 0);
            mv.visitJumpInsn(Opcodes.IFNULL, lBad);
            mv.visitVarInsn(Opcodes.ILOAD, 1);
            mv.visitJumpInsn(Opcodes.IFLT, lBad);
            mv.visitVarInsn(Opcodes.ILOAD, 1);
            mv.visitVarInsn(Opcodes.ALOAD, 0);
            mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, FILTER_HANDLER, "getSlots", "()I", false);
            mv.visitJumpInsn(Opcodes.IF_ICMPGE, lBad);
            mv.visitInsn(Opcodes.ICONST_1);
            mv.visitInsn(Opcodes.IRETURN);
            mv.visitLabel(lBad);
            mv.visitFrame(Opcodes.F_NEW, 2, new Object[]{FILTER_HANDLER, Opcodes.INTEGER}, 0, new Object[]{});
            mv.visitInsn(Opcodes.ICONST_0);
            mv.visitInsn(Opcodes.IRETURN);
            mv.visitMaxs(2, 2);
            mv.visitEnd();
        }

        // public static boolean isValidDirIndex(int idx)
        {
            MethodVisitor mv = cw.visitMethod(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "isValidDirIndex", "(I)Z", null, null);
            mv.visitCode();
            Label lBad = new Label();
            mv.visitVarInsn(Opcodes.ILOAD, 0);
            mv.visitJumpInsn(Opcodes.IFLT, lBad);
            mv.visitVarInsn(Opcodes.ILOAD, 0);
            mv.visitFieldInsn(Opcodes.GETSTATIC, DIR_CACHE, "DIRECTIONS", "[L" + DIRECTION + ";");
            mv.visitInsn(Opcodes.ARRAYLENGTH);
            mv.visitJumpInsn(Opcodes.IF_ICMPGE, lBad);
            mv.visitInsn(Opcodes.ICONST_1);
            mv.visitInsn(Opcodes.IRETURN);
            mv.visitLabel(lBad);
            mv.visitFrame(Opcodes.F_NEW, 1, new Object[]{Opcodes.INTEGER}, 0, new Object[]{});
            mv.visitInsn(Opcodes.ICONST_0);
            mv.visitInsn(Opcodes.IRETURN);
            mv.visitMaxs(2, 1);
            mv.visitEnd();
        }

        // public static EnumSortType safeSortType(int idx)
        {
            MethodVisitor mv = cw.visitMethod(
                    Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
                    "safeSortType",
                    "(I)L" + SORT_TYPE + ";",
                    null, null);
            mv.visitCode();
            mv.visitMethodInsn(Opcodes.INVOKESTATIC, SORT_TYPE, "values", "()[L" + SORT_TYPE + ";", false);
            mv.visitVarInsn(Opcodes.ASTORE, 1);
            Label lBad = new Label();
            mv.visitVarInsn(Opcodes.ILOAD, 0);
            mv.visitJumpInsn(Opcodes.IFLT, lBad);
            mv.visitVarInsn(Opcodes.ILOAD, 0);
            mv.visitVarInsn(Opcodes.ALOAD, 1);
            mv.visitInsn(Opcodes.ARRAYLENGTH);
            mv.visitJumpInsn(Opcodes.IF_ICMPGE, lBad);
            mv.visitVarInsn(Opcodes.ALOAD, 1);
            mv.visitVarInsn(Opcodes.ILOAD, 0);
            mv.visitInsn(Opcodes.AALOAD);
            mv.visitInsn(Opcodes.ARETURN);
            mv.visitLabel(lBad);
            mv.visitFrame(Opcodes.F_NEW, 2, new Object[]{Opcodes.INTEGER, "[L" + SORT_TYPE + ";"}, 0, new Object[]{});
            mv.visitFieldInsn(Opcodes.GETSTATIC, SORT_TYPE, "NAME", "L" + SORT_TYPE + ";");
            mv.visitInsn(Opcodes.ARETURN);
            mv.visitMaxs(2, 2);
            mv.visitEnd();
        }

        // public static void handleExpandedRemoteSettings(ServerPlayer, EnumSortType, boolean, boolean, boolean, boolean)
        {
            MethodVisitor mv = cw.visitMethod(
                    Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
                    "handleExpandedRemoteSettings",
                    "(L" + SERVER_PLAYER + ";L" + SORT_TYPE + ";ZZZZ)V",
                    null, null);
            mv.visitCode();
            Label lRet = new Label();
            mv.visitVarInsn(Opcodes.ALOAD, 0);
            mv.visitFieldInsn(Opcodes.GETFIELD, SERVER_PLAYER, "containerMenu", "L" + ABSTRACT_MENU + ";");
            mv.visitVarInsn(Opcodes.ASTORE, 6);
            mv.visitVarInsn(Opcodes.ALOAD, 6);
            mv.visitTypeInsn(Opcodes.INSTANCEOF, EXP_REMOTE);
            mv.visitJumpInsn(Opcodes.IFEQ, lRet);
            mv.visitVarInsn(Opcodes.ALOAD, 6);
            mv.visitTypeInsn(Opcodes.CHECKCAST, EXP_REMOTE);
            mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, EXP_REMOTE, "getRemote", "()L" + ITEM_STACK + ";", false);
            mv.visitVarInsn(Opcodes.ASTORE, 7);
            mv.visitVarInsn(Opcodes.ALOAD, 7);
            mv.visitJumpInsn(Opcodes.IFNULL, lRet);
            mv.visitVarInsn(Opcodes.ALOAD, 7);
            mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "getItem", "()Lnet/minecraft/world/item/Item;", false);
            mv.visitTypeInsn(Opcodes.INSTANCEOF, ITEM_REMOTE);
            mv.visitJumpInsn(Opcodes.IFEQ, lRet);
            mv.visitVarInsn(Opcodes.ALOAD, 7);
            mv.visitVarInsn(Opcodes.ALOAD, 1);
            mv.visitMethodInsn(Opcodes.INVOKESTATIC, ITEM_REMOTE, "setSort", "(L" + ITEM_STACK + ";L" + SORT_TYPE + ";)V", false);
            mv.visitVarInsn(Opcodes.ALOAD, 7);
            mv.visitVarInsn(Opcodes.ILOAD, 2);
            mv.visitMethodInsn(Opcodes.INVOKESTATIC, ITEM_REMOTE, "setDownwards", "(L" + ITEM_STACK + ";Z)V", false);
            mv.visitVarInsn(Opcodes.ALOAD, 7);
            mv.visitVarInsn(Opcodes.ILOAD, 3);
            mv.visitMethodInsn(Opcodes.INVOKESTATIC, ITEM_REMOTE, "setJeiSearchSynced", "(L" + ITEM_STACK + ";Z)V", false);
            mv.visitVarInsn(Opcodes.ALOAD, 7);
            mv.visitVarInsn(Opcodes.ILOAD, 4);
            mv.visitMethodInsn(Opcodes.INVOKESTATIC, ITEM_REMOTE, "setAutoFocus", "(L" + ITEM_STACK + ";Z)V", false);
            mv.visitVarInsn(Opcodes.ALOAD, 7);
            mv.visitVarInsn(Opcodes.ILOAD, 5);
            mv.visitMethodInsn(Opcodes.INVOKESTATIC, ITEM_REMOTE, "setFullStackCraft", "(L" + ITEM_STACK + ";Z)V", false);
            mv.visitLabel(lRet);
            mv.visitFrame(Opcodes.F_NEW, 7, new Object[]{SERVER_PLAYER, SORT_TYPE, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, ABSTRACT_MENU}, 0, new Object[]{});
            mv.visitInsn(Opcodes.RETURN);
            mv.visitMaxs(2, 8);
            mv.visitEnd();
        }

        // public static void returnLeftover(IItemHandler handler, DimPos pos, ItemStack extracted, int leftover)
        {
            MethodVisitor mv = cw.visitMethod(
                    Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
                    "returnLeftover",
                    "(L" + IITEM_HANDLER + ";L" + DIM_POS + ";L" + ITEM_STACK + ";I)V",
                    null, null);
            mv.visitCode();
            Label lDone = new Label();
            Label lDrop = new Label();
            mv.visitVarInsn(Opcodes.ILOAD, 3);
            mv.visitJumpInsn(Opcodes.IFLE, lDone);
            mv.visitVarInsn(Opcodes.ALOAD, 2);
            mv.visitJumpInsn(Opcodes.IFNULL, lDone);
            mv.visitVarInsn(Opcodes.ALOAD, 2);
            mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false);
            mv.visitJumpInsn(Opcodes.IFNE, lDone);
            mv.visitVarInsn(Opcodes.ALOAD, 2);
            mv.visitVarInsn(Opcodes.ILOAD, 3);
            mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "copyWithCount", "(I)L" + ITEM_STACK + ";", false);
            mv.visitVarInsn(Opcodes.ASTORE, 4);
            mv.visitVarInsn(Opcodes.ALOAD, 0);
            mv.visitJumpInsn(Opcodes.IFNULL, lDrop);
            mv.visitVarInsn(Opcodes.ALOAD, 0);
            mv.visitVarInsn(Opcodes.ALOAD, 4);
            mv.visitInsn(Opcodes.ICONST_0);
            mv.visitMethodInsn(Opcodes.INVOKESTATIC, ITEM_HANDLER_HELPER, "insertItemStacked",
                    "(L" + IITEM_HANDLER + ";L" + ITEM_STACK + ";Z)L" + ITEM_STACK + ";", false);
            mv.visitVarInsn(Opcodes.ASTORE, 4);
            mv.visitLabel(lDrop);
            mv.visitFrame(Opcodes.F_NEW, 5, new Object[]{IITEM_HANDLER, DIM_POS, ITEM_STACK, Opcodes.INTEGER, ITEM_STACK}, 0, new Object[]{});
            mv.visitVarInsn(Opcodes.ALOAD, 4);
            mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false);
            mv.visitJumpInsn(Opcodes.IFNE, lDone);
            mv.visitVarInsn(Opcodes.ALOAD, 1);
            mv.visitJumpInsn(Opcodes.IFNULL, lDone);
            mv.visitVarInsn(Opcodes.ALOAD, 1);
            mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, DIM_POS, "resolveLevel", "()L" + LEVEL + ";", false);
            mv.visitVarInsn(Opcodes.ASTORE, 5);
            mv.visitVarInsn(Opcodes.ALOAD, 5);
            mv.visitJumpInsn(Opcodes.IFNULL, lDone);
            mv.visitVarInsn(Opcodes.ALOAD, 5);
            mv.visitVarInsn(Opcodes.ALOAD, 1);
            mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, DIM_POS, "getBlockPos", "()L" + BLOCK_POS + ";", false);
            mv.visitVarInsn(Opcodes.ALOAD, 4);
            mv.visitMethodInsn(Opcodes.INVOKESTATIC, UTIL_INV, "dropItem",
                    "(L" + LEVEL + ";L" + BLOCK_POS + ";L" + ITEM_STACK + ";)V", false);
            mv.visitLabel(lDone);
            mv.visitFrame(Opcodes.F_NEW, 4, new Object[]{IITEM_HANDLER, DIM_POS, ITEM_STACK, Opcodes.INTEGER}, 0, new Object[]{});
            mv.visitInsn(Opcodes.RETURN);
            mv.visitMaxs(3, 6);
            mv.visitEnd();
        }

        // public static void addConnectablesBfs(DimPos start, Set<DimPos> set, DimPos masterPos, boolean remote)
        {
            MethodVisitor mv = cw.visitMethod(
                    Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
                    "addConnectablesBfs",
                    "(L" + DIM_POS + ";Ljava/util/Set;L" + DIM_POS + ";Z)V",
                    null, null);
            mv.visitCode();
            Label lRet = new Label();
            Label lWhile = new Label();
            Label lDirLoop = new Label();
            Label lNextDir = new Label();
            Label lCheckPosNull = new Label();
            Label lAfterSetPos = new Label();
            Label lAfterMaybeMain = new Label();
            Label lCheckMainPos = new Label();
            Label lNuke = new Label();

            mv.visitVarInsn(Opcodes.ALOAD, 0);
            mv.visitJumpInsn(Opcodes.IFNULL, lRet);
            mv.visitVarInsn(Opcodes.ALOAD, 0);
            mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, DIM_POS, "getWorld", "()L" + LEVEL + ";", false);
            mv.visitJumpInsn(Opcodes.IFNULL, lRet);
            mv.visitVarInsn(Opcodes.ALOAD, 0);
            mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, DIM_POS, "isLoaded", "()Z", false);
            mv.visitJumpInsn(Opcodes.IFEQ, lRet);

            // ArrayDeque<DimPos> queue = new ArrayDeque<>(); queue.add(start);
            mv.visitTypeInsn(Opcodes.NEW, "java/util/ArrayDeque");
            mv.visitInsn(Opcodes.DUP);
            mv.visitMethodInsn(Opcodes.INVOKESPECIAL, "java/util/ArrayDeque", "<init>", "()V", false);
            mv.visitVarInsn(Opcodes.ASTORE, 4);
            mv.visitVarInsn(Opcodes.ALOAD, 4);
            mv.visitVarInsn(Opcodes.ALOAD, 0);
            mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/util/ArrayDeque", "add", "(Ljava/lang/Object;)Z", false);
            mv.visitInsn(Opcodes.POP);
            mv.visitFieldInsn(Opcodes.GETSTATIC, DIR_CACHE, "DIRECTIONS", "[L" + DIRECTION + ";");
            mv.visitVarInsn(Opcodes.ASTORE, 5);

            Object[] localsWhile = new Object[]{
                    DIM_POS, "java/util/Set", DIM_POS, Opcodes.INTEGER, "java/util/ArrayDeque", "[L" + DIRECTION + ";"
            };
            mv.visitLabel(lWhile);
            mv.visitFrame(Opcodes.F_NEW, localsWhile.length, localsWhile, 0, new Object[]{});
            mv.visitVarInsn(Opcodes.ALOAD, 4);
            mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/util/ArrayDeque", "poll", "()Ljava/lang/Object;", false);
            mv.visitTypeInsn(Opcodes.CHECKCAST, DIM_POS);
            mv.visitVarInsn(Opcodes.ASTORE, 6); // sourcePos
            mv.visitVarInsn(Opcodes.ALOAD, 6);
            mv.visitJumpInsn(Opcodes.IFNULL, lRet);
            mv.visitVarInsn(Opcodes.ALOAD, 6);
            mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, DIM_POS, "getWorld", "()L" + LEVEL + ";", false);
            mv.visitJumpInsn(Opcodes.IFNULL, lWhile);
            mv.visitVarInsn(Opcodes.ALOAD, 6);
            mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, DIM_POS, "isLoaded", "()Z", false);
            mv.visitJumpInsn(Opcodes.IFEQ, lWhile);

            mv.visitInsn(Opcodes.ICONST_0);
            mv.visitVarInsn(Opcodes.ISTORE, 7); // i
            Object[] localsDir = new Object[]{
                    DIM_POS, "java/util/Set", DIM_POS, Opcodes.INTEGER, "java/util/ArrayDeque", "[L" + DIRECTION + ";", DIM_POS, Opcodes.INTEGER
            };
            mv.visitLabel(lDirLoop);
            mv.visitFrame(Opcodes.F_NEW, localsDir.length, localsDir, 0, new Object[]{});
            mv.visitVarInsn(Opcodes.ILOAD, 7);
            mv.visitVarInsn(Opcodes.ALOAD, 5);
            mv.visitInsn(Opcodes.ARRAYLENGTH);
            mv.visitJumpInsn(Opcodes.IF_ICMPGE, lWhile);

            mv.visitVarInsn(Opcodes.ALOAD, 5);
            mv.visitVarInsn(Opcodes.ILOAD, 7);
            mv.visitInsn(Opcodes.AALOAD);
            mv.visitVarInsn(Opcodes.ASTORE, 8); // direction
            mv.visitVarInsn(Opcodes.ALOAD, 6);
            mv.visitVarInsn(Opcodes.ALOAD, 8);
            mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, DIM_POS, "offset", "(L" + DIRECTION + ";)L" + DIM_POS + ";", false);
            mv.visitVarInsn(Opcodes.ASTORE, 9); // lookPos
            mv.visitVarInsn(Opcodes.ALOAD, 9);
            mv.visitJumpInsn(Opcodes.IFNULL, lNextDir);
            mv.visitVarInsn(Opcodes.ALOAD, 9);
            mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, DIM_POS, "isLoaded", "()Z", false);
            mv.visitJumpInsn(Opcodes.IFEQ, lNextDir);
            mv.visitVarInsn(Opcodes.ALOAD, 9);
            mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, DIM_POS, "getChunk", "()L" + CHUNK_ACCESS + ";", false);
            mv.visitVarInsn(Opcodes.ASTORE, 10); // chunk
            mv.visitVarInsn(Opcodes.ALOAD, 10);
            mv.visitJumpInsn(Opcodes.IFNULL, lNextDir);

            mv.visitVarInsn(Opcodes.ALOAD, 9);
            mv.visitLdcInsn(Type.getObjectType(TILE_MAIN));
            mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, DIM_POS, "getTileEntity", "(Ljava/lang/Class;)Ljava/lang/Object;", false);
            mv.visitTypeInsn(Opcodes.CHECKCAST, TILE_MAIN);
            mv.visitVarInsn(Opcodes.ASTORE, 11); // maybeMain
            mv.visitVarInsn(Opcodes.ALOAD, 11);
            mv.visitJumpInsn(Opcodes.IFNULL, lAfterMaybeMain);
            mv.visitVarInsn(Opcodes.ALOAD, 9);
            mv.visitVarInsn(Opcodes.ALOAD, 2);
            mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, DIM_POS, "getWorld", "()L" + LEVEL + ";", false);
            mv.visitVarInsn(Opcodes.ALOAD, 2);
            mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, DIM_POS, "getBlockPos", "()L" + BLOCK_POS + ";", false);
            mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, DIM_POS, "equals", "(L" + LEVEL + ";L" + BLOCK_POS + ";)Z", false);
            mv.visitJumpInsn(Opcodes.IFNE, lAfterMaybeMain);
            mv.visitVarInsn(Opcodes.ILOAD, 3);
            mv.visitJumpInsn(Opcodes.IFNE, lNextDir);
            mv.visitLabel(lNuke);
            mv.visitVarInsn(Opcodes.ALOAD, 9);
            mv.visitMethodInsn(Opcodes.INVOKESTATIC, UTIL_INV, "nukeAndDrop", "(L" + DIM_POS + ";)V", false);
            mv.visitJumpInsn(Opcodes.GOTO, lNextDir);

            Object[] localsAfterMain = new Object[]{
                    DIM_POS, "java/util/Set", DIM_POS, Opcodes.INTEGER, "java/util/ArrayDeque", "[L" + DIRECTION + ";",
                    DIM_POS, Opcodes.INTEGER, DIRECTION, DIM_POS, CHUNK_ACCESS, TILE_MAIN
            };
            mv.visitLabel(lAfterMaybeMain);
            mv.visitFrame(Opcodes.F_NEW, localsAfterMain.length, localsAfterMain, 0, new Object[]{});
            mv.visitVarInsn(Opcodes.ALOAD, 9);
            mv.visitLdcInsn(Type.getObjectType(BLOCK_ENTITY));
            mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, DIM_POS, "getTileEntity", "(Ljava/lang/Class;)Ljava/lang/Object;", false);
            mv.visitTypeInsn(Opcodes.CHECKCAST, BLOCK_ENTITY);
            mv.visitVarInsn(Opcodes.ASTORE, 12); // tileHere
            mv.visitVarInsn(Opcodes.ALOAD, 12);
            mv.visitJumpInsn(Opcodes.IFNULL, lNextDir);
            mv.visitVarInsn(Opcodes.ALOAD, 9);
            mv.visitFieldInsn(Opcodes.GETSTATIC, SSN_CAPS, "CONNECTABLE", "Lnet/neoforged/neoforge/capabilities/BlockCapability;");
            mv.visitVarInsn(Opcodes.ALOAD, 8);
            mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, DIRECTION, "getOpposite", "()L" + DIRECTION + ";", false);
            mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, DIM_POS, "getCapability",
                    "(Lnet/neoforged/neoforge/capabilities/BlockCapability;L" + DIRECTION + ";)Ljava/lang/Object;", false);
            mv.visitTypeInsn(Opcodes.CHECKCAST, CONN_NODE);
            mv.visitVarInsn(Opcodes.ASTORE, 13); // cap
            mv.visitVarInsn(Opcodes.ALOAD, 13);
            mv.visitJumpInsn(Opcodes.IFNULL, lNextDir);
            mv.visitVarInsn(Opcodes.ALOAD, 13);
            mv.visitMethodInsn(Opcodes.INVOKEINTERFACE, CONN_NODE, "getPos", "()L" + DIM_POS + ";", true);
            mv.visitJumpInsn(Opcodes.IFNONNULL, lAfterSetPos);
            mv.visitVarInsn(Opcodes.ALOAD, 13);
            mv.visitVarInsn(Opcodes.ALOAD, 9);
            mv.visitMethodInsn(Opcodes.INVOKEINTERFACE, CONN_NODE, "setPos", "(L" + DIM_POS + ";)V", true);
            Object[] localsCap = new Object[]{
                    DIM_POS, "java/util/Set", DIM_POS, Opcodes.INTEGER, "java/util/ArrayDeque", "[L" + DIRECTION + ";",
                    DIM_POS, Opcodes.INTEGER, DIRECTION, DIM_POS, CHUNK_ACCESS, TILE_MAIN, BLOCK_ENTITY, CONN_NODE
            };
            mv.visitLabel(lAfterSetPos);
            mv.visitFrame(Opcodes.F_NEW, localsCap.length, localsCap, 0, new Object[]{});
            mv.visitVarInsn(Opcodes.ALOAD, 13);
            mv.visitVarInsn(Opcodes.ALOAD, 2);
            mv.visitMethodInsn(Opcodes.INVOKEINTERFACE, CONN_NODE, "setMainPos", "(L" + DIM_POS + ";)V", true);
            mv.visitVarInsn(Opcodes.ALOAD, 13);
            mv.visitMethodInsn(Opcodes.INVOKEINTERFACE, CONN_NODE, "getPos", "()L" + DIM_POS + ";", true);
            mv.visitVarInsn(Opcodes.ASTORE, 14); // realPos
            mv.visitVarInsn(Opcodes.ALOAD, 14);
            mv.visitJumpInsn(Opcodes.IFNULL, lNextDir);
            mv.visitVarInsn(Opcodes.ALOAD, 1);
            mv.visitVarInsn(Opcodes.ALOAD, 14);
            mv.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/util/Set", "contains", "(Ljava/lang/Object;)Z", true);
            mv.visitJumpInsn(Opcodes.IFNE, lNextDir);
            mv.visitVarInsn(Opcodes.ALOAD, 14);
            mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, DIM_POS, "getWorld", "()L" + LEVEL + ";", false);
            mv.visitJumpInsn(Opcodes.IFNONNULL, lCheckPosNull);
            mv.visitVarInsn(Opcodes.ALOAD, 14);
            mv.visitVarInsn(Opcodes.ALOAD, 6);
            mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, DIM_POS, "getWorld", "()L" + LEVEL + ";", false);
            mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, DIM_POS, "setWorld", "(L" + LEVEL + ";)V", false);
            Object[] localsReal = new Object[]{
                    DIM_POS, "java/util/Set", DIM_POS, Opcodes.INTEGER, "java/util/ArrayDeque", "[L" + DIRECTION + ";",
                    DIM_POS, Opcodes.INTEGER, DIRECTION, DIM_POS, CHUNK_ACCESS, TILE_MAIN, BLOCK_ENTITY, CONN_NODE, DIM_POS
            };
            mv.visitLabel(lCheckPosNull);
            mv.visitFrame(Opcodes.F_NEW, localsReal.length, localsReal, 0, new Object[]{});
            mv.visitVarInsn(Opcodes.ALOAD, 1);
            mv.visitVarInsn(Opcodes.ALOAD, 14);
            mv.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/util/Set", "add", "(Ljava/lang/Object;)Z", true);
            mv.visitInsn(Opcodes.POP);
            mv.visitVarInsn(Opcodes.ALOAD, 4);
            mv.visitVarInsn(Opcodes.ALOAD, 14);
            mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/util/ArrayDeque", "add", "(Ljava/lang/Object;)Z", false);
            mv.visitInsn(Opcodes.POP);
            mv.visitVarInsn(Opcodes.ALOAD, 12);
            mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, BLOCK_ENTITY, "setChanged", "()V", false);
            mv.visitVarInsn(Opcodes.ALOAD, 10);
            mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, CHUNK_ACCESS, "markUnsaved", "()V", false);

            mv.visitLabel(lNextDir);
            mv.visitFrame(Opcodes.F_NEW, localsDir.length, localsDir, 0, new Object[]{});
            mv.visitIincInsn(7, 1);
            mv.visitJumpInsn(Opcodes.GOTO, lDirLoop);

            mv.visitLabel(lRet);
            mv.visitFrame(Opcodes.F_NEW, 4, new Object[]{DIM_POS, "java/util/Set", DIM_POS, Opcodes.INTEGER}, 0, new Object[]{});
            mv.visitInsn(Opcodes.RETURN);
            mv.visitMaxs(4, 15);
            mv.visitEnd();
        }

        cw.visitEnd();
        byte[] bytes = cw.toByteArray();
        CheckClassAdapter.verify(new ClassReader(bytes), false, new PrintWriter(new StringWriter()));
        ClassNode v = new ClassNode();
        new ClassReader(bytes).accept(v, ClassReader.EXPAND_FRAMES);
        for (MethodNode mn : v.methods) {
            Analyzer<BasicValue> a = new Analyzer<>(new BasicVerifier());
            try {
                a.analyze(v.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on helper " + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
        return bytes;
    }

    static byte[] patchAbstractNetworkScreen(byte[] src) {
        ClassNode cn = new ClassNode();
        new ClassReader(src).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMarker(cn)) return null;
        MethodNode mn = findMethod(cn, "keyPressed", "(Lnet/minecraft/client/input/KeyEvent;)Z");
        int esc = 0, bs = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.SIPUSH) {
                IntInsnNode ii = (IntInsnNode) n;
                if (ii.operand == 256) {
                    ii.operand = 41; // InputConstants.KEY_ESCAPE (SDL3)
                    esc++;
                } else if (ii.operand == 259) {
                    ii.operand = 42; // InputConstants.KEY_BACKSPACE (SDL3)
                    bs++;
                }
            }
        }
        if (esc != 1 || bs != 1) throw new IllegalStateException("AbstractNetworkScreen.keyPressed: esc=" + esc + " bs=" + bs);
        addMarker(cn);
        return toBytes(cn);
    }

    static byte[] patchTextboxInteger(byte[] src) {
        ClassNode cn = new ClassNode();
        new ClassReader(src).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMarker(cn)) return null;
        MethodNode mn = findMethod(cn, "keyPressed", "(Lnet/minecraft/client/input/KeyEvent;)Z");
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        LabelNode lSave = new LabelNode();
        LabelNode lRet = new LabelNode();
        // boolean handled = super.keyPressed(event);
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL,
                "net/minecraft/client/gui/components/EditBox", "keyPressed",
                "(Lnet/minecraft/client/input/KeyEvent;)Z", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, 2));
        // if (event.key() == 42 || event.key() == 76) this.saveValue();
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                "net/minecraft/client/input/KeyEvent", "key", "()I", false));
        mn.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 42));
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPEQ, lSave));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                "net/minecraft/client/input/KeyEvent", "key", "()I", false));
        mn.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 76));
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lRet));
        mn.instructions.add(lSave);
        mn.instructions.add(new FrameNode(Opcodes.F_NEW, 3,
                new Object[]{cn.name, "net/minecraft/client/input/KeyEvent", Opcodes.INTEGER}, 0, new Object[]{}));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "saveValue", "()V", false));
        mn.instructions.add(lRet);
        mn.instructions.add(new FrameNode(Opcodes.F_NEW, 3,
                new Object[]{cn.name, "net/minecraft/client/input/KeyEvent", Opcodes.INTEGER}, 0, new Object[]{}));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));
        addMarker(cn);
        return toBytes(cn);
    }

    static byte[] patchDefaultNetworkWidget(byte[] src) {
        ClassNode cn = new ClassNode();
        new ClassReader(src).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMarker(cn)) return null;
        MethodNode mn = findMethod(cn, "mouseClicked", "(DDI)V");
        // 1) Change search-bar clear check `iload 5; iconst_1; if_icmpne` -> `iconst_3`
        // 2) Before `Minecraft.getInstance()`, remap SDL3 `mouseButton` (slot 5): 1->0, 3->1, else return.
        int clearPatched = 0;
        AbstractInsnNode insertBefore = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.ILOAD && ((VarInsnNode) n).var == 5 && clearPatched == 0) {
                AbstractInsnNode n1 = nextReal(n);
                AbstractInsnNode n2 = n1 == null ? null : nextReal(n1);
                if (n1 != null && n1.getOpcode() == Opcodes.ICONST_1 && n2 != null && n2.getOpcode() == Opcodes.IF_ICMPNE) {
                    mn.instructions.set(n1, new InsnNode(Opcodes.ICONST_3));
                    clearPatched++;
                }
            } else if (insertBefore == null && n.getOpcode() == Opcodes.INVOKESTATIC) {
                MethodInsnNode mi = (MethodInsnNode) n;
                if (mi.owner.equals("net/minecraft/client/Minecraft") && mi.name.equals("getInstance")) {
                    insertBefore = n;
                }
            }
        }
        if (clearPatched != 1 || insertBefore == null) {
            throw new IllegalStateException("DefaultNetworkWidget.mouseClicked: clear=" + clearPatched + " mc=" + (insertBefore != null));
        }
        InsnList remap = new InsnList();
        LabelNode lLeft = new LabelNode();
        LabelNode lRight = new LabelNode();
        LabelNode lDone = new LabelNode();
        Object[] locals = new Object[]{cn.name, Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.INTEGER};
        // Note: `this`=0, mouseX=1(D), mouseY=3(D), mouseButton=5(I) -> 4 Frame locals!
        remap.add(new VarInsnNode(Opcodes.ILOAD, 5));
        remap.add(new InsnNode(Opcodes.ICONST_1));
        remap.add(new JumpInsnNode(Opcodes.IF_ICMPEQ, lLeft));
        remap.add(new VarInsnNode(Opcodes.ILOAD, 5));
        remap.add(new InsnNode(Opcodes.ICONST_3));
        remap.add(new JumpInsnNode(Opcodes.IF_ICMPEQ, lRight));
        remap.add(new InsnNode(Opcodes.RETURN));
        remap.add(lLeft);
        remap.add(new FrameNode(Opcodes.F_NEW, locals.length, locals, 0, new Object[]{}));
        remap.add(new InsnNode(Opcodes.ICONST_0));
        remap.add(new VarInsnNode(Opcodes.ISTORE, 5));
        remap.add(new JumpInsnNode(Opcodes.GOTO, lDone));
        remap.add(lRight);
        remap.add(new FrameNode(Opcodes.F_NEW, locals.length, locals, 0, new Object[]{}));
        remap.add(new InsnNode(Opcodes.ICONST_1));
        remap.add(new VarInsnNode(Opcodes.ISTORE, 5));
        remap.add(lDone);
        remap.add(new FrameNode(Opcodes.F_NEW, locals.length, locals, 0, new Object[]{}));
        mn.instructions.insertBefore(insertBefore, remap);
        addMarker(cn);
        return toBytes(cn);
    }

    static byte[] patchFilterScreen(byte[] src, String methodName, String methodDesc, int btnLocal, boolean guardOpSlot) {
        ClassNode cn = new ClassNode();
        new ClassReader(src).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMarker(cn)) return null;
        MethodNode mn = findMethod(cn, methodName, methodDesc);
        int btnPatched = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.ILOAD && ((VarInsnNode) n).var == btnLocal) {
                AbstractInsnNode n1 = nextReal(n);
                AbstractInsnNode n2 = n1 == null ? null : nextReal(n1);
                if (n1 != null && n1.getOpcode() == Opcodes.ICONST_1 && n2 != null && n2.getOpcode() == Opcodes.IF_ICMPNE) {
                    mn.instructions.set(n1, new InsnNode(Opcodes.ICONST_3));
                    btnPatched++;
                }
            }
        }
        if (btnPatched != 1) throw new IllegalStateException(cn.name + "#" + methodName + ": expected 1 btn==1, got " + btnPatched);

        if (guardOpSlot) {
            // Find `aload 0; getfield operationItemSlot; dload 3; d2i; dload 5; d2i; invokevirtual isMouseOverSlot; ifeq <target>`
            boolean guarded = false;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n.getOpcode() == Opcodes.GETFIELD) {
                    FieldInsnNode fi = (FieldInsnNode) n;
                    if (fi.name.equals("operationItemSlot")) {
                        AbstractInsnNode aload0 = n.getPrevious();
                        // Walk forward to ifeq
                        AbstractInsnNode cur = n;
                        while (cur != null && cur.getOpcode() != Opcodes.IFEQ) {
                            cur = cur.getNext();
                        }
                        if (aload0 != null && cur instanceof JumpInsnNode ji) {
                            LabelNode skipTarget = ji.label;
                            InsnList guard = new InsnList();
                            guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
                            guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "isOperationMode", "()Z", false));
                            guard.add(new JumpInsnNode(Opcodes.IFEQ, skipTarget));
                            guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
                            guard.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "operationItemSlot",
                                    "Lcom/lothrazar/storagenetwork/gui/slot/ItemSlotNetwork;"));
                            guard.add(new JumpInsnNode(Opcodes.IFNULL, skipTarget));
                            mn.instructions.insertBefore(aload0, guard);
                            guarded = true;
                            break;
                        }
                    }
                }
            }
            if (!guarded) throw new IllegalStateException(cn.name + ": failed to guard operationItemSlot");
        }

        if (cn.name.equals("com/lothrazar/storagenetwork/block/cable/processing/ScreenCableProcess")) {
            MethodNode cf = findMethod(cn, "cycleFace", "(L" + DIRECTION + ";)L" + DIRECTION + ";");
            LabelNode lNonNull = new LabelNode();
            InsnList guard = new InsnList();
            guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
            guard.add(new JumpInsnNode(Opcodes.IFNONNULL, lNonNull));
            guard.add(new FieldInsnNode(Opcodes.GETSTATIC, DIRECTION, "UP", "L" + DIRECTION + ";"));
            guard.add(new InsnNode(Opcodes.ARETURN));
            guard.add(lNonNull);
            guard.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{DIRECTION}, 0, new Object[]{}));
            cf.instructions.insert(guard);
        }

        addMarker(cn);
        return toBytes(cn);
    }

    static byte[] patchInsertMessage(byte[] src) {
        ClassNode cn = new ClassNode();
        new ClassReader(src).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMarker(cn)) return null;
        MethodNode mn = findMethod(cn, "lambda$handle$0",
                "(Lnet/neoforged/neoforge/network/handling/IPayloadContext;Lcom/lothrazar/storagenetwork/network/InsertMessage;)V");
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        // Local layout: 0=ctx, 1=msg, 2=player, 3=root, 4=send, 5=stack, 6=restOrStack1, 7=rest
        LabelNode lHaveRoot = new LabelNode();
        LabelNode lRet = new LabelNode();
        LabelNode lCheckRight = new LabelNode();
        LabelNode lAfterBranch = new LabelNode();
        LabelNode lLeftEmpty = new LabelNode();

        InsnList il = mn.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
                "net/neoforged/neoforge/network/handling/IPayloadContext", "player",
                "()Lnet/minecraft/world/entity/player/Player;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, SERVER_PLAYER));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, SERVER_PLAYER, "containerMenu", "L" + ABSTRACT_MENU + ";"));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "com/lothrazar/storagenetwork/gui/ContainerNetwork"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, SERVER_PLAYER, "containerMenu", "L" + ABSTRACT_MENU + ";"));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "com/lothrazar/storagenetwork/gui/ContainerNetwork"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/lothrazar/storagenetwork/gui/ContainerNetwork",
                "getTileMain", "()L" + TILE_MAIN + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHaveRoot));
        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{
                "net/neoforged/neoforge/network/handling/IPayloadContext", cn.name, SERVER_PLAYER}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));

        il.add(lHaveRoot);
        il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{
                "net/neoforged/neoforge/network/handling/IPayloadContext", cn.name, SERVER_PLAYER, TILE_MAIN}, 0, new Object[]{}));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, ITEM_STACK, "EMPTY", "L" + ITEM_STACK + ";"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, SERVER_PLAYER, "containerMenu", "L" + ABSTRACT_MENU + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ABSTRACT_MENU, "getCarried", "()L" + ITEM_STACK + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));

        // if (message.mouseButton == 0)
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "mouseButton", "I"));
        il.add(new JumpInsnNode(Opcodes.IFNE, lCheckRight));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TILE_MAIN, "insertStack", "(L" + ITEM_STACK + ";Z)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lLeftEmpty));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "copyWithCount", "(I)L" + ITEM_STACK + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(lLeftEmpty);
        il.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{
                "net/neoforged/neoforge/network/handling/IPayloadContext", cn.name, SERVER_PLAYER, TILE_MAIN, ITEM_STACK, ITEM_STACK}, 0, new Object[]{}));
        il.add(new JumpInsnNode(Opcodes.GOTO, lAfterBranch));

        // else if (message.mouseButton == 1)
        il.add(lCheckRight);
        il.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{
                "net/neoforged/neoforge/network/handling/IPayloadContext", cn.name, SERVER_PLAYER, TILE_MAIN, ITEM_STACK, ITEM_STACK}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "mouseButton", "I"));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lAfterBranch));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lAfterBranch));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "copy", "()L" + ITEM_STACK + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "setCount", "(I)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "shrink", "(I)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TILE_MAIN, "insertStack", "(L" + ITEM_STACK + ";Z)I", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "getCount", "()I", false));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ISTORE, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "safeInsertRemainder",
                "(L" + ITEM_STACK + ";L" + ITEM_STACK + ";I)L" + ITEM_STACK + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));

        // setCarried + send packets + broadcastChanges
        il.add(lAfterBranch);
        il.add(new FrameNode(Opcodes.F_NEW, 6, new Object[]{
                "net/neoforged/neoforge/network/handling/IPayloadContext", cn.name, SERVER_PLAYER, TILE_MAIN, ITEM_STACK, ITEM_STACK}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, SERVER_PLAYER, "containerMenu", "L" + ABSTRACT_MENU + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ABSTRACT_MENU, "setCarried", "(L" + ITEM_STACK + ";)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new TypeInsnNode(Opcodes.NEW, "com/lothrazar/storagenetwork/network/StackResponseClientMessage"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "com/lothrazar/storagenetwork/network/StackResponseClientMessage",
                "<init>", "(L" + ITEM_STACK + ";)V", false));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "net/minecraft/network/protocol/common/custom/CustomPacketPayload"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/neoforged/neoforge/network/PacketDistributor",
                "sendToPlayer", "(L" + SERVER_PLAYER + ";Lnet/minecraft/network/protocol/common/custom/CustomPacketPayload;[Lnet/minecraft/network/protocol/common/custom/CustomPacketPayload;)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TILE_MAIN, "getNetwork",
                "()Lcom/lothrazar/storagenetwork/block/main/NetworkModuleDefault;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/lothrazar/storagenetwork/block/main/NetworkModuleDefault",
                "getStacks", "()Ljava/util/List;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new TypeInsnNode(Opcodes.NEW, "com/lothrazar/storagenetwork/network/StackRefreshClientMessage"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "com/lothrazar/storagenetwork/network/StackRefreshClientMessage",
                "<init>", "(Ljava/util/List;Ljava/util/List;)V", false));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "net/minecraft/network/protocol/common/custom/CustomPacketPayload"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/neoforged/neoforge/network/PacketDistributor",
                "sendToPlayer", "(L" + SERVER_PLAYER + ";Lnet/minecraft/network/protocol/common/custom/CustomPacketPayload;[Lnet/minecraft/network/protocol/common/custom/CustomPacketPayload;)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, SERVER_PLAYER, "containerMenu", "L" + ABSTRACT_MENU + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ABSTRACT_MENU, "broadcastChanges", "()V", false));
        il.add(new InsnNode(Opcodes.RETURN));
        addMarker(cn);
        return toBytes(cn);
    }

    static byte[] patchCableDataMessage(byte[] src) {
        ClassNode cn = new ClassNode();
        new ClassReader(src).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMarker(cn)) {
            boolean abiFixed = false;
            for (MethodNode m : cn.methods) {
                for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode mi && mi.owner.equals(FILTER_HANDLER)
                        && mi.name.equals("getStacks") && mi.desc.equals("()Lnet/minecraft/core/NonNullList;")) {
                        mi.desc = "()Ljava/util/List;";
                        abiFixed = true;
                    }
                }
            }
            return abiFixed ? toBytes(cn) : null;
        }
        MethodNode mn = findMethod(cn, "lambda$handle$0",
                "(Lnet/neoforged/neoforge/network/handling/IPayloadContext;Lcom/lothrazar/storagenetwork/network/CableDataMessage;)V");
        // 1) Guard instanceof ContainerCableFilter before CHECKCAST
        boolean castGuarded = false;
        boolean enumGuarded = false;
        boolean slotGuarded = false;
        boolean importBroken = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (!castGuarded && n.getOpcode() == Opcodes.CHECKCAST
                    && ((TypeInsnNode) n).desc.equals(CONTAINER_FILTER)) {
                LabelNode lOk = new LabelNode();
                InsnList g = new InsnList();
                g.add(new InsnNode(Opcodes.DUP));
                g.add(new TypeInsnNode(Opcodes.INSTANCEOF, CONTAINER_FILTER));
                g.add(new JumpInsnNode(Opcodes.IFNE, lOk));
                g.add(new InsnNode(Opcodes.POP));
                g.add(new InsnNode(Opcodes.RETURN));
                g.add(lOk);
                // Preserve local frame at this point via helper call? Better: rewrite whole lambda? No, just check!
                // Using DUP + IFNE right after GETFIELD containerMenu: locals are {ctx, msg, player, null}
                g.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{
                        "net/neoforged/neoforge/network/handling/IPayloadContext", cn.name, SERVER_PLAYER, CAP_LINK
                }, 1, new Object[]{ABSTRACT_MENU}));
                mn.instructions.insertBefore(n, g);
                castGuarded = true;
            }
        }
        // Actually rewriting CableDataMessage.lambda$handle$0 cleanly avoids fragile frame guessing across existing bytecode!
        return rewriteCableDataMessage(cn, mn);
    }

    static byte[] rewriteCableDataMessage(ClassNode cn, MethodNode mn) {
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        String enumType = "com/lothrazar/storagenetwork/network/CableDataMessage$CableMessageType";
        String ctxType = "net/neoforged/neoforge/network/handling/IPayloadContext";
        String tileLink = "com/lothrazar/storagenetwork/block/cable/linkfilter/TileCableFilter";

        InsnList il = mn.instructions;
        LabelNode lRet = new LabelNode();
        LabelNode lSync = new LabelNode();
        LabelNode lImport = new LabelNode();
        LabelNode lSave = new LabelNode();
        LabelNode lRedstone = new LabelNode();
        LabelNode lFinish = new LabelNode();
        LabelNode lImpLoop = new LabelNode();
        LabelNode lImpDone = new LabelNode();
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lImpNext = new LabelNode();
        LabelNode lNoRoot = new LabelNode();

        // player = (ServerPlayer) ctx.player();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ctxType, "player", "()Lnet/minecraft/world/entity/player/Player;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, SERVER_PLAYER));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        // if (!(player.containerMenu instanceof ContainerCableFilter container)) return;
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, SERVER_PLAYER, "containerMenu", "L" + ABSTRACT_MENU + ";"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, CONTAINER_FILTER));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, CONTAINER_FILTER));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, CONTAINER_FILTER, "cap", "L" + CAP_LINK + ";"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, CONTAINER_FILTER, "tile", "L" + tileLink + ";"));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        // bounds check message.id
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "id", "I"));
        il.add(new VarInsnNode(Opcodes.ISTORE, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new JumpInsnNode(Opcodes.IFLT, lRet));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, enumType, "values", "()[L" + enumType + ";", false));
        il.add(new InsnNode(Opcodes.ARRAYLENGTH));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lRet));

        // TileMain root = CableHelpers.getTileMainForConnectable(link.connectable);
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, CAP_LINK, "connectable", "L" + CONN_NODE + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/lothrazar/storagenetwork/block/cable/CableHelpers",
                "getTileMainForConnectable", "(L" + CONN_NODE + ";)L" + TILE_MAIN + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));

        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new TableSwitchInsnNode(0, 3, lFinish, lSync, lImport, lSave, lRedstone));

        Object[] baseLocals = new Object[]{ctxType, cn.name, SERVER_PLAYER, ABSTRACT_MENU, CONTAINER_FILTER, CAP_LINK, Opcodes.INTEGER, TILE_MAIN};

        // 0: SYNC_DATA
        il.add(lSync);
        il.add(new FrameNode(Opcodes.F_NEW, baseLocals.length, baseLocals, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CAP_LINK, "getPriority", "()I", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "value", "I"));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CAP_LINK, "setPriority", "(I)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CAP_LINK, "getFilter", "()L" + FILTER_HANDLER + ";", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "isAllowlist", "Z"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FILTER_HANDLER, "setIsAllowlist", "(Z)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lNoRoot));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TILE_MAIN, "clearCache", "()V", false));
        il.add(lNoRoot);
        il.add(new FrameNode(Opcodes.F_NEW, baseLocals.length, baseLocals, 0, new Object[]{}));
        il.add(new JumpInsnNode(Opcodes.GOTO, lFinish));

        // 1: IMPORT_FILTER (with proper break when filter is full)
        il.add(lImport);
        il.add(new FrameNode(Opcodes.F_NEW, baseLocals.length, baseLocals, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CAP_LINK, "getFilter", "()L" + FILTER_HANDLER + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8)); // filter
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FILTER_HANDLER, "clear", "()V", false));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 9)); // targetSlot
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CAP_LINK, "getStoredStacks", "(Z)Ljava/util/List;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 10)); // iter
        Object[] impLocals = new Object[]{
                ctxType, cn.name, SERVER_PLAYER, ABSTRACT_MENU, CONTAINER_FILTER, CAP_LINK, Opcodes.INTEGER, TILE_MAIN,
                FILTER_HANDLER, Opcodes.INTEGER, "java/util/Iterator"
        };
        il.add(lImpLoop);
        il.add(new FrameNode(Opcodes.F_NEW, impLocals.length, impLocals, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lImpDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, ITEM_STACK));
        il.add(new VarInsnNode(Opcodes.ASTORE, 11)); // suggestion
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FILTER_HANDLER, "exactStackAlreadyInList", "(L" + ITEM_STACK + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lImpLoop));
        il.add(lTryStart);
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "copy", "()L" + ITEM_STACK + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FILTER_HANDLER, "setStackInSlot", "(IL" + ITEM_STACK + ";)V", false));
        il.add(new IincInsnNode(9, 1));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FILTER_HANDLER, "getSlots", "()I", false));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lImpDone));
        il.add(lTryEnd);
        il.add(new JumpInsnNode(Opcodes.GOTO, lImpLoop));
        il.add(lCatch);
        il.add(new FrameNode(Opcodes.F_NEW, impLocals.length + 1, new Object[]{
                ctxType, cn.name, SERVER_PLAYER, ABSTRACT_MENU, CONTAINER_FILTER, CAP_LINK, Opcodes.INTEGER, TILE_MAIN,
                FILTER_HANDLER, Opcodes.INTEGER, "java/util/Iterator", ITEM_STACK
        }, 1, new Object[]{"java/lang/Exception"}));
        il.add(new VarInsnNode(Opcodes.ASTORE, 12));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/lothrazar/storagenetwork/StorageNetworkMod", "LOGGER",
                "Lorg/apache/logging/log4j/Logger;"));
        il.add(new LdcInsnNode("Exception saving filter slot "));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "org/apache/logging/log4j/Logger", "error",
                "(Ljava/lang/String;Ljava/lang/Object;)V", true));
        il.add(lImpNext);
        il.add(new JumpInsnNode(Opcodes.GOTO, lImpLoop));
        mn.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, "java/lang/Exception"));
        il.add(lImpDone);
        il.add(new FrameNode(Opcodes.F_NEW, impLocals.length, impLocals, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new TypeInsnNode(Opcodes.NEW, "com/lothrazar/storagenetwork/network/RefreshFilterClientMessage"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FILTER_HANDLER, "getStacks", "()Ljava/util/List;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "com/lothrazar/storagenetwork/network/RefreshFilterClientMessage",
                "<init>", "(Ljava/util/List;)V", false));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "net/minecraft/network/protocol/common/custom/CustomPacketPayload"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/neoforged/neoforge/network/PacketDistributor",
                "sendToPlayer", "(L" + SERVER_PLAYER + ";Lnet/minecraft/network/protocol/common/custom/CustomPacketPayload;[Lnet/minecraft/network/protocol/common/custom/CustomPacketPayload;)V", false));
        il.add(new JumpInsnNode(Opcodes.GOTO, lFinish));

        // 2: SAVE_FITLER (bounds-checked)
        il.add(lSave);
        il.add(new FrameNode(Opcodes.F_NEW, baseLocals.length, baseLocals, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CAP_LINK, "getFilter", "()L" + FILTER_HANDLER + ";", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "value", "I"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "isValidSlot", "(L" + FILTER_HANDLER + ";I)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lFinish));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "value", "I"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "stack", "L" + ITEM_STACK + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "copy", "()L" + ITEM_STACK + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CAP_LINK, "setFilter", "(IL" + ITEM_STACK + ";)V", false));
        il.add(new JumpInsnNode(Opcodes.GOTO, lFinish));

        // 3: REDSTONE
        il.add(lRedstone);
        il.add(new FrameNode(Opcodes.F_NEW, baseLocals.length, baseLocals, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, CAP_LINK, "connectable", "L" + CONN_NODE + ";"));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lFinish));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, CAP_LINK, "connectable", "L" + CONN_NODE + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, CONN_NODE, "toggleNeedsRedstone", "()V", true));

        // finish: tile.setChanged(); player.connection.send(tile.getUpdatePacket());
        il.add(lFinish);
        il.add(new FrameNode(Opcodes.F_NEW, baseLocals.length, baseLocals, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, CONTAINER_FILTER, "tile", "L" + tileLink + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, tileLink, "setChanged", "()V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, SERVER_PLAYER, "connection",
                "Lnet/minecraft/server/network/ServerGamePacketListenerImpl;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, CONTAINER_FILTER, "tile", "L" + tileLink + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, tileLink, "getUpdatePacket",
                "()Lnet/minecraft/network/protocol/game/ClientboundBlockEntityDataPacket;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/network/ServerGamePacketListenerImpl",
                "send", "(Lnet/minecraft/network/protocol/Packet;)V", false));

        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{ctxType, cn.name, SERVER_PLAYER}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));
        addMarker(cn);
        return toBytes(cn);
    }

    static byte[] patchCableIOMessage(byte[] src) {
        ClassNode cn = new ClassNode();
        new ClassReader(src).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMarker(cn)) {
            boolean abiFixed = false;
            for (MethodNode m : cn.methods) {
                for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof MethodInsnNode mi && mi.owner.equals(FILTER_HANDLER)
                        && mi.name.equals("getStacks") && mi.desc.equals("()Lnet/minecraft/core/NonNullList;")) {
                        mi.desc = "()Ljava/util/List;";
                        abiFixed = true;
                    }
                }
            }
            return abiFixed ? toBytes(cn) : null;
        }
        MethodNode mn = findMethod(cn, "handleInternal",
                "(Lcom/lothrazar/storagenetwork/network/CableIOMessage;Lnet/neoforged/neoforge/network/handling/IPayloadContext;)V");
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        String ctxType = "net/neoforged/neoforge/network/handling/IPayloadContext";
        String enumType = "com/lothrazar/storagenetwork/network/CableIOMessage$CableMessageType";
        String tileConn = "com/lothrazar/storagenetwork/block/TileConnectable";
        String expMenu = "com/lothrazar/storagenetwork/block/cable/export/ContainerCableExportFilter";
        String impMenu = "com/lothrazar/storagenetwork/block/cable/inputfilter/ContainerCableImportFilter";
        String colMenu = "com/lothrazar/storagenetwork/block/collection/ContainerCollectionFilter";

        InsnList il = mn.instructions;
        LabelNode lChkImp = new LabelNode();
        LabelNode lChkCol = new LabelNode();
        LabelNode lAfterMenu = new LabelNode();
        LabelNode lRet = new LabelNode();
        LabelNode lNoRoot = new LabelNode();
        LabelNode lSync = new LabelNode();
        LabelNode lImport = new LabelNode();
        LabelNode lSave = new LabelNode();
        LabelNode lRedstone = new LabelNode();
        LabelNode lSyncOp = new LabelNode();
        LabelNode lSyncOpTxt = new LabelNode();
        LabelNode lSyncOpStk = new LabelNode();
        LabelNode lFinish = new LabelNode();
        LabelNode lImpLoop = new LabelNode();
        LabelNode lImpDone = new LabelNode();
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lSaveCol = new LabelNode();
        LabelNode lRedCol = new LabelNode();
        LabelNode lSyncNoRoot = new LabelNode();

        // 0=msg, 1=ctx, 2=player, 3=link, 4=tile, 5=connectable, 6=menu, 7=root, 8=id
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ctxType, "player", "()Lnet/minecraft/world/entity/player/Player;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, SERVER_PLAYER));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, SERVER_PLAYER, "containerMenu", "L" + ABSTRACT_MENU + ";"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));

        Object[] mLocals = new Object[]{cn.name, ctxType, SERVER_PLAYER, CAP_IO, tileConn, CONN_NODE_DEF, ABSTRACT_MENU};

        // Export
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, expMenu));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lChkImp));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, expMenu));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, expMenu, "cap", "L" + CAP_IO + ";"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, expMenu, "tile", "Lcom/lothrazar/storagenetwork/block/cable/export/TileCableExport;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new JumpInsnNode(Opcodes.GOTO, lAfterMenu));

        // Import
        il.add(lChkImp);
        il.add(new FrameNode(Opcodes.F_NEW, mLocals.length, mLocals, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, impMenu));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lChkCol));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, impMenu));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, impMenu, "cap", "L" + CAP_IO + ";"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, impMenu, "tile", "Lcom/lothrazar/storagenetwork/block/cable/inputfilter/TileCableImportFilter;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new JumpInsnNode(Opcodes.GOTO, lAfterMenu));

        // Collection
        il.add(lChkCol);
        il.add(new FrameNode(Opcodes.F_NEW, mLocals.length, mLocals, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, colMenu));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lAfterMenu));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, colMenu));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, colMenu, "cap", "L" + CONN_NODE_DEF + ";"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, colMenu, "tile", "Lcom/lothrazar/storagenetwork/block/collection/TileCollection;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));

        // tile null guard + id bounds check
        il.add(lAfterMenu);
        il.add(new FrameNode(Opcodes.F_NEW, mLocals.length, mLocals, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lNoRoot));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, CAP_IO, "connectable", "L" + CONN_NODE + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/lothrazar/storagenetwork/block/cable/CableHelpers",
                "getTileMainForConnectable", "(L" + CONN_NODE + ";)L" + TILE_MAIN + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));
        il.add(lNoRoot);
        Object[] bLocals = new Object[]{cn.name, ctxType, SERVER_PLAYER, CAP_IO, tileConn, CONN_NODE_DEF, ABSTRACT_MENU, TILE_MAIN};
        il.add(new FrameNode(Opcodes.F_NEW, bLocals.length, bLocals, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "id", "I"));
        il.add(new VarInsnNode(Opcodes.ISTORE, 8));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new JumpInsnNode(Opcodes.IFLT, lRet));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, enumType, "values", "()[L" + enumType + ";", false));
        il.add(new InsnNode(Opcodes.ARRAYLENGTH));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lRet));

        Object[] swLocals = new Object[]{cn.name, ctxType, SERVER_PLAYER, CAP_IO, tileConn, CONN_NODE_DEF, ABSTRACT_MENU, TILE_MAIN, Opcodes.INTEGER};
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new TableSwitchInsnNode(0, 6, lFinish, lSync, lImport, lSave, lRedstone, lSyncOp, lSyncOpTxt, lSyncOpStk));

        // 0: SYNC_DATA
        il.add(lSync);
        il.add(new FrameNode(Opcodes.F_NEW, swLocals.length, swLocals, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lFinish));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CAP_IO, "getPriority", "()I", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "value", "I"));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CAP_IO, "setPriority", "(I)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CAP_IO, "getFilter", "()L" + FILTER_HANDLER + ";", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "isAllowlist", "Z"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FILTER_HANDLER, "setIsAllowlist", "(Z)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lSyncNoRoot));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TILE_MAIN, "clearCache", "()V", false));
        il.add(lSyncNoRoot);
        il.add(new FrameNode(Opcodes.F_NEW, swLocals.length, swLocals, 0, new Object[]{}));
        il.add(new JumpInsnNode(Opcodes.GOTO, lFinish));

        // 1: IMPORT_FILTER (null guard + break when full)
        il.add(lImport);
        il.add(new FrameNode(Opcodes.F_NEW, swLocals.length, swLocals, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lFinish));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CAP_IO, "getFilter", "()L" + FILTER_HANDLER + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 9));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FILTER_HANDLER, "clear", "()V", false));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 10));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CAP_IO, "getStoredStacks", "(Z)Ljava/util/List;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 11));
        Object[] impLocals = new Object[]{
                cn.name, ctxType, SERVER_PLAYER, CAP_IO, tileConn, CONN_NODE_DEF, ABSTRACT_MENU, TILE_MAIN, Opcodes.INTEGER,
                FILTER_HANDLER, Opcodes.INTEGER, "java/util/Iterator"
        };
        il.add(lImpLoop);
        il.add(new FrameNode(Opcodes.F_NEW, impLocals.length, impLocals, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lImpDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, ITEM_STACK));
        il.add(new VarInsnNode(Opcodes.ASTORE, 12));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new VarInsnNode(Opcodes.ALOAD, 12));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FILTER_HANDLER, "exactStackAlreadyInList", "(L" + ITEM_STACK + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lImpLoop));
        il.add(lTryStart);
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        il.add(new VarInsnNode(Opcodes.ALOAD, 12));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "copy", "()L" + ITEM_STACK + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FILTER_HANDLER, "setStackInSlot", "(IL" + ITEM_STACK + ";)V", false));
        il.add(new IincInsnNode(10, 1));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FILTER_HANDLER, "getSlots", "()I", false));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lImpDone));
        il.add(lTryEnd);
        il.add(new JumpInsnNode(Opcodes.GOTO, lImpLoop));
        il.add(lCatch);
        il.add(new FrameNode(Opcodes.F_NEW, impLocals.length + 1, new Object[]{
                cn.name, ctxType, SERVER_PLAYER, CAP_IO, tileConn, CONN_NODE_DEF, ABSTRACT_MENU, TILE_MAIN, Opcodes.INTEGER,
                FILTER_HANDLER, Opcodes.INTEGER, "java/util/Iterator", ITEM_STACK
        }, 1, new Object[]{"java/lang/Exception"}));
        il.add(new VarInsnNode(Opcodes.ASTORE, 13));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "com/lothrazar/storagenetwork/StorageNetworkMod", "LOGGER",
                "Lorg/apache/logging/log4j/Logger;"));
        il.add(new LdcInsnNode("Exception saving filter slot "));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "org/apache/logging/log4j/Logger", "error",
                "(Ljava/lang/String;Ljava/lang/Object;)V", true));
        il.add(new JumpInsnNode(Opcodes.GOTO, lImpLoop));
        mn.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, "java/lang/Exception"));
        il.add(lImpDone);
        il.add(new FrameNode(Opcodes.F_NEW, impLocals.length, impLocals, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new TypeInsnNode(Opcodes.NEW, "com/lothrazar/storagenetwork/network/RefreshFilterClientMessage"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FILTER_HANDLER, "getStacks", "()Ljava/util/List;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "com/lothrazar/storagenetwork/network/RefreshFilterClientMessage",
                "<init>", "(Ljava/util/List;)V", false));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "net/minecraft/network/protocol/common/custom/CustomPacketPayload"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/neoforged/neoforge/network/PacketDistributor",
                "sendToPlayer", "(L" + SERVER_PLAYER + ";Lnet/minecraft/network/protocol/common/custom/CustomPacketPayload;[Lnet/minecraft/network/protocol/common/custom/CustomPacketPayload;)V", false));
        il.add(new JumpInsnNode(Opcodes.GOTO, lFinish));

        // 2: SAVE_FITLER (bounds-checked for both link and connectable)
        il.add(lSave);
        il.add(new FrameNode(Opcodes.F_NEW, swLocals.length, swLocals, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lSaveCol));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CAP_IO, "getFilter", "()L" + FILTER_HANDLER + ";", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "value", "I"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "isValidSlot", "(L" + FILTER_HANDLER + ";I)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lFinish));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "value", "I"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "stack", "L" + ITEM_STACK + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "copy", "()L" + ITEM_STACK + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CAP_IO, "setFilter", "(IL" + ITEM_STACK + ";)V", false));
        il.add(new JumpInsnNode(Opcodes.GOTO, lFinish));
        il.add(lSaveCol);
        il.add(new FrameNode(Opcodes.F_NEW, swLocals.length, swLocals, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lFinish));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CONN_NODE_DEF, "getFilter", "()L" + FILTER_HANDLER + ";", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "value", "I"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "isValidSlot", "(L" + FILTER_HANDLER + ";I)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lFinish));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "value", "I"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "stack", "L" + ITEM_STACK + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "copy", "()L" + ITEM_STACK + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CONN_NODE_DEF, "setFilter", "(IL" + ITEM_STACK + ";)V", false));
        il.add(new JumpInsnNode(Opcodes.GOTO, lFinish));

        // 3: REDSTONE
        il.add(lRedstone);
        il.add(new FrameNode(Opcodes.F_NEW, swLocals.length, swLocals, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRedCol));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CAP_IO, "toggleNeedsRedstone", "()V", false));
        il.add(lRedCol);
        il.add(new FrameNode(Opcodes.F_NEW, swLocals.length, swLocals, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lFinish));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CONN_NODE_DEF, "toggleNeedsRedstone", "()V", false));
        il.add(new JumpInsnNode(Opcodes.GOTO, lFinish));

        // 4: SYNC_OP
        il.add(lSyncOp);
        il.add(new FrameNode(Opcodes.F_NEW, swLocals.length, swLocals, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lFinish));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "value", "I"));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, CAP_IO, "operationType", "I"));
        il.add(new JumpInsnNode(Opcodes.GOTO, lFinish));

        // 5: SYNC_OP_TEXT
        il.add(lSyncOpTxt);
        il.add(new FrameNode(Opcodes.F_NEW, swLocals.length, swLocals, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lFinish));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "value", "I"));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, CAP_IO, "operationLimit", "I"));
        il.add(new JumpInsnNode(Opcodes.GOTO, lFinish));

        // 6: SYNC_OP_STACK
        il.add(lSyncOpStk);
        il.add(new FrameNode(Opcodes.F_NEW, swLocals.length, swLocals, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lFinish));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "stack", "L" + ITEM_STACK + ";"));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, CAP_IO, "operationStack", "L" + ITEM_STACK + ";"));

        // finish
        il.add(lFinish);
        il.add(new FrameNode(Opcodes.F_NEW, swLocals.length, swLocals, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, tileConn, "setChanged", "()V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, SERVER_PLAYER, "connection",
                "Lnet/minecraft/server/network/ServerGamePacketListenerImpl;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, tileConn, "getUpdatePacket",
                "()Lnet/minecraft/network/protocol/game/ClientboundBlockEntityDataPacket;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/server/network/ServerGamePacketListenerImpl",
                "send", "(Lnet/minecraft/network/protocol/Packet;)V", false));

        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{cn.name, ctxType, SERVER_PLAYER}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));
        addMarker(cn);
        return toBytes(cn);
    }

    static byte[] patchCableProcessMessage(byte[] src) {
        ClassNode cn = new ClassNode();
        new ClassReader(src).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMarker(cn)) return null;
        MethodNode mn = findMethod(cn, "handleInternal",
                "(Lcom/lothrazar/storagenetwork/network/CableProcessMessage;Lnet/neoforged/neoforge/network/handling/IPayloadContext;)V");
        // Insert bounds check for message.id right before ProcessMessageType.values()[msg.id]
        // and replace unsafe setStackInSlot / DIRECTIONS[msg.value] inside tableswitch targets.
        AbstractInsnNode idTarget = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.INVOKESTATIC) {
                MethodInsnNode mi = (MethodInsnNode) n;
                if (mi.owner.endsWith("ProcessMessageType") && mi.name.equals("values")) {
                    idTarget = n;
                    break;
                }
            }
        }
        if (idTarget == null) throw new IllegalStateException("CableProcessMessage: missing ProcessMessageType.values()");
        LabelNode lIdOk = new LabelNode();
        Object[] swLocals = new Object[]{
                cn.name,
                "net/neoforged/neoforge/network/handling/IPayloadContext",
                SERVER_PLAYER,
                "com/lothrazar/storagenetwork/block/cable/processing/ContainerCableProcess",
                "com/lothrazar/storagenetwork/block/cable/processing/TileCableProcess",
                "com/lothrazar/storagenetwork/block/cable/processing/CapabilityProcessingDefault",
                "com/lothrazar/storagenetwork/block/cable/processing/ProcessRequestModel"
        };
        InsnList idGuard = new InsnList();
        idGuard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        idGuard.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "id", "I"));
        idGuard.add(new JumpInsnNode(Opcodes.IFLT, lIdOk)); // jump to return label? Wait create lBad
        // Better: rewrite via clean return label
        LabelNode lBad = new LabelNode();
        idGuard.clear();
        idGuard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        idGuard.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "id", "I"));
        idGuard.add(new JumpInsnNode(Opcodes.IFLT, lBad));
        idGuard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        idGuard.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "id", "I"));
        idGuard.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
                "com/lothrazar/storagenetwork/network/CableProcessMessage$ProcessMessageType", "values",
                "()[Lcom/lothrazar/storagenetwork/network/CableProcessMessage$ProcessMessageType;", false));
        idGuard.add(new InsnNode(Opcodes.ARRAYLENGTH));
        idGuard.add(new JumpInsnNode(Opcodes.IF_ICMPLT, lIdOk));
        idGuard.add(lBad);
        idGuard.add(new FrameNode(Opcodes.F_NEW, swLocals.length, swLocals, 0, new Object[]{}));
        idGuard.add(new InsnNode(Opcodes.RETURN));
        idGuard.add(lIdOk);
        idGuard.add(new FrameNode(Opcodes.F_NEW, swLocals.length, swLocals, 0, new Object[]{}));
        mn.instructions.insertBefore(idTarget, idGuard);

        // Guard slot index for SAVE_FILTER_IN/OUT and direction index for SET_INPUT_FACE/SET_OUTPUT_FACE
        String procCap = "com/lothrazar/storagenetwork/block/cable/processing/CapabilityProcessingDefault";
        String procModel = "com/lothrazar/storagenetwork/block/cable/processing/ProcessRequestModel";
        Object[] fullLocals = new Object[]{
                cn.name,
                "net/neoforged/neoforge/network/handling/IPayloadContext",
                SERVER_PLAYER,
                "com/lothrazar/storagenetwork/block/cable/processing/ContainerCableProcess",
                "com/lothrazar/storagenetwork/block/cable/processing/TileCableProcess",
                procCap,
                procModel,
                "com/lothrazar/storagenetwork/network/CableProcessMessage$ProcessMessageType"
        };
        int slotGuards = 0, dirGuards = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.INVOKEVIRTUAL) {
                MethodInsnNode mi = (MethodInsnNode) n;
                if (mi.owner.equals(FILTER_HANDLER) && mi.name.equals("setStackInSlot")) {
                    // Find start of this case: aload 5; invokevirtual getFilters/getFiltersOut
                    AbstractInsnNode p = n;
                    while (p != null && !(p.getOpcode() == Opcodes.ALOAD && ((VarInsnNode) p).var == 5)) {
                        p = p.getPrevious();
                    }
                    AbstractInsnNode next = nextReal(n);
                    if (p != null && next instanceof JumpInsnNode gotoFinish) {
                        String getMethod = ((MethodInsnNode) nextReal(p)).name;
                        InsnList sg = new InsnList();
                        sg.add(new VarInsnNode(Opcodes.ALOAD, 5));
                        sg.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, procCap, getMethod, "()L" + FILTER_HANDLER + ";", false));
                        sg.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        sg.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "value", "I"));
                        sg.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "isValidSlot", "(L" + FILTER_HANDLER + ";I)Z", false));
                        sg.add(new JumpInsnNode(Opcodes.IFEQ, gotoFinish.label));
                        mn.instructions.insertBefore(p, sg);
                        slotGuards++;
                    }
                } else if (mi.owner.equals(procModel) && (mi.name.equals("setInputFace") || mi.name.equals("setOutputFace"))) {
                    AbstractInsnNode p = n;
                    while (p != null && !(p.getOpcode() == Opcodes.ALOAD && ((VarInsnNode) p).var == 6)) {
                        p = p.getPrevious();
                    }
                    AbstractInsnNode next = nextReal(n);
                    if (p != null && next instanceof JumpInsnNode gotoFinish) {
                        InsnList dg = new InsnList();
                        dg.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        dg.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "value", "I"));
                        dg.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "isValidDirIndex", "(I)Z", false));
                        dg.add(new JumpInsnNode(Opcodes.IFEQ, gotoFinish.label));
                        mn.instructions.insertBefore(p, dg);
                        dirGuards++;
                    }
                }
            }
        }
        if (slotGuards != 2 || dirGuards != 2) {
            throw new IllegalStateException("CableProcessMessage: slotGuards=" + slotGuards + " dirGuards=" + dirGuards);
        }
        // Note: existing case labels already have F_NEW frames before p; inserting before p places guard right after the frame,
        // wait — check! If LabelNode is immediately before p, insertBefore(p) inserts BETWEEN label/frame and p!
        // That's exactly what we want so jumps to the case label hit the guard!
        addMarker(cn);
        return toBytes(cn);
    }

    static byte[] patchSettingsSyncMessage(byte[] src) {
        ClassNode cn = new ClassNode();
        new ClassReader(src).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMarker(cn)) return null;

        // 1) read(): EnumSortType.values()[buf.readInt()] -> OalgoSsnV25Helper.safeSortType(buf.readInt())
        MethodNode readMn = findMethod(cn, "read",
                "(Lnet/minecraft/network/RegistryFriendlyByteBuf;)Lcom/lothrazar/storagenetwork/network/SettingsSyncMessage;");
        boolean readPatched = false;
        for (AbstractInsnNode n = readMn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.INVOKESTATIC) {
                MethodInsnNode mi = (MethodInsnNode) n;
                if (mi.owner.equals(SORT_TYPE) && mi.name.equals("values")) {
                    AbstractInsnNode aaload = n;
                    while (aaload != null && aaload.getOpcode() != Opcodes.AALOAD) {
                        aaload = aaload.getNext();
                    }
                    if (aaload != null) {
                        readMn.instructions.remove(n);
                        readMn.instructions.set(aaload, new MethodInsnNode(Opcodes.INVOKESTATIC,
                                HELPER, "safeSortType", "(I)L" + SORT_TYPE + ";", false));
                        readPatched = true;
                        break;
                    }
                }
            }
        }
        if (!readPatched) throw new IllegalStateException("SettingsSyncMessage.read: missing EnumSortType.values()");

        // 2) lambda$handle$0(): guard hasChunkAt(message.pos) before getBlockEntity AND handle ContainerNetworkExpandedRemote
        MethodNode h = findMethod(cn, "lambda$handle$0",
                "(Lnet/neoforged/neoforge/network/handling/IPayloadContext;Lcom/lothrazar/storagenetwork/network/SettingsSyncMessage;)V");
        boolean chunkGuarded = false;
        boolean expandedHandled = false;
        for (AbstractInsnNode n = h.instructions.getFirst(); n != null; n = n.getNext()) {
            if (!chunkGuarded && n.getOpcode() == Opcodes.INVOKEVIRTUAL) {
                MethodInsnNode mi = (MethodInsnNode) n;
                if (mi.name.equals("getBlockEntity") && mi.desc.equals("(L" + BLOCK_POS + ";)L" + BLOCK_ENTITY + ";")) {
                    // Find start of `player.level().getBlockEntity(message.pos)` (aload 2)
                    AbstractInsnNode p = n;
                    while (p != null && !(p.getOpcode() == Opcodes.ALOAD && ((VarInsnNode) p).var == 2)) {
                        p = p.getPrevious();
                    }
                    if (p != null) {
                        LabelNode lLoaded = new LabelNode();
                        InsnList cg = new InsnList();
                        cg.add(new VarInsnNode(Opcodes.ALOAD, 1));
                        cg.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "pos", "L" + BLOCK_POS + ";"));
                        cg.add(new JumpInsnNode(Opcodes.IFNULL, lLoaded)); // null shouldn't happen since targetTileEntity checked
                        cg.add(new VarInsnNode(Opcodes.ALOAD, 2));
                        cg.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SERVER_PLAYER, "level",
                                "()Lnet/minecraft/server/level/ServerLevel;", false));
                        cg.add(new VarInsnNode(Opcodes.ALOAD, 1));
                        cg.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "pos", "L" + BLOCK_POS + ";"));
                        cg.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "hasChunkAt", "(L" + BLOCK_POS + ";)Z", false));
                        cg.add(new JumpInsnNode(Opcodes.IFNE, lLoaded));
                        cg.add(new InsnNode(Opcodes.RETURN));
                        cg.add(lLoaded);
                        cg.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{
                                "net/neoforged/neoforge/network/handling/IPayloadContext", cn.name, SERVER_PLAYER
                        }, 0, new Object[]{}));
                        h.instructions.insertBefore(p, cg);
                        chunkGuarded = true;
                    }
                }
            }
        }
        // Before final RETURN, call handleExpandedRemoteSettings (no-op unless containerMenu instanceof ContainerNetworkExpandedRemote)
        AbstractInsnNode lastRet = h.instructions.getLast();
        while (lastRet != null && lastRet.getOpcode() != Opcodes.RETURN) lastRet = lastRet.getPrevious();
        if (lastRet != null) {
            InsnList ex = new InsnList();
            ex.add(new VarInsnNode(Opcodes.ALOAD, 2));
            ex.add(new VarInsnNode(Opcodes.ALOAD, 1));
            ex.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "sort", "L" + SORT_TYPE + ";"));
            ex.add(new VarInsnNode(Opcodes.ALOAD, 1));
            ex.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "direction", "Z"));
            ex.add(new VarInsnNode(Opcodes.ALOAD, 1));
            ex.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "jeiSync", "Z"));
            ex.add(new VarInsnNode(Opcodes.ALOAD, 1));
            ex.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "autoFocus", "Z"));
            ex.add(new VarInsnNode(Opcodes.ALOAD, 1));
            ex.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "fullStackCraft", "Z"));
            ex.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "handleExpandedRemoteSettings",
                    "(L" + SERVER_PLAYER + ";L" + SORT_TYPE + ";ZZZZ)V", false));
            h.instructions.insertBefore(lastRet, ex);
            expandedHandled = true;
        }
        if (!chunkGuarded || !expandedHandled) {
            throw new IllegalStateException("SettingsSyncMessage: chunk=" + chunkGuarded + " exp=" + expandedHandled);
        }
        addMarker(cn);
        return toBytes(cn);
    }

    static byte[] patchDimPos(byte[] src) {
        ClassNode cn = new ClassNode();
        new ClassReader(src).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMarker(cn)) return null;

        // 1) stringDimensionLookup(Identifier, MinecraftServer): null guard on s and serv
        MethodNode m1 = findMethod(cn, "stringDimensionLookup",
                "(Lnet/minecraft/resources/Identifier;Lnet/minecraft/server/MinecraftServer;)Lnet/minecraft/server/level/ServerLevel;");
        LabelNode lOk = new LabelNode();
        InsnList g = new InsnList();
        g.add(new VarInsnNode(Opcodes.ALOAD, 0));
        g.add(new JumpInsnNode(Opcodes.IFNULL, lOk));
        g.add(new VarInsnNode(Opcodes.ALOAD, 1));
        g.add(new JumpInsnNode(Opcodes.IFNONNULL, lOk)); // wait don't jump to lOk if null! Fix below
        // rewrite cleanly:
        g.clear();
        LabelNode lProceed = new LabelNode();
        LabelNode lNull = new LabelNode();
        g.add(new VarInsnNode(Opcodes.ALOAD, 0));
        g.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
        g.add(new VarInsnNode(Opcodes.ALOAD, 1));
        g.add(new JumpInsnNode(Opcodes.IFNONNULL, lProceed));
        g.add(lNull);
        g.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{
                "net/minecraft/resources/Identifier", "net/minecraft/server/MinecraftServer"}, 0, new Object[]{}));
        g.add(new InsnNode(Opcodes.ACONST_NULL));
        g.add(new InsnNode(Opcodes.ARETURN));
        g.add(lProceed);
        g.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{
                "net/minecraft/resources/Identifier", "net/minecraft/server/MinecraftServer"}, 0, new Object[]{}));
        m1.instructions.insert(g);

        // 2) equals(Level, BlockPos): check world AND pos (cross-dimension TileMain collision fix)
        MethodNode m2 = findMethod(cn, "equals", "(L" + LEVEL + ";L" + BLOCK_POS + ";)Z");
        m2.instructions.clear();
        m2.localVariables = null;
        LabelNode lFalse = new LabelNode();
        m2.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m2.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, DIM_POS, "world", "L" + LEVEL + ";"));
        m2.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        m2.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OBJECTS_GUAVA, "equal",
                "(Ljava/lang/Object;Ljava/lang/Object;)Z", false));
        m2.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
        m2.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        m2.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, DIM_POS, "pos", "L" + BLOCK_POS + ";"));
        m2.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        m2.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OBJECTS_GUAVA, "equal",
                "(Ljava/lang/Object;Ljava/lang/Object;)Z", false));
        m2.instructions.add(new InsnNode(Opcodes.IRETURN));
        m2.instructions.add(lFalse);
        m2.instructions.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{DIM_POS, LEVEL, BLOCK_POS}, 0, new Object[]{}));
        m2.instructions.add(new InsnNode(Opcodes.ICONST_0));
        m2.instructions.add(new InsnNode(Opcodes.IRETURN));

        // 3) equals(Object): replace String.equals with Objects.equal for nullable dimension
        MethodNode m3 = findMethod(cn, "equals", "(Ljava/lang/Object;)Z");
        boolean replacedDimEq = false;
        for (AbstractInsnNode n = m3.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.INVOKEVIRTUAL) {
                MethodInsnNode mi = (MethodInsnNode) n;
                if (mi.owner.equals("java/lang/String") && mi.name.equals("equals")) {
                    m3.instructions.set(n, new MethodInsnNode(Opcodes.INVOKESTATIC, OBJECTS_GUAVA, "equal",
                            "(Ljava/lang/Object;Ljava/lang/Object;)Z", false));
                    replacedDimEq = true;
                    break;
                }
            }
        }
        if (!replacedDimEq) throw new IllegalStateException("DimPos.equals(Object): String.equals not found");

        addMarker(cn);
        return toBytes(cn);
    }

    static byte[] patchRemoteHelpers(byte[] src) {
        ClassNode cn = new ClassNode();
        new ClassReader(src).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMarker(cn)) return null;
        MethodNode mn = findMethod(cn, "openRemote",
                "(L" + LEVEL + ";Lnet/minecraft/world/entity/player/Player;L" + ITEM_STACK + ";Lnet/minecraft/world/MenuProvider;)Z");
        // After logging "Missing dimension key ..." (which falls through to serverTargetWorld.isAreaLoaded -> NPE!), insert `iconst_0; ireturn`.
        boolean patched = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            boolean isLog = (n.getOpcode() == Opcodes.LDC && String.valueOf(((LdcInsnNode) n).cst).startsWith("Missing dimension key"))
                    || (n instanceof InvokeDynamicInsnNode idi && idi.bsmArgs != null && idi.bsmArgs.length > 0
                        && String.valueOf(idi.bsmArgs[0]).startsWith("Missing dimension key"));
            if (isLog) {
                AbstractInsnNode cur = n;
                while (cur != null && !(cur.getOpcode() == Opcodes.INVOKEINTERFACE
                        && ((MethodInsnNode) cur).name.equals("error"))) {
                    cur = cur.getNext();
                }
                if (cur != null) {
                    InsnList ret = new InsnList();
                    ret.add(new InsnNode(Opcodes.ICONST_0));
                    ret.add(new InsnNode(Opcodes.IRETURN));
                    mn.instructions.insert(cur, ret);
                    patched = true;
                    break;
                }
            }
        }
        if (!patched) throw new IllegalStateException("RemoteHelpers.openRemote: Missing dimension key log not found");
        addMarker(cn);
        return toBytes(cn);
    }

    static byte[] patchNetworkModuleDefault(byte[] src) {
        ClassNode cn = new ClassNode();
        new ClassReader(src).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMarker(cn)) return null;
        MethodNode mn = findMethod(cn, "addConnectables", "(L" + DIM_POS + ";Ljava/util/Set;L" + DIM_POS + ";Z)V");
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "addConnectablesBfs",
                "(L" + DIM_POS + ";Ljava/util/Set;L" + DIM_POS + ";Z)V", false));
        mn.instructions.add(new InsnNode(Opcodes.RETURN));
        addMarker(cn);
        return toBytes(cn);
    }

    static byte[] patchUtilInventory(byte[] src) {
        ClassNode cn = new ClassNode();
        new ClassReader(src).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMarker(cn)) return null;

        // 1) countHowMany: if (inv == null) return 0;
        MethodNode m1 = findMethod(cn, "countHowMany", "(L" + IITEM_HANDLER + ";L" + ITEM_STACK + ";)I");
        {
            LabelNode lOk = new LabelNode();
            InsnList g = new InsnList();
            g.add(new VarInsnNode(Opcodes.ALOAD, 0));
            g.add(new JumpInsnNode(Opcodes.IFNONNULL, lOk));
            g.add(new InsnNode(Opcodes.ICONST_0));
            g.add(new InsnNode(Opcodes.IRETURN));
            g.add(lOk);
            g.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{IITEM_HANDLER, ITEM_STACK}, 0, new Object[]{}));
            m1.instructions.insert(g);
        }

        // 2) containsAtLeastHowManyNeeded: if (inv == null) return minimumCount;
        MethodNode m2 = findMethod(cn, "containsAtLeastHowManyNeeded", "(L" + IITEM_HANDLER + ";L" + ITEM_STACK + ";I)I");
        {
            LabelNode lOk = new LabelNode();
            InsnList g = new InsnList();
            g.add(new VarInsnNode(Opcodes.ALOAD, 0));
            g.add(new JumpInsnNode(Opcodes.IFNONNULL, lOk));
            g.add(new VarInsnNode(Opcodes.ILOAD, 2));
            g.add(new InsnNode(Opcodes.IRETURN));
            g.add(lOk);
            g.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{IITEM_HANDLER, ITEM_STACK, Opcodes.INTEGER}, 0, new Object[]{}));
            m2.instructions.insert(g);
        }

        // 3) extractItem: rewrite cleanly so simulate=true never loops on the same slot / dupes simulated count!
        MethodNode m3 = findMethod(cn, "extractItem",
                "(L" + IITEM_HANDLER + ";Lcom/lothrazar/storagenetwork/api/capabilities/ItemStackMatcherDefault;IZ)L" + ITEM_STACK + ";");
        m3.instructions.clear();
        m3.tryCatchBlocks.clear();
        m3.localVariables = null;
        String matcherCls = "com/lothrazar/storagenetwork/api/capabilities/ItemStackMatcherDefault";
        LabelNode lEmpty = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lNext = new LabelNode();
        LabelNode lSim = new LabelNode();
        LabelNode lCheckDone = new LabelNode();
        InsnList il = m3.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lEmpty));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lEmpty));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFLE, lEmpty));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4)); // extracted
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5)); // i
        Object[] loopLocals = new Object[]{IITEM_HANDLER, matcherCls, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER};
        il.add(lLoop);
        il.add(new FrameNode(Opcodes.F_NEW, loopLocals.length, loopLocals, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, IITEM_HANDLER, "getSlots", "()I", true));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lEmpty));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, IITEM_HANDLER, "getStackInSlot", "(I)L" + ITEM_STACK + ";", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, matcherCls, "match", "(L" + ITEM_STACK + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new VarInsnNode(Opcodes.ISTORE, 7)); // need
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, IITEM_HANDLER, "extractItem", "(IIZ)L" + ITEM_STACK + ";", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8)); // ex
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lNext));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "getCount", "()I", false));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPLT, lNext));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "copyWithCount", "(I)L" + ITEM_STACK + ";", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lNext);
        il.add(new FrameNode(Opcodes.F_NEW, loopLocals.length, loopLocals, 0, new Object[]{}));
        il.add(new IincInsnNode(5, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        il.add(lEmpty);
        il.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{IITEM_HANDLER, matcherCls, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[]{}));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, ITEM_STACK, "EMPTY", "L" + ITEM_STACK + ";"));
        il.add(new InsnNode(Opcodes.ARETURN));

        addMarker(cn);
        return toBytes(cn);
    }

    static byte[] patchCapabilityImportExportDefault(byte[] src) {
        ClassNode cn = new ClassNode();
        new ClassReader(src).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMarker(cn)) return null;

        // 1) runExport: guard this.inventoryFace == null before offset()
        MethodNode mExp = findMethod(cn, "runExport",
                "(Lcom/lothrazar/storagenetwork/api/network/BlockEntityMainNetwork;)Lcom/lothrazar/storagenetwork/api/batch/RequestBatch;");
        boolean expGuarded = false;
        for (AbstractInsnNode n = mExp.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.GETFIELD && ((FieldInsnNode) n).name.equals("connectable")) {
                AbstractInsnNode p = n.getPrevious();
                LabelNode lHasFace = new LabelNode();
                InsnList g = new InsnList();
                g.add(new VarInsnNode(Opcodes.ALOAD, 0));
                g.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "inventoryFace", "L" + DIRECTION + ";"));
                g.add(new JumpInsnNode(Opcodes.IFNONNULL, lHasFace));
                g.add(new VarInsnNode(Opcodes.ALOAD, 2)); // return empty requestBatch
                g.add(new InsnNode(Opcodes.ARETURN));
                g.add(lHasFace);
                // Frame: locals 0=this,1=main,2=batch,3=iter,4=matcher,5=request,6=stockMode(I)
                g.add(new FrameNode(Opcodes.F_NEW, 7, new Object[]{
                        cn.name,
                        "com/lothrazar/storagenetwork/api/network/BlockEntityMainNetwork",
                        "com/lothrazar/storagenetwork/api/batch/RequestBatch",
                        "java/util/Iterator",
                        "com/lothrazar/storagenetwork/api/capabilities/ItemStackMatcher",
                        "com/lothrazar/storagenetwork/api/batch/Request",
                        Opcodes.INTEGER
                }, 0, new Object[]{}));
                mExp.instructions.insertBefore(p, g);
                expGuarded = true;
                break;
            }
        }
        if (!expGuarded) throw new IllegalStateException("CapabilityImportExportDefault.runExport: inventoryFace not found");

        // 2) runImport: when !voidEnabled && leftover > 0, call OalgoSsnV25Helper.returnLeftover(...)
        MethodNode mImp = findMethod(cn, "runImport",
                "(Lcom/lothrazar/storagenetwork/api/network/BlockEntityMainNetwork;)V");
        boolean impPatched = false;
        for (AbstractInsnNode n = mImp.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.LDC && "Void upgrade destroyed {} x {} at {}".equals(((LdcInsnNode) n).cst)) {
                // Immediately before the `iload 9; ifeq <target>` guard (voidEnabled check):
                AbstractInsnNode p = n;
                while (p != null && !(p.getOpcode() == Opcodes.ILOAD && ((VarInsnNode) p).var == 9)) {
                    p = p.getPrevious();
                }
                if (p != null) {
                    AbstractInsnNode ifeq = nextReal(p);
                    if (ifeq instanceof JumpInsnNode ji) {
                        LabelNode lDone = ji.label;
                        LabelNode lVoid = new LabelNode();
                        // Replace: if (!voidEnabled) { if (leftover > 0) returnLeftover(...); goto done; } else if (leftover > 0) log...
                        Object[] locals = new Object[]{
                                cn.name,
                                "com/lothrazar/storagenetwork/api/network/BlockEntityMainNetwork",
                                IITEM_HANDLER,
                                Opcodes.INTEGER,
                                ITEM_STACK,
                                Opcodes.INTEGER,
                                ITEM_STACK,
                                Opcodes.INTEGER,
                                Opcodes.INTEGER,
                                Opcodes.INTEGER,
                                Opcodes.INTEGER,
                                ITEM_STACK,
                                Opcodes.INTEGER
                        };
                        InsnList r = new InsnList();
                        r.add(new VarInsnNode(Opcodes.ILOAD, 9));
                        r.add(new JumpInsnNode(Opcodes.IFNE, lVoid));
                        r.add(new VarInsnNode(Opcodes.ALOAD, 2)); // itemHandler
                        r.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        r.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "connectable", "L" + CONN_NODE + ";"));
                        r.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, CONN_NODE, "getPos", "()L" + DIM_POS + ";", true));
                        r.add(new VarInsnNode(Opcodes.ALOAD, 11)); // actuallyExtracted
                        r.add(new VarInsnNode(Opcodes.ILOAD, 12)); // leftover
                        r.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "returnLeftover",
                                "(L" + IITEM_HANDLER + ";L" + DIM_POS + ";L" + ITEM_STACK + ";I)V", false));
                        r.add(new JumpInsnNode(Opcodes.GOTO, lDone));
                        r.add(lVoid);
                        r.add(new FrameNode(Opcodes.F_NEW, locals.length, locals, 0, new Object[]{}));
                        mImp.instructions.insertBefore(p, r);
                        impPatched = true;
                        break;
                    }
                }
            }
        }
        if (!impPatched) throw new IllegalStateException("CapabilityImportExportDefault.runImport: void log not found");
        addMarker(cn);
        return toBytes(cn);
    }

    static byte[] patchCapabilityUtil(byte[] src) {
        ClassNode cn = new ClassNode();
        new ClassReader(src).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMarker(cn)) return null;
        MethodNode mn = findMethod(cn, "isFluid", "(L" + DIRECTION + ";L" + LEVEL + ";L" + BLOCK_POS + ";)Z");
        boolean patched = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.INVOKESTATIC) {
                MethodInsnNode mi = (MethodInsnNode) n;
                if (mi.owner.equals(cn.name) && mi.name.equals("item")) {
                    mi.name = "fluid";
                    mi.desc = "(L" + LEVEL + ";L" + BLOCK_POS + ";L" + DIRECTION + ";)Lcom/lothrazar/library/cap/compat/IFluidHandler;";
                    patched = true;
                    break;
                }
            }
        }
        if (!patched) throw new IllegalStateException("CapabilityUtil.isFluid: item() call not found");
        addMarker(cn);
        return toBytes(cn);
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0]; // check | apply
        Path inDir = Path.of(args[1]);
        Path outDir = Path.of(args[2]);
        Files.createDirectories(outDir);

        Map<String, byte[]> entries = new LinkedHashMap<>();
        try (DirectoryStream<Path> ds = Files.newDirectoryStream(inDir)) {
            for (Path p : ds) {
                String key = p.getFileName().toString();
                if (key.endsWith(".class")) {
                    entries.put(key.replace("__", "/"), Files.readAllBytes(p));
                }
            }
        }

        int pending = 0;
        Map<String, byte[]> out = new LinkedHashMap<>();

        if (!Files.exists(inDir.resolve("OalgoSsnV25Helper.present"))) {
            out.put(HELPER + ".class", buildHelperClean());
            pending++;
        }

        String[][] specs = new String[][]{
                {"com/lothrazar/storagenetwork/block/AbstractNetworkScreen.class", "ans"},
                {"com/lothrazar/storagenetwork/gui/components/TextboxInteger.class", "tb"},
                {"com/lothrazar/storagenetwork/gui/DefaultNetworkWidget.class", "dnw"},
                {"com/lothrazar/storagenetwork/block/cable/export/ScreenCableExportFilter.class", "f_exp"},
                {"com/lothrazar/storagenetwork/block/cable/inputfilter/ScreenCableImportFilter.class", "f_imp"},
                {"com/lothrazar/storagenetwork/block/cable/linkfilter/ScreenCableFilter.class", "f_lnk"},
                {"com/lothrazar/storagenetwork/block/cable/processing/ScreenCableProcess.class", "f_prc"},
                {"com/lothrazar/storagenetwork/block/collection/ScreenCollectionFilter.class", "f_col"},
                {"com/lothrazar/storagenetwork/network/InsertMessage.class", "ins"},
                {"com/lothrazar/storagenetwork/network/CableDataMessage.class", "cd"},
                {"com/lothrazar/storagenetwork/network/CableIOMessage.class", "cio"},
                {"com/lothrazar/storagenetwork/network/CableProcessMessage.class", "cp"},
                {"com/lothrazar/storagenetwork/network/SettingsSyncMessage.class", "ss"},
                {"com/lothrazar/storagenetwork/api/DimPos.class", "dp"},
                {"com/lothrazar/storagenetwork/item/remote/RemoteHelpers.class", "rh"},
                {"com/lothrazar/storagenetwork/block/main/NetworkModuleDefault.class", "nmd"},
                {"com/lothrazar/storagenetwork/api/util/UtilInventory.class", "ui"},
                {"com/lothrazar/storagenetwork/api/capabilities/CapabilityImportExportDefault.class", "cie"},
                {"com/lothrazar/library/util/CapabilityUtil.class", "cu"},
        };

        for (String[] sp : specs) {
            String path = sp[0];
            String tag = sp[1];
            byte[] src = entries.get(path);
            if (src == null) throw new IllegalStateException("Missing extracted class: " + path);
            byte[] res = switch (tag) {
                case "ans" -> patchAbstractNetworkScreen(src);
                case "tb" -> patchTextboxInteger(src);
                case "dnw" -> patchDefaultNetworkWidget(src);
                case "f_exp" -> patchFilterScreen(src, "mouseClicked", "(Lnet/minecraft/client/input/MouseButtonEvent;Z)Z", 7, true);
                case "f_imp" -> patchFilterScreen(src, "mouseClicked", "(Lnet/minecraft/client/input/MouseButtonEvent;Z)Z", 7, true);
                case "f_lnk" -> patchFilterScreen(src, "mouseClicked", "(Lnet/minecraft/client/input/MouseButtonEvent;Z)Z", 7, false);
                case "f_prc" -> patchFilterScreen(src, "handleGridClick",
                        "(Ljava/util/List;Lcom/lothrazar/storagenetwork/api/capabilities/FilterItemStackHandler;Lcom/lothrazar/storagenetwork/network/CableProcessMessage$ProcessMessageType;DDILnet/minecraft/world/item/ItemStack;)Z",
                        8, false);
                case "f_col" -> patchFilterScreen(src, "mouseClicked", "(Lnet/minecraft/client/input/MouseButtonEvent;Z)Z", 7, false);
                case "ins" -> patchInsertMessage(src);
                case "cd" -> patchCableDataMessage(src);
                case "cio" -> patchCableIOMessage(src);
                case "cp" -> patchCableProcessMessage(src);
                case "ss" -> patchSettingsSyncMessage(src);
                case "dp" -> patchDimPos(src);
                case "rh" -> patchRemoteHelpers(src);
                case "nmd" -> patchNetworkModuleDefault(src);
                case "ui" -> patchUtilInventory(src);
                case "cie" -> patchCapabilityImportExportDefault(src);
                case "cu" -> patchCapabilityUtil(src);
                default -> throw new IllegalStateException("Unknown tag: " + tag);
            };
            if (res != null) {
                out.put(path, res);
                pending++;
            }
        }

        if (mode.equals("apply")) {
            for (Map.Entry<String, byte[]> e : out.entrySet()) {
                Files.write(outDir.resolve(e.getKey().replace("/", "__")), e.getValue());
            }
        }
        System.out.println("PENDING=" + pending);
    }
}
"""

HELPER_ENTRY = "com/lothrazar/storagenetwork/OalgoSsnV25Helper.class"
FIXED_DT = (2026, 1, 1, 0, 0, 0)


def _compile_patcher(work: Path) -> tuple[Path, str, str]:
    asm_cp = find_asm_classpath()
    javac = find_java_tool("javac")
    java = find_java_tool("java")
    src = work / "PatchSsnV25.java"
    cls = work / "cls"
    cls.mkdir(parents=True, exist_ok=True)
    src.write_text(JAVA_PATCHER, encoding="utf-8")
    r = subprocess.run(
        [javac, "-cp", asm_cp, "-d", str(cls), str(src)],
        capture_output=True, text=True,
    )
    if r.returncode != 0:
        raise RuntimeError(f"javac failed:\n{r.stdout}\n{r.stderr}")
    return cls, asm_cp, java


def _run_patcher(jar_path: Path, mode: str) -> tuple[int, dict[str, bytes]]:
    with tempfile.TemporaryDirectory(prefix="ssn_v25_") as td:
        work = Path(td)
        cls, asm_cp, java = _compile_patcher(work)
        in_dir = work / "in"
        out_dir = work / "out"
        in_dir.mkdir()
        out_dir.mkdir()
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            for tc in TARGET_CLASSES:
                if tc not in names:
                    raise RuntimeError(f"Missing target class in {jar_path.name}: {tc}")
                (in_dir / tc.replace("/", "__")).write_bytes(zf.read(tc))
            if HELPER_ENTRY in names:
                (in_dir / "OalgoSsnV25Helper.present").write_bytes(b"1")
        cp = f"{cls}{os.pathsep}{asm_cp}"
        r = subprocess.run(
            [java, "-cp", cp, "PatchSsnV25", mode, str(in_dir), str(out_dir)],
            capture_output=True, text=True,
        )
        if r.returncode != 0:
            raise RuntimeError(f"PatchSsnV25 failed:\n{r.stdout}\n{r.stderr}")
        pending = -1
        for line in r.stdout.splitlines():
            if line.startswith("PENDING="):
                pending = int(line.split("=", 1)[1].strip())
        if pending < 0:
            raise RuntimeError(f"Unexpected output: {r.stdout}")
        repl: dict[str, bytes] = {}
        if mode == "apply":
            for p in sorted(out_dir.iterdir()):
                if p.name.endswith(".class"):
                    repl[p.name.replace("__", "/")] = p.read_bytes()
        return pending, repl


def _write_with_additions(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp = jar_path.with_name(jar_path.name + ".tmp")
    if tmp.exists():
        tmp.unlink()
    additions = dict(replacements)
    with zipfile.ZipFile(jar_path, "r") as zin:
        names = [i.filename for i in zin.infolist()]
        existing = set(names)
        to_update = {k: v for k, v in additions.items() if k in existing}
        to_add = {k: v for k, v in additions.items() if k not in existing}
        if to_add:
            with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for info in zin.infolist():
                    if is_signature_entry(info.filename):
                        continue
                    data = to_update.get(info.filename)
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
                for k in sorted(to_add):
                    oi = zipfile.ZipInfo(k, date_time=FIXED_DT)
                    oi.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(oi, to_add[k])
    if not to_add:
        rewrite_jar_atomic(jar_path, to_update)
        return
    verify_zip_integrity(tmp)
    with zipfile.ZipFile(tmp, "r") as zchk:
        ns = zchk.namelist()
        if len(ns) != len(set(ns)):
            tmp.unlink(missing_ok=True)
            raise RuntimeError(f"Duplicate ZIP entries in {jar_path.name}")
    os.replace(tmp, jar_path)


def check_jar(jar_path: Path) -> int:
    pending, _ = _run_patcher(jar_path, "check")
    if pending == 0:
        print(f"CHECK {jar_path.name}: PATCHED (0 pending)")
        return 0
    print(f"CHECK {jar_path.name}: PENDING ({pending} entries)")
    return 1


def apply_jar(jar_path: Path) -> int:
    pending, repl = _run_patcher(jar_path, "apply")
    if pending == 0 or not repl:
        print(f"APPLY {jar_path.name}: already up-to-date (0 pending)")
        return 0
    _write_with_additions(jar_path, repl)
    verify_zip_integrity(jar_path)
    print(f"APPLY {jar_path.name}: patched {len(repl)} entries (sha256={sha256_file(jar_path)})")
    return 0


def self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="ssn_v25_st_") as td:
        td_p = Path(td)
        a = td_p / "a.jar"
        b = td_p / "b.jar"
        shutil.copy2(jar_path, a)
        shutil.copy2(jar_path, b)
        neg = check_jar(a) == 1
        assert apply_jar(a) == 0
        sha1 = sha256_file(a)
        assert check_jar(a) == 0
        assert apply_jar(a) == 0
        sha2 = sha256_file(a)
        idem = sha1 == sha2
        assert apply_jar(b) == 0
        det = sha1 == sha256_file(b)
        with zipfile.ZipFile(a, "r") as z:
            tz = z.testzip()
            ns = z.namelist()
            dups = len(ns) - len(set(ns))
            bad_jij = [
                i.filename for i in z.infolist()
                if i.filename.startswith("META-INF/jarjar/") and i.filename.endswith(".jar")
                and i.compress_type != zipfile.ZIP_STORED
            ]
        print(f"IDEM={idem} DET={det} NEG={neg} testzip={tz} dups={dups} bad_jij={bad_jij} sha256={sha1}")
        return 0 if (idem and det and neg and tz is None and dups == 0 and not bad_jij) else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    args = ap.parse_args()
    if args.check:
        return check_jar(args.jar)
    if args.apply:
        return apply_jar(args.jar)
    return self_test(args.jar)


if __name__ == "__main__":
    raise SystemExit(main())
