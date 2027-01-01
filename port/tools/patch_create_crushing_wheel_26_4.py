#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Create-Suite-26.4.jar:
Fix Create 26.4 Crushing Wheel item/entity intake and ProcessingInventory
NeoForge 26.4 ResourceHandler transfer integration.

Root causes (Create-Suite-26.4.jar + MC 26.4 / NeoForge 26.4):
  1. `CrushingWheelControllerBlockEntity.tick()` (Part A):
     `AllBlocks` registers `CRUSHING_WHEEL_CONTROLLER` with `.air()`. Under MC 26.4,
     `Entity.lambda$checkInsideBlocks$0` returns early whenever `blockstate.isAir()`,
     rendering `CrushingWheelControllerBlock.entityInside(...)` dead code. Dropped
     items and mobs falling between spinning Crushing Wheels are never captured or
     slowed.
     Fix: keep `.air()` intact, synthesize
     `com/simibubi/create/content/kinetics/crusher/OalgoCrushingWheelTickHelper`,
     and call `OalgoCrushingWheelTickHelper.tickEntityIntake(this)` inside
     `CrushingWheelControllerBlockEntity.tick()` immediately before `isOccupied()`
     (after the `searchForEntity` block, preserving Sable `@Inject(HEAD)` /
     `@WrapOperation(getBoundingBox/getX/getY/getZ)` and Create: Enchantment Industry
     `tick$dropExperienceNuggets` targets). When `crushingspeed != 0` and `VALID`,
     `tickEntityIntake` scans entities in `new AABB(pos)` via
     `checkEntityForProcessing(...)` when unoccupied, and applies
     `makeStuckInBlock(...)` while `processingEntity` intersects the controller block.
  2. `ProcessingInventory` (Part B):
     `ProcessingInventory` extends `CreateItemStackHandler` ->
     `ItemStacksResourceHandler` -> `StacksResourceHandler`, and only overrode legacy
     `insertItem`/`extractItem`, NOT NeoForge 26.4 `ResourceHandler.insert`/`extract`.
     Consequently, Hoppers/Chutes/Funnels below could extract raw uncrushed inputs
     out of slot 0, and Belt/Chute/Hopper/Funnel insertions via `ResourceHandler`
     bypassed `callback` (`itemInserted` / `SawBlockEntity.start`).
     Fix: synthesize
     `com/simibubi/create/content/processing/recipe/OalgoProcessingCallbackJournal`
     (`SnapshotJournal<Boolean>`) that fires `owner.callback.accept(slot0)` ONLY on
     root transaction commit (`onRootCommit`), override typed + synthetic bridge
     `extract(int, ItemResource/Resource, int, TransactionContext)` to validate
     preconditions and return `0`, override typed + synthetic bridge
     `insert(int, ItemResource/Resource, int, TransactionContext)` to delegate to
     `StacksResourceHandler.insert` and register `oalgo$cbJournal.updateSnapshots(tx)`
     when `index == 0 && inserted > 0`, and simplify legacy `insertItem(...)` to
     `super.insertItem(...)` so legacy callers (including `GrindstoneDrainBlockEntity$1`)
     fire `callback` exactly once on commit and zero times on simulation.

Bytecode & ZIP invariants:
  - `ClassReader.accept(cn, 0)` + `ClassWriter(COMPUTE_MAXS)` ONLY (never
    `COMPUTE_FRAMES` or `EXPAND_FRAMES`), explicit `FrameNode`s, verified with
    `CheckClassAdapter`, unique `(name, desc)` member scan, and
    `Analyzer<>(new BasicVerifier())`.
  - Deterministic ZIP timestamps (`1980-01-01 00:00:00`), sorted entries,
    `META-INF/jarjar/*.jar` and originally stored entries preserved as `ZIP_STORED`,
    stale signatures stripped, atomic replace.

Usage:
  python port/tools/patch_create_crushing_wheel_26_4.py --check <jar_or_mods_dir>
  python port/tools/patch_create_crushing_wheel_26_4.py --apply <jar_or_mods_dir>
Exit codes: 0 patched/up-to-date, 1 unpatched (--check), 2 error/precondition fail.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
)

TARGET_JAR_NAME = "Create-Suite-26.4.jar"
FIXED_ZIP_TIME = (1980, 1, 1, 0, 0, 0)
DEFLATE_LEVEL = 6

CWCBE_CLS = "com/simibubi/create/content/kinetics/crusher/CrushingWheelControllerBlockEntity.class"
CWCB_CLS = "com/simibubi/create/content/kinetics/crusher/CrushingWheelControllerBlock.class"
TICK_HELPER_CLS = "com/simibubi/create/content/kinetics/crusher/OalgoCrushingWheelTickHelper.class"
AUDIT_HELPER_CLS = "com/simibubi/create/foundation/OalgoCreateAuditHelper.class"
PI_CLS = "com/simibubi/create/content/processing/recipe/ProcessingInventory.class"
JOURNAL_CLS = "com/simibubi/create/content/processing/recipe/OalgoProcessingCallbackJournal.class"

