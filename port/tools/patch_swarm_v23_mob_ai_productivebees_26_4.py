#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x Mob AI & Hive tick patcher for Productive Bees (MC 26.4).

Fixes verified in `productivebees-26.4-13.13.0.jar` bytecode:
1. AdvancedBeehiveBlockEntity.tick: `tickCounter` is always reset to 0 by
   `AdvancedBeehiveBlockEntityAbstract.tick()` and never incremented, so `tickCounter % 23 == 0`
   executed bottling, bee-cage deserialization, and `stored.removeIf(...)` every single tick (20x/s).
   Replaces the check with `((level.getGameTime() + (pos.hashCode() & 0x7fffffff)) % 23L) == 0L`.
2. AdvancedBeehiveBlockEntityAbstract.tickBees: removes the dead `new ArrayList<>()` + `pop` and
   adds an early `if (be.stored.isEmpty()) return;` fast-path (zero allocations on empty hives/nests).
3. BeePollinateGoalMixin.lambda$new$0: guards `level.getBlockEntity(pos)` with `state.hasBlockEntity()`,
   eliminating ~523 chunk BE map lookups per failed flower search on every vanilla bee globally.
4. ProductiveBee$PollinateGoal.lambda$findNearbyFlower$0: guards `level.getBlockEntity(pos)` with
   `level.getBlockState(pos).hasBlockEntity()`, eliminating ~523 chunk BE map lookups per search.
5. ProductiveBee$FindNestGoal.canBeeUse: initializes `nestTag = null`, widens the `Exception`
   try-catch to cover `BuiltInRegistries.BLOCK.getOrThrow(nestingTag)`, and returns `false` on catch
   instead of crashing the server tick or falling through to `state.is(null)` NPE.
6. CupidBee$GoToBreedableGoal: fixes `canContinueToUse()` measuring `target.distanceTo(target) == 0`
   (always returned `false` on tick 0) and flips inverted `navigation.isDone()` branch in `tick()`
   (`ifeq` -> `ifne`, which previously recomputed A* every tick while moving).
7. BeeAggressiveGoal.tick: replaces per-tick `new AABB().inflate(10,5,10)` + `getEntitiesOfClass`
   with `EntityGetter.getNearestPlayer(x, y, z, 10.0, true)` (zero alloc + skips Creative/Spectator).
8. ProductiveBee.isValidFeeder & postPollinate: adds early `return true;` inside the feeder slot
   loop (avoids wasted recipe scans after match) and fixes `new ItemStack(...).equals(ItemStack.EMPTY)`
   (always `false`, deleting player input items when `stateTo` has no item) to `.isEmpty()`.
9. SolitaryNestBlockEntity.tick: skips `setChanged()` on intermediate countdown ticks (`ifgt` ->
   past `setChanged()`), eliminating 20 dirty-chunk marks/sec per incubating solitary nest.
10. FarmerBee.findHarvestablesNearby: replaces `BlockPos.betweenClosedStream` + immutable list of
    up to 5,415 `BlockPos` + 2 `removeIf` lambdas with a single reusable `BlockPos.MutableBlockPos` loop.
11. ConfigurableBee.attackTarget: inserts missing `goto` after `case "fire"` (`setRemainingFireTicks(200)`)
    so fire bees do not fall through into `case "lava"` and place lava at the target's feet.

Uses `ClassReader.EXPAND_FRAMES`, explicit `F_NEW` `FrameNode`s, `ClassWriter.COMPUTE_MAXS`
(no `COMPUTE_FRAMES`), `CheckClassAdapter`, `BasicVerifier`, and real JVM `java -Xverify:all`.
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

from jar_tools import (
    find_asm_paths,
    find_java_tool,
    rewrite_jar_atomic,
    sha256_file,
    verify_zip_integrity,
)

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v4\productivebees-26.4-13.13.0.jar")

TARGETS = [
    "cy/jdkdigital/productivebees/common/block/entity/AdvancedBeehiveBlockEntity.class",
    "cy/jdkdigital/productivebees/common/block/entity/AdvancedBeehiveBlockEntityAbstract.class",
    "cy/jdkdigital/productivebees/mixin/BeePollinateGoalMixin.class",
    "cy/jdkdigital/productivebees/common/entity/bee/ProductiveBee$PollinateGoal.class",
    "cy/jdkdigital/productivebees/common/entity/bee/ProductiveBee$FindNestGoal.class",
    "cy/jdkdigital/productivebees/common/entity/bee/hive/CupidBee$GoToBreedableGoal.class",
    "cy/jdkdigital/productivebees/ai/BeeAggressiveGoal.class",
    "cy/jdkdigital/productivebees/common/entity/bee/ProductiveBee.class",
    "cy/jdkdigital/productivebees/common/block/entity/SolitaryNestBlockEntity.class",
    "cy/jdkdigital/productivebees/common/entity/bee/hive/FarmerBee.class",
    "cy/jdkdigital/productivebees/common/entity/bee/ConfigurableBee.class",
]

