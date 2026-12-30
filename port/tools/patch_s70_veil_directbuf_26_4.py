#!/usr/bin/env python3
"""OalgoCraft MC 26.4 / Java 25 Veil per-frame DirectByteBuffer elimination patcher.

Targets `sable-neoforge-26.4-2.0.7.jar` -> nested `META-INF/jarjar/veil-neoforge-26.4-4.4.1.jar`
(preserving `ZIP_STORED` on nested JARs) and eliminates Veil's per-frame `ByteBuffer.allocateDirect`
storm inside `NativeShaderInjectionFrames.beginFrame()` (measured up to 417,533 live direct buffers
/ 158.42 MiB off-heap under Generational ZGC at high FPS, ~141-223 B/buffer):

  1. `foundry/veil/api/client/render/shader/NativeShaderDefaults$Values.class`:
     - `snapshot(GpuDevice)` allocates a temporary scratch buffer solely to populate 7 floats and
       pass into `ShaderBlock$Snapshot.serialized(device, buf)`, which immediately copies it.
       Switches `ByteBuffer.allocateDirect(I)` -> `ByteBuffer.allocate(I)` (heap buffer).
  2. `foundry/veil/api/client/render/shader/block/ShaderBlock$Snapshot.class`:
     - `serialized(GpuDevice, ByteBuffer)` switches `ByteBuffer.allocateDirect(I)` ->
       `ByteBuffer.allocate(I)` so immutable UBO CPU snapshots live on the JVM young heap instead
       of leaking off-heap direct buffers & Cleaners at thousands/sec.
     - `NativeShaderInjectionFrames.beginFrame()` copies `Snapshot.bytes()` via
       `MappedView.data().put(ByteBuffer)`, which natively accepts heap `ByteBuffer`s.
     - `prepare(CommandEncoder)` delegates non-borrowed uploads through a synthetic helper
       `oalgo$uploadSnapshotBytes(CommandEncoder, ByteBuffer, long)` that passes direct buffers
       straight to `TransientMemory.uploadGpu(...)` and copies heap buffers into a short-lived
       `MemoryUtil.memAlloc` buffer explicitly freed in `finally` via `MemoryUtil.memFree` (zero
       `DirectByteBuffer` Cleaner registration, zero off-heap retention).

Disjoint from `patch_opt_models_veil_etf_26_4.py` and `patch_veil_nativerendertype_fastpath_26_4.py`
(2-way commutative).

Strict ASM invariants:
  - `ClassReader(raw)` + `ClassWriter(cr, ClassWriter.COMPUTE_MAXS)` ONLY (zero frame recomputation
    or frame expansion).
  - Explicit `FrameNode`s on all inserted branch/exception targets.
  - Inline `CheckClassAdapter` + `BasicVerifier` verification on every rewritten class.
  - Preserves `ZIP_STORED` on `META-INF/jarjar/*.jar`, strips `.SF/.RSA/.DSA/.EC`, deterministic
    timestamps, idempotent, atomic replace.

Usage:
  py -3.14 port/tools/patch_s70_veil_directbuf_26_4.py --mods <dir> --check
  py -3.14 port/tools/patch_s70_veil_directbuf_26_4.py --mods <dir> --apply
  py -3.14 port/tools/patch_s70_veil_directbuf_26_4.py --jar <sable.jar> --check
  py -3.14 port/tools/patch_s70_veil_directbuf_26_4.py --jar <sable.jar> --apply
"""

from __future__ import annotations

import argparse
import io
import os
import subprocess
import sys
import tempfile
import zipfile
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import (  # noqa: E402
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    verify_zip_integrity,
)

FIXED_DT = (2026, 1, 1, 0, 0, 0)
SABLE_JAR = "sable-neoforge-26.4-2.0.7.jar"
VEIL_INNER = "META-INF/jarjar/veil-neoforge-26.4-4.4.1.jar"
MARKER = b"oalgo$veilDirectBufOptV1"

DEFAULTS_VALUES_ENTRY = "foundry/veil/api/client/render/shader/NativeShaderDefaults$Values.class"
SNAPSHOT_ENTRY = "foundry/veil/api/client/render/shader/block/ShaderBlock$Snapshot.class"

TARGETS = (
    ("defaults_values", DEFAULTS_VALUES_ENTRY),
    ("shader_snapshot", SNAPSHOT_ENTRY),
)

