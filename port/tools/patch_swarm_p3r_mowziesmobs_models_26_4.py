r"""Swarm Phase 3r Mowzie's Mobs 26.4 model, layer & animation ASM patcher (MC 26.4).

Deterministic, idempotent --apply / --check OW2 ASM 9.x patcher fixing three GeckoLib 5.6
rendering & animation defects in `mowziesmobs-26.4-1.8.2.jar`:

1. **`UmvuthanaArmorLayer.class` — Detached, upside-down, and double-rotated Umvuthana masks:**
   - **Root cause A:** `submitRenderForBone` pushed legacy GeckoLib 4 root-space transforms
     (`poseStack.rotate(Axis.ZP.rotation(PI))`, `scale(1.511f)`, `translate(0.0, -0.55, 0.15)`)
     BEFORE `super.submitRenderForBone(...)` invoked `RenderUtil.transformToBone(poseStack, bone)`.
     In GeckoLib 5.6, `ItemArmorGeoLayer.submitRenderForBone` runs at model origin `(0, 0, 0)`
     rather than inside the bone's matrix, so flipping Z by 180 degrees and scaling 1.511x
     before `transformToBone(maskTwitcher)` (`pivot=[0, 33.5, -3.75]`) threw every Umvuthana
     mask upside-down 3 blocks underground (`Y=[-3.14, -0.91]`) and broke `maskHand`.
   - **Root cause B:** `ItemArmorGeoLayer.submitGeckoLibArmorRender` transforms `poseStack` to
     `bone` via `RenderUtil.transformToBone(poseStack, bone)` AND also passes
     `positionModelPartFromBone`, which copies `bone.frameSnapshot` rotations onto `armorHead`,
     double-rotating animated `maskTwitcher` / `maskHand` transforms.
   - **Fix:**
     - Strip the broken root-space `rotate`/`scale`/`translate` wrapper from
       `UmvuthanaArmorLayer.submitRenderForBone` while preserving both `frameSnapshot.isHidden()`
       and `MowzieGeoModel.getMowzieBone(boneName).isHidden()` early-return guards.
     - Override `UmvuthanaArmorLayer.submitGeckoLibArmorRender` to transform `poseStack` via
       `RenderUtil.transformToBone(poseStack, bone)` + `poseStack.scale(-1f, -1f, 1f)`
       (canceling `GeoArmorRenderer.adjustRenderPose`'s `translate(0, 1.5f, 0); scale(-1f, -1f, 1f)`
       into a clean bone-local `translate(0, -1.5f, 0)` aligning `armorHead` `[0, 24, 0]` to
       `bone`'s pivot) and supply `oalgo$resetArmorBones` to zero `armorHead` snapshot
       rotation/translation alongside `hideUnusedBones`.

2. **`UmvuthiSunLayer.class` — Umvuthi's sun head floating +3.02 blocks above his head/mask:**
   - **Root cause:** `GeoRendererInternals.lambda$submitPerBoneRenderTasks$0` already invokes
     `RenderUtil.transformToBone(poseStack, bone)` (which ends with `bone.translateToPivotPoint(poseStack)`).
     `UmvuthiSunLayer.lambda$addPerBoneRender$0` invoked `bone.translateToPivotPoint(poseStack)` a
     second time, shifting Umvuthi's glowing sun from `Y=2.947` up to `Y=5.971`.
   - **Fix:** Remove the duplicate `bone.translateToPivotPoint(poseStack)` call in
     `UmvuthiSunLayer.lambda$addPerBoneRender$0`.

3. **`MowzieAnimationController.class` — World-tick vs entity-age unit mismatch in `playAnimation`:**
   - **Root cause:** `playAnimation(T, RawAnimation)` overwrote `this.lastAnimatableAge` with
     `ClientUtil.getCurrentTick()` (world tick, e.g. `50000+`), whereas GeckoLib 5.6
     `GeoRenderState.getAnimatableAge()` reads `DataTickets.TICK` (`EntityRenderState.ageInTicks`).
     `AnimationController.safetyCheckTickLinearity(ageInTicks, lastAnimatableAge)` then clamped
     delta time to `0` whenever `ageInTicks < lastAnimatableAge - 1`.
   - **Fix:** Remove the `this.lastAnimatableAge = ClientUtil.getCurrentTick()` write in
     `MowzieAnimationController.playAnimation` so `AnimationController.checkControllerState`
     synchronizes `lastAnimatableAge` from `renderState.getAnimatableAge()` naturally while
     `initializeNewAnimation` preserves exact start offset via `pendingStartTick`.

4. **`UmvuthanaSunLayer.class` — Directional diffuse lighting darkening glowing sun to olive-grey:**
   - **Root cause:** `submitRenderTask` submitted the `sun_no_glow.png` billboard with
     `RenderTypes.entityTranslucent(SUN_TEX, true)` and `head.getWorldSpaceNormal()`, which applies
     directional entity diffuse shading and turns the glowing yellow sun into a dark olive-grey
     square at side/back angles and on death tint.
   - **Fix:** Switch `submitRenderTask` to `MMRenderType.getGlowingEffect(SUN_TEX)` (translucent,
     unlit `RenderPipelines.beaconBeam` with `withCull(false)` and OIT support) so the sun remains
     fullbright yellow from every angle.

5. **`ItemUmvuthanaMask.class` — `IS_UMVUTHANA` set too late for `predicate` animation selection:**
   - **Root cause:** `UmvuthanaArmorLayer.addRenderData` writes `IS_UMVUTHANA` only AFTER
     `super.addRenderData` -> `GeoArmorRenderer.captureRenderStates` -> `extractControllerStates`
     invokes `ItemUmvuthanaMask.predicate`, so Umvuthana always received `PLAYER_ANIM`
     (`scale=0.75, pos=[0,0,-1]`) instead of `UMVUTHANA_ANIM` (`scale=0.9, pos=[0,0,0]`).
   - **Fix:** Check `GeoArmorRenderer.IS_GECKOLIB_WEARER` (populated by `captureDefaultRenderState`
     before `extractControllerStates`) in `ItemUmvuthanaMask.predicate`.

Preserves `ZIP_STORED` on all nested `.jar` archives and directories and strips JAR signatures.

Usage:
    python port/tools/patch_swarm_p3r_mowziesmobs_models_26_4.py --apply <mods_dir> [--asm-dir <path>]
    python port/tools/patch_swarm_p3r_mowziesmobs_models_26_4.py --check <mods_dir> [--asm-dir <path>]
Exit codes: 0 ok / patched, 1 pending (--check) or failure, 2 usage / tooling error.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

MOWZIE_JAR = "mowziesmobs-26.4-1.8.2.jar"
MARKER_ENTRY = "META-INF/oalgo-p3r-mowziesmobs-models-26.4.marker"


def _default_java_candidates(tool: str) -> tuple[str, ...]:
    ext = ".exe" if os.name == "nt" else ""
    java_home = os.environ.get("JAVA_HOME")
    cands: list[str] = []
    if java_home:
        cands.append(str(Path(java_home) / "bin" / f"{tool}{ext}"))
    local_app = os.environ.get("LOCALAPPDATA")
    if local_app:
        cands.append(str(Path(local_app) / "OalgoCraft" / "_client" / "runtime" / "java-25" / "bin" / f"{tool}{ext}"))
    return tuple(cands)


def _default_asm_roots() -> tuple[Path, ...]:
    roots: list[Path] = []
    for env_key in ("OALGO_ASM_DIR", "ASM_DIR"):
        val = os.environ.get(env_key)
        if val:
            roots.append(Path(val))
    roots.append(Path.home() / ".gradle" / "caches" / "modules-2" / "files-2.1" / "org.ow2.asm")
    roots.append(Path.home() / ".m2" / "repository" / "org" / "ow2" / "asm")
    local_app = os.environ.get("LOCALAPPDATA")
    if local_app:
        roots.append(Path(local_app) / "OalgoCraft" / "_client" / "libraries" / "org" / "ow2" / "asm")
    return tuple(roots)


JAVA_PATCHER_SOURCE = r"""
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.time.LocalDateTime;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.CheckClassAdapter;

