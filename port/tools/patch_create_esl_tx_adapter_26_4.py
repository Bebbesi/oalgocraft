#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Create-Suite-26.4.jar
(nested JiJ `META-INF/jarjar/esl-neoforge-26.4-1.0.3+neoforge-mc26.4.jar`):
Fix ESL `E2FEnergyStorageAdapter` LIFO/FIFO transaction stack mismatch crash.

Root cause:
  `E2FEnergyStorageAdapter$1.createSnapshot()` opens a `NeoForgeTransaction` on ESL's
  global thread-local `NeoForgeTransactionStack`. When a multi-sided energy exporter
  (such as Powah `Furnator` / `Energy Cell` `extractFromSides`) pushes energy into
  2+ Create: New Age blocks within a single NeoForge `Transaction`, NeoForge invokes
  `SnapshotJournal.onRootCommit` in FIFO order while `NeoForgeTransaction.validateDepth()`
  enforces LIFO pop order ->
    `IllegalStateException: You can only operate transaction on the top of transaction stack`
  plus permanent thread-local `TransactionStack` corruption.

Fix (idempotent, deterministic, OW2 ASM 9.x on the nested ESL JiJ JAR):
  1. Synthesize `org/antarcticgardens/esl/neoforge/energy/OalgoStandaloneEslTx`
     implementing `org/antarcticgardens/esl/transaction/Transaction` (all 9 methods)
     with per-adapter parent-linked nesting (`parent`, `depth`, `open`, `closeCallbacks`,
     `outerCloseCallbacks`) and idempotent `closeInternal(TransactionResult)` that
     runs callbacks inside `try/catch (Exception)` logging via `ESL.LOGGER.error(e)`
     and NEVER touches global `TransactionStack`.
  2. Patch `org/antarcticgardens/esl/neoforge/energy/E2FEnergyStorageAdapter$1`
     (marker `oalgo$eslTxAdapter26`):
     - `createSnapshot()`: opens nested `OalgoStandaloneEslTx` when `this$0.activeTx`
       is an open `OalgoStandaloneEslTx`, else creates a root `OalgoStandaloneEslTx(null)`,
       stores it in `this$0.activeTx`, and returns it.
     - `revertToSnapshot(Transaction snap)`: walks `this$0.activeTx` up `parent` aborting
       every open node until `snap`, aborts/closes `snap` if open, and restores
       `this$0.activeTx = (snap instanceof OalgoStandaloneEslTx st) ? st.parent : null`.
     - `onRootCommit(Transaction rootSnap)`: walks `this$0.activeTx` up `parent`
       committing every open node in LIFO order down to and including `rootSnap`,
       and clears `this$0.activeTx = null`.

Packaging invariants:
  - Uses `ClassReader.accept(cn, 0)` + `ClassWriter(COMPUTE_MAXS)` ONLY (never
    `COMPUTE_FRAMES` or `EXPAND_FRAMES`), explicit `FrameNode`s, verified with
    `CheckClassAdapter`, unique `(name, desc)` member checks, and
    `Analyzer<>(new BasicVerifier())`.
  - Inner ESL JiJ JAR rewritten deterministically (`1980-01-01 00:00:00`, sorted entries,
    signatures stripped) and stored as `ZIP_STORED` inside outer `Create-Suite-26.4.jar`
    (also `1980-01-01 00:00:00`, sorted entries, all `META-INF/jarjar/*.jar` `ZIP_STORED`,
    signatures stripped, atomic replace).

Usage:
  python port/tools/patch_create_esl_tx_adapter_26_4.py --check <jar_or_mods_dir>
  python port/tools/patch_create_esl_tx_adapter_26_4.py --apply <jar_or_mods_dir>
