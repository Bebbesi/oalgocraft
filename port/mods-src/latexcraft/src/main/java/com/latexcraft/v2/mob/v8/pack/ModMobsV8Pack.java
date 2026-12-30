package com.latexcraft.v2.mob.v8.pack;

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
 * Standalone common-safe Wave {@code v1.0.66} (V8) entity, attribute, and natural spawn-placement
 * registry for 4 new Exotic Latex Dimension Creatures (bringing total living species to 55!):
 *
 * <ol>
 *   <li>{@code latexcraft:amethyst_crystal_fox} — Adorable glowing amethyst-tailed twilight fox ({@code 22 HP})</li>
 *   <li>{@code latexcraft:obsidian_lantern_owl} — Soaring bioluminescent twilight owl ({@code 20 HP})</li>
 *   <li>{@code latexcraft:crimson_cavern_serpent} — 8-segment crimson cave viper strictly {@code Y < 52} ({@code 44 HP})</li>
 *   <li>{@code latexcraft:pearlescent_jelly_leviathan} — Giant glowing drifting reef medusa ({@code 38 HP})</li>
 * </ol>
 *
 * <p>100% dedicated-server safe (zero client references): call {@link #register(DeferredRegister.Entities)},
 * {@link #registerAttributes(EntityAttributeCreationEvent)}, and
 * {@link #registerSpawnPlacements(RegisterSpawnPlacementsEvent)} during mod bootstrap.
 */
public final class ModMobsV8Pack {

    public static final String MOD_ID = ModIdsV2.MOD_ID;

    public static final String AMETHYST_CRYSTAL_FOX_ID = AmethystCrystalFoxEntity.ENTITY_ID;
    public static final String OBSIDIAN_LANTERN_OWL_ID = ObsidianLanternOwlEntity.ENTITY_ID;
    public static final String CRIMSON_CAVERN_SERPENT_ID = CrimsonCavernSerpentEntity.ENTITY_ID;
    public static final String PEARLESCENT_JELLY_LEVIATHAN_ID = PearlescentJellyLeviathanEntity.ENTITY_ID;

    public static final List<String> REGISTERED_ENTITY_IDS = List.of(
            AMETHYST_CRYSTAL_FOX_ID,
            OBSIDIAN_LANTERN_OWL_ID,
            CRIMSON_CAVERN_SERPENT_ID,
            PEARLESCENT_JELLY_LEVIATHAN_ID
    );

    private static volatile RegisteredMobsV8Pack registered;

    private ModMobsV8Pack() {}

    public static RegisteredMobsV8Pack register(DeferredRegister.Entities entities) {
        Objects.requireNonNull(entities, "entities DeferredRegister must not be null");

        DeferredHolder<EntityType<?>, EntityType<AmethystCrystalFoxEntity>> fox =
                entities.registerEntityType(
                        AMETHYST_CRYSTAL_FOX_ID,
                        AmethystCrystalFoxEntity::new,
                        MobCategory.CREATURE,
                        builder -> builder
                                .sized(0.75F, 0.65F)
                                .eyeHeight(0.45F)
                                .clientTrackingRange(10)
                                .updateInterval(2)
                );

        DeferredHolder<EntityType<?>, EntityType<ObsidianLanternOwlEntity>> owl =
                entities.registerEntityType(
                        OBSIDIAN_LANTERN_OWL_ID,
                        ObsidianLanternOwlEntity::new,
                        MobCategory.CREATURE,
                        builder -> builder
                                .sized(0.75F, 0.90F)
                                .eyeHeight(0.60F)
                                .clientTrackingRange(12)
                                .updateInterval(2)
                );

        DeferredHolder<EntityType<?>, EntityType<CrimsonCavernSerpentEntity>> serpent =
                entities.registerEntityType(
                        CRIMSON_CAVERN_SERPENT_ID,
                        CrimsonCavernSerpentEntity::new,
                        MobCategory.MONSTER,
                        builder -> builder
                                .sized(1.15F, 0.85F)
                                .eyeHeight(0.50F)
                                .clientTrackingRange(10)
                                .updateInterval(2)
                );

        DeferredHolder<EntityType<?>, EntityType<PearlescentJellyLeviathanEntity>> medusa =
                entities.registerEntityType(
                        PEARLESCENT_JELLY_LEVIATHAN_ID,
                        PearlescentJellyLeviathanEntity::new,
                        MobCategory.WATER_CREATURE,
                        builder -> builder
                                .sized(1.45F, 1.75F)
                                .eyeHeight(1.10F)
                                .clientTrackingRange(12)
                                .updateInterval(2)
                );

        RegisteredMobsV8Pack result = new RegisteredMobsV8Pack(fox, owl, serpent, medusa);
        registered = result;
        return result;
    }

    public static RegisteredMobsV8Pack getRegistered() {
        return registered;
    }

    public static List<DeferredItem<SpawnEggItem>> registerSpawnEggs(
            DeferredRegister.Items items,
            RegisteredMobsV8Pack reg
    ) {
        Objects.requireNonNull(items, "items DeferredRegister must not be null");
        Objects.requireNonNull(reg, "registered V8 mob holders must not be null");
        return List.of(
                registerSpawnEgg(items, AMETHYST_CRYSTAL_FOX_ID, reg.amethystCrystalFox()),
                registerSpawnEgg(items, OBSIDIAN_LANTERN_OWL_ID, reg.obsidianLanternOwl()),
                registerSpawnEgg(items, CRIMSON_CAVERN_SERPENT_ID, reg.crimsonCavernSerpent()),
                registerSpawnEgg(items, PEARLESCENT_JELLY_LEVIATHAN_ID, reg.pearlescentJellyLeviathan())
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

    public static RegisteredMobsV8Pack registerStandalone(IEventBus modEventBus) {
        Objects.requireNonNull(modEventBus, "modEventBus must not be null");
        DeferredRegister.Entities entities = DeferredRegister.createEntities(MOD_ID);
        DeferredRegister.Items items = DeferredRegister.createItems(MOD_ID);
        RegisteredMobsV8Pack result = register(entities);
        registerSpawnEggs(items, result);
        entities.register(modEventBus);
        items.register(modEventBus);
        modEventBus.addListener(ModMobsV8Pack::registerAttributes);
        modEventBus.addListener(ModMobsV8Pack::registerSpawnPlacements);
        return result;
    }

    public static void registerAttributes(EntityAttributeCreationEvent event) {
        RegisteredMobsV8Pack reg = registered;
        if (reg == null) {
            return;
        }
        event.put(reg.amethystCrystalFox().get(), AmethystCrystalFoxEntity.createAttributes().build());
        event.put(reg.obsidianLanternOwl().get(), ObsidianLanternOwlEntity.createAttributes().build());
        event.put(reg.crimsonCavernSerpent().get(), CrimsonCavernSerpentEntity.createAttributes().build());
        event.put(reg.pearlescentJellyLeviathan().get(), PearlescentJellyLeviathanEntity.createAttributes().build());
    }

    public static void registerSpawnPlacements(RegisterSpawnPlacementsEvent event) {
        RegisteredMobsV8Pack reg = registered;
        if (reg == null) {
            return;
        }
        event.register(
                reg.amethystCrystalFox().get(),
                SpawnPlacementTypes.ON_GROUND,
                Heightmap.Types.MOTION_BLOCKING_NO_LEAVES,
                AmethystCrystalFoxEntity::checkFoxSpawnRules,
                RegisterSpawnPlacementsEvent.Operation.REPLACE
        );
        event.register(
                reg.obsidianLanternOwl().get(),
                SpawnPlacementTypes.NO_RESTRICTIONS,
                Heightmap.Types.MOTION_BLOCKING_NO_LEAVES,
                ObsidianLanternOwlEntity::checkOwlSpawnRules,
                RegisterSpawnPlacementsEvent.Operation.REPLACE
        );
        event.register(
                reg.crimsonCavernSerpent().get(),
                SpawnPlacementTypes.ON_GROUND,
                Heightmap.Types.MOTION_BLOCKING_NO_LEAVES,
                CrimsonCavernSerpentEntity::checkCavernSerpentSpawnRules,
                RegisterSpawnPlacementsEvent.Operation.REPLACE
        );
        event.register(
                reg.pearlescentJellyLeviathan().get(),
                SpawnPlacementTypes.NO_RESTRICTIONS,
                Heightmap.Types.MOTION_BLOCKING_NO_LEAVES,
                PearlescentJellyLeviathanEntity::checkMedusaSpawnRules,
                RegisterSpawnPlacementsEvent.Operation.REPLACE
        );
    }

    public record RegisteredMobsV8Pack(
            DeferredHolder<EntityType<?>, EntityType<AmethystCrystalFoxEntity>> amethystCrystalFox,
            DeferredHolder<EntityType<?>, EntityType<ObsidianLanternOwlEntity>> obsidianLanternOwl,
            DeferredHolder<EntityType<?>, EntityType<CrimsonCavernSerpentEntity>> crimsonCavernSerpent,
            DeferredHolder<EntityType<?>, EntityType<PearlescentJellyLeviathanEntity>> pearlescentJellyLeviathan
    ) {
        public List<DeferredHolder<EntityType<?>, ? extends EntityType<?>>> asList() {
            return List.of(
                    amethystCrystalFox,
                    obsidianLanternOwl,
                    crimsonCavernSerpent,
                    pearlescentJellyLeviathan
            );
        }
    }
}
