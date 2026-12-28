#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for iris-neoforge-1.12.5+mc26.4.1.jar.

Task: port-26-iris-custom-shadow-pipelines

Root cause:
  In Iris 1.12.5+mc26.4.1, `IrisPipelines.coreShaderMapShadow` only registers 49
  vanilla RenderPipelines, and only CustomPlayerModels calls `assignPipelineShadow`.
  When any other mod draws a custom world RenderPipeline during OPAQUE, TRANSLUCENT,
  or SHADOW passes, `MixinWorldUniforms.iris$checkPipeline` sees `null` from
  `IrisPipelines.getPipeline(...)` and skips the draw, making TaCZ gun bodies,
  Avaritia cosmic items/armor, Mekanism MekaSuit/SPS, Alex's Caves effects,
  GraveStone/EasyVillagers/Pipez OBJ meshes, etc. invisible or shadowless with
  shaders enabled.

Fix:
  Transplants a javac-compiled `oalgo$orFallback(ShaderKey, IrisRenderingPipeline,
  RenderPipeline, boolean)` helper into `net/irisshaders/iris/pipeline/IrisPipelines`,
  adds marker `oalgo$customShadowPipelinesPatched()Z`, and wraps the two `ARETURN`
  sites in `IrisPipelines.getPipeline(IrisRenderingPipeline, RenderPipeline,
  WorldRenderTargets$Phase)` so `null` lookups resolve against an explicit,
  bytecode-verified allowlist of world RenderPipelines.

Safety invariants:
  - Runs ONLY when `coreShaderMap` / `coreShaderMapShadow` returned `null`, so
    vanilla mappings and mods calling `assignPipeline` / `assignPipelineShadow`
    always take precedence without throwing `IllegalStateException`.
  - NEVER maps GUI-only pipelines (`compressed_chest_gui`, `gui_dst_color`,
    `gui_textured_dst_color`, `gui_triangle_strip`, `pip_aux`, `heat_progress`).
  - NEVER maps color-write-disabled stencil/depth masks (`scope_ocular_write_*`,
    `scope_stencil_circle_invert*`, `oalgo_scope_depth_ocular`,
    `see_through_mask_pass_*`, `see_through_overlay`).
  - Leaves additive / non-depth-writing beams, particles, eyes, and overlays
    unmapped in `SHADOW` (except confirmed entity/effect shadows requested by task).
  - Uses `HandRenderer`-aware `getCutout`/`getTranslucent`/`getSolid`/`getText`
    helpers in main passes so held weapons/items and block entities pick the right
    Iris ShaderKey automatically.
  - Preserves nested JARs (`ZIP_STORED`), entry order, dates, and attributes;
    uses `ClassReader.EXPAND_FRAMES` + `ClassWriter.COMPUTE_MAXS` (never
    `COMPUTE_FRAMES`), plus OW2 ASM `CheckClassAdapter` + `BasicVerifier`.

Usage:
  python port/tools/patch_iris_custom_shadow_pipelines_26_4.py --check <jar_or_mods_dir>
  python port/tools/patch_iris_custom_shadow_pipelines_26_4.py --apply <jar_or_mods_dir>
  python port/tools/patch_iris_custom_shadow_pipelines_26_4.py --self-test <jar>

Exit codes:
  0  patched / already patched / self-test passed
  1  unpatched (--check)
  2  error / missing target / invalid jar
"""
from __future__ import annotations

import argparse
import io
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import (
    find_asm_classpath,
    find_java_tools,
    rewrite_jar_atomic,
    sha256_file,
)

JAR_NAME = "iris-neoforge-1.12.5+mc26.4.1.jar"
TARGET_CLASS = "net/irisshaders/iris/pipeline/IrisPipelines.class"
MARKER_METHOD = "oalgo$customShadowPipelinesPatched"
HELPER_METHOD = "oalgo$orFallback"

STUB_SOURCES: dict[str, str] = {
    "net/minecraft/resources/Identifier.java": r"""
package net.minecraft.resources;
public class Identifier {
    public String getNamespace() { return null; }
    public String getPath() { return null; }
}
""",
    "com/mojang/blaze3d/pipeline/RenderPipeline.java": r"""
