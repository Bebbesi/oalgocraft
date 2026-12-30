package com.latexcraft.v2.relic;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v2.relic.RelicPedestalV6Block.PedestalV6Variant;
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
 * Standalone Wave v1.0.64 (V6 — "The Centennial Sovereign") registry module for:
 * <ul>
 *   <li>2 Apex Boss Trophies: {@code behemoth_abyssal_fang} &amp; {@code matriarch_prismatic_crown}</li>
 *   <li>2 Sculpted 3D Trophy Pedestals: {@code behemoth_fang_pedestal} &amp; {@code matriarch_crown_pedestal}</li>
 *   <li>2 Boss Summoning Catalysts: {@code behemoth_trench_conch} &amp; {@code matriarch_prism_core}</li>
 *   <li>Canonical V6 Entity, Spawn Egg, and 10 Studio Mono 44.1 kHz OGG Vorbis SFX ID contracts</li>
 * </ul>
 *
 * <p>Kept strictly standalone and dedicated-server safe (zero client rendering references, zero
 * shared-file edits).
 */
public final class ModBossTrophiesV6 {

    public static final String MOD_ID = ModIdsV2.MOD_ID;

    // -------------------------------------------------------------------------
    // Canonical V6 Entity, Spawn Egg, Trophy, Pedestal, Catalyst & Sound IDs
    // -------------------------------------------------------------------------

    // 2 Dedicated Apex Bosses (Boss 7 & Boss 8 — mega-dungeon / altar exclusive, 0 wild spawns)
    public static final String ABYSSAL_TRENCH_BEHEMOTH = "abyssal_trench_behemoth";
    public static final String PRISMATIC_GEODE_MATRIARCH = "prismatic_geode_matriarch";

    // 4 Regular V6 Dimension Creatures
    public static final String ABYSSAL_SEAHORSE_DRAKE = "abyssal_seahorse_drake";
    public static final String OBSIDIAN_CAVE_CENTIPEDE = "obsidian_cave_centipede";
    public static final String VELVET_TENTACLE_MIMIC = "velvet_tentacle_mimic";
    public static final String CRYSTAL_MANTIS_STALKER = "crystal_mantis_stalker";

    public static final List<String> BOSS_V6_ENTITY_IDS = List.of(
            ABYSSAL_TRENCH_BEHEMOTH,
            PRISMATIC_GEODE_MATRIARCH
    );

    public static final List<String> REGULAR_V6_ENTITY_IDS = List.of(
            ABYSSAL_SEAHORSE_DRAKE,
            OBSIDIAN_CAVE_CENTIPEDE,
            VELVET_TENTACLE_MIMIC,
            CRYSTAL_MANTIS_STALKER
    );

    public static final List<String> ALL_V6_ENTITY_IDS = List.of(
            ABYSSAL_TRENCH_BEHEMOTH,
            PRISMATIC_GEODE_MATRIARCH,
            ABYSSAL_SEAHORSE_DRAKE,
            OBSIDIAN_CAVE_CENTIPEDE,
            VELVET_TENTACLE_MIMIC,
            CRYSTAL_MANTIS_STALKER
    );

    public static final List<String> ALL_V6_SPAWN_EGG_IDS = ALL_V6_ENTITY_IDS.stream()
            .map(id -> id + "_spawn_egg")
            .toList();

    // 2 Apex Epic Foil Boss Trophies
    public static final String BEHEMOTH_ABYSSAL_FANG_ID = "behemoth_abyssal_fang";
    public static final String MATRIARCH_PRISMATIC_CROWN_ID = "matriarch_prismatic_crown";

    public static final List<String> TROPHY_V6_IDS = List.of(
            BEHEMOTH_ABYSSAL_FANG_ID,
            MATRIARCH_PRISMATIC_CROWN_ID
    );

    public static final Map<String, String> BOSS_TO_TROPHY_V6_ID = Map.of(
            ABYSSAL_TRENCH_BEHEMOTH, BEHEMOTH_ABYSSAL_FANG_ID,
            PRISMATIC_GEODE_MATRIARCH, MATRIARCH_PRISMATIC_CROWN_ID
    );

