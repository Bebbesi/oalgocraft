#!/usr/bin/env python3
"""
v23 JEI Startup Performance Optimization patcher for Malum-Suite-26.4.jar (MC 26.4).

Eliminates the ~1.92 second `Sending Runtime: malum:main` stall measured in live `asus-rog`
JFR (`bench_boot_baseline.jfr`, Phase 4):

- Root cause: `com.sammy.malum.compat.jei.JEIHandler.hideRecipes(IJeiRuntime, List)` iterates
  every single JEI recipe type in the entire modpack (`jeiHelpers.getAllRecipeTypes()`, ~200+
  categories) and invokes `HiddenRecipeSet.scanAndHideRecipes(...)` -> `createRecipeLookup(type)
  .limitFocus(focuses).get()` on EVERY category (including Tinkers, AE2, FramedBlocks,
  Sophisticated, Crafting, etc. dynamic `ISimpleRecipeManagerPlugin`s), even when 95%+ of
  categories contain zero Malum hidden items.
- Fix:
  1. Adds `HiddenRecipeSet.oalgo$getOrBuildFocuses(IFocusFactory, Collection)` which builds and
     caches the exact `List<IFocus<?>>` (honoring `MalumTags$ItemTags.HIDDEN_AS_RESULT_ONLY`,
     `INPUT`/`OUTPUT`/`CRAFTING_STATION`, and `IdentityHashMap` item dedup) into the existing
     `oalgo$lastFactory`/`oalgo$lastTags`/`oalgo$lastFocuses` cache fields.
  2. Rewrites `JEIHandler.hideRecipes(IJeiRuntime, List)`:
     - Unhides previously hidden recipes ONLY for entries already in `HIDDEN_RECIPE_SETS.values()`
       (0 iterations on initial JEI start).
     - Short-circuits immediately if `tagsToHide.isEmpty()` or `focuses.isEmpty()`.
     - Queries `recipeManager.createRecipeCategoryLookup().limitFocus(focuses).includeHidden().get()`
       to hit JEI's O(1) `ingredientUidToCategoryMap` and ONLY scan the handful of recipe types
       that actually reference a hidden item.
     - Calls `HiddenRecipeSet.oalgo$clearFocusCache()` before returning (zero retained references).

Preserves prior `patch_swarm_v21_dh_jei_server_perf_26_4.py` (`--target malum`) and `#400` patches.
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

TARGET_JAR = "Malum-Suite-26.4.jar"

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

public final class PatchMalumJeiCategoryFilter {
    private static final long FIXED_ZIP_TIME = 315532800000L; // 1980-01-01 00:00:00 UTC

    private static final String HANDLER_CLASS = "com/sammy/malum/compat/jei/JEIHandler.class";
    private static final String HIDDEN_CLASS = "com/sammy/malum/compat/jei/HiddenRecipeSet.class";
    private static final String HANDLER = "com/sammy/malum/compat/jei/JEIHandler";
    private static final String HIDDEN = "com/sammy/malum/compat/jei/HiddenRecipeSet";
    private static final String RUNTIME = "mezz/jei/api/runtime/IJeiRuntime";
    private static final String HELPERS = "mezz/jei/api/helpers/IJeiHelpers";
    private static final String REC_MGR = "mezz/jei/api/recipe/IRecipeManager";
    private static final String CAT_LOOKUP = "mezz/jei/api/recipe/IRecipeCategoriesLookup";
    private static final String CAT = "mezz/jei/api/recipe/category/IRecipeCategory";
    private static final String REC_TYPE = "mezz/jei/api/recipe/types/IRecipeType";
    private static final String FOCUS_FACTORY = "mezz/jei/api/recipe/IFocusFactory";
    private static final String FOCUS = "mezz/jei/api/recipe/IFocus";
    private static final String ROLE = "mezz/jei/api/recipe/RecipeIngredientRole";
    private static final String VANILLA_TYPES = "mezz/jei/api/constants/VanillaTypes";
    private static final String ING_TYPE = "mezz/jei/api/ingredients/IIngredientType";
    private static final String ING_TYPE_SUB = "mezz/jei/api/ingredients/IIngredientTypeWithSubtypes";
    private static final String BUILTIN_REG = "net/minecraft/core/registries/BuiltInRegistries";
    private static final String DEFAULTED_REG = "net/minecraft/core/DefaultedRegistry";
    private static final String TAG_KEY = "net/minecraft/tags/TagKey";
    private static final String HOLDER_SET_NAMED = "net/minecraft/core/HolderSet$Named";
    private static final String HOLDER = "net/minecraft/core/Holder";
    private static final String ITEM = "net/minecraft/world/item/Item";
    private static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";
    private static final String MALUM_TAGS = "com/sammy/malum/registry/common/MalumTags$ItemTags";
    private static final String LIST = "java/util/List";
    private static final String COLL = "java/util/Collection";
    private static final String MAP = "java/util/Map";
    private static final String ITER = "java/util/Iterator";
    private static final String OPT = "java/util/Optional";
    private static final String STREAM = "java/util/stream/Stream";
    private static final String ARRAY_LIST = "java/util/ArrayList";
    private static final String ID_MAP = "java/util/IdentityHashMap";
    private static final String OBJ = "java/lang/Object";

    private static final String HELPER_NAME = "oalgo$getOrBuildFocuses";
    private static final String HELPER_DESC = "(L" + FOCUS_FACTORY + ";L" + COLL + ";)L" + LIST + ";";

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

    private static void verifyClass(byte[] bytes) throws Exception {
        ClassNode check = new ClassNode();
        new ClassReader(bytes).accept(check, 0);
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

    private static byte[] patchHiddenRecipeSet(byte[] raw, boolean checkOnly) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);

        if (!hasField(cn, "oalgo$lastFactory") || !hasField(cn, "oalgo$lastTags") || !hasField(cn, "oalgo$lastFocuses")) {
            throw new IllegalStateException("Missing prior v21 cache fields in HiddenRecipeSet");
        }
        if (findMethod(cn, HELPER_NAME, HELPER_DESC) != null) {
            return null;
        }
        if (checkOnly) {
            throw new IllegalStateException("UNPATCHED: HiddenRecipeSet." + HELPER_NAME);
        }

        // public static List oalgo$getOrBuildFocuses(IFocusFactory ff, Collection tags)
        // Locals:
        // 0: ff (IFocusFactory)
        // 1: tags (Collection)
        // 2: focuses (List / ArrayList)
        // 3: seen (IdentityHashMap)
        // 4: tagIter (Iterator)
        // 5: opt (Optional)
        // 6: holderIter (Iterator)
        // 7: item (Item)
        // 8: stack (ItemStack)
        MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, HELPER_NAME, HELPER_DESC, null, null);
        InsnList il = m.instructions;
        LabelNode lBuild = new LabelNode();
        LabelNode lTagLoop = new LabelNode();
        LabelNode lTagDone = new LabelNode();
        LabelNode lHolderLoop = new LabelNode();

        // Cache hit check
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, HIDDEN, "oalgo$lastFactory", "L" + FOCUS_FACTORY + ";"));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lBuild));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, HIDDEN, "oalgo$lastTags", "L" + COLL + ";"));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lBuild));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, HIDDEN, "oalgo$lastFocuses", "L" + LIST + ";"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lBuild));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ARETURN));

        // Build focuses
        il.add(lBuild);
        il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{FOCUS_FACTORY, COLL}, 0, new Object[0]));
        il.add(new TypeInsnNode(Opcodes.NEW, ARRAY_LIST));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ARRAY_LIST, "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new TypeInsnNode(Opcodes.NEW, ID_MAP));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ID_MAP, "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));

        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, COLL, "iterator", "()L" + ITER + ";", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));

        il.add(lTagLoop);
        il.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{FOCUS_FACTORY, COLL, ARRAY_LIST, ID_MAP, ITER}, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lTagDone));

        il.add(new FieldInsnNode(Opcodes.GETSTATIC, BUILTIN_REG, "ITEM", "L" + DEFAULTED_REG + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()L" + OBJ + ";", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, TAG_KEY));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, DEFAULTED_REG, "get", "(L" + TAG_KEY + ";)L" + OPT + ";", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OPT, "isPresent", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lTagLoop));

        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OPT, "get", "()L" + OBJ + ";", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, HOLDER_SET_NAMED));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, HOLDER_SET_NAMED, "iterator", "()L" + ITER + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));

        il.add(lHolderLoop);
        il.add(new FrameNode(Opcodes.F_FULL, 7, new Object[]{FOCUS_FACTORY, COLL, ARRAY_LIST, ID_MAP, ITER, OPT, ITER}, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lTagLoop));

        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()L" + OBJ + ";", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, HOLDER));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, HOLDER, "value", "()L" + OBJ + ";", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, ITEM));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));

        // Deduplicate by item identity
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/lang/Boolean", "TRUE", "Ljava/lang/Boolean;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ID_MAP, "put", "(L" + OBJ + ";L" + OBJ + ";)L" + OBJ + ";", false));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHolderLoop));

        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM, "getDefaultInstance", "()L" + ITEM_STACK + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));

        // Always add OUTPUT focus
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, ROLE, "OUTPUT", "L" + ROLE + ";"));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, VANILLA_TYPES, "ITEM_STACK", "L" + ING_TYPE_SUB + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, FOCUS_FACTORY, "createFocus",
                "(L" + ROLE + ";L" + ING_TYPE + ";L" + OBJ + ";)L" + FOCUS + ";", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARRAY_LIST, "add", "(L" + OBJ + ";)Z", false));
        il.add(new InsnNode(Opcodes.POP));

        // If stack.is(HIDDEN_AS_RESULT_ONLY), skip INPUT & CRAFTING_STATION
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, MALUM_TAGS, "HIDDEN_AS_RESULT_ONLY", "L" + TAG_KEY + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "is", "(L" + TAG_KEY + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lHolderLoop));

        // Add INPUT focus
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, ROLE, "INPUT", "L" + ROLE + ";"));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, VANILLA_TYPES, "ITEM_STACK", "L" + ING_TYPE_SUB + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, FOCUS_FACTORY, "createFocus",
                "(L" + ROLE + ";L" + ING_TYPE + ";L" + OBJ + ";)L" + FOCUS + ";", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARRAY_LIST, "add", "(L" + OBJ + ";)Z", false));
        il.add(new InsnNode(Opcodes.POP));

        // Add CRAFTING_STATION focus
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, ROLE, "CRAFTING_STATION", "L" + ROLE + ";"));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, VANILLA_TYPES, "ITEM_STACK", "L" + ING_TYPE_SUB + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, FOCUS_FACTORY, "createFocus",
                "(L" + ROLE + ";L" + ING_TYPE + ";L" + OBJ + ";)L" + FOCUS + ";", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ARRAY_LIST, "add", "(L" + OBJ + ";)Z", false));
        il.add(new InsnNode(Opcodes.POP));

        il.add(new JumpInsnNode(Opcodes.GOTO, lHolderLoop));

        // Store cache & return
        il.add(lTagDone);
        il.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{FOCUS_FACTORY, COLL, ARRAY_LIST, ID_MAP, ITER}, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, HIDDEN, "oalgo$lastFactory", "L" + FOCUS_FACTORY + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, HIDDEN, "oalgo$lastTags", "L" + COLL + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.PUTSTATIC, HIDDEN, "oalgo$lastFocuses", "L" + LIST + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ARETURN));

        cn.methods.add(m);
        return writeAndVerify(cn);
    }

    private static byte[] patchJeiHandler(byte[] raw, boolean checkOnly) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);

        MethodNode hideRecipes = findMethod(cn, "hideRecipes", "(L" + RUNTIME + ";L" + LIST + ";)V");
        if (hideRecipes == null) {
            throw new IllegalStateException("Missing JEIHandler.hideRecipes");
        }
        if (hasMethodCall(hideRecipes, REC_MGR, "createRecipeCategoryLookup")) {
            return null;
        }
        if (checkOnly) {
            throw new IllegalStateException("UNPATCHED: JEIHandler.hideRecipes category lookup");
        }

        // Locals:
        // 0: this (JEIHandler)
        // 1: runtime (IJeiRuntime)
        // 2: tagsToHide (List)
        // 3: rm (IRecipeManager)
        // 4: unhideIter (Iterator)
        // 5: ff (IFocusFactory)
        // 6: focuses (List)
        // 7: catIter (Iterator)
        // 8: type (IRecipeType)
        // 9: set (HiddenRecipeSet)
        InsnList il = new InsnList();
        LabelNode lUnhideLoop = new LabelNode();
        LabelNode lUnhideDone = new LabelNode();
        LabelNode lCatLoop = new LabelNode();
        LabelNode lHaveSet = new LabelNode();
        LabelNode lDone = new LabelNode();

        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, RUNTIME, "getRecipeManager", "()L" + REC_MGR + ";", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));

        // Unhide previously hidden recipes ONLY for sets already present in HIDDEN_RECIPE_SETS
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, HANDLER, "HIDDEN_RECIPE_SETS", "L" + MAP + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MAP, "values", "()L" + COLL + ";", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, COLL, "iterator", "()L" + ITER + ";", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));

        il.add(lUnhideLoop);
        il.add(new FrameNode(Opcodes.F_FULL, 5, new Object[]{HANDLER, RUNTIME, LIST, REC_MGR, ITER}, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lUnhideDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()L" + OBJ + ";", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, HIDDEN));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, HIDDEN, "unhidePreviouslyHiddenRecipes", "(L" + REC_MGR + ";)V", false));
        il.add(new JumpInsnNode(Opcodes.GOTO, lUnhideLoop));

        il.add(lUnhideDone);
        il.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{HANDLER, RUNTIME, LIST, REC_MGR}, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, lDone));

        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, RUNTIME, "getJeiHelpers", "()L" + HELPERS + ";", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, HELPERS, "getFocusFactory", "()L" + FOCUS_FACTORY + ";", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));

        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HIDDEN, HELPER_NAME, HELPER_DESC, false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, lDone));

        // O(1) category lookup via JEI's ingredientUidToCategoryMap
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, REC_MGR, "createRecipeCategoryLookup", "()L" + CAT_LOOKUP + ";", true));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, CAT_LOOKUP, "limitFocus", "(L" + COLL + ";)L" + CAT_LOOKUP + ";", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, CAT_LOOKUP, "includeHidden", "()L" + CAT_LOOKUP + ";", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, CAT_LOOKUP, "get", "()L" + STREAM + ";", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, STREAM, "iterator", "()L" + ITER + ";", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));

        il.add(lCatLoop);
        il.add(new FrameNode(Opcodes.F_FULL, 8, new Object[]{HANDLER, RUNTIME, LIST, REC_MGR, Opcodes.TOP, FOCUS_FACTORY, LIST, ITER}, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lDone));

        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ITER, "next", "()L" + OBJ + ";", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, CAT));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, CAT, "getRecipeType", "()L" + REC_TYPE + ";", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));

        il.add(new FieldInsnNode(Opcodes.GETSTATIC, HANDLER, "HIDDEN_RECIPE_SETS", "L" + MAP + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MAP, "get", "(L" + OBJ + ";)L" + OBJ + ";", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, HIDDEN));
        il.add(new VarInsnNode(Opcodes.ASTORE, 9));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHaveSet));

        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HIDDEN, "createSet", "(L" + REC_TYPE + ";)L" + HIDDEN + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 9));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, HANDLER, "HIDDEN_RECIPE_SETS", "L" + MAP + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MAP, "put", "(L" + OBJ + ";L" + OBJ + ";)L" + OBJ + ";", true));
        il.add(new InsnNode(Opcodes.POP));

        il.add(lHaveSet);
        il.add(new FrameNode(Opcodes.F_FULL, 10, new Object[]{HANDLER, RUNTIME, LIST, REC_MGR, Opcodes.TOP, FOCUS_FACTORY, LIST, ITER, REC_TYPE, HIDDEN}, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, HIDDEN, "scanAndHideRecipes",
                "(L" + REC_MGR + ";L" + FOCUS_FACTORY + ";L" + COLL + ";)V", false));
        il.add(new JumpInsnNode(Opcodes.GOTO, lCatLoop));

        il.add(lDone);
        il.add(new FrameNode(Opcodes.F_FULL, 4, new Object[]{HANDLER, RUNTIME, LIST, REC_MGR}, 0, new Object[0]));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HIDDEN, "oalgo$clearFocusCache", "()V", false));
        il.add(new InsnNode(Opcodes.RETURN));

        hideRecipes.instructions = il;
        hideRecipes.tryCatchBlocks = new ArrayList<>();
        hideRecipes.localVariables = null;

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
        Path tmp = Files.createTempFile(jarPath.getParent(), ".v23_malum_jei_", ".jar");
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
        if (args.length != 2) {
            System.err.println("Usage: PatchMalumJeiCategoryFilter <check|apply> <jarPath>");
            System.exit(2);
        }
        boolean checkOnly = "check".equals(args[0]);
        Path jarPath = Path.of(args[1]);

        byte[] rawHidden;
        byte[] rawHandler;
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            ZipEntry ze1 = zf.getEntry(HIDDEN_CLASS);
            ZipEntry ze2 = zf.getEntry(HANDLER_CLASS);
            if (ze1 == null || ze2 == null) {
                System.err.println("ERROR: Missing Malum JEI classes in " + jarPath);
                System.exit(2);
                return;
            }
            try (InputStream is = zf.getInputStream(ze1)) { rawHidden = readAll(is); }
            try (InputStream is = zf.getInputStream(ze2)) { rawHandler = readAll(is); }
        }

        byte[] patchedHidden;
        byte[] patchedHandler;
        try {
            patchedHidden = patchHiddenRecipeSet(rawHidden, checkOnly);
            patchedHandler = patchJeiHandler(rawHandler, checkOnly);
        } catch (IllegalStateException ex) {
            System.err.println("ERROR [malum-jei-cat]: " + ex.getMessage());
            System.exit(checkOnly && ex.getMessage() != null && ex.getMessage().startsWith("UNPATCHED:") ? 1 : 2);
            return;
        }

        if (patchedHidden == null && patchedHandler == null) {
            System.out.println((checkOnly ? "OK (already patched): " : "NOOP (already patched): ") + jarPath.getFileName());
            return;
        }

        Map<String, byte[]> replacements = new HashMap<>();
        if (patchedHidden != null) replacements.put(HIDDEN_CLASS, patchedHidden);
        if (patchedHandler != null) replacements.put(HANDLER_CLASS, patchedHandler);
        rewriteJarDeterministic(jarPath, replacements);
        System.out.println("PATCHED: " + jarPath.getFileName() + " (" + replacements.size() + " classes)");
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


def resolve_jar(path_arg: str) -> Path:
    p = Path(path_arg)
    if p.is_file():
        return p
    cand = p / TARGET_JAR
    if cand.is_file():
        return cand
    raise FileNotFoundError(f"Could not find {TARGET_JAR} in {p}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="v23 JEI startup patcher: O(1) category-filtered hideRecipes in Malum-Suite-26.4.jar."
    )
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--apply", metavar="PATH", help="Mods directory or Malum-Suite-26.4.jar to patch.")
    g.add_argument("--check", metavar="PATH", help="Mods directory or Malum-Suite-26.4.jar to verify.")
    ap.add_argument("--asm-dir", help="Directory containing OW2 ASM 9.x jars.")
    args = ap.parse_args(argv)

    try:
        jar_path = resolve_jar(args.apply or args.check)
    except FileNotFoundError as exc:
        sys.stderr.write(f"ERROR: {exc}\n")
        return 2

    mode = "check" if args.check else "apply"
    asm_jars = find_asm_jars(args.asm_dir)
    cp = os.pathsep.join(str(j) for j in asm_jars)
    javac, java = find_java_tools()

    with tempfile.TemporaryDirectory(prefix="v23_malum_jei_") as td:
        src = Path(td) / "PatchMalumJeiCategoryFilter.java"
        src.write_text(JAVA_SRC, encoding="utf-8")
        c = subprocess.run([javac, "-cp", cp, "-d", td, str(src)], capture_output=True)
        if c.returncode != 0:
            sys.stderr.write(c.stderr.decode("utf-8", "replace"))
            return 2
        r = subprocess.run([java, "-cp", td + os.pathsep + cp, "PatchMalumJeiCategoryFilter", mode, str(jar_path)], capture_output=True)
        if r.stdout:
            sys.stdout.write(r.stdout.decode("utf-8", "replace"))
        if r.stderr:
            sys.stderr.write(r.stderr.decode("utf-8", "replace"))
        return r.returncode


if __name__ == "__main__":
    sys.exit(main())
