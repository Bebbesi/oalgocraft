package com.latexcraft.v2.entity.hound;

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
 * Common-safe deferred registrations for {@code latexcraft:abyssal_goo_hound} and its spawn egg.
 */
public final class ModMobHoundV2 {

    public static final String ENTITY_ID = "abyssal_goo_hound";
    public static final String SPAWN_EGG_ID = "abyssal_goo_hound_spawn_egg";

    public static final DeferredRegister.Entities ENTITIES =
            DeferredRegister.createEntities(ModIdsV2.MOD_ID);

    public static final DeferredRegister.Items ITEMS =
            DeferredRegister.createItems(ModIdsV2.MOD_ID);

    public static final DeferredHolder<EntityType<?>, EntityType<AbyssalGooHoundEntity>>
            ABYSSAL_GOO_HOUND =
                    ENTITIES.registerEntityType(
                            ENTITY_ID,
                            AbyssalGooHoundEntity::new,
                            MobCategory.MONSTER,
                            builder -> builder
                                    .sized(0.95F, 0.92F)
                                    .eyeHeight(0.72F)
                                    .clientTrackingRange(8)
                                    .updateInterval(2));

    public static final DeferredItem<SpawnEggItem> ABYSSAL_GOO_HOUND_SPAWN_EGG =
            ITEMS.registerItem(
                    SPAWN_EGG_ID,
                    SpawnEggItem::new,
                    props -> props.spawns(ABYSSAL_GOO_HOUND.get()));

    private ModMobHoundV2() {}

    /** Attaches entity, spawn-egg, attribute, and spawn-placement listeners to the mod bus. */
    public static void register(IEventBus modEventBus) {
        ENTITIES.register(modEventBus);
        ITEMS.register(modEventBus);
        modEventBus.addListener(ModMobHoundV2::registerAttributes);
        modEventBus.addListener(ModMobHoundV2::registerSpawnPlacements);
    }

    /** Ensures static registry holders initialize during mod setup. */
    public static void init() {}

    /** Builds default attributes for {@link AbyssalGooHoundEntity}. */
    public static AttributeSupplier createAttributes() {
        return AbyssalGooHoundEntity.createAttributes().build();
    }

    /** Mod-bus listener for {@link EntityAttributeCreationEvent}. */
    public static void registerAttributes(EntityAttributeCreationEvent event) {
        event.put(ABYSSAL_GOO_HOUND.get(), createAttributes());
    }

    /** Mod-bus listener for {@link RegisterSpawnPlacementsEvent}. */
    public static void registerSpawnPlacements(RegisterSpawnPlacementsEvent event) {
        event.register(
                ABYSSAL_GOO_HOUND.get(),
                SpawnPlacementTypes.ON_GROUND,
                Heightmap.Types.MOTION_BLOCKING_NO_LEAVES,
                AbyssalGooHoundEntity::checkHoundSpawnRules,
                RegisterSpawnPlacementsEvent.Operation.REPLACE);
    }
}
