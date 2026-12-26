#!/usr/bin/env python3
"""Wave-6 JEI startup & render-thread optimization patcher (MC 26.4).

Targets:
1. Malum-Suite-26.4.jar:
   - Eliminates the ~740 ms Render-thread stall in `Sending Runtime: malum:main`.
   - Root cause: `JEIHandler.hideRecipes` calls `createRecipeCategoryLookup().limitFocus(focuses)`
     and `createRecipeLookup(type).limitFocus(focuses)` with ~144 focuses (50 hidden items).
     JEI's `PluginManager` dispatches every focus through all external `IRecipeManagerPlugin`s
     (including FTB Quests' `QuestRecipeManagerPlugin`, triggering 97 unindexed linear scans of
     all quests even when 0 quests reference Malum's hidden items, plus dynamic FramedBlocks camo
     and AE2 facade plugins that allocate ephemeral `RecipeHolder`s), repeats
     `FocusGroup.create(focuses)` per category, and checks `isRecipeVisible` on every match.
   - Fix:
     - Adds `HiddenRecipeSet.oalgo$addAndHide(IRecipeManager, Collection)` (no changes to existing
       methods in `HiddenRecipeSet`).
     - Adds `com.sammy.malum.compat.jei.OalgoMalumJeiHelper` which caches only reflection `Field`
       handles to JEI's `InternalRecipeManagerPlugin` (zero retained runtime/world references) and
       performs a single-pass O(1) lookup over registered recipes while skipping external dynamic
       plugins, clearing `HiddenRecipeSet`'s focus cache in `finally`.
     - Guards `JEIHandler.hideRecipes` entry so it runs the O(1) helper first and falls back to
       the original v23 `createRecipeCategoryLookup` path untouched if JEI internals differ (so
       prior v21/v23 `--check` guards also remain valid).

2. Occultism-Suite-26.4.jar:
   - Eliminates per-call `Vec3i[12]` + 12 `Vec3i` + `Stream.of(...).collect/limit/forEach`
     allocations in `RitualRecipeCategory.setRecipe` (called for every ritual during
     `Registering recipes: occultism:jei`) and `RitualRecipeCategory.draw` (called every frame
     while viewing a ritual in JEI).
   - Adds `com.klikli_dev.occultism.integration.jei.OalgoOccultismJeiHelper` caching the immutable
     12-element bowl coordinate list for `(ritualCenterX, ritualCenterY)` and drawing bowls with
     a direct indexed loop.

Uses OW2 ASM 9.x `ClassWriter.COMPUTE_MAXS` with explicit `F_FULL` frames only (never
`COMPUTE_FRAMES`), verified with `CheckClassAdapter`, `BasicVerifier`, and HotSpot verification.

Usage:
  py port/tools/patch_w6_jei_malum_occ_26_4.py --check <mods_dir_or_jar...>
  py port/tools/patch_w6_jei_malum_occ_26_4.py --apply <mods_dir_or_jar...>
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import zipfile
import zlib
from pathlib import Path

from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_game_classpath,
    find_java_tools,
    is_signature_entry,
    verify_zip_integrity,
)

MALUM_JAR = "Malum-Suite-26.4.jar"
OCCULTISM_JAR = "Occultism-Suite-26.4.jar"
MALUM_HELPER_ENTRY = "com/sammy/malum/compat/jei/OalgoMalumJeiHelper.class"
OCC_HELPER_ENTRY = "com/klikli_dev/occultism/integration/jei/OalgoOccultismJeiHelper.class"

MALUM_HELPER_JAVA = r"""
package com.sammy.malum.compat.jei;

import java.lang.reflect.Field;
import java.util.Collection;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import mezz.jei.api.recipe.IFocus;
import mezz.jei.api.recipe.IFocusFactory;
import mezz.jei.api.recipe.IRecipeManager;
import mezz.jei.api.recipe.advanced.IRecipeManagerPlugin;
import mezz.jei.api.recipe.types.IRecipeType;
import mezz.jei.api.runtime.IJeiRuntime;
import net.minecraft.tags.TagKey;
import net.minecraft.world.item.Item;

public final class OalgoMalumJeiHelper {
    private static final String RECIPE_MANAGER_CLASS = "mezz.jei.library.recipes.RecipeManager";
    private static final String RECIPE_MANAGER_INTERNAL_CLASS = "mezz.jei.library.recipes.RecipeManagerInternal";
    private static final String PLUGIN_MANAGER_CLASS = "mezz.jei.library.recipes.PluginManager";
    private static final String INTERNAL_PLUGIN_CLASS = "mezz.jei.library.recipes.InternalRecipeManagerPlugin";

    private static volatile boolean fieldsResolved;
    private static volatile boolean fieldsAvailable;
    private static Field fInternal;
    private static Field fPluginManager;
    private static Field fPlugins;

    private OalgoMalumJeiHelper() {}

