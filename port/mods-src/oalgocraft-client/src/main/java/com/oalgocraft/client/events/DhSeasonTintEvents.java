package com.oalgocraft.client.events;

import com.oalgocraft.client.OalgoCraftClient;
import com.oalgocraft.client.dh.DhSeasonTintSync;
import java.lang.ref.WeakReference;
import net.minecraft.client.Minecraft;
import net.minecraft.client.multiplayer.ClientLevel;
import net.neoforged.api.distmarker.Dist;
import net.neoforged.bus.api.SubscribeEvent;
import net.neoforged.fml.common.EventBusSubscriber;
import net.neoforged.neoforge.client.event.ClientPlayerNetworkEvent;
import net.neoforged.neoforge.client.event.ClientTickEvent;
import net.neoforged.neoforge.event.level.LevelEvent;
import org.jspecify.annotations.Nullable;

/**
 * Hooks client ticks to keep Distant Horizons' biome tint and render caches synchronized with
 * SereneSeasons sub-season packets and transitions.
 */
@EventBusSubscriber(modid = OalgoCraftClient.MOD_ID, value = Dist.CLIENT)
public final class DhSeasonTintEvents {
    private static final long POLL_INTERVAL_TICKS = 10L;

    private static long tickCounter = 0L;
    private static @Nullable WeakReference<ClientLevel> lastObservedLevelRef;

    private DhSeasonTintEvents() {}

    @SubscribeEvent
    public static void onClientTickPost(ClientTickEvent.Post event) {
        Minecraft mc = Minecraft.getInstance();
        ClientLevel level = mc != null ? mc.level : null;
        tickCounter++;
        ClientLevel lastObservedLevel = lastObservedLevelRef != null ? lastObservedLevelRef.get() : null;
        if (level == null) {
            if (lastObservedLevelRef != null) {
                lastObservedLevelRef = null;
                DhSeasonTintSync.onClientTick(null, tickCounter);
            }
            return;
        }
        boolean levelChanged = (level != lastObservedLevel);
        if (levelChanged) {
            lastObservedLevelRef = new WeakReference<>(level);
        }
        if (levelChanged || (tickCounter % POLL_INTERVAL_TICKS) == 0L) {
            DhSeasonTintSync.onClientTick(level, tickCounter);
        }
    }

    @SubscribeEvent
    public static void onLevelUnload(LevelEvent.Unload event) {
        if (!(event.getLevel() instanceof ClientLevel unloaded)) {
            return;
        }
        ClientLevel lastObservedLevel = lastObservedLevelRef != null ? lastObservedLevelRef.get() : null;
        if (lastObservedLevel == unloaded || lastObservedLevel == null && lastObservedLevelRef != null) {
            lastObservedLevelRef = null;
            DhSeasonTintSync.onClientTick(null, tickCounter);
        }
    }

    @SubscribeEvent
    public static void onLoggingOut(ClientPlayerNetworkEvent.LoggingOut event) {
        lastObservedLevelRef = null;
        DhSeasonTintSync.onClientTick(null, tickCounter);
    }
}
