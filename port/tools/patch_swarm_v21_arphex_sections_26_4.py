#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for arphex-26.4.jar
ExtraCreativeSectionsMixin MC 26.4 showTab target fix.

Fixes ArPhEx section headers ("Primary Weapons", "Materials", "Blocks", etc.)
bleeding onto unrelated Creative Mode tabs (e.g. Bloxy's Structures) when
switching tabs/pages in MC 26.4.

Root cause:
In MC 26.4, CreativeModeInventoryScreen switches tabs via showTab(CreativeModeTab),
while selectTab(CreativeModeTab) is only used by programmatic tab-bar selection.
net.arphex.mixin.ExtraCreativeSectionsMixin still targets @Inject(method="selectTab")
on extraTriggersSelectTab and extraTriggersApplySelectedTab, leaving
extraTriggersTab and extraTriggersHeaders stale whenever the player clicks
another tab or switches pages.

Fix (ClassWriter.COMPUTE_MAXS only, preserving existing StackMapTable frames):
- Rewrites @Inject(method = {"selectTab"}) -> @Inject(method = {"showTab"}) on
  extraTriggersSelectTab and extraTriggersApplySelectedTab in
  net/arphex/mixin/ExtraCreativeSectionsMixin.class.

Strict bytecode/annotation precondition guards return exit code 2 on mismatch.
Deterministic ZIP timestamps (1980-01-01 00:00:00) and sorted entries.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import zipfile

ZIP_DT = (1980, 1, 1, 0, 0, 0)

TARGET_CLASSES = (
    "net/arphex/mixin/ExtraCreativeSectionsMixin.class",
)

JAVA_PATCHER_SRC = r'''
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import java.nio.file.*;
import java.util.*;

public final class V21ArphexSectionsPatcher {
    static final int RC_OK = 0;
    static final int RC_NEEDS_PATCH = 1;
    static final int RC_PRECOND_FAIL = 2;

    static final String REL = "net/arphex/mixin/ExtraCreativeSectionsMixin.class";
    static final String INJECT_DESC = "Lorg/spongepowered/asm/mixin/injection/Inject;";
    static final String METHOD_DESC = "(Lnet/minecraft/world/item/CreativeModeTab;Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfo;)V";

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            System.err.println("Usage: V21ArphexSectionsPatcher <check|apply> <inDir> <outDir>");
            System.exit(RC_PRECOND_FAIL);
        }
        String mode = args[0];
        boolean checkOnly = "check".equals(mode);
        if (!checkOnly && !"apply".equals(mode)) {
            System.err.println("PRECOND_FAIL: invalid mode " + mode);
            System.exit(RC_PRECOND_FAIL);
        }
        Path inDir = Paths.get(args[1]);
        Path outDir = Paths.get(args[2]);
        Path src = inDir.resolve(REL);
        if (!Files.isRegularFile(src)) {
            System.err.println("PRECOND_FAIL: missing " + REL);
            System.exit(RC_PRECOND_FAIL);
        }

        byte[] orig = Files.readAllBytes(src);
        ClassReader cr = new ClassReader(orig);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        MethodNode mSelect = findMethod(cn, "extraTriggersSelectTab", METHOD_DESC);
        MethodNode mApply = findMethod(cn, "extraTriggersApplySelectedTab", METHOD_DESC);
        if (mSelect == null || mApply == null) {
            System.err.println("PRECOND_FAIL: missing expected ExtraCreativeSectionsMixin methods");
            System.exit(RC_PRECOND_FAIL);
        }

        int rc1 = inspectOrPatchInjectMethod(mSelect, !checkOnly);
        int rc2 = inspectOrPatchInjectMethod(mApply, !checkOnly);
        if (rc1 == RC_PRECOND_FAIL || rc2 == RC_PRECOND_FAIL) {
            System.err.println("PRECOND_FAIL: @Inject method target mismatch rc1=" + rc1 + " rc2=" + rc2);
            System.exit(RC_PRECOND_FAIL);
        }

        if (rc1 == RC_OK && rc2 == RC_OK) {
            if (checkOnly) {
                System.out.println("CHECK_OK: ExtraCreativeSectionsMixin already targets showTab");
            }
            System.exit(RC_OK);
        }

        if (checkOnly) {
            System.out.println("CHECK_NEEDS_PATCH: select=" + rc1 + " apply=" + rc2);
            System.exit(RC_NEEDS_PATCH);
        }

        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Path dest = outDir.resolve(REL);
        Files.createDirectories(dest.getParent());
        Files.write(dest, cw.toByteArray());
        System.exit(RC_OK);
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) return m;
        }
        return null;
    }

    @SuppressWarnings("unchecked")
    static int inspectOrPatchInjectMethod(MethodNode m, boolean apply) {
        List<AnnotationNode> anns = new ArrayList<>();
        if (m.visibleAnnotations != null) anns.addAll(m.visibleAnnotations);
        if (m.invisibleAnnotations != null) anns.addAll(m.invisibleAnnotations);
        for (AnnotationNode ann : anns) {
            if (!INJECT_DESC.equals(ann.desc) || ann.values == null) continue;
            for (int i = 0; i + 1 < ann.values.size(); i += 2) {
                if (!"method".equals(ann.values.get(i))) continue;
                Object val = ann.values.get(i + 1);
                if (val instanceof List<?> rawList && rawList.size() == 1 && rawList.get(0) instanceof String s) {
                    if ("showTab".equals(s)) {
                        return RC_OK;
                    }
                    if ("selectTab".equals(s)) {
                        if (apply) {
                            List<Object> mutable = new ArrayList<>();
                            mutable.add("showTab");
                            ann.values.set(i + 1, mutable);
                        }
                        return RC_NEEDS_PATCH;
                    }
                }
            }
        }
        return RC_PRECOND_FAIL;
    }
}
'''


def find_java_tool(tool: str) -> str:
    ext = ".exe" if os.name == "nt" else ""
    jh = os.environ.get("JAVA_HOME")
    if jh:
        cand = pathlib.Path(jh) / "bin" / f"{tool}{ext}"
        if cand.is_file():
            return str(cand)
    found = shutil.which(tool)
    if found:
        return found
    raise FileNotFoundError(f"Could not locate {tool} (set JAVA_HOME or PATH)")


def find_asm_classpath(asm_dir: str | None) -> str:
    candidates: list[pathlib.Path] = []
    if asm_dir:
        candidates.append(pathlib.Path(asm_dir))
    env_dir = os.environ.get("ASM_LIB_DIR")
    if env_dir:
        candidates.append(pathlib.Path(env_dir))
    candidates.extend([
        pathlib.Path.home() / "Documents" / "OalgoCraft Server" / "libraries" / "org" / "ow2" / "asm",
        pathlib.Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm",
    ])
    for root in candidates:
        if not root.is_dir():
            continue
        jars: list[str] = []
        for art in ("asm", "asm-tree", "asm-commons", "asm-util"):
            found = sorted(
                p for p in root.rglob(f"{art}-9.*.jar")
                if not p.name.endswith(("-sources.jar", "-javadoc.jar"))
            )
            if found:
                jars.append(str(found[-1]))
        if len(jars) >= 2:
            return os.pathsep.join(jars)
    raise FileNotFoundError("Could not locate OW2 ASM 9.x JARs (pass --asm-dir or set ASM_LIB_DIR)")


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def rewrite_jar_deterministic(src_jar: pathlib.Path, out_jar: pathlib.Path, replacements: dict[str, bytes]) -> None:
    entries: dict[str, tuple[bytes, int]] = {}
    with zipfile.ZipFile(src_jar, "r") as zin:
        for info in zin.infolist():
            if info.is_dir():
                continue
            name = info.filename
            upper = name.upper()
            if upper.startswith("META-INF/") and upper.endswith((".SF", ".RSA", ".DSA", ".EC")):
                continue
            if name in replacements:
                data = replacements[name]
                compress_type = zipfile.ZIP_DEFLATED
            else:
                data = zin.read(name)
                if name.startswith("META-INF/jarjar/") and name.endswith(".jar"):
                    compress_type = zipfile.ZIP_STORED
                else:
                    compress_type = info.compress_type
            entries[name] = (data, compress_type)

    out_jar.parent.mkdir(parents=True, exist_ok=True)
    tmp_jar = out_jar.with_suffix(out_jar.suffix + ".tmp")
    with zipfile.ZipFile(tmp_jar, "w") as zout:
        for name in sorted(entries.keys()):
            data, compress_type = entries[name]
            zi = zipfile.ZipInfo(filename=name, date_time=ZIP_DT)
            zi.compress_type = compress_type
            zi.external_attr = 0o644 << 16
            zout.writestr(zi, data, compress_type=compress_type)
    os.replace(tmp_jar, out_jar)


def compile_java_patcher(work_dir: pathlib.Path, asm_cp: str) -> pathlib.Path:
    java_src = work_dir / "V21ArphexSectionsPatcher.java"
    java_src.write_text(JAVA_PATCHER_SRC, encoding="utf-8", newline="\n")
    classes_dir = work_dir / "classes"
    classes_dir.mkdir(parents=True, exist_ok=True)
    javac = find_java_tool("javac")
    proc = subprocess.run(
        [javac, "-cp", asm_cp, "-d", str(classes_dir), str(java_src)],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        sys.stderr.write(proc.stdout)
        sys.stderr.write(proc.stderr)
        raise RuntimeError(f"javac failed with rc={proc.returncode}")
    return classes_dir


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(
        description="Patch arphex-26.4.jar ExtraCreativeSectionsMixin to target MC 26.4 showTab."
    )
    ap.add_argument("jar", type=pathlib.Path, help="Path to arphex-26.4.jar")
    ap.add_argument("--check", action="store_true", help="Check only (rc=0 already patched, rc=1 needs patch, rc=2 precondition fail)")
    ap.add_argument("--output", type=pathlib.Path, default=None, help="Output JAR path (defaults to in-place)")
    ap.add_argument("--asm-dir", type=str, default=None, help="Directory containing OW2 ASM 9.x JARs")
    args = ap.parse_args(argv)

    src_jar = args.jar.resolve()
    if not src_jar.is_file():
        sys.stderr.write(f"PRECOND_FAIL: missing JAR {src_jar}\n")
        return 2
    out_jar = args.output.resolve() if args.output else src_jar

    asm_cp = find_asm_classpath(args.asm_dir)
    java_exe = find_java_tool("java")

    with tempfile.TemporaryDirectory(prefix="v21_arphex_sec_") as td:
        work = pathlib.Path(td)
        classes_dir = compile_java_patcher(work, asm_cp)
        in_dir = work / "in"
        out_dir = work / "out"
        in_dir.mkdir()
        out_dir.mkdir()

        with zipfile.ZipFile(src_jar, "r") as zf:
            names = set(zf.namelist())
            for rel in TARGET_CLASSES:
                if rel not in names:
                    sys.stderr.write(f"PRECOND_FAIL: missing class {rel}\n")
                    return 2
                dest = in_dir / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(zf.read(rel))

        mode = "check" if args.check else "apply"
        cp = os.pathsep.join([str(classes_dir), asm_cp])
        proc = subprocess.run(
            [java_exe, "-cp", cp, "V21ArphexSectionsPatcher", mode, str(in_dir), str(out_dir)],
            capture_output=True,
            text=True,
        )
        if proc.stdout:
            sys.stdout.write(proc.stdout)
        if proc.stderr:
            sys.stderr.write(proc.stderr)
        if proc.returncode != 0:
            return proc.returncode

        if args.check:
            return 0

        replacements: dict[str, bytes] = {}
        for p in sorted(out_dir.rglob("*.class")):
            rel = p.relative_to(out_dir).as_posix()
            replacements[rel] = p.read_bytes()

        if replacements:
            rewrite_jar_deterministic(src_jar, out_jar, replacements)
            print(f"PATCHED {len(replacements)} classes -> {out_jar} ({out_jar.stat().st_size} B, sha256={sha256_file(out_jar)})")
        else:
            if out_jar != src_jar:
                out_jar.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src_jar, out_jar)
            print(f"ALREADY_PATCHED -> {out_jar} ({out_jar.stat().st_size} B, sha256={sha256_file(out_jar)})")

    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
