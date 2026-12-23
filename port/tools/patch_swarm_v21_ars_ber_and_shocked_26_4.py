#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for ArsNouveau-Suite-26.4.jar (MC 26.4).

Composes cleanly on top of all prior Ars Nouveau patchers (`#302`, `#312`, `#313`,
`patch_swarm_p3o_missing_icons_26_4.py`, `patch_swarm_run15_mobs_26_4.py`, etc.).

Fixes two classes of bugs in `ArsNouveau-Suite-26.4.jar`:
1. P1 Visual Displacement in GeckoLib 5.6 `PerBoneRender` callbacks (items floating
   way outside blocks or detaching from animated bones):
   In GeckoLib 5.6, `GeoRendererInternals.lambda$submitPerBoneRenderTasks$0` ALREADY
   applies `ModelRenderMatrixPose` (including `GeoBlockRenderer.preRenderPass`'s
   `translate(0.5, 0, 0.5)` and `tryRotateByBlockstate`) AND `RenderUtil.transformToBone`
   (which runs `prepMatrixForBone` for the ancestor chain + target bone and finishes
   with `bone.translateToPivotPoint(poseStack)`). Several Ars Nouveau / Ars Additions
   renderers still carried legacy pre-5.6 transforms inside `PerBoneRender`:
   - `EnchantingApparatusRenderer.lambda$preRenderPass$1`: removes duplicate
     `RenderUtil.prepMatrixForBone`, replaces `translate(0.5 - dir*0.1, ...)` with
     `translate(0.0, -0.1, 0.0)` in local `frame_all` bone space (centering
     `ItemDisplayContext.GROUND` inside the apparatus for all 6 block facings), and
     removes the duplicate `rotate(facing.getRotation())`.
   - `EnchantingWixieCauldronRenderer.lambda$preRenderPass$1`: removes duplicate
     `RenderUtil.prepMatrixForBone` and replaces `translate(0.5, 0.5, 0.5)` with
     `translate(0.0, -0.1, 0.0)` in `frame_all` bone space.
   - `WarpNexusRenderer.lambda$preRenderPass$1`: removes duplicate
     `translate(0.5, 1.0, 0.5)` and duplicate `magic_cube` `rotY` rotation (which
     placed the held item at `(1.0, 2.0, 1.0)` outside the Warp Nexus).
   - Entity `PerBoneRender` callbacks (`AmethystGolemRenderer`, `AnimBlockRenderer`,
     `BookwyrmRenderer`, `StarbuncleRenderer` x2, `AnimSkullRenderer`,
     `GenericFamiliarRenderer`): removes redundant `RenderUtil.prepMatrixForBone`
     so animated bones do not double-transform held items, hats, or animated blocks.
2. P0 Server Crash (`IllegalArgumentException: Expected stack to be non-empty.`):
   - `com/hollingsworth/arsnouveau/common/potions/ShockedEffect.applyEffectTick`:
     routes all 3 unguarded `ItemAccess.forStack(stack)` sites (4 armor slots,
     main hand, offhand) through `oalgo$safeGetEnergy(ItemStack)` which checks
     `stack == null || stack.isEmpty()` before invoking `ItemAccess.forStack`.

Uses ClassReader.accept(cn, 0) + ClassWriter.COMPUTE_MAXS + explicit FrameNodes only
(no COMPUTE_FRAMES / EXPAND_FRAMES).
Strict precondition guards exit with code 2 on unexpected bytecode or missing entries.
Deterministic ZIP timestamps (1980-01-01 00:00:00), sorted entries, and ZIP_STORED
preserved on all nested `META-INF/jarjar/*.jar` entries.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import zipfile

ZIP_DT = (1980, 1, 1, 0, 0, 0)

TARGET_CLASSES = (
    "com/hollingsworth/arsnouveau/client/renderer/tile/EnchantingApparatusRenderer.class",
    "com/github/jarva/arsadditions/client/renderers/EnchantingWixieCauldronRenderer.class",
    "com/github/jarva/arsadditions/client/renderers/tile/WarpNexusRenderer.class",
    "com/hollingsworth/arsnouveau/client/renderer/entity/AmethystGolemRenderer.class",
    "com/hollingsworth/arsnouveau/client/renderer/entity/AnimBlockRenderer.class",
    "com/hollingsworth/arsnouveau/client/renderer/entity/BookwyrmRenderer.class",
    "com/hollingsworth/arsnouveau/client/renderer/entity/StarbuncleRenderer.class",
    "com/hollingsworth/arsnouveau/client/renderer/entity/familiar/AnimSkullRenderer.class",
    "com/hollingsworth/arsnouveau/client/renderer/entity/familiar/GenericFamiliarRenderer.class",
    "com/hollingsworth/arsnouveau/common/potions/ShockedEffect.class",
)

