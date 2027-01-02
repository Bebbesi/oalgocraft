package ca.spottedleaf.starlight.common.light.vanillainterface;

import ca.spottedleaf.starlight.common.chunk.ExtendedChunk;
import ca.spottedleaf.starlight.common.light.ClientStarLightLightingProvider;
import ca.spottedleaf.starlight.common.light.SWMRNibbleArray;
import ca.spottedleaf.starlight.common.light.StarLightInterface;
import ca.spottedleaf.starlight.common.light.StarLightLightingProvider;
import ca.spottedleaf.starlight.common.util.CoordinateUtils;
import ca.spottedleaf.starlight.common.util.WorldUtil;
import it.unimi.dsi.fastutil.longs.Long2ObjectLinkedOpenHashMap;
import it.unimi.dsi.fastutil.longs.Long2ObjectOpenHashMap;
import it.unimi.dsi.fastutil.longs.LongOpenHashSet;
import net.minecraft.core.BlockPos;
import net.minecraft.core.SectionPos;
import net.minecraft.world.level.ChunkPos;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.LightLayer;
import net.minecraft.world.level.chunk.ChunkAccess;
import net.minecraft.world.level.chunk.DataLayer;
import net.minecraft.world.level.chunk.LevelChunk;
import net.minecraft.world.level.chunk.LightChunkGetter;
import net.minecraft.world.level.lighting.LayerLightEventListener;
import net.minecraft.world.level.lighting.LayerLightSectionStorage;
import net.minecraft.world.level.lighting.LevelLightEngine;
import org.jspecify.annotations.Nullable;

import java.lang.invoke.MethodHandles;
import java.lang.invoke.VarHandle;
import java.util.concurrent.locks.StampedLock;

public class BaseLevelLightEngineVanillaInterface extends LevelLightEngine implements StarLightLightingProvider, ClientStarLightLightingProvider {

    private static final int PENDING_LIGHT_MAX_CHUNKS = 256;
    private static final VarHandle NIBBLE_ARRAY_HANDLE = MethodHandles.arrayElementVarHandle(SWMRNibbleArray[].class);

    protected final StarLightInterface lightEngine;
    protected final LongOpenHashSet lightingEnabledChunks = new LongOpenHashSet();
    protected final Long2ObjectOpenHashMap<SWMRNibbleArray[]> blockLightMap = new Long2ObjectOpenHashMap<>();
    protected final Long2ObjectOpenHashMap<SWMRNibbleArray[]> skyLightMap = new Long2ObjectOpenHashMap<>();
    private final Long2ObjectLinkedOpenHashMap<SWMRNibbleArray[]> pendingBlockLightMap = new Long2ObjectLinkedOpenHashMap<>();
    private final Long2ObjectLinkedOpenHashMap<SWMRNibbleArray[]> pendingSkyLightMap = new Long2ObjectLinkedOpenHashMap<>();
    private final StampedLock clientLightMapLock = new StampedLock();

    public BaseLevelLightEngineVanillaInterface(LightChunkGetter chunkSource, boolean hasBlockLight, boolean hasSkyLight) {
        super(chunkSource, false, false);

        // avoid ClassCastException in cases where custom LightChunkGetters do not return a Level from getLevel()
        if (chunkSource.getLevel() instanceof Level) {
            this.lightEngine = new StarLightInterface(chunkSource, hasSkyLight, hasBlockLight, this);
        } else {
            this.lightEngine = new StarLightInterface(null, hasSkyLight, hasBlockLight, this);
        }
    }

    @Override
    public void checkBlock(BlockPos pos) {
        CommonLightEngineUtils.checkBlock(this, pos);
    }

    @Override
    public boolean hasLightWork() {
        return CommonLightEngineUtils.hasLightWork(this);
    }

    @Override
    public int runLightUpdates() {
        return CommonLightEngineUtils.runLightUpdates(this);
    }

    @Override
    public void updateSectionStatus(SectionPos pos, boolean sectionEmpty) {
        CommonLightEngineUtils.updateSectionStatus(this, pos, sectionEmpty);
    }

    @Override
    public void setLightEnabled(ChunkPos pos, boolean enable) {
        final long stamp = this.clientLightMapLock.writeLock();
        try {
            CommonLightEngineUtils.setLightEnabled(this, pos, enable);
        } finally {
            this.clientLightMapLock.unlockWrite(stamp);
        }
    }

    @Override
    public void propagateLightSources(ChunkPos pos) {
        CommonLightEngineUtils.propagateLightSources(this, pos);
    }

    @Override
    public LayerLightEventListener getLayerListener(LightLayer layer) {
        return CommonLightEngineUtils.getLayerListener(this, layer);
    }

    @Override
    public String getDebugData(LightLayer layer, SectionPos pos) {
        return CommonLightEngineUtils.getDebugData(this, layer, pos);
    }

    @Override
    public LayerLightSectionStorage.SectionType getDebugSectionType(LightLayer layer, SectionPos pos) {
        return CommonLightEngineUtils.getDebugSectionType(this, layer, pos);
    }

