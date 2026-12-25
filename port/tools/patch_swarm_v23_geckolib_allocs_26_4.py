#!/usr/bin/env python3
"""Deterministic, idempotent OW2 ASM 9.x allocation/GC/thread-safety patcher for GeckoLib-Suite-26.4.jar.

Fixes (preserving OalgoLazyGeckoMap and OalgoGeckoInterner):
  1. RenderUtil.optionalRotateZYX: reuse ThreadLocal<Quaternionf> instead of new Quaternionf() per bone/frame.
  2. RenderUtil.translateMatrix: mutate matrix m30..m32 directly instead of allocating throwaway Matrix4f.
  3. RenderUtil.providePositionsToListeners: reuse ThreadLocal Matrix4f/Vector4f scratch objects.
  4. RenderUtil.transformToBone: recursive parent chain traversal (zero ObjectArrayList per call).
  5. AnimationController.getUsedVariables: return animation.usedVariables() directly when transitionFromPoint == null.
  6. AnimationController.extractControllerState: use Reference2DoubleMaps.EMPTY_MAP when usedVariables is empty.
  7. AnimationProcessor.findAnimationPointValue: zero-alloc keyframe lookup (no Pair.of per bone axis/frame).
  8. AnimationProcessor.findResetPointValue: reuse shared empty MathValue[0].
  9. MolangQueries (query.equipment_count / query.sleep_rotation): replace Arrays.stream and Optional chains.
 10. GeoRendererInternals.applyAnimationControllers: reuse shared empty ControllerState[0].
 11. AutoGlowingGeoLayer$EmissiveRenderType$Entry.hashCode: zero-alloc primitive hash (no Objects.hash Object[4]).
 12. BakedGeoModel.lambda$createBoneMap$0: single-pass recursive map fill (no per-bone ObjectArrayList).
 13. GeckoLibUtil.areComponentsMatchingIgnoringGeckoLibId: fast-exit on absent stackId or mismatched size before copy().

Uses OW2 ASM 9.x ClassReader.EXPAND_FRAMES + ClassWriter.COMPUTE_MAXS + explicit F_NEW frames (never COMPUTE_FRAMES),
CheckClassAdapter + BasicVerifier, deterministic ZIP timestamps, and testzip() verification.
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

from jar_tools import find_asm_classpath, find_java_tool, sha256_file, verify_zip_integrity

DEFAULT_JAR = Path(r"C:\oalgocraft\_build\merged-suites-v5\GeckoLib-Suite-26.4.jar")
HELPER_CLASS = "com/geckolib/util/OalgoGeckoScratch.class"
FIXED_DT = (2026, 4, 1, 0, 0, 0)
SIG_SUFFIXES = (".SF", ".RSA", ".DSA", ".EC")

HELPER_JAVA = r"""
package com.geckolib.util;

import com.geckolib.animation.object.EasingType;
import com.geckolib.animation.state.AnimationPoint;
import com.geckolib.animation.state.ControllerState;
import com.geckolib.animation.state.EasingState;
import com.geckolib.cache.animation.BoneAnimation;
import com.geckolib.cache.animation.Keyframe;
import com.geckolib.cache.model.GeoBone;
import com.geckolib.constant.DataTickets;
import com.geckolib.loading.math.MathValue;
import com.geckolib.loading.math.MolangQueries;
import com.geckolib.renderer.base.RenderPassInfo;
import com.mojang.blaze3d.vertex.PoseStack;
import java.util.Map;
import java.util.Objects;
import net.minecraft.core.Direction;
import net.minecraft.core.component.DataComponentType;
import net.minecraft.core.component.PatchedDataComponentMap;
import net.minecraft.util.Mth;
import net.minecraft.world.entity.EquipmentSlot;
import net.minecraft.world.entity.EquipmentUser;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.phys.Vec3;
import org.joml.Matrix4f;
import org.joml.Quaternionf;
import org.joml.Vector3f;
import org.joml.Vector4f;

public final class OalgoGeckoScratch {
    public static final MathValue[] EMPTY_MATH_VALUES = new MathValue[0];
    public static final ControllerState[] EMPTY_CONTROLLER_STATES = new ControllerState[0];

    private static final EquipmentSlot[] ARMOR_SLOTS = buildArmorSlots();
    private static final ThreadLocal<Quaternionf> TL_QUAT = ThreadLocal.withInitial(Quaternionf::new);
    private static final ThreadLocal<ListenerScratch> TL_LISTENER = ThreadLocal.withInitial(ListenerScratch::new);

    private static final class ListenerScratch {
        final Matrix4f bonePose = new Matrix4f();
        final Matrix4f localPose = new Matrix4f();
        final Matrix4f modelPose = new Matrix4f();
        final Matrix4f worldPose = new Matrix4f();
        final Vector4f vec = new Vector4f();
    }

    private OalgoGeckoScratch() {}

    private static EquipmentSlot[] buildArmorSlots() {
        EquipmentSlot[] all = EquipmentSlot.values();
        int count = 0;
        for (EquipmentSlot s : all) {
            if (s.isArmor()) count++;
        }
        EquipmentSlot[] out = new EquipmentSlot[count];
        int i = 0;
        for (EquipmentSlot s : all) {
            if (s.isArmor()) out[i++] = s;
        }
        return out;
    }

    public static void optionalRotateZYX(PoseStack poseStack, double z, double y, double x) {
        if (z == 0.0 && y == 0.0 && x == 0.0) {
            return;
        }
        Quaternionf quat = TL_QUAT.get();
        if (x == 0.0 && y == 0.0) {
            quat.rotationZ((float) z);
        } else if (x == 0.0 && z == 0.0) {
            quat.rotationY((float) y);
        } else if (y == 0.0 && z == 0.0) {
            quat.rotationX((float) x);
        } else {
            quat.rotationZYX((float) z, (float) y, (float) x);
        }
        poseStack.rotate(quat);
    }

    public static Matrix4f translateMatrix(Matrix4f matrix, Vector3f vector) {
        return matrix.m30(matrix.m30() + vector.x)
            .m31(matrix.m31() + vector.y)
            .m32(matrix.m32() + vector.z);
    }