TRANSFORMER_JAVA = r"""
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

import java.nio.file.*;
import java.util.*;

public final class VeilDirectBufPatcher {
    private static final String MARKER_FIELD = "oalgo$veilDirectBufOptV1";
    private static final int SYN_PRIV_STAT_FIN =
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC;
    private static final int SYN_PRIV_STAT =
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC;

    private static final String SNAPSHOT_OWNER =
            "foundry/veil/api/client/render/shader/block/ShaderBlock$Snapshot";
    private static final String ENCODER_OWNER =
            "com/mojang/renderpearl/api/commands/CommandEncoder";
    private static final String TRANSIENT_OWNER =
            "com/mojang/renderpearl/api/buffers/TransientMemory";
    private static final String SLICE_DESC =
            "Lcom/mojang/renderpearl/api/buffers/GpuBufferSlice;";
    private static final String HELPER_NAME = "oalgo$uploadSnapshotBytes";
    private static final String HELPER_DESC =
            "(Lcom/mojang/renderpearl/api/commands/CommandEncoder;Ljava/nio/ByteBuffer;J)" + SLICE_DESC;

    public static void main(String[] args) throws Exception {
        String target = args[0];
        Path inPath = Path.of(args[1]);
        Path outPath = Path.of(args[2]);
        byte[] raw = Files.readAllBytes(inPath);
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        switch (target) {
            case "defaults_values" -> patchDefaultsValues(cn);
            case "shader_snapshot" -> patchShaderBlockSnapshot(cn);
            default -> throw new IllegalArgumentException("Unknown target: " + target);
        }

        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClass(out, target);
        Files.write(outPath, out);
        System.out.println("PATCHED " + target + " (" + raw.length + " -> " + out.length + " B)");
    }

    private static boolean hasField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) {
            if (name.equals(fn.name)) {
                return true;
            }
        }
        return false;
    }

    private static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) {
                return mn;
            }
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    private static int replaceAllocateDirectWithHeap(MethodNode mn) {
        int replaced = 0;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && "java/nio/ByteBuffer".equals(mi.owner)
                    && "allocateDirect".equals(mi.name)
                    && "(I)Ljava/nio/ByteBuffer;".equals(mi.desc)) {
                mi.name = "allocate";
                replaced++;
            }
        }
        return replaced;
    }

    private static void patchDefaultsValues(ClassNode cn) {
        if (hasField(cn, MARKER_FIELD)) {
            return;
        }
        MethodNode mn = requireMethod(
                cn,
                "snapshot",
                "(Lcom/mojang/renderpearl/api/device/GpuDevice;)L" + SNAPSHOT_OWNER + ";");
        int count = replaceAllocateDirectWithHeap(mn);
        if (count != 1) {
            throw new IllegalStateException(
                    "Expected 1 ByteBuffer.allocateDirect in NativeShaderDefaults$Values.snapshot, found " + count);
        }
        cn.fields.add(new FieldNode(SYN_PRIV_STAT_FIN, MARKER_FIELD, "I", null, 1));
    }

    private static void patchShaderBlockSnapshot(ClassNode cn) {
        if (hasField(cn, MARKER_FIELD)) {
            return;
        }
        MethodNode serialized = requireMethod(
                cn,
                "serialized",
                "(Lcom/mojang/renderpearl/api/device/GpuDevice;Ljava/nio/ByteBuffer;)L" + SNAPSHOT_OWNER + ";");
        int count = replaceAllocateDirectWithHeap(serialized);
        if (count != 1) {
            throw new IllegalStateException(
                    "Expected 1 ByteBuffer.allocateDirect in ShaderBlock$Snapshot.serialized, found " + count);
        }

        MethodNode prepare = requireMethod(
                cn,
                "prepare",
                "(L" + ENCODER_OWNER + ";)" + SLICE_DESC);
        MethodInsnNode transientCall = null;
        MethodInsnNode uploadCall = null;
        IntInsnNode usage128 = null;
        for (AbstractInsnNode insn = prepare.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEINTERFACE
                    && ENCODER_OWNER.equals(mi.owner)
                    && "transientMemory".equals(mi.name)
                    && ("()L" + TRANSIENT_OWNER + ";").equals(mi.desc)) {
                if (transientCall != null) {
                    throw new IllegalStateException("Multiple transientMemory() calls in prepare()");
                }
                transientCall = mi;
            } else if (insn instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEINTERFACE
                    && TRANSIENT_OWNER.equals(mi.owner)
                    && "uploadGpu".equals(mi.name)
                    && ("(Ljava/nio/ByteBuffer;JI)" + SLICE_DESC).equals(mi.desc)) {
                if (uploadCall != null) {
                    throw new IllegalStateException("Multiple uploadGpu() calls in prepare()");
                }
                uploadCall = mi;
                AbstractInsnNode prev = mi.getPrevious();
                while (prev != null && prev.getOpcode() < 0) {
                    prev = prev.getPrevious();
                }
                if (prev instanceof IntInsnNode ii
                        && ii.getOpcode() == Opcodes.SIPUSH
                        && ii.operand == 128) {
                    usage128 = ii;
                }
            }
        }
        if (transientCall == null || uploadCall == null || usage128 == null) {
            throw new IllegalStateException(
                    "Unexpected bytecode pattern in ShaderBlock$Snapshot.prepare(): transient="
                            + (transientCall != null) + " usage128=" + (usage128 != null)
                            + " upload=" + (uploadCall != null));
        }
        // Remove transientMemory() (leaving CommandEncoder on stack) and sipush 128;
        // replace uploadGpu(ByteBuffer, long, int) with oalgo$uploadSnapshotBytes(CommandEncoder, ByteBuffer, long).
        prepare.instructions.remove(transientCall);
        prepare.instructions.remove(usage128);
        prepare.instructions.set(
                uploadCall,
                new MethodInsnNode(Opcodes.INVOKESTATIC, SNAPSHOT_OWNER, HELPER_NAME, HELPER_DESC, false));

        cn.methods.add(buildUploadHelperMethod());
        cn.fields.add(new FieldNode(SYN_PRIV_STAT_FIN, MARKER_FIELD, "I", null, 1));
    }

    private static MethodNode buildUploadHelperMethod() {
        MethodNode m = new MethodNode(SYN_PRIV_STAT, HELPER_NAME, HELPER_DESC, null, null);
        InsnList il = m.instructions;

        LabelNode lHeap = new LabelNode();
        LabelNode lTryStart = new LabelNode();
        LabelNode lTryEnd = new LabelNode();
        LabelNode lCatch = new LabelNode();

        m.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, null));

        // if (src.isDirect()) return encoder.transientMemory().uploadGpu(src, align, 128);
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/nio/ByteBuffer", "isDirect", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lHeap));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(
                Opcodes.INVOKEINTERFACE, ENCODER_OWNER, "transientMemory", "()L" + TRANSIENT_OWNER + ";", true));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.LLOAD, 2));
        il.add(new IntInsnNode(Opcodes.SIPUSH, 128));
        il.add(new MethodInsnNode(
                Opcodes.INVOKEINTERFACE, TRANSIENT_OWNER, "uploadGpu", "(Ljava/nio/ByteBuffer;JI)" + SLICE_DESC, true));
        il.add(new InsnNode(Opcodes.ARETURN));

        // Heap path: copy into short-lived MemoryUtil.memAlloc buffer and free in finally.
        il.add(lHeap);
        il.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/nio/ByteBuffer", "remaining", "()I", false));
        il.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC, "org/lwjgl/system/MemoryUtil", "memAlloc", "(I)Ljava/nio/ByteBuffer;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));

        il.add(lTryStart);
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, "java/nio/ByteBuffer", "duplicate", "()Ljava/nio/ByteBuffer;", false));
        il.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL,
                "java/nio/ByteBuffer",
                "put",
                "(Ljava/nio/ByteBuffer;)Ljava/nio/ByteBuffer;",
                false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/nio/ByteBuffer", "flip", "()Ljava/nio/ByteBuffer;", false));
        il.add(new InsnNode(Opcodes.POP));

        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(
                Opcodes.INVOKEINTERFACE, ENCODER_OWNER, "transientMemory", "()L" + TRANSIENT_OWNER + ";", true));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.LLOAD, 2));
        il.add(new IntInsnNode(Opcodes.SIPUSH, 128));
        il.add(new MethodInsnNode(
                Opcodes.INVOKEINTERFACE, TRANSIENT_OWNER, "uploadGpu", "(Ljava/nio/ByteBuffer;JI)" + SLICE_DESC, true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(lTryEnd);

        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC, "org/lwjgl/system/MemoryUtil", "memFree", "(Ljava/nio/ByteBuffer;)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new InsnNode(Opcodes.ARETURN));

        il.add(lCatch);
        il.add(new FrameNode(
                Opcodes.F_FULL,
                4,
                new Object[] {ENCODER_OWNER, "java/nio/ByteBuffer", Opcodes.LONG, "java/nio/ByteBuffer"},
                1,
                new Object[] {"java/lang/Throwable"}));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC, "org/lwjgl/system/MemoryUtil", "memFree", "(Ljava/nio/ByteBuffer;)V", false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new InsnNode(Opcodes.ATHROW));

        m.maxStack = 6;
        m.maxLocals = 6;
        return m;
    }

    private static void verifyClass(byte[] bytes, String label) throws Exception {
        ClassReader cr = new ClassReader(bytes);
        cr.accept(new CheckClassAdapter(new ClassNode(), false), 0);
        ClassNode checkNode = new ClassNode();
        cr.accept(checkNode, 0);
        Set<String> seenMethods = new HashSet<>();
        Set<String> seenFields = new HashSet<>();
        for (FieldNode fn : checkNode.fields) {
            if (!seenFields.add(fn.name + ":" + fn.desc)) {
                throw new IllegalStateException("Duplicate field in " + label + ": " + fn.name + ":" + fn.desc);
            }
        }
        for (MethodNode mn : checkNode.methods) {
            if (!seenMethods.add(mn.name + mn.desc)) {
                throw new IllegalStateException("Duplicate method in " + label + ": " + mn.name + mn.desc);
            }
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) {
                continue;
            }
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            try {
                analyzer.analyze(checkNode.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException(
                        "BasicVerifier failed in " + label + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
    }
}
"""


