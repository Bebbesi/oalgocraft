package com.latexcraft.v3.trees;

import com.mojang.serialization.Codec;
import com.mojang.serialization.MapCodec;
import com.mojang.serialization.codecs.RecordCodecBuilder;
import net.minecraft.core.BlockPos;
import net.minecraft.util.RandomSource;
import net.minecraft.util.valueproviders.IntProvider;
import net.minecraft.util.valueproviders.IntProviders;
import net.minecraft.world.level.WorldGenLevel;
import net.minecraft.world.level.levelgen.feature.TreeFeature;
import net.minecraft.world.level.levelgen.feature.foliageplacers.FoliagePlacer;
import net.minecraft.world.level.levelgen.feature.foliageplacers.FoliagePlacerType;

/**
 * Custom MC 26.4 {@link FoliagePlacer} ({@code latexcraft:v3_cascading_canopy_foliage}) supporting
 * 4 distinct canopy silhouettes:
 * <ul>
 *   <li>{@code umbrella} — Wide flat layered rainforest / banyan / coralwood crown.</li>
 *   <li>{@code weeping} — Domed crown with lush cascading leaf curtains hanging down around the rim.</li>
 *   <li>{@code conifer} — Tiered pagoda needle whorls tapering sharply to an alpine volcanic apex.</li>
 *   <li>{@code blossom_cluster} — Airy asymmetrical multi-lobe crystalline flowering canopy.</li>
 * </ul>
 */
public final class CascadingCanopyFoliagePlacer extends FoliagePlacer {

    public static final String PROFILE_UMBRELLA = "umbrella";
    public static final String PROFILE_WEEPING = "weeping";
    public static final String PROFILE_CONIFER = "conifer";
    public static final String PROFILE_BLOSSOM_CLUSTER = "blossom_cluster";

    public static final MapCodec<CascadingCanopyFoliagePlacer> CODEC = RecordCodecBuilder.mapCodec(inst ->
            foliagePlacerParts(inst).and(inst.group(
                    IntProviders.codec(2, 12).fieldOf("height").forGetter(p -> p.height),
                    Codec.STRING.optionalFieldOf("profile", PROFILE_UMBRELLA).forGetter(p -> p.profile),
                    Codec.floatRange(0.0F, 1.0F).optionalFieldOf("drape_chance", 0.38F).forGetter(p -> p.drapeChance),
                    Codec.intRange(0, 5).optionalFieldOf("drape_length", 2).forGetter(p -> p.drapeLength)
            )).apply(inst, CascadingCanopyFoliagePlacer::new)
    );

    private final IntProvider height;
    private final String profile;
    private final float drapeChance;
    private final int drapeLength;

    public CascadingCanopyFoliagePlacer(
            IntProvider radius,
            IntProvider offset,
            IntProvider height,
            String profile,
            float drapeChance,
            int drapeLength
    ) {
        super(radius, offset);
        this.height = height;
        this.profile = profile;
        this.drapeChance = drapeChance;
        this.drapeLength = drapeLength;
    }

    public String profile() { return profile; }
    public float drapeChance() { return drapeChance; }
    public int drapeLength() { return drapeLength; }

    @Override
    protected FoliagePlacerType<?> type() {
        return ModTreesV3.CASCADING_CANOPY_FOLIAGE_PLACER.get();
    }

    @Override
    protected void createFoliage(
            WorldGenLevel level,
            FoliageSetter foliageSetter,
            RandomSource random,
            TreeFeature tree,
            int maxFreeTreeHeight,
            FoliageAttachment attachment,
            int foliageHeight,
            int foliageRadius,
            int offset
    ) {
        BlockPos anchor = attachment.pos();
        boolean large = attachment.doubleTrunk();
        int effectiveRadius = Math.max(1, Math.min(4, foliageRadius + attachment.radiusOffsetXZ()));

        switch (this.profile) {
            case PROFILE_CONIFER -> placeConiferFoliage(level, foliageSetter, random, tree, anchor, foliageHeight, effectiveRadius, offset, large);
            case PROFILE_WEEPING -> placeWeepingFoliage(level, foliageSetter, random, tree, anchor, foliageHeight, effectiveRadius, offset, large);
            case PROFILE_BLOSSOM_CLUSTER -> placeBlossomFoliage(level, foliageSetter, random, tree, anchor, foliageHeight, effectiveRadius, offset, large);
            default -> placeUmbrellaFoliage(level, foliageSetter, random, tree, anchor, foliageHeight, effectiveRadius, offset, large);
        }
    }