package com.mojang.blaze3d.pipeline;
import net.minecraft.resources.Identifier;
public class RenderPipeline {
    public Identifier getLocation() { return null; }
}
""",
    "net/irisshaders/iris/pipeline/IrisRenderingPipeline.java": r"""
package net.irisshaders.iris.pipeline;
public class IrisRenderingPipeline {}
""",
    "net/irisshaders/iris/pipeline/programs/ShaderKey.java": r"""
package net.irisshaders.iris.pipeline.programs;
public final class ShaderKey {
    public static final ShaderKey BASIC_COLOR = null;
    public static final ShaderKey TEXTURED_COLOR = null;
    public static final ShaderKey SKY_BASIC_COLOR = null;
    public static final ShaderKey ENTITIES_EYES = null;
    public static final ShaderKey ENTITIES_EYES_TRANS = null;
    public static final ShaderKey PARTICLES_TRANS = null;
    public static final ShaderKey LINES = null;
    public static final ShaderKey SHADOW_ENTITIES_CUTOUT = null;
    public static final ShaderKey SHADOW_BASIC_COLOR = null;
    public static final ShaderKey SHADOW_TEX_COLOR = null;
    public static final ShaderKey SHADOW_TEXT = null;
}
""",
    "net/irisshaders/iris/pipeline/IrisPipelines.java": r"""
package net.irisshaders.iris.pipeline;
import com.mojang.blaze3d.pipeline.RenderPipeline;
import net.irisshaders.iris.pipeline.programs.ShaderKey;
import net.minecraft.resources.Identifier;
public class IrisPipelines {
    private static ShaderKey getCutout(Object o) { return null; }
    private static ShaderKey getTranslucent(Object o) { return null; }
    private static ShaderKey getSolid(Object o) { return null; }
    private static ShaderKey getText(Object o) { return null; }

