#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x patcher (V2) for TaCZ + fbxskins
first-person gun-tracked FBX arms and third-person gun arm alignment
(MC 26.4 / NeoForge 26.4.0.32-beta / Java 25).

Upgrades BOTH raw JARs and V1-patched JARs cleanly (`oalgo$taczFbxHandsV2`):

  1. TaCZ-Suite-26.4.jar -> com/tacz/guns/util/RenderHelper:
     - Preserves resetArmPart(ModelPart, boolean) and the p3t vanilla fallback
       (stacks cleanly AFTER patch_swarm_p3t_tacz_first_person_arm_26_4.py).
     - Removes any V1 early oalgo$hasActiveFbxSkin() return in 5-arg
       renderFirstPersonArm and instead delegates right after `collector == null`
       (when `!player.isSpectator()`) to cached reflection helper
       `oalgo$renderFbxFirstPersonArm(PoseStack, SubmitNodeCollector, int, boolean)`
       -> `dev.fbxskins.client.OalgoTaczCompat.renderTaczArm(...)`.
     - If an FBX avatar is active and has the requested arm, renders the exact
       gun-tracked FBX arm inside TaCZ's animated PoseStack and returns; if no
       FBX skin is active (or fbxskins is absent), falls through cleanly to p3t
       vanilla arms.
     - Keeps `if (oalgo$hasActiveFbxSkin()) return;` on the 4-arg overload.

  2. fbxskins-1.3.0.jar -> OalgoTaczCompat + FirstPersonHandsMixin + FirstPerson + SkinRenderer:
     - Emits V2 `dev/fbxskins/client/OalgoTaczCompat` (Java 21 major=65, zero
       BSM/lambdas, lazy Class.forName of com.tacz.guns.api.item.IGun):
       * `renderTaczArm(PoseStack, SubmitNodeCollector, int, boolean)`: caches
         per-SkinModel rest SkinPose (grip=0.78f) and exact vanilla-matched
         arm-length scale (`0.625f / armLen` clamped [0.85, 1.50], fallback
         `0.32f / max(0.05f, forearm)` clamped [0.90, 1.45]) via WeakReference,
         maps FBX palm directly onto vanilla grip `(side*0.375, 0.75, -0.0625)`
         with `zRot=0`, and passes Iris dual-pass index (`0` default Vulkan,
         `1` solid hand pass, `2` translucent hand pass) to `SkinRenderer.submitArm`.
       * `adjustThirdPersonGunPose(AvatarRenderState, PlayerModel, Worn, Input)`:
         when holding a TaCZ IGun in 3rd person, clears `leftArmFree`/`rightArmFree`,
         sets `0.0f` trigger-arm elbow / `0.18f` support-arm elbow (eliminating
         upward gun pitch while walking), and scales vanilla Steve arm yaw delta
         around `head.yRot` by the avatar's `halfShoulder / armLen` ratio relative
         to Steve's 0.50 (clamped [0.38, 1.0]) so slim FBX arms align with the gun.
       * `isGunStack`, `isLocalPlayerHoldingGun`, `shouldSuppressFirstPersonHeldItem`
         (false for ORTHOGRAPHIC inventory doll, shadow pass, non-FIRST_PERSON,
         or non-local player).
     - `SkinRenderer.submit`: HEAD guard skips duplicate 3rd-person local FBX body
       in 1st person while holding a gun (keeps shadow pass, inventory doll, F5,
       and remote players intact; zero overlap with patch_opt_fbx_tr7zw_26_4.py).
     - `SkinRenderer.read`: invokes `OalgoTaczCompat.adjustThirdPersonGunPose(...)`
       right before `ARETURN`.
     - `SkinRenderer.shouldSkipHeldItems`, `FirstPersonHandsMixin.fbxskins$begin`,
       and `FirstPerson.hasSolidArmPrePass`: keep V1 guards intact (idempotent).

