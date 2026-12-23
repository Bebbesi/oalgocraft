package com.oalgocraft.core.perf;

import com.oalgocraft.core.OalgoCraft;
import it.unimi.dsi.fastutil.doubles.DoubleList;
import java.util.Arrays;
import java.util.Objects;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.AtomicLong;
import net.minecraft.core.Direction;
import net.minecraft.world.phys.shapes.ArrayVoxelShape;
import net.minecraft.world.phys.shapes.CubeVoxelShape;
import net.minecraft.world.phys.shapes.DiscreteVoxelShape;
import net.minecraft.world.phys.shapes.Shapes;
import net.minecraft.world.phys.shapes.VoxelShape;

/**
 * Whole-object canonicalization for MC 26.4 {@code BlockBehaviour.BlockStateBase.Cache},
 * {@link VoxelShape} (standard {@link ArrayVoxelShape}/{@link CubeVoxelShape}), and
 * {@code occlusionShapesByFace} arrays across the pack's ~2.13M {@code BlockState} instances.
 *
 * <p>FerriteCore 9.0.0 deduplicates only internal {@code collisionShape} / {@code faceSturdy}
 * subfields inside each {@code Cache}, leaving ~2.12M distinct immutable {@code Cache} wrapper
 * instances (~51 MB) plus unshared {@code ArrayVoxelShape}/{@code BitSet}/{@code VoxelShape[6]}
 * arrays in Old-Gen. Running at Mixin priority 1500 (strictly after FerriteCore's 1000), we
 * deduplicate the immutable {@code Cache} wrappers, shapes, and face arrays themselves, then
 * release all temporary intern tables after {@code FMLLoadCompleteEvent}.
 */
public final class BlockStateCacheDedup {
    private static final int MAX_SHAPE_CELLS_FOR_STRUCTURAL_KEY = 512;
    private static final int MAX_SHAPE_ENTRIES = 65_536;
    private static final int MAX_FACE_ARRAY_ENTRIES = 65_536;
    private static final int MAX_CACHE_ENTRIES = 131_072;

    private static final ConcurrentHashMap<VoxelShapeKey, VoxelShape> SHAPES = new ConcurrentHashMap<>(4_096);
    private static final ConcurrentHashMap<FaceArrayKey, VoxelShape[]> FACE_ARRAYS =
            new ConcurrentHashMap<>(4_096);
    private static final ConcurrentHashMap<CacheKey, Object> CACHES = new ConcurrentHashMap<>(8_192);

    private static final AtomicLong CACHES_SEEN = new AtomicLong();
    private static final AtomicLong CACHES_DEDUPED = new AtomicLong();
    private static final AtomicLong SHAPES_SEEN = new AtomicLong();
    private static final AtomicLong SHAPES_DEDUPED = new AtomicLong();
    private static final AtomicLong FACE_ARRAYS_SEEN = new AtomicLong();
    private static final AtomicLong FACE_ARRAYS_DEDUPED = new AtomicLong();

    private BlockStateCacheDedup() {}

    public static VoxelShape internShape(VoxelShape shape, DiscreteVoxelShape discrete) {
        if (!OalgoPerfFlags.BLOCKSTATE_CACHE_DEDUP || shape == null) {
            return shape;
        }
        if (shape == Shapes.empty() || shape == Shapes.block()) {
            return shape;
        }
        Class<?> cls = shape.getClass();
        // Only canonicalize standard immutable vanilla VoxelShape implementations.
        if (cls != ArrayVoxelShape.class && cls != CubeVoxelShape.class) {
            return shape;
        }
        if (discrete == null) {
            return shape;
        }
        int sx = discrete.getXSize();
        int sy = discrete.getYSize();
        int sz = discrete.getZSize();
        long cells = (long) sx * sy * sz;
        if (cells <= 0 || cells > MAX_SHAPE_CELLS_FOR_STRUCTURAL_KEY) {
            return shape;
        }

        SHAPES_SEEN.incrementAndGet();
        VoxelShapeKey key = VoxelShapeKey.of(cls, shape, discrete, sx, sy, sz);
        VoxelShape existing = SHAPES.get(key);
        if (existing != null) {
            SHAPES_DEDUPED.incrementAndGet();
            return existing;
        }
        if (SHAPES.size() >= MAX_SHAPE_ENTRIES) {
            return shape;
        }
        VoxelShape raced = SHAPES.putIfAbsent(key, shape);
        if (raced != null) {
            SHAPES_DEDUPED.incrementAndGet();
            return raced;
        }
        return shape;
    }

