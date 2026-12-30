package com.latexcraft.v2.mob.v6.pack;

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
 * Standalone common-safe Wave v1.0.64 (V6) entity, attribute, and natural spawn-placement
 * registry for the 4 new Latex Dimension V6 creatures:
 *
 * <ol>
 *   <li>{@code latexcraft:abyssal_seahorse_drake} — Glowing aquatic dragon-seahorse ({@code 38 HP})</li>
 *   <li>{@code latexcraft:obsidian_cave_centipede} — 10-segment deep-cave horror {@code Y < 52} ({@code 46 HP})</li>
 *   <li>{@code latexcraft:velvet_tentacle_mimic} — Forest/ruins ambush tentacle horror ({@code 40 HP})</li>
 *   <li>{@code latexcraft:crystal_mantis_stalker} — Amethyst savanna/highlands predator ({@code 44 HP})</li>
 * </ol>
 *
 * <p>100% dedicated-server safe (zero client references): invoke {@link #register(DeferredRegister.Entities)},
 * {@link #registerAttributes(EntityAttributeCreationEvent)}, and
 * {@link #registerSpawnPlacements(RegisterSpawnPlacementsEvent)} during mod bootstrap.
 */
public final class ModMobsV6Pack {

    public static final String MOD_ID = ModIdsV2.MOD_ID;

    public static final String ABYSSAL_SEAHORSE_DRAKE_ID = AbyssalSeahorseDrakeEntity.ENTITY_ID;
    public static final String OBSIDIAN_CAVE_CENTIPEDE_ID = ObsidianCaveCentipedeEntity.ENTITY_ID;
    public static final String VELVET_TENTACLE_MIMIC_ID = VelvetTentacleMimicEntity.ENTITY_ID;
    public static final String CRYSTAL_MANTIS_STALKER_ID = CrystalMantisStalkerEntity.ENTITY_ID;

    public static final List<String> REGISTERED_ENTITY_IDS = List.of(
            ABYSSAL_SEAHORSE_DRAKE_ID,
            OBSIDIAN_CAVE_CENTIPEDE_ID,
            VELVET_TENTACLE_MIMIC_ID,
            CRYSTAL_MANTIS_STALKER_ID
    );

    private static volatile RegisteredMobsV6Pack registered;

    private ModMobsV6Pack() {}

    /**
     * Registers all 4 V6 creatures into the caller-supplied {@link DeferredRegister.Entities}
     * and caches the holders for attribute, spawn-placement, and client-renderer wiring.
     */
    public static RegisteredMobsV6Pack register(DeferredRegister.Entities entities) {
        Objects.requireNonNull(entities, "entities DeferredRegister must not be null");

        DeferredHolder<EntityType<?>, EntityType<AbyssalSeahorseDrakeEntity>> seahorse =
                entities.registerEntityType(
                        ABYSSAL_SEAHORSE_DRAKE_ID,
                        AbyssalSeahorseDrakeEntity::new,
                        MobCategory.WATER_CREATURE,
                        builder -> builder
                                .sized(0.95F, 1.55F)
                                .eyeHeight(1.15F)
                                .clientTrackingRange(10)
                                .updateInterval(2)
                );

        DeferredHolder<EntityType<?>, EntityType<ObsidianCaveCentipedeEntity>> centipede =
                entities.registerEntityType(
                        OBSIDIAN_CAVE_CENTIPEDE_ID,
                        ObsidianCaveCentipedeEntity::new,
                        MobCategory.MONSTER,
                        builder -> builder
                                .sized(1.25F, 0.80F)
                                .eyeHeight(0.48F)
                                .clientTrackingRange(10)
                                .updateInterval(2)
                );

        DeferredHolder<EntityType<?>, EntityType<VelvetTentacleMimicEntity>> mimic =
                entities.registerEntityType(
                        VELVET_TENTACLE_MIMIC_ID,
                        VelvetTentacleMimicEntity::new,
                        MobCategory.MONSTER,
                        builder -> builder
                                .sized(1.05F, 1.65F)
                                .eyeHeight(1.15F)
                                .clientTrackingRange(10)
                                .updateInterval(2)
                );

        DeferredHolder<EntityType<?>, EntityType<CrystalMantisStalkerEntity>> mantis =
                entities.registerEntityType(
                        CRYSTAL_MANTIS_STALKER_ID,
                        CrystalMantisStalkerEntity::new,
                        MobCategory.MONSTER,
                        builder -> builder
                                .sized(1.00F, 1.85F)
                                .eyeHeight(1.45F)
                                .clientTrackingRange(12)
                                .updateInterval(2)
                );

        RegisteredMobsV6Pack result = new RegisteredMobsV6Pack(seahorse, centipede, mimic, mantis);
        registered = result;
        return result;
    }

    public static RegisteredMobsV6Pack getRegistered() {
        return registered;
    }

    /**
     * Convenience helper registering the 4 V6 creature spawn eggs into a caller-supplied
     * {@link DeferredRegister.Items}.
     */
    public static List<DeferredItem<SpawnEggItem>> registerSpawnEggs(
            DeferredRegister.Items items,
            RegisteredMobsV6Pack reg
    ) {
        Objects.requireNonNull(items, "items DeferredRegister must not be null");
        Objects.requireNonNull(reg, "registered V6 mob holders must not be null");
        return List.of(
                registerSpawnEgg(items, ABYSSAL_SEAHORSE_DRAKE_ID, reg.abyssalSeahorseDrake()),
                registerSpawnEgg(items, OBSIDIAN_CAVE_CENTIPEDE_ID, reg.obsidianCaveCentipede()),
                registerSpawnEgg(items, VELVET_TENTACLE_MIMIC_ID, reg.velvetTentacleMimic()),
                registerSpawnEgg(items, CRYSTAL_MANTIS_STALKER_ID, reg.crystalMantisStalker())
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

    /**
     * One-call standalone registration wiring entity types, spawn eggs, attributes, and natural
     * spawn placements onto {@code modEventBus}.
     */
    public static RegisteredMobsV6Pack registerStandalone(IEventBus modEventBus) {
        Objects.requireNonNull(modEventBus, "modEventBus must not be null");
        DeferredRegister.Entities entities = DeferredRegister.createEntities(MOD_ID);
        DeferredRegister.Items items = DeferredRegister.createItems(MOD_ID);
        RegisteredMobsV6Pack result = register(entities);
        registerSpawnEggs(items, result);
        entities.register(modEventBus);
        items.register(modEventBus);
        modEventBus.addListener(ModMobsV6Pack::registerAttributes);
        modEventBus.addListener(ModMobsV6Pack::registerSpawnPlacements);
        return result;
    }

    public static void registerAttributes(EntityAttributeCreationEvent event) {
        RegisteredMobsV6Pack reg = registered;
        if (reg == null) {
            return;
        }
        event.put(reg.abyssalSeahorseDrake().get(), AbyssalSeahorseDrakeEntity.createAttributes().build());
        event.put(reg.obsidianCaveCentipede().get(), ObsidianCaveCentipedeEntity.createAttributes().build());
        event.put(reg.velvetTentacleMimic().get(), VelvetTentacleMimicEntity.createAttributes().build());
        event.put(reg.crystalMantisStalker().get(), CrystalMantisStalkerEntity.createAttributes().build());
    }

    public static void registerSpawnPlacements(RegisterSpawnPlacementsEvent event) {
        RegisteredMobsV6Pack reg = registered;
        if (reg == null) {
            return;
        }
        event.register(
                reg.abyssalSeahorseDrake().get(),
                SpawnPlacementTypes.NO_RESTRICTIONS,
                Heightmap.Types.MOTION_BLOCKING_NO_LEAVES,
                AbyssalSeahorseDrakeEntity::checkSeahorseSpawnRules,
                RegisterSpawnPlacementsEvent.Operation.REPLACE
        );
        event.register(
                reg.obsidianCaveCentipede().get(),
                SpawnPlacementTypes.ON_GROUND,
                Heightmap.Types.MOTION_BLOCKING_NO_LEAVES,
                ObsidianCaveCentipedeEntity::checkCaveCentipedeSpawnRules,
                RegisterSpawnPlacementsEvent.Operation.REPLACE
        );
        event.register(
                reg.velvetTentacleMimic().get(),
                SpawnPlacementTypes.ON_GROUND,
                Heightmap.Types.MOTION_BLOCKING_NO_LEAVES,
                VelvetTentacleMimicEntity::checkMimicSpawnRules,
                RegisterSpawnPlacementsEvent.Operation.REPLACE
        );
        event.register(
                reg.crystalMantisStalker().get(),
                SpawnPlacementTypes.ON_GROUND,
                Heightmap.Types.MOTION_BLOCKING_NO_LEAVES,
                CrystalMantisStalkerEntity::checkMantisSpawnRules,
                RegisterSpawnPlacementsEvent.Operation.REPLACE
        );
    }

    public record RegisteredMobsV6Pack(
            DeferredHolder<EntityType<?>, EntityType<AbyssalSeahorseDrakeEntity>> abyssalSeahorseDrake,
            DeferredHolder<EntityType<?>, EntityType<ObsidianCaveCentipedeEntity>> obsidianCaveCentipede,
            DeferredHolder<EntityType<?>, EntityType<VelvetTentacleMimicEntity>> velvetTentacleMimic,
            DeferredHolder<EntityType<?>, EntityType<CrystalMantisStalkerEntity>> crystalMantisStalker
    ) {
        public List<DeferredHolder<EntityType<?>, ? extends EntityType<?>>> asList() {
            return List.of(
                    abyssalSeahorseDrake,
                    obsidianCaveCentipede,
                    velvetTentacleMimic,
                    crystalMantisStalker
            );
        }
    }
}
