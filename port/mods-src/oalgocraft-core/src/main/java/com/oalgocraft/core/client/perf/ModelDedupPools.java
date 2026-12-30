package com.oalgocraft.core.client.perf;

import com.oalgocraft.core.OalgoCraft;
import com.oalgocraft.core.perf.OalgoPerfFlags;
import java.util.List;
import java.util.Objects;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.LongAdder;
import net.minecraft.client.renderer.block.dispatch.BlockStateModel;
import net.minecraft.client.resources.model.geometry.BakedQuad;
import net.minecraft.client.resources.model.geometry.QuadCollection;
import net.neoforged.neoforge.client.model.quad.BakedColors;
import net.neoforged.neoforge.client.model.quad.BakedNormals;
import org.joml.Vector3f;
import org.joml.Vector3fc;

/**
 * Thread-safe canonical interning pools used during MC 26.4 model baking to collapse millions of
 * duplicate {@link BakedQuad}, {@link Vector3fc}, {@link BakedQuad.MaterialInfo},
 * {@link QuadCollection}, and {@code MultiPartModel} subset lists.
 *
 * <p>Uses zero-allocation {@link ThreadLocal} lookup probes, pre-hashed immutable keys (avoiding
 * repeated 12-field {@code BakedQuad.hashCode()} / {@code ListIterator} churn on hits and resizes),
 * sampled cap checks (eliminating per-miss {@code ConcurrentHashMap.size()} stripe scans), and
 * fully-reclaimable pool state released at the end of {@code ModelManager.apply(...)}.
 */
public final class ModelDedupPools {
    // Hard ceilings prevent runaway growth if a mod invokes QuadCollection.Builder outside reload.
    // Transient only: released at the end of ModelManager.apply(...). Raised to avoid hitting caps
    // observed on live client reloads (2.0M quads / 262k vectors / 262k collections).
    private static final int MAX_VECTOR_ENTRIES = 524_288;
    private static final int MAX_MATERIAL_ENTRIES = 262_144;
    private static final int MAX_NORMAL_COLOR_ENTRIES = 65_536;
    private static final int MAX_QUAD_ENTRIES = 4_000_000;
    private static final int MAX_QUAD_LIST_ENTRIES = 524_288;
    private static final int MAX_COLLECTION_ENTRIES = 524_288;
    private static final int MAX_MULTIPART_LIST_ENTRIES = 131_072;

    // Sample ConcurrentHashMap.mappingCount() once every 256 misses per thread instead of every miss.
    private static final int CAP_CHECK_MASK = 0xFF;

    private static volatile PoolState state;

    private static final ThreadLocal<ThreadProbes> PROBES = ThreadLocal.withInitial(ThreadProbes::new);

    private ModelDedupPools() {}

    private static PoolState getOrCreateState() {
        PoolState s = state;
        if (s != null) {
            return s;
        }
        synchronized (ModelDedupPools.class) {
            s = state;
            if (s == null) {
                s = new PoolState();
                state = s;
            }
            return s;
        }
    }

    public static Vector3fc internVector(Vector3fc v) {
        if (!OalgoPerfFlags.MODEL_DEDUP || v == null) {
            return v;
        }
        PoolState s = getOrCreateState();
        s.vectorsSeen.increment();

        int xb = Float.floatToIntBits(v.x());
        int yb = Float.floatToIntBits(v.y());
        int zb = Float.floatToIntBits(v.z());
        int hash = vectorHash(xb, yb, zb);

        ThreadProbes probes = PROBES.get();
        VectorKey probe = probes.vectorProbe;
        probe.xBits = xb;
        probe.yBits = yb;
        probe.zBits = zb;
        probe.hash = hash;

        Vector3fc existing = s.vectors.get(probe);
        if (existing != null) {
            s.vectorsDeduped.increment();
            return existing;
        }
        if (s.vectorsFull) {
            return v;
        }
        if ((probes.vectorMisses++ & CAP_CHECK_MASK) == 0 && s.vectors.mappingCount() >= MAX_VECTOR_ENTRIES) {
            s.vectorsFull = true;
            return v;
        }
        // Always copy into a fresh Vector3f so a caller reusing a scratch mutable Vector3f
        // can never corrupt the canonical instance.
        Vector3f copy = new Vector3f(v.x(), v.y(), v.z());
        VectorKey immutableKey = new VectorKey(xb, yb, zb, hash);
        Vector3fc raced = s.vectors.putIfAbsent(immutableKey, copy);
        if (raced != null) {
            s.vectorsDeduped.increment();
            return raced;
        }
        return copy;
    }

