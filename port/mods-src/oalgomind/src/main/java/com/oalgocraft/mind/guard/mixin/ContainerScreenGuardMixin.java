package com.oalgocraft.mind.guard.mixin;

import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.llamalad7.mixinextras.injector.wrapoperation.WrapOperation;
import com.oalgocraft.mind.guard.CrashShieldState;
import java.lang.reflect.Field;
import net.minecraft.client.gui.GuiGraphicsExtractor;
import net.minecraft.client.gui.screens.inventory.AbstractContainerScreen;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.Identifier;
import net.minecraft.world.inventory.AbstractContainerMenu;
import net.minecraft.world.inventory.MenuType;
import net.neoforged.bus.api.Event;
import net.neoforged.bus.api.IEventBus;
import org.joml.Matrix3x2fStack;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;

/**
 * Guards {@link AbstractContainerScreen} render stages at fine granularity so a broken modded
 * label, slot, carried-item tooltip, or foreground listener never crashes the client, and unwinds
 * leaked {@code graphics.pose().pushMatrix()/popMatrix()} frames for guarded stages that receive
 * {@link GuiGraphicsExtractor}.
 *
 * <p>MC 26.4 bytecode targets verified via {@code javap -c}:
 * <ul>
 *   <li>{@code extractRenderState(GuiGraphicsExtractor)V} -&gt; {@code extractContents}, {@code IEventBus#post}, {@code extractCarriedItem}</li>
 *   <li>{@code extractContents(GuiGraphicsExtractor)V} -&gt; {@code extractLabels}, {@code extractSlots}</li>
 * </ul>
 */
@Mixin(AbstractContainerScreen.class)
public abstract class ContainerScreenGuardMixin {
    private static final String TARGET_EXTRACT_RENDER_STATE =
            "extractRenderState(Lnet/minecraft/client/gui/GuiGraphicsExtractor;)V";
    private static final String TARGET_EXTRACT_CONTENTS =
            "extractContents(Lnet/minecraft/client/gui/GuiGraphicsExtractor;)V";
    private static final Field MATRIX_CURR_FIELD = oalgomind$resolveMatrixCurrField();

    @WrapOperation(
            method = TARGET_EXTRACT_CONTENTS,
            at = @At(
                    value = "INVOKE",
                    target = "Lnet/minecraft/client/gui/screens/inventory/AbstractContainerScreen;extractLabels("
                            + "Lnet/minecraft/client/gui/GuiGraphicsExtractor;)V"
            )
    )
    private void oalgomind$guardExtractLabels(
            AbstractContainerScreen<?> screen,
            GuiGraphicsExtractor graphics,
            Operation<Void> original
    ) {
        int savedDepth = oalgomind$poseDepth(graphics);
        try {
            original.call(screen, graphics);
        } catch (Throwable t) {
            CrashShieldState.rethrowIfFatal(t);
            int popped = oalgomind$unwindPose(graphics, savedDepth);
            oalgomind$record(screen, "container.extractLabels", popped, t);
        }
    }

    @WrapOperation(
            method = TARGET_EXTRACT_CONTENTS,
            at = @At(
                    value = "INVOKE",
                    target = "Lnet/minecraft/client/gui/screens/inventory/AbstractContainerScreen;extractSlots("
                            + "Lnet/minecraft/client/gui/GuiGraphicsExtractor;)V"
            )
    )
    private void oalgomind$guardExtractSlots(
            AbstractContainerScreen<?> screen,
            GuiGraphicsExtractor graphics,
            Operation<Void> original
    ) {
        int savedDepth = oalgomind$poseDepth(graphics);
        try {
            original.call(screen, graphics);
        } catch (Throwable t) {
            CrashShieldState.rethrowIfFatal(t);
            int popped = oalgomind$unwindPose(graphics, savedDepth);
            oalgomind$record(screen, "container.extractSlots", popped, t);
        }
    }

    @WrapOperation(
            method = TARGET_EXTRACT_RENDER_STATE,
            at = @At(
                    value = "INVOKE",
                    target = "Lnet/minecraft/client/gui/screens/inventory/AbstractContainerScreen;extractContents("
                            + "Lnet/minecraft/client/gui/GuiGraphicsExtractor;)V"
            )
    )
    private void oalgomind$guardExtractContents(
            AbstractContainerScreen<?> screen,
            GuiGraphicsExtractor graphics,
            Operation<Void> original
    ) {
        int savedDepth = oalgomind$poseDepth(graphics);
        try {
            original.call(screen, graphics);
        } catch (Throwable t) {
            CrashShieldState.rethrowIfFatal(t);
            int popped = oalgomind$unwindPose(graphics, savedDepth);
            oalgomind$record(screen, "container.extractContents", popped, t);
        }
    }

