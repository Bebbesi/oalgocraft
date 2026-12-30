package com.latexcraft.v2.relic;

import java.util.Objects;
import java.util.function.Consumer;
import net.minecraft.ChatFormatting;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Holder;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.Identifier;
import net.minecraft.server.level.ServerLevel;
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
import net.minecraft.world.level.LightLayer;
import org.jspecify.annotations.Nullable;

/**
 * Passive fireproof {@link Rarity#EPIC} Boss 5 &amp; Boss 6 Relic Charm item ({@link ModBossCharmsV6}).
 *
 * <p>Works passively via throttled 20-tick {@link #inventoryTick} in inventory/hotbar/offhand AND
 * shares the exact same zero-GC passive pulse with {@link BossCharmEventsV6} when equipped inside
 * the optional Curios {@code charm} slot.
 */
public class BossRelicCharmV6Item extends Item {

    private static final Identifier LATEX_DIMENSION_ID =
            Identifier.fromNamespaceAndPath("latexcraft", "latex_dimension");

    private static final DustParticleOptions EMPRESS_AMETHYST_AURA =
            new DustParticleOptions(0xC25EFF, 0.78F);
    private static final DustParticleOptions EMPRESS_VELVET_MOTE =
            new DustParticleOptions(0x6E24A8, 0.65F);

    private static final ThreadLocal<BlockPos.MutableBlockPos> LIGHT_PROBE_POS =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    private final BossRelicCharmV6Type charmType;

    public BossRelicCharmV6Item(Item.Properties properties, BossRelicCharmV6Type charmType) {
        super(properties);
        this.charmType = Objects.requireNonNull(charmType, "charmType must not be null");
    }

    public static Item.Properties applyProperties(Item.Properties properties) {
        return properties
                .stacksTo(1)
                .rarity(Rarity.EPIC)
                .fireResistant();
    }

    public BossRelicCharmV6Type getCharmType() {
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
        if (!BossRelicCharmV6Math.shouldTickPassive(level.getGameTime(), player.getId())) {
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
            BossRelicCharmV6Type type
    ) {
        switch (type) {
            case EMPRESS_VELVET_VEIL_CHARM -> {
                boolean inLatexDim = LATEX_DIMENSION_ID.equals(level.dimension().identifier());
                int skyLight = sampleSkyLight(level, player);
                if (BossRelicCharmV6Math.shouldGrantNocturnalNightVision(
                        level.getDefaultClockTime(), skyLight, inLatexDim || level.isDarkOutside())) {
                    refreshPassiveEffect(
                            player,
                            MobEffects.NIGHT_VISION,
                            BossRelicCharmV6Math.NIGHT_VISION_DURATION_TICKS,
                            0,
                            BossRelicCharmV6Math.NIGHT_VISION_REFRESH_THRESHOLD_TICKS
                    );
                }
                // Subtle amethyst aura motes around bearer
                if (level.hasNearbyAlivePlayer(player.getX(), player.getY(), player.getZ(), 48.0)) {
                    double angle = (level.getGameTime() * 0.18) + (player.getId() * 0.7);
                    double rx = player.getX() + Math.cos(angle) * 0.62;
                    double ry = player.getY() + 0.85 + Math.sin(angle * 1.5) * 0.25;
                    double rz = player.getZ() + Math.sin(angle) * 0.62;
                    level.sendParticles(EMPRESS_AMETHYST_AURA, rx, ry, rz, 1, 0.08, 0.12, 0.08, 0.01);
                    level.sendParticles(EMPRESS_VELVET_MOTE,
                            player.getX() - Math.cos(angle) * 0.55,
                            player.getY() + 0.55,
                            player.getZ() - Math.sin(angle) * 0.55,
                            1, 0.06, 0.08, 0.06, 0.01);
                }
            }
            case COLOSSUS_MAGMA_CORE_CHARM -> {
                refreshPassiveEffect(
                        player,
                        MobEffects.FIRE_RESISTANCE,
                        BossRelicCharmV6Math.FIRE_RES_DURATION_TICKS,
                        0,
                        BossRelicCharmV6Math.FIRE_RES_REFRESH_THRESHOLD_TICKS
                );
                if (player.isOnFire()) {
                    player.clearFire();
                }
            }
        }
    }

    private static int sampleSkyLight(ServerLevel level, Player player) {
        BlockPos.MutableBlockPos pos = LIGHT_PROBE_POS.get();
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
        if (BossRelicCharmV6Math.shouldRefreshEffect(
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