    public static BakedQuad.MaterialInfo internMaterialInfo(BakedQuad.MaterialInfo info) {
        if (!OalgoPerfFlags.MODEL_DEDUP || info == null) {
            return info;
        }
        PoolState s = getOrCreateState();
        BakedQuad.MaterialInfo existing = s.materials.get(info);
        if (existing != null) {
            return existing;
        }
        if (s.materialsFull) {
            return info;
        }
        if ((PROBES.get().miscMisses++ & CAP_CHECK_MASK) == 0 && s.materials.mappingCount() >= MAX_MATERIAL_ENTRIES) {
            s.materialsFull = true;
            return info;
        }
        BakedQuad.MaterialInfo raced = s.materials.putIfAbsent(info, info);
        return raced != null ? raced : info;
    }

    public static BakedNormals internNormals(BakedNormals normals) {
        if (!OalgoPerfFlags.MODEL_DEDUP || normals == null || normals == BakedNormals.UNSPECIFIED) {
            return normals;
        }
        PoolState s = getOrCreateState();
        BakedNormals existing = s.normals.get(normals);
        if (existing != null) {
            return existing;
        }
        if (s.normalsFull) {
            return normals;
        }
        if ((PROBES.get().miscMisses++ & CAP_CHECK_MASK) == 0
                && s.normals.mappingCount() >= MAX_NORMAL_COLOR_ENTRIES) {
            s.normalsFull = true;
            return normals;
        }
        BakedNormals raced = s.normals.putIfAbsent(normals, normals);
        return raced != null ? raced : normals;
    }

    public static BakedColors internColors(BakedColors colors) {
        if (!OalgoPerfFlags.MODEL_DEDUP || colors == null || colors == BakedColors.DEFAULT) {
            return colors;
        }
        PoolState s = getOrCreateState();
        BakedColors existing = s.colors.get(colors);
        if (existing != null) {
            return existing;
        }
        if (s.colorsFull) {
            return colors;
        }
        if ((PROBES.get().miscMisses++ & CAP_CHECK_MASK) == 0
                && s.colors.mappingCount() >= MAX_NORMAL_COLOR_ENTRIES) {
            s.colorsFull = true;
            return colors;
        }
        BakedColors raced = s.colors.putIfAbsent(colors, colors);
        return raced != null ? raced : colors;
    }

    public static BakedQuad internQuad(BakedQuad quad) {
        if (!OalgoPerfFlags.MODEL_DEDUP || quad == null) {
            return quad;
        }
        PoolState s = getOrCreateState();
        s.quadsSeen.increment();

        int hash = quadHash(quad);
        ThreadProbes probes = PROBES.get();
        QuadKey probe = probes.quadProbe;
        probe.quad = quad;
        probe.hash = hash;

        // Zero-allocation fast lookup using precomputed hash; avoids rebuilding BakedQuad on hits.
        BakedQuad existing = s.quads.get(probe);
        probe.quad = null;
        if (existing != null) {
            s.quadsDeduped.increment();
            return existing;
        }
        if (s.quadsFull) {
            return quad;
        }
        if ((probes.quadMisses++ & CAP_CHECK_MASK) == 0 && s.quads.mappingCount() >= MAX_QUAD_ENTRIES) {
            s.quadsFull = true;
            return quad;
        }
        Vector3fc p0 = internVector(quad.position0());
        Vector3fc p1 = internVector(quad.position1());
        Vector3fc p2 = internVector(quad.position2());
        Vector3fc p3 = internVector(quad.position3());
        BakedQuad.MaterialInfo mat = internMaterialInfo(quad.materialInfo());
        BakedNormals normals = internNormals(quad.bakedNormals());
        BakedColors colors = internColors(quad.bakedColors());

        BakedQuad canonical = (p0 == quad.position0()
                        && p1 == quad.position1()
                        && p2 == quad.position2()
                        && p3 == quad.position3()
                        && mat == quad.materialInfo()
                        && normals == quad.bakedNormals()
                        && colors == quad.bakedColors())
                ? quad
                : new BakedQuad(
                        p0,
                        p1,
                        p2,
                        p3,
                        quad.packedUV0(),
                        quad.packedUV1(),
                        quad.packedUV2(),
                        quad.packedUV3(),
                        quad.direction(),
                        mat,
                        normals,
                        colors);
        QuadKey immutableKey = new QuadKey(canonical, hash);
        BakedQuad raced = s.quads.putIfAbsent(immutableKey, canonical);
        if (raced != null) {
            s.quadsDeduped.increment();
            return raced;
        }
        return canonical;
    }

