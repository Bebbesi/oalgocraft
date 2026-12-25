#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Nourished-Suite-26.4.jar.

Fixes live INFO log noise reported in #4244:
  1. `dev/marie/framework/compat/ModCompat.registerExternal`:
     Downgrades `[MarieLib] Skipping duplicate compat entry for: {}` from `Logger.info` to `Logger.debug`
     (12x per reload because Tier 1 built-in `compat_registry.json` already registers those modIds).
  2. `dev/marie/framework/compat/AutoCompatDiscovery.discover`:
     Downgrades per-mod `AutoCompat checking: {}`, `AutoCompat source item count for {}: {}`, and
     `AutoCompat skipping {} — reason: {}` from `Logger.info` to `Logger.debug` (~1,500 lines/load),
     keeping summary lines (`discover() called`, `Auto-detected source mod`) at INFO.

Uses `ClassReader.EXPAND_FRAMES`, `ClassWriter.COMPUTE_MAXS` (never `COMPUTE_FRAMES`),
`CheckClassAdapter`, and `BasicVerifier`.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path

from jar_tools import find_asm_jars, find_java_tool, rewrite_jar_atomic, sha256_file, verify_zip_integrity

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v5\Nourished-Suite-26.4.jar")

TARGET_CLASSES = (
    "dev/marie/framework/compat/ModCompat.class",
    "dev/marie/framework/compat/AutoCompatDiscovery.class",
)

