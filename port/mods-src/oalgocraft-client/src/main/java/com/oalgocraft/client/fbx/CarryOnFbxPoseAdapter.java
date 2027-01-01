package com.oalgocraft.client.fbx;

import dev.fbxskins.model.SkinPose;
import java.util.Optional;
import net.minecraft.client.renderer.entity.state.AvatarRenderState;
import org.jetbrains.annotations.Nullable;
import tschipp.carryon.Constants;
import tschipp.carryon.client.render.ICarryOnRenderState;
import tschipp.carryon.common.carry.CarryOnData;
import tschipp.carryon.common.scripting.CarryOnScript;

/**
 * Locks an FBX avatar's third-person arms to CarryOn's posed carrying angles.
 *
 * <p>CarryOn's {@code HumanoidModelMixin} rotates {@code PlayerModel.leftArm} and {@code rightArm}
 * forward, but because the player's hands are {@code ArmPose.EMPTY}, FBX Skins'
 * {@code SkinRenderer.read} marks {@code leftArmFree}/{@code rightArmFree} as {@code true}, letting
 * idle/walk arm-swing motion drift the FBX arms away from the carried object.
 *
 * <p>Only referenced from {@code FbxCarryOnThirdPersonPoseMixin}, which {@code OalgoClientMixinPlugin}
 * gates on both FBX Skins and CarryOn being present on the classpath.
 */
public final class CarryOnFbxPoseAdapter {
    private CarryOnFbxPoseAdapter() {}

    /**
     * Adjusts {@code input} in place when {@code state} represents a player carrying with CarryOn.
     */
    public static void adjustThirdPersonCarryPose(
            @Nullable AvatarRenderState state, @Nullable SkinPose.Input input) {
        if (state == null || input == null || !(state instanceof ICarryOnRenderState carryState)) {
            return;
        }
        CarryOnData carry = carryState.getCarryOnData();
        if (carry == null || !carry.isCarrying()) {
            return;
        }
        boolean renderArms = Constants.CLIENT_CONFIG == null || Constants.CLIENT_CONFIG.renderArms;
        boolean renderLeft = true;
        boolean renderRight = true;
        Optional<CarryOnScript> script = carry.getActiveScript();
        if (script != null && script.isPresent()) {
            CarryOnScript.ScriptRender sr = script.get().scriptRender();
            if (sr != null) {
                renderLeft = sr.renderLeftArm();
                renderRight = sr.renderRightArm();
            }
        }
        applyCarryArmLock(
                input,
                true,
                renderArms,
                state.isVisuallySwimming,
                state.isFallFlying,
                renderLeft,
                renderRight);
    }

    /** Pure, unit-testable arm-lock helper matching CarryOn's {@code HumanoidModelMixin} conditions. */
    public static boolean applyCarryArmLock(
            @Nullable SkinPose.Input input,
            boolean carrying,
            boolean renderArmsConfig,
            boolean swimming,
            boolean fallFlying,
            boolean renderLeftArm,
            boolean renderRightArm) {
        if (input == null) {
            return false;
        }
        CarryOnFbxCompat.ArmLock lock = CarryOnFbxCompat.resolveThirdPersonCarryArmLock(
                carrying, renderArmsConfig, swimming, fallFlying, renderLeftArm, renderRightArm);
        boolean changed = false;
        if (lock.lockLeft) {
            input.leftArmFree = false;
            input.leftElbow = CarryOnFbxCompat.CARRY_ELBOW_BEND;
            changed = true;
        }
        if (lock.lockRight) {
            input.rightArmFree = false;
            input.rightElbow = CarryOnFbxCompat.CARRY_ELBOW_BEND;
            changed = true;
        }
        return changed;
    }
}
