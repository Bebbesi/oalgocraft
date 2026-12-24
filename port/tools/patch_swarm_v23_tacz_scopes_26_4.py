#!/usr/bin/env python3
"""Deterministic OW2 ASM 9.x patcher fixing TACZ magnified & reflex scopes on MC 26.4 Vulkan (#3346).

Root cause:
- On NeoForge 26.4.0.32-beta, `oalgocraft-core`'s `ConfigureMainRenderTargetEventMixin` suppresses
  `enableStencil()` because vanilla `RenderPassLayouts` hardcode `D32_FLOAT`, so
  `TaczRenderTypes.oalgo$isStencilEnabled()` returns `false` and `TaczRenderTypes.stencilTest(...)`
  returns `null` (no hardware stencil clipping).
- Without stencil clipping:
  1. Hip-fire / ADS transition (`scope2.png`): `BedrockAttachmentModel.renderScope/renderBoth`
     renders `divisionNodePaths` (the large black scope mask with circular cutout + crosshair)
     unclipped in 3D space right in front of the gun.
  2. Full ADS (`scope1.png`): `scopeBodyPath` (opaque dark blue-grey 3D lens/tube) and
     `ocularRingPath` draw directly over the center of the scope cutout, blocking the reticle.
  3. Red Dot / Holo / Reflex (`renderSight` -> `renderDivisionOnly`): `stencilEqual(..., false)`
     disables depth test (`CompareOp.ALWAYS_PASS`), letting reticles bleed through the gun body.

Fix (non-stencil Vulkan fallback, 100% no-op if stencil is ever enabled):
1. `TaczRenderTypes`: expose `oalgo$isStencilEnabled()Z` as `public static`.
2. `BedrockAttachmentModel`:
   - Add `oalgo$isFullAdsFirstPerson(ItemDisplayContext)` returning `true` iff first-person and
     `IClientPlayerGunOperator.getClientAimingProgress(partialTick) >= 0.85f`.
   - In `renderScope` and `renderBoth`, when `!TaczRenderTypes.oalgo$isStencilEnabled()`:
     - Full ADS (`>= 0.85f`): render ONLY `renderOcularAndDivision(...)` (clean black scope mask
       + transparent circular aperture + reticle; hides opaque 3D lens & housing).
     - Hip-fire / transition (`< 0.85f`) / third-person / GUI: render `ocularRingPath`,
       `scopeBodyPath`, and `super.render(...)` ONLY (skips `divisionNodePaths` so zero floating
       black square).
   - In `renderDivisionOnly` (Red Dot / Holo / Reflex): pass `!TaczRenderTypes.oalgo$isStencilEnabled()`
     as `depthTest` to `TaczRenderTypes.stencilEqual(...)` so reticles depth-test cleanly when
     stencil is unavailable.

OW2 ASM 9.x (`ClassReader.accept(cn, 0)` + `ClassWriter.COMPUTE_MAXS` + explicit `F_FULL`
`FrameNode`s). Preserves `ZIP_STORED` on nested `META-INF/jarjar/*.jar`.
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

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v4\tacz-neoforge-26.4-1.2.0-hotfix2.jar")
RENDER_TYPES_CLASS = "com/tacz/guns/client/renderer/TaczRenderTypes.class"
ATTACH_MODEL_CLASS = "com/tacz/guns/client/model/BedrockAttachmentModel.class"
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)

JAVA_HELPER = r"""
import java.nio.file.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;

