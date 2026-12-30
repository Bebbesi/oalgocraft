package com.latexcraft.v2.relic;

import com.latexcraft.item.weapon.RubberSteelMaterial;
import com.latexcraft.v2.ModIdsV2;
import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v2.effect.ModEffectsV2;
import java.util.List;
import java.util.function.Consumer;
import net.minecraft.ChatFormatting;
import net.minecraft.core.BlockPos;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.network.chat.Component;
import net.minecraft.network.protocol.game.ClientboundSetEntityMotionPacket;
import net.minecraft.resources.Identifier;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.sounds.SoundSource;
import net.minecraft.stats.Stats;
import net.minecraft.util.Mth;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.effect.MobEffectInstance;
import net.minecraft.world.effect.MobEffects;
import net.minecraft.world.entity.EquipmentSlot;
import net.minecraft.world.entity.EquipmentSlotGroup;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.Mob;
import net.minecraft.world.entity.MobCategory;
import net.minecraft.world.entity.TamableAnimal;
import net.minecraft.world.entity.ai.attributes.AttributeModifier;
import net.minecraft.world.entity.ai.attributes.Attributes;
import net.minecraft.world.entity.monster.Enemy;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Rarity;
import net.minecraft.world.item.TooltipFlag;
import net.minecraft.world.item.component.ItemAttributeModifiers;
import net.minecraft.world.item.component.TooltipDisplay;
import net.minecraft.world.level.Level;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.Vec3;

/**
 * Boss 9 Signature Weapon: Archon's Eclipse Scythe ({@code latexcraft:archon_eclipse_scythe}).
 *
 * <p>Forged from {@code archon_eclipse_halo} of the Obsidian Eclipse Archon:
 * <ul>
 *   <li><strong>Stats:</strong> {@code 12.5} attack damage, {@code 1.35} attack speed, {@code 1650}
 *       durability, {@code +1.25} reach, fireproof {@link Rarity#EPIC} with epic foil glint.</li>
 *   <li><strong>Right-Click — Twilight Rift Slash (4.5s CD):</strong> executes a border/chunk-safe
 *       eclipse shadow-step and unleashes a sweeping 110-degree, 7.5-block twilight rift crescent
 *       that tears hostile foes with {@code 12.5F} magic-infused damage, Weakness &amp; Darkness,
 *       and an inward eclipse gravity pull. Zero-GC static particles and OpenAL-safe SFX.</li>
 * </ul>
 */
public final class ArchonEclipseScytheItem extends Item {

    public static final Identifier REACH_MODIFIER_ID = ModIdsV2.id("archon_eclipse_scythe_reach");

    private static final ThreadLocal<BlockPos.MutableBlockPos> PROBE_POS =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    private static final DustParticleOptions ECLIPSE_GOLD_DUST =
            new DustParticleOptions(PantheonV8Math.SCYTHE_GOLD_RGB, 1.25F);
    private static final DustParticleOptions ECLIPSE_VIOLET_DUST =
            new DustParticleOptions(PantheonV8Math.SCYTHE_VIOLET_RGB, 1.18F);
    private static final DustParticleOptions ECLIPSE_ROSE_DUST =
            new DustParticleOptions(PantheonV8Math.SCYTHE_ROSE_RGB, 1.10F);

    public ArchonEclipseScytheItem(Item.Properties properties) {
        super(properties);
    }

