package com.latexcraft.v3.mob.aqua.reef;

import com.latexcraft.ModIds;
import java.util.List;
import java.util.Objects;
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
 * Common-safe V3 Wave 2 registry for the 3 Bioluminescent Reef Aquatic Creatures
 * ({@code lc2-aqua-reef-life}), their spawn eggs, signature reef drop items, attributes, and
 * natural Water + Liquid Latex spawn placements:
 *
 * <ol>
 *   <li>{@code latexcraft:v3_crystal_reef_seahorse} — Peaceful crystalline leafy seahorse (12 HP)</li>
 *   <li>{@code latexcraft:v3_phosphor_nautilus} — Neutral armored spiral-shell cephalopod (20 HP)</li>
 *   <li>{@code latexcraft:v3_glowing_sea_dragon} — Neutral ornate leafy-finned sea dragon (28 HP)</li>
 * </ol>
 *
 * <p>Strictly dedicated-server safe (zero client references). Wired via
 * {@code tools/v3_fragments/lc2_aqua_reef_life.json}.
 */
public final class ModAquaReefMobsV3 {

    public static final String MOD_ID = ModIds.MOD_ID;

    // Entity IDs
    public static final String CRYSTAL_REEF_SEAHORSE_ID = CrystalReefSeahorseEntity.ENTITY_ID;
    public static final String PHOSPHOR_NAUTILUS_ID = PhosphorNautilusEntity.ENTITY_ID;
    public static final String GLOWING_SEA_DRAGON_ID = GlowingSeaDragonEntity.ENTITY_ID;

    // Spawn Egg Item IDs
    public static final String CRYSTAL_REEF_SEAHORSE_SPAWN_EGG_ID = CRYSTAL_REEF_SEAHORSE_ID + "_spawn_egg";
    public static final String PHOSPHOR_NAUTILUS_SPAWN_EGG_ID = PHOSPHOR_NAUTILUS_ID + "_spawn_egg";
    public static final String GLOWING_SEA_DRAGON_SPAWN_EGG_ID = GLOWING_SEA_DRAGON_ID + "_spawn_egg";

    // Signature Reef Drop Item IDs
    public static final String CRYSTAL_REEF_SILICONE_SHARD_ID = "v3_crystal_reef_seahorse_silicone_shard";
    public static final String PHOSPHOR_NAUTILUS_SHELL_ID = "v3_phosphor_nautilus_shell";
    public static final String GLOWING_SEA_DRAGON_AMBER_DROPLET_ID = "v3_glowing_sea_dragon_amber_droplet";

    public static final List<String> REGISTERED_ENTITY_IDS = List.of(
            CRYSTAL_REEF_SEAHORSE_ID,
            PHOSPHOR_NAUTILUS_ID,
            GLOWING_SEA_DRAGON_ID
    );

    public static final List<String> SPAWN_EGG_ITEM_IDS = List.of(
            CRYSTAL_REEF_SEAHORSE_SPAWN_EGG_ID,
            PHOSPHOR_NAUTILUS_SPAWN_EGG_ID,
            GLOWING_SEA_DRAGON_SPAWN_EGG_ID
    );

    public static final List<String> DROP_ITEM_IDS = List.of(
            CRYSTAL_REEF_SILICONE_SHARD_ID,
            PHOSPHOR_NAUTILUS_SHELL_ID,
            GLOWING_SEA_DRAGON_AMBER_DROPLET_ID
    );

    public static final List<String> ALL_ITEM_IDS = List.of(
            CRYSTAL_REEF_SILICONE_SHARD_ID,
            PHOSPHOR_NAUTILUS_SHELL_ID,
            GLOWING_SEA_DRAGON_AMBER_DROPLET_ID,
            CRYSTAL_REEF_SEAHORSE_SPAWN_EGG_ID,
            PHOSPHOR_NAUTILUS_SPAWN_EGG_ID,
            GLOWING_SEA_DRAGON_SPAWN_EGG_ID
    );

    public static final DeferredRegister.Entities ENTITY_TYPES =
            DeferredRegister.createEntities(MOD_ID);

    public static final DeferredRegister.Items ITEMS =
            DeferredRegister.createItems(MOD_ID);

    // -------------------------------------------------------------------------
    // Entity Types (3 Bioluminescent Reef Aquatic Species)
    // -------------------------------------------------------------------------
    public static final DeferredHolder<EntityType<?>, EntityType<CrystalReefSeahorseEntity>> CRYSTAL_REEF_SEAHORSE =
            ENTITY_TYPES.registerEntityType(
                    CRYSTAL_REEF_SEAHORSE_ID,
                    CrystalReefSeahorseEntity::new,
                    MobCategory.WATER_AMBIENT,
                    builder -> builder
                            .sized(0.55F, 0.95F)
                            .eyeHeight(0.72F)
                            .clientTrackingRange(8)
                            .updateInterval(3)
            );

