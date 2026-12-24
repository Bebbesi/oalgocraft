#!/usr/bin/env python3
"""Swarm Run 8 (MC 26.4 / NeoForge 26.4.0.32-beta) N13a JEI plugin patcher (part 2).

Deterministic, idempotent --apply / --check patcher covering ONLY these 3 jars:

1. pneumaticcraft-repressurized-8.2.25+mc26.4.jar:
   - me/desht/pneumaticcraft/common/heat/BlockHeatProperties
     :: registerDefaultFluidValues()V (line 89):
     NeoForge 26.4 BaseFlowingFluid.createLegacyBlock:74 checks `this.block != null`
     but invokes `this.block.get().defaultBlockState()` without null-checking the
     returned LiquidBlock (fluids registered with a `() -> null` supplier or unbound
     DeferredBlock throw NullPointerException, crashing both JEI startup and runtime
     BlockHeatProperties population).
     Fix: add `private static synthetic Block oalgo$safeFluidBlock(Fluid)` wrapping
     `fluid.defaultFluidState().createLegacyBlock().getBlock()` with null checks and
     `catch (NullPointerException) { return null; }`, and call it in
     `registerDefaultFluidValues()`. Returning `null` falls through cleanly to the
     existing `instanceof LiquidBlock` check (`false` for `null`), skipping the fluid
     just like `Blocks.AIR`.

2. productivebees-26.4-13.13.0.jar:
   - cy/jdkdigital/productivebees/client/helper/RecipeHelper
     :: getRecipes(Map<String, BeeIngredient>)List<RecipeHolder<IncubationRecipe>> (line 154):
     For bees without a registered spawn egg, `BeeCreator.getSpawnEgg(id)` returns
     `ItemStack.EMPTY` (`new ItemStack(Items.AIR)`). MC 26.4's `IncubationRecipe.<init>`
     (line 32) calls `ItemStackTemplate.fromNonEmptyStack(result)` and throws
     `IllegalStateException: Stack must be non-empty`.
     Fix: immediately after storing `spawnEgg` (local 6), skip the iteration (`continue`)
     when `spawnEgg == null || spawnEgg.isEmpty()`.

3. irons_spellbooks-26.4-3.16.4.jar:
   - io/redspace/ironsspellbooks/jei/ScrollForgeRecipeMaker:
     Addon mods register placeholder/library schools without focus item tag JSONs
     (e.g. `aces_spell_utils` `ritual`/`hydro`/`technomancy` and `cataclysm_spellbooks`
     `technomancy`). `lambda$getRecipes$0` (line 41) calls
     `BuiltInRegistries.ITEM.get(school.getFocus()).orElseThrow()`, throwing
     `NoSuchElementException`. (Passing `HolderSet.empty()` to `Ingredient.of(...)`
     would also throw `UnsupportedOperationException: Ingredients can't be empty`.)
     Fix: add `private static synthetic Ingredient oalgo$resolveFocus(TagKey)` returning
     `null` when the tag is null, absent, unbound, or empty (`size() == 0`), return
     `null` from `lambda$getRecipes$0` when `focusInput == null`, and filter out `null`
     entries via `private static synthetic List oalgo$filterNonNull(List)` (returning
     an unmodifiable `List.copyOf`) right before `getRecipes` returns.

Usage:
  python port/tools/patch_swarm_run8_jei2_26_4.py --check [mods_dir] [--asm-dir <dir>]
  python port/tools/patch_swarm_run8_jei2_26_4.py --apply [mods_dir] [--asm-dir <dir>]
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import write_zip_entry

CLIENT_DIR = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local")) / "OalgoCraft" / "_client"
DEFAULT_MODS_DIR = Path(os.environ.get("OALGO_MODS_DIR", str(CLIENT_DIR / "game" / "mods")))
DEFAULT_ASM_DIR = Path(os.environ.get("OALGO_ASM_DIR", str(CLIENT_DIR / "libraries" / "org" / "ow2" / "asm")))
DEFAULT_JAVA = Path(os.environ.get("OALGO_JAVA_EXE", str(CLIENT_DIR / "runtime" / "java-25" / "bin" / "java.exe")))
DEFAULT_JAVAC = Path(
    os.environ.get(
        "OALGO_JAVAC_EXE",
        r"C:\Program Files\Eclipse Adoptium\jdk-21.0.12.8-hotspot\bin\javac.exe",
    )
)

PNC_JAR = "pneumaticcraft-repressurized-8.2.25+mc26.4.jar"
PB_JAR = "productivebees-26.4-13.13.0.jar"
ISS_JAR = "irons_spellbooks-26.4-3.16.4.jar"

OWNED_JARS = frozenset({PNC_JAR, PB_JAR, ISS_JAR})

ASM_SPECS: tuple[tuple[str, str, str], ...] = (
    ("pnc_heat", PNC_JAR, "me/desht/pneumaticcraft/common/heat/BlockHeatProperties.class"),
    ("pb_recipe", PB_JAR, "cy/jdkdigital/productivebees/client/helper/RecipeHelper.class"),
    ("iss_scroll", ISS_JAR, "io/redspace/ironsspellbooks/jei/ScrollForgeRecipeMaker.class"),
)

DETERMINISTIC_ZIP_TIME = (2026, 1, 1, 0, 0, 0)
SIG_ENTRY_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)

JAVA_ASM_SRC = r"""
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;

