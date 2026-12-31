#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x + PNG patcher for TaCZ-Suite-26.4.jar (FX sky depth clipping).

Fixes Bliss/Iris sky & volumetric cloud dark-square / diagonal-streak artifact when firing TaCZ guns:
  1. `com/tacz/guns/client/model/functional/MuzzleFlashRender.doRender`:
     - Replaces `RenderTypes.entityTranslucent(Identifier)` (depthWrite=true) with
       `RenderTypes.entityTranslucentEmissive(Identifier)` (depthWrite=false, Iris ENTITIES_EYES_TRANS).
     - Replaces `RenderTypes.energySwirl(Identifier, float, float)` (depthWrite=true, Iris
       ENTITIES_CUTOUT with blend=off!) with `POP; POP; RenderTypes.entityTranslucentEmissive(Identifier)`.
  2. `com/tacz/guns/client/renderer/entity/EntityBulletRenderer.lambda$renderTracerAmmo$0`:
     - Replaces tracer `RenderTypes.energySwirl(Identifier, float, float)` with
       `POP; POP; RenderTypes.entityTranslucentEmissive(Identifier)`.
  3. Pure-stdlib deterministic PNG border alpha cleanup (zero external deps, filter=0, zlib level=6):
     - `assets/tacz_tactical_breaching/textures/effect/muzzle_smoke_atlas.png`:
       clamp `a <= 5 -> 0` and zero 2px outer border alpha.
     - `assets/tacz/custom/tacz_default_gun/assets/tacz/textures/flash/common_muzzle_flash.png`:
       clamp `a <= 12 -> 0` and zero 2px outer border alpha.
     - `assets/tacz/custom/tacz_default_gun/assets/tacz/textures/particle/smoke_strip.png`:
       zero 1px outer border alpha.

Invariants:
  - `cr.accept(cn, 0)` + `ClassWriter(cr, ClassWriter.COMPUTE_MAXS)` ONLY (never `COMPUTE_FRAMES` / `EXPAND_FRAMES`).
  - Verifies `CheckClassAdapter(..., true)`, `BasicVerifier`, `major <= 69`, and zero duplicate `(name, desc)` members.
  - Preserves `ZIP_STORED` on directories and `META-INF/jarjar/*.jar` / `META-INF/jars/*.jar`, strips
    `.SF/.RSA/.DSA/.EC` signatures, verifies ZIP integrity, and replaces atomically.

Usage:
  python port/tools/patch_tacz_fx_sky_depth_26_4.py --check <jar_or_dir> [--asm-dir <dir>]
  python port/tools/patch_tacz_fx_sky_depth_26_4.py --apply <jar_or_dir> [--asm-dir <dir>]
  python port/tools/patch_tacz_fx_sky_depth_26_4.py --self-test [--asm-dir <dir>]
