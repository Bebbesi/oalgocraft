#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9 patcher for KotlinAddons-Suite-26.4.jar:
fixes the invalid StackMapTable emitted by PR #1356
(`patch_primity_unbreakable_hardness_26_4.py`) inside
`baunilla/primity/mixins/BlockBehaviorMixin#primity$getDestroySpeed`.

Root cause (confirmed via Temurin Java 25 `-Xverify:all`):
  `patch_primity_unbreakable_hardness_26_4.py` inserted a guard at bci 36..46
  and emitted `FrameNode(F_SAME)` at bci 47 even though locals 4 (`Block`) and
  5 (`float`) were already assigned at bci 4 and 20. It also left the original
  `append_frame(Object[Block], Float)` at bci 62. The JVM verifier rejects the
  class with:
    `java.lang.VerifyError: Bad local variable type @48: aload`
    `Reason: Type top (current frame, locals[4]) is not assignable to reference type`

Fix:
  - At the post-guard target (bci 47): `F_APPEND [Block, float]`
  - At the method exit target (bci 62): `F_SAME`

ASM invariants:
  - `ClassWriter(cr, ClassWriter.COMPUTE_MAXS)` ONLY (never `COMPUTE_FRAMES`
    or `EXPAND_FRAMES`).
  - Explicit `FrameNode` matching exact locals/stack.
  - `CheckClassAdapter` + `BasicVerifier` verification on transformed bytecode.
  - Preserves `ZIP_STORED` on nested JARs and strips signature files.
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

TARGET_CLASS = "baunilla/primity/mixins/BlockBehaviorMixin.class"

