package com.oalgocraft.core.worldgen.wgaccel;

import it.unimi.dsi.fastutil.objects.ReferenceOpenHashSet;
import net.minecraft.core.BlockPos;
import net.minecraft.core.HolderSet;
import net.minecraft.core.Vec3i;
import net.minecraft.tags.TagKey;
import net.minecraft.world.level.WorldGenLevel;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.chunk.ChunkAccess;
import net.minecraft.world.level.chunk.LevelChunkSection;
import net.minecraft.world.level.chunk.status.ChunkStatus;
import net.minecraft.world.level.levelgen.blockpredicates.BlockPredicate;

import java.lang.reflect.Field;
import java.util.List;
import java.util.concurrent.ConcurrentHashMap;
import java.util.function.Predicate;

/**
 * Palette- and section-accelerated disk column filtering for {@code DiskFeature}
 * (adapted from MIT-licensed Arona74/wgaccel for MC 26.4).
 *
 * <p>Skips entire disks or disk columns whose chunk-section palettes cannot satisfy the
 * target {@link BlockPredicate}'s necessary at-origin block condition. Preserves vanilla
 * placement order and {@code RandomSource} consumption 100% identically.
 *
 * <p>Kill-switch: {@code -Doalgocraft.wgaccel.disk=false}
 */
public final class DiskColumns {
    public static final int DISK_EMPTY = -1;
    public static final int DISK_UNINDEXED = 0;
    public static final int DISK_ACTIVE = 1;

    private record Derived(Predicate<BlockState> need, boolean exact) {}

    private static final int MAX_DERIVED_CACHE = 4_096;
    private static final Derived NONE = new Derived(null, false);
    private static final ConcurrentHashMap<BlockPredicate, Derived> NEEDS = new ConcurrentHashMap<>();
    private static volatile boolean needsFull;
    private static volatile Field offsetField;
    private static volatile Field blocksField;
    private static volatile Field tagField;
    private static final ConcurrentHashMap<Class<?>, Field> PREDICATES_FIELDS = new ConcurrentHashMap<>();

    private static final class ColumnState {
        boolean diskIndexed;
        BlockPredicate diskTarget;
        Derived diskDerived;
        int diskMinCx;
        int diskMinCz;
        int diskSpanX;
        final ChunkAccess[] diskChunks = new ChunkAccess[4];
        final boolean[] diskChunkHas = new boolean[4];

        BlockPredicate target;
        int x;
        int z;
        int top;
        long mask;
        boolean exact;
    }

    private static final ThreadLocal<ColumnState> STATE = ThreadLocal.withInitial(ColumnState::new);

    private DiskColumns() {}

    /** Releases cached {@link BlockPredicate} derivations across world restarts/reloads. */
    public static void clearCache() {
        NEEDS.clear();
        needsFull = false;
    }

    public static boolean isEnabled() {
        return !"false".equalsIgnoreCase(System.getProperty("oalgocraft.wgaccel.disk", "true"));
    }

    public static int beginDisk(BlockPredicate target, WorldGenLevel level, int ox, int oz, int radius, int top, int bottom) {
        if (top <= bottom || radius < 0) {
            return DISK_EMPTY;
        }
        ColumnState col = STATE.get();
        Derived derived = lookupDerived(target);
        Predicate<BlockState> need = derived.need;
        col.diskTarget = target;
        col.diskDerived = derived;

        if (need == null) {
            col.diskIndexed = false;
            return DISK_UNINDEXED;
        }

        int minCx = (ox - radius) >> 4;
        int maxCx = (ox + radius) >> 4;
        int minCz = (oz - radius) >> 4;
        int maxCz = (oz + radius) >> 4;
        int spanX = maxCx - minCx + 1;
        int spanZ = maxCz - minCz + 1;
        if (spanX > 2 || spanZ > 2) {
            col.diskIndexed = false;
            return DISK_UNINDEXED;
        }

        col.diskMinCx = minCx;
        col.diskMinCz = minCz;
        col.diskSpanX = spanX;
        boolean anyMaybe = false;
        for (int dz = 0; dz < spanZ; dz++) {
            for (int dx = 0; dx < spanX; dx++) {
                int slot = dz * spanX + dx;
                ChunkAccess chunk = level.getChunk(minCx + dx, minCz + dz, ChunkStatus.EMPTY, false);
                col.diskChunks[slot] = chunk;
                if (chunk == null) {
                    col.diskChunkHas[slot] = true;
                    anyMaybe = true;
                    continue;
                }
                int low = chunk.getSectionIndex(bottom + 1);
                int high = chunk.getSectionIndex(top);
                LevelChunkSection[] sections = chunk.getSections();
                int minY = chunk.getMinY();
                if (low < 0 || high >= sections.length || bottom + 1 < minY || top >= minY + chunk.getHeight()) {
                    col.diskChunkHas[slot] = true;
                    anyMaybe = true;
                    continue;
                }
                boolean chunkHas = false;
                for (int sy = high; sy >= low; sy--) {
                    if (sections[sy].maybeHas(need)) {
                        chunkHas = true;
                        break;
                    }
                }
                col.diskChunkHas[slot] = chunkHas;
                anyMaybe |= chunkHas;
            }
        }

        if (!anyMaybe) {
            clearDiskChunks(col);
            return DISK_EMPTY;
        }

        col.diskIndexed = true;
        return DISK_ACTIVE;
    }