Exit codes: 0 up-to-date/applied, 1 pending (--check), 2 error.
"""
from __future__ import annotations

import argparse
import hashlib
import struct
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

TARGET_JAR = "TaCZ-Suite-26.4.jar"
MARKER_FIELD = "oalgo$taczFxSkyDepth"
MARKER_BYTES = MARKER_FIELD.encode("ascii")

MUZZLE_FLASH_CLASS = "com/tacz/guns/client/model/functional/MuzzleFlashRender.class"
MUZZLE_FLASH_METHOD = "doRender"
MUZZLE_FLASH_DESC = (
    "(IILcom/tacz/guns/client/resource/pojo/display/gun/MuzzleFlash;J"
    "Lcom/github/mcmodderanchor/simplebedrockmodel/v1/client/renderer/MultiBufferSource;)V"
)

BULLET_RENDERER_CLASS = "com/tacz/guns/client/renderer/entity/EntityBulletRenderer.class"
BULLET_RENDERER_METHOD = "lambda$renderTracerAmmo$0"
BULLET_RENDERER_DESC = (
    "(Lcom/tacz/guns/client/renderer/entity/EntityBulletRenderer$BulletRenderState;"
    "Lcom/mojang/blaze3d/vertex/PoseStack;[F"
    "Lcom/github/mcmodderanchor/simplebedrockmodel/v1/client/renderer/SubmitNodeMultiBufferSource;"
    "Lcom/tacz/guns/client/model/bedrock/BedrockModel;)V"
)

CLASS_SPECS: tuple[tuple[str, str, str, int, int], ...] = (
    # (class_entry, method_name, method_desc, expected_entityTranslucent, expected_energySwirl)
    (MUZZLE_FLASH_CLASS, MUZZLE_FLASH_METHOD, MUZZLE_FLASH_DESC, 1, 1),
    (BULLET_RENDERER_CLASS, BULLET_RENDERER_METHOD, BULLET_RENDERER_DESC, 0, 1),
)

PNG_SPECS: tuple[tuple[str, int, int], ...] = (
    # (entry_name, alpha_clamp_threshold_inclusive, outer_border_px_to_zero)
    ("assets/tacz_tactical_breaching/textures/effect/muzzle_smoke_atlas.png", 5, 2),
    ("assets/tacz/custom/tacz_default_gun/assets/tacz/textures/flash/common_muzzle_flash.png", 12, 2),
    ("assets/tacz/custom/tacz_default_gun/assets/tacz/textures/particle/smoke_strip.png", 0, 1),
)

JAVA_SRC = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchTaczFxSkyDepth {
    static final String RT = "net/minecraft/client/renderer/rendertype/RenderTypes";
    static final String ID = "net/minecraft/resources/Identifier";
    static final String RET = "Lnet/minecraft/client/renderer/rendertype/RenderType;";
    static final String DESC_1 = "(L" + ID + ";)" + RET;
    static final String DESC_3 = "(L" + ID + ";FF)" + RET;
    static final String MARKER_FIELD = "oalgo$taczFxSkyDepth";

    static boolean isStaticCall(AbstractInsnNode n, String owner, String name, String desc) {
        return n instanceof MethodInsnNode mi
                && mi.getOpcode() == Opcodes.INVOKESTATIC
                && owner.equals(mi.owner)
                && name.equals(mi.name)
                && desc.equals(mi.desc);
    }

    static boolean hasField(ClassNode cn, String name) {
        for (FieldNode f : cn.fields) {
            if (name.equals(f.name)) {
                return true;
            }
        }
        return false;
    }

    static void verify(byte[] bytes) {
        int major = ((bytes[6] & 0xFF) << 8) | (bytes[7] & 0xFF);
        if (major > Opcodes.V25) {
            throw new IllegalStateException("Class major > 69: " + major);
        }
        new ClassReader(bytes).accept(new CheckClassAdapter(new ClassWriter(0), true), 0);

        ClassNode vn = new ClassNode();
        new ClassReader(bytes).accept(vn, 0);
        Set<String> fields = new HashSet<>();
        for (FieldNode f : vn.fields) {
            if (!fields.add(f.name + ":" + f.desc)) {
                throw new IllegalStateException("Duplicate field in " + vn.name + ": " + f.name + ":" + f.desc);
            }
        }
        Set<String> methods = new HashSet<>();
        for (MethodNode m : vn.methods) {
            if (!methods.add(m.name + m.desc)) {
                throw new IllegalStateException("Duplicate method in " + vn.name + ": " + m.name + m.desc);
            }
            if ((m.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0 || m.instructions.size() == 0) {
                continue;
            }
            try {
                new Analyzer<>(new BasicVerifier()).analyze(vn.name, m);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed on " + vn.name + "." + m.name + m.desc + ": " + e.getMessage(), e);
            }
        }
    }

    public static void main(String[] args) throws Exception {
        if (args.length != 6) {
            throw new IllegalArgumentException(
                "Expected <in.class> <out.class> <methodName> <methodDesc> <expectTranslucent> <expectSwirl>"
            );
        }
        Path inPath = Path.of(args[0]);
        Path outPath = Path.of(args[1]);
        String methodName = args[2];
        String methodDesc = args[3];
        int expectTrans = Integer.parseInt(args[4]);
        int expectSwirl = Integer.parseInt(args[5]);

        byte[] raw = Files.readAllBytes(inPath);
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        MethodNode target = null;
        for (MethodNode m : cn.methods) {
            if (methodName.equals(m.name) && methodDesc.equals(m.desc)) {
                if (target != null) {
                    throw new IllegalStateException("Duplicate method " + cn.name + "." + methodName + methodDesc);
                }
                target = m;
            }
        }
        if (target == null) {
            throw new IllegalStateException("Missing method " + cn.name + "." + methodName + methodDesc);
        }

        List<MethodInsnNode> transSites = new ArrayList<>();
        List<MethodInsnNode> swirlSites = new ArrayList<>();
        int emissiveCount = 0;
        for (AbstractInsnNode n = target.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isStaticCall(n, RT, "entityTranslucent", DESC_1)) {
                transSites.add((MethodInsnNode) n);
            } else if (isStaticCall(n, RT, "energySwirl", DESC_3)) {
                swirlSites.add((MethodInsnNode) n);
            } else if (isStaticCall(n, RT, "entityTranslucentEmissive", DESC_1)) {
                emissiveCount++;
            }
        }

        boolean hasMarker = hasField(cn, MARKER_FIELD);
        int expectedTotal = expectTrans + expectSwirl;
        if (hasMarker && transSites.isEmpty() && swirlSites.isEmpty() && emissiveCount >= expectedTotal) {
            System.out.println("ALREADY_PATCHED " + cn.name);
            System.exit(10);
        }
        if (transSites.size() != expectTrans || swirlSites.size() != expectSwirl) {
            throw new IllegalStateException(
                "Unexpected sites in " + cn.name + "." + methodName
                + ": entityTranslucent=" + transSites.size() + " (expected " + expectTrans + ")"
                + ", energySwirl=" + swirlSites.size() + " (expected " + expectSwirl + ")"
                + ", emissive=" + emissiveCount + ", hasMarker=" + hasMarker
            );
        }

        for (MethodInsnNode mi : transSites) {
            mi.name = "entityTranslucentEmissive";
            mi.desc = DESC_1;
        }
        for (MethodInsnNode mi : swirlSites) {
            InsnList pops = new InsnList();
            pops.add(new InsnNode(Opcodes.POP));
            pops.add(new InsnNode(Opcodes.POP));
            target.instructions.insertBefore(mi, pops);
            mi.name = "entityTranslucentEmissive";
            mi.desc = DESC_1;
        }

        if (!hasMarker) {
            cn.fields.add(new FieldNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL | Opcodes.ACC_SYNTHETIC,
                MARKER_FIELD, "Z", null, Integer.valueOf(1)
            ));
        }

        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] outBytes = cw.toByteArray();
        verify(outBytes);
        Files.write(outPath, outBytes);
        System.out.println("PATCHED " + cn.name + " trans=" + transSites.size() + " swirl=" + swirlSites.size()
            + " " + raw.length + "->" + outBytes.length);
    }
}
"""