public final class SwarmP3rMowziesMobsModelsPatcher {
    private static final String MOWZIE_JAR = "mowziesmobs-26.4-1.8.2.jar";

    private static final String ARMOR_LAYER_CLASS =
            "com/bobmowzie/mowziesmobs/client/render/entity/layer/UmvuthanaArmorLayer.class";
    private static final String ARMOR_LAYER_OWNER =
            "com/bobmowzie/mowziesmobs/client/render/entity/layer/UmvuthanaArmorLayer";
    private static final String ITEM_ARMOR_SUPER =
            "com/geckolib/renderer/layer/builtin/ItemArmorGeoLayer";
    private static final String SUBMIT_FOR_BONE_DESC =
            "(Lcom/geckolib/renderer/base/RenderPassInfo;"
            + "Lnet/minecraft/client/renderer/SubmitNodeCollector;"
            + "Lcom/geckolib/renderer/layer/builtin/ItemArmorGeoLayer$RenderData;"
            + "Lcom/geckolib/cache/model/GeoBone;)V";
    private static final String SUBMIT_GECKO_ARMOR_DESC =
            "(Lcom/geckolib/renderer/base/RenderPassInfo;"
            + "Lnet/minecraft/client/renderer/SubmitNodeCollector;"
            + "Lcom/geckolib/renderer/layer/builtin/ItemArmorGeoLayer$RenderData;"
            + "Lcom/geckolib/cache/model/GeoBone;"
            + "Lnet/minecraft/world/item/ItemStack;"
            + "Lcom/geckolib/renderer/GeoArmorRenderer;)V";
    private static final String RESET_BONES_HELPER = "oalgo$resetArmorBones";
    private static final String RESET_BONES_DESC =
            "(Lcom/geckolib/renderer/GeoArmorRenderer;"
            + "Lnet/minecraft/client/renderer/entity/state/HumanoidRenderState;"
            + "Lcom/geckolib/renderer/layer/builtin/ItemArmorGeoLayer$RenderData;"
            + "Lcom/geckolib/renderer/base/RenderPassInfo;"
            + "Lcom/geckolib/renderer/base/BoneSnapshots;)V";

    private static final String SUN_LAYER_CLASS =
            "com/bobmowzie/mowziesmobs/client/render/entity/layer/UmvuthiSunLayer.class";
    private static final String SUN_LAMBDA_NAME = "lambda$addPerBoneRender$0";
    private static final String SUN_LAMBDA_DESC =
            "(FFLcom/geckolib/renderer/base/RenderPassInfo;"
            + "Lcom/geckolib/cache/model/GeoBone;"
            + "Lnet/minecraft/client/renderer/SubmitNodeCollector;)V";

    private static final String ANIM_CTRL_CLASS =
            "com/bobmowzie/mowziesmobs/client/model/tools/geckolib/MowzieAnimationController.class";
    private static final String PLAY_ANIM_DESC =
            "(Lcom/geckolib/animatable/GeoAnimatable;Lcom/geckolib/animation/RawAnimation;)V";

    private static final String UMVUTHANA_SUN_CLASS =
            "com/bobmowzie/mowziesmobs/client/render/entity/layer/UmvuthanaSunLayer.class";
    private static final String UMVUTHANA_SUN_SUBMIT_DESC =
            "(Lcom/geckolib/renderer/base/RenderPassInfo;"
            + "Lnet/minecraft/client/renderer/SubmitNodeCollector;)V";
    private static final String MM_RENDER_TYPE =
            "com/bobmowzie/mowziesmobs/client/render/MMRenderType";
    private static final String GLOWING_EFFECT_DESC =
            "(Lnet/minecraft/resources/Identifier;)Lnet/minecraft/client/renderer/rendertype/RenderType;";

    private static final String MASK_ITEM_CLASS =
            "com/bobmowzie/mowziesmobs/server/item/ItemUmvuthanaMask.class";
    private static final String MASK_ITEM_OWNER =
            "com/bobmowzie/mowziesmobs/server/item/ItemUmvuthanaMask";
    private static final String MASK_PREDICATE_DESC =
            "(Lcom/geckolib/animation/state/AnimationTest;)Lcom/geckolib/animation/object/PlayState;";

    private static final String MARKER_ENTRY = "META-INF/oalgo-p3r-mowziesmobs-models-26.4.marker";
    private static final byte[] MARKER_BYTES = "p3r-mowziesmobs-models-26.4-v2\n".getBytes(StandardCharsets.UTF_8);
    private static final LocalDateTime FIXED_TIME = LocalDateTime.of(2026, 1, 1, 0, 0, 0);
    private static final int IO_BUF = 65536;

    public static void main(String[] args) throws Exception {
        if (args.length != 2 || !(args[0].equals("apply") || args[0].equals("check"))) {
            System.err.println("Usage: SwarmP3rMowziesMobsModelsPatcher <apply|check> <mods_dir>");
            System.exit(2);
        }
        boolean checkOnly = args[0].equals("check");
        Path modsDir = Paths.get(args[1]);
        Path jarPath = modsDir.resolve(MOWZIE_JAR);
        if (!Files.isRegularFile(jarPath)) {
            System.err.println("ERROR: missing " + jarPath);
            System.exit(1);
        }
        boolean ok = processMowzie(jarPath, checkOnly);
        if (checkOnly) {
            System.out.println("CHECK_RESULT=" + (ok ? "PATCHED" : "PENDING"));
            System.exit(ok ? 0 : 1);
        }
        System.out.println("APPLY_RESULT=OK");
    }

    private static boolean processMowzie(Path jarPath, boolean checkOnly) throws Exception {
        byte[] armorRaw;
        byte[] sunRaw;
        byte[] ctrlRaw;
        byte[] umvSunRaw;
        byte[] maskRaw;
        boolean hasMarker;
        boolean hasSignatures = false;

        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            armorRaw = readEntry(zf, ARMOR_LAYER_CLASS);
            sunRaw = readEntry(zf, SUN_LAYER_CLASS);
            ctrlRaw = readEntry(zf, ANIM_CTRL_CLASS);
            umvSunRaw = readEntry(zf, UMVUTHANA_SUN_CLASS);
            maskRaw = readEntry(zf, MASK_ITEM_CLASS);
            if (armorRaw == null || sunRaw == null || ctrlRaw == null || umvSunRaw == null || maskRaw == null) {
                throw new IllegalStateException("Missing required Mowzie target class in " + jarPath);
            }
            byte[] markerBytes = readEntry(zf, MARKER_ENTRY);
            hasMarker = markerBytes != null && Arrays.equals(markerBytes, MARKER_BYTES);
            Enumeration<? extends ZipEntry> en = zf.entries();
            while (en.hasMoreElements()) {
                if (isSignatureFile(en.nextElement().getName())) {
                    hasSignatures = true;
                    break;
                }
            }
        }

        ClassNode armorCn = readClass(armorRaw);
        ClassNode sunCn = readClass(sunRaw);
        ClassNode ctrlCn = readClass(ctrlRaw);
        ClassNode umvSunCn = readClass(umvSunRaw);
        ClassNode maskCn = readClass(maskRaw);

        boolean armorPatched = isArmorLayerPatched(armorCn);
        boolean sunPatched = isSunLayerPatched(sunCn);
        boolean ctrlPatched = isAnimCtrlPatched(ctrlCn);
        boolean umvSunPatched = isUmvuthanaSunPatched(umvSunCn);
        boolean maskPatched = isMaskItemPatched(maskCn);

