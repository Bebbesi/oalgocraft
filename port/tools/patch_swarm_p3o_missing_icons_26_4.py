#!/usr/bin/env python3
"""p3o: Fix pack-wide missing FluidModels, cross-atlas CDG lighters, WarpNexus & AdAstra items.

Root causes (verified against c:\\e\\latest.log + 237 JARs):
  1. Registrate-MC26.4-1.6.0+nknown.jar (103 Missing FluidModel warnings across 7 mods):
     ``FluidBuilder.lambda$registerModel$0`` and ``FluidBuilder.lambda$registerClientExtension$0``
     only register ``this.getEntry()`` (the flowing fluid), leaving all 103 still fluids without
     a ``FluidModel`` or ``IClientFluidExtensions``:
       fruitsdelight (56), createdieselgenerators (22), create_dragons_plus (17),
       create (4), createaddition (2), create_enchantment_industry (1), sliceanddice (1).
     Fix: Route both event registration calls through private static helpers that also register
     ``FlowingFluid.getSource()`` and ``FlowingFluid.getFlowing()`` when non-null, non-EMPTY, and
     distinct from the primary fluid.

  2. Create-Suite-26.4.jar (39 cross-atlas rejected block models):
     ``createdieselgenerators`` ``LighterModel.<init>`` passes ``createdieselgenerators:item/lighter*``
     to Flywheel's ``PartialModel.of(...)`` (baked against ``minecraft:textures/atlas/blocks.png``),
     while the PNG sprites live under ``textures/item/lighter*.png`` (only on ``items.png`` atlas).
     Fix: Add the 39 ``createdieselgenerators:item/lighter*`` sprites as ``single`` sources in
     ``assets/minecraft/atlases/blocks.json`` (sorted, deduplicated, idempotent).

  3. ArsNouveau-Suite-26.4.jar (placed ``ars_additions:warp_nexus`` magenta-black missing texture):
     ``WarpNexusRenderer.<clinit>`` instantiates
     ``com/hollingsworth/arsnouveau/client/renderer/tile/GenericModel("warp_nexus")`` (resolving to
     the wrong ``ars_nouveau:`` namespace) instead of
     ``com/github/jarva/arsadditions/client/renderers/tile/GenericModel("warp_nexus")``.
     (GeckoLib 5.6 ``.json.json`` files are intentional — ``GeckoLibResources`` strips one ``.json``.)
     Fix: Swap the single ``NEW`` + ``INVOKESPECIAL <init>`` owner in ``WarpNexusRenderer.<clinit>``.
     Touches ONLY ``WarpNexusRenderer.class`` (preserves ``LevelRendererMixin`` & all 54/54 EBS scopes).

  4. adastra-26.4-1.16.26-neoforge.jar (2 active ``rendered_item`` -> ``builtin/entity`` items):
     All 6 globes already reference ``ad_astra:block/*_globe`` in ``assets/ad_astra/items/*.json``,
     but ``oxygen_distributor`` and ``gravity_normalizer`` still point to ``ad_astra:item/*``
     (``parent: ad_astra:item/rendered_item`` -> ``builtin/entity``).
     Fix: Point both ``assets/ad_astra/items/*.json`` definitions to their shipped 3D block models
     ``ad_astra:block/oxygen_distributor`` and ``ad_astra:block/gravity_normalizer``.

Usage:
  python -B patch_swarm_p3o_missing_icons_26_4.py --check <mods_dir_or_jar>... [--asm-dir DIR]
  python -B patch_swarm_p3o_missing_icons_26_4.py --apply <mods_dir_or_jar>... [--asm-dir DIR]
Exit code: 0 up to date or applied, 1 pending changes (--check), 2 error.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

DEFLATE_LEVEL = 6
ENTRY_TIME = (2026, 4, 1, 0, 0, 0)
SIG_RE = re.compile(r"^META-INF/[^/]+\.(?:SF|RSA|DSA|EC)$", re.IGNORECASE)

REGISTRATE_JAR = "Registrate-MC26.4-1.6.0+nknown.jar"
CREATE_SUITE_JAR = "Create-Suite-26.4.jar"
ARS_SUITE_JAR = "ArsNouveau-Suite-26.4.jar"
ADASTRA_JAR = "adastra-26.4-1.16.26-neoforge.jar"

FLUID_BUILDER_CLS = "com/tterrag/registrate/builders/FluidBuilder.class"
WARP_NEXUS_CLS = "com/github/jarva/arsadditions/client/renderers/tile/WarpNexusRenderer.class"
BLOCKS_ATLAS_JSON = "assets/minecraft/atlases/blocks.json"

ADASTRA_ITEM_REMAPS = {
    "assets/ad_astra/items/oxygen_distributor.json": "ad_astra:block/oxygen_distributor",
    "assets/ad_astra/items/gravity_normalizer.json": "ad_astra:block/gravity_normalizer",
}

DEFAULT_ASM_DIRS = [
    os.path.join(os.environ.get("LOCALAPPDATA", ""), "OalgoCraft", "_client", "libraries", "org", "ow2", "asm"),
    os.path.join(os.path.expanduser("~"), "Documents", "OalgoCraft Server", "libraries", "org", "ow2", "asm"),
]

ASM_HELPER = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;

public final class PatchP3oMissingIcons implements Opcodes {
    static final String FLUID_BUILDER = "com/tterrag/registrate/builders/FluidBuilder";
    static final String REG_MODEL_EVENT = "net/neoforged/neoforge/client/event/RegisterFluidModelsEvent";
    static final String REG_EXT_EVENT = "net/neoforged/neoforge/client/extensions/common/RegisterClientExtensionsEvent";
    static final String ICLIENT_FLUID_EXT = "net/neoforged/neoforge/client/extensions/common/IClientFluidExtensions";
    static final String FLUID_MODEL_UNBAKED = "net/minecraft/client/renderer/block/FluidModel$Unbaked";
    static final String FLUID = "net/minecraft/world/level/material/Fluid";
    static final String FLUIDS = "net/minecraft/world/level/material/Fluids";
    static final String FLOWING_FLUID = "net/minecraft/world/level/material/FlowingFluid";

    static final String ARS_OLD_MODEL = "com/hollingsworth/arsnouveau/client/renderer/tile/GenericModel";
    static final String ARS_NEW_MODEL = "com/github/jarva/arsadditions/client/renderers/tile/GenericModel";

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path p = Path.of(args[1]);
        byte[] orig = Files.readAllBytes(p);
        byte[] patched;
        if ("registrate".equals(mode)) {
            patched = patchRegistrateFluidBuilder(orig);
        } else if ("warp_nexus".equals(mode)) {
            patched = patchWarpNexusRenderer(orig);
        } else {
            throw new IllegalArgumentException("unknown mode: " + mode);
        }
        boolean changed = !Arrays.equals(orig, patched);
        if (changed) {
            Files.write(p, patched);
        }
        System.out.println(changed ? "1" : "0");
    }

    static byte[] patchRegistrateFluidBuilder(byte[] raw) {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);

        for (MethodNode mn : cn.methods) {
            if ("oalgo$registerBothFluidModels".equals(mn.name)) {
                return raw; // already patched
            }
        }

        MethodNode mModel = null;
        MethodNode mExt = null;
        for (MethodNode mn : cn.methods) {
            if ("lambda$registerModel$0".equals(mn.name) && ("(L" + REG_MODEL_EVENT + ";)V").equals(mn.desc)) {
                mModel = mn;
            } else if ("lambda$registerClientExtension$0".equals(mn.name) && ("(L" + REG_EXT_EVENT + ";)V").equals(mn.desc)) {
                mExt = mn;
            }
        }
        if (mModel == null || mExt == null) {
            throw new IllegalStateException("FluidBuilder lambda$registerModel$0 / lambda$registerClientExtension$0 not found");
        }

        int modelReplaced = 0;
        for (AbstractInsnNode insn : mModel.instructions.toArray()) {
            if (insn instanceof MethodInsnNode min
                    && REG_MODEL_EVENT.equals(min.owner)
                    && "register".equals(min.name)
                    && ("(L" + FLUID + ";L" + FLUID_MODEL_UNBAKED + ";)V").equals(min.desc)) {
                mModel.instructions.set(min, new MethodInsnNode(
                        INVOKESTATIC, FLUID_BUILDER, "oalgo$registerBothFluidModels",
                        "(L" + REG_MODEL_EVENT + ";L" + FLUID + ";L" + FLUID_MODEL_UNBAKED + ";)V", false));
                modelReplaced++;
            }
        }
        if (modelReplaced != 1) {
            throw new IllegalStateException("expected 1 RegisterFluidModelsEvent.register call, found " + modelReplaced);
        }

        int extReplaced = 0;
        for (AbstractInsnNode insn : mExt.instructions.toArray()) {
            if (insn instanceof MethodInsnNode min
                    && REG_EXT_EVENT.equals(min.owner)
                    && "registerFluid".equals(min.name)
                    && ("(L" + ICLIENT_FLUID_EXT + ";[L" + FLUID + ";)V").equals(min.desc)) {
                mExt.instructions.set(min, new MethodInsnNode(
                        INVOKESTATIC, FLUID_BUILDER, "oalgo$registerBothFluidExts",
                        "(L" + REG_EXT_EVENT + ";L" + ICLIENT_FLUID_EXT + ";[L" + FLUID + ";)V", false));
                extReplaced++;
            }
        }
        if (extReplaced != 1) {
            throw new IllegalStateException("expected 1 RegisterClientExtensionsEvent.registerFluid call, found " + extReplaced);
        }

        // Helper 1: oalgo$registerBothFluidModels(event, primary, model)
        // Wrap extra source/flowing registrations in try/catch(IllegalStateException) because
        // NeoForge RegisterFluidModelsEvent.register throws on duplicate Fluid registration.
        MethodNode h1 = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$registerBothFluidModels",
                "(L" + REG_MODEL_EVENT + ";L" + FLUID + ";L" + FLUID_MODEL_UNBAKED + ";)V", null, null);
        Label h1SrcTryStart = new Label();
        Label h1SrcTryEnd = new Label();
        Label h1SrcCatch = new Label();
        Label h1CheckFlow = new Label();
        Label h1FlowTryStart = new Label();
        Label h1FlowTryEnd = new Label();
        Label h1FlowCatch = new Label();
        Label h1Done = new Label();
        h1.visitTryCatchBlock(h1SrcTryStart, h1SrcTryEnd, h1SrcCatch, "java/lang/IllegalStateException");
        h1.visitTryCatchBlock(h1FlowTryStart, h1FlowTryEnd, h1FlowCatch, "java/lang/IllegalStateException");
        h1.visitCode();
        // event.register(primary, model);
        h1.visitVarInsn(ALOAD, 0);
        h1.visitVarInsn(ALOAD, 1);
        h1.visitVarInsn(ALOAD, 2);
        h1.visitMethodInsn(INVOKEVIRTUAL, REG_MODEL_EVENT, "register",
                "(L" + FLUID + ";L" + FLUID_MODEL_UNBAKED + ";)V", false);
        // if (primary instanceof FlowingFluid ff)
        h1.visitVarInsn(ALOAD, 1);
        h1.visitTypeInsn(INSTANCEOF, FLOWING_FLUID);
        h1.visitJumpInsn(IFEQ, h1Done);
        h1.visitVarInsn(ALOAD, 1);
        h1.visitTypeInsn(CHECKCAST, FLOWING_FLUID);
        h1.visitVarInsn(ASTORE, 3);
        // Fluid src = ff.getSource();
        h1.visitVarInsn(ALOAD, 3);
        h1.visitMethodInsn(INVOKEVIRTUAL, FLOWING_FLUID, "getSource", "()L" + FLUID + ";", false);
        h1.visitVarInsn(ASTORE, 4);
        h1.visitVarInsn(ALOAD, 4);
        h1.visitJumpInsn(IFNULL, h1CheckFlow);
        h1.visitVarInsn(ALOAD, 4);
        h1.visitFieldInsn(GETSTATIC, FLUIDS, "EMPTY", "L" + FLUID + ";");
        h1.visitJumpInsn(IF_ACMPEQ, h1CheckFlow);
        h1.visitVarInsn(ALOAD, 4);
        h1.visitVarInsn(ALOAD, 1);
        h1.visitJumpInsn(IF_ACMPEQ, h1CheckFlow);
        h1.visitLabel(h1SrcTryStart);
        h1.visitVarInsn(ALOAD, 0);
        h1.visitVarInsn(ALOAD, 4);
        h1.visitVarInsn(ALOAD, 2);
        h1.visitMethodInsn(INVOKEVIRTUAL, REG_MODEL_EVENT, "register",
                "(L" + FLUID + ";L" + FLUID_MODEL_UNBAKED + ";)V", false);
        h1.visitLabel(h1SrcTryEnd);
        h1.visitJumpInsn(GOTO, h1CheckFlow);
        h1.visitLabel(h1SrcCatch);
        h1.visitFrame(F_FULL, 5, new Object[]{REG_MODEL_EVENT, FLUID, FLUID_MODEL_UNBAKED, FLOWING_FLUID, FLUID}, 1, new Object[]{"java/lang/IllegalStateException"});
        h1.visitInsn(POP);
        // Fluid flow = ff.getFlowing();
        h1.visitLabel(h1CheckFlow);
        h1.visitFrame(F_FULL, 5, new Object[]{REG_MODEL_EVENT, FLUID, FLUID_MODEL_UNBAKED, FLOWING_FLUID, FLUID}, 0, new Object[]{});
        h1.visitVarInsn(ALOAD, 3);
        h1.visitMethodInsn(INVOKEVIRTUAL, FLOWING_FLUID, "getFlowing", "()L" + FLUID + ";", false);
        h1.visitVarInsn(ASTORE, 5);
        h1.visitVarInsn(ALOAD, 5);
        h1.visitJumpInsn(IFNULL, h1Done);
        h1.visitVarInsn(ALOAD, 5);
        h1.visitFieldInsn(GETSTATIC, FLUIDS, "EMPTY", "L" + FLUID + ";");
        h1.visitJumpInsn(IF_ACMPEQ, h1Done);
        h1.visitVarInsn(ALOAD, 5);
        h1.visitVarInsn(ALOAD, 1);
        h1.visitJumpInsn(IF_ACMPEQ, h1Done);
        h1.visitVarInsn(ALOAD, 5);
        h1.visitVarInsn(ALOAD, 4);
        h1.visitJumpInsn(IF_ACMPEQ, h1Done);
        h1.visitLabel(h1FlowTryStart);
        h1.visitVarInsn(ALOAD, 0);
        h1.visitVarInsn(ALOAD, 5);
        h1.visitVarInsn(ALOAD, 2);
        h1.visitMethodInsn(INVOKEVIRTUAL, REG_MODEL_EVENT, "register",
                "(L" + FLUID + ";L" + FLUID_MODEL_UNBAKED + ";)V", false);
        h1.visitLabel(h1FlowTryEnd);
        h1.visitJumpInsn(GOTO, h1Done);
        h1.visitLabel(h1FlowCatch);
        h1.visitFrame(F_FULL, 6, new Object[]{REG_MODEL_EVENT, FLUID, FLUID_MODEL_UNBAKED, FLOWING_FLUID, FLUID, FLUID}, 1, new Object[]{"java/lang/IllegalStateException"});
        h1.visitInsn(POP);
        h1.visitLabel(h1Done);
        h1.visitFrame(F_FULL, 3, new Object[]{REG_MODEL_EVENT, FLUID, FLUID_MODEL_UNBAKED}, 0, new Object[]{});
        h1.visitInsn(RETURN);
        h1.visitEnd();
        cn.methods.add(h1);

        // Helper 2: oalgo$registerBothFluidExts(event, ext, fluids)
        // Gate extra source/flowing registrations with event.isFluidRegistered(fluid) to avoid duplicates.
        MethodNode h2 = new MethodNode(ACC_PRIVATE | ACC_STATIC | ACC_SYNTHETIC, "oalgo$registerBothFluidExts",
                "(L" + REG_EXT_EVENT + ";L" + ICLIENT_FLUID_EXT + ";[L" + FLUID + ";)V", null, null);
        Label h2CheckFlow = new Label();
        Label h2Done = new Label();
        h2.visitCode();
        // event.registerFluid(ext, fluids);
        h2.visitVarInsn(ALOAD, 0);
        h2.visitVarInsn(ALOAD, 1);
        h2.visitVarInsn(ALOAD, 2);
        h2.visitMethodInsn(INVOKEVIRTUAL, REG_EXT_EVENT, "registerFluid",
                "(L" + ICLIENT_FLUID_EXT + ";[L" + FLUID + ";)V", false);
        // if (fluids != null && fluids.length > 0 && fluids[0] instanceof FlowingFluid ff)
        h2.visitVarInsn(ALOAD, 2);
        h2.visitJumpInsn(IFNULL, h2Done);
        h2.visitVarInsn(ALOAD, 2);
        h2.visitInsn(ARRAYLENGTH);
        h2.visitJumpInsn(IFEQ, h2Done);
        h2.visitVarInsn(ALOAD, 2);
        h2.visitInsn(ICONST_0);
        h2.visitInsn(AALOAD);
        h2.visitVarInsn(ASTORE, 3); // primary
        h2.visitVarInsn(ALOAD, 3);
        h2.visitTypeInsn(INSTANCEOF, FLOWING_FLUID);
        h2.visitJumpInsn(IFEQ, h2Done);
        h2.visitVarInsn(ALOAD, 3);
        h2.visitTypeInsn(CHECKCAST, FLOWING_FLUID);
        h2.visitVarInsn(ASTORE, 4); // ff
        // Fluid src = ff.getSource();
        h2.visitVarInsn(ALOAD, 4);
        h2.visitMethodInsn(INVOKEVIRTUAL, FLOWING_FLUID, "getSource", "()L" + FLUID + ";", false);
        h2.visitVarInsn(ASTORE, 5);
        h2.visitVarInsn(ALOAD, 5);
        h2.visitJumpInsn(IFNULL, h2CheckFlow);
        h2.visitVarInsn(ALOAD, 5);
        h2.visitFieldInsn(GETSTATIC, FLUIDS, "EMPTY", "L" + FLUID + ";");
        h2.visitJumpInsn(IF_ACMPEQ, h2CheckFlow);
        h2.visitVarInsn(ALOAD, 5);
        h2.visitVarInsn(ALOAD, 3);
        h2.visitJumpInsn(IF_ACMPEQ, h2CheckFlow);
        h2.visitVarInsn(ALOAD, 0);
        h2.visitVarInsn(ALOAD, 5);
        h2.visitMethodInsn(INVOKEVIRTUAL, REG_EXT_EVENT, "isFluidRegistered",
                "(L" + FLUID + ";)Z", false);
        h2.visitJumpInsn(IFNE, h2CheckFlow);
        h2.visitVarInsn(ALOAD, 0);
        h2.visitVarInsn(ALOAD, 1);
        h2.visitInsn(ICONST_1);
        h2.visitTypeInsn(ANEWARRAY, FLUID);
        h2.visitInsn(DUP);
        h2.visitInsn(ICONST_0);
        h2.visitVarInsn(ALOAD, 5);
        h2.visitInsn(AASTORE);
        h2.visitMethodInsn(INVOKEVIRTUAL, REG_EXT_EVENT, "registerFluid",
                "(L" + ICLIENT_FLUID_EXT + ";[L" + FLUID + ";)V", false);
        // Fluid flow = ff.getFlowing();
        h2.visitLabel(h2CheckFlow);
        h2.visitFrame(F_FULL, 6, new Object[]{REG_EXT_EVENT, ICLIENT_FLUID_EXT, "[L" + FLUID + ";", FLUID, FLOWING_FLUID, FLUID}, 0, new Object[]{});
        h2.visitVarInsn(ALOAD, 4);
        h2.visitMethodInsn(INVOKEVIRTUAL, FLOWING_FLUID, "getFlowing", "()L" + FLUID + ";", false);
        h2.visitVarInsn(ASTORE, 6);
        h2.visitVarInsn(ALOAD, 6);
        h2.visitJumpInsn(IFNULL, h2Done);
        h2.visitVarInsn(ALOAD, 6);
        h2.visitFieldInsn(GETSTATIC, FLUIDS, "EMPTY", "L" + FLUID + ";");
        h2.visitJumpInsn(IF_ACMPEQ, h2Done);
        h2.visitVarInsn(ALOAD, 6);
        h2.visitVarInsn(ALOAD, 3);
        h2.visitJumpInsn(IF_ACMPEQ, h2Done);
        h2.visitVarInsn(ALOAD, 6);
        h2.visitVarInsn(ALOAD, 5);
        h2.visitJumpInsn(IF_ACMPEQ, h2Done);
        h2.visitVarInsn(ALOAD, 0);
        h2.visitVarInsn(ALOAD, 6);
        h2.visitMethodInsn(INVOKEVIRTUAL, REG_EXT_EVENT, "isFluidRegistered",
                "(L" + FLUID + ";)Z", false);
        h2.visitJumpInsn(IFNE, h2Done);
        h2.visitVarInsn(ALOAD, 0);
        h2.visitVarInsn(ALOAD, 1);
        h2.visitInsn(ICONST_1);
        h2.visitTypeInsn(ANEWARRAY, FLUID);
        h2.visitInsn(DUP);
        h2.visitInsn(ICONST_0);
        h2.visitVarInsn(ALOAD, 6);
        h2.visitInsn(AASTORE);
        h2.visitMethodInsn(INVOKEVIRTUAL, REG_EXT_EVENT, "registerFluid",
                "(L" + ICLIENT_FLUID_EXT + ";[L" + FLUID + ";)V", false);
        h2.visitLabel(h2Done);
        h2.visitFrame(F_FULL, 3, new Object[]{REG_EXT_EVENT, ICLIENT_FLUID_EXT, "[L" + FLUID + ";"}, 0, new Object[]{});
        h2.visitInsn(RETURN);
        h2.visitEnd();
        cn.methods.add(h2);

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    static byte[] patchWarpNexusRenderer(byte[] raw) {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);

        MethodNode clinit = null;
        for (MethodNode mn : cn.methods) {
            if ("<clinit>".equals(mn.name) && "()V".equals(mn.desc)) {
                clinit = mn;
                break;
            }
        }
        if (clinit == null) {
            throw new IllegalStateException("WarpNexusRenderer.<clinit> not found");
        }

        int oldNew = 0;
        int oldInit = 0;
        int alreadyNew = 0;
        int alreadyInit = 0;
        for (AbstractInsnNode insn = clinit.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn instanceof TypeInsnNode tin && tin.getOpcode() == NEW) {
                if (ARS_OLD_MODEL.equals(tin.desc)) {
                    tin.desc = ARS_NEW_MODEL;
                    oldNew++;
                } else if (ARS_NEW_MODEL.equals(tin.desc)) {
                    alreadyNew++;
                }
            } else if (insn instanceof MethodInsnNode min && min.getOpcode() == INVOKESPECIAL
                    && "<init>".equals(min.name) && "(Ljava/lang/String;)V".equals(min.desc)) {
                if (ARS_OLD_MODEL.equals(min.owner)) {
                    min.owner = ARS_NEW_MODEL;
                    oldInit++;
                } else if (ARS_NEW_MODEL.equals(min.owner)) {
                    alreadyInit++;
                }
            }
        }
        if (oldNew == 0 && oldInit == 0) {
            if (alreadyNew == 1 && alreadyInit == 1) {
                return raw; // already patched
            }
            throw new IllegalStateException("expected WarpNexusRenderer GenericModel new/init (got already=" + alreadyNew + "/" + alreadyInit + ")");
        }
        if (oldNew != 1 || oldInit != 1) {
            throw new IllegalStateException("expected 1 NEW + 1 INVOKESPECIAL, got " + oldNew + "/" + oldInit);
        }

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }
}
"""


