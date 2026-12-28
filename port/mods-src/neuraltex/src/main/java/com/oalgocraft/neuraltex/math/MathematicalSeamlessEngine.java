package com.oalgocraft.neuraltex.math;

import com.oalgocraft.neuraltex.pipeline.TextureMaterialTriple;

/**
 * Pure mathematical 4D-toroidal seamless PBR texture synthesizer (V3 Precision Detail Construction).
 *
 * <p>Combines 100% periodic Structure-Aware Edge-Directed Subpixel Reconstruction with 4D Clifford-torus
 * seamless procedural geometry to produce crisp, artifact-free, photorealistic 256x256 (or 128/64/32)
 * Albedo + LabPBR 1.3 Normal/AO/Height ({@code _n}) + Specular/Smoothness/F0/Porosity/SSS/Emissive ({@code _s})
 * across every vanilla and modded material family.
 */
public final class MathematicalSeamlessEngine {

    private MathematicalSeamlessEngine() {}

    public static TextureMaterialTriple generate(
            String spriteKey,
            int[] srcArgb,
            int srcW,
            int srcH,
            int outW,
            int outH,
            MaterialClassifier.MaterialKind kind) {

        int n = outW * outH;
        float[] baseR = new float[n];
        float[] baseG = new float[n];
        float[] baseB = new float[n];
        int[] baseA = new int[n];
        float[] edgeMask = new float[n];

        String lowerKey = spriteKey != null ? spriteKey.toLowerCase() : "";
        int seed = spriteKey != null ? (spriteKey.hashCode() * 0x45d9f3b) : 0x1337;
        int metalCode = MaterialClassifier.hardcodedMetalF0(spriteKey);

        boolean isOre = lowerKey.contains("_ore") || lowerKey.contains("ancient_debris")
                || lowerKey.contains("raw_iron") || lowerKey.contains("raw_gold") || lowerKey.contains("raw_copper");
        boolean isGrassTop = lowerKey.contains("grass_block_top");
        boolean isGrassSide = lowerKey.contains("grass_block_side") || lowerKey.contains("podzol_side")
                || lowerKey.contains("mycelium_side") || lowerKey.contains("nylium_side");
        boolean isGravel = lowerKey.contains("gravel");
        boolean isLogTop = (lowerKey.contains("_log") || lowerKey.contains("_stem") || lowerKey.contains("bamboo_block"))
                && (lowerKey.contains("_top") || lowerKey.contains("_end"));
        boolean isLogs = !isLogTop && (lowerKey.contains("_log") || lowerKey.contains("bark") || lowerKey.contains("_stem"));
        boolean isActualBricks = lowerKey.contains("brick") || lowerKey.contains("tile");
        boolean isPolishedCut = !isActualBricks && (lowerKey.contains("polished_") || lowerKey.contains("chiseled_")
                || lowerKey.contains("cut_") || lowerKey.contains("smooth_stone") || lowerKey.contains("pillar")
                || lowerKey.contains("cap"));
        boolean isStoneBricks = lowerKey.contains("stone_brick") && !lowerKey.contains("mazestone")
                || lowerKey.contains("deepslate_brick") || lowerKey.contains("deepslate_tile")
                || lowerKey.contains("mud_brick") || lowerKey.contains("end_stone_brick");
        boolean isSmoothCeramic = (lowerKey.contains("terracotta") || lowerKey.contains("concrete"))
                && !lowerKey.contains("concrete_powder");
        boolean isGlass = lowerKey.contains("glass");
        boolean isGemBlock = lowerKey.contains("diamond_block") || lowerKey.contains("emerald_block")
                || lowerKey.contains("lapis_block") || lowerKey.contains("amethyst") || lowerKey.contains("redstone_block");
        boolean isSnow = lowerKey.contains("snow");
        boolean isIce = lowerKey.contains("ice");
        boolean isTextile = lowerKey.contains("wool") || lowerKey.contains("carpet") || lowerKey.contains("hay_block")
                || lowerKey.contains("thatch") || lowerKey.contains("sponge");
        boolean isLeavesOrPlant = kind == MaterialClassifier.MaterialKind.FOLIAGE_FABRIC && !isTextile;

        // 1. Universal Anti-Staircasing (2-pass xBR/EPX) + Edge-Directed Periodic Upsampling for ALL materials!
        //    Eliminates 90-degree pixel jaggies ("scalettatura") on both internal edges and alpha cutout borders
        //    before procedural PBR micro-detail construction.
        float aaWarp = (isOre || kind == MaterialClassifier.MaterialKind.EMISSIVE_CRYSTAL) ? 0.12f
                : (isLeavesOrPlant ? 0.14f : (isGrassSide ? 0.06f : 0.0f));
        float aaSharpness = (isGemBlock || isPolishedCut) ? 0.095f
                : ((isOre || isLeavesOrPlant || isGrassSide || kind == MaterialClassifier.MaterialKind.EMISSIVE_CRYSTAL) ? 0.125f : 0.15f);
        EdgeDirectedUpsampler.sampleEdgePreserving(
                srcArgb, srcW, srcH, outW, outH, aaWarp, aaSharpness, seed + 11,
                baseR, baseG, baseB, baseA, edgeMask);

        float[] height = new float[n];
        float[] detailHeight = new float[n];
        float[] albR = new float[n];
        float[] albG = new float[n];
        float[] albB = new float[n];
        float[] smooth = new float[n];
        float[] f0 = new float[n];
        float[] porosityOrSss = new float[n];
        float[] emissive = new float[n];

        // Compute mean/min/max color & luminance for ore vein separation, adaptive emissive crystal thresholding,
        // and source-driven brick/plank layout auto-detection!
        float meanR = 0, meanG = 0, meanB = 0, meanLum = 0.5f;
        float minLum = 1.0f, maxLum = 0.0f;
        if (isOre || kind == MaterialClassifier.MaterialKind.EMISSIVE_CRYSTAL
                || kind == MaterialClassifier.MaterialKind.COBBLE_MASONRY
                || kind == MaterialClassifier.MaterialKind.WOOD_GRAIN) {
            for (int i = 0; i < n; i++) {
                float rl = baseR[i], gl = baseG[i], bl = baseB[i];
                meanR += rl;
                meanG += gl;
                meanB += bl;
                float l = 0.2126f * rl + 0.7152f * gl + 0.0722f * bl;
                if (l < minLum) minLum = l;
                if (l > maxLum) maxLum = l;
            }
            float invN = 1.0f / Math.max(1, n);
            meanR *= invN;
            meanG *= invN;
            meanB *= invN;
            meanLum = 0.2126f * meanR + 0.7152f * meanG + 0.0722f * meanB;
        }
        float lumSpan = Math.max(0.08f, maxLum - minLum);

        // Source-driven masonry layout detection (prevents slicing 2x4 mazestone_brick or custom tiles with a 4x4 grid!)
        int brickCols = 0, brickRows = 0;
        float brickVAlign = 0.03125f;
        if (kind == MaterialClassifier.MaterialKind.COBBLE_MASONRY && isActualBricks) {
            int[] layout = detectBrickLayout(srcArgb, srcW, srcH, isStoneBricks, lowerKey);
            brickCols = layout[0];
            brickRows = layout[1];
            brickVAlign = layout[2] * (0.5f / Math.max(1, srcH));
        }

        // Source-driven plank horizontal seam verification (prevents stamping fake vertical cuts on custom modded planks!)
        boolean hasHorizontalPlankRows = kind == MaterialClassifier.MaterialKind.WOOD_GRAIN
                && !isLogTop && !isLogs
                && hasFourRowPlankLayout(srcArgb, srcW, srcH);

        float[] w4 = new float[4];
        float[] w4Fine = new float[4];
        float[] b3 = new float[3];
        float bumpScale = bumpScaleFor(kind, isGlass, isSmoothCeramic, isOre, isLeavesOrPlant);

        for (int y = 0; y < outH; y++) {
            float v = (y + 0.5f) / outH;
            int rowOff = y * outW;
            for (int x = 0; x < outW; x++) {
                float u = (x + 0.5f) / outW;
                int idx = rowOff + x;

                float r = baseR[idx];
                float g = baseG[idx];
                float b = baseB[idx];
                float lum = 0.2126f * r + 0.7152f * g + 0.0722f * b;
                float edge = edgeMask[idx];

                float hVal;
                float dhMicro;
                float detailR = 0.0f, detailG = 0.0f, detailB = 0.0f;
                float smVal;
                float f0Val;
                float pSssVal;
                float emVal = 0.0f;

                switch (kind) {
                    case ROCK_STRATIFIED -> {
                        if (isSmoothCeramic) {
                            // Terracotta & Concrete: smooth matte architectural plaster/ceramic with fine trowel micro-grain
                            float plaster = ToroidalNoise4D.fbmTorus(u, v, 10.0f, 10.0f, 3, 2.0f, 0.50f, seed + 47);
                            float fineGrit = ToroidalNoise4D.fbmTorus(u, v, 36.0f, 36.0f, 2, 2.0f, 0.52f, seed + 193);
                            float pore = ToroidalNoise4D.torusSample(u, v, 72.0f, 72.0f, seed + 419);
                            float pit = pore < 0.10f ? -(0.10f - pore) * 1.4f : 0.0f;

                            hVal = clamp01(0.86f + 0.12f * (0.55f * plaster + 0.45f * lum));
                            dhMicro = (fineGrit - 0.5f) * 0.24f + (plaster - 0.5f) * 0.14f + pit * 0.30f;

                            float shift = (plaster - 0.5f) * 0.09f + (fineGrit - 0.5f) * 0.08f + pit * 0.10f;
                            detailR = shift;
                            detailG = shift;
                            detailB = shift;

                            smVal = clamp01(0.14f + 0.10f * plaster);
                            f0Val = 0.038f;
                            pSssVal = 0.14f;
                        } else {
                            // Natural geological rock: domain-warped sedimentary strata + subtle organic cleavage
                            // (NO geometric spiderweb Voronoi polygons!) + fine quartz/feldspar mineral grain
                            float strata = ToroidalNoise4D.warpedRockTorus(u, v, 3.2f, seed);
                            float bedding = ToroidalNoise4D.fbmTorus(u, v, 3.0f, 11.0f, 4, 2.05f, 0.54f, seed + 173);
                            float cleftWarpU = (ToroidalNoise4D.fbmTorus(u, v, 6.0f, 6.0f, 3, 2.0f, 0.52f, seed + 229) - 0.5f) * 0.12f;
                            float cleftWarpV = (ToroidalNoise4D.fbmTorus(u, v, 6.0f, 6.0f, 3, 2.0f, 0.52f, seed + 271) - 0.5f) * 0.12f;
                            float ridgeCleavage = ToroidalNoise4D.ridgedTorus(
                                    ToroidalNoise4D.wrap01(u + cleftWarpU),
                                    ToroidalNoise4D.wrap01(v + cleftWarpV),
                                    4.0f, 7.0f, 3, 2.05f, 0.52f, seed + 311);
                            float hairline = ToroidalNoise4D.smoothstep(0.06f, 0.24f, 1.0f - ridgeCleavage);

                            float grit = ToroidalNoise4D.fbmTorus(u, v, 24.0f, 24.0f, 3, 2.05f, 0.52f, seed + 617);
                            float pores = ToroidalNoise4D.torusSample(u, v, 64.0f, 64.0f, seed + 787);
                            float mica = ToroidalNoise4D.torusSample(u, v, 54.0f, 54.0f, seed + 911);
                            float pit = pores < 0.14f ? -(0.14f - pores) * 1.8f : 0.0f;
                            float glint = mica > 0.88f ? (mica - 0.88f) * 4.0f : 0.0f;

                            float rawH = 0.28f * lum + 0.34f * strata + 0.24f * bedding + 0.14f * grit;
                            hVal = clamp01(0.64f + 0.32f * rawH - (1.0f - hairline) * 0.09f);
                            dhMicro = (grit - 0.5f) * 0.40f + (bedding - 0.5f) * 0.28f + (strata - 0.5f) * 0.24f
                                    + pit * 0.45f - (1.0f - hairline) * 0.28f;

                            float shift = (strata - 0.5f) * 0.20f + (bedding - 0.5f) * 0.16f + (grit - 0.5f) * 0.18f
                                    - (1.0f - hairline) * 0.12f + pit * 0.18f + glint * 0.14f;
                            detailR = shift;
                            detailG = shift * 0.98f;
                            detailB = shift * 0.96f;

                            smVal = clamp01(0.14f + 0.16f * strata * hairline + glint * 0.50f);
                            f0Val = 0.042f + glint * 0.08f;
                            pSssVal = 0.15f * (1.0f - 0.35f * strata);
                        }
                    }
                    case COBBLE_MASONRY -> {
                        if (isPolishedCut) {
                            // Honed/cut/polished/chiseled stone: preserves the sprite's OWN carved borders & patterns
                            // via EdgeDirectedUpsampler + fine honed limestone/marble grain (NO fake brick grid!)
                            float honed = ToroidalNoise4D.warpedRockTorus(u, v, 4.5f, seed + 137);
                            float fine = ToroidalNoise4D.fbmTorus(u, v, 30.0f, 30.0f, 3, 2.0f, 0.52f, seed + 439);
                            float pore = ToroidalNoise4D.torusSample(u, v, 68.0f, 68.0f, seed + 853);
                            float pit = pore < 0.10f ? -(0.10f - pore) * 1.4f : 0.0f;

                            hVal = clamp01(0.80f + 0.16f * (0.55f * lum + 0.45f * honed) - edge * 0.12f);
                            dhMicro = (fine - 0.5f) * 0.26f + (honed - 0.5f) * 0.18f + pit * 0.32f - edge * 0.40f;

                            float shift = (honed - 0.5f) * 0.14f + (fine - 0.5f) * 0.12f + pit * 0.12f - edge * 0.12f;
                            detailR = shift;
                            detailG = shift * 0.99f;
                            detailB = shift * 0.97f;

                            smVal = clamp01(0.30f + 0.18f * honed - edge * 0.15f);
                            f0Val = 0.045f;
                            pSssVal = 0.12f;
                        } else if (isActualBricks) {
                            float wear = ToroidalNoise4D.warpedRockTorus(u, v, 6.0f, seed + 173);
                            float grit = ToroidalNoise4D.fbmTorus(u, v, 28.0f, 28.0f, 3, 2.05f, 0.52f, seed + 439);
                            float mortarSand = ToroidalNoise4D.torusSample(u, v, 72.0f, 72.0f, seed + 619);
                            ToroidalNoise4D.worleyTorus(u, v, 10, 10, 0.9f, seed + 751, w4Fine);
                            float brickCrack = ToroidalNoise4D.smoothstep(0.0f, 0.048f, w4Fine[2]);
                            float pores = ToroidalNoise4D.torusSample(u, v, 60.0f, 60.0f, seed + 853);
                            float pit = pores < 0.13f ? -(0.13f - pores) * 1.8f : 0.0f;

                            float mortar;
                            float bevel;
                            float brickId;
                            if (brickCols > 0 && brickRows > 0) {
                                // Source-verified running-bond masonry matching the sprite's ACTUAL brick rows & columns!
                                float mortarW = (brickCols <= 2 && brickRows <= 2) ? 0.030f
                                        : (brickCols <= 2 ? 0.036f : 0.042f);
                                float chipWarp = (ToroidalNoise4D.fbmTorus(u, v, 22.0f, 22.0f, 2, 2.0f, 0.5f, seed + 29) - 0.5f) * 0.010f;
                                ToroidalNoise4D.brickBondTorus(
                                        ToroidalNoise4D.wrap01(u + chipWarp),
                                        ToroidalNoise4D.wrap01(v + brickVAlign + chipWarp),
                                        brickCols, brickRows, mortarW, seed + 41, b3);
                                mortar = b3[1];
                                bevel = b3[0];
                                brickId = b3[2];
                            } else {
                                // Custom/non-standard modded brick or tile pattern: carve mortar directly from the
                                // sprite's OWN dark seam valleys & smooth edge mask (NEVER slices bricks in half!)
                                float normLum = clamp01((lum - minLum) / lumSpan);
                                float darkValley = 1.0f - ToroidalNoise4D.smoothstep(0.14f, 0.38f, normLum);
                                mortar = clamp01(Math.max(darkValley * 0.85f, edge * 0.65f));
                                bevel = 1.0f - mortar;
                                brickId = 0.5f;
                            }

                            float brickH = 0.80f + 0.10f * bevel + 0.05f * wear + 0.03f * lum - (1.0f - brickCrack) * 0.05f;
                            float mortarH = 0.58f + 0.05f * mortarSand;
                            hVal = clamp01(lerp(brickH, mortarH, mortar));
                            dhMicro = lerp(
                                    (grit - 0.5f) * 0.36f + (wear - 0.5f) * 0.22f + pit * 0.42f - (1.0f - brickCrack) * 0.28f,
                                    (mortarSand - 0.5f) * 0.48f,
                                    mortar);

                            float brickShift = (wear - 0.5f) * 0.19f + (grit - 0.5f) * 0.17f
                                    + (brickId - 0.5f) * 0.10f - (1.0f - brickCrack) * 0.16f + pit * 0.16f;
                            float mortarShift = -0.18f + (mortarSand - 0.5f) * 0.15f;
                            float shift = lerp(brickShift, mortarShift, mortar);
                            detailR = shift;
                            detailG = shift * 0.99f;
                            detailB = shift * 0.97f;

                            smVal = clamp01(lerp(0.20f + 0.16f * wear + (grit > 0.78f ? 0.10f : 0.0f), 0.07f, mortar));
                            f0Val = lerp(0.045f, 0.025f, mortar);
                            pSssVal = lerp(0.13f, 0.24f, mortar);
                        } else {
                            // Cobblestone: source-guided natural quarry stones (respects original stone silhouettes
                            // instead of stamping uniform plastic Voronoi cells!) + crisp mineral grit
                            float normLum = clamp01((lum - minLum) / lumSpan);
                            float srcCrevice = 1.0f - ToroidalNoise4D.smoothstep(0.16f, 0.42f, normLum);
                            float edgeWarp = (ToroidalNoise4D.fbmTorus(u, v, 14.0f, 14.0f, 2, 2.0f, 0.5f, seed + 17) - 0.5f) * 0.028f;
                            ToroidalNoise4D.worleyTorus(
                                    ToroidalNoise4D.wrap01(u + edgeWarp),
                                    ToroidalNoise4D.wrap01(v + edgeWarp),
                                    6, 6, 0.88f, seed + 71, w4);
                            float procJoint = ToroidalNoise4D.smoothstep(0.01f, 0.13f, w4[2]);
                            // Blend source stone valleys (65%) with subtle secondary quarry seams (35%)
                            float joint = clamp01((1.0f - srcCrevice * 0.72f) * (0.58f + 0.42f * procJoint) - edge * 0.18f);
                            float rock = ToroidalNoise4D.warpedRockTorus(u, v, 5.5f, seed + 229);
                            float grit = ToroidalNoise4D.fbmTorus(u, v, 28.0f, 28.0f, 3, 2.1f, 0.52f, seed + 509);
                            float sand = ToroidalNoise4D.torusSample(u, v, 68.0f, 68.0f, seed + 887);

                            hVal = clamp01(0.58f + 0.26f * joint + 0.09f * rock + 0.05f * normLum);
                            dhMicro = lerp((sand - 0.5f) * 0.40f, (grit - 0.5f) * 0.42f + (rock - 0.5f) * 0.30f, joint) - edge * 0.26f;

                            float shift = lerp(-0.20f + (sand - 0.5f) * 0.14f,
                                    (rock - 0.5f) * 0.20f + (grit - 0.5f) * 0.19f + (w4[3] - 0.5f) * 0.08f, joint) - edge * 0.08f;
                            detailR = shift;
                            detailG = shift;
                            detailB = shift * 0.98f;

                            smVal = clamp01(0.14f + 0.20f * joint * rock);
                            f0Val = 0.045f;
                            pSssVal = lerp(0.24f, 0.12f, joint);
                        }
                    }
                    case WOOD_GRAIN -> {
                        if (isLogTop) {
                            // Cross-section tree stump top: organic concentric annual growth rings + 3 irregular heartwood checks + outer bark collar!
                            float cx = u - 0.5f;
                            float cy = v - 0.5f;
                            float radial = (float) Math.sqrt(cx * cx + cy * cy);
                            float angle = (float) Math.atan2(cy, cx);
                            float ringWarp = (ToroidalNoise4D.fbmTorus(u, v, 5.0f, 5.0f, 3, 2.0f, 0.5f, seed + 41) - 0.5f) * 0.065f;
                            float rings = (float) (0.5 + 0.5 * Math.sin((radial + ringWarp) * ToroidalNoise4D.TAU * 13.0));
                            // Only 3 natural irregular drying checks (no symmetrical wagon-wheel spokes!)
                            float aNorm = ToroidalNoise4D.wrap01(angle / (float) ToroidalNoise4D.TAU + ringWarp * 0.4f);
                            float dCheck = Math.min(Math.abs(aNorm - 0.17f), Math.min(Math.abs(aNorm - 0.53f), Math.abs(aNorm - 0.84f)));
                            float check = (radial > 0.04f && radial < 0.36f && dCheck < 0.012f)
                                    ? (1.0f - dCheck / 0.012f) * (1.0f - radial / 0.38f) : 0.0f;
                            float barkRing = ToroidalNoise4D.smoothstep(0.41f, 0.45f, Math.max(Math.abs(cx), Math.abs(cy)));
                            float woodPore = ToroidalNoise4D.fbmTorus(u, v, 32.0f, 32.0f, 3, 2.0f, 0.52f, seed + 331);
                            float barkFissure = ToroidalNoise4D.ridgedTorus(u, v, 14.0f, 14.0f, 3, 2.0f, 0.52f, seed + 577);

                            hVal = clamp01(lerp(0.76f + 0.12f * rings + 0.06f * woodPore - check * 0.14f,
                                    0.64f + 0.28f * barkFissure, barkRing));
                            dhMicro = lerp((rings - 0.5f) * 0.34f + (woodPore - 0.5f) * 0.28f - check * 0.50f,
                                    (barkFissure - 0.5f) * 0.52f, barkRing);

                            float shift = lerp((rings - 0.5f) * 0.20f + (woodPore - 0.5f) * 0.14f - check * 0.22f,
                                    (barkFissure - 0.5f) * 0.24f - 0.08f, barkRing);
                            detailR = shift;
                            detailG = shift * 0.95f;
                            detailB = shift * 0.88f;

                            smVal = clamp01(lerp(0.24f + 0.14f * rings, 0.11f, barkRing));
                            f0Val = 0.038f;
                            pSssVal = lerp(0.14f, 0.22f, barkRing);
                        } else {
                            // Planks & Log Sides: sharp longitudinal fibers, knots, bark ridges or aligned plank grooves
                            float warp = ToroidalNoise4D.fbmTorus(u, v, 3.0f, 3.0f, 3, 2.0f, 0.5f, seed + 13) - 0.5f;
                            float knot = ToroidalNoise4D.torusSample(u, v, 3.0f, 3.0f, seed + 199);
                            float knotPull = knot > 0.80f ? (knot - 0.80f) * 0.40f : 0.0f;

                            float fu = isLogs ? 32.0f : 5.0f;
                            float fv = isLogs ? 5.0f : 36.0f;
                            float wu = ToroidalNoise4D.wrap01(u + warp * 0.035f + knotPull);
                            float wv = ToroidalNoise4D.wrap01(v + warp * 0.035f + knotPull);
                            float fiber = ToroidalNoise4D.fbmTorus(wu, wv, fu, fv, 4, 2.05f, 0.54f, seed + 89);
                            float finePore = ToroidalNoise4D.torusSample(wu, wv, isLogs ? 68.0f : 14.0f, isLogs ? 14.0f : 72.0f, seed + 443);
                            float ringWave = (float) (0.5 + 0.5 * Math.sin(
                                    (isLogs ? u : v) * ToroidalNoise4D.TAU * 16.0 + warp * 10.0 + knotPull * 22.0));

                            float groove = 1.0f;
                            float nailDip = 0.0f;
                            if (!isLogs) {
                                // Respect the sprite's OWN horizontal & vertical board joints!
                                float normLum = clamp01((lum - minLum) / lumSpan);
                                float srcSeam = (1.0f - ToroidalNoise4D.smoothstep(0.10f, 0.30f, normLum)) * clamp01(0.45f + edge * 0.95f);
                                if (hasHorizontalPlankRows) {
                                    float pv = ToroidalNoise4D.wrap01(v * 4.0f);
                                    float edgeV = Math.min(pv, 1.0f - pv);
                                    float hGroove = ToroidalNoise4D.smoothstep(0.010f, 0.040f, edgeV);
                                    groove = Math.min(hGroove, 1.0f - srcSeam * 0.85f);
                                } else {
                                    groove = 1.0f - srcSeam * 0.85f;
                                }
                            } else {
                                float barkRidge = ToroidalNoise4D.ridgedTorus(wu, wv, 13.0f, 3.0f, 4, 2.05f, 0.54f, seed + 307);
                                groove = 0.42f + 0.58f * barkRidge;
                            }

                            hVal = clamp01(isLogs
                                    ? (0.58f + 0.38f * groove * (0.76f + 0.24f * fiber))
                                    : (0.62f + 0.34f * groove + 0.03f * fiber - nailDip * 0.12f));
                            dhMicro = (fiber - 0.5f) * 0.44f + (ringWave - 0.5f) * 0.20f
                                    + (finePore < 0.18f ? -0.28f : 0.0f) - nailDip * 0.55f;

                            float shift = (fiber - 0.5f) * 0.22f + (ringWave - 0.5f) * 0.12f
                                    + (finePore < 0.18f ? -0.12f : 0.0f)
                                    - (1.0f - groove) * 0.26f - nailDip * 0.22f;
                            detailR = shift;
                            detailG = shift * 0.95f;
                            detailB = shift * 0.88f;

                            smVal = clamp01((isLogs ? 0.12f : 0.32f) + 0.16f * fiber * groove - nailDip * 0.18f);
                            f0Val = 0.04f;
                            pSssVal = isLogs ? 0.20f : 0.12f;
                        }
                    }
                    case SOIL_ORGANIC -> {
                        // Natural granular soil & loam: multi-scale warped organic fBm + scattered rounded micro-pebbles
                        // (NO geometric Voronoi cracked-mud polygons!)
                        float soilWarpU = (ToroidalNoise4D.fbmTorus(u, v, 6.0f, 6.0f, 2, 2.0f, 0.5f, seed + 71) - 0.5f) * 0.06f;
                        float soilWarpV = (ToroidalNoise4D.fbmTorus(u, v, 6.0f, 6.0f, 2, 2.0f, 0.5f, seed + 139) - 0.5f) * 0.06f;
                        float su = ToroidalNoise4D.wrap01(u + soilWarpU);
                        float sv = ToroidalNoise4D.wrap01(v + soilWarpV);
                        float loam = ToroidalNoise4D.fbmTorus(su, sv, 10.0f, 10.0f, 4, 2.05f, 0.55f, seed + 257);
                        float crumbs = ToroidalNoise4D.fbmTorus(u, v, 28.0f, 28.0f, 3, 2.1f, 0.56f, seed + 401);
                        float grit = ToroidalNoise4D.torusSample(u, v, 64.0f, 64.0f, seed + 613);
                        // Scattered small rounded pebbles (radial dome 1 - F1 only on rare cells, zero polygon cracks!)
                        ToroidalNoise4D.worleyTorus(u, v, 14, 14, 0.90f, seed + 223, w4Fine);
                        float pebble = (w4Fine[3] > 0.86f) ? ToroidalNoise4D.smoothstep(0.38f, 0.08f, w4Fine[0]) : 0.0f;

                        if (isGrassSide) {
                            // Split overhanging top grass/podzol/mycelium lip from earthy dirt below using source chroma!
                            float greenBias = g - Math.max(r, b) * 0.85f;
                            float topMask = ToroidalNoise4D.smoothstep(0.01f, 0.10f, greenBias);
                            float hangingBlades = ToroidalNoise4D.ridgedTorus(u, v, 24.0f, 6.0f, 3, 2.05f, 0.55f, seed + 733);

                            float dirtH = 0.68f + 0.24f * (0.42f * loam + 0.30f * crumbs + 0.14f * pebble + 0.14f * lum);
                            float grassH = 0.80f + 0.16f * (0.55f * hangingBlades + 0.45f * lum);
                            hVal = clamp01(lerp(dirtH, grassH, topMask) - edge * 0.05f);
                            dhMicro = lerp(
                                    (crumbs - 0.5f) * 0.46f + (grit - 0.5f) * 0.28f + pebble * 0.42f,
                                    (hangingBlades - 0.5f) * 0.48f,
                                    topMask);

                            float dirtShift = (loam - 0.5f) * 0.20f + (crumbs - 0.5f) * 0.18f + (grit - 0.5f) * 0.10f + pebble * 0.16f;
                            float grassShift = (hangingBlades - 0.5f) * 0.22f + (crumbs - 0.5f) * 0.12f;
                            float shift = lerp(dirtShift, grassShift, topMask) - edge * 0.07f;
                            detailR = shift;
                            detailG = shift * lerp(0.98f, 1.05f, topMask);
                            detailB = shift * 0.92f;
                            smVal = clamp01(lerp(0.09f + 0.10f * loam + pebble * 0.22f, 0.18f + 0.14f * hangingBlades, topMask));
                            f0Val = 0.035f;
                            pSssVal = lerp(0.24f, 0.42f, topMask);
                        } else if (isGrassTop) {
                            float blades1 = ToroidalNoise4D.ridgedTorus(u, v, 20.0f, 12.0f, 3, 2.05f, 0.56f, seed + 733);
                            float blades2 = ToroidalNoise4D.ridgedTorus(u, v, 12.0f, 22.0f, 3, 2.05f, 0.56f, seed + 881);
                            float blades = Math.max(blades1, blades2);
                            hVal = clamp01(0.72f + 0.24f * (0.45f * blades + 0.35f * loam + 0.20f * lum));
                            dhMicro = (blades - 0.5f) * 0.50f + (crumbs - 0.5f) * 0.30f;
                            float shift = (blades - 0.5f) * 0.24f + (crumbs - 0.5f) * 0.14f;
                            detailR = shift * 0.92f;
                            detailG = shift * 1.06f;
                            detailB = shift * 0.85f;
                            smVal = clamp01(0.16f + 0.16f * blades);
                            f0Val = 0.035f;
                            pSssVal = 0.40f;
                        } else {
                            hVal = clamp01(0.68f + 0.26f * (0.42f * loam + 0.30f * crumbs + 0.14f * pebble + 0.14f * lum));
                            dhMicro = (crumbs - 0.5f) * 0.46f + (grit - 0.5f) * 0.28f + pebble * 0.44f + (loam - 0.5f) * 0.20f;
                            float shift = (loam - 0.5f) * 0.20f + (crumbs - 0.5f) * 0.18f + (grit - 0.5f) * 0.10f + pebble * 0.16f;
                            detailR = shift;
                            detailG = shift * 0.98f;
                            detailB = shift * 0.95f;
                            smVal = clamp01(0.09f + 0.10f * loam + pebble * 0.22f);
                            f0Val = 0.032f + pebble * 0.02f;
                            pSssVal = 0.24f;
                        }
                    }
                    case SAND_GRAVEL -> {
                        if (isGravel) {
                            ToroidalNoise4D.worleyTorus(u, v, 9, 9, 0.92f, seed + 55, w4);
                            ToroidalNoise4D.worleyTorus(u, v, 17, 17, 0.92f, seed + 193, w4Fine);
                            float p1 = ToroidalNoise4D.smoothstep(0.0f, 0.18f, w4[2]) * clamp01(1.08f - w4[0] * 0.72f);
                            float p2 = ToroidalNoise4D.smoothstep(0.0f, 0.18f, w4Fine[2]) * clamp01(1.05f - w4Fine[0] * 0.75f);
                            float pebble = Math.max(p1, p2 * 0.75f);
                            float grit = ToroidalNoise4D.fbmTorus(u, v, 32.0f, 32.0f, 3, 2.0f, 0.52f, seed + 307);
                            hVal = clamp01(0.54f + 0.42f * pebble);
                            dhMicro = (grit - 0.5f) * 0.40f + (pebble - 0.5f) * 0.36f;
                            float shift = (w4[3] - 0.5f) * 0.20f + (grit - 0.5f) * 0.16f - (1.0f - pebble) * 0.22f;
                            detailR = shift;
                            detailG = shift;
                            detailB = shift;
                            smVal = clamp01(0.14f + 0.26f * pebble);
                            f0Val = 0.045f;
                            pSssVal = 0.22f;
                        } else {
                            float warp = ToroidalNoise4D.fbmTorus(u, v, 3.0f, 3.0f, 3, 2.0f, 0.5f, seed + 7) - 0.5f;
                            float ripple = (float) (0.5 + 0.5 * Math.sin((u * 5.0 + v * 1.0 + warp * 0.65) * ToroidalNoise4D.TAU));
                            float grain = ToroidalNoise4D.fbmTorus(u, v, 42.0f, 42.0f, 3, 2.0f, 0.54f, seed + 613);
                            float glint = ToroidalNoise4D.torusSample(u, v, 76.0f, 76.0f, seed + 823);
                            hVal = clamp01(0.74f + 0.22f * (0.55f * ripple + 0.25f * lum + 0.20f * grain));
                            dhMicro = (grain - 0.5f) * 0.42f + (ripple - 0.5f) * 0.22f;
                            float shift = (ripple - 0.5f) * 0.13f + (grain - 0.5f) * 0.16f + (glint > 0.89f ? 0.13f : 0.0f);
                            detailR = shift;
                            detailG = shift * 0.98f;
                            detailB = shift * 0.94f;
                            smVal = clamp01(0.16f + 0.14f * ripple + (glint > 0.89f ? 0.60f : 0.0f));
                            f0Val = glint > 0.89f ? 0.16f : 0.04f;
                            pSssVal = 0.21f;
                        }
                    }
                    case ICE_SNOW_CRYSTAL -> {
                        if (isGlass) {
                            // Sleek ultra-flat architectural glass with crisp beveled frame perimeter & silky specular reflection.
                            // Transparent interior stays strictly neutral/flat so no phantom diagonal normal ridges ever appear!
                            boolean opaqueTexel = baseA[idx] >= 128;
                            float edgeU = Math.min(u, 1.0f - u);
                            float edgeV = Math.min(v, 1.0f - v);
                            float frame = 1.0f - ToroidalNoise4D.smoothstep(0.025f, 0.075f, Math.min(edgeU, edgeV));
                            float polish = ToroidalNoise4D.fbmTorus(u, v, 8.0f, 8.0f, 2, 2.0f, 0.5f, seed + 61);
                            hVal = opaqueTexel
                                    ? clamp01(0.90f + 0.07f * frame + 0.015f * lum - edge * 0.02f)
                                    : 0.90f;
                            dhMicro = opaqueTexel
                                    ? ((polish - 0.5f) * 0.03f + frame * 0.18f - edge * 0.10f)
                                    : 0.0f;
                            float shift = opaqueTexel ? ((polish - 0.5f) * 0.04f + frame * 0.04f) : 0.0f;
                            detailR = shift;
                            detailG = shift;
                            detailB = shift;
                            smVal = clamp01(lerp(0.92f + 0.05f * polish, 0.65f, frame));
                            f0Val = 0.06f;
                            pSssVal = 0.0f;
                        } else if (isGemBlock) {
                            // Faceted cut gemstone block (diamond/emerald/lapis/amethyst/redstone): sharp crystalline planes!
                            float edgeU = Math.min(u, 1.0f - u);
                            float edgeV = Math.min(v, 1.0f - v);
                            float border = ToroidalNoise4D.smoothstep(0.02f, 0.09f, Math.min(edgeU, edgeV));
                            ToroidalNoise4D.worleyTorus(u, v, 8, 8, 0.88f, seed + 173, w4);
                            float facetPlane = ToroidalNoise4D.ridgedTorus(u, v, 7.0f, 7.0f, 3, 2.0f, 0.5f, seed + 347);
                            float sparkle = ToroidalNoise4D.torusSample(u, v, 48.0f, 48.0f, seed + 709);
                            float glint = sparkle > 0.88f ? (sparkle - 0.88f) * 4.5f : 0.0f;

                            hVal = clamp01(0.80f + 0.12f * border + 0.06f * facetPlane - edge * 0.04f);
                            dhMicro = (facetPlane - 0.5f) * 0.28f + (w4[2] - 0.3f) * 0.22f;
                            float shift = (facetPlane - 0.5f) * 0.16f + (w4[3] - 0.5f) * 0.10f + glint * 0.18f - (1.0f - border) * 0.10f;
                            detailR = shift;
                            detailG = shift;
                            detailB = shift;
                            smVal = clamp01(0.78f + 0.16f * border + glint * 0.12f);
                            f0Val = 0.18f;
                            pSssVal = 0.25f;
                            if (lowerKey.contains("redstone")) {
                                emVal = 0.35f + 0.25f * lum;
                            }
                        } else if (isSnow) {
                            // Crisp powdery fresh snow: bright white drift ripples + glittering ice crystals (NEVER blotchy grey!)
                            float drift = ToroidalNoise4D.fbmTorus(u, v, 5.0f, 8.0f, 3, 2.0f, 0.5f, seed + 131);
                            float powder = ToroidalNoise4D.fbmTorus(u, v, 34.0f, 34.0f, 3, 2.0f, 0.52f, seed + 577);
                            float sparkle = ToroidalNoise4D.torusSample(u, v, 72.0f, 72.0f, seed + 997);
                            hVal = clamp01(0.78f + 0.20f * (0.60f * drift + 0.40f * powder));
                            dhMicro = (powder - 0.5f) * 0.28f + (drift - 0.5f) * 0.24f;
                            float shift = (drift - 0.5f) * 0.04f + (powder - 0.5f) * 0.03f + (sparkle > 0.86f ? 0.06f : 0.0f);
                            detailR = shift * 0.94f;
                            detailG = shift * 0.98f;
                            detailB = shift * 1.04f;
                            smVal = clamp01(0.22f + (sparkle > 0.85f ? 0.64f : 0.12f * powder));
                            f0Val = 0.04f;
                            pSssVal = 0.68f;
                        } else {
                            ToroidalNoise4D.worleyTorus(u, v, 7, 7, 0.9f, seed + 131, w4);
                            float facet = ToroidalNoise4D.ridgedTorus(u, v, 6.0f, 6.0f, 4, 2.05f, 0.52f, seed + 347);
                            float frost = ToroidalNoise4D.fbmTorus(u, v, 26.0f, 26.0f, 3, 2.05f, 0.52f, seed + 577);
                            float glint = ToroidalNoise4D.torusSample(u, v, 64.0f, 64.0f, seed + 997);
                            hVal = clamp01(0.78f + 0.20f * (0.35f * facet + 0.35f * w4[2] + 0.30f * lum));
                            dhMicro = (facet - 0.5f) * 0.28f + (frost - 0.5f) * 0.22f;
                            float shift = (facet - 0.5f) * 0.15f + (frost - 0.5f) * 0.11f + (glint > 0.88f ? 0.12f : 0.0f);
                            detailR = shift * 0.95f;
                            detailG = shift;
                            detailB = shift * 1.05f;
                            if (isIce) {
                                smVal = clamp01(0.84f + 0.12f * facet);
                                f0Val = 0.06f;
                                pSssVal = 0.55f;
                            } else {
                                smVal = clamp01(0.66f + 0.24f * facet);
                                f0Val = 0.12f;
                                pSssVal = 0.40f;
                            }
                        }
                    }
                    case METAL_ORE -> {
                        if (isOre) {
                            // Sharp edge-directed crystalline/metallic ore veins embedded inside chiseled stone sockets!
                            float dr = r - meanR, dg = g - meanG, db = b - meanB;
                            float cdist = (float) Math.sqrt(dr * dr + dg * dg + db * db);
                            float cmax = Math.max(r, Math.max(g, b));
                            float cmin = Math.min(r, Math.min(g, b));
                            float sat = cmax > 1e-4f ? (cmax - cmin) / cmax : 0.0f;
                            // Tight crisp threshold thanks to EdgeDirectedUpsampler (zero blurry cyan halo!)
                            float oreScore = cdist * 1.35f + sat * 0.32f;
                            float oreMask = ToroidalNoise4D.smoothstep(0.16f, 0.23f, oreScore);
                            float socketRing = oreMask * (1.0f - oreMask) * 4.0f; // peaks cleanly right along crystal rim!

                            // Host granite/deepslate rock
                            float strata = ToroidalNoise4D.warpedRockTorus(u, v, 3.8f, seed + 19);
                            ToroidalNoise4D.worleyTorus(u, v, 6, 6, 0.88f, seed + 251, w4);
                            float rockCrack = ToroidalNoise4D.smoothstep(0.0f, 0.065f, w4[2]);
                            float rockGrit = ToroidalNoise4D.fbmTorus(u, v, 26.0f, 26.0f, 3, 2.05f, 0.52f, seed + 617);

                            // Sharp faceted crystal planes inside ore veins
                            ToroidalNoise4D.worleyTorus(u, v, 16, 16, 0.85f, seed + 701, w4Fine);
                            float facetSharp = ToroidalNoise4D.ridgedTorus(u, v, 14.0f, 14.0f, 3, 2.0f, 0.5f, seed + 937);
                            float crystalShade = (w4Fine[3] - 0.5f) * 0.28f + (facetSharp - 0.5f) * 0.24f;

                            float rockH = 0.62f + 0.22f * strata + 0.08f * rockCrack;
                            float oreH = 0.84f + 0.14f * (0.55f * facetSharp + 0.45f * w4Fine[2]);
                            hVal = clamp01(lerp(rockH, oreH, oreMask) - socketRing * 0.14f);
                            dhMicro = lerp(
                                    (rockGrit - 0.5f) * 0.40f - (1.0f - rockCrack) * 0.32f,
                                    (facetSharp - 0.5f) * 0.48f + (w4Fine[2] - 0.3f) * 0.34f,
                                    oreMask) - socketRing * 0.45f;

                            float shift = lerp(
                                    (strata - 0.5f) * 0.22f + (rockGrit - 0.5f) * 0.18f - (1.0f - rockCrack) * 0.22f,
                                    crystalShade + 0.06f,
                                    oreMask) - socketRing * 0.22f;
                            detailR = shift;
                            detailG = shift;
                            detailB = shift;
                            smVal = clamp01(lerp(0.15f + 0.14f * strata, 0.82f + 0.14f * facetSharp, oreMask));
                            f0Val = (metalCode >= 230 && oreMask > 0.45f) ? (metalCode / 255.0f) : lerp(0.045f, 0.22f, oreMask);
                            pSssVal = lerp(0.14f, 0.0f, oreMask);
                            if (lowerKey.contains("redstone") && oreMask > 0.45f) {
                                emVal = 0.45f * oreMask;
                            }
                        } else {
                            // Sleek Satin-Brushed Forged Metal Plate (iron/gold/copper/netherite):
                            // Clean beveled border, subtle recessed inner frame, machined corner rivets,
                            // and ultra-fine satin brush sheen (gentle normals -> silky reflections, ZERO watery ripples!)
                            float edgeU = Math.min(u, 1.0f - u);
                            float edgeV = Math.min(v, 1.0f - v);
                            float border = Math.min(edgeU, edgeV);
                            float panelBevel = ToroidalNoise4D.smoothstep(0.014f, 0.058f, border);
                            float seamGroove = ToroidalNoise4D.smoothstep(0.056f, 0.068f, border)
                                    * (1.0f - ToroidalNoise4D.smoothstep(0.068f, 0.082f, border));

                            // Fine horizontal brushed grain (low X freq, high Y freq)
                            float brushed = ToroidalNoise4D.fbmTorus(u, v, 5.0f, 52.0f, 3, 2.0f, 0.50f, seed + 419);
                            float forged = ToroidalNoise4D.fbmTorus(u, v, 10.0f, 10.0f, 2, 2.0f, 0.50f, seed + 547);

                            // 4 machined corner rivets
                            float rx = Math.min(Math.abs(u - 0.125f), Math.abs(u - 0.875f));
                            float ry = Math.min(Math.abs(v - 0.125f), Math.abs(v - 0.875f));
                            float rDist = rx * rx + ry * ry;
                            float rivet = rDist < 0.0012f ? (1.0f - rDist / 0.0012f) : 0.0f;

                            // Flat architectural metal plate [0.88..0.98] -> clean undistorted Bliss reflections!
                            hVal = clamp01(0.88f + 0.07f * panelBevel - 0.04f * seamGroove + 0.03f * rivet);
                            dhMicro = (brushed - 0.5f) * 0.055f + (forged - 0.5f) * 0.045f - seamGroove * 0.28f + rivet * 0.35f;

                            float shift = (brushed - 0.5f) * 0.11f + (forged - 0.5f) * 0.07f
                                    - (1.0f - panelBevel) * 0.16f - seamGroove * 0.12f + rivet * 0.14f;
                            detailR = shift;
                            detailG = shift;
                            detailB = shift;

                            // Satin-polished forged smoothness (0.76..0.88) -> bright gleaming metallic sheen!
                            smVal = clamp01(0.76f + 0.10f * panelBevel + (brushed - 0.5f) * 0.08f - seamGroove * 0.22f);
                            f0Val = (metalCode >= 230) ? (metalCode / 255.0f) : 0.22f;
                            pSssVal = 0.0f;
                        }
                    }
                    case FOLIAGE_FABRIC -> {
                        if (isLeavesOrPlant) {
                            // Organic botanical foliage: curved diagonal-resolved cutout silhouettes + leaf midribs & veins + soft SSS!
                            ToroidalNoise4D.worleyTorus(u, v, 8, 8, 0.88f, seed + 211, w4);
                            float vein = ToroidalNoise4D.ridgedTorus(u, v, 14.0f, 14.0f, 3, 2.05f, 0.52f, seed + 467);
                            float microLeaf = ToroidalNoise4D.fbmTorus(u, v, 28.0f, 28.0f, 2, 2.0f, 0.50f, seed + 691);
                            hVal = clamp01(0.76f + 0.20f * (0.42f * w4[2] + 0.33f * vein + 0.25f * lum) - edge * 0.05f);
                            dhMicro = (vein - 0.5f) * 0.34f + (w4[2] - 0.3f) * 0.22f + (microLeaf - 0.5f) * 0.18f;
                            float shift = (vein - 0.5f) * 0.18f + (w4[3] - 0.5f) * 0.12f + (microLeaf - 0.5f) * 0.10f - edge * 0.05f;
                            detailR = shift * 0.96f;
                            detailG = shift * 1.04f;
                            detailB = shift * 0.92f;
                            // Matte organic leaf waxy cuticle (never plastic-glossy!)
                            smVal = clamp01(0.14f + 0.12f * vein);
                            f0Val = 0.035f;
                            pSssVal = 0.72f;
                        } else {
                            // Smooth C-infinity periodic interlacing yarn threads (wool/carpet) + soft fibers
                            float warpT = (float) (0.5 + 0.5 * Math.cos(u * ToroidalNoise4D.TAU * 28.0));
                            float weftT = (float) (0.5 + 0.5 * Math.cos(v * ToroidalNoise4D.TAU * 28.0));
                            float overUnder = (float) (0.5 + 0.5 * Math.cos(u * ToroidalNoise4D.TAU * 14.0) * Math.cos(v * ToroidalNoise4D.TAU * 14.0));
                            float weave = lerp(weftT, warpT, overUnder);
                            float fuzz = ToroidalNoise4D.fbmTorus(u, v, 30.0f, 30.0f, 3, 2.0f, 0.52f, seed + 601);
                            hVal = clamp01(0.78f + 0.18f * (0.55f * weave + 0.25f * lum + 0.20f * fuzz));
                            dhMicro = (weave - 0.5f) * 0.42f + (fuzz - 0.5f) * 0.26f;
                            float shift = (weave - 0.5f) * 0.18f + (fuzz - 0.5f) * 0.13f;
                            detailR = shift;
                            detailG = shift;
                            detailB = shift;
                            smVal = clamp01(0.08f + 0.09f * weave);
                            f0Val = 0.025f;
                            pSssVal = 0.40f;
                        }
                    }
                    case EMISSIVE_CRYSTAL -> {
                        // Razor-sharp faceted glowing crystal plates separated by crisp recessed dark mineral seams!
                        // Normalized against actual [minLum..maxLum] so bright blocks (sea_lantern) keep crisp facet detail!
                        float emSpan = Math.max(0.26f, maxLum - minLum);
                        float relLum = clamp01((lum - (meanLum - emSpan * 0.5f)) / emSpan);
                        float crystalMask = ToroidalNoise4D.smoothstep(0.22f, 0.78f, relLum);
                        float seamBorder = crystalMask * (1.0f - crystalMask) * 4.0f;

                        ToroidalNoise4D.worleyTorus(u, v, 9, 9, 0.88f, seed + 881, w4);
                        float facet = ToroidalNoise4D.ridgedTorus(u, v, 11.0f, 11.0f, 3, 2.05f, 0.52f, seed + 941);
                        float veinRock = ToroidalNoise4D.fbmTorus(u, v, 28.0f, 28.0f, 3, 2.0f, 0.52f, seed + 331);
                        float crystalEdge = ToroidalNoise4D.smoothstep(0.02f, 0.14f, w4[2]);

                        float veinH = 0.64f + 0.14f * veinRock;
                        float gemH = 0.82f + 0.16f * (0.50f * facet + 0.50f * crystalEdge);
                        hVal = clamp01(lerp(veinH, gemH, crystalMask) - seamBorder * 0.08f - edge * 0.05f);
                        dhMicro = lerp(
                                (veinRock - 0.5f) * 0.42f,
                                (facet - 0.5f) * 0.46f + (crystalEdge - 0.5f) * 0.34f,
                                crystalMask) - seamBorder * 0.34f;

                        float shift = lerp(
                                (veinRock - 0.5f) * 0.18f - 0.12f,
                                (facet - 0.5f) * 0.22f + (w4[3] - 0.5f) * 0.12f,
                                crystalMask) - seamBorder * 0.10f;
                        detailR = shift;
                        detailG = shift * 0.98f;
                        detailB = shift * 0.94f;

                        smVal = clamp01(lerp(0.16f + 0.10f * veinRock, 0.76f + 0.16f * facet, crystalMask));
                        f0Val = lerp(0.045f, 0.16f, crystalMask);
                        pSssVal = lerp(0.12f, 0.42f, crystalMask);
                        // Controlled luminous emission (0.05..0.72) preserves crystal facets without blowing out to pure white!
                        emVal = clamp01(0.05f + crystalMask * (0.32f + 0.35f * relLum));
                    }
                    default -> {
                        float f = ToroidalNoise4D.fbmTorus(u, v, 14.0f, 14.0f, 4, 2.05f, 0.52f, seed + 3);
                        hVal = clamp01(0.74f + 0.22f * (0.55f * lum + 0.45f * f));
                        dhMicro = (f - 0.5f) * 0.30f;
                        float shift = (f - 0.5f) * 0.16f;
                        detailR = shift;
                        detailG = shift;
                        detailB = shift;
                        smVal = clamp01(0.22f + 0.22f * hVal);
                        f0Val = 0.04f;
                        pSssVal = 0.10f;
                    }
                }

                height[idx] = hVal;
                detailHeight[idx] = clamp01(hVal + dhMicro * 0.22f);
                albR[idx] = clamp01(r + detailR * (0.38f + 0.62f * r));
                albG[idx] = clamp01(g + detailG * (0.38f + 0.62f * g));
                albB[idx] = clamp01(b + detailB * (0.38f + 0.62f * b));
                smooth[idx] = smVal;
                f0[idx] = f0Val;
                porosityOrSss[idx] = pSssVal;
                emissive[idx] = emVal;
            }
        }

        // 2. Compute exact circular analytical LabPBR 1.3 normals from detailHeight
        int[] albedoArgb = new int[n];
        int[] normalArgb = new int[n];
        int[] specArgb = new int[n];

        for (int y = 0; y < outH; y++) {
            int ym = (y - 1 + outH) % outH;
            int yp = (y + 1) % outH;
            int row = y * outW;
            int rowM = ym * outW;
            int rowP = yp * outW;
            for (int x = 0; x < outW; x++) {
                int xm = (x - 1 + outW) % outW;
                int xp = (x + 1) % outW;
                int idx = row + x;

                float tl = detailHeight[rowM + xm];
                float tc = detailHeight[rowM + x];
                float tr = detailHeight[rowM + xp];
                float ml = detailHeight[row + xm];
                float mc = detailHeight[idx];
                float mr = detailHeight[row + xp];
                float bl = detailHeight[rowP + xm];
                float bc = detailHeight[rowP + x];
                float br = detailHeight[rowP + xp];

                float dhx = ((tr + 2.0f * mr + br) - (tl + 2.0f * ml + bl)) * 0.25f;
                float dhy = ((bl + 2.0f * bc + br) - (tl + 2.0f * tc + tr)) * 0.25f;

                float nx = -dhx * bumpScale;
                float ny = -dhy * bumpScale;
                float nz = 1.0f;
                float invLen = 1.0f / (float) Math.sqrt(nx * nx + ny * ny + nz * nz);
                nx *= invLen;
                ny *= invLen;

                float avgNeighbors = (tl + tc + tr + ml + mr + bl + bc + br) * 0.125f;
                float cavity = clamp01(0.86f + (mc - avgNeighbors) * 4.0f);
                float ao = clamp01(0.36f + 0.64f * cavity * (0.42f + 0.58f * height[idx]));

                float microAo = 0.88f + 0.12f * ao;
                int r8 = toByte(albR[idx] * microAo);
                int g8 = toByte(albG[idx] * microAo);
                int b8 = toByte(albB[idx] * microAo);
                albedoArgb[idx] = (baseA[idx] << 24) | (r8 << 16) | (g8 << 8) | b8;

                int nx8 = toByte(nx * 0.5f + 0.5f);
                int ny8 = toByte(ny * 0.5f + 0.5f);
                int ao8 = toByte(ao);
                int h8 = Math.max(2, toByte(height[idx]));
                normalArgb[idx] = (h8 << 24) | (nx8 << 16) | (ny8 << 8) | ao8;

                int sm8 = toByte(smooth[idx]);
                int f08 = toByte(f0[idx]);
                int ps8 = toByte(porosityOrSss[idx]);
                int em8 = emissive[idx] > 0.02f ? Math.min(254, Math.max(1, toByte(emissive[idx]))) : 255;
                specArgb[idx] = (em8 << 24) | (sm8 << 16) | (f08 << 8) | ps8;
            }
        }

        return new TextureMaterialTriple(
                outW, outH, albedoArgb, normalArgb, specArgb,
                MaterialClassifier.PipelineRoute.MATHEMATICAL_SEAMLESS, kind);
    }

