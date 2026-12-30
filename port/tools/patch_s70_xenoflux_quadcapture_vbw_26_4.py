#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for xenoflux-1.0.0.jar.

Fixes Sodium WARN observed in client logs:
  Class com.triptech.xenoflux.client.codex.Codex3DMultiblockWidget$QuadCaptureBuffer
  does not support optimized vertex writing code paths, which may cause reduced
  rendering performance

Root cause:
  Sodium 0.9.4 `VertexConsumerUtils.convertOrLog()` checks
  `VertexBufferWriter.sodium$tryOf(consumer)` (`consumer instanceof VertexBufferWriter w
  && w.sodium$canUseIntrinsics()`). `Codex3DMultiblockWidget$QuadCaptureBuffer` only
  implemented `com.mojang.blaze3d.vertex.VertexConsumer`.

Fix (1 client-only class):
  - Adds interface `net/caffeinemc/mods/sodium/api/vertex/buffer/VertexBufferWriter`.
  - Adds `private static int oalgo$elemOffset(VertexFormat, String)`.
  - Adds `public boolean sodium$canUseIntrinsics()` returning `true`.
  - Adds `public void sodium$push(MemoryStack, long, int, VertexFormat)` reading
    `Position` (3x float32), optional `UV0` (2x float32), and optional `Normal`
    (3x snorm int8 / 127.0f) via `org.lwjgl.system.MemoryUtil` into the existing
    `curX/Y/Z/U/V/Nx/Ny/Nz` fields and committing each vertex via the existing
    `flushPendingVertex()` helper (100% parity with `addVertex(...)`, including
    any previously pending vertex and quad bounding-box UV logic).

Invariants:
  - OW2 ASM `ClassWriter(ClassWriter.COMPUTE_MAXS)` ONLY (never `COMPUTE_FRAMES` / `EXPAND_FRAMES`).
  - Explicit `FrameNode(Opcodes.F_NEW, ...)` matching exact JVM local slots at every target.
  - Verified with `CheckClassAdapter`, `BasicVerifier`, `major <= 69`, and binary duplicate
    `(name, desc)` member checks.
  - Preserves `ZIP_STORED` on nested JARs (`META-INF/jarjar/*.jar`, `META-INF/jars/*.jar`)
    and directories; strips `.SF/.RSA/.DSA/.EC` signature entries; atomic replace.

Usage:
  py -3.14 port/tools/patch_s70_xenoflux_quadcapture_vbw_26_4.py --check <jar_or_dir> [--asm-dir <dir>]
  py -3.14 port/tools/patch_s70_xenoflux_quadcapture_vbw_26_4.py --apply <jar_or_dir> [--asm-dir <dir>]
Exit code: 0 up-to-date or patched, 1 pending changes (--check), 2 error.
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
    write_zip_entry,
)

TARGET_JAR = "xenoflux-1.0.0.jar"
TARGET_ENTRY = "com/triptech/xenoflux/client/codex/Codex3DMultiblockWidget$QuadCaptureBuffer.class"

