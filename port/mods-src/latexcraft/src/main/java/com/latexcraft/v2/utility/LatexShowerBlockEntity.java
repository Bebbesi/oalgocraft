package com.latexcraft.v2.utility;

import com.latexcraft.fluid.LatexVatBlockEntity;
import com.latexcraft.v2.ModSoundsV2;
import com.latexcraft.v2.effect.ModEffectsV2;
import com.latexcraft.v2.fluid.ModFluidsV2;
import com.latexcraft.v2.tank.LatexTankBlockEntity;
import java.util.List;
import net.minecraft.core.BlockPos;
import net.minecraft.core.HolderGetter;
import net.minecraft.nbt.CompoundTag;
import net.minecraft.network.protocol.Packet;
import net.minecraft.network.protocol.game.ClientGamePacketListener;
import net.minecraft.network.protocol.game.ClientboundBlockEntityDataPacket;
import net.minecraft.sounds.SoundSource;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.material.Fluid;
import net.minecraft.world.level.storage.ValueInput;
import net.minecraft.world.level.storage.ValueOutput;
import net.minecraft.world.phys.AABB;
import net.neoforged.neoforge.fluids.FluidStack;
import org.jspecify.annotations.Nullable;

/**
 * Block entity for {@link LatexShowerBlock} ({@code latexcraft:latex_shower}).
 *
 * <p>Searches up to 4 blocks orthogonally/vertically for any non-empty v2
 * {@link LatexTankBlockEntity} or v1 {@link LatexVatBlockEntity}, drains small mB/tick while
 * enabled (user right-click toggle OR redstone power), plays {@code shower_spray} periodically,
 * and applies gentle healing ({@code goo_heal_pulse}), matching latex coating
 * ({@code goo_coated_black} / {@code goo_coated_white}), and the {@code rubberscreen} boost to
 * players and mobs standing beneath the active nozzle curtain.
 */
public class LatexShowerBlockEntity extends BlockEntity {

    private static final String KEY_TOGGLED_ON = "ToggledOn";
    private static final String KEY_ACTIVE_TICKS = "ActiveTicks";

    private boolean toggledOn = false;
    private long activeTicks = 0L;

    public LatexShowerBlockEntity(BlockPos pos, BlockState state) {
        super(ModUtilityV2.LATEX_SHOWER_BE.get(), pos, state);
    }

    public boolean isToggledOn() {
        return toggledOn;
    }

    public boolean toggleUserSwitch() {
        toggledOn = !toggledOn;
        if (!toggledOn) {
            activeTicks = 0L;
        }
        setChanged();
        return toggledOn;
    }

    public long getActiveTicks() {
        return activeTicks;
    }

    /** Immediately synchronizes blockstate after right-click toggle or redstone neighbor update. */
    public void refreshImmediate(Level level, BlockPos pos, BlockState state) {
        if (level.isClientSide()) {
            return;
        }
        boolean enabled = ShowerBowlLogic.isShowerEnabled(toggledOn, level.hasNeighborSignal(pos));
        if (!enabled) {
            activeTicks = 0L;
            updateBlockState(level, pos, state, false, LatexShowerBlock.ShowerLiquid.EMPTY);
            return;
        }
        ShowerBowlLogic.ShowerLiquidType available = peekSupplyLiquid(level, pos);
        boolean spraying = ShowerBowlLogic.isActivelySpraying(true, available);
        updateBlockState(level, pos, state, spraying, LatexShowerBlock.ShowerLiquid.fromLogic(available));
    }

    public static void clientTick(Level level, BlockPos pos, BlockState state, LatexShowerBlockEntity shower) {
        if (!state.getValue(LatexShowerBlock.ACTIVE)) {
            return;
        }
        LatexShowerBlock.ShowerLiquid liquid = state.getValue(LatexShowerBlock.LIQUID);
        if (liquid == LatexShowerBlock.ShowerLiquid.EMPTY) {
            return;
        }
        if ((level.getGameTime() & 1L) == 0L) {
            LatexShowerBlock.spawnCurtainParticles(
                    level,
                    pos,
                    state.getValue(LatexShowerBlock.FACING),
                    liquid,
                    level.getRandom(),
                    3
            );
        }
    }

