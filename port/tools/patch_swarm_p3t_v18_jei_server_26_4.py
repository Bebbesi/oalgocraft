#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x + datapack patcher for v1.0.18 JEI,
server runtime, and client stability fixes across 9 MC 26.4 JARs:

1. Mekanism-Suite-26.4.jar:
   - giselle/jei_mekanism_multiblocks/client/gui/IntSliderWidget:
     Change IF_ICMPNE -> IF_ICMPLT in toRatio(int) and toValue(double) so
     min >= max returns early before Math.clamp(value, min, max), fixing
     EvaporationPlantWidget.<init> IllegalArgumentException: 2 > -13 in JEI.
2. hexerei-26.4.jar:
   - net/joefoxe/hexerei/data/recipes/{CrowFluteRecipe,BookOfShadowsRecipe}:
     Fix getInputs() to skip empty Optional<Ingredient> entries instead of
     eagerly calling Ingredient.of(new ItemLike[0]) (MC 26.4 throws
     UnsupportedOperationException: Ingredients can't be empty), and expose
     getOptionalInputs() -> List<Optional<Ingredient>>.
   - net/joefoxe/hexerei/integration/jei/{FluteRecipeCategory,BookOfShadowsRecipeCategory}:
     Update setRecipe(...) to iterate getOptionalInputs() over the 3x3 grid
     and add slots only for present Optionals, preserving exact crafting layout.
3. Worldgen-Suite-26.4.jar:
   - data/integrated_api/integrated_structure_map_trades/idas_maps.json:
     Fix mapIcon values from texture asset names (*_banner) or legacy uppercase
     (BANNER_*) to MC 26.4 MapDecorationTypes registry keys (banner_red,
     banner_brown, banner_cyan, banner_yellow, banner_orange, ...).
4. crimson_curse-26.4.jar:
   - data/{crimson_curse,cc_loot}/function/**/*.mcfunction:
     Migrate legacy MC 1.21 quoted JSON text components (CustomName:'[...]',
     CustomName:"\"...\"", item_name='[...]', custom_name='[...]', lore=['[...]'])
     to native MC 26.4 SNBT text components, fixing raw JSON mob death messages.
5. Titanium-Suite-26.4.jar:
   - com/buuz135/functionalstorage/world/EnderSavedData.getInstance(LevelAccessor):
     Guard instanceof ClientLevel branch with FMLEnvironment.getDist().isClient()
     so dedicated server never loads ClientLevel on non-ServerLevel accessors.
6. Supplementaries-Suite-26.4.jar:
   - net/mehvahdjukaar/supplementaries/common/items/SoapItem.hasBeenEatenBefore:
     Guard instanceof LocalPlayer branch with FMLEnvironment.getDist().isClient()
     so dedicated server never loads LocalPlayer for non-ServerPlayer entities.
7. Create-Suite-26.4.jar:
   - dev/lopyluna/dndesires/register/DesiresCreativeTabs.addCreative:
     Populate BASE_TAB from DnDesires.REG.getAll(Registries.ITEM) (excluding
     BurstPackageItem) when the tab is empty, eliminating the JEI empty
     Item Group WARN for DnDesires and restoring DnDesires items in Creative/JEI.
8. DistantHorizons-3.4.1-26.4-fabric-neoforge.jar:
   - com/seibel/distanthorizons/common/wrappers/block/AbstractDhTintGetter.tryGetBlockTint:
     Guard null this.fullDataSource by falling back to
     tryGetClientBiomeColor(resolver, this.biomeWrapper), fixing LOD color NPE.
9. libraryferret-neoforge-26.4-5.0.1.jar:
   - io/github/jtorleonstudios/libraryferret/services/StructureSetPatchService:
     Downgrade "The TODO config not applied values will be used instead."
     Logger.warn -> Logger.debug to silence 11x startup WARN spam.

Strict bytecode/resource precondition guards return exit code 2 on mismatch.
Deterministic ZIP timestamps (1980-01-01 00:00:00) and sorted entries.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

ZIP_DT = (1980, 1, 1, 0, 0, 0)

MEKANISM_SLIDER_CLASS = "giselle/jei_mekanism_multiblocks/client/gui/IntSliderWidget.class"
HEXEREI_CLASSES = (
    "net/joefoxe/hexerei/data/recipes/CrowFluteRecipe.class",
    "net/joefoxe/hexerei/data/recipes/BookOfShadowsRecipe.class",
    "net/joefoxe/hexerei/integration/jei/FluteRecipeCategory.class",
    "net/joefoxe/hexerei/integration/jei/BookOfShadowsRecipeCategory.class",
)
TITANIUM_CLASS = "com/buuz135/functionalstorage/world/EnderSavedData.class"
SUPPLEMENTARIES_CLASS = "net/mehvahdjukaar/supplementaries/common/items/SoapItem.class"
CREATE_DND_CLASS = "dev/lopyluna/dndesires/register/DesiresCreativeTabs.class"
DH_TINT_CLASS = "com/seibel/distanthorizons/common/wrappers/block/AbstractDhTintGetter.class"
LF_PATCH_CLASS = "io/github/jtorleonstudios/libraryferret/services/StructureSetPatchService.class"

IDAS_MAPS = "data/integrated_api/integrated_structure_map_trades/idas_maps.json"

BANNER_COLORS = (
    "white", "orange", "magenta", "light_blue",
    "yellow", "lime", "pink", "gray",
    "light_gray", "cyan", "purple", "blue",
    "brown", "green", "red", "black",
)
BANNER_ICON_FIXES = {}
for _c in BANNER_COLORS:
    BANNER_ICON_FIXES[f"{_c}_banner"] = f"banner_{_c}"
    BANNER_ICON_FIXES[f"BANNER_{_c.upper()}"] = f"banner_{_c}"

VALID_BANNER_ICONS = {f"banner_{_c}" for _c in BANNER_COLORS}

# Precompiled regexes for crimson_curse .mcfunction SNBT migration
RE_CC_CUSTOM_JSON_COLOR = re.compile(
    r"""CustomName:'\[\{"text":"([^"]+)",(?:"color"|color):"([^"]+)"\}\]'"""
)
RE_CC_CUSTOM_JSON_PLAIN = re.compile(
    r"""CustomName:'\[\{"text":"([^"]+)"\}\]'"""
)
RE_CC_CUSTOM_ESCAPED = re.compile(
    r'CustomName:"\\"([^"]+)\\""'
)
RE_CC_ITEM_OR_CUSTOM_NAME = re.compile(
    r"""(item_name|custom_name)='\["",\{"text":"([^"]+)","italic":false\}\]'"""
)
RE_CC_LORE_JSON = re.compile(
    r"""lore=\['\["",\{"text":"([^"]+)","italic":false,"color":"([^"]+)"\}\]'\]"""
)
RE_CC_LEGACY_ANY = re.compile(
    r"""(?:CustomName:'[^']*'|CustomName:"\\"[^"]*\\""|(?:item_name|custom_name)='[^']*'|lore=\[[^\]]*'[^']*'[^\]]*\])"""
)

JAVA_PATCHER_SRC = r'''
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import java.nio.file.*;
import java.util.*;

public final class V18JeiServerPatcher {
    static final int RC_OK = 0;
    static final int RC_NEEDS_PATCH = 1;
    static final int RC_PRECOND_FAIL = 2;

    static final String FML_ENV = "net/neoforged/fml/loading/FMLEnvironment";
    static final String DIST = "net/neoforged/api/distmarker/Dist";

    static final class SafeClassWriter extends ClassWriter {
        SafeClassWriter(ClassReader cr, int flags) {
            super(cr, flags);
        }

        @Override
        protected String getCommonSuperClass(String type1, String type2) {
            if (type1.equals(type2)) {
                return type1;
            }
            try {
                return super.getCommonSuperClass(type1, type2);
            } catch (Throwable t) {
                return "java/lang/Object";
            }
        }
    }

    public static void main(String[] args) throws Exception {
        if (args.length < 4) {
            System.err.println("Usage: V18JeiServerPatcher <check|apply> <target> <inDir> <outDir>");
            System.exit(RC_PRECOND_FAIL);
        }
        boolean checkOnly = "check".equals(args[0]);
        String target = args[1];
        Path inDir = Path.of(args[2]);
        Path outDir = Path.of(args[3]);
        Files.createDirectories(outDir);

        int pending = switch (target) {
            case "mekanism" -> patchMekanismSlider(inDir, outDir, checkOnly);
            case "hexerei" -> patchHexerei(inDir, outDir, checkOnly);
            case "titanium" -> patchTitaniumEnderSavedData(inDir, outDir, checkOnly);
            case "supplementaries" -> patchSupplementariesSoap(inDir, outDir, checkOnly);
            case "create" -> patchCreateDnDesiresTab(inDir, outDir, checkOnly);
            case "dh" -> patchDhTintGetter(inDir, outDir, checkOnly);
            case "libraryferret" -> patchLibraryFerretTodoWarn(inDir, outDir, checkOnly);
            default -> {
                System.err.println("Unknown target: " + target);
                System.exit(RC_PRECOND_FAIL);
                yield 0;
            }
        };
        System.out.println("CLASS_PENDING=" + pending);
        if (checkOnly && pending > 0) {
            System.exit(RC_NEEDS_PATCH);
        }
        System.exit(RC_OK);
    }

    private static ClassNode readClass(Path inDir, String rel, int readFlags) throws Exception {
        Path p = inDir.resolve(rel);
        if (!Files.exists(p)) {
            System.err.println("PRECOND_FAIL: missing class " + rel);
            System.exit(RC_PRECOND_FAIL);
        }
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        new ClassReader(Files.readAllBytes(p)).accept(cn, readFlags);
        return cn;
    }

    private static void writeClass(Path inDir, Path outDir, String rel, ClassNode cn, int writerFlags) throws Exception {
        Path inFile = inDir.resolve(rel);
        ClassReader cr = new ClassReader(Files.readAllBytes(inFile));
        ClassWriter cw = (writerFlags == 0)
            ? new ClassWriter(cr, 0)
            : new SafeClassWriter(cr, writerFlags);
        cn.accept(cw);
        Path outFile = outDir.resolve(rel);
        Files.createDirectories(outFile.getParent());
        Files.write(outFile, cw.toByteArray());
    }

    private static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) {
                return mn;
            }
        }
        System.err.println("PRECOND_FAIL: missing method " + cn.name + "." + name + desc);
        System.exit(RC_PRECOND_FAIL);
        return null;
    }

    private static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) {
                return true;
            }
        }
        return false;
    }

    private static boolean hasFmlDistCheck(MethodNode mn) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                && FML_ENV.equals(mi.owner) && "getDist".equals(mi.name)) {
                return true;
            }
        }
        return false;
    }

    // 1. Mekanism-Suite: IntSliderWidget.toRatio(I)D & toValue(D)I: IF_ICMPNE -> IF_ICMPLT
    static int patchMekanismSlider(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        String rel = "giselle/jei_mekanism_multiblocks/client/gui/IntSliderWidget.class";
        ClassNode cn = readClass(inDir, rel, 0);
        MethodNode toRatio = requireMethod(cn, "toRatio", "(I)D");
        MethodNode toValue = requireMethod(cn, "toValue", "(D)I");

        JumpInsnNode ratioJump = findMinMaxCompare(toRatio);
        JumpInsnNode valueJump = findMinMaxCompare(toValue);
        if (ratioJump == null || valueJump == null) {
            System.err.println("PRECOND_FAIL [IntSliderWidget]: could not locate min/max compare jump");
            System.exit(RC_PRECOND_FAIL);
        }
        boolean ratioFixed = ratioJump.getOpcode() == Opcodes.IF_ICMPLT;
        boolean valueFixed = valueJump.getOpcode() == Opcodes.IF_ICMPLT;
        boolean ratioOrig = ratioJump.getOpcode() == Opcodes.IF_ICMPNE;
        boolean valueOrig = valueJump.getOpcode() == Opcodes.IF_ICMPNE;

        if (ratioFixed && valueFixed) {
            System.out.println("OK_CLASS " + rel);
            return 0;
        }
        if (!(ratioOrig || ratioFixed) || !(valueOrig || valueFixed)) {
            System.err.println("PRECOND_FAIL [IntSliderWidget]: unexpected jump opcodes "
                + ratioJump.getOpcode() + " / " + valueJump.getOpcode());
            System.exit(RC_PRECOND_FAIL);
        }
        if (checkOnly) {
            System.out.println("PENDING_CLASS " + rel);
            return 1;
        }
        ratioJump.setOpcode(Opcodes.IF_ICMPLT);
        valueJump.setOpcode(Opcodes.IF_ICMPLT);
        writeClass(inDir, outDir, rel, cn, 0);
        System.out.println("PATCHED_CLASS " + rel);
        return 1;
    }

    private static JumpInsnNode findMinMaxCompare(MethodNode mn) {
        boolean sawGetMax = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && "getMaxValue".equals(mi.name) && "()I".equals(mi.desc)) {
                sawGetMax = true;
            } else if (sawGetMax && n instanceof JumpInsnNode ji
                && (ji.getOpcode() == Opcodes.IF_ICMPNE || ji.getOpcode() == Opcodes.IF_ICMPLT)) {
                return ji;
            }
        }
        return null;
    }

    // 2. Hexerei: CrowFluteRecipe + BookOfShadowsRecipe + FluteRecipeCategory + BookOfShadowsRecipeCategory
    static int patchHexerei(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        int pending = 0;
        pending += patchHexereiRecipe(inDir, outDir,
            "net/joefoxe/hexerei/data/recipes/CrowFluteRecipe.class", checkOnly);
        pending += patchHexereiRecipe(inDir, outDir,
            "net/joefoxe/hexerei/data/recipes/BookOfShadowsRecipe.class", checkOnly);
        pending += patchHexereiJeiCategory(inDir, outDir,
            "net/joefoxe/hexerei/integration/jei/FluteRecipeCategory.class",
            "net/joefoxe/hexerei/data/recipes/CrowFluteRecipe", checkOnly);
        pending += patchHexereiJeiCategory(inDir, outDir,
            "net/joefoxe/hexerei/integration/jei/BookOfShadowsRecipeCategory.class",
            "net/joefoxe/hexerei/data/recipes/BookOfShadowsRecipe", checkOnly);
        return pending;
    }

    private static int patchHexereiRecipe(Path inDir, Path outDir, String rel, boolean checkOnly) throws Exception {
        ClassNode cn = readClass(inDir, rel, ClassReader.SKIP_FRAMES);
        MethodNode getInputs = requireMethod(cn, "getInputs", "()Lnet/minecraft/core/NonNullList;");

        boolean hasEmptyOf = false;
        boolean hasPatternField = false;
        for (AbstractInsnNode n = getInputs.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                && "net/minecraft/world/item/crafting/Ingredient".equals(mi.owner)
                && "of".equals(mi.name)
                && "([Lnet/minecraft/world/level/ItemLike;)Lnet/minecraft/world/item/crafting/Ingredient;".equals(mi.desc)) {
                hasEmptyOf = true;
            }
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD
                && "pattern".equals(fi.name)
                && "Lnet/minecraft/world/item/crafting/ShapedRecipePattern;".equals(fi.desc)) {
                hasPatternField = true;
            }
        }
        boolean hasOptMethod = hasMethod(cn, "getOptionalInputs", "()Ljava/util/List;");
        if (!hasEmptyOf && hasOptMethod) {
            System.out.println("OK_CLASS " + rel);
            return 0;
        }
        if (!hasPatternField || (!hasEmptyOf && !hasOptMethod)) {
            System.err.println("PRECOND_FAIL [" + rel + "]: unexpected getInputs() shape (hasPattern="
                + hasPatternField + ", hasEmptyOf=" + hasEmptyOf + ", hasOpt=" + hasOptMethod + ")");
            System.exit(RC_PRECOND_FAIL);
        }
        if (checkOnly) {
            System.out.println("PENDING_CLASS " + rel);
            return 1;
        }

        // Rewrite getInputs() to skip empty Optionals cleanly:
        // NonNullList<Ingredient> list = NonNullList.create();
        // for (Optional<Ingredient> opt : this.pattern.ingredients()) {
        //     if (opt.isPresent()) list.add(opt.get());
        // }
        // return list;
        InsnList insns = new InsnList();
        LabelNode lLoop = new LabelNode();
        LabelNode lEnd = new LabelNode();
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
            "net/minecraft/core/NonNullList", "create", "()Lnet/minecraft/core/NonNullList;", false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 1));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "pattern",
            "Lnet/minecraft/world/item/crafting/ShapedRecipePattern;"));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
            "net/minecraft/world/item/crafting/ShapedRecipePattern", "ingredients", "()Ljava/util/List;", false));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
            "java/util/List", "iterator", "()Ljava/util/Iterator;", true));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 2));
        insns.add(lLoop);
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
            "java/util/Iterator", "hasNext", "()Z", true));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, lEnd));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
            "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        insns.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Optional"));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 3));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 3));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
            "java/util/Optional", "isPresent", "()Z", false));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, lLoop));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 3));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
            "java/util/Optional", "get", "()Ljava/lang/Object;", false));
        insns.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/crafting/Ingredient"));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
            "net/minecraft/core/NonNullList", "add", "(Ljava/lang/Object;)Z", false));
        insns.add(new InsnNode(Opcodes.POP));
        insns.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        insns.add(lEnd);
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new InsnNode(Opcodes.ARETURN));
        getInputs.instructions = insns;
        getInputs.tryCatchBlocks.clear();
        getInputs.localVariables = null;

        if (!hasOptMethod) {
            MethodNode optMn = new MethodNode(Opcodes.ACC_PUBLIC, "getOptionalInputs",
                "()Ljava/util/List;",
                "()Ljava/util/List<Ljava/util/Optional<Lnet/minecraft/world/item/crafting/Ingredient;>;>;",
                null);
            optMn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            optMn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "pattern",
                "Lnet/minecraft/world/item/crafting/ShapedRecipePattern;"));
            optMn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                "net/minecraft/world/item/crafting/ShapedRecipePattern", "ingredients", "()Ljava/util/List;", false));
            optMn.instructions.add(new InsnNode(Opcodes.ARETURN));
            cn.methods.add(optMn);
        }

        writeClass(inDir, outDir, rel, cn, ClassWriter.COMPUTE_FRAMES);
        System.out.println("PATCHED_CLASS " + rel);
        return 1;
    }

    private static int patchHexereiJeiCategory(Path inDir, Path outDir, String rel,
                                               String recipeInternal, boolean checkOnly) throws Exception {
        ClassNode cn = readClass(inDir, rel, ClassReader.SKIP_FRAMES);
        String desc = "(Lmezz/jei/api/gui/builder/IRecipeLayoutBuilder;L"
            + recipeInternal + ";Lmezz/jei/api/recipe/IFocusGroup;)V";
        MethodNode setRecipe = requireMethod(cn, "setRecipe", desc);

        boolean callsGetInputs = false;
        boolean callsGetOptionalInputs = false;
        for (AbstractInsnNode n = setRecipe.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && recipeInternal.equals(mi.owner)) {
                if ("getInputs".equals(mi.name)) callsGetInputs = true;
                if ("getOptionalInputs".equals(mi.name)) callsGetOptionalInputs = true;
            }
        }
        if (!callsGetInputs && callsGetOptionalInputs) {
            System.out.println("OK_CLASS " + rel);
            return 0;
        }
        if (!callsGetInputs) {
            System.err.println("PRECOND_FAIL [" + rel + "]: setRecipe does not call getInputs or getOptionalInputs");
            System.exit(RC_PRECOND_FAIL);
        }
        if (checkOnly) {
            System.out.println("PENDING_CLASS " + rel);
            return 1;
        }

        // builder.moveRecipeTransferButton(160, 90);
        // List<Optional<Ingredient>> inputs = recipe.getOptionalInputs();
        // int limit = Math.min(9, inputs.size());
        // for (int i = 0; i < limit; i++) {
        //     Optional<Ingredient> opt = inputs.get(i);
        //     if (opt.isPresent()) {
        //         builder.addSlot(INPUT, 15 + (i % 3) * 18, 19 + (i / 3) * 18).add(opt.get());
        //     }
        // }
        // builder.addSlot(OUTPUT, 109, 37).add(recipe.getOutput());
        InsnList insns = new InsnList();
        LabelNode lLoop = new LabelNode();
        LabelNode lNext = new LabelNode();
        LabelNode lDone = new LabelNode();

        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new IntInsnNode(Opcodes.SIPUSH, 160));
        insns.add(new IntInsnNode(Opcodes.BIPUSH, 90));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
            "mezz/jei/api/gui/builder/IRecipeLayoutBuilder", "moveRecipeTransferButton", "(II)V", true));

        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
            recipeInternal, "getOptionalInputs", "()Ljava/util/List;", false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 4));

        insns.add(new IntInsnNode(Opcodes.BIPUSH, 9));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 4));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
        insns.add(new VarInsnNode(Opcodes.ISTORE, 5));

        insns.add(new InsnNode(Opcodes.ICONST_0));
        insns.add(new VarInsnNode(Opcodes.ISTORE, 6));

        insns.add(lLoop);
        insns.add(new VarInsnNode(Opcodes.ILOAD, 6));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 5));
        insns.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));

        insns.add(new VarInsnNode(Opcodes.ALOAD, 4));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 6));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        insns.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Optional"));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 7));

        insns.add(new VarInsnNode(Opcodes.ALOAD, 7));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, lNext));

        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new FieldInsnNode(Opcodes.GETSTATIC,
            "mezz/jei/api/recipe/RecipeIngredientRole", "INPUT", "Lmezz/jei/api/recipe/RecipeIngredientRole;"));
        // x = 15 + (i % 3) * 18
        insns.add(new IntInsnNode(Opcodes.BIPUSH, 15));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 6));
        insns.add(new InsnNode(Opcodes.ICONST_3));
        insns.add(new InsnNode(Opcodes.IREM));
        insns.add(new IntInsnNode(Opcodes.BIPUSH, 18));
        insns.add(new InsnNode(Opcodes.IMUL));
        insns.add(new InsnNode(Opcodes.IADD));
        // y = 19 + (i / 3) * 18
        insns.add(new IntInsnNode(Opcodes.BIPUSH, 19));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 6));
        insns.add(new InsnNode(Opcodes.ICONST_3));
        insns.add(new InsnNode(Opcodes.IDIV));
        insns.add(new IntInsnNode(Opcodes.BIPUSH, 18));
        insns.add(new InsnNode(Opcodes.IMUL));
        insns.add(new InsnNode(Opcodes.IADD));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
            "mezz/jei/api/gui/builder/IRecipeLayoutBuilder", "addSlot",
            "(Lmezz/jei/api/recipe/RecipeIngredientRole;II)Lmezz/jei/api/gui/builder/IRecipeSlotBuilder;", true));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 7));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
        insns.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/crafting/Ingredient"));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
            "mezz/jei/api/gui/builder/IRecipeSlotBuilder", "add",
            "(Lnet/minecraft/world/item/crafting/Ingredient;)Lmezz/jei/api/gui/builder/IIngredientAcceptor;", true));
        insns.add(new InsnNode(Opcodes.POP));

        insns.add(lNext);
        insns.add(new IincInsnNode(6, 1));
        insns.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        insns.add(lDone);
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new FieldInsnNode(Opcodes.GETSTATIC,
            "mezz/jei/api/recipe/RecipeIngredientRole", "OUTPUT", "Lmezz/jei/api/recipe/RecipeIngredientRole;"));
        insns.add(new IntInsnNode(Opcodes.BIPUSH, 109));
        insns.add(new IntInsnNode(Opcodes.BIPUSH, 37));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
            "mezz/jei/api/gui/builder/IRecipeLayoutBuilder", "addSlot",
            "(Lmezz/jei/api/recipe/RecipeIngredientRole;II)Lmezz/jei/api/gui/builder/IRecipeSlotBuilder;", true));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
            recipeInternal, "getOutput", "()Lnet/minecraft/world/item/ItemStack;", false));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
            "mezz/jei/api/gui/builder/IRecipeSlotBuilder", "add",
            "(Lnet/minecraft/world/item/ItemStack;)Lmezz/jei/api/gui/builder/IIngredientAcceptor;", true));
        insns.add(new InsnNode(Opcodes.POP));
        insns.add(new InsnNode(Opcodes.RETURN));

        setRecipe.instructions = insns;
        setRecipe.tryCatchBlocks.clear();
        setRecipe.localVariables = null;

        writeClass(inDir, outDir, rel, cn, ClassWriter.COMPUTE_FRAMES);
        System.out.println("PATCHED_CLASS " + rel);
        return 1;
    }

    // 3. Titanium-Suite: EnderSavedData.getInstance(LevelAccessor) guard instanceof ClientLevel
    static int patchTitaniumEnderSavedData(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        String rel = "com/buuz135/functionalstorage/world/EnderSavedData.class";
        ClassNode cn = readClass(inDir, rel, 0);
        MethodNode mn = requireMethod(cn, "getInstance",
            "(Lnet/minecraft/world/level/LevelAccessor;)Lcom/buuz135/functionalstorage/world/EnderSavedData;");

        if (hasFmlDistCheck(mn)) {
            System.out.println("OK_CLASS " + rel);
            return 0;
        }
        // Locate ALOAD 0 ; INSTANCEOF ClientLevel ; IFEQ L_NULL
        AbstractInsnNode anchor = null;
        LabelNode nullLabel = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.INSTANCEOF
                && "net/minecraft/client/multiplayer/ClientLevel".equals(ti.desc)) {
                AbstractInsnNode prev = prevReal(ti);
                AbstractInsnNode next = nextReal(ti);
                if (prev instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 0
                    && next instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ) {
                    anchor = prev;
                    nullLabel = ji.label;
                    break;
                }
            }
        }
        if (anchor == null || nullLabel == null) {
            System.err.println("PRECOND_FAIL [EnderSavedData]: could not locate ALOAD 0 + INSTANCEOF ClientLevel + IFEQ");
            System.exit(RC_PRECOND_FAIL);
        }
        if (checkOnly) {
            System.out.println("PENDING_CLASS " + rel);
            return 1;
        }

        InsnList guard = new InsnList();
        guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, FML_ENV, "getDist", "()L" + DIST + ";", false));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DIST, "isClient", "()Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, nullLabel));
        mn.instructions.insertBefore(anchor, guard);

        writeClass(inDir, outDir, rel, cn, ClassWriter.COMPUTE_MAXS);
        System.out.println("PATCHED_CLASS " + rel);
        return 1;
    }

    // 4. Supplementaries-Suite: SoapItem.hasBeenEatenBefore(Player, Level) guard instanceof LocalPlayer
    static int patchSupplementariesSoap(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        String rel = "net/mehvahdjukaar/supplementaries/common/items/SoapItem.class";
        ClassNode cn = readClass(inDir, rel, 0);
        MethodNode mn = requireMethod(cn, "hasBeenEatenBefore",
            "(Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/level/Level;)Z");

        if (hasFmlDistCheck(mn)) {
            System.out.println("OK_CLASS " + rel);
            return 0;
        }
        AbstractInsnNode anchor = null;
        LabelNode falseLabel = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.INSTANCEOF
                && "net/minecraft/client/player/LocalPlayer".equals(ti.desc)) {
                AbstractInsnNode prev = prevReal(ti);
                AbstractInsnNode next = nextReal(ti);
                if (prev instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 0
                    && next instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ) {
                    anchor = prev;
                    falseLabel = ji.label;
                    break;
                }
            }
        }
        if (anchor == null || falseLabel == null) {
            System.err.println("PRECOND_FAIL [SoapItem]: could not locate ALOAD 0 + INSTANCEOF LocalPlayer + IFEQ");
            System.exit(RC_PRECOND_FAIL);
        }
        if (checkOnly) {
            System.out.println("PENDING_CLASS " + rel);
            return 1;
        }

        InsnList guard = new InsnList();
        guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, FML_ENV, "getDist", "()L" + DIST + ";", false));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DIST, "isClient", "()Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, falseLabel));
        mn.instructions.insertBefore(anchor, guard);

        writeClass(inDir, outDir, rel, cn, ClassWriter.COMPUTE_MAXS);
        System.out.println("PATCHED_CLASS " + rel);
        return 1;
    }

    // 5. Create-Suite: DesiresCreativeTabs.addCreative populates BASE_TAB when empty
    static int patchCreateDnDesiresTab(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        String rel = "dev/lopyluna/dndesires/register/DesiresCreativeTabs.class";
        ClassNode cn = readClass(inDir, rel, ClassReader.SKIP_FRAMES);
        MethodNode mn = requireMethod(cn, "addCreative",
            "(Lnet/neoforged/neoforge/event/BuildCreativeModeTabContentsEvent;)V");

        boolean callsRemove = false;
        boolean callsAccept = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                && "net/neoforged/neoforge/event/BuildCreativeModeTabContentsEvent".equals(mi.owner)) {
                if ("remove".equals(mi.name)) callsRemove = true;
                if ("accept".equals(mi.name)) callsAccept = true;
            }
        }
        if (callsAccept) {
            System.out.println("OK_CLASS " + rel);
            return 0;
        }
        if (!callsRemove) {
            System.err.println("PRECOND_FAIL [DesiresCreativeTabs]: addCreative lacks expected remove() call");
            System.exit(RC_PRECOND_FAIL);
        }
        if (checkOnly) {
            System.out.println("PENDING_CLASS " + rel);
            return 1;
        }

        // if (!event.getTabKey().equals(BASE_TAB.key())) return;
        // boolean populate = event.getParentEntries().isEmpty() && event.getSearchEntries().isEmpty();
        // for (RegistryEntry<?> entry : DnDesires.REG.getAll(Registries.ITEM)) {
        //     Object obj = entry.get();
        //     if (obj instanceof BurstPackageItem b) {
        //         if (!populate) event.remove(b.getDefaultInstance(), PARENT_AND_SEARCH_TABS);
        //     } else if (populate && obj instanceof Item item) {
        //         ItemStack stack = item.getDefaultInstance();
        //         if (!stack.isEmpty() && !event.getParentEntries().contains(stack)) {
        //             event.accept(stack, PARENT_AND_SEARCH_TABS);
        //         }
        //     }
        // }
        String ev = "net/neoforged/neoforge/event/BuildCreativeModeTabContentsEvent";
        String tabVis = "net/minecraft/world/item/CreativeModeTab$TabVisibility";
        InsnList insns = new InsnList();
        LabelNode lRet = new LabelNode();
        LabelNode lPopFalse = new LabelNode();
        LabelNode lAfterPop = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lNotBurst = new LabelNode();

        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ev, "getTabKey",
            "()Lnet/minecraft/resources/ResourceKey;", false));
        insns.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "BASE_TAB",
            "Lnet/neoforged/neoforge/registries/DeferredHolder;"));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
            "net/neoforged/neoforge/registries/DeferredHolder", "key",
            "()Lnet/minecraft/resources/ResourceKey;", false));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "equals",
            "(Ljava/lang/Object;)Z", false));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, lRet));

        // local 1: boolean populate
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ev, "getParentEntries",
            "()Lit/unimi/dsi/fastutil/objects/ObjectSortedSet;", false));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "isEmpty", "()Z", true));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, lPopFalse));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ev, "getSearchEntries",
            "()Lit/unimi/dsi/fastutil/objects/ObjectSortedSet;", false));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "isEmpty", "()Z", true));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, lPopFalse));
        insns.add(new InsnNode(Opcodes.ICONST_1));
        insns.add(new JumpInsnNode(Opcodes.GOTO, lAfterPop));
        insns.add(lPopFalse);
        insns.add(new InsnNode(Opcodes.ICONST_0));
        insns.add(lAfterPop);
        insns.add(new VarInsnNode(Opcodes.ISTORE, 1));

        // local 2: Iterator
        insns.add(new FieldInsnNode(Opcodes.GETSTATIC, "dev/lopyluna/dndesires/DnDesires", "REG",
            "Lcom/simibubi/create/foundation/data/CreateRegistrate;"));
        insns.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/registries/Registries", "ITEM",
            "Lnet/minecraft/resources/ResourceKey;"));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
            "com/simibubi/create/foundation/data/CreateRegistrate", "getAll",
            "(Lnet/minecraft/resources/ResourceKey;)Ljava/util/Collection;", false));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator",
            "()Ljava/util/Iterator;", true));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 2));

        insns.add(lLoop);
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, lRet));

        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next",
            "()Ljava/lang/Object;", true));
        insns.add(new TypeInsnNode(Opcodes.CHECKCAST, "com/tterrag/registrate/util/entry/RegistryEntry"));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
            "com/tterrag/registrate/util/entry/RegistryEntry", "get", "()Ljava/lang/Object;", false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 3));

        // BurstPackageItem check
        insns.add(new VarInsnNode(Opcodes.ALOAD, 3));
        insns.add(new TypeInsnNode(Opcodes.INSTANCEOF, "dev/lopyluna/dndesires/content/items/packages/BurstPackageItem"));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, lNotBurst));
        insns.add(new VarInsnNode(Opcodes.ILOAD, 1));
        insns.add(new JumpInsnNode(Opcodes.IFNE, lLoop));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 3));
        insns.add(new TypeInsnNode(Opcodes.CHECKCAST, "dev/lopyluna/dndesires/content/items/packages/BurstPackageItem"));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
            "dev/lopyluna/dndesires/content/items/packages/BurstPackageItem", "getDefaultInstance",
            "()Lnet/minecraft/world/item/ItemStack;", false));
        insns.add(new FieldInsnNode(Opcodes.GETSTATIC, tabVis, "PARENT_AND_SEARCH_TABS", "L" + tabVis + ";"));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ev, "remove",
            "(Lnet/minecraft/world/item/ItemStack;L" + tabVis + ";)V", false));
        insns.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        // else if (populate && obj instanceof Item)
        insns.add(lNotBurst);
        insns.add(new VarInsnNode(Opcodes.ILOAD, 1));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, lLoop));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 3));
        insns.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/world/item/Item"));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, lLoop));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 3));
        insns.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/Item"));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/Item",
            "getDefaultInstance", "()Lnet/minecraft/world/item/ItemStack;", false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 4));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 4));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack",
            "isEmpty", "()Z", false));
        insns.add(new JumpInsnNode(Opcodes.IFNE, lLoop));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ev, "getParentEntries",
            "()Lit/unimi/dsi/fastutil/objects/ObjectSortedSet;", false));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 4));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "contains",
            "(Ljava/lang/Object;)Z", true));
        insns.add(new JumpInsnNode(Opcodes.IFNE, lLoop));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 4));
        insns.add(new FieldInsnNode(Opcodes.GETSTATIC, tabVis, "PARENT_AND_SEARCH_TABS", "L" + tabVis + ";"));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ev, "accept",
            "(Lnet/minecraft/world/item/ItemStack;L" + tabVis + ";)V", false));
        insns.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        insns.add(lRet);
        insns.add(new InsnNode(Opcodes.RETURN));

        mn.instructions = insns;
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        writeClass(inDir, outDir, rel, cn, ClassWriter.COMPUTE_FRAMES);
        System.out.println("PATCHED_CLASS " + rel);
        return 1;
    }

    // 6. DistantHorizons: AbstractDhTintGetter.tryGetBlockTint null-guard this.fullDataSource
    static int patchDhTintGetter(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        String rel = "com/seibel/distanthorizons/common/wrappers/block/AbstractDhTintGetter.class";
        ClassNode cn = readClass(inDir, rel, 0);
        MethodNode mn = requireMethod(cn, "tryGetBlockTint",
            "(Lcom/seibel/distanthorizons/core/pos/blockPos/DhBlockPosMutable;Lnet/minecraft/world/level/ColorResolver;)I");

        // Check first real instructions: ALOAD 0 ; GETFIELD fullDataSource ; (IFNONNULL if already patched, else INVOKEVIRTUAL getPos)
        AbstractInsnNode first = firstReal(mn);
        AbstractInsnNode second = (first != null) ? nextReal(first) : null;
        AbstractInsnNode third = (second != null) ? nextReal(second) : null;

        boolean startsWithFullData = first instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 0
            && second instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD
            && "fullDataSource".equals(fi.name);
        if (!startsWithFullData) {
            System.err.println("PRECOND_FAIL [AbstractDhTintGetter]: tryGetBlockTint does not begin with this.fullDataSource");
            System.exit(RC_PRECOND_FAIL);
        }
        if (third instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNONNULL) {
            System.out.println("OK_CLASS " + rel);
            return 0;
        }
        if (!(third instanceof MethodInsnNode mi && "getPos".equals(mi.name))) {
            System.err.println("PRECOND_FAIL [AbstractDhTintGetter]: unexpected 3rd insn in tryGetBlockTint");
            System.exit(RC_PRECOND_FAIL);
        }
        if (checkOnly) {
            System.out.println("PENDING_CLASS " + rel);
            return 1;
        }

        // Insert before `first`:
        // if (this.fullDataSource == null) return this.tryGetClientBiomeColor(resolver, this.biomeWrapper);
        // L_NONNULL: [F_SAME]
        InsnList guard = new InsnList();
        LabelNode lNonNull = new LabelNode();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "fullDataSource",
            "Lcom/seibel/distanthorizons/core/dataObjects/fullData/sources/FullDataSourceV2;"));
        guard.add(new JumpInsnNode(Opcodes.IFNONNULL, lNonNull));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 2));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "biomeWrapper",
            "Lcom/seibel/distanthorizons/common/wrappers/block/BiomeWrapper;"));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "tryGetClientBiomeColor",
            "(Lnet/minecraft/world/level/ColorResolver;Lcom/seibel/distanthorizons/common/wrappers/block/BiomeWrapper;)I", false));
        guard.add(new InsnNode(Opcodes.IRETURN));
        guard.add(lNonNull);
        guard.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        mn.instructions.insertBefore(first, guard);

        writeClass(inDir, outDir, rel, cn, ClassWriter.COMPUTE_MAXS);
        System.out.println("PATCHED_CLASS " + rel);
        return 1;
    }

    // 7. LibraryFerret: StructureSetPatchService downgrade TODO warn -> debug
    static int patchLibraryFerretTodoWarn(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        String rel = "io/github/jtorleonstudios/libraryferret/services/StructureSetPatchService.class";
        ClassNode cn = readClass(inDir, rel, 0);
        int orig = 0, fixed = 0;
        List<MethodInsnNode> targets = new ArrayList<>();
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof LdcInsnNode ldc && ldc.cst instanceof String s
                    && s.contains("The TODO config not applied")) {
                    AbstractInsnNode next = nextReal(ldc);
                    if (next instanceof MethodInsnNode mi && "org/slf4j/Logger".equals(mi.owner)
                        && "(Ljava/lang/String;)V".equals(mi.desc)) {
                        if ("warn".equals(mi.name)) {
                            orig++;
                            targets.add(mi);
                        } else if ("debug".equals(mi.name)) {
                            fixed++;
                        }
                    }
                }
            }
        }
        if (orig == 0 && fixed > 0) {
            System.out.println("OK_CLASS " + rel);
            return 0;
        }
        if (orig == 0) {
            System.err.println("PRECOND_FAIL [LibraryFerret]: could not locate TODO config Logger.warn");
            System.exit(RC_PRECOND_FAIL);
        }
        if (checkOnly) {
            System.out.println("PENDING_CLASS " + rel);
            return 1;
        }
        for (MethodInsnNode mi : targets) {
            mi.name = "debug";
        }
        writeClass(inDir, outDir, rel, cn, 0);
        System.out.println("PATCHED_CLASS " + rel);
        return 1;
    }

    private static AbstractInsnNode firstReal(MethodNode mn) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() >= 0) return n;
        }
        return null;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        for (AbstractInsnNode c = n.getNext(); c != null; c = c.getNext()) {
            if (c.getOpcode() >= 0) return c;
        }
        return null;
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        for (AbstractInsnNode c = n.getPrevious(); c != null; c = c.getPrevious()) {
            if (c.getOpcode() >= 0) return c;
        }
        return null;
    }
}
'''


def find_java_tool(tool: str) -> str:
    ext = ".exe" if os.name == "nt" else ""
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        candidate = pathlib.Path(java_home) / "bin" / f"{tool}{ext}"
        if candidate.is_file():
            return str(candidate)
    found = shutil.which(tool)
    if found:
        return found
    raise FileNotFoundError(f"Could not locate {tool} (set JAVA_HOME or PATH)")


def find_asm_jars(asm_dir: str | None) -> list[str]:
    required = ("asm-", "asm-tree-")
    search_roots: list[pathlib.Path] = []
    if asm_dir:
        search_roots.append(pathlib.Path(asm_dir))
    gradle_cache = pathlib.Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm"
    if gradle_cache.is_dir():
        search_roots.append(gradle_cache)

    found: dict[str, pathlib.Path] = {}
    for root in search_roots:
        if not root.exists():
            continue
        for p in sorted(root.rglob("*.jar")):
            name = p.name
            if name.endswith(("-sources.jar", "-javadoc.jar")):
                continue
            if name.startswith("asm-9.") and "asm-" not in found:
                found["asm-"] = p
            elif name.startswith("asm-tree-9.") and "asm-tree-" not in found:
                found["asm-tree-"] = p
        if len(found) == len(required):
            break

    missing = [r for r in required if r not in found]
    if missing:
        raise FileNotFoundError(f"Missing OW2 ASM 9.x JARs ({missing}); pass --asm-dir")
    return [str(found[r]) for r in required]


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def rewrite_jar_deterministic(
    src_jar: pathlib.Path,
    dst_jar: pathlib.Path,
    replacements: dict[str, bytes],
) -> None:
    tmp_out = dst_jar.with_suffix(dst_jar.suffix + ".tmp")
    with zipfile.ZipFile(src_jar, "r") as zin:
        entries: dict[str, tuple[int, bytes]] = {}
        for info in zin.infolist():
            if info.is_dir():
                continue
            name = info.filename
            if name in replacements:
                entries[name] = (info.compress_type, replacements[name])
            else:
                entries[name] = (info.compress_type, zin.read(name))
        for name, data in replacements.items():
            if name not in entries:
                entries[name] = (zipfile.ZIP_DEFLATED, data)

    with zipfile.ZipFile(tmp_out, "w") as zout:
        for name in sorted(entries.keys()):
            ctype, data = entries[name]
            zi = zipfile.ZipInfo(name, date_time=ZIP_DT)
            zi.compress_type = ctype
            zi.external_attr = 0o644 << 16
            zout.writestr(zi, data)

    os.replace(tmp_out, dst_jar)


def compile_java_patcher(work_dir: pathlib.Path, asm_jars: list[str]) -> tuple[pathlib.Path, str]:
    javac = find_java_tool("javac")
    src_file = work_dir / "V18JeiServerPatcher.java"
    src_file.write_text(JAVA_PATCHER_SRC.lstrip("\n"), encoding="utf-8", newline="\n")
    cp = os.pathsep.join(asm_jars)
    res = subprocess.run(
        [javac, "-cp", cp, "-d", str(work_dir), str(src_file)],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        sys.stderr.write(res.stdout + res.stderr)
        raise RuntimeError(f"javac failed with rc={res.returncode}")
    run_cp = os.pathsep.join([str(work_dir)] + asm_jars)
    return work_dir, run_cp


def run_asm_target(
    jar_path: pathlib.Path,
    target: str,
    class_entries: tuple[str, ...],
    work_dir: pathlib.Path,
    run_cp: str,
    check_only: bool,
) -> tuple[int, dict[str, bytes]]:
    tdir = work_dir / f"asm_{target}"
    in_dir = tdir / "in"
    out_dir = tdir / "out"
    if tdir.exists():
        shutil.rmtree(tdir)
    in_dir.mkdir(parents=True)
    out_dir.mkdir(parents=True)

    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for rel in class_entries:
            if rel not in names:
                print(f"PRECOND_FAIL [{jar_path.name}]: missing {rel}", file=sys.stderr)
                return 2, {}
            dest = in_dir / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(zf.read(rel))

    java = find_java_tool("java")
    mode = "check" if check_only else "apply"
    res = subprocess.run(
        [java, "-cp", run_cp, "V18JeiServerPatcher", mode, target, str(in_dir), str(out_dir)],
        capture_output=True,
        text=True,
    )
    if res.stdout:
        sys.stdout.write(res.stdout)
    if res.stderr:
        sys.stderr.write(res.stderr)
    if res.returncode not in (0, 1):
        return 2, {}
    if check_only:
        return res.returncode, {}

    replacements: dict[str, bytes] = {}
    for rel in class_entries:
        p = out_dir / rel
        if p.is_file():
            replacements[rel] = p.read_bytes()
    return 0, replacements


def process_worldgen_idas_maps(jar_path: pathlib.Path, check_only: bool) -> tuple[int, dict[str, bytes]]:
    with zipfile.ZipFile(jar_path, "r") as zf:
        if IDAS_MAPS not in zf.namelist():
            print(f"PRECOND_FAIL [{jar_path.name}]: missing {IDAS_MAPS}", file=sys.stderr)
            return 2, {}
        raw = zf.read(IDAS_MAPS).decode("utf-8")

    try:
        data = json.loads(raw)
    except Exception as exc:
        print(f"PRECOND_FAIL [{jar_path.name}]: invalid JSON in {IDAS_MAPS}: {exc}", file=sys.stderr)
        return 2, {}

    changed = 0
    valid_count = 0

    def walk(obj: object) -> None:
        nonlocal changed, valid_count
        if isinstance(obj, dict):
            if "mapIcon" in obj and isinstance(obj["mapIcon"], str):
                val = obj["mapIcon"]
                if val in BANNER_ICON_FIXES:
                    obj["mapIcon"] = BANNER_ICON_FIXES[val]
                    changed += 1
                elif val in VALID_BANNER_ICONS:
                    valid_count += 1
            for v in obj.values():
                walk(v)
        elif isinstance(obj, list):
            for item in obj:
                walk(item)

    walk(data)
    if changed == 0 and valid_count > 0:
        print(f"OK_DATA {jar_path.name} :: {IDAS_MAPS} (valid_banners={valid_count})")
        return 0, {}
    if changed == 0:
        print(f"PRECOND_FAIL [{jar_path.name}]: found 0 banner mapIcon entries in {IDAS_MAPS}", file=sys.stderr)
        return 2, {}
    if check_only:
        print(f"PENDING_DATA {jar_path.name} :: {IDAS_MAPS} (to_fix={changed})")
        return 1, {}

    new_bytes = (json.dumps(data, indent=2) + "\n").encode("utf-8")
    print(f"PATCHED_DATA {jar_path.name} :: {IDAS_MAPS} (fixed={changed})")
    return 0, {IDAS_MAPS: new_bytes}


def migrate_crimson_mcfunction(text: str) -> tuple[str, int]:
    total = 0
    text, n = RE_CC_CUSTOM_JSON_COLOR.subn(r'CustomName:{text:"\1",color:"\2"}', text)
    total += n
    text, n = RE_CC_CUSTOM_JSON_PLAIN.subn(r'CustomName:"\1"', text)
    total += n
    text, n = RE_CC_CUSTOM_ESCAPED.subn(r'CustomName:"\1"', text)
    total += n
    text, n = RE_CC_ITEM_OR_CUSTOM_NAME.subn(r'\1={text:"\2",italic:false}', text)
    total += n
    text, n = RE_CC_LORE_JSON.subn(r'lore=[{text:"\1",italic:false,color:"\2"}]', text)
    total += n
    return text, total


def process_crimson_curse(jar_path: pathlib.Path, check_only: bool) -> tuple[int, dict[str, bytes]]:
    replacements: dict[str, bytes] = {}
    total_changes = 0
    total_mcfunctions = 0
    seen_modern = 0

    with zipfile.ZipFile(jar_path, "r") as zf:
        for name in sorted(zf.namelist()):
            if not name.endswith(".mcfunction"):
                continue
            if not (name.startswith("data/crimson_curse/function/") or name.startswith("data/cc_loot/function/")):
                continue
            total_mcfunctions += 1
            raw = zf.read(name).decode("utf-8")
            migrated, count = migrate_crimson_mcfunction(raw)
            if count > 0:
                leftover = RE_CC_LEGACY_ANY.findall(migrated)
                if leftover:
                    print(
                        f"PRECOND_FAIL [{jar_path.name}]: unmigrated legacy pattern in {name}: {leftover[:2]}",
                        file=sys.stderr,
                    )
                    return 2, {}
                total_changes += count
                replacements[name] = migrated.encode("utf-8")
            else:
                leftover = RE_CC_LEGACY_ANY.findall(raw)
                if leftover:
                    print(
                        f"PRECOND_FAIL [{jar_path.name}]: unmatched legacy pattern in {name}: {leftover[:2]}",
                        file=sys.stderr,
                    )
                    return 2, {}
                if 'CustomName:{text:"' in raw or 'CustomName:"' in raw or 'item_name={text:"' in raw:
                    seen_modern += 1

    if total_mcfunctions == 0:
        print(f"PRECOND_FAIL [{jar_path.name}]: no crimson_curse/cc_loot mcfunction files found", file=sys.stderr)
        return 2, {}
    if total_changes == 0 and seen_modern > 0:
        print(f"OK_DATA {jar_path.name} (modern_mcfunctions={seen_modern})")
        return 0, {}
    if total_changes == 0:
        print(f"PRECOND_FAIL [{jar_path.name}]: no CustomName/item_name entries found", file=sys.stderr)
        return 2, {}
    if check_only:
        print(f"PENDING_DATA {jar_path.name} (files={len(replacements)}, replacements={total_changes})")
        return 1, {}

    print(f"PATCHED_DATA {jar_path.name} (files={len(replacements)}, replacements={total_changes})")
    return 0, replacements


def main() -> int:
    ap = argparse.ArgumentParser(description="v1.0.18 JEI + Server Runtime Patcher (MC 26.4)")
    ap.add_argument("--mekanism", type=pathlib.Path)
    ap.add_argument("--hexerei", type=pathlib.Path)
    ap.add_argument("--worldgen", type=pathlib.Path)
    ap.add_argument("--crimson-curse", type=pathlib.Path)
    ap.add_argument("--titanium", type=pathlib.Path)
    ap.add_argument("--supplementaries", type=pathlib.Path)
    ap.add_argument("--create", type=pathlib.Path)
    ap.add_argument("--distant-horizons", type=pathlib.Path)
    ap.add_argument("--libraryferret", type=pathlib.Path)
    ap.add_argument("--asm-dir", type=str, default=None)
    ap.add_argument("--check", action="store_true", help="Check only: 0=patched, 1=needs patch, 2=precondition fail")
    args = ap.parse_args()

    asm_targets = [
        ("mekanism", args.mekanism, (MEKANISM_SLIDER_CLASS,)),
        ("hexerei", args.hexerei, HEXEREI_CLASSES),
        ("titanium", args.titanium, (TITANIUM_CLASS,)),
        ("supplementaries", args.supplementaries, (SUPPLEMENTARIES_CLASS,)),
        ("create", args.create, (CREATE_DND_CLASS,)),
        ("dh", args.distant_horizons, (DH_TINT_CLASS,)),
        ("libraryferret", args.libraryferret, (LF_PATCH_CLASS,)),
    ]
    active_asm = [(t, p, c) for (t, p, c) in asm_targets if p is not None]
    any_selected = bool(active_asm) or args.worldgen is not None or args.crimson_curse is not None
    if not any_selected:
        print("ERROR: specify at least one target JAR flag", file=sys.stderr)
        return 2

    overall_pending = False

    with tempfile.TemporaryDirectory(prefix="v18_jei_srv_") as tmp:
        work_dir = pathlib.Path(tmp)
        run_cp = ""
        if active_asm:
            asm_jars = find_asm_jars(args.asm_dir)
            _, run_cp = compile_java_patcher(work_dir, asm_jars)

        for target, jar_path, classes in active_asm:
            if not jar_path.is_file():
                print(f"PRECOND_FAIL: JAR not found: {jar_path}", file=sys.stderr)
                return 2
            rc, repl = run_asm_target(jar_path, target, classes, work_dir, run_cp, args.check)
            if rc == 2:
                return 2
            if rc == 1:
                overall_pending = True
            elif not args.check and repl:
                rewrite_jar_deterministic(jar_path, jar_path, repl)
                print(f"SHA256 {jar_path.name} = {sha256_file(jar_path)}")

        if args.worldgen is not None:
            if not args.worldgen.is_file():
                print(f"PRECOND_FAIL: JAR not found: {args.worldgen}", file=sys.stderr)
                return 2
            rc, repl = process_worldgen_idas_maps(args.worldgen, args.check)
            if rc == 2:
                return 2
            if rc == 1:
                overall_pending = True
            elif not args.check and repl:
                rewrite_jar_deterministic(args.worldgen, args.worldgen, repl)
                print(f"SHA256 {args.worldgen.name} = {sha256_file(args.worldgen)}")

        if args.crimson_curse is not None:
            if not args.crimson_curse.is_file():
                print(f"PRECOND_FAIL: JAR not found: {args.crimson_curse}", file=sys.stderr)
                return 2
            rc, repl = process_crimson_curse(args.crimson_curse, args.check)
            if rc == 2:
                return 2
            if rc == 1:
                overall_pending = True
            elif not args.check and repl:
                rewrite_jar_deterministic(args.crimson_curse, args.crimson_curse, repl)
                print(f"SHA256 {args.crimson_curse.name} = {sha256_file(args.crimson_curse)}")

    if args.check:
        return 1 if overall_pending else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
