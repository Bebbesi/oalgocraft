package com.latexcraft.v2.prison;

import java.util.List;
import net.minecraft.core.BlockPos;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.phys.AABB;

/**
 * Lightweight server-ticking BlockEntity for {@link LeviathanAltarBlock} that automatically awakens
 * {@code latex_leviathan} when a player enters the {@code leviathan_citadel} boss arena inside the
 * Latex Dimension.
 */
public class LeviathanAltarBlockEntity extends BlockEntity {
    private static final int CHECK_INTERVAL_TICKS = 20;
    private int tickCounter = 0;

    public LeviathanAltarBlockEntity(BlockPos pos, BlockState state) {
        super(ModPrisonBlocksV2.LEVIATHAN_ALTAR_BE.get(), pos, state);
    }

    public static void serverTick(
            Level level,
            BlockPos pos,
            BlockState state,
            LeviathanAltarBlockEntity blockEntity
    ) {
        if (!(level instanceof ServerLevel serverLevel)) {
            return;
        }
        if (state.getValue(LeviathanAltarBlock.ACTIVATED)) {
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

        AABB triggerBox = new AABB(pos).inflate(LeviathanAltarBlock.AUTO_SUMMON_TRIGGER_RADIUS);
        List<ServerPlayer> players = serverLevel.getEntitiesOfClass(
                ServerPlayer.class,
                triggerBox,
                p -> p.isAlive() && !p.isSpectator() && !p.isCreative()
        );
        if (players.isEmpty()) {
            return;
        }
        if (LeviathanAltarBlock.hasNearbyLeviathan(serverLevel, pos)) {
            return;
        }
        LeviathanAltarBlock.awakenLeviathan(serverLevel, pos, state, players.getFirst());
    }
}
