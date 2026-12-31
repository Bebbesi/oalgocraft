#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Tinkers-Suite-26.4.jar (Mantle FluidRenderer).

Fixes Bliss/Iris shader Render Frame crash (MC 26.4 / NeoForge 26.4.0.32-beta / Iris 1.12.5):
  java.lang.IllegalStateException: Missing elements in vertex:
    at com.mojang.blaze3d.vertex.BufferBuilder.endLastVertex(BufferBuilder.java:144)
    at slimeknights.mantle.client.render.FluidRenderer.putTexturedQuad(FluidRenderer.java:181)
    at net.irisshaders.iris.shadows.ShadowRenderer.renderShadowPass(ShadowRenderer.java:557)

Root cause:
  `MantleRenderTypes.FLUID` uses `RenderTypes.translucentMovingBlock()` (`DefaultVertexFormat.BLOCK`
  -> `IrisVertexFormats.TERRAIN`, requiring `Normal`) and `MantleRenderTypes.TRANSLUCENT_FULLBRIGHT`
  uses `Sheets.translucentBlockItemSheet()` (`DefaultVertexFormat.ENTITY` -> `IrisVertexFormats.ENTITY`,
  requiring `UV1` overlay and `Normal`). `FluidRenderer.putTexturedQuad` only wrote `addVertex`,
  `setColor`, `setUv`, and `setLight`, omitting `setUv1` and `setNormal` on all 24 vertices.

Fix:
  - Adds private static helper `oalgo$finishFluidVertex(VertexConsumer, Matrix4f, Direction)` to
    `slimeknights/mantle/client/render/FluidRenderer` that emits `setUv1(0, 10)` (`NO_OVERLAY`, a
    no-op on `BLOCK`/`TERRAIN` formats and required on `ENTITY` formats) and `setNormal(nx, ny, nz)`
    using the face unit vector transformed by the upper-3x3 of `matrix` and normalized.
  - Invokes `oalgo$finishFluidVertex` immediately after every `VertexConsumer.setLight(int)` call
    in `putTexturedQuad` (all 24 vertices, 6 faces x 4 vertices; zero stack/local/frame delta).

Invariants:
  - `cr.accept(cn, 0)` + `ClassWriter(cr, ClassWriter.COMPUTE_MAXS)` ONLY (never `COMPUTE_FRAMES` / `EXPAND_FRAMES`).
  - Explicit `F_FULL` `FrameNode`s, `CheckClassAdapter`, `BasicVerifier`, `major <= 69`, and binary
    duplicate `(name, desc)` member checks.
  - Preserves `ZIP_STORED` on directories and nested JiJ JARs (`META-INF/jarjar/*.jar`,
    `META-INF/jars/*.jar`), strips `.SF/.RSA/.DSA/.EC` signatures, atomic replace.

Usage:
  py -3.14 port/tools/patch_mantle_fluidrenderer_vertex_attrs_26_4.py --check <jar_or_dir> [--asm-dir <dir>]
  py -3.14 port/tools/patch_mantle_fluidrenderer_vertex_attrs_26_4.py --apply <jar_or_dir> [--asm-dir <dir>]
  py -3.14 port/tools/patch_mantle_fluidrenderer_vertex_attrs_26_4.py --self-test [--asm-dir <dir>]
