package com.oalgocraft.core;

import com.mojang.logging.LogUtils;
import com.oalgocraft.core.compat.GravestoneCuriosSupport;
import com.oalgocraft.core.compat.NourishedReadmeBridge;
import com.oalgocraft.core.crafting.CraftingConflictManager;
import com.oalgocraft.core.events.TemptRangeAttributeCompat;
import com.oalgocraft.core.network.ModNetwork;
import com.oalgocraft.core.perf.BlockStateCacheDedup;
import com.oalgocraft.core.perf.DataFixerCaches;
import com.oalgocraft.core.perf.MixinCacheCleaner;
import com.oalgocraft.core.perf.ValueInterner;
import com.oalgocraft.core.progression.QuestAgeProgression;
import com.oalgocraft.core.resources.LegacyDataMapBridge;
import com.oalgocraft.core.resources.AdAstraSuits;
import com.oalgocraft.core.resources.LegacyEnchantItems;
import com.oalgocraft.core.resources.LegacyItemMethods;
import com.oalgocraft.core.resources.LegacyRepairItems;
import net.neoforged.bus.api.EventPriority;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.fml.common.Mod;
import net.neoforged.fml.event.lifecycle.FMLLoadCompleteEvent;
import net.neoforged.fml.loading.FMLEnvironment;
import net.neoforged.neoforge.common.NeoForge;
import org.slf4j.Logger;

@Mod(OalgoCraft.MOD_ID)
public final class OalgoCraft {
    public static final String MOD_ID = "oalgocraft";
    public static final Logger LOG = LogUtils.getLogger();

    public OalgoCraft(IEventBus modBus) {
        // Pin DataFixerUpper across boot until ServerStartedEvent ("Done") on servers or
        // FMLLoadCompleteEvent on clients so idle eviction never forces a second DFU rebuild mid-boot.
        DataFixerCaches.pinBoot();
        NourishedReadmeBridge.materializeBundledReadmes();
        modBus.addListener(ModNetwork::register);
        modBus.addListener(EventPriority.LOWEST, LegacyDataMapBridge::onModifyDefaultComponents);
        modBus.addListener(EventPriority.LOWEST, LegacyEnchantItems::onModifyDefaultComponents);
        modBus.addListener(EventPriority.LOWEST, LegacyItemMethods::onModifyDefaultComponents);
        modBus.addListener(EventPriority.LOWEST, LegacyRepairItems::onModifyDefaultComponents);
        modBus.addListener(EventPriority.LOWEST, AdAstraSuits::onModifyDefaultComponents);
        modBus.addListener(EventPriority.LOWEST, TemptRangeAttributeCompat::onModifyEntityAttributes);
        modBus.addListener(EventPriority.LOWEST, OalgoCraft::onLoadComplete);
        NeoForge.EVENT_BUS.addListener(LegacyDataMapBridge::onTagsUpdated);
        NeoForge.EVENT_BUS.addListener(DataFixerCaches::onServerAboutToStart);
        NeoForge.EVENT_BUS.addListener(DataFixerCaches::onServerStarted);
        NeoForge.EVENT_BUS.addListener(DataFixerCaches::onServerStopped);
        QuestAgeProgression.registerCompletionListener();
        GravestoneCuriosSupport.registerEvents();
    }

    private static void onLoadComplete(FMLLoadCompleteEvent event) {
        // FMLLoadCompleteEvent is a ParallelDispatchEvent; enqueueWork runs serially on the
        // main/sync thread after all modloading-worker threads finish, avoiding races with
        // SpongeMixin's unsynchronized ClassInfo.cache HashMap and late registry workers.
        event.enqueueWork(() -> {
            BlockStateCacheDedup.clearAfterBoot();
            ValueInterner.clearBootTables();
            MixinCacheCleaner.pruneOnceAfterLoadComplete();
            CraftingConflictManager.registerFastBenchExplicitResolver();
            // Dedicated servers keep DFU pinned until ServerStartedEvent ("Done") after world load.
            // Clients release here (and re-pin during integrated server startup via ServerAboutToStartEvent).
            if (FMLEnvironment.getDist() == null || !FMLEnvironment.getDist().isDedicatedServer()) {
                DataFixerCaches.unpinBoot();
            }
        });
    }
}
