package com.latexcraft.v3.mob.volcanic;

import com.latexcraft.ModIds;
import com.latexcraft.ModSounds;
import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v3.audio.LatexSoundThrottle;
import net.minecraft.core.BlockPos;
import net.minecraft.core.SectionPos;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.network.syncher.EntityDataAccessor;
import net.minecraft.network.syncher.EntityDataSerializers;
import net.minecraft.network.syncher.SynchedEntityData;
import net.minecraft.resources.Identifier;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundEvent;
import net.minecraft.util.RandomSource;
import net.minecraft.world.damagesource.DamageSource;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EntitySpawnReason;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.PathfinderMob;
import net.minecraft.world.entity.ai.attributes.AttributeSupplier;
import net.minecraft.world.entity.ai.attributes.Attributes;
import net.minecraft.world.entity.ai.goal.LookAtPlayerGoal;
import net.minecraft.world.entity.ai.goal.MeleeAttackGoal;
import net.minecraft.world.entity.ai.goal.RandomLookAroundGoal;
import net.minecraft.world.entity.ai.goal.RandomStrollGoal;
import net.minecraft.world.entity.ai.goal.TemptGoal;
import net.minecraft.world.entity.ai.goal.target.HurtByTargetGoal;
import net.minecraft.world.entity.ai.navigation.GroundPathNavigation;
import net.minecraft.world.entity.ai.navigation.PathNavigation;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.LevelReader;
import net.minecraft.world.level.ServerLevelAccessor;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.level.pathfinder.PathFinder;
import net.minecraft.world.level.pathfinder.WalkNodeEvaluator;
import net.minecraft.world.level.storage.ValueInput;
import net.minecraft.world.level.storage.ValueOutput;
import net.minecraft.world.phys.Vec3;
import net.minecraft.world.phys.shapes.CollisionContext;

/**
 * Molten Latex Strider ({@code latexcraft:v3_molten_latex_strider}, {@code 26 HP}, neutral,
 * fire &amp; Molten Black Latex immune).
 *
 * <p>Long-legged glossy obsidian creature that strides smoothly across Molten Black Latex lakes
 * ({@code latexcraft:molten_latex}) and volcanic lava pools via {@link #canStandOnFluid(FluidState)},
 * surface buoyancy leveling, and custom molten-aware {@link GroundPathNavigation}. Remains calm
 * unless provoked, retaliating with scorching obsidian-stilt kicks.
 *
 * <p>Strictly dedicated-server safe and zero-GC in tick/spawn hot paths.
 */
public class MoltenLatexStriderEntity extends PathfinderMob {

    public static final String ENTITY_ID = VolcanicMobsIds.V3_MOLTEN_LATEX_STRIDER;

    public static final double MAX_HEALTH = 26.0;
    public static final double ARMOR = 4.0;
    public static final double MOVEMENT_SPEED = 0.28;
    public static final double ATTACK_DAMAGE = 6.0;
    public static final double ATTACK_KNOCKBACK = 0.65;
    public static final double KNOCKBACK_RESISTANCE = 0.25;
    public static final double FOLLOW_RANGE = 20.0;

    public static final int RETALIATION_DURATION_TICKS = 240;
    public static final int MIN_SPAWN_Y = 32;

    private static final String TAG_ANGER_TICKS = "StriderAngerTicks";
    private static final Identifier VULCANITE_CRYSTAL_ID = ModIds.id("vulcanite_crystal");
    private static final Identifier CINNABAR_CRYSTAL_ID = ModIds.id("cinnabar_crystal");

    private static final DustParticleOptions MAGMA_RIPPLE_DUST = new DustParticleOptions(0xE06A22, 0.78F);
    private static final DustParticleOptions CRIMSON_VEIN_DUST = new DustParticleOptions(0xD82852, 0.72F);

    private static final EntityDataAccessor<Boolean> DATA_STRIDING_ON_MOLTEN =
            SynchedEntityData.defineId(MoltenLatexStriderEntity.class, EntityDataSerializers.BOOLEAN);
    private static final EntityDataAccessor<Boolean> DATA_AGITATED =
            SynchedEntityData.defineId(MoltenLatexStriderEntity.class, EntityDataSerializers.BOOLEAN);

    private static final ThreadLocal<BlockPos.MutableBlockPos> SPAWN_CHECK_POS =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    private final BlockPos.MutableBlockPos fluidProbePos = new BlockPos.MutableBlockPos();
    private int angerTicks;

