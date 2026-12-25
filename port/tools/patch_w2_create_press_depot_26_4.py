#!/usr/bin/env python3
"""Preserve TransportedItemStack.locked and lockedExternally across NeoForge SnapshotJournal snapshots.

Root cause (Create 6.0.11 / Create-Suite-26.4.jar):
  `TransportedItemStack.copy()` delegates to `getSimilar()`, which intentionally
  does not copy `locked` or `lockedExternally` (both reset to `false`).
  When Create 6.0.11 was ported to NeoForge 26.4's Transfer API, four
  `SnapshotJournal` subclasses began calling `TransportedItemStack.copy()` in
  `createSnapshot()`:
    - `DepotItemHandler$Journal.createSnapshot()` (`heldItem` and `incoming`)
    - `TradingDepotItemHandler$Journal.createSnapshot()` (`behaviour.getOffer()`)
    - `ItemDrainItemHandler$1.createSnapshot()` (`blockEntity.heldItem`)
    - `RollTableItemHandler$1.createSnapshot()` (`be.heldItem`)
  And `DepotItemHandler.extract()` calls `held.copy()` on partial extraction of
  a held stack.

  Whenever any neighboring extractor (for example a Smart Chute below a Depot)
  runs a simulated extraction via `ItemHelper.extract` ->
  `TransferHelper.extractItem(..., simulate=true)`, it opens a root
  `Transaction`, calls `extract(...)` (which invokes `journal.updateSnapshots`),
  and closes the transaction without committing. `SnapshotJournal.revertToSnapshot`
  then replaces `heldItem` with the snapshot copy where `locked == false`.
  On the next tick, `DepotBehaviour` treats the item as newly received and calls
  `onItemReceived` instead of `whenItemHeld`, so a Mechanical Press over a Depot
  cycles endlessly (`Running=1, Finished=1, Mode=1`) without ever pressing.

Fix (idempotent, deterministic, OW2 ASM 9.x):
  Injects a private static synthetic helper `oalgo$snapshotCopy(TransportedItemStack)`
  into each of the five target classes that calls `src.copy()` and preserves
  `locked` and `lockedExternally`, then replaces the `INVOKEVIRTUAL
  TransportedItemStack.copy()L...;` instructions in the exact snapshot/partial-extract
  methods with `INVOKESTATIC <owner>.oalgo$snapshotCopy`.
  `TransportedItemStack.copy()` itself is left untouched so split/new items keep
  upstream semantics.

  Stack effects and descriptors are identical (`[ref] -> [ref]`), so existing
  `FrameNode`s and `StackMapTable` targets stay intact (`ClassReader.EXPAND_FRAMES`
  + `ClassWriter.COMPUTE_MAXS`, no `COMPUTE_FRAMES`). Every emitted class is
  verified with `CheckClassAdapter` (data-flow off/on) and `BasicVerifier`.
  Jar rewriting uses `jar_tools.rewrite_jar_atomic`, preserving entry order,
  timestamps, attributes, and `ZIP_STORED` on nested jars.

Usage:
  python port/tools/patch_w2_create_press_depot_26_4.py --check <jar_or_mods_dir>
  python port/tools/patch_w2_create_press_depot_26_4.py --apply <jar_or_mods_dir>
  python port/tools/patch_w2_create_press_depot_26_4.py --self-test <jar_or_mods_dir>
Exit code: 0 patched/up to date, 1 unpatched (--check), 2 error.
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import (
    find_asm_classpath,
    find_java_tool,
    find_java_tools,
    is_signature_entry,
    rewrite_jar_atomic,
    sha256_file,
    verify_zip_integrity,
)

TARGET_JAR_NAME = "Create-Suite-26.4.jar"
NEG_CLASS = "com/simibubi/create/content/kinetics/belt/transport/TransportedItemStack.class"

TARGETS: list[tuple[str, str, str, int]] = [
    (
        "com/simibubi/create/content/logistics/depot/DepotItemHandler$Journal",
        "createSnapshot",
        "()Lcom/simibubi/create/content/logistics/depot/DepotItemHandler$Snapshot;",
        2,
    ),
    (
        "com/simibubi/create/content/logistics/depot/DepotItemHandler",
        "extract",
        "(ILnet/neoforged/neoforge/transfer/item/ItemResource;ILnet/neoforged/neoforge/transfer/transaction/TransactionContext;)I",
        1,
    ),
    (
        "com/cake/trading_floor/content/trading_depot/TradingDepotItemHandler$Journal",
        "createSnapshot",
        "()Lcom/cake/trading_floor/content/trading_depot/TradingDepotItemHandler$Snapshot;",
        1,
    ),
    (
        "com/simibubi/create/content/fluids/drain/ItemDrainItemHandler$1",
        "createSnapshot",
        "()Lcom/simibubi/create/content/kinetics/belt/transport/TransportedItemStack;",
        1,
    ),
    (
        "dev/lopyluna/dndesires/content/blocks/logistics/roll_table/RollTableItemHandler$1",
        "createSnapshot",
        "()Lcom/simibubi/create/content/kinetics/belt/transport/TransportedItemStack;",
        1,
    ),
]

JAVA_HELPER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public class PatchCreatePressDepot {
    static final String TIS = "com/simibubi/create/content/kinetics/belt/transport/TransportedItemStack";
    static final String TIS_DESC = "L" + TIS + ";";
    static final String COPY_DESC = "()" + TIS_DESC;
    static final String HELPER_NAME = "oalgo$snapshotCopy";
    static final String HELPER_DESC = "(" + TIS_DESC + ")" + TIS_DESC;
    static final int HELPER_ACCESS = Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC;

    record Spec(String owner, String method, String desc, int expectedSites) {}

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        if ("synth".equals(mode)) {
            buildSynth(Path.of(args[1]));
            System.out.println("SYNTH_BUILT");
            return;
        }
        String owner = args[1];
        String method = args[2];
        String desc = args[3];
        int expected = Integer.parseInt(args[4]);
        Spec spec = new Spec(owner, method, desc, expected);

        if ("check".equals(mode) || "negcheck".equals(mode)) {
            byte[] data = Files.readAllBytes(Path.of(args[5]));
            ClassNode cn = readCn(data);
            String state = inspect(cn, spec);
            if ("negcheck".equals(mode)) {
                throw new IllegalStateException("NEG_UNEXPECTED_STATE " + state);
            }
            if ("PATCHED".equals(state)) {
                System.out.println("PATCHED " + owner + "." + method + " sites=" + expected);
                return;
            }
            if ("UNPATCHED".equals(state)) {
                System.out.println("UNPATCHED " + owner + "." + method + " sites=" + expected);
                System.exit(1);
            }
            throw new IllegalStateException("UNEXPECTED_STATE " + state);
        }
        if ("apply".equals(mode)) {
            Path inPath = Path.of(args[5]);
            Path outPath = Path.of(args[6]);
            byte[] data = Files.readAllBytes(inPath);
            ClassNode cn = readCn(data);
            String state = inspect(cn, spec);
            if ("PATCHED".equals(state)) {
                System.out.println("ALREADY_PATCHED " + owner + "." + method + " sites=" + expected);
                return;
            }
            if (!"UNPATCHED".equals(state)) {
                throw new IllegalStateException("PRECONDITION_FAIL " + state);
            }
            patch(cn, spec);
            byte[] out = writeAndVerify(cn);
            ClassNode recheck = readCn(out);
            String after = inspect(recheck, spec);
            if (!"PATCHED".equals(after)) {
                throw new IllegalStateException("POSTCONDITION_FAIL " + after);
            }
            Files.write(outPath, out);
            System.out.println("PATCHED " + owner + "." + method + " sites=" + expected);
            return;
        }
        throw new IllegalArgumentException("Unknown mode: " + mode);
    }

    static ClassNode readCn(byte[] data) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        if (cn.methods == null) return null;
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) return mn;
        }
        return null;
    }

    static List<AbstractInsnNode> realInsns(MethodNode mn) {
        List<AbstractInsnNode> out = new ArrayList<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() >= 0) out.add(n);
        }
        return out;
    }

    static boolean isVar(AbstractInsnNode n, int opcode, int idx) {
        return n instanceof VarInsnNode vi && vi.getOpcode() == opcode && vi.var == idx;
    }

    static boolean isField(AbstractInsnNode n, int opcode, String owner, String name, String desc) {
        return n instanceof FieldInsnNode fi
            && fi.getOpcode() == opcode
            && owner.equals(fi.owner)
            && name.equals(fi.name)
            && desc.equals(fi.desc);
    }

    static boolean isCall(AbstractInsnNode n, int opcode, String owner, String name, String desc, boolean itf) {
        return n instanceof MethodInsnNode mi
            && mi.getOpcode() == opcode
            && owner.equals(mi.owner)
            && name.equals(mi.name)
            && desc.equals(mi.desc)
            && mi.itf == itf;
    }

    static boolean isValidHelper(MethodNode mn) {
        if (mn == null || mn.access != HELPER_ACCESS) return false;
        if (!HELPER_NAME.equals(mn.name) || !HELPER_DESC.equals(mn.desc)) return false;
        List<AbstractInsnNode> r = realInsns(mn);
        return r.size() == 13
            && isVar(r.get(0), Opcodes.ALOAD, 0)
            && isCall(r.get(1), Opcodes.INVOKEVIRTUAL, TIS, "copy", COPY_DESC, false)
            && isVar(r.get(2), Opcodes.ASTORE, 1)
            && isVar(r.get(3), Opcodes.ALOAD, 1)
            && isVar(r.get(4), Opcodes.ALOAD, 0)
            && isField(r.get(5), Opcodes.GETFIELD, TIS, "locked", "Z")
            && isField(r.get(6), Opcodes.PUTFIELD, TIS, "locked", "Z")
            && isVar(r.get(7), Opcodes.ALOAD, 1)
            && isVar(r.get(8), Opcodes.ALOAD, 0)
            && isField(r.get(9), Opcodes.GETFIELD, TIS, "lockedExternally", "Z")
            && isField(r.get(10), Opcodes.PUTFIELD, TIS, "lockedExternally", "Z")
            && isVar(r.get(11), Opcodes.ALOAD, 1)
            && r.get(12).getOpcode() == Opcodes.ARETURN;
    }

    static String inspect(ClassNode cn, Spec spec) {
        if (!spec.owner().equals(cn.name)) {
            throw new IllegalStateException("WRONG_CLASS expected=" + spec.owner() + " actual=" + cn.name);
        }
        MethodNode mn = findMethod(cn, spec.method(), spec.desc());
        if (mn == null) {
            throw new IllegalStateException("MISSING_METHOD " + spec.owner() + "." + spec.method() + spec.desc());
        }
        int orig = 0;
        int fixed = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isCall(n, Opcodes.INVOKEVIRTUAL, TIS, "copy", COPY_DESC, false)) {
                orig++;
            } else if (isCall(n, Opcodes.INVOKESTATIC, cn.name, HELPER_NAME, HELPER_DESC, false)) {
                fixed++;
            }
        }
        MethodNode helper = findMethod(cn, HELPER_NAME, HELPER_DESC);
        if (orig == 0 && fixed == spec.expectedSites() && isValidHelper(helper)) {
            return "PATCHED";
        }
        if (orig == spec.expectedSites() && fixed == 0 && helper == null) {
            return "UNPATCHED";
        }
        return "MIXED(orig=" + orig + ",fixed=" + fixed + ",expected=" + spec.expectedSites()
            + ",helper=" + (helper != null) + ",helperValid=" + isValidHelper(helper) + ")";
    }

    static void patch(ClassNode cn, Spec spec) {
        MethodNode mn = findMethod(cn, spec.method(), spec.desc());
        List<AbstractInsnNode> toReplace = new ArrayList<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isCall(n, Opcodes.INVOKEVIRTUAL, TIS, "copy", COPY_DESC, false)) {
                toReplace.add(n);
            }
        }
        if (toReplace.size() != spec.expectedSites()) {
            throw new IllegalStateException("REPLACE_COUNT_MISMATCH " + toReplace.size() + " != " + spec.expectedSites());
        }
        for (AbstractInsnNode n : toReplace) {
            mn.instructions.set(n, new MethodInsnNode(
                Opcodes.INVOKESTATIC, cn.name, HELPER_NAME, HELPER_DESC, false
            ));
        }
        MethodNode helper = new MethodNode(HELPER_ACCESS, HELPER_NAME, HELPER_DESC, null, null);
        InsnList il = helper.instructions;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TIS, "copy", COPY_DESC, false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, TIS, "locked", "Z"));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, TIS, "locked", "Z"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, TIS, "lockedExternally", "Z"));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, TIS, "lockedExternally", "Z"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new InsnNode(Opcodes.ARETURN));
        helper.maxStack = 2;
        helper.maxLocals = 2;
        cn.methods.add(helper);
    }

    static byte[] writeAndVerify(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();

        // CheckClassAdapter structural check
        new ClassReader(out).accept(new CheckClassAdapter(new ClassWriter(0), true), ClassReader.EXPAND_FRAMES);

        // BasicVerifier bytecode/stack check on every method
        ClassNode verifyCn = readCn(out);
        for (MethodNode mn : verifyCn.methods) {
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            analyzer.analyze(verifyCn.name, mn);
        }
        return out;
    }

    static void buildSynth(Path outDir) throws Exception {
        Files.createDirectories(outDir);
        String owner = "com/simibubi/create/content/logistics/depot/DepotItemHandler$Journal";
        String snapDesc = "()Lcom/simibubi/create/content/logistics/depot/DepotItemHandler$Snapshot;";
        Files.write(outDir.resolve("synth_buggy.class"), emitSynth(owner, snapDesc, 2));
        Files.write(outDir.resolve("synth_partial.class"), emitSynth(owner, snapDesc, 1));
    }

    static byte[] emitSynth(String owner, String snapDesc, int copyCalls) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_FRAMES | ClassWriter.COMPUTE_MAXS);
        cw.visit(Opcodes.V21, Opcodes.ACC_PUBLIC, owner, null, "java/lang/Object", null);
        cw.visitField(Opcodes.ACC_PUBLIC, "heldItem", TIS_DESC, null, null).visitEnd();
        cw.visitField(Opcodes.ACC_PUBLIC, "incoming", "Ljava/util/List;", null, null).visitEnd();

        MethodVisitor init = cw.visitMethod(Opcodes.ACC_PUBLIC, "<init>", "()V", null, null);
        init.visitCode();
        init.visitVarInsn(Opcodes.ALOAD, 0);
        init.visitMethodInsn(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false);
        init.visitInsn(Opcodes.RETURN);
        init.visitMaxs(0, 0);
        init.visitEnd();

        String snapOwner = "com/simibubi/create/content/logistics/depot/DepotItemHandler$Snapshot";
        MethodVisitor mv = cw.visitMethod(Opcodes.ACC_PUBLIC, "createSnapshot", snapDesc, null, null);
        mv.visitCode();
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitFieldInsn(Opcodes.GETFIELD, owner, "heldItem", TIS_DESC);
        Label nonNull = new Label();
        Label afterHeld = new Label();
        mv.visitJumpInsn(Opcodes.IFNONNULL, nonNull);
        mv.visitInsn(Opcodes.ACONST_NULL);
        mv.visitJumpInsn(Opcodes.GOTO, afterHeld);
        mv.visitLabel(nonNull);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitFieldInsn(Opcodes.GETFIELD, owner, "heldItem", TIS_DESC);
        if (copyCalls >= 1) {
            mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, TIS, "copy", COPY_DESC, false);
        }
        mv.visitLabel(afterHeld);
        mv.visitVarInsn(Opcodes.ASTORE, 1);

        mv.visitTypeInsn(Opcodes.NEW, "java/util/ArrayList");
        mv.visitInsn(Opcodes.DUP);
        mv.visitMethodInsn(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false);
        mv.visitVarInsn(Opcodes.ASTORE, 2);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitFieldInsn(Opcodes.GETFIELD, owner, "incoming", "Ljava/util/List;");
        mv.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true);
        mv.visitVarInsn(Opcodes.ASTORE, 3);
        Label loopHead = new Label();
        Label loopEnd = new Label();
        mv.visitLabel(loopHead);
        mv.visitVarInsn(Opcodes.ALOAD, 3);
        mv.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true);
        mv.visitJumpInsn(Opcodes.IFEQ, loopEnd);
        mv.visitVarInsn(Opcodes.ALOAD, 3);
        mv.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true);
        mv.visitTypeInsn(Opcodes.CHECKCAST, TIS);
        mv.visitVarInsn(Opcodes.ASTORE, 4);
        mv.visitVarInsn(Opcodes.ALOAD, 2);
        mv.visitVarInsn(Opcodes.ALOAD, 4);
        if (copyCalls >= 2) {
            mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, TIS, "copy", COPY_DESC, false);
        }
        mv.visitMethodInsn(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true);
        mv.visitInsn(Opcodes.POP);
        mv.visitJumpInsn(Opcodes.GOTO, loopHead);
        mv.visitLabel(loopEnd);

        mv.visitTypeInsn(Opcodes.NEW, snapOwner);
        mv.visitInsn(Opcodes.DUP);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitVarInsn(Opcodes.ALOAD, 2);
        mv.visitMethodInsn(
            Opcodes.INVOKESPECIAL,
            snapOwner,
            "<init>",
            "(" + TIS_DESC + "Ljava/util/List;)V",
            false
        );
        mv.visitInsn(Opcodes.ARETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();
        cw.visitEnd();
        return cw.toByteArray();
    }
}
"""

