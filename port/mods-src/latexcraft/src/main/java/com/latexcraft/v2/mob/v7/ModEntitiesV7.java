package com.latexcraft.v2.mob.v7;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.mob.v7.canopy.ModMobsV7Canopy;
import com.latexcraft.v2.mob.v7.depth.ModMobsV7Depth;
import java.util.List;
import net.minecraft.world.item.SpawnEggItem;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.event.entity.EntityAttributeCreationEvent;
import net.neoforged.neoforge.event.entity.RegisterSpawnPlacementsEvent;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;

/**
 * Common-safe Wave v1.0.65 (V7 — "The Primordial Pantheon &amp; Living Realm") entity registry
 * uniting the 3 Aquatic &amp; Deep-Cavern Creatures ({@link ModMobsV7Depth}) and 3 Tentacled &amp;
 * Sky Canopy Creatures ({@link ModMobsV7Canopy}), all 6 Spawn Eggs, attributes, and natural spawn
 * placements (49 total living LatexCraft species).
 *
 * <p>Client renderers &amp; model layers live strictly inside
 * {@code com.latexcraft.v2.mob.v7.client.ModEntityRenderersV7} for dedicated-server safety.
 */
public final class ModEntitiesV7 {
    public static final DeferredRegister.Entities ENTITY_TYPES =
            DeferredRegister.createEntities(ModIdsV2.MOD_ID);

    public static final DeferredRegister.Items ITEMS =
            DeferredRegister.createItems(ModIdsV2.MOD_ID);

    public static final ModMobsV7Depth.RegisteredMobsV7Depth V7_DEPTH =
            ModMobsV7Depth.register(ENTITY_TYPES);

    public static final ModMobsV7Canopy.RegisteredMobsV7Canopy V7_CANOPY =
            ModMobsV7Canopy.register(ENTITY_TYPES);

    public static final List<DeferredItem<SpawnEggItem>> V7_DEPTH_SPAWN_EGGS =
            ModMobsV7Depth.registerSpawnEggs(ITEMS, V7_DEPTH);

    public static final List<DeferredItem<SpawnEggItem>> V7_CANOPY_SPAWN_EGGS =
            ModMobsV7Canopy.registerSpawnEggs(ITEMS, V7_CANOPY);

    private ModEntitiesV7() {}

    public static void registerAttributes(EntityAttributeCreationEvent event) {
        ModMobsV7Depth.registerAttributes(event);
        ModMobsV7Canopy.registerAttributes(event);
    }

    public static void registerSpawnPlacements(RegisterSpawnPlacementsEvent event) {
        ModMobsV7Depth.registerSpawnPlacements(event);
        ModMobsV7Canopy.registerSpawnPlacements(event);
    }

    public static void register(IEventBus modEventBus) {
        ENTITY_TYPES.register(modEventBus);
        ITEMS.register(modEventBus);
        modEventBus.addListener(ModEntitiesV7::registerAttributes);
        modEventBus.addListener(ModEntitiesV7::registerSpawnPlacements);
    }

    public static void init() {}
}
