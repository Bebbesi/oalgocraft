#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for VS2 idle Physics thread allocation leak (#3459 Wave 2B).

Root cause:
- `org.valkyrienskies.core.impl.shadow.FN.a(double, boolean)` runs at 60 Hz on the VS2
  `Physics thread`. Even when 0 ships exist across all dimensions (`this.e.isEmpty()`),
  after draining the game-frame queue (`this.b`), it still allocates `PhysTickEventImpl`
  for every dimension, spawns Kotlin `BuildersKt.runBlocking` coroutines (`FN$e`) to step
  Krunch on empty worlds, and allocates `Pair[]` + `Long2ObjectMap` for the empty `FL`
  frame — leaking ~10.02 MB/s (~16.33 GB / 27 min) while completely idle.

Fix (OW2 ASM 9.x, ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS + explicit FrameNode):
- Immediately after draining `this.b` (right before the first `this.d` ship loop), if
  `this.e.isEmpty()`, return `new FL(Long2ObjectMaps.emptyMap(), Long2ObjectMaps.emptyMap(), this.A++)`
  with zero coroutine/Krunch/map allocations. The instant any ship is added during the
  `this.b` drain, `this.e.isEmpty()` is false and full physics runs unchanged.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v4\VS2-Suite-26.4.jar")
TARGET_CLASS = "org/valkyrienskies/core/impl/shadow/FN.class"
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

JAVA_HELPER = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;

public class PatchVs2IdlePhysics {
    private static final String OWNER = "org/valkyrienskies/core/impl/shadow/FN";
    private static final String METHOD_NAME = "a";
    private static final String METHOD_DESC = "(DZ)Lorg/valkyrienskies/core/impl/shadow/FL;";
    private static final String FL_OWNER = "org/valkyrienskies/core/impl/shadow/FL";
    private static final String FL_INIT_DESC = "(Lit/unimi/dsi/fastutil/longs/Long2ObjectMap;Lit/unimi/dsi/fastutil/longs/Long2ObjectMap;I)V";
    private static final String L2O_MAP = "it/unimi/dsi/fastutil/longs/Long2ObjectMap";
    private static final String L2O_MAPS = "it/unimi/dsi/fastutil/longs/Long2ObjectMaps";

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inPath = Paths.get(args[1]);
        Path outPath = args.length > 2 ? Paths.get(args[2]) : null;