        if (checkOnly) {
            System.out.println(
                    "MOWZIE: armorLayer=" + (armorPatched ? "PATCHED" : "PENDING")
                    + " sunLayer=" + (sunPatched ? "PATCHED" : "PENDING")
                    + " animCtrl=" + (ctrlPatched ? "PATCHED" : "PENDING")
                    + " umvSun=" + (umvSunPatched ? "PATCHED" : "PENDING")
                    + " maskAnim=" + (maskPatched ? "PATCHED" : "PENDING")
                    + " marker=" + (hasMarker ? "OK" : "PENDING")
                    + " sigs=" + (hasSignatures ? "PRESENT" : "NONE"));
            return armorPatched && sunPatched && ctrlPatched && umvSunPatched && maskPatched
                    && hasMarker && !hasSignatures;
        }

        if (armorPatched && sunPatched && ctrlPatched && umvSunPatched && maskPatched
                && hasMarker && !hasSignatures) {
            System.out.println("MOWZIE: already patched (no-op)");
            return true;
        }

        Map<String, byte[]> replacements = new LinkedHashMap<>();
        if (!armorPatched) {
            patchArmorLayer(armorCn);
            replacements.put(ARMOR_LAYER_CLASS, writeAndVerify(armorCn));
        }
        if (!sunPatched) {
            patchSunLayer(sunCn);
            replacements.put(SUN_LAYER_CLASS, writeAndVerify(sunCn));
        }
        if (!ctrlPatched) {
            patchAnimCtrl(ctrlCn);
            replacements.put(ANIM_CTRL_CLASS, writeAndVerify(ctrlCn));
        }
        if (!umvSunPatched) {
            patchUmvuthanaSun(umvSunCn);
            replacements.put(UMVUTHANA_SUN_CLASS, writeAndVerify(umvSunCn));
        }
        if (!maskPatched) {
            patchMaskItem(maskCn);
            replacements.put(MASK_ITEM_CLASS, writeAndVerify(maskCn));
        }
        if (!hasMarker) {
            replacements.put(MARKER_ENTRY, MARKER_BYTES);
        }