public class PatchTaczScopes {
    private static final String RT_OWNER = "com/tacz/guns/client/renderer/TaczRenderTypes";
    private static final String MODEL_OWNER = "com/tacz/guns/client/model/BedrockAttachmentModel";
    private static final String SUPER_OWNER = "com/tacz/guns/client/model/BedrockAnimatedModel";
    private static final String HELPER_OWNER = "com/tacz/guns/util/RenderHelper";
    private static final String CTX = "net/minecraft/world/item/ItemDisplayContext";
    private static final String POSE = "com/mojang/blaze3d/vertex/PoseStack";
    private static final String RTYPE = "net/minecraft/client/renderer/rendertype/RenderType";
    private static final String MBS = "com/github/mcmodderanchor/simplebedrockmodel/v1/client/renderer/MultiBufferSource";
    private static final String RENDER_ENTRY_DESC =
        "(Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/item/ItemStack;L" + POSE + ";L" + CTX + ";L" + RTYPE + ";IIFL" + MBS + ";)V";
    private static final String RENDER_DESC =
        "(L" + POSE + ";L" + CTX + ";L" + RTYPE + ";IIL" + MBS + ";)V";
    private static final String TEMP_PART_DESC =
        "(L" + POSE + ";L" + CTX + ";L" + RTYPE + ";IILjava/util/List;L" + MBS + ";)V";
    private static final String OCULAR_DIV_DESC =
        "(L" + POSE + ";L" + CTX + ";L" + RTYPE + ";IIZL" + MBS + ";)V";
    private static final String STENCIL_EQ_DESC =
        "(Lnet/minecraft/resources/Identifier;IZ)L" + RTYPE + ";";
    private static final String ADS_HELPER_NAME = "oalgo$isFullAdsFirstPerson";
    private static final String ADS_HELPER_DESC = "(L" + CTX + ";)Z";

