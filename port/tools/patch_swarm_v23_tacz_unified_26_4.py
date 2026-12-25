#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x unified patcher for TaCZ MC 26.4 (Track 5).

Target canonical JAR:
  C:\\oalgocraft\\_build\\merged-suites-v4\\tacz-neoforge-26.4-1.2.0-hotfix2.jar

Fixes applied (26 classes + 1 scope geo JSON + 2 lang JSONs; built on top of PR #638 Reverse-Z Depth-Portal):
  1. TaczRenderTypes:
     - LASER_BEAM_PIPELINE: DepthStencilState.writeDepth=false (stops depth holes in smoke/reticles).
     - Static OALGO_PIPELINE_CACHE (ConcurrentHashMap) keyed by render state (NOT texture Identifier)
       for stencilGunBody, stencilOcularWrite, stencilEqual, oalgo$depthOcularWrite, and
       oalgo$depthClippedDivision -> eliminates unbounded per-texture vkCreateGraphicsPipelines /
       IrisPipelines.registerPipeline leak!
     - oalgo$depthClippedDivision: ColorTargetState.DEFAULT (keeps division mask in opaque pass
       so Reverse-Z LESS_THAN surround plates cannot overpaint the gun body/scope).
     - lambda$stencilOcularWrite$0: CompareOp.GREATER_THAN; lambda$stencilGunBody$0: writeMask 255.
  2. BedrockGunModel:
     - Reset this.renderMount = false at top of render(...) (stops show_mount leaking onto optics).
     - Use ClientRegistryAccess.registries() instead of unguarded Minecraft.level.registryAccess().
     - Only swap gunRenderType to stencilGunBody when TaczRenderTypes.oalgo$isStencilEnabled().
  3. BedrockAttachmentModel:
     - In oalgo$renderBothDepthPortal: draw piggyback sight pair (!isScopeOcular) FIRST and main
       scope pair (isScopeOcular) SECOND so piggyback div[0] cannot bleed into main scope lens.
     - Gate oalgo$depthOcularWrite / oalgo$depthClippedDivision in oalgo$renderScopeDepthPortal
       and oalgo$renderBothDepthPortal behind oalgo$isScopeAds(displayContext) (firstPerson &&
       aimingProgress >= 0.7f) so hipfire/world/GUI keep lit guns, brown arms, and reflective lenses.
  4. scope_aug_default_geo.json:
     - Shift ocular cube origins Z from 3.75 -> 3.77 (inside ocular_ring [3.75, 4.0]) to eliminate
       exact coplanar Z-tie with scope_body (z_max=3.75).
  5. FirstPersonRenderGunEvent:
     - applyJumpingSway: guard partialTicks > 1e-4f (fixes 0/0 = NaN gun disappear bug!).
     - applyFirstPersonPositioningTransform: reset currentViewIndex=-1, oldViewIndex=0, and stop
       old SWITCH_VIEW_DYNAMICS when gunId or scopeId changes.
  6. SecondOrderDynamics:
     - update(float): ignore non-finite targets (prevents NaN poisoning of sway springs).
  7. DisplayGunMeshGroup:
     - tryRender(...): return false immediately so display cases/pegboards fall back instead of
       rendering 100% invisible (SBM WorldMeshRenderer has no GPU draw backend).
  8. GunItemRendererWrapper:
     - lambda$renderFirstPerson$0: wrap pushPose()..popPose() in try/finally restoring
       setRenderHand, popPose, cleanAnimationTransform, MuzzleFlashRender.isSelf, ShellRender.isSelf.
  9. GunSmithTableItemRenderer:
     - lambda$renderByItem$1: wrap missing-index fallback in pushPose()/try-finally popPose().
 10. GunPropertyDiagrams:
     - lambda$draw$0: 0x00CCCCCC -> 0xFFCCCCCC (fixes invisible modifier text in lambda$draw$2).
 11. ClientGunTooltip:
     - getText: fix XP% integer division & /0 (float division guarded on total <= 0).
 12. CreativeModeInventoryScreenMixin:
     - tacz$scrollPackFilters: restore scroll forwarding to tacz$packFilters.mouseScrolled(...).
 13. GunSmithTableMenu:
     - lambda$doCraft$0: subtract already-reserved recordCount.getOrDefault(slot, 0) from available
       stack count and accumulate reserved count (fixes overlapping ingredient under-charge).
 14. AmmoBoxItem:
     - lambda$overrideStackedOnOther$1: early return if needCount <= 0.
     - overrideStackedOnOther: play insert sound only if ammo count actually increased.
 15. C2S Packet slot bounds guards (ClientMessageRefitGun, ClientMessageUnloadAttachment,
     ClientMessageInstallVirtualAttachment, ClientMessageLaserColor,
     ClientMessageSetAttachmentVariant) + isServerbound()/player!=null in ClientMessageLaserColor.
 16. PlayerRespawnEvent: null-guard api.getGunIndex() before both .getGunData() calls.
 17. LivingEntityAim: guard aimTime <= 0.0f before fdiv; zero data.sprintTimeS on off-gun returns.
 18. LocalPlayerAim: return 1.0f when aimTime <= 0.0f (prevents NaN ADS latch).
 19. EntityUtil: findEntitiesOnPath uses isPassengerOfSameVehicle(owner) instead of getVehicle().
 20. SoundPlayManager: guard entity != null before entity.getId() in Identifier playClientSound.
 21. CameraSetupEvent: clamp recoil pitch to [-90.0f, 90.0f] via Math.clamp.
 22. GunSoundAngerEvent: check resolved SilenceModifier value (useSilenceSound || addend < 0 ||
     percent < 0 || multiplier < 1) instead of bare containsKey().
 23. GunItemDataAccessor: getAttachmentTag checks DataComponents.CUSTOM_DATA.toString()
     ("minecraft:custom_data") and falls back to bare "custom_data" so SNBT/components without
     an explicit namespace prefix still resolve scope views and zoom magnification.
 24. tacz_default_gun lang (en_us.json & it_it.json): add missing keys
     "tacz.attachment.laser_peq15" ("PEQ-15") and "tacz.attachment.sight_p90.name" ("P90 Ring Sight").

OW2 ASM 9.x (`ClassReader.EXPAND_FRAMES` + `ClassWriter.COMPUTE_MAXS` + explicit `F_NEW`
`FrameNode`s + `CheckClassAdapter` + `BasicVerifier`). Preserves `ZIP_STORED` on nested `.jar`s.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v4\tacz-neoforge-26.4-1.2.0-hotfix2.jar")
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)
AUG_GEO_ENTRY = "assets/tacz/custom/tacz_default_gun/assets/tacz/geo_models/attachment/scope_aug_default_geo.json"
LANG_ENTRIES = [
    ("lang_en", "assets/tacz/custom/tacz_default_gun/assets/tacz/lang/en_us.json"),
    ("lang_it", "assets/tacz/custom/tacz_default_gun/assets/tacz/lang/it_it.json"),
]
LANG_ADDITIONS = {
    "tacz.attachment.laser_peq15": "PEQ-15",
    "tacz.attachment.sight_p90.name": "P90 Ring Sight",
}

TARGET_CLASSES = [
    ("rt", "com/tacz/guns/client/renderer/TaczRenderTypes.class"),
    ("gun_model", "com/tacz/guns/client/model/BedrockGunModel.class"),
    ("att_model", "com/tacz/guns/client/model/BedrockAttachmentModel.class"),
    ("fp_event", "com/tacz/guns/client/event/FirstPersonRenderGunEvent.class"),
    ("sod", "com/tacz/guns/util/math/SecondOrderDynamics.class"),
    ("display_vbo", "com/tacz/guns/client/renderer/block/DisplayGunMeshGroup.class"),
    ("gun_wrap", "com/tacz/guns/client/renderer/item/GunItemRendererWrapper.class"),
    ("gst_item", "com/tacz/guns/client/renderer/item/GunSmithTableItemRenderer.class"),
    ("prop_diag", "com/tacz/guns/client/gui/components/refit/GunPropertyDiagrams.class"),
    ("tooltip", "com/tacz/guns/client/tooltip/ClientGunTooltip.class"),
    ("creative", "com/tacz/guns/mixin/client/CreativeModeInventoryScreenMixin.class"),
    ("gst_menu", "com/tacz/guns/inventory/GunSmithTableMenu.class"),
    ("ammo_box", "com/tacz/guns/item/AmmoBoxItem.class"),
    ("pkt_refit", "com/tacz/guns/network/message/ClientMessageRefitGun.class"),
    ("pkt_unload", "com/tacz/guns/network/message/ClientMessageUnloadAttachment.class"),
    ("pkt_virtual", "com/tacz/guns/network/message/ClientMessageInstallVirtualAttachment.class"),
    ("pkt_laser", "com/tacz/guns/network/message/ClientMessageLaserColor.class"),
    ("pkt_variant", "com/tacz/guns/network/message/ClientMessageSetAttachmentVariant.class"),
    ("respawn", "com/tacz/guns/event/PlayerRespawnEvent.class"),
    ("living_aim", "com/tacz/guns/entity/shooter/LivingEntityAim.class"),
    ("local_aim", "com/tacz/guns/client/gameplay/LocalPlayerAim.class"),
    ("entity_util", "com/tacz/guns/util/EntityUtil.class"),
    ("sound_mgr", "com/tacz/guns/client/sound/SoundPlayManager.class"),
    ("cam_event", "com/tacz/guns/client/event/CameraSetupEvent.class"),
    ("anger", "com/tacz/guns/event/GunSoundAngerEvent.class"),
    ("gida", "com/tacz/guns/api/item/nbt/GunItemDataAccessor.class"),
]