    public static List<BakedQuad> internQuadList(List<BakedQuad> list) {
        if (!OalgoPerfFlags.MODEL_DEDUP || list == null || list.isEmpty()) {
            return list;
        }
        PoolState s = getOrCreateState();
        List<BakedQuad> existing = s.quadLists.get(list);
        if (existing != null) {
            return existing;
        }
        if (s.quadListsFull) {
            return list;
        }
        if ((PROBES.get().miscMisses++ & CAP_CHECK_MASK) == 0
                && s.quadLists.mappingCount() >= MAX_QUAD_LIST_ENTRIES) {
            s.quadListsFull = true;
            return list;
        }
        List<BakedQuad> raced = s.quadLists.putIfAbsent(list, list);
        return raced != null ? raced : list;
    }

    public static QuadCollection internQuadCollection(
            QuadCollection collection,
            List<BakedQuad> unculled,
            List<BakedQuad> north,
            List<BakedQuad> south,
            List<BakedQuad> east,
            List<BakedQuad> west,
            List<BakedQuad> up,
            List<BakedQuad> down) {
        if (!OalgoPerfFlags.MODEL_DEDUP || collection == null || collection == QuadCollection.EMPTY) {
            return collection;
        }
        PoolState s = getOrCreateState();
        s.collectionsSeen.increment();
        List<BakedQuad> iu = internQuadList(unculled);
        List<BakedQuad> in = internQuadList(north);
        List<BakedQuad> is = internQuadList(south);
        List<BakedQuad> ie = internQuadList(east);
        List<BakedQuad> iw = internQuadList(west);
        List<BakedQuad> iup = internQuadList(up);
        List<BakedQuad> id = internQuadList(down);

        ThreadProbes probes = PROBES.get();
        QuadCollectionKey probe = probes.collectionProbe;
        probe.set(iu, in, is, ie, iw, iup, id);
        QuadCollection existing = s.collections.get(probe);
        probe.clear();
        if (existing != null) {
            s.collectionsDeduped.increment();
            return existing;
        }
        if (s.collectionsFull) {
            return collection;
        }
        if ((probes.miscMisses++ & CAP_CHECK_MASK) == 0
                && s.collections.mappingCount() >= MAX_COLLECTION_ENTRIES) {
            s.collectionsFull = true;
            return collection;
        }
        QuadCollectionKey key = new QuadCollectionKey(iu, in, is, ie, iw, iup, id);
        QuadCollection raced = s.collections.putIfAbsent(key, collection);
        if (raced != null) {
            s.collectionsDeduped.increment();
            return raced;
        }
        return collection;
    }

