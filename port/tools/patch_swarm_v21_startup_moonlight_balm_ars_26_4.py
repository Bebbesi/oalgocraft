#!/usr/bin/env python3
"""Deterministic, idempotent startup optimizer for MC 26.4 / NeoForge 26.4:
Moonlight, Balm/CraftingTweaks/InventoryEssentials, and Ars Nouveau.

Sub-targets (auto-detected by JAR contents or explicit --target):
1. Supplementaries-Suite-26.4.jar (--target moonlight):
   - net/mehvahdjukaar/moonlight/core/set/BlocksColorInternal.class:
     * `scanRegistryAndDetectSets(Map, List, Registry)`: precomputes `color + "_"`
       prefixes, `"_" + color` suffixes, and `DyeColor[]` once before iterating
       `registry.entrySet()` and uses `String.indexOf('_')` + direct `Map.get/put`
       instead of allocating `~3.5M` temporary concatenated `String`s and lambda
       captures inside `modloading-sync-worker`. Preserves exact longest-first
       matching order and `ColoredSet` outputs.
   - net/mehvahdjukaar/moonlight/api/resources/pack/DynamicResourcesProvider.class:
     * `<clinit>`: replaces unbounded `Executors.newCachedThreadPool()` with a
       bounded `ThreadPoolExecutor(n, n, 15s, LinkedBlockingQueue)` where
       `n = max(2, min(8, availableProcessors()))` and `allowCoreThreadTimeOut(true)`,
       preventing unbounded OS thread storms during cold dynamic pack generation
       and leaving 0 idle threads after reload.
   - Preserves all prior Supplementaries-Suite patches (#320, #327, #349).

2. Balm-Suite-26.4.jar (--target balm):
   - net/blay09/mods/balm/neoforge/platform/internal/NeoForgeBalmPlatform.class:
     * `loadedPrimaryModIds()`: iterates `ModList.get().getModFiles()` and emits
       one primary `modId` per unique `IModFileInfo` instead of every `modId` in
       `ModList.get().getMods()`. Eliminates 60/70 duplicate CraftingTweaks grid
       provider registrations, 6/7 duplicate InventoryEssentials ignore/extension
       registrations, and ~35% redundant JAR filesystem walks across merged suites.

3. ArsNouveau-Suite-26.4.jar (--target arsnouveau):
   - com/hollingsworth/arsnouveau/api/documentation/search/Search.class:
     * Defers Lucene `MMapDirectory` + 5-analyzer index construction lazily until
       the first non-empty `Search.search(String)` query. `initSearchIndex()`
       synchronously refreshes `itemToEntryMap` (<1 ms, preserving tooltips) and
       marks the Lucene index dirty while releasing any stale `IndexReader`,
       cutting ~1.0-2.1 s of synchronous Render-thread world-join stalls and
       eliminating Lucene heap/mmap retention when the Worn Notebook search is
       unused. Preserves all prior ArsNouveau-Suite patches (#311, #342, #344, #346).

Bytecode edits use OW2 ASM 9.x with ClassReader.accept(cn, 0),
ClassWriter.COMPUTE_MAXS + explicit FrameNode frames only, strict precondition
guards (exit code 2 on mismatch), and deterministic ZIP output (1980-01-01,
sorted entries, JiJ entries preserved as ZIP_STORED).
"""

from __future__ import annotations

import argparse
import hashlib
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import zipfile

ZIP_DT = (1980, 1, 1, 0, 0, 0)

TARGET_CLASSES = {
    "moonlight": [
        "net/mehvahdjukaar/moonlight/core/set/BlocksColorInternal.class",
        "net/mehvahdjukaar/moonlight/api/resources/pack/DynamicResourcesProvider.class",
    ],
    "balm": [
        "net/blay09/mods/balm/neoforge/platform/internal/NeoForgeBalmPlatform.class",
    ],
    "arsnouveau": [
        "com/hollingsworth/arsnouveau/api/documentation/search/Search.class",
    ],
}

