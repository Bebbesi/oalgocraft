#!/usr/bin/env python3
"""
v23 Wave 1 Deep Java & Modpack Performance Optimization patcher (MC 26.4).

Eliminates three concrete server-tick CPU and allocation hotspots identified in
Superflat Tech Lab JFR profiles (`profile_20261223_204141` & `profile_20261223_210717`):

1. `--target productivebees` (`productivebees-26.4-13.13.0.jar`, preserves #352/#372/v21):
   - Hotspot: `cy.jdkdigital.productivebees.util.BeeHelper.itemCacheKey(ItemStack)`
     caused 53.5% of all Server-thread allocation events (1,629 MiB/60s in run 210717;
     21,202 MiB/60s in run 204141) and 2.0% of total Server-thread CPU from a single
     centrifuge. For every non-`BEE_TYPE` item it streamed ALL default prototype
     `DataComponentMap` entries (including MC 26.4 `minecraft:block_transformer` /
     `RuleBasedStateProvider` / `StateHolder.toString()`), converting each to String
     and O(K^2)-concatenating them with `Stream.reduce((a, b) -> a + b)`.
   - Fix: Inspect `stack.getComponentsPatch()` instead of the full default component map.
     When the patch is empty (99.9% of items), return `BuiltInRegistries.ITEM.getKey(item).toString()`
     directly with zero stream/StringBuilder churn; when non-empty, concatenate `patch.toString()`.

2. `--target titanium` (`Titanium-Suite-26.4.jar`, preserves v21 titanium backpack fix):
   - Hotspot: `com.buuz135.industrial.utils.CraftingUtils.getRecipeHolders(Level, RecipeType)`
     consumed 1.8% of total Server-thread CPU from a single machine by streaming ALL
     ~15,000+ recipes in `RecipeManager.getRecipes()`, filtering by `RecipeType`, and
     allocating a fresh `List` on every call.
   - Fix: Call `RecipeManager.recipeMap().byType(type)` directly (O(1) pre-indexed
     lookup, zero allocations — matching `CraftingUtils.getRecipeMap` 20 lines below).

3. `--target powah` (`Powah-26.4.0-alpha.jar`):
   - Hotspot: `owmii.powah.block.cable.CableBlockEntity.insertEnergy(...)` called
     `getCables()`, which allocated 2 `SubList`s + Guava `Iterables.concat`
     (`FluentIterable$3`) + 3 iterators on every single energy transfer call.
   - Fix: Replace the `getCables()` iteration inside `insertEnergy(...)` with direct
     indexed circular iteration over `this.net.cableList` starting at `startIndex`
     (zero heap allocations, identical round-robin semantics and `netInsertionGuard`
     `try/finally` invariant).

All transforms use ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS + explicit
F_FULL FrameNodes only (never COMPUTE_FRAMES), verified with ASM BasicVerifier before writing.
Deterministic ZIP timestamps (1980-01-01 00:00:00), sorted entries, ZIP_STORED JiJ.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

TARGETS = {
    "productivebees": "productivebees-26.4-13.13.0.jar",
    "titanium": "Titanium-Suite-26.4.jar",
    "powah": "Powah-26.4.0-alpha.jar",
}

DEFAULT_ASM_DIRS = [
    os.path.join(os.environ.get("LOCALAPPDATA", ""), "OalgoCraft", "_client", "libraries", "org", "ow2", "asm"),
    os.path.join(os.path.expanduser("~"), ".gradle", "caches", "modules-2", "files-2.1", "org.ow2.asm"),
]

JAVA_SRC = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;

public final class PatchPerfWave1 {
    private static final long FIXED_ZIP_TIME = 315532800000L; // 1980-01-01 00:00:00 UTC

    private static final String BEE_HELPER = "cy/jdkdigital/productivebees/util/BeeHelper.class";
    private static final String CRAFTING_UTILS = "com/buuz135/industrial/utils/CraftingUtils.class";
    private static final String CABLE_BE = "owmii/powah/block/cable/CableBlockEntity.class";

    private static byte[] readAll(InputStream is) throws IOException {
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        byte[] buf = new byte[16384];
        int n;
        while ((n = is.read(buf)) != -1) out.write(buf, 0, n);
        return out.toByteArray();
    }

    private static boolean isSigEntry(String name) {
        String u = name.toUpperCase(Locale.ROOT);
        return u.startsWith("META-INF/") && (u.endsWith(".SF") || u.endsWith(".DSA") || u.endsWith(".RSA") || u.endsWith(".EC"));
    }

    private static void verifyClass(ClassNode cn, byte[] bytecode) throws Exception {
        ClassNode check = new ClassNode();
        new ClassReader(bytecode).accept(check, 0);
        for (MethodNode mn : check.methods) {
            if (mn.instructions == null || mn.instructions.size() == 0) continue;
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            try {
                analyzer.analyze(check.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + check.name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
    }

    private static byte[] writeAndVerify(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] bytes = cw.toByteArray();
        verifyClass(cn, bytes);
        return bytes;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        return null;
    }

    private static boolean hasMethodCall(MethodNode mn, String owner, String name) {
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode min && min.owner.equals(owner) && min.name.equals(name)) {
                return true;
            }
        }
        return false;
    }

    private static boolean hasFieldRef(MethodNode mn, String owner, String name) {
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof FieldInsnNode fin && fin.owner.equals(owner) && fin.name.equals(name)) {
                return true;
            }
        }
        return false;
    }

    // -------------------------------------------------------------------------
    // 1. ProductiveBees: BeeHelper.itemCacheKey(ItemStack) -> DataComponentPatch fast path
    // -------------------------------------------------------------------------
    private static byte[] patchBeeHelper(byte[] raw, boolean checkOnly) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);
        MethodNode mn = findMethod(cn, "itemCacheKey", "(Lnet/minecraft/world/item/ItemStack;)Ljava/lang/String;");
        if (mn == null) {
            throw new IllegalStateException("Missing BeeHelper.itemCacheKey(ItemStack)String");
        }
        boolean alreadyPatched = hasMethodCall(mn, "net/minecraft/world/item/ItemStack", "getComponentsPatch")
                && !hasMethodCall(mn, "net/minecraft/world/item/ItemStack", "getComponents");
        if (alreadyPatched) {
            return null;
        }
        boolean isExpectedVanilla = hasMethodCall(mn, "net/minecraft/world/item/ItemStack", "getComponents")
                && hasMethodCall(mn, "net/minecraft/world/item/ItemStack", "has");
        if (!isExpectedVanilla) {
            throw new IllegalStateException("Unexpected bytecode in BeeHelper.itemCacheKey; refusing to patch");
        }
        if (checkOnly) {
            throw new IllegalStateException("UNPATCHED: BeeHelper.itemCacheKey");
        }

        InsnList insns = new InsnList();
        LabelNode lStart = new LabelNode();
        LabelNode lNoBee = new LabelNode();
        LabelNode lHasPatch = new LabelNode();
        LabelNode lEnd = new LabelNode();

        insns.add(lStart);
        // String key = BuiltInRegistries.ITEM.getKey(stack.getItem()).toString();
        insns.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/registries/BuiltInRegistries", "ITEM", "Lnet/minecraft/core/DefaultedRegistry;"));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "getItem", "()Lnet/minecraft/world/item/Item;", false));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/DefaultedRegistry", "getKey", "(Ljava/lang/Object;)Lnet/minecraft/resources/Identifier;", true));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/resources/Identifier", "toString", "()Ljava/lang/String;", false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 1));

        // if (stack.has(ModDataComponents.BEE_TYPE)) return key.concat(String.valueOf(stack.get(ModDataComponents.BEE_TYPE)));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new FieldInsnNode(Opcodes.GETSTATIC, "cy/jdkdigital/productivebees/init/ModDataComponents", "BEE_TYPE", "Ljava/util/function/Supplier;"));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "has", "(Ljava/util/function/Supplier;)Z", false));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, lNoBee));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new FieldInsnNode(Opcodes.GETSTATIC, "cy/jdkdigital/productivebees/init/ModDataComponents", "BEE_TYPE", "Ljava/util/function/Supplier;"));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "get", "(Ljava/util/function/Supplier;)Ljava/lang/Object;", false));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/String", "valueOf", "(Ljava/lang/Object;)Ljava/lang/String;", false));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "concat", "(Ljava/lang/String;)Ljava/lang/String;", false));
        insns.add(new InsnNode(Opcodes.ARETURN));

        // DataComponentPatch patch = stack.getComponentsPatch();
        // if (patch.isEmpty()) return key;
        insns.add(lNoBee);
        insns.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{
                "net/minecraft/world/item/ItemStack",
                "java/lang/String"
        }, 0, new Object[0]));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "getComponentsPatch", "()Lnet/minecraft/core/component/DataComponentPatch;", false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 2));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/component/DataComponentPatch", "isEmpty", "()Z", false));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, lHasPatch));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new InsnNode(Opcodes.ARETURN));

        // return key.concat(patch.toString());
        insns.add(lHasPatch);
        insns.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{
                "net/minecraft/world/item/ItemStack",
                "java/lang/String",
                "net/minecraft/core/component/DataComponentPatch"
        }, 0, new Object[0]));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/component/DataComponentPatch", "toString", "()Ljava/lang/String;", false));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "concat", "(Ljava/lang/String;)Ljava/lang/String;", false));
        insns.add(new InsnNode(Opcodes.ARETURN));
        insns.add(lEnd);

        mn.instructions = insns;
        mn.tryCatchBlocks = new ArrayList<>();
        mn.localVariables = null;
        return writeAndVerify(cn);
    }

    // -------------------------------------------------------------------------
    // 2. Industrial Foregoing (Titanium-Suite): CraftingUtils.getRecipeHolders -> O(1) RecipeMap.byType
    // -------------------------------------------------------------------------
    private static byte[] patchCraftingUtils(byte[] raw, boolean checkOnly) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);
        MethodNode mn = findMethod(cn, "getRecipeHolders", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/world/item/crafting/RecipeType;)Ljava/util/Collection;");
        if (mn == null) {
            throw new IllegalStateException("Missing CraftingUtils.getRecipeHolders(Level, RecipeType)Collection");
        }
        boolean alreadyPatched = hasMethodCall(mn, "net/minecraft/world/item/crafting/RecipeManager", "recipeMap")
                && !hasMethodCall(mn, "net/minecraft/world/item/crafting/RecipeManager", "getRecipes");
        if (alreadyPatched) {
            return null;
        }
        boolean isExpectedVanilla = hasMethodCall(mn, "net/minecraft/world/item/crafting/RecipeManager", "getRecipes")
                && hasMethodCall(mn, "com/buuz135/industrial/plugin/RecipeViewerHelper", "clientRecipes");
        if (!isExpectedVanilla) {
            throw new IllegalStateException("Unexpected bytecode in CraftingUtils.getRecipeHolders; refusing to patch");
        }
        if (checkOnly) {
            throw new IllegalStateException("UNPATCHED: CraftingUtils.getRecipeHolders");
        }

        InsnList insns = new InsnList();
        LabelNode lClient = new LabelNode();

        // RecipeAccess access = level.recipeAccess();
        // if (access instanceof RecipeManager mgr) return mgr.recipeMap().byType(type);
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "recipeAccess", "()Lnet/minecraft/world/item/crafting/RecipeAccess;", false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 2));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/world/item/crafting/RecipeManager"));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, lClient));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/crafting/RecipeManager"));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/crafting/RecipeManager", "recipeMap", "()Lnet/minecraft/world/item/crafting/RecipeMap;", false));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/crafting/RecipeMap", "byType", "(Lnet/minecraft/world/item/crafting/RecipeType;)Ljava/util/Collection;", false));
        insns.add(new InsnNode(Opcodes.ARETURN));

        // return RecipeViewerHelper.clientRecipes().byType(type);
        insns.add(lClient);
        insns.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{
                "net/minecraft/world/level/Level",
                "net/minecraft/world/item/crafting/RecipeType",
                "net/minecraft/world/item/crafting/RecipeAccess"
        }, 0, new Object[0]));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/buuz135/industrial/plugin/RecipeViewerHelper", "clientRecipes", "()Lnet/minecraft/world/item/crafting/RecipeMap;", false));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/crafting/RecipeMap", "byType", "(Lnet/minecraft/world/item/crafting/RecipeType;)Ljava/util/Collection;", false));
        insns.add(new InsnNode(Opcodes.ARETURN));

        mn.instructions = insns;
        mn.tryCatchBlocks = new ArrayList<>();
        mn.localVariables = null;
        return writeAndVerify(cn);
    }

    // -------------------------------------------------------------------------
    // 3. Powah: CableBlockEntity.insertEnergy -> zero-alloc indexed loop over net.cableList
    // -------------------------------------------------------------------------
    private static byte[] patchCableBlockEntity(byte[] raw, boolean checkOnly) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);
        MethodNode mn = findMethod(cn, "insertEnergy", "(JLnet/neoforged/neoforge/transfer/transaction/TransactionContext;Lnet/minecraft/core/Direction;)J");
        if (mn == null) {
            throw new IllegalStateException("Missing CableBlockEntity.insertEnergy");
        }
        boolean alreadyPatched = hasFieldRef(mn, "owmii/powah/block/cable/CableNet", "cableList")
                && !hasMethodCall(mn, "owmii/powah/block/cable/CableBlockEntity", "getCables");
        if (alreadyPatched) {
            return null;
        }
        boolean isExpectedVanilla = hasMethodCall(mn, "owmii/powah/block/cable/CableBlockEntity", "getCables")
                && hasMethodCall(mn, "owmii/powah/block/cable/CableBlockEntity", "pushEnergy");
        if (!isExpectedVanilla) {
            throw new IllegalStateException("Unexpected bytecode in CableBlockEntity.insertEnergy; refusing to patch");
        }
        if (checkOnly) {
            throw new IllegalStateException("UNPATCHED: CableBlockEntity.insertEnergy");
        }

        final String CBE = "owmii/powah/block/cable/CableBlockEntity";
        final String TX = "net/neoforged/neoforge/transfer/transaction/TransactionContext";
        final String DIR = "net/minecraft/core/Direction";
        final String SL = "net/minecraft/server/level/ServerLevel";
        final String MB = "org/apache/commons/lang3/mutable/MutableBoolean";

        InsnList insns = new InsnList();
        LabelNode lRet0 = new LabelNode();
        LabelNode lNetReady = new LabelNode();
        LabelNode lStartReady = new LabelNode();
        LabelNode lTryStart = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lIdxOk = new LabelNode();
        LabelNode lNext = new LabelNode();
        LabelNode lLoopEnd = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();

        // Locals:
        // 0: this (CBE)
        // 1-2: maxAmount (LONG)
        // 3: tx (TX)
        // 4: dir (DIR)
        // 5: serverLevel (SL)
        // 6-7: inserted (LONG)
        // 8: cableList (List)
        // 9: guard (MB)
        // 10: size (INT)
        // 11: start (INT)
        // 12: i (INT)
        // 13: cable (CBE)
        // 14-15: rem (LONG)

        // if (!(level instanceof ServerLevel serverLevel) || dir == null || !checkRedstone() || !canReceiveEnergy(dir)) return 0L;
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new FieldInsnNode(Opcodes.GETFIELD, CBE, "level", "Lnet/minecraft/world/level/Level;"));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 5));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 5));
        insns.add(new TypeInsnNode(Opcodes.INSTANCEOF, SL));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, lRet0));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 5));
        insns.add(new TypeInsnNode(Opcodes.CHECKCAST, SL));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 5));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 4));
        insns.add(new JumpInsnNode(Opcodes.IFNULL, lRet0));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CBE, "checkRedstone", "()Z", false));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, lRet0));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 4));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CBE, "canReceiveEnergy", "(Lnet/minecraft/core/Direction;)Z", false));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, lRet0));

        // startIndexJournal.updateSnapshots(tx);
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new FieldInsnNode(Opcodes.GETFIELD, CBE, "startIndexJournal", "Lnet/neoforged/neoforge/transfer/transaction/SnapshotJournal;"));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 3));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/neoforge/transfer/transaction/SnapshotJournal", "updateSnapshots", "(Lnet/neoforged/neoforge/transfer/transaction/TransactionContext;)V", false));

        // long inserted = 0L;
        insns.add(new InsnNode(Opcodes.LCONST_0));
        insns.add(new VarInsnNode(Opcodes.LSTORE, 6));

        // if (this.net == null) CableNet.calculateNetwork(this);
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new FieldInsnNode(Opcodes.GETFIELD, CBE, "net", "Lowmii/powah/block/cable/CableNet;"));
        insns.add(new JumpInsnNode(Opcodes.IFNONNULL, lNetReady));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "owmii/powah/block/cable/CableNet", "calculateNetwork", "(Lowmii/powah/block/cable/CableBlockEntity;)V", false));

        insns.add(lNetReady);
        insns.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{CBE, Opcodes.LONG, TX, DIR, SL, Opcodes.LONG}, 0, new Object[0]));

        // List cableList = this.net.cableList;
        // MutableBoolean guard = this.netInsertionGuard;
        // int size = cableList.size();
        // int start = 0;
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new FieldInsnNode(Opcodes.GETFIELD, CBE, "net", "Lowmii/powah/block/cable/CableNet;"));
        insns.add(new FieldInsnNode(Opcodes.GETFIELD, "owmii/powah/block/cable/CableNet", "cableList", "Ljava/util/List;"));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 8));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new FieldInsnNode(Opcodes.GETFIELD, CBE, "netInsertionGuard", "Lorg/apache/commons/lang3/mutable/MutableBoolean;"));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 9));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 8));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        insns.add(new VarInsnNode(Opcodes.ISTORE, 10));
        insns.add(new InsnNode(Opcodes.ICONST_0));
        insns.add(new VarInsnNode(Opcodes.ISTORE, 11));

        // if (size > 0) { start = this.startIndex % size; if (start < 0) start += size; }
        insns.add(new VarInsnNode(Opcodes.ILOAD, 10));
        insns.add(new JumpInsnNode(Opcodes.IFLE, lStartReady));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new FieldInsnNode(Opcodes.GETFIELD, CBE, "startIndex", "I"));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 10));
        insns.add(new InsnNode(Opcodes.IREM));
        insns.add(new VarInsnNode(Opcodes.ISTORE, 11));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 11));
        insns.add(new JumpInsnNode(Opcodes.IFGE, lStartReady));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 11));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 10));
        insns.add(new InsnNode(Opcodes.IADD));
        insns.add(new VarInsnNode(Opcodes.ISTORE, 11));

        insns.add(lStartReady);
        insns.add(new FrameNode(Opcodes.F_FULL, 10, new Object[]{
                CBE, Opcodes.LONG, TX, DIR, SL, Opcodes.LONG, "java/util/List", MB, Opcodes.INTEGER, Opcodes.INTEGER
        }, 0, new Object[0]));

        // this.startIndex = start;
        // if (guard.isTrue()) return 0L;
        // guard.setTrue();
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 11));
        insns.add(new FieldInsnNode(Opcodes.PUTFIELD, CBE, "startIndex", "I"));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 9));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MB, "isTrue", "()Z", false));
        insns.add(new JumpInsnNode(Opcodes.IFNE, lRet0));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 9));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MB, "setTrue", "()V", false));

        // try {
        insns.add(lTryStart);
        // this.startIndex++;
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new InsnNode(Opcodes.DUP));
        insns.add(new FieldInsnNode(Opcodes.GETFIELD, CBE, "startIndex", "I"));
        insns.add(new InsnNode(Opcodes.ICONST_1));
        insns.add(new InsnNode(Opcodes.IADD));
        insns.add(new FieldInsnNode(Opcodes.PUTFIELD, CBE, "startIndex", "I"));

        // for (int i = 0; i < size; i++) {
        insns.add(new InsnNode(Opcodes.ICONST_0));
        insns.add(new VarInsnNode(Opcodes.ISTORE, 12));

        insns.add(lLoop);
        insns.add(new FrameNode(Opcodes.F_FULL, 11, new Object[]{
                CBE, Opcodes.LONG, TX, DIR, SL, Opcodes.LONG, "java/util/List", MB, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER
        }, 0, new Object[0]));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 12));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 10));
        insns.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lLoopEnd));

        // int idx = start + i; if (idx >= size) idx -= size;
        insns.add(new VarInsnNode(Opcodes.ILOAD, 11));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 12));
        insns.add(new InsnNode(Opcodes.IADD));
        insns.add(new InsnNode(Opcodes.DUP));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 10));
        insns.add(new JumpInsnNode(Opcodes.IF_ICMPLT, lIdxOk));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 10));
        insns.add(new InsnNode(Opcodes.ISUB));

        insns.add(lIdxOk);
        insns.add(new FrameNode(Opcodes.F_FULL, 11, new Object[]{
                CBE, Opcodes.LONG, TX, DIR, SL, Opcodes.LONG, "java/util/List", MB, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER
        }, 1, new Object[]{Opcodes.INTEGER}));

        // CableBlockEntity cable = (CableBlockEntity) cableList.get(idx);
        insns.add(new VarInsnNode(Opcodes.ALOAD, 8));
        insns.add(new InsnNode(Opcodes.SWAP));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        insns.add(new TypeInsnNode(Opcodes.CHECKCAST, CBE));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 13));

        // long rem = maxAmount - inserted; if (rem <= 0L) break;
        insns.add(new VarInsnNode(Opcodes.LLOAD, 1));
        insns.add(new VarInsnNode(Opcodes.LLOAD, 6));
        insns.add(new InsnNode(Opcodes.LSUB));
        insns.add(new VarInsnNode(Opcodes.LSTORE, 14));
        insns.add(new VarInsnNode(Opcodes.LLOAD, 14));
        insns.add(new InsnNode(Opcodes.LCONST_0));
        insns.add(new InsnNode(Opcodes.LCMP));
        insns.add(new JumpInsnNode(Opcodes.IFLE, lLoopEnd));

        // if (!cable.energySides.isEmpty() && cable.isActive())
        //     inserted += cable.pushEnergy(serverLevel, rem, tx, dir, this);
        insns.add(new VarInsnNode(Opcodes.ALOAD, 13));
        insns.add(new FieldInsnNode(Opcodes.GETFIELD, CBE, "energySides", "Ljava/util/EnumSet;"));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/EnumSet", "isEmpty", "()Z", false));
        insns.add(new JumpInsnNode(Opcodes.IFNE, lNext));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 13));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CBE, "isActive", "()Z", false));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
        insns.add(new VarInsnNode(Opcodes.LLOAD, 6));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 13));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 5));
        insns.add(new VarInsnNode(Opcodes.LLOAD, 14));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 3));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 4));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CBE, "pushEnergy",
                "(Lnet/minecraft/server/level/ServerLevel;JLnet/neoforged/neoforge/transfer/transaction/TransactionContext;Lnet/minecraft/core/Direction;Lowmii/powah/block/cable/CableBlockEntity;)J", false));
        insns.add(new InsnNode(Opcodes.LADD));
        insns.add(new VarInsnNode(Opcodes.LSTORE, 6));

        insns.add(lNext);
        insns.add(new FrameNode(Opcodes.F_FULL, 11, new Object[]{
                CBE, Opcodes.LONG, TX, DIR, SL, Opcodes.LONG, "java/util/List", MB, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER
        }, 0, new Object[0]));
        insns.add(new IincInsnNode(12, 1));
        insns.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        insns.add(lLoopEnd);
        insns.add(new FrameNode(Opcodes.F_FULL, 11, new Object[]{
                CBE, Opcodes.LONG, TX, DIR, SL, Opcodes.LONG, "java/util/List", MB, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER
        }, 0, new Object[0]));
        insns.add(lTryEnd);
        insns.add(new VarInsnNode(Opcodes.ALOAD, 9));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MB, "setFalse", "()V", false));
        insns.add(new VarInsnNode(Opcodes.LLOAD, 6));
        insns.add(new InsnNode(Opcodes.LRETURN));

        // } finally { guard.setFalse(); }
        insns.add(lCatch);
        insns.add(new FrameNode(Opcodes.F_FULL, 10, new Object[]{
                CBE, Opcodes.LONG, TX, DIR, SL, Opcodes.LONG, "java/util/List", MB, Opcodes.INTEGER, Opcodes.INTEGER
        }, 1, new Object[]{"java/lang/Throwable"}));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 9));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MB, "setFalse", "()V", false));
        insns.add(new InsnNode(Opcodes.ATHROW));

        // return 0L;
        insns.add(lRet0);
        insns.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{CBE, Opcodes.LONG, TX, DIR}, 0, new Object[0]));
        insns.add(new InsnNode(Opcodes.LCONST_0));
        insns.add(new InsnNode(Opcodes.LRETURN));

        mn.instructions = insns;
        mn.tryCatchBlocks = new ArrayList<>();
        mn.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, null));
        mn.localVariables = null;
        return writeAndVerify(cn);
    }

    private static void rewriteJarDeterministic(Path jarPath, Map<String, byte[]> replacements) throws Exception {
        Map<String, byte[]> entries = new TreeMap<>();
        Map<String, Boolean> storedFlags = new HashMap<>();
        try (ZipFile zin = new ZipFile(jarPath.toFile())) {
            Enumeration<? extends ZipEntry> en = zin.entries();
            while (en.hasMoreElements()) {
                ZipEntry ze = en.nextElement();
                String name = ze.getName();
                if (isSigEntry(name) || entries.containsKey(name)) continue;
                byte[] payload = replacements.get(name);
                if (payload == null) {
                    try (InputStream is = zin.getInputStream(ze)) {
                        payload = readAll(is);
                    }
                }
                entries.put(name, payload);
                boolean store = ze.isDirectory() || name.toLowerCase(Locale.ROOT).endsWith(".jar") || ze.getMethod() == ZipEntry.STORED;
                storedFlags.put(name, store);
            }
        }
        Path tmp = Files.createTempFile(jarPath.getParent(), ".v23_perf_w1_", ".jar");
        try {
            try (ZipOutputStream zout = new ZipOutputStream(Files.newOutputStream(tmp))) {
                for (Map.Entry<String, byte[]> e : entries.entrySet()) {
                    String name = e.getKey();
                    byte[] payload = e.getValue();
                    ZipEntry outE = new ZipEntry(name);
                    outE.setTime(FIXED_ZIP_TIME);
                    if (Boolean.TRUE.equals(storedFlags.get(name))) {
                        outE.setMethod(ZipEntry.STORED);
                        outE.setSize(payload.length);
                        outE.setCompressedSize(payload.length);
                        CRC32 crc = new CRC32();
                        crc.update(payload);
                        outE.setCrc(crc.getValue());
                    } else {
                        outE.setMethod(ZipEntry.DEFLATED);
                    }
                    zout.putNextEntry(outE);
                    if (payload.length > 0) zout.write(payload);
                    zout.closeEntry();
                }
            }
            Files.move(tmp, jarPath, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
        } finally {
            Files.deleteIfExists(tmp);
        }
    }

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            System.err.println("Usage: PatchPerfWave1 <check|apply> <productivebees|titanium|powah> <jarPath>");
            System.exit(2);
        }
        boolean checkOnly = "check".equals(args[0]);
        String target = args[1];
        Path jarPath = Path.of(args[2]);

        String entryName;
        switch (target) {
            case "productivebees": entryName = BEE_HELPER; break;
            case "titanium": entryName = CRAFTING_UTILS; break;
            case "powah": entryName = CABLE_BE; break;
            default:
                System.err.println("Unknown target: " + target);
                System.exit(2);
                return;
        }

        byte[] raw;
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            ZipEntry ze = zf.getEntry(entryName);
            if (ze == null) {
                System.err.println("ERROR: Missing entry " + entryName + " in " + jarPath);
                System.exit(2);
                return;
            }
            try (InputStream is = zf.getInputStream(ze)) {
                raw = readAll(is);
            }
        }

        byte[] patched;
        try {
            switch (target) {
                case "productivebees": patched = patchBeeHelper(raw, checkOnly); break;
                case "titanium": patched = patchCraftingUtils(raw, checkOnly); break;
                case "powah": patched = patchCableBlockEntity(raw, checkOnly); break;
                default: throw new AssertionError();
            }
        } catch (IllegalStateException ex) {
            System.err.println("ERROR [" + target + "]: " + ex.getMessage());
            System.exit(checkOnly && ex.getMessage().startsWith("UNPATCHED:") ? 1 : 2);
            return;
        }

        if (patched == null) {
            System.out.println((checkOnly ? "OK (already patched): " : "NOOP (already patched): ") + target + " -> " + jarPath.getFileName());
            return;
        }

        Map<String, byte[]> replacements = new HashMap<>();
        replacements.put(entryName, patched);
        rewriteJarDeterministic(jarPath, replacements);
        System.out.println("PATCHED: " + target + " -> " + jarPath.getFileName() + " (" + entryName + ")");
    }
}
"""