    @Override
    public void queueSectionData(LightLayer layer, SectionPos pos, @Nullable DataLayer data) {
        CommonLightEngineUtils.queueSectionData(this, layer, pos, data);
    }

    @Override
    public void retainData(ChunkPos pos, boolean retain) {
        CommonLightEngineUtils.retainData(this, pos, retain);
    }

    @Override
    public int getRawBrightness(BlockPos pos, int skyDampen) {
        return CommonLightEngineUtils.getRawBrightness(this, pos, skyDampen);
    }

    @Override
    public boolean lightOnInColumn(long sectionZeroNode) {
        final long key = CoordinateUtils.getChunkKey(SectionPos.x(sectionZeroNode), SectionPos.z(sectionZeroNode));
        long stamp = this.clientLightMapLock.tryOptimisticRead();
        if (stamp != 0L) {
            try {
                final boolean result = this.lightOnInColumnUnlocked(key);
                if (this.clientLightMapLock.validate(stamp)) {
                    return result;
                }
            } catch (Throwable ignored) {
                // Concurrent rehash during optimistic read; fall back to read lock.
            }
        }
        stamp = this.clientLightMapLock.readLock();
        try {
            return this.lightOnInColumnUnlocked(key);
        } finally {
            this.clientLightMapLock.unlockRead(stamp);
        }
    }

    private boolean lightOnInColumnUnlocked(final long key) {
        return this.lightingEnabledChunks.contains(key) ||
                (!this.lightEngine.hasBlockLight() || this.blockLightMap.get(key) != null) &&
                        (!this.lightEngine.hasSkyLight() || this.skyLightMap.get(key) != null);
    }

    @Override
    public int getLightSectionCount() {
        return super.getLightSectionCount(); // use vanilla impl
    }

    @Override
    public int getMinLightSection() {
        return super.getMinLightSection(); // use vanilla impl
    }

    @Override
    public int getMaxLightSection() {
        return super.getMaxLightSection(); // use vanilla impl
    }

    @Override
    public void updateSectionStatus(BlockPos pos, boolean sectionEmpty) {
        super.updateSectionStatus(pos, sectionEmpty); // use vanilla impl
    }

    @Override
    public StarLightInterface scalablelux$getLightEngine() {
        return this.lightEngine;
    }

    @Override
    public LongOpenHashSet scalablelux$getLightingEnabledChunks() {
        return this.lightingEnabledChunks;
    }

    @Override
    public Long2ObjectOpenHashMap<SWMRNibbleArray[]> scalablelux$getBlockLightMap() {
        return this.blockLightMap;
    }

    @Override
    public Long2ObjectOpenHashMap<SWMRNibbleArray[]> scalablelux$getSkyLightMap() {
        return this.skyLightMap;
    }

    @Override
    public void scalablelux$clientUpdateLight(final LightLayer lightType, final SectionPos pos,
                                              final DataLayer nibble, final boolean trustEdges) {
        final Level world = this.lightEngine.getWorld();
        if (world == null) {
            return;
        }
        final int minLightSection = WorldUtil.getMinLightSection(world);
        final int maxLightSection = WorldUtil.getMaxLightSection(world);
        final int sectionY = pos.getY();
        if (sectionY < minLightSection || sectionY > maxLightSection) {
            return;
        }
        final int totalLightSections = WorldUtil.getTotalLightSections(world);
        final int sectionIdx = sectionY - minLightSection;
        final long key = CoordinateUtils.getChunkKey(pos);
        final ChunkAccess chunk = this.scalablelux$getLightEngine().getAnyChunkNow(pos.getX(), pos.getZ());
        final SWMRNibbleArray converted = SWMRNibbleArray.fromVanilla(nibble);
        boolean notify = false;

        final long stamp = this.clientLightMapLock.writeLock();
        try {
            switch (lightType) {
                case BLOCK: {
                    if (chunk != null) {
                        final SWMRNibbleArray[] existing = resolveOrCreateChunkNibbles(
                                this.blockLightMap,
                                this.pendingBlockLightMap,
                                key,
                                ((ExtendedChunk) chunk).scalablelux$getBlockNibbles(),
                                totalLightSections
                        );
                        NIBBLE_ARRAY_HANDLE.setRelease(existing, sectionIdx, converted);
                        ((ExtendedChunk) chunk).scalablelux$setBlockNibbles(existing);
                        notify = true;
                    } else {
                        final SWMRNibbleArray[] pending = getOrCreatePendingNibbles(this.pendingBlockLightMap, key, totalLightSections);
                        NIBBLE_ARRAY_HANDLE.setRelease(pending, sectionIdx, converted);
                    }
                    break;
                }
                case SKY: {
                    if (chunk != null) {
                        final SWMRNibbleArray[] existing = resolveOrCreateChunkNibbles(
                                this.skyLightMap,
                                this.pendingSkyLightMap,
                                key,
                                ((ExtendedChunk) chunk).scalablelux$getSkyNibbles(),
                                totalLightSections
                        );
                        NIBBLE_ARRAY_HANDLE.setRelease(existing, sectionIdx, converted);
                        ((ExtendedChunk) chunk).scalablelux$setSkyNibbles(existing);
                        notify = true;
                    } else {
                        final SWMRNibbleArray[] pending = getOrCreatePendingNibbles(this.pendingSkyLightMap, key, totalLightSections);
                        NIBBLE_ARRAY_HANDLE.setRelease(pending, sectionIdx, converted);
                    }
                    break;
                }
            }
        } finally {
            this.clientLightMapLock.unlockWrite(stamp);
        }

        if (notify) {
            this.lightEngine.getLightAccess().onLightUpdate(lightType, pos);
        }
    }

