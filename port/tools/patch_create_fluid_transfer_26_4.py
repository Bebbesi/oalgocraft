#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Create-Suite-26.4.jar:
Fix Create 26.4 fluid transfer bugs (Item Drain bucket emptying/filling,
Open-Ended Pipe world fluid pulling/placing, SmartFluidTankBehaviour
insertion/extraction gating, and Hose Pulley initial drain deadlock under
NeoForge 26.4 ResourceHandler).

Root causes (Create-Suite-26.4.jar + NeoForge 26.4):
  1. `TransferHelper.oalgo$forStack(ItemStack)`:
     Delegated non-empty stacks to `ItemAccess.forStack(stack)` (`StackItemAccess`),
     whose `insert()` rejects item-type swaps (`lava_bucket`/`water_bucket` <-> `bucket`),
     breaking Item Drain right-click/belt emptying, Spout filling, and all bucket callers.
     Fix: wrap non-empty stacks with
     `ItemAccess.forHandlerIndex(VanillaContainerWrapper.ofUncached(new SimpleContainer(new ItemStack[]{ stack })), 0)`
     while preserving null/empty -> `TransferHelper$OalgoEmptyItemAccess.INSTANCE`.
  2. `FluidHelper.tryEmptyItemIntoBE`:
     Compared `fluidStack.getAmount() != TransferHelper.fill(capability, fluidStack, true)`
     without checking `fluidStack.isEmpty()`, so `0 == 0` falsely returned `true`.
     Fix: guard `if (fluidStack.isEmpty()) return false;` immediately after `getFirst()`.
  3. `OpenEndedPipe$OpenEndFluidHandler`:
     Extended `CreateFluidTank` (`FluidStacksResourceHandler`) and only overrode legacy
     `fill`/`drain`, never NeoForge 26.4 `ResourceHandler` (`getResource`,
     `getAmountAsLong`, `insert`, `extract`), so `FlowSource.provideFluid` and
     `FluidNetwork.tick()` bypassed `removeFluidFromSpace`/`provideFluidToSpace`.
     Fix: synthesize `OalgoOpenPipeCommitJournal` (`SnapshotJournal<Integer>`, zero lambdas)
     and `OalgoOpenPipeAction` (`Runnable`, invoking package-private nestmate commit bridges
     on `OpenEndFluidHandler`), override `getResource`/`getAmountAsLong`/`extract`/`insert`
     transactionally, and delegate legacy `fill`/`drain` to `TransferHelper.{fill,drain}`.
  4. `SmartFluidTankBehaviour$InternalFluidHandler`:
     Extended `CombinedTankWrapper` and only gated legacy `fill`/`drain` on
     `insertionAllowed`/`extractionAllowed`, bypassing `forbidInsertion()`/`forbidExtraction()`
     on `ResourceHandler.insert`/`extract`.
     Fix: override all 4 typed + 4 erased `insert`/`extract` methods to return `0` when
     disallowed, else delegate via `INVOKESPECIAL CombinedTankWrapper`, leaving `forceFill`
     untouched.
  5. Hose Pulley deadlock (`FluidDrainingBehaviour` + `HosePulleyFluidHandler`):
     `FluidDrainingBehaviour.getDrainableFluid(rootPos)` checked `fluid == null` BEFORE
     `pullNext(rootPos, true)` could call `rebuildContext(rootPos)`, so `fluid` stayed
     `null` forever and Hose Pulley drained `0 mB`.
     Fix: reorder `getDrainableFluid` to `if (isSearching() || !pullNext(rootPos, true) || fluid == null) return FluidStack.EMPTY;`,
     and guard `HosePulleyFluidHandler.{getResource,getAmountAsLong}` with
     `if (!Boolean.TRUE.equals(predicate.get())) return EMPTY / 0L;` when `internalTank.isEmpty()`
     so moving hoses do not trigger `rebuildContext` mid-motion.

Bytecode & ZIP invariants:
  - `ClassReader.accept(cn, 0)` + `ClassWriter(COMPUTE_MAXS)` ONLY (never `COMPUTE_FRAMES`
    or `EXPAND_FRAMES`), explicit `FrameNode`s, verified with `CheckClassAdapter`,
    unique `(name, desc)` member scan, and `Analyzer<>(new BasicVerifier())`.
  - Deterministic ZIP timestamps (`1980-01-01 00:00:00`), sorted entries,
    `META-INF/jarjar/*.jar` and originally stored entries preserved as `ZIP_STORED`,
    stale signatures stripped, atomic replace.

Usage:
  python port/tools/patch_create_fluid_transfer_26_4.py --check <jar_or_mods_dir>
  python port/tools/patch_create_fluid_transfer_26_4.py --apply <jar_or_mods_dir>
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

TH_CLS = "com/simibubi/create/foundation/transfer/TransferHelper.class"
TH_EMPTY_CLS = "com/simibubi/create/foundation/transfer/TransferHelper$OalgoEmptyItemAccess.class"
FH_CLS = "com/simibubi/create/foundation/fluid/FluidHelper.class"
OEFH_CLS = "com/simibubi/create/content/fluids/OpenEndedPipe$OpenEndFluidHandler.class"
SFTB_IFH_CLS = "com/simibubi/create/foundation/blockEntity/behaviour/fluid/SmartFluidTankBehaviour$InternalFluidHandler.class"
FDB_CLS = "com/simibubi/create/content/fluids/transfer/FluidDrainingBehaviour.class"
HPFH_CLS = "com/simibubi/create/content/fluids/hosePulley/HosePulleyFluidHandler.class"

