#!/usr/bin/env python3
"""p3g MC 26.4 patcher: fix Ad Astra fluid bucket capability + JEI plugin ABI.

Fixes THREE JEI plugin startup failures from ONE root-cause jar
(`adastra-26.4-1.16.26-neoforge.jar`, Terrarium License — bytecode patcher only,
no upstream source committed):

1. AE2 & Create JEI plugins crashing on startup with
   `ClassCastException: class StackItemAccess cannot be cast to class java.lang.Void`
   inside `ItemCapability.getCapability`:
   - `earth/terrarium/adastra/neoforge/AdAstraNeoForge.registerCapabilities`
     registers `CapabilitiesFluidCompat.ITEM` (which is NeoForge 26.4's
     `Capabilities.Fluid.ITEM`, context `ItemAccess`, handler `ResourceHandler<FluidResource>`)
     on every `ResourcefulBucketItem` (subclass of vanilla `BucketItem`) using
     legacy lambda `lambda$registerCapabilities$2(ItemStack, Void)IFluidHandlerItem`.
   - Whenever AE2 (`JEIPlugin.registerP2PAttunement`) or Create (`SpoutCategory` /
     `ItemDrainCategory`) queries `ItemAccess.forStack(stack).getCapability(Capabilities.Fluid.ITEM)`
     across all registered items, hitting an Ad Astra bucket triggers the JVM
     lambda adapter's `checkcast java/lang/Void` -> `ClassCastException`, aborting
     both AE2 and Create JEI plugin registration!
   - Fix: rewrite `lambda$registerCapabilities$2` and its `invokedynamic`
     BootstrapMethod in `AdAstraNeoForge.class` to take
     `(ItemStack, ItemAccess)` and return `ResourceHandler` via NeoForge 26.4's
     native `new BucketResourceHandler(access)` (returning `null` if `access == null`).

2. Ad Astra JEI plugin crashing on startup with `AbstractMethodError` on
   `IRecipeCategory.getRecipeType()` (and missing `getWidth()` / `getHeight()`):
   - All 6 Ad Astra JEI category records (`AlloyingCategory`,
     `CompressingCategory`, `CryoFreezingCategory`, `NasaWorkbenchCategory`,
     `OxygenLoadingCategory`, `RefiningCategory`) only define
     `getRecipeType()Lmezz/jei/api/recipe/RecipeType;` and removed
     `getBackground()`, lacking JEI 32.4's required abstract
     `getRecipeType()Lmezz/jei/api/recipe/types/IRecipeType;`, `getWidth()I`,
     and `getHeight()I`.
   - Fix: synthesize the `ACC_BRIDGE | ACC_SYNTHETIC` `getRecipeType()IRecipeType`
     delegating to `getRecipeType()RecipeType`, plus `getWidth()I` and
     `getHeight()I` matching each category's exact background dimensions.

3. Ad Astra JEI recipes, catalysts, and GUI click areas were no-op stubs:
   - `AdAstraJeiPlugin` called `Pass36Compat.getAllRecipesFor(Pass37ClientCompat.getClientRecipeManager(level), type)`
     (always empty on MC 26.4 clients because `ClientLevel.recipeAccess()` is not
     `RecipeManager`) and empty `Pass37ClientCompat.jeiAdd*` stubs.
   - Fix: add client-only synthetic helpers directly on `AdAstraJeiPlugin`
     (keeping `Pass37ClientCompat` 100% JEI-free and server-safe) that read
     synced recipes from JEI's `Internal.getClientSyncedRecipes().byType(type)`
     and invoke JEI 32.4's `IRecipeRegistration.addRecipes`,
     `IRecipeCatalystRegistration.addCraftingStation`, and
     `IGuiHandlerRegistration.addRecipeClickArea`.

Usage:
  python port/tools/patch_swarm_p3g_adastra_jei_and_fluid_cap_26_4.py --check <mods_dir|jar> [--asm-dir <dir>]
  python port/tools/patch_swarm_p3g_adastra_jei_and_fluid_cap_26_4.py --apply <mods_dir|jar> [--asm-dir <dir>]
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
import zlib
from pathlib import Path

TARGET_JAR = "adastra-26.4-1.16.26-neoforge.jar"
NEOFORGE_CLASS = "earth/terrarium/adastra/neoforge/AdAstraNeoForge.class"
PLUGIN_CLASS = "earth/terrarium/adastra/common/compat/jei/AdAstraJeiPlugin.class"
CATEGORY_CLASSES = (
    "earth/terrarium/adastra/common/compat/jei/categories/AlloyingCategory.class",
    "earth/terrarium/adastra/common/compat/jei/categories/CompressingCategory.class",
    "earth/terrarium/adastra/common/compat/jei/categories/CryoFreezingCategory.class",
    "earth/terrarium/adastra/common/compat/jei/categories/NasaWorkbenchCategory.class",
    "earth/terrarium/adastra/common/compat/jei/categories/OxygenLoadingCategory.class",
    "earth/terrarium/adastra/common/compat/jei/categories/RefiningCategory.class",
)
ALL_CLASSES = (NEOFORGE_CLASS, PLUGIN_CLASS) + CATEGORY_CLASSES

ENTRY_TIME = (2026, 1, 1, 0, 0, 0)
DEFLATE_LEVEL = 6
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)

JAVA_SRC = r"""
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Map;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Handle;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.Type;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.IntInsnNode;
import org.objectweb.asm.tree.InvokeDynamicInsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchAdAstraJeiAndFluidCap {
    private static final String NF_OWNER = "earth/terrarium/adastra/neoforge/AdAstraNeoForge";
    private static final String OLD_CAP_DESC =
            "(Lnet/minecraft/world/item/ItemStack;Ljava/lang/Void;)Learth/terrarium/csl/compat264/IFluidHandlerItem;";
    private static final String NEW_CAP_DESC =
            "(Lnet/minecraft/world/item/ItemStack;Lnet/neoforged/neoforge/transfer/access/ItemAccess;)"
                    + "Lnet/neoforged/neoforge/transfer/ResourceHandler;";
    private static final String ITEM_ACCESS = "net/neoforged/neoforge/transfer/access/ItemAccess";
    private static final String BUCKET_HANDLER = "net/neoforged/neoforge/transfer/fluid/BucketResourceHandler";

    private static final String PLUGIN_OWNER = "earth/terrarium/adastra/common/compat/jei/AdAstraJeiPlugin";
    private static final String PASS36 = "earth/terrarium/adastra/compat264/Pass36Compat";
    private static final String PASS37 = "earth/terrarium/adastra/client/compat264/Pass37ClientCompat";
    private static final String JEI_INTERNAL = "mezz/jei/common/Internal";
    private static final String JEI_IRECIPETYPE = "mezz/jei/api/recipe/types/IRecipeType";
    private static final String JEI_RECIPETYPE = "mezz/jei/api/recipe/RecipeType";
    private static final String JEI_REG_RECIPES = "mezz/jei/api/registration/IRecipeRegistration";
    private static final String JEI_REG_CATALYST = "mezz/jei/api/registration/IRecipeCatalystRegistration";
    private static final String JEI_REG_GUI = "mezz/jei/api/registration/IGuiHandlerRegistration";
    private static final String RECIPE_MAP = "net/minecraft/world/item/crafting/RecipeMap";
    private static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";

    private static final String H_GET_RECIPES = "oalgo$getSyncedRecipeHolders";
    private static final String H_GET_RECIPES_DESC =
            "(Lnet/minecraft/world/item/crafting/RecipeManager;Lnet/minecraft/world/item/crafting/RecipeType;)Ljava/util/List;";
    private static final String H_ADD_RECIPES = "oalgo$jeiAddRecipes";
    private static final String H_ADD_RECIPES_DESC = "(Ljava/lang/Object;Ljava/lang/Object;Ljava/util/List;)V";
    private static final String H_ADD_CATALYST = "oalgo$jeiAddRecipeCatalyst";
    private static final String H_ADD_CATALYST_DESC = "(Ljava/lang/Object;Ljava/lang/Object;[Ljava/lang/Object;)V";
    private static final String H_ADD_CLICK = "oalgo$jeiAddRecipeClickArea";
    private static final String H_ADD_CLICK_DESC = "(Ljava/lang/Object;Ljava/lang/Class;IIII[Ljava/lang/Object;)V";

    private static final Map<String, int[]> CATEGORY_DIMS = Map.of(
            "earth/terrarium/adastra/common/compat/jei/categories/AlloyingCategory", new int[] { 180, 110 },
            "earth/terrarium/adastra/common/compat/jei/categories/CompressingCategory", new int[] { 180, 110 },
            "earth/terrarium/adastra/common/compat/jei/categories/CryoFreezingCategory", new int[] { 180, 100 },
            "earth/terrarium/adastra/common/compat/jei/categories/NasaWorkbenchCategory", new int[] { 180, 145 },
            "earth/terrarium/adastra/common/compat/jei/categories/OxygenLoadingCategory", new int[] { 180, 105 },
            "earth/terrarium/adastra/common/compat/jei/categories/RefiningCategory", new int[] { 180, 105 });

    private static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) {
                return true;
            }
        }
        return false;
    }

    private static void verifyAndWrite(ClassNode cn, Path out) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(new CheckClassAdapter(cw, true));
        byte[] bytes = cw.toByteArray();
        new ClassReader(bytes).accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
        Files.write(out, bytes);
    }

    private static boolean patchNeoForge(Path path) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(Files.readAllBytes(path)).accept(cn, 0);

        MethodNode targetLambda = null;
        boolean alreadyPatchedLambda = false;
        for (MethodNode m : cn.methods) {
            if ("lambda$registerCapabilities$2".equals(m.name) && (m.access & Opcodes.ACC_STATIC) != 0) {
                if (NEW_CAP_DESC.equals(m.desc)) {
                    alreadyPatchedLambda = true;
                } else if (OLD_CAP_DESC.equals(m.desc)) {
                    targetLambda = m;
                } else {
                    throw new IllegalStateException("Unexpected descriptor on lambda$registerCapabilities$2: " + m.desc);
                }
            }
        }

        boolean indyPatched = false;
        boolean indyNeedsPatch = false;
        for (MethodNode m : cn.methods) {
            if (!"registerCapabilities".equals(m.name)) {
                continue;
            }
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof InvokeDynamicInsnNode idy && idy.bsmArgs != null && idy.bsmArgs.length == 3
                        && idy.bsmArgs[1] instanceof Handle h
                        && NF_OWNER.equals(h.getOwner())
                        && "lambda$registerCapabilities$2".equals(h.getName())) {
                    if (NEW_CAP_DESC.equals(h.getDesc())
                            && idy.bsmArgs[2] instanceof Type t
                            && NEW_CAP_DESC.equals(t.getDescriptor())) {
                        indyPatched = true;
                    } else if (OLD_CAP_DESC.equals(h.getDesc())) {
                        idy.bsmArgs[1] = new Handle(h.getTag(), h.getOwner(), h.getName(), NEW_CAP_DESC, h.isInterface());
                        idy.bsmArgs[2] = Type.getMethodType(NEW_CAP_DESC);
                        indyNeedsPatch = true;
                    } else {
                        throw new IllegalStateException("Unexpected BSM handle desc: " + h.getDesc());
                    }
                }
            }
        }

        if (alreadyPatchedLambda && indyPatched && targetLambda == null && !indyNeedsPatch) {
            return false;
        }
        if (targetLambda == null || !indyNeedsPatch) {
            throw new IllegalStateException(
                    "AdAstraNeoForge partial/unexpected state: targetLambda=" + (targetLambda != null)
                            + " indyNeedsPatch=" + indyNeedsPatch);
        }

        targetLambda.desc = NEW_CAP_DESC;
        targetLambda.signature = null;
        if (targetLambda.localVariables != null) {
            targetLambda.localVariables.clear();
        }
        targetLambda.exceptions.clear();
        targetLambda.tryCatchBlocks.clear();
        InsnList il = new InsnList();
        LabelNode lNonNull = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lNonNull));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lNonNull);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new TypeInsnNode(Opcodes.NEW, BUCKET_HANDLER));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(
                Opcodes.INVOKESPECIAL,
                BUCKET_HANDLER,
                "<init>",
                "(L" + ITEM_ACCESS + ";)V",
                false));
        il.add(new InsnNode(Opcodes.ARETURN));
        targetLambda.instructions = il;
        targetLambda.maxStack = 3;
        targetLambda.maxLocals = 2;

        verifyAndWrite(cn, path);
        return true;
    }

    private static boolean patchCategory(Path path) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(Files.readAllBytes(path)).accept(cn, 0);

        int[] dims = CATEGORY_DIMS.get(cn.name);
        if (dims == null) {
            throw new IllegalStateException("Unexpected category class: " + cn.name);
        }
        if (!hasMethod(cn, "getRecipeType", "()L" + JEI_RECIPETYPE + ";")) {
            throw new IllegalStateException("Missing getRecipeType()RecipeType on " + cn.name);
        }

        boolean changed = false;
        String bridgeDesc = "()L" + JEI_IRECIPETYPE + ";";
        if (!hasMethod(cn, "getRecipeType", bridgeDesc)) {
            MethodNode m = new MethodNode(
                    Opcodes.ACC_PUBLIC | Opcodes.ACC_BRIDGE | Opcodes.ACC_SYNTHETIC,
                    "getRecipeType",
                    bridgeDesc,
                    null,
                    null);
            m.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            m.instructions.add(new MethodInsnNode(
                    Opcodes.INVOKEVIRTUAL, cn.name, "getRecipeType", "()L" + JEI_RECIPETYPE + ";", false));
            m.instructions.add(new InsnNode(Opcodes.ARETURN));
            m.maxStack = 1;
            m.maxLocals = 1;
            cn.methods.add(m);
            changed = true;
        }
        if (!hasMethod(cn, "getWidth", "()I")) {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC, "getWidth", "()I", null, null);
            m.instructions.add(new IntInsnNode(Opcodes.SIPUSH, dims[0]));
            m.instructions.add(new InsnNode(Opcodes.IRETURN));
            m.maxStack = 1;
            m.maxLocals = 1;
            cn.methods.add(m);
            changed = true;
        }
        if (!hasMethod(cn, "getHeight", "()I")) {
            MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC, "getHeight", "()I", null, null);
            m.instructions.add(new IntInsnNode(Opcodes.SIPUSH, dims[1]));
            m.instructions.add(new InsnNode(Opcodes.IRETURN));
            m.maxStack = 1;
            m.maxLocals = 1;
            cn.methods.add(m);
            changed = true;
        }

        if (changed) {
            verifyAndWrite(cn, path);
        }
        return changed;
    }

    private static MethodNode buildGetSyncedRecipeHolders() {
        // private static List oalgo$getSyncedRecipeHolders(RecipeManager rm, RecipeType type)
        MethodNode m = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                H_GET_RECIPES,
                H_GET_RECIPES_DESC,
                null,
                null);
        InsnList il = m.instructions;
        LabelNode lCheckMap = new LabelNode();
        LabelNode lFallback = new LabelNode();
        // if (type == null) return Collections.emptyList();
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lCheckMap));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Collections", "emptyList", "()Ljava/util/List;", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lCheckMap);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        // RecipeMap map = Internal.getClientSyncedRecipes();
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, JEI_INTERNAL, "getClientSyncedRecipes", "()L" + RECIPE_MAP + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lFallback));
        // Collection holders = map.byType(type);
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL,
                RECIPE_MAP,
                "byType",
                "(Lnet/minecraft/world/item/crafting/RecipeType;)Ljava/util/Collection;",
                false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lFallback));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, lFallback));
        // return new ArrayList(holders);
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(Ljava/util/Collection;)V", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lFallback);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, PASS36, "getAllRecipesFor", H_GET_RECIPES_DESC, false));
        il.add(new InsnNode(Opcodes.ARETURN));
        m.maxStack = 3;
        m.maxLocals = 4;
        return m;
    }

    private static MethodNode buildJeiAddRecipes() {
        // private static void oalgo$jeiAddRecipes(Object reg, Object rt, List recipes)
        MethodNode m = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                H_ADD_RECIPES,
                H_ADD_RECIPES_DESC,
                null,
                null);
        InsnList il = m.instructions;
        LabelNode lRet = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, JEI_REG_RECIPES));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, JEI_IRECIPETYPE));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, JEI_REG_RECIPES));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, JEI_IRECIPETYPE));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(
                Opcodes.INVOKEINTERFACE,
                JEI_REG_RECIPES,
                "addRecipes",
                "(L" + JEI_IRECIPETYPE + ";Ljava/util/List;)V",
                true));
        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new InsnNode(Opcodes.RETURN));
        m.maxStack = 3;
        m.maxLocals = 3;
        return m;
    }

    private static MethodNode buildJeiAddCatalyst() {
        // private static void oalgo$jeiAddRecipeCatalyst(Object reg, Object stack, Object[] rts)
        MethodNode m = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                H_ADD_CATALYST,
                H_ADD_CATALYST_DESC,
                null,
                null);
        InsnList il = m.instructions;
        LabelNode lRet = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lNext = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, JEI_REG_CATALYST));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, ITEM_STACK));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, ITEM_STACK));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lRet));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4));
        il.add(lLoop);
        il.add(new FrameNode(Opcodes.F_APPEND, 2, new Object[] { ITEM_STACK, Opcodes.INTEGER }, 0, null));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ARRAYLENGTH));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new InsnNode(Opcodes.AALOAD));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, JEI_IRECIPETYPE));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, JEI_REG_CATALYST));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, JEI_IRECIPETYPE));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, ITEM_STACK));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new InsnNode(Opcodes.AASTORE));
        il.add(new MethodInsnNode(
                Opcodes.INVOKEINTERFACE,
                JEI_REG_CATALYST,
                "addCraftingStation",
                "(L" + JEI_IRECIPETYPE + ";[L" + ITEM_STACK + ";)V",
                true));
        il.add(lNext);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_CHOP, 2, null, 0, null));
        il.add(new InsnNode(Opcodes.RETURN));
        m.maxStack = 6;
        m.maxLocals = 6;
        return m;
    }

    private static MethodNode buildJeiAddClickArea() {
        // private static void oalgo$jeiAddRecipeClickArea(Object reg, Class screen, int x, int y, int w, int h, Object[] rts)
        // locals: 0=reg, 1=screen, 2=x, 3=y, 4=w, 5=h, 6=rts, 7=list, 8=i, 9=elem
        MethodNode m = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                H_ADD_CLICK,
                H_ADD_CLICK_DESC,
                null,
                null);
        InsnList il = m.instructions;
        LabelNode lRet = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lNext = new LabelNode();
        LabelNode lDoneLoop = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, JEI_REG_GUI));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 8));
        il.add(lLoop);
        il.add(new FrameNode(Opcodes.F_APPEND, 2, new Object[] { "java/util/ArrayList", Opcodes.INTEGER }, 0, null));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new InsnNode(Opcodes.ARRAYLENGTH));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDoneLoop));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new InsnNode(Opcodes.AALOAD));
        il.add(new VarInsnNode(Opcodes.ASTORE, 9));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, JEI_IRECIPETYPE));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(lNext);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ISTORE, 8));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        il.add(lDoneLoop);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, JEI_REG_GUI));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new VarInsnNode(Opcodes.ILOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, JEI_IRECIPETYPE));
        il.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL,
                "java/util/ArrayList",
                "toArray",
                "([Ljava/lang/Object;)[Ljava/lang/Object;",
                false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "[L" + JEI_IRECIPETYPE + ";"));
        il.add(new MethodInsnNode(
                Opcodes.INVOKEINTERFACE,
                JEI_REG_GUI,
                "addRecipeClickArea",
                "(Ljava/lang/Class;IIII[L" + JEI_IRECIPETYPE + ";)V",
                true));
        il.add(lRet);
        il.add(new FrameNode(Opcodes.F_CHOP, 2, null, 0, null));
        il.add(new InsnNode(Opcodes.RETURN));
        m.maxStack = 8;
        m.maxLocals = 10;
        return m;
    }

    private static boolean patchPlugin(Path path) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(Files.readAllBytes(path)).accept(cn, 0);

        boolean hasAllHelpers = hasMethod(cn, H_GET_RECIPES, H_GET_RECIPES_DESC)
                && hasMethod(cn, H_ADD_RECIPES, H_ADD_RECIPES_DESC)
                && hasMethod(cn, H_ADD_CATALYST, H_ADD_CATALYST_DESC)
                && hasMethod(cn, H_ADD_CLICK, H_ADD_CLICK_DESC);

        int getCalls = 0;
        int addRecCalls = 0;
        int addCatCalls = 0;
        int addClickCalls = 0;

        for (MethodNode m : cn.methods) {
            if (m.name.startsWith("oalgo$")) {
                continue;
            }
            for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC) {
                    if (PASS36.equals(mi.owner) && "getAllRecipesFor".equals(mi.name) && H_GET_RECIPES_DESC.equals(mi.desc)) {
                        mi.owner = PLUGIN_OWNER;
                        mi.name = H_GET_RECIPES;
                        getCalls++;
                    } else if (PASS37.equals(mi.owner) && "jeiAddRecipes".equals(mi.name) && H_ADD_RECIPES_DESC.equals(mi.desc)) {
                        mi.owner = PLUGIN_OWNER;
                        mi.name = H_ADD_RECIPES;
                        addRecCalls++;
                    } else if (PASS37.equals(mi.owner) && "jeiAddRecipeCatalyst".equals(mi.name) && H_ADD_CATALYST_DESC.equals(mi.desc)) {
                        mi.owner = PLUGIN_OWNER;
                        mi.name = H_ADD_CATALYST;
                        addCatCalls++;
                    } else if (PASS37.equals(mi.owner) && "jeiAddRecipeClickArea".equals(mi.name) && H_ADD_CLICK_DESC.equals(mi.desc)) {
                        mi.owner = PLUGIN_OWNER;
                        mi.name = H_ADD_CLICK;
                        addClickCalls++;
                    }
                }
            }
        }

        if (hasAllHelpers && getCalls == 0 && addRecCalls == 0 && addCatCalls == 0 && addClickCalls == 0) {
            return false;
        }
        if (getCalls != 6 || addRecCalls != 6 || addCatCalls != 6 || addClickCalls != 7) {
            throw new IllegalStateException(
                    "Unexpected AdAstraJeiPlugin call counts: get=" + getCalls + " addRec=" + addRecCalls
                            + " addCat=" + addCatCalls + " addClick=" + addClickCalls);
        }

        if (!hasMethod(cn, H_GET_RECIPES, H_GET_RECIPES_DESC)) {
            cn.methods.add(buildGetSyncedRecipeHolders());
        }
        if (!hasMethod(cn, H_ADD_RECIPES, H_ADD_RECIPES_DESC)) {
            cn.methods.add(buildJeiAddRecipes());
        }
        if (!hasMethod(cn, H_ADD_CATALYST, H_ADD_CATALYST_DESC)) {
            cn.methods.add(buildJeiAddCatalyst());
        }
        if (!hasMethod(cn, H_ADD_CLICK, H_ADD_CLICK_DESC)) {
            cn.methods.add(buildJeiAddClickArea());
        }

        verifyAndWrite(cn, path);
        return true;
    }

    public static void main(String[] args) throws Exception {
        // args: neoforge, plugin, cat0..cat5
        StringBuilder flags = new StringBuilder();
        flags.append(patchNeoForge(Path.of(args[0])) ? '1' : '0');
        flags.append(patchPlugin(Path.of(args[1])) ? '1' : '0');
        for (int i = 2; i < args.length; i++) {
            flags.append(patchCategory(Path.of(args[i])) ? '1' : '0');
        }
        System.out.println(flags);
    }
}
"""


def find_asm_cp(asm_dir_arg: str | None) -> str:
    candidates: list[Path] = []
    if asm_dir_arg:
        candidates.append(Path(asm_dir_arg))
    env_dir = os.environ.get("OALGO_ASM_DIR")
    if env_dir:
        candidates.append(Path(env_dir))
    local_app = os.environ.get("LOCALAPPDATA")
    if local_app:
        candidates.append(Path(local_app) / "OalgoCraft" / "_client" / "libraries" / "org" / "ow2" / "asm")
    candidates.extend([
        Path(r"F:\oalgo_cli_test\libraries\org\ow2\asm"),
        Path(r"C:\Users\ludov\Documents\OalgoCraft Server\libraries\org\ow2\asm"),
        Path(r"C:\oalgocraft-boot\server-w22-jdk26\libraries\org\ow2\asm"),
    ])
    for base in candidates:
        if base.is_dir():
            jars = sorted(str(j) for j in base.rglob("*.jar"))
            if any("asm-tree" in j for j in jars) and any("asm-util" in j for j in jars):
                return os.pathsep.join(jars)
    raise FileNotFoundError("Could not locate OW2 ASM jars (asm, asm-tree, asm-util); pass --asm-dir")


def find_jdk() -> tuple[str, str]:
    javac = os.environ.get("OALGO_JAVAC_EXE") or shutil.which("javac")
    java = os.environ.get("OALGO_JAVA_EXE") or shutil.which("java")
    if javac and java and Path(javac).is_file() and Path(java).is_file():
        return javac, java
    for root in (Path(r"C:\Program Files\Eclipse Adoptium"), Path(r"C:\oalgocraft\_build")):
        if root.is_dir():
            for jc in sorted(root.rglob("javac.exe"), reverse=True):
                jv = jc.with_name("java.exe")
                if jv.is_file():
                    return str(jc), str(jv)
    raise FileNotFoundError("JDK javac/java not found")


def compile_helper(tmp: Path, asm_cp: str, javac: str) -> str:
    src = tmp / "PatchAdAstraJeiAndFluidCap.java"
    src.write_text(JAVA_SRC, encoding="utf-8")
    r = subprocess.run([javac, "-cp", asm_cp, "-d", str(tmp), str(src)], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"javac failed:\n{r.stderr}")
    return f"{asm_cp}{os.pathsep}{tmp}"


def collect_targets(paths: list[str]) -> list[Path]:
    out: list[Path] = []
    seen: set[Path] = set()
    for raw in paths:
        p = Path(raw)
        if p.is_file():
            rp = p.resolve()
            if rp not in seen:
                seen.add(rp)
                out.append(rp)
        elif p.is_dir():
            for cand in sorted(p.glob("*.jar")):
                try:
                    with zipfile.ZipFile(cand, "r") as z:
                        if NEOFORGE_CLASS not in z.namelist():
                            continue
                except zipfile.BadZipFile:
                    continue
                rp = cand.resolve()
                if rp not in seen:
                    seen.add(rp)
                    out.append(rp)
    return out


def atomic_replace(src: Path, dst: Path) -> None:
    for attempt in range(8):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if attempt == 7:
                raise
            time.sleep(0.5)


def process_jar(jar_path: Path, cp: str, java: str, apply: bool, tmp: Path) -> int:
    with zipfile.ZipFile(jar_path, "r") as z:
        names = set(z.namelist())
        for c in ALL_CLASSES:
            if c not in names:
                raise RuntimeError(f"{c} not found in {jar_path}")
        raw = {c: z.read(c) for c in ALL_CLASSES}

    files = {c: tmp / f"{idx}_{Path(c).name}" for idx, c in enumerate(ALL_CLASSES)}
    for c, f in files.items():
        f.write_bytes(raw[c])

    cmd = [java, "-cp", cp, "PatchAdAstraJeiAndFluidCap"] + [str(files[c]) for c in ALL_CLASSES]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"ASM patcher failed on {jar_path}:\n{res.stdout}\n{res.stderr}")

    flags = res.stdout.strip()
    if len(flags) != len(ALL_CLASSES):
        raise RuntimeError(f"Unexpected ASM output: {flags!r}")
    changed = [c for c, bit in zip(ALL_CLASSES, flags) if bit == "1"]
    if not changed:
        print(f"ALREADY_PATCHED: {jar_path}")
        return 0
    if not apply:
        print(f"UNPATCHED: {jar_path} ({', '.join(Path(c).stem for c in changed)})")
        return 1

    new_bytes = {c: files[c].read_bytes() for c in changed}
    out_fd, out_name = tempfile.mkstemp(prefix=".p3g_adastra_", suffix=".jar", dir=str(jar_path.parent))
    os.close(out_fd)
    out_path = Path(out_name)
    try:
        meta_expected: list[tuple[str, int, int, int]] = []
        seen: set[str] = set()
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(out_path, "w") as zout:
            for info in zin.infolist():
                if SIG_RE.match(info.filename):
                    continue
                if info.filename in seen:
                    continue
                seen.add(info.filename)
                data = new_bytes.get(info.filename)
                if data is None:
                    data = zin.read(info.filename)
                zi = zipfile.ZipInfo(info.filename, date_time=info.date_time or ENTRY_TIME)
                zi.external_attr = info.external_attr
                if info.is_dir():
                    zi.compress_type = zipfile.ZIP_STORED
                    zout.writestr(zi, b"")
                    meta_expected.append((zi.filename, 0, 0, zipfile.ZIP_STORED))
                elif info.compress_type == zipfile.ZIP_STORED:
                    zi.compress_type = zipfile.ZIP_STORED
                    zout.writestr(zi, data)
                    meta_expected.append((zi.filename, len(data), zlib.crc32(data) & 0xFFFFFFFF, zipfile.ZIP_STORED))
                else:
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(zi, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL)
                    meta_expected.append((zi.filename, len(data), zlib.crc32(data) & 0xFFFFFFFF, zipfile.ZIP_DEFLATED))

        with zipfile.ZipFile(out_path, "r") as zv:
            bad = zv.testzip()
            if bad is not None:
                raise RuntimeError(f"testzip failed on {bad}")
            actual = [(i.filename, i.file_size, i.CRC & 0xFFFFFFFF, i.compress_type) for i in zv.infolist()]
            if actual != meta_expected:
                raise RuntimeError("Archive entry verification mismatch")
        atomic_replace(out_path, jar_path)
        sizes = ", ".join(f"{Path(c).name} {len(raw[c])}->{len(new_bytes[c])}B" for c in changed)
        print(f"PATCHED: {jar_path} ({len(changed)} classes: {sizes})")
        return 0
    finally:
        if out_path.exists():
            try:
                out_path.unlink()
            except OSError:
                pass


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--check", action="store_true")
    ap.add_argument("targets", nargs="+", help="mods directory or adastra jar path(s)")
    ap.add_argument("--asm-dir", default=None)
    args = ap.parse_args()

    jars = collect_targets(args.targets)
    if not jars:
        print(f"ERROR: No {TARGET_JAR} found in {args.targets}", file=sys.stderr)
        return 2

    try:
        asm_cp = find_asm_cp(args.asm_dir)
        javac, java = find_jdk()
        with tempfile.TemporaryDirectory(prefix="p3g_adastra_") as td:
            cp = compile_helper(Path(td), asm_cp, javac)
            rc = 0
            for j in jars:
                r = process_jar(j, cp, java, args.apply, Path(td))
                if r > rc:
                    rc = r
            return rc
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
