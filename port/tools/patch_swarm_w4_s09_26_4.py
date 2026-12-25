#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Wave 4 Slice 09:
  - Immersive-Vehicles-26.4-24.0.0.jar
  - VS2-Suite-26.4.jar

Fixes proven runtime crashes verified via bytecode audit on MC 26.4 / NeoForge 26.4.0.32-beta:

1. Immersive-Vehicles-26.4-24.0.0.jar:
   a) mcinterface261/InterfaceRender$ForwarderRenderState.class
      + mcinterface261/InterfaceRender$1.class:
      Add missing package-private field `float partialTick;` to
      ForwarderRenderState and store `partialTick` (`fload_3`) in
      InterfaceRender$1.extractRenderState before RETURN.
      (InterfaceRender$1.submit reads `ForwarderRenderState.partialTick:F`
      4 times whenever BuilderEntityRenderForwarder renders for the local
      player, and ConfigGeneral.forceRenderLastSolid defaults to false —
      causing an immediate NoSuchFieldError crash.)
   b) mcinterface261/InterfaceRender.class (doRenderCall):
      Guard `clientInterface.getClientWorld()` against null before reading
      `world.renderableEntities` (prevents NPE on world unload/early frame).
   c) mcinterface261/InterfaceCore.class (getModName):
      Guard `ModList.get().getModContainerById(modID).get()` with
      `Optional.isPresent()`, falling back to `modID` instead of throwing
      NoSuchElementException when PackParser queries an uninstalled mod ID.

2. VS2-Suite-26.4.jar:
   a) org/valkyrienskies/mod/common/world/ChunkManagement.class (tickChunkLoading):
      Replace all 3 `Intrinsics.checkNotNull` assertions on
      `VSGameUtilsKt.getLevelFromDimensionId(server, dimId)` (chunk watch loop,
      chunk unwatch loop, and player unwatch loop) with null checks that skip
      the task/entry cleanly via `continue` instead of crashing the server tick
      with NullPointerException if a ship references an unloaded or removed
      dimension.

Uses OW2 ASM 9.x with ClassWriter.COMPUTE_MAXS and explicit F_NEW frames only.

Usage:
  python port/tools/patch_swarm_w4_s09_26_4.py --apply <jar_or_dir>...
  python port/tools/patch_swarm_w4_s09_26_4.py --check <jar_or_dir>...
  python port/tools/patch_swarm_w4_s09_26_4.py --self-test <jar_or_dir>...
