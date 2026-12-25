package com.oalgocraft.core.events;

import com.oalgocraft.core.OalgoCraft;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.Identifier;
import net.neoforged.bus.api.SubscribeEvent;
import net.neoforged.fml.common.EventBusSubscriber;
import net.neoforged.neoforge.event.OnDatapackSyncEvent;

/** Sends the space station recipes of Ad Astra to players. The planet menu shows their cost and needs them to build. */
@EventBusSubscriber(modid = OalgoCraft.MOD_ID)
public final class SpaceStationRecipes {
    private static final Identifier TYPE = Identifier.fromNamespaceAndPath("ad_astra", "space_station_recipe");

    private SpaceStationRecipes() {}

    @SubscribeEvent
    static void send(OnDatapackSyncEvent event) {
        BuiltInRegistries.RECIPE_TYPE.getOptional(TYPE).ifPresent(event::sendRecipes);
    }
}