    public static VoxelShape[] internFaceArray(VoxelShape[] faces) {
        if (!OalgoPerfFlags.BLOCKSTATE_CACHE_DEDUP || faces == null || faces.length == 0) {
            return faces;
        }
        FACE_ARRAYS_SEEN.incrementAndGet();
        FaceArrayKey key = new FaceArrayKey(faces);
        VoxelShape[] existing = FACE_ARRAYS.get(key);
        if (existing != null) {
            FACE_ARRAYS_DEDUPED.incrementAndGet();
            return existing;
        }
        if (FACE_ARRAYS.size() >= MAX_FACE_ARRAY_ENTRIES) {
            return faces;
        }
        VoxelShape[] raced = FACE_ARRAYS.putIfAbsent(key, faces);
        if (raced != null) {
            FACE_ARRAYS_DEDUPED.incrementAndGet();
            return raced;
        }
        return faces;
    }

    @SuppressWarnings("unchecked")
    public static <C> C internCache(
            C cache,
            VoxelShape collisionShape,
            boolean largeCollisionShape,
            boolean[] faceSturdy,
            boolean isCollisionShapeFullBlock) {
        if (!OalgoPerfFlags.BLOCKSTATE_CACHE_DEDUP || cache == null) {
            return cache;
        }
        CACHES_SEEN.incrementAndGet();
        CacheKey key = new CacheKey(collisionShape, largeCollisionShape, faceSturdy, isCollisionShapeFullBlock);
        Object existing = CACHES.get(key);
        if (existing != null && existing.getClass() == cache.getClass()) {
            CACHES_DEDUPED.incrementAndGet();
            return (C) existing;
        }
        if (CACHES.size() >= MAX_CACHE_ENTRIES) {
            return cache;
        }
        Object raced = CACHES.putIfAbsent(key, cache);
        if (raced != null && raced.getClass() == cache.getClass()) {
            CACHES_DEDUPED.incrementAndGet();
            return (C) raced;
        }
        return cache;
    }

    public static void clearAfterBoot() {
        long cSeen = CACHES_SEEN.getAndSet(0);
        long cDedup = CACHES_DEDUPED.getAndSet(0);
        long sSeen = SHAPES_SEEN.getAndSet(0);
        long sDedup = SHAPES_DEDUPED.getAndSet(0);
        long fSeen = FACE_ARRAYS_SEEN.getAndSet(0);
        long fDedup = FACE_ARRAYS_DEDUPED.getAndSet(0);
        int cUnique = CACHES.size();
        int sUnique = SHAPES.size();
        int fUnique = FACE_ARRAYS.size();

        CACHES.clear();
        SHAPES.clear();
        FACE_ARRAYS.clear();

        if (cSeen > 0 || sSeen > 0 || fSeen > 0) {
            OalgoCraft.LOG.info(
                    "[oalgocraft-perf] BlockStateCacheDedup boot complete & cleared: caches={}/{} deduped (unique={}), "
                            + "shapes={}/{} (unique={}), occlusionFaceArrays={}/{} (unique={})",
                    cDedup,
                    cSeen,
                    cUnique,
                    sDedup,
                    sSeen,
                    sUnique,
                    fDedup,
                    fSeen,
                    fUnique);
        }
    }

    public static int totalPoolEntries() {
        return CACHES.size() + SHAPES.size() + FACE_ARRAYS.size();
    }

    private static final class VoxelShapeKey {
        private final Class<?> shapeClass;
        private final int sx;
        private final int sy;
        private final int sz;
        private final long[] occupancy;
        private final double[] xs;
        private final double[] ys;
        private final double[] zs;
        private final int hash;

        private VoxelShapeKey(
                Class<?> shapeClass,
                int sx,
                int sy,
                int sz,
                long[] occupancy,
                double[] xs,
                double[] ys,
                double[] zs) {
            this.shapeClass = shapeClass;
            this.sx = sx;
            this.sy = sy;
            this.sz = sz;
            this.occupancy = occupancy;
            this.xs = xs;
            this.ys = ys;
            this.zs = zs;
            int h = shapeClass.hashCode();
            h = 31 * h + sx;
            h = 31 * h + sy;
            h = 31 * h + sz;
            h = 31 * h + Arrays.hashCode(occupancy);
            h = 31 * h + Arrays.hashCode(xs);
            h = 31 * h + Arrays.hashCode(ys);
            h = 31 * h + Arrays.hashCode(zs);
            this.hash = h;
        }

