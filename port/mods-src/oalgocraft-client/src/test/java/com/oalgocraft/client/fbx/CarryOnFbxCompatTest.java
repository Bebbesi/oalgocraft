package com.oalgocraft.client.fbx;

import static org.junit.jupiter.api.Assertions.assertDoesNotThrow;
import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.oalgocraft.client.mixin.OalgoClientMixinPlugin;
import java.util.Set;
import org.junit.jupiter.api.Test;

class CarryOnFbxCompatTest {
    @Test
    void suppressesFirstPersonHandWhenCarryingInFirstPerson() {
        assertTrue(CarryOnFbxCompat.shouldSuppressFirstPersonHandItem(false, true, true, false, false));
        assertTrue(CarryOnFbxCompat.shouldSuppressFirstPersonHandItem(true, true, true, false, false));
        assertTrue(CarryOnFbxCompat.shouldSuppressFirstPersonHandItem(false, true, true, true, false));
    }

    @Test
    void preservesHandWhenCarryOnScriptExplicitlyShowsArm() {
        assertFalse(CarryOnFbxCompat.shouldSuppressFirstPersonHandItem(false, true, true, false, true));
        assertFalse(CarryOnFbxCompat.shouldCancelDirectAvatarHand(true, true, true));
    }

    @Test
    void suppressesDuplicateFirstPersonHandWhenBodyViewActiveExceptMaps() {
        assertTrue(CarryOnFbxCompat.shouldSuppressFirstPersonHandItem(true, false, true, false, false));
        assertFalse(CarryOnFbxCompat.shouldSuppressFirstPersonHandItem(true, false, true, true, false));
    }

    @Test
    void vanillaAndThirdPersonPassThroughUntouched() {
        assertFalse(CarryOnFbxCompat.shouldSuppressFirstPersonHandItem(false, false, true, false, false));
        assertFalse(CarryOnFbxCompat.shouldSuppressFirstPersonHandItem(false, true, false, false, false));
        assertFalse(CarryOnFbxCompat.shouldCancelDirectAvatarHand(false, true, false));
        assertFalse(CarryOnFbxCompat.shouldCancelDirectAvatarHand(true, false, false));
        assertTrue(CarryOnFbxCompat.shouldCancelDirectAvatarHand(true, true, false));
    }

    @Test
    void thirdPersonCarryPoseLocksBothArmsAndSetsNaturalElbowBend() {
        CarryOnFbxCompat.ArmLock lock =
                CarryOnFbxCompat.resolveThirdPersonCarryArmLock(true, true, false, false, true, true);
        assertEquals(CarryOnFbxCompat.ArmLock.BOTH, lock);
        assertTrue(lock.lockLeft);
        assertTrue(lock.lockRight);
        assertEquals(0.35f, CarryOnFbxCompat.CARRY_ELBOW_BEND, 1e-5f);
    }

    @Test
    void thirdPersonCarryPoseRespectsConfigSwimElytraAndScriptArmMask() {
        assertEquals(
                CarryOnFbxCompat.ArmLock.NONE,
                CarryOnFbxCompat.resolveThirdPersonCarryArmLock(true, false, false, false, true, true));
        assertEquals(
                CarryOnFbxCompat.ArmLock.NONE,
                CarryOnFbxCompat.resolveThirdPersonCarryArmLock(true, true, true, false, true, true));
        assertEquals(
                CarryOnFbxCompat.ArmLock.NONE,
                CarryOnFbxCompat.resolveThirdPersonCarryArmLock(true, true, false, true, true, true));
        assertEquals(
                CarryOnFbxCompat.ArmLock.NONE,
                CarryOnFbxCompat.resolveThirdPersonCarryArmLock(false, true, false, false, true, true));
        assertEquals(
                CarryOnFbxCompat.ArmLock.NONE,
                CarryOnFbxCompat.resolveThirdPersonCarryArmLock(true, true, false, false, false, false));

        CarryOnFbxCompat.ArmLock rightOnly =
                CarryOnFbxCompat.resolveThirdPersonCarryArmLock(true, true, false, false, false, true);
        assertEquals(CarryOnFbxCompat.ArmLock.RIGHT_ONLY, rightOnly);
        assertFalse(rightOnly.lockLeft);
        assertTrue(rightOnly.lockRight);

        CarryOnFbxCompat.ArmLock leftOnly =
                CarryOnFbxCompat.resolveThirdPersonCarryArmLock(true, true, false, false, true, false);
        assertEquals(CarryOnFbxCompat.ArmLock.LEFT_ONLY, leftOnly);
        assertTrue(leftOnly.lockLeft);
        assertFalse(leftOnly.lockRight);
    }

    @Test
    void optionalModAbsenceIsSafeWithZeroLinkageErrors() {
        assertFalse(CarryOnFbxCompat.isFirstPersonBodyActive());
        assertFalse(CarryOnFbxCompat.isLocalPlayerCarrying());
        assertDoesNotThrow(CarryOnFbxCompat::endFbxFirstPerson);
    }

    @Test
    void mixinPluginGatesOptionalCarryOnAndFbxMixins() {
        String poseMixin = "com.oalgocraft.client.mixin.FbxCarryOnThirdPersonPoseMixin";
        Set<String> allPoseDeps = Set.of(
                "dev.fbxskins.client.SkinRenderer",
                "dev.fbxskins.model.SkinPose$Input",
                "tschipp.carryon.client.render.ICarryOnRenderState");
        assertTrue(OalgoClientMixinPlugin.shouldApplyMixin("dev.fbxskins.client.SkinRenderer", poseMixin, allPoseDeps::contains));
        assertFalse(OalgoClientMixinPlugin.shouldApplyMixin("dev.fbxskins.client.SkinRenderer", poseMixin,
                c -> !c.equals("tschipp.carryon.client.render.ICarryOnRenderState")));
        assertFalse(OalgoClientMixinPlugin.shouldApplyMixin("dev.fbxskins.client.SkinRenderer", poseMixin,
                c -> !c.equals("dev.fbxskins.client.SkinRenderer")));

        String layerMixin = "com.oalgocraft.client.mixin.CarryOnLayerPoseGuardMixin";
        Set<String> layerDeps = Set.of(
                "tschipp.carryon.client.render.CarryingItemRenderLayer",
                "tschipp.carryon.client.render.CarriedObjectRender");
        assertTrue(OalgoClientMixinPlugin.shouldApplyMixin(
                "tschipp.carryon.client.render.CarryingItemRenderLayer", layerMixin, layerDeps::contains));
        assertFalse(OalgoClientMixinPlugin.shouldApplyMixin(
                "tschipp.carryon.client.render.CarryingItemRenderLayer", layerMixin, c -> false));

        for (String mtsMixin : new String[] {
            "com.oalgocraft.client.mixin.MtsRiderPoseStackPreMixin",
            "com.oalgocraft.client.mixin.MtsRiderPoseStackPostMixin"
        }) {
            assertTrue(OalgoClientMixinPlugin.shouldApplyMixin(
                    "net.minecraft.client.renderer.entity.LivingEntityRenderer",
                    mtsMixin,
                    "mcinterface261.MtsRiderRenderState"::equals));
            assertFalse(OalgoClientMixinPlugin.shouldApplyMixin(
                    "net.minecraft.client.renderer.entity.LivingEntityRenderer", mtsMixin, c -> false));
        }
    }
}
