package com.latexcraft.v2.relic;

import com.latexcraft.fluid.FluidRegistry;
import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v2.fluid.ModFluidsV2;
import java.util.Objects;
import java.util.function.Consumer;
import net.minecraft.ChatFormatting;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Holder;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.Identifier;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundSource;
import net.minecraft.tags.FluidTags;
import net.minecraft.util.Mth;
import net.minecraft.world.effect.MobEffect;
import net.minecraft.world.effect.MobEffectInstance;
import net.minecraft.world.effect.MobEffects;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EquipmentSlot;
import net.minecraft.world.entity.ai.attributes.AttributeInstance;
import net.minecraft.world.entity.ai.attributes.AttributeModifier;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Rarity;
import net.minecraft.world.item.TooltipFlag;
import net.minecraft.world.item.component.TooltipDisplay;
import net.minecraft.world.level.LightLayer;
import net.minecraft.world.level.material.Fluid;
import net.minecraft.world.level.material.FluidState;
import net.neoforged.neoforge.common.NeoForgeMod;
import org.jspecify.annotations.Nullable;

/**
 * Passive fireproof {@link Rarity#EPIC} Boss 7 &amp; Boss 8 Relic Charm item ({@link ModBossCharmsV7}).
 *
 * <p>Operates via throttled 20-tick {@link #inventoryTick} in inventory/hotbar/offhand AND shares
 * the exact same zero-GC passive pulse with {@link BossCharmEventsV7} when equipped inside the
 * optional Curios {@code charm} slot.
 */
public class BossRelicCharmV7Item extends Item {

    private static final Identifier LATEX_DIMENSION_ID =
            Identifier.fromNamespaceAndPath("latexcraft", "latex_dimension");

    static final Identifier HADAL_LATEX_SWIM_MODIFIER_ID =
            Identifier.fromNamespaceAndPath("latexcraft", "behemoth_hadal_latex_swim");
    private static final AttributeModifier HADAL_LATEX_SWIM_MODIFIER = new AttributeModifier(
            HADAL_LATEX_SWIM_MODIFIER_ID,
            BossRelicCharmV7Math.LATEX_SWIM_SPEED_BONUS,
            AttributeModifier.Operation.ADD_MULTIPLIED_BASE
    );

    private static final DustParticleOptions HADAL_CYAN_AURA =
            new DustParticleOptions(0x2AE0E6, 0.80F);
    private static final DustParticleOptions PRISM_VIOLET_SHIELD =
            new DustParticleOptions(0xCA5AE8, 0.86F);
    private static final DustParticleOptions PRISM_AQUA_SHIELD =
            new DustParticleOptions(0x52E4E8, 0.78F);

    private static final ThreadLocal<BlockPos.MutableBlockPos> PROBE_POS =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    private final BossRelicCharmV7Type charmType;

    public BossRelicCharmV7Item(Item.Properties properties, BossRelicCharmV7Type charmType) {
        super(properties);
        this.charmType = Objects.requireNonNull(charmType, "charmType must not be null");
    }

    public static Item.Properties applyProperties(Item.Properties properties) {
        return properties
                .stacksTo(1)
                .rarity(Rarity.EPIC)
                .fireResistant();
    }

    public BossRelicCharmV7Type getCharmType() {
        return charmType;
    }

    @Override
    public boolean isFoil(ItemStack stack) {
        return true;
    }

    @Override
    public void inventoryTick(
            ItemStack stack,
            ServerLevel level,
            Entity entity,
            @Nullable EquipmentSlot slot
    ) {
        if (!(entity instanceof Player player) || !player.isAlive() || player.isSpectator()) {
            return;
        }
        if (!BossRelicCharmV7Math.shouldTickPassive(level.getGameTime(), player.getId())) {
            return;
        }
        applyPassiveEffect(level, player, charmType);
    }

