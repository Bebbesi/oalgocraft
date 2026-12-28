#!/usr/bin/env python3
"""Deterministic, idempotent patcher for KubeJS/Malum/Supplementaries recipes & /reload speed (MC 26.4).

Fixes applied (preserves all prior patches and ZIP_STORED JarJar entries):
1. `Malum-Suite-26.4.jar`:
   - Fixes the 4 non-fatal (P1) KubeJS recipe schema JSON parse errors (4 boot + 4 reload):
       * data/malum/kubejs/recipe_schema/runeworking.json
       * data/malum/kubejs/recipe_schema/soul_binding.json
       * data/malum/kubejs/recipe_schema/spirit_infusion.json
       * data/malum/kubejs/recipe_schema/spirit_repair.json
     Replaces removed legacy component type `"flat_sized_ingredient"` with `"sized_ingredient"`
     (backed by `SizedIngredient.NESTED_CODEC`, matching 100% of all 239 Malum recipes in these
     4 recipe types which use `{"count": N, "ingredient": ...}`).

2. `KubeJS-Suite-26.4.jar`:
   - Emits helper class `dev/latvian/mods/kubejs/recipe/KubeJSReloadPerf26.class`:
       * `parallelLoadRawRecipeJson(ResourceManager, RecipeMap)`: parallelizes reading and
         `StrictJsonParser.parse`-ing all active recipe JSONs across `ForkJoinPool.commonPool()`
         while preserving exact `LinkedHashMap` insertion order and logging warnings on the
         calling thread (eliminating the ~2.07s sequential I/O+parse stall in `/reload`).
       * `forEachReplace(...)`: builds a lazy, conservative, zero-false-negative
         `IdentityHashMap<Item, ArrayList<KubeRecipe>>` inverted index (with `WeakReference`
         to `RecipesKubeEvent` so zero leaks after reload) for `replaceInput` / `replaceOutput`,
         turning 532 full scans x 70,723 recipes (~37.6M evaluations, ~12.98s) into O(1) bucket
         lookups (~0.1-0.3s!). Custom ingredients, >64-item tags (when not exact single-item),
         unknown component objects, and mutated recipes are conservatively tracked in
         `alwaysInputs`/`alwaysOutputs` so semantics are 100% identical to linear scanning.
   - Patches `dev/latvian/mods/kubejs/recipe/KubeJSRecipeLoader26.class` (when present):
       * Delegates `loadRawRecipeJson` to `KubeJSReloadPerf26.parallelLoadRawRecipeJson`.
   - Patches `dev/latvian/mods/kubejs/recipe/RecipesKubeEvent.class`:
       * Delegates `forEachRecipe` calls inside `replaceInput` and `replaceOutput` to
         `KubeJSReloadPerf26.forEachReplace`.

3. `Supplementaries-Suite-26.4.jar`:
   - Patches `net/mehvahdjukaar/supplementaries/common/block/dispenser/DispenserBehaviorsManager`:
       * Replaces `item.getDefaultInstance().is(ItemTags.AXES)` inside the full
         `BuiltInRegistries.ITEM` reload loop with `item.builtInRegistryHolder().is(ItemTags.AXES)`,
         eliminating tens of thousands of throwaway `ItemStack` allocations on every `/reload`.

Uses ClassReader.EXPAND_FRAMES, ClassWriter.COMPUTE_MAXS (never COMPUTE_FRAMES), explicit
Opcodes.F_NEW FrameNodes, CheckClassAdapter, and BasicVerifier.

Usage:
  python -B port/tools/patch_srvhh_13_recipes_reload_26_4.py --check <jar_or_dir>...
  python -B port/tools/patch_srvhh_13_recipes_reload_26_4.py --apply <jar_or_dir>...
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Any

from jar_tools import (
    atomic_replace,
    find_asm_paths,
    find_java_tools,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
    write_zip_entry,
)

KUBEJS_JAR = "KubeJS-Suite-26.4.jar"
MALUM_JAR = "Malum-Suite-26.4.jar"
SUPP_JAR = "Supplementaries-Suite-26.4.jar"
SUPPORTED_JARS: tuple[str, ...] = (KUBEJS_JAR, MALUM_JAR, SUPP_JAR)

MALUM_SCHEMA_FILES: tuple[str, ...] = (
    "data/malum/kubejs/recipe_schema/runeworking.json",
    "data/malum/kubejs/recipe_schema/soul_binding.json",
    "data/malum/kubejs/recipe_schema/spirit_infusion.json",
    "data/malum/kubejs/recipe_schema/spirit_repair.json",
)
OLD_MALUM_TYPE = "flat_sized_ingredient"
NEW_MALUM_TYPE = "sized_ingredient"

KUBEJS_LOADER_CLS = "dev/latvian/mods/kubejs/recipe/KubeJSRecipeLoader26.class"
KUBEJS_EVENT_CLS = "dev/latvian/mods/kubejs/recipe/RecipesKubeEvent.class"
KUBEJS_HELPER_CLS = "dev/latvian/mods/kubejs/recipe/KubeJSReloadPerf26.class"
SUPP_DISP_CLS = "net/mehvahdjukaar/supplementaries/common/block/dispenser/DispenserBehaviorsManager.class"

JAVA_SRC = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public final class SrvhhRecipesReload264Patcher {
    static final String PERF = "dev/latvian/mods/kubejs/recipe/KubeJSReloadPerf26";
    static final String LOADER = "dev/latvian/mods/kubejs/recipe/KubeJSRecipeLoader26";
    static final String EVENT = "dev/latvian/mods/kubejs/recipe/RecipesKubeEvent";
    static final String KUBE_RECIPE = "dev/latvian/mods/kubejs/recipe/KubeRecipe";
    static final String RCV = "dev/latvian/mods/kubejs/recipe/component/RecipeComponentValue";
    static final String FILTER = "dev/latvian/mods/kubejs/recipe/filter/RecipeFilter";
    static final String CONST_FILTER = "dev/latvian/mods/kubejs/recipe/filter/ConstantFilter";
    static final String ID_FILTER = "dev/latvian/mods/kubejs/recipe/filter/IDFilter";
    static final String MATCH_CTX_IMPL = "dev/latvian/mods/kubejs/recipe/filter/RecipeMatchContext$Impl";
    static final String MATCH_INFO = "dev/latvian/mods/kubejs/recipe/match/ReplacementMatchInfo";
    static final String CONSOLE_JS = "dev/latvian/mods/kubejs/script/ConsoleJS";
    static final String CONSOLE_LINE = "dev/latvian/mods/kubejs/script/ConsoleLine";
    static final String RHINO_CTX = "dev/latvian/mods/rhino/Context";

    static final String RES_MGR = "net/minecraft/server/packs/resources/ResourceManager";
    static final String RESOURCE = "net/minecraft/server/packs/resources/Resource";
    static final String RECIPE_MAP = "net/minecraft/world/item/crafting/RecipeMap";
    static final String REGISTRIES = "net/minecraft/core/registries/Registries";
    static final String RES_KEY = "net/minecraft/resources/ResourceKey";
    static final String IDENTIFIER = "net/minecraft/resources/Identifier";
    static final String FILE_TO_ID = "net/minecraft/resources/FileToIdConverter";
    static final String STRICT_JSON = "net/minecraft/util/StrictJsonParser";
    static final String JSON_ELEM = "com/google/gson/JsonElement";
    static final String ITEM = "net/minecraft/world/item/Item";
    static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";
    static final String INGREDIENT = "net/minecraft/world/item/crafting/Ingredient";
    static final String SIZED_ING = "net/neoforged/neoforge/common/crafting/SizedIngredient";
    static final String HOLDER = "net/minecraft/core/Holder";
    static final String HOLDER_REF = "net/minecraft/core/Holder$Reference";
    static final String HOLDER_SET = "net/minecraft/core/HolderSet";
    static final String TAG_KEY = "net/minecraft/tags/TagKey";

    static final String SUPP_DISP = "net/mehvahdjukaar/supplementaries/common/block/dispenser/DispenserBehaviorsManager";
    static final String DISP_EVENT_DESC = "(Lnet/mehvahdjukaar/moonlight/api/util/DispenserHelper$Event;)V";

    static final String LOAD_DESC = "(L" + RES_MGR + ";L" + RECIPE_MAP + ";)Ljava/util/Map;";
    static final String FOR_EACH_DESC = "(L" + RHINO_CTX + ";L" + FILTER + ";Ljava/util/function/Consumer;)V";
    static final String FOR_EACH_REPLACE_DESC =
            "(L" + EVENT + ";L" + RHINO_CTX + ";L" + FILTER + ";L" + MATCH_INFO + ";Ljava/util/function/Consumer;Z)V";

    static final Handle LMF_HANDLE = new Handle(
            Opcodes.H_INVOKESTATIC,
            "java/lang/invoke/LambdaMetafactory",
            "metafactory",
            "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;"
                    + "Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;Ljava/lang/invoke/MethodType;)"
                    + "Ljava/lang/invoke/CallSite;",
            false
    );

    static FrameNode fnew(Object[] locals, Object[] stack) {
        return new FrameNode(Opcodes.F_NEW, locals.length, locals, stack.length, stack);
    }

    static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        throw new IllegalStateException("Missing method " + name + desc + " in " + cn.name);
    }

    static boolean hasCall(MethodNode mn, String owner, String name, String desc) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && m.owner.equals(owner) && m.name.equals(name) && m.desc.equals(desc)) {
                return true;
            }
        }
        return false;
    }

    static byte[] writeAndVerify(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();

        ClassWriter sink = new ClassWriter(0);
        new ClassReader(out).accept(new CheckClassAdapter(sink, true), ClassReader.EXPAND_FRAMES);

        ClassNode vcn = new ClassNode();
        new ClassReader(out).accept(vcn, ClassReader.EXPAND_FRAMES);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : vcn.methods) {
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            try {
                analyzer.analyze(vcn.name, mn);
            } catch (AnalyzerException ex) {
                throw new IllegalStateException(
                        "BasicVerifier failed for " + vcn.name + "#" + mn.name + mn.desc + ": " + ex.getMessage(), ex);
            }
        }
        return out;
    }

    // =========================================================================
    // Helper class: dev/latvian/mods/kubejs/recipe/KubeJSReloadPerf26
    // =========================================================================
    static byte[] buildPerfHelperClass() throws Exception {
        ClassNode cn = new ClassNode();
        cn.version = Opcodes.V25;
        cn.access = Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER;
        cn.name = PERF;
        cn.superName = "java/lang/Object";
        cn.sourceFile = "KubeJSReloadPerf26.java";

        cn.innerClasses.add(new InnerClassNode(
                "java/lang/invoke/MethodHandles$Lookup", "java/lang/invoke/MethodHandles", "Lookup",
                Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_STATIC));
        cn.innerClasses.add(new InnerClassNode(
                "java/util/Map$Entry", "java/util/Map", "Entry",
                Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_ABSTRACT | Opcodes.ACC_INTERFACE));
        cn.innerClasses.add(new InnerClassNode(
                MATCH_CTX_IMPL, "dev/latvian/mods/kubejs/recipe/filter/RecipeMatchContext", "Impl",
                Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL));

        int PSF = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC;
        cn.fields.add(new FieldNode(PSF, "lastEvent", "Ljava/lang/ref/WeakReference;", null, null));
        cn.fields.add(new FieldNode(PSF, "lastSize", "I", null, null));
        cn.fields.add(new FieldNode(PSF, "indexFailed", "Z", null, null));
        cn.fields.add(new FieldNode(PSF, "inputIndex", "Ljava/util/IdentityHashMap;", null, null));
        cn.fields.add(new FieldNode(PSF, "outputIndex", "Ljava/util/IdentityHashMap;", null, null));
        cn.fields.add(new FieldNode(PSF, "alwaysInputs", "Ljava/util/ArrayList;", null, null));
        cn.fields.add(new FieldNode(PSF, "alwaysOutputs", "Ljava/util/ArrayList;", null, null));
        cn.fields.add(new FieldNode(PSF, "largeInputs", "Ljava/util/ArrayList;", null, null));
        cn.fields.add(new FieldNode(PSF, "largeOutputs", "Ljava/util/ArrayList;", null, null));
        cn.fields.add(new FieldNode(PSF, "dirtyRecipes", "Ljava/util/IdentityHashMap;", null, null));

        // private KubeJSReloadPerf26()
        {
            MethodNode mn = new MethodNode(Opcodes.ACC_PRIVATE, "<init>", "()V", null, null);
            mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
            mn.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(mn);
        }

        cn.methods.add(buildParseRecipeAt());
        cn.methods.add(buildParallelLoadRawRecipeJson());
        cn.methods.add(buildAddItem());
        cn.methods.add(buildClassifyValue());
        cn.methods.add(buildClassifyValues());
        cn.methods.add(buildEnsureIndex());
        cn.methods.add(buildVisitList());
        cn.methods.add(buildForEachReplace());

        return writeAndVerify(cn);
    }

    // private static void parseRecipeAt(ArrayList resources, JsonElement[] parsed, Throwable[] errs, int i)
    static MethodNode buildParseRecipeAt() {
        MethodNode mn = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                "parseRecipeAt",
                "(Ljava/util/ArrayList;[L" + JSON_ELEM + ";[Ljava/lang/Throwable;I)V",
                null, null);
        InsnList il = mn.instructions;

        LabelNode lTry = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lCloseTry = new LabelNode();
        LabelNode lCloseEnd = new LabelNode();
        LabelNode lCloseCatch = new LabelNode();
        LabelNode lRet = new LabelNode();

        mn.tryCatchBlocks.add(new TryCatchBlockNode(lTry, lTryEnd, lCatch, "java/lang/Throwable"));
        mn.tryCatchBlocks.add(new TryCatchBlockNode(lCloseTry, lCloseEnd, lCloseCatch, "java/lang/Throwable"));

        Object[] base = new Object[]{"java/util/ArrayList", "[L" + JSON_ELEM + ";", "[Ljava/lang/Throwable;", Opcodes.INTEGER};
        Object[] withReader = new Object[]{"java/util/ArrayList", "[L" + JSON_ELEM + ";", "[Ljava/lang/Throwable;", Opcodes.INTEGER, "java/io/BufferedReader"};
        Object[] withErr = new Object[]{"java/util/ArrayList", "[L" + JSON_ELEM + ";", "[Ljava/lang/Throwable;", Opcodes.INTEGER, "java/io/BufferedReader", "java/lang/Throwable"};

        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));

        il.add(lTry);
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "get", "(I)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, RESOURCE));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RESOURCE, "openAsReader", "()Ljava/io/BufferedReader;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));

        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, STRICT_JSON, "parse", "(Ljava/io/Reader;)L" + JSON_ELEM + ";", false));
        il.add(new InsnNode(Opcodes.AASTORE));

        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/io/BufferedReader", "close", "()V", false));
        il.add(lTryEnd);
        il.add(new JumpInsnNode(Opcodes.GOTO, lRet));

        il.add(lCatch);
        il.add(fnew(withReader, new Object[]{"java/lang/Throwable"}));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));

        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new InsnNode(Opcodes.AASTORE));

        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(lCloseTry);
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/io/BufferedReader", "close", "()V", false));
        il.add(lCloseEnd);
        il.add(new JumpInsnNode(Opcodes.GOTO, lRet));

        il.add(lCloseCatch);
        il.add(fnew(withErr, new Object[]{"java/lang/Throwable"}));
        il.add(new InsnNode(Opcodes.POP));

        il.add(lRet);
        il.add(fnew(base, new Object[0]));
        il.add(new InsnNode(Opcodes.RETURN));
        return mn;
    }

    // public static Map parallelLoadRawRecipeJson(ResourceManager rm, RecipeMap recipeMap)
    static MethodNode buildParallelLoadRawRecipeJson() {
        MethodNode mn = new MethodNode(
                Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
                "parallelLoadRawRecipeJson",
                LOAD_DESC,
                null, null);
        InsnList il = mn.instructions;

        LabelNode lFilterLoop = new LabelNode();
        LabelNode lFilterDone = new LabelNode();
        LabelNode lPar = new LabelNode();
        LabelNode lSeqLoop = new LabelNode();
        LabelNode lSeqDone = new LabelNode();
        LabelNode lMerge = new LabelNode();
        LabelNode lMergeLoop = new LabelNode();
        LabelNode lMergeNext = new LabelNode();
        LabelNode lMergeDone = new LabelNode();

        // 2: FileToIdConverter conv, 3: ArrayList ids, 4: ArrayList resources, 5: Iterator it
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, REGISTRIES, "RECIPE", "L" + RES_KEY + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, FILE_TO_ID, "registry", "(L" + RES_KEY + ";)L" + FILE_TO_ID + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));

        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));

        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));

        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FILE_TO_ID, "listMatchingResources", "(L" + RES_MGR + ";)Ljava/util/Map;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "entrySet", "()Ljava/util/Set;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));

        Object[] fLoc = new Object[]{RES_MGR, RECIPE_MAP, FILE_TO_ID, "java/util/ArrayList", "java/util/ArrayList", "java/util/Iterator"};
        il.add(lFilterLoop);
        il.add(fnew(fLoc, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lFilterDone));

        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Map$Entry"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));

        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getKey", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, IDENTIFIER));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FILE_TO_ID, "fileToId", "(L" + IDENTIFIER + ";)L" + IDENTIFIER + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));

        il.add(new FieldInsnNode(Opcodes.GETSTATIC, REGISTRIES, "RECIPE", "L" + RES_KEY + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, RES_KEY, "create", "(L" + RES_KEY + ";L" + IDENTIFIER + ";)L" + RES_KEY + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));

        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RECIPE_MAP, "byKey", "(L" + RES_KEY + ";)Lnet/minecraft/world/item/crafting/RecipeHolder;", false));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lFilterLoop));

        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(Opcodes.POP));

        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getValue", "()Ljava/lang/Object;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new JumpInsnNode(Opcodes.GOTO, lFilterLoop));

        // 5: int n, 6: JsonElement[] parsed, 7: Throwable[] errs
        il.add(lFilterDone);
        il.add(fnew(fLoc, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "size", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5));

        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, JSON_ELEM));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));

        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Throwable"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));

        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new IntInsnNode(Opcodes.SIPUSH, 256));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lPar));

        // Sequential fallback for tiny packs (<256 recipes)
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 8));
        Object[] seqLoc = new Object[]{RES_MGR, RECIPE_MAP, FILE_TO_ID, "java/util/ArrayList", "java/util/ArrayList",
                Opcodes.INTEGER, "[L" + JSON_ELEM + ";", "[Ljava/lang/Throwable;", Opcodes.INTEGER};
        il.add(lSeqLoop);
        il.add(fnew(seqLoc, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lSeqDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, PERF, "parseRecipeAt",
                "(Ljava/util/ArrayList;[L" + JSON_ELEM + ";[Ljava/lang/Throwable;I)V", false));
        il.add(new IincInsnNode(8, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lSeqLoop));

        il.add(lSeqDone);
        il.add(fnew(seqLoc, new Object[0]));
        il.add(new JumpInsnNode(Opcodes.GOTO, lMerge));

        // Parallel pass via IntStream.range(0, n).parallel().forEach(i -> parseRecipeAt(resources, parsed, errs, i))
        Object[] arrLoc = new Object[]{RES_MGR, RECIPE_MAP, FILE_TO_ID, "java/util/ArrayList", "java/util/ArrayList",
                Opcodes.INTEGER, "[L" + JSON_ELEM + ";", "[Ljava/lang/Throwable;"};
        il.add(lPar);
        il.add(fnew(arrLoc, new Object[0]));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/stream/IntStream", "range", "(II)Ljava/util/stream/IntStream;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/stream/IntStream", "parallel", "()Ljava/util/stream/IntStream;", true));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new InvokeDynamicInsnNode(
                "accept",
                "(Ljava/util/ArrayList;[L" + JSON_ELEM + ";[Ljava/lang/Throwable;)Ljava/util/function/IntConsumer;",
                LMF_HANDLE,
                Type.getMethodType("(I)V"),
                new Handle(Opcodes.H_INVOKESTATIC, PERF, "parseRecipeAt",
                        "(Ljava/util/ArrayList;[L" + JSON_ELEM + ";[Ljava/lang/Throwable;I)V", false),
                Type.getMethodType("(I)V")
        ));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/stream/IntStream", "forEach", "(Ljava/util/function/IntConsumer;)V", true));

        // Merge into LinkedHashMap preserving exact order, log any errors on Server thread
        il.add(lMerge);
        il.add(fnew(arrLoc, new Object[0]));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/LinkedHashMap"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new InsnNode(Opcodes.ICONST_4));
        il.add(new InsnNode(Opcodes.IMUL));
        il.add(new InsnNode(Opcodes.ICONST_3));
        il.add(new InsnNode(Opcodes.IDIV));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/LinkedHashMap", "<init>", "(I)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));

        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 9));

        Object[] mLoc = new Object[]{RES_MGR, RECIPE_MAP, FILE_TO_ID, "java/util/ArrayList", "java/util/ArrayList",
                Opcodes.INTEGER, "[L" + JSON_ELEM + ";", "[Ljava/lang/Throwable;", "java/util/LinkedHashMap", Opcodes.INTEGER};
        il.add(lMergeLoop);
        il.add(fnew(mLoc, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lMergeDone));

        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new InsnNode(Opcodes.AALOAD));
        il.add(new VarInsnNode(Opcodes.ASTORE, 10));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lMergeNext));

        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "get", "(I)Ljava/lang/Object;", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/LinkedHashMap", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new InsnNode(Opcodes.POP));

        il.add(lMergeNext);
        il.add(fnew(mLoc, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new InsnNode(Opcodes.AALOAD));
        il.add(new VarInsnNode(Opcodes.ASTORE, 10));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        LabelNode lNoErr = new LabelNode();
        il.add(new JumpInsnNode(Opcodes.IFNULL, lNoErr));

        il.add(new FieldInsnNode(Opcodes.GETSTATIC, CONSOLE_JS, "SERVER", "L" + CONSOLE_JS + ";"));
        il.add(new LdcInsnNode("Skipping unreadable recipe JSON"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CONSOLE_JS, "warn", "(Ljava/lang/String;Ljava/lang/Throwable;)L" + CONSOLE_LINE + ";", false));
        il.add(new InsnNode(Opcodes.POP));

        il.add(lNoErr);
        il.add(fnew(mLoc, new Object[0]));
        il.add(new IincInsnNode(9, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lMergeLoop));

        il.add(lMergeDone);
        il.add(fnew(mLoc, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new InsnNode(Opcodes.ARETURN));
        return mn;
    }

    // private static void addItem(IdentityHashMap map, Item item, KubeRecipe recipe)
    static MethodNode buildAddItem() {
        MethodNode mn = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                "addItem",
                "(Ljava/util/IdentityHashMap;L" + ITEM + ";L" + KUBE_RECIPE + ";)V",
                null, null);
        InsnList il = mn.instructions;
        LabelNode lHave = new LabelNode();
        LabelNode lAdd = new LabelNode();
        LabelNode lRet = new LabelNode();

        Object[] base = new Object[]{"java/util/IdentityHashMap", ITEM, KUBE_RECIPE, "java/util/ArrayList"};

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/IdentityHashMap", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/ArrayList"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));

        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHave));

        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new InsnNode(Opcodes.ICONST_4));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/IdentityHashMap", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new JumpInsnNode(Opcodes.GOTO, lAdd));

        il.add(lHave);
        il.add(fnew(base, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "size", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IFLE, lAdd));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "get", "(I)Ljava/lang/Object;", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lRet));

        il.add(lAdd);
        il.add(fnew(base, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(Opcodes.POP));

        il.add(lRet);
        il.add(fnew(base, new Object[0]));
        il.add(new InsnNode(Opcodes.RETURN));
        return mn;
    }

    // private static int classifyValue(Object val, IdentityHashMap map, KubeRecipe recipe)
    // Returns bitmask: 0 = done/no-items, 2 = large (>64) non-custom Ingredient, 4 = custom/unknown object
    static MethodNode buildClassifyValue() {
        MethodNode mn = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                "classifyValue",
                "(Ljava/lang/Object;Ljava/util/IdentityHashMap;L" + KUBE_RECIPE + ";)I",
                null, null);
        InsnList il = mn.instructions;
        Object[] base = new Object[]{"java/lang/Object", "java/util/IdentityHashMap", KUBE_RECIPE};

        LabelNode lNotNull = new LabelNode();
        LabelNode lNotStack = new LabelNode();
        LabelNode lNotIng = new LabelNode();
        LabelNode lIngNotCustom = new LabelNode();
        LabelNode lIngLoop = new LabelNode();
        LabelNode lIngDone = new LabelNode();
        LabelNode lNotSized = new LabelNode();
        LabelNode lNotList = new LabelNode();
        LabelNode lListLoop = new LabelNode();
        LabelNode lListDone = new LabelNode();
        LabelNode lNotArr = new LabelNode();
        LabelNode lArrLoop = new LabelNode();
        LabelNode lArrDone = new LabelNode();
        LabelNode lNotOpt = new LabelNode();
        LabelNode lNotLeaf = new LabelNode();
        LabelNode lRetZero = new LabelNode();

        // null -> 0
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lNotNull));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));

        // ItemStack
        il.add(lNotNull);
        il.add(fnew(base, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, ITEM_STACK));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNotStack));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, ITEM_STACK));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lRetZero));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "getItem", "()L" + ITEM + ";", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, PERF, "addItem",
                "(Ljava/util/IdentityHashMap;L" + ITEM + ";L" + KUBE_RECIPE + ";)V", false));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));

        // Ingredient
        il.add(lNotStack);
        il.add(fnew(base, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, INGREDIENT));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNotIng));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, INGREDIENT));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, INGREDIENT, "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lRetZero));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, INGREDIENT, "isCustom", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lIngNotCustom));
        il.add(new InsnNode(Opcodes.ICONST_4));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(lIngNotCustom);
        il.add(fnew(new Object[]{"java/lang/Object", "java/util/IdentityHashMap", KUBE_RECIPE, INGREDIENT}, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, INGREDIENT, "getValues", "()L" + HOLDER_SET + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRetZero));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, HOLDER_SET, "size", "()I", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IFLE, lRetZero));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 64));
        LabelNode lIngIter = new LabelNode();
        il.add(new JumpInsnNode(Opcodes.IF_ICMPLE, lIngIter));
        il.add(new InsnNode(Opcodes.ICONST_2));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(lIngIter);
        il.add(fnew(new Object[]{"java/lang/Object", "java/util/IdentityHashMap", KUBE_RECIPE, INGREDIENT, HOLDER_SET, Opcodes.INTEGER}, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, HOLDER_SET, "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        Object[] ingLoopLoc = new Object[]{"java/lang/Object", "java/util/IdentityHashMap", KUBE_RECIPE, INGREDIENT, HOLDER_SET, Opcodes.INTEGER, "java/util/Iterator"};
        il.add(lIngLoop);
        il.add(fnew(ingLoopLoc, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lIngDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, HOLDER));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, HOLDER, "value", "()Ljava/lang/Object;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, ITEM));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lIngLoop));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, ITEM));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, PERF, "addItem",
                "(Ljava/util/IdentityHashMap;L" + ITEM + ";L" + KUBE_RECIPE + ";)V", false));
        il.add(new JumpInsnNode(Opcodes.GOTO, lIngLoop));
        il.add(lIngDone);
        il.add(fnew(ingLoopLoc, new Object[0]));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));

        // SizedIngredient
        il.add(lNotIng);
        il.add(fnew(base, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, SIZED_ING));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNotSized));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, SIZED_ING));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SIZED_ING, "ingredient", "()L" + INGREDIENT + ";", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, PERF, "classifyValue",
                "(Ljava/lang/Object;Ljava/util/IdentityHashMap;L" + KUBE_RECIPE + ";)I", false));
        il.add(new InsnNode(Opcodes.IRETURN));

        // List
        il.add(lNotSized);
        il.add(fnew(base, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "java/util/List"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNotList));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/List"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, 6));
        Object[] listLoc = new Object[]{"java/lang/Object", "java/util/IdentityHashMap", KUBE_RECIPE, "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER};
        il.add(lListLoop);
        il.add(fnew(listLoc, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lListDone));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, PERF, "classifyValue",
                "(Ljava/lang/Object;Ljava/util/IdentityHashMap;L" + KUBE_RECIPE + ";)I", false));
        il.add(new InsnNode(Opcodes.IOR));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4));
        il.add(new IincInsnNode(5, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lListLoop));
        il.add(lListDone);
        il.add(fnew(listLoc, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new InsnNode(Opcodes.IRETURN));

        // Object[]
        il.add(lNotList);
        il.add(fnew(base, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "[Ljava/lang/Object;"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNotArr));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "[Ljava/lang/Object;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new InsnNode(Opcodes.ARRAYLENGTH));
        il.add(new VarInsnNode(Opcodes.ISTORE, 6));
        Object[] arrLoc = new Object[]{"java/lang/Object", "java/util/IdentityHashMap", KUBE_RECIPE, "[Ljava/lang/Object;", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER};
        il.add(lArrLoop);
        il.add(fnew(arrLoc, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lArrDone));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new InsnNode(Opcodes.AALOAD));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, PERF, "classifyValue",
                "(Ljava/lang/Object;Ljava/util/IdentityHashMap;L" + KUBE_RECIPE + ";)I", false));
        il.add(new InsnNode(Opcodes.IOR));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4));
        il.add(new IincInsnNode(5, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lArrLoop));
        il.add(lArrDone);
        il.add(fnew(arrLoc, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new InsnNode(Opcodes.IRETURN));

        // Optional
        il.add(lNotArr);
        il.add(fnew(base, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "java/util/Optional"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNotOpt));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Optional"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRetZero));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, PERF, "classifyValue",
                "(Ljava/lang/Object;Ljava/util/IdentityHashMap;L" + KUBE_RECIPE + ";)I", false));
        il.add(new InsnNode(Opcodes.IRETURN));

        // Known non-item leaf types -> 0
        il.add(lNotOpt);
        il.add(fnew(base, new Object[0]));
        String[] leafTypes = {
                "java/lang/String", "java/lang/Number", "java/lang/Boolean",
                "java/lang/Character", "java/lang/Enum", IDENTIFIER, RES_KEY, TAG_KEY
        };
        for (String lt : leafTypes) {
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new TypeInsnNode(Opcodes.INSTANCEOF, lt));
            il.add(new JumpInsnNode(Opcodes.IFNE, lRetZero));
        }
        // Unknown / custom component -> conservative flag 4
        il.add(lNotLeaf);
        il.add(new InsnNode(Opcodes.ICONST_4));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(lRetZero);
        il.add(fnew(base, new Object[0]));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        return mn;
    }

    // private static int classifyValues(RecipeComponentValue[] vals, IdentityHashMap map, KubeRecipe recipe)
    static MethodNode buildClassifyValues() {
        MethodNode mn = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                "classifyValues",
                "([L" + RCV + ";Ljava/util/IdentityHashMap;L" + KUBE_RECIPE + ";)I",
                null, null);
        InsnList il = mn.instructions;
        LabelNode lLoop = new LabelNode();
        LabelNode lDone = new LabelNode();
        LabelNode lRet = new LabelNode();

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lLoop));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));

        Object[] loc = new Object[]{"[L" + RCV + ";", "java/util/IdentityHashMap", KUBE_RECIPE, Opcodes.INTEGER, Opcodes.INTEGER};
        il.add(lLoop);
        il.add(fnew(new Object[]{"[L" + RCV + ";", "java/util/IdentityHashMap", KUBE_RECIPE}, new Object[0]));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 3));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4));

        LabelNode lHead = new LabelNode();
        il.add(lHead);
        il.add(fnew(loc, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.ARRAYLENGTH));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new InsnNode(Opcodes.AALOAD));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        LabelNode lNext = new LabelNode();
        il.add(new JumpInsnNode(Opcodes.IFNULL, lNext));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, RCV, "value", "Ljava/lang/Object;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, PERF, "classifyValue",
                "(Ljava/lang/Object;Ljava/util/IdentityHashMap;L" + KUBE_RECIPE + ";)I", false));
        il.add(new InsnNode(Opcodes.IOR));
        il.add(new VarInsnNode(Opcodes.ISTORE, 3));

        il.add(lNext);
        il.add(fnew(loc, new Object[0]));
        il.add(new IincInsnNode(4, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lHead));

        il.add(lDone);
        il.add(fnew(loc, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(lRet);
        il.add(new InsnNode(Opcodes.IRETURN));
        return mn;
    }

    // private static boolean ensureIndex(RecipesKubeEvent event)
    static MethodNode buildEnsureIndex() {
        MethodNode mn = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                "ensureIndex",
                "(L" + EVENT + ";)Z",
                null, null);
        InsnList il = mn.instructions;

        LabelNode lBuild = new LabelNode();
        LabelNode lTry = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lDirty = new LabelNode();
        LabelNode lCheckOut = new LabelNode();
        LabelNode lDone = new LabelNode();

        mn.tryCatchBlocks.add(new TryCatchBlockNode(lTry, lTryEnd, lCatch, "java/lang/Throwable"));

        // if (lastEvent != null && lastEvent.get() == event && lastSize == event.originalRecipes.size()) return !indexFailed;
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, PERF, "lastEvent", "Ljava/lang/ref/WeakReference;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lBuild));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ref/WeakReference", "get", "()Ljava/lang/Object;", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lBuild));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, PERF, "lastSize", "I"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, EVENT, "originalRecipes", "Ljava/util/Map;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "size", "()I", true));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lBuild));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, PERF, "indexFailed", "Z"));
        LabelNode lRetTrue = new LabelNode();
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRetTrue));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        il.add(lRetTrue);
        il.add(fnew(new Object[]{EVENT, "java/lang/ref/WeakReference"}, new Object[0]));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));

        // Build fresh index
        il.add(lBuild);
        il.add(fnew(new Object[]{EVENT, "java/lang/ref/WeakReference"}, new Object[0]));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/lang/ref/WeakReference"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/ref/WeakReference", "<init>", "(Ljava/lang/Object;)V", false));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, PERF, "lastEvent", "Ljava/lang/ref/WeakReference;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, EVENT, "originalRecipes", "Ljava/util/Map;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "size", "()I", true));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, PERF, "lastSize", "I"));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, PERF, "indexFailed", "Z"));

        il.add(lTry);
        String[] mapFields = {"inputIndex", "outputIndex", "dirtyRecipes"};
        for (String mf : mapFields) {
            il.add(new TypeInsnNode(Opcodes.NEW, "java/util/IdentityHashMap"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new IntInsnNode(Opcodes.SIPUSH, mf.equals("dirtyRecipes") ? 128 : 4096));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/IdentityHashMap", "<init>", "(I)V", false));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, PERF, mf, "Ljava/util/IdentityHashMap;"));
        }
        String[] listFields = {"alwaysInputs", "alwaysOutputs", "largeInputs", "largeOutputs"};
        for (String lf : listFields) {
            il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
            il.add(new InsnNode(Opcodes.DUP));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
            il.add(new FieldInsnNode(Opcodes.PUTSTATIC, PERF, lf, "Ljava/util/ArrayList;"));
        }

        il.add(new FieldInsnNode(Opcodes.GETSTATIC, PERF, "inputIndex", "Ljava/util/IdentityHashMap;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, PERF, "outputIndex", "Ljava/util/IdentityHashMap;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, PERF, "alwaysInputs", "Ljava/util/ArrayList;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, PERF, "alwaysOutputs", "Ljava/util/ArrayList;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, PERF, "largeInputs", "Ljava/util/ArrayList;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, PERF, "largeOutputs", "Ljava/util/ArrayList;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, PERF, "dirtyRecipes", "Ljava/util/IdentityHashMap;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, EVENT, "originalRecipes", "Ljava/util/Map;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "values", "()Ljava/util/Collection;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 9));

        Object[] loopLoc = new Object[]{
                EVENT, "java/lang/ref/WeakReference",
                "java/util/IdentityHashMap", "java/util/IdentityHashMap",
                "java/util/ArrayList", "java/util/ArrayList",
                "java/util/ArrayList", "java/util/ArrayList",
                "java/util/IdentityHashMap", "java/util/Iterator"
        };
        il.add(lLoop);
        il.add(fnew(loopLoc, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lDone));

        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, KUBE_RECIPE));
        il.add(new VarInsnNode(Opcodes.ASTORE, 10));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lLoop));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, KUBE_RECIPE, "removed", "Z"));
        il.add(new JumpInsnNode(Opcodes.IFNE, lLoop));

        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, KUBE_RECIPE, "changed", "Z"));
        il.add(new JumpInsnNode(Opcodes.IFNE, lDirty));

        // inputValues
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, KUBE_RECIPE, "inputValues", "()[L" + RCV + ";", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, PERF, "classifyValues",
                "([L" + RCV + ";Ljava/util/IdentityHashMap;L" + KUBE_RECIPE + ";)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 11));
        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new InsnNode(Opcodes.ICONST_4));
        il.add(new InsnNode(Opcodes.IAND));
        LabelNode lInLarge = new LabelNode();
        il.add(new JumpInsnNode(Opcodes.IFEQ, lInLarge));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new JumpInsnNode(Opcodes.GOTO, lCheckOut));

        il.add(lInLarge);
        Object[] loopWithR = new Object[]{
                EVENT, "java/lang/ref/WeakReference",
                "java/util/IdentityHashMap", "java/util/IdentityHashMap",
                "java/util/ArrayList", "java/util/ArrayList",
                "java/util/ArrayList", "java/util/ArrayList",
                "java/util/IdentityHashMap", "java/util/Iterator",
                KUBE_RECIPE, Opcodes.INTEGER
        };
        il.add(fnew(loopWithR, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new InsnNode(Opcodes.ICONST_2));
        il.add(new InsnNode(Opcodes.IAND));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lCheckOut));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(Opcodes.POP));

        // outputValues
        il.add(lCheckOut);
        il.add(fnew(loopWithR, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, KUBE_RECIPE, "outputValues", "()[L" + RCV + ";", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, PERF, "classifyValues",
                "([L" + RCV + ";Ljava/util/IdentityHashMap;L" + KUBE_RECIPE + ";)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 11));
        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new InsnNode(Opcodes.ICONST_4));
        il.add(new InsnNode(Opcodes.IAND));
        LabelNode lOutLarge = new LabelNode();
        il.add(new JumpInsnNode(Opcodes.IFEQ, lOutLarge));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        il.add(lOutLarge);
        il.add(fnew(loopWithR, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new InsnNode(Opcodes.ICONST_2));
        il.add(new InsnNode(Opcodes.IAND));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lLoop));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        // already changed recipe -> add to both always lists and dirtyRecipes
        il.add(lDirty);
        il.add(fnew(new Object[]{
                EVENT, "java/lang/ref/WeakReference",
                "java/util/IdentityHashMap", "java/util/IdentityHashMap",
                "java/util/ArrayList", "java/util/ArrayList",
                "java/util/ArrayList", "java/util/ArrayList",
                "java/util/IdentityHashMap", "java/util/Iterator", KUBE_RECIPE
        }, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/lang/Boolean", "TRUE", "Ljava/lang/Boolean;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/IdentityHashMap", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        il.add(lDone);
        il.add(fnew(loopLoc, new Object[0]));
        il.add(lTryEnd);
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(lCatch);
        il.add(fnew(new Object[]{EVENT, "java/lang/ref/WeakReference"}, new Object[]{"java/lang/Throwable"}));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, PERF, "indexFailed", "Z"));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        return mn;
    }

    // private static void visitList(ArrayList list, int limit, Context cx, RecipeFilter filter, Consumer consumer, IdentityHashMap seen)
    static MethodNode buildVisitList() {
        MethodNode mn = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                "visitList",
                "(Ljava/util/ArrayList;IL" + RHINO_CTX + ";L" + FILTER + ";Ljava/util/function/Consumer;Ljava/util/IdentityHashMap;)V",
                null, null);
        InsnList il = mn.instructions;

        LabelNode lLoop = new LabelNode();
        LabelNode lNext = new LabelNode();
        LabelNode lNoFilter = new LabelNode();
        LabelNode lAfterCall = new LabelNode();
        LabelNode lDone = new LabelNode();

        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 6));

        Object[] loc = new Object[]{"java/util/ArrayList", Opcodes.INTEGER, RHINO_CTX, FILTER, "java/util/function/Consumer", "java/util/IdentityHashMap", Opcodes.INTEGER};
        il.add(lLoop);
        il.add(fnew(loc, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "get", "(I)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, KUBE_RECIPE));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));

        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lNext));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, KUBE_RECIPE, "removed", "Z"));
        il.add(new JumpInsnNode(Opcodes.IFNE, lNext));

        // if (seen != null && seen.put(r, TRUE) != null) continue;
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        LabelNode lSeenOk = new LabelNode();
        il.add(new JumpInsnNode(Opcodes.IFNULL, lSeenOk));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/lang/Boolean", "TRUE", "Ljava/lang/Boolean;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/IdentityHashMap", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lNext));

        il.add(lSeenOk);
        Object[] locR = new Object[]{"java/util/ArrayList", Opcodes.INTEGER, RHINO_CTX, FILTER, "java/util/function/Consumer", "java/util/IdentityHashMap", Opcodes.INTEGER, KUBE_RECIPE};
        il.add(fnew(locR, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, CONST_FILTER, "TRUE", "L" + CONST_FILTER + ";"));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lNoFilter));

        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new TypeInsnNode(Opcodes.NEW, MATCH_CTX_IMPL));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, MATCH_CTX_IMPL, "<init>", "(L" + RHINO_CTX + ";L" + KUBE_RECIPE + ";)V", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, FILTER, "test", "(Ldev/latvian/mods/kubejs/recipe/filter/RecipeMatchContext;)Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNext));

        il.add(lNoFilter);
        il.add(fnew(locR, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, KUBE_RECIPE, "changed", "Z"));
        il.add(new VarInsnNode(Opcodes.ISTORE, 8));

        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/Consumer", "accept", "(Ljava/lang/Object;)V", true));

        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new JumpInsnNode(Opcodes.IFNE, lAfterCall));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, KUBE_RECIPE, "changed", "Z"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lAfterCall));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, PERF, "dirtyRecipes", "Ljava/util/IdentityHashMap;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/lang/Boolean", "TRUE", "Ljava/lang/Boolean;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/IdentityHashMap", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lAfterCall));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, PERF, "alwaysInputs", "Ljava/util/ArrayList;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, PERF, "alwaysOutputs", "Ljava/util/ArrayList;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(Opcodes.POP));

        il.add(lAfterCall);
        il.add(lNext);
        il.add(fnew(loc, new Object[0]));
        il.add(new IincInsnNode(6, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        il.add(lDone);
        il.add(fnew(loc, new Object[0]));
        il.add(new InsnNode(Opcodes.RETURN));
        return mn;
    }

    // public static void forEachReplace(RecipesKubeEvent event, Context cx, RecipeFilter filter, ReplacementMatchInfo matchInfo, Consumer consumer, boolean isInput)
    static MethodNode buildForEachReplace() {
        MethodNode mn = new MethodNode(
                Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
                "forEachReplace",
                FOR_EACH_REPLACE_DESC,
                null, null);
        InsnList il = mn.instructions;

        LabelNode lFallback = new LabelNode();
        LabelNode lIndexed = new LabelNode();
        LabelNode lUseOut = new LabelNode();
        LabelNode lHaveLists = new LabelNode();
        LabelNode lNeedSeen = new LabelNode();
        LabelNode lSeenReady = new LabelNode();
        LabelNode lBucketLoop = new LabelNode();
        LabelNode lBucketDone = new LabelNode();
        LabelNode lNoLarge = new LabelNode();
        LabelNode lRet = new LabelNode();

        Object[] args = new Object[]{EVENT, RHINO_CTX, FILTER, MATCH_INFO, "java/util/function/Consumer", Opcodes.INTEGER};

        LabelNode lChkId = new LabelNode();

        // if (filter == ConstantFilter.FALSE) return;
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, CONST_FILTER, "FALSE", "L" + CONST_FILTER + ";"));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lChkId));
        il.add(new InsnNode(Opcodes.RETURN));

        // if (filter instanceof IDFilter) -> fallback (already O(1) in RecipesKubeEvent.forEachRecipe)
        il.add(lChkId);
        il.add(fnew(args, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, ID_FILTER));
        il.add(new JumpInsnNode(Opcodes.IFNE, lFallback));

        // Check matchInfo.match() is non-empty, non-custom Ingredient with 1..64 values
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lFallback));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MATCH_INFO, "match", "()Ldev/latvian/mods/kubejs/recipe/match/ReplacementMatch;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, INGREDIENT));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lFallback));

        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, INGREDIENT));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, INGREDIENT, "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, INGREDIENT, "isCustom", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lFallback));

        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, INGREDIENT, "getValues", "()L" + HOLDER_SET + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, HOLDER_SET, "size", "()I", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, 9));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new JumpInsnNode(Opcodes.IFLE, lRet));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 64));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lFallback));

        // ensureIndex(event)
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, PERF, "ensureIndex", "(L" + EVENT + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lFallback));

        // Pick input vs output index/always/large
        il.add(lIndexed);
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lUseOut));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, PERF, "inputIndex", "Ljava/util/IdentityHashMap;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 10));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, PERF, "alwaysInputs", "Ljava/util/ArrayList;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 11));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, PERF, "largeInputs", "Ljava/util/ArrayList;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 12));
        il.add(new JumpInsnNode(Opcodes.GOTO, lHaveLists));

        Object[] afterHolder = new Object[]{
                EVENT, RHINO_CTX, FILTER, MATCH_INFO, "java/util/function/Consumer", Opcodes.INTEGER,
                "java/lang/Object", INGREDIENT, HOLDER_SET, Opcodes.INTEGER
        };
        il.add(lUseOut);
        il.add(fnew(afterHolder, new Object[0]));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, PERF, "outputIndex", "Ljava/util/IdentityHashMap;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 10));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, PERF, "alwaysOutputs", "Ljava/util/ArrayList;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 11));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, PERF, "largeOutputs", "Ljava/util/ArrayList;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 12));

        // Snapshot sizes so in-loop dirty appends never CME or double-visit
        il.add(lHaveLists);
        Object[] withLists = new Object[]{
                EVENT, RHINO_CTX, FILTER, MATCH_INFO, "java/util/function/Consumer", Opcodes.INTEGER,
                "java/lang/Object", INGREDIENT, HOLDER_SET, Opcodes.INTEGER,
                "java/util/IdentityHashMap", "java/util/ArrayList", "java/util/ArrayList"
        };
        il.add(fnew(withLists, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "size", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 13)); // alwaysLim

        // checkLarge = !(matchInfo.exact() && sz == 1) && large.size() > 0
        il.add(new VarInsnNode(Opcodes.ALOAD, 12));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "size", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 14)); // largeLim

        il.add(new VarInsnNode(Opcodes.ILOAD, 14));
        LabelNode lCheckLargeZero = new LabelNode();
        il.add(new JumpInsnNode(Opcodes.IFLE, lCheckLargeZero));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MATCH_INFO, "exact", "()Z", false));
        LabelNode lKeepLarge = new LabelNode();
        il.add(new JumpInsnNode(Opcodes.IFEQ, lKeepLarge));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lKeepLarge));
        il.add(lCheckLargeZero);
        Object[] withLims = new Object[]{
                EVENT, RHINO_CTX, FILTER, MATCH_INFO, "java/util/function/Consumer", Opcodes.INTEGER,
                "java/lang/Object", INGREDIENT, HOLDER_SET, Opcodes.INTEGER,
                "java/util/IdentityHashMap", "java/util/ArrayList", "java/util/ArrayList",
                Opcodes.INTEGER, Opcodes.INTEGER
        };
        il.add(fnew(withLims, new Object[0]));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 14));
        il.add(lKeepLarge);
        il.add(fnew(withLims, new Object[0]));

        // seen = (sz > 1 || alwaysLim > 0 || largeLim > 0) ? new IdentityHashMap(64) : null
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new VarInsnNode(Opcodes.ASTORE, 15));
        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, lNeedSeen));
        il.add(new VarInsnNode(Opcodes.ILOAD, 13));
        il.add(new JumpInsnNode(Opcodes.IFGT, lNeedSeen));
        il.add(new VarInsnNode(Opcodes.ILOAD, 14));
        il.add(new JumpInsnNode(Opcodes.IFLE, lSeenReady));

        il.add(lNeedSeen);
        Object[] withSeen = new Object[]{
                EVENT, RHINO_CTX, FILTER, MATCH_INFO, "java/util/function/Consumer", Opcodes.INTEGER,
                "java/lang/Object", INGREDIENT, HOLDER_SET, Opcodes.INTEGER,
                "java/util/IdentityHashMap", "java/util/ArrayList", "java/util/ArrayList",
                Opcodes.INTEGER, Opcodes.INTEGER, "java/util/IdentityHashMap"
        };
        il.add(fnew(withSeen, new Object[0]));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/IdentityHashMap"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new IntInsnNode(Opcodes.BIPUSH, 64));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/IdentityHashMap", "<init>", "(I)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 15));

        // Visit item buckets for each Holder in match Ingredient
        il.add(lSeenReady);
        il.add(fnew(withSeen, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, HOLDER_SET, "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 16));

        Object[] bLoc = new Object[]{
                EVENT, RHINO_CTX, FILTER, MATCH_INFO, "java/util/function/Consumer", Opcodes.INTEGER,
                "java/lang/Object", INGREDIENT, HOLDER_SET, Opcodes.INTEGER,
                "java/util/IdentityHashMap", "java/util/ArrayList", "java/util/ArrayList",
                Opcodes.INTEGER, Opcodes.INTEGER, "java/util/IdentityHashMap", "java/util/Iterator"
        };
        il.add(lBucketLoop);
        il.add(fnew(bLoc, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 16));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lBucketDone));

        il.add(new VarInsnNode(Opcodes.ALOAD, 16));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, HOLDER));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, HOLDER, "value", "()Ljava/lang/Object;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 17));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new VarInsnNode(Opcodes.ALOAD, 17));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/IdentityHashMap", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/ArrayList"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 18));
        il.add(new VarInsnNode(Opcodes.ALOAD, 18));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lBucketLoop));

        il.add(new VarInsnNode(Opcodes.ALOAD, 18));
        il.add(new VarInsnNode(Opcodes.ALOAD, 18));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "size", "()I", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 15));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, PERF, "visitList",
                "(Ljava/util/ArrayList;IL" + RHINO_CTX + ";L" + FILTER + ";Ljava/util/function/Consumer;Ljava/util/IdentityHashMap;)V", false));
        il.add(new JumpInsnNode(Opcodes.GOTO, lBucketLoop));

        // Visit large list if needed
        il.add(lBucketDone);
        il.add(fnew(bLoc, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ILOAD, 14));
        il.add(new JumpInsnNode(Opcodes.IFLE, lNoLarge));
        il.add(new VarInsnNode(Opcodes.ALOAD, 12));
        il.add(new VarInsnNode(Opcodes.ILOAD, 14));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 15));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, PERF, "visitList",
                "(Ljava/util/ArrayList;IL" + RHINO_CTX + ";L" + FILTER + ";Ljava/util/function/Consumer;Ljava/util/IdentityHashMap;)V", false));

        // Visit always list if needed
        il.add(lNoLarge);
        il.add(fnew(bLoc, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ILOAD, 13));
        il.add(new JumpInsnNode(Opcodes.IFLE, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new VarInsnNode(Opcodes.ILOAD, 13));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 15));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, PERF, "visitList",
                "(Ljava/util/ArrayList;IL" + RHINO_CTX + ";L" + FILTER + ";Ljava/util/function/Consumer;Ljava/util/IdentityHashMap;)V", false));
        il.add(new InsnNode(Opcodes.RETURN));

        // Fallback to upstream linear scan
        il.add(lFallback);
        il.add(fnew(args, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, EVENT, "forEachRecipe", FOR_EACH_DESC, false));

        il.add(lRet);
        il.add(fnew(args, new Object[0]));
        il.add(new InsnNode(Opcodes.RETURN));
        return mn;
    }

    // Patch KubeJSRecipeLoader26.loadRawRecipeJson -> delegate to KubeJSReloadPerf26.parallelLoadRawRecipeJson
    static byte[] patchLoader(byte[] inBytes) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(inBytes).accept(cn, ClassReader.EXPAND_FRAMES);
        MethodNode mn = requireMethod(cn, "loadRawRecipeJson", LOAD_DESC);
        if (hasCall(mn, PERF, "parallelLoadRawRecipeJson", LOAD_DESC)) {
            return null;
        }
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, PERF, "parallelLoadRawRecipeJson", LOAD_DESC, false));
        mn.instructions.add(new InsnNode(Opcodes.ARETURN));
        return writeAndVerify(cn);
    }

    // Patch RecipesKubeEvent.replaceInput / replaceOutput -> call KubeJSReloadPerf26.forEachReplace
    static byte[] patchRecipesEvent(byte[] inBytes) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(inBytes).accept(cn, ClassReader.EXPAND_FRAMES);
        int changed = 0;
        String desc = "(L" + RHINO_CTX + ";L" + FILTER + ";L" + MATCH_INFO + ";Ljava/lang/Object;)V";
        String[][] targets = {{"replaceInput", "1"}, {"replaceOutput", "0"}};
        for (String[] t : targets) {
            MethodNode mn = requireMethod(cn, t[0], desc);
            if (hasCall(mn, PERF, "forEachReplace", FOR_EACH_REPLACE_DESC)) {
                continue;
            }
            boolean isInput = t[1].equals("1");
            int hits = 0;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
                AbstractInsnNode next = n.getNext();
                if (n instanceof MethodInsnNode mi
                        && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                        && mi.owner.equals(EVENT)
                        && mi.name.equals("forEachRecipe")
                        && mi.desc.equals(FOR_EACH_DESC)) {
                    // Stack before call: [event, cx, filter, consumer]
                    // Need: [event, cx, filter, matchInfo (aload 3), consumer, isInput (iconst_1/0)]
                    // Save consumer into local slot 6 (locals 0..5 used: this, cx, filter, matchInfo, obj, msg)
                    InsnList rep = new InsnList();
                    rep.add(new VarInsnNode(Opcodes.ASTORE, 6));
                    rep.add(new VarInsnNode(Opcodes.ALOAD, 3));
                    rep.add(new VarInsnNode(Opcodes.ALOAD, 6));
                    rep.add(new InsnNode(isInput ? Opcodes.ICONST_1 : Opcodes.ICONST_0));
                    rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, PERF, "forEachReplace", FOR_EACH_REPLACE_DESC, false));
                    mn.instructions.insertBefore(mi, rep);
                    mn.instructions.remove(mi);
                    hits++;
                }
                n = next;
            }
            if (hits != 1) {
                throw new IllegalStateException("Expected 1 forEachRecipe call in " + t[0] + ", found " + hits);
            }
            changed++;
        }
        return changed == 0 ? null : writeAndVerify(cn);
    }

    // Patch Supplementaries DispenserBehaviorsManager.registerBehaviors:
    // item.getDefaultInstance().is(ItemTags.AXES) -> item.builtInRegistryHolder().is(ItemTags.AXES)
    static byte[] patchSuppDispenser(byte[] inBytes) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(inBytes).accept(cn, ClassReader.EXPAND_FRAMES);
        MethodNode mn = requireMethod(cn, "registerBehaviors", DISP_EVENT_DESC);
        int patched = 0;
        boolean already = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.owner.equals(ITEM)
                    && mi.name.equals("builtInRegistryHolder")
                    && mi.desc.equals("()L" + HOLDER_REF + ";")) {
                already = true;
                break;
            }
        }
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
            AbstractInsnNode next = n.getNext();
            if (n instanceof MethodInsnNode m1
                    && m1.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && m1.owner.equals(ITEM)
                    && m1.name.equals("getDefaultInstance")
                    && m1.desc.equals("()L" + ITEM_STACK + ";")) {
                AbstractInsnNode a2 = m1.getNext();
                AbstractInsnNode a3 = (a2 != null) ? a2.getNext() : null;
                if (a2 instanceof FieldInsnNode fi
                        && fi.getOpcode() == Opcodes.GETSTATIC
                        && fi.owner.equals("net/minecraft/tags/ItemTags")
                        && fi.name.equals("AXES")
                        && fi.desc.equals("L" + TAG_KEY + ";")
                        && a3 instanceof MethodInsnNode m2
                        && m2.getOpcode() == Opcodes.INVOKEVIRTUAL
                        && m2.owner.equals(ITEM_STACK)
                        && m2.name.equals("is")
                        && m2.desc.equals("(L" + TAG_KEY + ";)Z")) {
                    mn.instructions.set(m1, new MethodInsnNode(
                            Opcodes.INVOKEVIRTUAL, ITEM, "builtInRegistryHolder",
                            "()L" + HOLDER_REF + ";", false));
                    mn.instructions.set(m2, new MethodInsnNode(
                            Opcodes.INVOKEVIRTUAL, HOLDER_REF, "is",
                            "(L" + TAG_KEY + ";)Z", false));
                    patched++;
                    next = m2.getNext();
                }
            }
            n = next;
        }
        if (patched == 0) {
            if (already) return null;
            throw new IllegalStateException("Expected item.getDefaultInstance().is(ItemTags.AXES) in DispenserBehaviorsManager.registerBehaviors");
        }
        return writeAndVerify(cn);
    }

    public static void main(String[] args) throws Exception {
        if (args.length < 3) {
            throw new IllegalArgumentException("Usage: SrvhhRecipesReload264Patcher <mode> <inDir> <outDir>");
        }
        String mode = args[0];
        Path inDir = Path.of(args[1]);
        Path outDir = Path.of(args[2]);
        Files.createDirectories(outDir);

        int changed = 0;
        switch (mode) {
            case "kubejs" -> {
                Path eventIn = inDir.resolve("event.class");
                byte[] eventOut = patchRecipesEvent(Files.readAllBytes(eventIn));
                if (eventOut != null) {
                    Files.write(outDir.resolve("event.class"), eventOut);
                    changed++;
                }
                Path loaderIn = inDir.resolve("loader.class");
                if (Files.exists(loaderIn)) {
                    byte[] loaderOut = patchLoader(Files.readAllBytes(loaderIn));
                    if (loaderOut != null) {
                        Files.write(outDir.resolve("loader.class"), loaderOut);
                        changed++;
                    }
                }
                Path helperIn = inDir.resolve("helper.class");
                byte[] newHelper = buildPerfHelperClass();
                boolean helperSame = Files.exists(helperIn) && Arrays.equals(Files.readAllBytes(helperIn), newHelper);
                if (!helperSame) {
                    Files.write(outDir.resolve("helper.class"), newHelper);
                    changed++;
                }
            }
            case "supp" -> {
                Path dispIn = inDir.resolve("disp.class");
                byte[] dispOut = patchSuppDispenser(Files.readAllBytes(dispIn));
                if (dispOut != null) {
                    Files.write(outDir.resolve("disp.class"), dispOut);
                    changed++;
                }
            }
            default -> throw new IllegalArgumentException("Unknown mode: " + mode);
        }
        System.out.println("CHANGED=" + changed);
    }
}
"""


