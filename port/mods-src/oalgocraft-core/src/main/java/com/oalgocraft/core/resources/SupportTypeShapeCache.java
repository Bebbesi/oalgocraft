package com.oalgocraft.core.resources;

import com.oalgocraft.core.mixin.VoxelShapeAccessor;
import net.minecraft.core.Direction;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.phys.shapes.BooleanOp;
import net.minecraft.world.phys.shapes.DiscreteVoxelShape;
import net.minecraft.world.phys.shapes.Shapes;
import net.minecraft.world.phys.shapes.VoxelShape;

import java.lang.ref.SoftReference;
import java.util.concurrent.atomic.AtomicLongFieldUpdater;

/**
 * Lock-free, identity-keyed cache + O(1) AABB/single-box fast-paths for
 * {@link net.minecraft.world.level.block.SupportType#FULL},
 * {@link net.minecraft.world.level.block.SupportType#CENTER}, and
 * {@link net.minecraft.world.level.block.SupportType#RIGID} face support tests.
 *
 * <p>During {@code BlockStateBase.initCache()} at boot (across ~1.3M+ modded block states) and
 * dynamic shape queries at runtime, {@code SupportType.FULL}, {@code CENTER}, and {@code RIGID}
 * repeatedly call {@code shape.getFaceShape(dir)} (allocating a {@code SliceShape}) and run
 * voxel-join tests ({@code BitSetDiscreteVoxelShape.join} / {@code LithiumDoublePairList}).
 *
 * <p>Optimization tiers (100% bit-exact with vanilla):
 * <ol>
 *   <li>Trivial {@code Shapes.block()} / {@code shape.isEmpty()} short-circuits.</li>
 *   <li>O(1) bounding-box fast-reject for all known-immutable shapes: if the shape's bounds do not
 *       reach the queried face plane or do not cover the support footprint on the orthogonal axes,
 *       returns {@code false} immediately without touching {@code getFaceShape} or voxel joins.</li>
 *   <li>O(1) single-box fast-accept: for 1x1x1 filled {@link DiscreteVoxelShape}s inside {@code [0, 1]}
 *       on the normal axis, passing the bounding-box check is both necessary and sufficient for
 *       {@code FULL}, {@code CENTER}, and {@code RIGID} across all 6 directions.</li>
 *   <li>Lock-free 65536-slot identity-keyed cache behind a {@link SoftReference} for complex
 *       multi-box shapes, packing all 6 directions x 3 support types (36 bits) into a single
 *       {@code volatile long}.</li>
 * </ol>
 */
public final class SupportTypeShapeCache {
    public static final int TYPE_CENTER = 0;
    public static final int TYPE_RIGID = 1;
    public static final int TYPE_FULL = 2;

    private static final int SUPPORT_TYPES = 3;
    private static final int TABLE_SIZE = 65536;
    private static final int TABLE_MASK = TABLE_SIZE - 1;
    private static final int HASH_SHIFT = 32 - 16; // log2(65536) == 16

    private static final double EPS = 1.0e-7;
    private static final double ONE_MINUS_EPS = 1.0 - EPS;
    private static final double CENTER_MIN_PLUS_EPS = (7.0 / 16.0) + EPS;
    private static final double CENTER_MAX_MINUS_EPS = (9.0 / 16.0) - EPS;
    private static final double CENTER_Y_MAX_MINUS_EPS = (10.0 / 16.0) - EPS;

    private static final ClassValue<Boolean> KNOWN_IMMUTABLE = new ClassValue<>() {
        @Override
        protected Boolean computeValue(Class<?> type) {
            String name = type.getName();
            return name.startsWith("net.minecraft.world.phys.shapes.")
                    || name.startsWith("net.caffeinemc.mods.lithium.common.shapes.");
        }
    };

    private static final AtomicLongFieldUpdater<Entry> BITS_UPDATER =
            AtomicLongFieldUpdater.newUpdater(Entry.class, "bits");

    private static volatile SoftReference<Entry[]> tableRef = new SoftReference<>(new Entry[TABLE_SIZE]);

    private SupportTypeShapeCache() {
    }

