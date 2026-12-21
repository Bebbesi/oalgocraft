#!/usr/bin/env python3
"""Idempotent MC 26.4 performance & Undergarden translucent-foliage patcher (Track B PR B).

Patches 9 live MC 26.4 mod JARs cleanly, deterministically, and idempotently:
  1. ntgl-26.4-3.1.8.jar:
       - DataEntry.setValue(boolean): skip marking pendingSync=true when value is unchanged.
       - DataKey.setValue(int, boolean): single HashMap.get lookup; skip creating a DataEntry
         and syncing when setting an unseen entity to defaultValue (eliminates 465-697 rx/s
         idle S2CMessageUpdateEntityData packet storm).
  2. Re-Avaritia-neoforge-26.4-1.4.4-release.jar:
       - IItemStackExtensionMixin.getSelf(IItemStackExtension): replace per-call
         Class.getDeclaredMethod("self") reflection with direct (ItemStack) cast.
  3. alexsmobs-2.2.3-neoforge+26.4.jar:
       - AMSubmitBuffers$Recorder.<init>(): raise initial vertex capacity 64 -> 512
         (eliminates repeated 6x Arrays.copyOf buffer doubling per entity per frame).
  4-9. Near-binary alpha stray-pixel cleanup on block textures (assets/*/textures/block/*.png)
       in The_Undergarden, TinkersConstruct, LetsDo-Suite, Abnormals-Suite,
       FarmersDelight-Suite, and Create-Suite:
       In MC 26.4 (NativeImage.computeTransparency), any pixel with 0 < alpha < 255 forces
       ChunkSectionLayer.TRANSLUCENT (e.g. grongle_leaves.png 52px a=1, miserabell.png 1px a=254,
       slime leaves 99px a=1), causing Dynamic=1100 / OIT translucent explosions.
       For any 8-bit RGBA block PNG whose intermediate-alpha pixels ALL lie in [1..10] U [245..254],
       snaps a <= 10 -> 0 and a >= 245 -> 255 while leaving genuine translucent textures untouched.

Usage:
  python port/tools/patch_swarm_perf_hotpaths_undergarden_26_4.py --check <jar_or_dir> [...]
  python port/tools/patch_swarm_perf_hotpaths_undergarden_26_4.py --apply <jar_or_dir> [...]
"""
from __future__ import annotations

import argparse
import os
import pathlib
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile
import zlib

MARKER = "META-INF/oalgo-perf-hotpaths-undergarden-26.4.marker"
MARKER_BYTES = b"oalgo-perf-hotpaths-undergarden-26.4=v1\n"
FIXED_DATE_TIME = (2026, 1, 1, 0, 0, 0)
PNG_SIG = b"\x89PNG\r\n\x1a\n"

# Alpha thresholds for accidental near-binary stray pixels (genuine translucent textures use ~60..220).
LOW_ALPHA_MAX = 10
HIGH_ALPHA_MIN = 245

TEXTURE_TARGET_PREFIXES = (
    "The_Undergarden-",
    "TinkersConstruct-",
    "LetsDo-Suite-",
    "Abnormals-Suite-",
    "FarmersDelight-Suite-",
    "Create-Suite-",
)