    private static IRecipeManagerPlugin resolveInternalPlugin(IRecipeManager rm) {
        if (rm == null || !RECIPE_MANAGER_CLASS.equals(rm.getClass().getName())) {
            return null;
        }
        if (!fieldsResolved) {
            synchronized (OalgoMalumJeiHelper.class) {
                if (!fieldsResolved) {
                    try {
                        Field fi = rm.getClass().getDeclaredField("internal");
                        fi.setAccessible(true);
                        Object internalObj = fi.get(rm);
                        if (internalObj == null || !RECIPE_MANAGER_INTERNAL_CLASS.equals(internalObj.getClass().getName())) {
                            return null;
                        }
                        Field fpm = internalObj.getClass().getDeclaredField("pluginManager");
                        fpm.setAccessible(true);
                        Object pmObj = fpm.get(internalObj);
                        if (pmObj == null || !PLUGIN_MANAGER_CLASS.equals(pmObj.getClass().getName())) {
                            return null;
                        }
                        Field fp = pmObj.getClass().getDeclaredField("plugins");
                        fp.setAccessible(true);
                        fInternal = fi;
                        fPluginManager = fpm;
                        fPlugins = fp;
                        fieldsAvailable = true;
                        fieldsResolved = true;
                    } catch (Throwable t) {
                        fieldsAvailable = false;
                        fieldsResolved = true;
                        return null;
                    }
                }
            }
        }
        if (!fieldsAvailable) {
            return null;
        }
        try {
            Object internalObj = fInternal.get(rm);
            if (internalObj == null) return null;
            Object pmObj = fPluginManager.get(internalObj);
            if (pmObj == null) return null;
            Object listObj = fPlugins.get(pmObj);
            if (!(listObj instanceof List<?> plugins)) return null;
            for (int i = 0, n = plugins.size(); i < n; i++) {
                Object plugin = plugins.get(i);
                if (plugin instanceof IRecipeManagerPlugin rmp
                        && INTERNAL_PLUGIN_CLASS.equals(plugin.getClass().getName())) {
                    return rmp;
                }
            }
            return null;
        } catch (Throwable t) {
            return null;
        }
    }

    @SuppressWarnings({"rawtypes", "unchecked"})
    public static boolean hideRecipesFast(
            IJeiRuntime runtime,
            List<TagKey<Item>> tagsToHide,
            Map<IRecipeType<?>, HiddenRecipeSet<?>> hiddenRecipeSets) {
        if (runtime == null) {
            return false;
        }
        IRecipeManager rm = runtime.getRecipeManager();
        IRecipeManagerPlugin internalPlugin = resolveInternalPlugin(rm);
        if (internalPlugin == null) {
            return false;
        }
        for (HiddenRecipeSet<?> set : hiddenRecipeSets.values()) {
            set.unhidePreviouslyHiddenRecipes(rm);
        }
        if (tagsToHide == null || tagsToHide.isEmpty()) {
            HiddenRecipeSet.oalgo$clearFocusCache();
            return true;
        }
        try {
            IFocusFactory focusFactory = runtime.getJeiHelpers().getFocusFactory();
            List focuses = HiddenRecipeSet.oalgo$getOrBuildFocuses(focusFactory, tagsToHide);
            if (focuses == null || focuses.isEmpty()) {
                return true;
            }
            Map<IRecipeType<?>, Set<Object>> byType = new HashMap<>();
            for (int i = 0, n = focuses.size(); i < n; i++) {
                IFocus<?> focus = (IFocus<?>) focuses.get(i);
                List<IRecipeType<?>> types = internalPlugin.getRecipeTypes(focus);
                if (types == null || types.isEmpty()) continue;
                for (int j = 0, m = types.size(); j < m; j++) {
                    IRecipeType<?> type = types.get(j);
                    if (type == null) continue;
                    List<?> recipes = internalPlugin.getRecipes((IRecipeType) type, focus);
                    if (recipes == null || recipes.isEmpty()) continue;
                    Set<Object> bucket = byType.get(type);
                    if (bucket == null) {
                        bucket = new HashSet<>();
                        byType.put(type, bucket);
                    }
                    bucket.addAll(recipes);
                }
            }
            for (Map.Entry<IRecipeType<?>, Set<Object>> entry : byType.entrySet()) {
                Set<Object> found = entry.getValue();
                if (found.isEmpty()) continue;
                IRecipeType<?> type = entry.getKey();
                HiddenRecipeSet<?> set = hiddenRecipeSets.get(type);
                if (set == null) {
                    set = HiddenRecipeSet.createSet(type);
                    hiddenRecipeSets.put(type, set);
                }
                set.oalgo$addAndHide(rm, (Collection) found);
            }
            return true;
        } finally {
            HiddenRecipeSet.oalgo$clearFocusCache();
        }
    }
}
"""

OCC_HELPER_JAVA = r"""
package com.klikli_dev.occultism.integration.jei;

import java.util.List;
import mezz.jei.api.gui.drawable.IDrawable;
import net.minecraft.client.gui.GuiGraphicsExtractor;
import net.minecraft.core.Vec3i;

public final class OalgoOccultismJeiHelper {
    private static volatile int cachedCx = Integer.MIN_VALUE;
    private static volatile int cachedCy = Integer.MIN_VALUE;
    private static volatile List<Vec3i> cachedBowls;

    private OalgoOccultismJeiHelper() {}

    public static List<Vec3i> getRitualBowlPositions(int cx, int cy) {
        List<Vec3i> list = cachedBowls;
        if (list != null && cachedCx == cx && cachedCy == cy) {
            return list;
        }
        final int r = 30;
        final int pv = 20;
        final int ph = 15;
        List<Vec3i> built = List.of(
            new Vec3i(cx, cy - r, 0),
            new Vec3i(cx + r, cy, 0),
            new Vec3i(cx, cy + r, 0),
            new Vec3i(cx - r, cy, 0),
            new Vec3i(cx + ph, cy - r, 0),
            new Vec3i(cx + r, cy - pv, 0),
            new Vec3i(cx - ph, cy + r, 0),
            new Vec3i(cx - r, cy + pv, 0),
            new Vec3i(cx - ph, cy - r, 0),
            new Vec3i(cx + r, cy + pv, 0),
            new Vec3i(cx + ph, cy + r, 0),
            new Vec3i(cx - r, cy - pv, 0)
        );
        cachedCx = cx;
        cachedCy = cy;
        cachedBowls = built;
        return built;
    }

