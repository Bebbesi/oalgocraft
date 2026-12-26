#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Wave-6 Food/Decor/Quark fixes.

Targets (3 JARs):
  1. Quark-Suite-26.4.jar :: org/violetmoon/quark/integration/jei/QuarkJeiPlugin.class
     Fixes the ~395-398 ms synchronous Render-thread hitch during JEI startup/reload
     (`Sending Runtime: quark:quark took 397.7 milliseconds` in client logs):
       - Previously, `onRuntimeAvailable` called `hideAnvilRepairRecipes(IRecipeManager)`,
         which iterated `manager.createRecipeLookup(RecipeTypes.ANVIL).get()` without
         `limitFocus` or `includeHidden()`. That forced JEI to scan every anvil recipe in
         the pack and evaluate `isRecipeVisible` (`FocusLink` + `IIngredientVisibility`)
         for every ingredient slot on the Render thread, even though `DiamondRepairModule`
         normally modifies only 9 items (and `unrepairableItems` is empty).
       - Fix: Route `onRuntimeAvailable` to `oalgo$hideAnvilRepairRecipes(IJeiRuntime)`,
         which returns immediately when no target items are configured, collects unique
         non-AIR target `Item`s from `DiamondRepairModule.repairChanges` and
         `unrepairableItems`, builds `INPUT` focuses via `IFocusFactory` whenever none of
         the target items have JEI subtype interpreters (`IIngredientHelper.hasSubtypes`),
         queries `createRecipeLookup(RecipeTypes.ANVIL).includeHidden()` (with
         `.limitFocus(focuses)` when no target has subtypes), filters with the exact same
         `DiamondRepairModule` + `Repairable.isValidRepairItem` predicate (without per-recipe
         stream allocations), and only calls `hideRecipes` when the hidden list is non-empty.
         The original `hideAnvilRepairRecipes(IRecipeManager)` method is left untouched.

  2. LetsDo-Suite-26.4.jar :: net/satisfy/meadow/client/renderer/block/WoodcutterRenderer.class
     Fixes the missing (purple-black checkerboard) axe blade texture on the Meadow Woodcutter
     in MC 26.4:
       - `SpriteSourceList.load` for `AtlasIds.BLOCKS` (`minecraft:blocks`) reads only
         `assets/minecraft/atlases/blocks.json`, ignoring Meadow's misplaced
         `assets/meadow/atlases/blocks.json`.
       - `WoodcutterRenderer.lambda$submit$0` requested `meadow:item/woodcutter_axe` from
         `AtlasIds.BLOCKS` while rendering on `TextureAtlas.LOCATION_BLOCKS`.
       - `assets/meadow/textures/block/woodcutter_axe.png` is byte-for-byte identical (416 B)
         to `assets/meadow/textures/item/woodcutter_axe.png` and is stitched automatically onto
         `AtlasIds.BLOCKS` by vanilla's `block/` directory source.
       - Fix: Replace LDC `"item/woodcutter_axe"` with `"block/woodcutter_axe"` in
         `WoodcutterRenderer.lambda$submit$0`.

  3. Supplementaries-Suite-26.4.jar :: data/spelunkery/worldgen/placed_feature/*.json (5 files)
     Fixes dedicated-server `Detected setBlock in a far chunk` errors during worldgen
     (e.g. `spelunkery:diamond_ore_lava` hitting `chunkX+2`):
       - MC 26.4 bytecode confirms both `InSquarePlacement.modify` and
         `CountOnEveryLayerPlacement.modify` add `random.nextInt(16)` to `origin.x/z`.
         Combining both shifts X/Z by up to `+30` blocks (plus feature radius up to `+34`,
         exceeding the writeable `chunkX+1` chunk halo).
       - Removes the redundant `minecraft:in_square` modifier from the 5 Spelunkery placed
         features that combine `minecraft:in_square` with `minecraft:count_on_every_layer`:
         `diamond_ore_lava.json`, `large_coal_vein.json`, `large_lapis_vein.json`,
         `ore_aquifer.json`, and `sulfur_patch.json`.
         (Matches the existing `kubejs/data/spelunkery/worldgen/placed_feature/ore_aquifer.json`
         fix.)

Uses OW2 ASM 9.x `ClassReader.EXPAND_FRAMES` + `ClassWriter.COMPUTE_MAXS` (never
`COMPUTE_FRAMES`), explicit `Opcodes.F_FULL` frames, `CheckClassAdapter`, `BasicVerifier`,
fixed ZIP timestamps, `ZIP_STORED` preservation on nested JARs, and atomic replacement.

Usage:
  py port/tools/patch_w6_food_deco_26_4.py --check <mods_dir_or_jar>...
  py port/tools/patch_w6_food_deco_26_4.py --apply <mods_dir_or_jar>...
  py port/tools/patch_w6_food_deco_26_4.py --self-test <mods_dir_or_jar>...

Exit codes:
  0  patched / already patched / self-test passed
  1  unpatched (--check)
  2  error / missing target / invalid jar
"""
from __future__ import annotations

import argparse
import json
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

QUARK_JAR = "Quark-Suite-26.4.jar"
LETSDO_JAR = "LetsDo-Suite-26.4.jar"
SUPP_JAR = "Supplementaries-Suite-26.4.jar"
QUARK_TARGET = "org/violetmoon/quark/integration/jei/QuarkJeiPlugin.class"
LETSDO_TARGET = "net/satisfy/meadow/client/renderer/block/WoodcutterRenderer.class"
SPELUNKERY_PLACED_FEATURES = (
    "data/spelunkery/worldgen/placed_feature/diamond_ore_lava.json",
    "data/spelunkery/worldgen/placed_feature/large_coal_vein.json",
    "data/spelunkery/worldgen/placed_feature/large_lapis_vein.json",
    "data/spelunkery/worldgen/placed_feature/ore_aquifer.json",
    "data/spelunkery/worldgen/placed_feature/sulfur_patch.json",
)
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

JAVA_PATCHER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public final class PatchW6FoodDeco {
    static final String MARKER = "oalgo$W6FoodDeco";

    static final String QUARK_CLS = "org/violetmoon/quark/integration/jei/QuarkJeiPlugin";
    static final String DIAMOND_REPAIR = "org/violetmoon/quark/content/tweaks/module/DiamondRepairModule";
    static final String JEI_RUNTIME = "mezz/jei/api/runtime/IJeiRuntime";
    static final String JEI_HELPERS = "mezz/jei/api/helpers/IJeiHelpers";
    static final String FOCUS_FACTORY = "mezz/jei/api/recipe/IFocusFactory";
    static final String FOCUS_GROUP = "mezz/jei/api/recipe/IFocusGroup";
    static final String FOCUS = "mezz/jei/api/recipe/IFocus";
    static final String ING_MGR = "mezz/jei/api/runtime/IIngredientManager";
    static final String ING_HELPER = "mezz/jei/api/ingredients/IIngredientHelper";
    static final String ING_TYPE = "mezz/jei/api/ingredients/IIngredientType";
    static final String ING_TYPE_SUB = "mezz/jei/api/ingredients/IIngredientTypeWithSubtypes";
    static final String VANILLA_TYPES = "mezz/jei/api/constants/VanillaTypes";
    static final String ROLE = "mezz/jei/api/recipe/RecipeIngredientRole";
    static final String RECIPE_TYPES = "mezz/jei/api/constants/RecipeTypes";
    static final String RECIPE_TYPE = "mezz/jei/api/recipe/types/IRecipeType";
    static final String RECIPE_MGR = "mezz/jei/api/recipe/IRecipeManager";
    static final String RECIPE_LOOKUP = "mezz/jei/api/recipe/IRecipeLookup";
    static final String ANVIL_RECIPE = "mezz/jei/api/recipe/vanilla/IJeiAnvilRecipe";
    static final String ITEM = "net/minecraft/world/item/Item";
    static final String ITEMS = "net/minecraft/world/item/Items";
    static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";
    static final String ITEM_LIKE = "net/minecraft/world/level/ItemLike";
    static final String DATA_COMPONENTS = "net/minecraft/core/component/DataComponents";
    static final String DATA_COMP_TYPE = "net/minecraft/core/component/DataComponentType";
    static final String REPAIRABLE = "net/minecraft/world/item/enchantment/Repairable";
    static final String MULTIMAP = "com/google/common/collect/Multimap";

    static final String WOODCUTTER_CLS = "net/satisfy/meadow/client/renderer/block/WoodcutterRenderer";

    static boolean hasMarker(ClassNode cn) {
        for (FieldNode f : cn.fields) {
            if (MARKER.equals(f.name) && "Z".equals(f.desc)) return true;
        }
        return false;
    }

    static void addMarker(ClassNode cn) {
        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
            MARKER, "Z", null, Boolean.TRUE));
    }

    static MethodNode reqMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) return m;
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    static void verifyClass(byte[] bytes, String label) {
        ClassNode vn = new ClassNode();
        new ClassReader(bytes).accept(new CheckClassAdapter(vn, false), ClassReader.EXPAND_FRAMES);
        for (MethodNode mn : vn.methods) {
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            try {
                new Analyzer<>(new BasicVerifier()).analyze(vn.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed in " + label + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        n = n.getNext();
        while (n != null && (n instanceof LineNumberNode || n instanceof LabelNode || n instanceof FrameNode)) {
            n = n.getNext();
        }
        return n;
    }

    static byte[] patchQuark(byte[] raw) {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMarker(cn)) return null;

        MethodNode onRuntime = reqMethod(cn, "onRuntimeAvailable", "(L" + JEI_RUNTIME + ";)V");
        int replaced = 0;
        for (AbstractInsnNode n = onRuntime.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode v0 && v0.getOpcode() == Opcodes.ALOAD && v0.var == 0) {
                AbstractInsnNode n1 = nextReal(v0);
                AbstractInsnNode n2 = n1 != null ? nextReal(n1) : null;
                AbstractInsnNode n3 = n2 != null ? nextReal(n2) : null;
                if (n1 instanceof VarInsnNode v1 && v1.getOpcode() == Opcodes.ALOAD && v1.var == 1
                        && n2 instanceof MethodInsnNode getMgr
                        && getMgr.getOpcode() == Opcodes.INVOKEINTERFACE
                        && JEI_RUNTIME.equals(getMgr.owner)
                        && "getRecipeManager".equals(getMgr.name)
                        && ("()L" + RECIPE_MGR + ";").equals(getMgr.desc)
                        && n3 instanceof MethodInsnNode hide
                        && hide.getOpcode() == Opcodes.INVOKEVIRTUAL
                        && QUARK_CLS.equals(hide.owner)
                        && "hideAnvilRepairRecipes".equals(hide.name)
                        && ("(L" + RECIPE_MGR + ";)V").equals(hide.desc)) {
                    onRuntime.instructions.remove(v0);
                    onRuntime.instructions.remove(n2);
                    onRuntime.instructions.set(n3, new MethodInsnNode(
                        Opcodes.INVOKESTATIC, QUARK_CLS, "oalgo$hideAnvilRepairRecipes",
                        "(L" + JEI_RUNTIME + ";)V", false));
                    replaced++;
                    break;
                }
            }
        }
        if (replaced != 1) {
            throw new IllegalStateException("Expected 1 hideAnvilRepairRecipes call in QuarkJeiPlugin.onRuntimeAvailable, got " + replaced);
        }

        cn.methods.add(buildCollectRepairTargets());
        cn.methods.add(buildMatchesRepairRecipe());
        cn.methods.add(buildHideAnvilRepairRecipes());
        addMarker(cn);

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClass(out, QUARK_CLS);
        return out;
    }

    // private static synthetic Set<Item> oalgo$collectRepairTargets()
    static MethodNode buildCollectRepairTargets() {
        MethodNode m = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$collectRepairTargets", "()Ljava/util/Set;", null, null);
        InsnList il = m.instructions;
        // locals: 0=targets, 1=multimap/list, 2=it, 3=raw
        LabelNode lCheckUnrep = new LabelNode();
        LabelNode lLoop1 = new LabelNode();
        LabelNode lLoop2 = new LabelNode();
        LabelNode lDone = new LabelNode();

        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/LinkedHashSet"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/LinkedHashSet", "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 0));

        il.add(new FieldInsnNode(Opcodes.GETSTATIC, DIAMOND_REPAIR, "repairChanges", "L" + MULTIMAP + ";"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lCheckUnrep));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, MULTIMAP, "keySet", "()Ljava/util/Set;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));

        il.add(lLoop1);
        il.add(new FrameNode(Opcodes.F_FULL, 3,
            new Object[]{"java/util/Set", "java/lang/Object", "java/util/Iterator"}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lCheckUnrep));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, ITEM));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lLoop1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, ITEMS, "AIR", "L" + ITEM + ";"));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lLoop1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "add", "(Ljava/lang/Object;)Z", true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop1));

        il.add(lCheckUnrep);
        il.add(new FrameNode(Opcodes.F_FULL, 1,
            new Object[]{"java/util/Set"}, 0, new Object[]{}));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, DIAMOND_REPAIR, "unrepairableItems", "Ljava/util/List;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));

        il.add(lLoop2);
        il.add(new FrameNode(Opcodes.F_FULL, 3,
            new Object[]{"java/util/Set", "java/lang/Object", "java/util/Iterator"}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, ITEM));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lLoop2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, ITEMS, "AIR", "L" + ITEM + ";"));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lLoop2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "add", "(Ljava/lang/Object;)Z", true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop2));

        il.add(lDone);
        il.add(new FrameNode(Opcodes.F_FULL, 1,
            new Object[]{"java/util/Set"}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.ARETURN));
        return m;
    }

    // private static synthetic boolean oalgo$matchesRepairRecipe(IJeiAnvilRecipe recipe, Set<Item> targets)
    static MethodNode buildMatchesRepairRecipe() {
        MethodNode m = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$matchesRepairRecipe", "(L" + ANVIL_RECIPE + ";Ljava/util/Set;)Z", null, null);
        InsnList il = m.instructions;
        // locals: 0=recipe, 1=targets, 2=leftList/rightList, 3=it, 4=left(ItemStack), 5=repairable, 6=rightIt, 7=right
        LabelNode lRetFalse = new LabelNode();
        LabelNode lLeftLoop = new LabelNode();
        LabelNode lFoundLeft = new LabelNode();
        LabelNode lRightLoop = new LabelNode();

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRetFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ANVIL_RECIPE, "getLeftInputs", "()Ljava/util/List;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRetFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));

        il.add(lLeftLoop);
        il.add(new FrameNode(Opcodes.F_FULL, 4,
            new Object[]{ANVIL_RECIPE, "java/util/Set", "java/util/List", "java/util/Iterator"}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRetFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, ITEM_STACK));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lLeftLoop));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lLeftLoop));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "getItem", "()L" + ITEM + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "contains", "(Ljava/lang/Object;)Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lLeftLoop));

        il.add(lFoundLeft);
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, DATA_COMPONENTS, "REPAIRABLE", "L" + DATA_COMP_TYPE + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "get",
            "(L" + DATA_COMP_TYPE + ";)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, REPAIRABLE));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRetFalse));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ANVIL_RECIPE, "getRightInputs", "()Ljava/util/List;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRetFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));

        il.add(lRightLoop);
        il.add(new FrameNode(Opcodes.F_FULL, 7,
            new Object[]{ANVIL_RECIPE, "java/util/Set", "java/util/List", "java/util/Iterator",
                ITEM_STACK, REPAIRABLE, "java/util/Iterator"},
            0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRetFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, ITEM_STACK));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRightLoop));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, REPAIRABLE, "isValidRepairItem",
            "(L" + ITEM_STACK + ";)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRightLoop));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(lRetFalse);
        il.add(new FrameNode(Opcodes.F_FULL, 2,
            new Object[]{ANVIL_RECIPE, "java/util/Set"}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        return m;
    }

    // private static synthetic void oalgo$hideAnvilRepairRecipes(IJeiRuntime runtime)
    static MethodNode buildHideAnvilRepairRecipes() {
        MethodNode m = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            "oalgo$hideAnvilRepairRecipes", "(L" + JEI_RUNTIME + ";)V", null, null);
        InsnList il = m.instructions;
        // locals:
        //  0=runtime, 1=targets, 2=manager, 3=focusFactory, 4=itemHelper, 5=focuses,
        //  6=hasSubtypes(I), 7=it, 8=probe(ItemStack), 9=lookup, 10=hidden, 11=recipe
        LabelNode lRet = new LabelNode();
        LabelNode lFocusLoop = new LabelNode();
        LabelNode lHasSubtypes = new LabelNode();
        LabelNode lBuildLookup = new LabelNode();
        LabelNode lApplyLookup = new LabelNode();
        LabelNode lScanLoop = new LabelNode();
        LabelNode lScanDone = new LabelNode();

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, QUARK_CLS, "oalgo$collectRepairTargets",
            "()Ljava/util/Set;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, lRet));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, JEI_RUNTIME, "getRecipeManager",
            "()L" + RECIPE_MGR + ";", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, JEI_RUNTIME, "getJeiHelpers",
            "()L" + JEI_HELPERS + ";", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, JEI_HELPERS, "getFocusFactory",
            "()L" + FOCUS_FACTORY + ";", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, JEI_RUNTIME, "getIngredientManager",
            "()L" + ING_MGR + ";", true));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, VANILLA_TYPES, "ITEM_STACK", "L" + ING_TYPE_SUB + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ING_MGR, "getIngredientHelper",
            "(L" + ING_TYPE + ";)L" + ING_HELPER + ";", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "size", "()I", true));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));

        il.add(lFocusLoop);
        il.add(new FrameNode(Opcodes.F_FULL, 8,
            new Object[]{JEI_RUNTIME, "java/util/Set", RECIPE_MGR, FOCUS_FACTORY, ING_HELPER,
                "java/util/List", Opcodes.INTEGER, "java/util/Iterator"},
            0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lBuildLookup));
        il.add(new TypeInsnNode(Opcodes.NEW, ITEM_STACK));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, ITEM_LIKE));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, ITEM_STACK, "<init>", "(L" + ITEM_LIKE + ";)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lFocusLoop));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ING_HELPER, "hasSubtypes", "(Ljava/lang/Object;)Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, lHasSubtypes));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, ROLE, "INPUT", "L" + ROLE + ";"));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, VANILLA_TYPES, "ITEM_STACK", "L" + ING_TYPE_SUB + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, FOCUS_FACTORY, "createFocus",
            "(L" + ROLE + ";L" + ING_TYPE + ";Ljava/lang/Object;)L" + FOCUS + ";", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new JumpInsnNode(Opcodes.GOTO, lFocusLoop));

        il.add(lHasSubtypes);
        il.add(new FrameNode(Opcodes.F_FULL, 7,
            new Object[]{JEI_RUNTIME, "java/util/Set", RECIPE_MGR, FOCUS_FACTORY, ING_HELPER,
                "java/util/List", Opcodes.INTEGER},
            0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new VarInsnNode(Opcodes.ISTORE, 6));

        il.add(lBuildLookup);
        il.add(new FrameNode(Opcodes.F_FULL, 7,
            new Object[]{JEI_RUNTIME, "java/util/Set", RECIPE_MGR, FOCUS_FACTORY, ING_HELPER,
                "java/util/List", Opcodes.INTEGER},
            0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, RECIPE_TYPES, "ANVIL", "L" + RECIPE_TYPE + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, RECIPE_MGR, "createRecipeLookup",
            "(L" + RECIPE_TYPE + ";)L" + RECIPE_LOOKUP + ";", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, RECIPE_LOOKUP, "includeHidden",
            "()L" + RECIPE_LOOKUP + ";", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 9));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new JumpInsnNode(Opcodes.IFNE, lApplyLookup));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, RECIPE_LOOKUP, "limitFocus",
            "(Ljava/util/Collection;)L" + RECIPE_LOOKUP + ";", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 9));

        il.add(lApplyLookup);
        il.add(new FrameNode(Opcodes.F_FULL, 10,
            new Object[]{JEI_RUNTIME, "java/util/Set", RECIPE_MGR, FOCUS_FACTORY, ING_HELPER,
                "java/util/List", Opcodes.INTEGER, Opcodes.TOP, Opcodes.TOP, RECIPE_LOOKUP},
            0, new Object[]{}));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 10));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, RECIPE_LOOKUP, "get",
            "()Ljava/util/stream/Stream;", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/stream/Stream", "iterator",
            "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));

        il.add(lScanLoop);
        il.add(new FrameNode(Opcodes.F_FULL, 11,
            new Object[]{JEI_RUNTIME, "java/util/Set", RECIPE_MGR, FOCUS_FACTORY, ING_HELPER,
                "java/util/List", Opcodes.INTEGER, "java/util/Iterator", Opcodes.TOP, RECIPE_LOOKUP, "java/util/List"},
            0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lScanDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, ANVIL_RECIPE));
        il.add(new VarInsnNode(Opcodes.ASTORE, 11));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, QUARK_CLS, "oalgo$matchesRepairRecipe",
            "(L" + ANVIL_RECIPE + ";Ljava/util/Set;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lScanLoop));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new VarInsnNode(Opcodes.ALOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new JumpInsnNode(Opcodes.GOTO, lScanLoop));

        il.add(lScanDone);
        il.add(new FrameNode(Opcodes.F_FULL, 11,
            new Object[]{JEI_RUNTIME, "java/util/Set", RECIPE_MGR, FOCUS_FACTORY, ING_HELPER,
                "java/util/List", Opcodes.INTEGER, "java/util/Iterator", Opcodes.TOP, RECIPE_LOOKUP, "java/util/List"},
            0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, RECIPE_TYPES, "ANVIL", "L" + RECIPE_TYPE + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, RECIPE_MGR, "hideRecipes",
            "(L" + RECIPE_TYPE + ";Ljava/util/Collection;)V", true));

        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_FULL, 1,
            new Object[]{JEI_RUNTIME}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));
        return m;
    }

    static byte[] patchLetsDo(byte[] raw) {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);
        if (hasMarker(cn)) return null;

        MethodNode mn = reqMethod(
            cn, "lambda$submit$0",
            "(IILcom/mojang/blaze3d/vertex/PoseStack$Pose;Lcom/mojang/blaze3d/vertex/VertexConsumer;)V");
        int hits = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc && "item/woodcutter_axe".equals(ldc.cst)) {
                ldc.cst = "block/woodcutter_axe";
                hits++;
            }
        }
        if (hits != 1) {
            throw new IllegalStateException("Expected 1 LDC 'item/woodcutter_axe' in WoodcutterRenderer.lambda$submit$0, got " + hits);
        }
        addMarker(cn);

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClass(out, WOODCUTTER_CLS);
        return out;
    }

    public static void main(String[] args) throws Exception {
        String kind = args[0];
        String mode = args[1];
        Path inFile = Path.of(args[2]);
        Path outFile = Path.of(args[3]);
        byte[] raw = Files.readAllBytes(inFile);

        ClassNode probe = new ClassNode();
        new ClassReader(raw).accept(probe, ClassReader.SKIP_CODE | ClassReader.SKIP_DEBUG);
        boolean patched = hasMarker(probe);
        if ("check".equals(mode)) {
            if (patched) {
                System.out.println("CHECK_OK " + kind);
                return;
            }
            System.out.println("CHECK_PENDING " + kind);
            System.exit(1);
        }
        byte[] out = switch (kind) {
            case "quark" -> patchQuark(raw);
            case "letsdo" -> patchLetsDo(raw);
            default -> throw new IllegalArgumentException("Unknown kind: " + kind);
        };
        if (out == null) {
            System.out.println("ALREADY_PATCHED " + kind);
            return;
        }
        Files.write(outFile, out);
        System.out.println("PATCHED " + kind + " bytes=" + out.length);
    }
}
"""


def _compile_helper(wd: Path) -> tuple[str, str]:
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath()
    src = wd / "PatchW6FoodDeco.java"
    src.write_text(JAVA_PATCHER, encoding="utf-8")
    subprocess.run([javac, "-encoding", "UTF-8", "-cp", asm_cp, "-d", str(wd), str(src)], check=True)
    cp = f"{wd};{asm_cp}" if sys.platform == "win32" else f"{wd}:{asm_cp}"
    return java, cp


def _rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    with tempfile.NamedTemporaryFile(dir=jar_path.parent, suffix=".tmp.jar", delete=False) as tf:
        tmp_path = Path(tf.name)
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for zi in zin.infolist():
                if is_signature_entry(zi.filename):
                    continue
                data = replacements.get(zi.filename)
                if data is None:
                    data = zin.read(zi.filename)
                nio = zipfile.ZipInfo(zi.filename, date_time=FIXED_ZIP_TIME)
                nio.compress_type = (
                    zipfile.ZIP_STORED if zi.filename.endswith(".jar") else zi.compress_type
                )
                nio.external_attr = zi.external_attr
                zout.writestr(nio, data)
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)


def _resolve_targets(paths: list[Path]) -> list[tuple[str, str, Path]]:
    found: list[tuple[str, str, Path]] = []
    seen: set[Path] = set()
    for p in paths:
        if not p.exists():
            raise FileNotFoundError(f"Path not found: {p}")
        if p.is_dir():
            for kind, name, entry in (
                ("quark", QUARK_JAR, QUARK_TARGET),
                ("letsdo", LETSDO_JAR, LETSDO_TARGET),
                ("supp", SUPP_JAR, ""),
            ):
                cand = p / name
                if cand.is_file() and cand.resolve() not in seen:
                    seen.add(cand.resolve())
                    found.append((kind, entry, cand))
        elif p.name == QUARK_JAR and p.resolve() not in seen:
            seen.add(p.resolve())
            found.append(("quark", QUARK_TARGET, p))
        elif p.name == LETSDO_JAR and p.resolve() not in seen:
            seen.add(p.resolve())
            found.append(("letsdo", LETSDO_TARGET, p))
        elif p.name == SUPP_JAR and p.resolve() not in seen:
            seen.add(p.resolve())
            found.append(("supp", "", p))
        else:
            raise ValueError(f"Unsupported jar target: {p}")
    if not found:
        raise FileNotFoundError(f"No {QUARK_JAR}, {LETSDO_JAR}, or {SUPP_JAR} found in {paths}")
    return found


def _is_in_square(entry: object) -> bool:
    return isinstance(entry, dict) and entry.get("type") in ("minecraft:in_square", "in_square")


def _is_count_on_every_layer(entry: object) -> bool:
    return isinstance(entry, dict) and entry.get("type") in (
        "minecraft:count_on_every_layer",
        "count_on_every_layer",
    )


def _check_supp_jar(jar: Path) -> tuple[bool, str]:
    pending: list[str] = []
    with zipfile.ZipFile(jar, "r") as zf:
        names = set(zf.namelist())
        for rel in SPELUNKERY_PLACED_FEATURES:
            if rel not in names:
                raise RuntimeError(f"Missing placed feature {rel} in {jar.name}")
            data = json.loads(zf.read(rel).decode("utf-8"))
            pl = data.get("placement", [])
            if any(_is_in_square(x) for x in pl) and any(_is_count_on_every_layer(x) for x in pl):
                pending.append(Path(rel).name)
    if pending:
        return False, f"CHECK_PENDING supp ({len(pending)}/{len(SPELUNKERY_PLACED_FEATURES)}: {', '.join(pending)})"
    return True, f"CHECK_OK supp ({len(SPELUNKERY_PLACED_FEATURES)}/{len(SPELUNKERY_PLACED_FEATURES)})"


def _apply_supp_jar(jar: Path) -> str:
    replacements: dict[str, bytes] = {}
    with zipfile.ZipFile(jar, "r") as zf:
        names = set(zf.namelist())
        for rel in SPELUNKERY_PLACED_FEATURES:
            if rel not in names:
                raise RuntimeError(f"Missing placed feature {rel} in {jar.name}")
            data = json.loads(zf.read(rel).decode("utf-8"))
            pl = data.get("placement", [])
            if any(_is_in_square(x) for x in pl) and any(_is_count_on_every_layer(x) for x in pl):
                data["placement"] = [x for x in pl if not _is_in_square(x)]
                replacements[rel] = (json.dumps(data, indent=2) + "\n").encode("utf-8")
    if not replacements:
        return f"ALREADY_PATCHED supp sha256={sha256_file(jar)}"
    _rewrite_jar(jar, replacements)
    return f"PATCHED supp files={len(replacements)} sha256={sha256_file(jar)}"


def check_targets(targets: list[tuple[str, str, Path]]) -> tuple[bool, list[str]]:
    all_ok = True
    lines: list[str] = []
    asm_targets = [t for t in targets if t[0] in ("quark", "letsdo")]
    supp_targets = [t for t in targets if t[0] == "supp"]
    if asm_targets:
        with tempfile.TemporaryDirectory(prefix="w6_fd_chk_") as td:
            wd = Path(td)
            java, cp = _compile_helper(wd)
            for kind, entry, jar in asm_targets:
                with zipfile.ZipFile(jar, "r") as zf:
                    if entry not in zf.namelist():
                        raise RuntimeError(f"Missing class {entry} in {jar.name}")
                    in_f = wd / f"{kind}.in.class"
                    out_f = wd / f"{kind}.out.class"
                    in_f.write_bytes(zf.read(entry))
                res = subprocess.run(
                    [java, "-cp", cp, "PatchW6FoodDeco", kind, "check", str(in_f), str(out_f)],
                    capture_output=True,
                    text=True,
                )
                msg = (res.stdout + res.stderr).strip()
                lines.append(f"{jar.name}: {msg}")
                if res.returncode == 0 and "CHECK_OK" in msg:
                    continue
                if res.returncode == 1 and "CHECK_PENDING" in msg:
                    all_ok = False
                    continue
                raise RuntimeError(f"Check failed for {jar.name} (rc={res.returncode}): {msg}")
    for _, _, jar in supp_targets:
        ok, msg = _check_supp_jar(jar)
        lines.append(f"{jar.name}: {msg}")
        if not ok:
            all_ok = False
    return all_ok, lines


def apply_targets(targets: list[tuple[str, str, Path]]) -> list[str]:
    lines: list[str] = []
    asm_targets = [t for t in targets if t[0] in ("quark", "letsdo")]
    supp_targets = [t for t in targets if t[0] == "supp"]
    if asm_targets:
        with tempfile.TemporaryDirectory(prefix="w6_fd_app_") as td:
            wd = Path(td)
            java, cp = _compile_helper(wd)
            for kind, entry, jar in asm_targets:
                with zipfile.ZipFile(jar, "r") as zf:
                    if entry not in zf.namelist():
                        raise RuntimeError(f"Missing class {entry} in {jar.name}")
                    in_f = wd / f"{kind}.in.class"
                    out_f = wd / f"{kind}.out.class"
                    out_f.unlink(missing_ok=True)
                    in_f.write_bytes(zf.read(entry))
                res = subprocess.run(
                    [java, "-cp", cp, "PatchW6FoodDeco", kind, "apply", str(in_f), str(out_f)],
                    capture_output=True,
                    text=True,
                )
                msg = (res.stdout + res.stderr).strip()
                if res.returncode != 0:
                    raise RuntimeError(f"Apply failed for {jar.name} (rc={res.returncode}): {msg}")
                if out_f.exists():
                    _rewrite_jar(jar, {entry: out_f.read_bytes()})
                lines.append(f"{jar.name}: {msg} sha256={sha256_file(jar)}")
    for _, _, jar in supp_targets:
        lines.append(f"{jar.name}: {_apply_supp_jar(jar)}")
    return lines


def self_test(targets: list[tuple[str, str, Path]]) -> None:
    with tempfile.TemporaryDirectory(prefix="w6_fd_st_") as td:
        wd = Path(td)
        dir_a = wd / "a"
        dir_b = wd / "b"
        dir_a.mkdir()
        dir_b.mkdir()
        for _, _, jar in targets:
            shutil.copy2(jar, dir_a / jar.name)
            shutil.copy2(jar, dir_b / jar.name)
        t_a = _resolve_targets([dir_a])
        t_b = _resolve_targets([dir_b])
        pre_ok, _ = check_targets(t_a)
        lines1 = apply_targets(t_a)
        h1 = {j.name: sha256_file(j) for _, _, j in t_a}
        lines_idem = apply_targets(t_a)
        h1_idem = {j.name: sha256_file(j) for _, _, j in t_a}
        apply_targets(t_b)
        h2 = {j.name: sha256_file(j) for _, _, j in t_b}
        post_ok, _ = check_targets(t_a)
        idem = (h1 == h1_idem) and all("ALREADY_PATCHED" in s for s in lines_idem)
        det = h1 == h2
        for _, _, jar in t_a:
            verify_zip_integrity(jar)
            with zipfile.ZipFile(jar, "r") as zf:
                dups = len(zf.namelist()) - len(set(zf.namelist()))
                bad_jij = [
                    zi.filename
                    for zi in zf.infolist()
                    if zi.filename.endswith(".jar") and zi.compress_type != zipfile.ZIP_STORED
                ]
                if dups != 0 or bad_jij:
                    raise RuntimeError(f"Integrity failure in {jar.name}: dups={dups} bad_jij={bad_jij}")
        # Negative test: missing class entry must raise
        neg_dir = wd / "neg"
        neg_dir.mkdir()
        neg_jar = neg_dir / QUARK_JAR
        with zipfile.ZipFile(neg_jar, "w") as zf:
            zf.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")
        neg_ok = False
        try:
            check_targets([("quark", QUARK_TARGET, neg_jar)])
        except RuntimeError:
            neg_ok = True
        print(f"SELF_TEST pre_ok={pre_ok} post_ok={post_ok} IDEM={idem} DET={det} NEG={neg_ok}")
        for ln in lines1:
            print("  " + ln)
        if not (post_ok and idem and det and neg_ok):
            sys.exit(1)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    ap.add_argument("paths", nargs="+", type=Path)
    args = ap.parse_args()
    try:
        targets = _resolve_targets(args.paths)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    if args.self_test:
        self_test(targets)
        return 0
    if args.check:
        ok, lines = check_targets(targets)
        for ln in lines:
            print("CHECK " + ln)
        return 0 if ok else 1
    lines = apply_targets(targets)
    for ln in lines:
        print("APPLY " + ln)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