SYNTH_RUNTIME_HARNESS = {
    "com/simibubi/create/content/kinetics/belt/transport/TransportedItemStack.java": """
package com.simibubi.create.content.kinetics.belt.transport;
public class TransportedItemStack {
    public String id;
    public boolean locked;
    public boolean lockedExternally;
    public TransportedItemStack(String id) { this.id = id; }
    // Mirrors Create 6.0.11 copy() -> getSimilar(), which omits locked & lockedExternally.
    public TransportedItemStack copy() { return new TransportedItemStack(this.id); }
}
""",
    "com/simibubi/create/content/logistics/depot/DepotItemHandler.java": """
package com.simibubi.create.content.logistics.depot;
import com.simibubi.create.content.kinetics.belt.transport.TransportedItemStack;
import java.util.List;
public class DepotItemHandler {
    public static class Snapshot {
        public final TransportedItemStack heldItem;
        public final List<TransportedItemStack> incoming;
        public Snapshot(TransportedItemStack heldItem, List<TransportedItemStack> incoming) {
            this.heldItem = heldItem;
            this.incoming = incoming;
        }
    }
}
""",
    "RunSynthTest.java": """
import com.simibubi.create.content.kinetics.belt.transport.TransportedItemStack;
import com.simibubi.create.content.logistics.depot.DepotItemHandler;
import java.lang.reflect.*;
import java.util.*;

public class RunSynthTest {
    public static void main(String[] args) throws Exception {
        Class<?> jc = Class.forName("com.simibubi.create.content.logistics.depot.DepotItemHandler$Journal");
        Object j = jc.getDeclaredConstructor().newInstance();

        TransportedItemStack held = new TransportedItemStack("iron_ingot");
        held.locked = true;
        held.lockedExternally = true;
        TransportedItemStack incLocked = new TransportedItemStack("gold_ingot");
        incLocked.locked = true;
        incLocked.lockedExternally = false;
        TransportedItemStack incFree = new TransportedItemStack("copper_ingot");
        incFree.locked = false;
        incFree.lockedExternally = true;

        jc.getField("heldItem").set(j, held);
        jc.getField("incoming").set(j, Arrays.asList(incLocked, incFree));

        Method m = jc.getMethod("createSnapshot");
        DepotItemHandler.Snapshot snap = (DepotItemHandler.Snapshot) m.invoke(j);
        if (snap.heldItem == held || !snap.heldItem.locked || !snap.heldItem.lockedExternally || !"iron_ingot".equals(snap.heldItem.id)) {
            throw new AssertionError("heldItem lock flags lost or not cloned");
        }
        if (snap.incoming.size() != 2) throw new AssertionError("incoming size mismatch");
        TransportedItemStack c0 = snap.incoming.get(0);
        TransportedItemStack c1 = snap.incoming.get(1);
        if (c0 == incLocked || !c0.locked || c0.lockedExternally) throw new AssertionError("incoming[0] mismatch");
        if (c1 == incFree || c1.locked || !c1.lockedExternally) throw new AssertionError("incoming[1] mismatch");

        // Null heldItem path must still return null.
        jc.getField("heldItem").set(j, null);
        DepotItemHandler.Snapshot snapNull = (DepotItemHandler.Snapshot) m.invoke(j);
        if (snapNull.heldItem != null) throw new AssertionError("null heldItem should stay null");

        System.out.println("SYNTH_RUNTIME_OK");
    }
}
""",
}


