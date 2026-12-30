package com.latexcraft.v2.mob.v9.pack;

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
import org.jspecify.annotations.Nullable;

/**
 * Standalone common-safe Wave {@code v1.0.67} (V9) entity, attribute, and natural spawn-placement
 * registry for 4 new Deep-Cavern &amp; Citadel Creatures (reaching 61 Living Species!):
 *
 * <ol>
 *   <li>{@code latexcraft:geode_crystal_crab} — Glittering amethyst-shelled cavern crab ({@code 32 HP})</li>
 *   <li>{@code latexcraft:abyssal_magma_salamander} — Glowing volcanic-resin cave salamander ({@code 36 HP}, fire-immune)</li>
 *   <li>{@code latexcraft:velvet_spore_drifter} — Peaceful floating bioluminescent cavern spore-jelly ({@code 24 HP})</li>
 *   <li>{@code latexcraft:obsidian_gargoyle_stalker} — Winged obsidian gargoyle sentinel ({@code 48 HP})</li>
 * </ol>
 *
 * <p>100% dedicated-server safe (zero client references): call {@link #register(DeferredRegister.Entities)},
 * {@link #registerAttributes(EntityAttributeCreationEvent)}, and
 * {@link #registerSpawnPlacements(RegisterSpawnPlacementsEvent)} during mod bootstrap.
 */
public final class ModMobsV9Pack {

    public static final String MOD_ID = ModIdsV2.MOD_ID;

    public static final String GEODE_CRYSTAL_CRAB_ID = GeodeCrystalCrabEntity.ENTITY_ID;
    public static final String ABYSSAL_MAGMA_SALAMANDER_ID = AbyssalMagmaSalamanderEntity.ENTITY_ID;
    public static final String VELVET_SPORE_DRIFTER_ID = VelvetSporeDrifterEntity.ENTITY_ID;
    public static final String OBSIDIAN_GARGOYLE_STALKER_ID = ObsidianGargoyleStalkerEntity.ENTITY_ID;

    public static final List<String> REGISTERED_ENTITY_IDS = List.of(
            GEODE_CRYSTAL_CRAB_ID,
            ABYSSAL_MAGMA_SALAMANDER_ID,
            VELVET_SPORE_DRIFTER_ID,
            OBSIDIAN_GARGOYLE_STALKER_ID
    );

    private static volatile @Nullable RegisteredMobsV9Pack registered;

    private ModMobsV9Pack() {}

    public static RegisteredMobsV9Pack register(DeferredRegister.Entities entities) {
        Objects.requireNonNull(entities, "entities DeferredRegister must not be null");

        DeferredHolder<EntityType<?>, EntityType<GeodeCrystalCrabEntity>> crab =
                entities.registerEntityType(
                        GEODE_CRYSTAL_CRAB_ID,
                        GeodeCrystalCrabEntity::new,
                        MobCategory.CREATURE,
                        builder -> builder
                                .sized(0.95F, 0.70F)
                                .eyeHeight(0.42F)
                                .clientTrackingRange(10)
                                .updateInterval(2)
                );

        DeferredHolder<EntityType<?>, EntityType<AbyssalMagmaSalamanderEntity>> salamander =
                entities.registerEntityType(
                        ABYSSAL_MAGMA_SALAMANDER_ID,
                        AbyssalMagmaSalamanderEntity::new,
                        MobCategory.MONSTER,
                        builder -> builder
                                .sized(1.10F, 0.65F)
                                .eyeHeight(0.38F)
                                .fireImmune()
                                .clientTrackingRange(10)
                                .updateInterval(2)
                );

        DeferredHolder<EntityType<?>, EntityType<VelvetSporeDrifterEntity>> drifter =
                entities.registerEntityType(
                        VELVET_SPORE_DRIFTER_ID,
                        VelvetSporeDrifterEntity::new,
                        MobCategory.CREATURE,
                        builder -> builder
                                .sized(0.85F, 1.15F)
                                .eyeHeight(0.65F)
                                .clientTrackingRange(12)
                                .updateInterval(2)
                );

        DeferredHolder<EntityType<?>, EntityType<ObsidianGargoyleStalkerEntity>> gargoyle =
                entities.registerEntityType(
                        OBSIDIAN_GARGOYLE_STALKER_ID,
                        ObsidianGargoyleStalkerEntity::new,
                        MobCategory.MONSTER,
                        builder -> builder
                                .sized(1.05F, 1.85F)
                                .eyeHeight(1.45F)
                                .fireImmune()
                                .clientTrackingRange(14)
                                .updateInterval(2)
                );

        RegisteredMobsV9Pack result = new RegisteredMobsV9Pack(crab, salamander, drifter, gargoyle);
        registered = result;
        return result;
    }

    public static @Nullable RegisteredMobsV9Pack getRegistered() {
        return registered;
    }