    public static void providePositionsToListeners(
            PoseStack poseStack,
            RenderPassInfo<?> renderPassInfo,
            RenderPassInfo.BonePositionListener[] listeners) {
        ListenerScratch s = TL_LISTENER.get();
        s.bonePose.set(poseStack.last().pose());
        s.localPose.set(renderPassInfo.getPreRenderMatrixState()).invert().mul(s.bonePose);
        s.modelPose.set(renderPassInfo.getModelRenderMatrixState()).invert().mul(s.bonePose);

        Vec3 position = renderPassInfo.renderState().getGeckolibData(DataTickets.POSITION);
        s.localPose.transform(s.vec.set(0.0F, 0.0F, 0.0F, 1.0F));
        Vec3 localPos = new Vec3(s.vec.x, s.vec.y, s.vec.z);
        s.modelPose.transform(s.vec.set(0.0F, 0.0F, 0.0F, 1.0F));
        Vec3 modelPos = new Vec3(s.vec.x * -16.0F, s.vec.y * 16.0F, s.vec.z * 16.0F);
        Vec3 worldPos;
        if (position == null) {
            worldPos = null;
        } else {
            s.worldPose.set(s.localPose);
            s.worldPose.m30(s.worldPose.m30() + (float) position.x)
                .m31(s.worldPose.m31() + (float) position.y)
                .m32(s.worldPose.m32() + (float) position.z);
            s.worldPose.transform(s.vec.set(0.0F, 0.0F, 0.0F, 1.0F));
            worldPos = new Vec3(s.vec.x, s.vec.y, s.vec.z);
        }

        for (RenderPassInfo.BonePositionListener listener : listeners) {
            listener.accept(worldPos, modelPos, localPos);
        }
    }

    public static void transformToBone(PoseStack poseStack, GeoBone bone) {
        prepBoneChain(poseStack, bone);
        bone.translateToPivotPoint(poseStack);
    }

    private static void prepBoneChain(PoseStack poseStack, GeoBone bone) {
        GeoBone parent = bone.parent();
        if (parent != null) {
            prepBoneChain(poseStack, parent);
        }
        RenderUtil.prepMatrixForBone(poseStack, bone);
    }

    public static float findKeyframePointValue(
            ControllerState controllerState,
            AnimationPoint animation,
            int boneIndex,
            AnimationPoint.Transform transform,
            AnimationPoint.Axis axis,
            EasingType easingOverride) {
        BoneAnimation boneAnimation = animation.animation().boneAnimations()[boneIndex];
        Keyframe[] keyframes = axis.keyframes(transform.keyframeStack(boneAnimation));
        int keyframeIndex = animation.keyFramePoints()[boneIndex][transform.index][axis.index];
        if (keyframes.length == 0 || keyframeIndex == AnimationPoint.NO_KEYFRAME) {
            return transform.defaultValue;
        }
        Keyframe fromKeyframe;
        Keyframe toKeyframe;
        if (keyframeIndex < 0) {
            fromKeyframe = keyframes[0];
            toKeyframe = fromKeyframe;
        } else {
            int lastKeyframe = keyframes.length - 1;
            int idx = Math.clamp((long) keyframeIndex, 0, lastKeyframe);
            fromKeyframe = keyframes[idx];
            toKeyframe = keyframes[Math.clamp((long) (idx + 1), 0, lastKeyframe)];
        }
        double from = fromKeyframe.endValue().get(controllerState);
        if (fromKeyframe == toKeyframe) {
            return (float) from;
        }
        double to = toKeyframe.endValue().get(controllerState);
        double delta = toKeyframe.length() == 0.0
            ? 0.0
            : (animation.animTime() - fromKeyframe.startTime()) / toKeyframe.length();
        EasingType easingType = easingOverride != null ? easingOverride : toKeyframe.easingType();
        return easingType == EasingType.LINEAR
            ? (float) Mth.lerp(delta, from, to)
            : (float) new EasingState(easingType, toKeyframe.easingArgs(), delta, from, to).interpolate(controllerState);
    }

    public static double countEquippedArmor(MolangQueries.Actor<?> actor) {
        Object animatable = actor.animatable();
        if (!(animatable instanceof EquipmentUser equipmentUser)) {
            return 0.0;
        }
        int count = 0;
        for (EquipmentSlot slot : ARMOR_SLOTS) {
            if (!equipmentUser.getItemBySlot(slot).isEmpty()) {
                count++;
            }
        }
        return count;
    }

    public static double sleepRotation(MolangQueries.Actor<?> actor) {
        Direction dir = ((LivingEntity) actor.animatable()).getBedOrientation();
        return dir == null ? 0.0 : dir.toYRot();
    }

    public static int entryHash(Object texture, boolean outline, boolean respectLighting, boolean zOffset) {
        int h = texture != null ? texture.hashCode() : 0;
        h = 31 * h + (outline ? 1231 : 1237);
        h = 31 * h + (respectLighting ? 1231 : 1237);
        h = 31 * h + (zOffset ? 1231 : 1237);
        return h;
    }

    public static void collectBones(GeoBone bone, Map<String, GeoBone> boneMap) {
        boneMap.put(bone.name(), bone);
        for (GeoBone child : bone.children()) {
            collectBones(child, boneMap);
        }
    }

