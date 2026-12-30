package com.latexcraft.v2.mob.v7.depth;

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
 * Standalone dedicated-server-safe Wave v1.0.65 (V7) entity, attribute, and natural spawn-placement
 * registry for the 3 new Aquatic &amp; Deep-Cavern Latex Dimension creatures:
 *
 * <ol>
 *   <li>{@code latexcraft:abyssal_ribbon_leviathan} — 7-segment bioluminescent oarfish-serpent ({@code 42 HP})</li>
 *   <li>{@code latexcraft:cavern_obsidian_beetle_titan} — Armored rose-quartz cavern rhinoceros beetle {@code Y < 50} ({@code 52 HP})</li>
 *   <li>{@code latexcraft:bioluminescent_cave_axolotl} — Friendly glowing rose-cyan subterranean pool salamander ({@code 20 HP})</li>
 * </ol>
 */
public final class ModMobsV7Depth {

    public static final String MOD_ID = ModIdsV2.MOD_ID;

    public static final String ABYSSAL_RIBBON_LEVIATHAN_ID = AbyssalRibbonLeviathanEntity.ENTITY_ID;
    public static final String CAVERN_OBSIDIAN_BEETLE_TITAN_ID = CavernObsidianBeetleTitanEntity.ENTITY_ID;
    public static final String BIOLUMINESCENT_CAVE_AXOLOTL_ID = BioluminescentCaveAxolotlEntity.ENTITY_ID;

    public static final List<String> REGISTERED_ENTITY_IDS = List.of(
            ABYSSAL_RIBBON_LEVIATHAN_ID,
            CAVERN_OBSIDIAN_BEETLE_TITAN_ID,
            BIOLUMINESCENT_CAVE_AXOLOTL_ID
    );

    private static volatile RegisteredMobsV7Depth registered;

    private ModMobsV7Depth() {}

    /** Registers all 3 V7 aquatic &amp; deep-cavern entities into the caller-supplied DeferredRegister. */
    public static RegisteredMobsV7Depth register(DeferredRegister.Entities entities) {
        Objects.requireNonNull(entities, "entities DeferredRegister must not be null");

        DeferredHolder<EntityType<?>, EntityType<AbyssalRibbonLeviathanEntity>> ribbon =
                entities.registerEntityType(
                        ABYSSAL_RIBBON_LEVIATHAN_ID,
                        AbyssalRibbonLeviathanEntity::new,
                        MobCategory.WATER_CREATURE,
                        builder -> builder
                                .sized(1.05F, 0.85F)
                                .eyeHeight(0.50F)
                                .clientTrackingRange(12)
                                .updateInterval(2)
                );

        DeferredHolder<EntityType<?>, EntityType<CavernObsidianBeetleTitanEntity>> beetle =
                entities.registerEntityType(
                        CAVERN_OBSIDIAN_BEETLE_TITAN_ID,
                        CavernObsidianBeetleTitanEntity::new,
                        MobCategory.MONSTER,
                        builder -> builder
                                .sized(1.50F, 1.15F)
                                .eyeHeight(0.75F)
                                .clientTrackingRange(10)
                                .updateInterval(2)
                );

        DeferredHolder<EntityType<?>, EntityType<BioluminescentCaveAxolotlEntity>> axolotl =
                entities.registerEntityType(
                        BIOLUMINESCENT_CAVE_AXOLOTL_ID,
                        BioluminescentCaveAxolotlEntity::new,
                        MobCategory.UNDERGROUND_WATER_CREATURE,
                        builder -> builder
                                .sized(0.80F, 0.50F)
                                .eyeHeight(0.28F)
                                .clientTrackingRange(10)
                                .updateInterval(2)
                );

        RegisteredMobsV7Depth result = new RegisteredMobsV7Depth(ribbon, beetle, axolotl);
        registered = result;
        return result;
    }

    public static RegisteredMobsV7Depth getRegistered() {
        return registered;
    }

