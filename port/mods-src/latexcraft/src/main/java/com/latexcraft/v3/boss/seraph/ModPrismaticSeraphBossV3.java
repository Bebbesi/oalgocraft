package com.latexcraft.v3.boss.seraph;

import java.util.concurrent.atomic.AtomicBoolean;
import net.minecraft.core.registries.Registries;
import net.minecraft.sounds.SoundEvent;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.MobCategory;
import net.minecraft.world.item.BlockItem;
import net.minecraft.world.item.Rarity;
import net.minecraft.world.item.SpawnEggItem;
import net.minecraft.world.level.block.sounds.BlockSoundSets;
import net.minecraft.world.level.material.MapColor;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.event.entity.EntityAttributeCreationEvent;
import net.neoforged.neoforge.registries.DeferredBlock;
import net.neoforged.neoforge.registries.DeferredHolder;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;

/**
 * Self-contained common V3 registry module for Giant Boss #5:
 * <b>Prismatic Resin Seraph</b> ({@code latexcraft:v3_prismatic_seraph}), its crystalline shard
 * projectile ({@code latexcraft:v3_seraph_shard}), the Prismatic Spire Sanctum summon altar
 * ({@code latexcraft:v3_seraph_summon_altar}), its boss core crown drop
 * ({@code latexcraft:v3_seraph_prism_crown}), spawn egg, and calibrated boss sounds.
 *
 * <p>Strictly dedicated-server safe (zero client-only imports) and registers ZERO natural biome
 * spawn placements (Sanctum Altar / Spawn Egg exclusive).
 */
public final class ModPrismaticSeraphBossV3 {

    private static final AtomicBoolean REGISTERED = new AtomicBoolean(false);

    public static final DeferredRegister.Entities ENTITY_TYPES =
            DeferredRegister.createEntities(PrismaticSeraphIds.MOD_ID);
    public static final DeferredRegister.Blocks BLOCKS =
            DeferredRegister.createBlocks(PrismaticSeraphIds.MOD_ID);
    public static final DeferredRegister.Items ITEMS =
            DeferredRegister.createItems(PrismaticSeraphIds.MOD_ID);
    public static final DeferredRegister<SoundEvent> SOUNDS =
            DeferredRegister.create(Registries.SOUND_EVENT, PrismaticSeraphIds.MOD_ID);

    // -------------------------------------------------------------------------
    // Boss #5 Entity & Prismatic Shard Projectile (ZERO natural biome spawns!)
    // -------------------------------------------------------------------------

    public static final DeferredHolder<EntityType<?>, EntityType<PrismaticSeraphEntity>> PRISMATIC_SERAPH =
            ENTITY_TYPES.registerEntityType(
                    PrismaticSeraphIds.ENTITY_ID,
                    PrismaticSeraphEntity::new,
                    MobCategory.MONSTER,
                    builder -> builder
                            .sized(PrismaticSeraphMath.HITBOX_WIDTH, PrismaticSeraphMath.HITBOX_HEIGHT)
                            .eyeHeight(PrismaticSeraphMath.EYE_HEIGHT)
                            .fireImmune()
                            .clientTrackingRange(16)
                            .updateInterval(2)
            );

    public static final DeferredHolder<EntityType<?>, EntityType<PrismaticShardProjectile>> PRISMATIC_SHARD =
            ENTITY_TYPES.registerEntityType(
                    PrismaticSeraphIds.SHARD_ENTITY_ID,
                    PrismaticShardProjectile::new,
                    MobCategory.MISC,
                    builder -> builder
                            .sized(0.42F, 0.42F)
                            .clientTrackingRange(8)
                            .updateInterval(4)
            );

    // -------------------------------------------------------------------------
    // Summon Prism Altar Block + BlockItem, Boss Core Drop & Spawn Egg
    // -------------------------------------------------------------------------

    public static final DeferredBlock<SeraphSummonAltarBlock> SERAPH_SUMMON_ALTAR_BLOCK =
            BLOCKS.registerBlock(
                    PrismaticSeraphIds.SUMMON_ALTAR_ID,
                    SeraphSummonAltarBlock::new,
                    props -> props
                            .mapColor(MapColor.COLOR_PURPLE)
                            .sound(BlockSoundSets.AMETHYST_CLUSTER)
                            .strength(6.0F, 1_200.0F)
                            .requiresCorrectToolForDrops()
                            .noOcclusion()
                            .lightLevel(state -> SeraphSummonAltarBlock.LIGHT_LEVEL)
                            .isRedstoneConductor((s, lvl, p) -> false)
                            .isSuffocating((s, lvl, p) -> false)
                            .isViewBlocking((s, lvl, p, aabb) -> false)
            );

