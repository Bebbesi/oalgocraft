#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for lootr-neoforge-26.4-1.26.43.126.jar.

Fixes (#3850 / asus-rog 78x + kay 20x ERROR spam):
  - `noobanidus/mods/lootr/common/data/DataStorage.getDataStorage()`:
    Downgrades `LootrAPI.LOG.error("MinecraftServer is null at this stage; Lootr cannot fetch data storage.")`
    to `Logger.debug(...)`. On multiplayer client sessions `LootrAPI.getServer()` is legitimately null,
    so returning `null` stays 100% identical while eliminating ERROR spam across clients.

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

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\missing-mods-staged\lootr-neoforge-26.4-1.26.43.126.jar")
TARGET_CLASS = "noobanidus/mods/lootr/common/data/DataStorage.class"

JAVA_SOURCE = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchLootrClientLog {
    static final String MSG = "MinecraftServer is null at this stage; Lootr cannot fetch data storage.";

    public static void main(String[] args) throws Exception {
        boolean checkOnly = args[0].equals("check");
        Path work = Path.of(args[1]);
        byte[] data = Files.readAllBytes(work.resolve("in_0.class"));
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);

        MethodNode mn = null;
        for (MethodNode m : cn.methods) {
            if (m.name.equals("getDataStorage") && m.desc.equals("()Lnet/minecraft/world/level/storage/SavedDataStorage;")) {
                mn = m; break;
            }
        }
        if (mn == null) throw new IllegalStateException("Missing DataStorage.getDataStorage");

        int pending = 0;
        boolean sawMsg = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode l && MSG.equals(l.cst)) {
                sawMsg = true;
                AbstractInsnNode nx = n.getNext();
                while (nx instanceof LineNumberNode || nx instanceof LabelNode) nx = nx.getNext();
                if (nx instanceof MethodInsnNode mi && mi.owner.equals("org/slf4j/Logger")
                    && mi.desc.equals("(Ljava/lang/String;)V")) {
                    if (mi.name.equals("error")) {
                        pending = 1;
                        if (!checkOnly) mi.name = "debug";
                    } else if (mi.name.equals("debug")) {
                        System.out.println("RESULT pending=0 already=1");
                        return;
                    }
                }
            }
        }
        if (!sawMsg || pending == 0) throw new IllegalStateException("Pattern mismatch in DataStorage.getDataStorage");
        if (!checkOnly) {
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
    with tempfile.TemporaryDirectory(prefix="lootr_log_") as td:
        work = Path(td)
        src = work / "PatchLootrClientLog.java"
        src.write_text(JAVA_SOURCE, encoding="utf-8")
        r = subprocess.run([str(javac), "-cp", asm_cp, "-d", str(work), str(src)], capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"javac failed:\n{r.stderr}\n{r.stdout}")
        with zipfile.ZipFile(jar_path, "r") as zf:
            if TARGET_CLASS not in zf.namelist():
                raise RuntimeError(f"PRECONDITION_MISMATCH: missing {TARGET_CLASS} in {jar_path}")
            (work / "in_0.class").write_bytes(zf.read(TARGET_CLASS))
        mode = "check" if check_only else "apply"
        r = subprocess.run([str(java), "-cp", f"{work};{asm_cp}", "PatchLootrClientLog", mode, str(work)], capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"PatchLootrClientLog failed:\n{r.stderr}\n{r.stdout}")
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
    with tempfile.TemporaryDirectory(prefix="lootr_st_") as td:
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
