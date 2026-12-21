package com.oalgocraft.core.resources;

import net.minecraft.core.Direction;
import net.minecraft.world.phys.shapes.BooleanOp;
import net.minecraft.world.phys.shapes.Shapes;
import net.minecraft.world.phys.shapes.VoxelShape;

import java.lang.ref.SoftReference;
import java.util.concurrent.atomic.AtomicInteger;

/**
 * Lock-free, identity-keyed cache for {@link net.minecraft.world.level.block.SupportType#CENTER}
 * and {@link net.minecraft.world.level.block.SupportType#RIGID} face support tests.
 *
 * <p>During {@code BlockStateBase.initCache()} at boot (across ~2M+ modded block states) and
 * dynamic shape queries at runtime, {@code SupportType.CENTER} and {@code SupportType.RIGID}
 * execute {@code Shapes.joinIsNotEmpty(shape.getFaceShape(dir), supportShape, BooleanOp.ONLY_SECOND)}
 * repeatedly on the exact same immutable {@link VoxelShape} instances. Vanilla caches
 * {@code SupportType.FULL} via {@code Block.SHAPE_FULL_BLOCK_CACHE}, but neither {@code CENTER}
 * nor {@code RIGID} is cached.
 *
 * <p>This cache is strictly identity-keyed on known-immutable vanilla/Lithium {@link VoxelShape}
 * classes, packs all 6 directions x 2 support types (24 bits) into a single {@link AtomicInteger}
 * per slot, and stores the fixed 4096-slot table behind a {@link SoftReference} so it remains
 * GC-reclaimable under memory pressure.
 */
public final class SupportTypeShapeCache {
    public static final int TYPE_CENTER = 0;
    public static final int TYPE_RIGID = 1;

    private static final int TABLE_SIZE = 4096;
    private static final int TABLE_MASK = TABLE_SIZE - 1;

    private static volatile SoftReference<Entry[]> tableRef = new SoftReference<>(new Entry[TABLE_SIZE]);

    private SupportTypeShapeCache() {
    }

    private static final class Entry {
        final VoxelShape shape;
        final AtomicInteger bits;

        Entry(VoxelShape shape, int initialBits) {
            this.shape = shape;
            this.bits = new AtomicInteger(initialBits);
        }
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

        int shift = (direction.ordinal() * 2 + typeIndex) * 2;
        int computedBit = 1 << shift;
        int valueBit = computedBit << 1;

        Entry[] table = getOrCreateTable();
        int slot = ((System.identityHashCode(shape) * 0x9E3779B9) >>> 20) & TABLE_MASK;
        Entry entry = table[slot];
        if (entry != null && entry.shape == shape) {
            int mask = entry.bits.get();
            if ((mask & computedBit) != 0) {
                return (mask & valueBit) != 0;
            }
            boolean result = compute(shape, direction, supportShape);
            int update = computedBit | (result ? valueBit : 0);
            entry.bits.getAndAccumulate(update, (prev, u) -> prev | u);
            return result;
        }

        boolean result = compute(shape, direction, supportShape);
        int initial = computedBit | (result ? valueBit : 0);
        table[slot] = new Entry(shape, initial);
        return result;
    }

    static boolean compute(VoxelShape shape, Direction direction, VoxelShape supportShape) {
        return !Shapes.joinIsNotEmpty(shape.getFaceShape(direction), supportShape, BooleanOp.ONLY_SECOND);
    }

    static boolean isKnownImmutableShape(VoxelShape shape) {
        String name = shape.getClass().getName();
        return name.startsWith("net.minecraft.world.phys.shapes.")
                || name.startsWith("net.caffeinemc.mods.lithium.common.shapes.");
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