def _strip_manifest_digests(manifest_bytes: bytes) -> bytes:
    text = manifest_bytes.decode("utf-8", errors="replace").replace("\r\n", "\n")
    main_section = text.split("\n\n", 1)[0]
    cleaned = [
        ln
        for ln in main_section.splitlines()
        if not re.match(r"^(SHA-256|SHA1|SHA-512|MD5)-Digest", ln, re.IGNORECASE)
    ]
    return ("\r\n".join(cleaned) + "\r\n\r\n").encode("utf-8")


def _rewrite_jar_atomic(
    jar_path: Path,
    replacements: dict[str, bytes],
    additions: dict[str, bytes],
) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    expected_stored: set[str] = set()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            infos = zin.infolist()
            had_sigs = any(is_signature_entry(i.filename) for i in infos)
            seen: set[str] = set()
            with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for info in infos:
                    name = info.filename
                    if name in seen:
                        raise ValueError(f"Duplicate entry in {jar_path.name}: {name}")
                    seen.add(name)
                    if had_sigs and is_signature_entry(name):
                        continue
                    if name in replacements:
                        data = replacements[name]
                    elif had_sigs and name == "META-INF/MANIFEST.MF":
                        data = _strip_manifest_digests(zin.read(name))
                    else:
                        data = zin.read(name)
                    if info.compress_type == zipfile.ZIP_STORED:
                        expected_stored.add(name)
                    write_zip_entry(zout, info, data)
                for add_name, add_data in additions.items():
                    if add_name in seen:
                        continue
                    seen.add(add_name)
                    zi = zipfile.ZipInfo(add_name, date_time=(2026, 1, 1, 0, 0, 0))
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    write_zip_entry(zout, zi, add_data)

        verify_zip_integrity(tmp_path)
        with zipfile.ZipFile(tmp_path, "r") as zchk:
            out_infos = zchk.infolist()
            out_names = [i.filename for i in out_infos]
            if len(out_names) != len(set(out_names)):
                raise ValueError(f"Duplicate entries in output jar {jar_path.name}")
            out_map = {i.filename: i for i in out_infos}
            for st in expected_stored:
                if st not in out_map or out_map[st].compress_type != zipfile.ZIP_STORED:
                    raise ValueError(f"ZIP_STORED not preserved for {st} in {jar_path.name}")

        atomic_replace(tmp_path, jar_path)
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def _replace_malum_type(obj: Any) -> tuple[Any, int]:
    count = 0
    if isinstance(obj, dict):
        out: dict[Any, Any] = {}
        for k, v in obj.items():
            if k in ("type", "component") and v == OLD_MALUM_TYPE:
                out[k] = NEW_MALUM_TYPE
                count += 1
            else:
                nv, nc = _replace_malum_type(v)
                out[k] = nv
                count += nc
        return out, count
    if isinstance(obj, list):
        out_l = []
        for elem in obj:
            ne, nc = _replace_malum_type(elem)
            out_l.append(ne)
            count += nc
        return out_l, count
    return obj, 0