    // 2 Sculpted 3D Boss Trophy Pedestals
    public static final String BEHEMOTH_FANG_PEDESTAL_ID = "behemoth_fang_pedestal";
    public static final String MATRIARCH_CROWN_PEDESTAL_ID = "matriarch_crown_pedestal";

    public static final List<String> PEDESTAL_V6_IDS = List.of(
            BEHEMOTH_FANG_PEDESTAL_ID,
            MATRIARCH_CROWN_PEDESTAL_ID
    );

    public static final Map<String, String> PEDESTAL_TO_TROPHY_V6_ID = Map.of(
            BEHEMOTH_FANG_PEDESTAL_ID, BEHEMOTH_ABYSSAL_FANG_ID,
            MATRIARCH_CROWN_PEDESTAL_ID, MATRIARCH_PRISMATIC_CROWN_ID
    );

    // 2 Craftable Boss Summoning Catalysts (Boss 7 & Boss 8)
    public static final String BEHEMOTH_TRENCH_CONCH_ID = "behemoth_trench_conch";
    public static final String MATRIARCH_PRISM_CORE_ID = "matriarch_prism_core";

    public static final List<String> CATALYST_V6_IDS = List.of(
            BEHEMOTH_TRENCH_CONCH_ID,
            MATRIARCH_PRISM_CORE_ID
    );

    public static final Map<String, String> CATALYST_TO_BOSS_V6_ID = Map.of(
            BEHEMOTH_TRENCH_CONCH_ID, ABYSSAL_TRENCH_BEHEMOTH,
            MATRIARCH_PRISM_CORE_ID, PRISMATIC_GEODE_MATRIARCH
    );

    // 10 Studio Mono 44.1 kHz OGG Vorbis V6 Sound Events (OpenAL-safe volumes <= 1.0)
    public static final String V6_BEHEMOTH_ROAR = "v6_behemoth_roar";
    public static final String V6_BEHEMOTH_SONAR = "v6_behemoth_sonar";
    public static final String V6_BEHEMOTH_WHIRLPOOL = "v6_behemoth_whirlpool";
    public static final String V6_MATRIARCH_ROAR = "v6_matriarch_roar";
    public static final String V6_MATRIARCH_BEAM = "v6_matriarch_beam";
    public static final String V6_MATRIARCH_SPIKES = "v6_matriarch_spikes";
    public static final String V6_SEAHORSE_CHIME = "v6_seahorse_chime";
    public static final String V6_CENTIPEDE_SKITTER = "v6_centipede_skitter";
    public static final String V6_MIMIC_AMBUSH = "v6_mimic_ambush";
    public static final String V6_MANTIS_SLASH = "v6_mantis_slash";

    public static final List<String> ALL_V6_SOUND_IDS = List.of(
            V6_BEHEMOTH_ROAR,
            V6_BEHEMOTH_SONAR,
            V6_BEHEMOTH_WHIRLPOOL,
            V6_MATRIARCH_ROAR,
            V6_MATRIARCH_BEAM,
            V6_MATRIARCH_SPIKES,
            V6_SEAHORSE_CHIME,
            V6_CENTIPEDE_SKITTER,
            V6_MIMIC_AMBUSH,
            V6_MANTIS_SLASH
    );

    public static final int TROPHY_COOLDOWN_TICKS = 1_200;
    public static final int PRIMARY_BUFF_TICKS = 600;
    public static final int SECONDARY_BUFF_TICKS = 900;
    public static final int EXTENDED_BUFF_TICKS = 1_200;

    private static volatile @Nullable RegisteredTrophiesV6 registered;

    private ModBossTrophiesV6() {}

