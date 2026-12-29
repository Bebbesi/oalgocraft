package com.latexcraft.leash.client;

import com.latexcraft.leash.LeashClientCache;
import com.latexcraft.leash.LeashNetwork;
import com.mojang.blaze3d.platform.InputConstants;
import net.minecraft.client.KeyMapping;
import net.minecraft.client.Minecraft;
import net.minecraft.client.player.LocalPlayer;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.client.event.ClientPlayerNetworkEvent;
import net.neoforged.neoforge.client.event.ClientTickEvent;
import net.neoforged.neoforge.client.event.RegisterKeyMappingsEvent;
import net.neoforged.neoforge.client.network.ClientPacketDistributor;
import net.neoforged.neoforge.client.settings.KeyConflictContext;
import net.neoforged.neoforge.client.settings.KeyModifier;
import net.neoforged.neoforge.common.NeoForge;
import net.neoforged.neoforge.event.entity.EntityLeaveLevelEvent;
import net.neoforged.neoforge.event.level.LevelEvent;

import java.util.concurrent.atomic.AtomicBoolean;

/**
 * Client-only handler for the {@code Shift+K} instant leash release shortcut and
 * {@link LeashClientCache} cleanup on world/server disconnect.
 * <p>
 * Lives in the {@code .client} subpackage and must ONLY be invoked from client-side initialization
 * ({@code Dist.CLIENT}, e.g. {@code LatexClientSetup}).
 */
public final class LeashClientHandler {

    private static final AtomicBoolean INITIALIZED = new AtomicBoolean(false);

    public static final KeyMapping RELEASE_LEASH_KEY = new KeyMapping(
            "key.latexcraft.leash_release",
            InputConstants.Type.KEYBOARD,
            InputConstants.KEY_K,
            KeyMapping.Category.GAMEPLAY
    );

    private LeashClientHandler() {
    }

    /**
     * Registers client keybind and tick/disconnect listeners. Safe to invoke once from client setup.
     */
    public static void initClient(IEventBus modEventBus) {
        if (INITIALIZED.compareAndSet(false, true)) {
            modEventBus.addListener(LeashClientHandler::onRegisterKeyMappings);
            NeoForge.EVENT_BUS.addListener(LeashClientHandler::onClientTick);
            NeoForge.EVENT_BUS.addListener(LeashClientHandler::onClientLoggingOut);
            NeoForge.EVENT_BUS.addListener(LeashClientHandler::onClientEntityLeaveLevel);
            NeoForge.EVENT_BUS.addListener(LeashClientHandler::onClientLevelUnload);
        }
    }

    private static void onRegisterKeyMappings(RegisterKeyMappingsEvent event) {
        event.register(RELEASE_LEASH_KEY);
    }

    private static void onClientTick(ClientTickEvent.Post event) {
        Minecraft mc = Minecraft.getInstance();
        LocalPlayer player = mc.player;
        if (player == null || !KeyConflictContext.IN_GAME.isActive()) {
            return;
        }
        boolean triggered = false;
        while (RELEASE_LEASH_KEY.consumeClick()) {
            triggered = true;
        }
        if (triggered) {
            boolean shiftHeld = KeyModifier.SHIFT.isActive(KeyConflictContext.IN_GAME)
                    || player.isShiftKeyDown();
            if (shiftHeld) {
                ClientPacketDistributor.sendToServer(LeashNetwork.LeashReleasePayload.INSTANCE);
            }
        }
    }

    private static void onClientLoggingOut(ClientPlayerNetworkEvent.LoggingOut event) {
        LeashClientCache.clear();
    }

    private static void onClientEntityLeaveLevel(EntityLeaveLevelEvent event) {
        if (event.getLevel().isClientSide()) {
            LeashClientCache.remove(event.getEntity().getId());
        }
    }

    private static void onClientLevelUnload(LevelEvent.Unload event) {
        if (event.getLevel().isClientSide()) {
            LeashClientCache.clear();
        }
    }
}
