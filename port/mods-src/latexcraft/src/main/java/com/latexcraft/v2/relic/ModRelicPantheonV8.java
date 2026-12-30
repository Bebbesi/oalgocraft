package com.latexcraft.v2.relic;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v2.relic.RelicPedestalV8Block.PedestalV8Variant;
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
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.common.NeoForge;
import net.neoforged.neoforge.registries.DeferredBlock;
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;
import org.jspecify.annotations.Nullable;

/**
 * Standalone Wave v1.0.66 (V8 — "The Grand Sovereign Apotheosis") Pantheon Arsenal registry
 * completing **10/10 Boss Weapons, 10/10 Boss Charms, 10/10 Boss Trophies, 10/10 Sculpted 3D
 * Pedestals &amp; 10/10 Boss Catalysts**:
 * <ul>
 *   <li>2 Signature Boss Weapons: {@code archon_eclipse_scythe} &amp; {@code hydra_velvet_glaive}</li>
 *   <li>2 Boss Relic Charms: {@code archon_eclipse_charm} &amp; {@code hydra_regeneration_charm}</li>
 *   <li>2 Apex Boss Trophies: {@code archon_eclipse_halo} &amp; {@code hydra_velvet_crown}</li>
 *   <li>2 Sculpted 3D Pedestals: {@code archon_halo_pedestal} &amp; {@code hydra_crown_pedestal}</li>
 *   <li>2 Boss Summoning Catalysts: {@code archon_eclipse_seal} &amp; {@code hydra_abyss_chalice}</li>
 * </ul>
 *
 * <p>Strictly dedicated-server safe: zero client imports, zero direct Curios API bytecode refs,
 * zero static entity/level maps, and zero shared-file edits.
 */
public final class ModRelicPantheonV8 {

    public static final String MOD_ID = ModIdsV2.MOD_ID;

    // Boss 9 & Boss 10 entity IDs
    public static final String OBSIDIAN_ECLIPSE_ARCHON = "obsidian_eclipse_archon";
    public static final String VELVET_ABYSS_HYDRA_QUEEN = "velvet_abyss_hydra_queen";

    // 2 Signature Boss Weapons (Weapons #9 & #10)
    public static final String ARCHON_ECLIPSE_SCYTHE_ID = "archon_eclipse_scythe";
    public static final String HYDRA_VELVET_GLAIVE_ID = "hydra_velvet_glaive";

    // 2 Boss Relic Charms (Charms #9 & #10)
    public static final String ARCHON_ECLIPSE_CHARM_ID = "archon_eclipse_charm";
    public static final String HYDRA_REGENERATION_CHARM_ID = "hydra_regeneration_charm";

    // 2 Apex Boss Trophies (Trophies #9 & #10)
    public static final String ARCHON_ECLIPSE_HALO_ID = "archon_eclipse_halo";
    public static final String HYDRA_VELVET_CROWN_ID = "hydra_velvet_crown";

    // 2 Sculpted 3D Boss Trophy Pedestals (Pedestals #9 & #10)
    public static final String ARCHON_HALO_PEDESTAL_ID = "archon_halo_pedestal";
    public static final String HYDRA_CROWN_PEDESTAL_ID = "hydra_crown_pedestal";

    // 2 Craftable Boss Summoning Catalysts (Catalysts #9 & #10)
    public static final String ARCHON_ECLIPSE_SEAL_ID = "archon_eclipse_seal";
    public static final String HYDRA_ABYSS_CHALICE_ID = "hydra_abyss_chalice";

    public static final List<String> WEAPON_V8_IDS = List.of(
            ARCHON_ECLIPSE_SCYTHE_ID,
            HYDRA_VELVET_GLAIVE_ID
    );

    public static final List<String> CHARM_V8_IDS = List.of(
            ARCHON_ECLIPSE_CHARM_ID,
            HYDRA_REGENERATION_CHARM_ID
    );

    public static final List<String> TROPHY_V8_IDS = List.of(
            ARCHON_ECLIPSE_HALO_ID,
            HYDRA_VELVET_CROWN_ID
    );

    public static final List<String> PEDESTAL_V8_IDS = List.of(
            ARCHON_HALO_PEDESTAL_ID,
            HYDRA_CROWN_PEDESTAL_ID
    );

    public static final List<String> CATALYST_V8_IDS = List.of(
            ARCHON_ECLIPSE_SEAL_ID,
            HYDRA_ABYSS_CHALICE_ID
    );