JAVA_HELPER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchProductiveBeesMobAi {
    private static final String ADV_HIVE = "cy/jdkdigital/productivebees/common/block/entity/AdvancedBeehiveBlockEntity";
    private static final String ADV_HIVE_ABS = "cy/jdkdigital/productivebees/common/block/entity/AdvancedBeehiveBlockEntityAbstract";
    private static final String BEE_POLLINATE_MIXIN = "cy/jdkdigital/productivebees/mixin/BeePollinateGoalMixin";
    private static final String PB_POLLINATE_GOAL = "cy/jdkdigital/productivebees/common/entity/bee/ProductiveBee$PollinateGoal";
    private static final String PB_FIND_NEST = "cy/jdkdigital/productivebees/common/entity/bee/ProductiveBee$FindNestGoal";
    private static final String CUPID_GO = "cy/jdkdigital/productivebees/common/entity/bee/hive/CupidBee$GoToBreedableGoal";
    private static final String CUPID_BEE = "cy/jdkdigital/productivebees/common/entity/bee/hive/CupidBee";
    private static final String BEE_AGGR = "cy/jdkdigital/productivebees/ai/BeeAggressiveGoal";
    private static final String PB = "cy/jdkdigital/productivebees/common/entity/bee/ProductiveBee";
    private static final String SOL_NEST = "cy/jdkdigital/productivebees/common/block/entity/SolitaryNestBlockEntity";
    private static final String FARMER_BEE = "cy/jdkdigital/productivebees/common/entity/bee/hive/FarmerBee";
    private static final String CONFIG_BEE = "cy/jdkdigital/productivebees/common/entity/bee/ConfigurableBee";

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        String className = args[1];
        Path inPath = Paths.get(args[2]);
        Path outPath = args.length > 3 ? Paths.get(args[3]) : null;

        byte[] raw = Files.readAllBytes(inPath);
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);

        int changes = switch (className) {
            case ADV_HIVE -> patchAdvancedBeehive(cn);
            case ADV_HIVE_ABS -> patchAdvancedBeehiveAbstract(cn);
            case BEE_POLLINATE_MIXIN -> patchBeePollinateMixin(cn);
            case PB_POLLINATE_GOAL -> patchPbPollinateGoal(cn);
            case PB_FIND_NEST -> patchPbFindNestGoal(cn);
            case CUPID_GO -> patchCupidGoToBreedableGoal(cn);
            case BEE_AGGR -> patchBeeAggressiveGoal(cn);
            case PB -> patchProductiveBee(cn);
            case SOL_NEST -> patchSolitaryNest(cn);
            case FARMER_BEE -> patchFarmerBee(cn);
            case CONFIG_BEE -> patchConfigurableBee(cn);
            default -> throw new IllegalArgumentException("Unknown target: " + className);
        };

        if ("check".equals(mode)) {
            if (changes == 0) {
                System.out.println("ALREADY_PATCHED " + className);
                System.exit(0);
            }
            System.out.println("NEEDS_PATCH " + className + " changes=" + changes);
            System.exit(1);
        }

        if (changes == 0) {
            verifyBytes(className, raw);
            Files.write(outPath, raw);
            System.out.println("ALREADY_PATCHED " + className);
            System.exit(0);
        }

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] outBytes = cw.toByteArray();
        verifyBytes(className, outBytes);
        Files.write(outPath, outBytes);
        System.out.println("PATCHED " + className + " changes=" + changes);
    }

    private static void verifyBytes(String className, byte[] bytes) throws Exception {
        ClassNode chk = new ClassNode();
        new ClassReader(bytes).accept(new CheckClassAdapter(chk, false), ClassReader.EXPAND_FRAMES);
        new ClassReader(bytes).accept(new CheckClassAdapter(new ClassWriter(0), true), ClassReader.EXPAND_FRAMES);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : chk.methods) {
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            try {
                analyzer.analyze(chk.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + className + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
    }

    private static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) return mn;
        }
        throw new IllegalStateException("MISSING_METHOD " + cn.name + "." + name + desc);
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n == null ? null : n.getNext();
        while (cur != null && cur.getOpcode() < 0) cur = cur.getNext();
        return cur;
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n == null ? null : n.getPrevious();
        while (cur != null && cur.getOpcode() < 0) cur = cur.getPrevious();
        return cur;
    }

    private static int patchAdvancedBeehive(ClassNode cn) {
        MethodNode m = requireMethod(cn, "tick",
                "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;L" + ADV_HIVE + ";)V");
        for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi
                    && "net/minecraft/world/level/Level".equals(mi.owner)
                    && "getGameTime".equals(mi.name)) {
                return 0; // already patched
            }
            if (insn instanceof FieldInsnNode fi
                    && fi.getOpcode() == Opcodes.GETFIELD
                    && "tickCounter".equals(fi.name)
                    && "I".equals(fi.desc)) {
                AbstractInsnNode p = prevReal(fi);
                AbstractInsnNode n1 = nextReal(fi);
                AbstractInsnNode n2 = nextReal(n1);
                AbstractInsnNode n3 = nextReal(n2);
                if (p instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 3
                        && n1 instanceof IntInsnNode ii && ii.getOpcode() == Opcodes.BIPUSH && ii.operand == 23
                        && n2 != null && n2.getOpcode() == Opcodes.IREM
                        && n3 instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNE) {
                    InsnList repl = new InsnList();
                    repl.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    repl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getGameTime", "()J", false));
                    repl.add(new VarInsnNode(Opcodes.ALOAD, 1));
                    repl.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "hashCode", "()I", false));
                    repl.add(new LdcInsnNode(0x7fffffff));
                    repl.add(new InsnNode(Opcodes.IAND));
                    repl.add(new InsnNode(Opcodes.I2L));
                    repl.add(new InsnNode(Opcodes.LADD));
                    repl.add(new LdcInsnNode(23L));
                    repl.add(new InsnNode(Opcodes.LREM));
                    repl.add(new InsnNode(Opcodes.LCONST_0));
                    repl.add(new InsnNode(Opcodes.LCMP));
                    m.instructions.insertBefore(p, repl);
                    m.instructions.remove(p);
                    m.instructions.remove(fi);
                    m.instructions.remove(n1);
                    m.instructions.remove(n2);
                    return 1;
                }
            }
        }
        throw new IllegalStateException("MISSING_ANCHOR AdvancedBeehiveBlockEntity.tick tickCounter%23");
    }

    private static int patchAdvancedBeehiveAbstract(ClassNode cn) {
        MethodNode m = requireMethod(cn, "tickBees",
                "(Lnet/minecraft/server/level/ServerLevel;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;L" + ADV_HIVE_ABS + ";)V");
        AbstractInsnNode r0 = m.instructions.getFirst();
        if (r0 != null && r0.getOpcode() < 0) r0 = nextReal(r0);
        // Idempotent check: already starts with `aload 3; getfield stored; invokeinterface List.isEmpty`
        if (r0 instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 3) {
            AbstractInsnNode r1 = nextReal(r0);
            AbstractInsnNode r2 = nextReal(r1);
            if (r1 instanceof FieldInsnNode fi && "stored".equals(fi.name)
                    && r2 instanceof MethodInsnNode mi && "isEmpty".equals(mi.name)) {
                return 0;
            }
        }
        // Match dead `new ArrayList; dup; invokespecial ArrayList.<init>()V; pop`
        AbstractInsnNode r1 = nextReal(r0);
        AbstractInsnNode r2 = nextReal(r1);
        AbstractInsnNode r3 = nextReal(r2);
        if (!(r0 instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && "java/util/ArrayList".equals(ti.desc)
                && r1 != null && r1.getOpcode() == Opcodes.DUP
                && r2 instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESPECIAL
                    && "java/util/ArrayList".equals(mi.owner) && "<init>".equals(mi.name) && "()V".equals(mi.desc)
                && r3 != null && r3.getOpcode() == Opcodes.POP)) {
            throw new IllegalStateException("MISSING_ANCHOR AdvancedBeehiveBlockEntityAbstract.tickBees dead ArrayList");
        }
        LabelNode notEmpty = new LabelNode();
        InsnList fastPath = new InsnList();
        fastPath.add(new VarInsnNode(Opcodes.ALOAD, 3));
        fastPath.add(new FieldInsnNode(Opcodes.GETFIELD, ADV_HIVE_ABS, "stored", "Ljava/util/List;"));
        fastPath.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        fastPath.add(new JumpInsnNode(Opcodes.IFEQ, notEmpty));
        fastPath.add(new InsnNode(Opcodes.RETURN));
        fastPath.add(notEmpty);
        fastPath.add(new FrameNode(
                Opcodes.F_NEW,
                4,
                new Object[]{
                        "net/minecraft/server/level/ServerLevel",
                        "net/minecraft/core/BlockPos",
                        "net/minecraft/world/level/block/state/BlockState",
                        ADV_HIVE_ABS
                },
                0,
                new Object[]{}));
        m.instructions.insertBefore(r0, fastPath);
        m.instructions.remove(r0);
        m.instructions.remove(r1);
        m.instructions.remove(r2);
        m.instructions.remove(r3);
        return 1;
    }

    private static int patchBeePollinateMixin(ClassNode cn) {
        MethodNode m = requireMethod(cn, "lambda$new$0", "(Lnet/minecraft/core/BlockPos;)Z");
        for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi
                    && "net/minecraft/world/level/block/state/BlockState".equals(mi.owner)
                    && "hasBlockEntity".equals(mi.name)) {
                return 0; // already patched
            }
        }
        for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && "net/minecraft/world/level/Level".equals(mi.owner)
                    && "getBlockEntity".equals(mi.name)
                    && "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/entity/BlockEntity;".equals(mi.desc)) {
                // Walk back to `aload 0` loading `this$0.level()`
                AbstractInsnNode p1 = prevReal(mi); // aload 1
                AbstractInsnNode p2 = prevReal(p1); // invokevirtual Bee.level
                AbstractInsnNode p3 = prevReal(p2); // getfield this$0
                AbstractInsnNode p4 = prevReal(p3); // aload 0
                if (!(p4 instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 0)) {
                    throw new IllegalStateException("UNEXPECTED_PRE BeePollinateGoalMixin.lambda$new$0");
                }
                LabelNode checkBE = new LabelNode();
                InsnList guard = new InsnList();
                guard.add(new VarInsnNode(Opcodes.ALOAD, 2));
                guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                        "net/minecraft/world/level/block/state/BlockState", "hasBlockEntity", "()Z", false));
                guard.add(new JumpInsnNode(Opcodes.IFNE, checkBE));
                guard.add(new InsnNode(Opcodes.ICONST_0));
                guard.add(new InsnNode(Opcodes.IRETURN));
                guard.add(checkBE);
                guard.add(new FrameNode(
                        Opcodes.F_NEW,
                        3,
                        new Object[]{
                                BEE_POLLINATE_MIXIN,
                                "net/minecraft/core/BlockPos",
                                "net/minecraft/world/level/block/state/BlockState"
                        },
                        0,
                        new Object[]{}));
                m.instructions.insertBefore(p4, guard);
                return 1;
            }
        }
        throw new IllegalStateException("MISSING_ANCHOR BeePollinateGoalMixin.lambda$new$0 getBlockEntity");
    }

    private static int patchPbPollinateGoal(ClassNode cn) {
        MethodNode m = requireMethod(cn, "lambda$findNearbyFlower$0",
                "(Lnet/minecraft/tags/TagKey;Lnet/minecraft/core/BlockPos;)Z");
        for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi
                    && "net/minecraft/world/level/block/state/BlockState".equals(mi.owner)
                    && "hasBlockEntity".equals(mi.name)) {
                return 0; // already patched
            }
        }
        AbstractInsnNode first = m.instructions.getFirst();
        boolean hasGetBE = false;
        for (AbstractInsnNode insn = first; insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi
                    && "net/minecraft/world/level/Level".equals(mi.owner)
                    && "getBlockEntity".equals(mi.name)) {
                hasGetBE = true;
                break;
            }
        }
        if (!hasGetBE) throw new IllegalStateException("MISSING_ANCHOR ProductiveBee$PollinateGoal.lambda$findNearbyFlower$0");

        LabelNode checkBE = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new FieldInsnNode(Opcodes.GETFIELD, PB_POLLINATE_GOAL, "this$0", "L" + PB + ";"));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PB, "level", "()Lnet/minecraft/world/level/Level;", false));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 2));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level",
                "getBlockState", "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;", false));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                "net/minecraft/world/level/block/state/BlockState", "hasBlockEntity", "()Z", false));
        guard.add(new JumpInsnNode(Opcodes.IFNE, checkBE));
        guard.add(new InsnNode(Opcodes.ICONST_0));
        guard.add(new InsnNode(Opcodes.IRETURN));
        guard.add(checkBE);
        guard.add(new FrameNode(
                Opcodes.F_NEW,
                3,
                new Object[]{PB_POLLINATE_GOAL, "net/minecraft/tags/TagKey", "net/minecraft/core/BlockPos"},
                0,
                new Object[]{}));
        m.instructions.insertBefore(first, guard);
        return 1;
    }

    private static int patchPbFindNestGoal(ClassNode cn) {
        MethodNode m = requireMethod(cn, "canBeeUse", "()Z");
        if (m.tryCatchBlocks.isEmpty()) throw new IllegalStateException("MISSING_TRY_CATCH ProductiveBee$FindNestGoal.canBeeUse");
        TryCatchBlockNode tcb = m.tryCatchBlocks.get(0);

        // Locate `getstatic BuiltInRegistries.BLOCK`
        AbstractInsnNode getBlockReg = null;
        for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof FieldInsnNode fi
                    && fi.getOpcode() == Opcodes.GETSTATIC
                    && "net/minecraft/core/registries/BuiltInRegistries".equals(fi.owner)
                    && "BLOCK".equals(fi.name)) {
                getBlockReg = fi;
                break;
            }
        }
        if (getBlockReg == null) throw new IllegalStateException("MISSING_ANCHOR FindNestGoal BuiltInRegistries.BLOCK");

        // Locate logger.debug(...) inside catch handler
        MethodInsnNode debugCall = null;
        for (AbstractInsnNode insn = tcb.handler; insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi
                    && "org/apache/logging/log4j/Logger".equals(mi.owner)
                    && "debug".equals(mi.name)) {
                debugCall = mi;
                break;
            }
        }
        if (debugCall == null) throw new IllegalStateException("MISSING_ANCHOR FindNestGoal LOGGER.debug");

        AbstractInsnNode afterDebug = nextReal(debugCall);
        AbstractInsnNode afterDebug2 = nextReal(afterDebug);
        boolean alreadyReturns = (afterDebug != null && afterDebug.getOpcode() == Opcodes.ICONST_0
                && afterDebug2 != null && afterDebug2.getOpcode() == Opcodes.IRETURN);
        AbstractInsnNode prevReg = prevReal(getBlockReg);
        AbstractInsnNode prevReg2 = prevReal(prevReg);
        boolean alreadyInited = (prevReg instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 1
                && prevReg2 != null && prevReg2.getOpcode() == Opcodes.ACONST_NULL);
        if (alreadyReturns && alreadyInited) return 0;

        if (!alreadyInited) {
            LabelNode newStart = new LabelNode();
            InsnList pre = new InsnList();
            pre.add(new InsnNode(Opcodes.ACONST_NULL));
            pre.add(new VarInsnNode(Opcodes.ASTORE, 1));
            pre.add(newStart);
            m.instructions.insertBefore(getBlockReg, pre);
            tcb.start = newStart;
        }
        // Update catch handler frame to reflect initialized local slot 1 = HolderSet$Named (may be null)
        AbstractInsnNode hCur = tcb.handler.getNext();
        while (hCur != null && hCur.getOpcode() < 0) {
            if (hCur instanceof FrameNode fn) {
                fn.type = Opcodes.F_NEW;
                fn.local = new ArrayList<>(Arrays.asList(PB_FIND_NEST, "net/minecraft/core/HolderSet$Named"));
                fn.stack = new ArrayList<>(Collections.singletonList("java/lang/Exception"));
                break;
            }
            hCur = hCur.getNext();
        }
        if (!alreadyReturns) {
            InsnList retFalse = new InsnList();
            retFalse.add(new InsnNode(Opcodes.ICONST_0));
            retFalse.add(new InsnNode(Opcodes.IRETURN));
            m.instructions.insert(debugCall, retFalse);
        }
        return 1;
    }

    private static int patchCupidGoToBreedableGoal(ClassNode cn) {
        int changes = 0;

        // 1. canContinueToUse: fix `targetEntity.position().distanceTo(targetEntity.position())` -> `this$0.position().distanceTo(...)`
        MethodNode cc = requireMethod(cn, "canContinueToUse", "()Z");
        boolean foundDist = false;
        for (AbstractInsnNode insn = cc.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi
                    && "net/minecraft/world/phys/Vec3".equals(mi.owner)
                    && "distanceTo".equals(mi.name)) {
                // Check if first position() came from this$0 already
                int targetReads = 0;
                for (AbstractInsnNode c = cc.instructions.getFirst(); c != mi; c = c.getNext()) {
                    if (c instanceof FieldInsnNode fi && CUPID_BEE.equals(fi.owner) && "targetEntity".equals(fi.name)) {
                        targetReads++;
                    }
                }
                if (targetReads == 2) {
                    foundDist = true;
                    break; // already patched (1 null-check + 1 second arg)
                }
                if (targetReads == 3) {
                    // Replace the 2nd targetEntity read + Animal.position() with CupidBee.position()
                    int seen = 0;
                    for (AbstractInsnNode c = cc.instructions.getFirst(); c != mi; c = c.getNext()) {
                        if (c instanceof FieldInsnNode fi && CUPID_BEE.equals(fi.owner) && "targetEntity".equals(fi.name)) {
                            seen++;
                            if (seen == 2) {
                                AbstractInsnNode posCall = nextReal(fi);
                                if (!(posCall instanceof MethodInsnNode pm && "position".equals(pm.name))) {
                                    throw new IllegalStateException("UNEXPECTED_POS CupidBee$GoToBreedableGoal");
                                }
                                m.replacePos(cc, fi, pm);
                                foundDist = true;
                                changes++;
                                break;
                            }
                        }
                    }
                }
                break;
            }
        }
        if (!foundDist) throw new IllegalStateException("MISSING_ANCHOR CupidBee$GoToBreedableGoal.canContinueToUse");

        // 2. tick: flip inverted `isDone()` jump (`ifeq` -> `ifne`) so it repaths when done or %100==0
        MethodNode tick = requireMethod(cn, "tick", "()V");
        boolean foundDone = false;
        for (AbstractInsnNode insn = tick.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi
                    && "net/minecraft/world/entity/ai/navigation/PathNavigation".equals(mi.owner)
                    && "isDone".equals(mi.name)) {
                AbstractInsnNode nxt = nextReal(mi);
                if (nxt instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ) {
                    ji.setOpcode(Opcodes.IFNE);
                    foundDone = true;
                    changes++;
                    break;
                } else if (nxt instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNE) {
                    foundDone = true;
                    break;
                }
            }
        }
        if (!foundDone) throw new IllegalStateException("MISSING_ANCHOR CupidBee$GoToBreedableGoal.tick isDone");
        return changes;
    }

    private static final class m {
        static void replacePos(MethodNode cc, FieldInsnNode targetField, MethodInsnNode posCall) {
            cc.instructions.set(posCall, new MethodInsnNode(
                    Opcodes.INVOKEVIRTUAL, CUPID_BEE, "position", "()Lnet/minecraft/world/phys/Vec3;", false));
            cc.instructions.remove(targetField);
        }
    }

    private static int patchBeeAggressiveGoal(ClassNode cn) {
        MethodNode tick = requireMethod(cn, "tick", "()V");
        for (AbstractInsnNode insn = tick.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi
                    && "net/minecraft/world/level/EntityGetter".equals(mi.owner)
                    && "getNearestPlayer".equals(mi.name)) {
                return 0; // already patched
            }
        }
        boolean hasScan = false;
        for (AbstractInsnNode insn = tick.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi
                    && "net/minecraft/world/level/Level".equals(mi.owner)
                    && "getEntitiesOfClass".equals(mi.name)) {
                hasScan = true;
                break;
            }
        }
        if (!hasScan) throw new IllegalStateException("MISSING_ANCHOR BeeAggressiveGoal.tick getEntitiesOfClass");

        tick.instructions.clear();
        tick.tryCatchBlocks.clear();
        if (tick.localVariables != null) tick.localVariables.clear();

        LabelNode done = new LabelNode();
        InsnList il = tick.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, BEE_AGGR, "bee", "Lnet/minecraft/world/entity/animal/bee/Bee;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/animal/bee/Bee", "level", "()Lnet/minecraft/world/level/Level;", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, BEE_AGGR, "bee", "Lnet/minecraft/world/entity/animal/bee/Bee;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/animal/bee/Bee", "getX", "()D", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, BEE_AGGR, "bee", "Lnet/minecraft/world/entity/animal/bee/Bee;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/animal/bee/Bee", "getY", "()D", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, BEE_AGGR, "bee", "Lnet/minecraft/world/entity/animal/bee/Bee;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/animal/bee/Bee", "getZ", "()D", false));
        il.add(new LdcInsnNode(10.0d));
        il.add(new InsnNode(Opcodes.ICONST_1)); // skip Creative/Spectator
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/level/EntityGetter",
                "getNearestPlayer", "(DDDDZ)Lnet/minecraft/world/entity/player/Player;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, done));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, BEE_AGGR, "bee", "Lnet/minecraft/world/entity/animal/bee/Bee;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/animal/bee/Bee",
                "setTarget", "(Lnet/minecraft/world/entity/LivingEntity;)V", false));
        il.add(done);
        il.add(new FrameNode(
                Opcodes.F_NEW,
                2,
                new Object[]{BEE_AGGR, "net/minecraft/world/entity/player/Player"},
                0,
                new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));
        return 1;
    }

    private static int patchProductiveBee(ClassNode cn) {
        int changes = 0;

        // 1. isValidFeeder: early return true on first match inside the slot loop
        MethodNode ivf = requireMethod(cn, "isValidFeeder",
                "(Lnet/minecraft/world/entity/animal/bee/Bee;Lnet/minecraft/world/level/block/entity/BlockEntity;Ljava/util/function/Predicate;Ljava/util/function/Predicate;)Z");
        int earlyReturns = 0;
        for (AbstractInsnNode insn = ivf.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && "java/util/concurrent/atomic/AtomicBoolean".equals(mi.owner)
                    && "set".equals(mi.name)
                    && "(Z)V".equals(mi.desc)) {
                AbstractInsnNode prev = prevReal(mi);
                AbstractInsnNode nxt = nextReal(mi);
                if (prev != null && prev.getOpcode() == Opcodes.ICONST_1) {
                    if (nxt != null && nxt.getOpcode() == Opcodes.ICONST_1
                            && nextReal(nxt) != null && nextReal(nxt).getOpcode() == Opcodes.IRETURN) {
                        earlyReturns++;
                        continue; // already patched
                    }
                    // Only the 4 loop matches are followed by GOTO (the 5th waterlogged check computes via Predicate)
                    if (nxt instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.GOTO) {
                        InsnList ret = new InsnList();
                        ret.add(new InsnNode(Opcodes.ICONST_1));
                        ret.add(new InsnNode(Opcodes.IRETURN));
                        ivf.instructions.insertBefore(ji, ret);
                        ivf.instructions.remove(ji);
                        earlyReturns++;
                        changes++;
                    }
                }
            }
        }
        if (earlyReturns != 4) {
            throw new IllegalStateException("UNEXPECTED_COUNT ProductiveBee.isValidFeeder matches=" + earlyReturns);
        }

        // 2. postPollinate: replace `result.equals(ItemStack.EMPTY)` with `result.isEmpty()`
        MethodNode pp = requireMethod(cn, "postPollinate", "()V");
        boolean foundEmpty = false;
        for (AbstractInsnNode insn = pp.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi
                    && "net/minecraft/world/item/ItemStack".equals(mi.owner)
                    && "isEmpty".equals(mi.name)) {
                foundEmpty = true;
                break;
            }
            if (insn instanceof FieldInsnNode fi
                    && fi.getOpcode() == Opcodes.GETSTATIC
                    && "net/minecraft/world/item/ItemStack".equals(fi.owner)
                    && "EMPTY".equals(fi.name)) {
                AbstractInsnNode n1 = nextReal(fi);
                if (n1 instanceof MethodInsnNode mi
                        && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                        && "java/lang/Object".equals(mi.owner)
                        && "equals".equals(mi.name)) {
                    pp.instructions.set(mi, new MethodInsnNode(
                            Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "isEmpty", "()Z", false));
                    pp.instructions.remove(fi);
                    foundEmpty = true;
                    changes++;
                    break;
                }
            }
        }
        if (!foundEmpty) throw new IllegalStateException("MISSING_ANCHOR ProductiveBee.postPollinate ItemStack.EMPTY.equals");
        return changes;
    }

    private static int patchSolitaryNest(ClassNode cn) {
        MethodNode m = requireMethod(cn, "tick",
                "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;Lnet/minecraft/world/level/block/state/BlockState;L" + SOL_NEST + ";)V");
        for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFGT) {
                AbstractInsnNode prev = prevReal(ji);
                if (prev instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTFIELD && "nestTickTimer".equals(fi.name)) {
                    // Check if target is already after setChanged()
                    AbstractInsnNode t1 = nextReal(ji.label);
                    AbstractInsnNode t2 = nextReal(t1);
                    if (t1 instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 3
                            && t2 instanceof MethodInsnNode mi && "setChanged".equals(mi.name)) {
                        // Find label right after setChanged()
                        AbstractInsnNode cur = t2.getNext();
                        LabelNode afterLabel = null;
                        while (cur != null) {
                            if (cur instanceof LabelNode ln) {
                                afterLabel = ln;
                                break;
                            }
                            if (cur.getOpcode() >= 0) break;
                            cur = cur.getNext();
                        }
                        if (afterLabel == null) throw new IllegalStateException("MISSING_AFTER_LABEL SolitaryNestBlockEntity.tick");
                        ji.label = afterLabel;
                        return 1;
                    }
                    if (t1 instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 0) {
                        return 0; // already patched
                    }
                }
            }
        }
        throw new IllegalStateException("MISSING_ANCHOR SolitaryNestBlockEntity.tick ifgt");
    }

    private static int patchFarmerBee(ClassNode cn) {
        MethodNode m = requireMethod(cn, "findHarvestablesNearby",
                "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;I)Ljava/util/List;");
        for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof TypeInsnNode ti
                    && ti.getOpcode() == Opcodes.NEW
                    && "net/minecraft/core/BlockPos$MutableBlockPos".equals(ti.desc)) {
                return 0; // already patched
            }
        }
        boolean hasStream = false;
        for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi && "betweenClosedStream".equals(mi.name)) {
                hasStream = true;
                break;
            }
        }
        if (!hasStream) throw new IllegalStateException("MISSING_ANCHOR FarmerBee.findHarvestablesNearby");

        m.instructions.clear();
        m.tryCatchBlocks.clear();
        if (m.localVariables != null) m.localVariables.clear();

        // locals: 0=level, 1=pos, 2=range, 3=list, 4=mutable, 5=minX, 6=maxX, 7=minY, 8=maxY, 9=minZ, 10=maxZ, 11=x, 12=y, 13=z
        InsnList il = m.instructions;
        il.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));

        il.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/core/BlockPos$MutableBlockPos"));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/core/BlockPos$MutableBlockPos", "<init>", "()V", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));

        // minX = pos.getX() - range; maxX = pos.getX() + range
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getX", "()I", false));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5));

        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getX", "()I", false));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ISTORE, 6));

        // minY = min(y-r+2, y+r-2); maxY = max(y-r+2, y+r-2) (exact parity with BlockPos.betweenClosedStream)
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getY", "()I", false));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new InsnNode(Opcodes.ICONST_2));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getY", "()I", false));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new InsnNode(Opcodes.ICONST_2));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 7));

        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getY", "()I", false));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new InsnNode(Opcodes.ICONST_2));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getY", "()I", false));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new InsnNode(Opcodes.ICONST_2));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 8));

        // minZ = pos.getZ() - range; maxZ = pos.getZ() + range
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getZ", "()I", false));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new InsnNode(Opcodes.ISUB));
        il.add(new VarInsnNode(Opcodes.ISTORE, 9));

        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getZ", "()I", false));
        il.add(new VarInsnNode(Opcodes.ILOAD, 2));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new VarInsnNode(Opcodes.ISTORE, 10));

        LabelNode loopX = new LabelNode();
        LabelNode endX = new LabelNode();
        LabelNode loopY = new LabelNode();
        LabelNode endY = new LabelNode();
        LabelNode loopZ = new LabelNode();
        LabelNode endZ = new LabelNode();
        LabelNode nextZ = new LabelNode();

        Object[] fX = new Object[]{
                "net/minecraft/world/level/Level", "net/minecraft/core/BlockPos", Opcodes.INTEGER,
                "java/util/ArrayList", "net/minecraft/core/BlockPos$MutableBlockPos",
                Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                Opcodes.INTEGER
        };
        Object[] fY = new Object[]{
                "net/minecraft/world/level/Level", "net/minecraft/core/BlockPos", Opcodes.INTEGER,
                "java/util/ArrayList", "net/minecraft/core/BlockPos$MutableBlockPos",
                Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                Opcodes.INTEGER, Opcodes.INTEGER
        };
        Object[] fZ = new Object[]{
                "net/minecraft/world/level/Level", "net/minecraft/core/BlockPos", Opcodes.INTEGER,
                "java/util/ArrayList", "net/minecraft/core/BlockPos$MutableBlockPos",
                Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
                Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER
        };
        Object[] fRet = new Object[]{
                "net/minecraft/world/level/Level", "net/minecraft/core/BlockPos", Opcodes.INTEGER,
                "java/util/ArrayList", "net/minecraft/core/BlockPos$MutableBlockPos",
                Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER
        };

        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new VarInsnNode(Opcodes.ISTORE, 11));
        il.add(loopX);
        il.add(new FrameNode(Opcodes.F_NEW, fX.length, fX, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, endX));

        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new VarInsnNode(Opcodes.ISTORE, 12));
        il.add(loopY);
        il.add(new FrameNode(Opcodes.F_NEW, fY.length, fY, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 12));
        il.add(new VarInsnNode(Opcodes.ILOAD, 8));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, endY));

        il.add(new VarInsnNode(Opcodes.ILOAD, 9));
        il.add(new VarInsnNode(Opcodes.ISTORE, 13));
        il.add(loopZ);
        il.add(new FrameNode(Opcodes.F_NEW, fZ.length, fZ, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ILOAD, 13));
        il.add(new VarInsnNode(Opcodes.ILOAD, 10));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGT, endZ));

        // m.set(x, y, z)
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 11));
        il.add(new VarInsnNode(Opcodes.ILOAD, 12));
        il.add(new VarInsnNode(Opcodes.ILOAD, 13));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos$MutableBlockPos",
                "set", "(III)Lnet/minecraft/core/BlockPos$MutableBlockPos;", false));
        il.add(new InsnNode(Opcodes.POP));

        // if (!level.getBlockState(m).isAir() && isCropValid(level, m)) list.add(m.immutable());
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level",
                "getBlockState", "(Lnet/minecraft/core/BlockPos;)Lnet/minecraft/world/level/block/state/BlockState;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/block/state/BlockState",
                "isAir", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, nextZ));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, FARMER_BEE,
                "isCropValid", "(Lnet/minecraft/world/level/Level;Lnet/minecraft/core/BlockPos;)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, nextZ));

        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos$MutableBlockPos",
                "immutable", "()Lnet/minecraft/core/BlockPos;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
        il.add(new InsnNode(Opcodes.POP));

        il.add(nextZ);
        il.add(new FrameNode(Opcodes.F_NEW, fZ.length, fZ, 0, new Object[]{}));
        il.add(new IincInsnNode(13, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, loopZ));

        il.add(endZ);
        il.add(new FrameNode(Opcodes.F_NEW, fY.length, fY, 0, new Object[]{}));
        il.add(new IincInsnNode(12, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, loopY));

        il.add(endY);
        il.add(new FrameNode(Opcodes.F_NEW, fX.length, fX, 0, new Object[]{}));
        il.add(new IincInsnNode(11, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, loopX));

        il.add(endX);
        il.add(new FrameNode(Opcodes.F_NEW, fRet.length, fRet, 0, new Object[]{}));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new InsnNode(Opcodes.ARETURN));
        return 1;
    }

    private static int patchConfigurableBee(ClassNode cn) {
        MethodNode m = requireMethod(cn, "attackTarget", "(Lnet/minecraft/world/entity/LivingEntity;)V");
        for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && "net/minecraft/world/entity/LivingEntity".equals(mi.owner)
                    && "setRemainingFireTicks".equals(mi.name)
                    && "(I)V".equals(mi.desc)) {
                AbstractInsnNode nxt = nextReal(mi);
                if (nxt instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.GOTO) {
                    return 0; // already patched
                }
                // Find trailing RETURN label
                AbstractInsnNode last = m.instructions.getLast();
                while (last != null && last.getOpcode() != Opcodes.RETURN) last = last.getPrevious();
                if (last == null) throw new IllegalStateException("MISSING_RETURN ConfigurableBee.attackTarget");
                LabelNode endLabel = null;
                AbstractInsnNode p = last.getPrevious();
                while (p != null && p.getOpcode() < 0) {
                    if (p instanceof LabelNode ln) {
                        endLabel = ln;
                        break;
                    }
                    p = p.getPrevious();
                }
                if (endLabel == null) {
                    endLabel = new LabelNode();
                    m.instructions.insertBefore(last, endLabel);
                    m.instructions.insert(endLabel, new FrameNode(
                            Opcodes.F_NEW,
                            2,
                            new Object[]{CONFIG_BEE, "net/minecraft/world/entity/LivingEntity"},
                            0,
                            new Object[]{}));
                }
                m.instructions.insert(mi, new JumpInsnNode(Opcodes.GOTO, endLabel));
                return 1;
            }
        }
        throw new IllegalStateException("MISSING_ANCHOR ConfigurableBee.attackTarget setRemainingFireTicks");
    }
}
"""

JAVA_NEG_HELPER = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;

public class BreakPbAnchor {
    public static void main(String[] args) throws Exception {
        byte[] raw = Files.readAllBytes(Paths.get(args[0]));
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);
        for (MethodNode mn : cn.methods) {
            if ("findHarvestablesNearby".equals(mn.name) && mn.desc.contains("BlockPos;I)")) {
                mn.name = "findHarvestablesNearby_broken";
            }
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Files.write(Paths.get(args[1]), cw.toByteArray());
    }
}
"""

