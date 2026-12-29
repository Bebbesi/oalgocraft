#!/usr/bin/env python3
"""Deterministic, idempotent patcher for D24 (Moonlight merged_pack registration race):
Fixes two thread-safety bugs in Supplementaries-Suite-26.4.jar (Moonlight):

1. net/mehvahdjukaar/moonlight/core/MoonlightClient
   - Adds ACC_SYNCHRONIZED to static mergePackSupplier(DynamicResourcesProvider).
   - Root cause reproduced in nerv baseline_cli_potato: Moonlight, Amendments, and
     Supplementaries all call RegHelper.registerDynamicResourceProvider(...) concurrently
     on parallel modloading-worker-* threads. Because mergePackSupplier did an
     unsynchronized check-then-act (`INSTANCE.add(p); if (INSTANCE.size() == 1) return INSTANCE;`),
     two racing threads could both increment size (1 -> 2) before checking `== 1`, causing
     BOTH to return null so `moonlight:merged_pack` was never registered in AddPackFindersEvent.
     All 48,680 Missing model for variant WARNs (48,600 amendments + 80 cluttered signs)
     disappeared when moonlight:merged_pack was present (nerv baseline_cli_bliss_v2).
   - MergedDynamicClientResourcesProvider.add() never calls MoonlightClient, so locking
     MoonlightClient.class around mergePackSupplier introduces zero deadlock risk.

2. net/mehvahdjukaar/moonlight/api/resources/pack/AbstractCachedEditableResources
   - Adds ACC_VOLATILE to field `protected PackResources cachedResources;`.
   - Guarantees safe cross-thread publication between clearAllResources() and
     initializeIfValid() / commitChanges() and pack resource readers.

Pure access-flag rewrites (zero bytecode body edits, ClassWriter(cr, 0), preserves exact
ConstantPool / StackMapTable / maxMaj=69, verified with CheckClassAdapter).

Usage:
  python -B port/tools/patch_moonlight_merged_pack_race_26_4.py --check <mods_dir_or_jar>
  python -B port/tools/patch_moonlight_merged_pack_race_26_4.py --apply <mods_dir_or_jar>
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
MOONLIGHT_CLIENT_CLASS = "net/mehvahdjukaar/moonlight/core/MoonlightClient.class"
CACHED_RES_CLASS = "net/mehvahdjukaar/moonlight/api/resources/pack/AbstractCachedEditableResources.class"

JAVA_PATCHER = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.util.CheckClassAdapter;
import java.nio.file.*;

public final class MoonlightMergedPackRacePatcher {
    private static final String MERGE_METHOD_NAME = "mergePackSupplier";
    private static final String MERGE_METHOD_DESC =
        "(Lnet/mehvahdjukaar/moonlight/api/resources/pack/DynamicResourcesProvider;)"
        + "Lnet/mehvahdjukaar/moonlight/api/resources/pack/SimplePackProvider;";
    private static final String CACHED_FIELD_NAME = "cachedResources";
    private static final String CACHED_FIELD_DESC =
        "Lnet/minecraft/server/packs/PackResources;";

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inPath = Path.of(args[1]);
        Path outPath = Path.of(args[2]);
        boolean apply = "apply".equals(args[3]);

        byte[] raw = Files.readAllBytes(inPath);
        boolean[] found = {false};
        boolean[] changed = {false};

        ClassReader cr = new ClassReader(raw);
        ClassWriter cw = new ClassWriter(cr, 0);
        ClassVisitor cv;

        if ("client".equals(mode)) {
            cv = new ClassVisitor(Opcodes.ASM9, cw) {
                @Override
                public MethodVisitor visitMethod(int access, String name, String desc, String sig, String[] ex) {
                    if (MERGE_METHOD_NAME.equals(name) && MERGE_METHOD_DESC.equals(desc)) {
                        found[0] = true;
                        if ((access & Opcodes.ACC_STATIC) == 0) {
                            throw new IllegalStateException("Expected static method " + name + desc);
                        }
                        int next = access | Opcodes.ACC_SYNCHRONIZED;
                        if (next != access) {
                            changed[0] = true;
                            access = next;
                        }
                    }
                    return super.visitMethod(access, name, desc, sig, ex);
                }
            };
        } else if ("cached".equals(mode)) {
            cv = new ClassVisitor(Opcodes.ASM9, cw) {
                @Override
                public FieldVisitor visitField(int access, String name, String desc, String sig, Object val) {
                    if (CACHED_FIELD_NAME.equals(name) && CACHED_FIELD_DESC.equals(desc)) {
                        found[0] = true;
                        int next = access | Opcodes.ACC_VOLATILE;
                        if (next != access) {
                            changed[0] = true;
                            access = next;
                        }
                    }
                    return super.visitField(access, name, desc, sig, val);
                }
            };
        } else {
            throw new IllegalArgumentException("Unknown mode: " + mode);
        }

        cr.accept(cv, 0);
        if (!found[0]) {
            throw new IllegalStateException("Target member not found for mode=" + mode);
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


def rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".mlracetmp")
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
                data = replacements.get(name, None)
                if data is None:
                    data = zin.read(name)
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


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode_group = parser.add_mutually_exclusive_group(required=True)
    mode_group.add_argument("--check", action="store_true")
    mode_group.add_argument("--apply", action="store_true")
    parser.add_argument("target", help=f"mods directory or path to {TARGET_JAR}")
    parser.add_argument("--asm-dir", default=None)
    args = parser.parse_args()

    target = Path(args.target)
    jar_path = target / TARGET_JAR if target.is_dir() else target
    if not jar_path.is_file():
        print(f"MISSING: {jar_path}", file=sys.stderr)
        return 2

    javac_bin, java_bin = find_java_tools()
    asm_cp = find_asm_classpath(args.asm_dir)

    targets = (
        ("client", MOONLIGHT_CLIENT_CLASS),
        ("cached", CACHED_RES_CLASS),
    )

    with tempfile.TemporaryDirectory(prefix="ml_merged_race_") as td:
        tmp_dir = Path(td)
        src = tmp_dir / "MoonlightMergedPackRacePatcher.java"
        src.write_text(JAVA_PATCHER, encoding="utf-8")
        subprocess.run([javac_bin, "-cp", asm_cp, str(src)], check=True)

        cp = f"{tmp_dir}{';' if sys.platform == 'win32' else ':'}{asm_cp}"
        replacements: dict[str, bytes] = {}
        pending = False

        with zipfile.ZipFile(jar_path, "r") as zf:
            for mode, entry in targets:
                in_cls = tmp_dir / f"{mode}.in.class"
                out_cls = tmp_dir / f"{mode}.out.class"
                in_cls.write_bytes(zf.read(entry))
                res = subprocess.run(
                    [
                        java_bin,
                        "-cp",
                        cp,
                        "MoonlightMergedPackRacePatcher",
                        mode,
                        str(in_cls),
                        str(out_cls),
                        "apply" if args.apply else "check",
                    ],
                    capture_output=True,
                    text=True,
                    check=True,
                )
                status = res.stdout.strip()
                if status == "CHANGED":
                    pending = True
                    if args.apply:
                        replacements[entry] = out_cls.read_bytes()
                    print(f"{mode}: {'PATCHED' if args.apply else 'NEEDS_PATCH'} ({entry})")
                elif status == "CLEAN":
                    print(f"{mode}: CLEAN ({entry})")
                else:
                    raise RuntimeError(f"Unexpected output for {mode}: {status!r} stderr={res.stderr!r}")

        if args.check:
            return 1 if pending else 0
        if replacements:
            rewrite_jar(jar_path, replacements)
            print(f"APPLIED: {jar_path} ({len(replacements)} classes updated)")
        else:
            print(f"CLEAN: {jar_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
