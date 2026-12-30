package com.latexcraft.v2.mob.v3;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.mob.v3.aquatic.GooJellyfishEntity;
import com.latexcraft.v2.mob.v3.aquatic.LatexMantaRayEntity;
import com.latexcraft.v2.mob.v3.aquatic.ObsidianEelSerpentEntity;
import com.latexcraft.v2.mob.v3.aquatic.PearlescentNautilusEntity;
import com.latexcraft.v2.mob.v3.boss.AbyssalTentacleSovereignEntity;
import com.latexcraft.v2.mob.v3.boss.CavernBroodMotherEntity;
import com.latexcraft.v2.mob.v3.boss.ChromeArchitectWardenEntity;
import com.latexcraft.v2.mob.v3.boss.CrimsonSeraphHydraEntity;
import com.latexcraft.v2.mob.v3.cave.BasaltBurrowerEntity;
import com.latexcraft.v2.mob.v3.cave.CavernSporeStalkerEntity;
import com.latexcraft.v2.mob.v3.cave.CrystalGolemCrawlerEntity;
import com.latexcraft.v2.mob.v3.cave.StalactiteLurkerEntity;
import com.latexcraft.v2.mob.v3.tentacle.AbyssalKrakenSpawnEntity;
import com.latexcraft.v2.mob.v3.tentacle.LatexTendrilHorrorEntity;
import com.latexcraft.v2.mob.v3.tentacle.VelvetLasherPolypEntity;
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
 * Common-safe Track E (V3) entity, spawn egg, boss trophy, attribute, and spawn-placement registry
 * for all 15 new Latex Dimension species (4 aquatic, 4 cave, 3 tentacle horrors, 4 bosses).
 *
 * <p>Client renderers &amp; model layers live strictly in
 * {@code com.latexcraft.v2.mob.v3.client.ModEntityRenderersV3} to preserve dedicated-server side
 * safety. The 4 bosses intentionally have ZERO wild spawn placements — they spawn exclusively
 * inside their dedicated Track-F mega-dungeons.
 */
public final class ModEntitiesV3 {
    public static final DeferredRegister.Entities ENTITY_TYPES =
            DeferredRegister.createEntities(ModIdsV2.MOD_ID);

    public static final DeferredRegister.Items ITEMS =
            DeferredRegister.createItems(ModIdsV2.MOD_ID);

    // -------------------------------------------------------------------------
    // 4 Aquatic Species (MobCategory.WATER_CREATURE)
    // -------------------------------------------------------------------------
    public static final DeferredHolder<EntityType<?>, EntityType<LatexMantaRayEntity>> LATEX_MANTA_RAY =
            ENTITY_TYPES.registerEntityType(
                    ModBossTrophiesV3.LATEX_MANTA_RAY,
                    LatexMantaRayEntity::new,
                    MobCategory.WATER_CREATURE,
                    builder -> builder
                            .sized(1.35F, 0.55F)
                            .eyeHeight(0.30F)
                            .clientTrackingRange(10)
                            .updateInterval(2)
            );

    public static final DeferredHolder<EntityType<?>, EntityType<GooJellyfishEntity>> GOO_JELLYFISH =
            ENTITY_TYPES.registerEntityType(
                    ModBossTrophiesV3.GOO_JELLYFISH,
                    GooJellyfishEntity::new,
                    MobCategory.WATER_CREATURE,
                    builder -> builder
                            .sized(0.85F, 1.25F)
                            .eyeHeight(0.75F)
                            .clientTrackingRange(10)
                            .updateInterval(2)
            );

    public static final DeferredHolder<EntityType<?>, EntityType<ObsidianEelSerpentEntity>> OBSIDIAN_EEL_SERPENT =
            ENTITY_TYPES.registerEntityType(
                    ModBossTrophiesV3.OBSIDIAN_EEL_SERPENT,
                    ObsidianEelSerpentEntity::new,
                    MobCategory.WATER_CREATURE,
                    builder -> builder
                            .sized(0.95F, 0.65F)
                            .eyeHeight(0.35F)
                            .clientTrackingRange(10)
                            .updateInterval(2)
            );

    public static final DeferredHolder<EntityType<?>, EntityType<PearlescentNautilusEntity>> PEARLESCENT_NAUTILUS =
            ENTITY_TYPES.registerEntityType(
                    ModBossTrophiesV3.PEARLESCENT_NAUTILUS,
                    PearlescentNautilusEntity::new,
                    MobCategory.WATER_CREATURE,
                    builder -> builder
                            .sized(0.85F, 0.85F)
                            .eyeHeight(0.45F)
                            .clientTrackingRange(10)
                            .updateInterval(2)
            );