def resolve_jar(target: Path) -> Path:
    return target / TARGET_JAR_NAME if target.is_dir() else target


def compile_helper(wd: Path, asm_cp: str) -> None:
    javac = find_java_tool("javac")
    src = wd / "PatchCreatePressDepot.java"
    src.write_text(JAVA_HELPER.lstrip(), encoding="utf-8")
    r = subprocess.run([javac, "-cp", asm_cp, "-d", str(wd), str(src)], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"Helper javac failed:\n{r.stderr}\n{r.stdout}")


def run_helper(wd: Path, asm_cp: str, *args: str) -> tuple[int, str]:
    java = find_java_tool("java")
    cp = f"{wd}{';' if sys.platform == 'win32' else ':'}{asm_cp}"
    r = subprocess.run([java, "-cp", cp, "PatchCreatePressDepot", *args], capture_output=True, text=True)
    msg = (r.stdout + r.stderr).strip()
    return r.returncode, msg


def verify_jar_structure(jar_path: Path) -> tuple[str | None, list[str], int]:
    verify_zip_integrity(jar_path)
    bad_jij: list[str] = []
    sigs: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = zf.namelist()
        dupes = len(names) - len(set(names))
        for info in zf.infolist():
            if info.filename.endswith(".jar") and info.compress_type != zipfile.ZIP_STORED:
                bad_jij.append(info.filename)
            if is_signature_entry(info.filename):
                sigs.append(info.filename)
    if sigs:
        raise RuntimeError(f"Unexpected signature entries in {jar_path.name}: {sigs}")
    return None, bad_jij, dupes


