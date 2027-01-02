package com.latexcraft.v3.mob.aqua.predators;

import com.latexcraft.ModIds;
import java.util.List;
import java.util.concurrent.atomic.AtomicBoolean;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.Mob;
import net.minecraft.world.entity.MobCategory;
import net.minecraft.world.entity.SpawnPlacementTypes;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.Rarity;
import net.minecraft.world.item.SpawnEggItem;
import net.minecraft.world.level.levelgen.Heightmap;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.event.entity.EntityAttributeCreationEvent;
import net.neoforged.neoforge.event.entity.RegisterSpawnPlacementsEvent;
import net.neoforged.neoforge.registries.DeferredHolder;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;

/**
 * Common-safe V3 registry for the 3 Bioluminescent Deep-Sea Aquatic Predators, their 3 Spawn Eggs,
 * their 4 signature drop items, entity attributes, and fluid-compatible natural spawn placements.
 *
 * <p>Client models and renderers live strictly inside
 * {@code com.latexcraft.v3.mob.aqua.predators.client.ModAquaPredatorsV3Client} for dedicated-server
 * side safety.
 */
public final class ModAquaPredatorsV3 {

    public static final String ANGLER_EEL_ID = AbyssalAnglerEelEntity.ENTITY_ID;
    public static final String BIOLUM_SHARK_ID = BiolumLatexSharkEntity.ENTITY_ID;
    public static final String SEA_SERPENT_ID = RadiantSeaSerpentEntity.ENTITY_ID;

    public static final String ANGLER_FANG_ID = "v3_abyssal_angler_fang";
    public static final String SHARK_SCALE_ID = "v3_biolum_latex_shark_scale";
    public static final String SHARK_SINEW_ID = "v3_biolum_latex_shark_sinew";
    public static final String SERPENT_CORE_ID = "v3_radiant_sea_serpent_core";

    public static final String ANGLER_EEL_SPAWN_EGG_ID = ANGLER_EEL_ID + "_spawn_egg";
    public static final String BIOLUM_SHARK_SPAWN_EGG_ID = BIOLUM_SHARK_ID + "_spawn_egg";
    public static final String SEA_SERPENT_SPAWN_EGG_ID = SEA_SERPENT_ID + "_spawn_egg";

    public static final List<String> REGISTERED_ENTITY_IDS = List.of(
            ANGLER_EEL_ID,
            BIOLUM_SHARK_ID,
            SEA_SERPENT_ID
    );

    public static final List<String> REGISTERED_DROP_ITEM_IDS = List.of(
            ANGLER_FANG_ID,
            SHARK_SCALE_ID,
            SHARK_SINEW_ID,
            SERPENT_CORE_ID
    );

    public static final List<String> REGISTERED_SPAWN_EGG_IDS = List.of(
            ANGLER_EEL_SPAWN_EGG_ID,
            BIOLUM_SHARK_SPAWN_EGG_ID,
            SEA_SERPENT_SPAWN_EGG_ID
    );

    public static final DeferredRegister.Entities ENTITY_TYPES =
            DeferredRegister.createEntities(ModIds.MOD_ID);

    public static final DeferredRegister.Items ITEMS =
            DeferredRegister.createItems(ModIds.MOD_ID);

    // -------------------------------------------------------------------------
    // 3 Bioluminescent Deep-Sea Aquatic Predators (MobCategory.WATER_CREATURE)
    // -------------------------------------------------------------------------
    public static final DeferredHolder<EntityType<?>, EntityType<AbyssalAnglerEelEntity>> V3_ABYSSAL_ANGLER_EEL =
            ENTITY_TYPES.registerEntityType(
                    ANGLER_EEL_ID,
                    AbyssalAnglerEelEntity::new,
                    MobCategory.WATER_CREATURE,
                    builder -> builder
                            .sized(0.95F, 0.72F)
                            .eyeHeight(0.42F)
                            .clientTrackingRange(12)
                            .updateInterval(2));

    public static final DeferredHolder<EntityType<?>, EntityType<BiolumLatexSharkEntity>> V3_BIOLUM_LATEX_SHARK =
            ENTITY_TYPES.registerEntityType(
                    BIOLUM_SHARK_ID,
                    BiolumLatexSharkEntity::new,
                    MobCategory.WATER_CREATURE,
                    builder -> builder
                            .sized(1.35F, 0.92F)
                            .eyeHeight(0.52F)
                            .clientTrackingRange(14)
                            .updateInterval(2));

    public static final DeferredHolder<EntityType<?>, EntityType<RadiantSeaSerpentEntity>> V3_RADIANT_SEA_SERPENT =
            ENTITY_TYPES.registerEntityType(
                    SEA_SERPENT_ID,
                    RadiantSeaSerpentEntity::new,
                    MobCategory.WATER_CREATURE,
                    builder -> builder
                            .sized(1.20F, 1.00F)
                            .eyeHeight(0.58F)
                            .clientTrackingRange(16)
                            .updateInterval(2));