    // -------------------------------------------------------------------------
    // 4 Cave Monsters (Y < 56, MobCategory.MONSTER)
    // -------------------------------------------------------------------------
    public static final DeferredHolder<EntityType<?>, EntityType<StalactiteLurkerEntity>> STALACTITE_LURKER =
            ENTITY_TYPES.registerEntityType(
                    ModBossTrophiesV3.STALACTITE_LURKER,
                    StalactiteLurkerEntity::new,
                    MobCategory.MONSTER,
                    builder -> builder
                            .sized(0.95F, 0.90F)
                            .eyeHeight(0.60F)
                            .clientTrackingRange(10)
                            .updateInterval(2)
            );

    public static final DeferredHolder<EntityType<?>, EntityType<CrystalGolemCrawlerEntity>> CRYSTAL_GOLEM_CRAWLER =
            ENTITY_TYPES.registerEntityType(
                    ModBossTrophiesV3.CRYSTAL_GOLEM_CRAWLER,
                    CrystalGolemCrawlerEntity::new,
                    MobCategory.MONSTER,
                    builder -> builder
                            .sized(1.35F, 1.35F)
                            .eyeHeight(0.95F)
                            .clientTrackingRange(10)
                            .updateInterval(2)
            );

    public static final DeferredHolder<EntityType<?>, EntityType<CavernSporeStalkerEntity>> CAVERN_SPORE_STALKER =
            ENTITY_TYPES.registerEntityType(
                    ModBossTrophiesV3.CAVERN_SPORE_STALKER,
                    CavernSporeStalkerEntity::new,
                    MobCategory.MONSTER,
                    builder -> builder
                            .sized(0.75F, 2.05F)
                            .eyeHeight(1.75F)
                            .clientTrackingRange(10)
                            .updateInterval(2)
            );

    public static final DeferredHolder<EntityType<?>, EntityType<BasaltBurrowerEntity>> BASALT_BURROWER =
            ENTITY_TYPES.registerEntityType(
                    ModBossTrophiesV3.BASALT_BURROWER,
                    BasaltBurrowerEntity::new,
                    MobCategory.MONSTER,
                    builder -> builder
                            .sized(1.15F, 0.90F)
                            .eyeHeight(0.50F)
                            .clientTrackingRange(10)
                            .updateInterval(2)
            );

    // -------------------------------------------------------------------------
    // 3 Tentacled Horrors (MobCategory.MONSTER)
    // -------------------------------------------------------------------------
    public static final DeferredHolder<EntityType<?>, EntityType<LatexTendrilHorrorEntity>> LATEX_TENDRIL_HORROR =
            ENTITY_TYPES.registerEntityType(
                    ModBossTrophiesV3.LATEX_TENDRIL_HORROR,
                    LatexTendrilHorrorEntity::new,
                    MobCategory.MONSTER,
                    builder -> builder
                            .sized(0.95F, 1.85F)
                            .eyeHeight(1.35F)
                            .clientTrackingRange(12)
                            .updateInterval(2)
            );

    public static final DeferredHolder<EntityType<?>, EntityType<VelvetLasherPolypEntity>> VELVET_LASHER_POLYP =
            ENTITY_TYPES.registerEntityType(
                    ModBossTrophiesV3.VELVET_LASHER_POLYP,
                    VelvetLasherPolypEntity::new,
                    MobCategory.MONSTER,
                    builder -> builder
                            .sized(1.05F, 1.55F)
                            .eyeHeight(1.05F)
                            .clientTrackingRange(10)
                            .updateInterval(2)
            );

    public static final DeferredHolder<EntityType<?>, EntityType<AbyssalKrakenSpawnEntity>> ABYSSAL_KRAKEN_SPAWN =
            ENTITY_TYPES.registerEntityType(
                    ModBossTrophiesV3.ABYSSAL_KRAKEN_SPAWN,
                    AbyssalKrakenSpawnEntity::new,
                    MobCategory.MONSTER,
                    builder -> builder
                            .sized(1.15F, 1.65F)
                            .eyeHeight(1.20F)
                            .clientTrackingRange(12)
                            .updateInterval(2)
            );

