package com.oalgocraft.client.render;

import net.minecraft.client.model.geom.ModelPart;
import net.minecraft.util.Mth;

/**
 * Pure arm-visibility and pose helpers for Create Aeronautics Structures'
 * {@code ZombieVillagerCreateEngineerModel} and {@code VillagerCreateEngineerModel}.
 *
 * <p>Both models bake both arm sets ({@code bone_right_arm} + {@code bone_left_arm} AND crossed
 * villager {@code bone_arms} with child {@code mirrored}) without hiding the unused set as the
 * original GeckoLib 4 animations did ({@code zombie_engineer.animation.json} hides {@code arms}
 * and raises {@code left_arm}/{@code right_arm} to {@code -87.5°}; {@code engineer.animation.json}
 * shows {@code arms} and hides {@code left_arm}/{@code right_arm}).
 */
public final class CreateEngineerArmPoseHelper {
    public static final float ZOMBIE_ARM_BASE_X_ROT = (float) Math.toRadians(-87.5);
    public static final float ZOMBIE_ARM_SWING_FREQUENCY = 0.6662F;
    public static final float ZOMBIE_ARM_SWING_AMPLITUDE = 0.25F;

    private CreateEngineerArmPoseHelper() {}

    public static float zombieRightArmXRot(float walkPos, float walkSpeed) {
        return ZOMBIE_ARM_BASE_X_ROT
                + Mth.cos(walkPos * ZOMBIE_ARM_SWING_FREQUENCY + (float) Math.PI)
                * ZOMBIE_ARM_SWING_AMPLITUDE
                * walkSpeed;
    }

    public static float zombieLeftArmXRot(float walkPos, float walkSpeed) {
        return ZOMBIE_ARM_BASE_X_ROT
                + Mth.cos(walkPos * ZOMBIE_ARM_SWING_FREQUENCY)
                * ZOMBIE_ARM_SWING_AMPLITUDE
                * walkSpeed;
    }

    public static void applyZombieEngineerArms(
            ModelPart boneArms,
            ModelPart boneRightArm,
            ModelPart boneLeftArm,
            float walkPos,
            float walkSpeed) {
        if (boneArms != null) {
            boneArms.visible = false;
        }
        if (boneRightArm != null) {
            boneRightArm.visible = true;
            boneRightArm.xRot = zombieRightArmXRot(walkPos, walkSpeed);
        }
        if (boneLeftArm != null) {
            boneLeftArm.visible = true;
            boneLeftArm.xRot = zombieLeftArmXRot(walkPos, walkSpeed);
        }
    }

    public static void applyVillagerEngineerArms(
            ModelPart boneArms,
            ModelPart boneRightArm,
            ModelPart boneLeftArm) {
        if (boneArms != null) {
            boneArms.visible = true;
        }
        if (boneRightArm != null) {
            boneRightArm.visible = false;
        }
        if (boneLeftArm != null) {
            boneLeftArm.visible = false;
        }
    }
}
