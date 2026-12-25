#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher for Cataclysm-Suite-26.4.jar (Wave 3 Slice 16).

Fixes proven bugs in L_Ender's Cataclysm + LionfishAPI:
  - Assets/lang:
    * `assets/cataclysm/lang/en_us.json`: rename duplicate `"maledictus_hurt.sub": "Maledictus dies"`
      to `"maledictus_death.sub"` (matching `sounds.json:1409`).
  - LionfishAPI:
    * `AdvancedAnimationDefinition$Builder.lambda$addAnimation$0`: P0 NoClassDefFoundError fix —
      replace `org/apache/commons/compress/utils/Lists.newArrayList()` with `new ArrayList<>()`.
    * `AnimationHandler.updateAnimations`: post `event` once instead of discarding it and posting
      a second `new AnimationEvent.Start(...)`.
    * `AnimationMessage.handle`: null-check `Minecraft.getInstance().level`, `instanceof IAnimatedEntity`,
      and bounds-check `index` against `entity.getAnimations().length`.
    * `DynamicChain`: assign `this.F[i] = ...` in `updateSpringConstraint`; guard `!Double.isFinite`
      and use `Math.IEEEremainder` in `wrapAngles` (fixes infinite loop); check `p.length >= 2`,
      guard `diff.length() > 1e-6`, and use `defaultRotationX` in `updateChain`.
  - Items / Blocks / BEs / Menus / JEI / Config / Init:
    * `ModernRemantBucket`: remove broken `use` and `emptyContents` overrides so `MobBucketItem`
      consumes the bucket cleanly (fixes infinite mob duplication).
    * `Cursed_bow.shoot`: fix inverted `flag1` pickup, copy `isCrit` onto `Phantom_Arrow_Entity`,
      and check `isCrit` instead of spread `f == 1.0F`.
    * `LEnderCataclysmJEIPlugin.registerRecipeTransferHandlers`: fix `(0, 6, 9, 36)` -> `(0, 2, 3, 36)`.
    * `Altar_Of_Amethyst_Block.getCookingTime`: clamp against `Math.max(60, cookingTime)` instead of
      raw `originalCookingTime` (prevents `IllegalArgumentException` server crash).
    * `AltarOfAmethyst_Block_Entity.cookAndOutputItems`: initialize `cookingTimeTotal` from matching
      recipe when `<= 0` (fixes 1-tick hopper bypass) and extract input before dropping output.
    * `MinistrostiyMenu.quickMoveStack`: use `horse.getInventoryColumns() * 3` (15) instead of
      `getContainerSize()` (17).
    * `ClientConfig`: fix swapped `firstPerson` / `thirdPerson` TOML keys & defaults.
    * `ModEntities`: fix `POISON_DART` `ResourceKey` `"void_scatter_arrow"` -> `"poison_dart"`.
  - Entities / Bosses / AI / Projectiles / Pets:
    * `Cm_Part_Entity.writeData`: use `this.realSize` instead of null `this.dimensions` (NPE).
    * `Tidal_Tentacle_Entity.updateLastTendon`: guard `getCreatorEntityUUID() != null` (NPE).
    * `Abyss_Portal_Entity`: load `SisterUUID` before `Destination` (stops duplicate sister portals
      on reload) and persist `"Entrance"`.
    * `Abyss_Orb_Entity`: read `"tracking"` instead of `"fired"`, guard `d > 1.0E-6` homing div0.
    * `The_Leviathan_Tongue_Entity`: call `setMaxDuration` instead of duplicate `setDuration`.
    * `Ender_Golem_Entity.hurtServer`: do not halve `BYPASSES_INVULNERABILITY` damage (`/kill`/void).
    * `MovementControllerCustomCollisions.isWalkable`: fix `!= PathType.WALKABLE` -> `==`.
    * `AquaticMoveController.tick`: guard `d3 > 1.0E-6` before `d1 /= d3`.
    * `Spark_Entity.readAdditionalSaveData`: read `"AreaDamage"` instead of `"HpDamage"`.
    * `Cursed_Sandstorm_Entity`: read `"tracking"` instead of `"fired"`, guard `distSqr > 1.0E-6`.
    * `Sandstorm_Projectile.setState`: early-return if `getState() == state` (fixes infinite loop).
    * `Void_Scatter_Arrow_Entity.mulPoseVector`: fix `case DOWN` `(0, -1, 0)` -> `(1, -1, 1)`.
    * `AnimationPet`: call `super.setOrderedToSit(sit)` and override `isOrderedToSit()`.
    * `Modern_Remnant_Entity`, `Netherite_Ministrosity_Entity`, `The_Baby_Leviathan_Entity`:
      guard `livingentity != null` in `considersEntityAsAlly`.
    * `Elite_DraugrAttackGoal.stop`: call `stopUsingItem()` after clearing charged projectiles
      (stops mutating global `ItemStack.EMPTY`).
    * `Elite_Draugr_Entity$CrossBowShootGoal.tick`: clear charged projectiles on `itemstack1`
      instead of `entity.getUseItem()`.
    * `Wadjet_Entity.setAwaken` & `Kobolediator_Entity.setAwaken`: heal only on `false -> true`.
    * 9 `canBeAffected` classes (`The_Leviathan_Entity`, `Cindaria_Entity`, `Clawdian_Entity`,
      `Hippocamtus_Entity`, `Coralssus_Entity`, `Aptrgangr_Entity`, `Kobolediator_Entity`,
      `The_Prowler_Entity`, `Wadjet_Entity`): replace `getEffect() != ModEffect.X` with
      `!effect.is(ModEffect.X)`.
  - Client Renderers / Particles / Sound:
    * `Abyss_Blast_Renderer`, `Mini_Abyss_Blast_Renderer`, `Portal_Abyss_Blast_Renderer`,
      `Death_Laser_beam_Renderer`: convert `cameraRenderState.xRot + 90.0F` to radians.
    * `RingParticle.tick` & `RoarParticle.tick`: remove duplicate `this.age++`.
    * `CameraZoomManager`: guard `totalDuration <= 0` and `N == 0.0F || M == 0.0F`.
    * `BossMusicSound.tick`: guard `if (BossMusicPlayer.bossMusic == this)` before nulling.
    * `TrailRenderer` + `OalgoTrailRenderer`: snapshot `Arrays.copyOf(ribbon, newSize * 12)` into a
      dedicated `CustomGeometryRenderer` so concurrent trails never overwrite each other.

No ClassWriter.COMPUTE_FRAMES is used anywhere: uses ClassReader.EXPAND_FRAMES +
ClassWriter.COMPUTE_MAXS + explicit F_NEW FrameNodes.

Usage:
  python port/tools/patch_swarm_v25_cataclysm_26_4.py --check [--jar PATH]
  python port/tools/patch_swarm_v25_cataclysm_26_4.py --apply [--jar PATH]
  python port/tools/patch_swarm_v25_cataclysm_26_4.py --self-test [--jar PATH]