    public static Item.Properties applyProperties(Item.Properties properties) {
        properties.rarity(Rarity.EPIC).fireResistant();
        return RubberSteelMaterial.applyMeleeWeaponProperties(
                properties,
                PantheonV8Math.SCYTHE_DURABILITY,
                PantheonV8Math.SCYTHE_ATTACK_DAMAGE_MODIFIER,
                PantheonV8Math.SCYTHE_ATTACK_SPEED_MODIFIER,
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
                                PantheonV8Math.SCYTHE_ATTACK_DAMAGE_MODIFIER,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.MAINHAND
                )
                .add(
                        Attributes.ATTACK_SPEED,
                        new AttributeModifier(
                                BASE_ATTACK_SPEED_ID,
                                PantheonV8Math.SCYTHE_ATTACK_SPEED_MODIFIER,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.MAINHAND
                )
                .add(
                        Attributes.ENTITY_INTERACTION_RANGE,
                        new AttributeModifier(
                                REACH_MODIFIER_ID,
                                PantheonV8Math.SCYTHE_REACH_BONUS,
                                AttributeModifier.Operation.ADD_VALUE
                        ),
                        EquipmentSlotGroup.MAINHAND
                )
                .build();
    }

    @Override
    public boolean isFoil(ItemStack stack) {
        return true;
    }

    @Override
    public void hurtEnemy(ItemStack stack, LivingEntity target, LivingEntity attacker) {
        super.hurtEnemy(stack, target, attacker);
        if (!(attacker.level() instanceof ServerLevel serverLevel)) {
            return;
        }
        target.addEffect(
                new MobEffectInstance(MobEffects.WEAKNESS, PantheonV8Math.SCYTHE_MELEE_WEAKNESS_TICKS, 0),
                attacker
        );
        serverLevel.playSound(
                null,
                target.getX(),
                target.getY(),
                target.getZ(),
                ModSoundsV2.V6_MANTIS_SLASH.get(),
                SoundSource.PLAYERS,
                0.65F,
                0.92F + serverLevel.getRandom().nextFloat() * 0.14F
        );
        double midY = target.getY() + target.getBbHeight() * 0.55;
        serverLevel.sendParticles(ECLIPSE_GOLD_DUST, target.getX(), midY, target.getZ(), 4, 0.28, 0.20, 0.28, 0.04);
        serverLevel.sendParticles(ECLIPSE_VIOLET_DUST, target.getX(), midY, target.getZ(), 3, 0.24, 0.22, 0.24, 0.03);
    }

    @Override
    public InteractionResult use(Level level, Player player, InteractionHand hand) {
        ItemStack stack = player.getItemInHand(hand);
        if (player.getCooldowns().isOnCooldown(stack)) {
            return InteractionResult.PASS;
        }
        if (level instanceof ServerLevel serverLevel) {
            performTwilightRiftSlash(serverLevel, player, stack, hand);
        }
        return InteractionResult.SUCCESS;
    }

    private void performTwilightRiftSlash(
            ServerLevel level,
            Player player,
            ItemStack stack,
            InteractionHand hand
    ) {
        Vec3 look = player.getLookAngle();
        double fwdX = look.x;
        double fwdZ = look.z;
        double horizLen = Math.hypot(fwdX, fwdZ);
        if (horizLen < 1.0e-5) {
            float yawRad = (float) Math.toRadians(player.getYRot());
            fwdX = -Math.sin(yawRad);
            fwdZ = Math.cos(yawRad);
        } else {
            fwdX /= horizLen;
            fwdZ /= horizLen;
        }

        // 1. Safe border/chunk/AABB-collision-checked forward shadow-step (blocked while caged or mounted)
        double stepX = player.getX();
        double stepY = player.getY();
        double stepZ = player.getZ();
        if (!ModEffectsV2.isRubberCaged(player) && !player.isPassenger()) {
            double bestDist = findSafeShadowStepDistance(level, player, stepX, stepY, stepZ, fwdX, fwdZ);
            if (bestDist >= 0.75) {
                double destX = stepX + fwdX * bestDist;
                double destZ = stepZ + fwdZ * bestDist;
                player.teleportTo(destX, stepY, destZ);
                player.resetFallDistance();
                stepX = destX;
                stepZ = destZ;
            }
        }

        // 2. Sweep 110-degree, 7.5-block Twilight Rift Crescent from post-step anchor
        double radius = PantheonV8Math.SCYTHE_RIFT_RADIUS;
        double slashY = stepY + 1.05;
        AABB sweepBox = new AABB(
                stepX - radius, stepY - 2.2, stepZ - radius,
                stepX + radius, stepY + 3.4, stepZ + radius
        );
        List<LivingEntity> candidates = level.getEntitiesOfClass(
                LivingEntity.class,
                sweepBox,
                living -> isValidRiftTarget(living, player)
        );

        double vortexX = stepX + fwdX * 2.6;
        double vortexZ = stepZ + fwdZ * 2.6;
        int hitCount = 0;
        for (LivingEntity target : candidates) {
            double tx = target.getX();
            double ty = target.getY() + target.getBbHeight() * 0.5;
            double tz = target.getZ();
            if (!PantheonV8Math.isTargetInEclipseSlashArc(
                    stepX, slashY, stepZ, fwdX, fwdZ, tx, ty, tz)) {
                continue;
            }
            if (!player.hasLineOfSight(target)) {
                continue;
            }
            if (!target.hurtServer(
                    level,
                    level.damageSources().indirectMagic(player, player),
                    PantheonV8Math.SCYTHE_RIFT_DAMAGE
            )) {
                continue;
            }
            target.addEffect(
                    new MobEffectInstance(MobEffects.WEAKNESS, PantheonV8Math.SCYTHE_RIFT_WEAKNESS_TICKS, 0),
                    player
            );
            target.addEffect(
                    new MobEffectInstance(MobEffects.DARKNESS, PantheonV8Math.SCYTHE_RIFT_DARKNESS_TICKS, 0),
                    player
            );
            // Inward eclipse gravity vortex pull toward crescent focus
            double pullDx = vortexX - tx;
            double pullDz = vortexZ - tz;
            double pullDist = Math.hypot(pullDx, pullDz);
            if (pullDist > 0.35) {
                double pullSpeed = PantheonV8Math.computeEclipsePullSpeed(
                        target.getAttributeValue(Attributes.KNOCKBACK_RESISTANCE));
                double vx = (pullDx / pullDist) * pullSpeed;
                double vz = (pullDz / pullDist) * pullSpeed;
                Vec3 cur = target.getDeltaMovement();
                target.setDeltaMovement(cur.x * 0.35 + vx, Math.max(cur.y, 0.22), cur.z * 0.35 + vz);
                target.needsSync = true;
                if (target instanceof ServerPlayer serverPlayer) {
                    serverPlayer.connection.send(new ClientboundSetEntityMotionPacket(serverPlayer));
                }
            }
            hitCount++;
        }

        // 3. Zero-GC gilded-eclipse & violet rift crescent arc particles
        if (level.hasNearbyAlivePlayer(stepX, slashY, stepZ, 64.0)) {
            double baseYaw = Math.atan2(fwdZ, fwdX);
            int arcSteps = 18;
            for (int i = 0; i <= arcSteps; i++) {
                double frac = (double) i / arcSteps;
                double ang = baseYaw + Math.toRadians(-55.0 + 110.0 * frac);
                double cosA = Math.cos(ang);
                double sinA = Math.sin(ang);
                double outerR = 3.2 + Math.sin(frac * Math.PI) * 3.6;
                double px = stepX + cosA * outerR;
                double pz = stepZ + sinA * outerR;
                double py = slashY + Math.sin(frac * Math.PI) * 0.45 - 0.12;
                level.sendParticles(
                        (i & 1) == 0 ? ECLIPSE_GOLD_DUST : ECLIPSE_VIOLET_DUST,
                        px, py, pz,
                        2, 0.08, 0.08, 0.08, 0.02
                );
                if (i % 3 == 0) {
                    level.sendParticles(ECLIPSE_ROSE_DUST,
                            stepX + cosA * (outerR * 0.68), py + 0.15, stepZ + sinA * (outerR * 0.68),
                            1, 0.06, 0.06, 0.06, 0.01);
                    level.sendParticles(ParticleTypes.END_ROD, px, py + 0.2, pz, 1, 0.05, 0.05, 0.05, 0.02);
                }
            }
        }

        // 4. OpenAL-safe audio (<= 1.0F) + cooldown & durability
        level.playSound(
                null,
                stepX, slashY, stepZ,
                ModSoundsV2.V5_EMPRESS_PHASE.get(),
                SoundSource.PLAYERS,
                0.78F,
                1.08F
        );
        level.playSound(
                null,
                stepX, slashY, stepZ,
                ModSoundsV2.V6_MANTIS_SLASH.get(),
                SoundSource.PLAYERS,
                0.85F,
                0.86F
        );

        player.getCooldowns().addCooldown(stack, PantheonV8Math.SCYTHE_COOLDOWN_TICKS);
        player.awardStat(Stats.ITEM_USED.get(this));
        if (!player.getAbilities().instabuild) {
            EquipmentSlot slot = hand == InteractionHand.MAIN_HAND ? EquipmentSlot.MAINHAND : EquipmentSlot.OFFHAND;
            stack.hurtAndBreak(Math.max(1, Math.min(3, hitCount)), player, slot);
        }
    }

    private static double findSafeShadowStepDistance(
            ServerLevel level,
            Player player,
            double ox,
            double oy,
            double oz,
            double fwdX,
            double fwdZ
    ) {
        BlockPos.MutableBlockPos cursor = PROBE_POS.get();
        int footY = Mth.floor(oy);
        double maxStep = PantheonV8Math.SCYTHE_SHADOW_STEP_BLOCKS;
        double safeDist = 0.0;
        for (double d = 0.6; d <= maxStep; d += 0.6) {
            double cx = ox + fwdX * d;
            double cz = oz + fwdZ * d;
            if (!level.getWorldBorder().isWithinBounds(cx, cz)) {
                break;
            }
            int bx = Mth.floor(cx);
            int bz = Mth.floor(cz);
            cursor.set(bx, footY, bz);
            if (level.isOutsideBuildHeight(cursor) || !level.isLoaded(cursor)) {
                break;
            }
            if (!level.getBlockState(cursor).getCollisionShape(level, cursor).isEmpty()) {
                break;
            }
            cursor.set(bx, footY + 1, bz);
            if (level.isOutsideBuildHeight(cursor)
                    || !level.getBlockState(cursor).getCollisionShape(level, cursor).isEmpty()) {
                break;
            }
            AABB movedBox = player.getBoundingBox().move(fwdX * d, 0.0, fwdZ * d);
            if (!level.noCollision(player, movedBox)) {
                break;
            }
            safeDist = d;
        }
        return safeDist;
    }

    private static boolean isValidRiftTarget(LivingEntity target, Player attacker) {
        if (target == null
                || target == attacker
                || !target.isAlive()
                || target.isSpectator()
                || target.isAlliedTo(attacker)) {
            return false;
        }
        if (target instanceof Player other) {
            return !other.isCreative() && attacker.canHarmPlayer(other);
        }
        if (target instanceof TamableAnimal pet && pet.isOwnedBy(attacker)) {
            return false;
        }
        if (target instanceof Enemy || target.getType().getCategory() == MobCategory.MONSTER) {
            return true;
        }
        if (target instanceof Mob mob) {
            return mob.getTarget() == attacker || mob.getLastHurtByMob() == attacker;
        }
        return target == attacker.getLastHurtByMob();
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
                "tooltip.latexcraft.archon_eclipse_scythe.lore",
                "Crescent eclipse reaper forged from the Obsidian Eclipse Archon's fallen halo."
        ).withStyle(ChatFormatting.GOLD, ChatFormatting.ITALIC));
        tooltipAdder.accept(Component.translatableWithFallback(
                "tooltip.latexcraft.archon_eclipse_scythe.ability",
                "Right-Click — Twilight Rift Slash (4.5s CD): Shadow-step & cleave a 7.5m eclipse crescent pulling foes inward."
        ).withStyle(ChatFormatting.LIGHT_PURPLE));
        tooltipAdder.accept(Component.translatableWithFallback(
                "tooltip.latexcraft.archon_eclipse_scythe.passive",
                "Melee hits sear targets with Eclipse Weakness. Repairable with Rubber-Steel Ingots."
        ).withStyle(ChatFormatting.GRAY));
    }
}
