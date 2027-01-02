package com.latexcraft.v3.mob.fanatic;

import com.latexcraft.ModIds;
import java.util.List;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.MobCategory;
import net.minecraft.world.entity.SpawnPlacementTypes;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.SpawnEggItem;
import net.minecraft.world.level.levelgen.Heightmap;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.event.entity.EntityAttributeCreationEvent;
import net.neoforged.neoforge.event.entity.RegisterSpawnPlacementsEvent;
import net.neoforged.neoforge.registries.DeferredHolder;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;

/**
 * Common/server-safe DeferredRegister module for the 4 Latex Fanatic Cultist mobs, their spawn
 * eggs, and the dropped {@code v3_fanatic_cloth} ritual fabric material.
 *
 * <p>Wired deterministically via {@code tools/v3_fragments/lc2_mob_fanatics.json} into
 * {@code ModV3Bootstrap} (register + attributes_method + spawn_placements_method).
 */
public final class ModMobFanaticsV3 {

    // Entity IDs (4)
    public static final String V3_FANATIC_ACOLYTE = "v3_fanatic_acolyte";
    public static final String V3_FANATIC_FLAGELLANT = "v3_fanatic_flagellant";
    public static final String V3_FANATIC_CENOBITE_WARDEN = "v3_fanatic_cenobite_warden";
    public static final String V3_FANATIC_CHORISTER = "v3_fanatic_chorister";

    // Spawn Egg IDs (4)
    public static final String V3_FANATIC_ACOLYTE_SPAWN_EGG = V3_FANATIC_ACOLYTE + "_spawn_egg";
    public static final String V3_FANATIC_FLAGELLANT_SPAWN_EGG = V3_FANATIC_FLAGELLANT + "_spawn_egg";
    public static final String V3_FANATIC_CENOBITE_WARDEN_SPAWN_EGG = V3_FANATIC_CENOBITE_WARDEN + "_spawn_egg";
    public static final String V3_FANATIC_CHORISTER_SPAWN_EGG = V3_FANATIC_CHORISTER + "_spawn_egg";

    // Ritual Material Drop ID (1)
    public static final String V3_FANATIC_CLOTH = "v3_fanatic_cloth";

    public static final List<String> ALL_ENTITY_IDS = List.of(
            V3_FANATIC_ACOLYTE,
            V3_FANATIC_FLAGELLANT,
            V3_FANATIC_CENOBITE_WARDEN,
            V3_FANATIC_CHORISTER
    );

    public static final List<String> ALL_SPAWN_EGG_IDS = List.of(
            V3_FANATIC_ACOLYTE_SPAWN_EGG,
            V3_FANATIC_FLAGELLANT_SPAWN_EGG,
            V3_FANATIC_CENOBITE_WARDEN_SPAWN_EGG,
            V3_FANATIC_CHORISTER_SPAWN_EGG
    );

    public static final List<String> ALL_ITEM_IDS = List.of(
            V3_FANATIC_CLOTH,
            V3_FANATIC_ACOLYTE_SPAWN_EGG,
            V3_FANATIC_FLAGELLANT_SPAWN_EGG,
            V3_FANATIC_CENOBITE_WARDEN_SPAWN_EGG,
            V3_FANATIC_CHORISTER_SPAWN_EGG
    );

    public static final DeferredRegister.Entities ENTITIES =
            DeferredRegister.createEntities(ModIds.MOD_ID);

    public static final DeferredRegister.Items ITEMS =
            DeferredRegister.createItems(ModIds.MOD_ID);

    // -------------------------------------------------------------------------
    // Entity Types (4)
    // -------------------------------------------------------------------------

    public static final DeferredHolder<EntityType<?>, EntityType<FanaticAcolyteEntity>> FANATIC_ACOLYTE =
            ENTITIES.registerEntityType(
                    V3_FANATIC_ACOLYTE,
                    FanaticAcolyteEntity::new,
                    MobCategory.MONSTER,
                    builder -> builder
                            .sized(0.60F, 1.88F)
                            .eyeHeight(1.68F)
                            .clientTrackingRange(8)
                            .updateInterval(3));

    public static final DeferredHolder<EntityType<?>, EntityType<FanaticFlagellantEntity>> FANATIC_FLAGELLANT =
            ENTITIES.registerEntityType(
                    V3_FANATIC_FLAGELLANT,
                    FanaticFlagellantEntity::new,
                    MobCategory.MONSTER,
                    builder -> builder
                            .sized(0.60F, 1.90F)
                            .eyeHeight(1.70F)
                            .clientTrackingRange(8)
                            .updateInterval(3));

    public static final DeferredHolder<EntityType<?>, EntityType<FanaticCenobiteWardenEntity>> FANATIC_CENOBITE_WARDEN =
            ENTITIES.registerEntityType(
                    V3_FANATIC_CENOBITE_WARDEN,
                    FanaticCenobiteWardenEntity::new,
                    MobCategory.MONSTER,
                    builder -> builder
                            .sized(0.92F, 2.38F)
                            .eyeHeight(2.08F)
                            .clientTrackingRange(9)
                            .updateInterval(3));