    /**
     * Registers both V6 Apex Boss Trophies, both sculpted 3D Trophy Pedestals (block + item), and
     * both craftable Boss Summoning Catalysts into the caller-supplied DeferredRegisters.
     */
    public static RegisteredTrophiesV6 register(
            DeferredRegister.Blocks blocks,
            DeferredRegister.Items items
    ) {
        Objects.requireNonNull(blocks, "blocks DeferredRegister must not be null");
        Objects.requireNonNull(items, "items DeferredRegister must not be null");

        DeferredItem<BossTrophyV6Item> behemothFang = items.registerItem(
                BEHEMOTH_ABYSSAL_FANG_ID,
                props -> new BossTrophyV6Item(props, BossTrophyV6Type.BEHEMOTH_ABYSSAL_FANG),
                BossTrophyV6Item::applyProperties
        );
        DeferredItem<BossTrophyV6Item> matriarchCrown = items.registerItem(
                MATRIARCH_PRISMATIC_CROWN_ID,
                props -> new BossTrophyV6Item(props, BossTrophyV6Type.MATRIARCH_PRISMATIC_CROWN),
                BossTrophyV6Item::applyProperties
        );

        DeferredBlock<RelicPedestalV6Block> behemothPedestal = blocks.registerBlock(
                BEHEMOTH_FANG_PEDESTAL_ID,
                props -> new RelicPedestalV6Block(props, PedestalV6Variant.BEHEMOTH_FANG),
                props -> applyPedestalBlockProperties(props, MapColor.COLOR_CYAN)
        );
        DeferredBlock<RelicPedestalV6Block> matriarchPedestal = blocks.registerBlock(
                MATRIARCH_CROWN_PEDESTAL_ID,
                props -> new RelicPedestalV6Block(props, PedestalV6Variant.MATRIARCH_CROWN),
                props -> applyPedestalBlockProperties(props, MapColor.COLOR_MAGENTA)
        );

        DeferredItem<RelicPedestalV6BlockItem> behemothPedestalItem = registerPedestalItem(
                items, BEHEMOTH_FANG_PEDESTAL_ID, behemothPedestal, PedestalV6Variant.BEHEMOTH_FANG
        );
        DeferredItem<RelicPedestalV6BlockItem> matriarchPedestalItem = registerPedestalItem(
                items, MATRIARCH_CROWN_PEDESTAL_ID, matriarchPedestal, PedestalV6Variant.MATRIARCH_CROWN
        );

        DeferredItem<BossCatalystV6Item> behemothConch = items.registerItem(
                BEHEMOTH_TRENCH_CONCH_ID,
                props -> new BossCatalystV6Item(props, BossCatalystV6Type.BEHEMOTH_TRENCH_CONCH),
                BossCatalystV6Item::applyProperties
        );
        DeferredItem<BossCatalystV6Item> matriarchCore = items.registerItem(
                MATRIARCH_PRISM_CORE_ID,
                props -> new BossCatalystV6Item(props, BossCatalystV6Type.MATRIARCH_PRISM_CORE),
                BossCatalystV6Item::applyProperties
        );

        RegisteredTrophiesV6 bundle = new RegisteredTrophiesV6(
                behemothFang,
                matriarchCrown,
                behemothPedestal,
                matriarchPedestal,
                behemothPedestalItem,
                matriarchPedestalItem,
                behemothConch,
                matriarchCore
        );
        registered = bundle;
        return bundle;
    }

    public static @Nullable RegisteredTrophiesV6 getRegistered() {
        return registered;
    }

    /** Resolves the V6 boss trophy item returned when unmounting a placed V6 pedestal. */
    static @Nullable Item resolveTrophyItemForVariant(PedestalV6Variant variant) {
        RegisteredTrophiesV6 reg = registered;
        if (reg == null || variant == null) {
            return null;
        }
        return switch (variant) {
            case BEHEMOTH_FANG -> reg.behemothAbyssalFang().isBound()
                    ? reg.behemothAbyssalFang().get() : null;
            case MATRIARCH_CROWN -> reg.matriarchPrismaticCrown().isBound()
                    ? reg.matriarchPrismaticCrown().get() : null;
        };
    }