def _png_chunk(ctype: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(ctype + data) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + ctype + data + struct.pack(">I", crc)


def _decode_png_rgba(raw: bytes) -> tuple[int, int, bytearray]:
    if raw[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("Invalid PNG signature")
    pos = 8
    ihdr = None
    idat = bytearray()
    while pos + 8 <= len(raw):
        ln, ctype = struct.unpack_from(">I4s", raw, pos)
        pos += 8
        if pos + ln + 4 > len(raw):
            raise ValueError("Truncated PNG chunk")
        cdata = raw[pos : pos + ln]
        pos += ln + 4
        if ctype == b"IHDR":
            ihdr = struct.unpack(">IIBBBBB", cdata)
        elif ctype == b"IDAT":
            idat.extend(cdata)
        elif ctype == b"IEND":
            break
    if ihdr is None:
        raise ValueError("Missing PNG IHDR")
    w, h, bit_depth, color_type, comp, flt, interlace = ihdr
    if (bit_depth, color_type, comp, flt, interlace) != (8, 6, 0, 0, 0):
        raise ValueError(f"Unsupported PNG format: {ihdr}")
    buf = zlib.decompress(bytes(idat))
    stride = w * 4
    expected = h * (stride + 1)
    if len(buf) != expected:
        raise ValueError(f"PNG scanline size mismatch: got {len(buf)}, expected {expected}")
    out = bytearray(h * stride)
    for y in range(h):
        row_start = y * (stride + 1)
        f = buf[row_start]
        dst = y * stride
        prev = dst - stride
        if f == 0:
            out[dst : dst + stride] = buf[row_start + 1 : row_start + 1 + stride]
        elif f == 1:
            for x in range(stride):
                a = out[dst + x - 4] if x >= 4 else 0
                out[dst + x] = (buf[row_start + 1 + x] + a) & 0xFF
        elif f == 2:
            for x in range(stride):
                b = out[prev + x] if y > 0 else 0
                out[dst + x] = (buf[row_start + 1 + x] + b) & 0xFF
        elif f == 3:
            for x in range(stride):
                a = out[dst + x - 4] if x >= 4 else 0
                b = out[prev + x] if y > 0 else 0
                out[dst + x] = (buf[row_start + 1 + x] + ((a + b) >> 1)) & 0xFF
        elif f == 4:
            for x in range(stride):
                a = out[dst + x - 4] if x >= 4 else 0
                b = out[prev + x] if y > 0 else 0
                c = out[prev + x - 4] if (y > 0 and x >= 4) else 0
                p = a + b - c
                pa = abs(p - a)
                pb = abs(p - b)
                pc = abs(p - c)
                pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                out[dst + x] = (buf[row_start + 1 + x] + pr) & 0xFF
        else:
            raise ValueError(f"Unknown PNG filter {f}")
    return w, h, out


def _encode_png_rgba(w: int, h: int, pixels: bytes | bytearray) -> bytes:
    stride = w * 4
    scanlines = bytearray(h * (stride + 1))
    for y in range(h):
        dst = y * (stride + 1)
        src = y * stride
        scanlines[dst] = 0  # filter=None for deterministic output
        scanlines[dst + 1 : dst + 1 + stride] = pixels[src : src + stride]
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)
    idat = zlib.compress(bytes(scanlines), level=6)
    return b"\x89PNG\r\n\x1a\n" + _png_chunk(b"IHDR", ihdr) + _png_chunk(b"IDAT", idat) + _png_chunk(b"IEND", b"")


def _clean_png_alpha(raw: bytes, clamp_thresh: int, border_px: int) -> tuple[bool, bytes | None, int]:
    """Returns (changed, new_bytes_or_none, zeroed_pixel_count)."""
    w, h, px = _decode_png_rgba(raw)
    zeroed = 0
    for y in range(h):
        on_y_border = y < border_px or y >= h - border_px
        row_off = y * w * 4
        for x in range(w):
            a_idx = row_off + x * 4 + 3
            a = px[a_idx]
            if a == 0:
                continue
            if (on_y_border or x < border_px or x >= w - border_px) or (clamp_thresh > 0 and a <= clamp_thresh):
                px[a_idx] = 0
                zeroed += 1
    if zeroed == 0:
        return False, None, 0
    return True, _encode_png_rgba(w, h, px), zeroed


def _is_jij_entry(name: str) -> bool:
    low = name.lower()
    return (low.startswith("meta-inf/jarjar/") or low.startswith("meta-inf/jars/")) and low.endswith(".jar")


def resolve_jar(target: Path | None, mods_dir: Path | None) -> Path:
    if target is not None:
        if target.is_file():
            return target
        if target.is_dir():
            return target / TARGET_JAR
    if mods_dir is not None:
        return mods_dir / TARGET_JAR
    return Path(TARGET_JAR)


def _class_is_patched(data: bytes) -> bool:
    return MARKER_BYTES in data and b"entityTranslucentEmissive" in data


def check_jar(jar_path: Path) -> bool:
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for cls_entry, _, _, _, _ in CLASS_SPECS:
            if cls_entry not in names:
                raise FileNotFoundError(f"Missing {cls_entry} in {jar_path}")
            if not _class_is_patched(zf.read(cls_entry)):
                return False
        for png_entry, clamp_thresh, border_px in PNG_SPECS:
            if png_entry not in names:
                raise FileNotFoundError(f"Missing {png_entry} in {jar_path}")
            dirty, _, _ = _clean_png_alpha(zf.read(png_entry), clamp_thresh, border_px)
            if dirty:
                return False
    return True


def _rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_jar = jar_path.with_name(jar_path.name + ".oalgo.tmp")
    if tmp_jar.exists():
        tmp_jar.unlink()
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            tmp_jar, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
        ) as zout:
            seen: set[str] = set()
            for info in zin.infolist():
                name = info.filename
                if is_signature_entry(name):
                    continue
                if name in seen:
                    raise ValueError(f"Duplicate entry in source jar {jar_path.name}: {name}")
                seen.add(name)
                data = replacements.get(name)
                if data is None:
                    data = zin.read(name)
                oi = zipfile.ZipInfo(name, date_time=info.date_time)
                oi.external_attr = info.external_attr
                oi.internal_attr = info.internal_attr
                oi.create_system = info.create_system
                oi.comment = info.comment
                oi.extra = info.extra
                oi.compress_type = (
                    zipfile.ZIP_STORED
                    if (info.is_dir() or info.compress_type == zipfile.ZIP_STORED or _is_jij_entry(name))
                    else zipfile.ZIP_DEFLATED
                )
                zout.writestr(oi, data)
        with zipfile.ZipFile(tmp_jar, "r") as zchk:
            out_names = zchk.namelist()
            if len(out_names) != len(set(out_names)):
                raise ValueError(f"Duplicate entries in output jar {jar_path.name}")
        verify_zip_integrity(tmp_jar)
        atomic_replace(tmp_jar, jar_path)
    finally:
        if tmp_jar.exists():
            tmp_jar.unlink(missing_ok=True)