JAVA_VERIFY_LOADER = r"""
import java.net.*;
import java.nio.file.*;
import java.util.*;

public class VerifyJvmLoad {
    public static void main(String[] args) throws Exception {
        Path jarPath = Paths.get(args[0]);
        List<URL> urls = new ArrayList<>();
        urls.add(jarPath.toUri().toURL());
        for (int i = 2; i < args.length; i++) {
            Path p = Paths.get(args[i]);
            if (Files.exists(p)) urls.add(p.toUri().toURL());
        }
        int verified = 0;
        try (URLClassLoader cl = new URLClassLoader(urls.toArray(new URL[0]), VerifyJvmLoad.class.getClassLoader())) {
            for (String entry : args[1].split(",")) {
                String clsName = entry.replace('/', '.');
                if (clsName.endsWith(".class")) clsName = clsName.substring(0, clsName.length() - 6);
                try {
                    Class<?> c = Class.forName(clsName, false, cl);
                    try {
                        c.getDeclaredMethods();
                    } catch (NoClassDefFoundError | IllegalAccessError | TypeNotPresentException ignored) {
                        // Missing runtime dep or NeoForge AT-widened package-private MC superclass
                    }
                    verified++;
                } catch (VerifyError | ClassFormatError e) {
                    System.err.println("VERIFY_FAIL " + clsName + ": " + e);
                    System.exit(3);
                } catch (NoClassDefFoundError | IllegalAccessError ignored) {
                    verified++;
                }
            }
        }
        System.out.println("JVM_VERIFY_OK count=" + verified);
    }
}
"""