JAVA_PATCHER_SRC = r'''
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import java.nio.file.*;
import java.util.*;

public final class V21StartupMoonlightBalmArsPatcher {
    static final int RC_OK = 0;
    static final int RC_NEEDS_PATCH = 1;
    static final int RC_PRECOND_FAIL = 2;

    static final String BLOCKS_COLOR = "net/mehvahdjukaar/moonlight/core/set/BlocksColorInternal";
    static final String COLOR_BUILDER = "net/mehvahdjukaar/moonlight/core/set/BlocksColorInternal$ColorSetBuilder";
    static final String COLORED_SET = "net/mehvahdjukaar/moonlight/core/set/BlocksColorInternal$ColoredSet";
    static final String DYN_PROVIDER = "net/mehvahdjukaar/moonlight/api/resources/pack/DynamicResourcesProvider";
    static final String BALM_PLATFORM = "net/blay09/mods/balm/neoforge/platform/internal/NeoForgeBalmPlatform";
    static final String ARS_SEARCH = "com/hollingsworth/arsnouveau/api/documentation/search/Search";

    public static void main(String[] args) throws Exception {
        if (args.length != 4) {
            System.err.println("usage: V21StartupMoonlightBalmArsPatcher <moonlight_color|moonlight_exec|balm|ars_search> <check|patch> <inClass> <outClass>");
            System.exit(RC_PRECOND_FAIL);
        }
        String mode = args[0];
        boolean checkOnly = "check".equals(args[1]);
        Path inPath = Path.of(args[2]);
        Path outPath = Path.of(args[3]);
        if (!Files.isRegularFile(inPath)) {
            System.err.println("PRECOND_FAIL: missing class file " + inPath);
            System.exit(RC_PRECOND_FAIL);
        }
        byte[] raw = Files.readAllBytes(inPath);
        int rc;
        switch (mode) {
            case "moonlight_color":
                rc = handleMoonlightColor(raw, checkOnly, outPath);
                break;
            case "moonlight_exec":
                rc = handleMoonlightExec(raw, checkOnly, outPath);
                break;
            case "balm":
                rc = handleBalmPlatform(raw, checkOnly, outPath);
                break;
            case "ars_search":
                rc = handleArsSearch(raw, checkOnly, outPath);
                break;
            default:
                System.err.println("PRECOND_FAIL: unknown mode " + mode);
                rc = RC_PRECOND_FAIL;
                break;
        }
        System.exit(rc);
    }

    // =========================================================================
    // 1A. Moonlight BlocksColorInternal.scanRegistryAndDetectSets
    // =========================================================================
    static int handleMoonlightColor(byte[] raw, boolean checkOnly, Path outPath) throws Exception {
        ClassNode cn = readClass(raw);
        if (!BLOCKS_COLOR.equals(cn.name)) {
            System.err.println("PRECOND_FAIL: unexpected class " + cn.name);
            return RC_PRECOND_FAIL;
        }
        String desc = "(Ljava/util/Map;Ljava/util/List;Lnet/minecraft/core/Registry;)Ljava/util/Map;";
        MethodNode mn = findMethod(cn, "scanRegistryAndDetectSets", desc);
        if (mn == null) {
            System.err.println("PRECOND_FAIL: missing scanRegistryAndDetectSets");
            return RC_PRECOND_FAIL;
        }
        // Check if already patched: look for ANEWARRAY DyeColor + indexOf(I)I inside scanRegistryAndDetectSets
        boolean hasDyeArray = false;
        boolean hasIndexOf = false;
        boolean hasMakeConcat = false;
        MethodInsnNode reverseCall = null;
        for (AbstractInsnNode insn : mn.instructions) {
            if (insn instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.ANEWARRAY
                    && "net/minecraft/world/item/DyeColor".equals(ti.desc)) {
                hasDyeArray = true;
            }
            if (insn instanceof MethodInsnNode mi) {
                if ("java/lang/String".equals(mi.owner) && "indexOf".equals(mi.name) && "(I)I".equals(mi.desc)) {
                    hasIndexOf = true;
                }
                if ("java/util/Collections".equals(mi.owner) && "reverse".equals(mi.name)
                        && "(Ljava/util/List;)V".equals(mi.desc) && reverseCall == null) {
                    reverseCall = mi;
                }
            }
            if (insn instanceof InvokeDynamicInsnNode indy && "makeConcatWithConstants".equals(indy.name)) {
                hasMakeConcat = true;
            }
        }
        if (reverseCall == null) {
            System.err.println("PRECOND_FAIL: Collections.reverse anchor not found in scanRegistryAndDetectSets");
            return RC_PRECOND_FAIL;
        }
        if (hasDyeArray && hasIndexOf && !hasMakeConcat) {
            return RC_OK;
        }
        if (!hasMakeConcat) {
            System.err.println("PRECOND_FAIL: unexpected scanRegistryAndDetectSets bytecode (neither original nor patched)");
            return RC_PRECOND_FAIL;
        }
        if (checkOnly) {
            return RC_NEEDS_PATCH;
        }

        // Preserve prefix instructions up through Collections.reverse(colorNames)
        InsnList out = new InsnList();
        for (AbstractInsnNode cur = mn.instructions.getFirst(); cur != null; ) {
            AbstractInsnNode next = cur.getNext();
            mn.instructions.remove(cur);
            if (!(cur instanceof LineNumberNode)) {
                out.add(cur);
            }
            if (cur == reverseCall) {
                break;
            }
            cur = next;
        }
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        // Precompute String[] prefixes, String[] suffixes, DyeColor[] dyes, boolean[128] prefFirst, boolean[128] suffLast
        // Locals 0..4: [this, Map colorMap, List colorNames, Registry registry, HashMap builders]
        out.add(new VarInsnNode(Opcodes.ALOAD, 2));
        out.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        out.add(new VarInsnNode(Opcodes.ISTORE, 5)); // int n

        out.add(new VarInsnNode(Opcodes.ILOAD, 5));
        out.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/String"));
        out.add(new VarInsnNode(Opcodes.ASTORE, 6)); // String[] prefixes

        out.add(new VarInsnNode(Opcodes.ILOAD, 5));
        out.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/String"));
        out.add(new VarInsnNode(Opcodes.ASTORE, 7)); // String[] suffixes

        out.add(new VarInsnNode(Opcodes.ILOAD, 5));
        out.add(new TypeInsnNode(Opcodes.ANEWARRAY, "net/minecraft/world/item/DyeColor"));
        out.add(new VarInsnNode(Opcodes.ASTORE, 8)); // DyeColor[] dyes

        out.add(new IntInsnNode(Opcodes.SIPUSH, 128));
        out.add(new IntInsnNode(Opcodes.NEWARRAY, Opcodes.T_BOOLEAN));
        out.add(new VarInsnNode(Opcodes.ASTORE, 16)); // boolean[] prefFirst

        out.add(new IntInsnNode(Opcodes.SIPUSH, 128));
        out.add(new IntInsnNode(Opcodes.NEWARRAY, Opcodes.T_BOOLEAN));
        out.add(new VarInsnNode(Opcodes.ASTORE, 17)); // boolean[] suffLast

        out.add(new InsnNode(Opcodes.ICONST_0));
        out.add(new VarInsnNode(Opcodes.ISTORE, 9)); // int i = 0

        LabelNode lPreCond = new LabelNode();
        LabelNode lPreSkipCh = new LabelNode();
        LabelNode lPreChkLast = new LabelNode();
        LabelNode lPreDone = new LabelNode();
        out.add(lPreCond);
        out.add(new FrameNode(Opcodes.F_FULL, 18, new Object[]{
            BLOCKS_COLOR, "java/util/Map", "java/util/List", "net/minecraft/core/Registry",
            "java/util/HashMap", Opcodes.INTEGER, "[Ljava/lang/String;", "[Ljava/lang/String;",
            "[Lnet/minecraft/world/item/DyeColor;", Opcodes.INTEGER,
            Opcodes.TOP, Opcodes.TOP, Opcodes.TOP, Opcodes.TOP, Opcodes.TOP, Opcodes.TOP,
            "[Z", "[Z"
        }, 0, new Object[]{}));

        out.add(new VarInsnNode(Opcodes.ILOAD, 9));
        out.add(new VarInsnNode(Opcodes.ILOAD, 5));
        out.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lPreDone));

        out.add(new VarInsnNode(Opcodes.ALOAD, 2));
        out.add(new VarInsnNode(Opcodes.ILOAD, 9));
        out.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        out.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/String"));
        out.add(new VarInsnNode(Opcodes.ASTORE, 10)); // String c

        out.add(new VarInsnNode(Opcodes.ALOAD, 6));
        out.add(new VarInsnNode(Opcodes.ILOAD, 9));
        out.add(new VarInsnNode(Opcodes.ALOAD, 10));
        out.add(new LdcInsnNode("_"));
        out.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "concat", "(Ljava/lang/String;)Ljava/lang/String;", false));
        out.add(new InsnNode(Opcodes.AASTORE));

        out.add(new VarInsnNode(Opcodes.ALOAD, 7));
        out.add(new VarInsnNode(Opcodes.ILOAD, 9));
        out.add(new LdcInsnNode("_"));
        out.add(new VarInsnNode(Opcodes.ALOAD, 10));
        out.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "concat", "(Ljava/lang/String;)Ljava/lang/String;", false));
        out.add(new InsnNode(Opcodes.AASTORE));

        out.add(new VarInsnNode(Opcodes.ALOAD, 8));
        out.add(new VarInsnNode(Opcodes.ILOAD, 9));
        out.add(new VarInsnNode(Opcodes.ALOAD, 1));
        out.add(new VarInsnNode(Opcodes.ALOAD, 10));
        out.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        out.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/DyeColor"));
        out.add(new InsnNode(Opcodes.AASTORE));

        // Populate prefFirst / suffLast bitmaps for O(1) non-color path rejection
        out.add(new VarInsnNode(Opcodes.ALOAD, 10));
        out.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "length", "()I", false));
        out.add(new VarInsnNode(Opcodes.ISTORE, 11));
        out.add(new VarInsnNode(Opcodes.ILOAD, 11));
        out.add(new JumpInsnNode(Opcodes.IFLE, lPreSkipCh));

        out.add(new VarInsnNode(Opcodes.ALOAD, 10));
        out.add(new InsnNode(Opcodes.ICONST_0));
        out.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "charAt", "(I)C", false));
        out.add(new VarInsnNode(Opcodes.ISTORE, 12));
        out.add(new VarInsnNode(Opcodes.ILOAD, 12));
        out.add(new IntInsnNode(Opcodes.SIPUSH, 128));
        out.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lPreChkLast));
        out.add(new VarInsnNode(Opcodes.ALOAD, 16));
        out.add(new VarInsnNode(Opcodes.ILOAD, 12));
        out.add(new InsnNode(Opcodes.ICONST_1));
        out.add(new InsnNode(Opcodes.BASTORE));

        out.add(lPreChkLast);
        out.add(new FrameNode(Opcodes.F_FULL, 18, new Object[]{
            BLOCKS_COLOR, "java/util/Map", "java/util/List", "net/minecraft/core/Registry",
            "java/util/HashMap", Opcodes.INTEGER, "[Ljava/lang/String;", "[Ljava/lang/String;",
            "[Lnet/minecraft/world/item/DyeColor;", Opcodes.INTEGER,
            "java/lang/String", Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.TOP, Opcodes.TOP, Opcodes.TOP, "[Z", "[Z"
        }, 0, new Object[]{}));

        out.add(new VarInsnNode(Opcodes.ALOAD, 10));
        out.add(new VarInsnNode(Opcodes.ILOAD, 11));
        out.add(new InsnNode(Opcodes.ICONST_1));
        out.add(new InsnNode(Opcodes.ISUB));
        out.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "charAt", "(I)C", false));
        out.add(new VarInsnNode(Opcodes.ISTORE, 12));
        out.add(new VarInsnNode(Opcodes.ILOAD, 12));
        out.add(new IntInsnNode(Opcodes.SIPUSH, 128));
        out.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lPreSkipCh));
        out.add(new VarInsnNode(Opcodes.ALOAD, 17));
        out.add(new VarInsnNode(Opcodes.ILOAD, 12));
        out.add(new InsnNode(Opcodes.ICONST_1));
        out.add(new InsnNode(Opcodes.BASTORE));

        out.add(lPreSkipCh);
        out.add(new FrameNode(Opcodes.F_FULL, 18, new Object[]{
            BLOCKS_COLOR, "java/util/Map", "java/util/List", "net/minecraft/core/Registry",
            "java/util/HashMap", Opcodes.INTEGER, "[Ljava/lang/String;", "[Ljava/lang/String;",
            "[Lnet/minecraft/world/item/DyeColor;", Opcodes.INTEGER,
            Opcodes.TOP, Opcodes.TOP, Opcodes.TOP, Opcodes.TOP, Opcodes.TOP, Opcodes.TOP,
            "[Z", "[Z"
        }, 0, new Object[]{}));

        out.add(new IincInsnNode(9, 1));
        out.add(new JumpInsnNode(Opcodes.GOTO, lPreCond));

        out.add(lPreDone);
        out.add(new FrameNode(Opcodes.F_FULL, 18, new Object[]{
            BLOCKS_COLOR, "java/util/Map", "java/util/List", "net/minecraft/core/Registry",
            "java/util/HashMap", Opcodes.INTEGER, "[Ljava/lang/String;", "[Ljava/lang/String;",
            "[Lnet/minecraft/world/item/DyeColor;",
            Opcodes.TOP, Opcodes.TOP, Opcodes.TOP, Opcodes.TOP, Opcodes.TOP, Opcodes.TOP, Opcodes.TOP,
            "[Z", "[Z"
        }, 0, new Object[]{}));

        out.add(new VarInsnNode(Opcodes.ALOAD, 3));
        out.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/core/Registry", "entrySet", "()Ljava/util/Set;", true));
        out.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
        out.add(new VarInsnNode(Opcodes.ASTORE, 9)); // Iterator it

        LabelNode lOuterCond = new LabelNode();
        LabelNode lOuterDone = new LabelNode();
        LabelNode lCanPrefTrue = new LabelNode();
        LabelNode lHaveCanPref = new LabelNode();
        LabelNode lCanSuffTrue = new LabelNode();
        LabelNode lHaveCanSuff = new LabelNode();
        LabelNode lInnerCond = new LabelNode();
        LabelNode lCheckSuffix = new LabelNode();
        LabelNode lCheckMatch = new LabelNode();
        LabelNode lHaveBuilder = new LabelNode();
        LabelNode lInnerNext = new LabelNode();

        out.add(lOuterCond);
        out.add(new FrameNode(Opcodes.F_FULL, 18, new Object[]{
            BLOCKS_COLOR, "java/util/Map", "java/util/List", "net/minecraft/core/Registry",
            "java/util/HashMap", Opcodes.INTEGER, "[Ljava/lang/String;", "[Ljava/lang/String;",
            "[Lnet/minecraft/world/item/DyeColor;", "java/util/Iterator",
            Opcodes.TOP, Opcodes.TOP, Opcodes.TOP, Opcodes.TOP, Opcodes.TOP, Opcodes.TOP,
            "[Z", "[Z"
        }, 0, new Object[]{}));

        out.add(new VarInsnNode(Opcodes.ALOAD, 9));
        out.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        out.add(new JumpInsnNode(Opcodes.IFEQ, lOuterDone));

        out.add(new VarInsnNode(Opcodes.ALOAD, 9));
        out.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        out.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Map$Entry"));
        out.add(new VarInsnNode(Opcodes.ASTORE, 10)); // Map$Entry entry

        out.add(new VarInsnNode(Opcodes.ALOAD, 10));
        out.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getKey", "()Ljava/lang/Object;", true));
        out.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/resources/ResourceKey"));
        out.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/resources/ResourceKey", "identifier", "()Lnet/minecraft/resources/Identifier;", false));
        out.add(new VarInsnNode(Opcodes.ASTORE, 11)); // Identifier id

        out.add(new VarInsnNode(Opcodes.ALOAD, 11));
        out.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/resources/Identifier", "getPath", "()Ljava/lang/String;", false));
        out.add(new VarInsnNode(Opcodes.ASTORE, 12)); // String path

        out.add(new VarInsnNode(Opcodes.ALOAD, 12));
        out.add(new IntInsnNode(Opcodes.BIPUSH, '_'));
        out.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "indexOf", "(I)I", false));
        out.add(new JumpInsnNode(Opcodes.IFLT, lOuterCond));

        // Compute canPref (local 18) and canSuff (local 19); skip loop immediately if both false!
        out.add(new VarInsnNode(Opcodes.ALOAD, 12));
        out.add(new InsnNode(Opcodes.ICONST_0));
        out.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "charAt", "(I)C", false));
        out.add(new VarInsnNode(Opcodes.ISTORE, 13));
        out.add(new VarInsnNode(Opcodes.ILOAD, 13));
        out.add(new IntInsnNode(Opcodes.SIPUSH, 128));
        out.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lCanPrefTrue));
        out.add(new VarInsnNode(Opcodes.ALOAD, 16));
        out.add(new VarInsnNode(Opcodes.ILOAD, 13));
        out.add(new InsnNode(Opcodes.BALOAD));
        out.add(new VarInsnNode(Opcodes.ISTORE, 18));
        out.add(new JumpInsnNode(Opcodes.GOTO, lHaveCanPref));
        out.add(lCanPrefTrue);
        out.add(new FrameNode(Opcodes.F_FULL, 18, new Object[]{
            BLOCKS_COLOR, "java/util/Map", "java/util/List", "net/minecraft/core/Registry",
            "java/util/HashMap", Opcodes.INTEGER, "[Ljava/lang/String;", "[Ljava/lang/String;",
            "[Lnet/minecraft/world/item/DyeColor;", "java/util/Iterator", "java/util/Map$Entry",
            "net/minecraft/resources/Identifier", "java/lang/String", Opcodes.INTEGER,
            Opcodes.TOP, Opcodes.TOP, "[Z", "[Z"
        }, 0, new Object[]{}));
        out.add(new InsnNode(Opcodes.ICONST_1));
        out.add(new VarInsnNode(Opcodes.ISTORE, 18));

        out.add(lHaveCanPref);
        out.add(new FrameNode(Opcodes.F_FULL, 19, new Object[]{
            BLOCKS_COLOR, "java/util/Map", "java/util/List", "net/minecraft/core/Registry",
            "java/util/HashMap", Opcodes.INTEGER, "[Ljava/lang/String;", "[Ljava/lang/String;",
            "[Lnet/minecraft/world/item/DyeColor;", "java/util/Iterator", "java/util/Map$Entry",
            "net/minecraft/resources/Identifier", "java/lang/String", Opcodes.INTEGER,
            Opcodes.TOP, Opcodes.TOP, "[Z", "[Z", Opcodes.INTEGER
        }, 0, new Object[]{}));

        out.add(new VarInsnNode(Opcodes.ALOAD, 12));
        out.add(new VarInsnNode(Opcodes.ALOAD, 12));
        out.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "length", "()I", false));
        out.add(new InsnNode(Opcodes.ICONST_1));
        out.add(new InsnNode(Opcodes.ISUB));
        out.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "charAt", "(I)C", false));
        out.add(new VarInsnNode(Opcodes.ISTORE, 13));
        out.add(new VarInsnNode(Opcodes.ILOAD, 13));
        out.add(new IntInsnNode(Opcodes.SIPUSH, 128));
        out.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lCanSuffTrue));
        out.add(new VarInsnNode(Opcodes.ALOAD, 17));
        out.add(new VarInsnNode(Opcodes.ILOAD, 13));
        out.add(new InsnNode(Opcodes.BALOAD));
        out.add(new VarInsnNode(Opcodes.ISTORE, 19));
        out.add(new JumpInsnNode(Opcodes.GOTO, lHaveCanSuff));
        out.add(lCanSuffTrue);
        out.add(new FrameNode(Opcodes.F_FULL, 19, new Object[]{
            BLOCKS_COLOR, "java/util/Map", "java/util/List", "net/minecraft/core/Registry",
            "java/util/HashMap", Opcodes.INTEGER, "[Ljava/lang/String;", "[Ljava/lang/String;",
            "[Lnet/minecraft/world/item/DyeColor;", "java/util/Iterator", "java/util/Map$Entry",
            "net/minecraft/resources/Identifier", "java/lang/String", Opcodes.INTEGER,
            Opcodes.TOP, Opcodes.TOP, "[Z", "[Z", Opcodes.INTEGER
        }, 0, new Object[]{}));
        out.add(new InsnNode(Opcodes.ICONST_1));
        out.add(new VarInsnNode(Opcodes.ISTORE, 19));

        out.add(lHaveCanSuff);
        out.add(new FrameNode(Opcodes.F_FULL, 20, new Object[]{
            BLOCKS_COLOR, "java/util/Map", "java/util/List", "net/minecraft/core/Registry",
            "java/util/HashMap", Opcodes.INTEGER, "[Ljava/lang/String;", "[Ljava/lang/String;",
            "[Lnet/minecraft/world/item/DyeColor;", "java/util/Iterator", "java/util/Map$Entry",
            "net/minecraft/resources/Identifier", "java/lang/String", Opcodes.INTEGER,
            Opcodes.TOP, Opcodes.TOP, "[Z", "[Z", Opcodes.INTEGER, Opcodes.INTEGER
        }, 0, new Object[]{}));

        out.add(new VarInsnNode(Opcodes.ILOAD, 18));
        out.add(new VarInsnNode(Opcodes.ILOAD, 19));
        out.add(new InsnNode(Opcodes.IOR));
        out.add(new JumpInsnNode(Opcodes.IFEQ, lOuterCond));

        out.add(new InsnNode(Opcodes.ICONST_0));
        out.add(new VarInsnNode(Opcodes.ISTORE, 13)); // int j = 0

        out.add(lInnerCond);
        out.add(new FrameNode(Opcodes.F_FULL, 20, new Object[]{
            BLOCKS_COLOR, "java/util/Map", "java/util/List", "net/minecraft/core/Registry",
            "java/util/HashMap", Opcodes.INTEGER, "[Ljava/lang/String;", "[Ljava/lang/String;",
            "[Lnet/minecraft/world/item/DyeColor;", "java/util/Iterator", "java/util/Map$Entry",
            "net/minecraft/resources/Identifier", "java/lang/String", Opcodes.INTEGER,
            Opcodes.TOP, Opcodes.TOP, "[Z", "[Z", Opcodes.INTEGER, Opcodes.INTEGER
        }, 0, new Object[]{}));

        out.add(new VarInsnNode(Opcodes.ILOAD, 13));
        out.add(new VarInsnNode(Opcodes.ILOAD, 5));
        out.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lOuterCond));

        out.add(new InsnNode(Opcodes.ACONST_NULL));
        out.add(new VarInsnNode(Opcodes.ASTORE, 14)); // Identifier baseId = null

        out.add(new VarInsnNode(Opcodes.ILOAD, 18));
        out.add(new JumpInsnNode(Opcodes.IFEQ, lCheckSuffix));
        out.add(new VarInsnNode(Opcodes.ALOAD, 6));
        out.add(new VarInsnNode(Opcodes.ILOAD, 13));
        out.add(new InsnNode(Opcodes.AALOAD));
        out.add(new VarInsnNode(Opcodes.ASTORE, 15)); // String pref

        out.add(new VarInsnNode(Opcodes.ALOAD, 12));
        out.add(new VarInsnNode(Opcodes.ALOAD, 15));
        out.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "startsWith", "(Ljava/lang/String;)Z", false));
        out.add(new JumpInsnNode(Opcodes.IFEQ, lCheckSuffix));

        out.add(new VarInsnNode(Opcodes.ALOAD, 11));
        out.add(new VarInsnNode(Opcodes.ALOAD, 12));
        out.add(new VarInsnNode(Opcodes.ALOAD, 15));
        out.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "length", "()I", false));
        out.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "substring", "(I)Ljava/lang/String;", false));
        out.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/resources/Identifier", "withPath", "(Ljava/lang/String;)Lnet/minecraft/resources/Identifier;", false));
        out.add(new VarInsnNode(Opcodes.ASTORE, 14));

        out.add(lCheckSuffix);
        out.add(new FrameNode(Opcodes.F_FULL, 20, new Object[]{
            BLOCKS_COLOR, "java/util/Map", "java/util/List", "net/minecraft/core/Registry",
            "java/util/HashMap", Opcodes.INTEGER, "[Ljava/lang/String;", "[Ljava/lang/String;",
            "[Lnet/minecraft/world/item/DyeColor;", "java/util/Iterator", "java/util/Map$Entry",
            "net/minecraft/resources/Identifier", "java/lang/String", Opcodes.INTEGER,
            "net/minecraft/resources/Identifier", Opcodes.TOP, "[Z", "[Z", Opcodes.INTEGER, Opcodes.INTEGER
        }, 0, new Object[]{}));

        out.add(new VarInsnNode(Opcodes.ILOAD, 19));
        out.add(new JumpInsnNode(Opcodes.IFEQ, lCheckMatch));
        out.add(new VarInsnNode(Opcodes.ALOAD, 7));
        out.add(new VarInsnNode(Opcodes.ILOAD, 13));
        out.add(new InsnNode(Opcodes.AALOAD));
        out.add(new VarInsnNode(Opcodes.ASTORE, 15)); // String suff

        out.add(new VarInsnNode(Opcodes.ALOAD, 12));
        out.add(new VarInsnNode(Opcodes.ALOAD, 15));
        out.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "endsWith", "(Ljava/lang/String;)Z", false));
        out.add(new JumpInsnNode(Opcodes.IFEQ, lCheckMatch));

        out.add(new VarInsnNode(Opcodes.ALOAD, 11));
        out.add(new VarInsnNode(Opcodes.ALOAD, 12));
        out.add(new InsnNode(Opcodes.ICONST_0));
        out.add(new VarInsnNode(Opcodes.ALOAD, 12));
        out.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "length", "()I", false));
        out.add(new VarInsnNode(Opcodes.ALOAD, 15));
        out.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "length", "()I", false));
        out.add(new InsnNode(Opcodes.ISUB));
        out.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "substring", "(II)Ljava/lang/String;", false));
        out.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/resources/Identifier", "withPath", "(Ljava/lang/String;)Lnet/minecraft/resources/Identifier;", false));
        out.add(new VarInsnNode(Opcodes.ASTORE, 14));

        out.add(lCheckMatch);
        out.add(new FrameNode(Opcodes.F_FULL, 20, new Object[]{
            BLOCKS_COLOR, "java/util/Map", "java/util/List", "net/minecraft/core/Registry",
            "java/util/HashMap", Opcodes.INTEGER, "[Ljava/lang/String;", "[Ljava/lang/String;",
            "[Lnet/minecraft/world/item/DyeColor;", "java/util/Iterator", "java/util/Map$Entry",
            "net/minecraft/resources/Identifier", "java/lang/String", Opcodes.INTEGER,
            "net/minecraft/resources/Identifier", Opcodes.TOP, "[Z", "[Z", Opcodes.INTEGER, Opcodes.INTEGER
        }, 0, new Object[]{}));

        out.add(new VarInsnNode(Opcodes.ALOAD, 14));
        out.add(new JumpInsnNode(Opcodes.IFNULL, lInnerNext));

        out.add(new VarInsnNode(Opcodes.ALOAD, 4));
        out.add(new VarInsnNode(Opcodes.ALOAD, 14));
        out.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        out.add(new TypeInsnNode(Opcodes.CHECKCAST, COLOR_BUILDER));
        out.add(new VarInsnNode(Opcodes.ASTORE, 15));

        out.add(new VarInsnNode(Opcodes.ALOAD, 15));
        out.add(new JumpInsnNode(Opcodes.IFNONNULL, lHaveBuilder));

        out.add(new TypeInsnNode(Opcodes.NEW, COLOR_BUILDER));
        out.add(new InsnNode(Opcodes.DUP));
        out.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, COLOR_BUILDER, "<init>", "()V", false));
        out.add(new VarInsnNode(Opcodes.ASTORE, 15));

        out.add(new VarInsnNode(Opcodes.ALOAD, 4));
        out.add(new VarInsnNode(Opcodes.ALOAD, 14));
        out.add(new VarInsnNode(Opcodes.ALOAD, 15));
        out.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        out.add(new InsnNode(Opcodes.POP));

        out.add(lHaveBuilder);
        out.add(new FrameNode(Opcodes.F_FULL, 20, new Object[]{
            BLOCKS_COLOR, "java/util/Map", "java/util/List", "net/minecraft/core/Registry",
            "java/util/HashMap", Opcodes.INTEGER, "[Ljava/lang/String;", "[Ljava/lang/String;",
            "[Lnet/minecraft/world/item/DyeColor;", "java/util/Iterator", "java/util/Map$Entry",
            "net/minecraft/resources/Identifier", "java/lang/String", Opcodes.INTEGER,
            "net/minecraft/resources/Identifier", COLOR_BUILDER, "[Z", "[Z", Opcodes.INTEGER, Opcodes.INTEGER
        }, 0, new Object[]{}));

        out.add(new VarInsnNode(Opcodes.ALOAD, 15));
        out.add(new VarInsnNode(Opcodes.ALOAD, 8));
        out.add(new VarInsnNode(Opcodes.ILOAD, 13));
        out.add(new InsnNode(Opcodes.AALOAD));
        out.add(new VarInsnNode(Opcodes.ALOAD, 10));
        out.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getValue", "()Ljava/lang/Object;", true));
        out.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, COLOR_BUILDER, "setColor", "(Lnet/minecraft/world/item/DyeColor;Ljava/lang/Object;)V", false));
        out.add(new JumpInsnNode(Opcodes.GOTO, lOuterCond));

        out.add(lInnerNext);
        out.add(new FrameNode(Opcodes.F_FULL, 20, new Object[]{
            BLOCKS_COLOR, "java/util/Map", "java/util/List", "net/minecraft/core/Registry",
            "java/util/HashMap", Opcodes.INTEGER, "[Ljava/lang/String;", "[Ljava/lang/String;",
            "[Lnet/minecraft/world/item/DyeColor;", "java/util/Iterator", "java/util/Map$Entry",
            "net/minecraft/resources/Identifier", "java/lang/String", Opcodes.INTEGER,
            Opcodes.TOP, Opcodes.TOP, "[Z", "[Z", Opcodes.INTEGER, Opcodes.INTEGER
        }, 0, new Object[]{}));

        out.add(new IincInsnNode(13, 1));
        out.add(new JumpInsnNode(Opcodes.GOTO, lInnerCond));

        out.add(lOuterDone);
        out.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{
            BLOCKS_COLOR, "java/util/Map", "java/util/List", "net/minecraft/core/Registry",
            "java/util/HashMap"
        }, 0, new Object[]{}));

        out.add(new TypeInsnNode(Opcodes.NEW, "java/util/HashMap"));
        out.add(new InsnNode(Opcodes.DUP));
        out.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/HashMap", "<init>", "()V", false));
        out.add(new VarInsnNode(Opcodes.ASTORE, 5)); // HashMap result

        out.add(new VarInsnNode(Opcodes.ALOAD, 4));
        out.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "entrySet", "()Ljava/util/Set;", true));
        out.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
        out.add(new VarInsnNode(Opcodes.ASTORE, 6));

        LabelNode lFinCond = new LabelNode();
        LabelNode lFinDone = new LabelNode();

        out.add(lFinCond);
        out.add(new FrameNode(Opcodes.F_FULL, 7, new Object[]{
            BLOCKS_COLOR, "java/util/Map", "java/util/List", "net/minecraft/core/Registry",
            "java/util/HashMap", "java/util/HashMap", "java/util/Iterator"
        }, 0, new Object[]{}));

        out.add(new VarInsnNode(Opcodes.ALOAD, 6));
        out.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        out.add(new JumpInsnNode(Opcodes.IFEQ, lFinDone));

        out.add(new VarInsnNode(Opcodes.ALOAD, 6));
        out.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        out.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Map$Entry"));
        out.add(new VarInsnNode(Opcodes.ASTORE, 7));

        out.add(new VarInsnNode(Opcodes.ALOAD, 7));
        out.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getValue", "()Ljava/lang/Object;", true));
        out.add(new TypeInsnNode(Opcodes.CHECKCAST, COLOR_BUILDER));
        out.add(new VarInsnNode(Opcodes.ASTORE, 8));

        out.add(new VarInsnNode(Opcodes.ALOAD, 7));
        out.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getKey", "()Ljava/lang/Object;", true));
        out.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/resources/Identifier"));
        out.add(new VarInsnNode(Opcodes.ASTORE, 9));

        out.add(new VarInsnNode(Opcodes.ALOAD, 0));
        out.add(new VarInsnNode(Opcodes.ALOAD, 9));
        out.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCKS_COLOR, "isHardcodedBlacklisted", "(Lnet/minecraft/resources/Identifier;)Z", false));
        out.add(new JumpInsnNode(Opcodes.IFNE, lFinCond));

        out.add(new VarInsnNode(Opcodes.ALOAD, 8));
        out.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, COLOR_BUILDER, "hasAllVanilla", "()Z", false));
        out.add(new JumpInsnNode(Opcodes.IFEQ, lFinCond));

        out.add(new VarInsnNode(Opcodes.ALOAD, 0));
        out.add(new VarInsnNode(Opcodes.ALOAD, 9));
        out.add(new VarInsnNode(Opcodes.ALOAD, 3));
        out.add(new VarInsnNode(Opcodes.ALOAD, 8));
        out.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCKS_COLOR, "addExtraEntries",
            "(Lnet/minecraft/resources/Identifier;Lnet/minecraft/core/Registry;L" + COLOR_BUILDER + ";)V", false));

        out.add(new VarInsnNode(Opcodes.ALOAD, 5));
        out.add(new VarInsnNode(Opcodes.ALOAD, 9));
        out.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/resources/Identifier", "toString", "()Ljava/lang/String;", false));
        out.add(new VarInsnNode(Opcodes.ALOAD, 8));
        out.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, COLOR_BUILDER, "build", "()L" + COLORED_SET + ";", false));
        out.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        out.add(new InsnNode(Opcodes.POP));
        out.add(new JumpInsnNode(Opcodes.GOTO, lFinCond));

        out.add(lFinDone);
        out.add(new FrameNode(Opcodes.F_FULL, 6, new Object[]{
            BLOCKS_COLOR, "java/util/Map", "java/util/List", "net/minecraft/core/Registry",
            "java/util/HashMap", "java/util/HashMap"
        }, 0, new Object[]{}));

        out.add(new VarInsnNode(Opcodes.ALOAD, 5));
        out.add(new InsnNode(Opcodes.ARETURN));

        mn.instructions.add(out);
        writeClass(cn, outPath);
        return RC_OK;
    }

    // =========================================================================
    // 1B. Moonlight DynamicResourcesProvider.<clinit> bounded ThreadPoolExecutor
    // =========================================================================
    static int handleMoonlightExec(byte[] raw, boolean checkOnly, Path outPath) throws Exception {
        ClassNode cn = readClass(raw);
        if (!DYN_PROVIDER.equals(cn.name)) {
            System.err.println("PRECOND_FAIL: unexpected class " + cn.name);
            return RC_PRECOND_FAIL;
        }
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        if (clinit == null) {
            System.err.println("PRECOND_FAIL: missing DynamicResourcesProvider.<clinit>");
            return RC_PRECOND_FAIL;
        }
        boolean hasHelper = findMethod(cn, "oalgo$createBoundedExecutor", "()Ljava/util/concurrent/ExecutorService;") != null;
        MethodInsnNode cachedCall = null;
        boolean callsHelper = false;
        for (AbstractInsnNode insn : clinit.instructions) {
            if (insn instanceof MethodInsnNode mi) {
                if ("java/util/concurrent/Executors".equals(mi.owner)
                        && "newCachedThreadPool".equals(mi.name)
                        && "()Ljava/util/concurrent/ExecutorService;".equals(mi.desc)) {
                    cachedCall = mi;
                }
                if (DYN_PROVIDER.equals(mi.owner)
                        && "oalgo$createBoundedExecutor".equals(mi.name)
                        && "()Ljava/util/concurrent/ExecutorService;".equals(mi.desc)) {
                    callsHelper = true;
                }
            }
        }
        if (hasHelper && callsHelper && cachedCall == null) {
            return RC_OK;
        }
        if (cachedCall == null || hasHelper || callsHelper) {
            System.err.println("PRECOND_FAIL: unexpected DynamicResourcesProvider.<clinit> state");
            return RC_PRECOND_FAIL;
        }
        if (checkOnly) {
            return RC_NEEDS_PATCH;
        }

        cachedCall.owner = DYN_PROVIDER;
        cachedCall.name = "oalgo$createBoundedExecutor";
        cachedCall.desc = "()Ljava/util/concurrent/ExecutorService;";
        cachedCall.itf = false;

        MethodNode helper = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$createBoundedExecutor",
            "()Ljava/util/concurrent/ExecutorService;",
            null,
            null
        );
        InsnList hi = helper.instructions;
        hi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Runtime", "getRuntime", "()Ljava/lang/Runtime;", false));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Runtime", "availableProcessors", "()I", false));
        hi.add(new IntInsnNode(Opcodes.BIPUSH, 8));
        hi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
        hi.add(new InsnNode(Opcodes.ICONST_2));
        hi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
        hi.add(new VarInsnNode(Opcodes.ISTORE, 0));

        hi.add(new TypeInsnNode(Opcodes.NEW, "java/util/concurrent/ThreadPoolExecutor"));
        hi.add(new InsnNode(Opcodes.DUP));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 0));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 0));
        hi.add(new LdcInsnNode(Long.valueOf(15L)));
        hi.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/util/concurrent/TimeUnit", "SECONDS", "Ljava/util/concurrent/TimeUnit;"));
        hi.add(new TypeInsnNode(Opcodes.NEW, "java/util/concurrent/LinkedBlockingQueue"));
        hi.add(new InsnNode(Opcodes.DUP));
        hi.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/concurrent/LinkedBlockingQueue", "<init>", "()V", false));
        hi.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/concurrent/ThreadPoolExecutor", "<init>",
            "(IIJLjava/util/concurrent/TimeUnit;Ljava/util/concurrent/BlockingQueue;)V", false));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 1));

        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new InsnNode(Opcodes.ICONST_1));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/ThreadPoolExecutor", "allowCoreThreadTimeOut", "(Z)V", false));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new InsnNode(Opcodes.ARETURN));

        cn.methods.add(helper);
        writeClass(cn, outPath);
        return RC_OK;
    }

    // =========================================================================
    // 2. Balm NeoForgeBalmPlatform.loadedPrimaryModIds() deduplicate per IModFileInfo
    // =========================================================================
    static int handleBalmPlatform(byte[] raw, boolean checkOnly, Path outPath) throws Exception {
        ClassNode cn = readClass(raw);
        if (!BALM_PLATFORM.equals(cn.name)) {
            System.err.println("PRECOND_FAIL: unexpected class " + cn.name);
            return RC_PRECOND_FAIL;
        }
        MethodNode mn = findMethod(cn, "loadedPrimaryModIds", "()Ljava/util/List;");
        if (mn == null) {
            System.err.println("PRECOND_FAIL: missing loadedPrimaryModIds");
            return RC_PRECOND_FAIL;
        }
        boolean callsGetMods = false;
        boolean callsGetModFiles = false;
        for (AbstractInsnNode insn : mn.instructions) {
            if (insn instanceof MethodInsnNode mi && "net/neoforged/fml/ModList".equals(mi.owner)) {
                if ("getMods".equals(mi.name) && "()Ljava/util/List;".equals(mi.desc)) {
                    callsGetMods = true;
                }
                if ("getModFiles".equals(mi.name) && "()Ljava/util/List;".equals(mi.desc)) {
                    callsGetModFiles = true;
                }
            }
        }
        if (callsGetModFiles && !callsGetMods) {
            return RC_OK;
        }
        if (!callsGetMods || callsGetModFiles) {
            System.err.println("PRECOND_FAIL: unexpected loadedPrimaryModIds bytecode");
            return RC_PRECOND_FAIL;
        }
        if (checkOnly) {
            return RC_NEEDS_PATCH;
        }

        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        InsnList out = mn.instructions;
        out.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/neoforged/fml/ModList", "get", "()Lnet/neoforged/fml/ModList;", false));
        out.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/neoforged/fml/ModList", "getModFiles", "()Ljava/util/List;", false));
        out.add(new VarInsnNode(Opcodes.ASTORE, 1)); // List files

        out.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        out.add(new InsnNode(Opcodes.DUP));
        out.add(new VarInsnNode(Opcodes.ALOAD, 1));
        out.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        out.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
        out.add(new VarInsnNode(Opcodes.ASTORE, 2)); // ArrayList out

        out.add(new VarInsnNode(Opcodes.ALOAD, 1));
        out.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true));
        out.add(new VarInsnNode(Opcodes.ASTORE, 3)); // Iterator it

        LabelNode lLoop = new LabelNode();
        LabelNode lDone = new LabelNode();

        out.add(lLoop);
        out.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{
            BALM_PLATFORM, "java/util/List", "java/util/ArrayList", "java/util/Iterator"
        }, 0, new Object[]{}));

        out.add(new VarInsnNode(Opcodes.ALOAD, 3));
        out.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        out.add(new JumpInsnNode(Opcodes.IFEQ, lDone));

        out.add(new VarInsnNode(Opcodes.ALOAD, 3));
        out.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        out.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/neoforged/neoforgespi/language/IModFileInfo"));
        out.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/neoforged/neoforgespi/language/IModFileInfo", "getMods", "()Ljava/util/List;", true));
        out.add(new VarInsnNode(Opcodes.ASTORE, 4));

        out.add(new VarInsnNode(Opcodes.ALOAD, 4));
        out.add(new JumpInsnNode(Opcodes.IFNULL, lLoop));

        out.add(new VarInsnNode(Opcodes.ALOAD, 4));
        out.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        out.add(new JumpInsnNode(Opcodes.IFNE, lLoop));

        out.add(new VarInsnNode(Opcodes.ALOAD, 4));
        out.add(new InsnNode(Opcodes.ICONST_0));
        out.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        out.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/neoforged/neoforgespi/language/IModInfo"));
        out.add(new VarInsnNode(Opcodes.ASTORE, 5));

        out.add(new VarInsnNode(Opcodes.ALOAD, 5));
        out.add(new JumpInsnNode(Opcodes.IFNULL, lLoop));

        out.add(new VarInsnNode(Opcodes.ALOAD, 2));
        out.add(new VarInsnNode(Opcodes.ALOAD, 5));
        out.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/neoforged/neoforgespi/language/IModInfo", "getModId", "()Ljava/lang/String;", true));
        out.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        out.add(new InsnNode(Opcodes.POP));
        out.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        out.add(lDone);
        out.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{
            BALM_PLATFORM, "java/util/List", "java/util/ArrayList", "java/util/Iterator"
        }, 0, new Object[]{}));

        out.add(new VarInsnNode(Opcodes.ALOAD, 2));
        out.add(new InsnNode(Opcodes.ARETURN));

        writeClass(cn, outPath);
        return RC_OK;
    }

    // =========================================================================
    // 3. Ars Nouveau Search: lazy Lucene MMapDirectory indexing on first search()
    // =========================================================================
    static int handleArsSearch(byte[] raw, boolean checkOnly, Path outPath) throws Exception {
        ClassNode cn = readClass(raw);
        if (!ARS_SEARCH.equals(cn.name)) {
            System.err.println("PRECOND_FAIL: unexpected class " + cn.name);
            return RC_PRECOND_FAIL;
        }
        MethodNode initFn = findMethod(cn, "initSearchIndex", "()V");
        MethodNode searchFn = findMethod(cn, "search", "(Ljava/lang/String;)Ljava/util/List;");
        if (initFn == null || searchFn == null) {
            System.err.println("PRECOND_FAIL: missing Search.initSearchIndex or Search.search");
            return RC_PRECOND_FAIL;
        }
        boolean hasDirtyField = hasField(cn, "oalgo$indexDirty", "Z");
        MethodNode buildFn = findMethod(cn, "oalgo$buildLuceneIndex", "()V");
        boolean searchCallsBuild = false;
        for (AbstractInsnNode insn : searchFn.instructions) {
            if (insn instanceof MethodInsnNode mi && ARS_SEARCH.equals(mi.owner)
                    && "oalgo$buildLuceneIndex".equals(mi.name) && "()V".equals(mi.desc)) {
                searchCallsBuild = true;
            }
        }
        if (hasDirtyField && buildFn != null && searchCallsBuild) {
            return RC_OK;
        }
        if (hasDirtyField || buildFn != null || searchCallsBuild) {
            System.err.println("PRECOND_FAIL: partially patched Search class");
            return RC_PRECOND_FAIL;
        }

        // Verify original initSearchIndex has putstatic searcher and MMapDirectory
        FieldInsnNode putSearcher = null;
        boolean hasMMap = false;
        for (AbstractInsnNode insn : initFn.instructions) {
            if (insn instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW
                    && "org/apache/lucene/ars_nouveau/store/MMapDirectory".equals(ti.desc)) {
                hasMMap = true;
            }
            if (insn instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTSTATIC
                    && ARS_SEARCH.equals(fi.owner) && "searcher".equals(fi.name)) {
                putSearcher = fi;
            }
        }
        if (!hasMMap || putSearcher == null) {
            System.err.println("PRECOND_FAIL: expected Lucene MMapDirectory/putstatic searcher in initSearchIndex");
            return RC_PRECOND_FAIL;
        }

        // Verify search(String) has `aload_0; invokevirtual String.trim()` anchor
        VarInsnNode trimAnchor = null;
        for (AbstractInsnNode insn : searchFn.instructions) {
            if (insn instanceof MethodInsnNode mi && "java/lang/String".equals(mi.owner)
                    && "trim".equals(mi.name) && "()Ljava/lang/String;".equals(mi.desc)) {
                AbstractInsnNode prev = prevReal(mi);
                if (prev instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 0) {
                    trimAnchor = vi;
                    break;
                }
            }
        }
        if (trimAnchor == null) {
            System.err.println("PRECOND_FAIL: Search.search(String) trim anchor not found");
            return RC_PRECOND_FAIL;
        }
        if (checkOnly) {
            return RC_NEEDS_PATCH;
        }

        // 1. Add volatile static boolean oalgo$indexDirty
        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE,
            "oalgo$indexDirty",
            "Z",
            null,
            null
        ));

        // 2. Convert original initSearchIndex -> private static synchronized oalgo$buildLuceneIndex
        initFn.name = "oalgo$buildLuceneIndex";
        initFn.access = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNCHRONIZED;

        // Clear dirty flag immediately after `putstatic Search.searcher`
        InsnList clearDirty = new InsnList();
        clearDirty.add(new InsnNode(Opcodes.ICONST_0));
        clearDirty.add(new FieldInsnNode(Opcodes.PUTSTATIC, ARS_SEARCH, "oalgo$indexDirty", "Z"));
        initFn.instructions.insert(putSearcher, clearDirty);

        // Prepend double-check guard before original instructions (and before try-catch start labels)
        LabelNode lProceed = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new FieldInsnNode(Opcodes.GETSTATIC, ARS_SEARCH, "oalgo$indexDirty", "Z"));
        guard.add(new JumpInsnNode(Opcodes.IFNE, lProceed));
        guard.add(new FieldInsnNode(Opcodes.GETSTATIC, ARS_SEARCH, "searcher", "Lorg/apache/lucene/ars_nouveau/search/IndexSearcher;"));
        guard.add(new JumpInsnNode(Opcodes.IFNULL, lProceed));
        guard.add(new InsnNode(Opcodes.RETURN));
        guard.add(lProceed);
        guard.add(new FrameNode(Opcodes.F_FULL, 0, new Object[]{}, 0, new Object[]{}));
        initFn.instructions.insert(guard);

        // 3. Add fast public static synchronized initSearchIndex()
        MethodNode fastInit = new MethodNode(
            Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_SYNCHRONIZED,
            "initSearchIndex",
            "()V",
            null,
            null
        );
        InsnList fi = fastInit.instructions;
        LabelNode lSkipMap = new LabelNode();
        LabelNode lMapLoop = new LabelNode();
        LabelNode lCloseTryStart = new LabelNode();
        LabelNode lCloseTryEnd = new LabelNode();
        LabelNode lCloseCatch = new LabelNode();
        LabelNode lDone = new LabelNode();

        fi.add(new FieldInsnNode(Opcodes.GETSTATIC, ARS_SEARCH, "itemToEntryMap", "Ljava/util/Map;"));
        fi.add(new VarInsnNode(Opcodes.ASTORE, 0));
        fi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        fi.add(new JumpInsnNode(Opcodes.IFNULL, lSkipMap));

        fi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        fi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "clear", "()V", true));
        fi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/hollingsworth/arsnouveau/api/registry/DocumentationRegistry", "getEntries", "()Ljava/util/Set;", false));
        fi.add(new VarInsnNode(Opcodes.ASTORE, 1));
        fi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        fi.add(new JumpInsnNode(Opcodes.IFNULL, lSkipMap));

        fi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        fi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
        fi.add(new VarInsnNode(Opcodes.ASTORE, 2));

        fi.add(lMapLoop);
        fi.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{
            "java/util/Map", "java/util/Set", "java/util/Iterator"
        }, 0, new Object[]{}));

        fi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        fi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        fi.add(new JumpInsnNode(Opcodes.IFEQ, lSkipMap));

        fi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        fi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        fi.add(new TypeInsnNode(Opcodes.CHECKCAST, "com/hollingsworth/arsnouveau/api/documentation/entry/DocEntry"));
        fi.add(new VarInsnNode(Opcodes.ASTORE, 3));

        fi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        fi.add(new JumpInsnNode(Opcodes.IFNULL, lMapLoop));

        fi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        fi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/hollingsworth/arsnouveau/api/documentation/entry/DocEntry", "renderStack", "()Lnet/minecraft/world/item/ItemStack;", false));
        fi.add(new VarInsnNode(Opcodes.ASTORE, 4));

        fi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        fi.add(new JumpInsnNode(Opcodes.IFNULL, lMapLoop));
        fi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        fi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "isEmpty", "()Z", false));
        fi.add(new JumpInsnNode(Opcodes.IFNE, lMapLoop));

        fi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        fi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        fi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "getItem", "()Lnet/minecraft/world/item/Item;", false));
        fi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        fi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        fi.add(new InsnNode(Opcodes.POP));
        fi.add(new JumpInsnNode(Opcodes.GOTO, lMapLoop));

        fi.add(lSkipMap);
        fi.add(new FrameNode(Opcodes.F_FULL, 0, new Object[]{}, 0, new Object[]{}));

        fi.add(new InsnNode(Opcodes.ICONST_1));
        fi.add(new FieldInsnNode(Opcodes.PUTSTATIC, ARS_SEARCH, "oalgo$indexDirty", "Z"));
        fi.add(new FieldInsnNode(Opcodes.GETSTATIC, ARS_SEARCH, "searcher", "Lorg/apache/lucene/ars_nouveau/search/IndexSearcher;"));
        fi.add(new VarInsnNode(Opcodes.ASTORE, 0));
        fi.add(new InsnNode(Opcodes.ACONST_NULL));
        fi.add(new FieldInsnNode(Opcodes.PUTSTATIC, ARS_SEARCH, "searcher", "Lorg/apache/lucene/ars_nouveau/search/IndexSearcher;"));

        fi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        fi.add(new JumpInsnNode(Opcodes.IFNULL, lDone));

        fi.add(lCloseTryStart);
        fi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        fi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "org/apache/lucene/ars_nouveau/search/IndexSearcher", "getIndexReader", "()Lorg/apache/lucene/ars_nouveau/index/IndexReader;", false));
        fi.add(new VarInsnNode(Opcodes.ASTORE, 1));
        fi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        fi.add(new JumpInsnNode(Opcodes.IFNULL, lCloseTryEnd));
        fi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        fi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "org/apache/lucene/ars_nouveau/index/IndexReader", "close", "()V", false));
        fi.add(lCloseTryEnd);
        fi.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{"org/apache/lucene/ars_nouveau/search/IndexSearcher"}, 0, new Object[]{}));
        fi.add(new JumpInsnNode(Opcodes.GOTO, lDone));

        fi.add(lCloseCatch);
        fi.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{"org/apache/lucene/ars_nouveau/search/IndexSearcher"}, 1, new Object[]{"java/lang/Throwable"}));
        fi.add(new InsnNode(Opcodes.POP));

        fi.add(lDone);
        fi.add(new FrameNode(Opcodes.F_FULL, 0, new Object[]{}, 0, new Object[]{}));
        fi.add(new InsnNode(Opcodes.RETURN));

        fastInit.tryCatchBlocks.add(new TryCatchBlockNode(lCloseTryStart, lCloseTryEnd, lCloseCatch, "java/lang/Throwable"));
        cn.methods.add(fastInit);

        // 4. Hook Search.search(String) right before `aload_0; invokevirtual String.trim()`
        LabelNode lNeedBuild = new LabelNode();
        LabelNode lReady = new LabelNode();
        InsnList ensure = new InsnList();
        ensure.add(new FieldInsnNode(Opcodes.GETSTATIC, ARS_SEARCH, "oalgo$indexDirty", "Z"));
        ensure.add(new JumpInsnNode(Opcodes.IFNE, lNeedBuild));
        ensure.add(new FieldInsnNode(Opcodes.GETSTATIC, ARS_SEARCH, "searcher", "Lorg/apache/lucene/ars_nouveau/search/IndexSearcher;"));
        ensure.add(new JumpInsnNode(Opcodes.IFNONNULL, lReady));

        ensure.add(lNeedBuild);
        ensure.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{"java/lang/String"}, 0, new Object[]{}));
        ensure.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ARS_SEARCH, "oalgo$buildLuceneIndex", "()V", false));
        ensure.add(new FieldInsnNode(Opcodes.GETSTATIC, ARS_SEARCH, "searcher", "Lorg/apache/lucene/ars_nouveau/search/IndexSearcher;"));
        ensure.add(new JumpInsnNode(Opcodes.IFNONNULL, lReady));
        ensure.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        ensure.add(new InsnNode(Opcodes.DUP));
        ensure.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
        ensure.add(new InsnNode(Opcodes.ARETURN));

        ensure.add(lReady);
        ensure.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{"java/lang/String"}, 0, new Object[]{}));
        searchFn.instructions.insertBefore(trimAnchor, ensure);

        writeClass(cn, outPath);
        return RC_OK;
    }

    static ClassNode readClass(byte[] raw) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        return cn;
    }

    static void writeClass(ClassNode cn, Path outPath) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Files.write(outPath, cw.toByteArray());
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) {
                return m;
            }
        }
        return null;
    }

    static boolean hasField(ClassNode cn, String name, String desc) {
        for (FieldNode f : cn.fields) {
            if (name.equals(f.name) && desc.equals(f.desc)) {
                return true;
            }
        }
        return false;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode insn) {
        AbstractInsnNode cur = insn.getPrevious();
        while (cur != null && (cur instanceof LabelNode || cur instanceof LineNumberNode || cur instanceof FrameNode)) {
            cur = cur.getPrevious();
        }
        return cur;
    }
}
'''


