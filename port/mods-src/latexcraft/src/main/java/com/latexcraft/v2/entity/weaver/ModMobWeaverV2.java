package com.latexcraft.v2.entity.weaver;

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
 * Common-safe registry module for the Obsidian Rubber Weaver ({@code latexcraft:rubber_weaver})
 * and its spawn egg ({@code latexcraft:rubber_weaver_spawn_egg}).
 *
 * <p>Calling {@link #register(IEventBus)} wires entity type, spawn egg, attributes, and spawn
 * placement listeners in a single call. Client renderer &amp; model layer registration live in
 * {@code com.latexcraft.v2.entity.weaver.client.ModMobWeaverV2Client#register(IEventBus)}.
 */
public final class ModMobWeaverV2 {
    public static final String ENTITY_ID = "rubber_weaver";
    public static final String SPAWN_EGG_ID = "rubber_weaver_spawn_egg";

    public static final DeferredRegister.Entities ENTITY_TYPES =
            DeferredRegister.createEntities(ModIdsV2.MOD_ID);

    public static final DeferredRegister.Items ITEMS =
            DeferredRegister.createItems(ModIdsV2.MOD_ID);

    public static final DeferredHolder<EntityType<?>, EntityType<RubberWeaverEntity>> RUBBER_WEAVER =
            ENTITY_TYPES.registerEntityType(
                    ENTITY_ID,
                    RubberWeaverEntity::new,
                    MobCategory.MONSTER,
                    builder -> builder
                            .sized(1.35F, 0.95F)
                            .eyeHeight(0.62F)
                            .clientTrackingRange(10)
                            .updateInterval(2)
            );

    public static final DeferredItem<SpawnEggItem> RUBBER_WEAVER_SPAWN_EGG =
            ITEMS.registerItem(
                    SPAWN_EGG_ID,
                    SpawnEggItem::new,
                    props -> props.spawns(RUBBER_WEAVER.get())
            );

    private ModMobWeaverV2() {}

    /** Builds default attributes for {@link RubberWeaverEntity}. */
    public static AttributeSupplier createAttributes() {
        return RubberWeaverEntity.createAttributes().build();
    }

    /** Registers default attributes for {@link #RUBBER_WEAVER}. */
    public static void registerAttributes(EntityAttributeCreationEvent event) {
        event.put(RUBBER_WEAVER.get(), createAttributes());
    }

    /** Registers natural ground spawn rules for {@link #RUBBER_WEAVER}. */
    public static void registerSpawnPlacements(RegisterSpawnPlacementsEvent event) {
        event.register(
                RUBBER_WEAVER.get(),
                SpawnPlacementTypes.ON_GROUND,
                Heightmap.Types.MOTION_BLOCKING_NO_LEAVES,
                RubberWeaverEntity::checkWeaverSpawnRules,
                RegisterSpawnPlacementsEvent.Operation.REPLACE
        );
    }

    /**
     * Attaches weaver entity, spawn egg item, attribute creation, and spawn placement listeners
     * to the mod event bus.
     */
    public static void register(IEventBus modEventBus) {
        ENTITY_TYPES.register(modEventBus);
        ITEMS.register(modEventBus);
        modEventBus.addListener(ModMobWeaverV2::registerAttributes);
        modEventBus.addListener(ModMobWeaverV2::registerSpawnPlacements);
    }

    /** Ensures static registry holders initialize during mod setup. */
    public static void init() {}
}
