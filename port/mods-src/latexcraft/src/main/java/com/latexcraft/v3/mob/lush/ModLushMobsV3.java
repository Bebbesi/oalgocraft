package com.latexcraft.v3.mob.lush;

import com.latexcraft.ModIds;
import java.util.List;
import java.util.concurrent.atomic.AtomicBoolean;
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
 * Common-safe LatexCraft V3 registry for all **4 Dense Lush Rainforest &amp; Canopy Creatures**:
 *
 * <ol>
 *   <li>{@code latexcraft:v3_rubber_vine_lurker} — Camouflaged vine-tendril ambush hunter ({@code 30 HP})</li>
 *   <li>{@code latexcraft:v3_canopy_latex_glider} — Neutral gliding glossy membrane bat/mammal ({@code 18 HP})</li>
 *   <li>{@code latexcraft:v3_amber_sap_beetle} — Peaceful amber-shelled sap-harvesting giant beetle ({@code 20 HP})</li>
 *   <li>{@code latexcraft:v3_velvet_stalker_lynx} — Agile velvet-black feline pounce predator ({@code 34 HP})</li>
 * </ol>
 *
 * <p>Strictly dedicated-server safe (zero {@code net.minecraft.client.*} or {@code .client.}
 * references). Client renderers and model layers live exclusively inside
 * {@code com.latexcraft.v3.mob.lush.client.ModLushMobsV3Client}.
 */
public final class ModLushMobsV3 {

    public static final String MOD_ID = ModIds.MOD_ID;

    public static final String RUBBER_VINE_LURKER_ID = RubberVineLurkerEntity.ENTITY_ID;
    public static final String CANOPY_LATEX_GLIDER_ID = CanopyLatexGliderEntity.ENTITY_ID;
    public static final String AMBER_SAP_BEETLE_ID = AmberSapBeetleEntity.ENTITY_ID;
    public static final String VELVET_STALKER_LYNX_ID = VelvetStalkerLynxEntity.ENTITY_ID;

    public static final String RUBBER_VINE_LURKER_SPAWN_EGG_ID = RUBBER_VINE_LURKER_ID + "_spawn_egg";
    public static final String CANOPY_LATEX_GLIDER_SPAWN_EGG_ID = CANOPY_LATEX_GLIDER_ID + "_spawn_egg";
    public static final String AMBER_SAP_BEETLE_SPAWN_EGG_ID = AMBER_SAP_BEETLE_ID + "_spawn_egg";
    public static final String VELVET_STALKER_LYNX_SPAWN_EGG_ID = VELVET_STALKER_LYNX_ID + "_spawn_egg";

    public static final List<String> REGISTERED_ENTITY_IDS = List.of(
            RUBBER_VINE_LURKER_ID,
            CANOPY_LATEX_GLIDER_ID,
            AMBER_SAP_BEETLE_ID,
            VELVET_STALKER_LYNX_ID
    );

    public static final List<String> REGISTERED_SPAWN_EGG_IDS = List.of(
            RUBBER_VINE_LURKER_SPAWN_EGG_ID,
            CANOPY_LATEX_GLIDER_SPAWN_EGG_ID,
            AMBER_SAP_BEETLE_SPAWN_EGG_ID,
            VELVET_STALKER_LYNX_SPAWN_EGG_ID
    );

    public static final DeferredRegister.Entities ENTITY_TYPES =
            DeferredRegister.createEntities(MOD_ID);

    public static final DeferredRegister.Items ITEMS =
            DeferredRegister.createItems(MOD_ID);

    // -------------------------------------------------------------------------
    // 4 Dense Lush Rainforest & Canopy Entity Types
    // -------------------------------------------------------------------------

    public static final DeferredHolder<EntityType<?>, EntityType<RubberVineLurkerEntity>> RUBBER_VINE_LURKER =
            ENTITY_TYPES.registerEntityType(
                    RUBBER_VINE_LURKER_ID,
                    RubberVineLurkerEntity::new,
                    MobCategory.MONSTER,
                    builder -> builder
                            .sized(0.85F, 1.75F)
                            .eyeHeight(1.38F)
                            .clientTrackingRange(10)
                            .updateInterval(2)
            );

    public static final DeferredHolder<EntityType<?>, EntityType<CanopyLatexGliderEntity>> CANOPY_LATEX_GLIDER =
            ENTITY_TYPES.registerEntityType(
                    CANOPY_LATEX_GLIDER_ID,
                    CanopyLatexGliderEntity::new,
                    MobCategory.CREATURE,
                    builder -> builder
                            .sized(0.85F, 0.55F)
                            .eyeHeight(0.32F)
                            .clientTrackingRange(12)
                            .updateInterval(2)
            );

    public static final DeferredHolder<EntityType<?>, EntityType<AmberSapBeetleEntity>> AMBER_SAP_BEETLE =
            ENTITY_TYPES.registerEntityType(
                    AMBER_SAP_BEETLE_ID,
                    AmberSapBeetleEntity::new,
                    MobCategory.CREATURE,
                    builder -> builder
                            .sized(0.90F, 0.65F)
                            .eyeHeight(0.36F)
                            .clientTrackingRange(10)
                            .updateInterval(2)
            );