"""

from __future__ import annotations

import argparse
import io
import json
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import find_asm_classpath, find_java_tool, rewrite_jar_atomic, sha256_file, verify_zip_integrity

IV_JAR = "Immersive-Vehicles-26.4-24.0.0.jar"
VS2_JAR = "VS2-Suite-26.4.jar"
KNOWN_JARS = (IV_JAR, VS2_JAR)

TARGET_ENTRIES = {
    "iv": [
        "mcinterface261/InterfaceRender$ForwarderRenderState.class",
        "mcinterface261/InterfaceRender$1.class",
        "mcinterface261/InterfaceRender.class",
        "mcinterface261/InterfaceCore.class",
    ],
    "vs2": [
        "org/valkyrienskies/mod/common/world/ChunkManagement.class",
    ],
}

JAVA_SOURCE = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;

public class PatchW4S09 {
    static final String FWD_STATE = "mcinterface261/InterfaceRender$ForwarderRenderState";
    static final String FWD_RENDERER = "mcinterface261/InterfaceRender$1";
    static final String IFACE_RENDER = "mcinterface261/InterfaceRender";
    static final String IFACE_CORE = "mcinterface261/InterfaceCore";
    static final String CHUNK_MGMT = "org/valkyrienskies/mod/common/world/ChunkManagement";

    static ClassNode readClass(byte[] raw) {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    static byte[] writeClass(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) return m;
        }
        throw new IllegalStateException("PRECOND_FAIL: missing method " + cn.name + "." + name + desc);
    }

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n.getNext();
        while (cur != null && (cur instanceof LineNumberNode || cur instanceof LabelNode || cur instanceof FrameNode)) {
            cur = cur.getNext();
        }
        return cur;
    }

    static LabelNode labelBefore(InsnList list, AbstractInsnNode anchor) {
        AbstractInsnNode cur = anchor.getPrevious();
        while (cur != null) {
            if (cur instanceof LabelNode ln) return ln;
            if (!(cur instanceof LineNumberNode || cur instanceof FrameNode)) break;
            cur = cur.getPrevious();
        }
        LabelNode ln = new LabelNode();
        list.insertBefore(anchor, ln);
        return ln;
    }

    static byte[] patchForwarderRenderState(byte[] raw, boolean[] changed) {
        ClassNode cn = readClass(raw);
        if (!FWD_STATE.equals(cn.name)) {
            throw new IllegalStateException("PRECOND_FAIL: unexpected class " + cn.name);
        }
        for (FieldNode f : cn.fields) {
            if (f.name.equals("partialTick") && f.desc.equals("F")) {
                return raw;
            }
            if (f.name.equals("partialTick")) {
                throw new IllegalStateException("PRECOND_FAIL: partialTick has wrong desc " + f.desc);
            }
        }
        cn.fields.add(new FieldNode(0, "partialTick", "F", null, null));
        changed[0] = true;
        return writeClass(cn);
    }

    static byte[] patchForwarderRenderer(byte[] raw, boolean[] changed) {
        ClassNode cn = readClass(raw);
        MethodNode mn = requireMethod(
            cn,
            "extractRenderState",
            "(Lmcinterface261/BuilderEntityRenderForwarder;Lmcinterface261/InterfaceRender$ForwarderRenderState;F)V"
        );
        int puts = 0;
        int rets = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTFIELD
                && FWD_STATE.equals(fi.owner) && "partialTick".equals(fi.name) && "F".equals(fi.desc)) {
                puts++;
            }
            if (n.getOpcode() == Opcodes.RETURN) rets++;
        }
        if (puts == 1 && rets == 1) return raw;
        if (puts != 0 || rets != 1) {
            throw new IllegalStateException("PRECOND_FAIL: extractRenderState puts=" + puts + " rets=" + rets);
        }
        AbstractInsnNode ret = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.RETURN) {
                ret = n;
                break;
            }
        }
        InsnList ins = new InsnList();
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new VarInsnNode(Opcodes.FLOAD, 3));
        ins.add(new FieldInsnNode(Opcodes.PUTFIELD, FWD_STATE, "partialTick", "F"));
        mn.instructions.insertBefore(ret, ins);
        changed[0] = true;
        return writeClass(cn);
    }

    static byte[] patchInterfaceRender(byte[] raw, boolean[] changed) {
        ClassNode cn = readClass(raw);
        MethodNode mn = requireMethod(cn, "doRenderCall", "(ZF)V");
        AbstractInsnNode storeWorld = null;
        int hits = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEINTERFACE
                && "minecrafttransportsimulator/mcinterface/IInterfaceClient".equals(mi.owner)
                && "getClientWorld".equals(mi.name)
                && "()Lminecrafttransportsimulator/mcinterface/AWrapperWorld;".equals(mi.desc)) {
                AbstractInsnNode nxt = nextReal(n);
                if (nxt instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 2) {
                    storeWorld = vi;
                    hits++;
                }
            }
        }
        if (hits != 1 || storeWorld == null) {
            throw new IllegalStateException("PRECOND_FAIL: doRenderCall getClientWorld hits=" + hits);
        }
        AbstractInsnNode a1 = nextReal(storeWorld);
        AbstractInsnNode a2 = a1 != null ? nextReal(a1) : null;
        if (a1 instanceof VarInsnNode v1 && v1.getOpcode() == Opcodes.ALOAD && v1.var == 2
            && a2 instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNONNULL) {
            return raw;
        }
        LabelNode ok = new LabelNode();
        InsnList ins = new InsnList();
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new JumpInsnNode(Opcodes.IFNONNULL, ok));
        ins.add(new InsnNode(Opcodes.RETURN));
        ins.add(ok);
        ins.add(new FrameNode(
            Opcodes.F_NEW,
            3,
            new Object[]{Opcodes.INTEGER, Opcodes.FLOAT, "minecrafttransportsimulator/mcinterface/AWrapperWorld"},
            0,
            new Object[]{}
        ));
        mn.instructions.insert(storeWorld, ins);
        changed[0] = true;
        return writeClass(cn);
    }

    static byte[] patchInterfaceCore(byte[] raw, boolean[] changed) {
        ClassNode cn = readClass(raw);
        MethodNode mn = requireMethod(cn, "getModName", "(Ljava/lang/String;)Ljava/lang/String;");
        AbstractInsnNode optGet = null;
        int hits = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                && "java/util/Optional".equals(mi.owner)
                && "get".equals(mi.name)
                && "()Ljava/lang/Object;".equals(mi.desc)) {
                optGet = n;
                hits++;
            }
        }
        if (hits != 1 || optGet == null) {
            throw new IllegalStateException("PRECOND_FAIL: getModName Optional.get hits=" + hits);
        }
        AbstractInsnNode p1 = optGet.getPrevious();
        while (p1 != null && (p1 instanceof FrameNode || p1 instanceof LabelNode || p1 instanceof LineNumberNode)) {
            p1 = p1.getPrevious();
        }
        if (p1 instanceof InsnNode i && i.getOpcode() == Opcodes.ARETURN) {
            // Already guarded: DUP, isPresent, IFNE, POP, ALOAD 1, ARETURN, ok:, F_NEW, Optional.get
            return raw;
        }
        LabelNode ok = new LabelNode();
        InsnList ins = new InsnList();
        ins.add(new InsnNode(Opcodes.DUP));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
        ins.add(new JumpInsnNode(Opcodes.IFNE, ok));
        ins.add(new InsnNode(Opcodes.POP));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new InsnNode(Opcodes.ARETURN));
        ins.add(ok);
        ins.add(new FrameNode(
            Opcodes.F_NEW,
            2,
            new Object[]{IFACE_CORE, "java/lang/String"},
            1,
            new Object[]{"java/util/Optional"}
        ));
        mn.instructions.insertBefore(optGet, ins);
        changed[0] = true;
        return writeClass(cn);
    }

    static LabelNode findLoopHeaderBefore(InsnList list, AbstractInsnNode site, int iterVar) {
        AbstractInsnNode cur = site.getPrevious();
        while (cur != null) {
            if (cur instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKEINTERFACE
                && "java/util/Iterator".equals(mi.owner)
                && "hasNext".equals(mi.name)
                && "()Z".equals(mi.desc)) {
                AbstractInsnNode prev = cur.getPrevious();
                while (prev != null && (prev instanceof LineNumberNode || prev instanceof LabelNode || prev instanceof FrameNode)) {
                    prev = prev.getPrevious();
                }
                if (prev instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == iterVar) {
                    return labelBefore(list, prev);
                }
            }
            cur = cur.getPrevious();
        }
        throw new IllegalStateException("PRECOND_FAIL: loop header for iterator local " + iterVar + " not found");
    }

    static byte[] patchChunkManagement(byte[] raw, boolean[] changed) {
        ClassNode cn = readClass(raw);
        MethodNode mn = requireMethod(
            cn,
            "tickChunkLoading",
            "(Lorg/valkyrienskies/core/internal/world/VsiServerShipWorld;Lnet/minecraft/server/MinecraftServer;)V"
        );
        List<MethodInsnNode> calls = new ArrayList<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESTATIC
                && "org/valkyrienskies/mod/common/VSGameUtilsKt".equals(mi.owner)
                && "getLevelFromDimensionId".equals(mi.name)
                && "(Lnet/minecraft/server/MinecraftServer;Ljava/lang/String;)Lnet/minecraft/server/level/ServerLevel;".equals(mi.desc)) {
                calls.add(mi);
            }
        }
        if (calls.size() != 3) {
            throw new IllegalStateException("PRECOND_FAIL: getLevelFromDimensionId count=" + calls.size());
        }

        int[] iterVars = {7, 7, 13};
        Object[][] localsTable = {
            new Object[]{
                "org/valkyrienskies/core/internal/world/VsiServerShipWorld",
                "net/minecraft/server/MinecraftServer",
                "org/valkyrienskies/core/internal/world/chunks/VsiChunkWatchTasks",
                "java/util/SortedSet",
                "java/util/SortedSet",
                "java/lang/Iterable",
                Opcodes.INTEGER,
                "java/util/Iterator",
                "java/lang/Object",
                "org/valkyrienskies/core/internal/world/chunks/VsiChunkWatchTask",
                Opcodes.INTEGER,
                "net/minecraft/world/level/ChunkPos"
            },
            new Object[]{
                "org/valkyrienskies/core/internal/world/VsiServerShipWorld",
                "net/minecraft/server/MinecraftServer",
                "org/valkyrienskies/core/internal/world/chunks/VsiChunkWatchTasks",
                "java/util/SortedSet",
                "java/util/SortedSet",
                "java/lang/Iterable",
                Opcodes.INTEGER,
                "java/util/Iterator",
                "java/lang/Object",
                "org/valkyrienskies/core/internal/world/chunks/VsiChunkUnwatchTask",
                Opcodes.INTEGER,
                "net/minecraft/world/level/ChunkPos",
                Opcodes.INTEGER
            },
            new Object[]{
                "org/valkyrienskies/core/internal/world/VsiServerShipWorld",
                "net/minecraft/server/MinecraftServer",
                "org/valkyrienskies/core/internal/world/chunks/VsiChunkWatchTasks",
                "java/util/SortedSet",
                "java/util/SortedSet",
                "java/lang/Iterable",
                Opcodes.INTEGER,
                "java/util/Iterator",
                "java/lang/Object",
                "org/valkyrienskies/core/internal/world/chunks/VsiChunkUnwatchTask",
                Opcodes.INTEGER,
                "net/minecraft/world/level/ChunkPos",
                Opcodes.INTEGER,
                "java/util/Iterator",
                "org/valkyrienskies/core/internal/world/VsiPlayer",
                "net/minecraft/server/level/ServerPlayer"
            }
        };

        int already = 0;
        int patched = 0;
        for (int i = 0; i < 3; i++) {
            MethodInsnNode call = calls.get(i);
            AbstractInsnNode n1 = nextReal(call);
            AbstractInsnNode n2 = n1 != null ? nextReal(n1) : null;
            if (n1 != null && n1.getOpcode() == Opcodes.DUP && n2 instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNONNULL) {
                already++;
                continue;
            }
            if (n1 != null && n1.getOpcode() == Opcodes.DUP
                && n2 instanceof MethodInsnNode chk && chk.getOpcode() == Opcodes.INVOKESTATIC
                && "kotlin/jvm/internal/Intrinsics".equals(chk.owner)
                && "checkNotNull".equals(chk.name)
                && "(Ljava/lang/Object;)V".equals(chk.desc)) {
                LabelNode loopHeader = findLoopHeaderBefore(mn.instructions, call, iterVars[i]);
                LabelNode ok = new LabelNode();
                InsnList ins = new InsnList();
                ins.add(new JumpInsnNode(Opcodes.IFNONNULL, ok));
                ins.add(new InsnNode(Opcodes.POP));
                ins.add(new JumpInsnNode(Opcodes.GOTO, loopHeader));
                ins.add(ok);
                ins.add(new FrameNode(
                    Opcodes.F_NEW,
                    localsTable[i].length,
                    localsTable[i],
                    1,
                    new Object[]{"net/minecraft/server/level/ServerLevel"}
                ));
                mn.instructions.insertBefore(chk, ins);
                mn.instructions.remove(chk);
                patched++;
            } else {
                throw new IllegalStateException("PRECOND_FAIL: unexpected insns after getLevelFromDimensionId[" + i + "]");
            }
        }
        if (already == 3 && patched == 0) return raw;
        if (already != 0 || patched != 3) {
            throw new IllegalStateException("PRECOND_FAIL: mixed state already=" + already + " patched=" + patched);
        }
        changed[0] = true;
        return writeClass(cn);
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inDir = Path.of(args[1]);
        Path outDir = Path.of(args[2]);
        Files.createDirectories(outDir);
        int changedCount = 0;
        if ("iv".equals(mode)) {
            boolean[] c1 = {false}, c2 = {false}, c3 = {false}, c4 = {false};
            byte[] b1 = patchForwarderRenderState(Files.readAllBytes(inDir.resolve(FWD_STATE + ".class")), c1);
            byte[] b2 = patchForwarderRenderer(Files.readAllBytes(inDir.resolve(FWD_RENDERER + ".class")), c2);
            byte[] b3 = patchInterfaceRender(Files.readAllBytes(inDir.resolve(IFACE_RENDER + ".class")), c3);
            byte[] b4 = patchInterfaceCore(Files.readAllBytes(inDir.resolve(IFACE_CORE + ".class")), c4);
            if (c1[0]) { write(outDir, FWD_STATE + ".class", b1); changedCount++; }
            if (c2[0]) { write(outDir, FWD_RENDERER + ".class", b2); changedCount++; }
            if (c3[0]) { write(outDir, IFACE_RENDER + ".class", b3); changedCount++; }
            if (c4[0]) { write(outDir, IFACE_CORE + ".class", b4); changedCount++; }
        } else if ("vs2".equals(mode)) {
            boolean[] c1 = {false};
            byte[] b1 = patchChunkManagement(Files.readAllBytes(inDir.resolve(CHUNK_MGMT + ".class")), c1);
            if (c1[0]) { write(outDir, CHUNK_MGMT + ".class", b1); changedCount++; }
        } else {
            throw new IllegalArgumentException("Unknown mode: " + mode);
        }
        System.out.println("CHANGED=" + changedCount);
    }

    static void write(Path outDir, String rel, byte[] bytes) throws IOException {
        Path p = outDir.resolve(rel);
        Files.createDirectories(p.getParent());
        Files.write(p, bytes);
    }
}
"""


