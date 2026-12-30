package com.latexcraft.v2.relic;

import com.latexcraft.item.weapon.RubberSteelMaterial;
import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.ModSoundsV2;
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
import net.minecraft.world.damagesource.DamageSource;
import net.minecraft.world.entity.EquipmentSlot;
import net.minecraft.world.entity.EquipmentSlotGroup;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.Mob;
import net.minecraft.world.entity.MobCategory;
import net.minecraft.world.entity.ai.attributes.AttributeModifier;
import net.minecraft.world.entity.ai.attributes.Attributes;
import net.minecraft.world.entity.monster.Monster;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Rarity;
import net.minecraft.world.item.TooltipFlag;
import net.minecraft.world.item.component.ItemAttributeModifiers;
import net.minecraft.world.item.component.TooltipDisplay;
import net.minecraft.world.level.ClipContext;
import net.minecraft.world.level.Level;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.HitResult;
import net.minecraft.world.phys.Vec3;

/**
 * Signature Boss Weapon 3: Architect Arc-Lance ({@code latexcraft:architect_arc_lance}).
 *
 * <p>Forged from the {@code latexcraft:architect_prime_core} dropped by the Chrome Architect
 * Warden:
 * <ul>
 *   <li><b>Stats:</b> {@code 10.0} attack damage ({@code 1.0} base + {@code 9.0} modifier),
 *       {@code 1.5} attack speed ({@code 4.0 - 2.5}), {@code +0.5} lance reach, {@code 1400}
 *       durability, fireproof {@link Rarity#EPIC}.</li>
 *   <li><b>Right-Click — Arc-Beam Discharge ({@code 4.5s} / {@code 90}-tick cooldown):</b> fires
 *       a piercing {@code 14}-block cyan plasma beam ray damaging all hostiles in the corridor
 *       with knockback and a crisp cyan electric spark trail.</li>
 * </ul>
 */
public class ArchitectArcLanceItem extends Item {

    public static final Identifier REACH_MODIFIER_ID = ModIdsV2.id("architect_arc_lance_reach");

    // Preallocated static particle options (zero per-discharge GC allocation)
    private static final DustParticleOptions CYAN_CORE_DUST =
            new DustParticleOptions(0x3AF2FF, 1.20F);
    private static final DustParticleOptions CHROME_ARC_DUST =
            new DustParticleOptions(0xB8F5FF, 0.90F);

    public ArchitectArcLanceItem(Item.Properties properties) {
        super(properties);
    }

