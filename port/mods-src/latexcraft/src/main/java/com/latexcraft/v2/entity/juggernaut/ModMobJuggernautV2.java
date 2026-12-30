package com.latexcraft.v2.entity.juggernaut;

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
 * Common-safe deferred registrations for {@code latexcraft:vulcanized_juggernaut} and its spawn egg.
 *
 * <p>Calling {@link #register(IEventBus)} wires entity, spawn-egg, attribute creation, and spawn
 * placement listeners onto the mod event bus (matching {@code ModMobDroneV2}).
 */
public final class ModMobJuggernautV2 {

    public static final String ENTITY_ID = "vulcanized_juggernaut";
    public static final String SPAWN_EGG_ID = "vulcanized_juggernaut_spawn_egg";

    public static final DeferredRegister.Entities ENTITIES =
            DeferredRegister.createEntities(ModIdsV2.MOD_ID);

    public static final DeferredRegister.Items ITEMS =
            DeferredRegister.createItems(ModIdsV2.MOD_ID);

    public static final DeferredHolder<EntityType<?>, EntityType<VulcanizedJuggernautEntity>>
            VULCANIZED_JUGGERNAUT =
                    ENTITIES.registerEntityType(
                            ENTITY_ID,
                            VulcanizedJuggernautEntity::new,
                            MobCategory.MONSTER,
                            builder -> builder
                                    .sized(1.35F, 2.75F)
                                    .eyeHeight(2.38F)
                                    .fireImmune()
                                    .clientTrackingRange(10)
                                    .updateInterval(3));

    public static final DeferredItem<SpawnEggItem> VULCANIZED_JUGGERNAUT_SPAWN_EGG =
            ITEMS.registerItem(
                    SPAWN_EGG_ID,
                    SpawnEggItem::new,
                    props -> props.spawns(VULCANIZED_JUGGERNAUT.get()));

    private ModMobJuggernautV2() {}

    /** Attaches entity, spawn-egg, attribute, and spawn-placement listeners to the mod bus. */
    public static void register(IEventBus modEventBus) {
        ENTITIES.register(modEventBus);
        ITEMS.register(modEventBus);
        modEventBus.addListener(ModMobJuggernautV2::registerAttributes);
        modEventBus.addListener(ModMobJuggernautV2::registerSpawnPlacements);
    }

    /** Ensures static registry holders initialize during mod setup. */
    public static void init() {}

    /** Builds default attributes for {@link VulcanizedJuggernautEntity}. */
    public static AttributeSupplier createAttributes() {
        return VulcanizedJuggernautEntity.createAttributes().build();
    }

    /** Mod-bus listener for {@link EntityAttributeCreationEvent}. */
    public static void registerAttributes(EntityAttributeCreationEvent event) {
        event.put(VULCANIZED_JUGGERNAUT.get(), createAttributes());
    }

    /** Mod-bus listener for {@link RegisterSpawnPlacementsEvent}. */
    public static void registerSpawnPlacements(RegisterSpawnPlacementsEvent event) {
        event.register(
                VULCANIZED_JUGGERNAUT.get(),
                SpawnPlacementTypes.ON_GROUND,
                Heightmap.Types.MOTION_BLOCKING_NO_LEAVES,
                VulcanizedJuggernautEntity::checkJuggernautSpawnRules,
                RegisterSpawnPlacementsEvent.Operation.REPLACE);
    }
}
