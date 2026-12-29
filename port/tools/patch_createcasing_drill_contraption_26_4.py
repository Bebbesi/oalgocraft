#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9 patcher for Create-Suite-26.4.jar:
fixes Create Encased contraption drill head rotation axis.

Root cause:
  `fr/iglee42/createcasing/mixins/create/client/DrillRendererMixin`
  method `encased$modifyHeadModelInContraption` (@Redirect on
  `CachedBuffers.partial` inside `DrillRenderer.renderInContraption`)
  mistakenly calls `CachedBuffers.partialFacing(EncasedPartialModels.getDrillHead(state), state)`
  instead of `CachedBuffers.partial(...)`, double-rotating every contraption
  drill head and spinning it around the wrong axis.
  (`encased$modifyHeadModel` for placed drills is correct and stays untouched.)

Fix:
  In `encased$modifyHeadModelInContraption` ONLY, rewrites:
    INVOKESTATIC com/simibubi/create/foundation/render/CachedBuffers.partialFacing
  to:
    INVOKESTATIC com/simibubi/create/foundation/render/CachedBuffers.partial
  (identical descriptor, zero frame/stack changes, zero added fields on the
  @Mixin class).

ASM invariants:
  - `ClassWriter(cr, ClassWriter.COMPUTE_MAXS)` ONLY (never `COMPUTE_FRAMES`
    or `EXPAND_FRAMES`).
  - `CheckClassAdapter` + `BasicVerifier` verification on transformed bytecode.
  - Preserves `ZIP_STORED` on `META-INF/jarjar/*.jar` and strips signature files.
  - Atomic replacement + ZIP integrity check.