def find_jdk_bin(explicit: str | None) -> pathlib.Path:
    candidates: list[pathlib.Path] = []
    if explicit:
        candidates.append(pathlib.Path(explicit))
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        candidates.append(pathlib.Path(java_home) / "bin")
    candidates.append(pathlib.Path(r"C:\oalgocraft\_build\jdk25\bin"))
    for c in candidates:
        if (c / "javac.exe").is_file() and (c / "java.exe").is_file():
            return c
        if (c / "javac").is_file() and (c / "java").is_file():
            return c
    javac = shutil.which("javac")
    if javac:
        return pathlib.Path(javac).parent
    raise FileNotFoundError("Could not locate JDK bin directory (set --java-bin or JAVA_HOME)")


def find_asm_cp(explicit: str | None) -> str:
    if explicit:
        return explicit
    env_cp = os.environ.get("ASM_CP")
    if env_cp:
        return env_cp
    lib_dir = pathlib.Path(r"C:\oalgocraft\_build\gradle-9.4.1\lib")
    if lib_dir.is_dir():
        jars = sorted(
            str(p)
            for p in lib_dir.glob("asm*.jar")
            if p.name.startswith(("asm-", "asm-tree-", "asm-commons-", "asm-util-"))
        )
        if any("asm-9" in j for j in jars) and any("asm-tree-" in j for j in jars):
            return os.pathsep.join(jars)
    raise FileNotFoundError("Could not locate OW2 ASM 9.x jars (set --asm-cp or ASM_CP)")


