package com.latexcraft.v2.relic;

import com.latexcraft.item.weapon.RubberSteelMaterial;
import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v2.effect.ModEffectsV2;
import java.util.List;
import java.util.function.Consumer;
import net.minecraft.ChatFormatting;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.network.chat.Component;
import net.minecraft.network.protocol.game.ClientboundSetEntityMotionPacket;
import net.minecraft.resources.Identifier;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.sounds.SoundSource;
import net.minecraft.stats.Stats;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.effect.MobEffectInstance;
import net.minecraft.world.effect.MobEffects;
import net.minecraft.world.entity.EquipmentSlot;
import net.minecraft.world.entity.EquipmentSlotGroup;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.Mob;
import net.minecraft.world.entity.ai.attributes.AttributeModifier;
import net.minecraft.world.entity.ai.attributes.Attributes;
import net.minecraft.world.entity.monster.Enemy;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Rarity;
import net.minecraft.world.item.TooltipFlag;
import net.minecraft.world.item.component.ItemAttributeModifiers;
import net.minecraft.world.item.component.SwingAnimation;
import net.minecraft.world.item.component.TooltipDisplay;
import net.minecraft.world.level.Level;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.Vec3;

/**
 * Signature Boss Weapon 1: Sovereign Abyssal Whip ({@code latexcraft:sovereign_abyssal_whip}).
 *
 * <p>Forged from the {@code sovereign_abyssal_crown} of the Abyssal Tentacle Sovereign:
 * <ul>
 *   <li><strong>Stats:</strong> {@code 9.5} attack damage, {@code 1.6} attack speed, {@code 1200}
 *       durability, {@code 5.5}-block whip reach, fireproof {@link Rarity#EPIC}.</li>
 *   <li><strong>Right-Click — Abyssal Lash (4s cooldown):</strong> 10-block forward cone sweep
 *       drawing hostile entities inward while inflicting Slowness II (3s),
 *       {@link ModEffectsV2#GOO_COATED_BLACK}, sweeping purple tentacle arc particles, and custom
 *       {@link ModSoundsV2#V3_TENTACLE_WHIP_SLITHER} audio.</li>
 * </ul>
 */
public final class SovereignAbyssalWhipItem extends Item {
    public static final Identifier REACH_MODIFIER_ID = ModIdsV2.id("sovereign_abyssal_whip_reach");

    private static final DustParticleOptions ABYSSAL_PURPLE_DUST =
            new DustParticleOptions(SovereignAbyssalWhipMath.ABYSSAL_PURPLE_RGB, 1.20F);
    private static final DustParticleOptions SOVEREIGN_ROSE_DUST =
            new DustParticleOptions(SovereignAbyssalWhipMath.SOVEREIGN_ROSE_RGB, 0.95F);
    private static final DustParticleOptions OBSIDIAN_INK_DUST =
            new DustParticleOptions(SovereignAbyssalWhipMath.OBSIDIAN_INK_RGB, 1.05F);

    private static final double[] TENTACLE_STRAND_OFFSETS = {-0.85, 0.0, 0.85};

    public SovereignAbyssalWhipItem(Item.Properties properties) {
        super(properties);
    }