Exit codes: 0 up-to-date/applied, 1 pending (--check), 2 error.
"""
from __future__ import annotations

import argparse
import hashlib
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
    verify_zip_integrity,
)

TARGET_JAR = "Tinkers-Suite-26.4.jar"
TARGET_ENTRY = "slimeknights/mantle/client/render/FluidRenderer.class"
MARKER_BYTES = b"oalgo$mantleFluidVertexAttrs"

JAVA_SRC = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchMantleFluidVertexAttrs {
    static final String OWNER = "slimeknights/mantle/client/render/FluidRenderer";
    static final String VC = "com/mojang/blaze3d/vertex/VertexConsumer";
    static final String VC_DESC = "L" + VC + ";";
    static final String MAT4F = "org/joml/Matrix4f";
    static final String DIR = "net/minecraft/core/Direction";
    static final String MARKER_FIELD = "oalgo$mantleFluidVertexAttrs";
    static final String HELPER_NAME = "oalgo$finishFluidVertex";
    static final String HELPER_DESC = "(" + VC_DESC + "L" + MAT4F + ";L" + DIR + ";)" + VC_DESC;
    static final String PUT_QUAD_DESC =
        "(" + VC_DESC
        + "L" + MAT4F + ";"
        + "Lnet/minecraft/client/renderer/texture/TextureAtlasSprite;"
        + "Lorg/joml/Vector3f;Lorg/joml/Vector3f;"
        + "L" + DIR + ";IIIZ)V";

    static boolean hasField(ClassNode cn, String name) {
        for (FieldNode f : cn.fields) {
            if (name.equals(f.name)) return true;
        }
        return false;
    }

    static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) return true;
        }
        return false;
    }

    static MethodNode buildHelper() {
        MethodNode m = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            HELPER_NAME, HELPER_DESC, null, null
        );
        // Locals:
        // 0: vc (VertexConsumer), 1: matrix (Matrix4f), 2: face (Direction)
        // 3: sx (F), 4: sy (F), 5: sz (F)
        // 6: nx (F), 7: ny (F), 8: nz (F)
        // 9: lenSq (F), 10: inv (F)
        Label fallbackLabel = new Label();
        Label emitLabel = new Label();

        // vc.setUv1(0, 10);
        m.visitVarInsn(Opcodes.ALOAD, 0);
        m.visitInsn(Opcodes.ICONST_0);
        m.visitIntInsn(Opcodes.BIPUSH, 10);
        m.visitMethodInsn(Opcodes.INVOKEINTERFACE, VC, "setUv1", "(II)" + VC_DESC, true);
        m.visitInsn(Opcodes.POP);

        // float sx = (float) face.getStepX(), sy = ..., sz = ...
        m.visitVarInsn(Opcodes.ALOAD, 2);
        m.visitMethodInsn(Opcodes.INVOKEVIRTUAL, DIR, "getStepX", "()I", false);
        m.visitInsn(Opcodes.I2F);
        m.visitVarInsn(Opcodes.FSTORE, 3);

        m.visitVarInsn(Opcodes.ALOAD, 2);
        m.visitMethodInsn(Opcodes.INVOKEVIRTUAL, DIR, "getStepY", "()I", false);
        m.visitInsn(Opcodes.I2F);
        m.visitVarInsn(Opcodes.FSTORE, 4);

        m.visitVarInsn(Opcodes.ALOAD, 2);
        m.visitMethodInsn(Opcodes.INVOKEVIRTUAL, DIR, "getStepZ", "()I", false);
        m.visitInsn(Opcodes.I2F);
        m.visitVarInsn(Opcodes.FSTORE, 5);

        // nx = sx; ny = sy; nz = sz;
        m.visitVarInsn(Opcodes.FLOAD, 3);
        m.visitVarInsn(Opcodes.FSTORE, 6);
        m.visitVarInsn(Opcodes.FLOAD, 4);
        m.visitVarInsn(Opcodes.FSTORE, 7);
        m.visitVarInsn(Opcodes.FLOAD, 5);
        m.visitVarInsn(Opcodes.FSTORE, 8);

        // if (matrix == null) goto emitLabel;
        m.visitVarInsn(Opcodes.ALOAD, 1);
        m.visitJumpInsn(Opcodes.IFNULL, emitLabel);

        // nx = matrix.m00()*sx + matrix.m10()*sy + matrix.m20()*sz
        m.visitVarInsn(Opcodes.ALOAD, 1);
        m.visitMethodInsn(Opcodes.INVOKEVIRTUAL, MAT4F, "m00", "()F", false);
        m.visitVarInsn(Opcodes.FLOAD, 3);
        m.visitInsn(Opcodes.FMUL);
        m.visitVarInsn(Opcodes.ALOAD, 1);
        m.visitMethodInsn(Opcodes.INVOKEVIRTUAL, MAT4F, "m10", "()F", false);
        m.visitVarInsn(Opcodes.FLOAD, 4);
        m.visitInsn(Opcodes.FMUL);
        m.visitInsn(Opcodes.FADD);
        m.visitVarInsn(Opcodes.ALOAD, 1);
        m.visitMethodInsn(Opcodes.INVOKEVIRTUAL, MAT4F, "m20", "()F", false);
        m.visitVarInsn(Opcodes.FLOAD, 5);
        m.visitInsn(Opcodes.FMUL);
        m.visitInsn(Opcodes.FADD);
        m.visitVarInsn(Opcodes.FSTORE, 6);

        // ny = matrix.m01()*sx + matrix.m11()*sy + matrix.m21()*sz
        m.visitVarInsn(Opcodes.ALOAD, 1);
        m.visitMethodInsn(Opcodes.INVOKEVIRTUAL, MAT4F, "m01", "()F", false);
        m.visitVarInsn(Opcodes.FLOAD, 3);
        m.visitInsn(Opcodes.FMUL);
        m.visitVarInsn(Opcodes.ALOAD, 1);
        m.visitMethodInsn(Opcodes.INVOKEVIRTUAL, MAT4F, "m11", "()F", false);
        m.visitVarInsn(Opcodes.FLOAD, 4);
        m.visitInsn(Opcodes.FMUL);
        m.visitInsn(Opcodes.FADD);
        m.visitVarInsn(Opcodes.ALOAD, 1);
        m.visitMethodInsn(Opcodes.INVOKEVIRTUAL, MAT4F, "m21", "()F", false);
        m.visitVarInsn(Opcodes.FLOAD, 5);
        m.visitInsn(Opcodes.FMUL);
        m.visitInsn(Opcodes.FADD);
        m.visitVarInsn(Opcodes.FSTORE, 7);

        // nz = matrix.m02()*sx + matrix.m12()*sy + matrix.m22()*sz
        m.visitVarInsn(Opcodes.ALOAD, 1);
        m.visitMethodInsn(Opcodes.INVOKEVIRTUAL, MAT4F, "m02", "()F", false);
        m.visitVarInsn(Opcodes.FLOAD, 3);
        m.visitInsn(Opcodes.FMUL);
        m.visitVarInsn(Opcodes.ALOAD, 1);
        m.visitMethodInsn(Opcodes.INVOKEVIRTUAL, MAT4F, "m12", "()F", false);
        m.visitVarInsn(Opcodes.FLOAD, 4);
        m.visitInsn(Opcodes.FMUL);
        m.visitInsn(Opcodes.FADD);
        m.visitVarInsn(Opcodes.ALOAD, 1);
        m.visitMethodInsn(Opcodes.INVOKEVIRTUAL, MAT4F, "m22", "()F", false);
        m.visitVarInsn(Opcodes.FLOAD, 5);
        m.visitInsn(Opcodes.FMUL);
        m.visitInsn(Opcodes.FADD);
        m.visitVarInsn(Opcodes.FSTORE, 8);

        // float lenSq = nx*nx + ny*ny + nz*nz;
        m.visitVarInsn(Opcodes.FLOAD, 6);
        m.visitVarInsn(Opcodes.FLOAD, 6);
        m.visitInsn(Opcodes.FMUL);
        m.visitVarInsn(Opcodes.FLOAD, 7);
        m.visitVarInsn(Opcodes.FLOAD, 7);
        m.visitInsn(Opcodes.FMUL);
        m.visitInsn(Opcodes.FADD);
        m.visitVarInsn(Opcodes.FLOAD, 8);
        m.visitVarInsn(Opcodes.FLOAD, 8);
        m.visitInsn(Opcodes.FMUL);
        m.visitInsn(Opcodes.FADD);
        m.visitVarInsn(Opcodes.FSTORE, 9);

        // if (lenSq <= 1.0e-12f) goto fallbackLabel;
        m.visitVarInsn(Opcodes.FLOAD, 9);
        m.visitLdcInsn(Float.valueOf(1.0e-12f));
        m.visitInsn(Opcodes.FCMPL);
        m.visitJumpInsn(Opcodes.IFLE, fallbackLabel);

        // float inv = 1.0f / (float) Math.sqrt((double) lenSq);
        m.visitInsn(Opcodes.FCONST_1);
        m.visitVarInsn(Opcodes.FLOAD, 9);
        m.visitInsn(Opcodes.F2D);
        m.visitMethodInsn(Opcodes.INVOKESTATIC, "java/lang/Math", "sqrt", "(D)D", false);
        m.visitInsn(Opcodes.D2F);
        m.visitInsn(Opcodes.FDIV);
        m.visitVarInsn(Opcodes.FSTORE, 10);

        // nx *= inv; ny *= inv; nz *= inv;
        m.visitVarInsn(Opcodes.FLOAD, 6);
        m.visitVarInsn(Opcodes.FLOAD, 10);
        m.visitInsn(Opcodes.FMUL);
        m.visitVarInsn(Opcodes.FSTORE, 6);
        m.visitVarInsn(Opcodes.FLOAD, 7);
        m.visitVarInsn(Opcodes.FLOAD, 10);
        m.visitInsn(Opcodes.FMUL);
        m.visitVarInsn(Opcodes.FSTORE, 7);
        m.visitVarInsn(Opcodes.FLOAD, 8);
        m.visitVarInsn(Opcodes.FLOAD, 10);
        m.visitInsn(Opcodes.FMUL);
        m.visitVarInsn(Opcodes.FSTORE, 8);
        m.visitJumpInsn(Opcodes.GOTO, emitLabel);

        // fallbackLabel:
        m.visitLabel(fallbackLabel);
        m.visitFrame(Opcodes.F_FULL, 10, new Object[] {
            VC, MAT4F, DIR, Opcodes.FLOAT, Opcodes.FLOAT, Opcodes.FLOAT,
            Opcodes.FLOAT, Opcodes.FLOAT, Opcodes.FLOAT, Opcodes.FLOAT
        }, 0, new Object[0]);
        m.visitVarInsn(Opcodes.FLOAD, 3);
        m.visitVarInsn(Opcodes.FSTORE, 6);
        m.visitVarInsn(Opcodes.FLOAD, 4);
        m.visitVarInsn(Opcodes.FSTORE, 7);
        m.visitVarInsn(Opcodes.FLOAD, 5);
        m.visitVarInsn(Opcodes.FSTORE, 8);

        // emitLabel: return vc.setNormal(nx, ny, nz);
        m.visitLabel(emitLabel);
        m.visitFrame(Opcodes.F_FULL, 9, new Object[] {
            VC, MAT4F, DIR, Opcodes.FLOAT, Opcodes.FLOAT, Opcodes.FLOAT,
            Opcodes.FLOAT, Opcodes.FLOAT, Opcodes.FLOAT
        }, 0, new Object[0]);
        m.visitVarInsn(Opcodes.ALOAD, 0);
        m.visitVarInsn(Opcodes.FLOAD, 6);
        m.visitVarInsn(Opcodes.FLOAD, 7);
        m.visitVarInsn(Opcodes.FLOAD, 8);
        m.visitMethodInsn(Opcodes.INVOKEINTERFACE, VC, "setNormal", "(FFF)" + VC_DESC, true);
        m.visitInsn(Opcodes.ARETURN);
        m.visitMaxs(0, 0);
        return m;
    }

    static void verify(byte[] bytes) {
        int major = ((bytes[6] & 0xFF) << 8) | (bytes[7] & 0xFF);
        if (major > Opcodes.V25) {
            throw new IllegalStateException("Class major > 69: " + major);
        }
        ClassNode vn = new ClassNode();
        new ClassReader(bytes).accept(new CheckClassAdapter(vn, false), 0);
        Set<String> fields = new HashSet<>();
        for (FieldNode f : vn.fields) {
            if (!fields.add(f.name + ":" + f.desc)) {
                throw new IllegalStateException("Duplicate field: " + f.name + ":" + f.desc);
            }
        }
        Set<String> methods = new HashSet<>();
        for (MethodNode m : vn.methods) {
            if (!methods.add(m.name + m.desc)) {
                throw new IllegalStateException("Duplicate method: " + m.name + m.desc);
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
        String mode = args[0];
        Path in = Path.of(args[1]);
        byte[] raw = Files.readAllBytes(in);
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);

        boolean already = hasField(cn, MARKER_FIELD) && hasMethod(cn, HELPER_NAME, HELPER_DESC);
        if ("check".equals(mode)) {
            System.out.println(already ? "PATCHED" : "PENDING");
            System.exit(already ? 0 : 1);
        }
        if (already) {
            System.out.println("ALREADY_PATCHED");
            System.exit(10);
        }

        MethodNode target = null;
        for (MethodNode m : cn.methods) {
            if ("putTexturedQuad".equals(m.name) && PUT_QUAD_DESC.equals(m.desc)) {
                target = m;
                break;
            }
        }
        if (target == null) {
            throw new IllegalStateException("Missing FluidRenderer.putTexturedQuad" + PUT_QUAD_DESC);
        }

        List<MethodInsnNode> sites = new ArrayList<>();
        for (AbstractInsnNode n = target.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKEINTERFACE
                    && VC.equals(mi.owner)
                    && "setLight".equals(mi.name)
                    && ("(I)" + VC_DESC).equals(mi.desc)) {
                sites.add(mi);
            }
        }
        int expectedSites = args.length >= 4 ? Integer.parseInt(args[3]) : 24;
        if (sites.size() != expectedSites) {
            throw new IllegalStateException("Expected " + expectedSites + " setLight sites in putTexturedQuad, found " + sites.size());
        }

        for (MethodInsnNode mi : sites) {
            InsnList hook = new InsnList();
            hook.add(new VarInsnNode(Opcodes.ALOAD, 1));
            hook.add(new VarInsnNode(Opcodes.ALOAD, 5));
            hook.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, HELPER_NAME, HELPER_DESC, false));
            target.instructions.insert(mi, hook);
        }

        cn.fields.add(new FieldNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
            MARKER_FIELD, "Z", null, Integer.valueOf(1)
        ));
        cn.methods.add(buildHelper());

        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] outBytes = cw.toByteArray();
        verify(outBytes);
        Files.write(Path.of(args[2]), outBytes);
        System.out.println("PATCHED sites=" + sites.size() + " " + raw.length + "->" + outBytes.length);
    }
}
"""


