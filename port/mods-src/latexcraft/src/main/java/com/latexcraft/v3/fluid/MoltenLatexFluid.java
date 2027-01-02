package com.latexcraft.v3.fluid;

import java.util.concurrent.atomic.AtomicLong;
import java.util.function.Supplier;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.particles.DustParticleOptions;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.sounds.SoundEvents;
import net.minecraft.sounds.SoundSource;
import net.minecraft.util.RandomSource;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.MoverType;
import net.minecraft.world.level.BlockGetter;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.LevelAccessor;
import net.minecraft.world.level.LevelReader;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.LiquidBlock;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.material.Fluid;
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.phys.Vec3;
import net.neoforged.neoforge.event.EventHooks;
import net.neoforged.neoforge.fluids.BaseFlowingFluid;
import org.jspecify.annotations.Nullable;

/**
 * Glossy volcanic pitch-black <strong>Molten Black Latex Lava</strong> fluid
 * ({@code latexcraft:molten_latex}) built on MC 26.4 / NeoForge 26.4's {@link BaseFlowingFluid}.
 *
 * <p>Features slow dramatic volcanic flow ({@code tickDelay = 26}), smooth non-cobweb player
 * mobility (~51% walk speed with clean ledge step-out), downward cooling reactions into obsidian-rubber
 * / vulcanized stone on contact with water, liquid latex, or liquid goo, and globally rate-limited
 * subtle volcanic bubble particles + soft non-spammy audio cues.
 */
public abstract class MoltenLatexFluid extends BaseFlowingFluid {
    private static final DustParticleOptions CRIMSON_MAGMA_PARTICLE =
            new DustParticleOptions(MoltenLatexFluidType.MAGMA_VEIN_CRIMSON_RGB, 0.90f);
    private static final DustParticleOptions AMBER_CORE_PARTICLE =
            new DustParticleOptions(MoltenLatexFluidType.MAGMA_VEIN_AMBER_RGB, 0.78f);
    private static final DustParticleOptions VIOLET_FLARE_PARTICLE =
            new DustParticleOptions(MoltenLatexFluidType.MAGMA_VEIN_VIOLET_RGB, 0.82f);

    private static final ThreadLocal<BlockPos.MutableBlockPos> ANIMATE_ABOVE_CURSOR =
            ThreadLocal.withInitial(BlockPos.MutableBlockPos::new);

    /** Global client-side rate limiter preventing overlapping lava pops near huge caldera lakes. */
    private static final AtomicLong LAST_AMBIENT_SOUND_MS = new AtomicLong(Long.MIN_VALUE);

    protected MoltenLatexFluid(Fluid.Properties properties, @Nullable Supplier<? extends LiquidBlock> block) {
        super(properties, block);
    }

    @Override
    protected boolean canConvertToSource(ServerLevel level) {
        return false;
    }

    @Override
    protected int getSlopeFindDistance(LevelReader level) {
        return MoltenLatexFluidType.SLOPE_FIND_DISTANCE;
    }

    @Override
    protected int getDropOff(LevelReader level) {
        return MoltenLatexFluidType.DROP_OFF;
    }

    @Override
    public int getTickDelay(LevelReader level) {
        return MoltenLatexFluidType.FLOW_TICK_DELAY;
    }

    @Override
    public double getFlowScale(Level level) {
        return MoltenLatexFluidType.FLOW_PUSH_SCALE;
    }

    @Override
    protected boolean canBeReplacedWith(
            FluidState fluidState,
            BlockGetter level,
            BlockPos pos,
            FluidState incomingFluid,
            Direction direction
    ) {
        if (direction == Direction.DOWN) {
            MoltenLatexMath.FluidContactKind contact =
                    ModMoltenFluidV3.classifyContactFluid(incomingFluid.getType());
            if (contact != MoltenLatexMath.FluidContactKind.OTHER) {
                return true;
            }
        }
        return super.canBeReplacedWith(fluidState, level, pos, incomingFluid, direction);
    }

    @Override
    protected void spreadTo(
            LevelAccessor level,
            BlockPos pos,
            BlockState blockState,
            Direction direction,
            FluidState fluidState
    ) {
        // Handle downward molten waterfall contact with water, liquid latex, or liquid goo
        // (FluidInteractionRegistry handles horizontal + upward contact on LiquidBlock).
        if (direction == Direction.DOWN) {
            FluidState existingFluid = level.getFluidState(pos);
            MoltenLatexMath.FluidContactKind contact =
                    ModMoltenFluidV3.classifyContactFluid(existingFluid.getType());
            if (contact != MoltenLatexMath.FluidContactKind.OTHER) {
                MoltenLatexMath.ReactionOutcome outcome =
                        MoltenLatexMath.resolveFluidReaction(false, contact);
                BlockState cooled = ModMoltenFluidV3.resolveReactionBlockState(outcome);
                if (cooled != null) {
                    if (level instanceof Level worldLevel) {
                        cooled = EventHooks.fireFluidPlaceBlockEvent(worldLevel, pos, pos, cooled);
                    }
                    level.setBlock(pos, cooled, Block.UPDATE_ALL);
                    level.levelEvent(1501, pos, 0);
                    return;
                }
            }
        }
        super.spreadTo(level, pos, blockState, direction, fluidState);
    }

