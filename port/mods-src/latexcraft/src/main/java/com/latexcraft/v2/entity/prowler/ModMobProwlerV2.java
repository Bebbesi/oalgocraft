package com.latexcraft.v2.entity.prowler;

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
 * Common-safe registry module for the Glossy Latex Prowler ({@code latexcraft:latex_prowler})
 * and its spawn egg ({@code latexcraft:latex_prowler_spawn_egg}).
 *
 * <p>Calling {@link #register(IEventBus)} wires entity type, spawn egg, attributes, and spawn
 * placement listeners in a single call. Client renderer &amp; model layer registration live in
 * {@code com.latexcraft.v2.entity.prowler.client.ModMobProwlerV2Client#register(IEventBus)}.
 */
public final class ModMobProwlerV2 {
    public static final String ENTITY_ID = "latex_prowler";
    public static final String SPAWN_EGG_ID = "latex_prowler_spawn_egg";

    public static final DeferredRegister.Entities ENTITY_TYPES =
            DeferredRegister.createEntities(ModIdsV2.MOD_ID);

    public static final DeferredRegister.Items ITEMS =
            DeferredRegister.createItems(ModIdsV2.MOD_ID);

    public static final DeferredHolder<EntityType<?>, EntityType<LatexProwlerEntity>> LATEX_PROWLER =
            ENTITY_TYPES.registerEntityType(
                    ENTITY_ID,
                    LatexProwlerEntity::new,
                    MobCategory.MONSTER,
                    builder -> builder
                            .sized(0.95F, 0.90F)
                            .eyeHeight(0.72F)
                            .clientTrackingRange(10)
                            .updateInterval(2)
            );

    public static final DeferredItem<SpawnEggItem> LATEX_PROWLER_SPAWN_EGG =
            ITEMS.registerItem(
                    SPAWN_EGG_ID,
                    SpawnEggItem::new,
                    props -> props.spawns(LATEX_PROWLER.get())
            );

    private ModMobProwlerV2() {}

    /** Builds default attributes for {@link LatexProwlerEntity}. */
    public static AttributeSupplier createAttributes() {
        return LatexProwlerEntity.createAttributes().build();
    }

    /** Registers default attributes for {@link #LATEX_PROWLER}. */
    public static void registerAttributes(EntityAttributeCreationEvent event) {
        event.put(LATEX_PROWLER.get(), createAttributes());
    }

    /** Registers natural ground spawn rules for {@link #LATEX_PROWLER}. */
    public static void registerSpawnPlacements(RegisterSpawnPlacementsEvent event) {
        event.register(
                LATEX_PROWLER.get(),
                SpawnPlacementTypes.ON_GROUND,
                Heightmap.Types.MOTION_BLOCKING_NO_LEAVES,
                LatexProwlerEntity::checkProwlerSpawnRules,
                RegisterSpawnPlacementsEvent.Operation.REPLACE
        );
    }

    /**
     * Attaches prowler entity, spawn egg item, attribute creation, and spawn placement listeners
     * to the mod event bus.
     */
    public static void register(IEventBus modEventBus) {
        ENTITY_TYPES.register(modEventBus);
        ITEMS.register(modEventBus);
        modEventBus.addListener(ModMobProwlerV2::registerAttributes);
        modEventBus.addListener(ModMobProwlerV2::registerSpawnPlacements);
    }

    /** Ensures static registry holders initialize during mod setup. */
    public static void init() {}
}