        byte[] raw = Files.readAllBytes(inPath);
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);

        MethodNode target = null;
        for (MethodNode mn : cn.methods) {
            if (METHOD_NAME.equals(mn.name) && METHOD_DESC.equals(mn.desc)) {
                target = mn;
                break;
            }
        }
        if (target == null) {
            System.err.println("MISSING_METHOD " + OWNER + "." + METHOD_NAME + METHOD_DESC);
            System.exit(2);
        }

        // Find the first GETFIELD FN.d (first ship loop right after queue drain)
        AbstractInsnNode anchorAload = null;
        FrameNode insertedFrame = null;
        boolean hasIdleGuard = false;
        for (AbstractInsnNode insn = target.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD
                    && OWNER.equals(fi.owner) && "e".equals(fi.name)
                    && ("L" + L2O_MAP + ";").equals(fi.desc)) {
                AbstractInsnNode nxt = nextReal(fi);
                if (nxt instanceof MethodInsnNode mi && "isEmpty".equals(mi.name)) {
                    hasIdleGuard = true;
                    AbstractInsnNode j = nextReal(mi);
                    if (j instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ) {
                        for (AbstractInsnNode cur = ji.label.getNext(); cur != null && cur.getOpcode() < 0; cur = cur.getNext()) {
                            if (cur instanceof FrameNode fn) {
                                insertedFrame = fn;
                                break;
                            }
                        }
                    }
                    break;
                }
            }
            if (anchorAload == null && insn instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETFIELD
                    && OWNER.equals(fi.owner) && "d".equals(fi.name) && "Ljava/util/Map;".equals(fi.desc)) {
                AbstractInsnNode prev = prevReal(fi);
                if (prev instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 0) {
                    anchorAload = prev;
                }
            }
        }

        boolean frameValid = insertedFrame != null
                && insertedFrame.local != null
                && insertedFrame.local.size() == 2
                && OWNER.equals(insertedFrame.local.get(0))
                && Opcodes.DOUBLE.equals(insertedFrame.local.get(1));
        boolean downstreamClean = true;
        if (hasIdleGuard && insertedFrame != null) {
            for (AbstractInsnNode cur = insertedFrame.getNext(); cur != null; cur = cur.getNext()) {
                if (cur instanceof FrameNode fn && fn.local != null && fn.local.size() >= 3
                        && OWNER.equals(fn.local.get(0)) && Opcodes.DOUBLE.equals(fn.local.get(1))
                        && Opcodes.INTEGER.equals(fn.local.get(2))) {
                    downstreamClean = false;
                    break;
                }
            }
        }
        boolean alreadyPatched = hasIdleGuard && frameValid && downstreamClean;

        if ("check".equals(mode)) {
            if (alreadyPatched) {
                System.out.println("ALREADY_PATCHED " + OWNER + "." + METHOD_NAME + METHOD_DESC + " (frame=v2)");
                System.exit(0);
            }
            if (!hasIdleGuard && anchorAload == null) {
                System.err.println("ANCHOR_NOT_FOUND FN.d");
                System.exit(2);
            }
            System.out.println("NEEDS_PATCH " + OWNER + "." + METHOD_NAME + METHOD_DESC + " (hasGuard=" + hasIdleGuard + ", frameValid=" + frameValid + ", downstreamClean=" + downstreamClean + ")");
            System.exit(1);
        }

        if ("apply".equals(mode)) {
            if (alreadyPatched) {
                Files.write(outPath, raw);
                System.out.println("NOOP_ALREADY_PATCHED " + OWNER);
                System.exit(0);
            }
            if (hasIdleGuard) {
                // Upgrade v1 frame [FN, DOUBLE, INTEGER] -> [FN, DOUBLE] and repair any downstream
                // frames that inherited v1's stray INTEGER at locals[3]
                if (insertedFrame == null) {
                    System.err.println("MISSING_V1_FRAME");
                    System.exit(2);
                }
                insertedFrame.type = Opcodes.F_NEW;
                insertedFrame.local = new java.util.ArrayList<>(java.util.Arrays.asList(OWNER, Opcodes.DOUBLE));
                insertedFrame.stack = new java.util.ArrayList<>();
                for (AbstractInsnNode cur = insertedFrame.getNext(); cur != null; cur = cur.getNext()) {
                    if (cur instanceof FrameNode fn && fn.local != null && fn.local.size() >= 3
                            && OWNER.equals(fn.local.get(0)) && Opcodes.DOUBLE.equals(fn.local.get(1))
                            && Opcodes.INTEGER.equals(fn.local.get(2))) {
                        java.util.List<Object> fixed = new java.util.ArrayList<>(fn.local.size() - 1);
                        fixed.add(fn.local.get(0));
                        fixed.add(fn.local.get(1));
                        for (int i = 3; i < fn.local.size(); i++) fixed.add(fn.local.get(i));
                        fn.local = fixed;
                    }
                }
            } else {
                if (anchorAload == null) {
                    System.err.println("ANCHOR_NOT_FOUND FN.d");
                    System.exit(2);
                }

                // Insert idle fast-return right before `aload_0; getfield FN.d`
                LabelNode hasShips = new LabelNode();
                InsnList inject = new InsnList();
                inject.add(new VarInsnNode(Opcodes.ALOAD, 0));
                inject.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "e", "L" + L2O_MAP + ";"));
                inject.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, L2O_MAP, "isEmpty", "()Z", true));
                inject.add(new JumpInsnNode(Opcodes.IFEQ, hasShips));
                inject.add(new TypeInsnNode(Opcodes.NEW, FL_OWNER));
                inject.add(new InsnNode(Opcodes.DUP));
                inject.add(new MethodInsnNode(Opcodes.INVOKESTATIC, L2O_MAPS, "emptyMap", "()L" + L2O_MAP + ";", false));
                inject.add(new InsnNode(Opcodes.DUP));
                inject.add(new VarInsnNode(Opcodes.ALOAD, 0));
                inject.add(new InsnNode(Opcodes.DUP));
                inject.add(new FieldInsnNode(Opcodes.GETFIELD, OWNER, "A", "I"));
                inject.add(new InsnNode(Opcodes.DUP_X1));
                inject.add(new InsnNode(Opcodes.ICONST_1));
                inject.add(new InsnNode(Opcodes.IADD));
                inject.add(new FieldInsnNode(Opcodes.PUTFIELD, OWNER, "A", "I"));
                inject.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, FL_OWNER, "<init>", FL_INIT_DESC, false));
                inject.add(new InsnNode(Opcodes.ARETURN));
                inject.add(hasShips);
                inject.add(new FrameNode(
                        Opcodes.F_NEW,
                        2, new Object[]{OWNER, Opcodes.DOUBLE},
                        0, new Object[]{}
                ));

                target.instructions.insertBefore(anchorAload, inject);
            }

            ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            cn.accept(cw);
            Files.write(outPath, cw.toByteArray());
            System.out.println("PATCHED " + OWNER + "." + METHOD_NAME + " (0-ship idle fast-return, frame=v2)");
            System.exit(0);
        }
        System.exit(2);
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n.getNext();
        while (cur != null && cur.getOpcode() < 0) cur = cur.getNext();
        return cur;
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n.getPrevious();
        while (cur != null && cur.getOpcode() < 0) cur = cur.getPrevious();
        return cur;
    }
}
"""


def find_jdk_tool(name: str) -> str:
    for base in (os.environ.get("JAVA_HOME"), r"C:\oalgocraft\_build\jdk25"):
        if base:
            cand = Path(base) / "bin" / f"{name}.exe"
            if cand.is_file():
                return str(cand)
    found = shutil.which(name)
    if found:
        return found
    raise FileNotFoundError(f"Could not locate {name}")


def find_asm_jars() -> list[str]:
    root = Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm"
    jars: list[str] = []
    for artifact in ("asm", "asm-tree"):
        adir = root / artifact
        cands = sorted(
            p for p in adir.rglob(f"{artifact}-9.*.jar")
            if not p.name.endswith(("-sources.jar", "-javadoc.jar"))
        )
        if not cands:
            raise FileNotFoundError(f"Missing OW2 ASM 9.x jar for {artifact}")
        jars.append(str(cands[-1]))
    return jars


def rewrite_jar(jar_path: Path, entry_name: str, new_bytes: bytes) -> None:
    tmp_path = jar_path.with_suffix(jar_path.suffix + ".tmp")
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for info in zin.infolist():
                if info.filename == entry_name:
                    ni = zipfile.ZipInfo(info.filename, date_time=FIXED_ZIP_TIME)
                    ni.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(ni, new_bytes)
                else:
                    zout.writestr(info, zin.read(info.filename))
        os.replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def compile_helper(td_path: Path, javac: str, cp: str) -> None:
    src_file = td_path / "PatchVs2IdlePhysics.java"
    src_file.write_text(JAVA_HELPER, encoding="utf-8")
    res = subprocess.run([javac, "-cp", cp, "-d", str(td_path), str(src_file)], capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(res.stderr)


def run_mode(jar_path: Path, mode: str, td_path: Path, java: str, cp: str) -> int:
    if not jar_path.is_file():
        print(f"ERROR: missing jar {jar_path}", file=sys.stderr)
        return 2
    with zipfile.ZipFile(jar_path, "r") as z:
        if TARGET_CLASS not in z.namelist():
            print(f"ERROR: missing {TARGET_CLASS}", file=sys.stderr)
            return 2
        cls_bytes = z.read(TARGET_CLASS)

    in_file = td_path / "in.class"
    out_file = td_path / "out.class"
    in_file.write_bytes(cls_bytes)
    cmd = [java, "-cp", f"{td_path}{os.pathsep}{cp}", "PatchVs2IdlePhysics", mode, str(in_file)]
    if mode == "apply":
        cmd.append(str(out_file))
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.stdout or r.stderr:
        print((r.stdout or r.stderr).strip())
    if r.returncode != 0:
        return r.returncode
    if mode == "apply":
        new_bytes = out_file.read_bytes()
        if new_bytes != cls_bytes:
            rewrite_jar(jar_path, TARGET_CLASS, new_bytes)
            print(f"WROTE {TARGET_CLASS} -> {jar_path}")
    return 0


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def run_self_test(jar_path: Path, td_path: Path, java: str, cp: str) -> int:
    c1, c2 = td_path / "c1.jar", td_path / "c2.jar"
    shutil.copy2(jar_path, c1)
    shutil.copy2(jar_path, c2)
    if run_mode(c1, "apply", td_path, java, cp) != 0:
        return 2
    h1 = sha256_file(c1)
    if run_mode(c1, "check", td_path, java, cp) != 0:
        return 2
    if run_mode(c1, "apply", td_path, java, cp) != 0 or sha256_file(c1) != h1:
        print("SELF_TEST FAIL: IDEM", file=sys.stderr)
        return 2
    if run_mode(c2, "apply", td_path, java, cp) != 0 or sha256_file(c2) != h1:
        print("SELF_TEST FAIL: DET", file=sys.stderr)
        return 2
    bad_jij = 0
    with zipfile.ZipFile(c1, "r") as z:
        if z.testzip() is not None:
            print("SELF_TEST FAIL: testzip", file=sys.stderr)
            return 2
        for info in z.infolist():
            if info.filename.endswith(".jar") and info.compress_type != zipfile.ZIP_STORED:
                bad_jij += 1
    if bad_jij != 0:
        print(f"SELF_TEST FAIL: BAD_JIJ={bad_jij}", file=sys.stderr)
        return 2
    neg = td_path / "neg.jar"
    with zipfile.ZipFile(neg, "w") as z:
        z.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")
    if run_mode(neg, "check", td_path, java, cp) != 2:
        print("SELF_TEST FAIL: NEG", file=sys.stderr)
        return 2
    print(f"SELF_TEST PASS: IDEM=True DET=True NEG=True testzip=None BAD_JIJ=0 sha256={h1[:16]}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    mx = ap.add_mutually_exclusive_group(required=True)
    mx.add_argument("--check", action="store_true")
    mx.add_argument("--apply", action="store_true")
    mx.add_argument("--self-test", action="store_true")
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    args = ap.parse_args()
    javac, java = find_jdk_tool("javac"), find_jdk_tool("java")
    cp = os.pathsep.join(find_asm_jars())
    with tempfile.TemporaryDirectory(prefix="vs2_idle_") as td:
        td_path = Path(td)
        compile_helper(td_path, javac, cp)
        if args.self_test:
            return run_self_test(args.jar, td_path, java, cp)
        return run_mode(args.jar, "apply" if args.apply else "check", td_path, java, cp)


if __name__ == "__main__":
    raise SystemExit(main())