    private static DeferredItem<RelicPedestalV6BlockItem> registerPedestalItem(
            DeferredRegister.Items items,
            String id,
            DeferredBlock<RelicPedestalV6Block> blockHolder,
            PedestalV6Variant variant
    ) {
        return items.registerItem(
                id,
                props -> new RelicPedestalV6BlockItem(blockHolder.get(), props, variant),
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

    /** Shared MC 26.4 block properties matching V3/V5 pedestals (lightLevel = 10, non-occluding). */
    public static BlockBehaviour.Properties applyPedestalBlockProperties(
            BlockBehaviour.Properties props,
            MapColor mapColor
    ) {
        return props
                .mapColor(mapColor)
                .strength(4.5F, 24.0F)
                .requiresCorrectToolForDrops()
                .noOcclusion()
                .lightLevel(state -> RelicPedestalV6Block.LIGHT_LEVEL)
                .sound(BlockSoundSets.BASALT)
                .isRedstoneConductor((state, level, pos) -> false)
                .isSuffocating((state, level, pos) -> false)
                .isViewBlocking((state, level, pos, aabb) -> false);
    }

    /** Complete holder bundle returned by {@link #register(DeferredRegister.Blocks, DeferredRegister.Items)}. */
    public record RegisteredTrophiesV6(
            DeferredItem<BossTrophyV6Item> behemothAbyssalFang,
            DeferredItem<BossTrophyV6Item> matriarchPrismaticCrown,
            DeferredBlock<RelicPedestalV6Block> behemothFangPedestal,
            DeferredBlock<RelicPedestalV6Block> matriarchCrownPedestal,
            DeferredItem<RelicPedestalV6BlockItem> behemothFangPedestalItem,
            DeferredItem<RelicPedestalV6BlockItem> matriarchCrownPedestalItem,
            DeferredItem<BossCatalystV6Item> behemothTrenchConch,
            DeferredItem<BossCatalystV6Item> matriarchPrismCore
    ) {
        public List<DeferredItem<BossTrophyV6Item>> allTrophies() {
            return List.of(behemothAbyssalFang, matriarchPrismaticCrown);
        }

        public List<DeferredBlock<RelicPedestalV6Block>> allPedestalBlocks() {
            return List.of(behemothFangPedestal, matriarchCrownPedestal);
        }

        public List<DeferredItem<RelicPedestalV6BlockItem>> allPedestalItems() {
            return List.of(behemothFangPedestalItem, matriarchCrownPedestalItem);
        }

        public List<DeferredItem<BossCatalystV6Item>> allCatalysts() {
            return List.of(behemothTrenchConch, matriarchPrismCore);
        }
    }

    /** Pure-Java descriptor for a status effect applied on V6 trophy fanfare activation. */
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

    /** Metadata, tooltip contract, particle colors, sound accent, and heroic buffs for Boss 7 & Boss 8 trophies. */
    public enum BossTrophyV6Type {
        BEHEMOTH_ABYSSAL_FANG(
                BEHEMOTH_ABYSSAL_FANG_ID,
                ABYSSAL_TRENCH_BEHEMOTH,
                "mega_abyssal_trench_cathedral",
                ChatFormatting.AQUA,
                ChatFormatting.DARK_AQUA,
                0x2CF0E8,
                0x3866F2,
                0.92F,
                "Trophy of the Abyssal Trench Behemoth, claimed from the Abyssal Trench Cathedral.",
                "Fanfare Buff: Water Breathing (60s), Dolphin's Grace & Conduit Power (45s), Strength II (30s).",
                "Right-click to unleash the primordial trench fanfare (60s cooldown).",
                "The Behemoth Abyssal Fang surges with unstoppable deep-sea sovereignty!",
                List.of(
                        new TrophyBuffSpec("water_breathing", () -> MobEffects.WATER_BREATHING, EXTENDED_BUFF_TICKS, 0),
                        new TrophyBuffSpec("dolphins_grace", () -> MobEffects.DOLPHINS_GRACE, SECONDARY_BUFF_TICKS, 0),
                        new TrophyBuffSpec("conduit_power", () -> MobEffects.CONDUIT_POWER, SECONDARY_BUFF_TICKS, 0),
                        new TrophyBuffSpec("strength", () -> MobEffects.STRENGTH, PRIMARY_BUFF_TICKS, 1)
                )
        ),
        MATRIARCH_PRISMATIC_CROWN(
                MATRIARCH_PRISMATIC_CROWN_ID,
                PRISMATIC_GEODE_MATRIARCH,
                "mega_prismatic_geode_nexus",
                ChatFormatting.LIGHT_PURPLE,
                ChatFormatting.AQUA,
                0xD858F8,
                0x64F4FF,
                1.18F,
                "Trophy of the Prismatic Geode Matriarch, claimed from the Prismatic Geode Nexus.",
                "Fanfare Buff: Night Vision (60s), Haste II & Absorption III (45s), Regeneration II (30s).",
                "Right-click to invoke the prismatic crystal fanfare (60s cooldown).",
                "The Matriarch Prismatic Crown radiates dazzling crystalline brilliance!",
                List.of(
                        new TrophyBuffSpec("night_vision", () -> MobEffects.NIGHT_VISION, EXTENDED_BUFF_TICKS, 0),
                        new TrophyBuffSpec("haste", () -> MobEffects.HASTE, SECONDARY_BUFF_TICKS, 1),
                        new TrophyBuffSpec("absorption", () -> MobEffects.ABSORPTION, SECONDARY_BUFF_TICKS, 2),
                        new TrophyBuffSpec("regeneration", () -> MobEffects.REGENERATION, PRIMARY_BUFF_TICKS, 1)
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

        BossTrophyV6Type(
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

        public String itemId() { return itemId; }
        public String bossEntityId() { return bossEntityId; }
        public String megaDungeonId() { return megaDungeonId; }
        public ChatFormatting loreColor() { return loreColor; }
        public ChatFormatting buffColor() { return buffColor; }
        public int primaryDustRgb() { return primaryDustRgb; }
        public int secondaryDustRgb() { return secondaryDustRgb; }
        public float chimePitch() { return chimePitch; }
        public String loreKey() { return "tooltip.latexcraft." + itemId + ".lore"; }
        public String buffKey() { return "tooltip.latexcraft." + itemId + ".buff"; }
        public String useKey() { return "tooltip.latexcraft." + itemId + ".use"; }
        public String fanfareMessageKey() { return "message.latexcraft.trophy." + itemId + ".fanfare"; }
        public String fallbackLore() { return fallbackLore; }
        public String fallbackBuff() { return fallbackBuff; }
        public String fallbackUse() { return fallbackUse; }
        public String fallbackFanfare() { return fallbackFanfare; }
        public List<TrophyBuffSpec> buffs() { return buffs; }
        public int cooldownTicks() { return TROPHY_COOLDOWN_TICKS; }

        private SoundEvent resolveAccentSound() {
            return this == BEHEMOTH_ABYSSAL_FANG
                    ? ModSoundsV2.V3_AQUATIC_GLIDE_BUBBLE.get()
                    : ModSoundsV2.CRYSTAL_CLUSTER_CHIME.get();
        }

        private ParticleOptions resolveAccentParticle() {
            return this == BEHEMOTH_ABYSSAL_FANG
                    ? ParticleTypes.BUBBLE_POP
                    : ParticleTypes.END_ROD;
        }
    }

    /** Metadata for the 2 Wave v1.0.64 Boss Summoning Catalysts (Boss 7 & Boss 8). */
    public enum BossCatalystV6Type {
        BEHEMOTH_TRENCH_CONCH(
                BEHEMOTH_TRENCH_CONCH_ID,
                ABYSSAL_TRENCH_BEHEMOTH,
                ChatFormatting.AQUA,
                "Resonant abyssal trench shell echoing with the call of the deep leviathan.",
                "Offer at a Sovereign Summoning Altar in the Latex Dimension to summon the Abyssal Trench Behemoth."
        ),
        MATRIARCH_PRISM_CORE(
                MATRIARCH_PRISM_CORE_ID,
                PRISMATIC_GEODE_MATRIARCH,
                ChatFormatting.LIGHT_PURPLE,
                "Refractive amethyst geode heart humming with crystalline matriarch harmonics.",
                "Offer at a Sovereign Summoning Altar in the Latex Dimension to summon the Prismatic Geode Matriarch."
        );

        private final String itemId;
        private final String bossEntityId;
        private final ChatFormatting chatColor;
        private final String fallbackLore;
        private final String fallbackUsage;

        BossCatalystV6Type(
                String itemId,
                String bossEntityId,
                ChatFormatting chatColor,
                String fallbackLore,
                String fallbackUsage
        ) {
            this.itemId = itemId;
            this.bossEntityId = bossEntityId;
            this.chatColor = chatColor;
            this.fallbackLore = fallbackLore;
            this.fallbackUsage = fallbackUsage;
        }

        public String itemId() { return itemId; }
        public String bossEntityId() { return bossEntityId; }
        public ChatFormatting chatColor() { return chatColor; }
        public String loreKey() { return "tooltip.latexcraft." + itemId + ".lore"; }
        public String usageKey() { return "tooltip.latexcraft." + itemId + ".usage"; }
        public String fallbackLore() { return fallbackLore; }
        public String fallbackUsage() { return fallbackUsage; }
    }

    /** Fire-resistant Epic Foil Boss Summoning Catalyst item for Boss 7 & Boss 8. */
    public static class BossCatalystV6Item extends Item {
        private final BossCatalystV6Type catalystType;

        public BossCatalystV6Item(Item.Properties properties, BossCatalystV6Type catalystType) {
            super(properties);
            this.catalystType = Objects.requireNonNull(catalystType, "catalystType must not be null");
        }

        public static Item.Properties applyProperties(Item.Properties properties) {
            return properties
                    .stacksTo(16)
                    .rarity(Rarity.EPIC)
                    .fireResistant();
        }

        public BossCatalystV6Type getCatalystType() {
            return catalystType;
        }

        @Override
        public boolean isFoil(ItemStack stack) {
            return true;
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
                    catalystType.loreKey(),
                    catalystType.fallbackLore()
            ).withStyle(catalystType.chatColor(), ChatFormatting.ITALIC));
            tooltipAdder.accept(Component.translatableWithFallback(
                    catalystType.usageKey(),
                    catalystType.fallbackUsage()
            ).withStyle(ChatFormatting.GRAY));
        }
    }

    /**
     * Fire-resistant {@link Rarity#EPIC} V6 boss trophy relic with glint foil and zero-allocation
     * double-ringed fanfare halo.
     */
    public static class BossTrophyV6Item extends Item {
        private final BossTrophyV6Type trophyType;

        public BossTrophyV6Item(Item.Properties properties, BossTrophyV6Type trophyType) {
            super(properties);
            this.trophyType = Objects.requireNonNull(trophyType, "trophyType must not be null");
        }

        public static Item.Properties applyProperties(Item.Properties properties) {
            return properties
                    .stacksTo(1)
                    .rarity(Rarity.EPIC)
                    .fireResistant();
        }

        public BossTrophyV6Type getTrophyType() {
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
        private static final class TrophyV6Particles {
            private static final DustParticleOptions[] PRIMARY;
            private static final DustParticleOptions[] SECONDARY;

            static {
                BossTrophyV6Type[] values = BossTrophyV6Type.values();
                PRIMARY = new DustParticleOptions[values.length];
                SECONDARY = new DustParticleOptions[values.length];
                for (int i = 0; i < values.length; i++) {
                    PRIMARY[i] = new DustParticleOptions(values[i].primaryDustRgb(), 1.35F);
                    SECONDARY[i] = new DustParticleOptions(values[i].secondaryDustRgb(), 1.15F);
                }
            }

            static DustParticleOptions primary(BossTrophyV6Type type) {
                return PRIMARY[type.ordinal()];
            }

            static DustParticleOptions secondary(BossTrophyV6Type type) {
                return SECONDARY[type.ordinal()];
            }
        }

        private static void spawnFanfareHalo(ServerLevel level, Player player, BossTrophyV6Type type) {
            DustParticleOptions primary = TrophyV6Particles.primary(type);
            DustParticleOptions secondary = TrophyV6Particles.secondary(type);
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
                        px, py, pz,
                        2, 0.06, 0.08, 0.06, 0.02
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
