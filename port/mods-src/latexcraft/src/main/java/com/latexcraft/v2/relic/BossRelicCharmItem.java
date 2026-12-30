package com.latexcraft.v2.relic;

import com.latexcraft.fluid.FluidRegistry;
import com.latexcraft.v2.fluid.ModFluidsV2;
import java.util.Objects;
import java.util.function.Consumer;
import net.minecraft.ChatFormatting;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Holder;
import net.minecraft.network.chat.Component;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.tags.FluidTags;
import net.minecraft.util.Mth;
import net.minecraft.world.effect.MobEffect;
import net.minecraft.world.effect.MobEffectInstance;
import net.minecraft.world.effect.MobEffects;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EquipmentSlot;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Rarity;
import net.minecraft.world.item.TooltipFlag;
import net.minecraft.world.item.component.TooltipDisplay;
import net.minecraft.world.level.material.Fluid;
import net.minecraft.world.level.material.FluidState;
import org.jspecify.annotations.Nullable;

/**
 * Passive fireproof {@link Rarity#EPIC} Boss Relic Charm item ({@link ModBossCharmsV4}).
 *
 * <p>Operates cleanly via throttled 20-tick {@link #inventoryTick} while carried anywhere in the
 * player's inventory or hotbar AND shares the exact same zero-GC passive logic with
 * {@link BossCharmEventsV4} when equipped in the optional Curios {@code charm} slot.
 *
 * <p>Strictly server-safe: zero client imports, zero direct optional-mod imports, and zero static
 * {@code Level}/{@code Player}/{@code Entity} caches.
 */
public class BossRelicCharmItem extends Item {

    private static final ThreadLocal<BlockPos.MutableBlockPos> FLUID_PROBE_POS =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    private final BossRelicCharmType charmType;

    public BossRelicCharmItem(Item.Properties properties, BossRelicCharmType charmType) {
        super(properties);
        this.charmType = Objects.requireNonNull(charmType, "charmType must not be null");
    }

    /** Shared MC 26.4 item properties for all 4 Boss Relic Charms (stack 1, EPIC, fireproof). */
    public static Item.Properties applyProperties(Item.Properties properties) {
        return properties
                .stacksTo(1)
                .rarity(Rarity.EPIC)
                .fireResistant();
    }

    public BossRelicCharmType getCharmType() {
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
        if (!BossRelicCharmMath.shouldTickPassive(level.getGameTime(), player.getId())) {
            return;
        }
        applyPassiveEffect(level, player, charmType);
    }

