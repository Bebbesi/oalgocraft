#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for JEI-Suite-26.4.jar.

Fixes NERV-03c (P1): `JEI-AsyncStart` kept running 2.8-3.2s past disconnect /
`Stopping!` because `PluginCaller.callOnPlugins` checks
`OalgoJeiAsyncStart.isAborted()` only between plugins, not inside
`RecipeManagerInternal.addRecipes(...)`'s loop over recipes.
  - Inserts `if (OalgoJeiAsyncStart.isAborted()) return;` at the entry of
    `RecipeManagerInternal.addRecipes` and on every iteration immediately before
    `addRecipe(...)`.
  - Returning early skips `recipeTypeData.addRecipes(...)` and leaves caches
    untouched (atomic abort); `OalgoJeiAsyncStart.isAborted()` returns `false`
    immediately on non-async threads (`THREAD_SEQ.get() == null`).

Uses OW2 ASM 9.x `ClassReader.EXPAND_FRAMES` + `ClassWriter(0)` (no COMPUTE_FRAMES,
no COMPUTE_MAXS), `CheckClassAdapter`, `BasicVerifier`, deterministic ZIP entries,
and atomic JAR replacement.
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
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
)

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v5\JEI-Suite-26.4.jar")
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

TARGET_CLASSES = (
    "mezz/jei/library/recipes/RecipeManagerInternal.class",
)

