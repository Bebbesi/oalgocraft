package com.latexcraft.v3.boss.leviathan;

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
 * Self-contained common/server V3 bootstrap module for Giant Boss #1:
 * <b>The Obsidian Latex Leviathan</b> ({@code latexcraft:v3_obsidian_leviathan}), its dedicated
 * Caldera Mega-Crucible summon altar ({@code v3_leviathan_summon_altar}), fireproof boss core drop
 * ({@code v3_obsidian_leviathan_heart}), spawn egg, attributes, and 7 calibrated sound events.
 *
 * <p>Strictly dedicated-server safe (zero client imports). Intentionally registers <b>ZERO</b>
 * natural biome spawn placements — the Leviathan is summoned exclusively via its altar or spawn egg.
 */
public final class ModObsidianLeviathanV3 {

    private static final AtomicBoolean REGISTERED = new AtomicBoolean(false);

    public static final DeferredRegister.Entities ENTITY_TYPES =
            DeferredRegister.createEntities(ObsidianLeviathanIds.MOD_ID);
    public static final DeferredRegister.Blocks BLOCKS =
            DeferredRegister.createBlocks(ObsidianLeviathanIds.MOD_ID);
    public static final DeferredRegister.Items ITEMS =
            DeferredRegister.createItems(ObsidianLeviathanIds.MOD_ID);
    public static final DeferredRegister<SoundEvent> SOUNDS =
            DeferredRegister.create(Registries.SOUND_EVENT, ObsidianLeviathanIds.MOD_ID);

    // -------------------------------------------------------------------------
    // Giant Boss #1 Entity Type (fireImmune, 3.2x scale via Attributes.SCALE, ZERO wild spawns)
    // -------------------------------------------------------------------------
    public static final DeferredHolder<EntityType<?>, EntityType<ObsidianLatexLeviathanEntity>> OBSIDIAN_LEVIATHAN =
            ENTITY_TYPES.registerEntityType(
                    ObsidianLeviathanIds.ENTITY_ID,
                    ObsidianLatexLeviathanEntity::new,
                    MobCategory.MONSTER,
                    builder -> builder
                            .sized(ObsidianLeviathanMath.BASE_HITBOX_WIDTH, ObsidianLeviathanMath.BASE_HITBOX_HEIGHT)
                            .eyeHeight(ObsidianLeviathanMath.BASE_EYE_HEIGHT)
                            .fireImmune()
                            .clientTrackingRange(16)
                            .updateInterval(2)
            );

    // -------------------------------------------------------------------------
    // Dedicated Caldera Mega-Crucible Summon Altar Block + BlockItem
    // -------------------------------------------------------------------------
    public static final DeferredBlock<LeviathanSummonAltarBlock> LEVIATHAN_SUMMON_ALTAR_BLOCK =
            BLOCKS.registerBlock(
                    ObsidianLeviathanIds.SUMMON_ALTAR_ID,
                    LeviathanSummonAltarBlock::new,
                    props -> props
                            .mapColor(MapColor.COLOR_BLACK)
                            .sound(BlockSoundSets.NETHERITE_BLOCK)
                            .strength(LeviathanSummonAltarBlock.HARDNESS, LeviathanSummonAltarBlock.BLAST_RESISTANCE)
                            .requiresCorrectToolForDrops()
                            .noOcclusion()
                            .lightLevel(state -> LeviathanSummonAltarBlock.LIGHT_LEVEL)
            );

    public static final DeferredItem<BlockItem> LEVIATHAN_SUMMON_ALTAR_ITEM =
            ITEMS.registerSimpleBlockItem(
                    LEVIATHAN_SUMMON_ALTAR_BLOCK,
                    props -> props.rarity(Rarity.RARE).fireResistant()
            );

    // -------------------------------------------------------------------------
    // Boss Trophy / Core Drop & Spawn Egg
    // -------------------------------------------------------------------------
    public static final DeferredItem<ObsidianLeviathanHeartItem> OBSIDIAN_LEVIATHAN_HEART =
            ITEMS.registerItem(
                    ObsidianLeviathanIds.HEART_ITEM_ID,
                    ObsidianLeviathanHeartItem::new,
                    props -> props.rarity(Rarity.EPIC).fireResistant().stacksTo(16)
            );

    public static final DeferredItem<SpawnEggItem> OBSIDIAN_LEVIATHAN_SPAWN_EGG =
            ITEMS.registerItem(
                    ObsidianLeviathanIds.SPAWN_EGG_ID,
                    SpawnEggItem::new,
                    props -> props.spawns(OBSIDIAN_LEVIATHAN.get()).fireResistant()
            );

    // -------------------------------------------------------------------------
    // 7 Calibrated 44.1kHz Mono OGG Boss Sound Events
    // -------------------------------------------------------------------------
    public static final DeferredHolder<SoundEvent, SoundEvent> SOUND_AMBIENT =
            registerSound(ObsidianLeviathanIds.SOUND_AMBIENT);
    public static final DeferredHolder<SoundEvent, SoundEvent> SOUND_HURT =
            registerSound(ObsidianLeviathanIds.SOUND_HURT);
    public static final DeferredHolder<SoundEvent, SoundEvent> SOUND_ROAR =
            registerSound(ObsidianLeviathanIds.SOUND_ROAR);
    public static final DeferredHolder<SoundEvent, SoundEvent> SOUND_GEYSER_SLAM =
            registerSound(ObsidianLeviathanIds.SOUND_GEYSER_SLAM);
    public static final DeferredHolder<SoundEvent, SoundEvent> SOUND_BREATH_WAVE =
            registerSound(ObsidianLeviathanIds.SOUND_BREATH_WAVE);
    public static final DeferredHolder<SoundEvent, SoundEvent> SOUND_ERUPTION =
            registerSound(ObsidianLeviathanIds.SOUND_ERUPTION);
    public static final DeferredHolder<SoundEvent, SoundEvent> SOUND_DEATH =
            registerSound(ObsidianLeviathanIds.SOUND_DEATH);

    private ModObsidianLeviathanV3() {}

    private static DeferredHolder<SoundEvent, SoundEvent> registerSound(String id) {
        return SOUNDS.register(id, () -> SoundEvent.createVariableRangeEvent(ObsidianLeviathanIds.id(id)));
    }

    public static void registerAttributes(EntityAttributeCreationEvent event) {
        event.put(OBSIDIAN_LEVIATHAN.get(), ObsidianLatexLeviathanEntity.createAttributes().build());
    }

    /** Idempotently attaches all DeferredRegisters and mod-bus listeners (ZERO wild spawns). */
    public static void register(IEventBus modEventBus) {
        if (modEventBus == null || !REGISTERED.compareAndSet(false, true)) {
            return;
        }
        ENTITY_TYPES.register(modEventBus);
        BLOCKS.register(modEventBus);
        ITEMS.register(modEventBus);
        SOUNDS.register(modEventBus);
        modEventBus.addListener(ModObsidianLeviathanV3::registerAttributes);
    }

    /** Idempotently attaches game-bus lifecycle cleanup for the Leviathan summon altar. */
    public static void registerGameEvents(IEventBus gameEventBus) {
        LeviathanSummonAltarBlock.registerEvents(gameEventBus);
    }
}