    public static void serverTick(Level level, BlockPos pos, BlockState state, LatexShowerBlockEntity shower) {
        boolean redstone = level.hasNeighborSignal(pos);
        boolean enabled = ShowerBowlLogic.isShowerEnabled(shower.toggledOn, redstone);
        if (!enabled) {
            if (shower.activeTicks != 0L || state.getValue(LatexShowerBlock.ACTIVE)) {
                shower.activeTicks = 0L;
                shower.setChanged();
                updateBlockState(level, pos, state, false, LatexShowerBlock.ShowerLiquid.EMPTY);
            }
            return;
        }

        ShowerBowlLogic.ShowerLiquidType drainedLiquid = drainFromNearbySupply(
                level, pos, ShowerBowlLogic.SHOWER_DRAIN_MB_PER_TICK);
        if (!drainedLiquid.hasLiquid()) {
            if (shower.activeTicks != 0L || state.getValue(LatexShowerBlock.ACTIVE)
                    || state.getValue(LatexShowerBlock.LIQUID) != LatexShowerBlock.ShowerLiquid.EMPTY) {
                shower.activeTicks = 0L;
                shower.setChanged();
                updateBlockState(level, pos, state, false, LatexShowerBlock.ShowerLiquid.EMPTY);
            }
            return;
        }

        LatexShowerBlock.ShowerLiquid stateLiquid = LatexShowerBlock.ShowerLiquid.fromLogic(drainedLiquid);
        updateBlockState(level, pos, state, true, stateLiquid);

        long tick = shower.activeTicks;
        if (ShowerBowlLogic.shouldPlaySpraySound(tick)) {
            level.playSound(
                    null,
                    pos,
                    ModSoundsV2.SHOWER_SPRAY.get(),
                    SoundSource.BLOCKS,
                    0.55f,
                    0.95f + level.getRandom().nextFloat() * 0.12f
            );
        }

        boolean refreshEffects = ShowerBowlLogic.shouldRefreshEffects(tick);
        boolean healPulse = ShowerBowlLogic.shouldPulseHeal(tick);
        if (refreshEffects || healPulse) {
            applySprayToEntitiesUnderneath(level, pos, drainedLiquid, refreshEffects, healPulse);
        }

        shower.activeTicks = tick + 1L;
    }

    private static void applySprayToEntitiesUnderneath(
            Level level,
            BlockPos pos,
            ShowerBowlLogic.ShowerLiquidType liquid,
            boolean refreshEffects,
            boolean healPulse
    ) {
        AABB sprayZone = new AABB(
                pos.getX() + 0.05,
                pos.getY() - ShowerBowlLogic.SHOWER_SPRAY_DEPTH_BLOCKS,
                pos.getZ() + 0.05,
                pos.getX() + 0.95,
                pos.getY() + 1.0,
                pos.getZ() + 0.95
        );
        List<LivingEntity> targets = level.getEntitiesOfClass(
                LivingEntity.class, sprayZone, LivingEntity::isAlive);
        if (targets.isEmpty()) {
            return;
        }

        boolean healedAny = false;
        boolean whiteCoating = ShowerBowlLogic.usesWhiteCoating(liquid);

        for (LivingEntity target : targets) {
            if (refreshEffects) {
                if (whiteCoating) {
                    ModEffectsV2.applyWhiteGooCoating(target, ShowerBowlLogic.SHOWER_COATING_DURATION_TICKS, 0);
                } else {
                    ModEffectsV2.applyBlackGooCoating(target, ShowerBowlLogic.SHOWER_COATING_DURATION_TICKS, 0);
                }
                ModEffectsV2.applyRubberscreen(target, ShowerBowlLogic.SHOWER_RUBBERSCREEN_DURATION_TICKS, 0);
            }
            if (healPulse && target.getHealth() < target.getMaxHealth()) {
                target.heal(ShowerBowlLogic.SHOWER_HEAL_AMOUNT);
                healedAny = true;
            }
        }

        if (healedAny) {
            level.playSound(
                    null,
                    pos,
                    ModSoundsV2.GOO_HEAL_PULSE.get(),
                    SoundSource.BLOCKS,
                    0.5f,
                    1.05f
            );
        }
    }