Exit codes: 0 patched/up-to-date, 1 unpatched (--check), 2 error/precondition fail.
"""
from __future__ import annotations

import argparse
import io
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
ESL_JIJ_ENTRY = "META-INF/jarjar/esl-neoforge-26.4-1.0.3+neoforge-mc26.4.jar"
FIXED_ZIP_TIME = (1980, 1, 1, 0, 0, 0)
DEFLATE_LEVEL = 6

ADAPTER1_CLS = "org/antarcticgardens/esl/neoforge/energy/E2FEnergyStorageAdapter$1.class"
STANDALONE_TX_CLS = "org/antarcticgardens/esl/neoforge/energy/OalgoStandaloneEslTx.class"

JAVA_PATCHER_SRC = r"""
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.HashSet;
import java.util.Set;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FieldNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.IincInsnNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TryCatchBlockNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class CreateEslTxAdapterPatcher implements Opcodes {
    static final int RC_OK = 0;
    static final int RC_NEEDS_PATCH = 1;
    static final int RC_PRECOND_FAIL = 2;

    static final String MARKER = "oalgo$eslTxAdapter26";

    static final String ADAPTER = "org/antarcticgardens/esl/neoforge/energy/E2FEnergyStorageAdapter";
    static final String ADAPTER1 = "org/antarcticgardens/esl/neoforge/energy/E2FEnergyStorageAdapter$1";
    static final String STX = "org/antarcticgardens/esl/neoforge/energy/OalgoStandaloneEslTx";
    static final String ESL = "org/antarcticgardens/esl/ESL";
    static final String TX = "org/antarcticgardens/esl/transaction/Transaction";
    static final String TX_CTX = "org/antarcticgardens/esl/transaction/TransactionContext";
    static final String CLOSE_CB = "org/antarcticgardens/esl/transaction/TransactionContext$CloseCallback";
    static final String OUTER_CB = "org/antarcticgardens/esl/transaction/TransactionContext$OuterCloseCallback";
    static final String TX_RES = "org/antarcticgardens/esl/transaction/TransactionResult";
    static final String LOGGER = "org/apache/logging/log4j/Logger";

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            System.err.println("Usage: CreateEslTxAdapterPatcher <check|apply> <Adapter1.class> <OalgoStandaloneEslTx.class>");
            System.exit(RC_PRECOND_FAIL);
        }
        String mode = args[0];
        Path pA1 = Path.of(args[1]);
        Path pStx = Path.of(args[2]);

        byte[] bA1 = Files.readAllBytes(pA1);
        ClassNode cA1 = readClass(bA1);

        if (!validatePreconditions(cA1)) {
            System.exit(RC_PRECOND_FAIL);
        }

        boolean done = hasField(cA1, MARKER, "Z") && Files.isRegularFile(pStx);
        if ("check".equals(mode)) {
            if (done) {
                System.out.println("PATCHED E2FEnergyStorageAdapter$1 + OalgoStandaloneEslTx");
                System.exit(RC_OK);
            }
            System.out.println("UNPATCHED marker=" + hasField(cA1, MARKER, "Z") + " stx=" + Files.isRegularFile(pStx));
            System.exit(RC_NEEDS_PATCH);
        }

        if ("apply".equals(mode)) {
            if (done) {
                System.out.println("ALREADY_PATCHED");
                System.exit(RC_OK);
            }
            if (!hasField(cA1, MARKER, "Z")) {
                patchAdapter1(cA1);
                Files.write(pA1, writeAndVerify(bA1, cA1));
            }
            byte[] bStx = buildStandaloneTxClass();
            verifyClassBytes(bStx);
            Files.write(pStx, bStx);
            System.out.println("PATCHED E2FEnergyStorageAdapter$1 + OalgoStandaloneEslTx");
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

    static boolean validatePreconditions(ClassNode cA1) {
        if (!ADAPTER1.equals(cA1.name)
                || !hasField(cA1, "this$0", "L" + ADAPTER + ";")
                || findMethod(cA1, "createSnapshot", "()L" + TX + ";") == null
                || findMethod(cA1, "revertToSnapshot", "(L" + TX + ";)V") == null
                || findMethod(cA1, "onRootCommit", "(L" + TX + ";)V") == null) {
            System.err.println("PRECOND_FAIL: E2FEnergyStorageAdapter$1 shape mismatch");
            return false;
        }
        return true;
    }

    // -------------------------------------------------------------------------
    // 1. Synthesize org/antarcticgardens/esl/neoforge/energy/OalgoStandaloneEslTx
    // -------------------------------------------------------------------------
    static byte[] buildStandaloneTxClass() {
        ClassNode cn = new ClassNode();
        cn.version = V21;
        cn.access = ACC_PUBLIC | ACC_FINAL | ACC_SUPER;
        cn.name = STX;
        cn.superName = "java/lang/Object";
        cn.interfaces.add(TX);

        cn.fields.add(new FieldNode(ACC_PUBLIC | ACC_FINAL, "parent", "L" + STX + ";", null, null));
        cn.fields.add(new FieldNode(ACC_PUBLIC | ACC_FINAL, "depth", "I", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE, "open", "Z", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_FINAL, "closeCallbacks", "Ljava/util/ArrayList;", null, null));
        cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_FINAL, "outerCloseCallbacks", "Ljava/util/ArrayList;", null, null));

        // public OalgoStandaloneEslTx(OalgoStandaloneEslTx parent)
        MethodNode ctor = new MethodNode(ACC_PUBLIC, "<init>", "(L" + STX + ";)V", null, null);
        {
            InsnList il = ctor.instructions;
            LabelNode lZero = new LabelNode();
            LabelNode lSetDepth = new LabelNode();

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new FieldInsnNode(PUTFIELD, STX, "parent", "L" + STX + ";"));

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IFNULL, lZero));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new FieldInsnNode(GETFIELD, STX, "depth", "I"));
            il.add(new InsnNode(ICONST_1));
            il.add(new InsnNode(IADD));
            il.add(new JumpInsnNode(GOTO, lSetDepth));

            il.add(lZero);
            il.add(new FrameNode(F_FULL, 2, new Object[] { STX, STX }, 1, new Object[] { STX }));
            il.add(new InsnNode(ICONST_0));

            il.add(lSetDepth);
            il.add(new FrameNode(F_FULL, 2, new Object[] { STX, STX }, 2, new Object[] { STX, INTEGER }));
            il.add(new FieldInsnNode(PUTFIELD, STX, "depth", "I"));

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ICONST_1));
            il.add(new FieldInsnNode(PUTFIELD, STX, "open", "Z"));

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new TypeInsnNode(NEW, "java/util/ArrayList"));
            il.add(new InsnNode(DUP));
            il.add(new MethodInsnNode(INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
            il.add(new FieldInsnNode(PUTFIELD, STX, "closeCallbacks", "Ljava/util/ArrayList;"));

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new TypeInsnNode(NEW, "java/util/ArrayList"));
            il.add(new InsnNode(DUP));
            il.add(new MethodInsnNode(INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
            il.add(new FieldInsnNode(PUTFIELD, STX, "outerCloseCallbacks", "Ljava/util/ArrayList;"));
            il.add(new InsnNode(RETURN));
        }
        cn.methods.add(ctor);

        // 1. commit()
        MethodNode mCommit = new MethodNode(ACC_PUBLIC, "commit", "()V", null, null);
        mCommit.instructions.add(new VarInsnNode(ALOAD, 0));
        mCommit.instructions.add(new FieldInsnNode(GETSTATIC, TX_RES, "COMMITTED", "L" + TX_RES + ";"));
        mCommit.instructions.add(new MethodInsnNode(INVOKESPECIAL, STX, "closeInternal", "(L" + TX_RES + ";)V", false));
        mCommit.instructions.add(new InsnNode(RETURN));
        cn.methods.add(mCommit);

        // 2. abort()
        MethodNode mAbort = new MethodNode(ACC_PUBLIC, "abort", "()V", null, null);
        mAbort.instructions.add(new VarInsnNode(ALOAD, 0));
        mAbort.instructions.add(new FieldInsnNode(GETSTATIC, TX_RES, "ABORTED", "L" + TX_RES + ";"));
        mAbort.instructions.add(new MethodInsnNode(INVOKESPECIAL, STX, "closeInternal", "(L" + TX_RES + ";)V", false));
        mAbort.instructions.add(new InsnNode(RETURN));
        cn.methods.add(mAbort);

        // 3. isOpen()
        MethodNode mIsOpen = new MethodNode(ACC_PUBLIC, "isOpen", "()Z", null, null);
        mIsOpen.instructions.add(new VarInsnNode(ALOAD, 0));
        mIsOpen.instructions.add(new FieldInsnNode(GETFIELD, STX, "open", "Z"));
        mIsOpen.instructions.add(new InsnNode(IRETURN));
        cn.methods.add(mIsOpen);

        // 4. close()
        MethodNode mClose = new MethodNode(ACC_PUBLIC, "close", "()V", null, null);
        {
            InsnList il = mClose.instructions;
            LabelNode lDone = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, STX, "open", "Z"));
            il.add(new JumpInsnNode(IFEQ, lDone));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, STX, "abort", "()V", false));
            il.add(lDone);
            il.add(new FrameNode(F_FULL, 1, new Object[] { STX }, 0, new Object[0]));
            il.add(new InsnNode(RETURN));
        }
        cn.methods.add(mClose);

        // 5. openNested()
        MethodNode mOpenNested = new MethodNode(ACC_PUBLIC, "openNested", "()L" + TX + ";", null, null);
        mOpenNested.instructions.add(new TypeInsnNode(NEW, STX));
        mOpenNested.instructions.add(new InsnNode(DUP));
        mOpenNested.instructions.add(new VarInsnNode(ALOAD, 0));
        mOpenNested.instructions.add(new MethodInsnNode(INVOKESPECIAL, STX, "<init>", "(L" + STX + ";)V", false));
        mOpenNested.instructions.add(new InsnNode(ARETURN));
        cn.methods.add(mOpenNested);

        // 6. getNestingDepth()
        MethodNode mDepth = new MethodNode(ACC_PUBLIC, "getNestingDepth", "()I", null, null);
        mDepth.instructions.add(new VarInsnNode(ALOAD, 0));
        mDepth.instructions.add(new FieldInsnNode(GETFIELD, STX, "depth", "I"));
        mDepth.instructions.add(new InsnNode(IRETURN));
        cn.methods.add(mDepth);

        // 7. getOpenTransaction(int targetDepth)
        MethodNode mGetOpen = new MethodNode(ACC_PUBLIC, "getOpenTransaction", "(I)L" + TX + ";", null, null);
        {
            InsnList il = mGetOpen.instructions;
            LabelNode lLoop = new LabelNode();
            LabelNode lNext = new LabelNode();
            LabelNode lNotFound = new LabelNode();
            Object[] locals = new Object[] { STX, INTEGER, STX };

            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ASTORE, 2));

            il.add(lLoop);
            il.add(new FrameNode(F_FULL, 3, locals, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new JumpInsnNode(IFNULL, lNotFound));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new FieldInsnNode(GETFIELD, STX, "depth", "I"));
            il.add(new VarInsnNode(ILOAD, 1));
            il.add(new JumpInsnNode(IF_ICMPNE, lNext));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new FieldInsnNode(GETFIELD, STX, "open", "Z"));
            il.add(new JumpInsnNode(IFEQ, lNotFound));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new InsnNode(ARETURN));

            il.add(lNext);
            il.add(new FrameNode(F_FULL, 3, locals, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new FieldInsnNode(GETFIELD, STX, "parent", "L" + STX + ";"));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new JumpInsnNode(GOTO, lLoop));

            il.add(lNotFound);
            il.add(new FrameNode(F_FULL, 3, locals, 0, new Object[0]));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new InsnNode(ARETURN));
        }
        cn.methods.add(mGetOpen);

        // 8. addCloseCallback(CloseCallback)
        MethodNode mAddClose = new MethodNode(ACC_PUBLIC, "addCloseCallback", "(L" + CLOSE_CB + ";)V", null, null);
        {
            InsnList il = mAddClose.instructions;
            LabelNode lDone = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IFNULL, lDone));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, STX, "open", "Z"));
            il.add(new JumpInsnNode(IFEQ, lDone));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, STX, "closeCallbacks", "Ljava/util/ArrayList;"));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
            il.add(new InsnNode(POP));
            il.add(lDone);
            il.add(new FrameNode(F_FULL, 2, new Object[] { STX, CLOSE_CB }, 0, new Object[0]));
            il.add(new InsnNode(RETURN));
        }
        cn.methods.add(mAddClose);

        // 9. addOuterCloseCallback(OuterCloseCallback) -> walk to root (depth==0)
        MethodNode mAddOuter = new MethodNode(ACC_PUBLIC, "addOuterCloseCallback", "(L" + OUTER_CB + ";)V", null, null);
        {
            InsnList il = mAddOuter.instructions;
            LabelNode lWalk = new LabelNode();
            LabelNode lAdd = new LabelNode();
            LabelNode lDone = new LabelNode();
            Object[] locals = new Object[] { STX, OUTER_CB, STX };

            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IFNULL, lDone));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ASTORE, 2));

            il.add(lWalk);
            il.add(new FrameNode(F_FULL, 3, locals, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new FieldInsnNode(GETFIELD, STX, "parent", "L" + STX + ";"));
            il.add(new JumpInsnNode(IFNULL, lAdd));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new FieldInsnNode(GETFIELD, STX, "parent", "L" + STX + ";"));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new JumpInsnNode(GOTO, lWalk));

            il.add(lAdd);
            il.add(new FrameNode(F_FULL, 3, locals, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new FieldInsnNode(GETFIELD, STX, "outerCloseCallbacks", "Ljava/util/ArrayList;"));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "add", "(Ljava/lang/Object;)Z", false));
            il.add(new InsnNode(POP));

            il.add(lDone);
            il.add(new FrameNode(F_FULL, 2, new Object[] { STX, OUTER_CB }, 0, new Object[0]));
            il.add(new InsnNode(RETURN));
        }
        cn.methods.add(mAddOuter);

        // private void closeInternal(TransactionResult result)
        MethodNode mCloseInt = new MethodNode(ACC_PRIVATE, "closeInternal", "(L" + TX_RES + ";)V", null, null);
        {
            InsnList il = mCloseInt.instructions;
            LabelNode lOpen = new LabelNode();
            LabelNode lLoop1 = new LabelNode();
            LabelNode lTry1Start = new LabelNode();
            LabelNode lTry1End = new LabelNode();
            LabelNode lCatch1 = new LabelNode();
            LabelNode lNext1 = new LabelNode();
            LabelNode lOuterCheck = new LabelNode();
            LabelNode lLoop2 = new LabelNode();
            LabelNode lTry2Start = new LabelNode();
            LabelNode lTry2End = new LabelNode();
            LabelNode lCatch2 = new LabelNode();
            LabelNode lNext2 = new LabelNode();
            LabelNode lDone = new LabelNode();

            Object[] locals2 = new Object[] { STX, TX_RES };
            Object[] locals3 = new Object[] { STX, TX_RES, INTEGER };

            mCloseInt.tryCatchBlocks.add(new TryCatchBlockNode(lTry1Start, lTry1End, lCatch1, "java/lang/Exception"));
            mCloseInt.tryCatchBlocks.add(new TryCatchBlockNode(lTry2Start, lTry2End, lCatch2, "java/lang/Exception"));

            // if (!this.open) return; this.open = false;
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, STX, "open", "Z"));
            il.add(new JumpInsnNode(IFNE, lOpen));
            il.add(new InsnNode(RETURN));

            il.add(lOpen);
            il.add(new FrameNode(F_FULL, 2, locals2, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new InsnNode(ICONST_0));
            il.add(new FieldInsnNode(PUTFIELD, STX, "open", "Z"));

            // Run closeCallbacks
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 2));

            il.add(lLoop1);
            il.add(new FrameNode(F_FULL, 3, locals3, 0, new Object[0]));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, STX, "closeCallbacks", "Ljava/util/ArrayList;"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "size", "()I", false));
            il.add(new JumpInsnNode(IF_ICMPGE, lOuterCheck));

            il.add(lTry1Start);
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, STX, "closeCallbacks", "Ljava/util/ArrayList;"));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "get", "(I)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, CLOSE_CB));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, CLOSE_CB, "onClose", "(L" + TX_CTX + ";L" + TX_RES + ";)V", true));
            il.add(lTry1End);
            il.add(new JumpInsnNode(GOTO, lNext1));

            il.add(lCatch1);
            il.add(new FrameNode(F_FULL, 3, locals3, 1, new Object[] { "java/lang/Exception" }));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(new FieldInsnNode(GETSTATIC, ESL, "LOGGER", "L" + LOGGER + ";"));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, LOGGER, "error", "(Ljava/lang/Object;)V", true));

            il.add(lNext1);
            il.add(new FrameNode(F_FULL, 3, locals3, 0, new Object[0]));
            il.add(new IincInsnNode(2, 1));
            il.add(new JumpInsnNode(GOTO, lLoop1));

            // If depth == 0, run outerCloseCallbacks
            il.add(lOuterCheck);
            il.add(new FrameNode(F_FULL, 2, locals2, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, STX, "depth", "I"));
            il.add(new JumpInsnNode(IFNE, lDone));

            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 2));

            il.add(lLoop2);
            il.add(new FrameNode(F_FULL, 3, locals3, 0, new Object[0]));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, STX, "outerCloseCallbacks", "Ljava/util/ArrayList;"));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "size", "()I", false));
            il.add(new JumpInsnNode(IF_ICMPGE, lDone));

            il.add(lTry2Start);
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, STX, "outerCloseCallbacks", "Ljava/util/ArrayList;"));
            il.add(new VarInsnNode(ILOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, "java/util/ArrayList", "get", "(I)Ljava/lang/Object;", false));
            il.add(new TypeInsnNode(CHECKCAST, OUTER_CB));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, OUTER_CB, "onOuterClose", "(L" + TX_RES + ";)V", true));
            il.add(lTry2End);
            il.add(new JumpInsnNode(GOTO, lNext2));

            il.add(lCatch2);
            il.add(new FrameNode(F_FULL, 3, locals3, 1, new Object[] { "java/lang/Exception" }));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(new FieldInsnNode(GETSTATIC, ESL, "LOGGER", "L" + LOGGER + ";"));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEINTERFACE, LOGGER, "error", "(Ljava/lang/Object;)V", true));

            il.add(lNext2);
            il.add(new FrameNode(F_FULL, 3, locals3, 0, new Object[0]));
            il.add(new IincInsnNode(2, 1));
            il.add(new JumpInsnNode(GOTO, lLoop2));

            il.add(lDone);
            il.add(new FrameNode(F_FULL, 2, locals2, 0, new Object[0]));
            il.add(new InsnNode(RETURN));
        }
        cn.methods.add(mCloseInt);

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(new CheckClassAdapter(cw, true));
        return cw.toByteArray();
    }

    // -------------------------------------------------------------------------
    // 2. Patch E2FEnergyStorageAdapter$1
    // -------------------------------------------------------------------------
    static void patchAdapter1(ClassNode cn) {
        cn.fields.add(new FieldNode(
                ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC,
                MARKER, "Z", null, Integer.valueOf(1)));

        // createSnapshot() -> Transaction
        MethodNode mCreate = findMethod(cn, "createSnapshot", "()L" + TX + ";");
        mCreate.instructions.clear();
        mCreate.tryCatchBlocks.clear();
        mCreate.localVariables = null;
        {
            InsnList il = mCreate.instructions;
            LabelNode lNewRoot = new LabelNode();
            LabelNode lStore = new LabelNode();

            // Transaction cur = this$0.activeTx;
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, ADAPTER1, "this$0", "L" + ADAPTER + ";"));
            il.add(new FieldInsnNode(GETFIELD, ADAPTER, "activeTx", "L" + TX + ";"));
            il.add(new VarInsnNode(ASTORE, 1));

            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new TypeInsnNode(INSTANCEOF, STX));
            il.add(new JumpInsnNode(IFEQ, lNewRoot));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new TypeInsnNode(CHECKCAST, STX));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, STX, "isOpen", "()Z", false));
            il.add(new JumpInsnNode(IFEQ, lNewRoot));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, STX, "openNested", "()L" + TX + ";", false));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(new JumpInsnNode(GOTO, lStore));

            il.add(lNewRoot);
            il.add(new FrameNode(F_FULL, 2, new Object[] { ADAPTER1, TX }, 0, new Object[0]));
            il.add(new TypeInsnNode(NEW, STX));
            il.add(new InsnNode(DUP));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new MethodInsnNode(INVOKESPECIAL, STX, "<init>", "(L" + STX + ";)V", false));
            il.add(new VarInsnNode(ASTORE, 3));

            il.add(lStore);
            il.add(new FrameNode(F_FULL, 4, new Object[] { ADAPTER1, TX, TOP, TX }, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, ADAPTER1, "this$0", "L" + ADAPTER + ";"));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new FieldInsnNode(PUTFIELD, ADAPTER, "activeTx", "L" + TX + ";"));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new InsnNode(ARETURN));
        }

        // revertToSnapshot(Transaction snap)
        MethodNode mRevert = findMethod(cn, "revertToSnapshot", "(L" + TX + ";)V");
        mRevert.instructions.clear();
        mRevert.tryCatchBlocks.clear();
        mRevert.localVariables = null;
        {
            InsnList il = mRevert.instructions;
            LabelNode lLoop = new LabelNode();
            LabelNode lStepParent = new LabelNode();
            LabelNode lAfterLoop = new LabelNode();
            LabelNode lSnapClose = new LabelNode();
            LabelNode lRestoreActive = new LabelNode();
            LabelNode lSetNull = new LabelNode();

            // Transaction cur = this$0.activeTx;
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, ADAPTER1, "this$0", "L" + ADAPTER + ";"));
            il.add(new FieldInsnNode(GETFIELD, ADAPTER, "activeTx", "L" + TX + ";"));
            il.add(new VarInsnNode(ASTORE, 2));

            // while (cur instanceof OalgoStandaloneEslTx st && cur != snap) { if (st.isOpen()) st.abort(); cur = st.parent; }
            il.add(lLoop);
            il.add(new FrameNode(F_FULL, 3, new Object[] { ADAPTER1, TX, TX }, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new TypeInsnNode(INSTANCEOF, STX));
            il.add(new JumpInsnNode(IFEQ, lAfterLoop));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IF_ACMPEQ, lAfterLoop));

            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new TypeInsnNode(CHECKCAST, STX));
            il.add(new VarInsnNode(ASTORE, 3));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, STX, "isOpen", "()Z", false));
            il.add(new JumpInsnNode(IFEQ, lStepParent));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, STX, "abort", "()V", false));

            il.add(lStepParent);
            il.add(new FrameNode(F_FULL, 4, new Object[] { ADAPTER1, TX, TX, STX }, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 3));
            il.add(new FieldInsnNode(GETFIELD, STX, "parent", "L" + STX + ";"));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new JumpInsnNode(GOTO, lLoop));

            // if (snap != null) { if (snap.isOpen()) snap.abort(); snap.close(); }
            il.add(lAfterLoop);
            il.add(new FrameNode(F_FULL, 3, new Object[] { ADAPTER1, TX, TX }, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IFNULL, lRestoreActive));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, TX, "isOpen", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lSnapClose));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, TX, "abort", "()V", true));

            il.add(lSnapClose);
            il.add(new FrameNode(F_FULL, 3, new Object[] { ADAPTER1, TX, TX }, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, TX, "close", "()V", true));

            // this$0.activeTx = (snap instanceof OalgoStandaloneEslTx stSnap) ? stSnap.parent : null;
            il.add(lRestoreActive);
            il.add(new FrameNode(F_FULL, 3, new Object[] { ADAPTER1, TX, TX }, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new TypeInsnNode(INSTANCEOF, STX));
            il.add(new JumpInsnNode(IFEQ, lSetNull));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, ADAPTER1, "this$0", "L" + ADAPTER + ";"));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new TypeInsnNode(CHECKCAST, STX));
            il.add(new FieldInsnNode(GETFIELD, STX, "parent", "L" + STX + ";"));
            il.add(new FieldInsnNode(PUTFIELD, ADAPTER, "activeTx", "L" + TX + ";"));
            il.add(new InsnNode(RETURN));

            il.add(lSetNull);
            il.add(new FrameNode(F_FULL, 3, new Object[] { ADAPTER1, TX, TX }, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, ADAPTER1, "this$0", "L" + ADAPTER + ";"));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new FieldInsnNode(PUTFIELD, ADAPTER, "activeTx", "L" + TX + ";"));
            il.add(new InsnNode(RETURN));
        }

        // onRootCommit(Transaction rootSnap)
        MethodNode mCommit = findMethod(cn, "onRootCommit", "(L" + TX + ";)V");
        mCommit.instructions.clear();
        mCommit.tryCatchBlocks.clear();
        mCommit.localVariables = null;
        {
            InsnList il = mCommit.instructions;
            LabelNode lLoop = new LabelNode();
            LabelNode lCheckRoot = new LabelNode();
            LabelNode lAfterLoop = new LabelNode();
            LabelNode lClearActive = new LabelNode();

            // Transaction cur = this$0.activeTx; boolean committedRoot = false;
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, ADAPTER1, "this$0", "L" + ADAPTER + ";"));
            il.add(new FieldInsnNode(GETFIELD, ADAPTER, "activeTx", "L" + TX + ";"));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new InsnNode(ICONST_0));
            il.add(new VarInsnNode(ISTORE, 3));

            // while (cur instanceof OalgoStandaloneEslTx st) { if (st.isOpen()) st.commit(); if (cur == rootSnap) { committedRoot=true; break; } cur = st.parent; }
            il.add(lLoop);
            il.add(new FrameNode(F_FULL, 4, new Object[] { ADAPTER1, TX, TX, INTEGER }, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new TypeInsnNode(INSTANCEOF, STX));
            il.add(new JumpInsnNode(IFEQ, lAfterLoop));
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new TypeInsnNode(CHECKCAST, STX));
            il.add(new VarInsnNode(ASTORE, 4));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, STX, "isOpen", "()Z", false));
            il.add(new JumpInsnNode(IFEQ, lCheckRoot));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new MethodInsnNode(INVOKEVIRTUAL, STX, "commit", "()V", false));

            il.add(lCheckRoot);
            il.add(new FrameNode(F_FULL, 5, new Object[] { ADAPTER1, TX, TX, INTEGER, STX }, 0, new Object[0]));
            LabelNode lNext = new LabelNode();
            il.add(new VarInsnNode(ALOAD, 2));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IF_ACMPNE, lNext));
            il.add(new InsnNode(ICONST_1));
            il.add(new VarInsnNode(ISTORE, 3));
            il.add(new JumpInsnNode(GOTO, lAfterLoop));

            il.add(lNext);
            il.add(new FrameNode(F_FULL, 5, new Object[] { ADAPTER1, TX, TX, INTEGER, STX }, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 4));
            il.add(new FieldInsnNode(GETFIELD, STX, "parent", "L" + STX + ";"));
            il.add(new VarInsnNode(ASTORE, 2));
            il.add(new JumpInsnNode(GOTO, lLoop));

            // if (!committedRoot && rootSnap != null && rootSnap.isOpen()) rootSnap.commit();
            il.add(lAfterLoop);
            il.add(new FrameNode(F_FULL, 4, new Object[] { ADAPTER1, TX, TX, INTEGER }, 0, new Object[0]));
            il.add(new VarInsnNode(ILOAD, 3));
            il.add(new JumpInsnNode(IFNE, lClearActive));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new JumpInsnNode(IFNULL, lClearActive));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, TX, "isOpen", "()Z", true));
            il.add(new JumpInsnNode(IFEQ, lClearActive));
            il.add(new VarInsnNode(ALOAD, 1));
            il.add(new MethodInsnNode(INVOKEINTERFACE, TX, "commit", "()V", true));

            il.add(lClearActive);
            il.add(new FrameNode(F_FULL, 4, new Object[] { ADAPTER1, TX, TX, INTEGER }, 0, new Object[0]));
            il.add(new VarInsnNode(ALOAD, 0));
            il.add(new FieldInsnNode(GETFIELD, ADAPTER1, "this$0", "L" + ADAPTER + ";"));
            il.add(new InsnNode(ACONST_NULL));
            il.add(new FieldInsnNode(PUTFIELD, ADAPTER, "activeTx", "L" + TX + ";"));
            il.add(new InsnNode(RETURN));
        }
    }

    static byte[] writeAndVerify(byte[] origRaw, ClassNode cn) throws Exception {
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
    src = work_dir / "CreateEslTxAdapterPatcher.java"
    src.write_text(JAVA_PATCHER_SRC.lstrip(), encoding="utf-8")
    res = subprocess.run(
        [javac, "--release", "21", "-cp", asm_cp, "-d", str(work_dir), str(src)],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stderr}\n{res.stdout}")


def rewrite_inner_jar_bytes(orig_inner: bytes, updates: dict[str, bytes]) -> bytes:
    entries: dict[str, tuple[bytes, int]] = {}
    with zipfile.ZipFile(io.BytesIO(orig_inner), "r") as zin:
        seen: set[str] = set()
        for info in zin.infolist():
            if info.is_dir():
                continue
            name = info.filename
            if is_signature_entry(name):
                continue
            if name in seen:
                raise ValueError(f"Duplicate entry in inner ESL jar: {name}")
            seen.add(name)
            if name in updates:
                entries[name] = (updates[name], zipfile.ZIP_DEFLATED)
                continue
            data = zin.read(name)
            compress = zipfile.ZIP_STORED if info.compress_type == zipfile.ZIP_STORED else zipfile.ZIP_DEFLATED
            entries[name] = (data, compress)
    for name, data in updates.items():
        if name not in entries:
            entries[name] = (data, zipfile.ZIP_DEFLATED)

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zout:
        for name in sorted(entries.keys()):
            data, compress = entries[name]
            zi = zipfile.ZipInfo(name, date_time=FIXED_ZIP_TIME)
            zi.compress_type = compress
            zi.external_attr = 0o100644 << 16
            if compress == zipfile.ZIP_DEFLATED:
                zout.writestr(zi, data, compress_type=compress, compresslevel=DEFLATE_LEVEL)
            else:
                zout.writestr(zi, data, compress_type=compress)
    out_bytes = buf.getvalue()
    with zipfile.ZipFile(io.BytesIO(out_bytes), "r") as zchk:
        bad = zchk.testzip()
        if bad is not None:
            raise RuntimeError(f"Corrupt entry in rewritten inner ESL jar: {bad}")
    return out_bytes


def rewrite_outer_jar_deterministic(jar_path: Path, inner_entry: str, inner_bytes: bytes) -> None:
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
                raise ValueError(f"Duplicate entry in outer jar {jar_path.name}: {name}")
            seen.add(name)
            if name == inner_entry:
                # HARD INVARIANT: META-INF/jarjar/*.jar MUST be ZIP_STORED!
                entries[name] = (inner_bytes, zipfile.ZIP_STORED)
                continue
            data = zin.read(name)
            fn_low = name.lower()
            must_store = (
                (fn_low.startswith("meta-inf/jarjar/") and fn_low.endswith(".jar"))
                or info.compress_type == zipfile.ZIP_STORED
            )
            entries[name] = (data, zipfile.ZIP_STORED if must_store else zipfile.ZIP_DEFLATED)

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
            jij_info = zchk.getinfo(inner_entry)
            if jij_info.compress_type != zipfile.ZIP_STORED:
                raise RuntimeError(f"Nested JiJ JAR {inner_entry} is not ZIP_STORED!")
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

    with tempfile.TemporaryDirectory(prefix="create_esl_tx_adapter_") as td:
        wd = Path(td)
        compile_java_patcher(wd, asm_cp)

        with zipfile.ZipFile(jar_path, "r") as zf:
            if ESL_JIJ_ENTRY not in zf.namelist():
                print(f"ERROR: Missing nested JiJ {ESL_JIJ_ENTRY} in {jar_path}", file=sys.stderr)
                return 2
            orig_inner = zf.read(ESL_JIJ_ENTRY)

        with zipfile.ZipFile(io.BytesIO(orig_inner), "r") as izf:
            inames = set(izf.namelist())
            if ADAPTER1_CLS not in inames:
                print(f"ERROR: Missing {ADAPTER1_CLS} inside {ESL_JIJ_ENTRY}", file=sys.stderr)
                return 2
            old_a1 = izf.read(ADAPTER1_CLS)
            old_stx = izf.read(STANDALONE_TX_CLS) if STANDALONE_TX_CLS in inames else None

        p_a1 = wd / "E2FEnergyStorageAdapter_1.class"
        p_stx = wd / "OalgoStandaloneEslTx.class"
        p_a1.write_bytes(old_a1)
        if old_stx is not None:
            p_stx.write_bytes(old_stx)

        cp = f"{wd}{os.pathsep}{asm_cp}"
        res = subprocess.run(
            [java, "-cp", cp, "CreateEslTxAdapterPatcher", mode_str, str(p_a1), str(p_stx)],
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

        new_a1 = p_a1.read_bytes()
        new_stx = p_stx.read_bytes()

        before_sha = sha256_file(jar_path)
        if old_a1 == new_a1 and old_stx == new_stx:
            print(f"APPLY {jar_path.name}: ALREADY_PATCHED sha256={before_sha[:12]}")
            return 0

        new_inner = rewrite_inner_jar_bytes(orig_inner, {
            ADAPTER1_CLS: new_a1,
            STANDALONE_TX_CLS: new_stx,
        })
        rewrite_outer_jar_deterministic(jar_path, ESL_JIJ_ENTRY, new_inner)
        verify_zip_integrity(jar_path)
        after_sha = sha256_file(jar_path)
        print(f"APPLY {jar_path.name}: {out} sha256={before_sha[:12]}->{after_sha[:12]}")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