    public static List<BlockStateModel> internMultiPartModels(List<BlockStateModel> models) {
        if (!OalgoPerfFlags.MODEL_DEDUP || models == null || models.isEmpty()) {
            return models;
        }
        PoolState s = getOrCreateState();
        s.multipartSeen.increment();

        int hash = multiPartListHash(models);
        ThreadProbes probes = PROBES.get();
        MultiPartKey probe = probes.multiPartProbe;
        probe.list = models;
        probe.hash = hash;

        List<BlockStateModel> existing = s.multipartLists.get(probe);
        probe.list = null;
        if (existing != null) {
            s.multipartDeduped.increment();
            return existing;
        }
        if (s.multipartFull) {
            return models;
        }
        if ((probes.multiPartMisses++ & CAP_CHECK_MASK) == 0
                && s.multipartLists.mappingCount() >= MAX_MULTIPART_LIST_ENTRIES) {
            s.multipartFull = true;
            return models;
        }
        List<BlockStateModel> immutable = List.copyOf(models);
        MultiPartKey immutableKey = new MultiPartKey(immutable, hash);
        List<BlockStateModel> raced = s.multipartLists.putIfAbsent(immutableKey, immutable);
        if (raced != null) {
            s.multipartDeduped.increment();
            return raced;
        }
        return immutable;
    }

    public static void clearAfterModelReload() {
        PoolState s;
        synchronized (ModelDedupPools.class) {
            s = state;
            state = null;
        }
        if (s == null) {
            return;
        }
        long qSeen = s.quadsSeen.sumThenReset();
        long qDedup = s.quadsDeduped.sumThenReset();
        long vSeen = s.vectorsSeen.sumThenReset();
        long vDedup = s.vectorsDeduped.sumThenReset();
        long cSeen = s.collectionsSeen.sumThenReset();
        long cDedup = s.collectionsDeduped.sumThenReset();
        long mSeen = s.multipartSeen.sumThenReset();
        long mDedup = s.multipartDeduped.sumThenReset();

        int qUnique = s.quads.size();
        int vUnique = s.vectors.size();
        int cUnique = s.collections.size();

        if (qSeen > 0 || cSeen > 0 || mSeen > 0) {
            OalgoCraft.LOG.info(
                    "[oalgocraft-perf] ModelDedup reload complete & cleared: quads={}/{} deduped (unique={}), "
                            + "vectors={}/{} (unique={}), collections={}/{} (unique={}), multipart={}/{}",
                    qDedup,
                    qSeen,
                    qUnique,
                    vDedup,
                    vSeen,
                    vUnique,
                    cDedup,
                    cSeen,
                    cUnique,
                    mDedup,
                    mSeen);
        }
        clearFusionBakeCacheReflectively();
    }

    private static void clearFusionBakeCacheReflectively() {
        try {
            Class<?> fusionCache = Class.forName(
                    "com.supermartijn642.fusion.model.OalgoFusionBakeCache",
                    false,
                    ModelDedupPools.class.getClassLoader());
            fusionCache.getMethod("clear").invoke(null);
        } catch (Throwable ignored) {
            // Optional compatibility hook when Fusion is absent or unpatched.
        }
    }

    public static int totalPoolEntries() {
        PoolState s = state;
        if (s == null) {
            return 0;
        }
        return s.vectors.size()
                + s.materials.size()
                + s.normals.size()
                + s.colors.size()
                + s.quads.size()
                + s.quadLists.size()
                + s.collections.size()
                + s.multipartLists.size();
    }

    private static int vectorHash(int xb, int yb, int zb) {
        int h = xb;
        h = 31 * h + yb;
        h = 31 * h + zb;
        return h;
    }

    private static int vecHash(Vector3fc v) {
        if (v == null) {
            return 0;
        }
        return vectorHash(
                Float.floatToIntBits(v.x()),
                Float.floatToIntBits(v.y()),
                Float.floatToIntBits(v.z()));
    }

    private static int quadHash(BakedQuad q) {
        int h = vecHash(q.position0());
        h = 31 * h + vecHash(q.position1());
        h = 31 * h + vecHash(q.position2());
        h = 31 * h + vecHash(q.position3());
        h = 31 * h + Long.hashCode(q.packedUV0());
        h = 31 * h + Long.hashCode(q.packedUV1());
        h = 31 * h + Long.hashCode(q.packedUV2());
        h = 31 * h + Long.hashCode(q.packedUV3());
        h = 31 * h + Objects.hashCode(q.direction());
        h = 31 * h + Objects.hashCode(q.materialInfo());
        h = 31 * h + Objects.hashCode(q.bakedNormals());
        h = 31 * h + Objects.hashCode(q.bakedColors());
        return h;
    }

