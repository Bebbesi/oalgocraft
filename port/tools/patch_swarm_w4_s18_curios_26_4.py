#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Curios-Suite-26.4.jar (Wave 4 Slice 18).

Fixes 1 proven silent MC 26.4 Mixin regression in `Curios-Suite-26.4.jar`:
  1. `artifacts/mixin/item/ItemStackMixin.addAttributeTooltips`:
     Its `@Inject` targeted `method = "addDetailsToTooltip"` with `require = 0` at
     `@At(value = "INVOKE", target = "Lnet/minecraft/world/item/ItemStack;addAttributeTooltips(...)V", shift = AFTER)`.
     In MC 26.4, `ItemStack.addDetailsToTooltip` no longer calls `addAttributeTooltips` — the
     call moved to `ItemStack.addDetailsToTooltipComponents` (same 5 parameter types), so
     Mixin silently skipped this injection and Artifacts attribute tooltips never rendered.
     Fix: retarget `method` to `addDetailsToTooltipComponents` and raise `require` to `1`.

Uses `ClassReader.EXPAND_FRAMES`, `ClassWriter.COMPUTE_MAXS` (no automatic frame recomputation),
`CheckClassAdapter`, and `BasicVerifier`.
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
    find_asm_jars,
    find_java_tool,
    rewrite_jar_atomic,
    sha256_file,
    verify_zip_integrity,
)

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v5\Curios-Suite-26.4.jar")

TARGET_CLASSES = (
    "artifacts/mixin/item/ItemStackMixin.class",
)

JAVA_SOURCE = r"""
import java.io.PrintWriter;
import java.io.StringWriter;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public class PatchCuriosW4 {
    static final String OLD_METHOD = "addDetailsToTooltip";
    static final String NEW_METHOD = "addDetailsToTooltipComponents";

    static byte[] writeAndVerify(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        StringWriter sw = new StringWriter();
        CheckClassAdapter.verify(new ClassReader(out), false, new PrintWriter(sw));
        ClassNode vn = new ClassNode();
        new ClassReader(out).accept(vn, ClassReader.EXPAND_FRAMES);
        for (MethodNode m : vn.methods) {
            if ((m.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            new Analyzer<>(new BasicVerifier()).analyze(vn.name, m);
        }
        return out;
    }

    public static void main(String[] args) throws Exception {
        Path work = Path.of(args[0]);
        boolean checkOnly = Boolean.parseBoolean(args[1]);
        Path p = work.resolve("artifacts/mixin/item/ItemStackMixin.class");
        byte[] in = Files.readAllBytes(p);
        ClassNode cn = new ClassNode();
        new ClassReader(in).accept(cn, ClassReader.EXPAND_FRAMES);

        MethodNode target = null;
        for (MethodNode m : cn.methods) {
            if (m.name.equals("addAttributeTooltips")) {
                target = m;
                break;
            }
        }
        if (target == null || target.visibleAnnotations == null) {
            throw new IllegalStateException("Missing addAttributeTooltips or annotations");
        }
        AnnotationNode inject = null;
        for (AnnotationNode an : target.visibleAnnotations) {
            if ("Lorg/spongepowered/asm/mixin/injection/Inject;".equals(an.desc)) {
                inject = an;
                break;
            }
        }
        if (inject == null || inject.values == null) {
            throw new IllegalStateException("Missing @Inject on addAttributeTooltips");
        }

        int mIdx = -1, rIdx = -1;
        for (int i = 0; i < inject.values.size(); i += 2) {
            String k = (String) inject.values.get(i);
            if ("method".equals(k)) mIdx = i + 1;
            if ("require".equals(k)) rIdx = i + 1;
        }
        if (mIdx < 0) throw new IllegalStateException("@Inject missing method list");
        @SuppressWarnings("unchecked")
        List<String> methods = (List<String>) inject.values.get(mIdx);
        Integer req = rIdx >= 0 ? (Integer) inject.values.get(rIdx) : null;

        if (methods.size() == 1 && NEW_METHOD.equals(methods.get(0)) && Integer.valueOf(1).equals(req)) {
            System.out.println("ALREADY_PATCHED " + cn.name + ".addAttributeTooltips");
            return;
        }
        if (methods.size() != 1 || !OLD_METHOD.equals(methods.get(0))) {
            throw new IllegalStateException("Unexpected @Inject method list: " + methods);
        }
        if (checkOnly) {
            System.out.println("PENDING " + cn.name + ".addAttributeTooltips (" + methods + " require=" + req + ")");
            System.exit(1);
        }
        methods.set(0, NEW_METHOD);
        if (rIdx >= 0) {
            inject.values.set(rIdx, Integer.valueOf(1));
        } else {
            inject.values.add("require");
            inject.values.add(Integer.valueOf(1));
        }
        Files.write(p, writeAndVerify(cn));
        System.out.println("PATCHED " + cn.name + ".addAttributeTooltips -> " + NEW_METHOD + " require=1");
    }
}
"""


