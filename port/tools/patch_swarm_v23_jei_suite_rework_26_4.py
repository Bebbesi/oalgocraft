#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for JEI-Suite-26.4.jar (MC 26.4).

Slice 1 rework, 4-core CPU fix, NPE guards & allocation reduction (preserves ALL prior
JEI/JER/JEED/JEB patches including async start, v21 speed/memory, empty-ingredient guard,
bg2 exclusion, timer, p3q, p3t, and v24 gui text alpha):
1. `jeresources/profiling/ProfilingExecutor`:
   - `<init>`: caps thread pool from `availableProcessors() * 2` (8 threads on 4-core PCs!)
     to `Math.max(1, Math.min(4, availableProcessors() - 1))` (3 on 4-core PCs).
   - `awaitTermination`: fixes infinite loop that swallowed `InterruptedException` by restoring
     the interrupt flag (`Thread.currentThread().interrupt()`) and returning cleanly.
2. `jeresources/jei/{dungeon/DungeonTooltip,mob/MobTooltip,plant/PlantTooltip,worldgen/WorldGenTooltip}`:
   Guards unguarded `getDisplayedIngredient().get()` against `NoSuchElementException`, guards
   `DungeonEntry.getChestDrop(...)` against `null`, and guards `MobTooltip` slot-index parsing
   and list bounds against `NumberFormatException` / `IndexOutOfBoundsException`.
3. `jeresources/util/MobHelper#getExpandedName`:
   Replaces both `String.format(...)` calls (`"color.minecraft.%s"`, `"%s (%s)"`) with direct
   string concatenation.
4. `jeresources/api/drop/LootDrop#getTooltipText(boolean)`:
   Replaces `conditionals.stream().map(...).collect(Collectors.toList())` with a direct
   `ArrayList` loop (zero stream/collector/lambda allocation).
5. `com/christofmeg/justenoughbreeding/jei/JEIUtils#drawMobNameAndEntity`:
   Replaces per-frame `String.replaceAll(":[^:]*$", "")` with zero-regex `oalgo$stripLastColon(String)`.
6. `mezz/jei/gui/ingredients/IngredientFilter#getIngredientListUncached`:
   Replaces `Collection.parallelStream()` with `Collection.stream()` (prevents
   `ForkJoinPool.commonPool()` contention & spliterator overhead on 4-core PCs when resetting search).
7. `mezz/jei/library/gui/helpers/ScreenHelper`:
   Adds `ConcurrentHashMap<Class<?>, List<IScreenHandler<?>>> oalgo$cachedScreenHandlers` so
   `getActiveScreenHandlerStream` stops scanning, `isInstance`-filtering, walking superclasses,
   and sorting `guiScreenHandlers` on every single frame / mouse move.
8. `mezz/jei/gui/events/GuiEventHandler#drawPostForeground`:
   Replaces per-frame `inputLayers.stream().anyMatch(...)` with zero-alloc indexed loop.
9. `mezz/jei/common/transfer/RecipeTransferUtil#validateSlots`:
   Replaces all 8 streams + boxed `Integer[]` arrays with primitive `IntOpenHashSet` loops
   (exact same validation rules & error logs, dramatically lower allocation).

Uses ClassReader.EXPAND_FRAMES, ClassWriter.COMPUTE_MAXS (never COMPUTE_FRAMES), explicit
Opcodes.F_NEW FrameNodes, CheckClassAdapter, and BasicVerifier.

Usage:
  python -B port/tools/patch_swarm_v23_jei_suite_rework_26_4.py --check <jar_or_dir>
  python -B port/tools/patch_swarm_v23_jei_suite_rework_26_4.py --apply <jar_or_dir>
  python -B port/tools/patch_swarm_v23_jei_suite_rework_26_4.py --self-test <jar_or_dir>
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

TARGET_JAR = "JEI-Suite-26.4.jar"

TARGET_CLASSES = [
    "jeresources/profiling/ProfilingExecutor.class",
    "jeresources/jei/dungeon/DungeonTooltip.class",
    "jeresources/jei/mob/MobTooltip.class",
    "jeresources/jei/plant/PlantTooltip.class",
    "jeresources/jei/worldgen/WorldGenTooltip.class",
    "jeresources/util/MobHelper.class",
    "jeresources/api/drop/LootDrop.class",
    "com/christofmeg/justenoughbreeding/jei/JEIUtils.class",
    "mezz/jei/gui/ingredients/IngredientFilter.class",
    "mezz/jei/library/gui/helpers/ScreenHelper.class",
    "mezz/jei/gui/events/GuiEventHandler.class",
    "mezz/jei/common/transfer/RecipeTransferUtil.class",
]

