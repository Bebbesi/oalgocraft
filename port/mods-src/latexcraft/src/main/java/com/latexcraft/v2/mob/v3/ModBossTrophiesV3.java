package com.latexcraft.v2.mob.v3;

import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.ModSoundsV2;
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
import net.neoforged.neoforge.registries.DeferredItem;
import net.neoforged.neoforge.registries.DeferredRegister;

/**
 * Standalone Track E (V3) Boss Trophy registry, item behavior, and integration contract for
 * LatexCraft's 15 new Dimension species (11 regular + 4 dedicated multi-phase bosses).
 *
 * <p>Kept strictly standalone and common-safe (zero {@code net.minecraft.client.*} references):
 * call {@link #register(DeferredRegister.Items)} during mod initialization to register all 4
 * fire-resistant {@link Rarity#EPIC} boss trophy relics without modifying shared v1/v2 classes.
 *
 * <ul>
 *   <li>{@code latexcraft:sovereign_abyssal_crown} — Abyssal Tentacle Sovereign trophy</li>
 *   <li>{@code latexcraft:broodmother_crystal_heart} — Cavern Brood Mother trophy</li>
 *   <li>{@code latexcraft:architect_prime_core} — Chrome Architect Warden trophy</li>
 *   <li>{@code latexcraft:crimson_seraph_halo} — Crimson Seraph Hydra trophy</li>
 * </ul>
 */
public final class ModBossTrophiesV3 {

    // -------------------------------------------------------------------------
    // Canonical Track E (V3) IDs — Integration Contract (Pure-Java, Bootstrap-Free)
    // -------------------------------------------------------------------------

    public static final String MOD_ID = ModIdsV2.MOD_ID;

    // 4 Aquatic species
    public static final String LATEX_MANTA_RAY = "latex_manta_ray";
    public static final String GOO_JELLYFISH = "goo_jellyfish";
    public static final String OBSIDIAN_EEL_SERPENT = "obsidian_eel_serpent";
    public static final String PEARLESCENT_NAUTILUS = "pearlescent_nautilus";

    // 4 Cave monsters (Y < 56)
    public static final String STALACTITE_LURKER = "stalactite_lurker";
    public static final String CRYSTAL_GOLEM_CRAWLER = "crystal_golem_crawler";
    public static final String CAVERN_SPORE_STALKER = "cavern_spore_stalker";
    public static final String BASALT_BURROWER = "basalt_burrower";

    // 3 Tentacled horrors
    public static final String LATEX_TENDRIL_HORROR = "latex_tendril_horror";
    public static final String VELVET_LASHER_POLYP = "velvet_lasher_polyp";
    public static final String ABYSSAL_KRAKEN_SPAWN = "abyssal_kraken_spawn";

    // 4 Dedicated multi-phase bosses
    public static final String ABYSSAL_TENTACLE_SOVEREIGN = "abyssal_tentacle_sovereign";
    public static final String CAVERN_BROOD_MOTHER = "cavern_brood_mother";
    public static final String CHROME_ARCHITECT_WARDEN = "chrome_architect_warden";
    public static final String CRIMSON_SERAPH_HYDRA = "crimson_seraph_hydra";

    // 4 Boss Trophy item IDs
    public static final String SOVEREIGN_ABYSSAL_CROWN_ID = "sovereign_abyssal_crown";
    public static final String BROODMOTHER_CRYSTAL_HEART_ID = "broodmother_crystal_heart";
    public static final String ARCHITECT_PRIME_CORE_ID = "architect_prime_core";
    public static final String CRIMSON_SERAPH_HALO_ID = "crimson_seraph_halo";

    public static final List<String> AQUATIC_ENTITY_IDS = List.of(
            LATEX_MANTA_RAY,
            GOO_JELLYFISH,
            OBSIDIAN_EEL_SERPENT,
            PEARLESCENT_NAUTILUS
    );

    public static final List<String> CAVE_ENTITY_IDS = List.of(
            STALACTITE_LURKER,
            CRYSTAL_GOLEM_CRAWLER,
            CAVERN_SPORE_STALKER,
            BASALT_BURROWER
    );

    public static final List<String> TENTACLE_ENTITY_IDS = List.of(
            LATEX_TENDRIL_HORROR,
            VELVET_LASHER_POLYP,
            ABYSSAL_KRAKEN_SPAWN
    );

    public static final List<String> REGULAR_ENTITY_IDS = List.of(
            LATEX_MANTA_RAY,
            GOO_JELLYFISH,
            OBSIDIAN_EEL_SERPENT,
            PEARLESCENT_NAUTILUS,
            STALACTITE_LURKER,
            CRYSTAL_GOLEM_CRAWLER,
            CAVERN_SPORE_STALKER,
            BASALT_BURROWER,
            LATEX_TENDRIL_HORROR,
            VELVET_LASHER_POLYP,
            ABYSSAL_KRAKEN_SPAWN
    );

