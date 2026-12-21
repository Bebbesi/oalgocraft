#!/usr/bin/env python3
"""Idempotent OW2 ASM 9.x patcher for TaCZ 1.2.0-hotfix2 + nested simplebedrockmodel (MC 26.4 / NeoForge 26.4).

Fixes 4 confirmed MC 26.4 defects:
  1. [P0 Shoot Crash] META-INF/jarjar/com.github.mcmodderanchor.simplebedrockmodel-2.6.4-neoforge-mc26.4.jar
     MolangWorldParticleRenderType.<clinit>: pipeline `simplebedrockmodel:pipeline/world_particle_additive`
     uses core/particle (which includes dynamictransforms.glsl) but omits BindGroupLayouts.DYNAMIC_TRANSFORMS,
     causing ShaderCompileException ("Unable to find shader defined uniform (DynamicTransforms)") and crashing
     QuadParticleFeatureRenderer.drawLayers on every shot.
     -> Inserts `.withBindGroupLayout(BindGroupLayouts.DYNAMIC_TRANSFORMS)` right after `PROJECTION`.
  2. [P1 GunSmithTableScreen Cannot Click Recipes] GunSmithTableScreen.updateSelectedRecipeAfterFiltering():
     Calls `selectedRecipeList.contains(selectedRecipe.id())` where `selectedRecipeList` is `List<Identifier>`
     and in MC 26.4 `RecipeHolder.id()` returns `ResourceKey<Recipe<?>>`, so `.contains(...)` is always false
     and every recipe click immediately resets `selectedRecipe` back to index 0.
     -> Inserts `ResourceKey.identifier()` before `List.contains(...)`.
  3. [P1 Weapon Preview Shifted Down & Clipped] TaczPreviewItemPipRenderer:
     Does not override `PictureInPictureRenderer.getTranslateY(int, int)` (default returns `height`, placing
     the gun origin on the bottom edge of the 128x99 preview box).
     -> Adds `protected float getTranslateY(int height, int guiScale) { return height / 2.0f; }`.
  4. [Bonus SDL3 Fix] AmmoStorageScreen.mouseClicked(MouseButtonEvent, boolean):
     Still checks GLFW button constants `0` (left) / `1` (right) instead of MC 26.4 SDL3 `1` / `3`.
     -> Remaps `button == 0 || button == 1` to `button == 1 || button == 3` and `button == 1 ? PICKUP_HALF : PICKUP`
        to `button == 3 ? PICKUP_HALF : PICKUP`.

Nested META-INF/jarjar/*.jar entries are always repacked strictly with ZIP_STORED.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

PATCHER_VERSION = "p3r-tacz-26.4-v2"
SBM_ENTRY = "META-INF/jarjar/com.github.mcmodderanchor.simplebedrockmodel-2.6.4-neoforge-mc26.4.jar"
MOLANG_CLASS = "com/github/mcmodderanchor/simplebedrockmodel/v1/particle/world/MolangWorldParticleRenderType.class"
PARTICLE_RT_CLASS = "com/github/mcmodderanchor/simplebedrockmodel/v1/particle/render/ParticleRenderType.class"
TACZ_RT_CLASS = "com/tacz/guns/client/renderer/TaczRenderTypes.class"
SMITH_SCREEN_CLASS = "com/tacz/guns/client/gui/GunSmithTableScreen.class"
PIP_RENDERER_CLASS = "com/tacz/guns/client/gui/pip/TaczPreviewItemPipRenderer.class"
AMMO_SCREEN_CLASS = "com/tacz/guns/client/gui/AmmoStorageScreen.class"

JAVA_HELPER = r"""
import java.io.*;
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;

