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
 *   <li>Towering 2×2 {@code chrome_latex_log} redwood column (18–28 blocks tall) anchored by 4–6
 *       flared buttress root arches that step down seamlessly into uneven terrain (zero floating roots).</li>
 *   <li>3–5 phyllotaxis multi-tiered outward-reaching structural boughs clothed in sculpted,
 *       tapered {@code chrome_latex_leaves} canopy cushions and a cathedral redwood spire crown.</li>
 *   <li>Cascading multi-block {@code hanging_goo_tendril} curtains draped from outer canopy boughs.</li>
 *   <li>Luminous {@code crimson_resin_log} sap nodes embedded into trunk forks & root hollows, plus
 *       occasional {@code glowing_resin_bush} / {@code rose_crystal_spire} nestled between buttress roots.</li>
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
            Codec.floatRange(0.0F, 1.0F).optionalFieldOf("tendril_chance", 0.30F).forGetter(GiantLatexSequoiaFeature::tendrilChance),
            Codec.floatRange(0.0F, 1.0F).optionalFieldOf("resin_node_chance", 0.24F).forGetter(GiantLatexSequoiaFeature::resinNodeChance)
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
        BlockState groundTurf = LatexFloraTreeMath.resolveLatexBlock("dim_rubber_grass");

        // 1. Ground the 2x2 core footprint solidly into terrain (no vanilla dirt scars, zero floating base)
        for (int ox = 0; ox <= 1; ox++) {
            for (int oz = 0; oz <= 1; oz++) {
                BlockPos belowPos = origin.offset(ox, -1, oz);
                if (groundTurf != null && LatexFloraTreeMath.isReplaceableForTree(level.getBlockState(belowPos))) {
                    level.setBlock(belowPos, groundTurf, Block.UPDATE_CLIENTS | Block.UPDATE_KNOWN_SHAPE);
                }
                LatexFloraTreeMath.groundRootColumn(level, origin.offset(ox, -1, oz), chromeLog, 4);
            }
        }

        // 2. Sculpt towering 2x2 chrome-latex redwood trunk (uppermost 2 blocks taper to a 1-block spire)
        for (int y = 0; y < height; y++) {
            boolean topTaper = y >= height - 2;
            for (int ox = 0; ox <= (topTaper ? 0 : 1); ox++) {
                for (int oz = 0; oz <= (topTaper ? 0 : 1); oz++) {
                    boolean embedResin = y >= 5 && y < height - 4
                            && (y % 5 == 0) && random.nextFloat() < resinNodeChance * 0.45F;
                    LatexFloraTreeMath.placeLog(level, origin.offset(ox, y, oz),
                            embedResin ? resinNode : chromeLog, Direction.Axis.Y);
                }
            }
        }

        // 3. Dramatic flared buttress roots radiating outward & anchoring into slopes
        int[][] cardinalButtresses = {
                {-1, 0, -1, 0},  // west from (0,0)
                {2, 0, 1, 0},    // east from (1,0)
                {0, -1, 0, -1},  // north from (0,0)
                {1, 2, 0, 1},    // south from (1,1)
                {-1, 1, -1, 0},  // second west spur
                {2, 1, 1, 0}     // second east spur
        };
        for (int i = 0; i < cardinalButtresses.length; i++) {
            if (i >= 4 && random.nextFloat() > 0.55F) {
                continue;
            }
            int sx = cardinalButtresses[i][0];
            int sz = cardinalButtresses[i][1];
            int stepX = cardinalButtresses[i][2];
            int stepZ = cardinalButtresses[i][3];
            int peak = 3 + random.nextInt(3); // 3..5 blocks tall against trunk
            int reach = 2 + random.nextInt(2); // 2..3 blocks outward

            for (int step = 0; step < reach; step++) {
                int bx = sx + stepX * step;
                int bz = sz + stepZ * step;
                int colH = LatexFloraTreeMath.computeButtressHeight(peak, step + 1, reach);
                for (int y = 0; y <= colH; y++) {
                    BlockState rootState = (y == colH && step == 0 && random.nextFloat() < resinNodeChance)
                            ? resinNode : chromeLog;
                    Direction.Axis axis = (y == colH && step > 0)
                            ? (stepX != 0 ? Direction.Axis.X : Direction.Axis.Z)
                            : Direction.Axis.Y;
                    LatexFloraTreeMath.placeLog(level, origin.offset(bx, y, bz), rootState, axis);
                }
                // Ground down into uneven slopes so buttresses never hover
                LatexFloraTreeMath.groundRootColumn(level, origin.offset(bx, -1, bz), chromeLog, 5);
            }
        }

        // 4. Tuck glowing resin bushes or rose crystal spires inside sheltered root alcoves
        int[][] alcoves = {{-1, -1}, {2, -1}, {-1, 2}, {2, 2}};
        for (int[] alc : alcoves) {
            if (random.nextFloat() < resinNodeChance * 0.9F) {
                BlockPos alcPos = origin.offset(alc[0], 0, alc[1]);
                if (!level.isOutsideBuildHeight(alcPos)
                        && level.getBlockState(alcPos).isAir()
                        && LatexFloraSoils.isValidPropSupport(level.getBlockState(alcPos.below()), level, alcPos.below())) {
                    BlockState accent = random.nextFloat() < 0.65F
                            ? ModFloraV2.GLOWING_RESIN_BUSH.get().defaultBlockState()
                            : ModFloraV2.ROSE_CRYSTAL_SPIRE.get().defaultBlockState();
                    level.setBlock(alcPos, accent, Block.UPDATE_CLIENTS | Block.UPDATE_KNOWN_SHAPE);
                }
            }
        }

        // 5. Multi-tiered phyllotaxis structural boughs + layered sculpted canopy whorls
        double basePhase = random.nextDouble() * Math.PI * 2.0;
        for (int tier = 0; tier < canopyTiers; tier++) {
            int tierY = LatexFloraTreeMath.computeSequoiaTierY(tier, canopyTiers, height);
            int tierRadius = LatexFloraTreeMath.computeSequoiaTierRadius(tier, canopyTiers);
            int boughs = (tier == canopyTiers - 1) ? 4 : 5;
            double tierPhase = basePhase + tier * LatexFloraTreeMath.GOLDEN_ANGLE_RAD;

            // Core whorl leaf cushion hugging the 2x2 trunk
            LatexFloraTreeMath.placeLeafCushion(
                    level, random, origin.offset(0, tierY, 0),
                    tierRadius, tierRadius, 2, chromeLeaves,
                    tendrilChance * 0.65F, 4
            );

            for (int b = 0; b < boughs; b++) {
                double angle = tierPhase + (b * Math.PI * 2.0 / boughs) + (random.nextDouble() - 0.5) * 0.32;
                int boughLen = Math.max(2, tierRadius - (tier == canopyTiers - 1 ? 1 : 0));
                int rise = (tier == 0) ? 0 : (random.nextBoolean() ? 1 : 0);
                LatexFloraTreeMath.Offset3i tip = LatexFloraTreeMath.computeBranchTip(angle, boughLen, rise);
                Direction.Axis boughAxis = LatexFloraTreeMath.dominantAxis(tip.dx(), 0, tip.dz());

                // Draw continuous horizontal/gently rising structural bough from trunk center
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
                    LatexFloraTreeMath.placeLog(level, boughTipPos, isNode ? resinNode : chromeLog, boughAxis);
                }

                // Lush bough-tip leaf pad + hanging goo tendril fringe
                int padR = Math.max(2, tierRadius - 2);
                LatexFloraTreeMath.placeLeafCushion(
                        level, random, boughTipPos,
                        padR, padR, 2, chromeLeaves,
                        tendrilChance, 5
                );
            }
        }

        // 6. Cathedral spire crown cap above the summit
        LatexFloraTreeMath.placeLeafCushion(level, random, origin.offset(0, height - 1, 0), 3, 3, 2, chromeLeaves, tendrilChance * 0.4F, 3);
        LatexFloraTreeMath.placeLeafCushion(level, random, origin.offset(0, height + 1, 0), 2, 2, 2, chromeLeaves, 0.0F, 0);
        LatexFloraTreeMath.placeLeaf(level, origin.offset(0, height + 3, 0), chromeLeaves, 1);

        return true;
    }
}