    private static ShaderKey oalgo$orFallback(
            ShaderKey existing,
            IrisRenderingPipeline iris,
            RenderPipeline pipeline,
            boolean shadow) {
        if (existing != null || pipeline == null) {
            return existing;
        }
        Identifier loc = pipeline.getLocation();
        if (loc == null) {
            return null;
        }
        String ns = loc.getNamespace();
        String rawPath = loc.getPath();
        if (ns == null || rawPath == null) {
            return null;
        }
        // Strip dynamic variant suffixes like "/1", "/3" appended by RenderPipelines/OIT.
        String path = rawPath;
        int slash = rawPath.lastIndexOf('/');
        if (slash > 0 && slash + 1 < rawPath.length()) {
            boolean allDigits = true;
            for (int i = slash + 1; i < rawPath.length(); i++) {
                char c = rawPath.charAt(i);
                if (c < '0' || c > '9') {
                    allDigits = false;
                    break;
                }
            }
            if (allDigits) {
                path = rawPath.substring(0, slash);
            }
        }

        if (ns.equals("tacz")) {
            if (path.equals("pipeline/gun_body_stencil")
                    || path.equals("pipeline/stencil_eq")
                    || (path.startsWith("pipeline/scope_eq_") && path.endsWith("_true"))) {
                return shadow ? ShaderKey.SHADOW_ENTITIES_CUTOUT : getCutout(iris);
            }
            if (path.startsWith("pipeline/scope_eq_") && path.endsWith("_false")) {
                return shadow ? null : getTranslucent(iris);
            }
            if (path.equals("pipeline/laser_beam")) {
                return shadow ? null : getTranslucent(iris);
            }
            if (path.equals("pipeline/oalgo_scope_depth_div")) {
                return shadow ? null : getCutout(iris);
            }
            return null;
        }

        if (ns.equals("simplebedrockmodel")) {
            if (path.equals("pipeline/world_particle_additive")) {
                return shadow ? null : ShaderKey.PARTICLES_TRANS;
            }
            return null;
        }

        if (ns.equals("avaritia")) {
            if (path.equals("pipeline/cosmic")
                    || path.equals("pipeline/cosmic_armor")
                    || path.equals("pipeline/hell")
                    || path.equals("pipeline/eternal")
                    || path.equals("pipeline/unstable")
                    || path.equals("pipeline/black_hole")) {
                return shadow ? ShaderKey.SHADOW_ENTITIES_CUTOUT : getTranslucent(iris);
            }
            return null;
        }

        if (ns.equals("alexscaves")) {
            if (path.equals("pipeline/eyes_alpha")) {
                return shadow ? ShaderKey.SHADOW_ENTITIES_CUTOUT : ShaderKey.ENTITIES_EYES_TRANS;
            }
            if (path.equals("pipeline/irradiated")
                    || path.equals("irradiated")
                    || path.equals("pipeline/blue_irradiated")
                    || path.equals("pipeline/bubbled")
                    || path.equals("pipeline/bubbled_no_cull")
                    || path.equals("pipeline/sepia")
                    || path.equals("pipeline/red_ghost")
                    || path.equals("pipeline/purple_witch")
                    || path.equals("pipeline/ferrouslime_gel")
                    || path.equals("pipeline/ferrouslime_gel_triangles")
                    || path.equals("pipeline/raygun_ray")) {
                return shadow ? ShaderKey.SHADOW_ENTITIES_CUTOUT : getTranslucent(iris);
            }
            if (path.equals("pipeline/hologram")
                    || path.equals("pipeline/translucent_pos_color")
                    || path.equals("pipeline/additive_pos_color")) {
                return shadow ? null : ShaderKey.BASIC_COLOR;
            }
            return null;
        }

        if (ns.equals("mekanism")) {
            if (path.equals("mekasuit")
                    || path.startsWith("mekasuit/")
                    || path.startsWith("mekasuit_")) {
                return shadow ? ShaderKey.SHADOW_ENTITIES_CUTOUT : getCutout(iris);
            }
            if (path.contains("mekanism_armor_translucent_glint")) {
                return shadow ? ShaderKey.SHADOW_ENTITIES_CUTOUT : getTranslucent(iris);
            }
            if (path.equals("sps") || path.startsWith("sps/")) {
                return shadow ? null : ShaderKey.TEXTURED_COLOR;
            }
            return null;
        }

        if (ns.equals("pointblank")) {
            if (path.equals("pipeline/entity_cutout_no_cull_mirrored")
                    || path.equals("pipeline/entity_cutout_stencil")) {
                return shadow ? ShaderKey.SHADOW_ENTITIES_CUTOUT : getCutout(iris);
            }
            if (path.equals("pipeline/additive_eyes")
                    || path.equals("pipeline/glow_emissive")) {
                return shadow ? null : ShaderKey.ENTITIES_EYES_TRANS;
            }
            if (path.equals("pipeline/muzzle_flash")
                    || path.equals("pipeline/muzzle_flash_compat")
                    || path.equals("pipeline/first_person_muzzle_flash_compat")
                    || path.equals("pipeline/first_person_reticle_compat")
                    || path.equals("pipeline/effect_translucent")
                    || path.equals("pipeline/effect_additive")
                    || path.equals("pipeline/effect_translucent_no_depth")
                    || path.equals("pipeline/effect_additive_no_depth")
                    || path.equals("pipeline/sprite_translucent")
                    || path.equals("pipeline/sprite_additive")
                    || path.equals("pipeline/sprite_translucent_no_depth")
                    || path.equals("pipeline/sprite_additive_no_depth")) {
                return shadow ? null : getTranslucent(iris);
            }
            return null;
        }

        if (ns.equals("ntgl")) {
            if (path.equals("pipeline/projectile_trail")) {
                return shadow ? null : ShaderKey.BASIC_COLOR;
            }
            if (path.equals("pipeline/muzzle_flash")) {
                return shadow ? null : getTranslucent(iris);
            }
            return null;
        }

        if (ns.equals("iceandfire")) {
            if (path.equals("pipeline/ghost") || path.equals("pipeline/stone_crack")) {
                return shadow ? ShaderKey.SHADOW_ENTITIES_CUTOUT : getTranslucent(iris);
            }
            if (path.equals("pipeline/dread_portal")) {
                return shadow ? null : ShaderKey.BASIC_COLOR;
            }
            return null;
        }

        if (ns.equals("supplementaries")) {
            if (path.equals("pipeline/texture_strip")) {
                return shadow ? ShaderKey.SHADOW_TEXT : getText(iris);
            }
            if (path.equals("pipeline/slimed")
                    || path.equals("pipeline/static_noise")
                    || path.equals("pipeline/spherify")) {
                return shadow ? ShaderKey.SHADOW_ENTITIES_CUTOUT : getTranslucent(iris);
            }
            return null;
        }

        if (ns.equals("the_bumblezone")) {
            if (path.equals("pipeline/bumblezone_essence")) {
                return shadow ? ShaderKey.SHADOW_BASIC_COLOR : ShaderKey.BASIC_COLOR;
            }
            return null;
        }

        if (ns.equals("framedblocks") || ns.equals("minecraft")) {
            if (path.contains("framedblocks_solid_no_shade")) {
                return shadow ? ShaderKey.SHADOW_ENTITIES_CUTOUT : getSolid(iris);
            }
            if (path.contains("framedblocks_cutout_no_shade")) {
                return shadow ? ShaderKey.SHADOW_ENTITIES_CUTOUT : getCutout(iris);
            }
            if (ns.equals("minecraft") && path.equals("pipeline/entity_cutout_triangles")) {
                return shadow ? ShaderKey.SHADOW_ENTITIES_CUTOUT : getCutout(iris);
            }
            if (ns.equals("minecraft") && path.equals("pipeline/lines_translucent")) {
                return shadow ? null : ShaderKey.LINES;
            }
            if (ns.equals("minecraft") && path.contains("mekanism_armor_translucent_glint")) {
                return shadow ? ShaderKey.SHADOW_ENTITIES_CUTOUT : getTranslucent(iris);
            }
            return null;
        }

        if (ns.equals("ae2")) {
            if (path.equals("pipeline/storage_cell_leds")) {
                return shadow ? null : ShaderKey.ENTITIES_EYES;
            }
            if (path.equals("pipeline/spatial_skybox")
                    || path.equals("pipeline/spatial_skybox_sparkles")) {
                return shadow ? null : ShaderKey.SKY_BASIC_COLOR;
            }
            return null;
        }

        if (ns.equals("ae2netanalyser")) {
            if (path.equals("pipelines/cube")) {
                return shadow ? null : ShaderKey.BASIC_COLOR;
            }
            return null;
        }

        if (ns.equals("refinedstorage")) {
            if (path.equals("pipeline/disk_leds")) {
                return shadow ? null : ShaderKey.BASIC_COLOR;
            }
            return null;
        }

        if (ns.equals("powah")) {
            if (path.equals("reactor_overlay") || path.equals("blended_no_depth")) {
                return shadow ? null : ShaderKey.TEXTURED_COLOR;
            }
            return null;
        }

        return null;
    }