JAVA_PATCHER = r"""
import java.io.*;
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchJeiAsyncCancelLoop {
    static final String MARKER = "oalgo$JeiAddRecipesAbortGuard";
    static final String CLS = "mezz/jei/library/recipes/RecipeManagerInternal";
    static final String HELPER = "mezz/jei/library/startup/OalgoJeiAsyncStart";
    static final String METHOD = "addRecipes";
    static final String DESC =
        "(Lmezz/jei/api/recipe/types/IRecipeType;Ljava/util/List;Lnet/minecraft/util/context/ContextMap;)V";
    static final String[] TARGETS = { CLS + ".class" };

    static boolean hasMarker(ClassNode cn) {
        for (FieldNode f : cn.fields) {
            if (MARKER.equals(f.name) && "Z".equals(f.desc)) return true;
        }
        return false;
    }

    static void addMarker(ClassNode cn) {
        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
            MARKER, "Z", null, Boolean.TRUE));
    }

    static MethodNode reqMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) return m;
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    static int countAbortCalls(MethodNode mn) {
        int c = 0;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && HELPER.equals(mi.owner)
                    && "isAborted".equals(mi.name)
                    && "()Z".equals(mi.desc)) {
                c++;
            }
        }
        return c;
    }

    static void verifyClass(byte[] bytes, String name) throws Exception {
        ClassReader cr = new ClassReader(bytes);
        CheckClassAdapter cca = new CheckClassAdapter(new ClassWriter(0), true);
        cr.accept(cca, 0);

        ClassNode check = new ClassNode();
        new ClassReader(bytes).accept(check, 0);
        for (MethodNode mn : check.methods) {
            if (mn.instructions == null || mn.instructions.size() == 0) continue;
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            try {
                analyzer.analyze(check.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException(
                    "BasicVerifier failed in " + name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
    }

    static AbstractInsnNode prevReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n == null ? null : n.getPrevious();
        while (cur != null && cur.getOpcode() < 0) cur = cur.getPrevious();
        return cur;
    }

    static byte[] patchClass(String rel, byte[] raw) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);
        MethodNode mn = reqMethod(cn, METHOD, DESC);
        int existing = countAbortCalls(mn);
        if (hasMarker(cn)) {
            if (existing == 2) return null;
            throw new IllegalStateException("Marker present but abort call count=" + existing + " in " + rel);
        }
        if (existing != 0) {
            throw new IllegalStateException("Unexpected pre-existing isAborted calls=" + existing + " in " + rel);
        }

        // 1. Locate `astore 9` immediately preceding `aload 0; aload 5; aload 9; aload 6; aload 3; invokevirtual addRecipe`
        AbstractInsnNode loopTarget = null;
        for (AbstractInsnNode n : mn.instructions.toArray()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && CLS.equals(mi.owner)
                    && "addRecipe".equals(mi.name)) {
                AbstractInsnNode p1 = prevReal(n);  // aload 3
                AbstractInsnNode p2 = prevReal(p1); // aload 6
                AbstractInsnNode p3 = prevReal(p2); // aload 9
                AbstractInsnNode p4 = prevReal(p3); // aload 5
                AbstractInsnNode p5 = prevReal(p4); // aload 0
                AbstractInsnNode p6 = prevReal(p5); // astore 9
                if (p6 instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE && vi.var == 9
                        && p5 instanceof VarInsnNode v0 && v0.getOpcode() == Opcodes.ALOAD && v0.var == 0) {
                    loopTarget = p6;
                    break;
                }
            }
        }
        if (loopTarget == null) {
            throw new IllegalStateException("Could not locate addRecipe loop site in " + CLS + "." + METHOD);
        }

        // Insert loop abort check after `astore 9`
        InsnList loopGuard = new InsnList();
        LabelNode lItemOk = new LabelNode();
        loopGuard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "isAborted", "()Z", false));
        loopGuard.add(new JumpInsnNode(Opcodes.IFEQ, lItemOk));
        loopGuard.add(new InsnNode(Opcodes.RETURN));
        loopGuard.add(lItemOk);
        loopGuard.add(new FrameNode(Opcodes.F_NEW, 10, new Object[] {
            CLS,
            "mezz/jei/api/recipe/types/IRecipeType",
            "java/util/List",
            "net/minecraft/util/context/ContextMap",
            "mezz/jei/library/recipes/collect/RecipeTypeData",
            "mezz/jei/api/recipe/category/IRecipeCategory",
            "java/util/Set",
            "java/util/List",
            "java/util/Iterator",
            "java/lang/Object"
        }, 0, new Object[0]));
        mn.instructions.insert(loopTarget, loopGuard);

        // 2. Insert entry abort check at start of method
        InsnList entryGuard = new InsnList();
        LabelNode lEntryOk = new LabelNode();
        entryGuard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, HELPER, "isAborted", "()Z", false));
        entryGuard.add(new JumpInsnNode(Opcodes.IFEQ, lEntryOk));
        entryGuard.add(new InsnNode(Opcodes.RETURN));
        entryGuard.add(lEntryOk);
        entryGuard.add(new FrameNode(Opcodes.F_NEW, 4, new Object[] {
            CLS,
            "mezz/jei/api/recipe/types/IRecipeType",
            "java/util/List",
            "net/minecraft/util/context/ContextMap"
        }, 0, new Object[0]));
        mn.instructions.insert(entryGuard);

        if (mn.maxStack < 1) mn.maxStack = 1;
        addMarker(cn);

        ClassWriter cw = new ClassWriter(0);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClass(out, rel);
        return out;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inDir = Path.of(args[1]);
        Path outDir = Path.of(args[2]);
        if ("check".equals(mode)) {
            int ok = 0;
            for (String rel : TARGETS) {
                Path p = inDir.resolve(rel);
                if (!Files.exists(p)) throw new IllegalStateException("Missing class entry: " + rel);
                ClassNode cn = new ClassNode();
                new ClassReader(Files.readAllBytes(p)).accept(cn, ClassReader.EXPAND_FRAMES);
                MethodNode mn = reqMethod(cn, METHOD, DESC);
                if (hasMarker(cn) && countAbortCalls(mn) == 2) ok++;
            }
            if (ok == TARGETS.length) {
                System.out.println("CHECK_OK " + ok + "/" + TARGETS.length);
            } else {
                System.out.println("CHECK_PENDING " + ok + "/" + TARGETS.length);
                System.exit(1);
            }
            return;
        }
        int modified = 0;
        for (String rel : TARGETS) {
            Path p = inDir.resolve(rel);
            if (!Files.exists(p)) throw new IllegalStateException("Missing class entry: " + rel);
            byte[] out = patchClass(rel, Files.readAllBytes(p));
            if (out != null) {
                Path dest = outDir.resolve(rel);
                Files.createDirectories(dest.getParent());
                Files.write(dest, out);
                modified++;
            }
        }
        System.out.println("PATCHED=" + modified);
    }
}
"""


def _run_java_helper(
    mode: str, in_dir: Path, out_dir: Path, wd: Path, asm_dir: str | None = None
) -> subprocess.CompletedProcess[str]:
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath(asm_dir)
    src = wd / "PatchJeiAsyncCancelLoop.java"
    src.write_text(JAVA_PATCHER, encoding="utf-8")
    cp = f"{wd};{asm_cp}" if sys.platform == "win32" else f"{wd}:{asm_cp}"
    subprocess.run([javac, "-cp", asm_cp, "-d", str(wd), str(src)], check=True)
    return subprocess.run(
        [java, "-cp", cp, "PatchJeiAsyncCancelLoop", mode, str(in_dir), str(out_dir)],
        capture_output=True,
        text=True,
    )


def _extract_targets(jar_path: Path, in_dir: Path) -> None:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for rel in TARGET_CLASSES:
            if rel not in names:
                raise RuntimeError(f"Missing target class {rel} in {jar_path}")
            dest = in_dir / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(zf.read(rel))