def plan_malum(jar_path: Path) -> tuple[dict[str, bytes], dict[str, bytes], list[str]]:
    replacements: dict[str, bytes] = {}
    notes: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for schema in MALUM_SCHEMA_FILES:
            if schema not in names:
                raise RuntimeError(f"PRECONDITION_MISMATCH: missing {schema} in {jar_path.name}")
            raw = zf.read(schema).decode("utf-8-sig")
            obj = json.loads(raw)
            new_obj, count = _replace_malum_type(obj)
            if count > 0:
                encoded = (json.dumps(new_obj, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
                replacements[schema] = encoded
                notes.append(f"{schema}: {OLD_MALUM_TYPE} -> {NEW_MALUM_TYPE} ({count}x)")
            elif OLD_MALUM_TYPE in raw:
                raise RuntimeError(f"PRECONDITION_MISMATCH: unreplaced {OLD_MALUM_TYPE} in {schema}")
    return replacements, {}, notes


def _compile_asm_patcher(work_dir: Path, asm_dir: str | None) -> tuple[str, str]:
    javac, java = find_java_tools()
    asm_jars = find_asm_paths(asm_dir)
    cp = os.pathsep.join(asm_jars)
    src = work_dir / "SrvhhRecipesReload264Patcher.java"
    src.write_text(JAVA_SRC, encoding="utf-8")
    classes_dir = work_dir / "classes"
    classes_dir.mkdir(exist_ok=True)
    res = subprocess.run(
        [javac, "-cp", cp, "-d", str(classes_dir), str(src)],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stdout}\n{res.stderr}")
    run_cp = os.pathsep.join([str(classes_dir), *asm_jars])
    return java, run_cp


def plan_kubejs(jar_path: Path, java: str, run_cp: str, work_dir: Path) -> tuple[dict[str, bytes], dict[str, bytes], list[str]]:
    in_dir = work_dir / "kjs_in"
    out_dir = work_dir / "kjs_out"
    in_dir.mkdir(exist_ok=True)
    out_dir.mkdir(exist_ok=True)
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        if KUBEJS_EVENT_CLS not in names:
            raise RuntimeError(f"PRECONDITION_MISMATCH: missing {KUBEJS_EVENT_CLS}")
        (in_dir / "event.class").write_bytes(zf.read(KUBEJS_EVENT_CLS))
        has_loader = KUBEJS_LOADER_CLS in names
        if has_loader:
            (in_dir / "loader.class").write_bytes(zf.read(KUBEJS_LOADER_CLS))
        has_helper = KUBEJS_HELPER_CLS in names
        if has_helper:
            (in_dir / "helper.class").write_bytes(zf.read(KUBEJS_HELPER_CLS))

    res = subprocess.run(
        [java, "-cp", run_cp, "SrvhhRecipesReload264Patcher", "kubejs", str(in_dir), str(out_dir)],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"ASM patcher (kubejs) failed:\n{res.stdout}\n{res.stderr}")

    replacements: dict[str, bytes] = {}
    additions: dict[str, bytes] = {}
    notes: list[str] = []
    ev_out = out_dir / "event.class"
    if ev_out.is_file():
        replacements[KUBEJS_EVENT_CLS] = ev_out.read_bytes()
        notes.append(f"{KUBEJS_EVENT_CLS}: replaceInput/replaceOutput -> KubeJSReloadPerf26.forEachReplace")
    ld_out = out_dir / "loader.class"
    if ld_out.is_file():
        replacements[KUBEJS_LOADER_CLS] = ld_out.read_bytes()
        notes.append(f"{KUBEJS_LOADER_CLS}: loadRawRecipeJson -> KubeJSReloadPerf26.parallelLoadRawRecipeJson")
    elif not has_loader:
        notes.append(f"{KUBEJS_LOADER_CLS}: absent (skipped parallelLoadRawRecipeJson hook)")
    hp_out = out_dir / "helper.class"
    if hp_out.is_file():
        data = hp_out.read_bytes()
        if has_helper:
            replacements[KUBEJS_HELPER_CLS] = data
            notes.append(f"{KUBEJS_HELPER_CLS}: updated ({len(data)} B)")
        else:
            additions[KUBEJS_HELPER_CLS] = data
            notes.append(f"{KUBEJS_HELPER_CLS}: added ({len(data)} B)")
    return replacements, additions, notes


def plan_supp(jar_path: Path, java: str, run_cp: str, work_dir: Path) -> tuple[dict[str, bytes], dict[str, bytes], list[str]]:
    in_dir = work_dir / "supp_in"
    out_dir = work_dir / "supp_out"
    in_dir.mkdir(exist_ok=True)
    out_dir.mkdir(exist_ok=True)
    with zipfile.ZipFile(jar_path, "r") as zf:
        if SUPP_DISP_CLS not in zf.namelist():
            raise RuntimeError(f"PRECONDITION_MISMATCH: missing {SUPP_DISP_CLS}")
        (in_dir / "disp.class").write_bytes(zf.read(SUPP_DISP_CLS))

    res = subprocess.run(
        [java, "-cp", run_cp, "SrvhhRecipesReload264Patcher", "supp", str(in_dir), str(out_dir)],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"ASM patcher (supp) failed:\n{res.stdout}\n{res.stderr}")

    replacements: dict[str, bytes] = {}
    notes: list[str] = []
    d_out = out_dir / "disp.class"
    if d_out.is_file():
        replacements[SUPP_DISP_CLS] = d_out.read_bytes()
        notes.append(f"{SUPP_DISP_CLS}: getDefaultInstance().is(AXES) -> builtInRegistryHolder().is(AXES)")
    return replacements, {}, notes


def resolve_targets(raw_paths: list[str]) -> list[Path]:
    found: list[Path] = []
    seen: set[Path] = set()
    for raw in raw_paths:
        p = Path(raw)
        if not p.exists():
            raise FileNotFoundError(f"Target path not found: {p}")
        if p.is_dir():
            for name in SUPPORTED_JARS:
                cand = p / name
                if cand.is_file():
                    rp = cand.resolve()
                    if rp not in seen:
                        seen.add(rp)
                        found.append(cand)
        elif p.is_file():
            if p.name not in SUPPORTED_JARS:
                raise ValueError(f"Unsupported JAR {p.name}; expected one of: {', '.join(SUPPORTED_JARS)}")
            rp = p.resolve()
            if rp not in seen:
                seen.add(rp)
                found.append(p)
        else:
            raise FileNotFoundError(f"Not a file or directory: {p}")
    if not found:
        raise FileNotFoundError(f"None of ({', '.join(SUPPORTED_JARS)}) found under: {', '.join(raw_paths)}")
    return found


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Patch KubeJS/Malum/Supplementaries recipes & /reload performance for MC 26.4."
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", nargs="+", metavar="PATH", help="Check target JAR(s) or mods dir (exit 1 if pending).")
    mode.add_argument("--apply", nargs="+", metavar="PATH", help="Apply patches atomically in-place.")
    parser.add_argument("--asm-dir", default=None, help="Optional directory containing OW2 ASM 9.x JARs.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    apply = args.apply is not None
    raw_paths = args.apply if apply else args.check

    try:
        targets = resolve_targets(raw_paths)
    except (FileNotFoundError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    need_asm = any(p.name in (KUBEJS_JAR, SUPP_JAR) for p in targets)
    tmp_root = Path(tempfile.mkdtemp(prefix="srvhh_r13_"))
    try:
        java = ""
        run_cp = ""
        if need_asm:
            java, run_cp = _compile_asm_patcher(tmp_root, args.asm_dir)

        total_pending = 0
        for jar_path in targets:
            if jar_path.name == MALUM_JAR:
                repl, add, notes = plan_malum(jar_path)
            elif jar_path.name == KUBEJS_JAR:
                repl, add, notes = plan_kubejs(jar_path, java, run_cp, tmp_root)
            elif jar_path.name == SUPP_JAR:
                repl, add, notes = plan_supp(jar_path, java, run_cp, tmp_root)
            else:
                continue

            if not repl and not add:
                print(f"[OK] {jar_path.name}: already patched")
                for n in notes:
                    print(f"     - {n}")
                continue

            total_pending += len(repl) + len(add)
            if not apply:
                print(f"[PENDING] {jar_path.name}: {len(repl)} replace, {len(add)} add")
                for n in notes:
                    print(f"     - {n}")
            else:
                before = sha256_file(jar_path)[:16]
                _rewrite_jar_atomic(jar_path, repl, add)
                after = sha256_file(jar_path)[:16]
                print(f"[PATCHED] {jar_path.name}: {len(repl)} replace, {len(add)} add (sha256 {before} -> {after})")
                for n in notes:
                    print(f"     - {n}")

        if not apply and total_pending > 0:
            return 1
        return 0
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    finally:
        shutil.rmtree(tmp_root, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
