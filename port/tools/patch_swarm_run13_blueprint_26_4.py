#!/usr/bin/env python3
"""Swarm Run 13 (MC 26.4) Blueprint LevelDataReceiver lazy-init patcher (N25).

Deterministic, idempotent --apply / --check script for MC 26.4 / NeoForge 26.4.0.32-beta.
Preserves ZipEntry STORED + CRC32 + size on nested .jar and originally-STORED entries,
and atomically replaces jars with cleanup of temporary files.

Root cause fixed (Run 12 DH-World Gen Thread ArrayIndexOutOfBoundsException):
  `com.teamabnormals.blueprint.common.world.storage.receiver.LevelDataReceiver` appends each
  instance to a static unsynchronized `ArrayList` (`RECEIVERS`) in its constructor and assigns
  `this.key = RECEIVERS.size()`. `ServerLevelMixin.init` (`@Inject("<init>", RETURN)`) creates
  a fixed-size `this.levelData = new Object[receivers.size()]` snapshot once at `ServerLevel`
  construction, and `ServerLevelMixin.getLevelData(int)` indexes `this.levelData[key]` with no
  bounds check, null check, or lazy resize.

  In `environmental-26.4-5.1.0.jar`, `EnvironmentalNoiseParameters` (which declares all 10
  `LevelNoiseReceiver`s; all 18 referenced `data/environmental/worldgen/noise/*.json` files are
  present and valid) is never touched during mod init — it only runs `<clinit>` lazily when the
  first feature/placement runs (e.g. `DwarfSpruceFeature.place:40` on a Distant Horizons worldgen
  worker thread), after `ServerLevel.<init>` already allocated `new Object[0]`. Calling
  `getLevelData(0)` then threw `ArrayIndexOutOfBoundsException: Index 0 out of bounds for length 0`.

  Two latent concurrency bugs in the same pair are also closed:
  - `LevelDataReceiver.RECEIVERS` was a non-thread-safe `ArrayList` populated without a lock,
    and `ServerLevelMixin.init` called `receivers.size()` both for allocation and as its loop
    bound.
  - `ServerLevelMixin.levelData` was non-volatile, and concurrent worldgen threads querying a
    newly-registered receiver could race on lazy growth.

Fix (in `blueprint-26.4-8.2.6.jar` ONLY; `environmental-26.4-5.1.0.jar` stays untouched because
fixing the root cause in Blueprint resolves all 11 Environmental features/placements and any
other `LevelDataReceiver` / `LevelConcurrentHashMapReceiver` caller):
  1. `com/teamabnormals/blueprint/common/world/storage/receiver/LevelDataReceiver`:
     - `<clinit>`: initialize `RECEIVERS` as `new CopyOnWriteArrayList<>()` (instead of `ArrayList`).
     - `<init>`: assign `this.key = oalgo$register(this)` where `oalgo$register` is
       `private static synchronized synthetic` (atomically reads `size()` and appends).
     - `getReceivers()`: return immutable snapshot `List.copyOf(RECEIVERS)` so callers (including
       `ServerLevelMixin.init`) cannot observe `size()` growing between allocation and iteration.
     - Add `public static synthetic Object[] oalgo$ensurePopulated(Object[] cur, ServerLevel level,
       int key)`: copy-on-write allocates `new Object[targetLen]` or `Arrays.copyOf(cur, targetLen)`
       where `targetLen = Math.max(curLen, snapshot.size())`, fills every `null` slot in
       `[0, snapshot.size())` via `snapshot.get(i).create(level)`, and returns the new array
       without mutating `cur` in place.
  2. `com/teamabnormals/blueprint/core/mixin/ServerLevelMixin`:
     - Add `ACC_VOLATILE` to `private volatile Object[] levelData`.
     - Replace `getLevelData(int key)` with a lock-free volatile read fast path returning
       `data[key]` when `data != null && key >= 0 && key < data.length && data[key] != null`,
       delegating otherwise to `this.oalgo$getLevelDataSlow(key)` (`INVOKESPECIAL`).
     - Add `@Unique private synchronized synthetic Object oalgo$getLevelDataSlow(int key)`:
       re-checks `this.levelData` under the per-`ServerLevel` monitor, calls
       `LevelDataReceiver.oalgo$ensurePopulated(data, (ServerLevel)(Object)this, key)`, publishes
       the new array via volatile store `this.levelData = grown` (JMM happens-before for all
       array elements), and returns `(key >= 0 && key < grown.length) ? grown[key] : null`.

Usage:
    python port/tools/patch_swarm_run13_blueprint_26_4.py --apply <mods_dir> [--asm-dir <path>]
    python port/tools/patch_swarm_run13_blueprint_26_4.py --check <mods_dir> [--asm-dir <path>]
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from jar_tools import find_asm_jars as _find_asm_jars

BLUEPRINT_JAR = "blueprint-26.4-8.2.6.jar"


def _default_client_root() -> Path:
    local_app_data = os.environ.get("LOCALAPPDATA")
    base = Path(local_app_data) if local_app_data else (Path.home() / "AppData" / "Local")
    return base / "OalgoCraft" / "_client"


def _find_java() -> str:
    candidates: list[Path] = [
        _default_client_root() / "runtime" / "java-25" / "bin" / "java.exe",
    ]
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        candidates.append(Path(java_home) / "bin" / ("java.exe" if os.name == "nt" else "java"))
    for pf_var in ("ProgramFiles", "ProgramW6432"):
        pf = os.environ.get(pf_var)
        if pf:
            adoptium = Path(pf) / "Eclipse Adoptium"
            if adoptium.is_dir():
                for jdk in sorted(adoptium.glob("jdk-21*"), reverse=True):
                    candidates.append(jdk / "bin" / "java.exe")
                for jdk in sorted(adoptium.glob("jdk-25*"), reverse=True):
                    candidates.append(jdk / "bin" / "java.exe")
    for cand in candidates:
        if cand.is_file():
            return str(cand)
    return shutil.which("java") or "java"


def _find_javac() -> str:
    candidates: list[Path] = []
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        candidates.append(Path(java_home) / "bin" / ("javac.exe" if os.name == "nt" else "javac"))
    for pf_var in ("ProgramFiles", "ProgramW6432"):
        pf = os.environ.get(pf_var)
        if pf:
            adoptium = Path(pf) / "Eclipse Adoptium"
            if adoptium.is_dir():
                for jdk in sorted(adoptium.glob("jdk-21*"), reverse=True):
                    candidates.append(jdk / "bin" / "javac.exe")
                for jdk in sorted(adoptium.glob("jdk-*"), reverse=True):
                    candidates.append(jdk / "bin" / "javac.exe")
    for cand in candidates:
        if cand.is_file():
            return str(cand)
    return shutil.which("javac") or "javac"


JAVA_PATCHER_SOURCE = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.util.CheckClassAdapter;

import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;

public final class SwarmRun13BlueprintPatcher {
    private static final String LDR = "com/teamabnormals/blueprint/common/world/storage/receiver/LevelDataReceiver";
    private static final String LDR_ENTRY = LDR + ".class";
    private static final String SLM = "com/teamabnormals/blueprint/core/mixin/ServerLevelMixin";
    private static final String SLM_ENTRY = SLM + ".class";
    private static final String SL = "net/minecraft/server/level/ServerLevel";
    private static final String COWAL = "java/util/concurrent/CopyOnWriteArrayList";
    private static final String UNIQUE_DESC = "Lorg/spongepowered/asm/mixin/Unique;";

    private static final String REG_NAME = "oalgo$register";
    private static final String REG_DESC = "(L" + LDR + ";)I";
    private static final String ENSURE_NAME = "oalgo$ensurePopulated";
    private static final String ENSURE_DESC = "([Ljava/lang/Object;L" + SL + ";I)[Ljava/lang/Object;";
    private static final String SLOW_NAME = "oalgo$getLevelDataSlow";
    private static final String SLOW_DESC = "(I)Ljava/lang/Object;";

    private static final long FIXED_ENTRY_TIME_MS = 1704067200000L; // 2024-01-01T00:00:00Z

    public static void main(String[] args) throws Exception {
        if (args.length != 2) {
            System.err.println("Usage: SwarmRun13BlueprintPatcher <apply|check> <blueprint_jar>");
            System.exit(2);
        }
        boolean apply = "apply".equals(args[0]);
        if (!apply && !"check".equals(args[0])) {
            System.err.println("Invalid mode: " + args[0]);
            System.exit(2);
        }
        Path jarPath = Paths.get(args[1]);
        String label = jarPath.getFileName().toString();

        Map<String, byte[]> updates = new LinkedHashMap<>();
        List<String> notes = new ArrayList<>();
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            patchEntry(zf, LDR_ENTRY, SwarmRun13BlueprintPatcher::patchLevelDataReceiver, updates, notes);
            patchEntry(zf, SLM_ENTRY, SwarmRun13BlueprintPatcher::patchServerLevelMixin, updates, notes);
        }

        if (updates.isEmpty()) {
            System.out.println("[OK] " + label + ": up to date");
            System.exit(0);
        }
        for (String n : notes) {
            System.out.println("[" + (apply ? "PATCH" : "PENDING") + "] " + label + " :: " + n);
        }
        if (apply) {
            rewriteJar(jarPath, updates);
            System.exit(0);
        }
        System.exit(1);
    }

    @FunctionalInterface
    private interface ClassPatcher {
        String patch(ClassNode cn);
    }

    private static void patchEntry(
            ZipFile zf,
            String entryName,
            ClassPatcher patcher,
            Map<String, byte[]> updates,
            List<String> notes
    ) throws Exception {
        ZipEntry ze = zf.getEntry(entryName);
        if (ze == null) {
            throw new IllegalStateException("Missing entry: " + entryName);
        }
        byte[] raw = readAll(zf, ze);
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        cr.accept(cn, 0);
        String detail = patcher.patch(cn);
        if (detail != null) {
            ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
            cn.accept(cw);
            byte[] out = cw.toByteArray();
            verifyClassBytes(out, cn.name);
            updates.put(entryName, out);
            notes.add(entryName + ": " + detail);
        }
    }

    // -------------------------------------------------------------------------
    // 1. LevelDataReceiver
    // -------------------------------------------------------------------------
    private static String patchLevelDataReceiver(ClassNode cn) {
        FieldNode receiversField = null;
        FieldNode keyField = null;
        for (FieldNode fn : cn.fields) {
            if ("RECEIVERS".equals(fn.name) && "Ljava/util/List;".equals(fn.desc)) {
                receiversField = fn;
            } else if ("key".equals(fn.name) && "I".equals(fn.desc)) {
                keyField = fn;
            }
        }
        if (receiversField == null || keyField == null) {
            throw new IllegalStateException("Missing expected fields RECEIVERS/key in " + LDR);
        }

        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        MethodNode ctor = findMethod(cn, "<init>", "()V");
        MethodNode getReceivers = findMethod(cn, "getReceivers", "()Ljava/util/List;");
        if (clinit == null || ctor == null || getReceivers == null) {
            throw new IllegalStateException("Missing expected methods in " + LDR);
        }

        boolean clinitCowal = containsTypeInsn(clinit, Opcodes.NEW, COWAL);
        boolean ctorCallsReg = containsInvoke(ctor, Opcodes.INVOKESTATIC, LDR, REG_NAME, REG_DESC);
        boolean getterCopies = containsInvoke(
                getReceivers, Opcodes.INVOKESTATIC, "java/util/List", "copyOf",
                "(Ljava/util/Collection;)Ljava/util/List;");
        boolean hasReg = findMethod(cn, REG_NAME, REG_DESC) != null;
        boolean hasEnsure = findMethod(cn, ENSURE_NAME, ENSURE_DESC) != null;

        if (clinitCowal && ctorCallsReg && getterCopies && hasReg && hasEnsure) {
            return null;
        }

        if (!clinitCowal) {
            int replacedNew = 0;
            int replacedInit = 0;
            for (AbstractInsnNode insn : clinit.instructions.toArray()) {
                if (insn.getOpcode() == Opcodes.NEW && insn instanceof TypeInsnNode tin
                        && "java/util/ArrayList".equals(tin.desc)) {
                    tin.desc = COWAL;
                    replacedNew++;
                } else if (insn.getOpcode() == Opcodes.INVOKESPECIAL && insn instanceof MethodInsnNode min
                        && "java/util/ArrayList".equals(min.owner) && "<init>".equals(min.name)
                        && "()V".equals(min.desc)) {
                    min.owner = COWAL;
                    replacedInit++;
                }
            }
            if (replacedNew != 1 || replacedInit != 1) {
                throw new IllegalStateException(
                        "Unexpected ArrayList init in " + LDR + ".<clinit>: new=" + replacedNew + ", init=" + replacedInit);
            }
        }

        if (!ctorCallsReg) {
            ctor.instructions.clear();
            if (ctor.localVariables != null) {
                ctor.localVariables.clear();
            }
            if (ctor.tryCatchBlocks != null) {
                ctor.tryCatchBlocks.clear();
            }
            ctor.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            ctor.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
            ctor.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            ctor.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            ctor.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, LDR, REG_NAME, REG_DESC, false));
            ctor.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, LDR, "key", "I"));
            ctor.instructions.add(new InsnNode(Opcodes.RETURN));
            ctor.maxStack = 2;
            ctor.maxLocals = 1;
        }

        if (!getterCopies) {
            getReceivers.instructions.clear();
            if (getReceivers.localVariables != null) {
                getReceivers.localVariables.clear();
            }
            if (getReceivers.tryCatchBlocks != null) {
                getReceivers.tryCatchBlocks.clear();
            }
            getReceivers.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, LDR, "RECEIVERS", "Ljava/util/List;"));
            getReceivers.instructions.add(new MethodInsnNode(
                    Opcodes.INVOKESTATIC, "java/util/List", "copyOf",
                    "(Ljava/util/Collection;)Ljava/util/List;", true));
            getReceivers.instructions.add(new InsnNode(Opcodes.ARETURN));
            getReceivers.maxStack = 1;
            getReceivers.maxLocals = 0;
        }

        if (!hasReg) {
            cn.methods.add(buildRegisterMethod());
        }
        if (!hasEnsure) {
            cn.methods.add(buildEnsurePopulatedMethod());
        }

        return "CopyOnWriteArrayList + synchronized oalgo$register + List.copyOf snapshot + oalgo$ensurePopulated";
    }

    private static MethodNode buildRegisterMethod() {
        MethodNode mn = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNCHRONIZED | Opcodes.ACC_SYNTHETIC,
                REG_NAME, REG_DESC, null, null);
        InsnList il = mn.instructions;
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, LDR, "RECEIVERS", "Ljava/util/List;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, 1));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, LDR, "RECEIVERS", "Ljava/util/List;"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "add", "(Ljava/lang/Object;)Z", true));
        il.add(new InsnNode(Opcodes.POP));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1));
        il.add(new InsnNode(Opcodes.IRETURN));
        mn.maxStack = 2;
        mn.maxLocals = 2;
        return mn;
    }

    private static MethodNode buildEnsurePopulatedMethod() {
        // public static synthetic Object[] oalgo$ensurePopulated(Object[] cur, ServerLevel level, int key)
        // slots: 0=cur, 1=level, 2=key, 3=snapshot, 4=recSize, 5=targetLen, 6=next, 7=i
        MethodNode mn = new MethodNode(
                Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                ENSURE_NAME, ENSURE_DESC, null, null);
        LabelNode lCurNonNull = new LabelNode();
        LabelNode lHaveNext = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lNextIter = new LabelNode();
        LabelNode lDone = new LabelNode();

        String objArr = "[Ljava/lang/Object;";
        Object[] snapLocals = new Object[]{objArr, SL, Opcodes.INTEGER, "java/util/List", Opcodes.INTEGER};
        Object[] nextLocals = new Object[]{objArr, SL, Opcodes.INTEGER, "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER, objArr};
        Object[] loopLocals = new Object[]{objArr, SL, Opcodes.INTEGER, "java/util/List", Opcodes.INTEGER, Opcodes.INTEGER, objArr, Opcodes.INTEGER};

        InsnList il = mn.instructions;
        // List snapshot = List.copyOf(RECEIVERS);
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, LDR, "RECEIVERS", "Ljava/util/List;"));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/List", "copyOf", "(Ljava/util/Collection;)Ljava/util/List;", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        // int recSize = snapshot.size();
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "size", "()I", true));
        il.add(new VarInsnNode(Opcodes.ISTORE, 4));

        // if (cur == null) { targetLen = recSize; next = new Object[targetLen]; }
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lCurNonNull));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new TypeInsnNode(Opcodes.ANEWARRAY, "java/lang/Object"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));
        il.add(new JumpInsnNode(Opcodes.GOTO, lHaveNext));

        // else { targetLen = Math.max(cur.length, recSize); next = Arrays.copyOf(cur, targetLen); }
        il.add(lCurNonNull);
        il.add(new FrameNode(Opcodes.F_FULL, snapLocals.length, snapLocals, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.ARRAYLENGTH));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Arrays", "copyOf", "([Ljava/lang/Object;I)[Ljava/lang/Object;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 6));

        il.add(lHaveNext);
        il.add(new FrameNode(Opcodes.F_FULL, nextLocals.length, nextLocals, 0, new Object[0]));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 7));

        il.add(lLoop);
        il.add(new FrameNode(Opcodes.F_FULL, loopLocals.length, loopLocals, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new VarInsnNode(Opcodes.ILOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new InsnNode(Opcodes.AALOAD));
        il.add(new JumpInsnNode(Opcodes.IFNONNULL, lNextIter));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ILOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "get", "(I)Ljava/lang/Object;", true));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, LDR));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, LDR, "create", "(L" + SL + ";)Ljava/lang/Object;", false));
        il.add(new InsnNode(Opcodes.AASTORE));

        il.add(lNextIter);
        il.add(new FrameNode(Opcodes.F_FULL, loopLocals.length, loopLocals, 0, new Object[0]));
        il.add(new IincInsnNode(7, 1));
        il.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        il.add(lDone);
        il.add(new FrameNode(Opcodes.F_FULL, loopLocals.length, loopLocals, 0, new Object[0]));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new InsnNode(Opcodes.ARETURN));

        mn.maxStack = 4;
        mn.maxLocals = 8;
        return mn;
    }

    // -------------------------------------------------------------------------
    // 2. ServerLevelMixin
    // -------------------------------------------------------------------------
    private static String patchServerLevelMixin(ClassNode cn) {
        FieldNode ldField = null;
        for (FieldNode fn : cn.fields) {
            if ("levelData".equals(fn.name) && "[Ljava/lang/Object;".equals(fn.desc)) {
                ldField = fn;
                break;
            }
        }
        if (ldField == null) {
            throw new IllegalStateException("Missing field levelData in " + SLM);
        }
        MethodNode getLd = findMethod(cn, "getLevelData", "(I)Ljava/lang/Object;");
        if (getLd == null) {
            throw new IllegalStateException("Missing getLevelData(I) in " + SLM);
        }

        boolean isVolatile = (ldField.access & Opcodes.ACC_VOLATILE) != 0;
        boolean fastCallsSlow = containsInvoke(getLd, Opcodes.INVOKESPECIAL, SLM, SLOW_NAME, SLOW_DESC);
        boolean hasSlow = findMethod(cn, SLOW_NAME, SLOW_DESC) != null;
        if (isVolatile && fastCallsSlow && hasSlow) {
            return null;
        }

        if (!isVolatile) {
            ldField.access |= Opcodes.ACC_VOLATILE;
        }

        if (!fastCallsSlow) {
            getLd.instructions.clear();
            if (getLd.localVariables != null) {
                getLd.localVariables.clear();
            }
            if (getLd.tryCatchBlocks != null) {
                getLd.tryCatchBlocks.clear();
            }
            LabelNode lSlow = new LabelNode();
            InsnList il = getLd.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, SLM, "levelData", "[Ljava/lang/Object;"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lSlow));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFLT, lSlow));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new InsnNode(Opcodes.ARRAYLENGTH));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lSlow));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new InsnNode(Opcodes.AALOAD));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lSlow));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(lSlow);
            il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{SLM, Opcodes.INTEGER}, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, SLM, SLOW_NAME, SLOW_DESC, false));
            il.add(new InsnNode(Opcodes.ARETURN));
            getLd.maxStack = 2;
            getLd.maxLocals = 4;
        }

        if (!hasSlow) {
            MethodNode slow = new MethodNode(
                    Opcodes.ACC_PRIVATE | Opcodes.ACC_SYNCHRONIZED | Opcodes.ACC_SYNTHETIC,
                    SLOW_NAME, SLOW_DESC, null, null);
            slow.visitAnnotation(UNIQUE_DESC, true).visitEnd();
            LabelNode lGrow = new LabelNode();
            LabelNode lNull = new LabelNode();
            InsnList il = slow.instructions;
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new FieldInsnNode(Opcodes.GETFIELD, SLM, "levelData", "[Ljava/lang/Object;"));
            il.add(new VarInsnNode(Opcodes.ASTORE, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lGrow));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFLT, lGrow));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new InsnNode(Opcodes.ARRAYLENGTH));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lGrow));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new InsnNode(Opcodes.AALOAD));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new JumpInsnNode(Opcodes.IFNULL, lGrow));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(lGrow);
            il.add(new FrameNode(Opcodes.F_FULL, 3, new Object[]{SLM, Opcodes.INTEGER, "[Ljava/lang/Object;"}, 0, new Object[0]));
            il.add(new VarInsnNode(Opcodes.ALOAD, 2));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new TypeInsnNode(Opcodes.CHECKCAST, SL));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, LDR, ENSURE_NAME, ENSURE_DESC, false));
            il.add(new VarInsnNode(Opcodes.ASTORE, 3));
            il.add(new VarInsnNode(Opcodes.ALOAD, 0));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new FieldInsnNode(Opcodes.PUTFIELD, SLM, "levelData", "[Ljava/lang/Object;"));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new JumpInsnNode(Opcodes.IFLT, lNull));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new InsnNode(Opcodes.ARRAYLENGTH));
            il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lNull));
            il.add(new VarInsnNode(Opcodes.ALOAD, 3));
            il.add(new VarInsnNode(Opcodes.ILOAD, 1));
            il.add(new InsnNode(Opcodes.AALOAD));
            il.add(new InsnNode(Opcodes.ARETURN));
            il.add(lNull);
            il.add(new FrameNode(Opcodes.F_FULL, 2, new Object[]{SLM, Opcodes.INTEGER}, 0, new Object[0]));
            il.add(new InsnNode(Opcodes.ACONST_NULL));
            il.add(new InsnNode(Opcodes.ARETURN));
            slow.maxStack = 3;
            slow.maxLocals = 4;
            cn.methods.add(slow);
        }

        return "volatile levelData + bounds-safe getLevelData + @Unique synchronized oalgo$getLevelDataSlow";
    }

    // -------------------------------------------------------------------------
    // Helpers
    // -------------------------------------------------------------------------
    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) {
                return mn;
            }
        }
        return null;
    }

    private static boolean containsInvoke(MethodNode mn, int opcode, String owner, String name, String desc) {
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn.getOpcode() == opcode && insn instanceof MethodInsnNode min
                    && owner.equals(min.owner) && name.equals(min.name) && desc.equals(min.desc)) {
                return true;
            }
        }
        return false;
    }

    private static boolean containsTypeInsn(MethodNode mn, int opcode, String desc) {
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn.getOpcode() == opcode && insn instanceof TypeInsnNode tin && desc.equals(tin.desc)) {
                return true;
            }
        }
        return false;
    }

    private static void verifyClassBytes(byte[] bytes, String name) {
        StringWriter sw = new StringWriter();
        PrintWriter pw = new PrintWriter(sw);
        try {
            ClassReader cr = new ClassReader(bytes);
            CheckClassAdapter cca = new CheckClassAdapter(new ClassWriter(0), true);
            cr.accept(cca, 0);
        } catch (Throwable t) {
            t.printStackTrace(pw);
            throw new IllegalStateException("CheckClassAdapter failed for " + name + ":\n" + sw, t);
        }
    }

    private static byte[] readAll(ZipFile zf, ZipEntry ze) throws IOException {
        try (InputStream is = zf.getInputStream(ze)) {
            return is.readAllBytes();
        }
    }

    private static void rewriteJar(Path jarPath, Map<String, byte[]> updates) throws IOException {
        Path tmpPath = jarPath.resolveSibling(jarPath.getFileName().toString() + ".swarmrun13bp.tmp");
        try {
            try (ZipFile inZip = new ZipFile(jarPath.toFile());
                 ZipOutputStream outZip = new ZipOutputStream(new BufferedOutputStream(Files.newOutputStream(tmpPath)))) {
                Enumeration<? extends ZipEntry> entries = inZip.entries();
                while (entries.hasMoreElements()) {
                    ZipEntry ze = entries.nextElement();
                    String name = ze.getName();
                    byte[] replacement = updates.get(name);
                    byte[] raw;
                    ZipEntry outEntry = new ZipEntry(name);
                    if (replacement != null) {
                        raw = replacement;
                        outEntry.setTime(FIXED_ENTRY_TIME_MS);
                    } else {
                        raw = readAll(inZip, ze);
                        if (ze.getLastModifiedTime() != null) {
                            outEntry.setLastModifiedTime(ze.getLastModifiedTime());
                        }
                        if (ze.getExtra() != null) {
                            outEntry.setExtra(ze.getExtra());
                        }
                        if (ze.getComment() != null) {
                            outEntry.setComment(ze.getComment());
                        }
                    }
                    boolean keepStored = ze.isDirectory()
                            || ze.getMethod() == ZipEntry.STORED
                            || name.toLowerCase(Locale.ROOT).endsWith(".jar");
                    if (keepStored) {
                        CRC32 crc = new CRC32();
                        crc.update(raw);
                        outEntry.setMethod(ZipEntry.STORED);
                        outEntry.setSize(raw.length);
                        outEntry.setCompressedSize(raw.length);
                        outEntry.setCrc(crc.getValue());
                    } else {
                        outEntry.setMethod(ZipEntry.DEFLATED);
                    }
                    outZip.putNextEntry(outEntry);
                    if (raw.length > 0) {
                        outZip.write(raw);
                    }
                    outZip.closeEntry();
                }
            }
            Files.move(tmpPath, jarPath, StandardCopyOption.REPLACE_EXISTING);
        } catch (Throwable t) {
            Files.deleteIfExists(tmpPath);
            throw t;
        }
    }
}
"""