    /**
     * Zero-GC server passive pulse shared between inventory/offhand and optional Curios {@code charm} slot.
     */
    public static void applyPassiveEffect(
            ServerLevel level,
            Player player,
            BossRelicCharmV7Type type
    ) {
        switch (type) {
            case BEHEMOTH_HADAL_GILL_CHARM -> applyBehemothHadalPassive(level, player);
            case MATRIARCH_PRISM_FOCUS_CHARM -> applyMatriarchPrismPassive(level, player);
        }
    }

    private static void applyBehemothHadalPassive(ServerLevel level, Player player) {
        // 1. Permanent Water Breathing + full air supply maintenance
        refreshPassiveEffect(
                player,
                MobEffects.WATER_BREATHING,
                BossRelicCharmV7Math.STANDARD_BUFF_DURATION_TICKS,
                0,
                BossRelicCharmV7Math.STANDARD_BUFF_REFRESH_THRESHOLD_TICKS
        );
        if (player.getAirSupply() < player.getMaxAirSupply()) {
            player.setAirSupply(player.getMaxAirSupply());
        }

        // 2. Cleanse Mining Fatigue immediately
        if (player.hasEffect(MobEffects.MINING_FATIGUE)) {
            player.removeEffect(MobEffects.MINING_FATIGUE);
        }

        // 3. Underwater Dolphin's Grace & Liquid-Latex Swim Boost
        boolean inLatex = isInLatexFluid(level, player);
        boolean inWater = isInWater(level, player);
        if (inWater || inLatex) {
            refreshPassiveEffect(
                    player,
                    MobEffects.DOLPHINS_GRACE,
                    BossRelicCharmV7Math.STANDARD_BUFF_DURATION_TICKS,
                    0,
                    BossRelicCharmV7Math.STANDARD_BUFF_REFRESH_THRESHOLD_TICKS
            );
            if (level.hasNearbyAlivePlayer(player.getX(), player.getY(), player.getZ(), 48.0)) {
                double angle = (level.getGameTime() * 0.20) + (player.getId() * 0.9);
                double px = player.getX() + Math.cos(angle) * 0.58;
                double py = player.getY() + 0.90 + Math.sin(angle * 1.4) * 0.20;
                double pz = player.getZ() + Math.sin(angle) * 0.58;
                level.sendParticles(HADAL_CYAN_AURA, px, py, pz, 1, 0.08, 0.08, 0.08, 0.01);
                level.sendParticles(ParticleTypes.BUBBLE_POP, px, py + 0.15, pz, 1, 0.06, 0.08, 0.06, 0.01);
            }
        }

        if (inLatex) {
            // Liquid-latex swim boost: Speed II + viscous slowness cleanse + transient +65% swim-speed attribute
            refreshPassiveEffect(
                    player,
                    MobEffects.SPEED,
                    BossRelicCharmV7Math.STANDARD_BUFF_DURATION_TICKS,
                    BossRelicCharmV7Math.LATEX_SWIM_SPEED_AMPLIFIER,
                    BossRelicCharmV7Math.STANDARD_BUFF_REFRESH_THRESHOLD_TICKS
            );
            if (player.hasEffect(MobEffects.SLOWNESS)) {
                player.removeEffect(MobEffects.SLOWNESS);
            }
        }
        syncLatexSwimAttribute(player, inLatex);
    }