    public static final DeferredItem<BlockItem> SERAPH_SUMMON_ALTAR_ITEM =
            ITEMS.registerSimpleBlockItem(
                    SERAPH_SUMMON_ALTAR_BLOCK,
                    props -> props.rarity(Rarity.EPIC).fireResistant()
            );

    public static final DeferredItem<SeraphPrismCrownItem> SERAPH_PRISM_CROWN =
            ITEMS.registerItem(
                    PrismaticSeraphIds.PRISM_CROWN_ID,
                    SeraphPrismCrownItem::new,
                    SeraphPrismCrownItem::applyProperties
            );

    public static final DeferredItem<SpawnEggItem> PRISMATIC_SERAPH_SPAWN_EGG =
            ITEMS.registerItem(
                    PrismaticSeraphIds.SPAWN_EGG_ID,
                    SpawnEggItem::new,
                    props -> props.spawns(PRISMATIC_SERAPH.get())
            );

    // -------------------------------------------------------------------------
    // Calibrated Boss #5 SoundEvents (all 44.1 kHz mono OGG Vorbis)
    // -------------------------------------------------------------------------

    public static final DeferredHolder<SoundEvent, SoundEvent> SOUND_IDLE =
            registerSound(PrismaticSeraphIds.SOUND_IDLE);
    public static final DeferredHolder<SoundEvent, SoundEvent> SOUND_WING_SURGE =
            registerSound(PrismaticSeraphIds.SOUND_WING_SURGE);
    public static final DeferredHolder<SoundEvent, SoundEvent> SOUND_SHARD_BARRAGE =
            registerSound(PrismaticSeraphIds.SOUND_SHARD_BARRAGE);
    public static final DeferredHolder<SoundEvent, SoundEvent> SOUND_LASER_SWEEP =
            registerSound(PrismaticSeraphIds.SOUND_LASER_SWEEP);
    public static final DeferredHolder<SoundEvent, SoundEvent> SOUND_PHASE_SHIFT =
            registerSound(PrismaticSeraphIds.SOUND_PHASE_SHIFT);
    public static final DeferredHolder<SoundEvent, SoundEvent> SOUND_SUPERNOVA =
            registerSound(PrismaticSeraphIds.SOUND_SUPERNOVA);
    public static final DeferredHolder<SoundEvent, SoundEvent> SOUND_HURT =
            registerSound(PrismaticSeraphIds.SOUND_HURT);
    public static final DeferredHolder<SoundEvent, SoundEvent> SOUND_DEATH =
            registerSound(PrismaticSeraphIds.SOUND_DEATH);

    private ModPrismaticSeraphBossV3() {}

    private static DeferredHolder<SoundEvent, SoundEvent> registerSound(String path) {
        return SOUNDS.register(
                path,
                () -> SoundEvent.createVariableRangeEvent(PrismaticSeraphIds.id(path))
        );
    }

    /** Idempotently attaches DeferredRegisters & boss attribute registration to the mod event bus. */
    public static void register(IEventBus modEventBus) {
        if (modEventBus == null || !REGISTERED.compareAndSet(false, true)) {
            return;
        }
        ENTITY_TYPES.register(modEventBus);
        BLOCKS.register(modEventBus);
        ITEMS.register(modEventBus);
        SOUNDS.register(modEventBus);
        modEventBus.addListener(ModPrismaticSeraphBossV3::registerAttributes);
        // Intentionally zero natural biome spawn placements: Boss #5 is Sanctum Altar / Spawn Egg exclusive.
    }

    /** Idempotently attaches game-bus lifecycle cleanup for altar runtime cooldown maps. */
    public static void registerGameEvents(IEventBus gameEventBus) {
        SeraphSummonAltarBlock.registerEvents(gameEventBus);
    }

    public static void registerAttributes(EntityAttributeCreationEvent event) {
        event.put(PRISMATIC_SERAPH.get(), PrismaticSeraphEntity.createAttributes().build());
    }
}
