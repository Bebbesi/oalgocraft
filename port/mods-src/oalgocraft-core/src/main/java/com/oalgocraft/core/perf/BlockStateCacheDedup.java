package com.oalgocraft.core.perf;

import com.oalgocraft.core.OalgoCraft;
import it.unimi.dsi.fastutil.doubles.DoubleList;
import java.lang.ref.WeakReference;
import java.util.Arrays;
import java.util.IdentityHashMap;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.ConcurrentLinkedQueue;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.LongAdder;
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
 * <p>Uses a per-thread {@link IdentityHashMap} fast-path (invalidated via a generation counter on
 * {@link #clearAfterBoot()}) so already-canonical shapes and face arrays returned by FerriteCore
 * or prior states hit in O(1) without allocating {@link VoxelShapeKey} arrays or walking 3D voxel
 * bitsets, and uses {@link LongAdder} + volatile cap latches for zero contention during parallel
 * {@code BlockStateBase.initCache()}.
 */
public final class BlockStateCacheDedup {
    private static final int MAX_SHAPE_CELLS_FOR_STRUCTURAL_KEY = 512;
    private static final int MAX_SHAPE_ENTRIES = 65_536;
    private static final int MAX_FACE_ARRAY_ENTRIES = 65_536;
    private static final int MAX_CACHE_ENTRIES = 131_072;
    private static final int MAX_THREAD_LOCAL_ENTRIES = 2_048;
    private static final int DIRECT_CACHE_SLOTS = 256;
    private static final int DIRECT_CACHE_MASK = DIRECT_CACHE_SLOTS - 1;
    private static final long UNPACKABLE_CACHE_FLAGS = Long.MIN_VALUE;

    private static final ConcurrentHashMap<VoxelShapeKey, VoxelShape> SHAPES = new ConcurrentHashMap<>(8_192);
    private static final ConcurrentHashMap<FaceArrayKey, VoxelShape[]> FACE_ARRAYS =
            new ConcurrentHashMap<>(32_768);
    private static final ConcurrentHashMap<CacheKey, Object> CACHES = new ConcurrentHashMap<>(65_536);

    private static final LongAdder CACHES_SEEN = new LongAdder();
    private static final LongAdder CACHES_DEDUPED = new LongAdder();
    private static final LongAdder SHAPES_SEEN = new LongAdder();
    private static final LongAdder SHAPES_DEDUPED = new LongAdder();
    private static final LongAdder FACE_ARRAYS_SEEN = new LongAdder();
    private static final LongAdder FACE_ARRAYS_DEDUPED = new LongAdder();

    private static volatile boolean shapesFull;
    private static volatile boolean faceArraysFull;
    private static volatile boolean cachesFull;

    private static final AtomicInteger GENERATION = new AtomicInteger(1);
    private static final ConcurrentLinkedQueue<WeakReference<ThreadCache>> ALL_THREAD_CACHES =
            new ConcurrentLinkedQueue<>();
    private static final ThreadLocal<ThreadCache> THREAD_CACHE = ThreadLocal.withInitial(() -> {
        ThreadCache tc = new ThreadCache(GENERATION.get());
        ALL_THREAD_CACHES.add(new WeakReference<>(tc));
        return tc;
    });

    private BlockStateCacheDedup() {}

    private static ThreadCache threadCache() {
        ThreadCache tc = THREAD_CACHE.get();
        int gen = GENERATION.get();
        if (tc.generation != gen) {
            tc.reset(gen);
            ALL_THREAD_CACHES.add(new WeakReference<>(tc));
        }
        return tc;
    }

    /**
     * O(1) pointer-identity fast-path for {@code occlusionShapesByFace} arrays already seen by
     * this thread (e.g. shared arrays returned by FerriteCore's {@code OalgoOcclusionDedup}).
     */
    public static VoxelShape[] tryFastFaceArray(VoxelShape[] faces) {
        if (!OalgoPerfFlags.BLOCKSTATE_CACHE_DEDUP || faces == null || faces.length == 0) {
            return null;
        }
        IdentityHashMap<VoxelShape[], VoxelShape[]> map = threadCache().faceArrays;
        if (map == null) {
            return null;
        }
        VoxelShape[] hit = map.get(faces);
        if (hit != null) {
            FACE_ARRAYS_SEEN.increment();
            FACE_ARRAYS_DEDUPED.increment();
        }
        return hit;
    }

    public static void recordFastFaceArray(VoxelShape[] rawFaces, VoxelShape[] canonical) {
        if (!OalgoPerfFlags.BLOCKSTATE_CACHE_DEDUP || rawFaces == null || canonical == null) {
            return;
        }
        IdentityHashMap<VoxelShape[], VoxelShape[]> map = threadCache().ensureFaceArrays();
        if (map.size() < MAX_THREAD_LOCAL_ENTRIES) {
            map.put(rawFaces, canonical);
            if (canonical != rawFaces && map.size() < MAX_THREAD_LOCAL_ENTRIES) {
                map.put(canonical, canonical);
            }
        }
    }

    public static VoxelShape internShape(VoxelShape shape, DiscreteVoxelShape discrete) {
        if (!OalgoPerfFlags.BLOCKSTATE_CACHE_DEDUP || shape == null) {
            return shape;
        }
        if (shape == Shapes.empty() || shape == Shapes.block()) {
            return shape;
        }
        ThreadCache tc = threadCache();
        IdentityHashMap<VoxelShape, VoxelShape> shapeMap = tc.shapes;
        if (shapeMap != null) {
            VoxelShape fast = shapeMap.get(shape);
            if (fast != null) {
                SHAPES_SEEN.increment();
                SHAPES_DEDUPED.increment();
                return fast;
            }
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

        SHAPES_SEEN.increment();
        VoxelShapeKey key = VoxelShapeKey.of(cls, shape, discrete, sx, sy, sz);
        VoxelShape existing = SHAPES.get(key);
        if (existing != null) {
            SHAPES_DEDUPED.increment();
            IdentityHashMap<VoxelShape, VoxelShape> cacheMap = tc.ensureShapes();
            if (cacheMap.size() < MAX_THREAD_LOCAL_ENTRIES) {
                cacheMap.put(shape, existing);
                if (existing != shape && cacheMap.size() < MAX_THREAD_LOCAL_ENTRIES) {
                    cacheMap.put(existing, existing);
                }
            }
            return existing;
        }
        if (shapesFull) {
            return shape;
        }
        if (SHAPES.size() >= MAX_SHAPE_ENTRIES) {
            shapesFull = true;
            return shape;
        }
        VoxelShape raced = SHAPES.putIfAbsent(key, shape);
        VoxelShape canonical = raced != null ? raced : shape;
        if (raced != null) {
            SHAPES_DEDUPED.increment();
        }
        IdentityHashMap<VoxelShape, VoxelShape> cacheMap = tc.ensureShapes();
        if (cacheMap.size() < MAX_THREAD_LOCAL_ENTRIES) {
            cacheMap.put(shape, canonical);
            if (canonical != shape && cacheMap.size() < MAX_THREAD_LOCAL_ENTRIES) {
                cacheMap.put(canonical, canonical);
            }
        }
        return canonical;
    }

    public static VoxelShape[] internFaceArray(VoxelShape[] faces) {
        if (!OalgoPerfFlags.BLOCKSTATE_CACHE_DEDUP || faces == null || faces.length == 0) {
            return faces;
        }
        FACE_ARRAYS_SEEN.increment();
        ThreadCache tc = threadCache();
        int directSlot = -1;
        if (faces.length == 6) {
            directSlot = directFaceSlot(faces);
            VoxelShape[] cached = tc.lookupFace6(directSlot, faces);
            if (cached != null) {
                FACE_ARRAYS_DEDUPED.increment();
                return cached;
            }
        }
        FaceArrayKey key = new FaceArrayKey(faces);
        VoxelShape[] existing = FACE_ARRAYS.get(key);
        if (existing != null) {
            FACE_ARRAYS_DEDUPED.increment();
            if (directSlot >= 0) {
                tc.storeFace6(directSlot, existing);
            }
            return existing;
        }
        if (faceArraysFull) {
            return faces;
        }
        if (FACE_ARRAYS.size() >= MAX_FACE_ARRAY_ENTRIES) {
            faceArraysFull = true;
            return faces;
        }
        VoxelShape[] raced = FACE_ARRAYS.putIfAbsent(key, faces);
        VoxelShape[] canonical = raced != null ? raced : faces;
        if (raced != null) {
            FACE_ARRAYS_DEDUPED.increment();
        }
        if (directSlot >= 0) {
            tc.storeFace6(directSlot, canonical);
        }
        return canonical;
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
        CACHES_SEEN.increment();
        ThreadCache tc = threadCache();
        long packedFlags = packCacheFlags(largeCollisionShape, isCollisionShapeFullBlock, faceSturdy);
        int directSlot = -1;
        if (packedFlags != UNPACKABLE_CACHE_FLAGS) {
            directSlot = directCacheSlot(collisionShape, packedFlags);
            Object fast = tc.lookupCache(directSlot, collisionShape, packedFlags, cache.getClass());
            if (fast != null) {
                CACHES_DEDUPED.increment();
                return (C) fast;
            }
        }
        CacheKey key = new CacheKey(collisionShape, largeCollisionShape, faceSturdy, isCollisionShapeFullBlock);
        Object existing = CACHES.get(key);
        if (existing != null && existing.getClass() == cache.getClass()) {
            CACHES_DEDUPED.increment();
            if (directSlot >= 0) {
                tc.storeCache(directSlot, collisionShape, packedFlags, existing);
            }
            return (C) existing;
        }
        if (cachesFull) {
            return cache;
        }
        if (CACHES.size() >= MAX_CACHE_ENTRIES) {
            cachesFull = true;
            return cache;
        }
        Object raced = CACHES.putIfAbsent(key, cache);
        Object canonical = (raced != null && raced.getClass() == cache.getClass()) ? raced : cache;
        if (canonical != cache) {
            CACHES_DEDUPED.increment();
        }
        if (directSlot >= 0) {
            tc.storeCache(directSlot, collisionShape, packedFlags, canonical);
        }
        return (C) canonical;
    }

    static long packCacheFlags(boolean largeCollisionShape, boolean isCollisionShapeFullBlock, boolean[] faceSturdy) {
        long bits = (largeCollisionShape ? 1L : 0L) | (isCollisionShapeFullBlock ? 2L : 0L);
        if (faceSturdy == null) {
            return bits | (1L << 2);
        }
        int len = faceSturdy.length;
        if (len > 32) {
            return UNPACKABLE_CACHE_FLAGS;
        }
        bits |= ((long) (len & 0x3F)) << 3;
        for (int i = 0; i < len; i++) {
            if (faceSturdy[i]) {
                bits |= 1L << (9 + i);
            }
        }
        return bits;
    }

    private static int directCacheSlot(VoxelShape collisionShape, long packedFlags) {
        int h = System.identityHashCode(collisionShape) ^ Long.hashCode(packedFlags);
        h ^= (h >>> 16);
        return h & DIRECT_CACHE_MASK;
    }

    private static int directFaceSlot(VoxelShape[] faces) {
        int h = 1;
        for (int i = 0; i < 6; i++) {
            h = 31 * h + System.identityHashCode(faces[i]);
        }
        h ^= (h >>> 16);
        return h & DIRECT_CACHE_MASK;
    }

    public static void clearAfterBoot() {
        long cSeen = CACHES_SEEN.sumThenReset();
        long cDedup = CACHES_DEDUPED.sumThenReset();
        long sSeen = SHAPES_SEEN.sumThenReset();
        long sDedup = SHAPES_DEDUPED.sumThenReset();
        long fSeen = FACE_ARRAYS_SEEN.sumThenReset();
        long fDedup = FACE_ARRAYS_DEDUPED.sumThenReset();
        int cUnique = CACHES.size();
        int sUnique = SHAPES.size();
        int fUnique = FACE_ARRAYS.size();

        CACHES.clear();
        SHAPES.clear();
        FACE_ARRAYS.clear();
        shapesFull = false;
        faceArraysFull = false;
        cachesFull = false;
        GENERATION.incrementAndGet();
        THREAD_CACHE.remove();
        WeakReference<ThreadCache> ref;
        while ((ref = ALL_THREAD_CACHES.poll()) != null) {
            ThreadCache tc = ref.get();
            if (tc != null) {
                tc.release();
            }
        }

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

    static int liveThreadCacheRefCountForTest() {
        return ALL_THREAD_CACHES.size();
    }

    private static final class ThreadCache {
        volatile int generation;
        volatile IdentityHashMap<VoxelShape, VoxelShape> shapes;
        volatile IdentityHashMap<VoxelShape[], VoxelShape[]> faceArrays;
        volatile VoxelShape[] directCacheShapes;
        volatile long[] directCacheFlags;
        volatile Object[] directCacheValues;
        volatile VoxelShape[][] directFace6;

        ThreadCache(int initialGen) {
            this.generation = initialGen;
        }

        IdentityHashMap<VoxelShape, VoxelShape> ensureShapes() {
            IdentityHashMap<VoxelShape, VoxelShape> map = this.shapes;
            if (map == null) {
                map = new IdentityHashMap<>(256);
                this.shapes = map;
            }
            return map;
        }

        IdentityHashMap<VoxelShape[], VoxelShape[]> ensureFaceArrays() {
            IdentityHashMap<VoxelShape[], VoxelShape[]> map = this.faceArrays;
            if (map == null) {
                map = new IdentityHashMap<>(256);
                this.faceArrays = map;
            }
            return map;
        }

        Object lookupCache(int slot, VoxelShape collisionShape, long packedFlags, Class<?> expectedClass) {
            Object[] values = this.directCacheValues;
            if (values == null) {
                return null;
            }
            Object candidate = values[slot];
            if (candidate != null
                    && candidate.getClass() == expectedClass
                    && this.directCacheShapes[slot] == collisionShape
                    && this.directCacheFlags[slot] == packedFlags) {
                return candidate;
            }
            return null;
        }

        void storeCache(int slot, VoxelShape collisionShape, long packedFlags, Object canonical) {
            Object[] values = this.directCacheValues;
            if (values == null) {
                this.directCacheShapes = new VoxelShape[DIRECT_CACHE_SLOTS];
                this.directCacheFlags = new long[DIRECT_CACHE_SLOTS];
                values = new Object[DIRECT_CACHE_SLOTS];
                this.directCacheValues = values;
            }
            this.directCacheShapes[slot] = collisionShape;
            this.directCacheFlags[slot] = packedFlags;
            values[slot] = canonical;
        }

        VoxelShape[] lookupFace6(int slot, VoxelShape[] faces) {
            VoxelShape[][] table = this.directFace6;
            if (table == null) {
                return null;
            }
            VoxelShape[] candidate = table[slot];
            if (candidate == null) {
                return null;
            }
            if (candidate == faces) {
                return candidate;
            }
            if (candidate[0] == faces[0]
                    && candidate[1] == faces[1]
                    && candidate[2] == faces[2]
                    && candidate[3] == faces[3]
                    && candidate[4] == faces[4]
                    && candidate[5] == faces[5]) {
                return candidate;
            }
            return null;
        }

        void storeFace6(int slot, VoxelShape[] canonical) {
            VoxelShape[][] table = this.directFace6;
            if (table == null) {
                table = new VoxelShape[DIRECT_CACHE_SLOTS][];
                this.directFace6 = table;
            }
            table[slot] = canonical;
        }

        void reset(int newGen) {
            release();
            this.generation = newGen;
        }

        void release() {
            this.shapes = null;
            this.faceArrays = null;
            this.directCacheShapes = null;
            this.directCacheFlags = null;
            this.directCacheValues = null;
            this.directFace6 = null;
        }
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
