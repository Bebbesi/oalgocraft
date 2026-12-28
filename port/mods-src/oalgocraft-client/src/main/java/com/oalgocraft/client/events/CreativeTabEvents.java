package com.oalgocraft.client.events;

import com.oalgocraft.client.OalgoCraftClient;
import com.oalgocraft.client.creative.CreateUnifiedTabRegistry;
import com.oalgocraft.client.mixin.CreativeModeTabsAccessor;
import java.util.stream.Stream;
import net.minecraft.core.HolderLookup;
import net.minecraft.world.item.CreativeModeTab;
import net.neoforged.api.distmarker.Dist;
import net.neoforged.bus.api.SubscribeEvent;
import net.neoforged.fml.common.EventBusSubscriber;
import net.neoforged.neoforge.client.event.ClientPlayerNetworkEvent;

@EventBusSubscriber(modid = OalgoCraftClient.MOD_ID, value = Dist.CLIENT)
public final class CreativeTabEvents {
    private CreativeTabEvents() {
    }

    /**
     * Lets go of the registries of the world that the player leaves. They hold every recipe and, through the recipes,
     * every loot table. The parameters themselves stay: a null here would make the next integrated server build all
     * tabs again on its own thread.
     */
    @SubscribeEvent
    public static void onLoggingOut(ClientPlayerNetworkEvent.LoggingOut event) {
        CreateUnifiedTabRegistry.clear();
        CreativeModeTab.ItemDisplayParameters cached = CreativeModeTabsAccessor.oalgocraft$getCachedParameters();
        if (cached == null) return;
        CreativeModeTabsAccessor.oalgocraft$setCachedParameters(new CreativeModeTab.ItemDisplayParameters(
                cached.enabledFeatures(), cached.hasPermissions(), HolderLookup.Provider.create(Stream.empty())));
    }
}