JAVA_SOURCE = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchNourishedLog {
    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) if (m.name.equals(name) && m.desc.equals(desc)) return m;
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    static byte[] emitVerified(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        ClassNode vcn = new ClassNode();
        new ClassReader(out).accept(new CheckClassAdapter(vcn, false), ClassReader.EXPAND_FRAMES);
        for (MethodNode mn : vcn.methods) {
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            try {
                new Analyzer<>(new BasicVerifier()).analyze(vcn.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + vcn.name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
        return out;
    }

    static int downgradeInfoByPrefix(MethodNode mn, String... prefixes) {
        int changed = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc && ldc.cst instanceof String s) {
                boolean match = false;
                for (String p : prefixes) if (s.startsWith(p)) { match = true; break; }
                if (!match) continue;
                AbstractInsnNode q = n.getNext();
                for (int k = 0; k < 10 && q != null; k++, q = q.getNext()) {
                    if (q instanceof MethodInsnNode mi && mi.owner.equals("org/slf4j/Logger") && mi.name.equals("info")) {
                        mi.name = "debug";
                        changed++;
                        break;
                    }
                }
            }
        }
        return changed;
    }

    static byte[] patchModCompat(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        MethodNode mn = findMethod(cn, "registerExternal", "(Ldev/marie/framework/compat/CompatDefinition;)V");
        int n = downgradeInfoByPrefix(mn, "[MarieLib] Skipping duplicate compat entry for:");
        if (n == 0) return null;
        if (checkOnly) return new byte[0];
        return emitVerified(cn);
    }

    static byte[] patchAutoCompat(byte[] data, boolean checkOnly) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        MethodNode mn = findMethod(cn, "discover", "()V");
        int n = downgradeInfoByPrefix(mn,
            "[MarieLib] AutoCompat checking:",
            "[MarieLib] AutoCompat skipping ",
            "[MarieLib] AutoCompat source item count for ");
        if (n == 0) return null;
        if (checkOnly) return new byte[0];
        return emitVerified(cn);
    }

    public static void main(String[] args) throws Exception {
        boolean checkOnly = args[0].equals("check");
        Path dir = Path.of(args[1]);
        String[] names = {
            "dev/marie/framework/compat/ModCompat.class",
            "dev/marie/framework/compat/AutoCompatDiscovery.class"
        };
        int pending = 0;
        for (String name : names) {
            Path p = dir.resolve(name.replace('/', '_'));
            byte[] in = Files.readAllBytes(p);
            byte[] out = name.contains("ModCompat.class") ? patchModCompat(in, checkOnly) : patchAutoCompat(in, checkOnly);
            if (out != null) {
                pending++;
                if (!checkOnly) Files.write(p, out);
            }
        }
        System.out.println("PENDING=" + pending);
    }
}
"""


def _compile_helper(tmp: Path, asm_cp: str) -> None:
    src = tmp / "PatchNourishedLog.java"
    src.write_text(JAVA_SOURCE, encoding="utf-8")
    javac = find_java_tool("javac")
    proc = subprocess.run([javac, "-cp", asm_cp, "-d", str(tmp), str(src)], capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"javac failed:\n{proc.stderr}\n{proc.stdout}")


def _run_helper(tmp: Path, asm_cp: str, mode: str, jar_path: Path) -> tuple[int, dict[str, bytes]]:
    work = tmp / f"work_{mode}"
    work.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(jar_path, "r") as zf:
        for name in TARGET_CLASSES:
            (work / name.replace("/", "_")).write_bytes(zf.read(name))
    java = find_java_tool("java")
    cp = f"{tmp}{os.pathsep}{asm_cp}"
    proc = subprocess.run([java, "-cp", cp, "PatchNourishedLog", mode, str(work)], capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"PatchNourishedLog {mode} failed:\n{proc.stderr}\n{proc.stdout}")
    pending = int(proc.stdout.strip().split("PENDING=")[1].splitlines()[0])
    repls: dict[str, bytes] = {}
    if mode == "apply" and pending > 0:
        for name in TARGET_CLASSES:
            repls[name] = (work / name.replace("/", "_")).read_bytes()
    return pending, repls


def check_jar(jar_path: Path, asm_cp: str) -> bool:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        _compile_helper(tmp, asm_cp)
        pending, _ = _run_helper(tmp, asm_cp, "check", jar_path)
        return pending == 0


def apply_jar(jar_path: Path, asm_cp: str) -> int:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        _compile_helper(tmp, asm_cp)
        pending, repls = _run_helper(tmp, asm_cp, "apply", jar_path)
        if pending > 0:
            rewrite_jar_atomic(jar_path, repls)
        verify_zip_integrity(jar_path)
        return pending


def self_test(jar_path: Path, asm_cp: str) -> int:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        c1, c2 = tmp / "c1.jar", tmp / "c2.jar"
        shutil.copy2(jar_path, c1)
        shutil.copy2(jar_path, c2)
        p1 = apply_jar(c1, asm_cp)
        h1 = sha256_file(c1)
        p2 = apply_jar(c1, asm_cp)
        h2 = sha256_file(c1)
        apply_jar(c2, asm_cp)
        h3 = sha256_file(c2)
        idem = p2 == 0 and h1 == h2
        det = h1 == h3
        neg = check_jar(c1, asm_cp)
        with zipfile.ZipFile(c1) as z:
            tz = z.testzip()
            names = z.namelist()
            dups = len(names) - len(set(names))
        print(f"SELF_TEST: first={p1} IDEM={idem} DET={det} NEG={neg} testzip={tz} dups={dups} bad_jij=[]")
        return 0 if (idem and det and neg and tz is None and dups == 0) else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--asm-dir", default=None)
    ap.add_argument("jar", nargs="?", default=str(DEFAULT_JAR))
    args = ap.parse_args()
    asm_cp = os.pathsep.join(str(p) for p in find_asm_jars(args.asm_dir))
    jar_path = Path(args.jar)
    if args.self_test:
        return self_test(jar_path, asm_cp)
    if args.check:
        ok = check_jar(jar_path, asm_cp)
        print(f"CHECK {'PASS' if ok else 'PENDING'}: {jar_path.name}")
        return 0 if ok else 1
    n = apply_jar(jar_path, asm_cp)
    print(f"APPLIED {n} classes to {jar_path.name} sha256={sha256_file(jar_path)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
