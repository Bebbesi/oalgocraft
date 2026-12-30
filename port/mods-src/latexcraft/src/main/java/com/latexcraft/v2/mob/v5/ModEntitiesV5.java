package com.latexcraft.v2.mob.v5;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.mob.v5.abyss.AbyssalAnglerLeviathanEntity;
import com.latexcraft.v2.mob.v5.abyss.CoralMimicCrabEntity;
import com.latexcraft.v2.mob.v5.boss.AbyssalObsidianEmpressEntity;
import com.latexcraft.v2.mob.v5.boss.VulcanizedTitanColossusEntity;
import com.latexcraft.v2.mob.v5.hunter.AmethystMimicSentinelEntity;
import com.latexcraft.v2.mob.v5.hunter.ObsidianSkyWyvernEntity;
import com.latexcraft.v2.relic.ModBossTrophiesV5;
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
 * Common-safe Wave v1.0.63 (V5) registry for the 2 Apex Bosses (#5 Abyssal Obsidian Empress &amp;
 * #6 Vulcanized Titan Colossus), 4 Dimension Predators, 6 Spawn Eggs, attributes, and natural
 * spawn placements.
 *
 * <p>Client renderers &amp; model layers live strictly inside
 * {@code com.latexcraft.v2.mob.v5.client.ModEntityRenderersV5} for dedicated-server side safety.
 * Both Apex Bosses have ZERO wild spawn placements — they spawn exclusively inside Mega-Dungeons
 * #7/#8 and via {@code latexcraft:sovereign_summon_altar}.
 */
public final class ModEntitiesV5 {
    public static final DeferredRegister.Entities ENTITY_TYPES =
            DeferredRegister.createEntities(ModIdsV2.MOD_ID);

    public static final DeferredRegister.Items ITEMS =
            DeferredRegister.createItems(ModIdsV2.MOD_ID);

    // -------------------------------------------------------------------------
    // 2 Apex Multi-Phase Bosses (Mega-Dungeon & Summoning Altar Exclusive, NO wild spawn)
    // -------------------------------------------------------------------------
    public static final DeferredHolder<EntityType<?>, EntityType<AbyssalObsidianEmpressEntity>> ABYSSAL_OBSIDIAN_EMPRESS =
            ENTITY_TYPES.registerEntityType(
                    ModBossTrophiesV5.ABYSSAL_OBSIDIAN_EMPRESS,
                    AbyssalObsidianEmpressEntity::new,
                    MobCategory.MONSTER,
                    builder -> builder
                            .sized(1.50F, 3.30F)
                            .eyeHeight(2.75F)
                            .fireImmune()
                            .clientTrackingRange(16)
                            .updateInterval(2)
            );

    public static final DeferredHolder<EntityType<?>, EntityType<VulcanizedTitanColossusEntity>> VULCANIZED_TITAN_COLOSSUS =
            ENTITY_TYPES.registerEntityType(
                    ModBossTrophiesV5.VULCANIZED_TITAN_COLOSSUS,
                    VulcanizedTitanColossusEntity::new,
                    MobCategory.MONSTER,
                    builder -> builder
                            .sized(2.40F, 4.20F)
                            .eyeHeight(3.45F)
                            .fireImmune()
                            .clientTrackingRange(16)
                            .updateInterval(2)
            );

    // -------------------------------------------------------------------------
    // 4 Regular V5 Predators (Abyssal Aquatic/Reef + Sky Wyvern + Deep-Cave Mimic)
    // -------------------------------------------------------------------------
    public static final DeferredHolder<EntityType<?>, EntityType<AbyssalAnglerLeviathanEntity>> ABYSSAL_ANGLER_LEVIATHAN =
            ENTITY_TYPES.registerEntityType(
                    ModBossTrophiesV5.ABYSSAL_ANGLER_LEVIATHAN,
                    AbyssalAnglerLeviathanEntity::new,
                    MobCategory.WATER_CREATURE,
                    builder -> builder
                            .sized(1.15F, 0.95F)
                            .eyeHeight(0.55F)
                            .clientTrackingRange(10)
                            .updateInterval(2)
            );

    public static final DeferredHolder<EntityType<?>, EntityType<CoralMimicCrabEntity>> CORAL_MIMIC_CRAB =
            ENTITY_TYPES.registerEntityType(
                    ModBossTrophiesV5.CORAL_MIMIC_CRAB,
                    CoralMimicCrabEntity::new,
                    MobCategory.MONSTER,
                    builder -> builder
                            .sized(1.20F, 0.85F)
                            .eyeHeight(0.45F)
                            .clientTrackingRange(10)
                            .updateInterval(2)
            );

    public static final DeferredHolder<EntityType<?>, EntityType<ObsidianSkyWyvernEntity>> OBSIDIAN_SKY_WYVERN =
            ENTITY_TYPES.registerEntityType(
                    ModBossTrophiesV5.OBSIDIAN_SKY_WYVERN,
                    ObsidianSkyWyvernEntity::new,
                    MobCategory.MONSTER,
                    builder -> builder
                            .sized(1.65F, 1.35F)
                            .eyeHeight(0.95F)
                            .fireImmune()
                            .clientTrackingRange(14)
                            .updateInterval(2)
            );

    public static final DeferredHolder<EntityType<?>, EntityType<AmethystMimicSentinelEntity>> AMETHYST_MIMIC_SENTINEL =
            ENTITY_TYPES.registerEntityType(
                    ModBossTrophiesV5.AMETHYST_MIMIC_SENTINEL,
                    AmethystMimicSentinelEntity::new,
                    MobCategory.MONSTER,
                    builder -> builder
                            .sized(1.10F, 1.55F)
                            .eyeHeight(1.10F)
                            .clientTrackingRange(10)
                            .updateInterval(2)
            );

    // -------------------------------------------------------------------------
    // 6 V5 Spawn Eggs
    // -------------------------------------------------------------------------
    public static final DeferredItem<SpawnEggItem> ABYSSAL_OBSIDIAN_EMPRESS_SPAWN_EGG =
            registerSpawnEgg(ModBossTrophiesV5.ABYSSAL_OBSIDIAN_EMPRESS, ABYSSAL_OBSIDIAN_EMPRESS);
    public static final DeferredItem<SpawnEggItem> VULCANIZED_TITAN_COLOSSUS_SPAWN_EGG =
            registerSpawnEgg(ModBossTrophiesV5.VULCANIZED_TITAN_COLOSSUS, VULCANIZED_TITAN_COLOSSUS);
    public static final DeferredItem<SpawnEggItem> ABYSSAL_ANGLER_LEVIATHAN_SPAWN_EGG =
            registerSpawnEgg(ModBossTrophiesV5.ABYSSAL_ANGLER_LEVIATHAN, ABYSSAL_ANGLER_LEVIATHAN);
    public static final DeferredItem<SpawnEggItem> CORAL_MIMIC_CRAB_SPAWN_EGG =
            registerSpawnEgg(ModBossTrophiesV5.CORAL_MIMIC_CRAB, CORAL_MIMIC_CRAB);
    public static final DeferredItem<SpawnEggItem> OBSIDIAN_SKY_WYVERN_SPAWN_EGG =
            registerSpawnEgg(ModBossTrophiesV5.OBSIDIAN_SKY_WYVERN, OBSIDIAN_SKY_WYVERN);
    public static final DeferredItem<SpawnEggItem> AMETHYST_MIMIC_SENTINEL_SPAWN_EGG =
            registerSpawnEgg(ModBossTrophiesV5.AMETHYST_MIMIC_SENTINEL, AMETHYST_MIMIC_SENTINEL);

    private ModEntitiesV5() {}

    private static <T extends net.minecraft.world.entity.Mob> DeferredItem<SpawnEggItem> registerSpawnEgg(
            String entityId,
            DeferredHolder<EntityType<?>, EntityType<T>> entityHolder
    ) {
        return ITEMS.registerItem(
                entityId + "_spawn_egg",
                SpawnEggItem::new,
                props -> props.spawns(entityHolder.get())
        );
    }

    public static void registerAttributes(EntityAttributeCreationEvent event) {
        event.put(ABYSSAL_OBSIDIAN_EMPRESS.get(), AbyssalObsidianEmpressEntity.createAttributes().build());
        event.put(VULCANIZED_TITAN_COLOSSUS.get(), VulcanizedTitanColossusEntity.createAttributes().build());
        event.put(ABYSSAL_ANGLER_LEVIATHAN.get(), AbyssalAnglerLeviathanEntity.createAttributes().build());
        event.put(CORAL_MIMIC_CRAB.get(), CoralMimicCrabEntity.createAttributes().build());
        event.put(OBSIDIAN_SKY_WYVERN.get(), ObsidianSkyWyvernEntity.createAttributes().build());
        event.put(AMETHYST_MIMIC_SENTINEL.get(), AmethystMimicSentinelEntity.createAttributes().build());
    }

    public static void registerSpawnPlacements(RegisterSpawnPlacementsEvent event) {
        // Aquatic angler uses NO_RESTRICTIONS so custom liquid latex & goo lakes are eligible
        event.register(
                ABYSSAL_ANGLER_LEVIATHAN.get(),
                SpawnPlacementTypes.NO_RESTRICTIONS,
                Heightmap.Types.MOTION_BLOCKING_NO_LEAVES,
                AbyssalAnglerLeviathanEntity::checkAnglerSpawnRules,
                RegisterSpawnPlacementsEvent.Operation.REPLACE
        );
        event.register(
                CORAL_MIMIC_CRAB.get(),
                SpawnPlacementTypes.ON_GROUND,
                Heightmap.Types.MOTION_BLOCKING_NO_LEAVES,
                CoralMimicCrabEntity::checkCoralCrabSpawnRules,
                RegisterSpawnPlacementsEvent.Operation.REPLACE
        );
        event.register(
                OBSIDIAN_SKY_WYVERN.get(),
                SpawnPlacementTypes.NO_RESTRICTIONS,
                Heightmap.Types.MOTION_BLOCKING_NO_LEAVES,
                ObsidianSkyWyvernEntity::checkWyvernSpawnRules,
                RegisterSpawnPlacementsEvent.Operation.REPLACE
        );
        event.register(
                AMETHYST_MIMIC_SENTINEL.get(),
                SpawnPlacementTypes.NO_RESTRICTIONS,
                Heightmap.Types.MOTION_BLOCKING_NO_LEAVES,
                AmethystMimicSentinelEntity::checkCaveSentinelSpawnRules,
                RegisterSpawnPlacementsEvent.Operation.REPLACE
        );
        // Intentionally ZERO wild spawn placements for Boss 5 & Boss 6.
    }

    public static void register(IEventBus modEventBus) {
        ENTITY_TYPES.register(modEventBus);
        ITEMS.register(modEventBus);
        modEventBus.addListener(ModEntitiesV5::registerAttributes);
        modEventBus.addListener(ModEntitiesV5::registerSpawnPlacements);
    }

    public static void init() {}
}