JAVA_PATCHER_SRC = r'''
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import java.nio.file.*;
import java.util.*;

public final class V21ArsBerAndShockedPatcher {
    static final int RC_OK = 0;
    static final int RC_NEEDS_PATCH = 1;
    static final int RC_PRECOND_FAIL = 2;

    static final String POSE_STACK_OWNER = "com/mojang/blaze3d/vertex/PoseStack";
    static final String RENDER_PASS_OWNER = "com/geckolib/renderer/base/RenderPassInfo";
    static final String GEO_BONE_OWNER = "com/geckolib/cache/model/GeoBone";
    static final String RENDER_UTIL_OWNER = "com/geckolib/util/RenderUtil";
    static final String SUBMIT_COLLECTOR_OWNER = "net/minecraft/client/renderer/SubmitNodeCollector";
    static final String ITEM_STATE_OWNER = "net/minecraft/client/renderer/item/ItemStackRenderState";
    static final String OVERLAY_OWNER = "net/minecraft/client/renderer/texture/OverlayTexture";
    static final String DIRECTION_OWNER = "net/minecraft/core/Direction";
    static final String LIVING_OWNER = "net/minecraft/world/entity/LivingEntity";
    static final String ITEM_STACK_OWNER = "net/minecraft/world/item/ItemStack";
    static final String CAP_ENERGY_OWNER = "net/neoforged/neoforge/capabilities/Capabilities$Energy";
    static final String ITEM_CAP_DESC = "Lnet/neoforged/neoforge/capabilities/ItemCapability;";
    static final String ITEM_ACCESS_OWNER = "net/neoforged/neoforge/transfer/access/ItemAccess";
    static final String ENERGY_HANDLER_OWNER = "net/neoforged/neoforge/transfer/energy/EnergyHandler";
    static final String SHOCKED_OWNER = "com/hollingsworth/arsnouveau/common/potions/ShockedEffect";
    static final String SHOCKED_REL = SHOCKED_OWNER + ".class";

    static final String SAFE_ENERGY_NAME = "oalgo$safeGetEnergy";
    static final String SAFE_ENERGY_DESC = "(L" + ITEM_STACK_OWNER + ";)L" + ENERGY_HANDLER_OWNER + ";";

    static final String PREP_BONE_DESC = "(L" + POSE_STACK_OWNER + ";L" + GEO_BONE_OWNER + ";)V";
    static final String ITEM_SUBMIT_DESC = "(L" + POSE_STACK_OWNER + ";L" + SUBMIT_COLLECTOR_OWNER + ";III)V";

    public static void main(String[] args) throws Exception {
        if (args.length < 3) {
            System.err.println("Usage: V21ArsBerAndShockedPatcher <check|apply> <inDir> <outDir>");
            System.exit(RC_PRECOND_FAIL);
        }
        String mode = args[0];
        boolean apply = "apply".equals(mode);
        if (!apply && !"check".equals(mode)) {
            System.err.println("Unknown mode: " + mode);
            System.exit(RC_PRECOND_FAIL);
        }
        Path inDir = Paths.get(args[1]);
        Path outDir = Paths.get(args[2]);

        int rc = RC_OK;
        rc = combine(rc, patchEnchantingApparatus(inDir, outDir, apply));
        rc = combine(rc, patchEnchantingWixieCauldron(inDir, outDir, apply));
        rc = combine(rc, patchWarpNexus(inDir, outDir, apply));

        // Entity PerBoneRender classes with redundant RenderUtil.prepMatrixForBone
        rc = combine(rc, patchStripPrepBone(inDir, outDir, apply,
                "com/hollingsworth/arsnouveau/client/renderer/entity/AmethystGolemRenderer.class",
                new String[]{"lambda$preRenderPass$1"},
                new String[]{"(L" + ITEM_STATE_OWNER + ";L" + RENDER_PASS_OWNER + ";L" + GEO_BONE_OWNER + ";L" + SUBMIT_COLLECTOR_OWNER + ";)V"}));
        rc = combine(rc, patchStripPrepBone(inDir, outDir, apply,
                "com/hollingsworth/arsnouveau/client/renderer/entity/AnimBlockRenderer.class",
                new String[]{"lambda$preRenderPass$1"},
                new String[]{"(Lnet/minecraft/client/renderer/block/MovingBlockRenderState;L" + RENDER_PASS_OWNER + ";L" + GEO_BONE_OWNER + ";L" + SUBMIT_COLLECTOR_OWNER + ";)V"}));
        rc = combine(rc, patchStripPrepBone(inDir, outDir, apply,
                "com/hollingsworth/arsnouveau/client/renderer/entity/BookwyrmRenderer.class",
                new String[]{"lambda$preRenderPass$1"},
                new String[]{"(L" + ITEM_STATE_OWNER + ";L" + RENDER_PASS_OWNER + ";L" + GEO_BONE_OWNER + ";L" + SUBMIT_COLLECTOR_OWNER + ";)V"}));
        rc = combine(rc, patchStripPrepBone(inDir, outDir, apply,
                "com/hollingsworth/arsnouveau/client/renderer/entity/StarbuncleRenderer.class",
                new String[]{"lambda$preRenderPass$1", "lambda$preRenderPass$3"},
                new String[]{
                    "(L" + ITEM_STATE_OWNER + ";L" + RENDER_PASS_OWNER + ";L" + GEO_BONE_OWNER + ";L" + SUBMIT_COLLECTOR_OWNER + ";)V",
                    "(Lcom/hollingsworth/arsnouveau/client/renderer/entity/StarbuncleRenderer$CosmeticRenderData;L" + RENDER_PASS_OWNER + ";L" + GEO_BONE_OWNER + ";L" + SUBMIT_COLLECTOR_OWNER + ";)V"
                }));
        rc = combine(rc, patchStripPrepBone(inDir, outDir, apply,
                "com/hollingsworth/arsnouveau/client/renderer/entity/familiar/AnimSkullRenderer.class",
                new String[]{"lambda$preRenderPass$1"},
                new String[]{"(L" + ITEM_STATE_OWNER + ";L" + RENDER_PASS_OWNER + ";L" + GEO_BONE_OWNER + ";L" + SUBMIT_COLLECTOR_OWNER + ";)V"}));
        rc = combine(rc, patchStripPrepBone(inDir, outDir, apply,
                "com/hollingsworth/arsnouveau/client/renderer/entity/familiar/GenericFamiliarRenderer.class",
                new String[]{"lambda$preRenderPass$1"},
                new String[]{"(Lcom/hollingsworth/arsnouveau/client/renderer/entity/StarbuncleRenderer$CosmeticRenderData;L" + RENDER_PASS_OWNER + ";L" + GEO_BONE_OWNER + ";L" + SUBMIT_COLLECTOR_OWNER + ";)V"}));

        rc = combine(rc, patchShockedEffect(inDir, outDir, apply));
        System.exit(rc);
    }

    static int combine(int cur, int next) {
        if (cur == RC_PRECOND_FAIL || next == RC_PRECOND_FAIL) return RC_PRECOND_FAIL;
        if (cur == RC_NEEDS_PATCH || next == RC_NEEDS_PATCH) return RC_NEEDS_PATCH;
        return RC_OK;
    }

    static ClassNode readClass(Path inDir, String rel) throws Exception {
        Path p = inDir.resolve(rel);
        if (!Files.isRegularFile(p)) {
            System.err.println("PRECOND_FAIL: missing class " + rel);
            return null;
        }
        ClassReader cr = new ClassReader(Files.readAllBytes(p));
        ClassNode cn = new ClassNode();
        cr.accept(cn, 0);
        return cn;
    }

    static void writeClass(Path outDir, String rel, ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        Path out = outDir.resolve(rel);
        Files.createDirectories(out.getParent());
        Files.write(out, cw.toByteArray());
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && mn.desc.equals(desc)) {
                return mn;
            }
        }
        return null;
    }

    static boolean isMeta(AbstractInsnNode n) {
        return n instanceof LabelNode || n instanceof LineNumberNode || n instanceof FrameNode;
    }

    static List<AbstractInsnNode> realInsns(MethodNode mn) {
        List<AbstractInsnNode> list = new ArrayList<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (!isMeta(n)) list.add(n);
        }
        return list;
    }

    static boolean isVar(AbstractInsnNode n, int opcode, int var) {
        return n instanceof VarInsnNode vi && vi.getOpcode() == opcode && vi.var == var;
    }

    static boolean isMethod(AbstractInsnNode n, int opcode, String owner, String name, String desc) {
        return n instanceof MethodInsnNode mi
                && mi.getOpcode() == opcode
                && owner.equals(mi.owner)
                && name.equals(mi.name)
                && desc.equals(mi.desc);
    }

    static boolean isField(AbstractInsnNode n, int opcode, String owner, String name, String desc) {
        return n instanceof FieldInsnNode fi
                && fi.getOpcode() == opcode
                && owner.equals(fi.owner)
                && name.equals(fi.name)
                && desc.equals(fi.desc);
    }

    static boolean isDoubleLdc(AbstractInsnNode n, double expected) {
        return n instanceof LdcInsnNode ldc
                && ldc.cst instanceof Double d
                && Double.compare(d.doubleValue(), expected) == 0;
    }

    static boolean isFloatLdc(AbstractInsnNode n, float expected) {
        return n instanceof LdcInsnNode ldc
                && ldc.cst instanceof Float f
                && Float.compare(f.floatValue(), expected) == 0;
    }

    // -------------------------------------------------------------------------
    // 1. EnchantingApparatusRenderer.lambda$preRenderPass$1
    // -------------------------------------------------------------------------
    static int patchEnchantingApparatus(Path inDir, Path outDir, boolean apply) throws Exception {
        String rel = "com/hollingsworth/arsnouveau/client/renderer/tile/EnchantingApparatusRenderer.class";
        ClassNode cn = readClass(inDir, rel);
        if (cn == null) return RC_PRECOND_FAIL;
        String desc = "(L" + DIRECTION_OWNER + ";L" + ITEM_STATE_OWNER + ";L" + RENDER_PASS_OWNER
                + ";L" + GEO_BONE_OWNER + ";L" + SUBMIT_COLLECTOR_OWNER + ";)V";
        MethodNode mn = findMethod(cn, "lambda$preRenderPass$1", desc);
        if (mn == null) {
            System.err.println("PRECOND_FAIL: EnchantingApparatusRenderer.lambda$preRenderPass$1 missing");
            return RC_PRECOND_FAIL;
        }
        List<AbstractInsnNode> ins = realInsns(mn);

        // Patched shape: 26 instructions
        boolean isPatched = ins.size() == 26
                && isVar(ins.get(0), Opcodes.ALOAD, 2)
                && isMethod(ins.get(1), Opcodes.INVOKEVIRTUAL, RENDER_PASS_OWNER, "poseStack", "()L" + POSE_STACK_OWNER + ";")
                && isVar(ins.get(2), Opcodes.ASTORE, 5)
                && isVar(ins.get(3), Opcodes.ALOAD, 5)
                && isMethod(ins.get(4), Opcodes.INVOKEVIRTUAL, POSE_STACK_OWNER, "pushPose", "()V")
                && isVar(ins.get(5), Opcodes.ALOAD, 5)
                && ins.get(6).getOpcode() == Opcodes.DCONST_0
                && isDoubleLdc(ins.get(7), -0.1d)
                && ins.get(8).getOpcode() == Opcodes.DCONST_0
                && isMethod(ins.get(9), Opcodes.INVOKEVIRTUAL, POSE_STACK_OWNER, "translate", "(DDD)V")
                && isVar(ins.get(10), Opcodes.ALOAD, 5)
                && isFloatLdc(ins.get(11), 0.75f)
                && isFloatLdc(ins.get(12), 0.75f)
                && isFloatLdc(ins.get(13), 0.75f)
                && isMethod(ins.get(14), Opcodes.INVOKEVIRTUAL, POSE_STACK_OWNER, "scale", "(FFF)V")
                && isVar(ins.get(15), Opcodes.ALOAD, 1)
                && isVar(ins.get(16), Opcodes.ALOAD, 5)
                && isVar(ins.get(17), Opcodes.ALOAD, 4)
                && isVar(ins.get(18), Opcodes.ALOAD, 2)
                && isMethod(ins.get(19), Opcodes.INVOKEVIRTUAL, RENDER_PASS_OWNER, "packedLight", "()I")
                && isField(ins.get(20), Opcodes.GETSTATIC, OVERLAY_OWNER, "NO_OVERLAY", "I")
                && ins.get(21).getOpcode() == Opcodes.ICONST_0
                && isMethod(ins.get(22), Opcodes.INVOKEVIRTUAL, ITEM_STATE_OWNER, "submit", ITEM_SUBMIT_DESC)
                && isVar(ins.get(23), Opcodes.ALOAD, 5)
                && isMethod(ins.get(24), Opcodes.INVOKEVIRTUAL, POSE_STACK_OWNER, "popPose", "()V")
                && ins.get(25).getOpcode() == Opcodes.RETURN;
        if (isPatched) return RC_OK;

        // Unpatched shape: prepMatrixForBone + translate(0.5 - dir*0.1, ...) + scale(0.75) + rotate(dir.getRotation())
        boolean hasPrep = false;
        boolean hasStepX = false;
        boolean hasDirRot = false;
        boolean hasSubmit = false;
        for (AbstractInsnNode n : ins) {
            if (isMethod(n, Opcodes.INVOKESTATIC, RENDER_UTIL_OWNER, "prepMatrixForBone", PREP_BONE_DESC)) hasPrep = true;
            if (isMethod(n, Opcodes.INVOKEVIRTUAL, DIRECTION_OWNER, "getStepX", "()I")) hasStepX = true;
            if (isMethod(n, Opcodes.INVOKEVIRTUAL, DIRECTION_OWNER, "getRotation", "()Lorg/joml/Quaternionf;")) hasDirRot = true;
            if (isMethod(n, Opcodes.INVOKEVIRTUAL, ITEM_STATE_OWNER, "submit", ITEM_SUBMIT_DESC)) hasSubmit = true;
        }
        if (!hasPrep || !hasStepX || !hasDirRot || !hasSubmit || !mn.tryCatchBlocks.isEmpty()) {
            System.err.println("PRECOND_FAIL: EnchantingApparatusRenderer.lambda$preRenderPass$1 unexpected body size=" + ins.size());
            return RC_PRECOND_FAIL;
        }
        if (!apply) return RC_NEEDS_PATCH;

        mn.instructions.clear();
        mn.localVariables = null;
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RENDER_PASS_OWNER, "poseStack", "()L" + POSE_STACK_OWNER + ";", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 5));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, POSE_STACK_OWNER, "pushPose", "()V", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        mn.instructions.add(new InsnNode(Opcodes.DCONST_0));
        mn.instructions.add(new LdcInsnNode(-0.1d));
        mn.instructions.add(new InsnNode(Opcodes.DCONST_0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, POSE_STACK_OWNER, "translate", "(DDD)V", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        mn.instructions.add(new LdcInsnNode(0.75f));
        mn.instructions.add(new LdcInsnNode(0.75f));
        mn.instructions.add(new LdcInsnNode(0.75f));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, POSE_STACK_OWNER, "scale", "(FFF)V", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RENDER_PASS_OWNER, "packedLight", "()I", false));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, OVERLAY_OWNER, "NO_OVERLAY", "I"));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STATE_OWNER, "submit", ITEM_SUBMIT_DESC, false));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, POSE_STACK_OWNER, "popPose", "()V", false));
        mn.instructions.add(new InsnNode(Opcodes.RETURN));

        writeClass(outDir, rel, cn);
        return RC_OK;
    }

    // -------------------------------------------------------------------------
    // 2. EnchantingWixieCauldronRenderer.lambda$preRenderPass$1
    // -------------------------------------------------------------------------
    static int patchEnchantingWixieCauldron(Path inDir, Path outDir, boolean apply) throws Exception {
        String rel = "com/github/jarva/arsadditions/client/renderers/EnchantingWixieCauldronRenderer.class";
        ClassNode cn = readClass(inDir, rel);
        if (cn == null) return RC_PRECOND_FAIL;
        String desc = "(L" + ITEM_STATE_OWNER + ";L" + RENDER_PASS_OWNER
                + ";L" + GEO_BONE_OWNER + ";L" + SUBMIT_COLLECTOR_OWNER + ";)V";
        MethodNode mn = findMethod(cn, "lambda$preRenderPass$1", desc);
        if (mn == null) {
            System.err.println("PRECOND_FAIL: EnchantingWixieCauldronRenderer.lambda$preRenderPass$1 missing");
            return RC_PRECOND_FAIL;
        }
        List<AbstractInsnNode> ins = realInsns(mn);

        boolean isPatched = ins.size() == 26
                && isVar(ins.get(0), Opcodes.ALOAD, 1)
                && isMethod(ins.get(1), Opcodes.INVOKEVIRTUAL, RENDER_PASS_OWNER, "poseStack", "()L" + POSE_STACK_OWNER + ";")
                && isVar(ins.get(2), Opcodes.ASTORE, 4)
                && isVar(ins.get(3), Opcodes.ALOAD, 4)
                && isMethod(ins.get(4), Opcodes.INVOKEVIRTUAL, POSE_STACK_OWNER, "pushPose", "()V")
                && isVar(ins.get(5), Opcodes.ALOAD, 4)
                && ins.get(6).getOpcode() == Opcodes.DCONST_0
                && isDoubleLdc(ins.get(7), -0.1d)
                && ins.get(8).getOpcode() == Opcodes.DCONST_0
                && isMethod(ins.get(9), Opcodes.INVOKEVIRTUAL, POSE_STACK_OWNER, "translate", "(DDD)V")
                && isVar(ins.get(10), Opcodes.ALOAD, 4)
                && isFloatLdc(ins.get(11), 0.75f)
                && isFloatLdc(ins.get(12), 0.75f)
                && isFloatLdc(ins.get(13), 0.75f)
                && isMethod(ins.get(14), Opcodes.INVOKEVIRTUAL, POSE_STACK_OWNER, "scale", "(FFF)V")
                && isVar(ins.get(15), Opcodes.ALOAD, 0)
                && isVar(ins.get(16), Opcodes.ALOAD, 4)
                && isVar(ins.get(17), Opcodes.ALOAD, 3)
                && isVar(ins.get(18), Opcodes.ALOAD, 1)
                && isMethod(ins.get(19), Opcodes.INVOKEVIRTUAL, RENDER_PASS_OWNER, "packedLight", "()I")
                && isField(ins.get(20), Opcodes.GETSTATIC, OVERLAY_OWNER, "NO_OVERLAY", "I")
                && ins.get(21).getOpcode() == Opcodes.ICONST_0
                && isMethod(ins.get(22), Opcodes.INVOKEVIRTUAL, ITEM_STATE_OWNER, "submit", ITEM_SUBMIT_DESC)
                && isVar(ins.get(23), Opcodes.ALOAD, 4)
                && isMethod(ins.get(24), Opcodes.INVOKEVIRTUAL, POSE_STACK_OWNER, "popPose", "()V")
                && ins.get(25).getOpcode() == Opcodes.RETURN;
        if (isPatched) return RC_OK;

        boolean isUnpatched = ins.size() == 29
                && isVar(ins.get(5), Opcodes.ALOAD, 4)
                && isVar(ins.get(6), Opcodes.ALOAD, 2)
                && isMethod(ins.get(7), Opcodes.INVOKESTATIC, RENDER_UTIL_OWNER, "prepMatrixForBone", PREP_BONE_DESC)
                && isVar(ins.get(8), Opcodes.ALOAD, 4)
                && isDoubleLdc(ins.get(9), 0.5d)
                && isDoubleLdc(ins.get(10), 0.5d)
                && isDoubleLdc(ins.get(11), 0.5d)
                && isMethod(ins.get(12), Opcodes.INVOKEVIRTUAL, POSE_STACK_OWNER, "translate", "(DDD)V")
                && isMethod(ins.get(25), Opcodes.INVOKEVIRTUAL, ITEM_STATE_OWNER, "submit", ITEM_SUBMIT_DESC);
        if (!isUnpatched) {
            System.err.println("PRECOND_FAIL: EnchantingWixieCauldronRenderer.lambda$preRenderPass$1 unexpected size=" + ins.size());
            return RC_PRECOND_FAIL;
        }
        if (!apply) return RC_NEEDS_PATCH;

        mn.instructions.remove(ins.get(5));
        mn.instructions.remove(ins.get(6));
        mn.instructions.remove(ins.get(7));
        mn.instructions.set(ins.get(9), new InsnNode(Opcodes.DCONST_0));
        mn.instructions.set(ins.get(10), new LdcInsnNode(-0.1d));
        mn.instructions.set(ins.get(11), new InsnNode(Opcodes.DCONST_0));
        writeClass(outDir, rel, cn);
        return RC_OK;
    }

    // -------------------------------------------------------------------------
    // 3. WarpNexusRenderer.lambda$preRenderPass$1
    // -------------------------------------------------------------------------
    static int patchWarpNexus(Path inDir, Path outDir, boolean apply) throws Exception {
        String rel = "com/github/jarva/arsadditions/client/renderers/tile/WarpNexusRenderer.class";
        ClassNode cn = readClass(inDir, rel);
        if (cn == null) return RC_PRECOND_FAIL;
        String desc = "(L" + ITEM_STATE_OWNER + ";L" + RENDER_PASS_OWNER
                + ";L" + GEO_BONE_OWNER + ";L" + SUBMIT_COLLECTOR_OWNER + ";)V";
        MethodNode mn = findMethod(cn, "lambda$preRenderPass$1", desc);
        if (mn == null) {
            System.err.println("PRECOND_FAIL: WarpNexusRenderer.lambda$preRenderPass$1 missing");
            return RC_PRECOND_FAIL;
        }
        List<AbstractInsnNode> ins = realInsns(mn);

        boolean isPatched = ins.size() == 21
                && isVar(ins.get(0), Opcodes.ALOAD, 1)
                && isMethod(ins.get(1), Opcodes.INVOKEVIRTUAL, RENDER_PASS_OWNER, "poseStack", "()L" + POSE_STACK_OWNER + ";")
                && isVar(ins.get(2), Opcodes.ASTORE, 4)
                && isVar(ins.get(3), Opcodes.ALOAD, 4)
                && isMethod(ins.get(4), Opcodes.INVOKEVIRTUAL, POSE_STACK_OWNER, "pushPose", "()V")
                && isVar(ins.get(5), Opcodes.ALOAD, 4)
                && isFloatLdc(ins.get(6), 0.5f)
                && isFloatLdc(ins.get(7), 0.5f)
                && isFloatLdc(ins.get(8), 0.5f)
                && isMethod(ins.get(9), Opcodes.INVOKEVIRTUAL, POSE_STACK_OWNER, "scale", "(FFF)V")
                && isVar(ins.get(10), Opcodes.ALOAD, 0)
                && isVar(ins.get(11), Opcodes.ALOAD, 4)
                && isVar(ins.get(12), Opcodes.ALOAD, 3)
                && isVar(ins.get(13), Opcodes.ALOAD, 1)
                && isMethod(ins.get(14), Opcodes.INVOKEVIRTUAL, RENDER_PASS_OWNER, "packedLight", "()I")
                && isField(ins.get(15), Opcodes.GETSTATIC, OVERLAY_OWNER, "NO_OVERLAY", "I")
                && ins.get(16).getOpcode() == Opcodes.ICONST_0
                && isMethod(ins.get(17), Opcodes.INVOKEVIRTUAL, ITEM_STATE_OWNER, "submit", ITEM_SUBMIT_DESC)
                && isVar(ins.get(18), Opcodes.ALOAD, 4)
                && isMethod(ins.get(19), Opcodes.INVOKEVIRTUAL, POSE_STACK_OWNER, "popPose", "()V")
                && ins.get(20).getOpcode() == Opcodes.RETURN;
        if (isPatched) return RC_OK;

        boolean hasDoubleTranslate = false;
        boolean hasMulPose = false;
        boolean hasSubmit = false;
        for (int i = 0; i < ins.size(); i++) {
            AbstractInsnNode n = ins.get(i);
            if (isMethod(n, Opcodes.INVOKEVIRTUAL, POSE_STACK_OWNER, "translate", "(DDD)V")
                    && i >= 3
                    && isDoubleLdc(ins.get(i - 3), 0.5d)
                    && ins.get(i - 2).getOpcode() == Opcodes.DCONST_1
                    && isDoubleLdc(ins.get(i - 1), 0.5d)) {
                hasDoubleTranslate = true;
            }
            if (isMethod(n, Opcodes.INVOKEVIRTUAL, POSE_STACK_OWNER, "mulPose", "(Lorg/joml/Matrix4fc;)V")) {
                hasMulPose = true;
            }
            if (isMethod(n, Opcodes.INVOKEVIRTUAL, ITEM_STATE_OWNER, "submit", ITEM_SUBMIT_DESC)) {
                hasSubmit = true;
            }
        }
        if (!hasDoubleTranslate || !hasMulPose || !hasSubmit || !mn.tryCatchBlocks.isEmpty()) {
            System.err.println("PRECOND_FAIL: WarpNexusRenderer.lambda$preRenderPass$1 unexpected size=" + ins.size());
            return RC_PRECOND_FAIL;
        }
        if (!apply) return RC_NEEDS_PATCH;

        mn.instructions.clear();
        mn.localVariables = null;
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RENDER_PASS_OWNER, "poseStack", "()L" + POSE_STACK_OWNER + ";", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 4));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, POSE_STACK_OWNER, "pushPose", "()V", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        mn.instructions.add(new LdcInsnNode(0.5f));
        mn.instructions.add(new LdcInsnNode(0.5f));
        mn.instructions.add(new LdcInsnNode(0.5f));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, POSE_STACK_OWNER, "scale", "(FFF)V", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RENDER_PASS_OWNER, "packedLight", "()I", false));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, OVERLAY_OWNER, "NO_OVERLAY", "I"));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STATE_OWNER, "submit", ITEM_SUBMIT_DESC, false));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, POSE_STACK_OWNER, "popPose", "()V", false));
        mn.instructions.add(new InsnNode(Opcodes.RETURN));

        writeClass(outDir, rel, cn);
        return RC_OK;
    }

    // -------------------------------------------------------------------------
    // 4. Entity PerBoneRender callbacks: strip duplicate prepMatrixForBone
    // -------------------------------------------------------------------------
    static int patchStripPrepBone(
            Path inDir, Path outDir, boolean apply,
            String rel, String[] methodNames, String[] methodDescs) throws Exception {
        ClassNode cn = readClass(inDir, rel);
        if (cn == null) return RC_PRECOND_FAIL;

        List<AbstractInsnNode[]> toRemove = new ArrayList<>();
        int patchedCount = 0;
        int unpatchedCount = 0;

        for (int m = 0; m < methodNames.length; m++) {
            MethodNode mn = findMethod(cn, methodNames[m], methodDescs[m]);
            if (mn == null) {
                System.err.println("PRECOND_FAIL: missing " + rel + " " + methodNames[m] + methodDescs[m]);
                return RC_PRECOND_FAIL;
            }
            List<AbstractInsnNode> ins = realInsns(mn);
            if (ins.size() < 8
                    || !isVar(ins.get(0), Opcodes.ALOAD, 1)
                    || !isMethod(ins.get(1), Opcodes.INVOKEVIRTUAL, RENDER_PASS_OWNER, "poseStack", "()L" + POSE_STACK_OWNER + ";")
                    || !isVar(ins.get(2), Opcodes.ASTORE, 4)
                    || !isVar(ins.get(3), Opcodes.ALOAD, 4)
                    || !isMethod(ins.get(4), Opcodes.INVOKEVIRTUAL, POSE_STACK_OWNER, "pushPose", "()V")) {
                System.err.println("PRECOND_FAIL: unexpected header in " + rel + " " + methodNames[m]);
                return RC_PRECOND_FAIL;
            }
            int prepCalls = 0;
            for (AbstractInsnNode n : ins) {
                if (isMethod(n, Opcodes.INVOKESTATIC, RENDER_UTIL_OWNER, "prepMatrixForBone", PREP_BONE_DESC)) {
                    prepCalls++;
                }
            }
            if (prepCalls == 0) {
                patchedCount++;
            } else if (prepCalls == 1
                    && isVar(ins.get(5), Opcodes.ALOAD, 4)
                    && isVar(ins.get(6), Opcodes.ALOAD, 2)
                    && isMethod(ins.get(7), Opcodes.INVOKESTATIC, RENDER_UTIL_OWNER, "prepMatrixForBone", PREP_BONE_DESC)) {
                unpatchedCount++;
                toRemove.add(new AbstractInsnNode[]{ins.get(5), ins.get(6), ins.get(7)});
            } else {
                System.err.println("PRECOND_FAIL: unexpected prepMatrixForBone in " + rel + " " + methodNames[m] + " count=" + prepCalls);
                return RC_PRECOND_FAIL;
            }
        }

        if (patchedCount == methodNames.length && unpatchedCount == 0) {
            return RC_OK;
        }
        if (unpatchedCount != methodNames.length || patchedCount != 0) {
            System.err.println("PRECOND_FAIL: inconsistent PerBoneRender state in " + rel
                    + " patched=" + patchedCount + " unpatched=" + unpatchedCount);
            return RC_PRECOND_FAIL;
        }
        if (!apply) return RC_NEEDS_PATCH;

        for (int m = 0; m < methodNames.length; m++) {
            MethodNode mn = findMethod(cn, methodNames[m], methodDescs[m]);
            for (AbstractInsnNode node : toRemove.get(m)) {
                mn.instructions.remove(node);
            }
        }
        writeClass(outDir, rel, cn);
        return RC_OK;
    }

    // -------------------------------------------------------------------------
    // 5. ShockedEffect.applyEffectTick: guard all 3 ItemAccess.forStack sites
    // -------------------------------------------------------------------------
    static int patchShockedEffect(Path inDir, Path outDir, boolean apply) throws Exception {
        ClassNode cn = readClass(inDir, SHOCKED_REL);
        if (cn == null) return RC_PRECOND_FAIL;

        MethodNode mn = findMethod(cn, "applyEffectTick",
                "(Lnet/minecraft/server/level/ServerLevel;L" + LIVING_OWNER + ";I)Z");
        if (mn == null) {
            System.err.println("PRECOND_FAIL: ShockedEffect.applyEffectTick missing");
            return RC_PRECOND_FAIL;
        }

        boolean hasHelper = findMethod(cn, SAFE_ENERGY_NAME, SAFE_ENERGY_DESC) != null;
        List<AbstractInsnNode> ins = realInsns(mn);

        int rawForStackCalls = 0;
        int safeHelperCalls = 0;
        List<int[]> unpatchedSpans = new ArrayList<>();

        for (int i = 0; i < ins.size(); i++) {
            AbstractInsnNode n = ins.get(i);
            if (isMethod(n, Opcodes.INVOKESTATIC, ITEM_ACCESS_OWNER, "forStack",
                    "(L" + ITEM_STACK_OWNER + ";)L" + ITEM_ACCESS_OWNER + ";")) {
                rawForStackCalls++;
                // Pattern A (armor loop): ALOAD 9; GETSTATIC Energy.ITEM; ALOAD 9; INVOKESTATIC forStack; INVOKEVIRTUAL getCapability; CHECKCAST EnergyHandler
                if (i >= 3 && i + 2 < ins.size()
                        && isVar(ins.get(i - 3), Opcodes.ALOAD, 9)
                        && isField(ins.get(i - 2), Opcodes.GETSTATIC, CAP_ENERGY_OWNER, "ITEM", ITEM_CAP_DESC)
                        && isVar(ins.get(i - 1), Opcodes.ALOAD, 9)
                        && isMethod(ins.get(i + 1), Opcodes.INVOKEVIRTUAL, ITEM_STACK_OWNER, "getCapability",
                                "(Lnet/neoforged/neoforge/capabilities/ItemCapability;Ljava/lang/Object;)Ljava/lang/Object;")
                        && ins.get(i + 2) instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST
                        && ENERGY_HANDLER_OWNER.equals(ti.desc)) {
                    // Keep ins[i-3] (ALOAD 9), replace [i-2 .. i+2] with INVOKESTATIC oalgo$safeGetEnergy
                    unpatchedSpans.add(new int[]{i - 2, i + 2});
                }
                // Pattern B (mainHand/offHand): ALOAD 2; INVOKEVIRTUAL getXxxHandItem; GETSTATIC Energy.ITEM; ALOAD 2; INVOKEVIRTUAL getXxxHandItem; INVOKESTATIC forStack; INVOKEVIRTUAL getCapability; CHECKCAST EnergyHandler
                else if (i >= 5 && i + 2 < ins.size()
                        && isVar(ins.get(i - 5), Opcodes.ALOAD, 2)
                        && ins.get(i - 4) instanceof MethodInsnNode gm1 && gm1.getOpcode() == Opcodes.INVOKEVIRTUAL
                        && LIVING_OWNER.equals(gm1.owner)
                        && ("getMainHandItem".equals(gm1.name) || "getOffhandItem".equals(gm1.name))
                        && isField(ins.get(i - 3), Opcodes.GETSTATIC, CAP_ENERGY_OWNER, "ITEM", ITEM_CAP_DESC)
                        && isVar(ins.get(i - 2), Opcodes.ALOAD, 2)
                        && isMethod(ins.get(i - 1), Opcodes.INVOKEVIRTUAL, LIVING_OWNER, gm1.name, "()L" + ITEM_STACK_OWNER + ";")
                        && isMethod(ins.get(i + 1), Opcodes.INVOKEVIRTUAL, ITEM_STACK_OWNER, "getCapability",
                                "(Lnet/neoforged/neoforge/capabilities/ItemCapability;Ljava/lang/Object;)Ljava/lang/Object;")
                        && ins.get(i + 2) instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.CHECKCAST
                        && ENERGY_HANDLER_OWNER.equals(ti.desc)) {
                    // Keep ins[i-5..i-4] (ALOAD 2; getXxxHandItem), replace [i-3 .. i+2] with INVOKESTATIC oalgo$safeGetEnergy
                    unpatchedSpans.add(new int[]{i - 3, i + 2});
                } else {
                    System.err.println("PRECOND_FAIL: unexpected ItemAccess.forStack shape in ShockedEffect at idx=" + i);
                    return RC_PRECOND_FAIL;
                }
            }
            if (isMethod(n, Opcodes.INVOKESTATIC, SHOCKED_OWNER, SAFE_ENERGY_NAME, SAFE_ENERGY_DESC)) {
                safeHelperCalls++;
            }
        }

        if (hasHelper && rawForStackCalls == 0 && safeHelperCalls == 3) {
            return RC_OK;
        }
        if (hasHelper || rawForStackCalls != 3 || unpatchedSpans.size() != 3 || safeHelperCalls != 0) {
            System.err.println("PRECOND_FAIL: ShockedEffect unexpected state hasHelper=" + hasHelper
                    + " raw=" + rawForStackCalls + " matched=" + unpatchedSpans.size() + " safe=" + safeHelperCalls);
            return RC_PRECOND_FAIL;
        }
        if (!apply) return RC_NEEDS_PATCH;

        // Replace in reverse order so earlier indices remain valid
        for (int s = unpatchedSpans.size() - 1; s >= 0; s--) {
            int start = unpatchedSpans.get(s)[0];
            int end = unpatchedSpans.get(s)[1];
            mn.instructions.set(
                    ins.get(start),
                    new MethodInsnNode(Opcodes.INVOKESTATIC, SHOCKED_OWNER, SAFE_ENERGY_NAME, SAFE_ENERGY_DESC, false));
            for (int k = start + 1; k <= end; k++) {
                mn.instructions.remove(ins.get(k));
            }
        }

        // Add private static EnergyHandler oalgo$safeGetEnergy(ItemStack)
        MethodNode helper = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                SAFE_ENERGY_NAME, SAFE_ENERGY_DESC, null, null);
        LabelNode lNull = new LabelNode();
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        helper.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        helper.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ITEM_STACK_OWNER, "isEmpty", "()Z", false));
        helper.instructions.add(new JumpInsnNode(Opcodes.IFNE, lNull));
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        helper.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, CAP_ENERGY_OWNER, "ITEM", ITEM_CAP_DESC));
        helper.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        helper.instructions.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC, ITEM_ACCESS_OWNER, "forStack",
                "(L" + ITEM_STACK_OWNER + ";)L" + ITEM_ACCESS_OWNER + ";", true));
        helper.instructions.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, ITEM_STACK_OWNER, "getCapability",
                "(Lnet/neoforged/neoforge/capabilities/ItemCapability;Ljava/lang/Object;)Ljava/lang/Object;", false));
        helper.instructions.add(new TypeInsnNode(Opcodes.CHECKCAST, ENERGY_HANDLER_OWNER));
        helper.instructions.add(new InsnNode(Opcodes.ARETURN));
        helper.instructions.add(lNull);
        helper.instructions.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        helper.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
        helper.instructions.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(helper);

        writeClass(outDir, SHOCKED_REL, cn);
        return RC_OK;
    }
}
'''


