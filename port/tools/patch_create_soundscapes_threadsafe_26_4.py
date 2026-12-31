#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Create-Suite-26.4.jar:
Make Create SoundScapes and SoundScape thread-safe under async SoundEngine mods (e.g. RSLS).

Root cause:
  1. com/simibubi/create/foundation/sound/SoundScapes stores active ambient sound locations in
     non-thread-safe IdentityHashMap (counter, lambda$addSound$0), HashSet (lambda$addSound$1),
     and HashMap (activeSounds). Render-thread SoundScapes.tick()/addSound() mutates and clears
     these collections while RSLS runs SoundEngine.play(ContinuousSound) on SoundEngineExecutor ->
     ContinuousSound.getX() -> SoundScape.getMeanPos() -> determineMeanPos() -> iterates
     SoundScapes.getAllLocations(...) concurrently -> ConcurrentModificationException.
  2. com/simibubi/create/foundation/sound/SoundScape.meanPos is non-volatile; getMeanPos() reads
     this.meanPos twice (can return null if tick() clears meanPos concurrently); determineMeanPos()
     mutates this.meanPos in-place inside the loop (exposing Vec3.ZERO and unscaled partial sums).

Bytecode fixes (ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS + explicit FrameNodes only):
  - SoundScapes.<clinit>: IdentityHashMap / HashMap -> ConcurrentHashMap.
  - SoundScapes.lambda$addSound$0: IdentityHashMap -> ConcurrentHashMap.
  - SoundScapes.lambda$addSound$1: HashSet -> ConcurrentHashMap.newKeySet().
  - SoundScapes.getAllLocations: null-key guard returning Collections.emptySet().
  - SoundScapes.addSound: null guard on AmbienceGroup and BlockPos.
  - SoundScape.meanPos: add ACC_VOLATILE.
  - SoundScape.getMeanPos: single volatile read into local variable; never returns null.
  - SoundScape.determineMeanPos: accumulate into local Vec3 without mutating this.meanPos mid-loop.