    // -------------------------------------------------------------------------
    // 4 Signature Deep-Sea Predator Drop Items
    // -------------------------------------------------------------------------
    public static final DeferredItem<Item> V3_ABYSSAL_ANGLER_FANG =
            ITEMS.registerItem(ANGLER_FANG_ID, Item::new, props -> props.rarity(Rarity.UNCOMMON));

    public static final DeferredItem<Item> V3_BIOLUM_LATEX_SHARK_SCALE =
            ITEMS.registerItem(SHARK_SCALE_ID, Item::new, props -> props.rarity(Rarity.UNCOMMON));

    public static final DeferredItem<Item> V3_BIOLUM_LATEX_SHARK_SINEW =
            ITEMS.registerItem(SHARK_SINEW_ID, Item::new, props -> props.rarity(Rarity.COMMON));

    public static final DeferredItem<Item> V3_RADIANT_SEA_SERPENT_CORE =
            ITEMS.registerItem(SERPENT_CORE_ID, Item::new, props -> props.rarity(Rarity.RARE));

    // -------------------------------------------------------------------------
    // 3 Predator Spawn Eggs
    // -------------------------------------------------------------------------
    public static final DeferredItem<SpawnEggItem> V3_ABYSSAL_ANGLER_EEL_SPAWN_EGG =
            registerSpawnEgg(ANGLER_EEL_ID, V3_ABYSSAL_ANGLER_EEL);

    public static final DeferredItem<SpawnEggItem> V3_BIOLUM_LATEX_SHARK_SPAWN_EGG =
            registerSpawnEgg(BIOLUM_SHARK_ID, V3_BIOLUM_LATEX_SHARK);

    public static final DeferredItem<SpawnEggItem> V3_RADIANT_SEA_SERPENT_SPAWN_EGG =
            registerSpawnEgg(SEA_SERPENT_ID, V3_RADIANT_SEA_SERPENT);

    private static final AtomicBoolean REGISTERED = new AtomicBoolean(false);

    private ModAquaPredatorsV3() {}

    private static <T extends Mob> DeferredItem<SpawnEggItem> registerSpawnEgg(
            String entityId,
            DeferredHolder<EntityType<?>, EntityType<T>> entityHolder) {
        return ITEMS.registerItem(
                entityId + "_spawn_egg",
                SpawnEggItem::new,
                props -> props.spawns(entityHolder.get()));
    }

    public static void registerAttributes(EntityAttributeCreationEvent event) {
        event.put(V3_ABYSSAL_ANGLER_EEL.get(), AbyssalAnglerEelEntity.createAttributes().build());
        event.put(V3_BIOLUM_LATEX_SHARK.get(), BiolumLatexSharkEntity.createAttributes().build());
        event.put(V3_RADIANT_SEA_SERPENT.get(), RadiantSeaSerpentEntity.createAttributes().build());
    }

    public static void registerSpawnPlacements(RegisterSpawnPlacementsEvent event) {
        // NO_RESTRICTIONS lets predators spawn natively in vanilla water AND custom liquid latex/goo lakes
        event.register(
                V3_ABYSSAL_ANGLER_EEL.get(),
                SpawnPlacementTypes.NO_RESTRICTIONS,
                Heightmap.Types.MOTION_BLOCKING_NO_LEAVES,
                AquaPredatorSwimSupport::checkDeepPredatorSpawnRules,
                RegisterSpawnPlacementsEvent.Operation.REPLACE);
        event.register(
                V3_BIOLUM_LATEX_SHARK.get(),
                SpawnPlacementTypes.NO_RESTRICTIONS,
                Heightmap.Types.MOTION_BLOCKING_NO_LEAVES,
                AquaPredatorSwimSupport::checkDeepPredatorSpawnRules,
                RegisterSpawnPlacementsEvent.Operation.REPLACE);
        event.register(
                V3_RADIANT_SEA_SERPENT.get(),
                SpawnPlacementTypes.NO_RESTRICTIONS,
                Heightmap.Types.MOTION_BLOCKING_NO_LEAVES,
                AquaPredatorSwimSupport::checkDeepPredatorSpawnRules,
                RegisterSpawnPlacementsEvent.Operation.REPLACE);
    }

    public static void register(IEventBus modEventBus) {
        if (modEventBus == null || !REGISTERED.compareAndSet(false, true)) {
            return;
        }
        ENTITY_TYPES.register(modEventBus);
        ITEMS.register(modEventBus);
        modEventBus.addListener(ModAquaPredatorsV3::registerAttributes);
        modEventBus.addListener(ModAquaPredatorsV3::registerSpawnPlacements);
    }
}