    private static void verifyClass(byte[] bytes) throws Exception {
        ClassNode cn = new ClassNode();
        new ClassReader(bytes).accept(cn, 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : cn.methods) {
            analyzer.analyze(cn.name, mn);
        }
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) return mn;
        }
        return null;
    }

    private static boolean isRenderTypesPatched(ClassNode cn) {
        MethodNode mn = findMethod(cn, "oalgo$isStencilEnabled", "()Z");
        return mn != null && (mn.access & Opcodes.ACC_PUBLIC) != 0;
    }

    private static boolean isModelPatched(ClassNode cn) {
        if (findMethod(cn, ADS_HELPER_NAME, ADS_HELPER_DESC) == null) return false;
        for (String mname : new String[]{"renderScope", "renderBoth"}) {
            MethodNode mn = findMethod(cn, mname, RENDER_DESC);
            if (mn == null) return false;
            boolean hasAds = false;
            boolean hasDivOnly = false;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode m && MODEL_OWNER.equals(m.owner)) {
                    if (ADS_HELPER_NAME.equals(m.name)) hasAds = true;
                    if ("renderDivisionOnly".equals(m.name) && RENDER_DESC.equals(m.desc)) hasDivOnly = true;
                }
            }
            if (!hasAds || !hasDivOnly) return false;
        }
        MethodNode divOnly = findMethod(cn, "renderDivisionOnly", RENDER_DESC);
        if (divOnly == null) return false;
        boolean divPatched = false;
        for (AbstractInsnNode n = divOnly.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && RT_OWNER.equals(m.owner) && "oalgo$isStencilEnabled".equals(m.name)) {
                divPatched = true;
                break;
            }
        }
        MethodNode entryRender = findMethod(cn, "render", RENDER_ENTRY_DESC);
        if (entryRender == null) return false;
        boolean entryPatched = false;
        for (AbstractInsnNode n = entryRender.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && MODEL_OWNER.equals(m.owner) && ADS_HELPER_NAME.equals(m.name)) {
                entryPatched = true;
                break;
            }
        }
        return divPatched && entryPatched;
    }

    private static MethodNode buildAdsHelper() {
        MethodNode mn = new MethodNode(
            Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
            ADS_HELPER_NAME,
            ADS_HELPER_DESC,
            null,
            null
        );
        InsnList il = mn.instructions;
        LabelNode retFalse = new LabelNode();
        LabelNode retTrue = new LabelNode();

        // if (ctx == null || !ctx.firstPerson()) return false;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new JumpInsnNode(Opcodes.IFNULL, retFalse));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, CTX, "firstPerson", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, retFalse));

        // Minecraft mc = Minecraft.getInstance();
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/client/Minecraft", "getInstance",
            "()Lnet/minecraft/client/Minecraft;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, retFalse));

        // LocalPlayer player = mc.player;
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/Minecraft", "player",
            "Lnet/minecraft/client/player/LocalPlayer;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new JumpInsnNode(Opcodes.IFNULL, retFalse));

        // float p = IClientPlayerGunOperator.fromLocalPlayer(player)
        //     .getClientAimingProgress(mc.getDeltaTracker().getGameTimeDeltaPartialTick(false));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC,
            "com/tacz/guns/api/client/gameplay/IClientPlayerGunOperator",
            "fromLocalPlayer",
            "(Lnet/minecraft/client/player/LocalPlayer;)Lcom/tacz/guns/api/client/gameplay/IClientPlayerGunOperator;",
            true));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/Minecraft", "getDeltaTracker",
            "()Lnet/minecraft/client/DeltaTracker;", false));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/client/DeltaTracker",
            "getGameTimeDeltaPartialTick", "(Z)F", true));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE,
            "com/tacz/guns/api/client/gameplay/IClientPlayerGunOperator",
            "getClientAimingProgress", "(F)F", true));
        il.add(new LdcInsnNode(Float.valueOf(0.85f)));
        il.add(new InsnNode(Opcodes.FCMPL));
        il.add(new JumpInsnNode(Opcodes.IFGE, retTrue));

        il.add(retFalse);
        il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{CTX}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new InsnNode(Opcodes.IRETURN));

        il.add(retTrue);
        il.add(new FrameNode(Opcodes.F_FULL, 1, new Object[]{CTX}, 0, new Object[]{}));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IRETURN));

        return mn;
    }

    private static void patchScopeMethod(MethodNode mn) {
        AbstractInsnNode anchor = null;
        MethodInsnNode v1Call = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m
                    && HELPER_OWNER.equals(m.owner)
                    && "enableItemEntityStencilTest".equals(m.name)
                    && "()V".equals(m.desc)) {
                anchor = n;
                break;
            }
            if (n instanceof MethodInsnNode m
                    && MODEL_OWNER.equals(m.owner)
                    && "renderOcularAndDivision".equals(m.name)
                    && OCULAR_DIV_DESC.equals(m.desc)) {
                v1Call = m;
            }
        }
        if (anchor == null) {
            throw new IllegalStateException("Missing enableItemEntityStencilTest anchor in " + mn.name);
        }

        // Upgrade path from v1 (which called renderOcularAndDivision before enableItemEntityStencilTest):
        // remove the extra boolean arg (ICONST_0 / ICONST_1) before ALOAD 6 and switch to renderDivisionOnly.
        if (v1Call != null) {
            AbstractInsnNode prev1 = v1Call.getPrevious(); // ALOAD 6
            AbstractInsnNode prev2 = prev1 != null ? prev1.getPrevious() : null; // ICONST_0 / ICONST_1
            if (!(prev1 instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 6)
                    || prev2 == null
                    || (prev2.getOpcode() != Opcodes.ICONST_0 && prev2.getOpcode() != Opcodes.ICONST_1)) {
                throw new IllegalStateException("Unexpected v1 pattern in " + mn.name);
            }
            mn.instructions.remove(prev2);
            v1Call.name = "renderDivisionOnly";
            v1Call.desc = RENDER_DESC;
            return;
        }

        Object[] baseLocals = new Object[]{
            MODEL_OWNER, POSE, CTX, RTYPE, Opcodes.INTEGER, Opcodes.INTEGER, MBS
        };

        LabelNode hipFire = new LabelNode();
        LabelNode afterRing = new LabelNode();
        LabelNode afterBody = new LabelNode();
        LabelNode stencilPath = new LabelNode();

        InsnList ins = new InsnList();
        // if (TaczRenderTypes.oalgo$isStencilEnabled()) goto stencilPath;
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, RT_OWNER, "oalgo$isStencilEnabled", "()Z", false));
        ins.add(new JumpInsnNode(Opcodes.IFNE, stencilPath));

        // if (!oalgo$isFullAdsFirstPerson(ctx)) goto hipFire;
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MODEL_OWNER, ADS_HELPER_NAME, ADS_HELPER_DESC, false));
        ins.add(new JumpInsnNode(Opcodes.IFEQ, hipFire));

        // Full ADS non-stencil: render ONLY divisionNodePaths (skips opaque ocularNode, lens & housing)
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 4));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 5));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 6));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MODEL_OWNER, "renderDivisionOnly", RENDER_DESC, false));
        ins.add(new InsnNode(Opcodes.RETURN));

        // Hip-fire / transition / third-person / GUI non-stencil: render 3D housing + body, skip division
        ins.add(hipFire);
        ins.add(new FrameNode(Opcodes.F_FULL, baseLocals.length, baseLocals, 0, new Object[]{}));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new FieldInsnNode(Opcodes.GETFIELD, MODEL_OWNER, "ocularRingPath", "Ljava/util/List;"));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, afterRing));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 4));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 5));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new FieldInsnNode(Opcodes.GETFIELD, MODEL_OWNER, "ocularRingPath", "Ljava/util/List;"));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 6));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MODEL_OWNER, "renderTempPart", TEMP_PART_DESC, false));

        ins.add(afterRing);
        ins.add(new FrameNode(Opcodes.F_FULL, baseLocals.length, baseLocals, 0, new Object[]{}));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new FieldInsnNode(Opcodes.GETFIELD, MODEL_OWNER, "scopeBodyPath", "Ljava/util/List;"));
        ins.add(new JumpInsnNode(Opcodes.IFNULL, afterBody));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 4));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 5));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new FieldInsnNode(Opcodes.GETFIELD, MODEL_OWNER, "scopeBodyPath", "Ljava/util/List;"));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 6));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MODEL_OWNER, "renderTempPart", TEMP_PART_DESC, false));

        ins.add(afterBody);
        ins.add(new FrameNode(Opcodes.F_FULL, baseLocals.length, baseLocals, 0, new Object[]{}));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 4));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 5));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 6));
        ins.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, SUPER_OWNER, "render", RENDER_DESC, false));
        ins.add(new InsnNode(Opcodes.RETURN));

        ins.add(stencilPath);
        ins.add(new FrameNode(Opcodes.F_FULL, baseLocals.length, baseLocals, 0, new Object[]{}));

        mn.instructions.insertBefore(anchor, ins);
    }

    private static void patchEntryRender(MethodNode mn) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m && MODEL_OWNER.equals(m.owner) && ADS_HELPER_NAME.equals(m.name)) {
                return;
            }
        }
        // Anchor: right after `this.attachmentItem = attachment;` (before `ctx.firstPerson()`).
        AbstractInsnNode anchor = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode f
                    && f.getOpcode() == Opcodes.PUTFIELD
                    && MODEL_OWNER.equals(f.owner)
                    && "attachmentItem".equals(f.name)) {
                anchor = n;
                break;
            }
        }
        if (anchor == null) {
            throw new IllegalStateException("Missing attachmentItem PUTFIELD anchor in render");
        }

        LabelNode cont = new LabelNode();
        Object[] locals = new Object[]{
            MODEL_OWNER,
            "net/minecraft/world/item/ItemStack",
            "net/minecraft/world/item/ItemStack",
            POSE,
            CTX,
            RTYPE,
            Opcodes.INTEGER,
            Opcodes.INTEGER,
            Opcodes.FLOAT,
            MBS
        };
        InsnList ins = new InsnList();
        // if (!this.isScope) goto cont;
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new FieldInsnNode(Opcodes.GETFIELD, MODEL_OWNER, "isScope", "Z"));
        ins.add(new JumpInsnNode(Opcodes.IFEQ, cont));
        // if (TaczRenderTypes.oalgo$isStencilEnabled()) goto cont;
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, RT_OWNER, "oalgo$isStencilEnabled", "()Z", false));
        ins.add(new JumpInsnNode(Opcodes.IFNE, cont));
        // if (!oalgo$isFullAdsFirstPerson(ctx)) goto cont;
        ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ins.add(new MethodInsnNode(Opcodes.INVOKESTATIC, MODEL_OWNER, ADS_HELPER_NAME, ADS_HELPER_DESC, false));
        ins.add(new JumpInsnNode(Opcodes.IFEQ, cont));
        // Full ADS non-stencil: render ONLY divisionNodePaths and return BEFORE line 241 super.render(...)!
        ins.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 5));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 6));
        ins.add(new VarInsnNode(Opcodes.ILOAD, 7));
        ins.add(new VarInsnNode(Opcodes.ALOAD, 9));
        ins.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, MODEL_OWNER, "renderDivisionOnly", RENDER_DESC, false));
        ins.add(new InsnNode(Opcodes.RETURN));
        ins.add(cont);
        ins.add(new FrameNode(Opcodes.F_FULL, locals.length, locals, 0, new Object[]{}));

        mn.instructions.insert(anchor, ins);
    }

    private static void patchDivisionOnly(MethodNode mn) {
        int patched = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode m
                    && RT_OWNER.equals(m.owner)
                    && "stencilEqual".equals(m.name)
                    && STENCIL_EQ_DESC.equals(m.desc)) {
                AbstractInsnNode prev = n.getPrevious();
                if (prev != null && prev.getOpcode() == Opcodes.ICONST_0) {
                    InsnList rep = new InsnList();
                    rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, RT_OWNER, "oalgo$isStencilEnabled", "()Z", false));
                    rep.add(new InsnNode(Opcodes.ICONST_1));
                    rep.add(new InsnNode(Opcodes.IXOR));
                    mn.instructions.insertBefore(prev, rep);
                    mn.instructions.remove(prev);
                    patched++;
                }
            }
        }
        if (patched != 1) {
            throw new IllegalStateException("Expected 1 stencilEqual(ICONST_0) in renderDivisionOnly, got " + patched);
        }
    }

    public static void main(String[] args) throws Exception {
        if (args.length < 3) {
            System.err.println("Usage: PatchTaczScopes <check|apply> <rt.class> <model.class> [rtOut.class modelOut.class]");
            System.exit(2);
        }
        String mode = args[0];
        byte[] rtBytes = Files.readAllBytes(Path.of(args[1]));
        byte[] modelBytes = Files.readAllBytes(Path.of(args[2]));

        ClassNode rtCn = new ClassNode();
        new ClassReader(rtBytes).accept(rtCn, 0);
        ClassNode modelCn = new ClassNode();
        new ClassReader(modelBytes).accept(modelCn, 0);

        if (!RT_OWNER.equals(rtCn.name) || !MODEL_OWNER.equals(modelCn.name)) {
            System.err.println("Unexpected classes: " + rtCn.name + ", " + modelCn.name);
            System.exit(2);
        }

        boolean rtDone = isRenderTypesPatched(rtCn);
        boolean modelDone = isModelPatched(modelCn);
        if ("check".equals(mode)) {
            System.out.println("CHECK rt=" + rtDone + " model=" + modelDone);
            System.exit((rtDone && modelDone) ? 0 : 1);
        }

        if (!rtDone) {
            MethodNode st = findMethod(rtCn, "oalgo$isStencilEnabled", "()Z");
            if (st == null) {
                throw new IllegalStateException("Missing oalgo$isStencilEnabled in TaczRenderTypes");
            }
            st.access = (st.access & ~Opcodes.ACC_PRIVATE) | Opcodes.ACC_PUBLIC;
        }
        if (!modelDone) {
            if (findMethod(modelCn, ADS_HELPER_NAME, ADS_HELPER_DESC) == null) {
                modelCn.methods.add(buildAdsHelper());
            }
            MethodNode rScope = findMethod(modelCn, "renderScope", RENDER_DESC);
            MethodNode rBoth = findMethod(modelCn, "renderBoth", RENDER_DESC);
            MethodNode rDiv = findMethod(modelCn, "renderDivisionOnly", RENDER_DESC);
            MethodNode rEntry = findMethod(modelCn, "render", RENDER_ENTRY_DESC);
            if (rScope == null || rBoth == null || rDiv == null || rEntry == null) {
                throw new IllegalStateException("Missing scope render methods in BedrockAttachmentModel");
            }
            boolean scopeDone = false;
            for (AbstractInsnNode n = rScope.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode m && MODEL_OWNER.equals(m.owner) && "renderDivisionOnly".equals(m.name)) {
                    scopeDone = true;
                    break;
                }
            }
            if (!scopeDone) {
                patchScopeMethod(rScope);
            }
            boolean bothDone = false;
            for (AbstractInsnNode n = rBoth.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode m && MODEL_OWNER.equals(m.owner) && "renderDivisionOnly".equals(m.name)) {
                    bothDone = true;
                    break;
                }
            }
            if (!bothDone) {
                patchScopeMethod(rBoth);
            }
            patchEntryRender(rEntry);
            boolean divAlreadyPatched = false;
            for (AbstractInsnNode n = rDiv.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof MethodInsnNode m && RT_OWNER.equals(m.owner) && "oalgo$isStencilEnabled".equals(m.name)) {
                    divAlreadyPatched = true;
                    break;
                }
            }
            if (!divAlreadyPatched) {
                patchDivisionOnly(rDiv);
            }
        }

        ClassWriter rtCw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        rtCn.accept(rtCw);
        byte[] rtOut = rtCw.toByteArray();
        verifyClass(rtOut);

        ClassWriter modelCw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        modelCn.accept(modelCw);
        byte[] modelOut = modelCw.toByteArray();
        verifyClass(modelOut);

        Files.write(Path.of(args[3]), rtOut);
        Files.write(Path.of(args[4]), modelOut);
        System.out.println("APPLIED rt_len=" + rtOut.length + " model_len=" + modelOut.length);
    }
}
"""


def find_asm_jars() -> list[Path]:
    candidates: list[Path] = []
    gradle_home = Path(os.environ.get("GRADLE_USER_HOME", Path.home() / ".gradle"))
    for root in [Path(r"C:\oalgocraft\_build"), gradle_home / "caches"]:
        if not root.exists():
            continue
        for pat in ("asm-9.*.jar", "asm-tree-9.*.jar", "asm-analysis-9.*.jar", "asm-util-9.*.jar"):
            for p in root.rglob(pat):
                if "sources" not in p.name and "javadoc" not in p.name:
                    candidates.append(p)
    by_prefix: dict[str, Path] = {}
    for p in sorted(candidates):
        prefix = p.name.rsplit("-", 1)[0]
        by_prefix[prefix] = p
    required = ["asm", "asm-tree", "asm-analysis"]
    missing = [r for r in required if r not in by_prefix]
    if missing:
        raise FileNotFoundError(f"Missing OW2 ASM 9.x jars: {missing}")
    return [by_prefix[r] for r in required]


def compile_helper(tmp_dir: Path, asm_jars: list[Path]) -> str:
    src = tmp_dir / "PatchTaczScopes.java"
    src.write_text(JAVA_HELPER, encoding="utf-8")
    cp = os.pathsep.join(str(p) for p in asm_jars)
    res = subprocess.run(["javac", "-cp", cp, str(src)], capture_output=True)
    if res.returncode != 0:
        raise RuntimeError(res.stderr.decode("utf-8", "replace"))
    return cp + os.pathsep + str(tmp_dir)


def run_helper(cp: str, mode: str, rt_in: Path, model_in: Path, rt_out: Path | None = None, model_out: Path | None = None) -> subprocess.CompletedProcess[bytes]:
    cmd = ["java", "-cp", cp, "PatchTaczScopes", mode, str(rt_in), str(model_in)]
    if rt_out and model_out:
        cmd.extend([str(rt_out), str(model_out)])
    return subprocess.run(cmd, capture_output=True)


def rewrite_jar(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp_jar = jar_path.with_suffix(".jar.tmp")
    with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_jar, "w") as zout:
        for info in zin.infolist():
            new_info = zipfile.ZipInfo(info.filename, date_time=FIXED_ZIP_TIME)
            new_info.external_attr = info.external_attr
            if info.filename in replacements:
                new_info.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(new_info, replacements[info.filename])
            else:
                new_info.compress_type = info.compress_type
                zout.writestr(new_info, zin.read(info.filename))
    os.replace(tmp_jar, jar_path)


def check_jar(jar_path: Path, cp: str, tmp_dir: Path) -> bool:
    with zipfile.ZipFile(jar_path, "r") as zf:
        rt_p = tmp_dir / "rt_chk.class"
        m_p = tmp_dir / "m_chk.class"
        rt_p.write_bytes(zf.read(RENDER_TYPES_CLASS))
        m_p.write_bytes(zf.read(ATTACH_MODEL_CLASS))
    res = run_helper(cp, "check", rt_p, m_p)
    return res.returncode == 0


def apply_jar(jar_path: Path, cp: str, tmp_dir: Path) -> bool:
    if check_jar(jar_path, cp, tmp_dir):
        return False
    with zipfile.ZipFile(jar_path, "r") as zf:
        rt_in = tmp_dir / "rt_in.class"
        m_in = tmp_dir / "m_in.class"
        rt_in.write_bytes(zf.read(RENDER_TYPES_CLASS))
        m_in.write_bytes(zf.read(ATTACH_MODEL_CLASS))
    rt_out = tmp_dir / "rt_out.class"
    m_out = tmp_dir / "m_out.class"
    res = run_helper(cp, "apply", rt_in, m_in, rt_out, m_out)
    if res.returncode != 0:
        raise RuntimeError(res.stderr.decode("utf-8", "replace") + res.stdout.decode("utf-8", "replace"))
    rewrite_jar(jar_path, {
        RENDER_TYPES_CLASS: rt_out.read_bytes(),
        ATTACH_MODEL_CLASS: m_out.read_bytes(),
    })
    return True


def sha256_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def self_test(jar_path: Path, cp: str) -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        a = tmp / "a.jar"
        b = tmp / "b.jar"
        shutil.copy2(jar_path, a)
        shutil.copy2(jar_path, b)

        apply_jar(a, cp, tmp)
        sha_a1 = sha256_file(a)
        changed_second = apply_jar(a, cp, tmp)
        sha_a2 = sha256_file(a)
        idem = (not changed_second) and (sha_a1 == sha_a2) and check_jar(a, cp, tmp)

        apply_jar(b, cp, tmp)
        sha_b = sha256_file(b)
        det = (sha_a1 == sha_b)

        with zipfile.ZipFile(a, "r") as zf:
            tz = zf.testzip()

        # Negative test: corrupt class rejected
        bad_cls = tmp / "bad.class"
        bad_cls.write_bytes(b"not a class")
        neg = run_helper(cp, "check", bad_cls, bad_cls).returncode != 0

        print(f"SELF_TEST IDEM={idem} DET={det} NEG={neg} testzip={tz} sha256={sha_a1}")
        if not (idem and det and neg and tz is None):
            sys.exit(1)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    args = ap.parse_args()

    asm_jars = find_asm_jars()
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        cp = compile_helper(tmp, asm_jars)
        if args.self_test:
            self_test(args.jar, cp)
            return 0
        if args.check:
            ok = check_jar(args.jar, cp, tmp)
            print(f"CHECK={'PATCHED' if ok else 'UNPATCHED'} jar={args.jar}")
            return 0 if ok else 1
        changed = apply_jar(args.jar, cp, tmp)
        print(f"APPLY changed={changed} sha256={sha256_file(args.jar)}")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
