package com.latexcraft.v2.relic;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v2.relic.RelicPedestalV5Block.PedestalV5Variant;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.function.Consumer;
import java.util.function.Supplier;
import net.minecraft.ChatFormatting;
import net.minecraft.core.Holder;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.particles.ParticleOptions;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.network.chat.Component;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundEvent;
import net.minecraft.sounds.SoundEvents;
import net.minecraft.sounds.SoundSource;
import net.minecraft.stats.Stats;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.effect.MobEffect;
import net.minecraft.world.effect.MobEffectInstance;
import net.minecraft.world.effect.MobEffects;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Rarity;
import net.minecraft.world.item.TooltipFlag;
import net.minecraft.world.item.component.TooltipDisplay;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.sounds.BlockSoundSets;
import net.minecraft.world.level.block.state.BlockBehaviour;
import net.minecraft.world.level.material.MapColor;
import net.neoforged.neoforge.registries.DeferredBlock;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;
import org.jspecify.annotations.Nullable;

/**
 * Standalone Wave v1.0.63 (V5) registry module for LatexCraft's 2 new Epic Foil Boss Trophies,
 * 2 sculpted 3D Boss Trophy Pedestals, and canonical V5 entity / spawn-egg / audio contracts.
 *
 * <p>Kept strictly standalone and common-safe (zero client imports, zero shared-file edits):
 * call {@link #register(DeferredRegister.Blocks, DeferredRegister.Items)} from mod bootstrap to
 * wire:
 * <ul>
 *   <li>{@code latexcraft:empress_obsidian_diadem} — Boss 5 Trophy (Night Vision + Speed II + Strength II fanfare)</li>
 *   <li>{@code latexcraft:colossus_vulcan_heart} — Boss 6 Trophy (Fire Resistance + Resistance II + Absorption III fanfare)</li>
 *   <li>{@code latexcraft:empress_diadem_pedestal} — Sculpted 3D Empress Diadem display pedestal</li>
 *   <li>{@code latexcraft:colossus_heart_pedestal} — Sculpted 3D Colossus Heart display pedestal</li>
 * </ul>
 */
public final class ModBossTrophiesV5 {

    public static final String MOD_ID = ModIdsV2.MOD_ID;

    // -------------------------------------------------------------------------
    // Canonical V5 Entity, Spawn Egg, Trophy, Pedestal & Sound IDs (Bootstrap-Free)
    // -------------------------------------------------------------------------

    // 2 Dedicated Apex Bosses (Boss 5 & Boss 6 — mega-dungeon / altar exclusive, 0 wild spawns)
    public static final String ABYSSAL_OBSIDIAN_EMPRESS = "abyssal_obsidian_empress";
    public static final String VULCANIZED_TITAN_COLOSSUS = "vulcanized_titan_colossus";

    // 4 Regular V5 Dimension Predators
    public static final String ABYSSAL_ANGLER_LEVIATHAN = "abyssal_angler_leviathan";
    public static final String CORAL_MIMIC_CRAB = "coral_mimic_crab";
    public static final String OBSIDIAN_SKY_WYVERN = "obsidian_sky_wyvern";
    public static final String AMETHYST_MIMIC_SENTINEL = "amethyst_mimic_sentinel";

    public static final List<String> BOSS_V5_ENTITY_IDS = List.of(
            ABYSSAL_OBSIDIAN_EMPRESS,
            VULCANIZED_TITAN_COLOSSUS
    );

    public static final List<String> REGULAR_V5_ENTITY_IDS = List.of(
            ABYSSAL_ANGLER_LEVIATHAN,
            CORAL_MIMIC_CRAB,
            OBSIDIAN_SKY_WYVERN,
            AMETHYST_MIMIC_SENTINEL
    );

    public static final List<String> ALL_V5_ENTITY_IDS = List.of(
            ABYSSAL_OBSIDIAN_EMPRESS,
            VULCANIZED_TITAN_COLOSSUS,
            ABYSSAL_ANGLER_LEVIATHAN,
            CORAL_MIMIC_CRAB,
            OBSIDIAN_SKY_WYVERN,
            AMETHYST_MIMIC_SENTINEL
    );

    public static final List<String> ALL_V5_SPAWN_EGG_IDS = ALL_V5_ENTITY_IDS.stream()
            .map(id -> id + "_spawn_egg")
            .toList();

