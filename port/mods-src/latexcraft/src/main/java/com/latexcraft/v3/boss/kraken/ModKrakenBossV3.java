package com.latexcraft.v3.boss.kraken;

import com.latexcraft.ModIds;
import java.util.List;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.function.Consumer;
import net.minecraft.ChatFormatting;
import net.minecraft.core.registries.Registries;
import net.minecraft.network.chat.Component;
import net.minecraft.sounds.SoundEvent;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.MobCategory;
import net.minecraft.world.item.BlockItem;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Rarity;
import net.minecraft.world.item.SpawnEggItem;
import net.minecraft.world.item.TooltipFlag;
import net.minecraft.world.item.component.TooltipDisplay;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.sounds.BlockSoundSets;
import net.minecraft.world.level.material.MapColor;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.event.entity.EntityAttributeCreationEvent;
import net.neoforged.neoforge.registries.DeferredBlock;
import net.neoforged.neoforge.registries.DeferredHolder;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;

/**
 * Common/server-safe V3 registry module for Giant Boss #3: **Abyssal Bioluminescent
 * Kraken-Empress** ({@code latexcraft:v3_abyssal_kraken_empress}), its Phosphor Orb projectile,
 * multi-fluid-loggable Summon Altar ({@code latexcraft:v3_kraken_summon_altar}), Boss Core Pearl
 * ({@code latexcraft:v3_kraken_abyssal_pearl}), Spawn Egg, and 8 balanced 44.1 kHz mono audio
 * events.
 *
 * <p>Strictly zero natural biome spawn placements (Mega-Arena &amp; Summon Altar exclusive) and
 * strictly zero {@code net.minecraft.client.*} references.
 */
public final class ModKrakenBossV3 {

    public static final String MOD_ID = ModIds.MOD_ID;

    private static final AtomicBoolean REGISTERED = new AtomicBoolean(false);

    public static final DeferredRegister.Blocks BLOCKS = DeferredRegister.createBlocks(MOD_ID);
    public static final DeferredRegister.Items ITEMS = DeferredRegister.createItems(MOD_ID);
    public static final DeferredRegister.Entities ENTITY_TYPES = DeferredRegister.createEntities(MOD_ID);
    public static final DeferredRegister<SoundEvent> SOUNDS =
            DeferredRegister.create(Registries.SOUND_EVENT, MOD_ID);

    // --- Fluid-Logged Boss Summon Altar ---
    public static final DeferredBlock<KrakenSummonAltarBlock> KRAKEN_SUMMON_ALTAR_BLOCK =
            BLOCKS.registerBlock(
                    KrakenEmpressMath.SUMMON_ALTAR_ID,
                    KrakenSummonAltarBlock::new,
                    props -> props
                            .mapColor(MapColor.COLOR_CYAN)
                            .strength(8.0F, 1200.0F)
                            .requiresCorrectToolForDrops()
                            .noOcclusion()
                            .lightLevel(state -> KrakenSummonAltarBlock.LIGHT_LEVEL)
                            .sound(BlockSoundSets.BASALT)
                            .isRedstoneConductor((state, level, pos) -> false)
                            .isSuffocating((state, level, pos) -> false)
                            .isViewBlocking((state, level, pos, aabb) -> false)
            );

    public static final DeferredItem<BlockItem> KRAKEN_SUMMON_ALTAR_ITEM =
            ITEMS.registerItem(
                    KrakenEmpressMath.SUMMON_ALTAR_ID,
                    props -> new KrakenAltarBlockItem(KRAKEN_SUMMON_ALTAR_BLOCK.get(), props),
                    props -> props.rarity(Rarity.EPIC).fireResistant()
            );

    // --- Entities (Boss #3 + Phosphor Orb Projectile — ZERO natural biome spawns!) ---
    public static final DeferredHolder<EntityType<?>, EntityType<AbyssalKrakenEmpressEntity>> ABYSSAL_KRAKEN_EMPRESS =
            ENTITY_TYPES.registerEntityType(
                    KrakenEmpressMath.ENTITY_ID,
                    AbyssalKrakenEmpressEntity::new,
                    MobCategory.MONSTER,
                    builder -> builder
                            .sized(KrakenEmpressMath.HITBOX_WIDTH, KrakenEmpressMath.HITBOX_HEIGHT)
                            .eyeHeight(KrakenEmpressMath.EYE_HEIGHT)
                            .clientTrackingRange(16)
                            .updateInterval(2)
            );

    public static final DeferredHolder<EntityType<?>, EntityType<KrakenPhosphorOrbEntity>> KRAKEN_PHOSPHOR_ORB =
            ENTITY_TYPES.registerEntityType(
                    KrakenEmpressMath.PHOSPHOR_ORB_ENTITY_ID,
                    KrakenPhosphorOrbEntity::new,
                    MobCategory.MISC,
                    builder -> builder
                            .sized(0.65F, 0.65F)
                            .clientTrackingRange(8)
                            .updateInterval(2)
            );

