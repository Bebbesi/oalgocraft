package com.latexcraft.v3.weapon.ranged;

import com.latexcraft.ModSounds;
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
import net.minecraft.world.effect.MobEffectInstance;
import net.minecraft.world.effect.MobEffects;
import net.minecraft.world.entity.EquipmentSlotGroup;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.ai.attributes.AttributeModifier;
import net.minecraft.world.entity.ai.attributes.Attributes;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.entity.projectile.ProjectileUtil;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Rarity;
import net.minecraft.world.item.TooltipFlag;
import net.minecraft.world.item.component.ItemAttributeModifiers;
import net.minecraft.world.item.component.SwingAnimation;
import net.minecraft.world.item.component.TooltipDisplay;
import net.minecraft.world.level.ClipContext;
import net.minecraft.world.level.Level;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.EntityHitResult;
import net.minecraft.world.phys.HitResult;
import net.minecraft.world.phys.Vec3;

/**
 * Weapon 3: Elastic Tendril Grapple Whip ({@code latexcraft:v3_tendril_grapple_whip}).
 *
 * <p>Long-range elastic latex lash offering a full {@code 7.0}m attack reach ({@code +4.0}
 * {@link Attributes#ENTITY_INTERACTION_RANGE}), coating struck enemies in glossy Black Goo.
 * <ul>
 *   <li><b>Right-Click — 7m Elastic Lash:</b> solid-clipped 7m whip snap dealing {@code 8.0} damage,
 *       coating the target in Black Goo + Slowness II, and tugging light targets inward.</li>
 *   <li><b>Shift + Right-Click — Elastic Tendril Grapple:</b> launches a live-tethered
 *       {@link TendrilGrappleProjectileEntity} up to {@code 22}m that pulls the player toward any
 *       solid block or mob with safe-fall cushioning!</li>
 * </ul>
 */
public final class TendrilGrappleWhipItem extends Item {

    private static final DustParticleOptions MAGENTA_TENDRIL_DUST =
            new DustParticleOptions(RangedWeaponsV3Math.WHIP_COLOR_MAGENTA_RGB, 1.05F);
    private static final DustParticleOptions GLOSSY_LATEX_DUST =
            new DustParticleOptions(RangedWeaponsV3Math.WHIP_COLOR_LATEX_RGB, 0.95F);

    public TendrilGrappleWhipItem(Item.Properties properties) {
        super(properties);
    }