    /** Peeks at the nearest connected tank or v1 vat without draining. */
    private static ShowerBowlLogic.ShowerLiquidType peekSupplyLiquid(Level level, BlockPos origin) {
        for (ShowerBowlLogic.IntOffset off : ShowerBowlLogic.defaultTankSearchOffsets()) {
            BlockPos check = origin.offset(off.dx(), off.dy(), off.dz());
            BlockEntity be = level.getBlockEntity(check);
            if (be instanceof LatexTankBlockEntity tank && !tank.isEmpty()) {
                return ShowerBowlLogic.ShowerLiquidType.fromTankLiquid(tank.getLiquidType());
            }
            if (be instanceof LatexVatBlockEntity vat && !vat.isEmpty()) {
                return classifyVatFluid(vat.getFluidStack());
            }
        }
        return ShowerBowlLogic.ShowerLiquidType.EMPTY;
    }

    /** Drains up to {@code amountMb} from the nearest non-empty v2 tank or v1 vat in pipe range. */
    private static ShowerBowlLogic.ShowerLiquidType drainFromNearbySupply(
            Level level, BlockPos origin, int amountMb) {
        for (ShowerBowlLogic.IntOffset off : ShowerBowlLogic.defaultTankSearchOffsets()) {
            BlockPos check = origin.offset(off.dx(), off.dy(), off.dz());
            BlockEntity be = level.getBlockEntity(check);
            if (be instanceof LatexTankBlockEntity tank && !tank.isEmpty()) {
                ShowerBowlLogic.ShowerLiquidType type =
                        ShowerBowlLogic.ShowerLiquidType.fromTankLiquid(tank.getLiquidType());
                int drained = tank.drainLiquid(amountMb);
                if (drained > 0 && type.hasLiquid()) {
                    return type;
                }
            } else if (be instanceof LatexVatBlockEntity vat && !vat.isEmpty()) {
                FluidStack drained = vat.extractFluid(amountMb, false);
                if (!drained.isEmpty() && drained.getAmount() > 0) {
                    return classifyVatFluid(drained);
                }
            }
        }
        return ShowerBowlLogic.ShowerLiquidType.EMPTY;
    }

    private static ShowerBowlLogic.ShowerLiquidType classifyVatFluid(FluidStack stack) {
        if (stack == null || stack.isEmpty()) {
            return ShowerBowlLogic.ShowerLiquidType.EMPTY;
        }
        Fluid fluid = stack.getFluid();
        if (ModFluidsV2.isBlackLatexFluid(fluid)) {
            return ShowerBowlLogic.ShowerLiquidType.BLACK;
        }
        if (ModFluidsV2.isLiquidGooFluid(fluid)) {
            return ShowerBowlLogic.ShowerLiquidType.GOO;
        }
        // v1 creamy liquid latex and v2 white liquid latex both map to glossy white coating
        return ShowerBowlLogic.ShowerLiquidType.WHITE;
    }

    private static void updateBlockState(
            Level level,
            BlockPos pos,
            BlockState current,
            boolean active,
            LatexShowerBlock.ShowerLiquid liquid
    ) {
        if (!current.hasProperty(LatexShowerBlock.ACTIVE) || !current.hasProperty(LatexShowerBlock.LIQUID)) {
            return;
        }
        if (current.getValue(LatexShowerBlock.ACTIVE) == active
                && current.getValue(LatexShowerBlock.LIQUID) == liquid) {
            return;
        }
        BlockState next = current
                .setValue(LatexShowerBlock.ACTIVE, active)
                .setValue(LatexShowerBlock.LIQUID, liquid);
        level.setBlock(pos, next, Block.UPDATE_ALL);
    }

    @Override
    protected void saveAdditional(ValueOutput output) {
        super.saveAdditional(output);
        output.putBoolean(KEY_TOGGLED_ON, toggledOn);
        output.putLong(KEY_ACTIVE_TICKS, activeTicks);
    }

    @Override
    protected void loadAdditional(ValueInput input) {
        super.loadAdditional(input);
        this.toggledOn = input.getBooleanOr(KEY_TOGGLED_ON, false);
        this.activeTicks = Math.max(0L, input.getLongOr(KEY_ACTIVE_TICKS, 0L));
    }

    @Override
    public CompoundTag getUpdateTag(HolderGetter.Provider registries) {
        return saveWithoutMetadata(registries);
    }

    @Nullable
    @Override
    public Packet<ClientGamePacketListener> getUpdatePacket() {
        return ClientboundBlockEntityDataPacket.create(this);
    }
}