def run_javap_check(jar_path: Path) -> None:
    javap = find_java_tool("javap")
    with tempfile.TemporaryDirectory(prefix="w2_cp_javap_") as td:
        td_path = Path(td)
        with zipfile.ZipFile(jar_path, "r") as zf:
            for owner, method, _desc, expected in TARGETS:
                entry = owner + ".class"
                cls_file = td_path / Path(entry).name
                cls_file.write_bytes(zf.read(entry))
                r = subprocess.run(
                    [javap, "-c", "-p", str(cls_file)],
                    capture_output=True,
                    text=True,
                    errors="replace",
                )
                if r.returncode != 0 or "Error:" in r.stderr:
                    raise RuntimeError(f"javap failed for {entry}: {r.stderr[:1000]}")
                out = r.stdout
                if "oalgo$snapshotCopy(" not in out:
                    raise RuntimeError(f"javap missing oalgo$snapshotCopy in {entry}")
                if out.count("oalgo$snapshotCopy:") < expected:
                    raise RuntimeError(f"javap expected >= {expected} calls to oalgo$snapshotCopy in {entry}")
                if method == "createSnapshot":
                    marker = "createSnapshot();"
                    idx = out.find(marker)
                    if idx < 0:
                        raise RuntimeError(f"javap missing createSnapshot() in {entry}")
                    block = out[idx:].split("\n\n", 1)[0]
                    if "TransportedItemStack.copy:" in block:
                        raise RuntimeError(f"javap still sees TransportedItemStack.copy in {entry}.createSnapshot")
                elif method == "extract":
                    marker = "public int extract(int, net.neoforged.neoforge.transfer.item.ItemResource, int,"
                    idx = out.find(marker)
                    if idx < 0:
                        raise RuntimeError(f"javap missing extract() in {entry}")
                    block = out[idx:].split("\n\n", 1)[0]
                    if "TransportedItemStack.copy:" in block:
                        raise RuntimeError(f"javap still sees TransportedItemStack.copy in {entry}.extract")