Deterministic ZIP timestamps (1980-01-01 00:00:00), sorted entries, META-INF/jarjar/*.jar ZIP_STORED.
"""

from __future__ import annotations

import argparse
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import zipfile

from jar_tools import find_asm_classpath, find_java_tool, sha256_file

FIXED_ZIP_TIME = (1980, 1, 1, 0, 0, 0)

SOUNDSCAPES_CLASS = "com/simibubi/create/foundation/sound/SoundScapes.class"
SOUNDSCAPE_CLASS = "com/simibubi/create/foundation/sound/SoundScape.class"

JAVA_PATCHER_SRC = r"""
import java.io.PrintWriter;
import java.io.StringWriter;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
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
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TypeInsnNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class CreateSoundScapesThreadSafePatcher implements Opcodes {
    static final int RC_OK = 0;
    static final int RC_NEEDS_PATCH = 1;
    static final int RC_PRECOND_FAIL = 2;

    static final String SOUNDSCAPES = "com/simibubi/create/foundation/sound/SoundScapes";
    static final String SOUNDSCAPE = "com/simibubi/create/foundation/sound/SoundScape";
    static final String AMBIENCE_GROUP = "com/simibubi/create/foundation/sound/SoundScapes$AmbienceGroup";
    static final String PITCH_GROUP = "com/simibubi/create/foundation/sound/SoundScapes$PitchGroup";
    static final String BLOCK_POS = "net/minecraft/core/BlockPos";
    static final String VEC3I = "net/minecraft/core/Vec3i";
    static final String VEC3 = "net/minecraft/world/phys/Vec3";
    static final String VEC_HELPER = "net/createmod/catnip/api/math/VecHelper";
    static final String CHM = "java/util/concurrent/ConcurrentHashMap";
    static final String CHM_KEYSET = "java/util/concurrent/ConcurrentHashMap$KeySetView";
    static final String ID_MAP = "java/util/IdentityHashMap";
    static final String HASH_MAP = "java/util/HashMap";
    static final String HASH_SET = "java/util/HashSet";
    static final String COLLECTIONS = "java/util/Collections";

    static final String GET_ALL_LOC_DESC = "(L" + AMBIENCE_GROUP + ";L" + PITCH_GROUP + ";)Ljava/util/Set;";
    static final String ADD_SOUND_DESC = "(L" + AMBIENCE_GROUP + ";L" + BLOCK_POS + ";F)V";
    static final String LAMBDA_MAP_DESC = "(L" + AMBIENCE_GROUP + ";)Ljava/util/Map;";
    static final String LAMBDA_SET_DESC = "(L" + PITCH_GROUP + ";)Ljava/util/Set;";
    static final String VEC3_RET_DESC = "()L" + VEC3 + ";";

    public static void main(String[] args) throws Exception {
        if (args.length < 3) {
            System.err.println("Usage: CreateSoundScapesThreadSafePatcher <check|apply> <SoundScapes.class> <SoundScape.class>");
            System.exit(RC_PRECOND_FAIL);
        }
        String mode = args[0];
        Path ssPath = Path.of(args[1]);
        Path scPath = Path.of(args[2]);

        byte[] ssRaw = Files.readAllBytes(ssPath);
        byte[] scRaw = Files.readAllBytes(scPath);

        ClassNode ssNode = readClass(ssRaw);
        ClassNode scNode = readClass(scRaw);

        if (!validatePreconditions(ssNode, scNode)) {
            System.exit(RC_PRECOND_FAIL);
        }

        boolean ssPatched = isSoundScapesPatched(ssNode);
        boolean scPatched = isSoundScapePatched(scNode);

        if ("check".equals(mode)) {
            System.exit((ssPatched && scPatched) ? RC_OK : RC_NEEDS_PATCH);
        }

        if ("apply".equals(mode)) {
            if (ssPatched && scPatched) {
                System.exit(RC_OK);
            }
            if (!ssPatched) {
                patchSoundScapes(ssNode);
                byte[] ssOut = writeAndVerify(ssRaw, ssNode);
                Files.write(ssPath, ssOut);
            }
            if (!scPatched) {
                patchSoundScape(scNode);
                byte[] scOut = writeAndVerify(scRaw, scNode);
                Files.write(scPath, scOut);
            }
            System.exit(RC_OK);
        }

        System.err.println("Unknown mode: " + mode);
        System.exit(RC_PRECOND_FAIL);
    }

    static ClassNode readClass(byte[] raw) {
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        return cn;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) {
                return mn;
            }
        }
        return null;
    }

    static FieldNode findField(ClassNode cn, String name, String desc) {
        for (FieldNode fn : cn.fields) {
            if (fn.name.equals(name) && fn.desc.equals(desc)) {
                return fn;
            }
        }
        return null;
    }

    static boolean validatePreconditions(ClassNode ss, ClassNode sc) {
        if (!SOUNDSCAPES.equals(ss.name) || !SOUNDSCAPE.equals(sc.name)) {
            System.err.println("Unexpected class names: " + ss.name + ", " + sc.name);
            return false;
        }
        if (findMethod(ss, "<clinit>", "()V") == null
                || findMethod(ss, "lambda$addSound$0", LAMBDA_MAP_DESC) == null
                || findMethod(ss, "lambda$addSound$1", LAMBDA_SET_DESC) == null
                || findMethod(ss, "getAllLocations", GET_ALL_LOC_DESC) == null
                || findMethod(ss, "addSound", ADD_SOUND_DESC) == null) {
            System.err.println("Missing expected SoundScapes methods");
            return false;
        }
        if (findField(sc, "meanPos", "L" + VEC3 + ";") == null
                || findField(sc, "group", "L" + AMBIENCE_GROUP + ";") == null
                || findField(sc, "pitchGroup", "L" + PITCH_GROUP + ";") == null
                || findMethod(sc, "getMeanPos", VEC3_RET_DESC) == null
                || findMethod(sc, "determineMeanPos", VEC3_RET_DESC) == null) {
            System.err.println("Missing expected SoundScape fields/methods");
            return false;
        }
        return true;
    }

    static boolean hasTypeNew(MethodNode mn, String internalName) {
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn.getOpcode() == NEW && insn instanceof TypeInsnNode tin && internalName.equals(tin.desc)) {
                return true;
            }
        }
        return false;
    }

    static boolean hasStaticCall(MethodNode mn, String owner, String name, String desc) {
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn.getOpcode() == INVOKESTATIC && insn instanceof MethodInsnNode min
                    && owner.equals(min.owner) && name.equals(min.name) && desc.equals(min.desc)) {
                return true;
            }
        }
        return false;
    }

    static boolean startsWithNullGuard2Args(MethodNode mn) {
        List<AbstractInsnNode> real = new ArrayList<>();
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null && real.size() < 4; insn = insn.getNext()) {
            int t = insn.getType();
            if (t == AbstractInsnNode.LINE || t == AbstractInsnNode.LABEL || t == AbstractInsnNode.FRAME) {
                continue;
            }
            real.add(insn);
        }
        if (real.size() < 4) {
            return false;
        }
        return real.get(0) instanceof VarInsnNode v0 && v0.getOpcode() == ALOAD && v0.var == 0
                && real.get(1) instanceof JumpInsnNode j0 && j0.getOpcode() == IFNULL
                && real.get(2) instanceof VarInsnNode v1 && v1.getOpcode() == ALOAD && v1.var == 1
                && real.get(3) instanceof JumpInsnNode j1 && j1.getOpcode() == IFNULL;
    }

    static boolean isSoundScapesPatched(ClassNode ss) {
        MethodNode clinit = findMethod(ss, "<clinit>", "()V");
        MethodNode l0 = findMethod(ss, "lambda$addSound$0", LAMBDA_MAP_DESC);
        MethodNode l1 = findMethod(ss, "lambda$addSound$1", LAMBDA_SET_DESC);
        MethodNode getAll = findMethod(ss, "getAllLocations", GET_ALL_LOC_DESC);
        MethodNode addSound = findMethod(ss, "addSound", ADD_SOUND_DESC);

        boolean clinitOk = !hasTypeNew(clinit, ID_MAP) && !hasTypeNew(clinit, HASH_MAP) && hasTypeNew(clinit, CHM);
        boolean l0Ok = !hasTypeNew(l0, ID_MAP) && hasTypeNew(l0, CHM);
        boolean l1Ok = !hasTypeNew(l1, HASH_SET) && hasStaticCall(l1, CHM, "newKeySet", "()L" + CHM_KEYSET + ";");
        boolean getAllOk = startsWithNullGuard2Args(getAll);
        boolean addSoundOk = startsWithNullGuard2Args(addSound);
        return clinitOk && l0Ok && l1Ok && getAllOk && addSoundOk;
    }

    static boolean isSoundScapePatched(ClassNode sc) {
        FieldNode meanPos = findField(sc, "meanPos", "L" + VEC3 + ";");
        if ((meanPos.access & ACC_VOLATILE) == 0) {
            return false;
        }
        MethodNode getMean = findMethod(sc, "getMeanPos", VEC3_RET_DESC);
        int getFieldCount = 0;
        for (AbstractInsnNode insn = getMean.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn.getOpcode() == GETFIELD && insn instanceof FieldInsnNode fin && "meanPos".equals(fin.name)) {
                getFieldCount++;
            }
        }
        if (getFieldCount != 1) {
            return false;
        }
        MethodNode det = findMethod(sc, "determineMeanPos", VEC3_RET_DESC);
        for (AbstractInsnNode insn = det.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if ((insn.getOpcode() == PUTFIELD || insn.getOpcode() == GETFIELD)
                    && insn instanceof FieldInsnNode fin && "meanPos".equals(fin.name)) {
                return false;
            }
        }
        return true;
    }

    static void replaceMapType(MethodNode mn, String fromOwner, String toOwner) {
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn.getOpcode() == NEW && insn instanceof TypeInsnNode tin && fromOwner.equals(tin.desc)) {
                tin.desc = toOwner;
            } else if (insn.getOpcode() == INVOKESPECIAL && insn instanceof MethodInsnNode min
                    && fromOwner.equals(min.owner) && "<init>".equals(min.name) && "()V".equals(min.desc)) {
                min.owner = toOwner;
            }
        }
    }

    static void patchSoundScapes(ClassNode ss) {
        MethodNode clinit = findMethod(ss, "<clinit>", "()V");
        replaceMapType(clinit, ID_MAP, CHM);
        replaceMapType(clinit, HASH_MAP, CHM);

        MethodNode l0 = findMethod(ss, "lambda$addSound$0", LAMBDA_MAP_DESC);
        replaceMapType(l0, ID_MAP, CHM);

        MethodNode l1 = findMethod(ss, "lambda$addSound$1", LAMBDA_SET_DESC);
        if (!hasStaticCall(l1, CHM, "newKeySet", "()L" + CHM_KEYSET + ";")) {
            l1.instructions.clear();
            if (l1.tryCatchBlocks != null) l1.tryCatchBlocks.clear();
            if (l1.localVariables != null) l1.localVariables.clear();
            l1.instructions.add(new MethodInsnNode(INVOKESTATIC, CHM, "newKeySet", "()L" + CHM_KEYSET + ";", false));
            l1.instructions.add(new InsnNode(ARETURN));
        }

        MethodNode getAll = findMethod(ss, "getAllLocations", GET_ALL_LOC_DESC);
        if (!startsWithNullGuard2Args(getAll)) {
            InsnList guard = new InsnList();
            LabelNode lEmpty = new LabelNode();
            LabelNode lBody = new LabelNode();
            guard.add(new VarInsnNode(ALOAD, 0));
            guard.add(new JumpInsnNode(IFNULL, lEmpty));
            guard.add(new VarInsnNode(ALOAD, 1));
            guard.add(new JumpInsnNode(IFNULL, lEmpty));
            guard.add(new JumpInsnNode(GOTO, lBody));
            guard.add(lEmpty);
            guard.add(new FrameNode(F_SAME, 0, null, 0, null));
            guard.add(new MethodInsnNode(INVOKESTATIC, COLLECTIONS, "emptySet", "()Ljava/util/Set;", false));
            guard.add(new InsnNode(ARETURN));
            guard.add(lBody);
            guard.add(new FrameNode(F_SAME, 0, null, 0, null));
            getAll.instructions.insert(guard);
        }

        MethodNode addSound = findMethod(ss, "addSound", ADD_SOUND_DESC);
        if (!startsWithNullGuard2Args(addSound)) {
            InsnList guard = new InsnList();
            LabelNode lRet = new LabelNode();
            LabelNode lBody = new LabelNode();
            guard.add(new VarInsnNode(ALOAD, 0));
            guard.add(new JumpInsnNode(IFNULL, lRet));
            guard.add(new VarInsnNode(ALOAD, 1));
            guard.add(new JumpInsnNode(IFNULL, lRet));
            guard.add(new JumpInsnNode(GOTO, lBody));
            guard.add(lRet);
            guard.add(new FrameNode(F_SAME, 0, null, 0, null));
            guard.add(new InsnNode(RETURN));
            guard.add(lBody);
            guard.add(new FrameNode(F_SAME, 0, null, 0, null));
            addSound.instructions.insert(guard);
        }
    }

    static void patchSoundScape(ClassNode sc) {
        FieldNode meanPos = findField(sc, "meanPos", "L" + VEC3 + ";");
        meanPos.access |= ACC_VOLATILE;

        MethodNode getMean = findMethod(sc, "getMeanPos", VEC3_RET_DESC);
        getMean.instructions.clear();
        if (getMean.tryCatchBlocks != null) getMean.tryCatchBlocks.clear();
        if (getMean.localVariables != null) getMean.localVariables.clear();
        LabelNode lDone = new LabelNode();
        InsnList gm = getMean.instructions;
        gm.add(new VarInsnNode(ALOAD, 0));
        gm.add(new FieldInsnNode(GETFIELD, SOUNDSCAPE, "meanPos", "L" + VEC3 + ";"));
        gm.add(new VarInsnNode(ASTORE, 1));
        gm.add(new VarInsnNode(ALOAD, 1));
        gm.add(new JumpInsnNode(IFNONNULL, lDone));
        gm.add(new VarInsnNode(ALOAD, 0));
        gm.add(new MethodInsnNode(INVOKEVIRTUAL, SOUNDSCAPE, "determineMeanPos", VEC3_RET_DESC, false));
        gm.add(new VarInsnNode(ASTORE, 1));
        gm.add(new VarInsnNode(ALOAD, 0));
        gm.add(new VarInsnNode(ALOAD, 1));
        gm.add(new FieldInsnNode(PUTFIELD, SOUNDSCAPE, "meanPos", "L" + VEC3 + ";"));
        gm.add(lDone);
        gm.add(new FrameNode(F_APPEND, 1, new Object[]{VEC3}, 0, null));
        gm.add(new VarInsnNode(ALOAD, 1));
        gm.add(new InsnNode(ARETURN));

        MethodNode det = findMethod(sc, "determineMeanPos", VEC3_RET_DESC);
        det.instructions.clear();
        if (det.tryCatchBlocks != null) det.tryCatchBlocks.clear();
        if (det.localVariables != null) det.localVariables.clear();
        LabelNode lLoop = new LabelNode();
        LabelNode lEnd = new LabelNode();
        LabelNode lScale = new LabelNode();
        Object[] loopLocals = new Object[]{SOUNDSCAPE, VEC3, Opcodes.INTEGER, "java/util/Iterator"};
        InsnList dm = det.instructions;
        dm.add(new FieldInsnNode(GETSTATIC, VEC3, "ZERO", "L" + VEC3 + ";"));
        dm.add(new VarInsnNode(ASTORE, 1));
        dm.add(new InsnNode(ICONST_0));
        dm.add(new VarInsnNode(ISTORE, 2));
        dm.add(new VarInsnNode(ALOAD, 0));
        dm.add(new FieldInsnNode(GETFIELD, SOUNDSCAPE, "group", "L" + AMBIENCE_GROUP + ";"));
        dm.add(new VarInsnNode(ALOAD, 0));
        dm.add(new FieldInsnNode(GETFIELD, SOUNDSCAPE, "pitchGroup", "L" + PITCH_GROUP + ";"));
        dm.add(new MethodInsnNode(INVOKESTATIC, SOUNDSCAPES, "getAllLocations", GET_ALL_LOC_DESC, false));
        dm.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Set", "iterator", "()Ljava/util/Iterator;", true));
        dm.add(new VarInsnNode(ASTORE, 3));
        dm.add(lLoop);
        dm.add(new FrameNode(F_FULL, loopLocals.length, loopLocals, 0, new Object[0]));
        dm.add(new VarInsnNode(ALOAD, 3));
        dm.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        dm.add(new JumpInsnNode(IFEQ, lEnd));
        dm.add(new VarInsnNode(ALOAD, 3));
        dm.add(new MethodInsnNode(INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        dm.add(new TypeInsnNode(CHECKCAST, BLOCK_POS));
        dm.add(new VarInsnNode(ASTORE, 4));
        dm.add(new VarInsnNode(ALOAD, 4));
        dm.add(new JumpInsnNode(IFNULL, lLoop));
        dm.add(new VarInsnNode(ALOAD, 1));
        dm.add(new VarInsnNode(ALOAD, 4));
        dm.add(new MethodInsnNode(INVOKESTATIC, VEC_HELPER, "getCenterOf", "(L" + VEC3I + ";)L" + VEC3 + ";", false));
        dm.add(new MethodInsnNode(INVOKEVIRTUAL, VEC3, "add", "(L" + VEC3 + ";)L" + VEC3 + ";", false));
        dm.add(new VarInsnNode(ASTORE, 1));
        dm.add(new IincInsnNode(2, 1));
        dm.add(new JumpInsnNode(GOTO, lLoop));
        dm.add(lEnd);
        dm.add(new FrameNode(F_FULL, loopLocals.length, loopLocals, 0, new Object[0]));
        dm.add(new VarInsnNode(ILOAD, 2));
        dm.add(new JumpInsnNode(IFNE, lScale));
        dm.add(new VarInsnNode(ALOAD, 1));
        dm.add(new InsnNode(ARETURN));
        dm.add(lScale);
        dm.add(new FrameNode(F_FULL, loopLocals.length, loopLocals, 0, new Object[0]));
        dm.add(new VarInsnNode(ALOAD, 1));
        dm.add(new InsnNode(FCONST_1));
        dm.add(new VarInsnNode(ILOAD, 2));
        dm.add(new InsnNode(I2F));
        dm.add(new InsnNode(FDIV));
        dm.add(new InsnNode(F2D));
        dm.add(new MethodInsnNode(INVOKEVIRTUAL, VEC3, "scale", "(D)L" + VEC3 + ";", false));
        dm.add(new InsnNode(ARETURN));
    }

    static byte[] writeAndVerify(byte[] originalRaw, ClassNode cn) throws Exception {
        ClassReader origCr = new ClassReader(originalRaw);
        ClassWriter cw = new ClassWriter(origCr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();

        // Check major version <= 69 (Java 25)
        int major = ((out[6] & 0xFF) << 8) | (out[7] & 0xFF);
        if (major > 69) {
            throw new IllegalStateException("Class major version " + major + " > 69 for " + cn.name);
        }

        // Structural verification with CheckClassAdapter (without SimpleVerifier classloading of MC/Create types)
        new ClassReader(out).accept(new CheckClassAdapter(new ClassWriter(0), true), 0);

        // BasicVerifier bytecode analysis on every method
        ClassNode verified = readClass(out);
        for (MethodNode mn : verified.methods) {
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            analyzer.analyze(verified.name, mn);
        }
        return out;
    }
}
"""


def _compile_patcher(work_dir: pathlib.Path, asm_cp: str) -> str:
    src = work_dir / "CreateSoundScapesThreadSafePatcher.java"
    src.write_text(JAVA_PATCHER_SRC, encoding="utf-8")
    javac = find_java_tool("javac")
    subprocess.run(
        [javac, "--release", "25", "-cp", asm_cp, str(src)],
        check=True,
    )
    return f"{work_dir}{os.pathsep}{asm_cp}"


def _run_mode(jar_path: pathlib.Path, mode: str, asm_cp: str) -> int:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        if SOUNDSCAPES_CLASS not in names or SOUNDSCAPE_CLASS not in names:
            print(
                f"ERROR: Missing target classes in {jar_path} ({SOUNDSCAPES_CLASS}, {SOUNDSCAPE_CLASS})",
                file=sys.stderr,
            )
            return 2
        ss_bytes = zf.read(SOUNDSCAPES_CLASS)
        sc_bytes = zf.read(SOUNDSCAPE_CLASS)

    with tempfile.TemporaryDirectory(prefix="create_soundscapes_patch_") as tmp:
        tdir = pathlib.Path(tmp)
        cp = _compile_patcher(tdir, asm_cp)
        ss_file = tdir / "SoundScapes.class"
        sc_file = tdir / "SoundScape.class"
        ss_file.write_bytes(ss_bytes)
        sc_file.write_bytes(sc_bytes)

        java_bin = find_java_tool("java")
        proc = subprocess.run(
            [java_bin, "-cp", cp, "CreateSoundScapesThreadSafePatcher", mode, str(ss_file), str(sc_file)],
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0:
            if proc.stderr:
                print(proc.stderr.strip(), file=sys.stderr)
            return proc.returncode

        if mode == "apply":
            new_ss = ss_file.read_bytes()
            new_sc = sc_file.read_bytes()
            if new_ss == ss_bytes and new_sc == sc_bytes:
                return 0
            _rewrite_jar_deterministic(jar_path, {SOUNDSCAPES_CLASS: new_ss, SOUNDSCAPE_CLASS: new_sc})
        return 0


def _is_sig_file(name: str) -> bool:
    upper = name.upper()
    if not upper.startswith("META-INF/"):
        return False
    return upper.endswith((".SF", ".RSA", ".DSA", ".EC"))


def _rewrite_jar_deterministic(jar_path: pathlib.Path, replacements: dict[str, bytes]) -> None:
    tmp_jar = jar_path.with_suffix(".jar.tmp")
    with zipfile.ZipFile(jar_path, "r") as zin:
        entries = sorted(zin.infolist(), key=lambda zi: zi.filename)
        with zipfile.ZipFile(tmp_jar, "w", compression=zipfile.ZIP_DEFLATED) as zout:
            for zi in entries:
                name = zi.filename
                if _is_sig_file(name):
                    continue
                if zi.is_dir():
                    out_zi = zipfile.ZipInfo(name, date_time=FIXED_ZIP_TIME)
                    out_zi.compress_type = zipfile.ZIP_STORED
                    out_zi.external_attr = zi.external_attr
                    zout.writestr(out_zi, b"")
                    continue
                data = replacements.get(name, zin.read(name))
                out_zi = zipfile.ZipInfo(name, date_time=FIXED_ZIP_TIME)
                is_jarjar = name.startswith("META-INF/jarjar/") and name.endswith(".jar")
                out_zi.compress_type = zipfile.ZIP_STORED if is_jarjar else zipfile.ZIP_DEFLATED
                out_zi.external_attr = zi.external_attr
                zout.writestr(out_zi, data)
    shutil.move(str(tmp_jar), str(jar_path))


def _self_test(asm_cp: str) -> int:
    synth_src = r"""
import java.nio.file.Files;
import java.nio.file.Path;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Label;
import org.objectweb.asm.MethodVisitor;
import org.objectweb.asm.Opcodes;

public final class SynthSoundScapes implements Opcodes {
    static final String SS = "com/simibubi/create/foundation/sound/SoundScapes";
    static final String SC = "com/simibubi/create/foundation/sound/SoundScape";
    static final String AG = SS + "$AmbienceGroup";
    static final String PG = SS + "$PitchGroup";
    static final String BP = "net/minecraft/core/BlockPos";
    static final String VEC3I = "net/minecraft/core/Vec3i";
    static final String VEC3 = "net/minecraft/world/phys/Vec3";
    static final String VH = "net/createmod/catnip/api/math/VecHelper";

    public static void main(String[] args) throws Exception {
        Path out = Path.of(args[0]);

        // Synthetic SoundScapes
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cw.visit(V25, ACC_PUBLIC | ACC_SUPER, SS, null, "java/lang/Object", null);
        cw.visitField(ACC_PRIVATE | ACC_STATIC, "counter", "Ljava/util/Map;", null, null).visitEnd();
        cw.visitField(ACC_PRIVATE | ACC_STATIC, "activeSounds", "Ljava/util/Map;", null, null).visitEnd();

        MethodVisitor mv = cw.visitMethod(ACC_STATIC, "<clinit>", "()V", null, null);
        mv.visitCode();
        mv.visitTypeInsn(NEW, "java/util/IdentityHashMap");
        mv.visitInsn(DUP);
        mv.visitMethodInsn(INVOKESPECIAL, "java/util/IdentityHashMap", "<init>", "()V", false);
        mv.visitFieldInsn(PUTSTATIC, SS, "counter", "Ljava/util/Map;");
        mv.visitTypeInsn(NEW, "java/util/HashMap");
        mv.visitInsn(DUP);
        mv.visitMethodInsn(INVOKESPECIAL, "java/util/HashMap", "<init>", "()V", false);
        mv.visitFieldInsn(PUTSTATIC, SS, "activeSounds", "Ljava/util/Map;");
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        mv = cw.visitMethod(ACC_PRIVATE | ACC_STATIC, "lambda$addSound$0", "(L" + AG + ";)Ljava/util/Map;", null, null);
        mv.visitCode();
        mv.visitTypeInsn(NEW, "java/util/IdentityHashMap");
        mv.visitInsn(DUP);
        mv.visitMethodInsn(INVOKESPECIAL, "java/util/IdentityHashMap", "<init>", "()V", false);
        mv.visitInsn(ARETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        mv = cw.visitMethod(ACC_PRIVATE | ACC_STATIC, "lambda$addSound$1", "(L" + PG + ";)Ljava/util/Set;", null, null);
        mv.visitCode();
        mv.visitTypeInsn(NEW, "java/util/HashSet");
        mv.visitInsn(DUP);
        mv.visitMethodInsn(INVOKESPECIAL, "java/util/HashSet", "<init>", "()V", false);
        mv.visitInsn(ARETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        mv = cw.visitMethod(ACC_PUBLIC | ACC_STATIC, "getAllLocations", "(L" + AG + ";L" + PG + ";)Ljava/util/Set;", null, null);
        mv.visitCode();
        mv.visitFieldInsn(GETSTATIC, SS, "counter", "Ljava/util/Map;");
        mv.visitVarInsn(ALOAD, 0);
        mv.visitMethodInsn(INVOKESTATIC, "java/util/Collections", "emptyMap", "()Ljava/util/Map;", false);
        mv.visitMethodInsn(INVOKEINTERFACE, "java/util/Map", "getOrDefault", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true);
        mv.visitTypeInsn(CHECKCAST, "java/util/Map");
        mv.visitVarInsn(ALOAD, 1);
        mv.visitMethodInsn(INVOKESTATIC, "java/util/Collections", "emptySet", "()Ljava/util/Set;", false);
        mv.visitMethodInsn(INVOKEINTERFACE, "java/util/Map", "getOrDefault", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true);
        mv.visitTypeInsn(CHECKCAST, "java/util/Set");
        mv.visitInsn(ARETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        mv = cw.visitMethod(ACC_PRIVATE | ACC_STATIC, "addSound", "(L" + AG + ";L" + BP + ";F)V", null, null);
        mv.visitCode();
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();
        cw.visitEnd();
        Files.write(out.resolve("SoundScapes.class"), cw.toByteArray());

        // Synthetic SoundScape
        ClassWriter sw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        sw.visit(V25, ACC_SUPER, SC, null, "java/lang/Object", null);
        sw.visitField(ACC_PRIVATE, "group", "L" + AG + ";", null, null).visitEnd();
        sw.visitField(ACC_PRIVATE, "pitchGroup", "L" + PG + ";", null, null).visitEnd();
        sw.visitField(ACC_PRIVATE, "meanPos", "L" + VEC3 + ";", null, null).visitEnd();

        mv = sw.visitMethod(ACC_PUBLIC, "getMeanPos", "()L" + VEC3 + ";", null, null);
        mv.visitCode();
        Label lNonNull = new Label();
        Label lRet = new Label();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitFieldInsn(GETFIELD, SC, "meanPos", "L" + VEC3 + ";");
        mv.visitJumpInsn(IFNONNULL, lNonNull);
        mv.visitVarInsn(ALOAD, 0);
        mv.visitVarInsn(ALOAD, 0);
        mv.visitMethodInsn(INVOKEVIRTUAL, SC, "determineMeanPos", "()L" + VEC3 + ";", false);
        mv.visitInsn(DUP_X1);
        mv.visitFieldInsn(PUTFIELD, SC, "meanPos", "L" + VEC3 + ";");
        mv.visitJumpInsn(GOTO, lRet);
        mv.visitLabel(lNonNull);
        mv.visitFrame(F_SAME, 0, null, 0, null);
        mv.visitVarInsn(ALOAD, 0);
        mv.visitFieldInsn(GETFIELD, SC, "meanPos", "L" + VEC3 + ";");
        mv.visitLabel(lRet);
        mv.visitFrame(F_SAME1, 0, null, 1, new Object[]{VEC3});
        mv.visitInsn(ARETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        mv = sw.visitMethod(ACC_PRIVATE, "determineMeanPos", "()L" + VEC3 + ";", null, null);
        mv.visitCode();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitFieldInsn(GETSTATIC, VEC3, "ZERO", "L" + VEC3 + ";");
        mv.visitFieldInsn(PUTFIELD, SC, "meanPos", "L" + VEC3 + ";");
        mv.visitVarInsn(ALOAD, 0);
        mv.visitFieldInsn(GETFIELD, SC, "meanPos", "L" + VEC3 + ";");
        mv.visitInsn(ARETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        sw.visitEnd();
        Files.write(out.resolve("SoundScape.class"), sw.toByteArray());
    }
}
"""
    with tempfile.TemporaryDirectory(prefix="soundscapes_selftest_") as tmp:
        tdir = pathlib.Path(tmp)
        sfile = tdir / "SynthSoundScapes.java"
        sfile.write_text(synth_src, encoding="utf-8")
        javac = find_java_tool("javac")
        java_bin = find_java_tool("java")
        subprocess.run([javac, "--release", "25", "-cp", asm_cp, str(sfile)], check=True)
        subprocess.run([java_bin, "-cp", f"{tdir}{os.pathsep}{asm_cp}", "SynthSoundScapes", str(tdir)], check=True)

        def make_jar(p: pathlib.Path) -> None:
            with zipfile.ZipFile(p, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                for rel, fn in ((SOUNDSCAPES_CLASS, "SoundScapes.class"), (SOUNDSCAPE_CLASS, "SoundScape.class")):
                    zi = zipfile.ZipInfo(rel, date_time=FIXED_ZIP_TIME)
                    zf.writestr(zi, (tdir / fn).read_bytes())

        jar1 = tdir / "test1.jar"
        jar2 = tdir / "test2.jar"
        make_jar(jar1)
        make_jar(jar2)

        assert _run_mode(jar1, "check", asm_cp) == 1, "unpatched jar reported patched"
        assert _run_mode(jar1, "apply", asm_cp) == 0, "first apply failed"
        assert _run_mode(jar1, "check", asm_cp) == 0, "patched jar reported unpatched"
        h1 = sha256_file(jar1)
        assert _run_mode(jar1, "apply", asm_cp) == 0, "second apply failed"
        assert sha256_file(jar1) == h1, "idempotency hash mismatch"

        assert _run_mode(jar2, "apply", asm_cp) == 0, "second jar apply failed"
        assert sha256_file(jar2) == h1, "determinism hash mismatch"
        print(f"SELF-TEST PASS (IDEM=True DET=True SHA256={h1[:16]}...)")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Patch Create SoundScapes and SoundScape for thread safety under async SoundEngine (RSLS)."
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", metavar="JAR", help="Check if patch is already applied (exit 0 if present)")
    mode.add_argument("--apply", metavar="JAR", help="Apply patch in place (idempotent)")
    mode.add_argument("--self-test", action="store_true", help="Run synthetic self-test with CheckClassAdapter")
    parser.add_argument("--asm-cp", default=os.environ.get("ASM_CP", ""), help="Classpath containing ASM 9 jars")
    args = parser.parse_args()

    asm_cp = args.asm_cp or find_asm_classpath()
    if args.self_test:
        return _self_test(asm_cp)

    jar = pathlib.Path(args.check or args.apply)
    if not jar.is_file():
        print(f"ERROR: JAR not found: {jar}", file=sys.stderr)
        return 2

    if args.check:
        rc = _run_mode(jar, "check", asm_cp)
        print(f"CHECK {jar}: {'APPLIED' if rc == 0 else 'MISSING' if rc == 1 else 'PRECOND_FAIL'}")
        return rc

    before = sha256_file(jar)
    rc = _run_mode(jar, "apply", asm_cp)
    if rc != 0:
        return rc
    after = sha256_file(jar)
    print(f"APPLY {jar}: {'PATCHED' if after != before else 'ALREADY_APPLIED'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