    public static final DeferredHolder<EntityType<?>, EntityType<PhosphorNautilusEntity>> PHOSPHOR_NAUTILUS =
            ENTITY_TYPES.registerEntityType(
                    PHOSPHOR_NAUTILUS_ID,
                    PhosphorNautilusEntity::new,
                    MobCategory.WATER_CREATURE,
                    builder -> builder
                            .sized(0.85F, 0.85F)
                            .eyeHeight(0.46F)
                            .clientTrackingRange(10)
                            .updateInterval(3)
            );

    public static final DeferredHolder<EntityType<?>, EntityType<GlowingSeaDragonEntity>> GLOWING_SEA_DRAGON =
            ENTITY_TYPES.registerEntityType(
                    GLOWING_SEA_DRAGON_ID,
                    GlowingSeaDragonEntity::new,
                    MobCategory.WATER_CREATURE,
                    builder -> builder
                            .sized(0.95F, 0.85F)
                            .eyeHeight(0.52F)
                            .clientTrackingRange(10)
                            .updateInterval(2)
            );

    // -------------------------------------------------------------------------
    // Signature Reef Drop Items (3)
    // -------------------------------------------------------------------------
    public static final DeferredItem<Item> CRYSTAL_REEF_SILICONE_SHARD =
            ITEMS.registerItem(
                    CRYSTAL_REEF_SILICONE_SHARD_ID,
                    Item::new,
                    props -> props.rarity(Rarity.UNCOMMON)
            );

    public static final DeferredItem<Item> PHOSPHOR_NAUTILUS_SHELL =
            ITEMS.registerItem(
                    PHOSPHOR_NAUTILUS_SHELL_ID,
                    Item::new,
                    props -> props.rarity(Rarity.UNCOMMON)
            );

    public static final DeferredItem<Item> GLOWING_SEA_DRAGON_AMBER_DROPLET =
            ITEMS.registerItem(
                    GLOWING_SEA_DRAGON_AMBER_DROPLET_ID,
                    Item::new,
                    props -> props.rarity(Rarity.RARE)
            );

    // -------------------------------------------------------------------------
    // Spawn Eggs (3)
    // -------------------------------------------------------------------------
    public static final DeferredItem<SpawnEggItem> CRYSTAL_REEF_SEAHORSE_SPAWN_EGG =
            registerSpawnEgg(CRYSTAL_REEF_SEAHORSE_ID, CRYSTAL_REEF_SEAHORSE);

    public static final DeferredItem<SpawnEggItem> PHOSPHOR_NAUTILUS_SPAWN_EGG =
            registerSpawnEgg(PHOSPHOR_NAUTILUS_ID, PHOSPHOR_NAUTILUS);

    public static final DeferredItem<SpawnEggItem> GLOWING_SEA_DRAGON_SPAWN_EGG =
            registerSpawnEgg(GLOWING_SEA_DRAGON_ID, GLOWING_SEA_DRAGON);

    private ModAquaReefMobsV3() {}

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

    /** Forces static class initialization (safe in pure-Java unit tests without an event bus). */
    public static void init() {}

    /** Registers entities, drop items, spawn eggs, attributes, and spawn placements on mod bus. */
    public static void register(IEventBus modEventBus) {
        Objects.requireNonNull(modEventBus, "modEventBus must not be null");
        ENTITY_TYPES.register(modEventBus);
        ITEMS.register(modEventBus);
        modEventBus.addListener(ModAquaReefMobsV3::registerAttributes);
        modEventBus.addListener(ModAquaReefMobsV3::registerSpawnPlacements);
    }

    public static void registerAttributes(EntityAttributeCreationEvent event) {
        event.put(CRYSTAL_REEF_SEAHORSE.get(), CrystalReefSeahorseEntity.createAttributes().build());
        event.put(PHOSPHOR_NAUTILUS.get(), PhosphorNautilusEntity.createAttributes().build());
        event.put(GLOWING_SEA_DRAGON.get(), GlowingSeaDragonEntity.createAttributes().build());
    }

    public static void registerSpawnPlacements(RegisterSpawnPlacementsEvent event) {
        event.register(
                CRYSTAL_REEF_SEAHORSE.get(),
                SpawnPlacementTypes.NO_RESTRICTIONS,
                Heightmap.Types.MOTION_BLOCKING_NO_LEAVES,
                AquaReefFluidHelper::checkReefAquaticSpawnRules,
                RegisterSpawnPlacementsEvent.Operation.REPLACE
        );
        event.register(
                PHOSPHOR_NAUTILUS.get(),
                SpawnPlacementTypes.NO_RESTRICTIONS,
                Heightmap.Types.MOTION_BLOCKING_NO_LEAVES,
                AquaReefFluidHelper::checkReefAquaticSpawnRules,
                RegisterSpawnPlacementsEvent.Operation.REPLACE
        );
        event.register(
                GLOWING_SEA_DRAGON.get(),
                SpawnPlacementTypes.NO_RESTRICTIONS,
                Heightmap.Types.MOTION_BLOCKING_NO_LEAVES,
                AquaReefFluidHelper::checkReefAquaticSpawnRules,
                RegisterSpawnPlacementsEvent.Operation.REPLACE
        );
    }
}
