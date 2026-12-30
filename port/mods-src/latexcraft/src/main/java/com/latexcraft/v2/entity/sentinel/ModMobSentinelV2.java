package com.latexcraft.v2.entity.sentinel;

import com.latexcraft.v2.ModIdsV2;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.MobCategory;
import net.minecraft.world.entity.SpawnPlacementTypes;
import net.minecraft.world.entity.ai.attributes.AttributeSupplier;
import net.minecraft.world.item.SpawnEggItem;
import net.minecraft.world.level.levelgen.Heightmap;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.event.entity.EntityAttributeCreationEvent;
import net.neoforged.neoforge.event.entity.RegisterSpawnPlacementsEvent;
import net.neoforged.neoforge.registries.DeferredHolder;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;

/**
 * Common-safe deferred registrations for {@code latexcraft:spire_sentinel} and its spawn egg.
 */
public final class ModMobSentinelV2 {

    public static final String ENTITY_ID = "spire_sentinel";
    public static final String SPAWN_EGG_ID = "spire_sentinel_spawn_egg";

    public static final DeferredRegister.Entities ENTITIES =
            DeferredRegister.createEntities(ModIdsV2.MOD_ID);

    public static final DeferredRegister.Items ITEMS =
            DeferredRegister.createItems(ModIdsV2.MOD_ID);

    public static final DeferredHolder<EntityType<?>, EntityType<SpireSentinelEntity>>
            SPIRE_SENTINEL =
                    ENTITIES.registerEntityType(
                            ENTITY_ID,
                            SpireSentinelEntity::new,
                            MobCategory.MONSTER,
                            builder -> builder
                                    .sized(1.15F, 1.95F)
                                    .eyeHeight(1.05F)
                                    .fireImmune()
                                    .clientTrackingRange(10)
                                    .updateInterval(2));

    public static final DeferredItem<SpawnEggItem> SPIRE_SENTINEL_SPAWN_EGG =
            ITEMS.registerItem(
                    SPAWN_EGG_ID,
                    SpawnEggItem::new,
                    props -> props.spawns(SPIRE_SENTINEL.get()));

    private ModMobSentinelV2() {}

    /** Attaches entity, spawn-egg, attribute, and spawn-placement listeners to the mod bus. */
    public static void register(IEventBus modEventBus) {
        ENTITIES.register(modEventBus);
        ITEMS.register(modEventBus);
        modEventBus.addListener(ModMobSentinelV2::registerAttributes);
        modEventBus.addListener(ModMobSentinelV2::registerSpawnPlacements);
    }

    /** Ensures static registry holders initialize during mod setup. */
    public static void init() {}

    /** Builds default attributes for {@link SpireSentinelEntity}. */
    public static AttributeSupplier createAttributes() {
        return SpireSentinelEntity.createAttributes().build();
    }

    /** Mod-bus listener for {@link EntityAttributeCreationEvent}. */
    public static void registerAttributes(EntityAttributeCreationEvent event) {
        event.put(SPIRE_SENTINEL.get(), createAttributes());
    }

    /** Mod-bus listener for {@link RegisterSpawnPlacementsEvent}. */
    public static void registerSpawnPlacements(RegisterSpawnPlacementsEvent event) {
        event.register(
                SPIRE_SENTINEL.get(),
                SpawnPlacementTypes.NO_RESTRICTIONS,
                Heightmap.Types.MOTION_BLOCKING_NO_LEAVES,
                SpireSentinelEntity::checkSentinelSpawnRules,
                RegisterSpawnPlacementsEvent.Operation.REPLACE);
    }
}