    public static final List<String> BOSS_ENTITY_IDS = List.of(
            ABYSSAL_TENTACLE_SOVEREIGN,
            CAVERN_BROOD_MOTHER,
            CHROME_ARCHITECT_WARDEN,
            CRIMSON_SERAPH_HYDRA
    );

    public static final List<String> ALL_ENTITY_IDS = List.of(
            LATEX_MANTA_RAY,
            GOO_JELLYFISH,
            OBSIDIAN_EEL_SERPENT,
            PEARLESCENT_NAUTILUS,
            STALACTITE_LURKER,
            CRYSTAL_GOLEM_CRAWLER,
            CAVERN_SPORE_STALKER,
            BASALT_BURROWER,
            LATEX_TENDRIL_HORROR,
            VELVET_LASHER_POLYP,
            ABYSSAL_KRAKEN_SPAWN,
            ABYSSAL_TENTACLE_SOVEREIGN,
            CAVERN_BROOD_MOTHER,
            CHROME_ARCHITECT_WARDEN,
            CRIMSON_SERAPH_HYDRA
    );

    public static final List<String> ALL_SPAWN_EGG_IDS = ALL_ENTITY_IDS.stream()
            .map(id -> id + "_spawn_egg")
            .toList();

    public static final List<String> TROPHY_IDS = List.of(
            SOVEREIGN_ABYSSAL_CROWN_ID,
            BROODMOTHER_CRYSTAL_HEART_ID,
            ARCHITECT_PRIME_CORE_ID,
            CRIMSON_SERAPH_HALO_ID
    );

    public static final Map<String, String> BOSS_TO_TROPHY_ID = Map.of(
            ABYSSAL_TENTACLE_SOVEREIGN, SOVEREIGN_ABYSSAL_CROWN_ID,
            CAVERN_BROOD_MOTHER, BROODMOTHER_CRYSTAL_HEART_ID,
            CHROME_ARCHITECT_WARDEN, ARCHITECT_PRIME_CORE_ID,
            CRIMSON_SERAPH_HYDRA, CRIMSON_SERAPH_HALO_ID
    );

    /** All 10 canonical Latex Dimension biome paths (6 baseline + 4 Track D). */
    public static final List<String> ALL_DIMENSION_BIOME_IDS = List.of(
            "velvet_rubber_forest",
            "latex_basin",
            "rubber_wastes",
            "crimson_resin_grottos",
            "metallic_canopy_glades",
            "containment_citadel_grounds",
            "bioluminescent_abyss_canyon",
            "obsidian_spire_highlands",
            "amethyst_crystal_savanna",
            "pearlescent_latex_marsh"
    );

    /** Cooldown in ticks between trophy right-click fanfare activations (60 seconds). */
    public static final int TROPHY_COOLDOWN_TICKS = 1_200;

    /** Default primary heroic buff duration in ticks (30 seconds). */
    public static final int TROPHY_PRIMARY_BUFF_TICKS = 600;

    /** Default secondary utility buff duration in ticks (45 seconds). */
    public static final int TROPHY_SECONDARY_BUFF_TICKS = 900;

    // Populated when register(DeferredRegister.Items) is invoked by integrator/bootstrap
    private static volatile RegisteredTrophies registered;

    private ModBossTrophiesV3() {}

    /**
     * Registers all 4 Track E boss trophy items into the caller-supplied
     * {@link DeferredRegister.Items} and caches the resulting holders.
     */
    public static RegisteredTrophies register(DeferredRegister.Items items) {
        Objects.requireNonNull(items, "items DeferredRegister must not be null");
        DeferredItem<BossTrophyItem> crown = items.registerItem(
                SOVEREIGN_ABYSSAL_CROWN_ID,
                props -> new BossTrophyItem(props, BossTrophyType.SOVEREIGN_ABYSSAL_CROWN),
                BossTrophyItem::applyProperties
        );
        DeferredItem<BossTrophyItem> heart = items.registerItem(
                BROODMOTHER_CRYSTAL_HEART_ID,
                props -> new BossTrophyItem(props, BossTrophyType.BROODMOTHER_CRYSTAL_HEART),
                BossTrophyItem::applyProperties
        );
        DeferredItem<BossTrophyItem> core = items.registerItem(
                ARCHITECT_PRIME_CORE_ID,
                props -> new BossTrophyItem(props, BossTrophyType.ARCHITECT_PRIME_CORE),
                BossTrophyItem::applyProperties
        );
        DeferredItem<BossTrophyItem> halo = items.registerItem(
                CRIMSON_SERAPH_HALO_ID,
                props -> new BossTrophyItem(props, BossTrophyType.CRIMSON_SERAPH_HALO),
                BossTrophyItem::applyProperties
        );
        RegisteredTrophies result = new RegisteredTrophies(crown, heart, core, halo);
        registered = result;
        return result;
    }