    public static final DeferredHolder<EntityType<?>, EntityType<VelvetStalkerLynxEntity>> VELVET_STALKER_LYNX =
            ENTITY_TYPES.registerEntityType(
                    VELVET_STALKER_LYNX_ID,
                    VelvetStalkerLynxEntity::new,
                    MobCategory.MONSTER,
                    builder -> builder
                            .sized(0.95F, 0.90F)
                            .eyeHeight(0.72F)
                            .clientTrackingRange(10)
                            .updateInterval(2)
            );

    // -------------------------------------------------------------------------
    // 4 Matching Spawn Eggs
    // -------------------------------------------------------------------------

    public static final DeferredItem<SpawnEggItem> RUBBER_VINE_LURKER_SPAWN_EGG =
            registerSpawnEgg(RUBBER_VINE_LURKER_SPAWN_EGG_ID, RUBBER_VINE_LURKER);

    public static final DeferredItem<SpawnEggItem> CANOPY_LATEX_GLIDER_SPAWN_EGG =
            registerSpawnEgg(CANOPY_LATEX_GLIDER_SPAWN_EGG_ID, CANOPY_LATEX_GLIDER);

    public static final DeferredItem<SpawnEggItem> AMBER_SAP_BEETLE_SPAWN_EGG =
            registerSpawnEgg(AMBER_SAP_BEETLE_SPAWN_EGG_ID, AMBER_SAP_BEETLE);

    public static final DeferredItem<SpawnEggItem> VELVET_STALKER_LYNX_SPAWN_EGG =
            registerSpawnEgg(VELVET_STALKER_LYNX_SPAWN_EGG_ID, VELVET_STALKER_LYNX);

    private static final AtomicBoolean REGISTERED = new AtomicBoolean(false);

    private ModLushMobsV3() {}

    private static <T extends Mob> DeferredItem<SpawnEggItem> registerSpawnEgg(
            String spawnEggId,
            DeferredHolder<EntityType<?>, EntityType<T>> holder
    ) {
        return ITEMS.registerItem(
                spawnEggId,
                SpawnEggItem::new,
                props -> props.spawns(holder.get())
        );
    }

    /** Registers default attributes for all 4 lush rainforest creatures. */
    public static void registerAttributes(EntityAttributeCreationEvent event) {
        event.put(RUBBER_VINE_LURKER.get(), RubberVineLurkerEntity.createAttributes().build());
        event.put(CANOPY_LATEX_GLIDER.get(), CanopyLatexGliderEntity.createAttributes().build());
        event.put(AMBER_SAP_BEETLE.get(), AmberSapBeetleEntity.createAttributes().build());
        event.put(VELVET_STALKER_LYNX.get(), VelvetStalkerLynxEntity.createAttributes().build());
    }

    /** Registers natural spawn placements for all 4 lush rainforest creatures. */
    public static void registerSpawnPlacements(RegisterSpawnPlacementsEvent event) {
        event.register(
                RUBBER_VINE_LURKER.get(),
                SpawnPlacementTypes.ON_GROUND,
                Heightmap.Types.MOTION_BLOCKING_NO_LEAVES,
                RubberVineLurkerEntity::checkLurkerSpawnRules,
                RegisterSpawnPlacementsEvent.Operation.REPLACE
        );
        event.register(
                CANOPY_LATEX_GLIDER.get(),
                SpawnPlacementTypes.NO_RESTRICTIONS,
                Heightmap.Types.MOTION_BLOCKING_NO_LEAVES,
                CanopyLatexGliderEntity::checkGliderSpawnRules,
                RegisterSpawnPlacementsEvent.Operation.REPLACE
        );
        event.register(
                AMBER_SAP_BEETLE.get(),
                SpawnPlacementTypes.ON_GROUND,
                Heightmap.Types.MOTION_BLOCKING_NO_LEAVES,
                AmberSapBeetleEntity::checkBeetleSpawnRules,
                RegisterSpawnPlacementsEvent.Operation.REPLACE
        );
        event.register(
                VELVET_STALKER_LYNX.get(),
                SpawnPlacementTypes.ON_GROUND,
                Heightmap.Types.MOTION_BLOCKING_NO_LEAVES,
                VelvetStalkerLynxEntity::checkLynxSpawnRules,
                RegisterSpawnPlacementsEvent.Operation.REPLACE
        );
    }

    /**
     * Idempotently attaches lush entity types, spawn eggs, attribute creation, and spawn placement
     * listeners to {@code modEventBus}. Safely no-ops on {@code null} for pure-Java tests.
     */
    public static void register(IEventBus modEventBus) {
        if (modEventBus == null || !REGISTERED.compareAndSet(false, true)) {
            return;
        }
        ENTITY_TYPES.register(modEventBus);
        ITEMS.register(modEventBus);
        modEventBus.addListener(ModLushMobsV3::registerAttributes);
        modEventBus.addListener(ModLushMobsV3::registerSpawnPlacements);
    }

    /** Triggers deterministic static holder initialization. */
    public static void init() {}
}
