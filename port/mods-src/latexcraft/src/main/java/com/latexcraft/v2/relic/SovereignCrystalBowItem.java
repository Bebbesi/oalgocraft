package com.latexcraft.v2.relic;

import com.latexcraft.item.weapon.RubberSteelMaterial;
import com.latexcraft.v2.ModSoundsV2;
import java.util.function.Consumer;
import net.minecraft.ChatFormatting;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.network.chat.Component;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundSource;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.projectile.Projectile;
import net.minecraft.world.item.BowItem;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Rarity;
import net.minecraft.world.item.TooltipFlag;
import net.minecraft.world.item.component.TooltipDisplay;
import org.jetbrains.annotations.Nullable;

/**
 * Sovereign Crystal Bow ({@code latexcraft:sovereign_crystal_bow}): endgame fireproof
 * {@link Rarity#EPIC} recurved obsidian-crystal bow featuring glowing violet-cyan pulling stages,
 * boosted arrow velocity ({@code 1.18x}), tightened precision ({@code 0.75x} inaccuracy), and a
 * zero-GC crystalline release shimmer.
 */
public class SovereignCrystalBowItem extends BowItem {

    // Static preallocated release particles (zero per-shot GC allocation)
    private static final DustParticleOptions VIOLET_CRYSTAL_DUST =
            new DustParticleOptions(0xB856E8, 0.90F);
    private static final DustParticleOptions CYAN_CRYSTAL_DUST =
            new DustParticleOptions(0x4EE8F2, 0.85F);

    public SovereignCrystalBowItem(Item.Properties properties) {
        super(properties);
    }

    public static Item.Properties applyProperties(Item.Properties properties) {
        properties.stacksTo(1)
                .durability(SovereignToolsMath.BOW_DURABILITY)
                .enchantable(SovereignToolsMath.BOW_ENCHANTABILITY)
                .rarity(Rarity.EPIC)
                .fireResistant();
        return RubberSteelMaterial.applyRubberSteelRepairable(properties);
    }

    @Override
    public int getDefaultProjectileRange() {
        return SovereignToolsMath.BOW_DEFAULT_RANGE;
    }

    @Override
    protected void shootProjectile(
            LivingEntity shooter,
            Projectile projectile,
            int index,
            float velocity,
            float inaccuracy,
            float angle,
            @Nullable LivingEntity target
    ) {
        float boostedVelocity = SovereignToolsMath.computeBowArrowVelocity(velocity);
        float tightenedInaccuracy = SovereignToolsMath.computeBowInaccuracy(inaccuracy);
        super.shootProjectile(shooter, projectile, index, boostedVelocity, tightenedInaccuracy, angle, target);

        if (index == 0 && shooter.level() instanceof ServerLevel serverLevel) {
            double px = shooter.getX();
            double py = shooter.getEyeY() - 0.12;
            double pz = shooter.getZ();
            serverLevel.sendParticles(CYAN_CRYSTAL_DUST, px, py, pz, 3, 0.18, 0.14, 0.18, 0.04);
            serverLevel.sendParticles(VIOLET_CRYSTAL_DUST, px, py, pz, 3, 0.22, 0.14, 0.22, 0.04);
            if (velocity >= 2.7F) {
                serverLevel.sendParticles(ParticleTypes.ELECTRIC_SPARK, px, py, pz, 3, 0.16, 0.12, 0.16, 0.08);
            }
            serverLevel.playSound(
                    null,
                    px,
                    py,
                    pz,
                    ModSoundsV2.DIM_CRYSTAL_CHIME.get(),
                    SoundSource.PLAYERS,
                    0.42F,
                    1.38F + serverLevel.getRandom().nextFloat() * 0.18F
            );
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
                "tooltip.latexcraft.sovereign_crystal_bow.lore",
                "Recurved obsidian bow inlaid with glowing violet-cyan crystal limbs."
        ).withStyle(ChatFormatting.LIGHT_PURPLE, ChatFormatting.ITALIC));
        tooltipAdder.accept(Component.translatableWithFallback(
                "tooltip.latexcraft.sovereign_crystal_bow.trait",
                "Fires high-velocity crystal-charged arrows with tighter precision."
        ).withStyle(ChatFormatting.AQUA));
    }
}