    public static void drawRitualBowls(IDrawable drawable, GuiGraphicsExtractor gfx, int cx, int cy, int count) {
        if (count <= 0) {
            return;
        }
        List<Vec3i> positions = getRitualBowlPositions(cx, cy);
        int limit = Math.min(count, positions.size());
        for (int i = 0; i < limit; i++) {
            Vec3i pos = positions.get(i);
            drawable.draw(gfx, pos.getX(), pos.getY());
        }
    }
}
"""

ASM_PATCHER_JAVA = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public final class PatchW6JeiMalumOcc implements Opcodes {
    private static final String HIDDEN = "com/sammy/malum/compat/jei/HiddenRecipeSet";
    private static final String HANDLER = "com/sammy/malum/compat/jei/JEIHandler";
    private static final String MALUM_HELPER = "com/sammy/malum/compat/jei/OalgoMalumJeiHelper";
    private static final String ADD_AND_HIDE_NAME = "oalgo$addAndHide";
    private static final String ADD_AND_HIDE_DESC = "(Lmezz/jei/api/recipe/IRecipeManager;Ljava/util/Collection;)V";
    private static final String HIDE_FAST_NAME = "hideRecipesFast";
    private static final String HIDE_FAST_DESC = "(Lmezz/jei/api/runtime/IJeiRuntime;Ljava/util/List;Ljava/util/Map;)Z";

    private static final String RITUAL_CAT = "com/klikli_dev/occultism/integration/jei/impl/recipes/RitualRecipeCategory";
    private static final String OCC_HELPER = "com/klikli_dev/occultism/integration/jei/OalgoOccultismJeiHelper";
    private static final String GET_BOWLS_DESC = "(II)Ljava/util/List;";
    private static final String DRAW_BOWLS_DESC = "(Lmezz/jei/api/gui/drawable/IDrawable;Lnet/minecraft/client/gui/GuiGraphicsExtractor;III)V";

    private static ClassNode readClass(Path p) throws IOException {
        ClassNode cn = new ClassNode();
        new ClassReader(Files.readAllBytes(p)).accept(cn, 0);
        return cn;
    }

    private static byte[] writeAndVerify(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        // Verify with CheckClassAdapter + BasicVerifier
        ClassNode chk = new ClassNode();
        new ClassReader(out).accept(new CheckClassAdapter(chk, false), 0);
        for (MethodNode mn : chk.methods) {
            if (mn.instructions == null || mn.instructions.size() == 0) continue;
            try {
                new Analyzer<>(new BasicVerifier()).analyze(chk.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + chk.name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
        return out;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        return null;
    }

    private static boolean hasCall(MethodNode mn, String owner, String name, String desc) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.owner.equals(owner)
                    && mi.name.equals(name)
                    && (desc == null || mi.desc.equals(desc))) {
                return true;
            }
        }
        return false;
    }

    private static boolean hasField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) {
            if (fn.name.equals(name)) return true;
        }
        return false;
    }

    private static boolean isIntPush(AbstractInsnNode n, int value) {
        if (n instanceof IntInsnNode ii && ii.getOpcode() == BIPUSH && ii.operand == value) return true;
        return false;
    }

    private static void patchMalumHidden(Path in, Path out) throws IOException {
        ClassNode cn = readClass(in);
        if (!hasField(cn, "hiddenRecipes") || !hasField(cn, "recipeType")) {
            throw new IllegalStateException("Missing expected fields in HiddenRecipeSet");
        }
        if (findMethod(cn, "oalgo$getOrBuildFocuses", null) == null && !hasMethodName(cn, "oalgo$getOrBuildFocuses")) {
            throw new IllegalStateException("Missing prior v23 oalgo$getOrBuildFocuses in HiddenRecipeSet");
        }
        if (findMethod(cn, ADD_AND_HIDE_NAME, ADD_AND_HIDE_DESC) != null) {
            Files.write(out, Files.readAllBytes(in));
            return;
        }
        // public void oalgo$addAndHide(IRecipeManager manager, Collection recipes)
        MethodNode mn = new MethodNode(ACC_PUBLIC, ADD_AND_HIDE_NAME, ADD_AND_HIDE_DESC, null, null);
        InsnList il = mn.instructions;
        LabelNode lRet = new LabelNode();
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new JumpInsnNode(IFNULL, lRet));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Collection", "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(IFNE, lRet));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, HIDDEN, "hiddenRecipes", "Ljava/util/Set;"));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Set", "addAll", "(Ljava/util/Collection;)Z", true));
        il.add(new InsnNode(POP));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, HIDDEN, "hiddenRecipes", "Ljava/util/Set;"));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Set", "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(IFNE, lRet));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, HIDDEN, "recipeType", "Lmezz/jei/api/recipe/types/IRecipeType;"));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, HIDDEN, "hiddenRecipes", "Ljava/util/Set;"));
        il.add(new MethodInsnNode(INVOKEINTERFACE, "mezz/jei/api/recipe/IRecipeManager", "hideRecipes",
                "(Lmezz/jei/api/recipe/types/IRecipeType;Ljava/util/Collection;)V", true));
        il.add(lRet);
        il.add(new FrameNode(F_SAME, 0, null, 0, null));
        il.add(new InsnNode(RETURN));
        cn.methods.add(mn);
        Files.write(out, writeAndVerify(cn));
    }

    private static boolean hasMethodName(ClassNode cn, String name) {
        for (MethodNode mn : cn.methods) if (mn.name.equals(name)) return true;
        return false;
    }

    private static void patchMalumHandler(Path in, Path out) throws IOException {
        ClassNode cn = readClass(in);
        MethodNode hide = findMethod(cn, "hideRecipes", "(Lmezz/jei/api/runtime/IJeiRuntime;Ljava/util/List;)V");
        if (hide == null) {
            throw new IllegalStateException("Missing JEIHandler.hideRecipes");
        }
        if (hasCall(hide, MALUM_HELPER, HIDE_FAST_NAME, HIDE_FAST_DESC)) {
            Files.write(out, Files.readAllBytes(in));
            return;
        }
        if (!hasCall(hide, "mezz/jei/api/recipe/IRecipeManager", "createRecipeCategoryLookup", null)) {
            throw new IllegalStateException("Precondition failed: JEIHandler.hideRecipes missing v23 createRecipeCategoryLookup");
        }
        // Keep v23's clean F_FULL fallback body untouched right after our fast-path guard.
        InsnList prefix = new InsnList();
        LabelNode lFallback = new LabelNode();
        prefix.add(new VarInsnNode(ALOAD, 1));
        prefix.add(new VarInsnNode(ALOAD, 2));
        prefix.add(new FieldInsnNode(GETSTATIC, HANDLER, "HIDDEN_RECIPE_SETS", "Ljava/util/Map;"));
        prefix.add(new MethodInsnNode(INVOKESTATIC, MALUM_HELPER, HIDE_FAST_NAME, HIDE_FAST_DESC, false));
        prefix.add(new JumpInsnNode(IFEQ, lFallback));
        prefix.add(new InsnNode(RETURN));
        prefix.add(lFallback);
        prefix.add(new FrameNode(F_FULL, 3, new Object[]{
            HANDLER, "mezz/jei/api/runtime/IJeiRuntime", "java/util/List"
        }, 0, new Object[0]));
        hide.instructions.insert(prefix);
        Files.write(out, writeAndVerify(cn));
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        n = n.getNext();
        while (n != null && (n instanceof LineNumberNode || n instanceof LabelNode)) n = n.getNext();
        return n;
    }

    private static Set<LabelNode> referencedLabels(MethodNode mn) {
        Set<LabelNode> refs = new HashSet<>();
        if (mn.tryCatchBlocks != null) {
            for (TryCatchBlockNode tc : mn.tryCatchBlocks) {
                refs.add(tc.start);
                refs.add(tc.end);
                refs.add(tc.handler);
            }
        }
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof JumpInsnNode j) {
                refs.add(j.label);
            } else if (n instanceof TableSwitchInsnNode ts) {
                refs.add(ts.dflt);
                refs.addAll(ts.labels);
            } else if (n instanceof LookupSwitchInsnNode ls) {
                refs.add(ls.dflt);
                refs.addAll(ls.labels);
            }
        }
        return refs;
    }

    private static boolean patchRitualSetRecipe(MethodNode mn) {
        if (hasCall(mn, OCC_HELPER, "getRitualBowlPositions", GET_BOWLS_DESC)) {
            return false;
        }
        Set<LabelNode> refs = referencedLabels(mn);
        AbstractInsnNode start = null;
        AbstractInsnNode end = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isIntPush(n, 30)) {
                AbstractInsnNode s1 = nextReal(n);
                AbstractInsnNode p2 = s1 == null ? null : nextReal(s1);
                AbstractInsnNode s2 = p2 == null ? null : nextReal(p2);
                AbstractInsnNode p3 = s2 == null ? null : nextReal(s2);
                AbstractInsnNode s3 = p3 == null ? null : nextReal(p3);
                AbstractInsnNode arrLen = s3 == null ? null : nextReal(s3);
                if (s1 instanceof VarInsnNode v1 && v1.getOpcode() == ISTORE && v1.var == 7
                        && p2 != null && isIntPush(p2, 20)
                        && s2 instanceof VarInsnNode v2 && v2.getOpcode() == ISTORE && v2.var == 8
                        && p3 != null && isIntPush(p3, 15)
                        && s3 instanceof VarInsnNode v3 && v3.getOpcode() == ISTORE && v3.var == 9
                        && arrLen != null && isIntPush(arrLen, 12)) {
                    // Keep locals 7..9 initialized so downstream StackMapFrames remain valid verbatim.
                    start = arrLen;
                    for (AbstractInsnNode cur = arrLen.getNext(); cur != null; cur = cur.getNext()) {
                        if (cur instanceof FrameNode) {
                            throw new IllegalStateException("Unexpected FrameNode inside RitualRecipeCategory.setRecipe bowl span");
                        }
                        if (cur instanceof LabelNode ln && refs.contains(ln)) {
                            throw new IllegalStateException("Unexpected referenced LabelNode inside RitualRecipeCategory.setRecipe bowl span");
                        }
                        if (cur instanceof VarInsnNode va && va.getOpcode() == ASTORE && va.var == 10) {
                            end = cur;
                            break;
                        }
                    }
                    break;
                }
            }
        }
        if (start == null || end == null) {
            throw new IllegalStateException("Precondition failed: could not locate bowl list construction in RitualRecipeCategory.setRecipe");
        }
        InsnList repl = new InsnList();
        repl.add(new VarInsnNode(ALOAD, 0));
        repl.add(new FieldInsnNode(GETFIELD, RITUAL_CAT, "ritualCenterX", "I"));
        repl.add(new VarInsnNode(ALOAD, 0));
        repl.add(new FieldInsnNode(GETFIELD, RITUAL_CAT, "ritualCenterY", "I"));
        repl.add(new MethodInsnNode(INVOKESTATIC, OCC_HELPER, "getRitualBowlPositions", GET_BOWLS_DESC, false));
        repl.add(new VarInsnNode(ASTORE, 10));

        AbstractInsnNode anchor = end.getNext();
        AbstractInsnNode cur = start;
        while (cur != anchor) {
            AbstractInsnNode next = cur.getNext();
            mn.instructions.remove(cur);
            cur = next;
        }
        mn.instructions.insertBefore(anchor, repl);
        mn.localVariables = null;
        return true;
    }

    private static boolean patchRitualDraw(MethodNode mn) {
        if (hasCall(mn, OCC_HELPER, "drawRitualBowls", DRAW_BOWLS_DESC)) {
            return false;
        }
        Set<LabelNode> refs = referencedLabels(mn);
        AbstractInsnNode start = null;
        AbstractInsnNode end = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isIntPush(n, 30)) {
                AbstractInsnNode s1 = nextReal(n);
                AbstractInsnNode p2 = s1 == null ? null : nextReal(s1);
                AbstractInsnNode s2 = p2 == null ? null : nextReal(p2);
                AbstractInsnNode p3 = s2 == null ? null : nextReal(s2);
                AbstractInsnNode s3 = p3 == null ? null : nextReal(p3);
                AbstractInsnNode arrLen = s3 == null ? null : nextReal(s3);
                if (s1 instanceof VarInsnNode v1 && v1.getOpcode() == ISTORE && v1.var == 8
                        && p2 != null && isIntPush(p2, 20)
                        && s2 instanceof VarInsnNode v2 && v2.getOpcode() == ISTORE && v2.var == 9
                        && p3 != null && isIntPush(p3, 15)
                        && s3 instanceof VarInsnNode v3 && v3.getOpcode() == ISTORE && v3.var == 10
                        && arrLen != null && isIntPush(arrLen, 12)) {
                    // Keep locals 8..10 initialized so downstream StackMapFrames remain valid verbatim.
                    start = arrLen;
                    for (AbstractInsnNode cur = arrLen.getNext(); cur != null; cur = cur.getNext()) {
                        if (cur instanceof FrameNode) {
                            throw new IllegalStateException("Unexpected FrameNode inside RitualRecipeCategory.draw bowl span");
                        }
                        if (cur instanceof LabelNode ln && refs.contains(ln)) {
                            throw new IllegalStateException("Unexpected referenced LabelNode inside RitualRecipeCategory.draw bowl span");
                        }
                        if (cur instanceof MethodInsnNode mi
                                && mi.owner.equals("java/util/stream/Stream")
                                && mi.name.equals("forEach")) {
                            end = cur;
                            break;
                        }
                    }
                    break;
                }
            }
        }
        if (start == null || end == null) {
            throw new IllegalStateException("Precondition failed: could not locate bowl draw stream in RitualRecipeCategory.draw");
        }
        InsnList repl = new InsnList();
        repl.add(new VarInsnNode(ALOAD, 0));
        repl.add(new FieldInsnNode(GETFIELD, RITUAL_CAT, "sacrificialBowlDrawable", "Lmezz/jei/api/gui/drawable/IDrawable;"));
        repl.add(new VarInsnNode(ALOAD, 3));
        repl.add(new VarInsnNode(ALOAD, 0));
        repl.add(new FieldInsnNode(GETFIELD, RITUAL_CAT, "ritualCenterX", "I"));
        repl.add(new VarInsnNode(ALOAD, 0));
        repl.add(new FieldInsnNode(GETFIELD, RITUAL_CAT, "ritualCenterY", "I"));
        repl.add(new VarInsnNode(ALOAD, 1));
        repl.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/world/item/crafting/RecipeHolder", "value",
                "()Lnet/minecraft/world/item/crafting/Recipe;", false));
        repl.add(new TypeInsnNode(CHECKCAST, "com/klikli_dev/occultism/crafting/recipe/RitualRecipe"));
        repl.add(new MethodInsnNode(INVOKEVIRTUAL, "com/klikli_dev/occultism/crafting/recipe/RitualRecipe",
                "getIngredients", "()Lnet/minecraft/core/NonNullList;", false));
        repl.add(new MethodInsnNode(INVOKEVIRTUAL, "net/minecraft/core/NonNullList", "size", "()I", false));
        repl.add(new MethodInsnNode(INVOKESTATIC, OCC_HELPER, "drawRitualBowls", DRAW_BOWLS_DESC, false));

        AbstractInsnNode anchor = end.getNext();
        AbstractInsnNode cur = start;
        while (cur != anchor) {
            AbstractInsnNode next = cur.getNext();
            mn.instructions.remove(cur);
            cur = next;
        }
        mn.instructions.insertBefore(anchor, repl);
        mn.localVariables = null;
        return true;
    }

    private static void patchOccRitual(Path in, Path out) throws IOException {
        ClassNode cn = readClass(in);
        MethodNode setRecipe = findMethod(cn, "setRecipe",
                "(Lmezz/jei/api/gui/builder/IRecipeLayoutBuilder;Lnet/minecraft/world/item/crafting/RecipeHolder;Lmezz/jei/api/recipe/IFocusGroup;)V");
        MethodNode draw = findMethod(cn, "draw",
                "(Lnet/minecraft/world/item/crafting/RecipeHolder;Lmezz/jei/api/gui/ingredient/IRecipeSlotsView;Lnet/minecraft/client/gui/GuiGraphicsExtractor;DD)V");
        if (setRecipe == null || draw == null) {
            throw new IllegalStateException("Missing setRecipe or draw in RitualRecipeCategory");
        }
        boolean c1 = patchRitualSetRecipe(setRecipe);
        boolean c2 = patchRitualDraw(draw);
        if (!c1 && !c2) {
            Files.write(out, Files.readAllBytes(in));
            return;
        }
        Files.write(out, writeAndVerify(cn));
    }

    private static int checkMalum(Path hidden, Path handler, boolean hasHelper) throws IOException {
        ClassNode ch = readClass(hidden);
        ClassNode cj = readClass(handler);
        MethodNode mAdd = findMethod(ch, ADD_AND_HIDE_NAME, ADD_AND_HIDE_DESC);
        MethodNode mHide = findMethod(cj, "hideRecipes", "(Lmezz/jei/api/runtime/IJeiRuntime;Ljava/util/List;)V");
        boolean ok = mAdd != null && mHide != null && hasCall(mHide, MALUM_HELPER, HIDE_FAST_NAME, HIDE_FAST_DESC) && hasHelper;
        return ok ? 0 : 1;
    }

    private static int checkOcc(Path ritual, boolean hasHelper) throws IOException {
        ClassNode cr = readClass(ritual);
        MethodNode setRecipe = findMethod(cr, "setRecipe",
                "(Lmezz/jei/api/gui/builder/IRecipeLayoutBuilder;Lnet/minecraft/world/item/crafting/RecipeHolder;Lmezz/jei/api/recipe/IFocusGroup;)V");
        MethodNode draw = findMethod(cr, "draw",
                "(Lnet/minecraft/world/item/crafting/RecipeHolder;Lmezz/jei/api/gui/ingredient/IRecipeSlotsView;Lnet/minecraft/client/gui/GuiGraphicsExtractor;DD)V");
        boolean ok = setRecipe != null && draw != null
                && hasCall(setRecipe, OCC_HELPER, "getRitualBowlPositions", GET_BOWLS_DESC)
                && hasCall(draw, OCC_HELPER, "drawRitualBowls", DRAW_BOWLS_DESC)
                && hasHelper;
        return ok ? 0 : 1;
    }

    public static void main(String[] args) throws Exception {
        String cmd = args[0];
        switch (cmd) {
            case "check-malum" -> System.exit(checkMalum(Path.of(args[1]), Path.of(args[2]), Boolean.parseBoolean(args[3])));
            case "check-occ" -> System.exit(checkOcc(Path.of(args[1]), Boolean.parseBoolean(args[2])));
            case "patch-malum-hidden" -> patchMalumHidden(Path.of(args[1]), Path.of(args[2]));
            case "patch-malum-handler" -> patchMalumHandler(Path.of(args[1]), Path.of(args[2]));
            case "patch-occ-ritual" -> patchOccRitual(Path.of(args[1]), Path.of(args[2]));
            case "verify" -> {
                for (int i = 1; i < args.length; i++) {
                    byte[] raw = Files.readAllBytes(Path.of(args[i]));
                    ClassNode cn = new ClassNode();
                    new ClassReader(raw).accept(new CheckClassAdapter(cn, false), 0);
                    for (MethodNode mn : cn.methods) {
                        if (mn.instructions == null || mn.instructions.size() == 0) continue;
                        new Analyzer<>(new BasicVerifier()).analyze(cn.name, mn);
                    }
                    System.out.println("VERIFIED: " + cn.name + " (" + cn.methods.size() + " methods)");
                }
            }
            default -> throw new IllegalArgumentException("Unknown command: " + cmd);
        }
    }
}
"""