ASM_PATCHER_JAVA = r"""
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassVisitor;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Label;
import org.objectweb.asm.MethodVisitor;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.IntInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;

public final class PerfHotpathsPatcher {
    private static void verifyBytes(byte[] bytes, String label) {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(new CheckClassAdapter(cn, true), 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            try {
                analyzer.analyze(cn.name, mn);
            } catch (Exception e) {
                throw new IllegalStateException("ASM BasicVerifier failed for " + label + "." + mn.name + mn.desc, e);
            }
        }
    }

    private static byte[] patchNtglDataEntry(byte[] src) {
        ClassReader cr = new ClassReader(src);
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        final boolean[] patched = {false};
        ClassVisitor cv = new ClassVisitor(Opcodes.ASM9, cw) {
            @Override
            public MethodVisitor visitMethod(int access, String name, String desc, String sig, String[] ex) {
                MethodVisitor outMv = super.visitMethod(access, name, desc, sig, ex);
                if ("setValue".equals(name) && "(Z)V".equals(desc)) {
                    patched[0] = true;
                    return new MethodVisitor(Opcodes.ASM9) {
                        @Override
                        public void visitEnd() {
                            outMv.visitCode();
                            Label doSet = new Label();
                            outMv.visitVarInsn(Opcodes.ALOAD, 0);
                            outMv.visitFieldInsn(Opcodes.GETFIELD, "com/nukateam/ntgl/modules/data/DataEntry", "value", "Z");
                            outMv.visitVarInsn(Opcodes.ILOAD, 1);
                            outMv.visitJumpInsn(Opcodes.IF_ICMPNE, doSet);
                            outMv.visitInsn(Opcodes.RETURN);
                            outMv.visitLabel(doSet);
                            outMv.visitFrame(Opcodes.F_SAME, 0, null, 0, null);
                            outMv.visitVarInsn(Opcodes.ALOAD, 0);
                            outMv.visitVarInsn(Opcodes.ILOAD, 1);
                            outMv.visitFieldInsn(Opcodes.PUTFIELD, "com/nukateam/ntgl/modules/data/DataEntry", "value", "Z");
                            outMv.visitVarInsn(Opcodes.ALOAD, 0);
                            outMv.visitInsn(Opcodes.ICONST_1);
                            outMv.visitFieldInsn(Opcodes.PUTFIELD, "com/nukateam/ntgl/modules/data/DataEntry", "pendingSync", "Z");
                            outMv.visitInsn(Opcodes.RETURN);
                            outMv.visitMaxs(2, 2);
                            outMv.visitEnd();
                        }
                    };
                }
                return outMv;
            }
        };
        cr.accept(cv, 0);
        if (!patched[0]) {
            throw new IllegalStateException("DataEntry.setValue(Z)V not found");
        }
        byte[] out = cw.toByteArray();
        verifyBytes(out, "DataEntry");
        return out;
    }

    private static byte[] patchNtglDataKey(byte[] src) {
        ClassReader cr = new ClassReader(src);
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        final boolean[] patched = {false};
        ClassVisitor cv = new ClassVisitor(Opcodes.ASM9, cw) {
            @Override
            public MethodVisitor visitMethod(int access, String name, String desc, String sig, String[] ex) {
                MethodVisitor outMv = super.visitMethod(access, name, desc, sig, ex);
                if ("setValue".equals(name) && "(IZ)V".equals(desc)) {
                    patched[0] = true;
                    return new MethodVisitor(Opcodes.ASM9) {
                        @Override
                        public void visitEnd() {
                            outMv.visitCode();
                            Label missing = new Label();
                            Label createNew = new Label();
                            outMv.visitVarInsn(Opcodes.ILOAD, 1);
                            outMv.visitMethodInsn(Opcodes.INVOKESTATIC, "java/lang/Integer", "valueOf", "(I)Ljava/lang/Integer;", false);
                            outMv.visitVarInsn(Opcodes.ASTORE, 3);
                            outMv.visitVarInsn(Opcodes.ALOAD, 0);
                            outMv.visitFieldInsn(Opcodes.GETFIELD, "com/nukateam/ntgl/modules/data/DataKey", "data", "Ljava/util/HashMap;");
                            outMv.visitVarInsn(Opcodes.ALOAD, 3);
                            outMv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false);
                            outMv.visitTypeInsn(Opcodes.CHECKCAST, "com/nukateam/ntgl/modules/data/DataEntry");
                            outMv.visitVarInsn(Opcodes.ASTORE, 4);
                            outMv.visitVarInsn(Opcodes.ALOAD, 4);
                            outMv.visitJumpInsn(Opcodes.IFNULL, missing);
                            outMv.visitVarInsn(Opcodes.ALOAD, 4);
                            outMv.visitVarInsn(Opcodes.ILOAD, 2);
                            outMv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "com/nukateam/ntgl/modules/data/DataEntry", "setValue", "(Z)V", false);
                            outMv.visitInsn(Opcodes.RETURN);
                            outMv.visitLabel(missing);
                            outMv.visitFrame(
                                Opcodes.F_APPEND,
                                2,
                                new Object[]{"java/lang/Integer", "com/nukateam/ntgl/modules/data/DataEntry"},
                                0,
                                null
                            );
                            outMv.visitVarInsn(Opcodes.ILOAD, 2);
                            outMv.visitVarInsn(Opcodes.ALOAD, 0);
                            outMv.visitFieldInsn(Opcodes.GETFIELD, "com/nukateam/ntgl/modules/data/DataKey", "defaultValue", "Z");
                            outMv.visitJumpInsn(Opcodes.IF_ICMPNE, createNew);
                            outMv.visitInsn(Opcodes.RETURN);
                            outMv.visitLabel(createNew);
                            outMv.visitFrame(Opcodes.F_SAME, 0, null, 0, null);
                            outMv.visitTypeInsn(Opcodes.NEW, "com/nukateam/ntgl/modules/data/DataEntry");
                            outMv.visitInsn(Opcodes.DUP);
                            outMv.visitMethodInsn(Opcodes.INVOKESPECIAL, "com/nukateam/ntgl/modules/data/DataEntry", "<init>", "()V", false);
                            outMv.visitVarInsn(Opcodes.ASTORE, 5);
                            outMv.visitVarInsn(Opcodes.ALOAD, 5);
                            outMv.visitVarInsn(Opcodes.ILOAD, 2);
                            outMv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "com/nukateam/ntgl/modules/data/DataEntry", "setValue", "(Z)V", false);
                            outMv.visitVarInsn(Opcodes.ALOAD, 5);
                            outMv.visitInsn(Opcodes.ICONST_1);
                            outMv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "com/nukateam/ntgl/modules/data/DataEntry", "setPendingSync", "(Z)V", false);
                            outMv.visitVarInsn(Opcodes.ALOAD, 0);
                            outMv.visitFieldInsn(Opcodes.GETFIELD, "com/nukateam/ntgl/modules/data/DataKey", "data", "Ljava/util/HashMap;");
                            outMv.visitVarInsn(Opcodes.ALOAD, 3);
                            outMv.visitVarInsn(Opcodes.ALOAD, 5);
                            outMv.visitMethodInsn(Opcodes.INVOKEVIRTUAL, "java/util/HashMap", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", false);
                            outMv.visitInsn(Opcodes.POP);
                            outMv.visitInsn(Opcodes.RETURN);
                            outMv.visitMaxs(3, 6);
                            outMv.visitEnd();
                        }
                    };
                }
                return outMv;
            }
        };
        cr.accept(cv, 0);
        if (!patched[0]) {
            throw new IllegalStateException("DataKey.setValue(IZ)V not found");
        }
        byte[] out = cw.toByteArray();
        verifyBytes(out, "DataKey");
        return out;
    }

    private static byte[] patchAvaritiaGetSelf(byte[] src) {
        ClassReader cr = new ClassReader(src);
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        final boolean[] patched = {false};
        ClassVisitor cv = new ClassVisitor(Opcodes.ASM9, cw) {
            @Override
            public MethodVisitor visitMethod(int access, String name, String desc, String sig, String[] ex) {
                MethodVisitor outMv = super.visitMethod(access, name, desc, sig, ex);
                if ("getSelf".equals(name)
                        && "(Lnet/neoforged/neoforge/common/extensions/IItemStackExtension;)Lnet/minecraft/world/item/ItemStack;".equals(desc)) {
                    patched[0] = true;
                    return new MethodVisitor(Opcodes.ASM9) {
                        @Override
                        public void visitEnd() {
                            outMv.visitCode();
                            outMv.visitVarInsn(Opcodes.ALOAD, 0);
                            outMv.visitTypeInsn(Opcodes.CHECKCAST, "net/minecraft/world/item/ItemStack");
                            outMv.visitInsn(Opcodes.ARETURN);
                            outMv.visitMaxs(1, 1);
                            outMv.visitEnd();
                        }
                    };
                }
                return outMv;
            }
        };
        cr.accept(cv, 0);
        if (!patched[0]) {
            throw new IllegalStateException("IItemStackExtensionMixin.getSelf not found");
        }
        byte[] out = cw.toByteArray();
        verifyBytes(out, "IItemStackExtensionMixin");
        return out;
    }

    private static byte[] patchAlexsMobsRecorder(byte[] src) {
        ClassNode cn = new ClassNode();
        new ClassReader(src).accept(cn, 0);
        int replaced = 0;
        for (MethodNode mn : cn.methods) {
            if ("<init>".equals(mn.name) && "()V".equals(mn.desc)) {
                for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
                    if (insn instanceof IntInsnNode ii) {
                        if (ii.getOpcode() == Opcodes.SIPUSH && ii.operand == 192) {
                            ii.operand = 1536;
                            replaced++;
                        } else if (ii.getOpcode() == Opcodes.SIPUSH && ii.operand == 128) {
                            ii.operand = 1024;
                            replaced++;
                        } else if (ii.getOpcode() == Opcodes.BIPUSH && ii.operand == 64) {
                            ii.setOpcode(Opcodes.SIPUSH);
                            ii.operand = 512;
                            replaced++;
                        }
                    }
                }
            }
        }
        if (replaced != 6 && replaced != 0) {
            throw new IllegalStateException("Unexpected AMSubmitBuffers$Recorder init constants replaced: " + replaced);
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyBytes(out, "AMSubmitBuffers$Recorder");
        return out;
    }

    public static void main(String[] args) throws IOException {
        if (args.length != 3) {
            throw new IllegalArgumentException("Usage: <mode> <in.class> <out.class>");
        }
        String mode = args[0];
        byte[] src = Files.readAllBytes(Path.of(args[1]));
        byte[] out = switch (mode) {
            case "ntgl_entry" -> patchNtglDataEntry(src);
            case "ntgl_key" -> patchNtglDataKey(src);
            case "avaritia_self" -> patchAvaritiaGetSelf(src);
            case "alexsmobs_recorder" -> patchAlexsMobsRecorder(src);
            default -> throw new IllegalArgumentException("Unknown mode: " + mode);
        };
        Files.write(Path.of(args[2]), out);
    }
}
"""


