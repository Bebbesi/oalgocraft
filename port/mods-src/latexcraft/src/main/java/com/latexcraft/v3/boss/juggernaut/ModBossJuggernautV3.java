package com.latexcraft.v3.boss.juggernaut;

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
import net.minecraft.world.level.block.state.BlockBehaviour;
import net.minecraft.world.level.material.MapColor;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.event.entity.EntityAttributeCreationEvent;
import net.neoforged.neoforge.registries.DeferredBlock;
import net.neoforged.neoforge.registries.DeferredHolder;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;

/**
 * Self-contained V3 common/server registry module for Giant Boss #4: Ferro-Polymer Juggernaut
 * ({@code latexcraft:v3_ferro_juggernaut}), its Titan Foundry summon console
 * ({@code latexcraft:v3_juggernaut_summon_altar}), boss core drop
 * ({@code latexcraft:v3_juggernaut_reactor_core}), spawn egg, and 8 studio-calibrated sound events.
 *
 * <p>Strictly dedicated-server safe (zero client imports) and intentionally registers ZERO natural
 * biome spawns or wild spawn-placement hooks — spawns exclusively via the Titan Foundry Citadel
 * Arena summon console or spawn egg.
 */
public final class ModBossJuggernautV3 {
    private static final AtomicBoolean MOD_BUS_REGISTERED = new AtomicBoolean(false);
    private static final AtomicBoolean GAME_BUS_REGISTERED = new AtomicBoolean(false);

    public static final DeferredRegister.Entities ENTITY_TYPES =
            DeferredRegister.createEntities(JuggernautBossIds.MOD_ID);
    public static final DeferredRegister.Blocks BLOCKS =
            DeferredRegister.createBlocks(JuggernautBossIds.MOD_ID);
    public static final DeferredRegister.Items ITEMS =
            DeferredRegister.createItems(JuggernautBossIds.MOD_ID);
    public static final DeferredRegister<SoundEvent> SOUNDS =
            DeferredRegister.create(Registries.SOUND_EVENT, JuggernautBossIds.MOD_ID);

    // -------------------------------------------------------------------------
    // Giant Boss #4 EntityType (NO wild biome spawn placements!)
    // -------------------------------------------------------------------------
    public static final DeferredHolder<EntityType<?>, EntityType<FerroPolymerJuggernautEntity>> FERRO_POLYMER_JUGGERNAUT =
            ENTITY_TYPES.registerEntityType(
                    JuggernautBossIds.ENTITY_ID,
                    FerroPolymerJuggernautEntity::new,
                    MobCategory.MONSTER,
                    builder -> builder
                            .sized(FerroJuggernautMath.HITBOX_WIDTH, FerroJuggernautMath.HITBOX_HEIGHT)
                            .eyeHeight(FerroJuggernautMath.EYE_HEIGHT)
                            .fireImmune()
                            .clientTrackingRange(16)
                            .updateInterval(2)
            );

    // -------------------------------------------------------------------------
    // Titan Foundry Summon Console Block & BlockItem
    // -------------------------------------------------------------------------
    public static final DeferredBlock<JuggernautSummonAltarBlock> JUGGERNAUT_SUMMON_ALTAR_BLOCK =
            BLOCKS.registerBlock(
                    JuggernautBossIds.SUMMON_ALTAR_ID,
                    JuggernautSummonAltarBlock::new,
                    ModBossJuggernautV3::applyAltarProperties
            );

    public static final DeferredItem<BlockItem> JUGGERNAUT_SUMMON_ALTAR_ITEM =
            ITEMS.registerItem(
                    JuggernautBossIds.SUMMON_ALTAR_ID,
                    props -> new JuggernautAltarBlockItem(JUGGERNAUT_SUMMON_ALTAR_BLOCK.get(), props),
                    props -> props.rarity(Rarity.EPIC).fireResistant()
            );

    // -------------------------------------------------------------------------
    // Boss Core Drop & Spawn Egg
    // -------------------------------------------------------------------------
    public static final DeferredItem<JuggernautReactorCoreItem> JUGGERNAUT_REACTOR_CORE =
            ITEMS.registerItem(
                    JuggernautBossIds.REACTOR_CORE_ID,
                    JuggernautReactorCoreItem::new,
                    props -> props.rarity(Rarity.EPIC).stacksTo(16).fireResistant()
            );

    public static final DeferredItem<SpawnEggItem> FERRO_POLYMER_JUGGERNAUT_SPAWN_EGG =
            ITEMS.registerItem(
                    JuggernautBossIds.SPAWN_EGG_ID,
                    SpawnEggItem::new,
                    props -> props.spawns(FERRO_POLYMER_JUGGERNAUT.get())
            );