"""
from __future__ import annotations

import argparse
import os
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

TARGET_CLASS = "fr/iglee42/createcasing/mixins/create/client/DrillRendererMixin.class"

JAVA_PATCHER = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchCreateCasingDrillContraption {
    static final String CONTRAPTION_METHOD = "encased$modifyHeadModelInContraption";
    static final String CONTRAPTION_DESC =
        "(Ldev/engine_room/flywheel/lib/model/baked/PartialModel;"
        + "Lnet/minecraft/world/level/block/state/BlockState;)"
        + "Lcom/simibubi/create/foundation/render/CreateSuperByteBuffer;";

    static final String PLACED_METHOD = "encased$modifyHeadModel";
    static final String PLACED_DESC =
        "(Lcom/simibubi/create/content/kinetics/drill/DrillBlockEntity;"
        + "Lnet/minecraft/world/level/block/state/BlockState;"
        + "Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable;)V";

    static final String CACHED_BUFFERS = "com/simibubi/create/foundation/render/CachedBuffers";
    static final String PARTIAL_DESC =
        "(Ldev/engine_room/flywheel/lib/model/baked/PartialModel;"
        + "Lnet/minecraft/world/level/block/state/BlockState;)"
        + "Lcom/simibubi/create/foundation/render/CreateSuperByteBuffer;";

    static MethodNode reqMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) {
                return m;
            }
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    static int countCall(MethodNode m, String methodName) {
        int count = 0;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                && mi.getOpcode() == Opcodes.INVOKESTATIC
                && CACHED_BUFFERS.equals(mi.owner)
                && methodName.equals(mi.name)
                && PARTIAL_DESC.equals(mi.desc)) {
                count++;
            }
        }
        return count;
    }

    static void verifyBytecode(byte[] classBytes) throws Exception {
        ClassReader cr = new ClassReader(classBytes);
        ClassNode cn = new ClassNode();
        cr.accept(new CheckClassAdapter(cn, false), 0);
        for (MethodNode m : cn.methods) {
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            analyzer.analyze(cn.name, m);
        }
    }

    public static void main(String[] args) throws Exception {
        if (args.length < 2) {
            throw new IllegalArgumentException(
                "Usage: PatchCreateCasingDrillContraption <check|apply> <in.class> [out.class]"
            );
        }
        String mode = args[0];
        byte[] input = Files.readAllBytes(Path.of(args[1]));
        ClassReader cr = new ClassReader(input);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        MethodNode contraption = reqMethod(cn, CONTRAPTION_METHOD, CONTRAPTION_DESC);
        MethodNode placed = reqMethod(cn, PLACED_METHOD, PLACED_DESC);

        int placedFacing = countCall(placed, "partialFacing");
        if (placedFacing != 1) {
            throw new IllegalStateException(
                "Expected 1 CachedBuffers.partialFacing in " + PLACED_METHOD + ", found " + placedFacing
            );
        }

        int facingCalls = countCall(contraption, "partialFacing");
        int partialCalls = countCall(contraption, "partial");

        if ("check".equals(mode)) {
            if (facingCalls == 0 && partialCalls == 1) {
                System.out.println("PATCHED");
                return;
            }
            if (facingCalls == 1 && partialCalls == 0) {
                System.out.println("UNPATCHED");
                System.exit(1);
            }
            throw new IllegalStateException(
                "Unexpected call counts in " + CONTRAPTION_METHOD
                    + ": partialFacing=" + facingCalls + ", partial=" + partialCalls
            );
        }

        if (!"apply".equals(mode) || args.length != 3) {
            throw new IllegalArgumentException("apply mode requires <in.class> <out.class>");
        }

        if (facingCalls == 0 && partialCalls == 1) {
            Files.write(Path.of(args[2]), input);
            System.out.println("ALREADY_PATCHED");
            return;
        }
        if (facingCalls != 1 || partialCalls != 0) {
            throw new IllegalStateException(
                "Unexpected call counts in " + CONTRAPTION_METHOD
                    + ": partialFacing=" + facingCalls + ", partial=" + partialCalls
            );
        }

        int rewritten = 0;
        for (AbstractInsnNode n = contraption.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                && mi.getOpcode() == Opcodes.INVOKESTATIC
                && CACHED_BUFFERS.equals(mi.owner)
                && "partialFacing".equals(mi.name)
                && PARTIAL_DESC.equals(mi.desc)) {
                mi.name = "partial";
                rewritten++;
            }
        }
        if (rewritten != 1) {
            throw new IllegalStateException("Expected 1 rewrite, got " + rewritten);
        }

        // HARD INVARIANT: COMPUTE_MAXS ONLY — never COMPUTE_FRAMES!
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyBytecode(out);
        Files.write(Path.of(args[2]), out);
        System.out.println("PATCHED");
    }
}
"""


def _run_asm(mode: str, raw_class: bytes, asm_dir: str | None) -> tuple[int, str, bytes | None]:
    javac_exe, java_exe = find_java_tools()
    asm_cp = find_asm_classpath(asm_dir)

    with tempfile.TemporaryDirectory(prefix="oalgo_drill_axis_") as td:
        tdir = Path(td)
        src = tdir / "PatchCreateCasingDrillContraption.java"
        in_file = tdir / "in.class"
        out_file = tdir / "out.class"
        src.write_text(JAVA_PATCHER, encoding="utf-8")
        in_file.write_bytes(raw_class)

        subprocess.run([javac_exe, "--release", "25", "-cp", asm_cp, str(src)], check=True)
        run_cp = f"{tdir}{os.pathsep}{asm_cp}"
        cmd = [java_exe, "-cp", run_cp, "PatchCreateCasingDrillContraption", mode, str(in_file)]
        if mode == "apply":
            cmd.append(str(out_file))
        res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8")
        out_bytes = out_file.read_bytes() if (mode == "apply" and res.returncode == 0 and out_file.is_file()) else None
        return res.returncode, (res.stdout + res.stderr).strip(), out_bytes