    public MoltenLatexStriderEntity(EntityType<? extends PathfinderMob> entityType, Level level) {
        super(entityType, level);
        this.xpReward = 6;
        VolcanicImmunityHelper.configureVolcanicPathing(this);
    }

    public static AttributeSupplier.Builder createAttributes() {
        return PathfinderMob.createMobAttributes()
                .add(Attributes.MAX_HEALTH, MAX_HEALTH)
                .add(Attributes.ARMOR, ARMOR)
                .add(Attributes.MOVEMENT_SPEED, MOVEMENT_SPEED)
                .add(Attributes.ATTACK_DAMAGE, ATTACK_DAMAGE)
                .add(Attributes.ATTACK_KNOCKBACK, ATTACK_KNOCKBACK)
                .add(Attributes.KNOCKBACK_RESISTANCE, KNOCKBACK_RESISTANCE)
                .add(Attributes.FOLLOW_RANGE, FOLLOW_RANGE)
                .add(Attributes.STEP_HEIGHT, 1.15);
    }

    /** Returns {@code true} if {@code stack} is a volcanic crystal treat (vulcanite/cinnabar). */
    public static boolean isVolcanicTemptItem(ItemStack stack) {
        if (stack == null || stack.isEmpty()) {
            return false;
        }
        Identifier key = BuiltInRegistries.ITEM.getKey(stack.getItem());
        return VULCANITE_CRYSTAL_ID.equals(key) || CINNABAR_CRYSTAL_ID.equals(key);
    }

    /**
     * Spawn rule accepting BOTH Molten Black Latex lakes / lava surfaces AND solid volcanic
     * shoreline blocks with 2 blocks of open clearance above.
     */
    public static boolean checkStriderSpawnRules(
            EntityType<MoltenLatexStriderEntity> entityType,
            ServerLevelAccessor level,
            EntitySpawnReason spawnReason,
            BlockPos pos,
            RandomSource random
    ) {
        if (level == null || pos == null || pos.getY() < MIN_SPAWN_Y) {
            return false;
        }
        if (level.isOutsideBuildHeight(pos)
                || !level.getWorldBorder().isWithinBounds(pos)
                || !level.hasChunk(
                        SectionPos.blockToSectionCoord(pos.getX()),
                        SectionPos.blockToSectionCoord(pos.getZ()))) {
            return false;
        }
        BlockPos.MutableBlockPos cursor = SPAWN_CHECK_POS.get();
        FluidState atPos = level.getFluidState(pos);
        if (VolcanicImmunityHelper.isMoltenOrLavaFluid(atPos)) {
            cursor.set(pos.getX(), pos.getY() + 1, pos.getZ());
            if (!level.getBlockState(cursor).isAir()) {
                return false;
            }
            cursor.set(pos.getX(), pos.getY() + 2, pos.getZ());
            return level.getBlockState(cursor).isAir();
        }
        if (!level.getBlockState(pos).isAir()) {
            return false;
        }
        cursor.set(pos.getX(), pos.getY() + 1, pos.getZ());
        if (!level.getBlockState(cursor).isAir()) {
            return false;
        }
        cursor.set(pos.getX(), pos.getY() - 1, pos.getZ());
        if (level.isOutsideBuildHeight(cursor)) {
            return false;
        }
        FluidState belowFluid = level.getFluidState(cursor);
        if (VolcanicImmunityHelper.isMoltenOrLavaFluid(belowFluid)) {
            return true;
        }
        return !level.getBlockState(cursor).getCollisionShape(level, cursor).isEmpty()
                && belowFluid.isEmpty();
    }

    @Override
    protected PathNavigation createNavigation(Level level) {
        return new MoltenStriderPathNavigation(this, level);
    }

    @Override
    protected void defineSynchedData(SynchedEntityData.Builder builder) {
        super.defineSynchedData(builder);
        builder.define(DATA_STRIDING_ON_MOLTEN, Boolean.FALSE);
        builder.define(DATA_AGITATED, Boolean.FALSE);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(1, new MeleeAttackGoal(this, 1.15, true));
        this.goalSelector.addGoal(2, new TemptGoal(this, 1.05, MoltenLatexStriderEntity::isVolcanicTemptItem, false));
        this.goalSelector.addGoal(3, new RandomStrollGoal(this, 0.92, 35));
        this.goalSelector.addGoal(5, new LookAtPlayerGoal(this, Player.class, 10.0F));
        this.goalSelector.addGoal(6, new RandomLookAroundGoal(this));

        // Strictly neutral: retaliates ONLY when attacked
        this.targetSelector.addGoal(1, new HurtByTargetGoal(this));
    }