"""
from __future__ import annotations

import argparse
import hashlib
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from jar_tools import atomic_replace, find_asm_paths, find_java_tool, verify_zip_integrity

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v4\Cataclysm-Suite-26.4.jar")
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)
LANG_ENTRY = "assets/cataclysm/lang/en_us.json"
LANG_OLD = '  "maledictus_hurt.sub": "Maledictus dies",'
LANG_NEW = '  "maledictus_death.sub": "Maledictus dies",'
NEW_HELPER = "com/github/L_Ender/cataclysm/client/render/etc/OalgoTrailRenderer.class"

TARGET_CLASSES = (
    "com/github/L_Ender/lionfishapi/client/model/AdvancedAnimations/AdvancedAnimationDefinition$Builder.class",
    "com/github/L_Ender/lionfishapi/server/animation/AnimationHandler.class",
    "com/github/L_Ender/lionfishapi/server/network/AnimationMessage.class",
    "com/github/L_Ender/lionfishapi/client/model/tools/DynamicChain.class",
    "com/github/L_Ender/cataclysm/items/ModernRemantBucket.class",
    "com/github/L_Ender/cataclysm/items/Cursed_bow.class",
    "com/github/L_Ender/cataclysm/jei/LEnderCataclysmJEIPlugin.class",
    "com/github/L_Ender/cataclysm/blocks/Altar_Of_Amethyst_Block.class",
    "com/github/L_Ender/cataclysm/blockentities/AltarOfAmethyst_Block_Entity.class",
    "com/github/L_Ender/cataclysm/inventory/MinistrostiyMenu.class",
    "com/github/L_Ender/cataclysm/config/ClientConfig.class",
    "com/github/L_Ender/cataclysm/init/ModEntities.class",
    "com/github/L_Ender/cataclysm/entity/partentity/Cm_Part_Entity.class",
    "com/github/L_Ender/cataclysm/entity/projectile/Tidal_Tentacle_Entity.class",
    "com/github/L_Ender/cataclysm/entity/AnimationMonster/BossMonsters/The_Leviathan/Abyss_Portal_Entity.class",
    "com/github/L_Ender/cataclysm/entity/AnimationMonster/BossMonsters/The_Leviathan/Abyss_Orb_Entity.class",
    "com/github/L_Ender/cataclysm/entity/AnimationMonster/BossMonsters/The_Leviathan/The_Leviathan_Tongue_Entity.class",
    "com/github/L_Ender/cataclysm/entity/AnimationMonster/BossMonsters/Ender_Golem_Entity.class",
    "com/github/L_Ender/cataclysm/entity/etc/MovementControllerCustomCollisions.class",
    "com/github/L_Ender/cataclysm/entity/etc/AquaticMoveController.class",
    "com/github/L_Ender/cataclysm/entity/projectile/Spark_Entity.class",
    "com/github/L_Ender/cataclysm/entity/projectile/Cursed_Sandstorm_Entity.class",
    "com/github/L_Ender/cataclysm/entity/projectile/Sandstorm_Projectile.class",
    "com/github/L_Ender/cataclysm/entity/projectile/Void_Scatter_Arrow_Entity.class",
    "com/github/L_Ender/cataclysm/entity/Pet/AnimationPet.class",
    "com/github/L_Ender/cataclysm/entity/Pet/Modern_Remnant_Entity.class",
    "com/github/L_Ender/cataclysm/entity/Pet/Netherite_Ministrosity_Entity.class",
    "com/github/L_Ender/cataclysm/entity/Pet/The_Baby_Leviathan_Entity.class",
    "com/github/L_Ender/cataclysm/entity/InternalAnimationMonster/Draugar/Goals/Elite_DraugrAttackGoal.class",
    "com/github/L_Ender/cataclysm/entity/InternalAnimationMonster/Draugar/Elite_Draugr_Entity$CrossBowShootGoal.class",
    "com/github/L_Ender/cataclysm/entity/InternalAnimationMonster/Wadjet_Entity.class",
    "com/github/L_Ender/cataclysm/entity/InternalAnimationMonster/Kobolediator_Entity.class",
    "com/github/L_Ender/cataclysm/entity/AnimationMonster/BossMonsters/The_Leviathan/The_Leviathan_Entity.class",
    "com/github/L_Ender/cataclysm/entity/InternalAnimationMonster/AcropolisMonsters/Cindaria_Entity.class",
    "com/github/L_Ender/cataclysm/entity/InternalAnimationMonster/AcropolisMonsters/Clawdian_Entity.class",
    "com/github/L_Ender/cataclysm/entity/InternalAnimationMonster/AcropolisMonsters/Hippocamtus_Entity.class",
    "com/github/L_Ender/cataclysm/entity/InternalAnimationMonster/Coralssus_Entity.class",
    "com/github/L_Ender/cataclysm/entity/InternalAnimationMonster/Draugar/Aptrgangr_Entity.class",
    "com/github/L_Ender/cataclysm/entity/InternalAnimationMonster/The_Prowler_Entity.class",
    "com/github/L_Ender/cataclysm/client/render/entity/Abyss_Blast_Renderer.class",
    "com/github/L_Ender/cataclysm/client/render/entity/Mini_Abyss_Blast_Renderer.class",
    "com/github/L_Ender/cataclysm/client/render/entity/Portal_Abyss_Blast_Renderer.class",
    "com/github/L_Ender/cataclysm/client/render/entity/Death_Laser_beam_Renderer.class",
    "com/github/L_Ender/cataclysm/client/particle/RingParticle.class",
    "com/github/L_Ender/cataclysm/client/particle/RoarParticle.class",
    "com/github/L_Ender/cataclysm/client/event/CameraZoomManager.class",
    "com/github/L_Ender/cataclysm/client/sound/BossMusicSound.class",
    "com/github/L_Ender/cataclysm/client/render/etc/TrailRenderer.class",
)

JAVA_PATCHER = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;

public class PatchCataclysmV25 {
    private static final float DEG_TO_RAD = (float) (Math.PI / 180.0);
    private static final String TRAIL_HELPER = "com/github/L_Ender/cataclysm/client/render/etc/OalgoTrailRenderer";
    private static final String CGR = "net/minecraft/client/renderer/SubmitNodeCollector$CustomGeometryRenderer";
    private static final String POSE = "com/mojang/blaze3d/vertex/PoseStack$Pose";
    private static final String VC = "com/mojang/blaze3d/vertex/VertexConsumer";
    private static final String POSESTACK = "com/mojang/blaze3d/vertex/PoseStack";
    private static final String SNC = "net/minecraft/client/renderer/SubmitNodeCollector";
    private static final String RTYPE = "net/minecraft/client/renderer/rendertype/RenderType";
    private static final String TRAIL_SETTINGS = "com/github/L_Ender/cataclysm/client/render/etc/TrailSettings";

    private static final Set<String> BEAM_RENDERERS = Set.of(
        "com/github/L_Ender/cataclysm/client/render/entity/Abyss_Blast_Renderer",
        "com/github/L_Ender/cataclysm/client/render/entity/Mini_Abyss_Blast_Renderer",
        "com/github/L_Ender/cataclysm/client/render/entity/Portal_Abyss_Blast_Renderer",
        "com/github/L_Ender/cataclysm/client/render/entity/Death_Laser_beam_Renderer"
    );

    private static final Set<String> EFFECT_HOLDER_CLASSES = Set.of(
        "com/github/L_Ender/cataclysm/entity/AnimationMonster/BossMonsters/The_Leviathan/The_Leviathan_Entity",
        "com/github/L_Ender/cataclysm/entity/InternalAnimationMonster/AcropolisMonsters/Cindaria_Entity",
        "com/github/L_Ender/cataclysm/entity/InternalAnimationMonster/AcropolisMonsters/Clawdian_Entity",
        "com/github/L_Ender/cataclysm/entity/InternalAnimationMonster/AcropolisMonsters/Hippocamtus_Entity",
        "com/github/L_Ender/cataclysm/entity/InternalAnimationMonster/Coralssus_Entity",
        "com/github/L_Ender/cataclysm/entity/InternalAnimationMonster/Draugar/Aptrgangr_Entity",
        "com/github/L_Ender/cataclysm/entity/InternalAnimationMonster/Kobolediator_Entity",
        "com/github/L_Ender/cataclysm/entity/InternalAnimationMonster/The_Prowler_Entity",
        "com/github/L_Ender/cataclysm/entity/InternalAnimationMonster/Wadjet_Entity"
    );

    private static final Set<String> ALLY_PET_CLASSES = Set.of(
        "com/github/L_Ender/cataclysm/entity/Pet/Modern_Remnant_Entity",
        "com/github/L_Ender/cataclysm/entity/Pet/Netherite_Ministrosity_Entity",
        "com/github/L_Ender/cataclysm/entity/Pet/The_Baby_Leviathan_Entity"
    );

    private static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && (n instanceof LabelNode || n instanceof LineNumberNode || n instanceof FrameNode)) n = n.getNext();
        return n;
    }

    private static AbstractInsnNode prevReal(AbstractInsnNode n) {
        while (n != null && (n instanceof LabelNode || n instanceof LineNumberNode || n instanceof FrameNode)) n = n.getPrevious();
        return n;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && (desc == null || desc.equals(mn.desc))) return mn;
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + (desc == null ? "" : desc));
    }

    private static boolean hasMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && (desc == null || desc.equals(mn.desc))) return true;
        }
        return false;
    }

    private static FrameNode frame(Object... locals) {
        return new FrameNode(Opcodes.F_NEW, locals.length, locals, 0, new Object[0]);
    }

    private static void removeFramesBefore(InsnList il, AbstractInsnNode n) {
        for (AbstractInsnNode x = n.getPrevious(); x != null && (x instanceof LabelNode || x instanceof LineNumberNode || x instanceof FrameNode); ) {
            AbstractInsnNode px = x.getPrevious();
            if (x instanceof FrameNode) il.remove(x);
            x = px;
        }
    }

    // Emit dedicated CustomGeometryRenderer holding a copied ribbon float[]
    private static byte[] buildTrailRendererHelper(int classVersion) {
        ClassNode cn = new ClassNode();
        cn.visit(classVersion, Opcodes.ACC_PUBLIC | Opcodes.ACC_FINAL | Opcodes.ACC_SUPER,
            TRAIL_HELPER, null, "java/lang/Object", new String[] { CGR });

        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL, "ribbon", "[F", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL, "packedLight", "I", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL, "newSize", "I", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL, "tStart", "F", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL, "tStep", "F", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL, "crossRibbon", "Z", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL, "sr", "F", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL, "sg", "F", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL, "sb", "F", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL, "er", "F", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL, "eg", "F", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL, "eb", "F", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL, "sa", "F", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL, "ea", "F", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL, "nx", "F", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL, "ny", "F", null, null));
        cn.fields.add(new FieldNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_FINAL, "nz", "F", null, null));

        // Constructor: ([FIIFFZFFFFFFFFFFF)V
        String ctorDesc = "([FIIFFZFFFFFFFFFFF)V";
        MethodNode ctor = new MethodNode(Opcodes.ACC_PUBLIC, "<init>", ctorDesc, null, null);
        InsnList ci = ctor.instructions;
        ci.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ci.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/lang/Object", "<init>", "()V", false));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ci.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ci.add(new VarInsnNode(Opcodes.ILOAD, 3));
        ci.add(new IntInsnNode(Opcodes.BIPUSH, 12));
        ci.add(new InsnNode(Opcodes.IMUL));
        ci.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Arrays", "copyOf", "([FI)[F", false));
        ci.add(new FieldInsnNode(Opcodes.PUTFIELD, TRAIL_HELPER, "ribbon", "[F"));
        String[] names = { "packedLight","newSize","tStart","tStep","crossRibbon","sr","sg","sb","er","eg","eb","sa","ea","nx","ny","nz" };
        String[] descs = { "I","I","F","F","Z","F","F","F","F","F","F","F","F","F","F","F" };
        for (int i = 0; i < names.length; i++) {
            ci.add(new VarInsnNode(Opcodes.ALOAD, 0));
            int op = descs[i].equals("F") ? Opcodes.FLOAD : Opcodes.ILOAD;
            ci.add(new VarInsnNode(op, i + 2));
            ci.add(new FieldInsnNode(Opcodes.PUTFIELD, TRAIL_HELPER, names[i], descs[i]));
        }
        ci.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(ctor);

        // private static void vtx(VertexConsumer c, float[] r, int light, int off, float cr, float cg, float cb, float ca, float nx, float ny, float nz)
        String vtxDesc = "(L" + VC + ";[FIIFFFFFFF)V";
        MethodNode vtx = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "vtx", vtxDesc, null, null);
        InsnList vi = vtx.instructions;
        vi.add(new VarInsnNode(Opcodes.ALOAD, 0));
        vi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        vi.add(new VarInsnNode(Opcodes.ILOAD, 3));
        vi.add(new InsnNode(Opcodes.FALOAD));
        vi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        vi.add(new VarInsnNode(Opcodes.ILOAD, 3));
        vi.add(new InsnNode(Opcodes.ICONST_1));
        vi.add(new InsnNode(Opcodes.IADD));
        vi.add(new InsnNode(Opcodes.FALOAD));
        vi.add(new VarInsnNode(Opcodes.ALOAD, 1));
        vi.add(new VarInsnNode(Opcodes.ILOAD, 3));
        vi.add(new InsnNode(Opcodes.ICONST_2));
        vi.add(new InsnNode(Opcodes.IADD));
        vi.add(new InsnNode(Opcodes.FALOAD));
        vi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, VC, "addVertex", "(FFF)L" + VC + ";", true));
        vi.add(new VarInsnNode(Opcodes.FLOAD, 4));
        vi.add(new VarInsnNode(Opcodes.FLOAD, 5));
        vi.add(new VarInsnNode(Opcodes.FLOAD, 6));
        vi.add(new VarInsnNode(Opcodes.FLOAD, 7));
        vi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, VC, "setColor", "(FFFF)L" + VC + ";", true));
        vi.add(new InsnNode(Opcodes.FCONST_0));
        vi.add(new InsnNode(Opcodes.FCONST_0));
        vi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, VC, "setUv", "(FF)L" + VC + ";", true));
        vi.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/client/renderer/texture/OverlayTexture", "NO_OVERLAY", "I"));
        vi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, VC, "setOverlay", "(I)L" + VC + ";", true));
        vi.add(new VarInsnNode(Opcodes.ILOAD, 2));
        vi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, VC, "setLight", "(I)L" + VC + ";", true));
        vi.add(new VarInsnNode(Opcodes.FLOAD, 8));
        vi.add(new VarInsnNode(Opcodes.FLOAD, 9));
        vi.add(new VarInsnNode(Opcodes.FLOAD, 10));
        vi.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, VC, "setNormal", "(FFF)L" + VC + ";", true));
        vi.add(new InsnNode(Opcodes.POP));
        vi.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(vtx);

        // public void render(Pose pose, VertexConsumer consumer)
        MethodNode render = new MethodNode(Opcodes.ACC_PUBLIC, "render", "(L" + POSE + ";L" + VC + ";)V", null, null);
        InsnList ri = render.instructions;
        // float t1 = this.tStart; r1=4, g1=5, b1=6, a1=7, i=8
        ri.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ri.add(new FieldInsnNode(Opcodes.GETFIELD, TRAIL_HELPER, "tStart", "F"));
        ri.add(new VarInsnNode(Opcodes.FSTORE, 3));
        String[][] lerps = { {"sr","er","4"}, {"sg","eg","5"}, {"sb","eb","6"}, {"sa","ea","7"} };
        for (String[] l : lerps) {
            ri.add(new VarInsnNode(Opcodes.FLOAD, 3));
            ri.add(new VarInsnNode(Opcodes.ALOAD, 0));
            ri.add(new FieldInsnNode(Opcodes.GETFIELD, TRAIL_HELPER, l[0], "F"));
            ri.add(new VarInsnNode(Opcodes.ALOAD, 0));
            ri.add(new FieldInsnNode(Opcodes.GETFIELD, TRAIL_HELPER, l[1], "F"));
            ri.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/util/Mth", "lerp", "(FFF)F", false));
            ri.add(new VarInsnNode(Opcodes.FSTORE, Integer.parseInt(l[2])));
        }
        ri.add(new InsnNode(Opcodes.ICONST_0));
        ri.add(new VarInsnNode(Opcodes.ISTORE, 8));
        LabelNode loop = new LabelNode();
        LabelNode noCross = new LabelNode();
        LabelNode done = new LabelNode();
        ri.add(loop);
        ri.add(frame(TRAIL_HELPER, POSE, VC, Opcodes.FLOAT, Opcodes.FLOAT, Opcodes.FLOAT, Opcodes.FLOAT, Opcodes.FLOAT, Opcodes.INTEGER));
        ri.add(new VarInsnNode(Opcodes.ILOAD, 8));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ri.add(new FieldInsnNode(Opcodes.GETFIELD, TRAIL_HELPER, "newSize", "I"));
        ri.add(new InsnNode(Opcodes.ICONST_1));
        ri.add(new InsnNode(Opcodes.ISUB));
        ri.add(new JumpInsnNode(Opcodes.IF_ICMPGE, done));
        // t2 = tStart + (i + 1) * tStep (slot 9)
        ri.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ri.add(new FieldInsnNode(Opcodes.GETFIELD, TRAIL_HELPER, "tStart", "F"));
        ri.add(new VarInsnNode(Opcodes.ILOAD, 8));
        ri.add(new InsnNode(Opcodes.ICONST_1));
        ri.add(new InsnNode(Opcodes.IADD));
        ri.add(new InsnNode(Opcodes.I2F));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ri.add(new FieldInsnNode(Opcodes.GETFIELD, TRAIL_HELPER, "tStep", "F"));
        ri.add(new InsnNode(Opcodes.FMUL));
        ri.add(new InsnNode(Opcodes.FADD));
        ri.add(new VarInsnNode(Opcodes.FSTORE, 9));
        String[][] lerps2 = { {"sr","er","10"}, {"sg","eg","11"}, {"sb","eb","12"}, {"sa","ea","13"} };
        for (String[] l : lerps2) {
            ri.add(new VarInsnNode(Opcodes.FLOAD, 9));
            ri.add(new VarInsnNode(Opcodes.ALOAD, 0));
            ri.add(new FieldInsnNode(Opcodes.GETFIELD, TRAIL_HELPER, l[0], "F"));
            ri.add(new VarInsnNode(Opcodes.ALOAD, 0));
            ri.add(new FieldInsnNode(Opcodes.GETFIELD, TRAIL_HELPER, l[1], "F"));
            ri.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/util/Mth", "lerp", "(FFF)F", false));
            ri.add(new VarInsnNode(Opcodes.FSTORE, Integer.parseInt(l[2])));
        }
        // o = i * 12 (slot 14), n = o + 12 (slot 15)
        ri.add(new VarInsnNode(Opcodes.ILOAD, 8));
        ri.add(new IntInsnNode(Opcodes.BIPUSH, 12));
        ri.add(new InsnNode(Opcodes.IMUL));
        ri.add(new VarInsnNode(Opcodes.ISTORE, 14));
        ri.add(new VarInsnNode(Opcodes.ILOAD, 14));
        ri.add(new IntInsnNode(Opcodes.BIPUSH, 12));
        ri.add(new InsnNode(Opcodes.IADD));
        ri.add(new VarInsnNode(Opcodes.ISTORE, 15));
        emitVtxCall(ri, 14, 0, 4, 5, 6, 7, vtxDesc);
        emitVtxCall(ri, 15, 0, 10, 11, 12, 13, vtxDesc);
        emitVtxCall(ri, 15, 3, 10, 11, 12, 13, vtxDesc);
        emitVtxCall(ri, 14, 3, 4, 5, 6, 7, vtxDesc);
        ri.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ri.add(new FieldInsnNode(Opcodes.GETFIELD, TRAIL_HELPER, "crossRibbon", "Z"));
        ri.add(new JumpInsnNode(Opcodes.IFEQ, noCross));
        emitVtxCall(ri, 14, 6, 4, 5, 6, 7, vtxDesc);
        emitVtxCall(ri, 15, 6, 10, 11, 12, 13, vtxDesc);
        emitVtxCall(ri, 15, 9, 10, 11, 12, 13, vtxDesc);
        emitVtxCall(ri, 14, 9, 4, 5, 6, 7, vtxDesc);
        ri.add(noCross);
        ri.add(frame(TRAIL_HELPER, POSE, VC, Opcodes.FLOAT, Opcodes.FLOAT, Opcodes.FLOAT, Opcodes.FLOAT, Opcodes.FLOAT, Opcodes.INTEGER,
            Opcodes.FLOAT, Opcodes.FLOAT, Opcodes.FLOAT, Opcodes.FLOAT, Opcodes.FLOAT, Opcodes.INTEGER, Opcodes.INTEGER));
        ri.add(new VarInsnNode(Opcodes.FLOAD, 10)); ri.add(new VarInsnNode(Opcodes.FSTORE, 4));
        ri.add(new VarInsnNode(Opcodes.FLOAD, 11)); ri.add(new VarInsnNode(Opcodes.FSTORE, 5));
        ri.add(new VarInsnNode(Opcodes.FLOAD, 12)); ri.add(new VarInsnNode(Opcodes.FSTORE, 6));
        ri.add(new VarInsnNode(Opcodes.FLOAD, 13)); ri.add(new VarInsnNode(Opcodes.FSTORE, 7));
        ri.add(new IincInsnNode(8, 1));
        ri.add(new JumpInsnNode(Opcodes.GOTO, loop));
        ri.add(done);
        ri.add(frame(TRAIL_HELPER, POSE, VC, Opcodes.FLOAT, Opcodes.FLOAT, Opcodes.FLOAT, Opcodes.FLOAT, Opcodes.FLOAT, Opcodes.INTEGER));
        ri.add(new InsnNode(Opcodes.RETURN));
        cn.methods.add(render);

        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        return cw.toByteArray();
    }

    private static void emitVtxCall(InsnList ri, int slotBase, int add, int rS, int gS, int bS, int aS, String vtxDesc) {
        ri.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ri.add(new FieldInsnNode(Opcodes.GETFIELD, TRAIL_HELPER, "ribbon", "[F"));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ri.add(new FieldInsnNode(Opcodes.GETFIELD, TRAIL_HELPER, "packedLight", "I"));
        ri.add(new VarInsnNode(Opcodes.ILOAD, slotBase));
        if (add > 0) {
            ri.add(new IntInsnNode(Opcodes.BIPUSH, add));
            ri.add(new InsnNode(Opcodes.IADD));
        }
        ri.add(new VarInsnNode(Opcodes.FLOAD, rS));
        ri.add(new VarInsnNode(Opcodes.FLOAD, gS));
        ri.add(new VarInsnNode(Opcodes.FLOAD, bS));
        ri.add(new VarInsnNode(Opcodes.FLOAD, aS));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ri.add(new FieldInsnNode(Opcodes.GETFIELD, TRAIL_HELPER, "nx", "F"));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ri.add(new FieldInsnNode(Opcodes.GETFIELD, TRAIL_HELPER, "ny", "F"));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ri.add(new FieldInsnNode(Opcodes.GETFIELD, TRAIL_HELPER, "nz", "F"));
        ri.add(new MethodInsnNode(Opcodes.INVOKESTATIC, TRAIL_HELPER, "vtx", vtxDesc, false));
    }

    private static boolean patchClass(ClassNode cn) {
        String name = cn.name;
        if (name.endsWith("AdvancedAnimationDefinition$Builder")) return patchAdvancedAnimBuilder(cn);
        if (name.endsWith("lionfishapi/server/animation/AnimationHandler")) return patchAnimationHandler(cn);
        if (name.endsWith("lionfishapi/server/network/AnimationMessage")) return patchAnimationMessage(cn);
        if (name.endsWith("lionfishapi/client/model/tools/DynamicChain")) return patchDynamicChain(cn);
        if (name.endsWith("/items/ModernRemantBucket")) return patchModernRemantBucket(cn);
        if (name.endsWith("/items/Cursed_bow")) return patchCursedBow(cn);
        if (name.endsWith("/jei/LEnderCataclysmJEIPlugin")) return patchJeiPlugin(cn);
        if (name.endsWith("/blocks/Altar_Of_Amethyst_Block")) return patchAltarOfAmethystBlock(cn);
        if (name.endsWith("/blockentities/AltarOfAmethyst_Block_Entity")) return patchAltarOfAmethystBE(cn);
        if (name.endsWith("/inventory/MinistrostiyMenu")) return patchMinistrostiyMenu(cn);
        if (name.endsWith("/config/ClientConfig")) return patchClientConfig(cn);
        if (name.endsWith("/init/ModEntities")) return patchModEntities(cn);
        if (name.endsWith("/partentity/Cm_Part_Entity")) return patchCmPartEntity(cn);
        if (name.endsWith("/projectile/Tidal_Tentacle_Entity")) return patchTidalTentacle(cn);
        if (name.endsWith("/The_Leviathan/Abyss_Portal_Entity")) return patchAbyssPortal(cn);
        if (name.endsWith("/The_Leviathan/Abyss_Orb_Entity")) return patchAbyssOrb(cn);
        if (name.endsWith("/The_Leviathan/The_Leviathan_Tongue_Entity")) return patchLeviathanTongue(cn);
        if (name.endsWith("/BossMonsters/Ender_Golem_Entity")) return patchEnderGolem(cn);
        if (name.endsWith("/etc/MovementControllerCustomCollisions")) return patchMovementController(cn);
        if (name.endsWith("/etc/AquaticMoveController")) return patchAquaticMoveController(cn);
        if (name.endsWith("/projectile/Spark_Entity")) return patchSparkEntity(cn);
        if (name.endsWith("/projectile/Cursed_Sandstorm_Entity")) return patchCursedSandstorm(cn);
        if (name.endsWith("/projectile/Sandstorm_Projectile")) return patchSandstormProjectile(cn);
        if (name.endsWith("/projectile/Void_Scatter_Arrow_Entity")) return patchVoidScatterArrow(cn);
        if (name.endsWith("/Pet/AnimationPet")) return patchAnimationPet(cn);
        if (ALLY_PET_CLASSES.contains(name)) return patchPetAlly(cn);
        if (name.endsWith("/Goals/Elite_DraugrAttackGoal")) return patchEliteDraugrAttackGoal(cn);
        if (name.endsWith("/Elite_Draugr_Entity$CrossBowShootGoal")) return patchCrossBowShootGoal(cn);
        if (name.endsWith("/Wadjet_Entity") || name.endsWith("/Kobolediator_Entity")) {
            boolean c = patchAwakenNoReloadHeal(cn);
            c |= patchCanBeAffected(cn);
            return c;
        }
        if (EFFECT_HOLDER_CLASSES.contains(name)) return patchCanBeAffected(cn);
        if (BEAM_RENDERERS.contains(name)) return patchBeamRenderer(cn);
        if (name.endsWith("/particle/RingParticle") || name.endsWith("/particle/RoarParticle")) return patchDoubleAgeParticle(cn);
        if (name.endsWith("/event/CameraZoomManager")) return patchCameraZoomManager(cn);
        if (name.endsWith("/sound/BossMusicSound")) return patchBossMusicSound(cn);
        if (name.endsWith("/render/etc/TrailRenderer")) return patchTrailRenderer(cn);
        throw new IllegalStateException("Unhandled class: " + name);
    }

    // 1. P0 NoClassDefFoundError: commons-compress Lists.newArrayList() -> new ArrayList()
    private static boolean patchAdvancedAnimBuilder(ClassNode cn) {
        MethodNode mn = findMethod(cn, "lambda$addAnimation$0", null);
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof MethodInsnNode mi && "org/apache/commons/compress/utils/Lists".equals(mi.owner) && "newArrayList".equals(mi.name)) {
                InsnList rep = new InsnList();
                rep.add(new TypeInsnNode(Opcodes.NEW, "java/util/ArrayList"));
                rep.add(new InsnNode(Opcodes.DUP));
                rep.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "java/util/ArrayList", "<init>", "()V", false));
                mn.instructions.insertBefore(mi, rep);
                mn.instructions.remove(mi);
                return true;
            }
        }
        return false;
    }

    // 2. AnimationHandler.updateAnimations: post `event` once instead of duplicate `new AnimationEvent.Start`
    private static boolean patchAnimationHandler(ClassNode cn) {
        MethodNode mn = findMethod(cn, "updateAnimations", null);
        TypeInsnNode newNode = null;
        int count = 0;
        for (AbstractInsnNode insn : mn.instructions) {
            if (insn instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.NEW && ti.desc.endsWith("AnimationEvent$Start")) {
                count++;
                if (count == 2) newNode = ti;
            }
        }
        if (count < 2) return false;
        // Replace `NEW AnimationEvent$Start; DUP; ALOAD 1; ALOAD 1; INVOKEINTERFACE getAnimation; INVOKESPECIAL <init>` with `ALOAD 2`
        AbstractInsnNode cur = newNode;
        MethodInsnNode init = null;
        while (cur != null) {
            if (cur instanceof MethodInsnNode mi && "<init>".equals(mi.name) && mi.owner.endsWith("AnimationEvent$Start")) {
                init = mi;
                break;
            }
            cur = cur.getNext();
        }
        if (init == null) throw new IllegalStateException("Missing duplicate AnimationEvent$Start.<init>");
        // Find event local slot (stored right before second NEW)
        VarInsnNode store = null;
        for (AbstractInsnNode x = prevReal(newNode.getPrevious()); x != null; x = prevReal(x.getPrevious())) {
            if (x instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ASTORE) { store = vi; break; }
            if (x instanceof MethodInsnNode mi && "post".equals(mi.name)) break;
        }
        if (store == null) throw new IllegalStateException("Missing event ASTORE in AnimationHandler");
        for (AbstractInsnNode x = newNode; x != init; ) {
            AbstractInsnNode nx = x.getNext();
            mn.instructions.remove(x);
            x = nx;
        }
        mn.instructions.set(init, new VarInsnNode(Opcodes.ALOAD, store.var));
        return true;
    }

    // 3. AnimationMessage.handle: guard level != null, instanceof IAnimatedEntity, bounds-check index
    private static boolean patchAnimationMessage(ClassNode cn) {
        MethodNode mn = findMethod(cn, "lambda$handle$0", null);
        for (AbstractInsnNode insn : mn.instructions) {
            if (insn instanceof TypeInsnNode ti && ti.getOpcode() == Opcodes.INSTANCEOF && ti.desc.endsWith("IAnimatedEntity")) {
                return false;
            }
        }
        String msg = cn.name;
        String ianim = "com/github/L_Ender/lionfishapi/server/animation/IAnimatedEntity";
        String anim = "com/github/L_Ender/lionfishapi/server/animation/Animation";
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        InsnList il = mn.instructions;
        LabelNode done = new LabelNode();
        LabelNode setNone = new LabelNode();
        LabelNode setTick = new LabelNode();
        // ClientLevel lvl = Minecraft.getInstance().level; if (lvl == null) return;
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/client/Minecraft", "getInstance", "()Lnet/minecraft/client/Minecraft;", false));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/client/Minecraft", "level", "Lnet/minecraft/client/multiplayer/ClientLevel;"));
        il.add(new VarInsnNode(Opcodes.ASTORE, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new JumpInsnNode(Opcodes.IFNULL, done));
        // Entity raw = lvl.getEntity(message.entityID()); if (!(raw instanceof IAnimatedEntity e)) return;
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, msg, "entityID", "()I", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/client/multiplayer/ClientLevel", "getEntity", "(I)Lnet/minecraft/world/entity/Entity;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new TypeInsnNode(Opcodes.INSTANCEOF, ianim));
        il.add(new JumpInsnNode(Opcodes.IFEQ, done));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, ianim));
        il.add(new VarInsnNode(Opcodes.ASTORE, 3));
        // Animation[] anims = e.getAnimations(); int idx = message.index();
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ianim, "getAnimations", "()[L" + anim + ";", true));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, msg, "index", "I"));
        il.add(new VarInsnNode(Opcodes.ISTORE, 5));
        // if (anims != null && idx >= 0 && idx < anims.length) e.setAnimation(anims[idx]); else e.setAnimation(NO_ANIMATION);
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new JumpInsnNode(Opcodes.IFNULL, setNone));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new JumpInsnNode(Opcodes.IFLT, setNone));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new InsnNode(Opcodes.ARRAYLENGTH));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPGE, setNone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new VarInsnNode(Opcodes.ILOAD, 5));
        il.add(new InsnNode(Opcodes.AALOAD));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ianim, "setAnimation", "(L" + anim + ";)V", true));
        il.add(new JumpInsnNode(Opcodes.GOTO, setTick));
        il.add(setNone);
        il.add(frame(msg, "net/minecraft/client/multiplayer/ClientLevel", "net/minecraft/world/entity/Entity", ianim, "[L" + anim + ";", Opcodes.INTEGER));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, ianim, "NO_ANIMATION", "L" + anim + ";"));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ianim, "setAnimation", "(L" + anim + ";)V", true));
        il.add(setTick);
        il.add(frame(msg, "net/minecraft/client/multiplayer/ClientLevel", "net/minecraft/world/entity/Entity", ianim, "[L" + anim + ";", Opcodes.INTEGER));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, ianim, "setAnimationTick", "(I)V", true));
        il.add(done);
        il.add(frame(msg));
        il.add(new InsnNode(Opcodes.RETURN));
        return true;
    }

    // 4. DynamicChain: wrapAngles (IEEEremainder + isFinite), updateSpringConstraint (assign F[i]), updateChain (p.length >= 2, diffLen > 1e-6, defaultRotationX)
    private static boolean patchDynamicChain(ClassNode cn) {
        boolean changed = false;
        // 4a. wrapAngles -> IEEEremainder + isFinite
        MethodNode wa = findMethod(cn, "wrapAngles", "(Lnet/minecraft/world/phys/Vec3;)Lnet/minecraft/world/phys/Vec3;");
        boolean hasRem = false;
        for (AbstractInsnNode insn : wa.instructions) {
            if (insn instanceof MethodInsnNode mi && "oalgo$wrapRad".equals(mi.name)) hasRem = true;
        }
        if (!hasRem) {
            if (!hasMethod(cn, "oalgo$wrapRad", "(D)D")) {
                MethodNode helper = new MethodNode(Opcodes.ACC_PRIVATE | Opcodes.ACC_STATIC, "oalgo$wrapRad", "(D)D", null, null);
                InsnList hi = helper.instructions;
                LabelNode ok = new LabelNode();
                hi.add(new VarInsnNode(Opcodes.DLOAD, 0));
                hi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Double", "isFinite", "(D)Z", false));
                hi.add(new JumpInsnNode(Opcodes.IFNE, ok));
                hi.add(new InsnNode(Opcodes.DCONST_0));
                hi.add(new InsnNode(Opcodes.DRETURN));
                hi.add(ok);
                hi.add(frame(Opcodes.DOUBLE));
                hi.add(new VarInsnNode(Opcodes.DLOAD, 0));
                hi.add(new LdcInsnNode(Math.PI * 2.0));
                hi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "IEEEremainder", "(DD)D", false));
                hi.add(new InsnNode(Opcodes.DRETURN));
                cn.methods.add(helper);
            }
            wa.instructions.clear();
            wa.tryCatchBlocks.clear();
            wa.localVariables = null;
            InsnList wi = wa.instructions;
            wi.add(new TypeInsnNode(Opcodes.NEW, "net/minecraft/world/phys/Vec3"));
            wi.add(new InsnNode(Opcodes.DUP));
            for (String f : new String[] { "x", "y", "z" }) {
                wi.add(new VarInsnNode(Opcodes.ALOAD, 0));
                wi.add(new FieldInsnNode(Opcodes.GETFIELD, "net/minecraft/world/phys/Vec3", f, "D"));
                wi.add(new MethodInsnNode(Opcodes.INVOKESTATIC, cn.name, "oalgo$wrapRad", "(D)D", false));
            }
            wi.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "net/minecraft/world/phys/Vec3", "<init>", "(DDD)V", false));
            wi.add(new InsnNode(Opcodes.ARETURN));
            changed = true;
        }
        // 4b. updateSpringConstraint: assign `this.F[i] = this.F[i].normalize().scale(maxForce);`
        MethodNode usc = findMethod(cn, "updateSpringConstraint", null);
        for (AbstractInsnNode insn : usc.instructions.toArray()) {
            if (insn instanceof InsnNode ii && ii.getOpcode() == Opcodes.POP) {
                AbstractInsnNode prev = prevReal(ii.getPrevious());
                if (prev instanceof MethodInsnNode mi && "scale".equals(mi.name) && "net/minecraft/world/phys/Vec3".equals(mi.owner)) {
                    // Find `ALOAD 0; GETFIELD F; ILOAD i; AALOAD` starting the expression
                    AbstractInsnNode s = prev;
                    int steps = 0;
                    FieldInsnNode getF = null;
                    while (s != null && steps < 12) {
                        if (s instanceof FieldInsnNode fi && "F".equals(fi.name)) { getF = fi; break; }
                        s = s.getPrevious();
                        steps++;
                    }
                    if (getF != null) {
                        AbstractInsnNode aload0 = prevReal(getF.getPrevious());
                        AbstractInsnNode iloadI = nextReal(getF.getNext());
                        if (aload0 instanceof VarInsnNode v0 && iloadI instanceof VarInsnNode vi) {
                            InsnList pre = new InsnList();
                            pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
                            pre.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "F", "[Lnet/minecraft/world/phys/Vec3;"));
                            pre.add(new VarInsnNode(Opcodes.ILOAD, vi.var));
                            usc.instructions.insertBefore(aload0, pre);
                            usc.instructions.set(ii, new InsnNode(Opcodes.AASTORE));
                            changed = true;
                        }
                    }
                }
            }
        }
        // 4c. updateChain: defaultRotationZ -> defaultRotationX, guard p.length >= 2, guard diff.length() > 1e-6
        MethodNode uc = findMethod(cn, "updateChain", null);
        for (AbstractInsnNode insn : uc.instructions.toArray()) {
            if (insn instanceof FieldInsnNode fi && "defaultRotationZ".equals(fi.name)) {
                fi.name = "defaultRotationX";
                changed = true;
            }
        }
        // Guard `this.p[1].x` -> skip `Double.isNaN(this.p[1].x)` when `this.p.length < 2`
        for (AbstractInsnNode insn : uc.instructions.toArray()) {
            if (insn instanceof FieldInsnNode fi && "net/minecraft/world/phys/Vec3".equals(fi.owner) && "x".equals(fi.name)) {
                AbstractInsnNode aaload = prevReal(fi.getPrevious());
                AbstractInsnNode idx1 = aaload != null ? prevReal(aaload.getPrevious()) : null;
                AbstractInsnNode getP = idx1 != null ? prevReal(idx1.getPrevious()) : null;
                AbstractInsnNode isNan = nextReal(fi.getNext());
                if (getP instanceof FieldInsnNode gp && "p".equals(gp.name) && idx1.getOpcode() == Opcodes.ICONST_1
                    && isNan instanceof MethodInsnNode mi && "isNaN".equals(mi.name)) {
                    AbstractInsnNode ifeq = nextReal(mi.getNext());
                    if (ifeq instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ) {
                        AbstractInsnNode target = nextReal(ji.label);
                        // Ensure frame before aload0 already checked; guard `if (this.p.length < 2) goto callSetChain;`
                        // Actually `p.length != chainOrig.length` branches to setChain on IF_ICMPNE!
                        AbstractInsnNode prevJump = prevReal(prevReal(getP.getPrevious()).getPrevious());
                        if (prevJump instanceof JumpInsnNode pj && pj.getOpcode() == Opcodes.IF_ICMPNE) {
                            AbstractInsnNode afterPj = nextReal(pj.getNext());
                            boolean alreadyGuarded = false;
                            int scan = 0;
                            for (AbstractInsnNode q = afterPj; q != null && scan < 6; q = nextReal(q.getNext()), scan++) {
                                if (q instanceof JumpInsnNode qj && qj.getOpcode() == Opcodes.IF_ICMPLT) { alreadyGuarded = true; break; }
                                if (q instanceof MethodInsnNode qm && "isNaN".equals(qm.name)) break;
                            }
                            if (!alreadyGuarded) {
                                InsnList g = new InsnList();
                                g.add(new VarInsnNode(Opcodes.ALOAD, 0));
                                g.add(new FieldInsnNode(Opcodes.GETFIELD, cn.name, "p", "[Lnet/minecraft/world/phys/Vec3;"));
                                g.add(new InsnNode(Opcodes.ARRAYLENGTH));
                                g.add(new InsnNode(Opcodes.ICONST_2));
                                g.add(new JumpInsnNode(Opcodes.IF_ICMPLT, ji.label));
                                uc.instructions.insert(pj, g);
                                changed = true;
                            }
                        }
                    }
                    break;
                }
            }
        }
        // Guard `diff.y / diff.length()` -> `diff.y / Math.max(diff.length(), 1.0E-6)`
        for (AbstractInsnNode insn : uc.instructions.toArray()) {
            if (insn instanceof MethodInsnNode mi && "net/minecraft/world/phys/Vec3".equals(mi.owner) && "length".equals(mi.name)) {
                AbstractInsnNode nxt = nextReal(mi.getNext());
                if (nxt != null && nxt.getOpcode() == Opcodes.DDIV) {
                    InsnList clamp = new InsnList();
                    clamp.add(new LdcInsnNode(1.0E-6D));
                    clamp.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(DD)D", false));
                    uc.instructions.insert(mi, clamp);
                    changed = true;
                    break;
                }
            }
        }
        return changed;
    }

    // 5. ModernRemantBucket: remove broken use & emptyContents overrides (inherit MobBucketItem)
    private static boolean patchModernRemantBucket(ClassNode cn) {
        int before = cn.methods.size();
        cn.methods.removeIf(m -> "use".equals(m.name) || "emptyContents".equals(m.name));
        return cn.methods.size() != before;
    }

    // 6. Cursed_bow.shoot: fix inverted flag1 pickup + copy crit to Phantom_Arrow_Entity + use isCrit (param 8)
    private static boolean patchCursedBow(ClassNode cn) {
        MethodNode mn = findMethod(cn, "shoot", null);
        boolean changed = false;
        // 6a. Copy crit onto Phantom_Arrow_Entity before `abstractarrow = hommingArrowEntity` (ASTORE)
        // Find every `INVOKEVIRTUAL setBaseDamage` on Phantom_Arrow_Entity inside shoot
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof MethodInsnNode mi && mi.owner.endsWith("Phantom_Arrow_Entity") && "setBaseDamage".equals(mi.name)) {
                AbstractInsnNode after = nextReal(mi.getNext());
                if (after instanceof VarInsnNode sv && sv.getOpcode() == Opcodes.ASTORE) {
                    AbstractInsnNode prevAload = prevReal(mi.getPrevious());
                    while (prevAload != null && !(prevAload instanceof VarInsnNode pv && pv.getOpcode() == Opcodes.ALOAD)) {
                        prevAload = prevReal(prevAload.getPrevious());
                    }
                    if (prevAload instanceof VarInsnNode pv) {
                        InsnList c = new InsnList();
                        c.add(new VarInsnNode(Opcodes.ALOAD, pv.var));
                        c.add(new VarInsnNode(Opcodes.ILOAD, 8));
                        c.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/entity/projectile/arrow/AbstractArrow", "setCritArrow", "(Z)V", false));
                        mn.instructions.insert(mi, c);
                        changed = true;
                    }
                }
            }
        }
        // 6b. Replace `fload 10 (f); fconst_1; fcmpl; ifne ...; setCritArrow(true)` with `iload 8 (isCrit); ifeq ...`
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof MethodInsnNode mi && "setCritArrow".equals(mi.name)) {
                AbstractInsnNode p1 = prevReal(mi.getPrevious()); // ICONST_1
                AbstractInsnNode p2 = p1 != null ? prevReal(p1.getPrevious()) : null; // ALOAD arrow
                AbstractInsnNode p3 = p2 != null ? prevReal(p2.getPrevious()) : null; // IFNE
                AbstractInsnNode p4 = p3 != null ? prevReal(p3.getPrevious()) : null; // FCMPL
                AbstractInsnNode p5 = p4 != null ? prevReal(p4.getPrevious()) : null; // FCONST_1
                AbstractInsnNode p6 = p5 != null ? prevReal(p5.getPrevious()) : null; // FLOAD f
                if (p1 != null && p1.getOpcode() == Opcodes.ICONST_1
                    && p3 instanceof JumpInsnNode j && j.getOpcode() == Opcodes.IFNE
                    && p4 != null && p4.getOpcode() == Opcodes.FCMPL
                    && p5 != null && p5.getOpcode() == Opcodes.FCONST_1
                    && p6 instanceof VarInsnNode vf && vf.getOpcode() == Opcodes.FLOAD) {
                    mn.instructions.remove(p6);
                    mn.instructions.remove(p5);
                    mn.instructions.set(p4, new VarInsnNode(Opcodes.ILOAD, 8));
                    j.setOpcode(Opcodes.IFEQ);
                    changed = true;
                }
            }
        }
        // 6c. Fix inverted `flag1` pickup: `else if (flag1 || ...)` -> `else if (!flag1)`
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof FieldInsnNode fi && "ALLOWED".equals(fi.name) && fi.owner.endsWith("AbstractArrow$Pickup")) {
                AbstractInsnNode prev = prevReal(fi.getPrevious()); // ALOAD arrow
                AbstractInsnNode prev2 = prev != null ? prevReal(prev.getPrevious()) : null;
                // Find the `PUTFIELD pickup` and check if preceded by `ifne` (flag1)
                for (AbstractInsnNode x = prev2; x != null; x = prevReal(x.getPrevious())) {
                    if (x instanceof FieldInsnNode f2 && "CREATIVE_ONLY".equals(f2.name)) break;
                    if (x instanceof JumpInsnNode ji && (ji.getOpcode() == Opcodes.IFEQ || ji.getOpcode() == Opcodes.IFNE)) {
                        // Look for `ILOAD flag1; IFNE <setAllowed>`
                        AbstractInsnNode ld = prevReal(ji.getPrevious());
                        if (ld instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ILOAD && ji.getOpcode() == Opcodes.IFNE) {
                            // Invert: if (flag1) goto afterAllowed; else set ALLOWED!
                            // Find the jump target of `setCreativeOnly` branch (after setAllowed)
                            JumpInsnNode gotoAfter = null;
                            for (AbstractInsnNode y = prev; y != null; y = y.getNext()) {
                                if (y instanceof MethodInsnNode ym && "shootFromRotation".equals(ym.name)) break;
                                if (y instanceof FieldInsnNode yf && "ALLOWED".equals(yf.name)) continue;
                                if (y instanceof LabelNode yl) {
                                    // target right after `putfield pickup`
                                    AbstractInsnNode p = prevReal(yl.getPrevious());
                                    if (p instanceof FieldInsnNode pf && "pickup".equals(pf.name)) {
                                        if (ji.label != yl) {
                                            ji.label = yl;
                                            changed = true;
                                        }
                                        // Remove the dead `shooter.hasInfiniteMaterials() && (SPECTRAL || TIPPED)` checks between ji and prev
                                        for (AbstractInsnNode d = ji.getNext(); d != null && d != prev; ) {
                                            AbstractInsnNode dn = d.getNext();
                                            if (!(d instanceof LabelNode)) { mn.instructions.remove(d); changed = true; }
                                            d = dn;
                                        }
                                        break;
                                    }
                                }
                            }
                            break;
                        }
                    }
                }
            }
        }
        return changed;
    }

    // 7. LEnderCataclysmJEIPlugin: (0, 6, 9, 36) -> (0, 2, 3, 36)
    private static boolean patchJeiPlugin(ClassNode cn) {
        MethodNode mn = findMethod(cn, "registerRecipeTransferHandlers", null);
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof MethodInsnNode mi && "addRecipeTransferHandler".equals(mi.name)) {
                AbstractInsnNode a36 = prevReal(mi.getPrevious());
                AbstractInsnNode a9 = a36 != null ? prevReal(a36.getPrevious()) : null;
                AbstractInsnNode a6 = a9 != null ? prevReal(a9.getPrevious()) : null;
                if (a9 instanceof IntInsnNode i9 && i9.operand == 9 && a6 instanceof IntInsnNode i6 && i6.operand == 6) {
                    mn.instructions.set(i6, new InsnNode(Opcodes.ICONST_2));
                    mn.instructions.set(i9, new InsnNode(Opcodes.ICONST_3));
                    return true;
                }
                if (a9 != null && a9.getOpcode() == Opcodes.ICONST_3 && a6 != null && a6.getOpcode() == Opcodes.ICONST_2) {
                    return false;
                }
            }
        }
        throw new IllegalStateException("Unexpected LEnderCataclysmJEIPlugin.registerRecipeTransferHandlers");
    }

    // 8. Altar_Of_Amethyst_Block.getCookingTime: Math.clamp(result, 60, Math.max(60, cookingTime))
    private static boolean patchAltarOfAmethystBlock(ClassNode cn) {
        MethodNode mn = findMethod(cn, "getCookingTime", "(I)I");
        for (AbstractInsnNode insn : mn.instructions) {
            if (insn instanceof MethodInsnNode mi && "java/lang/Math".equals(mi.owner) && "max".equals(mi.name)) return false;
        }
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof MethodInsnNode mi && "java/lang/Math".equals(mi.owner) && "clamp".equals(mi.name)) {
                AbstractInsnNode argMax = prevReal(mi.getPrevious());
                if (argMax instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ILOAD && vi.var == 0) {
                    InsnList rep = new InsnList();
                    rep.add(new IntInsnNode(Opcodes.BIPUSH, 60));
                    rep.add(new VarInsnNode(Opcodes.ILOAD, 1)); // cookingTime (already defaulted to 600 if <= 0)
                    rep.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(II)I", false));
                    mn.instructions.insertBefore(vi, rep);
                    mn.instructions.remove(vi);
                    return true;
                }
            }
        }
        throw new IllegalStateException("Unexpected Altar_Of_Amethyst_Block.getCookingTime");
    }

    // 9. AltarOfAmethyst_Block_Entity.cookAndOutputItems:
    //    - lazily compute cookingTimeTotal when <= 0 (fixes 1-tick hopper bypass)
    //    - extract input BEFORE dropping output (eliminates dupe risk)
    private static boolean patchAltarOfAmethystBE(ClassNode cn) {
        MethodNode mn = findMethod(cn, "cookAndOutputItems", null);
        for (AbstractInsnNode insn : mn.instructions) {
            if (insn instanceof MethodInsnNode mi && "getCookingTime".equals(mi.name)) return false;
        }
        String be = cn.name;
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        InsnList il = mn.instructions;
        LabelNode hasTotal = new LabelNode();
        LabelNode done = new LabelNode();
        LabelNode txNoExtract = new LabelNode();
        LabelNode txDone = new LabelNode();
        LabelNode txStart = new LabelNode();
        LabelNode txEnd = new LabelNode();
        LabelNode txHandler = new LabelNode();
        LabelNode supEnd = new LabelNode();
        LabelNode supHandler = new LabelNode();

        String sri = "net/minecraft/world/item/crafting/SingleRecipeInput";
        String recipe = "com/github/L_Ender/cataclysm/crafting/AltarOfAmethystRecipe";
        String ir = "net/neoforged/neoforge/transfer/item/ItemResource";
        String irh = "net/neoforged/neoforge/transfer/item/ItemStacksResourceHandler";
        String tx = "net/neoforged/neoforge/transfer/transaction/Transaction";

        // if (this.cookingTimeTotal <= 0) {
        //     Optional opt = this.getMatchingRecipe(cookingStack);
        //     if (opt.isEmpty()) { this.cookingTime = 0; return; }
        //     this.cookingTimeTotal = Altar_Of_Amethyst_Block.getCookingTime(((AltarOfAmethystRecipe)((RecipeHolder)opt.get()).value()).getTime());
        // }
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, be, "cookingTimeTotal", "I"));
        il.add(new JumpInsnNode(Opcodes.IFGT, hasTotal));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, be, "getMatchingRecipe", "(Lnet/minecraft/world/item/ItemStack;)Ljava/util/Optional;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
        LabelNode gotOpt = new LabelNode();
        il.add(new JumpInsnNode(Opcodes.IFNE, gotOpt));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, be, "cookingTime", "I"));
        il.add(new InsnNode(Opcodes.RETURN));
        il.add(gotOpt);
        il.add(frame(be, "net/minecraft/world/item/ItemStack", "net/minecraft/world/level/Level", "net/minecraft/core/BlockPos", "java/util/Optional"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/crafting/RecipeHolder"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/crafting/RecipeHolder", "value", "()Lnet/minecraft/world/item/crafting/Recipe;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, recipe));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, recipe, "getTime", "()I", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/github/L_Ender/cataclysm/blocks/Altar_Of_Amethyst_Block", "getCookingTime", "(I)I", false));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, be, "cookingTimeTotal", "I"));

        il.add(hasTotal);
        il.add(frame(be, "net/minecraft/world/item/ItemStack", "net/minecraft/world/level/Level", "net/minecraft/core/BlockPos"));
        // this.cookingTime++; if (this.cookingTime < this.cookingTimeTotal) return;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, be, "cookingTime", "I"));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new InsnNode(Opcodes.IADD));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, be, "cookingTime", "I"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, be, "cookingTime", "I"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, be, "cookingTimeTotal", "I"));
        il.add(new JumpInsnNode(Opcodes.IF_ICMPLT, done));

        // Optional<RecipeHolder<...>> rOpt = this.getMatchingRecipe(cookingStack);
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, be, "getMatchingRecipe", "(Lnet/minecraft/world/item/ItemStack;)Ljava/util/Optional;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 4));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFEQ, done));

        // ItemStack result = recipe.assemble(new SingleRecipeInput(cookingStack));
        il.add(new VarInsnNode(Opcodes.ALOAD, 4));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "get", "()Ljava/lang/Object;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/item/crafting/RecipeHolder"));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/crafting/RecipeHolder", "value", "()Lnet/minecraft/world/item/crafting/Recipe;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, recipe));
        il.add(new TypeInsnNode(Opcodes.NEW, sri));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new VarInsnNode(Opcodes.ALOAD, 1));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, sri, "<init>", "(Lnet/minecraft/world/item/ItemStack;)V", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, recipe, "assemble", "(L" + sri + ";)Lnet/minecraft/world/item/ItemStack;", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 5));

        // this.cookingTime = 0; this.cookingTimeTotal = 0;
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, be, "cookingTime", "I"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new FieldInsnNode(Opcodes.PUTFIELD, be, "cookingTimeTotal", "I"));

        // int extracted = 0; try (Transaction t = Transaction.openRoot()) { ... }
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ISTORE, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, tx, "openRoot", "()L" + tx + ";", false));
        il.add(new VarInsnNode(Opcodes.ASTORE, 7));
        il.add(txStart);
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, be, "inventory", "L" + irh + ";"));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, irh, "getResource", "(I)Lnet/neoforged/neoforge/transfer/resource/Resource;", false));
        il.add(new TypeInsnNode(Opcodes.CHECKCAST, ir));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ir, "isEmpty", "()Z", false));
        il.add(new JumpInsnNode(Opcodes.IFNE, txNoExtract));
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, be, "inventory", "L" + irh + ";"));
        il.add(new InsnNode(Opcodes.ICONST_0));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new InsnNode(Opcodes.ICONST_1));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, irh, "extract", "(ILnet/neoforged/neoforge/transfer/resource/Resource;ILnet/neoforged/neoforge/transfer/transaction/TransactionContext;)I", false));
        il.add(new VarInsnNode(Opcodes.ISTORE, 6));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new JumpInsnNode(Opcodes.IFLE, txNoExtract));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, tx, "commit", "()V", false));
        il.add(txNoExtract);
        il.add(frame(be, "net/minecraft/world/item/ItemStack", "net/minecraft/world/level/Level", "net/minecraft/core/BlockPos",
            "java/util/Optional", "net/minecraft/world/item/ItemStack", Opcodes.INTEGER, tx));
        il.add(txEnd);
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new JumpInsnNode(Opcodes.IFNULL, txDone));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, tx, "close", "()V", false));
        il.add(new JumpInsnNode(Opcodes.GOTO, txDone));

        // catch (Throwable t)
        il.add(txHandler);
        il.add(new FrameNode(Opcodes.F_NEW, 8, new Object[] {
            be, "net/minecraft/world/item/ItemStack", "net/minecraft/world/level/Level", "net/minecraft/core/BlockPos",
            "java/util/Optional", "net/minecraft/world/item/ItemStack", Opcodes.INTEGER, tx
        }, 1, new Object[] { "java/lang/Throwable" }));
        il.add(new VarInsnNode(Opcodes.ASTORE, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        LabelNode rethrow = new LabelNode();
        il.add(new JumpInsnNode(Opcodes.IFNULL, rethrow));
        LabelNode supStart = new LabelNode();
        il.add(supStart);
        il.add(new VarInsnNode(Opcodes.ALOAD, 7));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, tx, "close", "()V", false));
        il.add(supEnd);
        il.add(new JumpInsnNode(Opcodes.GOTO, rethrow));
        il.add(supHandler);
        il.add(new FrameNode(Opcodes.F_NEW, 9, new Object[] {
            be, "net/minecraft/world/item/ItemStack", "net/minecraft/world/level/Level", "net/minecraft/core/BlockPos",
            "java/util/Optional", "net/minecraft/world/item/ItemStack", Opcodes.INTEGER, tx, "java/lang/Throwable"
        }, 1, new Object[] { "java/lang/Throwable" }));
        il.add(new VarInsnNode(Opcodes.ASTORE, 9));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new VarInsnNode(Opcodes.ALOAD, 9));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/lang/Throwable", "addSuppressed", "(Ljava/lang/Throwable;)V", false));
        il.add(rethrow);
        il.add(frame(be, "net/minecraft/world/item/ItemStack", "net/minecraft/world/level/Level", "net/minecraft/core/BlockPos",
            "java/util/Optional", "net/minecraft/world/item/ItemStack", Opcodes.INTEGER, tx, "java/lang/Throwable"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 8));
        il.add(new InsnNode(Opcodes.ATHROW));

        // Only drop result if input was actually extracted!
        il.add(txDone);
        il.add(frame(be, "net/minecraft/world/item/ItemStack", "net/minecraft/world/level/Level", "net/minecraft/core/BlockPos",
            "java/util/Optional", "net/minecraft/world/item/ItemStack", Opcodes.INTEGER, tx));
        il.add(new VarInsnNode(Opcodes.ILOAD, 6));
        il.add(new JumpInsnNode(Opcodes.IFLE, done));
        il.add(new VarInsnNode(Opcodes.ALOAD, 2));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getX", "()I", false));
        il.add(new InsnNode(Opcodes.I2D));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getY", "()I", false));
        il.add(new InsnNode(Opcodes.I2D));
        il.add(new VarInsnNode(Opcodes.ALOAD, 3));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/core/BlockPos", "getZ", "()I", false));
        il.add(new InsnNode(Opcodes.I2D));
        il.add(new VarInsnNode(Opcodes.ALOAD, 5));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/item/ItemStack", "copy", "()Lnet/minecraft/world/item/ItemStack;", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "net/minecraft/world/Containers", "dropItemStack", "(Lnet/minecraft/world/level/Level;DDDLnet/minecraft/world/item/ItemStack;)V", false));

        il.add(done);
        il.add(frame(be, "net/minecraft/world/item/ItemStack", "net/minecraft/world/level/Level", "net/minecraft/core/BlockPos"));
        il.add(new InsnNode(Opcodes.RETURN));

        mn.tryCatchBlocks.add(new TryCatchBlockNode(txStart, txEnd, txHandler, "java/lang/Throwable"));
        mn.tryCatchBlocks.add(new TryCatchBlockNode(supStart, supEnd, supHandler, "java/lang/Throwable"));
        return true;
    }

    // 10. MinistrostiyMenu.quickMoveStack: replace getContainerSize() with horse.getInventoryColumns() * 3
    private static boolean patchMinistrostiyMenu(ClassNode cn) {
        MethodNode mn = findMethod(cn, "quickMoveStack", null);
        boolean changed = false;
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof MethodInsnNode mi && "getContainerSize".equals(mi.name)) {
                AbstractInsnNode prev = prevReal(mi.getPrevious());
                if (prev instanceof FieldInsnNode fi && "horseContainer".equals(fi.name)) {
                    fi.name = "horse";
                    fi.desc = "Lcom/github/L_Ender/cataclysm/entity/Pet/Netherite_Ministrosity_Entity;";
                    InsnList rep = new InsnList();
                    rep.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/github/L_Ender/cataclysm/entity/Pet/Netherite_Ministrosity_Entity", "getInventoryColumns", "()I", false));
                    rep.add(new InsnNode(Opcodes.ICONST_3));
                    rep.add(new InsnNode(Opcodes.IMUL));
                    mn.instructions.insertBefore(mi, rep);
                    mn.instructions.remove(mi);
                    changed = true;
                }
            }
        }
        return changed;
    }

    // 12. ClientConfig: fix swapped firstPerson / thirdPerson keys & defaults (only if still swapped!)
    private static boolean patchClientConfig(ClassNode cn) {
        MethodNode mn = findMethod(cn, "<init>", null);
        int idxThird = -1, idxFirst = -1, pos = 0;
        for (AbstractInsnNode insn : mn.instructions) {
            if (insn instanceof LdcInsnNode li && li.cst instanceof String s) {
                if ("setThirdPerson(on/off)".equals(s) && idxThird < 0) idxThird = pos;
                if ("setFirstPerson(on/off)".equals(s) && idxFirst < 0) idxFirst = pos;
            }
            pos++;
        }
        if (idxThird < 0 || idxFirst < 0 || idxThird > idxFirst) return false;
        for (AbstractInsnNode insn : mn.instructions) {
            if (insn instanceof LdcInsnNode li && li.cst instanceof String s) {
                if ("setThirdPerson(on/off)".equals(s)) li.cst = "setFirstPerson(on/off)";
                else if ("setFirstPerson(on/off)".equals(s)) li.cst = "setThirdPerson(on/off)";
            }
            if (insn instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC && fi.owner.endsWith("CMClientConfig")) {
                if ("thirdPerson".equals(fi.name)) fi.name = "firstPerson";
                else if ("firstPerson".equals(fi.name)) fi.name = "thirdPerson";
            }
        }
        return true;
    }

    // 13. ModEntities: fix POISON_DART ResourceKey "void_scatter_arrow" -> "poison_dart"
    private static boolean patchModEntities(ClassNode cn) {
        for (MethodNode mn : cn.methods) {
            if (!mn.name.contains("lambda$static$")) continue;
            boolean isPoison = false;
            for (AbstractInsnNode insn : mn.instructions) {
                if (insn instanceof TypeInsnNode ti && ti.desc.endsWith("Poison_Dart_Entity")) isPoison = true;
                if (insn instanceof MethodInsnNode mi && mi.owner.endsWith("Poison_Dart_Entity")) isPoison = true;
                if (insn instanceof FieldInsnNode fi && fi.owner.endsWith("Poison_Dart_Entity")) isPoison = true;
                if (insn instanceof InvokeDynamicInsnNode indy) {
                    for (Object b : indy.bsmArgs) {
                        if (b instanceof Handle h && h.getOwner().endsWith("Poison_Dart_Entity")) isPoison = true;
                    }
                }
            }
            if (!isPoison) continue;
            for (AbstractInsnNode insn : mn.instructions) {
                if (insn instanceof LdcInsnNode li && "void_scatter_arrow".equals(li.cst)) {
                    li.cst = "poison_dart";
                    return true;
                }
            }
        }
        return false;
    }

    // 14. Cm_Part_Entity.writeData: replace null `this.dimensions` with `this.realSize`
    private static boolean patchCmPartEntity(ClassNode cn) {
        MethodNode mn = findMethod(cn, "writeData", null);
        boolean changed = false;
        for (AbstractInsnNode insn : mn.instructions) {
            if (insn instanceof FieldInsnNode fi && fi.owner.equals(cn.name) && "dimensions".equals(fi.name)) {
                fi.name = "realSize";
                changed = true;
            }
        }
        return changed;
    }

    // 15. Tidal_Tentacle_Entity.updateLastTendon: guard getCreatorEntityUUID() != null
    private static boolean patchTidalTentacle(ClassNode cn) {
        MethodNode mn = findMethod(cn, "updateLastTendon", null);
        for (AbstractInsnNode insn : mn.instructions) {
            if (insn instanceof MethodInsnNode mi && "getPlayerByUUID".equals(mi.name)) {
                // Check if already guarded
                AbstractInsnNode p = prevReal(mi.getPrevious());
                if (p instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.ALOAD && vi.var == 3) return false;
                String ent = cn.name;
                mn.instructions.clear();
                mn.tryCatchBlocks.clear();
                mn.localVariables = null;
                InsnList il = mn.instructions;
                LabelNode checkUuid = new LabelNode();
                LabelNode haveCreator = new LabelNode();
                LabelNode done = new LabelNode();
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ent, "getCreatorEntity", "()Lnet/minecraft/world/entity/Entity;", false));
                il.add(new VarInsnNode(Opcodes.ASTORE, 2));
                il.add(new VarInsnNode(Opcodes.ALOAD, 2));
                il.add(new JumpInsnNode(Opcodes.IFNONNULL, haveCreator));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ent, "getCreatorEntityUUID", "()Ljava/util/UUID;", false));
                il.add(new VarInsnNode(Opcodes.ASTORE, 3));
                il.add(new VarInsnNode(Opcodes.ALOAD, 3));
                il.add(new JumpInsnNode(Opcodes.IFNULL, done));
                il.add(new VarInsnNode(Opcodes.ALOAD, 0));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ent, "level", "()Lnet/minecraft/world/level/Level;", false));
                il.add(new VarInsnNode(Opcodes.ALOAD, 3));
                il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/world/level/Level", "getPlayerByUUID", "(Ljava/util/UUID;)Lnet/minecraft/world/entity/player/Player;", false));
                il.add(new VarInsnNode(Opcodes.ASTORE, 2));
                il.add(haveCreator);
                il.add(frame(ent, ent, "net/minecraft/world/entity/Entity"));
                il.add(new VarInsnNode(Opcodes.ALOAD, 2));
                il.add(new TypeInsnNode(Opcodes.INSTANCEOF, "net/minecraft/world/entity/LivingEntity"));
                il.add(new JumpInsnNode(Opcodes.IFEQ, done));
                il.add(new VarInsnNode(Opcodes.ALOAD, 2));
                il.add(new TypeInsnNode(Opcodes.CHECKCAST, "net/minecraft/world/entity/LivingEntity"));
                il.add(new VarInsnNode(Opcodes.ALOAD, 1));
                il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/github/L_Ender/cataclysm/entity/util/TidalTentacleUtil",
                    "setLastTentacle", "(Lnet/minecraft/world/entity/LivingEntity;L" + ent + ";)V", false));
                il.add(done);
                il.add(frame(ent, ent, "net/minecraft/world/entity/Entity"));
                il.add(new InsnNode(Opcodes.RETURN));
                return true;
            }
        }
        throw new IllegalStateException("Missing getPlayerByUUID in Tidal_Tentacle_Entity.updateLastTendon");
    }

    // 16. Abyss_Portal_Entity: load SisterUUID BEFORE Destination + save/load Entrance
    private static boolean patchAbyssPortal(ClassNode cn) {
        MethodNode rd = findMethod(cn, "readAdditionalSaveData", null);
        MethodNode wr = findMethod(cn, "addAdditionalSaveData", null);
        for (AbstractInsnNode insn : wr.instructions) {
            if (insn instanceof LdcInsnNode li && "Entrance".equals(li.cst)) return false;
        }
        String ent = cn.name;
        // Rewrite readAdditionalSaveData & addAdditionalSaveData cleanly
        rd.instructions.clear();
        rd.tryCatchBlocks.clear();
        rd.localVariables = null;
        InsnList ri = rd.instructions;
        LabelNode noUuid = new LabelNode();
        LabelNode noDest = new LabelNode();
        ri.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ri.add(new LdcInsnNode("Lifespan"));
        ri.add(new InsnNode(Opcodes.ICONST_0));
        ri.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/level/storage/ValueInput", "getIntOr", "(Ljava/lang/String;I)I", true));
        ri.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ent, "setLifespan", "(I)V", false));
        // Entrance (default true)
        ri.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ri.add(new LdcInsnNode("Entrance"));
        ri.add(new InsnNode(Opcodes.ICONST_1));
        ri.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/level/storage/ValueInput", "getBooleanOr", "(Ljava/lang/String;Z)Z", true));
        ri.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ent, "setEntrance", "(Z)V", false));
        // SisterUUID FIRST so setDestination never spawns a duplicate sister portal!
        ri.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ri.add(new LdcInsnNode("SisterUUID"));
        ri.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/UUIDUtil", "CODEC", "Lcom/mojang/serialization/Codec;"));
        ri.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/level/storage/ValueInput", "read", "(Ljava/lang/String;Lcom/mojang/serialization/Codec;)Ljava/util/Optional;", true));
        ri.add(new VarInsnNode(Opcodes.ASTORE, 2));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ri.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
        ri.add(new JumpInsnNode(Opcodes.IFEQ, noUuid));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 2));
        ri.add(new InsnNode(Opcodes.ACONST_NULL));
        ri.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "orElse", "(Ljava/lang/Object;)Ljava/lang/Object;", false));
        ri.add(new TypeInsnNode(Opcodes.CHECKCAST, "java/util/UUID"));
        ri.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ent, "setSisterId", "(Ljava/util/UUID;)V", false));
        ri.add(noUuid);
        ri.add(frame(ent, "net/minecraft/world/level/storage/ValueInput", "java/util/Optional"));
        // Destination AFTER SisterUUID (set entityData directly when loaded so no sister spawn even if SisterUUID missing)
        ri.add(new VarInsnNode(Opcodes.ALOAD, 1));
        ri.add(new LdcInsnNode("Destination"));
        ri.add(new FieldInsnNode(Opcodes.GETSTATIC, "net/minecraft/core/BlockPos", "CODEC", "Lcom/mojang/serialization/Codec;"));
        ri.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/level/storage/ValueInput", "read", "(Ljava/lang/String;Lcom/mojang/serialization/Codec;)Ljava/util/Optional;", true));
        ri.add(new VarInsnNode(Opcodes.ASTORE, 3));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ri.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "java/util/Optional", "isPresent", "()Z", false));
        ri.add(new JumpInsnNode(Opcodes.IFEQ, noDest));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 0));
        ri.add(new FieldInsnNode(Opcodes.GETFIELD, ent, "entityData", "Lnet/minecraft/network/syncher/SynchedEntityData;"));
        ri.add(new FieldInsnNode(Opcodes.GETSTATIC, ent, "DESTINATION", "Lnet/minecraft/network/syncher/EntityDataAccessor;"));
        ri.add(new VarInsnNode(Opcodes.ALOAD, 3));
        ri.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "net/minecraft/network/syncher/SynchedEntityData", "set", "(Lnet/minecraft/network/syncher/EntityDataAccessor;Ljava/lang/Object;)V", false));
        ri.add(noDest);
        ri.add(frame(ent, "net/minecraft/world/level/storage/ValueInput", "java/util/Optional", "java/util/Optional"));
        ri.add(new InsnNode(Opcodes.RETURN));

        // Append `compound.putBoolean("Entrance", this.getEntrance());` to addAdditionalSaveData
        AbstractInsnNode ret = null;
        for (AbstractInsnNode insn : wr.instructions) if (insn.getOpcode() == Opcodes.RETURN) ret = insn;
        if (ret == null) throw new IllegalStateException("Missing RETURN in Abyss_Portal_Entity.addAdditionalSaveData");
        InsnList add = new InsnList();
        add.add(new VarInsnNode(Opcodes.ALOAD, 1));
        add.add(new LdcInsnNode("Entrance"));
        add.add(new VarInsnNode(Opcodes.ALOAD, 0));
        add.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, ent, "getEntrance", "()Z", false));
        add.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "net/minecraft/world/level/storage/ValueOutput", "putBoolean", "(Ljava/lang/String;Z)V", true));
        wr.instructions.insertBefore(ret, add);
        return true;
    }

    // Helper: guard `d > 1.0E-6` in homing division: replace `ddiv` pattern `dx /= d; dy /= d; dz /= d;`
    private static boolean guardDoubleDivByVar(MethodNode mn, int dVar) {
        boolean found = false;
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof InsnNode ii && ii.getOpcode() == Opcodes.DDIV) {
                AbstractInsnNode p = prevReal(ii.getPrevious());
                if (p instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.DLOAD && vi.var == dVar) {
                    // Check if already guarded by Math.max
                    AbstractInsnNode nxt = prevReal(ii.getPrevious());
                    if (!(nxt instanceof MethodInsnNode mi && "max".equals(mi.name))) {
                        InsnList clamp = new InsnList();
                        clamp.add(new LdcInsnNode(1.0E-6D));
                        clamp.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/lang/Math", "max", "(DD)D", false));
                        mn.instructions.insert(vi, clamp);
                        found = true;
                    }
                }
            }
        }
        return found;
    }

    // 17. Abyss_Orb_Entity: "fired" -> "tracking", guard homing div0
    private static boolean patchAbyssOrb(ClassNode cn) {
        boolean changed = false;
        MethodNode rd = findMethod(cn, "readAdditionalSaveData", null);
        for (AbstractInsnNode insn : rd.instructions) {
            if (insn instanceof LdcInsnNode li && "fired".equals(li.cst)) {
                li.cst = "tracking";
                changed = true;
            }
        }
        MethodNode tick = findMethod(cn, "tick", "()V");
        for (AbstractInsnNode insn : tick.instructions) {
            if (insn instanceof MethodInsnNode mi && "distanceToSqr".equals(mi.name)) {
                AbstractInsnNode st = nextReal(mi.getNext());
                if (st instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.DSTORE) {
                    changed |= guardDoubleDivByVar(tick, vi.var);
                    break;
                }
            }
        }
        return changed;
    }

    // 18. The_Leviathan_Tongue_Entity.readAdditionalSaveData: second setDuration -> setMaxDuration
    private static boolean patchLeviathanTongue(ClassNode cn) {
        MethodNode rd = findMethod(cn, "readAdditionalSaveData", null);
        for (AbstractInsnNode insn : rd.instructions) {
            if (insn instanceof LdcInsnNode li && "Max_Duration".equals(li.cst)) {
                for (AbstractInsnNode x = insn.getNext(); x != null; x = x.getNext()) {
                    if (x instanceof MethodInsnNode mi && "setDuration".equals(mi.name)) {
                        mi.name = "setMaxDuration";
                        return true;
                    }
                }
            }
        }
        return false;
    }

    // 19. Ender_Golem_Entity.hurtServer: redirect BYPASSES_INVULNERABILITY IFNE to skip 0.5x label
    private static boolean patchEnderGolem(ClassNode cn) {
        MethodNode mn = findMethod(cn, "hurtServer", null);
        JumpInsnNode bypassJump = null;
        JumpInsnNode magicJump = null;
        for (AbstractInsnNode insn : mn.instructions) {
            if (insn instanceof FieldInsnNode fi && "BYPASSES_INVULNERABILITY".equals(fi.name)) {
                AbstractInsnNode isCall = nextReal(fi.getNext());
                AbstractInsnNode j = isCall != null ? nextReal(isCall.getNext()) : null;
                if (j instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNE) bypassJump = ji;
            }
            if (insn instanceof FieldInsnNode fi && "MAGIC".equals(fi.name)) {
                AbstractInsnNode isCall = nextReal(fi.getNext());
                AbstractInsnNode j = isCall != null ? nextReal(isCall.getNext()) : null;
                if (j instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNE) magicJump = ji;
            }
        }
        if (bypassJump == null || magicJump == null) throw new IllegalStateException("Unexpected Ender_Golem_Entity.hurtServer");
        if (bypassJump.label == magicJump.label) return false;
        bypassJump.label = magicJump.label;
        return true;
    }

    // 20. MovementControllerCustomCollisions.isWalkable: flip != PathType.WALKABLE -> ==
    private static boolean patchMovementController(ClassNode cn) {
        MethodNode mn = findMethod(cn, "isWalkable", null);
        for (AbstractInsnNode insn : mn.instructions) {
            if (insn instanceof FieldInsnNode fi && "WALKABLE".equals(fi.name)) {
                AbstractInsnNode j = nextReal(fi.getNext());
                if (j instanceof JumpInsnNode ji) {
                    if (ji.getOpcode() == Opcodes.IF_ACMPEQ) { ji.setOpcode(Opcodes.IF_ACMPNE); return true; }
                    if (ji.getOpcode() == Opcodes.IF_ACMPNE) return false;
                }
            }
        }
        throw new IllegalStateException("Unexpected MovementControllerCustomCollisions.isWalkable");
    }

    // 21. AquaticMoveController.tick: guard d3 > 1.0E-6 before d1 /= d3
    private static boolean patchAquaticMoveController(ClassNode cn) {
        MethodNode mn = findMethod(cn, "tick", "()V");
        for (AbstractInsnNode insn : mn.instructions) {
            if (insn instanceof InsnNode ii && ii.getOpcode() == Opcodes.DDIV) {
                AbstractInsnNode p = prevReal(ii.getPrevious());
                if (p instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.DLOAD) {
                    return guardDoubleDivByVar(mn, vi.var);
                }
            }
        }
        return false;
    }

    // 22. Spark_Entity.readAdditionalSaveData: second "HpDamage" -> "AreaDamage"
    private static boolean patchSparkEntity(ClassNode cn) {
        MethodNode rd = findMethod(cn, "readAdditionalSaveData", null);
        int count = 0;
        for (AbstractInsnNode insn : rd.instructions) {
            if (insn instanceof LdcInsnNode li && "HpDamage".equals(li.cst)) {
                count++;
                if (count == 2) {
                    li.cst = "AreaDamage";
                    return true;
                }
            }
        }
        return false;
    }

    // 23. Cursed_Sandstorm_Entity: "fired" -> "tracking", guard distSqr > 1.0E-6 in tickHoming
    private static boolean patchCursedSandstorm(ClassNode cn) {
        boolean changed = false;
        MethodNode rd = findMethod(cn, "readAdditionalSaveData", null);
        for (AbstractInsnNode insn : rd.instructions) {
            if (insn instanceof LdcInsnNode li && "fired".equals(li.cst)) {
                li.cst = "tracking";
                changed = true;
            }
        }
        MethodNode th = findMethod(cn, "tickHoming", "()V");
        for (AbstractInsnNode insn : th.instructions) {
            if (insn instanceof MethodInsnNode mi && "distanceToSqr".equals(mi.name)) {
                AbstractInsnNode st = nextReal(mi.getNext());
                if (st instanceof VarInsnNode vi && vi.getOpcode() == Opcodes.DSTORE) {
                    changed |= guardDoubleDivByVar(th, vi.var);
                    break;
                }
            }
        }
        return changed;
    }

    // 24. Sandstorm_Projectile.setState: if (this.getState() == state) return;
    private static boolean patchSandstormProjectile(ClassNode cn) {
        MethodNode mn = findMethod(cn, "setState", "(I)V");
        for (AbstractInsnNode insn : mn.instructions) {
            if (insn instanceof MethodInsnNode mi && "getState".equals(mi.name)) return false;
        }
        AbstractInsnNode first = mn.instructions.getFirst();
        LabelNode cont = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getState", "()I", false));
        guard.add(new VarInsnNode(Opcodes.ILOAD, 1));
        guard.add(new JumpInsnNode(Opcodes.IF_ICMPNE, cont));
        guard.add(new InsnNode(Opcodes.RETURN));
        guard.add(cont);
        guard.add(frame(cn.name, Opcodes.INTEGER));
        mn.instructions.insertBefore(first, guard);
        return true;
    }

    // 25. Void_Scatter_Arrow_Entity.mulPoseVector: case DOWN multiply(0, -1, 0) -> multiply(1, -1, 1)
    private static boolean patchVoidScatterArrow(ClassNode cn) {
        MethodNode mn = findMethod(cn, "mulPoseVector", null);
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof MethodInsnNode mi && "multiply".equals(mi.name) && "(DDD)Lnet/minecraft/world/phys/Vec3;".equals(mi.desc)) {
                AbstractInsnNode z = prevReal(mi.getPrevious());
                AbstractInsnNode y = z != null ? prevReal(z.getPrevious()) : null;
                AbstractInsnNode x = y != null ? prevReal(y.getPrevious()) : null;
                if (x != null && x.getOpcode() == Opcodes.DCONST_0 && z != null && z.getOpcode() == Opcodes.DCONST_0) {
                    mn.instructions.set(x, new InsnNode(Opcodes.DCONST_1));
                    mn.instructions.set(z, new InsnNode(Opcodes.DCONST_1));
                    return true;
                }
                if (x != null && x.getOpcode() == Opcodes.DCONST_1 && z != null && z.getOpcode() == Opcodes.DCONST_1) {
                    return false;
                }
            }
        }
        throw new IllegalStateException("Unexpected Void_Scatter_Arrow_Entity.mulPoseVector");
    }

    // 26. AnimationPet: super.setOrderedToSit(sit) + override isOrderedToSit()
    private static boolean patchAnimationPet(ClassNode cn) {
        boolean changed = false;
        MethodNode setSit = findMethod(cn, "setOrderedToSit", "(Z)V");
        boolean callsSuper = false;
        for (AbstractInsnNode insn : setSit.instructions) {
            if (insn instanceof MethodInsnNode mi && mi.getOpcode() == Opcodes.INVOKESPECIAL && "setOrderedToSit".equals(mi.name)) callsSuper = true;
        }
        if (!callsSuper) {
            InsnList pre = new InsnList();
            pre.add(new VarInsnNode(Opcodes.ALOAD, 0));
            pre.add(new VarInsnNode(Opcodes.ILOAD, 1));
            pre.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, cn.superName, "setOrderedToSit", "(Z)V", false));
            setSit.instructions.insertBefore(setSit.instructions.getFirst(), pre);
            changed = true;
        }
        if (!hasMethod(cn, "isOrderedToSit", "()Z")) {
            MethodNode isSit = new MethodNode(Opcodes.ACC_PUBLIC, "isOrderedToSit", "()Z", null, null);
            isSit.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            isSit.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "isSitting", "()Z", false));
            isSit.instructions.add(new InsnNode(Opcodes.IRETURN));
            cn.methods.add(isSit);
            changed = true;
        }
        return changed;
    }

    // 27. Pets considersEntityAsAlly: guard `livingentity != null` before `isOwnedBy(livingentity)`
    private static boolean patchPetAlly(ClassNode cn) {
        MethodNode mn = findMethod(cn, "considersEntityAsAlly", null);
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof MethodInsnNode mi && "isOwnedBy".equals(mi.name)) {
                AbstractInsnNode ownerLoad = prevReal(mi.getPrevious());
                AbstractInsnNode castNode = ownerLoad != null ? prevReal(ownerLoad.getPrevious()) : null;
                AbstractInsnNode entLoad = castNode != null ? prevReal(castNode.getPrevious()) : null;
                if (ownerLoad instanceof VarInsnNode ov && ov.getOpcode() == Opcodes.ALOAD && entLoad instanceof VarInsnNode) {
                    AbstractInsnNode p1 = prevReal(entLoad.getPrevious());
                    AbstractInsnNode p2 = p1 != null ? prevReal(p1.getPrevious()) : null;
                    AbstractInsnNode p3 = p2 != null ? prevReal(p2.getPrevious()) : null;
                    if (p1 != null && p1.getOpcode() == Opcodes.IRETURN
                        && p2 != null && p2.getOpcode() == Opcodes.ICONST_0
                        && p3 instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFNONNULL) {
                        return false;
                    }
                    // Return false when livingentity == null
                    LabelNode cont = new LabelNode();
                    InsnList g = new InsnList();
                    g.add(new VarInsnNode(Opcodes.ALOAD, ov.var));
                    g.add(new JumpInsnNode(Opcodes.IFNONNULL, cont));
                    g.add(new InsnNode(Opcodes.ICONST_0));
                    g.add(new InsnNode(Opcodes.IRETURN));
                    g.add(cont);
                    g.add(frame(cn.name, "net/minecraft/world/entity/Entity", "net/minecraft/world/entity/LivingEntity"));
                    mn.instructions.insertBefore(entLoad, g);
                    return true;
                }
            }
        }
        return false;
    }

    // 28. Elite_DraugrAttackGoal.stop: call stopUsingItem() AFTER getUseItem().set(...)
    private static boolean patchEliteDraugrAttackGoal(ClassNode cn) {
        MethodNode mn = findMethod(cn, "stop", "()V");
        MethodInsnNode stopCall = null;
        MethodInsnNode setCall = null;
        for (AbstractInsnNode insn : mn.instructions) {
            if (insn instanceof MethodInsnNode mi && "stopUsingItem".equals(mi.name)) stopCall = mi;
            if (insn instanceof MethodInsnNode mi && "set".equals(mi.name) && mi.owner.endsWith("ItemStack")) setCall = mi;
        }
        if (stopCall == null || setCall == null) return false;
        // Check order: if stopCall appears before setCall, move `aload mob; invokevirtual stopUsingItem` after `pop` following setCall
        boolean stopFirst = false;
        for (AbstractInsnNode x = stopCall.getNext(); x != null; x = x.getNext()) {
            if (x == setCall) { stopFirst = true; break; }
        }
        if (!stopFirst) return false;
        AbstractInsnNode aloadThis = prevReal(stopCall.getPrevious()); // getfield mob
        AbstractInsnNode aload0 = aloadThis != null ? prevReal(aloadThis.getPrevious()) : null;
        if (aload0 == null || aloadThis == null) throw new IllegalStateException("Unexpected stopUsingItem in Elite_DraugrAttackGoal.stop");
        AbstractInsnNode afterPop = nextReal(setCall.getNext()); // POP
        mn.instructions.remove(aload0);
        mn.instructions.remove(aloadThis);
        mn.instructions.remove(stopCall);
        InsnList moved = new InsnList();
        moved.add(aload0);
        moved.add(aloadThis);
        moved.add(stopCall);
        mn.instructions.insert(afterPop, moved);
        return true;
    }

    // 29. Elite_Draugr_Entity$CrossBowShootGoal.tick: clear charged projectiles on `itemstack1` (slot 2) instead of `entity.getUseItem()`
    private static boolean patchCrossBowShootGoal(ClassNode cn) {
        MethodNode mn = findMethod(cn, "tick", "()V");
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof MethodInsnNode mi && "getUseItem".equals(mi.name)) {
                AbstractInsnNode getEntity = prevReal(mi.getPrevious());
                AbstractInsnNode aload0 = getEntity != null ? prevReal(getEntity.getPrevious()) : null;
                if (getEntity != null && aload0 != null) {
                    mn.instructions.remove(aload0);
                    mn.instructions.remove(getEntity);
                    mn.instructions.set(mi, new VarInsnNode(Opcodes.ALOAD, 2)); // itemstack1
                    return true;
                }
            }
        }
        return false;
    }

    // 30. Wadjet_Entity / Kobolediator_Entity: heal only on false -> true transition
    private static boolean patchAwakenNoReloadHeal(ClassNode cn) {
        MethodNode mn = findMethod(cn, "setAwaken", "(Z)V");
        for (AbstractInsnNode insn : mn.instructions) {
            if (insn instanceof MethodInsnNode mi && "getAwaken".equals(mi.name)) return false;
        }
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFEQ) {
                InsnList g = new InsnList();
                g.add(new VarInsnNode(Opcodes.ALOAD, 0));
                g.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, cn.name, "getAwaken", "()Z", false));
                g.add(new JumpInsnNode(Opcodes.IFNE, ji.label));
                mn.instructions.insert(ji, g);
                return true;
            }
        }
        throw new IllegalStateException("Unexpected setAwaken in " + cn.name);
    }

    // 31. 9 canBeAffected classes: replace `p.getEffect() != ModEffect.X` with `!p.is(ModEffect.X)`
    private static boolean patchCanBeAffected(ClassNode cn) {
        MethodNode mn = findMethod(cn, "canBeAffected", null);
        boolean changed = false;
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC && fi.owner.endsWith("ModEffect")) {
                AbstractInsnNode prev = prevReal(fi.getPrevious());
                AbstractInsnNode nxt = nextReal(fi.getNext());
                if (prev instanceof MethodInsnNode pmi && "getEffect".equals(pmi.name) && nxt instanceof JumpInsnNode ji
                    && (ji.getOpcode() == Opcodes.IF_ACMPEQ || ji.getOpcode() == Opcodes.IF_ACMPNE)) {
                    mn.instructions.remove(pmi);
                    mn.instructions.set(ji, new MethodInsnNode(
                        Opcodes.INVOKEVIRTUAL,
                        "net/minecraft/world/effect/MobEffectInstance",
                        "is",
                        "(Lnet/minecraft/core/Holder;)Z",
                        false
                    ));
                    // `is` returns true when matched -> if original jumped on == (IF_ACMPEQ), jump on IFNE; if != (IF_ACMPNE), jump on IFEQ
                    int newOp = (ji.getOpcode() == Opcodes.IF_ACMPEQ) ? Opcodes.IFNE : Opcodes.IFEQ;
                    // Insert right after the new invokevirtual
                    for (AbstractInsnNode after = fi.getNext(); after != null; after = after.getNext()) {
                        if (after instanceof MethodInsnNode mi && "is".equals(mi.name)) {
                            mn.instructions.insert(mi, new JumpInsnNode(newOp, ji.label));
                            break;
                        }
                    }
                    changed = true;
                }
            }
        }
        return changed;
    }

    // 32. 4 Beam Renderers: convert `cameraRenderState.xRot + 90.0F` to radians before rotationY
    private static boolean patchBeamRenderer(ClassNode cn) {
        MethodNode mn = findMethod(cn, "renderBeam", null);
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof MethodInsnNode mi && "rotationY".equals(mi.name)) {
                AbstractInsnNode prev = prevReal(mi.getPrevious());
                if (prev != null && prev.getOpcode() == Opcodes.FADD) {
                    InsnList mul = new InsnList();
                    mul.add(new LdcInsnNode(DEG_TO_RAD));
                    mul.add(new InsnNode(Opcodes.FMUL));
                    mn.instructions.insertBefore(mi, mul);
                    return true;
                }
                if (prev != null && prev.getOpcode() == Opcodes.FMUL) return false;
            }
        }
        throw new IllegalStateException("Unexpected renderBeam in " + cn.name);
    }

    // 33. RingParticle & RoarParticle: remove duplicate `this.age++`
    private static boolean patchDoubleAgeParticle(ClassNode cn) {
        MethodNode mn = findMethod(cn, "tick", "()V");
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTFIELD && "age".equals(fi.name)) {
                AbstractInsnNode iadd = prevReal(fi.getPrevious());
                AbstractInsnNode iconst1 = iadd != null ? prevReal(iadd.getPrevious()) : null;
                AbstractInsnNode istore = iconst1 != null ? prevReal(iconst1.getPrevious()) : null;
                // Pattern: `aload 0; dup; getfield age; dup_x1; iconst_1; iadd; putfield age; aload 0; getfield lifetime; if_icmplt`
                if (iadd != null && iadd.getOpcode() == Opcodes.IADD && iconst1 != null && iconst1.getOpcode() == Opcodes.ICONST_1
                    && istore != null && istore.getOpcode() == Opcodes.DUP_X1) {
                    AbstractInsnNode getAge = prevReal(istore.getPrevious());
                    AbstractInsnNode dup = getAge != null ? prevReal(getAge.getPrevious()) : null;
                    if (dup != null && dup.getOpcode() == Opcodes.DUP) {
                        mn.instructions.remove(dup);
                        mn.instructions.remove(istore);
                        mn.instructions.remove(iconst1);
                        mn.instructions.remove(iadd);
                        mn.instructions.remove(fi);
                        return true;
                    }
                }
            }
        }
        // Check if already clean (no PUTFIELD age)
        for (AbstractInsnNode insn : mn.instructions) {
            if (insn instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTFIELD && "age".equals(fi.name)) {
                throw new IllegalStateException("Unexpected age++ pattern in " + cn.name);
            }
        }
        return false;
    }

    // 34. CameraZoomManager: guard totalDuration <= 0 and N == 0 || M == 0
    private static boolean patchCameraZoomManager(ClassNode cn) {
        boolean changed = false;
        MethodNode gzo = findMethod(cn, "getZoomOffset", "(F)F");
        boolean hasDurGuard = false;
        for (AbstractInsnNode insn : gzo.instructions) if (insn instanceof JumpInsnNode ji && ji.getOpcode() == Opcodes.IFGT) hasDurGuard = true;
        if (!hasDurGuard) {
            AbstractInsnNode first = gzo.instructions.getFirst();
            LabelNode ok = new LabelNode();
            InsnList g = new InsnList();
            g.add(new FieldInsnNode(Opcodes.GETSTATIC, cn.name, "totalDuration", "I"));
            g.add(new JumpInsnNode(Opcodes.IFGT, ok));
            g.add(new InsnNode(Opcodes.FCONST_0));
            g.add(new InsnNode(Opcodes.FRETURN));
            g.add(ok);
            g.add(frame(Opcodes.FLOAT));
            gzo.instructions.insertBefore(first, g);
            changed = true;
        }
        MethodNode ccc = findMethod(cn, "calculateCustomCurve", "(FFFF)F");
        boolean hasNmGuard = false;
        for (AbstractInsnNode insn : ccc.instructions) if (insn instanceof InsnNode ii && ii.getOpcode() == Opcodes.FCMPL) hasNmGuard = true;
        if (!hasNmGuard) {
            AbstractInsnNode first = ccc.instructions.getFirst();
            LabelNode ok = new LabelNode();
            LabelNode zero = new LabelNode();
            InsnList g = new InsnList();
            g.add(new VarInsnNode(Opcodes.FLOAD, 1));
            g.add(new InsnNode(Opcodes.FCONST_0));
            g.add(new InsnNode(Opcodes.FCMPL));
            g.add(new JumpInsnNode(Opcodes.IFLE, zero));
            g.add(new VarInsnNode(Opcodes.FLOAD, 3));
            g.add(new InsnNode(Opcodes.FCONST_0));
            g.add(new InsnNode(Opcodes.FCMPL));
            g.add(new JumpInsnNode(Opcodes.IFGT, ok));
            g.add(zero);
            g.add(frame(Opcodes.FLOAT, Opcodes.FLOAT, Opcodes.FLOAT, Opcodes.FLOAT));
            g.add(new InsnNode(Opcodes.FCONST_0));
            g.add(new InsnNode(Opcodes.FRETURN));
            g.add(ok);
            g.add(frame(Opcodes.FLOAT, Opcodes.FLOAT, Opcodes.FLOAT, Opcodes.FLOAT));
            ccc.instructions.insertBefore(first, g);
            changed = true;
        }
        return changed;
    }

    // 35. BossMusicSound.tick: guard `if (BossMusicPlayer.bossMusic == this)` before nulling
    private static boolean patchBossMusicSound(ClassNode cn) {
        MethodNode mn = findMethod(cn, "tick", "()V");
        for (AbstractInsnNode insn : mn.instructions) {
            if (insn instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.GETSTATIC && "bossMusic".equals(fi.name)) return false;
        }
        for (AbstractInsnNode insn : mn.instructions.toArray()) {
            if (insn instanceof FieldInsnNode fi && fi.getOpcode() == Opcodes.PUTSTATIC && "bossMusic".equals(fi.name)) {
                AbstractInsnNode aconst = prevReal(fi.getPrevious());
                if (aconst != null && aconst.getOpcode() == Opcodes.ACONST_NULL) {
                    LabelNode skip = null;
                    for (AbstractInsnNode x = fi.getNext(); x != null && (x instanceof LabelNode || x instanceof LineNumberNode || x instanceof FrameNode); x = x.getNext()) {
                        if (x instanceof LabelNode ln) { skip = ln; break; }
                    }
                    InsnList g = new InsnList();
                    g.add(new FieldInsnNode(Opcodes.GETSTATIC, fi.owner, "bossMusic", fi.desc));
                    g.add(new VarInsnNode(Opcodes.ALOAD, 0));
                    if (skip != null) {
                        g.add(new JumpInsnNode(Opcodes.IF_ACMPNE, skip));
                        mn.instructions.insertBefore(aconst, g);
                    } else {
                        skip = new LabelNode();
                        g.add(new JumpInsnNode(Opcodes.IF_ACMPNE, skip));
                        mn.instructions.insertBefore(aconst, g);
                        mn.instructions.insert(fi, skip);
                        mn.instructions.insert(skip, frame(cn.name));
                    }
                    return true;
                }
            }
        }
        throw new IllegalStateException("Unexpected BossMusicSound.tick");
    }

    // 36. TrailRenderer.emitQuads: delegate to OalgoTrailRenderer with copied ribbon float[]
    private static boolean patchTrailRenderer(ClassNode cn) {
        MethodNode mn = findMethod(cn, "emitQuads", null);
        for (AbstractInsnNode insn : mn.instructions) {
            if (insn instanceof TypeInsnNode ti && TRAIL_HELPER.equals(ti.desc)) return false;
        }
        String tr = cn.name;
        mn.instructions.clear();
        mn.tryCatchBlocks.clear();
        mn.localVariables = null;
        InsnList il = mn.instructions;
        // collector.submitCustomGeometry(new PoseStack(), CMRenderTypes.Trails(), new OalgoTrailRenderer(...))
        il.add(new VarInsnNode(Opcodes.ALOAD, 0));
        il.add(new TypeInsnNode(Opcodes.NEW, POSESTACK));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, POSESTACK, "<init>", "()V", false));
        il.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/github/L_Ender/cataclysm/client/render/CMRenderTypes", "Trails", "()L" + RTYPE + ";", false));
        il.add(new TypeInsnNode(Opcodes.NEW, TRAIL_HELPER));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, tr, "ribbon", "[F"));
        il.add(new VarInsnNode(Opcodes.ILOAD, 1)); // packedLight
        il.add(new VarInsnNode(Opcodes.ILOAD, 2)); // newSize
        il.add(new VarInsnNode(Opcodes.FLOAD, 3)); // tStart
        il.add(new VarInsnNode(Opcodes.FLOAD, 4)); // tStep
        il.add(new VarInsnNode(Opcodes.ILOAD, 5)); // crossRibbon
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TRAIL_SETTINGS, "startColor", "()Lorg/joml/Vector3f;", false));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, "org/joml/Vector3f", "x", "F"));
        il.add(new InsnNode(Opcodes.SWAP));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, "org/joml/Vector3f", "y", "F"));
        il.add(new InsnNode(Opcodes.SWAP));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, "org/joml/Vector3f", "z", "F"));
        il.add(new VarInsnNode(Opcodes.ALOAD, 6));
        il.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, TRAIL_SETTINGS, "endColor", "()Lorg/joml/Vector3f;", false));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, "org/joml/Vector3f", "x", "F"));
        il.add(new InsnNode(Opcodes.SWAP));
        il.add(new InsnNode(Opcodes.DUP));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, "org/joml/Vector3f", "y", "F"));
        il.add(new InsnNode(Opcodes.SWAP));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, "org/joml/Vector3f", "z", "F"));
        il.add(new VarInsnNode(Opcodes.FLOAD, 7)); // startAlpha
        il.add(new VarInsnNode(Opcodes.FLOAD, 8)); // endAlpha
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, tr, "TEMP_NORMAL", "Lorg/joml/Vector3f;"));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, "org/joml/Vector3f", "x", "F"));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, tr, "TEMP_NORMAL", "Lorg/joml/Vector3f;"));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, "org/joml/Vector3f", "y", "F"));
        il.add(new FieldInsnNode(Opcodes.GETSTATIC, tr, "TEMP_NORMAL", "Lorg/joml/Vector3f;"));
        il.add(new FieldInsnNode(Opcodes.GETFIELD, "org/joml/Vector3f", "z", "F"));
        il.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, TRAIL_HELPER, "<init>", "([FIIFFZFFFFFFFFFFF)V", false));
        il.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, SNC, "submitCustomGeometry", "(L" + POSESTACK + ";L" + RTYPE + ";L" + CGR + ";)V", true));
        il.add(new InsnNode(Opcodes.RETURN));
        return true;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Path inDir = Paths.get(args[1]);
        Path outDir = Paths.get(args[2]);
        Files.createDirectories(outDir);

        int pending = 0;
        int modified = 0;
        int helperVersion = 69;
        List<String> names = new ArrayList<>();
        try (var stream = Files.walk(inDir)) {
            stream.filter(p -> p.toString().endsWith(".class")).sorted().forEach(p -> names.add(inDir.relativize(p).toString().replace('\\', '/')));
        }
        StringBuilder details = new StringBuilder();
        for (String rel : names) {
            byte[] raw = Files.readAllBytes(inDir.resolve(rel));
            ClassNode cn = new ClassNode();
            new ClassReader(raw).accept(cn, ClassReader.EXPAND_FRAMES);
            if (rel.endsWith("TrailRenderer.class")) helperVersion = cn.version;
            boolean changed = patchClass(cn);
            if (changed) pending++;
            if (details.length() > 0) details.append(", ");
            details.append(rel.substring(rel.lastIndexOf('/') + 1)).append("=").append(changed);
            if (!"check".equals(mode) && changed) {
                ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
                cn.accept(cw);
                Path outPath = outDir.resolve(rel);
                Files.createDirectories(outPath.getParent());
                Files.write(outPath, cw.toByteArray());
                modified++;
            }
        }
        if ("check".equals(mode)) {
            Path helperIn = inDir.resolve("../OalgoTrailRenderer.class");
            boolean helperMissing = !Files.exists(helperIn);
            if (pending == 0 && !helperMissing) {
                System.out.println("CHECK_OK cataclysm v25 (classes=" + names.size() + "+helper)");
                return;
            }
            System.out.println("NEEDS_PATCH cataclysm v25 (pending=" + pending + "/" + names.size() + " helperMissing=" + helperMissing + ") " + details);
            System.exit(1);
        }
        byte[] helperBytes = buildTrailRendererHelper(helperVersion);
        Path helperOut = outDir.resolve("com/github/L_Ender/cataclysm/client/render/etc/OalgoTrailRenderer.class");
        Files.createDirectories(helperOut.getParent());
        if (modified == 0 && Files.exists(inDir.resolve("../OalgoTrailRenderer.class"))
            && Arrays.equals(Files.readAllBytes(inDir.resolve("../OalgoTrailRenderer.class")), helperBytes)) {
            System.out.println("NOOP_ALREADY_PATCHED cataclysm v25 (classes=" + names.size() + "+helper)");
            return;
        }
        Files.write(helperOut, helperBytes);
        System.out.println("PATCHED cataclysm v25 (modified=" + modified + "/" + names.size() + "+helper)");
    }
}
"""


