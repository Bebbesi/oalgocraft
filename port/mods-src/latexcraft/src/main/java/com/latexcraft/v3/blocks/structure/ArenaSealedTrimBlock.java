package com.latexcraft.v3.blocks.structure;

import net.minecraft.core.BlockPos;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.level.BlockGetter;
import net.minecraft.world.level.Explosion;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.StateDefinition;
import net.minecraft.world.level.block.state.properties.BooleanProperty;

/**
 * High-blast-resistance Boss Arena structural perimeter trim
 * ({@code latexcraft:v3_struct_arena_sealed_trim}) supporting an indestructible-until-boss-defeated
 * {@link #SEALED} state.
 *
 * <ul>
 *   <li>{@code sealed=false} (default for player-crafted blocks and unsealed arenas): heavy
 *       obsidian-chrome masonry ({@link #HARDNESS} / {@link #UNSEALED_BLAST_RESISTANCE}, dim ember
 *       light {@link #UNSEALED_LIGHT_LEVEL}) that can be mined normally with diamond/netherite tools.</li>
 *   <li>{@code sealed=true} (active Boss Mega-Arena encounter): immune to survival mining
 *       ({@code getDestroyProgress == 0.0F}), immune to explosions ({@link #SEALED_BLAST_RESISTANCE}),
 *       and immune to entity griefing ({@code canEntityDestroy == false}), glowing with crimson ward
 *       seals (light {@link #SEALED_LIGHT_LEVEL}) until the arena boss is defeated and calls
 *       {@link #unsealArenaBox(Level, BlockPos, BlockPos)}.</li>
 * </ul>
 */
public class ArenaSealedTrimBlock extends Block {
    public static final BooleanProperty SEALED = BooleanProperty.create("sealed");

    public static final float HARDNESS = 12.0F;
    public static final float UNSEALED_BLAST_RESISTANCE = 1_200.0F;
    public static final float SEALED_BLAST_RESISTANCE = 3_600_000.0F;
    public static final int UNSEALED_LIGHT_LEVEL = 3;
    public static final int SEALED_LIGHT_LEVEL = 10;

    public ArenaSealedTrimBlock(Properties properties) {
        super(properties);
        this.registerDefaultState(this.stateDefinition.any().setValue(SEALED, false));
    }

    @Override
    protected void createBlockStateDefinition(StateDefinition.Builder<Block, BlockState> builder) {
        builder.add(SEALED);
    }

    @Override
    protected float getDestroyProgress(BlockState state, Player player, BlockGetter level, BlockPos pos) {
        if (state.getValue(SEALED)) {
            return 0.0F;
        }
        return super.getDestroyProgress(state, player, level, pos);
    }

    @Override
    public float getExplosionResistance(BlockState state, BlockGetter level, BlockPos pos, Explosion explosion) {
        return state.getValue(SEALED) ? SEALED_BLAST_RESISTANCE : UNSEALED_BLAST_RESISTANCE;
    }

    @Override
    public boolean canEntityDestroy(BlockState state, BlockGetter level, BlockPos pos, Entity entity) {
        return !state.getValue(SEALED);
    }

    /** Computes the dynamic light emission for an {@link ArenaSealedTrimBlock} state. */
    public static int lightLevelForState(BlockState state) {
        return state.hasProperty(SEALED) && state.getValue(SEALED)
                ? SEALED_LIGHT_LEVEL
                : UNSEALED_LIGHT_LEVEL;
    }

    /**
     * Toggles the {@link #SEALED} state of a single arena trim block if present at {@code pos}.
     *
     * @return {@code true} if a matching trim block was updated
     */
    public static boolean setSealed(Level level, BlockPos pos, boolean sealed) {
        BlockState current = level.getBlockState(pos);
        if (!(current.getBlock() instanceof ArenaSealedTrimBlock)) {
            return false;
        }
        if (current.getValue(SEALED) == sealed) {
            return false;
        }
        return level.setBlock(pos, current.setValue(SEALED, sealed), Block.UPDATE_ALL);
    }

    /**
     * Unseals (or re-seals) every {@link ArenaSealedTrimBlock} inside an inclusive bounding box,
     * intended for Wave 2 Boss Mega-Arena defeat hooks.
     *
     * @return total number of arena trim blocks whose state changed
     */
    public static int setSealedInBox(Level level, BlockPos cornerA, BlockPos cornerB, boolean sealed) {
        int minX = Math.min(cornerA.getX(), cornerB.getX());
        int minY = Math.min(cornerA.getY(), cornerB.getY());
        int minZ = Math.min(cornerA.getZ(), cornerB.getZ());
        int maxX = Math.max(cornerA.getX(), cornerB.getX());
        int maxY = Math.max(cornerA.getY(), cornerB.getY());
        int maxZ = Math.max(cornerA.getZ(), cornerB.getZ());
        int updated = 0;
        BlockPos.MutableBlockPos cursor = new BlockPos.MutableBlockPos();
        for (int y = minY; y <= maxY; y++) {
            for (int z = minZ; z <= maxZ; z++) {
                for (int x = minX; x <= maxX; x++) {
                    cursor.set(x, y, z);
                    if (setSealed(level, cursor, sealed)) {
                        updated++;
                    }
                }
            }
        }
        return updated;
    }

    /** Convenience helper that unseals all arena trim blocks in a Boss Arena bounding box. */
    public static int unsealArenaBox(Level level, BlockPos cornerA, BlockPos cornerB) {
        return setSealedInBox(level, cornerA, cornerB, false);
    }
}