def run_asm(jar_path: Path, check_only: bool) -> tuple[int, dict[str, bytes]]:
    asm_jars = find_asm_jars()
    cp_sep = ";" if sys.platform == "win32" else ":"
    cp = cp_sep.join(str(p) for p in asm_jars)
    javac = find_java_tool("javac")
    java = find_java_tool("java")
    with tempfile.TemporaryDirectory(prefix="w4_s18_cu_") as tmp:
        tdir = Path(tmp)
        src = tdir / "PatchCuriosW4.java"
        src.write_text(JAVA_SOURCE, encoding="utf-8")
        subprocess.run([javac, "-cp", cp, str(src)], check=True)
        work = tdir / "work"
        with zipfile.ZipFile(jar_path, "r") as zin:
            for rel in TARGET_CLASSES:
                dst = work / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(zin.read(rel))
        res = subprocess.run(
            [java, "-cp", cp + cp_sep + str(tdir), "PatchCuriosW4", str(work), str(check_only).lower()],
            capture_output=True,
            text=True,
        )
        if res.stdout:
            print(res.stdout, end="")
        if res.stderr:
            print(res.stderr, end="", file=sys.stderr)
        if check_only:
            return res.returncode, {}
        if res.returncode != 0:
            raise RuntimeError(f"PatchCuriosW4 failed rc={res.returncode}")
        return 0, {rel: (work / rel).read_bytes() for rel in TARGET_CLASSES}


def apply_jar(jar_path: Path) -> None:
    rc, _ = run_asm(jar_path, True)
    if rc == 0:
        print(f"UP_TO_DATE {jar_path}")
        return
    _, replacements = run_asm(jar_path, False)
    rewrite_jar_atomic(jar_path, replacements)
    verify_zip_integrity(jar_path)
    rc2, _ = run_asm(jar_path, True)
    if rc2 != 0:
        raise RuntimeError(f"Post-apply check failed rc={rc2}")
    print(f"APPLIED_OK {jar_path} size={jar_path.stat().st_size} sha256={sha256_file(jar_path)}")


def self_test(jar_path: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="w4_s18_cu_st_") as tmp:
        c1 = Path(tmp) / "a.jar"
        c2 = Path(tmp) / "b.jar"
        shutil.copy2(jar_path, c1)
        rc_pre, _ = run_asm(c1, True)
        apply_jar(c1)
        s1 = sha256_file(c1)
        rc_post, _ = run_asm(c1, True)
        apply_jar(c1)
        s1b = sha256_file(c1)
        idem = (rc_post == 0 and s1 == s1b)

        shutil.copy2(jar_path, c2)
        apply_jar(c2)
        s2 = sha256_file(c2)
        det = (s1 == s2)

        neg_jar = Path(tmp) / "neg.jar"
        shutil.copy2(c1, neg_jar)
        rewrite_jar_atomic(neg_jar, {TARGET_CLASSES[0]: b"\x00\x01\x02\x03"})
        rc_neg, _ = run_asm(neg_jar, True)
        neg = rc_neg != 0
        print(f"SELF_TEST pre_rc={rc_pre} post_rc={rc_post} IDEM={idem} DET={det} NEG={neg} sha={s1[:16]}")
        if not (idem and det and neg):
            sys.exit(1)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("jar", nargs="?", type=Path, default=DEFAULT_JAR)
    grp = ap.add_mutually_exclusive_group(required=True)
    grp.add_argument("--check", action="store_true")
    grp.add_argument("--apply", action="store_true")
    grp.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.check:
        rc, _ = run_asm(args.jar, True)
        sys.exit(rc)
    if args.apply:
        apply_jar(args.jar)
    if args.self_test:
        self_test(args.jar)


if __name__ == "__main__":
    main()