JAVA_HELPER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public class PatchTaczUnified {
    private static final String MARKER_DESC = "Z";
    private static final String RT = "com/tacz/guns/client/renderer/TaczRenderTypes";
    private static final String ID = "net/minecraft/resources/Identifier";
    private static final String RTYPE = "net/minecraft/client/renderer/rendertype/RenderType";
    private static final String RSETUP = "net/minecraft/client/renderer/rendertype/RenderSetup";
    private static final String RSETUP_B = "net/minecraft/client/renderer/rendertype/RenderSetup$RenderSetupBuilder";
    private static final String PIPE = "com/mojang/blaze3d/pipeline/RenderPipeline";
    private static final String PIPE_B = "com/mojang/blaze3d/pipeline/RenderPipeline$Builder";
    private static final String SNIP = "com/mojang/blaze3d/pipeline/RenderPipeline$Snippet";
    private static final String CTS = "com/mojang/renderpearl/api/pipeline/ColorTargetState";
    private static final String DSS = "com/mojang/renderpearl/api/pipeline/DepthStencilState";
    private static final String BF = "com/mojang/renderpearl/api/pipeline/BlendFunction";
    private static final String CMP = "com/mojang/renderpearl/api/pipeline/CompareOp";
    private static final String ST = "com/mojang/renderpearl/api/pipeline/StencilTest";
    private static final String STO = "com/mojang/renderpearl/api/pipeline/StencilTest$Op";

    public static void main(String[] args) throws Exception {
        if (args.length < 3) throw new IllegalArgumentException("usage: check|patch <kind> <in> [out]");
        String mode = args[0], kind = args[1];
        byte[] raw = Files.readAllBytes(Path.of(args[2]));
        ClassNode cn = readNode(raw);
        if ("check".equals(mode)) {
            boolean patched = isPatched(kind, cn);
            System.out.println(patched ? "PATCHED" : "UNPATCHED");
            return;
        }
        if (!"patch".equals(mode) || args.length < 4) throw new IllegalArgumentException("bad args");
        boolean changed = patch(kind, cn);
        if (!changed && !isPatched(kind, cn)) {
            throw new IllegalStateException("Patch did not apply for kind=" + kind);
        }
        byte[] out = writeAndVerify(cn);
        Files.write(Path.of(args[3]), out);
        System.out.println(changed ? "PATCHED" : "ALREADY_PATCHED");
    }

    private static ClassNode readNode(byte[] bytes) {
        ClassNode cn = new ClassNode(Opcodes.ASM9);
        new ClassReader(bytes).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    private static byte[] writeAndVerify(ClassNode cn) throws Exception {
        // CheckClassAdapter + BasicVerifier on every method before emitting
        StringWriter sw = new StringWriter();
        PrintWriter pw = new PrintWriter(sw);
        ClassWriter cwCheck = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(new CheckClassAdapter(cwCheck, false));
        byte[] intermediate = cwCheck.toByteArray();
        ClassNode checkNode = readNode(intermediate);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode mn : checkNode.methods) {
            if (mn.instructions.size() == 0) continue;
            try {
                analyzer.analyze(checkNode.name, mn);
            } catch (AnalyzerException e) {
                throw new IllegalStateException("BasicVerifier failed in " + checkNode.name + "." + mn.name + mn.desc + ": " + e.getMessage(), e);
            }
        }
        return intermediate;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (mn.name.equals(name) && (desc == null || mn.desc.equals(desc))) return mn;
        }
        return null;
    }

    private static boolean hasField(ClassNode cn, String name) {
        for (FieldNode fn : cn.fields) {
            if (fn.name.equals(name)) return true;
        }
        return false;
    }

    private static boolean isMethodInsn(AbstractInsnNode insn, int opcode, String owner, String name, String desc) {
        if (!(insn instanceof MethodInsnNode m)) return false;
        return (opcode == -1 || m.getOpcode() == opcode)
                && (owner == null || m.owner.equals(owner))
                && (name == null || m.name.equals(name))
                && (desc == null || m.desc.equals(desc));
    }

    private static boolean isFieldInsn(AbstractInsnNode insn, int opcode, String owner, String name, String desc) {
        if (!(insn instanceof FieldInsnNode f)) return false;
        return (opcode == -1 || f.getOpcode() == opcode)
                && (owner == null || f.owner.equals(owner))
                && (name == null || f.name.equals(name))
                && (desc == null || f.desc.equals(desc));
    }

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        n = n.getNext();
        while (n != null && (n.getType() == AbstractInsnNode.LINE || n.getType() == AbstractInsnNode.FRAME || n.getType() == AbstractInsnNode.LABEL)) {
            n = n.getNext();
        }
        return n;
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        n = n.getPrevious();
        while (n != null && (n.getType() == AbstractInsnNode.LINE || n.getType() == AbstractInsnNode.FRAME || n.getType() == AbstractInsnNode.LABEL)) {
            n = n.getPrevious();
        }
        return n;
    }

    private static FrameNode copyFrame(Object[] locals, Object[] stack) {
        return new FrameNode(Opcodes.F_NEW, locals.length, locals, stack.length, stack);
    }

    private static int countMethodInsns(MethodNode mn, String owner, String name) {
        int c = 0;
        for (AbstractInsnNode n : mn.instructions) {
            if (isMethodInsn(n, -1, owner, name, null)) c++;
        }
        return c;
    }

    private static boolean isPatched(String kind, ClassNode cn) {
        return switch (kind) {
            case "rt" -> hasField(cn, "OALGO_PIPELINE_CACHE") && isStencilEqualClean(cn) && isRenderTypesBlackoutClean(cn);
            case "gun_model" -> {
                MethodNode mn = findMethod(cn, "render", "(Lcom/mojang/blaze3d/vertex/PoseStack;Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/item/ItemDisplayContext;Lnet/minecraft/client/renderer/rendertype/RenderType;IIFFFFLcom/github/mcmodderanchor/simplebedrockmodel/v1/client/renderer/MultiBufferSource;)V");
                yield mn != null && countMethodInsns(mn, RT, "oalgo$isStencilEnabled") > 0;
            }
            case "att_model" -> hasMethod(cn, "oalgo$renderBothDepthPortal") && checkAttBothOrder(cn)
                    && hasMethod(cn, "oalgo$isScopeAds")
                    && methodCalls(cn, "oalgo$renderScopeDepthPortal", cn.name, "oalgo$isScopeAds")
                    && methodCalls(cn, "oalgo$renderBothDepthPortal", cn.name, "oalgo$isScopeAds")
                    && isScopeAdsFrameClean(cn, "oalgo$renderScopeDepthPortal")
                    && isScopeAdsFrameClean(cn, "oalgo$renderBothDepthPortal");
            case "fp_event" -> hasField(cn, "oalgo$lastGunId") && hasField(cn, "oalgo$lastScopeId");
            case "sod" -> {
                MethodNode mn = findMethod(cn, "update", "(F)F");
                yield mn != null && countMethodInsns(mn, "java/lang/Float", "isFinite") > 0;
            }
            case "display_vbo" -> {
                MethodNode mn = findMethod(cn, "tryRender", null);
                yield mn != null && mn.instructions.size() <= 8;
            }
            case "gun_wrap" -> {
                MethodNode mn = findMethod(cn, "lambda$renderFirstPerson$0", null);
                yield mn != null && !mn.tryCatchBlocks.isEmpty() && hasMethod(cn, "oalgo$cleanupFirstPerson") && isGunWrapFrameClean(mn);
            }
            case "gst_item" -> {
                MethodNode mn = findMethod(cn, "lambda$renderByItem$1", null);
                yield mn != null && countMethodInsns(mn, "com/mojang/blaze3d/vertex/PoseStack", "pushPose") > 0;
            }
            case "prop_diag" -> {
                MethodNode mn = findMethod(cn, "lambda$draw$0", null);
                yield mn != null && !containsIntLdc(mn, 13421772) && containsIntLdc(mn, -3355444);
            }
            case "tooltip" -> hasMethod(cn, "oalgo$xpPercent");
            case "creative" -> {
                MethodNode mn = findMethod(cn, "tacz$scrollPackFilters", null);
                yield mn != null && countMethodInsns(mn, "com/tacz/guns/client/gui/components/CreativePackFilters", "mouseScrolled") > 0;
            }
            case "gst_menu" -> hasMethod(cn, "oalgo$reserveSlot");
            case "ammo_box" -> hasMethod(cn, "oalgo$needsAmmo");
            case "pkt_refit", "pkt_unload", "pkt_virtual", "pkt_laser", "pkt_variant" -> hasMethod(cn, "oalgo$validSlot");
            case "respawn" -> hasMethod(cn, "oalgo$hasGunIndex");
            case "living_aim" -> hasMethod(cn, "oalgo$safeAimDelta") && hasMethod(cn, "oalgo$clearSprint");
            case "local_aim" -> hasMethod(cn, "oalgo$safeAlphaProgress");
            case "entity_util" -> {
                MethodNode mn = findMethod(cn, "findEntitiesOnPath", null);
                yield mn != null && countMethodInsns(mn, "net/minecraft/world/entity/Entity", "isPassengerOfSameVehicle") > 0;
            }
            case "sound_mgr" -> {
                MethodNode mn = findMethod(cn, "playClientSound", "(Lnet/minecraft/world/entity/Entity;Lnet/minecraft/resources/Identifier;FFIZIZZ)Lcom/tacz/guns/client/sound/GunSoundInstance;");
                yield mn != null && hasMethod(cn, "oalgo$limitIfEntity");
            }
            case "cam_event" -> {
                MethodNode mn = findMethod(cn, "applyCameraRecoil", null);
                yield mn != null
                        && countMethodInsns(mn, "java/lang/Math", "clamp") > 0
                        && countMethodInsns(mn, "net/minecraft/util/Mth", "clamp") == 0;
            }
            case "anger" -> hasMethod(cn, "oalgo$isActiveSilence");
            case "gida" -> {
                MethodNode mn = findMethod(cn, "getAttachmentTag", "(Lnet/minecraft/world/item/ItemStack;Lcom/tacz/guns/api/item/attachment/AttachmentType;)Lnet/minecraft/nbt/CompoundTag;");
                yield mn != null && containsStrLdc(mn, "custom_data");
            }
            default -> throw new IllegalArgumentException("Unknown kind: " + kind);
        };
    }

    private static boolean hasMethod(ClassNode cn, String name) {
        for (MethodNode mn : cn.methods) if (mn.name.equals(name)) return true;
        return false;
    }

    private static boolean methodCalls(ClassNode cn, String caller, String owner, String callee) {
        MethodNode mn = findMethod(cn, caller, null);
        return mn != null && countMethodInsns(mn, owner, callee) > 0;
    }

    private static boolean containsDescCall(MethodNode mn, String name) {
        return countMethodInsns(mn, null, name) > 0;
    }

    private static boolean containsIntLdc(MethodNode mn, int val) {
        for (AbstractInsnNode n : mn.instructions) {
            if (n instanceof LdcInsnNode l && l.cst instanceof Integer i && i == val) return true;
        }
        return false;
    }

    private static boolean containsStrLdc(MethodNode mn, String val) {
        for (AbstractInsnNode n : mn.instructions) {
            if (n instanceof LdcInsnNode l && val.equals(l.cst)) return true;
        }
        return false;
    }

    private static int countInsnType(MethodNode mn, int opcode) {
        int c = 0;
        for (AbstractInsnNode n : mn.instructions) if (n.getOpcode() == opcode) c++;
        return c;
    }

    private static boolean checkAttBothOrder(ClassNode cn) {
        MethodNode mn = findMethod(cn, "oalgo$renderBothDepthPortal", null);
        if (mn == null) return false;
        // Patched version calls ifeq before scope ocular (IFEQ skips true -> draws !isScopeOcular first).
        for (AbstractInsnNode n : mn.instructions) {
            if (n instanceof MethodInsnNode m && m.name.equals("booleanValue")) {
                AbstractInsnNode nx = nextReal(n);
                return nx != null && nx.getOpcode() == Opcodes.IFNE;
            }
        }
        return false;
    }

    private static boolean patch(String kind, ClassNode cn) {
        if (isPatched(kind, cn)) return false;
        return switch (kind) {
            case "rt" -> patchRenderTypes(cn);
            case "gun_model" -> patchBedrockGunModel(cn);
            case "att_model" -> patchBedrockAttachmentModel(cn);
            case "fp_event" -> patchFirstPersonRenderGunEvent(cn);
            case "sod" -> patchSecondOrderDynamics(cn);
            case "display_vbo" -> patchDisplayGunMeshGroup(cn);
            case "gun_wrap" -> patchGunItemRendererWrapper(cn);
            case "gst_item" -> patchGunSmithTableItemRenderer(cn);
            case "prop_diag" -> patchGunPropertyDiagrams(cn);
            case "tooltip" -> patchClientGunTooltip(cn);
            case "creative" -> patchCreativeMixin(cn);
            case "gst_menu" -> patchGunSmithTableMenu(cn);
            case "ammo_box" -> patchAmmoBoxItem(cn);
            case "pkt_refit" -> patchPacketSlotGuard(cn, "lambda$handle$0", new String[]{"attachmentSlotIndex", "gunSlotIndex"}, false);
            case "pkt_unload" -> patchPacketSlotGuard(cn, "lambda$handle$0", new String[]{"gunSlotIndex"}, false);
            case "pkt_virtual" -> patchPacketSlotGuard(cn, "lambda$handle$0", new String[]{"gunSlotIndex"}, false);
            case "pkt_laser" -> patchPacketLaserColor(cn);
            case "pkt_variant" -> patchPacketSlotGuard(cn, "handleServer", new String[]{"gunSlotIndex"}, true);
            case "respawn" -> patchPlayerRespawnEvent(cn);
            case "living_aim" -> patchLivingEntityAim(cn);
            case "local_aim" -> patchLocalPlayerAim(cn);
            case "entity_util" -> patchEntityUtil(cn);
            case "sound_mgr" -> patchSoundPlayManager(cn);
            case "cam_event" -> patchCameraSetupEvent(cn);
            case "anger" -> patchGunSoundAngerEvent(cn);
            case "gida" -> patchGunItemDataAccessor(cn);
            default -> throw new IllegalArgumentException("Unknown kind: " + kind);
        };
    }

    private static boolean isStencilEqualClean(ClassNode cn) {
        MethodNode leq = findMethod(cn, "lambda$stencilEqual$0", "(IZL" + ID + ";Ljava/lang/String;)L" + RTYPE + ";");
        if (leq == null) return true;
        boolean inNewDss = false;
        for (AbstractInsnNode n : leq.instructions) {
            if (n instanceof TypeInsnNode t && t.getOpcode() == Opcodes.NEW && DSS.equals(t.desc)) {
                inNewDss = true;
            } else if (inNewDss && n instanceof JumpInsnNode) {
                return false;
            } else if (inNewDss && isMethodInsn(n, Opcodes.INVOKESPECIAL, DSS, "<init>", null)) {
                inNewDss = false;
            }
        }
        return true;
    }

    private static boolean rewriteStencilEqual(ClassNode cn) {
        String buildRtDesc = "(Ljava/lang/String;L" + ID + ";Ljava/lang/String;Ljava/lang/String;L" + CTS + ";L" + DSS + ";)L" + RTYPE + ";";
        MethodNode leq = findMethod(cn, "lambda$stencilEqual$0", "(IZL" + ID + ";Ljava/lang/String;)L" + RTYPE + ";");
        if (leq == null) return false;
        leq.instructions.clear(); leq.tryCatchBlocks.clear(); leq.localVariables.clear();
        InsnList ei = leq.instructions;
        LabelNode lNoDepth = new LabelNode(), lHaveDepth = new LabelNode();
        ei.add(new TypeInsnNode(Opcodes.NEW, "java/lang/StringBuilder"));
        ei.add(new InsnNode(Opcodes.DUP));
        ei.add(new LdcInsnNode("stencil_eq:"));
        ei.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/StringBuilder", "<init>", "(Ljava/lang/String;)V", false));
        ei.add(new VarInsnNode(Opcodes.ILOAD, 0));
        ei.add(new IntInsnNode(Opcodes.SIPUSH, 255));
        ei.add(new InsnNode(Opcodes.IAND));
        ei.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(I)Ljava/lang/StringBuilder;", false));
        ei.add(new LdcInsnNode(":"));
        ei.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Ljava/lang/String;)Ljava/lang/StringBuilder;", false));
        ei.add(new VarInsnNode(Opcodes.ILOAD, 1));
        ei.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "append", "(Z)Ljava/lang/StringBuilder;", false));
        ei.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/StringBuilder", "toString", "()Ljava/lang/String;", false));
        ei.add(new VarInsnNode(Opcodes.ASTORE, 4));
        // Resolve CompareOp BEFORE allocating DepthStencilState (no uninitialized ref across branch!)
        ei.add(new VarInsnNode(Opcodes.ILOAD, 1));
        ei.add(new JumpInsnNode(Opcodes.IFEQ, lNoDepth));
        ei.add(new FieldInsnNode(Opcodes.GETSTATIC, CMP, "GREATER_THAN_OR_EQUAL", "L" + CMP + ";"));
        ei.add(new JumpInsnNode(Opcodes.GOTO, lHaveDepth));
        ei.add(lNoDepth);
        ei.add(copyFrame(new Object[]{Opcodes.INTEGER, Opcodes.INTEGER, ID, "java/lang/String", "java/lang/String"}, new Object[]{}));
        ei.add(new FieldInsnNode(Opcodes.GETSTATIC, CMP, "ALWAYS_PASS", "L" + CMP + ";"));
        ei.add(lHaveDepth);
        ei.add(copyFrame(new Object[]{Opcodes.INTEGER, Opcodes.INTEGER, ID, "java/lang/String", "java/lang/String"}, new Object[]{CMP}));
        ei.add(new VarInsnNode(Opcodes.ASTORE, 5));
        ei.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ei.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ei.add(new VarInsnNode(Opcodes.ALOAD, 4));
        ei.add(new LdcInsnNode("pipeline/stencil_eq"));
        ei.add(new FieldInsnNode(Opcodes.GETSTATIC, CTS, "DEFAULT", "L" + CTS + ";"));
        ei.add(new TypeInsnNode(Opcodes.NEW, DSS));
        ei.add(new InsnNode(Opcodes.DUP));
        ei.add(new VarInsnNode(Opcodes.ALOAD, 5));
        ei.add(new VarInsnNode(Opcodes.ILOAD, 1));
        ei.add(new FieldInsnNode(Opcodes.GETSTATIC, STO, "KEEP", "L" + STO + ";"));
        ei.add(new FieldInsnNode(Opcodes.GETSTATIC, STO, "KEEP", "L" + STO + ";"));
        ei.add(new FieldInsnNode(Opcodes.GETSTATIC, STO, "KEEP", "L" + STO + ";"));
        ei.add(new FieldInsnNode(Opcodes.GETSTATIC, CMP, "EQUAL", "L" + CMP + ";"));
        ei.add(new IntInsnNode(Opcodes.SIPUSH, 255));
        ei.add(new IntInsnNode(Opcodes.SIPUSH, 255));
        ei.add(new VarInsnNode(Opcodes.ILOAD, 0));
        ei.add(new MethodInsnNode(Opcodes.INVOKESTATIC, RT, "stencilTest", "(L" + STO + ";L" + STO + ";L" + STO + ";L" + CMP + ";III)L" + ST + ";", false));
        ei.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, DSS, "<init>", "(L" + CMP + ";ZL" + ST + ";)V", false));
        ei.add(new MethodInsnNode(Opcodes.INVOKESTATIC, RT, "oalgo$buildEntityRt", buildRtDesc, false));
        ei.add(new InsnNode(Opcodes.ARETURN));
        return true;
    }

    private static boolean isRenderTypesBlackoutClean(ClassNode cn) {
        MethodNode ddiv = findMethod(cn, "oalgo$depthClippedDivision", "(L" + ID + ";)L" + RTYPE + ";");
        if (ddiv == null) return false;
        boolean hasDefault = false;
        for (AbstractInsnNode n : ddiv.instructions) {
            if (isFieldInsn(n, Opcodes.GETSTATIC, BF, "TRANSLUCENT", "L" + BF + ";")) return false;
            if (isFieldInsn(n, Opcodes.GETSTATIC, CTS, "DEFAULT", "L" + CTS + ";")) hasDefault = true;
        }
        if (!hasDefault) return false;

        MethodNode low = findMethod(cn, "lambda$stencilOcularWrite$0", "(IL" + ID + ";Ljava/lang/String;)L" + RTYPE + ";");
        if (low != null) {
            boolean hasGt = false;
            for (AbstractInsnNode n : low.instructions) {
                if (isFieldInsn(n, Opcodes.GETSTATIC, CMP, "ALWAYS_PASS", "L" + CMP + ";")) return false;
                if (isFieldInsn(n, Opcodes.GETSTATIC, CMP, "GREATER_THAN", "L" + CMP + ";")) hasGt = true;
            }
            if (!hasGt) return false;
        }

        MethodNode lgb = findMethod(cn, "lambda$stencilGunBody$0", "(L" + ID + ";Ljava/lang/String;)L" + RTYPE + ";");
        if (lgb != null) {
            for (AbstractInsnNode n : lgb.instructions) {
                if (isMethodInsn(n, Opcodes.INVOKESTATIC, RT, "stencilTest", null)) {
                    AbstractInsnNode refN = prevReal(n);
                    AbstractInsnNode wmN = refN != null ? prevReal(refN) : null;
                    if (!(wmN instanceof IntInsnNode ii && ii.getOpcode() == Opcodes.SIPUSH && ii.operand == 255)) {
                        return false;
                    }
                }
            }
        }
        return true;
    }

    private static boolean fixRenderTypesBlackout(ClassNode cn) {
        boolean changed = false;
        MethodNode ddiv = findMethod(cn, "oalgo$depthClippedDivision", "(L" + ID + ";)L" + RTYPE + ";");
        if (ddiv != null) {
            for (AbstractInsnNode n = ddiv.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n instanceof TypeInsnNode t && t.getOpcode() == Opcodes.NEW && CTS.equals(t.desc)) {
                    AbstractInsnNode n1 = nextReal(n);
                    AbstractInsnNode n2 = n1 != null ? nextReal(n1) : null;
                    AbstractInsnNode n3 = n2 != null ? nextReal(n2) : null;
                    if (n1 != null && n1.getOpcode() == Opcodes.DUP
                            && isFieldInsn(n2, Opcodes.GETSTATIC, BF, "TRANSLUCENT", "L" + BF + ";")
                            && isMethodInsn(n3, Opcodes.INVOKESPECIAL, CTS, "<init>", "(L" + BF + ";)V")) {
                        ddiv.instructions.set(n, new FieldInsnNode(Opcodes.GETSTATIC, CTS, "DEFAULT", "L" + CTS + ";"));
                        ddiv.instructions.remove(n1);
                        ddiv.instructions.remove(n2);
                        ddiv.instructions.remove(n3);
                        changed = true;
                        break;
                    }
                }
            }
        }

        MethodNode low = findMethod(cn, "lambda$stencilOcularWrite$0", "(IL" + ID + ";Ljava/lang/String;)L" + RTYPE + ";");
        if (low != null) {
            for (AbstractInsnNode n = low.instructions.getFirst(); n != null; n = n.getNext()) {
                if (isFieldInsn(n, Opcodes.GETSTATIC, CMP, "ALWAYS_PASS", "L" + CMP + ";")) {
                    low.instructions.set(n, new FieldInsnNode(Opcodes.GETSTATIC, CMP, "GREATER_THAN", "L" + CMP + ";"));
                    changed = true;
                    break;
                }
            }
        }

        MethodNode lgb = findMethod(cn, "lambda$stencilGunBody$0", "(L" + ID + ";Ljava/lang/String;)L" + RTYPE + ";");
        if (lgb != null) {
            for (AbstractInsnNode n = lgb.instructions.getFirst(); n != null; n = n.getNext()) {
                if (isMethodInsn(n, Opcodes.INVOKESTATIC, RT, "stencilTest", null)) {
                    AbstractInsnNode refN = prevReal(n);
                    AbstractInsnNode wmN = refN != null ? prevReal(refN) : null;
                    if (wmN != null && wmN.getOpcode() == Opcodes.ICONST_0) {
                        lgb.instructions.set(wmN, new IntInsnNode(Opcodes.SIPUSH, 255));
                        changed = true;
                        break;
                    }
                }
            }
        }
        return changed;
    }

    // 1. TaczRenderTypes: laser writeDepth=false + shared PIPELINE_CACHE + DEFAULT division pass
    private static boolean patchRenderTypes(ClassNode cn) {
        if (hasField(cn, "OALGO_PIPELINE_CACHE")) {
            boolean c1 = isStencilEqualClean(cn) ? false : rewriteStencilEqual(cn);
            boolean c2 = isRenderTypesBlackoutClean(cn) ? false : fixRenderTypesBlackout(cn);
            return c1 || c2;
        }
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_FINAL,
                "OALGO_PIPELINE_CACHE", "Ljava/util/Map;", null, null));

        // Init OALGO_PIPELINE_CACHE and flip LASER_BEAM_PIPELINE writeDepth true->false in <clinit>
        MethodNode clinit = findMethod(cn, "<clinit>", "()V");
        if (clinit == null) throw new IllegalStateException("missing <clinit> in TaczRenderTypes");
        boolean flippedLaser = false;
        for (AbstractInsnNode n : clinit.instructions) {
            if (isFieldInsn(n, Opcodes.GETSTATIC, CMP, "GREATER_THAN_OR_EQUAL", "L" + CMP + ";")) {
                AbstractInsnNode nx = nextReal(n);
                AbstractInsnNode nx2 = nx != null ? nextReal(nx) : null;
                if (nx != null && nx.getOpcode() == Opcodes.ICONST_1
                        && isMethodInsn(nx2, Opcodes.INVOKESPECIAL, DSS, "<init>", "(L" + CMP + ";Z)V")) {
                    clinit.instructions.set(nx, new InsnNode(Opcodes.ICONST_0));
                    flippedLaser = true;
                    break;
                }
            }
        }
        if (!flippedLaser) throw new IllegalStateException("could not locate LASER_BEAM_PIPELINE writeDepth=true");
        InsnList initMap = new InsnList();
        initMap.add(new TypeInsnNode(Opcodes.NEW, "java/util/concurrent/ConcurrentHashMap"));
        initMap.add(new InsnNode(Opcodes.DUP));
        initMap.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/concurrent/ConcurrentHashMap", "<init>", "()V", false));
        initMap.add(new FieldInsnNode(Opcodes.PUTSTATIC, RT, "OALGO_PIPELINE_CACHE", "Ljava/util/Map;"));
        clinit.instructions.insert(initMap);

        // Add private static RenderPipeline oalgo$pipeline(String key, String locPath, ColorTargetState cts, DepthStencilState dss)
        MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                "oalgo$pipeline",
                "(Ljava/lang/String;Ljava/lang/String;L" + CTS + ";L" + DSS + ";)L" + PIPE + ";",
                null, null);
        InsnList hi = helper.instructions;
        LabelNode lblBuild = new LabelNode();
        hi.add(new FieldInsnNode(Opcodes.GETSTATIC, RT, "OALGO_PIPELINE_CACHE", "Ljava/util/Map;"));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        hi.add(new TypeInsnNode(Opcodes.CHECKCAST, PIPE));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 4));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        hi.add(new JumpInsnNode(Opcodes.IFNULL, lblBuild));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        hi.add(new InsnNode(Opcodes.ARETURN));
        hi.add(lblBuild);
        hi.add(copyFrame(new Object[]{"java/lang/String", "java/lang/String", CTS, DSS, PIPE}, new Object[]{}));
        // Double-checked sync so Vulkan/Iris never sees duplicate instances under concurrency
        LabelNode lblEnter = new LabelNode(), lblDone = new LabelNode(), lblCatch = new LabelNode();
        hi.add(new FieldInsnNode(Opcodes.GETSTATIC, RT, "OALGO_PIPELINE_CACHE", "Ljava/util/Map;"));
        hi.add(new InsnNode(Opcodes.DUP));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 5));
        hi.add(new InsnNode(Opcodes.MONITORENTER));
        hi.add(lblEnter);
        hi.add(new FieldInsnNode(Opcodes.GETSTATIC, RT, "OALGO_PIPELINE_CACHE", "Ljava/util/Map;"));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        hi.add(new TypeInsnNode(Opcodes.CHECKCAST, PIPE));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 4));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        hi.add(new JumpInsnNode(Opcodes.IFNONNULL, lblDone));
        hi.add(new InsnNode(Opcodes.ICONST_1));
        hi.add(new TypeInsnNode(Opcodes.ANEWARRAY, SNIP));
        hi.add(new InsnNode(Opcodes.DUP));
        hi.add(new InsnNode(Opcodes.ICONST_0));
        hi.add(new FieldInsnNode(Opcodes.GETSTATIC, RT, "ENTITY_QUAD_SNIPPET", "L" + SNIP + ";"));
        hi.add(new InsnNode(Opcodes.AASTORE));
        hi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, PIPE, "builder", "([L" + SNIP + ";)L" + PIPE_B + ";", false));
        hi.add(new LdcInsnNode("tacz"));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, ID, "fromNamespaceAndPath", "(Ljava/lang/String;Ljava/lang/String;)L" + ID + ";", false));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PIPE_B, "withLocation", "(L" + ID + ";)L" + PIPE_B + ";", false));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PIPE_B, "withColorTargetState", "(L" + CTS + ";)L" + PIPE_B + ";", false));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PIPE_B, "withDepthStencilState", "(L" + DSS + ";)L" + PIPE_B + ";", false));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, PIPE_B, "build", "()L" + PIPE + ";", false));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 4));
        hi.add(new FieldInsnNode(Opcodes.GETSTATIC, RT, "OALGO_PIPELINE_CACHE", "Ljava/util/Map;"));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        hi.add(new InsnNode(Opcodes.POP));
        hi.add(lblDone);
        hi.add(copyFrame(new Object[]{"java/lang/String", "java/lang/String", CTS, DSS, PIPE, "java/lang/Object"}, new Object[]{}));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 5));
        hi.add(new InsnNode(Opcodes.MONITOREXIT));
        LabelNode lblRet = new LabelNode();
        hi.add(new JumpInsnNode(Opcodes.GOTO, lblRet));
        hi.add(lblCatch);
        hi.add(copyFrame(new Object[]{"java/lang/String", "java/lang/String", CTS, DSS, PIPE, "java/lang/Object"}, new Object[]{"java/lang/Throwable"}));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 5));
        hi.add(new InsnNode(Opcodes.MONITOREXIT));
        hi.add(new InsnNode(Opcodes.ATHROW));
        hi.add(lblRet);
        hi.add(copyFrame(new Object[]{"java/lang/String", "java/lang/String", CTS, DSS, PIPE, "java/lang/Object"}, new Object[]{}));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        hi.add(new InsnNode(Opcodes.ARETURN));
        helper.tryCatchBlocks.add(new TryCatchBlockNode(lblEnter, lblDone, lblCatch, null));
        helper.tryCatchBlocks.add(new TryCatchBlockNode(lblCatch, lblRet, lblCatch, null));
        cn.methods.add(helper);

        // Rewrite helper call for oalgo$buildEntityRt(String name, Identifier tex, String key, String locPath, ColorTargetState cts, DepthStencilState dss)
        MethodNode buildRt = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                "oalgo$buildEntityRt",
                "(Ljava/lang/String;L" + ID + ";Ljava/lang/String;Ljava/lang/String;L" + CTS + ";L" + DSS + ";)L" + RTYPE + ";",
                null, null);
        InsnList bi = buildRt.instructions;
        bi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        bi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        bi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        bi.add(new VarInsnNode(Opcodes.ALOAD, 5));
        bi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, RT, "oalgo$pipeline", helper.desc, false));
        bi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, RSETUP, "nonOitBuilder", "(L" + PIPE + ";)L" + RSETUP_B + ";", false));
        bi.add(new LdcInsnNode("Sampler0"));
        bi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        bi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RSETUP_B, "withTexture", "(Ljava/lang/String;L" + ID + ";)L" + RSETUP_B + ";", false));
        bi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RSETUP_B, "useLightmap", "()L" + RSETUP_B + ";", false));
        bi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RSETUP_B, "useOverlay", "()L" + RSETUP_B + ";", false));
        bi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, RSETUP_B, "createRenderSetup", "()L" + RSETUP + ";", false));
        bi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        bi.add(new InsnNode(Opcodes.SWAP));
        bi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, RTYPE, "create", "(Ljava/lang/String;L" + RSETUP + ";)L" + RTYPE + ";", false));
        bi.add(new InsnNode(Opcodes.ARETURN));
        cn.methods.add(buildRt);

        // Rewrite oalgo$depthOcularWrite to use cached single RenderPipeline
        MethodNode doc = findMethod(cn, "oalgo$depthOcularWrite", "(L" + ID + ";)L" + RTYPE + ";");
        if (doc == null) throw new IllegalStateException("missing oalgo$depthOcularWrite (apply PR #638 v4 first)");
        doc.instructions.clear(); doc.tryCatchBlocks.clear(); doc.localVariables.clear();
        InsnList di = doc.instructions;
        LabelNode lDocBuild = new LabelNode();
        di.add(new LdcInsnNode("oalgo_depth_ocular:"));
        di.add(new VarInsnNode(Opcodes.ALOAD, 0));
        di.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/String", "valueOf", "(Ljava/lang/Object;)Ljava/lang/String;", false));
        di.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "concat", "(Ljava/lang/String;)Ljava/lang/String;", false));
        di.add(new VarInsnNode(Opcodes.ASTORE, 1));
        di.add(new FieldInsnNode(Opcodes.GETSTATIC, RT, "CACHE", "Ljava/util/Map;"));
        di.add(new VarInsnNode(Opcodes.ALOAD, 1));
        di.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        di.add(new TypeInsnNode(Opcodes.CHECKCAST, RTYPE));
        di.add(new VarInsnNode(Opcodes.ASTORE, 2));
        di.add(new VarInsnNode(Opcodes.ALOAD, 2));
        di.add(new JumpInsnNode(Opcodes.IFNULL, lDocBuild));
        di.add(new VarInsnNode(Opcodes.ALOAD, 2));
        di.add(new InsnNode(Opcodes.ARETURN));
        di.add(lDocBuild);
        di.add(copyFrame(new Object[]{ID, "java/lang/String", RTYPE}, new Object[]{}));
        di.add(new LdcInsnNode("tacz_oalgo_scope_depth_ocular"));
        di.add(new VarInsnNode(Opcodes.ALOAD, 0));
        di.add(new LdcInsnNode("oalgo_depth_ocular"));
        di.add(new LdcInsnNode("pipeline/oalgo_scope_depth_ocular"));
        di.add(new TypeInsnNode(Opcodes.NEW, CTS));
        di.add(new InsnNode(Opcodes.DUP));
        di.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Optional", "empty", "()Ljava/util/Optional;", false));
        di.add(new InsnNode(Opcodes.ICONST_0));
        di.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, CTS, "<init>", "(Ljava/util/Optional;I)V", false));
        di.add(new TypeInsnNode(Opcodes.NEW, DSS));
        di.add(new InsnNode(Opcodes.DUP));
        di.add(new FieldInsnNode(Opcodes.GETSTATIC, CMP, "GREATER_THAN_OR_EQUAL", "L" + CMP + ";"));
        di.add(new InsnNode(Opcodes.ICONST_1));
        di.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, DSS, "<init>", "(L" + CMP + ";Z)V", false));
        di.add(new MethodInsnNode(Opcodes.INVOKESTATIC, RT, "oalgo$buildEntityRt", buildRt.desc, false));
        di.add(new VarInsnNode(Opcodes.ASTORE, 2));
        di.add(new FieldInsnNode(Opcodes.GETSTATIC, RT, "CACHE", "Ljava/util/Map;"));
        di.add(new VarInsnNode(Opcodes.ALOAD, 1));
        di.add(new VarInsnNode(Opcodes.ALOAD, 2));
        di.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        di.add(new InsnNode(Opcodes.POP));
        di.add(new VarInsnNode(Opcodes.ALOAD, 2));
        di.add(new InsnNode(Opcodes.ARETURN));

        // Rewrite oalgo$depthClippedDivision: cached single RenderPipeline + ColorTargetState.DEFAULT
        MethodNode ddiv = findMethod(cn, "oalgo$depthClippedDivision", "(L" + ID + ";)L" + RTYPE + ";");
        if (ddiv == null) throw new IllegalStateException("missing oalgo$depthClippedDivision");
        ddiv.instructions.clear(); ddiv.tryCatchBlocks.clear(); ddiv.localVariables.clear();
        InsnList vi = ddiv.instructions;
        LabelNode lDivBuild = new LabelNode();
        vi.add(new LdcInsnNode("oalgo_depth_div:"));
        vi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        vi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/String", "valueOf", "(Ljava/lang/Object;)Ljava/lang/String;", false));
        vi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "concat", "(Ljava/lang/String;)Ljava/lang/String;", false));
        vi.add(new VarInsnNode(Opcodes.ASTORE, 1));
        vi.add(new FieldInsnNode(Opcodes.GETSTATIC, RT, "CACHE", "Ljava/util/Map;"));
        vi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        vi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        vi.add(new TypeInsnNode(Opcodes.CHECKCAST, RTYPE));
        vi.add(new VarInsnNode(Opcodes.ASTORE, 2));
        vi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        vi.add(new JumpInsnNode(Opcodes.IFNULL, lDivBuild));
        vi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        vi.add(new InsnNode(Opcodes.ARETURN));
        vi.add(lDivBuild);
        vi.add(copyFrame(new Object[]{ID, "java/lang/String", RTYPE}, new Object[]{}));
        vi.add(new LdcInsnNode("tacz_oalgo_scope_depth_div"));
        vi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        vi.add(new LdcInsnNode("oalgo_depth_div"));
        vi.add(new LdcInsnNode("pipeline/oalgo_scope_depth_div"));
        vi.add(new FieldInsnNode(Opcodes.GETSTATIC, CTS, "DEFAULT", "L" + CTS + ";"));
        vi.add(new TypeInsnNode(Opcodes.NEW, DSS));
        vi.add(new InsnNode(Opcodes.DUP));
        vi.add(new FieldInsnNode(Opcodes.GETSTATIC, CMP, "LESS_THAN", "L" + CMP + ";"));
        vi.add(new InsnNode(Opcodes.ICONST_0));
        vi.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, DSS, "<init>", "(L" + CMP + ";Z)V", false));
        vi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, RT, "oalgo$buildEntityRt", buildRt.desc, false));
        vi.add(new VarInsnNode(Opcodes.ASTORE, 2));
        vi.add(new FieldInsnNode(Opcodes.GETSTATIC, RT, "CACHE", "Ljava/util/Map;"));
        vi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        vi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        vi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Map", "put", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;", true));
        vi.add(new InsnNode(Opcodes.POP));
        vi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        vi.add(new InsnNode(Opcodes.ARETURN));

        // Rewrite lambda$stencilGunBody$0 to reuse OALGO_PIPELINE_CACHE
        MethodNode lgb = findMethod(cn, "lambda$stencilGunBody$0", "(L" + ID + ";Ljava/lang/String;)L" + RTYPE + ";");
        if (lgb != null) {
            lgb.instructions.clear(); lgb.tryCatchBlocks.clear(); lgb.localVariables.clear();
            InsnList gi = lgb.instructions;
            gi.add(new VarInsnNode(Opcodes.ALOAD, 1));
            gi.add(new VarInsnNode(Opcodes.ALOAD, 0));
            gi.add(new LdcInsnNode("gun_body_stencil"));
            gi.add(new LdcInsnNode("pipeline/gun_body_stencil"));
            gi.add(new FieldInsnNode(Opcodes.GETSTATIC, CTS, "DEFAULT", "L" + CTS + ";"));
            gi.add(new TypeInsnNode(Opcodes.NEW, DSS));
            gi.add(new InsnNode(Opcodes.DUP));
            gi.add(new FieldInsnNode(Opcodes.GETSTATIC, CMP, "GREATER_THAN_OR_EQUAL", "L" + CMP + ";"));
            gi.add(new InsnNode(Opcodes.ICONST_1));
            gi.add(new FieldInsnNode(Opcodes.GETSTATIC, STO, "KEEP", "L" + STO + ";"));
            gi.add(new FieldInsnNode(Opcodes.GETSTATIC, STO, "KEEP", "L" + STO + ";"));
            gi.add(new FieldInsnNode(Opcodes.GETSTATIC, STO, "KEEP", "L" + STO + ";"));
            gi.add(new FieldInsnNode(Opcodes.GETSTATIC, CMP, "GREATER_THAN", "L" + CMP + ";"));
            gi.add(new IntInsnNode(Opcodes.SIPUSH, 255));
            gi.add(new IntInsnNode(Opcodes.SIPUSH, 255));
            gi.add(new IntInsnNode(Opcodes.BIPUSH, 127));
            gi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, RT, "stencilTest", "(L" + STO + ";L" + STO + ";L" + STO + ";L" + CMP + ";III)L" + ST + ";", false));
            gi.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, DSS, "<init>", "(L" + CMP + ";ZL" + ST + ";)V", false));
            gi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, RT, "oalgo$buildEntityRt", buildRt.desc, false));
            gi.add(new InsnNode(Opcodes.ARETURN));
        }

        // Rewrite lambda$stencilOcularWrite$0 to reuse OALGO_PIPELINE_CACHE (keyed by stencil ref)
        MethodNode low = findMethod(cn, "lambda$stencilOcularWrite$0", "(IL" + ID + ";Ljava/lang/String;)L" + RTYPE + ";");
        if (low != null) {
            low.instructions.clear(); low.tryCatchBlocks.clear(); low.localVariables.clear();
            InsnList oi = low.instructions;
            oi.add(new LdcInsnNode("ocular_write:"));
            oi.add(new VarInsnNode(Opcodes.ILOAD, 0));
            oi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/String", "valueOf", "(I)Ljava/lang/String;", false));
            oi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/String", "concat", "(Ljava/lang/String;)Ljava/lang/String;", false));
            oi.add(new VarInsnNode(Opcodes.ASTORE, 3));
            oi.add(new VarInsnNode(Opcodes.ALOAD, 2));
            oi.add(new VarInsnNode(Opcodes.ALOAD, 1));
            oi.add(new VarInsnNode(Opcodes.ALOAD, 3));
            oi.add(new LdcInsnNode("pipeline/ocular_write"));
            oi.add(new TypeInsnNode(Opcodes.NEW, CTS));
            oi.add(new InsnNode(Opcodes.DUP));
            oi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Optional", "empty", "()Ljava/util/Optional;", false));
            oi.add(new InsnNode(Opcodes.ICONST_0));
            oi.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, CTS, "<init>", "(Ljava/util/Optional;I)V", false));
            oi.add(new TypeInsnNode(Opcodes.NEW, DSS));
            oi.add(new InsnNode(Opcodes.DUP));
            oi.add(new FieldInsnNode(Opcodes.GETSTATIC, CMP, "GREATER_THAN_OR_EQUAL", "L" + CMP + ";"));
            oi.add(new InsnNode(Opcodes.ICONST_0));
            oi.add(new FieldInsnNode(Opcodes.GETSTATIC, STO, "KEEP", "L" + STO + ";"));
            oi.add(new FieldInsnNode(Opcodes.GETSTATIC, STO, "REPLACE", "L" + STO + ";"));
            oi.add(new FieldInsnNode(Opcodes.GETSTATIC, STO, "KEEP", "L" + STO + ";"));
            oi.add(new FieldInsnNode(Opcodes.GETSTATIC, CMP, "GREATER_THAN", "L" + CMP + ";"));
            oi.add(new IntInsnNode(Opcodes.SIPUSH, 255));
            oi.add(new IntInsnNode(Opcodes.SIPUSH, 255));
            oi.add(new VarInsnNode(Opcodes.ILOAD, 0));
            oi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, RT, "stencilTest", "(L" + STO + ";L" + STO + ";L" + STO + ";L" + CMP + ";III)L" + ST + ";", false));
            oi.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, DSS, "<init>", "(L" + CMP + ";ZL" + ST + ";)V", false));
            oi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, RT, "oalgo$buildEntityRt", buildRt.desc, false));
            oi.add(new InsnNode(Opcodes.ARETURN));
        }

        // Rewrite lambda$stencilEqual$0 to reuse OALGO_PIPELINE_CACHE (keyed by ref+depthTest)
        rewriteStencilEqual(cn);
        return true;
    }

    // 2. BedrockGunModel: reset renderMount, ClientRegistryAccess.registries(), guard stencilGunBody
    private static boolean patchBedrockGunModel(ClassNode cn) {
        MethodNode mn = findMethod(cn, "render", "(Lcom/mojang/blaze3d/vertex/PoseStack;Lnet/minecraft/world/item/ItemStack;Lnet/minecraft/world/item/ItemDisplayContext;Lnet/minecraft/client/renderer/rendertype/RenderType;IIFFFFLcom/github/mcmodderanchor/simplebedrockmodel/v1/client/renderer/MultiBufferSource;)V");
        if (mn == null) throw new IllegalStateException("missing BedrockGunModel.render");
        // (a) Reset renderMount = false right after currentExtendMagLevel = 0
        boolean didReset = false;
        for (AbstractInsnNode n : mn.instructions) {
            if (isFieldInsn(n, Opcodes.PUTFIELD, cn.name, "currentExtendMagLevel", "I")) {
                InsnList rst = new InsnList();
                rst.add(new VarInsnNode(Opcodes.ALOAD, 0));
                rst.add(new InsnNode(Opcodes.ICONST_0));
                rst.add(new FieldInsnNode(Opcodes.PUTFIELD, cn.name, "renderMount", "Z"));
                mn.instructions.insert(n, rst);
                didReset = true;
                break;
            }
        }
        if (!didReset) throw new IllegalStateException("could not find currentExtendMagLevel PUTFIELD");
        // (b) Replace Minecraft.getInstance().level.registryAccess() -> ClientRegistryAccess.registries()
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isMethodInsn(n, Opcodes.INVOKESTATIC, "net/minecraft/client/Minecraft", "getInstance", "()Lnet/minecraft/client/Minecraft;")) {
                AbstractInsnNode n1 = nextReal(n);
                AbstractInsnNode n2 = n1 != null ? nextReal(n1) : null;
                if (isFieldInsn(n1, Opcodes.GETFIELD, "net/minecraft/client/Minecraft", "level", "Lnet/minecraft/client/multiplayer/ClientLevel;")
                        && isMethodInsn(n2, Opcodes.INVOKEVIRTUAL, "net/minecraft/client/multiplayer/ClientLevel", "registryAccess", "()Lnet/minecraft/core/RegistryAccess;")) {
                    mn.instructions.remove(n1);
                    mn.instructions.remove(n2);
                    mn.instructions.set(n, new MethodInsnNode(Opcodes.INVOKESTATIC,
                            "com/tacz/guns/client/util/ClientRegistryAccess", "registries",
                            "()Lnet/minecraft/core/HolderLookup$Provider;", false));
                    break;
                }
            }
        }
        // (c) Gate stencilGunBody behind TaczRenderTypes.oalgo$isStencilEnabled()
        boolean didStencil = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isMethodInsn(n, Opcodes.INVOKEVIRTUAL, "com/tacz/guns/client/resource/index/ClientAttachmentIndex", "isScope", "()Z")) {
                AbstractInsnNode nx = nextReal(n);
                if (nx instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFEQ) {
                    InsnList g = new InsnList();
                    g.add(new MethodInsnNode(Opcodes.INVOKESTATIC, RT, "oalgo$isStencilEnabled", "()Z", false));
                    g.add(new JumpInsnNode(Opcodes.IFEQ, j.label));
                    mn.instructions.insert(j, g);
                    didStencil = true;
                    break;
                }
            }
        }
        if (!didStencil) throw new IllegalStateException("could not find isScope() IFEQ before stencilGunBody");
        return true;
    }

    // 3. BedrockAttachmentModel:
    //    (a) In oalgo$renderBothDepthPortal draw piggyback (!isScopeOcular) FIRST, scope (isScopeOcular) SECOND
    //    (b) Gate depth-portal ocular+division draws in oalgo$renderScopeDepthPortal & oalgo$renderBothDepthPortal
    //        behind oalgo$isScopeAds(displayContext) (firstPerson && aimingProgress >= 0.7f)
    private static boolean patchBedrockAttachmentModel(ClassNode cn) {
        boolean changed = false;
        if (!checkAttBothOrder(cn)) {
            MethodNode mn = findMethod(cn, "oalgo$renderBothDepthPortal", null);
            if (mn == null) throw new IllegalStateException("missing oalgo$renderBothDepthPortal");
            List<JumpInsnNode> checks = new ArrayList<>();
            for (AbstractInsnNode n : mn.instructions) {
                if (n instanceof MethodInsnNode m && m.name.equals("booleanValue")) {
                    AbstractInsnNode nx = nextReal(n);
                    if (nx instanceof JumpInsnNode j && (j.getOpcode() == Opcodes.IFEQ || j.getOpcode() == Opcodes.IFNE)) {
                        checks.add(j);
                    }
                }
            }
            if (checks.size() != 4) throw new IllegalStateException("expected 4 isScopeOcular checks in oalgo$renderBothDepthPortal, got " + checks.size());
            // Swap [0,1] (IFEQ->IFNE = !isScopeOcular first) and [2,3] (IFNE->IFEQ = isScopeOcular second)
            checks.get(0).setOpcode(Opcodes.IFNE);
            checks.get(1).setOpcode(Opcodes.IFNE);
            checks.get(2).setOpcode(Opcodes.IFEQ);
            checks.get(3).setOpcode(Opcodes.IFEQ);
            changed = true;
        }
        if (!hasMethod(cn, "oalgo$isScopeAds")) {
            String ctxCls = "net/minecraft/world/item/ItemDisplayContext";
            String mcCls = "net/minecraft/client/Minecraft";
            String opCls = "com/tacz/guns/api/client/gameplay/IClientPlayerGunOperator";
            String dtCls = "net/minecraft/client/DeltaTracker";
            MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                    "oalgo$isScopeAds", "(L" + ctxCls + ";)Z", null, null);
            InsnList hi = helper.instructions;
            LabelNode lFalse = new LabelNode();
            hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
            hi.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
            hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ctxCls, "firstPerson", "()Z", false));
            hi.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
            hi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, mcCls, "getInstance", "()L" + mcCls + ";", false));
            hi.add(new VarInsnNode(Opcodes.ASTORE, 1));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
            hi.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
            hi.add(new FieldInsnNode(Opcodes.GETFIELD, mcCls, "player", "Lnet/minecraft/client/player/LocalPlayer;"));
            hi.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
            hi.add(new FieldInsnNode(Opcodes.GETFIELD, mcCls, "player", "Lnet/minecraft/client/player/LocalPlayer;"));
            hi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, opCls, "fromLocalPlayer", "(Lnet/minecraft/client/player/LocalPlayer;)L" + opCls + ";", true));
            hi.add(new VarInsnNode(Opcodes.ASTORE, 2));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
            hi.add(new JumpInsnNode(Opcodes.IFNULL, lFalse));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
            hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
            hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, mcCls, "getDeltaTracker", "()L" + dtCls + ";", false));
            hi.add(new InsnNode(Opcodes.ICONST_0));
            hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, dtCls, "getGameTimeDeltaPartialTick", "(Z)F", true));
            hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, opCls, "getClientAimingProgress", "(F)F", true));
            hi.add(new LdcInsnNode(0.7f));
            hi.add(new InsnNode(Opcodes.FCMPL));
            hi.add(new JumpInsnNode(Opcodes.IFLT, lFalse));
            hi.add(new InsnNode(Opcodes.ICONST_1));
            hi.add(new InsnNode(Opcodes.IRETURN));
            hi.add(lFalse);
            hi.add(copyFrame(new Object[]{ctxCls}, new Object[]{}));
            hi.add(new InsnNode(Opcodes.ICONST_0));
            hi.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(helper);
            changed = true;
        }
        changed |= insertScopeAdsGuard(cn, "oalgo$renderScopeDepthPortal");
        changed |= insertScopeAdsGuard(cn, "oalgo$renderBothDepthPortal");
        return changed;
    }

    private static AbstractInsnNode findOcularRingLoad(ClassNode cn, MethodNode mn) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isFieldInsn(n, Opcodes.GETFIELD, cn.name, "ocularRingPath", "Ljava/util/List;")) {
                AbstractInsnNode pv = prevReal(n);
                if (pv instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 0) {
                    return pv;
                }
            }
        }
        return null;
    }

    private static boolean isScopeAdsFrameClean(ClassNode cn, String methodName) {
        MethodNode mn = findMethod(cn, methodName, null);
        if (mn == null) return false;
        AbstractInsnNode ringLoad = findOcularRingLoad(cn, mn);
        if (ringLoad == null) return false;
        for (AbstractInsnNode n = ringLoad; n != null; n = n.getNext()) {
            if (n instanceof FrameNode fn && fn.local != null && fn.local.size() > 7) {
                return false;
            }
        }
        return true;
    }

    private static boolean insertScopeAdsGuard(ClassNode cn, String methodName) {
        MethodNode mn = findMethod(cn, methodName, null);
        if (mn == null) throw new IllegalStateException("missing " + methodName + " in " + cn.name);
        AbstractInsnNode ringLoad = findOcularRingLoad(cn, mn);
        if (ringLoad == null) throw new IllegalStateException("could not locate ocularRingPath load in " + methodName);
        Object[] baseLocals = new Object[]{
                cn.name,
                "com/mojang/blaze3d/vertex/PoseStack",
                "net/minecraft/world/item/ItemDisplayContext",
                RTYPE,
                Opcodes.INTEGER,
                Opcodes.INTEGER,
                "com/github/mcmodderanchor/simplebedrockmodel/v1/client/renderer/MultiBufferSource"
        };
        boolean changed = false;
        if (!methodCalls(cn, methodName, cn.name, "oalgo$isScopeAds")) {
            AbstractInsnNode scan = ringLoad.getPrevious();
            while (scan != null && (scan.getType() == AbstractInsnNode.FRAME || scan.getType() == AbstractInsnNode.LINE || scan.getType() == AbstractInsnNode.LABEL)) {
                AbstractInsnNode pv = scan.getPrevious();
                if (scan.getType() == AbstractInsnNode.FRAME) {
                    mn.instructions.remove(scan);
                }
                scan = pv;
            }
            LabelNode lSkip = new LabelNode();
            InsnList target = new InsnList();
            target.add(lSkip);
            target.add(copyFrame(baseLocals, new Object[]{}));
            mn.instructions.insertBefore(ringLoad, target);

            InsnList gate = new InsnList();
            gate.add(new VarInsnNode(Opcodes.ALOAD, 2));
            gate.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$isScopeAds",
                    "(Lnet/minecraft/world/item/ItemDisplayContext;)Z", false));
            gate.add(new JumpInsnNode(Opcodes.IFEQ, lSkip));
            mn.instructions.insert(gate);
            changed = true;
        }
        // Trim ALL trailing branch-target frames at/after ocularRingPath to the 7 base locals
        // so forward ifnull jumps from the 7-local ADS-skip path never collide with 11/12-local frames.
        for (AbstractInsnNode n = ringLoad; n != null; ) {
            AbstractInsnNode nx = n.getNext();
            if (n instanceof FrameNode fn && fn.local != null && fn.local.size() > 7) {
                Object[] stack = (fn.stack != null) ? fn.stack.toArray() : new Object[]{};
                mn.instructions.set(n, copyFrame(baseLocals, stack));
                changed = true;
            }
            n = nx;
        }
        if (changed && mn.localVariables != null) mn.localVariables.clear();
        return changed;
    }

    // 4. FirstPersonRenderGunEvent: NaN partialTicks guard + reset view index on gun/scope change
    private static boolean patchFirstPersonRenderGunEvent(ClassNode cn) {
        String own = cn.name;
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$lastGunId", "L" + ID + ";", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$lastScopeId", "L" + ID + ";", null, null));

        // Add helper: private static float oalgo$safeJumpVel(double lerpedY, double yOld, float partialTicks)
        MethodNode sj = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$safeJumpVel", "(DDF)F", null, null);
        InsnList sji = sj.instructions;
        LabelNode lZero = new LabelNode();
        sji.add(new VarInsnNode(Opcodes.FLOAD, 4));
        sji.add(new LdcInsnNode(1.0e-4f));
        sji.add(new InsnNode(Opcodes.FCMPL));
        sji.add(new JumpInsnNode(Opcodes.IFLE, lZero));
        sji.add(new VarInsnNode(Opcodes.DLOAD, 0));
        sji.add(new VarInsnNode(Opcodes.DLOAD, 2));
        sji.add(new InsnNode(Opcodes.DSUB));
        sji.add(new InsnNode(Opcodes.D2F));
        sji.add(new VarInsnNode(Opcodes.FLOAD, 4));
        sji.add(new InsnNode(Opcodes.FDIV));
        sji.add(new InsnNode(Opcodes.FRETURN));
        sji.add(lZero);
        sji.add(copyFrame(new Object[]{Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.FLOAT}, new Object[]{}));
        sji.add(new InsnNode(Opcodes.FCONST_0));
        sji.add(new InsnNode(Opcodes.FRETURN));
        cn.methods.add(sj);

        // Replace DSUB; D2F; FLOAD 1; FDIV in applyJumpingSway with INVOKESTATIC oalgo$safeJumpVel
        MethodNode ajs = findMethod(cn, "applyJumpingSway", null);
        if (ajs == null) throw new IllegalStateException("missing applyJumpingSway");
        boolean didJump = false;
        for (AbstractInsnNode n = ajs.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.DSUB) {
                AbstractInsnNode n1 = nextReal(n);
                AbstractInsnNode n2 = n1 != null ? nextReal(n1) : null;
                AbstractInsnNode n3 = n2 != null ? nextReal(n2) : null;
                if (n1 != null && n1.getOpcode() == Opcodes.D2F
                        && n2 instanceof VarInsnNode v && v.getOpcode() == Opcodes.FLOAD && v.var == 1
                        && n3 != null && n3.getOpcode() == Opcodes.FDIV) {
                    ajs.instructions.insertBefore(n, new VarInsnNode(Opcodes.FLOAD, 1));
                    ajs.instructions.insertBefore(n, new MethodInsnNode(Opcodes.INVOKESTATIC, own, "oalgo$safeJumpVel", "(DDF)F", false));
                    ajs.instructions.remove(n);
                    ajs.instructions.remove(n1);
                    ajs.instructions.remove(n2);
                    ajs.instructions.remove(n3);
                    didJump = true;
                    break;
                }
            }
        }
        if (!didJump) throw new IllegalStateException("could not locate (y - yOld) / partialTicks in applyJumpingSway");

        // Add helper: private static void oalgo$checkOpticChange(Identifier gunId, Identifier scopeId)
        MethodNode coc = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$checkOpticChange", "(L" + ID + ";L" + ID + ";)V", null, null);
        InsnList ci = coc.instructions;
        LabelNode lReset = new LabelNode(), lSame = new LabelNode();
        ci.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ci.add(new FieldInsnNode(Opcodes.GETSTATIC, own, "oalgo$lastGunId", "L" + ID + ";"));
        ci.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Objects", "equals", "(Ljava/lang/Object;Ljava/lang/Object;)Z", false));
        ci.add(new JumpInsnNode(Opcodes.IFEQ, lReset));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ci.add(new FieldInsnNode(Opcodes.GETSTATIC, own, "oalgo$lastScopeId", "L" + ID + ";"));
        ci.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Objects", "equals", "(Ljava/lang/Object;Ljava/lang/Object;)Z", false));
        ci.add(new JumpInsnNode(Opcodes.IFNE, lSame));
        ci.add(lReset);
        ci.add(copyFrame(new Object[]{ID, ID}, new Object[]{}));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ci.add(new FieldInsnNode(Opcodes.PUTSTATIC, own, "oalgo$lastGunId", "L" + ID + ";"));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ci.add(new FieldInsnNode(Opcodes.PUTSTATIC, own, "oalgo$lastScopeId", "L" + ID + ";"));
        ci.add(new InsnNode(Opcodes.ICONST_M1));
        ci.add(new FieldInsnNode(Opcodes.PUTSTATIC, own, "currentViewIndex", "I"));
        ci.add(new InsnNode(Opcodes.FCONST_0));
        ci.add(new FieldInsnNode(Opcodes.PUTSTATIC, own, "oldViewIndex", "F"));
        ci.add(new FieldInsnNode(Opcodes.GETSTATIC, own, "SWITCH_VIEW_DYNAMICS", "Lcom/tacz/guns/util/math/SecondOrderDynamics;"));
        ci.add(new JumpInsnNode(Opcodes.IFNULL, lSame));
        ci.add(new FieldInsnNode(Opcodes.GETSTATIC, own, "SWITCH_VIEW_DYNAMICS", "Lcom/tacz/guns/util/math/SecondOrderDynamics;"));
        ci.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/tacz/guns/util/math/SecondOrderDynamics", "stop", "()V", false));
        ci.add(lSame);
        ci.add(copyFrame(new Object[]{ID, ID}, new Object[]{}));
        ci.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(coc);

        // Call oalgo$checkOpticChange(iGun.getGunId(gunItem), scopeId) right after local 10 (scopeId) is resolved in applyFirstPersonPositioningTransform
        MethodNode apt = findMethod(cn, "applyFirstPersonPositioningTransform", null);
        if (apt == null) throw new IllegalStateException("missing applyFirstPersonPositioningTransform");
        boolean didOptic = false;
        for (AbstractInsnNode n = apt.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isMethodInsn(n, Opcodes.INVOKESTATIC, "com/tacz/guns/api/DefaultAssets", "isEmptyAttachmentId", "(L" + ID + ";)Z")) {
                AbstractInsnNode pv = prevReal(n);
                if (pv instanceof VarInsnNode v && v.getOpcode() == Opcodes.ALOAD && v.var == 10) {
                    InsnList chk = new InsnList();
                    chk.add(new VarInsnNode(Opcodes.ALOAD, 6));
                    chk.add(new VarInsnNode(Opcodes.ALOAD, 2));
                    chk.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "com/tacz/guns/api/item/IGun", "getGunId", "(Lnet/minecraft/world/item/ItemStack;)L" + ID + ";", true));
                    chk.add(new VarInsnNode(Opcodes.ALOAD, 10));
                    chk.add(new MethodInsnNode(Opcodes.INVOKESTATIC, own, "oalgo$checkOpticChange", "(L" + ID + ";L" + ID + ";)V", false));
                    apt.instructions.insertBefore(pv, chk);
                    didOptic = true;
                    break;
                }
            }
        }
        if (!didOptic) throw new IllegalStateException("could not locate scopeId check in applyFirstPersonPositioningTransform");
        return true;
    }

    // 5. SecondOrderDynamics: reject non-finite targets in update(float)
    private static boolean patchSecondOrderDynamics(ClassNode cn) {
        MethodNode mn = findMethod(cn, "update", "(F)F");
        if (mn == null) throw new IllegalStateException("missing SecondOrderDynamics.update(F)F");
        LabelNode lFinite = new LabelNode();
        InsnList g = new InsnList();
        g.add(new VarInsnNode(Opcodes.FLOAD, 1));
        g.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Float", "isFinite", "(F)Z", false));
        g.add(new JumpInsnNode(Opcodes.IFNE, lFinite));
        g.add(new VarInsnNode(Opcodes.ALOAD, 0));
        g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "get", "()F", false));
        g.add(new InsnNode(Opcodes.FRETURN));
        g.add(lFinite);
        g.add(copyFrame(new Object[]{cn.name, Opcodes.FLOAT}, new Object[]{}));
        mn.instructions.insert(g);
        return true;
    }

    // 6. DisplayGunMeshGroup: tryRender returns false immediately so fallback renders display cases/pegboards
    private static boolean patchDisplayGunMeshGroup(ClassNode cn) {
        MethodNode mn = findMethod(cn, "tryRender", null);
        if (mn == null) throw new IllegalStateException("missing DisplayGunMeshGroup.tryRender");
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables.clear();
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));
        return true;
    }

    private static boolean isGunWrapFrameClean(MethodNode mn) {
        if (mn.tryCatchBlocks.isEmpty()) return false;
        LabelNode handler = mn.tryCatchBlocks.get(0).handler;
        for (AbstractInsnNode n = handler; n != null; n = n.getNext()) {
            if (n instanceof FrameNode fn) {
                return fn.local != null && fn.local.size() <= 19;
            }
            if (n.getType() != AbstractInsnNode.LABEL && n.getType() != AbstractInsnNode.LINE) break;
        }
        return false;
    }

    // 7. GunItemRendererWrapper: try/finally around pushPose..popPose in lambda$renderFirstPerson$0
    private static boolean patchGunItemRendererWrapper(ClassNode cn) {
        MethodNode mn = findMethod(cn, "lambda$renderFirstPerson$0", null);
        if (mn == null) throw new IllegalStateException("missing lambda$renderFirstPerson$0");
        // In-place repair path when upgrading an already-patched JAR whose handler frame included slot 19 (InteractionHand)
        if (hasMethod(cn, "oalgo$cleanupFirstPerson") && !mn.tryCatchBlocks.isEmpty()) {
            LabelNode handlerLbl = mn.tryCatchBlocks.get(0).handler;
            for (AbstractInsnNode n = handlerLbl; n != null; n = n.getNext()) {
                if (n instanceof FrameNode fn && fn.local != null && fn.local.size() > 19) {
                    Object[] trimmed = Arrays.copyOf(fn.local.toArray(), 19);
                    mn.instructions.set(fn, copyFrame(trimmed, new Object[]{"java/lang/Throwable"}));
                    return true;
                }
                if (n.getType() != AbstractInsnNode.LABEL && n.getType() != AbstractInsnNode.LINE) break;
            }
            return false;
        }
        MethodNode clean = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                "oalgo$cleanupFirstPerson",
                "(Lcom/tacz/guns/client/model/BedrockGunModel;ZLcom/mojang/blaze3d/vertex/PoseStack;)V",
                null, null);
        InsnList cli = clean.instructions;
        cli.add(new VarInsnNode(Opcodes.ALOAD, 0));
        cli.add(new VarInsnNode(Opcodes.ILOAD, 1));
        cli.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/tacz/guns/client/model/BedrockGunModel", "setRenderHand", "(Z)V", false));
        cli.add(new VarInsnNode(Opcodes.ALOAD, 2));
        cli.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/mojang/blaze3d/vertex/PoseStack", "popPose", "()V", false));
        cli.add(new VarInsnNode(Opcodes.ALOAD, 0));
        cli.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/tacz/guns/client/model/BedrockGunModel", "cleanAnimationTransform", "()V", false));
        cli.add(new InsnNode(Opcodes.ICONST_0));
        cli.add(new FieldInsnNode(Opcodes.PUTSTATIC, "com/tacz/guns/client/model/functional/MuzzleFlashRender", "isSelf", "Z"));
        cli.add(new InsnNode(Opcodes.ICONST_0));
        cli.add(new FieldInsnNode(Opcodes.PUTSTATIC, "com/tacz/guns/client/model/functional/ShellRender", "isSelf", "Z"));
        cli.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(clean);

        // Locate setRenderHand(Z) #1 (before render) and cleanup block at end (setRenderHand #2 .. RETURN)
        AbstractInsnNode firstSetHand = null, endSetHand = null;
        int prevHandVar = -1;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isMethodInsn(n, Opcodes.INVOKEVIRTUAL, "com/tacz/guns/client/model/BedrockGunModel", "setRenderHand", "(Z)V")) {
                if (firstSetHand == null) {
                    firstSetHand = n;
                } else {
                    endSetHand = n;
                    AbstractInsnNode pv = prevReal(n);
                    if (pv instanceof VarInsnNode v) prevHandVar = v.var;
                }
            }
        }
        if (firstSetHand == null || endSetHand == null || prevHandVar < 0) {
            throw new IllegalStateException("could not locate setRenderHand pair in lambda$renderFirstPerson$0");
        }
        // Only wrap the render+cacheMuzzle block where prevHandVar (18) is already initialized!
        // Plus add a pushPose/popPose safety handler from firstSetHand+1 .. endSetHand-2
        AbstractInsnNode tryStartInsn = firstSetHand.getNext();
        AbstractInsnNode endLoadModel = prevReal(prevReal(endSetHand)); // aload 9; iload 18; invokevirtual setRenderHand
        if (!(endLoadModel instanceof VarInsnNode v9 && v9.var == 9)) {
            throw new IllegalStateException("unexpected insn before end setRenderHand");
        }
        LabelNode lTryStart = new LabelNode(), lTryEnd = new LabelNode(), lCatch = new LabelNode();
        mn.instructions.insertBefore(tryStartInsn, lTryStart);
        mn.instructions.insertBefore(endLoadModel, lTryEnd);
        // Append catch block right after final RETURN
        AbstractInsnNode lastRet = mn.instructions.getLast();
        while (lastRet != null && lastRet.getOpcode() != Opcodes.RETURN) lastRet = lastRet.getPrevious();
        if (lastRet == null) throw new IllegalStateException("missing final RETURN");
        // Determine exact locals types at lTryEnd using Analyzer<BasicValue> on original would be complex;
        // instead use an inline Throwable handler storing to a fresh local slot >= mn.maxLocals?
        // Wait: with EXPAND_FRAMES, explicit F_NEW frame at lCatch needs exact locals matching tryStart.
        // Safer: move pushPose/popPose? Wait - check locals at endLoadModel by walking F_NEW frame before it!
        FrameNode nearestFrame = null;
        for (AbstractInsnNode n = endLoadModel; n != null; n = n.getPrevious()) {
            if (n instanceof FrameNode fn) { nearestFrame = fn; break; }
        }
        Object[] locals = nearestFrame != null && nearestFrame.local != null ? nearestFrame.local.toArray() : null;
        if (locals == null) throw new IllegalStateException("could not determine FrameNode locals for try/finally");
        // Trim frame strictly to slots initialized before lTryStart (0..prevHandVar, i.e., 0..18).
        // Slot 19 (InteractionHand) is assigned inside the try block and causes VerifyError if inherited!
        int keepLen = Math.min(locals.length, prevHandVar + 1);
        Object[] safeLocals = Arrays.copyOf(locals, keepLen);
        InsnList handler = new InsnList();
        handler.add(lCatch);
        handler.add(copyFrame(safeLocals, new Object[]{"java/lang/Throwable"}));
        int tSlot = mn.maxLocals;
        handler.add(new VarInsnNode(Opcodes.ASTORE, tSlot));
        handler.add(new VarInsnNode(Opcodes.ALOAD, 9));
        handler.add(new VarInsnNode(Opcodes.ILOAD, prevHandVar));
        handler.add(new VarInsnNode(Opcodes.ALOAD, 4));
        handler.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$cleanupFirstPerson", clean.desc, false));
        handler.add(new VarInsnNode(Opcodes.ALOAD, tSlot));
        handler.add(new InsnNode(Opcodes.ATHROW));
        mn.instructions.insert(lastRet, handler);
        mn.tryCatchBlocks.add(new TryCatchBlockNode(lTryStart, lTryEnd, lCatch, null));
        return true;
    }

    // 8. GunSmithTableItemRenderer: pushPose() + try/finally popPose() in lambda$renderByItem$1
    private static boolean patchGunSmithTableItemRenderer(ClassNode cn) {
        MethodNode mn = findMethod(cn, "lambda$renderByItem$1", null);
        if (mn == null) throw new IllegalStateException("missing lambda$renderByItem$1");
        LabelNode lStart = new LabelNode(), lEnd = new LabelNode(), lCatch = new LabelNode();
        InsnList pre = new InsnList();
        pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/mojang/blaze3d/vertex/PoseStack", "pushPose", "()V", false));
        pre.add(lStart);
        mn.instructions.insert(pre);
        AbstractInsnNode ret = mn.instructions.getLast();
        while (ret != null && ret.getOpcode() != Opcodes.RETURN) ret = ret.getPrevious();
        if (ret == null) throw new IllegalStateException("missing RETURN in lambda$renderByItem$1");
        InsnList post = new InsnList();
        post.add(lEnd);
        post.add(new VarInsnNode(Opcodes.ALOAD, 0));
        post.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/mojang/blaze3d/vertex/PoseStack", "popPose", "()V", false));
        mn.instructions.insertBefore(ret, post);
        InsnList catchBlk = new InsnList();
        catchBlk.add(lCatch);
        catchBlk.add(copyFrame(new Object[]{
                "com/mojang/blaze3d/vertex/PoseStack",
                "com/github/mcmodderanchor/simplebedrockmodel/v1/client/renderer/MultiBufferSource",
                Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{"java/lang/Throwable"}));
        catchBlk.add(new VarInsnNode(Opcodes.ASTORE, 4));
        catchBlk.add(new VarInsnNode(Opcodes.ALOAD, 0));
        catchBlk.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/mojang/blaze3d/vertex/PoseStack", "popPose", "()V", false));
        catchBlk.add(new VarInsnNode(Opcodes.ALOAD, 4));
        catchBlk.add(new InsnNode(Opcodes.ATHROW));
        mn.instructions.insert(ret, catchBlk);
        mn.tryCatchBlocks.add(new TryCatchBlockNode(lStart, lEnd, lCatch, null));
        return true;
    }

    // 9. GunPropertyDiagrams: 0x00CCCCCC -> 0xFFCCCCCC
    private static boolean patchGunPropertyDiagrams(ClassNode cn) {
        MethodNode mn = findMethod(cn, "lambda$draw$0", null);
        if (mn == null) throw new IllegalStateException("missing lambda$draw$0");
        boolean changed = false;
        for (AbstractInsnNode n : mn.instructions) {
            if (n instanceof LdcInsnNode l && l.cst instanceof Integer i && i == 13421772) {
                l.cst = Integer.valueOf(-3355444); // 0xFFCCCCCC
                changed = true;
            }
        }
        if (!changed) throw new IllegalStateException("could not find ldc 13421772");
        return true;
    }

    // 10. ClientGunTooltip: fix XP% integer division & /0
    private static boolean patchClientGunTooltip(ClassNode cn) {
        MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$xpPercent", "(II)F", null, null);
        InsnList hi = helper.instructions;
        LabelNode lZero = new LabelNode();
        hi.add(new VarInsnNode(Opcodes.ILOAD, 0));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 1));
        hi.add(new InsnNode(Opcodes.IADD));
        hi.add(new VarInsnNode(Opcodes.ISTORE, 2));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 2));
        hi.add(new JumpInsnNode(Opcodes.IFLE, lZero));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 0));
        hi.add(new InsnNode(Opcodes.I2F));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 2));
        hi.add(new InsnNode(Opcodes.I2F));
        hi.add(new InsnNode(Opcodes.FDIV));
        hi.add(new LdcInsnNode(100.0f));
        hi.add(new InsnNode(Opcodes.FMUL));
        hi.add(new InsnNode(Opcodes.FRETURN));
        hi.add(lZero);
        hi.add(copyFrame(new Object[]{Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
        hi.add(new InsnNode(Opcodes.FCONST_0));
        hi.add(new InsnNode(Opcodes.FRETURN));
        cn.methods.add(helper);

        boolean changed = false;
        for (MethodNode mn : cn.methods) {
            if (mn == helper) continue;
            for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
                if (n.getOpcode() == Opcodes.IDIV) {
                    AbstractInsnNode p1 = prevReal(n); // IADD
                    AbstractInsnNode p2 = p1 != null ? prevReal(p1) : null; // ILOAD 5
                    AbstractInsnNode p3 = p2 != null ? prevReal(p2) : null; // ILOAD 4
                    AbstractInsnNode nx1 = nextReal(n); // I2F
                    AbstractInsnNode nx2 = nx1 != null ? nextReal(nx1) : null; // LDC 100.0f
                    AbstractInsnNode nx3 = nx2 != null ? nextReal(nx2) : null; // FMUL
                    if (p1 != null && p1.getOpcode() == Opcodes.IADD
                            && p2 instanceof VarInsnNode v2 && v2.getOpcode() == Opcodes.ILOAD
                            && p3 instanceof VarInsnNode v3 && v3.getOpcode() == Opcodes.ILOAD
                            && nx1 != null && nx1.getOpcode() == Opcodes.I2F
                            && nx2 instanceof LdcInsnNode lc && lc.cst instanceof Float f && f == 100.0f
                            && nx3 != null && nx3.getOpcode() == Opcodes.FMUL) {
                        InsnList rep = new InsnList();
                        rep.add(new VarInsnNode(Opcodes.ILOAD, v3.var));
                        rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$xpPercent", "(II)F", false));
                        mn.instructions.insertBefore(p3, rep);
                        mn.instructions.remove(p3);
                        mn.instructions.remove(p2);
                        mn.instructions.remove(p1);
                        mn.instructions.remove(n);
                        mn.instructions.remove(nx1);
                        mn.instructions.remove(nx2);
                        mn.instructions.remove(nx3);
                        changed = true;
                        break;
                    }
                }
            }
            if (changed) break;
        }
        if (!changed) throw new IllegalStateException("could not find XP% idiv pattern in ClientGunTooltip");
        return true;
    }

    // 11. CreativeModeInventoryScreenMixin: restore tacz$scrollPackFilters
    private static boolean patchCreativeMixin(ClassNode cn) {
        MethodNode mn = findMethod(cn, "tacz$scrollPackFilters", "(DDDDLorg/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable;)V");
        if (mn == null) throw new IllegalStateException("missing tacz$scrollPackFilters");
        mn.instructions.clear(); mn.tryCatchBlocks.clear(); mn.localVariables.clear();
        InsnList il = mn.instructions;
        LabelNode lRet = new LabelNode();
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "tacz$packFilters", "Lcom/tacz/guns/client/gui/components/CreativePackFilters;"));
        il.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "tacz$packFilters", "Lcom/tacz/guns/client/gui/components/CreativePackFilters;"));
        il.add(new VarInsnNode(Opcodes.DLOAD, 1)); // mouseX
        il.add(new VarInsnNode(Opcodes.DLOAD, 3)); // mouseY
        il.add(new VarInsnNode(Opcodes.DLOAD, 7)); // scrollY
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/tacz/guns/client/gui/components/CreativePackFilters", "mouseScrolled", "(DDD)Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, lRet));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9)); // cir
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/lang/Boolean", "TRUE", "Ljava/lang/Boolean;"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "org/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable", "setReturnValue", "(Ljava/lang/Object;)V", false));
        il.add(lRet);
        il.add(copyFrame(new Object[]{cn.name, Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE, Opcodes.DOUBLE, "org/spongepowered/asm/mixin/injection/callback/CallbackInfoReturnable"}, new Object[]{}));
        il.add(new InsnNode(Opcodes.RETURN));
        return true;
    }

    // 12. GunSmithTableMenu: accumulate overlapping ingredient slot deductions
    private static boolean patchGunSmithTableMenu(ClassNode cn) {
        // Add helper: private static int oalgo$reserveSlot(Int2IntArrayMap map, int slot, int stackCount, int neededMore)
        // Returns take count (0 if slot fully reserved already), updates map[slot] = reserved + take.
        String mapType = "it/unimi/dsi/fastutil/ints/Int2IntArrayMap";
        MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC,
                "oalgo$reserveSlot", "(L" + mapType + ";III)I", null, null);
        InsnList hi = helper.instructions;
        LabelNode lHas = new LabelNode(), lZero = new LabelNode(), lTakeAll = new LabelNode();
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 1));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, mapType, "get", "(I)I", false));
        hi.add(new VarInsnNode(Opcodes.ISTORE, 4)); // reserved
        hi.add(new VarInsnNode(Opcodes.ILOAD, 2));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 4));
        hi.add(new InsnNode(Opcodes.ISUB));
        hi.add(new VarInsnNode(Opcodes.ISTORE, 5)); // avail
        hi.add(new VarInsnNode(Opcodes.ILOAD, 5));
        hi.add(new JumpInsnNode(Opcodes.IFGT, lHas));
        hi.add(new InsnNode(Opcodes.ICONST_0));
        hi.add(new InsnNode(Opcodes.IRETURN));
        hi.add(lHas);
        hi.add(copyFrame(new Object[]{mapType, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 5));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 3));
        hi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "min", "(II)I", false));
        hi.add(new VarInsnNode(Opcodes.ISTORE, 6)); // take
        hi.add(new VarInsnNode(Opcodes.ILOAD, 6));
        hi.add(new JumpInsnNode(Opcodes.IFLE, lZero));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 1));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 4));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 6));
        hi.add(new InsnNode(Opcodes.IADD));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, mapType, "put", "(II)I", false));
        hi.add(new InsnNode(Opcodes.POP));
        hi.add(lZero);
        hi.add(copyFrame(new Object[]{mapType, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 6));
        hi.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(helper);

        MethodNode mn = findMethod(cn, "lambda$doCraft$0", null);
        if (mn == null) throw new IllegalStateException("missing lambda$doCraft$0");
        // Find the `iload 8; iload 11; iadd; istore 8` inside the matching branch, and replace through the second put/pop before `goto 168`
        AbstractInsnNode startNode = null, continueLabel = null, breakLabel = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode v && v.getOpcode() == Opcodes.ILOAD && v.var == 8) {
                AbstractInsnNode n1 = nextReal(n);
                AbstractInsnNode n2 = n1 != null ? nextReal(n1) : null;
                AbstractInsnNode n3 = n2 != null ? nextReal(n2) : null;
                if (n1 instanceof VarInsnNode v1 && v1.getOpcode() == Opcodes.ILOAD && v1.var == 11
                        && n2 != null && n2.getOpcode() == Opcodes.IADD
                        && n3 instanceof VarInsnNode v3 && v3.getOpcode() == Opcodes.ISTORE && v3.var == 8) {
                    startNode = n;
                    // Walk forward to find `goto continueLabel` and `goto breakLabel`
                    AbstractInsnNode cur = n3.getNext();
                    while (cur != null && (continueLabel == null || breakLabel == null)) {
                        if (cur instanceof JumpInsnNode j && j.getOpcode() == Opcodes.GOTO) {
                            if (continueLabel == null) continueLabel = j.label;
                            else breakLabel = j.label;
                        }
                        cur = cur.getNext();
                    }
                    break;
                }
            }
        }
        if (startNode == null || continueLabel == null || breakLabel == null) {
            throw new IllegalStateException("could not locate slot reservation block in lambda$doCraft$0");
        }
        // Remove all non-label instructions strictly from startNode up to (but not including) continueLabel
        // and drop stale debug localVariables entry for removed local 12 (overflow).
        AbstractInsnNode cur = startNode;
        while (cur != null && cur != continueLabel) {
            AbstractInsnNode nx = cur.getNext();
            if (cur.getType() != AbstractInsnNode.LABEL) {
                mn.instructions.remove(cur);
            }
            cur = nx;
        }
        mn.localVariables.clear();
        InsnList rep = new InsnList();
        rep.add(new VarInsnNode(Opcodes.ALOAD, 4)); // recordCount
        rep.add(new VarInsnNode(Opcodes.ILOAD, 9)); // slot
        rep.add(new VarInsnNode(Opcodes.ILOAD, 11)); // stackCount
        rep.add(new VarInsnNode(Opcodes.ALOAD, 7)); // ingredient
        rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/tacz/guns/crafting/GunSmithTableIngredient", "getCount", "()I", false));
        rep.add(new VarInsnNode(Opcodes.ILOAD, 8)); // count
        rep.add(new InsnNode(Opcodes.ISUB)); // neededMore
        rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$reserveSlot", helper.desc, false));
        rep.add(new VarInsnNode(Opcodes.ILOAD, 8));
        rep.add(new InsnNode(Opcodes.IADD));
        rep.add(new VarInsnNode(Opcodes.ISTORE, 8));
        rep.add(new VarInsnNode(Opcodes.ILOAD, 8));
        rep.add(new VarInsnNode(Opcodes.ALOAD, 7));
        rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/tacz/guns/crafting/GunSmithTableIngredient", "getCount", "()I", false));
        rep.add(new JumpInsnNode(Opcodes.IF_ICMPGE, (LabelNode) breakLabel));
        mn.instructions.insertBefore(continueLabel, rep);
        return true;
    }

    // 13. AmmoBoxItem: guard needCount <= 0 + only play insert sound when ammo increased
    private static boolean patchAmmoBoxItem(ClassNode cn) {
        MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$needsAmmo", "(I)Z", null, null);
        helper.instructions.add(new VarInsnNode(Opcodes.ILOAD, 0));
        LabelNode lTrue = new LabelNode();
        helper.instructions.add(new JumpInsnNode(Opcodes.IFGT, lTrue));
        helper.instructions.add(new InsnNode(Opcodes.ICONST_0));
        helper.instructions.add(new InsnNode(Opcodes.IRETURN));
        helper.instructions.add(lTrue);
        helper.instructions.add(copyFrame(new Object[]{Opcodes.INTEGER}, new Object[]{}));
        helper.instructions.add(new InsnNode(Opcodes.ICONST_1));
        helper.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(helper);

        // In lambda$overrideStackedOnOther$1: right after `istore 9` (needCount), return if !oalgo$needsAmmo(needCount)
        MethodNode lam = findMethod(cn, "lambda$overrideStackedOnOther$1", null);
        if (lam == null) throw new IllegalStateException("missing lambda$overrideStackedOnOther$1");
        boolean didLam = false;
        for (AbstractInsnNode n : lam.instructions) {
            if (n instanceof VarInsnNode v && v.getOpcode() == Opcodes.ISTORE && v.var == 9) {
                LabelNode lCont = new LabelNode();
                InsnList g = new InsnList();
                g.add(new VarInsnNode(Opcodes.ILOAD, 9));
                g.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$needsAmmo", "(I)Z", false));
                g.add(new JumpInsnNode(Opcodes.IFNE, lCont));
                g.add(new InsnNode(Opcodes.RETURN));
                g.add(lCont);
                g.add(copyFrame(new Object[]{cn.name, "net/minecraft/world/item/ItemStack", "net/minecraft/world/inventory/Slot",
                        "net/minecraft/world/item/ItemStack", "net/minecraft/world/entity/player/Player",
                        "com/tacz/guns/resource/index/CommonAmmoIndex",
                        Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER, Opcodes.INTEGER}, new Object[]{}));
                lam.instructions.insert(n, g);
                didLam = true;
                break;
            }
        }
        if (!didLam) throw new IllegalStateException("could not find istore 9 (needCount) in AmmoBoxItem lambda");

        // In overrideStackedOnOther: capture beforeCount = getAmmoCount(ammoBox) before ifPresent, only playInsertSound if after > before
        MethodNode ov = findMethod(cn, "overrideStackedOnOther", null);
        if (ov == null) throw new IllegalStateException("missing overrideStackedOnOther");
        AbstractInsnNode playCall = null;
        for (AbstractInsnNode n : ov.instructions) {
            if (isMethodInsn(n, Opcodes.INVOKEVIRTUAL, cn.name, "playInsertSound", "(Lnet/minecraft/world/entity/Entity;)V")) {
                playCall = n;
                break;
            }
        }
        if (playCall == null) throw new IllegalStateException("missing playInsertSound call");
        AbstractInsnNode ifPresent = null;
        for (AbstractInsnNode n = playCall; n != null; n = n.getPrevious()) {
            if (isMethodInsn(n, Opcodes.INVOKEVIRTUAL, "java/util/Optional", "ifPresent", "(Ljava/util/function/Consumer;)V")) {
                ifPresent = n;
                break;
            }
        }
        if (ifPresent == null) throw new IllegalStateException("missing ifPresent call before playInsertSound");
        // Find `aload 8; invokestatic getCommonAmmoIndex` right before ifPresent args
        AbstractInsnNode beforeGet = ifPresent;
        while (beforeGet != null && !isMethodInsn(beforeGet, Opcodes.INVOKESTATIC, "com/tacz/guns/api/TimelessAPI", "getCommonAmmoIndex", null)) {
            beforeGet = beforeGet.getPrevious();
        }
        beforeGet = beforeGet != null ? prevReal(beforeGet) : null; // aload 8
        if (beforeGet == null) throw new IllegalStateException("could not anchor beforeCount in overrideStackedOnOther");
        int bSlot = ov.maxLocals;
        InsnList pre = new InsnList();
        pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
        pre.add(new VarInsnNode(Opcodes.ALOAD, 1));
        pre.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getAmmoCount", "(Lnet/minecraft/world/item/ItemStack;)I", false));
        pre.add(new VarInsnNode(Opcodes.ISTORE, bSlot));
        ov.instructions.insertBefore(beforeGet, pre);

        LabelNode lNoSnd = new LabelNode();
        AbstractInsnNode loadThisForSnd = prevReal(prevReal(playCall)); // aload 0; aload 4; invokevirtual playInsertSound
        InsnList chk = new InsnList();
        chk.add(new VarInsnNode(Opcodes.ALOAD, 0));
        chk.add(new VarInsnNode(Opcodes.ALOAD, 1));
        chk.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getAmmoCount", "(Lnet/minecraft/world/item/ItemStack;)I", false));
        chk.add(new VarInsnNode(Opcodes.ILOAD, bSlot));
        chk.add(new JumpInsnNode(Opcodes.IF_ICMPLE, lNoSnd));
        ov.instructions.insertBefore(loadThisForSnd, chk);
        InsnList after = new InsnList();
        after.add(lNoSnd);
        after.add(copyFrame(new Object[]{cn.name, "net/minecraft/world/item/ItemStack", "net/minecraft/world/inventory/Slot",
                "net/minecraft/world/inventory/ClickAction", "net/minecraft/world/entity/player/Player",
                "net/minecraft/world/item/ItemStack", "net/minecraft/resources/Identifier",
                Opcodes.TOP, "net/minecraft/resources/Identifier"}, new Object[]{}));
        // Overwrite tail after playInsertSound to return false when nothing inserted
        AbstractInsnNode ic1 = nextReal(playCall);
        AbstractInsnNode ir = ic1 != null ? nextReal(ic1) : null;
        if (ic1 == null || ic1.getOpcode() != Opcodes.ICONST_1 || ir == null || ir.getOpcode() != Opcodes.IRETURN) {
            throw new IllegalStateException("unexpected tail after playInsertSound");
        }
        after.add(new InsnNode(Opcodes.ICONST_0));
        after.add(new InsnNode(Opcodes.IRETURN));
        ov.instructions.insert(ir, after);
        return true;
    }

    // 14. Packet slot bounds helper + application
    private static void addValidSlotHelper(ClassNode cn) {
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$validSlot", "(Lnet/minecraft/world/entity/player/Inventory;I)Z", null, null);
        InsnList hi = h.instructions;
        LabelNode lBad = new LabelNode();
        hi.add(new VarInsnNode(Opcodes.ILOAD, 1));
        hi.add(new JumpInsnNode(Opcodes.IFLT, lBad));
        hi.add(new VarInsnNode(Opcodes.ILOAD, 1));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/player/Inventory", "getContainerSize", "()I", false));
        hi.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lBad));
        hi.add(new InsnNode(Opcodes.ICONST_1));
        hi.add(new InsnNode(Opcodes.IRETURN));
        hi.add(lBad);
        hi.add(copyFrame(new Object[]{"net/minecraft/world/entity/player/Inventory", Opcodes.INTEGER}, new Object[]{}));
        hi.add(new InsnNode(Opcodes.ICONST_0));
        hi.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(h);
    }

    private static boolean patchPacketSlotGuard(ClassNode cn, String methodName, String[] fieldNames, boolean pktIsArg0) {
        addValidSlotHelper(cn);
        MethodNode mn = findMethod(cn, methodName, null);
        if (mn == null) throw new IllegalStateException("missing " + methodName + " in " + cn.name);
        int pktVar = pktIsArg0 ? 0 : 1;
        // Find `invokevirtual ServerPlayer.getInventory() -> astore invVar`
        AbstractInsnNode invStore = null;
        int invVar = -1;
        for (AbstractInsnNode n : mn.instructions) {
            if (isMethodInsn(n, Opcodes.INVOKEVIRTUAL, "net/minecraft/server/level/ServerPlayer", "getInventory", "()Lnet/minecraft/world/entity/player/Inventory;")) {
                AbstractInsnNode nx = nextReal(n);
                if (nx instanceof VarInsnNode v && v.getOpcode() == Opcodes.ASTORE) {
                    invStore = nx;
                    invVar = v.var;
                    break;
                }
            }
        }
        if (invStore == null) throw new IllegalStateException("missing getInventory() astore in " + cn.name + "." + methodName);
        Object[] locals = pktIsArg0
                ? new Object[]{cn.name, "net/minecraft/server/level/ServerPlayer", "net/minecraft/world/entity/player/Inventory"}
                : new Object[]{"net/neoforged/neoforge/network/handling/IPayloadContext", cn.name, "net/minecraft/server/level/ServerPlayer", "net/minecraft/world/entity/player/Inventory"};
        InsnList g = new InsnList();
        for (String f : fieldNames) {
            LabelNode lOk = new LabelNode();
            g.add(new VarInsnNode(Opcodes.ALOAD, invVar));
            g.add(new VarInsnNode(Opcodes.ALOAD, pktVar));
            g.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, f, "I"));
            g.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$validSlot", "(Lnet/minecraft/world/entity/player/Inventory;I)Z", false));
            g.add(new JumpInsnNode(Opcodes.IFNE, lOk));
            g.add(new InsnNode(Opcodes.RETURN));
            g.add(lOk);
            g.add(copyFrame(locals, new Object[]{}));
        }
        mn.instructions.insert(invStore, g);
        return true;
    }

    private static boolean patchPacketLaserColor(ClassNode cn) {
        // Also guard isServerbound() in handle() and player == null in lambda$handle$0
        MethodNode h = findMethod(cn, "handle", null);
        if (h == null) throw new IllegalStateException("missing handle in ClientMessageLaserColor");
        LabelNode lOkFlow = new LabelNode();
        InsnList fg = new InsnList();
        fg.add(new VarInsnNode(Opcodes.ALOAD, 1));
        fg.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/neoforged/neoforge/network/handling/IPayloadContext", "flow", "()Lnet/minecraft/network/protocol/PacketFlow;", true));
        fg.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/network/protocol/PacketFlow", "isServerbound", "()Z", false));
        fg.add(new JumpInsnNode(Opcodes.IFNE, lOkFlow));
        fg.add(new InsnNode(Opcodes.RETURN));
        fg.add(lOkFlow);
        fg.add(copyFrame(new Object[]{cn.name, "net/neoforged/neoforge/network/handling/IPayloadContext"}, new Object[]{}));
        h.instructions.insert(fg);

        MethodNode lam = findMethod(cn, "lambda$handle$0", null);
        if (lam == null) throw new IllegalStateException("missing lambda$handle$0 in ClientMessageLaserColor");
        for (AbstractInsnNode n : lam.instructions) {
            if (n instanceof VarInsnNode v && v.getOpcode() == Opcodes.ASTORE && v.var == 2) {
                LabelNode lNonNull = new LabelNode();
                InsnList ng = new InsnList();
                ng.add(new VarInsnNode(Opcodes.ALOAD, 2));
                ng.add(new JumpInsnNode(Opcodes.IFNONNULL, lNonNull));
                ng.add(new InsnNode(Opcodes.RETURN));
                ng.add(lNonNull);
                ng.add(copyFrame(new Object[]{"net/neoforged/neoforge/network/handling/IPayloadContext", cn.name, "net/minecraft/server/level/ServerPlayer"}, new Object[]{}));
                lam.instructions.insert(n, ng);
                break;
            }
        }
        return patchPacketSlotGuard(cn, "lambda$handle$0", new String[]{"gunSlotIndex"}, false);
    }

    // 15. PlayerRespawnEvent: null-guard getGunIndex() before both .getGunData() calls
    private static boolean patchPlayerRespawnEvent(ClassNode cn) {
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$hasGunIndex",
                "(Lcom/tacz/guns/item/ModernKineticGunScriptAPI;)Z", null, null);
        LabelNode lNull = new LabelNode();
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/tacz/guns/item/ModernKineticGunScriptAPI", "getGunIndex", "()Lcom/tacz/guns/resource/index/CommonGunIndex;", false));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lNull));
        h.instructions.add(new InsnNode(Opcodes.ICONST_1));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        h.instructions.add(lNull);
        h.instructions.add(copyFrame(new Object[]{"com/tacz/guns/item/ModernKineticGunScriptAPI"}, new Object[]{}));
        h.instructions.add(new InsnNode(Opcodes.ICONST_0));
        h.instructions.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(h);

        MethodNode mn = findMethod(cn, "lambda$onPlayerRespawn$0", null);
        if (mn == null) throw new IllegalStateException("missing lambda$onPlayerRespawn$0");
        boolean patched = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isMethodInsn(n, Opcodes.INVOKEVIRTUAL, "com/tacz/guns/item/ModernKineticGunScriptAPI", "setShooter", "(Lnet/minecraft/world/entity/LivingEntity;)V")) {
                LabelNode lOk = new LabelNode();
                InsnList g = new InsnList();
                g.add(new VarInsnNode(Opcodes.ALOAD, 2));
                g.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$hasGunIndex", h.desc, false));
                g.add(new JumpInsnNode(Opcodes.IFNE, lOk));
                g.add(new InsnNode(Opcodes.RETURN));
                g.add(lOk);
                g.add(copyFrame(new Object[]{"net/minecraft/server/level/ServerPlayer", "net/minecraft/world/item/ItemStack", "com/tacz/guns/item/ModernKineticGunScriptAPI"}, new Object[]{}));
                mn.instructions.insert(n, g);
                patched = true;
                break;
            }
        }
        if (!patched) throw new IllegalStateException("could not find setShooter in lambda$onPlayerRespawn$0");
        return true;
    }

    // 16. LivingEntityAim: safe aimTime fdiv + zero sprintTimeS on off-gun early returns
    private static boolean patchLivingEntityAim(ClassNode cn) {
        MethodNode sad = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$safeAimDelta", "(JF)F", null, null);
        LabelNode lPos = new LabelNode();
        sad.instructions.add(new VarInsnNode(Opcodes.FLOAD, 2));
        sad.instructions.add(new InsnNode(Opcodes.FCONST_0));
        sad.instructions.add(new InsnNode(Opcodes.FCMPL));
        sad.instructions.add(new JumpInsnNode(Opcodes.IFGT, lPos));
        sad.instructions.add(new InsnNode(Opcodes.FCONST_1));
        sad.instructions.add(new InsnNode(Opcodes.FRETURN));
        sad.instructions.add(lPos);
        sad.instructions.add(copyFrame(new Object[]{Opcodes.LONG, Opcodes.FLOAT}, new Object[]{}));
        sad.instructions.add(new VarInsnNode(Opcodes.LLOAD, 0));
        sad.instructions.add(new InsnNode(Opcodes.L2F));
        sad.instructions.add(new VarInsnNode(Opcodes.FLOAD, 2));
        sad.instructions.add(new LdcInsnNode(1000.0f));
        sad.instructions.add(new InsnNode(Opcodes.FMUL));
        sad.instructions.add(new InsnNode(Opcodes.FDIV));
        sad.instructions.add(new InsnNode(Opcodes.FRETURN));
        cn.methods.add(sad);

        MethodNode cs = new MethodNode(Opcodes.ACC_PRIVATE, "oalgo$clearSprint", "()V", null, null);
        cs.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        cs.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "data", "Lcom/tacz/guns/entity/shooter/ShooterDataHolder;"));
        cs.instructions.add(new InsnNode(Opcodes.FCONST_0));
        cs.instructions.add(new FieldInsnNode(Opcodes.PUTFIELD, "com/tacz/guns/entity/shooter/ShooterDataHolder", "sprintTimeS", "F"));
        cs.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(cs);

        MethodNode tap = findMethod(cn, "tickAimingProgress", "()V");
        if (tap == null) throw new IllegalStateException("missing tickAimingProgress");
        boolean didDiv = false;
        for (AbstractInsnNode n = tap.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.FDIV) {
                AbstractInsnNode p1 = prevReal(n); // FMUL
                AbstractInsnNode p2 = p1 != null ? prevReal(p1) : null; // LDC 1000f
                AbstractInsnNode p3 = p2 != null ? prevReal(p2) : null; // FLOAD 6
                AbstractInsnNode p4 = p3 != null ? prevReal(p3) : null; // L2F
                if (p1 != null && p1.getOpcode() == Opcodes.FMUL
                        && p3 instanceof VarInsnNode v && v.getOpcode() == Opcodes.FLOAD
                        && p4 != null && p4.getOpcode() == Opcodes.L2F) {
                    InsnList rep = new InsnList();
                    rep.add(new VarInsnNode(Opcodes.FLOAD, v.var));
                    rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$safeAimDelta", sad.desc, false));
                    tap.instructions.insertBefore(p4, rep);
                    tap.instructions.remove(p4);
                    tap.instructions.remove(p3);
                    tap.instructions.remove(p2);
                    tap.instructions.remove(p1);
                    tap.instructions.remove(n);
                    didDiv = true;
                    break;
                }
            }
        }
        if (!didDiv) throw new IllegalStateException("could not find aimTime fdiv in tickAimingProgress");

        MethodNode ts = findMethod(cn, "tickSprint", "()V");
        if (ts == null) throw new IllegalStateException("missing tickSprint");
        int patched = 0;
        for (AbstractInsnNode n = ts.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.RETURN && n.getNext() != null) {
                AbstractInsnNode pv = prevReal(n);
                if (pv instanceof JumpInsnNode && (pv.getOpcode() == Opcodes.IFNONNULL)) {
                    InsnList clr = new InsnList();
                    clr.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    clr.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "oalgo$clearSprint", "()V", false));
                    ts.instructions.insertBefore(n, clr);
                    patched++;
                }
            }
        }
        if (patched == 0) throw new IllegalStateException("could not locate off-gun returns in tickSprint");
        return true;
    }

    // 17. LocalPlayerAim: guard aimTime <= 0.0f before fdiv
    private static boolean patchLocalPlayerAim(ClassNode cn) {
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$safeAlphaProgress", "(JF)F", null, null);
        LabelNode lPos = new LabelNode();
        h.instructions.add(new VarInsnNode(Opcodes.FLOAD, 2));
        h.instructions.add(new InsnNode(Opcodes.FCONST_0));
        h.instructions.add(new InsnNode(Opcodes.FCMPL));
        h.instructions.add(new JumpInsnNode(Opcodes.IFGT, lPos));
        h.instructions.add(new InsnNode(Opcodes.FCONST_1));
        h.instructions.add(new InsnNode(Opcodes.FRETURN));
        h.instructions.add(lPos);
        h.instructions.add(copyFrame(new Object[]{Opcodes.LONG, Opcodes.FLOAT}, new Object[]{}));
        h.instructions.add(new VarInsnNode(Opcodes.LLOAD, 0));
        h.instructions.add(new InsnNode(Opcodes.L2F));
        h.instructions.add(new VarInsnNode(Opcodes.FLOAD, 2));
        h.instructions.add(new LdcInsnNode(1000.0f));
        h.instructions.add(new InsnNode(Opcodes.FMUL));
        h.instructions.add(new InsnNode(Opcodes.FDIV));
        h.instructions.add(new InsnNode(Opcodes.FRETURN));
        cn.methods.add(h);

        MethodNode mn = findMethod(cn, "getAlphaProgress", null);
        if (mn == null) throw new IllegalStateException("missing getAlphaProgress");
        boolean changed = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == Opcodes.FDIV) {
                AbstractInsnNode p1 = prevReal(n); // FMUL
                AbstractInsnNode p2 = p1 != null ? prevReal(p1) : null; // LDC 1000f
                AbstractInsnNode p3 = p2 != null ? prevReal(p2) : null; // FLOAD 2
                AbstractInsnNode p4 = p3 != null ? prevReal(p3) : null; // L2F
                if (p1 != null && p1.getOpcode() == Opcodes.FMUL
                        && p3 instanceof VarInsnNode v && v.getOpcode() == Opcodes.FLOAD
                        && p4 != null && p4.getOpcode() == Opcodes.L2F) {
                    InsnList rep = new InsnList();
                    rep.add(new VarInsnNode(Opcodes.FLOAD, v.var));
                    rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$safeAlphaProgress", h.desc, false));
                    mn.instructions.insertBefore(p4, rep);
                    mn.instructions.remove(p4);
                    mn.instructions.remove(p3);
                    mn.instructions.remove(p2);
                    mn.instructions.remove(p1);
                    mn.instructions.remove(n);
                    changed = true;
                    break;
                }
            }
        }
        if (!changed) throw new IllegalStateException("could not find aimTime fdiv in getAlphaProgress");
        return true;
    }

    // 18. EntityUtil: findEntitiesOnPath uses isPassengerOfSameVehicle(owner) instead of getVehicle().equals(...)
    private static boolean patchEntityUtil(ClassNode cn) {
        MethodNode mn = findMethod(cn, "findEntitiesOnPath", null);
        if (mn == null) throw new IllegalStateException("missing findEntitiesOnPath");
        boolean changed = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isMethodInsn(n, Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Entity", "getVehicle", "()Lnet/minecraft/world/entity/Entity;")) {
                AbstractInsnNode nx = nextReal(n);
                if (isMethodInsn(nx, Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Entity", "equals", "(Ljava/lang/Object;)Z")) {
                    mn.instructions.remove(n);
                    mn.instructions.set(nx, new MethodInsnNode(Opcodes.INVOKEVIRTUAL,
                            "net/minecraft/world/entity/Entity", "isPassengerOfSameVehicle",
                            "(Lnet/minecraft/world/entity/Entity;)Z", false));
                    changed = true;
                    break;
                }
            }
        }
        if (!changed) throw new IllegalStateException("could not locate getVehicle().equals in findEntitiesOnPath");
        return true;
    }

    // 19. SoundPlayManager: guard entity != null before entity.getId()
    private static boolean patchSoundPlayManager(ClassNode cn) {
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$limitIfEntity",
                "(Lnet/minecraft/client/Minecraft;Lnet/minecraft/world/entity/Entity;L" + ID + ";I)V", null, null);
        LabelNode lRet = new LabelNode();
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Entity", "getId", "()I", false));
        h.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        h.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
        h.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "limitConcurrentGunSound",
                "(Lnet/minecraft/client/Minecraft;IL" + ID + ";I)V", false));
        h.instructions.add(lRet);
        h.instructions.add(copyFrame(new Object[]{"net/minecraft/client/Minecraft", "net/minecraft/world/entity/Entity", ID, Opcodes.INTEGER}, new Object[]{}));
        h.instructions.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(h);

        MethodNode mn = findMethod(cn, "playClientSound",
                "(Lnet/minecraft/world/entity/Entity;L" + ID + ";FFIZIZZ)Lcom/tacz/guns/client/sound/GunSoundInstance;");
        if (mn == null) throw new IllegalStateException("missing playClientSound Identifier overload");
        boolean changed = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isMethodInsn(n, Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/Entity", "getId", "()I")) {
                AbstractInsnNode nx = n;
                while (nx != null && !isMethodInsn(nx, Opcodes.INVOKESTATIC, cn.name, "limitConcurrentGunSound", null)) {
                    nx = nx.getNext();
                }
                if (nx != null) {
                    mn.instructions.remove(n);
                    mn.instructions.set(nx, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$limitIfEntity", h.desc, false));
                    changed = true;
                    break;
                }
            }
        }
        if (!changed) throw new IllegalStateException("could not find entity.getId()/limitConcurrentGunSound in SoundPlayManager");
        return true;
    }

    // 20. CameraSetupEvent: clamp recoil pitch to [-90f, 90f] via java.lang.Math.clamp(FFF)F
    private static boolean patchCameraSetupEvent(ClassNode cn) {
        MethodNode mn = findMethod(cn, "applyCameraRecoil", null);
        if (mn == null) throw new IllegalStateException("missing applyCameraRecoil");
        boolean upgraded = false;
        for (AbstractInsnNode n : mn.instructions) {
            if (isMethodInsn(n, Opcodes.INVOKESTATIC, "net/minecraft/util/Mth", "clamp", "(FFF)F")) {
                ((MethodInsnNode) n).owner = "java/lang/Math";
                upgraded = true;
            }
        }
        if (upgraded) return true;
        boolean changed = false;
        for (AbstractInsnNode n : mn.instructions) {
            if (isMethodInsn(n, Opcodes.INVOKEVIRTUAL, "net/minecraft/client/player/LocalPlayer", "setXRot", "(F)V")) {
                InsnList cl = new InsnList();
                cl.add(new LdcInsnNode(-90.0f));
                cl.add(new LdcInsnNode(90.0f));
                cl.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "clamp", "(FFF)F", false));
                mn.instructions.insertBefore(n, cl);
                changed = true;
                break;
            }
        }
        if (!changed) throw new IllegalStateException("missing setXRot in applyCameraRecoil");
        return true;
    }

    // 21. GunSoundAngerEvent: check resolved SilenceModifier value instead of bare containsKey
    private static boolean patchGunSoundAngerEvent(ClassNode cn) {
        String modMap = "java/util/Map";
        String silId = "com/tacz/guns/resource/modifier/custom/SilenceModifier";
        String jp = "com/tacz/guns/api/modifier/JsonProperty";
        String pair = "it/unimi/dsi/fastutil/Pair";
        String mod = "com/tacz/guns/resource/pojo/data/attachment/Modifier";
        MethodNode h = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$isActiveSilence", "(L" + modMap + ";)Z", null, null);
        InsnList hi = h.instructions;
        LabelNode lFalse = new LabelNode(), lCheckLeft = new LabelNode(), lTrue = new LabelNode();
        hi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        hi.add(new FieldInsnNode(Opcodes.GETSTATIC, silId, "ID", "Ljava/lang/String;"));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, modMap, "get", "(Ljava/lang/Object;)Ljava/lang/Object;", true));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 1));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new TypeInsnNode(Opcodes.INSTANCEOF, jp));
        hi.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        hi.add(new TypeInsnNode(Opcodes.CHECKCAST, jp));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, jp, "getValue", "()Ljava/lang/Object;", false));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 2));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hi.add(new TypeInsnNode(Opcodes.INSTANCEOF, pair));
        hi.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 2));
        hi.add(new TypeInsnNode(Opcodes.CHECKCAST, pair));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 3));
        hi.add(new FieldInsnNode(Opcodes.GETSTATIC, "java/lang/Boolean", "TRUE", "Ljava/lang/Boolean;"));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, pair, "right", "()Ljava/lang/Object;", true));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Boolean", "equals", "(Ljava/lang/Object;)Z", false));
        hi.add(new JumpInsnNode(Opcodes.IFNE, lTrue));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 3));
        hi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, pair, "left", "()Ljava/lang/Object;", true));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 4));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        hi.add(new TypeInsnNode(Opcodes.INSTANCEOF, mod));
        hi.add(new JumpInsnNode(Opcodes.IFEQ, lFalse));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 4));
        hi.add(new TypeInsnNode(Opcodes.CHECKCAST, mod));
        hi.add(new VarInsnNode(Opcodes.ASTORE, 5));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 5));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, mod, "getAddend", "()D", false));
        hi.add(new InsnNode(Opcodes.DCONST_0));
        hi.add(new InsnNode(Opcodes.DCMPG));
        hi.add(new JumpInsnNode(Opcodes.IFLT, lTrue));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 5));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, mod, "getPercent", "()D", false));
        hi.add(new InsnNode(Opcodes.DCONST_0));
        hi.add(new InsnNode(Opcodes.DCMPG));
        hi.add(new JumpInsnNode(Opcodes.IFLT, lTrue));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 5));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, mod, "getMultiplier", "()D", false));
        hi.add(new InsnNode(Opcodes.DCONST_0));
        hi.add(new InsnNode(Opcodes.DCMPL));
        hi.add(new JumpInsnNode(Opcodes.IFLE, lFalse));
        hi.add(new VarInsnNode(Opcodes.ALOAD, 5));
        hi.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, mod, "getMultiplier", "()D", false));
        hi.add(new InsnNode(Opcodes.DCONST_1));
        hi.add(new InsnNode(Opcodes.DCMPG));
        hi.add(new JumpInsnNode(Opcodes.IFLT, lTrue));
        hi.add(lFalse);
        hi.add(copyFrame(new Object[]{modMap}, new Object[]{}));
        hi.add(new InsnNode(Opcodes.ICONST_0));
        hi.add(new InsnNode(Opcodes.IRETURN));
        hi.add(lTrue);
        hi.add(copyFrame(new Object[]{modMap}, new Object[]{}));
        hi.add(new InsnNode(Opcodes.ICONST_1));
        hi.add(new InsnNode(Opcodes.IRETURN));
        cn.methods.add(h);

        MethodNode mn = findMethod(cn, "lambda$hasSilencer$0", null);
        if (mn == null) throw new IllegalStateException("missing lambda$hasSilencer$0");
        boolean changed = false;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (isFieldInsn(n, Opcodes.GETSTATIC, silId, "ID", "Ljava/lang/String;")) {
                AbstractInsnNode nx = nextReal(n);
                if (isMethodInsn(nx, Opcodes.INVOKEINTERFACE, modMap, "containsKey", "(Ljava/lang/Object;)Z")) {
                    mn.instructions.remove(n);
                    mn.instructions.set(nx, new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$isActiveSilence", h.desc, false));
                    changed = true;
                    break;
                }
            }
        }
        if (!changed) throw new IllegalStateException("could not find containsKey(SilenceModifier.ID)");
        return true;
    }

    // 23. GunItemDataAccessor: accept bare "custom_data" alongside "minecraft:custom_data" in getAttachmentTag
    private static boolean patchGunItemDataAccessor(ClassNode cn) {
        String desc = "(Lnet/minecraft/world/item/ItemStack;Lcom/tacz/guns/api/item/attachment/AttachmentType;)Lnet/minecraft/nbt/CompoundTag;";
        MethodNode mn = findMethod(cn, "getAttachmentTag", desc);
        if (mn == null) throw new IllegalStateException("missing getAttachmentTag");
        AbstractInsnNode store6 = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof VarInsnNode v && v.getOpcode() == Opcodes.ASTORE && v.var == 6) {
                store6 = n;
                break;
            }
        }
        if (store6 == null) throw new IllegalStateException("missing ASTORE 6 (components CompoundTag) in getAttachmentTag");
        List<AbstractInsnNode> toRemove = new ArrayList<>();
        for (AbstractInsnNode n = store6.getNext(); n != null; n = n.getNext()) {
            if (n.getType() != AbstractInsnNode.LABEL) {
                toRemove.add(n);
            }
        }
        for (AbstractInsnNode n : toRemove) mn.instructions.remove(n);
        if (mn.localVariables != null) mn.localVariables.clear();

        String itemStack = "net/minecraft/world/item/ItemStack";
        String attType = "com/tacz/guns/api/item/attachment/AttachmentType";
        String compound = "net/minecraft/nbt/CompoundTag";
        String dataComps = "net/minecraft/core/component/DataComponents";
        String dataCompType = "net/minecraft/core/component/DataComponentType";
        String str = "java/lang/String";
        Object[] locals = new Object[]{cn.name, itemStack, attType, compound, str, compound, compound, str};
        LabelNode lCheckBare = new LabelNode();
        LabelNode lNull = new LabelNode();
        InsnList add = new InsnList();
        add.add(new FieldInsnNode(Opcodes.GETSTATIC, dataComps, "CUSTOM_DATA", "L" + dataCompType + ";"));
        add.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, dataCompType, "toString", "()L" + str + ";", true));
        add.add(new VarInsnNode(Opcodes.ASTORE, 7));
        add.add(new VarInsnNode(Opcodes.ALOAD, 6));
        add.add(new VarInsnNode(Opcodes.ALOAD, 7));
        add.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, compound, "contains", "(L" + str + ";)Z", false));
        add.add(new JumpInsnNode(Opcodes.IFEQ, lCheckBare));
        add.add(new VarInsnNode(Opcodes.ALOAD, 6));
        add.add(new VarInsnNode(Opcodes.ALOAD, 7));
        add.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, compound, "getCompoundOrEmpty", "(L" + str + ";)L" + compound + ";", false));
        add.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, compound, "copy", "()L" + compound + ";", false));
        add.add(new InsnNode(Opcodes.ARETURN));
        add.add(lCheckBare);
        add.add(copyFrame(locals, new Object[]{}));
        add.add(new VarInsnNode(Opcodes.ALOAD, 6));
        add.add(new LdcInsnNode("custom_data"));
        add.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, compound, "contains", "(L" + str + ";)Z", false));
        add.add(new JumpInsnNode(Opcodes.IFEQ, lNull));
        add.add(new VarInsnNode(Opcodes.ALOAD, 6));
        add.add(new LdcInsnNode("custom_data"));
        add.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, compound, "getCompoundOrEmpty", "(L" + str + ";)L" + compound + ";", false));
        add.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, compound, "copy", "()L" + compound + ";", false));
        add.add(new InsnNode(Opcodes.ARETURN));
        add.add(lNull);
        add.add(copyFrame(locals, new Object[]{}));
        add.add(new InsnNode(Opcodes.ACONST_NULL));
        add.add(new InsnNode(Opcodes.ARETURN));
        mn.instructions.insert(store6, add);
        return true;
    }
}
"""


def find_asm_cp() -> str:
    roots = [
        Path(r"C:\oalgocraft\tools\asm"),
        Path(r"C:\oalgocraft\_tech_lab_server\libraries\org\ow2\asm"),
        Path.home() / ".gradle" / "caches",
    ]
    jars: dict[str, Path] = {}
    needed = ("asm-9.", "asm-tree-9.", "asm-analysis-9.", "asm-commons-9.", "asm-util-9.")
    for root in roots:
        if not root.exists():
            continue
        for p in root.rglob("asm*.jar"):
            name = p.name
            if not name.endswith(".jar") or "sources" in name or "javadoc" in name:
                continue
            for prefix in needed:
                if name.startswith(prefix) and prefix not in jars:
                    jars[prefix] = p
        if all(k in jars for k in ("asm-9.", "asm-tree-9.", "asm-analysis-9.", "asm-util-9.")):
            break
    missing = [k for k in ("asm-9.", "asm-tree-9.", "asm-analysis-9.", "asm-util-9.") if k not in jars]
    if missing:
        raise RuntimeError(f"Missing OW2 ASM 9.x jars: {missing}")
    return os.pathsep.join(str(p) for p in jars.values())


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def check_aug_geo(raw: bytes) -> bool:
    data = json.loads(raw.decode("utf-8"))
    for bone in data["minecraft:geometry"][0]["bones"]:
        if bone.get("name") == "ocular":
            for cube in bone.get("cubes", []):
                if abs(cube["origin"][2] - 3.75) < 1e-4:
                    return False
    return True


def patch_aug_geo(raw: bytes) -> bytes | None:
    data = json.loads(raw.decode("utf-8"))
    changed = False
    for bone in data["minecraft:geometry"][0]["bones"]:
        if bone.get("name") == "ocular":
            for cube in bone.get("cubes", []):
                if abs(cube["origin"][2] - 3.75) < 1e-4:
                    cube["origin"][2] = 3.77
                    changed = True
    if not changed:
        return None
    return (json.dumps(data, indent=2, sort_keys=False) + "\n").encode("utf-8")


def check_lang(raw: bytes) -> bool:
    data = json.loads(raw.decode("utf-8"))
    return all(k in data for k in LANG_ADDITIONS)


def patch_lang(raw: bytes) -> bytes | None:
    data = json.loads(raw.decode("utf-8"))
    changed = False
    for k, v in LANG_ADDITIONS.items():
        if k not in data:
            data[k] = v
            changed = True
    if not changed:
        return None
    return (json.dumps(data, indent=2, ensure_ascii=False, sort_keys=False) + "\n").encode("utf-8")


def compile_helper(workdir: Path, asm_cp: str) -> None:
    src = workdir / "PatchTaczUnified.java"
    src.write_text(JAVA_HELPER, encoding="utf-8")
    res = subprocess.run(
        ["javac", "-cp", asm_cp, str(src)],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"javac failed:\n{res.stdout}")


def run_helper(workdir: Path, asm_cp: str, *args: str) -> str:
    cp = os.pathsep.join([str(workdir), asm_cp])
    res = subprocess.run(
        ["java", "-Xverify:all", "-cp", cp, "PatchTaczUnified", *args],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"helper failed ({args}):\n{res.stdout}")
    return res.stdout.strip()


def check_jar(jar_path: Path, workdir: Path, asm_cp: str) -> tuple[str, list[str]]:
    unpatched: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        for kind, entry in TARGET_CLASSES:
            in_cls = workdir / f"chk_{kind}.class"
            in_cls.write_bytes(zf.read(entry))
            st = run_helper(workdir, asm_cp, "check", kind, str(in_cls))
            if st != "PATCHED":
                unpatched.append(kind)
        if not check_aug_geo(zf.read(AUG_GEO_ENTRY)):
            unpatched.append("aug_geo")
        for lkind, lentry in LANG_ENTRIES:
            if not check_lang(zf.read(lentry)):
                unpatched.append(lkind)
    return ("PATCHED" if not unpatched else f"NEEDS_PATCH({','.join(unpatched)})"), unpatched


def write_jar_atomic(src_jar: Path, patched_map: dict[str, bytes]) -> None:
    tmp_jar = src_jar.with_suffix(".tmp_unified")
    with zipfile.ZipFile(src_jar, "r") as zin, zipfile.ZipFile(tmp_jar, "w") as zout:
        seen: set[str] = set()
        for info in zin.infolist():
            if info.filename in seen:
                continue
            seen.add(info.filename)
            payload = patched_map.get(info.filename, zin.read(info.filename))
            ni = zipfile.ZipInfo(info.filename, date_time=FIXED_ZIP_TIME if info.filename in patched_map else info.date_time)
            ni.external_attr = info.external_attr
            if info.filename.startswith("META-INF/jarjar/") and info.filename.endswith(".jar"):
                ni.compress_type = zipfile.ZIP_STORED
            else:
                ni.compress_type = info.compress_type
            zout.writestr(ni, payload)
    with zipfile.ZipFile(tmp_jar, "r") as zchk:
        bad = zchk.testzip()
        if bad is not None:
            tmp_jar.unlink(missing_ok=True)
            raise RuntimeError(f"testzip failed on {bad}")
        for name in zchk.namelist():
            if name.startswith("META-INF/jarjar/") and name.endswith(".jar"):
                with zipfile.ZipFile(zchk.open(name), "r") as jz:
                    jbad = jz.testzip()
                    if jbad is not None:
                        tmp_jar.unlink(missing_ok=True)
                        raise RuntimeError(f"nested jar testzip failed on {name}: {jbad}")
    os.replace(tmp_jar, src_jar)


def apply_jar(jar_path: Path, workdir: Path, asm_cp: str) -> tuple[str, int]:
    status, _ = check_jar(jar_path, workdir, asm_cp)
    if status == "PATCHED":
        return "ALREADY_PATCHED", 0
    patched_map: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zf:
        for kind, entry in TARGET_CLASSES:
            in_cls = workdir / f"in_{kind}.class"
            out_cls = workdir / f"out_{kind}.class"
            in_cls.write_bytes(zf.read(entry))
            res = run_helper(workdir, asm_cp, "patch", kind, str(in_cls), str(out_cls))
            if res == "PATCHED":
                patched_map[entry] = out_cls.read_bytes()
        geo_out = patch_aug_geo(zf.read(AUG_GEO_ENTRY))
        if geo_out is not None:
            patched_map[AUG_GEO_ENTRY] = geo_out
        for _, lentry in LANG_ENTRIES:
            lang_out = patch_lang(zf.read(lentry))
            if lang_out is not None:
                patched_map[lentry] = lang_out
    if patched_map:
        write_jar_atomic(jar_path, patched_map)
    return "PATCHED", len(patched_map)


def verify_javap(jar_path: Path, workdir: Path) -> tuple[int, int]:
    javap_bin = Path(r"C:\oalgocraft\_build\jdk25\bin\javap.exe")
    cmd = str(javap_bin) if javap_bin.exists() else "javap"
    cls_paths: list[str] = []
    with zipfile.ZipFile(jar_path, "r") as zf:
        for kind, entry in TARGET_CLASSES:
            p = workdir / f"jv_{kind}.class"
            p.write_bytes(zf.read(entry))
            cls_paths.append(str(p))
    res = subprocess.run(
        [cmd, "-p", "-c", "-v", *cls_paths],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    errs = sum(1 for ln in res.stdout.splitlines() if ln.startswith("Error:"))
    return len(cls_paths), errs


def run_self_test(jar_path: Path) -> int:
    asm_cp = find_asm_cp()
    with tempfile.TemporaryDirectory(prefix="tacz_unified_selftest_") as td:
        wd = Path(td)
        compile_helper(wd, asm_cp)
        s1 = wd / "copy1.jar"
        s2 = wd / "copy2.jar"
        shutil.copy2(jar_path, s1)
        shutil.copy2(jar_path, s2)
        r1, cnt1 = apply_jar(s1, wd, asm_cp)
        h1 = sha256_file(s1)
        r1_idem, cnt_idem = apply_jar(s1, wd, asm_cp)
        h1_idem = sha256_file(s1)
        idem = (r1_idem == "ALREADY_PATCHED") and (cnt_idem == 0) and (h1 == h1_idem)

        apply_jar(s2, wd, asm_cp)
        h2 = sha256_file(s2)
        det = (h1 == h2)

        neg_ok = False
        neg_cls = wd / "bad.class"
        neg_cls.write_bytes(b"\x00\x01\x02\x03")
        try:
            run_helper(wd, asm_cp, "check", "rt", str(neg_cls))
        except RuntimeError:
            neg_ok = True

        ncls, jerr = verify_javap(s1, wd)
        with zipfile.ZipFile(s1, "r") as zf:
            tzip = zf.testzip()
            bad_jij = [
                n for n in zf.namelist()
                if n.startswith("META-INF/jarjar/") and n.endswith(".jar")
                and zipfile.ZipFile(zf.open(n), "r").testzip() is not None
            ]
        print(f"SELF_TEST r1={r1} count={cnt1} IDEM={idem} DET={det} NEG={neg_ok} testzip={tzip} bad_jij={len(bad_jij)} javap_classes={ncls} javap_err={jerr} sha256={h1[:16]}")
        return 0 if (idem and det and neg_ok and tzip is None and not bad_jij and jerr == 0) else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("jar", nargs="?", default=str(DEFAULT_JAR))
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    jar_path = Path(args.jar)
    if not jar_path.exists():
        print(f"ERROR: JAR not found: {jar_path}", file=sys.stderr)
        return 2
    if args.self_test:
        return run_self_test(jar_path)
    asm_cp = find_asm_cp()
    with tempfile.TemporaryDirectory(prefix="tacz_unified_run_") as td:
        wd = Path(td)
        compile_helper(wd, asm_cp)
        if args.apply:
            res, cnt = apply_jar(jar_path, wd, asm_cp)
            st, _ = check_jar(jar_path, wd, asm_cp)
            print(f"{res} count={cnt} check={st} size={jar_path.stat().st_size} sha256={sha256_file(jar_path)}")
            return 0 if st == "PATCHED" else 1
        st, missing = check_jar(jar_path, wd, asm_cp)
        print(f"{st} missing={missing}")
        return 0 if st == "PATCHED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
