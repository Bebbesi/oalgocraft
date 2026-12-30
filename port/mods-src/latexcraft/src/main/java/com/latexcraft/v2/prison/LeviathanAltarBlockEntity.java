package com.latexcraft.v2.prison;

import java.util.List;
import net.minecraft.core.BlockPos;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.storage.ValueInput;
import net.minecraft.world.level.storage.ValueOutput;
import net.minecraft.world.phys.AABB;
import org.jspecify.annotations.Nullable;

/**
 * Lightweight server-ticking BlockEntity for {@link LeviathanAltarBlock} that automatically awakens
 * {@code latex_leviathan} when a player enters the {@code leviathan_citadel} boss arena inside the
 * Latex Dimension, persisting summon cooldown state cleanly across chunk reloads.
 */
public class LeviathanAltarBlockEntity extends BlockEntity {
    private static final int CHECK_INTERVAL_TICKS = 20;
    private static final String KEY_LAST_SUMMON_TICK = "LastSummonTick";
    private int tickCounter = 0;
    private long lastSummonGameTime = -1L;
    private @Nullable AABB cachedTriggerBox = null;

    public LeviathanAltarBlockEntity(BlockPos pos, BlockState state) {
        super(ModPrisonBlocksV2.LEVIATHAN_ALTAR_BE.get(), pos, state);
    }

    public long getLastSummonGameTime() {
        return lastSummonGameTime;
    }

    public void recordSummon(long gameTime) {
        this.lastSummonGameTime = Math.max(0L, gameTime);
        this.setChanged();
    }

    @Override
    protected void saveAdditional(ValueOutput output) {
        super.saveAdditional(output);
        if (lastSummonGameTime >= 0L) {
            output.putLong(KEY_LAST_SUMMON_TICK, lastSummonGameTime);
        }
    }

    @Override
    protected void loadAdditional(ValueInput input) {
        super.loadAdditional(input);
        this.lastSummonGameTime = Math.max(-1L, input.getLongOr(KEY_LAST_SUMMON_TICK, -1L));
    }

    public static void serverTick(
            Level level,
            BlockPos pos,
            BlockState state,
            LeviathanAltarBlockEntity blockEntity
    ) {
        if (!(level instanceof ServerLevel serverLevel) || !serverLevel.isLoaded(pos)) {
            return;
        }
        if (!state.hasProperty(LeviathanAltarBlock.ACTIVATED) || state.getValue(LeviathanAltarBlock.ACTIVATED)) {
            return;
        }
        blockEntity.tickCounter++;
        if (blockEntity.tickCounter < CHECK_INTERVAL_TICKS) {
            return;
        }
        blockEntity.tickCounter = 0;

        // Automatic arena trigger only fires inside latexcraft:latex_dimension
        if (!LeviathanAltarBlock.LATEX_DIMENSION_ID.equals(serverLevel.dimension().identifier())) {
            return;
        }

        AABB triggerBox = blockEntity.cachedTriggerBox;
        if (triggerBox == null) {
            triggerBox = new AABB(pos).inflate(LeviathanAltarBlock.AUTO_SUMMON_TRIGGER_RADIUS);
            blockEntity.cachedTriggerBox = triggerBox;
        }
        List<ServerPlayer> players = serverLevel.players();
        ServerPlayer triggeredPlayer = null;
        for (int i = 0; i < players.size(); i++) {
            ServerPlayer p = players.get(i);
            if (p.isAlive() && !p.isSpectator() && !p.isCreative()
                    && triggerBox.intersects(p.getBoundingBox())) {
                triggeredPlayer = p;
                break;
            }
        }
        if (triggeredPlayer == null) {
            return;
        }
        LeviathanAltarBlock.awakenLeviathan(serverLevel, pos, state, triggeredPlayer);
    }
}