def compile_java_patcher(jdk_bin: pathlib.Path, asm_cp: str, workdir: pathlib.Path) -> pathlib.Path:
    src = workdir / "V21StartupMoonlightBalmArsPatcher.java"
    src.write_text(JAVA_PATCHER_SRC, encoding="utf-8", newline="\n")
    javac = str(jdk_bin / ("javac.exe" if os.name == "nt" else "javac"))
    proc = subprocess.run(
        [javac, "-cp", asm_cp, "-d", str(workdir), str(src)],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        sys.stderr.write(f"javac failed:\n{proc.stdout}\n{proc.stderr}\n")
        sys.exit(2)
    return workdir


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest().upper()


def detect_targets(zf: zipfile.ZipFile, requested: str) -> list[str]:
    names = set(zf.namelist())
    if requested != "auto":
        if requested not in TARGET_CLASSES:
            sys.stderr.write(f"PRECOND_FAIL: unknown target '{requested}'\n")
            sys.exit(2)
        for cls in TARGET_CLASSES[requested]:
            if cls not in names:
                sys.stderr.write(f"PRECOND_FAIL: target '{requested}' missing required class {cls}\n")
                sys.exit(2)
        return [requested]
    found = [t for t, classes in TARGET_CLASSES.items() if all(c in names for c in classes)]
    if not found:
        sys.stderr.write("PRECOND_FAIL: JAR does not match any supported target (moonlight|balm|arsnouveau)\n")
        sys.exit(2)
    return found


def run_class_op(
    jdk_bin: pathlib.Path,
    cp: str,
    mode: str,
    action: str,
    raw_bytes: bytes,
    workdir: pathlib.Path,
) -> tuple[int, bytes]:
    in_path = workdir / f"{mode}_in.class"
    out_path = workdir / f"{mode}_out.class"
    in_path.write_bytes(raw_bytes)
    if out_path.exists():
        out_path.unlink()
    java = str(jdk_bin / ("java.exe" if os.name == "nt" else "java"))
    proc = subprocess.run(
        [java, "-cp", cp, "V21StartupMoonlightBalmArsPatcher", mode, action, str(in_path), str(out_path)],
        capture_output=True,
        text=True,
    )
    if proc.stderr.strip():
        sys.stderr.write(proc.stderr)
    if proc.returncode == 0 and action == "patch" and out_path.is_file():
        return 0, out_path.read_bytes()
    return proc.returncode, raw_bytes


def is_sig_entry(name: str) -> bool:
    upper = name.upper()
    return upper.startswith("META-INF/") and upper.endswith((".SF", ".RSA", ".DSA", ".EC"))


def write_deterministic_jar(src_jar: pathlib.Path, dst_jar: pathlib.Path, replacements: dict[str, bytes]) -> None:
    tmp_path = dst_jar.with_suffix(dst_jar.suffix + ".tmp")
    with zipfile.ZipFile(src_jar, "r") as zin:
        entries: dict[str, tuple[int, bytes]] = {}
        for info in zin.infolist():
            name = info.filename
            if is_sig_entry(name):
                continue
            if name in replacements:
                comp = zipfile.ZIP_DEFLATED
                data = replacements[name]
            else:
                if name.startswith("META-INF/jarjar/") and name.endswith(".jar"):
                    comp = zipfile.ZIP_STORED
                elif info.is_dir():
                    comp = zipfile.ZIP_STORED
                else:
                    comp = info.compress_type
                data = zin.read(name)
            entries[name] = (comp, data)

    with zipfile.ZipFile(tmp_path, "w") as zout:
        for name in sorted(entries.keys()):
            comp, data = entries[name]
            zi = zipfile.ZipInfo(filename=name, date_time=ZIP_DT)
            zi.compress_type = comp
            if name.endswith("/"):
                zi.external_attr = 0o40755 << 16
            else:
                zi.external_attr = 0o100644 << 16
            zout.writestr(zi, data, compress_type=comp)

    os.replace(tmp_path, dst_jar)


def process_jar(
    jar_path: pathlib.Path,
    out_path: pathlib.Path,
    requested_target: str,
    check_only: bool,
    jdk_bin: pathlib.Path,
    cp: str,
    workdir: pathlib.Path,
) -> int:
    if not jar_path.is_file():
        sys.stderr.write(f"PRECOND_FAIL: missing JAR {jar_path}\n")
        return 2
    with zipfile.ZipFile(jar_path, "r") as zf:
        targets = detect_targets(zf, requested_target)
        ops: list[tuple[str, str]] = []
        for t in targets:
            if t == "moonlight":
                ops.append(("moonlight_color", TARGET_CLASSES["moonlight"][0]))
                ops.append(("moonlight_exec", TARGET_CLASSES["moonlight"][1]))
            elif t == "balm":
                ops.append(("balm", TARGET_CLASSES["balm"][0]))
            elif t == "arsnouveau":
                ops.append(("ars_search", TARGET_CLASSES["arsnouveau"][0]))

        replacements: dict[str, bytes] = {}
        needs_patch = False
        for mode, cls_entry in ops:
            raw = zf.read(cls_entry)
            rc_chk, _ = run_class_op(jdk_bin, cp, mode, "check", raw, workdir)
            if rc_chk == 2:
                return 2
            if rc_chk == 1:
                needs_patch = True
                if not check_only:
                    rc_p, new_bytes = run_class_op(jdk_bin, cp, mode, "patch", raw, workdir)
                    if rc_p != 0:
                        return 2
                    replacements[cls_entry] = new_bytes
            elif rc_chk != 0:
                return 2

    if check_only:
        status = "NEEDS_PATCH" if needs_patch else "PATCHED"
        print(f"[CHECK] {jar_path.name} ({','.join(targets)}): {status}")
        return 1 if needs_patch else 0

    if not needs_patch and out_path == jar_path:
        print(f"[OK] {jar_path.name} ({','.join(targets)}): already patched ({jar_path.stat().st_size:,} B, {sha256_file(jar_path)})")
        return 0

    write_deterministic_jar(jar_path, out_path, replacements)
    print(f"[PATCHED] {out_path.name} ({','.join(targets)}): {len(replacements)} classes updated ({out_path.stat().st_size:,} B, {sha256_file(out_path)})")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Patch Moonlight, Balm, and Ars Nouveau startup hotspots for MC 26.4.")
    ap.add_argument("jars", nargs="+", type=pathlib.Path, help="Target JAR path(s)")
    ap.add_argument("--target", default="auto", choices=["auto", "moonlight", "balm", "arsnouveau"])
    ap.add_argument("--check", action="store_true", help="Check status only (0=patched, 1=needs patch, 2=error)")
    ap.add_argument("--out", type=pathlib.Path, default=None, help="Output JAR path (single-JAR mode only)")
    ap.add_argument("--java-bin", default=None, help="Path to JDK bin directory")
    ap.add_argument("--asm-cp", default=None, help="Classpath containing OW2 ASM 9.x jars")
    args = ap.parse_args()

    if args.out is not None and len(args.jars) != 1:
        sys.stderr.write("PRECOND_FAIL: --out can only be used with a single input JAR\n")
        return 2

    jdk_bin = find_jdk_bin(args.java_bin)
    asm_cp = find_asm_cp(args.asm_cp)

    with tempfile.TemporaryDirectory(prefix="v21_startup_patch_") as td:
        workdir = pathlib.Path(td)
        compile_java_patcher(jdk_bin, asm_cp, workdir)
        cp = asm_cp + os.pathsep + str(workdir)

        worst_rc = 0
        for jar in args.jars:
            dst = args.out if args.out is not None else jar
            rc = process_jar(jar, dst, args.target, args.check, jdk_bin, cp, workdir)
            if rc == 2:
                return 2
            if rc == 1 and worst_rc == 0:
                worst_rc = 1
        return worst_rc


if __name__ == "__main__":
    sys.exit(main())
