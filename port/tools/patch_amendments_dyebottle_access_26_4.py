#!/usr/bin/env python3
"""Deterministic, idempotent patcher for #6356:
Widen DyeBottleItem.DEFAULT_COLOR from private static final to public static final
in Supplementaries-Suite-26.4.jar so DyeBottleRecipe.oalgo$safeRgb(null) (added by
patch_swarm_v25_s14_supp_26_4.py) never throws IllegalAccessError at runtime.

Pure access-flag rewrite on a single field (zero bytecode edits, preserves exact
CONSTANT_Pool / StackMapTable / maxMaj=69, verified with CheckClassAdapter).

Usage:
  python -B port/tools/patch_amendments_dyebottle_access_26_4.py --check <mods_dir_or_jar>
  python -B port/tools/patch_amendments_dyebottle_access_26_4.py --apply <mods_dir_or_jar>
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    verify_zip_integrity,
)

TARGET_JAR = "Supplementaries-Suite-26.4.jar"
TARGET_CLASS = "net/mehvahdjukaar/amendments/common/item/DyeBottleItem.class"

JAVA_PATCHER = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.util.CheckClassAdapter;
import java.nio.file.*;

public final class DyeBottleAccessPatcher {
    private static final String FIELD_NAME = "DEFAULT_COLOR";
    private static final String FIELD_DESC = "Lnet/minecraft/world/item/component/DyedItemColor;";

    public static void main(String[] args) throws Exception {
        Path inPath = Path.of(args[0]);
        Path outPath = Path.of(args[1]);
        boolean apply = "apply".equals(args[2]);

        byte[] raw = Files.readAllBytes(inPath);
        boolean[] found = {false};
        boolean[] changed = {false};

        ClassReader cr = new ClassReader(raw);
        ClassWriter cw = new ClassWriter(cr, 0);
        ClassVisitor cv = new ClassVisitor(Opcodes.ASM9, cw) {
            @Override
            public FieldVisitor visitField(int access, String name, String desc, String sig, Object val) {
                if (FIELD_NAME.equals(name) && FIELD_DESC.equals(desc)) {
                    found[0] = true;
                    int next = (access & ~(Opcodes.ACC_PRIVATE | Opcodes.ACC_PROTECTED)) | Opcodes.ACC_PUBLIC;
                    if (next != access) {
                        changed[0] = true;
                        access = next;
                    }
                }
                return super.visitField(access, name, desc, sig, val);
            }
        };
        cr.accept(cv, 0);
        if (!found[0]) {
            throw new IllegalStateException("Missing field " + FIELD_NAME + ":" + FIELD_DESC);
        }
        if (changed[0]) {
            byte[] out = cw.toByteArray();
            new ClassReader(out).accept(new CheckClassAdapter(new ClassWriter(0), false), 0);
            if (apply) Files.write(outPath, out);
            System.out.println("CHANGED");
        } else {
            System.out.println("CLEAN");
        }
    }
}
"""


def rewrite_jar(jar_path: Path, class_entry: str, new_bytes: bytes) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".dyetmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
        ) as zout:
            seen: set[str] = set()
            for info in zin.infolist():
                name = info.filename
                if is_signature_entry(name) or name in seen:
                    continue
                seen.add(name)
                data = new_bytes if name == class_entry else zin.read(name)
                out_zi = zipfile.ZipInfo(name, date_time=info.date_time)
                out_zi.external_attr = info.external_attr
                out_zi.internal_attr = info.internal_attr
                out_zi.create_system = info.create_system
                out_zi.comment = info.comment
                out_zi.extra = b""
                if info.is_dir() or info.compress_type == zipfile.ZIP_STORED or name.startswith("META-INF/jarjar/"):
                    out_zi.compress_type = zipfile.ZIP_STORED
                else:
                    out_zi.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(out_zi, data)
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Widen DyeBottleItem.DEFAULT_COLOR to public (#6356)")
    mode_grp = parser.add_mutually_exclusive_group(required=True)
    mode_grp.add_argument("--check", action="store_true")
    mode_grp.add_argument("--apply", action="store_true")
    parser.add_argument("--asm-dir", default=None)
    parser.add_argument("target", type=Path, help="mods directory or path to Supplementaries-Suite-26.4.jar")
    args = parser.parse_args(argv)

    mode = "apply" if args.apply else "check"
    jar_path = args.target if args.target.is_file() else args.target / TARGET_JAR
    if not jar_path.is_file():
        print(f"SKIP missing: {jar_path}")
        return 0

    javac, java = find_java_tools()
    asm_cp = find_asm_classpath(args.asm_dir)
    sep = ";" if sys.platform == "win32" else ":"

    with tempfile.TemporaryDirectory(prefix="oalgo_dye_acc_") as td_str:
        td = Path(td_str)
        src = td / "DyeBottleAccessPatcher.java"
        src.write_text(JAVA_PATCHER, encoding="utf-8", newline="\n")
        comp = subprocess.run(
            [javac, "--release", "21", "-cp", asm_cp, str(src)],
            cwd=td,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if comp.returncode != 0:
            sys.stderr.write(comp.stdout + comp.stderr)
            return 2

        with zipfile.ZipFile(jar_path, "r") as zf:
            if TARGET_CLASS not in zf.namelist():
                sys.stderr.write(f"MISSING CLASS: {TARGET_CLASS}\n")
                return 2
            in_f = td / "DyeBottleItem.in.class"
            out_f = td / "DyeBottleItem.out.class"
            in_f.write_bytes(zf.read(TARGET_CLASS))

        run = subprocess.run(
            [java, "-cp", f"{td}{sep}{asm_cp}", "DyeBottleAccessPatcher", str(in_f), str(out_f), mode],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if run.returncode != 0:
            sys.stderr.write(run.stdout + run.stderr)
            return 2
        status = run.stdout.strip().splitlines()[-1] if run.stdout.strip() else "UNKNOWN"
        print(f"  [{mode.upper()}] {status} {TARGET_JAR} :: {TARGET_CLASS}")
        if status == "CHANGED":
            if args.apply:
                rewrite_jar(jar_path, TARGET_CLASS, out_f.read_bytes())
                return 0
            return 1
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
