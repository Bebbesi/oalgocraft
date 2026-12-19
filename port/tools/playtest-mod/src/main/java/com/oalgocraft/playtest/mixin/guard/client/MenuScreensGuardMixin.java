package com.oalgocraft.playtest.mixin.guard.client;

import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.llamalad7.mixinextras.injector.wrapoperation.WrapOperation;
import com.oalgocraft.playtest.PlaytestLogger;
import com.oalgocraft.playtest.PlaytestState;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.screens.MenuScreens;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.Identifier;
import net.minecraft.world.inventory.AbstractContainerMenu;
import net.minecraft.world.inventory.MenuType;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;

@Mixin(MenuScreens.class)
public abstract class MenuScreensGuardMixin {
    @WrapOperation(
            method = "create",
            at = @At(
                    value = "INVOKE",
                    target = "Lnet/minecraft/client/gui/screens/MenuScreens$ScreenConstructor;fromPacket(Lnet/minecraft/network/chat/Component;Lnet/minecraft/world/inventory/MenuType;Lnet/minecraft/client/Minecraft;I)V"
            )
    )
    private static <T extends AbstractContainerMenu> void oalgo$guardMenuCreate(
            MenuScreens.ScreenConstructor<T, ?> ctor,
            Component title,
            MenuType<T> type,
            Minecraft mc,
            int containerId,
            Operation<Void> original
    ) {
        if (!PlaytestState.active) {
            original.call(ctor, title, type, mc, containerId);
            return;
        }
        try {
            original.call(ctor, title, type, mc, containerId);
        } catch (Throwable t) {
            // Prefer the packet's own modded MenuType key so an async packet from an earlier
            // useWithoutItem call in the same batch is never misattributed to pendingMenuBlockId.
            String id = null;
            if (type != null) {
                try {
                    Identifier key = BuiltInRegistries.MENU.getKey(type);
                    if (key != null && !"minecraft".equals(key.getNamespace())) {
                        id = key.toString();
                    }
                } catch (Throwable ignored) {
                    PlaytestLogger.rethrowIfFatal(ignored);
                }
            }
            if (id == null || id.isEmpty()) {
                id = PlaytestState.pendingMenuBlockId;
            }
            if (id == null || id.isEmpty()) {
                id = PlaytestState.currentEntryId;
            }
            String safeId = id != null && !id.isEmpty() ? id : "unknown";
            if (PlaytestLogger.isFatalError(t)) {
                PlaytestState.menuFailed = true;
                PlaytestLogger.get().recordFatalAndFlush("blocks", safeId, "menu_screen_create", t);
                PlaytestLogger.rethrowIfFatal(t);
            }
            PlaytestLogger.get().recordFailure("blocks", safeId, "menu_screen_create", t);
            if (PlaytestState.menuOpenExpected) {
                PlaytestState.menuFailed = true;
            }
            try {
                if (mc != null && mc.gui != null) {
                    mc.gui.setScreen(null);
                }
            } catch (Throwable ignored) {
                PlaytestLogger.rethrowIfFatal(ignored);
            }
        }
    }
}