def find_jdk_tool(tool_name: str) -> str:
    exe = f"{tool_name}.exe" if os.name == "nt" else tool_name
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        cand = pathlib.Path(java_home) / "bin" / exe
        if cand.is_file():
            return str(cand)
    found = shutil.which(tool_name)
    if found:
        return found
    raise FileNotFoundError(
        f"Could not locate {tool_name}. Set JAVA_HOME or ensure {tool_name} is on PATH."
    )


def find_asm_jars(asm_dir: pathlib.Path | None) -> list[pathlib.Path]:
    search_roots: list[pathlib.Path] = []
    if asm_dir is not None:
        search_roots.append(asm_dir)
    for env_key in ("OALGO_ASM_DIR", "ASM_JAR_DIR"):
        env_dir = os.environ.get(env_key)
        if env_dir:
            search_roots.append(pathlib.Path(env_dir))
    search_roots.append(pathlib.Path.home() / ".gradle" / "caches")
    search_roots.append(pathlib.Path.home() / ".m2" / "repository" / "org" / "ow2" / "asm")

    found: dict[str, list[pathlib.Path]] = {"asm": [], "asm-tree": [], "asm-commons": []}
    for root in search_roots:
        if not root.exists():
            continue
        for p in root.rglob("asm*-9.*.jar"):
            name = p.name
            if name.endswith("-sources.jar") or name.endswith("-javadoc.jar"):
                continue
            if name.startswith("asm-9."):
                found["asm"].append(p)
            elif name.startswith("asm-tree-9."):
                found["asm-tree"].append(p)
            elif name.startswith("asm-commons-9."):
                found["asm-commons"].append(p)
        if found["asm"] and found["asm-tree"]:
            break

    if not found["asm"] or not found["asm-tree"]:
        raise FileNotFoundError(
            "Could not locate OW2 ASM 9.x jars (asm-9.*.jar and asm-tree-9.*.jar). "
            "Pass --asm-dir or set OALGO_ASM_DIR."
        )
    result = [sorted(found["asm"])[-1], sorted(found["asm-tree"])[-1]]
    if found["asm-commons"]:
        result.append(sorted(found["asm-commons"])[-1])
    return result


