#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for Tinkers-Suite-26.4.jar (Slice 9 deep audit).

Fixes (21 classes):
1. MC 26.4 SDL3 mouse button fixes (1=Left, 2=Middle, 3=Right; replaces legacy GLFW 0/1 checks):
   - slimeknights/mantle/client/screen/SliderWidget.handleMouseClicked(III)V: 0 -> 1
   - slimeknights/mantle/client/screen/TabsWidget.handleMouseClicked(III)V: 0 -> 1
   - slimeknights/mantle/client/screen/book/element/ItemElement.mouseClicked(DDI)V: 0 -> 1
   - slimeknights/mantle/client/screen/book/element/SelectionElement.mouseClicked(DDI)V: 0 -> 1
   - slimeknights/mantle/client/screen/book/element/TextComponentElement.mouseClicked(DDI)V: 0 -> 1
   - slimeknights/mantle/client/screen/book/element/TextElement.mouseClicked(DDI)V: 0 -> 1
   - slimeknights/tconstruct/tables/client/inventory/module/DynamicContainerScreen.handleMouseClicked(DDI)Z: 0 -> 1
   - slimeknights/tconstruct/tables/client/inventory/module/InfoPanelScreen.handleMouseClicked(DDI)Z: 0 -> 1
   - slimeknights/tconstruct/tables/client/inventory/module/SideInventoryScreen.handleMouseClicked(DDI)Z: 0 -> 1
   - slimeknights/tconstruct/tables/client/inventory/widget/SideButtonsWidget.handleMouseClicked(DDI)Z: 0 -> 1
   - slimeknights/tconstruct/tables/client/inventory/widget/SideButtonsWidgetPaged.handleMouseClicked(DDI)Z: 0 -> 1
   - slimeknights/tconstruct/smeltery/client/screen/AlloyerScreen.mouseClicked(MouseButtonEvent,Z)Z:
       checks 1||3 instead of 0||1, normalizes button -> (button==3 ? 1 : 0) for ClickableTankModule.tryClick.
   - slimeknights/tconstruct/smeltery/client/screen/HeatingStructureScreen.mouseClicked(MouseButtonEvent,Z)Z:
       bucket button checks 1 instead of 0; fuel/tank check 1||3 instead of 0||1; drain branch checks 3 instead of 1;
       normalizes button -> (button==3 ? 1 : 0) for GuiFuelModule.tryClick.
   - slimeknights/tconstruct/smeltery/client/screen/MelterScreen.mouseClicked(MouseButtonEvent,Z)Z:
       checks 1||3 instead of 0||1, normalizes button -> (button==3 ? 1 : 0) for ClickableTankModule.tryClick.
   - slimeknights/tconstruct/tools/client/ToolContainerScreen.mouseClicked(MouseButtonEvent,Z)Z:
       checks 1||3 instead of 0||1, normalizes button -> (button==3 ? 1 : 0) for GuiTankModule.tryClick.
2. Smeltery/Foundry/Casting hot-path Stream elimination (zero stream/lambda allocations):
   - slimeknights/tconstruct/smeltery/block/entity/tank/SmelteryTank.setFluids(List)V
   - slimeknights/tconstruct/smeltery/block/entity/module/alloying/SingleAlloyingModule.findRecipe()
   - slimeknights/tconstruct/library/recipe/casting/material/PartSwapCastingRecipe.getFluidAmount(List)I
   - slimeknights/tconstruct/library/recipe/casting/material/AbstractMaterialCastingRecipe.resizeFluids(List)List
3. Memory leak fix:
   - slimeknights/tconstruct/library/utils/SlimeBounceHandler:
       evicts removed entities in onLivingTick and prunes removed entries in addBounceHandler when size > 16.
4. Chunk-load safety guard (Ceramics):
   - knightminer/ceramics/blocks/entity/CisternBlockEntity.onFluidAdded(I)V:
       checks level.isLoaded(abovePos) before getBlockEntity(abovePos) in vertical cistern crack loop.

OW2 ASM 9.x EXPAND_FRAMES + COMPUTE_MAXS + explicit F_NEW frames + CheckClassAdapter + BasicVerifier.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import find_asm_classpath, find_java_tool, rewrite_jar_atomic, sha256_file, verify_zip_integrity

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v4\Tinkers-Suite-26.4.jar")

