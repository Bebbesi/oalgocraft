#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for TaCZ-Suite-26.4.jar.

Fixes a Spark P1 client FPS hotspot in
`com/tacz/guns/client/renderer/block/GunSmithTableRenderer`:
  - `shouldRenderOffScreen()Z` previously returned `true` (`ICONST_1; IRETURN`) even
    though `getRenderBoundingBox(GunSmithTableBlockEntity)` already returns a 5x2x5
    AABB (`[-2, 0, -2]..[2, 1, 2]`). Every GunSmithTable in render distance bypassed
    frustum culling and allocated a `SubmitNodeMultiBufferSource` + lambda every frame.
  - Patches `shouldRenderOffScreen()Z` from `ICONST_1; IRETURN` to `ICONST_0; IRETURN`
    so standard frustum culling applies against the 5x2x5 render bounding box.
  - Adds marker field `private static final boolean oalgo$gunsmithCull26`.

Invariants:
  - `cr.accept(cn, 0)` + `ClassWriter(cr, ClassWriter.COMPUTE_MAXS)` ONLY.
  - Verifies with `CheckClassAdapter(..., true)`, `BasicVerifier`, `major <= 69`, and
    zero duplicate `(name, desc)` members.
  - Preserves `ZIP_STORED` on directories and `META-INF/jarjar/*.jar` / `META-INF/jars/*.jar`,
    strips `.SF/.RSA/.DSA/.EC` signatures, verifies ZIP integrity, and replaces atomically.

Usage:
  python port/tools/patch_tacz_gunsmith_cull_26_4.py --check <jar> [--asm-dir <dir>]
  python port/tools/patch_tacz_gunsmith_cull_26_4.py --apply <jar> [--asm-dir <dir>]
  python port/tools/patch_tacz_gunsmith_cull_26_4.py --self-test <jar> [--asm-dir <dir>]
Exit codes: 0 up-to-date/applied, 1 pending (--check), 2 error.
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

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import (  # noqa: E402
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
    write_zip_entry,
)

TARGET_ENTRY = "com/tacz/guns/client/renderer/block/GunSmithTableRenderer.class"
MARKER_FIELD = "oalgo$gunsmithCull26"