    public static boolean oalgo$customShadowPipelinesPatched() {
        return true;
    }
}
""",
}

PATCHER_JAVA = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public class PatchIrisCustomShadowPipelines {
    static final String OWNER = "net/irisshaders/iris/pipeline/IrisPipelines";
    static final String GET_PIPELINE_DESC =
        "(Lnet/irisshaders/iris/pipeline/IrisRenderingPipeline;"
        + "Lcom/mojang/blaze3d/pipeline/RenderPipeline;"
        + "Lnet/irisshaders/iris/targets/WorldRenderTargets$Phase;)"
        + "Lnet/irisshaders/iris/pipeline/programs/ShaderKey;";
    static final String HELPER_NAME = "oalgo$orFallback";
    static final String HELPER_DESC =
        "(Lnet/irisshaders/iris/pipeline/programs/ShaderKey;"
        + "Lnet/irisshaders/iris/pipeline/IrisRenderingPipeline;"
        + "Lcom/mojang/blaze3d/pipeline/RenderPipeline;Z)"
        + "Lnet/irisshaders/iris/pipeline/programs/ShaderKey;";
    static final String MARKER_NAME = "oalgo$customShadowPipelinesPatched";
    static final String MARKER_DESC = "()Z";

    static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) {
                return true;
            }
        }
        return false;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) {
                return mn;
            }
        }
        return null;
    }

    static boolean methodHasStringConstant(MethodNode mn, String needle) {
        if (mn == null) return false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof LdcInsnNode ldc && needle.equals(ldc.cst)) {
                return true;
            }
        }
        return false;
    }

    static MethodNode requireMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) {
                return mn;
            }
        }
        throw new IllegalStateException("Missing method " + cn.name + "#" + name + desc);
    }

    static int countHelperCalls(MethodNode mn) {
        int hits = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == Opcodes.INVOKESTATIC
                    && mi.owner.equals(OWNER)
                    && mi.name.equals(HELPER_NAME)
                    && mi.desc.equals(HELPER_DESC)) {
                hits++;
            }
        }
        return hits;
    }

    static void verifyClass(byte[] bytes) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(new CheckClassAdapter(cn, true), ClassReader.EXPAND_FRAMES);
        for (MethodNode mn : cn.methods) {
            if ((mn.access & (Opcodes.ACC_ABSTRACT | Opcodes.ACC_NATIVE)) != 0) continue;
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            analyzer.analyze(cn.name, mn);
        }
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inClass = Path.of(args[1]);
        Path stubClass = Path.of(args[2]);
        Path outClass = Path.of(args[3]);

        byte[] origBytes = Files.readAllBytes(inClass);
        ClassNode cn = new ClassNode();
        new ClassReader(origBytes).accept(cn, ClassReader.EXPAND_FRAMES);

        MethodNode getPipeline = requireMethod(cn, "getPipeline", GET_PIPELINE_DESC);
        boolean hasMarker = hasMethod(cn, MARKER_NAME, MARKER_DESC);
        MethodNode existingHelper = findMethod(cn, HELPER_NAME, HELPER_DESC);
        boolean hasHelper = existingHelper != null;
        boolean helperUpToDate = methodHasStringConstant(existingHelper, "pipeline/lines_translucent");
        int callSites = countHelperCalls(getPipeline);

        if (mode.equals("check")) {
            if (hasMarker && hasHelper && callSites == 2 && helperUpToDate) {
                verifyClass(origBytes);
                System.out.println("ALREADY_PATCHED");
                System.exit(0);
            }
            System.out.println("NEEDS_PATCH (marker=" + hasMarker + ", helper=" + hasHelper
                + ", upToDate=" + helperUpToDate + ", sites=" + callSites + ")");
            System.exit(1);
        }

        if (hasMarker && hasHelper && callSites == 2 && helperUpToDate) {
            verifyClass(origBytes);
            Files.write(outClass, origBytes);
            System.out.println("ALREADY_PATCHED");
            return;
        }
        if (hasMarker && hasHelper && callSites == 2 && !helperUpToDate) {
            ClassNode stub = new ClassNode();
            new ClassReader(Files.readAllBytes(stubClass)).accept(stub, ClassReader.EXPAND_FRAMES);
            cn.methods.remove(existingHelper);
            cn.methods.add(requireMethod(stub, HELPER_NAME, HELPER_DESC));
            ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
            cn.accept(cw);
            byte[] upgraded = cw.toByteArray();
            verifyClass(upgraded);
            Files.write(outClass, upgraded);
            System.out.println("UPGRADED helper");
            return;
        }
        if (hasMarker || hasHelper || callSites != 0) {
            throw new IllegalStateException(
                "Partial patch state detected: marker=" + hasMarker + ", helper=" + hasHelper + ", sites=" + callSites
            );
        }

        // Verify referenced private helpers still exist in IrisPipelines.
        requireMethod(cn, "getCutout", "(Ljava/lang/Object;)Lnet/irisshaders/iris/pipeline/programs/ShaderKey;");
        requireMethod(cn, "getTranslucent", "(Ljava/lang/Object;)Lnet/irisshaders/iris/pipeline/programs/ShaderKey;");
        requireMethod(cn, "getSolid", "(Ljava/lang/Object;)Lnet/irisshaders/iris/pipeline/programs/ShaderKey;");
        requireMethod(cn, "getText", "(Ljava/lang/Object;)Lnet/irisshaders/iris/pipeline/programs/ShaderKey;");

        // Transplant javac-compiled helper + marker methods (with exact compiler StackMapTable frames).
        ClassNode stub = new ClassNode();
        new ClassReader(Files.readAllBytes(stubClass)).accept(stub, ClassReader.EXPAND_FRAMES);
        cn.methods.add(requireMethod(stub, HELPER_NAME, HELPER_DESC));
        cn.methods.add(requireMethod(stub, MARKER_NAME, MARKER_DESC));

        // Wrap ONLY the two coreShaderMapShadow / coreShaderMap ARETURN sites (indices 2 and 3;
        // site 1 is sodiumPipeline which is already handled).
        List<AbstractInsnNode> areturns = new ArrayList<>();
        for (AbstractInsnNode n = getPipeline.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.ARETURN) {
                areturns.add(n);
            }
        }
        if (areturns.size() != 3) {
            throw new IllegalStateException("Expected 3 ARETURN instructions in getPipeline, found " + areturns.size());
        }
        for (int i = 1; i <= 2; i++) {
            AbstractInsnNode ret = areturns.get(i);
            AbstractInsnNode prev = ret.getPrevious();
            while (prev != null && prev.getOpcode() < 0) prev = prev.getPrevious();
            if (!(prev instanceof TypeInsnNode ti)
                    || ti.getOpcode() != Opcodes.CHECKCAST
                    || !ti.desc.equals("net/irisshaders/iris/pipeline/programs/ShaderKey")) {
                throw new IllegalStateException("Unexpected instruction before ARETURN #" + i + ": " + prev);
            }
            InsnList hook = new InsnList();
            hook.add(new VarInsnNode(Opcodes.ALOAD, 0));
            hook.add(new VarInsnNode(Opcodes.ALOAD, 1));
            hook.add(new VarInsnNode(Opcodes.ILOAD, 3));
            hook.add(new MethodInsnNode(Opcodes.INVOKESTATIC, OWNER, HELPER_NAME, HELPER_DESC, false));
            getPipeline.instructions.insertBefore(ret, hook);
        }

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] patched = cw.toByteArray();
        verifyClass(patched);
        Files.write(outClass, patched);
        System.out.println("PATCHED sites=2");
    }
}
"""