    // 2 Epic Foil Boss Trophies
    public static final String EMPRESS_OBSIDIAN_DIADEM_ID = "empress_obsidian_diadem";
    public static final String COLOSSUS_VULCAN_HEART_ID = "colossus_vulcan_heart";

    public static final List<String> TROPHY_V5_IDS = List.of(
            EMPRESS_OBSIDIAN_DIADEM_ID,
            COLOSSUS_VULCAN_HEART_ID
    );

    public static final Map<String, String> BOSS_TO_TROPHY_V5_ID = Map.of(
            ABYSSAL_OBSIDIAN_EMPRESS, EMPRESS_OBSIDIAN_DIADEM_ID,
            VULCANIZED_TITAN_COLOSSUS, COLOSSUS_VULCAN_HEART_ID
    );

    // 2 Sculpted 3D Boss Trophy Pedestals
    public static final String EMPRESS_DIADEM_PEDESTAL_ID = "empress_diadem_pedestal";
    public static final String COLOSSUS_HEART_PEDESTAL_ID = "colossus_heart_pedestal";

    public static final List<String> PEDESTAL_V5_IDS = List.of(
            EMPRESS_DIADEM_PEDESTAL_ID,
            COLOSSUS_HEART_PEDESTAL_ID
    );

    public static final Map<String, String> PEDESTAL_TO_TROPHY_V5_ID = Map.of(
            EMPRESS_DIADEM_PEDESTAL_ID, EMPRESS_OBSIDIAN_DIADEM_ID,
            COLOSSUS_HEART_PEDESTAL_ID, COLOSSUS_VULCAN_HEART_ID
    );

    // 8 Studio Mono 44.1 kHz OGG Vorbis V5 Sound Events
    public static final String V5_EMPRESS_ROAR = "v5_empress_roar";
    public static final String V5_EMPRESS_PHASE = "v5_empress_phase";
    public static final String V5_COLOSSUS_ROAR = "v5_colossus_roar";
    public static final String V5_COLOSSUS_SLAM = "v5_colossus_slam";
    public static final String V5_WYVERN_SCREECH = "v5_wyvern_screech";
    public static final String V5_ANGLER_SNAP = "v5_angler_snap";
    public static final String V5_ALTAR_RITUAL = "v5_altar_ritual";
    public static final String V5_ELIXIR_DRINK = "v5_elixir_drink";

    public static final List<String> ALL_V5_SOUND_IDS = List.of(
            V5_EMPRESS_ROAR,
            V5_EMPRESS_PHASE,
            V5_COLOSSUS_ROAR,
            V5_COLOSSUS_SLAM,
            V5_WYVERN_SCREECH,
            V5_ANGLER_SNAP,
            V5_ALTAR_RITUAL,
            V5_ELIXIR_DRINK
    );

    /** Cooldown in ticks between trophy right-click fanfare activations (60 seconds). */
    public static final int TROPHY_COOLDOWN_TICKS = 1_200;

    /** Standard primary heroic buff duration in ticks (30 seconds). */
    public static final int PRIMARY_BUFF_TICKS = 600;

    /** Extended utility heroic buff duration in ticks (45 seconds). */
    public static final int SECONDARY_BUFF_TICKS = 900;

    private static volatile @Nullable RegisteredTrophiesV5 registered;

    private ModBossTrophiesV5() {}

