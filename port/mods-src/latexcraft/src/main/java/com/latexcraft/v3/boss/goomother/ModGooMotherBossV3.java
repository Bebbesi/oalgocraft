package com.latexcraft.v3.boss.goomother;

import java.util.Objects;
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
import net.minecraft.world.level.material.PushReaction;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.event.entity.EntityAttributeCreationEvent;
import net.neoforged.neoforge.registries.DeferredBlock;
import net.neoforged.neoforge.registries.DeferredHolder;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;

/**
 * Self-contained common V3 bootstrap module for Giant Boss #6 —
 * <b>The Primordial Goo-Mother Hive</b> ({@code latexcraft:v3_primordial_goomother}).
 *
 * <p>Registers its own isolated {@link DeferredRegister}s for:
 * <ul>
 *   <li>Entity: {@code latexcraft:v3_primordial_goomother} (NO natural biome spawn placements!)</li>
 *   <li>Block + BlockItem: {@code latexcraft:v3_goomother_summon_altar}</li>
 *   <li>Items: {@code latexcraft:v3_goomother_brood_core}, {@code latexcraft:v3_primordial_goomother_spawn_egg}</li>
 *   <li>Sounds: 6 studio-calibrated 44.1 kHz mono OGG Vorbis boss sound events</li>
 * </ul>
 *
 * <p>Strictly dedicated-server safe (zero {@code net.minecraft.client.*} or {@code .client.}
 * references). Wired via {@code tools/v3_fragments/lc2_boss_goomother.json}.
 */
public final class ModGooMotherBossV3 {

    private static final AtomicBoolean MOD_BUS_REGISTERED = new AtomicBoolean(false);
    private static final AtomicBoolean GAME_BUS_REGISTERED = new AtomicBoolean(false);

    public static final DeferredRegister.Entities ENTITY_TYPES =
            DeferredRegister.createEntities(GooMotherIds.MOD_ID);
    public static final DeferredRegister.Blocks BLOCKS =
            DeferredRegister.createBlocks(GooMotherIds.MOD_ID);
    public static final DeferredRegister.Items ITEMS =
            DeferredRegister.createItems(GooMotherIds.MOD_ID);
    public static final DeferredRegister<SoundEvent> SOUNDS =
            DeferredRegister.create(Registries.SOUND_EVENT, GooMotherIds.MOD_ID);

    // --- Giant Boss #6 Entity (subterranean Brood Nexus exclusive; ZERO natural biome spawns) ---
    public static final DeferredHolder<EntityType<?>, EntityType<PrimordialGooMotherEntity>>
            PRIMORDIAL_GOOMOTHER = ENTITY_TYPES.registerEntityType(
                    GooMotherIds.BOSS_ENTITY_ID,
                    PrimordialGooMotherEntity::new,
                    MobCategory.MONSTER,
                    builder -> builder
                            .sized(GooMotherPhaseMath.HITBOX_WIDTH, GooMotherPhaseMath.HITBOX_HEIGHT)
                            .eyeHeight(GooMotherPhaseMath.EYE_HEIGHT)
                            .fireImmune()
                            .clientTrackingRange(20)
                            .updateInterval(2)
            );

    // --- Deep Cavern Brood Nexus Summoning Altar ---
    public static final DeferredBlock<GooMotherSummonAltarBlock> GOOMOTHER_SUMMON_ALTAR_BLOCK =
            BLOCKS.registerBlock(
                    GooMotherIds.SUMMON_ALTAR_ID,
                    GooMotherSummonAltarBlock::new,
                    props -> props
                            .mapColor(MapColor.COLOR_BLACK)
                            .sound(BlockSoundSets.NETHERITE_BLOCK)
                            .strength(10.0F, 1_200.0F)
                            .requiresCorrectToolForDrops()
                            .noOcclusion()
                            .pushReaction(PushReaction.IMMOVEABLE)
                            .lightLevel(GooMotherSummonAltarBlock::lightLevelForState)
            );

    public static final DeferredItem<BlockItem> GOOMOTHER_SUMMON_ALTAR_ITEM =
            ITEMS.registerSimpleBlockItem(
                    GOOMOTHER_SUMMON_ALTAR_BLOCK,
                    props -> props.rarity(Rarity.EPIC).fireResistant()
            );

    // --- Boss Core Drop & Spawn Egg ---
    public static final DeferredItem<GooMotherBroodCoreItem> GOOMOTHER_BROOD_CORE =
            ITEMS.registerItem(
                    GooMotherIds.BROOD_CORE_ID,
                    GooMotherBroodCoreItem::new,
                    GooMotherBroodCoreItem::applyDefaultProperties
            );

    public static final DeferredItem<SpawnEggItem> PRIMORDIAL_GOOMOTHER_SPAWN_EGG =
            ITEMS.registerItem(
                    GooMotherIds.SPAWN_EGG_ID,
                    SpawnEggItem::new,
                    props -> props.spawns(PRIMORDIAL_GOOMOTHER.get())
            );

    // --- 6 Calibrated Boss Sound Events ---
    public static final DeferredHolder<SoundEvent, SoundEvent> SOUND_IDLE =
            registerSound(GooMotherIds.SOUND_IDLE_ID);
    public static final DeferredHolder<SoundEvent, SoundEvent> SOUND_ROAR =
            registerSound(GooMotherIds.SOUND_ROAR_ID);
    public static final DeferredHolder<SoundEvent, SoundEvent> SOUND_ERUPTION =
            registerSound(GooMotherIds.SOUND_ERUPTION_ID);
    public static final DeferredHolder<SoundEvent, SoundEvent> SOUND_FLOODWAVE =
            registerSound(GooMotherIds.SOUND_FLOODWAVE_ID);
    public static final DeferredHolder<SoundEvent, SoundEvent> SOUND_VORTEX =
            registerSound(GooMotherIds.SOUND_VORTEX_ID);
    public static final DeferredHolder<SoundEvent, SoundEvent> SOUND_DEATH =
            registerSound(GooMotherIds.SOUND_DEATH_ID);

    private ModGooMotherBossV3() {}

    private static DeferredHolder<SoundEvent, SoundEvent> registerSound(String id) {
        return SOUNDS.register(id, () -> SoundEvent.createVariableRangeEvent(GooMotherIds.id(id)));
    }

    /** Idempotently attaches all registries and attribute creation listener to {@code modEventBus}. */
    public static void register(IEventBus modEventBus) {
        Objects.requireNonNull(modEventBus, "modEventBus must not be null");
        if (!MOD_BUS_REGISTERED.compareAndSet(false, true)) {
            return;
        }
        ENTITY_TYPES.register(modEventBus);
        BLOCKS.register(modEventBus);
        ITEMS.register(modEventBus);
        SOUNDS.register(modEventBus);
        modEventBus.addListener(ModGooMotherBossV3::registerAttributes);
    }

    /** Idempotently registers game-bus lifecycle cleanup listeners (prevents static cooldown leaks). */
    public static void registerGameEvents(IEventBus gameEventBus) {
        Objects.requireNonNull(gameEventBus, "gameEventBus must not be null");
        if (!GAME_BUS_REGISTERED.compareAndSet(false, true)) {
            return;
        }
        GooMotherSummonAltarBlock.registerEvents(gameEventBus);
    }

    /** Attaches {@link PrimordialGooMotherEntity#createAttributes()} on {@link EntityAttributeCreationEvent}. */
    public static void registerAttributes(EntityAttributeCreationEvent event) {
        event.put(PRIMORDIAL_GOOMOTHER.get(), PrimordialGooMotherEntity.createAttributes().build());
    }
}
