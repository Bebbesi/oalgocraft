package com.latexcraft.v2.nature;

import java.util.concurrent.atomic.AtomicBoolean;
import java.util.function.Consumer;
import java.util.function.Predicate;
import net.minecraft.core.BlockPos;
import net.minecraft.server.level.ServerChunkCache;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.level.ChunkPos;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.chunk.LevelChunk;
import net.minecraft.world.level.chunk.LevelChunkSection;
import net.minecraft.world.level.material.FluidState;
import net.minecraft.world.level.material.Fluids;
import net.neoforged.bus.api.IEventBus;
import net.neoforged.neoforge.event.level.ChunkEvent;
import org.jetbrains.annotations.Nullable;

/**
 * Fast, palette-gated server-side {@link ChunkEvent.Load} migration handler that automatically
 * upgrades legacy dry ({@code waterlogged=false, latex_fluid=none}) underwater
 * {@link LatexFluidLoggable} flora/reef blocks in existing worlds into matching fluid-logged
 * states in place (zero neighbor cascade, zero forced neighbor chunk loads, zero work on sections
 * without dry {@link LatexFluidLoggable} blocks).
 */
public final class LatexFluidLogMigrationHandler {

    /** Vertical scan ceiling above {@code serverLevel.getSeaLevel()} (catches elevated basins/pools). */
    public static final int SEA_LEVEL_BUFFER = 8;

    private static final Predicate<BlockState> DRY_FLUID_LOGGABLE_PREDICATE =
            state -> state.getBlock() instanceof LatexFluidLoggable && !LatexFluidLoggable.isFluidLogged(state);

    private static final AtomicBoolean REGISTERED = new AtomicBoolean(false);

    private LatexFluidLogMigrationHandler() {}

    /** Idempotently attaches the server-side chunk-load migration listener to {@code gameBus}. */
    public static void registerEvents(IEventBus gameBus) {
        if (REGISTERED.compareAndSet(false, true)) {
            gameBus.addListener(LatexFluidLogMigrationHandler::onChunkLoad);
        }
    }

    /** Normalized source fluid kind detected on a neighboring block during chunk migration. */
    public enum DetectedFluid {
        NONE,
        WATER,
        BLACK_LATEX,
        WHITE_LATEX,
        LIQUID_GOO;

        /** Extracts the source fluid kind from a neighbor {@link BlockState}, ignoring flowing/empty fluids. */
        public static DetectedFluid fromBlockState(@Nullable BlockState state) {
            if (state == null || state.isAir()) {
                return NONE;
            }
            if (state.getBlock() instanceof LatexFluidLoggable) {
                if (state.getValue(LatexFluidLoggable.WATERLOGGED)) {
                    return WATER;
                }
                return fromSubmerged(state.getValue(LatexFluidLoggable.LATEX_FLUID));
            }
            FluidState fluidState = state.getFluidState();
            if (fluidState.isEmpty() || !fluidState.isSource()) {
                return NONE;
            }
            if (fluidState.isSourceOfType(Fluids.WATER)) {
                return WATER;
            }
            return fromSubmerged(SubmergedLatexFluid.fromFluid(fluidState.getType()));
        }

        private static DetectedFluid fromSubmerged(SubmergedLatexFluid fluid) {
            return switch (fluid) {
                case NONE -> NONE;
                case BLACK_LATEX -> BLACK_LATEX;
                case WHITE_LATEX -> WHITE_LATEX;
                case LIQUID_GOO -> LIQUID_GOO;
            };
        }
    }

    /**
     * Pure decision rule for existing-world underwater air-pocket healing:
     * <ol>
     *   <li>If the block directly above contains a source fluid, match that exact fluid.</li>
     *   <li>Otherwise, if at least 2 of the 4 horizontal neighbors contain the SAME source fluid,
     *       match that fluid (leaves floating surface lily pads and 1-side shoreline plants dry).</li>
     *   <li>Otherwise return {@link DetectedFluid#NONE}.</li>
     * </ol>
     */
    public static DetectedFluid resolveMigrationFluid(
            DetectedFluid above,
            DetectedFluid north,
            DetectedFluid south,
            DetectedFluid east,
            DetectedFluid west
    ) {
        if (above != null && above != DetectedFluid.NONE) {
            return above;
        }
        int black = 0;
        int white = 0;
        int goo = 0;
        int water = 0;
        for (int i = 0; i < 4; i++) {
            DetectedFluid dir = switch (i) {
                case 0 -> north;
                case 1 -> south;
                case 2 -> east;
                default -> west;
            };
            if (dir == null) {
                continue;
            }
            switch (dir) {
                case BLACK_LATEX -> black++;
                case WHITE_LATEX -> white++;
                case LIQUID_GOO -> goo++;
                case WATER -> water++;
                case NONE -> {}
            }
        }
        if (black >= 2) {
            return DetectedFluid.BLACK_LATEX;
        }
        if (white >= 2) {
            return DetectedFluid.WHITE_LATEX;
        }
        if (goo >= 2) {
            return DetectedFluid.LIQUID_GOO;
        }
        if (water >= 2) {
            return DetectedFluid.WATER;
        }
        return DetectedFluid.NONE;
    }

