package com.latexcraft.v3.mob.lush;

import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v3.audio.LatexSoundThrottle;
import java.util.EnumSet;
import net.minecraft.core.BlockPos;
import net.minecraft.core.SectionPos;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.network.syncher.EntityDataAccessor;
import net.minecraft.network.syncher.EntityDataSerializers;
import net.minecraft.network.syncher.SynchedEntityData;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundEvent;
import net.minecraft.util.Mth;
import net.minecraft.util.RandomSource;
import net.minecraft.world.damagesource.DamageSource;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EntitySpawnReason;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.PathfinderMob;
import net.minecraft.world.entity.ai.attributes.AttributeSupplier;
import net.minecraft.world.entity.ai.attributes.Attributes;
import net.minecraft.world.entity.ai.control.FlyingMoveControl;
import net.minecraft.world.entity.ai.goal.Goal;
import net.minecraft.world.entity.ai.goal.LookAtPlayerGoal;
import net.minecraft.world.entity.ai.goal.target.HurtByTargetGoal;
import net.minecraft.world.entity.ai.navigation.FlyingPathNavigation;
import net.minecraft.world.entity.ai.navigation.PathNavigation;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.ServerLevelAccessor;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.border.WorldBorder;
import net.minecraft.world.phys.Vec3;

/**
 * Canopy Latex Glider ({@code latexcraft:v3_canopy_latex_glider}): graceful gliding glossy
 * membrane mammal/bat ({@code 18 HP}, neutral) swooping silently between giant rainforest canopies.
 *
 * <p>Glides peacefully through the upper canopy band unless provoked; if struck, executes a brief
 * defensive swoop retaliation before banking upward to disengage. Strictly zero-GC soaring flight
 * and dedicated-server safe.
 */
public final class CanopyLatexGliderEntity extends PathfinderMob {

    public static final String ENTITY_ID = "v3_canopy_latex_glider";

    public static final double MAX_HEALTH = 18.0;
    public static final double ARMOR = 1.0;
    public static final double MOVEMENT_SPEED = 0.26;
    public static final double FLYING_SPEED = 0.44;
    public static final double ATTACK_DAMAGE = 4.0;
    public static final double FOLLOW_RANGE = 20.0;
    public static final double KNOCKBACK_RESISTANCE = 0.10;

    public static final double CANOPY_MIN_CLEARANCE = 4.5;
    public static final double CANOPY_MAX_CLEARANCE = 16.0;
    public static final int SWOOP_ANIM_TICKS = 12;
    public static final int AGGRO_TIMEOUT_TICKS = 180;

    private static final byte EVENT_GLIDER_SWOOP = 4;

    private static final DustParticleOptions CANOPY_DEW_DUST =
            new DustParticleOptions(0x52D8C4, 0.65F);
    private static final DustParticleOptions EMERALD_MEMBRANE_DUST =
            new DustParticleOptions(0x389A78, 0.60F);

