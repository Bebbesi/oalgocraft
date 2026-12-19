package com.oalgocraft.playtest.mixin.guard.client;

import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.llamalad7.mixinextras.injector.wrapoperation.WrapOperation;
import com.oalgocraft.playtest.PlaytestLogger;
import com.oalgocraft.playtest.PlaytestState;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.network.RegistryFriendlyByteBuf;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.Identifier;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.inventory.AbstractContainerMenu;
import net.minecraft.world.inventory.MenuType;
import net.neoforged.neoforge.entity.IEntityWithComplexSpawn;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;

/**
 * Playtest-only guard around NeoForge's {@code ClientPayloadHandler} {@code AdvancedOpenScreenPayload}
 * and {@code AdvancedAddEntityPayload} handlers, which otherwise catch {@link Throwable} and call
 * {@code IPayloadContext.disconnect(...)} directly (bypassing {@code onPacketError}).
 */
@Mixin(targets = "net.neoforged.neoforge.client.network.ClientPayloadHandler")
public abstract class ClientPayloadHandlerGuardMixin {
    @WrapOperation(
            method = "handle(Lnet/neoforged/neoforge/network/payload/AdvancedOpenScreenPayload;Lnet/neoforged/neoforge/network/handling/IPayloadContext;)V",
            at = @At(
                    value = "INVOKE",
                    target = "Lnet/neoforged/neoforge/client/network/ClientPayloadHandler;createMenuScreen(Lnet/minecraft/network/chat/Component;Lnet/minecraft/world/inventory/MenuType;ILnet/minecraft/network/RegistryFriendlyByteBuf;)V"
            )
    )
    private static <T extends AbstractContainerMenu> void oalgo$guardAdvancedOpenScreen(
            Component name,
            MenuType<T> menuType,
            int windowId,
            RegistryFriendlyByteBuf buf,
            Operation<Void> original
    ) {
        if (!PlaytestState.active) {
            original.call(name, menuType, windowId, buf);
            return;
        }
        try {
            original.call(name, menuType, windowId, buf);
        } catch (Throwable t) {
            String id = null;
            if (menuType != null) {
                try {
                    Identifier key = BuiltInRegistries.MENU.getKey(menuType);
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
            if (PlaytestState.menuOpenExpected) {
                PlaytestState.menuFailed = true;
            }
            if (PlaytestLogger.isFatalError(t)) {
                PlaytestLogger.get().recordFatalAndFlush("blocks", safeId, "advanced_open_screen", t);
                PlaytestLogger.rethrowIfFatal(t);
            }
            PlaytestLogger.get().recordFailure("blocks", safeId, "advanced_open_screen", t);
        }
    }

    @WrapOperation(
            method = "handle(Lnet/neoforged/neoforge/network/payload/AdvancedAddEntityPayload;Lnet/neoforged/neoforge/network/handling/IPayloadContext;)V",
            at = @At(
                    value = "INVOKE",
                    target = "Lnet/neoforged/neoforge/entity/IEntityWithComplexSpawn;readSpawnData(Lnet/minecraft/network/RegistryFriendlyByteBuf;)V"
            )
    )
    private static void oalgo$guardAdvancedAddEntity(
            IEntityWithComplexSpawn entity,
            RegistryFriendlyByteBuf buf,
            Operation<Void> original
    ) {
        if (!PlaytestState.active) {
            original.call(entity, buf);
            return;
        }
        try {
            original.call(entity, buf);
        } catch (Throwable t) {
            String id = PlaytestState.currentEntryId;
            if (entity instanceof Entity e) {
                try {
                    String tracked = PlaytestState.trackedEntityKey(e.getId());
                    if (tracked != null && !tracked.isEmpty()) {
                        id = tracked;
                    }
                } catch (Throwable ignored) {
                    PlaytestLogger.rethrowIfFatal(ignored);
                }
            }
            String safeId = id != null && !id.isEmpty() ? id : "unknown";
            if (PlaytestLogger.isFatalError(t)) {
                PlaytestLogger.get().recordFatalAndFlush("entities", safeId, "advanced_add_entity", t);
                PlaytestLogger.rethrowIfFatal(t);
            }
            PlaytestLogger.get().recordFailure("entities", safeId, "advanced_add_entity", t);
        }
    }
}
