package com.latexcraft.v2.entity.swooper;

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
 * Common-safe registry module for the Iridescent Goo Swooper ({@code latexcraft:goo_swooper})
 * and its spawn egg ({@code latexcraft:goo_swooper_spawn_egg}).
 *
 * <p>Calling {@link #register(IEventBus)} wires entity type, spawn egg, attributes, and aerial
 * spawn placement listeners in a single call. Client renderer &amp; model layer registration live
 * in {@code com.latexcraft.v2.entity.swooper.client.ModMobSwooperV2Client#register(IEventBus)}.
 */
public final class ModMobSwooperV2 {
    public static final String ENTITY_ID = "goo_swooper";
    public static final String SPAWN_EGG_ID = "goo_swooper_spawn_egg";

    public static final DeferredRegister.Entities ENTITY_TYPES =
            DeferredRegister.createEntities(ModIdsV2.MOD_ID);

    public static final DeferredRegister.Items ITEMS =
            DeferredRegister.createItems(ModIdsV2.MOD_ID);

    public static final DeferredHolder<EntityType<?>, EntityType<GooSwooperEntity>> GOO_SWOOPER =
            ENTITY_TYPES.registerEntityType(
                    ENTITY_ID,
                    GooSwooperEntity::new,
                    MobCategory.MONSTER,
                    builder -> builder
                            .sized(1.05F, 0.85F)
                            .eyeHeight(0.45F)
                            .clientTrackingRange(12)
                            .updateInterval(2)
            );

    public static final DeferredItem<SpawnEggItem> GOO_SWOOPER_SPAWN_EGG =
            ITEMS.registerItem(
                    SPAWN_EGG_ID,
                    SpawnEggItem::new,
                    props -> props.spawns(GOO_SWOOPER.get())
            );

    private ModMobSwooperV2() {}

    /** Builds default attributes for {@link GooSwooperEntity}. */
    public static AttributeSupplier createAttributes() {
        return GooSwooperEntity.createAttributes().build();
    }

    /** Registers default attributes for {@link #GOO_SWOOPER}. */
    public static void registerAttributes(EntityAttributeCreationEvent event) {
        event.put(GOO_SWOOPER.get(), createAttributes());
    }

    /** Registers aerial spawn placement rules for {@link #GOO_SWOOPER}. */
    public static void registerSpawnPlacements(RegisterSpawnPlacementsEvent event) {
        event.register(
                GOO_SWOOPER.get(),
                SpawnPlacementTypes.NO_RESTRICTIONS,
                Heightmap.Types.MOTION_BLOCKING_NO_LEAVES,
                GooSwooperEntity::checkSwooperSpawnRules,
                RegisterSpawnPlacementsEvent.Operation.REPLACE
        );
    }

    /**
     * Attaches swooper entity, spawn egg item, attribute creation, and spawn placement listeners
     * to the mod event bus.
     */
    public static void register(IEventBus modEventBus) {
        ENTITY_TYPES.register(modEventBus);
        ITEMS.register(modEventBus);
        modEventBus.addListener(ModMobSwooperV2::registerAttributes);
        modEventBus.addListener(ModMobSwooperV2::registerSpawnPlacements);
    }

    /** Ensures static registry holders initialize during mod setup. */
    public static void init() {}
}