    private static final EntityDataAccessor<Float> DATA_BANK_ROLL =
            SynchedEntityData.defineId(CanopyLatexGliderEntity.class, EntityDataSerializers.FLOAT);
    private static final EntityDataAccessor<Boolean> DATA_GLIDING =
            SynchedEntityData.defineId(CanopyLatexGliderEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Boolean> DATA_SWOOPING =
            SynchedEntityData.defineId(CanopyLatexGliderEntity.class, EntityDataSerializers.BOOLEAN);

    private static final ThreadLocal<BlockPos.MutableBlockPos> SPAWN_CHECK_POS =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    private final BlockPos.MutableBlockPos groundProbePos = new BlockPos.MutableBlockPos();
    private double cachedGroundY = Double.NaN;
    private int swoopAnimTicks;
    private int retaliationTicks;

    public CanopyLatexGliderEntity(EntityType<? extends PathfinderMob> entityType, Level level) {
        super(entityType, level);
        this.xpReward = 4;
        this.moveControl = new FlyingMoveControl<>(this, 20, true);
        this.setNoGravity(true);
    }

    public static AttributeSupplier.Builder createAttributes() {
        return PathfinderMob.createMobAttributes()
                .add(Attributes.MAX_HEALTH, MAX_HEALTH)
                .add(Attributes.ARMOR, ARMOR)
                .add(Attributes.MOVEMENT_SPEED, MOVEMENT_SPEED)
                .add(Attributes.FLYING_SPEED, FLYING_SPEED)
                .add(Attributes.ATTACK_DAMAGE, ATTACK_DAMAGE)
                .add(Attributes.FOLLOW_RANGE, FOLLOW_RANGE)
                .add(Attributes.KNOCKBACK_RESISTANCE, KNOCKBACK_RESISTANCE);
    }

    /** Neutral canopy creature spawn check verifying open airspace and chunk load safety. */
    public static boolean checkGliderSpawnRules(
            EntityType<CanopyLatexGliderEntity> entityType,
            ServerLevelAccessor level,
            EntitySpawnReason spawnReason,
            BlockPos pos,
            RandomSource random
    ) {
        if (level == null || pos == null) {
            return false;
        }
        if (level.isOutsideBuildHeight(pos) || !level.getWorldBorder().isWithinBounds(pos)) {
            return false;
        }
        if (!level.hasChunk(
                SectionPos.blockToSectionCoord(pos.getX()),
                SectionPos.blockToSectionCoord(pos.getZ()))) {
            return false;
        }
        BlockPos.MutableBlockPos above = SPAWN_CHECK_POS.get();
        above.set(pos.getX(), pos.getY() + 1, pos.getZ());
        if (level.isOutsideBuildHeight(above)) {
            return false;
        }
        return level.getBlockState(pos).isAir() && level.getBlockState(above).isAir();
    }

    /**
     * Pure-math canopy cruise altitude clamp keeping gliders sweeping smoothly between forest
     * crowns while staying safely above ground and clear of world height limits.
     */
    public static double clampCanopyAltitude(
            double desiredY, double groundY, double minBuildY, double maxBuildY
    ) {
        if (!Double.isFinite(desiredY) || !Double.isFinite(groundY)
                || !Double.isFinite(minBuildY) || !Double.isFinite(maxBuildY)) {
            return 72.0;
        }
        double lo = Math.max(minBuildY + 5.0, groundY + CANOPY_MIN_CLEARANCE);
        double hi = Math.min(maxBuildY - 8.0, groundY + CANOPY_MAX_CLEARANCE);
        if (hi < lo) {
            return lo;
        }
        return Math.clamp(desiredY, lo, hi);
    }

    @Override
    protected PathNavigation createNavigation(Level level) {
        FlyingPathNavigation nav = new FlyingPathNavigation(this, level);
        nav.setCanOpenDoors(false);
        nav.setCanFloat(true);
        return nav;
    }

    @Override
    protected void defineSynchedData(SynchedEntityData.Builder builder) {
        super.defineSynchedData(builder);
        builder.define(DATA_BANK_ROLL, 0.0F);
        builder.define(DATA_GLIDING, Boolean.TRUE);
        builder.define(DATA_SWOOPING, Boolean.FALSE);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(1, new GliderDefensiveSwoopGoal(this));
        this.goalSelector.addGoal(2, new CanopyThermalGlideGoal(this));
        this.goalSelector.addGoal(5, new LookAtPlayerGoal(this, Player.class, 12.0F));

        // Strictly neutral: only retaliates against an attacker that hurts it
        this.targetSelector.addGoal(1, new HurtByTargetGoal(this));
    }

    @Override
    public boolean removeWhenFarAway(double distanceToClosestPlayer) {
        return !this.isPersistenceRequired();
    }

    @Override
    public boolean causeFallDamage(double fallDistance, float damageMultiplier, DamageSource source) {
        return false;
    }

    @Override
    protected void checkFallDamage(boolean onGround, BlockState state, BlockPos pos) {
        // Gliding canopy mammal takes no fall damage
    }

    @Override
    public boolean onClimbable() {
        return false;
    }

    public float getBankRoll() {
        float val = this.entityData.get(DATA_BANK_ROLL);
        return Float.isFinite(val) ? Math.clamp(val, -0.60F, 0.60F) : 0.0F;
    }

    private void setBankRoll(float roll) {
        float clamped = Float.isFinite(roll) ? Math.clamp(roll, -0.60F, 0.60F) : 0.0F;
        float quantized = Math.round(clamped * 20.0F) * 0.05F;
        if (Math.abs(this.entityData.get(DATA_BANK_ROLL) - quantized) >= 0.025F) {
            this.entityData.set(DATA_BANK_ROLL, quantized);
        }
    }

    public boolean isGliding() {
        return Boolean.TRUE.equals(this.entityData.get(DATA_GLIDING));
    }

    private void setGliding(boolean gliding) {
        if (this.isGliding() != gliding) {
            this.entityData.set(DATA_GLIDING, gliding);
        }
    }

    public boolean isSwooping() {
        return Boolean.TRUE.equals(this.entityData.get(DATA_SWOOPING));
    }

    private void setSwooping(boolean swooping) {
        if (this.isSwooping() != swooping) {
            this.entityData.set(DATA_SWOOPING, swooping);
        }
    }

    public float getSwoopProgress(float partialTick) {
        if (this.swoopAnimTicks <= 0) {
            return 0.0F;
        }
        float remaining = Math.max(0.0F, (float) this.swoopAnimTicks - partialTick);
        return Math.clamp(1.0F - (remaining / (float) SWOOP_ANIM_TICKS), 0.0F, 1.0F);
    }

    @Override
    public void handleEntityEvent(byte id) {
        if (id == EVENT_GLIDER_SWOOP) {
            this.swoopAnimTicks = SWOOP_ANIM_TICKS;
        } else {
            super.handleEntityEvent(id);
        }
    }

    @Override
    public boolean hurtServer(ServerLevel serverLevel, DamageSource source, float amount) {
        boolean hurt = super.hurtServer(serverLevel, source, amount);
        if (hurt) {
            this.retaliationTicks = AGGRO_TIMEOUT_TICKS;
        }
        return hurt;
    }

    @Override
    public boolean doHurtTarget(ServerLevel serverLevel, Entity target) {
        if (serverLevel == null || target == null) {
            return false;
        }
        this.swoopAnimTicks = SWOOP_ANIM_TICKS;
        serverLevel.broadcastEntityEvent(this, EVENT_GLIDER_SWOOP);
        this.playSound(ModSoundsV2.SWOOPER_SWOOP.get(), 0.56F, 1.24F + this.random.nextFloat() * 0.14F);
        return super.doHurtTarget(serverLevel, target);
    }

    @Override
    public void aiStep() {
        super.aiStep();
        if (this.swoopAnimTicks > 0) {
            this.swoopAnimTicks--;
        }
        if (!this.level().isClientSide()) {
            this.setNoGravity(true);
            if (this.retaliationTicks > 0) {
                this.retaliationTicks--;
                if (this.retaliationTicks == 0) {
                    this.setTarget(null);
                    this.setSwooping(false);
                }
            }
        } else if ((this.tickCount % 14) == 0 && this.random.nextInt(2) == 0) {
            this.level().addParticle(
                    this.random.nextBoolean() ? CANOPY_DEW_DUST : EMERALD_MEMBRANE_DUST,
                    this.getX() + (this.random.nextDouble() - 0.5) * 0.9,
                    this.getY() + 0.15,
                    this.getZ() + (this.random.nextDouble() - 0.5) * 0.9,
                    0.0, -0.014, 0.0
            );
        }
    }

    private double probeGroundY(double x, double z) {
        int bx = Mth.floor(x);
        int bz = Mth.floor(z);
        Level lvl = this.level();
        int minY = lvl.getMinY();
        int maxY = lvl.getMaxY() - 1;
        if (minY + 1 > maxY
                || !lvl.hasChunk(SectionPos.blockToSectionCoord(bx), SectionPos.blockToSectionCoord(bz))) {
            return Double.isFinite(this.cachedGroundY)
                    ? this.cachedGroundY
                    : Math.max(minY + 8.0, this.getY() - 8.0);
        }
        int startY = Math.clamp(Mth.floor(this.getY()), minY + 1, maxY);
        int stopY = Math.max(minY, startY - 26);
        for (int y = startY; y >= stopY; y--) {
            this.groundProbePos.set(bx, y, bz);
            if (lvl.isOutsideBuildHeight(this.groundProbePos) || !lvl.isLoaded(this.groundProbePos)) {
                break;
            }
            if (!lvl.getBlockState(this.groundProbePos).isAir()) {
                this.cachedGroundY = y + 1.0;
                return this.cachedGroundY;
            }
        }
        this.cachedGroundY = Math.max(minY + 6.0, this.getY() - 10.0);
        return this.cachedGroundY;
    }

    private static double clampToBorderX(Level level, double x) {
        WorldBorder border = level.getWorldBorder();
        double minX = border.getMinX() + 4.0;
        double maxX = border.getMaxX() - 4.0;
        return minX <= maxX ? Math.clamp(x, minX, maxX) : border.getCenterX();
    }

    private static double clampToBorderZ(Level level, double z) {
        WorldBorder border = level.getWorldBorder();
        double minZ = border.getMinZ() + 4.0;
        double maxZ = border.getMaxZ() - 4.0;
        return minZ <= maxZ ? Math.clamp(z, minZ, maxZ) : border.getCenterZ();
    }

    @Override
    protected SoundEvent getAmbientSound() {
        return ModSoundsV2.V4_MOTH_FLUTTER.get();
    }

    @Override
    public int getAmbientSoundInterval() {
        return 320;
    }

    @Override
    public void playAmbientSound() {
        if (LatexSoundThrottle.tryAcquireMobAmbientSlot(this)) {
            super.playAmbientSound();
        }
    }

    @Override
    protected float getSoundVolume() {
        return 0.46F;
    }

    @Override
    protected SoundEvent getHurtSound(DamageSource damageSource) {
        return ModSoundsV2.SWOOPER_HURT.get();
    }

    @Override
    protected SoundEvent getDeathSound() {
        return ModSoundsV2.SWOOPER_DEATH.get();
    }

    /** Neutral retaliation swoop: makes a single brisk swoop pass then banks away. */
    private static final class GliderDefensiveSwoopGoal extends Goal {
        private final CanopyLatexGliderEntity glider;
        private int strikeCooldown;

        private GliderDefensiveSwoopGoal(CanopyLatexGliderEntity glider) {
            this.glider = glider;
            this.setFlags(EnumSet.of(Flag.MOVE, Flag.LOOK));
        }

        @Override
        public boolean canUse() {
            LivingEntity target = this.glider.getTarget();
            return target != null && target.isAlive() && this.glider.retaliationTicks > 0
                    && this.glider.distanceToSqr(target) <= 324.0;
        }

        @Override
        public void start() {
            this.strikeCooldown = 0;
            this.glider.setGliding(false);
            this.glider.setSwooping(true);
        }

        @Override
        public void stop() {
            this.glider.setSwooping(false);
            this.glider.setGliding(true);
            this.glider.setBankRoll(0.0F);
        }

        @Override
        public void tick() {
            LivingEntity target = this.glider.getTarget();
            if (target == null || !target.isAlive()) {
                return;
            }
            if (this.strikeCooldown > 0) {
                this.strikeCooldown--;
            }
            this.glider.getLookControl().setLookAt(target, 30.0F, 30.0F);
            double tx = target.getX();
            double ty = target.getY() + target.getBbHeight() * 0.65;
            double tz = target.getZ();
            this.glider.getMoveControl().setWantedPosition(tx, ty, tz, 1.32);

            double distSq = this.glider.distanceToSqr(target);
            if (distSq <= 4.0 && this.strikeCooldown <= 0
                    && this.glider.level() instanceof ServerLevel serverLevel) {
                this.glider.doHurtTarget(serverLevel, target);
                this.strikeCooldown = 36;
                // Bank upward gently after defensive nip
                Vec3 v = this.glider.getDeltaMovement();
                this.glider.setDeltaMovement(v.x * 0.6, 0.32, v.z * 0.6);
                this.glider.retaliationTicks = Math.min(this.glider.retaliationTicks, 60);
            }
        }
    }

    /** Zero-GC canopy soaring & swoop-gliding between emergent rainforest treetops. */
    private static final class CanopyThermalGlideGoal extends Goal {
        private final CanopyLatexGliderEntity glider;
        private double targetX;
        private double targetY;
        private double targetZ;
        private int waypointTicks;
        private int glidePhaseTicks;

        private CanopyThermalGlideGoal(CanopyLatexGliderEntity glider) {
            this.glider = glider;
            this.setFlags(EnumSet.of(Flag.MOVE));
        }

        @Override
        public boolean canUse() {
            return this.glider.getTarget() == null;
        }

        @Override
        public void start() {
            pickCanopyWaypoint();
        }

        @Override
        public void tick() {
            this.waypointTicks--;
            this.glidePhaseTicks++;
            double dx = this.targetX - this.glider.getX();
            double dy = this.targetY - this.glider.getY();
            double dz = this.targetZ - this.glider.getZ();
            double distSq = dx * dx + dy * dy + dz * dz;
            if (this.waypointTicks <= 0 || distSq < 4.5) {
                pickCanopyWaypoint();
                dx = this.targetX - this.glider.getX();
                dz = this.targetZ - this.glider.getZ();
            }

            // Alternate smooth outstretched glides (70% of cycle) with brief wing-beat climbs
            boolean gliding = (this.glidePhaseTicks % 100) < 70 && dy <= 1.2;
            this.glider.setGliding(gliding);

            float desiredYaw = (float) (Mth.atan2(dz, dx) * (180.0 / Math.PI)) - 90.0F;
            float yawDelta = Mth.wrapDegrees(desiredYaw - this.glider.getYRot());
            this.glider.setBankRoll(Math.clamp(yawDelta * 0.014F, -0.52F, 0.52F));

            this.glider.getMoveControl().setWantedPosition(
                    this.targetX, this.targetY, this.targetZ, gliding ? 0.92 : 1.08);
        }

        private void pickCanopyWaypoint() {
            RandomSource rand = this.glider.getRandom();
            Level lvl = this.glider.level();
            double angle = rand.nextDouble() * Math.PI * 2.0;
            double dist = 8.0 + rand.nextDouble() * 12.0;
            double nx = clampToBorderX(lvl, this.glider.getX() + Math.cos(angle) * dist);
            double nz = clampToBorderZ(lvl, this.glider.getZ() + Math.sin(angle) * dist);
            double ground = this.glider.probeGroundY(nx, nz);
            double desiredY = ground + CANOPY_MIN_CLEARANCE + rand.nextDouble() * (CANOPY_MAX_CLEARANCE - CANOPY_MIN_CLEARANCE);
            this.targetX = nx;
            this.targetZ = nz;
            this.targetY = clampCanopyAltitude(desiredY, ground, lvl.getMinY(), lvl.getMaxY());
            this.waypointTicks = 70 + rand.nextInt(55);
        }
    }
}