JAVA_PATCHER = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public class PatchS70PrimityFrame {
    private static final String TARGET_METHOD = "primity$getDestroySpeed";
    private static final String TARGET_DESC =
        "(Lnet/minecraft/world/level/BlockGetter;Lnet/minecraft/core/BlockPos;"
        + "Lorg/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable;)V";
    private static final String BLOCK_OWNER = "net/minecraft/world/level/block/Block";
    private static final String DDT_NAME = "defaultDestroyTime";
    private static final String DDT_DESC = "()F";
    private static final String CIR_OWNER =
        "org/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable";

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n;
        while (cur != null && (cur instanceof LabelNode || cur instanceof LineNumberNode || cur instanceof FrameNode)) {
            cur = cur.getNext();
        }
        return cur;
    }

    private static FrameNode nextFrame(AbstractInsnNode n) {
        AbstractInsnNode cur = n;
        while (cur != null) {
            if (cur instanceof FrameNode fn) {
                return fn;
            }
            if (!(cur instanceof LabelNode || cur instanceof LineNumberNode)) {
                return null;
            }
            cur = cur.getNext();
        }
        return null;
    }

    private static boolean isBlockFloatAppend(FrameNode fn) {
        return fn != null
                && fn.type == Opcodes.F_APPEND
                && fn.local != null
                && fn.local.size() == 2
                && BLOCK_OWNER.equals(fn.local.get(0))
                && Integer.valueOf(Opcodes.FLOAT).equals(fn.local.get(1));
    }

    private static boolean isSameFrame(FrameNode fn) {
        return fn != null && fn.type == Opcodes.F_SAME;
    }

    private static FrameNode[] locateFrames(MethodNode mn) {
        JumpInsnNode guardIfge = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && BLOCK_OWNER.equals(mi.owner)
                    && DDT_NAME.equals(mi.name)
                    && DDT_DESC.equals(mi.desc)) {
                AbstractInsnNode n1 = nextReal(mi.getNext());
                AbstractInsnNode n2 = n1 == null ? null : nextReal(n1.getNext());
                AbstractInsnNode n3 = n2 == null ? null : nextReal(n2.getNext());
                AbstractInsnNode n4 = n3 == null ? null : nextReal(n3.getNext());
                if (n1 != null && n1.getOpcode() == Opcodes.FCONST_0
                        && n2 != null && n2.getOpcode() == Opcodes.FCMPL
                        && n3 instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFGE
                        && n4 != null && n4.getOpcode() == Opcodes.RETURN) {
                    guardIfge = ji;
                    break;
                }
            }
        }
        if (guardIfge == null) {
            throw new IllegalStateException("PR #1356 guard not found in " + TARGET_METHOD);
        }
        FrameNode contFrame = nextFrame(guardIfge.label);
        if (contFrame == null) {
            throw new IllegalStateException("Missing FrameNode at guard continuation label");
        }

        FrameNode exitFrame = null;
        for (AbstractInsnNode n = contFrame.getNext(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                    && CIR_OWNER.equals(mi.owner)
                    && "setReturnValue".equals(mi.name)) {
                exitFrame = nextFrame(mi.getNext());
                break;
            }
        }
        if (exitFrame == null) {
            throw new IllegalStateException("Missing FrameNode after setReturnValue");
        }
        return new FrameNode[] { contFrame, exitFrame };
    }

    private static void verifyClass(byte[] bytes) throws Exception {
        ClassReader cr = new ClassReader(bytes);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        for (MethodNode mn : cn.methods) {
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            analyzer.analyze(cn.name, mn);
        }
        CheckClassAdapter.verify(new ClassReader(bytes), false, new java.io.PrintWriter(System.err));
    }

    public static void main(String[] args) throws Exception {
        if (args.length < 2) {
            System.exit(2);
        }
        String mode = args[0];
        byte[] raw = Files.readAllBytes(Path.of(args[1]));
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        MethodNode target = null;
        for (MethodNode mn : cn.methods) {
            if (TARGET_METHOD.equals(mn.name) && TARGET_DESC.equals(mn.desc)) {
                target = mn;
                break;
            }
        }
        if (target == null) {
            throw new IllegalStateException("Missing method " + TARGET_METHOD + TARGET_DESC);
        }

        FrameNode[] frames = locateFrames(target);
        FrameNode contFrame = frames[0];
        FrameNode exitFrame = frames[1];
        boolean fixed = isBlockFloatAppend(contFrame) && isSameFrame(exitFrame);

        if ("check".equals(mode)) {
            System.out.println(fixed ? "PATCHED" : "UNPATCHED");
            System.exit(fixed ? 0 : 1);
        }
        if (!"apply".equals(mode) || args.length < 3) {
            System.exit(2);
        }
        if (fixed) {
            System.out.println("ALREADY_PATCHED");
            return;
        }
        if (!isSameFrame(contFrame) || !isBlockFloatAppend(exitFrame)) {
            throw new IllegalStateException(
                "Unexpected frame pair: contType=" + contFrame.type + " exitType=" + exitFrame.type);
        }

        target.instructions.set(
            contFrame,
            new FrameNode(Opcodes.F_APPEND, 2, new Object[] { BLOCK_OWNER, Opcodes.FLOAT }, 0, null));
        target.instructions.set(
            exitFrame,
            new FrameNode(Opcodes.F_SAME, 0, null, 0, null));

        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClass(out);
        Files.write(Path.of(args[2]), out);
        System.out.println("PATCHED_OK");
    }
}
"""


def _run_asm(mode: str, raw_class: bytes, asm_dir: str | None) -> tuple[int, str, bytes | None]:
    javac_exe, java_exe = find_java_tools()
    asm_cp = find_asm_classpath(asm_dir)
    with tempfile.TemporaryDirectory(prefix="oalgo_s70_primity_frame_") as td:
        tdir = Path(td)
        src = tdir / "PatchS70PrimityFrame.java"
        in_file = tdir / "in.class"
        out_file = tdir / "out.class"
        src.write_text(JAVA_PATCHER, encoding="utf-8")
        in_file.write_bytes(raw_class)

        subprocess.run([javac_exe, "--release", "25", "-cp", asm_cp, str(src)], check=True)
        run_cp = f"{tdir}{os.pathsep}{asm_cp}"
        cmd = [java_exe, "-cp", run_cp, "PatchS70PrimityFrame", mode, str(in_file)]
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
        return 0, f"[OK] Patched: {jar_path} ({TARGET_CLASS} frames fixed)"
    if rc == 1:
        return 1, f"[UNPATCHED] {jar_path}: {TARGET_CLASS} has invalid StackMapTable frame from PR #1356"
    return 2, f"[ERR] {msg}"


def apply_jar(jar_path: Path, asm_dir: str | None) -> tuple[int, str]:
    with zipfile.ZipFile(jar_path, "r") as zf:
        if TARGET_CLASS not in zf.namelist():
            return 2, f"[ERR] Missing target class: {TARGET_CLASS}"
        raw = zf.read(TARGET_CLASS)

    rc, msg, patched_bytes = _run_asm("apply", raw, asm_dir)
    if rc != 0:
        return 2, f"[ERR] ASM transform failed: {msg}"
    if msg == "ALREADY_PATCHED":
        return 0, f"[ALREADY_PATCHED] {jar_path} (sha256={sha256_file(jar_path)})"
    if patched_bytes is None:
        return 2, f"[ERR] ASM transform produced no output: {msg}"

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
        description="Idempotent ASM patcher fixing PR #1356 StackMapTable frame bug in Primity BlockBehaviorMixin."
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
