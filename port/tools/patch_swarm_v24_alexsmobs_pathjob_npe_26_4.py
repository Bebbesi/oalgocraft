#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for AlexsMobs-Suite-26.4.jar (Citadel pathfinding NPE).

Fixes (#3850 / TECH_LAB 7x NPE):
  - `com/github/alexthe666/alexsmobs/citadel/server/entity/pathfinding/raycoms/pathjobs/AbstractPathJob.isPassableBB`:
    `getXZFacing(pos, parent)` can return `null`, which immediately threw NPE at `facingDir.getClockWise()`
    (line 1366/1369). Adds `if (facingDir == null) return false;` matching `AlexsCaves-Suite`'s citadel copy.

Uses `ClassReader.EXPAND_FRAMES`, `ClassWriter.COMPUTE_MAXS`, explicit `F_NEW` frames
(never `COMPUTE_FRAMES`), `CheckClassAdapter`, and `BasicVerifier`.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import find_asm_jars, find_java_tool, rewrite_jar_atomic, sha256_file, verify_zip_integrity

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v4\AlexsMobs-Suite-26.4.jar")
TARGET_CLASS = "com/github/alexthe666/alexsmobs/citadel/server/entity/pathfinding/raycoms/pathjobs/AbstractPathJob.class"

JAVA_SOURCE = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchAlexsMobsPathJobNpe {
    static final String CLS = "com/github/alexthe666/alexsmobs/citadel/server/entity/pathfinding/raycoms/pathjobs/AbstractPathJob";
    static final String DESC = "(Lnet/minecraft/core/BlockPos;Lnet/minecraft/core/BlockPos;Lcom/github/alexthe666/alexsmobs/citadel/server/entity/pathfinding/raycoms/MNode;)Z";

    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        n = n.getNext();
        while (n instanceof LineNumberNode || n instanceof LabelNode || n instanceof FrameNode) n = n.getNext();
        return n;
    }

    public static void main(String[] args) throws Exception {
        boolean checkOnly = args[0].equals("check");
        Path work = Path.of(args[1]);
        byte[] data = Files.readAllBytes(work.resolve("in_0.class"));
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);

        MethodNode mn = null;
        for (MethodNode m : cn.methods) {
            if (m.name.equals("isPassableBB") && m.desc.equals(DESC)) { mn = m; break; }
        }
        if (mn == null) throw new IllegalStateException("Missing AbstractPathJob.isPassableBB");

        AbstractInsnNode storeFacing = null;
        LabelNode retFalseLabel = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi && mi.owner.equals(CLS) && mi.name.equals("getXZFacing")) {
                AbstractInsnNode st = nextReal(mi);
                if (st instanceof VarInsnNode v && v.getOpcode() == Opcodes.ASTORE && v.var == 4) {
                    storeFacing = st;
                    AbstractInsnNode nx = nextReal(st);
                    if (nx instanceof VarInsnNode vn && vn.getOpcode() == Opcodes.ALOAD && vn.var == 4
                        && nextReal(nx) instanceof JumpInsnNode jn && jn.getOpcode() == Opcodes.IFNULL) {
                        System.out.println("RESULT pending=0 already=1");
                        return;
                    }
                    // Wait: pattern is ALOAD 4; GETSTATIC DOWN; IF_ACMPEQ L2
                    AbstractInsnNode a1 = nextReal(st);
                    if (a1 instanceof VarInsnNode va && va.getOpcode() == Opcodes.ALOAD && va.var == 4) {
                        AbstractInsnNode a2 = nextReal(a1);
                        if (a2 instanceof FieldInsnNode fi && fi.name.equals("DOWN")) {
                            AbstractInsnNode a3 = nextReal(a2);
                            if (a3 instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IF_ACMPEQ) {
                                retFalseLabel = j.label;
                                break;
                            }
                        }
                    }
                }
            }
        }
        if (storeFacing == null || retFalseLabel == null) {
            throw new IllegalStateException("Could not match getXZFacing / DOWN branch in isPassableBB");
        }
        if (!checkOnly) {
            InsnList guard = new InsnList();
            guard.add(new VarInsnNode(Opcodes.ALOAD, 4));
            guard.add(new JumpInsnNode(Opcodes.IFNULL, retFalseLabel));
            mn.instructions.insert(storeFacing, guard);
            // Frame at retFalseLabel already has [this, BlockPos, BlockPos, MNode, Direction] (null is assignable to Direction)
            ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            cn.accept(cw);
            byte[] out = cw.toByteArray();
            ClassNode vcn = new ClassNode();
            new ClassReader(out).accept(new CheckClassAdapter(vcn, false), ClassReader.EXPAND_FRAMES);
            for (MethodNode m : vcn.methods) {
                if ((m.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
                new Analyzer<>(new BasicVerifier()).analyze(vcn.name, m);
            }
            Files.write(work.resolve("out_0.class"), out);
        }
        System.out.println("RESULT pending=1 already=0");
    }
}
"""


def run_asm(jar_path: Path, check_only: bool) -> tuple[int, dict[str, bytes]]:
    asm_jars = find_asm_jars()
    asm_cp = ";".join(str(p) for p in asm_jars)
    javac = find_java_tool("javac")
    java = find_java_tool("java")
    with tempfile.TemporaryDirectory(prefix="am_pj_") as td:
        work = Path(td)
        src = work / "PatchAlexsMobsPathJobNpe.java"
        src.write_text(JAVA_SOURCE, encoding="utf-8")
        r = subprocess.run([str(javac), "-cp", asm_cp, "-d", str(work), str(src)], capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"javac failed:\n{r.stderr}\n{r.stdout}")
        with zipfile.ZipFile(jar_path, "r") as zf:
            if TARGET_CLASS not in zf.namelist():
                raise RuntimeError(f"PRECONDITION_MISMATCH: missing {TARGET_CLASS} in {jar_path}")
            (work / "in_0.class").write_bytes(zf.read(TARGET_CLASS))
        mode = "check" if check_only else "apply"
        r = subprocess.run([str(java), "-cp", f"{work};{asm_cp}", "PatchAlexsMobsPathJobNpe", mode, str(work)], capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"PatchAlexsMobsPathJobNpe failed:\n{r.stderr}\n{r.stdout}")
        line = [ln for ln in r.stdout.splitlines() if ln.startswith("RESULT ")][-1]
        pending = int(dict(tok.split("=") for tok in line.split()[1:])["pending"])
        replacements = {TARGET_CLASS: (work / "out_0.class").read_bytes()} if (not check_only and (work / "out_0.class").exists()) else {}
        return pending, replacements


def check_jar(jar_path: Path) -> int:
    pending, _ = run_asm(jar_path, check_only=True)
    print(f"{'PATCHED' if pending == 0 else 'UNPATCHED'} {jar_path.name} (pending={pending})")
    return 0 if pending == 0 else 1


def apply_jar(jar_path: Path) -> int:
    _, replacements = run_asm(jar_path, check_only=False)
    if not replacements:
        print(f"ALREADY_PATCHED {jar_path.name}")
        return 0
    rewrite_jar_atomic(jar_path, replacements)
    verify_zip_integrity(jar_path)
    print(f"APPLIED {jar_path.name} (patched={len(replacements)}, sha256={sha256_file(jar_path)})")
    return 0


def self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="am_pj_st_") as td:
        tdir = Path(td)
        a, b, c = tdir / "a.jar", tdir / "b.jar", tdir / "neg.jar"
        shutil.copy2(jar_path, a)
        shutil.copy2(jar_path, b)
        rc1, chk, h1 = apply_jar(a), check_jar(a), sha256_file(a)
        rc2, h2 = apply_jar(a), sha256_file(a)
        apply_jar(b)
        hb = sha256_file(b)
        idem = (rc1 == 0 and rc2 == 0 and chk == 0 and h1 == h2)
        det = (h1 == hb)
        neg = False
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(c, "w") as zout:
            for info in zin.infolist():
                if info.filename != TARGET_CLASS:
                    zout.writestr(info, zin.read(info.filename))
        try:
            check_jar(c)
        except RuntimeError as e:
            neg = "PRECONDITION_MISMATCH" in str(e)
        with zipfile.ZipFile(a, "r") as zf:
            tz = zf.testzip()
        print(f"SELF_TEST IDEM={idem} DET={det} NEG={neg} testzip={tz} sha256={h1}")
        return 0 if (idem and det and neg and tz is None) else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    ap.add_argument("jar", nargs="?", type=Path, default=DEFAULT_JAR)
    args = ap.parse_args()
    if args.check:
        return check_jar(args.jar)
    if args.apply:
        return apply_jar(args.jar)
    return self_test(args.jar)


if __name__ == "__main__":
    sys.exit(main())
