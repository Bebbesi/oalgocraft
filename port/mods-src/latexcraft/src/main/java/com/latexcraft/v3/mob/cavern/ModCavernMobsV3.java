package com.latexcraft.v3.mob.cavern;

import java.util.concurrent.atomic.AtomicBoolean;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.SectionPos;
import net.minecraft.core.registries.Registries;
import net.minecraft.sounds.SoundEvent;
import net.minecraft.tags.FluidTags;
import net.minecraft.util.RandomSource;
import net.minecraft.world.Difficulty;
import net.minecraft.world.entity.EntitySpawnReason;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.Mob;
import net.minecraft.world.entity.MobCategory;
import net.minecraft.world.entity.SpawnPlacementTypes;
import net.minecraft.world.item.SpawnEggItem;
import net.minecraft.world.level.LightLayer;
import net.minecraft.world.level.ServerLevelAccessor;
import net.minecraft.world.level.levelgen.Heightmap;
import net.minecraft.world.level.material.FluidState;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.event.entity.EntityAttributeCreationEvent;
import net.neoforged.neoforge.event.entity.RegisterSpawnPlacementsEvent;
import net.neoforged.neoforge.registries.DeferredHolder;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;

/**
 * Self-contained common-safe V3 registry module for the 3 Deep Subterranean Cavern Horrors:
 *
 * <ol>
 *   <li>{@code latexcraft:v3_cavern_echo_stalker} — Lanky bioluminescent-ribbed blind acoustic
 *       hunter triggered by movement ({@code 42 HP}, lunging slash).</li>
 *   <li>{@code latexcraft:v3_goo_mimic_chest} — Disguised glossy black-steel vault mimic unfolding
 *       into a toothy goo-maw ({@code 46 HP}, generous mineral/relic loot).</li>
 *   <li>{@code latexcraft:v3_subterranean_drill_worm} — Segmented armored vulcanized-rock burrower
 *       with spinning chrome drill-head ({@code 58 HP}, fire-immune, {@code spawn_costs}, drops
 *       abyssal latexite &amp; vulcanite).</li>
 * </ol>
 *
 * <p>100% dedicated-server safe (zero {@code net.minecraft.client.*} references). Wired via
 * {@code tools/v3_fragments/lc2_mob_cavern.json} into {@code ModV3Bootstrap}.
 */
public final class ModCavernMobsV3 {

    private static final AtomicBoolean REGISTERED = new AtomicBoolean(false);

    private static final ThreadLocal<BlockPos.MutableBlockPos> SPAWN_CHECK_POS =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    public static final DeferredRegister.Entities ENTITY_TYPES =
            DeferredRegister.createEntities(CavernMobsIdsV3.MOD_ID);

    public static final DeferredRegister.Items ITEMS =
            DeferredRegister.createItems(CavernMobsIdsV3.MOD_ID);

    public static final DeferredRegister<SoundEvent> SOUNDS =
            DeferredRegister.create(Registries.SOUND_EVENT, CavernMobsIdsV3.MOD_ID);

    // --- Entity Types (3 Deep Subterranean Cavern Horrors) ---

    public static final DeferredHolder<EntityType<?>, EntityType<CavernEchoStalkerEntity>> CAVERN_ECHO_STALKER =
            ENTITY_TYPES.registerEntityType(
                    CavernMobsIdsV3.CAVERN_ECHO_STALKER,
                    CavernEchoStalkerEntity::new,
                    MobCategory.MONSTER,
                    builder -> builder
                            .sized(0.85F, 2.35F)
                            .eyeHeight(1.98F)
                            .clientTrackingRange(12)
                            .updateInterval(2)
            );

    public static final DeferredHolder<EntityType<?>, EntityType<GooMimicChestEntity>> GOO_MIMIC_CHEST =
            ENTITY_TYPES.registerEntityType(
                    CavernMobsIdsV3.GOO_MIMIC_CHEST,
                    GooMimicChestEntity::new,
                    MobCategory.MONSTER,
                    builder -> builder
                            .sized(0.92F, 0.96F)
                            .eyeHeight(0.68F)
                            .clientTrackingRange(10)
                            .updateInterval(2)
            );

    public static final DeferredHolder<EntityType<?>, EntityType<SubterraneanDrillWormEntity>> SUBTERRANEAN_DRILL_WORM =
            ENTITY_TYPES.registerEntityType(
                    CavernMobsIdsV3.SUBTERRANEAN_DRILL_WORM,
                    SubterraneanDrillWormEntity::new,
                    MobCategory.MONSTER,
                    builder -> builder
                            .sized(1.30F, 1.05F)
                            .eyeHeight(0.64F)
                            .fireImmune()
                            .clientTrackingRange(12)
                            .updateInterval(2)
            );

    // --- Spawn Eggs (3) ---