JOURNAL_CLS = "com/simibubi/create/content/fluids/OalgoOpenPipeCommitJournal.class"
ACTION_CLS = "com/simibubi/create/content/fluids/OalgoOpenPipeAction.class"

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
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.IntInsnNode;
import org.objectweb.asm.tree.IincInsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.LineNumberNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TryCatchBlockNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class CreateFluidTransferPatcher implements Opcodes {
    static final int RC_OK = 0;
    static final int RC_NEEDS_PATCH = 1;
    static final int RC_PRECOND_FAIL = 2;

    static final String MARKER = "oalgo$createFluidTransfer26";

    // Target owners
    static final String TH = "com/simibubi/create/foundation/transfer/TransferHelper";
    static final String TH_EMPTY = "com/simibubi/create/foundation/transfer/TransferHelper$OalgoEmptyItemAccess";
    static final String FH = "com/simibubi/create/foundation/fluid/FluidHelper";
    static final String OEP = "com/simibubi/create/content/fluids/OpenEndedPipe";
    static final String OEFH = "com/simibubi/create/content/fluids/OpenEndedPipe$OpenEndFluidHandler";
    static final String CFT = "com/simibubi/create/foundation/transfer/CreateFluidTank";
    static final String JOURNAL = "com/simibubi/create/content/fluids/OalgoOpenPipeCommitJournal";
    static final String ACTION = "com/simibubi/create/content/fluids/OalgoOpenPipeAction";
    static final String OPEH = "com/simibubi/create/api/effect/OpenPipeEffectHandler";
    static final String SIMPLE_REG = "com/simibubi/create/api/registry/SimpleRegistry";
    static final String SFTB = "com/simibubi/create/foundation/blockEntity/behaviour/fluid/SmartFluidTankBehaviour";
    static final String IFH = "com/simibubi/create/foundation/blockEntity/behaviour/fluid/SmartFluidTankBehaviour$InternalFluidHandler";
    static final String CTW = "com/simibubi/create/foundation/fluid/CombinedTankWrapper";
    static final String FDB = "com/simibubi/create/content/fluids/transfer/FluidDrainingBehaviour";
    static final String HPFH = "com/simibubi/create/content/fluids/hosePulley/HosePulleyFluidHandler";
    static final String SFT = "com/simibubi/create/foundation/fluid/SmartFluidTank";

    // Minecraft / NeoForge types
    static final String IS = "net/minecraft/world/item/ItemStack";
    static final String SIMPLE_CONTAINER = "net/minecraft/world/SimpleContainer";
    static final String CONTAINER = "net/minecraft/world/Container";
    static final String LEVEL = "net/minecraft/world/level/Level";
    static final String BLOCK_POS = "net/minecraft/core/BlockPos";
    static final String AABB = "net/minecraft/world/phys/AABB";
    static final String FLUID = "net/minecraft/world/level/material/Fluid";
    static final String FS = "net/neoforged/neoforge/fluids/FluidStack";
    static final String RES = "net/neoforged/neoforge/transfer/resource/Resource";
    static final String FR = "net/neoforged/neoforge/transfer/fluid/FluidResource";
    static final String RH = "net/neoforged/neoforge/transfer/ResourceHandler";
    static final String TC = "net/neoforged/neoforge/transfer/transaction/TransactionContext";
    static final String TX = "net/neoforged/neoforge/transfer/transaction/Transaction";
    static final String SJ = "net/neoforged/neoforge/transfer/transaction/SnapshotJournal";
    static final String IA = "net/neoforged/neoforge/transfer/access/ItemAccess";
    static final String VCW = "net/neoforged/neoforge/transfer/item/VanillaContainerWrapper";

    static final String FOR_STACK_DESC = "(L" + IS + ";)L" + IA + ";";
    static final String TRY_EMPTY_DESC = "(L" + LEVEL + ";Lnet/minecraft/world/entity/player/Player;Lnet/minecraft/world/InteractionHand;L" + IS + ";Lcom/simibubi/create/foundation/blockEntity/SmartBlockEntity;)Z";
    static final String DESC_INS_EXT_4_ERASED = "(IL" + RES + ";IL" + TC + ";)I";
    static final String DESC_COMMIT_FILL = "(L" + FS + ";L" + OPEH + ";L" + FS + ";Z)V";
    static final String GET_DRAINABLE_DESC = "(L" + BLOCK_POS + ";)L" + FS + ";";

    public static void main(String[] args) throws Exception {
        if (args.length != 9) {
            System.err.println("Usage: CreateFluidTransferPatcher <check|apply> <TH> <FH> <OEFH> <IFH> <FDB> <HPFH> <Journal> <Action>");
            System.exit(RC_PRECOND_FAIL);
        }
        String mode = args[0];
        Path pTh = Path.of(args[1]);
        Path pFh = Path.of(args[2]);
        Path pOefh = Path.of(args[3]);
        Path pIfh = Path.of(args[4]);
        Path pFdb = Path.of(args[5]);
        Path pHpfh = Path.of(args[6]);
        Path pJournal = Path.of(args[7]);
        Path pAction = Path.of(args[8]);

        byte[] bTh = Files.readAllBytes(pTh);
        byte[] bFh = Files.readAllBytes(pFh);
        byte[] bOefh = Files.readAllBytes(pOefh);
        byte[] bIfh = Files.readAllBytes(pIfh);
        byte[] bFdb = Files.readAllBytes(pFdb);
        byte[] bHpfh = Files.readAllBytes(pHpfh);

        ClassNode cTh = readClass(bTh);
        ClassNode cFh = readClass(bFh);
        ClassNode cOefh = readClass(bOefh);
        ClassNode cIfh = readClass(bIfh);
        ClassNode cFdb = readClass(bFdb);
        ClassNode cHpfh = readClass(bHpfh);

        if (!validatePreconditions(cTh, cFh, cOefh, cIfh, cFdb, cHpfh)) {
            System.exit(RC_PRECOND_FAIL);
        }

        boolean thDone = hasField(cTh, MARKER, "Z");
        boolean fhDone = hasField(cFh, MARKER, "Z");
        boolean oefhDone = hasField(cOefh, MARKER, "Z")
                && findMethod(cOefh, "oalgo$superFill", "(L" + FS + ";Z)I") != null
                && Files.isRegularFile(pJournal)
                && Files.isRegularFile(pAction);
        boolean ifhDone = hasField(cIfh, MARKER, "Z");
        boolean fdbDone = hasField(cFdb, MARKER, "Z");
        boolean hpfhDone = hasField(cHpfh, MARKER, "Z");
        boolean allDone = thDone && fhDone && oefhDone && ifhDone && fdbDone && hpfhDone;

        if ("check".equals(mode)) {
            if (allDone) {
                System.out.println("PATCHED TransferHelper FluidHelper OpenEndFluidHandler InternalFluidHandler FluidDrainingBehaviour HosePulleyFluidHandler");
                System.exit(RC_OK);
            }
            System.out.println("UNPATCHED th=" + thDone + " fh=" + fhDone + " oefh=" + oefhDone + " ifh=" + ifhDone + " fdb=" + fdbDone + " hpfh=" + hpfhDone);
            System.exit(RC_NEEDS_PATCH);
        }

        if ("apply".equals(mode)) {
            if (allDone) {
                System.out.println("ALREADY_PATCHED");
                System.exit(RC_OK);
            }
            if (!thDone) {
                patchTransferHelper(cTh);
                Files.write(pTh, writeAndVerify(bTh, cTh));
            }
            if (!fhDone) {
                patchFluidHelper(cFh);
                Files.write(pFh, writeAndVerify(bFh, cFh));
            }
            if (!oefhDone) {
                if (!hasField(cOefh, MARKER, "Z")) {
                    patchOpenEndFluidHandler(cOefh);
                    Files.write(pOefh, writeAndVerify(bOefh, cOefh));
                }
                byte[] bJournal = buildCommitJournalClass();
                verifyClassBytes(bJournal);
                Files.write(pJournal, bJournal);

                byte[] bAction = buildActionClass();
                verifyClassBytes(bAction);
                Files.write(pAction, bAction);
            }
            if (!ifhDone) {
                patchInternalFluidHandler(cIfh);
                Files.write(pIfh, writeAndVerify(bIfh, cIfh));
            }
            if (!fdbDone) {
                patchFluidDrainingBehaviour(cFdb);
                Files.write(pFdb, writeAndVerify(bFdb, cFdb));
            }
            if (!hpfhDone) {
                patchHosePulleyFluidHandler(cHpfh);
                Files.write(pHpfh, writeAndVerify(bHpfh, cHpfh));
            }
            System.out.println("PATCHED TransferHelper FluidHelper OpenEndFluidHandler InternalFluidHandler FluidDrainingBehaviour HosePulleyFluidHandler +2 helpers");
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

    static void addMarkerField(ClassNode cn) {
        if (!hasField(cn, MARKER, "Z")) {
            cn.fields.add(new FieldNode(
                    ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC,
                    MARKER, "Z", null, Integer.valueOf(1)));
        }
    }

    static boolean validatePreconditions(ClassNode cTh, ClassNode cFh, ClassNode cOefh, ClassNode cIfh, ClassNode cFdb, ClassNode cHpfh) {
        if (!TH.equals(cTh.name) || findMethod(cTh, "oalgo$forStack", FOR_STACK_DESC) == null) {
            System.err.println("PRECOND_FAIL: TransferHelper missing oalgo$forStack");
            return false;
        }
        if (!FH.equals(cFh.name) || findMethod(cFh, "tryEmptyItemIntoBE", TRY_EMPTY_DESC) == null) {
            System.err.println("PRECOND_FAIL: FluidHelper missing tryEmptyItemIntoBE");
            return false;
        }
        if (!OEFH.equals(cOefh.name)
                || !CFT.equals(cOefh.superName)
                || !hasField(cOefh, "this$0", "L" + OEP + ";")
                || findMethod(cOefh, "<init>", "(L" + OEP + ";)V") == null
                || findMethod(cOefh, "fill", "(L" + FS + ";Z)I") == null
                || findMethod(cOefh, "drain", "(L" + FS + ";Z)L" + FS + ";") == null
                || findMethod(cOefh, "drain", "(IZ)L" + FS + ";") == null) {
            System.err.println("PRECOND_FAIL: OpenEndFluidHandler shape mismatch");
            return false;
        }
        if (!IFH.equals(cIfh.name)
                || !CTW.equals(cIfh.superName)
                || !hasField(cIfh, "this$0", "L" + SFTB + ";")
                || findMethod(cIfh, "forceFill", "(L" + FS + ";Z)I") == null) {
            System.err.println("PRECOND_FAIL: InternalFluidHandler shape mismatch");
            return false;
        }
        if (!FDB.equals(cFdb.name)
                || !hasField(cFdb, "fluid", "L" + FLUID + ";")
                || findMethod(cFdb, "getDrainableFluid", GET_DRAINABLE_DESC) == null
                || findMethod(cFdb, "pullNext", "(L" + BLOCK_POS + ";Z)Z") == null) {
            System.err.println("PRECOND_FAIL: FluidDrainingBehaviour shape mismatch");
            return false;
        }
        if (!HPFH.equals(cHpfh.name)
                || !hasField(cHpfh, "internalTank", "L" + SFT + ";")
                || !hasField(cHpfh, "drainer", "L" + FDB + ";")
                || !hasField(cHpfh, "rootPosGetter", "Ljava/util/function/Supplier;")
                || !hasField(cHpfh, "predicate", "Ljava/util/function/Supplier;")
                || findMethod(cHpfh, "getResource", "(I)L" + FR + ";") == null
                || findMethod(cHpfh, "getAmountAsLong", "(I)J") == null) {
            System.err.println("PRECOND_FAIL: HosePulleyFluidHandler shape mismatch");
            return false;
        }
        return true;
    }

    // -------------------------------------------------------------------------
    // 1. TransferHelper.oalgo$forStack(ItemStack) -> mutable SimpleContainer ItemAccess
    // -------------------------------------------------------------------------
    static void patchTransferHelper(ClassNode cn) {
        addMarkerField(cn);
        MethodNode mn = findMethod(cn, "oalgo$forStack", FOR_STACK_DESC);
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        InsnList il = mn.instructions;
        LabelNode lEmpty = new LabelNode();
        LabelNode lNonEmpty = new LabelNode();
        Object[] locals = new Object[] { IS };

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new JumpInsnNode(IFNULL, lEmpty));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, IS, "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(IFEQ, lNonEmpty));

        il.add(lEmpty);
        il.add(new FrameNode(F_FULL, 1, locals, 0, new Object[0]));
        il.add(new FieldInsnNode(GETSTATIC, TH_EMPTY, "INSTANCE", "L" + TH_EMPTY + ";"));
        il.add(new InsnNode(ARETURN));

        il.add(lNonEmpty);
        il.add(new FrameNode(F_FULL, 1, locals, 0, new Object[0]));
        il.add(new TypeInsnNode(NEW, SIMPLE_CONTAINER));
        il.add(new InsnNode(DUP));
        il.add(new InsnNode(ICONST_1));
        il.add(new TypeInsnNode(ANEWARRAY, IS));
        il.add(new InsnNode(DUP));
        il.add(new InsnNode(ICONST_0));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new InsnNode(AASTORE));
        il.add(new MethodInsnNode(INVOKESPECIAL, SIMPLE_CONTAINER, "<init>", "([L" + IS + ";)V", false));
        il.add(new MethodInsnNode(INVOKESTATIC, VCW, "ofUncached", "(L" + CONTAINER + ";)L" + RH + ";", false));
        il.add(new InsnNode(ICONST_0));
        il.add(new MethodInsnNode(INVOKESTATIC, IA, "forHandlerIndex", "(L" + RH + ";I)L" + IA + ";", true));
        il.add(new InsnNode(ARETURN));
    }

    // -------------------------------------------------------------------------
    // 2. FluidHelper.tryEmptyItemIntoBE: guard if (fluidStack.isEmpty()) return false;
    // -------------------------------------------------------------------------
    static void patchFluidHelper(ClassNode cn) {
        addMarkerField(cn);
        MethodNode mn = findMethod(cn, "tryEmptyItemIntoBE", TRY_EMPTY_DESC);
        VarInsnNode astoreFluid = null;
        JumpInsnNode ifNullCap = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == INVOKEVIRTUAL
                    && "net/createmod/catnip/api/data/Pair".equals(mi.owner)
                    && "getFirst".equals(mi.name)
                    && "()Ljava/lang/Object;".equals(mi.desc)) {
                AbstractInsnNode n1 = nextReal(mi);
                AbstractInsnNode n2 = nextReal(n1);
                AbstractInsnNode n3 = nextReal(n2);
                AbstractInsnNode n4 = nextReal(n3);
                if (n1 instanceof TypeInsnNode ti && ti.getOpcode() == CHECKCAST && FS.equals(ti.desc)
                        && n2 instanceof VarInsnNode vs && vs.getOpcode() == ASTORE && vs.var == 7
                        && n3 instanceof VarInsnNode vl && vl.getOpcode() == ALOAD && vl.var == 6
                        && n4 instanceof JumpInsnNode ji && ji.getOpcode() == IFNULL) {
                    astoreFluid = vs;
                    ifNullCap = ji;
                    break;
                }
            }
        }
        if (astoreFluid == null || ifNullCap == null) {
            throw new IllegalStateException("Could not locate FluidStack store / cap null-check in FluidHelper.tryEmptyItemIntoBE");
        }
        // Jump to the exact existing IFNULL target label (iconst_0; ireturn) -> zero new labels/frames!
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(ALOAD, 7));
        guard.add(new MethodInsnNode(INVOKEVIRTUAL, FS, "isEmpty", "()Z", false));
        guard.add(new JumpInsnNode(IFNE, ifNullCap.label));
        mn.instructions.insert(astoreFluid, guard);
    }

    // -------------------------------------------------------------------------
    // 3a. Synthesize com/simibubi/create/content/fluids/OalgoOpenPipeCommitJournal
    // -------------------------------------------------------------------------
    static byte[] buildCommitJournalClass() {
        ClassNode cn = new ClassNode();
        cn.version = V21;
        cn.access = ACC_PUBLIC | ACC_FINAL | ACC_SUPER;
        cn.name = JOURNAL;
        cn.signature = "L" + SJ + "<Ljava/lang/Integer;>;";
        cn.superName = SJ;

        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_FINAL, "actions", "Ljava/util/List;", "Ljava/util/List<Ljava/lang/Runnable;>;", null));

        MethodNode init = new MethodNode(ACC_PUBLIC, "<init>", "()V", null, null);
        {
            InsnList il = init.instructions;
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKESPECIAL, SJ, "<init>", "()V", false));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new TypeInsnNode(NEW, "java/util/ArrayList"));
            il.add(new InsnNode(DUP));
            il.add(new MethodInsnNode(INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
            il.add(new FieldInsnNode(PUTFIELD, JOURNAL, "actions", "Ljava/util/List;"));
            il.add(new InsnNode(RETURN));
        }
        cn.methods.add(init);

        MethodNode record = new MethodNode(ACC_PUBLIC, "record", "(L" + TC + ";Ljava/lang/Runnable;)V", null, null);
        {
            InsnList il = record.instructions;
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, JOURNAL, "updateSnapshots", "(L" + TC + ";)V", false));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, JOURNAL, "actions", "Ljava/util/List;"));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
            il.add(new InsnNode(POP));
            il.add(new InsnNode(RETURN));
        }
        cn.methods.add(record);

        MethodNode createSnap = new MethodNode(ACC_PROTECTED, "createSnapshot", "()Ljava/lang/Integer;", null, null);
        {
            InsnList il = createSnap.instructions;
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, JOURNAL, "actions", "Ljava/util/List;"));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false));
            il.add(new InsnNode(ARETURN));
        }
        cn.methods.add(createSnap);

        MethodNode createSnapBridge = new MethodNode(ACC_PROTECTED | ACC_BRIDGE | ACC_SYNTHETIC, "createSnapshot", "()Ljava/lang/Object;", null, null);
        {
            InsnList il = createSnapBridge.instructions;
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, JOURNAL, "createSnapshot", "()Ljava/lang/Integer;", false));
            il.add(new InsnNode(ARETURN));
        }
        cn.methods.add(createSnapBridge);

        MethodNode revert = new MethodNode(ACC_PROTECTED, "revertToSnapshot", "(Ljava/lang/Integer;)V", null, null);
        {
            InsnList il = revert.instructions;
            LabelNode lLoop = new LabelNode();
            LabelNode lDone = new LabelNode();
            Object[] locals = new Object[] { JOURNAL, "java/lang/Integer", INTEGER };

            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Integer", "intValue", "()I", false));
            il.add(new VarInsnNode(ISTORE, 2));

            il.add(lLoop);
            il.add(new FrameNode(F_FULL, 3, locals, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, JOURNAL, "actions", "Ljava/util/List;"));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new JumpInsnNode(IF_ICMPLE, lDone));

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, JOURNAL, "actions", "Ljava/util/List;"));
            il.add(new InsnNode(DUP));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "size", "()I", true));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(ISUB));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "remove", "(I)Ljava/lang/Object;", true));
            il.add(new InsnNode(POP));
            il.add(new JumpInsnNode(GOTO, lLoop));

            il.add(lDone);
            il.add(new FrameNode(F_FULL, 3, locals, 0, new Object[0]));
            il.add(new InsnNode(RETURN));
        }
        cn.methods.add(revert);

        MethodNode revertBridge = new MethodNode(ACC_PROTECTED | ACC_BRIDGE | ACC_SYNTHETIC, "revertToSnapshot", "(Ljava/lang/Object;)V", null, null);
        {
            InsnList il = revertBridge.instructions;
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new TypeInsnNode(CHECKCAST, "java/lang/Integer"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, JOURNAL, "revertToSnapshot", "(Ljava/lang/Integer;)V", false));
            il.add(new InsnNode(RETURN));
        }
        cn.methods.add(revertBridge);

        MethodNode commit = new MethodNode(ACC_PROTECTED, "onRootCommit", "(Ljava/lang/Integer;)V", null, null);
        {
            InsnList il = commit.instructions;
            LabelNode lLoop = new LabelNode();
            LabelNode lDone = new LabelNode();
            Object[] locals = new Object[] { JOURNAL, "java/lang/Integer", "java/util/ArrayList", INTEGER, INTEGER };

            il.add(new TypeInsnNode(NEW, "java/util/ArrayList"));
            il.add(new InsnNode(DUP));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, JOURNAL, "actions", "Ljava/util/List;"));
            il.add(new MethodInsnNode(INVOKESPECIAL, "java/util/ArrayList", "<init>", "(Ljava/util/Collection;)V", false));
            il.add(new VarInsnNode(ASTORE, 2));

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, JOURNAL, "actions", "Ljava/util/List;"));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/List", "clear", "()V", true));

            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 3));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "size", "()I", false));
            il.add(new VarInsnNode(ISTORE, 4));

            il.add(lLoop);
            il.add(new FrameNode(F_FULL, 5, locals, 0, new Object[0]));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new JumpInsnNode(IF_ICMPGE, lDone));

            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "get", "(I)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, "java/lang/Runnable"));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/lang/Runnable", "run", "()V", true));
            il.add(new IincInsnNode(3, 1));
            il.add(new JumpInsnNode(GOTO, lLoop));

            il.add(lDone);
            il.add(new FrameNode(F_FULL, 5, locals, 0, new Object[0]));
            il.add(new InsnNode(RETURN));
        }
        cn.methods.add(commit);

        MethodNode commitBridge = new MethodNode(ACC_PROTECTED | ACC_BRIDGE | ACC_SYNTHETIC, "onRootCommit", "(Ljava/lang/Object;)V", null, null);
        {
            InsnList il = commitBridge.instructions;
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new TypeInsnNode(CHECKCAST, "java/lang/Integer"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, JOURNAL, "onRootCommit", "(Ljava/lang/Integer;)V", false));
            il.add(new InsnNode(RETURN));
        }
        cn.methods.add(commitBridge);

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(new CheckClassAdapter(cw, true));
        return cw.toByteArray();
    }

    // -------------------------------------------------------------------------
    // 3b. Synthesize com/simibubi/create/content/fluids/OalgoOpenPipeAction
    //     kind: 0 = DRAIN, 1 = SET_PULLING, 2 = FILL
    // -------------------------------------------------------------------------
    static byte[] buildActionClass() {
        ClassNode cn = new ClassNode();
        cn.version = V21;
        cn.access = ACC_FINAL | ACC_SUPER;
        cn.name = ACTION;
        cn.superName = "java/lang/Object";
        cn.interfaces.add("java/lang/Runnable");

        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_FINAL, "handler", "L" + OEFH + ";", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_FINAL, "kind", "I", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_FINAL, "placeStack", "L" + FS + ";", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_FINAL, "effect", "L" + OPEH + ";", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_FINAL, "effectStack", "L" + FS + ";", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_FINAL, "shouldPlace", "Z", null, null));

        MethodNode initSimple = new MethodNode(0, "<init>", "(L" + OEFH + ";I)V", null, null);
        {
            InsnList il = initSimple.instructions;
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new FieldInsnNode(PUTFIELD, ACTION, "handler", "L" + OEFH + ";"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new FieldInsnNode(PUTFIELD, ACTION, "kind", "I"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new FieldInsnNode(PUTFIELD, ACTION, "placeStack", "L" + FS + ";"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new FieldInsnNode(PUTFIELD, ACTION, "effect", "L" + OPEH + ";"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new FieldInsnNode(PUTFIELD, ACTION, "effectStack", "L" + FS + ";"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ICONST_0));
            il.add(new FieldInsnNode(PUTFIELD, ACTION, "shouldPlace", "Z"));
            il.add(new InsnNode(RETURN));
        }
        cn.methods.add(initSimple);

        MethodNode initFill = new MethodNode(0, "<init>", "(L" + OEFH + ";L" + FS + ";L" + OPEH + ";L" + FS + ";Z)V", null, null);
        {
            InsnList il = initFill.instructions;
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new FieldInsnNode(PUTFIELD, ACTION, "handler", "L" + OEFH + ";"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ICONST_2));
            il.add(new FieldInsnNode(PUTFIELD, ACTION, "kind", "I"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new FieldInsnNode(PUTFIELD, ACTION, "placeStack", "L" + FS + ";"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new FieldInsnNode(PUTFIELD, ACTION, "effect", "L" + OPEH + ";"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new FieldInsnNode(PUTFIELD, ACTION, "effectStack", "L" + FS + ";"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ILOAD, 5));
            il.add(new FieldInsnNode(PUTFIELD, ACTION, "shouldPlace", "Z"));
            il.add(new InsnNode(RETURN));
        }
        cn.methods.add(initFill);

        MethodNode run = new MethodNode(ACC_PUBLIC, "run", "()V", null, null);
        {
            InsnList il = run.instructions;
            LabelNode lSetPulling = new LabelNode();
            LabelNode lFill = new LabelNode();
            Object[] locals = new Object[] { ACTION };

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, ACTION, "kind", "I"));
            il.add(new JumpInsnNode(IFNE, lSetPulling));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, ACTION, "handler", "L" + OEFH + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, OEFH, "oalgo$commitDrain", "()V", false));
            il.add(new InsnNode(RETURN));

            il.add(lSetPulling);
            il.add(new FrameNode(F_FULL, 1, locals, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, ACTION, "kind", "I"));
            il.add(new InsnNode(ICONST_1));
            il.add(new JumpInsnNode(IF_ICMPNE, lFill));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, ACTION, "handler", "L" + OEFH + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, OEFH, "oalgo$commitSetPulling", "()V", false));
            il.add(new InsnNode(RETURN));

            il.add(lFill);
            il.add(new FrameNode(F_FULL, 1, locals, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, ACTION, "handler", "L" + OEFH + ";"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, ACTION, "placeStack", "L" + FS + ";"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, ACTION, "effect", "L" + OPEH + ";"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, ACTION, "effectStack", "L" + FS + ";"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, ACTION, "shouldPlace", "Z"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, OEFH, "oalgo$commitFill", DESC_COMMIT_FILL, false));
            il.add(new InsnNode(RETURN));
        }
        cn.methods.add(run);

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(new CheckClassAdapter(cw, true));
        return cw.toByteArray();
    }

    // -------------------------------------------------------------------------
    // 3c. Patch OpenEndedPipe$OpenEndFluidHandler
    // -------------------------------------------------------------------------
    static void patchOpenEndFluidHandler(ClassNode cn) {
        addMarkerField(cn);
        if (!hasField(cn, "oalgo$commitJournal", "L" + JOURNAL + ";")) {
            cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_FINAL, "oalgo$commitJournal", "L" + JOURNAL + ";", null, null));
        }

        MethodNode ctor = findMethod(cn, "<init>", "(L" + OEP + ";)V");
        AbstractInsnNode retInsn = null;
        for (AbstractInsnNode n = ctor.instructions.getLast(); n != null; n = n.getPrevious()) {
            if (n.getOpcode() == RETURN) {
                retInsn = n;
                break;
            }
        }
        if (retInsn == null) {
            throw new IllegalStateException("Missing RETURN in OpenEndFluidHandler.<init>");
        }
        InsnList initJournal = new InsnList();
        initJournal.add(new VarInsnNode(ALOAD, 0));
        initJournal.add(new TypeInsnNode(NEW, JOURNAL));
        initJournal.add(new InsnNode(DUP));
        initJournal.add(new MethodInsnNode(INVOKESPECIAL, JOURNAL, "<init>", "()V", false));
        initJournal.add(new FieldInsnNode(PUTFIELD, OEFH, "oalgo$commitJournal", "L" + JOURNAL + ";"));
        ctor.instructions.insertBefore(retInsn, initJournal);

        MethodNode mCommitDrain = new MethodNode(0, "oalgo$commitDrain", "()V", null, null);
        {
            InsnList il = mCommitDrain.instructions;
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, OEFH, "this$0", "L" + OEP + ";"));
            il.add(new InsnNode(ICONST_1));
            il.add(new FieldInsnNode(PUTFIELD, OEP, "wasPulling", "Z"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, OEFH, "this$0", "L" + OEP + ";"));
            il.add(new InsnNode(ICONST_0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, OEP, "removeFluidFromSpace", "(Z)L" + FS + ";", false));
            il.add(new InsnNode(POP));
            il.add(new InsnNode(RETURN));
        }
        cn.methods.add(mCommitDrain);

        MethodNode mCommitPull = new MethodNode(0, "oalgo$commitSetPulling", "()V", null, null);
        {
            InsnList il = mCommitPull.instructions;
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, OEFH, "this$0", "L" + OEP + ";"));
            il.add(new InsnNode(ICONST_1));
            il.add(new FieldInsnNode(PUTFIELD, OEP, "wasPulling", "Z"));
            il.add(new InsnNode(RETURN));
        }
        cn.methods.add(mCommitPull);

        MethodNode mCommitFill = new MethodNode(0, "oalgo$commitFill", DESC_COMMIT_FILL, null, null);
        {
            InsnList il = mCommitFill.instructions;
            LabelNode lCheckPlace = new LabelNode();
            LabelNode lDone = new LabelNode();
            Object[] locals = new Object[] { OEFH, FS, OPEH, FS, INTEGER };

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, OEFH, "this$0", "L" + OEP + ";"));
            il.add(new InsnNode(ICONST_0));
            il.add(new FieldInsnNode(PUTFIELD, OEP, "wasPulling", "Z"));

            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new JumpInsnNode(IFNULL, lCheckPlace));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new JumpInsnNode(IFNULL, lCheckPlace));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, FS, "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(IFNE, lCheckPlace));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, OEFH, "this$0", "L" + OEP + ";"));
            il.add(new FieldInsnNode(GETFIELD, OEP, "world", "L" + LEVEL + ";"));
            il.add(new JumpInsnNode(IFNULL, lCheckPlace));

            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, OEFH, "this$0", "L" + OEP + ";"));
            il.add(new FieldInsnNode(GETFIELD, OEP, "world", "L" + LEVEL + ";"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, OEFH, "this$0", "L" + OEP + ";"));
            il.add(new FieldInsnNode(GETFIELD, OEP, "aoe", "L" + AABB + ";"));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, OPEH, "apply", "(L" + LEVEL + ";L" + AABB + ";L" + FS + ";)V", true));

            il.add(lCheckPlace);
            il.add(new FrameNode(F_FULL, 5, locals, 0, new Object[0]));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new JumpInsnNode(IFEQ, lDone));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IFNULL, lDone));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, FS, "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(IFNE, lDone));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, OEFH, "this$0", "L" + OEP + ";"));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new InsnNode(ICONST_0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, OEP, "provideFluidToSpace", "(L" + FS + ";Z)Z", false));
            il.add(new InsnNode(POP));

            il.add(lDone);
            il.add(new FrameNode(F_FULL, 5, locals, 0, new Object[0]));
            il.add(new InsnNode(RETURN));
        }
        cn.methods.add(mCommitFill);

        MethodNode mGetRes = new MethodNode(ACC_PUBLIC, "getResource", "(I)L" + RES + ";", null, null);
        {
            InsnList il = mGetRes.instructions;
            LabelNode lSuper = new LabelNode();
            Object[] localsSuper = new Object[] { OEFH, INTEGER };

            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new JumpInsnNode(IFNE, lSuper));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, OEFH, "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(IFEQ, lSuper));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, OEFH, "this$0", "L" + OEP + ";"));
            il.add(new FieldInsnNode(GETFIELD, OEP, "world", "L" + LEVEL + ";"));
            il.add(new JumpInsnNode(IFNULL, lSuper));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, OEFH, "this$0", "L" + OEP + ";"));
            il.add(new FieldInsnNode(GETFIELD, OEP, "world", "L" + LEVEL + ";"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, OEFH, "this$0", "L" + OEP + ";"));
            il.add(new FieldInsnNode(GETFIELD, OEP, "outputPos", "L" + BLOCK_POS + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, LEVEL, "isLoaded", "(L" + BLOCK_POS + ";)Z", false));
            il.add(new JumpInsnNode(IFEQ, lSuper));

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, OEFH, "this$0", "L" + OEP + ";"));
            il.add(new InsnNode(ICONST_1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, OEP, "removeFluidFromSpace", "(Z)L" + FS + ";", false));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, FS, "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(IFNE, lSuper));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKESTATIC, FR, "of", "(L" + FS + ";)L" + FR + ";", false));
            il.add(new InsnNode(ARETURN));

            il.add(lSuper);
            il.add(new FrameNode(F_FULL, 2, localsSuper, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new MethodInsnNode(INVOKESPECIAL, CFT, "getResource", "(I)L" + RES + ";", false));
            il.add(new InsnNode(ARETURN));
        }
        cn.methods.add(mGetRes);

        MethodNode mGetAmt = new MethodNode(ACC_PUBLIC, "getAmountAsLong", "(I)J", null, null);
        {
            InsnList il = mGetAmt.instructions;
            LabelNode lSuper = new LabelNode();
            Object[] localsSuper = new Object[] { OEFH, INTEGER };

            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new JumpInsnNode(IFNE, lSuper));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, OEFH, "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(IFEQ, lSuper));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, OEFH, "this$0", "L" + OEP + ";"));
            il.add(new FieldInsnNode(GETFIELD, OEP, "world", "L" + LEVEL + ";"));
            il.add(new JumpInsnNode(IFNULL, lSuper));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, OEFH, "this$0", "L" + OEP + ";"));
            il.add(new FieldInsnNode(GETFIELD, OEP, "world", "L" + LEVEL + ";"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, OEFH, "this$0", "L" + OEP + ";"));
            il.add(new FieldInsnNode(GETFIELD, OEP, "outputPos", "L" + BLOCK_POS + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, LEVEL, "isLoaded", "(L" + BLOCK_POS + ";)Z", false));
            il.add(new JumpInsnNode(IFEQ, lSuper));

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, OEFH, "this$0", "L" + OEP + ";"));
            il.add(new InsnNode(ICONST_1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, OEP, "removeFluidFromSpace", "(Z)L" + FS + ";", false));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, FS, "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(IFNE, lSuper));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, FS, "getAmount", "()I", false));
            il.add(new InsnNode(I2L));
            il.add(new InsnNode(LRETURN));

            il.add(lSuper);
            il.add(new FrameNode(F_FULL, 2, localsSuper, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new MethodInsnNode(INVOKESPECIAL, CFT, "getAmountAsLong", "(I)J", false));
            il.add(new InsnNode(LRETURN));
        }
        cn.methods.add(mGetAmt);

        MethodNode mExtract = new MethodNode(ACC_PUBLIC, "extract", DESC_INS_EXT_4_ERASED, null, null);
        {
            InsnList il = mExtract.instructions;
            LabelNode lRetZero = new LabelNode();
            LabelNode lRetFromTank = new LabelNode();
            LabelNode lWorld = new LabelNode();
            LabelNode lInsertRem = new LabelNode();
            LabelNode lRecordDrain = new LabelNode();

            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new JumpInsnNode(IFNE, lRetZero));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new TypeInsnNode(INSTANCEOF, FR));
            il.add(new JumpInsnNode(IFEQ, lRetZero));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new TypeInsnNode(CHECKCAST, FR));
            il.add(new VarInsnNode(ASTORE, 5));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, FR, "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(IFNE, lRetZero));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new JumpInsnNode(IFLE, lRetZero));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, OEFH, "this$0", "L" + OEP + ";"));
            il.add(new FieldInsnNode(GETFIELD, OEP, "world", "L" + LEVEL + ";"));
            il.add(new JumpInsnNode(IFNULL, lRetZero));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, OEFH, "this$0", "L" + OEP + ";"));
            il.add(new FieldInsnNode(GETFIELD, OEP, "world", "L" + LEVEL + ";"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, OEFH, "this$0", "L" + OEP + ";"));
            il.add(new FieldInsnNode(GETFIELD, OEP, "outputPos", "L" + BLOCK_POS + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, LEVEL, "isLoaded", "(L" + BLOCK_POS + ";)Z", false));
            il.add(new JumpInsnNode(IFEQ, lRetZero));

            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new IntInsnNode(SIPUSH, 1000));
            il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
            il.add(new VarInsnNode(ISTORE, 6));

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new VarInsnNode(ILOAD, 6));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKESPECIAL, CFT, "extract", DESC_INS_EXT_4_ERASED, false));
            il.add(new VarInsnNode(ISTORE, 7));

            il.add(new VarInsnNode(ILOAD, 7));
            il.add(new JumpInsnNode(IFLE, lWorld));

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, OEFH, "this$0", "L" + OEP + ";"));
            il.add(new FieldInsnNode(GETFIELD, OEP, "wasPulling", "Z"));
            il.add(new JumpInsnNode(IFNE, lRetFromTank));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, OEFH, "oalgo$commitJournal", "L" + JOURNAL + ";"));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new TypeInsnNode(NEW, ACTION));
            il.add(new InsnNode(DUP));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ICONST_1));
            il.add(new MethodInsnNode(INVOKESPECIAL, ACTION, "<init>", "(L" + OEFH + ";I)V", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, JOURNAL, "record", "(L" + TC + ";Ljava/lang/Runnable;)V", false));

            il.add(lRetFromTank);
            il.add(new FrameNode(F_FULL, 8, new Object[] { OEFH, INTEGER, RES, INTEGER, TC, FR, INTEGER, INTEGER }, 0, new Object[0]));
            il.add(new VarInsnNode(ILOAD, 7));
            il.add(new InsnNode(IRETURN));

            il.add(lWorld);
            il.add(new FrameNode(F_FULL, 8, new Object[] { OEFH, INTEGER, RES, INTEGER, TC, FR, INTEGER, INTEGER }, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, OEFH, "this$0", "L" + OEP + ";"));
            il.add(new InsnNode(ICONST_1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, OEP, "removeFluidFromSpace", "(Z)L" + FS + ";", false));
            il.add(new VarInsnNode(ASTORE, 8));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, FS, "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(IFNE, lRetZero));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, FR, "matches", "(L" + FS + ";)Z", false));
            il.add(new JumpInsnNode(IFEQ, lRetZero));

            il.add(new VarInsnNode(ILOAD, 6));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, FS, "getAmount", "()I", false));
            il.add(new MethodInsnNode(INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
            il.add(new VarInsnNode(ISTORE, 9));
            il.add(new VarInsnNode(ILOAD, 9));
            il.add(new JumpInsnNode(IFLE, lRetZero));

            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, FS, "getAmount", "()I", false));
            il.add(new VarInsnNode(ILOAD, 9));
            il.add(new InsnNode(ISUB));
            il.add(new VarInsnNode(ISTORE, 10));
            il.add(new VarInsnNode(ILOAD, 10));
            il.add(new JumpInsnNode(IFLE, lRecordDrain));

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, OEFH, "getFluid", "()L" + FS + ";", false));
            il.add(new VarInsnNode(ASTORE, 11));
            il.add(new VarInsnNode(ALOAD, 11));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, FS, "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(IFNE, lInsertRem));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new VarInsnNode(ALOAD, 11));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, FR, "matches", "(L" + FS + ";)Z", false));
            il.add(new JumpInsnNode(IFNE, lInsertRem));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ALOAD, 11));
            il.add(new MethodInsnNode(INVOKESTATIC, FR, "of", "(L" + FS + ";)L" + FR + ";", false));
            il.add(new VarInsnNode(ALOAD, 11));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, FS, "getAmount", "()I", false));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKESPECIAL, CFT, "extract", DESC_INS_EXT_4_ERASED, false));
            il.add(new InsnNode(POP));

            il.add(lInsertRem);
            il.add(new FrameNode(F_FULL, 12, new Object[] { OEFH, INTEGER, RES, INTEGER, TC, FR, INTEGER, INTEGER, FS, INTEGER, INTEGER, FS }, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new VarInsnNode(ILOAD, 10));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKESPECIAL, CFT, "insert", DESC_INS_EXT_4_ERASED, false));
            il.add(new InsnNode(POP));

            il.add(lRecordDrain);
            il.add(new FrameNode(F_FULL, 11, new Object[] { OEFH, INTEGER, RES, INTEGER, TC, FR, INTEGER, INTEGER, FS, INTEGER, INTEGER }, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, OEFH, "oalgo$commitJournal", "L" + JOURNAL + ";"));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new TypeInsnNode(NEW, ACTION));
            il.add(new InsnNode(DUP));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ICONST_0));
            il.add(new MethodInsnNode(INVOKESPECIAL, ACTION, "<init>", "(L" + OEFH + ";I)V", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, JOURNAL, "record", "(L" + TC + ";Ljava/lang/Runnable;)V", false));
            il.add(new VarInsnNode(ILOAD, 9));
            il.add(new InsnNode(IRETURN));

            il.add(lRetZero);
            il.add(new FrameNode(F_FULL, 5, new Object[] { OEFH, INTEGER, RES, INTEGER, TC }, 0, new Object[0]));
            il.add(new InsnNode(ICONST_0));
            il.add(new InsnNode(IRETURN));
        }
        cn.methods.add(mExtract);

        MethodNode mInsert = new MethodNode(ACC_PUBLIC, "insert", DESC_INS_EXT_4_ERASED, null, null);
        {
            InsnList il = mInsert.instructions;
            LabelNode lRetZero = new LabelNode();
            LabelNode lAfterClear = new LabelNode();
            LabelNode lDoInsert = new LabelNode();
            LabelNode lSetPlace = new LabelNode();
            LabelNode lAfterPlaceFlag = new LabelNode();
            LabelNode lMakeEffectStack = new LabelNode();
            LabelNode lRecordFill = new LabelNode();

            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new JumpInsnNode(IFNE, lRetZero));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new TypeInsnNode(INSTANCEOF, FR));
            il.add(new JumpInsnNode(IFEQ, lRetZero));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new TypeInsnNode(CHECKCAST, FR));
            il.add(new VarInsnNode(ASTORE, 5));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, FR, "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(IFNE, lRetZero));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new JumpInsnNode(IFLE, lRetZero));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, OEFH, "this$0", "L" + OEP + ";"));
            il.add(new FieldInsnNode(GETFIELD, OEP, "world", "L" + LEVEL + ";"));
            il.add(new JumpInsnNode(IFNULL, lRetZero));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, OEFH, "this$0", "L" + OEP + ";"));
            il.add(new FieldInsnNode(GETFIELD, OEP, "world", "L" + LEVEL + ";"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, OEFH, "this$0", "L" + OEP + ";"));
            il.add(new FieldInsnNode(GETFIELD, OEP, "outputPos", "L" + BLOCK_POS + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, LEVEL, "isLoaded", "(L" + BLOCK_POS + ";)Z", false));
            il.add(new JumpInsnNode(IFEQ, lRetZero));

            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, FR, "toStack", "(I)L" + FS + ";", false));
            il.add(new VarInsnNode(ASTORE, 6));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, OEFH, "this$0", "L" + OEP + ";"));
            il.add(new VarInsnNode(ALOAD, 6));
            il.add(new InsnNode(ICONST_1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, OEP, "provideFluidToSpace", "(L" + FS + ";Z)Z", false));
            il.add(new JumpInsnNode(IFEQ, lRetZero));

            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, FR, "getFluid", "()L" + FLUID + ";", false));
            il.add(new MethodInsnNode(INVOKESTATIC, FH, "hasBlockState", "(L" + FLUID + ";)Z", false));
            il.add(new VarInsnNode(ISTORE, 7));

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, OEFH, "getFluid", "()L" + FS + ";", false));
            il.add(new VarInsnNode(ASTORE, 8));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, FS, "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(IFNE, lAfterClear));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, FR, "matches", "(L" + FS + ";)Z", false));
            il.add(new JumpInsnNode(IFNE, lAfterClear));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new MethodInsnNode(INVOKESTATIC, FR, "of", "(L" + FS + ";)L" + FR + ";", false));
            il.add(new VarInsnNode(ALOAD, 8));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, FS, "getAmount", "()I", false));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKESPECIAL, CFT, "extract", DESC_INS_EXT_4_ERASED, false));
            il.add(new InsnNode(POP));

            il.add(lAfterClear);
            il.add(new FrameNode(F_FULL, 9, new Object[] { OEFH, INTEGER, RES, INTEGER, TC, FR, FS, INTEGER, FS }, 0, new Object[0]));
            il.add(new FieldInsnNode(GETSTATIC, OPEH, "REGISTRY", "L" + SIMPLE_REG + ";"));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, FR, "getFluid", "()L" + FLUID + ";", false));
            il.add(new MethodInsnNode(INVOKEINTERFACE, SIMPLE_REG, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, OPEH));
            il.add(new VarInsnNode(ASTORE, 9));

            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new VarInsnNode(ISTORE, 10));
            il.add(new VarInsnNode(ALOAD, 9));
            il.add(new JumpInsnNode(IFNULL, lDoInsert));
            il.add(new VarInsnNode(ILOAD, 7));
            il.add(new JumpInsnNode(IFNE, lDoInsert));
            il.add(new InsnNode(ICONST_1));
            il.add(new VarInsnNode(ISTORE, 10));

            il.add(lDoInsert);
            il.add(new FrameNode(F_FULL, 11, new Object[] { OEFH, INTEGER, RES, INTEGER, TC, FR, FS, INTEGER, FS, OPEH, INTEGER }, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new VarInsnNode(ILOAD, 10));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKESPECIAL, CFT, "insert", DESC_INS_EXT_4_ERASED, false));
            il.add(new VarInsnNode(ISTORE, 11));
            il.add(new VarInsnNode(ILOAD, 11));
            il.add(new JumpInsnNode(IFLE, lRetZero));

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, OEFH, "getFluidAmount", "()I", false));
            il.add(new VarInsnNode(ISTORE, 12));

            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 13));
            il.add(new VarInsnNode(ILOAD, 12));
            il.add(new IntInsnNode(SIPUSH, 1000));
            il.add(new JumpInsnNode(IF_ICMPGE, lSetPlace));
            il.add(new VarInsnNode(ILOAD, 7));
            il.add(new JumpInsnNode(IFNE, lAfterPlaceFlag));

            il.add(lSetPlace);
            il.add(new FrameNode(F_FULL, 14, new Object[] { OEFH, INTEGER, RES, INTEGER, TC, FR, FS, INTEGER, FS, OPEH, INTEGER, INTEGER, INTEGER, INTEGER }, 0, new Object[0]));
            il.add(new InsnNode(ICONST_1));
            il.add(new VarInsnNode(ISTORE, 13));

            il.add(lAfterPlaceFlag);
            il.add(new FrameNode(F_FULL, 14, new Object[] { OEFH, INTEGER, RES, INTEGER, TC, FR, FS, INTEGER, FS, OPEH, INTEGER, INTEGER, INTEGER, INTEGER }, 0, new Object[0]));
            il.add(new FieldInsnNode(GETSTATIC, FS, "EMPTY", "L" + FS + ";"));
            il.add(new VarInsnNode(ASTORE, 14));
            il.add(new VarInsnNode(ILOAD, 13));
            il.add(new JumpInsnNode(IFEQ, lMakeEffectStack));
            il.add(new VarInsnNode(ILOAD, 12));
            il.add(new JumpInsnNode(IFLE, lMakeEffectStack));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new VarInsnNode(ILOAD, 12));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, FR, "toStack", "(I)L" + FS + ";", false));
            il.add(new VarInsnNode(ASTORE, 14));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new VarInsnNode(ILOAD, 12));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKESPECIAL, CFT, "extract", DESC_INS_EXT_4_ERASED, false));
            il.add(new InsnNode(POP));

            il.add(lMakeEffectStack);
            il.add(new FrameNode(F_FULL, 15, new Object[] { OEFH, INTEGER, RES, INTEGER, TC, FR, FS, INTEGER, FS, OPEH, INTEGER, INTEGER, INTEGER, INTEGER, FS }, 0, new Object[0]));
            il.add(new FieldInsnNode(GETSTATIC, FS, "EMPTY", "L" + FS + ";"));
            il.add(new VarInsnNode(ASTORE, 15));
            il.add(new VarInsnNode(ALOAD, 9));
            il.add(new JumpInsnNode(IFNULL, lRecordFill));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new VarInsnNode(ILOAD, 11));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, FR, "toStack", "(I)L" + FS + ";", false));
            il.add(new VarInsnNode(ASTORE, 15));

            il.add(lRecordFill);
            il.add(new FrameNode(F_FULL, 16, new Object[] { OEFH, INTEGER, RES, INTEGER, TC, FR, FS, INTEGER, FS, OPEH, INTEGER, INTEGER, INTEGER, INTEGER, FS, FS }, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, OEFH, "oalgo$commitJournal", "L" + JOURNAL + ";"));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new TypeInsnNode(NEW, ACTION));
            il.add(new InsnNode(DUP));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 14));
            il.add(new VarInsnNode(ALOAD, 9));
            il.add(new VarInsnNode(ALOAD, 15));
            il.add(new VarInsnNode(ILOAD, 13));
            il.add(new MethodInsnNode(INVOKESPECIAL, ACTION, "<init>", "(L" + OEFH + ";L" + FS + ";L" + OPEH + ";L" + FS + ";Z)V", false));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, JOURNAL, "record", "(L" + TC + ";Ljava/lang/Runnable;)V", false));
            il.add(new VarInsnNode(ILOAD, 11));
            il.add(new InsnNode(IRETURN));

            il.add(lRetZero);
            il.add(new FrameNode(F_FULL, 5, new Object[] { OEFH, INTEGER, RES, INTEGER, TC }, 0, new Object[0]));
            il.add(new InsnNode(ICONST_0));
            il.add(new InsnNode(IRETURN));
        }
        cn.methods.add(mInsert);

        // Keep legacy fill(FluidStack, boolean) body & locals intact so Create: Dragons Plus
        // OpenEndFluidHandlerMixin (@WrapOperation/@Inject on copyStackWithAmount, getFluidAmount,
        // provideFluidToSpace) applies cleanly, replacing ONLY `invokespecial CreateFluidTank.fill`
        // with `invokespecial OpenEndFluidHandler.oalgo$superFill` to avoid recursing into insert().
        MethodNode mSuperFill = new MethodNode(ACC_PRIVATE | ACC_SYNTHETIC, "oalgo$superFill", "(L" + FS + ";Z)I", null, null);
        {
            InsnList il = mSuperFill.instructions;
            LabelNode lTryStart = new LabelNode();
            LabelNode lSkipCommit = new LabelNode();
            LabelNode lTryEnd = new LabelNode();
            LabelNode lCatch = new LabelNode();
            LabelNode lRetZero = new LabelNode();
            mSuperFill.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, null));

            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IFNULL, lRetZero));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, FS, "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(IFNE, lRetZero));

            il.add(new MethodInsnNode(INVOKESTATIC, TX, "getCurrentOpenedTransaction", "()L" + TC + ";", false));
            il.add(new MethodInsnNode(INVOKESTATIC, TX, "open", "(L" + TC + ";)L" + TX + ";", false));
            il.add(new VarInsnNode(ASTORE, 3));

            il.add(lTryStart);
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKESTATIC, FR, "of", "(L" + FS + ";)L" + FR + ";", false));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, FS, "getAmount", "()I", false));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKESPECIAL, CFT, "insert", DESC_INS_EXT_4_ERASED, false));
            il.add(new VarInsnNode(ISTORE, 4));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new JumpInsnNode(IFNE, lSkipCommit));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, TX, "commit", "()V", false));

            il.add(lSkipCommit);
            il.add(new FrameNode(F_FULL, 5, new Object[] { OEFH, FS, INTEGER, TX, INTEGER }, 0, new Object[0]));
            il.add(lTryEnd);
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, TX, "close", "()V", false));
            il.add(new VarInsnNode(ILOAD, 4));
            il.add(new InsnNode(IRETURN));

            il.add(lCatch);
            il.add(new FrameNode(F_FULL, 4, new Object[] { OEFH, FS, INTEGER, TX }, 1, new Object[] { "java/lang/Throwable" }));
            il.add(new VarInsnNode(ASTORE, 5));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, TX, "close", "()V", false));
            il.add(new VarInsnNode(ALOAD, 5));
            il.add(new InsnNode(ATHROW));

            il.add(lRetZero);
            il.add(new FrameNode(F_FULL, 3, new Object[] { OEFH, FS, INTEGER }, 0, new Object[0]));
            il.add(new InsnNode(ICONST_0));
            il.add(new InsnNode(IRETURN));
        }
        cn.methods.add(mSuperFill);

        MethodNode mFill = findMethod(cn, "fill", "(L" + FS + ";Z)I");
        int superFillReplaced = 0;
        for (AbstractInsnNode n = mFill.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == INVOKESPECIAL
                    && CFT.equals(mi.owner)
                    && "fill".equals(mi.name)
                    && ("(L" + FS + ";Z)I").equals(mi.desc)) {
                mi.owner = OEFH;
                mi.name = "oalgo$superFill";
                superFillReplaced++;
            }
        }
        if (superFillReplaced != 1) {
            throw new IllegalStateException("Expected 1 invokespecial CreateFluidTank.fill in OpenEndFluidHandler.fill, found=" + superFillReplaced);
        }

        MethodNode mDrainFs = findMethod(cn, "drain", "(L" + FS + ";Z)L" + FS + ";");
        mDrainFs.instructions.clear();
        mDrainFs.tryCatchBlocks.clear();
        mDrainFs.localVariables = null;
        mDrainFs.instructions.add(new VarInsnNode(ALOAD, 0));
        mDrainFs.instructions.add(new VarInsnNode(ALOAD, 1));
        mDrainFs.instructions.add(new VarInsnNode(ILOAD, 2));
        mDrainFs.instructions.add(new MethodInsnNode(INVOKESTATIC, TH, "drain", "(L" + RH + ";L" + FS + ";Z)L" + FS + ";", false));
        mDrainFs.instructions.add(new InsnNode(ARETURN));

        MethodNode mDrainInt = findMethod(cn, "drain", "(IZ)L" + FS + ";");
        mDrainInt.instructions.clear();
        mDrainInt.tryCatchBlocks.clear();
        mDrainInt.localVariables = null;
        mDrainInt.instructions.add(new VarInsnNode(ALOAD, 0));
        mDrainInt.instructions.add(new VarInsnNode(ILOAD, 1));
        mDrainInt.instructions.add(new VarInsnNode(ILOAD, 2));
        mDrainInt.instructions.add(new MethodInsnNode(INVOKESTATIC, TH, "drain", "(L" + RH + ";IZ)L" + FS + ";", false));
        mDrainInt.instructions.add(new InsnNode(ARETURN));
    }

    // -------------------------------------------------------------------------
    // 4. SmartFluidTankBehaviour$InternalFluidHandler: gate 4 typed + 4 erased insert/extract
    // -------------------------------------------------------------------------
    static void addGatedMethod4(ClassNode cn, int access, String methodName, String resInternal, String flagField) {
        String desc = "(IL" + resInternal + ";IL" + TC + ";)I";
        if (findMethod(cn, methodName, desc) != null) {
            throw new IllegalStateException("Method already exists on " + cn.name + ": " + methodName + desc);
        }
        MethodNode mn = new MethodNode(access, methodName, desc, null, null);
        InsnList il = mn.instructions;
        LabelNode lAllow = new LabelNode();
        Object[] locals = new Object[] { IFH, INTEGER, resInternal, INTEGER, TC };

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, IFH, "this$0", "L" + SFTB + ";"));
        il.add(new FieldInsnNode(GETFIELD, SFTB, flagField, "Z"));
        il.add(new JumpInsnNode(IFNE, lAllow));
        il.add(new InsnNode(ICONST_0));
        il.add(new InsnNode(IRETURN));

        il.add(lAllow);
        il.add(new FrameNode(F_FULL, 5, locals, 0, new Object[0]));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ILOAD, 1));
        il.add(new VarInsnNode(ALOAD, 2));
        il.add(new VarInsnNode(ILOAD, 3));
        il.add(new VarInsnNode(ALOAD, 4));
        il.add(new MethodInsnNode(INVOKESPECIAL, CTW, methodName, desc, false));
        il.add(new InsnNode(IRETURN));
        cn.methods.add(mn);
    }

    static void addGatedMethod3(ClassNode cn, int access, String methodName, String resInternal, String flagField) {
        String desc = "(L" + resInternal + ";IL" + TC + ";)I";
        if (findMethod(cn, methodName, desc) != null) {
            throw new IllegalStateException("Method already exists on " + cn.name + ": " + methodName + desc);
        }
        MethodNode mn = new MethodNode(access, methodName, desc, null, null);
        InsnList il = mn.instructions;
        LabelNode lAllow = new LabelNode();
        Object[] locals = new Object[] { IFH, resInternal, INTEGER, TC };

        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, IFH, "this$0", "L" + SFTB + ";"));
        il.add(new FieldInsnNode(GETFIELD, SFTB, flagField, "Z"));
        il.add(new JumpInsnNode(IFNE, lAllow));
        il.add(new InsnNode(ICONST_0));
        il.add(new InsnNode(IRETURN));

        il.add(lAllow);
        il.add(new FrameNode(F_FULL, 4, locals, 0, new Object[0]));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new VarInsnNode(ILOAD, 2));
        il.add(new VarInsnNode(ALOAD, 3));
        il.add(new MethodInsnNode(INVOKESPECIAL, CTW, methodName, desc, false));
        il.add(new InsnNode(IRETURN));
        cn.methods.add(mn);
    }

    static void patchInternalFluidHandler(ClassNode cn) {
        addMarkerField(cn);
        addGatedMethod4(cn, ACC_PUBLIC, "insert", FR, "insertionAllowed");
        addGatedMethod3(cn, ACC_PUBLIC, "insert", FR, "insertionAllowed");
        addGatedMethod4(cn, ACC_PUBLIC, "extract", FR, "extractionAllowed");
        addGatedMethod3(cn, ACC_PUBLIC, "extract", FR, "extractionAllowed");
        int bridgeAcc = ACC_PUBLIC | ACC_BRIDGE | ACC_SYNTHETIC;
        addGatedMethod4(cn, bridgeAcc, "insert", RES, "insertionAllowed");
        addGatedMethod3(cn, bridgeAcc, "insert", RES, "insertionAllowed");
        addGatedMethod4(cn, bridgeAcc, "extract", RES, "extractionAllowed");
        addGatedMethod3(cn, bridgeAcc, "extract", RES, "extractionAllowed");
    }

    // -------------------------------------------------------------------------
    // 5a. FluidDrainingBehaviour.getDrainableFluid: reorder pullNext before fluid==null
    // -------------------------------------------------------------------------
    static void patchFluidDrainingBehaviour(ClassNode cn) {
        addMarkerField(cn);
        MethodNode mn = findMethod(cn, "getDrainableFluid", GET_DRAINABLE_DESC);
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        InsnList il = mn.instructions;
        LabelNode lEmpty = new LabelNode();
        Object[] locals = new Object[] { FDB, BLOCK_POS };

        // if (this.isSearching() || !this.pullNext(rootPos, true) || this.fluid == null) return FluidStack.EMPTY;
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, FDB, "isSearching", "()Z", false));
        il.add(new JumpInsnNode(IFNE, lEmpty));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new VarInsnNode(ALOAD, 1));
        il.add(new InsnNode(ICONST_1));
        il.add(new MethodInsnNode(INVOKEVIRTUAL, FDB, "pullNext", "(L" + BLOCK_POS + ";Z)Z", false));
        il.add(new JumpInsnNode(IFEQ, lEmpty));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, FDB, "fluid", "L" + FLUID + ";"));
        il.add(new JumpInsnNode(IFNULL, lEmpty));

        // return new FluidStack(this.fluid, 1000);
        il.add(new TypeInsnNode(NEW, FS));
        il.add(new InsnNode(DUP));
        il.add(new VarInsnNode(ALOAD, 0));
        il.add(new FieldInsnNode(GETFIELD, FDB, "fluid", "L" + FLUID + ";"));
        il.add(new IntInsnNode(SIPUSH, 1000));
        il.add(new MethodInsnNode(INVOKESPECIAL, FS, "<init>", "(L" + FLUID + ";I)V", false));
        il.add(new InsnNode(ARETURN));

        il.add(lEmpty);
        il.add(new FrameNode(F_FULL, 2, locals, 0, new Object[0]));
        il.add(new FieldInsnNode(GETSTATIC, FS, "EMPTY", "L" + FS + ";"));
        il.add(new InsnNode(ARETURN));
    }

    // -------------------------------------------------------------------------
    // 5b. HosePulleyFluidHandler.{getResource,getAmountAsLong}: guard predicate when internalTank.isEmpty()
    // -------------------------------------------------------------------------
    static void patchHosePulleyFluidHandler(ClassNode cn) {
        addMarkerField(cn);

        MethodNode mRes = findMethod(cn, "getResource", "(I)L" + FR + ";");
        mRes.instructions.clear();
        mRes.tryCatchBlocks.clear();
        mRes.localVariables = null;
        {
            InsnList il = mRes.instructions;
            LabelNode lDrain = new LabelNode();
            LabelNode lInternal = new LabelNode();
            Object[] locals = new Object[] { HPFH, INTEGER };

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, HPFH, "internalTank", "L" + SFT + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, SFT, "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(IFEQ, lInternal));

            il.add(new FieldInsnNode(GETSTATIC, "java/lang/Boolean", "TRUE", "Ljava/lang/Boolean;"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, HPFH, "predicate", "Ljava/util/function/Supplier;"));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/function/Supplier", "get", "()Ljava/lang/Object;", true));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Boolean", "equals", "(Ljava/lang/Object;)Z", false));
            il.add(new JumpInsnNode(IFNE, lDrain));

            il.add(new FieldInsnNode(GETSTATIC, FR, "EMPTY", "L" + FR + ";"));
            il.add(new InsnNode(ARETURN));

            il.add(lDrain);
            il.add(new FrameNode(F_FULL, 2, locals, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, HPFH, "drainer", "L" + FDB + ";"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, HPFH, "rootPosGetter", "Ljava/util/function/Supplier;"));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/function/Supplier", "get", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, BLOCK_POS));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, FDB, "getDrainableFluid", GET_DRAINABLE_DESC, false));
            il.add(new MethodInsnNode(INVOKESTATIC, FR, "of", "(L" + FS + ";)L" + FR + ";", false));
            il.add(new InsnNode(ARETURN));

            il.add(lInternal);
            il.add(new FrameNode(F_FULL, 2, locals, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, HPFH, "internalTank", "L" + SFT + ";"));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, SFT, "getResource", "(I)L" + RES + ";", false));
            il.add(new TypeInsnNode(CHECKCAST, FR));
            il.add(new InsnNode(ARETURN));
        }

        MethodNode mAmt = findMethod(cn, "getAmountAsLong", "(I)J");
        mAmt.instructions.clear();
        mAmt.tryCatchBlocks.clear();
        mAmt.localVariables = null;
        {
            InsnList il = mAmt.instructions;
            LabelNode lDrain = new LabelNode();
            LabelNode lNonEmpty = new LabelNode();
            LabelNode lInternal = new LabelNode();
            Object[] locals2 = new Object[] { HPFH, INTEGER };
            Object[] locals3 = new Object[] { HPFH, INTEGER, FS };

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, HPFH, "internalTank", "L" + SFT + ";"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, SFT, "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(IFEQ, lInternal));

            il.add(new FieldInsnNode(GETSTATIC, "java/lang/Boolean", "TRUE", "Ljava/lang/Boolean;"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, HPFH, "predicate", "Ljava/util/function/Supplier;"));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/function/Supplier", "get", "()Ljava/lang/Object;", true));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/lang/Boolean", "equals", "(Ljava/lang/Object;)Z", false));
            il.add(new JumpInsnNode(IFNE, lDrain));

            il.add(new InsnNode(LCONST_0));
            il.add(new InsnNode(LRETURN));

            il.add(lDrain);
            il.add(new FrameNode(F_FULL, 2, locals2, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, HPFH, "drainer", "L" + FDB + ";"));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, HPFH, "rootPosGetter", "Ljava/util/function/Supplier;"));
            il.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/function/Supplier", "get", "()Ljava/lang/Object;", true));
            il.add(new TypeInsnNode(CHECKCAST, BLOCK_POS));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, FDB, "getDrainableFluid", GET_DRAINABLE_DESC, false));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, FS, "isEmpty", "()Z", false));
            il.add(new JumpInsnNode(IFEQ, lNonEmpty));
            il.add(new InsnNode(LCONST_0));
            il.add(new InsnNode(LRETURN));

            il.add(lNonEmpty);
            il.add(new FrameNode(F_FULL, 3, locals3, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, FS, "getAmount", "()I", false));
            il.add(new InsnNode(I2L));
            il.add(new InsnNode(LRETURN));

            il.add(lInternal);
            il.add(new FrameNode(F_FULL, 2, locals2, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, HPFH, "internalTank", "L" + SFT + ";"));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, SFT, "getAmountAsLong", "(I)J", false));
            il.add(new InsnNode(LRETURN));
        }
    }

    static byte[] writeAndVerify(byte[] origRaw, ClassNode cn) throws Exception {
        // HARD INVARIANT: COMPUTE_MAXS ONLY — never COMPUTE_FRAMES or EXPAND_FRAMES.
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
    src = work_dir / "CreateFluidTransferPatcher.java"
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

    with tempfile.TemporaryDirectory(prefix="create_fluid_transfer_") as td:
        wd = Path(td)
        compile_java_patcher(wd, asm_cp)

        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            for req in (TH_CLS, TH_EMPTY_CLS, FH_CLS, OEFH_CLS, SFTB_IFH_CLS, FDB_CLS, HPFH_CLS):
                if req not in names:
                    print(f"ERROR: Missing required class {req} in {jar_path}", file=sys.stderr)
                    return 2
            p_th = wd / "TransferHelper.class"
            p_fh = wd / "FluidHelper.class"
            p_oefh = wd / "OpenEndFluidHandler.class"
            p_ifh = wd / "InternalFluidHandler.class"
            p_fdb = wd / "FluidDrainingBehaviour.class"
            p_hpfh = wd / "HosePulleyFluidHandler.class"
            p_journal = wd / "OalgoOpenPipeCommitJournal.class"
            p_action = wd / "OalgoOpenPipeAction.class"

            old_th = zf.read(TH_CLS)
            old_fh = zf.read(FH_CLS)
            old_oefh = zf.read(OEFH_CLS)
            old_ifh = zf.read(SFTB_IFH_CLS)
            old_fdb = zf.read(FDB_CLS)
            old_hpfh = zf.read(HPFH_CLS)
            old_journal = zf.read(JOURNAL_CLS) if JOURNAL_CLS in names else None
            old_action = zf.read(ACTION_CLS) if ACTION_CLS in names else None

            p_th.write_bytes(old_th)
            p_fh.write_bytes(old_fh)
            p_oefh.write_bytes(old_oefh)
            p_ifh.write_bytes(old_ifh)
            p_fdb.write_bytes(old_fdb)
            p_hpfh.write_bytes(old_hpfh)
            if old_journal is not None:
                p_journal.write_bytes(old_journal)
            if old_action is not None:
                p_action.write_bytes(old_action)

        cp = f"{wd}{os.pathsep}{asm_cp}"
        res = subprocess.run(
            [
                java, "-cp", cp, "CreateFluidTransferPatcher", mode_str,
                str(p_th), str(p_fh), str(p_oefh), str(p_ifh),
                str(p_fdb), str(p_hpfh), str(p_journal), str(p_action),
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

        new_th = p_th.read_bytes()
        new_fh = p_fh.read_bytes()
        new_oefh = p_oefh.read_bytes()
        new_ifh = p_ifh.read_bytes()
        new_fdb = p_fdb.read_bytes()
        new_hpfh = p_hpfh.read_bytes()
        new_journal = p_journal.read_bytes()
        new_action = p_action.read_bytes()

        before_sha = sha256_file(jar_path)
        if (
            old_th == new_th
            and old_fh == new_fh
            and old_oefh == new_oefh
            and old_ifh == new_ifh
            and old_fdb == new_fdb
            and old_hpfh == new_hpfh
            and old_journal == new_journal
            and old_action == new_action
        ):
            print(f"APPLY {jar_path.name}: ALREADY_PATCHED sha256={before_sha[:12]}")
            return 0

        rewrite_jar_deterministic(jar_path, {
            TH_CLS: new_th,
            FH_CLS: new_fh,
            OEFH_CLS: new_oefh,
            SFTB_IFH_CLS: new_ifh,
            FDB_CLS: new_fdb,
            HPFH_CLS: new_hpfh,
            JOURNAL_CLS: new_journal,
            ACTION_CLS: new_action,
        })
        verify_zip_integrity(jar_path)
        after_sha = sha256_file(jar_path)
        print(f"APPLY {jar_path.name}: {out} sha256={before_sha[:12]}->{after_sha[:12]}")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
