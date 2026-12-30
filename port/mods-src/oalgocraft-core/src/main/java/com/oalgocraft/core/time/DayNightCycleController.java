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
    private static final float VANILLA_RATE = 1.0F;
    private static volatile Holder<WorldClock> overworldClock;
    private static volatile boolean appliedCustomRate;
    private static volatile boolean startupResetCheckPending;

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
        startupResetCheckPending = true;
        appliedCustomRate = false;
        syncRate(server);
    }

    @SubscribeEvent
    public static void onDatapackSync(OnDatapackSyncEvent event) {
        if (event.getPlayer() != null) {
            return;
        }
        DayNightCycleConfig.loadServer();
        syncRate(event.getPlayerList().getServer());
    }

    @SubscribeEvent
    public static void onServerTickPost(ServerTickEvent.Post event) {
        syncRate(event.getServer());
    }

    @SubscribeEvent
    public static void onServerStopped(ServerStoppedEvent event) {
        overworldClock = null;
        appliedCustomRate = false;
        startupResetCheckPending = false;
    }

    static float resolveDesiredRate(
            DayNightCycleConfig config,
            long totalTicks,
            float currentRate,
            boolean isPaused,
            boolean advanceTime,
            boolean wasManaged,
            boolean startupCheck
    ) {
        if (config == null || isPaused || !advanceTime) {
            return Float.NaN;
        }
        if (!config.enabled()) {
            if (wasManaged || (startupCheck && isKnownManagedRate(currentRate, config))) {
                return Math.abs(currentRate - VANILLA_RATE) > RATE_EPSILON ? VANILLA_RATE : Float.NaN;
            }
            return Float.NaN;
        }
        float desiredRate = config.rateForTime(totalTicks);
        return Math.abs(currentRate - desiredRate) > RATE_EPSILON ? desiredRate : Float.NaN;
    }

    private static boolean isKnownManagedRate(float rate, DayNightCycleConfig config) {
        return Math.abs(rate - config.dayRate()) <= RATE_EPSILON
                || Math.abs(rate - config.nightRate()) <= RATE_EPSILON
                || Math.abs(rate - DayNightCycleConfig.DEFAULT_DAY_RATE) <= RATE_EPSILON
                || Math.abs(rate - DayNightCycleConfig.DEFAULT_NIGHT_RATE) <= RATE_EPSILON;
    }

    static boolean shouldSkipSync(DayNightCycleConfig config, boolean wasManaged, boolean startupCheck) {
        return config == null || (!config.enabled() && !wasManaged && !startupCheck);
    }

    private static void syncRate(MinecraftServer server) {
        if (server == null) {
            return;
        }
        Holder<WorldClock> clock = overworldClock;
        if (clock == null) {
            return;
        }
        DayNightCycleConfig config = DayNightCycleConfig.current();
        boolean wasManaged = appliedCustomRate;
        boolean startupCheck = startupResetCheckPending;
        if (shouldSkipSync(config, wasManaged, startupCheck)) {
            return;
        }
        boolean advanceTime = server.getGlobalGameRules().get(GameRules.ADVANCE_TIME);
        ServerClockManager clockManager = server.clockManager();
        if (clockManager == null) {
            return;
        }
        ServerClockManager.ServerClockInstance instance = clockManager.getInstance(clock);
        if (instance == null) {
            return;
        }
        float desiredRate = resolveDesiredRate(
                config,
                instance.totalTicks(),
                instance.rate(),
                instance.isPaused(),
                advanceTime,
                wasManaged,
                startupCheck
        );
        if (!config.enabled()) {
            if (advanceTime && !instance.isPaused()) {
                if (appliedCustomRate) appliedCustomRate = false;
                if (startupResetCheckPending) startupResetCheckPending = false;
            }
            if (Float.isFinite(desiredRate)) {
                clockManager.setRate(clock, desiredRate);
            }
            return;
        }
        if (advanceTime && !instance.isPaused()) {
            if (startupResetCheckPending) startupResetCheckPending = false;
            if (!appliedCustomRate) appliedCustomRate = true;
            if (Float.isFinite(desiredRate)) {
                clockManager.setRate(clock, desiredRate);
            }
        }
    }
}
