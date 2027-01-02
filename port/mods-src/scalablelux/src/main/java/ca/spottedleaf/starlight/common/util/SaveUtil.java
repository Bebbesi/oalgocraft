package ca.spottedleaf.starlight.common.util;

import ca.spottedleaf.starlight.common.chunk.ExtendedChunk;
import ca.spottedleaf.starlight.common.integration.v0.ChunkSystemHooks;
import ca.spottedleaf.starlight.common.light.SWMRNibbleArray;
import ca.spottedleaf.starlight.common.world.ExtendedSerializableChunkData;
import com.mojang.logging.LogUtils;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.chunk.ChunkAccess;
import net.minecraft.world.level.chunk.DataLayer;
import net.minecraft.world.level.chunk.status.ChunkStatus;
import net.minecraft.world.level.chunk.storage.SerializableChunkData;
import org.slf4j.Logger;

import java.util.List;
import java.util.ListIterator;

public final class SaveUtil {

    private static final Logger LOGGER = LogUtils.getLogger();

    public static void prepareSaveVanillaLightHook(final ServerLevel serverLevel, final ChunkAccess chunk, final SerializableChunkData data) {
        boolean lightCorrect = data.lightCorrect();
        ((ExtendedSerializableChunkData) (Object) data).scalablelux$setLightCorrect(false);
        try {
            prepareSaveVanillaLightHookReal(serverLevel, chunk, data);
            ((ExtendedSerializableChunkData) (Object) data).scalablelux$setLightCorrect(lightCorrect);
        } catch (final Throwable ex) {
            // failing to inject is not fatal so we catch anything here. if it fails, it will have correctly set lit to false
            // for Vanilla to relight on load and it will not set our lit tag so we will relight on load
            if (ex instanceof VirtualMachineError err) {
                throw err;
            }
            LOGGER.warn("Failed to inject light data into save data for chunk " + chunk.getPos() + ", chunk light will be recalculated on its next load", ex);
        }
    }

    private static void prepareSaveVanillaLightHookReal(final ServerLevel serverLevel, final ChunkAccess chunk, final SerializableChunkData data) {
        boolean avoidLightCopy = ChunkSystemHooks.avoidLightCopy();

        final SWMRNibbleArray[] blockNibbles = ((ExtendedChunk) chunk).scalablelux$getBlockNibbles();
        final SWMRNibbleArray[] skyNibbles = ((ExtendedChunk) chunk).scalablelux$getSkyNibbles();
        if (blockNibbles == null || skyNibbles == null) {
            throw new IllegalStateException("Chunk missing Starlight nibble arrays");
        }

        // replace existing lighting data
        SWMRNibbleArray.SaveState[] blockNibbleSaveStates = new SWMRNibbleArray.SaveState[blockNibbles.length];
        SWMRNibbleArray.SaveState[] skyNibbleSaveStates = new SWMRNibbleArray.SaveState[skyNibbles.length];
        for (int i = 0, nibblesLength = blockNibbles.length; i < nibblesLength; i++) {
            blockNibbleSaveStates[i] = blockNibbles[i] != null ? blockNibbles[i].getSaveState(!avoidLightCopy) : null;
        }
        for (int i = 0, nibblesLength = skyNibbles.length; i < nibblesLength; i++) {
            skyNibbleSaveStates[i] = skyNibbles[i] != null ? skyNibbles[i].getSaveState(!avoidLightCopy) : null;
        }

        final int minLightSection = WorldUtil.getMinLightSection(serverLevel);
        final int totalLightSections = WorldUtil.getTotalLightSections(serverLevel);
        injectLightSections(minLightSection, totalLightSections, blockNibbleSaveStates, skyNibbleSaveStates, data.sectionData());
    }

