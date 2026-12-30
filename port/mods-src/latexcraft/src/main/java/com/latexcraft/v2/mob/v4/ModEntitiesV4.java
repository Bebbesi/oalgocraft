package com.latexcraft.v2.mob.v4;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.mob.v4.aquatic.CavernCrystalWispEntity;
import com.latexcraft.v2.mob.v4.aquatic.LuminousKoiSwimmerEntity;
import com.latexcraft.v2.mob.v4.land.AmethystCrystalBeetleEntity;
import com.latexcraft.v2.mob.v4.land.RubberSlimePupEntity;
import com.latexcraft.v2.mob.v4.sky.ChromeHummingbirdEntity;
import com.latexcraft.v2.mob.v4.sky.VelvetGlowMothEntity;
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
 * Common-safe Track K (V4) registry for all 6 peaceful Latex Dimension wildlife species, their
 * spawn eggs, entity attributes, and natural spawn placements.
 *
 * <p>Client renderers &amp; model layers live strictly inside
 * {@code com.latexcraft.v2.mob.v4.client.ModEntityRenderersV4} for dedicated-server side safety.
 */
public final class ModEntitiesV4 {
    public static final DeferredRegister.Entities ENTITY_TYPES =
            DeferredRegister.createEntities(ModIdsV2.MOD_ID);

    public static final DeferredRegister.Items ITEMS =
            DeferredRegister.createItems(ModIdsV2.MOD_ID);

    // -------------------------------------------------------------------------
    // 2 Peaceful Aerial Wildlife (MobCategory.AMBIENT)
    // -------------------------------------------------------------------------
    public static final DeferredHolder<EntityType<?>, EntityType<VelvetGlowMothEntity>> VELVET_GLOW_MOTH =
            ENTITY_TYPES.registerEntityType(
                    VelvetGlowMothEntity.ENTITY_ID,
                    VelvetGlowMothEntity::new,
                    MobCategory.AMBIENT,
                    builder -> builder
                            .sized(0.55F, 0.45F)
                            .eyeHeight(0.24F)
                            .clientTrackingRange(8)
                            .updateInterval(2)
            );

    public static final DeferredHolder<EntityType<?>, EntityType<ChromeHummingbirdEntity>> CHROME_HUMMINGBIRD =
            ENTITY_TYPES.registerEntityType(
                    ChromeHummingbirdEntity.ENTITY_ID,
                    ChromeHummingbirdEntity::new,
                    MobCategory.AMBIENT,
                    builder -> builder
                            .sized(0.45F, 0.40F)
                            .eyeHeight(0.22F)
                            .clientTrackingRange(8)
                            .updateInterval(2)
            );

    // -------------------------------------------------------------------------
    // 2 Peaceful Land Wildlife (MobCategory.CREATURE)
    // -------------------------------------------------------------------------
    public static final DeferredHolder<EntityType<?>, EntityType<RubberSlimePupEntity>> RUBBER_SLIME_PUP =
            ENTITY_TYPES.registerEntityType(
                    RubberSlimePupEntity.ENTITY_ID,
                    RubberSlimePupEntity::new,
                    MobCategory.CREATURE,
                    builder -> builder
                            .sized(0.65F, 0.60F)
                            .eyeHeight(0.42F)
                            .clientTrackingRange(10)
                            .updateInterval(2)
            );

    public static final DeferredHolder<EntityType<?>, EntityType<AmethystCrystalBeetleEntity>> AMETHYST_CRYSTAL_BEETLE =
            ENTITY_TYPES.registerEntityType(
                    AmethystCrystalBeetleEntity.ENTITY_ID,
                    AmethystCrystalBeetleEntity::new,
                    MobCategory.CREATURE,
                    builder -> builder
                            .sized(0.65F, 0.45F)
                            .eyeHeight(0.24F)
                            .clientTrackingRange(8)
                            .updateInterval(2)
            );

    // -------------------------------------------------------------------------
    // 2 Peaceful Aquatic & Cavern Wildlife
    // -------------------------------------------------------------------------
    public static final DeferredHolder<EntityType<?>, EntityType<LuminousKoiSwimmerEntity>> LUMINOUS_KOI_SWIMMER =
            ENTITY_TYPES.registerEntityType(
                    LuminousKoiSwimmerEntity.ENTITY_ID,
                    LuminousKoiSwimmerEntity::new,
                    MobCategory.WATER_AMBIENT,
                    builder -> builder
                            .sized(0.65F, 0.40F)
                            .eyeHeight(0.20F)
                            .clientTrackingRange(8)
                            .updateInterval(2)
            );

    public static final DeferredHolder<EntityType<?>, EntityType<CavernCrystalWispEntity>> CAVERN_CRYSTAL_WISP =
            ENTITY_TYPES.registerEntityType(
                    CavernCrystalWispEntity.ENTITY_ID,
                    CavernCrystalWispEntity::new,
                    MobCategory.AMBIENT,
                    builder -> builder
                            .sized(0.50F, 0.65F)
                            .eyeHeight(0.36F)
                            .clientTrackingRange(10)
                            .updateInterval(2)
            );