        rewriteJar(jarPath, replacements);
        System.out.println("MOWZIE: patched successfully (" + replacements.size() + " updated entries)");
        return true;
    }

    // -------------------------------------------------------------------------
    // 1. UmvuthanaArmorLayer: remove root-space flip/scale/translate + override
    //    submitGeckoLibArmorRender to eliminate bone-pivot mismatch & double-rot
    // -------------------------------------------------------------------------

    private static boolean isArmorLayerPatched(ClassNode cn) {
        MethodNode sfb = findMethod(cn, "submitRenderForBone", SUBMIT_FOR_BONE_DESC);
        MethodNode sgar = findMethod(cn, "submitGeckoLibArmorRender", SUBMIT_GECKO_ARMOR_DESC);
        MethodNode helper = findMethod(cn, RESET_BONES_HELPER, RESET_BONES_DESC);
        if (sfb == null || sgar == null || helper == null) {
            return false;
        }
        boolean hasRootFlip = hasPoseStackCall(sfb, "rotate")
                || hasPoseStackCall(sfb, "scale")
                || hasPoseStackCall(sfb, "translate");
        boolean callsSuper = hasMethodCall(
                sfb, Opcodes.INVOKESPECIAL, ITEM_ARMOR_SUPER, "submitRenderForBone", SUBMIT_FOR_BONE_DESC);
        boolean overrideTransformsBone = hasMethodCall(
                sgar, Opcodes.INVOKESTATIC, "com/geckolib/util/RenderUtil",
                "transformToBone", "(Lcom/mojang/blaze3d/vertex/PoseStack;Lcom/geckolib/cache/model/GeoBone;)V");
        return !hasRootFlip && callsSuper && overrideTransformsBone;
    }

    private static void patchArmorLayer(ClassNode cn) {
        MethodNode sfb = findMethod(cn, "submitRenderForBone", SUBMIT_FOR_BONE_DESC);
        if (sfb == null) {
            throw new IllegalStateException("submitRenderForBone not found in UmvuthanaArmorLayer");
        }
        rewriteSubmitRenderForBone(sfb);

        MethodNode oldSgar = findMethod(cn, "submitGeckoLibArmorRender", SUBMIT_GECKO_ARMOR_DESC);
        if (oldSgar != null) {
            cn.methods.remove(oldSgar);
        }
        cn.methods.add(buildSubmitGeckoLibArmorRender());

        MethodNode oldHelper = findMethod(cn, RESET_BONES_HELPER, RESET_BONES_DESC);
        if (oldHelper != null) {
            cn.methods.remove(oldHelper);
        }
        cn.methods.add(buildResetArmorBonesHelper());
    }

    private static void rewriteSubmitRenderForBone(MethodNode mn) {
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;

        InsnList insns = mn.instructions;
        LabelNode lCheckMowzie = new LabelNode();
        LabelNode lCallSuper = new LabelNode();

        // if (bone.frameSnapshot != null && bone.frameSnapshot.isHidden()) return;
        insns.add(new VarInsnNode(Opcodes.ALOAD, 4));
        insns.add(new FieldInsnNode(
                Opcodes.GETFIELD, "com/geckolib/cache/model/GeoBone", "frameSnapshot",
                "Lcom/geckolib/animation/state/BoneSnapshot;"));
        insns.add(new JumpInsnNode(Opcodes.IFNULL, lCheckMowzie));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 4));
        insns.add(new FieldInsnNode(
                Opcodes.GETFIELD, "com/geckolib/cache/model/GeoBone", "frameSnapshot",
                "Lcom/geckolib/animation/state/BoneSnapshot;"));
        insns.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, "com/geckolib/animation/state/BoneSnapshot", "isHidden", "()Z", false));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, lCheckMowzie));
        insns.add(new InsnNode(Opcodes.RETURN));

        // GeoModel<?> model = this.getGeoModel();
        // if (model instanceof MowzieGeoModel<?> mm) {
        //     MowzieGeoBone mb = mm.getMowzieBone(this.boneName);
        //     if (mb != null && mb.isHidden()) return;
        // }
        insns.add(lCheckMowzie);
        insns.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, ARMOR_LAYER_OWNER, "getGeoModel", "()Lcom/geckolib/model/GeoModel;", false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 5));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 5));
        insns.add(new TypeInsnNode(
                Opcodes.INSTANCEOF, "com/bobmowzie/mowziesmobs/client/model/tools/geckolib/MowzieGeoModel"));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, lCallSuper));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 5));
        insns.add(new TypeInsnNode(
                Opcodes.CHECKCAST, "com/bobmowzie/mowziesmobs/client/model/tools/geckolib/MowzieGeoModel"));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new FieldInsnNode(Opcodes.GETFIELD, ARMOR_LAYER_OWNER, "boneName", "Ljava/lang/String;"));
        insns.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL,
                "com/bobmowzie/mowziesmobs/client/model/tools/geckolib/MowzieGeoModel",
                "getMowzieBone",
                "(Ljava/lang/String;)Lcom/bobmowzie/mowziesmobs/client/model/tools/geckolib/MowzieGeoBone;",
                false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 6));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 6));
        insns.add(new JumpInsnNode(Opcodes.IFNULL, lCallSuper));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 6));
        insns.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL,
                "com/bobmowzie/mowziesmobs/client/model/tools/geckolib/MowzieGeoBone",
                "isHidden", "()Z", false));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, lCallSuper));
        insns.add(new InsnNode(Opcodes.RETURN));

        // super.submitRenderForBone(renderPassInfo, bufferSource, renderData, bone);
        insns.add(lCallSuper);
        insns.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 3));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 4));
        insns.add(new MethodInsnNode(
                Opcodes.INVOKESPECIAL, ITEM_ARMOR_SUPER, "submitRenderForBone", SUBMIT_FOR_BONE_DESC, false));
        insns.add(new InsnNode(Opcodes.RETURN));
    }

    private static MethodNode buildSubmitGeckoLibArmorRender() {
        MethodNode mn = new MethodNode(
                Opcodes.ACC_PROTECTED,
                "submitGeckoLibArmorRender",
                SUBMIT_GECKO_ARMOR_DESC,
                null,
                null);
        InsnList insns = mn.instructions;

        LabelNode lRetNull = new LabelNode();
        LabelNode lHaveRawSlot = new LabelNode();
        LabelNode lHaveBaseModel = new LabelNode();

        // locals:
        // 0: this (UmvuthanaArmorLayer)
        // 1: renderPassInfo (RenderPassInfo)
        // 2: bufferSource (SubmitNodeCollector)
        // 3: renderData (ItemArmorGeoLayer$RenderData)
        // 4: bone (GeoBone)
        // 5: stack (ItemStack)
        // 6: armorRenderer (GeoArmorRenderer)
        // 7: perSlot (EnumMap)
        // 8: poseStack (PoseStack)
        // 9: slot (EquipmentSlot)
        // 10: rawSlot (EntityRenderState)
        // 11: slotState (HumanoidRenderState)
        // 12: boneUpdaters (ObjectArrayList)

        // EnumMap perSlot = (EnumMap) renderPassInfo.renderState().getGeckolibData(DataTickets.PER_SLOT_RENDER_DATA);
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, "com/geckolib/renderer/base/RenderPassInfo",
                "renderState", "()Lcom/geckolib/renderer/base/GeoRenderState;", false));
        insns.add(new FieldInsnNode(
                Opcodes.GETSTATIC, "com/geckolib/constant/DataTickets",
                "PER_SLOT_RENDER_DATA", "Lcom/geckolib/constant/dataticket/DataTicket;"));
        insns.add(new MethodInsnNode(
                Opcodes.INVOKEINTERFACE, "com/geckolib/renderer/base/GeoRenderState",
                "getGeckolibData", "(Lcom/geckolib/constant/dataticket/DataTicket;)Ljava/lang/Object;", true));
        insns.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/EnumMap"));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 7));

        // PoseStack poseStack = renderPassInfo.poseStack();
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, "com/geckolib/renderer/base/RenderPassInfo",
                "poseStack", "()Lcom/mojang/blaze3d/vertex/PoseStack;", false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 8));

        // EquipmentSlot slot = renderData.armorSegment().equipmentSlot;
        insns.add(new VarInsnNode(Opcodes.ALOAD, 3));
        insns.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, "com/geckolib/renderer/layer/builtin/ItemArmorGeoLayer$RenderData",
                "armorSegment", "()Lcom/geckolib/renderer/GeoArmorRenderer$ArmorSegment;", false));
        insns.add(new FieldInsnNode(
                Opcodes.GETFIELD, "com/geckolib/renderer/GeoArmorRenderer$ArmorSegment",
                "equipmentSlot", "Lnet/minecraft/world/entity/EquipmentSlot;"));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 9));

        // if (perSlot == null) return;
        insns.add(new VarInsnNode(Opcodes.ALOAD, 7));
        insns.add(new JumpInsnNode(Opcodes.IFNULL, lRetNull));

        // EntityRenderState rawSlot = (EntityRenderState) perSlot.get(slot);
        // if (rawSlot == null) return;
        insns.add(new VarInsnNode(Opcodes.ALOAD, 7));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 9));
        insns.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, "java/util/EnumMap", "get", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        insns.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/client/renderer/entity/state/EntityRenderState"));
        insns.add(new InsnNode(Opcodes.DUP));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 10));
        insns.add(new JumpInsnNode(Opcodes.IFNONNULL, lHaveRawSlot));

        insns.add(lRetNull);
        insns.add(new FrameNode(
                Opcodes.F_APPEND, 3,
                new Object[] {
                    "java/util/EnumMap",
                    "com/mojang/blaze3d/vertex/PoseStack",
                    "net/minecraft/world/entity/EquipmentSlot"
                },
                0, null));
        insns.add(new InsnNode(Opcodes.RETURN));

        insns.add(lHaveRawSlot);
        insns.add(new FrameNode(
                Opcodes.F_APPEND, 1,
                new Object[] { "net/minecraft/client/renderer/entity/state/EntityRenderState" },
                0, null));

        // HumanoidRenderState slotState = this.getOrCreateHumanoidRenderState(rawSlot, false);
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 10));
        insns.add(new InsnNode(Opcodes.ICONST_0));
        insns.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, ARMOR_LAYER_OWNER, "getOrCreateHumanoidRenderState",
                "(Lnet/minecraft/client/renderer/entity/state/EntityRenderState;Z)"
                + "Lnet/minecraft/client/renderer/entity/state/HumanoidRenderState;",
                false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 11));

        // if (slotState.getGeckolibData(GeoArmorRenderer.BASE_MODEL) == null) return;
        insns.add(new VarInsnNode(Opcodes.ALOAD, 11));
        insns.add(new FieldInsnNode(
                Opcodes.GETSTATIC, "com/geckolib/renderer/GeoArmorRenderer",
                "BASE_MODEL", "Lcom/geckolib/constant/dataticket/DataTicket;"));
        insns.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL,
                "net/minecraft/client/renderer/entity/state/HumanoidRenderState",
                "getGeckolibData",
                "(Lcom/geckolib/constant/dataticket/DataTicket;)Ljava/lang/Object;",
                false));
        insns.add(new JumpInsnNode(Opcodes.IFNONNULL, lHaveBaseModel));
        insns.add(new InsnNode(Opcodes.RETURN));

        insns.add(lHaveBaseModel);
        insns.add(new FrameNode(
                Opcodes.F_APPEND, 1,
                new Object[] { "net/minecraft/client/renderer/entity/state/HumanoidRenderState" },
                0, null));

        // ObjectArrayList boneUpdaters = ObjectArrayList.of(new BoneUpdater[] {
        //     (pass, snaps) -> oalgo$resetArmorBones(armorRenderer, slotState, renderData, pass, snaps),
        //     this.hideUnusedBones(renderPassInfo, renderData, bone, stack, armorRenderer, slotState)
        // });
        insns.add(new InsnNode(Opcodes.ICONST_2));
        insns.add(new TypeInsnNode(Opcodes.ANEWARRAY, "com/geckolib/renderer/base/RenderPassInfo$BoneUpdater"));
        insns.add(new InsnNode(Opcodes.DUP));
        insns.add(new InsnNode(Opcodes.ICONST_0));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 6));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 11));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 3));
        Handle bsm = new Handle(
                Opcodes.H_INVOKESTATIC,
                "java/lang/invoke/LambdaMetafactory",
                "metafactory",
                "(Ljava/lang/invoke/MethodHandles$Lookup;Ljava/lang/String;Ljava/lang/invoke/MethodType;"
                + "Ljava/lang/invoke/MethodType;Ljava/lang/invoke/MethodHandle;Ljava/lang/invoke/MethodType;)"
                + "Ljava/lang/invoke/CallSite;",
                false);
        Type samType = Type.getMethodType(
                "(Lcom/geckolib/renderer/base/RenderPassInfo;Lcom/geckolib/renderer/base/BoneSnapshots;)V");
        Handle implHandle = new Handle(
                Opcodes.H_INVOKESTATIC, ARMOR_LAYER_OWNER, RESET_BONES_HELPER, RESET_BONES_DESC, false);
        insns.add(new InvokeDynamicInsnNode(
                "run",
                "(Lcom/geckolib/renderer/GeoArmorRenderer;"
                + "Lnet/minecraft/client/renderer/entity/state/HumanoidRenderState;"
                + "Lcom/geckolib/renderer/layer/builtin/ItemArmorGeoLayer$RenderData;)"
                + "Lcom/geckolib/renderer/base/RenderPassInfo$BoneUpdater;",
                bsm,
                samType,
                implHandle,
                samType));
        insns.add(new InsnNode(Opcodes.AASTORE));

        insns.add(new InsnNode(Opcodes.DUP));
        insns.add(new InsnNode(Opcodes.ICONST_1));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 3));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 4));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 5));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 6));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 11));
        insns.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, ARMOR_LAYER_OWNER, "hideUnusedBones",
                "(Lcom/geckolib/renderer/base/RenderPassInfo;"
                + "Lcom/geckolib/renderer/layer/builtin/ItemArmorGeoLayer$RenderData;"
                + "Lcom/geckolib/cache/model/GeoBone;"
                + "Lnet/minecraft/world/item/ItemStack;"
                + "Lcom/geckolib/renderer/GeoArmorRenderer;"
                + "Lnet/minecraft/client/renderer/entity/state/HumanoidRenderState;)"
                + "Lcom/geckolib/renderer/base/RenderPassInfo$BoneUpdater;",
                false));
        insns.add(new InsnNode(Opcodes.AASTORE));

        insns.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC, "it/unimi/dsi/fastutil/objects/ObjectArrayList",
                "of", "([Ljava/lang/Object;)Lit/unimi/dsi/fastutil/objects/ObjectArrayList;", false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 12));

        // poseStack.pushPose();
        // RenderUtil.transformToBone(poseStack, bone);
        // poseStack.scale(-1.0f, -1.0f, 1.0f);
        // armorRenderer.performRenderPass(slotState, poseStack, bufferSource, renderPassInfo.cameraState(), boneUpdaters);
        // poseStack.popPose();
        insns.add(new VarInsnNode(Opcodes.ALOAD, 8));
        insns.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, "com/mojang/blaze3d/vertex/PoseStack", "pushPose", "()V", false));

        insns.add(new VarInsnNode(Opcodes.ALOAD, 8));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 4));
        insns.add(new MethodInsnNode(
                Opcodes.INVOKESTATIC, "com/geckolib/util/RenderUtil",
                "transformToBone",
                "(Lcom/mojang/blaze3d/vertex/PoseStack;Lcom/geckolib/cache/model/GeoBone;)V",
                false));

        insns.add(new VarInsnNode(Opcodes.ALOAD, 8));
        insns.add(new LdcInsnNode(Float.valueOf(-1.0f)));
        insns.add(new LdcInsnNode(Float.valueOf(-1.0f)));
        insns.add(new InsnNode(Opcodes.FCONST_1));
        insns.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, "com/mojang/blaze3d/vertex/PoseStack", "scale", "(FFF)V", false));

        insns.add(new VarInsnNode(Opcodes.ALOAD, 6));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 11));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 8));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, "com/geckolib/renderer/base/RenderPassInfo",
                "cameraState", "()Lnet/minecraft/client/renderer/state/level/CameraRenderState;", false));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 12));
        insns.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, "com/geckolib/renderer/GeoArmorRenderer",
                "performRenderPass",
                "(Lcom/geckolib/renderer/base/GeoRenderState;"
                + "Lcom/mojang/blaze3d/vertex/PoseStack;"
                + "Lnet/minecraft/client/renderer/SubmitNodeCollector;"
                + "Lnet/minecraft/client/renderer/state/level/CameraRenderState;"
                + "Ljava/util/List;)V",
                false));

        insns.add(new VarInsnNode(Opcodes.ALOAD, 8));
        insns.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, "com/mojang/blaze3d/vertex/PoseStack", "popPose", "()V", false));
        insns.add(new InsnNode(Opcodes.RETURN));
        return mn;
    }

    private static MethodNode buildResetArmorBonesHelper() {
        MethodNode mn = new MethodNode(
                Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC | Opcodes.ACC_SYNTHETIC,
                RESET_BONES_HELPER,
                RESET_BONES_DESC,
                null,
                null);
        InsnList insns = mn.instructions;

        LabelNode lRet = new LabelNode();
        LabelNode lLoop = new LabelNode();
        LabelNode lNext = new LabelNode();

        // locals:
        // 0: armorRenderer (GeoArmorRenderer)
        // 1: slotState (HumanoidRenderState)
        // 2: renderData (ItemArmorGeoLayer$RenderData)
        // 3: passInfo (RenderPassInfo)
        // 4: snapshots (BoneSnapshots)
        // 5: segments (List)
        // 6: it (Iterator)
        // 7: seg (ArmorSegment)
        // 8: boneName (String)
        // 9: snap (BoneSnapshot)

        // List segments = armorRenderer.getSegmentsForSlot(slotState, renderData.armorSegment().equipmentSlot);
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 2));
        insns.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, "com/geckolib/renderer/layer/builtin/ItemArmorGeoLayer$RenderData",
                "armorSegment", "()Lcom/geckolib/renderer/GeoArmorRenderer$ArmorSegment;", false));
        insns.add(new FieldInsnNode(
                Opcodes.GETFIELD, "com/geckolib/renderer/GeoArmorRenderer$ArmorSegment",
                "equipmentSlot", "Lnet/minecraft/world/entity/EquipmentSlot;"));
        insns.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, "com/geckolib/renderer/GeoArmorRenderer",
                "getSegmentsForSlot",
                "(Lnet/minecraft/client/renderer/entity/state/HumanoidRenderState;"
                + "Lnet/minecraft/world/entity/EquipmentSlot;)Ljava/util/List;",
                false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 5));

        // if (segments == null || segments.isEmpty()) return;
        insns.add(new VarInsnNode(Opcodes.ALOAD, 5));
        insns.add(new JumpInsnNode(Opcodes.IFNULL, lRet));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 5));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/List", "isEmpty", "()Z", true));
        insns.add(new JumpInsnNode(Opcodes.IFNE, lRet));

        // Iterator it = segments.iterator();
        insns.add(new VarInsnNode(Opcodes.ALOAD, 5));
        insns.add(new MethodInsnNode(
                Opcodes.INVOKEINTERFACE, "java/util/List", "iterator", "()Ljava/util/Iterator;", true));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 6));

        insns.add(lLoop);
        insns.add(new FrameNode(
                Opcodes.F_APPEND, 2,
                new Object[] { "java/util/List", "java/util/Iterator" },
                0, null));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 6));
        insns.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Iterator", "hasNext", "()Z", true));
        insns.add(new JumpInsnNode(Opcodes.IFEQ, lRet));

        insns.add(new VarInsnNode(Opcodes.ALOAD, 6));
        insns.add(new MethodInsnNode(
                Opcodes.INVOKEINTERFACE, "java/util/Iterator", "next", "()Ljava/lang/Object;", true));
        insns.add(new TypeInsnNode(Opcodes.CHECKCAST, "com/geckolib/renderer/GeoArmorRenderer$ArmorSegment"));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 7));

        // String boneName = armorRenderer.getBoneNameForSegment(slotState, seg);
        insns.add(new VarInsnNode(Opcodes.ALOAD, 0));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 1));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 7));
        insns.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, "com/geckolib/renderer/GeoArmorRenderer",
                "getBoneNameForSegment",
                "(Lnet/minecraft/client/renderer/entity/state/HumanoidRenderState;"
                + "Lcom/geckolib/renderer/GeoArmorRenderer$ArmorSegment;)Ljava/lang/String;",
                false));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 8));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 8));
        insns.add(new JumpInsnNode(Opcodes.IFNULL, lNext));

        // BoneSnapshot snap = snapshots.get(boneName).orElse(null);
        insns.add(new VarInsnNode(Opcodes.ALOAD, 4));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 8));
        insns.add(new MethodInsnNode(
                Opcodes.INVOKEINTERFACE, "com/geckolib/renderer/base/BoneSnapshots",
                "get", "(Ljava/lang/String;)Ljava/util/Optional;", true));
        insns.add(new InsnNode(Opcodes.ACONST_NULL));
        insns.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, "java/util/Optional",
                "orElse", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        insns.add(new TypeInsnNode(Opcodes.CHECKCAST, "com/geckolib/animation/state/BoneSnapshot"));
        insns.add(new VarInsnNode(Opcodes.ASTORE, 9));
        insns.add(new VarInsnNode(Opcodes.ALOAD, 9));
        insns.add(new JumpInsnNode(Opcodes.IFNULL, lNext));

        // snap.setRotX(0).setRotY(0).setRotZ(0).setTranslateX(0).setTranslateY(0).setTranslateZ(0);
        insns.add(new VarInsnNode(Opcodes.ALOAD, 9));
        insns.add(new InsnNode(Opcodes.FCONST_0));
        insns.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, "com/geckolib/animation/state/BoneSnapshot",
                "setRotX", "(F)Lcom/geckolib/animation/state/BoneSnapshot;", false));
        insns.add(new InsnNode(Opcodes.FCONST_0));
        insns.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, "com/geckolib/animation/state/BoneSnapshot",
                "setRotY", "(F)Lcom/geckolib/animation/state/BoneSnapshot;", false));
        insns.add(new InsnNode(Opcodes.FCONST_0));
        insns.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, "com/geckolib/animation/state/BoneSnapshot",
                "setRotZ", "(F)Lcom/geckolib/animation/state/BoneSnapshot;", false));
        insns.add(new InsnNode(Opcodes.FCONST_0));
        insns.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, "com/geckolib/animation/state/BoneSnapshot",
                "setTranslateX", "(F)Lcom/geckolib/animation/state/BoneSnapshot;", false));
        insns.add(new InsnNode(Opcodes.FCONST_0));
        insns.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, "com/geckolib/animation/state/BoneSnapshot",
                "setTranslateY", "(F)Lcom/geckolib/animation/state/BoneSnapshot;", false));
        insns.add(new InsnNode(Opcodes.FCONST_0));
        insns.add(new MethodInsnNode(
                Opcodes.INVOKEVIRTUAL, "com/geckolib/animation/state/BoneSnapshot",
                "setTranslateZ", "(F)Lcom/geckolib/animation/state/BoneSnapshot;", false));
        insns.add(new InsnNode(Opcodes.POP));

        insns.add(lNext);
        insns.add(new FrameNode(Opcodes.F_SAME, 0, null, 0, null));
        insns.add(new JumpInsnNode(Opcodes.GOTO, lLoop));

        insns.add(lRet);
        insns.add(new FrameNode(Opcodes.F_CHOP, 2, null, 0, null));
        insns.add(new InsnNode(Opcodes.RETURN));
        return mn;
    }

    // -------------------------------------------------------------------------
    // 2. UmvuthiSunLayer: remove duplicate bone.translateToPivotPoint(ps)
    // -------------------------------------------------------------------------

    private static boolean isSunLayerPatched(ClassNode cn) {
        MethodNode mn = findMethod(cn, SUN_LAMBDA_NAME, SUN_LAMBDA_DESC);
        if (mn == null) {
            return false;
        }
        return !hasMethodCall(
                mn, Opcodes.INVOKEVIRTUAL, "com/geckolib/cache/model/GeoBone",
                "translateToPivotPoint", "(Lcom/mojang/blaze3d/vertex/PoseStack;)V");
    }

    private static void patchSunLayer(ClassNode cn) {
        MethodNode mn = findMethod(cn, SUN_LAMBDA_NAME, SUN_LAMBDA_DESC);
        if (mn == null) {
            throw new IllegalStateException(SUN_LAMBDA_NAME + " not found in UmvuthiSunLayer");
        }
        int removed = 0;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; ) {
            AbstractInsnNode next = insn.getNext();
            if (insn.getOpcode() == Opcodes.INVOKEVIRTUAL && insn instanceof MethodInsnNode m
                    && m.owner.equals("com/geckolib/cache/model/GeoBone")
                    && m.name.equals("translateToPivotPoint")
                    && m.desc.equals("(Lcom/mojang/blaze3d/vertex/PoseStack;)V")) {
                AbstractInsnNode p1 = prevReal(insn);
                AbstractInsnNode p2 = p1 != null ? prevReal(p1) : null;
                if (p1 instanceof VarInsnNode v1 && v1.getOpcode() == Opcodes.ALOAD && v1.var == 6
                        && p2 instanceof VarInsnNode v2 && v2.getOpcode() == Opcodes.ALOAD && v2.var == 4) {
                    mn.instructions.remove(p2);
                    mn.instructions.remove(p1);
                    mn.instructions.remove(insn);
                    removed++;
                } else {
                    throw new IllegalStateException("Unexpected operand pattern before translateToPivotPoint");
                }
            }
            insn = next;
        }
        if (removed != 1) {
            throw new IllegalStateException("Expected 1 duplicate translateToPivotPoint in UmvuthiSunLayer, removed " + removed);
        }
    }

    // -------------------------------------------------------------------------
    // 3. MowzieAnimationController: remove world-tick lastAnimatableAge write
    // -------------------------------------------------------------------------

    private static boolean isAnimCtrlPatched(ClassNode cn) {
        MethodNode mn = findMethod(cn, "playAnimation", PLAY_ANIM_DESC);
        if (mn == null) {
            return false;
        }
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn.getOpcode() == Opcodes.PUTFIELD && insn instanceof FieldInsnNode f
                    && f.name.equals("lastAnimatableAge") && f.desc.equals("D")) {
                return false;
            }
        }
        return true;
    }

    private static void patchAnimCtrl(ClassNode cn) {
        MethodNode mn = findMethod(cn, "playAnimation", PLAY_ANIM_DESC);
        if (mn == null) {
            throw new IllegalStateException("playAnimation not found in MowzieAnimationController");
        }
        int removed = 0;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; ) {
            AbstractInsnNode next = insn.getNext();
            if (insn.getOpcode() == Opcodes.PUTFIELD && insn instanceof FieldInsnNode f
                    && f.name.equals("lastAnimatableAge") && f.desc.equals("D")) {
                AbstractInsnNode p1 = prevReal(insn);
                AbstractInsnNode p2 = p1 != null ? prevReal(p1) : null;
                if (p1 instanceof MethodInsnNode m1 && m1.getOpcode() == Opcodes.INVOKESTATIC
                        && m1.owner.equals("com/geckolib/util/ClientUtil")
                        && m1.name.equals("getCurrentTick")
                        && m1.desc.equals("()D")
                        && p2 instanceof VarInsnNode v2 && v2.getOpcode() == Opcodes.ALOAD && v2.var == 0) {
                    mn.instructions.remove(p2);
                    mn.instructions.remove(p1);
                    mn.instructions.remove(insn);
                    removed++;
                } else {
                    throw new IllegalStateException("Unexpected operand pattern before putfield lastAnimatableAge");
                }
            }
            insn = next;
        }
        if (removed != 1) {
            throw new IllegalStateException("Expected 1 lastAnimatableAge write in playAnimation, removed " + removed);
        }
    }

    // -------------------------------------------------------------------------
    // 4. UmvuthanaSunLayer: switch entityTranslucent -> MMRenderType.getGlowingEffect
    // -------------------------------------------------------------------------

    private static boolean isUmvuthanaSunPatched(ClassNode cn) {
        MethodNode mn = findMethod(cn, "submitRenderTask", UMVUTHANA_SUN_SUBMIT_DESC);
        if (mn == null) {
            return false;
        }
        boolean usesGlow = hasMethodCall(
                mn, Opcodes.INVOKESTATIC, MM_RENDER_TYPE, "getGlowingEffect", GLOWING_EFFECT_DESC);
        boolean usesLit = hasMethodCall(
                mn, Opcodes.INVOKESTATIC, "net/minecraft/client/renderer/rendertype/RenderTypes",
                "entityTranslucent", "(Lnet/minecraft/resources/Identifier;Z)Lnet/minecraft/client/renderer/rendertype/RenderType;");
        return usesGlow && !usesLit;
    }

    private static void patchUmvuthanaSun(ClassNode cn) {
        MethodNode mn = findMethod(cn, "submitRenderTask", UMVUTHANA_SUN_SUBMIT_DESC);
        if (mn == null) {
            throw new IllegalStateException("submitRenderTask not found in UmvuthanaSunLayer");
        }
        int replaced = 0;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; ) {
            AbstractInsnNode next = insn.getNext();
            if (insn.getOpcode() == Opcodes.INVOKESTATIC && insn instanceof MethodInsnNode m
                    && m.owner.equals("net/minecraft/client/renderer/rendertype/RenderTypes")
                    && m.name.equals("entityTranslucent")
                    && m.desc.equals("(Lnet/minecraft/resources/Identifier;Z)Lnet/minecraft/client/renderer/rendertype/RenderType;")) {
                AbstractInsnNode p1 = prevReal(insn);
                if (p1 == null || (p1.getOpcode() != Opcodes.ICONST_1 && p1.getOpcode() != Opcodes.ICONST_0)) {
                    throw new IllegalStateException("Unexpected boolean constant before RenderTypes.entityTranslucent");
                }
                mn.instructions.remove(p1);
                mn.instructions.set(
                        insn,
                        new MethodInsnNode(
                                Opcodes.INVOKESTATIC,
                                MM_RENDER_TYPE,
                                "getGlowingEffect",
                                GLOWING_EFFECT_DESC,
                                false));
                replaced++;
            }
            insn = next;
        }
        if (replaced != 1) {
            throw new IllegalStateException("Expected 1 RenderTypes.entityTranslucent in UmvuthanaSunLayer, replaced " + replaced);
        }
    }

    // -------------------------------------------------------------------------
    // 5. ItemUmvuthanaMask: read GeoArmorRenderer.IS_GECKOLIB_WEARER in predicate
    // -------------------------------------------------------------------------

    private static boolean isMaskItemPatched(ClassNode cn) {
        MethodNode mn = findMethod(cn, "predicate", MASK_PREDICATE_DESC);
        if (mn == null) {
            return false;
        }
        boolean usesGeoWearer = false;
        boolean usesLateTicket = false;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn.getOpcode() == Opcodes.GETSTATIC && insn instanceof FieldInsnNode f) {
                if (f.owner.equals("com/geckolib/renderer/GeoArmorRenderer")
                        && f.name.equals("IS_GECKOLIB_WEARER")
                        && f.desc.equals("Lcom/geckolib/constant/dataticket/DataTicket;")) {
                    usesGeoWearer = true;
                } else if (f.owner.equals(MASK_ITEM_OWNER)
                        && f.name.equals("IS_UMVUTHANA")
                        && f.desc.equals("Lcom/geckolib/constant/dataticket/DataTicket;")) {
                    usesLateTicket = true;
                }
            }
        }
        return usesGeoWearer && !usesLateTicket;
    }

    private static void patchMaskItem(ClassNode cn) {
        MethodNode mn = findMethod(cn, "predicate", MASK_PREDICATE_DESC);
        if (mn == null) {
            throw new IllegalStateException("predicate not found in ItemUmvuthanaMask");
        }
        int replaced = 0;
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn.getOpcode() == Opcodes.GETSTATIC && insn instanceof FieldInsnNode f
                    && f.owner.equals(MASK_ITEM_OWNER)
                    && f.name.equals("IS_UMVUTHANA")
                    && f.desc.equals("Lcom/geckolib/constant/dataticket/DataTicket;")) {
                f.owner = "com/geckolib/renderer/GeoArmorRenderer";
                f.name = "IS_GECKOLIB_WEARER";
                replaced++;
            }
        }
        if (replaced != 1) {
            throw new IllegalStateException("Expected 1 IS_UMVUTHANA read in ItemUmvuthanaMask.predicate, replaced " + replaced);
        }
    }

    // -------------------------------------------------------------------------
    // Helpers, verification, and deterministic ZIP rewrite
    // -------------------------------------------------------------------------

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        AbstractInsnNode cur = n.getPrevious();
        while (cur != null && (cur instanceof LineNumberNode || cur instanceof LabelNode || cur instanceof FrameNode)) {
            cur = cur.getPrevious();
        }
        return cur;
    }

    private static boolean hasPoseStackCall(MethodNode mn, String methodName) {
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn.getOpcode() == Opcodes.INVOKEVIRTUAL && insn instanceof MethodInsnNode m
                    && m.owner.equals("com/mojang/blaze3d/vertex/PoseStack")
                    && m.name.equals(methodName)) {
                return true;
            }
        }
        return false;
    }

    private static boolean hasMethodCall(MethodNode mn, int opcode, String owner, String name, String desc) {
        for (AbstractInsnNode insn = mn.instructions.getFirst(); insn != null; insn = insn.getNext()) {
            if (insn.getOpcode() == opcode && insn instanceof MethodInsnNode m
                    && m.owner.equals(owner) && m.name.equals(name) && m.desc.equals(desc)) {
                return true;
            }
        }
        return false;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (m.name.equals(name) && m.desc.equals(desc)) {
                return m;
            }
        }
        return null;
    }

    private static ClassNode readClass(byte[] raw) {
        ClassNode cn = new ClassNode();
        new ClassReader(raw).accept(cn, 0);
        return cn;
    }

    private static byte[] writeAndVerify(ClassNode cn) throws Exception {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();

        // Structural + BasicVerifier check
        ClassNode checkNode = new ClassNode();
        new ClassReader(out).accept(new CheckClassAdapter(checkNode, true), 0);
        Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
        for (MethodNode m : checkNode.methods) {
            analyzer.analyze(checkNode.name, m);
        }
        return out;
    }

    private static byte[] readEntry(ZipFile zf, String name) throws IOException {
        ZipEntry ze = zf.getEntry(name);
        if (ze == null) {
            return null;
        }
        try (InputStream is = zf.getInputStream(ze)) {
            return is.readAllBytes();
        }
    }

    private static boolean isSignatureFile(String name) {
        String up = name.toUpperCase(Locale.ROOT);
        if (!up.startsWith("META-INF/")) {
            return false;
        }
        String rest = up.substring("META-INF/".length());
        if (rest.indexOf('/') >= 0) {
            return false;
        }
        return rest.endsWith(".SF") || rest.endsWith(".RSA") || rest.endsWith(".DSA") || rest.endsWith(".EC");
    }

    private static void rewriteJar(Path jarPath, Map<String, byte[]> replacements) throws IOException {
        Path tmp = Files.createTempFile(jarPath.getParent(), ".mowzie-p3r-", ".jar.tmp");
        try {
            byte[] buf = new byte[IO_BUF];
            Set<String> written = new HashSet<>();
            try (ZipFile zf = new ZipFile(jarPath.toFile());
                 ZipOutputStream zos = new ZipOutputStream(new BufferedOutputStream(Files.newOutputStream(tmp)))) {
                Enumeration<? extends ZipEntry> en = zf.entries();
                while (en.hasMoreElements()) {
                    ZipEntry in = en.nextElement();
                    String name = in.getName();
                    if (isSignatureFile(name) || !written.add(name)) {
                        continue;
                    }
                    byte[] replaced = replacements.get(name);
                    if (replaced != null) {
                        writeDeflatedEntry(zos, name, replaced);
                        continue;
                    }
                    if (in.isDirectory() || name.endsWith(".jar")) {
                        byte[] raw;
                        try (InputStream is = zf.getInputStream(in)) {
                            raw = is.readAllBytes();
                        }
                        writeStoredEntry(zos, name, raw, in.getTime());
                    } else {
                        ZipEntry out = new ZipEntry(name);
                        out.setMethod(ZipEntry.DEFLATED);
                        if (in.getTime() != -1L) {
                            out.setTime(in.getTime());
                        }
                        zos.putNextEntry(out);
                        try (InputStream is = zf.getInputStream(in)) {
                            int r;
                            while ((r = is.read(buf)) != -1) {
                                zos.write(buf, 0, r);
                            }
                        }
                        zos.closeEntry();
                    }
                }
                for (Map.Entry<String, byte[]> e : replacements.entrySet()) {
                    if (written.add(e.getKey())) {
                        writeDeflatedEntry(zos, e.getKey(), e.getValue());
                    }
                }
            }
            verifyZip(tmp);
            replaceAtomicWithRetry(tmp, jarPath);
        } finally {
            Files.deleteIfExists(tmp);
        }
    }

    private static void writeDeflatedEntry(ZipOutputStream zos, String name, byte[] data) throws IOException {
        ZipEntry out = new ZipEntry(name);
        out.setMethod(ZipEntry.DEFLATED);
        out.setTimeLocal(FIXED_TIME);
        zos.putNextEntry(out);
        zos.write(data);
        zos.closeEntry();
    }

    private static void writeStoredEntry(ZipOutputStream zos, String name, byte[] data, long time) throws IOException {
        ZipEntry out = new ZipEntry(name);
        out.setMethod(ZipEntry.STORED);
        out.setSize(data.length);
        out.setCompressedSize(data.length);
        CRC32 crc = new CRC32();
        crc.update(data);
        out.setCrc(crc.getValue());
        if (time != -1L) {
            out.setTime(time);
        } else {
            out.setTimeLocal(FIXED_TIME);
        }
        zos.putNextEntry(out);
        zos.write(data);
        zos.closeEntry();
    }

    private static void verifyZip(Path jarPath) throws IOException {
        try (ZipFile zf = new ZipFile(jarPath.toFile())) {
            Enumeration<? extends ZipEntry> en = zf.entries();
            byte[] buf = new byte[8192];
            while (en.hasMoreElements()) {
                ZipEntry ze = en.nextElement();
                if (ze.getName().endsWith(".jar") && ze.getMethod() != ZipEntry.STORED) {
                    throw new IOException("Nested JiJ must be ZIP_STORED: " + ze.getName());
                }
                try (InputStream is = zf.getInputStream(ze)) {
                    while (is.read(buf) != -1) {
                        // verify CRC
                    }
                }
            }
        }
    }

    private static void replaceAtomicWithRetry(Path src, Path dst) throws IOException {
        IOException last = null;
        for (int i = 0; i < 6; i++) {
            try {
                Files.move(src, dst, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
                return;
            } catch (AtomicMoveNotSupportedException e) {
                Files.move(src, dst, StandardCopyOption.REPLACE_EXISTING);
                return;
            } catch (IOException e) {
                last = e;
                try {
                    Thread.sleep(150L);
                } catch (InterruptedException ie) {
                    Thread.currentThread().interrupt();
                    throw e;
                }
            }
        }
        throw last;
    }
}
"""


def find_executable(candidates: tuple[str, ...], fallback_name: str) -> str:
    for cand in candidates:
        if cand and os.path.isfile(cand):
            return cand
    found = shutil.which(fallback_name)
    if found:
        return found
    raise FileNotFoundError(f"Could not locate {fallback_name} executable")


def collect_asm_jars(asm_dir: Path | None) -> list[str]:
    roots: list[Path] = []
    if asm_dir is not None:
        roots.append(asm_dir)
    for p in _default_asm_roots():
        if p.exists():
            roots.append(p)
    wanted = ("asm-", "asm-tree-", "asm-util-", "asm-analysis-", "asm-commons-")
    best: dict[str, Path] = {}
    for root in roots:
        for jar in root.rglob("*.jar"):
            name = jar.name
            if name.endswith("-sources.jar") or name.endswith("-javadoc.jar"):
                continue
            for prefix in wanted:
                if name.startswith(prefix):
                    rest = name[len(prefix) :]
                    if rest and rest[0].isdigit():
                        prev = best.get(prefix)
                        if prev is None or name > prev.name:
                            best[prefix] = jar
                        break
    missing = [w for w in ("asm-", "asm-tree-", "asm-util-", "asm-analysis-") if w not in best]
    if missing:
        raise FileNotFoundError(f"Missing OW2 ASM jars ({', '.join(missing)}) under {roots}")
    return [str(p) for p in best.values()]


def verify_zip_python(jar_path: Path) -> None:
    with zipfile.ZipFile(jar_path, "r") as zf:
        bad = zf.testzip()
        if bad is not None:
            raise RuntimeError(f"Corrupt ZIP entry in {jar_path}: {bad}")
        for info in zf.infolist():
            if info.filename.endswith(".jar") and info.compress_type != zipfile.ZIP_STORED:
                raise RuntimeError(f"Nested JAR is not ZIP_STORED in {jar_path}: {info.filename}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Apply or check MC 26.4 Mowzie's Mobs model, layer & animation fixes."
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--apply", action="store_true", help="Apply patch to mods directory.")
    mode.add_argument("--check", action="store_true", help="Check whether patch is applied.")
    parser.add_argument("mods_dir", type=Path, help=f"Directory containing {MOWZIE_JAR}.")
    parser.add_argument("--asm-dir", type=Path, default=None, help="Optional directory containing OW2 ASM 9.x jars.")
    args = parser.parse_args(argv)

    mods_dir = args.mods_dir.resolve()
    if not (mods_dir / MOWZIE_JAR).is_file():
        print(f"ERROR: missing {mods_dir / MOWZIE_JAR}", file=sys.stderr)
        return 1

    try:
        java_exe = find_executable(_default_java_candidates("java"), "java")
        javac_exe = find_executable(_default_java_candidates("javac"), "javac")
        asm_jars = collect_asm_jars(args.asm_dir)
    except Exception as exc:
        print(f"TOOLING_ERROR: {exc}", file=sys.stderr)
        return 2

    cp = os.pathsep.join(asm_jars)
    with tempfile.TemporaryDirectory(prefix="oalgo_p3r_mowzie_") as td:
        td_path = Path(td)
        src = td_path / "SwarmP3rMowziesMobsModelsPatcher.java"
        src.write_text(JAVA_PATCHER_SOURCE.lstrip("\n"), encoding="utf-8", newline="\n")
        comp = subprocess.run(
            [javac_exe, "-cp", cp, "-d", str(td_path), str(src)],
            capture_output=True,
            text=True,
        )
        if comp.returncode != 0:
            print("JAVAC_ERROR:", comp.stderr, file=sys.stderr)
            return 2

        run_cp = os.pathsep.join([str(td_path), cp])
        action = "check" if args.check else "apply"
        proc = subprocess.run(
            [java_exe, "-cp", run_cp, "SwarmP3rMowziesMobsModelsPatcher", action, str(mods_dir)],
            capture_output=True,
            text=True,
        )
        if proc.stdout:
            print(proc.stdout.rstrip())
        if proc.stderr:
            print(proc.stderr.rstrip(), file=sys.stderr)
        if proc.returncode != 0:
            return proc.returncode

    if args.apply:
        verify_zip_python(mods_dir / MOWZIE_JAR)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