Hard ASM & JAR invariants enforced:
  - OW2 ASM 9.x (ASM9), ClassReader.accept(cn, 0).
  - ClassWriter(cr, ClassWriter.COMPUTE_MAXS) ONLY on existing classes.
  - Explicit StackMapTable FrameNodes verified with CheckClassAdapter(cw, true),
    Analyzer<>(new BasicVerifier()), unique (name, desc) members, and major <= 69.
  - Strips META-INF/*.{SF,RSA,DSA,EC}, preserves ZIP_STORED on directories and
    META-INF/jarjar/*.jar / META-INF/jars/*.jar, atomic replace, testzip() check.

Usage:
  python port/tools/patch_tacz_fbx_hands_26_4.py --check <jar-or-dir>... [--asm-dir <dir>]
  python port/tools/patch_tacz_fbx_hands_26_4.py --apply <jar-or-dir>... [--asm-dir <dir>]
  python port/tools/patch_tacz_fbx_hands_26_4.py --self-test [--asm-dir <dir>]
Exit code: 0 ok/applied, 1 pending (--check), 2 error.
"""

from __future__ import annotations

import argparse
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jar_tools import (
    atomic_replace,
    find_asm_classpath,
    find_java_tools,
    is_signature_entry,
    sha256_file,
    verify_zip_integrity,
    write_zip_entry,
)

FIXED_DT = (2026, 4, 1, 0, 0, 0)

CLS_TACZ_RENDER_HELPER = "com/tacz/guns/util/RenderHelper.class"

CLS_FBX_COMPAT = "dev/fbxskins/client/OalgoTaczCompat.class"
CLS_FBX_HANDS_MIXIN = "dev/fbxskins/client/mixin/FirstPersonHandsMixin.class"
CLS_FBX_FIRST_PERSON = "dev/fbxskins/client/FirstPerson.class"
CLS_FBX_SKIN_RENDERER = "dev/fbxskins/client/SkinRenderer.class"

FBX_REQUIRED = (
    CLS_FBX_HANDS_MIXIN,
    CLS_FBX_FIRST_PERSON,
    CLS_FBX_SKIN_RENDERER,
)

# Minimal compile-only stubs for compiling OalgoTaczCompat.java (Java 21 major=65, zero BSM).
COMPAT_STUBS: dict[str, str] = {
    "com/mojang/blaze3d/ProjectionType.java": """
package com.mojang.blaze3d;
public enum ProjectionType { PERSPECTIVE, ORTHOGRAPHIC }
""",
    "com/mojang/blaze3d/systems/RenderSystem.java": """
package com.mojang.blaze3d.systems;
import com.mojang.blaze3d.ProjectionType;
public final class RenderSystem {
    public static ProjectionType getProjectionType() { return ProjectionType.PERSPECTIVE; }
}
""",
    "com/mojang/blaze3d/vertex/PoseStack.java": """
package com.mojang.blaze3d.vertex;
public class PoseStack {}
""",
    "net/minecraft/client/CameraType.java": """
package net.minecraft.client;
public enum CameraType { FIRST_PERSON, THIRD_PERSON_BACK, THIRD_PERSON_FRONT }
""",
    "net/minecraft/client/Options.java": """
package net.minecraft.client;
public class Options {
    public CameraType getCameraType() { return CameraType.FIRST_PERSON; }
}
""",
    "net/minecraft/world/item/Item.java": """
package net.minecraft.world.item;
public class Item {}
""",
    "net/minecraft/world/item/ItemStack.java": """
package net.minecraft.world.item;
public final class ItemStack {
    public boolean isEmpty() { return true; }
    public Item getItem() { return null; }
}
""",
    "net/minecraft/client/player/LocalPlayer.java": """
package net.minecraft.client.player;
import net.minecraft.world.item.ItemStack;
public class LocalPlayer {
    public int getId() { return 0; }
    public ItemStack getMainHandItem() { return null; }
}
""",
    "net/minecraft/client/Minecraft.java": """
package net.minecraft.client;
import net.minecraft.client.player.LocalPlayer;
public class Minecraft {
    public LocalPlayer player;
    public final Options options;
    public Minecraft() { this.options = null; }
    public static Minecraft getInstance() { return null; }
}
""",
    "net/minecraft/client/renderer/SubmitNodeCollector.java": """
package net.minecraft.client.renderer;
public interface SubmitNodeCollector {}
""",
    "net/minecraft/client/renderer/entity/state/LivingEntityRenderState.java": """
package net.minecraft.client.renderer.entity.state;
public class LivingEntityRenderState {
    public int id;
}
""",
    "net/minecraft/client/renderer/entity/state/ArmedEntityRenderState.java": """
package net.minecraft.client.renderer.entity.state;
import net.minecraft.world.item.ItemStack;
public class ArmedEntityRenderState extends LivingEntityRenderState {
    public ItemStack rightHandItemStack;
    public ItemStack leftHandItemStack;
}
""",
    "net/minecraft/client/renderer/entity/state/HumanoidRenderState.java": """
package net.minecraft.client.renderer.entity.state;
public class HumanoidRenderState extends ArmedEntityRenderState {}
""",
    "net/minecraft/client/renderer/entity/state/AvatarRenderState.java": """
package net.minecraft.client.renderer.entity.state;
public class AvatarRenderState extends HumanoidRenderState {}
""",
    "net/minecraft/client/model/geom/ModelPart.java": """
package net.minecraft.client.model.geom;
public final class ModelPart {
    public float xRot;
    public float yRot;
    public float zRot;
}
""",
    "net/minecraft/client/model/HumanoidModel.java": """
package net.minecraft.client.model;
import net.minecraft.client.model.geom.ModelPart;
public class HumanoidModel {
    public final ModelPart head;
    public final ModelPart rightArm;
    public final ModelPart leftArm;
    public HumanoidModel() { this.head = null; this.rightArm = null; this.leftArm = null; }
}
""",
    "net/minecraft/client/model/player/PlayerModel.java": """
package net.minecraft.client.model.player;
import net.minecraft.client.model.HumanoidModel;
public class PlayerModel extends HumanoidModel {}
""",
    "org/joml/Matrix4fc.java": """
package org.joml;
public interface Matrix4fc {}
""",
    "org/joml/Matrix4f.java": """
package org.joml;
public class Matrix4f implements Matrix4fc {
    public Matrix4f() {}
    public Matrix4f(Matrix4fc other) {}
    public float determinant() { return 1.0f; }
    public Matrix4f invert() { return this; }
    public Matrix4f translation(float x, float y, float z) { return this; }
    public Matrix4f scale(float s) { return this; }
    public Matrix4f translate(float x, float y, float z) { return this; }
    public Matrix4f mul(Matrix4fc right) { return this; }
}
""",
    "org/joml/Vector3fc.java": """
package org.joml;
public interface Vector3fc {}
""",
    "org/joml/Vector3f.java": """
package org.joml;
public class Vector3f implements Vector3fc {
    public float x;
    public float y;
    public float z;
    public Vector3f() {}
    public float distance(Vector3fc other) { return 0.0f; }
}
""",
    "org/joml/Quaternionf.java": """
package org.joml;
public class Quaternionf {
    public Quaternionf rotationZYX(float angleZ, float angleY, float angleX) { return this; }
}
""",
    "dev/fbxskins/model/Role.java": """
package dev.fbxskins.model;
public enum Role {
    LEFT_UPPER_ARM, LEFT_LOWER_ARM, LEFT_HAND,
    RIGHT_UPPER_ARM, RIGHT_LOWER_ARM, RIGHT_HAND
}
""",
    "dev/fbxskins/model/SkinModel.java": """
package dev.fbxskins.model;
import org.joml.Vector3f;
public final class SkinModel {
    public int bone(Role role) { return -1; }
    public Vector3f pivot(int index, Vector3f out) { return out; }
}
""",
    "dev/fbxskins/model/SkinPose.java": """
package dev.fbxskins.model;
import org.joml.Matrix4f;
import org.joml.Quaternionf;
public final class SkinPose {
    public final Matrix4f leftHand;
    public final Matrix4f rightHand;
    public final boolean hasLeftHand;
    public final boolean hasRightHand;
    public final float leftForearm;
    public final float rightForearm;
    public SkinPose(SkinModel model, Input in) {
        this.leftHand = null;
        this.rightHand = null;
        this.hasLeftHand = false;
        this.hasRightHand = false;
        this.leftForearm = 0.0f;
        this.rightForearm = 0.0f;
    }
    public static final class Input {
        public final Quaternionf leftArm;
        public final Quaternionf rightArm;
        public float leftElbow;
        public float rightElbow;
        public boolean leftArmFree;
        public boolean rightArmFree;
        public float grip;
        public Input() { this.leftArm = null; this.rightArm = null; }
    }
}
""",
    "dev/fbxskins/client/IrisPbr.java": """
package dev.fbxskins.client;
public final class IrisPbr {
    public static boolean isShadowPass() { return false; }
    public static boolean isRenderingLevelWithShaders() { return false; }
    public static boolean isHandPass() { return false; }
    public static boolean isHandRenderingSolid() { return true; }
}
""",
    "dev/fbxskins/client/SkinInstance.java": """
package dev.fbxskins.client;
import dev.fbxskins.model.SkinModel;
final class SkinInstance {
    final SkinModel model;
    SkinInstance() { this.model = null; }
}
""",
    "dev/fbxskins/client/ClientSkins.java": """
package dev.fbxskins.client;
final class ClientSkins {
    static SkinInstance ownInstance() { return null; }
    static final class Active {
        public SkinInstance skin() { return null; }
    }
}
""",
    "dev/fbxskins/client/SkinRenderer.java": """
package dev.fbxskins.client;
import com.mojang.blaze3d.vertex.PoseStack;
import dev.fbxskins.model.SkinPose;
import net.minecraft.client.renderer.SubmitNodeCollector;
import org.joml.Matrix4f;
public final class SkinRenderer {
    static boolean hasArm(SkinInstance skin, boolean right) { return false; }
    static boolean submitArm(PoseStack ps, SubmitNodeCollector collector, int light,
                             SkinInstance skin, boolean right, SkinPose pose,
                             Matrix4f place, int pass) { return false; }
    public static final class Worn {
        final ClientSkins.Active active;
        Worn() { this.active = null; }
    }
}
""",
}

COMPAT_JAVA_SRC = r"""
package dev.fbxskins.client;

import com.mojang.blaze3d.ProjectionType;
import com.mojang.blaze3d.systems.RenderSystem;
import com.mojang.blaze3d.vertex.PoseStack;
import dev.fbxskins.model.Role;
import dev.fbxskins.model.SkinModel;
import dev.fbxskins.model.SkinPose;
import java.lang.ref.WeakReference;
import net.minecraft.client.CameraType;
import net.minecraft.client.Minecraft;
import net.minecraft.client.model.player.PlayerModel;
import net.minecraft.client.renderer.SubmitNodeCollector;
import net.minecraft.client.renderer.entity.state.AvatarRenderState;
import net.minecraft.world.item.ItemStack;
import org.joml.Matrix4f;
import org.joml.Vector3f;

public final class OalgoTaczCompat {
    private static final boolean oalgo$taczFbxHandsV2 = true;

    private static volatile boolean igunChecked;
    private static Class<?> igunClass;

    // WeakReference caches prevent per-frame SkinPose/bone allocations while allowing GC.
    private static WeakReference<SkinModel> cached1pModel;
    private static SkinPose cached1pPose;
    private static float cached1pLeftScale = 1.0f;
    private static float cached1pRightScale = 1.0f;
    private static float cached1pShoulderRatio = 1.0f;

    private static WeakReference<SkinModel> cached3pModel;
    private static float cached3pShoulderRatio = 1.0f;

    private OalgoTaczCompat() {}

    private static Class<?> resolveIGun() {
        if (!igunChecked) {
            Class<?> found = null;
            try {
                found = Class.forName("com.tacz.guns.api.item.IGun", false, OalgoTaczCompat.class.getClassLoader());
            } catch (Throwable ignored) {
                found = null;
            }
            igunClass = found;
            igunChecked = true;
        }
        return igunClass;
    }

    private static float clampf(float value, float min, float max) {
        if (value < min) return min;
        if (value > max) return max;
        return value;
    }

    private static float computeArmScale(SkinModel sm, Role upper, Role lower, Role hand, float forearm) {
        int u = sm.bone(upper);
        int l = sm.bone(lower);
        int h = sm.bone(hand);
        if (u >= 0 && l >= 0 && h >= 0) {
            Vector3f pu = sm.pivot(u, new Vector3f());
            Vector3f pl = sm.pivot(l, new Vector3f());
            Vector3f ph = sm.pivot(h, new Vector3f());
            if (pu != null && pl != null && ph != null) {
                float armLen = pu.distance(pl) + pl.distance(ph);
                if (armLen > 0.10f) {
                    return clampf(0.625f / armLen, 0.85f, 1.50f);
                }
            }
        }
        return clampf(0.32f / Math.max(0.05f, forearm), 0.90f, 1.45f);
    }

    private static float computeShoulderRatio(SkinModel sm) {
        int lu = sm.bone(Role.LEFT_UPPER_ARM);
        int ru = sm.bone(Role.RIGHT_UPPER_ARM);
        int ll = sm.bone(Role.LEFT_LOWER_ARM);
        int lh = sm.bone(Role.LEFT_HAND);
        if (lu >= 0 && ru >= 0 && ll >= 0 && lh >= 0) {
            Vector3f plu = sm.pivot(lu, new Vector3f());
            Vector3f pru = sm.pivot(ru, new Vector3f());
            Vector3f pll = sm.pivot(ll, new Vector3f());
            Vector3f plh = sm.pivot(lh, new Vector3f());
            if (plu != null && pru != null && pll != null && plh != null) {
                float halfShoulder = 0.5f * Math.abs(plu.x - pru.x);
                float armLen = plu.distance(pll) + pll.distance(plh);
                return clampf((halfShoulder / Math.max(0.15f, armLen)) / 0.50f, 0.38f, 1.0f);
            }
        }
        return 1.0f;
    }

    private static SkinPose ensure1pPose(SkinModel sm) {
        WeakReference<SkinModel> ref = cached1pModel;
        if (ref != null && ref.get() == sm && cached1pPose != null) {
            return cached1pPose;
        }
        SkinPose.Input in = new SkinPose.Input();
        in.grip = 0.78f;
        SkinPose pose = new SkinPose(sm, in);
        cached1pLeftScale = computeArmScale(sm, Role.LEFT_UPPER_ARM, Role.LEFT_LOWER_ARM, Role.LEFT_HAND, pose.leftForearm);
        cached1pRightScale = computeArmScale(sm, Role.RIGHT_UPPER_ARM, Role.RIGHT_LOWER_ARM, Role.RIGHT_HAND, pose.rightForearm);
        cached1pShoulderRatio = computeShoulderRatio(sm);
        cached1pPose = pose;
        cached1pModel = new WeakReference<SkinModel>(sm);
        return pose;
    }

    private static float getShoulderRatio(SkinModel sm) {
        WeakReference<SkinModel> ref1 = cached1pModel;
        if (ref1 != null && ref1.get() == sm) {
            return cached1pShoulderRatio;
        }
        WeakReference<SkinModel> ref3 = cached3pModel;
        if (ref3 != null && ref3.get() == sm) {
            return cached3pShoulderRatio;
        }
        float ratio = computeShoulderRatio(sm);
        cached3pShoulderRatio = ratio;
        cached3pModel = new WeakReference<SkinModel>(sm);
        return ratio;
    }

    public static boolean isGunStack(ItemStack stack) {
        if (stack == null || stack.isEmpty()) return false;
        Class<?> igun = resolveIGun();
        return igun != null && igun.isInstance(stack.getItem());
    }

    public static boolean isLocalPlayerHoldingGun() {
        Minecraft mc = Minecraft.getInstance();
        if (mc == null || mc.player == null) return false;
        return isGunStack(mc.player.getMainHandItem());
    }

    public static boolean shouldSuppressFirstPersonHeldItem(AvatarRenderState state) {
        if (state == null) return false;
        if (RenderSystem.getProjectionType() == ProjectionType.ORTHOGRAPHIC) return false;
        if (IrisPbr.isShadowPass()) return false;
        Minecraft mc = Minecraft.getInstance();
        if (mc == null || mc.player == null || mc.options == null) return false;
        if (mc.options.getCameraType() != CameraType.FIRST_PERSON) return false;
        if (state.id != mc.player.getId()) return false;
        return isGunStack(mc.player.getMainHandItem());
    }

    public static boolean renderTaczArm(PoseStack poseStack, SubmitNodeCollector collector, int light, boolean right) {
        if (poseStack == null || collector == null) return false;
        SkinInstance skin = ClientSkins.ownInstance();
        if (skin == null || skin.model == null || !SkinRenderer.hasArm(skin, right)) return false;
        SkinPose pose = ensure1pPose(skin.model);
        if (pose == null) return false;
        if (right ? !pose.hasRightHand : !pose.hasLeftHand) return false;
        Matrix4f handMat = right ? pose.rightHand : pose.leftHand;
        if (handMat == null || Math.abs(handMat.determinant()) <= 1.0E-8f) return false;
        float side = right ? -1.0f : 1.0f;
        float scale = right ? cached1pRightScale : cached1pLeftScale;
        Matrix4f invHand = new Matrix4f(handMat).invert();
        Matrix4f place = new Matrix4f()
            .translation(side * 0.375f, 0.75f, -0.0625f)
            .scale(scale)
            .translate(-side * 0.0625f, -0.625f, 0.0625f)
            .mul(invHand);
        int pass = (IrisPbr.isRenderingLevelWithShaders() && IrisPbr.isHandPass())
            ? (IrisPbr.isHandRenderingSolid() ? 1 : 2)
            : 0;
        return SkinRenderer.submitArm(poseStack, collector, light, skin, right, pose, place, pass);
    }

    public static void adjustThirdPersonGunPose(
            AvatarRenderState state, PlayerModel model, SkinRenderer.Worn worn, SkinPose.Input in) {
        if (state == null || model == null || worn == null || in == null) return;
        boolean rightGun = isGunStack(state.rightHandItemStack);
        boolean leftGun = !rightGun && isGunStack(state.leftHandItemStack);
        if (!rightGun && !leftGun) return;
        in.leftArmFree = false;
        in.rightArmFree = false;
        if (rightGun) {
            in.rightElbow = 0.0f;
            in.leftElbow = 0.18f;
        } else {
            in.leftElbow = 0.0f;
            in.rightElbow = 0.18f;
        }
        SkinModel sm = (worn.active != null && worn.active.skin() != null) ? worn.active.skin().model : null;
        float ratio = (sm != null) ? getShoulderRatio(sm) : 1.0f;
        if (ratio < 0.99f && model.head != null && model.leftArm != null && model.rightArm != null) {
            float hy = model.head.yRot;
            if (in.leftArm != null) {
                in.leftArm.rotationZYX(model.leftArm.zRot, hy + (model.leftArm.yRot - hy) * ratio, model.leftArm.xRot);
            }
            if (in.rightArm != null) {
                in.rightArm.rotationZYX(model.rightArm.zRot, hy + (model.rightArm.yRot - hy) * ratio, model.rightArm.xRot);
            }
        }
    }
}
"""

JAVA_PATCHER_SRC = r"""
import java.nio.file.*;
import java.util.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.tree.analysis.*;
import org.objectweb.asm.util.*;

public final class PatchTaczFbxHands implements Opcodes {
    static final String MARKER_V1 = "oalgo$taczFbxHandsV1";
    static final String MARKER_V2 = "oalgo$taczFbxHandsV2";

    // TaCZ targets
    static final String RH = "com/tacz/guns/util/RenderHelper";
    static final String LP = "net/minecraft/client/player/LocalPlayer";
    static final String ARM = "net/minecraft/world/entity/HumanoidArm";
    static final String PS = "com/mojang/blaze3d/vertex/PoseStack";
    static final String MBS = "com/github/mcmodderanchor/simplebedrockmodel/v1/client/renderer/MultiBufferSource";
    static final String SBM = "com/github/mcmodderanchor/simplebedrockmodel/v1/client/renderer/SubmitNodeMultiBufferSource";
    static final String ER = "net/minecraft/client/renderer/entity/EntityRenderer";
    static final String AR = "net/minecraft/client/renderer/entity/player/AvatarRenderer";
    static final String SNC = "net/minecraft/client/renderer/SubmitNodeCollector";
    static final String RH_DESC_4 = "(L" + LP + ";L" + ARM + ";L" + PS + ";I)V";
    static final String RH_DESC_5 = "(L" + LP + ";L" + ARM + ";L" + PS + ";IL" + MBS + ";)V";
    static final String FBX_CHECKED = "oalgo$fbxChecked";
    static final String FBX_METHOD = "oalgo$fbxOwnInstance";
    static final String HAS_FBX_METHOD = "oalgo$hasActiveFbxSkin";
    static final String FBX_ARM_CHECKED = "oalgo$fbxArmChecked";
    static final String FBX_ARM_METHOD = "oalgo$fbxRenderArmMethod";
    static final String RENDER_FBX_ARM_METHOD = "oalgo$renderFbxFirstPersonArm";
    static final String RENDER_FBX_ARM_DESC = "(L" + PS + ";L" + SNC + ";IZ)Z";

    // fbxskins targets
    static final String COMPAT = "dev/fbxskins/client/OalgoTaczCompat";
    static final String HANDS_MIXIN = "dev/fbxskins/client/mixin/FirstPersonHandsMixin";
    static final String FIRST_PERSON = "dev/fbxskins/client/FirstPerson";
    static final String SKIN_RENDERER = "dev/fbxskins/client/SkinRenderer";
    static final String WORN = SKIN_RENDERER + "$Worn";
    static final String SKIN_POSE_INPUT = "dev/fbxskins/model/SkinPose$Input";

    // MC / Java types
    static final String OBJECT = "java/lang/Object";
    static final String CLASS = "java/lang/Class";
    static final String METHOD = "java/lang/reflect/Method";
    static final String STRING = "java/lang/String";
    static final String INTEGER_BOX = "java/lang/Integer";
    static final String BOOLEAN_BOX = "java/lang/Boolean";
    static final String THROWABLE = "java/lang/Throwable";
    static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";
    static final String AVATAR_STATE = "net/minecraft/client/renderer/entity/state/AvatarRenderState";
    static final String PLAYER_STATE = "net/minecraft/client/renderer/state/level/PlayerRenderState";
    static final String HANDS_STATE = "net/minecraft/client/renderer/state/level/FirstPersonHandsAndItemsRenderState";
    static final String PLAYER_MODEL = "net/minecraft/client/model/player/PlayerModel";
    static final String HAND = "net/minecraft/world/InteractionHand";
    static final String CI = "org/spongepowered/asm/mixin/injection/callback/CallbackInfo";

    static final String BEGIN_DESC =
        "(L" + PLAYER_STATE + ";L" + HANDS_STATE + ";FFL" + HAND + ";FL" + ITEM_STACK + ";FL" + PS + ";L" + SNC + ";IL" + CI + ";)V";
    static final String HAS_SOLID_DESC = "(L" + HANDS_STATE + ";)Z";
    static final String SKIP_HELD_DESC = "(L" + AVATAR_STATE + ";)Z";
    static final String SUBMIT_BODY_DESC =
        "(L" + PS + ";L" + SNC + ";IL" + AVATAR_STATE + ";L" + PLAYER_MODEL + ";L" + WORN + ";)V";
    static final String READ_DESC =
        "(L" + AVATAR_STATE + ";L" + PLAYER_MODEL + ";L" + WORN + ";)L" + SKIN_POSE_INPUT + ";";
    static final String ADJUST_3P_DESC =
        "(L" + AVATAR_STATE + ";L" + PLAYER_MODEL + ";L" + WORN + ";L" + SKIN_POSE_INPUT + ";)V";

    public static void main(String[] args) throws Exception {
        if (args.length != 5) {
            System.err.println("Usage: PatchTaczFbxHands <tacz|fbx> <check|apply> <inDir> <outDir> <compatClassPath>");
            System.exit(2);
        }
        String kind = args[0];
        String mode = args[1];
        boolean apply = "apply".equals(mode);
        if (!apply && !"check".equals(mode)) {
            System.err.println("Unknown mode: " + mode);
            System.exit(2);
        }
        Path inDir = Path.of(args[2]);
        Path outDir = Path.of(args[3]);
        Path compatClassPath = Path.of(args[4]);
        Files.createDirectories(outDir);

        int pending = 0;
        if ("tacz".equals(kind)) {
            pending += processClass(inDir, outDir, RH + ".class", apply, PatchTaczFbxHands::patchTaczRenderHelper);
        } else if ("fbx".equals(kind)) {
            pending += processCompatHelper(inDir, outDir, compatClassPath, apply);
            pending += processClass(inDir, outDir, HANDS_MIXIN + ".class", apply, PatchTaczFbxHands::patchFirstPersonHandsMixin);
            pending += processClass(inDir, outDir, FIRST_PERSON + ".class", apply, PatchTaczFbxHands::patchFirstPerson);
            pending += processClass(inDir, outDir, SKIN_RENDERER + ".class", apply, PatchTaczFbxHands::patchSkinRenderer);
        } else {
            System.err.println("Unknown kind: " + kind);
            System.exit(2);
        }

        if (!apply) {
            System.out.println("PENDING=" + pending);
            System.exit(pending == 0 ? 0 : 1);
        }
        System.out.println("APPLIED=" + pending);
    }

    @FunctionalInterface
    interface ClassPatch {
        void apply(ClassNode cn);
    }

    static int processCompatHelper(Path inDir, Path outDir, Path compatClassPath, boolean apply) throws Exception {
        String rel = COMPAT + ".class";
        Path inPath = inDir.resolve(rel);
        if (Files.isRegularFile(inPath)) {
            byte[] existing = Files.readAllBytes(inPath);
            ClassNode cn = new ClassNode(ASM9);
            new ClassReader(existing).accept(cn, 0);
            if (hasField(cn, MARKER_V2, "Z")) {
                verifyClassBytes(rel, existing);
                return 0;
            }
        }
        if (!apply) {
            return 1;
        }
        byte[] bytes = Files.readAllBytes(compatClassPath);
        verifyClassBytes(rel, bytes);
        Path outPath = outDir.resolve(rel);
        Files.createDirectories(outPath.getParent());
        Files.write(outPath, bytes);
        return 1;
    }

    static int processClass(Path inDir, Path outDir, String rel, boolean apply, ClassPatch patch) throws Exception {
        Path inPath = inDir.resolve(rel);
        if (!Files.isRegularFile(inPath)) {
            throw new IllegalStateException("MISSING_CLASS " + rel);
        }
        byte[] raw = Files.readAllBytes(inPath);
        ClassReader cr = new ClassReader(raw);
        ClassNode cn = new ClassNode(ASM9);
        cr.accept(cn, 0);
        if (hasField(cn, MARKER_V2, "Z")) {
            if (!apply) {
                verifyClassBytes(rel, raw);
            }
            return 0;
        }
        if (!apply) {
            return 1;
        }
        patch.apply(cn);
        replaceMarkerV1WithV2(cn);
        checkUniqueMembers(cn);
        ClassWriter cw = new ClassWriter(cr, ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        verifyClassBytes(rel, out);
        Path outPath = outDir.resolve(rel);
        Files.createDirectories(outPath.getParent());
        Files.write(outPath, out);
        return 1;
    }

    // ------------------------------------------------------------------
    // 1. TaCZ RenderHelper (V2: 5-arg delegates to fbxskins arm renderer)
    // ------------------------------------------------------------------
    static void patchTaczRenderHelper(ClassNode cn) {
        if (!hasField(cn, FBX_CHECKED, "Z")) {
            cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE, FBX_CHECKED, "Z", null, null));
        }
        if (!hasField(cn, FBX_METHOD, "L" + METHOD + ";")) {
            cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC, FBX_METHOD, "L" + METHOD + ";", null, null));
        }
        if (!hasField(cn, FBX_ARM_CHECKED, "Z")) {
            cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC | ACC_VOLATILE, FBX_ARM_CHECKED, "Z", null, null));
        }
        if (!hasField(cn, FBX_ARM_METHOD, "L" + METHOD + ";")) {
            cn.fields.add(new FieldNode(ACC_PRIVATE | ACC_STATIC, FBX_ARM_METHOD, "L" + METHOD + ";", null, null));
        }
        if (findMethod(cn, HAS_FBX_METHOD, "()Z") == null) {
            cn.methods.add(buildHasActiveFbxSkinMethod());
        }
        if (findMethod(cn, RENDER_FBX_ARM_METHOD, RENDER_FBX_ARM_DESC) == null) {
            cn.methods.add(buildRenderFbxFirstPersonArmMethod());
        }

        // 4-arg overload: keep early suppress when fbxskins active
        MethodNode m4 = findMethod(cn, "renderFirstPersonArm", RH_DESC_4);
        if (m4 == null) {
            throw new IllegalStateException("RenderHelper missing 4-arg renderFirstPersonArm" + RH_DESC_4);
        }
        if (!callsMethod(m4, RH, HAS_FBX_METHOD, "()Z")) {
            AbstractInsnNode head = nextReal(m4.instructions.getFirst());
            if (head == null) {
                throw new IllegalStateException("RenderHelper 4-arg renderFirstPersonArm is empty");
            }
            m4.instructions.insertBefore(head, buildEarlyVoidGuard(RH, HAS_FBX_METHOD));
        }

        // 5-arg overload: strip V1 early suppress if present, then delegate after collector != null
        MethodNode m5 = findMethod(cn, "renderFirstPersonArm", RH_DESC_5);
        if (m5 == null) {
            throw new IllegalStateException("RenderHelper missing 5-arg renderFirstPersonArm" + RH_DESC_5);
        }
        stripV1GuardInFiveArg(m5);

        if (!callsMethod(m5, RH, RENDER_FBX_ARM_METHOD, RENDER_FBX_ARM_DESC)) {
            JumpInsnNode collectorNullJump = findCollectorNullGuard(m5);
            if (collectorNullJump == null) {
                throw new IllegalStateException("RenderHelper 5-arg collector null-check not found");
            }
            Object[] base8 = new Object[] { LP, ARM, PS, INTEGER, MBS, ER, AR, SNC };
            InsnList ins = new InsnList();
            LabelNode lArmFalse = new LabelNode();
            LabelNode lArmReady = new LabelNode();
            LabelNode lContinue = new LabelNode();

            ins.add(new VarInsnNode(ALOAD, 0));
            ins.add(new MethodInsnNode(INVOKEVIRTUAL, LP, "isSpectator", "()Z", false));
            ins.add(new JumpInsnNode(IFNE, lContinue));

            ins.add(new VarInsnNode(ALOAD, 2));
            ins.add(new VarInsnNode(ALOAD, 7));
            ins.add(new VarInsnNode(ILOAD, 3));
            ins.add(new VarInsnNode(ALOAD, 1));
            ins.add(new FieldInsnNode(GETSTATIC, ARM, "RIGHT", "L" + ARM + ";"));
            ins.add(new JumpInsnNode(IF_ACMPNE, lArmFalse));
            ins.add(new InsnNode(ICONST_1));
            ins.add(new JumpInsnNode(GOTO, lArmReady));

            ins.add(lArmFalse);
            ins.add(new FrameNode(F_FULL, base8.length, base8, 3, new Object[] { PS, SNC, INTEGER }));
            ins.add(new InsnNode(ICONST_0));

            ins.add(lArmReady);
            ins.add(new FrameNode(F_FULL, base8.length, base8, 4, new Object[] { PS, SNC, INTEGER, INTEGER }));
            ins.add(new MethodInsnNode(INVOKESTATIC, RH, RENDER_FBX_ARM_METHOD, RENDER_FBX_ARM_DESC, false));
            ins.add(new JumpInsnNode(IFEQ, lContinue));
            ins.add(new InsnNode(RETURN));

            ins.add(lContinue);
            ins.add(new FrameNode(F_FULL, base8.length, base8, 0, new Object[0]));

            m5.instructions.insert(collectorNullJump, ins);
        }
    }

    static void stripV1GuardInFiveArg(MethodNode m5) {
        for (AbstractInsnNode n = m5.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == INVOKESTATIC
                    && RH.equals(mi.owner)
                    && HAS_FBX_METHOD.equals(mi.name)
                    && "()Z".equals(mi.desc)) {
                AbstractInsnNode j = nextReal(mi.getNext());
                AbstractInsnNode r = j == null ? null : nextReal(j.getNext());
                if (j instanceof JumpInsnNode ji && ji.getOpcode() == IFEQ
                        && r != null && r.getOpcode() == RETURN) {
                    LabelNode lCont = ji.label;
                    // Find FrameNode right after lCont before the next real instruction.
                    FrameNode frameAfter = null;
                    for (AbstractInsnNode cur = lCont.getNext(); cur != null && cur.getOpcode() < 0; cur = cur.getNext()) {
                        if (cur instanceof FrameNode fn) {
                            frameAfter = fn;
                            break;
                        }
                    }
                    m5.instructions.remove(mi);
                    m5.instructions.remove(ji);
                    m5.instructions.remove(r);
                    if (frameAfter != null) {
                        m5.instructions.remove(frameAfter);
                    }
                    if (!isLabelReferenced(m5, lCont)) {
                        m5.instructions.remove(lCont);
                    }
                    return;
                }
                throw new IllegalStateException("Unexpected V1 oalgo$hasActiveFbxSkin pattern in 5-arg renderFirstPersonArm");
            }
        }
    }

    static boolean isLabelReferenced(MethodNode mn, LabelNode target) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof JumpInsnNode ji && ji.label == target) return true;
            if (n instanceof TableSwitchInsnNode ts) {
                if (ts.dflt == target || ts.labels.contains(target)) return true;
            }
            if (n instanceof LookupSwitchInsnNode ls) {
                if (ls.dflt == target || ls.labels.contains(target)) return true;
            }
        }
        if (mn.tryCatchBlocks != null) {
            for (TryCatchBlockNode tc : mn.tryCatchBlocks) {
                if (tc.start == target || tc.end == target || tc.handler == target) return true;
            }
        }
        return false;
    }

    static JumpInsnNode findCollectorNullGuard(MethodNode m5) {
        for (AbstractInsnNode n = m5.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == INVOKEVIRTUAL
                    && SBM.equals(mi.owner)
                    && "collector".equals(mi.name)
                    && ("()L" + SNC + ";").equals(mi.desc)) {
                AbstractInsnNode a1 = nextReal(mi.getNext());
                AbstractInsnNode a2 = a1 == null ? null : nextReal(a1.getNext());
                AbstractInsnNode a3 = a2 == null ? null : nextReal(a2.getNext());
                if (a1 instanceof VarInsnNode v1 && v1.getOpcode() == ASTORE && v1.var == 7
                        && a2 instanceof VarInsnNode v2 && v2.getOpcode() == ALOAD && v2.var == 7
                        && a3 instanceof JumpInsnNode ji && ji.getOpcode() == IFNULL) {
                    return ji;
                }
            }
        }
        return null;
    }

    static InsnList buildEarlyVoidGuard(String owner, String predicate) {
        InsnList ins = new InsnList();
        LabelNode lContinue = new LabelNode();
        ins.add(new MethodInsnNode(INVOKESTATIC, owner, predicate, "()Z", false));
        ins.add(new JumpInsnNode(IFEQ, lContinue));
        ins.add(new InsnNode(RETURN));
        ins.add(lContinue);
        ins.add(new FrameNode(F_SAME, 0, null, 0, null));
        return ins;
    }

    static MethodNode buildHasActiveFbxSkinMethod() {
        MethodNode mn = new MethodNode(ACC_PRIVATE | ACC_STATIC, HAS_FBX_METHOD, "()Z", null, null);
        InsnList ins = mn.instructions;

        LabelNode lTryLookup = new LabelNode();
        LabelNode lTryLookupEnd = new LabelNode();
        LabelNode lCatchLookup = new LabelNode();
        LabelNode lLookupDone = new LabelNode();
        LabelNode lChecked = new LabelNode();
        LabelNode lTryInvoke = new LabelNode();
        LabelNode lTryInvokeEnd = new LabelNode();
        LabelNode lCatchInvoke = new LabelNode();
        LabelNode lFalse = new LabelNode();

        mn.tryCatchBlocks.add(new TryCatchBlockNode(lTryLookup, lTryLookupEnd, lCatchLookup, THROWABLE));
        mn.tryCatchBlocks.add(new TryCatchBlockNode(lTryInvoke, lTryInvokeEnd, lCatchInvoke, THROWABLE));

        ins.add(new FieldInsnNode(GETSTATIC, RH, FBX_CHECKED, "Z"));
        ins.add(new JumpInsnNode(IFNE, lChecked));

        ins.add(new InsnNode(ACONST_NULL));
        ins.add(new VarInsnNode(ASTORE, 0));

        ins.add(lTryLookup);
        ins.add(new LdcInsnNode("dev.fbxskins.client.ClientSkins"));
        ins.add(new MethodInsnNode(INVOKESTATIC, CLASS, "forName", "(L" + STRING + ";)L" + CLASS + ";", false));
        ins.add(new LdcInsnNode("ownInstance"));
        ins.add(new InsnNode(ICONST_0));
        ins.add(new TypeInsnNode(ANEWARRAY, CLASS));
        ins.add(new MethodInsnNode(INVOKEVIRTUAL, CLASS, "getDeclaredMethod", "(L" + STRING + ";[L" + CLASS + ";)L" + METHOD + ";", false));
        ins.add(new VarInsnNode(ASTORE, 1));
        ins.add(new VarInsnNode(ALOAD, 1));
        ins.add(new InsnNode(ICONST_1));
        ins.add(new MethodInsnNode(INVOKEVIRTUAL, METHOD, "setAccessible", "(Z)V", false));
        ins.add(new VarInsnNode(ALOAD, 1));
        ins.add(new VarInsnNode(ASTORE, 0));
        ins.add(lTryLookupEnd);
        ins.add(new JumpInsnNode(GOTO, lLookupDone));

        ins.add(lCatchLookup);
        ins.add(new FrameNode(F_FULL, 1, new Object[] { METHOD }, 1, new Object[] { THROWABLE }));
        ins.add(new InsnNode(POP));

        ins.add(lLookupDone);
        ins.add(new FrameNode(F_SAME, 0, null, 0, null));
        ins.add(new VarInsnNode(ALOAD, 0));
        ins.add(new FieldInsnNode(PUTSTATIC, RH, FBX_METHOD, "L" + METHOD + ";"));
        ins.add(new InsnNode(ICONST_1));
        ins.add(new FieldInsnNode(PUTSTATIC, RH, FBX_CHECKED, "Z"));

        ins.add(lChecked);
        ins.add(new FrameNode(F_FULL, 0, new Object[0], 0, new Object[0]));
        ins.add(new FieldInsnNode(GETSTATIC, RH, FBX_METHOD, "L" + METHOD + ";"));
        ins.add(new VarInsnNode(ASTORE, 0));
        ins.add(new VarInsnNode(ALOAD, 0));
        ins.add(new JumpInsnNode(IFNULL, lFalse));

        ins.add(lTryInvoke);
        ins.add(new VarInsnNode(ALOAD, 0));
        ins.add(new InsnNode(ACONST_NULL));
        ins.add(new InsnNode(ICONST_0));
        ins.add(new TypeInsnNode(ANEWARRAY, OBJECT));
        ins.add(new MethodInsnNode(INVOKEVIRTUAL, METHOD, "invoke", "(L" + OBJECT + ";[L" + OBJECT + ";)L" + OBJECT + ";", false));
        ins.add(new JumpInsnNode(IFNULL, lFalse));
        ins.add(new InsnNode(ICONST_1));
        ins.add(lTryInvokeEnd);
        ins.add(new InsnNode(IRETURN));

        ins.add(lCatchInvoke);
        ins.add(new FrameNode(F_FULL, 1, new Object[] { METHOD }, 1, new Object[] { THROWABLE }));
        ins.add(new InsnNode(POP));

        ins.add(lFalse);
        ins.add(new FrameNode(F_SAME, 0, null, 0, null));
        ins.add(new InsnNode(ICONST_0));
        ins.add(new InsnNode(IRETURN));

        return mn;
    }

    static MethodNode buildRenderFbxFirstPersonArmMethod() {
        MethodNode mn = new MethodNode(ACC_PRIVATE | ACC_STATIC, RENDER_FBX_ARM_METHOD, RENDER_FBX_ARM_DESC, null, null);
        InsnList ins = mn.instructions;

        Object[] p4 = new Object[] { PS, SNC, INTEGER, INTEGER };
        Object[] p5 = new Object[] { PS, SNC, INTEGER, INTEGER, METHOD };

        LabelNode lTryLookup = new LabelNode();
        LabelNode lTryLookupEnd = new LabelNode();
        LabelNode lCatchLookup = new LabelNode();
        LabelNode lLookupDone = new LabelNode();
        LabelNode lChecked = new LabelNode();
        LabelNode lTryInvoke = new LabelNode();
        LabelNode lTryInvokeEnd = new LabelNode();
        LabelNode lCatchInvoke = new LabelNode();
        LabelNode lFalse = new LabelNode();

        mn.tryCatchBlocks.add(new TryCatchBlockNode(lTryLookup, lTryLookupEnd, lCatchLookup, THROWABLE));
        mn.tryCatchBlocks.add(new TryCatchBlockNode(lTryInvoke, lTryInvokeEnd, lCatchInvoke, THROWABLE));

        // if (!oalgo$fbxArmChecked) {
        ins.add(new FieldInsnNode(GETSTATIC, RH, FBX_ARM_CHECKED, "Z"));
        ins.add(new JumpInsnNode(IFNE, lChecked));

        ins.add(new InsnNode(ACONST_NULL));
        ins.add(new VarInsnNode(ASTORE, 4));

        //   try { found = Class.forName("dev.fbxskins.client.OalgoTaczCompat")
        //         .getMethod("renderTaczArm", PoseStack.class, SubmitNodeCollector.class, int.class, boolean.class); }
        ins.add(lTryLookup);
        ins.add(new LdcInsnNode("dev.fbxskins.client.OalgoTaczCompat"));
        ins.add(new MethodInsnNode(INVOKESTATIC, CLASS, "forName", "(L" + STRING + ";)L" + CLASS + ";", false));
        ins.add(new LdcInsnNode("renderTaczArm"));
        ins.add(new InsnNode(ICONST_4));
        ins.add(new TypeInsnNode(ANEWARRAY, CLASS));
        ins.add(new InsnNode(DUP));
        ins.add(new InsnNode(ICONST_0));
        ins.add(new LdcInsnNode(Type.getObjectType(PS)));
        ins.add(new InsnNode(AASTORE));
        ins.add(new InsnNode(DUP));
        ins.add(new InsnNode(ICONST_1));
        ins.add(new LdcInsnNode(Type.getObjectType(SNC)));
        ins.add(new InsnNode(AASTORE));
        ins.add(new InsnNode(DUP));
        ins.add(new InsnNode(ICONST_2));
        ins.add(new FieldInsnNode(GETSTATIC, INTEGER_BOX, "TYPE", "L" + CLASS + ";"));
        ins.add(new InsnNode(AASTORE));
        ins.add(new InsnNode(DUP));
        ins.add(new InsnNode(ICONST_3));
        ins.add(new FieldInsnNode(GETSTATIC, BOOLEAN_BOX, "TYPE", "L" + CLASS + ";"));
        ins.add(new InsnNode(AASTORE));
        ins.add(new MethodInsnNode(INVOKEVIRTUAL, CLASS, "getMethod", "(L" + STRING + ";[L" + CLASS + ";)L" + METHOD + ";", false));
        ins.add(new VarInsnNode(ASTORE, 4));
        ins.add(lTryLookupEnd);
        ins.add(new JumpInsnNode(GOTO, lLookupDone));

        ins.add(lCatchLookup);
        ins.add(new FrameNode(F_FULL, p5.length, p5, 1, new Object[] { THROWABLE }));
        ins.add(new InsnNode(POP));

        ins.add(lLookupDone);
        ins.add(new FrameNode(F_SAME, 0, null, 0, null));
        ins.add(new VarInsnNode(ALOAD, 4));
        ins.add(new FieldInsnNode(PUTSTATIC, RH, FBX_ARM_METHOD, "L" + METHOD + ";"));
        ins.add(new InsnNode(ICONST_1));
        ins.add(new FieldInsnNode(PUTSTATIC, RH, FBX_ARM_CHECKED, "Z"));
        // }

        ins.add(lChecked);
        ins.add(new FrameNode(F_FULL, p4.length, p4, 0, new Object[0]));
        ins.add(new FieldInsnNode(GETSTATIC, RH, FBX_ARM_METHOD, "L" + METHOD + ";"));
        ins.add(new VarInsnNode(ASTORE, 4));
        ins.add(new VarInsnNode(ALOAD, 4));
        ins.add(new JumpInsnNode(IFNULL, lFalse));

        // try { return Boolean.TRUE.equals(m.invoke(null, ps, collector, Integer.valueOf(light), Boolean.valueOf(right))); }
        ins.add(lTryInvoke);
        ins.add(new FieldInsnNode(GETSTATIC, BOOLEAN_BOX, "TRUE", "L" + BOOLEAN_BOX + ";"));
        ins.add(new VarInsnNode(ALOAD, 4));
        ins.add(new InsnNode(ACONST_NULL));
        ins.add(new InsnNode(ICONST_4));
        ins.add(new TypeInsnNode(ANEWARRAY, OBJECT));
        ins.add(new InsnNode(DUP));
        ins.add(new InsnNode(ICONST_0));
        ins.add(new VarInsnNode(ALOAD, 0));
        ins.add(new InsnNode(AASTORE));
        ins.add(new InsnNode(DUP));
        ins.add(new InsnNode(ICONST_1));
        ins.add(new VarInsnNode(ALOAD, 1));
        ins.add(new InsnNode(AASTORE));
        ins.add(new InsnNode(DUP));
        ins.add(new InsnNode(ICONST_2));
        ins.add(new VarInsnNode(ILOAD, 2));
        ins.add(new MethodInsnNode(INVOKESTATIC, INTEGER_BOX, "valueOf", "(I)L" + INTEGER_BOX + ";", false));
        ins.add(new InsnNode(AASTORE));
        ins.add(new InsnNode(DUP));
        ins.add(new InsnNode(ICONST_3));
        ins.add(new VarInsnNode(ILOAD, 3));
        ins.add(new MethodInsnNode(INVOKESTATIC, BOOLEAN_BOX, "valueOf", "(Z)L" + BOOLEAN_BOX + ";", false));
        ins.add(new InsnNode(AASTORE));
        ins.add(new MethodInsnNode(INVOKEVIRTUAL, METHOD, "invoke", "(L" + OBJECT + ";[L" + OBJECT + ";)L" + OBJECT + ";", false));
        ins.add(new MethodInsnNode(INVOKEVIRTUAL, BOOLEAN_BOX, "equals", "(L" + OBJECT + ";)Z", false));
        ins.add(lTryInvokeEnd);
        ins.add(new InsnNode(IRETURN));

        ins.add(lCatchInvoke);
        ins.add(new FrameNode(F_FULL, p5.length, p5, 1, new Object[] { THROWABLE }));
        ins.add(new InsnNode(POP));

        ins.add(lFalse);
        ins.add(new FrameNode(F_SAME, 0, null, 0, null));
        ins.add(new InsnNode(ICONST_0));
        ins.add(new InsnNode(IRETURN));

        return mn;
    }

    // ------------------------------------------------------------------
    // 2. fbxskins FirstPersonHandsMixin.fbxskins$begin (idempotent V1 -> V2)
    // ------------------------------------------------------------------
    static void patchFirstPersonHandsMixin(ClassNode cn) {
        MethodNode mn = findMethod(cn, "fbxskins$begin", BEGIN_DESC);
        if (mn == null) {
            throw new IllegalStateException("FirstPersonHandsMixin missing fbxskins$begin" + BEGIN_DESC);
        }
        if (callsMethod(mn, COMPAT, "isGunStack", "(L" + ITEM_STACK + ";)Z")) {
            return;
        }
        AbstractInsnNode head = nextReal(mn.instructions.getFirst());
        if (head == null) {
            throw new IllegalStateException("FirstPersonHandsMixin.fbxskins$begin is empty");
        }
        InsnList ins = new InsnList();
        LabelNode lSuppress = new LabelNode();
        LabelNode lContinue = new LabelNode();

        ins.add(new VarInsnNode(ALOAD, 7));
        ins.add(new MethodInsnNode(INVOKESTATIC, COMPAT, "isGunStack", "(L" + ITEM_STACK + ";)Z", false));
        ins.add(new JumpInsnNode(IFNE, lSuppress));
        ins.add(new MethodInsnNode(INVOKESTATIC, COMPAT, "isLocalPlayerHoldingGun", "()Z", false));
        ins.add(new JumpInsnNode(IFEQ, lContinue));

        ins.add(lSuppress);
        ins.add(new FrameNode(F_SAME, 0, null, 0, null));
        ins.add(new MethodInsnNode(INVOKESTATIC, FIRST_PERSON, "end", "()V", false));
        ins.add(new InsnNode(RETURN));

        ins.add(lContinue);
        ins.add(new FrameNode(F_SAME, 0, null, 0, null));

        mn.instructions.insertBefore(head, ins);
    }

    // ------------------------------------------------------------------
    // 3. fbxskins FirstPerson.hasSolidArmPrePass (idempotent V1 -> V2)
    // ------------------------------------------------------------------
    static void patchFirstPerson(ClassNode cn) {
        MethodNode mn = findMethod(cn, "hasSolidArmPrePass", HAS_SOLID_DESC);
        if (mn == null) {
            throw new IllegalStateException("FirstPerson missing hasSolidArmPrePass" + HAS_SOLID_DESC);
        }
        if (callsMethod(mn, COMPAT, "isGunStack", "(L" + ITEM_STACK + ";)Z")) {
            return;
        }
        AbstractInsnNode anchor = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof FieldInsnNode fi
                    && fi.getOpcode() == GETFIELD
                    && HANDS_STATE.equals(fi.owner)
                    && "isScoping".equals(fi.name)
                    && "Z".equals(fi.desc)) {
                AbstractInsnNode j = nextReal(fi.getNext());
                if (j instanceof JumpInsnNode ji && ji.getOpcode() == IFEQ) {
                    AbstractInsnNode target = nextReal(ji.label);
                    if (target != null) {
                        anchor = target;
                        break;
                    }
                }
            }
        }
        InsnList ins = new InsnList();
        LabelNode lContinue = new LabelNode();
        if (anchor == null) {
            ins.add(new VarInsnNode(ALOAD, 0));
            ins.add(new JumpInsnNode(IFNULL, lContinue));
        }
        ins.add(new VarInsnNode(ALOAD, 0));
        ins.add(new FieldInsnNode(GETFIELD, HANDS_STATE, "mainHandItem", "L" + ITEM_STACK + ";"));
        ins.add(new MethodInsnNode(INVOKESTATIC, COMPAT, "isGunStack", "(L" + ITEM_STACK + ";)Z", false));
        ins.add(new JumpInsnNode(IFEQ, lContinue));
        ins.add(new InsnNode(ICONST_0));
        ins.add(new InsnNode(IRETURN));
        ins.add(lContinue);
        ins.add(new FrameNode(F_SAME, 0, null, 0, null));

        if (anchor != null) {
            mn.instructions.insertBefore(anchor, ins);
        } else {
            mn.instructions.insert(ins);
        }
    }

    // ------------------------------------------------------------------
    // 4. fbxskins SkinRenderer (shouldSkipHeldItems + submit + read)
    // ------------------------------------------------------------------
    static void patchSkinRenderer(ClassNode cn) {
        patchSkinRendererShouldSkipHeldItems(cn);
        patchSkinRendererSubmit(cn);
        patchSkinRendererRead(cn);
    }

    static void patchSkinRendererShouldSkipHeldItems(ClassNode cn) {
        MethodNode mn = findMethod(cn, "shouldSkipHeldItems", SKIP_HELD_DESC);
        if (mn == null) {
            throw new IllegalStateException("SkinRenderer missing shouldSkipHeldItems" + SKIP_HELD_DESC);
        }
        if (callsMethod(mn, COMPAT, "shouldSuppressFirstPersonHeldItem", SKIP_HELD_DESC)) {
            return;
        }
        JumpInsnNode replacesIfEq = null;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && mi.getOpcode() == INVOKEVIRTUAL
                    && WORN.equals(mi.owner)
                    && "replacesBody".equals(mi.name)
                    && "()Z".equals(mi.desc)) {
                AbstractInsnNode j = nextReal(mi.getNext());
                if (j instanceof JumpInsnNode ji && ji.getOpcode() == IFEQ) {
                    replacesIfEq = ji;
                    break;
                }
            }
        }
        if (replacesIfEq == null) {
            throw new IllegalStateException("SkinRenderer.shouldSkipHeldItems replacesBody guard not found");
        }

        FrameNode nextFrame = null;
        for (AbstractInsnNode n = replacesIfEq.getNext(); n != null; n = n.getNext()) {
            if (n instanceof FrameNode fn) {
                nextFrame = fn;
                break;
            }
        }
        if (nextFrame == null) {
            throw new IllegalStateException("SkinRenderer.shouldSkipHeldItems missing FrameNode after replacesBody");
        }
        if (nextFrame.type == F_APPEND
                && nextFrame.local != null
                && nextFrame.local.size() == 1
                && WORN.equals(nextFrame.local.get(0))) {
            nextFrame.type = F_SAME;
            nextFrame.local = null;
            nextFrame.stack = null;
        } else if (nextFrame.type != F_FULL) {
            throw new IllegalStateException("Unexpected FrameNode type=" + nextFrame.type + " in SkinRenderer.shouldSkipHeldItems");
        }

        InsnList ins = new InsnList();
        LabelNode lContinue = new LabelNode();
        ins.add(new VarInsnNode(ALOAD, 0));
        ins.add(new MethodInsnNode(INVOKESTATIC, COMPAT, "shouldSuppressFirstPersonHeldItem", SKIP_HELD_DESC, false));
        ins.add(new JumpInsnNode(IFEQ, lContinue));
        ins.add(new InsnNode(ICONST_1));
        ins.add(new InsnNode(IRETURN));
        ins.add(lContinue);
        ins.add(new FrameNode(F_APPEND, 1, new Object[] { WORN }, 0, null));

        mn.instructions.insert(replacesIfEq, ins);
    }

    static void patchSkinRendererSubmit(ClassNode cn) {
        MethodNode mn = findMethod(cn, "submit", SUBMIT_BODY_DESC);
        if (mn == null) {
            throw new IllegalStateException("SkinRenderer missing submit" + SUBMIT_BODY_DESC);
        }
        if (callsMethod(mn, COMPAT, "shouldSuppressFirstPersonHeldItem", SKIP_HELD_DESC)) {
            return;
        }
        AbstractInsnNode head = nextReal(mn.instructions.getFirst());
        if (head == null) {
            throw new IllegalStateException("SkinRenderer.submit is empty");
        }
        InsnList ins = new InsnList();
        LabelNode lContinue = new LabelNode();
        ins.add(new VarInsnNode(ALOAD, 3));
        ins.add(new MethodInsnNode(INVOKESTATIC, COMPAT, "shouldSuppressFirstPersonHeldItem", SKIP_HELD_DESC, false));
        ins.add(new JumpInsnNode(IFEQ, lContinue));
        ins.add(new InsnNode(RETURN));
        ins.add(lContinue);
        ins.add(new FrameNode(F_SAME, 0, null, 0, null));
        mn.instructions.insertBefore(head, ins);
    }

    static void patchSkinRendererRead(ClassNode cn) {
        MethodNode mn = findMethod(cn, "read", READ_DESC);
        if (mn == null) {
            throw new IllegalStateException("SkinRenderer missing read" + READ_DESC);
        }
        if (callsMethod(mn, COMPAT, "adjustThirdPersonGunPose", ADJUST_3P_DESC)) {
            return;
        }
        List<AbstractInsnNode> returns = new ArrayList<>();
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n.getOpcode() == ARETURN) {
                returns.add(n);
            }
        }
        if (returns.isEmpty()) {
            throw new IllegalStateException("SkinRenderer.read has no ARETURN");
        }
        for (AbstractInsnNode ret : returns) {
            InsnList ins = new InsnList();
            ins.add(new VarInsnNode(ALOAD, 0));
            ins.add(new VarInsnNode(ALOAD, 1));
            ins.add(new VarInsnNode(ALOAD, 2));
            ins.add(new VarInsnNode(ALOAD, 3));
            ins.add(new MethodInsnNode(INVOKESTATIC, COMPAT, "adjustThirdPersonGunPose", ADJUST_3P_DESC, false));
            mn.instructions.insertBefore(ret, ins);
        }
    }

    // ------------------------------------------------------------------
    // Utilities
    // ------------------------------------------------------------------
    static AbstractInsnNode nextReal(AbstractInsnNode n) {
        while (n != null && n.getOpcode() < 0) {
            n = n.getNext();
        }
        return n;
    }

    static boolean callsMethod(MethodNode mn, String owner, String name, String desc) {
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; n = n.getNext()) {
            if (n instanceof MethodInsnNode mi
                    && owner.equals(mi.owner)
                    && name.equals(mi.name)
                    && desc.equals(mi.desc)) {
                return true;
            }
        }
        return false;
    }

    static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode m : cn.methods) {
            if (name.equals(m.name) && desc.equals(m.desc)) {
                return m;
            }
        }
        return null;
    }

    static boolean hasField(ClassNode cn, String name, String desc) {
        for (FieldNode f : cn.fields) {
            if (name.equals(f.name) && desc.equals(f.desc)) {
                return true;
            }
        }
        return false;
    }

    static void replaceMarkerV1WithV2(ClassNode cn) {
        cn.fields.removeIf(f -> MARKER_V1.equals(f.name) && "Z".equals(f.desc));
        if (!hasField(cn, MARKER_V2, "Z")) {
            cn.fields.add(new FieldNode(
                ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC,
                MARKER_V2,
                "Z",
                null,
                1
            ));
        }
    }

    static void checkUniqueMembers(ClassNode cn) {
        Set<String> fields = new HashSet<>();
        for (FieldNode f : cn.fields) {
            if (!fields.add(f.name + ":" + f.desc)) {
                throw new IllegalStateException("DUP_FIELD " + cn.name + "." + f.name + ":" + f.desc);
            }
        }
        Set<String> methods = new HashSet<>();
        for (MethodNode m : cn.methods) {
            if (!methods.add(m.name + m.desc)) {
                throw new IllegalStateException("DUP_METHOD " + cn.name + "." + m.name + m.desc);
            }
        }
    }

    static void verifyClassBytes(String rel, byte[] bytes) throws Exception {
        if (bytes.length < 8) {
            throw new IllegalStateException("TRUNCATED_CLASS " + rel);
        }
        int major = ((bytes[6] & 0xFF) << 8) | (bytes[7] & 0xFF);
        if (major > 69) {
            throw new IllegalStateException("CLASS_MAJOR_GT_69 " + rel + " major=" + major);
        }
        ClassNode vcn = new ClassNode(ASM9);
        new ClassReader(bytes).accept(new CheckClassAdapter(vcn, false), 0);
        new ClassReader(bytes).accept(new CheckClassAdapter(new ClassWriter(0), true), 0);
        checkUniqueMembers(vcn);
        for (MethodNode m : vcn.methods) {
            if ((m.access & (ACC_ABSTRACT | ACC_NATIVE)) != 0
                    || m.instructions == null
                    || m.instructions.size() == 0) {
                continue;
            }
            Analyzer<BasicValue> analyzer = new Analyzer<>(new BasicVerifier());
            analyzer.analyze(vcn.name, m);
        }
    }
}
"""

SYNTHETIC_GEN_SRC = r"""
import java.nio.file.*;
import org.objectweb.asm.*;

public final class GenSyntheticTaczFbx implements Opcodes {
    static final String RH = "com/tacz/guns/util/RenderHelper";
    static final String LP = "net/minecraft/client/player/LocalPlayer";
    static final String ARM = "net/minecraft/world/entity/HumanoidArm";
    static final String PS = "com/mojang/blaze3d/vertex/PoseStack";
    static final String MBS = "com/github/mcmodderanchor/simplebedrockmodel/v1/client/renderer/MultiBufferSource";
    static final String SBM = "com/github/mcmodderanchor/simplebedrockmodel/v1/client/renderer/SubmitNodeMultiBufferSource";
    static final String ER = "net/minecraft/client/renderer/entity/EntityRenderer";
    static final String AR = "net/minecraft/client/renderer/entity/player/AvatarRenderer";
    static final String SNC = "net/minecraft/client/renderer/SubmitNodeCollector";
    static final String COMPAT = "dev/fbxskins/client/OalgoTaczCompat";
    static final String HANDS_MIXIN = "dev/fbxskins/client/mixin/FirstPersonHandsMixin";
    static final String FIRST_PERSON = "dev/fbxskins/client/FirstPerson";
    static final String SKIN_RENDERER = "dev/fbxskins/client/SkinRenderer";
    static final String WORN = SKIN_RENDERER + "$Worn";
    static final String SKIN_POSE_INPUT = "dev/fbxskins/model/SkinPose$Input";
    static final String AVATAR_STATE = "net/minecraft/client/renderer/entity/state/AvatarRenderState";
    static final String PLAYER_STATE = "net/minecraft/client/renderer/state/level/PlayerRenderState";
    static final String HANDS_STATE = "net/minecraft/client/renderer/state/level/FirstPersonHandsAndItemsRenderState";
    static final String PLAYER_MODEL = "net/minecraft/client/model/player/PlayerModel";
    static final String HAND = "net/minecraft/world/InteractionHand";
    static final String ITEM_STACK = "net/minecraft/world/item/ItemStack";
    static final String CI = "org/spongepowered/asm/mixin/injection/callback/CallbackInfo";

    public static void main(String[] args) throws Exception {
        Path taczDir = Path.of(args[0]);
        Path fbxDir = Path.of(args[1]);
        boolean v1Mode = args.length >= 3 && "v1".equals(args[2]);
        write(taczDir, RH + ".class", buildRenderHelper(v1Mode));
        write(fbxDir, HANDS_MIXIN + ".class", buildHandsMixin(v1Mode));
        write(fbxDir, FIRST_PERSON + ".class", buildFirstPerson(v1Mode));
        write(fbxDir, SKIN_RENDERER + ".class", buildSkinRenderer(v1Mode));
        if (v1Mode) {
            write(fbxDir, COMPAT + ".class", buildV1Compat());
        }
    }

    static void write(Path root, String rel, byte[] data) throws Exception {
        Path p = root.resolve(rel);
        Files.createDirectories(p.getParent());
        Files.write(p, data);
    }

    static byte[] buildRenderHelper(boolean v1Mode) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cw.visit(V25, ACC_PUBLIC | ACC_FINAL | ACC_SUPER, RH, null, "java/lang/Object", null);
        if (v1Mode) {
            cw.visitField(ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC, "oalgo$taczFbxHandsV1", "Z", null, 1).visitEnd();
            MethodVisitor h = cw.visitMethod(ACC_PRIVATE | ACC_STATIC, "oalgo$hasActiveFbxSkin", "()Z", null, null);
            h.visitCode();
            h.visitInsn(ICONST_0);
            h.visitInsn(IRETURN);
            h.visitMaxs(0, 0);
            h.visitEnd();
        }

        MethodVisitor m4 = cw.visitMethod(ACC_PUBLIC | ACC_STATIC, "renderFirstPersonArm",
            "(L" + LP + ";L" + ARM + ";L" + PS + ";I)V", null, null);
        m4.visitCode();
        if (v1Mode) {
            Label lOrig = new Label();
            m4.visitMethodInsn(INVOKESTATIC, RH, "oalgo$hasActiveFbxSkin", "()Z", false);
            m4.visitJumpInsn(IFEQ, lOrig);
            m4.visitInsn(RETURN);
            m4.visitLabel(lOrig);
            m4.visitFrame(F_SAME, 0, null, 0, null);
        }
        m4.visitInsn(RETURN);
        m4.visitMaxs(0, 0);
        m4.visitEnd();

        MethodVisitor m5 = cw.visitMethod(ACC_PUBLIC | ACC_STATIC, "renderFirstPersonArm",
            "(L" + LP + ";L" + ARM + ";L" + PS + ";IL" + MBS + ";)V", null, null);
        m5.visitCode();
        Label lEnd = new Label();
        Label lSpecFalse = new Label();
        m5.visitVarInsn(ALOAD, 0);
        m5.visitJumpInsn(IFNULL, lEnd);
        if (v1Mode) {
            Label lV1Cont = new Label();
            m5.visitMethodInsn(INVOKESTATIC, RH, "oalgo$hasActiveFbxSkin", "()Z", false);
            m5.visitJumpInsn(IFEQ, lV1Cont);
            m5.visitInsn(RETURN);
            m5.visitLabel(lV1Cont);
            m5.visitFrame(F_SAME, 0, null, 0, null);
        }
        m5.visitInsn(ACONST_NULL);
        m5.visitTypeInsn(CHECKCAST, ER);
        m5.visitVarInsn(ASTORE, 5);
        m5.visitInsn(ACONST_NULL);
        m5.visitTypeInsn(CHECKCAST, AR);
        m5.visitVarInsn(ASTORE, 6);
        m5.visitVarInsn(ALOAD, 4);
        m5.visitTypeInsn(CHECKCAST, SBM);
        m5.visitMethodInsn(INVOKEVIRTUAL, SBM, "collector", "()L" + SNC + ";", false);
        m5.visitVarInsn(ASTORE, 7);
        m5.visitVarInsn(ALOAD, 7);
        m5.visitJumpInsn(IFNULL, lEnd);
        m5.visitVarInsn(ALOAD, 0);
        m5.visitMethodInsn(INVOKEVIRTUAL, LP, "isSpectator", "()Z", false);
        m5.visitJumpInsn(IFNE, lSpecFalse);
        m5.visitJumpInsn(GOTO, lEnd);
        m5.visitLabel(lSpecFalse);
        m5.visitFrame(F_FULL, 8, new Object[] { LP, ARM, PS, INTEGER, MBS, ER, AR, SNC }, 0, new Object[0]);
        m5.visitInsn(NOP);
        m5.visitLabel(lEnd);
        m5.visitFrame(F_FULL, 5, new Object[] { LP, ARM, PS, INTEGER, MBS }, 0, new Object[0]);
        m5.visitInsn(RETURN);
        m5.visitMaxs(0, 0);
        m5.visitEnd();

        cw.visitEnd();
        return cw.toByteArray();
    }

    static byte[] buildV1Compat() {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cw.visit(V21, ACC_PUBLIC | ACC_FINAL | ACC_SUPER, COMPAT, null, "java/lang/Object", null);
        MethodVisitor mv = cw.visitMethod(ACC_PUBLIC | ACC_STATIC, "isGunStack", "(L" + ITEM_STACK + ";)Z", null, null);
        mv.visitCode();
        mv.visitInsn(ICONST_0);
        mv.visitInsn(IRETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();
        cw.visitEnd();
        return cw.toByteArray();
    }

    static byte[] buildHandsMixin(boolean v1Mode) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cw.visit(V25, ACC_ABSTRACT | ACC_SUPER, HANDS_MIXIN, null, "java/lang/Object", null);
        if (v1Mode) {
            cw.visitField(ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC, "oalgo$taczFbxHandsV1", "Z", null, 1).visitEnd();
        }
        String desc = "(L" + PLAYER_STATE + ";L" + HANDS_STATE + ";FFL" + HAND + ";FL" + ITEM_STACK + ";FL" + PS + ";L" + SNC + ";IL" + CI + ";)V";
        MethodVisitor mv = cw.visitMethod(ACC_PRIVATE, "fbxskins$begin", desc, null, null);
        mv.visitCode();
        Label lElse = new Label();
        mv.visitVarInsn(ALOAD, 1);
        mv.visitFieldInsn(GETFIELD, PLAYER_STATE, "avatarRenderState", "L" + AVATAR_STATE + ";");
        mv.visitVarInsn(ASTORE, 13);
        mv.visitVarInsn(ALOAD, 13);
        mv.visitJumpInsn(IFNULL, lElse);
        mv.visitInsn(RETURN);
        mv.visitLabel(lElse);
        mv.visitFrame(F_APPEND, 1, new Object[] { AVATAR_STATE }, 0, null);
        mv.visitInsn(RETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();
        cw.visitEnd();
        return cw.toByteArray();
    }

    static byte[] buildFirstPerson(boolean v1Mode) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cw.visit(V25, ACC_PUBLIC | ACC_FINAL | ACC_SUPER, FIRST_PERSON, null, "java/lang/Object", null);
        if (v1Mode) {
            cw.visitField(ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC, "oalgo$taczFbxHandsV1", "Z", null, 1).visitEnd();
        }
        MethodVisitor mv = cw.visitMethod(ACC_PUBLIC | ACC_STATIC, "hasSolidArmPrePass", "(L" + HANDS_STATE + ";)Z", null, null);
        mv.visitCode();
        Label lFalse = new Label();
        Label lAfter = new Label();
        mv.visitVarInsn(ALOAD, 0);
        mv.visitJumpInsn(IFNULL, lFalse);
        mv.visitVarInsn(ALOAD, 0);
        mv.visitFieldInsn(GETFIELD, HANDS_STATE, "isScoping", "Z");
        mv.visitJumpInsn(IFEQ, lAfter);
        mv.visitLabel(lFalse);
        mv.visitFrame(F_SAME, 0, null, 0, null);
        mv.visitInsn(ICONST_0);
        mv.visitInsn(IRETURN);
        mv.visitLabel(lAfter);
        mv.visitFrame(F_SAME, 0, null, 0, null);
        mv.visitInsn(ICONST_1);
        mv.visitInsn(IRETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();
        cw.visitEnd();
        return cw.toByteArray();
    }

    static byte[] buildSkinRenderer(boolean v1Mode) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cw.visit(V25, ACC_PUBLIC | ACC_FINAL | ACC_SUPER, SKIN_RENDERER, null, "java/lang/Object", null);
        if (v1Mode) {
            cw.visitField(ACC_PRIVATE | ACC_STATIC | ACC_FINAL | ACC_SYNTHETIC, "oalgo$taczFbxHandsV1", "Z", null, 1).visitEnd();
        }

        MethodVisitor mv = cw.visitMethod(ACC_PUBLIC | ACC_STATIC, "shouldSkipHeldItems", "(L" + AVATAR_STATE + ";)Z", null, null);
        mv.visitCode();
        Label lFalse = new Label();
        Label lTrue = new Label();
        mv.visitInsn(ACONST_NULL);
        mv.visitVarInsn(ASTORE, 1);
        mv.visitVarInsn(ALOAD, 1);
        mv.visitJumpInsn(IFNULL, lFalse);
        mv.visitVarInsn(ALOAD, 1);
        mv.visitMethodInsn(INVOKEVIRTUAL, WORN, "replacesBody", "()Z", false);
        mv.visitJumpInsn(IFEQ, lFalse);
        mv.visitVarInsn(ALOAD, 1);
        mv.visitFieldInsn(GETFIELD, WORN, "occluded", "Z");
        mv.visitJumpInsn(IFEQ, lFalse);
        mv.visitJumpInsn(GOTO, lTrue);
        mv.visitLabel(lFalse);
        mv.visitFrame(F_APPEND, 1, new Object[] { WORN }, 0, null);
        mv.visitInsn(ICONST_0);
        mv.visitInsn(IRETURN);
        mv.visitLabel(lTrue);
        mv.visitFrame(F_SAME, 0, null, 0, null);
        mv.visitInsn(ICONST_1);
        mv.visitInsn(IRETURN);
        mv.visitMaxs(0, 0);
        mv.visitEnd();

        MethodVisitor sub = cw.visitMethod(ACC_STATIC, "submit",
            "(L" + PS + ";L" + SNC + ";IL" + AVATAR_STATE + ";L" + PLAYER_MODEL + ";L" + WORN + ";)V", null, null);
        sub.visitCode();
        Label lSubDone = new Label();
        sub.visitVarInsn(ALOAD, 3);
        sub.visitJumpInsn(IFNULL, lSubDone);
        sub.visitInsn(ICONST_0);
        sub.visitVarInsn(ISTORE, 6);
        sub.visitLabel(lSubDone);
        sub.visitFrame(F_SAME, 0, null, 0, null);
        sub.visitInsn(RETURN);
        sub.visitMaxs(0, 0);
        sub.visitEnd();

        MethodVisitor rd = cw.visitMethod(ACC_PRIVATE | ACC_STATIC, "read",
            "(L" + AVATAR_STATE + ";L" + PLAYER_MODEL + ";L" + WORN + ";)L" + SKIN_POSE_INPUT + ";", null, null);
        rd.visitCode();
        rd.visitTypeInsn(NEW, SKIN_POSE_INPUT);
        rd.visitInsn(DUP);
        rd.visitMethodInsn(INVOKESPECIAL, SKIN_POSE_INPUT, "<init>", "()V", false);
        rd.visitVarInsn(ASTORE, 3);
        rd.visitVarInsn(ALOAD, 3);
        rd.visitInsn(ARETURN);
        rd.visitMaxs(0, 0);
        rd.visitEnd();

        cw.visitEnd();
        return cw.toByteArray();
    }
}
"""


def compile_java(work_dir: Path, asm_cp: str, name: str, source: str) -> tuple[str, str]:
    javac, java = find_java_tools()
    src = work_dir / f"{name}.java"
    src.write_text(source, encoding="utf-8", newline="\n")
    res = subprocess.run(
        [javac, "-proc:none", "-cp", asm_cp, "-d", str(work_dir), str(src)],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"javac failed for {name}:\n{res.stdout}\n{res.stderr}")
    return java, f"{work_dir}{os.pathsep}{asm_cp}"


def compile_compat_class(work_dir: Path) -> Path:
    javac, _ = find_java_tools()
    src_root = work_dir / "compat_src"
    out_root = work_dir / "compat_out"
    src_root.mkdir(parents=True, exist_ok=True)
    out_root.mkdir(parents=True, exist_ok=True)
    java_files: list[str] = []
    for rel, content in COMPAT_STUBS.items():
        p = src_root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8", newline="\n")
        java_files.append(str(p))
    compat_src = src_root / "dev/fbxskins/client/OalgoTaczCompat.java"
    compat_src.parent.mkdir(parents=True, exist_ok=True)
    compat_src.write_text(COMPAT_JAVA_SRC, encoding="utf-8", newline="\n")
    java_files.append(str(compat_src))
    res = subprocess.run(
        [javac, "--release", "21", "-proc:none", "-g:lines", "-d", str(out_root), *java_files],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"javac failed for OalgoTaczCompat:\n{res.stdout}\n{res.stderr}")
    cls = out_root / CLS_FBX_COMPAT
    if not cls.is_file():
        raise RuntimeError(f"Missing compiled {CLS_FBX_COMPAT}")
    return cls


def detect_jar_kind(jar_path: Path) -> str | None:
    if not jar_path.is_file() or jar_path.suffix.lower() != ".jar":
        return None
    try:
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            if CLS_TACZ_RENDER_HELPER in names:
                return "tacz"
            if all(req in names for req in FBX_REQUIRED):
                return "fbx"
    except zipfile.BadZipFile:
        return None
    return None


def collect_targets(raw_paths: list[str]) -> list[tuple[Path, str]]:
    found: list[tuple[Path, str]] = []
    seen: set[Path] = set()
    for raw in raw_paths:
        p = Path(raw)
        cands = [p] if p.is_file() else (sorted(p.glob("*.jar")) if p.is_dir() else [])
        for c in cands:
            rc = c.resolve()
            if rc in seen:
                continue
            kind = detect_jar_kind(rc)
            if kind is not None:
                seen.add(rc)
                found.append((rc, kind))
    return found


def target_classes_for(kind: str) -> tuple[str, ...]:
    if kind == "tacz":
        return (CLS_TACZ_RENDER_HELPER,)
    return (CLS_FBX_COMPAT, CLS_FBX_HANDS_MIXIN, CLS_FBX_FIRST_PERSON, CLS_FBX_SKIN_RENDERER)


def rewrite_jar_with_outputs(jar_path: Path, replacements: dict[str, bytes], additions: dict[str, bytes]) -> None:
    fd, tmp_name = tempfile.mkstemp(prefix=".tacz_fbx_hands_", suffix=".jar", dir=str(jar_path.parent))
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        with zipfile.ZipFile(jar_path, "r") as zin, zipfile.ZipFile(tmp_path, "w") as zout:
            seen: set[str] = set()
            for info in zin.infolist():
                fn = info.filename
                if is_signature_entry(fn) or fn in seen:
                    continue
                seen.add(fn)
                data = b"" if info.is_dir() else replacements.get(fn, zin.read(fn))
                fn_low = fn.lower()
                stored = (
                    info.is_dir()
                    or info.compress_type == zipfile.ZIP_STORED
                    or (
                        (fn_low.startswith("meta-inf/jarjar/") or fn_low.startswith("meta-inf/jars/"))
                        and fn_low.endswith(".jar")
                    )
                )
                out_zi = zipfile.ZipInfo(fn, date_time=info.date_time or FIXED_DT)
                out_zi.external_attr = info.external_attr
                out_zi.create_system = info.create_system
                out_zi.comment = info.comment
                out_zi.compress_type = zipfile.ZIP_STORED if stored else zipfile.ZIP_DEFLATED
                write_zip_entry(zout, out_zi, data)
            for fn in sorted(additions):
                if fn in seen:
                    continue
                seen.add(fn)
                out_zi = zipfile.ZipInfo(fn, date_time=FIXED_DT)
                out_zi.compress_type = zipfile.ZIP_DEFLATED
                write_zip_entry(zout, out_zi, additions[fn])
        verify_zip_integrity(tmp_path)
        atomic_replace(tmp_path, jar_path)
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


def process_one_jar(
    jar_path: Path, kind: str, apply: bool, java: str, cp: str, compat_cls: Path, tmp_root: Path
) -> int:
    in_dir = Path(tempfile.mkdtemp(prefix=f"{kind}_in_", dir=tmp_root))
    out_dir = Path(tempfile.mkdtemp(prefix=f"{kind}_out_", dir=tmp_root))
    target_cls = target_classes_for(kind)
    with zipfile.ZipFile(jar_path, "r") as zf:
        names = set(zf.namelist())
        for rel in target_cls:
            if rel in names:
                dst = in_dir / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(zf.read(rel))

    mode = "apply" if apply else "check"
    res = subprocess.run(
        [java, "-cp", cp, "PatchTaczFbxHands", kind, mode, str(in_dir), str(out_dir), str(compat_cls)],
        capture_output=True,
        text=True,
    )
    if res.returncode not in (0, 1) or (apply and res.returncode != 0):
        raise RuntimeError(
            f"PatchTaczFbxHands failed ({kind} {mode}) on {jar_path.name} rc={res.returncode}:\n"
            f"{res.stdout}\n{res.stderr}"
        )

    if not apply:
        if res.returncode == 0:
            print(f"OK ({kind}): {jar_path}")
            return 0
        print(f"PENDING ({kind}): {jar_path} ({res.stdout.strip()})")
        return 1

    replacements: dict[str, bytes] = {}
    additions: dict[str, bytes] = {}
    with zipfile.ZipFile(jar_path, "r") as zf:
        existing_names = set(zf.namelist())
        has_sigs = any(is_signature_entry(n) for n in existing_names)
    for rel in target_cls:
        out_file = out_dir / rel
        if out_file.is_file():
            if rel in existing_names:
                replacements[rel] = out_file.read_bytes()
            else:
                additions[rel] = out_file.read_bytes()

    if not replacements and not additions and not has_sigs:
        print(f"ALREADY_PATCHED ({kind}): {jar_path}")
        return 0

    rewrite_jar_with_outputs(jar_path, replacements, additions)
    print(f"PATCHED ({kind}): {jar_path} (replaced={len(replacements)}, added={len(additions)})")
    return 0


def check_jar_invariants(jar_path: Path, expected_classes: tuple[str, ...]) -> None:
    verify_zip_integrity(jar_path)
    with zipfile.ZipFile(jar_path, "r") as zf:
        infos = zf.infolist()
        names = [i.filename for i in infos]
        if len(names) != len(set(names)):
            raise RuntimeError(f"Duplicate entries in {jar_path.name}")
        sigs = [n for n in names if is_signature_entry(n)]
        if sigs:
            raise RuntimeError(f"Signatures remain in {jar_path.name}: {sigs}")
        for i in infos:
            fn_low = i.filename.lower()
            if (fn_low.startswith("meta-inf/jarjar/") or fn_low.startswith("meta-inf/jars/")) and fn_low.endswith(".jar"):
                if i.compress_type != zipfile.ZIP_STORED:
                    raise RuntimeError(f"Nested JAR not ZIP_STORED: {i.filename}")
        for cls in expected_classes:
            data = zf.read(cls)
            major = struct.unpack_from(">H", data, 6)[0]
            if major > 69:
                raise RuntimeError(f"{cls} major={major} > 69")


def build_synthetic_jar(jar_path: Path, classes_dir: Path, include_sig: bool, include_jij: bool) -> None:
    with zipfile.ZipFile(jar_path, "w") as zf:
        for p in sorted(classes_dir.rglob("*.class")):
            rel = p.relative_to(classes_dir).as_posix()
            zi = zipfile.ZipInfo(rel, date_time=FIXED_DT)
            zi.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(zi, p.read_bytes())
        if include_sig:
            for sig in ("META-INF/TEST.SF", "META-INF/TEST.RSA"):
                zi = zipfile.ZipInfo(sig, date_time=FIXED_DT)
                zi.compress_type = zipfile.ZIP_DEFLATED
                zf.writestr(zi, b"dummy-sig")
        if include_jij:
            zi = zipfile.ZipInfo("META-INF/jarjar/nested.jar", date_time=FIXED_DT)
            zi.compress_type = zipfile.ZIP_STORED
            zf.writestr(zi, b"PK\x05\x06" + b"\x00" * 18)


def run_self_test(asm_dir: str | None) -> int:
    asm_cp = find_asm_classpath(asm_dir)
    with tempfile.TemporaryDirectory(prefix="tacz_fbx_hands_st_") as td:
        tmp = Path(td)
        compat_cls = compile_compat_class(tmp)
        java, cp = compile_java(tmp, asm_cp, "PatchTaczFbxHands", JAVA_PATCHER_SRC)
        _, gen_cp = compile_java(tmp, asm_cp, "GenSyntheticTaczFbx", SYNTHETIC_GEN_SRC)

        # Raw -> V2 round-trip + idempotency + determinism
        tacz_cls = tmp / "syn_tacz"
        fbx_cls = tmp / "syn_fbx"
        tacz_cls.mkdir()
        fbx_cls.mkdir()
        subprocess.run([java, "-cp", gen_cp, "GenSyntheticTaczFbx", str(tacz_cls), str(fbx_cls)], check=True)

        tacz_a = tmp / "tacz_a.jar"
        tacz_b = tmp / "tacz_b.jar"
        fbx_a = tmp / "fbx_a.jar"
        fbx_b = tmp / "fbx_b.jar"
        build_synthetic_jar(tacz_a, tacz_cls, include_sig=True, include_jij=True)
        shutil.copy2(tacz_a, tacz_b)
        build_synthetic_jar(fbx_a, fbx_cls, include_sig=True, include_jij=True)
        shutil.copy2(fbx_a, fbx_b)

        for jar, kind in ((tacz_a, "tacz"), (fbx_a, "fbx")):
            pre = process_one_jar(jar, kind, False, java, cp, compat_cls, tmp)
            if pre != 1:
                raise RuntimeError(f"Expected pre-check=1 for {kind}, got {pre}")
            process_one_jar(jar, kind, True, java, cp, compat_cls, tmp)
            post = process_one_jar(jar, kind, False, java, cp, compat_cls, tmp)
            if post != 0:
                raise RuntimeError(f"Expected post-check=0 for {kind}, got {post}")
            h1 = sha256_file(jar)
            process_one_jar(jar, kind, True, java, cp, compat_cls, tmp)
            h2 = sha256_file(jar)
            if h1 != h2:
                raise RuntimeError(f"Non-idempotent apply on {kind}: {h1} != {h2}")
            check_jar_invariants(jar, target_classes_for(kind))

        process_one_jar(tacz_b, "tacz", True, java, cp, compat_cls, tmp)
        process_one_jar(fbx_b, "fbx", True, java, cp, compat_cls, tmp)
        det_tacz = sha256_file(tacz_a) == sha256_file(tacz_b)
        det_fbx = sha256_file(fbx_a) == sha256_file(fbx_b)
        if not (det_tacz and det_fbx):
            raise RuntimeError(f"Non-deterministic output: tacz={det_tacz} fbx={det_fbx}")

        # V1 -> V2 upgrade test
        tacz_v1_cls = tmp / "syn_tacz_v1"
        fbx_v1_cls = tmp / "syn_fbx_v1"
        tacz_v1_cls.mkdir()
        fbx_v1_cls.mkdir()
        subprocess.run([java, "-cp", gen_cp, "GenSyntheticTaczFbx", str(tacz_v1_cls), str(fbx_v1_cls), "v1"], check=True)
        tacz_v1 = tmp / "tacz_v1.jar"
        fbx_v1 = tmp / "fbx_v1.jar"
        build_synthetic_jar(tacz_v1, tacz_v1_cls, include_sig=False, include_jij=True)
        build_synthetic_jar(fbx_v1, fbx_v1_cls, include_sig=False, include_jij=True)
        for jar, kind in ((tacz_v1, "tacz"), (fbx_v1, "fbx")):
            if process_one_jar(jar, kind, False, java, cp, compat_cls, tmp) != 1:
                raise RuntimeError(f"Expected V1 pre-check=1 for {kind}")
            process_one_jar(jar, kind, True, java, cp, compat_cls, tmp)
            if process_one_jar(jar, kind, False, java, cp, compat_cls, tmp) != 0:
                raise RuntimeError(f"Expected V1->V2 post-check=0 for {kind}")
            check_jar_invariants(jar, target_classes_for(kind))

        print("SELF_TEST_PASS IDEM=True DET=True V1_UPGRADE=True SIG_STRIP=True JIJ_STORED=True")
        return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Read-only check (exit 0=patched, 1=pending)")
    mode.add_argument("--apply", action="store_true", help="Apply patch idempotently")
    mode.add_argument("--self-test", action="store_true", help="Run synthetic round-trip + V1->V2 upgrade self-test")
    ap.add_argument("targets", nargs="*", help="JAR file(s) or mods directory")
    ap.add_argument("--asm-dir", default=None, help="Optional OW2 ASM 9.x directory")
    args = ap.parse_args()

    try:
        if args.self_test:
            return run_self_test(args.asm_dir)
        if not args.targets:
            print("ERROR: at least one JAR or directory is required for --check/--apply", file=sys.stderr)
            return 2
        targets = collect_targets(args.targets)
        if not targets:
            print(f"ERROR: no TaCZ RenderHelper or fbxskins JAR found in {args.targets}", file=sys.stderr)
            return 2
        asm_cp = find_asm_classpath(args.asm_dir)
        with tempfile.TemporaryDirectory(prefix="tacz_fbx_hands_") as td:
            tmp = Path(td)
            compat_cls = compile_compat_class(tmp)
            java, cp = compile_java(tmp, asm_cp, "PatchTaczFbxHands", JAVA_PATCHER_SRC)
            rc = 0
            for jar_path, kind in targets:
                rc = max(rc, process_one_jar(jar_path, kind, args.apply, java, cp, compat_cls, tmp))
            return rc
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
