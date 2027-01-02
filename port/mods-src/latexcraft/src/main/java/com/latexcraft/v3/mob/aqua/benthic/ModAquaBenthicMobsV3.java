package com.latexcraft.v3.mob.aqua.benthic;

import com.latexcraft.ModIds;
import java.util.List;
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
 * Common-safe V3 entity, drop item, spawn egg, attribute, and spawn-placement registry for the
 * 3 Bioluminescent Benthic / Deep-Trench &amp; Thermal-Vent Aquatic Creatures:
 *
 * <ol>
 *   <li>{@code latexcraft:v3_trench_lantern_squid} — Jet-propulsion deep-trench squid with lantern
 *       photophores along 8 tentacles ({@code 22 HP})</li>
 *   <li>{@code latexcraft:v3_rubber_shell_crab} — Amphibious glossy-shelled seabed &amp; shore crab
 *       with glowing pincer tips ({@code 24 HP}, neutral)</li>
 *   <li>{@code latexcraft:v3_thermal_vent_pup} — Fire &amp; molten-latex immune hydrothermal chimney
 *       crustacean-amphibian with glowing amber vents ({@code 26 HP}, neutral)</li>
 * </ol>
 *
 * <p>Strictly dedicated-server safe (zero client-only references). Client models, renderers, and
 * emissive layers live exclusively in the sibling client subpackage.
 */
public final class ModAquaBenthicMobsV3 {

    public static final String TRENCH_LANTERN_SQUID_ID = TrenchLanternSquidEntity.ENTITY_ID;
    public static final String RUBBER_SHELL_CRAB_ID = RubberShellCrabEntity.ENTITY_ID;
    public static final String THERMAL_VENT_PUP_ID = ThermalVentPupEntity.ENTITY_ID;

    public static final String TRENCH_LANTERN_SQUID_INK_SAC_ID = "v3_trench_lantern_squid_ink_sac";
    public static final String RUBBER_SHELL_CRAB_CARAPACE_ID = "v3_rubber_shell_crab_carapace";

    public static final String TRENCH_LANTERN_SQUID_SPAWN_EGG_ID = TRENCH_LANTERN_SQUID_ID + "_spawn_egg";
    public static final String RUBBER_SHELL_CRAB_SPAWN_EGG_ID = RUBBER_SHELL_CRAB_ID + "_spawn_egg";
    public static final String THERMAL_VENT_PUP_SPAWN_EGG_ID = THERMAL_VENT_PUP_ID + "_spawn_egg";

    public static final List<String> ALL_ENTITY_IDS = List.of(
            TRENCH_LANTERN_SQUID_ID,
            RUBBER_SHELL_CRAB_ID,
            THERMAL_VENT_PUP_ID
    );

    public static final List<String> ALL_DROP_ITEM_IDS = List.of(
            TRENCH_LANTERN_SQUID_INK_SAC_ID,
            RUBBER_SHELL_CRAB_CARAPACE_ID
    );

    public static final List<String> ALL_SPAWN_EGG_IDS = List.of(
            TRENCH_LANTERN_SQUID_SPAWN_EGG_ID,
            RUBBER_SHELL_CRAB_SPAWN_EGG_ID,
            THERMAL_VENT_PUP_SPAWN_EGG_ID
    );

    public static final List<String> ALL_ITEM_IDS = List.of(
            TRENCH_LANTERN_SQUID_INK_SAC_ID,
            RUBBER_SHELL_CRAB_CARAPACE_ID,
            TRENCH_LANTERN_SQUID_SPAWN_EGG_ID,
            RUBBER_SHELL_CRAB_SPAWN_EGG_ID,
            THERMAL_VENT_PUP_SPAWN_EGG_ID
    );

    public static final DeferredRegister.Entities ENTITY_TYPES =
            DeferredRegister.createEntities(ModIds.MOD_ID);

    public static final DeferredRegister.Items ITEMS =
            DeferredRegister.createItems(ModIds.MOD_ID);

    // -------------------------------------------------------------------------
    // 3 Benthic Entity Types
    // -------------------------------------------------------------------------

    public static final DeferredHolder<EntityType<?>, EntityType<TrenchLanternSquidEntity>> TRENCH_LANTERN_SQUID =
            ENTITY_TYPES.registerEntityType(
                    TRENCH_LANTERN_SQUID_ID,
                    TrenchLanternSquidEntity::new,
                    MobCategory.WATER_CREATURE,
                    builder -> builder
                            .sized(0.85F, 0.90F)
                            .eyeHeight(0.45F)
                            .clientTrackingRange(10)
                            .updateInterval(2)
            );

    public static final DeferredHolder<EntityType<?>, EntityType<RubberShellCrabEntity>> RUBBER_SHELL_CRAB =
            ENTITY_TYPES.registerEntityType(
                    RUBBER_SHELL_CRAB_ID,
                    RubberShellCrabEntity::new,
                    MobCategory.WATER_CREATURE,
                    builder -> builder
                            .sized(0.92F, 0.62F)
                            .eyeHeight(0.36F)
                            .clientTrackingRange(10)
                            .updateInterval(2)
            );