def apply_jar(jar_path: Path, asm_dir: str | None) -> int:
    if check_jar(jar_path):
        print(f"ALREADY_PATCHED: {jar_path}")
        return 0

    javac, java = find_java_tools()
    asm_cp = find_asm_classpath(asm_dir)

    replacements: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zin:
        names = set(zin.namelist())
        for cls_entry, _, _, _, _ in CLASS_SPECS:
            if cls_entry not in names:
                raise FileNotFoundError(f"Missing {cls_entry} in {jar_path}")
        for png_entry, clamp_thresh, border_px in PNG_SPECS:
            if png_entry not in names:
                raise FileNotFoundError(f"Missing {png_entry} in {jar_path}")
            raw_png = zin.read(png_entry)
            dirty, cleaned, zeroed = _clean_png_alpha(raw_png, clamp_thresh, border_px)
            if dirty and cleaned is not None:
                replacements[png_entry] = cleaned
                print(f"CLEANED_PNG {png_entry} zeroed={zeroed} {len(raw_png)}->{len(cleaned)}")
            else:
                print(f"ALREADY_CLEAN_PNG {png_entry}")

        need_classes = [spec for spec in CLASS_SPECS if not _class_is_patched(zin.read(spec[0]))]
        if need_classes:
            with tempfile.TemporaryDirectory(prefix="patch_tacz_fx_sky_") as td:
                tdir = Path(td)
                src = tdir / "PatchTaczFxSkyDepth.java"
                src.write_text(JAVA_SRC, encoding="utf-8")
                c = subprocess.run([javac, "-cp", asm_cp, "-d", str(tdir), str(src)], capture_output=True, text=True)
                if c.returncode != 0:
                    raise RuntimeError(f"javac failed:\n{c.stdout}\n{c.stderr}")
                cp = f"{tdir};{asm_cp}" if sys.platform == "win32" else f"{tdir}:{asm_cp}"
                for idx, (cls_entry, mname, mdesc, exp_t, exp_s) in enumerate(need_classes):
                    cls_in = tdir / f"in_{idx}.class"
                    cls_out = tdir / f"out_{idx}.class"
                    cls_in.write_bytes(zin.read(cls_entry))
                    r = subprocess.run(
                        [java, "-XX:AOTMode=off", "-cp", cp, "PatchTaczFxSkyDepth",
                         str(cls_in), str(cls_out), mname, mdesc, str(exp_t), str(exp_s)],
                        capture_output=True,
                        text=True,
                    )
                    if r.returncode == 10:
                        print(r.stdout.strip())
                        continue
                    if r.returncode != 0:
                        raise RuntimeError(f"ASM patch failed for {cls_entry}:\n{r.stdout}\n{r.stderr}")
                    replacements[cls_entry] = cls_out.read_bytes()
                    print(r.stdout.strip())

    if not replacements:
        print(f"ALREADY_PATCHED: {jar_path}")
        return 0

    _rewrite_jar(jar_path, replacements)
    print(f"APPLIED: {jar_path} (entries={len(replacements)})")
    return 0


