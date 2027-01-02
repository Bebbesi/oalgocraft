package com.latexcraft.v3.mob.aqua.pelagic;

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
 * Common-safe V3 registry for all 3 Bioluminescent Pelagic Aquatic species, their spawn eggs,
 * bespoke bioluminescent drop items, entity attributes, and dual-fluid spawn placements.
 *
 * <p>Wired via {@code tools/v3_fragments/lc2_aqua_manta_jelly.json} ({@code order: 60}). Client
 * renderers and model layers live strictly under
 * {@code com.latexcraft.v3.mob.aqua.pelagic.client.ModAquaPelagicMobsV3Client}.
 */
public final class ModAquaPelagicMobsV3 {

    public static final DeferredRegister.Entities ENTITY_TYPES =
            DeferredRegister.createEntities(PelagicAquaIdsV3.MOD_ID);

    public static final DeferredRegister.Items ITEMS =
            DeferredRegister.createItems(PelagicAquaIdsV3.MOD_ID);

    // -------------------------------------------------------------------------
    // 3 Bioluminescent Pelagic Aquatic Species
    // -------------------------------------------------------------------------

    public static final DeferredHolder<EntityType<?>, EntityType<LuminousMantaRayV3Entity>>
            LUMINOUS_MANTA_RAY = ENTITY_TYPES.registerEntityType(
                    PelagicAquaIdsV3.LUMINOUS_MANTA_RAY,
                    LuminousMantaRayV3Entity::new,
                    MobCategory.WATER_CREATURE,
                    builder -> builder
                            .sized(1.65F, 0.55F)
                            .eyeHeight(0.28F)
                            .clientTrackingRange(10)
                            .updateInterval(2)
            );

    public static final DeferredHolder<EntityType<?>, EntityType<NeonJellyfishDrifterV3Entity>>
            NEON_JELLYFISH_DRIFTER = ENTITY_TYPES.registerEntityType(
                    PelagicAquaIdsV3.NEON_JELLYFISH_DRIFTER,
                    NeonJellyfishDrifterV3Entity::new,
                    MobCategory.WATER_AMBIENT,
                    builder -> builder
                            .sized(0.80F, 1.05F)
                            .eyeHeight(0.62F)
                            .clientTrackingRange(8)
                            .updateInterval(2)
            );

    public static final DeferredHolder<EntityType<?>, EntityType<PhantomCombJellyV3Entity>>
            PHANTOM_COMB_JELLY = ENTITY_TYPES.registerEntityType(
                    PelagicAquaIdsV3.PHANTOM_COMB_JELLY,
                    PhantomCombJellyV3Entity::new,
                    MobCategory.WATER_AMBIENT,
                    builder -> builder
                            .sized(0.65F, 0.72F)
                            .eyeHeight(0.36F)
                            .clientTrackingRange(8)
                            .updateInterval(2)
            );

    // -------------------------------------------------------------------------
    // 3 Spawn Eggs
    // -------------------------------------------------------------------------

    public static final DeferredItem<SpawnEggItem> LUMINOUS_MANTA_RAY_SPAWN_EGG =
            registerSpawnEgg(PelagicAquaIdsV3.LUMINOUS_MANTA_RAY, LUMINOUS_MANTA_RAY);

    public static final DeferredItem<SpawnEggItem> NEON_JELLYFISH_DRIFTER_SPAWN_EGG =
            registerSpawnEgg(PelagicAquaIdsV3.NEON_JELLYFISH_DRIFTER, NEON_JELLYFISH_DRIFTER);

    public static final DeferredItem<SpawnEggItem> PHANTOM_COMB_JELLY_SPAWN_EGG =
            registerSpawnEgg(PelagicAquaIdsV3.PHANTOM_COMB_JELLY, PHANTOM_COMB_JELLY);

    // -------------------------------------------------------------------------
    // 2 Bespoke Bioluminescent Pelagic Drop Materials
    // -------------------------------------------------------------------------

    public static final DeferredItem<Item> LUMINOUS_MANTA_MEMBRANE =
            ITEMS.registerSimpleItem(
                    PelagicAquaIdsV3.LUMINOUS_MANTA_MEMBRANE,
                    props -> props.rarity(Rarity.UNCOMMON).stacksTo(64)
            );

    public static final DeferredItem<Item> PHANTOM_COMB_RESIN_DROPLET =
            ITEMS.registerSimpleItem(
                    PelagicAquaIdsV3.PHANTOM_COMB_RESIN_DROPLET,
                    props -> props.rarity(Rarity.UNCOMMON).stacksTo(64)
            );

    private static final AtomicBoolean REGISTERED = new AtomicBoolean(false);

    private ModAquaPelagicMobsV3() {}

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

    public static void registerAttributes(EntityAttributeCreationEvent event) {
        event.put(LUMINOUS_MANTA_RAY.get(), LuminousMantaRayV3Entity.createAttributes().build());
        event.put(NEON_JELLYFISH_DRIFTER.get(), NeonJellyfishDrifterV3Entity.createAttributes().build());
        event.put(PHANTOM_COMB_JELLY.get(), PhantomCombJellyV3Entity.createAttributes().build());
    }

    public static void registerSpawnPlacements(RegisterSpawnPlacementsEvent event) {
        // NO_RESTRICTIONS lets NeoForge evaluate both water AND custom liquid latex/goo basins;
        // checkPelagicFluidSpawnRules strictly enforces PelagicAquaIdsV3.isSwimmableFluid(fs).
        event.register(
                LUMINOUS_MANTA_RAY.get(),
                SpawnPlacementTypes.NO_RESTRICTIONS,
                Heightmap.Types.MOTION_BLOCKING_NO_LEAVES,
                PelagicAquaSwimmerBase::checkPelagicFluidSpawnRules,
                RegisterSpawnPlacementsEvent.Operation.REPLACE
        );
        event.register(
                NEON_JELLYFISH_DRIFTER.get(),
                SpawnPlacementTypes.NO_RESTRICTIONS,
                Heightmap.Types.MOTION_BLOCKING_NO_LEAVES,
                PelagicAquaSwimmerBase::checkPelagicFluidSpawnRules,
                RegisterSpawnPlacementsEvent.Operation.REPLACE
        );
        event.register(
                PHANTOM_COMB_JELLY.get(),
                SpawnPlacementTypes.NO_RESTRICTIONS,
                Heightmap.Types.MOTION_BLOCKING_NO_LEAVES,
                PelagicAquaSwimmerBase::checkPelagicFluidSpawnRules,
                RegisterSpawnPlacementsEvent.Operation.REPLACE
        );
    }

    public static void register(IEventBus modEventBus) {
        if (modEventBus == null || !REGISTERED.compareAndSet(false, true)) {
            return;
        }
        ENTITY_TYPES.register(modEventBus);
        ITEMS.register(modEventBus);
        modEventBus.addListener(ModAquaPelagicMobsV3::registerAttributes);
        modEventBus.addListener(ModAquaPelagicMobsV3::registerSpawnPlacements);
    }
}