JAVA_SRC = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public final class JeiSuiteReworkPatcher {
    static final String PE = "jeresources/profiling/ProfilingExecutor";
    static final String DT = "jeresources/jei/dungeon/DungeonTooltip";
    static final String MT = "jeresources/jei/mob/MobTooltip";
    static final String PT = "jeresources/jei/plant/PlantTooltip";
    static final String WT = "jeresources/jei/worldgen/WorldGenTooltip";
    static final String MH = "jeresources/util/MobHelper";
    static final String LD = "jeresources/api/drop/LootDrop";
    static final String JEB = "com/christofmeg/justenoughbreeding/jei/JEIUtils";
    static final String IF = "mezz/jei/gui/ingredients/IngredientFilter";
    static final String SH = "mezz/jei/library/gui/helpers/ScreenHelper";
    static final String GEH = "mezz/jei/gui/events/GuiEventHandler";
    static final String RTU = "mezz/jei/common/transfer/RecipeTransferUtil";

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path dir = Path.of(args[1]);
        boolean checkOnly = mode.equals("check");
        int already = 0;
        int changed = 0;

        String[] classes = {PE, DT, MT, PT, WT, MH, LD, JEB, IF, SH, GEH, RTU};
        for (String cls : classes) {
            Path p = dir.resolve(cls.replace('/', File.separatorChar) + ".class");
            if (!Files.isRegularFile(p)) {
                System.err.println("MISSING_CLASS: " + cls);
                System.exit(2);
            }
            ClassNode cn = new ClassNode();
            new ClassReader(Files.readAllBytes(p)).accept(cn, ClassReader.EXPAND_FRAMES);
            boolean done = switch (cls) {
                case PE -> patchProfilingExecutor(cn, checkOnly);
                case DT -> patchDungeonTooltip(cn, checkOnly);
                case MT -> patchMobTooltip(cn, checkOnly);
                case PT -> patchPlantTooltip(cn, checkOnly);
                case WT -> patchWorldGenTooltip(cn, checkOnly);
                case MH -> patchMobHelper(cn, checkOnly);
                case LD -> patchLootDrop(cn, checkOnly);
                case JEB -> patchJebUtils(cn, checkOnly);
                case IF -> patchIngredientFilter(cn, checkOnly);
                case SH -> patchScreenHelper(cn, checkOnly);
                case GEH -> patchGuiEventHandler(cn, checkOnly);
                case RTU -> patchRecipeTransferUtil(cn, checkOnly);
                default -> throw new IllegalStateException(cls);
            };
            if (done) {
                already++;
            } else if (checkOnly) {
                changed++;
            } else {
                Files.write(p, emitAndVerify(cn));
                changed++;
            }
        }
        System.out.println("MODE=" + mode + " ALREADY=" + already + " CHANGED=" + changed);
        if (checkOnly && changed > 0) System.exit(1);
    }

    static byte[] emitAndVerify(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] bytes = cw.toByteArray();
        ClassWriter sink = new ClassWriter(0);
        new ClassReader(bytes).accept(new CheckClassAdapter(sink, true), ClassReader.EXPAND_FRAMES);
        ClassNode vn = new ClassNode();
        new ClassReader(bytes).accept(vn, ClassReader.EXPAND_FRAMES);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : vn.methods) {
            try {
                analyzer.analyze(vn.name, mn);
            } catch (AnalyzerException ex) {
                throw new IllegalStateException("BasicVerifier failed for " + vn.name + "#" + mn.name + mn.desc + ": " + ex.getMessage(), ex);
            }
        }
        return bytes;
    }

    static FrameNode fnew(Object[] locals, Object[] stack) {
        return new FrameNode(Opcodes.F_NEW, locals.length, locals, stack.length, stack);
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) return mn;
        }
        return null;
    }

    static boolean hasMethod(ClassNode cn, String name) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name)) return true;
        }
        return false;
    }

    // 1. ProfilingExecutor: cap pool size & fix InterruptedException infinite loop
    static boolean patchProfilingExecutor(ClassNode cn, boolean checkOnly) {
        if (hasMethod(cn, "oalgo$calcPoolSize")) return true;
        MethodNode ctor = findMethod(cn, "<init>", "(Ljeresources/profiling/Profiler;)V");
        MethodNode await = findMethod(cn, "awaitTermination", "()V");
        if (ctor == null || await == null) {
            System.err.println("MISSING_METHOD: " + PE);
            System.exit(2);
        }
        // Find ILOAD 2; ICONST_2; IMUL before newFixedThreadPool
        AbstractInsnNode mulStart = null;
        AbstractInsnNode mulEnd = null;
        for (AbstractInsnNode ins = ctor.instructions.getFirst(); ins != null; ins = ins.getNext()) {
            if (ins instanceof MethodInsnNode mi && mi.owner.equals("java/util/concurrent/Executors")
                    && mi.name.equals("newFixedThreadPool")) {
                AbstractInsnNode imul = mi.getPrevious();
                AbstractInsnNode c2 = imul != null ? imul.getPrevious() : null;
                AbstractInsnNode ld2 = c2 != null ? c2.getPrevious() : null;
                if (imul != null && imul.getOpcode() == Opcodes.IMUL
                        && c2 != null && c2.getOpcode() == Opcodes.ICONST_2
                        && ld2 instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ILOAD) {
                    mulStart = ld2;
                    mulEnd = imul;
                }
                break;
            }
        }
        if (mulStart == null) {
            System.err.println("PATTERN_MISMATCH: " + PE + "#<init>");
            System.exit(2);
        }
        if (checkOnly) return false;

        // private static int oalgo$calcPoolSize(int procs) { return Math.max(1, Math.min(4, procs - 1)); }
        MethodNode calc = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$calcPoolSize", "(I)I", null, null);
        calc.instructions.add(new InsnNode(Opcodes.ICONST_1));
        calc.instructions.add(new InsnNode(Opcodes.ICONST_4));
        calc.instructions.add(new VarInsnNode(Opcodes.ILOAD, 0));
        calc.instructions.add(new InsnNode(Opcodes.ICONST_1));
        calc.instructions.add(new InsnNode(Opcodes.ISUB));
        calc.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
        calc.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
        calc.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(calc);

        int procSlot = ((VarInsnNode) mulStart).var;
        InsnList call = new InsnList();
        call.add(new VarInsnNode(Opcodes.ILOAD, procSlot));
        call.add(new MethodInsnNode(Opcodes.INVOKESTATIC, PE, "oalgo$calcPoolSize", "(I)I", false));
        ctor.instructions.insertBefore(mulStart, call);
        AbstractInsnNode cur = mulStart;
        while (true) {
            AbstractInsnNode next = cur.getNext();
            ctor.instructions.remove(cur);
            if (cur == mulEnd) break;
            cur = next;
        }

        // Replace awaitTermination() with clean interrupt handling
        await.instructions.clear();
        await.tryCatchBlocks.clear();
        if (await.localVariables != null) await.localVariables.clear();
        InsnList il = await.instructions;
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();
        LabelNode lDone = new LabelNode();
        await.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, "java/lang/InterruptedException"));

        il.add(lTryStart);
        il.add(fnew(new Object[]{PE}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, PE, "executor", "Ljava/util/concurrent/ExecutorService;"));
        il.add(new LdcInsnNode(10L));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/util/concurrent/TimeUnit", "SECONDS", "Ljava/util/concurrent/TimeUnit;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/concurrent/ExecutorService",
            "awaitTermination", "(JLjava/util/concurrent/TimeUnit;)Z", true));
        il.add(lTryEnd);
        il.add(new JumpInsnNode(Opcodes.IFEQ, lTryStart));
        il.add(new JumpInsnNode(Opcodes.GOTO, lDone));

        il.add(lCatch);
        il.add(fnew(new Object[]{PE}, new Object[]{"java/lang/InterruptedException"}));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Thread", "currentThread", "()Ljava/lang/Thread;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Thread", "interrupt", "()V", false));

        il.add(lDone);
        il.add(fnew(new Object[]{PE}, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));
        return false;
    }

    // 2a. DungeonTooltip#onRichTooltip
    static boolean patchDungeonTooltip(ClassNode cn, boolean checkOnly) {
        if (hasMethod(cn, "oalgo$safeTooltip")) return true;
        MethodNode mn = findMethod(cn, "onRichTooltip",
            "(Lmezz/jei/api/gui/ingredient/IRecipeSlotView;Lmezz/jei/api/gui/builder/ITooltipBuilder;)V");
        if (mn == null) {
            System.err.println("MISSING_METHOD: " + DT + "#onRichTooltip");
            System.exit(2);
        }
        if (checkOnly) return false;

        mn.instructions.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        InsnList il = mn.instructions;
        LabelNode lRet = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "mezz/jei/api/gui/ingredient/IRecipeSlotView", "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "mezz/jei/api/gui/ingredient/IRecipeSlotView",
            "getDisplayedIngredient", "()Ljava/util/Optional;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "mezz/jei/api/ingredients/ITypedIngredient"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "mezz/jei/api/ingredients/ITypedIngredient",
            "getIngredient", "()Ljava/lang/Object;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/world/item/ItemStack"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, DT, "entry", "Ljeresources/entry/DungeonEntry;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/ItemStack"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "jeresources/entry/DungeonEntry",
            "getChestDrop", "(Lnet/minecraft/world/item/ItemStack;)Ljeresources/api/drop/LootDrop;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "jeresources/api/drop/LootDrop",
            "toStringTextComponent", "()Lnet/minecraft/network/chat/Component;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "mezz/jei/api/gui/builder/ITooltipBuilder",
            "add", "(Lnet/minecraft/network/chat/FormattedText;)V", true));
        il.add(lRet);
        il.add(fnew(new Object[]{DT, "mezz/jei/api/gui/ingredient/IRecipeSlotView", "mezz/jei/api/gui/builder/ITooltipBuilder"}, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));

        addMarker(cn, "oalgo$safeTooltip");
        return false;
    }

    // 2b. MobTooltip#onRichTooltip
    static boolean patchMobTooltip(ClassNode cn, boolean checkOnly) {
        if (hasMethod(cn, "oalgo$safeTooltip")) return true;
        MethodNode mn = findMethod(cn, "onRichTooltip",
            "(Lmezz/jei/api/gui/ingredient/IRecipeSlotView;Lmezz/jei/api/gui/builder/ITooltipBuilder;)V");
        if (mn == null) {
            System.err.println("MISSING_METHOD: " + MT + "#onRichTooltip");
            System.exit(2);
        }
        if (checkOnly) return false;

        // private static LootDrop oalgo$getDrop(List drops, String name)
        MethodNode gd = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$getDrop", "(Ljava/util/List;Ljava/lang/String;)Ljeresources/api/drop/LootDrop;", null, null);
        InsnList gi = gd.instructions;
        LabelNode gTryS = new LabelNode(), gTryE = new LabelNode(), gCatch = new LabelNode(), gNull = new LabelNode();
        gd.tryCatchBlocks.add(new TryCatchBlockNode(gTryS, gTryE, gCatch, "java/lang/NumberFormatException"));
        gi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        gi.add(new JumpInsnNode(Opcodes.IFNULL, gNull));
        gi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        gi.add(new JumpInsnNode(Opcodes.IFNULL, gNull));
        gi.add(gTryS);
        gi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        gi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Integer", "parseInt", "(Ljava/lang/String;)I", false));
        gi.add(new VarInsnNode(Opcodes.ISTORE, 2));
        gi.add(gTryE);
        gi.add(new VarInsnNode(Opcodes.ILOAD, 2));
        gi.add(new JumpInsnNode(Opcodes.IFLT, gNull));
        gi.add(new VarInsnNode(Opcodes.ILOAD, 2));
        gi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        gi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        gi.add(new JumpInsnNode(Opcodes.IF_ICMPGE, gNull));
        gi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        gi.add(new VarInsnNode(Opcodes.ILOAD, 2));
        gi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        gi.add(new TypeInsnNode(Opcodes.CHECKCAST, "jeresources/api/drop/LootDrop"));
        gi.add(new InsnNode(Opcodes.ARETURN));
        gi.add(gCatch);
        gi.add(fnew(new Object[]{"java/util/List", "java/lang/String"}, new Object[]{"java/lang/NumberFormatException"}));
        gi.add(new InsnNode(Opcodes.POP));
        gi.add(gNull);
        gi.add(fnew(new Object[]{"java/util/List", "java/lang/String"}, new Object[]{}));
        gi.add(new InsnNode(Opcodes.ACONST_NULL));
        gi.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(gd);

        mn.instructions.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        InsnList il = mn.instructions;
        LabelNode lRet = new LabelNode();
        LabelNode lAfterDrop = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "mezz/jei/api/gui/ingredient/IRecipeSlotView", "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "mezz/jei/api/gui/ingredient/IRecipeSlotView",
            "getDisplayedIngredient", "()Ljava/util/Optional;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, MT, "entry", "Ljeresources/entry/MobEntry;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "jeresources/entry/MobEntry", "getDrops", "()Ljava/util/List;", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "mezz/jei/api/gui/ingredient/IRecipeSlotView",
            "getSlotName", "()Ljava/util/Optional;", true));
        il.add(new LdcInsnNode("0"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "orElse", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/String"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MT, "oalgo$getDrop",
            "(Ljava/util/List;Ljava/lang/String;)Ljeresources/api/drop/LootDrop;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lAfterDrop));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "jeresources/api/drop/LootDrop",
            "toStringTextComponent", "()Lnet/minecraft/network/chat/Component;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "mezz/jei/api/gui/builder/ITooltipBuilder",
            "add", "(Lnet/minecraft/network/chat/FormattedText;)V", true));
        il.add(lAfterDrop);
        il.add(fnew(new Object[]{MT, "mezz/jei/api/gui/ingredient/IRecipeSlotView",
            "mezz/jei/api/gui/builder/ITooltipBuilder", "java/util/Optional", "jeresources/api/drop/LootDrop"}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "mezz/jei/api/ingredients/ITypedIngredient"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "mezz/jei/api/ingredients/ITypedIngredient",
            "getIngredient", "()Ljava/lang/Object;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/world/item/ItemStack"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/ItemStack"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MT, "getToolTip",
            "(Lnet/minecraft/world/item/ItemStack;)Ljava/util/List;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "mezz/jei/api/gui/builder/ITooltipBuilder",
            "addAll", "(Ljava/util/Collection;)V", true));
        il.add(lRet);
        il.add(fnew(new Object[]{MT, "mezz/jei/api/gui/ingredient/IRecipeSlotView", "mezz/jei/api/gui/builder/ITooltipBuilder"}, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));

        addMarker(cn, "oalgo$safeTooltip");
        return false;
    }

    // 2c. PlantTooltip#onRichTooltip
    static boolean patchPlantTooltip(ClassNode cn, boolean checkOnly) {
        if (hasMethod(cn, "oalgo$safeTooltip")) return true;
        MethodNode mn = findMethod(cn, "onRichTooltip",
            "(Lmezz/jei/api/gui/ingredient/IRecipeSlotView;Lmezz/jei/api/gui/builder/ITooltipBuilder;)V");
        if (mn == null) {
            System.err.println("MISSING_METHOD: " + PT + "#onRichTooltip");
            System.exit(2);
        }
        if (checkOnly) return false;

        mn.instructions.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        InsnList il = mn.instructions;
        LabelNode lRet = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "mezz/jei/api/gui/ingredient/IRecipeSlotView", "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "mezz/jei/api/gui/ingredient/IRecipeSlotView",
            "getRole", "()Lmezz/jei/api/recipe/RecipeIngredientRole;", true));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "mezz/jei/api/recipe/RecipeIngredientRole",
            "INPUT", "Lmezz/jei/api/recipe/RecipeIngredientRole;"));
        il.add(new JumpInsnNode(Opcodes.IF_ACMPEQ, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "mezz/jei/api/gui/ingredient/IRecipeSlotView",
            "getDisplayedIngredient", "()Ljava/util/Optional;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "mezz/jei/api/ingredients/ITypedIngredient"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "mezz/jei/api/ingredients/ITypedIngredient",
            "getIngredient", "()Ljava/lang/Object;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/world/item/ItemStack"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/ItemStack"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PT, "getChanceString",
            "(Lnet/minecraft/world/item/ItemStack;)Lnet/minecraft/network/chat/Component;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "mezz/jei/api/gui/builder/ITooltipBuilder",
            "add", "(Lnet/minecraft/network/chat/FormattedText;)V", true));
        il.add(lRet);
        il.add(fnew(new Object[]{PT, "mezz/jei/api/gui/ingredient/IRecipeSlotView", "mezz/jei/api/gui/builder/ITooltipBuilder"}, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));

        addMarker(cn, "oalgo$safeTooltip");
        return false;
    }

    // 2d. WorldGenTooltip#onRichTooltip
    static boolean patchWorldGenTooltip(ClassNode cn, boolean checkOnly) {
        if (hasMethod(cn, "oalgo$safeTooltip")) return true;
        MethodNode mn = findMethod(cn, "onRichTooltip",
            "(Lmezz/jei/api/gui/ingredient/IRecipeSlotView;Lmezz/jei/api/gui/builder/ITooltipBuilder;)V");
        if (mn == null) {
            System.err.println("MISSING_METHOD: " + WT + "#onRichTooltip");
            System.exit(2);
        }
        if (checkOnly) return false;

        mn.instructions.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        InsnList il = mn.instructions;
        LabelNode lRet = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "mezz/jei/api/gui/ingredient/IRecipeSlotView", "isEmpty", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFNE, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "mezz/jei/api/gui/ingredient/IRecipeSlotView",
            "getDisplayedIngredient", "()Ljava/util/Optional;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "mezz/jei/api/ingredients/ITypedIngredient"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "mezz/jei/api/ingredients/ITypedIngredient",
            "getIngredient", "()Ljava/lang/Object;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/world/item/ItemStack"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "mezz/jei/api/gui/ingredient/IRecipeSlotView",
            "getSlotName", "()Ljava/util/Optional;", true));
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "orElse", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/String"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/ItemStack"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, WT, "getItemStackTooltip",
            "(Ljava/lang/String;Lnet/minecraft/world/item/ItemStack;)Ljava/util/List;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "mezz/jei/api/gui/builder/ITooltipBuilder",
            "addAll", "(Ljava/util/Collection;)V", true));
        il.add(lRet);
        il.add(fnew(new Object[]{WT, "mezz/jei/api/gui/ingredient/IRecipeSlotView", "mezz/jei/api/gui/builder/ITooltipBuilder"}, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));

        addMarker(cn, "oalgo$safeTooltip");
        return false;
    }

    static void addMarker(ClassNode cn, String name) {
        MethodNode m = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, name, "()V", null, null);
        m.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(m);
    }

    // 3. MobHelper#getExpandedName: remove String.format calls
    static boolean patchMobHelper(ClassNode cn, boolean checkOnly) {
        if (hasMethod(cn, "oalgo$noFormat")) return true;
        MethodNode mn = findMethod(cn, "getExpandedName", "(Lnet/minecraft/world/entity/LivingEntity;)Ljava/lang/String;");
        if (mn == null) {
            System.err.println("MISSING_METHOD: " + MH + "#getExpandedName");
            System.exit(2);
        }
        if (checkOnly) return false;

        mn.instructions.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        InsnList il = mn.instructions;
        LabelNode lNotSheep = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/LivingEntity",
            "getName", "()Lnet/minecraft/network/chat/Component;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/network/chat/Component",
            "getString", "()Ljava/lang/String;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/world/entity/animal/sheep/Sheep"));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lNotSheep));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/entity/animal/sheep/Sheep"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/animal/sheep/Sheep",
            "getColor", "()Lnet/minecraft/world/item/DyeColor;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/DyeColor",
            "getName", "()Ljava/lang/String;", false));
        il.add(new InvokeDynamicInsnNode("makeConcatWithConstants", "(Ljava/lang/String;)Ljava/lang/String;",
            new Handle(Opcodes.H_INVOKESTATIC, "java/lang/invoke/StringConcatFactory", "makeConcatWithConstants",
                "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;Ljava/lang/String;[Ljava/lang/Object;)Ljava/lang/invoke/CallSite;",
                false),
            "color.minecraft.\u0001"));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "jeresources/util/TranslationHelper",
            "translateAndFormat", "(Ljava/lang/String;[Ljava/lang/Object;)Ljava/lang/String;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InvokeDynamicInsnNode("makeConcatWithConstants", "(Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;",
            new Handle(Opcodes.H_INVOKESTATIC, "java/lang/invoke/StringConcatFactory", "makeConcatWithConstants",
                "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;Ljava/lang/String;[Ljava/lang/Object;)Ljava/lang/invoke/CallSite;",
                false),
            "\u0001 (\u0001)"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(lNotSheep);
        il.add(fnew(new Object[]{"net/minecraft/world/entity/LivingEntity", "java/lang/String"}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "org/apache/commons/lang3/StringUtils",
            "capitalize", "(Ljava/lang/String;)Ljava/lang/String;", false));
        il.add(new InsnNode(Opcodes.ARETURN));
        addMarker(cn, "oalgo$noFormat");
        return false;
    }

    // 4. LootDrop#getTooltipText(boolean): replace stream/collect with direct ArrayList loop
    static boolean patchLootDrop(ClassNode cn, boolean checkOnly) {
        if (hasMethod(cn, "oalgo$noStreamTooltip")) return true;
        MethodNode mn = findMethod(cn, "getTooltipText", "(Z)Ljava/util/List;");
        if (mn == null) {
            System.err.println("MISSING_METHOD: " + LD + "#getTooltipText(Z)");
            System.exit(2);
        }
        if (checkOnly) return false;

        mn.instructions.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        InsnList il = mn.instructions;
        LabelNode lLoop = new LabelNode();
        LabelNode lDone = new LabelNode();
        LabelNode lRet = new LabelNode();

        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, LD, "conditionals", "Ljava/util/Set;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "size", "()I", true));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, LD, "conditionals", "Ljava/util/Set;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));

        Object[] locs = new Object[]{LD, Opcodes.INTEGER, "java/util/ArrayList", "java/util/Iterator"};
        il.add(lLoop);
        il.add(fnew(locs, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "jeresources/api/conditionals/Conditional"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "jeresources/api/conditionals/Conditional",
            "toStringTextComponent", "()Lnet/minecraft/network/chat/Component;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        il.add(lDone);
        il.add(fnew(locs, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "jeresources/api/conditionals/Conditional",
            "burning", "Ljeresources/api/conditionals/Conditional;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "jeresources/api/conditionals/Conditional",
            "toStringTextComponent", "()Lnet/minecraft/network/chat/Component;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(Opcodes.POP));

        il.add(lRet);
        il.add(fnew(locs, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new InsnNode(Opcodes.ARETURN));
        addMarker(cn, "oalgo$noStreamTooltip");
        return false;
    }

    // 5. JEB JEIUtils#drawMobNameAndEntity: replace per-frame replaceAll(":[^:]*$", "")
    static boolean patchJebUtils(ClassNode cn, boolean checkOnly) {
        if (hasMethod(cn, "oalgo$stripLastColon")) return true;
        MethodNode mn = findMethod(cn, "drawMobNameAndEntity",
            "(Lnet/minecraft/world/entity/EntityType;Lnet/minecraft/client/gui/GuiGraphicsExtractor;DLnet/minecraft/world/item/crafting/Recipe;IIZI)V");
        if (mn == null) {
            System.err.println("MISSING_METHOD: " + JEB + "#drawMobNameAndEntity");
            System.exit(2);
        }
        MethodInsnNode call = null;
        for (AbstractInsnNode ins = mn.instructions.getFirst(); ins != null; ins = ins.getNext()) {
            if (ins instanceof MethodInsnNode mi && mi.owner.equals("java/lang/String")
                    && mi.name.equals("replaceAll")
                    && ins.getPrevious() instanceof LdcInsnNode l2 && "".equals(l2.cst)
                    && l2.getPrevious() instanceof LdcInsnNode l1 && ":[^:]*$".equals(l1.cst)) {
                call = mi;
                break;
            }
        }
        if (call == null) {
            System.err.println("PATTERN_MISMATCH: " + JEB + "#drawMobNameAndEntity replaceAll");
            System.exit(2);
        }
        if (checkOnly) return false;

        MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$stripLastColon", "(Ljava/lang/String;)Ljava/lang/String;", null, null);
        InsnList hi = helper.instructions;
        LabelNode lRet = new LabelNode();
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new IntInsnNode(Opcodes.BIPUSH, ':'));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "lastIndexOf", "(I)I", false));
        hi.add(new VarInsnNode(Opcodes.ISTORE, 1));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 1));
        hi.add(new JumpInsnNode(Opcodes.IFLT, lRet));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new InsnNode(Opcodes.ICONST_0));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 1));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "substring", "(II)Ljava/lang/String;", false));
        hi.add(new InsnNode(Opcodes.ARETURN));
        hi.add(lRet);
        hi.add(fnew(new Object[]{"java/lang/String", Opcodes.INTEGER}, new Object[]{}));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(helper);

        AbstractInsnNode l2 = call.getPrevious();
        AbstractInsnNode l1 = l2.getPrevious();
        mn.instructions.remove(l1);
        mn.instructions.remove(l2);
        mn.instructions.set(call, new MethodInsnNode(Opcodes.INVOKESTATIC, JEB,
            "oalgo$stripLastColon", "(Ljava/lang/String;)Ljava/lang/String;", false));
        return false;
    }

    // 6. IngredientFilter#getIngredientListUncached: replace parallelStream() with stream()
    static boolean patchIngredientFilter(ClassNode cn, boolean checkOnly) {
        if (hasMethod(cn, "oalgo$seqFilter")) return true;
        MethodNode mn = findMethod(cn, "getIngredientListUncached", "(Ljava/lang/String;)Ljava/util/stream/Stream;");
        if (mn == null) {
            System.err.println("MISSING_METHOD: " + IF + "#getIngredientListUncached");
            System.exit(2);
        }
        int hits = 0;
        for (AbstractInsnNode ins = mn.instructions.getFirst(); ins != null; ins = ins.getNext()) {
            if (ins instanceof MethodInsnNode mi && mi.owner.equals("java/util/Collection")
                    && mi.name.equals("parallelStream") && mi.desc.equals("()Ljava/util/stream/Stream;")) {
                hits++;
                if (!checkOnly) mi.name = "stream";
            }
        }
        if (hits == 0) {
            System.err.println("PATTERN_MISMATCH: " + IF + "#getIngredientListUncached parallelStream");
            System.exit(2);
        }
        if (checkOnly) return false;
        addMarker(cn, "oalgo$seqFilter");
        return false;
    }

    // 7. ScreenHelper: cache sorted IScreenHandler list per Screen Class<?>
    static boolean patchScreenHelper(ClassNode cn, boolean checkOnly) {
        for (FieldNode fn : cn.fields) {
            if (fn.name.equals("oalgo$cachedScreenHandlers")) return true;
        }
        MethodNode mn = findMethod(cn, "getActiveScreenHandlerStream",
            "(Lnet/minecraft/client/gui/screens/Screen;)Ljava/util/stream/Stream;");
        MethodNode init = findMethod(cn, "<init>",
            "(Lmezz/jei/common/ingredients/ITypedIngredientFactory;Ljava/util/List;Lmezz/jei/library/gui/GuiContainerHandlers;Lmezz/jei/common/collect/ListMultiMap;Ljava/util/Map;)V");
        if (mn == null || init == null) {
            System.err.println("MISSING_METHOD: " + SH);
            System.exit(2);
        }
        if (checkOnly) return false;

        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL,
            "oalgo$cachedScreenHandlers", "Ljava/util/concurrent/ConcurrentHashMap;", null, null));

        // Initialize in <init> right before RETURN
        for (AbstractInsnNode ins = init.instructions.getFirst(); ins != null; ins = ins.getNext()) {
            if (ins.getOpcode() == Opcodes.RETURN) {
                InsnList set = new InsnList();
                set.add(new VarInsnNode(Opcodes.ALOAD, 0));
                set.add(new TypeInsnNode(Opcodes.NEW, "java/util/concurrent/ConcurrentHashMap"));
                set.add(new InsnNode(Opcodes.DUP));
                set.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/concurrent/ConcurrentHashMap", "<init>", "()V", false));
                set.add(new FieldInsnNode(Opcodes.PUTFIELD, SH, "oalgo$cachedScreenHandlers", "Ljava/util/concurrent/ConcurrentHashMap;"));
                init.instructions.insertBefore(ins, set);
                break;
            }
        }

        // Helper: private List oalgo$computeScreenHandlers(Class cls)
        MethodNode comp = new MethodNode(Opcodes.ACC_PRIVATE, "oalgo$computeScreenHandlers",
            "(Ljava/lang/Class;)Ljava/util/List;", null, null);
        InsnList ci = comp.instructions;
        LabelNode lLoop = new LabelNode();
        LabelNode lNext = new LabelNode();
        LabelNode lLoopEnd = new LabelNode();
        LabelNode lOne = new LabelNode();
        LabelNode lEmpty = new LabelNode();
        LabelNode lOutLoop = new LabelNode();
        LabelNode lOutDone = new LabelNode();

        // list of matching Map.Entry<Class, IScreenHandler>
        ci.add(new InsnNode(Opcodes.ACONST_NULL));
        ci.add(new VarInsnNode(Opcodes.ASTORE, 2)); // ArrayList<Map.Entry> matches
        ci.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ci.add(new FieldInsnNode(Opcodes.GETFIELD, SH, "guiScreenHandlers", "Ljava/util/Map;"));
        ci.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "entrySet", "()Ljava/util/Set;", true));
        ci.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
        ci.add(new VarInsnNode(Opcodes.ASTORE, 3));

        Object[] cLocs = new Object[]{SH, "java/lang/Class", "java/util/ArrayList", "java/util/Iterator"};
        ci.add(lLoop);
        ci.add(fnew(cLocs, new Object[]{}));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ci.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        ci.add(new JumpInsnNode(Opcodes.IFEQ, lLoopEnd));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ci.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        ci.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Map$Entry"));
        ci.add(new VarInsnNode(Opcodes.ASTORE, 4));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ci.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getKey", "()Ljava/lang/Object;", true));
        ci.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Class"));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ci.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Class", "isAssignableFrom", "(Ljava/lang/Class;)Z", false));
        ci.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
        LabelNode lHasList = new LabelNode();
        ci.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ci.add(new JumpInsnNode(Opcodes.IFNONNULL, lHasList));
        ci.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        ci.add(new InsnNode(Opcodes.DUP));
        ci.add(new InsnNode(Opcodes.ICONST_4));
        ci.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
        ci.add(new VarInsnNode(Opcodes.ASTORE, 2));
        ci.add(lHasList);
        ci.add(fnew(new Object[]{SH, "java/lang/Class", "java/util/ArrayList", "java/util/Iterator", "java/util/Map$Entry"}, new Object[]{}));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ci.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        ci.add(new InsnNode(Opcodes.POP));
        ci.add(lNext);
        ci.add(fnew(cLocs, new Object[]{}));
        ci.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        ci.add(lLoopEnd);
        ci.add(fnew(cLocs, new Object[]{}));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ci.add(new JumpInsnNode(Opcodes.IFNULL, lEmpty));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ci.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "size", "()I", false));
        ci.add(new InsnNode(Opcodes.ICONST_1));
        ci.add(new JumpInsnNode(Opcodes.IF_ICMPEQ, lOne));

        // sort by getClassDistance(cls, entry.getKey())
        ci.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ci.add(new InvokeDynamicInsnNode("applyAsInt", "(Ljava/lang/Class;)Ljava/util/function/ToIntFunction;",
            new Handle(Opcodes.H_INVOKESTATIC, "java/lang/invoke/LambdaMetafactory", "metafactory",
                "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;Ljava/lang/invoke/MethodType;)Ljava/lang/invoke/CallSite;",
                false),
            Type.getType("(Ljava/lang/Object;)I"),
            new Handle(Opcodes.H_INVOKESTATIC, SH, "lambda$getActiveScreenHandlerStream$1",
                "(Ljava/lang/Class;Ljava/util/Map$Entry;)I", false),
            Type.getType("(Ljava/util/Map$Entry;)I")));
        ci.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Comparator", "comparingInt",
            "(Ljava/util/function/ToIntFunction;)Ljava/util/Comparator;", true));
        ci.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "sort", "(Ljava/util/Comparator;)V", false));

        ci.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        ci.add(new InsnNode(Opcodes.DUP));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ci.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "size", "()I", false));
        ci.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
        ci.add(new VarInsnNode(Opcodes.ASTORE, 4));
        ci.add(new InsnNode(Opcodes.ICONST_0));
        ci.add(new VarInsnNode(Opcodes.ISTORE, 5));
        Object[] outLocs = new Object[]{SH, "java/lang/Class", "java/util/ArrayList", "java/util/Iterator", "java/util/ArrayList", Opcodes.INTEGER};
        ci.add(lOutLoop);
        ci.add(fnew(outLocs, new Object[]{}));
        ci.add(new VarInsnNode(Opcodes.ILOAD, 5));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ci.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "size", "()I", false));
        ci.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lOutDone));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ci.add(new VarInsnNode(Opcodes.ILOAD, 5));
        ci.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "get", "(I)Ljava/lang/Object;", false));
        ci.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Map$Entry"));
        ci.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getValue", "()Ljava/lang/Object;", true));
        ci.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        ci.add(new InsnNode(Opcodes.POP));
        ci.add(new IincInsnNode(5, 1));
        ci.add(new JumpInsnNode(Opcodes.GOTO, lOutLoop));
        ci.add(lOutDone);
        ci.add(fnew(outLocs, new Object[]{}));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ci.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/List", "copyOf", "(Ljava/util/Collection;)Ljava/util/List;", true));
        ci.add(new InsnNode(Opcodes.ARETURN));

        ci.add(lOne);
        ci.add(fnew(cLocs, new Object[]{}));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ci.add(new InsnNode(Opcodes.ICONST_0));
        ci.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "get", "(I)Ljava/lang/Object;", false));
        ci.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/Map$Entry"));
        ci.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map$Entry", "getValue", "()Ljava/lang/Object;", true));
        ci.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/List", "of", "(Ljava/lang/Object;)Ljava/util/List;", true));
        ci.add(new InsnNode(Opcodes.ARETURN));

        ci.add(lEmpty);
        ci.add(fnew(cLocs, new Object[]{}));
        ci.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/List", "of", "()Ljava/util/List;", true));
        ci.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(comp);

        // Replace getActiveScreenHandlerStream body with cache lookup
        mn.instructions.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        InsnList il = mn.instructions;
        LabelNode lHit = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Object", "getClass", "()Ljava/lang/Class;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, SH, "oalgo$cachedScreenHandlers", "Ljava/util/concurrent/ConcurrentHashMap;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap",
            "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/List"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lHit));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, SH, "oalgo$computeScreenHandlers", "(Ljava/lang/Class;)Ljava/util/List;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, SH, "oalgo$cachedScreenHandlers", "Ljava/util/concurrent/ConcurrentHashMap;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/concurrent/ConcurrentHashMap",
            "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false));
        il.add(new InsnNode(Opcodes.POP));
        il.add(lHit);
        il.add(fnew(new Object[]{SH, "net/minecraft/client/gui/screens/Screen", "java/lang/Class", "java/util/List"}, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "stream", "()Ljava/util/stream/Stream;", true));
        il.add(new InsnNode(Opcodes.ARETURN));
        return false;
    }

    // 8. GuiEventHandler#drawPostForeground: zero-alloc indexed loop instead of inputLayers.stream().anyMatch(...)
    static boolean patchGuiEventHandler(ClassNode cn, boolean checkOnly) {
        if (hasMethod(cn, "oalgo$anyLayerMouseOver")) return true;
        MethodNode mn = findMethod(cn, "drawPostForeground",
            "(Lnet/minecraft/client/gui/screens/Screen;Lmezz/jei/api/gui/handlers/IGuiProperties;Lnet/minecraft/client/gui/GuiGraphicsExtractor;)V");
        if (mn == null) {
            System.err.println("MISSING_METHOD: " + GEH + "#drawPostForeground");
            System.exit(2);
        }
        AbstractInsnNode start = null;
        AbstractInsnNode end = null;
        for (AbstractInsnNode ins = mn.instructions.getFirst(); ins != null; ins = ins.getNext()) {
            if (start == null && ins instanceof FieldInsnNode fi && fi.owner.equals(GEH) && fi.name.equals("inputLayers")
                    && ins.getNext() instanceof MethodInsnNode mi && mi.name.equals("stream")) {
                start = mi;
            } else if (start != null && ins instanceof MethodInsnNode mi && mi.name.equals("anyMatch")) {
                end = ins;
                break;
            }
        }
        if (start == null || end == null) {
            System.err.println("PATTERN_MISMATCH: " + GEH + "#drawPostForeground inputLayers.stream().anyMatch");
            System.exit(2);
        }
        if (checkOnly) return false;

        MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$anyLayerMouseOver", "(Ljava/util/List;II)Z", null, null);
        InsnList hi = helper.instructions;
        LabelNode lLoop = new LabelNode();
        LabelNode lFalse = new LabelNode();
        hi.add(new InsnNode(Opcodes.ICONST_0));
        hi.add(new VarInsnNode(Opcodes.ISTORE, 3));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        hi.add(new VarInsnNode(Opcodes.ISTORE, 4));
        Object[] hLocs = new Object[]{"java/util/List", Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER};
        hi.add(lLoop);
        hi.add(fnew(hLocs, new Object[]{}));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 3));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 4));
        hi.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lFalse));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 3));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        hi.add(new TypeInsnNode(Opcodes.CHECKCAST, "mezz/jei/common/input/IGuiInputLayer"));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 1));
        hi.add(new InsnNode(Opcodes.I2D));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 2));
        hi.add(new InsnNode(Opcodes.I2D));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "mezz/jei/common/input/IGuiInputLayer", "isMouseOver", "(DD)Z", true));
        LabelNode lNext = new LabelNode();
        hi.add(new JumpInsnNode(Opcodes.IFEQ, lNext));
        hi.add(new InsnNode(Opcodes.ICONST_1));
        hi.add(new InsnNode(Opcodes.IRETURN));
        hi.add(lNext);
        hi.add(fnew(hLocs, new Object[]{}));
        hi.add(new IincInsnNode(3, 1));
        hi.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        hi.add(lFalse);
        hi.add(fnew(hLocs, new Object[]{}));
        hi.add(new InsnNode(Opcodes.ICONST_0));
        hi.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(helper);

        // Replace `stream(); iload 4; iload 5; indy; anyMatch()` -> `iload 4; iload 5; invokestatic oalgo$anyLayerMouseOver`
        InsnList rep = new InsnList();
        rep.add(new VarInsnNode(Opcodes.ILOAD, 4));
        rep.add(new VarInsnNode(Opcodes.ILOAD, 5));
        rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, GEH, "oalgo$anyLayerMouseOver", "(Ljava/util/List;II)Z", false));
        mn.instructions.insertBefore(start, rep);
        AbstractInsnNode cur = start;
        while (true) {
            AbstractInsnNode next = cur.getNext();
            mn.instructions.remove(cur);
            if (cur == end) break;
            cur = next;
        }
        return false;
    }

    // 9. RecipeTransferUtil#validateSlots: replace all 8 streams + Integer[] boxing with IntOpenHashSet loops
    static boolean patchRecipeTransferUtil(ClassNode cn, boolean checkOnly) {
        if (hasMethod(cn, "oalgo$fastValidateSlots")) return true;
        MethodNode mn = findMethod(cn, "validateSlots",
            "(Lnet/minecraft/world/entity/player/Player;Ljava/util/Collection;Ljava/util/Collection;Ljava/util/Collection;)Z");
        if (mn == null) {
            System.err.println("MISSING_METHOD: " + RTU + "#validateSlots");
            System.exit(2);
        }
        if (checkOnly) return false;

        mn.instructions.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        InsnList il = mn.instructions;
        // locals:
        // 0: Player, 1: Collection<TransferOperation>, 2: Collection<Slot> crafting, 3: Collection<Slot> inventory
        // 4: AbstractContainerMenu, 5: Iterator, 6: TransferOperation / Slot, 7: ArrayList<Integer> errs
        // 8: IntOpenHashSet invIds, 9: IntOpenHashSet craftIds, 10: int id1, 11: int id2
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/entity/player/Player",
            "containerMenu", "Lnet/minecraft/world/inventory/AbstractContainerMenu;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));

        // Pass 1: invalid slot IDs in transferOperations
        il.add(new InsnNode(Opcodes.ACONST_NULL));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7)); // ArrayList<Integer> invalidIds (lazy)
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        LabelNode p1Loop = new LabelNode(), p1End = new LabelNode(), p1CheckCraft = new LabelNode();
        Object[] p1Locs = new Object[]{
            "net/minecraft/world/entity/player/Player", "java/util/Collection", "java/util/Collection", "java/util/Collection",
            "net/minecraft/world/inventory/AbstractContainerMenu", "java/util/Iterator", Opcodes.TOP, "java/util/ArrayList"
        };
        il.add(p1Loop);
        il.add(fnew(p1Locs, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        il.add(new JumpInsnNode(Opcodes.IFEQ, p1End));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "mezz/jei/common/transfer/TransferOperation"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "mezz/jei/common/transfer/TransferOperation", "inventorySlotId", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 10));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, RTU, "isValidSlotId",
            "(Lnet/minecraft/world/inventory/AbstractContainerMenu;I)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, p1CheckCraft));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, RTU, "oalgo$addUnique",
            "(Ljava/util/ArrayList;I)Ljava/util/ArrayList;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));
        il.add(p1CheckCraft);
        Object[] p1OpLocs = new Object[]{
            "net/minecraft/world/entity/player/Player", "java/util/Collection", "java/util/Collection", "java/util/Collection",
            "net/minecraft/world/inventory/AbstractContainerMenu", "java/util/Iterator",
            "mezz/jei/common/transfer/TransferOperation", "java/util/ArrayList",
            Opcodes.TOP, Opcodes.TOP, Opcodes.INTEGER
        };
        il.add(fnew(p1OpLocs, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "mezz/jei/common/transfer/TransferOperation", "craftingSlotId", "()I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 11));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, RTU, "isValidSlotId",
            "(Lnet/minecraft/world/inventory/AbstractContainerMenu;I)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, p1Loop));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, RTU, "oalgo$addUnique",
            "(Ljava/util/ArrayList;I)Ljava/util/ArrayList;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));
        il.add(new JumpInsnNode(Opcodes.GOTO, p1Loop));

        il.add(p1End);
        il.add(fnew(p1Locs, new Object[]{}));
        LabelNode p1Ok = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new JumpInsnNode(Opcodes.IFNULL, p1Ok));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, RTU, "LOGGER", "Lorg/apache/logging/log4j/Logger;"));
        il.add(new LdcInsnNode("Transfer request has invalid slot ids in its transfer operations: {}"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "mezz/jei/common/util/StringUtil",
            "intsToString", "(Ljava/util/Collection;)Ljava/lang/String;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "org/apache/logging/log4j/Logger",
            "error", "(Ljava/lang/String;Ljava/lang/Object;)V", true));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));

        // Build IntOpenHashSet invIds (8), craftIds (9), also check fake slots + overlap in same pass!
        il.add(p1Ok);
        il.add(fnew(p1Locs, new Object[]{}));
        il.add(new TypeInsnNode(Opcodes.NEW, "it/unimi/dsi/fastutil/ints/IntOpenHashSet"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "size", "()I", true));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "it/unimi/dsi/fastutil/ints/IntOpenHashSet", "<init>", "(I)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));
        il.add(new TypeInsnNode(Opcodes.NEW, "it/unimi/dsi/fastutil/ints/IntOpenHashSet"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "size", "()I", true));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "it/unimi/dsi/fastutil/ints/IntOpenHashSet", "<init>", "(I)V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 9));

        // Fill invIds from inventorySlots (3)
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, RTU, "oalgo$fillSlotIds",
            "(Ljava/util/Collection;Lit/unimi/dsi/fastutil/ints/IntOpenHashSet;)V", false));
        // Fill craftIds from craftingSlots (2)
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, RTU, "oalgo$fillSlotIds",
            "(Ljava/util/Collection;Lit/unimi/dsi/fastutil/ints/IntOpenHashSet;)V", false));

        // Delegate passes 2-5 to clean static helper oalgo$checkSlotMembership(...)
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, RTU, "oalgo$checkSlotMembership",
            "(Lnet/minecraft/world/inventory/AbstractContainerMenu;Ljava/util/Collection;Ljava/util/Collection;Ljava/util/Collection;Lit/unimi/dsi/fastutil/ints/IntOpenHashSet;Lit/unimi/dsi/fastutil/ints/IntOpenHashSet;)Z",
            false));
        il.add(new InsnNode(Opcodes.IRETURN));

        // Helper oalgo$addUnique(ArrayList, int) -> ArrayList
        MethodNode au = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$addUnique", "(Ljava/util/ArrayList;I)Ljava/util/ArrayList;", null, null);
        InsnList aui = au.instructions;
        LabelNode auHas = new LabelNode(), auDone = new LabelNode();
        aui.add(new VarInsnNode(Opcodes.ALOAD, 0));
        aui.add(new JumpInsnNode(Opcodes.IFNONNULL, auHas));
        aui.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        aui.add(new InsnNode(Opcodes.DUP));
        aui.add(new InsnNode(Opcodes.ICONST_4));
        aui.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
        aui.add(new VarInsnNode(Opcodes.ASTORE, 0));
        aui.add(auHas);
        aui.add(fnew(new Object[]{"java/util/ArrayList", Opcodes.INTEGER}, new Object[]{}));
        aui.add(new VarInsnNode(Opcodes.ILOAD, 1));
        aui.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
        aui.add(new VarInsnNode(Opcodes.ASTORE, 2));
        aui.add(new VarInsnNode(Opcodes.ALOAD, 0));
        aui.add(new VarInsnNode(Opcodes.ALOAD, 2));
        aui.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "contains", "(Ljava/lang/Object;)Z", false));
        aui.add(new JumpInsnNode(Opcodes.IFNE, auDone));
        aui.add(new VarInsnNode(Opcodes.ALOAD, 0));
        aui.add(new VarInsnNode(Opcodes.ALOAD, 2));
        aui.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        aui.add(new InsnNode(Opcodes.POP));
        aui.add(auDone);
        aui.add(fnew(new Object[]{"java/util/ArrayList", Opcodes.INTEGER, "java/lang/Integer"}, new Object[]{}));
        aui.add(new VarInsnNode(Opcodes.ALOAD, 0));
        aui.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(au);

        // Helper oalgo$fillSlotIds(Collection<Slot>, IntOpenHashSet)
        MethodNode fs = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$fillSlotIds", "(Ljava/util/Collection;Lit/unimi/dsi/fastutil/ints/IntOpenHashSet;)V", null, null);
        InsnList fsi = fs.instructions;
        LabelNode fsLoop = new LabelNode(), fsEnd = new LabelNode();
        fsi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        fsi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
        fsi.add(new VarInsnNode(Opcodes.ASTORE, 2));
        fsi.add(fsLoop);
        fsi.add(fnew(new Object[]{"java/util/Collection", "it/unimi/dsi/fastutil/ints/IntOpenHashSet", "java/util/Iterator"}, new Object[]{}));
        fsi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        fsi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        fsi.add(new JumpInsnNode(Opcodes.IFEQ, fsEnd));
        fsi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        fsi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        fsi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        fsi.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/inventory/Slot"));
        fsi.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/inventory/Slot", "index", "I"));
        fsi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "it/unimi/dsi/fastutil/ints/IntOpenHashSet", "add", "(I)Z", false));
        fsi.add(new InsnNode(Opcodes.POP));
        fsi.add(new JumpInsnNode(Opcodes.GOTO, fsLoop));
        fsi.add(fsEnd);
        fsi.add(fnew(new Object[]{"java/util/Collection", "it/unimi/dsi/fastutil/ints/IntOpenHashSet", "java/util/Iterator"}, new Object[]{}));
        fsi.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(fs);

        // Helper oalgo$checkSlotMembership(menu, ops, craftSlots, invSlots, invIds, craftIds)
        MethodNode cm = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$checkSlotMembership",
            "(Lnet/minecraft/world/inventory/AbstractContainerMenu;Ljava/util/Collection;Ljava/util/Collection;Ljava/util/Collection;Lit/unimi/dsi/fastutil/ints/IntOpenHashSet;Lit/unimi/dsi/fastutil/ints/IntOpenHashSet;)Z",
            null, null);
        InsnList cmi = cm.instructions;
        // Single pass over ops checks both craftingSlot (must be in craftIds) and inventorySlot (must be in invIds || craftIds)
        // Collect invalidCraft (6), invalidInv (7) lazily
        Object[] cmLocs = new Object[]{
            "net/minecraft/world/inventory/AbstractContainerMenu",
            "java/util/Collection", "java/util/Collection", "java/util/Collection",
            "it/unimi/dsi/fastutil/ints/IntOpenHashSet", "it/unimi/dsi/fastutil/ints/IntOpenHashSet",
            "java/util/ArrayList", "java/util/ArrayList", "java/util/Iterator"
        };
        cmi.add(new InsnNode(Opcodes.ACONST_NULL));
        cmi.add(new VarInsnNode(Opcodes.ASTORE, 6));
        cmi.add(new InsnNode(Opcodes.ACONST_NULL));
        cmi.add(new VarInsnNode(Opcodes.ASTORE, 7));
        cmi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        cmi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
        cmi.add(new VarInsnNode(Opcodes.ASTORE, 8));

        LabelNode cmLoop = new LabelNode(), cmEnd = new LabelNode(), cmCheckInv = new LabelNode();
        LabelNode cmCheckBadInv = new LabelNode(), cmCheckOverlap = new LabelNode(), cmCheckFake = new LabelNode();
        cmi.add(cmLoop);
        cmi.add(fnew(cmLocs, new Object[]{}));
        cmi.add(new VarInsnNode(Opcodes.ALOAD, 8));
        cmi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        cmi.add(new JumpInsnNode(Opcodes.IFEQ, cmEnd));
        cmi.add(new VarInsnNode(Opcodes.ALOAD, 8));
        cmi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        cmi.add(new TypeInsnNode(Opcodes.CHECKCAST, "mezz/jei/common/transfer/TransferOperation"));
        cmi.add(new VarInsnNode(Opcodes.ASTORE, 9));

        cmi.add(new VarInsnNode(Opcodes.ALOAD, 9));
        cmi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        cmi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "mezz/jei/common/transfer/TransferOperation",
            "craftingSlot", "(Lnet/minecraft/world/inventory/AbstractContainerMenu;)Lnet/minecraft/world/inventory/Slot;", false));
        cmi.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/inventory/Slot", "index", "I"));
        cmi.add(new VarInsnNode(Opcodes.ISTORE, 10));
        cmi.add(new VarInsnNode(Opcodes.ALOAD, 5));
        cmi.add(new VarInsnNode(Opcodes.ILOAD, 10));
        cmi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "it/unimi/dsi/fastutil/ints/IntOpenHashSet", "contains", "(I)Z", false));
        cmi.add(new JumpInsnNode(Opcodes.IFNE, cmCheckInv));
        cmi.add(new VarInsnNode(Opcodes.ALOAD, 6));
        cmi.add(new VarInsnNode(Opcodes.ILOAD, 10));
        cmi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, RTU, "oalgo$addInt",
            "(Ljava/util/ArrayList;I)Ljava/util/ArrayList;", false));
        cmi.add(new VarInsnNode(Opcodes.ASTORE, 6));

        cmi.add(cmCheckInv);
        Object[] cmOpLocs = new Object[]{
            "net/minecraft/world/inventory/AbstractContainerMenu",
            "java/util/Collection", "java/util/Collection", "java/util/Collection",
            "it/unimi/dsi/fastutil/ints/IntOpenHashSet", "it/unimi/dsi/fastutil/ints/IntOpenHashSet",
            "java/util/ArrayList", "java/util/ArrayList", "java/util/Iterator",
            "mezz/jei/common/transfer/TransferOperation", Opcodes.INTEGER
        };
        cmi.add(fnew(cmOpLocs, new Object[]{}));
        cmi.add(new VarInsnNode(Opcodes.ALOAD, 9));
        cmi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        cmi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "mezz/jei/common/transfer/TransferOperation",
            "inventorySlot", "(Lnet/minecraft/world/inventory/AbstractContainerMenu;)Lnet/minecraft/world/inventory/Slot;", false));
        cmi.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/inventory/Slot", "index", "I"));
        cmi.add(new VarInsnNode(Opcodes.ISTORE, 11));
        cmi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        cmi.add(new VarInsnNode(Opcodes.ILOAD, 11));
        cmi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "it/unimi/dsi/fastutil/ints/IntOpenHashSet", "contains", "(I)Z", false));
        cmi.add(new JumpInsnNode(Opcodes.IFNE, cmLoop));
        cmi.add(new VarInsnNode(Opcodes.ALOAD, 5));
        cmi.add(new VarInsnNode(Opcodes.ILOAD, 11));
        cmi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "it/unimi/dsi/fastutil/ints/IntOpenHashSet", "contains", "(I)Z", false));
        cmi.add(new JumpInsnNode(Opcodes.IFNE, cmLoop));
        cmi.add(new VarInsnNode(Opcodes.ALOAD, 7));
        cmi.add(new VarInsnNode(Opcodes.ILOAD, 11));
        cmi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, RTU, "oalgo$addInt",
            "(Ljava/util/ArrayList;I)Ljava/util/ArrayList;", false));
        cmi.add(new VarInsnNode(Opcodes.ASTORE, 7));
        cmi.add(new JumpInsnNode(Opcodes.GOTO, cmLoop));

        cmi.add(cmEnd);
        cmi.add(fnew(cmLocs, new Object[]{}));
        cmi.add(new VarInsnNode(Opcodes.ALOAD, 6));
        cmi.add(new JumpInsnNode(Opcodes.IFNULL, cmCheckBadInv));
        cmi.add(new FieldInsnNode(Opcodes.GETSTATIC, RTU, "LOGGER", "Lorg/apache/logging/log4j/Logger;"));
        cmi.add(new LdcInsnNode("Transfer request has invalid slots for the destination of the recipe,  the slots are not included in the list of crafting slots. {}"));
        cmi.add(new VarInsnNode(Opcodes.ALOAD, 6));
        cmi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "mezz/jei/common/util/StringUtil",
            "intsToString", "(Ljava/util/Collection;)Ljava/lang/String;", false));
        cmi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "org/apache/logging/log4j/Logger",
            "error", "(Ljava/lang/String;Ljava/lang/Object;)V", true));
        cmi.add(new InsnNode(Opcodes.ICONST_0));
        cmi.add(new InsnNode(Opcodes.IRETURN));

        cmi.add(cmCheckBadInv);
        cmi.add(fnew(cmLocs, new Object[]{}));
        cmi.add(new VarInsnNode(Opcodes.ALOAD, 7));
        cmi.add(new JumpInsnNode(Opcodes.IFNULL, cmCheckOverlap));
        cmi.add(new FieldInsnNode(Opcodes.GETSTATIC, RTU, "LOGGER", "Lorg/apache/logging/log4j/Logger;"));
        cmi.add(new LdcInsnNode("Transfer request has invalid source slots for the inventory stacks for the recipe, the slots are not included in the list of inventory slots or recipe slots. {}\n inventory slots: {}\n crafting slots: {}"));
        cmi.add(new VarInsnNode(Opcodes.ALOAD, 7));
        cmi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "mezz/jei/common/util/StringUtil",
            "intsToString", "(Ljava/util/Collection;)Ljava/lang/String;", false));
        cmi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        cmi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "mezz/jei/common/util/StringUtil",
            "intsToString", "(Ljava/util/Collection;)Ljava/lang/String;", false));
        cmi.add(new VarInsnNode(Opcodes.ALOAD, 5));
        cmi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "mezz/jei/common/util/StringUtil",
            "intsToString", "(Ljava/util/Collection;)Ljava/lang/String;", false));
        cmi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "org/apache/logging/log4j/Logger",
            "error", "(Ljava/lang/String;Ljava/lang/Object;Ljava/lang/Object;Ljava/lang/Object;)V", true));
        cmi.add(new InsnNode(Opcodes.ICONST_0));
        cmi.add(new InsnNode(Opcodes.IRETURN));

        // Check overlap between invIds and craftIds
        cmi.add(cmCheckOverlap);
        cmi.add(fnew(cmLocs, new Object[]{}));
        cmi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        cmi.add(new VarInsnNode(Opcodes.ALOAD, 5));
        cmi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, RTU, "oalgo$findOverlap",
            "(Lit/unimi/dsi/fastutil/ints/IntOpenHashSet;Lit/unimi/dsi/fastutil/ints/IntOpenHashSet;)Ljava/util/ArrayList;", false));
        cmi.add(new VarInsnNode(Opcodes.ASTORE, 6));
        cmi.add(new VarInsnNode(Opcodes.ALOAD, 6));
        cmi.add(new JumpInsnNode(Opcodes.IFNULL, cmCheckFake));
        cmi.add(new FieldInsnNode(Opcodes.GETSTATIC, RTU, "LOGGER", "Lorg/apache/logging/log4j/Logger;"));
        cmi.add(new LdcInsnNode("Transfer request has invalid slots, inventorySlots and craftingSlots should not share any slot, but both have: {}"));
        cmi.add(new VarInsnNode(Opcodes.ALOAD, 6));
        cmi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "mezz/jei/common/util/StringUtil",
            "intsToString", "(Ljava/util/Collection;)Ljava/lang/String;", false));
        cmi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "org/apache/logging/log4j/Logger",
            "error", "(Ljava/lang/String;Ljava/lang/Object;)V", true));
        cmi.add(new InsnNode(Opcodes.ICONST_0));
        cmi.add(new InsnNode(Opcodes.IRETURN));

        // Check fake slots across craftingSlots and inventorySlots
        cmi.add(cmCheckFake);
        cmi.add(fnew(cmLocs, new Object[]{}));
        cmi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        cmi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        cmi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, RTU, "oalgo$findFakeSlots",
            "(Ljava/util/Collection;Ljava/util/Collection;)Ljava/util/ArrayList;", false));
        cmi.add(new VarInsnNode(Opcodes.ASTORE, 7));
        LabelNode cmRetTrue = new LabelNode();
        cmi.add(new VarInsnNode(Opcodes.ALOAD, 7));
        cmi.add(new JumpInsnNode(Opcodes.IFNULL, cmRetTrue));
        cmi.add(new FieldInsnNode(Opcodes.GETSTATIC, RTU, "LOGGER", "Lorg/apache/logging/log4j/Logger;"));
        cmi.add(new LdcInsnNode("Transfer request has invalid slots, they are fake slots (recipe outputs): {}"));
        cmi.add(new VarInsnNode(Opcodes.ALOAD, 7));
        cmi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "mezz/jei/common/util/StringUtil",
            "intsToString", "(Ljava/util/Collection;)Ljava/lang/String;", false));
        cmi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "org/apache/logging/log4j/Logger",
            "error", "(Ljava/lang/String;Ljava/lang/Object;)V", true));
        cmi.add(new InsnNode(Opcodes.ICONST_0));
        cmi.add(new InsnNode(Opcodes.IRETURN));
        cmi.add(cmRetTrue);
        cmi.add(fnew(cmLocs, new Object[]{}));
        cmi.add(new InsnNode(Opcodes.ICONST_1));
        cmi.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(cm);

        // oalgo$addInt
        MethodNode ai = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$addInt", "(Ljava/util/ArrayList;I)Ljava/util/ArrayList;", null, null);
        InsnList aii = ai.instructions;
        LabelNode aiHas = new LabelNode();
        aii.add(new VarInsnNode(Opcodes.ALOAD, 0));
        aii.add(new JumpInsnNode(Opcodes.IFNONNULL, aiHas));
        aii.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        aii.add(new InsnNode(Opcodes.DUP));
        aii.add(new InsnNode(Opcodes.ICONST_4));
        aii.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "(I)V", false));
        aii.add(new VarInsnNode(Opcodes.ASTORE, 0));
        aii.add(aiHas);
        aii.add(fnew(new Object[]{"java/util/ArrayList", Opcodes.INTEGER}, new Object[]{}));
        aii.add(new VarInsnNode(Opcodes.ALOAD, 0));
        aii.add(new VarInsnNode(Opcodes.ILOAD, 1));
        aii.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
        aii.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        aii.add(new InsnNode(Opcodes.POP));
        aii.add(new VarInsnNode(Opcodes.ALOAD, 0));
        aii.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(ai);

        // oalgo$findOverlap
        MethodNode fo = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$findOverlap",
            "(Lit/unimi/dsi/fastutil/ints/IntOpenHashSet;Lit/unimi/dsi/fastutil/ints/IntOpenHashSet;)Ljava/util/ArrayList;",
            null, null);
        InsnList foi = fo.instructions;
        foi.add(new InsnNode(Opcodes.ACONST_NULL));
        foi.add(new VarInsnNode(Opcodes.ASTORE, 2));
        foi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        foi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "it/unimi/dsi/fastutil/ints/IntOpenHashSet",
            "iterator", "()Lit/unimi/dsi/fastutil/ints/IntIterator;", false));
        foi.add(new VarInsnNode(Opcodes.ASTORE, 3));
        LabelNode foLoop = new LabelNode(), foEnd = new LabelNode();
        Object[] foLocs = new Object[]{"it/unimi/dsi/fastutil/ints/IntOpenHashSet", "it/unimi/dsi/fastutil/ints/IntOpenHashSet",
            "java/util/ArrayList", "it/unimi/dsi/fastutil/ints/IntIterator"};
        foi.add(foLoop);
        foi.add(fnew(foLocs, new Object[]{}));
        foi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        foi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "it/unimi/dsi/fastutil/ints/IntIterator", "hasNext", "()Z", true));
        foi.add(new JumpInsnNode(Opcodes.IFEQ, foEnd));
        foi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        foi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "it/unimi/dsi/fastutil/ints/IntIterator", "nextInt", "()I", true));
        foi.add(new VarInsnNode(Opcodes.ISTORE, 4));
        foi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        foi.add(new VarInsnNode(Opcodes.ILOAD, 4));
        foi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "it/unimi/dsi/fastutil/ints/IntOpenHashSet", "contains", "(I)Z", false));
        foi.add(new JumpInsnNode(Opcodes.IFEQ, foLoop));
        foi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        foi.add(new VarInsnNode(Opcodes.ILOAD, 4));
        foi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, RTU, "oalgo$addInt",
            "(Ljava/util/ArrayList;I)Ljava/util/ArrayList;", false));
        foi.add(new VarInsnNode(Opcodes.ASTORE, 2));
        foi.add(new JumpInsnNode(Opcodes.GOTO, foLoop));
        foi.add(foEnd);
        foi.add(fnew(foLocs, new Object[]{}));
        foi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        foi.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(fo);

        // oalgo$findFakeSlots(Collection<Slot>, Collection<Slot>) -> ArrayList<Integer>
        MethodNode ff = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$findFakeSlots",
            "(Ljava/util/Collection;Ljava/util/Collection;)Ljava/util/ArrayList;", null, null);
        InsnList ffi = ff.instructions;
        ffi.add(new InsnNode(Opcodes.ACONST_NULL));
        ffi.add(new VarInsnNode(Opcodes.ASTORE, 2));
        ffi.add(new InsnNode(Opcodes.ICONST_0));
        ffi.add(new VarInsnNode(Opcodes.ISTORE, 3));
        LabelNode ffOuter = new LabelNode(), ffInner = new LabelNode(), ffOuterNext = new LabelNode(), ffEnd = new LabelNode();
        Object[] ffOutLocs = new Object[]{"java/util/Collection", "java/util/Collection", "java/util/ArrayList", Opcodes.INTEGER};
        ffi.add(ffOuter);
        ffi.add(fnew(ffOutLocs, new Object[]{}));
        ffi.add(new VarInsnNode(Opcodes.ILOAD, 3));
        ffi.add(new InsnNode(Opcodes.ICONST_2));
        ffi.add(new JumpInsnNode(Opcodes.IF_ICMPGE, ffEnd));
        LabelNode ffUseSecond = new LabelNode(), ffHaveCol = new LabelNode();
        ffi.add(new VarInsnNode(Opcodes.ILOAD, 3));
        ffi.add(new JumpInsnNode(Opcodes.IFNE, ffUseSecond));
        ffi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ffi.add(new JumpInsnNode(Opcodes.GOTO, ffHaveCol));
        ffi.add(ffUseSecond);
        ffi.add(fnew(ffOutLocs, new Object[]{}));
        ffi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ffi.add(ffHaveCol);
        ffi.add(fnew(ffOutLocs, new Object[]{"java/util/Collection"}));
        ffi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Collection", "iterator", "()Ljava/util/Iterator;", true));
        ffi.add(new VarInsnNode(Opcodes.ASTORE, 4));
        Object[] ffInLocs = new Object[]{"java/util/Collection", "java/util/Collection", "java/util/ArrayList", Opcodes.INTEGER, "java/util/Iterator"};
        ffi.add(ffInner);
        ffi.add(fnew(ffInLocs, new Object[]{}));
        ffi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ffi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        ffi.add(new JumpInsnNode(Opcodes.IFEQ, ffOuterNext));
        ffi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ffi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        ffi.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/inventory/Slot"));
        ffi.add(new VarInsnNode(Opcodes.ASTORE, 5));
        ffi.add(new VarInsnNode(Opcodes.ALOAD, 5));
        ffi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/inventory/Slot", "isFake", "()Z", false));
        ffi.add(new JumpInsnNode(Opcodes.IFEQ, ffInner));
        ffi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ffi.add(new VarInsnNode(Opcodes.ALOAD, 5));
        ffi.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/inventory/Slot", "index", "I"));
        ffi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, RTU, "oalgo$addInt",
            "(Ljava/util/ArrayList;I)Ljava/util/ArrayList;", false));
        ffi.add(new VarInsnNode(Opcodes.ASTORE, 2));
        ffi.add(new JumpInsnNode(Opcodes.GOTO, ffInner));
        ffi.add(ffOuterNext);
        ffi.add(fnew(ffOutLocs, new Object[]{}));
        ffi.add(new IincInsnNode(3, 1));
        ffi.add(new JumpInsnNode(Opcodes.GOTO, ffOuter));
        ffi.add(ffEnd);
        ffi.add(fnew(ffOutLocs, new Object[]{}));
        ffi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ffi.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(ff);

        addMarker(cn, "oalgo$fastValidateSlots");
        return false;
    }
}
"""


def resolve_jar(arg: Path) -> Path:
    return arg / TARGET_JAR if arg.is_dir() else arg


def run_patcher(jar_path: Path, mode: str, asm_dir: str | None) -> int:
    if not jar_path.is_file():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 2
    javac, java = find_java_tools()
    asm_cp = os.pathsep.join(find_asm_paths(asm_dir))

    with tempfile.TemporaryDirectory(prefix="jei_rework_") as td:
        tmp = Path(td)
        cls_dir = tmp / "classes"
        cls_dir.mkdir()
        extracted: list[str] = []
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            for rel in TARGET_CLASSES:
                if rel not in names:
                    print(f"MISSING_ENTRY: {rel}", file=sys.stderr)
                    return 2
                dst = cls_dir / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(zf.read(rel))
                extracted.append(rel)

        src_file = tmp / "JeiSuiteReworkPatcher.java"
        src_file.write_text(JAVA_SRC, encoding="utf-8")
        bin_dir = tmp / "bin"
        bin_dir.mkdir()
        res = subprocess.run([javac, "-cp", asm_cp, "-d", str(bin_dir), str(src_file)],
                             capture_output=True, text=True)
        if res.returncode != 0:
            print(res.stdout, res.stderr, file=sys.stderr)
            return 2

        run = subprocess.run([java, "-cp", asm_cp + os.pathsep + str(bin_dir),
                              "JeiSuiteReworkPatcher", mode, str(cls_dir)],
                             capture_output=True, text=True)
        if run.stdout:
            print(run.stdout.strip())
        if run.stderr:
            print(run.stderr.strip(), file=sys.stderr)
        if run.returncode != 0:
            return run.returncode

        if mode == "apply":
            if "CHANGED=0" in run.stdout:
                return 0
            replacements = {rel: (cls_dir / rel).read_bytes() for rel in extracted}
            rewrite_jar_atomic(jar_path, replacements)
            verify_zip_integrity(jar_path)
            print(f"APPLIED {jar_path.name} SHA256={sha256_file(jar_path)}")
        return 0


def self_test(jar_path: Path, asm_dir: str | None) -> int:
    with tempfile.TemporaryDirectory(prefix="jei_selftest_") as td:
        tmp = Path(td)
        c1 = tmp / "c1.jar"
        c2 = tmp / "c2.jar"
        neg = tmp / "neg.jar"
        shutil.copy2(jar_path, c1)
        shutil.copy2(jar_path, c2)

        r1 = run_patcher(c1, "apply", asm_dir)
        h1 = sha256_file(c1)
        chk = run_patcher(c1, "check", asm_dir)
        r_idem = run_patcher(c1, "apply", asm_dir)
        h1_idem = sha256_file(c1)
        r2 = run_patcher(c2, "apply", asm_dir)
        h2 = sha256_file(c2)

        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(neg, "w") as zout:
            for info in zin.infolist():
                if info.filename != TARGET_CLASSES[0]:
                    zout.writestr(info, zin.read(info.filename))
        r_neg = run_patcher(neg, "check", asm_dir)

        with zipfile.ZipFile(c1, "r") as zf:
            tz = zf.testzip()

        idem = (r1 == 0 and chk == 0 and r_idem == 0 and h1 == h1_idem)
        det = (r2 == 0 and h1 == h2)
        neg_ok = (r_neg == 2)
        print(f"SELF_TEST r1={r1} chk={chk} r_idem={r_idem} IDEM={idem} DET={det} NEG={neg_ok} testzip={tz} SHA256={h1}")
        return 0 if (idem and det and neg_ok and tz is None) else 2


def main() -> int:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    ap.add_argument("--asm-dir", default=None)
    ap.add_argument("target")
    args = ap.parse_args()
    jar = resolve_jar(Path(args.target))
    if args.self_test:
        return self_test(jar, args.asm_dir)
    return run_patcher(jar, "check" if args.check else "apply", args.asm_dir)


if __name__ == "__main__":
    sys.exit(main())