    private static final class Entry {
        final VoxelShape shape;
        volatile long bits;

        Entry(VoxelShape shape, long initialBits) {
            this.shape = shape;
            this.bits = initialBits;
        }
    }

    private static void orBits(Entry entry, long bitsToSet) {
        long prev;
        do {
            prev = entry.bits;
            if ((prev & bitsToSet) == bitsToSet) {
                return;
            }
        } while (!BITS_UPDATER.compareAndSet(entry, prev, prev | bitsToSet));
    }

    /**
     * Checks whether the shape's outer bounding box covers the required face plane and orthogonal
     * support footprint for {@code (direction, typeIndex)}.
     */
    private static boolean boundsCoverSupport(VoxelShape shape, Direction direction, int typeIndex) {
        Direction.Axis axis = direction.getAxis();
        double nMin = shape.min(axis);
        double nMax = shape.max(axis);
        if (direction.getAxisDirection() == Direction.AxisDirection.POSITIVE) {
            if (nMax < ONE_MINUS_EPS || nMin > 1.0 + EPS) {
                return false;
            }
        } else {
            if (nMin > EPS || nMax < -EPS) {
                return false;
            }
        }

        if (typeIndex == TYPE_CENTER) {
            return switch (axis) {
                case Y -> shape.min(Direction.Axis.X) <= CENTER_MIN_PLUS_EPS
                        && shape.max(Direction.Axis.X) >= CENTER_MAX_MINUS_EPS
                        && shape.min(Direction.Axis.Z) <= CENTER_MIN_PLUS_EPS
                        && shape.max(Direction.Axis.Z) >= CENTER_MAX_MINUS_EPS;
                case Z -> shape.min(Direction.Axis.X) <= CENTER_MIN_PLUS_EPS
                        && shape.max(Direction.Axis.X) >= CENTER_MAX_MINUS_EPS
                        && shape.min(Direction.Axis.Y) <= EPS
                        && shape.max(Direction.Axis.Y) >= CENTER_Y_MAX_MINUS_EPS;
                case X -> shape.min(Direction.Axis.Z) <= CENTER_MIN_PLUS_EPS
                        && shape.max(Direction.Axis.Z) >= CENTER_MAX_MINUS_EPS
                        && shape.min(Direction.Axis.Y) <= EPS
                        && shape.max(Direction.Axis.Y) >= CENTER_Y_MAX_MINUS_EPS;
            };
        }

        // TYPE_FULL and TYPE_RIGID both require the two orthogonal axes to span [0, 1].
        return switch (axis) {
            case Y -> shape.min(Direction.Axis.X) <= EPS && shape.max(Direction.Axis.X) >= ONE_MINUS_EPS
                    && shape.min(Direction.Axis.Z) <= EPS && shape.max(Direction.Axis.Z) >= ONE_MINUS_EPS;
            case Z -> shape.min(Direction.Axis.X) <= EPS && shape.max(Direction.Axis.X) >= ONE_MINUS_EPS
                    && shape.min(Direction.Axis.Y) <= EPS && shape.max(Direction.Axis.Y) >= ONE_MINUS_EPS;
            case X -> shape.min(Direction.Axis.Z) <= EPS && shape.max(Direction.Axis.Z) >= ONE_MINUS_EPS
                    && shape.min(Direction.Axis.Y) <= EPS && shape.max(Direction.Axis.Y) >= ONE_MINUS_EPS;
        };
    }

    /**
     * Returns {@code true} if {@code shape} is a single solid axis-aligned box contained within
     * {@code [0, 1]} on {@code axis}, in which case {@link #boundsCoverSupport} is exact.
     */
    private static boolean isSingleUnitBoundedBox(VoxelShape shape, Direction.Axis axis) {
        if (!(shape instanceof VoxelShapeAccessor accessor)) {
            return false;
        }
        DiscreteVoxelShape dvs = accessor.oalgocraft$getShape();
        if (dvs == null || dvs.getXSize() != 1 || dvs.getYSize() != 1 || dvs.getZSize() != 1 || !dvs.isFull(0, 0, 0)) {
            return false;
        }
        return shape.min(axis) >= -EPS && shape.max(axis) <= 1.0 + EPS;
    }