    /**
     * Registers both Wave v1.0.63 Epic Foil Boss Trophies and both sculpted 3D Boss Trophy
     * Pedestals into the caller-supplied {@link DeferredRegister.Blocks} and
     * {@link DeferredRegister.Items}.
     */
    public static RegisteredTrophiesV5 register(
            DeferredRegister.Blocks blocks,
            DeferredRegister.Items items
    ) {
        Objects.requireNonNull(blocks, "blocks DeferredRegister must not be null");
        Objects.requireNonNull(items, "items DeferredRegister must not be null");

        DeferredItem<BossTrophyV5Item> empressDiadem = items.registerItem(
                EMPRESS_OBSIDIAN_DIADEM_ID,
                props -> new BossTrophyV5Item(props, BossTrophyV5Type.EMPRESS_OBSIDIAN_DIADEM),
                BossTrophyV5Item::applyProperties
        );
        DeferredItem<BossTrophyV5Item> colossusHeart = items.registerItem(
                COLOSSUS_VULCAN_HEART_ID,
                props -> new BossTrophyV5Item(props, BossTrophyV5Type.COLOSSUS_VULCAN_HEART),
                BossTrophyV5Item::applyProperties
        );

        DeferredBlock<RelicPedestalV5Block> empressPedestal = blocks.registerBlock(
                EMPRESS_DIADEM_PEDESTAL_ID,
                props -> new RelicPedestalV5Block(props, PedestalV5Variant.EMPRESS_DIADEM),
                props -> applyPedestalBlockProperties(props, MapColor.COLOR_PURPLE)
        );
        DeferredBlock<RelicPedestalV5Block> colossusPedestal = blocks.registerBlock(
                COLOSSUS_HEART_PEDESTAL_ID,
                props -> new RelicPedestalV5Block(props, PedestalV5Variant.COLOSSUS_HEART),
                props -> applyPedestalBlockProperties(props, MapColor.CRIMSON_STEM)
        );

        DeferredItem<RelicPedestalV5BlockItem> empressPedestalItem = registerPedestalItem(
                items, EMPRESS_DIADEM_PEDESTAL_ID, empressPedestal, PedestalV5Variant.EMPRESS_DIADEM
        );
        DeferredItem<RelicPedestalV5BlockItem> colossusPedestalItem = registerPedestalItem(
                items, COLOSSUS_HEART_PEDESTAL_ID, colossusPedestal, PedestalV5Variant.COLOSSUS_HEART
        );

        RegisteredTrophiesV5 bundle = new RegisteredTrophiesV5(
                empressDiadem,
                colossusHeart,
                empressPedestal,
                colossusPedestal,
                empressPedestalItem,
                colossusPedestalItem
        );
        registered = bundle;
        return bundle;
    }

    /** Returns the registered V5 trophy/pedestal holder bundle, or {@code null} if not yet wired. */
    public static @Nullable RegisteredTrophiesV5 getRegistered() {
        return registered;
    }

    /** Resolves the V5 boss trophy item returned when unmounting a placed V5 pedestal. */
    static @Nullable Item resolveTrophyItemForVariant(PedestalV5Variant variant) {
        RegisteredTrophiesV5 reg = registered;
        if (reg == null || variant == null) {
            return null;
        }
        return switch (variant) {
            case EMPRESS_DIADEM -> reg.empressObsidianDiadem().isBound()
                    ? reg.empressObsidianDiadem().get() : null;
            case COLOSSUS_HEART -> reg.colossusVulcanHeart().isBound()
                    ? reg.colossusVulcanHeart().get() : null;
        };
    }

    private static DeferredItem<RelicPedestalV5BlockItem> registerPedestalItem(
            DeferredRegister.Items items,
            String id,
            DeferredBlock<RelicPedestalV5Block> blockHolder,
            PedestalV5Variant variant
    ) {
        return items.registerItem(
                id,
                props -> new RelicPedestalV5BlockItem(blockHolder.get(), props, variant),
                props -> {
                    Item.Properties configured = props
                            .rarity(Rarity.EPIC)
                            .stacksTo(1)
                            .fireResistant();
                    ModRelicPedestalsV3.RegisteredPedestals v3 = ModRelicPedestalsV3.getRegistered();
                    if (v3 != null && v3.obsidianRelicPedestalItem().isBound()) {
                        configured = configured.craftRemainder(v3.obsidianRelicPedestalItem().get());
                    }
                    return configured;
                }
        );
    }

    /** Shared MC 26.4 block properties matching V3 pedestals (lightLevel = 10, non-occluding). */
    public static BlockBehaviour.Properties applyPedestalBlockProperties(
            BlockBehaviour.Properties props,
            MapColor mapColor
    ) {
        return props
                .mapColor(mapColor)
                .strength(4.5F, 24.0F)
                .requiresCorrectToolForDrops()
                .noOcclusion()
                .lightLevel(state -> RelicPedestalV5Block.LIGHT_LEVEL)
                .sound(BlockSoundSets.BASALT)
                .isRedstoneConductor((state, level, pos) -> false)
                .isSuffocating((state, level, pos) -> false)
                .isViewBlocking((state, level, pos, aabb) -> false);
    }