public class TaczP3rPatch {
    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        for (AbstractInsnNode c = n.getNext(); c != null; c = c.getNext()) {
            if (c.getOpcode() >= 0) return c;
        }
        return null;
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        for (AbstractInsnNode c = n.getPrevious(); c != null; c = c.getPrevious()) {
            if (c.getOpcode() >= 0) return c;
        }
        return null;
    }

    private static boolean alreadyPatchedMolang(ClassNode cn) {
        for (MethodNode mn : cn.methods) {
            if (!mn.name.equals("<clinit>")) continue;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode fi
                        && fi.owner.equals("net/minecraft/client/renderer/BindGroupLayouts")
                        && fi.name.equals("DYNAMIC_TRANSFORMS")) {
                    return true;
                }
            }
        }
        return false;
    }

    private static int patchMolang(byte[] data, Path out) throws Exception {
        ClassReader cr = new ClassReader(data);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        int changed = 0;

        // 1A: Add BindGroupLayouts.DYNAMIC_TRANSFORMS after PROJECTION in <clinit>
        if (!alreadyPatchedMolang(cn)) {
            int hits = 0;
            for (MethodNode mn : cn.methods) {
                if (!mn.name.equals("<clinit>")) continue;
                for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                    if (n instanceof FieldInsnNode fi
                            && fi.getOpcode() == Opcodes.GETSTATIC
                            && fi.owner.equals("net/minecraft/client/renderer/BindGroupLayouts")
                            && fi.name.equals("PROJECTION")) {
                        AbstractInsnNode call = nextReal(n);
                        if (call instanceof MethodInsnNode mi
                                && mi.owner.equals("com/mojang/blaze3d/pipeline/RenderPipeline$Builder")
                                && mi.name.equals("withBindGroupLayout")
                                && mi.desc.equals("(Lcom/mojang/renderpearl/api/pipeline/BindGroupLayout;)Lcom/mojang/blaze3d/pipeline/RenderPipeline$Builder;")) {
                            InsnList ins = new InsnList();
                            ins.add(new FieldInsnNode(
                                    Opcodes.GETSTATIC,
                                    "net/minecraft/client/renderer/BindGroupLayouts",
                                    "DYNAMIC_TRANSFORMS",
                                    "Lcom/mojang/renderpearl/api/pipeline/BindGroupLayout;"));
                            ins.add(new MethodInsnNode(
                                    Opcodes.INVOKEVIRTUAL,
                                    "com/mojang/blaze3d/pipeline/RenderPipeline$Builder",
                                    "withBindGroupLayout",
                                    "(Lcom/mojang/renderpearl/api/pipeline/BindGroupLayout;)Lcom/mojang/blaze3d/pipeline/RenderPipeline$Builder;",
                                    false));
                            mn.instructions.insert(call, ins);
                            hits++;
                            break;
                        }
                    }
                }
            }
            if (hits != 1) {
                throw new IllegalStateException("Expected 1 MolangWorldParticleRenderType PROJECTION patch site, got " + hits);
            }
            changed++;
        }

        // 1B: Route non-null OitStage in lambda$createLayer$2 to RenderPipelines.particle(WEATHER, oitStage)
        boolean foundLambda = false;
        for (MethodNode mn : cn.methods) {
            if (!mn.name.equals("lambda$createLayer$2")
                    || !mn.desc.equals("(Lnet/minecraft/client/renderer/oit/OitStage;)Lcom/mojang/blaze3d/pipeline/RenderPipeline;")) {
                continue;
            }
            foundLambda = true;
            boolean alreadyOit = false;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode fi
                        && fi.owner.equals("net/minecraft/client/renderer/pipeline/variant/ParticleRenderPipelineVariant")
                        && fi.name.equals("WEATHER")) {
                    alreadyOit = true;
                    break;
                }
            }
            if (!alreadyOit) {
                mn.instructions.clear();
                LabelNode oitLabel = new LabelNode();
                mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                mn.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, oitLabel));
                mn.instructions.add(new FieldInsnNode(
                        Opcodes.GETSTATIC,
                        "com/github/mcmodderanchor/simplebedrockmodel/v1/particle/world/MolangWorldParticleRenderType",
                        "PARTICLE_ADDITIVE_PIPELINE",
                        "Lcom/mojang/blaze3d/pipeline/RenderPipeline;"));
                mn.instructions.add(new InsnNode(Opcodes.ARETURN));
                mn.instructions.add(oitLabel);
                mn.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
                mn.instructions.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/client/renderer/pipeline/RenderPipelines$ParticleParameters"));
                mn.instructions.add(new InsnNode(Opcodes.DUP));
                mn.instructions.add(new FieldInsnNode(
                        Opcodes.GETSTATIC,
                        "net/minecraft/client/renderer/pipeline/variant/ParticleRenderPipelineVariant",
                        "WEATHER",
                        "Lnet/minecraft/client/renderer/pipeline/variant/ParticleRenderPipelineVariant;"));
                mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
                mn.instructions.add(new MethodInsnNode(
                        Opcodes.INVOKESPECIAL,
                        "net/minecraft/client/renderer/pipeline/RenderPipelines$ParticleParameters",
                        "<init>",
                        "(Lnet/minecraft/client/renderer/pipeline/variant/ParticleRenderPipelineVariant;Lnet/minecraft/client/renderer/oit/OitStage;)V",
                        false));
                mn.instructions.add(new MethodInsnNode(
                        Opcodes.INVOKESTATIC,
                        "net/minecraft/client/renderer/pipeline/RenderPipelines",
                        "particle",
                        "(Lnet/minecraft/client/renderer/pipeline/RenderPipelines$ParticleParameters;)Lcom/mojang/blaze3d/pipeline/RenderPipeline;",
                        false));
                mn.instructions.add(new InsnNode(Opcodes.ARETURN));
                mn.maxStack = 4;
                mn.maxLocals = 1;
                changed++;
            }
        }
        if (!foundLambda) {
            throw new IllegalStateException("Missing MolangWorldParticleRenderType.lambda$createLayer$2");
        }

        // 1C: Reverse-Z depth CompareOp.LESS_THAN_OR_EQUAL -> GREATER_THAN_OR_EQUAL in <clinit>
        changed += flipReverseZ(cn, new String[] {"<clinit>"});

        if (changed == 0) {
            return 0;
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Files.write(out, cw.toByteArray());
        return 1;
    }

    private static int flipReverseZ(ClassNode cn, String[] methodNames) {
        int hits = 0;
        for (MethodNode mn : cn.methods) {
            boolean match = false;
            for (String target : methodNames) {
                if (mn.name.equals(target)) { match = true; break; }
            }
            if (!match) continue;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode fi
                        && fi.getOpcode() == Opcodes.GETSTATIC
                        && fi.owner.equals("com/mojang/renderpearl/api/pipeline/CompareOp")
                        && fi.name.equals("LESS_THAN_OR_EQUAL")) {
                    fi.name = "GREATER_THAN_OR_EQUAL";
                    hits++;
                }
            }
        }
        return hits;
    }

    private static int patchParticleRt(byte[] data, Path out) throws Exception {
        ClassReader cr = new ClassReader(data);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        int hits = flipReverseZ(cn, new String[] {"<clinit>"});
        if (hits == 0) return 0;
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Files.write(out, cw.toByteArray());
        return 1;
    }

    private static int patchTaczRt(byte[] data, Path out) throws Exception {
        ClassReader cr = new ClassReader(data);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        int hits = flipReverseZ(cn, new String[] {
            "<clinit>",
            "lambda$stencilGunBody$0",
            "lambda$stencilOcularWrite$0",
            "lambda$stencilEqual$0"
        });
        if (hits == 0) return 0;
        if (hits != 4) {
            throw new IllegalStateException("Expected 4 TaczRenderTypes Reverse-Z CompareOp sites, got " + hits);
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Files.write(out, cw.toByteArray());
        return 1;
    }

    private static int patchSmithScreen(byte[] data, Path out) throws Exception {
        ClassReader cr = new ClassReader(data);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        boolean foundMethod = false;
        int hits = 0;
        for (MethodNode mn : cn.methods) {
            if (!mn.name.equals("updateSelectedRecipeAfterFiltering") || !mn.desc.equals("()V")) continue;
            foundMethod = true;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode mi
                        && mi.getOpcode() == Opcodes.INVOKEVIRTUAL
                        && mi.owner.equals("net/minecraft/world/item/crafting/RecipeHolder")
                        && mi.name.equals("id")
                        && mi.desc.equals("()Lnet/minecraft/resources/ResourceKey;")) {
                    AbstractInsnNode nxt = nextReal(mi);
                    if (nxt instanceof MethodInsnNode nxtMi
                            && nxtMi.owner.equals("net/minecraft/resources/ResourceKey")
                            && nxtMi.name.equals("identifier")
                            && nxtMi.desc.equals("()Lnet/minecraft/resources/Identifier;")) {
                        return 0; // already patched
                    }
                    if (nxt instanceof MethodInsnNode containsMi
                            && containsMi.getOpcode() == Opcodes.INVOKEINTERFACE
                            && containsMi.owner.equals("java/util/List")
                            && containsMi.name.equals("contains")
                            && containsMi.desc.equals("(Ljava/lang/Object;)Z")) {
                        mn.instructions.insert(mi, new MethodInsnNode(
                                Opcodes.INVOKEVIRTUAL,
                                "net/minecraft/resources/ResourceKey",
                                "identifier",
                                "()Lnet/minecraft/resources/Identifier;",
                                false));
                        hits++;
                        break;
                    }
                }
            }
        }
        if (!foundMethod || hits != 1) {
            throw new IllegalStateException("Expected 1 GunSmithTableScreen.updateSelectedRecipeAfterFiltering site, foundMethod=" + foundMethod + " hits=" + hits);
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Files.write(out, cw.toByteArray());
        return 1;
    }

    private static int patchPipRenderer(byte[] data, Path out) throws Exception {
        ClassReader cr = new ClassReader(data);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals("getTranslateY") && mn.desc.equals("(II)F")) {
                return 0; // already patched
            }
        }
        MethodNode mn = new MethodNode(Opcodes.ACC_PROTECTED, "getTranslateY", "(II)F", null, null);
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 1));
        mn.instructions.add(new InsnNode(Opcodes.I2F));
        mn.instructions.add(new InsnNode(Opcodes.FCONST_2));
        mn.instructions.add(new InsnNode(Opcodes.FDIV));
        mn.instructions.add(new InsnNode(Opcodes.FRETURN));
        mn.maxStack = 2;
        mn.maxLocals = 3;
        cn.methods.add(mn);
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Files.write(out, cw.toByteArray());
        return 1;
    }

    private static int patchAmmoScreen(byte[] data, Path out) throws Exception {
        ClassReader cr = new ClassReader(data);
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        boolean foundMethod = false;
        int patchedGuard = 0;
        int patchedRight = 0;
        for (MethodNode mn : cn.methods) {
            if (!mn.name.equals("mouseClicked")
                    || !mn.desc.equals("(Lnet/minecraft/client/input/MouseButtonEvent;Z)Z")) {
                continue;
            }
            foundMethod = true;
            // Check if already patched: look for `ILOAD 7; ICONST_3; IF_ICMPNE -> PICKUP_HALF`
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof FieldInsnNode fi
                        && fi.owner.equals("com/tacz/guns/inventory/AmmoStorageMenu$Action")
                        && fi.name.equals("PICKUP_HALF")) {
                    AbstractInsnNode p1 = prevReal(fi); // IF_ICMPNE
                    AbstractInsnNode p2 = p1 != null ? prevReal(p1) : null;
                    if (p2 != null && p2.getOpcode() == Opcodes.ICONST_3) {
                        return 0;
                    }
                }
            }
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                // Pattern 1: ILOAD 7; IFEQ L1; ILOAD 7; ICONST_1; IF_ICMPNE L2
                AbstractInsnNode a1 = nextReal(n);
                AbstractInsnNode a2 = a1 != null ? nextReal(a1) : null;
                AbstractInsnNode a3 = a2 != null ? nextReal(a2) : null;
                AbstractInsnNode a4 = a3 != null ? nextReal(a3) : null;
                if (n.getOpcode() == Opcodes.ILOAD && ((VarInsnNode) n).var == 7
                        && a1 != null && a1.getOpcode() == Opcodes.IFEQ
                        && a2 != null && a2.getOpcode() == Opcodes.ILOAD && ((VarInsnNode) a2).var == 7
                        && a3 != null && a3.getOpcode() == Opcodes.ICONST_1
                        && a4 != null && a4.getOpcode() == Opcodes.IF_ICMPNE) {
                    JumpInsnNode ifeq = (JumpInsnNode) a1;
                    mn.instructions.insertBefore(ifeq, new InsnNode(Opcodes.ICONST_1));
                    mn.instructions.set(ifeq, new JumpInsnNode(Opcodes.IF_ICMPEQ, ifeq.label));
                    mn.instructions.set(a3, new InsnNode(Opcodes.ICONST_3));
                    patchedGuard++;
                }
                // Pattern 2: ILOAD 7; ICONST_1; IF_ICMPNE ...; GETSTATIC PICKUP_HALF
                if (n.getOpcode() == Opcodes.ILOAD && ((VarInsnNode) n).var == 7
                        && a1 != null && a1.getOpcode() == Opcodes.ICONST_1
                        && a2 != null && a2.getOpcode() == Opcodes.IF_ICMPNE
                        && a3 instanceof FieldInsnNode fi
                        && fi.owner.equals("com/tacz/guns/inventory/AmmoStorageMenu$Action")
                        && fi.name.equals("PICKUP_HALF")) {
                    mn.instructions.set(a1, new InsnNode(Opcodes.ICONST_3));
                    patchedRight++;
                }
            }
        }
        if (!foundMethod || patchedGuard != 1 || patchedRight != 1) {
            throw new IllegalStateException("Expected AmmoStorageScreen.mouseClicked guard=1 right=1, found=" + foundMethod + " guard=" + patchedGuard + " right=" + patchedRight);
        }
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Files.write(out, cw.toByteArray());
        return 1;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inPath = Path.of(args[1]);
        Path outPath = Path.of(args[2]);
        byte[] data = Files.readAllBytes(inPath);
        int changed;
        switch (mode) {
            case "molang" -> changed = patchMolang(data, outPath);
            case "particlert" -> changed = patchParticleRt(data, outPath);
            case "taczrt" -> changed = patchTaczRt(data, outPath);
            case "smith" -> changed = patchSmithScreen(data, outPath);
            case "pip" -> changed = patchPipRenderer(data, outPath);
            case "ammo" -> changed = patchAmmoScreen(data, outPath);
            default -> throw new IllegalArgumentException("Unknown mode: " + mode);
        }
        System.out.println("MODE=" + mode + " CHANGED=" + changed);
    }
}
"""


def find_asm_cp() -> str:
    env_cp = os.environ.get("ASM_CP")
    if env_cp:
        return env_cp
    gradle_cache = Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm"
    jars = {}
    for mod in ("asm", "asm-tree"):
        mod_dir = gradle_cache / mod
        if not mod_dir.exists():
            continue
        found = sorted(mod_dir.glob("*/*/*.jar"))
        found = [j for j in found if "-sources" not in j.name and "-javadoc" not in j.name]
        if found:
            jars[mod] = str(found[-1])
    if len(jars) == 2:
        return os.pathsep.join([jars["asm"], jars["asm-tree"]])
    raise RuntimeError("Could not locate org.ow2.asm:asm and asm-tree JARs; set ASM_CP")


def find_jdk_tool(name: str) -> str:
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        cand = Path(java_home) / "bin" / (name + (".exe" if os.name == "nt" else ""))
        if cand.exists():
            return str(cand)
    found = shutil.which(name)
    if found:
        return found
    raise RuntimeError(f"Could not locate JDK tool '{name}'; set JAVA_HOME or PATH")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def run_helper(java_bin: str, cp: str, work: Path, mode: str, raw: bytes) -> tuple[bool, bytes]:
    in_p = work / f"{mode}_in.class"
    out_p = work / f"{mode}_out.class"
    if out_p.exists():
        out_p.unlink()
    in_p.write_bytes(raw)
    res = subprocess.run(
        [java_bin, "-cp", cp, "TaczP3rPatch", mode, str(in_p), str(out_p)],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"TaczP3rPatch {mode} failed (rc={res.returncode}): {res.stderr.strip()}")
    changed = "CHANGED=1" in res.stdout
    return changed, (out_p.read_bytes() if changed else raw)


def repack_jar(src: Path, dst: Path, replacements: dict[str, bytes]) -> None:
    tmp_fd, tmp_name = tempfile.mkstemp(prefix=".tacz_p3r_", suffix=".jar", dir=str(dst.parent))
    os.close(tmp_fd)
    tmp_path = Path(tmp_name)
    try:
        with zipfile.ZipFile(src, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            for info in zin.infolist():
                zi = zipfile.ZipInfo(info.filename, date_time=info.date_time)
                zi.external_attr = info.external_attr
                zi.internal_attr = info.internal_attr
                zi.create_system = info.create_system
                if info.is_dir() or info.filename.endswith(".jar") or info.compress_type == zipfile.ZIP_STORED:
                    zi.compress_type = zipfile.ZIP_STORED
                else:
                    zi.compress_type = zipfile.ZIP_DEFLATED
                payload = replacements.get(info.filename)
                if payload is None:
                    payload = zin.read(info.filename)
                zout.writestr(zi, payload)
        with zipfile.ZipFile(tmp_path, "r") as zv:
            bad = zv.testzip()
            if bad is not None:
                raise RuntimeError(f"Corrupt repacked ZIP entry: {bad}")
        os.replace(tmp_path, dst)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def process_jar(jar_path: Path, apply: bool) -> int:
    javac_bin = find_jdk_tool("javac")
    java_bin = find_jdk_tool("java")
    asm_cp = find_asm_cp()

    with tempfile.TemporaryDirectory(prefix="tacz_p3r_") as tmp_dir:
        work = Path(tmp_dir)
        helper_src = work / "TaczP3rPatch.java"
        helper_src.write_text(JAVA_HELPER, encoding="utf-8")
        subprocess.run([javac_bin, "-cp", asm_cp, "-d", str(work), str(helper_src)], check=True)
        run_cp = f"{work}{os.pathsep}{asm_cp}"

        with zipfile.ZipFile(jar_path, "r") as z:
            sbm_raw = z.read(SBM_ENTRY)
            tacz_rt_raw = z.read(TACZ_RT_CLASS)
            smith_raw = z.read(SMITH_SCREEN_CLASS)
            pip_raw = z.read(PIP_RENDERER_CLASS)
            ammo_raw = z.read(AMMO_SCREEN_CLASS)

        sbm_in = work / "sbm_in.jar"
        sbm_out = work / "sbm_out.jar"
        sbm_in.write_bytes(sbm_raw)
        with zipfile.ZipFile(sbm_in, "r") as zs:
            molang_raw = zs.read(MOLANG_CLASS)
            particle_rt_raw = zs.read(PARTICLE_RT_CLASS)

        c_molang, molang_new = run_helper(java_bin, run_cp, work, "molang", molang_raw)
        c_particlert, particlert_new = run_helper(java_bin, run_cp, work, "particlert", particle_rt_raw)
        c_taczrt, taczrt_new = run_helper(java_bin, run_cp, work, "taczrt", tacz_rt_raw)
        c_smith, smith_new = run_helper(java_bin, run_cp, work, "smith", smith_raw)
        c_pip, pip_new = run_helper(java_bin, run_cp, work, "pip", pip_raw)
        c_ammo, ammo_new = run_helper(java_bin, run_cp, work, "ammo", ammo_raw)

        pending = {
            "molang_pipeline_oit_reverse_z": c_molang,
            "particle_rt_reverse_z": c_particlert,
            "tacz_rt_reverse_z": c_taczrt,
            "smith_recipe_id_identifier": c_smith,
            "pip_translate_y_center": c_pip,
            "ammo_storage_sdl3_buttons": c_ammo,
        }
        print(f"[{PATCHER_VERSION}] target={jar_path.name} pending={pending}")
        if not any(pending.values()):
            print("ALREADY_PATCHED")
            return 0
        if not apply:
            print("NEEDS_PATCH")
            return 1

        replacements: dict[str, bytes] = {}
        if c_molang or c_particlert:
            sbm_repl: dict[str, bytes] = {}
            if c_molang:
                sbm_repl[MOLANG_CLASS] = molang_new
            if c_particlert:
                sbm_repl[PARTICLE_RT_CLASS] = particlert_new
            repack_jar(sbm_in, sbm_out, sbm_repl)
            replacements[SBM_ENTRY] = sbm_out.read_bytes()
        if c_taczrt:
            replacements[TACZ_RT_CLASS] = taczrt_new
        if c_smith:
            replacements[SMITH_SCREEN_CLASS] = smith_new
        if c_pip:
            replacements[PIP_RENDERER_CLASS] = pip_new
        if c_ammo:
            replacements[AMMO_SCREEN_CLASS] = ammo_new

        repack_jar(jar_path, jar_path, replacements)
        print(f"PATCHED sha256={sha256_file(jar_path)} size={jar_path.stat().st_size}")
        return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("jar", type=Path, help="Path to tacz-neoforge-26.4-1.2.0-hotfix2.jar")
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Exit 0 if already patched, 1 if patches needed")
    mode.add_argument("--apply", action="store_true", help="Apply patches atomically")
    args = ap.parse_args()
    if not args.jar.is_file():
        print(f"ERROR: missing JAR: {args.jar}", file=sys.stderr)
        return 2
    return process_jar(args.jar, apply=args.apply)


if __name__ == "__main__":
    raise SystemExit(main())