    public static SWMRNibbleArray[] resolveOrCreateChunkNibbles(
            final Long2ObjectOpenHashMap<SWMRNibbleArray[]> map,
            final Long2ObjectLinkedOpenHashMap<SWMRNibbleArray[]> pendingMap,
            final long key,
            final SWMRNibbleArray[] existingOnChunk,
            final int totalLightSections
    ) {
        SWMRNibbleArray[] existing = map.get(key);
        if (existing == null) {
            existing = pendingMap.remove(key);
            if (existing == null) {
                if (existingOnChunk != null && existingOnChunk.length == totalLightSections) {
                    existing = existingOnChunk;
                } else {
                    existing = new SWMRNibbleArray[totalLightSections];
                    for (int i = 0; i < totalLightSections; i++) {
                        existing[i] = new SWMRNibbleArray(null, true);
                    }
                }
            }
            map.put(key, existing);
        }
        return existing;
    }

    public static SWMRNibbleArray[] getOrCreatePendingNibbles(final Long2ObjectLinkedOpenHashMap<SWMRNibbleArray[]> pending,
                                                              final long key, final int totalLightSections) {
        SWMRNibbleArray[] nibbles = pending.getAndMoveToLast(key);
        if (nibbles != null) {
            return nibbles;
        }
        if (pending.size() >= PENDING_LIGHT_MAX_CHUNKS) {
            pending.removeFirst();
        }
        nibbles = new SWMRNibbleArray[totalLightSections];
        for (int i = 0; i < totalLightSections; i++) {
            nibbles[i] = new SWMRNibbleArray(null, true);
        }
        pending.put(key, nibbles);
        return nibbles;
    }

    public static int pendingLightMaxChunks() {
        return PENDING_LIGHT_MAX_CHUNKS;
    }

    public int scalablelux$getPendingLightChunkCount() {
        final long stamp = this.clientLightMapLock.readLock();
        try {
            return this.pendingBlockLightMap.size() + this.pendingSkyLightMap.size();
        } finally {
            this.clientLightMapLock.unlockRead(stamp);
        }
    }

    @Override
    public void scalablelux$clientRemoveLightData(final ChunkPos chunkPos) {
        final long key = CoordinateUtils.getChunkKey(chunkPos);
        final long stamp = this.clientLightMapLock.writeLock();
        try {
            this.blockLightMap.remove(key);
            this.skyLightMap.remove(key);
            this.pendingBlockLightMap.remove(key);
            this.pendingSkyLightMap.remove(key);
            this.lightingEnabledChunks.remove(chunkPos.pack());
        } finally {
            this.clientLightMapLock.unlockWrite(stamp);
        }
        this.lightEngine.clearChunkTasks(chunkPos);
    }

    @Override
    public void scalablelux$clientChunkLoad(final ChunkPos pos, final LevelChunk chunk) {
        final long key = CoordinateUtils.getChunkKey(pos);
        final SWMRNibbleArray[] blockNibbles;
        final SWMRNibbleArray[] skyNibbles;
        final long stamp = this.clientLightMapLock.writeLock();
        try {
            SWMRNibbleArray[] b = this.blockLightMap.get(key);
            if (b == null) {
                b = this.pendingBlockLightMap.remove(key);
                if (b == null) {
                    b = ((ExtendedChunk) chunk).scalablelux$getBlockNibbles();
                }
                if (b != null) {
                    this.blockLightMap.put(key, b);
                }
            }
            blockNibbles = b;

            SWMRNibbleArray[] s = this.skyLightMap.get(key);
            if (s == null) {
                s = this.pendingSkyLightMap.remove(key);
                if (s == null) {
                    s = ((ExtendedChunk) chunk).scalablelux$getSkyNibbles();
                }
                if (s != null) {
                    this.skyLightMap.put(key, s);
                }
            }
            skyNibbles = s;
        } finally {
            this.clientLightMapLock.unlockWrite(stamp);
        }
        if (blockNibbles != null) {
            ((ExtendedChunk) chunk).scalablelux$setBlockNibbles(blockNibbles);
        }
        if (skyNibbles != null) {
            ((ExtendedChunk) chunk).scalablelux$setSkyNibbles(skyNibbles);
        }
    }
}
