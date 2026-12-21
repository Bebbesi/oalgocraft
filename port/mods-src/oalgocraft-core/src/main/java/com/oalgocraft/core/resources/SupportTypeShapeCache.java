package com.oalgocraft.core.resources;

import net.minecraft.core.Direction;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.phys.shapes.BooleanOp;
import net.minecraft.world.phys.shapes.Shapes;
import net.minecraft.world.phys.shapes.VoxelShape;

import java.lang.ref.SoftReference;
import java.util.concurrent.atomic.AtomicLongFieldUpdater;

/**
 * Lock-free, identity-keyed cache for {@link net.minecraft.world.level.block.SupportType#FULL},
 * {@link net.minecraft.world.level.block.SupportType#CENTER}, and
 * {@link net.minecraft.world.level.block.SupportType#RIGID} face support tests.
 *
 * <p>During {@code BlockStateBase.initCache()} at boot (across ~1.3M+ modded block states) and
 * dynamic shape queries at runtime, {@code SupportType.FULL}, {@code CENTER}, and {@code RIGID}
 * repeatedly call {@code shape.getFaceShape(dir)} (allocating a {@code SliceShape}) and run
 * voxel-join tests on the exact same immutable {@link VoxelShape} instances.
 *
 * <p>This cache is strictly identity-keyed on known-immutable vanilla/Lithium {@link VoxelShape}
 * classes (cached via {@link ClassValue}), packs all 6 directions x 3 support types (36 bits)
 * into a single {@code volatile long} updated via {@link AtomicLongFieldUpdater}, and stores the
 * fixed 16384-slot table behind a {@link SoftReference} so it remains GC-reclaimable under memory
 * pressure.
 */
public final class SupportTypeShapeCache {
    public static final int TYPE_CENTER = 0;
    public static final int TYPE_RIGID = 1;
    public static final int TYPE_FULL = 2;

    private static final int SUPPORT_TYPES = 3;
    private static final int TABLE_SIZE = 16384;
    private static final int TABLE_MASK = TABLE_SIZE - 1;
    private static final int HASH_SHIFT = 32 - 14; // log2(16384) == 14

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
        Entry[] fresh = new Entry[TABLE_SIZE];
        tableRef = new SoftReference<>(fresh);
        return fresh;
    }
}
