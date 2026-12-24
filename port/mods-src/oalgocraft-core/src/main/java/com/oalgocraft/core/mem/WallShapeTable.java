package com.oalgocraft.core.mem;

import java.util.Collection;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import java.util.function.Function;
import net.minecraft.core.Direction;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.WallBlock;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.StateDefinition;
import net.minecraft.world.level.block.state.properties.Property;
import net.minecraft.world.level.block.state.properties.WallSide;
import net.minecraft.world.phys.shapes.Shapes;
import net.minecraft.world.phys.shapes.VoxelShape;

/**
 * Shared 162-entry {@link VoxelShape} lookup tables for {@link WallBlock} instances.
 *
 * <p>Every modded {@link WallBlock} calls {@code makeShapes(16.0F, 14.0F)} and
 * {@code makeShapes(24.0F, 24.0F)} during block construction, building two per-block
 * {@code ImmutableMap<BlockState, VoxelShape>} tables (324 map entries and hundreds of
 * {@link Shapes#or} operations per wall block). Caching a single stateless
 * {@code Function<BlockState, VoxelShape>} backed by a compact {@code VoxelShape[162]} array per
 * {@code (postHeight, wallTop)} pair eliminates redundant shape construction and shares identical
 * {@link VoxelShape} instances across all walls in the pack.
 */
public final class WallShapeTable {
    static final int TABLE_SIZE = 2 * 3 * 3 * 3 * 3; // 162 states: UP(2) x N(3) x E(3) x S(3) x W(3)

    private static final ConcurrentHashMap<Long, Function<BlockState, VoxelShape>> CACHE =
            new ConcurrentHashMap<>();

    private WallShapeTable() {}

    public static boolean hasStandardWallProperties(StateDefinition<Block, BlockState> definition) {
        if (definition == null) {
            return false;
        }
        Collection<Property<?>> props = definition.getProperties();
        return props.contains(WallBlock.UP)
                && props.contains(WallBlock.NORTH)
                && props.contains(WallBlock.EAST)
                && props.contains(WallBlock.SOUTH)
                && props.contains(WallBlock.WEST);
    }

    public static Function<BlockState, VoxelShape> getOrBuild(float postHeight, float wallTop) {
        long key = packKey(postHeight, wallTop);
        return CACHE.computeIfAbsent(key, ignored -> {
            VoxelShape[] table = buildTable(postHeight, wallTop);
            return state -> table[indexOf(
                    state.getValue(WallBlock.UP),
                    state.getValue(WallBlock.NORTH),
                    state.getValue(WallBlock.EAST),
                    state.getValue(WallBlock.SOUTH),
                    state.getValue(WallBlock.WEST))];
        });
    }

    static VoxelShape[] buildTable(float postHeight, float wallTop) {
        VoxelShape post = Block.column(8.0, 0.0, postHeight);
        Map<Direction, VoxelShape> low =
                Shapes.rotateHorizontal(Block.boxZ(6.0, 0.0, wallTop, 0.0, 11.0));
        Map<Direction, VoxelShape> tall =
                Shapes.rotateHorizontal(Block.boxZ(6.0, 0.0, postHeight, 0.0, 11.0));

        VoxelShape[] table = new VoxelShape[TABLE_SIZE];
        WallSide[] sides = WallSide.values();
        for (int upInt = 0; upInt < 2; upInt++) {
            boolean up = upInt == 1;
            for (WallSide north : sides) {
                for (WallSide east : sides) {
                    for (WallSide south : sides) {
                        for (WallSide west : sides) {
                            VoxelShape shape = up ? post : Shapes.empty();
                            shape = combineSide(shape, north, low.get(Direction.NORTH), tall.get(Direction.NORTH));
                            shape = combineSide(shape, east, low.get(Direction.EAST), tall.get(Direction.EAST));
                            shape = combineSide(shape, south, low.get(Direction.SOUTH), tall.get(Direction.SOUTH));
                            shape = combineSide(shape, west, low.get(Direction.WEST), tall.get(Direction.WEST));
                            table[indexOf(up, north, east, south, west)] = shape;
                        }
                    }
                }
            }
        }
        return table;
    }

    private static VoxelShape combineSide(
            VoxelShape base, WallSide side, VoxelShape lowShape, VoxelShape tallShape) {
        return switch (side) {
            case NONE -> Shapes.or(base, Shapes.empty());
            case LOW -> Shapes.or(base, lowShape);
            case TALL -> Shapes.or(base, tallShape);
        };
    }

    static int indexOf(boolean up, WallSide north, WallSide east, WallSide south, WallSide west) {
        return (up ? 81 : 0)
                + north.ordinal() * 27
                + east.ordinal() * 9
                + south.ordinal() * 3
                + west.ordinal();
    }

    static long packKey(float postHeight, float wallTop) {
        return ((long) Float.floatToRawIntBits(postHeight) << 32)
                | (Float.floatToRawIntBits(wallTop) & 0xffffffffL);
    }

    static int cachedTableCount() {
        return CACHE.size();
    }

    static void clearForTest() {
        CACHE.clear();
    }
}