import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TryCatchBlockNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.util.CheckClassAdapter;

public final class SwarmRun8Jei2AsmPatcher {
    private static final String PNC_OWNER = "me/desht/pneumaticcraft/common/heat/BlockHeatProperties";
    private static final String PNC_HELPER = "oalgo$safeFluidBlock";
    private static final String FLUID = "net/minecraft/world/level/material/Fluid";
    private static final String FLUID_STATE = "net/minecraft/world/level/material/FluidState";
    private static final String BLOCK_STATE = "net/minecraft/world/level/block/state/BlockState";
    private static final String BLOCK = "net/minecraft/world/level/block/Block";
    private static final String NPE = "java/lang/NullPointerException";
    private static final String PNC_HELPER_DESC = "(L" + FLUID + ";)L" + BLOCK + ";";

    private static final String BEE_CREATOR = "cy/jdkdigital/productivebees/util/BeeCreator";
    private static final String IDENTIFIER = "net/minecraft/resources/Identifier";
    private static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";

    private static final String ISS_OWNER = "io/redspace/ironsspellbooks/jei/ScrollForgeRecipeMaker";
    private static final String ISS_RESOLVE = "oalgo$resolveFocus";
    private static final String ISS_FILTER = "oalgo$filterNonNull";
    private static final String BUILTIN_REGISTRIES = "net/minecraft/core/registries/BuiltInRegistries";
    private static final String DEFAULTED_REGISTRY = "net/minecraft/core/DefaultedRegistry";
    private static final String TAG_KEY = "net/minecraft/tags/TagKey";
    private static final String OPTIONAL = "java/util/Optional";
    private static final String HOLDER_SET = "net/minecraft/core/HolderSet";
    private static final String HOLDER_SET_NAMED = "net/minecraft/core/HolderSet$Named";
    private static final String INGREDIENT = "net/minecraft/world/item/crafting/Ingredient";
    private static final String SCHOOL_TYPE = "io/redspace/ironsspellbooks/api/spells/SchoolType";
    private static final String SCROLL_FORGE_RECIPE = "io/redspace/ironsspellbooks/jei/ScrollForgeRecipe";
    private static final String ISS_RESOLVE_DESC = "(L" + TAG_KEY + ";)L" + INGREDIENT + ";";
    private static final String ISS_FILTER_DESC = "(Ljava/util/List;)Ljava/util/List;";

    public static void main(String[] args) throws IOException {
        if (args.length < 3 || (args.length - 1) % 2 != 0) {
            System.err.println("Usage: SwarmRun8Jei2AsmPatcher (--check|--apply) (<kind> <classFile>)...");
            System.exit(2);
        }
        boolean apply;
        if ("--apply".equals(args[0])) {
            apply = true;
        } else if ("--check".equals(args[0])) {
            apply = false;
        } else {
            System.err.println("Invalid mode: " + args[0]);
            System.exit(2);
            return;
        }

        int pending = 0;
        for (int i = 1; i < args.length; i += 2) {
            String kind = args[i];
            Path clsPath = Path.of(args[i + 1]);
            byte[] orig = Files.readAllBytes(clsPath);
            ClassReader cr = new ClassReader(orig);
            ClassNode cn = new ClassNode(Opcodes.ASM9);
            cr.accept(cn, 0);

            String summary;
            switch (kind) {
                case "pnc_heat":
                    summary = patchPncBlockHeatProperties(cn);
                    break;
                case "pb_recipe":
                    summary = patchPbRecipeHelper(cn);
                    break;
                case "iss_scroll":
                    summary = patchIssScrollForgeRecipeMaker(cn);
                    break;
                default:
                    throw new IllegalArgumentException("Unknown kind: " + kind);
            }

            if (summary == null) {
                checkStructure(orig, kind + " (existing)");
                System.out.println("ASM_OK " + kind + ": already patched");
                continue;
            }

            ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
            cn.accept(cw);
            byte[] updated = cw.toByteArray();
            checkStructure(updated, kind + " (patched)");

            if (apply) {
                Files.write(clsPath, updated);
                System.out.println("ASM_PATCHED " + kind + ": " + summary);
            } else {
                pending++;
                System.out.println("ASM_NEEDED " + kind + ": " + summary);
            }
        }
        System.exit(pending > 0 ? 10 : 0);
    }