    public static Item.Properties applyProperties(Item.Properties properties) {
        properties.stacksTo(1).rarity(Rarity.RARE);
        return RubberSteelMaterial.applyMeleeWeaponProperties(
                properties,
                RangedWeaponsV3Math.WHIP_DURABILITY,
                RangedWeaponsV3Math.WHIP_ATTACK_DAMAGE_MODIFIER,
                RangedWeaponsV3Math.WHIP_ATTACK_SPEED_MODIFIER,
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
                                RangedWeaponsV3Math.WHIP_ATTACK_DAMAGE_MODIFIER,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.MAINHAND
                )
                .add(
                        Attributes.ATTACK_SPEED,
                        new AttributeModifier(
                                BASE_ATTACK_SPEED_ID,
                                RangedWeaponsV3Math.WHIP_ATTACK_SPEED_MODIFIER,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.MAINHAND
                )
                .add(
                        Attributes.ENTITY_INTERACTION_RANGE,
                        new AttributeModifier(
                                RangedWeaponsV3Ids.id(RangedWeaponsV3Ids.TENDRIL_WHIP_REACH_MODIFIER_PATH),
                                RangedWeaponsV3Math.WHIP_REACH_BONUS,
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
        ModEffectsV2.applyBlackGooCoating(target, RangedWeaponsV3Math.WHIP_MELEE_GOO_TICKS, 0);
        target.addEffect(
                new MobEffectInstance(MobEffects.SLOWNESS, 50, 0, false, true, true),
                attacker
        );
        double midY = target.getY() + target.getBbHeight() * 0.55;
        serverLevel.sendParticles(MAGENTA_TENDRIL_DUST, target.getX(), midY, target.getZ(), 5, 0.24, 0.22, 0.24, 0.04);
        serverLevel.playSound(
                null,
                target.getX(),
                midY,
                target.getZ(),
                ModSoundsV2.V3_WHIP_LASH.get(),
                SoundSource.PLAYERS,
                0.76F,
                1.14F + serverLevel.getRandom().nextFloat() * 0.16F
        );
    }

    @Override
    public InteractionResult use(Level level, Player player, InteractionHand hand) {
        ItemStack stack = player.getItemInHand(hand);
        if (player.getCooldowns().isOnCooldown(stack)) {
            return InteractionResult.PASS;
        }

        if (level instanceof ServerLevel serverLevel) {
            if (player.isShiftKeyDown()) {
                launchGrappleTendril(serverLevel, player, stack, hand);
            } else {
                performElasticLash(serverLevel, player, stack, hand);
            }
        }
        return InteractionResult.SUCCESS;
    }

    private void launchGrappleTendril(
            ServerLevel level,
            Player player,
            ItemStack stack,
            InteractionHand hand
    ) {
        TendrilGrappleProjectileEntity grapple = new TendrilGrappleProjectileEntity(level, player, stack.copy());
        grapple.shootFromRotation(
                player,
                player.getXRot(),
                player.getYRot(),
                0.0F,
                RangedWeaponsV3Math.GRAPPLE_PROJECTILE_SPEED,
                0.25F
        );
        level.addFreshEntity(grapple);

        level.playSound(
                null,
                player.getX(),
                player.getEyeY(),
                player.getZ(),
                ModSounds.WHIP_CRACK.get(),
                SoundSource.PLAYERS,
                0.85F,
                1.24F + level.getRandom().nextFloat() * 0.12F
        );

        stack.hurtAndBreak(2, player, RangedWeaponsV3Support.slotForHand(hand));
        player.getCooldowns().addCooldown(stack, RangedWeaponsV3Math.GRAPPLE_COOLDOWN_TICKS);
        player.awardStat(Stats.ITEM_USED.get(this));
        player.swing(hand, SwingAnimation.DEFAULT, true);
    }

    private void performElasticLash(
            ServerLevel level,
            Player player,
            ItemStack stack,
            InteractionHand hand
    ) {
        Vec3 eye = player.getEyePosition();
        Vec3 look = player.getLookAngle();
        Vec3 farEnd = eye.add(look.scale(RangedWeaponsV3Math.WHIP_LASH_REACH));

        BlockHitResult blockHit = level.clip(new ClipContext(
                eye,
                farEnd,
                ClipContext.Block.COLLIDER,
                ClipContext.Fluid.NONE,
                player
        ));
        Vec3 clippedEnd = blockHit.getType() != HitResult.Type.MISS ? blockHit.getLocation() : farEnd;
        AABB searchBox = new AABB(eye, clippedEnd).inflate(0.95);

        EntityHitResult hit = ProjectileUtil.getEntityHitResult(
                level,
                player,
                eye,
                clippedEnd,
                searchBox,
                entity -> entity instanceof LivingEntity living && RangedWeaponsV3Support.isValidDirectTarget(player, living),
                0.45F
        );

        level.playSound(
                null,
                player.getX(),
                player.getEyeY(),
                player.getZ(),
                ModSoundsV2.V3_TENTACLE_WHIP_SLITHER.get(),
                SoundSource.PLAYERS,
                0.84F,
                1.08F + level.getRandom().nextFloat() * 0.16F
        );

        if (hit != null && hit.getEntity() instanceof LivingEntity target) {
            boolean hurt = target.hurtServer(
                    level,
                    level.damageSources().playerAttack(player),
                    RangedWeaponsV3Math.WHIP_LASH_DAMAGE
            );
            if (hurt) {
                ModEffectsV2.applyBlackGooCoating(target, RangedWeaponsV3Math.WHIP_LASH_GOO_TICKS, 0);
                target.addEffect(
                        new MobEffectInstance(
                                MobEffects.SLOWNESS,
                                RangedWeaponsV3Math.WHIP_LASH_SLOWNESS_TICKS,
                                1,
                                false,
                                true,
                                true
                        ),
                        player
                );

                // Tug light targets inward along the elastic lash
                double kbRes = target.getAttributeValue(Attributes.KNOCKBACK_RESISTANCE);
                double dx = player.getX() - target.getX();
                double dz = player.getZ() - target.getZ();
                double horiz = Math.hypot(dx, dz);
                if (horiz > 1.2) {
                    double tug = RangedWeaponsV3Math.WHIP_LASH_PULL_IMPULSE * (1.0 - Math.clamp(kbRes, 0.0, 0.9) * 0.75);
                    Vec3 cur = target.getDeltaMovement();
                    RangedWeaponsV3Support.applyAndSyncVelocity(
                            target,
                            cur.x * 0.35 + (dx / horiz) * tug,
                            Math.max(cur.y, 0.22),
                            cur.z * 0.35 + (dz / horiz) * tug
                    );
                }
            }

            Vec3 impact = hit.getLocation();
            RangedWeaponsV3Support.spawnParticleLine(
                    level, MAGENTA_TENDRIL_DUST,
                    eye.x, eye.y - 0.18, eye.z,
                    impact.x, impact.y, impact.z,
                    11, 0.04
            );
            level.sendParticles(GLOSSY_LATEX_DUST, impact.x, impact.y, impact.z, 8, 0.22, 0.22, 0.22, 0.05);
            level.sendParticles(ParticleTypes.ITEM_SLIME, impact.x, impact.y, impact.z, 6, 0.20, 0.20, 0.20, 0.05);
            stack.hurtAndBreak(1, player, RangedWeaponsV3Support.slotForHand(hand));
        } else {
            RangedWeaponsV3Support.spawnParticleLine(
                    level, MAGENTA_TENDRIL_DUST,
                    eye.x, eye.y - 0.18, eye.z,
                    clippedEnd.x, clippedEnd.y, clippedEnd.z,
                    10, 0.03
            );
        }

        player.getCooldowns().addCooldown(stack, RangedWeaponsV3Math.WHIP_LASH_COOLDOWN_TICKS);
        player.awardStat(Stats.ITEM_USED.get(this));
        player.swing(hand, SwingAnimation.DEFAULT, true);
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
                "tooltip.latexcraft.v3_tendril_grapple_whip.lore",
                "Braided high-tensile latex tendril lash anchored to a rubber-steel winch handle."
        ).withStyle(ChatFormatting.DARK_PURPLE, ChatFormatting.ITALIC));
        tooltipAdder.accept(Component.translatableWithFallback(
                "tooltip.latexcraft.v3_tendril_grapple_whip.ability",
                "Right-Click: 7m Elastic Lash coats targets in Black Goo. Shift+Right-Click: Launches 22m grapple pulling you to blocks or mobs."
        ).withStyle(ChatFormatting.LIGHT_PURPLE));
        tooltipAdder.accept(Component.translatableWithFallback(
                "tooltip.latexcraft.v3_tendril_grapple_whip.passive",
                "Full 7.0-block attack reach; grappling grants brief Slow Falling to cushion landings."
        ).withStyle(ChatFormatting.GRAY));
    }
}
