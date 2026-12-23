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
 * <p>Uses {@link LongAdder} counters, pre-sized {@link ConcurrentHashMap}s, and volatile cap
 * latches so parallel {@code Worker-Main-*} threads avoid cross-core CAS contention and repeated
 * {@code ConcurrentHashMap.size()} scans across 6.5M+ quads and 8M+ vectors. All pools are
 * cleared immediately at the end of {@code ModelManager.apply(...)}.
 */
public final class ModelDedupPools {
    // Hard ceilings prevent runaway growth if a mod invokes QuadCollection.Builder outside reload.
    private static final int MAX_VECTOR_ENTRIES = 262_144;
    private static final int MAX_MATERIAL_ENTRIES = 262_144;
    private static final int MAX_NORMAL_COLOR_ENTRIES = 65_536;
    private static final int MAX_QUAD_ENTRIES = 2_000_000;
    private static final int MAX_QUAD_LIST_ENTRIES = 524_288;
    private static final int MAX_COLLECTION_ENTRIES = 262_144;
    private static final int MAX_MULTIPART_LIST_ENTRIES = 131_072;

    private static final ConcurrentHashMap<VectorKey, Vector3fc> VECTORS = new ConcurrentHashMap<>(262_144);
    private static final ConcurrentHashMap<BakedQuad.MaterialInfo, BakedQuad.MaterialInfo> MATERIALS =
            new ConcurrentHashMap<>(32_768);
    private static final ConcurrentHashMap<BakedNormals, BakedNormals> NORMALS = new ConcurrentHashMap<>(4_096);
    private static final ConcurrentHashMap<BakedColors, BakedColors> COLORS = new ConcurrentHashMap<>(1_024);
    private static final ConcurrentHashMap<BakedQuad, BakedQuad> QUADS = new ConcurrentHashMap<>(524_288);
    private static final ConcurrentHashMap<List<BakedQuad>, List<BakedQuad>> QUAD_LISTS =
            new ConcurrentHashMap<>(65_536);
    private static final ConcurrentHashMap<QuadCollectionKey, QuadCollection> COLLECTIONS =
            new ConcurrentHashMap<>(262_144);
    private static final ConcurrentHashMap<List<BlockStateModel>, List<BlockStateModel>> MULTIPART_LISTS =
            new ConcurrentHashMap<>(16_384);

    private static final LongAdder VECTORS_SEEN = new LongAdder();
    private static final LongAdder VECTORS_DEDUPED = new LongAdder();
    private static final LongAdder QUADS_SEEN = new LongAdder();
    private static final LongAdder QUADS_DEDUPED = new LongAdder();
    private static final LongAdder COLLECTIONS_SEEN = new LongAdder();
    private static final LongAdder COLLECTIONS_DEDUPED = new LongAdder();
    private static final LongAdder MULTIPART_SEEN = new LongAdder();
    private static final LongAdder MULTIPART_DEDUPED = new LongAdder();

    private static volatile boolean vectorsFull;
    private static volatile boolean materialsFull;
    private static volatile boolean normalsFull;
    private static volatile boolean colorsFull;
    private static volatile boolean quadsFull;
    private static volatile boolean quadListsFull;
    private static volatile boolean collectionsFull;
    private static volatile boolean multipartFull;

    private ModelDedupPools() {}

    public static Vector3fc internVector(Vector3fc v) {
        if (!OalgoPerfFlags.MODEL_DEDUP || v == null) {
            return v;
        }
        VECTORS_SEEN.increment();
        VectorKey key = new VectorKey(
                Float.floatToIntBits(v.x()),
                Float.floatToIntBits(v.y()),
                Float.floatToIntBits(v.z()));
        Vector3fc existing = VECTORS.get(key);
        if (existing != null) {
            VECTORS_DEDUPED.increment();
            return existing;
        }
        if (vectorsFull) {
            return v;
        }
        if (VECTORS.size() >= MAX_VECTOR_ENTRIES) {
            vectorsFull = true;
            return v;
        }
        // Always copy into a fresh Vector3f so a caller reusing a scratch mutable Vector3f
        // can never corrupt the canonical instance.
        Vector3f copy = new Vector3f(v.x(), v.y(), v.z());
        Vector3fc raced = VECTORS.putIfAbsent(key, copy);
        if (raced != null) {
            VECTORS_DEDUPED.increment();
            return raced;
        }
        return copy;
    }

    public static BakedQuad.MaterialInfo internMaterialInfo(BakedQuad.MaterialInfo info) {
        if (!OalgoPerfFlags.MODEL_DEDUP || info == null) {
            return info;
        }
        BakedQuad.MaterialInfo existing = MATERIALS.get(info);
        if (existing != null) {
            return existing;
        }
        if (materialsFull) {
            return info;
        }
        if (MATERIALS.size() >= MAX_MATERIAL_ENTRIES) {
            materialsFull = true;
            return info;
        }
        BakedQuad.MaterialInfo raced = MATERIALS.putIfAbsent(info, info);
        return raced != null ? raced : info;
    }

    public static BakedNormals internNormals(BakedNormals normals) {
        if (!OalgoPerfFlags.MODEL_DEDUP || normals == null || normals == BakedNormals.UNSPECIFIED) {
            return normals;
        }
        BakedNormals existing = NORMALS.get(normals);
        if (existing != null) {
            return existing;
        }
        if (normalsFull) {
            return normals;
        }
        if (NORMALS.size() >= MAX_NORMAL_COLOR_ENTRIES) {
            normalsFull = true;
            return normals;
        }
        BakedNormals raced = NORMALS.putIfAbsent(normals, normals);
        return raced != null ? raced : normals;
    }

