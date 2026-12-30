package com.latexcraft.v2.mob.v9;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.mob.v9.pack.ModMobsV9Pack;
import java.util.List;
import net.minecraft.world.item.SpawnEggItem;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.event.entity.EntityAttributeCreationEvent;
import net.neoforged.neoforge.event.entity.RegisterSpawnPlacementsEvent;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;

/**
 * Common-safe Wave v1.0.67 (V9 — "The Eternal Sovereign Masterpiece") entity registry uniting the
 * 4 Deep-Cavern &amp; Citadel Creatures ({@link ModMobsV9Pack}), all 4 Spawn Eggs, attributes, and
 * natural spawn placements (61 total living LatexCraft species).
 *
 * <p>Client renderers &amp; model layers live strictly inside
 * {@code com.latexcraft.v2.mob.v9.client.ModEntityRenderersV9} for dedicated-server side safety.
 */
public final class ModEntitiesV9 {
    public static final DeferredRegister.Entities ENTITY_TYPES =
            DeferredRegister.createEntities(ModIdsV2.MOD_ID);

    public static final DeferredRegister.Items ITEMS =
            DeferredRegister.createItems(ModIdsV2.MOD_ID);

    public static final ModMobsV9Pack.RegisteredMobsV9Pack V9_PACK =
            ModMobsV9Pack.register(ENTITY_TYPES);

    public static final List<DeferredItem<SpawnEggItem>> V9_PACK_SPAWN_EGGS =
            ModMobsV9Pack.registerSpawnEggs(ITEMS, V9_PACK);

    private ModEntitiesV9() {}

    public static void registerAttributes(EntityAttributeCreationEvent event) {
        ModMobsV9Pack.registerAttributes(event);
    }

    public static void registerSpawnPlacements(RegisterSpawnPlacementsEvent event) {
        ModMobsV9Pack.registerSpawnPlacements(event);
    }

    public static void register(IEventBus modEventBus) {
        ENTITY_TYPES.register(modEventBus);
        ITEMS.register(modEventBus);
        modEventBus.addListener(ModEntitiesV9::registerAttributes);
        modEventBus.addListener(ModEntitiesV9::registerSpawnPlacements);
    }

    public static void init() {}
}