def check_jar(jar_path: Path, wd: Path, asm_cp: str) -> tuple[int, str]:
    patched = 0
    unpatched = 0
    lines: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for idx, (owner, method, desc, expected) in enumerate(TARGETS):
            entry = owner + ".class"
            if entry not in names:
                return 2, f"MISSING_CLASS {entry}"
            cls_file = wd / f"chk_{idx}.class"
            cls_file.write_bytes(zf.read(entry))
            rc, msg = run_helper(wd, asm_cp, "check", owner, method, desc, str(expected), str(cls_file))
            if rc == 0:
                patched += 1
            elif rc == 1:
                unpatched += 1
            else:
                return 2, f"ERROR {entry}: {msg}"
            lines.append(msg)
    summary = f"patched={patched}/{len(TARGETS)} unpatched={unpatched}/{len(TARGETS)}"
    if unpatched == 0 and patched == len(TARGETS):
        return 0, f"PATCHED {summary}"
    if patched == 0 and unpatched == len(TARGETS):
        return 1, f"UNPATCHED {summary}"
    return 2, f"MIXED_STATE {summary}: " + " | ".join(lines)


def apply_jar(jar_path: Path, wd: Path, asm_cp: str) -> tuple[int, str]:
    replacements: dict[str, bytes] = {}
    already = 0
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for entry in names:
            if is_signature_entry(entry):
                return 2, f"SIGNATURE_ENTRY_PRESENT {entry}"
        for idx, (owner, method, desc, expected) in enumerate(TARGETS):
            entry = owner + ".class"
            if entry not in names:
                return 2, f"MISSING_CLASS {entry}"
            in_cls = wd / f"in_{idx}.class"
            out_cls = wd / f"out_{idx}.class"
            if out_cls.exists():
                out_cls.unlink()
            in_cls.write_bytes(zf.read(entry))
            rc, msg = run_helper(wd, asm_cp, "apply", owner, method, desc, str(expected), str(in_cls), str(out_cls))
            if rc != 0:
                return 2, f"ERROR {entry}: {msg}"
            if out_cls.exists():
                replacements[entry] = out_cls.read_bytes()
            else:
                already += 1
    if not replacements:
        return 0, f"ALREADY_PATCHED classes={already}/{len(TARGETS)}"
    if already != 0:
        return 2, f"PARTIAL_PRECONDITION_FAIL already={already} changed={len(replacements)}"
    rewrite_jar_atomic(jar_path, replacements)
    return 0, f"PATCHED classes={len(replacements)}/{len(TARGETS)}"


