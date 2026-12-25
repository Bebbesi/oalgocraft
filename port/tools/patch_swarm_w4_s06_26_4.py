#!/usr/bin/env python3
"""Wave 4 Slice 06 deterministic, idempotent OW2 ASM 9.x patcher (MC 26.4).

Real, proven runtime bugs fixed across Slice 6 JARs:

  1. JEI-Suite-26.4.jar (7 classes):
     - jeresources/jei/enchantment/EnchantmentWrapper:
       * Fix 24.85-day epoch int overflow in `<init>` and `doCycle()` where
         `(int)System.currentTimeMillis() / 1000` truncated before dividing;
         route through `oalgo$w4NowSeconds() -> (int)(System.currentTimeMillis() / 1000L)`.
       * Fix `lastSet = enchantments.size() / 12` (with `ENTRIES_PER_PAGE = 11`,
         entries past index 131 were silently dropped when `size >= 133`) via
         `oalgo$w4LastSet(size) -> Math.max(0, size - 1) / 11`.
     - jeresources/jei/dungeon/DungeonWrapper:
       * Fix 24.85-day epoch int overflow in `resetLid()` and `getLidAngle()`
         via `oalgo$w4NowDecis() -> (int)(System.currentTimeMillis() / 100L)` and
         replace `% 80` (`IREM`) with `Math.floorMod(..., 80)` so angle is always in `[0, 79]`.
     - jeresources/util/LootTableHelper:
       * Guard `getLootTableFetcher()` against `level == null` (returns `new LootTableFetcher()`
         instead of throwing NPE on `level.getServer()`).
       * Guard `toDrops(LootTable)` against `null` tables and `DynamicLoot` cycles using a
         self-cleaning `ThreadLocal<IdentityHashMap<LootTable, Boolean>>` (prevents NPE /
         `StackOverflowError`; preserves `oalgo$weightField`, `oalgo$safeAdd`, `oalgo$safeRatio`).
     - jeresources/entry/DungeonEntry:
       * Guard `handleTable(LootTable, LootTableFetcher, float[], float[])` against `null` tables
         and `DynamicLoot` cycles using a self-cleaning `ThreadLocal<IdentityHashMap<...>>`
         (preserves `oalgo$safeRatio`).
     - jeresources/jei/JEIConfig:
       * Guard `hideCategories(String[])` against unknown category names (`TYPES.get(...) == null`)
         so `IRecipeManager.hideRecipeCategory(null)` cannot throw NPE.
     - net/mehvahdjukaar/jeed/common/EffectRenderer:
       * Guard `getTooltipsWithDescription(...)` against `Minecraft.getInstance().level == null`
         (fallback tickrate `20.0F`) and `BuiltInRegistries.MOB_EFFECT.getKey(effect) == null`
         (preserves `render` and `isShiftDown` untouched).
     - mezz/jei/gui/recipes/RecipeGuiTabs:
       * Clamp `categoriesPerPage` to `Math.max(1, ...)` in `initLayout` to prevent
         `ArithmeticException: / by zero` when `tabsArea.getWidth() < 24`.

  2. AlmostReliable-Suite-26.4.jar (2 classes):
     - com/almostreliable/summoningrituals/compat/viewer/jei/AltarJeiCategory:
       * Guard `setRecipe(...)` against empty `ResolvableBlockPredicate.getBlockStates()` before
         calling `getFirst()` (prevents `NoSuchElementException` on empty block tags).
       * Guard `constructInitiatorTooltip(...)` against empty `tooltip.getLines()` before
         calling `getFirst()`.
     - com/almostreliable/summoningrituals/compat/viewer/common/EntityIngredientRenderer:
       * Guard `renderEntity(...)` BEFORE `enableScissor` against null/non-finite/zero-size
         `MeasuringResult` bounds (prevents `Infinity`/`NaN` scale & translation).

  3. Jade-mc26.4-NeoForge-26.4.1.jar (4 classes):
     - snownee/jade/util/JadeForgeUtils:
       * Fix `fromFluidHandler(...)` when `tanks - emptyTanks > maxTanks`: consume the full
         `result.stream` instead of `takeWhile(list.size() <= maxTanks)` so `result.emptyCapacity`
         sums ALL empty tanks (instead of reporting `0` or partial capacity), and enforce
         `list.size() < maxTanks` (fixes off-by-one where `<=` added `maxTanks + 1` tanks).
     - snownee/jade/util/CommonProxy:
       * Fix `getFluidTooltip(...)`: copy `FluidStack.getTooltipLines(...)` into a mutable
         `ArrayList` and insert at `Math.min(1, lines.size())` (prevents
         `UnsupportedOperationException` / `IndexOutOfBoundsException` when `FluidStack` returns
         immutable `List.of()` for `hideTooltip()` fluids).
     - snownee/jade/util/ClientProxy:
       * Guard `getFluidSpriteAndColor(...)` against `Minecraft.getInstance().level == null`
         (returns `-1` tint instead of throwing NPE from `Objects.requireNonNull`).
     - snownee/jade/overlay/RayTracing:
       * Guard `canBeTarget(...)` against `mc.gameMode == null` instead of throwing NPE from
         `Objects.requireNonNull(mc.gameMode)`.

Uses ClassReader.EXPAND_FRAMES, ClassWriter.COMPUTE_MAXS (never COMPUTE_FRAMES),
explicit Opcodes.F_NEW FrameNodes, CheckClassAdapter, and BasicVerifier.

Usage:
  python -B port/tools/patch_swarm_w4_s06_26_4.py --check <jar_or_dir> [...]
  python -B port/tools/patch_swarm_w4_s06_26_4.py --apply <jar_or_dir> [...]
  python -B port/tools/patch_swarm_w4_s06_26_4.py --self-test <jar_or_dir> [...]
Exit code: 0 ok/patched, 1 pending (--check), 2 error.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import find_asm_paths, find_java_tools, rewrite_jar_atomic, sha256_file, verify_zip_integrity

TARGETS = {
    "JEI-Suite-26.4.jar": [
        "jeresources/jei/enchantment/EnchantmentWrapper.class",
        "jeresources/jei/dungeon/DungeonWrapper.class",
        "jeresources/util/LootTableHelper.class",
        "jeresources/entry/DungeonEntry.class",
        "jeresources/jei/JEIConfig.class",
        "net/mehvahdjukaar/jeed/common/EffectRenderer.class",
        "mezz/jei/gui/recipes/RecipeGuiTabs.class",
    ],
    "AlmostReliable-Suite-26.4.jar": [
        "com/almostreliable/summoningrituals/compat/viewer/jei/AltarJeiCategory.class",
        "com/almostreliable/summoningrituals/compat/viewer/common/EntityIngredientRenderer.class",
    ],
    "Jade-mc26.4-NeoForge-26.4.1.jar": [
        "snownee/jade/util/JadeForgeUtils.class",
        "snownee/jade/util/CommonProxy.class",
        "snownee/jade/util/ClientProxy.class",
        "snownee/jade/overlay/RayTracing.class",
    ],
}

JAVA_SRC = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public final class PatchW4S06 {
    static final int ACC_SYN = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC;

    static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) return true;
        }
        return false;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) return m;
        }
        return null;
    }

    static boolean hasField(ClassNode cn, String name, String desc) {
        for (FieldNode f : cn.fields) {
            if (f.name.equals(name) && f.desc.equals(desc)) return true;
        }
        return false;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && (n instanceof LineNumberNode || n instanceof FrameNode || n instanceof LabelNode)) {
            n = n.getNext();
        }
        return n;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        while (n != null && (n instanceof LineNumberNode || n instanceof FrameNode || n instanceof LabelNode)) {
            n = n.getPrevious();
        }
        return n;
    }

    static int pushIntVal(AbstractInsnNode n) {
        int op = n.getOpcode();
        if (op >= Opcodes.ICONST_M1 && op <= Opcodes.ICONST_5) return op - Opcodes.ICONST_0;
        if (n instanceof IntInsnNode ii && (op == Opcodes.BIPUSH || op == Opcodes.SIPUSH)) return ii.operand;
        if (n instanceof LdcInsnNode li && li.cst instanceof Integer iv) return iv;
        return Integer.MIN_VALUE;
    }

    static boolean isCurrentTimeMillis(AbstractInsnNode n) {
        return n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
            && mi.owner.equals("java/lang/System") && mi.name.equals("currentTimeMillis") && mi.desc.equals("()J");
    }

    static int replaceTimeDivInt(MethodNode mn, int divisor, String helperOwner, String helperName) {
        int count = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nxt = n.getNext();
            if (isCurrentTimeMillis(n)) {
                AbstractInsnNode n1 = nextReal(n.getNext());
                AbstractInsnNode n2 = n1 == null ? null : nextReal(n1.getNext());
                AbstractInsnNode n3 = n2 == null ? null : nextReal(n2.getNext());
                if (n1 != null && n1.getOpcode() == Opcodes.L2I
                    && n2 != null && pushIntVal(n2) == divisor
                    && n3 != null && n3.getOpcode() == Opcodes.IDIV) {
                    AbstractInsnNode after = n3.getNext();
                    mn.instructions.insertBefore(n, new MethodInsnNode(Opcodes.INVOKESTATIC, helperOwner, helperName, "()I", false));
                    mn.instructions.remove(n);
                    mn.instructions.remove(n1);
                    mn.instructions.remove(n2);
                    mn.instructions.remove(n3);
                    count++;
                    n = after;
                    continue;
                }
            }
            n = nxt;
        }
        return count;
    }

    static void addNowDivHelper(ClassNode cn, String name, long divisor) {
        MethodNode m = new MethodNode(ACC_SYN, name, "()I", null, null);
        InsnList il = m.instructions;
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/System", "currentTimeMillis", "()J", false));
        il.add(new LdcInsnNode(divisor));
        il.add(new InsnNode(Opcodes.LDIV));
        il.add(new InsnNode(Opcodes.L2I));
        il.add(new InsnNode(Opcodes.IRETURN));
        m.maxStack = 4;
        m.maxLocals = 0;
        cn.methods.add(m);
    }

    static void addThreadLocalCycleGuards(ClassNode cn, String tableOwner) {
        String tlField = "oalgo$w4ActiveTables";
        if (!hasField(cn, tlField, "Ljava/lang/ThreadLocal;")) {
            cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                tlField, "Ljava/lang/ThreadLocal;", null, null));
        }
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        if (clinit == null) {
            clinit = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
            clinit.instructions.add(new TypeInsnNode(Opcodes.NEW, "java/lang/ThreadLocal"));
            clinit.instructions.add(new InsnNode(Opcodes.DUP));
            clinit.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/ThreadLocal", "<init>", "()V", false));
            clinit.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, tableOwner, tlField, "Ljava/lang/ThreadLocal;"));
            clinit.instructions.add(new InsnNode(Opcodes.RETURN));
            cn.methods.add(clinit);
        } else {
            InsnList initTl = new InsnList();
            initTl.add(new TypeInsnNode(Opcodes.NEW, "java/lang/ThreadLocal"));
            initTl.add(new InsnNode(Opcodes.DUP));
            initTl.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/ThreadLocal", "<init>", "()V", false));
            initTl.add(new FieldInsnNode(Opcodes.PUTSTATIC, tableOwner, tlField, "Ljava/lang/ThreadLocal;"));
            clinit.instructions.insert(initTl);
        }

        // private static synthetic boolean oalgo$w4EnterTable(LootTable)
        MethodNode enter = new MethodNode(ACC_SYN, "oalgo$w4EnterTable", "(Lnet/minecraft/world/level/storage/loot/LootTable;)Z", null, null);
        InsnList eil = enter.instructions;
        LabelNode lNotNull = new LabelNode();
        LabelNode lHasMap = new LabelNode();
        LabelNode lRetFalse = new LabelNode();
        eil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        eil.add(new JumpInsnNode(Opcodes.IFNONNULL, lNotNull));
        eil.add(new InsnNode(Opcodes.ICONST_0));
        eil.add(new InsnNode(Opcodes.IRETURN));
        eil.add(lNotNull);
        eil.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"net/minecraft/world/level/storage/loot/LootTable"}, 0, new Object[]{}));
        eil.add(new FieldInsnNode(Opcodes.GETSTATIC, tableOwner, tlField, "Ljava/lang/ThreadLocal;"));
        eil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "get", "()Ljava/lang/Object;", false));
        eil.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/IdentityHashMap"));
        eil.add(new VarInsnNode(Opcodes.ASTORE, 1));
        eil.add(new VarInsnNode(Opcodes.ALOAD, 1));
        eil.add(new JumpInsnNode(Opcodes.IFNONNULL, lHasMap));
        eil.add(new TypeInsnNode(Opcodes.NEW, "java/util/IdentityHashMap"));
        eil.add(new InsnNode(Opcodes.DUP));
        eil.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/IdentityHashMap", "<init>", "()V", false));
        eil.add(new VarInsnNode(Opcodes.ASTORE, 1));
        eil.add(new FieldInsnNode(Opcodes.GETSTATIC, tableOwner, tlField, "Ljava/lang/ThreadLocal;"));
        eil.add(new VarInsnNode(Opcodes.ALOAD, 1));
        eil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "set", "(Ljava/lang/Object;)V", false));
        eil.add(lHasMap);
        eil.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{"net/minecraft/world/level/storage/loot/LootTable", "java/util/IdentityHashMap"}, 0, new Object[]{}));
        eil.add(new VarInsnNode(Opcodes.ALOAD, 1));
        eil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        eil.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/lang/Boolean", "TRUE", "Ljava/lang/Boolean;"));
        eil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/IdentityHashMap", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        eil.add(new JumpInsnNode(Opcodes.IFNONNULL, lRetFalse));
        eil.add(new InsnNode(Opcodes.ICONST_1));
        eil.add(new InsnNode(Opcodes.IRETURN));
        eil.add(lRetFalse);
        eil.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{"net/minecraft/world/level/storage/loot/LootTable", "java/util/IdentityHashMap"}, 0, new Object[]{}));
        eil.add(new InsnNode(Opcodes.ICONST_0));
        eil.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(enter);

        // private static synthetic void oalgo$w4ExitTable(LootTable)
        MethodNode exit = new MethodNode(ACC_SYN, "oalgo$w4ExitTable", "(Lnet/minecraft/world/level/storage/loot/LootTable;)V", null, null);
        InsnList xil = exit.instructions;
        LabelNode lEnd = new LabelNode();
        xil.add(new FieldInsnNode(Opcodes.GETSTATIC, tableOwner, tlField, "Ljava/lang/ThreadLocal;"));
        xil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "get", "()Ljava/lang/Object;", false));
        xil.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/IdentityHashMap"));
        xil.add(new VarInsnNode(Opcodes.ASTORE, 1));
        xil.add(new VarInsnNode(Opcodes.ALOAD, 1));
        xil.add(new JumpInsnNode(Opcodes.IFNULL, lEnd));
        xil.add(new VarInsnNode(Opcodes.ALOAD, 1));
        xil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        xil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/IdentityHashMap", "remove", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        xil.add(new InsnNode(Opcodes.POP));
        xil.add(new VarInsnNode(Opcodes.ALOAD, 1));
        xil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/IdentityHashMap", "isEmpty", "()Z", false));
        xil.add(new JumpInsnNode(Opcodes.IFEQ, lEnd));
        xil.add(new FieldInsnNode(Opcodes.GETSTATIC, tableOwner, tlField, "Ljava/lang/ThreadLocal;"));
        xil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/ThreadLocal", "remove", "()V", false));
        xil.add(lEnd);
        xil.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{"net/minecraft/world/level/storage/loot/LootTable", "java/util/IdentityHashMap"}, 0, new Object[]{}));
        xil.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(exit);
    }

    // 1a. jeresources/jei/enchantment/EnchantmentWrapper
    static boolean patchEnchantmentWrapper(ClassNode cn) {
        if (hasMethod(cn, "oalgo$w4NowSeconds", "()I")) return false;
        String owner = "jeresources/jei/enchantment/EnchantmentWrapper";
        addNowDivHelper(cn, "oalgo$w4NowSeconds", 1000L);

        MethodNode lastSetHelper = new MethodNode(ACC_SYN, "oalgo$w4LastSet", "(I)I", null, null);
        InsnList lil = lastSetHelper.instructions;
        lil.add(new InsnNode(Opcodes.ICONST_0));
        lil.add(new VarInsnNode(Opcodes.ILOAD, 0));
        lil.add(new InsnNode(Opcodes.ICONST_1));
        lil.add(new InsnNode(Opcodes.ISUB));
        lil.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
        lil.add(new IntInsnNode(Opcodes.BIPUSH, 11));
        lil.add(new InsnNode(Opcodes.IDIV));
        lil.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(lastSetHelper);

        MethodNode init = findMethod(cn, "<init>", "(Lnet/minecraft/world/item/ItemStack;Ljava/util/List;)V");
        if (init == null) throw new IllegalStateException("EnchantmentWrapper.<init> not found");
        int lastSetPatched = 0;
        for (AbstractInsnNode n = init.instructions.getFirst(); n != null; n = n.getNext()) {
            if (pushIntVal(n) == 12) {
                AbstractInsnNode n1 = nextReal(n.getNext());
                if (n1 != null && n1.getOpcode() == Opcodes.IDIV) {
                    init.instructions.insertBefore(n, new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$w4LastSet", "(I)I", false));
                    init.instructions.remove(n);
                    init.instructions.remove(n1);
                    lastSetPatched++;
                    break;
                }
            }
        }
        if (lastSetPatched != 1) throw new IllegalStateException("EnchantmentWrapper.<init> /12 anchor missing");
        int t1 = replaceTimeDivInt(init, 1000, owner, "oalgo$w4NowSeconds");
        MethodNode doCycle = findMethod(cn, "doCycle", "()V");
        if (doCycle == null) throw new IllegalStateException("EnchantmentWrapper.doCycle not found");
        int t2 = replaceTimeDivInt(doCycle, 1000, owner, "oalgo$w4NowSeconds");
        if (t1 != 1 || t2 != 2) throw new IllegalStateException("EnchantmentWrapper timer anchors mismatch: " + t1 + "," + t2);
        return true;
    }

    // 1b. jeresources/jei/dungeon/DungeonWrapper
    static boolean patchDungeonWrapper(ClassNode cn) {
        if (hasMethod(cn, "oalgo$w4NowDecis", "()I")) return false;
        String owner = "jeresources/jei/dungeon/DungeonWrapper";
        addNowDivHelper(cn, "oalgo$w4NowDecis", 100L);
        MethodNode resetLid = findMethod(cn, "resetLid", "()V");
        MethodNode getLidAngle = findMethod(cn, "getLidAngle", "()F");
        if (resetLid == null || getLidAngle == null) throw new IllegalStateException("DungeonWrapper lid methods not found");
        int t1 = replaceTimeDivInt(resetLid, 100, owner, "oalgo$w4NowDecis");
        int t2 = replaceTimeDivInt(getLidAngle, 100, owner, "oalgo$w4NowDecis");
        if (t1 != 1 || t2 != 1) throw new IllegalStateException("DungeonWrapper timer anchors mismatch: " + t1 + "," + t2);
        int iremPatched = 0;
        for (AbstractInsnNode n = getLidAngle.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.IREM) {
                getLidAngle.instructions.insertBefore(n, new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "floorMod", "(II)I", false));
                getLidAngle.instructions.remove(n);
                iremPatched++;
                break;
            }
        }
        if (iremPatched != 1) throw new IllegalStateException("DungeonWrapper.getLidAngle IREM anchor missing");
        return true;
    }

    // 1c. jeresources/util/LootTableHelper
    static boolean patchLootTableHelper(ClassNode cn) {
        if (hasMethod(cn, "oalgo$w4EnterTable", "(Lnet/minecraft/world/level/storage/loot/LootTable;)Z")) return false;
        String owner = "jeresources/util/LootTableHelper";
        addThreadLocalCycleGuards(cn, owner);

        String toDropsDesc = "(Lnet/minecraft/world/level/storage/loot/LootTable;)Ljava/util/List;";
        MethodNode orig = findMethod(cn, "toDrops", toDropsDesc);
        if (orig == null) throw new IllegalStateException("LootTableHelper.toDrops not found");
        orig.name = "oalgo$w4ToDropsImpl";
        orig.access = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC;

        MethodNode wrap = new MethodNode(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "toDrops", toDropsDesc,
            "(Lnet/minecraft/world/level/storage/loot/LootTable;)Ljava/util/List<Ljeresources/api/drop/LootDrop;>;", null);
        InsnList il = wrap.instructions;
        LabelNode lEntered = new LabelNode();
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$w4EnterTable", "(Lnet/minecraft/world/level/storage/loot/LootTable;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lEntered));
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lEntered);
        il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"net/minecraft/world/level/storage/loot/LootTable"}, 0, new Object[]{}));
        il.add(lTryStart);
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$w4ToDropsImpl", toDropsDesc, false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(lTryEnd);
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$w4ExitTable", "(Lnet/minecraft/world/level/storage/loot/LootTable;)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new InsnNode(Opcodes.ARETURN));
        il.add(lCatch);
        il.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"net/minecraft/world/level/storage/loot/LootTable"}, 1, new Object[]{"java/lang/Throwable"}));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$w4ExitTable", "(Lnet/minecraft/world/level/storage/loot/LootTable;)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ATHROW));
        wrap.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, null));
        cn.methods.add(wrap);

        // Guard getLootTableFetcher() against null Level
        MethodNode fetcher = findMethod(cn, "getLootTableFetcher", "()Ljeresources/util/LootTableFetcher;");
        if (fetcher == null) throw new IllegalStateException("LootTableHelper.getLootTableFetcher not found");
        boolean guardedFetcher = false;
        for (AbstractInsnNode n = fetcher.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 0) {
                LabelNode lNonNull = new LabelNode();
                InsnList g = new InsnList();
                g.add(new VarInsnNode(Opcodes.ALOAD, 0));
                g.add(new JumpInsnNode(Opcodes.IFNONNULL, lNonNull));
                g.add(new TypeInsnNode(Opcodes.NEW, "jeresources/util/LootTableFetcher"));
                g.add(new InsnNode(Opcodes.DUP));
                g.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "jeresources/util/LootTableFetcher", "<init>", "()V", false));
                g.add(new InsnNode(Opcodes.ARETURN));
                g.add(lNonNull);
                g.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"net/minecraft/world/level/Level"}, 0, new Object[]{}));
                fetcher.instructions.insert(n, g);
                guardedFetcher = true;
                break;
            }
        }
        if (!guardedFetcher) throw new IllegalStateException("LootTableHelper.getLootTableFetcher ASTORE 0 missing");
        return true;
    }

    // 1d. jeresources/entry/DungeonEntry
    static boolean patchDungeonEntry(ClassNode cn) {
        if (hasMethod(cn, "oalgo$w4EnterTable", "(Lnet/minecraft/world/level/storage/loot/LootTable;)Z")) return false;
        String owner = "jeresources/entry/DungeonEntry";
        addThreadLocalCycleGuards(cn, owner);
        String desc = "(Lnet/minecraft/world/level/storage/loot/LootTable;Ljeresources/util/LootTableFetcher;[F[F)V";
        MethodNode orig = findMethod(cn, "handleTable", desc);
        if (orig == null) throw new IllegalStateException("DungeonEntry.handleTable not found");
        orig.name = "oalgo$w4HandleTableImpl";
        orig.access = Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNTHETIC;

        MethodNode wrap = new MethodNode(Opcodes.ACC_PRIVATE, "handleTable", desc, null, null);
        InsnList il = wrap.instructions;
        LabelNode lEntered = new LabelNode();
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        Object[] locals = new Object[]{owner, "net/minecraft/world/level/storage/loot/LootTable", "jeresources/util/LootTableFetcher", "[F", "[F"};
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$w4EnterTable", "(Lnet/minecraft/world/level/storage/loot/LootTable;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, lEntered));
        il.add(new InsnNode(Opcodes.RETURN));
        il.add(lEntered);
        il.add(new FrameNode(Opcodes.F_NEW, locals.length, locals, 0, new Object[]{}));
        il.add(lTryStart);
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, owner, "oalgo$w4HandleTableImpl", desc, false));
        il.add(lTryEnd);
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$w4ExitTable", "(Lnet/minecraft/world/level/storage/loot/LootTable;)V", false));
        il.add(new InsnNode(Opcodes.RETURN));
        il.add(lCatch);
        il.add(new FrameNode(Opcodes.F_NEW, locals.length, locals, 1, new Object[]{"java/lang/Throwable"}));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$w4ExitTable", "(Lnet/minecraft/world/level/storage/loot/LootTable;)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new InsnNode(Opcodes.ATHROW));
        wrap.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, null));
        cn.methods.add(wrap);
        return true;
    }

    // 1e. jeresources/jei/JEIConfig
    static boolean patchJEIConfig(ClassNode cn) {
        String hDesc = "(Lmezz/jei/api/recipe/IRecipeManager;Lmezz/jei/api/recipe/types/IRecipeType;)V";
        if (hasMethod(cn, "oalgo$w4HideCategory", hDesc)) return false;
        String owner = "jeresources/jei/JEIConfig";
        MethodNode helper = new MethodNode(ACC_SYN, "oalgo$w4HideCategory", hDesc, null, null);
        InsnList hil = helper.instructions;
        LabelNode lRet = new LabelNode();
        hil.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hil.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        hil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hil.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hil.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "mezz/jei/api/recipe/IRecipeManager", "hideRecipeCategory", "(Lmezz/jei/api/recipe/types/IRecipeType;)V", true));
        hil.add(lRet);
        hil.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{"mezz/jei/api/recipe/IRecipeManager", "mezz/jei/api/recipe/types/IRecipeType"}, 0, new Object[]{}));
        hil.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(helper);

        MethodNode hide = findMethod(cn, "hideCategories", "([Ljava/lang/String;)V");
        if (hide == null) throw new IllegalStateException("JEIConfig.hideCategories not found");
        int patched = 0;
        for (AbstractInsnNode n = hide.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEINTERFACE
                && mi.owner.equals("mezz/jei/api/recipe/IRecipeManager") && mi.name.equals("hideRecipeCategory")) {
                hide.instructions.set(n, new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$w4HideCategory", hDesc, false));
                patched++;
            }
        }
        if (patched != 1) throw new IllegalStateException("JEIConfig.hideCategories anchor mismatch: " + patched);
        return true;
    }

    // 1f. net/mehvahdjukaar/jeed/common/EffectRenderer
    static boolean patchEffectRenderer(ClassNode cn) {
        if (hasMethod(cn, "oalgo$w4SafeTickRate", "()F")) return false;
        String owner = "net/mehvahdjukaar/jeed/common/EffectRenderer";

        MethodNode tickHelper = new MethodNode(ACC_SYN, "oalgo$w4SafeTickRate", "()F", null, null);
        InsnList til = tickHelper.instructions;
        LabelNode lFallback = new LabelNode();
        til.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/client/Minecraft", "getInstance", "()Lnet/minecraft/client/Minecraft;", false));
        til.add(new VarInsnNode(Opcodes.ASTORE, 0));
        til.add(new VarInsnNode(Opcodes.ALOAD, 0));
        til.add(new JumpInsnNode(Opcodes.IFNULL, lFallback));
        til.add(new VarInsnNode(Opcodes.ALOAD, 0));
        til.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/Minecraft", "level", "Lnet/minecraft/client/multiplayer/ClientLevel;"));
        til.add(new JumpInsnNode(Opcodes.IFNULL, lFallback));
        til.add(new VarInsnNode(Opcodes.ALOAD, 0));
        til.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/Minecraft", "level", "Lnet/minecraft/client/multiplayer/ClientLevel;"));
        til.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/multiplayer/ClientLevel", "tickRateManager", "()Lnet/minecraft/world/TickRateManager;", false));
        til.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/TickRateManager", "tickrate", "()F", false));
        til.add(new InsnNode(Opcodes.FRETURN));
        til.add(lFallback);
        til.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"net/minecraft/client/Minecraft"}, 0, new Object[]{}));
        til.add(new LdcInsnNode(20.0F));
        til.add(new InsnNode(Opcodes.FRETURN));
        cn.methods.add(tickHelper);

        MethodNode advHelper = new MethodNode(ACC_SYN, "oalgo$w4ShouldShowAdvanced", "(Lnet/minecraft/world/item/TooltipFlag;Lnet/minecraft/resources/Identifier;)Z", null, null);
        InsnList ail = advHelper.instructions;
        LabelNode lFalse = new LabelNode();
        ail.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ail.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
        ail.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ail.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/item/TooltipFlag", "isAdvanced", "()Z", true));
        ail.add(new InsnNode(Opcodes.IRETURN));
        ail.add(lFalse);
        ail.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{"net/minecraft/world/item/TooltipFlag", "net/minecraft/resources/Identifier"}, 0, new Object[]{}));
        ail.add(new InsnNode(Opcodes.ICONST_0));
        ail.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(advHelper);

        MethodNode m = findMethod(cn, "getTooltipsWithDescription", "(Lnet/minecraft/world/effect/MobEffectInstance;Lnet/minecraft/world/item/TooltipFlag;ZZ)Ljava/util/List;");
        if (m == null) throw new IllegalStateException("EffectRenderer.getTooltipsWithDescription not found");

        // Replace mc.level.tickRateManager().tickrate()
        int trCount = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; ) {
            AbstractInsnNode nxt = n.getNext();
            if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/client/Minecraft") && mi.name.equals("getInstance")) {
                AbstractInsnNode n1 = nextReal(n.getNext());
                AbstractInsnNode n2 = n1 == null ? null : nextReal(n1.getNext());
                AbstractInsnNode n3 = n2 == null ? null : nextReal(n2.getNext());
                if (n1 instanceof FieldInsnNode f1 && f1.name.equals("level")
                    && n2 instanceof MethodInsnNode m2 && m2.name.equals("tickRateManager")
                    && n3 instanceof MethodInsnNode m3 && m3.name.equals("tickrate")) {
                    AbstractInsnNode after = n3.getNext();
                    m.instructions.insertBefore(n, new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$w4SafeTickRate", "()F", false));
                    m.instructions.remove(n);
                    m.instructions.remove(n1);
                    m.instructions.remove(n2);
                    m.instructions.remove(n3);
                    trCount++;
                    n = after;
                    continue;
                }
            }
            n = nxt;
        }
        if (trCount != 1) throw new IllegalStateException("EffectRenderer tickrate anchor mismatch: " + trCount);

        MethodNode clrHelper = new MethodNode(ACC_SYN, "oalgo$w4ClearIfNull", "(ZLnet/minecraft/resources/Identifier;)Z", null, null);
        InsnList cil = clrHelper.instructions;
        LabelNode lClrFalse = new LabelNode();
        cil.add(new VarInsnNode(Opcodes.ALOAD, 1));
        cil.add(new JumpInsnNode(Opcodes.IFNULL, lClrFalse));
        cil.add(new VarInsnNode(Opcodes.ILOAD, 0));
        cil.add(new InsnNode(Opcodes.IRETURN));
        cil.add(lClrFalse);
        cil.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{Opcodes.INTEGER, "net/minecraft/resources/Identifier"}, 0, new Object[]{}));
        cil.add(new InsnNode(Opcodes.ICONST_0));
        cil.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(clrHelper);

        // Guard showDescription when Registry.getKey returns null + guard isAdvanced() when res == null
        int getKeyCount = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/core/Registry") && mi.name.equals("getKey")) {
                AbstractInsnNode store = nextReal(n.getNext());
                if (store instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 11) {
                    InsnList g = new InsnList();
                    g.add(new VarInsnNode(Opcodes.ILOAD, 10));
                    g.add(new VarInsnNode(Opcodes.ALOAD, 11));
                    g.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$w4ClearIfNull", "(ZLnet/minecraft/resources/Identifier;)Z", false));
                    g.add(new VarInsnNode(Opcodes.ISTORE, 10));
                    m.instructions.insert(store, g);
                    getKeyCount++;
                    break;
                }
            }
        }
        if (getKeyCount != 1) throw new IllegalStateException("EffectRenderer getKey anchor mismatch: " + getKeyCount);

        int advCount = 0;
        AbstractInsnNode lastAdv = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("net/minecraft/world/item/TooltipFlag") && mi.name.equals("isAdvanced")) {
                lastAdv = n;
            }
        }
        if (lastAdv == null) throw new IllegalStateException("EffectRenderer isAdvanced anchor missing");
        m.instructions.insertBefore(lastAdv, new VarInsnNode(Opcodes.ALOAD, 11));
        m.instructions.set(lastAdv, new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$w4ShouldShowAdvanced", "(Lnet/minecraft/world/item/TooltipFlag;Lnet/minecraft/resources/Identifier;)Z", false));
        advCount++;
        if (advCount != 1) throw new IllegalStateException("EffectRenderer advCount mismatch");
        return true;
    }

    // 1g. mezz/jei/gui/recipes/RecipeGuiTabs
    static boolean patchRecipeGuiTabs(ClassNode cn) {
        MethodNode m = findMethod(cn, "initLayout", "(Lmezz/jei/common/util/ImmutableRect2i;)V");
        if (m == null) throw new IllegalStateException("RecipeGuiTabs.initLayout not found");
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/lang/Math") && mi.name.equals("min") && mi.desc.equals("(II)I")) {
                AbstractInsnNode prev = nextReal(n.getNext());
                if (prev instanceof MethodInsnNode mi2 && mi2.owner.equals("java/lang/Math") && mi2.name.equals("max")) {
                    return false;
                }
                AbstractInsnNode p2 = nextReal(n.getNext());
                AbstractInsnNode p3 = p2 == null ? null : nextReal(p2.getNext());
                if (p2 != null && p2.getOpcode() == Opcodes.ICONST_1 && p3 instanceof MethodInsnNode mi3 && mi3.owner.equals("java/lang/Math") && mi3.name.equals("max")) {
                    return false;
                }
                InsnList g = new InsnList();
                g.add(new InsnNode(Opcodes.ICONST_1));
                g.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
                m.instructions.insert(n, g);
                return true;
            }
        }
        throw new IllegalStateException("RecipeGuiTabs.initLayout Math.min anchor missing");
    }

    // 2a. com/almostreliable/summoningrituals/compat/viewer/jei/AltarJeiCategory
    static boolean patchAltarJeiCategory(ClassNode cn) {
        String hDesc = "(Lmezz/jei/api/gui/builder/IRecipeLayoutBuilder;Ljava/util/List;)V";
        if (hasMethod(cn, "oalgo$w4AddBlockUsage", hDesc)) return false;
        String owner = "com/almostreliable/summoningrituals/compat/viewer/jei/AltarJeiCategory";
        MethodNode helper = new MethodNode(ACC_SYN, "oalgo$w4AddBlockUsage", hDesc, null, null);
        InsnList hil = helper.instructions;
        LabelNode lRet = new LabelNode();
        hil.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hil.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        hil.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hil.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        hil.add(new JumpInsnNode(Opcodes.IFNE, lRet));
        hil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hil.add(new FieldInsnNode(Opcodes.GETSTATIC, "mezz/jei/api/recipe/RecipeIngredientRole", "INPUT", "Lmezz/jei/api/recipe/RecipeIngredientRole;"));
        hil.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "mezz/jei/api/gui/builder/IRecipeLayoutBuilder", "addInvisibleIngredients", "(Lmezz/jei/api/recipe/RecipeIngredientRole;)Lmezz/jei/api/gui/builder/IIngredientAcceptor;", true));
        hil.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hil.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "getFirst", "()Ljava/lang/Object;", true));
        hil.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/level/block/state/BlockState"));
        hil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState", "getBlock", "()Lnet/minecraft/world/level/block/Block;", false));
        hil.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "mezz/jei/api/gui/builder/IIngredientAcceptor", "add", "(Lnet/minecraft/world/level/ItemLike;)Lmezz/jei/api/gui/builder/IIngredientAcceptor;", true));
        hil.add(new InsnNode(Opcodes.POP));
        hil.add(lRet);
        hil.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{"mezz/jei/api/gui/builder/IRecipeLayoutBuilder", "java/util/List"}, 0, new Object[]{}));
        hil.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(helper);

        MethodNode setRecipe = findMethod(cn, "setRecipe", "(Lmezz/jei/api/gui/builder/IRecipeLayoutBuilder;Lnet/minecraft/world/item/crafting/RecipeHolder;Lmezz/jei/api/recipe/IFocusGroup;)V");
        if (setRecipe == null) throw new IllegalStateException("AltarJeiCategory.setRecipe not found");
        boolean patchedSet = false;
        for (AbstractInsnNode n = setRecipe.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.endsWith("ResolvableBlockPredicate") && mi.name.equals("getBlockStates")) {
                AbstractInsnNode start = prevReal(n.getPrevious()); // predicate()
                AbstractInsnNode s0 = start == null ? null : prevReal(start.getPrevious()); // aload 7
                // Walk forward from n until POP after add(ItemLike)
                AbstractInsnNode end = n;
                boolean sawPop = false;
                for (int k = 0; k < 20 && end != null; k++) {
                    end = end.getNext();
                    if (end != null && end.getOpcode() == Opcodes.POP) {
                        sawPop = true;
                        break;
                    }
                }
                if (s0 instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && sawPop) {
                    AbstractInsnNode cur = n.getNext();
                    while (cur != null && cur != end) {
                        AbstractInsnNode nxt = cur.getNext();
                        setRecipe.instructions.remove(cur);
                        cur = nxt;
                    }
                    setRecipe.instructions.remove(end);
                    setRecipe.instructions.insertBefore(s0, new VarInsnNode(Opcodes.ALOAD, 1));
                    setRecipe.instructions.insert(n, new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$w4AddBlockUsage", hDesc, false));
                    patchedSet = true;
                    break;
                }
            }
        }
        if (!patchedSet) throw new IllegalStateException("AltarJeiCategory.setRecipe getBlockStates anchor missing");

        MethodNode tip = findMethod(cn, "constructInitiatorTooltip", "(Lmezz/jei/api/gui/ingredient/IRecipeSlotView;Lmezz/jei/api/gui/builder/ITooltipBuilder;)V");
        if (tip == null) throw new IllegalStateException("AltarJeiCategory.constructInitiatorTooltip not found");
        boolean patchedTip = false;
        for (AbstractInsnNode n = tip.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 2) {
                LabelNode lNonEmpty = new LabelNode();
                InsnList g = new InsnList();
                g.add(new VarInsnNode(Opcodes.ALOAD, 2));
                g.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
                g.add(new JumpInsnNode(Opcodes.IFEQ, lNonEmpty));
                g.add(new InsnNode(Opcodes.RETURN));
                g.add(lNonEmpty);
                g.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{
                    "mezz/jei/api/gui/ingredient/IRecipeSlotView",
                    "mezz/jei/api/gui/builder/ITooltipBuilder",
                    "java/util/List"
                }, 0, new Object[]{}));
                tip.instructions.insert(n, g);
                patchedTip = true;
                break;
            }
        }
        if (!patchedTip) throw new IllegalStateException("AltarJeiCategory.constructInitiatorTooltip ASTORE 2 missing");
        return true;
    }

    // 2b. com/almostreliable/summoningrituals/compat/viewer/common/EntityIngredientRenderer
    static boolean patchEntityIngredientRenderer(ClassNode cn) {
        String mrDesc = "Lcom/almostreliable/summoningrituals/client/util/MeasuringBufferSource$MeasuringResult;";
        if (hasMethod(cn, "oalgo$w4HasValidBounds", "(" + mrDesc + ")Z")) return false;
        String owner = "com/almostreliable/summoningrituals/compat/viewer/common/EntityIngredientRenderer";
        String mrOwner = "com/almostreliable/summoningrituals/client/util/MeasuringBufferSource$MeasuringResult";
        MethodNode helper = new MethodNode(ACC_SYN, "oalgo$w4HasValidBounds", "(" + mrDesc + ")Z", null, null);
        InsnList hil = helper.instructions;
        LabelNode lNotNull = new LabelNode();
        LabelNode lTrue = new LabelNode();
        LabelNode lFalse = new LabelNode();
        hil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hil.add(new JumpInsnNode(Opcodes.IFNONNULL, lNotNull));
        hil.add(new InsnNode(Opcodes.ICONST_0));
        hil.add(new InsnNode(Opcodes.IRETURN));
        hil.add(lNotNull);
        hil.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{mrOwner}, 0, new Object[]{}));
        hil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, mrOwner, "maxX", "()F", false));
        hil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, mrOwner, "minX", "()F", false));
        hil.add(new InsnNode(Opcodes.FSUB));
        hil.add(new VarInsnNode(Opcodes.FSTORE, 1));
        hil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, mrOwner, "maxY", "()F", false));
        hil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, mrOwner, "minY", "()F", false));
        hil.add(new InsnNode(Opcodes.FSUB));
        hil.add(new VarInsnNode(Opcodes.FSTORE, 2));
        hil.add(new VarInsnNode(Opcodes.FLOAD, 1));
        hil.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Float", "isFinite", "(F)Z", false));
        hil.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
        hil.add(new VarInsnNode(Opcodes.FLOAD, 2));
        hil.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Float", "isFinite", "(F)Z", false));
        hil.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
        hil.add(new VarInsnNode(Opcodes.FLOAD, 1));
        hil.add(new LdcInsnNode(1.0E-5F));
        hil.add(new InsnNode(Opcodes.FCMPL));
        hil.add(new JumpInsnNode(Opcodes.IFLE, lFalse));
        hil.add(new VarInsnNode(Opcodes.FLOAD, 2));
        hil.add(new LdcInsnNode(1.0E-5F));
        hil.add(new InsnNode(Opcodes.FCMPL));
        hil.add(new JumpInsnNode(Opcodes.IFLE, lFalse));
        hil.add(lTrue);
        hil.add(new InsnNode(Opcodes.ICONST_1));
        hil.add(new InsnNode(Opcodes.IRETURN));
        hil.add(lFalse);
        hil.add(new FrameNode(Opcodes.F_NEW, 3, new Object[]{mrOwner, Opcodes.FLOAT, Opcodes.FLOAT}, 0, new Object[]{}));
        hil.add(new InsnNode(Opcodes.ICONST_0));
        hil.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(helper);

        MethodNode re = findMethod(cn, "renderEntity",
            "(Lnet/minecraft/client/Minecraft;Lnet/minecraft/client/gui/GuiGraphicsExtractor;Lnet/minecraft/world/entity/LivingEntity;" + mrDesc + "Z)V");
        if (re == null) throw new IllegalStateException("EntityIngredientRenderer.renderEntity not found");
        LabelNode lOk = new LabelNode();
        InsnList g = new InsnList();
        g.add(new VarInsnNode(Opcodes.ALOAD, 3));
        g.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$w4HasValidBounds", "(" + mrDesc + ")Z", false));
        g.add(new JumpInsnNode(Opcodes.IFNE, lOk));
        g.add(new InsnNode(Opcodes.RETURN));
        g.add(lOk);
        g.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{
            "net/minecraft/client/Minecraft",
            "net/minecraft/client/gui/GuiGraphicsExtractor",
            "net/minecraft/world/entity/LivingEntity",
            mrOwner,
            Opcodes.INTEGER
        }, 0, new Object[]{}));
        re.instructions.insert(g);
        return true;
    }

    // 3a. snownee/jade/util/JadeForgeUtils
    static boolean patchJadeForgeUtils(ClassNode cn) {
        String hDesc = "(Ljava/util/stream/Stream;Ljava/util/List;I)V";
        if (hasMethod(cn, "oalgo$w4CollectBounded", hDesc)) return false;
        String owner = "snownee/jade/util/JadeForgeUtils";
        MethodNode helper = new MethodNode(ACC_SYN, "oalgo$w4CollectBounded", hDesc, null, null);
        InsnList hil = helper.instructions;
        LabelNode lLoop = new LabelNode();
        LabelNode lDone = new LabelNode();
        hil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hil.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/stream/Stream", "iterator", "()Ljava/util/Iterator;", true));
        hil.add(new VarInsnNode(Opcodes.ASTORE, 3));
        hil.add(lLoop);
        hil.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{"java/util/stream/Stream", "java/util/List", Opcodes.INTEGER, "java/util/Iterator"}, 0, new Object[]{}));
        hil.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hil.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        hil.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
        hil.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hil.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        hil.add(new TypeInsnNode(Opcodes.CHECKCAST, "com/mojang/datafixers/util/Pair"));
        hil.add(new VarInsnNode(Opcodes.ASTORE, 4));
        hil.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hil.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        hil.add(new VarInsnNode(Opcodes.ILOAD, 2));
        hil.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lLoop));
        hil.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hil.add(new VarInsnNode(Opcodes.ALOAD, 4));
        hil.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "lambda$fromFluidHandler$1", "(Ljava/util/List;Lcom/mojang/datafixers/util/Pair;)V", false));
        hil.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        hil.add(lDone);
        hil.add(new FrameNode(Opcodes.F_NEW, 4, new Object[]{"java/util/stream/Stream", "java/util/List", Opcodes.INTEGER, "java/util/Iterator"}, 0, new Object[]{}));
        hil.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(helper);

        MethodNode m = findMethod(cn, "fromFluidHandler", "(Lnet/neoforged/neoforge/transfer/ResourceHandler;)Ljava/util/List;");
        if (m == null) throw new IllegalStateException("JadeForgeUtils.fromFluidHandler not found");
        boolean patched = false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof InvokeDynamicInsnNode idi && idi.name.equals("test")
                && idi.desc.equals("(Ljava/util/List;I)Ljava/util/function/Predicate;")) {
                AbstractInsnNode tw = nextReal(n.getNext());
                AbstractInsnNode aload2 = tw == null ? null : nextReal(tw.getNext());
                AbstractInsnNode idi2 = aload2 == null ? null : nextReal(aload2.getNext());
                AbstractInsnNode fe = idi2 == null ? null : nextReal(idi2.getNext());
                if (tw instanceof MethodInsnNode mtw && mtw.name.equals("takeWhile")
                    && idi2 instanceof InvokeDynamicInsnNode idiAcc && idiAcc.name.equals("accept")
                    && fe instanceof MethodInsnNode mfe && mfe.name.equals("forEach")) {
                    // Stack right before n: stream, list, maxTanks
                    m.instructions.insertBefore(n, new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$w4CollectBounded", hDesc, false));
                    m.instructions.remove(n);
                    m.instructions.remove(tw);
                    m.instructions.remove(aload2);
                    m.instructions.remove(idi2);
                    m.instructions.remove(fe);
                    patched = true;
                    break;
                }
            }
        }
        if (!patched) throw new IllegalStateException("JadeForgeUtils.fromFluidHandler takeWhile anchor missing");
        return true;
    }

    // 3b. snownee/jade/util/CommonProxy
    static boolean patchCommonProxy(ClassNode cn) {
        if (hasMethod(cn, "oalgo$w4MutableLines", "(Ljava/util/List;)Ljava/util/List;")) return false;
        String owner = "snownee/jade/util/CommonProxy";

        MethodNode mut = new MethodNode(ACC_SYN, "oalgo$w4MutableLines", "(Ljava/util/List;)Ljava/util/List;", null, null);
        InsnList mil = mut.instructions;
        LabelNode lNonNull = new LabelNode();
        mil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mil.add(new JumpInsnNode(Opcodes.IFNONNULL, lNonNull));
        mil.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        mil.add(new InsnNode(Opcodes.DUP));
        mil.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
        mil.add(new InsnNode(Opcodes.ARETURN));
        mil.add(lNonNull);
        mil.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"java/util/List"}, 0, new Object[]{}));
        mil.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        mil.add(new InsnNode(Opcodes.DUP));
        mil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mil.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(Ljava/util/Collection;)V", false));
        mil.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(mut);

        MethodNode addHelper = new MethodNode(ACC_SYN, "oalgo$w4AddAllAtOne", "(Ljava/util/List;Ljava/util/Collection;)Z", null, null);
        InsnList ail = addHelper.instructions;
        LabelNode lOk = new LabelNode();
        ail.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ail.add(new JumpInsnNode(Opcodes.IFNULL, lOk));
        ail.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ail.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "isEmpty", "()Z", true));
        ail.add(new JumpInsnNode(Opcodes.IFNE, lOk));
        ail.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ail.add(new InsnNode(Opcodes.ICONST_1));
        ail.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ail.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        ail.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
        ail.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ail.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "addAll", "(ILjava/util/Collection;)Z", true));
        ail.add(new InsnNode(Opcodes.IRETURN));
        ail.add(lOk);
        ail.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{"java/util/List", "java/util/Collection"}, 0, new Object[]{}));
        ail.add(new InsnNode(Opcodes.ICONST_0));
        ail.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(addHelper);

        MethodNode m = findMethod(cn, "getFluidTooltip",
            "(Lsnownee/jade/api/fluid/JadeFluidObject;Lnet/minecraft/world/item/Item$TooltipContext;Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/item/TooltipFlag;)Lnet/minecraft/network/chat/HoverEvent;");
        if (m == null) throw new IllegalStateException("CommonProxy.getFluidTooltip not found");
        int p1 = 0, p2 = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("net/neoforged/neoforge/fluids/FluidStack") && mi.name.equals("getTooltipLines")) {
                m.instructions.insert(n, new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$w4MutableLines", "(Ljava/util/List;)Ljava/util/List;", false));
                p1++;
            } else if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/List") && mi.name.equals("addAll") && mi.desc.equals("(ILjava/util/Collection;)Z")) {
                AbstractInsnNode aload6 = n.getPrevious();
                AbstractInsnNode iconst1 = aload6 == null ? null : aload6.getPrevious();
                if (iconst1 != null && iconst1.getOpcode() == Opcodes.ICONST_1) {
                    m.instructions.remove(iconst1);
                    m.instructions.set(n, new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$w4AddAllAtOne", "(Ljava/util/List;Ljava/util/Collection;)Z", false));
                    p2++;
                }
            }
        }
        if (p1 != 1 || p2 != 1) throw new IllegalStateException("CommonProxy.getFluidTooltip anchors mismatch: " + p1 + "," + p2);
        return true;
    }

    // 3c. snownee/jade/util/ClientProxy
    static boolean patchClientProxy(ClassNode cn) {
        String hDesc = "(Lnet/neoforged/neoforge/client/fluid/FluidTintSource;Lnet/minecraft/world/level/material/Fluid;)I";
        if (hasMethod(cn, "oalgo$w4TintColor", hDesc)) return false;
        String owner = "snownee/jade/util/ClientProxy";
        MethodNode helper = new MethodNode(ACC_SYN, "oalgo$w4TintColor", hDesc, null, null);
        InsnList hil = helper.instructions;
        LabelNode lRetNeg = new LabelNode();
        hil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hil.add(new JumpInsnNode(Opcodes.IFNULL, lRetNeg));
        hil.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/client/Minecraft", "getInstance", "()Lnet/minecraft/client/Minecraft;", false));
        hil.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/Minecraft", "level", "Lnet/minecraft/client/multiplayer/ClientLevel;"));
        hil.add(new VarInsnNode(Opcodes.ASTORE, 2));
        hil.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hil.add(new JumpInsnNode(Opcodes.IFNULL, lRetNeg));
        hil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hil.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/material/Fluid", "defaultFluidState", "()Lnet/minecraft/world/level/material/FluidState;", false));
        hil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/material/FluidState", "createLegacyBlock", "()Lnet/minecraft/world/level/block/state/BlockState;", false));
        hil.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hil.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/BlockPos", "ZERO", "Lnet/minecraft/core/BlockPos;"));
        hil.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/neoforged/neoforge/client/fluid/FluidTintSource", "colorAsTerrainParticle",
            "(Lnet/minecraft/world/level/block/state/BlockState;Lnet/minecraft/client/renderer/block/BlockAndTintGetter;Lnet/minecraft/core/BlockPos;)I", true));
        hil.add(new InsnNode(Opcodes.IRETURN));
        hil.add(lRetNeg);
        hil.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{"net/neoforged/neoforge/client/fluid/FluidTintSource", "net/minecraft/world/level/material/Fluid"}, 0, new Object[]{}));
        hil.add(new InsnNode(Opcodes.ICONST_M1));
        hil.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(helper);

        MethodNode m = findMethod(cn, "getFluidSpriteAndColor", "(Lsnownee/jade/api/fluid/JadeFluidObject;)Lsnownee/jade/util/ClientProxy$FluidSpriteColor;");
        if (m == null) throw new IllegalStateException("ClientProxy.getFluidSpriteAndColor not found");
        boolean patched = false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("net/neoforged/neoforge/client/fluid/FluidTintSource")
                && mi.name.equals("colorAsTerrainParticle")) {
                // Walk back to aload 4; ifnonnull ...
                AbstractInsnNode start = n;
                while (start != null && !(start instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 4
                    && nextReal(start.getNext()) instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNONNULL)) {
                    start = start.getPrevious();
                }
                if (start == null) throw new IllegalStateException("ClientProxy.getFluidSpriteAndColor start anchor missing");
                AbstractInsnNode after = n.getNext();
                // Remove any FrameNode/LabelNode right after n before ISTORE 5
                while (after instanceof FrameNode || after instanceof LineNumberNode || after instanceof LabelNode) {
                    AbstractInsnNode nxt = after.getNext();
                    if (after instanceof FrameNode) m.instructions.remove(after);
                    after = nxt;
                }
                AbstractInsnNode cur = start;
                while (cur != null && cur != n) {
                    AbstractInsnNode nxt = cur.getNext();
                    m.instructions.remove(cur);
                    cur = nxt;
                }
                InsnList r = new InsnList();
                r.add(new VarInsnNode(Opcodes.ALOAD, 4));
                r.add(new VarInsnNode(Opcodes.ALOAD, 1));
                r.add(new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$w4TintColor", hDesc, false));
                m.instructions.insertBefore(n, r);
                m.instructions.remove(n);
                patched = true;
                break;
            }
        }
        if (!patched) throw new IllegalStateException("ClientProxy.getFluidSpriteAndColor anchor missing");
        return true;
    }

    // 3d. snownee/jade/overlay/RayTracing
    static boolean patchRayTracing(ClassNode cn) {
        String hDesc = "(Lnet/minecraft/client/multiplayer/MultiPlayerGameMode;)Z";
        if (hasMethod(cn, "oalgo$w4IsDestroying", hDesc)) return false;
        String owner = "snownee/jade/overlay/RayTracing";
        MethodNode helper = new MethodNode(ACC_SYN, "oalgo$w4IsDestroying", hDesc, null, null);
        InsnList hil = helper.instructions;
        LabelNode lFalse = new LabelNode();
        hil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hil.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
        hil.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hil.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/multiplayer/MultiPlayerGameMode", "isDestroying", "()Z", false));
        hil.add(new InsnNode(Opcodes.IRETURN));
        hil.add(lFalse);
        hil.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"net/minecraft/client/multiplayer/MultiPlayerGameMode"}, 0, new Object[]{}));
        hil.add(new InsnNode(Opcodes.ICONST_0));
        hil.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(helper);

        MethodNode m = findMethod(cn, "canBeTarget", "(Lnet/minecraft/world/entity/Entity;Lnet/minecraft/world/entity/Entity;)Z");
        if (m == null) throw new IllegalStateException("RayTracing.canBeTarget not found");
        boolean patched = false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals("java/util/Objects") && mi.name.equals("requireNonNull")) {
                AbstractInsnNode n1 = nextReal(n.getNext());
                AbstractInsnNode n2 = n1 == null ? null : nextReal(n1.getNext());
                if (n1 instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST
                    && ti.desc.equals("net/minecraft/client/multiplayer/MultiPlayerGameMode")
                    && n2 instanceof MethodInsnNode mi2 && mi2.name.equals("isDestroying")) {
                    m.instructions.insertBefore(n, new MethodInsnNode(Opcodes.INVOKESTATIC, owner, "oalgo$w4IsDestroying", hDesc, false));
                    m.instructions.remove(n);
                    m.instructions.remove(n1);
                    m.instructions.remove(n2);
                    patched = true;
                    break;
                }
            }
        }
        if (!patched) throw new IllegalStateException("RayTracing.canBeTarget anchor missing");
        return true;
    }

    static byte[] verifyAndWrite(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();

        // CheckClassAdapter + BasicVerifier
        ClassReader cr = new ClassReader(out);
        ClassNode vn = new ClassNode();
        cr.accept(new CheckClassAdapter(vn, false), 0);
        for (MethodNode mn : vn.methods) {
            Analyzer<BasicValue> a = new Analyzer<>(new BasicVerifier());
            a.analyze(vn.name, mn);
        }
        return out;
    }

    public static void main(String[] args) throws Exception {
        boolean checkOnly = args[0].equals("check");
        Path workDir = Path.of(args[1]);
        int pending = 0;
        for (int i = 2; i < args.length; i++) {
            String rel = args[i];
            Path in = workDir.resolve("in").resolve(rel);
            byte[] raw = Files.readAllBytes(in);
            ClassNode cn = new ClassNode();
            new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);
            boolean changed = switch (cn.name) {
                case "jeresources/jei/enchantment/EnchantmentWrapper" -> patchEnchantmentWrapper(cn);
                case "jeresources/jei/dungeon/DungeonWrapper" -> patchDungeonWrapper(cn);
                case "jeresources/util/LootTableHelper" -> patchLootTableHelper(cn);
                case "jeresources/entry/DungeonEntry" -> patchDungeonEntry(cn);
                case "jeresources/jei/JEIConfig" -> patchJEIConfig(cn);
                case "net/mehvahdjukaar/jeed/common/EffectRenderer" -> patchEffectRenderer(cn);
                case "mezz/jei/gui/recipes/RecipeGuiTabs" -> patchRecipeGuiTabs(cn);
                case "com/almostreliable/summoningrituals/compat/viewer/jei/AltarJeiCategory" -> patchAltarJeiCategory(cn);
                case "com/almostreliable/summoningrituals/compat/viewer/common/EntityIngredientRenderer" -> patchEntityIngredientRenderer(cn);
                case "snownee/jade/util/JadeForgeUtils" -> patchJadeForgeUtils(cn);
                case "snownee/jade/util/CommonProxy" -> patchCommonProxy(cn);
                case "snownee/jade/util/ClientProxy" -> patchClientProxy(cn);
                case "snownee/jade/overlay/RayTracing" -> patchRayTracing(cn);
                default -> throw new IllegalStateException("Unexpected class: " + cn.name);
            };
            if (changed) {
                pending++;
                System.out.println("PENDING: " + rel);
                if (!checkOnly) {
                    byte[] outBytes = verifyAndWrite(cn);
                    Path out = workDir.resolve("out").resolve(rel);
                    Files.createDirectories(out.getParent());
                    Files.write(out, outBytes);
                }
            } else {
                System.out.println("PATCHED: " + rel);
            }
        }
        System.exit(checkOnly ? (pending > 0 ? 1 : 0) : 0);
    }
}
"""


