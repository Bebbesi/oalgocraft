package com.oalgocraft.mind.guard.mixin;

import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.llamalad7.mixinextras.injector.wrapoperation.WrapOperation;
import com.oalgocraft.mind.guard.CrashShieldState;
import net.minecraft.client.gui.GuiGraphicsExtractor;
import net.minecraft.client.gui.screens.inventory.AbstractContainerScreen;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.Identifier;
import net.minecraft.world.inventory.AbstractContainerMenu;
import net.minecraft.world.inventory.MenuType;
import net.neoforged.bus.api.Event;
import net.neoforged.bus.api.IEventBus;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;

/**
 * Guards {@link AbstractContainerScreen} render stages at fine granularity so a broken modded
 * label, slot, carried-item tooltip, or foreground listener never crashes the client or leaks
 * {@code graphics.pose().pushMatrix()/popMatrix()}.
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
        try {
            original.call(screen, graphics);
        } catch (Throwable t) {
            CrashShieldState.rethrowIfFatal(t);
            oalgomind$record(screen, "container.extractLabels", t);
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
        try {
            original.call(screen, graphics);
        } catch (Throwable t) {
            CrashShieldState.rethrowIfFatal(t);
            oalgomind$record(screen, "container.extractSlots", t);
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
        try {
            original.call(screen, graphics);
        } catch (Throwable t) {
            CrashShieldState.rethrowIfFatal(t);
            oalgomind$record(screen, "container.extractContents", t);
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
            oalgomind$record(self, "container.event." + eventName, t);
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
        try {
            original.call(screen, graphics);
        } catch (Throwable t) {
            CrashShieldState.rethrowIfFatal(t);
            oalgomind$record(screen, "container.extractCarriedItem", t);
        }
    }

    @Unique
    private static void oalgomind$record(AbstractContainerScreen<?> screen, String stage, Throwable t) {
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
        CrashShieldState.get().record(className, stage, modHint, menuKey != null ? "menu=" + menuKey : "", t);
    }
}