def find_java_tool(name: str) -> str:
    exe = f"{name}.exe" if os.name == "nt" else name
    home = os.environ.get("JAVA_HOME")
    if home:
        cand = os.path.join(home, "bin", exe)
        if os.path.isfile(cand):
            return cand
    found = shutil.which(name)
    if found:
        return found
    raise RuntimeError(f"Could not locate JDK tool '{name}'; set JAVA_HOME or PATH.")


def find_asm_jars(explicit_dir: str | None) -> list[str]:
    roots: list[pathlib.Path] = []
    if explicit_dir:
        roots.append(pathlib.Path(explicit_dir))
    for env_key in ("OALGO_ASM_DIR", "ASM_DIR"):
        v = os.environ.get(env_key)
        if v:
            roots.append(pathlib.Path(v))
    home = pathlib.Path.home()
    roots.append(home / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm")
    roots.append(home / ".m2" / "repository" / "org" / "ow2" / "asm")

    needed = ("asm", "asm-tree", "asm-analysis", "asm-util")
    for root in roots:
        if not root.is_dir():
            continue
        found: dict[str, pathlib.Path] = {}
        for jar in sorted(root.rglob("*.jar"), reverse=True):
            nm = jar.name
            if nm.endswith(("-sources.jar", "-javadoc.jar")):
                continue
            for art in needed:
                if art not in found and nm.startswith(f"{art}-") and nm[len(art) + 1 : len(art) + 2].isdigit():
                    found[art] = jar
        if len(found) == len(needed):
            return [str(found[a]) for a in needed]
    raise RuntimeError(
        "Could not locate OW2 ASM 9.x jars (asm, asm-tree, asm-analysis, asm-util); "
        "pass --asm-dir or set OALGO_ASM_DIR."
    )


def strip_manifest_digests(raw: bytes) -> bytes:
    text = raw.decode("utf-8", errors="replace").replace("\r\n", "\n")
    sections = text.split("\n\n")
    kept: list[str] = []
    for idx, sec in enumerate(sections):
        if idx == 0:
            lines = [ln for ln in sec.splitlines() if not ln.startswith(("SHA-256-Digest:", "SHA1-Digest:", "SHA-1-Digest:"))]
            kept.append("\n".join(lines))
        else:
            lines = sec.splitlines()
            if any(ln.startswith(("SHA-256-Digest:", "SHA1-Digest:", "SHA-1-Digest:")) for ln in lines):
                continue
            if sec.strip():
                kept.append(sec)
    return ("\r\n\r\n".join(kept).rstrip("\r\n") + "\r\n\r\n").encode("utf-8")


def is_sig_entry(name: str) -> bool:
    up = name.upper()
    return up.startswith("META-INF/") and up.endswith((".SF", ".RSA", ".DSA", ".EC"))


def _paeth(a: int, b: int, c: int) -> int:
    p = a + b - c
    pa = abs(p - a)
    pb = abs(p - b)
    pc = abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    return b if pb <= pc else c


def _png_chunk(tag: bytes, payload: bytes) -> bytes:
    return struct.pack(">I", len(payload)) + tag + payload + struct.pack(">I", zlib.crc32(tag + payload) & 0xFFFFFFFF)


def decode_rgba8_png(data: bytes) -> tuple[int, int, bytearray] | None:
    """Decode non-interlaced 8-bit RGBA (type 6), Grayscale+Alpha (type 4), or PLTE+tRNS (type 3) PNG."""
    if not data.startswith(PNG_SIG):
        return None
    pos = 8
    width = height = bit_depth = color_type = 0
    plte = b""
    trns = b""
    idat = bytearray()
    n = len(data)
    while pos + 12 <= n:
        length = struct.unpack(">I", data[pos : pos + 4])[0]
        ctype = data[pos + 4 : pos + 8]
        chunk_end = pos + 8 + length
        if chunk_end + 4 > n:
            return None
        payload = data[pos + 8 : chunk_end]
        pos = chunk_end + 4
        if ctype == b"IHDR":
            if length != 13:
                return None
            width, height, bit_depth, color_type, comp, flt, interlace = struct.unpack(">IIBBBBB", payload)
            if comp != 0 or flt != 0 or interlace != 0:
                return None
            if not (
                (color_type in (4, 6) and bit_depth == 8)
                or (color_type == 3 and bit_depth in (1, 2, 4, 8))
            ):
                return None
        elif ctype == b"PLTE":
            plte = payload
        elif ctype == b"tRNS":
            trns = payload
        elif ctype == b"IDAT":
            idat.extend(payload)
        elif ctype == b"IEND":
            break
    if width <= 0 or height <= 0:
        return None
    if color_type == 3 and (not trns or not plte or len(plte) % 3 != 0):
        return None
    raw = zlib.decompress(bytes(idat))
    bpp = 4 if color_type == 6 else (2 if color_type == 4 else 1)
    stride = width * bpp if color_type in (4, 6) else (width * bit_depth + 7) // 8
    expected = height * (1 + stride)
    if len(raw) != expected:
        return None
    rows = bytearray(height * stride)
    prev = bytearray(stride)
    for y in range(height):
        row_start = y * (1 + stride)
        ftype = raw[row_start]
        src_row = raw[row_start + 1 : row_start + 1 + stride]
        cur = bytearray(stride)
        if ftype == 0:
            cur[:] = src_row
        elif ftype == 1:
            for i in range(stride):
                left = cur[i - bpp] if i >= bpp else 0
                cur[i] = (src_row[i] + left) & 0xFF
        elif ftype == 2:
            for i in range(stride):
                cur[i] = (src_row[i] + prev[i]) & 0xFF
        elif ftype == 3:
            for i in range(stride):
                left = cur[i - bpp] if i >= bpp else 0
                cur[i] = (src_row[i] + ((left + prev[i]) >> 1)) & 0xFF
        elif ftype == 4:
            for i in range(stride):
                left = cur[i - bpp] if i >= bpp else 0
                up = prev[i]
                up_left = prev[i - bpp] if i >= bpp else 0
                cur[i] = (src_row[i] + _paeth(left, up, up_left)) & 0xFF
        else:
            return None
        rows[y * stride : (y + 1) * stride] = cur
        prev = cur
    if color_type == 6:
        return width, height, rows
    if color_type == 4:
        pixels = bytearray(width * height * 4)
        for i in range(width * height):
            g = rows[i * 2]
            a = rows[i * 2 + 1]
            off = i * 4
            pixels[off] = g
            pixels[off + 1] = g
            pixels[off + 2] = g
            pixels[off + 3] = a
        return width, height, pixels
    # Expand indexed PLTE+tRNS to RGBA8
    pixels = bytearray(width * height * 4)
    mask = (1 << bit_depth) - 1
    ppb = 8 // bit_depth
    num_colors = len(plte) // 3
    for y in range(height):
        rbase = y * stride
        pbase = y * width * 4
        for x in range(width):
            byte_val = rows[rbase + (x // ppb)]
            shift = 8 - bit_depth * ((x % ppb) + 1)
            idx = (byte_val >> shift) & mask
            if idx >= num_colors:
                return None
            off = pbase + x * 4
            pixels[off] = plte[idx * 3]
            pixels[off + 1] = plte[idx * 3 + 1]
            pixels[off + 2] = plte[idx * 3 + 2]
            pixels[off + 3] = trns[idx] if idx < len(trns) else 255
    return width, height, pixels


def encode_rgba8_png(width: int, height: int, pixels: bytearray) -> bytes:
    stride = width * 4
    scanlines = bytearray(height * (1 + stride))
    for y in range(height):
        dst = y * (1 + stride)
        scanlines[dst] = 0
        scanlines[dst + 1 : dst + 1 + stride] = pixels[y * stride : (y + 1) * stride]
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    return PNG_SIG + _png_chunk(b"IHDR", ihdr) + _png_chunk(b"IDAT", zlib.compress(bytes(scanlines), 9)) + _png_chunk(b"IEND", b"")


def sanitize_near_binary_block_png(data: bytes) -> bytes | None:
    """If an 8-bit RGBA PNG has stray near-binary alpha pixels ONLY in [1..10] U [245..254], snap them to 0/255."""
    decoded = decode_rgba8_png(data)
    if decoded is None:
        return None
    w, h, px = decoded
    mid_indices: list[int] = []
    for i in range(3, len(px), 4):
        a = px[i]
        if 0 < a < 255:
            if LOW_ALPHA_MAX < a < HIGH_ALPHA_MIN:
                return None  # genuine translucent texture!
            mid_indices.append(i)
    if not mid_indices:
        return None
    for i in mid_indices:
        px[i] = 0 if px[i] <= LOW_ALPHA_MAX else 255
    return encode_rgba8_png(w, h, px)


def classify_jar(jar_path: pathlib.Path) -> str | None:
    nm = jar_path.name
    if nm.startswith("ntgl-"):
        return "ntgl"
    if nm.startswith("Re-Avaritia-"):
        return "avaritia"
    if nm.startswith("alexsmobs-"):
        return "alexsmobs"
    if nm.startswith(TEXTURE_TARGET_PREFIXES):
        return "textures"
    return None


def compile_asm_helper(tmpdir: pathlib.Path, asm_jars: list[str]) -> tuple[str, str]:
    java_src = tmpdir / "PerfHotpathsPatcher.java"
    java_src.write_text(ASM_PATCHER_JAVA, encoding="utf-8")
    cp = os.pathsep.join(asm_jars)
    javac = find_java_tool("javac")
    r = subprocess.run([javac, "-cp", cp, "-d", str(tmpdir), str(java_src)], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"javac PerfHotpathsPatcher failed:\n{r.stderr}")
    return find_java_tool("java"), os.pathsep.join([str(tmpdir)] + asm_jars)


def run_asm_patch(java_exe: str, cp: str, tmpdir: pathlib.Path, mode: str, raw: bytes) -> bytes:
    in_p = tmpdir / f"{mode}_in.class"
    out_p = tmpdir / f"{mode}_out.class"
    in_p.write_bytes(raw)
    r = subprocess.run([java_exe, "-cp", cp, "PerfHotpathsPatcher", mode, str(in_p), str(out_p)], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"ASM patch {mode} failed:\n{r.stdout}\n{r.stderr}")
    return out_p.read_bytes()


def check_jar(jar_path: pathlib.Path, kind: str) -> tuple[bool, str]:
    with zipfile.ZipFile(jar_path, "r") as z:
        names = set(z.namelist())
        if MARKER not in names:
            return False, "missing marker"
        if kind == "textures":
            stray = 0
            for n in sorted(names):
                if n.endswith(".png") and "/textures/block/" in n:
                    if sanitize_near_binary_block_png(z.read(n)) is not None:
                        stray += 1
            if stray > 0:
                return False, f"{stray} stray near-binary block PNG(s) remain"
        elif kind == "ntgl":
            if b"isPendingSync" not in z.read("com/nukateam/ntgl/modules/data/DataEntry.class"):
                return False, "unexpected DataEntry"
            # Verify DataKey no longer uses containsKey
            if b"containsKey" in z.read("com/nukateam/ntgl/modules/data/DataKey.class"):
                return False, "DataKey still unpatched (containsKey present)"
        elif kind == "avaritia":
            if b"getDeclaredMethod" in z.read("committee/nova/mods/avaritia/mixin/IItemStackExtensionMixin.class"):
                return False, "IItemStackExtensionMixin still uses reflection"
        elif kind == "alexsmobs":
            raw = z.read("com/github/alexthe666/alexsmobs/client/render/compat/AMSubmitBuffers$Recorder.class")
            # 1536 = 0x0600 (sipush 1536 => 0x11 0x06 0x00)
            if b"\x11\x06\x00" not in raw:
                return False, "AMSubmitBuffers$Recorder not raised to 512"
        return True, "ALREADY_PATCHED"


def apply_jar(jar_path: pathlib.Path, kind: str, asm_ctx: tuple[str, str, pathlib.Path] | None) -> str:
    ok, _ = check_jar(jar_path, kind)
    if ok:
        return "ALREADY_PATCHED"

    replacements: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zin:
        entries = zin.infolist()
        if kind == "ntgl":
            assert asm_ctx is not None
            java_exe, cp, tmpdir = asm_ctx
            e_path = "com/nukateam/ntgl/modules/data/DataEntry.class"
            k_path = "com/nukateam/ntgl/modules/data/DataKey.class"
            replacements[e_path] = run_asm_patch(java_exe, cp, tmpdir, "ntgl_entry", zin.read(e_path))
            replacements[k_path] = run_asm_patch(java_exe, cp, tmpdir, "ntgl_key", zin.read(k_path))
            detail = "patched DataEntry + DataKey"
        elif kind == "avaritia":
            assert asm_ctx is not None
            java_exe, cp, tmpdir = asm_ctx
            m_path = "committee/nova/mods/avaritia/mixin/IItemStackExtensionMixin.class"
            replacements[m_path] = run_asm_patch(java_exe, cp, tmpdir, "avaritia_self", zin.read(m_path))
            detail = "patched IItemStackExtensionMixin.getSelf"
        elif kind == "alexsmobs":
            assert asm_ctx is not None
            java_exe, cp, tmpdir = asm_ctx
            r_path = "com/github/alexthe666/alexsmobs/client/render/compat/AMSubmitBuffers$Recorder.class"
            replacements[r_path] = run_asm_patch(java_exe, cp, tmpdir, "alexsmobs_recorder", zin.read(r_path))
            detail = "patched AMSubmitBuffers$Recorder INITIAL 64->512"
        elif kind == "textures":
            fixed_count = 0
            for info in entries:
                n = info.filename
                if n.endswith(".png") and "/textures/block/" in n:
                    fixed = sanitize_near_binary_block_png(zin.read(n))
                    if fixed is not None:
                        replacements[n] = fixed
                        fixed_count += 1
            detail = f"sanitized {fixed_count} near-binary block PNG(s)"
        else:
            raise ValueError(kind)

        had_sigs = any(is_sig_entry(info.filename) for info in entries)
        tmp_out = jar_path.with_name(jar_path.name + ".oalgo_tmp")
        try:
            with zipfile.ZipFile(tmp_out, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                for info in entries:
                    n = info.filename
                    if is_sig_entry(n) or n == MARKER:
                        continue
                    data = replacements.get(n)
                    if data is None:
                        data = zin.read(n)
                        if had_sigs and n.upper() == "META-INF/MANIFEST.MF":
                            data = strip_manifest_digests(data)
                    out_info = zipfile.ZipInfo(filename=n, date_time=info.date_time)
                    out_info.external_attr = info.external_attr
                    # Preserve ZIP_STORED on nested JARs and any originally stored entries
                    if n.lower().endswith(".jar") or info.compress_type == zipfile.ZIP_STORED:
                        out_info.compress_type = zipfile.ZIP_STORED
                    else:
                        out_info.compress_type = zipfile.ZIP_DEFLATED
                    zout.writestr(out_info, data)
                m_info = zipfile.ZipInfo(filename=MARKER, date_time=FIXED_DATE_TIME)
                m_info.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(m_info, MARKER_BYTES)
        except Exception:
            if tmp_out.exists():
                tmp_out.unlink()
            raise

    try:
        with zipfile.ZipFile(tmp_out, "r") as zv:
            bad = zv.testzip()
            if bad is not None:
                raise RuntimeError(f"CRC check failed on {jar_path.name}: {bad}")
        os.replace(tmp_out, jar_path)
    finally:
        if tmp_out.exists():
            tmp_out.unlink()
    return f"PATCHED ({detail})"


def collect_targets(paths: list[str]) -> list[tuple[pathlib.Path, str]]:
    out: list[tuple[pathlib.Path, str]] = []
    for raw in paths:
        p = pathlib.Path(raw)
        if p.is_dir():
            for child in sorted(p.glob("*.jar")):
                k = classify_jar(child)
                if k:
                    out.append((child, k))
        elif p.is_file():
            k = classify_jar(p)
            if not k:
                raise SystemExit(f"Unsupported JAR target: {p.name}")
            out.append((p, k))
        else:
            raise SystemExit(f"Path not found: {p}")
    if not out:
        raise SystemExit("No matching target JARs found.")
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    ap.add_argument("--asm-dir", default=None, help="Directory containing OW2 ASM 9.x jars")
    ap.add_argument("targets", nargs="+", help="Target mod JAR(s) or mods directory")
    a = ap.parse_args()

    targets = collect_targets(a.targets)
    if a.check:
        all_ok = True
        for jar_p, kind in targets:
            ok, msg = check_jar(jar_p, kind)
            print(f"{'OK' if ok else 'NEEDS_PATCH'}: {jar_p.name} ({msg})")
            if not ok:
                all_ok = False
        return 0 if all_ok else 1

    needs_asm = any(k in ("ntgl", "avaritia", "alexsmobs") and not check_jar(p, k)[0] for p, k in targets)
    with tempfile.TemporaryDirectory() as td:
        asm_ctx = None
        if needs_asm:
            asm_jars = find_asm_jars(a.asm_dir)
            java_exe, cp = compile_asm_helper(pathlib.Path(td), asm_jars)
            asm_ctx = (java_exe, cp, pathlib.Path(td))
        for jar_p, kind in targets:
            res = apply_jar(jar_p, kind, asm_ctx)
            print(f"{res}: {jar_p.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