    public static boolean skipDiskColumn(WorldGenLevel level, int top, int bottom, BlockPos pos) {
        ColumnState col = STATE.get();
        Derived derived = col.diskDerived;
        Predicate<BlockState> need = derived != null ? derived.need : null;
        if (need == null || top <= bottom) {
            return false;
        }

        int cx = pos.getX() >> 4;
        int cz = pos.getZ() >> 4;
        ChunkAccess chunk;
        if (col.diskIndexed) {
            int slot = (cz - col.diskMinCz) * col.diskSpanX + (cx - col.diskMinCx);
            if (slot >= 0 && slot < 4) {
                if (!col.diskChunkHas[slot]) {
                    return true;
                }
                chunk = col.diskChunks[slot];
            } else {
                chunk = level.getChunk(cx, cz, ChunkStatus.EMPTY, false);
            }
        } else {
            chunk = level.getChunk(cx, cz, ChunkStatus.EMPTY, false);
        }

        return skipInChunk(col.diskTarget, derived, need, chunk, top, bottom, pos, col);
    }

    private static boolean skipInChunk(
            BlockPredicate target,
            Derived derived,
            Predicate<BlockState> need,
            ChunkAccess chunk,
            int top,
            int bottom,
            BlockPos pos,
            ColumnState col) {
        if (chunk == null) {
            return false;
        }
        int low = chunk.getSectionIndex(bottom + 1);
        int high = chunk.getSectionIndex(top);
        LevelChunkSection[] sections = chunk.getSections();
        int minY = chunk.getMinY();
        if (low < 0 || high >= sections.length || bottom + 1 < minY || top >= minY + chunk.getHeight()) {
            return false;
        }

        int lx = pos.getX() & 15;
        int lz = pos.getZ() & 15;
        long mask = 0L;
        for (int sy = high; sy >= low; sy--) {
            LevelChunkSection section = sections[sy];
            if (!section.maybeHas(need)) {
                continue;
            }
            int secMinY = minY + (sy << 4);
            int yTop = Math.min(top, secMinY + 15);
            int yBot = Math.max(bottom + 1, secMinY);
            if (section.hasOnlyAir()) {
                if (need.test(Blocks.AIR.defaultBlockState())) {
                    for (int y = yTop; y >= yBot; y--) {
                        if (top - y >= 64) {
                            return false;
                        }
                        mask |= 1L << (top - y);
                    }
                }
                continue;
            }
            for (int y = yTop; y >= yBot; y--) {
                if (need.test(section.getBlockState(lx, y & 15, lz))) {
                    if (top - y >= 64) {
                        return false;
                    }
                    mask |= 1L << (top - y);
                }
            }
        }

        if (mask != 0L) {
            col.target = target;
            col.x = pos.getX();
            col.z = pos.getZ();
            col.top = top;
            col.mask = mask;
            col.exact = derived.exact;
            return false;
        }
        return true;
    }

    public static boolean test(BlockPredicate target, WorldGenLevel level, BlockPos pos) {
        ColumnState col = STATE.get();
        if (col.target == target && col.x == pos.getX() && col.z == pos.getZ()) {
            int row = col.top - pos.getY();
            if (row >= 0 && row < 64) {
                if ((col.mask & (1L << row)) == 0L) {
                    return false;
                }
                if (col.exact) {
                    return true;
                }
            }
        }
        return target.test(level, pos);
    }

    public static void doneColumn() {
        STATE.get().target = null;
    }

    public static void endDisk() {
        ColumnState col = STATE.get();
        col.diskIndexed = false;
        col.diskTarget = null;
        col.diskDerived = null;
        col.target = null;
        clearDiskChunks(col);
    }

    private static void clearDiskChunks(ColumnState col) {
        for (int i = 0; i < 4; i++) {
            col.diskChunks[i] = null;
        }
    }

    static int countCircleColumns(int radius) {
        if (radius < 0) return 0;
        int r2 = radius * radius;
        int count = 0;
        for (int dz = -radius; dz <= radius; dz++) {
            int dz2 = dz * dz;
            for (int dx = -radius; dx <= radius; dx++) {
                if (dx * dx + dz2 <= r2) {
                    count++;
                }
            }
        }
        return count;
    }