def _is_jij_entry(name: str) -> bool:
    return (name.startswith("META-INF/jarjar/") or name.startswith("META-INF/jars/")) and name.endswith(".jar")


def resolve_jar(target: Path | None, mods_dir: Path | None) -> Path:
    if target is not None:
        if target.is_file():
            return target
        if target.is_dir():
            return target / TARGET_JAR
    if mods_dir is not None:
        return mods_dir / TARGET_JAR
    return Path(TARGET_JAR)


def check_jar(jar_path: Path) -> bool:
    with zipfile.ZipFile(jar_path, "r") as z:
        if TARGET_ENTRY not in z.namelist():
            raise FileNotFoundError(f"Missing {TARGET_ENTRY} in {jar_path}")
        raw = z.read(TARGET_ENTRY)
        return MARKER_BYTES in raw and b"oalgo$finishFluidVertex" in raw


def apply_jar(jar_path: Path, asm_dir: str | None, *, expected_sites: int = 24) -> int:
    if check_jar(jar_path):
        print(f"ALREADY_PATCHED: {jar_path}")
        return 0

    javac, java = find_java_tools()
    asm_cp = find_asm_classpath(asm_dir)

    with tempfile.TemporaryDirectory(prefix="patch_mantle_fluid_") as td:
        tdir = Path(td)
        src = tdir / "PatchMantleFluidVertexAttrs.java"
        src.write_text(JAVA_SRC, encoding="utf-8")
        c = subprocess.run([javac, "-cp", asm_cp, "-d", str(tdir), str(src)], capture_output=True, text=True)
        if c.returncode != 0:
            raise RuntimeError(f"javac failed:\n{c.stdout}\n{c.stderr}")

        with zipfile.ZipFile(jar_path, "r") as zin:
            if TARGET_ENTRY not in zin.namelist():
                raise FileNotFoundError(f"Missing {TARGET_ENTRY} in {jar_path}")
            raw_cls = zin.read(TARGET_ENTRY)

        cls_in = tdir / "FluidRenderer.in.class"
        cls_out = tdir / "FluidRenderer.out.class"
        cls_in.write_bytes(raw_cls)

        cp = f"{tdir};{asm_cp}" if sys.platform == "win32" else f"{tdir}:{asm_cp}"
        r = subprocess.run(
            [java, "-XX:AOTMode=off", "-cp", cp, "PatchMantleFluidVertexAttrs", "apply", str(cls_in), str(cls_out), str(expected_sites)],
            capture_output=True, text=True,
        )
        if r.returncode == 10:
            print(f"ALREADY_PATCHED: {jar_path}")
            return 0
        if r.returncode != 0:
            raise RuntimeError(f"ASM patch failed:\n{r.stdout}\n{r.stderr}")
        patched_cls = cls_out.read_bytes()
        print(r.stdout.strip())

        tmp_jar = jar_path.with_name(jar_path.name + ".oalgo.tmp")
        if tmp_jar.exists():
            tmp_jar.unlink()
        try:
            with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
                tmp_jar, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
            ) as zout:
                for info in zin.infolist():
                    if is_signature_entry(info.filename):
                        continue
                    data = patched_cls if info.filename == TARGET_ENTRY else zin.read(info.filename)
                    oi = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                    oi.external_attr = info.external_attr
                    oi.internal_attr = info.internal_attr
                    oi.create_system = info.create_system
                    oi.comment = info.comment
                    oi.extra = info.extra
                    oi.compress_type = (
                        zipfile.ZIP_STORED
                        if (info.is_dir() or info.compress_type == zipfile.ZIP_STORED or _is_jij_entry(info.filename))
                        else zipfile.ZIP_DEFLATED
                    )
                    zout.writestr(oi, data)
            verify_zip_integrity(tmp_jar)
            atomic_replace(tmp_jar, jar_path)
        finally:
            if tmp_jar.exists():
                tmp_jar.unlink(missing_ok=True)

    print(f"APPLIED: {jar_path}")
    return 0