    private static void checkStructure(byte[] bytecode, String label) {
        try {
            ClassReader cr = new ClassReader(bytecode);
            cr.accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
        } catch (RuntimeException ex) {
            throw new IllegalStateException("CheckClassAdapter failed for " + label + ": " + ex.getMessage(), ex);
        }
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) {
                return mn;
            }
        }
        return null;
    }

    private static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        MethodNode mn = findMethod(cn, name, desc);
        if (mn == null) {
            throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
        }
        return mn;
    }

    private static boolean isReal(AbstractInsnNode n) {
        return n != null && n.getOpcode() >= 0;
    }

    private static List<AbstractInsnNode> realInsns(MethodNode mn) {
        List<AbstractInsnNode> out = new ArrayList<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isReal(n)) {
                out.add(n);
            }
        }
        return out;
    }

    private static boolean isMethodInsn(AbstractInsnNode n, int opcode, String owner, String name, String desc) {
        if (!(n instanceof MethodInsnNode)) {
            return false;
        }
        MethodInsnNode m = (MethodInsnNode) n;
        return m.getOpcode() == opcode && owner.equals(m.owner) && name.equals(m.name) && desc.equals(m.desc);
    }

    private static boolean hasCall(MethodNode mn, int opcode, String owner, String name, String desc) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isMethodInsn(n, opcode, owner, name, desc)) {
                return true;
            }
        }
        return false;
    }

    // -------------------------------------------------------------------------
    // 1. PneumaticCraft: BlockHeatProperties.registerDefaultFluidValues()
    // -------------------------------------------------------------------------
    private static String patchPncBlockHeatProperties(ClassNode cn) {
        MethodNode reg = requireMethod(cn, "registerDefaultFluidValues", "()V");
        boolean hasHelper = findMethod(cn, PNC_HELPER, PNC_HELPER_DESC) != null;
        boolean callsHelper = hasCall(reg, Opcodes.INVOKESTATIC, PNC_OWNER, PNC_HELPER, PNC_HELPER_DESC);
        boolean callsLegacy = hasCall(
            reg, Opcodes.INVOKEVIRTUAL, FLUID_STATE, "createLegacyBlock", "()L" + BLOCK_STATE + ";"
        );

        if (hasHelper && callsHelper && !callsLegacy) {
            return null;
        }
        if (hasHelper || callsHelper) {
            throw new IllegalStateException("Partially patched BlockHeatProperties state");
        }

        List<AbstractInsnNode> real = realInsns(reg);
        int matchIdx = -1;
        for (int i = 0; i + 2 < real.size(); i++) {
            if (isMethodInsn(real.get(i), Opcodes.INVOKEVIRTUAL, FLUID, "defaultFluidState", "()L" + FLUID_STATE + ";")
                && isMethodInsn(real.get(i + 1), Opcodes.INVOKEVIRTUAL, FLUID_STATE, "createLegacyBlock", "()L" + BLOCK_STATE + ";")
                && isMethodInsn(real.get(i + 2), Opcodes.INVOKEVIRTUAL, BLOCK_STATE, "getBlock", "()L" + BLOCK + ";")) {
                if (matchIdx != -1) {
                    throw new IllegalStateException("Multiple defaultFluidState().createLegacyBlock().getBlock() chains");
                }
                matchIdx = i;
            }
        }
        if (matchIdx == -1) {
            throw new IllegalStateException("Could not locate fluid.defaultFluidState().createLegacyBlock().getBlock() in registerDefaultFluidValues");
        }

        AbstractInsnNode i0 = real.get(matchIdx);
        AbstractInsnNode i1 = real.get(matchIdx + 1);
        AbstractInsnNode i2 = real.get(matchIdx + 2);
        reg.instructions.set(i0, new MethodInsnNode(Opcodes.INVOKESTATIC, PNC_OWNER, PNC_HELPER, PNC_HELPER_DESC, false));
        reg.instructions.remove(i1);
        reg.instructions.remove(i2);

        MethodNode helper = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            PNC_HELPER,
            PNC_HELPER_DESC,
            null,
            null
        );
        LabelNode lNonNull = new LabelNode();
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lFsOk = new LabelNode();
        LabelNode lBsOk = new LabelNode();
        LabelNode lCatch = new LabelNode();

        helper.tryCatchBlocks = new ArrayList<>();
        helper.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, NPE));

        InsnList il = helper.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lNonNull));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lNonNull);
        il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[] {FLUID}, 0, new Object[0]));

        il.add(lTryStart);
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FLUID, "defaultFluidState", "()L" + FLUID_STATE + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lFsOk));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lFsOk);
        il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[] {FLUID, FLUID_STATE}, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, FLUID_STATE, "createLegacyBlock", "()L" + BLOCK_STATE + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lBsOk));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lBsOk);
        il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[] {FLUID, FLUID_STATE, BLOCK_STATE}, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_STATE, "getBlock", "()L" + BLOCK + ";", false));
        il.add(lTryEnd);
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lCatch);
        il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[] {FLUID}, 1, new Object[] {NPE}));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new InsnNode(Opcodes.ARETURN));

        helper.maxStack = 2;
        helper.maxLocals = 3;
        cn.methods.add(helper);

        return "wrapped defaultFluidState().createLegacyBlock().getBlock() with oalgo$safeFluidBlock NPE/null guard in registerDefaultFluidValues";
    }

    // -------------------------------------------------------------------------
    // 2. Productive Bees: RecipeHelper.getRecipes(Map)List
    // -------------------------------------------------------------------------
    private static String patchPbRecipeHelper(ClassNode cn) {
        MethodNode mn = requireMethod(cn, "getRecipes", "(Ljava/util/Map;)Ljava/util/List;");
        List<AbstractInsnNode> real = realInsns(mn);

        int getEggIdx = -1;
        for (int i = 0; i + 1 < real.size(); i++) {
            if (isMethodInsn(real.get(i), Opcodes.INVOKESTATIC, BEE_CREATOR, "getSpawnEgg", "(L" + IDENTIFIER + ";)L" + ITEM_STACK + ";")
                && real.get(i + 1).getOpcode() == Opcodes.ASTORE) {
                if (getEggIdx != -1) {
                    throw new IllegalStateException("Multiple BeeCreator.getSpawnEgg stores in RecipeHelper.getRecipes");
                }
                getEggIdx = i;
            }
        }
        if (getEggIdx == -1) {
            throw new IllegalStateException("Could not locate BeeCreator.getSpawnEgg + ASTORE in RecipeHelper.getRecipes");
        }

        VarInsnNode storeEgg = (VarInsnNode) real.get(getEggIdx + 1);
        int eggVar = storeEgg.var;

        // Locate the back-edge GOTO after getSpawnEgg whose target precedes getSpawnEgg
        // and directly precedes `ALOAD iter; INVOKEINTERFACE Iterator.hasNext()Z`.
        LabelNode loopLabel = null;
        for (int i = getEggIdx + 2; i < real.size(); i++) {
            AbstractInsnNode n = real.get(i);
            if (n.getOpcode() == Opcodes.GOTO) {
                LabelNode target = ((JumpInsnNode) n).label;
                if (mn.instructions.indexOf(target) < mn.instructions.indexOf(real.get(getEggIdx))) {
                    AbstractInsnNode r0 = nextReal(target);
                    AbstractInsnNode r1 = nextReal(r0);
                    if (r0 != null && r0.getOpcode() == Opcodes.ALOAD
                        && isMethodInsn(r1, Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z")) {
                        if (loopLabel != null && loopLabel != target) {
                            throw new IllegalStateException("Ambiguous loop header in RecipeHelper.getRecipes");
                        }
                        loopLabel = target;
                    }
                }
            }
        }
        if (loopLabel == null) {
            throw new IllegalStateException("Could not locate beeList loop header in RecipeHelper.getRecipes");
        }

        // Check idempotency
        if (getEggIdx + 6 < real.size()) {
            AbstractInsnNode a0 = real.get(getEggIdx + 2);
            AbstractInsnNode a1 = real.get(getEggIdx + 3);
            AbstractInsnNode a2 = real.get(getEggIdx + 4);
            AbstractInsnNode a3 = real.get(getEggIdx + 5);
            AbstractInsnNode a4 = real.get(getEggIdx + 6);
            if (a0.getOpcode() == Opcodes.ALOAD && ((VarInsnNode) a0).var == eggVar
                && a1.getOpcode() == Opcodes.IFNULL && ((JumpInsnNode) a1).label == loopLabel
                && a2.getOpcode() == Opcodes.ALOAD && ((VarInsnNode) a2).var == eggVar
                && isMethodInsn(a3, Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z")
                && a4.getOpcode() == Opcodes.IFNE && ((JumpInsnNode) a4).label == loopLabel) {
                return null;
            }
        }

        if (getEggIdx + 2 >= real.size() || real.get(getEggIdx + 2).getOpcode() != Opcodes.ICONST_0) {
            throw new IllegalStateException("Unexpected instruction after spawnEgg ASTORE " + eggVar + " in RecipeHelper.getRecipes");
        }

        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, eggVar));
        guard.add(new JumpInsnNode(Opcodes.IFNULL, loopLabel));
        guard.add(new VarInsnNode(Opcodes.ALOAD, eggVar));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK, "isEmpty", "()Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFNE, loopLabel));
        mn.instructions.insert(storeEgg, guard);

        return "skipped empty/null spawnEgg (local " + eggVar + ") before IncubationRecipe.<init> in RecipeHelper.getRecipes";
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        if (n == null) {
            return null;
        }
        AbstractInsnNode cur = n.getNext();
        while (cur != null && !isReal(cur)) {
            cur = cur.getNext();
        }
        return cur;
    }

    // -------------------------------------------------------------------------
    // 3. Iron's Spellbooks: ScrollForgeRecipeMaker
    // -------------------------------------------------------------------------
    private static String patchIssScrollForgeRecipeMaker(ClassNode cn) {
        MethodNode getRecipes = requireMethod(
            cn,
            "getRecipes",
            "(Lmezz/jei/api/recipe/vanilla/IVanillaRecipeFactory;Lio/redspace/ironsspellbooks/jei/JeiPlugin$ItemFinder;)Ljava/util/List;"
        );
        MethodNode lambda0 = requireMethod(
            cn,
            "lambda$getRecipes$0",
            "(Ljava/util/Set;L" + SCHOOL_TYPE + ";)L" + SCROLL_FORGE_RECIPE + ";"
        );

        boolean hasResolve = findMethod(cn, ISS_RESOLVE, ISS_RESOLVE_DESC) != null;
        boolean hasFilter = findMethod(cn, ISS_FILTER, ISS_FILTER_DESC) != null;
        boolean callsResolve = hasCall(lambda0, Opcodes.INVOKESTATIC, ISS_OWNER, ISS_RESOLVE, ISS_RESOLVE_DESC);
        boolean callsFilter = hasCall(getRecipes, Opcodes.INVOKESTATIC, ISS_OWNER, ISS_FILTER, ISS_FILTER_DESC);
        boolean hasOrElseThrow = hasCall(lambda0, Opcodes.INVOKEVIRTUAL, OPTIONAL, "orElseThrow", "()Ljava/lang/Object;");

        if (hasResolve && hasFilter && callsResolve && callsFilter && !hasOrElseThrow) {
            return null;
        }
        if (hasResolve || hasFilter || callsResolve || callsFilter) {
            throw new IllegalStateException("Partially patched ScrollForgeRecipeMaker state");
        }

        // 3a. Patch lambda$getRecipes$0
        List<AbstractInsnNode> lReal = realInsns(lambda0);
        int matchIdx = -1;
        for (int i = 0; i + 7 < lReal.size(); i++) {
            AbstractInsnNode i0 = lReal.get(i);
            AbstractInsnNode i1 = lReal.get(i + 1);
            AbstractInsnNode i2 = lReal.get(i + 2);
            AbstractInsnNode i3 = lReal.get(i + 3);
            AbstractInsnNode i4 = lReal.get(i + 4);
            AbstractInsnNode i5 = lReal.get(i + 5);
            AbstractInsnNode i6 = lReal.get(i + 6);
            AbstractInsnNode i7 = lReal.get(i + 7);
            if (i0 instanceof FieldInsnNode
                && i0.getOpcode() == Opcodes.GETSTATIC
                && BUILTIN_REGISTRIES.equals(((FieldInsnNode) i0).owner)
                && "ITEM".equals(((FieldInsnNode) i0).name)
                && ("L" + DEFAULTED_REGISTRY + ";").equals(((FieldInsnNode) i0).desc)
                && i1.getOpcode() == Opcodes.ALOAD && ((VarInsnNode) i1).var == 1
                && isMethodInsn(i2, Opcodes.INVOKEVIRTUAL, SCHOOL_TYPE, "getFocus", "()L" + TAG_KEY + ";")
                && isMethodInsn(i3, Opcodes.INVOKEINTERFACE, DEFAULTED_REGISTRY, "get", "(L" + TAG_KEY + ";)L" + OPTIONAL + ";")
                && isMethodInsn(i4, Opcodes.INVOKEVIRTUAL, OPTIONAL, "orElseThrow", "()Ljava/lang/Object;")
                && i5.getOpcode() == Opcodes.CHECKCAST && HOLDER_SET.equals(((TypeInsnNode) i5).desc)
                && isMethodInsn(i6, Opcodes.INVOKESTATIC, INGREDIENT, "of", "(L" + HOLDER_SET + ";)L" + INGREDIENT + ";")
                && i7.getOpcode() == Opcodes.ASTORE && ((VarInsnNode) i7).var == 3) {
                if (matchIdx != -1) {
                    throw new IllegalStateException("Multiple focus tag lookups in lambda$getRecipes$0");
                }
                matchIdx = i;
            }
        }
        if (matchIdx == -1) {
            throw new IllegalStateException("Could not locate BuiltInRegistries.ITEM.get(school.getFocus()).orElseThrow() in lambda$getRecipes$0");
        }

        AbstractInsnNode i0 = lReal.get(matchIdx);
        AbstractInsnNode i3 = lReal.get(matchIdx + 3);
        AbstractInsnNode i4 = lReal.get(matchIdx + 4);
        AbstractInsnNode i5 = lReal.get(matchIdx + 5);
        AbstractInsnNode i6 = lReal.get(matchIdx + 6);
        AbstractInsnNode i7 = lReal.get(matchIdx + 7);

        lambda0.instructions.remove(i0);
        lambda0.instructions.set(i3, new MethodInsnNode(Opcodes.INVOKESTATIC, ISS_OWNER, ISS_RESOLVE, ISS_RESOLVE_DESC, false));
        lambda0.instructions.remove(i4);
        lambda0.instructions.remove(i5);
        lambda0.instructions.remove(i6);

        LabelNode lFocusOk = new LabelNode();
        InsnList nullGuard = new InsnList();
        nullGuard.add(new VarInsnNode(Opcodes.ALOAD, 3));
        nullGuard.add(new JumpInsnNode(Opcodes.IFNONNULL, lFocusOk));
        nullGuard.add(new InsnNode(Opcodes.ACONST_NULL));
        nullGuard.add(new InsnNode(Opcodes.ARETURN));
        nullGuard.add(lFocusOk);
        nullGuard.add(new FrameNode(
            Opcodes.F_FULL,
            4,
            new Object[] {"java/util/Set", SCHOOL_TYPE, INGREDIENT, INGREDIENT},
            0,
            new Object[0]
        ));
        lambda0.instructions.insert(i7, nullGuard);

        // 3b. Patch getRecipes to filter out null entries right before ARETURN
        List<AbstractInsnNode> gReal = realInsns(getRecipes);
        int toListIdx = -1;
        for (int i = 0; i + 1 < gReal.size(); i++) {
            if (isMethodInsn(gReal.get(i), Opcodes.INVOKEINTERFACE, "java/util/stream/Stream", "toList", "()Ljava/util/List;")
                && gReal.get(i + 1).getOpcode() == Opcodes.ARETURN) {
                if (toListIdx != -1) {
                    throw new IllegalStateException("Multiple Stream.toList()+ARETURN in ScrollForgeRecipeMaker.getRecipes");
                }
                toListIdx = i;
            }
        }
        if (toListIdx == -1) {
            throw new IllegalStateException("Could not locate Stream.toList()+ARETURN in ScrollForgeRecipeMaker.getRecipes");
        }
        getRecipes.instructions.insert(
            gReal.get(toListIdx),
            new MethodInsnNode(Opcodes.INVOKESTATIC, ISS_OWNER, ISS_FILTER, ISS_FILTER_DESC, false)
        );

        // 3c. Add oalgo$resolveFocus(TagKey)Ingredient
        MethodNode resolve = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            ISS_RESOLVE,
            ISS_RESOLVE_DESC,
            null,
            null
        );
        LabelNode lTagOk = new LabelNode();
        LabelNode lPresent = new LabelNode();
        LabelNode lEmpty = new LabelNode();
        InsnList ril = resolve.instructions;
        ril.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ril.add(new JumpInsnNode(Opcodes.IFNONNULL, lTagOk));
        ril.add(new InsnNode(Opcodes.ACONST_NULL));
        ril.add(new InsnNode(Opcodes.ARETURN));

        ril.add(lTagOk);
        ril.add(new FrameNode(Opcodes.F_FULL, 1, new Object[] {TAG_KEY}, 0, new Object[0]));
        ril.add(new FieldInsnNode(Opcodes.GETSTATIC, BUILTIN_REGISTRIES, "ITEM", "L" + DEFAULTED_REGISTRY + ";"));
        ril.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ril.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, DEFAULTED_REGISTRY, "get", "(L" + TAG_KEY + ";)L" + OPTIONAL + ";", true));
        ril.add(new VarInsnNode(Opcodes.ASTORE, 1));
        ril.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ril.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OPTIONAL, "isEmpty", "()Z", false));
        ril.add(new JumpInsnNode(Opcodes.IFEQ, lPresent));
        ril.add(new InsnNode(Opcodes.ACONST_NULL));
        ril.add(new InsnNode(Opcodes.ARETURN));

        ril.add(lPresent);
        ril.add(new FrameNode(Opcodes.F_FULL, 2, new Object[] {TAG_KEY, OPTIONAL}, 0, new Object[0]));
        ril.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ril.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OPTIONAL, "get", "()Ljava/lang/Object;", false));
        ril.add(new TypeInsnNode(Opcodes.CHECKCAST, HOLDER_SET_NAMED));
        ril.add(new VarInsnNode(Opcodes.ASTORE, 2));
        ril.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ril.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, HOLDER_SET_NAMED, "isBound", "()Z", false));
        ril.add(new JumpInsnNode(Opcodes.IFEQ, lEmpty));
        ril.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ril.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, HOLDER_SET, "size", "()I", true));
        ril.add(new JumpInsnNode(Opcodes.IFEQ, lEmpty));
        ril.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ril.add(new MethodInsnNode(Opcodes.INVOKESTATIC, INGREDIENT, "of", "(L" + HOLDER_SET + ";)L" + INGREDIENT + ";", false));
        ril.add(new InsnNode(Opcodes.ARETURN));

        ril.add(lEmpty);
        ril.add(new FrameNode(Opcodes.F_FULL, 3, new Object[] {TAG_KEY, OPTIONAL, HOLDER_SET_NAMED}, 0, new Object[0]));
        ril.add(new InsnNode(Opcodes.ACONST_NULL));
        ril.add(new InsnNode(Opcodes.ARETURN));
        resolve.maxStack = 2;
        resolve.maxLocals = 3;
        cn.methods.add(resolve);

        // 3d. Add oalgo$filterNonNull(List)List
        MethodNode filter = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
            ISS_FILTER,
            ISS_FILTER_DESC,
            null,
            null
        );
        LabelNode lLoop = new LabelNode();
        LabelNode lDone = new LabelNode();
        InsnList fil = filter.instructions;
        fil.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        fil.add(new InsnNode(Opcodes.DUP));
        fil.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
        fil.add(new VarInsnNode(Opcodes.ASTORE, 1));
        fil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        fil.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true));
        fil.add(new VarInsnNode(Opcodes.ASTORE, 2));

        fil.add(lLoop);
        fil.add(new FrameNode(
            Opcodes.F_FULL,
            3,
            new Object[] {"java/util/List", "java/util/ArrayList", "java/util/Iterator"},
            0,
            new Object[0]
        ));
        fil.add(new VarInsnNode(Opcodes.ALOAD, 2));
        fil.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        fil.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
        fil.add(new VarInsnNode(Opcodes.ALOAD, 2));
        fil.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        fil.add(new VarInsnNode(Opcodes.ASTORE, 3));
        fil.add(new VarInsnNode(Opcodes.ALOAD, 3));
        fil.add(new JumpInsnNode(Opcodes.IFNULL, lLoop));
        fil.add(new VarInsnNode(Opcodes.ALOAD, 1));
        fil.add(new VarInsnNode(Opcodes.ALOAD, 3));
        fil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        fil.add(new InsnNode(Opcodes.POP));
        fil.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        fil.add(lDone);
        fil.add(new FrameNode(
            Opcodes.F_FULL,
            3,
            new Object[] {"java/util/List", "java/util/ArrayList", "java/util/Iterator"},
            0,
            new Object[0]
        ));
        fil.add(new VarInsnNode(Opcodes.ALOAD, 1));
        fil.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/List", "copyOf", "(Ljava/util/Collection;)Ljava/util/List;", true));
        fil.add(new InsnNode(Opcodes.ARETURN));
        filter.maxStack = 2;
        filter.maxLocals = 4;
        cn.methods.add(filter);

        return "replaced focus tag orElseThrow() with oalgo$resolveFocus (null on missing/unbound/empty tag) and filtered nulls via oalgo$filterNonNull in getRecipes";
    }
}
"""


def rewrite_jar_atomic(jar_path: Path, replacements: dict[str, bytes]) -> None:
    if jar_path.name not in OWNED_JARS:
        raise RuntimeError(f"Refusing to modify unowned jar: {jar_path.name}")
    if not replacements:
        return
    tmp_path = jar_path.with_name(jar_path.name + ".swarm_run8_jei2.tmp")
    seen: set[str] = set()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for zi in zin.infolist():
                name = zi.filename
                if name in seen:
                    continue
                if SIG_ENTRY_RE.match(name):
                    continue
                seen.add(name)
                if name in replacements:
                    new_zi = zipfile.ZipInfo(name, date_time=DETERMINISTIC_ZIP_TIME)
                    new_zi.compress_type = zi.compress_type
                    new_zi.external_attr = zi.external_attr
                    new_zi.create_system = zi.create_system
                    write_zip_entry(zout, new_zi, replacements[name])
                else:
                    write_zip_entry(zout, zi, zin.read(zi))
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def find_asm_classpath(asm_dir: Path) -> str:
    jars = sorted(str(p) for p in asm_dir.rglob("*.jar"))
    names = {Path(j).name for j in jars}
    for pref in ("asm-", "asm-tree-", "asm-util-"):
        if not any(n.startswith(pref) for n in names):
            raise FileNotFoundError(f"Missing {pref}*.jar under {asm_dir}")
    return os.pathsep.join(jars)


def run_asm(
    *,
    mods_dir: Path,
    apply: bool,
    asm_dir: Path,
    java_exe: Path,
    javac_exe: Path,
) -> tuple[list[str], list[str]]:
    cp = find_asm_classpath(asm_dir)
    if not javac_exe.is_file():
        raise FileNotFoundError(f"javac not found: {javac_exe}")
    if not java_exe.is_file():
        raise FileNotFoundError(f"java not found: {java_exe}")

    with tempfile.TemporaryDirectory(prefix="swarm_run8_jei2_") as td:
        td_path = Path(td)
        src = td_path / "SwarmRun8Jei2AsmPatcher.java"
        src.write_text(JAVA_ASM_SRC, encoding="utf-8")
        comp = subprocess.run(
            [str(javac_exe), "--release", "21", "-cp", cp, "-d", str(td_path), str(src)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if comp.returncode != 0:
            raise RuntimeError(f"javac failed:\n{comp.stdout}\n{comp.stderr}")

        cmd = [str(java_exe), "-cp", f"{td_path}{os.pathsep}{cp}", "SwarmRun8Jei2AsmPatcher"]
        cmd.append("--apply" if apply else "--check")
        cls_files: dict[str, Path] = {}
        for kind, jar_name, entry in ASM_SPECS:
            jar_path = mods_dir / jar_name
            if not jar_path.is_file():
                raise FileNotFoundError(f"Missing target jar: {jar_path}")
            with zipfile.ZipFile(jar_path, "r") as zf:
                data = zf.read(entry)
            p = td_path / f"{kind}.class"
            p.write_bytes(data)
            cls_files[kind] = p
            cmd.extend([kind, str(p)])

        run = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if run.returncode not in (0, 10):
            raise RuntimeError(f"ASM patcher failed (rc={run.returncode}):\n{run.stdout}\n{run.stderr}")

        needed: list[str] = []
        patched: list[str] = []
        pending_writes: dict[str, dict[str, bytes]] = {}
        for line in run.stdout.splitlines():
            if line.startswith("ASM_NEEDED "):
                msg = line[len("ASM_NEEDED "):]
                kind = msg.split(":", 1)[0].strip()
                jar_name = next(j for k, j, _ in ASM_SPECS if k == kind)
                needed.append(f"{jar_name}: {msg}")
            elif line.startswith("ASM_PATCHED "):
                msg = line[len("ASM_PATCHED "):]
                kind = msg.split(":", 1)[0].strip()
                jar_name, entry = next((j, e) for k, j, e in ASM_SPECS if k == kind)
                pending_writes.setdefault(jar_name, {})[entry] = cls_files[kind].read_bytes()
                patched.append(f"{jar_name}: {msg}")

        for jar_name, repls in pending_writes.items():
            rewrite_jar_atomic(mods_dir / jar_name, repls)
        return needed, patched


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="OalgoCraft MC 26.4 Run 8 N13a JEI2 patcher.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", nargs="?", const="", metavar="MODS_DIR", help="Verify all 3 N13a JEI2 fixes are applied.")
    mode.add_argument("--apply", nargs="?", const="", metavar="MODS_DIR", help="Apply all 3 N13a JEI2 fixes idempotently.")
    parser.add_argument("--mods-dir", type=Path, default=None, help="Override mods directory.")
    parser.add_argument("--asm-dir", type=Path, default=DEFAULT_ASM_DIR, help="OW2 ASM 9.x library root.")
    parser.add_argument("--java", type=Path, default=DEFAULT_JAVA, help="Path to java executable.")
    parser.add_argument("--javac", type=Path, default=DEFAULT_JAVAC, help="Path to javac executable.")
    args = parser.parse_args(argv)

    is_apply = args.apply is not None
    mode_arg = args.apply if is_apply else args.check
    if args.mods_dir is not None:
        mods_dir = args.mods_dir
    elif mode_arg:
        mods_dir = Path(mode_arg)
    else:
        mods_dir = DEFAULT_MODS_DIR

    if not mods_dir.is_dir():
        print(f"ERROR: mods dir not found: {mods_dir}", file=sys.stderr)
        return 2

    needed, patched = run_asm(
        mods_dir=mods_dir,
        apply=is_apply,
        asm_dir=args.asm_dir,
        java_exe=args.java,
        javac_exe=args.javac,
    )

    if is_apply:
        if patched:
            for line in patched:
                print(f"[PATCHED] {line}")
            print(f"SUMMARY: applied {len(patched)} change(s) in {mods_dir}")
        else:
            print(f"SUMMARY: 0 changes (already up to date) in {mods_dir}")
        return 0
    if needed:
        for line in needed:
            print(f"[NEEDED] {line}")
        print(f"SUMMARY: {len(needed)} pending change(s) in {mods_dir}")
        return 1
    print(f"SUMMARY: OK (all {len(OWNED_JARS)} Run 8 JEI2 jars verified clean) in {mods_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