    @Override
    public boolean move(LivingEntity entity, Vec3 movementVector, double gravity) {
        double oldY = entity.getY();
        float accel = entity.isSprinting()
                ? MoltenLatexFluidType.SWIM_ACCELERATION * MoltenLatexFluidType.SPRINT_SWIM_MULTIPLIER
                : MoltenLatexFluidType.SWIM_ACCELERATION;
        entity.moveRelative(accel, movementVector);
        entity.move(MoverType.SELF, entity.getDeltaMovement());

        Vec3 current = entity.getDeltaMovement();
        double nextVx = MoltenLatexMath.computeMoltenHorizontal(current.x);
        double nextVy = MoltenLatexMath.computeMoltenVertical(
                current.y,
                gravity,
                entity.isJumping(),
                entity.isShiftKeyDown()
        );
        double nextVz = MoltenLatexMath.computeMoltenHorizontal(current.z);
        entity.setDeltaMovement(nextVx, nextVy, nextVz);

        // Clean ledge scramble-out so entities never get trapped against 1-block caldera edges.
        if (entity.horizontalCollision && entity.isFree(nextVx, nextVy + 0.6 - entity.getY() + oldY, nextVz)) {
            entity.setDeltaMovement(nextVx, 0.30, nextVz);
        }
        return true;
    }

    @Override
    protected void animateTick(Level level, BlockPos pos, FluidState state, RandomSource random) {
        super.animateTick(level, pos, state, random);

        boolean emitPop = random.nextInt(MoltenLatexFluidType.AMBIENT_POP_CHANCE_DENOM) == 0;
        boolean trySound = random.nextInt(MoltenLatexFluidType.AMBIENT_SOUND_CHANCE_DENOM) == 0;
        if (!emitPop && !trySound) {
            return;
        }

        BlockPos.MutableBlockPos above = ANIMATE_ABOVE_CURSOR.get().set(pos.getX(), pos.getY() + 1, pos.getZ());
        if (!level.getBlockState(above).isAir()) {
            return;
        }

        double x = pos.getX() + 0.12 + random.nextDouble() * 0.76;
        double y = pos.getY() + state.getOwnHeight() + 0.03;
        double z = pos.getZ() + 0.12 + random.nextDouble() * 0.76;

        if (emitPop) {
            int pick = random.nextInt(6);
            if (pick == 0) {
                level.addParticle(ParticleTypes.LAVA, x, y, z, 0.0, 0.0, 0.0);
            } else if (pick == 1) {
                level.addParticle(VIOLET_FLARE_PARTICLE, x, y, z, 0.0, 0.025, 0.0);
            } else if (pick <= 3) {
                level.addParticle(AMBER_CORE_PARTICLE, x, y, z, 0.0, 0.028, 0.0);
            } else {
                level.addParticle(CRIMSON_MAGMA_PARTICLE, x, y, z, 0.0, 0.022, 0.0);
            }
        }

        if (trySound && tryClaimAmbientSoundSlot()) {
            float volume = MoltenLatexFluidType.AMBIENT_SOUND_BASE_VOLUME
                    + random.nextFloat() * MoltenLatexFluidType.AMBIENT_SOUND_VOLUME_SPREAD;
            float pitch = MoltenLatexFluidType.AMBIENT_SOUND_BASE_PITCH
                    + random.nextFloat() * MoltenLatexFluidType.AMBIENT_SOUND_PITCH_SPREAD;
            level.playLocalSound(x, y, z, SoundEvents.LAVA_POP, SoundSource.BLOCKS, volume, pitch, false);
        }
    }

    private static boolean tryClaimAmbientSoundSlot() {
        long now = System.currentTimeMillis();
        long prev = LAST_AMBIENT_SOUND_MS.get();
        if (!MoltenLatexMath.shouldPlayAmbientSound(
                prev, now, MoltenLatexFluidType.AMBIENT_SOUND_MIN_INTERVAL_MS)) {
            return false;
        }
        return LAST_AMBIENT_SOUND_MS.compareAndSet(prev, now);
    }

    /** Primary canonical Molten Black Latex Lava fluid ({@code latexcraft:molten_latex}). */
    public static final class Source extends MoltenLatexFluid {
        public Source(Fluid.Properties properties, @Nullable Supplier<? extends LiquidBlock> block) {
            super(properties, block);
        }
    }

    /**
     * Flowing alias fluid ({@code latexcraft:molten_latex_flowing}) registered for canonical
     * tag/ID parity; delegates source and flowing states directly to {@link ModMoltenFluidV3#MOLTEN_LATEX}.
     */
    public static final class Flowing extends MoltenLatexFluid {
        public Flowing(Fluid.Properties properties, @Nullable Supplier<? extends LiquidBlock> block) {
            super(properties, block);
        }

        @Override
        protected FluidState makeDefaultState(FluidState state) {
            return state.setValue(SOURCE, false).setValue(LEVEL, 7);
        }

        @Override
        public FluidState getSource() {
            return ModMoltenFluidV3.MOLTEN_LATEX.get().getSource();
        }

        @Override
        public FluidState getFlowing(int level) {
            return ModMoltenFluidV3.MOLTEN_LATEX.get().getFlowing(level);
        }
    }
}