    public static final List<String> ALL_ITEM_IDS = List.of(
            ARCHON_ECLIPSE_SCYTHE_ID,
            HYDRA_VELVET_GLAIVE_ID,
            ARCHON_ECLIPSE_CHARM_ID,
            HYDRA_REGENERATION_CHARM_ID,
            ARCHON_ECLIPSE_HALO_ID,
            HYDRA_VELVET_CROWN_ID,
            ARCHON_HALO_PEDESTAL_ID,
            HYDRA_CROWN_PEDESTAL_ID,
            ARCHON_ECLIPSE_SEAL_ID,
            HYDRA_ABYSS_CHALICE_ID
    );

    public static final List<String> ALL_BLOCK_IDS = PEDESTAL_V8_IDS;

    public static final Map<String, String> BOSS_TO_TROPHY_V8_ID = Map.of(
            OBSIDIAN_ECLIPSE_ARCHON, ARCHON_ECLIPSE_HALO_ID,
            VELVET_ABYSS_HYDRA_QUEEN, HYDRA_VELVET_CROWN_ID
    );

    public static final Map<String, String> WEAPON_TO_TROPHY_V8_ID = Map.of(
            ARCHON_ECLIPSE_SCYTHE_ID, ARCHON_ECLIPSE_HALO_ID,
            HYDRA_VELVET_GLAIVE_ID, HYDRA_VELVET_CROWN_ID
    );

    public static final Map<String, String> CHARM_TO_TROPHY_V8_ID = Map.of(
            ARCHON_ECLIPSE_CHARM_ID, ARCHON_ECLIPSE_HALO_ID,
            HYDRA_REGENERATION_CHARM_ID, HYDRA_VELVET_CROWN_ID
    );

    public static final Map<String, String> PEDESTAL_TO_TROPHY_V8_ID = Map.of(
            ARCHON_HALO_PEDESTAL_ID, ARCHON_ECLIPSE_HALO_ID,
            HYDRA_CROWN_PEDESTAL_ID, HYDRA_VELVET_CROWN_ID
    );

    public static final Map<String, String> CATALYST_TO_BOSS_V8_ID = Map.of(
            ARCHON_ECLIPSE_SEAL_ID, OBSIDIAN_ECLIPSE_ARCHON,
            HYDRA_ABYSS_CHALICE_ID, VELVET_ABYSS_HYDRA_QUEEN
    );

    public static final int TROPHY_COOLDOWN_TICKS = 1_200;
    public static final int PRIMARY_BUFF_TICKS = 600;
    public static final int SECONDARY_BUFF_TICKS = 900;
    public static final int EXTENDED_BUFF_TICKS = 1_200;

    private static volatile @Nullable RegisteredPantheonV8 registered;

    private ModRelicPantheonV8() {}