    /** Edge-aware periodic Catmull-Rom RGB upsampling with crisp alpha preservation. */
    public static void samplePeriodicCatmullRom(
            int[] srcArgb, int srcW, int srcH, int outW, int outH,
            float[] outR, float[] outG, float[] outB, int[] outA) {

        float[] sR = new float[srcW * srcH];
        float[] sG = new float[srcW * srcH];
        float[] sB = new float[srcW * srcH];
        int[] sA = new int[srcW * srcH];
        for (int i = 0; i < srcW * srcH; i++) {
            int p = srcArgb[i];
            sA[i] = (p >>> 24) & 0xFF;
            sR[i] = ((p >>> 16) & 0xFF) * (1.0f / 255.0f);
            sG[i] = ((p >>> 8) & 0xFF) * (1.0f / 255.0f);
            sB[i] = (p & 0xFF) * (1.0f / 255.0f);
        }

        float[] hR = new float[srcH * outW];
        float[] hG = new float[srcH * outW];
        float[] hB = new float[srcH * outW];
        int[] x0s = new int[outW], x1s = new int[outW], x2s = new int[outW], x3s = new int[outW];
        float[] wx0 = new float[outW], wx1 = new float[outW], wx2 = new float[outW], wx3 = new float[outW];
        int[] nearestX = new int[outW];

        for (int x = 0; x < outW; x++) {
            float u = (x + 0.5f) / outW;
            float fx = u * srcW - 0.5f;
            int ix = (int) Math.floor(fx);
            float t = fx - ix, t2 = t * t, t3 = t2 * t;
            wx0[x] = -0.5f * t + t2 - 0.5f * t3;
            wx1[x] = 1.0f - 2.5f * t2 + 1.5f * t3;
            wx2[x] = 0.5f * t + 2.0f * t2 - 1.5f * t3;
            wx3[x] = -0.5f * t2 + 0.5f * t3;
            x0s[x] = Math.floorMod(ix - 1, srcW);
            x1s[x] = Math.floorMod(ix, srcW);
            x2s[x] = Math.floorMod(ix + 1, srcW);
            x3s[x] = Math.floorMod(ix + 2, srcW);
            nearestX[x] = Math.floorMod((int) Math.floor(u * srcW), srcW);
        }

        for (int y = 0; y < srcH; y++) {
            int sRow = y * srcW;
            int hRow = y * outW;
            for (int x = 0; x < outW; x++) {
                int i0 = sRow + x0s[x], i1 = sRow + x1s[x], i2 = sRow + x2s[x], i3 = sRow + x3s[x];
                float w0 = wx0[x], w1 = wx1[x], w2 = wx2[x], w3 = wx3[x];
                hR[hRow + x] = sR[i0] * w0 + sR[i1] * w1 + sR[i2] * w2 + sR[i3] * w3;
                hG[hRow + x] = sG[i0] * w0 + sG[i1] * w1 + sG[i2] * w2 + sG[i3] * w3;
                hB[hRow + x] = sB[i0] * w0 + sB[i1] * w1 + sB[i2] * w2 + sB[i3] * w3;
            }
        }

        for (int y = 0; y < outH; y++) {
            float v = (y + 0.5f) / outH;
            float fy = v * srcH - 0.5f;
            int iy = (int) Math.floor(fy);
            float t = fy - iy, t2 = t * t, t3 = t2 * t;
            float w0 = -0.5f * t + t2 - 0.5f * t3;
            float w1 = 1.0f - 2.5f * t2 + 1.5f * t3;
            float w2 = 0.5f * t + 2.0f * t2 - 1.5f * t3;
            float w3 = -0.5f * t2 + 0.5f * t3;
            int r0 = Math.floorMod(iy - 1, srcH) * outW;
            int r1 = Math.floorMod(iy, srcH) * outW;
            int r2 = Math.floorMod(iy + 1, srcH) * outW;
            int r3 = Math.floorMod(iy + 2, srcH) * outW;
            int oRow = y * outW;
            int syNear = Math.floorMod((int) Math.floor(v * srcH), srcH) * srcW;

            for (int x = 0; x < outW; x++) {
                int idx = oRow + x;
                outR[idx] = clamp01(hR[r0 + x] * w0 + hR[r1 + x] * w1 + hR[r2 + x] * w2 + hR[r3 + x] * w3);
                outG[idx] = clamp01(hG[r0 + x] * w0 + hG[r1 + x] * w1 + hG[r2 + x] * w2 + hG[r3 + x] * w3);
                outB[idx] = clamp01(hB[r0 + x] * w0 + hB[r1 + x] * w1 + hB[r2 + x] * w2 + hB[r3 + x] * w3);
                outA[idx] = sA[syNear + nearestX[x]];
            }
        }
    }