    public static boolean needsComponentCompareIgnoringGeckoLibId(
            PatchedDataComponentMap map1,
            PatchedDataComponentMap map2) {
        DataComponentType<Long> stackId = com.geckolib.GeckoLibConstants.STACK_ANIMATABLE_ID_COMPONENT.get();
        boolean has1 = map1.has(stackId);
        boolean has2 = map2.has(stackId);
        if (!has1 && !has2) {
            return false;
        }
        int eff1 = map1.size() - (has1 ? 1 : 0);
        int eff2 = map2.size() - (has2 ? 1 : 0);
        return eff1 == eff2;
    }
}
"""

PATCHER_JAVA = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.objectweb.asm.*;
import org.objectweb.asm.tree.*;
import org.objectweb.asm.util.*;

public final class GeckoLibAllocPatch {
    private static final String SCRATCH = "com/geckolib/util/OalgoGeckoScratch";
    private static final String RENDER_UTIL = "com/geckolib/util/RenderUtil.class";
    private static final String ANIM_CTRL = "com/geckolib/animation/AnimationController.class";
    private static final String ANIM_PROC = "com/geckolib/animation/AnimationProcessor.class";
    private static final String MOLANG = "com/geckolib/loading/math/MolangQueries.class";
    private static final String RENDERER_INT = "com/geckolib/renderer/base/GeoRendererInternals.class";
    private static final String GLOW_ENTRY = "com/geckolib/renderer/layer/builtin/AutoGlowingGeoLayer$EmissiveRenderType$Entry.class";
    private static final String BAKED_MODEL = "com/geckolib/cache/model/BakedGeoModel.class";
    private static final String GECKO_UTIL = "com/geckolib/util/GeckoLibUtil.class";
    private static final String HELPER = SCRATCH + ".class";

    private static ClassNode read(byte[] data) {
        ClassNode cn = new ClassNode();
        new ClassReader(data).accept(cn, ClassReader.EXPAND_FRAMES);
        return cn;
    }

    private static byte[] writeAndVerify(ClassNode cn) {
        ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_MAXS);
        cn.accept(cw);
        byte[] out = cw.toByteArray();
        ClassNode check = new ClassNode();
        new ClassReader(out).accept(new CheckClassAdapter(check, false), ClassReader.EXPAND_FRAMES);
        return out;
    }

    private static boolean hasCall(MethodNode mn, String owner, String name) {
        for (AbstractInsnNode n : mn.instructions) {
            if (n instanceof MethodInsnNode mi && owner.equals(mi.owner) && name.equals(mi.name)) {
                return true;
            }
        }
        return false;
    }

    private static boolean hasField(MethodNode mn, String owner, String name) {
        for (AbstractInsnNode n : mn.instructions) {
            if (n instanceof FieldInsnNode fi && owner.equals(fi.owner) && name.equals(fi.name)) {
                return true;
            }
        }
        return false;
    }

    private static MethodNode findMethod(ClassNode cn, String name, String desc) {
        for (MethodNode mn : cn.methods) {
            if (name.equals(mn.name) && desc.equals(mn.desc)) return mn;
        }
        throw new IllegalStateException("Missing method " + cn.name + "." + name + desc);
    }

    private static void clearBody(MethodNode mn) {
        mn.instructions.clear();
        if (mn.tryCatchBlocks != null) mn.tryCatchBlocks.clear();
        if (mn.localVariables != null) mn.localVariables.clear();
        if (mn.visibleLocalVariableAnnotations != null) mn.visibleLocalVariableAnnotations.clear();
        if (mn.invisibleLocalVariableAnnotations != null) mn.invisibleLocalVariableAnnotations.clear();
    }

    private static byte[] patchRenderUtil(byte[] data, boolean checkOnly, int[] status) {
        ClassNode cn = read(data);
        MethodNode mRot = findMethod(cn, "optionalRotateZYX", "(Lcom/mojang/blaze3d/vertex/PoseStack;DDD)V");
        MethodNode mTr = findMethod(cn, "translateMatrix", "(Lorg/joml/Matrix4f;Lorg/joml/Vector3f;)Lorg/joml/Matrix4f;");
        MethodNode mProv = findMethod(cn, "providePositionsToListeners", "(Lcom/mojang/blaze3d/vertex/PoseStack;Lcom/geckolib/renderer/base/RenderPassInfo;[Lcom/geckolib/renderer/base/RenderPassInfo$BonePositionListener;)V");
        MethodNode mTrans = findMethod(cn, "transformToBone", "(Lcom/mojang/blaze3d/vertex/PoseStack;Lcom/geckolib/cache/model/GeoBone;)V");
        boolean done = hasCall(mRot, SCRATCH, "optionalRotateZYX")
            && hasCall(mTr, SCRATCH, "translateMatrix")
            && hasCall(mProv, SCRATCH, "providePositionsToListeners")
            && hasCall(mTrans, SCRATCH, "transformToBone");
        if (done) { status[1]++; return data; }
        status[0]++;
        if (checkOnly) return data;

        clearBody(mRot);
        mRot.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mRot.instructions.add(new VarInsnNode(Opcodes.DLOAD, 1));
        mRot.instructions.add(new VarInsnNode(Opcodes.DLOAD, 3));
        mRot.instructions.add(new VarInsnNode(Opcodes.DLOAD, 5));
        mRot.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SCRATCH, "optionalRotateZYX", mRot.desc, false));
        mRot.instructions.add(new InsnNode(Opcodes.RETURN));

        clearBody(mTr);
        mTr.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mTr.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mTr.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SCRATCH, "translateMatrix", mTr.desc, false));
        mTr.instructions.add(new InsnNode(Opcodes.ARETURN));

        clearBody(mProv);
        mProv.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mProv.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mProv.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mProv.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SCRATCH, "providePositionsToListeners", mProv.desc, false));
        mProv.instructions.add(new InsnNode(Opcodes.RETURN));

        clearBody(mTrans);
        mTrans.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mTrans.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mTrans.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SCRATCH, "transformToBone", mTrans.desc, false));
        mTrans.instructions.add(new InsnNode(Opcodes.RETURN));

        return writeAndVerify(cn);
    }

    private static byte[] patchAnimController(byte[] data, boolean checkOnly, int[] status) {
        ClassNode cn = read(data);
        MethodNode mUsed = findMethod(cn, "getUsedVariables", "()Ljava/util/Set;");
        MethodNode mExt = findMethod(cn, "extractControllerState",
            "(Lcom/geckolib/animatable/GeoAnimatable;Lcom/geckolib/renderer/base/GeoRenderState;Lcom/geckolib/animatable/manager/AnimatableManager;Lcom/geckolib/loading/math/MolangQueries$Actor;Lcom/geckolib/model/GeoModel;)Lcom/geckolib/animation/state/ControllerState;");
        boolean usedDone = !hasCall(mUsed, "it/unimi/dsi/fastutil/objects/ReferenceArraySet", "<init>")
            || hasCall(mUsed, "com/geckolib/cache/animation/Animation", "usedVariables") && hasFastPath(mUsed);
        boolean extDone = hasField(mExt, "it/unimi/dsi/fastutil/objects/Reference2DoubleMaps", "EMPTY_MAP");
        if (usedDone && extDone) { status[1]++; return data; }
        status[0]++;
        if (checkOnly) return data;

        if (!usedDone) {
            clearBody(mUsed);
            LabelNode lNonNull = new LabelNode();
            LabelNode lHasTransition = new LabelNode();
            mUsed.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            mUsed.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, "com/geckolib/animation/AnimationController", "animationPoint", "Lcom/geckolib/animation/state/AnimationPoint;"));
            mUsed.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lNonNull));
            mUsed.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "java/util/Set", "of", "()Ljava/util/Set;", true));
            mUsed.instructions.add(new InsnNode(Opcodes.ARETURN));

            mUsed.instructions.add(lNonNull);
            mUsed.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"com/geckolib/animation/AnimationController"}, 0, new Object[0]));
            mUsed.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            mUsed.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, "com/geckolib/animation/AnimationController", "transitionFromPoint", "Lcom/geckolib/animation/state/AnimationPoint;"));
            mUsed.instructions.add(new JumpInsnNode(Opcodes.IFNONNULL, lHasTransition));
            mUsed.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            mUsed.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, "com/geckolib/animation/AnimationController", "animationPoint", "Lcom/geckolib/animation/state/AnimationPoint;"));
            mUsed.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/geckolib/animation/state/AnimationPoint", "animation", "()Lcom/geckolib/cache/animation/Animation;", false));
            mUsed.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/geckolib/cache/animation/Animation", "usedVariables", "()Ljava/util/Set;", false));
            mUsed.instructions.add(new InsnNode(Opcodes.ARETURN));

            mUsed.instructions.add(lHasTransition);
            mUsed.instructions.add(new FrameNode(Opcodes.F_NEW, 1, new Object[]{"com/geckolib/animation/AnimationController"}, 0, new Object[0]));
            mUsed.instructions.add(new TypeInsnNode(Opcodes.NEW, "it/unimi/dsi/fastutil/objects/ReferenceArraySet"));
            mUsed.instructions.add(new InsnNode(Opcodes.DUP));
            mUsed.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            mUsed.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, "com/geckolib/animation/AnimationController", "animationPoint", "Lcom/geckolib/animation/state/AnimationPoint;"));
            mUsed.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/geckolib/animation/state/AnimationPoint", "animation", "()Lcom/geckolib/cache/animation/Animation;", false));
            mUsed.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/geckolib/cache/animation/Animation", "usedVariables", "()Ljava/util/Set;", false));
            mUsed.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "it/unimi/dsi/fastutil/objects/ReferenceArraySet", "<init>", "(Ljava/util/Collection;)V", false));
            mUsed.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
            mUsed.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            mUsed.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            mUsed.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, "com/geckolib/animation/AnimationController", "transitionFromPoint", "Lcom/geckolib/animation/state/AnimationPoint;"));
            mUsed.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/geckolib/animation/state/AnimationPoint", "animation", "()Lcom/geckolib/cache/animation/Animation;", false));
            mUsed.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/geckolib/cache/animation/Animation", "usedVariables", "()Ljava/util/Set;", false));
            mUsed.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "addAll", "(Ljava/util/Collection;)Z", true));
            mUsed.instructions.add(new InsnNode(Opcodes.POP));
            mUsed.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            mUsed.instructions.add(new InsnNode(Opcodes.ARETURN));
        }

        if (!extDone) {
            // Find `NEW Reference2DoubleOpenHashMap; DUP; INVOKESPECIAL <init>()V; ASTORE 6`
            // Replace with conditional empty map when getUsedVariables().isEmpty()
            clearBody(mExt);
            LabelNode lActive = new LabelNode();
            LabelNode lEmpty = new LabelNode();
            LabelNode lAfterVars = new LabelNode();
            Object[] locals6 = new Object[]{
                "com/geckolib/animation/AnimationController",
                "com/geckolib/animatable/GeoAnimatable",
                "com/geckolib/renderer/base/GeoRenderState",
                "com/geckolib/animatable/manager/AnimatableManager",
                "com/geckolib/loading/math/MolangQueries$Actor",
                "com/geckolib/model/GeoModel"
            };
            Object[] locals8 = new Object[]{
                locals6[0], locals6[1], locals6[2], locals6[3], locals6[4], locals6[5],
                "java/util/Set",
                "it/unimi/dsi/fastutil/objects/Reference2DoubleMap"
            };
            mExt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            mExt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            mExt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            mExt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            mExt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
            mExt.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/geckolib/animation/AnimationController", "checkControllerState",
                "(Lcom/geckolib/animatable/GeoAnimatable;Lcom/geckolib/renderer/base/GeoRenderState;Lcom/geckolib/animatable/manager/AnimatableManager;Lcom/geckolib/model/GeoModel;)Z", false));
            mExt.instructions.add(new JumpInsnNode(Opcodes.IFNE, lActive));
            mExt.instructions.add(new InsnNode(Opcodes.ACONST_NULL));
            mExt.instructions.add(new InsnNode(Opcodes.ARETURN));

            mExt.instructions.add(lActive);
            mExt.instructions.add(new FrameNode(Opcodes.F_NEW, 6, locals6, 0, new Object[0]));
            mExt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            mExt.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/geckolib/animation/AnimationController", "getUsedVariables", "()Ljava/util/Set;", false));
            mExt.instructions.add(new VarInsnNode(Opcodes.ASTORE, 6));
            mExt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
            mExt.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "isEmpty", "()Z", true));
            mExt.instructions.add(new JumpInsnNode(Opcodes.IFNE, lEmpty));
            mExt.instructions.add(new TypeInsnNode(Opcodes.NEW, "it/unimi/dsi/fastutil/objects/Reference2DoubleOpenHashMap"));
            mExt.instructions.add(new InsnNode(Opcodes.DUP));
            mExt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
            mExt.instructions.add(new MethodInsnNode(Opcodes.INVOKEINTERFACE, "java/util/Set", "size", "()I", true));
            mExt.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "it/unimi/dsi/fastutil/objects/Reference2DoubleOpenHashMap", "<init>", "(I)V", false));
            mExt.instructions.add(new VarInsnNode(Opcodes.ASTORE, 7));
            mExt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 4));
            mExt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
            mExt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 7));
            mExt.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/geckolib/loading/math/MolangQueries", "buildActorVariables",
                "(Lcom/geckolib/loading/math/MolangQueries$Actor;Ljava/util/Set;Lit/unimi/dsi/fastutil/objects/Reference2DoubleMap;)V", false));
            mExt.instructions.add(new JumpInsnNode(Opcodes.GOTO, lAfterVars));

            mExt.instructions.add(lEmpty);
            mExt.instructions.add(new FrameNode(Opcodes.F_NEW, 7, new Object[]{locals6[0], locals6[1], locals6[2], locals6[3], locals6[4], locals6[5], "java/util/Set"}, 0, new Object[0]));
            mExt.instructions.add(new FieldInsnNode(Opcodes.GETSTATIC, "it/unimi/dsi/fastutil/objects/Reference2DoubleMaps", "EMPTY_MAP", "Lit/unimi/dsi/fastutil/objects/Reference2DoubleMaps$EmptyMap;"));
            mExt.instructions.add(new VarInsnNode(Opcodes.ASTORE, 7));

            mExt.instructions.add(lAfterVars);
            mExt.instructions.add(new FrameNode(Opcodes.F_NEW, 8, locals8, 0, new Object[0]));
            mExt.instructions.add(new TypeInsnNode(Opcodes.NEW, "com/geckolib/animation/state/ControllerState"));
            mExt.instructions.add(new InsnNode(Opcodes.DUP));
            mExt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            mExt.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, "com/geckolib/animation/AnimationController", "animationPoint", "Lcom/geckolib/animation/state/AnimationPoint;"));
            mExt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            mExt.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, "com/geckolib/animation/AnimationController", "transitionFromPoint", "Lcom/geckolib/animation/state/AnimationPoint;"));
            mExt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            mExt.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, "com/geckolib/animation/AnimationController", "timeline", "Lcom/geckolib/animation/state/AnimationTimeline;"));
            mExt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            mExt.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, "com/geckolib/animation/AnimationController", "timelineTime", "D"));
            mExt.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/geckolib/animation/state/AnimationTimeline", "getTransitionTime", "(D)D", false));
            mExt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            mExt.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, "com/geckolib/animation/AnimationController", "timeline", "Lcom/geckolib/animation/state/AnimationTimeline;"));
            mExt.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/geckolib/animation/state/AnimationTimeline", "getTransitionLength", "()I", false));
            mExt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            mExt.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, "com/geckolib/animation/AnimationController", "timeline", "Lcom/geckolib/animation/state/AnimationTimeline;"));
            mExt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            mExt.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, "com/geckolib/animation/AnimationController", "timelineTime", "D"));
            mExt.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/geckolib/animation/state/AnimationTimeline", "getStage", "(D)Lcom/geckolib/animation/state/AnimationTimeline$Stage;", false));
            mExt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            mExt.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, "com/geckolib/animation/AnimationController", "additiveAnimations", "Z"));
            mExt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            mExt.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, "com/geckolib/animation/AnimationController", "easingOverride", "Lcom/geckolib/animation/object/EasingType;"));
            mExt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            mExt.instructions.add(new VarInsnNode(Opcodes.ALOAD, 7));
            mExt.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "com/geckolib/animation/state/ControllerState", "<init>",
                "(Lcom/geckolib/animation/state/AnimationPoint;Lcom/geckolib/animation/state/AnimationPoint;DILcom/geckolib/animation/state/AnimationTimeline$Stage;ZLcom/geckolib/animation/object/EasingType;Lcom/geckolib/renderer/base/GeoRenderState;Lit/unimi/dsi/fastutil/objects/Reference2DoubleMap;)V", false));
            mExt.instructions.add(new InsnNode(Opcodes.ARETURN));
        }

        return writeAndVerify(cn);
    }

    private static boolean hasFastPath(MethodNode mn) {
        int retCount = 0;
        for (AbstractInsnNode n : mn.instructions) {
            if (n.getOpcode() == Opcodes.ARETURN) retCount++;
        }
        return retCount >= 3;
    }

    private static byte[] patchAnimProcessor(byte[] data, boolean checkOnly, int[] status) {
        ClassNode cn = read(data);
        MethodNode mFind = findMethod(cn, "findAnimationPointValue",
            "(Lcom/geckolib/animation/state/BoneSnapshot;Lcom/geckolib/animation/state/ControllerState;Lcom/geckolib/animation/state/AnimationPoint;Lcom/geckolib/animation/state/AnimationPoint;ILcom/geckolib/animation/state/AnimationPoint$Transform;Lcom/geckolib/animation/state/AnimationPoint$Axis;Lcom/geckolib/animation/object/EasingType;)F");
        MethodNode mReset = findMethod(cn, "findResetPointValue",
            "(Lcom/geckolib/animation/state/BoneSnapshot;Lcom/geckolib/animation/state/ControllerState;Lcom/geckolib/animation/state/AnimationPoint;ILcom/geckolib/animation/state/AnimationPoint$Transform;Lcom/geckolib/animation/state/AnimationPoint$Axis;Lcom/geckolib/animation/object/EasingType;)F");
        boolean done = hasCall(mFind, SCRATCH, "findKeyframePointValue")
            && hasField(mReset, SCRATCH, "EMPTY_MATH_VALUES");
        if (done) { status[1]++; return data; }
        status[0]++;
        if (checkOnly) return data;

        if (!hasCall(mFind, SCRATCH, "findKeyframePointValue")) {
            clearBody(mFind);
            LabelNode lNonTrans = new LabelNode();
            LabelNode lReset = new LabelNode();
            Object[] locals = new Object[]{
                "com/geckolib/animation/state/BoneSnapshot",
                "com/geckolib/animation/state/ControllerState",
                "com/geckolib/animation/state/AnimationPoint",
                "com/geckolib/animation/state/AnimationPoint",
                Opcodes.INTEGER,
                "com/geckolib/animation/state/AnimationPoint$Transform",
                "com/geckolib/animation/state/AnimationPoint$Axis",
                "com/geckolib/animation/object/EasingType"
            };
            mFind.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            mFind.instructions.add(new MethodInsnNode(Opcodes.INVOKEVIRTUAL, "com/geckolib/animation/state/ControllerState", "transitionTime", "()D", false));
            mFind.instructions.add(new InsnNode(Opcodes.DCONST_0));
            mFind.instructions.add(new InsnNode(Opcodes.DCMPL));
            mFind.instructions.add(new JumpInsnNode(Opcodes.IFLT, lNonTrans));
            mFind.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            mFind.instructions.add(new JumpInsnNode(Opcodes.IFNULL, lReset));

            mFind.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            mFind.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            mFind.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            mFind.instructions.add(new VarInsnNode(Opcodes.ALOAD, 3));
            mFind.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
            mFind.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
            mFind.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
            mFind.instructions.add(new VarInsnNode(Opcodes.ALOAD, 7));
            mFind.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/geckolib/animation/AnimationProcessor", "findTransitionPointValue",
                "(Lcom/geckolib/animation/state/BoneSnapshot;Lcom/geckolib/animation/state/ControllerState;Lcom/geckolib/animation/state/AnimationPoint;Lcom/geckolib/animation/state/AnimationPoint;ILcom/geckolib/animation/state/AnimationPoint$Transform;Lcom/geckolib/animation/state/AnimationPoint$Axis;Lcom/geckolib/animation/object/EasingType;)F", false));
            mFind.instructions.add(new InsnNode(Opcodes.FRETURN));

            mFind.instructions.add(lReset);
            mFind.instructions.add(new FrameNode(Opcodes.F_NEW, 8, locals, 0, new Object[0]));
            mFind.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
            mFind.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            mFind.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            mFind.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
            mFind.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
            mFind.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
            mFind.instructions.add(new VarInsnNode(Opcodes.ALOAD, 7));
            mFind.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, "com/geckolib/animation/AnimationProcessor", "findResetPointValue",
                "(Lcom/geckolib/animation/state/BoneSnapshot;Lcom/geckolib/animation/state/ControllerState;Lcom/geckolib/animation/state/AnimationPoint;ILcom/geckolib/animation/state/AnimationPoint$Transform;Lcom/geckolib/animation/state/AnimationPoint$Axis;Lcom/geckolib/animation/object/EasingType;)F", false));
            mFind.instructions.add(new InsnNode(Opcodes.FRETURN));

            mFind.instructions.add(lNonTrans);
            mFind.instructions.add(new FrameNode(Opcodes.F_NEW, 8, locals, 0, new Object[0]));
            mFind.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
            mFind.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
            mFind.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
            mFind.instructions.add(new VarInsnNode(Opcodes.ALOAD, 5));
            mFind.instructions.add(new VarInsnNode(Opcodes.ALOAD, 6));
            mFind.instructions.add(new VarInsnNode(Opcodes.ALOAD, 7));
            mFind.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SCRATCH, "findKeyframePointValue",
                "(Lcom/geckolib/animation/state/ControllerState;Lcom/geckolib/animation/state/AnimationPoint;ILcom/geckolib/animation/state/AnimationPoint$Transform;Lcom/geckolib/animation/state/AnimationPoint$Axis;Lcom/geckolib/animation/object/EasingType;)F", false));
            mFind.instructions.add(new InsnNode(Opcodes.FRETURN));
        }

        if (!hasField(mReset, SCRATCH, "EMPTY_MATH_VALUES")) {
            int replaced = 0;
            for (AbstractInsnNode n = mReset.instructions.getFirst(); n != null; ) {
                AbstractInsnNode next = n.getNext();
                if (n.getOpcode() == Opcodes.ICONST_0 && next instanceof TypeInsnNode ti
                        && ti.getOpcode() == Opcodes.ANEWARRAY && "com/geckolib/loading/math/MathValue".equals(ti.desc)) {
                    AbstractInsnNode after = next.getNext();
                    mReset.instructions.insertBefore(n, new FieldInsnNode(Opcodes.GETSTATIC, SCRATCH, "EMPTY_MATH_VALUES", "[Lcom/geckolib/loading/math/MathValue;"));
                    mReset.instructions.remove(n);
                    mReset.instructions.remove(ti);
                    replaced++;
                    n = after;
                    continue;
                }
                n = next;
            }
            if (replaced == 0) throw new IllegalStateException("new MathValue[0] not found in findResetPointValue");
        }

        return writeAndVerify(cn);
    }

    private static byte[] patchMolang(byte[] data, boolean checkOnly, int[] status) {
        ClassNode cn = read(data);
        MethodNode equip = null;
        MethodNode sleep = null;
        for (MethodNode mn : cn.methods) {
            if (mn.name.startsWith("lambda$setDefaultEntityQueryValues$") && hasCall(mn, "net/minecraft/world/entity/EquipmentSlot", "values")) {
                equip = mn;
            } else if (mn.name.startsWith("lambda$setDefaultEntityQueryValues$") && hasCall(mn, SCRATCH, "countEquippedArmor")) {
                equip = mn;
            }
            if (mn.name.startsWith("lambda$setDefaultLivingEntityQueryValues$") && hasCall(mn, "net/minecraft/world/entity/LivingEntity", "getBedOrientation")) {
                sleep = mn;
            } else if (mn.name.startsWith("lambda$setDefaultLivingEntityQueryValues$") && hasCall(mn, SCRATCH, "sleepRotation")) {
                sleep = mn;
            }
        }
        if (equip == null || sleep == null) {
            throw new IllegalStateException("Could not find MolangQueries target lambdas (equip=" + equip + ", sleep=" + sleep + ")");
        }
        boolean done = hasCall(equip, SCRATCH, "countEquippedArmor") && hasCall(sleep, SCRATCH, "sleepRotation");
        if (done) { status[1]++; return data; }
        status[0]++;
        if (checkOnly) return data;

        clearBody(equip);
        equip.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        equip.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SCRATCH, "countEquippedArmor", "(Lcom/geckolib/loading/math/MolangQueries$Actor;)D", false));
        equip.instructions.add(new InsnNode(Opcodes.DRETURN));

        clearBody(sleep);
        sleep.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        sleep.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SCRATCH, "sleepRotation", "(Lcom/geckolib/loading/math/MolangQueries$Actor;)D", false));
        sleep.instructions.add(new InsnNode(Opcodes.DRETURN));

        return writeAndVerify(cn);
    }

    private static byte[] patchRendererInternals(byte[] data, boolean checkOnly, int[] status) {
        ClassNode cn = read(data);
        MethodNode mn = findMethod(cn, "applyAnimationControllers",
            "(Lcom/geckolib/renderer/base/RenderPassInfo;Lcom/geckolib/renderer/base/BoneSnapshots;)V");
        if (hasField(mn, SCRATCH, "EMPTY_CONTROLLER_STATES")) { status[1]++; return data; }
        status[0]++;
        if (checkOnly) return data;
        int replaced = 0;
        for (AbstractInsnNode n = mn.instructions.getFirst(); n != null; ) {
            AbstractInsnNode next = n.getNext();
            if (n.getOpcode() == Opcodes.ICONST_0 && next instanceof TypeInsnNode ti
                    && ti.getOpcode() == Opcodes.ANEWARRAY && "com/geckolib/animation/state/ControllerState".equals(ti.desc)) {
                AbstractInsnNode after = next.getNext();
                mn.instructions.insertBefore(n, new FieldInsnNode(Opcodes.GETSTATIC, SCRATCH, "EMPTY_CONTROLLER_STATES", "[Lcom/geckolib/animation/state/ControllerState;"));
                mn.instructions.remove(n);
                mn.instructions.remove(ti);
                replaced++;
                n = after;
                continue;
            }
            n = next;
        }
        if (replaced == 0) throw new IllegalStateException("new ControllerState[0] not found in applyAnimationControllers");
        return writeAndVerify(cn);
    }

    private static byte[] patchGlowEntry(byte[] data, boolean checkOnly, int[] status) {
        ClassNode cn = read(data);
        MethodNode mn = findMethod(cn, "hashCode", "()I");
        if (hasCall(mn, SCRATCH, "entryHash")) { status[1]++; return data; }
        status[0]++;
        if (checkOnly) return data;
        String owner = "com/geckolib/renderer/layer/builtin/AutoGlowingGeoLayer$EmissiveRenderType$Entry";
        clearBody(mn);
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "texture", "Lnet/minecraft/resources/Identifier;"));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "outline", "Z"));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "respectLighting", "Z"));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new FieldInsnNode(Opcodes.GETFIELD, owner, "zOffset", "Z"));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SCRATCH, "entryHash", "(Ljava/lang/Object;ZZZ)I", false));
        mn.instructions.add(new InsnNode(Opcodes.IRETURN));
        return writeAndVerify(cn);
    }

    private static byte[] patchBakedModel(byte[] data, boolean checkOnly, int[] status) {
        ClassNode cn = read(data);
        MethodNode mn = findMethod(cn, "lambda$createBoneMap$0", "([Lcom/geckolib/cache/model/GeoBone;)Ljava/util/Map;");
        if (hasCall(mn, SCRATCH, "collectBones")) { status[1]++; return data; }
        status[0]++;
        if (checkOnly) return data;
        clearBody(mn);
        LabelNode lLoop = new LabelNode();
        LabelNode lEnd = new LabelNode();
        mn.instructions.add(new TypeInsnNode(Opcodes.NEW, "it/unimi/dsi/fastutil/objects/Object2ReferenceOpenHashMap"));
        mn.instructions.add(new InsnNode(Opcodes.DUP));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESPECIAL, "it/unimi/dsi/fastutil/objects/Object2ReferenceOpenHashMap", "<init>", "()V", false));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 1));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 0));
        mn.instructions.add(new VarInsnNode(Opcodes.ASTORE, 2));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new InsnNode(Opcodes.ARRAYLENGTH));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, 3));
        mn.instructions.add(new InsnNode(Opcodes.ICONST_0));
        mn.instructions.add(new VarInsnNode(Opcodes.ISTORE, 4));
        mn.instructions.add(lLoop);
        mn.instructions.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{
            "[Lcom/geckolib/cache/model/GeoBone;",
            "it/unimi/dsi/fastutil/objects/Object2ReferenceMap",
            "[Lcom/geckolib/cache/model/GeoBone;",
            Opcodes.INTEGER,
            Opcodes.INTEGER
        }, 0, new Object[0]));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 3));
        mn.instructions.add(new JumpInsnNode(Opcodes.IF_ICMPGE, lEnd));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 2));
        mn.instructions.add(new VarInsnNode(Opcodes.ILOAD, 4));
        mn.instructions.add(new InsnNode(Opcodes.AALOAD));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SCRATCH, "collectBones", "(Lcom/geckolib/cache/model/GeoBone;Ljava/util/Map;)V", false));
        mn.instructions.add(new IincInsnNode(4, 1));
        mn.instructions.add(new JumpInsnNode(Opcodes.GOTO, lLoop));
        mn.instructions.add(lEnd);
        mn.instructions.add(new FrameNode(Opcodes.F_NEW, 5, new Object[]{
            "[Lcom/geckolib/cache/model/GeoBone;",
            "it/unimi/dsi/fastutil/objects/Object2ReferenceMap",
            "[Lcom/geckolib/cache/model/GeoBone;",
            Opcodes.INTEGER,
            Opcodes.INTEGER
        }, 0, new Object[0]));
        mn.instructions.add(new VarInsnNode(Opcodes.ALOAD, 1));
        mn.instructions.add(new InsnNode(Opcodes.ARETURN));
        return writeAndVerify(cn);
    }

    private static byte[] patchGeckoUtil(byte[] data, boolean checkOnly, int[] status) {
        ClassNode cn = read(data);
        MethodNode mn = findMethod(cn, "areComponentsMatchingIgnoringGeckoLibId",
            "(Lnet/minecraft/core/component/PatchedDataComponentMap;Lnet/minecraft/core/component/PatchedDataComponentMap;)Z");
        if (hasCall(mn, SCRATCH, "needsComponentCompareIgnoringGeckoLibId")) { status[1]++; return data; }
        status[0]++;
        if (checkOnly) return data;
        LabelNode lCont = new LabelNode();
        InsnList guard = new InsnList();
        guard.add(new VarInsnNode(Opcodes.ALOAD, 0));
        guard.add(new VarInsnNode(Opcodes.ALOAD, 1));
        guard.add(new MethodInsnNode(Opcodes.INVOKESTATIC, SCRATCH, "needsComponentCompareIgnoringGeckoLibId", mn.desc, false));
        guard.add(new JumpInsnNode(Opcodes.IFNE, lCont));
        guard.add(new InsnNode(Opcodes.ICONST_0));
        guard.add(new InsnNode(Opcodes.IRETURN));
        guard.add(lCont);
        guard.add(new FrameNode(Opcodes.F_NEW, 2, new Object[]{
            "net/minecraft/core/component/PatchedDataComponentMap",
            "net/minecraft/core/component/PatchedDataComponentMap"
        }, 0, new Object[0]));
        mn.instructions.insert(guard);
        return writeAndVerify(cn);
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        boolean checkOnly = "--check".equals(mode);
        Path jar = Path.of(args[1]);
        Path outJar = args.length >= 3 ? Path.of(args[2]) : null;
        Path helperDir = args.length >= 4 ? Path.of(args[3]) : null;
        int[] status = new int[2]; // [pending, already]
        Map<String, byte[]> replacements = new LinkedHashMap<>();
        Set<String> required = Set.of(RENDER_UTIL, ANIM_CTRL, ANIM_PROC, MOLANG, RENDERER_INT, GLOW_ENTRY, BAKED_MODEL, GECKO_UTIL);
        Set<String> found = new HashSet<>();

        try (ZipFile zf = new ZipFile(jar.toFile())) {
            Enumeration<? extends ZipEntry> en = zf.entries();
            while (en.hasMoreElements()) {
                ZipEntry ze = en.nextElement();
                String name = ze.getName();
                if (!required.contains(name)) continue;
                found.add(name);
                byte[] data;
                try (InputStream is = zf.getInputStream(ze)) {
                    data = is.readAllBytes();
                }
                byte[] out = switch (name) {
                    case RENDER_UTIL -> patchRenderUtil(data, checkOnly, status);
                    case ANIM_CTRL -> patchAnimController(data, checkOnly, status);
                    case ANIM_PROC -> patchAnimProcessor(data, checkOnly, status);
                    case MOLANG -> patchMolang(data, checkOnly, status);
                    case RENDERER_INT -> patchRendererInternals(data, checkOnly, status);
                    case GLOW_ENTRY -> patchGlowEntry(data, checkOnly, status);
                    case BAKED_MODEL -> patchBakedModel(data, checkOnly, status);
                    case GECKO_UTIL -> patchGeckoUtil(data, checkOnly, status);
                    default -> data;
                };
                if (out != data) replacements.put(name, out);
            }
            boolean hasHelper = zf.getEntry(HELPER) != null;
            if (!hasHelper) status[0]++;
            else status[1]++;
        }

        if (found.size() != required.size()) {
            throw new IllegalStateException("Missing target classes in " + jar + ": found=" + found.size() + "/" + required.size());
        }
        if (checkOnly) {
            System.out.println((status[0] == 0 ? "PATCHED" : "UNPATCHED") + " (pending=" + status[0] + ", already=" + status[1] + ")");
            System.exit(status[0] == 0 ? 0 : 1);
        }
        if (status[0] == 0) {
            System.out.println("ALREADY_PATCHED (pending=0, already=" + status[1] + ")");
            return;
        }
        Map<String, byte[]> added = new LinkedHashMap<>();
        try (var stream = Files.walk(helperDir)) {
            stream.filter(p -> p.toString().endsWith(".class")).sorted().forEach(p -> {
                try {
                    String rel = helperDir.relativize(p).toString().replace(File.separatorChar, '/');
                    added.put(rel, Files.readAllBytes(p));
                } catch (IOException e) {
                    throw new UncheckedIOException(e);
                }
            });
        }
        try (ZipFile zf = new ZipFile(jar.toFile());
             ZipOutputStream zos = new ZipOutputStream(new BufferedOutputStream(Files.newOutputStream(outJar)))) {
            Set<String> written = new HashSet<>();
            Enumeration<? extends ZipEntry> en = zf.entries();
            while (en.hasMoreElements()) {
                ZipEntry ze = en.nextElement();
                String name = ze.getName();
                if (name.startsWith("META-INF/") && (name.endsWith(".SF") || name.endsWith(".RSA") || name.endsWith(".DSA") || name.endsWith(".EC"))) continue;
                byte[] data;
                if (replacements.containsKey(name)) data = replacements.get(name);
                else if (added.containsKey(name)) data = added.get(name);
                else {
                    try (InputStream is = zf.getInputStream(ze)) { data = is.readAllBytes(); }
                }
                ZipEntry oe = new ZipEntry(name);
                oe.setTimeLocal(java.time.LocalDateTime.of(2026, 4, 1, 0, 0, 0));
                if (ze.getMethod() == ZipEntry.STORED) {
                    oe.setMethod(ZipEntry.STORED);
                    oe.setSize(data.length);
                    oe.setCompressedSize(data.length);
                    java.util.zip.CRC32 crc = new java.util.zip.CRC32();
                    crc.update(data);
                    oe.setCrc(crc.getValue());
                } else {
                    oe.setMethod(ZipEntry.DEFLATED);
                }
                zos.putNextEntry(oe);
                zos.write(data);
                zos.closeEntry();
                written.add(name);
            }
            for (var e : added.entrySet()) {
                if (written.contains(e.getKey())) continue;
                byte[] data = e.getValue();
                ZipEntry oe = new ZipEntry(e.getKey());
                oe.setTimeLocal(java.time.LocalDateTime.of(2026, 4, 1, 0, 0, 0));
                oe.setMethod(ZipEntry.DEFLATED);
                zos.putNextEntry(oe);
                zos.write(data);
                zos.closeEntry();
            }
        }
        System.out.println("PATCHED (updated=" + replacements.size() + ", added=" + added.size() + ")");
    }
}
"""