    /**
     * Registers all 10 Wave v1.0.66 Pantheon Arsenal items + 2 sculpted 3D pedestal blocks into the
     * caller-supplied DeferredRegisters and idempotently attaches {@link BossCharmEventsV8}.
     */
    public static RegisteredPantheonV8 register(
            DeferredRegister.Blocks blocks,
            DeferredRegister.Items items
    ) {
        Objects.requireNonNull(blocks, "blocks DeferredRegister must not be null");
        Objects.requireNonNull(items, "items DeferredRegister must not be null");

        // 1. 2 Signature Boss Weapons
        DeferredItem<ArchonEclipseScytheItem> archonScythe = items.registerItem(
                ARCHON_ECLIPSE_SCYTHE_ID,
                ArchonEclipseScytheItem::new,
                ArchonEclipseScytheItem::applyProperties
        );
        DeferredItem<HydraVelvetGlaiveItem> hydraGlaive = items.registerItem(
                HYDRA_VELVET_GLAIVE_ID,
                HydraVelvetGlaiveItem::new,
                HydraVelvetGlaiveItem::applyProperties
        );

        // 2. 2 Boss Relic Charms
        DeferredItem<BossRelicCharmV8Item> archonCharm = items.registerItem(
                ARCHON_ECLIPSE_CHARM_ID,
                props -> new BossRelicCharmV8Item(props, BossRelicCharmV8Type.ARCHON_ECLIPSE_CHARM),
                BossRelicCharmV8Item::applyProperties
        );
        DeferredItem<BossRelicCharmV8Item> hydraCharm = items.registerItem(
                HYDRA_REGENERATION_CHARM_ID,
                props -> new BossRelicCharmV8Item(props, BossRelicCharmV8Type.HYDRA_REGENERATION_CHARM),
                BossRelicCharmV8Item::applyProperties
        );

        // 3. 2 Apex Boss Trophies
        DeferredItem<BossTrophyV8Item> archonHalo = items.registerItem(
                ARCHON_ECLIPSE_HALO_ID,
                props -> new BossTrophyV8Item(props, BossTrophyV8Type.ARCHON_ECLIPSE_HALO),
                BossTrophyV8Item::applyProperties
        );
        DeferredItem<BossTrophyV8Item> hydraCrown = items.registerItem(
                HYDRA_VELVET_CROWN_ID,
                props -> new BossTrophyV8Item(props, BossTrophyV8Type.HYDRA_VELVET_CROWN),
                BossTrophyV8Item::applyProperties
        );

        // 4. 2 Sculpted 3D Trophy Pedestals (block + item w/ craftRemainder)
        DeferredBlock<RelicPedestalV8Block> archonPedestal = blocks.registerBlock(
                ARCHON_HALO_PEDESTAL_ID,
                props -> new RelicPedestalV8Block(props, PedestalV8Variant.ARCHON_HALO),
                props -> applyPedestalBlockProperties(props, MapColor.GOLD)
        );
        DeferredBlock<RelicPedestalV8Block> hydraPedestal = blocks.registerBlock(
                HYDRA_CROWN_PEDESTAL_ID,
                props -> new RelicPedestalV8Block(props, PedestalV8Variant.HYDRA_CROWN),
                props -> applyPedestalBlockProperties(props, MapColor.COLOR_MAGENTA)
        );

        DeferredItem<RelicPedestalV8BlockItem> archonPedestalItem = registerPedestalItem(
                items, ARCHON_HALO_PEDESTAL_ID, archonPedestal, PedestalV8Variant.ARCHON_HALO
        );
        DeferredItem<RelicPedestalV8BlockItem> hydraPedestalItem = registerPedestalItem(
                items, HYDRA_CROWN_PEDESTAL_ID, hydraPedestal, PedestalV8Variant.HYDRA_CROWN
        );

        // 5. 2 Boss Summoning Catalysts
        DeferredItem<BossCatalystV8Item> archonSeal = items.registerItem(
                ARCHON_ECLIPSE_SEAL_ID,
                props -> new BossCatalystV8Item(props, BossCatalystV8Type.ARCHON_ECLIPSE_SEAL),
                BossCatalystV8Item::applyProperties
        );
        DeferredItem<BossCatalystV8Item> hydraChalice = items.registerItem(
                HYDRA_ABYSS_CHALICE_ID,
                props -> new BossCatalystV8Item(props, BossCatalystV8Type.HYDRA_ABYSS_CHALICE),
                BossCatalystV8Item::applyProperties
        );

        registerEvents(NeoForge.EVENT_BUS);

        RegisteredPantheonV8 bundle = new RegisteredPantheonV8(
                archonScythe,
                hydraGlaive,
                archonCharm,
                hydraCharm,
                archonHalo,
                hydraCrown,
                archonPedestal,
                hydraPedestal,
                archonPedestalItem,
                hydraPedestalItem,
                archonSeal,
                hydraChalice
        );
        registered = bundle;
        return bundle;
    }

    public static void registerEvents(IEventBus gameEventBus) {
        BossCharmEventsV8.register(gameEventBus);
    }

    public static @Nullable RegisteredPantheonV8 getRegistered() {
        return registered;
    }

    /** Resolves the V8 boss trophy item returned when unmounting a placed V8 pedestal. */
    static @Nullable Item resolveTrophyItemForVariant(PedestalV8Variant variant) {
        RegisteredPantheonV8 reg = registered;
        if (reg == null || variant == null) {
            return null;
        }
        return switch (variant) {
            case ARCHON_HALO -> reg.archonEclipseHalo().isBound()
                    ? reg.archonEclipseHalo().get() : null;
            case HYDRA_CROWN -> reg.hydraVelvetCrown().isBound()
                    ? reg.hydraVelvetCrown().get() : null;
        };
    }