JAVA_PATCHER = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public class PatchGunSmithCull implements Opcodes {
    private static final String MARKER = "oalgo$gunsmithCull26";

    private static boolean hasField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) {
            if (name.equals(fn.name)) return true;
        }
        return false;
    }

    private static void verifyBytes(byte[] out) throws Exception {
        ClassReader vcr = new ClassReader(out);
        ClassNode vcn = new ClassNode();
        vcr.accept(vcn, 0);
        int major = vcn.version & 0xFFFF;
        if (major > 69) {
            throw new IllegalStateException("Class major version > 69: " + major);
        }
        Set<String> fieldKeys = new HashSet<>();
        for (FieldNode fn : vcn.fields) {
            if (!fieldKeys.add(fn.name + ":" + fn.desc)) {
                throw new IllegalStateException("Duplicate field: " + fn.name + " " + fn.desc);
            }
        }
        Set<String> methodKeys = new HashSet<>();
        for (MethodNode mn : vcn.methods) {
            if (!methodKeys.add(mn.name + mn.desc)) {
                throw new IllegalStateException("Duplicate method: " + mn.name + mn.desc);
            }
        }
        new ClassReader(out).accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
        for (MethodNode mn : vcn.methods) {
            new Analyzer<>(new BasicVerifier()).analyze(vcn.name, mn);
        }
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inPath = Path.of(args[1]);
        Path outPath = Path.of(args[2]);

        byte[] raw = Files.readAllBytes(inPath);
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        MethodNode target = null;
        for (MethodNode mn : cn.methods) {
            if ("shouldRenderOffScreen".equals(mn.name) && "()Z".equals(mn.desc)) {
                target = mn;
                break;
            }
        }
        if (target == null) {
            throw new IllegalStateException("Missing GunSmithTableRenderer.shouldRenderOffScreen()Z");
        }

        List<AbstractInsnNode> real = new ArrayList<>();
        for (AbstractInsnNode n = target.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() >= 0) real.add(n);
        }

        boolean markerPresent = hasField(cn, MARKER);
        boolean isReturnTrue = real.size() == 2
                && real.get(0).getOpcode() == ICONST_1
                && real.get(1).getOpcode() == IRETURN;
        boolean isReturnFalse = real.size() == 2
                && real.get(0).getOpcode() == ICONST_0
                && real.get(1).getOpcode() == IRETURN;

        if (markerPresent && isReturnFalse) {
            System.out.println("STATUS=OK");
            return;
        }
        if (!isReturnTrue && !isReturnFalse) {
            throw new IllegalStateException("Unexpected shouldRenderOffScreen()Z body (real insns=" + real.size() + ")");
        }

        if ("--check".equals(mode)) {
            System.out.println("STATUS=PENDING");
            return;
        }

        if (isReturnTrue) {
            target.instructions.set(real.get(0), new InsnNode(ICONST_0));
        }
        if (!markerPresent) {
            cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_FINAL, MARKER, "Z", null, Integer.valueOf(1)));
        }

        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyBytes(out);
        Files.write(outPath, out);
        System.out.println("STATUS=PATCHED");
    }
}
"""


def rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
        ) as zout:
            for zi in zin.infolist():
                if is_signature_entry(zi.filename):
                    continue
                data = replacements.get(zi.filename)
                if data is None:
                    data = zin.read(zi.filename)
                out_zi = zipfile.ZipInfo(zi.filename, date_time=zi.date_time)
                out_zi.external_attr = zi.external_attr
                out_zi.create_system = zi.create_system
                out_zi.comment = zi.comment
                if (
                    zi.is_dir()
                    or zi.compress_type == zipfile.ZIP_STORED
                    or zi.filename.startswith("META-INF/jarjar/")
                    or zi.filename.startswith("META-INF/jars/")
                ):
                    out_zi.compress_type = zipfile.ZIP_STORED
                else:
                    out_zi.compress_type = zipfile.ZIP_DEFLATED
                write_zip_entry(zout, out_zi, data)
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def run_patcher(mode: str, jar_path: Path, asm_cp: str) -> tuple[str, bytes | None]:
    javac, java = find_java_tools()
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        with zipfile.ZipFile(jar_path, "r") as zf:
            if TARGET_ENTRY not in zf.namelist():
                raise FileNotFoundError(f"Missing {TARGET_ENTRY} in {jar_path.name}")
            raw = zf.read(TARGET_ENTRY)
        in_cls = tmp / "in.class"
        out_cls = tmp / "out.class"
        in_cls.write_bytes(raw)
        src = tmp / "PatchGunSmithCull.java"
        src.write_text(JAVA_PATCHER, encoding="utf-8")

        comp = subprocess.run(
            [javac, "-cp", asm_cp, "-d", str(tmp), str(src)],
            capture_output=True,
            text=True,
        )
        if comp.returncode != 0:
            raise RuntimeError(f"javac failed:\n{comp.stdout}\n{comp.stderr}")

        run = subprocess.run(
            [java, "-cp", f"{tmp}{os.pathsep}{asm_cp}", "PatchGunSmithCull", mode, str(in_cls), str(out_cls)],
            capture_output=True,
            text=True,
        )
        if run.returncode != 0:
            raise RuntimeError(f"java failed:\n{run.stdout}\n{run.stderr}")

        status = ""
        for line in run.stdout.splitlines():
            if line.startswith("STATUS="):
                status = line.split("=", 1)[1].strip()
        if status == "PATCHED":
            return status, out_cls.read_bytes()
        return status, None


def self_test(jar_path: Path, asm_cp: str) -> int:
    with tempfile.TemporaryDirectory() as td:
        a = Path(td) / "a.jar"
        b = Path(td) / "b.jar"
        shutil.copy2(jar_path, a)
        shutil.copy2(jar_path, b)

        st1, patched1 = run_patcher("--apply", a, asm_cp)
        if patched1 is not None:
            rewrite_jar(a, {TARGET_ENTRY: patched1})
        h1 = sha256_file(a)

        st_chk, _ = run_patcher("--check", a, asm_cp)
        st2, patched2 = run_patcher("--apply", a, asm_cp)
        idempotent = st_chk == "OK" and st2 == "OK" and patched2 is None and sha256_file(a) == h1

        _, patched_b = run_patcher("--apply", b, asm_cp)
        if patched_b is not None:
            rewrite_jar(b, {TARGET_ENTRY: patched_b})
        deterministic = sha256_file(b) == h1

        print(f"SELF_TEST: first={st1} idempotent={idempotent} deterministic={deterministic} sha256={h1}")
        return 0 if (idempotent and deterministic) else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    grp = parser.add_mutually_exclusive_group(required=True)
    grp.add_argument("--check", action="store_true")
    grp.add_argument("--apply", action="store_true")
    grp.add_argument("--self-test", action="store_true")
    parser.add_argument("--asm-dir", default=None)
    parser.add_argument("jar", type=Path)
    args = parser.parse_args()

    if not args.jar.is_file():
        print(f"ERROR: JAR not found: {args.jar}", file=sys.stderr)
        return 2

    try:
        asm_cp = find_asm_classpath(args.asm_dir)
        if args.self_test:
            return self_test(args.jar, asm_cp)
        if args.check:
            status, _ = run_patcher("--check", args.jar, asm_cp)
            print(f"{status}: {args.jar.name}")
            return 0 if status == "OK" else 1
        status, patched = run_patcher("--apply", args.jar, asm_cp)
        if patched is not None:
            rewrite_jar(args.jar, {TARGET_ENTRY: patched})
            print(f"PATCHED: {args.jar.name} sha256={sha256_file(args.jar)}")
        else:
            print(f"OK (unchanged): {args.jar.name} sha256={sha256_file(args.jar)}")
        return 0
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