    private static void applyMatriarchPrismPassive(ServerLevel level, Player player) {
        // 1. Permanent Haste II
        refreshPassiveEffect(
                player,
                MobEffects.HASTE,
                BossRelicCharmV7Math.STANDARD_BUFF_DURATION_TICKS,
                BossRelicCharmV7Math.HASTE_AMPLIFIER,
                BossRelicCharmV7Math.STANDARD_BUFF_REFRESH_THRESHOLD_TICKS
        );

        // 2. Flicker-free Underground Night Vision
        boolean inLatexDim = LATEX_DIMENSION_ID.equals(level.dimension().identifier());
        int skyLight = sampleSkyLight(level, player);
        if (BossRelicCharmV7Math.shouldGrantUndergroundNightVision(player.getY(), skyLight, inLatexDim)) {
            refreshPassiveEffect(
                    player,
                    MobEffects.NIGHT_VISION,
                    BossRelicCharmV7Math.NIGHT_VISION_DURATION_TICKS,
                    0,
                    BossRelicCharmV7Math.NIGHT_VISION_REFRESH_THRESHOLD_TICKS
            );
        }

        // 3. Stateless 12s Periodic Absorption Shield Refresh (2 golden hearts, never clobbers stronger shields)
        if (BossRelicCharmV7Math.shouldRefreshAbsorptionShield(level.getGameTime(), player.getId())) {
            MobEffectInstance existing = player.getEffect(MobEffects.ABSORPTION);
            int curDur = existing != null ? existing.getDuration() : -1;
            int curAmp = existing != null ? existing.getAmplifier() : -1;
            if (BossRelicCharmV7Math.shouldTopUpAbsorptionShield(
                    player.getAbsorptionAmount(), curDur, curAmp)) {
                player.addEffect(new MobEffectInstance(
                        MobEffects.ABSORPTION,
                        BossRelicCharmV7Math.ABSORPTION_SHIELD_DURATION_TICKS,
                        BossRelicCharmV7Math.ABSORPTION_SHIELD_AMPLIFIER,
                        true,
                        false,
                        true
                ));
                if (player.getAbsorptionAmount() < BossRelicCharmV7Math.ABSORPTION_SHIELD_HEARTS) {
                    player.setAbsorptionAmount(BossRelicCharmV7Math.ABSORPTION_SHIELD_HEARTS);
                }
                if (level.hasNearbyAlivePlayer(player.getX(), player.getY(), player.getZ(), 48.0)) {
                    for (int i = 0; i < 6; i++) {
                        double a = (Math.PI * 2.0 * i) / 6.0;
                        double px = player.getX() + Math.cos(a) * 0.72;
                        double py = player.getY() + 1.05;
                        double pz = player.getZ() + Math.sin(a) * 0.72;
                        level.sendParticles(
                                (i & 1) == 0 ? PRISM_VIOLET_SHIELD : PRISM_AQUA_SHIELD,
                                px, py, pz,
                                1, 0.04, 0.08, 0.04, 0.01
                        );
                    }
                    level.playSound(
                            null,
                            player.getX(),
                            player.getY(),
                            player.getZ(),
                            ModSoundsV2.CRYSTAL_CLUSTER_CHIME.get(),
                            SoundSource.PLAYERS,
                            0.38F,
                            1.28F
                    );
                }
            }
        }
    }

    /** Zero-GC transient attribute toggle for liquid-latex swim speed bonus. */
    static void syncLatexSwimAttribute(Player player, boolean active) {
        AttributeInstance swimAttr = player.getAttribute(NeoForgeMod.SWIM_SPEED);
        if (swimAttr == null) {
            return;
        }
        boolean hasMod = swimAttr.hasModifier(HADAL_LATEX_SWIM_MODIFIER_ID);
        if (active && !hasMod) {
            swimAttr.addTransientModifier(HADAL_LATEX_SWIM_MODIFIER);
        } else if (!active && hasMod) {
            swimAttr.removeModifier(HADAL_LATEX_SWIM_MODIFIER_ID);
        }
    }

    /** Zero-GC check detecting whether {@code player} is in water. */
    static boolean isInWater(ServerLevel level, Player player) {
        if (player.isInWater() || player.isUnderWater() || player.isEyeInFluid(FluidTags.WATER)) {
            return true;
        }
        int bx = Mth.floor(player.getX());
        int bz = Mth.floor(player.getZ());
        int feetY = Mth.floor(player.getY());
        int eyeY = Mth.floor(player.getEyeY());
        BlockPos.MutableBlockPos cursor = PROBE_POS.get();
        if (isWaterAt(level, cursor.set(bx, feetY, bz))) {
            return true;
        }
        return eyeY != feetY && isWaterAt(level, cursor.set(bx, eyeY, bz));
    }

