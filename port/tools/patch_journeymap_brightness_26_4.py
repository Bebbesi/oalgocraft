#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for journeymap-neoforge-26.4-6.0.12.jar.

Fixes JourneyMap's broken "Brightness" Map Filter on MC 26.4 (Vulkan/Blaze3D):
  1. `assets/journeymap/shaders/core/brightness.fsh`:
     - Was left on legacy GLSL `#version 150` with standalone `uniform vec4 ColorModulator;`
       outside a UBO block and no `layout(location = ...)` qualifiers, which fails Vulkan
       SPIR-V compilation (`non-opaque uniforms outside a block`).
     - Ports it to match JourneyMap's other 5 core map-filter shaders (`grayscale.fsh`,
       `sepia_1..3.fsh`): `#version 330`, `#extension GL_ARB_separate_shader_objects : require`,
       `layout(std140) uniform DynamicTransforms`, explicit `layout(location = ...)` in/out,
       preserving the exact `clamp(color.rgb + 0.2, 0.0, 1.0)` formula.
  2. `journeymap/client/render/Pipelines.class`:
     - `RegionTileShaders.REGION_SHADERS` advertises `"brightness"` (with lang keys
       `jm.common.map_filter.brightness` / `.tooltip`), but `Pipelines` omits
       `BRIGHTNESS_RENDER_PIPELINE` and never inserts `"brightness"` into
       `REGION_SHADERS_MAP` or `REGION_GUI_PIPELINES_MAP`, causing the UI option to
       silently fall back to `default`.
     - Clones the exact `SEPIA_3_RENDER_PIPELINE` builder chain in `<clinit>` for
       `BRIGHTNESS_RENDER_PIPELINE` (`jm/pipeline/brightness`, `journeymap:core/brightness`),
       adds `private static synthetic lambda$oalgo$brightness()`, and registers `"brightness"`
       in `lambda$static$0` (`REGION_SHADERS_MAP`) and `lambda$static$11`
       (`REGION_GUI_PIPELINES_MAP`).

Uses OW2 ASM 9.x `ClassReader.EXPAND_FRAMES` + `ClassWriter(0)`, `CheckClassAdapter`,
`BasicVerifier`, deterministic ZIP entries, and atomic JAR replacement.
"""
from __future__ import annotations

import argparse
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

FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)
TARGET_CLASS = "journeymap/client/render/Pipelines.class"
TARGET_SHADER = "assets/journeymap/shaders/core/brightness.fsh"

PATCHED_BRIGHTNESS_FSH = """#version 330
#extension GL_ARB_separate_shader_objects : require

layout(std140) uniform DynamicTransforms {
    mat4 ModelViewMat;
    mat4 TextureMat;
    vec4 ColorModulator;
    vec3 ModelOffset;
};
uniform sampler2D Sampler0;

layout(location = 1) in vec4 vertexColor;
layout(location = 0) in vec2 texCoord0;

layout(location = 0) out vec4 fragColor;

void main() {
    vec4 color = texture(Sampler0, texCoord0) * vertexColor;
    if (color.a == 0.0) {
        discard;
    }
    // Increase brightness by 0.2, clamping to [0, 1]
    color = vec4(clamp(color.rgb + 0.2, 0.0, 1.0), color.a);
    fragColor = color * ColorModulator;
}
""".encode("utf-8")

JAVA_PATCHER = r"""
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Handle;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.Type;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.FieldInsnNode;
import org.objectweb.asm.tree.FieldNode;
import org.objectweb.asm.tree.FrameNode;
import org.objectweb.asm.tree.InsnList;
import org.objectweb.asm.tree.InsnNode;
import org.objectweb.asm.tree.InvokeDynamicInsnNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.LdcInsnNode;
import org.objectweb.asm.tree.LineNumberNode;
import org.objectweb.asm.tree.MethodInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.VarInsnNode;
import org.objectweb.asm.tree.analysis.Analyzer;
import org.objectweb.asm.tree.analysis.BasicValue;
import org.objectweb.asm.tree.analysis.BasicVerifier;
import org.objectweb.asm.util.CheckClassAdapter;