    /** Convenience helper registering spawn eggs for all 3 V7 depth entities. */
    public static List<DeferredItem<SpawnEggItem>> registerSpawnEggs(
            DeferredRegister.Items items,
            RegisteredMobsV7Depth reg
    ) {
        Objects.requireNonNull(items, "items DeferredRegister must not be null");
        Objects.requireNonNull(reg, "registered V7 depth mob holders must not be null");
        return List.of(
                registerSpawnEgg(items, ABYSSAL_RIBBON_LEVIATHAN_ID, reg.abyssalRibbonLeviathan()),
                registerSpawnEgg(items, CAVERN_OBSIDIAN_BEETLE_TITAN_ID, reg.cavernObsidianBeetleTitan()),
                registerSpawnEgg(items, BIOLUMINESCENT_CAVE_AXOLOTL_ID, reg.bioluminescentCaveAxolotl())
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

    /** One-call standalone registration wiring entities, spawn eggs, attributes, and spawn placements. */
    public static RegisteredMobsV7Depth registerStandalone(IEventBus modEventBus) {
        Objects.requireNonNull(modEventBus, "modEventBus must not be null");
        DeferredRegister.Entities entities = DeferredRegister.createEntities(MOD_ID);
        DeferredRegister.Items items = DeferredRegister.createItems(MOD_ID);
        RegisteredMobsV7Depth result = register(entities);
        registerSpawnEggs(items, result);
        entities.register(modEventBus);
        items.register(modEventBus);
        modEventBus.addListener(ModMobsV7Depth::registerAttributes);
        modEventBus.addListener(ModMobsV7Depth::registerSpawnPlacements);
        return result;
    }

    public static void registerAttributes(EntityAttributeCreationEvent event) {
        RegisteredMobsV7Depth reg = registered;
        if (reg == null) {
            return;
        }
        event.put(reg.abyssalRibbonLeviathan().get(), AbyssalRibbonLeviathanEntity.createAttributes().build());
        event.put(reg.cavernObsidianBeetleTitan().get(), CavernObsidianBeetleTitanEntity.createAttributes().build());
        event.put(reg.bioluminescentCaveAxolotl().get(), BioluminescentCaveAxolotlEntity.createAttributes().build());
    }

    public static void registerSpawnPlacements(RegisterSpawnPlacementsEvent event) {
        RegisteredMobsV7Depth reg = registered;
        if (reg == null) {
            return;
        }
        event.register(
                reg.abyssalRibbonLeviathan().get(),
                SpawnPlacementTypes.NO_RESTRICTIONS,
                Heightmap.Types.MOTION_BLOCKING_NO_LEAVES,
                AbyssalRibbonLeviathanEntity::checkRibbonSpawnRules,
                RegisterSpawnPlacementsEvent.Operation.REPLACE
        );
        event.register(
                reg.cavernObsidianBeetleTitan().get(),
                SpawnPlacementTypes.ON_GROUND,
                Heightmap.Types.MOTION_BLOCKING_NO_LEAVES,
                CavernObsidianBeetleTitanEntity::checkBeetleTitanSpawnRules,
                RegisterSpawnPlacementsEvent.Operation.REPLACE
        );
        event.register(
                reg.bioluminescentCaveAxolotl().get(),
                SpawnPlacementTypes.NO_RESTRICTIONS,
                Heightmap.Types.MOTION_BLOCKING_NO_LEAVES,
                BioluminescentCaveAxolotlEntity::checkCaveAxolotlSpawnRules,
                RegisterSpawnPlacementsEvent.Operation.REPLACE
        );
    }

    public record RegisteredMobsV7Depth(
            DeferredHolder<EntityType<?>, EntityType<AbyssalRibbonLeviathanEntity>> abyssalRibbonLeviathan,
            DeferredHolder<EntityType<?>, EntityType<CavernObsidianBeetleTitanEntity>> cavernObsidianBeetleTitan,
            DeferredHolder<EntityType<?>, EntityType<BioluminescentCaveAxolotlEntity>> bioluminescentCaveAxolotl
    ) {
        public List<DeferredHolder<EntityType<?>, ? extends EntityType<?>>> asList() {
            return List.of(abyssalRibbonLeviathan, cavernObsidianBeetleTitan, bioluminescentCaveAxolotl);
        }
    }
}