def find_target_jar(mods_dir: Path | None, jar_path: Path | None) -> Path:
    if jar_path is not None:
        return jar_path
    assert mods_dir is not None
    direct = mods_dir / SABLE_JAR
    if direct.is_file():
        return direct
    for candidate in sorted(mods_dir.glob("sable-*.jar")):
        with zipfile.ZipFile(candidate, "r") as zf:
            if VEIL_INNER in zf.namelist():
                return candidate
    raise FileNotFoundError(f"Could not locate {SABLE_JAR} with {VEIL_INNER} in {mods_dir}")


def check_jar(sable_jar: Path) -> tuple[bool, list[str]]:
    missing: list[str] = []
    with zipfile.ZipFile(sable_jar, "r") as outer:
        if VEIL_INNER not in outer.namelist():
            raise FileNotFoundError(f"{VEIL_INNER} not found inside {sable_jar}")
        veil_bytes = outer.read(VEIL_INNER)
    with zipfile.ZipFile(io.BytesIO(veil_bytes), "r") as inner:
        for _, entry in TARGETS:
            if entry not in inner.namelist():
                raise FileNotFoundError(f"{entry} not found inside {VEIL_INNER}")
            if MARKER not in inner.read(entry):
                missing.append(entry)
    return (len(missing) == 0), missing