def compile_tools(tmp: Path) -> tuple[str, str, Path]:
    asm_cp = find_asm_classpath()
    javac, java_exe = find_java_tools()

    stub_src_dir = tmp / "stub_src"
    stub_out_dir = tmp / "stub_out"
    stub_out_dir.mkdir(parents=True, exist_ok=True)
    stub_files: list[str] = []
    for rel, content in STUB_SOURCES.items():
        path = stub_src_dir / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content.lstrip(), encoding="utf-8")
        stub_files.append(str(path))
    subprocess.run([javac, "-d", str(stub_out_dir), *stub_files], check=True)

    patch_src = tmp / "PatchIrisCustomShadowPipelines.java"
    patch_out = tmp / "patch_out"
    patch_out.mkdir(parents=True, exist_ok=True)
    patch_src.write_text(PATCHER_JAVA.lstrip(), encoding="utf-8")
    subprocess.run([javac, "-cp", asm_cp, "-d", str(patch_out), str(patch_src)], check=True)

    cp = str(patch_out) + os.pathsep + asm_cp
    stub_class = stub_out_dir / "net/irisshaders/iris/pipeline/IrisPipelines.class"
    return cp, java_exe, stub_class


def resolve_jar(target: str) -> Path:
    p = Path(target)
    return p / JAR_NAME if p.is_dir() else p