def find_asm_cp(asm_dir: str | None) -> str:
    dirs = [asm_dir] if asm_dir else DEFAULT_ASM_DIRS
    for base in dirs:
        if not base or not os.path.isdir(base):
            continue
        jars = sorted(str(p) for p in Path(base).rglob("asm*.jar") if p.is_file())
        if any("asm-" in os.path.basename(j) and "tree" not in os.path.basename(j) for j in jars) and any(
            "asm-tree-" in os.path.basename(j) for j in jars
        ):
            return os.pathsep.join(jars)
    raise RuntimeError(f"ASM jars (asm + asm-tree) not found; pass --asm-dir (searched {dirs})")


def compile_helper(tmp: Path, asm_cp: str) -> Path:
    src = tmp / "PatchP3oMissingIcons.java"
    src.write_text(ASM_HELPER, encoding="utf-8")
    subprocess.run(["javac", "-cp", asm_cp, "-d", str(tmp), str(src)], check=True)
    return tmp


def run_asm(tmp: Path, asm_cp: str, mode: str, raw: bytes) -> tuple[bytes, bool]:
    cls_file = tmp / f"{mode}.class"
    cls_file.write_bytes(raw)
    res = subprocess.run(
        ["java", "-cp", f"{tmp}{os.pathsep}{asm_cp}", "PatchP3oMissingIcons", mode, str(cls_file)],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"ASM helper failed ({mode}):\n{res.stdout}\n{res.stderr}")
    changed = res.stdout.strip() == "1"
    return (cls_file.read_bytes() if changed else raw), changed


def rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_jar = jar_path.with_suffix(".jar.p3o_tmp")
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(
            tmp_jar, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=DEFLATE_LEVEL
        ) as zout:
            for info in zin.infolist():
                if SIG_RE.match(info.filename):
                    continue
                data = replacements.get(info.filename)
                if data is None:
                    data = zin.read(info.filename)
                zi = zipfile.ZipInfo(info.filename, date_time=ENTRY_TIME)
                if info.is_dir() or info.filename.endswith(".jar") or info.compress_type == zipfile.ZIP_STORED:
                    zi.compress_type = zipfile.ZIP_STORED
                else:
                    zi.compress_type = zipfile.ZIP_DEFLATED
                zi.external_attr = info.external_attr
                zout.writestr(zi, data)
        with zipfile.ZipFile(tmp_jar, "r") as zv:
            bad = zv.testzip()
            if bad is not None:
                raise RuntimeError(f"corrupt zip entry {bad} in {tmp_jar}")
        for attempt in range(5):
            try:
                os.replace(tmp_jar, jar_path)
                return
            except PermissionError:
                if attempt == 4:
                    raise
                import time
                time.sleep(0.5)
    finally:
        if tmp_jar.exists():
            try:
                tmp_jar.unlink()
            except OSError:
                pass


def collect_targets(paths: list[str]) -> dict[str, list[Path]]:
    found: dict[str, list[Path]] = {}
    wanted = {REGISTRATE_JAR, CREATE_SUITE_JAR, ARS_SUITE_JAR, ADASTRA_JAR}
    for raw in paths:
        p = Path(raw)
        if p.is_file() and p.name in wanted:
            found.setdefault(p.name, []).append(p)
        elif p.is_dir():
            for name in wanted:
                cand = p / name
                if cand.is_file():
                    found.setdefault(name, []).append(cand)
    return found