def mode_for_jar(jar_path: Path) -> str | None:
    if jar_path.name == IV_JAR:
        return "iv"
    if jar_path.name == VS2_JAR:
        return "vs2"
    return None


def compile_patcher(work_root: Path) -> tuple[str, str]:
    javac = find_java_tool("javac")
    java = find_java_tool("java")
    asm_cp = find_asm_classpath()
    src = work_root / "PatchW4S09.java"
    classes_dir = work_root / "classes"
    classes_dir.mkdir(parents=True, exist_ok=True)
    src.write_text(JAVA_SOURCE, encoding="utf-8")
    proc = subprocess.run(
        [javac, "-cp", asm_cp, "-d", str(classes_dir), str(src)],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"javac failed:\n{proc.stdout}\n{proc.stderr}")
    sep = ";" if sys.platform == "win32" else ":"
    return java, f"{classes_dir}{sep}{asm_cp}"


def check_bad_jij(jar_path: Path) -> list[str]:
    bad: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        if "META-INF/jarjar/metadata.json" not in names:
            return bad
        meta = json.loads(zf.read("META-INF/jarjar/metadata.json").decode("utf-8"))
        for entry in meta.get("jars", []):
            p = entry.get("path", "")
            if p not in names:
                bad.append(f"MISSING:{p}")
                continue
            try:
                with zipfile.ZipFile(io.BytesIO(zf.read(p)), "r") as nz:
                    tz = nz.testzip()
                    if tz is not None:
                        bad.append(f"CORRUPT:{p}:{tz}")
            except Exception as exc:
                bad.append(f"ERR:{p}:{exc}")
    return bad