    // --- Boss Core Drop & Spawn Egg ---
    public static final DeferredItem<KrakenAbyssalPearlItem> KRAKEN_ABYSSAL_PEARL =
            ITEMS.registerItem(
                    KrakenEmpressMath.ABYSSAL_PEARL_ID,
                    KrakenAbyssalPearlItem::new,
                    props -> props.rarity(Rarity.EPIC).stacksTo(16).fireResistant()
            );

    public static final DeferredItem<SpawnEggItem> ABYSSAL_KRAKEN_EMPRESS_SPAWN_EGG =
            ITEMS.registerItem(
                    KrakenEmpressMath.SPAWN_EGG_ID,
                    SpawnEggItem::new,
                    props -> props.spawns(ABYSSAL_KRAKEN_EMPRESS.get())
            );

    // --- 8 Balanced 44.1 kHz Mono Audio Events ---
    public static final DeferredHolder<SoundEvent, SoundEvent> SOUND_AMBIENT = registerSound(KrakenEmpressMath.SOUND_AMBIENT_ID);
    public static final DeferredHolder<SoundEvent, SoundEvent> SOUND_ROAR = registerSound(KrakenEmpressMath.SOUND_ROAR_ID);
    public static final DeferredHolder<SoundEvent, SoundEvent> SOUND_LASH = registerSound(KrakenEmpressMath.SOUND_LASH_ID);
    public static final DeferredHolder<SoundEvent, SoundEvent> SOUND_WHIRLPOOL = registerSound(KrakenEmpressMath.SOUND_WHIRLPOOL_ID);
    public static final DeferredHolder<SoundEvent, SoundEvent> SOUND_ORB = registerSound(KrakenEmpressMath.SOUND_ORB_ID);
    public static final DeferredHolder<SoundEvent, SoundEvent> SOUND_TEMPEST = registerSound(KrakenEmpressMath.SOUND_TEMPEST_ID);
    public static final DeferredHolder<SoundEvent, SoundEvent> SOUND_HURT = registerSound(KrakenEmpressMath.SOUND_HURT_ID);
    public static final DeferredHolder<SoundEvent, SoundEvent> SOUND_DEATH = registerSound(KrakenEmpressMath.SOUND_DEATH_ID);

    public static final List<String> ALL_SOUND_IDS = List.of(
            KrakenEmpressMath.SOUND_AMBIENT_ID,
            KrakenEmpressMath.SOUND_ROAR_ID,
            KrakenEmpressMath.SOUND_LASH_ID,
            KrakenEmpressMath.SOUND_WHIRLPOOL_ID,
            KrakenEmpressMath.SOUND_ORB_ID,
            KrakenEmpressMath.SOUND_TEMPEST_ID,
            KrakenEmpressMath.SOUND_HURT_ID,
            KrakenEmpressMath.SOUND_DEATH_ID
    );

    private ModKrakenBossV3() {}

    private static DeferredHolder<SoundEvent, SoundEvent> registerSound(String path) {
        return SOUNDS.register(path, () -> SoundEvent.createVariableRangeEvent(ModIds.id(path)));
    }

    /** Idempotently registers all Kraken-Empress registries and attribute listeners on mod bus. */
    public static void register(IEventBus modEventBus) {
        if (modEventBus == null || !REGISTERED.compareAndSet(false, true)) {
            return;
        }
        BLOCKS.register(modEventBus);
        ITEMS.register(modEventBus);
        ENTITY_TYPES.register(modEventBus);
        SOUNDS.register(modEventBus);
        modEventBus.addListener(ModKrakenBossV3::registerAttributes);
        // Intentionally zero natural spawn placement listeners: Boss #3 NEVER spawns naturally in biomes.
    }

    public static void registerAttributes(EntityAttributeCreationEvent event) {
        event.put(ABYSSAL_KRAKEN_EMPRESS.get(), AbyssalKrakenEmpressEntity.createAttributes().build());
    }

    /** Registers server-lifecycle cleanup listeners on {@code NeoForge.EVENT_BUS}. */
    public static void registerGameEvents(IEventBus gameEventBus) {
        KrakenSummonAltarBlock.registerGameEvents(gameEventBus);
    }

    /** Fire-resistant BlockItem for {@code v3_kraken_summon_altar} with localized lore/usage tooltips. */
    public static final class KrakenAltarBlockItem extends BlockItem {
        public KrakenAltarBlockItem(Block block, Item.Properties properties) {
            super(block, properties);
        }

        @Override
        public void appendHoverText(
                ItemStack stack,
                TooltipContext context,
                TooltipDisplay tooltipDisplay,
                Consumer<Component> tooltipAdder,
                TooltipFlag flag
        ) {
            tooltipAdder.accept(
                    Component.translatable("tooltip.latexcraft.v3_kraken_summon_altar.lore")
                            .withStyle(ChatFormatting.AQUA)
            );
            tooltipAdder.accept(
                    Component.translatable("tooltip.latexcraft.v3_kraken_summon_altar.usage")
                            .withStyle(ChatFormatting.GRAY)
            );
        }
    }
}