    public static void injectLightSections(
            final int minLightSection,
            final int totalLightSections,
            final SWMRNibbleArray.SaveState[] blockNibbleSaveStates,
            final SWMRNibbleArray.SaveState[] skyNibbleSaveStates,
            final List<SerializableChunkData.SectionData> sectionDataList
    ) {
        final boolean[] present = new boolean[totalLightSections];
        ListIterator<SerializableChunkData.SectionData> iterator = sectionDataList.listIterator();
        while (iterator.hasNext()) {
            SerializableChunkData.SectionData sectionData = iterator.next();
            int index = sectionData.y() - minLightSection;
            if (index >= 0 && index < totalLightSections) {
                present[index] = true;
            }
            byte[] blockRaw = (index >= 0 && index < blockNibbleSaveStates.length && blockNibbleSaveStates[index] != null) ? blockNibbleSaveStates[index].data : null;
            byte[] skyRaw = (index >= 0 && index < skyNibbleSaveStates.length && skyNibbleSaveStates[index] != null) ? skyNibbleSaveStates[index].data : null;
            iterator.set(new SerializableChunkData.SectionData(sectionData.y(), sectionData.chunkSection(), blockRaw != null ? new DataLayer(blockRaw) : null, skyRaw != null ? new DataLayer(skyRaw) : null));
        }

        // MC 26.4 SerializableChunkData.copyOf omits padding sections (minLightSection / maxLightSection)
        // when vanilla light reads are stubbed out; synthesize any missing sections that carry light data
        // in ascending Y order so boundary block/sky light is never dropped on save.
        for (int index = 0; index < totalLightSections; index++) {
            if (present[index]) {
                continue;
            }
            byte[] blockRaw = (index < blockNibbleSaveStates.length && blockNibbleSaveStates[index] != null) ? blockNibbleSaveStates[index].data : null;
            byte[] skyRaw = (index < skyNibbleSaveStates.length && skyNibbleSaveStates[index] != null) ? skyNibbleSaveStates[index].data : null;
            if (blockRaw == null && skyRaw == null) {
                continue;
            }
            final int sectionY = minLightSection + index;
            final SerializableChunkData.SectionData extra = new SerializableChunkData.SectionData(
                    sectionY,
                    null,
                    blockRaw != null ? new DataLayer(blockRaw) : null,
                    skyRaw != null ? new DataLayer(skyRaw) : null
            );
            final int size = sectionDataList.size();
            if (size == 0 || sectionY > sectionDataList.get(size - 1).y()) {
                sectionDataList.add(extra);
            } else {
                int insertAt = 0;
                while (insertAt < size && sectionDataList.get(insertAt).y() < sectionY) {
                    insertAt++;
                }
                sectionDataList.add(insertAt, extra);
            }
        }
    }

    public static void loadVanillaLightHook(final Level world, final SerializableChunkData data, final ChunkAccess into) {
        try {
            loadVanillaLightHookReal(world, data, into);
        } catch (final Throwable ex) {
            // failing to inject is not fatal so we catch anything here. if it fails, then we simply relight. Not a problem, we get correct
            // lighting in both cases.
            if (ex instanceof VirtualMachineError err) {
                throw err;
            }
            LOGGER.warn("Failed to load light for chunk " + data.chunkPos() + ", light will be recalculated", ex);
        }
    }

    private static void loadVanillaLightHookReal(final Level world, final SerializableChunkData data, final ChunkAccess into) {
        if (into == null) {
            return;
        }
        final int minSection = WorldUtil.getMinLightSection(world);
        final int maxSection = WorldUtil.getMaxLightSection(world);

        ChunkStatus status = data.chunkStatus();
        boolean lit = into.isLightCorrect() && status.isOrAfter(ChunkStatus.LIGHT);

        into.setLightCorrect(false); // mark as unlit in case we fail parsing

        final int totalLightSections = WorldUtil.getTotalLightSections(world);
        SWMRNibbleArray[] blockNibbles = new SWMRNibbleArray[totalLightSections];
        SWMRNibbleArray[] skyNibbles = new SWMRNibbleArray[totalLightSections];

        if (lit) {
            List<SerializableChunkData.SectionData> sectionData = data.sectionData();
            for (int i = 0, sectionDataSize = sectionData.size(); i < sectionDataSize; i++) {
                SerializableChunkData.SectionData section = sectionData.get(i);
                int y = section.y();
                if (y < minSection || y > maxSection) {
                    continue;
                }

                if (section.blockLight() != null) {
                    // this is where our diff is
                    blockNibbles[y - minSection] = SWMRNibbleArray.fromVanilla(section.blockLight()); // clone for data safety
                }

                if (section.skyLight() != null) {
                    skyNibbles[y - minSection] = SWMRNibbleArray.fromVanilla(section.skyLight()); // clone for data safety
                }
            }
        }

        for (int i = 0; i < totalLightSections; i++) {
            if (blockNibbles[i] == null) {
                blockNibbles[i] = new SWMRNibbleArray(null, true);
            }
            if (skyNibbles[i] == null) {
                skyNibbles[i] = new SWMRNibbleArray(null, true);
            }
        }

        if (lit) {
            // workaround vanilla quirk: skylight in sections below sections with initialized skylight is zero
            boolean fillWithZero = false;
            for (int i = skyNibbles.length - 1; i >= 0; i--) {
                if (!skyNibbles[i].isNullNibbleVisible()) {
                    fillWithZero = true;
                    continue;
                }
                if (fillWithZero) {
                    skyNibbles[i].setNonNull();
                    skyNibbles[i].updateVisible();
                }
            }
        }

        ((ExtendedChunk)into).scalablelux$setBlockNibbles(blockNibbles);
        ((ExtendedChunk)into).scalablelux$setSkyNibbles(skyNibbles);

        into.setLightCorrect(lit); // now we set lit here, only after we've correctly parsed data
    }

    private SaveUtil() {}
}
