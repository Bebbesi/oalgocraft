#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x server-tick hotspot patcher (MC 26.4).

Slice 1 (srvhh-b-1): Farming, bees, botany pots, villagers & Lootr server tick audit.
Audited clean (no patch applied):
  - Darkhax-Suite-26.4.jar (BotanyPotBlockEntity.tickPot already uses ReloadableCache,
    TickAccumulator, waxed fast-path, and isAir() export guard).
  - Nourished-Suite-26.4.jar (RecipeInheritanceResolver / ItemScanner are reload/GUI only,
    no per-tick server hotspots).
  - lootr-neoforge-26.4-1.26.43.126.jar (BlockEntityTicker already snapshots tickers and
    gates chunk status via LoadedChunks; DataStorage/HandleChunk are event-driven).

Patches applied (all 20 Hz / hot-loop server CPU, dirty-chunk, and alloc fixes):

1. `productivebees-26.4-13.13.0.jar`:
   - `BottlerBlockEntity.tickFluidTank`: fixes inverted empty-tank check (`iflt` -> `ifle` on
     `fluid.getAmount()`) that caused every empty Bottler with an item in slot 0 to allocate
     `new ArrayList<>()`, scan all `BOTTLER_TYPE` recipes, and probe `Capabilities.Fluid.ITEM`
     20x/sec; also breaks out of the recipe loop on the first match (method only calls
     `list.iterator().next()`).
   - `ProductiveBee.tick`: removes dead `.stream().map(lambda$tick$0).collect(Collectors.toList())`
     used solely to widen `List<Player>` to `List<LivingEntity>` before `forEach`.

2. `LetsDo-Suite-26.4.jar`:
   - `net/satisfy/herbalbrews/core/blocks/entity/CompletionistBannerEntity.tick`: throttles the
     40-tick `ABSORPTION` player AABB scan to `((level.getGameTime() + (pos.hashCode() & 0x7fffffff)) % 20L) == 0L`
     (matches `foundation/banner/CompletionistBannerEntity`, 20x fewer entity scans).
   - `net/satisfy/farm_and_charm/core/entity/ai/DogEatFromBowlGoal.canUse` and
     `CatEatFromBowlGoal.canUse`: throttles the 33x9x33 (9,801-block) `betweenClosed` bowl scan
     from every tick to once per 20 ticks per pet via `oalgo$shouldSkipScan(Level)`, and guards
     `level.getBlockState(pos)` with `level.isLoaded(pos)` to prevent sync chunk loads.
   - `net/satisfy/wildernature/core/block/entity/TermiteMoundBlockEntity.tick`: only calls
     `setChanged()` when `releaseCooldown % 20 == 0` instead of every decrement tick
     (eliminates 95% of dirty-chunk marks while preserving cooldown to within 1 second).

3. `FarmersDelight-Suite-26.4.jar`:
   - `com/baisylia/culturaldelights/block/entity/custom/VatBlockEntity.tick`: gates
     `recheckOpen()` to `(gameTime & 7L) == 0L`, only calls `setChanged()` during crafting when
     `progress % 20 == 0 || progress >= maxProgress`, and skips `resetProgress() + setChanged()`
     on already-idle vats (`progress == 0 && maxProgress == 72`).
   - `com/baisylia/culturaldelights/block/entity/custom/OvenBlockEntity`:
     * `tick`: gates `recheckOpen()` to `(gameTime & 7L) == 0L`, only calls `setChanged()` when
       `litTime` changes, throttles active crafting `setChanged()` to `progress % 20 == 0 || progress >= maxProgress`,
       and skips `resetProgress() + setChanged()` when already idle.
     * `isFueled`: guards all 3 `level.setBlock(..., LIT, target, 3)` calls with
       `getBlockState().getValue(LIT) != target` via `oalgo$setLitIfChanged`.
     * `hasRecipe`: skips the `BAKING` `RecipeManager.getRecipeFor` lookup when `BAKING_SHAPED`
       already matched (the `BAKING` result was discarded whenever `BAKING_SHAPED` was present).

Uses `ClassReader.EXPAND_FRAMES`, `ClassWriter.COMPUTE_MAXS`, explicit `F_NEW` frames
(never `COMPUTE_FRAMES`), `CheckClassAdapter`, and `BasicVerifier`.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import (
    find_asm_classpath,
    find_java_tool,
    rewrite_jar_atomic,
    sha256_file,
    verify_zip_integrity,
)

DEFAULT_MODS_DIR = Path(r"C:\oalgocraft\_build\merged-suites-v5")

JAR_TARGETS: dict[str, tuple[str, ...]] = {
    "productivebees-26.4-13.13.0.jar": (
        "cy/jdkdigital/productivebees/common/block/entity/BottlerBlockEntity.class",
        "cy/jdkdigital/productivebees/common/entity/bee/ProductiveBee.class",
    ),
    "LetsDo-Suite-26.4.jar": (
        "net/satisfy/herbalbrews/core/blocks/entity/CompletionistBannerEntity.class",
        "net/satisfy/farm_and_charm/core/entity/ai/DogEatFromBowlGoal.class",
        "net/satisfy/farm_and_charm/core/entity/ai/CatEatFromBowlGoal.class",
        "net/satisfy/wildernature/core/block/entity/TermiteMoundBlockEntity.class",
    ),
    "FarmersDelight-Suite-26.4.jar": (
        "com/baisylia/culturaldelights/block/entity/custom/VatBlockEntity.class",
        "com/baisylia/culturaldelights/block/entity/custom/OvenBlockEntity.class",
    ),
}