    public static final DeferredHolder<EntityType<?>, EntityType<ThermalVentPupEntity>> THERMAL_VENT_PUP =
            ENTITY_TYPES.registerEntityType(
                    THERMAL_VENT_PUP_ID,
                    ThermalVentPupEntity::new,
                    MobCategory.WATER_CREATURE,
                    builder -> builder
                            .sized(0.85F, 0.60F)
                            .eyeHeight(0.34F)
                            .fireImmune()
                            .clientTrackingRange(10)
                            .updateInterval(2)
            );

    // -------------------------------------------------------------------------
    // 2 Dedicated Benthic Drop Items (Thermal Vent Pup drops vulcanite_crystal)
    // -------------------------------------------------------------------------

    public static final DeferredItem<Item> TRENCH_LANTERN_SQUID_INK_SAC =
            ITEMS.registerItem(
                    TRENCH_LANTERN_SQUID_INK_SAC_ID,
                    Item::new,
                    props -> props.rarity(Rarity.UNCOMMON).stacksTo(64)
            );

    public static final DeferredItem<Item> RUBBER_SHELL_CRAB_CARAPACE =
            ITEMS.registerItem(
                    RUBBER_SHELL_CRAB_CARAPACE_ID,
                    Item::new,
                    props -> props.rarity(Rarity.UNCOMMON).stacksTo(64)
            );

    // -------------------------------------------------------------------------
    // 3 Spawn Eggs
    // -------------------------------------------------------------------------

    public static final DeferredItem<SpawnEggItem> TRENCH_LANTERN_SQUID_SPAWN_EGG =
            registerSpawnEgg(TRENCH_LANTERN_SQUID_ID, TRENCH_LANTERN_SQUID);

    public static final DeferredItem<SpawnEggItem> RUBBER_SHELL_CRAB_SPAWN_EGG =
            registerSpawnEgg(RUBBER_SHELL_CRAB_ID, RUBBER_SHELL_CRAB);

    public static final DeferredItem<SpawnEggItem> THERMAL_VENT_PUP_SPAWN_EGG =
            registerSpawnEgg(THERMAL_VENT_PUP_ID, THERMAL_VENT_PUP);

    private ModAquaBenthicMobsV3() {}

    private static <T extends Mob> DeferredItem<SpawnEggItem> registerSpawnEgg(
            String entityId,
            DeferredHolder<EntityType<?>, EntityType<T>> holder
    ) {
        return ITEMS.registerItem(
                entityId + "_spawn_egg",
                SpawnEggItem::new,
                props -> props.spawns(holder.get())
        );
    }

    public static void registerAttributes(EntityAttributeCreationEvent event) {
        event.put(TRENCH_LANTERN_SQUID.get(), TrenchLanternSquidEntity.createAttributes().build());
        event.put(RUBBER_SHELL_CRAB.get(), RubberShellCrabEntity.createAttributes().build());
        event.put(THERMAL_VENT_PUP.get(), ThermalVentPupEntity.createAttributes().build());
    }

    public static void registerSpawnPlacements(RegisterSpawnPlacementsEvent event) {
        // Use NO_RESTRICTIONS so water, liquid latex, liquid goo, and seabed/shore blocks are
        // evaluated by each species' dedicated fluid & substrate spawn predicate.
        event.register(
                TRENCH_LANTERN_SQUID.get(),
                SpawnPlacementTypes.NO_RESTRICTIONS,
                Heightmap.Types.MOTION_BLOCKING_NO_LEAVES,
                TrenchLanternSquidEntity::checkTrenchSquidSpawnRules,
                RegisterSpawnPlacementsEvent.Operation.REPLACE
        );
        event.register(
                RUBBER_SHELL_CRAB.get(),
                SpawnPlacementTypes.NO_RESTRICTIONS,
                Heightmap.Types.MOTION_BLOCKING_NO_LEAVES,
                RubberShellCrabEntity::checkRubberCrabSpawnRules,
                RegisterSpawnPlacementsEvent.Operation.REPLACE
        );
        event.register(
                THERMAL_VENT_PUP.get(),
                SpawnPlacementTypes.NO_RESTRICTIONS,
                Heightmap.Types.MOTION_BLOCKING_NO_LEAVES,
                ThermalVentPupEntity::checkThermalVentPupSpawnRules,
                RegisterSpawnPlacementsEvent.Operation.REPLACE
        );
    }

    /** Attaches benthic entity/item registries and mod-bus listeners via {@code ModV3Bootstrap}. */
    public static void register(IEventBus modEventBus) {
        ENTITY_TYPES.register(modEventBus);
        ITEMS.register(modEventBus);
        modEventBus.addListener(ModAquaBenthicMobsV3::registerAttributes);
        modEventBus.addListener(ModAquaBenthicMobsV3::registerSpawnPlacements);
    }

    /** Triggers class initialization for static registry inspection tests. */
    public static void init() {}
}
