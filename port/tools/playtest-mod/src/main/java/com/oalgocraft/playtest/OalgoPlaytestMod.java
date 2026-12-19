package com.oalgocraft.playtest;

import com.oalgocraft.playtest.client.PlaytestClientHooks;
import net.neoforged.api.distmarker.Dist;
import net.neoforged.bus.api.EventPriority;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.fml.ModContainer;
import net.neoforged.fml.common.Mod;
import net.neoforged.neoforge.common.NeoForge;
import net.neoforged.neoforge.event.entity.player.PlayerEvent;

/**
 * Entry point for the test-only automated playtest harness and opt-in startup profiler.
 * Strictly a no-op unless enabled via {@code -Doalgocraft.playtest=true} or
 * {@code -Doalgocraft.profileStartup=true}.
 */
@Mod(OalgoPlaytestMod.MOD_ID)
public final class OalgoPlaytestMod {
    public static final String MOD_ID = "oalgocraft_playtest";

    public OalgoPlaytestMod(IEventBus modEventBus, ModContainer modContainer, Dist dist) {
        if (PlaytestConfig.PROFILE_STARTUP_ENABLED) {
            PlaytestLogger.LOG.info(
                    "[playtest-profile] Startup profiler ENABLED (minMs={})",
                    PlaytestConfig.PROFILE_MIN_MS
            );
            NeoForge.EVENT_BUS.addListener(EventPriority.HIGHEST, (PlayerEvent.PlayerLoggedInEvent e) ->
                    StartupProfiler.onLoginEventHighest(e.getEntity().getUUID()));
            NeoForge.EVENT_BUS.addListener(EventPriority.LOWEST, (PlayerEvent.PlayerLoggedInEvent e) ->
                    StartupProfiler.onLoginEventLowest(e.getEntity().getUUID(), e.getEntity().getGameProfile().name()));
        }

        if (PlaytestConfig.PLAYTEST_ENABLED) {
            PlaytestLogger.LOG.info(
                    "[playtest] Automated playtest harness ENABLED (phaseFilter='{}', useWithoutItem={}, resetCheckpoint={})",
                    PlaytestConfig.PHASE_FILTER,
                    PlaytestConfig.USE_ENABLED,
                    PlaytestConfig.RESET_CHECKPOINT
            );
            PlaytestRunner runner = new PlaytestRunner();
            NeoForge.EVENT_BUS.addListener(runner::onServerTick);
            NeoForge.EVENT_BUS.addListener(runner::onServerStopping);
            if (dist.isClient()) {
                PlaytestClientHooks.register();
            }
        }
    }
}