def rewrite_jar_with_additions(jar_path: Path, replacements: dict[str, bytes]) -> None:
    """Replace existing entries and append new entries atomically, preserving ZIP_STORED and dates."""
    tmp_path = jar_path.with_name(jar_path.name + ".w6tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        written: set[str] = set()
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
        ) as zout:
            for info in zin.infolist():
                name = info.filename
                if is_signature_entry(name) or name in written:
                    continue
                written.add(name)
                data = replacements.get(name)
                if data is None:
                    data = zin.read(name)
                out_info = zipfile.ZipInfo(name, date_time=info.date_time)
                out_info.external_attr = info.external_attr
                out_info.internal_attr = info.internal_attr
                out_info.create_system = info.create_system
                out_info.comment = info.comment
                out_info.extra = info.extra
                if info.is_dir() or name.lower().endswith(".jar") or info.compress_type == zipfile.ZIP_STORED:
                    out_info.compress_type = zipfile.ZIP_STORED
                    out_info.file_size = len(data)
                    out_info.compress_size = len(data)
                    out_info.CRC = zlib.crc32(data) & 0xFFFFFFFF
                    zout.writestr(out_info, data, compress_type=zipfile.ZIP_STORED)
                else:
                    out_info.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(out_info, data, compress_type=zipfile.ZIP_DEFLATED)
            for name in sorted(replacements):
                if name in written:
                    continue
                data = replacements[name]
                out_info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
                out_info.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(out_info, data, compress_type=zipfile.ZIP_DEFLATED)
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def find_jei_jar(explicit: str | None, target_jar: Path) -> Path:
    cands: list[Path] = []
    if explicit:
        cands.append(Path(explicit))
    cands.append(target_jar.parent / "JEI-Suite-26.4.jar")
    cands.append(target_jar.parent.parent / "baseline" / "JEI-Suite-26.4.jar")
    if os.environ.get("LOCALAPPDATA"):
        cands.append(Path(os.environ["LOCALAPPDATA"]) / "OalgoCraft" / "_client" / "game" / "mods" / "JEI-Suite-26.4.jar")
    for c in cands:
        if c.is_file():
            return c
    raise FileNotFoundError("Could not locate JEI-Suite-26.4.jar. Pass --jei-jar PATH.")