    // -------------------------------------------------------------------------
    // 4 Dedicated Multi-Phase Bosses (Mega-Dungeon Exclusive, NO wild spawn)
    // -------------------------------------------------------------------------
    public static final DeferredHolder<EntityType<?>, EntityType<AbyssalTentacleSovereignEntity>> ABYSSAL_TENTACLE_SOVEREIGN =
            ENTITY_TYPES.registerEntityType(
                    ModBossTrophiesV3.ABYSSAL_TENTACLE_SOVEREIGN,
                    AbyssalTentacleSovereignEntity::new,
                    MobCategory.MONSTER,
                    builder -> builder
                            .sized(1.45F, 3.20F)
                            .eyeHeight(2.65F)
                            .fireImmune()
                            .clientTrackingRange(16)
                            .updateInterval(2)
            );

    public static final DeferredHolder<EntityType<?>, EntityType<CavernBroodMotherEntity>> CAVERN_BROOD_MOTHER =
            ENTITY_TYPES.registerEntityType(
                    ModBossTrophiesV3.CAVERN_BROOD_MOTHER,
                    CavernBroodMotherEntity::new,
                    MobCategory.MONSTER,
                    builder -> builder
                            .sized(2.40F, 2.10F)
                            .eyeHeight(1.45F)
                            .fireImmune()
                            .clientTrackingRange(16)
                            .updateInterval(2)
            );

    public static final DeferredHolder<EntityType<?>, EntityType<ChromeArchitectWardenEntity>> CHROME_ARCHITECT_WARDEN =
            ENTITY_TYPES.registerEntityType(
                    ModBossTrophiesV3.CHROME_ARCHITECT_WARDEN,
                    ChromeArchitectWardenEntity::new,
                    MobCategory.MONSTER,
                    builder -> builder
                            .sized(1.60F, 3.20F)
                            .eyeHeight(2.70F)
                            .fireImmune()
                            .clientTrackingRange(16)
                            .updateInterval(2)
            );

    public static final DeferredHolder<EntityType<?>, EntityType<CrimsonSeraphHydraEntity>> CRIMSON_SERAPH_HYDRA =
            ENTITY_TYPES.registerEntityType(
                    ModBossTrophiesV3.CRIMSON_SERAPH_HYDRA,
                    CrimsonSeraphHydraEntity::new,
                    MobCategory.MONSTER,
                    builder -> builder
                            .sized(2.20F, 3.40F)
                            .eyeHeight(2.85F)
                            .fireImmune()
                            .clientTrackingRange(16)
                            .updateInterval(2)
            );

    // -------------------------------------------------------------------------
    // 4 Boss Trophy Items
    // -------------------------------------------------------------------------
    public static final ModBossTrophiesV3.RegisteredTrophies TROPHIES = ModBossTrophiesV3.register(ITEMS);