def process_jar(jar_path: Path, apply_changes: bool, java: str, cp: str, work_root: Path) -> int:
    mode = mode_for_jar(jar_path)
    if mode is None:
        print(f"ERROR: unsupported jar {jar_path}", file=sys.stderr)
        return 2
    entries = TARGET_ENTRIES[mode]
    sub = work_root / f"run_{mode}_{abs(hash(str(jar_path)))}"
    in_dir = sub / "in"
    out_dir = sub / "out"
    if sub.exists():
        shutil.rmtree(sub)
    in_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)

    try:
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            for rel in entries:
                if rel not in names:
                    print(f"ERROR {jar_path.name}: missing entry {rel}", file=sys.stderr)
                    return 2
                dst = in_dir / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(zf.read(rel))
    except Exception as exc:
        print(f"ERROR {jar_path.name}: {exc}", file=sys.stderr)
        return 2

    proc = subprocess.run(
        [java, "-cp", cp, "PatchW4S09", mode, str(in_dir), str(out_dir)],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        print(f"ERROR {jar_path.name}: patcher failed:\n{proc.stdout}\n{proc.stderr}", file=sys.stderr)
        return 2

    replacements: dict[str, bytes] = {}
    for rel in entries:
        cand = out_dir / rel
        if cand.exists():
            replacements[rel] = cand.read_bytes()

    if not replacements:
        print(f"PATCHED {jar_path.name}: already up to date (sha256={sha256_file(jar_path)})")
        return 0
    if not apply_changes:
        print(f"NEEDS_PATCH {jar_path.name}: replace={sorted(replacements)}")
        return 1

    rewrite_jar_atomic(jar_path, replacements)
    verify_zip_integrity(jar_path)
    print(f"PATCHED {jar_path.name}: replace={len(replacements)} sha256={sha256_file(jar_path)}")
    return 0


def resolve_jars(inputs: list[str]) -> list[Path]:
    found: list[Path] = []
    seen: set[Path] = set()
    for raw in inputs:
        p = Path(raw)
        if p.is_dir():
            for name in KNOWN_JARS:
                cand = p / name
                if cand.exists() and cand.resolve() not in seen:
                    seen.add(cand.resolve())
                    found.append(cand)
        elif p.exists() and mode_for_jar(p) is not None and p.resolve() not in seen:
            seen.add(p.resolve())
            found.append(p)
        else:
            raise FileNotFoundError(f"Target not found or unsupported: {raw}")
    if not found:
        raise FileNotFoundError("No target Wave 4 Slice 09 jars found")
    return found


def run_self_test(jars: list[Path], java: str, cp: str, work_root: Path) -> int:
    ok_all = True
    for orig in jars:
        mode = mode_for_jar(orig)
        assert mode is not None
        tdir = work_root / f"selftest_{mode}"
        c1_dir = tdir / "c1"
        c2_dir = tdir / "c2"
        neg_dir = tdir / "neg"
        for d in (c1_dir, c2_dir, neg_dir):
            d.mkdir(parents=True, exist_ok=True)
        c1 = c1_dir / orig.name
        c2 = c2_dir / orig.name
        neg = neg_dir / orig.name
        shutil.copy2(orig, c1)
        shutil.copy2(orig, c2)
        shutil.copy2(orig, neg)

        rc1 = process_jar(c1, True, java, cp, work_root / f"st1_{mode}")
        sha1 = sha256_file(c1)
        rc_chk = process_jar(c1, False, java, cp, work_root / f"stchk_{mode}")
        rc_idem = process_jar(c1, True, java, cp, work_root / f"stidem_{mode}")
        sha1_b = sha256_file(c1)
        rc2 = process_jar(c2, True, java, cp, work_root / f"st2_{mode}")
        sha2 = sha256_file(c2)

        with zipfile.ZipFile(c1, "r") as zf:
            names = zf.namelist()
            dups = len(names) - len(set(names))
            tz = zf.testzip()
        bad_jij = check_bad_jij(c1)

        req_entry = TARGET_ENTRIES[mode][0]
        rewrite_jar_atomic(neg, {req_entry: b"NOT_A_CLASS"})
        rc_neg = process_jar(neg, False, java, cp, work_root / f"stneg_{mode}")

        idem = (rc1 == 0 and rc_chk == 0 and rc_idem == 0 and sha1 == sha1_b)
        det = (rc2 == 0 and sha1 == sha2)
        neg_ok = (rc_neg == 2)
        good = idem and det and neg_ok and (tz is None) and (dups == 0) and (not bad_jij)
        print(
            f"SELF_TEST {orig.name}: IDEM={idem} DET={det} NEG={neg_ok} "
            f"testzip={tz} dups={dups} bad_jij={bad_jij} sha256={sha1}"
        )
        if not good:
            ok_all = False
    return 0 if ok_all else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--apply", action="store_true")
    g.add_argument("--check", action="store_true")
    g.add_argument("--self-test", action="store_true")
    ap.add_argument("targets", nargs="+")
    args = ap.parse_args()

    jars = resolve_jars(args.targets)
    with tempfile.TemporaryDirectory(prefix="w4_s09_") as tmp:
        work_root = Path(tmp)
        java, cp = compile_patcher(work_root)
        if args.self_test:
            return run_self_test(jars, java, cp, work_root)
        rc = 0
        for jar in jars:
            r = process_jar(jar, args.apply, java, cp, work_root)
            if r > rc:
                rc = r
        return rc


if __name__ == "__main__":
    raise SystemExit(main())
