package com.latexcraft.v2.mob.v7.canopy;

import com.latexcraft.v2.ModIdsV2;
import java.util.List;
import java.util.Objects;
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
 * Standalone common-safe Wave v1.0.65 (V7) entity, attribute, and natural spawn-placement
 * registry for the 3 Tentacled &amp; Sky Canopy Creatures:
 *
 * <ol>
 *   <li>{@code latexcraft:crimson_tendril_weaver} — 8-tendril crimson grotto/cave horror ({@code 44 HP})</li>
 *   <li>{@code latexcraft:velvet_manta_glider} — Ethereal wide-winged twilight sky manta ({@code 28 HP})</li>
 *   <li>{@code latexcraft:prismatic_crystal_wraith} — Hovering crystalline specter ({@code 46 HP})</li>
 * </ol>
 *
 * <p>100% dedicated-server safe (zero client rendering imports): invoke
 * {@link #register(DeferredRegister.Entities)},
 * {@link #registerAttributes(EntityAttributeCreationEvent)}, and
 * {@link #registerSpawnPlacements(RegisterSpawnPlacementsEvent)} during mod bootstrap.
 */
public final class ModMobsV7Canopy {

    public static final String MOD_ID = ModIdsV2.MOD_ID;

    public static final String CRIMSON_TENDRIL_WEAVER_ID = CrimsonTendrilWeaverEntity.ENTITY_ID;
    public static final String VELVET_MANTA_GLIDER_ID = VelvetMantaGliderEntity.ENTITY_ID;
    public static final String PRISMATIC_CRYSTAL_WRAITH_ID = PrismaticCrystalWraithEntity.ENTITY_ID;

    public static final List<String> REGISTERED_ENTITY_IDS = List.of(
            CRIMSON_TENDRIL_WEAVER_ID,
            VELVET_MANTA_GLIDER_ID,
            PRISMATIC_CRYSTAL_WRAITH_ID
    );

    private static volatile RegisteredMobsV7Canopy registered;

    private ModMobsV7Canopy() {}

    /** Registers all 3 V7 canopy/tentacle creatures into caller-supplied DeferredRegister.Entities. */
    public static RegisteredMobsV7Canopy register(DeferredRegister.Entities entities) {
        Objects.requireNonNull(entities, "entities DeferredRegister must not be null");

        DeferredHolder<EntityType<?>, EntityType<CrimsonTendrilWeaverEntity>> weaver =
                entities.registerEntityType(
                        CRIMSON_TENDRIL_WEAVER_ID,
                        CrimsonTendrilWeaverEntity::new,
                        MobCategory.MONSTER,
                        builder -> builder
                                .sized(1.20F, 1.75F)
                                .eyeHeight(1.25F)
                                .clientTrackingRange(10)
                                .updateInterval(2)
                );

        DeferredHolder<EntityType<?>, EntityType<VelvetMantaGliderEntity>> manta =
                entities.registerEntityType(
                        VELVET_MANTA_GLIDER_ID,
                        VelvetMantaGliderEntity::new,
                        MobCategory.AMBIENT,
                        builder -> builder
                                .sized(1.55F, 0.65F)
                                .eyeHeight(0.38F)
                                .clientTrackingRange(12)
                                .updateInterval(2)
                );

        DeferredHolder<EntityType<?>, EntityType<PrismaticCrystalWraithEntity>> wraith =
                entities.registerEntityType(
                        PRISMATIC_CRYSTAL_WRAITH_ID,
                        PrismaticCrystalWraithEntity::new,
                        MobCategory.MONSTER,
                        builder -> builder
                                .sized(1.05F, 2.05F)
                                .eyeHeight(1.48F)
                                .clientTrackingRange(12)
                                .updateInterval(2)
                );

        RegisteredMobsV7Canopy result = new RegisteredMobsV7Canopy(weaver, manta, wraith);
        registered = result;
        return result;
    }

    public static RegisteredMobsV7Canopy getRegistered() {
        return registered;
    }

    /** Convenience helper registering spawn eggs into caller-supplied DeferredRegister.Items. */
    public static List<DeferredItem<SpawnEggItem>> registerSpawnEggs(
            DeferredRegister.Items items,
            RegisteredMobsV7Canopy reg
    ) {
        Objects.requireNonNull(items, "items DeferredRegister must not be null");
        Objects.requireNonNull(reg, "registered V7 canopy holders must not be null");
        return List.of(
                registerSpawnEgg(items, CRIMSON_TENDRIL_WEAVER_ID, reg.crimsonTendrilWeaver()),
                registerSpawnEgg(items, VELVET_MANTA_GLIDER_ID, reg.velvetMantaGlider()),
                registerSpawnEgg(items, PRISMATIC_CRYSTAL_WRAITH_ID, reg.prismaticCrystalWraith())
        );
    }

    private static <T extends Mob> DeferredItem<SpawnEggItem> registerSpawnEgg(
            DeferredRegister.Items items,
            String entityId,
            DeferredHolder<EntityType<?>, EntityType<T>> holder
    ) {
        return items.registerItem(
                entityId + "_spawn_egg",
                SpawnEggItem::new,
                props -> props.spawns(holder.get())
        );
    }

    /** One-call standalone registration wiring entities, spawn eggs, attributes & placements. */
    public static RegisteredMobsV7Canopy registerStandalone(IEventBus modEventBus) {
        Objects.requireNonNull(modEventBus, "modEventBus must not be null");
        DeferredRegister.Entities entities = DeferredRegister.createEntities(MOD_ID);
        DeferredRegister.Items items = DeferredRegister.createItems(MOD_ID);
        RegisteredMobsV7Canopy result = register(entities);
        registerSpawnEggs(items, result);
        entities.register(modEventBus);
        items.register(modEventBus);
        modEventBus.addListener(ModMobsV7Canopy::registerAttributes);
        modEventBus.addListener(ModMobsV7Canopy::registerSpawnPlacements);
        return result;
    }

    public static void registerAttributes(EntityAttributeCreationEvent event) {
        RegisteredMobsV7Canopy reg = registered;
        if (reg == null) {
            return;
        }
        event.put(reg.crimsonTendrilWeaver().get(), CrimsonTendrilWeaverEntity.createAttributes().build());
        event.put(reg.velvetMantaGlider().get(), VelvetMantaGliderEntity.createAttributes().build());
        event.put(reg.prismaticCrystalWraith().get(), PrismaticCrystalWraithEntity.createAttributes().build());
    }

    public static void registerSpawnPlacements(RegisterSpawnPlacementsEvent event) {
        RegisteredMobsV7Canopy reg = registered;
        if (reg == null) {
            return;
        }
        event.register(
                reg.crimsonTendrilWeaver().get(),
                SpawnPlacementTypes.ON_GROUND,
                Heightmap.Types.MOTION_BLOCKING_NO_LEAVES,
                CrimsonTendrilWeaverEntity::checkCrimsonWeaverSpawnRules,
                RegisterSpawnPlacementsEvent.Operation.REPLACE
        );
        event.register(
                reg.velvetMantaGlider().get(),
                SpawnPlacementTypes.NO_RESTRICTIONS,
                Heightmap.Types.MOTION_BLOCKING_NO_LEAVES,
                VelvetMantaGliderEntity::checkMantaGliderSpawnRules,
                RegisterSpawnPlacementsEvent.Operation.REPLACE
        );
        event.register(
                reg.prismaticCrystalWraith().get(),
                SpawnPlacementTypes.NO_RESTRICTIONS,
                Heightmap.Types.MOTION_BLOCKING_NO_LEAVES,
                PrismaticCrystalWraithEntity::checkCrystalWraithSpawnRules,
                RegisterSpawnPlacementsEvent.Operation.REPLACE
        );
    }

    public record RegisteredMobsV7Canopy(
            DeferredHolder<EntityType<?>, EntityType<CrimsonTendrilWeaverEntity>> crimsonTendrilWeaver,
            DeferredHolder<EntityType<?>, EntityType<VelvetMantaGliderEntity>> velvetMantaGlider,
            DeferredHolder<EntityType<?>, EntityType<PrismaticCrystalWraithEntity>> prismaticCrystalWraith
    ) {
        public List<DeferredHolder<EntityType<?>, ? extends EntityType<?>>> asList() {
            return List.of(crimsonTendrilWeaver, velvetMantaGlider, prismaticCrystalWraith);
        }
    }
}
