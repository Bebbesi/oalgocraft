package com.latexcraft.v3.weapon.ranged;

import com.latexcraft.item.weapon.RubberSteelMaterial;
import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v2.effect.ModEffectsV2;
import java.util.function.Consumer;
import net.minecraft.ChatFormatting;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.network.chat.Component;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundSource;
import net.minecraft.stats.Stats;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.entity.EquipmentSlotGroup;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.ai.attributes.AttributeModifier;
import net.minecraft.world.entity.ai.attributes.Attributes;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Rarity;
import net.minecraft.world.item.TooltipFlag;
import net.minecraft.world.item.component.ItemAttributeModifiers;
import net.minecraft.world.item.component.SwingAnimation;
import net.minecraft.world.item.component.TooltipDisplay;
import net.minecraft.world.level.Level;
import net.minecraft.world.phys.Vec3;

/**
 * Weapon 4: Molten Core Conduit Staff ({@code latexcraft:v3_molten_core_staff}).
 *
 * <p>Volcanic obsidian-quartz conduit staff that launches explosive molten black-latex globs
 * ({@link MoltenCoreGlobProjectileEntity}) on a crisp {@code 2.5s} ({@code 50}-tick) cooldown,
 * coating and scorching every hostile within its blast radius without destroying blocks.
 */
public final class MoltenCoreStaffItem extends Item {

    private static final DustParticleOptions MOLTEN_ORANGE_DUST =
            new DustParticleOptions(RangedWeaponsV3Math.MOLTEN_COLOR_ORANGE_RGB, 1.15F);
    private static final DustParticleOptions OBSIDIAN_LATEX_DUST =
            new DustParticleOptions(RangedWeaponsV3Math.MOLTEN_COLOR_OBSIDIAN_RGB, 1.00F);

    public MoltenCoreStaffItem(Item.Properties properties) {
        super(properties);
    }

    public static Item.Properties applyProperties(Item.Properties properties) {
        properties.stacksTo(1)
                .rarity(Rarity.EPIC)
                .fireResistant();
        return RubberSteelMaterial.applyMeleeWeaponProperties(
                properties,
                RangedWeaponsV3Math.STAFF_DURABILITY,
                RangedWeaponsV3Math.STAFF_ATTACK_DAMAGE_MODIFIER,
                RangedWeaponsV3Math.STAFF_ATTACK_SPEED_MODIFIER,
                createAttributes(),
                0.0F
        );
    }

    public static ItemAttributeModifiers createAttributes() {
        return ItemAttributeModifiers.builder()
                .add(
                        Attributes.ATTACK_DAMAGE,
                        new AttributeModifier(
                                BASE_ATTACK_DAMAGE_ID,
                                RangedWeaponsV3Math.STAFF_ATTACK_DAMAGE_MODIFIER,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.MAINHAND
                )
                .add(
                        Attributes.ATTACK_SPEED,
                        new AttributeModifier(
                                BASE_ATTACK_SPEED_ID,
                                RangedWeaponsV3Math.STAFF_ATTACK_SPEED_MODIFIER,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.MAINHAND
                )
                .add(
                        Attributes.ENTITY_INTERACTION_RANGE,
                        new AttributeModifier(
                                RangedWeaponsV3Ids.id(RangedWeaponsV3Ids.MOLTEN_STAFF_REACH_MODIFIER_PATH),
                                RangedWeaponsV3Math.STAFF_REACH_BONUS,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.MAINHAND
                )
                .build();
    }

    @Override
    public void hurtEnemy(ItemStack stack, LivingEntity target, LivingEntity attacker) {
        super.hurtEnemy(stack, target, attacker);
        if (!(attacker.level() instanceof ServerLevel serverLevel)) {
            return;
        }
        target.igniteForSeconds(3.0F);
        ModEffectsV2.applyBlackGooCoating(target, 100, 0);
        double midY = target.getY() + target.getBbHeight() * 0.55;
        serverLevel.sendParticles(MOLTEN_ORANGE_DUST, target.getX(), midY, target.getZ(), 5, 0.22, 0.22, 0.22, 0.04);
        serverLevel.sendParticles(ParticleTypes.FLAME, target.getX(), midY, target.getZ(), 4, 0.18, 0.18, 0.18, 0.04);
        serverLevel.playSound(
                null,
                target.getX(),
                midY,
                target.getZ(),
                ModSoundsV2.V9_MAGMA_SALAMANDER_HISS.get(),
                SoundSource.PLAYERS,
                0.65F,
                1.18F
        );
    }

    @Override
    public InteractionResult use(Level level, Player player, InteractionHand hand) {
        ItemStack stack = player.getItemInHand(hand);
        if (player.getCooldowns().isOnCooldown(stack)) {
            return InteractionResult.PASS;
        }

        if (level instanceof ServerLevel serverLevel) {
            MoltenCoreGlobProjectileEntity glob = new MoltenCoreGlobProjectileEntity(serverLevel, player, stack.copy());
            glob.shootFromRotation(
                    player,
                    player.getXRot(),
                    player.getYRot(),
                    0.0F,
                    RangedWeaponsV3Math.MOLTEN_GLOB_SPEED,
                    RangedWeaponsV3Math.MOLTEN_GLOB_INACCURACY
            );
            serverLevel.addFreshEntity(glob);

            Vec3 look = player.getLookAngle();
            double cx = player.getX() + look.x * 0.85;
            double cy = player.getEyeY() - 0.10 + look.y * 0.85;
            double cz = player.getZ() + look.z * 0.85;

            serverLevel.sendParticles(MOLTEN_ORANGE_DUST, cx, cy, cz, 8, 0.16, 0.16, 0.16, 0.05);
            serverLevel.sendParticles(OBSIDIAN_LATEX_DUST, cx, cy, cz, 5, 0.14, 0.14, 0.14, 0.04);
            serverLevel.sendParticles(ParticleTypes.FLAME, cx, cy, cz, 5, 0.12, 0.12, 0.12, 0.05);

            serverLevel.playSound(
                    null,
                    player.getX(),
                    player.getEyeY(),
                    player.getZ(),
                    ModSoundsV2.V9_MAGMA_SALAMANDER_HISS.get(),
                    SoundSource.PLAYERS,
                    0.82F,
                    0.95F + serverLevel.getRandom().nextFloat() * 0.16F
            );

            stack.hurtAndBreak(2, player, RangedWeaponsV3Support.slotForHand(hand));
            player.getCooldowns().addCooldown(stack, RangedWeaponsV3Math.STAFF_COOLDOWN_TICKS);
            player.awardStat(Stats.ITEM_USED.get(this));
            player.swing(hand, SwingAnimation.DEFAULT, true);
        }

        return InteractionResult.SUCCESS;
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
                "tooltip.latexcraft.v3_molten_core_staff.lore",
                "Volcanic obsidian-quartz conduit staff channeling pressurized molten black latex."
        ).withStyle(ChatFormatting.GOLD, ChatFormatting.ITALIC));
        tooltipAdder.accept(Component.translatableWithFallback(
                "tooltip.latexcraft.v3_molten_core_staff.ability",
                "Right-Click — Molten Latex Glob (2.5s CD): Fires an explosive molten glob that coats & scorches hostiles in a 3.8m radius."
        ).withStyle(ChatFormatting.RED));
        tooltipAdder.accept(Component.translatableWithFallback(
                "tooltip.latexcraft.v3_molten_core_staff.passive",
                "Fireproof conduit; melee blows ignite foes and coat them in burning Black Goo."
        ).withStyle(ChatFormatting.GRAY));
    }
}