def verify_nested_jars(jar_path: Path) -> list[str]:
    bad: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        for info in zf.infolist():
            if info.filename.endswith(".jar") and info.compress_type != zipfile.ZIP_STORED:
                bad.append(info.filename)
    return bad


def run_check(jar_path: Path, cp: str, java_exe: str, stub_class: Path, tmp: Path) -> int:
    with zipfile.ZipFile(jar_path, "r") as zf:
        if TARGET_CLASS not in zf.namelist():
            print(f"ERROR: Missing {TARGET_CLASS} in {jar_path}", file=sys.stderr)
            return 2
        in_class = tmp / "in.class"
        out_class = tmp / "out.class"
        in_class.write_bytes(zf.read(TARGET_CLASS))
    proc = subprocess.run(
        [java_exe, "-cp", cp, "PatchIrisCustomShadowPipelines", "check", str(in_class), str(stub_class), str(out_class)],
        capture_output=True,
        text=True,
    )
    msg = (proc.stdout + proc.stderr).strip()
    if proc.returncode == 0:
        print(f"OK {jar_path.name}: {msg}")
        return 0
    if proc.returncode == 1:
        print(f"UNPATCHED {jar_path.name}: {msg}")
        return 1
    print(f"ERROR {jar_path.name}: {msg}", file=sys.stderr)
    return 2


