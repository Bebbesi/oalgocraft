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
 *   <li>Towering 2×2 {@code chrome_latex_log} redwood column (18–28 blocks tall) with verified
 *       4-corner ground support and 4–6 flared buttress root arches that anchor cleanly into steep
 *       slopes (zero hovering roots over cliff edges or caves).</li>
 *   <li>4 phyllotaxis multi-tiered outward-reaching structural boughs clothed in sculpted,
 *       tapered {@code chrome_latex_leaves} canopy cushions and a cathedral redwood spire crown —
 *       strictly bounded within {@code <= 7} blocks of origin for zero far-chunk warnings.</li>
 *   <li>Cascading multi-block {@code hanging_goo_tendril} curtains draped strictly above ground
 *       and fluid pools, plus luminous {@code crimson_resin_log} sap nodes and root-alcove accents.</li>
 * </ul>
 */
public record GiantLatexSequoiaFeature(
        int minHeight,
        int maxHeight,
        int canopyTiers,
        float tendrilChance,
        float resinNodeChance
) implements Feature {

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
        if (!LatexFloraSoils.isValidPlantingSoil(level.getBlockState(origin.below()))) {
            return false;
        }
        int lo = Math.min(minHeight, maxHeight);
        int hi = Math.max(minHeight, maxHeight);
        int height = lo + random.nextInt(Math.max(1, hi - lo + 1));

        if (level.isOutsideBuildHeight(origin.above(height + 4))) {
            return false;
        }

        // Anti-floating core check: all 4 corners of the 2x2 trunk must reach solid terrain within 5 blocks
        for (int ox = 0; ox <= 1; ox++) {
            for (int oz = 0; oz <= 1; oz++) {
                if (LatexFloraTreeMath.findSolidGroundDepth(level, origin.offset(ox, -1, oz), 6) < 0) {
                    return false;
                }
            }
        }

        // Verify clear 2x2 vertical shaft above ground so sequoias never clip through solid roofs
        for (int y = 2; y <= Math.min(height, 14); y++) {
            for (int ox = 0; ox <= 1; ox++) {
                for (int oz = 0; oz <= 1; oz++) {
                    if (!LatexFloraTreeMath.isReplaceableForTree(level.getBlockState(origin.offset(ox, y, oz)))) {
                        return false;
                    }
                }
            }
        }

        BlockState chromeLog = ModFloraV2.CHROME_LATEX_LOG.get().defaultBlockState();
        BlockState chromeLeaves = ModFloraV2.CHROME_LATEX_LEAVES.get().defaultBlockState();
        BlockState resinNode = ModFloraV2.CRIMSON_RESIN_LOG.get().defaultBlockState();

        // 1. Anchor all 4 corners of the 2x2 core footprint solidly into terrain (zero floating base)
        for (int ox = 0; ox <= 1; ox++) {
            for (int oz = 0; oz <= 1; oz++) {
                LatexFloraTreeMath.groundRootColumn(level, origin, origin.offset(ox, -1, oz), chromeLog, 6);
            }
        }

        // 2. Sculpt towering 2x2 chrome-latex redwood trunk (uppermost 2 blocks taper to a 1-block spire)
        for (int y = 0; y < height; y++) {
            boolean topTaper = y >= height - 2;
            for (int ox = 0; ox <= (topTaper ? 0 : 1); ox++) {
                for (int oz = 0; oz <= (topTaper ? 0 : 1); oz++) {
                    boolean embedResin = y >= 5 && y < height - 4
                            && (y % 5 == 0) && random.nextFloat() < resinNodeChance * 0.48F;
                    LatexFloraTreeMath.placeLog(level, origin, origin.offset(ox, y, oz),
                            embedResin ? resinNode : chromeLog, Direction.Axis.Y);
                }
            }
        }

        // 3. Dramatic flared buttress roots radiating outward & strictly grounded onto steep slopes
        int[][] cardinalButtresses = {
                {-1, 0, -1, 0},  // west from (0,0)
                {2, 0, 1, 0},    // east from (1,0)
                {0, -1, 0, -1},  // north from (0,0)
                {1, 2, 0, 1},    // south from (1,1)
                {-1, 1, -1, 0},  // second west spur
                {2, 1, 1, 0}     // second east spur
        };
        for (int i = 0; i < cardinalButtresses.length; i++) {
            if (i >= 4 && random.nextFloat() > 0.58F) {
                continue;
            }
            int sx = cardinalButtresses[i][0];
            int sz = cardinalButtresses[i][1];
            int stepX = cardinalButtresses[i][2];
            int stepZ = cardinalButtresses[i][3];
            int peak = 3 + random.nextInt(3); // 3..5 blocks tall against trunk
            int reach = 2 + random.nextInt(2); // 2..3 blocks outward (max offset = 4 <= 7)

            for (int step = 0; step < reach; step++) {
                int bx = sx + stepX * step;
                int bz = sz + stepZ * step;
                // Only place this buttress segment if solid terrain anchors cleanly beneath it!
                if (!LatexFloraTreeMath.groundRootColumn(level, origin, origin.offset(bx, -1, bz),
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
                    LatexFloraTreeMath.placeLog(level, origin, origin.offset(bx, y, bz), rootState, axis);
                }
            }
        }

        // 4. Tuck glowing resin bushes or rose crystal spires inside sheltered root alcoves
        int[][] alcoves = {{-1, -1}, {2, -1}, {-1, 2}, {2, 2}};
        for (int[] alc : alcoves) {
            if (random.nextFloat() < resinNodeChance * 0.95F) {
                BlockPos alcPos = origin.offset(alc[0], 0, alc[1]);
                if (LatexFloraTreeMath.isWithinSafeReach(origin, alcPos)
                        && !level.isOutsideBuildHeight(alcPos)
                        && level.getBlockState(alcPos).isAir()
                        && LatexFloraSoils.isValidPropSupport(level.getBlockState(alcPos.below()), level, alcPos.below())) {
                    BlockState accent = random.nextFloat() < 0.65F
                            ? ModFloraV2.GLOWING_RESIN_BUSH.get().defaultBlockState()
                            : ModFloraV2.ROSE_CRYSTAL_SPIRE.get().defaultBlockState();
                    level.setBlock(alcPos, accent, Block.UPDATE_CLIENTS | Block.UPDATE_KNOWN_SHAPE);
                }
            }
        }

        // 5. Multi-tiered phyllotaxis structural boughs + layered sculpted canopy whorls (strictly <= 7 reach!)
        double basePhase = random.nextDouble() * Math.PI * 2.0;
        for (int tier = 0; tier < canopyTiers; tier++) {
            int tierY = LatexFloraTreeMath.computeSequoiaTierY(tier, canopyTiers, height);
            int tierRadius = LatexFloraTreeMath.computeSequoiaTierRadius(tier, canopyTiers);
            int boughLen = LatexFloraTreeMath.computeSequoiaBoughLength(tier, canopyTiers);
            int boughs = (tier == canopyTiers - 1) ? 4 : 5;
            double tierPhase = basePhase + tier * LatexFloraTreeMath.GOLDEN_ANGLE_RAD;

            // Core whorl leaf cushion hugging the 2x2 trunk
            LatexFloraTreeMath.placeLeafCushion(
                    level, random, origin, origin.offset(0, tierY, 0),
                    tierRadius, tierRadius, 2, chromeLeaves,
                    tendrilChance * 0.65F, 4
            );

            for (int b = 0; b < boughs; b++) {
                double angle = tierPhase + (b * Math.PI * 2.0 / boughs) + (random.nextDouble() - 0.5) * 0.30;
                int rise = (tier == 0) ? 0 : (random.nextBoolean() ? 1 : 0);
                LatexFloraTreeMath.Offset3i tip = LatexFloraTreeMath.computeBranchTip(angle, boughLen, rise);
                Direction.Axis boughAxis = LatexFloraTreeMath.dominantAxis(tip.dx(), 0, tip.dz());

                int steps = Math.max(1, Math.max(Math.abs(tip.dx()), Math.abs(tip.dz())));
                int anchorX = (tip.dx() >= 0) ? 1 : 0;
                int anchorZ = (tip.dz() >= 0) ? 1 : 0;
                BlockPos boughTipPos = origin.offset(anchorX, tierY, anchorZ);

                for (int s = 1; s <= steps; s++) {
                    double frac = (double) s / steps;
                    int px = anchorX + (int) Math.round(tip.dx() * frac);
                    int pz = anchorZ + (int) Math.round(tip.dz() * frac);
                    int py = tierY + (int) Math.round(tip.dy() * frac);
                    boughTipPos = origin.offset(px, py, pz);
                    boolean isNode = (s == 1 && random.nextFloat() < resinNodeChance * 0.5F);
                    LatexFloraTreeMath.placeLog(level, origin, boughTipPos, isNode ? resinNode : chromeLog, boughAxis);
                }

                // Lush bough-tip leaf pad (r=2 -> max 1 + 4 + 2 = 7 <= MAX_SAFE_TREE_REACH!)
                LatexFloraTreeMath.placeLeafCushion(
                        level, random, origin, boughTipPos,
                        2, 2, 2, chromeLeaves,
                        tendrilChance, 5
                );
            }
        }

        // 6. Cathedral spire crown cap above the summit
        LatexFloraTreeMath.placeLeafCushion(level, random, origin, origin.offset(0, height - 1, 0), 3, 3, 2, chromeLeaves, tendrilChance * 0.4F, 3);
        LatexFloraTreeMath.placeLeafCushion(level, random, origin, origin.offset(0, height + 1, 0), 2, 2, 2, chromeLeaves, 0.0F, 0);
        LatexFloraTreeMath.placeLeaf(level, origin, origin.offset(0, height + 3, 0), chromeLeaves, 1);

        return true;
    }
}