    @WrapOperation(
            method = TARGET_EXTRACT_RENDER_STATE,
            at = @At(
                    value = "INVOKE",
                    target = "Lnet/neoforged/bus/api/IEventBus;post("
                            + "Lnet/neoforged/bus/api/Event;)Lnet/neoforged/bus/api/Event;"
            )
    )
    private Event oalgomind$guardContainerForegroundEvent(
            IEventBus bus,
            Event event,
            Operation<Event> original
    ) {
        try {
            return original.call(bus, event);
        } catch (Throwable t) {
            CrashShieldState.rethrowIfFatal(t);
            AbstractContainerScreen<?> self = (AbstractContainerScreen<?>) (Object) this;
            String eventName = event != null ? event.getClass().getSimpleName() : "ScreenEvent";
            oalgomind$record(self, "container.event." + eventName, 0, t);
            return event;
        }
    }

    @WrapOperation(
            method = TARGET_EXTRACT_RENDER_STATE,
            at = @At(
                    value = "INVOKE",
                    target = "Lnet/minecraft/client/gui/screens/inventory/AbstractContainerScreen;extractCarriedItem("
                            + "Lnet/minecraft/client/gui/GuiGraphicsExtractor;)V"
            )
    )
    private void oalgomind$guardExtractCarriedItem(
            AbstractContainerScreen<?> screen,
            GuiGraphicsExtractor graphics,
            Operation<Void> original
    ) {
        int savedDepth = oalgomind$poseDepth(graphics);
        try {
            original.call(screen, graphics);
        } catch (Throwable t) {
            CrashShieldState.rethrowIfFatal(t);
            int popped = oalgomind$unwindPose(graphics, savedDepth);
            oalgomind$record(screen, "container.extractCarriedItem", popped, t);
        }
    }

    @Unique
    private static Field oalgomind$resolveMatrixCurrField() {
        try {
            Field f = Matrix3x2fStack.class.getDeclaredField("curr");
            f.setAccessible(true);
            return f;
        } catch (Throwable ignored) {
            CrashShieldState.rethrowIfFatal(ignored);
            return null;
        }
    }

    @Unique
    private static int oalgomind$poseDepth(GuiGraphicsExtractor graphics) {
        if (MATRIX_CURR_FIELD == null || graphics == null) {
            return -1;
        }
        try {
            Matrix3x2fStack stack = graphics.pose();
            return stack != null ? MATRIX_CURR_FIELD.getInt(stack) : -1;
        } catch (Throwable ignored) {
            CrashShieldState.rethrowIfFatal(ignored);
            return -1;
        }
    }

    @Unique
    private static int oalgomind$unwindPose(GuiGraphicsExtractor graphics, int savedDepth) {
        if (savedDepth < 0 || MATRIX_CURR_FIELD == null || graphics == null) {
            return 0;
        }
        try {
            Matrix3x2fStack stack = graphics.pose();
            if (stack == null) {
                return 0;
            }
            return CrashShieldState.unwindDepth(
                    savedDepth,
                    () -> {
                        try {
                            return MATRIX_CURR_FIELD.getInt(stack);
                        } catch (IllegalAccessException e) {
                            return savedDepth;
                        }
                    },
                    stack::popMatrix
            );
        } catch (Throwable ignored) {
            CrashShieldState.rethrowIfFatal(ignored);
            return 0;
        }
    }

    @Unique
    private static void oalgomind$record(AbstractContainerScreen<?> screen, String stage, int matrixPopped, Throwable t) {
        String className = screen != null ? screen.getClass().getName() : AbstractContainerScreen.class.getName();
        String menuKey = null;
        String modHint = null;
        if (screen != null) {
            try {
                AbstractContainerMenu menu = screen.getMenu();
                if (menu != null) {
                    MenuType<?> type = menu.getType();
                    if (type != null) {
                        Identifier key = BuiltInRegistries.MENU.getKey(type);
                        if (key != null) {
                            menuKey = key.toString();
                            modHint = key.getNamespace();
                        }
                    }
                }
            } catch (Throwable ignored) {
                CrashShieldState.rethrowIfFatal(ignored);
            }
        }
        StringBuilder detail = new StringBuilder();
        if (menuKey != null) {
            detail.append("menu=").append(menuKey);
        }
        if (matrixPopped > 0) {
            if (!detail.isEmpty()) {
                detail.append(' ');
            }
            detail.append("matrixPopped=").append(matrixPopped);
        }
        CrashShieldState.get().record(className, stage, modHint, detail.toString(), t);
    }
}
