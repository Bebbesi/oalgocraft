#!/usr/bin/env python3
"""Swarm Run 8 (MC 26.4) Create + CEI + Aquaculture JEI patcher & verifier.

Deterministic, idempotent --apply / --check script for MC 26.4 / NeoForge 26.4.0.32-beta.
Preserves ZipEntry STORED + CRC32 + size on nested .jar and originally-STORED entries,
and atomically replaces jars with cleanup of temporary files.

Root causes fixed:
  1. `N13b` (2,653 JEI errors: 2,455 `create_dragons_plus:coloring`, 135 `create:fan_haunting`,
     51 `create:fan_washing`, 7 `ending`, 4 `freezing`, 1 `sanding`) + `N13a` CEI `L29258`
     (`GrindingRecipe.fromPolishing:63` `NoSuchElementException: List.getFirst`):
     `ProcessingRecipe.placementInfo()` and `SequencedAssemblyRecipe.placementInfo()` return
     `PlacementInfo.NOT_PLACEABLE` (empty `ingredients()`), yet
     `CreateRecipeHelper.getIngredients(Recipe)` only called `recipe.placementInfo().ingredients()`
     (unlike `CreateRecipeAccess.getResultItem`, which dispatches by recipe subclass).
     Every `ProcessingRecipe` (including all 4 `create_dragons_plus` fan recipes, `SplashingRecipe`,
     `HauntingRecipe`, and `SandPaperPolishingRecipe`) returned an empty ingredient list to ~60
     callers across Create, CDP, and CEI.
  2. `N13a` Create `L14308` (`BlockCuttingCategory$CondensedBlockCuttingRecipe.<init>:66`
     `IllegalStateException: Item must be non-empty`):
     Constructed `super(..., new ItemStackTemplate(Items.AIR))` for a JEI display-only
     `StonecutterRecipe` wrapper whose real outputs live in `this.outputs` (`isSpecial() == true`,
     `SingleItemRecipe.result` is never displayed). In MC 26.4 `ItemStackTemplate` rejects `Items.AIR`.
  3. `N13b` Aquaculture `29` `minecraft:crafting` errors (`aquaculture:fish_fillet.*`):
     `FilletKnifeRecipeMaker.createFilletKnifeRecipes` passed an unbound
     `HolderSet.emptyNamed(BuiltInRegistries.ITEM, AquacultureAPI.Tags.KNIFE)` to
     `Ingredient.of(...)`, causing `SlotDisplay$TagSlotDisplay.resolve` -> `HolderSet$1.contents`
     to throw `UnsupportedOperationException: Tag ... can't be dereferenced during construction`.

Target jars (3 patched; `create-dragons-plus-1.11.9.jar` stays UNTOUCHED because all 4 of its
fan recipe types extend `ProcessingRecipe` and inherit `ProcessingViaFanCategory` / `MultiOutput`):
1. `create-26.4-6.0.11.jar` (4 classes; Slice C & Run 3 patches untouched):
   - `com/simibubi/create/foundation/data/datagen/CreateRecipeHelper`:
     `getIngredients(Recipe)` returns `List.of()` on `null`, `ProcessingRecipe.getIngredients()`,
     singleton `SequencedAssemblyRecipe.getIngredient()`, `recipe.placementInfo().ingredients()`,
     and falls back to singleton `SingleItemRecipe.input()` when placement ingredients are empty.
   - `com/simibubi/create/compat/jei/category/ProcessingViaFanCategory` & `$MultiOutput`:
     Adds a defensive HEAD guard returning early from `setRecipe` if
     `CreateRecipeHelper.getIngredients(recipe).isEmpty()`.
   - `com/simibubi/create/compat/jei/category/BlockCuttingCategory$CondensedBlockCuttingRecipe`:
     Swaps `Items.AIR` -> `Items.BARRIER` in the `super(...)` `ItemStackTemplate` placeholder.
2. `create-enchantment-industry-2.5.4b.jar` (1 class):
   - `plus/dragons/createenchantmentindustry/common/kinetics/grindstone/GrindingRecipe`:
     Adds a defensive `ingredients.isEmpty() || results.isEmpty() -> Optional.empty()` guard in
     `fromPolishing` (in addition to receiving real ingredients via `CreateRecipeHelper` above).
3. `Aquaculture-26.4-2.10.2.jar` (1 class):
   - `com/teammetallurgy/aquaculture/integration/jei/recipes/FilletKnifeRecipeMaker`:
     Adds `private static synthetic oalgo$resolveKnife(TagKey)` looking up the bound
     `HolderSet.Named` in `BuiltInRegistries.ITEM.get(tag)` (`isPresent() && isBound()`), falling
     back to `Ingredient.of(AquaItems.IRON_FILLET_KNIFE.get())` if unbound/absent.

Usage:
    python port/tools/patch_swarm_run8_create_26_4.py --apply <mods_dir> [--asm-dir <path>]
    python port/tools/patch_swarm_run8_create_26_4.py --check <mods_dir> [--asm-dir <path>]
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from jar_tools import find_asm_jars as _find_asm_jars

CREATE_JAR = "create-26.4-6.0.11.jar"
CEI_JAR = "create-enchantment-industry-2.5.4b.jar"
AQUA_JAR = "Aquaculture-26.4-2.10.2.jar"

DEFAULT_JAVA_CANDIDATES: tuple[str, ...] = (
    str(Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local")) / "OalgoCraft" / "_client" / "runtime" / "java-25" / "bin" / "java.exe"),
    r"C:\Program Files\Eclipse Adoptium\jdk-21.0.12.8-hotspot\bin\java.exe",
)
DEFAULT_JAVAC_CANDIDATES: tuple[str, ...] = (
    r"C:\Program Files\Eclipse Adoptium\jdk-21.0.12.8-hotspot\bin\javac.exe",
)
DEFAULT_ASM_ROOTS: tuple[str, ...] = (
    str(Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local")) / "OalgoCraft" / "_client" / "libraries" / "org" / "ow2" / "asm"),
)

JAVA_PATCHER_SOURCE = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.util.CheckClassAdapter;

import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;

public final class SwarmRun8CreatePatcher {
    private static final String CRH = "com/simibubi/create/foundation/data/datagen/CreateRecipeHelper";
    private static final String PR = "com/simibubi/create/content/processing/recipe/ProcessingRecipe";
    private static final String SPR = "com/simibubi/create/content/processing/recipe/StandardProcessingRecipe";
    private static final String SPR_B = SPR + "$Builder";
    private static final String PR_B = "com/simibubi/create/content/processing/recipe/ProcessingRecipeBuilder";
    private static final String PO = "com/simibubi/create/content/processing/recipe/ProcessingOutput";
    private static final String SAR = "com/simibubi/create/content/processing/sequenced/SequencedAssemblyRecipe";
    private static final String SPPR = "com/simibubi/create/content/equipment/sandPaper/SandPaperPolishingRecipe";
    private static final String ART = "com/simibubi/create/AllRecipeTypes";
    private static final String PVFC = "com/simibubi/create/compat/jei/category/ProcessingViaFanCategory";
    private static final String PVFC_MO = PVFC + "$MultiOutput";
    private static final String CBCR = "com/simibubi/create/compat/jei/category/BlockCuttingCategory$CondensedBlockCuttingRecipe";
    private static final String GR = "plus/dragons/createenchantmentindustry/common/kinetics/grindstone/GrindingRecipe";
    private static final String FKRM = "com/teammetallurgy/aquaculture/integration/jei/recipes/FilletKnifeRecipeMaker";
    private static final String AQUA_ITEMS = "com/teammetallurgy/aquaculture/init/AquaItems";

    private static final String RECIPE = "net/minecraft/world/item/crafting/Recipe";
    private static final String SIR = "net/minecraft/world/item/crafting/SingleItemRecipe";
    private static final String ING = "net/minecraft/world/item/crafting/Ingredient";
    private static final String PI = "net/minecraft/world/item/crafting/PlacementInfo";
    private static final String RH = "net/minecraft/world/item/crafting/RecipeHolder";
    private static final String ITEMS = "net/minecraft/world/item/Items";
    private static final String ITEM_LIKE = "net/minecraft/world/level/ItemLike";
    private static final String NNL = "net/minecraft/core/NonNullList";
    private static final String HS = "net/minecraft/core/HolderSet";
    private static final String HS_NAMED = "net/minecraft/core/HolderSet$Named";
    private static final String HO = "net/minecraft/core/HolderOwner";
    private static final String BIR = "net/minecraft/core/registries/BuiltInRegistries";
    private static final String DREG = "net/minecraft/core/DefaultedRegistry";
    private static final String REGS = "net/minecraft/core/registries/Registries";
    private static final String RK = "net/minecraft/resources/ResourceKey";
    private static final String IDENT = "net/minecraft/resources/Identifier";
    private static final String TAG_KEY = "net/minecraft/tags/TagKey";
    private static final String DEF_ITEM = "net/neoforged/neoforge/registries/DeferredItem";
    private static final String LIST = "java/util/List";
    private static final String OPT = "java/util/Optional";
    private static final String PRED = "java/util/function/Predicate";
    private static final String IRLB = "mezz/jei/api/gui/builder/IRecipeLayoutBuilder";
    private static final String IFG = "mezz/jei/api/recipe/IFocusGroup";

    private static final String GET_ING_DESC = "(L" + RECIPE + ";)L" + LIST + ";";
    private static final String PVFC_SET_DESC = "(L" + IRLB + ";L" + RECIPE + ";L" + IFG + ";)V";
    private static final String PVFC_MO_SET_DESC = "(L" + IRLB + ";L" + SPR + ";L" + IFG + ";)V";
    private static final String CBCR_INIT_DESC = "(L" + ING + ";)V";
    private static final String GR_FP_DESC = "(L" + RH + ";)L" + OPT + ";";
    private static final String FKRM_CREATE_DESC = "()L" + LIST + ";";
    private static final String FKRM_HELPER = "oalgo$resolveKnife";
    private static final String FKRM_HELPER_DESC = "(L" + TAG_KEY + ";)L" + ING + ";";

    public static void main(String[] args) throws Exception {
        if (args.length != 4) {
            System.err.println("Usage: SwarmRun8CreatePatcher <apply|check> <createJar> <ceiJar> <aquaJar>");
            System.exit(2);
        }
        boolean apply = "apply".equals(args[0]);
        if (!apply && !"check".equals(args[0])) {
            System.err.println("Unknown mode: " + args[0]);
            System.exit(2);
        }
        Path createJar = Paths.get(args[1]);
        Path ceiJar = Paths.get(args[2]);
        Path aquaJar = Paths.get(args[3]);
        for (Path p : List.of(createJar, ceiJar, aquaJar)) {
            if (!Files.isRegularFile(p)) {
                System.err.println("Missing jar: " + p);
                System.exit(2);
            }
        }

        int pending = 0;
        pending += processJar(createJar, apply, List.of(
                new Target(CRH + ".class", SwarmRun8CreatePatcher::isCrhPatched, SwarmRun8CreatePatcher::patchCrh),
                new Target(PVFC + ".class", cn -> isFanSetRecipePatched(cn, PVFC_SET_DESC), cn -> patchFanSetRecipe(cn, PVFC_SET_DESC)),
                new Target(PVFC_MO + ".class", cn -> isFanSetRecipePatched(cn, PVFC_MO_SET_DESC), cn -> patchFanSetRecipe(cn, PVFC_MO_SET_DESC)),
                new Target(CBCR + ".class", SwarmRun8CreatePatcher::isCbcrPatched, SwarmRun8CreatePatcher::patchCbcr)
        ));
        pending += processJar(ceiJar, apply, List.of(
                new Target(GR + ".class", SwarmRun8CreatePatcher::isGrPatched, SwarmRun8CreatePatcher::patchGr)
        ));
        pending += processJar(aquaJar, apply, List.of(
                new Target(FKRM + ".class", SwarmRun8CreatePatcher::isFkrmPatched, SwarmRun8CreatePatcher::patchFkrm)
        ));

        if (!apply && pending > 0) {
            System.exit(1);
        }
    }

    @FunctionalInterface
    private interface Checker { boolean test(ClassNode cn); }
    @FunctionalInterface
    private interface Patcher { void accept(ClassNode cn); }
    private record Target(String entry, Checker checker, Patcher patcher) {}

    private static int processJar(Path jar, boolean apply, List<Target> targets) throws Exception {
        Map<String, byte[]> updates = new LinkedHashMap<>();
        int pending = 0;
        try (ZipFile zf = new ZipFile(jar.toFile())) {
            for (Target t : targets) {
                ZipEntry ze = zf.getEntry(t.entry());
                if (ze == null) {
                    throw new IllegalStateException("Missing entry " + t.entry() + " in " + jar.getFileName());
                }
                byte[] orig;
                try (InputStream is = zf.getInputStream(ze)) {
                    orig = is.readAllBytes();
                }
                ClassNode cn = new ClassNode();
                new ClassReader(orig).accept(cn, 0);
                if (t.checker().test(cn)) {
                    System.out.println("[ASM OK] " + jar.getFileName() + " :: " + t.entry());
                    continue;
                }
                if (!apply) {
                    System.out.println("[ASM PENDING] " + jar.getFileName() + " :: " + t.entry());
                    pending++;
                    continue;
                }
                t.patcher().accept(cn);
                if (!t.checker().test(cn)) {
                    throw new IllegalStateException("Post-patch check failed for " + t.entry());
                }
                ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                cn.accept(cw);
                byte[] out = cw.toByteArray();
                new ClassReader(out).accept(new CheckClassAdapter(new ClassVisitor(Opcodes.ASM9) {}, false), 0);
                updates.put(t.entry(), out);
                System.out.println("[ASM PATCHED] " + jar.getFileName() + " :: " + t.entry());
                pending++;
            }
        }
        if (apply && !updates.isEmpty()) {
            rewriteJar(jar, updates);
        }
        return pending;
    }

    // ---- 1. CreateRecipeHelper.getIngredients ----

    private static boolean isCrhPatched(ClassNode cn) {
        MethodNode mn = findMethod(cn, "getIngredients", GET_ING_DESC);
        if (mn == null) return false;
        return hasTypeInsn(mn, Opcodes.INSTANCEOF, PR)
                && hasTypeInsn(mn, Opcodes.INSTANCEOF, SAR)
                && hasTypeInsn(mn, Opcodes.INSTANCEOF, SIR)
                && hasMethodCall(mn, Opcodes.INVOKEVIRTUAL, PR, "getIngredients", "()L" + NNL + ";");
    }

    private static void patchCrh(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "getIngredients", GET_ING_DESC);
        LabelNode chkSeq = new LabelNode();
        LabelNode chkPlacement = new LabelNode();
        LabelNode retList = new LabelNode();
        LabelNode retEmpty = new LabelNode();

        InsnList il = new InsnList();
        // if (recipe == null) return List.of();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNULL, retEmpty));
        // if (recipe instanceof ProcessingRecipe) return ((ProcessingRecipe) recipe).getIngredients();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, PR));
        il.add(new JumpInsnNode(Opcodes.IFEQ, chkSeq));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, PR));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PR, "getIngredients", "()L" + NNL + ";", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        // if (recipe instanceof SequencedAssemblyRecipe) { ... }
        il.add(chkSeq);
        il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{RECIPE}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, SAR));
        il.add(new JumpInsnNode(Opcodes.IFEQ, chkPlacement));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, SAR));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SAR, "getIngredient", "()L" + ING + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, retEmpty));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, LIST, "of", "(Ljava/lang/Object;)L" + LIST + ";", true));
        il.add(new InsnNode(Opcodes.ARETURN));
        // List<Ingredient> list = recipe.placementInfo().ingredients();
        il.add(chkPlacement);
        il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{RECIPE}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, RECIPE, "placementInfo", "()L" + PI + ";", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PI, "ingredients", "()L" + LIST + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, retList));
        // if (recipe instanceof SingleItemRecipe) { ... }
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, SIR));
        il.add(new JumpInsnNode(Opcodes.IFEQ, retList));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, SIR));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SIR, "input", "()L" + ING + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, retList));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, LIST, "of", "(Ljava/lang/Object;)L" + LIST + ";", true));
        il.add(new InsnNode(Opcodes.ARETURN));
        // return list;
        il.add(retList);
        il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{RECIPE, LIST}, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new InsnNode(Opcodes.ARETURN));
        // return List.of();
        il.add(retEmpty);
        il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{RECIPE}, 0, new Object[]{}));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, LIST, "of", "()L" + LIST + ";", true));
        il.add(new InsnNode(Opcodes.ARETURN));

        mn.instructions = il;
        mn.tryCatchBlocks = new ArrayList<>();
        mn.localVariables = null;
        mn.maxStack = 2;
        mn.maxLocals = 3;
    }

    // ---- 2 & 3. ProcessingViaFanCategory (& $MultiOutput).setRecipe ----

    private static boolean isFanSetRecipePatched(ClassNode cn, String desc) {
        MethodNode mn = findMethod(cn, "setRecipe", desc);
        if (mn == null) return false;
        AbstractInsnNode n = firstReal(mn.instructions.getFirst());
        if (!(n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 2)) return false;
        n = nextReal(n);
        if (!(n instanceof MethodInsnNode m1 && m1.getOpcode() == Opcodes.INVOKESTATIC
                && CRH.equals(m1.owner) && "getIngredients".equals(m1.name) && GET_ING_DESC.equals(m1.desc))) return false;
        n = nextReal(n);
        return n instanceof MethodInsnNode m2 && m2.getOpcode() == Opcodes.INVOKEINTERFACE
                && LIST.equals(m2.owner) && "isEmpty".equals(m2.name) && "()Z".equals(m2.desc);
    }

    private static void patchFanSetRecipe(ClassNode cn, String desc) {
        MethodNode mn = requireMethod(cn, "setRecipe", desc);
        AbstractInsnNode first = mn.instructions.getFirst();
        if (first == null) {
            throw new IllegalStateException("Empty setRecipe in " + cn.name);
        }
        LabelNode cont = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 2));
        guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CRH, "getIngredients", GET_ING_DESC, false));
        guard.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "isEmpty", "()Z", true));
        guard.add(new JumpInsnNode(Opcodes.IFEQ, cont));
        guard.add(new InsnNode(Opcodes.RETURN));
        guard.add(cont);
        guard.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        mn.instructions.insertBefore(first, guard);
    }

    // ---- 4. BlockCuttingCategory$CondensedBlockCuttingRecipe.<init> ----

    private static boolean isCbcrPatched(ClassNode cn) {
        MethodNode mn = findMethod(cn, "<init>", CBCR_INIT_DESC);
        if (mn == null) return false;
        return hasFieldGet(mn, ITEMS, "BARRIER") && !hasFieldGet(mn, ITEMS, "AIR");
    }

    private static void patchCbcr(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "<init>", CBCR_INIT_DESC);
        List<FieldInsnNode> hits = new ArrayList<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi
                    && fi.getOpcode() == Opcodes.GETSTATIC
                    && ITEMS.equals(fi.owner)
                    && "AIR".equals(fi.name)) {
                hits.add(fi);
            }
        }
        if (hits.size() != 1) {
            throw new IllegalStateException("Expected 1 Items.AIR in " + CBCR + ".<init>, found " + hits.size());
        }
        hits.get(0).name = "BARRIER";
    }

    // ---- 5. CEI GrindingRecipe.fromPolishing ----

    private static boolean isGrPatched(ClassNode cn) {
        MethodNode mn = findMethod(cn, "fromPolishing", GR_FP_DESC);
        if (mn == null) return false;
        int isEmptyCount = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEINTERFACE
                    && LIST.equals(mi.owner)
                    && "isEmpty".equals(mi.name)
                    && "()Z".equals(mi.desc)) {
                isEmptyCount++;
            }
        }
        return isEmptyCount >= 2;
    }

    private static void patchGr(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "fromPolishing", GR_FP_DESC);
        LabelNode emptyLbl = new LabelNode();
        InsnList il = new InsnList();
        // if (!AllRecipeTypes.CAN_BE_AUTOMATED.test(holder)) return Optional.empty();
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, ART, "CAN_BE_AUTOMATED", "L" + PRED + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, PRED, "test", "(Ljava/lang/Object;)Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, emptyLbl));
        // Identifier id = holder.id().identifier().withSuffix("_using_grindstone");
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RH, "id", "()L" + RK + ";", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RK, "identifier", "()L" + IDENT + ";", false));
        il.add(new LdcInsnNode("_using_grindstone"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IDENT, "withSuffix", "(Ljava/lang/String;)L" + IDENT + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        // SandPaperPolishingRecipe recipe = (SandPaperPolishingRecipe) holder.value();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RH, "value", "()L" + RECIPE + ";", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, SPPR));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        // List<Ingredient> ings = CreateRecipeHelper.getIngredients(recipe);
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, CRH, "getIngredients", GET_ING_DESC, false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, emptyLbl));
        // List<ProcessingOutput> results = recipe.getRollableResults();
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SPPR, "getRollableResults", "()L" + LIST + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, emptyLbl));
        // GrindingRecipe gr = (GrindingRecipe) ((Builder)((Builder)builder(id).require((Ingredient)ings.getFirst())).output((ProcessingOutput)results.getFirst())).build();
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, GR, "builder", "(L" + IDENT + ";)L" + SPR_B + ";", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "getFirst", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, ING));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SPR_B, "require", "(L" + ING + ";)L" + PR_B + ";", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, SPR_B));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, LIST, "getFirst", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, PO));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SPR_B, "output", "(L" + PO + ";)L" + PR_B + ";", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, SPR_B));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SPR_B, "build", "()L" + PR + ";", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, GR));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        // return Optional.of(new RecipeHolder<>(ResourceKey.create(Registries.RECIPE, id), gr));
        il.add(new TypeInsnNode(Opcodes.NEW, RH));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, REGS, "RECIPE", "L" + RK + ";"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, RK, "create", "(L" + RK + ";L" + IDENT + ";)L" + RK + ";", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, RH, "<init>", "(L" + RK + ";L" + RECIPE + ";)V", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OPT, "of", "(Ljava/lang/Object;)L" + OPT + ";", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        // emptyLbl: return Optional.empty();
        il.add(emptyLbl);
        il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{RH}, 0, new Object[]{}));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OPT, "empty", "()L" + OPT + ";", false));
        il.add(new InsnNode(Opcodes.ARETURN));

        mn.instructions = il;
        mn.tryCatchBlocks = new ArrayList<>();
        mn.localVariables = null;
        mn.maxStack = 5;
        mn.maxLocals = 6;
    }

    // ---- 6. Aquaculture FilletKnifeRecipeMaker ----

    private static boolean isFkrmPatched(ClassNode cn) {
        MethodNode helper = findMethod(cn, FKRM_HELPER, FKRM_HELPER_DESC);
        MethodNode create = findMethod(cn, "createFilletKnifeRecipes", FKRM_CREATE_DESC);
        if (helper == null || create == null) return false;
        return hasMethodCall(create, Opcodes.INVOKESTATIC, FKRM, FKRM_HELPER, FKRM_HELPER_DESC)
                && !hasMethodCall(create, Opcodes.INVOKESTATIC, HS, "emptyNamed", "(L" + HO + ";L" + TAG_KEY + ";)L" + HS_NAMED + ";");
    }

    private static void patchFkrm(ClassNode cn) {
        cn.methods.removeIf(mn -> FKRM_HELPER.equals(mn.name) && FKRM_HELPER_DESC.equals(mn.desc));
        MethodNode helper = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                FKRM_HELPER, FKRM_HELPER_DESC, null, null);
        LabelNode fallback = new LabelNode();
        InsnList hl = helper.instructions;
        hl.add(new FieldInsnNode(Opcodes.GETSTATIC, BIR, "ITEM", "L" + DREG + ";"));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hl.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, DREG, "get", "(L" + TAG_KEY + ";)L" + OPT + ";", true));
        hl.add(new VarInsnNode(Opcodes.ASTORE, 1));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OPT, "isPresent", "()Z", false));
        hl.add(new JumpInsnNode(Opcodes.IFEQ, fallback));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OPT, "get", "()Ljava/lang/Object;", false));
        hl.add(new TypeInsnNode(Opcodes.CHECKCAST, HS_NAMED));
        hl.add(new VarInsnNode(Opcodes.ASTORE, 2));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, HS_NAMED, "isBound", "()Z", false));
        hl.add(new JumpInsnNode(Opcodes.IFEQ, fallback));
        hl.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ING, "of", "(L" + HS + ";)L" + ING + ";", false));
        hl.add(new InsnNode(Opcodes.ARETURN));
        hl.add(fallback);
        hl.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{TAG_KEY}, 0, new Object[]{}));
        hl.add(new FieldInsnNode(Opcodes.GETSTATIC, AQUA_ITEMS, "IRON_FILLET_KNIFE", "L" + DEF_ITEM + ";"));
        hl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, DEF_ITEM, "get", "()Ljava/lang/Object;", false));
        hl.add(new TypeInsnNode(Opcodes.CHECKCAST, ITEM_LIKE));
        hl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ING, "of", "(L" + ITEM_LIKE + ";)L" + ING + ";", false));
        hl.add(new InsnNode(Opcodes.ARETURN));
        helper.maxStack = 2;
        helper.maxLocals = 3;
        cn.methods.add(helper);

        MethodNode create = requireMethod(cn, "createFilletKnifeRecipes", FKRM_CREATE_DESC);
        List<MethodInsnNode> calls = new ArrayList<>();
        for (AbstractInsnNode n = create.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && HS.equals(mi.owner)
                    && "emptyNamed".equals(mi.name)
                    && ("(L" + HO + ";L" + TAG_KEY + ";)L" + HS_NAMED + ";").equals(mi.desc)) {
                calls.add(mi);
            }
        }
        if (calls.size() != 1) {
            throw new IllegalStateException("Expected 1 HolderSet.emptyNamed in " + FKRM + ", found " + calls.size());
        }
        MethodInsnNode emptyNamed = calls.get(0);
        AbstractInsnNode loadTag = prevReal(emptyNamed);
        AbstractInsnNode getReg = prevReal(loadTag);
        AbstractInsnNode ingOf = nextReal(emptyNamed);
        if (!(loadTag instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD)) {
            throw new IllegalStateException("Expected ALOAD tag before emptyNamed in " + FKRM);
        }
        if (!(getReg instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC
                && BIR.equals(fi.owner) && "ITEM".equals(fi.name))) {
            throw new IllegalStateException("Expected GETSTATIC BuiltInRegistries.ITEM in " + FKRM);
        }
        if (!(ingOf instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                && ING.equals(mi.owner) && "of".equals(mi.name) && ("(L" + HS + ";)L" + ING + ";").equals(mi.desc))) {
            throw new IllegalStateException("Expected Ingredient.of(HolderSet) after emptyNamed in " + FKRM);
        }
        create.instructions.remove(getReg);
        create.instructions.remove(emptyNamed);
        create.instructions.set(ingOf, new MethodInsnNode(Opcodes.INVOKESTATIC, FKRM, FKRM_HELPER, FKRM_HELPER_DESC, false));
    }

    // ---- Helpers ----

    private static AbstractInsnNode firstReal(AbstractInsnNode n) {
        AbstractInsnNode c = n;
        while (c instanceof LineNumberNode || c instanceof LabelNode) c = c.getNext();
        return c;
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        return n == null ? null : firstReal(n.getNext());
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        AbstractInsnNode c = n == null ? null : n.getPrevious();
        while (c instanceof LineNumberNode || c instanceof LabelNode) c = c.getPrevious();
        return c;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) return mn;
        }
        return null;
    }

    private static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        MethodNode mn = findMethod(cn, name, desc);
        if (mn == null) throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
        return mn;
    }

    private static boolean hasMethodCall(MethodNode mn, int opcode, String owner, String name, String desc) {
        for (AbstractInsnNode n : mn.instructions) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == opcode
                    && owner.equals(mi.owner) && name.equals(mi.name) && desc.equals(mi.desc)) return true;
        }
        return false;
    }

    private static boolean hasFieldGet(MethodNode mn, String owner, String name) {
        for (AbstractInsnNode n : mn.instructions) {
            if (n instanceof FieldInsnNode fi
                    && (fi.getOpcode() == Opcodes.GETSTATIC || fi.getOpcode() == Opcodes.GETFIELD)
                    && owner.equals(fi.owner) && name.equals(fi.name)) return true;
        }
        return false;
    }

    private static boolean hasTypeInsn(MethodNode mn, int opcode, String desc) {
        for (AbstractInsnNode n : mn.instructions) {
            if (n instanceof TypeInsnNode ti && ti.getOpcode() == opcode && desc.equals(ti.desc)) return true;
        }
        return false;
    }

    private static void rewriteJar(Path jarPath, Map<String, byte[]> updates) throws Exception {
        Path tmpPath = jarPath.resolveSibling(jarPath.getFileName().toString() + ".swarmrun8.tmp");
        try {
            try (ZipFile inZip = new ZipFile(jarPath.toFile());
                 ZipOutputStream outZip = new ZipOutputStream(new BufferedOutputStream(Files.newOutputStream(tmpPath)))) {
                Enumeration<? extends ZipEntry> entries = inZip.entries();
                while (entries.hasMoreElements()) {
                    ZipEntry ze = entries.nextElement();
                    String name = ze.getName();
                    ZipEntry outEntry = new ZipEntry(name);
                    if (ze.getTime() > 0) outEntry.setTime(ze.getTime());
                    byte[] replaced = updates.get(name);
                    if (replaced != null) {
                        outEntry.setMethod(ZipEntry.DEFLATED);
                        outZip.putNextEntry(outEntry);
                        outZip.write(replaced);
                        outZip.closeEntry();
                    } else {
                        byte[] raw;
                        try (InputStream is = inZip.getInputStream(ze)) {
                            raw = is.readAllBytes();
                        }
                        boolean keepStored = ze.isDirectory()
                                || ze.getMethod() == ZipEntry.STORED
                                || name.toLowerCase(Locale.ROOT).endsWith(".jar");
                        if (keepStored) {
                            CRC32 crc = new CRC32();
                            crc.update(raw);
                            outEntry.setMethod(ZipEntry.STORED);
                            outEntry.setSize(raw.length);
                            outEntry.setCompressedSize(raw.length);
                            outEntry.setCrc(crc.getValue());
                        } else {
                            outEntry.setMethod(ZipEntry.DEFLATED);
                        }
                        outZip.putNextEntry(outEntry);
                        outZip.write(raw);
                        outZip.closeEntry();
                    }
                }
            }
            Files.move(tmpPath, jarPath, StandardCopyOption.REPLACE_EXISTING);
        } catch (Throwable t) {
            Files.deleteIfExists(tmpPath);
            throw t;
        }
    }
}
"""