def patch_registrate(jar_path: Path, apply: bool, tmp: Path, asm_cp: str) -> bool:
    with zipfile.ZipFile(jar_path, "r") as zf:
        raw = zf.read(FLUID_BUILDER_CLS)
    patched, changed = run_asm(tmp, asm_cp, "registrate", raw)
    if changed and apply:
        rewrite_jar(jar_path, {FLUID_BUILDER_CLS: patched})
    status = "PATCHED" if (changed and apply) else ("PENDING" if changed else "OK")
    print(f"[p3o] {jar_path.name} FluidBuilder (both source+flowing fluid models): {status}")
    return changed


def patch_create_suite_lighters(jar_path: Path, apply: bool) -> bool:
    with zipfile.ZipFile(jar_path, "r") as zf:
        atlas = json.loads(zf.read(BLOCKS_ATLAS_JSON).decode("utf-8"))
        sources = atlas.get("sources", [])
        existing = {s.get("resource") for s in sources if isinstance(s, dict) and s.get("type") == "single"}
        lighter_sprites = sorted(
            "createdieselgenerators:" + n.removeprefix("assets/createdieselgenerators/textures/").removesuffix(".png")
            for n in zf.namelist()
            if n.endswith(".png")
            and (
                n.startswith("assets/createdieselgenerators/textures/item/lighter/")
                or n
                in (
                    "assets/createdieselgenerators/textures/item/lighter.png",
                    "assets/createdieselgenerators/textures/item/lighter_open.png",
                    "assets/createdieselgenerators/textures/item/lighter_ignited.png",
                )
            )
        )
        to_add = [s for s in lighter_sprites if s not in existing]
    if not to_add:
        print(f"[p3o] {jar_path.name} CDG lighter atlas sprites ({len(lighter_sprites)}): OK")
        return False
    if apply:
        atlas["sources"] = sources + [{"type": "single", "resource": s} for s in to_add]
        payload = (json.dumps(atlas, indent=2) + "\n").encode("utf-8")
        rewrite_jar(jar_path, {BLOCKS_ATLAS_JSON: payload})
    status = "PATCHED" if apply else "PENDING"
    print(f"[p3o] {jar_path.name} CDG lighter atlas sprites (+{len(to_add)}/{len(lighter_sprites)}): {status}")
    return True


