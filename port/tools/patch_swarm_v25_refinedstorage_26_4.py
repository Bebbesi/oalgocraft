#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for RefinedStorage-Suite-26.4.jar (Wave 3 Slice 24 audit).

Real, proven bugs fixed (refinedstorage 3.2.1-26.4 + mekanism/curios integrations):
  1. PlatformImpl.{drainContainer,fillContainer,insertIntoContainer}:
     - drainContainer & fillContainer were missing tx.commit(), causing NeoForge ItemStackResourceHandler
       to revert on tx.close() -> INFINITE FLUID DUPE in FluidStorageMonitorInsertionStrategy and broken
       container fills.
     - fillContainer & insertIntoContainer truncated long amounts with l2i -> Ints.saturatedCast(long).
  2. FluidGridInsertionStrategy.lambda$onInsert$1 & FluidGridExtractionStrategy (3 lambdas):
     - Replaced unchecked (int)amount (Long.MAX_VALUE -> -1 crash!) with Ints.saturatedCast(amount).
  3. StaticResourceHandlerProvider$2.computeNext:
     - Read handler.getAmountAsLong(this.index) BEFORE incrementing this.index (fixes off-by-one + IOOBE).
  4. CapabilityCacheResourceHandlerProvider$2.computeNext & ChemicalCapabilityCache$1.computeNext:
     - Steps to the next slot exactly once, also when the amount is 0 (fixes skipped slots).
  5. BucketPlayerInventoryInsertableStorage.returnBucketToInventory:
     - Copies static final EMPTY_BUCKET_STACK before Inventory.add() so it cannot be zeroed server-wide.
  6. AutocraftingMonitorScreen.extractBackground:
     - Renders left-sidebar taskButtons even when selected task has 0 items / scrollbar inactive.
  7. AutocrafterScreen.keyPressed:
     - Handles Escape (SDL3 41) via saveOrCancel(41) before nameField.keyPressed so Escape cancels rename
       instead of closing the entire screen and polluting history.
  8. RefinedStorageApiImpl:
     - Synchronizes patternCache access on patternCache monitor and uses ConcurrentHashMap values to
       prevent singleplayer server/UI CME.
  9. DiskDriveItemModel.update & DiskInterfaceItemModel.update:
     - Bounds-checks idx < disks.size() before disks.get(idx) (fixes client IOOBE when "inv" tag absent).
 10. AutocraftingNetworkComponentImpl.getMaxAmount:
     - Catches RejectedExecutionException returning completedFuture(0L) (matches getPreview/getTreePreview).
 11. InventoryPlayerSlotReference.{get,set}:
     - Bounds-checks slotIndex against player.getInventory().getContainerSize().
 12. AutocraftingPreviewRequestPacket.handle & AutocraftingRequestPacket.handle:
     - Rejects packet.amount <= 0L before ResourceAmount.validate throws IllegalArgumentException.
 13. AbstractDiskInterfaceBlockEntity.saveAdditional & AbstractConstructorBlockEntity.saveAdditional:
     - Saves upgradeContainer.getItems() instead of getUpgrades() so empty slots do not shift indices.
 14. AbstractPortableGridBlockEntity.lambda$fromClientTag$1:
     - Guards disks.length > 0 before reading disks[0].
 15. ResourceHandlerExtractableStorage.getAmount & ResourceHandlerInsertableStorage.getAmount:
     - Uses Transaction.open(Transaction.getCurrentOpenedTransaction()) instead of Transaction.openRoot().

OW2 ASM 9.x (ClassReader.EXPAND_FRAMES + ClassWriter.COMPUTE_MAXS + explicit F_NEW frames +
CheckClassAdapter + BasicVerifier). Preserves ZIP_STORED on nested JARs.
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
    find_java_tool,
    rewrite_jar_atomic,
    sha256_file,
    verify_zip_integrity,
)

DEFAULT_JAR = Path(r"C:\oalgocraft\_release_staging\v1.0.15\mods\RefinedStorage-Suite-26.4.jar")

TARGET_CLASSES = (
    "com/refinedmods/refinedstorage/neoforge/PlatformImpl.class",
    "com/refinedmods/refinedstorage/neoforge/grid/strategy/FluidGridInsertionStrategy.class",
    "com/refinedmods/refinedstorage/neoforge/grid/strategy/FluidGridExtractionStrategy.class",
    "com/refinedmods/refinedstorage/neoforge/storage/StaticResourceHandlerProvider$2.class",
    "com/refinedmods/refinedstorage/neoforge/storage/CapabilityCacheResourceHandlerProvider$2.class",
    "com/refinedmods/refinedstorage/mekanism/ChemicalCapabilityCache$1.class",
    "com/refinedmods/refinedstorage/common/storage/BucketPlayerInventoryInsertableStorage.class",
    "com/refinedmods/refinedstorage/common/autocrafting/monitor/AutocraftingMonitorScreen.class",
    "com/refinedmods/refinedstorage/common/autocrafting/autocrafter/AutocrafterScreen.class",
    "com/refinedmods/refinedstorage/common/RefinedStorageApiImpl.class",
    "com/refinedmods/refinedstorage/neoforge/storage/diskdrive/DiskDriveItemModel.class",
    "com/refinedmods/refinedstorage/neoforge/storage/diskinterface/DiskInterfaceItemModel.class",
    "com/refinedmods/refinedstorage/api/network/impl/autocrafting/AutocraftingNetworkComponentImpl.class",
    "com/refinedmods/refinedstorage/common/support/slotreference/InventoryPlayerSlotReference.class",
    "com/refinedmods/refinedstorage/common/support/packet/c2s/AutocraftingPreviewRequestPacket.class",
    "com/refinedmods/refinedstorage/common/support/packet/c2s/AutocraftingRequestPacket.class",
    "com/refinedmods/refinedstorage/common/storage/diskinterface/AbstractDiskInterfaceBlockEntity.class",
    "com/refinedmods/refinedstorage/common/constructordestructor/AbstractConstructorBlockEntity.class",
    "com/refinedmods/refinedstorage/common/storage/portablegrid/AbstractPortableGridBlockEntity.class",
    "com/refinedmods/refinedstorage/neoforge/storage/ResourceHandlerExtractableStorage.class",
    "com/refinedmods/refinedstorage/neoforge/storage/ResourceHandlerInsertableStorage.class",
)