    // -------------------------------------------------------------------------
    // 15 Spawn Egg Items
    // -------------------------------------------------------------------------
    public static final DeferredItem<SpawnEggItem> LATEX_MANTA_RAY_SPAWN_EGG =
            registerSpawnEgg(ModBossTrophiesV3.LATEX_MANTA_RAY, LATEX_MANTA_RAY);
    public static final DeferredItem<SpawnEggItem> GOO_JELLYFISH_SPAWN_EGG =
            registerSpawnEgg(ModBossTrophiesV3.GOO_JELLYFISH, GOO_JELLYFISH);
    public static final DeferredItem<SpawnEggItem> OBSIDIAN_EEL_SERPENT_SPAWN_EGG =
            registerSpawnEgg(ModBossTrophiesV3.OBSIDIAN_EEL_SERPENT, OBSIDIAN_EEL_SERPENT);
    public static final DeferredItem<SpawnEggItem> PEARLESCENT_NAUTILUS_SPAWN_EGG =
            registerSpawnEgg(ModBossTrophiesV3.PEARLESCENT_NAUTILUS, PEARLESCENT_NAUTILUS);
    public static final DeferredItem<SpawnEggItem> STALACTITE_LURKER_SPAWN_EGG =
            registerSpawnEgg(ModBossTrophiesV3.STALACTITE_LURKER, STALACTITE_LURKER);
    public static final DeferredItem<SpawnEggItem> CRYSTAL_GOLEM_CRAWLER_SPAWN_EGG =
            registerSpawnEgg(ModBossTrophiesV3.CRYSTAL_GOLEM_CRAWLER, CRYSTAL_GOLEM_CRAWLER);
    public static final DeferredItem<SpawnEggItem> CAVERN_SPORE_STALKER_SPAWN_EGG =
            registerSpawnEgg(ModBossTrophiesV3.CAVERN_SPORE_STALKER, CAVERN_SPORE_STALKER);
    public static final DeferredItem<SpawnEggItem> BASALT_BURROWER_SPAWN_EGG =
            registerSpawnEgg(ModBossTrophiesV3.BASALT_BURROWER, BASALT_BURROWER);
    public static final DeferredItem<SpawnEggItem> LATEX_TENDRIL_HORROR_SPAWN_EGG =
            registerSpawnEgg(ModBossTrophiesV3.LATEX_TENDRIL_HORROR, LATEX_TENDRIL_HORROR);
    public static final DeferredItem<SpawnEggItem> VELVET_LASHER_POLYP_SPAWN_EGG =
            registerSpawnEgg(ModBossTrophiesV3.VELVET_LASHER_POLYP, VELVET_LASHER_POLYP);
    public static final DeferredItem<SpawnEggItem> ABYSSAL_KRAKEN_SPAWN_SPAWN_EGG =
            registerSpawnEgg(ModBossTrophiesV3.ABYSSAL_KRAKEN_SPAWN, ABYSSAL_KRAKEN_SPAWN);
    public static final DeferredItem<SpawnEggItem> ABYSSAL_TENTACLE_SOVEREIGN_SPAWN_EGG =
            registerSpawnEgg(ModBossTrophiesV3.ABYSSAL_TENTACLE_SOVEREIGN, ABYSSAL_TENTACLE_SOVEREIGN);
    public static final DeferredItem<SpawnEggItem> CAVERN_BROOD_MOTHER_SPAWN_EGG =
            registerSpawnEgg(ModBossTrophiesV3.CAVERN_BROOD_MOTHER, CAVERN_BROOD_MOTHER);
    public static final DeferredItem<SpawnEggItem> CHROME_ARCHITECT_WARDEN_SPAWN_EGG =
            registerSpawnEgg(ModBossTrophiesV3.CHROME_ARCHITECT_WARDEN, CHROME_ARCHITECT_WARDEN);
    public static final DeferredItem<SpawnEggItem> CRIMSON_SERAPH_HYDRA_SPAWN_EGG =
            registerSpawnEgg(ModBossTrophiesV3.CRIMSON_SERAPH_HYDRA, CRIMSON_SERAPH_HYDRA);