    public static BakedColors internColors(BakedColors colors) {
        if (!OalgoPerfFlags.MODEL_DEDUP || colors == null || colors == BakedColors.DEFAULT) {
            return colors;
        }
        BakedColors existing = COLORS.get(colors);
        if (existing != null) {
            return existing;
        }
        if (colorsFull) {
            return colors;
        }
        if (COLORS.size() >= MAX_NORMAL_COLOR_ENTRIES) {
            colorsFull = true;
            return colors;
        }
        BakedColors raced = COLORS.putIfAbsent(colors, colors);
        return raced != null ? raced : colors;
    }

    public static BakedQuad internQuad(BakedQuad quad) {
        if (!OalgoPerfFlags.MODEL_DEDUP || quad == null) {
            return quad;
        }
        QUADS_SEEN.increment();
        // Fast lookup first: avoids rebuilding BakedQuad when an identical canonical quad exists.
        BakedQuad existing = QUADS.get(quad);
        if (existing != null) {
            QUADS_DEDUPED.increment();
            return existing;
        }
        if (quadsFull) {
            return quad;
        }
        if (QUADS.size() >= MAX_QUAD_ENTRIES) {
            quadsFull = true;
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
        BakedQuad raced = QUADS.putIfAbsent(canonical, canonical);
        if (raced != null) {
            QUADS_DEDUPED.increment();
            return raced;
        }
        return canonical;
    }

    public static List<BakedQuad> internQuadList(List<BakedQuad> list) {
        if (!OalgoPerfFlags.MODEL_DEDUP || list == null || list.isEmpty()) {
            return list;
        }
        List<BakedQuad> existing = QUAD_LISTS.get(list);
        if (existing != null) {
            return existing;
        }
        if (quadListsFull) {
            return list;
        }
        if (QUAD_LISTS.size() >= MAX_QUAD_LIST_ENTRIES) {
            quadListsFull = true;
            return list;
        }
        List<BakedQuad> raced = QUAD_LISTS.putIfAbsent(list, list);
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
        COLLECTIONS_SEEN.increment();
        QuadCollectionKey key = new QuadCollectionKey(
                internQuadList(unculled),
                internQuadList(north),
                internQuadList(south),
                internQuadList(east),
                internQuadList(west),
                internQuadList(up),
                internQuadList(down));
        QuadCollection existing = COLLECTIONS.get(key);
        if (existing != null) {
            COLLECTIONS_DEDUPED.increment();
            return existing;
        }
        if (collectionsFull) {
            return collection;
        }
        if (COLLECTIONS.size() >= MAX_COLLECTION_ENTRIES) {
            collectionsFull = true;
            return collection;
        }
        QuadCollection raced = COLLECTIONS.putIfAbsent(key, collection);
        if (raced != null) {
            COLLECTIONS_DEDUPED.increment();
            return raced;
        }
        return collection;
    }

    public static List<BlockStateModel> internMultiPartModels(List<BlockStateModel> models) {
        if (!OalgoPerfFlags.MODEL_DEDUP || models == null || models.isEmpty()) {
            return models;
        }
        MULTIPART_SEEN.increment();
        List<BlockStateModel> existing = MULTIPART_LISTS.get(models);
        if (existing != null) {
            MULTIPART_DEDUPED.increment();
            return existing;
        }
        if (multipartFull) {
            return models;
        }
        if (MULTIPART_LISTS.size() >= MAX_MULTIPART_LIST_ENTRIES) {
            multipartFull = true;
            return models;
        }
        List<BlockStateModel> immutable = List.copyOf(models);
        List<BlockStateModel> raced = MULTIPART_LISTS.putIfAbsent(immutable, immutable);
        if (raced != null) {
            MULTIPART_DEDUPED.increment();
            return raced;
        }
        return immutable;
    }

    public static void clearAfterModelReload() {
        long qSeen = QUADS_SEEN.sumThenReset();
        long qDedup = QUADS_DEDUPED.sumThenReset();
        long vSeen = VECTORS_SEEN.sumThenReset();
        long vDedup = VECTORS_DEDUPED.sumThenReset();
        long cSeen = COLLECTIONS_SEEN.sumThenReset();
        long cDedup = COLLECTIONS_DEDUPED.sumThenReset();
        long mSeen = MULTIPART_SEEN.sumThenReset();
        long mDedup = MULTIPART_DEDUPED.sumThenReset();

        int qUnique = QUADS.size();
        int vUnique = VECTORS.size();
        int cUnique = COLLECTIONS.size();

        VECTORS.clear();
        MATERIALS.clear();
        NORMALS.clear();
        COLORS.clear();
        QUADS.clear();
        QUAD_LISTS.clear();
        COLLECTIONS.clear();
        MULTIPART_LISTS.clear();

        vectorsFull = false;
        materialsFull = false;
        normalsFull = false;
        colorsFull = false;
        quadsFull = false;
        quadListsFull = false;
        collectionsFull = false;
        multipartFull = false;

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
    }

    public static int totalPoolEntries() {
        return VECTORS.size()
                + MATERIALS.size()
                + NORMALS.size()
                + COLORS.size()
                + QUADS.size()
                + QUAD_LISTS.size()
                + COLLECTIONS.size()
                + MULTIPART_LISTS.size();
    }

    private record VectorKey(int xBits, int yBits, int zBits) {}

    private static final class QuadCollectionKey {
        private final List<BakedQuad> unculled;
        private final List<BakedQuad> north;
        private final List<BakedQuad> south;
        private final List<BakedQuad> east;
        private final List<BakedQuad> west;
        private final List<BakedQuad> up;
        private final List<BakedQuad> down;
        private final int hash;

        QuadCollectionKey(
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
            this.hash = Objects.hash(unculled, north, south, east, west, up, down);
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