    public static Item.Properties applyProperties(Item.Properties properties) {
        properties.stacksTo(1)
                .rarity(Rarity.EPIC)
                .fireResistant();
        return RubberSteelMaterial.applyMeleeWeaponProperties(
                properties,
                ArchitectArcLanceMath.DURABILITY,
                ArchitectArcLanceMath.ATTACK_DAMAGE_MODIFIER,
                ArchitectArcLanceMath.ATTACK_SPEED_MODIFIER,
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
                                ArchitectArcLanceMath.ATTACK_DAMAGE_MODIFIER,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.MAINHAND
                )
                .add(
                        Attributes.ATTACK_SPEED,
                        new AttributeModifier(
                                BASE_ATTACK_SPEED_ID,
                                ArchitectArcLanceMath.ATTACK_SPEED_MODIFIER,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.MAINHAND
                )
                .add(
                        Attributes.ENTITY_INTERACTION_RANGE,
                        new AttributeModifier(
                                REACH_MODIFIER_ID,
                                ArchitectArcLanceMath.REACH_BONUS,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.MAINHAND
                )
                .build();
    }

    @Override
    public void hurtEnemy(ItemStack stack, LivingEntity target, LivingEntity attacker) {
        super.hurtEnemy(stack, target, attacker);
        if (attacker.level() instanceof ServerLevel serverLevel) {
            double midY = target.getY() + target.getBbHeight() * 0.55;
            serverLevel.sendParticles(
                    ParticleTypes.ELECTRIC_SPARK,
                    target.getX(),
                    midY,
                    target.getZ(),
                    4,
                    0.22,
                    0.22,
                    0.22,
                    0.08
            );
            serverLevel.sendParticles(
                    CYAN_CORE_DUST,
                    target.getX(),
                    midY,
                    target.getZ(),
                    3,
                    0.18,
                    0.18,
                    0.18,
                    0.03
            );
        }
    }

    @Override
    public InteractionResult use(Level level, Player player, InteractionHand hand) {
        ItemStack stack = player.getItemInHand(hand);
        if (player.getCooldowns().isOnCooldown(stack)) {
            return InteractionResult.PASS;
        }

        if (level instanceof ServerLevel serverLevel) {
            fireArcBeamDischarge(serverLevel, player, stack, hand);
        }
        return InteractionResult.SUCCESS;
    }

    private void fireArcBeamDischarge(
            ServerLevel level,
            Player player,
            ItemStack stack,
            InteractionHand hand
    ) {
        Vec3 look = player.getLookAngle();
        double lookLen = look.length();
        Vec3 dir = lookLen > 1.0e-5 ? look.scale(1.0 / lookLen) : new Vec3(0.0, 0.0, 1.0);
        Vec3 eyePos = player.getEyePosition();
        Vec3 muzzle = eyePos.add(dir.x * 0.45, -0.10 + dir.y * 0.45, dir.z * 0.45);
        Vec3 maxEnd = muzzle.add(dir.scale(ArchitectArcLanceMath.BEAM_RANGE));

        // Clip against solid world geometry while piercing all hostile entities along the clear corridor
        BlockHitResult clip = level.clip(new ClipContext(
                muzzle,
                maxEnd,
                ClipContext.Block.COLLIDER,
                ClipContext.Fluid.NONE,
                player
        ));
        double effectiveRange = clip.getType() == HitResult.Type.BLOCK
                ? Math.clamp(muzzle.distanceTo(clip.getLocation()), 0.5, ArchitectArcLanceMath.BEAM_RANGE)
                : ArchitectArcLanceMath.BEAM_RANGE;
        Vec3 beamEnd = muzzle.add(dir.scale(effectiveRange));

        // Bounding box tightly enclosing the beam corridor
        AABB corridorBox = new AABB(muzzle, beamEnd).inflate(ArchitectArcLanceMath.BEAM_CORRIDOR_RADIUS + 1.0);
        List<LivingEntity> candidates = level.getEntitiesOfClass(
                LivingEntity.class,
                corridorBox,
                entity -> isHostileBeamTarget(player, entity)
        );

        DamageSource plasmaDamage = level.damageSources().indirectMagic(player, player);
        int impactSparkBudget = 0;

        for (LivingEntity target : candidates) {
            double tx = target.getX() - muzzle.x;
            double ty = (target.getY() + target.getBbHeight() * 0.5) - muzzle.y;
            double tz = target.getZ() - muzzle.z;
            double targetHalfExtent = Math.min(1.25, target.getBbWidth() * 0.5);

            if (!ArchitectArcLanceMath.isTargetInBeamCorridor(
                    tx, ty, tz,
                    dir.x, dir.y, dir.z,
                    effectiveRange,
                    targetHalfExtent
            )) {
                continue;
            }

            target.hurtServer(level, plasmaDamage, ArchitectArcLanceMath.BEAM_DAMAGE);

            double kbRes = target.getAttributeValue(Attributes.KNOCKBACK_RESISTANCE);
            ArchitectArcLanceMath.Vec3d impulse =
                    ArchitectArcLanceMath.computeBeamKnockback(dir.x, dir.z, kbRes);
            Vec3 currentVel = target.getDeltaMovement();
            target.setDeltaMovement(
                    currentVel.x * 0.25 + impulse.x(),
                    Math.max(currentVel.y, impulse.y()),
                    currentVel.z * 0.25 + impulse.z()
            );
            target.needsSync = true;
            if (target instanceof ServerPlayer serverPlayer) {
                serverPlayer.connection.send(new ClientboundSetEntityMotionPacket(serverPlayer));
            }

            // Cap per-shot target impact particles so hitting a swarm stays 100% TPS-safe
            if (impactSparkBudget < 6) {
                impactSparkBudget++;
                level.sendParticles(
                        ParticleTypes.ELECTRIC_SPARK,
                        target.getX(),
                        target.getY() + target.getBbHeight() * 0.55,
                        target.getZ(),
                        5,
                        0.28,
                        0.32,
                        0.28,
                        0.14
                );
            }
        }

        // Cyan plasma beam & electric spark trail
        spawnCyanPlasmaTrail(level, muzzle, dir, effectiveRange);

        // Signature Warden arc-beam discharge audio
        level.playSound(
                null,
                player.getX(),
                player.getY(),
                player.getZ(),
                ModSoundsV2.SENTINEL_BEAM.get(),
                SoundSource.PLAYERS,
                1.10F,
                1.18F + level.getRandom().nextFloat() * 0.12F
        );
        level.playSound(
                null,
                player.getX(),
                player.getY(),
                player.getZ(),
                ModSoundsV2.PORTAL_HUM.get(),
                SoundSource.PLAYERS,
                0.45F,
                1.65F
        );

        stack.hurtAndBreak(ArchitectArcLanceMath.BEAM_DURABILITY_COST, player, slotForHand(hand));
        player.awardStat(Stats.ITEM_USED.get(this));
        player.getCooldowns().addCooldown(stack, ArchitectArcLanceMath.BEAM_COOLDOWN_TICKS);
    }

    private static boolean isHostileBeamTarget(Player wielder, LivingEntity candidate) {
        if (candidate == null
                || candidate == wielder
                || !candidate.isAlive()
                || candidate.isSpectator()
                || candidate.isAlliedTo(wielder)) {
            return false;
        }
        if (candidate instanceof Monster || candidate.getType().getCategory() == MobCategory.MONSTER) {
            return true;
        }
        return candidate instanceof Mob mob && mob.getTarget() == wielder;
    }

    private static void spawnCyanPlasmaTrail(
            ServerLevel level,
            Vec3 muzzle,
            Vec3 dir,
            double effectiveRange
    ) {
        int steps = ArchitectArcLanceMath.computeTrailSampleCount(effectiveRange);
        // Muzzle flash burst
        level.sendParticles(
                ParticleTypes.ELECTRIC_SPARK,
                muzzle.x + dir.x * 0.35,
                muzzle.y + dir.y * 0.35,
                muzzle.z + dir.z * 0.35,
                4,
                0.10,
                0.10,
                0.10,
                0.08
        );

        double startDist = 0.65;
        double span = Math.max(0.1, effectiveRange - startDist);
        for (int i = 0; i < steps; i++) {
            double frac = steps == 1 ? 1.0 : (double) i / (double) (steps - 1);
            double dist = startDist + frac * span;
            double px = muzzle.x + dir.x * dist;
            double py = muzzle.y + dir.y * dist;
            double pz = muzzle.z + dir.z * dist;

            level.sendParticles(
                    (i & 1) == 0 ? CYAN_CORE_DUST : CHROME_ARC_DUST,
                    px,
                    py,
                    pz,
                    2,
                    0.05,
                    0.05,
                    0.05,
                    0.01
            );
            if ((i % 2) == 0) {
                level.sendParticles(
                        ParticleTypes.ELECTRIC_SPARK,
                        px,
                        py,
                        pz,
                        1,
                        0.12,
                        0.12,
                        0.12,
                        0.06
                );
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
                "tooltip.latexcraft.architect_arc_lance.lore",
                "Forged from the Prime Core of the Chrome Architect Warden."
        ).withStyle(ChatFormatting.AQUA, ChatFormatting.ITALIC));
        tooltipAdder.accept(Component.translatableWithFallback(
                "tooltip.latexcraft.architect_arc_lance.ability",
                "Right-click — Arc-Beam Discharge: Fires a piercing 14-block cyan plasma beam with knockback (4.5s cooldown)."
        ).withStyle(ChatFormatting.BLUE));
        tooltipAdder.accept(Component.translatableWithFallback(
                "tooltip.latexcraft.architect_arc_lance.passive",
                "Melee thrusts discharge high-voltage cyan arcs across targets."
        ).withStyle(ChatFormatting.GRAY));
    }
}