def find_asm_jars(asm_dir: str | None) -> list[Path]:
    cands = [Path(asm_dir)] if asm_dir else [Path(d) for d in DEFAULT_ASM_DIRS]
    prefixes = ("asm-9.", "asm-tree-9.", "asm-commons-9.", "asm-util-9.", "asm-analysis-9.")
    for d in cands:
        if d.is_dir():
            jars = sorted(d.rglob("*.jar"))
            by_prefix: dict[str, Path] = {}
            for j in jars:
                if "-sources" in j.name or "-javadoc" in j.name:
                    continue
                for pfx in prefixes:
                    if j.name.startswith(pfx):
                        by_prefix[pfx] = j
            if all(pfx in by_prefix for pfx in ("asm-9.", "asm-tree-9.", "asm-util-9.", "asm-analysis-9.")):
                return list(by_prefix.values())
    raise FileNotFoundError("OW2 ASM 9.x jars not found; pass --asm-dir")


def find_java_tools() -> tuple[str, str]:
    javac = shutil.which("javac")
    java = shutil.which("java")
    if javac and java:
        return javac, java
    for base in (
        Path(r"C:\oalgocraft\_build\jdk25\bin"),
        Path(r"C:\Program Files\Eclipse Adoptium\jdk-25.0.5.10002-hotspot\bin"),
        Path(r"C:\Program Files\Eclipse Adoptium\jdk-21.0.10.7-hotspot\bin"),
    ):
        if (base / "javac.exe").is_file() and (base / "java.exe").is_file():
            return str(base / "javac.exe"), str(base / "java.exe")
    raise FileNotFoundError("JDK javac/java not found")