def compile_patcher(tmp_dir: Path, javac: str, asm_cp: str) -> str:
    src = tmp_dir / "VeilDirectBufPatcher.java"
    src.write_text(TRANSFORMER_JAVA, encoding="utf-8")
    res = subprocess.run(
        [javac, "-cp", asm_cp, "-d", str(tmp_dir), str(src)],
        capture_output=True,
    )
    if res.returncode != 0:
        raise RuntimeError(
            "javac failed:\n"
            + res.stdout.decode("utf-8", errors="replace")
            + res.stderr.decode("utf-8", errors="replace")
        )
    return f"{tmp_dir}{os.pathsep}{asm_cp}"


def rewrite_nested_zip(raw_zip: bytes, replacements: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(raw_zip), "r") as zin:
        seen: set[str] = set()
        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
            for info in zin.infolist():
                if is_signature_entry(info.filename):
                    continue
                if info.filename in seen:
                    raise ValueError(f"Duplicate entry in nested veil jar: {info.filename}")
                seen.add(info.filename)
                data = replacements.get(info.filename)
                if data is None:
                    data = zin.read(info.filename)
                    dt = info.date_time
                else:
                    dt = FIXED_DT
                out_info = zipfile.ZipInfo(info.filename, date_time=dt)
                out_info.external_attr = info.external_attr
                out_info.internal_attr = info.internal_attr
                out_info.create_system = info.create_system
                out_info.comment = info.comment
                out_info.extra = b""
                is_jij = info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar")
                if info.is_dir() or is_jij or info.compress_type == zipfile.ZIP_STORED:
                    out_info.compress_type = zipfile.ZIP_STORED
                    out_info.file_size = len(data)
                    out_info.compress_size = len(data)
                    out_info.CRC = zlib.crc32(data) & 0xFFFFFFFF
                    zout.writestr(out_info, data, compress_type=zipfile.ZIP_STORED)
                else:
                    out_info.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(out_info, data, compress_type=zipfile.ZIP_DEFLATED)
    out_bytes = buf.getvalue()
    with zipfile.ZipFile(io.BytesIO(out_bytes), "r") as zchk:
        bad = zchk.testzip()
        if bad is not None:
            raise RuntimeError(f"Corrupt nested veil jar entry: {bad}")
    return out_bytes