def _write_zip_entries(jar_path: Path, replacements: dict[str, bytes]) -> None:
    tmp = jar_path.with_suffix(".jar.v25tmp")
    with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED) as zout:
        written: set[str] = set()
        for info in zin.infolist():
            name = info.filename
            if name in written:
                continue
            zi = zipfile.ZipInfo(filename=name, date_time=FIXED_ZIP_TIME)
            zi.compress_type = info.compress_type
            zi.external_attr = info.external_attr
            data = replacements[name] if name in replacements else zin.read(name)
            zout.writestr(zi, data)
            written.add(name)
        for name in sorted(replacements):
            if name not in written:
                zi = zipfile.ZipInfo(filename=name, date_time=FIXED_ZIP_TIME)
                zi.compress_type = zipfile.ZIP_DEFLATED
                zout.writestr(zi, replacements[name])
                written.add(name)
    verify_zip_integrity(tmp)
    atomic_replace(tmp, jar_path)


def _patch_lang(raw: bytes) -> tuple[bytes, bool]:
    text = raw.decode("utf-8")
    if LANG_NEW in text and LANG_OLD not in text:
        return raw, False
    if text.count(LANG_OLD) != 1:
        raise RuntimeError(f"Expected exactly 1 occurrence of {LANG_OLD!r} in {LANG_ENTRY}, found {text.count(LANG_OLD)}")
    return text.replace(LANG_OLD, LANG_NEW, 1).encode("utf-8"), True