    // -------------------------------------------------------------------------
    // 8 Dedicated Studio Boss Sound Events
    // -------------------------------------------------------------------------
    public static final DeferredHolder<SoundEvent, SoundEvent> SOUND_JUGGERNAUT_IDLE =
            registerSound(JuggernautBossIds.SOUND_IDLE);
    public static final DeferredHolder<SoundEvent, SoundEvent> SOUND_JUGGERNAUT_STOMP =
            registerSound(JuggernautBossIds.SOUND_STOMP);
    public static final DeferredHolder<SoundEvent, SoundEvent> SOUND_JUGGERNAUT_CHARGE =
            registerSound(JuggernautBossIds.SOUND_CHARGE);
    public static final DeferredHolder<SoundEvent, SoundEvent> SOUND_JUGGERNAUT_CANNON =
            registerSound(JuggernautBossIds.SOUND_CANNON);
    public static final DeferredHolder<SoundEvent, SoundEvent> SOUND_JUGGERNAUT_SHIELD =
            registerSound(JuggernautBossIds.SOUND_SHIELD);
    public static final DeferredHolder<SoundEvent, SoundEvent> SOUND_JUGGERNAUT_OVERDRIVE =
            registerSound(JuggernautBossIds.SOUND_OVERDRIVE);
    public static final DeferredHolder<SoundEvent, SoundEvent> SOUND_JUGGERNAUT_HURT =
            registerSound(JuggernautBossIds.SOUND_HURT);
    public static final DeferredHolder<SoundEvent, SoundEvent> SOUND_JUGGERNAUT_DEATH =
            registerSound(JuggernautBossIds.SOUND_DEATH);

    private ModBossJuggernautV3() {}

    private static DeferredHolder<SoundEvent, SoundEvent> registerSound(String soundId) {
        return SOUNDS.register(
                soundId,
                () -> SoundEvent.createVariableRangeEvent(JuggernautBossIds.id(soundId))
        );
    }

    public static BlockBehaviour.Properties applyAltarProperties(BlockBehaviour.Properties props) {
        return props
                .mapColor(MapColor.METAL)
                .strength(10.0F, 120.0F)
                .requiresCorrectToolForDrops()
                .noOcclusion()
                .lightLevel(state -> JuggernautSummonAltarBlock.LIGHT_LEVEL)
                .sound(BlockSoundSets.METAL)
                .isRedstoneConductor((state, level, pos) -> false)
                .isSuffocating((state, level, pos) -> false)
                .isViewBlocking((state, level, pos, aabb) -> false);
    }

    public static void registerAttributes(EntityAttributeCreationEvent event) {
        event.put(FERRO_POLYMER_JUGGERNAUT.get(), FerroPolymerJuggernautEntity.createAttributes().build());
    }

    /** Idempotently attaches all DeferredRegisters and entity attribute creation to {@code modEventBus}. */
    public static void register(IEventBus modEventBus) {
        if (modEventBus == null || !MOD_BUS_REGISTERED.compareAndSet(false, true)) {
            return;
        }
        ENTITY_TYPES.register(modEventBus);
        BLOCKS.register(modEventBus);
        ITEMS.register(modEventBus);
        SOUNDS.register(modEventBus);
        modEventBus.addListener(ModBossJuggernautV3::registerAttributes);
        // Intentionally ZERO natural biome spawn placements for Giant Boss #4.
    }

    /** Idempotently attaches server-stop altar cleanup on {@code NeoForge.EVENT_BUS}. */
    public static void registerGameEvents(IEventBus gameEventBus) {
        if (gameEventBus == null || !GAME_BUS_REGISTERED.compareAndSet(false, true)) {
            return;
        }
        JuggernautSummonAltarBlock.registerEvents(gameEventBus);
    }

    /** Fire-resistant BlockItem for {@code latexcraft:v3_juggernaut_summon_altar} with localized lore. */
    public static final class JuggernautAltarBlockItem extends BlockItem {
        public JuggernautAltarBlockItem(Block block, Item.Properties properties) {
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
                    Component.translatable("tooltip.latexcraft.v3_juggernaut_summon_altar.lore")
                            .withStyle(ChatFormatting.GOLD)
            );
            tooltipAdder.accept(
                    Component.translatable("tooltip.latexcraft.v3_juggernaut_summon_altar.usage")
                            .withStyle(ChatFormatting.GRAY)
            );
        }
    }
}