    /**
     * Analyzes source luminance rows &amp; staggered columns to detect the sprite's true running-bond
     * masonry layout {@code {cols, rows, vAlignHalfSteps}} (e.g. {@code {2,2}} for stone_bricks,
     * {@code {4,4}} for clay bricks, {@code {2,4}} for Twilight Forest mazestone_brick, or {@code {0,0}}
     * for custom layouts so bricks are NEVER sliced in half by a mismatched procedural grid!).
     */
    private static int[] detectBrickLayout(
            int[] srcArgb, int w, int h, boolean isStoneBricks, String lowerKey) {
        if (w < 8 || h < 8 || (w % 4) != 0 || (h % 4) != 0) {
            return new int[]{0, 0, 1};
        }
        float[] lum = new float[w * h];
        float[] rowMean = new float[h];
        float overallMean = 0.0f;
        for (int y = 0; y < h; y++) {
            float rs = 0.0f;
            int row = y * w;
            for (int x = 0; x < w; x++) {
                int p = srcArgb[row + x];
                float l = (0.2126f * ((p >>> 16) & 0xFF)
                         + 0.7152f * ((p >>> 8) & 0xFF)
                         + 0.0722f * (p & 0xFF)) * (1.0f / 255.0f);
                lum[row + x] = l;
                rs += l;
            }
            rowMean[y] = rs / w;
            overallMean += rowMean[y];
        }
        overallMean /= h;

        // Score 4-row vs 2-row horizontal mortar contrast (check both bottom-edge y=step-1 and top-edge y=0)
        int step4 = h / 4;
        int step2 = h / 2;
        float best4 = -1.0f;
        int phase4 = step4 - 1;
        for (int ph = 0; ph < step4; ph++) {
            float seam = 0.0f, body = 0.0f;
            int sc = 0, bc = 0;
            for (int y = 0; y < h; y++) {
                if ((y % step4) == ph) { seam += rowMean[y]; sc++; }
                else { body += rowMean[y]; bc++; }
            }
            float diff = (body / Math.max(1, bc)) - (seam / Math.max(1, sc));
            if (diff > best4) { best4 = diff; phase4 = ph; }
        }

        float best2 = -1.0f;
        int phase2 = step2 - 1;
        for (int ph = 0; ph < step2; ph++) {
            float seam = 0.0f, body = 0.0f;
            int sc = 0, bc = 0;
            for (int y = 0; y < h; y++) {
                if ((y % step2) == ph) { seam += rowMean[y]; sc++; }
                else { body += rowMean[y]; bc++; }
            }
            float diff = (body / Math.max(1, bc)) - (seam / Math.max(1, sc));
            if (diff > best2) { best2 = diff; phase2 = ph; }
        }

        int rows;
        int phase;
        if (best4 > 0.032f && best4 >= best2 * 0.85f) {
            rows = 4;
            phase = phase4;
        } else if (best2 > 0.032f) {
            rows = 2;
            phase = phase2;
        } else if (isStoneBricks) {
            // Fallback for low-contrast vanilla stone_bricks synthetic test textures
            return new int[]{2, 2, 1};
        } else if (lowerKey.endsWith("/bricks") || lowerKey.equals("bricks")) {
            return new int[]{4, 4, 1};
        } else {
            // Custom/non-standard pattern (tiles, herringbone, carved): let source valleys carve mortar!
            return new int[]{0, 0, 1};
        }

        // Now measure vertical joint periodicity within brick interiors (cols=2 vs cols=4)
        int rowStep = h / rows;
        float scoreC2 = scoreVerticalJoints(lum, w, h, rows, rowStep, phase, 2);
        float scoreC4 = scoreVerticalJoints(lum, w, h, rows, rowStep, phase, 4);
        int cols = (scoreC4 > scoreC2 * 1.10f && scoreC4 > 0.025f) ? 4
                : (scoreC2 > 0.018f ? 2 : (rows == 2 ? 2 : 0));

        // Convert phase row index to brickBondTorus vAlign in half-texel steps
        // phase == rowStep - 1 (e.g. y=3,7,11,15) -> +0.5 texel (+1 half-step)
        int vHalfSteps = (phase == rowStep - 1) ? 1 : (phase == 0 ? -1 : 1);
        return new int[]{cols, rows, vHalfSteps};
    }