    /** Returns the most recently registered trophy holders, or {@code null} if not yet wired. */
    public static RegisteredTrophies getRegistered() {
        return registered;
    }

    /** Holder bundle returned by {@link #register(DeferredRegister.Items)}. */
    public record RegisteredTrophies(
            DeferredItem<BossTrophyItem> sovereignAbyssalCrown,
            DeferredItem<BossTrophyItem> broodmotherCrystalHeart,
            DeferredItem<BossTrophyItem> architectPrimeCore,
            DeferredItem<BossTrophyItem> crimsonSeraphHalo
    ) {
        public List<DeferredItem<BossTrophyItem>> asList() {
            return List.of(
                    sovereignAbyssalCrown,
                    broodmotherCrystalHeart,
                    architectPrimeCore,
                    crimsonSeraphHalo
            );
        }
    }

    /** Pure-Java descriptor for a status effect applied on trophy fanfare activation. */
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

    /** Metadata, tooltip contract, particle colors, sound accent, and heroic buffs for all 4 trophies. */
    public enum BossTrophyType {
        SOVEREIGN_ABYSSAL_CROWN(
                SOVEREIGN_ABYSSAL_CROWN_ID,
                ABYSSAL_TENTACLE_SOVEREIGN,
                "mega_sunken_sovereign_basilica",
                ChatFormatting.DARK_PURPLE,
                ChatFormatting.AQUA,
                0x9E26F2,
                0xF252A8,
                1.08F,
                "Trophy of the Abyssal Tentacle Sovereign, claimed from the Sunken Sovereign Basilica.",
                "Fanfare Buff: Conduit Power, Dolphin's Grace, Water Breathing & Night Vision.",
                "Right-click to sound the abyssal fanfare (60s cooldown).",
                "The Crown of the Abyssal Sovereign resonates across the glossy depths!",
                List.of(
                        new TrophyBuffSpec("conduit_power", () -> MobEffects.CONDUIT_POWER, TROPHY_PRIMARY_BUFF_TICKS, 0),
                        new TrophyBuffSpec("dolphins_grace", () -> MobEffects.DOLPHINS_GRACE, TROPHY_PRIMARY_BUFF_TICKS, 0),
                        new TrophyBuffSpec("water_breathing", () -> MobEffects.WATER_BREATHING, TROPHY_SECONDARY_BUFF_TICKS, 0),
                        new TrophyBuffSpec("night_vision", () -> MobEffects.NIGHT_VISION, TROPHY_SECONDARY_BUFF_TICKS, 0)
                )
        ),
        BROODMOTHER_CRYSTAL_HEART(
                BROODMOTHER_CRYSTAL_HEART_ID,
                CAVERN_BROOD_MOTHER,
                "mega_abyssal_brood_hive",
                ChatFormatting.LIGHT_PURPLE,
                ChatFormatting.GREEN,
                0xFF5CA8,
                0xC44DFF,
                1.04F,
                "Trophy of the Cavern Brood Mother, torn from the deep Abyssal Brood Hive.",
                "Fanfare Buff: Regeneration II (20s), Absorption II & Haste II (45s).",
                "Right-click to awaken the crystal pulse fanfare (60s cooldown).",
                "The Brood Mother's Crystal Heart surges with subterranean vitality!",
                List.of(
                        new TrophyBuffSpec("regeneration", () -> MobEffects.REGENERATION, 400, 1),
                        new TrophyBuffSpec("absorption", () -> MobEffects.ABSORPTION, TROPHY_SECONDARY_BUFF_TICKS, 1),
                        new TrophyBuffSpec("haste", () -> MobEffects.HASTE, TROPHY_SECONDARY_BUFF_TICKS, 1)
                )
        ),
        ARCHITECT_PRIME_CORE(
                ARCHITECT_PRIME_CORE_ID,
                CHROME_ARCHITECT_WARDEN,
                "mega_prime_containment_nexus",
                ChatFormatting.AQUA,
                ChatFormatting.BLUE,
                0x38F2FF,
                0xD8E8F2,
                1.14F,
                "Trophy of the Chrome Architect Warden, salvaged from the Prime Containment Nexus.",
                "Fanfare Buff: Resistance II, Speed II & Strength I (30s).",
                "Right-click to trigger containment overdrive fanfare (60s cooldown).",
                "The Architect Prime Core engages overdrive containment protocols!",
                List.of(
                        new TrophyBuffSpec("resistance", () -> MobEffects.RESISTANCE, TROPHY_PRIMARY_BUFF_TICKS, 1),
                        new TrophyBuffSpec("speed", () -> MobEffects.SPEED, TROPHY_PRIMARY_BUFF_TICKS, 1),
                        new TrophyBuffSpec("strength", () -> MobEffects.STRENGTH, TROPHY_PRIMARY_BUFF_TICKS, 0)
                )
        ),
        CRIMSON_SERAPH_HALO(
                CRIMSON_SERAPH_HALO_ID,
                CRIMSON_SERAPH_HYDRA,
                "mega_crimson_seraph_sanctuary",
                ChatFormatting.RED,
                ChatFormatting.GOLD,
                0xE82452,
                0xFFB84D,
                0.96F,
                "Trophy of the Crimson Seraph Hydra, won atop the Crimson Seraph Sanctuary.",
                "Fanfare Buff: Fire Resistance (60s), Slow Falling (45s), Jump Boost II & Strength II.",
                "Right-click to invoke the seraphic fanfare (60s cooldown).",
                "The Crimson Seraph Halo blazes with radiant three-fold might!",
                List.of(
                        new TrophyBuffSpec("fire_resistance", () -> MobEffects.FIRE_RESISTANCE, 1_200, 0),
                        new TrophyBuffSpec("slow_falling", () -> MobEffects.SLOW_FALLING, TROPHY_SECONDARY_BUFF_TICKS, 0),
                        new TrophyBuffSpec("jump_boost", () -> MobEffects.JUMP_BOOST, TROPHY_PRIMARY_BUFF_TICKS, 1),
                        new TrophyBuffSpec("strength", () -> MobEffects.STRENGTH, 500, 1)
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

        BossTrophyType(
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
            return switch (this) {
                case SOVEREIGN_ABYSSAL_CROWN, CRIMSON_SERAPH_HALO -> ModSoundsV2.DIM_CRYSTAL_CHIME.get();
                case BROODMOTHER_CRYSTAL_HEART -> ModSoundsV2.GOO_HEAL_PULSE.get();
                case ARCHITECT_PRIME_CORE -> ModSoundsV2.PORTAL_HUM.get();
            };
        }

        private ParticleOptions resolveAccentParticle() {
            return switch (this) {
                case SOVEREIGN_ABYSSAL_CROWN -> ParticleTypes.END_ROD;
                case BROODMOTHER_CRYSTAL_HEART -> ParticleTypes.HEART;
                case ARCHITECT_PRIME_CORE -> ParticleTypes.ELECTRIC_SPARK;
                case CRIMSON_SERAPH_HALO -> ParticleTypes.FLAME;
            };
        }
    }

    /**
     * Reusable fire-resistant {@link Rarity#EPIC} boss trophy relic.
     *
     * <p>Right-clicking plays a triumphant fanfare chord + signature dimension chime, emits a
     * double-ringed particle halo around the bearer, sends an action-bar banner, and grants the
     * boss's signature heroic buff suite on a 60-second cooldown without consuming the trophy.
     */
    public static class BossTrophyItem extends Item {
        private final BossTrophyType trophyType;

        public BossTrophyItem(Item.Properties properties, BossTrophyType trophyType) {
            super(properties);
            this.trophyType = Objects.requireNonNull(trophyType, "trophyType must not be null");
        }

        public static Item.Properties applyProperties(Item.Properties properties) {
            return properties
                    .stacksTo(1)
                    .rarity(Rarity.EPIC)
                    .fireResistant();
        }

        public BossTrophyType getTrophyType() {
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

                // Triumphant vanilla fanfare + signature LatexCraft dimension accent SFX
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
                        0.70F,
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

        /**
         * Lazy bootstrap-safe cache of trophy fanfare dust particle options so activating a boss
         * trophy allocates zero {@link DustParticleOptions} objects while keeping outer
         * {@code <clinit>} pure-Java friendly for headless JUnit tests.
         */
        private static final class TrophyParticles {
            private static final DustParticleOptions[] PRIMARY;
            private static final DustParticleOptions[] SECONDARY;

            static {
                BossTrophyType[] values = BossTrophyType.values();
                PRIMARY = new DustParticleOptions[values.length];
                SECONDARY = new DustParticleOptions[values.length];
                for (int i = 0; i < values.length; i++) {
                    PRIMARY[i] = new DustParticleOptions(values[i].primaryDustRgb(), 1.35F);
                    SECONDARY[i] = new DustParticleOptions(values[i].secondaryDustRgb(), 1.15F);
                }
            }

            static DustParticleOptions primary(BossTrophyType type) {
                return PRIMARY[type.ordinal()];
            }

            static DustParticleOptions secondary(BossTrophyType type) {
                return SECONDARY[type.ordinal()];
            }
        }

        private static void spawnFanfareHalo(ServerLevel level, Player player, BossTrophyType type) {
            DustParticleOptions primary = TrophyParticles.primary(type);
            DustParticleOptions secondary = TrophyParticles.secondary(type);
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