    /**
     * Zero-GC check detecting whether {@code player} is wading or submerged in any LatexCraft
     * liquid latex ({@code #c:latex}, {@code liquid_latex}, {@code black_liquid_latex},
     * {@code white_liquid_latex}) or {@code liquid_goo}.
     */
    static boolean isInLatexFluid(ServerLevel level, Player player) {
        if (player.isEyeInFluid(FluidRegistry.FLUID_TAG_LATEX)
                || player.getFluidHeight(FluidRegistry.FLUID_TAG_LATEX) > 0.0) {
            return true;
        }
        int bx = Mth.floor(player.getX());
        int bz = Mth.floor(player.getZ());
        int feetY = Mth.floor(player.getY());
        int eyeY = Mth.floor(player.getEyeY());
        BlockPos.MutableBlockPos cursor = PROBE_POS.get();
        if (isLatexFluidAt(level, cursor.set(bx, feetY, bz))) {
            return true;
        }
        return eyeY != feetY && isLatexFluidAt(level, cursor.set(bx, eyeY, bz));
    }

    private static boolean isWaterAt(ServerLevel level, BlockPos pos) {
        if (level.isOutsideBuildHeight(pos) || !level.isLoaded(pos)) {
            return false;
        }
        FluidState state = level.getFluidState(pos);
        return !state.isEmpty() && state.is(FluidTags.WATER);
    }

    private static boolean isLatexFluidAt(ServerLevel level, BlockPos pos) {
        if (level.isOutsideBuildHeight(pos) || !level.isLoaded(pos)) {
            return false;
        }
        FluidState state = level.getFluidState(pos);
        if (state.isEmpty()) {
            return false;
        }
        if (state.is(FluidRegistry.FLUID_TAG_LATEX)) {
            return true;
        }
        Fluid fluid = state.getType();
        return ModFluidsV2.isAnyV2Fluid(fluid) || FluidRegistry.isLatexFluid(fluid);
    }

    private static int sampleSkyLight(ServerLevel level, Player player) {
        BlockPos.MutableBlockPos pos = PROBE_POS.get();
        pos.set(Mth.floor(player.getX()), Mth.floor(player.getEyeY()), Mth.floor(player.getZ()));
        if (level.isOutsideBuildHeight(pos) || !level.isLoaded(pos)) {
            return 15;
        }
        return level.getBrightness(LightLayer.SKY, pos);
    }

    private static void refreshPassiveEffect(
            Player player,
            Holder<MobEffect> effect,
            int durationTicks,
            int amplifier,
            int refreshThresholdTicks
    ) {
        MobEffectInstance existing = player.getEffect(effect);
        int currentDuration = existing != null ? existing.getDuration() : -1;
        int currentAmplifier = existing != null ? existing.getAmplifier() : -1;
        if (BossRelicCharmV7Math.shouldRefreshEffect(
                currentDuration,
                currentAmplifier,
                amplifier,
                refreshThresholdTicks
        )) {
            player.addEffect(new MobEffectInstance(effect, durationTicks, amplifier, true, false, true));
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
                charmType.loreKey(),
                charmType.fallbackLore()
        ).withStyle(charmType.loreColor(), ChatFormatting.ITALIC));
        tooltipAdder.accept(Component.translatableWithFallback(
                charmType.passiveKey(),
                charmType.fallbackPassive()
        ).withStyle(charmType.passiveColor()));
        tooltipAdder.accept(Component.translatableWithFallback(
                charmType.slotKey(),
                charmType.fallbackSlot()
        ).withStyle(ChatFormatting.GRAY));
    }
}
