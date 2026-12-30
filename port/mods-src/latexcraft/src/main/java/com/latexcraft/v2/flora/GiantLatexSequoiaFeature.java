package com.latexcraft.v2.flora;

import com.mojang.serialization.Codec;
import com.mojang.serialization.MapCodec;
import com.mojang.serialization.codecs.RecordCodecBuilder;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.util.RandomSource;
import net.minecraft.world.level.WorldGenLevel;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.chunk.ChunkGenerator;
import net.minecraft.world.level.levelgen.feature.Feature;

/**
 * Hero MC 26.4 procedural worldgen feature for the monumental **Giant Chrome-Latex Sequoia**
 * ({@code latexcraft:giant_latex_sequoia}):
 * <ul>
 *   <li>Zero-GC {@link BlockPos.MutableBlockPos} reuse across all trunk, buttress root, bough,
 *       canopy cushion, and tendril placement loops (zero inner-loop {@code BlockPos} allocations).</li>
 *   <li>Towering 2×2 {@code chrome_latex_log} redwood column (18–28 blocks tall) with verified
 *       4-corner ground support and 4–6 flared buttress root arches grounded cleanly onto slopes.</li>
 *   <li>4 phyllotaxis multi-tiered boughs + non-persistent ({@code PERSISTENT=false}) canopies
 *       within L1 distance {@code <= 6} of logs and strictly fenced inside {@code <= 7} blocks of
 *       origin for zero far-chunk warnings and natural survival leaf decay.</li>
 * </ul>
 */