def patch_ars_warp_nexus(jar_path: Path, apply: bool, tmp: Path, asm_cp: str) -> bool:
    with zipfile.ZipFile(jar_path, "r") as zf:
        raw = zf.read(WARP_NEXUS_CLS)
    patched, changed = run_asm(tmp, asm_cp, "warp_nexus", raw)
    if changed and apply:
        rewrite_jar(jar_path, {WARP_NEXUS_CLS: patched})
    status = "PATCHED" if (changed and apply) else ("PENDING" if changed else "OK")
    print(f"[p3o] {jar_path.name} WarpNexusRenderer GenericModel ns fix: {status}")
    return changed


def patch_adastra_items(jar_path: Path, apply: bool) -> bool:
    repls: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zf:
        for entry, block_model in ADASTRA_ITEM_REMAPS.items():
            cur = json.loads(zf.read(entry).decode("utf-8"))
            target_obj = {"model": {"type": "minecraft:model", "model": block_model}}
            if cur != target_obj:
                repls[entry] = (json.dumps(target_obj, indent=2) + "\n").encode("utf-8")
    if not repls:
        print(f"[p3o] {jar_path.name} AdAstra rendered_item block refs (2): OK")
        return False
    if apply:
        rewrite_jar(jar_path, repls)
    status = "PATCHED" if apply else "PENDING"
    print(f"[p3o] {jar_path.name} AdAstra rendered_item block refs ({len(repls)}/2): {status}")
    return True


def main() -> int:
    ap = argparse.ArgumentParser()
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--apply", action="store_true")
    ap.add_argument("--asm-dir", default=None)
    ap.add_argument("targets", nargs="+")
    args = ap.parse_args()

    targets = collect_targets(args.targets)
    if not targets:
        print("[p3o] no matching target JARs found", file=sys.stderr)
        return 2

    asm_cp = find_asm_cp(args.asm_dir)
    pending = False
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        compile_helper(tmp, asm_cp)
        for p in targets.get(REGISTRATE_JAR, []):
            pending |= patch_registrate(p, args.apply, tmp, asm_cp)
        for p in targets.get(CREATE_SUITE_JAR, []):
            pending |= patch_create_suite_lighters(p, args.apply)
        for p in targets.get(ARS_SUITE_JAR, []):
            pending |= patch_ars_warp_nexus(p, args.apply, tmp, asm_cp)
        for p in targets.get(ADASTRA_JAR, []):
            pending |= patch_adastra_items(p, args.apply)

    if args.check and pending:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