    public static boolean isSupporting(
            VoxelShape shape,
            Direction direction,
            VoxelShape supportShape,
            int typeIndex
    ) {
        if (shape == Shapes.block()) {
            return true;
        }
        if (shape.isEmpty()) {
            return false;
        }
        if (!isKnownImmutableShape(shape)) {
            return compute(shape, direction, supportShape);
        }
        if (!boundsCoverSupport(shape, direction, typeIndex)) {
            return false;
        }
        if (isSingleUnitBoundedBox(shape, direction.getAxis())) {
            return true;
        }

        int shift = (direction.ordinal() * SUPPORT_TYPES + typeIndex) * 2;
        long computedBit = 1L << shift;
        long valueBit = computedBit << 1;

        Entry[] table = getOrCreateTable();
        int slot = ((System.identityHashCode(shape) * 0x9E3779B9) >>> HASH_SHIFT) & TABLE_MASK;
        Entry entry = table[slot];
        if (entry != null && entry.shape == shape) {
            long mask = entry.bits;
            if ((mask & computedBit) != 0L) {
                return (mask & valueBit) != 0L;
            }
            boolean result = compute(shape, direction, supportShape);
            long update = computedBit | (result ? valueBit : 0L);
            orBits(entry, update);
            return result;
        }

        boolean result = compute(shape, direction, supportShape);
        long initial = computedBit | (result ? valueBit : 0L);
        table[slot] = new Entry(shape, initial);
        return result;
    }

    public static boolean isSupportingFull(VoxelShape shape, Direction direction) {
        if (shape == Shapes.block()) {
            return true;
        }
        if (shape.isEmpty()) {
            return false;
        }
        if (!isKnownImmutableShape(shape)) {
            return computeFull(shape, direction);
        }
        if (!boundsCoverSupport(shape, direction, TYPE_FULL)) {
            return false;
        }
        if (isSingleUnitBoundedBox(shape, direction.getAxis())) {
            return true;
        }

        int shift = (direction.ordinal() * SUPPORT_TYPES + TYPE_FULL) * 2;
        long computedBit = 1L << shift;
        long valueBit = computedBit << 1;

        Entry[] table = getOrCreateTable();
        int slot = ((System.identityHashCode(shape) * 0x9E3779B9) >>> HASH_SHIFT) & TABLE_MASK;
        Entry entry = table[slot];
        if (entry != null && entry.shape == shape) {
            long mask = entry.bits;
            if ((mask & computedBit) != 0L) {
                return (mask & valueBit) != 0L;
            }
            boolean result = computeFull(shape, direction);
            long update = computedBit | (result ? valueBit : 0L);
            orBits(entry, update);
            return result;
        }

        boolean result = computeFull(shape, direction);
        long initial = computedBit | (result ? valueBit : 0L);
        table[slot] = new Entry(shape, initial);
        return result;
    }

    static boolean compute(VoxelShape shape, Direction direction, VoxelShape supportShape) {
        return !Shapes.joinIsNotEmpty(shape.getFaceShape(direction), supportShape, BooleanOp.ONLY_SECOND);
    }

    static boolean computeFull(VoxelShape shape, Direction direction) {
        return Block.isFaceFull(shape, direction);
    }

    static boolean isKnownImmutableShape(VoxelShape shape) {
        return KNOWN_IMMUTABLE.get(shape.getClass());
    }

    static void clearForTesting() {
        tableRef = new SoftReference<>(new Entry[TABLE_SIZE]);
    }

    private static Entry[] getOrCreateTable() {
        SoftReference<Entry[]> ref = tableRef;
        Entry[] table = ref != null ? ref.get() : null;
        if (table != null) {
            return table;
        }
        synchronized (SupportTypeShapeCache.class) {
            ref = tableRef;
            table = ref != null ? ref.get() : null;
            if (table != null) {
                return table;
            }
            Entry[] fresh = new Entry[TABLE_SIZE];
            tableRef = new SoftReference<>(fresh);
            return fresh;
        }
    }
}