JAVA_SRC = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchXenoFluxQuadCaptureVbw {
    static final String OWNER = "com/triptech/xenoflux/client/codex/Codex3DMultiblockWidget$QuadCaptureBuffer";
    static final String VBW = "net/caffeinemc/mods/sodium/api/vertex/buffer/VertexBufferWriter";
    static final String MEM_STACK = "org/lwjgl/system/MemoryStack";
    static final String MEM_UTIL = "org/lwjgl/system/MemoryUtil";
    static final String VF = "com/mojang/blaze3d/vertex/VertexFormat";
    static final String VFE = "com/mojang/blaze3d/vertex/VertexFormatElement";

    static final String INTRINSICS_NAME = "sodium$canUseIntrinsics";
    static final String INTRINSICS_DESC = "()Z";
    static final String OFFSET_NAME = "oalgo$elemOffset";
    static final String OFFSET_DESC = "(L" + VF + ";Ljava/lang/String;)I";
    static final String PUSH_NAME = "sodium$push";
    static final String PUSH_DESC = "(L" + MEM_STACK + ";JIL" + VF + ";)V";

    static void verify(byte[] bytes) {
        int major = ((bytes[6] & 0xFF) << 8) | (bytes[7] & 0xFF);
        if (major > Opcodes.V25) {
            throw new IllegalStateException("Class major version > 69: " + major);
        }
        ClassNode vn = new ClassNode();
        new ClassReader(bytes).accept(new CheckClassAdapter(vn, false), 0);
        Set<String> seenFields = new HashSet<>();
        for (FieldNode f : vn.fields) {
            if (!seenFields.add(f.name + ":" + f.desc)) {
                throw new IllegalStateException("Duplicate field: " + f.name + ":" + f.desc);
            }
        }
        Set<String> seenMethods = new HashSet<>();
        for (MethodNode m : vn.methods) {
            if (!seenMethods.add(m.name + m.desc)) {
                throw new IllegalStateException("Duplicate method: " + m.name + m.desc);
            }
            if ((m.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0 || m.instructions.size() == 0) {
                continue;
            }
            try {
                new Analyzer<>(new BasicVerifier()).analyze(vn.name, m);
            } catch (AnalyzerException e) {
                throw new IllegalStateException(
                    "BasicVerifier failed on " + vn.name + "." + m.name + m.desc + ": " + e.getMessage(), e);
            }
        }
    }

    static boolean hasField(ClassNode cn, String name, String desc) {
        for (FieldNode f : cn.fields) {
            if (name.equals(f.name) && desc.equals(f.desc)) return true;
        }
        return false;
    }

    static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) return true;
        }
        return false;
    }

    static MethodNode buildCanUseIntrinsics() {
        MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC, INTRINSICS_NAME, INTRINSICS_DESC, null, null);
        m.instructions.add(new InsnNode(Opcodes.ICONST_1));
        m.instructions.add(new InsnNode(Opcodes.IRETURN));
        return m;
    }

    static MethodNode buildElemOffset() {
        MethodNode m = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, OFFSET_NAME, OFFSET_DESC, null, null);
        InsnList ins = m.instructions;
        LabelNode lNotNull = new LabelNode();
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VF, "getElement", "(Ljava/lang/String;)L" + VFE + ";", false));
        ins.add(new VarInsnNode(Opcodes.ASTORE, 2));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new JumpInsnNode(Opcodes.IFNONNULL, lNotNull));
        ins.add(new InsnNode(Opcodes.ICONST_M1));
        ins.add(new InsnNode(Opcodes.IRETURN));
        ins.add(lNotNull);
        ins.add(new FrameNode(Opcodes.F_NEW, 3, new Object[] { VF, "java/lang/String", VFE }, 0, new Object[] {}));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VFE, "offset", "()I", false));
        ins.add(new InsnNode(Opcodes.IRETURN));
        return m;
    }

    static void emitElemOffsetLookup(InsnList ins, String elemName, int slot) {
        ins.add(new VarInsnNode(Opcodes.ALOAD, 5));
        ins.add(new LdcInsnNode(elemName));
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, OFFSET_NAME, OFFSET_DESC, false));
        ins.add(new VarInsnNode(Opcodes.ISTORE, slot));
    }

    static void emitFloatFieldRead(InsnList ins, String fieldName, long byteOff) {
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new VarInsnNode(Opcodes.LLOAD, 13));
        if (byteOff != 0L) {
            ins.add(new LdcInsnNode(byteOff));
            ins.add(new InsnNode(Opcodes.LADD));
        }
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MEM_UTIL, "memGetFloat", "(J)F", false));
        ins.add(new FieldInsnNode(Opcodes.PUTFIELD, OWNER, fieldName, "F"));
    }

    static void emitNormalFieldRead(InsnList ins, String fieldName, long byteOff) {
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new VarInsnNode(Opcodes.LLOAD, 13));
        if (byteOff != 0L) {
            ins.add(new LdcInsnNode(byteOff));
            ins.add(new InsnNode(Opcodes.LADD));
        }
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MEM_UTIL, "memGetByte", "(J)B", false));
        ins.add(new InsnNode(Opcodes.I2F));
        ins.add(new LdcInsnNode(127.0f));
        ins.add(new InsnNode(Opcodes.FDIV));
        ins.add(new FieldInsnNode(Opcodes.PUTFIELD, OWNER, fieldName, "F"));
    }

    static MethodNode buildSodiumPush() {
        // Local slots (long occupies 2 JVM slots, 1 entry in ASM F_NEW locals array):
        //   0: this (OWNER)
        //   1: stack (MemoryStack)
        //   2..3: ptr (long)
        //   4: count (int)
        //   5: format (VertexFormat)
        //   6: stride (int)
        //   7: posOff (int)
        //   8: uv0Off (int)
        //   9: nrmOff (int)
        //   10..11: vptr (long)
        //   12: i (int)
        //   13..14: addr (long)
        MethodNode m = new MethodNode(Opcodes.ACC_PUBLIC, PUSH_NAME, PUSH_DESC, null, null);
        InsnList ins = m.instructions;

        Object[] entryLocals = { OWNER, MEM_STACK, Opcodes.LONG, Opcodes.INTEGER, VF };
        Object[] strideLocals = { OWNER, MEM_STACK, Opcodes.LONG, Opcodes.INTEGER, VF, Opcodes.INTEGER };
        Object[] posLocals = { OWNER, MEM_STACK, Opcodes.LONG, Opcodes.INTEGER, VF, Opcodes.INTEGER, Opcodes.INTEGER };
        Object[] loopHeadLocals = {
            OWNER, MEM_STACK, Opcodes.LONG, Opcodes.INTEGER, VF,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.LONG, Opcodes.INTEGER
        };
        Object[] loopBodyLocals = {
            OWNER, MEM_STACK, Opcodes.LONG, Opcodes.INTEGER, VF,
            Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER,
            Opcodes.LONG, Opcodes.INTEGER, Opcodes.LONG
        };

        LabelNode lRet = new LabelNode();
        LabelNode lBadStride = new LabelNode();
        LabelNode lNoPos = new LabelNode();
        LabelNode lLoopHead = new LabelNode();
        LabelNode lSkipUv0 = new LabelNode();
        LabelNode lSkipNrm = new LabelNode();
        LabelNode lDone = new LabelNode();

        // if (count <= 0 || ptr == 0L || format == null) return;
        ins.add(new VarInsnNode(Opcodes.ILOAD, 4));
        ins.add(new JumpInsnNode(Opcodes.IFLE, lRet));
        ins.add(new VarInsnNode(Opcodes.LLOAD, 2));
        ins.add(new InsnNode(Opcodes.LCONST_0));
        ins.add(new InsnNode(Opcodes.LCMP));
        ins.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 5));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, lRet));

        // int stride = format.getVertexSize(); if (stride <= 0) return;
        ins.add(new VarInsnNode(Opcodes.ALOAD, 5));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, VF, "getVertexSize", "()I", false));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 6));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 6));
        ins.add(new JumpInsnNode(Opcodes.IFLE, lBadStride));

        // int posOff = oalgo$elemOffset(format, "Position"); if (posOff < 0) return;
        emitElemOffsetLookup(ins, "Position", 7);
        ins.add(new VarInsnNode(Opcodes.ILOAD, 7));
        ins.add(new JumpInsnNode(Opcodes.IFLT, lNoPos));

        // int uv0Off = oalgo$elemOffset(format, "UV0");
        // int nrmOff = oalgo$elemOffset(format, "Normal");
        emitElemOffsetLookup(ins, "UV0", 8);
        emitElemOffsetLookup(ins, "Normal", 9);

        // Flush any vertex started via addVertex(x, y, z) before batch push.
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, OWNER, "flushPendingVertex", "()V", false));

        // long vptr = ptr; int i = 0;
        ins.add(new VarInsnNode(Opcodes.LLOAD, 2));
        ins.add(new VarInsnNode(Opcodes.LSTORE, 10));
        ins.add(new InsnNode(Opcodes.ICONST_0));
        ins.add(new VarInsnNode(Opcodes.ISTORE, 12));

        // while (i < count)
        ins.add(lLoopHead);
        ins.add(new FrameNode(Opcodes.F_NEW, loopHeadLocals.length, loopHeadLocals, 0, new Object[] {}));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 12));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 4));
        ins.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lDone));

        // addr = vptr + (long) posOff; read curX, curY, curZ
        ins.add(new VarInsnNode(Opcodes.LLOAD, 10));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 7));
        ins.add(new InsnNode(Opcodes.I2L));
        ins.add(new InsnNode(Opcodes.LADD));
        ins.add(new VarInsnNode(Opcodes.LSTORE, 13));
        emitFloatFieldRead(ins, "curX", 0L);
        emitFloatFieldRead(ins, "curY", 4L);
        emitFloatFieldRead(ins, "curZ", 8L);

        // if (uv0Off >= 0) { addr = vptr + (long) uv0Off; read curU, curV; }
        ins.add(new VarInsnNode(Opcodes.ILOAD, 8));
        ins.add(new JumpInsnNode(Opcodes.IFLT, lSkipUv0));
        ins.add(new VarInsnNode(Opcodes.LLOAD, 10));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 8));
        ins.add(new InsnNode(Opcodes.I2L));
        ins.add(new InsnNode(Opcodes.LADD));
        ins.add(new VarInsnNode(Opcodes.LSTORE, 13));
        emitFloatFieldRead(ins, "curU", 0L);
        emitFloatFieldRead(ins, "curV", 4L);
        ins.add(lSkipUv0);
        ins.add(new FrameNode(Opcodes.F_NEW, loopBodyLocals.length, loopBodyLocals, 0, new Object[] {}));

        // if (nrmOff >= 0) { addr = vptr + (long) nrmOff; read curNx, curNy, curNz; }
        ins.add(new VarInsnNode(Opcodes.ILOAD, 9));
        ins.add(new JumpInsnNode(Opcodes.IFLT, lSkipNrm));
        ins.add(new VarInsnNode(Opcodes.LLOAD, 10));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 9));
        ins.add(new InsnNode(Opcodes.I2L));
        ins.add(new InsnNode(Opcodes.LADD));
        ins.add(new VarInsnNode(Opcodes.LSTORE, 13));
        emitNormalFieldRead(ins, "curNx", 0L);
        emitNormalFieldRead(ins, "curNy", 1L);
        emitNormalFieldRead(ins, "curNz", 2L);
        ins.add(lSkipNrm);
        ins.add(new FrameNode(Opcodes.F_NEW, loopBodyLocals.length, loopBodyLocals, 0, new Object[] {}));

        // this.hasVertexPending = true; this.flushPendingVertex();
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new InsnNode(Opcodes.ICONST_1));
        ins.add(new FieldInsnNode(Opcodes.PUTFIELD, OWNER, "hasVertexPending", "Z"));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, OWNER, "flushPendingVertex", "()V", false));

        // vptr += (long) stride; i++;
        ins.add(new VarInsnNode(Opcodes.LLOAD, 10));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 6));
        ins.add(new InsnNode(Opcodes.I2L));
        ins.add(new InsnNode(Opcodes.LADD));
        ins.add(new VarInsnNode(Opcodes.LSTORE, 10));
        ins.add(new IincInsnNode(12, 1));
        ins.add(new JumpInsnNode(Opcodes.GOTO, lLoopHead));

        ins.add(lDone);
        ins.add(new FrameNode(Opcodes.F_NEW, loopHeadLocals.length, loopHeadLocals, 0, new Object[] {}));
        ins.add(new InsnNode(Opcodes.RETURN));

        ins.add(lNoPos);
        ins.add(new FrameNode(Opcodes.F_NEW, posLocals.length, posLocals, 0, new Object[] {}));
        ins.add(new InsnNode(Opcodes.RETURN));

        ins.add(lBadStride);
        ins.add(new FrameNode(Opcodes.F_NEW, strideLocals.length, strideLocals, 0, new Object[] {}));
        ins.add(new InsnNode(Opcodes.RETURN));

        ins.add(lRet);
        ins.add(new FrameNode(Opcodes.F_NEW, entryLocals.length, entryLocals, 0, new Object[] {}));
        ins.add(new InsnNode(Opcodes.RETURN));

        return m;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        byte[] orig = Files.readAllBytes(Path.of(args[1]));
        ClassReader cr = new ClassReader(orig);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        if (!OWNER.equals(cn.name)) {
            throw new IllegalStateException("Unexpected class name: " + cn.name);
        }

        boolean hasIface = cn.interfaces.contains(VBW);
        boolean hasIntr = hasMethod(cn, INTRINSICS_NAME, INTRINSICS_DESC);
        boolean hasOff = hasMethod(cn, OFFSET_NAME, OFFSET_DESC);
        boolean hasPush = hasMethod(cn, PUSH_NAME, PUSH_DESC);
        if (hasIface && hasIntr && hasOff && hasPush) {
            verify(orig);
            System.out.println("ALREADY_PATCHED");
            return;
        }
        if ("check".equals(mode)) {
            System.out.println("UNPATCHED");
            System.exit(1);
        }
        if (!"apply".equals(mode) || args.length < 3) {
            throw new IllegalArgumentException("Expected: apply <in.class> <out.class>");
        }

        String[] floatFields = { "curX", "curY", "curZ", "curU", "curV", "curNx", "curNy", "curNz" };
        for (String fn : floatFields) {
            if (!hasField(cn, fn, "F")) {
                throw new IllegalStateException("Missing float field " + fn + " in " + OWNER);
            }
        }
        if (!hasField(cn, "hasVertexPending", "Z")) {
            throw new IllegalStateException("Missing field hasVertexPending:Z in " + OWNER);
        }
        if (!hasMethod(cn, "flushPendingVertex", "()V")) {
            throw new IllegalStateException("Missing method flushPendingVertex()V in " + OWNER);
        }

        if (!hasIface) cn.interfaces.add(VBW);
        if (!hasIntr) cn.methods.add(buildCanUseIntrinsics());
        if (!hasOff) cn.methods.add(buildElemOffset());
        if (!hasPush) cn.methods.add(buildSodiumPush());

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] patched = cw.toByteArray();
        verify(patched);
        Files.write(Path.of(args[2]), patched);
        System.out.println("PATCHED");
    }
}
"""


def _should_store(name: str, orig_compress_type: int) -> bool:
    if name.endswith("/"):
        return True
    if name.startswith(("META-INF/jarjar/", "META-INF/jars/")) and name.endswith(".jar"):
        return True
    return orig_compress_type == zipfile.ZIP_STORED


def _resolve_jar(target: Path) -> Path | None:
    if target.is_file():
        return target
    if target.is_dir():
        cand = target / TARGET_JAR
        return cand if cand.is_file() else None
    return None


def _rewrite_jar(jar_path: Path, entry_name: str, new_bytes: bytes) -> None:
    tmp_path = jar_path.with_name(jar_path.name + ".tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin:
            seen: set[str] = set()
            with zipfile.ZipFile(
                tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
            ) as zout:
                for zi in zin.infolist():
                    if is_signature_entry(zi.filename):
                        continue
                    if zi.filename in seen:
                        raise RuntimeError(
                            f"Duplicate ZIP entry in source {jar_path.name}: {zi.filename}"
                        )
                    seen.add(zi.filename)
                    data = new_bytes if zi.filename == entry_name else zin.read(zi.filename)
                    out_zi = zipfile.ZipInfo(zi.filename, date_time=zi.date_time)
                    out_zi.external_attr = zi.external_attr
                    out_zi.create_system = zi.create_system
                    out_zi.comment = zi.comment
                    out_zi.compress_type = (
                        zipfile.ZIP_STORED
                        if _should_store(zi.filename, zi.compress_type)
                        else zipfile.ZIP_DEFLATED
                    )
                    write_zip_entry(zout, out_zi, data)
        with zipfile.ZipFile(tmp_path, "r") as zchk:
            names = zchk.namelist()
            if len(names) != len(set(names)):
                raise RuntimeError(f"Duplicate entries in rewritten JAR {jar_path.name}")
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def process_jar(jar_path: Path, apply: bool, asm_dir: str | None) -> int:
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath(asm_dir)
    with tempfile.TemporaryDirectory(prefix="s70_xf_vbw_") as td:
        tdp = Path(td)
        src = tdp / "PatchXenoFluxQuadCaptureVbw.java"
        cls_in = tdp / "in.class"
        cls_out = tdp / "out.class"
        src.write_text(JAVA_SRC, encoding="utf-8")
        with zipfile.ZipFile(jar_path, "r") as zf:
            if TARGET_ENTRY not in zf.namelist():
                print(f"[s70-xf-vbw] ERROR: missing {TARGET_ENTRY} in {jar_path.name}", file=sys.stderr)
                return 2
            cls_in.write_bytes(zf.read(TARGET_ENTRY))
        comp = subprocess.run([javac, "-cp", asm_cp, "-d", str(tdp), str(src)], capture_output=True)
        if comp.returncode != 0:
            err = (comp.stderr or comp.stdout).decode("utf-8", errors="replace")
            print(f"[s70-xf-vbw] ERROR: javac failed:\n{err}", file=sys.stderr)
            return 2
        sep = ";" if sys.platform == "win32" else ":"
        cp = f"{asm_cp}{sep}{tdp}"
        mode = "apply" if apply else "check"
        cmd = [java, "-cp", cp, "PatchXenoFluxQuadCaptureVbw", mode, str(cls_in)]
        if apply:
            cmd.append(str(cls_out))
        run = subprocess.run(cmd, capture_output=True)
        out = run.stdout.decode("utf-8", errors="replace").strip()
        err = run.stderr.decode("utf-8", errors="replace").strip()
        if run.returncode == 0:
            if apply and out == "PATCHED":
                _rewrite_jar(jar_path, TARGET_ENTRY, cls_out.read_bytes())
                print(f"[s70-xf-vbw] {jar_path.name}: PATCHED")
            else:
                print(f"[s70-xf-vbw] {jar_path.name}: OK ({out})")
            return 0
        if not apply and run.returncode == 1 and out == "UNPATCHED":
            print(f"[s70-xf-vbw] {jar_path.name}: PENDING")
            return 1
        print(f"[s70-xf-vbw] ERROR: rc={run.returncode} out={out} err={err}", file=sys.stderr)
        return 2


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Check only (no writes)")
    mode.add_argument("--apply", action="store_true", help="Apply idempotently")
    parser.add_argument("target", type=Path, help=f"Path to {TARGET_JAR} or mods directory")
    parser.add_argument("--asm-dir", default=None, help="Optional directory containing OW2 ASM 9.x JARs")
    args = parser.parse_args()

    jar_path = _resolve_jar(args.target.resolve())
    if jar_path is None:
        print(f"[s70-xf-vbw] ERROR: target not found: {args.target}", file=sys.stderr)
        return 2
    try:
        return process_jar(jar_path, apply=args.apply, asm_dir=args.asm_dir)
    except Exception as exc:
        print(f"[s70-xf-vbw] ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
