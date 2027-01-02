package com.latexcraft.v3.weapon.ranged;

import com.latexcraft.ModIds;
import com.latexcraft.item.weapon.RubberSteelMaterial;
import com.latexcraft.v2.ModSoundsV2;
import java.util.function.Consumer;
import net.minecraft.ChatFormatting;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.registries.Registries;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.ResourceKey;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundSource;
import net.minecraft.stats.Stats;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.effect.MobEffects;
import net.minecraft.world.entity.player.Inventory;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Items;
import net.minecraft.world.item.Rarity;
import net.minecraft.world.item.TooltipFlag;
import net.minecraft.world.item.component.SwingAnimation;
import net.minecraft.world.item.component.TooltipDisplay;
import net.minecraft.world.level.Level;
import net.minecraft.world.phys.Vec3;

/**
 * Weapon 2: Chrome-Polymer Repeating Crossbow ({@code latexcraft:v3_chrome_polymer_crossbow}).
 *
 * <p>3-bolt rapid burst repeating elastomer crossbow with pressurized armor-piercing bolts and
 * swift repeating reload ({@code 1.8s} base, {@code 1.2s} under Speed/Haste).
 */
public final class ChromePolymerCrossbowItem extends Item {

    private static final ResourceKey<Item> RUBBER_STEEL_NUGGET_KEY =
            ResourceKey.create(Registries.ITEM, ModIds.id(ModIds.RUBBER_STEEL_NUGGET));

    private static final DustParticleOptions CYAN_PRESSURE_DUST =
            new DustParticleOptions(RangedWeaponsV3Math.CROSSBOW_COLOR_CYAN_RGB, 0.85F);

    public ChromePolymerCrossbowItem(Item.Properties properties) {
        super(properties);
    }

    public static Item.Properties applyProperties(Item.Properties properties) {
        properties.stacksTo(1)
                .durability(RangedWeaponsV3Math.CROSSBOW_DURABILITY)
                .enchantable(RangedWeaponsV3Math.CROSSBOW_ENCHANTABILITY)
                .rarity(Rarity.RARE);
        return RubberSteelMaterial.applyRubberSteelRepairable(properties);
    }

    @Override
    public InteractionResult use(Level level, Player player, InteractionHand hand) {
        ItemStack stack = player.getItemInHand(hand);
        if (player.getCooldowns().isOnCooldown(stack)) {
            return InteractionResult.PASS;
        }

        if (level instanceof ServerLevel serverLevel) {
            boolean infinite = player.hasInfiniteMaterials();
            ItemStack ammo = infinite ? ItemStack.EMPTY : findAmmo(player);

            // Shot #0 fires immediately; shots #1 and #2 fire at +3 and +6 ticks via RangedBurstScheduler
            fireSinglePressurizedBolt(serverLevel, player, 0);
            RangedBurstScheduler.scheduleBurst(
                    player.getUUID(),
                    RangedWeaponsV3Math.CROSSBOW_BURST_COUNT - 1,
                    1,
                    RangedWeaponsV3Math.CROSSBOW_BURST_INTERVAL_TICKS,
                    hand == InteractionHand.MAIN_HAND
            );

            if (!infinite) {
                int wear = 2;
                if (!ammo.isEmpty()) {
                    ammo.shrink(1);
                    wear = 1;
                }
                stack.hurtAndBreak(wear, player, RangedWeaponsV3Support.slotForHand(hand));
            }

            boolean swift = player.hasEffect(MobEffects.SPEED) || player.hasEffect(MobEffects.HASTE);
            int reloadTicks = RangedWeaponsV3Math.computeSwiftReloadCooldown(swift);
            player.getCooldowns().addCooldown(stack, reloadTicks);
            player.awardStat(Stats.ITEM_USED.get(this));
            player.swing(hand, SwingAnimation.DEFAULT, true);
        }

        return InteractionResult.SUCCESS;
    }

    /** Fires one pressurized chrome-polymer bolt with tight deterministic burst spread. */
    static void fireSinglePressurizedBolt(ServerLevel serverLevel, Player player, int shotIndex) {
        PressurizedBoltProjectileEntity bolt = new PressurizedBoltProjectileEntity(
                serverLevel,
                player,
                new ItemStack(ModRangedWeaponsV3.CHROME_POLYMER_CROSSBOW.get())
        );
        float yawOffset = RangedWeaponsV3Math.computeBurstYawOffset(shotIndex);
        bolt.shootFromRotation(
                player,
                player.getXRot(),
                player.getYRot() + yawOffset,
                0.0F,
                RangedWeaponsV3Math.CROSSBOW_BOLT_SPEED,
                RangedWeaponsV3Math.CROSSBOW_BOLT_INACCURACY
        );
        serverLevel.addFreshEntity(bolt);

        Vec3 look = player.getLookAngle();
        double mx = player.getX() + look.x * 0.6;
        double my = player.getEyeY() - 0.14 + look.y * 0.6;
        double mz = player.getZ() + look.z * 0.6;
        serverLevel.sendParticles(CYAN_PRESSURE_DUST, mx, my, mz, 4, 0.08, 0.08, 0.08, 0.03);

        serverLevel.playSound(
                null,
                player.getX(),
                player.getEyeY(),
                player.getZ(),
                ModSoundsV2.ROPE_LAUNCH.get(),
                SoundSource.PLAYERS,
                0.68F,
                1.32F + shotIndex * 0.09F + serverLevel.getRandom().nextFloat() * 0.06F
        );
    }

    private static ItemStack findAmmo(Player player) {
        ItemStack offhand = player.getOffhandItem();
        if (isCrossbowAmmo(offhand)) {
            return offhand;
        }
        Inventory inv = player.getInventory();
        int size = inv.getContainerSize();
        for (int i = 0; i < size; i++) {
            ItemStack candidate = inv.getItem(i);
            if (isCrossbowAmmo(candidate)) {
                return candidate;
            }
        }
        return ItemStack.EMPTY;
    }

    private static boolean isCrossbowAmmo(ItemStack stack) {
        return !stack.isEmpty() && (stack.is(Items.ARROW) || stack.is(RUBBER_STEEL_NUGGET_KEY));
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
                "tooltip.latexcraft.v3_chrome_polymer_crossbow.lore",
                "Pressurized chrome-ferrite repeating crossbow tensioned with high-modulus elastium limbs."
        ).withStyle(ChatFormatting.AQUA, ChatFormatting.ITALIC));
        tooltipAdder.accept(Component.translatableWithFallback(
                "tooltip.latexcraft.v3_chrome_polymer_crossbow.ability",
                "Right-Click — 3-Bolt Burst (1.8s Swift Reload): Fires 3 rapid pressurized bolts that pierce burst i-frames."
        ).withStyle(ChatFormatting.WHITE));
        tooltipAdder.accept(Component.translatableWithFallback(
                "tooltip.latexcraft.v3_chrome_polymer_crossbow.passive",
                "Bolts coat targets in Black Goo & Slowness; Speed or Haste accelerates reload to 1.2s."
        ).withStyle(ChatFormatting.GRAY));
    }
}