def compile_java_patcher(work_dir: pathlib.Path, asm_jars: list[pathlib.Path], javac_bin: str) -> pathlib.Path:
    work_dir.mkdir(parents=True, exist_ok=True)
    src = work_dir / "V21ArsBerAndShockedPatcher.java"
    src.write_text(JAVA_PATCHER_SRC, encoding="utf-8", newline="\n")
    cp = os.pathsep.join(str(p) for p in asm_jars)
    res = subprocess.run(
        [javac_bin, "-cp", cp, "-d", str(work_dir), str(src)],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        sys.stderr.write(res.stdout + res.stderr)
        raise RuntimeError(f"javac failed with exit code {res.returncode}")
    return work_dir


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def process_jar(
    jar_path: pathlib.Path,
    out_path: pathlib.Path | None,
    check_only: bool,
    asm_jars: list[pathlib.Path],
) -> int:
    if not jar_path.is_file():
        sys.stderr.write(f"PRECOND_FAIL: JAR not found: {jar_path}\n")
        return 2

    javac_bin = find_jdk_tool("javac")
    java_bin = find_jdk_tool("java")

    with tempfile.TemporaryDirectory(prefix="ars_ber_shocked_v21_") as tmp:
        tmp_dir = pathlib.Path(tmp)
        in_dir = tmp_dir / "in"
        out_dir = tmp_dir / "out"
        cls_dir = compile_java_patcher(tmp_dir / "cls", asm_jars, javac_bin)
        in_dir.mkdir(parents=True, exist_ok=True)
        out_dir.mkdir(parents=True, exist_ok=True)

        with zipfile.ZipFile(jar_path, "r") as zin:
            names = set(zin.namelist())
            for rel in TARGET_CLASSES:
                if rel not in names:
                    sys.stderr.write(f"PRECOND_FAIL: missing entry {rel} in {jar_path}\n")
                    return 2
                dst = in_dir / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(zin.read(rel))

        cp = os.pathsep.join([str(cls_dir)] + [str(p) for p in asm_jars])
        mode = "check" if check_only else "apply"
        res = subprocess.run(
            [java_bin, "-cp", cp, "V21ArsBerAndShockedPatcher", mode, str(in_dir), str(out_dir)],
            capture_output=True,
            text=True,
        )
        if res.stderr:
            sys.stderr.write(res.stderr)
        if res.returncode == 2:
            return 2

        if check_only:
            return 1 if res.returncode == 1 else 0

        if res.returncode != 0:
            sys.stderr.write(f"PRECOND_FAIL: Java patcher exited with {res.returncode}\n")
            return 2

        replacements: dict[str, bytes] = {}
        for rel in TARGET_CLASSES:
            patched_file = out_dir / rel
            if patched_file.is_file():
                replacements[rel] = patched_file.read_bytes()

        target_out = out_path if out_path is not None else jar_path
        if not replacements and target_out.resolve() == jar_path.resolve():
            print(f"[noop] already patched: {target_out} sha256={sha256_file(target_out)}")
            return 0

        target_out.parent.mkdir(parents=True, exist_ok=True)
        stage_zip = tmp_dir / "repacked.jar"
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(stage_zip, "w") as zout:
            infos = sorted(zin.infolist(), key=lambda i: i.filename)
            seen: set[str] = set()
            for info in infos:
                if info.filename in seen:
                    continue
                seen.add(info.filename)
                if info.filename.startswith("META-INF/") and info.filename.endswith((".SF", ".DSA", ".RSA", ".EC")):
                    continue
                data = replacements.get(info.filename, zin.read(info.filename))
                zi = zipfile.ZipInfo(filename=info.filename, date_time=ZIP_DT)
                if info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar"):
                    zi.compress_type = zipfile.ZIP_STORED
                else:
                    zi.compress_type = info.compress_type
                zi.external_attr = info.external_attr
                zout.writestr(zi, data)

        shutil.move(str(stage_zip), str(target_out))
        print(
            f"[patched] {target_out} ({target_out.stat().st_size:,} B) "
            f"entries={len(replacements)} sha256={sha256_file(target_out)}"
        )
        return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Patch ArsNouveau-Suite-26.4.jar PerBoneRender offsets and ShockedEffect ItemAccess.forStack."
    )
    parser.add_argument("jar", type=pathlib.Path, help="Input ArsNouveau-Suite-26.4.jar")
    parser.add_argument("--output", "-o", type=pathlib.Path, default=None, help="Output JAR path (defaults to in-place)")
    parser.add_argument("--check", action="store_true", help="Exit 0 if already patched, 1 if unpatched, 2 on precondition fail")
    parser.add_argument("--asm-dir", type=pathlib.Path, default=None, help="Directory containing OW2 ASM 9.x jars")
    args = parser.parse_args()

    try:
        asm_jars = find_asm_jars(args.asm_dir)
    except FileNotFoundError as exc:
        sys.stderr.write(f"PRECOND_FAIL: {exc}\n")
        return 2

    return process_jar(args.jar, args.output, args.check, asm_jars)


if __name__ == "__main__":
    raise SystemExit(main())
