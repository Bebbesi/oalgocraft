#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher for Fuzs-Suite-26.4.jar (Wave 4).

In MC 26.4, `GameRenderer.setSpectatedEntityPostEffect(Identifier)` and
`ShaderManager.POST_CHAIN_ID_CONVERTER` expect bare post-effect IDs (resolved under
`assets/<namespace>/post_effect/<path>.json`). NeoForge's `ClientHooks.loadEntityShader`
forwards the registered `EntitySpectatorShaderManager` identifier verbatim without
stripping `shaders/post/` or `.json`.

`MutantMonstersClient.onRegisterEntitySpectatorShaders` still registers:
- `minecraft:shaders/post/creeper.json` (2x: creeper minion, mutant creeper)
- `minecraft:shaders/post/invert.json` (2x: endersoul clone, mutant enderman)

This patcher replaces those 4 `LdcInsnNode` constants with `"creeper"` and `"invert"`
using `ClassReader.EXPAND_FRAMES`, `ClassWriter.COMPUTE_MAXS` (preserving existing stack
map frames), `CheckClassAdapter`, and `BasicVerifier`.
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
    find_asm_classpath,
    find_java_tool,
    rewrite_jar_atomic,
    sha256_file,
    verify_zip_integrity,
)

DEFAULT_JAR = Path(r"C:\oalgocraft\_release_staging\v1.0.15\mods\Fuzs-Suite-26.4.jar")
TARGET_CLASS = "fuzs/mutantmonsters/common/client/MutantMonstersClient.class"