    /** Complete holder bundle returned by {@link #register(DeferredRegister.Blocks, DeferredRegister.Items)}. */
    public record RegisteredTrophiesV5(
            DeferredItem<BossTrophyV5Item> empressObsidianDiadem,
            DeferredItem<BossTrophyV5Item> colossusVulcanHeart,
            DeferredBlock<RelicPedestalV5Block> empressDiademPedestal,
            DeferredBlock<RelicPedestalV5Block> colossusHeartPedestal,
            DeferredItem<RelicPedestalV5BlockItem> empressDiademPedestalItem,
            DeferredItem<RelicPedestalV5BlockItem> colossusHeartPedestalItem
    ) {
        public List<DeferredItem<BossTrophyV5Item>> allTrophies() {
            return List.of(empressObsidianDiadem, colossusVulcanHeart);
        }

        public List<DeferredBlock<RelicPedestalV5Block>> allPedestalBlocks() {
            return List.of(empressDiademPedestal, colossusHeartPedestal);
        }

        public List<DeferredItem<RelicPedestalV5BlockItem>> allPedestalItems() {
            return List.of(empressDiademPedestalItem, colossusHeartPedestalItem);
        }
    }

    /** Pure-Java descriptor for a status effect applied on V5 trophy fanfare activation. */
    public record TrophyBuffSpec(
            String effectName,
            Supplier<Holder<MobEffect>> effectSupplier,
            int durationTicks,
            int amplifier
    ) {
        public MobEffectInstance createInstance() {
            return new MobEffectInstance(effectSupplier.get(), durationTicks, amplifier, false, true, true);
        }
    }

    /** Metadata, tooltip contract, particle colors, sound accent, and heroic buffs for Boss 5 & Boss 6 trophies. */
    public enum BossTrophyV5Type {
        EMPRESS_OBSIDIAN_DIADEM(
                EMPRESS_OBSIDIAN_DIADEM_ID,
                ABYSSAL_OBSIDIAN_EMPRESS,
                "mega_obsidian_empress_palace",
                ChatFormatting.DARK_PURPLE,
                ChatFormatting.LIGHT_PURPLE,
                0xA832F4,
                0xF25CA8,
                1.12F,
                "Trophy of the Abyssal Obsidian Empress, claimed from the Obsidian Empress Palace.",
                "Fanfare Buff: Night Vision (45s), Speed II & Strength II (30s).",
                "Right-click to invoke the imperial obsidian fanfare (60s cooldown).",
                "The Empress Obsidian Diadem crowns you with imperial nocturnal might!",
                List.of(
                        new TrophyBuffSpec("night_vision", () -> MobEffects.NIGHT_VISION, SECONDARY_BUFF_TICKS, 0),
                        new TrophyBuffSpec("speed", () -> MobEffects.SPEED, PRIMARY_BUFF_TICKS, 1),
                        new TrophyBuffSpec("strength", () -> MobEffects.STRENGTH, PRIMARY_BUFF_TICKS, 1)
                )
        ),
        COLOSSUS_VULCAN_HEART(
                COLOSSUS_VULCAN_HEART_ID,
                VULCANIZED_TITAN_COLOSSUS,
                "mega_vulcanized_titan_foundry",
                ChatFormatting.RED,
                ChatFormatting.GOLD,
                0xF25824,
                0xFFB838,
                0.88F,
                "Trophy of the Vulcanized Titan Colossus, forged in the Vulcanized Titan Foundry.",
                "Fanfare Buff: Fire Resistance (60s), Resistance II (30s) & Absorption III (45s).",
                "Right-click to ignite the volcanic titan fanfare (60s cooldown).",
                "The Colossus Vulcan Heart surges with unstoppable tectonic resilience!",
                List.of(
                        new TrophyBuffSpec("fire_resistance", () -> MobEffects.FIRE_RESISTANCE, 1_200, 0),
                        new TrophyBuffSpec("resistance", () -> MobEffects.RESISTANCE, PRIMARY_BUFF_TICKS, 1),
                        new TrophyBuffSpec("absorption", () -> MobEffects.ABSORPTION, SECONDARY_BUFF_TICKS, 2)
                )
        );