    private static Derived lookupDerived(BlockPredicate target) {
        Derived cached = NEEDS.get(target);
        if (cached != null) {
            return cached;
        }
        Derived derived = deriveNeed(target);
        if (!needsFull) {
            if (NEEDS.size() >= MAX_DERIVED_CACHE) {
                needsFull = true;
            } else {
                Derived raced = NEEDS.putIfAbsent(target, derived);
                if (raced != null) {
                    return raced;
                }
            }
        }
        return derived;
    }

    private static Derived deriveNeed(BlockPredicate target) {
        try {
            Derived d = derive(target);
            return d == null ? NONE : d;
        } catch (ReflectiveOperationException | RuntimeException ignored) {
            return NONE;
        }
    }

    @SuppressWarnings("unchecked")
    private static Derived derive(BlockPredicate predicate) throws ReflectiveOperationException {
        String kind = predicate.getClass().getSimpleName();
        switch (kind) {
            case "MatchingBlocksPredicate" -> {
                if (!Vec3i.ZERO.equals(field(predicate, "offset"))) {
                    return null;
                }
                HolderSet<Block> blocks = (HolderSet<Block>) field(predicate, "blocks");
                if (blocks.unwrapKey().isPresent()) {
                    return new Derived(state -> state.is(blocks), true);
                }
                BlockSet set = new BlockSet();
                blocks.forEach(holder -> set.blocks.add(holder.value()));
                return new Derived(set, true);
            }
            case "MatchingBlockTagPredicate" -> {
                if (!Vec3i.ZERO.equals(field(predicate, "offset"))) {
                    return null;
                }
                TagKey<Block> tag = (TagKey<Block>) field(predicate, "tag");
                return new Derived(state -> state.is(tag), true);
            }
            case "AllOfPredicate" -> {
                Predicate<BlockState> all = null;
                boolean allExact = true;
                for (BlockPredicate child : (List<BlockPredicate>) field(predicate, "predicates")) {
                    Derived sub = derive(child);
                    if (sub == null) {
                        allExact = false;
                    } else {
                        Predicate<BlockState> need = sub.need;
                        all = all == null ? need
                                : (all instanceof BlockSet a && need instanceof BlockSet b ? a.and(b) : all.and(need));
                        allExact &= sub.exact;
                    }
                }
                return all == null ? null : new Derived(all, allExact);
            }
            case "AnyOfPredicate" -> {
                Predicate<BlockState> any = null;
                boolean allExact = true;
                for (BlockPredicate child : (List<BlockPredicate>) field(predicate, "predicates")) {
                    Derived sub = derive(child);
                    if (sub == null) {
                        return null;
                    }
                    Predicate<BlockState> need = sub.need;
                    any = any == null ? need
                            : (any instanceof BlockSet a && need instanceof BlockSet b ? a.or(b) : any.or(need));
                    allExact &= sub.exact;
                }
                return any == null ? null : new Derived(any, allExact);
            }
            default -> {
                return null;
            }
        }
    }

    private static final class BlockSet implements Predicate<BlockState> {
        final ReferenceOpenHashSet<Block> blocks = new ReferenceOpenHashSet<>();

        @Override
        public boolean test(BlockState state) {
            return this.blocks.contains(state.getBlock());
        }

        BlockSet and(BlockSet other) {
            BlockSet both = new BlockSet();
            for (Block b : this.blocks) {
                if (other.blocks.contains(b)) {
                    both.blocks.add(b);
                }
            }
            return both;
        }

        BlockSet or(BlockSet other) {
            BlockSet either = new BlockSet();
            either.blocks.addAll(this.blocks);
            either.blocks.addAll(other.blocks);
            return either;
        }
    }

    private static Object field(Object owner, String name) throws ReflectiveOperationException {
        Field known = switch (name) {
            case "offset" -> offsetField;
            case "blocks" -> blocksField;
            case "tag" -> tagField;
            default -> PREDICATES_FIELDS.get(owner.getClass());
        };
        if (known == null) {
            for (Class<?> type = owner.getClass(); type != null && known == null; type = type.getSuperclass()) {
                try {
                    known = type.getDeclaredField(name);
                } catch (NoSuchFieldException ignored) {
                }
            }
            if (known == null) {
                throw new NoSuchFieldException(owner.getClass().getName() + "." + name);
            }
            known.setAccessible(true);
            switch (name) {
                case "offset" -> offsetField = known;
                case "blocks" -> blocksField = known;
                case "tag" -> tagField = known;
                default -> PREDICATES_FIELDS.put(owner.getClass(), known);
            }
        }
        return known.get(owner);
    }
}
