#!/usr/bin/env python3
"""s70-fix-9: Make FTB Ultimine ShapeRegistry.register() idempotent per shape ID (MC 26.4).

Root cause (observed in live client latest.log on 2nd integrated server start in same JVM):
  FTBUltimineNeoForge.onServerStarting() invokes FTBUltimine.commonSetup(false) on
  every server start, re-posting RegisterShapeEvent into the static
  ShapeRegistry.SERVER_INSTANCE without checking for already-registered shape IDs
  or resetting on server stop. On the 2nd+ integrated SP world load:
    1. ShapeRegistry.shapesList appends duplicate copies of all 6 built-in shapes
       (shapeCount() grows 6 -> 12 -> 18 ...).
    2. ShapeRegistry.register(new ShapelessShape()) sees defaultShape already set
       to ftbultimine:shapeless and logs:
         WARN: default shape already set to ftbultimine:shapeless! ignoring attempt
               to make ftbultimine:shapeless default

Fix (idempotent, minimal, single-class OW2 ASM 9.x patch):
  Transforms dev/ftb/mods/ftbultimine/shape/ShapeRegistry.class using
  ClassReader(raw) (flag 0, NO EXPAND_FRAMES) and ClassWriter(cr, COMPUTE_MAXS)
  ONLY (NO COMPUTE_FRAMES), emitting explicit F_NEW frames at every branch target
  and verifying with CheckClassAdapter + BasicVerifier:
    - Returns early if shape == null.
    - Returns early if shapesList already contains the same Shape instance or a
      Shape whose Identifier (getName()) equals shape.getName().
      (CopyOnWriteArrayList snapshot iterator -> thread-safe, zero CME/IOOBE.)
    - Preserves genuine conflict warnings verbatim: registering a DIFFERENT shape
      ID with isDefault() == true when defaultShape is already set still logs
      "default shape already set to {}! ignoring attempt to make {} default".
    - Leaves shapesList untouched on first registration (exact same order/behavior).
    - Adds synthetic marker field `oalgo$shapeDedupV1` (Z, static final).

Supports both standalone `ftb-ultimine-neoforge-26.4.0.6.jar` and fused
`FTB-Suite-26.4.jar` (or a mods directory containing either). Strips JAR
signatures (.SF/.RSA/.DSA/.EC) and preserves ZIP_STORED for META-INF/jarjar/*.jar.

Usage:
  py -3.14 -B port/tools/patch_s70_ftbultimine_default_shape_26_4.py --check <jar-or-dir>
  py -3.14 -B port/tools/patch_s70_ftbultimine_default_shape_26_4.py --apply <jar-or-dir>
Exit code: 0 patched / already applied, 1 missing (--check), 2 error.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import zipfile
import zlib
from pathlib import Path

from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
)

TARGET_CLASS = "dev/ftb/mods/ftbultimine/shape/ShapeRegistry.class"
MARKER_FIELD = "oalgo$shapeDedupV1"
MARKER_BYTES = MARKER_FIELD.encode("ascii")
PREFERRED_JARS = (
    "ftb-ultimine-neoforge-26.4.0.6.jar",
    "FTB-Suite-26.4.jar",
)
DEFLATE_LEVEL = 6
ENTRY_TIME = (2026, 4, 1, 0, 0, 0)

JAVA_SRC = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public final class PatchFtbUltimineDefaultShape {
    static final String SHAPE_REG = "dev/ftb/mods/ftbultimine/shape/ShapeRegistry";
    static final String SHAPE = "dev/ftb/mods/ftbultimine/api/shape/Shape";
    static final String IDENT = "net/minecraft/resources/Identifier";
    static final String FTB_ULTIMINE = "dev/ftb/mods/ftbultimine/FTBUltimine";
    static final String LOGGER = "org/apache/logging/log4j/Logger";
    static final String LIST = "java/util/List";
    static final String ITER = "java/util/Iterator";
    static final String OBJECT = "java/lang/Object";
    static final String MARKER = "oalgo$shapeDedupV1";
    static final String WARN_MSG = "default shape already set to {}! ignoring attempt to make {} default";
    static final String REGISTER_DESC = "(L" + SHAPE + ";)V";

    static void emitPatchedRegister(MethodVisitor mv) {
        mv.visitCode();

        // Locals: [0: ShapeRegistry, 1: Shape]
        Label lNotNull = new Label();
        Label lLoop = new Label();
        Label lCheckName = new Label();
        Label lDoAdd = new Label();
        Label lSetDefault = new Label();
        Label lDone = new Label();

        // if (shape == null) return;
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitJumpInsn(Opcodes.IFNONNULL, lNotNull);
        mv.visitInsn(Opcodes.RETURN);

        // Identifier name = shape.getName();
        // Iterator it = this.shapesList.iterator();
        mv.visitLabel(lNotNull);
        mv.visitFrame(Opcodes.F_NEW, 2, new Object[] { SHAPE_REG, SHAPE }, 0, new Object[0]);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitMethodInsn(Opcodes.INVOKEINTERFACE, SHAPE, "getName", "()L" + IDENT + ";", true);
        mv.visitVarInsn(Opcodes.ASTORE, 2);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitFieldInsn(Opcodes.GETFIELD, SHAPE_REG, "shapesList", "L" + LIST + ";");
        mv.visitMethodInsn(Opcodes.INVOKEINTERFACE, LIST, "iterator", "()L" + ITER + ";", true);
        mv.visitVarInsn(Opcodes.ASTORE, 3);

        // while (it.hasNext()) {
        mv.visitLabel(lLoop);
        mv.visitFrame(Opcodes.F_NEW, 4, new Object[] { SHAPE_REG, SHAPE, IDENT, ITER }, 0, new Object[0]);
        mv.visitVarInsn(Opcodes.ALOAD, 3);
        mv.visitMethodInsn(Opcodes.INVOKEINTERFACE, ITER, "hasNext", "()Z", true);
        mv.visitJumpInsn(Opcodes.IFEQ, lDoAdd);

        // Shape existing = (Shape) it.next();
        mv.visitVarInsn(Opcodes.ALOAD, 3);
        mv.visitMethodInsn(Opcodes.INVOKEINTERFACE, ITER, "next", "()L" + OBJECT + ";", true);
        mv.visitTypeInsn(Opcodes.CHECKCAST, SHAPE);
        mv.visitVarInsn(Opcodes.ASTORE, 4);

        // if (existing == shape) return;
        mv.visitVarInsn(Opcodes.ALOAD, 4);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitJumpInsn(Opcodes.IF_ACMPNE, lCheckName);
        mv.visitInsn(Opcodes.RETURN);

        // if (name != null && name.equals(existing.getName())) return;
        mv.visitLabel(lCheckName);
        mv.visitFrame(Opcodes.F_NEW, 5, new Object[] { SHAPE_REG, SHAPE, IDENT, ITER, SHAPE }, 0, new Object[0]);
        mv.visitVarInsn(Opcodes.ALOAD, 2);
        mv.visitJumpInsn(Opcodes.IFNULL, lLoop);
        mv.visitVarInsn(Opcodes.ALOAD, 2);
        mv.visitVarInsn(Opcodes.ALOAD, 4);
        mv.visitMethodInsn(Opcodes.INVOKEINTERFACE, SHAPE, "getName", "()L" + IDENT + ";", true);
        mv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, IDENT, "equals", "(L" + OBJECT + ";)Z", false);
        mv.visitJumpInsn(Opcodes.IFEQ, lLoop);
        mv.visitInsn(Opcodes.RETURN);

        // this.shapesList.add(shape);
        mv.visitLabel(lDoAdd);
        mv.visitFrame(Opcodes.F_NEW, 2, new Object[] { SHAPE_REG, SHAPE }, 0, new Object[0]);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitFieldInsn(Opcodes.GETFIELD, SHAPE_REG, "shapesList", "L" + LIST + ";");
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitMethodInsn(Opcodes.INVOKEINTERFACE, LIST, "add", "(L" + OBJECT + ";)Z", true);
        mv.visitInsn(Opcodes.POP);

        // if (shape.isDefault()) {
        //   if (this.defaultShape != null) {
        //     FTBUltimine.LOGGER.warn(WARN_MSG, this.defaultShape.getName(), shape.getName());
        //   } else {
        //     this.defaultShape = shape;
        //   }
        // }
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitMethodInsn(Opcodes.INVOKEINTERFACE, SHAPE, "isDefault", "()Z", true);
        mv.visitJumpInsn(Opcodes.IFEQ, lDone);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitFieldInsn(Opcodes.GETFIELD, SHAPE_REG, "defaultShape", "L" + SHAPE + ";");
        mv.visitJumpInsn(Opcodes.IFNULL, lSetDefault);
        mv.visitFieldInsn(Opcodes.GETSTATIC, FTB_ULTIMINE, "LOGGER", "L" + LOGGER + ";");
        mv.visitLdcInsn(WARN_MSG);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitFieldInsn(Opcodes.GETFIELD, SHAPE_REG, "defaultShape", "L" + SHAPE + ";");
        mv.visitMethodInsn(Opcodes.INVOKEINTERFACE, SHAPE, "getName", "()L" + IDENT + ";", true);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitMethodInsn(Opcodes.INVOKEINTERFACE, SHAPE, "getName", "()L" + IDENT + ";", true);
        mv.visitMethodInsn(Opcodes.INVOKEINTERFACE, LOGGER, "warn", "(Ljava/lang/String;L" + OBJECT + ";L" + OBJECT + ";)V", true);
        mv.visitJumpInsn(Opcodes.GOTO, lDone);

        mv.visitLabel(lSetDefault);
        mv.visitFrame(Opcodes.F_NEW, 2, new Object[] { SHAPE_REG, SHAPE }, 0, new Object[0]);
        mv.visitVarInsn(Opcodes.ALOAD, 0);
        mv.visitVarInsn(Opcodes.ALOAD, 1);
        mv.visitFieldInsn(Opcodes.PUTFIELD, SHAPE_REG, "defaultShape", "L" + SHAPE + ";");

        mv.visitLabel(lDone);
        mv.visitFrame(Opcodes.F_NEW, 2, new Object[] { SHAPE_REG, SHAPE }, 0, new Object[0]);
        mv.visitInsn(Opcodes.RETURN);
        mv.visitMaxs(4, 5);
        mv.visitEnd();
    }

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            throw new IllegalArgumentException("Expected <check|apply> <inClass> <outClass>");
        }
        String mode = args[0];
        byte[] raw = Files.readAllBytes(Path.of(args[1]));

        // Pre-validate expected upstream ShapeRegistry shape (fail closed on drift).
        ClassReader probeCr = new ClassReader(raw);
        ClassNode probe = new ClassNode(Opcodes.ASM9);
        probeCr.accept(probe, 0);
        if (!SHAPE_REG.equals(probe.name)) {
            throw new IllegalStateException("Unexpected class: " + probe.name);
        }
        boolean hasMarker = false;
        for (FieldNode f : probe.fields) {
            if (MARKER.equals(f.name)) {
                hasMarker = true;
            }
        }
        boolean foundRegister = false;
        boolean foundWarn = false;
        for (MethodNode m : probe.methods) {
            if ("register".equals(m.name) && REGISTER_DESC.equals(m.desc)) {
                foundRegister = true;
                for (AbstractInsnNode insn = m.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                    if (insn instanceof LdcInsnNode ldc && WARN_MSG.equals(ldc.cst)) {
                        foundWarn = true;
                    }
                }
            }
        }
        if (!foundRegister || !foundWarn) {
            throw new IllegalStateException("Expected ShapeRegistry.register() with default-shape WARN not found");
        }
        if (hasMarker) {
            System.out.println("ALREADY_PATCHED");
            return;
        }
        if ("check".equals(mode)) {
            System.out.println("UNPATCHED");
            System.exit(1);
        }
        if (!"apply".equals(mode)) {
            throw new IllegalArgumentException("Unknown mode: " + mode);
        }

        // HARD INVARIANT: ClassReader flag 0 (NO EXPAND_FRAMES) + ClassWriter(cr, COMPUTE_MAXS) ONLY.
        ClassReader cr = new ClassReader(raw);
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        ClassVisitor cv = new ClassVisitor(Opcodes.ASM9, cw) {
            private boolean markerSeen = false;
            private boolean registerReplaced = false;

            @Override
            public FieldVisitor visitField(int access, String name, String desc, String sig, Object val) {
                if (MARKER.equals(name)) {
                    markerSeen = true;
                }
                return super.visitField(access, name, desc, sig, val);
            }

            @Override
            public MethodVisitor visitMethod(int access, String name, String desc, String sig, String[] exceptions) {
                MethodVisitor mv = super.visitMethod(access, name, desc, sig, exceptions);
                if ("register".equals(name) && REGISTER_DESC.equals(desc)) {
                    registerReplaced = true;
                    emitPatchedRegister(mv);
                    return null;
                }
                return mv;
            }

            @Override
            public void visitEnd() {
                if (!registerReplaced) {
                    throw new IllegalStateException("register(Shape) not visited");
                }
                if (!markerSeen) {
                    super.visitField(
                        Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                        MARKER,
                        "Z",
                        null,
                        Boolean.TRUE
                    ).visitEnd();
                }
                super.visitEnd();
            }
        };

        cr.accept(cv, 0);
        byte[] out = cw.toByteArray();

        // CheckClassAdapter + BasicVerifier verification on emitted bytecode.
        ClassWriter chkCw = new ClassWriter(0);
        new ClassReader(out).accept(new CheckClassAdapter(chkCw, true), 0);
        ClassNode vn = new ClassNode(Opcodes.ASM9);
        new ClassReader(out).accept(vn, 0);
        for (MethodNode mn : vn.methods) {
            try {
                new Analyzer<>(new BasicVerifier()).analyze(vn.name, mn);
            } catch (Exception ex) {
                throw new IllegalStateException(
                    "BasicVerifier failed for " + vn.name + "." + mn.name + mn.desc + ": " + ex.getMessage(),
                    ex
                );
            }
        }
        Files.write(Path.of(args[2]), out);
        System.out.println("PATCHED");
    }
}
"""


