package com.oalgocraft.client.fbx;

import java.util.Set;
import org.joml.Matrix4f;

/**
 * Where gun mods put the player's arms, as a transform of the vanilla arm in its usual pose. That arm hangs from
 * (-5, 2, 0) for the right and (5, 2, 0) for the left side, in pixels with y down, and its hand ends at y = 12.
 */
public final class GunArmPlacement {
    private static final float PIXEL = 1 / 16F;
    private static final float SLIM_REACH = 1.5F;
    private static final Set<String> DRAW_OWN_ARMS = Set.of(
            "com.vicmatskiv.pointblank.item.GunItem",
            "ttv.migami.jeg.item.AnimatedGunItem",
            "ttv.migami.jeg.item.RepairToolItem");

    private GunArmPlacement() {}

    static boolean drawsOwnArms(Class<?> type) {
        for (Class<?> c = type; c != null; c = c.getSuperclass()) {
            if (DRAW_OWN_ARMS.contains(c.getName())) return true;
        }
        return false;
    }

    /**
     * Just Enough Guns moves and turns the vanilla arm itself, and shrinks it to 3/4 of its width and 5/6 of its length.
     * An avatar keeps its proportions, so it gets the length.
     *
     * @param style how the bone of the gun is made
     */
    public static Matrix4f justEnoughGuns(boolean right, JegArm style) {
        float s = right ? 1 : -1;
        float x = s * 0.75F;
        float y = right ? -2.133F : -4.133F;
        Matrix4f m = new Matrix4f();
        switch (style) {
            case PLAIN -> m.translate(x * PIXEL, y * PIXEL, 0);
            case SWITCHED -> {
                m.translate((s + x) * PIXEL, (2 + y + 7) * PIXEL, 0);
                if (right) m.rotateY((float) Math.PI).rotateX((float) Math.PI);
                else m.rotateZ((float) Math.PI).rotateY((float) Math.PI);
            }
            case REPAIR_TOOL -> m.translate(x * PIXEL, y * PIXEL, -2 * PIXEL).rotateZ((float) Math.PI).rotateY((float) Math.PI);
        }
        m.scale(5 / 6F);
        // the guns are made for the wide vanilla arm; the slim left hand of an avatar would stop short of the barrel
        if (!right && style == JegArm.PLAIN) m.translate(-SLIM_REACH * PIXEL, SLIM_REACH * PIXEL, 0);
        return m.translate(s * 5 * PIXEL, -2 * PIXEL, 0);
    }

    /**
     * Point Blank draws a box of its own, twice as large as the vanilla arm, with y up and the hand at the bottom.
     *
     * @param x the centre of the box, in blocks
     */
    public static Matrix4f pointBlank(boolean right, float x, float y, float z) {
        float s = right ? 1 : -1;
        return new Matrix4f().translation(x, y, z).rotateZ((float) Math.PI).scale(2).translate(s * 6 * PIXEL, -6 * PIXEL, 0);
    }

    public enum JegArm { PLAIN, SWITCHED, REPAIR_TOOL }
}