    private static float scoreVerticalJoints(
            float[] lum, int w, int h, int rows, int rowStep, int rowPhase, int cols) {
        int colStep = Math.max(2, w / cols);
        int halfShift = colStep / 2;
        float best = -1.0f;
        for (int xPh = 0; xPh < colStep; xPh++) {
            float seam = 0.0f, body = 0.0f;
            int sc = 0, bc = 0;
            for (int r = 0; r < rows; r++) {
                int shift = ((r & 1) == 1) ? halfShift : 0;
                int yStart = r * rowStep;
                for (int dy = 0; dy < rowStep; dy++) {
                    int y = (yStart + dy) % h;
                    if ((y % rowStep) == rowPhase) continue; // skip horizontal mortar row
                    int rowOff = y * w;
                    for (int x = 0; x < w; x++) {
                        int xm = Math.floorMod(x - shift, colStep);
                        if (xm == xPh) { seam += lum[rowOff + x]; sc++; }
                        else { body += lum[rowOff + x]; bc++; }
                    }
                }
            }
            float diff = (body / Math.max(1, bc)) - (seam / Math.max(1, sc));
            if (diff > best) best = diff;
        }
        return best;
    }

    private static boolean hasFourRowPlankLayout(int[] srcArgb, int w, int h) {
        if (w < 8 || h < 8 || (h % 4) != 0) return false;
        int step = h / 4;
        float seam = 0.0f, body = 0.0f;
        int sc = 0, bc = 0;
        for (int y = 0; y < h; y++) {
            int row = y * w;
            float rs = 0.0f;
            for (int x = 0; x < w; x++) {
                int p = srcArgb[row + x];
                rs += (0.2126f * ((p >>> 16) & 0xFF)
                     + 0.7152f * ((p >>> 8) & 0xFF)
                     + 0.0722f * (p & 0xFF)) * (1.0f / 255.0f);
            }
            float rm = rs / w;
            if ((y % step) == step - 1) { seam += rm; sc++; }
            else { body += rm; bc++; }
        }
        return (body / Math.max(1, bc)) - (seam / Math.max(1, sc)) > 0.022f;
    }

