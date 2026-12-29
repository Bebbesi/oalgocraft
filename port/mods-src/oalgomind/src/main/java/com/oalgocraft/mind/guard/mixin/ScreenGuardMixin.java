package com.oalgocraft.mind.guard.mixin;

import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.llamalad7.mixinextras.injector.wrapoperation.WrapOperation;
import com.oalgocraft.mind.guard.CrashShieldState;
import com.oalgocraft.mind.guard.GuiPoseGuard;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.GuiGraphicsExtractor;
import net.minecraft.client.gui.screens.Screen;
import net.neoforged.bus.api.Event;
import net.neoforged.bus.api.IEventBus;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;

/**
 * Guards {@link Screen#extractRenderStateWithTooltipAndSubtitles(GuiGraphicsExtractor)} against
 * modded UI, event-listener, and deferred-tooltip exceptions so live test runs stay alive.
 *
 * <p>MC 26.4 bytecode targets verified via {@code javap -c}:
 * <ul>
 *   <li>{@code Screen#extractBackground(GuiGraphicsExtractor)V}</li>
 *   <li>{@code Screen#extractRenderState(GuiGraphicsExtractor)V}</li>
 *   <li>{@code IEventBus#post(Event)Event} (ScreenEvent.Render.Background / Foreground)</li>
 *   <li>{@code GuiGraphicsExtractor#extractDeferredElements()V}</li>
 * </ul>
 */
@Mixin(Screen.class)
public abstract class ScreenGuardMixin {
    private static final String TARGET_METHOD =
            "extractRenderStateWithTooltipAndSubtitles(Lnet/minecraft/client/gui/GuiGraphicsExtractor;)V";

    @WrapOperation(
            method = TARGET_METHOD,
            at = @At(
                    value = "INVOKE",
                    target = "Lnet/minecraft/client/gui/screens/Screen;extractBackground("
                            + "Lnet/minecraft/client/gui/GuiGraphicsExtractor;)V"
            )
    )
    private void oalgomind$guardExtractBackground(
            Screen screen,
            GuiGraphicsExtractor graphics,
            Operation<Void> original
    ) {
        int savedDepth = GuiPoseGuard.captureDepth(graphics);
        try {
            original.call(screen, graphics);
        } catch (Throwable t) {
            CrashShieldState.rethrowIfFatal(t);
            int popped = GuiPoseGuard.unwind(graphics, savedDepth);
            CrashShieldState.get().record(
                    oalgomind$className(screen),
                    "screen.extractBackground",
                    null,
                    oalgomind$screenDetail(screen, popped),
                    t
            );
        }
    }

    @WrapOperation(
            method = TARGET_METHOD,
            at = @At(
                    value = "INVOKE",
                    target = "Lnet/minecraft/client/gui/screens/Screen;extractRenderState("
                            + "Lnet/minecraft/client/gui/GuiGraphicsExtractor;)V"
            )
    )
    private void oalgomind$guardExtractRenderState(
            Screen screen,
            GuiGraphicsExtractor graphics,
            Operation<Void> original
    ) {
        int savedDepth = GuiPoseGuard.captureDepth(graphics);
        try {
            original.call(screen, graphics);
        } catch (Throwable t) {
            CrashShieldState.rethrowIfFatal(t);
            int popped = GuiPoseGuard.unwind(graphics, savedDepth);
            CrashShieldState state = CrashShieldState.get();
            state.record(
                    oalgomind$className(screen),
                    "screen.extractRenderState",
                    null,
                    oalgomind$screenDetail(screen, popped),
                    t
            );
            if (state.shouldCloseScreen(screen)) {
                oalgomind$dismissBrokenScreen(screen);
            }
        }
    }

    @WrapOperation(
            method = TARGET_METHOD,
            at = @At(
                    value = "INVOKE",
                    target = "Lnet/neoforged/bus/api/IEventBus;post("
                            + "Lnet/neoforged/bus/api/Event;)Lnet/neoforged/bus/api/Event;"
            )
    )
    private Event oalgomind$guardScreenRenderEvent(
            IEventBus bus,
            Event event,
            Operation<Event> original
    ) {
        try {
            return original.call(bus, event);
        } catch (Throwable t) {
            CrashShieldState.rethrowIfFatal(t);
            String selfClass = oalgomind$className((Screen) (Object) this);
            String eventName = event != null ? event.getClass().getSimpleName() : "ScreenEvent";
            CrashShieldState.get().record(
                    selfClass,
                    "screen.event." + eventName,
                    null,
                    oalgomind$screenTitle((Screen) (Object) this),
                    t
            );
            return event;
        }
    }

    @WrapOperation(
            method = TARGET_METHOD,
            at = @At(
                    value = "INVOKE",
                    target = "Lnet/minecraft/client/gui/GuiGraphicsExtractor;extractDeferredElements()V"
            )
    )
    private void oalgomind$guardDeferredElements(
            GuiGraphicsExtractor graphics,
            Operation<Void> original
    ) {
        int savedDepth = GuiPoseGuard.captureDepth(graphics);
        try {
            original.call(graphics);
        } catch (Throwable t) {
            CrashShieldState.rethrowIfFatal(t);
            int popped = GuiPoseGuard.unwind(graphics, savedDepth);
            Screen self = (Screen) (Object) this;
            CrashShieldState.get().record(
                    oalgomind$className(self),
                    "screen.extractDeferredElements",
                    null,
                    oalgomind$screenDetail(self, popped),
                    t
            );
        }
    }

    @Unique
    private static void oalgomind$dismissBrokenScreen(Screen screen) {
        try {
            Minecraft mc = Minecraft.getInstance();
            if (mc != null && mc.gui != null && mc.gui.screen() == screen) {
                mc.gui.setScreen(null);
            }
        } catch (Throwable ignored) {
            CrashShieldState.rethrowIfFatal(ignored);
        }
    }

    @Unique
    private static String oalgomind$className(Screen screen) {
        return screen != null ? screen.getClass().getName() : Screen.class.getName();
    }

    @Unique
    private static String oalgomind$screenDetail(Screen screen, int matrixPopped) {
        String title = oalgomind$screenTitle(screen);
        if (matrixPopped <= 0) {
            return title;
        }
        return title.isEmpty() ? "matrixPopped=" + matrixPopped : title + " matrixPopped=" + matrixPopped;
    }

    @Unique
    private static String oalgomind$screenTitle(Screen screen) {
        if (screen == null) {
            return "";
        }
        try {
            return screen.getTitle() != null ? screen.getTitle().getString() : "";
        } catch (Throwable ignored) {
            CrashShieldState.rethrowIfFatal(ignored);
            return "";
        }
    }
}