def run_apply(jar_path: Path, cp: str, java_exe: str, stub_class: Path, tmp: Path) -> int:
    with zipfile.ZipFile(jar_path, "r") as zf:
        if TARGET_CLASS not in zf.namelist():
            print(f"ERROR: Missing {TARGET_CLASS} in {jar_path}", file=sys.stderr)
            return 2
        in_bytes = zf.read(TARGET_CLASS)
    in_class = tmp / "in.class"
    out_class = tmp / "out.class"
    in_class.write_bytes(in_bytes)
    proc = subprocess.run(
        [java_exe, "-cp", cp, "PatchIrisCustomShadowPipelines", "apply", str(in_class), str(stub_class), str(out_class)],
        capture_output=True,
        text=True,
    )
    msg = (proc.stdout + proc.stderr).strip()
    if proc.returncode != 0:
        print(f"ERROR {jar_path.name}: {msg}", file=sys.stderr)
        return 2
    if "ALREADY_PATCHED" in proc.stdout:
        print(f"ALREADY_PATCHED {jar_path.name}")
        return 0
    new_bytes = out_class.read_bytes()
    if new_bytes == in_bytes:
        print(f"ALREADY_PATCHED {jar_path.name}")
        return 0
    rewrite_jar_atomic(jar_path, {TARGET_CLASS: new_bytes})
    bad_nested = verify_nested_jars(jar_path)
    if bad_nested:
        print(f"ERROR: nested JARs not ZIP_STORED in {jar_path.name}: {bad_nested}", file=sys.stderr)
        return 2
    print(f"PATCHED {jar_path.name}: {msg}")
    return 0


def run_self_test(jar_path: Path, cp: str, java_exe: str, stub_class: Path, tmp: Path) -> int:
    work = tmp / "selftest.jar"
    shutil.copy2(jar_path, work)
    c0 = run_check(work, cp, java_exe, stub_class, tmp)
    if c0 != 1:
        print(f"SELF-TEST FAIL: expected unpatched exit 1, got {c0}", file=sys.stderr)
        return 2
    a1 = run_apply(work, cp, java_exe, stub_class, tmp)
    if a1 != 0:
        print(f"SELF-TEST FAIL: first apply returned {a1}", file=sys.stderr)
        return 2
    sha1 = sha256_file(work)
    c1 = run_check(work, cp, java_exe, stub_class, tmp)
    if c1 != 0:
        print(f"SELF-TEST FAIL: check after apply returned {c1}", file=sys.stderr)
        return 2
    a2 = run_apply(work, cp, java_exe, stub_class, tmp)
    if a2 != 0:
        print(f"SELF-TEST FAIL: second apply returned {a2}", file=sys.stderr)
        return 2
    sha2 = sha256_file(work)
    if sha1 != sha2:
        print(f"SELF-TEST FAIL: non-idempotent apply {sha1} != {sha2}", file=sys.stderr)
        return 2
    bad_nested = verify_nested_jars(work)
    if bad_nested:
        print(f"SELF-TEST FAIL: deflated nested jars {bad_nested}", file=sys.stderr)
        return 2
    print(f"SELF-TEST PASS: NEG=True IDEM=True NESTED_STORED=True sha256={sha1}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="exit 0 if patched, 1 if unpatched")
    mode.add_argument("--apply", action="store_true", help="apply patch in place")
    mode.add_argument("--self-test", action="store_true", help="run NEG/apply/IDEM/check on temp copy")
    parser.add_argument("target", help="Iris JAR path or mods directory")
    args = parser.parse_args()

    jar_path = resolve_jar(args.target)
    if not jar_path.is_file():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 2
    try:
        with tempfile.TemporaryDirectory(prefix="oalgo_iris_shadows_") as td:
            tmp = Path(td)
            cp, java_exe, stub_class = compile_tools(tmp)
            if args.check:
                return run_check(jar_path, cp, java_exe, stub_class, tmp)
            if args.apply:
                return run_apply(jar_path, cp, java_exe, stub_class, tmp)
            return run_self_test(jar_path, cp, java_exe, stub_class, tmp)
    except (OSError, zipfile.BadZipFile, subprocess.CalledProcessError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