    /** Returns {@code state} updated with {@code detected}, or {@code state} unchanged if {@code NONE}. */
    public static BlockState applyDetectedFluid(BlockState state, DetectedFluid detected) {
        return switch (detected) {
            case NONE -> state;
            case WATER -> state
                    .setValue(LatexFluidLoggable.WATERLOGGED, true)
                    .setValue(LatexFluidLoggable.LATEX_FLUID, SubmergedLatexFluid.NONE);
            case BLACK_LATEX -> state
                    .setValue(LatexFluidLoggable.WATERLOGGED, false)
                    .setValue(LatexFluidLoggable.LATEX_FLUID, SubmergedLatexFluid.BLACK_LATEX);
            case WHITE_LATEX -> state
                    .setValue(LatexFluidLoggable.WATERLOGGED, false)
                    .setValue(LatexFluidLoggable.LATEX_FLUID, SubmergedLatexFluid.WHITE_LATEX);
            case LIQUID_GOO -> state
                    .setValue(LatexFluidLoggable.WATERLOGGED, false)
                    .setValue(LatexFluidLoggable.LATEX_FLUID, SubmergedLatexFluid.LIQUID_GOO);
        };
    }

    static void onChunkLoad(ChunkEvent.Load event) {
        if (!(event.getLevel() instanceof ServerLevel serverLevel)) {
            return;
        }
        LevelChunk chunk = event.getChunk();
        int maxScanY = serverLevel.getSeaLevel() + SEA_LEVEL_BUFFER;
        int upgraded = migrateChunk(serverLevel, chunk, maxScanY);
        if (upgraded > 0) {
            chunk.markUnsaved();
        }
    }

    @FunctionalInterface
    interface EdgeBlockLookup {
        @Nullable BlockState get(int secIdx, int dxChunk, int dzChunk, int lx, int ly, int lz);
    }

    /**
     * Scans eligible sections of {@code chunk} below {@code maxScanY} top-down and upgrades any
     * submerged dry {@link LatexFluidLoggable} block in place without neighbor cascades.
     *
     * @return number of upgraded blocks
     */
    static int migrateChunk(ServerLevel serverLevel, LevelChunk chunk, int maxScanY) {
        LevelChunkSection[] sections = chunk.getSections();
        if (sections.length == 0) {
            return 0;
        }

        ChunkPos chunkPos = chunk.getPos();
        int chunkMinX = chunkPos.getMinBlockX();
        int chunkMinZ = chunkPos.getMinBlockZ();
        int minSectionY = chunk.getSectionYFromSectionIndex(0);
        ServerChunkCache chunkSource = serverLevel.getChunkSource();

        // Lazily resolved already-loaded edge chunks (never forces synchronous chunk loading).
        final boolean[] queried = new boolean[4]; // 0=N, 1=S, 2=W, 3=E
        final LevelChunk[] neighbors = new LevelChunk[4];

        EdgeBlockLookup edgeLookup = (secIdx, dxChunk, dzChunk, lx, ly, lz) -> {
            int slot = dxChunk < 0 ? 2 : (dxChunk > 0 ? 3 : (dzChunk < 0 ? 0 : 1));
            if (!queried[slot]) {
                queried[slot] = true;
                neighbors[slot] = chunkSource.getChunkNow(chunkPos.x() + dxChunk, chunkPos.z() + dzChunk);
            }
            return getSectionBlockState(neighbors[slot], secIdx, lx, ly, lz);
        };

        return migrateSections(
                sections,
                minSectionY,
                maxScanY,
                chunkMinX,
                chunkMinZ,
                edgeLookup,
                chunkSource::blockChanged
        );
    }