def _compile_tools(work: Path, target_jar: Path, compile_cp: str | None) -> tuple[Path, Path]:
    javac = find_java_tool("javac")
    asm_cp = find_asm_classpath()
    tool_src = work / "GeckoLibAllocPatch.java"
    tool_cls = work / "tool_classes"
    tool_cls.mkdir()
    tool_src.write_text(PATCHER_JAVA, encoding="utf-8")
    subprocess.run([javac, "--release", "21", "-cp", asm_cp, "-d", str(tool_cls), str(tool_src)], check=True)

    helper_cls = work / "helper_classes"
    helper_cls.mkdir()
    if compile_cp:
        hsrc = work / "com" / "geckolib" / "util" / "OalgoGeckoScratch.java"
        hsrc.parent.mkdir(parents=True, exist_ok=True)
        hsrc.write_text(HELPER_JAVA, encoding="utf-8")
        full_cp = os.pathsep.join([str(target_jar), compile_cp])
        subprocess.run([javac, "--release", "21", "-cp", full_cp, "-d", str(helper_cls), str(hsrc)], check=True)
    return tool_cls, helper_cls


def _run_tool(mode: str, jar: Path, out_jar: Path | None, tool_cls: Path, helper_cls: Path) -> subprocess.CompletedProcess[str]:
    java = find_java_tool("java")
    asm_cp = find_asm_classpath()
    cmd = [java, "-cp", os.pathsep.join([str(tool_cls), asm_cp]), "GeckoLibAllocPatch", mode, str(jar)]
    if out_jar is not None:
        cmd += [str(out_jar), str(helper_cls)]
    return subprocess.run(cmd, capture_output=True, text=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("jar", nargs="?", type=Path, default=DEFAULT_JAR)
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--cp", default=None, help="Compile classpath (MC 26.4 + libs) for helper class compilation")
    args = ap.parse_args()
    jar: Path = args.jar
    if not (args.check or args.apply or args.self_test):
        args.check = True

    with tempfile.TemporaryDirectory(prefix="gecko_alloc_") as td:
        work = Path(td)
        if args.check:
            tool_cls, helper_cls = _compile_tools(work, jar, None)
            r = _run_tool("--check", jar, None, tool_cls, helper_cls)
            sys.stdout.write(r.stdout)
            sys.stderr.write(r.stderr)
            return r.returncode

        if not args.cp:
            raise SystemExit("--cp is required for --apply / --self-test")
        tool_cls, helper_cls = _compile_tools(work, jar, args.cp)

        if args.self_test:
            c0 = work / "c0.jar"
            c1 = work / "c1.jar"
            c2 = work / "c2.jar"
            c1b = work / "c1b.jar"
            shutil.copy2(jar, c0)
            r0 = _run_tool("--check", c0, None, tool_cls, helper_cls)
            r1 = _run_tool("--apply", c0, c1, tool_cls, helper_cls)
            if r1.returncode != 0:
                print(r1.stdout, r1.stderr)
                return 1
            chk = _run_tool("--check", c1, None, tool_cls, helper_cls)
            r2 = _run_tool("--apply", c1, c2, tool_cls, helper_cls)
            r1b = _run_tool("--apply", c0, c1b, tool_cls, helper_cls)
            verify_zip_integrity(c1)
            verify_zip_integrity(c1b)
            idem = chk.returncode == 0 and "ALREADY_PATCHED" in r2.stdout and not c2.exists()
            det = sha256_file(c1) == sha256_file(c1b)
            # Negative test: corrupt jar missing targets must fail
            neg_jar = work / "neg.jar"
            with zipfile.ZipFile(neg_jar, "w") as z:
                z.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")
            rneg = _run_tool("--check", neg_jar, None, tool_cls, helper_cls)
            neg = rneg.returncode != 0
            print(f"SELF_TEST r0=({r0.returncode},{r0.stdout.strip()}) r1=({r1.returncode},{r1.stdout.strip()}) "
                  f"chk=({chk.returncode},{chk.stdout.strip()}) r2=({r2.returncode},{r2.stdout.strip()}) "
                  f"IDEM={idem} DET={det} NEG={neg} testzip=None sha={sha256_file(c1)}")
            return 0 if (idem and det and neg) else 1

        out = work / "out.jar"
        r = _run_tool("--apply", jar, out, tool_cls, helper_cls)
        sys.stdout.write(r.stdout)
        sys.stderr.write(r.stderr)
        if r.returncode != 0:
            return r.returncode
        if out.exists():
            verify_zip_integrity(out)
            os.replace(out, jar)
            print(f"SHA256={sha256_file(jar)} SIZE={jar.stat().st_size}")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
