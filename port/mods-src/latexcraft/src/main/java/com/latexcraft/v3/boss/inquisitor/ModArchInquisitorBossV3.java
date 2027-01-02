package com.latexcraft.v3.boss.inquisitor;

import java.util.List;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.function.Consumer;
import net.minecraft.ChatFormatting;
import net.minecraft.core.registries.Registries;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.Identifier;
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
import net.minecraft.world.level.block.state.BlockBehaviour;
import net.minecraft.world.level.material.MapColor;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.event.entity.EntityAttributeCreationEvent;
import net.neoforged.neoforge.registries.DeferredBlock;
import net.neoforged.neoforge.registries.DeferredHolder;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;

/**
 * Self-contained V3 common/server registry module for Giant Boss #2:
 * **Arch-Zealot High Inquisitor of Latex** ({@code latexcraft:v3_arch_inquisitor}), its Grand
 * Fanatic Basilica Sanctum summoning altar ({@code latexcraft:v3_inquisitor_summon_altar}),
 * guaranteed boss relic drop ({@code latexcraft:v3_inquisitor_seal_relic}), spawn egg
 * ({@code latexcraft:v3_arch_inquisitor_spawn_egg}), and 7 balanced 44.1 kHz mono sound events.
 *
 * <p>Strictly dedicated-server safe (zero client references) and NEVER registered into natural
 * biome spawns (summoned exclusively via altar or spawn egg).
 */
public final class ModArchInquisitorBossV3 {

    public static final String MOD_ID = ArchInquisitorBossMath.MOD_ID;

    private static final AtomicBoolean REGISTERED = new AtomicBoolean(false);

    public static final DeferredRegister.Entities ENTITIES =
            DeferredRegister.createEntities(MOD_ID);
    public static final DeferredRegister.Blocks BLOCKS =
            DeferredRegister.createBlocks(MOD_ID);
    public static final DeferredRegister.Items ITEMS =
            DeferredRegister.createItems(MOD_ID);
    public static final DeferredRegister<SoundEvent> SOUNDS =
            DeferredRegister.create(Registries.SOUND_EVENT, MOD_ID);

    // --- Boss Entity Type (Towering 4.5-block hitbox, fire-immune cathedral inquisitor) ---
    public static final DeferredHolder<EntityType<?>, EntityType<ArchInquisitorEntity>> ARCH_INQUISITOR =
            ENTITIES.registerEntityType(
                    ArchInquisitorBossMath.ENTITY_ID,
                    ArchInquisitorEntity::new,
                    MobCategory.MONSTER,
                    builder -> builder
                            .sized(ArchInquisitorBossMath.HITBOX_WIDTH, ArchInquisitorBossMath.HITBOX_HEIGHT)
                            .eyeHeight(ArchInquisitorBossMath.EYE_HEIGHT)
                            .fireImmune()
                            .clientTrackingRange(14)
                            .updateInterval(2)
            );

    // --- Grand Fanatic Basilica Sanctum Summon Altar Block & BlockItem ---
    public static final DeferredBlock<InquisitorSummonAltarBlock> INQUISITOR_SUMMON_ALTAR =
            BLOCKS.registerBlock(
                    ArchInquisitorBossMath.SUMMON_ALTAR_ID,
                    InquisitorSummonAltarBlock::new,
                    ModArchInquisitorBossV3::applyAltarBlockProperties
            );

    public static final DeferredItem<BlockItem> INQUISITOR_SUMMON_ALTAR_ITEM =
            ITEMS.registerItem(
                    ArchInquisitorBossMath.SUMMON_ALTAR_ID,
                    props -> new InquisitorAltarBlockItem(INQUISITOR_SUMMON_ALTAR.get(), props),
                    props -> props.rarity(Rarity.EPIC).fireResistant()
            );

    // --- Boss Relic / Core Drop ---
    public static final DeferredItem<InquisitorSealRelicItem> INQUISITOR_SEAL_RELIC =
            ITEMS.registerItem(
                    ArchInquisitorBossMath.SEAL_RELIC_ID,
                    InquisitorSealRelicItem::new,
                    InquisitorSealRelicItem::applyProperties
            );

    // --- Boss Spawn Egg ---
    public static final DeferredItem<SpawnEggItem> ARCH_INQUISITOR_SPAWN_EGG =
            ITEMS.registerItem(
                    ArchInquisitorBossMath.SPAWN_EGG_ID,
                    SpawnEggItem::new,
                    props -> props.spawns(ARCH_INQUISITOR.get())
            );

