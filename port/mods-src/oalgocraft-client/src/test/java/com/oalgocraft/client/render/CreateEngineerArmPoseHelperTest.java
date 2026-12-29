package com.oalgocraft.client.render;

import com.oalgocraft.client.mixin.OalgoClientMixinPlugin;
import java.util.List;
import java.util.Map;
import net.minecraft.client.model.geom.ModelPart;
import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.*;

final class CreateEngineerArmPoseHelperTest {

    @Test
    void zombieArmBaseRotationMatchesMinus87Point5Degrees() {
        float expected = (float) Math.toRadians(-87.5);
        assertEquals(expected, CreateEngineerArmPoseHelper.ZOMBIE_ARM_BASE_X_ROT, 1e-6F);
        assertEquals(expected, CreateEngineerArmPoseHelper.zombieRightArmXRot(0.0F, 0.0F), 1e-6F);
        assertEquals(expected, CreateEngineerArmPoseHelper.zombieLeftArmXRot(0.0F, 0.0F), 1e-6F);
        assertEquals(expected, CreateEngineerArmPoseHelper.zombieRightArmXRot(12.34F, 0.0F), 1e-6F);
        assertEquals(expected, CreateEngineerArmPoseHelper.zombieLeftArmXRot(12.34F, 0.0F), 1e-6F);
    }

    @Test
    void zombieArmsSwingOutOfPhaseAroundBaseRotation() {
        float base = CreateEngineerArmPoseHelper.ZOMBIE_ARM_BASE_X_ROT;
        float rightAtZero = CreateEngineerArmPoseHelper.zombieRightArmXRot(0.0F, 1.0F);
        float leftAtZero = CreateEngineerArmPoseHelper.zombieLeftArmXRot(0.0F, 1.0F);

        assertEquals(base - 0.25F, rightAtZero, 1e-3F);
        assertEquals(base + 0.25F, leftAtZero, 1e-3F);

        for (float pos = 0.0F; pos <= 20.0F; pos += 0.5F) {
            float speed = 0.8F;
            float r = CreateEngineerArmPoseHelper.zombieRightArmXRot(pos, speed);
            float l = CreateEngineerArmPoseHelper.zombieLeftArmXRot(pos, speed);
            assertTrue(Math.abs(r - base) <= 0.25F * speed + 1e-3F, "Right arm must stay near outstretched pose");
            assertTrue(Math.abs(l - base) <= 0.25F * speed + 1e-3F, "Left arm must stay near outstretched pose");
            assertEquals(2.0F * base, r + l, 1e-3F, "Arms should oscillate symmetrically out of phase");
        }
    }

    @Test
    void zombieEngineerHidesCrossedArmsAndPosesOutstretchedArms() {
        ModelPart arms = emptyPart();
        ModelPart rightArm = emptyPart();
        ModelPart leftArm = emptyPart();
        arms.visible = true;
        rightArm.visible = false;
        leftArm.visible = false;

        CreateEngineerArmPoseHelper.applyZombieEngineerArms(arms, rightArm, leftArm, 3.0F, 0.75F);

        assertFalse(arms.visible, "Crossed villager bone_arms must be hidden on zombie engineer");
        assertTrue(rightArm.visible, "bone_right_arm must be visible on zombie engineer");
        assertTrue(leftArm.visible, "bone_left_arm must be visible on zombie engineer");
        assertEquals(CreateEngineerArmPoseHelper.zombieRightArmXRot(3.0F, 0.75F), rightArm.xRot, 1e-6F);
        assertEquals(CreateEngineerArmPoseHelper.zombieLeftArmXRot(3.0F, 0.75F), leftArm.xRot, 1e-6F);

        assertDoesNotThrow(() -> CreateEngineerArmPoseHelper.applyZombieEngineerArms(null, null, null, 0.0F, 0.0F));
    }

    @Test
    void villagerEngineerShowsCrossedArmsAndHidesSideArms() {
        ModelPart arms = emptyPart();
        ModelPart rightArm = emptyPart();
        ModelPart leftArm = emptyPart();
        arms.visible = false;
        rightArm.visible = true;
        leftArm.visible = true;

        CreateEngineerArmPoseHelper.applyVillagerEngineerArms(arms, rightArm, leftArm);

        assertTrue(arms.visible, "Crossed villager bone_arms must remain visible on villager engineer");
        assertFalse(rightArm.visible, "bone_right_arm must be hidden on villager engineer");
        assertFalse(leftArm.visible, "bone_left_arm must be hidden on villager engineer");

        assertDoesNotThrow(() -> CreateEngineerArmPoseHelper.applyVillagerEngineerArms(null, null, null));
    }

    @Test
    void mixinPluginGuardsBothCreateEngineerMixinsByTargetClassExistence() {
        OalgoClientMixinPlugin plugin = new OalgoClientMixinPlugin();
        assertFalse(plugin.shouldApplyMixin(
                "com.example.cr_aero_structures.client.model.ZombieVillagerCreateEngineerModel",
                "com.oalgocraft.client.mixin.ZombieCreateEngineerModelMixin"));
        assertFalse(plugin.shouldApplyMixin(
                "com.example.cr_aero_structures.client.model.VillagerCreateEngineerModel",
                "com.oalgocraft.client.mixin.VillagerCreateEngineerModelMixin"));
    }

    private static ModelPart emptyPart() {
        return new ModelPart(List.of(), Map.of());
    }
}