    @Override
    public boolean fireImmune() {
        return true;
    }

    @Override
    public boolean isInvulnerableTo(ServerLevel level, DamageSource source) {
        return VolcanicImmunityHelper.isFireOrMoltenDamage(source) || super.isInvulnerableTo(level, source);
    }

    @Override
    public boolean canStandOnFluid(FluidState fluidState) {
        return VolcanicImmunityHelper.isMoltenOrLavaFluid(fluidState);
    }

    @Override
    public boolean checkSpawnObstruction(LevelReader level) {
        return level.isUnobstructed(this);
    }

    @Override
    public float getWalkTargetValue(BlockPos pos, LevelReader level) {
        FluidState fluid = level.getFluidState(pos);
        if (VolcanicImmunityHelper.isMoltenBlackLatex(fluid)) {
            return 10.0F;
        }
        if (VolcanicImmunityHelper.isMoltenOrLavaFluid(fluid)) {
            return 6.0F;
        }
        return !fluid.isEmpty() ? -2.0F : 1.0F;
    }

    @Override
    public boolean removeWhenFarAway(double distanceToClosestPlayer) {
        return !this.isPersistenceRequired();
    }

    public boolean isStridingOnMolten() {
        return this.entityData.get(DATA_STRIDING_ON_MOLTEN);
    }

    private void setStridingOnMolten(boolean onMolten) {
        if (this.entityData.get(DATA_STRIDING_ON_MOLTEN) != onMolten) {
            this.entityData.set(DATA_STRIDING_ON_MOLTEN, onMolten);
        }
    }

    public boolean isAgitated() {
        return this.entityData.get(DATA_AGITATED);
    }

    private void setAgitated(boolean agitated) {
        if (this.entityData.get(DATA_AGITATED) != agitated) {
            this.entityData.set(DATA_AGITATED, agitated);
        }
    }

    @Override
    public boolean hurtServer(ServerLevel serverLevel, DamageSource source, float amount) {
        if (VolcanicImmunityHelper.isFireOrMoltenDamage(source)) {
            return false;
        }
        boolean hurt = super.hurtServer(serverLevel, source, amount);
        if (hurt && source.getEntity() instanceof LivingEntity attacker) {
            if (!(attacker instanceof Player p && (p.isCreative() || p.isSpectator()))) {
                this.angerTicks = RETALIATION_DURATION_TICKS;
                this.setTarget(attacker);
                setAgitated(true);
            }
        }
        return hurt;
    }

    @Override
    public boolean doHurtTarget(ServerLevel serverLevel, Entity target) {
        boolean hit = super.doHurtTarget(serverLevel, target);
        if (hit && target instanceof LivingEntity living) {
            living.igniteForSeconds(2.5F);
            if (serverLevel.hasNearbyAlivePlayer(this.getX(), this.getY(), this.getZ(), 48.0)) {
                serverLevel.sendParticles(
                        MAGMA_RIPPLE_DUST,
                        living.getX(),
                        living.getY() + 0.65,
                        living.getZ(),
                        5, 0.24, 0.22, 0.24, 0.04
                );
            }
        }
        return hit;
    }

    @Override
    public void tick() {
        super.tick();
        floatOnMoltenSurface();
    }

    /**
     * Keeps the strider gliding smoothly across Molten Black Latex lakes &amp; lava without sinking,
     * mirroring vanilla {@code Strider#floatStrider()} while explicitly supporting
     * {@code latexcraft:molten_latex}.
     */
    private void floatOnMoltenSurface() {
        int bx = this.getBlockX();
        int by = this.getBlockY();
        int bz = this.getBlockZ();
        this.fluidProbePos.set(bx, by, bz);
        FluidState atFeet = this.level().getFluidState(this.fluidProbePos);
        boolean inMoltenOrLava = this.isInLava() || VolcanicImmunityHelper.isMoltenOrLavaFluid(atFeet);

        if (inMoltenOrLava) {
            CollisionContext ctx = CollisionContext.of(this);
            this.fluidProbePos.set(bx, by + 1, bz);
            boolean moltenAbove = VolcanicImmunityHelper.isMoltenOrLavaFluid(
                    this.level().getFluidState(this.fluidProbePos));
            this.fluidProbePos.set(bx, by, bz);
            if (ctx.isAbove(this.getLiquidCollisionShape(), this.fluidProbePos, true) && !moltenAbove) {
                this.setOnGround(true);
            } else {
                Vec3 vel = this.getDeltaMovement();
                this.setDeltaMovement(vel.x * 0.55, 0.085, vel.z * 0.55);
            }
        }
    }