    // -------------------------------------------------------------------------
    // 6 Wildlife Spawn Eggs
    // -------------------------------------------------------------------------
    public static final DeferredItem<SpawnEggItem> VELVET_GLOW_MOTH_SPAWN_EGG =
            registerSpawnEgg(VelvetGlowMothEntity.ENTITY_ID, VELVET_GLOW_MOTH);
    public static final DeferredItem<SpawnEggItem> CHROME_HUMMINGBIRD_SPAWN_EGG =
            registerSpawnEgg(ChromeHummingbirdEntity.ENTITY_ID, CHROME_HUMMINGBIRD);
    public static final DeferredItem<SpawnEggItem> RUBBER_SLIME_PUP_SPAWN_EGG =
            registerSpawnEgg(RubberSlimePupEntity.ENTITY_ID, RUBBER_SLIME_PUP);
    public static final DeferredItem<SpawnEggItem> AMETHYST_CRYSTAL_BEETLE_SPAWN_EGG =
            registerSpawnEgg(AmethystCrystalBeetleEntity.ENTITY_ID, AMETHYST_CRYSTAL_BEETLE);
    public static final DeferredItem<SpawnEggItem> LUMINOUS_KOI_SWIMMER_SPAWN_EGG =
            registerSpawnEgg(LuminousKoiSwimmerEntity.ENTITY_ID, LUMINOUS_KOI_SWIMMER);
    public static final DeferredItem<SpawnEggItem> CAVERN_CRYSTAL_WISP_SPAWN_EGG =
            registerSpawnEgg(CavernCrystalWispEntity.ENTITY_ID, CAVERN_CRYSTAL_WISP);

    private ModEntitiesV4() {}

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
        event.put(VELVET_GLOW_MOTH.get(), VelvetGlowMothEntity.createAttributes().build());
        event.put(CHROME_HUMMINGBIRD.get(), ChromeHummingbirdEntity.createAttributes().build());
        event.put(RUBBER_SLIME_PUP.get(), RubberSlimePupEntity.createAttributes().build());
        event.put(AMETHYST_CRYSTAL_BEETLE.get(), AmethystCrystalBeetleEntity.createAttributes().build());
        event.put(LUMINOUS_KOI_SWIMMER.get(), LuminousKoiSwimmerEntity.createAttributes().build());
        event.put(CAVERN_CRYSTAL_WISP.get(), CavernCrystalWispEntity.createAttributes().build());
    }

    public static void registerSpawnPlacements(RegisterSpawnPlacementsEvent event) {
        event.register(
                VELVET_GLOW_MOTH.get(),
                SpawnPlacementTypes.NO_RESTRICTIONS,
                Heightmap.Types.MOTION_BLOCKING_NO_LEAVES,
                VelvetGlowMothEntity::checkGlowMothSpawnRules,
                RegisterSpawnPlacementsEvent.Operation.REPLACE
        );
        event.register(
                CHROME_HUMMINGBIRD.get(),
                SpawnPlacementTypes.NO_RESTRICTIONS,
                Heightmap.Types.MOTION_BLOCKING_NO_LEAVES,
                ChromeHummingbirdEntity::checkHummingbirdSpawnRules,
                RegisterSpawnPlacementsEvent.Operation.REPLACE
        );
        event.register(
                RUBBER_SLIME_PUP.get(),
                SpawnPlacementTypes.ON_GROUND,
                Heightmap.Types.MOTION_BLOCKING_NO_LEAVES,
                RubberSlimePupEntity::checkPupSpawnRules,
                RegisterSpawnPlacementsEvent.Operation.REPLACE
        );
        event.register(
                AMETHYST_CRYSTAL_BEETLE.get(),
                SpawnPlacementTypes.ON_GROUND,
                Heightmap.Types.MOTION_BLOCKING_NO_LEAVES,
                AmethystCrystalBeetleEntity::checkBeetleSpawnRules,
                RegisterSpawnPlacementsEvent.Operation.REPLACE
        );
        // NO_RESTRICTIONS so custom liquid latex & goo lagoons are eligible; checkKoiSpawnRules validates fluid
        event.register(
                LUMINOUS_KOI_SWIMMER.get(),
                SpawnPlacementTypes.NO_RESTRICTIONS,
                Heightmap.Types.MOTION_BLOCKING_NO_LEAVES,
                LuminousKoiSwimmerEntity::checkKoiSpawnRules,
                RegisterSpawnPlacementsEvent.Operation.REPLACE
        );
        event.register(
                CAVERN_CRYSTAL_WISP.get(),
                SpawnPlacementTypes.NO_RESTRICTIONS,
                Heightmap.Types.MOTION_BLOCKING_NO_LEAVES,
                CavernCrystalWispEntity::checkCavernWispSpawnRules,
                RegisterSpawnPlacementsEvent.Operation.REPLACE
        );
    }

    public static void register(IEventBus modEventBus) {
        ENTITY_TYPES.register(modEventBus);
        ITEMS.register(modEventBus);
        modEventBus.addListener(ModEntitiesV4::registerAttributes);
        modEventBus.addListener(ModEntitiesV4::registerSpawnPlacements);
    }

    public static void init() {}
}