def self_test(asm_dir: str | None) -> int:
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath(asm_dir)

    gen_src = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
public final class GenSynthTaczFxSky {
    static final String RT = "net/minecraft/client/renderer/rendertype/RenderTypes";
    static final String ID = "net/minecraft/resources/Identifier";
    static final String RET = "Lnet/minecraft/client/renderer/rendertype/RenderType;";

    static void emit(String outPath, String internal, String mname, String mdesc, boolean hasTrans, boolean hasSwirl) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cw.visit(Opcodes.V25, Opcodes.ACC_PUBLIC, internal, null, "java/lang/Object", null);
        MethodVisitor mv = cw.visitMethod(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, mname, mdesc, null, null);
        mv.visitCode();
        if (hasTrans) {
            mv.visitInsn(Opcodes.ACONST_NULL);
            mv.visitMethodInsn(Opcodes.INVOKESTATIC, RT, "entityTranslucent", "(L" + ID + ";)" + RET, false);
            mv.visitInsn(Opcodes.POP);
        }
        if (hasSwirl) {
            mv.visitInsn(Opcodes.ACONST_NULL);
            mv.visitInsn(Opcodes.FCONST_1);
            mv.visitInsn(Opcodes.FCONST_1);
            mv.visitMethodInsn(Opcodes.INVOKESTATIC, RT, "energySwirl", "(L" + ID + ";FF)" + RET, false);
            mv.visitInsn(Opcodes.POP);
        }
        mv.visitInsn(Opcodes.RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();
        cw.visitEnd();
        Files.write(Path.of(outPath), cw.toByteArray());
    }