def check_jar(jar_path: Path, asm_dir: str | None) -> tuple[int, str]:
    with zipfile.ZipFile(jar_path, "r") as zf:
        if TARGET_CLASS not in zf.namelist():
            return 2, f"Missing target class: {TARGET_CLASS}"
        raw = zf.read(TARGET_CLASS)
    rc, msg, _ = _run_asm("check", raw, asm_dir)
    if rc == 0:
        return 0, f"[OK] Patched: {jar_path} ({TARGET_CLASS})"
    if rc == 1:
        return 1, f"[UNPATCHED] {jar_path}: {TARGET_CLASS} calls CachedBuffers.partialFacing in contraption redirect"
    return 2, f"[ERR] {msg}"


def apply_jar(jar_path: Path, asm_dir: str | None) -> tuple[int, str]:
    with zipfile.ZipFile(jar_path, "r") as zf:
        if TARGET_CLASS not in zf.namelist():
            return 2, f"[ERR] Missing target class: {TARGET_CLASS}"
        raw = zf.read(TARGET_CLASS)

    rc, msg, patched_bytes = _run_asm("apply", raw, asm_dir)
    if rc != 0 or patched_bytes is None:
        return 2, f"[ERR] ASM transform failed: {msg}"
    if msg == "ALREADY_PATCHED":
        return 0, f"[ALREADY_PATCHED] {jar_path} (sha256={sha256_file(jar_path)})"

    fd, tmp_name = tempfile.mkstemp(
        dir=str(jar_path.parent), prefix=jar_path.stem + ".", suffix=".oalgo_tmp"
    )
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            seen: set[str] = set()
            for info in zin.infolist():
                name = info.filename
                if is_signature_entry(name):
                    continue
                if name in seen:
                    raise ValueError(f"Duplicate entry in source JAR: {name}")
                seen.add(name)

                data = patched_bytes if name == TARGET_CLASS else zin.read(name)

                fn_low = name.lower()
                is_nested_jar = (
                    fn_low.startswith("meta-inf/jarjar/") or fn_low.startswith("meta-inf/jars/")
                ) and fn_low.endswith(".jar")
                compress = (
                    zipfile.ZIP_STORED
                    if (info.is_dir() or is_nested_jar or info.compress_type == zipfile.ZIP_STORED)
                    else zipfile.ZIP_DEFLATED
                )
                out_info = zipfile.ZipInfo(name, date_time=info.date_time)
                out_info.compress_type = compress
                out_info.external_attr = info.external_attr
                out_info.internal_attr = info.internal_attr
                out_info.create_system = info.create_system
                out_info.comment = info.comment
                out_info.extra = b"" if compress == zipfile.ZIP_STORED else info.extra
                zout.writestr(out_info, data, compress_type=compress)

        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)

    chk_rc, chk_msg = check_jar(jar_path, asm_dir)
    if chk_rc != 0:
        return 2, f"[ERR] Post-apply check failed: {chk_msg}"
    return 0, f"[PATCHED] {jar_path} (sha256={sha256_file(jar_path)})"


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        description="Idempotent ASM patcher fixing Create Encased contraption drill head rotation axis."
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", metavar="JAR", help="Check patch status without modifying JAR (0=patched, 1=unpatched, 2=error)")
    mode.add_argument("--apply", metavar="JAR", help="Apply patch in place (idempotent)")
    parser.add_argument("--asm-dir", default=None, help="Optional folder containing OW2 ASM 9 JARs")
    args = parser.parse_args(argv)

    jar_path = Path(args.check or args.apply)
    if not jar_path.is_file():
        print(f"[ERR] JAR not found: {jar_path}", file=sys.stderr)
        return 2

    try:
        if args.check:
            rc, msg = check_jar(jar_path, args.asm_dir)
        else:
            rc, msg = apply_jar(jar_path, args.asm_dir)
        print(msg, file=sys.stderr if rc == 2 else sys.stdout)
        return rc
    except Exception as exc:
        print(f"[ERR] {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