JAVA_SOURCE = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchSrvhh11 {
    static final String LEVEL = "net/minecraft/world/level/Level";
    static final String SERVER_LEVEL = "net/minecraft/server/level/ServerLevel";
    static final String BLOCK_POS = "net/minecraft/core/BlockPos";
    static final String BLOCK_STATE = "net/minecraft/world/level/block/state/BlockState";
    static final String PROPERTY = "net/minecraft/world/level/block/state/properties/Property";
    static final String BOOL_PROP = "net/minecraft/world/level/block/state/properties/BooleanProperty";
    static final String RECIPE_MANAGER = "net/minecraft/world/item/crafting/RecipeManager";
    static final String RECIPE_TYPE = "net/minecraft/world/item/crafting/RecipeType";
    static final String RECIPE_INPUT = "net/minecraft/world/item/crafting/RecipeInput";
    static final String OPTIONAL = "java/util/Optional";
    static final String FLUID_STACK = "net/neoforged/neoforge/fluids/FluidStack";

    static final String BOTTLER_BE = "cy/jdkdigital/productivebees/common/block/entity/BottlerBlockEntity";
    static final String PROD_BEE = "cy/jdkdigital/productivebees/common/entity/bee/ProductiveBee";
    static final String HB_BANNER = "net/satisfy/herbalbrews/core/blocks/entity/CompletionistBannerEntity";
    static final String DOG_GOAL = "net/satisfy/farm_and_charm/core/entity/ai/DogEatFromBowlGoal";
    static final String CAT_GOAL = "net/satisfy/farm_and_charm/core/entity/ai/CatEatFromBowlGoal";
    static final String TERMITE_BE = "net/satisfy/wildernature/core/block/entity/TermiteMoundBlockEntity";
    static final String VAT_BE = "com/baisylia/culturaldelights/block/entity/custom/VatBlockEntity";
    static final String OVEN_BE = "com/baisylia/culturaldelights/block/entity/custom/OvenBlockEntity";

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) return m;
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    static boolean hasMethod(ClassNode cn, String name) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name)) return true;
        }
        return false;
    }

    static boolean hasField(ClassNode cn, String name) {
        for (FieldNode f : cn.fields) {
            if (f.name.equals(name)) return true;
        }
        return false;
    }

    static FrameNode fNew(Object[] locals, Object[] stack) {
        return new FrameNode(Opcodes.F_NEW, locals.length, locals, stack.length, stack);
    }

    static boolean isRealInsn(AbstractInsnNode n) {
        return !(n instanceof LabelNode) && !(n instanceof LineNumberNode) && !(n instanceof FrameNode);
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode p = n.getNext();
        while (p != null && !isRealInsn(p)) p = p.getNext();
        return p;
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        AbstractInsnNode p = n.getPrevious();
        while (p != null && !isRealInsn(p)) p = p.getPrevious();
        return p;
    }

    static byte[] emitVerified(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        ClassNode vcn = new ClassNode();
        new ClassReader(out).accept(new CheckClassAdapter(vcn, false), ClassReader.EXPAND_FRAMES);
        for (MethodNode mn : vcn.methods) {
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            try {
                new Analyzer<>(new BasicVerifier()).analyze(vcn.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException(
                    "BasicVerifier failed on " + vcn.name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
        return out;
    }

    // --- 1a. BottlerBlockEntity.tickFluidTank ---
    static int patchBottler(ClassNode cn, boolean checkOnly) {
        MethodNode mn = findMethod(cn, "tickFluidTank",
            "(L" + LEVEL + ";L" + BLOCK_POS + ";L" + BLOCK_STATE + ";Lcy/jdkdigital/productivelib/common/block/entity/FluidTankBlockEntity;)V");
        int changes = 0;

        // Fix 1: fluid.getAmount() < 0 (IFLT) -> <= 0 (IFLE)
        for (AbstractInsnNode p = mn.instructions.getFirst(); p != null; p = p.getNext()) {
            if (p instanceof MethodInsnNode mi
                && mi.owner.equals(FLUID_STACK) && mi.name.equals("getAmount") && mi.desc.equals("()I")) {
                AbstractInsnNode nx = nextReal(mi);
                if (nx instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFLT) {
                    changes++;
                    if (!checkOnly) ji.setOpcode(Opcodes.IFLE);
                    break;
                }
            }
        }

        // Fix 2: Break out of recipe scan after adding the first match
        LabelNode hasNextExit = null;
        for (AbstractInsnNode p = mn.instructions.getFirst(); p != null; p = p.getNext()) {
            if (p instanceof MethodInsnNode mi
                && mi.owner.equals("java/util/Iterator") && mi.name.equals("hasNext") && mi.desc.equals("()Z")) {
                AbstractInsnNode nx = nextReal(mi);
                if (nx instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ) {
                    hasNextExit = ji.label;
                    break;
                }
            }
        }
        if (hasNextExit == null) {
            throw new IllegalStateException("BottlerBlockEntity.tickFluidTank: Iterator.hasNext exit not found");
        }
        for (AbstractInsnNode p = mn.instructions.getFirst(); p != null; p = p.getNext()) {
            if (p instanceof MethodInsnNode mi
                && mi.owner.equals("java/util/List") && mi.name.equals("add") && mi.desc.equals("(Ljava/lang/Object;)Z")) {
                AbstractInsnNode pop = nextReal(mi);
                AbstractInsnNode gt = pop != null ? nextReal(pop) : null;
                if (pop != null && pop.getOpcode() == Opcodes.POP
                    && gt instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.GOTO
                    && ji.label != hasNextExit) {
                    changes++;
                    if (!checkOnly) ji.label = hasNextExit;
                    break;
                }
            }
        }
        return changes;
    }

    // --- 1b. ProductiveBee.tick ---
    static int patchProductiveBee(ClassNode cn, boolean checkOnly) {
        MethodNode mn = findMethod(cn, "tick", "()V");
        AbstractInsnNode start = null;
        AbstractInsnNode end = null;
        for (AbstractInsnNode p = mn.instructions.getFirst(); p != null; p = p.getNext()) {
            if (p instanceof MethodInsnNode mi
                && mi.owner.equals("java/util/List") && mi.name.equals("stream") && mi.desc.equals("()Ljava/util/stream/Stream;")) {
                AbstractInsnNode n1 = nextReal(mi);
                AbstractInsnNode n2 = n1 != null ? nextReal(n1) : null;
                AbstractInsnNode n3 = n2 != null ? nextReal(n2) : null;
                AbstractInsnNode n4 = n3 != null ? nextReal(n3) : null;
                AbstractInsnNode n5 = n4 != null ? nextReal(n4) : null;
                if (n1 instanceof InvokeDynamicInsnNode id && id.name.equals("apply")
                    && n2 instanceof MethodInsnNode m2 && m2.owner.equals("java/util/stream/Stream") && m2.name.equals("map")
                    && n3 instanceof MethodInsnNode m3 && m3.owner.equals("java/util/stream/Collectors") && m3.name.equals("toList")
                    && n4 instanceof MethodInsnNode m4 && m4.owner.equals("java/util/stream/Stream") && m4.name.equals("collect")
                    && n5 instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST && ti.desc.equals("java/util/List")) {
                    start = mi;
                    end = n5;
                    break;
                }
            }
        }
        if (start == null) return 0;
        if (!checkOnly) {
            AbstractInsnNode p = start;
            while (p != null) {
                AbstractInsnNode nx = p.getNext();
                mn.instructions.remove(p);
                if (p == end) break;
                p = nx;
            }
        }
        return 1;
    }

    // --- 2a. HerbalBrews CompletionistBannerEntity.tick ---
    static int patchHerbalBrewsBanner(ClassNode cn, boolean checkOnly) {
        MethodNode mn = findMethod(cn, "tick", "(L" + LEVEL + ";L" + BLOCK_POS + ";)V");
        for (AbstractInsnNode p = mn.instructions.getFirst(); p != null; p = p.getNext()) {
            if (p instanceof MethodInsnNode mi && mi.name.equals("getGameTime")) return 0;
        }
        for (AbstractInsnNode p = mn.instructions.getFirst(); p != null; p = p.getNext()) {
            if (p instanceof MethodInsnNode mi
                && mi.owner.equals(LEVEL) && mi.name.equals("isClientSide") && mi.desc.equals("()Z")) {
                AbstractInsnNode nx = nextReal(mi);
                if (nx instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNE) {
                    if (!checkOnly) {
                        InsnList gate = new InsnList();
                        gate.add(new VarInsnNode(Opcodes.ALOAD, 0));
                        gate.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getGameTime", "()J", false));
                        gate.add(new VarInsnNode(Opcodes.ALOAD, 1));
                        gate.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_POS, "hashCode", "()I", false));
                        gate.add(new LdcInsnNode(Integer.valueOf(0x7fffffff)));
                        gate.add(new InsnNode(Opcodes.IAND));
                        gate.add(new InsnNode(Opcodes.I2L));
                        gate.add(new InsnNode(Opcodes.LADD));
                        gate.add(new LdcInsnNode(Long.valueOf(20L)));
                        gate.add(new InsnNode(Opcodes.LREM));
                        gate.add(new InsnNode(Opcodes.LCONST_0));
                        gate.add(new InsnNode(Opcodes.LCMP));
                        gate.add(new JumpInsnNode(Opcodes.IFNE, ji.label));
                        mn.instructions.insert(ji, gate);
                    }
                    return 1;
                }
            }
        }
        throw new IllegalStateException("HerbalBrews CompletionistBannerEntity.tick: isClientSide guard not found");
    }

    // --- 2b. DogEatFromBowlGoal / CatEatFromBowlGoal ---
    static int patchPetBowlGoal(ClassNode cn, boolean checkOnly) {
        if (hasField(cn, "oalgo$lastScanTick") && hasMethod(cn, "oalgo$shouldSkipScan")) return 0;
        MethodNode canUse = findMethod(cn, "canUse", "()Z");

        // Locate `level = this.<pet>.level(); astore_1`
        VarInsnNode astore1 = null;
        for (AbstractInsnNode p = canUse.instructions.getFirst(); p != null; p = p.getNext()) {
            if (p instanceof MethodInsnNode mi && mi.name.equals("level") && mi.desc.equals("()L" + LEVEL + ";")) {
                AbstractInsnNode nx = nextReal(mi);
                if (nx instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 1) {
                    astore1 = vi;
                    break;
                }
            }
        }
        if (astore1 == null) {
            throw new IllegalStateException(cn.name + ".canUse: `astore 1` after level() not found");
        }

        // Locate loop header for `betweenClosed` iterator + `level.getBlockState(pos)`
        LabelNode loopLabel = null;
        AbstractInsnNode getStateCallLevelLoad = null;
        for (AbstractInsnNode p = canUse.instructions.getFirst(); p != null; p = p.getNext()) {
            if (p instanceof MethodInsnNode mi
                && mi.owner.equals("java/util/Iterator") && mi.name.equals("hasNext") && mi.desc.equals("()Z")) {
                AbstractInsnNode prev = p.getPrevious();
                while (prev != null && !(prev instanceof LabelNode)) prev = prev.getPrevious();
                // Actually loop target is the label before `aload 7; hasNext()`
                AbstractInsnNode p2 = prevReal(p);
                if (p2 != null) {
                    AbstractInsnNode lb = p2.getPrevious();
                    while (lb != null && !(lb instanceof LabelNode)) lb = lb.getPrevious();
                    if (lb instanceof LabelNode ln) loopLabel = ln;
                }
            }
            if (p instanceof MethodInsnNode mi
                && mi.owner.equals(LEVEL) && mi.name.equals("getBlockState")
                && mi.desc.equals("(L" + BLOCK_POS + ";)L" + BLOCK_STATE + ";")) {
                AbstractInsnNode l2 = prevReal(mi); // aload 8
                AbstractInsnNode l1 = l2 != null ? prevReal(l2) : null; // aload 1
                if (l1 instanceof VarInsnNode v1 && v1.getOpcode() == Opcodes.ALOAD && v1.var == 1
                    && l2 instanceof VarInsnNode v2 && v2.getOpcode() == Opcodes.ALOAD && v2.var == 8) {
                    getStateCallLevelLoad = l1;
                    break;
                }
            }
        }
        if (loopLabel == null || getStateCallLevelLoad == null) {
            throw new IllegalStateException(cn.name + ".canUse: betweenClosed loop pattern not found");
        }

        if (checkOnly) return 1;

        // Add private long oalgo$lastScanTick;
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE, "oalgo$lastScanTick", "J", null, null));

        // Add helper method oalgo$shouldSkipScan(Level)Z
        MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE, "oalgo$shouldSkipScan",
            "(L" + LEVEL + ";)Z", null, null);
        LabelNode lUpdate = new LabelNode();
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        helper.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getGameTime", "()J", false));
        helper.instructions.add(new VarInsnNode(Opcodes.LSTORE, 2)); // now
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        helper.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "oalgo$lastScanTick", "J"));
        helper.instructions.add(new VarInsnNode(Opcodes.LSTORE, 4)); // last
        helper.instructions.add(new VarInsnNode(Opcodes.LLOAD, 4));
        helper.instructions.add(new InsnNode(Opcodes.LCONST_0));
        helper.instructions.add(new InsnNode(Opcodes.LCMP));
        helper.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lUpdate));
        helper.instructions.add(new VarInsnNode(Opcodes.LLOAD, 2));
        helper.instructions.add(new VarInsnNode(Opcodes.LLOAD, 4));
        helper.instructions.add(new InsnNode(Opcodes.LCMP));
        helper.instructions.add(new JumpInsnNode(Opcodes.IFLT, lUpdate));
        helper.instructions.add(new VarInsnNode(Opcodes.LLOAD, 2));
        helper.instructions.add(new VarInsnNode(Opcodes.LLOAD, 4));
        helper.instructions.add(new InsnNode(Opcodes.LSUB));
        helper.instructions.add(new LdcInsnNode(Long.valueOf(20L)));
        helper.instructions.add(new InsnNode(Opcodes.LCMP));
        helper.instructions.add(new JumpInsnNode(Opcodes.IFGE, lUpdate));
        helper.instructions.add(new InsnNode(Opcodes.ICONST_1));
        helper.instructions.add(new InsnNode(Opcodes.IRETURN));
        helper.instructions.add(lUpdate);
        helper.instructions.add(fNew(new Object[]{cn.name, LEVEL, Opcodes.LONG, Opcodes.LONG}, new Object[0]));
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        helper.instructions.add(new VarInsnNode(Opcodes.LLOAD, 2));
        helper.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "oalgo$lastScanTick", "J"));
        helper.instructions.add(new InsnNode(Opcodes.ICONST_0));
        helper.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(helper);

        // Insert throttle check in canUse() right after astore_1
        LabelNode lContinue = new LabelNode();
        InsnList throttle = new InsnList();
        throttle.add(new VarInsnNode(Opcodes.ALOAD, 0));
        throttle.add(new VarInsnNode(Opcodes.ALOAD, 1));
        throttle.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "oalgo$shouldSkipScan",
            "(L" + LEVEL + ";)Z", false));
        throttle.add(new JumpInsnNode(Opcodes.IFEQ, lContinue));
        throttle.add(new InsnNode(Opcodes.ICONST_0));
        throttle.add(new InsnNode(Opcodes.IRETURN));
        throttle.add(lContinue);
        throttle.add(fNew(new Object[]{cn.name, LEVEL}, new Object[0]));
        canUse.instructions.insert(astore1, throttle);

        // Insert isLoaded(pos) guard right before level.getBlockState(pos)
        InsnList loadedGuard = new InsnList();
        loadedGuard.add(new VarInsnNode(Opcodes.ALOAD, 1));
        loadedGuard.add(new VarInsnNode(Opcodes.ALOAD, 8));
        loadedGuard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "isLoaded",
            "(L" + BLOCK_POS + ";)Z", false));
        loadedGuard.add(new JumpInsnNode(Opcodes.IFEQ, loopLabel));
        canUse.instructions.insertBefore(getStateCallLevelLoad, loadedGuard);
        return 1;
    }

    // --- 2c. TermiteMoundBlockEntity.tick ---
    static int patchTermiteMound(ClassNode cn, boolean checkOnly) {
        MethodNode mn = findMethod(cn, "tick",
            "(L" + SERVER_LEVEL + ";L" + BLOCK_POS + ";L" + TERMITE_BE + ";)V");
        // Find decrement site: ISUB; PUTFIELD releaseCooldown; ALOAD 2; INVOKEVIRTUAL setChanged()V; RETURN
        for (AbstractInsnNode p = mn.instructions.getFirst(); p != null; p = p.getNext()) {
            if (p instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTFIELD
                && fi.owner.equals(TERMITE_BE) && fi.name.equals("releaseCooldown")) {
                AbstractInsnNode prev = prevReal(fi);
                if (prev == null || prev.getOpcode() != Opcodes.ISUB) continue;
                AbstractInsnNode a2 = nextReal(fi);
                AbstractInsnNode sc = a2 != null ? nextReal(a2) : null;
                AbstractInsnNode ret = sc != null ? nextReal(sc) : null;
                if (sc instanceof IntInsnNode bi && bi.getOpcode() == Opcodes.BIPUSH && bi.operand == 20) {
                    return 0; // already patched
                }
                if (a2 instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 2
                    && sc instanceof MethodInsnNode mi && mi.name.equals("setChanged") && mi.desc.equals("()V")
                    && ret != null && ret.getOpcode() == Opcodes.RETURN) {
                    if (!checkOnly) {
                        LabelNode lRet = new LabelNode();
                        InsnList guard = new InsnList();
                        guard.add(new VarInsnNode(Opcodes.ALOAD, 2));
                        guard.add(new FieldInsnNode(Opcodes.GETFIELD, TERMITE_BE, "releaseCooldown", "I"));
                        guard.add(new IntInsnNode(Opcodes.BIPUSH, 20));
                        guard.add(new InsnNode(Opcodes.IREM));
                        guard.add(new JumpInsnNode(Opcodes.IFNE, lRet));
                        mn.instructions.insertBefore(a2, guard);
                        InsnList after = new InsnList();
                        after.add(lRet);
                        after.add(fNew(new Object[]{
                            SERVER_LEVEL, BLOCK_POS, TERMITE_BE, BLOCK_POS, Opcodes.INTEGER, Opcodes.INTEGER
                        }, new Object[0]));
                        mn.instructions.insert(sc, after);
                    }
                    return 1;
                }
            }
        }
        return 0;
    }

    // --- 3a. CulturalDelights VatBlockEntity.tick ---
    static int patchVat(ClassNode cn, boolean checkOnly) {
        if (hasMethod(cn, "oalgo$recheckIfDue")) return 0;
        MethodNode mn = findMethod(cn, "tick",
            "(L" + LEVEL + ";L" + BLOCK_POS + ";L" + BLOCK_STATE + ";L" + VAT_BE + ";)V");
        if (checkOnly) return 1;

        // Add private helpers on VatBlockEntity
        // oalgo$recheckIfDue(Level, VatBlockEntity)V
        MethodNode mRecheck = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$recheckIfDue", "(L" + LEVEL + ";L" + VAT_BE + ";)V", null, null);
        LabelNode lSkipR = new LabelNode();
        mRecheck.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mRecheck.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getGameTime", "()J", false));
        mRecheck.instructions.add(new LdcInsnNode(Long.valueOf(7L)));
        mRecheck.instructions.add(new InsnNode(Opcodes.LAND));
        mRecheck.instructions.add(new InsnNode(Opcodes.LCONST_0));
        mRecheck.instructions.add(new InsnNode(Opcodes.LCMP));
        mRecheck.instructions.add(new JumpInsnNode(Opcodes.IFNE, lSkipR));
        mRecheck.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mRecheck.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VAT_BE, "recheckOpen", "()V", false));
        mRecheck.instructions.add(lSkipR);
        mRecheck.instructions.add(fNew(new Object[]{LEVEL, VAT_BE}, new Object[0]));
        mRecheck.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(mRecheck);

        // oalgo$setChangedProgress(Level, BlockPos, BlockState, VatBlockEntity)V
        MethodNode mProg = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$setChangedProgress",
            "(L" + LEVEL + ";L" + BLOCK_POS + ";L" + BLOCK_STATE + ";L" + VAT_BE + ";)V", null, null);
        LabelNode lDoDirty = new LabelNode();
        LabelNode lDoneP = new LabelNode();
        mProg.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mProg.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, VAT_BE, "progress", "I"));
        mProg.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 20));
        mProg.instructions.add(new InsnNode(Opcodes.IREM));
        mProg.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lDoDirty));
        mProg.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mProg.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, VAT_BE, "progress", "I"));
        mProg.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mProg.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, VAT_BE, "maxProgress", "I"));
        mProg.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPLT, lDoneP));
        mProg.instructions.add(lDoDirty);
        mProg.instructions.add(fNew(new Object[]{LEVEL, BLOCK_POS, BLOCK_STATE, VAT_BE}, new Object[0]));
        mProg.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mProg.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mProg.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mProg.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, VAT_BE, "setChanged",
            "(L" + LEVEL + ";L" + BLOCK_POS + ";L" + BLOCK_STATE + ";)V", false));
        mProg.instructions.add(lDoneP);
        mProg.instructions.add(fNew(new Object[]{LEVEL, BLOCK_POS, BLOCK_STATE, VAT_BE}, new Object[0]));
        mProg.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(mProg);

        // oalgo$resetIfActive(Level, BlockPos, BlockState, VatBlockEntity)V
        MethodNode mReset = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$resetIfActive",
            "(L" + LEVEL + ";L" + BLOCK_POS + ";L" + BLOCK_STATE + ";L" + VAT_BE + ";)V", null, null);
        LabelNode lDoReset = new LabelNode();
        LabelNode lDoneR = new LabelNode();
        mReset.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mReset.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, VAT_BE, "progress", "I"));
        mReset.instructions.add(new JumpInsnNode(Opcodes.IFNE, lDoReset));
        mReset.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mReset.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, VAT_BE, "maxProgress", "I"));
        mReset.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 72));
        mReset.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPEQ, lDoneR));
        mReset.instructions.add(lDoReset);
        mReset.instructions.add(fNew(new Object[]{LEVEL, BLOCK_POS, BLOCK_STATE, VAT_BE}, new Object[0]));
        mReset.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mReset.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VAT_BE, "resetProgress", "()V", false));
        mReset.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mReset.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mReset.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mReset.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, VAT_BE, "setChanged",
            "(L" + LEVEL + ";L" + BLOCK_POS + ";L" + BLOCK_STATE + ";)V", false));
        mReset.instructions.add(lDoneR);
        mReset.instructions.add(fNew(new Object[]{LEVEL, BLOCK_POS, BLOCK_STATE, VAT_BE}, new Object[0]));
        mReset.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(mReset);

        int edits = 0;
        for (AbstractInsnNode p = mn.instructions.getFirst(); p != null; ) {
            AbstractInsnNode next = p.getNext();
            // 1. recheckOpen() -> oalgo$recheckIfDue(level, be)
            if (p instanceof MethodInsnNode mi && mi.owner.equals(VAT_BE) && mi.name.equals("recheckOpen")) {
                mn.instructions.insertBefore(p, new VarInsnNode(Opcodes.ALOAD, 0));
                // stack currently has [be, level]; swap!
                mn.instructions.insertBefore(p, new InsnNode(Opcodes.SWAP));
                mn.instructions.set(p, new MethodInsnNode(Opcodes.INVOKESTATIC, VAT_BE,
                    "oalgo$recheckIfDue", "(L" + LEVEL + ";L" + VAT_BE + ";)V", false));
                edits++;
                p = next;
                continue;
            }
            // 2. progress++ followed by setChanged(level, pos, state)
            if (p instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTFIELD
                && fi.owner.equals(VAT_BE) && fi.name.equals("progress")) {
                AbstractInsnNode a0 = nextReal(fi);
                AbstractInsnNode a1 = a0 != null ? nextReal(a0) : null;
                AbstractInsnNode a2 = a1 != null ? nextReal(a1) : null;
                AbstractInsnNode sc = a2 != null ? nextReal(a2) : null;
                if (sc instanceof MethodInsnNode mi && mi.name.equals("setChanged")) {
                    mn.instructions.insertBefore(sc, new VarInsnNode(Opcodes.ALOAD, 3));
                    mn.instructions.set(sc, new MethodInsnNode(Opcodes.INVOKESTATIC, VAT_BE,
                        "oalgo$setChangedProgress",
                        "(L" + LEVEL + ";L" + BLOCK_POS + ";L" + BLOCK_STATE + ";L" + VAT_BE + ";)V", false));
                    edits++;
                    p = next;
                    continue;
                }
            }
            // 3. resetProgress() followed by setChanged(level, pos, state) in else branch
            if (p instanceof MethodInsnNode mi && mi.owner.equals(VAT_BE) && mi.name.equals("resetProgress")) {
                AbstractInsnNode a0 = nextReal(mi);
                AbstractInsnNode a1 = a0 != null ? nextReal(a0) : null;
                AbstractInsnNode a2 = a1 != null ? nextReal(a1) : null;
                AbstractInsnNode sc = a2 != null ? nextReal(a2) : null;
                AbstractInsnNode nxt = sc != null ? nextReal(sc) : null;
                if (sc instanceof MethodInsnNode sm && sm.name.equals("setChanged")
                    && nxt != null && nxt.getOpcode() == Opcodes.RETURN) {
                    AbstractInsnNode loadBe = prevReal(mi);
                    mn.instructions.remove(loadBe);
                    mn.instructions.remove(mi);
                    mn.instructions.insertBefore(sc, new VarInsnNode(Opcodes.ALOAD, 3));
                    mn.instructions.set(sc, new MethodInsnNode(Opcodes.INVOKESTATIC, VAT_BE,
                        "oalgo$resetIfActive",
                        "(L" + LEVEL + ";L" + BLOCK_POS + ";L" + BLOCK_STATE + ";L" + VAT_BE + ";)V", false));
                    edits++;
                    break;
                }
            }
            p = next;
        }
        if (edits != 3) {
            throw new IllegalStateException("VatBlockEntity.tick expected 3 edits, got " + edits);
        }
        return 1;
    }

    // --- 3b. CulturalDelights OvenBlockEntity ---
    static int patchOven(ClassNode cn, boolean checkOnly) {
        if (hasMethod(cn, "oalgo$recheckIfDue")) return 0;
        if (checkOnly) return 1;

        String ovenBlock = "com/baisylia/culturaldelights/block/custom/OvenBlock";

        // Helper 1: oalgo$recheckIfDue(Level, OvenBlockEntity)V
        MethodNode mRecheck = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$recheckIfDue", "(L" + LEVEL + ";L" + OVEN_BE + ";)V", null, null);
        LabelNode lSkipR = new LabelNode();
        mRecheck.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mRecheck.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "getGameTime", "()J", false));
        mRecheck.instructions.add(new LdcInsnNode(Long.valueOf(7L)));
        mRecheck.instructions.add(new InsnNode(Opcodes.LAND));
        mRecheck.instructions.add(new InsnNode(Opcodes.LCONST_0));
        mRecheck.instructions.add(new InsnNode(Opcodes.LCMP));
        mRecheck.instructions.add(new JumpInsnNode(Opcodes.IFNE, lSkipR));
        mRecheck.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mRecheck.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OVEN_BE, "recheckOpen", "()V", false));
        mRecheck.instructions.add(lSkipR);
        mRecheck.instructions.add(fNew(new Object[]{LEVEL, OVEN_BE}, new Object[0]));
        mRecheck.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(mRecheck);

        // Helper 2: oalgo$setLitState(Level, BlockPos, BlockState, OvenBlockEntity, int)V
        MethodNode mLit = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$setLitState",
            "(L" + LEVEL + ";L" + BLOCK_POS + ";L" + BLOCK_STATE + ";L" + OVEN_BE + ";I)V", null, null);
        LabelNode lSameLit = new LabelNode();
        mLit.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mLit.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, OVEN_BE, "litTime", "I"));
        mLit.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
        mLit.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPEQ, lSameLit));
        mLit.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mLit.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
        mLit.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, OVEN_BE, "litTime", "I"));
        mLit.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mLit.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mLit.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mLit.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OVEN_BE, "setChanged",
            "(L" + LEVEL + ";L" + BLOCK_POS + ";L" + BLOCK_STATE + ";)V", false));
        mLit.instructions.add(lSameLit);
        mLit.instructions.add(fNew(new Object[]{LEVEL, BLOCK_POS, BLOCK_STATE, OVEN_BE, Opcodes.INTEGER}, new Object[0]));
        mLit.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(mLit);

        // Helper 3: oalgo$setChangedProgress
        MethodNode mProg = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$setChangedProgress",
            "(L" + LEVEL + ";L" + BLOCK_POS + ";L" + BLOCK_STATE + ";L" + OVEN_BE + ";)V", null, null);
        LabelNode lDoDirty = new LabelNode();
        LabelNode lDoneP = new LabelNode();
        mProg.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mProg.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, OVEN_BE, "progress", "I"));
        mProg.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 20));
        mProg.instructions.add(new InsnNode(Opcodes.IREM));
        mProg.instructions.add(new JumpInsnNode(Opcodes.IFEQ, lDoDirty));
        mProg.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mProg.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, OVEN_BE, "progress", "I"));
        mProg.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mProg.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, OVEN_BE, "maxProgress", "I"));
        mProg.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPLT, lDoneP));
        mProg.instructions.add(lDoDirty);
        mProg.instructions.add(fNew(new Object[]{LEVEL, BLOCK_POS, BLOCK_STATE, OVEN_BE}, new Object[0]));
        mProg.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mProg.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mProg.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mProg.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OVEN_BE, "setChanged",
            "(L" + LEVEL + ";L" + BLOCK_POS + ";L" + BLOCK_STATE + ";)V", false));
        mProg.instructions.add(lDoneP);
        mProg.instructions.add(fNew(new Object[]{LEVEL, BLOCK_POS, BLOCK_STATE, OVEN_BE}, new Object[0]));
        mProg.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(mProg);

        // Helper 4: oalgo$resetIfActive
        MethodNode mReset = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$resetIfActive",
            "(L" + LEVEL + ";L" + BLOCK_POS + ";L" + BLOCK_STATE + ";L" + OVEN_BE + ";)V", null, null);
        LabelNode lDoReset = new LabelNode();
        LabelNode lDoneR = new LabelNode();
        mReset.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mReset.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, OVEN_BE, "progress", "I"));
        mReset.instructions.add(new JumpInsnNode(Opcodes.IFNE, lDoReset));
        mReset.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mReset.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, OVEN_BE, "maxProgress", "I"));
        mReset.instructions.add(new IntInsnNode(Opcodes.BIPUSH, 72));
        mReset.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPEQ, lDoneR));
        mReset.instructions.add(lDoReset);
        mReset.instructions.add(fNew(new Object[]{LEVEL, BLOCK_POS, BLOCK_STATE, OVEN_BE}, new Object[0]));
        mReset.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mReset.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, OVEN_BE, "resetProgress", "()V", false));
        mReset.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mReset.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mReset.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mReset.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OVEN_BE, "setChanged",
            "(L" + LEVEL + ";L" + BLOCK_POS + ";L" + BLOCK_STATE + ";)V", false));
        mReset.instructions.add(lDoneR);
        mReset.instructions.add(fNew(new Object[]{LEVEL, BLOCK_POS, BLOCK_STATE, OVEN_BE}, new Object[0]));
        mReset.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(mReset);

        // Helper 5: oalgo$setLitIfChanged(Level, BlockPos, BlockState, boolean, int)Z
        MethodNode mSetLit = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            "oalgo$setLitIfChanged",
            "(L" + LEVEL + ";L" + BLOCK_POS + ";L" + BLOCK_STATE + ";ZI)Z", null, null);
        LabelNode lSkipSet = new LabelNode();
        mSetLit.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mSetLit.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, ovenBlock, "LIT", "L" + BOOL_PROP + ";"));
        mSetLit.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_STATE, "getValue",
            "(L" + PROPERTY + ";)Ljava/lang/Comparable;", false));
        mSetLit.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/lang/Boolean"));
        mSetLit.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
        mSetLit.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
        mSetLit.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPEQ, lSkipSet));
        mSetLit.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mSetLit.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mSetLit.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mSetLit.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, ovenBlock, "LIT", "L" + BOOL_PROP + ";"));
        mSetLit.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
        mSetLit.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Boolean", "valueOf", "(Z)Ljava/lang/Boolean;", false));
        mSetLit.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, BLOCK_STATE, "setValue",
            "(L" + PROPERTY + ";Ljava/lang/Comparable;)Ljava/lang/Object;", false));
        mSetLit.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, BLOCK_STATE));
        mSetLit.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
        mSetLit.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LEVEL, "setBlock",
            "(L" + BLOCK_POS + ";L" + BLOCK_STATE + ";I)Z", false));
        mSetLit.instructions.add(new InsnNode(Opcodes.IRETURN));
        mSetLit.instructions.add(lSkipSet);
        mSetLit.instructions.add(fNew(new Object[]{LEVEL, BLOCK_POS, BLOCK_STATE, Opcodes.INTEGER, Opcodes.INTEGER}, new Object[0]));
        mSetLit.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mSetLit.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(mSetLit);

        // Patch OvenBlockEntity.tick
        MethodNode tick = findMethod(cn, "tick",
            "(L" + LEVEL + ";L" + BLOCK_POS + ";L" + BLOCK_STATE + ";L" + OVEN_BE + ";)V");
        int tickEdits = 0;
        for (AbstractInsnNode p = tick.instructions.getFirst(); p != null; ) {
            AbstractInsnNode next = p.getNext();
            if (p instanceof MethodInsnNode mi && mi.owner.equals(OVEN_BE) && mi.name.equals("recheckOpen")) {
                tick.instructions.insertBefore(p, new VarInsnNode(Opcodes.ALOAD, 0));
                tick.instructions.insertBefore(p, new InsnNode(Opcodes.SWAP));
                tick.instructions.set(p, new MethodInsnNode(Opcodes.INVOKESTATIC, OVEN_BE,
                    "oalgo$recheckIfDue", "(L" + LEVEL + ";L" + OVEN_BE + ";)V", false));
                tickEdits++;
                p = next;
                continue;
            }
            if (p instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTFIELD
                && fi.owner.equals(OVEN_BE) && fi.name.equals("litTime")) {
                AbstractInsnNode val = prevReal(fi);
                AbstractInsnNode a3 = val != null ? prevReal(val) : null;
                AbstractInsnNode a0 = nextReal(fi);
                AbstractInsnNode a1 = a0 != null ? nextReal(a0) : null;
                AbstractInsnNode a2 = a1 != null ? nextReal(a1) : null;
                AbstractInsnNode sc = a2 != null ? nextReal(a2) : null;
                if (a3 instanceof VarInsnNode v3 && v3.getOpcode() == Opcodes.ALOAD && v3.var == 3
                    && val != null && (val.getOpcode() == Opcodes.ICONST_0 || val.getOpcode() == Opcodes.ICONST_1)
                    && sc instanceof MethodInsnNode sm && sm.name.equals("setChanged")) {
                    int litVal = val.getOpcode() == Opcodes.ICONST_1 ? 1 : 0;
                    tick.instructions.remove(a3);
                    tick.instructions.remove(val);
                    tick.instructions.remove(fi);
                    tick.instructions.insertBefore(sc, new VarInsnNode(Opcodes.ALOAD, 3));
                    tick.instructions.insertBefore(sc, new InsnNode(litVal == 1 ? Opcodes.ICONST_1 : Opcodes.ICONST_0));
                    tick.instructions.set(sc, new MethodInsnNode(Opcodes.INVOKESTATIC, OVEN_BE,
                        "oalgo$setLitState",
                        "(L" + LEVEL + ";L" + BLOCK_POS + ";L" + BLOCK_STATE + ";L" + OVEN_BE + ";I)V", false));
                    tickEdits++;
                    p = next;
                    continue;
                }
            }
            if (p instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTFIELD
                && fi.owner.equals(OVEN_BE) && fi.name.equals("progress")) {
                AbstractInsnNode a0 = nextReal(fi);
                AbstractInsnNode a1 = a0 != null ? nextReal(a0) : null;
                AbstractInsnNode a2 = a1 != null ? nextReal(a1) : null;
                AbstractInsnNode sc = a2 != null ? nextReal(a2) : null;
                if (sc instanceof MethodInsnNode mi && mi.name.equals("setChanged")) {
                    tick.instructions.insertBefore(sc, new VarInsnNode(Opcodes.ALOAD, 3));
                    tick.instructions.set(sc, new MethodInsnNode(Opcodes.INVOKESTATIC, OVEN_BE,
                        "oalgo$setChangedProgress",
                        "(L" + LEVEL + ";L" + BLOCK_POS + ";L" + BLOCK_STATE + ";L" + OVEN_BE + ";)V", false));
                    tickEdits++;
                    p = next;
                    continue;
                }
            }
            if (p instanceof MethodInsnNode mi && mi.owner.equals(OVEN_BE) && mi.name.equals("resetProgress")) {
                AbstractInsnNode a0 = nextReal(mi);
                AbstractInsnNode a1 = a0 != null ? nextReal(a0) : null;
                AbstractInsnNode a2 = a1 != null ? nextReal(a1) : null;
                AbstractInsnNode sc = a2 != null ? nextReal(a2) : null;
                if (sc instanceof MethodInsnNode sm && sm.name.equals("setChanged")) {
                    AbstractInsnNode loadBe = prevReal(mi);
                    tick.instructions.remove(loadBe);
                    tick.instructions.remove(mi);
                    tick.instructions.insertBefore(sc, new VarInsnNode(Opcodes.ALOAD, 3));
                    tick.instructions.set(sc, new MethodInsnNode(Opcodes.INVOKESTATIC, OVEN_BE,
                        "oalgo$resetIfActive",
                        "(L" + LEVEL + ";L" + BLOCK_POS + ";L" + BLOCK_STATE + ";L" + OVEN_BE + ";)V", false));
                    tickEdits++;
                    break;
                }
            }
            p = next;
        }
        if (tickEdits != 5) {
            throw new IllegalStateException("OvenBlockEntity.tick expected 5 edits, got " + tickEdits);
        }

        // Patch OvenBlockEntity.isFueled: replace all 3 unconditional setBlock(..., LIT, ...)
        MethodNode isFueled = findMethod(cn, "isFueled",
            "(L" + OVEN_BE + ";L" + BLOCK_POS + ";L" + LEVEL + ";)Z");
        int litEdits = 0;
        for (AbstractInsnNode p = isFueled.instructions.getFirst(); p != null; ) {
            AbstractInsnNode next = p.getNext();
            if (p instanceof MethodInsnNode mi && mi.owner.equals(LEVEL) && mi.name.equals("setBlock")) {
                // Pattern: getfield/aload oven -> getBlockState -> getstatic LIT -> iconst_0/1 -> valueOf -> setValue -> checkcast -> iconst_3 -> setBlock
                AbstractInsnNode i3 = prevReal(p);
                AbstractInsnNode cc = i3 != null ? prevReal(i3) : null;
                AbstractInsnNode sv = cc != null ? prevReal(cc) : null;
                AbstractInsnNode vo = sv != null ? prevReal(sv) : null;
                AbstractInsnNode bv = vo != null ? prevReal(vo) : null;
                AbstractInsnNode gf = bv != null ? prevReal(bv) : null;
                if (i3 != null && bv != null && gf instanceof FieldInsnNode fi && fi.name.equals("LIT")
                    && (bv.getOpcode() == Opcodes.ICONST_0 || bv.getOpcode() == Opcodes.ICONST_1)) {
                    boolean val = bv.getOpcode() == Opcodes.ICONST_1;
                    // Remove LIT..checkcast; keep (level, pos, state) already on stack, push val & 3, call helper
                    isFueled.instructions.remove(gf);
                    isFueled.instructions.remove(bv);
                    isFueled.instructions.remove(vo);
                    isFueled.instructions.remove(sv);
                    isFueled.instructions.remove(cc);
                    isFueled.instructions.insertBefore(i3, new InsnNode(val ? Opcodes.ICONST_1 : Opcodes.ICONST_0));
                    isFueled.instructions.set(p, new MethodInsnNode(Opcodes.INVOKESTATIC, OVEN_BE,
                        "oalgo$setLitIfChanged",
                        "(L" + LEVEL + ";L" + BLOCK_POS + ";L" + BLOCK_STATE + ";ZI)Z", false));
                    litEdits++;
                }
            }
            p = next;
        }
        if (litEdits != 3) {
            throw new IllegalStateException("OvenBlockEntity.isFueled expected 3 LIT setBlock edits, got " + litEdits);
        }

        // Patch OvenBlockEntity.hasRecipe: short-circuit BAKING lookup when BAKING_SHAPED matches
        MethodNode hasRecipe = findMethod(cn, "hasRecipe", "(L" + OVEN_BE + ";)Z");
        AbstractInsnNode shapedStore = null;
        AbstractInsnNode bakingLoad = null;
        AbstractInsnNode bakingStore = null;
        AbstractInsnNode shapedCheck = null;
        AbstractInsnNode bakingCheck = null;
        for (AbstractInsnNode p = hasRecipe.instructions.getFirst(); p != null; p = p.getNext()) {
            if (p instanceof FieldInsnNode fi && fi.name.equals("BAKING_SHAPED")) {
                AbstractInsnNode cur = p;
                while (cur != null && !(cur instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 4)) {
                    cur = cur.getNext();
                }
                shapedStore = cur;
                break;
            }
        }
        if (shapedStore != null) {
            for (AbstractInsnNode p = shapedStore.getNext(); p != null; p = p.getNext()) {
                if (p instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 1
                    && bakingLoad == null) {
                    bakingLoad = vi;
                } else if (p instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 5
                    && bakingLoad != null && bakingStore == null) {
                    bakingStore = vi;
                } else if (p instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 4
                    && bakingStore != null && shapedCheck == null) {
                    shapedCheck = vi;
                } else if (p instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 5
                    && shapedCheck != null && bakingCheck == null) {
                    bakingCheck = vi;
                    break;
                }
            }
        }
        if (shapedStore != null && bakingLoad != null && bakingStore != null && shapedCheck != null && bakingCheck != null) {
            // Move [bakingLoad..bakingStore] right before bakingCheck, and keep `shaped` check first!
            // That way, when `shaped.isPresent()`, we return immediately and NEVER query `BAKING`!
            List<AbstractInsnNode> bakingNodes = new ArrayList<>();
            AbstractInsnNode cur = bakingLoad;
            while (cur != null) {
                AbstractInsnNode nx = cur.getNext();
                // Skip LineNumberNodes inside moved span so debug tables stay sane
                if (!(cur instanceof LineNumberNode)) bakingNodes.add(cur);
                hasRecipe.instructions.remove(cur);
                if (cur == bakingStore) break;
                cur = nx;
            }
            // Clear local 5 (previously `baking`) in all frames between shapedStore and bakingCheck (inclusive)
            for (AbstractInsnNode f = shapedStore.getNext(); f != null && f != bakingCheck; f = f.getNext()) {
                if (f instanceof FrameNode fn && fn.local != null && fn.local.size() > 5) {
                    List<Object> locals = new ArrayList<>(fn.local);
                    locals.set(5, Opcodes.TOP);
                    fn.local = locals;
                }
            }
            // Insert `bakingLoad..bakingStore` immediately before `bakingCheck`
            for (AbstractInsnNode node : bakingNodes) {
                hasRecipe.instructions.insertBefore(bakingCheck, node);
            }
        } else {
            throw new IllegalStateException("OvenBlockEntity.hasRecipe: expected BAKING_SHAPED/BAKING layout not found");
        }
        return 1;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        boolean checkOnly = "check".equals(mode);
        String internalName = args[1];
        Path inPath = Paths.get(args[2]);
        Path outPath = args.length > 3 ? Paths.get(args[3]) : null;

        byte[] raw = Files.readAllBytes(inPath);
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);

        int changes = switch (internalName) {
            case BOTTLER_BE -> patchBottler(cn, checkOnly);
            case PROD_BEE -> patchProductiveBee(cn, checkOnly);
            case HB_BANNER -> patchHerbalBrewsBanner(cn, checkOnly);
            case DOG_GOAL, CAT_GOAL -> patchPetBowlGoal(cn, checkOnly);
            case TERMITE_BE -> patchTermiteMound(cn, checkOnly);
            case VAT_BE -> patchVat(cn, checkOnly);
            case OVEN_BE -> patchOven(cn, checkOnly);
            default -> throw new IllegalArgumentException("Unknown target class: " + internalName);
        };

        if (checkOnly) {
            System.out.println(changes == 0 ? "ALREADY_PATCHED" : "NEEDS_PATCH:" + changes);
            return;
        }
        if (changes == 0) {
            System.out.println("NO_CHANGE");
            return;
        }
        byte[] out = emitVerified(cn);
        Files.write(outPath, out);
        System.out.println("PATCHED:" + changes);
    }
}
"""


def compile_helper(tmp_dir: Path, asm_cp: str) -> Path:
    src = tmp_dir / "PatchSrvhh11.java"
    src.write_text(JAVA_SOURCE, encoding="utf-8")
    javac = find_java_tool("javac")
    proc = subprocess.run(
        [javac, "-cp", asm_cp, "-d", str(tmp_dir), str(src)],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"javac failed:\n{proc.stdout}\n{proc.stderr}")
    return tmp_dir


def run_helper(
    cls_dir: Path, asm_cp: str, mode: str, internal_name: str, in_file: Path, out_file: Path | None = None
) -> str:
    java = find_java_tool("java")
    cp = f"{cls_dir}{';' if sys.platform == 'win32' else ':'}{asm_cp}"
    cmd = [java, "-Xverify:all", "-cp", cp, "PatchSrvhh11", mode, internal_name, str(in_file)]
    if out_file is not None:
        cmd.append(str(out_file))
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(
            f"PatchSrvhh11 {mode} {internal_name} failed:\n{proc.stdout}\n{proc.stderr}"
        )
    return proc.stdout.strip()


def process_jar(jar_path: Path, targets: tuple[str, ...], mode: str, cls_dir: Path, asm_cp: str) -> tuple[int, int]:
    if not jar_path.is_file():
        print(f"SKIP (missing): {jar_path}")
        return 0, 0
    needs_patch = 0
    patched = 0
    replacements: dict[str, bytes] = {}
    with tempfile.TemporaryDirectory(prefix="srvhh11_jar_") as td:
        tdir = Path(td)
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            for entry in targets:
                if entry not in names:
                    raise RuntimeError(f"Missing entry {entry} in {jar_path.name}")
                internal_name = entry[:-6]
                in_file = tdir / (internal_name.replace("/", "_") + ".class")
                in_file.write_bytes(zf.read(entry))
                if mode == "check":
                    res = run_helper(cls_dir, asm_cp, "check", internal_name, in_file)
                    print(f"  [{jar_path.name}] {internal_name}: {res}")
                    if res.startswith("NEEDS_PATCH"):
                        needs_patch += 1
                else:
                    out_file = tdir / (internal_name.replace("/", "_") + ".out.class")
                    res = run_helper(cls_dir, asm_cp, "apply", internal_name, in_file, out_file)
                    print(f"  [{jar_path.name}] {internal_name}: {res}")
                    if res.startswith("PATCHED"):
                        replacements[entry] = out_file.read_bytes()
                        patched += 1
        if mode == "apply" and replacements:
            before = sha256_file(jar_path)
            rewrite_jar_atomic(jar_path, replacements)
            verify_zip_integrity(jar_path)
            after = sha256_file(jar_path)
            print(f"  REWRITTEN {jar_path.name}: {len(replacements)} class(es), {before[:12]} -> {after[:12]}")
        elif mode == "apply":
            print(f"  UNCHANGED {jar_path.name}: already patched")
    return needs_patch, patched


def main() -> int:
    parser = argparse.ArgumentParser(description="srvhh-b-1 farming/bees/villagers server tick patcher")
    g = parser.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true", help="Check whether target JARs need patching")
    g.add_argument("--apply", action="store_true", help="Apply patches idempotently")
    parser.add_argument("--mods-dir", type=Path, default=DEFAULT_MODS_DIR, help="Directory containing target JARs")
    parser.add_argument("--asm-dir", type=Path, default=None, help="Directory containing OW2 ASM 9.x JARs")
    args = parser.parse_args()

    mode = "check" if args.check else "apply"
    asm_cp = find_asm_classpath(args.asm_dir)
    if not asm_cp:
        raise RuntimeError("OW2 ASM 9.x JARs not found; pass --asm-dir")

    with tempfile.TemporaryDirectory(prefix="srvhh11_build_") as td:
        cls_dir = compile_helper(Path(td), asm_cp)
        total_need = 0
        total_patched = 0
        for jar_name, targets in JAR_TARGETS.items():
            jar_path = args.mods_dir / jar_name
            need, pat = process_jar(jar_path, targets, mode, cls_dir, asm_cp)
            total_need += need
            total_patched += pat

    if mode == "check":
        if total_need > 0:
            print(f"CHECK: {total_need} class(es) need patching")
            return 1
        print("CHECK: all target classes already patched")
        return 0
    print(f"APPLY: patched {total_patched} class(es)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