def _find_exe(candidates: tuple[str, ...], fallback: str) -> str:
    for c in candidates:
        if os.path.isfile(c):
            return c
    return fallback


def run_asm(mods_dir: Path, apply: bool, asm_dir: str | None) -> int:
    jars = [mods_dir / CREATE_JAR, mods_dir / CEI_JAR, mods_dir / AQUA_JAR]
    for jar in jars:
        if not jar.is_file():
            print(f"ERROR: missing jar: {jar}", file=sys.stderr)
            return 2
    asm_jars = _find_asm_jars(asm_dir)
    cp = os.pathsep.join(str(p) for p in asm_jars)
    javac = _find_exe(DEFAULT_JAVAC_CANDIDATES, "javac")
    java = _find_exe(DEFAULT_JAVA_CANDIDATES, "java")
    with tempfile.TemporaryDirectory(prefix="swarm_run8_create_asm_") as td:
        td_path = Path(td)
        src = td_path / "SwarmRun8CreatePatcher.java"
        src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8", newline="\n")
        c_res = subprocess.run(
            [javac, "--release", "21", "-cp", cp, "-d", str(td_path), str(src)],
            capture_output=True,
            text=True,
        )
        if c_res.returncode != 0:
            print(f"ERROR: javac failed:\n{c_res.stdout}{c_res.stderr}", file=sys.stderr)
            return 2
        mode = "apply" if apply else "check"
        r_res = subprocess.run(
            [java, "-cp", f"{td_path}{os.pathsep}{cp}", "SwarmRun8CreatePatcher", mode, *[str(j) for j in jars]],
            capture_output=True,
            text=True,
        )
        if r_res.stdout.strip():
            print(r_res.stdout.strip())
        if r_res.stderr.strip():
            print(r_res.stderr.strip(), file=sys.stderr)
        return r_res.returncode


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Apply or check Swarm Run 8 fixes (Create, CEI, Aquaculture JEI)."
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", metavar="MODS_DIR", help="Apply Run 8 Create/CEI/Aquaculture fixes in MODS_DIR.")
    mode.add_argument("--check", metavar="MODS_DIR", help="Check Run 8 Create/CEI/Aquaculture fixes in MODS_DIR.")
    parser.add_argument("--asm-dir", default=None, help="Optional path to OW2 ASM jars directory.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    apply = args.apply is not None
    mods_dir = Path(args.apply if apply else args.check)
    if not mods_dir.is_dir():
        print(f"ERROR: mods directory not found: {mods_dir}", file=sys.stderr)
        return 2

    rc = run_asm(mods_dir, apply=apply, asm_dir=args.asm_dir)
    if rc == 0:
        print(f"Run8-Create {'apply' if apply else 'check'}: OK (6 classes across 3 jars)")
    elif rc == 1 and not apply:
        print("Run8-Create check: pending class(es) found")
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