    /**
     * Applies this charm's passive effect to {@code player} on the server.
     *
     * <p>Zero-GC in steady state: avoids allocating {@link BlockPos} (uses thread-local mutable
     * cursor) and skips {@link MobEffectInstance} creation whenever sufficient buff duration is
     * already present or a stronger amplifier is active.
     */
    public static void applyPassiveEffect(
            ServerLevel level,
            Player player,
            BossRelicCharmType type
    ) {
        switch (type) {
            case ABYSSAL_TIDE_AMULET -> {
                if (isInWaterOrLatex(level, player)) {
                    refreshPassiveEffect(
                            player,
                            MobEffects.WATER_BREATHING,
                            BossRelicCharmMath.STANDARD_BUFF_DURATION_TICKS,
                            0,
                            BossRelicCharmMath.STANDARD_BUFF_REFRESH_THRESHOLD_TICKS
                    );
                    refreshPassiveEffect(
                            player,
                            MobEffects.DOLPHINS_GRACE,
                            BossRelicCharmMath.STANDARD_BUFF_DURATION_TICKS,
                            0,
                            BossRelicCharmMath.STANDARD_BUFF_REFRESH_THRESHOLD_TICKS
                    );
                }
            }
            case BROODMOTHER_CHITIN_SIGIL -> {
                if (BossRelicCharmMath.isBelowNightVisionCeiling(player.getY())) {
                    refreshPassiveEffect(
                            player,
                            MobEffects.NIGHT_VISION,
                            BossRelicCharmMath.NIGHT_VISION_DURATION_TICKS,
                            0,
                            BossRelicCharmMath.NIGHT_VISION_REFRESH_THRESHOLD_TICKS
                    );
                }
                if (player.hasEffect(MobEffects.POISON)) {
                    player.removeEffect(MobEffects.POISON);
                }
                if (player.hasEffect(MobEffects.SLOWNESS)) {
                    player.removeEffect(MobEffects.SLOWNESS);
                }
            }
            case ARCHITECT_KINETIC_CAPACITOR -> refreshPassiveEffect(
                    player,
                    MobEffects.SPEED,
                    BossRelicCharmMath.STANDARD_BUFF_DURATION_TICKS,
                    0,
                    BossRelicCharmMath.STANDARD_BUFF_REFRESH_THRESHOLD_TICKS
            );
            case SERAPH_RADIANT_SIGNET -> {
                refreshPassiveEffect(
                        player,
                        MobEffects.FIRE_RESISTANCE,
                        BossRelicCharmMath.STANDARD_BUFF_DURATION_TICKS,
                        0,
                        BossRelicCharmMath.STANDARD_BUFF_REFRESH_THRESHOLD_TICKS
                );
                if (BossRelicCharmMath.isBelowHalfHealth(player.getHealth(), player.getMaxHealth())) {
                    refreshPassiveEffect(
                            player,
                            MobEffects.REGENERATION,
                            BossRelicCharmMath.SERAPH_REGEN_DURATION_TICKS,
                            0,
                            BossRelicCharmMath.SERAPH_REGEN_REFRESH_THRESHOLD_TICKS
                    );
                }
            }
        }
    }

    /**
     * Zero-GC check detecting whether {@code player} is wading or submerged in water or any
     * LatexCraft / {@code #c:latex} liquid latex or liquid goo fluid.
     */
    static boolean isInWaterOrLatex(ServerLevel level, Player player) {
        if (player.isInWater()
                || player.isUnderWater()
                || player.isEyeInFluid(FluidTags.WATER)
                || player.isEyeInFluid(FluidRegistry.FLUID_TAG_LATEX)
                || player.getFluidHeight(FluidRegistry.FLUID_TAG_LATEX) > 0.0) {
            return true;
        }
        int bx = Mth.floor(player.getX());
        int bz = Mth.floor(player.getZ());
        int feetY = Mth.floor(player.getY());
        int eyeY = Mth.floor(player.getEyeY());
        BlockPos.MutableBlockPos cursor = FLUID_PROBE_POS.get();
        if (isWaterOrLatexFluidAt(level, cursor.set(bx, feetY, bz))) {
            return true;
        }
        return eyeY != feetY && isWaterOrLatexFluidAt(level, cursor.set(bx, eyeY, bz));
    }

    private static boolean isWaterOrLatexFluidAt(ServerLevel level, BlockPos pos) {
        if (level.isOutsideBuildHeight(pos) || !level.isLoaded(pos)) {
            return false;
        }
        FluidState state = level.getFluidState(pos);
        if (state.isEmpty()) {
            return false;
        }
        if (state.is(FluidTags.WATER) || state.is(FluidRegistry.FLUID_TAG_LATEX)) {
            return true;
        }
        Fluid fluid = state.getType();
        return ModFluidsV2.isAnyV2Fluid(fluid) || FluidRegistry.isLatexFluid(fluid);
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
        if (BossRelicCharmMath.shouldRefreshEffect(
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
                charmType.effectKey(),
                charmType.fallbackEffect()
        ).withStyle(charmType.effectColor()));
        tooltipAdder.accept(Component.translatableWithFallback(
                BossRelicCharmType.SHARED_CARRY_HINT_KEY,
                BossRelicCharmType.SHARED_CARRY_HINT_FALLBACK
        ).withStyle(ChatFormatting.GRAY));
    }
}