        private final String itemId;
        private final String bossEntityId;
        private final String megaDungeonId;
        private final ChatFormatting loreColor;
        private final ChatFormatting buffColor;
        private final int primaryDustRgb;
        private final int secondaryDustRgb;
        private final float chimePitch;
        private final String fallbackLore;
        private final String fallbackBuff;
        private final String fallbackUse;
        private final String fallbackFanfare;
        private final List<TrophyBuffSpec> buffs;

        BossTrophyV5Type(
                String itemId,
                String bossEntityId,
                String megaDungeonId,
                ChatFormatting loreColor,
                ChatFormatting buffColor,
                int primaryDustRgb,
                int secondaryDustRgb,
                float chimePitch,
                String fallbackLore,
                String fallbackBuff,
                String fallbackUse,
                String fallbackFanfare,
                List<TrophyBuffSpec> buffs
        ) {
            this.itemId = itemId;
            this.bossEntityId = bossEntityId;
            this.megaDungeonId = megaDungeonId;
            this.loreColor = loreColor;
            this.buffColor = buffColor;
            this.primaryDustRgb = primaryDustRgb;
            this.secondaryDustRgb = secondaryDustRgb;
            this.chimePitch = chimePitch;
            this.fallbackLore = fallbackLore;
            this.fallbackBuff = fallbackBuff;
            this.fallbackUse = fallbackUse;
            this.fallbackFanfare = fallbackFanfare;
            this.buffs = buffs;
        }

        public String itemId() {
            return itemId;
        }

        public String bossEntityId() {
            return bossEntityId;
        }

        public String megaDungeonId() {
            return megaDungeonId;
        }

        public ChatFormatting loreColor() {
            return loreColor;
        }

        public ChatFormatting buffColor() {
            return buffColor;
        }

        public int primaryDustRgb() {
            return primaryDustRgb;
        }

        public int secondaryDustRgb() {
            return secondaryDustRgb;
        }

        public float chimePitch() {
            return chimePitch;
        }

        public String loreKey() {
            return "tooltip.latexcraft." + itemId + ".lore";
        }

        public String buffKey() {
            return "tooltip.latexcraft." + itemId + ".buff";
        }

        public String useKey() {
            return "tooltip.latexcraft." + itemId + ".use";
        }

        public String fanfareMessageKey() {
            return "message.latexcraft.trophy." + itemId + ".fanfare";
        }

        public String fallbackLore() {
            return fallbackLore;
        }

        public String fallbackBuff() {
            return fallbackBuff;
        }

        public String fallbackUse() {
            return fallbackUse;
        }

        public String fallbackFanfare() {
            return fallbackFanfare;
        }

        public List<TrophyBuffSpec> buffs() {
            return buffs;
        }

        public int cooldownTicks() {
            return TROPHY_COOLDOWN_TICKS;
        }

        private SoundEvent resolveAccentSound() {
            return this == EMPRESS_OBSIDIAN_DIADEM
                    ? ModSoundsV2.DIM_CRYSTAL_CHIME.get()
                    : ModSoundsV2.JUGGERNAUT_SLAM.get();
        }

        private ParticleOptions resolveAccentParticle() {
            return this == EMPRESS_OBSIDIAN_DIADEM
                    ? ParticleTypes.END_ROD
                    : ParticleTypes.FLAME;
        }
    }

    /**
     * Reusable fire-resistant {@link Rarity#EPIC} V5 boss trophy relic with glint foil and
     * zero-allocation double-ringed fanfare halo.
     */
    public static class BossTrophyV5Item extends Item {
        private final BossTrophyV5Type trophyType;

        public BossTrophyV5Item(Item.Properties properties, BossTrophyV5Type trophyType) {
            super(properties);
            this.trophyType = Objects.requireNonNull(trophyType, "trophyType must not be null");
        }

        public static Item.Properties applyProperties(Item.Properties properties) {
            return properties
                    .stacksTo(1)
                    .rarity(Rarity.EPIC)
                    .fireResistant();
        }

        public BossTrophyV5Type getTrophyType() {
            return trophyType;
        }

        @Override
        public boolean isFoil(ItemStack stack) {
            return true;
        }