def has_target_class(jar_path: Path) -> bool:
    if not jar_path.is_file() or jar_path.suffix.lower() != ".jar":
        return False
    try:
        with zipfile.ZipFile(jar_path, "r") as zf:
            return TARGET_CLASS in zf.namelist()
    except zipfile.BadZipFile:
        return False


def resolve_target_jar(target: Path) -> Path | None:
    if target.is_file():
        return target if has_target_class(target) else None
    if target.is_dir():
        for name in PREFERRED_JARS:
            cand = target / name
            if has_target_class(cand):
                return cand
        for cand in sorted(target.glob("*.jar")):
            if has_target_class(cand):
                return cand
    return None


def compile_helper(tmp: Path, asm_cp: str) -> tuple[str, str]:
    javac, java = find_java_tools()
    src = tmp / "PatchFtbUltimineDefaultShape.java"
    src.write_text(JAVA_SRC, encoding="utf-8", newline="\n")
    res = subprocess.run(
        [javac, "--release", "25", "-proc:none", "-cp", asm_cp, "-d", str(tmp), str(src)],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stdout}\n{res.stderr}")
    return java, f"{tmp}{os.pathsep}{asm_cp}"


def rewrite_jar_clean(jar_path: Path, replacements: dict[str, bytes]) -> None:
    out_fd, out_name = tempfile.mkstemp(prefix=".s70_ftb_", suffix=".jar", dir=str(jar_path.parent))
    os.close(out_fd)
    out_path = Path(out_name)
    try:
        expected: list[tuple[str, int, int, int]] = []
        seen: set[str] = set()
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(out_path, "w") as zout:
            for info in zin.infolist():
                if is_signature_entry(info.filename):
                    continue
                if info.filename in seen:
                    continue
                seen.add(info.filename)
                data = replacements.get(info.filename)
                if data is None:
                    data = zin.read(info.filename)
                fn_low = info.filename.lower()
                is_jij = fn_low.startswith("meta-inf/jarjar/") and fn_low.endswith(".jar")
                zi = zipfile.ZipInfo(info.filename, date_time=info.date_time or ENTRY_TIME)
                zi.external_attr = info.external_attr
                if info.is_dir():
                    zi.compress_type = zipfile.ZIP_STORED
                    zout.writestr(zi, b"")
                    expected.append((zi.filename, 0, 0, zipfile.ZIP_STORED))
                elif is_jij or info.compress_type == zipfile.ZIP_STORED:
                    zi.compress_type = zipfile.ZIP_STORED
                    zout.writestr(zi, data, compress_type=zipfile.ZIP_STORED)
                    expected.append((zi.filename, len(data), zlib.crc32(data) & 0xFFFFFFFF, zipfile.ZIP_STORED))
                else:
                    zi.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(zi, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL)
                    expected.append((zi.filename, len(data), zlib.crc32(data) & 0xFFFFFFFF, zipfile.ZIP_DEFLATED))

        with zipfile.ZipFile(out_path, "r") as zv:
            bad = zv.testzip()
            if bad is not None:
                raise RuntimeError(f"testzip failed on {bad}")
            actual = [(i.filename, i.file_size, i.CRC & 0xFFFFFFFF, i.compress_type) for i in zv.infolist()]
            if actual != expected:
                raise RuntimeError("Archive entry verification mismatch")
        atomic_replace(out_path, jar_path)
    finally:
        if out_path.exists():
            try:
                out_path.unlink()
            except OSError:
                pass