public final class PatchJMBrightness {
    private static final String OWNER = "journeymap/client/render/Pipelines";
    private static final String RP_DESC = "Lcom/mojang/blaze3d/pipeline/RenderPipeline;";
    private static final String MAP_DESC = "()Lit/unimi/dsi/fastutil/objects/Object2ObjectOpenHashMap;";
    private static final String MAP_OWNER = "it/unimi/dsi/fastutil/objects/Object2ObjectOpenHashMap";
    private static final String FIELD_BRIGHT = "BRIGHTNESS_RENDER_PIPELINE";
    private static final String FIELD_SEPIA2 = "SEPIA_2_RENDER_PIPELINE";
    private static final String FIELD_SEPIA3 = "SEPIA_3_RENDER_PIPELINE";
    private static final String LAMBDA_BRIGHT = "lambda$oalgo$brightness";
    private static final String GUI_PIPELINE_OWNER = "net/minecraft/client/gui/GuiPipeline";

    public static void main(String[] args) throws Exception {
        if (args.length != 3) {
            System.err.println("Usage: PatchJMBrightness <check|apply> <in.class> <out.class>");
            System.exit(2);
        }
        String mode = args[0];
        byte[] raw = Files.readAllBytes(Path.of(args[1]));
        Path outPath = Path.of(args[2]);

        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);