        @Override
        public InteractionResult use(Level level, Player player, InteractionHand hand) {
            ItemStack stack = player.getItemInHand(hand);
            if (player.getCooldowns().isOnCooldown(stack)) {
                return InteractionResult.PASS;
            }

            if (level instanceof ServerLevel serverLevel) {
                for (TrophyBuffSpec buff : trophyType.buffs()) {
                    player.addEffect(buff.createInstance());
                }

                serverLevel.playSound(
                        null,
                        player.getX(),
                        player.getY(),
                        player.getZ(),
                        SoundEvents.UI_TOAST_CHALLENGE_COMPLETE,
                        SoundSource.PLAYERS,
                        0.85F,
                        trophyType.chimePitch()
                );
                serverLevel.playSound(
                        null,
                        player.getX(),
                        player.getY(),
                        player.getZ(),
                        trophyType.resolveAccentSound(),
                        SoundSource.PLAYERS,
                        0.72F,
                        trophyType.chimePitch()
                );

                spawnFanfareHalo(serverLevel, player, trophyType);

                player.sendOverlayMessage(Component.translatableWithFallback(
                        trophyType.fanfareMessageKey(),
                        trophyType.fallbackFanfare()
                ).withStyle(trophyType.buffColor(), ChatFormatting.BOLD));

                player.awardStat(Stats.ITEM_USED.get(this));
                player.getCooldowns().addCooldown(stack, trophyType.cooldownTicks());
            }

            return InteractionResult.SUCCESS;
        }

        /** Lazy bootstrap-safe particle cache (0 allocations per fanfare burst). */
        private static final class TrophyV5Particles {
            private static final DustParticleOptions[] PRIMARY;
            private static final DustParticleOptions[] SECONDARY;

            static {
                BossTrophyV5Type[] values = BossTrophyV5Type.values();
                PRIMARY = new DustParticleOptions[values.length];
                SECONDARY = new DustParticleOptions[values.length];
                for (int i = 0; i < values.length; i++) {
                    PRIMARY[i] = new DustParticleOptions(values[i].primaryDustRgb(), 1.35F);
                    SECONDARY[i] = new DustParticleOptions(values[i].secondaryDustRgb(), 1.15F);
                }
            }

            static DustParticleOptions primary(BossTrophyV5Type type) {
                return PRIMARY[type.ordinal()];
            }

            static DustParticleOptions secondary(BossTrophyV5Type type) {
                return SECONDARY[type.ordinal()];
            }
        }

        private static void spawnFanfareHalo(ServerLevel level, Player player, BossTrophyV5Type type) {
            DustParticleOptions primary = TrophyV5Particles.primary(type);
            DustParticleOptions secondary = TrophyV5Particles.secondary(type);
            ParticleOptions accent = type.resolveAccentParticle();

            double baseY = player.getY() + 1.05;
            int ringSteps = 20;
            for (int i = 0; i < ringSteps; i++) {
                double angle = (Math.PI * 2.0 * i) / ringSteps;
                double radius = 1.25;
                double px = player.getX() + Math.cos(angle) * radius;
                double pz = player.getZ() + Math.sin(angle) * radius;
                double py = baseY + Math.sin(angle * 2.0) * 0.25;
                level.sendParticles(
                        (i & 1) == 0 ? primary : secondary,
                        px,
                        py,
                        pz,
                        2,
                        0.06,
                        0.08,
                        0.06,
                        0.02
                );
                if (i % 4 == 0) {
                    level.sendParticles(accent, px, py + 0.35, pz, 1, 0.08, 0.14, 0.08, 0.03);
                }
            }
        }

        @Override
        @SuppressWarnings("deprecation")
        public void appendHoverText(
                ItemStack stack,
                TooltipContext context,
                TooltipDisplay tooltipDisplay,
                Consumer<Component> tooltipAdder,
                TooltipFlag flag
        ) {
            super.appendHoverText(stack, context, tooltipDisplay, tooltipAdder, flag);
            tooltipAdder.accept(Component.translatableWithFallback(
                    trophyType.loreKey(),
                    trophyType.fallbackLore()
            ).withStyle(trophyType.loreColor(), ChatFormatting.ITALIC));
            tooltipAdder.accept(Component.translatableWithFallback(
                    trophyType.buffKey(),
                    trophyType.fallbackBuff()
            ).withStyle(trophyType.buffColor()));
            tooltipAdder.accept(Component.translatableWithFallback(
                    trophyType.useKey(),
                    trophyType.fallbackUse()
            ).withStyle(ChatFormatting.GRAY));
        }
    }
}