def resolve_jars(inputs: list[str]) -> list[Path]:
    found: dict[str, Path] = {}
    for raw in inputs:
        p = Path(raw)
        if p.is_dir():
            for name in TARGETS:
                cand = p / name
                if cand.is_file():
                    found[name] = cand
        elif p.is_file() and p.name in TARGETS:
            found[p.name] = p
        else:
            raise FileNotFoundError(f"Unsupported input or missing target JAR: {p}")
    if not found:
        raise FileNotFoundError("No Slice 6 target JARs found in inputs.")
    return [found[k] for k in sorted(found)]


def run_java(mode: str, jar_path: Path, asm_dir: str | None) -> tuple[int, str]:
    javac, java = find_java_tools()
    cp = find_asm_paths(asm_dir)
    cp_str = os.pathsep.join(str(x) for x in cp)
    entries = TARGETS[jar_path.name]

    with tempfile.TemporaryDirectory(prefix="w4_s06_") as tmp:
        tmp_path = Path(tmp)
        src = tmp_path / "PatchW4S06.java"
        src.write_text(JAVA_SRC, encoding="utf-8")
        c_res = subprocess.run([javac, "-cp", cp_str, str(src)], capture_output=True, text=True)
        if c_res.returncode != 0:
            raise RuntimeError(f"javac failed:\n{c_res.stdout}\n{c_res.stderr}")

        in_dir = tmp_path / "in"
        out_dir = tmp_path / "out"
        in_dir.mkdir()
        out_dir.mkdir()
        with zipfile.ZipFile(jar_path, "r") as zf:
            for rel in entries:
                dst = in_dir / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(zf.read(rel))

        cmd = [java, "-cp", f"{tmp_path}{os.pathsep}{cp_str}", "PatchW4S06", mode, str(tmp_path), *entries]
        r_res = subprocess.run(cmd, capture_output=True, text=True)
        out_txt = (r_res.stdout + r_res.stderr).strip()
        if (mode == "check" and r_res.returncode not in (0, 1)) or (mode == "apply" and r_res.returncode != 0) or ("Exception in thread" in out_txt):
            raise RuntimeError(f"PatchW4S06 failed on {jar_path.name} (rc={r_res.returncode}):\n{out_txt}")

        if mode == "apply":
            replacements: dict[str, bytes] = {}
            for rel in entries:
                p = out_dir / rel
                if p.is_file():
                    replacements[rel] = p.read_bytes()
            if replacements:
                rewrite_jar_atomic(jar_path, replacements)
                verify_zip_integrity(jar_path)
        return r_res.returncode, out_txt