        boolean patched = isPatched(cn);
        if ("check".equals(mode)) {
            System.out.println(patched ? "PATCHED" : "UNPATCHED");
            System.exit(patched ? 0 : 1);
        }
        if (!"apply".equals(mode)) {
            System.err.println("Unknown mode: " + mode);
            System.exit(2);
        }
        if (patched) {
            Files.write(outPath, raw);
            System.out.println("ALREADY_PATCHED");
            return;
        }
        byte[] out = applyPatch(cn);
        verify(out);
        Files.write(outPath, out);
        System.out.println("PATCHED_OK");
    }

    private static boolean hasField(ClassNode cn, String name) {
        for (FieldNode f : cn.fields) {
            if (name.equals(f.name) && RP_DESC.equals(f.desc)) return true;
        }
        return false;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) return m;
        }
        return null;
    }

    private static boolean mapMethodHasBrightness(MethodNode m) {
        if (m == null) return false;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc && "brightness".equals(ldc.cst)) {
                return true;
            }
        }
        return false;
    }

    private static boolean isPatched(ClassNode cn) {
        return hasField(cn, FIELD_BRIGHT)
                && findMethod(cn, LAMBDA_BRIGHT, "()" + RP_DESC) != null
                && mapMethodHasBrightness(findMethod(cn, "lambda$static$0", MAP_DESC))
                && mapMethodHasBrightness(findMethod(cn, "lambda$static$11", MAP_DESC));
    }

    private static byte[] applyPatch(ClassNode cn) {
        // 1. Add public static final RenderPipeline BRIGHTNESS_RENDER_PIPELINE;
        cn.fields.add(new FieldNode(
                Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
                FIELD_BRIGHT,
                RP_DESC,
                null,
                null));

        // 2. Add private static synthetic RenderPipeline lambda$oalgo$brightness()
        MethodNode brightGetter = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                LAMBDA_BRIGHT,
                "()" + RP_DESC,
                null,
                null);
        brightGetter.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, FIELD_BRIGHT, RP_DESC));
        brightGetter.instructions.add(new InsnNode(Opcodes.ARETURN));
        brightGetter.maxStack = 1;
        brightGetter.maxLocals = 0;
        cn.methods.add(brightGetter);

        // 3. In <clinit>, clone exact SEPIA_3_RENDER_PIPELINE builder sequence
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        if (clinit == null) throw new IllegalStateException("Missing <clinit>");
        AbstractInsnNode sepia2Put = null;
        AbstractInsnNode sepia3Put = null;
        for (AbstractInsnNode n = clinit.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode f && f.getOpcode() == Opcodes.PUTSTATIC && OWNER.equals(f.owner)) {
                if (FIELD_SEPIA2.equals(f.name)) sepia2Put = f;
                else if (FIELD_SEPIA3.equals(f.name)) sepia3Put = f;
            }
        }
        if (sepia2Put == null || sepia3Put == null) {
            throw new IllegalStateException("Could not locate SEPIA_2/SEPIA_3 PUTSTATIC markers in <clinit>");
        }
        List<AbstractInsnNode> template = new ArrayList<>();
        boolean sawPipeLoc = false;
        boolean sawFrag = false;
        for (AbstractInsnNode n = sepia2Put.getNext(); n != null && n != sepia3Put; n = n.getNext()) {
            if (n instanceof LineNumberNode || n instanceof LabelNode || n instanceof FrameNode) {
                continue;
            }
            if (n instanceof JumpInsnNode) {
                throw new IllegalStateException("Unexpected JumpInsnNode in SEPIA_3 builder chain");
            }
            if (n instanceof LdcInsnNode ldc) {
                if ("jm/pipeline/sepia_3".equals(ldc.cst)) sawPipeLoc = true;
                if ("journeymap:core/sepia_3".equals(ldc.cst)) sawFrag = true;
            }
            template.add(n);
        }
        if (template.isEmpty() || !sawPipeLoc || !sawFrag) {
            throw new IllegalStateException("Unexpected SEPIA_3 builder chain (sawPipeLoc=" + sawPipeLoc + ", sawFrag=" + sawFrag + ")");
        }
        InsnList cloned = new InsnList();
        Map<LabelNode, LabelNode> noLabels = new HashMap<>();
        for (AbstractInsnNode n : template) {
            AbstractInsnNode c = n.clone(noLabels);
            if (c instanceof LdcInsnNode ldc) {
                if ("jm/pipeline/sepia_3".equals(ldc.cst)) ldc.cst = "jm/pipeline/brightness";
                else if ("journeymap:core/sepia_3".equals(ldc.cst)) ldc.cst = "journeymap:core/brightness";
            }
            cloned.add(c);
        }
        cloned.add(new FieldInsnNode(Opcodes.PUTSTATIC, OWNER, FIELD_BRIGHT, RP_DESC));
        clinit.instructions.insert(sepia3Put, cloned);

        // 4. Register "brightness" -> BRIGHTNESS_RENDER_PIPELINE in lambda$static$0 (REGION_SHADERS_MAP)
        MethodNode mShaders = findMethod(cn, "lambda$static$0", MAP_DESC);
        if (mShaders == null) throw new IllegalStateException("Missing lambda$static$0");
        AbstractInsnNode anchor0 = returnMapAnchor(mShaders);
        InsnList ins0 = new InsnList();
        ins0.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins0.add(new LdcInsnNode("brightness"));
        ins0.add(new FieldInsnNode(Opcodes.GETSTATIC, OWNER, FIELD_BRIGHT, RP_DESC));
        ins0.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL,
                MAP_OWNER,
                "put",
                "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;",
                false));
        ins0.add(new InsnNode(Opcodes.POP));
        mShaders.instructions.insertBefore(anchor0, ins0);

        // 5. Register "brightness" -> GuiPipeline.of(Pipelines::lambda$oalgo$brightness) in lambda$static$11
        MethodNode mGui = findMethod(cn, "lambda$static$11", MAP_DESC);
        if (mGui == null) throw new IllegalStateException("Missing lambda$static$11");
        InvokeDynamicInsnNode sepia3Indy = null;
        for (AbstractInsnNode n = mGui.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc && "sepia_3".equals(ldc.cst)) {
                AbstractInsnNode next = n.getNext();
                while (next instanceof LineNumberNode || next instanceof LabelNode) next = next.getNext();
                if (next instanceof InvokeDynamicInsnNode idy) {
                    sepia3Indy = idy;
                }
            }
        }
        if (sepia3Indy == null || sepia3Indy.bsmArgs == null || sepia3Indy.bsmArgs.length != 3
                || !(sepia3Indy.bsmArgs[1] instanceof Handle origHandle)) {
            throw new IllegalStateException("Could not find sepia_3 InvokeDynamic template in lambda$static$11");
        }
        Handle brightHandle = new Handle(
                origHandle.getTag(),
                OWNER,
                LAMBDA_BRIGHT,
                "()" + RP_DESC,
                origHandle.isInterface());
        Object[] brightArgs = new Object[] { sepia3Indy.bsmArgs[0], brightHandle, sepia3Indy.bsmArgs[2] };
        AbstractInsnNode anchor11 = returnMapAnchor(mGui);
        InsnList ins11 = new InsnList();
        ins11.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins11.add(new LdcInsnNode("brightness"));
        ins11.add(new InvokeDynamicInsnNode(sepia3Indy.name, sepia3Indy.desc, sepia3Indy.bsm, brightArgs));
        ins11.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC,
                GUI_PIPELINE_OWNER,
                "of",
                "(Ljava/util/function/Supplier;)L" + GUI_PIPELINE_OWNER + ";",
                false));
        ins11.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL,
                MAP_OWNER,
                "put",
                "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;",
                false));
        ins11.add(new InsnNode(Opcodes.POP));
        mGui.instructions.insertBefore(anchor11, ins11);

        // Preserve exact existing frames (none added/removed); maxStack already >= 3 in map lambdas and unchanged in <clinit>
        ClassWriter cw = new ClassWriter(0);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static AbstractInsnNode returnMapAnchor(MethodNode m) {
        AbstractInsnNode last = null;
        for (AbstractInsnNode n = m.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.ARETURN) last = n;
        }
        if (last == null) throw new IllegalStateException("Missing ARETURN in " + m.name);
        AbstractInsnNode prev = last.getPrevious();
        while (prev instanceof LabelNode || prev instanceof LineNumberNode || prev instanceof FrameNode) {
            prev = prev.getPrevious();
        }
        if (!(prev instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 0)) {
            throw new IllegalStateException("Expected ALOAD 0 before ARETURN in " + m.name);
        }
        return prev;
    }

    private static void verify(byte[] bytecode) throws Exception {
        ClassReader cr = new ClassReader(bytecode);
        cr.accept(new CheckClassAdapter(new ClassWriter(0), true), ClassReader.EXPAND_FRAMES);
        ClassNode cn = new ClassNode();
        cr.accept(cn, ClassReader.EXPAND_FRAMES);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) == 0 && mn.instructions.size() > 0) {
                analyzer.analyze(cn.name, mn);
            }
        }
        if (!isPatched(cn)) {
            throw new IllegalStateException("Post-patch verification failed: isPatched returned false");
        }
    }
}
"""


def compile_patcher(tmp: Path, javac: str, asm_cp: str) -> None:
    src = tmp / "PatchJMBrightness.java"
    src.write_text(JAVA_PATCHER, encoding="utf-8")
    res = subprocess.run(
        [javac, "-cp", asm_cp, "-d", str(tmp), str(src)],
        capture_output=True,
        text=True,
        check=False,
    )
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stdout}\n{res.stderr}")


def run_class_op(mode: str, raw: bytes, tmp: Path, java: str, asm_cp: str) -> tuple[int, bytes, str]:
    in_file = tmp / "in.class"
    out_file = tmp / "out.class"
    in_file.write_bytes(raw)
    cp = f"{tmp};{asm_cp}" if sys.platform == "win32" else f"{tmp}:{asm_cp}"
    res = subprocess.run(
        [java, "-cp", cp, "PatchJMBrightness", mode, str(in_file), str(out_file)],
        capture_output=True,
        text=True,
        check=False,
    )
    out_bytes = out_file.read_bytes() if out_file.exists() else b""
    return res.returncode, out_bytes, (res.stdout + res.stderr).strip()


def shader_is_patched(data: bytes) -> bool:
    return data.replace(b"\r\n", b"\n") == PATCHED_BRIGHTNESS_FSH


def check_jar(jar_path: Path) -> int:
    if not jar_path.is_file():
        print(f"MISSING: {jar_path}", file=sys.stderr)
        return 2
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath()
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        if TARGET_CLASS not in names or TARGET_SHADER not in names:
            print(f"MISSING_ENTRY in {jar_path}", file=sys.stderr)
            return 2
        raw_cls = zf.read(TARGET_CLASS)
        raw_sh = zf.read(TARGET_SHADER)
    sh_ok = shader_is_patched(raw_sh)
    with tempfile.TemporaryDirectory(prefix="jm_bright_chk_") as td:
        tmp = Path(td)
        compile_patcher(tmp, javac, asm_cp)
        rc, _, msg = run_class_op("check", raw_cls, tmp, java, asm_cp)
    cls_ok = rc == 0
    if sh_ok and cls_ok:
        print(f"{jar_path.name}: PATCHED (shader=OK, pipelines=OK)")
        return 0
    print(f"{jar_path.name}: UNPATCHED (shader={'OK' if sh_ok else 'OLD'}, pipelines={msg})")
    return 1


def apply_jar(jar_path: Path) -> int:
    if not jar_path.is_file():
        print(f"MISSING: {jar_path}", file=sys.stderr)
        return 2
    javac, java = find_java_tools()
    asm_cp = find_asm_classpath()
    with tempfile.TemporaryDirectory(prefix="jm_bright_apply_") as td:
        tmp = Path(td)
        compile_patcher(tmp, javac, asm_cp)
        with zipfile.ZipFile(jar_path, "r") as zin:
            names = set(zin.namelist())
            if TARGET_CLASS not in names or TARGET_SHADER not in names:
                print(f"MISSING_ENTRY in {jar_path}", file=sys.stderr)
                return 2
            raw_cls = zin.read(TARGET_CLASS)
            raw_sh = zin.read(TARGET_SHADER)
            sh_ok = shader_is_patched(raw_sh)
            rc, patched_cls, msg = run_class_op("apply", raw_cls, tmp, java, asm_cp)
            if rc != 0:
                print(f"ERROR patching {jar_path.name}: {msg}", file=sys.stderr)
                return rc
            if sh_ok and msg == "ALREADY_PATCHED":
                print(f"{jar_path.name}: ALREADY_PATCHED (no rewrite)")
                return 0

            out_jar = jar_path.with_name(f".{jar_path.name}.tmp")
            try:
                with zipfile.ZipFile(out_jar, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zout:
                    seen: set[str] = set()
                    for info in zin.infolist():
                        name = info.filename
                        if is_signature_entry(name) or name in seen:
                            continue
                        seen.add(name)
                        new_info = zipfile.ZipInfo(name, date_time=FIXED_ZIP_TIME)
                        new_info.compress_type = zipfile.ZIP_STORED if name.endswith("/") else info.compress_type
                        new_info.external_attr = info.external_attr
                        if name == TARGET_CLASS:
                            data = patched_cls
                        elif name == TARGET_SHADER:
                            data = PATCHED_BRIGHTNESS_FSH
                        else:
                            data = zin.read(name)
                        zout.writestr(new_info, data)
                verify_zip_integrity(out_jar)
            except BaseException:
                if out_jar.exists():
                    out_jar.unlink()
                raise
        try:
            atomic_replace(out_jar, jar_path)
        except BaseException:
            if out_jar.exists():
                out_jar.unlink()
            raise
    print(f"{jar_path.name}: PATCHED_OK sha256={sha256_file(jar_path)}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", metavar="JAR", type=Path)
    mode.add_argument("--apply", metavar="JAR", type=Path)
    args = parser.parse_args()
    return check_jar(args.check) if args.check else apply_jar(args.apply)


if __name__ == "__main__":
    raise SystemExit(main())