    public static final DeferredHolder<EntityType<?>, EntityType<FanaticChoristerEntity>> FANATIC_CHORISTER =
            ENTITIES.registerEntityType(
                    V3_FANATIC_CHORISTER,
                    FanaticChoristerEntity::new,
                    MobCategory.MONSTER,
                    builder -> builder
                            .sized(0.64F, 2.02F)
                            .eyeHeight(1.80F)
                            .clientTrackingRange(8)
                            .updateInterval(3));

    // -------------------------------------------------------------------------
    // Material Drop (1) & Spawn Eggs (4)
    // -------------------------------------------------------------------------

    public static final DeferredItem<Item> FANATIC_CLOTH =
            ITEMS.registerSimpleItem(V3_FANATIC_CLOTH, props -> props.stacksTo(64));

    public static final DeferredItem<SpawnEggItem> FANATIC_ACOLYTE_SPAWN_EGG =
            ITEMS.registerItem(
                    V3_FANATIC_ACOLYTE_SPAWN_EGG,
                    SpawnEggItem::new,
                    props -> props.spawns(FANATIC_ACOLYTE.get()));

    public static final DeferredItem<SpawnEggItem> FANATIC_FLAGELLANT_SPAWN_EGG =
            ITEMS.registerItem(
                    V3_FANATIC_FLAGELLANT_SPAWN_EGG,
                    SpawnEggItem::new,
                    props -> props.spawns(FANATIC_FLAGELLANT.get()));

    public static final DeferredItem<SpawnEggItem> FANATIC_CENOBITE_WARDEN_SPAWN_EGG =
            ITEMS.registerItem(
                    V3_FANATIC_CENOBITE_WARDEN_SPAWN_EGG,
                    SpawnEggItem::new,
                    props -> props.spawns(FANATIC_CENOBITE_WARDEN.get()));

    public static final DeferredItem<SpawnEggItem> FANATIC_CHORISTER_SPAWN_EGG =
            ITEMS.registerItem(
                    V3_FANATIC_CHORISTER_SPAWN_EGG,
                    SpawnEggItem::new,
                    props -> props.spawns(FANATIC_CHORISTER.get()));

    private ModMobFanaticsV3() {}

    /** Attaches entity and item deferred registers to the mod event bus. */
    public static void register(IEventBus modEventBus) {
        if (modEventBus == null) {
            return;
        }
        ENTITIES.register(modEventBus);
        ITEMS.register(modEventBus);
    }

    /** Registers calibrated combat attributes for all 4 Latex Fanatic species. */
    public static void registerAttributes(EntityAttributeCreationEvent event) {
        event.put(FANATIC_ACOLYTE.get(), FanaticAcolyteEntity.createAttributes().build());
        event.put(FANATIC_FLAGELLANT.get(), FanaticFlagellantEntity.createAttributes().build());
        event.put(FANATIC_CENOBITE_WARDEN.get(), FanaticCenobiteWardenEntity.createAttributes().build());
        event.put(FANATIC_CHORISTER.get(), FanaticChoristerEntity.createAttributes().build());
    }

    /** Registers natural ground spawn rules for Fanatic Wastes, Cathedrals, and Catacombs. */
    public static void registerSpawnPlacements(RegisterSpawnPlacementsEvent event) {
        event.register(
                FANATIC_ACOLYTE.get(),
                SpawnPlacementTypes.ON_GROUND,
                Heightmap.Types.MOTION_BLOCKING_NO_LEAVES,
                AbstractFanaticMobEntity::checkFanaticSpawnRules,
                RegisterSpawnPlacementsEvent.Operation.REPLACE);
        event.register(
                FANATIC_FLAGELLANT.get(),
                SpawnPlacementTypes.ON_GROUND,
                Heightmap.Types.MOTION_BLOCKING_NO_LEAVES,
                AbstractFanaticMobEntity::checkFanaticSpawnRules,
                RegisterSpawnPlacementsEvent.Operation.REPLACE);
        event.register(
                FANATIC_CENOBITE_WARDEN.get(),
                SpawnPlacementTypes.ON_GROUND,
                Heightmap.Types.MOTION_BLOCKING_NO_LEAVES,
                AbstractFanaticMobEntity::checkFanaticSpawnRules,
                RegisterSpawnPlacementsEvent.Operation.REPLACE);
        event.register(
                FANATIC_CHORISTER.get(),
                SpawnPlacementTypes.ON_GROUND,
                Heightmap.Types.MOTION_BLOCKING_NO_LEAVES,
                AbstractFanaticMobEntity::checkFanaticSpawnRules,
                RegisterSpawnPlacementsEvent.Operation.REPLACE);
    }
}
