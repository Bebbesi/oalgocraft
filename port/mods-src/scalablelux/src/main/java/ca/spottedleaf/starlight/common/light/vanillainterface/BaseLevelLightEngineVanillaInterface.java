package ca.spottedleaf.starlight.common.light.vanillainterface;

import ca.spottedleaf.starlight.common.chunk.ExtendedChunk;
import ca.spottedleaf.starlight.common.light.ClientStarLightLightingProvider;
import ca.spottedleaf.starlight.common.light.SWMRNibbleArray;
import ca.spottedleaf.starlight.common.light.StarLightEngine;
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

public class BaseLevelLightEngineVanillaInterface extends LevelLightEngine implements StarLightLightingProvider, ClientStarLightLightingProvider {

    private static final int PENDING_LIGHT_MAX_CHUNKS = 256;

    protected final StarLightInterface lightEngine;
    protected final LongOpenHashSet lightingEnabledChunks = new LongOpenHashSet();
    protected final Long2ObjectOpenHashMap<SWMRNibbleArray[]> blockLightMap = new Long2ObjectOpenHashMap<>();
    protected final Long2ObjectOpenHashMap<SWMRNibbleArray[]> skyLightMap = new Long2ObjectOpenHashMap<>();
    private final Long2ObjectLinkedOpenHashMap<SWMRNibbleArray[]> pendingBlockLightMap = new Long2ObjectLinkedOpenHashMap<>();
    private final Long2ObjectLinkedOpenHashMap<SWMRNibbleArray[]> pendingSkyLightMap = new Long2ObjectLinkedOpenHashMap<>();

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
        CommonLightEngineUtils.setLightEnabled(this, pos, enable);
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
        return CommonLightEngineUtils.lightOnInColumn(this, sectionZeroNode);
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
        final long key = CoordinateUtils.getChunkKey(pos);
        final ChunkAccess chunk = this.scalablelux$getLightEngine().getAnyChunkNow(pos.getX(), pos.getZ());
        switch (lightType) {
            case BLOCK: {
                final SWMRNibbleArray[] blockNibbles;
                if (chunk != null) {
                    SWMRNibbleArray[] existing = this.blockLightMap.get(key);
                    if (existing == null) {
                        existing = this.pendingBlockLightMap.remove(key);
                        if (existing == null) {
                            existing = StarLightEngine.getFilledEmptyLight(world);
                        }
                        this.blockLightMap.put(key, existing);
                    }
                    blockNibbles = existing;
                    blockNibbles[sectionY - minLightSection] = SWMRNibbleArray.fromVanilla(nibble);
                    ((ExtendedChunk)chunk).scalablelux$setBlockNibbles(blockNibbles);
                    this.lightEngine.getLightAccess().onLightUpdate(LightLayer.BLOCK, pos);
                } else {
                    blockNibbles = getOrCreatePendingNibbles(this.pendingBlockLightMap, key, WorldUtil.getTotalLightSections(world));
                    blockNibbles[sectionY - minLightSection] = SWMRNibbleArray.fromVanilla(nibble);
                }
                break;
            }
            case SKY: {
                final SWMRNibbleArray[] skyNibbles;
                if (chunk != null) {
                    SWMRNibbleArray[] existing = this.skyLightMap.get(key);
                    if (existing == null) {
                        existing = this.pendingSkyLightMap.remove(key);
                        if (existing == null) {
                            existing = StarLightEngine.getFilledEmptyLight(world);
                        }
                        this.skyLightMap.put(key, existing);
                    }
                    skyNibbles = existing;
                    skyNibbles[sectionY - minLightSection] = SWMRNibbleArray.fromVanilla(nibble);
                    ((ExtendedChunk)chunk).scalablelux$setSkyNibbles(skyNibbles);
                    this.lightEngine.getLightAccess().onLightUpdate(LightLayer.SKY, pos);
                } else {
                    skyNibbles = getOrCreatePendingNibbles(this.pendingSkyLightMap, key, WorldUtil.getTotalLightSections(world));
                    skyNibbles[sectionY - minLightSection] = SWMRNibbleArray.fromVanilla(nibble);
                }
                break;
            }
        }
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
        return this.pendingBlockLightMap.size() + this.pendingSkyLightMap.size();
    }

    @Override
    public void scalablelux$clientRemoveLightData(final ChunkPos chunkPos) {
        final long key = CoordinateUtils.getChunkKey(chunkPos);
        this.blockLightMap.remove(key);
        this.skyLightMap.remove(key);
        this.pendingBlockLightMap.remove(key);
        this.pendingSkyLightMap.remove(key);
        this.lightingEnabledChunks.remove(chunkPos.pack());
        this.lightEngine.clearChunkTasks(chunkPos);
    }

    @Override
    public void scalablelux$clientChunkLoad(final ChunkPos pos, final LevelChunk chunk) {
        final long key = CoordinateUtils.getChunkKey(pos);
        SWMRNibbleArray[] blockNibbles = this.blockLightMap.get(key);
        if (blockNibbles == null) {
            blockNibbles = this.pendingBlockLightMap.remove(key);
            if (blockNibbles != null) {
                this.blockLightMap.put(key, blockNibbles);
            }
        }
        SWMRNibbleArray[] skyNibbles = this.skyLightMap.get(key);
        if (skyNibbles == null) {
            skyNibbles = this.pendingSkyLightMap.remove(key);
            if (skyNibbles != null) {
                this.skyLightMap.put(key, skyNibbles);
            }
        }
        if (blockNibbles != null) {
            ((ExtendedChunk)chunk).scalablelux$setBlockNibbles(blockNibbles);
        }
        if (skyNibbles != null) {
            ((ExtendedChunk)chunk).scalablelux$setSkyNibbles(skyNibbles);
        }
    }
}
