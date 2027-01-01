package com.oalgocraft.client.render;

import java.lang.invoke.MethodHandles;
import java.lang.invoke.VarHandle;
import java.util.Arrays;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Makes Immersive Vehicles' static {@code mcinterface261.MtsRiderRenderState.pushed} flag
 * re-entrant across nested {@code LivingEntityRenderer#submit} calls.
 *
 * <p>Immersive Vehicles' {@code LivingEntityRendererMixin.inject_submitHead} unconditionally sets
 * {@code MtsRiderRenderState.pushed = false} before checking whether the current render state has a
 * vehicle transform. Whenever another renderer invokes {@code LivingEntityRenderer#submit} nested
 * inside an outer {@code AvatarRenderer#submit} (for example CarryOn's
 * {@code CarryingItemRenderLayer -> drawEntity} or shoulder/passenger layers), the inner call
 * clobbers the outer player's {@code pushed = true}, causing the outer {@code inject_submitReturn}
 * to skip {@code poseStack.popPose()} and leak exactly 1 pose on {@code AvatarRenderState}.
 */
public final class MtsRiderPoseStackGuard {
    private static final Logger LOGGER = LoggerFactory.getLogger("OalgoCraft/MtsRiderPoseGuard");
    private static final StateStack LIVE_STACK = new StateStack();
    private static volatile boolean broken;

    private MtsRiderPoseStackGuard() {}

    /** Saves the outer {@code MtsRiderRenderState.pushed} before Immersive Vehicles' HEAD runs. */
    public static void enterLivingSubmit() {
        VarHandle vh = Bridge.PUSHED;
        if (vh == null || broken) {
            return;
        }
        try {
            boolean outer = (boolean) vh.get();
            LIVE_STACK.push(outer);
        } catch (Throwable t) {
            broken = true;
            LIVE_STACK.reset();
            LOGGER.warn("Disabling MtsRiderRenderState re-entrancy guard after error", t);
        }
    }

    /** Restores the outer {@code MtsRiderRenderState.pushed} after Immersive Vehicles' RETURN runs. */
    public static void exitLivingSubmit() {
        VarHandle vh = Bridge.PUSHED;
        if (vh == null || broken || LIVE_STACK.depth() == 0) {
            return;
        }
        try {
            boolean outer = LIVE_STACK.pop();
            vh.set(outer);
        } catch (Throwable t) {
            broken = true;
            LIVE_STACK.reset();
            LOGGER.warn("Disabling MtsRiderRenderState re-entrancy guard after error", t);
        }
    }

    /** Returns the current saved-state stack depth so callers can unwind on exception. */
    public static int currentDepth() {
        return (Bridge.PUSHED == null || broken) ? -1 : LIVE_STACK.depth();
    }

    /**
     * Unwinds any entries pushed above {@code savedDepth} (for example if a nested
     * {@code LivingEntityRenderer#submit} threw an exception before reaching {@code RETURN}) and
     * restores the outer {@code MtsRiderRenderState.pushed} state saved at {@code savedDepth}.
     */
    public static void unwindTo(int savedDepth) {
        VarHandle vh = Bridge.PUSHED;
        if (vh == null || broken || savedDepth < 0 || LIVE_STACK.depth() <= savedDepth) {
            return;
        }
        try {
            boolean restored = LIVE_STACK.unwindTo(savedDepth);
            vh.set(restored);
        } catch (Throwable t) {
            broken = true;
            LIVE_STACK.reset();
            LOGGER.warn("Disabling MtsRiderRenderState re-entrancy guard after unwind error", t);
        }
    }

    /** Zero-allocation primitive boolean stack for deterministic unit testing and hot-path speed. */
    static final class StateStack {
        private boolean[] items = new boolean[16];
        private int size;

        void push(boolean value) {
            if (size >= items.length) {
                items = Arrays.copyOf(items, items.length * 2);
            }
            items[size++] = value;
        }

        boolean pop() {
            return items[--size];
        }

        int depth() {
            return size;
        }

        /**
         * Pops down to {@code targetDepth} and returns the value saved at {@code targetDepth}
         * (the outer state immediately before the aborted frame began).
         */
        boolean unwindTo(int targetDepth) {
            int safeTarget = Math.max(0, targetDepth);
            boolean restored = false;
            while (size > safeTarget) {
                restored = items[--size];
            }
            return restored;
        }

        void reset() {
            size = 0;
        }
    }

    private static final class Bridge {
        static final VarHandle PUSHED = find();

        private static VarHandle find() {
            try {
                Class<?> cls = Class.forName(
                        "mcinterface261.MtsRiderRenderState", false, MtsRiderPoseStackGuard.class.getClassLoader());
                return MethodHandles.publicLookup().findStaticVarHandle(cls, "pushed", boolean.class);
            } catch (ReflectiveOperationException | LinkageError absent) {
                return null;
            }
        }
    }
}