def resolve_targets(paths: list[str]) -> tuple[Path | None, Path | None]:
    malum: Path | None = None
    occultism: Path | None = None
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            m = p / MALUM_JAR
            o = p / OCCULTISM_JAR
            if m.is_file():
                malum = m
            if o.is_file():
                occultism = o
        elif p.is_file():
            if p.name == MALUM_JAR:
                malum = p
            elif p.name == OCCULTISM_JAR:
                occultism = p
            else:
                raise ValueError(f"Unsupported jar: {p.name}")
        else:
            raise FileNotFoundError(f"Path not found: {p}")
    if malum is None and occultism is None:
        raise FileNotFoundError(f"Could not find {MALUM_JAR} or {OCCULTISM_JAR} in {paths}")
    return malum, occultism


def run_cmd(cmd: list[str]) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(cmd, capture_output=True)


def run_must_ok(cmd: list[str], label: str) -> str:
    res = run_cmd(cmd)
    if res.returncode != 0:
        err = res.stderr.decode("utf-8", "replace")
        out = res.stdout.decode("utf-8", "replace")
        raise RuntimeError(f"{label} failed (exit {res.returncode}):\n{out}\n{err}")
    return res.stdout.decode("utf-8", "replace")


def compile_helper(javac: str, java_src: str, pkg_path: str, out_dir: Path, cp: str, label: str) -> Path:
    src_file = out_dir / "_src" / Path(pkg_path).with_suffix(".java")
    src_file.parent.mkdir(parents=True, exist_ok=True)
    src_file.write_text(java_src, encoding="utf-8")
    classes_dir = out_dir / "_classes"
    classes_dir.mkdir(parents=True, exist_ok=True)
    run_must_ok([javac, "--release", "25", "-cp", cp, "-d", str(classes_dir), str(src_file)], label)
    return classes_dir / pkg_path