def run_synthetic_tests(wd: Path, asm_cp: str) -> None:
    synth_dir = wd / "synth"
    rc, msg = run_helper(wd, asm_cp, "synth", str(synth_dir))
    if rc != 0:
        raise RuntimeError(f"synth build failed: {msg}")
    owner, method, desc, expected = TARGETS[0]
    buggy = synth_dir / "synth_buggy.class"
    partial = synth_dir / "synth_partial.class"
    patched = synth_dir / "synth_patched.class"

    rc_pre, msg_pre = run_helper(wd, asm_cp, "check", owner, method, desc, str(expected), str(buggy))
    if rc_pre != 1 or "UNPATCHED" not in msg_pre:
        raise RuntimeError(f"synth pre-check failed: rc={rc_pre} {msg_pre}")

    rc_part, _ = run_helper(wd, asm_cp, "apply", owner, method, desc, str(expected), str(partial), str(synth_dir / "partial_out.class"))
    if rc_part == 0:
        raise RuntimeError("synth partial negative check unexpectedly succeeded")

    rc_app, msg_app = run_helper(wd, asm_cp, "apply", owner, method, desc, str(expected), str(buggy), str(patched))
    if rc_app != 0 or not patched.exists():
        raise RuntimeError(f"synth apply failed: rc={rc_app} {msg_app}")

    rc_post, msg_post = run_helper(wd, asm_cp, "check", owner, method, desc, str(expected), str(patched))
    if rc_post != 0 or "PATCHED" not in msg_post:
        raise RuntimeError(f"synth post-check failed: rc={rc_post} {msg_post}")

    rc_idem, msg_idem = run_helper(wd, asm_cp, "apply", owner, method, desc, str(expected), str(patched), str(synth_dir / "idem_out.class"))
    if rc_idem != 0 or "ALREADY_PATCHED" not in msg_idem or (synth_dir / "idem_out.class").exists():
        raise RuntimeError(f"synth idempotency failed: rc={rc_idem} {msg_idem}")

    # Compile and execute patched synthetic class against stub TransportedItemStack (whose copy() drops lock flags).
    rt_src = wd / "rt_src"
    rt_cls = wd / "rt_cls"
    rt_src.mkdir(parents=True, exist_ok=True)
    rt_cls.mkdir(parents=True, exist_ok=True)
    java_files: list[str] = []
    for rel, code in SYNTH_RUNTIME_HARNESS.items():
        p = rt_src / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(code.lstrip(), encoding="utf-8")
        java_files.append(str(p))

    javac, java = find_java_tools()
    comp = subprocess.run([javac, "-d", str(rt_cls), *java_files], capture_output=True, text=True)
    if comp.returncode != 0:
        raise RuntimeError(f"synth runtime javac failed:\n{comp.stderr}\n{comp.stdout}")

    # Copy patched class AFTER compiling stubs so RunSynthTest executes the ASM-patched bytecode.
    journal_dst = rt_cls / (owner + ".class")
    journal_dst.parent.mkdir(parents=True, exist_ok=True)
    journal_dst.write_bytes(patched.read_bytes())

    run = subprocess.run([java, "-cp", str(rt_cls), "RunSynthTest"], capture_output=True, text=True)
    if run.returncode != 0 or "SYNTH_RUNTIME_OK" not in run.stdout:
        raise RuntimeError(f"synth runtime execution failed:\n{run.stderr}\n{run.stdout}")