def run_asm(mods_dir: Path, apply: bool, asm_dir: str | None) -> int:
    jar = mods_dir / BLUEPRINT_JAR
    if not jar.is_file():
        print(f"ERROR: missing jar: {jar}", file=sys.stderr)
        return 2
    asm_jars = _find_asm_jars(asm_dir)
    cp = os.pathsep.join(str(p) for p in asm_jars)
    javac = _find_javac()
    java = _find_java()
    with tempfile.TemporaryDirectory(prefix="swarm_run13_bp_asm_") as td:
        td_path = Path(td)
        src = td_path / "SwarmRun13BlueprintPatcher.java"
        src.write_text(JAVA_PATCHER_SOURCE, encoding="utf-8", newline="\n")
        c_res = subprocess.run(
            [javac, "--release", "21", "-cp", cp, "-d", str(td_path), str(src)],
            capture_output=True,
        )
        if c_res.returncode != 0:
            out = c_res.stdout.decode("utf-8", errors="replace")
            err = c_res.stderr.decode("utf-8", errors="replace")
            print(f"ERROR: javac failed:\n{out}{err}", file=sys.stderr)
            return 2
        mode = "apply" if apply else "check"
        r_res = subprocess.run(
            [java, "-cp", f"{td_path}{os.pathsep}{cp}", "SwarmRun13BlueprintPatcher", mode, str(jar)],
            capture_output=True,
        )
        out = r_res.stdout.decode("utf-8", errors="replace").strip()
        err = r_res.stderr.decode("utf-8", errors="replace").strip()
        if out:
            print(out)
        if err:
            print(err, file=sys.stderr)
        return r_res.returncode


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Apply or check Swarm Run 13 Blueprint LevelDataReceiver lazy-init fix (N25)."
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", metavar="MODS_DIR", help="Apply N25 fix in MODS_DIR.")
    mode.add_argument("--check", metavar="MODS_DIR", help="Check N25 fix in MODS_DIR.")
    parser.add_argument("--asm-dir", default=None, help="Optional path to OW2 ASM jars directory.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    apply = args.apply is not None
    mods_dir = Path(args.apply if apply else args.check)
    if not mods_dir.is_dir():
        print(f"ERROR: mods directory not found: {mods_dir}", file=sys.stderr)
        return 2

    rc = run_asm(mods_dir, apply=apply, asm_dir=args.asm_dir)
    if rc == 0:
        print(f"Run13-Blueprint {'apply' if apply else 'check'}: OK (2 classes, 1 jar)")
    elif rc == 1 and not apply:
        print("Run13-Blueprint check: pending change(s) found")
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
