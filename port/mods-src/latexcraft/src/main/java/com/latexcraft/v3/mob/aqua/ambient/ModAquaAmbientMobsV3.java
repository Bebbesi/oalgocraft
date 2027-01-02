package com.latexcraft.v3.mob.aqua.ambient;

import com.latexcraft.ModIds;
import java.util.List;
import java.util.concurrent.atomic.AtomicBoolean;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.Mob;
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
 * Common-safe V3 registry for the 3 Bioluminescent Ambient Aquatic &amp; Cave-Aquifer species:
 * <ol>
 *   <li>{@code latexcraft:v3_opalescent_koi_shoal} ({@link MobCategory#WATER_AMBIENT}, 8 HP)</li>
 *   <li>{@code latexcraft:v3_abyssal_star_jelly} ({@link MobCategory#WATER_AMBIENT}, 10 HP)</li>
 *   <li>{@code latexcraft:v3_cave_aquifer_newt} ({@link MobCategory#UNDERGROUND_WATER_CREATURE}, 16 HP)</li>
 * </ol>
 *
 * <p>Strictly dedicated-server safe (zero client references). Client renderers &amp; model layers
 * live under {@code com.latexcraft.v3.mob.aqua.ambient.client.ModAquaAmbientMobsV3Client}.
 */
public final class ModAquaAmbientMobsV3 {

    public static final DeferredRegister.Entities ENTITY_TYPES =
            DeferredRegister.createEntities(ModIds.MOD_ID);

    public static final DeferredRegister.Items ITEMS =
            DeferredRegister.createItems(ModIds.MOD_ID);

    public static final List<String> ENTITY_IDS = List.of(
            OpalescentKoiShoalEntity.ENTITY_ID,
            AbyssalStarJellyEntity.ENTITY_ID,
            CaveAquiferNewtEntity.ENTITY_ID
    );

    public static final List<String> SPAWN_EGG_IDS = List.of(
            OpalescentKoiShoalEntity.ENTITY_ID + "_spawn_egg",
            AbyssalStarJellyEntity.ENTITY_ID + "_spawn_egg",
            CaveAquiferNewtEntity.ENTITY_ID + "_spawn_egg"
    );

    public static final DeferredHolder<EntityType<?>, EntityType<OpalescentKoiShoalEntity>> V3_OPALESCENT_KOI_SHOAL =
            ENTITY_TYPES.registerEntityType(
                    OpalescentKoiShoalEntity.ENTITY_ID,
                    OpalescentKoiShoalEntity::new,
                    MobCategory.WATER_AMBIENT,
                    builder -> builder
                            .sized(0.62F, 0.42F)
                            .eyeHeight(0.22F)
                            .clientTrackingRange(8)
                            .updateInterval(2)
            );

    public static final DeferredHolder<EntityType<?>, EntityType<AbyssalStarJellyEntity>> V3_ABYSSAL_STAR_JELLY =
            ENTITY_TYPES.registerEntityType(
                    AbyssalStarJellyEntity.ENTITY_ID,
                    AbyssalStarJellyEntity::new,
                    MobCategory.WATER_AMBIENT,
                    builder -> builder
                            .sized(0.78F, 0.92F)
                            .eyeHeight(0.48F)
                            .clientTrackingRange(10)
                            .updateInterval(2)
            );

    public static final DeferredHolder<EntityType<?>, EntityType<CaveAquiferNewtEntity>> V3_CAVE_AQUIFER_NEWT =
            ENTITY_TYPES.registerEntityType(
                    CaveAquiferNewtEntity.ENTITY_ID,
                    CaveAquiferNewtEntity::new,
                    MobCategory.UNDERGROUND_WATER_CREATURE,
                    builder -> builder
                            .sized(0.76F, 0.44F)
                            .eyeHeight(0.28F)
                            .clientTrackingRange(10)
                            .updateInterval(2)
            );

    public static final DeferredItem<SpawnEggItem> V3_OPALESCENT_KOI_SHOAL_SPAWN_EGG =
            registerSpawnEgg(OpalescentKoiShoalEntity.ENTITY_ID, V3_OPALESCENT_KOI_SHOAL);

    public static final DeferredItem<SpawnEggItem> V3_ABYSSAL_STAR_JELLY_SPAWN_EGG =
            registerSpawnEgg(AbyssalStarJellyEntity.ENTITY_ID, V3_ABYSSAL_STAR_JELLY);

    public static final DeferredItem<SpawnEggItem> V3_CAVE_AQUIFER_NEWT_SPAWN_EGG =
            registerSpawnEgg(CaveAquiferNewtEntity.ENTITY_ID, V3_CAVE_AQUIFER_NEWT);

    private static final AtomicBoolean REGISTERED = new AtomicBoolean(false);

    private ModAquaAmbientMobsV3() {}

    private static <T extends Mob> DeferredItem<SpawnEggItem> registerSpawnEgg(
            String entityId,
            DeferredHolder<EntityType<?>, EntityType<T>> entityHolder
    ) {
        return ITEMS.registerItem(
                entityId + "_spawn_egg",
                SpawnEggItem::new,
                props -> props.spawns(entityHolder.get())
        );
    }

    /** Idempotently registers entity types, spawn eggs, attributes, and spawn placements on the mod bus. */
    public static void register(IEventBus modEventBus) {
        if (modEventBus == null || !REGISTERED.compareAndSet(false, true)) {
            return;
        }
        ENTITY_TYPES.register(modEventBus);
        ITEMS.register(modEventBus);
        modEventBus.addListener(ModAquaAmbientMobsV3::registerAttributes);
        modEventBus.addListener(ModAquaAmbientMobsV3::registerSpawnPlacements);
    }

    public static void registerAttributes(EntityAttributeCreationEvent event) {
        event.put(V3_OPALESCENT_KOI_SHOAL.get(), OpalescentKoiShoalEntity.createAttributes().build());
        event.put(V3_ABYSSAL_STAR_JELLY.get(), AbyssalStarJellyEntity.createAttributes().build());
        event.put(V3_CAVE_AQUIFER_NEWT.get(), CaveAquiferNewtEntity.createAttributes().build());
    }

    public static void registerSpawnPlacements(RegisterSpawnPlacementsEvent event) {
        // Use NO_RESTRICTIONS so custom liquid latex & liquid goo aquifers/lagoons qualify alongside water,
        // while each species' spawn predicate strictly enforces habitable fluid & depth rules.
        event.register(
                V3_OPALESCENT_KOI_SHOAL.get(),
                SpawnPlacementTypes.NO_RESTRICTIONS,
                Heightmap.Types.MOTION_BLOCKING_NO_LEAVES,
                OpalescentKoiShoalEntity::checkKoiShoalSpawnRules,
                RegisterSpawnPlacementsEvent.Operation.REPLACE
        );
        event.register(
                V3_ABYSSAL_STAR_JELLY.get(),
                SpawnPlacementTypes.NO_RESTRICTIONS,
                Heightmap.Types.MOTION_BLOCKING_NO_LEAVES,
                AbyssalStarJellyEntity::checkStarJellySpawnRules,
                RegisterSpawnPlacementsEvent.Operation.REPLACE
        );
        event.register(
                V3_CAVE_AQUIFER_NEWT.get(),
                SpawnPlacementTypes.NO_RESTRICTIONS,
                Heightmap.Types.MOTION_BLOCKING_NO_LEAVES,
                CaveAquiferNewtEntity::checkAquiferNewtSpawnRules,
                RegisterSpawnPlacementsEvent.Operation.REPLACE
        );
    }
}