    // --- Balanced 44.1 kHz Mono Boss Sound Events ---
    public static final DeferredHolder<SoundEvent, SoundEvent> SOUND_CHANT =
            registerSound(ArchInquisitorBossMath.SOUND_CHANT_ID);
    public static final DeferredHolder<SoundEvent, SoundEvent> SOUND_CLEAVE =
            registerSound(ArchInquisitorBossMath.SOUND_CLEAVE_ID);
    public static final DeferredHolder<SoundEvent, SoundEvent> SOUND_CHAINS =
            registerSound(ArchInquisitorBossMath.SOUND_CHAINS_ID);
    public static final DeferredHolder<SoundEvent, SoundEvent> SOUND_RITUAL_NOVA =
            registerSound(ArchInquisitorBossMath.SOUND_RITUAL_NOVA_ID);
    public static final DeferredHolder<SoundEvent, SoundEvent> SOUND_JUDGMENT_BEAM =
            registerSound(ArchInquisitorBossMath.SOUND_JUDGMENT_BEAM_ID);
    public static final DeferredHolder<SoundEvent, SoundEvent> SOUND_HURT =
            registerSound(ArchInquisitorBossMath.SOUND_HURT_ID);
    public static final DeferredHolder<SoundEvent, SoundEvent> SOUND_DEFEAT =
            registerSound(ArchInquisitorBossMath.SOUND_DEFEAT_ID);

    public static final List<String> ALL_SOUND_IDS = ArchInquisitorBossMath.ALL_SOUND_IDS;

    private ModArchInquisitorBossV3() {}

    private static DeferredHolder<SoundEvent, SoundEvent> registerSound(String path) {
        return SOUNDS.register(
                path,
                () -> SoundEvent.createVariableRangeEvent(Identifier.fromNamespaceAndPath(MOD_ID, path))
        );
    }

    public static BlockBehaviour.Properties applyAltarBlockProperties(BlockBehaviour.Properties props) {
        return props
                .mapColor(MapColor.COLOR_RED)
                .strength(10.0F, 1200.0F)
                .requiresCorrectToolForDrops()
                .noOcclusion()
                .lightLevel(state -> InquisitorSummonAltarBlock.LIGHT_LEVEL)
                .sound(BlockSoundSets.BASALT)
                .isRedstoneConductor((state, level, pos) -> false)
                .isSuffocating((state, level, pos) -> false)
                .isViewBlocking((state, level, pos, aabb) -> false);
    }

    /** Idempotently attaches all registries and entity attribute creation to the mod event bus. */
    public static void register(IEventBus modEventBus) {
        if (modEventBus == null || !REGISTERED.compareAndSet(false, true)) {
            return;
        }
        ENTITIES.register(modEventBus);
        BLOCKS.register(modEventBus);
        ITEMS.register(modEventBus);
        SOUNDS.register(modEventBus);
        modEventBus.addListener(ModArchInquisitorBossV3::registerAttributes);
    }

    /** Attaches server lifecycle cleanup listeners on {@code NeoForge.EVENT_BUS}. */
    public static void registerGameEvents(IEventBus gameEventBus) {
        InquisitorSummonAltarBlock.registerGameEvents(gameEventBus);
    }

    public static void registerAttributes(EntityAttributeCreationEvent event) {
        event.put(ARCH_INQUISITOR.get(), ArchInquisitorEntity.createAttributes().build());
    }

    /** Fire-resistant BlockItem with localized lore and Grand Fanatic Basilica usage tooltip. */
    public static final class InquisitorAltarBlockItem extends BlockItem {
        public InquisitorAltarBlockItem(Block block, Item.Properties properties) {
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
            super.appendHoverText(stack, context, tooltipDisplay, tooltipAdder, flag);
            tooltipAdder.accept(
                    Component.translatable("tooltip.latexcraft.v3_inquisitor_summon_altar.lore")
                            .withStyle(ChatFormatting.DARK_RED, ChatFormatting.ITALIC)
            );
            tooltipAdder.accept(
                    Component.translatable("tooltip.latexcraft.v3_inquisitor_summon_altar.usage")
                            .withStyle(ChatFormatting.GRAY)
            );
        }
    }
}