def rewrite_outer_jar(sable_jar: Path, new_veil_bytes: bytes) -> None:
    tmp_path = sable_jar.with_name(sable_jar.name + ".tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    try:
        with zipfile.ZipFile(sable_jar, "r") as zin:
            seen: set[str] = set()
            with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for info in zin.infolist():
                    if is_signature_entry(info.filename):
                        continue
                    if info.filename in seen:
                        raise ValueError(f"Duplicate entry in outer sable jar: {info.filename}")
                    seen.add(info.filename)
                    if info.filename == VEIL_INNER:
                        data = new_veil_bytes
                        dt = FIXED_DT
                    else:
                        data = zin.read(info.filename)
                        dt = info.date_time
                    out_info = zipfile.ZipInfo(info.filename, date_time=dt)
                    out_info.external_attr = info.external_attr
                    out_info.internal_attr = info.internal_attr
                    out_info.create_system = info.create_system
                    out_info.comment = info.comment
                    out_info.extra = b""
                    is_jij = info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar")
                    if info.is_dir() or is_jij or info.compress_type == zipfile.ZIP_STORED:
                        out_info.compress_type = zipfile.ZIP_STORED
                        out_info.file_size = len(data)
                        out_info.compress_size = len(data)
                        out_info.CRC = zlib.crc32(data) & 0xFFFFFFFF
                        zout.writestr(out_info, data, compress_type=zipfile.ZIP_STORED)
                    else:
                        out_info.compress_type = zipfile.ZIP_DEFLATED
                        zout.writestr(out_info, data, compress_type=zipfile.ZIP_DEFLATED)
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, sable_jar)
    except BaseException:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def apply_jar(sable_jar: Path) -> None:
    ok, missing = check_jar(sable_jar)
    if ok:
        print(f"OK (already patched): {sable_jar.name}")
        return

    javac, java = find_java_tools()
    asm_cp = find_asm_classpath()

    with zipfile.ZipFile(sable_jar, "r") as outer:
        veil_bytes = outer.read(VEIL_INNER)

    replacements: dict[str, bytes] = {}
    with tempfile.TemporaryDirectory(prefix="oalgo_veil_dbuf_") as td:
        tmp = Path(td)
        run_cp = compile_patcher(tmp, javac, asm_cp)
        with zipfile.ZipFile(io.BytesIO(veil_bytes), "r") as inner:
            for target_key, entry in TARGETS:
                if entry not in missing:
                    continue
                in_file = tmp / f"{target_key}.in.class"
                out_file = tmp / f"{target_key}.out.class"
                in_file.write_bytes(inner.read(entry))
                res = subprocess.run(
                    [java, "-cp", run_cp, "VeilDirectBufPatcher", target_key, str(in_file), str(out_file)],
                    capture_output=True,
                )
                stdout = res.stdout.decode("utf-8", errors="replace").strip()
                stderr = res.stderr.decode("utf-8", errors="replace").strip()
                if res.returncode != 0:
                    raise RuntimeError(f"Patcher failed for {entry}:\n{stdout}\n{stderr}")
                if stdout:
                    print(stdout)
                replacements[entry] = out_file.read_bytes()

    new_veil_bytes = rewrite_nested_zip(veil_bytes, replacements)
    rewrite_outer_jar(sable_jar, new_veil_bytes)
    ok_after, still_missing = check_jar(sable_jar)
    if not ok_after:
        raise RuntimeError(f"Post-apply check failed; still missing markers: {still_missing}")
    print(f"APPLIED: {sable_jar.name} ({len(replacements)} classes patched in {VEIL_INNER})")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Eliminate Veil per-frame DirectByteBuffer storm in sable/veil jar."
    )
    grp = parser.add_mutually_exclusive_group(required=True)
    grp.add_argument("--mods", type=Path, help="Directory containing sable-neoforge-26.4-2.0.7.jar")
    grp.add_argument("--jar", type=Path, help="Explicit path to sable-neoforge-26.4-2.0.7.jar")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Exit 0 if patched, 1 if unpatched")
    mode.add_argument("--apply", action="store_true", help="Apply patch idempotently")
    args = parser.parse_args(argv)

    sable_jar = find_target_jar(args.mods, args.jar)
    if args.check:
        ok, missing = check_jar(sable_jar)
        if ok:
            print(f"PATCHED: {sable_jar.name}")
            return 0
        print(f"UNPATCHED: {sable_jar.name} (missing={len(missing)}: {', '.join(missing)})")
        return 1

    apply_jar(sable_jar)
    return 0


if __name__ == "__main__":
    sys.exit(main())