    static int migrateSections(
            LevelChunkSection[] sections,
            int minSectionY,
            int maxScanY,
            int chunkMinX,
            int chunkMinZ,
            @Nullable EdgeBlockLookup edgeLookup,
            @Nullable Consumer<BlockPos> onBlockChanged
    ) {
        if (sections.length == 0) {
            return 0;
        }

        BlockPos.MutableBlockPos mutablePos = null;
        int upgradedCount = 0;

        // Top-down section & Y sweep ensures multi-block stacked underwater flora (e.g. 2-high
        // abyssal_sea_fan_tall or 3-high hydrothermal_vent_chimney) propagates fluid downward even
        // inside narrow 1x1 flooded cavities.
        for (int secIdx = sections.length - 1; secIdx >= 0; secIdx--) {
            int secMinY = (minSectionY + secIdx) << 4;
            if (secMinY > maxScanY) {
                continue;
            }
            LevelChunkSection section = sections[secIdx];
            if (section == null || section.hasOnlyAir() || !section.maybeHas(DRY_FLUID_LOGGABLE_PREDICATE)) {
                continue;
            }

            if (mutablePos == null) {
                mutablePos = new BlockPos.MutableBlockPos();
            }

            LevelChunkSection sectionAbove = (secIdx + 1 < sections.length) ? sections[secIdx + 1] : null;
            int maxLocalY = Math.min(15, maxScanY - secMinY);

            for (int ly = maxLocalY; ly >= 0; ly--) {
                for (int lz = 0; lz < 16; lz++) {
                    for (int lx = 0; lx < 16; lx++) {
                        BlockState state = section.getBlockState(lx, ly, lz);
                        if (!(state.getBlock() instanceof LatexFluidLoggable)
                                || LatexFluidLoggable.isFluidLogged(state)) {
                            continue;
                        }

                        // Above neighbor (always inside the same chunk)
                        BlockState aboveState;
                        if (ly < 15) {
                            aboveState = section.getBlockState(lx, ly + 1, lz);
                        } else if (sectionAbove != null && !sectionAbove.hasOnlyAir()) {
                            aboveState = sectionAbove.getBlockState(lx, 0, lz);
                        } else {
                            aboveState = null;
                        }
                        DetectedFluid above = DetectedFluid.fromBlockState(aboveState);

                        DetectedFluid detected;
                        if (above != DetectedFluid.NONE) {
                            detected = above;
                        } else {
                            BlockState northState = lz > 0
                                    ? section.getBlockState(lx, ly, lz - 1)
                                    : (edgeLookup != null ? edgeLookup.get(secIdx, 0, -1, lx, ly, 15) : null);
                            BlockState southState = lz < 15
                                    ? section.getBlockState(lx, ly, lz + 1)
                                    : (edgeLookup != null ? edgeLookup.get(secIdx, 0, 1, lx, ly, 0) : null);
                            BlockState westState = lx > 0
                                    ? section.getBlockState(lx - 1, ly, lz)
                                    : (edgeLookup != null ? edgeLookup.get(secIdx, -1, 0, 15, ly, lz) : null);
                            BlockState eastState = lx < 15
                                    ? section.getBlockState(lx + 1, ly, lz)
                                    : (edgeLookup != null ? edgeLookup.get(secIdx, 1, 0, 0, ly, lz) : null);

                            detected = resolveMigrationFluid(
                                    DetectedFluid.NONE,
                                    DetectedFluid.fromBlockState(northState),
                                    DetectedFluid.fromBlockState(southState),
                                    DetectedFluid.fromBlockState(eastState),
                                    DetectedFluid.fromBlockState(westState)
                            );
                        }

                        if (detected != DetectedFluid.NONE) {
                            BlockState upgraded = applyDetectedFluid(state, detected);
                            if (upgraded != state) {
                                section.setBlockState(lx, ly, lz, upgraded, false);
                                if (onBlockChanged != null) {
                                    mutablePos.set(chunkMinX + lx, secMinY + ly, chunkMinZ + lz);
                                    onBlockChanged.accept(mutablePos);
                                }
                                upgradedCount++;
                            }
                        }
                    }
                }
            }
        }
        return upgradedCount;
    }

    private static @Nullable BlockState getSectionBlockState(
            @Nullable LevelChunk neighborChunk,
            int secIdx,
            int lx,
            int ly,
            int lz
    ) {
        if (neighborChunk == null) {
            return null;
        }
        LevelChunkSection[] neighborSections = neighborChunk.getSections();
        if (secIdx < 0 || secIdx >= neighborSections.length) {
            return null;
        }
        LevelChunkSection sec = neighborSections[secIdx];
        if (sec == null || sec.hasOnlyAir()) {
            return null;
        }
        return sec.getBlockState(lx, ly, lz);
    }
}
