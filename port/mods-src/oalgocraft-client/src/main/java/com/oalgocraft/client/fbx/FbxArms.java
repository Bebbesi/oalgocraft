package com.oalgocraft.client.fbx;

import com.mojang.blaze3d.vertex.PoseStack;
import java.lang.invoke.MethodHandle;
import java.lang.invoke.MethodHandles;
import java.lang.invoke.MethodType;
import net.minecraft.client.renderer.SubmitNodeCollector;
import org.joml.Matrix4fc;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Draws the arm of the FBX avatar where another mod would draw the vanilla arm of the player in first person.
 *
 * <p>FBX Skins replaces the arms that the game draws itself. Gun mods and Create draw the player's arms on their own, so
 * without this they show the arms of the normal skin. FBX Skins is optional: without it, or without an avatar, nothing
 * is drawn and the other mod goes on as usual.
 */
public final class FbxArms {
    private static final Logger LOGGER = LoggerFactory.getLogger("OalgoCraft/FbxArms");
    private static boolean broken;

    /** Mods whose items draw both arms of the player themselves, so FBX Skins must not add a hand of its own. */
    private static final ClassValue<Boolean> DRAWS_ARMS = new ClassValue<>() {
        @Override
        protected Boolean computeValue(Class<?> type) {
            return GunArmPlacement.drawsOwnArms(type);
        }
    };

    private FbxArms() {}

    public static boolean drawsOwnArms(Object item) {
        return DRAWS_ARMS.get(item.getClass());
    }

    /**
     * Draws the arm in the place of a vanilla arm in its usual pose.
     *
     * @return false if the player wears no avatar with that arm, so the vanilla arm has to be drawn
     */
    public static boolean draw(PoseStack poseStack, SubmitNodeCollector collector, int light, boolean right) {
        MethodHandle arm = Bridge.ARM;
        if (arm == null || broken) return false;
        try {
            return (boolean) arm.invokeExact(poseStack, collector, light, right);
        } catch (Throwable t) {
            broken = true;
            LOGGER.warn("FBX Skins cannot draw its arms here; showing the arms of the normal skin", t);
            return false;
        }
    }

    /** The same after moving from the space of the vanilla arm to where the other mod puts it. */
    public static boolean draw(PoseStack poseStack, SubmitNodeCollector collector, int light, boolean right, Matrix4fc placement) {
        if (Bridge.ARM == null || broken) return false;
        poseStack.pushPose();
        try {
            poseStack.mulPose(placement);
            return draw(poseStack, collector, light, right);
        } finally {
            poseStack.popPose();
        }
    }

    private static final class Bridge {
        static final MethodHandle ARM = find();

        private static MethodHandle find() {
            try {
                Class<?> compat = Class.forName("dev.fbxskins.client.OalgoTaczCompat", false, FbxArms.class.getClassLoader());
                return MethodHandles.publicLookup().findStatic(compat, "renderTaczArm",
                        MethodType.methodType(boolean.class, PoseStack.class, SubmitNodeCollector.class, int.class, boolean.class));
            } catch (ReflectiveOperationException | LinkageError absent) {
                return null;
            }
        }
    }
}