    private ModEntitiesV3() {}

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
        event.put(LATEX_MANTA_RAY.get(), LatexMantaRayEntity.createAttributes().build());
        event.put(GOO_JELLYFISH.get(), GooJellyfishEntity.createAttributes().build());
        event.put(OBSIDIAN_EEL_SERPENT.get(), ObsidianEelSerpentEntity.createAttributes().build());
        event.put(PEARLESCENT_NAUTILUS.get(), PearlescentNautilusEntity.createAttributes().build());
        event.put(STALACTITE_LURKER.get(), StalactiteLurkerEntity.createAttributes().build());
        event.put(CRYSTAL_GOLEM_CRAWLER.get(), CrystalGolemCrawlerEntity.createAttributes().build());
        event.put(CAVERN_SPORE_STALKER.get(), CavernSporeStalkerEntity.createAttributes().build());
        event.put(BASALT_BURROWER.get(), BasaltBurrowerEntity.createAttributes().build());
        event.put(LATEX_TENDRIL_HORROR.get(), LatexTendrilHorrorEntity.createAttributes().build());
        event.put(VELVET_LASHER_POLYP.get(), VelvetLasherPolypEntity.createAttributes().build());
        event.put(ABYSSAL_KRAKEN_SPAWN.get(), AbyssalKrakenSpawnEntity.createAttributes().build());
        event.put(ABYSSAL_TENTACLE_SOVEREIGN.get(), AbyssalTentacleSovereignEntity.createAttributes().build());
        event.put(CAVERN_BROOD_MOTHER.get(), CavernBroodMotherEntity.createAttributes().build());
        event.put(CHROME_ARCHITECT_WARDEN.get(), ChromeArchitectWardenEntity.createAttributes().build());
        event.put(CRIMSON_SERAPH_HYDRA.get(), CrimsonSeraphHydraEntity.createAttributes().build());
    }

    public static void registerSpawnPlacements(RegisterSpawnPlacementsEvent event) {
        // 4 Aquatic species: use NO_RESTRICTIONS so custom liquid latex / goo lakes are eligible
        // while each entity's check*SpawnRules enforces fluid immersion & depth bounds.
        event.register(
                LATEX_MANTA_RAY.get(),
                SpawnPlacementTypes.NO_RESTRICTIONS,
                Heightmap.Types.MOTION_BLOCKING_NO_LEAVES,
                LatexMantaRayEntity::checkMantaRaySpawnRules,
                RegisterSpawnPlacementsEvent.Operation.REPLACE
        );
        event.register(
                GOO_JELLYFISH.get(),
                SpawnPlacementTypes.NO_RESTRICTIONS,
                Heightmap.Types.MOTION_BLOCKING_NO_LEAVES,
                GooJellyfishEntity::checkGooJellyfishSpawnRules,
                RegisterSpawnPlacementsEvent.Operation.REPLACE
        );
        event.register(
                OBSIDIAN_EEL_SERPENT.get(),
                SpawnPlacementTypes.NO_RESTRICTIONS,
                Heightmap.Types.MOTION_BLOCKING_NO_LEAVES,
                ObsidianEelSerpentEntity::checkSerpentSpawnRules,
                RegisterSpawnPlacementsEvent.Operation.REPLACE
        );
        event.register(
                PEARLESCENT_NAUTILUS.get(),
                SpawnPlacementTypes.NO_RESTRICTIONS,
                Heightmap.Types.MOTION_BLOCKING_NO_LEAVES,
                PearlescentNautilusEntity::checkNautilusSpawnRules,
                RegisterSpawnPlacementsEvent.Operation.REPLACE
        );

        // 4 Cave monsters (Y < 56 underground only)
        event.register(
                STALACTITE_LURKER.get(),
                SpawnPlacementTypes.ON_GROUND,
                Heightmap.Types.MOTION_BLOCKING_NO_LEAVES,
                StalactiteLurkerEntity::checkCaveSpawnRules,
                RegisterSpawnPlacementsEvent.Operation.REPLACE
        );
        event.register(
                CRYSTAL_GOLEM_CRAWLER.get(),
                SpawnPlacementTypes.ON_GROUND,
                Heightmap.Types.MOTION_BLOCKING_NO_LEAVES,
                CrystalGolemCrawlerEntity::checkCaveSpawnRules,
                RegisterSpawnPlacementsEvent.Operation.REPLACE
        );
        event.register(
                CAVERN_SPORE_STALKER.get(),
                SpawnPlacementTypes.ON_GROUND,
                Heightmap.Types.MOTION_BLOCKING_NO_LEAVES,
                CavernSporeStalkerEntity::checkCaveSpawnRules,
                RegisterSpawnPlacementsEvent.Operation.REPLACE
        );
        event.register(
                BASALT_BURROWER.get(),
                SpawnPlacementTypes.ON_GROUND,
                Heightmap.Types.MOTION_BLOCKING_NO_LEAVES,
                BasaltBurrowerEntity::checkCaveSpawnRules,
                RegisterSpawnPlacementsEvent.Operation.REPLACE
        );

        // 3 Tentacled horrors (hovering tendril horror uses NO_RESTRICTIONS; polyp & kraken ON_GROUND)
        event.register(
                LATEX_TENDRIL_HORROR.get(),
                SpawnPlacementTypes.NO_RESTRICTIONS,
                Heightmap.Types.MOTION_BLOCKING_NO_LEAVES,
                LatexTendrilHorrorEntity::checkTendrilHorrorSpawnRules,
                RegisterSpawnPlacementsEvent.Operation.REPLACE
        );
        event.register(
                VELVET_LASHER_POLYP.get(),
                SpawnPlacementTypes.ON_GROUND,
                Heightmap.Types.MOTION_BLOCKING_NO_LEAVES,
                VelvetLasherPolypEntity::checkPolypSpawnRules,
                RegisterSpawnPlacementsEvent.Operation.REPLACE
        );
        event.register(
                ABYSSAL_KRAKEN_SPAWN.get(),
                SpawnPlacementTypes.NO_RESTRICTIONS,
                Heightmap.Types.MOTION_BLOCKING_NO_LEAVES,
                AbyssalKrakenSpawnEntity::checkKrakenSpawnRules,
                RegisterSpawnPlacementsEvent.Operation.REPLACE
        );
        // Intentionally NO wild spawn placements for the 4 mega-dungeon bosses.
    }

    public static void register(IEventBus modEventBus) {
        ENTITY_TYPES.register(modEventBus);
        ITEMS.register(modEventBus);
        modEventBus.addListener(ModEntitiesV3::registerAttributes);
        modEventBus.addListener(ModEntitiesV3::registerSpawnPlacements);
    }

    public static void init() {}
}