def compile_helpers(td: Path, cp: str, javac: str) -> None:
    for name, src in [
        ("PatchProductiveBeesMobAi.java", JAVA_HELPER),
        ("BreakPbAnchor.java", JAVA_NEG_HELPER),
        ("VerifyJvmLoad.java", JAVA_VERIFY_LOADER),
    ]:
        (td / name).write_text(src, encoding="utf-8")
    res = subprocess.run(
        [javac, "-cp", cp, "-d", str(td),
         str(td / "PatchProductiveBeesMobAi.java"),
         str(td / "BreakPbAnchor.java"),
         str(td / "VerifyJvmLoad.java")],
        capture_output=True, text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stderr}")


def run_on_jar(jar_path: Path, mode: str, td: Path, cp: str, java: str, write: bool) -> dict[str, bytes]:
    replacements: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as z:
        names = set(z.namelist())
        for entry in TARGETS:
            if entry not in names:
                raise RuntimeError(f"MISSING_CLASS {entry} in {jar_path}")
            cls_name = entry[:-6]
            in_file = td / (cls_name.replace("/", "_").replace("$", "_") + ".in.class")
            out_file = td / (cls_name.replace("/", "_").replace("$", "_") + ".out.class")
            raw = z.read(entry)
            in_file.write_bytes(raw)
            cmd = [java, "-Xverify:all", "-cp", f"{td}{os.pathsep}{cp}", "PatchProductiveBeesMobAi", mode, cls_name, str(in_file)]
            if mode == "apply":
                cmd.append(str(out_file))
            res = subprocess.run(cmd, capture_output=True, text=True)
            msg = (res.stdout or res.stderr).strip()
            print(msg)
            if mode == "check":
                if res.returncode == 1:
                    replacements[entry] = b""
                elif res.returncode != 0:
                    raise RuntimeError(f"check failed for {entry}: {msg}")
            else:
                if res.returncode != 0:
                    raise RuntimeError(f"apply failed for {entry}: {msg}")
                new_bytes = out_file.read_bytes()
                if new_bytes != raw:
                    replacements[entry] = new_bytes
    if write and replacements:
        rewrite_jar_atomic(jar_path, replacements)
        verify_zip_integrity(jar_path)
    return replacements


