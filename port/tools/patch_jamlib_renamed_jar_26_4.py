#!/usr/bin/env python3
"""Disable JamLib renamed-jar chat warning for fused QoL-Bundle-26.4.jar (MC 26.4).

Root cause:
  `QoL-Bundle-26.4.jar` merges `rightclickharvest` and `jamlib`, leaving
  `JamLib-File-Name: rightclickharvest-neoforge-4.7.2-26.4.x.jar` in
  `META-INF/MANIFEST.MF`. On every startup, `JamLib.init()` invokes
  `JarRenamingChecker.checkJar(Class<?>)`, which compares that manifest header
  to `QoL-Bundle-26.4.jar`, records a false positive in `suspiciousJars`, and
  causes `JamLibClient.onPlayerJoin` to spam players twice per join with a
  warning claiming the mod may come from `9minecraft` / contain malware.

Fix:
  Replace the body of
  `io/github/jamalam360/jamlib/impl/JarRenamingChecker.checkJar(Ljava/lang/Class;)V`
  with a single `RETURN` instruction (clearing exception handlers and local
  variable tables). Immune to future suite re-fusions that restore
  `JamLib-File-Name` in `META-INF/MANIFEST.MF`.

Verified with CheckClassAdapter(..., true), BasicVerifier, testzip() is None,
idempotency and determinism self-tests.

Usage:
  python -B patch_jamlib_renamed_jar_26_4.py --check <jar_or_mods_dir>... [--asm-dir <path>]
  python -B patch_jamlib_renamed_jar_26_4.py --apply <jar_or_mods_dir>... [--asm-dir <path>]
  python -B patch_jamlib_renamed_jar_26_4.py --self-test <jar> [--asm-dir <path>]
"""

from __future__ import annotations

import argparse
import os
import shutil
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

TARGET_JAR = "QoL-Bundle-26.4.jar"
TARGET_ENTRY = "io/github/jamalam360/jamlib/impl/JarRenamingChecker.class"

JAVA_PATCHER = r"""
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchJamLibRenamedJar {
    private static final String OWNER = "io/github/jamalam360/jamlib/impl/JarRenamingChecker";
    private static final String METHOD_NAME = "checkJar";
    private static final String METHOD_DESC = "(Ljava/lang/Class;)V";

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path clsPath = Path.of(args[1]);
        byte[] orig = Files.readAllBytes(clsPath);
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        new ClassReader(orig).accept(cn, ClassReader.EXPAND_FRAMES);
        if (!OWNER.equals(cn.name)) {
            throw new IllegalStateException("Unexpected class: " + cn.name);
        }
        MethodNode mn = findMethod(cn, METHOD_NAME, METHOD_DESC);
        boolean already = isNoOpReturn(mn);
        if ("check".equals(mode)) {
            if (already) {
                verify(orig);
                System.out.println("ALREADY_PATCHED");
                return;
            }
            System.out.println("UNPATCHED");
            System.exit(1);
        }
        if (already) {
            verify(orig);
            System.out.println("ALREADY_PATCHED");
            return;
        }
        InsnList insns = new InsnList();
        insns.add(new InsnNode(Opcodes.RETURN));
        mn.instructions = insns;
        mn.tryCatchBlocks = new ArrayList<>();
        mn.localVariables = new ArrayList<>();
        mn.maxStack = 0;
        mn.maxLocals = 2;

        ClassWriter cw = new ClassWriter(0);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verify(out);
        Files.write(clsPath, out);
        System.out.println("PATCHED");
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) return mn;
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    private static boolean isNoOpReturn(MethodNode mn) {
        int real = 0;
        int lastOp = -1;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() >= 0) {
                real++;
                lastOp = n.getOpcode();
            }
        }
        return real == 1 && lastOp == Opcodes.RETURN;
    }

    private static void verify(byte[] bytes) throws Exception {
        ClassWriter cw = new ClassWriter(0);
        new ClassReader(bytes).accept(new CheckClassAdapter(cw, true), 0);

        ClassNode check = new ClassNode(Opcodes.ASM9);
        new ClassReader(bytes).accept(check, ClassReader.EXPAND_FRAMES);
        for (MethodNode mn : check.methods) {
            if (mn.instructions == null || mn.instructions.size() == 0) continue;
            new Analyzer<>(new BasicVerifier()).analyze(check.name, mn);
        }
    }
}
"""


def strip_manifest_digests(data: bytes) -> bytes:
    out_lines: list[bytes] = []
    skip_section = False
    for line in data.splitlines(keepends=True):
        stripped = line.strip()
        if not stripped:
            skip_section = False
            out_lines.append(line)
            continue
        if stripped.startswith(b"Name:"):
            skip_section = True
            continue
        if skip_section:
            continue
        if any(stripped.lower().startswith(p) for p in (b"sha-256-digest:", b"sha1-digest:", b"md5-digest:")):
            continue
        out_lines.append(line)
    return b"".join(out_lines)


def resolve_jars(paths: list[str]) -> list[Path]:
    found: list[Path] = []
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            cand = p / TARGET_JAR
            if cand.is_file():
                found.append(cand)
        elif p.is_file() and p.name == TARGET_JAR:
            found.append(p)
    return found