    private static boolean quadEquals(BakedQuad a, BakedQuad b) {
        if (a == b) {
            return true;
        }
        return a.packedUV0() == b.packedUV0()
                && a.packedUV1() == b.packedUV1()
                && a.packedUV2() == b.packedUV2()
                && a.packedUV3() == b.packedUV3()
                && a.direction() == b.direction()
                && vecEquals(a.position0(), b.position0())
                && vecEquals(a.position1(), b.position1())
                && vecEquals(a.position2(), b.position2())
                && vecEquals(a.position3(), b.position3())
                && (a.materialInfo() == b.materialInfo() || Objects.equals(a.materialInfo(), b.materialInfo()))
                && (a.bakedNormals() == b.bakedNormals() || Objects.equals(a.bakedNormals(), b.bakedNormals()))
                && (a.bakedColors() == b.bakedColors() || Objects.equals(a.bakedColors(), b.bakedColors()));
    }

    private static boolean vecEquals(Vector3fc a, Vector3fc b) {
        if (a == b) {
            return true;
        }
        if (a == null || b == null) {
            return false;
        }
        return Float.floatToIntBits(a.x()) == Float.floatToIntBits(b.x())
                && Float.floatToIntBits(a.y()) == Float.floatToIntBits(b.y())
                && Float.floatToIntBits(a.z()) == Float.floatToIntBits(b.z());
    }

    private static int multiPartListHash(List<BlockStateModel> list) {
        int h = 1;
        for (int i = 0, n = list.size(); i < n; i++) {
            BlockStateModel m = list.get(i);
            h = 31 * h + (m == null ? 0 : m.hashCode());
        }
        return h;
    }

    private static boolean multiPartListEquals(List<BlockStateModel> a, List<BlockStateModel> b) {
        if (a == b) {
            return true;
        }
        int n = a.size();
        if (n != b.size()) {
            return false;
        }
        for (int i = 0; i < n; i++) {
            BlockStateModel ea = a.get(i);
            BlockStateModel eb = b.get(i);
            if (ea != eb && !Objects.equals(ea, eb)) {
                return false;
            }
        }
        return true;
    }

    private static final class PoolState {
        final ConcurrentHashMap<VectorKey, Vector3fc> vectors = new ConcurrentHashMap<>(262_144);
        final ConcurrentHashMap<BakedQuad.MaterialInfo, BakedQuad.MaterialInfo> materials =
                new ConcurrentHashMap<>(32_768);
        final ConcurrentHashMap<BakedNormals, BakedNormals> normals = new ConcurrentHashMap<>(4_096);
        final ConcurrentHashMap<BakedColors, BakedColors> colors = new ConcurrentHashMap<>(1_024);
        final ConcurrentHashMap<QuadKey, BakedQuad> quads = new ConcurrentHashMap<>(1_048_576);
        final ConcurrentHashMap<List<BakedQuad>, List<BakedQuad>> quadLists = new ConcurrentHashMap<>(65_536);
        final ConcurrentHashMap<QuadCollectionKey, QuadCollection> collections = new ConcurrentHashMap<>(262_144);
        final ConcurrentHashMap<MultiPartKey, List<BlockStateModel>> multipartLists =
                new ConcurrentHashMap<>(32_768);

        final LongAdder vectorsSeen = new LongAdder();
        final LongAdder vectorsDeduped = new LongAdder();
        final LongAdder quadsSeen = new LongAdder();
        final LongAdder quadsDeduped = new LongAdder();
        final LongAdder collectionsSeen = new LongAdder();
        final LongAdder collectionsDeduped = new LongAdder();
        final LongAdder multipartSeen = new LongAdder();
        final LongAdder multipartDeduped = new LongAdder();

        volatile boolean vectorsFull;
        volatile boolean materialsFull;
        volatile boolean normalsFull;
        volatile boolean colorsFull;
        volatile boolean quadsFull;
        volatile boolean quadListsFull;
        volatile boolean collectionsFull;
        volatile boolean multipartFull;
    }