    @Override
    public void aiStep() {
        super.aiStep();
        if (this.level().isClientSide()) {
            spawnClientStriderRipples();
            return;
        }

        if (this.angerTicks > 0) {
            this.angerTicks--;
            if (this.angerTicks == 0) {
                this.setTarget(null);
            }
        }
        if ((this.tickCount & 7) == 0) {
            this.fluidProbePos.set(this.getBlockX(), this.getBlockY(), this.getBlockZ());
            boolean onMolten = VolcanicImmunityHelper.isMoltenOrLavaFluid(
                    this.level().getFluidState(this.fluidProbePos));
            if (!onMolten) {
                this.fluidProbePos.set(this.getBlockX(), this.getBlockY() - 1, this.getBlockZ());
                onMolten = VolcanicImmunityHelper.isMoltenOrLavaFluid(
                        this.level().getFluidState(this.fluidProbePos));
            }
            setStridingOnMolten(onMolten);
            setAgitated(this.angerTicks > 0 && this.getTarget() != null && this.getTarget().isAlive());
        }
    }

    private void spawnClientStriderRipples() {
        boolean onMolten = isStridingOnMolten();
        int stride = onMolten ? 6 : 16;
        if ((this.tickCount % stride) == 0) {
            double px = this.getX() + (this.random.nextDouble() - 0.5) * 0.72;
            double py = onMolten ? (this.getY() + 0.08) : (this.getY() + 0.95 + this.random.nextDouble() * 0.55);
            double pz = this.getZ() + (this.random.nextDouble() - 0.5) * 0.72;
            DustParticleOptions dust = (this.tickCount & 4) == 0 ? MAGMA_RIPPLE_DUST : CRIMSON_VEIN_DUST;
            this.level().addParticle(dust, px, py, pz, 0.0, onMolten ? 0.015 : 0.02, 0.0);
        }
    }

    @Override
    protected void addAdditionalSaveData(ValueOutput output) {
        super.addAdditionalSaveData(output);
        output.putInt(TAG_ANGER_TICKS, Math.max(0, this.angerTicks));
    }

    @Override
    protected void readAdditionalSaveData(ValueInput input) {
        super.readAdditionalSaveData(input);
        this.angerTicks = Math.clamp(input.getIntOr(TAG_ANGER_TICKS, 0), 0, RETALIATION_DURATION_TICKS * 2);
    }

    @Override
    protected SoundEvent getAmbientSound() {
        return ModSoundsV2.V9_MAGMA_SALAMANDER_HISS.get();
    }

    @Override
    public int getAmbientSoundInterval() {
        return 300;
    }

    @Override
    public void playAmbientSound() {
        if (LatexSoundThrottle.tryAcquireMobAmbientSlot(this)) {
            super.playAmbientSound();
        }
    }

    @Override
    protected float getSoundVolume() {
        return 0.52F;
    }

    @Override
    public float getVoicePitch() {
        return 0.78F + this.random.nextFloat() * 0.14F;
    }

    @Override
    protected SoundEvent getHurtSound(DamageSource damageSource) {
        return ModSoundsV2.TANK_SPLASH_BLACK.get();
    }

    @Override
    protected SoundEvent getDeathSound() {
        return ModSoundsV2.TANK_DIVE_SPLASH.get();
    }

    @Override
    protected void playStepSound(BlockPos pos, BlockState state) {
        this.playSound(ModSounds.GOO_SQUELCH.get(), 0.34F, 0.76F + this.random.nextFloat() * 0.16F);
    }

    /** Custom ground navigator treating Molten Black Latex lakes and lava as stable walking ground. */
    private static final class MoltenStriderPathNavigation extends GroundPathNavigation {

        private MoltenStriderPathNavigation(MoltenLatexStriderEntity strider, Level level) {
            super(strider, level);
        }

        @Override
        protected PathFinder createPathFinder(int maxVisitedNodes) {
            this.nodeEvaluator = new WalkNodeEvaluator();
            return new PathFinder(this.nodeEvaluator, maxVisitedNodes);
        }

        @Override
        public boolean isStableDestination(BlockPos pos) {
            if (VolcanicImmunityHelper.isMoltenOrLavaFluid(this.level.getFluidState(pos))) {
                return true;
            }
            return super.isStableDestination(pos);
        }
    }
}