def compile_patcher(td: Path, asm_cp: str) -> Path:
    javac, _ = find_java_tools()
    src = td / "PatchJamLibRenamedJar.java"
    src.write_text(JAVA_PATCHER, encoding="utf-8")
    out = td / "out"
    out.mkdir()
    r = subprocess.run(
        [javac, "-encoding", "UTF-8", "-cp", asm_cp, "-d", str(out), str(src)],
        capture_output=True, text=True,
    )
    if r.returncode != 0:
        raise RuntimeError(f"javac failed:\n{r.stdout}\n{r.stderr}")
    return out


def rewrite_jar(jar: Path, new_cls: bytes) -> None:
    fd, tmp_name = tempfile.mkstemp(prefix=".jamlib_rename_", suffix=".jar", dir=str(jar.parent))
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        with zipfile.ZipFile(jar, "r") as zin:
            had_sig = any(is_signature_entry(info.filename) for info in zin.infolist())
            with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for info in zin.infolist():
                    if is_signature_entry(info.filename):
                        continue
                    if info.filename == TARGET_ENTRY:
                        data = new_cls
                    elif had_sig and info.filename.upper() == "META-INF/MANIFEST.MF":
                        data = strip_manifest_digests(zin.read(info.filename))
                    else:
                        data = zin.read(info.filename)
                    zi = zipfile.ZipInfo(info.filename, date_time=(1980, 1, 1, 0, 0, 0))
                    zi.compress_type = info.compress_type
                    zi.external_attr = info.external_attr
                    zout.writestr(zi, data)
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


def process_jar(jar: Path, apply: bool, asm_dir: str | None) -> int:
    asm_cp = find_asm_classpath(asm_dir)
    _, java = find_java_tools()
    with zipfile.ZipFile(jar, "r") as zf:
        if TARGET_ENTRY not in zf.namelist():
            raise RuntimeError(f"Missing {TARGET_ENTRY} in {jar.name}")
        raw_cls = zf.read(TARGET_ENTRY)

    with tempfile.TemporaryDirectory(prefix="jamlib_rename_") as td_str:
        td = Path(td_str)
        patcher_out = compile_patcher(td, asm_cp)
        cls_file = td / "JarRenamingChecker.class"
        cls_file.write_bytes(raw_cls)
        mode = "apply" if apply else "check"
        r = subprocess.run(
            [java, "-cp", f"{patcher_out}{os.pathsep}{asm_cp}", "PatchJamLibRenamedJar", mode, str(cls_file)],
            capture_output=True, text=True,
        )
        status = (r.stdout or "").strip()
        if r.returncode not in (0, 1):
            raise RuntimeError(f"PatchJamLibRenamedJar failed ({r.returncode}): {status}\n{r.stderr}")
        if not apply:
            if status == "ALREADY_PATCHED" and r.returncode == 0:
                print(f"OK {jar.name}: ALREADY_PATCHED")
                return 0
            print(f"PENDING {jar.name}: JarRenamingChecker.checkJar still active")
            return 1
        if status == "ALREADY_PATCHED":
            print(f"OK {jar.name}: ALREADY_PATCHED")
            return 0
        pre = sha256_file(jar)
        rewrite_jar(jar, cls_file.read_bytes())
        post = sha256_file(jar)
        verify_zip_integrity(jar)
        print(f"PATCHED {jar.name}: pre={pre} post={post}")
        return 0


def self_test(jar: Path, asm_dir: str | None) -> int:
    with tempfile.TemporaryDirectory(prefix="selftest_jamlib_rename_") as td:
        c1 = Path(td) / "run1.jar"
        c2 = Path(td) / "run2.jar"
        shutil.copy2(jar, c1)
        shutil.copy2(jar, c2)
        assert process_jar(c1, False, asm_dir) == 1, "Expected --check to fail on unpatched copy"
        assert process_jar(c1, True, asm_dir) == 0
        h1 = sha256_file(c1)
        assert process_jar(c1, False, asm_dir) == 0, "Expected --check to pass after apply"
        assert process_jar(c1, True, asm_dir) == 0
        assert sha256_file(c1) == h1, "Not idempotent!"
        assert process_jar(c2, True, asm_dir) == 0
        assert sha256_file(c2) == h1, "Not deterministic!"
        print(f"SELF_TEST PASS: IDEM=True DET=True sha256={h1}")
        return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Disable JamLib renamed-jar warning in QoL-Bundle-26.4.jar.")
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--self-test", action="store_true")
    ap.add_argument("--asm-dir")
    ap.add_argument("paths", nargs="+")
    args = ap.parse_args()

    jars = resolve_jars(args.paths)
    if not jars:
        print(f"No {TARGET_JAR} found in {args.paths}", file=sys.stderr)
        return 2
    if args.self_test:
        return self_test(jars[0], args.asm_dir)
    rc = 0
    for jar in jars:
        if process_jar(jar, args.apply, args.asm_dir) != 0:
            rc = 1
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