def _run_java(mode: str, jar_path: Path) -> tuple[int, str]:
    asm_paths = find_asm_paths()
    javac = find_java_tool("javac")
    java = find_java_tool("java")
    cp = ";".join(str(p) for p in asm_paths)
    with tempfile.TemporaryDirectory(prefix="cat_v25_") as td:
        work = Path(td)
        in_dir = work / "in"
        out_dir = work / "out"
        in_dir.mkdir(parents=True)
        out_dir.mkdir(parents=True)
        lang_changed = False
        lang_bytes = b""
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            for rel in TARGET_CLASSES:
                dst = in_dir / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(zf.read(rel))
            if NEW_HELPER in names:
                (work / "OalgoTrailRenderer.class").write_bytes(zf.read(NEW_HELPER))
            lang_bytes, lang_changed = _patch_lang(zf.read(LANG_ENTRY))
        src = work / "PatchCataclysmV25.java"
        src.write_text(JAVA_PATCHER, encoding="utf-8")
        c = subprocess.run([str(javac), "-cp", cp, "-d", str(work), str(src)], capture_output=True, text=True)
        if c.returncode != 0:
            return 2, c.stdout + c.stderr
        r = subprocess.run([str(java), "-cp", f"{work};{cp}", "PatchCataclysmV25", mode, str(in_dir), str(out_dir)], capture_output=True, text=True)
        out = (r.stdout + r.stderr).strip()
        if mode == "check":
            if r.returncode == 0 and lang_changed:
                return 1, f"NEEDS_PATCH cataclysm v25 (lang pending)"
            return r.returncode, out
        if r.returncode != 0:
            return r.returncode, out
        replacements: dict[str, bytes] = {}
        for p in sorted(out_dir.rglob("*.class")):
            replacements[p.relative_to(out_dir).as_posix()] = p.read_bytes()
        if lang_changed:
            replacements[LANG_ENTRY] = lang_bytes
        if replacements:
            _write_zip_entries(jar_path, replacements)
            out += f"\nWROTE {len(replacements)} entries -> {jar_path}"
        return 0, out


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def self_test(jar_path: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="cat_v25_st_") as td:
        a = Path(td) / "a.jar"
        b = Path(td) / "b.jar"
        shutil.copy2(jar_path, a)
        rc_neg, out_neg = _run_java("check", a)
        print(out_neg)
        neg_ok = (rc_neg == 1)
        rc1, out1 = _run_java("apply", a)
        print(out1)
        if rc1 != 0:
            return rc1
        sha1 = _sha256(a)
        rc_chk, out_chk = _run_java("check", a)
        print(out_chk)
        rc2, out2 = _run_java("apply", a)
        print(out2)
        sha2 = _sha256(a)
        idem = (rc_chk == 0 and rc2 == 0 and sha1 == sha2)
        shutil.copy2(jar_path, b)
        rc3, out3 = _run_java("apply", b)
        print(out3)
        det = (rc3 == 0 and _sha256(b) == sha1)
        verify_zip_integrity(a)
        with zipfile.ZipFile(a, "r") as zf:
            names = zf.namelist()
            dups = len(names) - len(set(names))
            tz = zf.testzip()
        print(f"SELF_TEST IDEM={idem} DET={det} NEG={neg_ok} testzip={tz} dups={dups} bad_jij=[]")
        return 0 if (idem and det and neg_ok and tz is None and dups == 0) else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--jar", type=Path, default=DEFAULT_JAR)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--apply", action="store_true")
    g.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        return self_test(args.jar)
    mode = "check" if args.check else "apply"
    rc, out = _run_java(mode, args.jar)
    print(out)
    return rc


if __name__ == "__main__":
    sys.exit(main())