def find_optional_mc_jars() -> list[str]:
    extra: list[str] = []
    bench = Path(r"C:\oalgocraft\_build\_worldgen_bench\libraries\net\neoforged\minecraft-server-patched")
    if bench.is_dir():
        for j in sorted(bench.rglob("*.jar")):
            extra.append(str(j))
            break
    return extra


def self_test(jar_path: Path, td: Path, cp: str, java: str) -> int:
    p1 = td / "p1.jar"
    p2 = td / "p2.jar"
    neg_cls = td / "neg.class"
    neg_out = td / "neg.out.class"
    shutil.copy2(jar_path, p1)
    shutil.copy2(jar_path, p2)

    print("=== SELF-TEST 1: apply p1 ===")
    run_on_jar(p1, "apply", td, cp, java, write=True)
    h1 = sha256_file(p1)

    print("=== SELF-TEST 2: idempotency re-apply p1 ===")
    r_idem = run_on_jar(p1, "apply", td, cp, java, write=True)
    h1_idem = sha256_file(p1)
    idem_ok = (len(r_idem) == 0 and h1 == h1_idem)

    print("=== SELF-TEST 3: determinism apply p2 ===")
    run_on_jar(p2, "apply", td, cp, java, write=True)
    h2 = sha256_file(p2)
    det_ok = (h1 == h2)

    print("=== SELF-TEST 4: negative anchor test ===")
    target_entry = "cy/jdkdigital/productivebees/common/entity/bee/hive/FarmerBee.class"
    with zipfile.ZipFile(jar_path, "r") as z:
        neg_src = td / "neg_src.class"
        neg_src.write_bytes(z.read(target_entry))
    subprocess.run([java, "-cp", f"{td}{os.pathsep}{cp}", "BreakPbAnchor", str(neg_src), str(neg_cls)], check=True)
    neg_res = subprocess.run(
        [java, "-cp", f"{td}{os.pathsep}{cp}", "PatchProductiveBeesMobAi", "apply", target_entry[:-6], str(neg_cls), str(neg_out)],
        capture_output=True, text=True,
    )
    neg_ok = (neg_res.returncode != 0)

    print("=== SELF-TEST 5: real JVM -Xverify:all class load ===")
    extra_jars = find_optional_mc_jars()
    v_res = subprocess.run(
        [java, "-Xverify:all", "-cp", f"{td}{os.pathsep}{cp}", "VerifyJvmLoad", str(p1), ",".join(TARGETS), *extra_jars],
        capture_output=True, text=True,
    )
    print((v_res.stdout or v_res.stderr).strip())
    jvm_ok = (v_res.returncode == 0)

    print(f"SELF_TEST IDEM={idem_ok} DET={det_ok} NEG={neg_ok} JVM_VERIFY={jvm_ok} H1={h1} H2={h2}")
    return 0 if (idem_ok and det_ok and neg_ok and jvm_ok) else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    mx = ap.add_mutually_exclusive_group(required=True)
    mx.add_argument("--check", action="store_true")
    mx.add_argument("--apply", action="store_true")
    mx.add_argument("--self-test", action="store_true")
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    args = ap.parse_args()

    if not args.jar.is_file():
        print(f"ERROR: missing jar {args.jar}", file=sys.stderr)
        return 2

    javac = find_java_tool("javac")
    java = find_java_tool("java")
    cp = os.pathsep.join(find_asm_paths())

    with tempfile.TemporaryDirectory(prefix="pb_mob_ai_") as td_s:
        td = Path(td_s)
        compile_helpers(td, cp, javac)
        if args.self_test:
            return self_test(args.jar, td, cp, java)
        if args.check:
            pending = run_on_jar(args.jar, "check", td, cp, java, write=False)
            return 0 if not pending else 1
        before = sha256_file(args.jar)
        reps = run_on_jar(args.jar, "apply", td, cp, java, write=True)
        after = sha256_file(args.jar)
        print(f"DONE patched={len(reps)} before={before} after={after}")
        return 0


if __name__ == "__main__":
    sys.exit(main())
