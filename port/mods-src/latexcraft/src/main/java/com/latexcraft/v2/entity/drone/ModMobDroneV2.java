package com.latexcraft.v2.entity.drone;

import com.latexcraft.v2.ModIdsV2;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.MobCategory;
import net.minecraft.world.entity.SpawnPlacementTypes;
import net.minecraft.world.item.SpawnEggItem;
import net.minecraft.world.level.levelgen.Heightmap;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.event.entity.EntityAttributeCreationEvent;
import net.neoforged.neoforge.event.entity.RegisterSpawnPlacementsEvent;
import net.neoforged.neoforge.registries.DeferredHolder;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;

/**
 * Registry module for the LatexCraft v2.0 Industrial Containment Drone ({@code latexcraft:latex_drone})
 * and its spawn egg ({@code latexcraft:latex_drone_spawn_egg}).
 *
 * <p>Common-safe (zero client imports). Wired into the mod event bus by {@code w5-int-registries}
 * via {@link #register(IEventBus)}.
 */
public final class ModMobDroneV2 {

    public static final DeferredRegister.Entities ENTITY_TYPES =
            DeferredRegister.createEntities(ModIdsV2.MOD_ID);

    public static final DeferredRegister.Items ITEMS =
            DeferredRegister.createItems(ModIdsV2.MOD_ID);

    public static final DeferredHolder<EntityType<?>, EntityType<LatexDroneEntity>> LATEX_DRONE =
            ENTITY_TYPES.registerEntityType(
                    ModIdsV2.LATEX_DRONE,
                    LatexDroneEntity::new,
                    MobCategory.MONSTER,
                    builder -> builder
                            .sized(0.75f, 1.88f)
                            .eyeHeight(1.62f)
                            .clientTrackingRange(8)
                            .updateInterval(3)
            );

    public static final DeferredItem<SpawnEggItem> LATEX_DRONE_SPAWN_EGG =
            ITEMS.registerItem(
                    ModIdsV2.LATEX_DRONE_SPAWN_EGG,
                    SpawnEggItem::new,
                    props -> props.spawns(LATEX_DRONE.get())
            );

    private ModMobDroneV2() {}

    /** Registers default attributes for {@link #LATEX_DRONE}. */
    public static void registerAttributes(EntityAttributeCreationEvent event) {
        event.put(LATEX_DRONE.get(), LatexDroneEntity.createAttributes().build());
    }

    /** Registers natural ground spawn rules for {@link #LATEX_DRONE}. */
    public static void registerSpawnPlacements(RegisterSpawnPlacementsEvent event) {
        event.register(
                LATEX_DRONE.get(),
                SpawnPlacementTypes.ON_GROUND,
                Heightmap.Types.MOTION_BLOCKING_NO_LEAVES,
                LatexDroneEntity::checkDroneSpawnRules,
                RegisterSpawnPlacementsEvent.Operation.REPLACE
        );
    }

    /**
     * Attaches drone entity, spawn egg item, attribute creation, and spawn placement listeners to
     * the mod event bus.
     */
    public static void register(IEventBus modEventBus) {
        ENTITY_TYPES.register(modEventBus);
        ITEMS.register(modEventBus);
        modEventBus.addListener(ModMobDroneV2::registerAttributes);
        modEventBus.addListener(ModMobDroneV2::registerSpawnPlacements);
    }

    /** Ensures static registry holders initialize during mod setup. */
    public static void init() {}
}
