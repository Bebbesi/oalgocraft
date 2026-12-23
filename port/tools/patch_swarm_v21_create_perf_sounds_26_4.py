#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Create-Suite-26.4.jar:
Create Mega-Perf (JEI plugin + RuntimeDataGenerator) & Zero-Warnings (missing OGG sounds).

Preserves ALL prior Create-Suite fixes (#284, #297, #306, #337, #340, #343, #350).

Optimizations & fixes (ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS + explicit FrameNodes only):
  1. Synthesize com/simibubi/create/compat/jei/OalgoCreateJeiPerf:
     - condenseBlockCuttingRecipes(List): O(N) HashMap<Object, CondensedBlockCuttingRecipe>
       keyed by Item (single-item) / List<Item> (multi-item), replacing BlockCuttingCategory's
       O(N^2) nested ItemHelper.matchIngredients scan across 14,406 stonecutter recipes.
     - removeMatchingRecipes(List, List) & addExcludingRecipes(List, List, List, Class):
       O(N + M) indexed replacements for CreateRecipeCategory$Builder.{removeRecipes,
       addTypedRecipesExcluding} O(N*M) linear scans.
     - hasFluidProvider(ItemStack), isFullSingleTank(int, ResourceHandler, FluidStack),
       and candidateFluids(Collection, int, FluidStack): fast-skip ~59,000 non-fluid JEI
       items, skip full single-tank containers (e.g. 1,000+ filled buckets), and O(1) index
       fluids by Fluid for SpoutCategory & ItemDrainCategory.
  2. SpoutCategory.consumeRecipes & ItemDrainCategory.consumeRecipes:
     - Fast-skip non-fluid-capable items via OalgoCreateJeiPerf.hasFluidProvider(stack).
     - Query Capabilities.Fluid.ITEM.getCapability(stack, TransferHelper.oalgo$forStack(stack))
       directly (avoiding ItemAccess.getCapability's ItemResource.of + toStack allocations)
       while preserving both TransferHelper.oalgo$forStack calls (#343 compatible).
     - In SpoutCategory: hoist GenericItemFilling.isFluidHandlerValid(stack, fhi) before
       the fluid loop, skip full single-tank containers, and use candidateFluids O(1) index.
  3. RuntimeDataGenerator (+ StandardBuilder + CreateCentralKitchen RuntimeDataGeneratorMixin):
     - Add lazy-cached oalgo$getRecipeCodec() and oalgo$getRegistryOps() on RuntimeDataGenerator
       to eliminate 1,746x repeated RegistryAccess.fromRegistryOfRegistries + RegistryOps.create +
       ConditionalOps.createConditionalCodecWithConditions rebuilds during world create.
     - Add O(1) substring fast-reject (wood / _log / _stem / _hyphae / _block) at entry of
       RuntimeDataGenerator.cuttingRecipes(Identifier), skipping >95% of 50,000+ items before
       running 3 regexes and 2 Identifier allocations.
  4. Missing OGG sounds (4 SoundManager WARNs -> 0):
     - assets/createnuclear/sounds.json: remap alarm/reactor_alarm -> createnuclear:alarm/alarm.
     - assets/createbionics/sounds.json: remap matchbox_idle_{5,6,7} -> matchbox_idle_{1,2,3}.

Strict bytecode/JSON precondition guards return exit code 2 on mismatch.
Deterministic ZIP timestamps (1980-01-01 00:00:00), sorted entries, META-INF/jarjar/*.jar ZIP_STORED.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import zipfile

ZIP_DT = (1980, 1, 1, 0, 0, 0)

PERF_HELPER_REL = "com/simibubi/create/compat/jei/OalgoCreateJeiPerf.class"

TARGET_CLASSES: tuple[str, ...] = (
    "com/simibubi/create/compat/jei/category/BlockCuttingCategory.class",
    "com/simibubi/create/compat/jei/category/SpoutCategory.class",
    "com/simibubi/create/compat/jei/category/ItemDrainCategory.class",
    "com/simibubi/create/compat/jei/category/CreateRecipeCategory$Builder.class",
    "com/simibubi/create/foundation/data/RuntimeDataGenerator.class",
    "com/simibubi/create/foundation/data/RuntimeDataGenerator$StandardBuilder.class",
    "plus/dragons/createcentralkitchen/mixin/farmersdelight/RuntimeDataGeneratorMixin.class",
)

SOUNDS_CN_REL = "assets/createnuclear/sounds.json"
SOUNDS_CB_REL = "assets/createbionics/sounds.json"

CB_SOUND_REMAPS: dict[str, tuple[str, str]] = {
    "matchbox_idle_5": ("createbionics:matchbox_idle_5", "createbionics:matchbox_idle_1"),
    "matchbox_idle_6": ("createbionics:matchbox_idle_6", "createbionics:matchbox_idle_2"),
    "matchbox_idle_7": ("createbionics:matchbox_idle_7", "createbionics:matchbox_idle_3"),
}

JAVA_PATCHER_SRC = r'''
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import java.nio.file.*;
import java.util.*;

public final class V21CreatePerfPatcher {
    static final int RC_OK = 0;
    static final int RC_NEEDS_PATCH = 1;
    static final int RC_PRECOND_FAIL = 2;

    static final String PERF_OWNER = "com/simibubi/create/compat/jei/OalgoCreateJeiPerf";
    static final String PERF_REL = PERF_OWNER + ".class";

    static final String BLOCK_CUT_OWNER = "com/simibubi/create/compat/jei/category/BlockCuttingCategory";
    static final String CONDENSED_OWNER = BLOCK_CUT_OWNER + "$CondensedBlockCuttingRecipe";
    static final String SPOUT_OWNER = "com/simibubi/create/compat/jei/category/SpoutCategory";
    static final String DRAIN_OWNER = "com/simibubi/create/compat/jei/category/ItemDrainCategory";
    static final String BUILDER_OWNER = "com/simibubi/create/compat/jei/category/CreateRecipeCategory$Builder";
    static final String CREATE_JEI_OWNER = "com/simibubi/create/compat/jei/CreateJEI";
    static final String RDG_OWNER = "com/simibubi/create/foundation/data/RuntimeDataGenerator";
    static final String RDG_BUILDER_OWNER = RDG_OWNER + "$StandardBuilder";
    static final String RDG_MIXIN_OWNER = "plus/dragons/createcentralkitchen/mixin/farmersdelight/RuntimeDataGeneratorMixin";

    static final String TH_OWNER = "com/simibubi/create/foundation/transfer/TransferHelper";
    static final String GIF_OWNER = "com/simibubi/create/content/fluids/transfer/GenericItemFilling";
    static final String CRH_OWNER = "com/simibubi/create/foundation/data/datagen/CreateRecipeHelper";
    static final String CRA_OWNER = "com/simibubi/create/foundation/recipe/CreateRecipeAccess";

    static final String IS_OWNER = "net/minecraft/world/item/ItemStack";
    static final String ITEM_OWNER = "net/minecraft/world/item/Item";
    static final String ING_OWNER = "net/minecraft/world/item/crafting/Ingredient";
    static final String RECIPE_OWNER = "net/minecraft/world/item/crafting/Recipe";
    static final String HOLDER_RECIPE_OWNER = "net/minecraft/world/item/crafting/RecipeHolder";
    static final String RTYPE_OWNER = "net/minecraft/world/item/crafting/RecipeType";
    static final String PLACEMENT_OWNER = "net/minecraft/world/item/crafting/PlacementInfo";
    static final String HOLDER_OWNER = "net/minecraft/core/Holder";
    static final String HOLDER_SET_OWNER = "net/minecraft/core/HolderSet";
    static final String IDENT_OWNER = "net/minecraft/resources/Identifier";
    static final String MC_OWNER = "net/minecraft/client/Minecraft";
    static final String CLEVEL_OWNER = "net/minecraft/client/multiplayer/ClientLevel";
    static final String REG_ACCESS_OWNER = "net/minecraft/core/RegistryAccess";
    static final String REG_ACCESS_FROZEN = "net/minecraft/core/RegistryAccess$Frozen";
    static final String REG_OPS_OWNER = "net/minecraft/resources/RegistryOps";
    static final String BUILTIN_REG_OWNER = "net/minecraft/core/registries/BuiltInRegistries";
    static final String REGISTRY_OWNER = "net/minecraft/core/Registry";
    static final String HG_PROVIDER_OWNER = "net/minecraft/core/HolderGetter$Provider";
    static final String HL_PROVIDER_OWNER = "net/minecraft/core/HolderLookup$Provider";
    static final String CODEC_OWNER = "com/mojang/serialization/Codec";
    static final String DYN_OPS_OWNER = "com/mojang/serialization/DynamicOps";
    static final String JSON_OPS_OWNER = "com/mojang/serialization/JsonOps";
    static final String COND_OPS_OWNER = "net/neoforged/neoforge/common/conditions/ConditionalOps";

    static final String IA_OWNER = "net/neoforged/neoforge/transfer/access/ItemAccess";
    static final String RH_OWNER = "net/neoforged/neoforge/transfer/ResourceHandler";
    static final String CAP_FLUID_OWNER = "net/neoforged/neoforge/capabilities/Capabilities$Fluid";
    static final String ICAP_OWNER = "net/neoforged/neoforge/capabilities/ItemCapability";
    static final String FS_OWNER = "net/neoforged/neoforge/fluids/FluidStack";
    static final String FLUID_OWNER = "net/minecraft/world/level/material/Fluid";

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            System.err.println("Usage: V21CreatePerfPatcher <check|apply> <inDir> <outDir>");
            System.exit(RC_PRECOND_FAIL);
        }
        boolean checkOnly = "check".equals(args[0]);
        if (!checkOnly && !"apply".equals(args[0])) {
            System.err.println("PRECOND_FAIL: invalid mode " + args[0]);
            System.exit(RC_PRECOND_FAIL);
        }
        Path inDir = Paths.get(args[1]);
        Path outDir = Paths.get(args[2]);

        int[] st = new int[8];
        st[0] = patchPerfHelper(inDir, outDir, checkOnly);
        st[1] = patchBlockCuttingCategory(inDir, outDir, checkOnly);
        st[2] = patchCreateRecipeCategoryBuilder(inDir, outDir, checkOnly);
        st[3] = patchSpoutCategory(inDir, outDir, checkOnly);
        st[4] = patchItemDrainCategory(inDir, outDir, checkOnly);
        st[5] = patchRuntimeDataGenerator(inDir, outDir, checkOnly);
        st[6] = patchStandardBuilder(inDir, outDir, checkOnly);
        st[7] = patchRdgMixin(inDir, outDir, checkOnly);

        boolean needsPatch = false;
        for (int i = 0; i < st.length; i++) {
            if (st[i] == RC_PRECOND_FAIL) {
                System.err.println("PRECOND_FAIL: step " + i);
                System.exit(RC_PRECOND_FAIL);
            }
            if (st[i] == RC_NEEDS_PATCH) needsPatch = true;
        }
        if (checkOnly) {
            if (!needsPatch) {
                System.out.println("CHECK_OK: OalgoCreateJeiPerf + BlockCutting + Builder + Spout + ItemDrain + RuntimeDataGenerator(x3) patched");
                System.exit(RC_OK);
            }
            System.out.println("CHECK_NEEDS_PATCH: statuses=" + Arrays.toString(st));
            System.exit(RC_NEEDS_PATCH);
        }
        System.exit(RC_OK);
    }

    static ClassNode readClass(Path p, ClassReader[] crOut) throws Exception {
        byte[] raw = Files.readAllBytes(p);
        ClassReader cr = new ClassReader(raw);
        if (crOut != null) crOut[0] = cr;
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        return cn;
    }

    static void writeClass(Path outDir, String rel, ClassReader cr, ClassNode cn) throws Exception {
        ClassWriter cw = cr != null
                ? new ClassWriter(cr, ClassWriter.COMPUTE_MAXS)
                : new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Path dest = outDir.resolve(rel);
        Files.createDirectories(dest.getParent());
        Files.write(dest, cw.toByteArray());
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) return m;
        }
        return null;
    }

    static AbstractInsnNode firstReal(MethodNode mn) {
        AbstractInsnNode c = mn.instructions.getFirst();
        while (c != null && (c instanceof LabelNode || c instanceof LineNumberNode || c instanceof FrameNode)) {
            c = c.getNext();
        }
        return c;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode c = n == null ? null : n.getNext();
        while (c != null && (c instanceof LabelNode || c instanceof LineNumberNode || c instanceof FrameNode)) {
            c = c.getNext();
        }
        return c;
    }

    static boolean callsOwnerMethod(MethodNode mn, String owner, String name) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode) {
                MethodInsnNode mi = (MethodInsnNode) n;
                if (owner.equals(mi.owner) && name.equals(mi.name)) return true;
            }
        }
        return false;
    }

    // -------------------------------------------------------------------------
    // Step 0: Synthesize com/simibubi/create/compat/jei/OalgoCreateJeiPerf
    // -------------------------------------------------------------------------
    static byte[] buildPerfHelperBytes() {
        ClassNode cn = new ClassNode();
        cn.version = Opcodes.V21;
        cn.access = Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER;
        cn.name = PERF_OWNER;
        cn.superName = "java/lang/Object";

        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE, "providersInit", "Z", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE, "fluidProviders", "Ljava/util/Map;", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE, "lastFluidsRef", "Ljava/util/Collection;", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE, "lastFluidIndex", "Ljava/util/HashMap;", null, null));

        // private <init>()
        MethodNode init = new MethodNode(Opcodes.ACC_PRIVATE, "<init>", "()V", null, null);
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        init.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        init.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(init);

        cn.methods.add(buildHasFluidProviderMethod());
        cn.methods.add(buildIsFullSingleTankMethod());
        cn.methods.add(buildCandidateFluidsMethod());
        cn.methods.add(buildCondenseBlockCuttingMethod());
        cn.methods.add(buildRemoveMatchingRecipesMethod());
        cn.methods.add(buildAddExcludingRecipesMethod());

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    // public static boolean hasFluidProvider(ItemStack stack)
    static MethodNode buildHasFluidProviderMethod() {
        MethodNode mn = new MethodNode(
                Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
                "hasFluidProvider", "(L" + IS_OWNER + ";)Z", null, null
        );
        LabelNode lCheckMap = new LabelNode();
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lAfterTry = new LabelNode();
        LabelNode lRetTrue = new LabelNode();

        mn.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, "java/lang/Throwable"));

        // if (stack == null || stack.isEmpty()) return false;
        LabelNode lNonEmpty = new LabelNode();
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lNonEmpty));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IS_OWNER, "isEmpty", "()Z", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lCheckMap));
        mn.instructions.add(lNonEmpty);
        mn.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));

        // if (!providersInit) { try { Field f = ItemCapability.class.getDeclaredField("providers"); f.setAccessible(true); fluidProviders = (Map) f.get(Capabilities$Fluid.ITEM); } catch (Throwable ignored) {} providersInit = true; }
        mn.instructions.add(lCheckMap);
        mn.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, PERF_OWNER, "providersInit", "Z"));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNE, lAfterTry));

        mn.instructions.add(lTryStart);
        mn.instructions.add(new LdcInsnNode(Type.getObjectType(ICAP_OWNER)));
        mn.instructions.add(new LdcInsnNode("providers"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getDeclaredField", "(Ljava/lang/String;)Ljava/lang/reflect/Field;", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Field", "setAccessible", "(Z)V", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, CAP_FLUID_OWNER, "ITEM", "L" + ICAP_OWNER + ";"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Field", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Map"));
        mn.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, PERF_OWNER, "fluidProviders", "Ljava/util/Map;"));
        mn.instructions.add(lTryEnd);
        mn.instructions.add(new JumpInsnNode(Opcodes.GOTO, lCatch));

        // Catch / finally set providersInit = true
        mn.instructions.add(lCatch);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{IS_OWNER}, 1, new Object[]{"java/lang/Throwable"}));
        // Wait: lTryEnd jumped here with empty stack! Use separate label for after-catch!
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        LabelNode lInitDone = new LabelNode();
        mn.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, "java/lang/Throwable"));

        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lNonEmpty));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IS_OWNER, "isEmpty", "()Z", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lCheckMap));
        mn.instructions.add(lNonEmpty);
        mn.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));

        mn.instructions.add(lCheckMap);
        mn.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, PERF_OWNER, "providersInit", "Z"));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNE, lAfterTry));

        mn.instructions.add(lTryStart);
        mn.instructions.add(new LdcInsnNode(Type.getObjectType(ICAP_OWNER)));
        mn.instructions.add(new LdcInsnNode("providers"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "getDeclaredField", "(Ljava/lang/String;)Ljava/lang/reflect/Field;", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Field", "setAccessible", "(Z)V", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, CAP_FLUID_OWNER, "ITEM", "L" + ICAP_OWNER + ";"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/reflect/Field", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Map"));
        mn.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, PERF_OWNER, "fluidProviders", "Ljava/util/Map;"));
        mn.instructions.add(lTryEnd);
        mn.instructions.add(new JumpInsnNode(Opcodes.GOTO, lInitDone));

        mn.instructions.add(lCatch);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{IS_OWNER}, 1, new Object[]{"java/lang/Throwable"}));
        mn.instructions.add(new InsnNode(Opcodes.POP));

        mn.instructions.add(lInitDone);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{IS_OWNER}, 0, new Object[0]));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_1));
        mn.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, PERF_OWNER, "providersInit", "Z"));

        mn.instructions.add(lAfterTry);
        mn.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, PERF_OWNER, "fluidProviders", "Ljava/util/Map;"));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lRetTrue));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IS_OWNER, "getItem", "()L" + ITEM_OWNER + ";", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "containsKey", "(Ljava/lang/Object;)Z", true));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));

        mn.instructions.add(lRetTrue);
        mn.instructions.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{"java/util/Map"}, 0, null));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_1));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));
        return mn;
    }

    // public static boolean isFullSingleTank(int tanks, ResourceHandler fhi, FluidStack fluidInTank)
    static MethodNode buildIsFullSingleTankMethod() {
        MethodNode mn = new MethodNode(
                Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
                "isFullSingleTank", "(IL" + RH_OWNER + ";L" + FS_OWNER + ";)Z", null, null
        );
        LabelNode lFalse = new LabelNode();
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 0));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_1));
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lFalse));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FS_OWNER, "isEmpty", "()Z", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNE, lFalse));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FS_OWNER, "getAmount", "()I", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, TH_OWNER, "getTankCapacity", "(L" + RH_OWNER + ";I)I", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPLT, lFalse));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_1));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));
        mn.instructions.add(lFalse);
        mn.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));
        return mn;
    }

    // public static Collection candidateFluids(Collection allFluids, int tanks, FluidStack fluidInTank)
    static MethodNode buildCandidateFluidsMethod() {
        MethodNode mn = new MethodNode(
                Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
                "candidateFluids", "(Ljava/util/Collection;IL" + FS_OWNER + ";)Ljava/util/Collection;", null, null
        );
        LabelNode lReturnAll = new LabelNode();
        LabelNode lHaveIndex = new LabelNode();
        LabelNode lBuildLoop = new LabelNode();
        LabelNode lBuildDone = new LabelNode();
        LabelNode lHaveBucket = new LabelNode();
        LabelNode lReturnEmpty = new LabelNode();

        // if (tanks != 1 || fluidInTank.isEmpty()) return allFluids;
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_1));
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lReturnAll));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FS_OWNER, "isEmpty", "()Z", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNE, lReturnAll));

        // HashMap idx = (lastFluidsRef == allFluids) ? lastFluidIndex : null;
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, PERF_OWNER, "lastFluidsRef", "Ljava/util/Collection;"));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lBuildDone)); // reuse label? NO, build fresh!
        mn.instructions.clear();

        LabelNode lNeedBuild = new LabelNode();
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_1));
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lReturnAll));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FS_OWNER, "isEmpty", "()Z", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNE, lReturnAll));

        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, PERF_OWNER, "lastFluidsRef", "Ljava/util/Collection;"));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ACMPNE, lNeedBuild));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, PERF_OWNER, "lastFluidIndex", "Ljava/util/HashMap;"));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lHaveIndex));

        mn.instructions.add(lNeedBuild);
        mn.instructions.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{"java/util/Collection", Opcodes.INTEGER, FS_OWNER}, 0, new Object[0]));
        mn.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/util/HashMap"));
        mn.instructions.add(new InsnNode(Opcodes.DUP));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/HashMap", "<init>", "()V", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));

        mn.instructions.add(lBuildLoop);
        mn.instructions.add(new FrameNode(
                Opcodes.F_FULL, 5,
                new Object[]{"java/util/Collection", Opcodes.INTEGER, FS_OWNER, "java/util/HashMap", "java/util/Iterator"},
                0, new Object[0]
        ));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lBuildDone));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, FS_OWNER));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 5));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FS_OWNER, "getFluid", "()L" + FLUID_OWNER + ";", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 6));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/ArrayList"));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 7));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 7));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lHaveBucket));
        mn.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        mn.instructions.add(new InsnNode(Opcodes.DUP));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_2));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 7));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 7));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        mn.instructions.add(new InsnNode(Opcodes.POP));

        mn.instructions.add(lHaveBucket);
        mn.instructions.add(new FrameNode(
                Opcodes.F_FULL, 8,
                new Object[]{"java/util/Collection", Opcodes.INTEGER, FS_OWNER, "java/util/HashMap", "java/util/Iterator", FS_OWNER, FLUID_OWNER, "java/util/ArrayList"},
                0, new Object[0]
        ));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 7));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        mn.instructions.add(new InsnNode(Opcodes.POP));
        mn.instructions.add(new JumpInsnNode(Opcodes.GOTO, lBuildLoop));

        mn.instructions.add(lBuildDone);
        mn.instructions.add(new FrameNode(
                Opcodes.F_FULL, 4,
                new Object[]{"java/util/Collection", Opcodes.INTEGER, FS_OWNER, "java/util/HashMap"},
                0, new Object[0]
        ));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, PERF_OWNER, "lastFluidIndex", "Ljava/util/HashMap;"));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, PERF_OWNER, "lastFluidsRef", "Ljava/util/Collection;"));

        mn.instructions.add(lHaveIndex);
        mn.instructions.add(new FrameNode(
                Opcodes.F_FULL, 4,
                new Object[]{"java/util/Collection", Opcodes.INTEGER, FS_OWNER, "java/util/HashMap"},
                0, new Object[0]
        ));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FS_OWNER, "getFluid", "()L" + FLUID_OWNER + ";", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Collection"));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lReturnEmpty));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        mn.instructions.add(new InsnNode(Opcodes.ARETURN));

        mn.instructions.add(lReturnEmpty);
        mn.instructions.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{"java/util/Collection"}, 0, null));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Collections", "emptyList", "()Ljava/util/List;", false));
        mn.instructions.add(new InsnNode(Opcodes.ARETURN));

        mn.instructions.add(lReturnAll);
        mn.instructions.add(new FrameNode(
                Opcodes.F_FULL, 3,
                new Object[]{"java/util/Collection", Opcodes.INTEGER, FS_OWNER},
                0, new Object[0]
        ));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new InsnNode(Opcodes.ARETURN));
        return mn;
    }

    // public static List condenseBlockCuttingRecipes(List recipes)
    static MethodNode buildCondenseBlockCuttingMethod() {
        MethodNode mn = new MethodNode(
                Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
                "condenseBlockCuttingRecipes", "(Ljava/util/List;)Ljava/util/List;", null, null
        );
        // locals: 0=recipes, 1=condensed(ArrayList), 2=byKey(HashMap), 3=iter, 4=holder, 5=ing, 6=stacks(ItemStack[]), 7=len, 8=key(Object), 9=list/existing, 10=i
        LabelNode lLoop = new LabelNode();
        LabelNode lMulti = new LabelNode();
        LabelNode lMultiLoop = new LabelNode();
        LabelNode lHaveKey = new LabelNode();
        LabelNode lNotFound = new LabelNode();
        LabelNode lEnd = new LabelNode();

        mn.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        mn.instructions.add(new InsnNode(Opcodes.DUP));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));

        mn.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/util/HashMap"));
        mn.instructions.add(new InsnNode(Opcodes.DUP));
        mn.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 16));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_2));
        mn.instructions.add(new InsnNode(Opcodes.ISHR));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/HashMap", "<init>", "(I)V", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));

        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));

        mn.instructions.add(lLoop);
        mn.instructions.add(new FrameNode(
                Opcodes.F_FULL, 4,
                new Object[]{"java/util/List", "java/util/ArrayList", "java/util/HashMap", "java/util/Iterator"},
                0, new Object[0]
        ));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lEnd));

        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, HOLDER_RECIPE_OWNER));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));

        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, HOLDER_RECIPE_OWNER, "value", "()L" + RECIPE_OWNER + ";", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CRH_OWNER, "getIngredients", "(L" + RECIPE_OWNER + ";)Ljava/util/List;", false));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, ING_OWNER));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 5));

        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CRH_OWNER, "getItems", "(L" + ING_OWNER + ";)[L" + IS_OWNER + ";", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 6));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        mn.instructions.add(new InsnNode(Opcodes.ARRAYLENGTH));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, 7));

        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 7));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_1));
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPNE, lMulti));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new InsnNode(Opcodes.AALOAD));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IS_OWNER, "getItem", "()L" + ITEM_OWNER + ";", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 8));
        mn.instructions.add(new JumpInsnNode(Opcodes.GOTO, lHaveKey));

        mn.instructions.add(lMulti);
        mn.instructions.add(new FrameNode(
                Opcodes.F_FULL, 8,
                new Object[]{"java/util/List", "java/util/ArrayList", "java/util/HashMap", "java/util/Iterator", HOLDER_RECIPE_OWNER, ING_OWNER, "[L" + IS_OWNER + ";", Opcodes.INTEGER},
                0, new Object[0]
        ));
        mn.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        mn.instructions.add(new InsnNode(Opcodes.DUP));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 7));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 9));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, 10));

        mn.instructions.add(lMultiLoop);
        mn.instructions.add(new FrameNode(
                Opcodes.F_FULL, 11,
                new Object[]{"java/util/List", "java/util/ArrayList", "java/util/HashMap", "java/util/Iterator", HOLDER_RECIPE_OWNER, ING_OWNER, "[L" + IS_OWNER + ";", Opcodes.INTEGER, Opcodes.TOP, "java/util/ArrayList", Opcodes.INTEGER},
                0, new Object[0]
        ));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 10));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 7));
        LabelNode lMultiDone = new LabelNode();
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lMultiDone));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 9));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 10));
        mn.instructions.add(new InsnNode(Opcodes.AALOAD));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IS_OWNER, "getItem", "()L" + ITEM_OWNER + ";", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        mn.instructions.add(new InsnNode(Opcodes.POP));
        mn.instructions.add(new IincInsnNode(10, 1));
        mn.instructions.add(new JumpInsnNode(Opcodes.GOTO, lMultiLoop));

        mn.instructions.add(lMultiDone);
        mn.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 9));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 8));

        mn.instructions.add(lHaveKey);
        mn.instructions.add(new FrameNode(
                Opcodes.F_FULL, 9,
                new Object[]{"java/util/List", "java/util/ArrayList", "java/util/HashMap", "java/util/Iterator", HOLDER_RECIPE_OWNER, ING_OWNER, "[L" + IS_OWNER + ";", Opcodes.INTEGER, "java/lang/Object"},
                0, new Object[0]
        ));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, CONDENSED_OWNER));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 9));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 9));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lNotFound));

        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 9));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, HOLDER_RECIPE_OWNER, "value", "()L" + RECIPE_OWNER + ";", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, BLOCK_CUT_OWNER, "getResultItem", "(L" + RECIPE_OWNER + ";)L" + IS_OWNER + ";", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CONDENSED_OWNER, "addOutput", "(L" + IS_OWNER + ";)V", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        mn.instructions.add(lNotFound);
        mn.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        mn.instructions.add(new TypeInsnNode(Opcodes.NEW, CONDENSED_OWNER));
        mn.instructions.add(new InsnNode(Opcodes.DUP));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, CONDENSED_OWNER, "<init>", "(L" + ING_OWNER + ";)V", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 9));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 9));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, HOLDER_RECIPE_OWNER, "value", "()L" + RECIPE_OWNER + ";", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, BLOCK_CUT_OWNER, "getResultItem", "(L" + RECIPE_OWNER + ";)L" + IS_OWNER + ";", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CONDENSED_OWNER, "addOutput", "(L" + IS_OWNER + ";)V", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 9));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        mn.instructions.add(new InsnNode(Opcodes.POP));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new TypeInsnNode(Opcodes.NEW, HOLDER_RECIPE_OWNER));
        mn.instructions.add(new InsnNode(Opcodes.DUP));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, HOLDER_RECIPE_OWNER, "id", "()Lnet/minecraft/resources/ResourceKey;", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 9));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, HOLDER_RECIPE_OWNER, "<init>", "(Lnet/minecraft/resources/ResourceKey;L" + RECIPE_OWNER + ";)V", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        mn.instructions.add(new InsnNode(Opcodes.POP));
        mn.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        mn.instructions.add(lEnd);
        mn.instructions.add(new FrameNode(
                Opcodes.F_FULL, 4,
                new Object[]{"java/util/List", "java/util/ArrayList", "java/util/HashMap", "java/util/Iterator"},
                0, new Object[0]
        ));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new InsnNode(Opcodes.ARETURN));
        return mn;
    }

    // public static void removeMatchingRecipes(List target, List toRemove)
    static MethodNode buildRemoveMatchingRecipesMethod() {
        MethodNode mn = new MethodNode(
                Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
                "removeMatchingRecipes", "(Ljava/util/List;Ljava/util/List;)V", null, null
        );
        // locals: 0=target, 1=toRemove, 2=regAccess, 3=byOut(HashMap), 4=iter, 5=recipe, 6=outStack/cands, 7=ings, 8=item/opt, 9=bucket/probe, 10=i
        LabelNode lRet = new LabelNode();
        LabelNode lBuildLoop = new LabelNode();
        LabelNode lBuildDone = new LabelNode();
        LabelNode lHaveBucket = new LabelNode();
        LabelNode lFilterLoop = new LabelNode();
        LabelNode lCandLoop = new LabelNode();

        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNE, lRet));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNE, lRet));

        // ClientLevel level = Minecraft.getInstance().level; if (level == null) return;
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MC_OWNER, "getInstance", "()L" + MC_OWNER + ";", false));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, MC_OWNER, "level", "L" + CLEVEL_OWNER + ";"));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CLEVEL_OWNER, "registryAccess", "()L" + REG_ACCESS_OWNER + ";", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));

        // byOut = new HashMap()
        mn.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/util/HashMap"));
        mn.instructions.add(new InsnNode(Opcodes.DUP));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/HashMap", "<init>", "()V", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3));

        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));

        mn.instructions.add(lBuildLoop);
        mn.instructions.add(new FrameNode(
                Opcodes.F_FULL, 5,
                new Object[]{"java/util/List", "java/util/List", REG_ACCESS_OWNER, "java/util/HashMap", "java/util/Iterator"},
                0, new Object[0]
        ));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lBuildDone));

        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, HOLDER_RECIPE_OWNER));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, HOLDER_RECIPE_OWNER, "value", "()L" + RECIPE_OWNER + ";", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 5));

        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CRA_OWNER, "getResultItem", "(L" + RECIPE_OWNER + ";L" + HL_PROVIDER_OWNER + ";)L" + IS_OWNER + ";", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 6));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IS_OWNER, "isEmpty", "()Z", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNE, lBuildLoop));

        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, RECIPE_OWNER, "placementInfo", "()L" + PLACEMENT_OWNER + ";", true));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLACEMENT_OWNER, "ingredients", "()Ljava/util/List;", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 7));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 7));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNE, lBuildLoop));

        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IS_OWNER, "getItem", "()L" + ITEM_OWNER + ";", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 8));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/ArrayList"));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 9));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 9));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lHaveBucket));
        mn.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        mn.instructions.add(new InsnNode(Opcodes.DUP));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_2));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 9));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 9));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        mn.instructions.add(new InsnNode(Opcodes.POP));

        mn.instructions.add(lHaveBucket);
        mn.instructions.add(new FrameNode(
                Opcodes.F_FULL, 10,
                new Object[]{"java/util/List", "java/util/List", REG_ACCESS_OWNER, "java/util/HashMap", "java/util/Iterator", RECIPE_OWNER, IS_OWNER, "java/util/List", ITEM_OWNER, "java/util/ArrayList"},
                0, new Object[0]
        ));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 9));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 7));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, ING_OWNER));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        mn.instructions.add(new InsnNode(Opcodes.POP));
        mn.instructions.add(new JumpInsnNode(Opcodes.GOTO, lBuildLoop));

        // Filter target list
        mn.instructions.add(lBuildDone);
        mn.instructions.add(new FrameNode(
                Opcodes.F_FULL, 4,
                new Object[]{"java/util/List", "java/util/List", REG_ACCESS_OWNER, "java/util/HashMap"},
                0, new Object[0]
        ));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "isEmpty", "()Z", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNE, lRet));

        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));

        mn.instructions.add(lFilterLoop);
        mn.instructions.add(new FrameNode(
                Opcodes.F_FULL, 5,
                new Object[]{"java/util/List", "java/util/List", REG_ACCESS_OWNER, "java/util/HashMap", "java/util/Iterator"},
                0, new Object[0]
        ));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lRet));

        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, HOLDER_RECIPE_OWNER));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, HOLDER_RECIPE_OWNER, "value", "()L" + RECIPE_OWNER + ";", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 5));

        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CRA_OWNER, "getResultItem", "(L" + RECIPE_OWNER + ";L" + HL_PROVIDER_OWNER + ";)L" + IS_OWNER + ";", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IS_OWNER, "getItem", "()L" + ITEM_OWNER + ";", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 8));

        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/ArrayList"));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 6));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lFilterLoop));

        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, RECIPE_OWNER, "placementInfo", "()L" + PLACEMENT_OWNER + ";", true));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLACEMENT_OWNER, "ingredients", "()Ljava/util/List;", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 7));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 7));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNE, lFilterLoop));

        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 7));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, ING_OWNER));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ING_OWNER, "getSingleItem", "()Ljava/util/Optional;", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 8));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isEmpty", "()Z", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNE, lFilterLoop));

        mn.instructions.add(new TypeInsnNode(Opcodes.NEW, IS_OWNER));
        mn.instructions.add(new InsnNode(Opcodes.DUP));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, HOLDER_OWNER));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, IS_OWNER, "<init>", "(L" + HOLDER_OWNER + ";)V", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 9));

        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, 10));

        mn.instructions.add(lCandLoop);
        mn.instructions.add(new FrameNode(
                Opcodes.F_FULL, 11,
                new Object[]{"java/util/List", "java/util/List", REG_ACCESS_OWNER, "java/util/HashMap", "java/util/Iterator", RECIPE_OWNER, "java/util/ArrayList", "java/util/List", "java/util/Optional", IS_OWNER, Opcodes.INTEGER},
                0, new Object[0]
        ));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 10));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "size", "()I", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lFilterLoop));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 10));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "get", "(I)Ljava/lang/Object;", false));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, ING_OWNER));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 9));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ING_OWNER, "test", "(L" + IS_OWNER + ";)Z", false));
        LabelNode lCandNext = new LabelNode();
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lCandNext));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "remove", "()V", true));
        mn.instructions.add(new JumpInsnNode(Opcodes.GOTO, lFilterLoop));

        mn.instructions.add(lCandNext);
        mn.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        mn.instructions.add(new IincInsnNode(10, 1));
        mn.instructions.add(new JumpInsnNode(Opcodes.GOTO, lCandLoop));

        mn.instructions.add(lRet);
        mn.instructions.add(new FrameNode(
                Opcodes.F_FULL, 2,
                new Object[]{"java/util/List", "java/util/List"},
                0, new Object[0]
        ));
        mn.instructions.add(new InsnNode(Opcodes.RETURN));
        return mn;
    }

    // public static void addExcludingRecipes(List target, List toAdd, List excluded, Class recipeClass)
    static MethodNode buildAddExcludingRecipesMethod() {
        MethodNode mn = new MethodNode(
                Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
                "addExcludingRecipes", "(Ljava/util/List;Ljava/util/List;Ljava/util/List;Ljava/lang/Class;)V", null, null
        );
        // locals: 0=target, 1=toAdd, 2=excluded, 3=recipeClass, 4=excludedItems(HashSet), 5=customExcluded(ArrayList), 6=iter, 7=holder/ings, 8=ing/opt, 9=hs/probe, 10=i, 11=n
        LabelNode lExLoop = new LabelNode();
        LabelNode lExCustom = new LabelNode();
        LabelNode lHsLoop = new LabelNode();
        LabelNode lExDone = new LabelNode();
        LabelNode lAddLoop = new LabelNode();
        LabelNode lAddThis = new LabelNode();
        LabelNode lCustomLoop = new LabelNode();
        LabelNode lEnd = new LabelNode();

        mn.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/util/HashSet"));
        mn.instructions.add(new InsnNode(Opcodes.DUP));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/HashSet", "<init>", "()V", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));

        mn.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        mn.instructions.add(new InsnNode(Opcodes.DUP));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 5));

        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 6));

        mn.instructions.add(lExLoop);
        mn.instructions.add(new FrameNode(
                Opcodes.F_FULL, 7,
                new Object[]{"java/util/List", "java/util/List", "java/util/List", "java/lang/Class", "java/util/HashSet", "java/util/ArrayList", "java/util/Iterator"},
                0, new Object[0]
        ));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lExDone));

        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, HOLDER_RECIPE_OWNER));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, HOLDER_RECIPE_OWNER, "value", "()L" + RECIPE_OWNER + ";", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, RECIPE_OWNER, "placementInfo", "()L" + PLACEMENT_OWNER + ";", true));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLACEMENT_OWNER, "ingredients", "()Ljava/util/List;", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 7));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 7));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNE, lExLoop));

        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 7));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, ING_OWNER));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 8));

        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ING_OWNER, "isCustom", "()Z", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNE, lExCustom));

        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ING_OWNER, "getValues", "()L" + HOLDER_SET_OWNER + ";", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 9));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, 10));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 9));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, HOLDER_SET_OWNER, "size", "()I", true));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, 11));

        mn.instructions.add(lHsLoop);
        mn.instructions.add(new FrameNode(
                Opcodes.F_FULL, 12,
                new Object[]{"java/util/List", "java/util/List", "java/util/List", "java/lang/Class", "java/util/HashSet", "java/util/ArrayList", "java/util/Iterator", "java/util/List", ING_OWNER, HOLDER_SET_OWNER, Opcodes.INTEGER, Opcodes.INTEGER},
                0, new Object[0]
        ));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 10));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 11));
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lExLoop));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 9));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 10));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, HOLDER_SET_OWNER, "get", "(I)L" + HOLDER_OWNER + ";", true));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, HOLDER_OWNER, "value", "()Ljava/lang/Object;", true));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashSet", "add", "(Ljava/lang/Object;)Z", false));
        mn.instructions.add(new InsnNode(Opcodes.POP));
        mn.instructions.add(new IincInsnNode(10, 1));
        mn.instructions.add(new JumpInsnNode(Opcodes.GOTO, lHsLoop));

        mn.instructions.add(lExCustom);
        mn.instructions.add(new FrameNode(
                Opcodes.F_FULL, 9,
                new Object[]{"java/util/List", "java/util/List", "java/util/List", "java/lang/Class", "java/util/HashSet", "java/util/ArrayList", "java/util/Iterator", "java/util/List", ING_OWNER},
                0, new Object[0]
        ));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        mn.instructions.add(new InsnNode(Opcodes.POP));
        mn.instructions.add(new JumpInsnNode(Opcodes.GOTO, lExLoop));

        // Now iterate toAdd
        mn.instructions.add(lExDone);
        mn.instructions.add(new FrameNode(
                Opcodes.F_FULL, 6,
                new Object[]{"java/util/List", "java/util/List", "java/util/List", "java/lang/Class", "java/util/HashSet", "java/util/ArrayList"},
                0, new Object[0]
        ));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 6));

        mn.instructions.add(lAddLoop);
        mn.instructions.add(new FrameNode(
                Opcodes.F_FULL, 7,
                new Object[]{"java/util/List", "java/util/List", "java/util/List", "java/lang/Class", "java/util/HashSet", "java/util/ArrayList", "java/util/Iterator"},
                0, new Object[0]
        ));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lEnd));

        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, HOLDER_RECIPE_OWNER));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 7));

        // if (!recipeClass.isInstance(holder.value())) continue;
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 7));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, HOLDER_RECIPE_OWNER, "value", "()L" + RECIPE_OWNER + ";", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "isInstance", "(Ljava/lang/Object;)Z", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lAddLoop));

        // List ings = holder.value().placementInfo().ingredients();
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 7));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, HOLDER_RECIPE_OWNER, "value", "()L" + RECIPE_OWNER + ";", false));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, RECIPE_OWNER, "placementInfo", "()L" + PLACEMENT_OWNER + ";", true));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PLACEMENT_OWNER, "ingredients", "()Ljava/util/List;", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 8));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNE, lAddThis));

        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, ING_OWNER));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ING_OWNER, "getSingleItem", "()Ljava/util/Optional;", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 8));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isEmpty", "()Z", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNE, lAddThis));

        // Holder h = opt.get(); if (excludedItems.contains(h.value())) continue;
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, HOLDER_OWNER));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 8));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, HOLDER_OWNER, "value", "()Ljava/lang/Object;", true));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/HashSet", "contains", "(Ljava/lang/Object;)Z", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNE, lAddLoop));

        // Check customExcluded if non-empty
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "isEmpty", "()Z", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNE, lAddThis));

        mn.instructions.add(new TypeInsnNode(Opcodes.NEW, IS_OWNER));
        mn.instructions.add(new InsnNode(Opcodes.DUP));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 8));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, IS_OWNER, "<init>", "(L" + HOLDER_OWNER + ";)V", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 9));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, 10));

        mn.instructions.add(lCustomLoop);
        mn.instructions.add(new FrameNode(
                Opcodes.F_FULL, 11,
                new Object[]{"java/util/List", "java/util/List", "java/util/List", "java/lang/Class", "java/util/HashSet", "java/util/ArrayList", "java/util/Iterator", HOLDER_RECIPE_OWNER, HOLDER_OWNER, IS_OWNER, Opcodes.INTEGER},
                0, new Object[0]
        ));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 10));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "size", "()I", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lAddThis));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 10));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "get", "(I)Ljava/lang/Object;", false));
        mn.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, ING_OWNER));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 9));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ING_OWNER, "test", "(L" + IS_OWNER + ";)Z", false));
        mn.instructions.add(new JumpInsnNode(Opcodes.IFNE, lAddLoop));
        mn.instructions.add(new IincInsnNode(10, 1));
        mn.instructions.add(new JumpInsnNode(Opcodes.GOTO, lCustomLoop));

        mn.instructions.add(lAddThis);
        mn.instructions.add(new FrameNode(
                Opcodes.F_FULL, 8,
                new Object[]{"java/util/List", "java/util/List", "java/util/List", "java/lang/Class", "java/util/HashSet", "java/util/ArrayList", "java/util/Iterator", HOLDER_RECIPE_OWNER},
                0, new Object[0]
        ));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 7));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
        mn.instructions.add(new InsnNode(Opcodes.POP));
        mn.instructions.add(new JumpInsnNode(Opcodes.GOTO, lAddLoop));

        mn.instructions.add(lEnd);
        mn.instructions.add(new FrameNode(
                Opcodes.F_FULL, 7,
                new Object[]{"java/util/List", "java/util/List", "java/util/List", "java/lang/Class", "java/util/HashSet", "java/util/ArrayList", "java/util/Iterator"},
                0, new Object[0]
        ));
        mn.instructions.add(new InsnNode(Opcodes.RETURN));
        return mn;
    }

    static int patchPerfHelper(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        byte[] expected = buildPerfHelperBytes();
        Path inPath = inDir.resolve(PERF_REL);
        if (Files.isRegularFile(inPath)) {
            if (Arrays.equals(Files.readAllBytes(inPath), expected)) return RC_OK;
            System.err.println("PRECOND_FAIL: existing OalgoCreateJeiPerf mismatch");
            return RC_PRECOND_FAIL;
        }
        if (checkOnly) return RC_NEEDS_PATCH;
        Path dest = outDir.resolve(PERF_REL);
        Files.createDirectories(dest.getParent());
        Files.write(dest, expected);
        return RC_OK;
    }

    // -------------------------------------------------------------------------
    // Step 1: BlockCuttingCategory.condenseRecipes -> OalgoCreateJeiPerf
    // -------------------------------------------------------------------------
    static int patchBlockCuttingCategory(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        String rel = BLOCK_CUT_OWNER + ".class";
        ClassReader[] crBox = new ClassReader[1];
        ClassNode cn = readClass(inDir.resolve(rel), crBox);
        MethodNode mn = findMethod(cn, "condenseRecipes", "(Ljava/util/List;)Ljava/util/List;");
        if (mn == null) return RC_PRECOND_FAIL;

        if (callsOwnerMethod(mn, PERF_OWNER, "condenseBlockCuttingRecipes")) return RC_OK;
        if (!callsOwnerMethod(mn, "com/simibubi/create/foundation/item/ItemHelper", "matchIngredients")) {
            System.err.println("PRECOND_FAIL: BlockCuttingCategory.condenseRecipes missing matchIngredients");
            return RC_PRECOND_FAIL;
        }
        if (checkOnly) return RC_NEEDS_PATCH;

        mn.instructions.clear();
        if (mn.tryCatchBlocks != null) mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, PERF_OWNER, "condenseBlockCuttingRecipes", "(Ljava/util/List;)Ljava/util/List;", false));
        mn.instructions.add(new InsnNode(Opcodes.ARETURN));
        writeClass(outDir, rel, crBox[0], cn);
        return RC_OK;
    }

    // -------------------------------------------------------------------------
    // Step 2: CreateRecipeCategory$Builder.{removeRecipes, addTypedRecipesExcluding}
    // -------------------------------------------------------------------------
    static int patchCreateRecipeCategoryBuilder(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        String rel = BUILDER_OWNER + ".class";
        ClassReader[] crBox = new ClassReader[1];
        ClassNode cn = readClass(inDir.resolve(rel), crBox);

        MethodNode mRem = findMethod(cn, "lambda$removeRecipes$0", "(Ljava/util/function/Supplier;Ljava/util/List;)V");
        MethodNode mExcl = findMethod(cn, "lambda$addTypedRecipesExcluding$0", "(Ljava/util/function/Supplier;Ljava/util/function/Supplier;Ljava/util/List;)V");
        if (mRem == null || mExcl == null) {
            System.err.println("PRECOND_FAIL: Builder lambdas missing");
            return RC_PRECOND_FAIL;
        }

        boolean remPatched = callsOwnerMethod(mRem, PERF_OWNER, "removeMatchingRecipes");
        boolean exclPatched = callsOwnerMethod(mExcl, PERF_OWNER, "addExcludingRecipes");
        if (remPatched && exclPatched) return RC_OK;

        boolean remOrig = !remPatched && callsOwnerMethod(mRem, CREATE_JEI_OWNER, "getTypedRecipes");
        boolean exclOrig = !exclPatched && callsOwnerMethod(mExcl, CREATE_JEI_OWNER, "getTypedRecipes");
        if (!(remPatched || remOrig) || !(exclPatched || exclOrig)) {
            System.err.println("PRECOND_FAIL: unexpected Builder lambda shapes");
            return RC_PRECOND_FAIL;
        }
        if (checkOnly) return RC_NEEDS_PATCH;

        if (!remPatched) {
            mRem.instructions.clear();
            if (mRem.tryCatchBlocks != null) mRem.tryCatchBlocks.clear();
            if (mRem.localVariables != null) mRem.localVariables.clear();
            // OalgoCreateJeiPerf.removeMatchingRecipes(list, CreateJEI.getTypedRecipes((RecipeType) supplier.get()));
            mRem.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            mRem.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            mRem.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/Supplier", "get", "()Ljava/lang/Object;", true));
            mRem.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, RTYPE_OWNER));
            mRem.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CREATE_JEI_OWNER, "getTypedRecipes", "(L" + RTYPE_OWNER + ";)Ljava/util/List;", false));
            mRem.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, PERF_OWNER, "removeMatchingRecipes", "(Ljava/util/List;Ljava/util/List;)V", false));
            mRem.instructions.add(new InsnNode(Opcodes.RETURN));
        }

        if (!exclPatched) {
            mExcl.instructions.clear();
            if (mExcl.tryCatchBlocks != null) mExcl.tryCatchBlocks.clear();
            if (mExcl.localVariables != null) mExcl.localVariables.clear();
            // OalgoCreateJeiPerf.addExcludingRecipes(targetList, CreateJEI.getTypedRecipes(toAdd.get()), CreateJEI.getTypedRecipes(excluded.get()), this.recipeClass);
            mExcl.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            mExcl.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            mExcl.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/Supplier", "get", "()Ljava/lang/Object;", true));
            mExcl.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, RTYPE_OWNER));
            mExcl.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CREATE_JEI_OWNER, "getTypedRecipes", "(L" + RTYPE_OWNER + ";)Ljava/util/List;", false));
            mExcl.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            mExcl.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/function/Supplier", "get", "()Ljava/lang/Object;", true));
            mExcl.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, RTYPE_OWNER));
            mExcl.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CREATE_JEI_OWNER, "getTypedRecipes", "(L" + RTYPE_OWNER + ";)Ljava/util/List;", false));
            mExcl.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            mExcl.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, BUILDER_OWNER, "recipeClass", "Ljava/lang/Class;"));
            mExcl.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, PERF_OWNER, "addExcludingRecipes", "(Ljava/util/List;Ljava/util/List;Ljava/util/List;Ljava/lang/Class;)V", false));
            mExcl.instructions.add(new InsnNode(Opcodes.RETURN));
        }

        writeClass(outDir, rel, crBox[0], cn);
        return RC_OK;
    }

    // -------------------------------------------------------------------------
    // Step 3: SpoutCategory.consumeRecipes (preserves both #343 oalgo$forStack calls!)
    // -------------------------------------------------------------------------
    static int patchSpoutCategory(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        String rel = SPOUT_OWNER + ".class";
        ClassReader[] crBox = new ClassReader[1];
        ClassNode cn = readClass(inDir.resolve(rel), crBox);
        MethodNode mn = findMethod(cn, "consumeRecipes", "(Ljava/util/function/Consumer;Lmezz/jei/api/runtime/IIngredientManager;)V");
        if (mn == null) return RC_PRECOND_FAIL;

        boolean hasProv = callsOwnerMethod(mn, PERF_OWNER, "hasFluidProvider");
        boolean hasFull = callsOwnerMethod(mn, PERF_OWNER, "isFullSingleTank");
        boolean hasCand = callsOwnerMethod(mn, PERF_OWNER, "candidateFluids");
        if (hasProv && hasFull && hasCand) return RC_OK;
        if (hasProv || hasFull || hasCand) {
            System.err.println("PRECOND_FAIL: partially patched SpoutCategory");
            return RC_PRECOND_FAIL;
        }

        // Locate outer loop label (the LabelNode immediately before `aload 3; invokeinterface Iterator.hasNext`)
        LabelNode outerLoopLabel = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode && n.getOpcode() == Opcodes.ALOAD && ((VarInsnNode) n).var == 3) {
                AbstractInsnNode nxt = nextReal(n);
                if (nxt instanceof MethodInsnNode && "hasNext".equals(((MethodInsnNode) nxt).name)) {
                    for (AbstractInsnNode p = n.getPrevious(); p != null; p = p.getPrevious()) {
                        if (p instanceof LabelNode) { outerLoopLabel = (LabelNode) p; break; }
                    }
                    break;
                }
            }
        }
        if (outerLoopLabel == null) {
            System.err.println("PRECOND_FAIL: SpoutCategory outerLoopLabel not found");
            return RC_PRECOND_FAIL;
        }

        // Locate first oalgo$forStack sequence:
        // aload 4; invokestatic TransferHelper.oalgo$forStack; getstatic Capabilities$Fluid.ITEM; invokeinterface ItemAccess.getCapability
        AbstractInsnNode firstCapStart = null;
        MethodInsnNode firstForStack = null;
        FieldInsnNode firstCapField = null;
        MethodInsnNode firstGetCap = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode && n.getOpcode() == Opcodes.ALOAD && ((VarInsnNode) n).var == 4) {
                AbstractInsnNode n1 = nextReal(n);
                AbstractInsnNode n2 = nextReal(n1);
                AbstractInsnNode n3 = nextReal(n2);
                if (n1 instanceof MethodInsnNode && TH_OWNER.equals(((MethodInsnNode) n1).owner) && "oalgo$forStack".equals(((MethodInsnNode) n1).name)
                        && n2 instanceof FieldInsnNode && CAP_FLUID_OWNER.equals(((FieldInsnNode) n2).owner)
                        && n3 instanceof MethodInsnNode && IA_OWNER.equals(((MethodInsnNode) n3).owner) && "getCapability".equals(((MethodInsnNode) n3).name)) {
                    firstCapStart = n;
                    firstForStack = (MethodInsnNode) n1;
                    firstCapField = (FieldInsnNode) n2;
                    firstGetCap = (MethodInsnNode) n3;
                    break;
                }
            }
        }

        // Locate `aload 5; invokestatic TransferHelper.getTanks` (immediately after `if (fhi == null) continue;`)
        AbstractInsnNode getTanksAload = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode && n.getOpcode() == Opcodes.ALOAD && ((VarInsnNode) n).var == 5) {
                AbstractInsnNode n1 = nextReal(n);
                if (n1 instanceof MethodInsnNode && TH_OWNER.equals(((MethodInsnNode) n1).owner) && "getTanks".equals(((MethodInsnNode) n1).name)) {
                    getTanksAload = n;
                    break;
                }
            }
        }

        // Locate `aload 2; invokeinterface Collection.iterator()` (start of inner fluid loop)
        AbstractInsnNode fluidIterAload = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode && n.getOpcode() == Opcodes.ALOAD && ((VarInsnNode) n).var == 2) {
                AbstractInsnNode n1 = nextReal(n);
                if (n1 instanceof MethodInsnNode && "java/util/Collection".equals(((MethodInsnNode) n1).owner) && "iterator".equals(((MethodInsnNode) n1).name)) {
                    fluidIterAload = n;
                    break;
                }
            }
        }

        if (firstCapStart == null || getTanksAload == null || fluidIterAload == null) {
            System.err.println("PRECOND_FAIL: SpoutCategory anchors missing");
            return RC_PRECOND_FAIL;
        }
        if (checkOnly) return RC_NEEDS_PATCH;

        // 1. Before firstCapStart: fast-skip non-fluid items + direct ItemCapability.getCapability(stack, oalgo$forStack(stack))
        InsnList fastCap = new InsnList();
        fastCap.add(new VarInsnNode(Opcodes.ALOAD, 4));
        fastCap.add(new MethodInsnNode(Opcodes.INVOKESTATIC, PERF_OWNER, "hasFluidProvider", "(L" + IS_OWNER + ";)Z", false));
        fastCap.add(new JumpInsnNode(Opcodes.IFEQ, outerLoopLabel));
        fastCap.add(new FieldInsnNode(Opcodes.GETSTATIC, CAP_FLUID_OWNER, "ITEM", "L" + ICAP_OWNER + ";"));
        fastCap.add(new VarInsnNode(Opcodes.ALOAD, 4));
        fastCap.add(new InsnNode(Opcodes.DUP));
        fastCap.add(new MethodInsnNode(Opcodes.INVOKESTATIC, TH_OWNER, "oalgo$forStack", "(L" + IS_OWNER + ";)L" + IA_OWNER + ";", false));
        fastCap.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ICAP_OWNER, "getCapability", "(L" + IS_OWNER + ";Ljava/lang/Object;)Ljava/lang/Object;", false));
        mn.instructions.insertBefore(firstCapStart, fastCap);
        mn.instructions.remove(firstCapStart);
        mn.instructions.remove(firstForStack);
        mn.instructions.remove(firstCapField);
        mn.instructions.remove(firstGetCap);

        // 2. Before getTanksAload: hoist GenericItemFilling.isFluidHandlerValid(stack, fhi)
        InsnList hoistValid = new InsnList();
        hoistValid.add(new VarInsnNode(Opcodes.ALOAD, 4));
        hoistValid.add(new VarInsnNode(Opcodes.ALOAD, 5));
        hoistValid.add(new MethodInsnNode(Opcodes.INVOKESTATIC, GIF_OWNER, "isFluidHandlerValid", "(L" + IS_OWNER + ";L" + RH_OWNER + ";)Z", false));
        hoistValid.add(new JumpInsnNode(Opcodes.IFEQ, outerLoopLabel));
        mn.instructions.insertBefore(getTanksAload, hoistValid);

        // 3. Before fluidIterAload: skip full single-tank + replace fluids with candidateFluids(fluids, tanks, fluidInTank)
        InsnList preFluidLoop = new InsnList();
        preFluidLoop.add(new VarInsnNode(Opcodes.ILOAD, 6));
        preFluidLoop.add(new VarInsnNode(Opcodes.ALOAD, 5));
        preFluidLoop.add(new VarInsnNode(Opcodes.ALOAD, 7));
        preFluidLoop.add(new MethodInsnNode(Opcodes.INVOKESTATIC, PERF_OWNER, "isFullSingleTank", "(IL" + RH_OWNER + ";L" + FS_OWNER + ";)Z", false));
        preFluidLoop.add(new JumpInsnNode(Opcodes.IFNE, outerLoopLabel));
        mn.instructions.insertBefore(fluidIterAload, preFluidLoop);

        InsnList candCall = new InsnList();
        candCall.add(new VarInsnNode(Opcodes.ILOAD, 6));
        candCall.add(new VarInsnNode(Opcodes.ALOAD, 7));
        candCall.add(new MethodInsnNode(Opcodes.INVOKESTATIC, PERF_OWNER, "candidateFluids", "(Ljava/util/Collection;IL" + FS_OWNER + ";)Ljava/util/Collection;", false));
        mn.instructions.insert(fluidIterAload, candCall);

        writeClass(outDir, rel, crBox[0], cn);
        return RC_OK;
    }

    // -------------------------------------------------------------------------
    // Step 4: ItemDrainCategory.consumeRecipes (preserves both #343 oalgo$forStack calls!)
    // -------------------------------------------------------------------------
    static int patchItemDrainCategory(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        String rel = DRAIN_OWNER + ".class";
        ClassReader[] crBox = new ClassReader[1];
        ClassNode cn = readClass(inDir.resolve(rel), crBox);
        MethodNode mn = findMethod(cn, "consumeRecipes", "(Ljava/util/function/Consumer;Lmezz/jei/api/runtime/IIngredientManager;)V");
        if (mn == null) return RC_PRECOND_FAIL;

        if (callsOwnerMethod(mn, PERF_OWNER, "hasFluidProvider")) return RC_OK;

        LabelNode outerLoopLabel = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode && n.getOpcode() == Opcodes.ALOAD && ((VarInsnNode) n).var == 3) {
                AbstractInsnNode nxt = nextReal(n);
                if (nxt instanceof MethodInsnNode && "hasNext".equals(((MethodInsnNode) nxt).name)) {
                    for (AbstractInsnNode p = n.getPrevious(); p != null; p = p.getPrevious()) {
                        if (p instanceof LabelNode) { outerLoopLabel = (LabelNode) p; break; }
                    }
                    break;
                }
            }
        }
        AbstractInsnNode firstCapStart = null;
        MethodInsnNode firstForStack = null;
        FieldInsnNode firstCapField = null;
        MethodInsnNode firstGetCap = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode && n.getOpcode() == Opcodes.ALOAD && ((VarInsnNode) n).var == 4) {
                AbstractInsnNode n1 = nextReal(n);
                AbstractInsnNode n2 = nextReal(n1);
                AbstractInsnNode n3 = nextReal(n2);
                if (n1 instanceof MethodInsnNode && TH_OWNER.equals(((MethodInsnNode) n1).owner) && "oalgo$forStack".equals(((MethodInsnNode) n1).name)
                        && n2 instanceof FieldInsnNode && CAP_FLUID_OWNER.equals(((FieldInsnNode) n2).owner)
                        && n3 instanceof MethodInsnNode && IA_OWNER.equals(((MethodInsnNode) n3).owner) && "getCapability".equals(((MethodInsnNode) n3).name)) {
                    firstCapStart = n;
                    firstForStack = (MethodInsnNode) n1;
                    firstCapField = (FieldInsnNode) n2;
                    firstGetCap = (MethodInsnNode) n3;
                    break;
                }
            }
        }
        if (outerLoopLabel == null || firstCapStart == null) {
            System.err.println("PRECOND_FAIL: ItemDrainCategory anchors missing");
            return RC_PRECOND_FAIL;
        }
        if (checkOnly) return RC_NEEDS_PATCH;

        InsnList fastCap = new InsnList();
        fastCap.add(new VarInsnNode(Opcodes.ALOAD, 4));
        fastCap.add(new MethodInsnNode(Opcodes.INVOKESTATIC, PERF_OWNER, "hasFluidProvider", "(L" + IS_OWNER + ";)Z", false));
        fastCap.add(new JumpInsnNode(Opcodes.IFEQ, outerLoopLabel));
        fastCap.add(new FieldInsnNode(Opcodes.GETSTATIC, CAP_FLUID_OWNER, "ITEM", "L" + ICAP_OWNER + ";"));
        fastCap.add(new VarInsnNode(Opcodes.ALOAD, 4));
        fastCap.add(new InsnNode(Opcodes.DUP));
        fastCap.add(new MethodInsnNode(Opcodes.INVOKESTATIC, TH_OWNER, "oalgo$forStack", "(L" + IS_OWNER + ";)L" + IA_OWNER + ";", false));
        fastCap.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ICAP_OWNER, "getCapability", "(L" + IS_OWNER + ";Ljava/lang/Object;)Ljava/lang/Object;", false));
        mn.instructions.insertBefore(firstCapStart, fastCap);
        mn.instructions.remove(firstCapStart);
        mn.instructions.remove(firstForStack);
        mn.instructions.remove(firstCapField);
        mn.instructions.remove(firstGetCap);

        writeClass(outDir, rel, crBox[0], cn);
        return RC_OK;
    }

    // -------------------------------------------------------------------------
    // Step 5: RuntimeDataGenerator (cached recipe codec + registry ops + cuttingRecipes fast-reject)
    // -------------------------------------------------------------------------
    static int patchRuntimeDataGenerator(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        String rel = RDG_OWNER + ".class";
        ClassReader[] crBox = new ClassReader[1];
        ClassNode cn = readClass(inDir.resolve(rel), crBox);

        MethodNode mCut = findMethod(cn, "cuttingRecipes", "(L" + IDENT_OWNER + ";)V");
        if (mCut == null) return RC_PRECOND_FAIL;

        boolean hasCodecHelper = findMethod(cn, "oalgo$getRecipeCodec", "()L" + CODEC_OWNER + ";") != null;
        boolean hasOpsHelper = findMethod(cn, "oalgo$getRegistryOps", "()L" + REG_OPS_OWNER + ";") != null;
        boolean hasFastReject = false;
        AbstractInsnNode f0 = firstReal(mCut);
        AbstractInsnNode f1 = nextReal(f0);
        AbstractInsnNode f2 = nextReal(f1);
        AbstractInsnNode f3 = nextReal(f2);
        AbstractInsnNode f4 = nextReal(f3);
        if (f0 instanceof VarInsnNode && f0.getOpcode() == Opcodes.ALOAD && ((VarInsnNode) f0).var == 0
                && f1 instanceof MethodInsnNode && "getPath".equals(((MethodInsnNode) f1).name)
                && f2 instanceof VarInsnNode && f2.getOpcode() == Opcodes.ASTORE && ((VarInsnNode) f2).var == 1
                && f3 instanceof VarInsnNode && f3.getOpcode() == Opcodes.ALOAD && ((VarInsnNode) f3).var == 1
                && f4 instanceof LdcInsnNode && "wood".equals(((LdcInsnNode) f4).cst)) {
            hasFastReject = true;
        }

        if (hasCodecHelper && hasOpsHelper && hasFastReject) return RC_OK;
        if (hasCodecHelper || hasOpsHelper || hasFastReject) {
            System.err.println("PRECOND_FAIL: partially patched RuntimeDataGenerator");
            return RC_PRECOND_FAIL;
        }
        // Verify expected cuttingRecipes entry: aload_0; invokevirtual getPath; astore_1; getstatic STRIPPED_WOODS_PREFIX_REGEX
        if (!(f0 instanceof VarInsnNode && f0.getOpcode() == Opcodes.ALOAD && ((VarInsnNode) f0).var == 0
                && f1 instanceof MethodInsnNode && "getPath".equals(((MethodInsnNode) f1).name)
                && f2 instanceof VarInsnNode && f2.getOpcode() == Opcodes.ASTORE && ((VarInsnNode) f2).var == 1
                && f3 instanceof FieldInsnNode && "STRIPPED_WOODS_PREFIX_REGEX".equals(((FieldInsnNode) f3).name))) {
            System.err.println("PRECOND_FAIL: unexpected cuttingRecipes entry");
            return RC_PRECOND_FAIL;
        }
        if (checkOnly) return RC_NEEDS_PATCH;

        // Add cached static fields + helpers
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE, "oalgo$cachedRecipeCodec", "L" + CODEC_OWNER + ";", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_VOLATILE, "oalgo$cachedRegistryOps", "L" + REG_OPS_OWNER + ";", null, null));

        // public static Codec oalgo$getRecipeCodec()
        MethodNode mCodec = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "oalgo$getRecipeCodec", "()L" + CODEC_OWNER + ";", null, null);
        LabelNode lCodecHit = new LabelNode();
        mCodec.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, RDG_OWNER, "oalgo$cachedRecipeCodec", "L" + CODEC_OWNER + ";"));
        mCodec.instructions.add(new VarInsnNode(Opcodes.ASTORE, 0));
        mCodec.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mCodec.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lCodecHit));
        mCodec.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, RECIPE_OWNER, "DIRECT_CODEC", "L" + CODEC_OWNER + ";"));
        mCodec.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, COND_OPS_OWNER, "createConditionalCodecWithConditions", "(L" + CODEC_OWNER + ";)L" + CODEC_OWNER + ";", false));
        mCodec.instructions.add(new VarInsnNode(Opcodes.ASTORE, 0));
        mCodec.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mCodec.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, RDG_OWNER, "oalgo$cachedRecipeCodec", "L" + CODEC_OWNER + ";"));
        mCodec.instructions.add(lCodecHit);
        mCodec.instructions.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{CODEC_OWNER}, 0, null));
        mCodec.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mCodec.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(mCodec);

        // public static RegistryOps oalgo$getRegistryOps()
        MethodNode mOps = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "oalgo$getRegistryOps", "()L" + REG_OPS_OWNER + ";", null, null);
        LabelNode lOpsHit = new LabelNode();
        mOps.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, RDG_OWNER, "oalgo$cachedRegistryOps", "L" + REG_OPS_OWNER + ";"));
        mOps.instructions.add(new VarInsnNode(Opcodes.ASTORE, 0));
        mOps.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mOps.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lOpsHit));
        mOps.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, JSON_OPS_OWNER, "INSTANCE", "L" + JSON_OPS_OWNER + ";"));
        mOps.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, BUILTIN_REG_OWNER, "REGISTRY", "L" + REGISTRY_OWNER + ";"));
        mOps.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, REG_ACCESS_OWNER, "fromRegistryOfRegistries", "(L" + REGISTRY_OWNER + ";)L" + REG_ACCESS_FROZEN + ";", true));
        mOps.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, REG_OPS_OWNER, "create", "(L" + DYN_OPS_OWNER + ";L" + HG_PROVIDER_OWNER + ";)L" + REG_OPS_OWNER + ";", false));
        mOps.instructions.add(new VarInsnNode(Opcodes.ASTORE, 0));
        mOps.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mOps.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, RDG_OWNER, "oalgo$cachedRegistryOps", "L" + REG_OPS_OWNER + ";"));
        mOps.instructions.add(lOpsHit);
        mOps.instructions.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{REG_OPS_OWNER}, 0, null));
        mOps.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mOps.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(mOps);

        // Insert fast-reject right after `astore 1` in cuttingRecipes(Identifier)
        LabelNode lProceed = new LabelNode();
        InsnList fastReject = new InsnList();
        for (String sub : new String[]{"wood", "_log", "_stem", "_hyphae", "_block"}) {
            fastReject.add(new VarInsnNode(Opcodes.ALOAD, 1));
            fastReject.add(new LdcInsnNode(sub));
            fastReject.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "contains", "(Ljava/lang/CharSequence;)Z", false));
            fastReject.add(new JumpInsnNode(Opcodes.IFNE, lProceed));
        }
        fastReject.add(new InsnNode(Opcodes.RETURN));
        fastReject.add(lProceed);
        fastReject.add(new FrameNode(Opcodes.F_APPEND, 1, new Object[]{"java/lang/String"}, 0, null));
        mCut.instructions.insert(f2, fastReject);

        writeClass(outDir, rel, crBox[0], cn);
        return RC_OK;
    }

    // Helper for Steps 6 & 7: replace both Codec and RegistryOps build sequences with oalgo$ cached calls
    static int patchCachedCodecAndOps(MethodNode mn, boolean checkOnly) {
        boolean hasCodecCall = callsOwnerMethod(mn, RDG_OWNER, "oalgo$getRecipeCodec");
        boolean hasOpsCall = callsOwnerMethod(mn, RDG_OWNER, "oalgo$getRegistryOps");
        if (hasCodecCall && hasOpsCall) return RC_OK;
        if (hasCodecCall || hasOpsCall) return RC_PRECOND_FAIL;

        // Pattern 1: getstatic Recipe.DIRECT_CODEC; invokestatic ConditionalOps.createConditionalCodecWithConditions
        AbstractInsnNode c0 = null, c1 = null;
        // Pattern 2: getstatic JsonOps.INSTANCE; getstatic BuiltInRegistries.REGISTRY; invokestatic RegistryAccess.fromRegistryOfRegistries; invokestatic RegistryOps.create
        AbstractInsnNode o0 = null, o1 = null, o2 = null, o3 = null;

        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (c0 == null && n instanceof FieldInsnNode && n.getOpcode() == Opcodes.GETSTATIC
                    && RECIPE_OWNER.equals(((FieldInsnNode) n).owner) && "DIRECT_CODEC".equals(((FieldInsnNode) n).name)) {
                AbstractInsnNode n1 = nextReal(n);
                if (n1 instanceof MethodInsnNode && COND_OPS_OWNER.equals(((MethodInsnNode) n1).owner)
                        && "createConditionalCodecWithConditions".equals(((MethodInsnNode) n1).name)) {
                    c0 = n; c1 = n1;
                }
            }
            if (o0 == null && n instanceof FieldInsnNode && n.getOpcode() == Opcodes.GETSTATIC
                    && JSON_OPS_OWNER.equals(((FieldInsnNode) n).owner) && "INSTANCE".equals(((FieldInsnNode) n).name)) {
                AbstractInsnNode n1 = nextReal(n);
                AbstractInsnNode n2 = nextReal(n1);
                AbstractInsnNode n3 = nextReal(n2);
                if (n1 instanceof FieldInsnNode && BUILTIN_REG_OWNER.equals(((FieldInsnNode) n1).owner) && "REGISTRY".equals(((FieldInsnNode) n1).name)
                        && n2 instanceof MethodInsnNode && REG_ACCESS_OWNER.equals(((MethodInsnNode) n2).owner) && "fromRegistryOfRegistries".equals(((MethodInsnNode) n2).name)
                        && n3 instanceof MethodInsnNode && REG_OPS_OWNER.equals(((MethodInsnNode) n3).owner) && "create".equals(((MethodInsnNode) n3).name)) {
                    o0 = n; o1 = n1; o2 = n2; o3 = n3;
                }
            }
        }
        if (c0 == null || o0 == null) return RC_PRECOND_FAIL;
        if (checkOnly) return RC_NEEDS_PATCH;

        mn.instructions.insertBefore(c0, new MethodInsnNode(Opcodes.INVOKESTATIC, RDG_OWNER, "oalgo$getRecipeCodec", "()L" + CODEC_OWNER + ";", false));
        mn.instructions.remove(c0);
        mn.instructions.remove(c1);

        mn.instructions.insertBefore(o0, new MethodInsnNode(Opcodes.INVOKESTATIC, RDG_OWNER, "oalgo$getRegistryOps", "()L" + REG_OPS_OWNER + ";", false));
        mn.instructions.remove(o0);
        mn.instructions.remove(o1);
        mn.instructions.remove(o2);
        mn.instructions.remove(o3);
        return RC_OK;
    }

    static int patchStandardBuilder(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        String rel = RDG_BUILDER_OWNER + ".class";
        ClassReader[] crBox = new ClassReader[1];
        ClassNode cn = readClass(inDir.resolve(rel), crBox);
        MethodNode mn = findMethod(cn, "build", "()Lcom/simibubi/create/content/processing/recipe/StandardProcessingRecipe;");
        if (mn == null) return RC_PRECOND_FAIL;
        int st = patchCachedCodecAndOps(mn, checkOnly);
        if (st == RC_OK && !checkOnly) {
            writeClass(outDir, rel, crBox[0], cn);
        }
        return st;
    }

    static int patchRdgMixin(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        String rel = RDG_MIXIN_OWNER + ".class";
        ClassReader[] crBox = new ClassReader[1];
        ClassNode cn = readClass(inDir.resolve(rel), crBox);
        MethodNode mn = findMethod(cn, "addTreeBarkToStripCuttingRecipes",
                "(L" + IDENT_OWNER + ";L" + IDENT_OWNER + ";Lcom/llamalad7/mixinextras/injector/wrapoperation/Operation;Ljava/lang/String;)V");
        if (mn == null) return RC_PRECOND_FAIL;
        int st = patchCachedCodecAndOps(mn, checkOnly);
        if (st == RC_OK && !checkOnly) {
            writeClass(outDir, rel, crBox[0], cn);
        }
        return st;
    }
}
'''


def find_java_tool(tool: str) -> str:
    ext = ".exe" if os.name == "nt" else ""
    jh = os.environ.get("JAVA_HOME")
    if jh:
        cand = pathlib.Path(jh) / "bin" / f"{tool}{ext}"
        if cand.is_file():
            return str(cand)
    found = shutil.which(tool)
    if found:
        return found
    raise FileNotFoundError(f"Could not locate {tool} (set JAVA_HOME or PATH)")


def find_asm_classpath(asm_dir: str | None) -> str:
    candidates: list[pathlib.Path] = []
    if asm_dir:
        candidates.append(pathlib.Path(asm_dir))
    env_dir = os.environ.get("ASM_LIB_DIR")
    if env_dir:
        candidates.append(pathlib.Path(env_dir))
    candidates.extend([
        pathlib.Path("C:/oalgocraft/_build/gradle-9.4.1/lib"),
        pathlib.Path.home() / "Documents" / "OalgoCraft Server" / "libraries" / "org" / "ow2" / "asm",
        pathlib.Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm",
    ])
    for root in candidates:
        if not root.is_dir():
            continue
        jars: list[str] = []
        for art in ("asm", "asm-tree", "asm-commons", "asm-util"):
            found = sorted(
                p for p in root.rglob(f"{art}-9.*.jar")
                if not p.name.endswith(("-sources.jar", "-javadoc.jar"))
            )
            if found:
                jars.append(str(found[-1]))
        if len(jars) >= 2:
            return os.pathsep.join(jars)
    raise FileNotFoundError("Could not locate OW2 ASM 9.x JARs (pass --asm-dir or set ASM_LIB_DIR)")


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def check_or_patch_sounds(zf: zipfile.ZipFile) -> tuple[int, dict[str, bytes]]:
    """Return (rc: 0=patched, 1=needs_patch, 2=precond_fail, replacements)."""
    names = set(zf.namelist())
    for req in (
        SOUNDS_CN_REL,
        SOUNDS_CB_REL,
        "assets/createnuclear/sounds/alarm/alarm.ogg",
        "assets/createbionics/sounds/matchbox_idle_1.ogg",
        "assets/createbionics/sounds/matchbox_idle_2.ogg",
        "assets/createbionics/sounds/matchbox_idle_3.ogg",
    ):
        if req not in names:
            sys.stderr.write(f"PRECOND_FAIL: missing sound asset {req}\n")
            return 2, {}

    replacements: dict[str, bytes] = {}
    needs_patch = False

    # 1. createnuclear/sounds.json
    cn_data = json.loads(zf.read(SOUNDS_CN_REL).decode("utf-8"))
    if "alarm/reactor_alarm" not in cn_data or not cn_data["alarm/reactor_alarm"].get("sounds"):
        sys.stderr.write("PRECOND_FAIL: missing alarm/reactor_alarm in createnuclear/sounds.json\n")
        return 2, {}
    cn_entry = cn_data["alarm/reactor_alarm"]["sounds"][0]
    cn_name = cn_entry.get("name") if isinstance(cn_entry, dict) else cn_entry
    if cn_name == "createnuclear:alarm/reactor_alarm":
        needs_patch = True
        if isinstance(cn_entry, dict):
            cn_entry["name"] = "createnuclear:alarm/alarm"
        else:
            cn_data["alarm/reactor_alarm"]["sounds"][0] = "createnuclear:alarm/alarm"
        replacements[SOUNDS_CN_REL] = (json.dumps(cn_data, indent=2) + "\n").encode("utf-8")
    elif cn_name != "createnuclear:alarm/alarm":
        sys.stderr.write(f"PRECOND_FAIL: unexpected alarm/reactor_alarm target {cn_name}\n")
        return 2, {}

    # 2. createbionics/sounds.json
    cb_data = json.loads(zf.read(SOUNDS_CB_REL).decode("utf-8"))
    cb_changed = False
    for key, (orig_name, fixed_name) in CB_SOUND_REMAPS.items():
        if key not in cb_data or not cb_data[key].get("sounds"):
            sys.stderr.write(f"PRECOND_FAIL: missing {key} in createbionics/sounds.json\n")
            return 2, {}
        ent = cb_data[key]["sounds"][0]
        cur = ent.get("name") if isinstance(ent, dict) else ent
        if cur == orig_name:
            needs_patch = True
            cb_changed = True
            if isinstance(ent, dict):
                ent["name"] = fixed_name
            else:
                cb_data[key]["sounds"][0] = fixed_name
        elif cur != fixed_name:
            sys.stderr.write(f"PRECOND_FAIL: unexpected {key} sound target {cur}\n")
            return 2, {}
    if cb_changed:
        replacements[SOUNDS_CB_REL] = (json.dumps(cb_data, indent=2) + "\n").encode("utf-8")

    return (1 if needs_patch else 0), replacements


def rewrite_jar_deterministic(src_jar: pathlib.Path, out_jar: pathlib.Path, replacements: dict[str, bytes]) -> None:
    entries: dict[str, tuple[bytes, int]] = {}
    with zipfile.ZipFile(src_jar, "r") as zin:
        for info in zin.infolist():
            if info.is_dir():
                continue
            name = info.filename
            upper = name.upper()
            if upper.startswith("META-INF/") and upper.endswith((".SF", ".RSA", ".DSA", ".EC")):
                continue
            if name in replacements:
                data = replacements[name]
                compress_type = zipfile.ZIP_DEFLATED
            else:
                data = zin.read(name)
                if name.startswith("META-INF/jarjar/") and name.endswith(".jar"):
                    compress_type = zipfile.ZIP_STORED
                else:
                    compress_type = info.compress_type
            entries[name] = (data, compress_type)

    for name, data in replacements.items():
        if name not in entries:
            entries[name] = (data, zipfile.ZIP_DEFLATED)

    tmp_jar = out_jar.with_suffix(out_jar.suffix + ".tmp")
    with zipfile.ZipFile(tmp_jar, "w") as zout:
        for name in sorted(entries.keys()):
            data, compress_type = entries[name]
            zi = zipfile.ZipInfo(filename=name, date_time=ZIP_DT)
            zi.compress_type = compress_type
            zi.external_attr = 0o644 << 16
            zout.writestr(zi, data, compress_type=compress_type)
    os.replace(tmp_jar, out_jar)


def compile_java_patcher(work_dir: pathlib.Path, asm_cp: str) -> pathlib.Path:
    java_src = work_dir / "V21CreatePerfPatcher.java"
    java_src.write_text(JAVA_PATCHER_SRC, encoding="utf-8", newline="\n")
    classes_dir = work_dir / "classes"
    classes_dir.mkdir(parents=True, exist_ok=True)
    javac = find_java_tool("javac")
    proc = subprocess.run(
        [javac, "-cp", asm_cp, "-d", str(classes_dir), str(java_src)],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        sys.stderr.write(proc.stdout)
        sys.stderr.write(proc.stderr)
        raise RuntimeError(f"javac failed with rc={proc.returncode}")
    return classes_dir


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(
        description="Create-Suite-26.4.jar Mega-Perf (JEI + RuntimeDataGenerator) & Zero-Warnings (sounds.json)."
    )
    ap.add_argument("jar", type=pathlib.Path, help="Path to Create-Suite-26.4.jar")
    ap.add_argument("--check", action="store_true", help="Check only (rc=0 patched, rc=1 needs patch, rc=2 precond fail)")
    ap.add_argument("--output", type=pathlib.Path, default=None, help="Output JAR path (defaults to in-place)")
    ap.add_argument("--asm-dir", type=str, default=None, help="Directory containing OW2 ASM 9.x JARs")
    args = ap.parse_args(argv)

    src_jar = args.jar.resolve()
    if not src_jar.is_file():
        sys.stderr.write(f"PRECOND_FAIL: missing JAR {src_jar}\n")
        return 2
    out_jar = args.output.resolve() if args.output else src_jar

    asm_cp = find_asm_classpath(args.asm_dir)
    java_exe = find_java_tool("java")

    with tempfile.TemporaryDirectory(prefix="v21_create_perf_") as td:
        work = pathlib.Path(td)
        classes_dir = compile_java_patcher(work, asm_cp)
        in_dir = work / "in"
        out_dir = work / "out"
        in_dir.mkdir()
        out_dir.mkdir()

        with zipfile.ZipFile(src_jar, "r") as zf:
            names = set(zf.namelist())
            for rel in TARGET_CLASSES:
                if rel not in names:
                    sys.stderr.write(f"PRECOND_FAIL: missing class {rel}\n")
                    return 2
                dest = in_dir / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(zf.read(rel))
            if PERF_HELPER_REL in names:
                dest = in_dir / PERF_HELPER_REL
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(zf.read(PERF_HELPER_REL))
            sounds_rc, sound_replacements = check_or_patch_sounds(zf)
            if sounds_rc == 2:
                return 2

        mode = "check" if args.check else "apply"
        cp = os.pathsep.join([str(classes_dir), asm_cp])
        proc = subprocess.run(
            [java_exe, "-cp", cp, "V21CreatePerfPatcher", mode, str(in_dir), str(out_dir)],
            capture_output=True,
            text=True,
        )
        if proc.stdout:
            sys.stdout.write(proc.stdout)
        if proc.stderr:
            sys.stderr.write(proc.stderr)
        if proc.returncode == 2:
            return 2
        if args.check:
            if proc.returncode == 0 and sounds_rc == 0:
                print("CHECK_OK[sounds]: createnuclear + createbionics 4 missing OGGs fixed")
                return 0
            return 1
        if proc.returncode != 0:
            return proc.returncode

        replacements: dict[str, bytes] = dict(sound_replacements)
        for p in sorted(out_dir.rglob("*.class")):
            rel = p.relative_to(out_dir).as_posix()
            replacements[rel] = p.read_bytes()

        if replacements:
            rewrite_jar_deterministic(src_jar, out_jar, replacements)
            print(
                f"PATCHED {len(replacements)} entries -> {out_jar} "
                f"({out_jar.stat().st_size} B, sha256={sha256_file(out_jar)})"
            )
        else:
            if out_jar != src_jar:
                shutil.copy2(src_jar, out_jar)
            print(f"ALREADY_PATCHED -> {out_jar} ({out_jar.stat().st_size} B, sha256={sha256_file(out_jar)})")

    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