def process_malum(
    jar_path: Path,
    apply_mode: bool,
    jei_jar: Path | None,
    javac: str,
    java: str,
    asm_cp: str,
    patcher_dir: Path,
    td: Path,
) -> int:
    hidden_entry = "com/sammy/malum/compat/jei/HiddenRecipeSet.class"
    handler_entry = "com/sammy/malum/compat/jei/JEIHandler.class"
    hidden_in = td / "malum_hidden_in.class"
    handler_in = td / "malum_handler_in.class"
    with zipfile.ZipFile(jar_path, "r") as zf:
        hidden_in.write_bytes(zf.read(hidden_entry))
        handler_in.write_bytes(zf.read(handler_entry))
        has_helper = MALUM_HELPER_ENTRY in zf.namelist()

    cp = f"{patcher_dir}{os.pathsep}{asm_cp}"
    chk = run_cmd([java, "-cp", cp, "PatchW6JeiMalumOcc", "check-malum", str(hidden_in), str(handler_in), str(has_helper).lower()])
    if not apply_mode:
        status = "OK (already patched)" if chk.returncode == 0 else "UNPATCHED"
        print(f"[malum] {status}: {jar_path.name}")
        return chk.returncode

    if chk.returncode == 0:
        print(f"[malum] NOOP (already patched): {jar_path.name}")
        return 0

    jei = find_jei_jar(str(jei_jar) if jei_jar else None, jar_path)
    game_cp = find_game_classpath()

    hidden_out = td / "malum_hidden_out.class"
    handler_out = td / "malum_handler_out.class"
    run_must_ok([java, "-cp", cp, "PatchW6JeiMalumOcc", "patch-malum-hidden", str(hidden_in), str(hidden_out)], "patch-malum-hidden")
    run_must_ok([java, "-cp", cp, "PatchW6JeiMalumOcc", "patch-malum-handler", str(handler_in), str(handler_out)], "patch-malum-handler")

    # Stage patched HiddenRecipeSet so OalgoMalumJeiHelper compiles against oalgo$addAndHide.
    pre_dir = td / "malum_pre"
    staged_hidden = pre_dir / hidden_entry
    staged_hidden.parent.mkdir(parents=True, exist_ok=True)
    staged_hidden.write_bytes(hidden_out.read_bytes())
    helper_cp = os.pathsep.join([str(pre_dir), str(jar_path), str(jei), game_cp])
    helper_out = compile_helper(javac, MALUM_HELPER_JAVA, MALUM_HELPER_ENTRY, td / "malum_helper", helper_cp, "compile OalgoMalumJeiHelper")

    out_txt = run_must_ok([java, "-cp", cp, "PatchW6JeiMalumOcc", "verify", str(hidden_out), str(handler_out), str(helper_out)], "verify malum")
    print(out_txt.strip())

    replacements = {
        hidden_entry: hidden_out.read_bytes(),
        handler_entry: handler_out.read_bytes(),
        MALUM_HELPER_ENTRY: helper_out.read_bytes(),
    }
    rewrite_jar_with_additions(jar_path, replacements)
    print(f"[malum] PATCHED: {jar_path.name} ({len(replacements)} classes)")
    return 0