JAVA_SRC = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchTinkersSlice9 {
    private static final String MOUSE_EVT = "net/minecraft/client/input/MouseButtonEvent";
    private static final String FLUID_STACK = "net/neoforged/neoforge/fluids/FluidStack";
    private static final String LEVEL = "net/minecraft/world/level/Level";
    private static final String BLOCK_POS = "net/minecraft/core/BlockPos";
    private static final String BLOCK_ENTITY = "net/minecraft/world/level/block/entity/BlockEntity";
    private static final String ALLOY_RECIPE = "slimeknights/tconstruct/library/recipe/alloying/AlloyRecipe";
    private static final String RECIPE_HOLDER = "net/minecraft/world/item/crafting/RecipeHolder";
    private static final String RECIPE_MAP = "net/minecraft/world/item/crafting/RecipeMap";
    private static final String RECIPE_TYPE = "net/minecraft/world/item/crafting/RecipeType";
    private static final String TINKER_RECIPES = "slimeknights/tconstruct/library/recipe/TinkerRecipeTypes";
    private static final String REG_OBJ = "slimeknights/mantle/registration/deferred/RegistryObject";
    private static final String UTIL = "slimeknights/tconstruct/library/utils/Util";
    private static final String ALLOY_TANK = "slimeknights/tconstruct/library/recipe/alloying/IMutableAlloyTank";
    private static final String ALLOY_TANK_IF = "slimeknights/tconstruct/library/recipe/alloying/IAlloyTank";
    private static final String LIVING_ENTITY = "net/minecraft/world/entity/LivingEntity";
    private static final String HELPER = "slimeknights/tconstruct/OalgoSlice9Helper";

    private static final String[] LEFT_ZERO_CLASSES = {
        "slimeknights/mantle/client/screen/SliderWidget",
        "slimeknights/mantle/client/screen/TabsWidget",
        "slimeknights/mantle/client/screen/book/element/ItemElement",
        "slimeknights/mantle/client/screen/book/element/SelectionElement",
        "slimeknights/mantle/client/screen/book/element/TextComponentElement",
        "slimeknights/mantle/client/screen/book/element/TextElement",
        "slimeknights/tconstruct/tables/client/inventory/module/DynamicContainerScreen",
        "slimeknights/tconstruct/tables/client/inventory/module/InfoPanelScreen",
        "slimeknights/tconstruct/tables/client/inventory/module/SideInventoryScreen",
        "slimeknights/tconstruct/tables/client/inventory/widget/SideButtonsWidget",
        "slimeknights/tconstruct/tables/client/inventory/widget/SideButtonsWidgetPaged",
    };

    private static final String[] LEFT_ZERO_METHODS = {
        "handleMouseClicked(III)V",
        "handleMouseClicked(III)V",
        "mouseClicked(DDI)V",
        "mouseClicked(DDI)V",
        "mouseClicked(DDI)V",
        "mouseClicked(DDI)V",
        "handleMouseClicked(DDI)Z",
        "handleMouseClicked(DDI)Z",
        "handleMouseClicked(DDI)Z",
        "handleMouseClicked(DDI)Z",
        "handleMouseClicked(DDI)Z",
    };

    private static final int[] LEFT_ZERO_VARS = {3, 3, 5, 5, 5, 5, 5, 5, 5, 5, 5};

    private static byte[] buildHelper() {
        ClassNode cn = new ClassNode();
        cn.version = Opcodes.V21;
        cn.access = Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER;
        cn.name = HELPER;
        cn.superName = "java/lang/Object";

        // private <init>()
        MethodNode init = new MethodNode(Opcodes.ACC_PRIVATE, "<init>", "()V", null, null);
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        init.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        init.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(init);

        // public static int sdlToTankButton(int sdlButton) { return sdlButton == 3 ? 1 : 0; }
        MethodNode btn = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "sdlToTankButton", "(I)I", null, null);
        LabelNode retZero = new LabelNode();
        btn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 0));
        btn.instructions.add(new InsnNode(Opcodes.ICONST_3));
        btn.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPNE, retZero));
        btn.instructions.add(new InsnNode(Opcodes.ICONST_1));
        btn.instructions.add(new InsnNode(Opcodes.IRETURN));
        btn.instructions.add(retZero);
        btn.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{Opcodes.INTEGER}, 0, new Object[0]));
        btn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        btn.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(btn);

        // public static int sumFluidAmounts(List<FluidStack> fluids)
        MethodNode sum = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "sumFluidAmounts", "(Ljava/util/List;)I", null, null);
        LabelNode sumLoop = new LabelNode(), sumDone = new LabelNode();
        sum.instructions.add(new InsnNode(Opcodes.ICONST_0));
        sum.instructions.add(new VarInsnNode(Opcodes.ISTORE, 1)); // total
        sum.instructions.add(new InsnNode(Opcodes.ICONST_0));
        sum.instructions.add(new VarInsnNode(Opcodes.ISTORE, 2)); // i
        sum.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        sum.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        sum.instructions.add(new VarInsnNode(Opcodes.ISTORE, 3)); // n
        sum.instructions.add(sumLoop);
        sum.instructions.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{"java/util/List", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[0]));
        sum.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        sum.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
        sum.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, sumDone));
        sum.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        sum.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        sum.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        sum.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        sum.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, FLUID_STACK));
        sum.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FLUID_STACK, "getAmount", "()I", false));
        sum.instructions.add(new InsnNode(Opcodes.IADD));
        sum.instructions.add(new VarInsnNode(Opcodes.ISTORE, 1));
        sum.instructions.add(new IincInsnNode(2, 1));
        sum.instructions.add(new JumpInsnNode(Opcodes.GOTO, sumLoop));
        sum.instructions.add(sumDone);
        sum.instructions.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{"java/util/List", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[0]));
        sum.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        sum.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(sum);

        // public static int maxFluidAmount(List<FluidStack> fluids)
        MethodNode max = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "maxFluidAmount", "(Ljava/util/List;)I", null, null);
        LabelNode maxLoop = new LabelNode(), maxNext = new LabelNode(), maxDone = new LabelNode();
        max.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        max.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        LabelNode maxNonEmpty = new LabelNode();
        max.instructions.add(new JumpInsnNode(Opcodes.IFEQ, maxNonEmpty));
        max.instructions.add(new InsnNode(Opcodes.ICONST_0));
        max.instructions.add(new InsnNode(Opcodes.IRETURN));
        max.instructions.add(maxNonEmpty);
        max.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"java/util/List"}, 0, new Object[0]));
        max.instructions.add(new LdcInsnNode(Integer.MIN_VALUE));
        max.instructions.add(new VarInsnNode(Opcodes.ISTORE, 1)); // best
        max.instructions.add(new InsnNode(Opcodes.ICONST_0));
        max.instructions.add(new VarInsnNode(Opcodes.ISTORE, 2)); // i
        max.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        max.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        max.instructions.add(new VarInsnNode(Opcodes.ISTORE, 3)); // n
        max.instructions.add(maxLoop);
        max.instructions.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{"java/util/List", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[0]));
        max.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        max.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
        max.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, maxDone));
        max.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        max.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        max.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        max.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, FLUID_STACK));
        max.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FLUID_STACK, "getAmount", "()I", false));
        max.instructions.add(new VarInsnNode(Opcodes.ISTORE, 4));
        max.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
        max.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        max.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPLE, maxNext));
        max.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
        max.instructions.add(new VarInsnNode(Opcodes.ISTORE, 1));
        max.instructions.add(maxNext);
        max.instructions.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{"java/util/List", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[0]));
        max.instructions.add(new IincInsnNode(2, 1));
        max.instructions.add(new JumpInsnNode(Opcodes.GOTO, maxLoop));
        max.instructions.add(maxDone);
        max.instructions.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{"java/util/List", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, 0, new Object[0]));
        max.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        max.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(max);

        // public static List<FluidStack> resizeFluids(List<FluidStack> fluids, int itemCost)
        MethodNode rsz = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "resizeFluids", "(Ljava/util/List;I)Ljava/util/List;", null, null);
        LabelNode rszLoop = new LabelNode(), rszDone = new LabelNode();
        rsz.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        rsz.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        rsz.instructions.add(new VarInsnNode(Opcodes.ISTORE, 2)); // n
        rsz.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        rsz.instructions.add(new InsnNode(Opcodes.DUP));
        rsz.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        rsz.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
        rsz.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3)); // out
        rsz.instructions.add(new InsnNode(Opcodes.ICONST_0));
        rsz.instructions.add(new VarInsnNode(Opcodes.ISTORE, 4)); // i
        rsz.instructions.add(rszLoop);
        rsz.instructions.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{"java/util/List", Opcodes.INTEGER, Opcodes.INTEGER, "java/util/ArrayList", Opcodes.INTEGER}, 0, new Object[0]));
        rsz.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
        rsz.instructions.add(new VarInsnNode(Opcodes.ILOAD, 2));
        rsz.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, rszDone));
        rsz.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        rsz.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
        rsz.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        rsz.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, FLUID_STACK));
        rsz.instructions.add(new VarInsnNode(Opcodes.ASTORE, 5)); // stack
        rsz.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        rsz.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        rsz.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        rsz.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FLUID_STACK, "getAmount", "()I", false));
        rsz.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        rsz.instructions.add(new InsnNode(Opcodes.IMUL));
        rsz.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FLUID_STACK, "copyWithAmount", "(I)L" + FLUID_STACK + ";", false));
        rsz.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        rsz.instructions.add(new InsnNode(Opcodes.POP));
        rsz.instructions.add(new IincInsnNode(4, 1));
        rsz.instructions.add(new JumpInsnNode(Opcodes.GOTO, rszLoop));
        rsz.instructions.add(rszDone);
        rsz.instructions.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{"java/util/List", Opcodes.INTEGER, Opcodes.INTEGER, "java/util/ArrayList", Opcodes.INTEGER}, 0, new Object[0]));
        rsz.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        rsz.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(rsz);

        // public static AlloyRecipe findAlloyRecipe(Level level, IMutableAlloyTank tank)
        MethodNode find = new MethodNode(
            Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
            "findAlloyRecipe",
            "(L" + LEVEL + ";L" + ALLOY_TANK + ";)L" + ALLOY_RECIPE + ";",
            null, null
        );
        LabelNode fLoop = new LabelNode(), fNext = new LabelNode(), fDone = new LabelNode();
        find.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        find.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, UTIL, "getRecipeMap", "(L" + LEVEL + ";)L" + RECIPE_MAP + ";", false));
        find.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, TINKER_RECIPES, "ALLOYING", "L" + REG_OBJ + ";"));
        find.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, REG_OBJ, "get", "()Ljava/lang/Object;", false));
        find.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, RECIPE_TYPE));
        find.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RECIPE_MAP, "byType", "(L" + RECIPE_TYPE + ";)Ljava/util/Collection;", false));
        find.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
        find.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2)); // it
        find.instructions.add(fLoop);
        find.instructions.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{LEVEL, ALLOY_TANK, "java/util/Iterator"}, 0, new Object[0]));
        find.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        find.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        find.instructions.add(new JumpInsnNode(Opcodes.IFEQ, fDone));
        find.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        find.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        find.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, RECIPE_HOLDER));
        find.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RECIPE_HOLDER, "value", "()Lnet/minecraft/world/item/crafting/Recipe;", false));
        find.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, ALLOY_RECIPE));
        find.instructions.add(new VarInsnNode(Opcodes.ASTORE, 3)); // recipe
        find.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        find.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        find.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ALLOY_RECIPE, "getOutput", "()L" + FLUID_STACK + ";", false));
        find.instructions.add(new InsnNode(Opcodes.ICONST_0));
        find.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ALLOY_TANK, "canFit", "(L" + FLUID_STACK + ";I)Z", true));
        find.instructions.add(new JumpInsnNode(Opcodes.IFEQ, fNext));
        find.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        find.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        find.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ALLOY_RECIPE, "canPerform", "(L" + ALLOY_TANK_IF + ";)Z", false));
        find.instructions.add(new JumpInsnNode(Opcodes.IFEQ, fNext));
        find.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        find.instructions.add(new InsnNode(Opcodes.ARETURN));
        find.instructions.add(fNext);
        find.instructions.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{LEVEL, ALLOY_TANK, "java/util/Iterator"}, 0, new Object[0]));
        find.instructions.add(new JumpInsnNode(Opcodes.GOTO, fLoop));
        find.instructions.add(fDone);
        find.instructions.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{LEVEL, ALLOY_TANK, "java/util/Iterator"}, 0, new Object[0]));
        find.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        find.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(find);

        // public static void pruneRemoved(IdentityHashMap<Entity, ?> map)
        MethodNode pr = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "pruneRemoved", "(Ljava/util/IdentityHashMap;)V", null, null);
        LabelNode prRet = new LabelNode(), prLoop = new LabelNode(), prNext = new LabelNode();
        pr.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pr.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/IdentityHashMap", "size", "()I", false));
        pr.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 16));
        pr.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPLE, prRet));
        pr.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pr.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/IdentityHashMap", "keySet", "()Ljava/util/Set;", false));
        pr.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
        pr.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        pr.instructions.add(prLoop);
        pr.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{"java/util/IdentityHashMap", "java/util/Iterator"}, 0, new Object[0]));
        pr.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        pr.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        pr.instructions.add(new JumpInsnNode(Opcodes.IFEQ, prRet));
        pr.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        pr.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        pr.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/entity/Entity"));
        pr.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Entity", "isRemoved", "()Z", false));
        pr.instructions.add(new JumpInsnNode(Opcodes.IFEQ, prNext));
        pr.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        pr.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "remove", "()V", true));
        pr.instructions.add(prNext);
        pr.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{"java/util/IdentityHashMap", "java/util/Iterator"}, 0, new Object[0]));
        pr.instructions.add(new JumpInsnNode(Opcodes.GOTO, prLoop));
        pr.instructions.add(prRet);
        pr.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"java/util/IdentityHashMap"}, 0, new Object[0]));
        pr.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(pr);

        // public static BlockEntity getLoadedBlockEntity(Level level, BlockPos pos)
        MethodNode gbe = new MethodNode(
            Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
            "getLoadedBlockEntity",
            "(L" + LEVEL + ";L" + BLOCK_POS + ";)L" + BLOCK_ENTITY + ";",
            null, null
        );
        LabelNode gbeLoad = new LabelNode();
        gbe.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        gbe.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        gbe.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isLoaded", "(L" + BLOCK_POS + ";)Z", false));
        gbe.instructions.add(new JumpInsnNode(Opcodes.IFNE, gbeLoad));
        gbe.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        gbe.instructions.add(new InsnNode(Opcodes.ARETURN));
        gbe.instructions.add(gbeLoad);
        gbe.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{LEVEL, BLOCK_POS}, 0, new Object[0]));
        gbe.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        gbe.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        gbe.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getBlockEntity", "(L" + BLOCK_POS + ";)L" + BLOCK_ENTITY + ";", false));
        gbe.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(gbe);

        return emitAndVerify(cn);
    }

    private static byte[] emitAndVerify(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(new CheckClassAdapter(cw, true));
        byte[] out = cw.toByteArray();
        ClassNode vcn = new ClassNode();
        new ClassReader(out).accept(vcn, ClassReader.EXPAND_FRAMES);
        for (MethodNode mn : vcn.methods) {
            try {
                new Analyzer<>(new BasicVerifier()).analyze(vcn.name, mn);
            } catch (Exception e) {
                throw new RuntimeException("BasicVerifier failed: " + vcn.name + "." + mn.name + mn.desc + ": " + e, e);
            }
        }
        return out;
    }

    private static ClassNode read(byte[] bytes) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        n = n.getNext();
        while (n instanceof LineNumberNode || n instanceof LabelNode || n instanceof FrameNode) {
            n = n.getNext();
        }
        return n;
    }

    // Patch: iload <var>; ifne L -> iload <var>; iconst_1; if_icmpne L
    private static boolean patchLeftZeroCheck(ClassNode cn, String sig, int varIdx) {
        int p = sig.indexOf('(');
        MethodNode mn = findMethod(cn, sig.substring(0, p), sig.substring(p));
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode v && v.getOpcode() == Opcodes.ILOAD && v.var == varIdx) {
                AbstractInsnNode nx = nextReal(n);
                if (nx instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNE) {
                    mn.instructions.insert(n, new InsnNode(Opcodes.ICONST_1));
                    j.setOpcode(Opcodes.IF_ICMPNE);
                    return true;
                }
            }
        }
        return false;
    }

    // Patch: iload <var>; ifeq L_in; iload <var>; iconst_1; if_icmpne L_out
    //    ->  iload <var>; iconst_1; if_icmpeq L_in; iload <var>; iconst_3; if_icmpne L_out
    private static int patchButtonPair01To13(MethodNode mn, int varIdx) {
        int count = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode v1 && v1.getOpcode() == Opcodes.ILOAD && v1.var == varIdx) {
                AbstractInsnNode j1 = nextReal(v1);
                if (!(j1 instanceof JumpInsnNode jj1) || jj1.getOpcode() != Opcodes.IFEQ) continue;
                AbstractInsnNode v2 = nextReal(j1);
                if (!(v2 instanceof VarInsnNode vv2) || vv2.getOpcode() != Opcodes.ILOAD || vv2.var != varIdx) continue;
                AbstractInsnNode c1 = nextReal(v2);
                if (c1 == null || c1.getOpcode() != Opcodes.ICONST_1) continue;
                AbstractInsnNode j2 = nextReal(c1);
                if (!(j2 instanceof JumpInsnNode jj2) || jj2.getOpcode() != Opcodes.IF_ICMPNE) continue;
                mn.instructions.insert(v1, new InsnNode(Opcodes.ICONST_1));
                jj1.setOpcode(Opcodes.IF_ICMPEQ);
                mn.instructions.set(c1, new InsnNode(Opcodes.ICONST_3));
                count++;
            }
        }
        return count;
    }

    private static int normalizeTryClickArg(MethodNode mn, int varIdx) {
        int count = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && "tryClick".equals(m.name) && "(IIII)Z".equals(m.desc)) {
                AbstractInsnNode cBase = n.getPrevious();
                while (cBase instanceof LineNumberNode || cBase instanceof LabelNode || cBase instanceof FrameNode) cBase = cBase.getPrevious();
                // Find the iload <varIdx> pushing the button arg before baseIndex computation
                AbstractInsnNode scan = cBase;
                for (int steps = 0; steps < 6 && scan != null; steps++) {
                    if (scan instanceof VarInsnNode v && v.getOpcode() == Opcodes.ILOAD && v.var == varIdx) {
                        mn.instructions.insert(scan, new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "sdlToTankButton", "(I)I", false));
                        count++;
                        break;
                    }
                    scan = scan.getPrevious();
                }
            }
        }
        return count;
    }

    private static void patchAlloyerOrMelter(ClassNode cn) {
        MethodNode mn = findMethod(cn, "mouseClicked", "(L" + MOUSE_EVT + ";Z)Z");
        if (patchButtonPair01To13(mn, 7) != 1) throw new IllegalStateException("pair mismatch in " + cn.name);
        if (normalizeTryClickArg(mn, 7) < 2) throw new IllegalStateException("tryClick mismatch in " + cn.name);
    }

    private static void patchHeatingStructureScreen(ClassNode cn) {
        MethodNode mn = findMethod(cn, "mouseClicked", "(L" + MOUSE_EVT + ";Z)Z");
        // 1. bucketButtonHovered check: iload 7; ifne L -> iconst_1; if_icmpne L
        int bucketFixed = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode v && v.getOpcode() == Opcodes.ILOAD && v.var == 7) {
                AbstractInsnNode nx = nextReal(n);
                if (nx instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNE) {
                    mn.instructions.insert(n, new InsnNode(Opcodes.ICONST_1));
                    j.setOpcode(Opcodes.IF_ICMPNE);
                    bucketFixed++;
                }
            }
        }
        if (bucketFixed != 1) throw new IllegalStateException("bucketFixed=" + bucketFixed);
        // 2. both 0||1 pairs -> 1||3
        if (patchButtonPair01To13(mn, 7) != 2) throw new IllegalStateException("pair mismatch in HeatingStructureScreen");
        // 3. right-click drain branch: ONLY the branch right after second pair that reads this.tank
        int drainFixed = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode v && v.getOpcode() == Opcodes.ILOAD && v.var == 7) {
                AbstractInsnNode c = nextReal(v);
                AbstractInsnNode j = c != null ? nextReal(c) : null;
                if (c != null && c.getOpcode() == Opcodes.ICONST_1 && j instanceof JumpInsnNode jj && jj.getOpcode() == Opcodes.IF_ICMPNE) {
                    AbstractInsnNode after = nextReal(j);
                    AbstractInsnNode after2 = after != null ? nextReal(after) : null;
                    if (after instanceof VarInsnNode av && av.var == 0 && after2 instanceof FieldInsnNode f && "tank".equals(f.name)) {
                        mn.instructions.set(c, new InsnNode(Opcodes.ICONST_3));
                        drainFixed++;
                    }
                }
            }
        }
        if (drainFixed != 1) throw new IllegalStateException("drainFixed=" + drainFixed);
        if (normalizeTryClickArg(mn, 7) != 1) throw new IllegalStateException("tryClick mismatch in HeatingStructureScreen");
    }

    private static void patchToolContainerScreen(ClassNode cn) {
        MethodNode mn = findMethod(cn, "mouseClicked", "(L" + MOUSE_EVT + ";Z)Z");
        int pairs = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && MOUSE_EVT.equals(m.owner) && "button".equals(m.name)) {
                AbstractInsnNode nx = nextReal(m);
                if (nx instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFEQ) {
                    mn.instructions.insert(m, new InsnNode(Opcodes.ICONST_1));
                    j.setOpcode(Opcodes.IF_ICMPEQ);
                    pairs++;
                } else if (nx != null && nx.getOpcode() == Opcodes.ICONST_1) {
                    AbstractInsnNode j2 = nextReal(nx);
                    if (j2 instanceof JumpInsnNode jj && jj.getOpcode() == Opcodes.IF_ICMPNE) {
                        mn.instructions.set(nx, new InsnNode(Opcodes.ICONST_3));
                        pairs++;
                    }
                } else if (nx != null && nx.getOpcode() == Opcodes.ICONST_0) {
                    AbstractInsnNode call = nextReal(nx);
                    if (call instanceof MethodInsnNode cm && "tryClick".equals(cm.name)) {
                        mn.instructions.insert(m, new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "sdlToTankButton", "(I)I", false));
                        pairs++;
                    }
                }
            }
        }
        if (pairs != 3) throw new IllegalStateException("ToolContainerScreen pairs=" + pairs);
    }

    private static void patchSmelteryTank(ClassNode cn) {
        MethodNode mn = findMethod(cn, "setFluids", "(Ljava/util/List;)V");
        AbstractInsnNode start = null, end = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && "java/util/List".equals(m.owner) && "stream".equals(m.name)) start = n;
            if (start != null && n instanceof MethodInsnNode m && "java/util/stream/IntStream".equals(m.owner) && "reduce".equals(m.name)) {
                end = n;
                break;
            }
        }
        if (start == null || end == null) throw new IllegalStateException("SmelteryTank stream not found");
        AbstractInsnNode cur = start.getNext();
        while (cur != null && cur != end) {
            AbstractInsnNode nxt = cur.getNext();
            mn.instructions.remove(cur);
            cur = nxt;
        }
        mn.instructions.remove(end);
        mn.instructions.set(start, new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "sumFluidAmounts", "(Ljava/util/List;)I", false));
    }

    private static void patchSingleAlloying(ClassNode cn) {
        MethodNode mn = findMethod(cn, "findRecipe", "()L" + ALLOY_RECIPE + ";");
        // Replace from `aload_1; invokestatic Util.getRecipeMap` down to `aconst_null; areturn`
        AbstractInsnNode start = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 1) {
                AbstractInsnNode nx = nextReal(v);
                if (nx instanceof MethodInsnNode m && UTIL.equals(m.owner) && "getRecipeMap".equals(m.name)) {
                    start = v;
                    break;
                }
            }
        }
        if (start == null) throw new IllegalStateException("SingleAlloyingModule pattern not found");
        // Remove everything from start to end of method and replace cleanly
        while (start.getNext() != null) mn.instructions.remove(start.getNext());
        InsnList il = new InsnList();
        LabelNode retNull = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "alloyTank", "L" + ALLOY_TANK + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "findAlloyRecipe", "(L" + LEVEL + ";L" + ALLOY_TANK + ";)L" + ALLOY_RECIPE + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, retNull));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "lastRecipe", "L" + ALLOY_RECIPE + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(retNull);
        il.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{cn.name, LEVEL, ALLOY_RECIPE}, 0, new Object[0]));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new InsnNode(Opcodes.ARETURN));
        mn.instructions.insertBefore(start, il);
        mn.instructions.remove(start);
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
    }

    private static void patchPartSwapCasting(ClassNode cn) {
        MethodNode mn = findMethod(cn, "getFluidAmount", "(Ljava/util/List;)I");
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "maxFluidAmount", "(Ljava/util/List;)I", false));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));
    }

    private static void patchAbstractMaterialCasting(ClassNode cn) {
        MethodNode mn = findMethod(cn, "resizeFluids", "(Ljava/util/List;)Ljava/util/List;");
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        LabelNode retSame = new LabelNode();
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "itemCost", "I"));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_1));
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPEQ, retSame));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "itemCost", "I"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "resizeFluids", "(Ljava/util/List;I)Ljava/util/List;", false));
        mn.instructions.add(new InsnNode(Opcodes.ARETURN));
        mn.instructions.add(retSame);
        mn.instructions.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{cn.name, "java/util/List"}, 0, new Object[0]));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new InsnNode(Opcodes.ARETURN));
    }

    private static void patchSlimeBounceHandler(ClassNode cn) {
        // In onLivingTick: also remove if entity.isRemoved()
        MethodNode tick = findMethod(cn, "onLivingTick", "(Lnet/neoforged/neoforge/event/tick/EntityTickEvent$Pre;)V");
        boolean patchedTick = false;
        for (AbstractInsnNode n = tick.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && LIVING_ENTITY.equals(m.owner) && "isFallFlying".equals(m.name)) {
                AbstractInsnNode j = nextReal(m);
                if (j instanceof JumpInsnNode jj && jj.getOpcode() == Opcodes.IFNE) {
                    InsnList add = new InsnList();
                    add.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    add.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LIVING_ENTITY, "isRemoved", "()Z", false));
                    add.add(new JumpInsnNode(Opcodes.IFNE, jj.label));
                    tick.instructions.insertBefore(n.getPrevious(), add);
                    patchedTick = true;
                    break;
                }
            }
        }
        if (!patchedTick) throw new IllegalStateException("SlimeBounceHandler.onLivingTick pattern not found");

        // In addBounceHandler(LivingEntity, Vec3): prune removed entries before put
        MethodNode addM = findMethod(cn, "addBounceHandler", "(L" + LIVING_ENTITY + ";Lnet/minecraft/world/phys/Vec3;)V");
        boolean patchedAdd = false;
        for (AbstractInsnNode n = addM.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode f && f.getOpcode() == Opcodes.GETSTATIC && "BOUNCING_ENTITIES".equals(f.name)) {
                // Find the call to put
                AbstractInsnNode scan = n;
                for (int k = 0; k < 12 && scan != null; k++) {
                    if (scan instanceof MethodInsnNode m && "put".equals(m.name)) {
                        InsnList pr = new InsnList();
                        pr.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "BOUNCING_ENTITIES", "Ljava/util/IdentityHashMap;"));
                        pr.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "pruneRemoved", "(Ljava/util/IdentityHashMap;)V", false));
                        addM.instructions.insertBefore(n, pr);
                        patchedAdd = true;
                        break;
                    }
                    scan = scan.getNext();
                }
                if (patchedAdd) break;
            }
        }
        if (!patchedAdd) throw new IllegalStateException("SlimeBounceHandler.addBounceHandler pattern not found");
    }

    private static void patchCistern(ClassNode cn) {
        MethodNode mn = findMethod(cn, "onFluidAdded", "(I)V");
        int fixed = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && LEVEL.equals(m.owner) && "getBlockEntity".equals(m.name)) {
                mn.instructions.set(n, new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "getLoadedBlockEntity", "(L" + LEVEL + ";L" + BLOCK_POS + ";)L" + BLOCK_ENTITY + ";", false));
                fixed++;
            }
        }
        if (fixed != 1) throw new IllegalStateException("CisternBlockEntity.onFluidAdded fixed=" + fixed);
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path jar = Path.of(args[1]);
        Path outDir = args.length > 2 ? Path.of(args[2]) : null;

        try (ZipFile zf = new ZipFile(jar.toFile())) {
            boolean hasHelper = zf.getEntry(HELPER + ".class") != null;
            if ("check".equals(mode)) {
                System.out.println(hasHelper ? "PATCHED" : "UNPATCHED");
                return;
            }
            if (hasHelper) {
                System.out.println("ALREADY_PATCHED");
                return;
            }
            Files.createDirectories(outDir);
            // Helper
            Files.write(outDir.resolve(HELPER.replace('/', '_') + ".class"), buildHelper());
            // 11 simple button==0 -> button==1 classes
            for (int i = 0; i < LEFT_ZERO_CLASSES.length; i++) {
                String cls = LEFT_ZERO_CLASSES[i];
                ClassNode cn = read(zf.getInputStream(zf.getEntry(cls + ".class")).readAllBytes());
                if (!patchLeftZeroCheck(cn, LEFT_ZERO_METHODS[i], LEFT_ZERO_VARS[i])) {
                    throw new IllegalStateException("No button==0 match in " + cls + "." + LEFT_ZERO_METHODS[i]);
                }
                Files.write(outDir.resolve(cls.replace('/', '_') + ".class"), emitAndVerify(cn));
            }
            // Tank screens
            String[] pairScreens = {
                "slimeknights/tconstruct/smeltery/client/screen/AlloyerScreen",
                "slimeknights/tconstruct/smeltery/client/screen/MelterScreen",
            };
            for (String cls : pairScreens) {
                ClassNode cn = read(zf.getInputStream(zf.getEntry(cls + ".class")).readAllBytes());
                patchAlloyerOrMelter(cn);
                Files.write(outDir.resolve(cls.replace('/', '_') + ".class"), emitAndVerify(cn));
            }
            {
                String cls = "slimeknights/tconstruct/smeltery/client/screen/HeatingStructureScreen";
                ClassNode cn = read(zf.getInputStream(zf.getEntry(cls + ".class")).readAllBytes());
                patchHeatingStructureScreen(cn);
                Files.write(outDir.resolve(cls.replace('/', '_') + ".class"), emitAndVerify(cn));
            }
            {
                String cls = "slimeknights/tconstruct/tools/client/ToolContainerScreen";
                ClassNode cn = read(zf.getInputStream(zf.getEntry(cls + ".class")).readAllBytes());
                patchToolContainerScreen(cn);
                Files.write(outDir.resolve(cls.replace('/', '_') + ".class"), emitAndVerify(cn));
            }
            // Streams
            {
                String cls = "slimeknights/tconstruct/smeltery/block/entity/tank/SmelteryTank";
                ClassNode cn = read(zf.getInputStream(zf.getEntry(cls + ".class")).readAllBytes());
                patchSmelteryTank(cn);
                Files.write(outDir.resolve(cls.replace('/', '_') + ".class"), emitAndVerify(cn));
            }
            {
                String cls = "slimeknights/tconstruct/smeltery/block/entity/module/alloying/SingleAlloyingModule";
                ClassNode cn = read(zf.getInputStream(zf.getEntry(cls + ".class")).readAllBytes());
                patchSingleAlloying(cn);
                Files.write(outDir.resolve(cls.replace('/', '_') + ".class"), emitAndVerify(cn));
            }
            {
                String cls = "slimeknights/tconstruct/library/recipe/casting/material/PartSwapCastingRecipe";
                ClassNode cn = read(zf.getInputStream(zf.getEntry(cls + ".class")).readAllBytes());
                patchPartSwapCasting(cn);
                Files.write(outDir.resolve(cls.replace('/', '_') + ".class"), emitAndVerify(cn));
            }
            {
                String cls = "slimeknights/tconstruct/library/recipe/casting/material/AbstractMaterialCastingRecipe";
                ClassNode cn = read(zf.getInputStream(zf.getEntry(cls + ".class")).readAllBytes());
                patchAbstractMaterialCasting(cn);
                Files.write(outDir.resolve(cls.replace('/', '_') + ".class"), emitAndVerify(cn));
            }
            // Leak & Cistern
            {
                String cls = "slimeknights/tconstruct/library/utils/SlimeBounceHandler";
                ClassNode cn = read(zf.getInputStream(zf.getEntry(cls + ".class")).readAllBytes());
                patchSlimeBounceHandler(cn);
                Files.write(outDir.resolve(cls.replace('/', '_') + ".class"), emitAndVerify(cn));
            }
            {
                String cls = "knightminer/ceramics/blocks/entity/CisternBlockEntity";
                ClassNode cn = read(zf.getInputStream(zf.getEntry(cls + ".class")).readAllBytes());
                patchCistern(cn);
                Files.write(outDir.resolve(cls.replace('/', '_') + ".class"), emitAndVerify(cn));
            }
            System.out.println("PATCHED");
        }
    }
}
"""

def compile_helper(td: Path, asm_cp: str) -> Path:
    src = td / "PatchTinkersSlice9.java"
    src.write_text(JAVA_SRC, encoding="utf-8")
    out = td / "classes"
    out.mkdir()
    subprocess.check_call([find_java_tool("javac"), "-cp", asm_cp, "-d", str(out), str(src)])
    return out


def add_new_entries_atomic(jar_path: Path, replacements: dict[str, bytes], new_entries: dict[str, bytes]) -> None:
    if not new_entries:
        rewrite_jar_atomic(jar_path, replacements)
        return
    tmp = jar_path.with_name(jar_path.name + ".tmp")
    if tmp.exists():
        tmp.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for info in zin.infolist():
                    data = replacements.get(info.filename)
                    if data is None:
                        data = zin.read(info.filename)
                    oi = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                    oi.external_attr = info.external_attr
                    oi.internal_attr = info.internal_attr
                    oi.create_system = info.create_system
                    oi.comment = info.comment
                    oi.extra = info.extra
                    oi.compress_type = zipfile.ZIP_STORED if (info.is_dir() or info.compress_type == zipfile.ZIP_STORED) else zipfile.ZIP_DEFLATED
                    zout.writestr(oi, data)
                for name, data in sorted(new_entries.items()):
                    oi = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
                    oi.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(oi, data)
        verify_zip_integrity(tmp)
        os.replace(tmp, jar_path)
    except BaseException:
        if tmp.exists():
            tmp.unlink()
        raise


def process_jar(jar: Path, check: bool, helper_dir: Path, asm_cp: str) -> str:
    cp = str(helper_dir) + os.pathsep + asm_cp
    if check:
        return subprocess.check_output([find_java_tool("java"), "-cp", cp, "PatchTinkersSlice9", "check", str(jar)], text=True).strip()
    with tempfile.TemporaryDirectory() as td:
        out_dir = Path(td) / "out"
        st = subprocess.check_output([find_java_tool("java"), "-cp", cp, "PatchTinkersSlice9", "apply", str(jar), str(out_dir)], text=True).strip()
        if st != "PATCHED":
            return st
        with zipfile.ZipFile(jar, "r") as zf:
            existing = set(zf.namelist())
        reps: dict[str, bytes] = {}
        news: dict[str, bytes] = {}
        for f in sorted(out_dir.glob("*.class")):
            entry = f.stem.replace("_", "/") + ".class"
            # Restore original underscores carefully using mapping for known classes
            reps_or_news = f.read_bytes()
            if entry in existing:
                reps[entry] = reps_or_news
            else:
                news[entry] = reps_or_news
        # Wait: stems with underscores don't exist in target names, verify all resolved
        for name in list(news.keys()):
            if not name.endswith("OalgoSlice9Helper.class"):
                raise RuntimeError(f"Unexpected new class entry (underscore collision?): {name}")
        add_new_entries_atomic(jar, reps, news)
        return "PATCHED"


def verify_javap(jar: Path, class_names: list[str]) -> int:
    javap = find_java_tool("javap")
    proc = subprocess.run([javap, "-cp", str(jar), "-p", "-c", "-v"] + class_names, capture_output=True, text=True)
    return 0 if proc.returncode == 0 else 1


def self_test(jar: Path, helper_dir: Path, asm_cp: str) -> int:
    with tempfile.TemporaryDirectory() as td:
        t1 = Path(td) / "t1.jar"
        t2 = Path(td) / "t2.jar"
        neg = Path(td) / "neg.jar"
        t1.write_bytes(jar.read_bytes())
        t2.write_bytes(jar.read_bytes())
        with zipfile.ZipFile(neg, "w") as z:
            z.writestr("dummy.txt", b"not tinkers")
        r0 = process_jar(t1, True, helper_dir, asm_cp)
        r1 = process_jar(t1, False, helper_dir, asm_cp)
        chk = process_jar(t1, True, helper_dir, asm_cp)
        h1 = sha256_file(t1)
        r2 = process_jar(t1, False, helper_dir, asm_cp)
        h2 = sha256_file(t1)
        r1b = process_jar(t2, False, helper_dir, asm_cp)
        h3 = sha256_file(t2)
        idem = (r2 == "ALREADY_PATCHED" and h1 == h2)
        det = (r1 == "PATCHED" and r1b == "PATCHED" and h1 == h3)
        try:
            process_jar(neg, False, helper_dir, asm_cp)
            neg_ok = False
        except Exception:
            neg_ok = True
        with zipfile.ZipFile(t1, "r") as z:
            tz = z.testzip()
            bad_jij = sum(1 for i in z.infolist() if i.filename.startswith("META-INF/jarjar/") and i.filename.endswith(".jar") and i.compress_type != zipfile.ZIP_STORED)
        classes = [
            "slimeknights.tconstruct.OalgoSlice9Helper",
            "slimeknights.mantle.client.screen.SliderWidget",
            "slimeknights.mantle.client.screen.TabsWidget",
            "slimeknights.tconstruct.smeltery.client.screen.AlloyerScreen",
            "slimeknights.tconstruct.smeltery.client.screen.HeatingStructureScreen",
            "slimeknights.tconstruct.smeltery.client.screen.MelterScreen",
            "slimeknights.tconstruct.tools.client.ToolContainerScreen",
            "slimeknights.tconstruct.smeltery.block.entity.tank.SmelteryTank",
            "slimeknights.tconstruct.smeltery.block.entity.module.alloying.SingleAlloyingModule",
            "slimeknights.tconstruct.library.utils.SlimeBounceHandler",
            "knightminer.ceramics.blocks.entity.CisternBlockEntity",
        ]
        jp_err = verify_javap(t1, classes)
        print(f"r0={r0} r1={r1} chk={chk} r2={r2} IDEM={idem} DET={det} NEG={neg_ok} testzip={tz} bad_jij={bad_jij} javap_err={jp_err} sha256={h1}")
        return 0 if (idem and det and neg_ok and tz is None and bad_jij == 0 and jp_err == 0) else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if not args.jar.exists():
        print(f"JAR not found: {args.jar}", file=sys.stderr)
        return 2
    asm_cp = find_asm_classpath()
    with tempfile.TemporaryDirectory() as td:
        hd = compile_helper(Path(td), asm_cp)
        if args.self_test:
            return self_test(args.jar, hd, asm_cp)
        st = process_jar(args.jar, args.check, hd, asm_cp)
        print(st)
        if args.check:
            return 0 if st == "PATCHED" else 1
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