    public static void main(String[] args) throws Exception {
        emit(args[0], args[1], args[2], args[3], Boolean.parseBoolean(args[4]), Boolean.parseBoolean(args[5]));
    }
}
"""

    def make_test_png(w: int, h: int, border_a: int, faint_a: int, core_a: int) -> bytes:
        px = bytearray(w * h * 4)
        for y in range(h):
            for x in range(w):
                idx = (y * w + x) * 4
                px[idx : idx + 3] = b"\xff\x80\x40"
                if x == 0 or y == 0 or x == w - 1 or y == h - 1:
                    px[idx + 3] = border_a
                elif x == w // 2 and y == h // 2:
                    px[idx + 3] = core_a
                elif x == 2 and y == 2:
                    px[idx + 3] = faint_a
        return _encode_png_rgba(w, h, px)

    with tempfile.TemporaryDirectory(prefix="tacz_fx_sky_selftest_") as td:
        tdir = Path(td)
        (tdir / "GenSynthTaczFxSky.java").write_text(gen_src, encoding="utf-8")
        c = subprocess.run(
            [javac, "-cp", asm_cp, "-d", str(tdir), str(tdir / "GenSynthTaczFxSky.java")],
            capture_output=True, text=True,
        )
        assert c.returncode == 0, f"javac synth failed:\n{c.stdout}\n{c.stderr}"
        cp = f"{tdir};{asm_cp}" if sys.platform == "win32" else f"{tdir}:{asm_cp}"

        entries: dict[str, bytes] = {}
        for idx, (cls_entry, mname, mdesc, exp_t, exp_s) in enumerate(CLASS_SPECS):
            out_cls = tdir / f"synth_{idx}.class"
            g = subprocess.run(
                [java, "-XX:AOTMode=off", "-cp", cp, "GenSynthTaczFxSky",
                 str(out_cls), cls_entry[:-6], mname, mdesc, str(exp_t > 0).lower(), str(exp_s > 0).lower()],
                capture_output=True, text=True,
            )
            assert g.returncode == 0, f"synth gen failed:\n{g.stdout}\n{g.stderr}"
            entries[cls_entry] = out_cls.read_bytes()

        entries[PNG_SPECS[0][0]] = make_test_png(8, 8, 1, 5, 200)
        entries[PNG_SPECS[1][0]] = make_test_png(8, 8, 11, 12, 220)
        entries[PNG_SPECS[2][0]] = make_test_png(8, 8, 64, 64, 240)

        def make_jar(p: Path) -> None:
            with zipfile.ZipFile(p, "w", compression=zipfile.ZIP_DEFLATED) as z:
                for name, raw in entries.items():
                    z.writestr(zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0)), raw)
                jij = zipfile.ZipInfo("META-INF/jarjar/dummy.jar", date_time=(2026, 1, 1, 0, 0, 0))
                jij.compress_type = zipfile.ZIP_STORED
                z.writestr(jij, b"PK\x05\x06" + b"\x00" * 18)
                z.writestr(zipfile.ZipInfo("META-INF/DUMMY.SF", date_time=(2026, 1, 1, 0, 0, 0)), b"Signature-Version: 1.0\n")

        j1 = tdir / "a.jar"
        j2 = tdir / "b.jar"
        make_jar(j1)
        make_jar(j2)

        assert not check_jar(j1), "unpatched jar must report pending"
        assert apply_jar(j1, asm_dir) == 0, "apply failed"
        assert check_jar(j1), "patched jar must report patched"
        h1 = hashlib.sha256(j1.read_bytes()).hexdigest()

        assert apply_jar(j1, asm_dir) == 0, "idempotent apply failed"
        assert hashlib.sha256(j1.read_bytes()).hexdigest() == h1, "patch must be idempotent"

        assert apply_jar(j2, asm_dir) == 0, "second apply failed"
        assert hashlib.sha256(j2.read_bytes()).hexdigest() == h1, "patch must be deterministic"

        with zipfile.ZipFile(j1, "r") as z:
            assert "META-INF/DUMMY.SF" not in z.namelist(), "signature file must be stripped"
            assert z.getinfo("META-INF/jarjar/dummy.jar").compress_type == zipfile.ZIP_STORED, "JiJ must be ZIP_STORED"
            # Verify core pixel retained and border/faint pixels zeroed
            _, _, p0 = _decode_png_rgba(z.read(PNG_SPECS[0][0]))
            assert p0[(4 * 8 + 4) * 4 + 3] == 200 and p0[(2 * 8 + 2) * 4 + 3] == 0 and p0[3] == 0
            _, _, p1 = _decode_png_rgba(z.read(PNG_SPECS[1][0]))
            assert p1[(4 * 8 + 4) * 4 + 3] == 220 and p1[(2 * 8 + 2) * 4 + 3] == 0 and p1[3] == 0
            _, _, p2 = _decode_png_rgba(z.read(PNG_SPECS[2][0]))
            assert p2[(4 * 8 + 4) * 4 + 3] == 240 and p2[(2 * 8 + 2) * 4 + 3] == 64 and p2[3] == 0

    print(f"SELF_TEST_PASS IDEM=True DET=True PNG=True sha256={h1}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Fix TaCZ muzzle flash / tracer depthWrite & FX PNG borders for Iris/Bliss.")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true", help="Exit 0 if patched, 1 if pending")
    g.add_argument("--apply", action="store_true", help="Apply patch atomically")
    g.add_argument("--self-test", action="store_true", help="Run synthetic idempotency & determinism self-test")
    ap.add_argument("--mods", type=Path, default=None, help="Mods directory containing TaCZ-Suite-26.4.jar")
    ap.add_argument("--asm-dir", type=str, default=None, help="Optional folder containing OW2 ASM 9 jars")
    ap.add_argument("target", nargs="?", type=Path, default=None, help="Optional JAR or directory path")
    args = ap.parse_args(argv)

    if args.self_test:
        return self_test(args.asm_dir)

    jar_path = resolve_jar(args.target, args.mods)
    if not jar_path.is_file():
        sys.stderr.write(f"Jar not found: {jar_path}\n")
        return 2
    try:
        if args.check:
            ok = check_jar(jar_path)
            print(("PATCHED: " if ok else "PENDING: ") + str(jar_path))
            return 0 if ok else 1
        return apply_jar(jar_path, args.asm_dir)
    except Exception as exc:
        sys.stderr.write(f"ERROR: {exc}\n")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