    public static final DeferredItem<SpawnEggItem> CAVERN_ECHO_STALKER_SPAWN_EGG =
            ITEMS.registerItem(
                    CavernMobsIdsV3.CAVERN_ECHO_STALKER_SPAWN_EGG,
                    SpawnEggItem::new,
                    props -> props.spawns(CAVERN_ECHO_STALKER.get())
            );

    public static final DeferredItem<SpawnEggItem> GOO_MIMIC_CHEST_SPAWN_EGG =
            ITEMS.registerItem(
                    CavernMobsIdsV3.GOO_MIMIC_CHEST_SPAWN_EGG,
                    SpawnEggItem::new,
                    props -> props.spawns(GOO_MIMIC_CHEST.get())
            );

    public static final DeferredItem<SpawnEggItem> SUBTERRANEAN_DRILL_WORM_SPAWN_EGG =
            ITEMS.registerItem(
                    CavernMobsIdsV3.SUBTERRANEAN_DRILL_WORM_SPAWN_EGG,
                    SpawnEggItem::new,
                    props -> props.spawns(SUBTERRANEAN_DRILL_WORM.get())
            );

    // --- Calibrated Cavern Horror Sound Events (12) ---

    public static final DeferredHolder<SoundEvent, SoundEvent> SOUND_ECHO_STALKER_IDLE =
            registerSound(CavernMobsIdsV3.SOUND_ECHO_STALKER_IDLE);
    public static final DeferredHolder<SoundEvent, SoundEvent> SOUND_ECHO_STALKER_LUNGE =
            registerSound(CavernMobsIdsV3.SOUND_ECHO_STALKER_LUNGE);
    public static final DeferredHolder<SoundEvent, SoundEvent> SOUND_ECHO_STALKER_HURT =
            registerSound(CavernMobsIdsV3.SOUND_ECHO_STALKER_HURT);
    public static final DeferredHolder<SoundEvent, SoundEvent> SOUND_ECHO_STALKER_DEATH =
            registerSound(CavernMobsIdsV3.SOUND_ECHO_STALKER_DEATH);

    public static final DeferredHolder<SoundEvent, SoundEvent> SOUND_MIMIC_CHEST_IDLE =
            registerSound(CavernMobsIdsV3.SOUND_MIMIC_CHEST_IDLE);
    public static final DeferredHolder<SoundEvent, SoundEvent> SOUND_MIMIC_CHEST_UNFOLD =
            registerSound(CavernMobsIdsV3.SOUND_MIMIC_CHEST_UNFOLD);
    public static final DeferredHolder<SoundEvent, SoundEvent> SOUND_MIMIC_CHEST_HURT =
            registerSound(CavernMobsIdsV3.SOUND_MIMIC_CHEST_HURT);
    public static final DeferredHolder<SoundEvent, SoundEvent> SOUND_MIMIC_CHEST_DEATH =
            registerSound(CavernMobsIdsV3.SOUND_MIMIC_CHEST_DEATH);

    public static final DeferredHolder<SoundEvent, SoundEvent> SOUND_DRILL_WORM_IDLE =
            registerSound(CavernMobsIdsV3.SOUND_DRILL_WORM_IDLE);
    public static final DeferredHolder<SoundEvent, SoundEvent> SOUND_DRILL_WORM_DRILL =
            registerSound(CavernMobsIdsV3.SOUND_DRILL_WORM_DRILL);
    public static final DeferredHolder<SoundEvent, SoundEvent> SOUND_DRILL_WORM_HURT =
            registerSound(CavernMobsIdsV3.SOUND_DRILL_WORM_HURT);
    public static final DeferredHolder<SoundEvent, SoundEvent> SOUND_DRILL_WORM_DEATH =
            registerSound(CavernMobsIdsV3.SOUND_DRILL_WORM_DEATH);

    private ModCavernMobsV3() {}

    private static DeferredHolder<SoundEvent, SoundEvent> registerSound(String soundId) {
        return SOUNDS.register(soundId, () -> SoundEvent.createVariableRangeEvent(CavernMobsIdsV3.id(soundId)));
    }

    /**
     * Idempotently attaches entities, spawn eggs, sound events, attributes, and deep-cavern spawn
     * placements to the NeoForge mod event bus. Null-safe no-op for unit tests.
     */
    public static void register(IEventBus modEventBus) {
        if (modEventBus == null || !REGISTERED.compareAndSet(false, true)) {
            return;
        }
        ENTITY_TYPES.register(modEventBus);
        ITEMS.register(modEventBus);
        SOUNDS.register(modEventBus);
        modEventBus.addListener(ModCavernMobsV3::registerAttributes);
        modEventBus.addListener(ModCavernMobsV3::registerSpawnPlacements);
    }