def resolve_targets(path_arg: str, target_arg: str) -> list[tuple[str, Path]]:
    p = Path(path_arg)
    if p.is_file():
        if target_arg != "all":
            return [(target_arg, p)]
        lname = p.name.lower()
        if "productivebees" in lname:
            return [("productivebees", p)]
        if "titanium" in lname:
            return [("titanium", p)]
        if "powah" in lname:
            return [("powah", p)]
        raise ValueError(f"Cannot infer --target from filename {p.name}; specify --target")
    if not p.is_dir():
        raise FileNotFoundError(f"Path not found: {p}")
    keys = list(TARGETS.keys()) if target_arg == "all" else [target_arg]
    out: list[tuple[str, Path]] = []
    for k in keys:
        cand = p / TARGETS[k]
        if not cand.is_file():
            raise FileNotFoundError(f"Could not find {TARGETS[k]} in {p}")
        out.append((k, cand))
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="v23 Wave 1 performance patcher: ProductiveBees itemCacheKey, Industrial Foregoing getRecipeHolders, Powah CableBlockEntity.insertEnergy."
    )
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--apply", metavar="PATH", help="Mods directory or single target JAR to patch.")
    g.add_argument("--check", metavar="PATH", help="Mods directory or single target JAR to verify.")
    ap.add_argument("--target", choices=("all", "productivebees", "titanium", "powah"), default="all")
    ap.add_argument("--asm-dir", help="Directory containing OW2 ASM 9.x jars.")
    args = ap.parse_args(argv)

    try:
        items = resolve_targets(args.apply or args.check, args.target)
    except (FileNotFoundError, ValueError) as exc:
        sys.stderr.write(f"ERROR: {exc}\n")
        return 2

    mode = "check" if args.check else "apply"
    asm_jars = find_asm_jars(args.asm_dir)
    cp = os.pathsep.join(str(j) for j in asm_jars)
    javac, java = find_java_tools()

    with tempfile.TemporaryDirectory(prefix="v23_perf_w1_") as td:
        src = Path(td) / "PatchPerfWave1.java"
        src.write_text(JAVA_SRC, encoding="utf-8")
        c = subprocess.run([javac, "-cp", cp, "-d", td, str(src)], capture_output=True)
        if c.returncode != 0:
            sys.stderr.write(c.stderr.decode("utf-8", "replace"))
            return 2
        rc = 0
        for target_name, jar_path in items:
            r = subprocess.run(
                [java, "-cp", td + os.pathsep + cp, "PatchPerfWave1", mode, target_name, str(jar_path)],
                capture_output=True,
            )
            if r.stdout:
                sys.stdout.write(r.stdout.decode("utf-8", "replace"))
            if r.stderr:
                sys.stderr.write(r.stderr.decode("utf-8", "replace"))
            if r.returncode != 0:
                rc = r.returncode
        return rc


if __name__ == "__main__":
    sys.exit(main())