def process_jar(jar_path: Path, apply: bool, asm_dir: str | None) -> int:
    with zipfile.ZipFile(jar_path, "r") as zf:
        raw = zf.read(TARGET_CLASS)

    if not apply:
        # Fast read-only bytecode marker check first; still validate with ASM when marker present.
        if MARKER_BYTES not in raw:
            print(f"UNPATCHED: {jar_path} (missing {MARKER_FIELD})")
            return 1

    asm_cp = find_asm_classpath(asm_dir)
    with tempfile.TemporaryDirectory(prefix="s70_ftb_") as td:
        tmp = Path(td)
        java, cp = compile_helper(tmp, asm_cp)
        in_cls = tmp / "ShapeRegistry.in.class"
        out_cls = tmp / "ShapeRegistry.out.class"
        in_cls.write_bytes(raw)
        mode = "apply" if apply else "check"
        res = subprocess.run(
            [java, "-Xverify:all", "-cp", cp, "PatchFtbUltimineDefaultShape", mode, str(in_cls), str(out_cls)],
            capture_output=True,
            text=True,
        )
        out_txt = (res.stdout or "").strip()
        err_txt = (res.stderr or "").strip()
        if mode == "check":
            if res.returncode == 0 and out_txt == "ALREADY_PATCHED":
                print(f"OK: {jar_path} ({MARKER_FIELD} present)")
                return 0
            if res.returncode == 1 and out_txt == "UNPATCHED":
                print(f"UNPATCHED: {jar_path}")
                return 1
            print(f"ERROR: {jar_path}: {out_txt} {err_txt}".strip(), file=sys.stderr)
            return 2

        if res.returncode != 0:
            print(f"ERROR: {jar_path}: {out_txt} {err_txt}".strip(), file=sys.stderr)
            return 2
        if out_txt == "ALREADY_PATCHED":
            print(f"ALREADY_PATCHED: {jar_path}")
            return 0
        new_bytes = out_cls.read_bytes()
        if new_bytes == raw:
            print(f"ALREADY_PATCHED: {jar_path}")
            return 0
        rewrite_jar_clean(jar_path, {TARGET_CLASS: new_bytes})
        print(f"PATCHED: {jar_path} ({TARGET_CLASS}: {len(raw)} -> {len(new_bytes)} B)")
        return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Make FTB Ultimine ShapeRegistry.register() idempotent per shape ID.")
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", metavar="JAR_OR_DIR", help="Read-only check (exit 0 if patched, 1 if unpatched)")
    mode.add_argument("--apply", metavar="JAR_OR_DIR", help="Apply patch in place (idempotent)")
    ap.add_argument("--asm-dir", default=None, help="Optional directory containing OW2 ASM 9 JARs")
    args = ap.parse_args(argv)

    raw_target = Path(args.apply if args.apply else args.check)
    jar = resolve_target_jar(raw_target)
    if jar is None:
        print(f"ERROR: No JAR containing {TARGET_CLASS} found at {raw_target}", file=sys.stderr)
        return 2
    try:
        return process_jar(jar, apply=bool(args.apply), asm_dir=args.asm_dir)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