JAVA_PATCHER_SRC = r"""
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.HashSet;
import java.util.Set;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FieldNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.IincInsnNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.LdcInsnNode;
import org.objectweb.asm.tree.LineNumberNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class CreateCrushingWheelPatcher implements Opcodes {
    static final int RC_OK = 0;
    static final int RC_NEEDS_PATCH = 1;
    static final int RC_PRECOND_FAIL = 2;

    static final String MARKER_CWCBE = "oalgo$crushingWheelTick26";
    static final String MARKER_PI = "oalgo$processingInvTransfer26";

    // Create classes
    static final String CWCBE = "com/simibubi/create/content/kinetics/crusher/CrushingWheelControllerBlockEntity";
    static final String CWCB = "com/simibubi/create/content/kinetics/crusher/CrushingWheelControllerBlock";
    static final String TICK_HELPER = "com/simibubi/create/content/kinetics/crusher/OalgoCrushingWheelTickHelper";
    static final String AUDIT_HELPER = "com/simibubi/create/foundation/OalgoCreateAuditHelper";
    static final String PI = "com/simibubi/create/content/processing/recipe/ProcessingInventory";
    static final String JOURNAL = "com/simibubi/create/content/processing/recipe/OalgoProcessingCallbackJournal";
    static final String CISH = "com/simibubi/create/foundation/transfer/CreateItemStackHandler";

    // Minecraft / NeoForge classes
    static final String LEVEL = "net/minecraft/world/level/Level";
    static final String BLOCK = "net/minecraft/world/level/block/Block";
    static final String BLOCK_STATE = "net/minecraft/world/level/block/state/BlockState";
    static final String PROPERTY = "net/minecraft/world/level/block/state/properties/Property";
    static final String BOOL_PROP = "net/minecraft/world/level/block/state/properties/BooleanProperty";
    static final String ENUM_PROP = "net/minecraft/world/level/block/state/properties/EnumProperty";
    static final String BLOCK_POS = "net/minecraft/core/BlockPos";
    static final String DIRECTION = "net/minecraft/core/Direction";
    static final String AXIS = "net/minecraft/core/Direction$Axis";
    static final String ENTITY = "net/minecraft/world/entity/Entity";
    static final String AABB = "net/minecraft/world/phys/AABB";
    static final String VEC3 = "net/minecraft/world/phys/Vec3";
    static final String IS = "net/minecraft/world/item/ItemStack";

    static final String SRH = "net/neoforged/neoforge/transfer/StacksResourceHandler";
    static final String RES = "net/neoforged/neoforge/transfer/resource/Resource";
    static final String IR = "net/neoforged/neoforge/transfer/item/ItemResource";
    static final String TC = "net/neoforged/neoforge/transfer/transaction/TransactionContext";
    static final String SJ = "net/neoforged/neoforge/transfer/transaction/SnapshotJournal";
    static final String TP = "net/neoforged/neoforge/transfer/TransferPreconditions";

    static final String DESC_INSERT_ITEM = "(IL" + IS + ";Z)L" + IS + ";";
    static final String DESC_TX_TYPED = "(IL" + IR + ";IL" + TC + ";)I";
    static final String DESC_TX_ERASED = "(IL" + RES + ";IL" + TC + ";)I";
    static final String DESC_PI_INIT = "(Ljava/util/function/Consumer;)V";

    public static void main(String[] args) throws Exception {
        if (args.length != 5) {
            System.err.println("Usage: CreateCrushingWheelPatcher <check|apply> <CWCBE> <TickHelper> <PI> <Journal>");
            System.exit(RC_PRECOND_FAIL);
        }
        String mode = args[0];
        Path pCwcbe = Path.of(args[1]);
        Path pTickHelper = Path.of(args[2]);
        Path pPi = Path.of(args[3]);
        Path pJournal = Path.of(args[4]);

        byte[] bCwcbe = Files.readAllBytes(pCwcbe);
        byte[] bPi = Files.readAllBytes(pPi);

        ClassNode cCwcbe = readClass(bCwcbe);
        ClassNode cPi = readClass(bPi);

        if (!validatePreconditions(cCwcbe, cPi)) {
            System.exit(RC_PRECOND_FAIL);
        }

        boolean cwcbeDone = hasField(cCwcbe, MARKER_CWCBE, "Z") && Files.isRegularFile(pTickHelper);
        boolean piDone = hasField(cPi, MARKER_PI, "Z")
                && hasField(cPi, "oalgo$cbJournal", "L" + JOURNAL + ";")
                && Files.isRegularFile(pJournal);
        boolean allDone = cwcbeDone && piDone;

        if ("check".equals(mode)) {
            if (allDone) {
                System.out.println("PATCHED CrushingWheelControllerBlockEntity ProcessingInventory +2 helpers");
                System.exit(RC_OK);
            }
            System.out.println("UNPATCHED cwcbe=" + cwcbeDone + " pi=" + piDone);
            System.exit(RC_NEEDS_PATCH);
        }

        if ("apply".equals(mode)) {
            if (allDone) {
                System.out.println("ALREADY_PATCHED");
                System.exit(RC_OK);
            }
            if (!cwcbeDone) {
                if (!hasField(cCwcbe, MARKER_CWCBE, "Z")) {
                    patchCrushingWheelControllerBlockEntity(cCwcbe);
                    Files.write(pCwcbe, writeAndVerify(bCwcbe, cCwcbe));
                }
                byte[] bHelper = buildTickHelperClass();
                verifyClassBytes(bHelper);
                Files.write(pTickHelper, bHelper);
            }
            if (!piDone) {
                if (!hasField(cPi, MARKER_PI, "Z")) {
                    patchProcessingInventory(cPi);
                    Files.write(pPi, writeAndVerify(bPi, cPi));
                }
                byte[] bJournal = buildCallbackJournalClass();
                verifyClassBytes(bJournal);
                Files.write(pJournal, bJournal);
            }
            System.out.println("PATCHED CrushingWheelControllerBlockEntity ProcessingInventory +2 helpers");
            System.exit(RC_OK);
        }

        System.err.println("Unknown mode: " + mode);
        System.exit(RC_PRECOND_FAIL);
    }

    static ClassNode readClass(byte[] raw) {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);
        return cn;
    }

    static boolean hasField(ClassNode cn, String name, String desc) {
        for (FieldNode fn : cn.fields) {
            if (name.equals(fn.name) && desc.equals(fn.desc)) {
                return true;
            }
        }
        return false;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) {
                return mn;
            }
        }
        return null;
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n == null ? null : n.getNext();
        while (cur != null && (cur instanceof LabelNode || cur instanceof LineNumberNode || cur instanceof FrameNode)) {
            cur = cur.getNext();
        }
        return cur;
    }

    static AbstractInsnNode findIsOccupiedAload0(MethodNode mTick) {
        AbstractInsnNode found = null;
        int count = 0;
        for (AbstractInsnNode n = mTick.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode vi && vi.getOpcode() == ALOAD && vi.var == 0) {
                AbstractInsnNode nxt = nextReal(n);
                if (nxt instanceof MethodInsnNode mi
                        && mi.getOpcode() == INVOKEVIRTUAL
                        && CWCBE.equals(mi.owner)
                        && "isOccupied".equals(mi.name)
                        && "()Z".equals(mi.desc)) {
                    found = n;
                    count++;
                }
            }
        }
        if (count != 1) {
            return null;
        }
        return found;
    }

    static boolean validatePreconditions(ClassNode cCwcbe, ClassNode cPi) {
        if (!CWCBE.equals(cCwcbe.name)) {
            System.err.println("PRECOND_FAIL: unexpected class " + cCwcbe.name);
            return false;
        }
        if (!hasField(cCwcbe, "crushingspeed", "F")
                || !hasField(cCwcbe, "processingEntity", "L" + ENTITY + ";")) {
            System.err.println("PRECOND_FAIL: CrushingWheelControllerBlockEntity missing expected fields");
            return false;
        }
        MethodNode mTick = findMethod(cCwcbe, "tick", "()V");
        if (mTick == null || findMethod(cCwcbe, "isOccupied", "()Z") == null) {
            System.err.println("PRECOND_FAIL: CrushingWheelControllerBlockEntity missing tick/isOccupied");
            return false;
        }
        if (findIsOccupiedAload0(mTick) == null) {
            System.err.println("PRECOND_FAIL: CrushingWheelControllerBlockEntity.tick missing unique aload_0; isOccupied() site");
            return false;
        }

        if (!PI.equals(cPi.name) || !CISH.equals(cPi.superName)) {
            System.err.println("PRECOND_FAIL: unexpected ProcessingInventory hierarchy: " + cPi.name + " extends " + cPi.superName);
            return false;
        }
        if (!hasField(cPi, "callback", "Ljava/util/function/Consumer;")) {
            System.err.println("PRECOND_FAIL: ProcessingInventory missing callback field");
            return false;
        }
        MethodNode piInit = findMethod(cPi, "<init>", DESC_PI_INIT);
        if (piInit == null) {
            System.err.println("PRECOND_FAIL: ProcessingInventory missing <init>(Consumer)V");
            return false;
        }
        int initReturns = 0;
        for (AbstractInsnNode n = piInit.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == RETURN) {
                initReturns++;
            }
        }
        if (initReturns != 1) {
            System.err.println("PRECOND_FAIL: ProcessingInventory.<init> expected 1 RETURN, found " + initReturns);
            return false;
        }
        if (findMethod(cPi, "insertItem", DESC_INSERT_ITEM) == null) {
            System.err.println("PRECOND_FAIL: ProcessingInventory missing insertItem");
            return false;
        }
        if (!hasField(cPi, MARKER_PI, "Z")) {
            if (findMethod(cPi, "insert", DESC_TX_TYPED) != null
                    || findMethod(cPi, "insert", DESC_TX_ERASED) != null
                    || findMethod(cPi, "extract", DESC_TX_TYPED) != null
                    || findMethod(cPi, "extract", DESC_TX_ERASED) != null) {
                System.err.println("PRECOND_FAIL: ProcessingInventory already declares ResourceHandler insert/extract without marker");
                return false;
            }
        }
        return true;
    }

    static void addMarkerField(ClassNode cn, String markerName) {
        if (!hasField(cn, markerName, "Z")) {
            cn.fields.add(new FieldNode(
                    ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC,
                    markerName,
                    "Z",
                    null,
                    Integer.valueOf(1)));
        }
    }

    // -------------------------------------------------------------------------
    // Part A1: CrushingWheelControllerBlockEntity.tick()
    // Insert `OalgoCrushingWheelTickHelper.tickEntityIntake(this);` immediately
    // before `aload_0; invokevirtual isOccupied()Z` (after searchForEntity).
    // -------------------------------------------------------------------------
    static void patchCrushingWheelControllerBlockEntity(ClassNode cn) {
        addMarkerField(cn, MARKER_CWCBE);
        MethodNode mTick = findMethod(cn, "tick", "()V");
        AbstractInsnNode aload0 = findIsOccupiedAload0(mTick);
        if (aload0 == null) {
            throw new IllegalStateException("Could not find unique isOccupied() site in tick()");
        }
        InsnList inj = new InsnList();
        inj.add(new VarInsnNode(ALOAD, 0));
        inj.add(new MethodInsnNode(INVOKESTATIC, TICK_HELPER, "tickEntityIntake", "(L" + CWCBE + ";)V", false));
        mTick.instructions.insertBefore(aload0, inj);
    }

    // -------------------------------------------------------------------------
    // Part A2: Synthesize OalgoCrushingWheelTickHelper
    // -------------------------------------------------------------------------
    static byte[] buildTickHelperClass() {
        ClassNode cn = new ClassNode();
        cn.version = V21;
        cn.access = ACC_PUBLIC | ACC_FINAL | ACC_SUPER;
        cn.name = TICK_HELPER;
        cn.superName = "java/lang/Object";

        MethodNode init = new MethodNode(ACC_PRIVATE, "<init>", "()V", null, null);
        {
            InsnList il = init.instructions;
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
            il.add(new InsnNode(RETURN));
        }
        cn.methods.add(init);

        MethodNode mIntake = new MethodNode(ACC_PUBLIC | ACC_STATIC, "tickEntityIntake", "(L" + CWCBE + ";)V", null, null);
        {
            InsnList il = mIntake.instructions;
            LabelNode lLoop = new LabelNode();
            LabelNode lNext = new LabelNode();
            LabelNode lCheckStuck = new LabelNode();
            LabelNode lCheckY = new LabelNode();
            LabelNode lCheckZ = new LabelNode();
            LabelNode lMakeStuck = new LabelNode();
            LabelNode lRet = new LabelNode();

            Object[] loopLocals = new Object[] {
                CWCBE, LEVEL, BLOCK_STATE, BLOCK, CWCB, BLOCK_POS, "java/util/List", INTEGER, INTEGER
            };
            Object[] stuckEntryLocals = new Object[] {
                CWCBE, LEVEL, BLOCK_STATE, BLOCK, CWCB, BLOCK_POS
            };
            Object[] axisLocals = new Object[] {
                CWCBE, LEVEL, BLOCK_STATE, BLOCK, CWCB, BLOCK_POS, ENTITY, AABB, AXIS, DOUBLE, DOUBLE, DOUBLE
            };

            // if (be == null || be.crushingspeed == 0.0f) return;
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new JumpInsnNode(IFNULL, lRet));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, CWCBE, "crushingspeed", "F"));
            il.add(new InsnNode(FCONST_0));
            il.add(new InsnNode(FCMPL));
            il.add(new JumpInsnNode(IFEQ, lRet));

            // Level level = be.getLevel(); if (level == null) return;
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CWCBE, "getLevel", "()L" + LEVEL + ";", false));
            il.add(new VarInsnNode(ASTORE, 1));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IFNULL, lRet));

            // BlockState state = be.getBlockState(); if (state == null) return;
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CWCBE, "getBlockState", "()L" + BLOCK_STATE + ";", false));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new JumpInsnNode(IFNULL, lRet));

            // Block blk = state.getBlock(); if (!(blk instanceof CrushingWheelControllerBlock)) return;
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, BLOCK_STATE, "getBlock", "()L" + BLOCK + ";", false));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new TypeInsnNode(INSTANCEOF, CWCB));
            il.add(new JumpInsnNode(IFEQ, lRet));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new TypeInsnNode(CHECKCAST, CWCB));
            il.add(new VarInsnNode(ASTORE, 4));

            // if (!state.getValue(CrushingWheelControllerBlock.VALID)) return;
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new FieldInsnNode(GETSTATIC, CWCB, "VALID", "L" + BOOL_PROP + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, BLOCK_STATE, "getValue", "(L" + PROPERTY + ";)Ljava/lang/Comparable;", false));
            il.add(new TypeInsnNode(CHECKCAST, "java/lang/Boolean"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Boolean", "booleanValue", "()Z", false));
            il.add(new JumpInsnNode(IFEQ, lRet));

            // BlockPos pos = be.getBlockPos(); if (pos == null) return;
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CWCBE, "getBlockPos", "()L" + BLOCK_POS + ";", false));
            il.add(new VarInsnNode(ASTORE, 5));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new JumpInsnNode(IFNULL, lRet));

            // if (!be.isOccupied()) {
            //     List<Entity> list = level.getEntities((Entity) null, new AABB(pos));
            //     for (int i = 0, n = list.size(); i < n; i++) {
            //         Entity e = list.get(i);
            //         if (e != null && e.isAlive()) {
            //             controller.checkEntityForProcessing(level, pos, e);
            //             if (be.isOccupied()) break;
            //         }
            //     }
            // }
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CWCBE, "isOccupied", "()Z", false));
            il.add(new JumpInsnNode(IFNE, lCheckStuck));

            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new TypeInsnNode(NEW, AABB));
            il.add(new InsnNode(DUP));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKESPECIAL, AABB, "<init>", "(L" + BLOCK_POS + ";)V", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, LEVEL, "getEntities", "(L" + ENTITY + ";L" + AABB + ";)Ljava/util/List;", false));
            il.add(new VarInsnNode(ASTORE, 6));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new JumpInsnNode(IFNULL, lCheckStuck));

            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 7));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            il.add(new VarInsnNode(ISTORE, 8));

            il.add(lLoop);
            il.add(new FrameNode(F_FULL, loopLocals.length, loopLocals, 0, new Object[0]));
            il.add(new VarInsnNode(ILOAD, 7));
            il.add(new VarInsnNode(ILOAD, 8));
            il.add(new JumpInsnNode(IF_ICMPGE, lCheckStuck));

            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new VarInsnNode(ILOAD, 7));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, ENTITY));
            il.add(new VarInsnNode(ASTORE, 9));

            il.add(new VarInsnNode(ALOAD, 9));
            il.add(new JumpInsnNode(IFNULL, lNext));
            il.add(new VarInsnNode(ALOAD, 9));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ENTITY, "isAlive", "()Z", false));
            il.add(new JumpInsnNode(IFEQ, lNext));

            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new VarInsnNode(ALOAD, 9));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CWCB, "checkEntityForProcessing", "(L" + LEVEL + ";L" + BLOCK_POS + ";L" + ENTITY + ";)V", false));

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, CWCBE, "isOccupied", "()Z", false));
            il.add(new JumpInsnNode(IFNE, lCheckStuck));

            il.add(lNext);
            il.add(new FrameNode(F_FULL, loopLocals.length, loopLocals, 0, new Object[0]));
            il.add(new IincInsnNode(7, 1));
            il.add(new JumpInsnNode(GOTO, lLoop));

            // Entity proc = be.processingEntity;
            // if (proc != null && proc.isAlive()) {
            //     AABB bb = proc.getBoundingBox();
            //     if (bb != null && OalgoCreateAuditHelper.intersectsInflatedBlock(bb, pos, 0.0D)) {
            //         Direction.Axis axis = state.getValue(CrushingWheelControllerBlock.FACING).getAxis();
            //         double mx = 0.25D, my = 0.25D, mz = 0.25D;
            //         if (axis == X) mx = 0.05000000074505806D;
            //         else if (axis == Y) my = 0.05000000074505806D;
            //         else if (axis == Z) mz = 0.05000000074505806D;
            //         proc.makeStuckInBlock(state, new Vec3(mx, my, mz));
            //     }
            // }
            il.add(lCheckStuck);
            il.add(new FrameNode(F_FULL, stuckEntryLocals.length, stuckEntryLocals, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, CWCBE, "processingEntity", "L" + ENTITY + ";"));
            il.add(new VarInsnNode(ASTORE, 6));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new JumpInsnNode(IFNULL, lRet));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ENTITY, "isAlive", "()Z", false));
            il.add(new JumpInsnNode(IFEQ, lRet));

            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ENTITY, "getBoundingBox", "()L" + AABB + ";", false));
            il.add(new VarInsnNode(ASTORE, 7));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new JumpInsnNode(IFNULL, lRet));
            il.add(new VarInsnNode(ALOAD, 7));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new InsnNode(DCONST_0));
            il.add(new MethodInsnNode(INVOKESTATIC, AUDIT_HELPER, "intersectsInflatedBlock", "(L" + AABB + ";L" + BLOCK_POS + ";D)Z", false));
            il.add(new JumpInsnNode(IFEQ, lRet));

            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new FieldInsnNode(GETSTATIC, CWCB, "FACING", "L" + ENUM_PROP + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, BLOCK_STATE, "getValue", "(L" + PROPERTY + ";)Ljava/lang/Comparable;", false));
            il.add(new TypeInsnNode(CHECKCAST, DIRECTION));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, DIRECTION, "getAxis", "()L" + AXIS + ";", false));
            il.add(new VarInsnNode(ASTORE, 8));

            il.add(new LdcInsnNode(Double.valueOf(0.25D)));
            il.add(new VarInsnNode(DSTORE, 9));
            il.add(new LdcInsnNode(Double.valueOf(0.25D)));
            il.add(new VarInsnNode(DSTORE, 11));
            il.add(new LdcInsnNode(Double.valueOf(0.25D)));
            il.add(new VarInsnNode(DSTORE, 13));

            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new FieldInsnNode(GETSTATIC, AXIS, "X", "L" + AXIS + ";"));
            il.add(new JumpInsnNode(IF_ACMPNE, lCheckY));
            il.add(new LdcInsnNode(Double.valueOf(0.05000000074505806D)));
            il.add(new VarInsnNode(DSTORE, 9));
            il.add(new JumpInsnNode(GOTO, lMakeStuck));

            il.add(lCheckY);
            il.add(new FrameNode(F_FULL, axisLocals.length, axisLocals, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new FieldInsnNode(GETSTATIC, AXIS, "Y", "L" + AXIS + ";"));
            il.add(new JumpInsnNode(IF_ACMPNE, lCheckZ));
            il.add(new LdcInsnNode(Double.valueOf(0.05000000074505806D)));
            il.add(new VarInsnNode(DSTORE, 11));
            il.add(new JumpInsnNode(GOTO, lMakeStuck));

            il.add(lCheckZ);
            il.add(new FrameNode(F_FULL, axisLocals.length, axisLocals, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new FieldInsnNode(GETSTATIC, AXIS, "Z", "L" + AXIS + ";"));
            il.add(new JumpInsnNode(IF_ACMPNE, lMakeStuck));
            il.add(new LdcInsnNode(Double.valueOf(0.05000000074505806D)));
            il.add(new VarInsnNode(DSTORE, 13));

            il.add(lMakeStuck);
            il.add(new FrameNode(F_FULL, axisLocals.length, axisLocals, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new TypeInsnNode(NEW, VEC3));
            il.add(new InsnNode(DUP));
            il.add(new VarInsnNode(DLOAD, 9));
            il.add(new VarInsnNode(DLOAD, 11));
            il.add(new VarInsnNode(DLOAD, 13));
            il.add(new MethodInsnNode(INVOKESPECIAL, VEC3, "<init>", "(DDD)V", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, ENTITY, "makeStuckInBlock", "(L" + BLOCK_STATE + ";L" + VEC3 + ";)V", false));

            il.add(lRet);
            il.add(new FrameNode(F_FULL, 1, new Object[] { CWCBE }, 0, new Object[0]));
            il.add(new InsnNode(RETURN));
        }
        cn.methods.add(mIntake);

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(new CheckClassAdapter(cw, true));
        return cw.toByteArray();
    }

    // -------------------------------------------------------------------------
    // Part B1: Synthesize OalgoProcessingCallbackJournal extends SnapshotJournal<Boolean>
    // -------------------------------------------------------------------------
    static byte[] buildCallbackJournalClass() {
        ClassNode cn = new ClassNode();
        cn.version = V21;
        cn.access = ACC_PUBLIC | ACC_FINAL | ACC_SUPER;
        cn.name = JOURNAL;
        cn.signature = "L" + SJ + "<Ljava/lang/Boolean;>;";
        cn.superName = SJ;

        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_FINAL, "owner", "L" + PI + ";", null, null));

        MethodNode init = new MethodNode(ACC_PUBLIC, "<init>", "(L" + PI + ";)V", null, null);
        {
            InsnList il = init.instructions;
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKESPECIAL, SJ, "<init>", "()V", false));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new FieldInsnNode(PUTFIELD, JOURNAL, "owner", "L" + PI + ";"));
            il.add(new InsnNode(RETURN));
        }
        cn.methods.add(init);

        MethodNode createSnap = new MethodNode(ACC_PROTECTED, "createSnapshot", "()Ljava/lang/Boolean;", null, null);
        {
            InsnList il = createSnap.instructions;
            il.add(new FieldInsnNode(GETSTATIC, "java/lang/Boolean", "TRUE", "Ljava/lang/Boolean;"));
            il.add(new InsnNode(ARETURN));
        }
        cn.methods.add(createSnap);

        MethodNode createSnapBridge = new MethodNode(ACC_PROTECTED | ACC_BRIDGE | ACC_SYNTHETIC, "createSnapshot", "()Ljava/lang/Object;", null, null);
        {
            InsnList il = createSnapBridge.instructions;
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, JOURNAL, "createSnapshot", "()Ljava/lang/Boolean;", false));
            il.add(new InsnNode(ARETURN));
        }
        cn.methods.add(createSnapBridge);

        MethodNode revert = new MethodNode(ACC_PROTECTED, "revertToSnapshot", "(Ljava/lang/Boolean;)V", null, null);
        {
            revert.instructions.add(new InsnNode(RETURN));
        }
        cn.methods.add(revert);

        MethodNode revertBridge = new MethodNode(ACC_PROTECTED | ACC_BRIDGE | ACC_SYNTHETIC, "revertToSnapshot", "(Ljava/lang/Object;)V", null, null);
        {
            InsnList il = revertBridge.instructions;
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new TypeInsnNode(CHECKCAST, "java/lang/Boolean"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, JOURNAL, "revertToSnapshot", "(Ljava/lang/Boolean;)V", false));
            il.add(new InsnNode(RETURN));
        }
        cn.methods.add(revertBridge);

        MethodNode onCommit = new MethodNode(ACC_PROTECTED, "onRootCommit", "(Ljava/lang/Boolean;)V", null, null);
        {
            InsnList il = onCommit.instructions;
            LabelNode lRet = new LabelNode();

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, JOURNAL, "owner", "L" + PI + ";"));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new JumpInsnNode(IFNULL, lRet));

            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new InsnNode(ICONST_0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, PI, "getStackInSlot", "(I)L" + IS + ";", false));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new JumpInsnNode(IFNULL, lRet));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, IS, "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(IFNE, lRet));

            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new FieldInsnNode(GETFIELD, PI, "callback", "Ljava/util/function/Consumer;"));
            il.add(new VarInsnNode(ASTORE, 4));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new JumpInsnNode(IFNULL, lRet));

            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/function/Consumer", "accept", "(Ljava/lang/Object;)V", true));

            il.add(lRet);
            il.add(new FrameNode(F_FULL, 2, new Object[] { JOURNAL, "java/lang/Boolean" }, 0, new Object[0]));
            il.add(new InsnNode(RETURN));
        }
        cn.methods.add(onCommit);

        MethodNode onCommitBridge = new MethodNode(ACC_PROTECTED | ACC_BRIDGE | ACC_SYNTHETIC, "onRootCommit", "(Ljava/lang/Object;)V", null, null);
        {
            InsnList il = onCommitBridge.instructions;
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new TypeInsnNode(CHECKCAST, "java/lang/Boolean"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, JOURNAL, "onRootCommit", "(Ljava/lang/Boolean;)V", false));
            il.add(new InsnNode(RETURN));
        }
        cn.methods.add(onCommitBridge);

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(new CheckClassAdapter(cw, true));
        return cw.toByteArray();
    }

    // -------------------------------------------------------------------------
    // Part B2: ProcessingInventory
    // -------------------------------------------------------------------------
    static void patchProcessingInventory(ClassNode cn) {
        addMarkerField(cn, MARKER_PI);
        if (!hasField(cn, "oalgo$cbJournal", "L" + JOURNAL + ";")) {
            cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_FINAL, "oalgo$cbJournal", "L" + JOURNAL + ";", null, null));
        }

        // Initialize oalgo$cbJournal in <init>(Consumer)
        MethodNode mInit = findMethod(cn, "<init>", DESC_PI_INIT);
        AbstractInsnNode retNode = null;
        for (AbstractInsnNode n = mInit.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == RETURN) {
                retNode = n;
                break;
            }
        }
        if (retNode == null) {
            throw new IllegalStateException("ProcessingInventory.<init> missing RETURN");
        }
        InsnList initInj = new InsnList();
        initInj.add(new VarInsnNode(ALOAD, 0));
        initInj.add(new TypeInsnNode(NEW, JOURNAL));
        initInj.add(new InsnNode(DUP));
        initInj.add(new VarInsnNode(ALOAD, 0));
        initInj.add(new MethodInsnNode(INVOKESPECIAL, JOURNAL, "<init>", "(L" + PI + ";)V", false));
        initInj.add(new FieldInsnNode(PUTFIELD, PI, "oalgo$cbJournal", "L" + JOURNAL + ";"));
        mInit.instructions.insertBefore(retNode, initInj);

        // Typed extract(int, ItemResource, int, TransactionContext): validate preconditions and return 0
        MethodNode mExtractTyped = new MethodNode(ACC_PUBLIC, "extract", DESC_TX_TYPED, null, null);
        {
            InsnList il = mExtractTyped.instructions;
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, PI, "size", "()I", false));
            il.add(new MethodInsnNode(INVOKESTATIC, "java/util/Objects", "checkIndex", "(II)I", false));
            il.add(new InsnNode(POP));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new MethodInsnNode(INVOKESTATIC, TP, "checkNonEmptyNonNegative", "(L" + RES + ";I)V", false));
            il.add(new InsnNode(ICONST_0));
            il.add(new InsnNode(IRETURN));
        }
        cn.methods.add(mExtractTyped);

        // Synthetic bridge extract(int, Resource, int, TransactionContext)
        MethodNode mExtractBridge = new MethodNode(ACC_PUBLIC | ACC_BRIDGE | ACC_SYNTHETIC, "extract", DESC_TX_ERASED, null, null);
        {
            InsnList il = mExtractBridge.instructions;
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new TypeInsnNode(CHECKCAST, IR));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, PI, "extract", DESC_TX_TYPED, false));
            il.add(new InsnNode(IRETURN));
        }
        cn.methods.add(mExtractBridge);

        // Typed insert(int, ItemResource, int, TransactionContext): super.insert + transactional callback journal
        MethodNode mInsertTyped = new MethodNode(ACC_PUBLIC, "insert", DESC_TX_TYPED, null, null);
        {
            InsnList il = mInsertTyped.instructions;
            LabelNode lDone = new LabelNode();

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKESPECIAL, SRH, "insert", DESC_TX_ERASED, false));
            il.add(new VarInsnNode(ISTORE, 5));

            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new JumpInsnNode(IFNE, lDone));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new JumpInsnNode(IFLE, lDone));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, PI, "oalgo$cbJournal", "L" + JOURNAL + ";"));
            il.add(new JumpInsnNode(IFNULL, lDone));

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, PI, "oalgo$cbJournal", "L" + JOURNAL + ";"));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, JOURNAL, "updateSnapshots", "(L" + TC + ";)V", false));

            il.add(lDone);
            il.add(new FrameNode(F_FULL, 6, new Object[] { PI, INTEGER, IR, INTEGER, TC, INTEGER }, 0, new Object[0]));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new InsnNode(IRETURN));
        }
        cn.methods.add(mInsertTyped);

        // Synthetic bridge insert(int, Resource, int, TransactionContext)
        MethodNode mInsertBridge = new MethodNode(ACC_PUBLIC | ACC_BRIDGE | ACC_SYNTHETIC, "insert", DESC_TX_ERASED, null, null);
        {
            InsnList il = mInsertBridge.instructions;
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new TypeInsnNode(CHECKCAST, IR));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, PI, "insert", DESC_TX_TYPED, false));
            il.add(new InsnNode(IRETURN));
        }
        cn.methods.add(mInsertBridge);

        // Simplify legacy insertItem(int, ItemStack, boolean) to super.insertItem(...)
        // so legacy callers (including GrindstoneDrainBlockEntity$1) route through
        // this.insert(...) and fire callback once on commit, zero times on simulate.
        MethodNode mInsertItem = findMethod(cn, "insertItem", DESC_INSERT_ITEM);
        mInsertItem.instructions.clear();
        mInsertItem.tryCatchBlocks.clear();
        mInsertItem.localVariables = null;
        mInsertItem.instructions.add(new VarInsnNode(ALOAD, 0));
        mInsertItem.instructions.add(new VarInsnNode(ILOAD, 1));
        mInsertItem.instructions.add(new VarInsnNode(ALOAD, 2));
        mInsertItem.instructions.add(new VarInsnNode(ILOAD, 3));
        mInsertItem.instructions.add(new MethodInsnNode(INVOKESPECIAL, CISH, "insertItem", DESC_INSERT_ITEM, false));
        mInsertItem.instructions.add(new InsnNode(ARETURN));
    }

    static byte[] writeAndVerify(byte[] origRaw, ClassNode cn) throws Exception {
        // HARD INVARIANT: COMPUTE_MAXS ONLY -- never COMPUTE_FRAMES or EXPAND_FRAMES.
        ClassReader origCr = new ClassReader(origRaw);
        ClassWriter cw = new ClassWriter(origCr, ClassWriter.COMPUTE_MAXS);
        cn.accept(new CheckClassAdapter(cw, true));
        byte[] out = cw.toByteArray();
        verifyClassBytes(out);
        return out;
    }

    static void verifyClassBytes(byte[] out) throws Exception {
        ClassNode vcn = new ClassNode();
        new ClassReader(out).accept(new CheckClassAdapter(vcn, true), 0);

        Set<String> seenFields = new HashSet<>();
        for (FieldNode fn : vcn.fields) {
            String key = fn.name + ":" + fn.desc;
            if (!seenFields.add(key)) {
                throw new IllegalStateException("Duplicate field " + key + " in " + vcn.name);
            }
        }
        Set<String> seenMethods = new HashSet<>();
        for (MethodNode mn : vcn.methods) {
            String key = mn.name + mn.desc;
            if (!seenMethods.add(key)) {
                throw new IllegalStateException("Duplicate method " + key + " in " + vcn.name);
            }
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            analyzer.analyze(vcn.name, mn);
        }
    }
}
"""