    private static final class ThreadProbes {
        final VectorKey vectorProbe = new VectorKey(0, 0, 0, 0);
        final QuadKey quadProbe = new QuadKey(null, 0);
        final MultiPartKey multiPartProbe = new MultiPartKey(null, 0);
        final QuadCollectionKey collectionProbe = new QuadCollectionKey(null, null, null, null, null, null, null);
        int vectorMisses;
        int quadMisses;
        int multiPartMisses;
        int miscMisses;
    }

    private static final class VectorKey {
        int xBits;
        int yBits;
        int zBits;
        int hash;

        VectorKey(int xBits, int yBits, int zBits, int hash) {
            this.xBits = xBits;
            this.yBits = yBits;
            this.zBits = zBits;
            this.hash = hash;
        }

        @Override
        public int hashCode() {
            return hash;
        }

        @Override
        public boolean equals(Object o) {
            if (this == o) return true;
            if (!(o instanceof VectorKey other)) return false;
            return hash == other.hash
                    && xBits == other.xBits
                    && yBits == other.yBits
                    && zBits == other.zBits;
        }
    }

    private static final class QuadKey {
        BakedQuad quad;
        int hash;

        QuadKey(BakedQuad quad, int hash) {
            this.quad = quad;
            this.hash = hash;
        }

        @Override
        public int hashCode() {
            return hash;
        }

        @Override
        public boolean equals(Object o) {
            if (this == o) return true;
            if (!(o instanceof QuadKey other)) return false;
            return hash == other.hash && quadEquals(quad, other.quad);
        }
    }

    private static final class MultiPartKey {
        List<BlockStateModel> list;
        int hash;

        MultiPartKey(List<BlockStateModel> list, int hash) {
            this.list = list;
            this.hash = hash;
        }

        @Override
        public int hashCode() {
            return hash;
        }

        @Override
        public boolean equals(Object o) {
            if (this == o) return true;
            if (!(o instanceof MultiPartKey other)) return false;
            return hash == other.hash && multiPartListEquals(list, other.list);
        }
    }

    private static final class QuadCollectionKey {
        private List<BakedQuad> unculled;
        private List<BakedQuad> north;
        private List<BakedQuad> south;
        private List<BakedQuad> east;
        private List<BakedQuad> west;
        private List<BakedQuad> up;
        private List<BakedQuad> down;
        private int hash;

        QuadCollectionKey(
                List<BakedQuad> unculled,
                List<BakedQuad> north,
                List<BakedQuad> south,
                List<BakedQuad> east,
                List<BakedQuad> west,
                List<BakedQuad> up,
                List<BakedQuad> down) {
            set(unculled, north, south, east, west, up, down);
        }

        void set(
                List<BakedQuad> unculled,
                List<BakedQuad> north,
                List<BakedQuad> south,
                List<BakedQuad> east,
                List<BakedQuad> west,
                List<BakedQuad> up,
                List<BakedQuad> down) {
            this.unculled = unculled;
            this.north = north;
            this.south = south;
            this.east = east;
            this.west = west;
            this.up = up;
            this.down = down;
            int h = Objects.hashCode(unculled);
            h = 31 * h + Objects.hashCode(north);
            h = 31 * h + Objects.hashCode(south);
            h = 31 * h + Objects.hashCode(east);
            h = 31 * h + Objects.hashCode(west);
            h = 31 * h + Objects.hashCode(up);
            h = 31 * h + Objects.hashCode(down);
            this.hash = h;
        }

        void clear() {
            this.unculled = null;
            this.north = null;
            this.south = null;
            this.east = null;
            this.west = null;
            this.up = null;
            this.down = null;
            this.hash = 0;
        }

        @Override
        public int hashCode() {
            return hash;
        }

        @Override
        public boolean equals(Object o) {
            if (this == o) return true;
            if (!(o instanceof QuadCollectionKey other)) return false;
            return hash == other.hash
                    && Objects.equals(unculled, other.unculled)
                    && Objects.equals(north, other.north)
                    && Objects.equals(south, other.south)
                    && Objects.equals(east, other.east)
                    && Objects.equals(west, other.west)
                    && Objects.equals(up, other.up)
                    && Objects.equals(down, other.down);
        }
    }
}
