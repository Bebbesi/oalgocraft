package com.oalgocraft.core.time;

import com.oalgocraft.core.OalgoCraft;
import net.minecraft.core.Holder;
import net.minecraft.core.registries.Registries;
import net.minecraft.server.MinecraftServer;
import net.minecraft.world.clock.ServerClockManager;
import net.minecraft.world.clock.WorldClock;
import net.minecraft.world.clock.WorldClocks;
import net.minecraft.world.level.gamerules.GameRules;
import net.neoforged.bus.api.SubscribeEvent;
import net.neoforged.fml.common.EventBusSubscriber;
import net.neoforged.neoforge.event.OnDatapackSyncEvent;
import net.neoforged.neoforge.event.server.ServerStartedEvent;
import net.neoforged.neoforge.event.server.ServerStoppedEvent;
import net.neoforged.neoforge.event.tick.ServerTickEvent;

/**
 * Adjusts only the Overworld {@link WorldClock} rate between day and night via MC 26.4's native
 * {@link ServerClockManager#setRate(Holder, float)} API.
 * <p>
 * Because {@code ClientClockManager} natively interpolates sky/sun/moon/fog at the synced rate,
 * this broadcasts at most two {@code ClientboundSetTimePacket} updates per full day/night cycle
 * and leaves all other gameplay, sleep, mob, and mod systems untouched.
 */
@EventBusSubscriber(modid = OalgoCraft.MOD_ID)
public final class DayNightCycleController {
    private static final float RATE_EPSILON = 1.0E-4F;
    private static volatile Holder<WorldClock> overworldClock;

    private DayNightCycleController() {
    }

    @SubscribeEvent
    public static void onServerStarted(ServerStartedEvent event) {
        DayNightCycleConfig.loadServer();
        MinecraftServer server = event.getServer();
        overworldClock = server.registryAccess()
                .lookup(Registries.WORLD_CLOCK)
                .flatMap(registry -> registry.get(WorldClocks.OVERWORLD))
                .orElse(null);
        syncRate(server);
    }

    @SubscribeEvent
    public static void onDatapackSync(OnDatapackSyncEvent event) {
        if (event.getPlayer() != null) {
            return;
        }
        DayNightCycleConfig.loadServer();
    }

    @SubscribeEvent
    public static void onServerTickPost(ServerTickEvent.Post event) {
        syncRate(event.getServer());
    }

    @SubscribeEvent
    public static void onServerStopped(ServerStoppedEvent event) {
        overworldClock = null;
    }

    private static void syncRate(MinecraftServer server) {
        if (server == null) {
            return;
        }
        DayNightCycleConfig config = DayNightCycleConfig.current();
        Holder<WorldClock> clock = overworldClock;
        if (!config.enabled() || clock == null) {
            return;
        }
        if (!server.getGlobalGameRules().get(GameRules.ADVANCE_TIME)) {
            return;
        }
        ServerClockManager clockManager = server.clockManager();
        ServerClockManager.ServerClockInstance instance = clockManager.getInstance(clock);
        if (instance.isPaused()) {
            return;
        }
        float desiredRate = config.rateForTime(instance.totalTicks());
        if (Math.abs(instance.rate() - desiredRate) > RATE_EPSILON) {
            clockManager.setRate(clock, desiredRate);
        }
    }
}