        static VoxelShapeKey of(
                Class<?> shapeClass,
                VoxelShape shape,
                DiscreteVoxelShape discrete,
                int sx,
                int sy,
                int sz) {
            int totalBits = sx * sy * sz;
            long[] bits = new long[(totalBits + 63) >>> 6];
            int bitIndex = 0;
            for (int x = 0; x < sx; x++) {
                for (int y = 0; y < sy; y++) {
                    for (int z = 0; z < sz; z++) {
                        if (discrete.isFull(x, y, z)) {
                            bits[bitIndex >>> 6] |= (1L << (bitIndex & 63));
                        }
                        bitIndex++;
                    }
                }
            }
            double[] xs = toDoubleArray(shape.getCoords(Direction.Axis.X));
            double[] ys = toDoubleArray(shape.getCoords(Direction.Axis.Y));
            double[] zs = toDoubleArray(shape.getCoords(Direction.Axis.Z));
            return new VoxelShapeKey(shapeClass, sx, sy, sz, bits, xs, ys, zs);
        }

        private static double[] toDoubleArray(DoubleList list) {
            int n = list.size();
            double[] out = new double[n];
            for (int i = 0; i < n; i++) {
                out[i] = list.getDouble(i);
            }
            return out;
        }

        @Override
        public int hashCode() {
            return hash;
        }

        @Override
        public boolean equals(Object o) {
            if (this == o) return true;
            if (!(o instanceof VoxelShapeKey other)) return false;
            return hash == other.hash
                    && shapeClass == other.shapeClass
                    && sx == other.sx
                    && sy == other.sy
                    && sz == other.sz
                    && Arrays.equals(occupancy, other.occupancy)
                    && Arrays.equals(xs, other.xs)
                    && Arrays.equals(ys, other.ys)
                    && Arrays.equals(zs, other.zs);
        }
    }

    private static final class FaceArrayKey {
        private final VoxelShape[] faces;
        private final int hash;

        FaceArrayKey(VoxelShape[] faces) {
            this.faces = faces;
            int h = 1;
            for (VoxelShape f : faces) {
                h = 31 * h + System.identityHashCode(f);
            }
            this.hash = h;
        }

        @Override
        public int hashCode() {
            return hash;
        }

        @Override
        public boolean equals(Object o) {
            if (this == o) return true;
            if (!(o instanceof FaceArrayKey other)) return false;
            if (hash != other.hash || faces.length != other.faces.length) return false;
            for (int i = 0; i < faces.length; i++) {
                if (faces[i] != other.faces[i]) return false;
            }
            return true;
        }
    }

    private static final class CacheKey {
        private final VoxelShape collisionShape;
        private final boolean largeCollisionShape;
        private final boolean[] faceSturdy;
        private final boolean isCollisionShapeFullBlock;
        private final int hash;

        CacheKey(
                VoxelShape collisionShape,
                boolean largeCollisionShape,
                boolean[] faceSturdy,
                boolean isCollisionShapeFullBlock) {
            this.collisionShape = collisionShape;
            this.largeCollisionShape = largeCollisionShape;
            this.faceSturdy = faceSturdy;
            this.isCollisionShapeFullBlock = isCollisionShapeFullBlock;
            int h = System.identityHashCode(collisionShape);
            h = 31 * h + Boolean.hashCode(largeCollisionShape);
            h = 31 * h + Arrays.hashCode(faceSturdy);
            h = 31 * h + Boolean.hashCode(isCollisionShapeFullBlock);
            this.hash = h;
        }

        @Override
        public int hashCode() {
            return hash;
        }

        @Override
        public boolean equals(Object o) {
            if (this == o) return true;
            if (!(o instanceof CacheKey other)) return false;
            return hash == other.hash
                    && collisionShape == other.collisionShape
                    && largeCollisionShape == other.largeCollisionShape
                    && isCollisionShapeFullBlock == other.isCollisionShapeFullBlock
                    && Arrays.equals(faceSturdy, other.faceSturdy);
        }
    }
}