JAVA_PATCHER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public class PatchRsV25 {
    static final String MARKER = "oalgo$rsV25Audit264";
    static final String TX = "net/neoforged/neoforge/transfer/transaction/Transaction";
    static final String TX_CTX = "net/neoforged/neoforge/transfer/transaction/TransactionContext";
    static final String INTS = "com/google/common/primitives/Ints";
    static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";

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

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && (desc == null || mn.desc.equals(desc))) return mn;
        }
        throw new IllegalStateException("Missing method " + cn.name + "#" + name + desc);
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode c = n.getNext();
        while (c != null && (c instanceof LineNumberNode || c instanceof LabelNode || c instanceof FrameNode)) {
            c = c.getNext();
        }
        return c;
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

    static int replaceL2IWithSaturatedCast(MethodNode mn) {
        int count = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.L2I) {
                AbstractInsnNode nx = nextReal(n);
                // Only replace l2i immediately feeding ResourceHandler.insert/extract
                AbstractInsnNode cur = nx;
                boolean feedsTransfer = false;
                for (int k = 0; k < 3 && cur != null; k++) {
                    if (cur instanceof MethodInsnNode mi
                            && mi.owner.equals("net/neoforged/neoforge/transfer/ResourceHandler")
                            && (mi.name.equals("insert") || mi.name.equals("extract"))) {
                        feedsTransfer = true;
                        break;
                    }
                    cur = nextReal(cur);
                }
                if (feedsTransfer) {
                    mn.instructions.set(n, new MethodInsnNode(Opcodes.INVOKESTATIC, INTS, "saturatedCast", "(J)I", false));
                    count++;
                }
            }
        }
        return count;
    }

    static byte[] patchPlatformImpl(byte[] src) {
        ClassNode cn = new ClassNode();
        new ClassReader(src).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMarker(cn)) return null;

        // 1) drainContainer: insert tx.commit() right before Optional.of(...)
        MethodNode drain = findMethod(cn, "drainContainer",
                "(L" + ITEM_STACK + ";)Ljava/util/Optional;");
        boolean drainOk = false;
        for (AbstractInsnNode n = drain.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/Optional") && mi.name.equals("of")) {
                InsnList c = new InsnList();
                c.add(new VarInsnNode(Opcodes.ALOAD, 4));
                c.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TX, "commit", "()V", false));
                drain.instructions.insertBefore(n, c);
                drainOk = true;
                break;
            }
        }

        // 2) fillContainer: Ints.saturatedCast(long) + if (inserted > 0L) tx.commit()
        MethodNode fill = findMethod(cn, "fillContainer",
                "(L" + ITEM_STACK + ";Lcom/refinedmods/refinedstorage/api/resource/ResourceAmount;)Ljava/util/Optional;");
        int fillCast = replaceL2IWithSaturatedCast(fill);
        boolean fillCommit = false;
        for (AbstractInsnNode n = fill.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/Optional") && mi.name.equals("of")) {
                // Insert before Optional.of; stack has FluidOperationResult (1 ref)
                LabelNode lSkip = new LabelNode();
                InsnList c = new InsnList();
                c.add(new VarInsnNode(Opcodes.LLOAD, 7));
                c.add(new InsnNode(Opcodes.LCONST_0));
                c.add(new InsnNode(Opcodes.LCMP));
                c.add(new JumpInsnNode(Opcodes.IFLE, lSkip));
                c.add(new VarInsnNode(Opcodes.ALOAD, 6));
                c.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TX, "commit", "()V", false));
                c.add(lSkip);
                c.add(new FrameNode(Opcodes.F_NEW, 8, new Object[]{
                        cn.name,
                        ITEM_STACK,
                        "com/refinedmods/refinedstorage/api/resource/ResourceAmount",
                        "com/refinedmods/refinedstorage/common/support/resource/FluidResource",
                        "com/refinedmods/refinedstorage/neoforge/support/resource/SimpleItemStackResourceHandler",
                        "net/neoforged/neoforge/transfer/ResourceHandler",
                        TX,
                        Opcodes.LONG
                }, 1, new Object[]{"com/refinedmods/refinedstorage/common/api/support/resource/FluidOperationResult"}));
                fill.instructions.insertBefore(n, c);
                fillCommit = true;
                break;
            }
        }

        // 3) insertIntoContainer: Ints.saturatedCast(long)
        MethodNode ins = findMethod(cn, "insertIntoContainer", null);
        int insCast = replaceL2IWithSaturatedCast(ins);

        if (!drainOk || !fillCommit || fillCast != 1 || insCast != 1) {
            throw new IllegalStateException("PlatformImpl: drain=" + drainOk + " fillCommit=" + fillCommit
                    + " fillCast=" + fillCast + " insCast=" + insCast);
        }
        addMarker(cn);
        return toBytes(cn);
    }

    static byte[] patchFluidGridInsertion(byte[] src) {
        ClassNode cn = new ClassNode();
        new ClassReader(src).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMarker(cn)) return null;
        MethodNode mn = findMethod(cn, "lambda$onInsert$1", null);
        int n = replaceL2IWithSaturatedCast(mn);
        if (n != 1) throw new IllegalStateException("FluidGridInsertionStrategy: expected 1 l2i, got " + n);
        addMarker(cn);
        return toBytes(cn);
    }

    static byte[] patchFluidGridExtraction(byte[] src) {
        ClassNode cn = new ClassNode();
        new ClassReader(src).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMarker(cn)) return null;
        int total = 0;
        for (String m : new String[]{
                "lambda$extractWithContainerOnCursor$0",
                "lambda$extractWithBucketInStorage$0",
                "lambda$extractWithBucketInInventory$0"
        }) {
            MethodNode mn = findMethod(cn, m, null);
            int c = replaceL2IWithSaturatedCast(mn);
            if (c != 1) throw new IllegalStateException("FluidGridExtractionStrategy#" + m + ": expected 1 l2i, got " + c);
            total += c;
        }
        if (total != 3) throw new IllegalStateException("FluidGridExtractionStrategy total=" + total);
        addMarker(cn);
        return toBytes(cn);
    }

    static byte[] patchStaticProviderIter(byte[] src) {
        ClassNode cn = new ClassNode();
        new ClassReader(src).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMarker(cn)) return null;
        MethodNode mn = findMethod(cn, "computeNext", "()Lcom/refinedmods/refinedstorage/api/resource/ResourceAmount;");
        // Remove the early `aload 0; dup; getfield index; iconst_1; iadd; putfield index` (6 insns)
        // and replace `aload 0; getfield index; invokeinterface getAmountAsLong` with `aload 0; dup; getfield index; dup_x1; iconst_1; iadd; putfield index; invokeinterface getAmountAsLong`
        AbstractInsnNode earlyStart = null;
        AbstractInsnNode lateGetField = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (earlyStart == null && n.getOpcode() == Opcodes.DUP && nextReal(n) instanceof FieldInsnNode fi && fi.name.equals("index")) {
                earlyStart = n.getPrevious();
            } else if (n instanceof MethodInsnNode mi && mi.name.equals("getAmountAsLong")) {
                AbstractInsnNode prev = n.getPrevious();
                while (prev != null && !(prev instanceof FieldInsnNode fi && fi.name.equals("index"))) prev = prev.getPrevious();
                lateGetField = prev;
            }
        }
        if (earlyStart == null || lateGetField == null) {
            throw new IllegalStateException("StaticResourceHandlerProvider$2: pattern not found");
        }
        // Remove early 6 insns: aload0, dup, getfield, iconst_1, iadd, putfield
        AbstractInsnNode cur = earlyStart;
        for (int k = 0; k < 6; k++) {
            AbstractInsnNode nx = nextReal(cur);
            mn.instructions.remove(cur);
            cur = nx;
        }
        // At lateGetField (currently `aload 0; getfield index` right before `invokeinterface getAmountAsLong`):
        InsnList postInc = new InsnList();
        postInc.add(new InsnNode(Opcodes.DUP));
        postInc.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "index", "I"));
        postInc.add(new InsnNode(Opcodes.DUP_X1));
        postInc.add(new InsnNode(Opcodes.ICONST_1));
        postInc.add(new InsnNode(Opcodes.IADD));
        postInc.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "index", "I"));
        mn.instructions.insertBefore(lateGetField, postInc);
        mn.instructions.remove(lateGetField);
        addMarker(cn);
        return toBytes(cn);
    }

    /** Adds index++ between the new ResourceAmount and its return. Returns false if it is already there. */
    static boolean stepAfterResult(ClassNode cn, MethodNode mn) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("<init>")
                    && mi.owner.equals("com/refinedmods/refinedstorage/api/resource/ResourceAmount")) {
                AbstractInsnNode next = nextReal(n);
                if (next != null && next.getOpcode() == Opcodes.ALOAD) return false;
                if (next == null || next.getOpcode() != Opcodes.ARETURN) {
                    throw new IllegalStateException(cn.name + ": ResourceAmount is not returned directly");
                }
                InsnList step = new InsnList();
                step.add(new VarInsnNode(Opcodes.ALOAD, 0));
                step.add(new InsnNode(Opcodes.DUP));
                step.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "index", "I"));
                step.add(new InsnNode(Opcodes.ICONST_1));
                step.add(new InsnNode(Opcodes.IADD));
                step.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "index", "I"));
                mn.instructions.insertBefore(next, step);
                return true;
            }
        }
        throw new IllegalStateException(cn.name + ": new ResourceAmount not found");
    }

    static byte[] patchDupPostIncIter(byte[] src) {
        ClassNode cn = new ClassNode();
        new ClassReader(src).accept(cn, ClassReader.EXPAND_FRAMES);
        MethodNode mn = findMethod(cn, "computeNext", "()Lcom/refinedmods/refinedstorage/api/resource/ResourceAmount;");
        // The first version of this patch removed the only step to the next slot after a result. The iterator then
        // returned the same slot forever.
        if (hasMarker(cn)) return stepAfterResult(cn, mn) ? toBytes(cn) : null;
        // Find `aload 0; dup; getfield index; dup_x1; iconst_1; iadd; putfield index; invokeinterface getAmountAsLong`
        // Remove dup, dup_x1, iconst_1, iadd, putfield (leaving `aload 0; getfield index`).
        boolean patched = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.DUP_X1) {
                AbstractInsnNode gf = n.getPrevious();
                AbstractInsnNode dup = gf == null ? null : gf.getPrevious();
                AbstractInsnNode i1 = nextReal(n);
                AbstractInsnNode iadd = i1 == null ? null : nextReal(i1);
                AbstractInsnNode pf = iadd == null ? null : nextReal(iadd);
                if (dup != null && dup.getOpcode() == Opcodes.DUP
                        && gf instanceof FieldInsnNode gfi && gfi.name.equals("index")
                        && i1 != null && i1.getOpcode() == Opcodes.ICONST_1
                        && iadd != null && iadd.getOpcode() == Opcodes.IADD
                        && pf instanceof FieldInsnNode pfi && pfi.name.equals("index")) {
                    mn.instructions.remove(dup);
                    mn.instructions.remove(n);
                    mn.instructions.remove(i1);
                    mn.instructions.remove(iadd);
                    mn.instructions.remove(pf);
                    patched = true;
                    break;
                }
            }
        }
        if (!patched) throw new IllegalStateException(cn.name + ": dup_x1 index++ pattern not found");
        if (!stepAfterResult(cn, mn)) throw new IllegalStateException(cn.name + ": result already steps to the next slot");
        addMarker(cn);
        return toBytes(cn);
    }

    static byte[] patchBucketRollback(byte[] src) {
        ClassNode cn = new ClassNode();
        new ClassReader(src).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMarker(cn)) return null;
        MethodNode mn = findMethod(cn, "returnBucketToInventory", "()V");
        boolean patched = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.name.equals("EMPTY_BUCKET_STACK")) {
                mn.instructions.insert(n, new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "copy",
                        "()L" + ITEM_STACK + ";", false));
                patched = true;
                break;
            }
        }
        if (!patched) throw new IllegalStateException("BucketPlayerInventoryInsertableStorage: EMPTY_BUCKET_STACK not found");
        addMarker(cn);
        return toBytes(cn);
    }

    static byte[] patchAutocraftingMonitorScreen(byte[] src) {
        ClassNode cn = new ClassNode();
        new ClassReader(src).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMarker(cn)) return null;
        // Extract lines 227..303 (taskButtons scissor + draw loop) into private void oalgo$renderTaskButtons(GuiGraphicsExtractor)
        // Call oalgo$renderTaskButtons(graphics) before the early `return` at bci 91 AND at the end before bci 304!
        MethodNode mn = findMethod(cn, "extractBackground", "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;)V");
        AbstractInsnNode tbStart = null;
        AbstractInsnNode earlyRet = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (earlyRet == null && n.getOpcode() == Opcodes.RETURN) {
                earlyRet = n;
            }
            if (n instanceof MethodInsnNode mi && mi.name.equals("getTaskButtonsInnerX")) {
                tbStart = n.getPrevious(); // aload 0
                break;
            }
        }
        if (earlyRet == null || tbStart == null) {
            throw new IllegalStateException("AutocraftingMonitorScreen.extractBackground: anchor not found");
        }
        // Build clean helper method oalgo$renderTaskButtons(GuiGraphicsExtractor graphics)
        MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE, "oalgo$renderTaskButtons",
                "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;)V", null, null);
        {
            InsnList h = helper.instructions;
            LabelNode lLoop = new LabelNode();
            LabelNode lDone = new LabelNode();
            h.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getTaskButtonsInnerX", "()I", false));
            h.add(new VarInsnNode(Opcodes.ISTORE, 2));
            h.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getTaskButtonsInnerY", "()I", false));
            h.add(new VarInsnNode(Opcodes.ISTORE, 3));
            h.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.add(new VarInsnNode(Opcodes.ILOAD, 2));
            h.add(new VarInsnNode(Opcodes.ILOAD, 3));
            h.add(new VarInsnNode(Opcodes.ILOAD, 2));
            h.add(new IntInsnNode(Opcodes.BIPUSH, 64));
            h.add(new InsnNode(Opcodes.IADD));
            h.add(new VarInsnNode(Opcodes.ILOAD, 3));
            h.add(new IntInsnNode(Opcodes.SIPUSH, 168));
            h.add(new InsnNode(Opcodes.IADD));
            h.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/gui/GuiGraphicsExtractor",
                    "enableScissor", "(IIII)V", false));
            h.add(new VarInsnNode(Opcodes.ALOAD, 0));
            h.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "taskButtons", "Ljava/util/List;"));
            h.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true));
            h.add(new VarInsnNode(Opcodes.ASTORE, 4));
            h.add(lLoop);
            h.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{
                    cn.name, "net/minecraft/client/gui/GuiGraphicsExtractor", Opcodes.INTEGER, Opcodes.INTEGER, "java/util/Iterator"
            }, 0, new Object[]{}));
            h.add(new VarInsnNode(Opcodes.ALOAD, 4));
            h.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
            h.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
            h.add(new VarInsnNode(Opcodes.ALOAD, 4));
            h.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
            h.add(new TypeInsnNode(Opcodes.CHECKCAST, "com/refinedmods/refinedstorage/common/autocrafting/monitor/AutocraftingTaskButton"));
            h.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                    "com/refinedmods/refinedstorage/common/autocrafting/monitor/AutocraftingTaskButton",
                    "extractRenderState", "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;)V", false));
            h.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
            h.add(lDone);
            h.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{
                    cn.name, "net/minecraft/client/gui/GuiGraphicsExtractor", Opcodes.INTEGER, Opcodes.INTEGER, "java/util/Iterator"
            }, 0, new Object[]{}));
            h.add(new VarInsnNode(Opcodes.ALOAD, 1));
            h.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/gui/GuiGraphicsExtractor",
                    "disableScissor", "()V", false));
            h.add(new InsnNode(Opcodes.RETURN));
        }
        cn.methods.add(helper);

        // Call helper before earlyRet
        InsnList call1 = new InsnList();
        call1.add(new VarInsnNode(Opcodes.ALOAD, 0));
        call1.add(new VarInsnNode(Opcodes.ALOAD, 1));
        call1.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "oalgo$renderTaskButtons",
                "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;)V", false));
        mn.instructions.insertBefore(earlyRet, call1);

        // Replace tbStart..lastReturn with call + return (cleanly clear old loop + frames)
        List<AbstractInsnNode> toRemove = new ArrayList<>();
        AbstractInsnNode cur = tbStart;
        while (cur != null) {
            toRemove.add(cur);
            cur = cur.getNext();
        }
        for (AbstractInsnNode r : toRemove) {
            mn.instructions.remove(r);
        }
        mn.localVariables = null;
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "oalgo$renderTaskButtons",
                "(Lnet/minecraft/client/gui/GuiGraphicsExtractor;)V", false));
        mn.instructions.add(new InsnNode(Opcodes.RETURN));

        addMarker(cn);
        return toBytes(cn);
    }

    static byte[] patchAutocrafterScreen(byte[] src) {
        ClassNode cn = new ClassNode();
        new ClassReader(src).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMarker(cn)) return null;
        MethodNode mn = findMethod(cn, "keyPressed", "(Lnet/minecraft/client/input/KeyEvent;)Z");
        // Insert right before `aload 0; getfield nameField; aload 1; invokevirtual EditBox.keyPressed`:
        // if (event.key() == 41 && this.saveOrCancel(41)) return true;
        boolean patched = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.name.equals("keyPressed")
                    && mi.owner.equals("net/minecraft/client/gui/components/EditBox")) {
                // Walk back 3 insns to aload 0
                AbstractInsnNode start = n.getPrevious().getPrevious().getPrevious();
                LabelNode lCont = new LabelNode();
                InsnList g = new InsnList();
                g.add(new VarInsnNode(Opcodes.ALOAD, 1));
                g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/input/KeyEvent", "key", "()I", false));
                g.add(new IntInsnNode(Opcodes.BIPUSH, 41));
                g.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lCont));
                g.add(new VarInsnNode(Opcodes.ALOAD, 0));
                g.add(new IntInsnNode(Opcodes.BIPUSH, 41));
                g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "saveOrCancel", "(I)Z", false));
                g.add(new JumpInsnNode(Opcodes.IFEQ, lCont));
                g.add(new InsnNode(Opcodes.ICONST_1));
                g.add(new InsnNode(Opcodes.IRETURN));
                g.add(lCont);
                g.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{cn.name, "net/minecraft/client/input/KeyEvent"}, 0, new Object[]{}));
                mn.instructions.insertBefore(start, g);
                patched = true;
                break;
            }
        }
        if (!patched) throw new IllegalStateException("AutocrafterScreen.keyPressed: EditBox.keyPressed not found");
        addMarker(cn);
        return toBytes(cn);
    }

    static byte[] patchRefinedStorageApiImpl(byte[] src) {
        ClassNode cn = new ClassNode();
        new ClassReader(src).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMarker(cn)) return null;
        // 1) Make lambda$getPattern$0 return ConcurrentHashMap instead of HashMap
        MethodNode l0 = findMethod(cn, "lambda$getPattern$0", "(Lnet/minecraft/world/level/Level;)Ljava/util/Map;");
        boolean mapOk = false;
        for (AbstractInsnNode n = l0.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.desc.equals("java/util/HashMap")) {
                ti.desc = "java/util/concurrent/ConcurrentHashMap";
                mapOk = true;
            } else if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/HashMap")) {
                mi.owner = "java/util/concurrent/ConcurrentHashMap";
            }
        }
        // 2) Wrap WeakHashMap.computeIfAbsent inside synchronized (this.patternCache) { ... }
        MethodNode gp = findMethod(cn, "getPattern",
                "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/level/Level;)Ljava/util/Optional;");
        AbstractInsnNode callStart = null;
        AbstractInsnNode callEnd = null;
        for (AbstractInsnNode n = gp.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.name.equals("patternCache")) {
                callStart = n.getPrevious(); // aload 0
            } else if (callStart != null && n instanceof MethodInsnNode mi
                    && mi.owner.equals("java/util/WeakHashMap") && mi.name.equals("computeIfAbsent")) {
                callEnd = n;
                break;
            }
        }
        if (!mapOk || callStart == null || callEnd == null) {
            throw new IllegalStateException("RefinedStorageApiImpl: map=" + mapOk + " start=" + (callStart != null) + " end=" + (callEnd != null));
        }
        // Rewrite: synchronized (this.patternCache) { levelMap = patternCache.computeIfAbsent(...); }
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lAfter = new LabelNode();
        InsnList enter = new InsnList();
        enter.add(new VarInsnNode(Opcodes.ALOAD, 0));
        enter.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "patternCache", "Ljava/util/WeakHashMap;"));
        enter.add(new InsnNode(Opcodes.DUP));
        enter.add(new VarInsnNode(Opcodes.ASTORE, 6));
        enter.add(new InsnNode(Opcodes.MONITORENTER));
        enter.add(lTryStart);
        gp.instructions.insertBefore(callStart, enter);

        // Find `astore 5` right after `checkcast java/util/Map`
        AbstractInsnNode astore5 = callEnd;
        while (astore5 != null && !(astore5.getOpcode() == Opcodes.ASTORE && ((VarInsnNode) astore5).var == 5)) {
            astore5 = astore5.getNext();
        }
        if (astore5 == null) throw new IllegalStateException("RefinedStorageApiImpl: missing astore 5");
        Object[] locals5 = new Object[]{
                cn.name,
                ITEM_STACK,
                "net/minecraft/world/level/Level",
                "com/refinedmods/refinedstorage/common/api/autocrafting/PatternProviderItem",
                "java/util/UUID",
                "java/util/Map",
                "java/util/WeakHashMap"
        };
        InsnList exit = new InsnList();
        exit.add(new VarInsnNode(Opcodes.ALOAD, 6));
        exit.add(new InsnNode(Opcodes.MONITOREXIT));
        exit.add(lTryEnd);
        exit.add(new JumpInsnNode(Opcodes.GOTO, lAfter));
        exit.add(lCatch);
        exit.add(new FrameNode(Opcodes.F_NEW, locals5.length, new Object[]{
                cn.name, ITEM_STACK, "net/minecraft/world/level/Level",
                "com/refinedmods/refinedstorage/common/api/autocrafting/PatternProviderItem",
                "java/util/UUID", Opcodes.TOP, "java/util/WeakHashMap"
        }, 1, new Object[]{"java/lang/Throwable"}));
        exit.add(new VarInsnNode(Opcodes.ASTORE, 7));
        exit.add(new VarInsnNode(Opcodes.ALOAD, 6));
        exit.add(new InsnNode(Opcodes.MONITOREXIT));
        exit.add(new VarInsnNode(Opcodes.ALOAD, 7));
        exit.add(new InsnNode(Opcodes.ATHROW));
        exit.add(lAfter);
        exit.add(new FrameNode(Opcodes.F_NEW, locals5.length, locals5, 0, new Object[]{}));
        gp.instructions.insert(astore5, exit);
        gp.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, null));
        addMarker(cn);
        return toBytes(cn);
    }

    static byte[] patchDiskItemModel(byte[] src, int yBound) {
        ClassNode cn = new ClassNode();
        new ClassReader(src).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMarker(cn)) return null;
        MethodNode mn = findMethod(cn, "update", null);
        // Before `aload 10; iload 13; invokeinterface List.get`, insert `iload 13; aload 10; invokeinterface List.size; if_icmpge continueLabel`
        boolean patched = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/List") && mi.name.equals("get")) {
                AbstractInsnNode aload10 = n.getPrevious().getPrevious();
                // Find the `iinc 12, 1` label target by walking forward to `iinc 12`
                AbstractInsnNode iinc = n;
                while (iinc != null && !(iinc instanceof IincInsnNode ii && ii.var == 12)) iinc = iinc.getNext();
                if (aload10 != null && iinc != null) {
                    LabelNode lSkip = new LabelNode();
                    AbstractInsnNode prev = iinc.getPrevious();
                    if (prev instanceof LabelNode ln) {
                        lSkip = ln;
                    } else {
                        mn.instructions.insertBefore(iinc, lSkip);
                    }
                    // Find frame locals at aload10: 0..13 (14 locals)
                    LabelNode lOk = new LabelNode();
                    InsnList g = new InsnList();
                    g.add(new VarInsnNode(Opcodes.ILOAD, 13));
                    g.add(new VarInsnNode(Opcodes.ALOAD, 10));
                    g.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
                    g.add(new JumpInsnNode(Opcodes.IF_ICMPLT, lOk));
                    g.add(new JumpInsnNode(Opcodes.GOTO, lSkip));
                    g.add(lOk);
                    g.add(new FrameNode(Opcodes.F_NEW, 14, new Object[]{
                            cn.name,
                            "net/minecraft/client/renderer/item/ItemStackRenderState",
                            ITEM_STACK,
                            "net/minecraft/client/renderer/item/ItemModelResolver",
                            "net/minecraft/world/item/ItemDisplayContext",
                            "net/minecraft/client/multiplayer/ClientLevel",
                            "net/minecraft/world/entity/ItemOwner",
                            Opcodes.INTEGER,
                            "net/minecraft/client/renderer/item/ItemStackRenderState$LayerRenderState",
                            "net/minecraft/world/item/component/TypedEntityData",
                            "java/util/List",
                            Opcodes.INTEGER,
                            Opcodes.INTEGER,
                            Opcodes.INTEGER
                    }, 0, new Object[]{}));
                    mn.instructions.insertBefore(aload10, g);
                    patched = true;
                    break;
                }
            }
        }
        if (!patched) throw new IllegalStateException(cn.name + ": List.get not found");
        addMarker(cn);
        return toBytes(cn);
    }

    static byte[] patchAutocraftingComponent(byte[] src) {
        ClassNode cn = new ClassNode();
        new ClassReader(src).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMarker(cn)) return null;
        MethodNode mn = findMethod(cn, "getMaxAmount",
                "(Lcom/refinedmods/refinedstorage/api/resource/ResourceKey;Lcom/refinedmods/refinedstorage/api/autocrafting/calculation/CancellationToken;)Ljava/util/concurrent/CompletableFuture;");
        AbstractInsnNode supply = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/concurrent/CompletableFuture") && mi.name.equals("supplyAsync")) {
                supply = n;
                break;
            }
        }
        if (supply == null) throw new IllegalStateException("AutocraftingNetworkComponentImpl.getMaxAmount: supplyAsync not found");
        // Wrap from `aload 4` (before invokedynamic) through `areturn`
        AbstractInsnNode start = supply;
        while (start != null && !(start.getOpcode() == Opcodes.ALOAD && ((VarInsnNode) start).var == 4)) {
            start = start.getPrevious();
        }
        AbstractInsnNode ret = nextReal(supply);
        if (start == null || ret == null || ret.getOpcode() != Opcodes.ARETURN) {
            throw new IllegalStateException("AutocraftingNetworkComponentImpl.getMaxAmount: anchors invalid");
        }
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        mn.instructions.insertBefore(start, lTryStart);
        InsnList handler = new InsnList();
        handler.add(lTryEnd);
        handler.add(lCatch);
        handler.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{
                cn.name,
                "com/refinedmods/refinedstorage/api/resource/ResourceKey",
                "com/refinedmods/refinedstorage/api/autocrafting/calculation/CancellationToken",
                "com/refinedmods/refinedstorage/api/storage/root/RootStorage",
                "com/refinedmods/refinedstorage/api/autocrafting/calculation/CraftingCalculatorImpl"
        }, 1, new Object[]{"java/util/concurrent/RejectedExecutionException"}));
        handler.add(new InsnNode(Opcodes.POP));
        handler.add(new InsnNode(Opcodes.LCONST_0));
        handler.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Long", "valueOf", "(J)Ljava/lang/Long;", false));
        handler.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/concurrent/CompletableFuture",
                "completedFuture", "(Ljava/lang/Object;)Ljava/util/concurrent/CompletableFuture;", false));
        handler.add(new InsnNode(Opcodes.ARETURN));
        mn.instructions.insert(ret, handler);
        mn.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, "java/util/concurrent/RejectedExecutionException"));
        addMarker(cn);
        return toBytes(cn);
    }

    static byte[] patchInventoryPlayerSlotReference(byte[] src) {
        ClassNode cn = new ClassNode();
        new ClassReader(src).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMarker(cn)) return null;
        MethodNode g = findMethod(cn, "get", "(Lnet/minecraft/world/entity/player/Player;)L" + ITEM_STACK + ";");
        {
            LabelNode lBad = new LabelNode();
            LabelNode lOk = new LabelNode();
            InsnList guard = new InsnList();
            guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
            guard.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "slotIndex", "I"));
            guard.add(new JumpInsnNode(Opcodes.IFLT, lBad));
            guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
            guard.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "slotIndex", "I"));
            guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
            guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player",
                    "getInventory", "()Lnet/minecraft/world/entity/player/Inventory;", false));
            guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Inventory",
                    "getContainerSize", "()I", false));
            guard.add(new JumpInsnNode(Opcodes.IF_ICMPLT, lOk));
            guard.add(lBad);
            guard.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{cn.name, "net/minecraft/world/entity/player/Player"}, 0, new Object[]{}));
            guard.add(new FieldInsnNode(Opcodes.GETSTATIC, ITEM_STACK, "EMPTY", "L" + ITEM_STACK + ";"));
            guard.add(new InsnNode(Opcodes.ARETURN));
            guard.add(lOk);
            guard.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{cn.name, "net/minecraft/world/entity/player/Player"}, 0, new Object[]{}));
            g.instructions.insert(guard);
        }
        MethodNode s = findMethod(cn, "set", "(Lnet/minecraft/world/entity/player/Player;L" + ITEM_STACK + ";)V");
        {
            LabelNode lBad = new LabelNode();
            LabelNode lOk = new LabelNode();
            InsnList guard = new InsnList();
            guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
            guard.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "slotIndex", "I"));
            guard.add(new JumpInsnNode(Opcodes.IFLT, lBad));
            guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
            guard.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "slotIndex", "I"));
            guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
            guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Player",
                    "getInventory", "()Lnet/minecraft/world/entity/player/Inventory;", false));
            guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Inventory",
                    "getContainerSize", "()I", false));
            guard.add(new JumpInsnNode(Opcodes.IF_ICMPLT, lOk));
            guard.add(lBad);
            guard.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{cn.name, "net/minecraft/world/entity/player/Player", ITEM_STACK}, 0, new Object[]{}));
            guard.add(new InsnNode(Opcodes.RETURN));
            guard.add(lOk);
            guard.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{cn.name, "net/minecraft/world/entity/player/Player", ITEM_STACK}, 0, new Object[]{}));
            s.instructions.insert(guard);
        }
        addMarker(cn);
        return toBytes(cn);
    }

    static byte[] patchAmountGuardPacket(byte[] src) {
        ClassNode cn = new ClassNode();
        new ClassReader(src).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMarker(cn)) return null;
        MethodNode mn = findMethod(cn, "handle",
                "(L" + cn.name + ";Lcom/refinedmods/refinedstorage/common/support/packet/PacketContext;)V");
        LabelNode lOk = new LabelNode();
        InsnList g = new InsnList();
        g.add(new VarInsnNode(Opcodes.ALOAD, 0));
        g.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "amount", "J"));
        g.add(new InsnNode(Opcodes.LCONST_0));
        g.add(new InsnNode(Opcodes.LCMP));
        g.add(new JumpInsnNode(Opcodes.IFGT, lOk));
        g.add(new InsnNode(Opcodes.RETURN));
        g.add(lOk);
        g.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{
                cn.name, "com/refinedmods/refinedstorage/common/support/packet/PacketContext"
        }, 0, new Object[]{}));
        mn.instructions.insert(g);
        addMarker(cn);
        return toBytes(cn);
    }

    static byte[] patchSaveUpgrades(byte[] src) {
        ClassNode cn = new ClassNode();
        new ClassReader(src).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMarker(cn)) return null;
        MethodNode mn = findMethod(cn, "saveAdditional", "(Lnet/minecraft/world/level/storage/ValueOutput;)V");
        boolean patched = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.owner.equals("com/refinedmods/refinedstorage/common/upgrade/UpgradeContainer")
                    && mi.name.equals("getUpgrades")) {
                mi.name = "getItems";
                mi.desc = "()Lnet/minecraft/core/NonNullList;";
                patched = true;
                break;
            }
        }
        if (!patched) throw new IllegalStateException(cn.name + ".saveAdditional: getUpgrades() not found");
        addMarker(cn);
        return toBytes(cn);
    }

    static byte[] patchPortableGridFromClientTag(byte[] src) {
        ClassNode cn = new ClassNode();
        new ClassReader(src).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMarker(cn)) return null;
        MethodNode mn = findMethod(cn, "lambda$fromClientTag$1", null);
        mn.instructions.clear();
        mn.localVariables = null;
        LabelNode lEmpty = new LabelNode();
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lEmpty));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new InsnNode(Opcodes.ARRAYLENGTH));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFLE, lEmpty));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new InsnNode(Opcodes.AALOAD));
        mn.instructions.add(new InsnNode(Opcodes.ARETURN));
        mn.instructions.add(lEmpty);
        mn.instructions.add(new FrameNode(Opcodes.F_NEW, 1,
                new Object[]{"[Lcom/refinedmods/refinedstorage/common/storage/Disk;"}, 0, new Object[]{}));
        mn.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        mn.instructions.add(new InsnNode(Opcodes.ARETURN));
        addMarker(cn);
        return toBytes(cn);
    }

    static byte[] patchOpenCurrentTx(byte[] src) {
        ClassNode cn = new ClassNode();
        new ClassReader(src).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMarker(cn)) return null;
        MethodNode mn = findMethod(cn, "getAmount",
                "(Lnet/neoforged/neoforge/transfer/resource/Resource;Lnet/neoforged/neoforge/transfer/ResourceHandler;)J");
        boolean patched = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(TX) && mi.name.equals("openRoot")) {
                mn.instructions.insertBefore(n, new MethodInsnNode(Opcodes.INVOKESTATIC, TX,
                        "getCurrentOpenedTransaction", "()L" + TX_CTX + ";", false));
                mi.name = "open";
                mi.desc = "(L" + TX_CTX + ";)L" + TX + ";";
                patched = true;
                break;
            }
        }
        if (!patched) throw new IllegalStateException(cn.name + ".getAmount: openRoot not found");
        addMarker(cn);
        return toBytes(cn);
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inDir = Path.of(args[1]);
        Path outDir = Path.of(args[2]);
        Files.createDirectories(outDir);
        Map<String, byte[]> entries = new LinkedHashMap<>();
        try (DirectoryStream<Path> ds = Files.newDirectoryStream(inDir)) {
            for (Path p : ds) {
                String k = p.getFileName().toString();
                if (k.endsWith(".class")) {
                    entries.put(k.replace("__", "/"), Files.readAllBytes(p));
                }
            }
        }
        String[][] specs = new String[][]{
                {"com/refinedmods/refinedstorage/neoforge/PlatformImpl.class", "plat"},
                {"com/refinedmods/refinedstorage/neoforge/grid/strategy/FluidGridInsertionStrategy.class", "fg_ins"},
                {"com/refinedmods/refinedstorage/neoforge/grid/strategy/FluidGridExtractionStrategy.class", "fg_ext"},
                {"com/refinedmods/refinedstorage/neoforge/storage/StaticResourceHandlerProvider$2.class", "srhp2"},
                {"com/refinedmods/refinedstorage/neoforge/storage/CapabilityCacheResourceHandlerProvider$2.class", "ccrhp2"},
                {"com/refinedmods/refinedstorage/mekanism/ChemicalCapabilityCache$1.class", "ccc1"},
                {"com/refinedmods/refinedstorage/common/storage/BucketPlayerInventoryInsertableStorage.class", "bpi"},
                {"com/refinedmods/refinedstorage/common/autocrafting/monitor/AutocraftingMonitorScreen.class", "ams"},
                {"com/refinedmods/refinedstorage/common/autocrafting/autocrafter/AutocrafterScreen.class", "acs"},
                {"com/refinedmods/refinedstorage/common/RefinedStorageApiImpl.class", "api"},
                {"com/refinedmods/refinedstorage/neoforge/storage/diskdrive/DiskDriveItemModel.class", "ddim"},
                {"com/refinedmods/refinedstorage/neoforge/storage/diskinterface/DiskInterfaceItemModel.class", "diim"},
                {"com/refinedmods/refinedstorage/api/network/impl/autocrafting/AutocraftingNetworkComponentImpl.class", "anci"},
                {"com/refinedmods/refinedstorage/common/support/slotreference/InventoryPlayerSlotReference.class", "ipsr"},
                {"com/refinedmods/refinedstorage/common/support/packet/c2s/AutocraftingPreviewRequestPacket.class", "aprp"},
                {"com/refinedmods/refinedstorage/common/support/packet/c2s/AutocraftingRequestPacket.class", "arp"},
                {"com/refinedmods/refinedstorage/common/storage/diskinterface/AbstractDiskInterfaceBlockEntity.class", "adibe"},
                {"com/refinedmods/refinedstorage/common/constructordestructor/AbstractConstructorBlockEntity.class", "acbe"},
                {"com/refinedmods/refinedstorage/common/storage/portablegrid/AbstractPortableGridBlockEntity.class", "apgbe"},
                {"com/refinedmods/refinedstorage/neoforge/storage/ResourceHandlerExtractableStorage.class", "rhes"},
                {"com/refinedmods/refinedstorage/neoforge/storage/ResourceHandlerInsertableStorage.class", "rhis"},
        };
        int pending = 0;
        for (String[] sp : specs) {
            byte[] src = entries.get(sp[0]);
            if (src == null) throw new IllegalStateException("Missing: " + sp[0]);
            byte[] res = switch (sp[1]) {
                case "plat" -> patchPlatformImpl(src);
                case "fg_ins" -> patchFluidGridInsertion(src);
                case "fg_ext" -> patchFluidGridExtraction(src);
                case "srhp2" -> patchStaticProviderIter(src);
                case "ccrhp2", "ccc1" -> patchDupPostIncIter(src);
                case "bpi" -> patchBucketRollback(src);
                case "ams" -> patchAutocraftingMonitorScreen(src);
                case "acs" -> patchAutocrafterScreen(src);
                case "api" -> patchRefinedStorageApiImpl(src);
                case "ddim" -> patchDiskItemModel(src, 4);
                case "diim" -> patchDiskItemModel(src, 3);
                case "anci" -> patchAutocraftingComponent(src);
                case "ipsr" -> patchInventoryPlayerSlotReference(src);
                case "aprp", "arp" -> patchAmountGuardPacket(src);
                case "adibe", "acbe" -> patchSaveUpgrades(src);
                case "apgbe" -> patchPortableGridFromClientTag(src);
                case "rhes", "rhis" -> patchOpenCurrentTx(src);
                default -> throw new IllegalStateException("Unknown: " + sp[1]);
            };
            if (res != null) {
                pending++;
                if (mode.equals("apply")) {
                    Files.write(outDir.resolve(sp[0].replace("/", "__")), res);
                }
            }
        }
        System.out.println("PENDING=" + pending);
    }
}
"""


def _run_patcher(jar_path: Path, mode: str) -> tuple[int, dict[str, bytes]]:
    asm_cp = find_asm_classpath()
    javac = find_java_tool("javac")
    java = find_java_tool("java")
    with tempfile.TemporaryDirectory(prefix="rs_v25_") as td:
        work = Path(td)
        src = work / "PatchRsV25.java"
        cls = work / "cls"
        in_dir = work / "in"
        out_dir = work / "out"
        cls.mkdir()
        in_dir.mkdir()
        out_dir.mkdir()
        src.write_text(JAVA_PATCHER, encoding="utf-8")
        r = subprocess.run([javac, "-cp", asm_cp, "-d", str(cls), str(src)], capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"javac failed:\n{r.stdout}\n{r.stderr}")
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            for tc in TARGET_CLASSES:
                if tc not in names:
                    raise RuntimeError(f"Missing target class in {jar_path.name}: {tc}")
                (in_dir / tc.replace("/", "__")).write_bytes(zf.read(tc))
        r = subprocess.run(
            [java, "-cp", f"{cls}{os.pathsep}{asm_cp}", "PatchRsV25", mode, str(in_dir), str(out_dir)],
            capture_output=True, text=True,
        )
        if r.returncode != 0:
            raise RuntimeError(f"PatchRsV25 failed:\n{r.stdout}\n{r.stderr}")
        pending = -1
        for line in r.stdout.splitlines():
            if line.startswith("PENDING="):
                pending = int(line.split("=", 1)[1].strip())
        if pending < 0:
            raise RuntimeError(f"Unexpected output: {r.stdout}")
        repl = {}
        if mode == "apply":
            for p in sorted(out_dir.iterdir()):
                if p.name.endswith(".class"):
                    repl[p.name.replace("__", "/")] = p.read_bytes()
        return pending, repl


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
    rewrite_jar_atomic(jar_path, repl)
    verify_zip_integrity(jar_path)
    print(f"APPLY {jar_path.name}: patched {len(repl)} entries (sha256={sha256_file(jar_path)})")
    return 0


def self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="rs_v25_st_") as td:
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