    public static List<DeferredItem<SpawnEggItem>> registerSpawnEggs(
            DeferredRegister.Items items,
            RegisteredMobsV9Pack reg
    ) {
        Objects.requireNonNull(items, "items DeferredRegister must not be null");
        Objects.requireNonNull(reg, "registered V9 mob holders must not be null");
        return List.of(
                registerSpawnEgg(items, GEODE_CRYSTAL_CRAB_ID, reg.geodeCrystalCrab()),
                registerSpawnEgg(items, ABYSSAL_MAGMA_SALAMANDER_ID, reg.abyssalMagmaSalamander()),
                registerSpawnEgg(items, VELVET_SPORE_DRIFTER_ID, reg.velvetSporeDrifter()),
                registerSpawnEgg(items, OBSIDIAN_GARGOYLE_STALKER_ID, reg.obsidianGargoyleStalker())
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

    public static RegisteredMobsV9Pack registerStandalone(IEventBus modEventBus) {
        Objects.requireNonNull(modEventBus, "modEventBus must not be null");
        DeferredRegister.Entities entities = DeferredRegister.createEntities(MOD_ID);
        DeferredRegister.Items items = DeferredRegister.createItems(MOD_ID);
        RegisteredMobsV9Pack result = register(entities);
        registerSpawnEggs(items, result);
        entities.register(modEventBus);
        items.register(modEventBus);
        modEventBus.addListener(ModMobsV9Pack::registerAttributes);
        modEventBus.addListener(ModMobsV9Pack::registerSpawnPlacements);
        return result;
    }

    public static void registerAttributes(EntityAttributeCreationEvent event) {
        RegisteredMobsV9Pack reg = registered;
        if (reg == null) {
            return;
        }
        event.put(reg.geodeCrystalCrab().get(), GeodeCrystalCrabEntity.createAttributes().build());
        event.put(reg.abyssalMagmaSalamander().get(), AbyssalMagmaSalamanderEntity.createAttributes().build());
        event.put(reg.velvetSporeDrifter().get(), VelvetSporeDrifterEntity.createAttributes().build());
        event.put(reg.obsidianGargoyleStalker().get(), ObsidianGargoyleStalkerEntity.createAttributes().build());
    }

    public static void registerSpawnPlacements(RegisterSpawnPlacementsEvent event) {
        RegisteredMobsV9Pack reg = registered;
        if (reg == null) {
            return;
        }
        event.register(
                reg.geodeCrystalCrab().get(),
                SpawnPlacementTypes.ON_GROUND,
                Heightmap.Types.MOTION_BLOCKING_NO_LEAVES,
                GeodeCrystalCrabEntity::checkGeodeCrabSpawnRules,
                RegisterSpawnPlacementsEvent.Operation.REPLACE
        );
        event.register(
                reg.abyssalMagmaSalamander().get(),
                SpawnPlacementTypes.ON_GROUND,
                Heightmap.Types.MOTION_BLOCKING_NO_LEAVES,
                AbyssalMagmaSalamanderEntity::checkMagmaSalamanderSpawnRules,
                RegisterSpawnPlacementsEvent.Operation.REPLACE
        );
        event.register(
                reg.velvetSporeDrifter().get(),
                SpawnPlacementTypes.NO_RESTRICTIONS,
                Heightmap.Types.MOTION_BLOCKING_NO_LEAVES,
                VelvetSporeDrifterEntity::checkSporeDrifterSpawnRules,
                RegisterSpawnPlacementsEvent.Operation.REPLACE
        );
        event.register(
                reg.obsidianGargoyleStalker().get(),
                SpawnPlacementTypes.NO_RESTRICTIONS,
                Heightmap.Types.MOTION_BLOCKING_NO_LEAVES,
                ObsidianGargoyleStalkerEntity::checkGargoyleSpawnRules,
                RegisterSpawnPlacementsEvent.Operation.REPLACE
        );
    }

    public record RegisteredMobsV9Pack(
            DeferredHolder<EntityType<?>, EntityType<GeodeCrystalCrabEntity>> geodeCrystalCrab,
            DeferredHolder<EntityType<?>, EntityType<AbyssalMagmaSalamanderEntity>> abyssalMagmaSalamander,
            DeferredHolder<EntityType<?>, EntityType<VelvetSporeDrifterEntity>> velvetSporeDrifter,
            DeferredHolder<EntityType<?>, EntityType<ObsidianGargoyleStalkerEntity>> obsidianGargoyleStalker
    ) {
        public List<DeferredHolder<EntityType<?>, ? extends EntityType<?>>> asList() {
            return List.of(
                    geodeCrystalCrab,
                    abyssalMagmaSalamander,
                    velvetSporeDrifter,
                    obsidianGargoyleStalker
            );
        }
    }
}