JAVA_PATCHER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public class PatchFuzsSpectatorShaders {
    static final String METHOD_NAME = "onRegisterEntitySpectatorShaders";
    static final String METHOD_DESC =
        "(Lfuzs/puzzleslib/common/api/client/core/v1/context/EntitySpectatorShadersContext;)V";
    static final Map<String, String> REPLACEMENTS = Map.of(
        "shaders/post/creeper.json", "creeper",
        "shaders/post/invert.json", "invert"
    );
    static final Set<String> PATCHED_VALUES = Set.of("creeper", "invert");

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inFile = Path.of(args[1]);
        Path outFile = Path.of(args[2]);

        byte[] raw = Files.readAllBytes(inFile);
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
            throw new IllegalStateException("Missing method " + METHOD_NAME + METHOD_DESC);
        }

        int oldHits = 0;
        int newHits = 0;
        for (AbstractInsnNode insn = target.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof LdcInsnNode ldc && ldc.cst instanceof String s) {
                String repl = REPLACEMENTS.get(s);
                if (repl != null) {
                    oldHits++;
                    if ("apply".equals(mode)) {
                        ldc.cst = repl;
                    }
                } else if (PATCHED_VALUES.contains(s)) {
                    newHits++;
                }
            }
        }

        if (oldHits == 0 && newHits == 4) {
            System.out.println("PENDING=0");
            return;
        }
        if (oldHits != 4 || newHits != 0) {
            throw new IllegalStateException(
                "Unexpected spectator shader constants: oldHits=" + oldHits + " newHits=" + newHits);
        }

        System.out.println("PENDING=1");
        if (!"apply".equals(mode)) {
            return;
        }

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] outBytes = cw.toByteArray();

        // Structural and BasicVerifier validation.
        ClassNode vcn = new ClassNode();
        new ClassReader(outBytes).accept(new CheckClassAdapter(vcn, true), 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : vcn.methods) {
            if (METHOD_NAME.equals(mn.name) && METHOD_DESC.equals(mn.desc)) {
                analyzer.analyze(vcn.name, mn);
            }
        }
        Files.write(outFile, outBytes);
    }
}
"""


def _run_patcher(jar_path: Path, mode: str) -> tuple[int, dict[str, bytes]]:
    asm_cp = find_asm_classpath()
    javac = find_java_tool("javac")
    java = find_java_tool("java")
    with tempfile.TemporaryDirectory(prefix="fuzs_spec_pe_") as td:
        td_p = Path(td)
        src = td_p / "PatchFuzsSpectatorShaders.java"
        in_cls = td_p / "in.class"
        out_cls = td_p / "out.class"
        src.write_text(JAVA_PATCHER, encoding="utf-8")
        with zipfile.ZipFile(jar_path, "r") as zf:
            if TARGET_CLASS not in zf.namelist():
                raise RuntimeError(f"Missing {TARGET_CLASS} in {jar_path.name}")
            in_cls.write_bytes(zf.read(TARGET_CLASS))
        c_res = subprocess.run([javac, "-cp", asm_cp, str(src)], capture_output=True, text=True)
        if c_res.returncode != 0:
            raise RuntimeError(f"javac failed:\n{c_res.stdout}\n{c_res.stderr}")
        cp = f"{td_p}{os.pathsep}{asm_cp}"
        r = subprocess.run(
            [java, "-Xverify:all", "-cp", cp, "PatchFuzsSpectatorShaders", mode, str(in_cls), str(out_cls)],
            capture_output=True,
            text=True,
        )
        if r.returncode != 0:
            raise RuntimeError(f"java patcher failed:\n{r.stdout}\n{r.stderr}")
        pending = -1
        for line in r.stdout.splitlines():
            if line.startswith("PENDING="):
                pending = int(line.split("=", 1)[1].strip())
        if pending < 0:
            raise RuntimeError(f"Unexpected output: {r.stdout}")
        repl: dict[str, bytes] = {}
        if mode == "apply" and out_cls.exists():
            repl[TARGET_CLASS] = out_cls.read_bytes()
        return pending, repl


def check_jar(jar_path: Path) -> int:
    pending, _ = _run_patcher(jar_path, "check")
    if pending == 0:
        print(f"CHECK {jar_path.name}: PATCHED (0 pending)")
        return 0
    print(f"CHECK {jar_path.name}: PENDING ({pending} entries)")
    return 1


def apply_jar(jar_path: Path) -> int:
    pending, repl = _run_patcher(jar_path, "apply")
    if pending == 0 or not repl:
        print(f"APPLY {jar_path.name}: already up-to-date (0 pending)")
        return 0
    rewrite_jar_atomic(jar_path, repl)
    verify_zip_integrity(jar_path)
    print(f"APPLY {jar_path.name}: patched {len(repl)} entries (sha256={sha256_file(jar_path)})")
    return 0


def self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="fuzs_spec_st_") as td:
        td_p = Path(td)
        a = td_p / "a.jar"
        b = td_p / "b.jar"
        shutil.copy2(jar_path, a)
        shutil.copy2(jar_path, b)
        neg = check_jar(a) == 1
        assert apply_jar(a) == 0
        sha1 = sha256_file(a)
        assert check_jar(a) == 0
        assert apply_jar(a) == 0
        sha2 = sha256_file(a)
        idem = sha1 == sha2
        assert apply_jar(b) == 0
        det = sha1 == sha256_file(b)
        with zipfile.ZipFile(a, "r") as z:
            tz = z.testzip()
            ns = z.namelist()
            dups = len(ns) - len(set(ns))
            bad_jij = [
                i.filename for i in z.infolist()
                if i.filename.startswith("META-INF/jarjar/")
                and i.filename.endswith(".jar")
                and i.compress_type != zipfile.ZIP_STORED
            ]
        print(f"IDEM={idem} DET={det} NEG={neg} testzip={tz} dups={dups} bad_jij={bad_jij} sha256={sha1}")
        return 0 if (idem and det and neg and tz is None and dups == 0 and not bad_jij) else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    args = ap.parse_args()
    if args.check:
        return check_jar(args.jar)
    if args.apply:
        return apply_jar(args.jar)
    return self_test(args.jar)


if __name__ == "__main__":
    raise SystemExit(main())
