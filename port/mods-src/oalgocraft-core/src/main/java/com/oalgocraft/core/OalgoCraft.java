package com.oalgocraft.core;

import com.mojang.logging.LogUtils;
import com.oalgocraft.core.events.TemptRangeAttributeCompat;
import com.oalgocraft.core.network.ModNetwork;
import com.oalgocraft.core.perf.BlockStateCacheDedup;
import com.oalgocraft.core.perf.MixinCacheCleaner;
import com.oalgocraft.core.perf.ValueInterner;
import com.oalgocraft.core.progression.QuestAgeProgression;
import com.oalgocraft.core.resources.LegacyDataMapBridge;
import net.neoforged.bus.api.EventPriority;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.fml.common.Mod;
import net.neoforged.fml.event.lifecycle.FMLLoadCompleteEvent;
import net.neoforged.neoforge.common.NeoForge;
import org.slf4j.Logger;

@Mod(OalgoCraft.MOD_ID)
public final class OalgoCraft {
    public static final String MOD_ID = "oalgocraft";
    public static final Logger LOG = LogUtils.getLogger();

    public OalgoCraft(IEventBus modBus) {
        modBus.addListener(ModNetwork::register);
        modBus.addListener(EventPriority.LOWEST, LegacyDataMapBridge::onModifyDefaultComponents);
        modBus.addListener(EventPriority.LOWEST, TemptRangeAttributeCompat::onModifyEntityAttributes);
        modBus.addListener(EventPriority.LOWEST, OalgoCraft::onLoadComplete);
        NeoForge.EVENT_BUS.addListener(LegacyDataMapBridge::onTagsUpdated);
        QuestAgeProgression.registerCompletionListener();
    }

    private static void onLoadComplete(FMLLoadCompleteEvent event) {
        BlockStateCacheDedup.clearAfterBoot();
        ValueInterner.clearBootTables();
        MixinCacheCleaner.pruneOnceAfterLoadComplete();
    }
}
