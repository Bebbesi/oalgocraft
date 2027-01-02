package com.oalgocraft.mind.guard.mixin;

import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.llamalad7.mixinextras.injector.wrapoperation.WrapOperation;
import com.oalgocraft.mind.guard.CrashShieldState;
import com.oalgocraft.mind.guard.GuiPoseGuard;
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
 * label, slot, carried-item tooltip, or foreground listener never crashes the client, and unwinds
 * leaked {@code graphics.pose().pushMatrix()/popMatrix()} frames for guarded stages that receive
 * {@link GuiGraphicsExtractor}.
 *
 * <p>Healthy screens pay a single volatile boolean branch plus a zero-alloc pose depth read
 * ({@code < 5 ns}, {@code 0 B}). Registry keys and event stage names are pre-cached via
 * {@link CrashShieldState#MENU_TYPE_CACHE} and {@link ClassValue}.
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

    @Unique
    private static final String OALGOMIND$STAGE_LABELS = "container.extractLabels";
    @Unique
    private static final String OALGOMIND$STAGE_SLOTS = "container.extractSlots";
    @Unique
    private static final String OALGOMIND$STAGE_CONTENTS = "container.extractContents";
    @Unique
    private static final String OALGOMIND$STAGE_CARRIED = "container.extractCarriedItem";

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
        if (CrashShieldState.hasAnyQuarantinedFast()
                && CrashShieldState.get().isQuarantined(screen, CrashShieldState.STAGE_CONTAINER_LABELS)) {
            return;
        }
        int savedDepth = oalgomind$poseDepth(graphics);
        try {
            original.call(screen, graphics);
        } catch (Throwable t) {
            CrashShieldState.rethrowIfFatal(t);
            int popped = oalgomind$unwindPose(graphics, savedDepth);
            oalgomind$record(screen, OALGOMIND$STAGE_LABELS, CrashShieldState.STAGE_CONTAINER_LABELS, popped, t);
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
        if (CrashShieldState.hasAnyQuarantinedFast()
                && CrashShieldState.get().isQuarantined(screen, CrashShieldState.STAGE_CONTAINER_SLOTS)) {
            return;
        }
        int savedDepth = oalgomind$poseDepth(graphics);
        try {
            original.call(screen, graphics);
        } catch (Throwable t) {
            CrashShieldState.rethrowIfFatal(t);
            int popped = oalgomind$unwindPose(graphics, savedDepth);
            oalgomind$record(screen, OALGOMIND$STAGE_SLOTS, CrashShieldState.STAGE_CONTAINER_SLOTS, popped, t);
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
        if (CrashShieldState.hasAnyQuarantinedFast()
                && CrashShieldState.get().isQuarantined(screen, CrashShieldState.STAGE_CONTAINER_CONTENTS)) {
            return;
        }
        int savedDepth = oalgomind$poseDepth(graphics);
        try {
            original.call(screen, graphics);
        } catch (Throwable t) {
            CrashShieldState.rethrowIfFatal(t);
            int popped = oalgomind$unwindPose(graphics, savedDepth);
            oalgomind$record(screen, OALGOMIND$STAGE_CONTENTS, CrashShieldState.STAGE_CONTAINER_CONTENTS, popped, t);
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
        if (CrashShieldState.hasAnyQuarantinedFast()
                && CrashShieldState.get().isQuarantined((Object) this, CrashShieldState.STAGE_CONTAINER_EVENT)) {
            return event;
        }
        try {
            return original.call(bus, event);
        } catch (Throwable t) {
            CrashShieldState.rethrowIfFatal(t);
            AbstractContainerScreen<?> self = (AbstractContainerScreen<?>) (Object) this;
            String stage = CrashShieldState.containerEventStage(event != null ? event.getClass() : null);
            oalgomind$record(self, stage, CrashShieldState.STAGE_CONTAINER_EVENT, 0, t);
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
        if (CrashShieldState.hasAnyQuarantinedFast()
                && CrashShieldState.get().isQuarantined(screen, CrashShieldState.STAGE_CONTAINER_CARRIED)) {
            return;
        }
        int savedDepth = oalgomind$poseDepth(graphics);
        try {
            original.call(screen, graphics);
        } catch (Throwable t) {
            CrashShieldState.rethrowIfFatal(t);
            int popped = oalgomind$unwindPose(graphics, savedDepth);
            oalgomind$record(screen, OALGOMIND$STAGE_CARRIED, CrashShieldState.STAGE_CONTAINER_CARRIED, popped, t);
        }
    }

    @Unique
    private static int oalgomind$poseDepth(GuiGraphicsExtractor graphics) {
        return GuiPoseGuard.captureDepth(graphics);
    }

    @Unique
    private static int oalgomind$unwindPose(GuiGraphicsExtractor graphics, int savedDepth) {
        return GuiPoseGuard.unwind(graphics, savedDepth);
    }

    @Unique
    private static CrashShieldState.CachedKeyMeta oalgomind$resolveMenuMeta(AbstractContainerScreen<?> screen) {
        if (screen == null) {
            return CrashShieldState.CachedKeyMeta.EMPTY;
        }
        MenuType<?> type = null;
        try {
            AbstractContainerMenu menu = screen.getMenu();
            if (menu != null) {
                type = menu.getType();
            }
        } catch (Throwable ignored) {
            CrashShieldState.rethrowIfFatal(ignored);
            return CrashShieldState.CachedKeyMeta.EMPTY;
        }
        if (type == null) {
            return CrashShieldState.CachedKeyMeta.EMPTY;
        }
        CrashShieldState.CachedKeyMeta cached = CrashShieldState.MENU_TYPE_CACHE.get(type);
        if (cached != null) {
            return cached;
        }
        String detailPrefix = "";
        String modHint = null;
        try {
            Identifier key = BuiltInRegistries.MENU.getKey(type);
            if (key != null) {
                detailPrefix = "menu=" + key;
                modHint = key.getNamespace();
            }
        } catch (Throwable ignored) {
            CrashShieldState.rethrowIfFatal(ignored);
        }
        CrashShieldState.CachedKeyMeta meta = (detailPrefix.isEmpty() && modHint == null)
                ? CrashShieldState.CachedKeyMeta.EMPTY
                : new CrashShieldState.CachedKeyMeta(detailPrefix, modHint);
        return CrashShieldState.MENU_TYPE_CACHE.putIfAbsent(type, meta);
    }

    @Unique
    private static String oalgomind$formatDetail(String menuDetail, int matrixPopped) {
        if (matrixPopped <= 0) {
            return menuDetail;
        }
        String popLabel = CrashShieldState.matrixPoppedDetail(matrixPopped);
        if (menuDetail.isEmpty()) {
            return popLabel;
        }
        return menuDetail + " " + popLabel;
    }

    @Unique
    private static void oalgomind$record(
            AbstractContainerScreen<?> screen,
            String stage,
            long stageKey,
            int matrixPopped,
            Throwable t
    ) {
        String className = screen != null
                ? screen.getClass().getName()
                : AbstractContainerScreen.class.getName();
        CrashShieldState.CachedKeyMeta meta = oalgomind$resolveMenuMeta(screen);
        String detail = oalgomind$formatDetail(meta.detailPrefix(), matrixPopped);
        CrashShieldState shield = CrashShieldState.get();
        shield.record(className, stage, meta.modHint(), detail, t);
        shield.recordTargetFailure(screen, stageKey);
    }
}
