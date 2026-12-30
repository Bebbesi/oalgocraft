package com.oalgocraft.core.mem;

import com.oalgocraft.core.OalgoCraft;
import com.oalgocraft.core.worldgen.wgaccel.DiskColumns;
import net.neoforged.bus.api.SubscribeEvent;
import net.neoforged.fml.common.EventBusSubscriber;
import net.neoforged.neoforge.event.OnDatapackSyncEvent;
import net.neoforged.neoforge.event.server.ServerStoppedEvent;

/**
 * Clears {@link EncoderCacheRegistry} and bumps {@link CreativeTabMemoCache} on server stop and
 * datapack reload/sync so registry-scoped DFU/Codec encodings do not leak across worlds or reloads.
 */
@EventBusSubscriber(modid = OalgoCraft.MOD_ID)
public final class MemOptEvents {
    private MemOptEvents() {}

    @SubscribeEvent
    public static void onServerStopped(ServerStoppedEvent event) {
        EncoderCacheRegistry.clearAll("server-stopped");
        DiskColumns.clearCache();
    }

    @SubscribeEvent
    public static void onDatapackSync(OnDatapackSyncEvent event) {
        if (event.getPlayer() == null) {
            // Player == null signals a full datapack reload broadcast to all players.
            EncoderCacheRegistry.clearAll("datapack-reload");
        }
    }
}