def self_test(jars: list[Path], asm_dir: str | None) -> int:
    all_ok = True
    with tempfile.TemporaryDirectory(prefix="w4_s06_test_") as tmp:
        td = Path(tmp)
        for src in jars:
            d1 = td / "run1"
            d2 = td / "run2"
            d1.mkdir(exist_ok=True)
            d2.mkdir(exist_ok=True)
            c1 = d1 / src.name
            c2 = d2 / src.name
            shutil.copy2(src, c1)
            shutil.copy2(src, c2)

            neg_rc, _ = run_java("check", c1, asm_dir)
            neg_ok = neg_rc == 1

            run_java("apply", c1, asm_dir)
            sha1 = sha256_file(c1)
            verify_zip_integrity(c1)

            chk_rc, _ = run_java("check", c1, asm_dir)
            run_java("apply", c1, asm_dir)
            sha1_idem = sha256_file(c1)
            idem_ok = (chk_rc == 0) and (sha1 == sha1_idem)

            run_java("apply", c2, asm_dir)
            sha2 = sha256_file(c2)
            det_ok = sha1 == sha2

            print(f"{src.name}: NEG={neg_ok} IDEM={idem_ok} DET={det_ok} sha256={sha1}")
            all_ok = all_ok and neg_ok and idem_ok and det_ok
    return 0 if all_ok else 2


def main() -> int:
    ap = argparse.ArgumentParser(description="Wave 4 Slice 06 patcher (JEI-Suite, AlmostReliable-Suite, Jade)")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    ap.add_argument("--asm-dir", default=None)
    ap.add_argument("targets", nargs="+", help="Target JAR file(s) or directory")
    args = ap.parse_args()

    try:
        jars = resolve_jars(args.targets)
        if args.self_test:
            return self_test(jars, args.asm_dir)
        mode = "check" if args.check else "apply"
        rc_max = 0
        for j in jars:
            rc, txt = run_java(mode, j, args.asm_dir)
            print(f"=== {j.name} (rc={rc}) ===\n{txt}")
            if rc > rc_max:
                rc_max = rc
        return rc_max
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
