package com.latexcraft.v3.blocks.decor;

import java.util.List;
import java.util.Objects;
import net.minecraft.core.Direction;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.phys.shapes.Shapes;
import net.minecraft.world.phys.shapes.VoxelShape;

/**
 * Immutable pixel-space ({@code 0..16}) axis-aligned bounding box for sculpted v3 decorative
 * blocks, supporting exact 4-way clockwise horizontal rotation around block center {@code (8, 8)}.
 *
 * <p>Bootstrap-free and strictly dedicated-server safe (zero client imports).
 */
public record DecorBoxBounds(
        double minX,
        double minY,
        double minZ,
        double maxX,
        double maxY,
        double maxZ
) {
    public DecorBoxBounds {
        if (minX < 0.0 || minY < 0.0 || minZ < 0.0
                || maxX > 16.0 || maxY > 16.0 || maxZ > 16.0
                || minX >= maxX || minY >= maxY || minZ >= maxZ) {
            throw new IllegalArgumentException(
                    "Invalid DecorBoxBounds [" + minX + "," + minY + "," + minZ
                            + " -> " + maxX + "," + maxY + "," + maxZ + "]");
        }
    }

    /**
     * Rotates a north-facing ({@code y=0}) pixel-space box clockwise around block center
     * {@code (8, 8)} to match Minecraft blockstate {@code y=0/90/180/270} facing convention.
     */
    public DecorBoxBounds rotateFromNorth(Direction facing) {
        Objects.requireNonNull(facing, "facing must not be null");
        return switch (facing) {
            case EAST -> new DecorBoxBounds(16.0 - maxZ, minY, minX, 16.0 - minZ, maxY, maxX);
            case SOUTH -> new DecorBoxBounds(16.0 - maxX, minY, 16.0 - maxZ, 16.0 - minX, maxY, 16.0 - minZ);
            case WEST -> new DecorBoxBounds(minZ, minY, 16.0 - maxX, maxZ, maxY, 16.0 - minX);
            default -> this;
        };
    }

    /** Converts pixel-space bounds directly to a Minecraft {@link VoxelShape}. */
    public VoxelShape toVoxelShape() {
        return Block.box(minX, minY, minZ, maxX, maxY, maxZ);
    }

    /** Composes a list of north-facing pixel-space boxes rotated into {@code facing}. */
    public static VoxelShape composeShape(List<DecorBoxBounds> northBoxes, Direction facing) {
        Objects.requireNonNull(northBoxes, "northBoxes must not be null");
        if (northBoxes.isEmpty()) {
            throw new IllegalArgumentException("northBoxes must not be empty");
        }
        VoxelShape shape = Shapes.empty();
        for (DecorBoxBounds box : northBoxes) {
            shape = Shapes.or(shape, box.rotateFromNorth(facing).toVoxelShape());
        }
        return shape;
    }
}