def self_test(asm_dir: str | None) -> int:
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath(asm_dir)

    gen_src = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
public final class GenSynthFluidRenderer {
    public static void main(String[] args) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cw.visit(Opcodes.V21, Opcodes.ACC_PUBLIC, "slimeknights/mantle/client/render/FluidRenderer", null, "java/lang/Object", null);
        String vc = "com/mojang/blaze3d/vertex/VertexConsumer";
        String desc = "(L" + vc + ";Lorg/joml/Matrix4f;Lnet/minecraft/client/renderer/texture/TextureAtlasSprite;Lorg/joml/Vector3f;Lorg/joml/Vector3f;Lnet/minecraft/core/Direction;IIIZ)V";
        MethodVisitor mv = cw.visitMethod(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "putTexturedQuad", desc, null, null);
        mv.visitCode();
        for (int i = 0; i < 4; i++) {
            mv.visitVarInsn(Opcodes.ALOAD, 0);
            mv.visitVarInsn(Opcodes.ILOAD, 7);
            mv.visitMethodInsn(Opcodes.INVOKEINTERFACE, vc, "setLight", "(I)L" + vc + ";", true);
            mv.visitInsn(Opcodes.POP);
        }
        mv.visitInsn(Opcodes.RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();
        cw.visitEnd();
        Files.write(Path.of(args[0]), cw.toByteArray());
    }
}
"""
    with tempfile.TemporaryDirectory(prefix="mantle_fluid_selftest_") as td:
        tdir = Path(td)
        (tdir / "GenSynthFluidRenderer.java").write_text(gen_src, encoding="utf-8")
        c = subprocess.run([javac, "-cp", asm_cp, "-d", str(tdir), str(tdir / "GenSynthFluidRenderer.java")], capture_output=True, text=True)
        assert c.returncode == 0, c.stderr
        synth_cls = tdir / "FluidRenderer.class"
        cp = f"{tdir};{asm_cp}" if sys.platform == "win32" else f"{tdir}:{asm_cp}"
        g = subprocess.run([java, "-XX:AOTMode=off", "-cp", cp, "GenSynthFluidRenderer", str(synth_cls)], capture_output=True, text=True)
        assert g.returncode == 0, g.stderr
        raw_cls = synth_cls.read_bytes()

        def make_jar(p: Path) -> None:
            with zipfile.ZipFile(p, "w", compression=zipfile.ZIP_DEFLATED) as z:
                zi = zipfile.ZipInfo(TARGET_ENTRY, date_time=(2026, 1, 1, 0, 0, 0))
                z.writestr(zi, raw_cls)
                jij = zipfile.ZipInfo("META-INF/jarjar/dummy.jar", date_time=(2026, 1, 1, 0, 0, 0))
                jij.compress_type = zipfile.ZIP_STORED
                z.writestr(jij, b"PK\x05\x06" + b"\x00" * 18)

        j1 = tdir / "a.jar"
        j2 = tdir / "b.jar"
        make_jar(j1)
        make_jar(j2)
        assert not check_jar(j1)
        assert apply_jar(j1, asm_dir, expected_sites=4) == 0
        assert check_jar(j1)
        h1 = hashlib.sha256(j1.read_bytes()).hexdigest()
        assert apply_jar(j1, asm_dir, expected_sites=4) == 0
        h1_idem = hashlib.sha256(j1.read_bytes()).hexdigest()
        assert h1 == h1_idem, "Not idempotent"
        assert apply_jar(j2, asm_dir, expected_sites=4) == 0
        h2 = hashlib.sha256(j2.read_bytes()).hexdigest()
        assert h1 == h2, "Not deterministic"
        with zipfile.ZipFile(j1, "r") as z:
            assert z.getinfo("META-INF/jarjar/dummy.jar").compress_type == zipfile.ZIP_STORED
    print("SELF_TEST_PASS IDEM=True DET=True")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Patch Mantle FluidRenderer.putTexturedQuad to emit UV1 + Normal for Iris/Bliss")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true", help="Exit 0 if patched, 1 if pending")
    g.add_argument("--apply", action="store_true", help="Apply patch atomically")
    g.add_argument("--self-test", action="store_true", help="Run synthetic idempotency & determinism self-test")
    ap.add_argument("--mods", type=Path, default=None, help="Mods directory containing Tinkers-Suite-26.4.jar")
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