    /** Registers calibrated combat attributes for all 3 deep cavern horrors. */
    public static void registerAttributes(EntityAttributeCreationEvent event) {
        event.put(CAVERN_ECHO_STALKER.get(), CavernEchoStalkerEntity.createAttributes().build());
        event.put(GOO_MIMIC_CHEST.get(), GooMimicChestEntity.createAttributes().build());
        event.put(SUBTERRANEAN_DRILL_WORM.get(), SubterraneanDrillWormEntity.createAttributes().build());
    }

    /** Registers strict subterranean spawn placements for all 3 deep cavern horrors. */
    public static void registerSpawnPlacements(RegisterSpawnPlacementsEvent event) {
        event.register(
                CAVERN_ECHO_STALKER.get(),
                SpawnPlacementTypes.ON_GROUND,
                Heightmap.Types.MOTION_BLOCKING_NO_LEAVES,
                CavernEchoStalkerEntity::checkEchoStalkerSpawnRules,
                RegisterSpawnPlacementsEvent.Operation.REPLACE
        );
        event.register(
                GOO_MIMIC_CHEST.get(),
                SpawnPlacementTypes.ON_GROUND,
                Heightmap.Types.MOTION_BLOCKING_NO_LEAVES,
                GooMimicChestEntity::checkMimicChestSpawnRules,
                RegisterSpawnPlacementsEvent.Operation.REPLACE
        );
        event.register(
                SUBTERRANEAN_DRILL_WORM.get(),
                SpawnPlacementTypes.ON_GROUND,
                Heightmap.Types.MOTION_BLOCKING_NO_LEAVES,
                SubterraneanDrillWormEntity::checkDrillWormSpawnRules,
                RegisterSpawnPlacementsEvent.Operation.REPLACE
        );
    }

    /**
     * Shared zero-GC subterranean spawn predicate enforcing:
     * <ul>
     *   <li>Early {@link Difficulty#PEACEFUL} and null-argument rejection.</li>
     *   <li>Build-height, WorldBorder, and loaded-chunk safety (zero chunk-load stalls).</li>
     *   <li>Deep cavern altitude band ({@code -58 <= Y <= 48}), zero sky visibility, and low block
     *       light ({@code <= 10}) for natural/chunk spawns (spawners &amp; underground dungeons
     *       still require non-peaceful + valid clearance).</li>
     *   <li>Non-lava, non-suffocating clearance and sturdy floor beneath.</li>
     * </ul>
     */
    public static boolean checkDeepCavernSpawnRules(
            EntityType<? extends Mob> entityType,
            ServerLevelAccessor level,
            EntitySpawnReason spawnReason,
            BlockPos pos,
            RandomSource random,
            int requiredVerticalClearance
    ) {
        if (entityType == null || level == null || pos == null || random == null
                || level.getDifficulty() == Difficulty.PEACEFUL) {
            return false;
        }
        if (level.isOutsideBuildHeight(pos)
                || !level.getWorldBorder().isWithinBounds(pos)
                || !level.hasChunk(
                        SectionPos.blockToSectionCoord(pos.getX()),
                        SectionPos.blockToSectionCoord(pos.getZ()))) {
            return false;
        }

        boolean relaxedDungeonSpawn = spawnReason != null
                && (EntitySpawnReason.isSpawner(spawnReason)
                        || spawnReason == EntitySpawnReason.STRUCTURE
                        || EntitySpawnReason.ignoresLightRequirements(spawnReason));

        if (!relaxedDungeonSpawn) {
            int y = pos.getY();
            if (y < CavernMobsIdsV3.MIN_CAVERN_SPAWN_Y || y > CavernMobsIdsV3.MAX_CAVERN_SPAWN_Y) {
                return false;
            }
            if (level.canSeeSky(pos)) {
                return false;
            }
            if (level.getBrightness(LightLayer.BLOCK, pos) > CavernMobsIdsV3.MAX_CAVERN_BLOCK_LIGHT) {
                return false;
            }
        }

        BlockPos.MutableBlockPos probe = SPAWN_CHECK_POS.get();
        int clearance = Math.max(1, requiredVerticalClearance);
        for (int dy = 0; dy < clearance; dy++) {
            probe.set(pos.getX(), pos.getY() + dy, pos.getZ());
            if (level.isOutsideBuildHeight(probe)) {
                return false;
            }
            FluidState fluid = level.getFluidState(probe);
            if (!fluid.isEmpty() && fluid.is(FluidTags.LAVA)) {
                return false;
            }
            if (!level.getBlockState(probe).getCollisionShape(level, probe).isEmpty()) {
                return false;
            }
        }

        probe.set(pos.getX(), pos.getY() - 1, pos.getZ());
        if (level.isOutsideBuildHeight(probe)) {
            return false;
        }
        if (!level.getBlockState(probe).isFaceSturdy(level, probe, Direction.UP)) {
            return false;
        }

        return Mob.checkMobSpawnRules(entityType, level, spawnReason, pos, random);
    }
}