public record GiantLatexSequoiaFeature(
        int minHeight,
        int maxHeight,
        int canopyTiers,
        float tendrilChance,
        float resinNodeChance
) implements Feature {

    private static final int[][] CARDINAL_BUTTRESSES = {
            {-1, 0, -1, 0},  // west from (0,0)
            {2, 0, 1, 0},    // east from (1,0)
            {0, -1, 0, -1},  // north from (0,0)
            {1, 2, 0, 1},    // south from (1,1)
            {-1, 1, -1, 0},  // second west spur
            {2, 1, 1, 0}     // second east spur
    };

    private static final int[][] ROOT_ALCOVES = {{-1, -1}, {2, -1}, {-1, 2}, {2, 2}};

    public static final MapCodec<GiantLatexSequoiaFeature> CODEC = RecordCodecBuilder.mapCodec(inst -> inst.group(
            Codec.intRange(12, 36).optionalFieldOf("min_height", 18).forGetter(GiantLatexSequoiaFeature::minHeight),
            Codec.intRange(14, 42).optionalFieldOf("max_height", 28).forGetter(GiantLatexSequoiaFeature::maxHeight),
            Codec.intRange(2, 6).optionalFieldOf("canopy_tiers", 4).forGetter(GiantLatexSequoiaFeature::canopyTiers),
            Codec.floatRange(0.0F, 1.0F).optionalFieldOf("tendril_chance", 0.34F).forGetter(GiantLatexSequoiaFeature::tendrilChance),
            Codec.floatRange(0.0F, 1.0F).optionalFieldOf("resin_node_chance", 0.26F).forGetter(GiantLatexSequoiaFeature::resinNodeChance)
    ).apply(inst, GiantLatexSequoiaFeature::new));

    @Override
    public MapCodec<? extends Feature> codec() {
        return CODEC;
    }

    @Override
    public boolean place(WorldGenLevel level, ChunkGenerator generator, RandomSource random, BlockPos origin) {
        final int ox = origin.getX();
        final int oy = origin.getY();
        final int oz = origin.getZ();
        final BlockPos.MutableBlockPos cursor = new BlockPos.MutableBlockPos();
        final BlockPos.MutableBlockPos probe = new BlockPos.MutableBlockPos();

        cursor.set(ox, oy - 1, oz);
        if (!LatexFloraSoils.isValidPlantingSoil(level.getBlockState(cursor))) {
            return false;
        }
        int lo = Math.min(minHeight, maxHeight);
        int hi = Math.max(minHeight, maxHeight);
        int height = lo + random.nextInt(Math.max(1, hi - lo + 1));

        cursor.set(ox, oy + height + 4, oz);
        if (level.isOutsideBuildHeight(cursor)) {
            return false;
        }

        // Anti-floating core check: all 4 corners of the 2x2 trunk must reach solid terrain within 5 blocks
        for (int cx = 0; cx <= 1; cx++) {
            for (int cz = 0; cz <= 1; cz++) {
                if (LatexFloraTreeMath.findSolidGroundDepth(level, cursor, ox + cx, oy - 1, oz + cz, 6) < 0) {
                    return false;
                }
            }
        }

        // Verify clear 2x2 vertical shaft above ground so sequoias never clip through solid roofs
        int checkTop = Math.min(height, 14);
        for (int y = 2; y <= checkTop; y++) {
            int py = oy + y;
            for (int cx = 0; cx <= 1; cx++) {
                for (int cz = 0; cz <= 1; cz++) {
                    cursor.set(ox + cx, py, oz + cz);
                    if (!LatexFloraTreeMath.isReplaceableForTree(level.getBlockState(cursor))) {
                        return false;
                    }
                }
            }
        }

        BlockState chromeLog = ModFloraV2.CHROME_LATEX_LOG.get().defaultBlockState();
        BlockState chromeLeaves = ModFloraV2.CHROME_LATEX_LEAVES.get().defaultBlockState();
        BlockState resinNode = ModFloraV2.CRIMSON_RESIN_LOG.get().defaultBlockState();

        // 1. Anchor all 4 corners of the 2x2 core footprint solidly into terrain (zero floating base)
        for (int cx = 0; cx <= 1; cx++) {
            for (int cz = 0; cz <= 1; cz++) {
                LatexFloraTreeMath.groundRootColumn(level, cursor, ox, oz, ox + cx, oy - 1, oz + cz, chromeLog, 6);
            }
        }

        // 2. Sculpt towering 2x2 chrome-latex redwood trunk (uppermost 2 blocks taper to a 1-block spire)
        for (int y = 0; y < height; y++) {
            int py = oy + y;
            int maxC = (y >= height - 2) ? 0 : 1;
            for (int cx = 0; cx <= maxC; cx++) {
                for (int cz = 0; cz <= maxC; cz++) {
                    boolean embedResin = y >= 5 && y < height - 4
                            && (y % 5 == 0) && random.nextFloat() < resinNodeChance * 0.48F;
                    LatexFloraTreeMath.placeLog(level, cursor, ox, oz, ox + cx, py, oz + cz,
                            embedResin ? resinNode : chromeLog, Direction.Axis.Y);
                }
            }
        }

        // 3. Dramatic flared buttress roots radiating outward & strictly grounded onto steep slopes
        for (int i = 0; i < CARDINAL_BUTTRESSES.length; i++) {
            if (i >= 4 && random.nextFloat() > 0.58F) {
                continue;
            }
            int sx = CARDINAL_BUTTRESSES[i][0];
            int sz = CARDINAL_BUTTRESSES[i][1];
            int stepX = CARDINAL_BUTTRESSES[i][2];
            int stepZ = CARDINAL_BUTTRESSES[i][3];
            int peak = 3 + random.nextInt(3); // 3..5 blocks tall against trunk
            int reach = 2 + random.nextInt(2); // 2..3 blocks outward (max offset = 4 <= 7)

            for (int step = 0; step < reach; step++) {
                int bx = ox + sx + stepX * step;
                int bz = oz + sz + stepZ * step;
                if (!LatexFloraTreeMath.groundRootColumn(level, cursor, ox, oz, bx, oy - 1, bz,
                        chromeLog, LatexFloraTreeMath.MAX_ROOT_GROUND_DEPTH)) {
                    break;
                }
                int colH = LatexFloraTreeMath.computeButtressHeight(peak, step + 1, reach);
                for (int y = 0; y <= colH; y++) {
                    BlockState rootState = (y == colH && step == 0 && random.nextFloat() < resinNodeChance)
                            ? resinNode : chromeLog;
                    Direction.Axis axis = (y == colH && step > 0)
                            ? (stepX != 0 ? Direction.Axis.X : Direction.Axis.Z)
                            : Direction.Axis.Y;
                    LatexFloraTreeMath.placeLog(level, cursor, ox, oz, bx, oy + y, bz, rootState, axis);
                }
            }
        }

        // 4. Tuck glowing resin bushes or rose crystal spires inside sheltered root alcoves
        for (int[] alc : ROOT_ALCOVES) {
            if (random.nextFloat() < resinNodeChance * 0.95F) {
                int ax = ox + alc[0];
                int az = oz + alc[1];
                if (LatexFloraTreeMath.isWithinSafeReach(ox, oz, ax, az)) {
                    cursor.set(ax, oy, az);
                    probe.set(ax, oy - 1, az);
                    if (!level.isOutsideBuildHeight(cursor)
                            && level.getBlockState(cursor).isAir()
                            && LatexFloraSoils.isValidPropSupport(level.getBlockState(probe), level, probe)) {
                        BlockState accent = random.nextFloat() < 0.65F
                                ? ModFloraV2.GLOWING_RESIN_BUSH.get().defaultBlockState()
                                : ModFloraV2.ROSE_CRYSTAL_SPIRE.get().defaultBlockState();
                        level.setBlock(cursor, accent, Block.UPDATE_CLIENTS | Block.UPDATE_KNOWN_SHAPE);
                    }
                }
            }
        }

        // 5. Multi-tiered phyllotaxis structural boughs + layered sculpted canopy whorls (strictly <= 7 reach!)
        double basePhase = random.nextDouble() * Math.PI * 2.0;
        for (int tier = 0; tier < canopyTiers; tier++) {
            int tierY = oy + LatexFloraTreeMath.computeSequoiaTierY(tier, canopyTiers, height);
            int tierRadius = LatexFloraTreeMath.computeSequoiaTierRadius(tier, canopyTiers);
            int boughLen = LatexFloraTreeMath.computeSequoiaBoughLength(tier, canopyTiers);
            int boughs = (tier == canopyTiers - 1) ? 4 : 5;
            double tierPhase = basePhase + tier * LatexFloraTreeMath.GOLDEN_ANGLE_RAD;

            // Core whorl leaf cushion hugging the 2x2 trunk (radius <= 3 -> every leaf L1 <= 5 of trunk!)
            LatexFloraTreeMath.placeLeafCushion(
                    level, random, cursor, probe, ox, oz, ox, tierY, oz,
                    tierRadius, tierRadius, 2, chromeLeaves,
                    tendrilChance * 0.65F, 4
            );

            for (int b = 0; b < boughs; b++) {
                double angle = tierPhase + (b * Math.PI * 2.0 / boughs) + (random.nextDouble() - 0.5) * 0.30;
                int tipDx = LatexFloraTreeMath.computeBranchDx(angle, boughLen);
                int tipDz = LatexFloraTreeMath.computeBranchDz(angle, boughLen);
                int tipDy = (tier == 0) ? 0 : (random.nextBoolean() ? 1 : 0);
                Direction.Axis boughAxis = LatexFloraTreeMath.dominantAxis(tipDx, 0, tipDz);

                int steps = Math.max(1, Math.max(Math.abs(tipDx), Math.abs(tipDz)));
                int anchorX = ox + (tipDx >= 0 ? 1 : 0);
                int anchorZ = oz + (tipDz >= 0 ? 1 : 0);
                int tipX = anchorX;
                int tipY = tierY;
                int tipZ = anchorZ;

                for (int s = 1; s <= steps; s++) {
                    double frac = (double) s / steps;
                    tipX = anchorX + (int) Math.round(tipDx * frac);
                    tipZ = anchorZ + (int) Math.round(tipDz * frac);
                    tipY = tierY + (int) Math.round(tipDy * frac);
                    boolean isNode = (s == 1 && random.nextFloat() < resinNodeChance * 0.5F);
                    LatexFloraTreeMath.placeLog(level, cursor, ox, oz, tipX, tipY, tipZ,
                            isNode ? resinNode : chromeLog, boughAxis);
                }

                // Lush bough-tip leaf pad (r=2 -> max 1 + 4 + 2 = 7 reach; every leaf L1 <= 4 from tip log!)
                LatexFloraTreeMath.placeLeafCushion(
                        level, random, cursor, probe, ox, oz, tipX, tipY, tipZ,
                        2, 2, 2, chromeLeaves,
                        tendrilChance, 5
                );
            }
        }

        // 6. Cathedral spire crown cap above the summit (every leaf L1 <= 6 from top trunk log!)
        LatexFloraTreeMath.placeLeafCushion(level, random, cursor, probe, ox, oz, ox, oy + height - 1, oz, 3, 3, 2, chromeLeaves, tendrilChance * 0.4F, 3);
        LatexFloraTreeMath.placeLeafCushion(level, random, cursor, probe, ox, oz, ox, oy + height + 1, oz, 2, 2, 2, chromeLeaves, 0.0F, 0);
        LatexFloraTreeMath.placeLeaf(level, cursor, ox, oz, ox, oy + height + 3, oz, chromeLeaves, 4);

        return true;
    }
}