def _rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_suffix(jar_path.suffix + ".tmp")
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
        ) as zout:
            seen: set[str] = set()
            for zi in zin.infolist():
                if zi.filename in seen or is_signature_entry(zi.filename):
                    continue
                seen.add(zi.filename)
                if zi.filename in replacements:
                    data = replacements[zi.filename]
                    dt = FIXED_ZIP_TIME
                    ctype = zipfile.ZIP_DEFLATED
                else:
                    data = zin.read(zi.filename)
                    dt = zi.date_time
                    ctype = zi.compress_type
                out_zi = zipfile.ZipInfo(zi.filename, date_time=dt)
                out_zi.compress_type = zipfile.ZIP_STORED if zi.is_dir() else ctype
                out_zi.external_attr = zi.external_attr
                out_zi.create_system = zi.create_system
                out_zi.comment = zi.comment
                out_zi.extra = b""
                zout.writestr(out_zi, data, compress_type=out_zi.compress_type)
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    finally:
        tmp_path.unlink(missing_ok=True)


def check_jar(jar_path: Path, asm_dir: str | None = None) -> tuple[bool, str]:
    with tempfile.TemporaryDirectory(prefix="jei_cancel_chk_") as td:
        wd = Path(td)
        in_dir = wd / "in"
        out_dir = wd / "out"
        in_dir.mkdir()
        out_dir.mkdir()
        _extract_targets(jar_path, in_dir)
        res = _run_java_helper("check", in_dir, out_dir, wd, asm_dir)
        msg = (res.stdout + res.stderr).strip()
        return res.returncode == 0, msg


def apply_jar(jar_path: Path, asm_dir: str | None = None) -> tuple[str, str]:
    with tempfile.TemporaryDirectory(prefix="jei_cancel_app_") as td:
        wd = Path(td)
        in_dir = wd / "in"
        out_dir = wd / "out"
        in_dir.mkdir()
        out_dir.mkdir()
        _extract_targets(jar_path, in_dir)
        res = _run_java_helper("apply", in_dir, out_dir, wd, asm_dir)
        msg = (res.stdout + res.stderr).strip()
        if res.returncode != 0:
            raise RuntimeError(f"ASM patch failed (rc={res.returncode}): {msg}")
        replacements: dict[str, bytes] = {}
        for rel in TARGET_CLASSES:
            p = out_dir / rel
            if p.exists():
                replacements[rel] = p.read_bytes()
        if not replacements:
            return "ALREADY_PATCHED", msg
        _rewrite_jar(jar_path, replacements)
        return "PATCHED", f"classes={len(replacements)} {msg}"


def self_test(jar_path: Path, asm_dir: str | None = None) -> None:
    with tempfile.TemporaryDirectory(prefix="jei_cancel_st_") as td:
        wd = Path(td)
        a = wd / "a.jar"
        b = wd / "b.jar"
        shutil.copy2(jar_path, a)
        shutil.copy2(jar_path, b)
        r1, m1 = apply_jar(a, asm_dir)
        h1 = sha256_file(a)
        r1_idem, _ = apply_jar(a, asm_dir)
        h1_idem = sha256_file(a)
        idem = (r1_idem == "ALREADY_PATCHED") and (h1 == h1_idem)
        apply_jar(b, asm_dir)
        h2 = sha256_file(b)
        det = h1 == h2
        ok, cm = check_jar(a, asm_dir)
        verify_zip_integrity(a)
        with zipfile.ZipFile(a, "r") as zf:
            dups = len(zf.namelist()) - len(set(zf.namelist()))
            bad_jij = [
                zi.filename for zi in zf.infolist()
                if zi.filename.endswith(".jar") and zi.compress_type != zipfile.ZIP_STORED
            ]
        neg = wd / "neg.jar"
        with zipfile.ZipFile(neg, "w") as zf:
            zf.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")
        neg_ok = False
        try:
            check_jar(neg, asm_dir)
        except RuntimeError:
            neg_ok = True
        print(
            f"SELF_TEST r1={r1} ({m1}) check={ok} ({cm}) "
            f"IDEM={idem} DET={det} NEG={neg_ok} testzip=None dups={dups} bad_jij={bad_jij} sha256={h1[:12]}"
        )
        if not (idem and det and neg_ok and ok and dups == 0 and not bad_jij):
            sys.exit(1)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    ap.add_argument("--asm-dir", default=None, help="Optional directory containing OW2 ASM jars")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if not args.jar.exists():
        print(f"ERROR: JAR not found: {args.jar}", file=sys.stderr)
        return 2
    if args.self_test:
        self_test(args.jar, args.asm_dir)
        return 0
    if args.check:
        ok, msg = check_jar(args.jar, args.asm_dir)
        print(f"CHECK {msg}")
        return 0 if ok else 1
    st, msg = apply_jar(args.jar, args.asm_dir)
    print(f"APPLY {args.jar.name}: {st} ({msg}) sha256={sha256_file(args.jar)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
