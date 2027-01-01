package com.oalgocraft.client.fbx;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.oalgocraft.client.mixin.OalgoClientMixinPlugin;
import org.joml.Matrix4f;
import org.joml.Vector3f;
import org.junit.jupiter.api.Test;

class GunArmPlacementTest {
    /** The middle of the end of the vanilla arm, and of its shoulder side. */
    private static Vector3f hand(boolean right) { return new Vector3f(right ? -6 / 16F : 6 / 16F, 12 / 16F, 0); }
    private static Vector3f shoulder(boolean right) { return new Vector3f(right ? -6 / 16F : 6 / 16F, 0, 0); }

    private static void near(float x, float y, float z, Vector3f p) {
        assertEquals(x, p.x, 1e-4F); assertEquals(y, p.y, 1e-4F); assertEquals(z, p.z, 1e-4F);
    }

    @Test
    void pointBlankHoldsWithTheLowerEndOfItsBox() {
        for (boolean right : new boolean[] {true, false}) {
            Matrix4f m = GunArmPlacement.pointBlank(right, 1, 2, 3);
            near(1, 2 - 0.75F, 3, m.transformPosition(hand(right)));
            near(1, 2 + 0.75F, 3, m.transformPosition(shoulder(right)));
        }
    }

    @Test
    void justEnoughGunsEndsWhereItsOwnArmEnds() {
        for (boolean right : new boolean[] {true, false}) {
            float s = right ? 1 : -1, y = right ? -2.133F : -4.133F;
            // the arm hangs 1 px to the side of its pivot and reaches 10 px below it
            // the left hand of an avatar reaches 1.5 px further to the barrel
            float slim = right ? 0 : 1.5F * 5 / 6F;
            near((s * 0.75F - s * 5 / 6F - slim) / 16, (y + 10 * 5 / 6F + slim) / 16, 0,
                    GunArmPlacement.justEnoughGuns(right, GunArmPlacement.JegArm.PLAIN).transformPosition(hand(right)));
            // these two are upside down; the right arm is turned to hang on the other side of its pivot
            near((s * 1.75F + 5 / 6F) / 16, (9 + y - 10 * 5 / 6F) / 16, 0,
                    GunArmPlacement.justEnoughGuns(right, GunArmPlacement.JegArm.SWITCHED).transformPosition(hand(right)));
            assertEquals((y - 10 * 5 / 6F) / 16,
                    GunArmPlacement.justEnoughGuns(right, GunArmPlacement.JegArm.REPAIR_TOOL).transformPosition(hand(right)).y, 1e-4F);
        }
    }

    @Test
    void otherItemsKeepTheHandOfTheAvatar() {
        assertFalse(GunArmPlacement.drawsOwnArms(String.class));
    }

    @Test
    void withoutFbxSkinsTheVanillaArmStays() {
        assertFalse(FbxArms.draw(null, null, 0, true));
    }

    @Test
    void appliesOnlyToInstalledMods() {
        for (String m : new String[] {"GunStack", "JegGun", "JegRepairTool", "PointBlank"}) {
            String mixin = "com.oalgocraft.client.mixin.FbxArm" + m + "Mixin";
            assertFalse(OalgoClientMixinPlugin.shouldApplyMixin("some.Target", mixin, c -> false));
            assertTrue(OalgoClientMixinPlugin.shouldApplyMixin("some.Target", mixin, c -> true));
        }
    }
}