    private void placeUmbrellaFoliage(
            WorldGenLevel level,
            FoliageSetter setter,
            RandomSource random,
            TreeFeature tree,
            BlockPos anchor,
            int foliageHeight,
            int radius,
            int offset,
            boolean large
    ) {
        int h = Math.max(2, foliageHeight);
        for (int y = offset; y >= offset - h + 1; y--) {
            int depth = offset - y;
            int layerR = (depth == 0) ? Math.max(1, radius - 1) : (depth == h - 1 ? Math.max(1, radius - 1) : radius);
            if (depth == h - 1 && this.drapeChance > 0.0F) {
                this.placeLeavesRowWithHangingLeavesBelow(
                        level, setter, random, tree, anchor, layerR, y, large, this.drapeChance, this.drapeChance * 0.55F
                );
            } else {
                this.placeLeavesRow(level, setter, random, tree, anchor, layerR, y, large);
            }
        }
    }

    private void placeWeepingFoliage(
            WorldGenLevel level,
            FoliageSetter setter,
            RandomSource random,
            TreeFeature tree,
            BlockPos anchor,
            int foliageHeight,
            int radius,
            int offset,
            boolean large
    ) {
        int h = Math.max(3, foliageHeight);
        for (int y = offset; y >= offset - h + 1; y--) {
            int depth = offset - y;
            int layerR = (depth == 0) ? Math.max(1, radius - 2) : (depth == 1 ? Math.max(1, radius - 1) : radius);
            this.placeLeavesRow(level, setter, random, tree, anchor, layerR, y, large);
        }

        // Lush weeping perimeter leaf curtains draping down around the outer rim
        int baseY = offset - h + 1;
        int rim = Math.max(1, radius);
        BlockPos.MutableBlockPos cursor = new BlockPos.MutableBlockPos();
        for (int dx = -rim; dx <= rim + (large ? 1 : 0); dx++) {
            for (int dz = -rim; dz <= rim + (large ? 1 : 0); dz++) {
                int maxCoord = Math.max(Math.abs(dx), Math.abs(dz));
                if (maxCoord < rim) {
                    continue;
                }
                if (Math.abs(dx) == rim && Math.abs(dz) == rim && random.nextFloat() < 0.45F) {
                    continue;
                }
                if (random.nextFloat() > this.drapeChance) {
                    continue;
                }
                int drop = 1 + random.nextInt(Math.max(1, this.drapeLength));
                for (int d = 1; d <= drop; d++) {
                    cursor.set(anchor.getX() + dx, anchor.getY() + baseY - d, anchor.getZ() + dz);
                    if (!tryPlaceLeaf(level, setter, random, tree, cursor)) {
                        break;
                    }
                }
            }
        }
    }

    private void placeConiferFoliage(
            WorldGenLevel level,
            FoliageSetter setter,
            RandomSource random,
            TreeFeature tree,
            BlockPos anchor,
            int foliageHeight,
            int maxRadius,
            int offset,
            boolean large
    ) {
        int h = Math.max(4, foliageHeight);
        for (int dy = 0; dy < h; dy++) {
            int layerR = TreeV3GeometryMath.computeConiferLayerRadius(dy, h, maxRadius);
            this.placeLeavesRow(level, setter, random, tree, anchor, layerR, offset - dy, large);
        }
    }

    private void placeBlossomFoliage(
            WorldGenLevel level,
            FoliageSetter setter,
            RandomSource random,
            TreeFeature tree,
            BlockPos anchor,
            int foliageHeight,
            int radius,
            int offset,
            boolean large
    ) {
        int h = Math.max(3, foliageHeight);
        for (int y = offset; y >= offset - h + 1; y--) {
            int depth = offset - y;
            int layerR = (depth == 0 || depth == h - 1) ? Math.max(1, radius - 1) : radius;
            if (depth == h - 1) {
                this.placeLeavesRowWithHangingLeavesBelow(
                        level, setter, random, tree, anchor, layerR, y, large,
                        Math.min(0.45F, this.drapeChance), 0.25F
                );
            } else {
                this.placeLeavesRow(level, setter, random, tree, anchor, layerR, y, large);
            }
        }
    }

    @Override
    public int foliageHeight(RandomSource random, int treeHeight, TreeFeature tree) {
        return this.height.sample(random);
    }

    @Override
    protected boolean shouldSkipLocation(
            RandomSource random,
            int localX,
            int localY,
            int localZ,
            int range,
            boolean large
    ) {
        if (range <= 0) {
            return false;
        }
        int ax = Math.abs(localX);
        int az = Math.abs(localZ);
        if (PROFILE_CONIFER.equals(this.profile)) {
            return ax == range && az == range && range >= 2;
        }
        if (PROFILE_BLOSSOM_CLUSTER.equals(this.profile)) {
            if (ax == range && az == range) {
                return random.nextFloat() < 0.78F;
            }
            return (ax + az >= range * 2 - 1) && random.nextFloat() < 0.22F;
        }
        return ax == range && az == range && (localY == 0 || random.nextBoolean());
    }
}