    private static DeferredItem<RelicPedestalV8BlockItem> registerPedestalItem(
            DeferredRegister.Items items,
            String id,
            DeferredBlock<RelicPedestalV8Block> blockHolder,
            PedestalV8Variant variant
    ) {
        return items.registerItem(
                id,
                props -> new RelicPedestalV8BlockItem(blockHolder.get(), props, variant),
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

    public static BlockBehaviour.Properties applyPedestalBlockProperties(
            BlockBehaviour.Properties props,
            MapColor mapColor
    ) {
        return props
                .mapColor(mapColor)
                .strength(4.5F, 24.0F)
                .requiresCorrectToolForDrops()
                .noOcclusion()
                .lightLevel(state -> RelicPedestalV8Block.LIGHT_LEVEL)
                .sound(BlockSoundSets.BASALT)
                .isRedstoneConductor((state, level, pos) -> false)
                .isSuffocating((state, level, pos) -> false)
                .isViewBlocking((state, level, pos, aabb) -> false);
    }

    /** Complete holder bundle returned by {@link #register(DeferredRegister.Blocks, DeferredRegister.Items)}. */
    public record RegisteredPantheonV8(
            DeferredItem<ArchonEclipseScytheItem> archonEclipseScythe,
            DeferredItem<HydraVelvetGlaiveItem> hydraVelvetGlaive,
            DeferredItem<BossRelicCharmV8Item> archonEclipseCharm,
            DeferredItem<BossRelicCharmV8Item> hydraRegenerationCharm,
            DeferredItem<BossTrophyV8Item> archonEclipseHalo,
            DeferredItem<BossTrophyV8Item> hydraVelvetCrown,
            DeferredBlock<RelicPedestalV8Block> archonHaloPedestal,
            DeferredBlock<RelicPedestalV8Block> hydraCrownPedestal,
            DeferredItem<RelicPedestalV8BlockItem> archonHaloPedestalItem,
            DeferredItem<RelicPedestalV8BlockItem> hydraCrownPedestalItem,
            DeferredItem<BossCatalystV8Item> archonEclipseSeal,
            DeferredItem<BossCatalystV8Item> hydraAbyssChalice
    ) {
        public List<DeferredItem<? extends Item>> allItems() {
            return List.of(
                    archonEclipseScythe,
                    hydraVelvetGlaive,
                    archonEclipseCharm,
                    hydraRegenerationCharm,
                    archonEclipseHalo,
                    hydraVelvetCrown,
                    archonHaloPedestalItem,
                    hydraCrownPedestalItem,
                    archonEclipseSeal,
                    hydraAbyssChalice
            );
        }

        public List<DeferredBlock<RelicPedestalV8Block>> allPedestalBlocks() {
            return List.of(archonHaloPedestal, hydraCrownPedestal);
        }
    }

    /** Pure-Java descriptor for a status effect applied on V8 trophy fanfare activation. */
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

    /** Metadata, tooltip contract, particle colors, sound accent, and heroic buffs for Boss 9 &amp; Boss 10 trophies. */
    public enum BossTrophyV8Type {
        ARCHON_ECLIPSE_HALO(
                ARCHON_ECLIPSE_HALO_ID,
                OBSIDIAN_ECLIPSE_ARCHON,
                "mega_obsidian_eclipse_citadel",
                ChatFormatting.GOLD,
                ChatFormatting.LIGHT_PURPLE,
                PantheonV8Math.SCYTHE_GOLD_RGB,
                PantheonV8Math.SCYTHE_VIOLET_RGB,
                1.10F,
                "Trophy of the Obsidian Eclipse Archon, claimed from the Obsidian Eclipse Citadel.",
                "Fanfare Buff: Slow Falling (60s), Speed II & Night Vision (45s), Strength II (30s).",
                "Right-click to unleash the eclipse twilight fanfare (60s cooldown).",
                "The Archon Eclipse Halo blazes with gilded twilight sovereignty!",
                List.of(
                        new TrophyBuffSpec("slow_falling", () -> MobEffects.SLOW_FALLING, EXTENDED_BUFF_TICKS, 0),
                        new TrophyBuffSpec("speed", () -> MobEffects.SPEED, SECONDARY_BUFF_TICKS, 1),
                        new TrophyBuffSpec("night_vision", () -> MobEffects.NIGHT_VISION, SECONDARY_BUFF_TICKS, 0),
                        new TrophyBuffSpec("strength", () -> MobEffects.STRENGTH, PRIMARY_BUFF_TICKS, 1)
                )
        ),
        HYDRA_VELVET_CROWN(
                HYDRA_VELVET_CROWN_ID,
                VELVET_ABYSS_HYDRA_QUEEN,
                "mega_velvet_abyss_sanctum",
                ChatFormatting.LIGHT_PURPLE,
                ChatFormatting.AQUA,
                PantheonV8Math.GLAIVE_VELVET_RGB,
                PantheonV8Math.GLAIVE_CYAN_RGB,
                0.96F,
                "Trophy of the Velvet Abyss Hydra Queen, claimed from the Velvet Abyss Sanctum.",
                "Fanfare Buff: Water Breathing (60s), Regeneration II, Resistance & Absorption III (45s).",
                "Right-click to invoke the primordial hydra fanfare (60s cooldown).",
                "The Hydra Velvet Crown surges with undying abyssal majesty!",
                List.of(
                        new TrophyBuffSpec("water_breathing", () -> MobEffects.WATER_BREATHING, EXTENDED_BUFF_TICKS, 0),
                        new TrophyBuffSpec("regeneration", () -> MobEffects.REGENERATION, SECONDARY_BUFF_TICKS, 1),
                        new TrophyBuffSpec("resistance", () -> MobEffects.RESISTANCE, SECONDARY_BUFF_TICKS, 0),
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

        BossTrophyV8Type(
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
            return this == ARCHON_ECLIPSE_HALO
                    ? ModSoundsV2.V7_WRAITH_CHIME.get()
                    : ModSoundsV2.V6_BEHEMOTH_WHIRLPOOL.get();
        }

        private ParticleOptions resolveAccentParticle() {
            return this == ARCHON_ECLIPSE_HALO
                    ? ParticleTypes.END_ROD
                    : ParticleTypes.BUBBLE_POP;
        }
    }

    /** Metadata for the 2 Wave v1.0.66 Boss Summoning Catalysts (Boss 9 &amp; Boss 10). */
    public enum BossCatalystV8Type {
        ARCHON_ECLIPSE_SEAL(
                ARCHON_ECLIPSE_SEAL_ID,
                OBSIDIAN_ECLIPSE_ARCHON,
                ChatFormatting.GOLD,
                "Gilded obsidian astrolabe seal vibrating with eclipsed twilight gravity.",
                "Offer at a Sovereign Summoning Altar in the Latex Dimension to summon the Obsidian Eclipse Archon."
        ),
        HYDRA_ABYSS_CHALICE(
                HYDRA_ABYSS_CHALICE_ID,
                VELVET_ABYSS_HYDRA_QUEEN,
                ChatFormatting.LIGHT_PURPLE,
                "Ornate velvet-obsidian chalice brimming with glowing tri-elemental abyssal nectar.",
                "Offer at a Sovereign Summoning Altar in the Latex Dimension to summon the Velvet Abyss Hydra Queen."
        );

        private final String itemId;
        private final String bossEntityId;
        private final ChatFormatting chatColor;
        private final String fallbackLore;
        private final String fallbackUsage;

        BossCatalystV8Type(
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

    /** Fire-resistant Epic Foil Boss Summoning Catalyst item for Boss 9 &amp; Boss 10. */
    public static class BossCatalystV8Item extends Item {
        private final BossCatalystV8Type catalystType;

        public BossCatalystV8Item(Item.Properties properties, BossCatalystV8Type catalystType) {
            super(properties);
            this.catalystType = Objects.requireNonNull(catalystType, "catalystType must not be null");
        }

        public static Item.Properties applyProperties(Item.Properties properties) {
            return properties
                    .stacksTo(16)
                    .rarity(Rarity.EPIC)
                    .fireResistant();
        }

        public BossCatalystV8Type getCatalystType() {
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

    /** Fire-resistant Epic Foil V8 boss trophy relic with zero-GC double-ringed fanfare halo. */
    public static class BossTrophyV8Item extends Item {
        private final BossTrophyV8Type trophyType;

        public BossTrophyV8Item(Item.Properties properties, BossTrophyV8Type trophyType) {
            super(properties);
            this.trophyType = Objects.requireNonNull(trophyType, "trophyType must not be null");
        }

        public static Item.Properties applyProperties(Item.Properties properties) {
            return properties
                    .stacksTo(1)
                    .rarity(Rarity.EPIC)
                    .fireResistant();
        }

        public BossTrophyV8Type getTrophyType() {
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

        private static final class TrophyV8Particles {
            private static final DustParticleOptions[] PRIMARY;
            private static final DustParticleOptions[] SECONDARY;

            static {
                BossTrophyV8Type[] values = BossTrophyV8Type.values();
                PRIMARY = new DustParticleOptions[values.length];
                SECONDARY = new DustParticleOptions[values.length];
                for (int i = 0; i < values.length; i++) {
                    PRIMARY[i] = new DustParticleOptions(values[i].primaryDustRgb(), 1.35F);
                    SECONDARY[i] = new DustParticleOptions(values[i].secondaryDustRgb(), 1.15F);
                }
            }

            static DustParticleOptions primary(BossTrophyV8Type type) {
                return PRIMARY[type.ordinal()];
            }

            static DustParticleOptions secondary(BossTrophyV8Type type) {
                return SECONDARY[type.ordinal()];
            }
        }

        private static void spawnFanfareHalo(ServerLevel level, Player player, BossTrophyV8Type type) {
            if (!level.hasNearbyAlivePlayer(player.getX(), player.getY(), player.getZ(), 64.0)) {
                return;
            }
            DustParticleOptions primary = TrophyV8Particles.primary(type);
            DustParticleOptions secondary = TrophyV8Particles.secondary(type);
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