def self_test(jar_path: Path) -> int:
    asm_cp = find_asm_classpath()
    with tempfile.TemporaryDirectory(prefix="w2_create_press_st_") as td:
        wd = Path(td)
        compile_helper(wd, asm_cp)
        run_synthetic_tests(wd, asm_cp)

        s1 = wd / "s1.jar"
        s2 = wd / "s2.jar"
        shutil.copy2(jar_path, s1)
        shutil.copy2(jar_path, s2)

        rc_pre, msg_pre = check_jar(s1, wd, asm_cp)
        if rc_pre != 1:
            raise RuntimeError(f"real jar expected UNPATCHED (rc=1), got rc={rc_pre} {msg_pre}")

        rc1, msg1 = apply_jar(s1, wd, asm_cp)
        if rc1 != 0:
            raise RuntimeError(f"real jar apply #1 failed: rc={rc1} {msg1}")
        h1 = sha256_file(s1)

        rc_post, msg_post = check_jar(s1, wd, asm_cp)
        if rc_post != 0:
            raise RuntimeError(f"real jar post-check failed: rc={rc_post} {msg_post}")

        rc_idem, msg_idem = apply_jar(s1, wd, asm_cp)
        h1b = sha256_file(s1)
        idem = rc_idem == 0 and "ALREADY_PATCHED" in msg_idem and h1 == h1b

        rc2, msg2 = apply_jar(s2, wd, asm_cp)
        if rc2 != 0:
            raise RuntimeError(f"real jar apply #2 failed: rc={rc2} {msg2}")
        det = h1 == sha256_file(s2)

        bad, bad_jij, dupes = verify_jar_structure(s1)
        run_javap_check(s1)

        neg_cls = wd / "neg.class"
        with zipfile.ZipFile(jar_path, "r") as zf:
            neg_cls.write_bytes(zf.read(NEG_CLASS))
        owner, method, desc, expected = TARGETS[0]
        neg_rc, _ = run_helper(wd, asm_cp, "negcheck", owner, method, desc, str(expected), str(neg_cls))
        neg_ok = neg_rc != 0

        print(
            f"SELF_TEST SYNTH=OK r1={msg1} post={msg_post} IDEM={idem} DET={det} "
            f"NEG={neg_ok} testzip={bad} bad_jij={len(bad_jij)} dupes={dupes} sha256={h1}"
        )
        ok = idem and det and neg_ok and bad is None and not bad_jij and dupes == 0
        return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--self-test", action="store_true")
    ap.add_argument("target", type=Path, help=f"Path to {TARGET_JAR_NAME} or mods directory")
    args = ap.parse_args()

    jar_path = resolve_jar(args.target)
    if not jar_path.is_file():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 2

    if args.self_test:
        return self_test(jar_path)

    asm_cp = find_asm_classpath()
    with tempfile.TemporaryDirectory(prefix="w2_create_press_") as td:
        wd = Path(td)
        compile_helper(wd, asm_cp)
        if args.check:
            rc, msg = check_jar(jar_path, wd, asm_cp)
            print(f"CHECK {jar_path.name}: {msg}")
            return rc
        rc, msg = apply_jar(jar_path, wd, asm_cp)
        if rc != 0:
            print(f"ERROR {jar_path.name}: {msg}", file=sys.stderr)
            return rc
        run_javap_check(jar_path)
        print(f"APPLY {jar_path.name}: {msg} sha256={sha256_file(jar_path)}")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