def resolve_jar(target: Path) -> Path:
    if target.is_dir():
        return target / TARGET_JAR_NAME
    return target


def compile_java_patcher(work_dir: Path, asm_cp: str) -> None:
    javac, _ = find_java_tools()
    src = work_dir / "CreateCrushingWheelPatcher.java"
    src.write_text(JAVA_PATCHER_SRC.lstrip(), encoding="utf-8")
    res = subprocess.run(
        [javac, "--release", "21", "-cp", asm_cp, "-d", str(work_dir), str(src)],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stderr}\n{res.stdout}")


def rewrite_jar_deterministic(jar_path: Path, updates: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    entries: dict[str, tuple[bytes, int]] = {}
    with zipfile.ZipFile(jar_path, "r") as zin:
        seen: set[str] = set()
        for info in zin.infolist():
            if info.is_dir():
                continue
            name = info.filename
            if is_signature_entry(name):
                continue
            if name in seen:
                raise ValueError(f"Duplicate entry in source jar {jar_path.name}: {name}")
            seen.add(name)
            if name in updates:
                entries[name] = (updates[name], zipfile.ZIP_DEFLATED)
                continue
            data = zin.read(name)
            fn_low = name.lower()
            must_store = (
                (fn_low.startswith("meta-inf/jarjar/") and fn_low.endswith(".jar"))
                or info.compress_type == zipfile.ZIP_STORED
            )
            entries[name] = (data, zipfile.ZIP_STORED if must_store else zipfile.ZIP_DEFLATED)
    for name, data in updates.items():
        if name not in entries:
            entries[name] = (data, zipfile.ZIP_DEFLATED)

    try:
        with zipfile.ZipFile(tmp_path, "w") as zout:
            for name in sorted(entries.keys()):
                data, compress = entries[name]
                zi = zipfile.ZipInfo(name, date_time=FIXED_ZIP_TIME)
                zi.compress_type = compress
                zi.external_attr = 0o100644 << 16
                if compress == zipfile.ZIP_DEFLATED:
                    zout.writestr(zi, data, compress_type=compress, compresslevel=DEFLATE_LEVEL)
                else:
                    zout.writestr(zi, data, compress_type=compress)
        with zipfile.ZipFile(tmp_path, "r") as zchk:
            names = zchk.namelist()
            if len(names) != len(set(names)):
                raise RuntimeError(f"Duplicate ZIP entries after rewrite: {jar_path.name}")
            bad = zchk.testzip()
            if bad is not None:
                raise RuntimeError(f"Corrupt ZIP entry after rewrite: {bad}")
        atomic_replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", metavar="JAR_OR_DIR", help="Check if patch is already applied (exit 0 if present)")
    mode.add_argument("--apply", metavar="JAR_OR_DIR", help="Apply patch idempotently in place")
    args = ap.parse_args()

    mode_str = "check" if args.check else "apply"
    jar_path = resolve_jar(Path(args.check or args.apply))
    if not jar_path.is_file():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 2

    asm_cp = find_asm_classpath()
    _, java = find_java_tools()

    with tempfile.TemporaryDirectory(prefix="create_crushing_wheel_") as td:
        wd = Path(td)
        compile_java_patcher(wd, asm_cp)

        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            for req in (CWCBE_CLS, CWCB_CLS, AUDIT_HELPER_CLS, PI_CLS):
                if req not in names:
                    print(f"ERROR: Missing required class {req} in {jar_path}", file=sys.stderr)
                    return 2
            p_cwcbe = wd / "CrushingWheelControllerBlockEntity.class"
            p_helper = wd / "OalgoCrushingWheelTickHelper.class"
            p_pi = wd / "ProcessingInventory.class"
            p_journal = wd / "OalgoProcessingCallbackJournal.class"

            old_cwcbe = zf.read(CWCBE_CLS)
            old_helper = zf.read(TICK_HELPER_CLS) if TICK_HELPER_CLS in names else None
            old_pi = zf.read(PI_CLS)
            old_journal = zf.read(JOURNAL_CLS) if JOURNAL_CLS in names else None

            p_cwcbe.write_bytes(old_cwcbe)
            p_pi.write_bytes(old_pi)
            if old_helper is not None:
                p_helper.write_bytes(old_helper)
            if old_journal is not None:
                p_journal.write_bytes(old_journal)

        cp = f"{wd}{os.pathsep}{asm_cp}"
        res = subprocess.run(
            [
                java, "-cp", cp, "CreateCrushingWheelPatcher", mode_str,
                str(p_cwcbe), str(p_helper), str(p_pi), str(p_journal),
            ],
            capture_output=True,
            text=True,
        )
        out = (res.stdout + "\n" + res.stderr).strip()
        if mode_str == "check":
            print(f"CHECK {jar_path.name}: {out}")
            return res.returncode
        if res.returncode != 0:
            print(f"ERROR {jar_path.name}: {out}", file=sys.stderr)
            return res.returncode

        new_cwcbe = p_cwcbe.read_bytes()
        new_helper = p_helper.read_bytes()
        new_pi = p_pi.read_bytes()
        new_journal = p_journal.read_bytes()

        before_sha = sha256_file(jar_path)
        if (
            old_cwcbe == new_cwcbe
            and old_helper == new_helper
            and old_pi == new_pi
            and old_journal == new_journal
        ):
            print(f"APPLY {jar_path.name}: ALREADY_PATCHED sha256={before_sha[:12]}")
            return 0

        rewrite_jar_deterministic(jar_path, {
            CWCBE_CLS: new_cwcbe,
            TICK_HELPER_CLS: new_helper,
            PI_CLS: new_pi,
            JOURNAL_CLS: new_journal,
        })
        verify_zip_integrity(jar_path)
        after_sha = sha256_file(jar_path)
        print(f"APPLY {jar_path.name}: {out} sha256={before_sha[:12]}->{after_sha[:12]}")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
