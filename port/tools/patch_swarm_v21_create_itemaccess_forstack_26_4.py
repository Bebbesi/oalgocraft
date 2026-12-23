#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Create-Suite-26.4.jar:
Guard all ItemAccess.forStack(ItemStack) call sites against empty/null ItemStacks
(fixes BeltBlock.useItemOn empty-hand right-click P0 CTD and all sibling callers).

Preserves all prior Create-Suite fixes (#284, #297, #306, #337, #340).

Root cause:
  In NeoForge 26.4, ItemAccess.forStack(ItemStack) strictly throws
  IllegalArgumentException("Expected stack to be non-empty.") whenever
  stack.isEmpty() is true. Create's BeltBlock.useItemOn(ItemStack, ...) calls
  GenericItemEmptying.emptyItem(level, stack, true) BEFORE checking whether the
  player's hand is empty, causing an immediate client CTD on empty-hand
  right-click on any Mechanical Belt. Across Create-Suite-26.4.jar, 13 classes
  (21 call sites total, covering Create, Create Addition, Create Dragons Plus,
  and BasinFluidInteraction) invoke ItemAccess.forStack(...) without guarding
  against null or empty ItemStacks (including after stack.copy(); setCount(1),
  which leaves ItemStack.EMPTY empty because item == Items.AIR).

Fix (ClassWriter.COMPUTE_MAXS + explicit FrameNodes only):
  1. Synthesize immutable singleton class
     com/simibubi/create/foundation/transfer/TransferHelper$OalgoEmptyItemAccess
     implementing net.neoforged.neoforge.transfer.access.ItemAccess:
     - getResource() -> ItemResource.EMPTY
     - getAmount() -> 0
     - insert/extract/exchange -> 0
     - getCapability(ItemCapability) -> null
  2. Add TransferHelper.oalgo$forStack(ItemStack) -> ItemAccess:
     returns OalgoEmptyItemAccess.INSTANCE if stack == null || stack.isEmpty(),
     otherwise delegates to ItemAccess.forStack(stack).
  3. Rewrite all 21 INVOKESTATIC ItemAccess.forStack(ItemStack) call sites
     across all 13 caller classes in Create-Suite-26.4.jar to invoke
     TransferHelper.oalgo$forStack(ItemStack).
  4. Add fast early-return guards for null/empty stacks at the entry of
     GenericItemEmptying.{canItemBeEmptied, emptyItem} and
     GenericItemFilling.{canItemBeFilled, getRequiredAmountForItem, fillItem}
     to avoid wasted recipe lookups on empty-hand interactions.

Strict bytecode precondition guards return exit code 2 on mismatch.
Deterministic ZIP timestamps (1980-01-01 00:00:00) and sorted entries.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import zipfile

ZIP_DT = (1980, 1, 1, 0, 0, 0)

TRANSFER_HELPER_REL = "com/simibubi/create/foundation/transfer/TransferHelper.class"
EMPTY_ACCESS_REL = "com/simibubi/create/foundation/transfer/TransferHelper$OalgoEmptyItemAccess.class"

CALLER_SPECS: tuple[tuple[str, int], ...] = (
    ("com/mrh0/createaddition/blocks/liquid_blaze_burner/LiquidBlazeBurnerBlockEntity.class", 1),
    ("com/mrh0/createaddition/blocks/tesla_coil/TeslaCoilBlockEntity.class", 1),
    ("com/mrh0/createaddition/item/CapacitorItem.class", 1),
    ("com/simibubi/create/compat/jei/category/ItemDrainCategory.class", 2),
    ("com/simibubi/create/compat/jei/category/SpoutCategory.class", 2),
    ("com/simibubi/create/content/fluids/drain/ItemDrainBlock.class", 1),
    ("com/simibubi/create/content/fluids/transfer/GenericItemEmptying.class", 2),
    ("com/simibubi/create/content/fluids/transfer/GenericItemFilling.class", 3),
    ("com/simibubi/create/content/kinetics/belt/BeltHelper.class", 1),
    ("com/simibubi/create/content/logistics/item/filter/attribute/AllItemAttributeTypes.class", 1),
    ("com/simibubi/create/content/logistics/item/filter/attribute/attributes/FluidContentsAttribute.class", 1),
    ("dev/averageanime/neoforge/compat/create/BasinFluidInteraction.class", 1),
    ("plus/dragons/createdragonsplus/common/fluids/hatch/FluidHatchItemFluidTransfer.class", 4),
)

TARGET_CLASSES = (TRANSFER_HELPER_REL,) + tuple(rel for rel, _ in CALLER_SPECS)

JAVA_PATCHER_SRC = r'''
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import java.nio.file.*;
import java.util.*;

public final class V21CreateItemAccessForStackPatcher {
    static final int RC_OK = 0;
    static final int RC_NEEDS_PATCH = 1;
    static final int RC_PRECOND_FAIL = 2;

    static final String TH_REL = "com/simibubi/create/foundation/transfer/TransferHelper.class";
    static final String TH_OWNER = "com/simibubi/create/foundation/transfer/TransferHelper";
    static final String EMPTY_REL = "com/simibubi/create/foundation/transfer/TransferHelper$OalgoEmptyItemAccess.class";
    static final String EMPTY_OWNER = "com/simibubi/create/foundation/transfer/TransferHelper$OalgoEmptyItemAccess";

    static final String GIE_REL = "com/simibubi/create/content/fluids/transfer/GenericItemEmptying.class";
    static final String GIF_REL = "com/simibubi/create/content/fluids/transfer/GenericItemFilling.class";

    static final String IA_OWNER = "net/neoforged/neoforge/transfer/access/ItemAccess";
    static final String IR_OWNER = "net/neoforged/neoforge/transfer/item/ItemResource";
    static final String TC_OWNER = "net/neoforged/neoforge/transfer/transaction/TransactionContext";
    static final String ICAP_OWNER = "net/neoforged/neoforge/capabilities/ItemCapability";
    static final String IS_OWNER = "net/minecraft/world/item/ItemStack";
    static final String FS_OWNER = "net/neoforged/neoforge/fluids/FluidStack";
    static final String LEVEL_OWNER = "net/minecraft/world/level/Level";
    static final String PAIR_OWNER = "net/createmod/catnip/api/data/Pair";

    static final String FOR_STACK_DESC = "(L" + IS_OWNER + ";)L" + IA_OWNER + ";";
    static final String M_SAFE_FOR_STACK = "oalgo$forStack";

    static final String[] CALLER_RELS = {
        "com/mrh0/createaddition/blocks/liquid_blaze_burner/LiquidBlazeBurnerBlockEntity.class",
        "com/mrh0/createaddition/blocks/tesla_coil/TeslaCoilBlockEntity.class",
        "com/mrh0/createaddition/item/CapacitorItem.class",
        "com/simibubi/create/compat/jei/category/ItemDrainCategory.class",
        "com/simibubi/create/compat/jei/category/SpoutCategory.class",
        "com/simibubi/create/content/fluids/drain/ItemDrainBlock.class",
        "com/simibubi/create/content/fluids/transfer/GenericItemEmptying.class",
        "com/simibubi/create/content/fluids/transfer/GenericItemFilling.class",
        "com/simibubi/create/content/kinetics/belt/BeltHelper.class",
        "com/simibubi/create/content/logistics/item/filter/attribute/AllItemAttributeTypes.class",
        "com/simibubi/create/content/logistics/item/filter/attribute/attributes/FluidContentsAttribute.class",
        "dev/averageanime/neoforge/compat/create/BasinFluidInteraction.class",
        "plus/dragons/createdragonsplus/common/fluids/hatch/FluidHatchItemFluidTransfer.class",
    };

    static final int[] CALLER_EXPECTED = {
        1, 1, 1, 2, 2, 1, 2, 3, 1, 1, 1, 1, 4
    };

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            System.err.println("Usage: V21CreateItemAccessForStackPatcher <check|apply> <inDir> <outDir>");
            System.exit(RC_PRECOND_FAIL);
        }
        String mode = args[0];
        boolean checkOnly = "check".equals(mode);
        if (!checkOnly && !"apply".equals(mode)) {
            System.err.println("PRECOND_FAIL: invalid mode " + mode);
            System.exit(RC_PRECOND_FAIL);
        }
        Path inDir = Paths.get(args[1]);
        Path outDir = Paths.get(args[2]);

        int[] statuses = new int[1 + CALLER_RELS.length];
        statuses[0] = patchTransferHelperAndEmptyAccess(inDir, outDir, checkOnly);
        for (int i = 0; i < CALLER_RELS.length; i++) {
            statuses[1 + i] = patchCallerClass(inDir, outDir, checkOnly, CALLER_RELS[i], CALLER_EXPECTED[i]);
        }

        boolean allOk = true;
        for (int i = 0; i < statuses.length; i++) {
            if (statuses[i] == RC_PRECOND_FAIL) {
                System.err.println("PRECOND_FAIL: step " + i + " failed");
                System.exit(RC_PRECOND_FAIL);
            }
            if (statuses[i] != RC_OK) {
                allOk = false;
            }
        }
        if (checkOnly) {
            if (allOk) {
                System.out.println("CHECK_OK: TransferHelper + all 13 caller classes (21 ItemAccess.forStack sites) + GenericItemEmptying/Filling guards already patched");
                System.exit(RC_OK);
            }
            System.out.println("CHECK_NEEDS_PATCH: statuses=" + Arrays.toString(statuses));
            System.exit(RC_NEEDS_PATCH);
        }
        System.exit(RC_OK);
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) return m;
        }
        return null;
    }

    static AbstractInsnNode firstRealInsn(MethodNode mn) {
        AbstractInsnNode cur = mn.instructions.getFirst();
        while (cur != null && (cur instanceof LabelNode || cur instanceof LineNumberNode || cur instanceof FrameNode)) {
            cur = cur.getNext();
        }
        return cur;
    }

    static AbstractInsnNode nextRealInsn(AbstractInsnNode n) {
        AbstractInsnNode cur = n == null ? null : n.getNext();
        while (cur != null && (cur instanceof LabelNode || cur instanceof LineNumberNode || cur instanceof FrameNode)) {
            cur = cur.getNext();
        }
        return cur;
    }

    static ClassNode readClass(Path p, ClassReader[] crOut) throws Exception {
        byte[] raw = Files.readAllBytes(p);
        ClassReader cr = new ClassReader(raw);
        if (crOut != null) crOut[0] = cr;
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        return cn;
    }

    static void writeClass(Path outDir, String rel, ClassReader cr, ClassNode cn) throws Exception {
        ClassWriter cw = cr != null
            ? new ClassWriter(cr, ClassWriter.COMPUTE_MAXS)
            : new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Path dest = outDir.resolve(rel);
        Files.createDirectories(dest.getParent());
        Files.write(dest, cw.toByteArray());
    }

    static byte[] buildEmptyItemAccessBytes() {
        ClassNode cn = new ClassNode();
        cn.version = Opcodes.V21;
        cn.access = Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER;
        cn.name = EMPTY_OWNER;
        cn.superName = "java/lang/Object";
        cn.interfaces.add(IA_OWNER);
        cn.innerClasses.add(new InnerClassNode(
            EMPTY_OWNER, TH_OWNER, "OalgoEmptyItemAccess",
            Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL
        ));

        cn.fields.add(new FieldNode(
            Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
            "INSTANCE", "L" + EMPTY_OWNER + ";", null, null
        ));

        // private <init>()
        MethodNode init = new MethodNode(Opcodes.ACC_PRIVATE, "<init>", "()V", null, null);
        init.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        init.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        init.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(init);

        // static <clinit>()
        MethodNode clinit = new MethodNode(Opcodes.ACC_STATIC, "<clinit>", "()V", null, null);
        clinit.instructions.add(new TypeInsnNode(Opcodes.NEW, EMPTY_OWNER));
        clinit.instructions.add(new InsnNode(Opcodes.DUP));
        clinit.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, EMPTY_OWNER, "<init>", "()V", false));
        clinit.instructions.add(new FieldInsnNode(Opcodes.PUTSTATIC, EMPTY_OWNER, "INSTANCE", "L" + EMPTY_OWNER + ";"));
        clinit.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(clinit);

        // public ItemResource getResource() -> ItemResource.EMPTY
        MethodNode getRes = new MethodNode(Opcodes.ACC_PUBLIC, "getResource", "()L" + IR_OWNER + ";", null, null);
        getRes.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, IR_OWNER, "EMPTY", "L" + IR_OWNER + ";"));
        getRes.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(getRes);

        // public int getAmount() -> 0
        MethodNode getAmt = new MethodNode(Opcodes.ACC_PUBLIC, "getAmount", "()I", null, null);
        getAmt.instructions.add(new InsnNode(Opcodes.ICONST_0));
        getAmt.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(getAmt);

        // public int insert(ItemResource, int, TransactionContext) -> 0
        String mutDesc = "(L" + IR_OWNER + ";IL" + TC_OWNER + ";)I";
        MethodNode insert = new MethodNode(Opcodes.ACC_PUBLIC, "insert", mutDesc, null, null);
        insert.instructions.add(new InsnNode(Opcodes.ICONST_0));
        insert.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(insert);

        // public int extract(ItemResource, int, TransactionContext) -> 0
        MethodNode extract = new MethodNode(Opcodes.ACC_PUBLIC, "extract", mutDesc, null, null);
        extract.instructions.add(new InsnNode(Opcodes.ICONST_0));
        extract.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(extract);

        // public int exchange(ItemResource, int, TransactionContext) -> 0
        MethodNode exchange = new MethodNode(Opcodes.ACC_PUBLIC, "exchange", mutDesc, null, null);
        exchange.instructions.add(new InsnNode(Opcodes.ICONST_0));
        exchange.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(exchange);

        // public Object getCapability(ItemCapability) -> null
        MethodNode getCap = new MethodNode(
            Opcodes.ACC_PUBLIC, "getCapability",
            "(L" + ICAP_OWNER + ";)Ljava/lang/Object;", null, null
        );
        getCap.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        getCap.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(getCap);

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    static MethodNode buildSafeForStackMethod() {
        MethodNode mn = new MethodNode(
            Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC,
            M_SAFE_FOR_STACK, FOR_STACK_DESC, null, null
        );
        InsnList insns = mn.instructions;
        LabelNode lEmpty = new LabelNode();
        LabelNode lNonEmpty = new LabelNode();
        Object[] locals = new Object[] { IS_OWNER };

        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new JumpInsnNode(Opcodes.IFNULL, lEmpty));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IS_OWNER, "isEmpty", "()Z", false));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, lNonEmpty));

        insns.add(lEmpty);
        insns.add(new FrameNode(Opcodes.F_FULL, 1, locals, 0, new Object[0]));
        insns.add(new FieldInsnNode(Opcodes.GETSTATIC, EMPTY_OWNER, "INSTANCE", "L" + EMPTY_OWNER + ";"));
        insns.add(new InsnNode(Opcodes.ARETURN));

        insns.add(lNonEmpty);
        insns.add(new FrameNode(Opcodes.F_FULL, 1, locals, 0, new Object[0]));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new MethodInsnNode(Opcodes.INVOKESTATIC, IA_OWNER, "forStack", FOR_STACK_DESC, true));
        insns.add(new InsnNode(Opcodes.ARETURN));
        return mn;
    }

    static int patchTransferHelperAndEmptyAccess(Path inDir, Path outDir, boolean checkOnly) throws Exception {
        ClassReader[] crBox = new ClassReader[1];
        ClassNode cn = readClass(inDir.resolve(TH_REL), crBox);
        if (findMethod(cn, "getTanks", "(Lnet/neoforged/neoforge/transfer/ResourceHandler;)I") == null) {
            System.err.println("PRECOND_FAIL: TransferHelper missing getTanks");
            return RC_PRECOND_FAIL;
        }
        boolean hasMethod = findMethod(cn, M_SAFE_FOR_STACK, FOR_STACK_DESC) != null;
        boolean hasEmptyClass = Files.isRegularFile(inDir.resolve(EMPTY_REL));
        if (hasMethod && hasEmptyClass) return RC_OK;
        if (hasMethod != hasEmptyClass) {
            System.err.println("PRECOND_FAIL: TransferHelper partial state hasMethod=" + hasMethod + " hasEmptyClass=" + hasEmptyClass);
            return RC_PRECOND_FAIL;
        }
        if (checkOnly) return RC_NEEDS_PATCH;

        cn.innerClasses.add(new InnerClassNode(
            EMPTY_OWNER, TH_OWNER, "OalgoEmptyItemAccess",
            Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL
        ));
        cn.methods.add(buildSafeForStackMethod());
        writeClass(outDir, TH_REL, crBox[0], cn);

        Path emptyDest = outDir.resolve(EMPTY_REL);
        Files.createDirectories(emptyDest.getParent());
        Files.write(emptyDest, buildEmptyItemAccessBytes());
        return RC_OK;
    }

    static boolean hasLeadingEmptyStackGuard(MethodNode mn, int stackSlot) {
        AbstractInsnNode n0 = firstRealInsn(mn);
        AbstractInsnNode n1 = nextRealInsn(n0);
        AbstractInsnNode n2 = nextRealInsn(n1);
        AbstractInsnNode n3 = nextRealInsn(n2);
        return (n0 instanceof VarInsnNode v0 && v0.getOpcode() == Opcodes.ALOAD && v0.var == stackSlot)
            && (n1 instanceof JumpInsnNode j1 && j1.getOpcode() == Opcodes.IFNULL)
            && (n2 instanceof VarInsnNode v2 && v2.getOpcode() == Opcodes.ALOAD && v2.var == stackSlot)
            && (n3 instanceof MethodInsnNode m3 && m3.getOpcode() == Opcodes.INVOKEVIRTUAL
                && IS_OWNER.equals(m3.owner) && "isEmpty".equals(m3.name) && "()Z".equals(m3.desc));
    }

    static void prependEmptyStackGuard(MethodNode mn, int stackSlot, Object[] entryLocals, InsnList emptyReturnInsns) {
        LabelNode lEmpty = new LabelNode();
        LabelNode lContinue = new LabelNode();
        InsnList prefix = new InsnList();

        prefix.add(new VarInsnNode(Opcodes.ALOAD, stackSlot));
        prefix.add(new JumpInsnNode(Opcodes.IFNULL, lEmpty));
        prefix.add(new VarInsnNode(Opcodes.ALOAD, stackSlot));
        prefix.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, IS_OWNER, "isEmpty", "()Z", false));
        prefix.add(new JumpInsnNode(Opcodes.IFEQ, lContinue));

        prefix.add(lEmpty);
        prefix.add(new FrameNode(Opcodes.F_FULL, entryLocals.length, entryLocals, 0, new Object[0]));
        prefix.add(emptyReturnInsns);

        prefix.add(lContinue);
        prefix.add(new FrameNode(Opcodes.F_FULL, entryLocals.length, entryLocals, 0, new Object[0]));

        mn.instructions.insertBefore(mn.instructions.getFirst(), prefix);
    }

    static InsnList retFalse() {
        InsnList il = new InsnList();
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));
        return il;
    }

    static InsnList retMinusOne() {
        InsnList il = new InsnList();
        il.add(new InsnNode(Opcodes.ICONST_M1));
        il.add(new InsnNode(Opcodes.IRETURN));
        return il;
    }

    static InsnList retEmptyStack() {
        InsnList il = new InsnList();
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, IS_OWNER, "EMPTY", "L" + IS_OWNER + ";"));
        il.add(new InsnNode(Opcodes.ARETURN));
        return il;
    }

    static InsnList retEmptyPair() {
        InsnList il = new InsnList();
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, FS_OWNER, "EMPTY", "L" + FS_OWNER + ";"));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, IS_OWNER, "EMPTY", "L" + IS_OWNER + ";"));
        il.add(new MethodInsnNode(
            Opcodes.INVOKESTATIC, PAIR_OWNER, "of",
            "(Ljava/lang/Object;Ljava/lang/Object;)L" + PAIR_OWNER + ";", false
        ));
        il.add(new InsnNode(Opcodes.ARETURN));
        return il;
    }

    static int checkOrPatchExtraGuards(ClassNode cn, String rel, boolean checkOnly) {
        if (GIE_REL.equals(rel)) {
            MethodNode mCan = findMethod(cn, "canItemBeEmptied", "(L" + LEVEL_OWNER + ";L" + IS_OWNER + ";)Z");
            MethodNode mEmp = findMethod(cn, "emptyItem", "(L" + LEVEL_OWNER + ";L" + IS_OWNER + ";Z)L" + PAIR_OWNER + ";");
            if (mCan == null || mEmp == null) {
                System.err.println("PRECOND_FAIL: missing GenericItemEmptying methods");
                return RC_PRECOND_FAIL;
            }
            boolean g1 = hasLeadingEmptyStackGuard(mCan, 1);
            boolean g2 = hasLeadingEmptyStackGuard(mEmp, 1);
            if (g1 && g2) return RC_OK;
            if (g1 != g2) {
                System.err.println("PRECOND_FAIL: GenericItemEmptying partial guard state g1=" + g1 + " g2=" + g2);
                return RC_PRECOND_FAIL;
            }
            if (checkOnly) return RC_NEEDS_PATCH;
            prependEmptyStackGuard(mCan, 1, new Object[] { LEVEL_OWNER, IS_OWNER }, retFalse());
            prependEmptyStackGuard(mEmp, 1, new Object[] { LEVEL_OWNER, IS_OWNER, Opcodes.INTEGER }, retEmptyPair());
            return RC_OK;
        }
        if (GIF_REL.equals(rel)) {
            MethodNode mCan = findMethod(cn, "canItemBeFilled", "(L" + LEVEL_OWNER + ";L" + IS_OWNER + ";)Z");
            MethodNode mReq = findMethod(cn, "getRequiredAmountForItem", "(L" + LEVEL_OWNER + ";L" + IS_OWNER + ";L" + FS_OWNER + ";)I");
            MethodNode mFill = findMethod(cn, "fillItem", "(L" + LEVEL_OWNER + ";IL" + IS_OWNER + ";L" + FS_OWNER + ";)L" + IS_OWNER + ";");
            if (mCan == null || mReq == null || mFill == null) {
                System.err.println("PRECOND_FAIL: missing GenericItemFilling methods");
                return RC_PRECOND_FAIL;
            }
            boolean g1 = hasLeadingEmptyStackGuard(mCan, 1);
            boolean g2 = hasLeadingEmptyStackGuard(mReq, 1);
            boolean g3 = hasLeadingEmptyStackGuard(mFill, 2);
            if (g1 && g2 && g3) return RC_OK;
            if (g1 || g2 || g3) {
                System.err.println("PRECOND_FAIL: GenericItemFilling partial guard state " + g1 + "/" + g2 + "/" + g3);
                return RC_PRECOND_FAIL;
            }
            if (checkOnly) return RC_NEEDS_PATCH;
            prependEmptyStackGuard(mCan, 1, new Object[] { LEVEL_OWNER, IS_OWNER }, retFalse());
            prependEmptyStackGuard(mReq, 1, new Object[] { LEVEL_OWNER, IS_OWNER, FS_OWNER }, retMinusOne());
            prependEmptyStackGuard(mFill, 2, new Object[] { LEVEL_OWNER, Opcodes.INTEGER, IS_OWNER, FS_OWNER }, retEmptyStack());
            return RC_OK;
        }
        return RC_OK;
    }

    static int patchCallerClass(Path inDir, Path outDir, boolean checkOnly, String rel, int expectedCount) throws Exception {
        ClassReader[] crBox = new ClassReader[1];
        ClassNode cn = readClass(inDir.resolve(rel), crBox);

        List<MethodInsnNode> origCalls = new ArrayList<>();
        int patchedCalls = 0;
        for (MethodNode mn : cn.methods) {
            for (AbstractInsnNode insn : mn.instructions) {
                if (insn instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC && FOR_STACK_DESC.equals(mi.desc)) {
                    if (IA_OWNER.equals(mi.owner) && "forStack".equals(mi.name)) {
                        origCalls.add(mi);
                    } else if (TH_OWNER.equals(mi.owner) && M_SAFE_FOR_STACK.equals(mi.name)) {
                        patchedCalls++;
                    }
                }
            }
        }

        boolean callsPatched;
        if (origCalls.isEmpty() && patchedCalls == expectedCount) {
            callsPatched = true;
        } else if (origCalls.size() == expectedCount && patchedCalls == 0) {
            callsPatched = false;
        } else {
            System.err.println(
                "PRECOND_FAIL: " + rel + " expected " + expectedCount
                + " ItemAccess.forStack sites, found orig=" + origCalls.size() + " patched=" + patchedCalls
            );
            return RC_PRECOND_FAIL;
        }

        boolean hasExtra = GIE_REL.equals(rel) || GIF_REL.equals(rel);
        int extraCheck = hasExtra ? checkOrPatchExtraGuards(cn, rel, true) : RC_OK;
        if (extraCheck == RC_PRECOND_FAIL) return RC_PRECOND_FAIL;

        if (callsPatched && extraCheck == RC_OK) return RC_OK;
        if (hasExtra && callsPatched != (extraCheck == RC_OK)) {
            System.err.println("PRECOND_FAIL: " + rel + " partial state callsPatched=" + callsPatched + " extraCheck=" + extraCheck);
            return RC_PRECOND_FAIL;
        }
        if (checkOnly) return RC_NEEDS_PATCH;

        for (MethodInsnNode mi : origCalls) {
            mi.owner = TH_OWNER;
            mi.name = M_SAFE_FOR_STACK;
            mi.itf = false;
        }
        int extraApply = checkOrPatchExtraGuards(cn, rel, false);
        if (extraApply != RC_OK) return RC_PRECOND_FAIL;

        writeClass(outDir, rel, crBox[0], cn);
        return RC_OK;
    }
}
'''


def find_java_tool(tool: str) -> str:
    ext = ".exe" if os.name == "nt" else ""
    jh = os.environ.get("JAVA_HOME")
    if jh:
        cand = pathlib.Path(jh) / "bin" / f"{tool}{ext}"
        if cand.is_file():
            return str(cand)
    found = shutil.which(tool)
    if found:
        return found
    raise FileNotFoundError(f"Could not locate {tool} (set JAVA_HOME or PATH)")


def find_asm_classpath(asm_dir: str | None) -> str:
    candidates: list[pathlib.Path] = []
    if asm_dir:
        candidates.append(pathlib.Path(asm_dir))
    env_dir = os.environ.get("ASM_LIB_DIR")
    if env_dir:
        candidates.append(pathlib.Path(env_dir))
    candidates.extend([
        pathlib.Path.home() / "Documents" / "OalgoCraft Server" / "libraries" / "org" / "ow2" / "asm",
        pathlib.Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm",
    ])
    for root in candidates:
        if not root.is_dir():
            continue
        jars: list[str] = []
        for art in ("asm", "asm-tree", "asm-commons", "asm-util"):
            found = sorted(
                p for p in root.rglob(f"{art}-9.*.jar")
                if not p.name.endswith(("-sources.jar", "-javadoc.jar"))
            )
            if found:
                jars.append(str(found[-1]))
        if len(jars) >= 2:
            return os.pathsep.join(jars)
    raise FileNotFoundError("Could not locate OW2 ASM 9.x JARs (pass --asm-dir or set ASM_LIB_DIR)")


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def rewrite_jar_deterministic(src_jar: pathlib.Path, out_jar: pathlib.Path, replacements: dict[str, bytes]) -> None:
    entries: dict[str, tuple[bytes, int]] = {}
    with zipfile.ZipFile(src_jar, "r") as zin:
        for info in zin.infolist():
            if info.is_dir():
                continue
            name = info.filename
            upper = name.upper()
            if upper.startswith("META-INF/") and upper.endswith((".SF", ".RSA", ".DSA", ".EC")):
                continue
            if name in replacements:
                data = replacements[name]
                compress_type = zipfile.ZIP_DEFLATED
            else:
                data = zin.read(name)
                if name.startswith("META-INF/jarjar/") and name.endswith(".jar"):
                    compress_type = zipfile.ZIP_STORED
                else:
                    compress_type = info.compress_type
            entries[name] = (data, compress_type)

    for name, data in replacements.items():
        if name not in entries:
            entries[name] = (data, zipfile.ZIP_DEFLATED)

    tmp_jar = out_jar.with_suffix(out_jar.suffix + ".tmp")
    with zipfile.ZipFile(tmp_jar, "w") as zout:
        for name in sorted(entries.keys()):
            data, compress_type = entries[name]
            zi = zipfile.ZipInfo(filename=name, date_time=ZIP_DT)
            zi.compress_type = compress_type
            zi.external_attr = 0o644 << 16
            zout.writestr(zi, data, compress_type=compress_type)
    os.replace(tmp_jar, out_jar)


def compile_java_patcher(work_dir: pathlib.Path, asm_cp: str) -> pathlib.Path:
    java_src = work_dir / "V21CreateItemAccessForStackPatcher.java"
    java_src.write_text(JAVA_PATCHER_SRC, encoding="utf-8", newline="\n")
    classes_dir = work_dir / "classes"
    classes_dir.mkdir(parents=True, exist_ok=True)
    javac = find_java_tool("javac")
    proc = subprocess.run(
        [javac, "-cp", asm_cp, "-d", str(classes_dir), str(java_src)],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        sys.stderr.write(proc.stdout)
        sys.stderr.write(proc.stderr)
        raise RuntimeError(f"javac failed with rc={proc.returncode}")
    return classes_dir


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(
        description="Guard all ItemAccess.forStack(ItemStack) call sites in Create-Suite-26.4.jar."
    )
    ap.add_argument("jar", type=pathlib.Path, help="Path to Create-Suite-26.4.jar")
    ap.add_argument("--check", action="store_true", help="Check only (rc=0 already patched, rc=1 needs patch, rc=2 precondition fail)")
    ap.add_argument("--output", type=pathlib.Path, default=None, help="Output JAR path (defaults to in-place)")
    ap.add_argument("--asm-dir", type=str, default=None, help="Directory containing OW2 ASM 9.x JARs")
    args = ap.parse_args(argv)

    src_jar = args.jar.resolve()
    if not src_jar.is_file():
        sys.stderr.write(f"PRECOND_FAIL: missing JAR {src_jar}\n")
        return 2
    out_jar = args.output.resolve() if args.output else src_jar

    asm_cp = find_asm_classpath(args.asm_dir)
    java_exe = find_java_tool("java")

    with tempfile.TemporaryDirectory(prefix="v21_create_forstack_") as td:
        work = pathlib.Path(td)
        classes_dir = compile_java_patcher(work, asm_cp)
        in_dir = work / "in"
        out_dir = work / "out"
        in_dir.mkdir()
        out_dir.mkdir()

        known_targets = set(TARGET_CLASSES) | {EMPTY_ACCESS_REL}
        with zipfile.ZipFile(src_jar, "r") as zf:
            names = set(zf.namelist())
            for rel in TARGET_CLASSES:
                if rel not in names:
                    sys.stderr.write(f"PRECOND_FAIL: missing class {rel}\n")
                    return 2
                dest = in_dir / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(zf.read(rel))
            if EMPTY_ACCESS_REL in names:
                dest = in_dir / EMPTY_ACCESS_REL
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(zf.read(EMPTY_ACCESS_REL))

            # Verify no unexpected extra class calls ItemAccess.forStack
            for name in sorted(names):
                if not name.endswith(".class") or name in known_targets:
                    continue
                raw = zf.read(name)
                if b"net/neoforged/neoforge/transfer/access/ItemAccess" in raw and b"forStack" in raw:
                    sys.stderr.write(f"PRECOND_FAIL: unexpected unpatched ItemAccess.forStack reference in {name}\n")
                    return 2

        mode = "check" if args.check else "apply"
        cp = os.pathsep.join([str(classes_dir), asm_cp])
        proc = subprocess.run(
            [java_exe, "-cp", cp, "V21CreateItemAccessForStackPatcher", mode, str(in_dir), str(out_dir)],
            capture_output=True,
            text=True,
        )
        if proc.stdout:
            sys.stdout.write(proc.stdout)
        if proc.stderr:
            sys.stderr.write(proc.stderr)
        if proc.returncode != 0:
            return proc.returncode
        if args.check:
            return 0

        replacements: dict[str, bytes] = {}
        for p in sorted(out_dir.rglob("*.class")):
            rel = p.relative_to(out_dir).as_posix()
            replacements[rel] = p.read_bytes()

        if replacements:
            rewrite_jar_deterministic(src_jar, out_jar, replacements)
            print(
                f"PATCHED {len(replacements)} classes -> {out_jar} "
                f"({out_jar.stat().st_size} B, sha256={sha256_file(out_jar)})"
            )
        else:
            if out_jar != src_jar:
                shutil.copy2(src_jar, out_jar)
            print(f"ALREADY_PATCHED -> {out_jar} ({out_jar.stat().st_size} B, sha256={sha256_file(out_jar)})")

    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
