#!/usr/bin/env python3
"""
v23 Worldgen / Datapack Load Speed Optimization patcher for MC 26.4.

Eliminates two O(N^2) serial stalls measured in headless fresh world creation JFR:

1. `--target nourished` (`Nourished-Suite-26.4.jar`):
   `dev.marie.framework.compat.AutoCompatDiscovery.collectSourceItems(String, Map)`
   - Root cause: `discover()` loops over all ~240 loaded mods on the `main` thread and calls
     `collectSourceItems(modId, map)`, which iterates the entire `BuiltInRegistries.ITEM`
     registry (~30,000+ items) from start to finish on EVERY mod (~7.2M `itemKey()` lookups,
     ~2.0s serial stall on `main` during `DefaultDataComponentsBoundEvent`).
   - Fix: Replaces `BuiltInRegistries.ITEM.iterator()` with `oalgo$itemsForNamespace(modId)`,
     which indexes `BuiltInRegistries.ITEM` by namespace in a single O(I) pass (validated
     against `BuiltInRegistries.ITEM.size()`), and clears the temporary cache before `discover()`
     returns (zero retained heap). Preserves prior `#442` Nourished leak-fix patches.

2. `--target ae2lt` (`AE2-Suite-26.4.jar`):
   `com.moakiee.ae2lt.machine.overloadfactory.recipe.InscriberProcessorAdapter.compressions(Collection)`
   - Root cause: Nested O(N_compress * N_uncompress) loop over thousands of 2x2/3x3 block
     compression recipes x thousands of single-input crafting recipes (~3.65s serial stall on
     `Worker-Main` during `RecipeManager` / `InscriberProcessorRecipeLoader`).
   - Fix: Adds a per-instance lazy `HashMap<Holder<Item>, ArrayList<RecipeHolder>>` index
     (`oalgo$uncompressCandidates(List, ItemStackTemplate)`) over valid 4x/9x non-custom
     single-input uncompression recipes, reducing the inner loop from O(N) to O(1) while
     preserving 100% identical recipe ordering and output.

Uses ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS + explicit F_FULL FrameNodes only
(never COMPUTE_FRAMES), verified with ASM BasicVerifier before writing.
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

TARGET_JARS = {
    "nourished": "Nourished-Suite-26.4.jar",
    "ae2lt": "AE2-Suite-26.4.jar",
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

public final class PatchDatapackO2 {
    private static final long FIXED_ZIP_TIME = 315532800000L; // 1980-01-01 00:00:00 UTC

    // --- Target 1: Nourished / MarieLib AutoCompatDiscovery ---
    private static final String ACD_CLASS = "dev/marie/framework/compat/AutoCompatDiscovery.class";
    private static final String ACD_OWNER = "dev/marie/framework/compat/AutoCompatDiscovery";
    private static final String ACD_FIELD_MAP = "oalgo$nsItems";
    private static final String ACD_FIELD_SIZE = "oalgo$nsSize";
    private static final String ACD_HELPER = "oalgo$itemsForNamespace";
    private static final String ACD_HELPER_DESC = "(Ljava/lang/String;)Ljava/util/Iterator;";

    // --- Target 2: AE2LT InscriberProcessorAdapter ---
    private static final String IPA_CLASS =
            "com/moakiee/ae2lt/machine/overloadfactory/recipe/InscriberProcessorAdapter.class";
    private static final String IPA_OWNER =
            "com/moakiee/ae2lt/machine/overloadfactory/recipe/InscriberProcessorAdapter";
    private static final String IPA_FIELD_INDEX = "oalgo$uncompressIndex";
    private static final String IPA_HELPER = "oalgo$uncompressCandidates";
    private static final String IPA_HELPER_DESC =
            "(Ljava/util/List;Lnet/minecraft/world/item/ItemStackTemplate;)Ljava/util/List;";

    private static byte[] readAll(InputStream is) throws IOException {
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        byte[] buf = new byte[16384];
        int n;
        while ((n = is.read(buf)) != -1) out.write(buf, 0, n);
        return out.toByteArray();
    }

    private static boolean isSigEntry(String name) {
        String u = name.toUpperCase(Locale.ROOT);
        return u.startsWith("META-INF/")
                && (u.endsWith(".SF") || u.endsWith(".DSA") || u.endsWith(".RSA") || u.endsWith(".EC"));
    }

    private static void verifyClass(byte[] bytecode) throws Exception {
        ClassNode check = new ClassNode();
        new ClassReader(bytecode).accept(check, 0);
        for (MethodNode mn : check.methods) {
            if (mn.instructions == null || mn.instructions.size() == 0) continue;
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            try {
                analyzer.analyze(check.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException(
                        "BasicVerifier failed on " + check.name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
    }

    private static byte[] writeAndVerify(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] bytes = cw.toByteArray();
        verifyClass(bytes);
        return bytes;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        return null;
    }

    private static boolean hasField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) {
            if (fn.name.equals(name)) return true;
        }
        return false;
    }

    private static boolean hasMethodCall(MethodNode mn, String owner, String name) {
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode min && min.owner.equals(owner) && min.name.equals(name)) {
                return true;
            }
        }
        return false;
    }

    // ==================== TARGET 1: AutoCompatDiscovery ====================
    private static MethodNode buildAcdHelper() {
        // private static Iterator oalgo$itemsForNamespace(String modId)
        // Locals:
        //   0: String modId
        //   1: HashMap map
        //   2: int curSize
        //   3: Iterator it
        //   4: Item item
        //   5: Identifier key
        //   6: String ns
        //   7: ArrayList bucket
        MethodNode m = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                ACD_HELPER,
                ACD_HELPER_DESC,
                null,
                null);
        InsnList il = m.instructions;

        LabelNode lRebuild = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lHaveBucket = new LabelNode();
        LabelNode lLookup = new LabelNode();
        LabelNode lEmpty = new LabelNode();

        // HashMap map = oalgo$nsItems;
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, ACD_OWNER, ACD_FIELD_MAP, "Ljava/util/HashMap;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));

        // int curSize = BuiltInRegistries.ITEM.size();
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/registries/BuiltInRegistries",
                "ITEM", "Lnet/minecraft/core/DefaultedRegistry;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/DefaultedRegistry",
                "size", "()I", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, 2));

        // if (map != null && oalgo$nsSize == curSize) goto lLookup;
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRebuild));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, ACD_OWNER, ACD_FIELD_SIZE, "I"));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPEQ, lLookup));

        // Rebuild: map = new HashMap(512);
        il.add(lRebuild);
        il.add(new FrameNode(Opcodes.F_FULL, 3,
                new Object[]{"java/lang/String", "java/util/HashMap", Opcodes.INTEGER},
                0, new Object[]{}));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/HashMap"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new IntInsnNode(Opcodes.SIPUSH, 512));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/HashMap", "<init>", "(I)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));

        // Iterator it = BuiltInRegistries.ITEM.iterator();
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/registries/BuiltInRegistries",
                "ITEM", "Lnet/minecraft/core/DefaultedRegistry;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/DefaultedRegistry",
                "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));

        // while (it.hasNext())
        il.add(lLoop);
        il.add(new FrameNode(Opcodes.F_FULL, 4,
                new Object[]{"java/lang/String", "java/util/HashMap", Opcodes.INTEGER, "java/util/Iterator"},
                0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        LabelNode lLoopDone = new LabelNode();
        il.add(new JumpInsnNode(Opcodes.IFEQ, lLoopDone));

        // Item item = (Item) it.next();
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/Item"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));

        // Identifier key = MarieRegistryUtils.itemKey(item);
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "dev/marie/framework/util/MarieRegistryUtils",
                "itemKey", "(Lnet/minecraft/world/item/Item;)Lnet/minecraft/resources/Identifier;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lLoop));

        // String ns = key.getNamespace();
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/resources/Identifier",
                "getNamespace", "()Ljava/lang/String;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));

        // ArrayList bucket = (ArrayList) map.get(ns);
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashMap",
                "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/ArrayList"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));

        // if (bucket == null) { bucket = new ArrayList(); map.put(ns, bucket); }
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHaveBucket));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashMap",
                "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new InsnNode(Opcodes.POP));

        // bucket.add(item);
        il.add(lHaveBucket);
        il.add(new FrameNode(Opcodes.F_FULL, 8,
                new Object[]{"java/lang/String", "java/util/HashMap", Opcodes.INTEGER, "java/util/Iterator",
                        "net/minecraft/world/item/Item", "net/minecraft/resources/Identifier",
                        "java/lang/String", "java/util/ArrayList"},
                0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList",
                "add", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        // Store cache
        il.add(lLoopDone);
        il.add(new FrameNode(Opcodes.F_FULL, 4,
                new Object[]{"java/lang/String", "java/util/HashMap", Opcodes.INTEGER, "java/util/Iterator"},
                0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, ACD_OWNER, ACD_FIELD_SIZE, "I"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, ACD_OWNER, ACD_FIELD_MAP, "Ljava/util/HashMap;"));

        // Lookup: List list = (List) map.get(modId);
        il.add(lLookup);
        il.add(new FrameNode(Opcodes.F_FULL, 3,
                new Object[]{"java/lang/String", "java/util/HashMap", Opcodes.INTEGER},
                0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashMap",
                "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/List"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lEmpty));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List",
                "iterator", "()Ljava/util/Iterator;", true));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lEmpty);
        il.add(new FrameNode(Opcodes.F_FULL, 3,
                new Object[]{"java/lang/String", "java/util/HashMap", Opcodes.INTEGER},
                1, new Object[]{"java/util/List"}));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Collections",
                "emptyIterator", "()Ljava/util/Iterator;", false));
        il.add(new InsnNode(Opcodes.ARETURN));

        return m;
    }

    private static byte[] patchAutoCompatDiscovery(byte[] raw, boolean checkOnly) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);

        MethodNode collect = findMethod(cn, "collectSourceItems", "(Ljava/lang/String;Ljava/util/Map;)Ljava/util/List;");
        MethodNode discover = findMethod(cn, "discover", "()V");
        if (collect == null || discover == null) {
            throw new IllegalStateException("Missing AutoCompatDiscovery.collectSourceItems or discover");
        }

        boolean already = hasField(cn, ACD_FIELD_MAP)
                && findMethod(cn, ACD_HELPER, ACD_HELPER_DESC) != null
                && hasMethodCall(collect, ACD_OWNER, ACD_HELPER);
        if (already) return null;

        // Locate GETSTATIC BuiltInRegistries.ITEM followed by INVOKEINTERFACE DefaultedRegistry.iterator()
        FieldInsnNode getItemReg = null;
        MethodInsnNode callIter = null;
        for (AbstractInsnNode insn = collect.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof FieldInsnNode fin
                    && fin.getOpcode() == Opcodes.GETSTATIC
                    && fin.owner.equals("net/minecraft/core/registries/BuiltInRegistries")
                    && fin.name.equals("ITEM")) {
                AbstractInsnNode nx = fin.getNext();
                if (nx instanceof MethodInsnNode min
                        && min.getOpcode() == Opcodes.INVOKEINTERFACE
                        && min.name.equals("iterator")) {
                    getItemReg = fin;
                    callIter = min;
                    break;
                }
            }
        }
        if (getItemReg == null || callIter == null) {
            throw new IllegalStateException("Unexpected bytecode in AutoCompatDiscovery.collectSourceItems");
        }
        if (checkOnly) {
            throw new IllegalStateException("UNPATCHED: AutoCompatDiscovery.collectSourceItems still scans full ITEM registry");
        }

        // Replace GETSTATIC ITEM + INVOKEINTERFACE iterator() with ALOAD 0 + INVOKESTATIC oalgo$itemsForNamespace
        InsnList rep = new InsnList();
        rep.add(new VarInsnNode(Opcodes.ALOAD, 0));
        rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ACD_OWNER, ACD_HELPER, ACD_HELPER_DESC, false));
        collect.instructions.insertBefore(getItemReg, rep);
        collect.instructions.remove(getItemReg);
        collect.instructions.remove(callIter);

        // Clear oalgo$nsItems = null before every RETURN in discover() so zero heap is retained after discovery
        List<AbstractInsnNode> returns = new ArrayList<>();
        for (AbstractInsnNode insn = discover.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn.getOpcode() == Opcodes.RETURN) returns.add(insn);
        }
        for (AbstractInsnNode ret : returns) {
            InsnList clr = new InsnList();
            clr.add(new InsnNode(Opcodes.ACONST_NULL));
            clr.add(new FieldInsnNode(Opcodes.PUTSTATIC, ACD_OWNER, ACD_FIELD_MAP, "Ljava/util/HashMap;"));
            discover.instructions.insertBefore(ret, clr);
        }

        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE,
                ACD_FIELD_MAP, "Ljava/util/HashMap;", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE,
                ACD_FIELD_SIZE, "I", null, null));
        cn.methods.add(buildAcdHelper());

        return writeAndVerify(cn);
    }

    // ==================== TARGET 2: InscriberProcessorAdapter ====================
    private static MethodNode buildIpaHelper() {
        // private List oalgo$uncompressCandidates(List uncompressList, ItemStackTemplate blockResult)
        // Locals:
        //   0: this (InscriberProcessorAdapter)
        //   1: List uncompressList
        //   2: ItemStackTemplate blockResult
        //   3: HashMap map
        //   4: Iterator outerIt
        //   5: RecipeHolder holder
        //   6: Recipe recipe
        //   7: List ins
        //   8: ItemStackTemplate res
        //   9: int cnt
        //  10: Ingredient resolved
        //  11: Iterator itemsIt
        //  12: Object itemHolder
        //  13: ArrayList bucket
        MethodNode m = new MethodNode(
                Opcodes.ACC_PRIVATE,
                IPA_HELPER,
                IPA_HELPER_DESC,
                null,
                null);
        InsnList il = m.instructions;

        LabelNode lLookup = new LabelNode();
        LabelNode lOuter = new LabelNode();
        LabelNode lOuterDone = new LabelNode();
        LabelNode lCntOk = new LabelNode();
        LabelNode lInner = new LabelNode();
        LabelNode lHaveBucket = new LabelNode();
        LabelNode lEmpty = new LabelNode();

        // HashMap map = this.oalgo$uncompressIndex;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, IPA_OWNER, IPA_FIELD_INDEX, "Ljava/util/HashMap;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));

        // if (map != null) goto lLookup;
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lLookup));

        // map = new HashMap(512);
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/HashMap"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new IntInsnNode(Opcodes.SIPUSH, 512));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/HashMap", "<init>", "(I)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));

        // Iterator outerIt = uncompressList.iterator();
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));

        // while (outerIt.hasNext())
        il.add(lOuter);
        il.add(new FrameNode(Opcodes.F_FULL, 5,
                new Object[]{IPA_OWNER, "java/util/List", "net/minecraft/world/item/ItemStackTemplate",
                        "java/util/HashMap", "java/util/Iterator"},
                0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lOuterDone));

        // RecipeHolder holder = (RecipeHolder) outerIt.next();
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/crafting/RecipeHolder"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));

        // Recipe recipe = holder.value();
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/crafting/RecipeHolder",
                "value", "()Lnet/minecraft/world/item/crafting/Recipe;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));

        // List ins = inputs(recipe);
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, IPA_OWNER, "inputs",
                "(Lnet/minecraft/world/item/crafting/Recipe;)Ljava/util/List;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));

        // if (ins.size() != 1) continue;
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lOuter));

        // ItemStackTemplate res = result(recipe);
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, IPA_OWNER, "result",
                "(Lnet/minecraft/world/item/crafting/Recipe;)Lnet/minecraft/world/item/ItemStackTemplate;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));

        // int cnt = res.count(); if (cnt != 4 && cnt != 9) continue;
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStackTemplate",
                "count", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 9));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new InsnNode(Opcodes.ICONST_4));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPEQ, lCntOk));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 9));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lOuter));

        // if (((Item) res.item().value()).getCraftingRemainder() != null) continue;
        il.add(lCntOk);
        il.add(new FrameNode(Opcodes.F_FULL, 10,
                new Object[]{IPA_OWNER, "java/util/List", "net/minecraft/world/item/ItemStackTemplate",
                        "java/util/HashMap", "java/util/Iterator",
                        "net/minecraft/world/item/crafting/RecipeHolder",
                        "net/minecraft/world/item/crafting/Recipe",
                        "java/util/List", "net/minecraft/world/item/ItemStackTemplate", Opcodes.INTEGER},
                0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStackTemplate",
                "item", "()Lnet/minecraft/core/Holder;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/Holder",
                "value", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/Item"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/Item",
                "getCraftingRemainder", "()Lnet/minecraft/world/item/ItemStackTemplate;", false));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lOuter));

        // Ingredient resolved = (Ingredient) this.lookup.apply(ins.getFirst());
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, IPA_OWNER, "lookup", "Ljava/util/function/UnaryOperator;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "getFirst", "()Ljava/lang/Object;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/UnaryOperator",
                "apply", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/crafting/Ingredient"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 10));

        // if (resolved == null || resolved.getCustomIngredient() != null) continue;
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lOuter));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/crafting/Ingredient",
                "getCustomIngredient", "()Lnet/neoforged/neoforge/common/crafting/ICustomIngredient;", false));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lOuter));

        // Iterator itemsIt = resolved.items().iterator();
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/crafting/Ingredient",
                "items", "()Ljava/util/stream/Stream;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/stream/Stream",
                "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 11));

        // while (itemsIt.hasNext())
        il.add(lInner);
        il.add(new FrameNode(Opcodes.F_FULL, 12,
                new Object[]{IPA_OWNER, "java/util/List", "net/minecraft/world/item/ItemStackTemplate",
                        "java/util/HashMap", "java/util/Iterator",
                        "net/minecraft/world/item/crafting/RecipeHolder",
                        "net/minecraft/world/item/crafting/Recipe",
                        "java/util/List", "net/minecraft/world/item/ItemStackTemplate", Opcodes.INTEGER,
                        "net/minecraft/world/item/crafting/Ingredient", "java/util/Iterator"},
                0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lOuter));

        // Object itemHolder = itemsIt.next();
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 12));

        // ArrayList bucket = (ArrayList) map.get(itemHolder);
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 12));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashMap",
                "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/ArrayList"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 13));

        // if (bucket == null) { bucket = new ArrayList(2); map.put(itemHolder, bucket); }
        il.add(new VarInsnNode(Opcodes.ALOAD, 13));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHaveBucket));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new InsnNode(Opcodes.ICONST_2));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 13));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 12));
        il.add(new VarInsnNode(Opcodes.ALOAD, 13));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashMap",
                "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new InsnNode(Opcodes.POP));

        // bucket.add(holder);
        il.add(lHaveBucket);
        il.add(new FrameNode(Opcodes.F_FULL, 14,
                new Object[]{IPA_OWNER, "java/util/List", "net/minecraft/world/item/ItemStackTemplate",
                        "java/util/HashMap", "java/util/Iterator",
                        "net/minecraft/world/item/crafting/RecipeHolder",
                        "net/minecraft/world/item/crafting/Recipe",
                        "java/util/List", "net/minecraft/world/item/ItemStackTemplate", Opcodes.INTEGER,
                        "net/minecraft/world/item/crafting/Ingredient", "java/util/Iterator",
                        "java/lang/Object", "java/util/ArrayList"},
                0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 13));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList",
                "add", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new JumpInsnNode(Opcodes.GOTO, lInner));

        // this.oalgo$uncompressIndex = map;
        il.add(lOuterDone);
        il.add(new FrameNode(Opcodes.F_FULL, 5,
                new Object[]{IPA_OWNER, "java/util/List", "net/minecraft/world/item/ItemStackTemplate",
                        "java/util/HashMap", "java/util/Iterator"},
                0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, IPA_OWNER, IPA_FIELD_INDEX, "Ljava/util/HashMap;"));

        // Lookup: List bucket = (List) map.get(blockResult.item());
        il.add(lLookup);
        il.add(new FrameNode(Opcodes.F_FULL, 4,
                new Object[]{IPA_OWNER, "java/util/List", "net/minecraft/world/item/ItemStackTemplate",
                        "java/util/HashMap"},
                0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStackTemplate",
                "item", "()Lnet/minecraft/core/Holder;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashMap",
                "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/List"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lEmpty));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lEmpty);
        il.add(new FrameNode(Opcodes.F_FULL, 4,
                new Object[]{IPA_OWNER, "java/util/List", "net/minecraft/world/item/ItemStackTemplate",
                        "java/util/HashMap"},
                1, new Object[]{"java/util/List"}));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Collections",
                "emptyList", "()Ljava/util/List;", false));
        il.add(new InsnNode(Opcodes.ARETURN));

        return m;
    }

    private static byte[] patchInscriberProcessorAdapter(byte[] raw, boolean checkOnly) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);

        MethodNode comp = findMethod(cn, "compressions", "(Ljava/util/Collection;)Ljava/util/List;");
        if (comp == null) {
            throw new IllegalStateException("Missing InscriberProcessorAdapter.compressions");
        }

        boolean already = hasField(cn, IPA_FIELD_INDEX)
                && findMethod(cn, IPA_HELPER, IPA_HELPER_DESC) != null
                && hasMethodCall(comp, IPA_OWNER, IPA_HELPER);
        if (already) return null;

        // Locate ALOAD 3 followed by INVOKEINTERFACE List.iterator() -> ASTORE 11
        VarInsnNode aload3 = null;
        for (AbstractInsnNode insn = comp.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof VarInsnNode vin && vin.getOpcode() == Opcodes.ALOAD && vin.var == 3) {
                AbstractInsnNode nx = vin.getNext();
                if (nx instanceof MethodInsnNode min
                        && min.getOpcode() == Opcodes.INVOKEINTERFACE
                        && min.owner.equals("java/util/List")
                        && min.name.equals("iterator")) {
                    AbstractInsnNode nx2 = min.getNext();
                    if (nx2 instanceof VarInsnNode vin2 && vin2.getOpcode() == Opcodes.ASTORE && vin2.var == 11) {
                        aload3 = vin;
                        break;
                    }
                }
            }
        }
        if (aload3 == null) {
            throw new IllegalStateException("Could not locate inner-loop ALOAD 3; List.iterator(); ASTORE 11 in compressions()");
        }
        if (checkOnly) {
            throw new IllegalStateException("UNPATCHED: InscriberProcessorAdapter.compressions still scans full uncompress list");
        }

        // Replace ALOAD 3 with: ALOAD 0; ALOAD 3; ALOAD 10; INVOKEVIRTUAL oalgo$uncompressCandidates
        InsnList call = new InsnList();
        call.add(new VarInsnNode(Opcodes.ALOAD, 0));
        call.add(new VarInsnNode(Opcodes.ALOAD, 3));
        call.add(new VarInsnNode(Opcodes.ALOAD, 10));
        call.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IPA_OWNER, IPA_HELPER, IPA_HELPER_DESC, false));
        comp.instructions.insertBefore(aload3, call);
        comp.instructions.remove(aload3);

        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_TRANSIENT,
                IPA_FIELD_INDEX, "Ljava/util/HashMap;", null, null));
        cn.methods.add(buildIpaHelper());

        return writeAndVerify(cn);
    }

    private static void rewriteJarDeterministic(Path jarPath, Map<String, byte[]> replacements) throws Exception {
        TreeMap<String, byte[]> entries = new TreeMap<>();
        HashMap<String, Boolean> storedFlags = new HashMap<>();

        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            Enumeration<? extends ZipEntry> en = zf.entries();
            while (en.hasMoreElements()) {
                ZipEntry ze = en.nextElement();
                String name = ze.getName();
                if (ze.isDirectory() || isSigEntry(name)) continue;
                byte[] payload = replacements.containsKey(name)
                        ? replacements.get(name)
                        : readAll(zf.getInputStream(ze));
                entries.put(name, payload);
                boolean isStored = ze.getMethod() == ZipEntry.STORED
                        || (name.startsWith("META-INF/jarjar/") && name.endsWith(".jar"));
                storedFlags.put(name, isStored);
            }
        }

        Path tmp = Files.createTempFile(jarPath.getParent(), ".v23_dp_o2_", ".jar");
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
            System.err.println("Usage: PatchDatapackO2 <nourished|ae2lt> <check|apply> <jarPath>");
            System.exit(2);
        }
        String target = args[0];
        boolean checkOnly = "check".equals(args[1]);
        Path jarPath = Path.of(args[2]);

        String cls = "nourished".equals(target) ? ACD_CLASS : IPA_CLASS;
        byte[] raw;
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            ZipEntry ze = zf.getEntry(cls);
            if (ze == null) {
                System.err.println("ERROR: Missing " + cls + " in " + jarPath);
                System.exit(2);
                return;
            }
            try (InputStream is = zf.getInputStream(ze)) {
                raw = readAll(is);
            }
        }

        byte[] patched;
        try {
            patched = "nourished".equals(target)
                    ? patchAutoCompatDiscovery(raw, checkOnly)
                    : patchInscriberProcessorAdapter(raw, checkOnly);
        } catch (IllegalStateException ex) {
            System.err.println("ERROR [" + target + "]: " + ex.getMessage());
            System.exit(checkOnly && ex.getMessage() != null && ex.getMessage().startsWith("UNPATCHED:") ? 1 : 2);
            return;
        }

        if (patched == null) {
            System.out.println((checkOnly ? "OK (already patched): " : "NOOP (already patched): ")
                    + jarPath.getFileName() + " [" + target + "]");
            return;
        }

        Map<String, byte[]> replacements = new HashMap<>();
        replacements.put(cls, patched);
        rewriteJarDeterministic(jarPath, replacements);
        System.out.println("PATCHED: " + jarPath.getFileName() + " (" + cls + ")");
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


def resolve_jar(path_arg: str, target: str) -> Path:
    p = Path(path_arg)
    if p.is_file():
        return p
    cand = p / TARGET_JARS[target]
    if cand.is_file():
        return cand
    raise FileNotFoundError(f"Could not find {TARGET_JARS[target]} in {p}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="v23 datapack/worldgen O(N^2) speedup patcher (Nourished AutoCompatDiscovery + AE2LT InscriberProcessorAdapter)."
    )
    ap.add_argument("--target", required=True, choices=sorted(TARGET_JARS.keys()))
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--apply", metavar="PATH", help="Mods directory or target suite JAR to patch.")
    g.add_argument("--check", metavar="PATH", help="Mods directory or target suite JAR to verify.")
    ap.add_argument("--asm-dir", help="Directory containing OW2 ASM 9.x jars.")
    args = ap.parse_args(argv)

    try:
        jar_path = resolve_jar(args.apply or args.check, args.target)
    except FileNotFoundError as exc:
        sys.stderr.write(f"ERROR: {exc}\n")
        return 2

    mode = "check" if args.check else "apply"
    asm_jars = find_asm_jars(args.asm_dir)
    cp = os.pathsep.join(str(j) for j in asm_jars)
    javac, java = find_java_tools()

    with tempfile.TemporaryDirectory(prefix="v23_dp_o2_") as td:
        src = Path(td) / "PatchDatapackO2.java"
        src.write_text(JAVA_SRC, encoding="utf-8")
        c = subprocess.run([javac, "-cp", cp, "-d", td, str(src)], capture_output=True)
        if c.returncode != 0:
            sys.stderr.write(c.stderr.decode("utf-8", "replace"))
            return 2
        r = subprocess.run(
            [java, "-cp", td + os.pathsep + cp, "PatchDatapackO2", args.target, mode, str(jar_path)],
            capture_output=True,
        )
        if r.stdout:
            sys.stdout.write(r.stdout.decode("utf-8", "replace"))
        if r.stderr:
            sys.stderr.write(r.stderr.decode("utf-8", "replace"))
        return r.returncode


if __name__ == "__main__":
    sys.exit(main())
