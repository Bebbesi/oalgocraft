package com.oalgocraft.playtest.mixin.guard.client;

import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.llamalad7.mixinextras.injector.wrapoperation.WrapOperation;
import com.oalgocraft.playtest.PlaytestLogger;
import com.oalgocraft.playtest.PlaytestState;
import java.util.Stack;
import net.minecraft.client.gui.Gui;
import net.minecraft.client.gui.GuiGraphicsExtractor;
import net.minecraft.client.gui.screens.Screen;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;

@Mixin(Gui.class)
public abstract class GuiGuardMixin {
    @Shadow
    public abstract void setScreen(Screen screen);

    @WrapOperation(
            method = "extractRenderState",
            at = @At(
                    value = "INVOKE",
                    target = "Lnet/neoforged/neoforge/client/ClientHooks;extractScreen(Lnet/minecraft/client/gui/screens/Screen;Ljava/util/Stack;Lnet/minecraft/client/gui/GuiGraphicsExtractor;)V"
            )
    )
    private void oalgo$guardExtractScreen(
            Screen screen,
            Stack<Screen> layers,
            GuiGraphicsExtractor graphics,
            Operation<Void> original
    ) {
        if (!PlaytestState.active || !PlaytestState.menuOpenExpected) {
            original.call(screen, layers, graphics);
            return;
        }
        try {
            original.call(screen, layers, graphics);
        } catch (Throwable t) {
            if (PlaytestLogger.isFatalError(t)) {
                PlaytestState.menuFailed = true;
                PlaytestLogger.get().recordFatalAndFlush("blocks", PlaytestState.pendingMenuBlockId, "screen_extract_render", t);
                PlaytestLogger.rethrowIfFatal(t);
            }
            PlaytestLogger.get().recordFailure("blocks", PlaytestState.pendingMenuBlockId, "screen_extract_render", t);
            PlaytestState.menuFailed = true;
            try {
                this.setScreen(null);
            } catch (Throwable ignored) {
                PlaytestLogger.rethrowIfFatal(ignored);
            }
        }
    }

    @WrapOperation(
            method = "tick",
            at = @At(
                    value = "INVOKE",
                    target = "Lnet/minecraft/client/gui/screens/Screen;tick()V"
            )
    )
    private void oalgo$guardScreenTick(Screen screen, Operation<Void> original) {
        if (!PlaytestState.active || !PlaytestState.menuOpenExpected) {
            original.call(screen);
            return;
        }
        try {
            original.call(screen);
        } catch (Throwable t) {
            if (PlaytestLogger.isFatalError(t)) {
                PlaytestState.menuFailed = true;
                PlaytestLogger.get().recordFatalAndFlush("blocks", PlaytestState.pendingMenuBlockId, "screen_tick", t);
                PlaytestLogger.rethrowIfFatal(t);
            }
            PlaytestLogger.get().recordFailure("blocks", PlaytestState.pendingMenuBlockId, "screen_tick", t);
            PlaytestState.menuFailed = true;
            try {
                this.setScreen(null);
            } catch (Throwable ignored) {
                PlaytestLogger.rethrowIfFatal(ignored);
            }
        }
    }
}
