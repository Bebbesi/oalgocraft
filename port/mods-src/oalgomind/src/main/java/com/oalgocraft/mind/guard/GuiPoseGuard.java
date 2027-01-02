package com.oalgocraft.mind.guard;

import java.lang.invoke.MethodHandle;
import java.lang.invoke.MethodHandles;
import java.lang.invoke.MethodType;
import java.lang.reflect.Field;
import net.minecraft.client.gui.GuiGraphicsExtractor;
import org.joml.Matrix3x2fStack;

/**
 * Captures and unwinds {@link Matrix3x2fStack} depth on {@link GuiGraphicsExtractor} using a
 * cached {@link MethodHandle} with zero per-frame and zero per-unwind allocations so Crash Shield
 * screen and container guard mixins never leak unbalanced {@code pushMatrix()} frames when modded
 * UI code throws.
 */
public final class GuiPoseGuard {
    private static final MethodHandle MATRIX_CURR_GETTER = resolveMatrixCurrGetter();

    private GuiPoseGuard() {
    }

    private static MethodHandle resolveMatrixCurrGetter() {
        try {
            Field f = Matrix3x2fStack.class.getDeclaredField("curr");
            f.setAccessible(true);
            return MethodHandles.lookup()
                    .unreflectGetter(f)
                    .asType(MethodType.methodType(int.class, Matrix3x2fStack.class));
        } catch (Throwable ignored) {
            CrashShieldState.rethrowIfFatal(ignored);
            return null;
        }
    }

    public static boolean isAvailable() {
        return MATRIX_CURR_GETTER != null;
    }

    public static int captureDepth(GuiGraphicsExtractor graphics) {
        if (MATRIX_CURR_GETTER == null || graphics == null) {
            return -1;
        }
        return captureDepth(graphics.pose());
    }

    public static int captureDepth(Matrix3x2fStack stack) {
        if (MATRIX_CURR_GETTER == null || stack == null) {
            return -1;
        }
        try {
            return (int) MATRIX_CURR_GETTER.invokeExact(stack);
        } catch (Throwable ignored) {
            CrashShieldState.rethrowIfFatal(ignored);
            return -1;
        }
    }

    public static int unwind(GuiGraphicsExtractor graphics, int savedDepth) {
        if (savedDepth < 0 || MATRIX_CURR_GETTER == null || graphics == null) {
            return 0;
        }
        return unwind(graphics.pose(), savedDepth);
    }

    public static int unwind(Matrix3x2fStack stack, int savedDepth) {
        if (savedDepth < 0 || MATRIX_CURR_GETTER == null || stack == null) {
            return 0;
        }
        try {
            int initial = (int) MATRIX_CURR_GETTER.invokeExact(stack);
            if (initial <= savedDepth) {
                return 0;
            }
            int maxPops = initial - savedDepth;
            int popped = 0;
            while (popped < maxPops) {
                int current = (int) MATRIX_CURR_GETTER.invokeExact(stack);
                if (current <= savedDepth) {
                    break;
                }
                stack.popMatrix();
                popped++;
            }
            return popped;
        } catch (Throwable ignored) {
            CrashShieldState.rethrowIfFatal(ignored);
            return 0;
        }
    }
}
