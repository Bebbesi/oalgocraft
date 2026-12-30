package com.latexcraft.v2.effect;

import com.latexcraft.v2.ModIdsV2;
import java.util.Map;
import java.util.Optional;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.effect.MobEffect;
import net.minecraft.world.effect.MobEffectCategory;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.ai.attributes.AttributeModifier;
import net.minecraft.world.entity.ai.attributes.Attributes;
import net.minecraft.world.phys.Vec3;

/**
 * {@code rubber_bound} — applied by {@code rubber_rope_launcher} and Leviathan snares.
 *
 * <p>Applies heavy slowness, elastically pulls the bound entity back toward its recorded anchor
 * coordinates, and deals periodic rope-tension damage when straining against the tether.
 */
public class RubberBoundEffect extends MobEffect {
    public static final int RUBBER_BOUND_COLOR_RGB = 0x2A2336;

    private static final Map<UUID, Vec3> ANCHORS = new ConcurrentHashMap<>();
    private final DustParticleOptions ropeDust =
            new DustParticleOptions(RUBBER_BOUND_COLOR_RGB, 0.85f);

    public RubberBoundEffect() {
        super(
                MobEffectCategory.HARMFUL,
                RUBBER_BOUND_COLOR_RGB,
                new DustParticleOptions(RUBBER_BOUND_COLOR_RGB, 0.85f));

        this.addAttributeModifier(
                Attributes.MOVEMENT_SPEED,
                ModIdsV2.id("effect_rubber_bound_slow"),
                -0.55,
                AttributeModifier.Operation.ADD_MULTIPLIED_TOTAL);
        this.addAttributeModifier(
                Attributes.JUMP_STRENGTH,
                ModIdsV2.id("effect_rubber_bound_jump"),
                -0.40,
                AttributeModifier.Operation.ADD_MULTIPLIED_TOTAL);
    }

    /** Records or updates the world-space anchor coordinates for a bound entity. */
    public static void setAnchor(UUID entityId, Vec3 anchorPos) {
        if (entityId != null && anchorPos != null) {
            ANCHORS.put(entityId, anchorPos);
        }
    }

    /** Returns the recorded anchor coordinates for a bound entity, if present. */
    public static Optional<Vec3> getAnchor(UUID entityId) {
        if (entityId == null) {
            return Optional.empty();
        }
        return Optional.ofNullable(ANCHORS.get(entityId));
    }

    /** Removes the anchor record for an entity when the effect ends or the entity leaves. */
    public static void clearAnchor(UUID entityId) {
        if (entityId != null) {
            ANCHORS.remove(entityId);
        }
    }

    /** Clears all cached anchor coordinates (for server shutdown or unit tests). */
    public static void clearAllAnchors() {
        ANCHORS.clear();
    }

    @Override
    public void onEffectStarted(LivingEntity entity, int amplifier) {
        super.onEffectStarted(entity, amplifier);
        ANCHORS.putIfAbsent(entity.getUUID(), entity.position());
    }

    @Override
    public void onMobRemoved(
            ServerLevel level, LivingEntity entity, int amplifier, Entity.RemovalReason reason) {
        super.onMobRemoved(level, entity, amplifier, reason);
        clearAnchor(entity.getUUID());
    }

    @Override
    public boolean shouldApplyEffectTickThisTick(int duration, int amplifier) {
        return duration > 0;
    }

    @Override
    public boolean applyEffectTick(ServerLevel level, LivingEntity entity, int amplifier) {
        if (!entity.isAlive()) {
            clearAnchor(entity.getUUID());
            return false;
        }
        UUID entityId = entity.getUUID();
        Vec3 anchor = ANCHORS.get(entityId);
        if (anchor == null) {
            anchor = entity.position();
            ANCHORS.put(entityId, anchor);
        }
        EffectMathV2.Vec3d pull = EffectMathV2.computeBoundPullVector(
                entity.getX(),
                entity.getY(),
                entity.getZ(),
                anchor.x,
                anchor.y,
                anchor.z,
                EffectMathV2.DEFAULT_BOUND_SLACK_RADIUS,
                amplifier);

        if (pull.lengthSquared() > 1.0e-6) {
            Vec3 vel = entity.getDeltaMovement();
            entity.setDeltaMovement(vel.x * 0.5 + pull.x(), vel.y * 0.7 + pull.y(), vel.z * 0.5 + pull.z());
            entity.syncVelocity = true;
        }

        if (EffectMathV2.shouldTickBoundTension(entity.tickCount, amplifier)) {
            double dist = entity.position().distanceTo(anchor);
            float tensionDamage = EffectMathV2.computeBoundTensionDamage(
                    dist, EffectMathV2.DEFAULT_BOUND_SLACK_RADIUS, amplifier);
            if (tensionDamage > 0.0f) {
                entity.hurtServer(level, level.damageSources().generic(), tensionDamage);
            }
            level.sendParticles(
                    ropeDust,
                    entity.getX(),
                    entity.getY() + entity.getBbHeight() * 0.45,
                    entity.getZ(),
                    3,
                    0.25,
                    0.25,
                    0.25,
                    0.01);
        }
        return true;
    }
}