    private static float bumpScaleFor(MaterialClassifier.MaterialKind kind,
                                      boolean isGlass, boolean isSmoothCeramic, boolean isOre, boolean isLeaves) {
        if (isGlass) return 2.2f;
        if (isSmoothCeramic) return 3.2f;
        if (isLeaves) return 4.6f;
        return switch (kind) {
            case COBBLE_MASONRY -> 8.0f;
            case ROCK_STRATIFIED -> 7.4f;
            case METAL_ORE -> isOre ? 6.8f : 4.2f;
            case WOOD_GRAIN -> 6.2f;
            case SOIL_ORGANIC -> 6.4f;
            case SAND_GRAVEL -> 6.2f;
            case ICE_SNOW_CRYSTAL -> 4.6f;
            case FOLIAGE_FABRIC -> 5.4f;
            case EMISSIVE_CRYSTAL -> 6.4f;
            case NEURAL_RECONSTRUCT -> 5.0f;
        };
    }

    private static float lerp(float a, float b, float t) {
        return a + (b - a) * t;
    }

    private static float clamp01(float x) {
        return x < 0.0f ? 0.0f : Math.min(x, 1.0f);
    }

    private static int toByte(float x) {
        int v = Math.round(clamp01(x) * 255.0f);
        return Math.max(0, Math.min(255, v));
    }
}