    public static Item.Properties applyProperties(Item.Properties properties) {
        properties.rarity(Rarity.EPIC).fireResistant();
        return RubberSteelMaterial.applyMeleeWeaponProperties(
                properties,
                SovereignAbyssalWhipMath.DURABILITY,
                SovereignAbyssalWhipMath.ATTACK_DAMAGE_MODIFIER,
                SovereignAbyssalWhipMath.ATTACK_SPEED_MODIFIER,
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
                                SovereignAbyssalWhipMath.ATTACK_DAMAGE_MODIFIER,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.MAINHAND
                )
                .add(
                        Attributes.ATTACK_SPEED,
                        new AttributeModifier(
                                BASE_ATTACK_SPEED_ID,
                                SovereignAbyssalWhipMath.ATTACK_SPEED_MODIFIER,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.MAINHAND
                )
                .add(
                        Attributes.ENTITY_INTERACTION_RANGE,
                        new AttributeModifier(
                                REACH_MODIFIER_ID,
                                SovereignAbyssalWhipMath.REACH_BONUS,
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
        ModEffectsV2.applyBlackGooCoating(target, SovereignAbyssalWhipMath.MELEE_GOO_COATING_TICKS, 0);
        serverLevel.playSound(
                null,
                target.getX(),
                target.getY(),
                target.getZ(),
                ModSoundsV2.V3_TENTACLE_WHIP_SLITHER.get(),
                SoundSource.PLAYERS,
                0.78F,
                1.18F + serverLevel.getRandom().nextFloat() * 0.16F
        );
        double midY = target.getY() + target.getBbHeight() * 0.55;
        serverLevel.sendParticles(ABYSSAL_PURPLE_DUST, target.getX(), midY, target.getZ(), 5, 0.28, 0.22, 0.28, 0.04);
        serverLevel.sendParticles(SOVEREIGN_ROSE_DUST, target.getX(), midY, target.getZ(), 3, 0.20, 0.18, 0.20, 0.03);
    }

    @Override
    public InteractionResult use(Level level, Player player, InteractionHand hand) {
        ItemStack stack = player.getItemInHand(hand);
        if (player.getCooldowns().isOnCooldown(stack)) {
            return InteractionResult.PASS;
        }

        if (level instanceof ServerLevel serverLevel) {
            performAbyssalLash(serverLevel, player, stack, hand);
        }
        return InteractionResult.SUCCESS;
    }

    private void performAbyssalLash(
            ServerLevel level,
            Player player,
            ItemStack stack,
            InteractionHand hand
    ) {
        Vec3 eye = player.getEyePosition();
        Vec3 look = player.getLookAngle().normalize();
        double range = SovereignAbyssalWhipMath.LASH_CONE_RANGE;
        AABB searchBox = player.getBoundingBox().expandTowards(look.scale(range)).inflate(3.5);

        List<LivingEntity> candidates = level.getEntitiesOfClass(
                LivingEntity.class,
                searchBox,
                living -> isValidAbyssalLashTarget(living, player)
        );

        int caught = 0;
        for (LivingEntity target : candidates) {
            double dx = target.getX() - eye.x;
            double dy = (target.getY() + target.getBbHeight() * 0.5) - eye.y;
            double dz = target.getZ() - eye.z;
            if (!SovereignAbyssalWhipMath.isInAbyssalLashCone(dx, dy, dz, look.x, look.y, look.z)) {
                continue;
            }
            if (!player.hasLineOfSight(target)) {
                continue;
            }

            // Deal sweeping abyssal lash strike damage
            target.hurtServer(
                    level,
                    level.damageSources().playerAttack(player),
                    SovereignAbyssalWhipMath.LASH_SWEEP_DAMAGE
            );

            // Apply Slowness II (3s) + Black Goo Coating (4s)
            target.addEffect(
                    new MobEffectInstance(
                            MobEffects.SLOWNESS,
                            SovereignAbyssalWhipMath.LASH_SLOWNESS_TICKS,
                            SovereignAbyssalWhipMath.LASH_SLOWNESS_AMPLIFIER,
                            false,
                            true,
                            true
                    ),
                    player
            );
            ModEffectsV2.applyBlackGooCoating(target, SovereignAbyssalWhipMath.LASH_GOO_COATING_TICKS, 0);

            // Pull hostile entity inward toward the wielder
            double kbRes = target.getAttributeValue(Attributes.KNOCKBACK_RESISTANCE);
            SovereignAbyssalWhipMath.Vec3d pull = SovereignAbyssalWhipMath.computeAbyssalPullVector(
                    player.getX() - target.getX(),
                    player.getY() - target.getY(),
                    player.getZ() - target.getZ(),
                    kbRes
            );
            Vec3 cur = target.getDeltaMovement();
            target.setDeltaMovement(
                    cur.x * 0.25 + pull.x(),
                    Math.max(cur.y * 0.35, pull.y()),
                    cur.z * 0.25 + pull.z()
            );
            target.needsSync = true;
            if (target instanceof ServerPlayer serverPlayer) {
                serverPlayer.connection.send(new ClientboundSetEntityMotionPacket(serverPlayer));
            }

            // Cap per-lash impact bursts so sweeping a dense mob group stays 100% TPS-safe
            if (caught < 6) {
                double midY = target.getY() + target.getBbHeight() * 0.55;
                level.sendParticles(ABYSSAL_PURPLE_DUST, target.getX(), midY, target.getZ(), 5, 0.30, 0.25, 0.30, 0.05);
                level.sendParticles(SOVEREIGN_ROSE_DUST, target.getX(), midY, target.getZ(), 3, 0.24, 0.20, 0.24, 0.04);
            }
            caught++;
        }

        // Play custom ModSoundsV2 Abyssal Whip lash audio (+ bass impact slam when hostiles caught)
        level.playSound(
                null,
                player.getX(),
                player.getY(),
                player.getZ(),
                ModSoundsV2.V3_TENTACLE_WHIP_SLITHER.get(),
                SoundSource.PLAYERS,
                1.05F,
                0.92F + level.getRandom().nextFloat() * 0.16F
        );
        if (caught > 0) {
            level.playSound(
                    null,
                    player.getX(),
                    player.getY(),
                    player.getZ(),
                    ModSoundsV2.LEVIATHAN_TENTACLE_SLAM.get(),
                    SoundSource.PLAYERS,
                    0.55F,
                    1.28F
            );
        }

        // Render 3-strand sweeping purple tentacle arcs across the 10-block cone
        spawnAbyssalTentacleArcs(level, eye, look);

        // Apply 4s cooldown, durability wear, swing animation, and usage stat
        int wear = caught > 0
                ? SovereignAbyssalWhipMath.LASH_DURABILITY_COST_HIT
                : SovereignAbyssalWhipMath.LASH_DURABILITY_COST_MISS;
        stack.hurtAndBreak(wear, player, slotForHand(hand));
        player.getCooldowns().addCooldown(stack, SovereignAbyssalWhipMath.LASH_COOLDOWN_TICKS);
        player.awardStat(Stats.ITEM_USED.get(this));
        player.swing(hand, SwingAnimation.DEFAULT, true);
    }

    private static boolean isValidAbyssalLashTarget(LivingEntity living, Player player) {
        if (living == null || living == player || !living.isAlive() || living.isSpectator()) {
            return false;
        }
        if (living.isAlliedTo(player)) {
            return false;
        }
        if (living instanceof Enemy) {
            return true;
        }
        if (living instanceof Mob mob && mob.getTarget() == player) {
            return true;
        }
        return living == player.getLastHurtByMob();
    }

    private static void spawnAbyssalTentacleArcs(ServerLevel level, Vec3 eye, Vec3 look) {
        double horizLen = Math.hypot(look.x, look.z);
        double rightX = horizLen > 1.0E-4 ? -look.z / horizLen : 1.0;
        double rightZ = horizLen > 1.0E-4 ? look.x / horizLen : 0.0;
        double startX = eye.x + look.x * 0.45;
        double startY = eye.y - 0.18 + look.y * 0.45;
        double startZ = eye.z + look.z * 0.45;

        int steps = 11;
        for (int s = 0; s < TENTACLE_STRAND_OFFSETS.length; s++) {
            double strandOffset = TENTACLE_STRAND_OFFSETS[s];
            for (int i = 1; i <= steps; i++) {
                double t = (double) i / steps;
                SovereignAbyssalWhipMath.Vec3d pt = SovereignAbyssalWhipMath.sampleTentacleArcPoint(
                        startX,
                        startY,
                        startZ,
                        look.x,
                        look.y,
                        look.z,
                        rightX,
                        rightZ,
                        SovereignAbyssalWhipMath.LASH_CONE_RANGE,
                        strandOffset,
                        t
                );
                DustParticleOptions dust = (i == steps || (s == 1 && (i & 1) == 0))
                        ? SOVEREIGN_ROSE_DUST
                        : ((i % 3 == 0) ? OBSIDIAN_INK_DUST : ABYSSAL_PURPLE_DUST);
                level.sendParticles(dust, pt.x(), pt.y(), pt.z(), 1, 0.05, 0.05, 0.05, 0.02);
                if (i == steps || (s == 1 && i == 6)) {
                    level.sendParticles(ParticleTypes.WITCH, pt.x(), pt.y(), pt.z(), 1, 0.08, 0.08, 0.08, 0.03);
                }
            }
        }
    }

    private static EquipmentSlot slotForHand(InteractionHand hand) {
        return hand == InteractionHand.MAIN_HAND ? EquipmentSlot.MAINHAND : EquipmentSlot.OFFHAND;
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
                "tooltip.latexcraft.sovereign_abyssal_whip.lore",
                "Forged from the Crown of the Abyssal Sovereign; braided with glossy abyssal tendrils."
        ).withStyle(ChatFormatting.DARK_PURPLE, ChatFormatting.ITALIC));
        tooltipAdder.accept(Component.translatableWithFallback(
                "tooltip.latexcraft.sovereign_abyssal_whip.ability",
                "Right-Click — Abyssal Lash (4s CD): 10-block cone sweep pulls hostiles inward, inflicting Slowness II (3s) & Black Goo Coating."
        ).withStyle(ChatFormatting.LIGHT_PURPLE));
        tooltipAdder.accept(Component.translatableWithFallback(
                "tooltip.latexcraft.sovereign_abyssal_whip.passive",
                "Extended 5.5-block whip reach; melee strikes coat foes in Black Liquid Latex."
        ).withStyle(ChatFormatting.GRAY));
    }
}