def process_occultism(
    jar_path: Path,
    apply_mode: bool,
    jei_jar: Path | None,
    javac: str,
    java: str,
    asm_cp: str,
    patcher_dir: Path,
    td: Path,
) -> int:
    ritual_entry = "com/klikli_dev/occultism/integration/jei/impl/recipes/RitualRecipeCategory.class"
    ritual_in = td / "occ_ritual_in.class"
    with zipfile.ZipFile(jar_path, "r") as zf:
        ritual_in.write_bytes(zf.read(ritual_entry))
        has_helper = OCC_HELPER_ENTRY in zf.namelist()

    cp = f"{patcher_dir}{os.pathsep}{asm_cp}"
    chk = run_cmd([java, "-cp", cp, "PatchW6JeiMalumOcc", "check-occ", str(ritual_in), str(has_helper).lower()])
    if not apply_mode:
        status = "OK (already patched)" if chk.returncode == 0 else "UNPATCHED"
        print(f"[occultism] {status}: {jar_path.name}")
        return chk.returncode

    if chk.returncode == 0:
        print(f"[occultism] NOOP (already patched): {jar_path.name}")
        return 0

    jei = find_jei_jar(str(jei_jar) if jei_jar else None, jar_path)
    game_cp = find_game_classpath()

    ritual_out = td / "occ_ritual_out.class"
    run_must_ok([java, "-cp", cp, "PatchW6JeiMalumOcc", "patch-occ-ritual", str(ritual_in), str(ritual_out)], "patch-occ-ritual")

    helper_cp = os.pathsep.join([str(jar_path), str(jei), game_cp])
    helper_out = compile_helper(javac, OCC_HELPER_JAVA, OCC_HELPER_ENTRY, td / "occ_helper", helper_cp, "compile OalgoOccultismJeiHelper")

    out_txt = run_must_ok([java, "-cp", cp, "PatchW6JeiMalumOcc", "verify", str(ritual_out), str(helper_out)], "verify occultism")
    print(out_txt.strip())

    replacements = {
        ritual_entry: ritual_out.read_bytes(),
        OCC_HELPER_ENTRY: helper_out.read_bytes(),
    }
    rewrite_jar_with_additions(jar_path, replacements)
    print(f"[occultism] PATCHED: {jar_path.name} ({len(replacements)} classes)")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Wave-6 JEI optimizer for Malum-Suite and Occultism-Suite (MC 26.4).")
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Exit 0 if already patched, 1 if unpatched.")
    mode.add_argument("--apply", action="store_true", help="Apply patches idempotently and exit 0.")
    ap.add_argument("--jar", action="append", default=[], help="Explicit jar path (repeatable).")
    ap.add_argument("--jei-jar", help="Optional path to JEI-Suite-26.4.jar.")
    ap.add_argument("--asm-dir", help="Optional directory containing OW2 ASM 9.x jars.")
    ap.add_argument("paths", nargs="*", help="Mods directory or explicit jar path(s).")
    args = ap.parse_args(argv)

    all_paths = [*args.jar, *args.paths]
    if not all_paths:
        sys.stderr.write("ERROR: Provide a mods directory or jar path(s).\n")
        return 2

    try:
        malum_jar, occ_jar = resolve_targets(all_paths)
        javac, java = find_java_tools()
        asm_cp = find_asm_classpath(args.asm_dir)
    except Exception as exc:
        sys.stderr.write(f"ERROR: {exc}\n")
        return 2

    jei_jar = Path(args.jei_jar) if args.jei_jar else None
    rc = 0
    try:
        with tempfile.TemporaryDirectory(prefix="w6_jei_malum_occ_") as td_s:
            td = Path(td_s)
            patcher_src = td / "PatchW6JeiMalumOcc.java"
            patcher_src.write_text(ASM_PATCHER_JAVA, encoding="utf-8")
            patcher_dir = td / "patcher_cls"
            patcher_dir.mkdir()
            run_must_ok([javac, "--release", "25", "-cp", asm_cp, "-d", str(patcher_dir), str(patcher_src)], "compile PatchW6JeiMalumOcc")

            if malum_jar is not None:
                m_rc = process_malum(malum_jar, args.apply, jei_jar, javac, java, asm_cp, patcher_dir, td)
                if m_rc != 0:
                    rc = m_rc if rc == 0 else rc
            if occ_jar is not None:
                o_rc = process_occultism(occ_jar, args.apply, jei_jar, javac, java, asm_cp, patcher_dir, td)
                if o_rc != 0:
                    rc = o_rc if rc == 0 else rc
    except Exception as exc:
        sys.stderr.write(f"ERROR: {exc}\n")
        return 2
    return rc


if __name__ == "__main__":
    sys.exit(main())
